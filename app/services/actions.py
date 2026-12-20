"""Validare și aplicare sigură a acțiunilor propuse de chat.

Răspunsul modelului este tratat ca date neîncrezute: nu se execută cod,
nu se aplică modificări înainte de confirmarea utilizatorului.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from typing import Any

ALLOWED_ACTIONS = {"replace_text", "set_style", "split_long_segments", "edit_segments", "tiktok_format"}
_STYLE_KEYS = {"font_name", "font_size", "color", "outline_color", "outline_width", "position", "karaoke"}


def _json_object(text: str) -> Any:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            raise ValueError("Răspunsul AI nu conține un obiect JSON valid.") from None
        return json.loads(match.group(0))


def parse_actions(payload: Any) -> list[dict[str, Any]]:
    """Extrage și validează lista albă de acțiuni din răspunsuri JSON/tool-call."""
    if isinstance(payload, str):
        payload = _json_object(payload)
    if isinstance(payload, dict) and "arguments" in payload:
        payload = payload["arguments"]
        if isinstance(payload, str):
            payload = _json_object(payload)
    if isinstance(payload, list):
        actions = payload
    elif isinstance(payload, dict):
        actions = payload.get("actions", [])
    else:
        raise ValueError("Acțiunile trebuie să fie într-un obiect JSON sau o listă.")
    if not isinstance(actions, list):
        raise ValueError("Câmpul actions trebuie să fie o listă.")
    validated = []
    for action in actions:
        if not isinstance(action, dict):
            raise ValueError("Fiecare acțiune trebuie să fie un obiect.")
        kind = action.get("type")
        if kind not in ALLOWED_ACTIONS:
            raise ValueError(f"Tip de acțiune nepermis: {kind!r}.")
        item = {"type": kind}
        if kind == "replace_text":
            find, replace = action.get("find"), action.get("replace")
            if not isinstance(find, str) or not find.strip() or not isinstance(replace, str):
                raise ValueError("replace_text necesită câmpurile find și replace.")
            item.update(
                find=find[:250], replace=replace[:500], add_to_dictionary=bool(action.get("add_to_dictionary", False))
            )
        elif kind == "set_style":
            values = action.get("style", {})
            if not isinstance(values, dict):
                raise ValueError("style trebuie să fie un obiect.")
            style = {key: values[key] for key in _STYLE_KEYS if key in values}
            if "font_size" in style:
                style["font_size"] = max(8, min(120, int(style["font_size"])))
            if "outline_width" in style:
                style["outline_width"] = max(0, min(10, float(style["outline_width"])))
            if "position" in style and style["position"] not in {"bottom", "center", "top"}:
                raise ValueError("Poziția trebuie să fie bottom, center sau top.")
            item["style"] = style
        elif kind == "split_long_segments":
            item["max_seconds"] = max(1.0, min(7.0, float(action.get("max_seconds", 5))))
        elif kind == "edit_segments":
            edits = action.get("segments", [])
            if not isinstance(edits, list) or len(edits) > 10_000:
                raise ValueError("edit_segments necesită o listă validă de segmente.")
            item["operation"] = str(action.get("operation", "shorten"))[:40]
            item["segments"] = [
                {"id": str(edit.get("id", ""))[:100], "text": str(edit.get("text", ""))[:2000]}
                for edit in edits
                if isinstance(edit, dict) and edit.get("id") is not None and isinstance(edit.get("text"), str)
            ]
        elif kind == "tiktok_format":
            item["style"] = {
                "font_size": max(8, min(120, int(action.get("font_size", 72)))),
                "color": str(action.get("color", "#FFFFFF"))[:20],
                "outline_color": str(action.get("outline_color", "#000000"))[:20],
                "outline_width": max(0, min(10, float(action.get("outline_width", 3)))),
                "position": "center",
                "karaoke": True,
            }
            raw_segments = action.get("segments", [])
            if not isinstance(raw_segments, list) or len(raw_segments) > 10_000:
                raise ValueError("tiktok_format necesită o listă validă de segmente.")
            item["segments"] = [
                {"id": str(segment.get("id", ""))[:100], "text": str(segment.get("text", ""))[:2000]}
                for segment in raw_segments
                if isinstance(segment, dict) and segment.get("id") is not None and isinstance(segment.get("text"), str)
            ]
        validated.append(item)
    return validated


def _split_segment(segment: dict[str, Any], max_seconds: float, counter: int) -> list[dict[str, Any]]:
    start, end = float(segment.get("start", 0)), float(segment.get("end", 0))
    text = str(segment.get("text", "")).strip()
    if end - start <= max_seconds or len(text.split()) < 2:
        return [deepcopy(segment)]
    words = re.findall(r"\S+", text)
    duration = max(0.001, end - start)
    target_parts = max(2, int((duration + max_seconds - 0.01) // max_seconds))
    chunks: list[list[str]] = [[]]
    for word in words:
        chunks[-1].append(word)
        if len(chunks) < target_parts and (
            word.endswith((".", "?", "!", ",", ";")) or len(chunks[-1]) >= len(words) / target_parts
        ):
            chunks.append([])
    chunks = [chunk for chunk in chunks if chunk]
    if len(chunks) <= 1:
        midpoint = max(1, len(words) // 2)
        chunks = [words[:midpoint], words[midpoint:]]
    weights = [max(1, len(" ".join(chunk))) for chunk in chunks]
    total = sum(weights)
    cursor = start
    result = []
    for index, (chunk, weight) in enumerate(zip(chunks, weights, strict=True)):
        next_time = end if index == len(chunks) - 1 else cursor + duration * weight / total
        item = deepcopy(segment)
        item["id"] = f"{segment.get('id', 'seg')}-s{counter + index}"
        item["start"], item["end"] = cursor, next_time
        item["text"] = " ".join(chunk)
        item["words"] = []
        result.append(item)
        cursor = next_time
    return result


def apply_actions(
    project: dict[str, Any], actions: list[dict[str, Any]]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Aplică acțiunile pe o copie și întoarce preview-ul; apelantul cere confirmarea."""
    updated = deepcopy(project)
    updated.setdefault("style", {})
    updated.setdefault("segments", [])
    changes = []
    for action in actions:
        kind = action["type"]
        if kind == "replace_text":
            find, replace = action["find"], action["replace"]
            for segment in updated["segments"]:
                old = str(segment.get("text", ""))
                new = re.sub(re.escape(find), lambda _, replacement=replace: replacement, old, flags=re.IGNORECASE)
                if new != old:
                    changes.append({"type": kind, "segment_id": segment.get("id"), "before": old, "after": new})
                    segment["text"] = new
        elif kind == "set_style":
            previous = deepcopy(updated["style"])
            updated["style"].update(action["style"])
            changes.append({"type": kind, "before": previous, "after": deepcopy(updated["style"])})
        elif kind == "split_long_segments":
            new_segments = []
            for index, segment in enumerate(updated["segments"]):
                split = _split_segment(segment, action["max_seconds"], index + 1)
                new_segments.extend(split)
                if len(split) > 1:
                    changes.append({"type": kind, "segment_id": segment.get("id"), "parts": len(split)})
            updated["segments"] = new_segments
        elif kind == "edit_segments":
            texts = {edit["id"]: edit["text"] for edit in action["segments"]}
            for segment in updated["segments"]:
                segment_id = str(segment.get("id", ""))
                if segment_id in texts and segment["text"] != texts[segment_id]:
                    changes.append(
                        {"type": kind, "segment_id": segment_id, "before": segment["text"], "after": texts[segment_id]}
                    )
                    segment["text"] = texts[segment_id]
        elif kind == "tiktok_format":
            previous = deepcopy(updated["style"])
            updated["style"].update(action["style"])
            texts = {
                str(item.get("id", "")): item.get("text")
                for item in action.get("segments", [])
                if isinstance(item, dict)
            }
            for segment in updated["segments"]:
                new_text = texts.get(str(segment.get("id", "")))
                if isinstance(new_text, str) and new_text != segment.get("text"):
                    changes.append(
                        {
                            "type": kind,
                            "segment_id": segment.get("id"),
                            "before": segment.get("text"),
                            "after": new_text,
                        }
                    )
                    segment["text"] = new_text
            changes.append({"type": kind, "before": previous, "after": deepcopy(updated["style"])})
    return updated, changes
