# -*- mode: python ; coding: utf-8 -*-
"""Fisier PyInstaller pentru AutoSub Learn (build one-folder / one-dir).

Reguli din build_exe.bat care se pot suprascrie prin variabile de mediu:
  AUTOSUB_EXE_NAME   numele executable-ului (implicit: AutoSubLearn)
  AUTOSUB_DIST_NAME  numele folderului din dist (implicit: AutoSubLearn)
  AUTOSUB_CONSOLE    1 => pastreaza fereastra de console (debug)
  one-folder obligatoriu pentru fisierele native Whisper
  AUTOSUB_UPX        1 => incearca UPX (ocational, poate declansa alarme AV)

PyInstaller ruleaza acest fisier ca script Python, cu numele globale
SPECPATH / DISTPATH / WORKPATH deja definite.
"""

import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
    copy_metadata,
)

# --------------------------------------------------------------------------- #
# caile de baza
# --------------------------------------------------------------------------- #
SPECDIR = Path(str(SPECPATH)).resolve()          # <repo>/installer
ROOT = Path(os.environ.get("AUTOSUB_ROOT", str(SPECDIR.parent))).resolve()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
EXE_NAME = os.environ.get("AUTOSUB_EXE_NAME", "AutoSubLearn").strip() or "AutoSubLearn"
DIST_NAME = os.environ.get("AUTOSUB_DIST_NAME", EXE_NAME).strip() or EXE_NAME
CONSOLE = os.environ.get("AUTOSUB_CONSOLE", "0").lower() in ("1", "true", "yes")
USE_UPX = os.environ.get("AUTOSUB_UPX", "0").lower() in ("1", "true", "yes")

ENTRY_SCRIPT = SPECDIR / "launcher.py"
APP_PACKAGE = ROOT / "app"
STATIC_DIR = APP_PACKAGE / "static"
ICON_FILE = SPECDIR / "assets" / "icon.ico"

warnings_log = []


def note(message):
    print("[autosub.spec] " + message)


def warn_missing(message):
    warnings_log.append(message)
    print("[autosub.spec] ATENTIE: " + message)


def package_dir(name):
    """Directorul unui pachet instalat sau None (fara a arunca exceptii)."""
    try:
        module = __import__(name)
    except Exception as exc:  # noqa: BLE001  (spec-ul nu trebuie sa cada pe import)
        warn_missing("nu pot importa '%s' (%s)" % (name, exc))
        return None
    init = getattr(module, "__file__", None)
    if not init:
        return None
    return Path(str(init)).resolve().parent


# --------------------------------------------------------------------------- #
# 1. datele aplicatiei: static (CSS/JS/imagini) + resurse optionale
# --------------------------------------------------------------------------- #
datas = []


def add_data(source, destination):
    path = Path(source)
    if path.is_dir():
        datas.append((str(path), destination))
        note("datas: %s -> %s" % (path, destination))
    elif path.is_file():
        datas.append((str(path), destination))
        note("datas: %s -> %s" % (path, destination))
    else:
        warn_missing("lipsa '%s' (destination %s)" % (path, destination))


# Staticul FastAPI: ajunge in _internal/app/static, exact unde cauta
# Path(__file__).parent / "static" cand pachetul e inghitit in bundle.
add_data(STATIC_DIR, "app/static")
add_data(APP_PACKAGE / "templates", "app/templates")
for extra_name in ("i18n", "assets", "data"):
    add_data(APP_PACKAGE / extra_name, "app/" + extra_name)
add_data(ROOT / "README.md", ".")

if not STATIC_DIR.is_dir():
    warn_missing(
        "nu exista %s -- verifica daca Core a scris app/static inainte de build" % STATIC_DIR
    )

# --------------------------------------------------------------------------- #
# 2. dependentele grele: faster-whisper / ctranslate2 / onnxruntime / pywebview
# --------------------------------------------------------------------------- #
# Pentru fiecare: DLL-uri (.dll/.pyd), fisiere de date (modele, vocabulare, .js)
# si submodulele furate de importuri dinamice.
COLLECT_PACKAGES = (
    "faster_whisper",
    "ctranslate2",
    "onnxruntime",
    "av",
    "tokenizers",
    "huggingface_hub",
    "webview",
    "pythonnet",
    "clr_loader",
    "bottle",
    "proxy_tools",
    "uvicorn",
    "starlette",
    "fastapi",
    "pydantic",
)

