"""Opt-in advanced review features: FSRS-style scheduling and analytics.

The default scheduler stays the original SM-2 implementation in
:mod:`litebrowser.services.flashcard_service`.  This module only adds:

* ``review_scheduler`` pref (``"sm2"`` default, ``"fsrs"`` opt-in), stored via
  the generic prefs helpers in the profile's ``prefs.json``.
* A deterministic, stdlib-only FSRS-style review update
  (:func:`apply_fsrs_review`) that safely migrates a card's existing SM-2
  state (interval/ease/reviews/lapses) without rewriting or dropping any
  existing card field.  Stability is expressed in days at the desired
  retention of 0.9: ``R = 0.9 ** (elapsed_days / stability)``.
* An append-only per-profile review log (``review_history.json``), written
  atomically with the shared storage helpers, plus read helpers that tolerate
  a missing or corrupt log by returning an empty list.
* Analytics (:func:`forecast`, :func:`heatmap`, :func:`memory_rate`,
  :func:`leech_cards`) and one UI summary (:func:`insights_summary`).

Grade names match ``flashcard_service.review_card`` exactly:
``again``, ``hard``, ``good``, ``easy``.
"""

import math
import os
import time
from datetime import date, timedelta

from litebrowser.core import prefs
from litebrowser.core.profile_lock import profile_locked
from litebrowser.core.storage_utils import damaged_paths, read_json, write_json

SCHEDULER_SM2 = "sm2"
SCHEDULER_FSRS = "fsrs"
SCHEDULERS = (SCHEDULER_SM2, SCHEDULER_FSRS)

GRADES = ("again", "hard", "good", "easy")
#: A review counts as passed unless the user pressed Again (matching the
#: scheduler: only ``again`` is a lapse / interval reset).
PASS_GRADES = ("hard", "good", "easy")

DESIRED_RETENTION = 0.9

_EASE_MIN = 1.3
_EASE_MAX = 3.0
_INITIAL_STABILITY = {"again": 0.5, "hard": 1.5, "good": 3.0, "easy": 7.0}
_SUCCESS_GROWTH = {"hard": 1.2, "good": 2.0, "easy": 3.0}
_DIFFICULTY_DELTA = {"again": 1.2, "hard": 0.3, "good": 0.0, "easy": -0.8}


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _number(value, default: float, maximum: float) -> float:
    try:
        result = float(value)
        return max(0.0, min(maximum, result)) if math.isfinite(result) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _local_date(timestamp: int) -> date:
    """Local calendar date for a unix timestamp, tolerant of odd values."""
    try:
        return date.fromtimestamp(max(0, int(timestamp)))
    except (OSError, OverflowError, ValueError):
        return date(1970, 1, 1) if int(timestamp) < 0 else date.max


# --------------------------------------------------------------------- scheduler


def scheduler_mode(base_dir: str) -> str:
    """Current review scheduler: ``"sm2"`` (default) or ``"fsrs"``."""
    value = prefs.get_pref(base_dir, "review_scheduler", SCHEDULER_SM2)
    if isinstance(value, str):
        value = value.strip().lower()
    return value if value in SCHEDULERS else SCHEDULER_SM2


def set_scheduler_mode(base_dir: str, mode: str) -> str:
    """Store the scheduler choice; only ``"sm2"`` and ``"fsrs"`` are accepted.

    This only writes the preference.  It never touches ``flashcards.json``, so
    toggling schedulers cannot rewrite or lose existing card fields.
    """
    value = (mode or "").strip().lower() if isinstance(mode, str) else ""
    if value not in SCHEDULERS:
        raise ValueError("scheduler mode must be 'sm2' or 'fsrs'")
    prefs.save_pref(base_dir, "review_scheduler", value)
    return value


# ------------------------------------------------------------------- FSRS state


