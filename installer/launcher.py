#!/usr/bin/env python3
"""AutoSub Learn -- launcher desktop (Windows).

Ce face:
  1. pregateste caile pentru bibliotecile native (ctranslate2 / onnxruntime / PyAV);
  2. ridica aplicatia FastAPI ``app.main:app`` intr-un server uvicorn pe 127.0.0.1;
  3. asteapta pana cand portul raspunde, apoi deschide o fereastra nativa cu pywebview;
  4. daca pywebview nu functioneaza (lipseste WebView2 Runtime, nu exista backend GUI),
     revine la browserul implicit al utilizatorului;
  5. la inchiderea ferestrei opreste serverul si curata fisierul de instanta.

Functioneaza atat din sursa (``python installer/launcher.py``), cat si inghitit de
PyInstaller (``AutoSubLearn.exe``).
"""

from __future__ import annotations

import ctypes
import json
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Iterable, Optional

APP_NAME = "AutoSub Learn"
APP_VERSION = "0.1.0"
APP_MODULE = "app.main:app"

IS_FROZEN = bool(getattr(sys, "frozen", False))
IS_WINDOWS = sys.platform == "win32"

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent if not IS_FROZEN else Path(sys.executable).resolve().parent

#: porturi incercate in ordinea preferintei, inainte de a cere unul efemer port
PREFERRED_PORTS = (8765, 8766, 8770, 8801, 8000, 8080)
SERVER_READY_TIMEOUT = 45.0
SHUTDOWN_TIMEOUT = 12.0

#: subdirectoare din bundle care contin DLL-uri native (alese conservator)
NATIVE_DLL_SUBDIRS = (
    "ctranslate2",
    "onnxruntime",
    "onnxruntime/capi",
    "av",
    "tokenizers",
    "kernels",
)

_single_instance_handle: object = None
_dll_directory_handles: list = []
_ERROR_ALREADY_EXISTS = 183

USAGE = f"""{APP_NAME} {APP_VERSION}

Folosire: AutoSubLearn.exe [optiuni]

Optiuni:
  --port=N        forteaza un port TCP local (implicit: primul liber din {PREFERRED_PORTS})
  --browser       deschide direct in browser, fara fereastra nativa (pywebview)
  --headless      doar serverul, fara interfata grafica (util pentru service / debug)
  --debug         loguri verbose din partea pywebview
  --version       afiseaza versiunea si iese
  --help          acest mesaj

Variabile de mediu suportate:
  AUTOSUB_PORT, AUTOSUB_BROWSER, AUTOSUB_HEADLESS, AUTOSUB_DEBUG,
  AUTOSUB_DATA_DIR, AUTOSUB_STATIC_DIR, AUTOSUB_MODELS_DIR
"""


# --------------------------------------------------------------------------- #
# utilitare
# --------------------------------------------------------------------------- #
def log(message: str) -> None:
    """Scrie in console; in build-urile 'windowed' stdout poate fi None."""
    stream = sys.stdout if sys.stdout is not None else sys.stderr
    if stream is None:
        return
    try:
        stream.write(f"[{APP_NAME}] {message}\n")
        stream.flush()
    except Exception:  # niciodata nu craca un launcher din cauza unui log
        pass


def warn(message: str) -> None:
    log(f"AVERTISMENT: {message}")


def cli_output(text: str) -> None:
    """Afiseaza help/version numai cand build-ul are un stream de consola."""
    stream = sys.stdout if sys.stdout is not None else sys.stderr
    if stream is None:
        return
    try:
        stream.write(text + "\n")
        stream.flush()
    except Exception:
        pass


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on", "da")


def truthy_arg(argv: Iterable[str], name: str) -> bool:
    return name in argv


def bundle_dir() -> Path:
    """Directorul care contine fisierele impachetate (``_internal`` la PyInstaller 6)."""
    if IS_FROZEN:
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(str(meipass)).resolve()
    return ROOT


def user_data_dir() -> Path:
    """Director inscribil pentru dictionar, setari, cache HF, fereastra webview.

    Intr-un instalabil "per machine" directorul aplicatiei e protejat la scriere,
    asa ca datele utilizatorului nu stau langa exe.
    """
    override = os.environ.get("AUTOSUB_DATA_DIR", "").strip()
    if override:
        base = Path(override).expanduser()
    elif IS_FROZEN:
        local = (
            os.environ.get("LOCALAPPDATA")
            or os.environ.get("APPDATA")
            or str(Path.home())
        )
        base = Path(local) / "AutoSub-Learn"
    else:
        base = ROOT / "data"
    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError as exc:  # director imposibil (cale invalida, permisiuni)
        fallback = Path(os.environ.get("TEMP", str(Path.home()))) / "AutoSub-Learn"
        warn(f"nu pot crea {base} ({exc}); folosesc {fallback}")
        base = fallback
        base.mkdir(parents=True, exist_ok=True)
    return base