hiddenimports = ["app.main"]
binaries = []

for pkg in COLLECT_PACKAGES:
    directory = package_dir(pkg)
    if directory is None:
        continue
    try:
        datas += collect_data_files(pkg)
        binaries += collect_dynamic_libs(pkg)
        hiddenimports += collect_submodules(pkg)
        note("colectez pachetul %s" % pkg)
    except Exception as exc:  # noqa: BLE001
        warn_missing("collect pentru '%s' a esuat (%s)" % (pkg, exc))

# Unele dependente citesc versiunea prin importlib.metadata la runtime.
for distribution in (
    "faster-whisper",
    "ctranslate2",
    "onnxruntime",
    "huggingface-hub",
    "pywebview",
    "pythonnet",
    "clr-loader",
    "fastapi",
    "uvicorn",
):
    try:
        datas += copy_metadata(distribution)
        note("metadata: %s" % distribution)
    except Exception as exc:  # noqa: BLE001
        warn_missing("metadata pentru '%s' indisponibile (%s)" % (distribution, exc))

# Aplicatia propriu-zisa: submodulele app.* nu sunt vazute de analiza statica
# pentru ca launcherul face 'from app.main import app' intr-o functie tarzie.
if APP_PACKAGE.is_dir():
    try:
        hiddenimports += collect_submodules("app")
        note("colectez submodulele app.*")
    except Exception as exc:  # noqa: BLE001
        warn_missing("collect_submodules('app') a esuat (%s)" % exc)
else:
    warn_missing(
        "nu exista directorul %s -- build-ul va esua pana nu scrie cineva app/main.py" % APP_PACKAGE
    )

# pywebview pe Windows: backend-urile sunt incarcate dinamic in functie de GUI.
for extra in (
    "webview.platforms.winforms",
    "webview.platforms.edgechromium",
    "webview.platforms.chrome",
    "webview.js",
    "bottle",
    "proxy_tools",
    "clr",
    "clr_loader",
    "pythonnet",
):
    if extra not in hiddenimports:
        hiddenimports += [extra]

# Faster-whisper / ctranslate2 folosesc importuri conditionate dupa platforma.
for extra in (
    "onnxruntime.transformers",
    "huggingface_hub.utils._typing",
    "multipart",
    "email.mime.text",
    "email.mime.multipart",
    "sqlite3",
    "json",
    "logging.handlers",
):
    if extra not in hiddenimports:
        hiddenimports += [extra]

# Directorile *.libs create de auditwheel/delvewheel (av.libs, numpy.libs,
# tokenizers.libs, ...) stau LANGA pachet in site-packages si PyInstaller nu
# le colecteaza din oficiu.
for probe in list(sys.path):
    probe_path = Path(probe)
    if probe_path.name != "site-packages":
        continue
    for libs in sorted(probe_path.glob("*.libs")):
        entry = (str(libs), libs.name)
        if entry not in datas:
            datas.append(entry)
            note("DLL bundle: %s -> %s" % (libs, libs.name))

# --------------------------------------------------------------------------- #
# 3. Analysis
# --------------------------------------------------------------------------- #
a = Analysis(
    [str(ENTRY_SCRIPT)],
    pathex=[str(ROOT), str(SPECDIR)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # lucruri care nu au ce cauta intr-un instalabil
    excludes=[
        "tkinter",
        "Tkinter",
        "pytest",
        "_pytest",
        "IPython",
        "matplotlib",
        "PIL.ImageShow",
        "PyQt5",
        "PySide6",
        "notebook",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

# --------------------------------------------------------------------------- #
# 4. EXE + COLLECT (one-folder, cerut pentru DLL-urile native)
# --------------------------------------------------------------------------- #
icon = str(ICON_FILE) if ICON_FILE.is_file() else None
if icon is None:
    warn_missing("nu exista %s -- folosesc iconita standard PyInstaller" % ICON_FILE)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=EXE_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=USE_UPX,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=CONSOLE,          # False = aplicatie de desktop, fara fereastra neagra
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    contents_directory="_internal",
    icon=icon,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=USE_UPX,
    upx_exclude=[],
    name=DIST_NAME,
)

if warnings_log:
    note("avertismente din spec (%d):" % len(warnings_log))
    for message in warnings_log:
        note("  - " + message)