def _initial_fsrs_state(card: dict) -> dict:
    """Read FSRS state, safely seeding it from the card's existing SM-2 fields.

    Nothing on ``card`` is modified here.  A card that already has valid FSRS
    fields keeps them; a card migrated from SM-2 derives stability from its
    interval, difficulty from its ease, and rep/lapse counters from its
    reviews/lapses.  ``last_reviewed_at`` is approximated from ``due -
    interval`` so an overdue migrated card has a sensible retrievability on its
    first FSRS review.
    """
    ease = _clamp(_number(card.get("ease"), 2.5, _EASE_MAX), _EASE_MIN, _EASE_MAX)
    interval = _number(card.get("interval"), 0.0, 36500.0)
    reviews = int(_number(card.get("reviews"), 0, 1_000_000))
    lapses = int(_number(card.get("lapses"), 0, 1_000_000))
    due = int(_number(card.get("due"), 0, 253402214400))

    raw_stability = card.get("fsrs_stability")
    stability = _number(raw_stability, 0.0, 3650.0)
    if stability <= 0:
        stability = interval if interval >= 1 else 0.0

    raw_difficulty = card.get("fsrs_difficulty")
    difficulty = _number(raw_difficulty, 0.0, 10.0)
    if difficulty <= 0:
        # Higher ease = easier card = lower difficulty (ease 2.5 -> 5.0).
        difficulty = _clamp(11.0 - 2.4 * ease, 1.0, 10.0)

    raw_reps = card.get("fsrs_reps")
    try:
        reps = int(raw_reps)
    except (TypeError, ValueError, OverflowError):
        reps = reviews
    if reps < 0:
        reps = reviews

    raw_lapses = card.get("fsrs_lapses")
    try:
        fsrs_lapses = int(raw_lapses)
    except (TypeError, ValueError, OverflowError):
        fsrs_lapses = lapses
    if fsrs_lapses < 0:
        fsrs_lapses = lapses

    raw_last = card.get("last_reviewed_at")
    try:
        last_reviewed_at = int(raw_last)
    except (TypeError, ValueError, OverflowError):
        last_reviewed_at = 0
    if last_reviewed_at <= 0:
        if interval >= 1 and due > 0:
            last_reviewed_at = max(0, int(due - int(round(interval * 86400))))
        else:
            last_reviewed_at = 0

    return {
        "ease": ease,
        "interval": interval,
        "reviews": reviews,
        "lapses": lapses,
        "stability": stability,
        "difficulty": difficulty,
        "reps": reps,
        "fsrs_lapses": fsrs_lapses,
        "last_reviewed_at": last_reviewed_at,
    }


def apply_fsrs_review(card: dict, grade: str, now: int) -> dict:
    """Apply one deterministic FSRS-style review to ``card`` in place.

    Existing SM-2 fields are preserved: ``ease`` is never rewritten by FSRS,
    unknown keys stay untouched, and ``interval``/``due``/``reviews``/``lapses``
    keep their usual meaning so the rest of the app (due queue, stats, sync,
    backup) keeps working.  Additive fields written:
    ``fsrs_stability``, ``fsrs_difficulty``, ``fsrs_reps``, ``fsrs_lapses`` and
    ``last_reviewed_at``.
    """
    grade = (grade or "").strip().lower() if isinstance(grade, str) else ""
    if grade not in GRADES:
        raise ValueError("grade must be one of: again, hard, good, easy")
    state = _initial_fsrs_state(card)
    stability = state["stability"]
    difficulty = state["difficulty"]
    timestamp = int(now)

    if stability > 0 and state["last_reviewed_at"] > 0:
        elapsed = _clamp((timestamp - state["last_reviewed_at"]) / 86400.0, 0.0, 3650.0)
        retrievability = _clamp(math.exp(math.log(DESIRED_RETENTION) * elapsed / stability), 0.0, 1.0)
    else:
        retrievability = 0.0

    difficulty = _clamp(difficulty + _DIFFICULTY_DELTA[grade], 1.0, 10.0)
    lapsed = grade == "again"

    if lapsed:
        stability = max(0.5, stability * 0.2) if stability > 0 else 0.5
        stability = _clamp(stability, 0.25, 3650.0)
        interval = 0
        due = timestamp + 10 * 60
    else:
        if stability <= 0:
            stability = _INITIAL_STABILITY[grade]
        else:
            difficulty_factor = _clamp((11.0 - difficulty) / 6.0, 0.5, 1.5)
            growth = max(1.0, _SUCCESS_GROWTH[grade] * difficulty_factor)
            stability = stability * growth * (1.0 + 0.5 * (1.0 - retrievability))
        stability = _clamp(stability, 0.25, 3650.0)
        interval = min(36500, max(1, int(round(stability))))
        due = timestamp + interval * 86400

    card["interval"] = round(float(interval), 2)
    card["due"] = int(due)
    card["reviews"] = state["reviews"] + 1
    if lapsed:
        card["lapses"] = state["lapses"] + 1
    card["fsrs_stability"] = round(float(stability), 4)
    card["fsrs_difficulty"] = round(float(difficulty), 3)
    card["fsrs_reps"] = state["reps"] + 1
    card["fsrs_lapses"] = state["fsrs_lapses"] + (1 if lapsed else 0)
    card["last_reviewed_at"] = timestamp
    return card


# ---------------------------------------------------------------- review history


def review_history_path(base_dir: str) -> str:
    """Path of the per-profile review event log."""
    return os.path.join(base_dir, "review_history.json")


