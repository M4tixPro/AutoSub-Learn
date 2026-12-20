# Arhitectură — AutoSub-Learn v0.1

## Componente

- `app/main.py` pornește FastAPI, servește interfața statică și inițializează SQLite.
- `app/api.py` expune API-ul local pentru upload, proiecte, joburi SSE, export, dicționar, setări și chat.
- `app/services/transcription.py` încarcă lazy `faster-whisper`, încearcă CUDA/FP16, apoi CPU/INT8; extrage audio din containere video cu ffmpeg.
- `app/services/segmentation.py` grupează word timestamps în subtitlări cu limite de lungime, durată și CPS.
- `app/services/dictionary.py` gestionează SQLite, diff-uri pe cuvinte, reguli confirmate, context, undo și statistici.
- `app/services/exporters.py` produce SRT, WebVTT, ASS, TXT și JSON.
- `app/services/chat.py` adaptează protocoalele Gemini, Anthropic și OpenAI-compatible; `actions.py` validează o listă albă de operații înainte de preview.
- `app/services/projects.py` și `jobs.py` păstrează proiectele JSON și joburile seriale în profilul local.
- `app/static/` conține UI vanilla, accesibilă offline după instalarea dependențelor, fără CDN ori build step; `i18n.js` separă catalogul română/engleză de logica interfeței.

## Fluxuri și limite de încredere

Upload-ul este salvat local, apoi un executor cu un singur worker pornește transcrierea. Progresul este publicat prin SSE. Proiectele și baza SQLite se află în directorul de date al utilizatorului (`%LOCALAPPDATA%/AutoSub-Learn` pe Windows, respectiv `~/.local/share/AutoSub-Learn` pe Linux); cheile providerilor sunt în `settings.json`, cu permisiuni restrictive pe sistemele care le suportă. API-ul public returnează numai indicatorul `configured`, nu cheia.

Textul generat de AI este tratat ca date neîncredute. Acțiunile sunt validate, calculate pe o copie de proiect și aplicate doar după confirmarea explicită din UI. Nu se execută cod returnat de model. Contextul conversației este trimis numai providerului ales de utilizator.

## Rulare

Pe Windows: `start.bat`. Pentru development: `python -m pip install -r requirements-dev.txt`, apoi `python -m uvicorn app.main:app --reload`. Pentru video, `ffmpeg` trebuie instalat separat și disponibil în `PATH`. Modelul Whisper selectat se descarcă la prima utilizare; fără model/pachet, aplicația raportează o eroare clară, fără rezultate simulate.
