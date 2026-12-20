"""Integrarea lazy cu faster-whisper și extragerea audio din containere video."""

from __future__ import annotations

import contextlib
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.services.dictionary import apply_auto_corrections, prompt_terms
from app.services.segmentation import segment_words

MODEL_NAMES = {"tiny", "base", "small", "medium", "large-v3"}
VIDEO_SUFFIXES = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v"}
FFMPEG_INSTRUCTIONS = (
    "Fișierul este video, dar ffmpeg nu a fost găsit. Instalează ffmpeg și adaugă-l în PATH, apoi repornește aplicația."
)


def runtime_status() -> dict[str, Any]:
    ffmpeg = shutil.which("ffmpeg")
    try:
        import faster_whisper  # noqa: F401

        whisper_installed = True
    except ImportError:
        whisper_installed = False
    return {
        "ffmpeg": bool(ffmpeg),
        "ffmpeg_path": ffmpeg,
        "faster_whisper": whisper_installed,
        "models": sorted(MODEL_NAMES),
        "transcription_ready": whisper_installed,
    }


def prepare_audio(source: str | Path, work_dir: str | Path) -> tuple[Path, bool]:
    """Extrage mono/16 kHz WAV din video; returnează calea și dacă e temporar."""
    source = Path(source)
    if source.suffix.lower() not in VIDEO_SUFFIXES:
        return source, False
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(FFMPEG_INSTRUCTIONS)
    target = Path(work_dir) / f"{source.stem}-audio.wav"
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(source),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(target),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60 * 60,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Extragerea audio a depășit limita de o oră.") from exc
    if result.returncode != 0 or not target.exists():
        details = result.stderr.strip()[-1200:] or "ffmpeg nu a putut citi fișierul."
        raise RuntimeError(f"Eroare ffmpeg la extragerea audio: {details}")
    return target, True


def _load_model(model_name: str) -> Any:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "Lipsește faster-whisper. Rulează `pip install -r requirements.txt` și repornește aplicația."
        ) from exc
    if model_name not in MODEL_NAMES:
        model_name = "base"
    try:
        return WhisperModel(model_name, device="cuda", compute_type="float16")
    except Exception:  # noqa: BLE001 — orice eroare de inițializare CUDA încearcă fallback CPU.
        # Încercarea CUDA poate eșua dacă driverul lipsește; CPU int8 este fallback-ul suportat.
        try:
            return WhisperModel(model_name, device="cpu", compute_type="int8")
        except Exception as exc:
            raise RuntimeError(f"Nu s-a putut inițializa modelul Whisper «{model_name}»: {exc}") from exc


def transcribe_file(
    source: str | Path,
    *,
    model_name: str = "base",
    language: str = "auto",
    use_vad: bool = True,
    word_timestamps: bool = True,
    project_id: str = "",
    db_path: str | Path | None = None,
    progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Execută transcrierea și convertește rezultatul în segmentele editorului."""
    source = Path(source)
    if not source.exists():
        raise RuntimeError("Fișierul audio/video nu mai există.")
    if source.suffix.lower() in VIDEO_SUFFIXES and not shutil.which("ffmpeg"):
        raise RuntimeError(FFMPEG_INSTRUCTIONS)
    model_name = model_name if model_name in MODEL_NAMES else "base"
    if progress:
        progress(3, f"Se încarcă modelul {model_name} (prima pornire poate descărca fișierele modelului)…")
    model = _load_model(model_name)
    if progress:
        progress(10, "Modelul este pregătit; se verifică fișierul audio…")
    audio_path, is_temp = prepare_audio(source, source.parent)
    terms = prompt_terms(language=language, db_path=db_path)
    prompt = ("Termeni și nume proprii: " + ", ".join(terms[:80]))[:1200] if terms else None
    detected_language = None
    try:
        if progress:
            progress(15, "Transcrierea a început…")
        options: dict[str, Any] = {
            "language": None if language in ("", "auto", None) else language,
            "vad_filter": bool(use_vad),
            "word_timestamps": bool(word_timestamps),
            "initial_prompt": prompt,
            "hotwords": ", ".join(terms[:100]) if terms else None,
        }
        # Versiunile anterioare faster-whisper nu cunosc parametrul hotwords.
        if options["hotwords"] is None:
            options.pop("hotwords")
        try:
            segment_iter, info = model.transcribe(str(audio_path), **options)
        except TypeError as exc:
            if "hotwords" not in str(exc):
                raise
            options.pop("hotwords", None)
            segment_iter, info = model.transcribe(str(audio_path), **options)
        detected_language = getattr(info, "language", None)
        duration = float(getattr(info, "duration", 0) or 0)
        raw_words: list[dict[str, Any]] = []
        transcript_parts: list[str] = []
        for item in segment_iter:
            text = str(getattr(item, "text", "")).strip()
            if text:
                transcript_parts.append(text)
            item_words = getattr(item, "words", None) or []
            if item_words:
                for word in item_words:
                    raw_words.append(
                        {
                            "start": float(getattr(word, "start", 0)),
                            "end": float(getattr(word, "end", getattr(word, "start", 0))),
                            "text": str(getattr(word, "word", "")).strip(),
                            "probability": float(getattr(word, "probability", 1.0)),
                        }
                    )
            else:
                # Păstrează rezultatul chiar dacă backend-ul nu furnizează word alignment.
                piece = text.split()
                if piece:
                    begin, finish = float(getattr(item, "start", 0)), float(getattr(item, "end", 0))
                    span = max(0.001, finish - begin)
                    for index, token in enumerate(piece):
                        raw_words.append(
                            {
                                "start": begin + span * index / len(piece),
                                "end": begin + span * (index + 1) / len(piece),
                                "text": token,
                                "probability": None,
                            }
                        )
            if progress and duration:
                percent = min(88, 15 + int(float(getattr(item, "end", 0)) / duration * 73))
                progress(percent, f"Transcriere în curs… {percent}%")
        segments = segment_words(raw_words)
        for segment in segments:
            language_for_rules = detected_language or language or "auto"
            updated, annotations = apply_auto_corrections(
                segment["text"],
                language=language_for_rules,
                project_id=project_id,
                db_path=db_path,
            )
            segment["text"] = updated
            segment["auto_corrections"] = annotations
        if progress:
            progress(96, "Se salvează rezultatele…")
        return {
            "segments": segments,
            "text": " ".join(transcript_parts),
            "language": detected_language or language or "auto",
            "duration": duration or (max((segment["end"] for segment in segments), default=0)),
            "model": model_name,
            "initial_prompt_terms": terms,
        }
    finally:
        if is_temp:
            with contextlib.suppress(OSError):
                audio_path.unlink(missing_ok=True)