def export_environment(data_dir: Path) -> None:
    """Expune contractul de mediu catre aplicatia FastAPI."""
    os.environ.setdefault("AUTOSUB_DESKTOP", "1")
    os.environ["AUTOSUB_DATA_DIR"] = str(data_dir)
    os.environ.setdefault("AUTOSUB_BUNDLE_DIR", str(bundle_dir()))

    static_dir = bundle_dir() / "app" / "static"
    if static_dir.is_dir():
        os.environ.setdefault("AUTOSUB_STATIC_DIR", str(static_dir))

    models_dir = data_dir / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("AUTOSUB_MODELS_DIR", str(models_dir))

    # huggingface_hub / faster-whisper descarca modelele intr-un loc inscribil
    hf_home = data_dir / "hf-cache"
    hf_home.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(hf_home))
    os.environ.setdefault("XDG_CACHE_HOME", str(hf_home))
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")


def prepare_native_paths() -> None:
    """Adauga la cautarea de DLL-uri directoarele cu biblioteci native."""
    if not IS_WINDOWS:
        return
    base = bundle_dir()
    candidates = [base, ROOT, bundle_dir() / "_internal"]
    candidates += sorted(base.glob("*.libs"))  # av.libs, numpy.libs, tokenizers.libs ...
    candidates += [base / part for part in NATIVE_DLL_SUBDIRS]

    path_entries = os.environ.get("PATH", "").split(os.pathsep)
    for candidate in candidates:
        try:
            if not candidate.is_dir():
                continue
        except OSError:
            continue
        text = str(candidate)
        if hasattr(os, "add_dll_directory"):
            try:
                _dll_directory_handles.append(os.add_dll_directory(text))
            except (OSError, ValueError):
                pass
        if text not in path_entries:
            path_entries.insert(0, text)
    os.environ["PATH"] = os.pathsep.join(path_entries)


def acquire_single_instance_lock() -> bool:
    """True daca aceasta procesare este prima; False daca mai exista una."""
    global _single_instance_handle
    if not IS_WINDOWS:
        return True
    try:
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        create_mutex = kernel32.CreateMutexW
        create_mutex.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
        create_mutex.restype = ctypes.c_void_p
        handle = create_mutex(None, 0, "Local\\AutoSubLearn.SingleInstance")
        if not handle:
            return True  # nu putem decide -> lasam utilizatorul sa porneasca
        _single_instance_handle = handle

        get_last_error = kernel32.GetLastError
        get_last_error.argtypes = ()
        get_last_error.restype = ctypes.c_ulong
        if get_last_error() == _ERROR_ALREADY_EXISTS:
            return False
        return True
    except Exception as exc:
        warn(f"nu pot verifica instanta unica ({exc})")
        return True


# --------------------------------------------------------------------------- #
# port + fisier de instanta
# --------------------------------------------------------------------------- #
def is_port_free(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
            return True
        except OSError:
            return False


def is_port_open(port: int, host: str = "127.0.0.1", timeout: float = 0.4) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        try:
            return sock.connect_ex((host, port)) == 0
        except OSError:
            return False


def choose_port(requested: Optional[int], host: str) -> Optional[int]:
    if requested:
        if is_port_free(requested, host):
            return requested
        warn(f"portul {requested} este ocupat")
        return None
    for port in PREFERRED_PORTS:
        if is_port_free(port, host):
            return port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, 0))
            return int(sock.getsockname()[1])
        except OSError:
            return None


def instance_file(data_dir: Path) -> Path:
    return data_dir / "instance.json"


def write_instance(data_dir: Path, host: str, port: int) -> None:
    payload = {
        "app": APP_NAME,
        "version": APP_VERSION,
        "host": host,
        "port": port,
        "pid": os.getpid(),
        "started_at": int(time.time()),
    }
    try:
        instance_file(data_dir).write_text(
            json.dumps(payload, indent=2), encoding="utf-8"
        )
    except OSError as exc:
        warn(f"nu pot scrie instance.json ({exc})")


def read_instance_port(data_dir: Path) -> Optional[int]:
    path = instance_file(data_dir)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        port = int(payload.get("port") or 0)
    except (OSError, ValueError, TypeError):
        return None
    if port and is_port_open(port):
        return port
    return None