def load_review_history(base_dir: str) -> list[dict]:
    """Return stored review events, or ``[]`` when absent/corrupt/malformed."""
    data = read_json(review_history_path(base_dir), {"version": 1, "events": []})
    if isinstance(data, dict):
        events = data.get("events", [])
    elif isinstance(data, list):
        events = data
    else:
        events = []
    if not isinstance(events, list):
        return []
    return [dict(event) for event in events if isinstance(event, dict)]


def _history_key(base_dir: str) -> str:
    return os.path.normcase(os.path.abspath(review_history_path(base_dir)))


def append_review_event(base_dir: str, event: dict) -> dict | None:
    """Append one review event atomically; returns the stored record or None.

    Fields stored: ``card_id``, ``grade``, ``reviewed_at`` (unix seconds),
    ``scheduler`` (``sm2``/``fsrs``), ``interval_before`` and
    ``interval_after``.  A corrupt existing log is tolerated: if storage_utils
    preserved a quarantine copy the log is started fresh, otherwise the write
    is refused and ``None`` is returned (never silently destroying bytes).
    Review scheduling treats the log as best-effort analytics.
    """
    if not isinstance(event, dict):
        return None
    raw_grade = event.get("grade")
    grade = raw_grade.strip().lower() if isinstance(raw_grade, str) else ""
    raw_scheduler = event.get("scheduler")
    scheduler = raw_scheduler.strip().lower() if isinstance(raw_scheduler, str) else ""
    if scheduler not in SCHEDULERS:
        scheduler = SCHEDULER_SM2
    try:
        reviewed_at = int(event.get("reviewed_at") or 0)
    except (TypeError, ValueError, OverflowError):
        reviewed_at = 0
    record = {
        "card_id": str(event.get("card_id") or ""),
        "grade": grade,
        "reviewed_at": reviewed_at,
        "scheduler": scheduler,
        "interval_before": round(_number(event.get("interval_before"), 0.0, 36500.0), 2),
        "interval_after": round(_number(event.get("interval_after"), 0.0, 36500.0), 2),
    }
    path = review_history_path(base_dir)
    with profile_locked(base_dir):
        events = load_review_history(base_dir)
        events.append(record)
        payload = {"version": 1, "events": events}
        replace_corrupt = bool(damaged_paths().get(_history_key(base_dir)))
        try:
            write_json(path, payload, allow_replace_corrupt=replace_corrupt)
        except (OSError, ValueError):
            return None
    return record


# ---------------------------------------------------------------- analytics API


def forecast(base_dir: str, days: int = 30, now: int | None = None) -> list[dict]:
    """Due-card forecast, one entry per local calendar day starting today.

    ``day 0`` is today and includes every card already overdue as well as cards
    due later today (``due <= end of today``).  Days ``1..days-1`` count cards
    whose due date falls on that calendar day.  Returns ``[]`` for ``days < 1``
    (clamped to at most 366).  Each entry is
    ``{"day": int, "date": "YYYY-MM-DD", "count": int}`` in stable ascending
    order.
    """
    try:
        total_days = int(days)
    except (TypeError, ValueError, OverflowError):
        total_days = 30
    if total_days < 1:
        return []
    total_days = min(total_days, 366)
    now_value = int(now if now is not None else time.time())
    today = _local_date(now_value)
    counts = [0] * total_days
    from litebrowser.services import flashcard_service

    for card in flashcard_service.load_cards(base_dir):
        due_date = _local_date(int(card.get("due", 0) or 0))
        offset = (due_date - today).days
        if offset <= 0:
            counts[0] += 1
        elif offset < total_days:
            counts[offset] += 1
    return [
        {"day": index, "date": (today + timedelta(days=index)).isoformat(), "count": counts[index]}
        for index in range(total_days)
    ]


def heatmap(base_dir: str, days: int = 119, now: int | None = None) -> list[dict]:
    """Daily review activity for the last ``days`` days (today included).

    Reads ``review_history.json``; a missing or corrupt log simply yields zero
    counts.  Each entry is ``{"date": "YYYY-MM-DD", "count": int, "level": int}``
    in ascending date order, where ``level`` is 0 for no reviews and 1..4
    scaled relative to the busiest day in the window.
    """
    try:
        total_days = int(days)
    except (TypeError, ValueError, OverflowError):
        total_days = 119
    if total_days < 1:
        return []
    total_days = min(total_days, 3660)
    now_value = int(now if now is not None else time.time())
    today = _local_date(now_value)
    start = today - timedelta(days=total_days - 1)
    counts: dict[str, int] = {}
    for event in load_review_history(base_dir):
        try:
            reviewed_at = int(event.get("reviewed_at") or 0)
        except (TypeError, ValueError, OverflowError):
            continue
        if reviewed_at <= 0:
            continue
        event_day = _local_date(reviewed_at)
        if start <= event_day <= today:
            key = event_day.isoformat()
            counts[key] = counts.get(key, 0) + 1
    peak = max(counts.values()) if counts else 0
    result = []
    for offset in range(total_days):
        day = start + timedelta(days=offset)
        key = day.isoformat()
        count = counts.get(key, 0)
        if count <= 0 or peak <= 0:
            level = 0
        else:
            ratio = count / peak
            if ratio <= 0.25:
                level = 1
            elif ratio <= 0.5:
                level = 2
            elif ratio <= 0.75:
                level = 3
            else:
                level = 4
        result.append({"date": key, "count": count, "level": level})
    return result


