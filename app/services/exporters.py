"""Export SRT, WebVTT, ASS, TXT și JSON fără dependențe externe."""

from __future__ import annotations

import json
import re
from typing import Any

from app.services.segmentation import wrap_lines


def _subtitle_text(segment: dict[str, Any]) -> str:
    """Exportă text editat cu aceeași limită de lățime ca segmentarea inițială."""
    text = str(segment.get("text", "")).replace("\r\n", " ").replace("\n", " ").strip()
    return "\n".join(wrap_lines(text, max_chars=42))


def timestamp(seconds: float, separator: str = ",") -> str:
    """Formatează un timp și rotunjește corect milisecundele."""
    total_ms = max(0, round(float(seconds) * 1000))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{millis:03d}"


def to_srt(segments: list[dict[str, Any]]) -> str:
    blocks = []
    for index, segment in enumerate(segments, 1):
        text = _subtitle_text(segment)
        blocks.append(f"{index}\n{timestamp(segment.get('start', 0))} --> {timestamp(segment.get('end', 0))}\n{text}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def to_vtt(segments: list[dict[str, Any]]) -> str:
    blocks = ["WEBVTT", ""]
    for segment in segments:
        text = _subtitle_text(segment)
        blocks.append(
            f"{timestamp(segment.get('start', 0), '.')} --> {timestamp(segment.get('end', 0), '.')}\n{text}\n"
        )
    return "\n".join(blocks).rstrip() + "\n"


def _ass_color(value: str, default: str = "#FFFFFF") -> str:
    """Converte #RRGGBB (sau &HAABBGGRR) în format ASS &HAABBGGRR."""
    value = str(value or default).strip()
    if re.fullmatch(r"&H[0-9A-Fa-f]{8}", value):
        return value.upper()
    match = re.fullmatch(r"#?([0-9A-Fa-f]{6})", value)
    if not match:
        value = default
        match = re.fullmatch(r"#?([0-9A-Fa-f]{6})", value)
    red, green, blue = match.group(1)[0:2], match.group(1)[2:4], match.group(1)[4:6]
    return f"&H00{blue.upper()}{green.upper()}{red.upper()}"


def _ass_text(text: str) -> str:
    return str(text).replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").replace("\n", "\\N")


def to_ass(segments: list[dict[str, Any]], style: dict[str, Any] | None = None) -> str:
    style = style or {}
    font = str(style.get("font_name", "Arial")).replace(",", " ")
    size = max(8, min(120, int(style.get("font_size", 48))))
    primary = _ass_color(style.get("color", "#FFFFFF"))
    outline_color = _ass_color(style.get("outline_color", "#000000"))
    outline = max(0, min(10, float(style.get("outline_width", 2))))
    position = str(style.get("position", "bottom")).lower()
    alignment = {"bottom": 2, "center": 5, "top": 8}.get(position, 2)
    karaoke = bool(style.get("karaoke", False))
    header = [
        "[Script Info]",
        "; AutoSub-Learn — export ASS",
        "ScriptType: v4.00+",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "\n[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{font},{size},{primary},&H0000FFFF,{outline_color},&H80000000,0,0,0,0,100,100,0,0,1,{outline},0,{alignment},40,40,35,1",
        "\n[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    events = []
    for segment in segments:
        words = segment.get("words") or []
        if karaoke and words:
            pieces = []
            for word in words:
                duration = max(1, round((float(word.get("end", 0)) - float(word.get("start", 0))) * 100))
                pieces.append(f"{{\\k{duration}}}{_ass_text(str(word.get('text', '')).strip())}")
            ass_text = " ".join(piece for piece in pieces if piece)
        else:
            ass_text = _ass_text(_subtitle_text(segment))
        start = timestamp(segment.get("start", 0), ".")[:-1]
        end = timestamp(segment.get("end", 0), ".")[:-1]
        events.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{ass_text}")
    return "\n".join(header + events) + "\n"


def to_txt(segments: list[dict[str, Any]]) -> str:
    text = "\n".join(str(segment.get("text", "")).strip() for segment in segments)
    return text + ("\n" if text else "")


def to_json(segments: list[dict[str, Any]], metadata: dict[str, Any] | None = None) -> str:
    payload: dict[str, Any] = {"segments": segments}
    if metadata:
        payload["metadata"] = metadata
    return json.dumps(payload, ensure_ascii=False, indent=2)


def export_subtitles(
    format_name: str,
    segments: list[dict[str, Any]],
    *,
    style: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Întoarce conținutul și MIME type-ul pentru formatul cerut."""
    format_name = format_name.lower().lstrip(".")
    exporters = {
        "srt": (to_srt, "application/x-subrip; charset=utf-8"),
        "vtt": (to_vtt, "text/vtt; charset=utf-8"),
        "ass": (lambda value: to_ass(value, style), "text/x-ssa; charset=utf-8"),
        "txt": (to_txt, "text/plain; charset=utf-8"),
        "json": (lambda value: to_json(value, metadata), "application/json; charset=utf-8"),
    }
    if format_name not in exporters:
        raise ValueError(f"Format neacceptat: {format_name}")
    exporter, content_type = exporters[format_name]
    return exporter(segments), content_type