def clear_instance(data_dir: Path, port: int) -> None:
    path = instance_file(data_dir)
    if not path.is_file():
        return
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if int(payload.get("port") or 0) != port:
            return  # alta instanta a scris fisierul; nu-l dam jos
    except (OSError, ValueError, TypeError):
        pass
    try:
        path.unlink()
    except OSError:
        pass


# --------------------------------------------------------------------------- #
# server
# --------------------------------------------------------------------------- #
def load_app():
    """Importeaza obiectul FastAPI. E singurul punct de legatura cu app/."""
    if not IS_FROZEN:
        root_text = str(ROOT)
        if root_text not in sys.path:
            sys.path.insert(0, root_text)
    from app.main import app  # noqa: WPS433  (import intentionat tarziu)

    return app


def start_server(app, host: str, port: int, debug: bool):
    import uvicorn

    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="debug" if debug else "info",
        access_log=debug,
        lifespan="on",
        loop="auto",
        http="auto",
        ws="auto",
        reload=False,
        workers=1,
        env_file=None,
    )
    server = uvicorn.Server(config)
    # uvicorn isi instaleaza handlerii de semnal doar pe thread-ul principal,
    # deci ruleaza linistit pe un thread daemon in timp ce pywebview tine main.
    thread = threading.Thread(
        target=server.run, name="autosub-uvicorn", daemon=True
    )
    thread.start()
    return server, thread


def wait_until_ready(server, thread, host: str, port: int, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if getattr(server, "started", False) and is_port_open(port, host):
            return True
        if not thread.is_alive():
            return False
        time.sleep(0.25)
    return False


def stop_server(server, thread) -> None:
    """Oprire curata: mai intai shutdown graios, abia apoi fortat."""
    try:
        server.should_exit = True
    except Exception:
        pass
    thread.join(timeout=SHUTDOWN_TIMEOUT)
    if thread.is_alive():
        warn("serverul nu raspunde la oprirea graioasa, fortez oprirea.")
        try:
            server.force_exit = True
        except Exception:
            pass
        thread.join(timeout=max(3.0, SHUTDOWN_TIMEOUT / 2))
    if thread.is_alive():
        warn("serverul nu s-a oprit in timp util; il las in background (daemon)")


# --------------------------------------------------------------------------- #
# fereastra nativa
# --------------------------------------------------------------------------- #
def run_native_window(url: str, on_closed, debug: bool) -> bool:
    """True daca fereastra s-a inchis normal; False daca picam pe browser."""
    try:
        import webview  # import local: fallback curat daca lipseste/daca craca
    except Exception as exc:
        warn(f"pywebview indisponibil ({exc})")
        return False

    storage = user_data_dir() / "webview"
    try:
        storage.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass

    window = None
    try:
        window = webview.create_window(
            title=f"{APP_NAME} {APP_VERSION}",
            url=url,
            width=1280,
            height=860,
            min_size=(960, 640),
            text_select=True,
            background_color="#101418",
        )

        def _handle_closed() -> None:
            on_closed()

        events = getattr(window, "events", None)
        if events is not None and getattr(events, "closed", None) is not None:
            events.closed += _handle_closed
        else:  # API mai vechi (pywebview 3.x)
            window.closed = _handle_closed  # type: ignore[attr-defined]

        log("deschid fereastra nativa (pywebview)...")
        try:
            webview.start(
                debug=debug,
                storage_path=str(storage),
                private_mode=False,
            )
        except TypeError:
            # semnatura veche: webview.start(debug=...)
            webview.start(debug=debug)
        return True
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}"
        warn(f"fereastra nativa nu a pornit ({detail})")
        if "WebView2" in str(exc) or "webview2loader" in str(exc).lower():
            warn(
                "instaleaza Microsoft Edge WebView2 Runtime sau foloseste --browser "
                "(deschidere in browser)"
            )
        return False


def open_in_browser(url: str) -> bool:
    try:
        opened = webbrowser.open(url)
    except Exception as exc:
        warn(f"nu pot deschide browserul automat ({exc})")
        opened = False
    if not opened:
        warn("deschide manual in browser: " + url)
    return bool(opened)


