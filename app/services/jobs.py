"""Starea tranzitorie a joburilor și executorul de transcriere în fundal."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import RLock
from typing import Any
from uuid import uuid4

from app.services.projects import get_project, save_project
from app.services.transcription import transcribe_file

_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="autosub-transcribe")
_LOCK = RLock()
_JOBS: dict[str, dict[str, Any]] = {}


def _publish(job_id: str, status: str, progress: int, message: str, **extra: Any) -> None:
    with _LOCK:
        job = _JOBS.setdefault(job_id, {"id": job_id})
        job.update({"status": status, "progress": max(0, min(100, int(progress))), "message": message, **extra})


def get_job(job_id: str) -> dict[str, Any] | None:
    with _LOCK:
        job = _JOBS.get(job_id)
        return dict(job) if job else None


def start_transcription(project_id: str, options: dict[str, Any]) -> dict[str, Any]:
    project = get_project(project_id)
    if not project:
        raise ValueError("Proiectul nu a fost găsit.")
    job_id = str(uuid4())
    _publish(job_id, "queued", 0, "În coada de transcriere…", project_id=project_id)
    project["status"] = "queued"
    save_project(project)

    def run() -> None:
        _publish(job_id, "running", 1, "Pornesc motorul de transcriere…")
        current = get_project(project_id)
        if not current:
            _publish(job_id, "error", 100, "Proiectul nu mai există.", error="Proiectul nu mai există.")
            return
        try:
            result = transcribe_file(
                current["media_path"],
                model_name=options.get("model", current.get("model", "base")),
                language=options.get("language", current.get("language", "auto")),
                use_vad=options.get("vad", True),
                word_timestamps=options.get("word_timestamps", True),
                project_id=project_id,
                progress=lambda percent, message: _publish(job_id, "running", percent, message),
            )
            current["segments"] = result["segments"]
            # Baza pentru diff trebuie să includă și regulile automate deja aplicate.
            # Astfel, simplul buton „Salvează corecțiile” nu confirmă din nou o regulă AI.
            current["baseline_text"] = " ".join(segment.get("text", "") for segment in result["segments"])
            current["language"] = result["language"]
            current["model"] = result["model"]
            current["duration"] = result["duration"]
            current["initial_prompt_terms"] = result["initial_prompt_terms"]
            current["status"] = "complete"
            save_project(current)
            _publish(
                job_id,
                "complete",
                100,
                "Transcriere finalizată.",
                result={"project_id": project_id, "segments": len(result["segments"])},
            )
        except Exception as exc:  # noqa: BLE001 — eroarea jobului trebuie publicată în UI.
            current["status"] = "error"
            current["error"] = str(exc)
            save_project(current)
            _publish(job_id, "error", 100, str(exc), error=str(exc))

    _EXECUTOR.submit(run)
    return {"job_id": job_id, "project_id": project_id, "status": "queued"}