def memory_rate(base_dir: str, now: int | None = None) -> dict:
    """Recall accuracy from ``review_history.json``.

    A review "passes" when graded hard/good/easy and "fails" on again — the
    same boundary the scheduler uses for lapses.  With no history the result is
    ``{"rate": 0.0, "reviewed": 0, "passed": 0, "failed": 0, ...}``.  Also
    includes ``last_30_days`` with the same counters for events in the window
    ``[now - 30 days, now]``.
    """
    now_value = int(now if now is not None else time.time())
    cutoff = now_value - 30 * 86400
    reviewed = passed = failed = 0
    recent_reviewed = recent_passed = recent_failed = 0
    for event in load_review_history(base_dir):
        grade = event.get("grade")
        if not isinstance(grade, str):
            continue
        grade = grade.strip().lower()
        if grade not in GRADES:
            continue
        ok = grade in PASS_GRADES
        reviewed += 1
        if ok:
            passed += 1
        else:
            failed += 1
        try:
            reviewed_at = int(event.get("reviewed_at") or 0)
        except (TypeError, ValueError, OverflowError):
            reviewed_at = 0
        if cutoff <= reviewed_at <= now_value:
            recent_reviewed += 1
            if ok:
                recent_passed += 1
            else:
                recent_failed += 1
    rate = round(passed / reviewed, 4) if reviewed else 0.0
    recent_rate = round(recent_passed / recent_reviewed, 4) if recent_reviewed else 0.0
    return {
        "rate": rate,
        "reviewed": reviewed,
        "passed": passed,
        "failed": failed,
        "last_30_days": {
            "rate": recent_rate,
            "reviewed": recent_reviewed,
            "passed": recent_passed,
            "failed": recent_failed,
        },
    }


def leech_cards(base_dir: str, threshold: int = 3, now: int | None = None) -> list[dict]:
    """Cards with repeated lapses (``lapses`` or ``fsrs_lapses`` >= threshold).

    ``threshold`` is clamped to at least 1.  Returned copies carry the card's
    fields plus ``leech: True``, ``leech_lapses`` (the higher lapse count),
    ``overdue`` and the usual review counters.  Ordering is stable: most
    lapses first, then card id.
    """
    try:
        limit = max(1, int(threshold))
    except (TypeError, ValueError, OverflowError):
        limit = 3
    now_value = int(now if now is not None else time.time())
    from litebrowser.services import flashcard_service

    found = []
    for card in flashcard_service.load_cards(base_dir):
        sm2_lapses = int(card.get("lapses", 0) or 0)
        try:
            fsrs_lapses = int(card.get("fsrs_lapses", 0) or 0)
        except (TypeError, ValueError, OverflowError):
            fsrs_lapses = 0
        total_lapses = max(sm2_lapses, fsrs_lapses)
        if total_lapses < limit:
            continue
        item = dict(card)
        item["leech"] = True
        item["leech_lapses"] = total_lapses
        item["overdue"] = int(card.get("due", 0) or 0) <= now_value
        found.append(item)
    found.sort(key=lambda item: (-int(item.get("leech_lapses", 0)), str(item.get("id", ""))))
    return found


def insights_summary(base_dir: str, now: int | None = None) -> dict:
    """One aggregate payload for the Review insights dialog."""
    now_value = int(now if now is not None else time.time())
    from litebrowser.services import flashcard_service

    cards = flashcard_service.load_cards(base_dir)
    due_now = sum(1 for card in cards if int(card.get("due", 0) or 0) <= now_value)
    matured = sum(1 for card in cards if float(card.get("interval", 0) or 0) >= 21)
    return {
        "scheduler": scheduler_mode(base_dir),
        "total_cards": len(cards),
        "due_now": due_now,
        "matured": matured,
        "forecast": forecast(base_dir, days=30, now=now_value),
        "heatmap": heatmap(base_dir, days=119, now=now_value),
        "memory_rate": memory_rate(base_dir, now=now_value),
        "leeches": leech_cards(base_dir, threshold=3, now=now_value),
    }
