"""Opt-in in-page translation through a fixed HTTPS endpoint.

Mei has no bundled machine-translation model.  This service sends the plain
text selected by the user (page text nodes or a selection) to Google's public
Translate endpoint and returns the translated strings; the caller keeps the
original DOM text so it can be restored.  Nothing runs until the user invokes
Translate and accepts the one-time disclosure.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

ENDPOINT = "https://translate.googleapis.com/translate_a/t"
PROVIDER_NAME = "Google Translate"
MAX_BATCH_TEXTS = 20
#: Keep the GET query string comfortably inside common URL limits after
#: percent-encoding (Vietnamese diacritics expand to ~3 bytes per char).
MAX_BATCH_CHARS = 1200
MAX_TEXT_CHARS = 5000
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
DEFAULT_TIMEOUT_SECONDS = 15.0


def _http_fetch(url: str, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Mei",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise RuntimeError("Translation response is too large")
    return body


def _clean_language(value, default: str) -> str:
    text = str(value or "").strip()
    if not text or len(text) > 16:
        return default
    if not all(ch.isalnum() or ch in "-_" for ch in text):
        return default
    return text


def _parse_batch_response(body: bytes, expected: int) -> list[str]:
    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
    except ValueError as exc:
        raise RuntimeError("Translation service returned invalid JSON") from exc
    if not isinstance(data, list):
        raise RuntimeError("Translation service returned an unexpected response")
    out = []
    for item in data[:expected]:
        if isinstance(item, list) and item and isinstance(item[0], str):
            out.append(item[0])
        elif isinstance(item, str):
            out.append(item)
        elif isinstance(item, dict) and isinstance(item.get("translatedText"), str):
            out.append(item["translatedText"])
        else:
            raise RuntimeError("Translation service returned an unsupported entry")
    if len(out) != expected:
        raise RuntimeError("Translation service returned fewer strings than requested")
    return out


def translate_batch(
    texts,
    target: str = "en",
    source: str = "auto",
    *,
    fetcher=None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> list[str]:
    """Translate a bounded list of strings; returns one string per input.

    ``fetcher(url)`` is injectable for offline tests and must return response
    bytes.  Empty inputs return empty strings without a network request.
    """
    if not isinstance(texts, (list, tuple)):
        raise ValueError("texts must be a list of strings")
    values = [str(text or "") for text in texts]
    if len(values) > 200:
        raise ValueError("too many translation segments")
    target_lang = _clean_language(target, "en")
    source_lang = _clean_language(source, "auto")
    fetch = fetcher or (lambda url: _http_fetch(url, timeout))
    results = list(values)
    pending = [(index, text) for index, text in enumerate(values) if text.strip()]
    for _index, text in pending:
        if len(text) > MAX_TEXT_CHARS:
            raise ValueError("a translation segment is too long")
    chunks: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] = []
    current_chars = 0
    for item in pending:
        text_len = len(item[1])
        if current and (
            len(current) >= MAX_BATCH_TEXTS
            or current_chars + text_len > MAX_BATCH_CHARS
        ):
            chunks.append(current)
            current = []
            current_chars = 0
        current.append(item)
        current_chars += text_len
    if current:
        chunks.append(current)
    for chunk in chunks:
        params = [("client", "gtx"), ("sl", source_lang), ("tl", target_lang)]
        for _index, text in chunk:
            params.append(("q", text))
        url = ENDPOINT + "?" + urllib.parse.urlencode(params)
        body = fetch(url)
        if isinstance(body, str):
            body = body.encode("utf-8")
        translated = _parse_batch_response(body, len(chunk))
        for (index, _text), translated_text in zip(chunk, translated):
            results[index] = translated_text
    return results


def translate_text(
    text: str,
    target: str = "en",
    source: str = "auto",
    *,
    fetcher=None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> str:
    """Translate one string; empty input returns ``""``."""
    if not str(text or "").strip():
        return ""
    return translate_batch([text], target, source, fetcher=fetcher, timeout=timeout)[0]


__all__ = [
    "ENDPOINT",
    "MAX_BATCH_CHARS",
    "MAX_BATCH_TEXTS",
    "MAX_TEXT_CHARS",
    "PROVIDER_NAME",
    "translate_batch",
    "translate_text",
]