def serve_until_stopped(server, thread, headless: bool = False) -> None:
    mode = "headless" if headless else "browser"
    log(f"rulez in mod {mode}. Apasa Ctrl+C pentru a opri serverul.")
    try:
        while thread.is_alive() and not getattr(server, "should_exit", False):
            time.sleep(1.0)
    except KeyboardInterrupt:
        log("Ctrl+C primit, opresc serverul...")


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def parse_requested_port(argv: Iterable[str]) -> Optional[int]:
    argv = list(argv)
    raw: Optional[str] = None
    for index, token in enumerate(argv):
        if token.startswith("--port="):
            raw = token.split("=", 1)[1]
        elif token == "--port" and index + 1 < len(argv):
            raw = argv[index + 1]
    if raw is None:
        raw = os.environ.get("AUTOSUB_PORT")
    if not raw:
        return None
    try:
        port = int(raw)
    except ValueError:
        warn(f"port invalid '{raw}', il ignor")
        return None
    if not 1 <= port <= 65535:
        warn(f"port in afara domeniului: {port}")
        return None
    return port


def main(argv: Optional[list] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    if "--help" in argv or "-h" in argv:
        cli_output(USAGE)
        return 0
    if "--version" in argv:
        cli_output(APP_VERSION)
        return 0

    prepare_native_paths()
    data_dir = user_data_dir()
    export_environment(data_dir)

    # Pastreaza serviciul strict pe loopback; nu expune UI-ul in reteaua locala.
    host = "127.0.0.1"
    debug = env_flag("AUTOSUB_DEBUG") or truthy_arg(argv, "--debug")
    headless = env_flag("AUTOSUB_HEADLESS") or truthy_arg(argv, "--headless")
    use_browser = headless or env_flag("AUTOSUB_BROWSER") or truthy_arg(argv, "--browser")

    if not use_browser and not acquire_single_instance_lock():
        running_port = read_instance_port(data_dir)
        if running_port:
            url = f"http://{host}:{running_port}/"
            log(f"{APP_NAME} ruleaza deja, deschid {url}")
            open_in_browser(url)
            return 0
        warn(
            "o alta instanta pare sa fie pornita, dar nu-i gasesc portul. "
            "Daca fereastra nu apare, inchide procesul AutoSubLearn.exe din Managerul de activitati."
        )

    port = choose_port(parse_requested_port(argv), host)
    if port is None:
        warn("niciun port liber disponibil. Inchide alta instanta sau seteaza AUTOSUB_PORT.")
        return 1

    log(f"pornesc serverul pe http://{host}:{port}/ (date: {data_dir})")

    try:
        app = load_app()
    except Exception as exc:  # aplicatia lipseste / dependente stricate
        detail = f"{type(exc).__name__}: {exc}"
        warn(f"nu pot incarca {APP_MODULE} ({detail})")
        if not IS_FROZEN:
            warn(
                "ruleaza din radacina repository-ului, dupa ce ai instalat "
                "dependentele (pip install -r requirements.txt)."
            )
        if not use_browser:
            try:
                input("Apasa Enter pentru a iesi...")
            except Exception:
                pass
        return 2

    server = thread = None
    try:
        server, thread = start_server(app, host, port, debug)
    except Exception as exc:
        warn(f"serverul nu a pornit ({type(exc).__name__}: {exc})")
        return 3

    url = f"http://{host}:{port}/"
    if not wait_until_ready(server, thread, host, port, SERVER_READY_TIMEOUT):
        warn("serverul nu a devenit pregatit la timp; il opresc.")
        stop_server(server, thread)
        return 4

    write_instance(data_dir, host, port)
    log(f"pregatit: {url}")

    exit_code = 0
    try:
        if headless:
            serve_until_stopped(server, thread, headless=True)
        elif use_browser:
            open_in_browser(url)
            serve_until_stopped(server, thread)
        else:

            def shutdown() -> None:
                server.should_exit = True

            closed = run_native_window(url, shutdown, debug)
            if not closed:
                open_in_browser(url)
                serve_until_stopped(server, thread)
            else:
                log("fereastra inchisa, opresc serverul...")
    except KeyboardInterrupt:
        log("intrerupere de la tastatura, opresc serverul...")
    except Exception as exc:
        warn(f"eroare neprevazuta: {type(exc).__name__}: {exc}")
        exit_code = 5
    finally:
        if server is not None and thread is not None:
            stop_server(server, thread)
        clear_instance(data_dir, port)
        if IS_WINDOWS and _single_instance_handle:
            try:
                close_handle = ctypes.windll.kernel32.CloseHandle  # type: ignore[attr-defined]
                close_handle.argtypes = (ctypes.c_void_p,)
                close_handle.restype = ctypes.c_int
                close_handle(_single_instance_handle)
            except Exception:
                pass
        log("am terminat. La revedere!")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
