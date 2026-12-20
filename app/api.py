"""Rutele API ale aplicației locale AutoSub-Learn."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
from mimetypes import guess_type
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, Body, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse

from app.config import (
    data_dir,
    load_settings,
    public_settings,
    update_settings,
    uploads_dir,
)
from app.services import dictionary
from app.services.actions import apply_actions, parse_actions
from app.services.chat import propose_actions
from app.services.exporters import export_subtitles
from app.services.jobs import get_job, start_transcription
from app.services.projects import (
    create_project,
    get_project,
    list_projects,
    project_path,
    save_project,
)
from app.services.transcription import runtime_status

router = APIRouter(prefix="/api")
_ALLOWED_UPLOADS = {".mp3", ".wav", ".m4a", ".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v"}


def _project_or_404(project_id: str) -> dict[str, Any]:
    project = get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Proiectul nu a fost găsit.")
    return project


def _project_view(project: dict[str, Any]) -> dict[str, Any]:
    view = dict(project)
    view.pop("media_path", None)
    view["media_url"] = f"/api/projects/{project['id']}/media" if project.get("media_path") else None
    return view


@router.get("/status")
def status() -> dict[str, Any]:
    runtime = runtime_status()
    settings = load_settings()
    return {
        **runtime,
        "app": "AutoSub-Learn",
        "version": "0.1.0",
        "data_dir": str(data_dir()),
        "chat_configured": any(item["configured"] for item in public_settings(settings)["providers"].values()),
    }


@router.get("/settings")
def get_settings() -> dict[str, Any]:
    return public_settings()


@router.put("/settings")
def put_settings(changes: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        return update_settings(changes)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/projects")
def projects() -> list[dict[str, Any]]:
    return list_projects()


@router.post("/projects", status_code=202)
async def upload_project(
    file: UploadFile = File(...),
    name: str = Form(""),
    model: str = Form("base"),
    language: str = Form("auto"),
    vad: bool = Form(True),
    word_timestamps: bool = Form(True),
) -> dict[str, Any]:
    original_name = Path(file.filename or "audio.wav").name
    suffix = Path(original_name).suffix.lower()
    if suffix not in _ALLOWED_UPLOADS:
        raise HTTPException(
            status_code=415, detail="Format neacceptat. Folosește MP3, WAV, M4A, MP4, MKV sau un format video comun."
        )
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", original_name).strip("._") or f"media{suffix}"
    destination = uploads_dir() / f"{uuid4()}_{safe_name}"
    try:
        with destination.open("wb") as target:
            while chunk := await file.read(1024 * 1024):
                target.write(chunk)
    except OSError as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Nu am putut salva fișierul: {exc}") from exc
    finally:
        await file.close()
    project = create_project(
        name.strip() or Path(original_name).stem, original_name, str(destination), language=language, model=model
    )
    try:
        job = start_transcription(
            project["id"], {"model": model, "language": language, "vad": vad, "word_timestamps": word_timestamps}
        )
    except Exception as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Nu am putut porni transcrierea: {exc}") from exc
    return {"project": _project_view(project), "job": job}


@router.get("/projects/{project_id}")
def project_detail(project_id: str) -> dict[str, Any]:
    return _project_view(_project_or_404(project_id))


@router.put("/projects/{project_id}")
def update_project(project_id: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    project = _project_or_404(project_id)
    if "segments" in body:
        if not isinstance(body["segments"], list) or len(body["segments"]) > 100_000:
            raise HTTPException(status_code=422, detail="Lista de segmente nu este validă.")
        cleaned = []
        for index, item in enumerate(body["segments"]):
            if not isinstance(item, dict):
                raise HTTPException(status_code=422, detail=f"Segmentul {index + 1} nu este valid.")
            try:
                start = max(0.0, float(item.get("start", 0)))
                end = max(start, float(item.get("end", start)))
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=422, detail=f"Timpi invalizi la segmentul {index + 1}.") from exc
            cleaned.append(
                {
                    **item,
                    "id": str(item.get("id") or f"seg-{index + 1}"),
                    "start": start,
                    "end": end,
                    "text": str(item.get("text", ""))[:5000],
                }
            )
        project["segments"] = cleaned
    if "style" in body and isinstance(body["style"], dict):
        allowed = {"font_name", "font_size", "color", "outline_color", "outline_width", "position", "karaoke"}
        project["style"] = {
            **project.get("style", {}),
            **{key: body["style"][key] for key in allowed if key in body["style"]},
        }
    if "name" in body:
        project["name"] = str(body["name"])[:200]
    return _project_view(save_project(project))


@router.post("/projects/{project_id}/transcribe", status_code=202)
def retranscribe(project_id: str, body: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    project = _project_or_404(project_id)
    try:
        return start_transcription(
            project_id, body or {"model": project.get("model", "base"), "language": project.get("language", "auto")}
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/projects/{project_id}/media")
def project_media(project_id: str) -> FileResponse:
    project = _project_or_404(project_id)
    path = Path(project.get("media_path", ""))
    try:
        path.resolve().relative_to(uploads_dir().resolve())
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=404, detail="Fișierul media nu este disponibil.") from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Fișierul media nu a fost găsit.")
    return FileResponse(
        path,
        media_type=guess_type(path.name)[0] or "application/octet-stream",
        headers={"Content-Disposition": "inline"},
    )


@router.delete("/projects/{project_id}")
def delete_project(project_id: str) -> dict[str, bool]:
    project = _project_or_404(project_id)
    path = Path(project.get("media_path", ""))
    with contextlib.suppress(ValueError, OSError):
        path.resolve().relative_to(uploads_dir().resolve())
        path.unlink(missing_ok=True)
    with contextlib.suppress(ValueError, OSError):
        project_path(project_id).unlink(missing_ok=True)
    return {"deleted": True}


@router.get("/jobs/{job_id}")
def job_detail(job_id: str) -> dict[str, Any]:
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Jobul nu a fost găsit.")
    return job


@router.get("/jobs/{job_id}/events")
async def job_events(job_id: str) -> StreamingResponse:
    if not get_job(job_id):
        raise HTTPException(status_code=404, detail="Jobul nu a fost găsit.")

    async def event_stream():
        last = None
        while True:
            job = get_job(job_id)
            if not job:
                yield 'event: error\ndata: {"message":"Jobul nu a fost găsit."}\n\n'
                return
            serialized = json.dumps(job, ensure_ascii=False)
            if serialized != last:
                yield f"data: {serialized}\n\n"
                last = serialized
            if job.get("status") in {"complete", "error"}:
                return
            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


@router.get("/projects/{project_id}/export/{format_name}")
def export_project(project_id: str, format_name: str) -> Response:
    project = _project_or_404(project_id)
    try:
        content, content_type = export_subtitles(
            format_name,
            project.get("segments", []),
            style=project.get("style", {}),
            metadata={"title": project.get("name"), "language": project.get("language"), "model": project.get("model")},
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    safe_title = re.sub(r"[^A-Za-z0-9._-]+", "_", project.get("name", "subtitles")).strip("._") or "subtitles"
    return Response(
        content=content.encode("utf-8"),
        media_type=content_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(safe_title)}.{format_name.lower()}"},
    )


@router.post("/projects/{project_id}/corrections")
def save_corrections(project_id: str, body: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    project = _project_or_404(project_id)
    original = str(body.get("original_text", project.get("baseline_text", "")))
    corrected = str(body.get("corrected_text", " ".join(item.get("text", "") for item in project.get("segments", []))))
    language = str(body.get("language", project.get("language", "auto")))
    confidence = body.get("confidence")
    if confidence is None:
        probabilities = [
            float(word["probability"])
            for segment in project.get("segments", [])
            for word in segment.get("words", [])
            if isinstance(word, dict) and word.get("probability") is not None
        ]
        confidence = sum(probabilities) / len(probabilities) if probabilities else 1.0
    try:
        confidence = max(0.0, min(1.0, float(confidence)))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Scorul de încredere trebuie să fie între 0 și 1.") from exc
    learned_keys = set(map(str, project.get("learned_correction_keys", [])))
    learned = dictionary.learn_from_text(
        original,
        corrected,
        language=language,
        confidence=confidence,
        skip_keys=learned_keys,
    )
    if learned:
        learned_keys.update(dictionary.learning_key(item["wrong"], item["correct"], language) for item in learned)
        project["learned_correction_keys"] = sorted(learned_keys)
        save_project(project)
    return {
        "learned": learned,
        "stats": dictionary.dictionary_stats(),
        "message": f"Am salvat {len(learned)} corecții din diferențele găsite.",
    }


@router.post("/projects/{project_id}/undo-correction")
def undo_auto_correction(project_id: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    project = _project_or_404(project_id)
    event_id = str(body.get("event_id", ""))
    segment_id = str(body.get("segment_id", ""))
    annotation = None
    for segment in project.get("segments", []):
        if str(segment.get("id")) == segment_id:
            annotation = next(
                (item for item in segment.get("auto_corrections", []) if item.get("event_id") == event_id), None
            )
            if annotation:
                segment["text"] = str(segment.get("text", "")).replace(
                    annotation.get("correct", ""), annotation.get("wrong", ""), 1
                )
                segment["auto_corrections"] = [
                    item for item in segment.get("auto_corrections", []) if item.get("event_id") != event_id
                ]
                break
    if annotation:
        dictionary.undo_application(event_id)
        save_project(project)
    return _project_view(project)


@router.get("/dictionary")
def get_dictionary(q: str = "", language: str | None = None) -> dict[str, Any]:
    return {"entries": dictionary.list_corrections(query=q, language=language), "stats": dictionary.dictionary_stats()}


@router.get("/dictionary/export")
def download_dictionary(format_name: str = "json") -> Response:
    try:
        content, content_type = dictionary.export_dictionary(format_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    extension = "csv" if format_name.lower() == "csv" else "json"
    return Response(
        content=content.encode("utf-8"),
        media_type=content_type,
        headers={"Content-Disposition": f"attachment; filename=autosub-dictionary.{extension}"},
    )


@router.post("/dictionary/import")
async def upload_dictionary(file: UploadFile = File(...)) -> dict[str, Any]:
    format_name = Path(file.filename or "dictionary.json").suffix.lower().lstrip(".")
    if format_name not in {"json", "csv"}:
        raise HTTPException(status_code=415, detail="Importul acceptă JSON sau CSV.")
    raw = await file.read(5 * 1024 * 1024 + 1)
    await file.close()
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Fișierul depășește limita de 5 MB.")
    try:
        count = dictionary.import_dictionary(raw.decode("utf-8-sig"), format_name)
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail=f"Fișierul de dicționar nu este valid: {exc}") from exc
    return {"imported": count, "stats": dictionary.dictionary_stats()}


@router.patch("/dictionary/{correction_id}")
def patch_dictionary_entry(correction_id: int, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        updated = dictionary.update_correction(correction_id, body)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Intrarea nu a fost găsită sau nu există modificări.")
    entry = next((item for item in dictionary.list_corrections() if item["id"] == correction_id), None)
    return {"entry": entry}


@router.delete("/dictionary/{correction_id}")
def remove_dictionary_entry(correction_id: int) -> dict[str, bool]:
    if not dictionary.delete_correction(correction_id):
        raise HTTPException(status_code=404, detail="Intrarea nu a fost găsită.")
    return {"deleted": True}


@router.post("/dictionary/applications/{event_id}/undo")
def undo_dictionary_application(event_id: str) -> dict[str, bool]:
    if not dictionary.undo_application(event_id):
        raise HTTPException(status_code=404, detail="Aplicarea automată nu a fost găsită.")
    return {"undone": True}


@router.post("/chat/{project_id}")
def chat(project_id: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    project = _project_or_404(project_id)
    prompt = str(body.get("message", "")).strip()
    if not prompt:
        raise HTTPException(status_code=422, detail="Scrie o comandă sau o întrebare pentru chat.")
    if len(prompt) > 5000:
        raise HTTPException(status_code=413, detail="Mesajul depășește limita de 5.000 de caractere.")
    context = {
        "project": {key: project.get(key) for key in ("id", "name", "language", "model", "style")},
        "segments": [
            {"id": item.get("id"), "start": item.get("start"), "end": item.get("end"), "text": item.get("text")}
            for item in project.get("segments", [])[:200]
        ],
        "dictionary": [
            {"wrong": item["wrong"], "correct": item["correct"], "frequency": item["frequency"]}
            for item in dictionary.list_corrections()[:50]
        ],
    }
    try:
        result = propose_actions(prompt, context, provider=body.get("provider"))
        actions = parse_actions(result.get("actions", []))
        preview, changes = apply_actions(project, actions)
        result.update({"actions": actions, "changes": changes, "preview": _project_view(preview) if changes else None})
    except (TypeError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    else:
        return result


@router.post("/projects/{project_id}/apply-chat")
def apply_chat(project_id: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    project = _project_or_404(project_id)
    try:
        actions = parse_actions(body.get("actions", []))
        updated, changes = apply_actions(project, actions)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    for action in actions:
        if action["type"] == "replace_text" and action.get("add_to_dictionary"):
            dictionary.record_correction(action["find"], action["replace"], language=project.get("language", "auto"))
    save_project(updated)
    return {"project": _project_view(updated), "changes": changes}
