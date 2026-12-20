# AutoSub-Learn

Aplicație locală pentru Windows 10/11 care transcrie audio/video, permite editarea profesională a subtitrărilor și învață din corecțiile confirmate. Interfața și procesarea funcționează local; chatul AI este opțional și transmite contextul doar providerului configurat de utilizator.

## Instalare și pornire

1. Instalează **Python 3.10 sau mai nou** și, pentru MP4/MKV, **ffmpeg** (adaugă `ffmpeg.exe` în `PATH`).
2. Deschide `start.bat`. Scriptul creează `.venv`, instalează `requirements.txt`, deschide browserul și pornește serverul local.
3. La prima transcriere, `faster-whisper` descarcă modelul selectat (`tiny`, `base`, `small`, `medium` sau `large-v3`). Este necesară conexiune la internet doar pentru instalarea pachetelor/descărcarea inițială a modelului. Ulterior, modelul păstrat local poate fi folosit offline.
4. Încarcă MP3, WAV, M4A, MP4 sau MKV. GPU CUDA este încercat primul; dacă inițializarea nu reușește, motorul folosește CPU cu `int8`.

Pentru dezvoltare: `python -m pip install -r requirements-dev.txt`, apoi `python -m uvicorn app.main:app --reload`. Teste: `pytest -q`.

## Captură de ecran (descriere)

Ecranul principal are o bară laterală cu Proiecte, Transcriere, Editor, Dicționar, Chat AI și Setări. Zona centrală arată carduri de proiect și statistici; editorul combină playerul sincronizat, lista de segmente cu timpi editabili, scorul de încredere și stilul exportului. Tema dark/light este comutabilă.

## Utilizare

- **Transcriere:** trage fișierele în zona de upload, alege modelul și limba, apoi pornește coada. Progresul se transmite live prin SSE. Pentru video, ffmpeg extrage audio mono 16 kHz.
- **Editor:** selectează un segment pentru salt în player; editează textul și timpii, folosește Split/Merge și Ctrl+Z/Ctrl+Shift+Z. Cuvintele cu probabilitate Whisper mică sunt marcate. Butonul „Salvează corecțiile” trimite diff-ul față de transcrierea inițială în dicționar.
- **Dicționar:** caută, editează, șterge, activează/dezactivează reguli și importă/exportă JSON/CSV. Implicit, o pereche devine automată după două confirmări; valoarea și matching-ul contextual se schimbă din Setări. La transcrierile viitoare, termenii învățați ajung în prompt/hotwords Whisper. În editor, înlocuirile automate au evidențiere și undo. Rata afișată este un proxy de acceptare: proporția aplicărilor automate care nu au fost anulate.
- **Export:** SRT, WebVTT, ASS (font, dimensiune, culori, contur, poziție, karaoke), TXT sau JSON.
- **Chat AI (opțional):** în Setări configurează Google Gemini, NVIDIA NIM, Anthropic ori un endpoint OpenAI-compatibil (OpenRouter, Groq, Together, Ollama etc.). Comenzile returnează acțiuni validate și un preview; utilizatorul apasă Aplică sau Anulează. Fără provider configurat, editorul și dicționarul rămân complet funcționale local.

## Date și confidențialitate

Proiectele, media, SQLite și `settings.json` sunt salvate în profilul local al utilizatorului (`%LOCALAPPDATA%\\AutoSub-Learn` pe Windows, `~/.local/share/AutoSub-Learn` pe Linux), nu în repository. API-ul nu returnează cheile providerilor. Nu expune serverul pe o rețea publică: aplicația este destinată utilizării locale.

## Arhitectură

Structura modulară și limitele de încredere sunt descrise în [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Starea implementării și limitările sunt în [.arena/STATE.md](.arena/STATE.md).

## Verificare

Testele unitare acoperă diff-ul lexical și dicționarul SQLite, segmentarea, exporturile, validarea acțiunilor de chat cu provider mock și endpoint-urile API cu un WAV sintetic. Modelul Whisper real, GPU/CUDA, ffmpeg pe Windows și API-urile providerilor necesită validare pe un sistem configurat; aplicația nu fabrică rezultate când modelul lipsește.
