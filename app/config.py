"""Configurare și căi locale pentru AutoSub-Learn.

Cheile și datele utilizatorului rămân în profilul sistemului de operare,
nu în directorul repository-ului.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
from pathlib import Path
from threading import RLock
from typing import Any
from urllib.parse import urlparse

_CONFIG_LOCK = RLock()


def data_dir() -> Path:
    """Întoarce directorul de date sau override-ul pentru teste/deployment."""
    override = os.environ.get("AUTOSUB_DATA_DIR")
    if override:
        path = Path(override).expanduser()
    elif sys.platform == "win32":
        root = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        path = (
            Path(root).expanduser() / "AutoSub-Learn" if root else Path.home() / "AppData" / "Local" / "AutoSub-Learn"
        )
    else:
        root = os.environ.get("XDG_DATA_HOME")
        path = Path(root).expanduser() / "AutoSub-Learn" if root else Path.home() / ".local" / "share" / "AutoSub-Learn"
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings_path() -> Path:
    return data_dir() / "settings.json"


def database_path() -> Path:
    return data_dir() / "dictionary.sqlite3"


def projects_dir() -> Path:
    path = data_dir() / "projects"
    path.mkdir(parents=True, exist_ok=True)
    return path


def uploads_dir() -> Path:
    path = data_dir() / "uploads"
    path.mkdir(parents=True, exist_ok=True)
    return path


def is_local_compatible_url(base_url: str) -> bool:
    """Permite endpoint OpenAI-compatibil fără cheie numai pe loopback."""
    try:
        parsed = urlparse(str(base_url))
    except ValueError:
        return False
    return parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}


def default_settings() -> dict[str, Any]:
    return {
        "theme": "dark",
        "min_confirmations": 2,
        "context_matching": False,
        "default_model": "base",
        "default_language": "auto",
        "providers": {
            "gemini": {
                "api_key": "",
                "model": "gemini-2.0-flash",
                "base_url": "https://generativelanguage.googleapis.com/v1beta",
            },
            "nvidia": {
                "api_key": "",
                "model": "meta/llama-3.1-70b-instruct",
                "base_url": "https://integrate.api.nvidia.com/v1",
            },
            "anthropic": {
                "api_key": "",
                "model": "claude-3-5-sonnet-20241022",
                "base_url": "https://api.anthropic.com",
            },
            "openai_compatible": {"api_key": "", "model": "llama3.1", "base_url": ""},
        },
    }


def load_settings() -> dict[str, Any]:
    """Încarcă setările cu fallback-uri sigure pentru fișiere parțiale/vechi."""
    with _CONFIG_LOCK:
        defaults = default_settings()
        path = settings_path()
        if not path.exists():
            return defaults
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return defaults
        if not isinstance(saved, dict):
            return defaults
        result = {**defaults, **saved}
        saved_providers = saved.get("providers", {})
        result["providers"] = {
            name: {
                **defaults["providers"][name],
                **(saved_providers.get(name, {}) if isinstance(saved_providers, dict) else {}),
            }
            for name in defaults["providers"]
        }
        try:
            result["min_confirmations"] = max(1, min(100, int(result["min_confirmations"])))
        except (TypeError, ValueError):
            result["min_confirmations"] = 2
        if result.get("theme") not in {"dark", "light"}:
            result["theme"] = "dark"
        return result


def save_settings(settings: dict[str, Any]) -> None:
    """Scrie atomic setările locale, cu permisiuni restrictive unde sunt suportate."""
    with _CONFIG_LOCK:
        path = settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
        with contextlib.suppress(OSError):
            os.chmod(temporary, 0o600)
        temporary.replace(path)


def public_settings(settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """Versiunea API a configurării; nu expune niciodată cheile API."""
    config = settings or load_settings()
    providers = {}
    for name, value in config.get("providers", {}).items():
        base_url = str(value.get("base_url", ""))
        local_compatible = name == "openai_compatible" and is_local_compatible_url(base_url)
        providers[name] = {
            "model": value.get("model", ""),
            "base_url": base_url,
            "configured": bool(value.get("api_key")) or local_compatible,
        }
    return {
        "theme": config.get("theme", "dark"),
        "min_confirmations": config.get("min_confirmations", 2),
        "context_matching": bool(config.get("context_matching", False)),
        "default_model": config.get("default_model", "base"),
        "default_language": config.get("default_language", "auto"),
        "providers": providers,
    }


def update_settings(changes: dict[str, Any]) -> dict[str, Any]:
    """Actualizează doar cheile permise și păstrează cheile API mascate."""
    settings = load_settings()
    for key in ("theme", "context_matching", "default_model", "default_language"):
        if key in changes:
            settings[key] = changes[key]
    if "min_confirmations" in changes:
        settings["min_confirmations"] = max(1, min(100, int(changes["min_confirmations"])))
    providers = changes.get("providers", {})
    if isinstance(providers, dict):
        for name, update in providers.items():
            if name not in settings["providers"] or not isinstance(update, dict):
                continue
            current = settings["providers"][name]
            for field in ("model", "base_url"):
                if field in update:
                    current[field] = str(update[field]).strip()
            if update.get("clear_api_key"):
                current["api_key"] = ""
            elif update.get("api_key"):
                current["api_key"] = str(update["api_key"]).strip()
    save_settings(settings)
    return public_settings(settings)
