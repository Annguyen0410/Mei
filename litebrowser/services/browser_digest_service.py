"""Local page distillation and multi-tab research digests.

Everything here is deterministic and runs offline: no AI provider, network
call, or third-party dependency is needed.  Pages are scored into extractive
key points, and several open tabs can be combined into one Markdown research
note with source links.  The UI gathers page text; this module owns the data
shaping and note persistence.
"""
from __future__ import annotations

import re
import time

MAX_INPUT_CHARS = 60000
MAX_EXCERPT_CHARS = 360
MAX_POINT_CHARS = 260

_STOPWORDS = frozenset(
    """
    a an and are as at be been being but by can could did do does doing for from
    had has have having he her here hers him his how i if in into is it its just
    me more most my no not of on or our out over she should so some such than
    that the their them then there these they this those through to too under
    until up very was we were what when where which while who whom why will with
    would you your yours
    và là của có cho được trong một những các người này kia đó khi mà thì để với
    không cũng đã đang sẽ từ đến về ra vào lên xuống nhưng hoặc nếu vì nên rất
    hơn nhiều ít tôi bạn chúng ta họ nó anh em ông bà cô chú
    """.split()
)


def _collapse(text: str) -> str:
    return " ".join(str(text or "").replace("\x00", "").split())


def _split_sentences(text: str) -> list[str]:
    normalized = _collapse(text)[:MAX_INPUT_CHARS]
    if not normalized:
        return []
    chunks = re.split(r"(?<=[.!?…;:])\s+|\n+", normalized)
    sentences = []
    for chunk in chunks:
        sentence = chunk.strip()
        if len(sentence) >= 28:
            sentences.append(sentence[:MAX_POINT_CHARS])
    return sentences


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[^\W_]+", str(text or "").lower(), flags=re.UNICODE)
    return [word for word in words if len(word) > 2 and word not in _STOPWORDS]


def extract_key_points(text: str, max_points: int = 5) -> list[str]:
    """Return up to ``max_points`` extractive sentences in reading order."""
    limit = max(1, min(8, int(max_points or 5)))
    sentences = _split_sentences(text)
    if not sentences:
        fallback = _collapse(text)[:MAX_POINT_CHARS]
        return [fallback] if fallback else []
    frequency: dict[str, int] = {}
    for sentence in sentences:
        for word in _tokens(sentence):
            frequency[word] = frequency.get(word, 0) + 1
    if not frequency:
        return sentences[:limit]
    scored = []
    total = len(sentences)
    for index, sentence in enumerate(sentences):
        words = _tokens(sentence)
        if not words:
            continue
        weight = sum(frequency.get(word, 0) for word in words) / (len(words) ** 0.5)
        position_bonus = 1.0 + max(0.0, 0.35 * (1.0 - index / max(1, total)))
        scored.append((weight * position_bonus, index, sentence))
    if not scored:
        return sentences[:limit]
    chosen = sorted(scored, key=lambda row: (-row[0], row[1]))[:limit]
    chosen.sort(key=lambda row: row[1])
    unique: list[str] = []
    seen = set()
    for _score, _index, sentence in chosen:
        fingerprint = sentence.lower()[:120]
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        unique.append(sentence)
    return unique


def word_count(text: str) -> int:
    return len(_collapse(text).split())


def build_page_digest(title: str, url: str, text: str, *, max_points: int = 5) -> dict:
    clean_title = _collapse(title)[:200] or _collapse(url)[:200] or "Untitled page"
    clean_url = str(url or "").strip()
    body = _collapse(text)[:MAX_INPUT_CHARS]
    points = extract_key_points(body, max_points=max_points)
    excerpt = body[:MAX_EXCERPT_CHARS]
    if len(body) > MAX_EXCERPT_CHARS:
        excerpt = excerpt.rsplit(" ", 1)[0] + "…"
    return {
        "title": clean_title,
        "url": clean_url,
        "word_count": word_count(body),
        "key_points": points,
        "excerpt": excerpt,
    }


def page_digest_markdown(title: str, url: str, text: str, *, max_points: int = 5) -> str:
    digest = build_page_digest(title, url, text, max_points=max_points)
    lines = [f"# {digest['title']}", ""]
    if digest["url"]:
        lines.append(f"Source: {digest['url']}")
    lines.append(f"Words read: {digest['word_count']}")
    lines.append("")
    lines.append("## Key points")
    lines.append("")
    for point in digest["key_points"]:
        lines.append(f"- {point}")
    if not digest["key_points"]:
        lines.append("- No readable sentences were found on this page.")
    lines.append("")
    if digest["excerpt"]:
        lines.append("## Excerpt")
        lines.append("")
        lines.append(digest["excerpt"])
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def digest_note_title(title: str) -> str:
    clean = _collapse(title)[:120] or "Web page"
    return f"Key points: {clean}"


def save_page_digest_note(
    base_dir: str,
    title: str,
    url: str,
    text: str,
    *,
    max_points: int = 5,
    category: str = "Clippings",
) -> dict:
    """Create a note with the page's local key points and return the note."""
    from litebrowser.services import personal_service

    markdown = page_digest_markdown(title, url, text, max_points=max_points)
    return personal_service.create_note(
        base_dir,
        digest_note_title(title),
        markdown,
        category=category,
    )


def build_tab_digest(tabs: list[dict], *, title: str = "", now: int | None = None) -> str:
    """Combine extracted tab texts into a single Markdown research digest."""
    clean_tabs = []
    for raw in tabs or []:
        if not isinstance(raw, dict):
            continue
        body = _collapse(raw.get("text"))[:MAX_INPUT_CHARS]
        if not body:
            continue
        clean_tabs.append(
            {
                "title": _collapse(raw.get("title"))[:200] or "Untitled page",
                "url": str(raw.get("url") or "").strip(),
                "text": body,
            }
        )
    stamp = int(now if now is not None else time.time())
    date_label = time.strftime("%Y-%m-%d %H:%M", time.localtime(stamp))
    heading = _collapse(title)[:160] or f"Tab digest — {date_label}"
    total_words = sum(word_count(tab["text"]) for tab in clean_tabs)
    lines = [
        f"# {heading}",
        "",
        f"_{len(clean_tabs)} pages · {total_words} words · generated locally by Mei on {date_label}_",
        "",
    ]
    for index, tab in enumerate(clean_tabs, start=1):
        points = extract_key_points(tab["text"], max_points=3)
        excerpt = tab["text"][:MAX_EXCERPT_CHARS]
        if len(tab["text"]) > MAX_EXCERPT_CHARS:
            excerpt = excerpt.rsplit(" ", 1)[0] + "…"
        lines.append(f"## {index}. {tab['title']}")
        lines.append("")
        if tab["url"]:
            lines.append(f"Source: {tab['url']}")
            lines.append("")
        if points:
            for point in points:
                lines.append(f"- {point}")
            lines.append("")
        if excerpt:
            lines.append(f"> {excerpt}")
            lines.append("")
    if not clean_tabs:
        lines.append("_No pages with readable text were selected._")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def save_digest_note(base_dir: str, title: str, markdown: str, *, category: str = "Research") -> dict:
    """Persist a digest as a note and return the created note."""
    from litebrowser.services import personal_service

    return personal_service.create_note(
        base_dir,
        _collapse(title)[:160] or "Tab digest",
        str(markdown or "").strip() + "\n",
        category=category or "Research",
    )
