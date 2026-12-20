"""Reguli de segmentare pentru subtitrări lizibile și sincronizate."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

_SENTENCE_END = re.compile(r"[.!?…][\"'’”)]*$")  # noqa: RUF001 — acceptăm apostrofuri și ghilimele tipografice.
_CLAUSE_END = re.compile(r"[,;:][\"'’”)]*$")  # noqa: RUF001 — acceptăm apostrofuri și ghilimele tipografice.


def _text_of(word: dict[str, Any]) -> str:
    return str(word.get("text", "")).strip()


def _join_words(words: Iterable[dict[str, Any]]) -> str:
    """Lipește token-urile Whisper fără spațiu incorect înaintea punctuației."""
    output = ""
    for word in words:
        token = _text_of(word)
        if not token:
            continue
        if not output:
            output = token
        elif re.match(r"^[,.;:!?…%)\]}]", token) or output.endswith(("(", "[", "{")):
            output += token
        else:
            output += " " + token
    return output


def wrap_lines(text: str, max_chars: int = 42) -> list[str]:
    """Împarte textul la spații; fragmentează și token-urile neobișnuit de lungi."""
    lines: list[str] = []
    current = ""
    for token in text.split():
        chunks = [token[i : i + max_chars] for i in range(0, len(token), max_chars)] or [token]
        for chunk in chunks:
            if not current:
                current = chunk
            elif len(current) + 1 + len(chunk) <= max_chars:
                current += " " + chunk
            else:
                lines.append(current)
                current = chunk
    if current:
        lines.append(current)
    return lines


def _duration(words: list[dict[str, Any]]) -> float:
    if not words:
        return 0.0
    start = float(words[0].get("start", 0.0))
    end = float(words[-1].get("end", start))
    return max(0.0, end - start)


def _build_segment(words: list[dict[str, Any]], index: int) -> dict[str, Any]:
    text = _join_words(words)
    start = float(words[0].get("start", 0.0))
    end = float(words[-1].get("end", start))
    probabilities = [float(word["probability"]) for word in words if word.get("probability") is not None]
    return {
        "id": f"seg-{index}",
        "start": max(0.0, start),
        "end": max(start, end),
        "text": text,
        "confidence": sum(probabilities) / len(probabilities) if probabilities else None,
        "words": [
            {
                "start": float(word.get("start", start)),
                "end": float(word.get("end", word.get("start", start))),
                "text": _text_of(word),
                "probability": word.get("probability"),
            }
            for word in words
        ],
        "auto_corrections": [],
    }


def segment_words(
    words: Iterable[dict[str, Any]],
    *,
    max_chars: int = 42,
    max_lines: int = 2,
    min_duration: float = 1.0,
    max_duration: float = 7.0,
    max_cps: float = 17.0,
) -> list[dict[str, Any]]:
    """Grupează cuvintele Whisper după lungime, timp, CPS și punctuație.

    Limitele CPS și durata minimă depind de timpii audio reali. Când o silabă
    foarte scurtă face regulile incompatibile, segmentul păstrează sincronizarea;
    nu sunt inventate cuvinte sau pauze. Editorul afișează în continuare timpii.
    """
    clean = [word for word in words if _text_of(word)]
    if not clean:
        return []

    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []

    def flush() -> None:
        nonlocal current
        if current:
            groups.append(current)
            current = []

    for word in clean:
        candidate = [*current, word]
        candidate_text = _join_words(candidate)
        candidate_lines = wrap_lines(candidate_text, max_chars)
        span = _duration(candidate)
        over_limit = bool(current) and (
            len(candidate_lines) > max_lines
            or span > max_duration
            or (span >= min_duration and len(candidate_text) / max(span, 0.001) > max_cps)
        )
        if over_limit:
            flush()
            candidate = [word]
            candidate_text = _join_words(candidate)

        current.append(word)
        duration = _duration(current)
        text = _join_words(current)
        if len(wrap_lines(text, max_chars)) > max_lines or duration >= max_duration:
            flush()
            continue
        if (_SENTENCE_END.search(text) and duration >= min_duration * 0.65) or (
            _CLAUSE_END.search(text) and duration >= min_duration
        ):
            flush()

    flush()
    segments = [_build_segment(group, index + 1) for index, group in enumerate(groups)]

    # Extinde numai în spațiul liber disponibil; nu schimbă durata audio a vorbirii.
    for index, segment in enumerate(segments):
        start = segment["start"]
        next_start = segments[index + 1]["start"] if index + 1 < len(segments) else float("inf")
        text = segment["text"]
        desired = max(min_duration, len(text) / max(max_cps, 0.1))
        desired = min(max_duration, desired)
        safe_end = min(start + desired, next_start) if next_start > start else segment["end"]
        segment["end"] = max(segment["end"], safe_end)
        segment["end"] = min(segment["end"], start + max_duration)
        segment["lines"] = wrap_lines(text, max_chars)
    return segments


def segment_text(
    text: str,
    start: float = 0.0,
    end: float | None = None,
    *,
    max_chars: int = 42,
    max_lines: int = 2,
    min_duration: float = 1.0,
    max_duration: float = 7.0,
    max_cps: float = 17.0,
) -> list[dict[str, Any]]:
    """Segmentare de rezervă pentru texte fără word timestamps.

    Timpul fiecărui cuvânt este estimat proporțional cu numărul de caractere;
    transcrierea Whisper folosește în mod normal `segment_words` cu aliniere reală.
    """
    tokens = re.findall(r"\S+", text.strip())
    if not tokens:
        return []
    finish = float(end if end is not None else start + max(1.0, len(text) / max_cps))
    span = max(0.01, finish - start)
    weights = [max(1, len(token)) for token in tokens]
    total = sum(weights)
    cursor = float(start)
    words: list[dict[str, Any]] = []
    for token, weight in zip(tokens, weights, strict=True):
        word_end = cursor + span * weight / total
        words.append({"start": cursor, "end": word_end, "text": token})
        cursor = word_end
    return segment_words(
        words,
        max_chars=max_chars,
        max_lines=max_lines,
        min_duration=min_duration,
        max_duration=max_duration,
        max_cps=max_cps,
    )
