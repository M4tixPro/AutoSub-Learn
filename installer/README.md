# AutoSub Learn — pachet Windows

Acest director conține launcherul desktop și definițiile pentru a construi aplicația ca folder PyInstaller (`one-folder`) și, opțional, ca installer Inno Setup. Executabilul pornește `app.main:app` pe `127.0.0.1`; încearcă o fereastră nativă pywebview, apoi deschide browserul implicit dacă backendul WebView nu este disponibil.

## Cerințe pentru build

- Windows 10/11 x64.
- Python x64 3.10–3.12 disponibil prin `py -3` sau `python`.
- Codul Core complet: `app/main.py`, `app/static/` și `requirements.txt` în rădăcina repository-ului. `requirements.txt` trebuie să păstreze dependențele aplicației, inclusiv driverele/providerii AI pe care îi importă.
- Inno Setup 6 (opțional pentru a obține fișierul Setup; dacă lipsește, scriptul produce doar folderul PyInstaller).
- Microsoft Edge WebView2 Runtime pentru fereastra nativă. Dacă lipsește ori nu poate porni, launcherul revine la browserul implicit.

`requirements-build.txt` conține uneltele PyInstaller și dependențele runtime de bază ale launcherului/aplicației: FastAPI, Uvicorn, pywebview, faster-whisper, ctranslate2 și onnxruntime. Cerințele specifice Core rămân în `requirements.txt`; dacă același pachet apare în ambele fișiere, mențineți versiuni compatibile.

## Build obișnuit

Din rădăcina repository-ului, într-un `cmd.exe`:

```bat
installer\build_exe.bat
```

Scriptul creează `installer\.venv-build`, instalează întâi `requirements.txt` (dacă există), apoi `installer\requirements-build.txt`, și rulează `PyInstaller --clean` cu `installer\autosub.spec`. La final caută Inno Setup (`iscc` în `PATH` sau locațiile uzuale). Pentru a compila manual installerul:

```bat
iscc installer\installer.iss
```

Rezultatele sunt:

- `installer\dist\AutoSubLearn\AutoSubLearn.exe` și fișierele runtime `_internal\` — folderul portabil PyInstaller;
- `installer\output\AutoSub-Learn-Setup-0.1.0.exe` — installerul, doar dacă Inno Setup a fost găsit sau rulat manual.

Nu copiați doar EXE-ul din folderul PyInstaller: DLL-urile, bibliotecile native și resursele sunt distribuite alături de el.

### Opțiuni de diagnostic

Setați înainte de apelul scriptului, în aceeași fereastră `cmd.exe`:

```bat
set AUTOSUB_CONSOLE=1
installer\build_exe.bat
```

`AUTOSUB_CONSOLE=1` păstrează consola și face smoke-test-ul `--version`; implicit EXE-ul este `windowed`. `AUTOSUB_SKIP_PIP=1` reutilizează mediul de build existent fără reinstalarea pachetelor, iar `AUTOSUB_INNO=0` sare peste căutarea Inno Setup. Pentru un build curat, ștergeți `installer\.venv-build`, `installer\build` și `installer\dist`, apoi relansați scriptul.

## Ce include spec-ul

- `app/static` este copiat explicit în `app/static` din bundle; sunt adăugate și directoarele opționale `app/templates`, `app/i18n`, `app/assets` și `app/data` dacă există.
- Sunt colectate importurile, datele și bibliotecile native pentru `faster-whisper`, `ctranslate2`, `onnxruntime`, `av`, `tokenizers`, Hugging Face, FastAPI/Uvicorn și pywebview. Sunt copiate și metadata-urile de distribuție folosite de `importlib.metadata`. Dacă un provider AI este încărcat dinamic după numele modulului, adăugați-l la `hiddenimports`/`COLLECT_PACKAGES` în `autosub.spec`.
- Directorii de DLL-uri `*.libs` și DLL-urile dinamice sunt incluși pentru ca `ctranslate2`, `onnxruntime`, PyAV și Tokenizers să poată găsi bibliotecile necesare. Bundle-ul este **one-folder** intenționat: nu folosiți `--onefile` pentru acest pachet nativ fără să revalidați extracția și căile DLL.
- Modelele Whisper nu sunt incluse în installer. La prima rulare, `faster-whisper` le descarcă în cache-ul utilizatorului.

## Launcher, port și date

Launcherul ascultă numai pe `127.0.0.1` (nu expune interfața în rețea). Încearcă porturile `8765`, `8766`, `8770`, `8801`, `8000`, `8080`, apoi un port liber alocat de sistem. Se poate forța un port cu `AutoSubLearn.exe --port=8765` sau variabila `AUTOSUB_PORT`. Opțiuni utile: `--browser`, `--headless`, `--debug`, `--help`, `--version`.

În build-ul instalat, datele utilizatorului, setările, modelele și cache-ul Hugging Face sunt în `%LOCALAPPDATA%\AutoSub-Learn` (`models\` și `hf-cache\`). Aceste date rămân după dezinstalare, pentru a nu șterge dicționarul ori modelele fără acordul utilizatorului. Installerul Inno creează scurtătură Desktop (implicit bifată), scurtătură Start Menu și dezinstalator Windows.

## Testare și depanare

Pe un sistem Windows, verificați următoarele după build:

1. Lansați `AutoSubLearn.exe --version`, apoi porniți aplicația normal și încărcați pagina locală.
2. Confirmați că se deschide fereastra nativă; testați și `--browser` dacă WebView2 lipsește.
3. Testați prima descărcare a modelului Whisper, generarea subtitrării și o repornire cu date deja existente.
4. Instalați și dezinstalați Setup; verificați shortcut-urile și faptul că datele utilizatorului sunt păstrate.

Dacă buildul raportează DLL lipsă, verificați că Python și toate wheel-urile sunt x64, că `requirements.txt` este complet și că bundle-ul întreg este distribuit. Primele descărcări de pachete/model necesită internet. Buildul și testarea finală Windows trebuie făcute pe Windows; nu sunt echivalente cu o verificare de sintaxă Python pe Linux.
