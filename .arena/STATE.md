# Stare AutoSub-Learn v0.1

## Done
- Backend FastAPI modular, UI vanilla local fără CDN/build, catalog i18n RO/EN și script Windows `start.bat`.
- Upload batch, joburi seriale cu progres SSE, persistență proiecte și redare media locală.
- faster-whisper lazy (CUDA FP16, fallback CPU INT8), VAD, word timestamps, prompt/hotwords; ffmpeg pentru video.
- Segmentare, editor inline cu split/merge/undo/redo și export SRT/VTT/ASS/TXT/JSON.
- Dicționar SQLite: diff lexical, prag configurabil, context sigur pentru omonime, undo, import/export și statistici.
- Chat Gemini/NVIDIA/Anthropic/OpenAI-compatibil; acțiuni allowlist, preview și confirmare.
- README, arhitectură și teste pentru logică, export, chat mock, ffmpeg helper și API cu WAV sintetic.
- Verificare sandbox: 21 teste pytest trecute, Ruff curat, JavaScript validat cu Node; server și upload/media/API verificate.

## In progress
- Nicio modificare funcțională rămasă; PR-ul se deschide din branch-ul curent.

## Next
- Testare manuală pe Windows 10/11, cu ffmpeg, CUDA și model Whisper descărcat.
- Testare cu fișiere media și chei reale ale providerilor.

## Limitări cunoscute
- faster-whisper/modelul nu sunt instalate în sandbox; transcrierea reală nu a putut fi executată aici, iar endpointul raportează lipsa pachetului.
- ffmpeg și GPU/CUDA nu sunt disponibile în sandbox; comportamentul lor real rămâne de validat pe Windows.
- Providerii AI reali nu au chei; tool-calling este testat prin mock.
- La vorbire extrem de rapidă, sincronizarea reală are prioritate față de pragurile 1 s/CPS.
- Serverul este destinat utilizării locale, fără autentificare; nu-l expune pe rețele publice.
