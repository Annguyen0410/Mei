"""Starter Packs for onboarding: Student, Research, and Language Learning.

A pack is purely additive: it creates a small sample research desk, note
templates, starter flashcards, and a couple of starter tasks in the active
profile.  Existing items are never modified or removed, and applying a pack
twice is prevented unless ``force=True`` is passed.
"""
from __future__ import annotations

import time

_STARTER_PACKS = (
    {
        "id": "student",
        "name": "Student",
        "description": "Lecture notes, exam prep, and a study desk to start the semester.",
        "desk_title": "Student desk",
        "desk_tabs": [
            {"title": "Khan Academy", "url": "https://www.khanacademy.org/"},
            {"title": "Coursera", "url": "https://www.coursera.org/"},
            {"title": "Wikipedia", "url": "https://www.wikipedia.org/"},
        ],
        "notes": [
            (
                "Lecture notes template",
                "Templates",
                "# Lecture — {{course}} — {{date}}\n\n"
                "## Big question\n- \n\n## Key ideas\n- \n\n## Examples\n- \n\n"
                "## Questions to ask\n- \n\n## Summary in three lines\n1. \n2. \n3. \n",
            ),
            (
                "Exam prep checklist",
                "Study",
                "# Exam prep checklist\n\n"
                "- [ ] Build a one-page topic map\n- [ ] Make flashcards for weak spots\n"
                "- [ ] Practice recall without notes\n- [ ] Do one timed practice set\n"
                "- [ ] Review mistakes the next morning\n",
            ),
        ],
        "cards": [
            ("What is active recall?", "Retrieving information from memory instead of re-reading it."),
            ("What is spaced repetition?", "Reviewing material at increasing intervals to strengthen memory."),
            ("What makes a good study goal?", "Specific, measurable, and tied to a short deadline."),
            ("What should you do after a practice test?", "Review mistakes and turn them into flashcards."),
        ],
        "tasks": [
            ("Set up this week's study plan", "study"),
            ("Create flashcards for one lecture", "study"),
        ],
    },
    {
        "id": "research",
        "name": "Research",
        "description": "A reading desk, source notes template, and annotation habits for a project.",
        "desk_title": "Research desk",
        "desk_tabs": [
            {"title": "Google Scholar", "url": "https://scholar.google.com/"},
            {"title": "arXiv", "url": "https://arxiv.org/"},
            {"title": "Wikipedia", "url": "https://www.wikipedia.org/"},
        ],
        "notes": [
            (
                "Source note template",
                "Templates",
                "# Source — {{author}} ({{year}})\n\n"
                "- **Title**: \n- **Link**: \n- **Research question**: \n"
                "- **Method**: \n- **Key findings**: \n- **Limitations**: \n"
                "- **My takeaway**: \n- **Follow-up leads**: \n",
            ),
            (
                "Reading queue",
                "Research",
                "# Reading queue\n\n## To read\n- \n\n## Reading now\n- \n\n## Finished\n- \n",
            ),
        ],
        "cards": [
            ("What makes a source credible?", "Check authorship, evidence, methodology, publication venue, and date."),
            ("What is a literature review?", "A structured synthesis of existing work that frames a research question."),
            ("Why keep a research log?", "It records decisions, sources, and open questions so work is reproducible."),
            ("What is a primary source?", "Original evidence or data created at the time of the event or study."),
        ],
        "tasks": [
            ("Write my research question", "research"),
            ("Add three sources to the reading queue", "research"),
        ],
    },
    {
        "id": "language",
        "name": "Language Learning",
        "description": "Vocabulary cards, sentence-mining notes, and a daily practice desk.",
        "desk_title": "Language desk",
        "desk_tabs": [
            {"title": "Duolingo", "url": "https://www.duolingo.com/"},
            {"title": "Wiktionary", "url": "https://en.wiktionary.org/"},
            {"title": "Forvo", "url": "https://forvo.com/"},
        ],
        "notes": [
            (
                "Vocabulary notebook template",
                "Templates",
                "# Word — {{word}}\n\n"
                "- **Meaning**: \n- **Pronunciation**: \n- **Example sentence**: \n"
                "- **Word family**: \n- **Personal note / memory hook**: \n",
            ),
            (
                "Daily practice log",
                "Language",
                "# Language practice — {{date}}\n\n"
                "- Listening: \n- Speaking: \n- Reading: \n- New words: \n- One sentence I want to reuse: \n",
            ),
        ],
        "cards": [
            ("How do you remember a new word?", "Use it in your own sentence and review it over the next few days."),
            ("What is comprehensible input?", "Language material you understand almost completely with small new elements."),
            ("Why practice speaking early?", "Speaking exposes gaps and builds automatic recall faster than passive reading."),
            ("What is a spaced vocabulary review?", "Reviewing words just before you would forget them."),
        ],
        "tasks": [
            ("Do 10 minutes of listening practice", "language"),
            ("Add 5 new words to my vocabulary notebook", "language"),
        ],
    },
)


def list_starter_packs() -> list[dict]:
    """Return the public catalogue of starter packs."""
    return [dict(pack) for pack in _STARTER_PACKS]


def applied_starter_packs(base_dir: str) -> list[str]:
    from litebrowser.core import prefs

    raw = prefs.get_pref(base_dir, "starter_packs_applied", [])
    if isinstance(raw, list):
        return [str(item) for item in raw if str(item).strip()]
    return []


def _record_applied(base_dir: str, pack_id: str) -> None:
    from litebrowser.core import prefs

    current = applied_starter_packs(base_dir)
    if pack_id not in current:
        current.append(pack_id)
    prefs.save_pref(base_dir, "starter_packs_applied", current)


def apply_starter_pack(base_dir: str, pack_id: str, force: bool = False) -> dict:
    """Create a pack's sample desk, templates, cards, and tasks in one profile."""
    from litebrowser.services import flashcard_service, life_service, personal_service, tab_sets

    key = str(pack_id or "").strip().lower()
    pack = next((item for item in _STARTER_PACKS if item["id"] == key), None)
    if pack is None:
        raise ValueError(f"Unknown starter pack: {pack_id}")
    if key in applied_starter_packs(base_dir) and not force:
        return {
            "pack": key,
            "name": pack["name"],
            "already_applied": True,
            "notes": 0,
            "cards": 0,
            "tasks": 0,
            "desk_id": "",
        }
    created_notes = []
    for title, category, body in pack["notes"]:
        created_notes.append(personal_service.create_note(base_dir, title, body, category=category))
    cards = []
    for front, back in pack["cards"]:
        card = flashcard_service.new_card(front, back)
        card["source_kind"] = "starter_pack"
        card["tags"] = [key]
        cards.append(card)
    if cards:
        flashcard_service.add_cards(base_dir, cards)
    created_tasks = []
    for title, bucket in pack["tasks"]:
        created_tasks.append(life_service.add_task(base_dir, title, bucket=bucket))
    desk = tab_sets.add_tab_set(
        base_dir,
        "workspace",
        pack["desk_title"],
        pack["desk_tabs"],
        note="Starter desk created by the %s starter pack." % pack["name"],
        tags=[key, "starter"],
    )
    life_service.add_board(base_dir, pack["desk_title"])
    _record_applied(base_dir, key)
    return {
        "pack": key,
        "name": pack["name"],
        "already_applied": False,
        "notes": len(created_notes),
        "cards": len(cards),
        "tasks": len(created_tasks),
        "desk_id": str(desk.get("id") or ""),
        "applied_at": int(time.time()),
    }
