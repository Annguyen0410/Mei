"""Whether a tab's renderer may be discarded, and why it may not.

Hibernation releases a Chromium renderer. The URL survives; the page's live
state does not. Anything typed into an unsaved form, a SPA's in-memory state,
an open dialog, an upload in progress, a call in a WebSocket and the current
scroll position are all lost when the renderer goes away, and no browser can
recreate them from outside.

Mei used to hibernate any background tab that had been idle for N seconds,
including tabs that were playing audio or in the middle of a download. This
module is the gate: it answers "is discarding this tab safe?" and returns the
reason when it is not. The rule is conservative on purpose — when a state
cannot be determined, the tab is **not** hibernated. Losing a tab is cheap;
losing a half-written message is not.

Pure functions only (no Qt) so the policy is testable without a display.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Reasons, most specific first. Empty string means "safe to hibernate".
REASON_ACTIVE = "active"
REASON_PINNED = "pinned"
REASON_NEVER = "never_hibernate"
REASON_INCOGNITO = "incognito"
REASON_AUDIBLE = "audible"
REASON_NAVIGATING = "navigating"
REASON_DOWNLOAD = "download"
REASON_TOO_SOON = "recently_active"


@dataclass(frozen=True)
class TabState:
    """The facts the policy is allowed to consider.

    Defaults describe a quiet, ordinary background tab. Every flag that means
    "work may be in progress" defaults to the *safe* answer for that field.
    """

    is_active: bool = False
    is_pinned: bool = False
    never_hibernate: bool = False
    is_incognito: bool = False
    is_audible: bool = False
    is_navigating: bool = False
    has_active_download: bool = False
    ms_since_last_active: int = -1  # -1 = unknown
    is_hibernated: bool = False


def hibernate_block_reason(state: TabState, idle_seconds: int) -> str:
    """Return "" when hibernating is safe, else the first blocking reason.

    ``idle_seconds <= 0`` disables automatic hibernation entirely, matching the
    existing preference. ``ms_since_last_active`` of -1 means the caller could
    not measure idleness; that is treated as *not idle* rather than as idle.
    """
    if state.is_hibernated:
        return "already_hibernated"
    if state.is_active:
        return REASON_ACTIVE
    if state.is_pinned:
        return REASON_PINNED
    if state.never_hibernate:
        return REASON_NEVER
    if state.is_incognito:
        # A private tab's renderer holds state that must never be written to a
        # durable profile. Hibernating it would require persisting something;
        # refuse instead of inventing a private-session snapshot.
        return REASON_INCOGNITO
    if state.is_audible:
        return REASON_AUDIBLE
    if state.is_navigating:
        return REASON_NAVIGATING
    if state.has_active_download:
        return REASON_DOWNLOAD
    if idle_seconds <= 0:
        return "disabled"
    if state.ms_since_last_active < 0:
        return REASON_TOO_SOON
    if state.ms_since_last_active < int(idle_seconds) * 1000:
        return REASON_TOO_SOON
    return ""


def describe_reason(reason: str) -> str:
    """One short, user-facing sentence for a blocked hibernate attempt."""
    return {
        REASON_ACTIVE: "This tab is active.",
        REASON_PINNED: "Pinned tabs are never hibernated.",
        REASON_NEVER: "This tab is marked to never hibernate.",
        REASON_INCOGNITO: "Private tabs are never hibernated automatically.",
        REASON_AUDIBLE: "Audio is playing in this tab.",
        REASON_NAVIGATING: "The tab is still navigating.",
        REASON_DOWNLOAD: "A download is running in this tab.",
        REASON_TOO_SOON: "The tab was used too recently.",
        "disabled": "Automatic hibernation is turned off.",
        "already_hibernated": "The tab is already hibernated.",
    }.get(reason, "This tab may be doing work that hibernation would discard.")


MAX_CRASH_RELOADS = 1
CRASH_WINDOW_SECONDS = 60
MAX_CRASHES_PER_WINDOW = 4


def crash_reload_allowed(
    consecutive_reloads: int,
    crashes_in_window: int,
    *,
    max_reloads: int = MAX_CRASH_RELOADS,
    max_crashes_per_window: int = MAX_CRASHES_PER_WINDOW,
) -> bool:
    """Whether a crashed tab gets one automatic reload (crash-loop budget).

    ``consecutive_reloads`` resets after a successful page load, while
    ``crashes_in_window`` counts every renderer crash for this tab inside
    :data:`CRASH_WINDOW_SECONDS`. A tab that crashes immediately after every
    reload stops being reloaded even though each attempt briefly "succeeded".
    """
    if consecutive_reloads < 0 or crashes_in_window < 0:
        return False
    return consecutive_reloads < max_reloads and crashes_in_window < max_crashes_per_window


def adaptive_live_tab_limit(
    base_limit: int,
    rss_mb: float | None = None,
    *,
    low_rss_mb: float = 450.0,
    high_rss_mb: float = 900.0,
) -> int:
    """Scale the live-tab budget with current process RSS.

    ``base_limit >= 90`` means unlimited and is never adjusted. When RSS is
    unknown the user's configured limit stands. Low memory pressure allows two
    extra live tabs (capped at 12), high pressure trims one or two live tabs
    (never below 2) so the next background tab hibernates sooner.
    """
    limit = int(base_limit)
    if limit >= 90 or limit < 1:
        return max(1, limit) if limit < 90 else limit
    if rss_mb is None:
        return limit
    try:
        rss = float(rss_mb)
    except (TypeError, ValueError):
        return limit
    if rss >= high_rss_mb:
        return max(2, limit - 2)
    if rss >= (low_rss_mb + high_rss_mb) / 2:
        return max(2, limit - 1)
    if rss < low_rss_mb:
        return min(12, limit + 2)
    return limit


def current_process_rss_mb() -> float | None:
    """Best-effort process working-set size in MB, or None when unavailable."""
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32")
        psapi = ctypes.WinDLL("psapi")

        class _Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = _Counters()
        counters.cb = ctypes.sizeof(_Counters)
        handle = kernel32.GetCurrentProcess()
        if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return None
        return round(counters.WorkingSetSize / (1024 * 1024), 1)
    except Exception:
        pass
    try:
        with open("/proc/self/statm", "r", encoding="ascii") as handle:
            parts = handle.read().split()
        if len(parts) >= 2:
            page_size = 4096
            return round(int(parts[1]) * page_size / (1024 * 1024), 1)
    except Exception:
        return None
    return None


__all__ = [
    "CRASH_WINDOW_SECONDS",
    "MAX_CRASHES_PER_WINDOW",
    "MAX_CRASH_RELOADS",
    "REASON_ACTIVE",
    "REASON_AUDIBLE",
    "REASON_DOWNLOAD",
    "REASON_INCOGNITO",
    "REASON_NAVIGATING",
    "REASON_NEVER",
    "REASON_PINNED",
    "REASON_TOO_SOON",
    "TabState",
    "adaptive_live_tab_limit",
    "crash_reload_allowed",
    "current_process_rss_mb",
    "describe_reason",
    "hibernate_block_reason",
]
