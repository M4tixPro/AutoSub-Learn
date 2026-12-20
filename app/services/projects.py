"""Persistența simplă a proiectelor în profilul local al utilizatorului."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.config import projects_dir

_ID_RE = re.compile(r"^[a-f0-9-]{20,40}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def project_path(project_id: str) -> Path:
    if not _ID_RE.fullmatch(project_id):
        raise ValueError("ID de proiect invalid.")
    return projects_dir() / f"{project_id}.json"


def create_project(
    name: str, source_name: str, media_path: str, *, language: str = "auto", model: str = "base"
) -> dict[str, Any]:
    project_id = str(uuid4())
    project = {
        "id": project_id,
        "name": name or source_name,
        "source_name": source_name,
        "media_path": media_path,
        "language": language,
        "model": model,
        "status": "queued",
        "segments": [],
        "baseline_text": "",
        "style": {
            "font_name": "Arial",
            "font_size": 48,
            "color": "#FFFFFF",
            "outline_color": "#000000",
            "outline_width": 2,
            "position": "bottom",
            "karaoke": False,
        },
        "created_at": _now(),
        "updated_at": _now(),
    }
    save_project(project)
    return project


def save_project(project: dict[str, Any]) -> dict[str, Any]:
    project = dict(project)
    project["updated_at"] = _now()
    path = project_path(str(project.get("id", "")))
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return project


def get_project(project_id: str) -> dict[str, Any] | None:
    try:
        path = project_path(project_id)
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    except (ValueError, OSError, json.JSONDecodeError):
        return None


def list_projects() -> list[dict[str, Any]]:
    result = []
    for path in projects_dir().glob("*.json"):
        try:
            project = json.loads(path.read_text(encoding="utf-8"))
            project.pop("media_path", None)
            project["segment_count"] = len(project.get("segments", []))
            result.append(project)
        except (OSError, json.JSONDecodeError):
            continue
    return sorted(result, key=lambda project: project.get("updated_at", ""), reverse=True)
