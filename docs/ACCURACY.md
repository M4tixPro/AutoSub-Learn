# Acuratețe transcriere (faster-whisper) — română & engleză

Research/Acuratețe pentru AutoSub-Learn. Țintă: WER minim pe RO/EN în lanțul `ffmpeg → faster-whisper → SRT`.
Valori implicite citite din `faster_whisper/transcribe.py` la [faster-whisper v1.2.1](https://github.com/SYSTRAN/faster-whisper) (1.2.1, 2025-10-31).

**Capcane de verificat primul** (explică mai multe eșecuri decât alegerea modelului):

1. `vad_filter` e implicit **`False`** în `WhisperModel.transcribe()` și **`True`** în `BatchedInferencePipeline.transcribe()`.
2. `condition_on_previous_text` e implicit **`True`** în `WhisperModel`, **`False`** în pipeline-ul batched — e motorul buclelor de repetiție.
3. `temperature=0` (scalar) **oprește** fallback-ul pe care îl cauți; lasă lista `(0.0, 0.2, …, 1.0)`.
4. `hallucination_silence_threshold` nu face nimic fără `word_timestamps=True`.
5. `language` nelăsat → detectare din **primii 30 s**; dacă deschiderea e muzică/tăcere, tot fișierul iese în limba greșită ([issue #265](https://github.com/SYSTRAN/faster-whisper/issues/265)).

## 1. Alegerea modelului

| Model | Utilizare recomandată | Dovadă |
| --- | --- | --- |
| `large-v3-turbo` (alias `turbo`, 809M, decoder 32→4 straturi) | **default RO + EN** | Media WER EN 7.83% vs 7.44% la large-v3 ([Open ASR Leaderboard](https://huggingface.co/papers/2510.06961)); ~2,3× mai rapid ([bench](https://github.com/SYSTRAN/faster-whisper/issues/1030)) |
| `large-v3` (1.55B) | audio dificil, **traducere** (`task="translate"`), terminologie densă | singurul care se pricepe la traducere; turbo transcrie doar în limba sursă |
| `distil-large-v3` / `.5` | **engleză doar** — nu-l folosi pe română | „Distil-Whisper is only available for English… use Whisper Turbo for multilingual” ([model card](https://huggingface.co/distil-whisper/distil-large-v3)) |
| [`eek/whisper-turbo-ro-en`](https://huggingface.co/eek/whisper-turbo-ro-en) | **cel mai bun RO conversație + Romglish** (MIT, convertibil ct2) | FLEURS ro 6.46 vs 9.0 stock; 19 h conversație ro: 4.17 vs 10.6; clipuri <3 s: 14.0 vs 48.6 |

RO, cifre de referință: Whisper large-v3 = 8.42% WER pe FLEURS ro și 8.94% pe Common Voice 21 ([evals](https://huggingface.co/datasets/surogate/surogate-speech-evals)); turbo ≈ 8.4% ([bench](https://whispernotes.app/blog/qwen3-asr-vs-whisper)). Pe vorbire lectură turbo pierde ~0.8pp, pe conversație pierde mult mai mult — de aici rostul fine-tune-ului. **Atenție**: un fine-tune ro distruge celelalte limbi (FLEURS mediu 6.1 → 33.2 la eek/whisper-turbo-ro-en); păstrăm detecție de limbă + rute separate.

## 2. Pre-procesare audio (înainte de orice parametru de decodare)

```bash
# extras + mono + 16 kHz + hi-pass + normalizare EBU R128 (două pass-uri = mai precis)
ffmpeg -i in.mp4 -vn -ac 1 -ar 16000 -af "highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=11:linear=true" \
  -c:a pcm_s16le prep.wav
```

* 16 kHz mono PCM e exact ce așteaptă extractorul de trăsături al Whisper; evită resamplarea internă ([Whisper paper](https://arxiv.org/abs/2212.04356)).
* Ordinea corectă e **denoise → apoi loudnorm**: `loudnorm` aplică gain și ridică podeaua de zgomot la fel ca vocea; dacă normalizezi primul, `nf` măsurat devine greșit ([ghid](https://www.ffmpeg-micro.com/blog/ffmpeg-can-remove-background-noise-arnndn-breaks-in-docker)).
* Denoizare doar la SNR prost: `afftdn=nr=12:nf=-25` (valori mari >30 dB dau artefacte „muzicale” și vorbesc înăbușit). Preprocesarea dă ~8–15% reducere relativă de WER, dar denoisarea agresivă poate **crește** WER — testează A/B pe 20–30 clipuri și păstrează varianta câștigătoare ([A/B protocol](https://opentranscription.io/blog/noise-reduction-for-transcription)).
* Nu re-encoda de mai multe ori un fișier deja lossy; dubla compresie MP3 imită halucinațiile.

## 3. `compute_type`

| Hardware | Valoare | De ce |
| --- | --- | --- |
| GPU NVIDIA ≥8 GB | `float16` | calitate deplină |
| GPU 4–6 GB | `int8_float16` | turbo fp16 2537 MB / int8 1545 MB, **același WER 1.92%** pe LibriSpeech clean ([issue #1030](https://github.com/SYSTRAN/faster-whisper/issues/1030)) |
| CPU | `int8` + `cpu_threads` | 1,477 MB pe small; batch_size 8 aduce ~2× throughput |

Cuantificarea **nu e** neutră: la `large-v3`, fp16 → int8 a urcat WER de la 2.883% la 4.594% pe același set. Regula: turbo se cuantifică liber, large-v3 se măsoară înainte.

## 4. Decodare: beam, temperatură, context

* `beam_size=5` (implicit la faster-whisper) + `patience=1.5`, `length_penalty=1.0`. Trecerea de la greedy la beam costă ~4% throughput pe turbo și **merită** pe un decoder de 4 straturi; pe large-v3 diferența e uriașă (turcă 9.8% → 31.0% WER la greedy) ([bench live](https://vaagmodo.com/insights/scaling-live-transcription-whisper-24-streams/)).
* `temperature=(0.0, 0.2, 0.4, 0.6, 0.8, 1.0)` — [fallback-ul](https://github.com/openai/whisper/blob/main/whisper/transcribe.py) re-decodează fereastra când `compression_ratio > 2.4` sau `avg_logprob < -1.0`. `best_of=5` se aplică doar la temperaturi pozitive.
* `condition_on_previous_text=False`: taie buclele de repetiție și deriva temporală; costă puțină coerență la nume proprii. Compromis util: `prompt_reset_on_temperature=0.3` (păstrează contextul cât merge bine, îl aruncă la degradare).
* `repetition_penalty` / `no_repeat_ngram_size` rămân **oprite** (1 / 0) — blochează și repetări legitime. Le folosești doar ca ultima soluție, pe audio unde știi că repetarea nu e reală.

## 5. VAD (`vad_filter=True` + `vad_parameters`)

[Sursele implicite](https://github.com/SYSTRAN/faster-whisper/blob/master/faster_whisper/vad.py) (Silero VAD v6): `threshold=0.5`, `neg_threshold=threshold-0.15`, `min_speech_duration_ms=0`, `max_speech_duration_s=inf`, `min_silence_duration_ms=2000`, `speech_pad_ms=400`.

| Simptom | Reglaj |
| --- | --- |
| mănâncă primul cuvânt al propozițiilor șoptite | `speech_pad_ms=600–800` (întâi acest knob) |
| pierde vorbire îndepărtată | `threshold=0.3–0.4` (și mai mult zgomot trece → mai multe halucinații) |
| muzică/aplacare transcrise | `threshold=0.6–0.7` |
| segment-absurd de lungi | `max_speech_duration_s=30` |
| pauze scurte din podcast taie propozițiile | `min_silence_duration_ms=1000` |

Defaultul e conservator (taie doar tăcerea >2 s), deci „VAD-ul nu face nimic” e aproape mereu o confuzie `WhisperModel` vs pipeline batched.

## 6. `initial_prompt` vs `hotwords`

* `initial_prompt` se inserează **o singură dată**, la primul window. Cu `condition_on_previous_text=False` numele tale nu ating window-urile următoare: pe o înregistrare de 37 min, lista de 8 nume a schimbat **un singur cuvânt** din transcript, în timp ce `hotwords` cu aceeași string a corectat 26 din 27 nume ([test](https://dev.to/fetchloom/whispers-initialprompt-fixed-none-of-27-names-in-a-37-minute-recording-hotwords-fixed-26-1hhi)).
* `hotwords` este prefixat la **fiecare** window (max ~110 tokeni, jumătate din `max_length`). Bugetul e limitat: lasă doar nume proprii, termeni, acronime; cuvintele comune irosesc spațiu și pot contamina restul.
* `initial_prompt` rămâne util pentru **stil**: „Subtitrare în limba română, cu diacritice, cifre arabe, fără cuvinte de umplutură.” — dictează casing, punctuație și prezența diacriticelor.
* Biasing acustic naive (listă de cuvinte) provoacă halucinații; prompturile în formă vorbită, cu ezitări, sunt mai stabile și reduc MER/WER ([CB-Whisper](https://arxiv.org/abs/2309.09552), [TCPGen](https://arxiv.org/abs/2410.18363)).

## 7. `word_timestamps` și aliniere

* Costă ~10% timp și dezactivează drumul KV-cache greedy. Fără ele nu poți construi SRT cu timing bun.
* Timestamp-urile native Whisper **driftează** (nu sunt aliniate acustic): pe SWB 85.4% precizie / 62.8% recall vs 93.2 / 65.4 cu aliniere forțată ([WhisperX, Table 2](https://arxiv.org/abs/2303.00747)).
* Pentru subtitrări, tratam `word_timestamps=True` ca timing provizoriu și corectăm cu aliniere forțată ([WhisperX](https://github.com/m-bain/whisperX) / [stable-ts](https://github.com/jianfch/stable-ts)), altfel așteaptă-te la derivate de ordinul secundelor la schimbările de limbă.
* `hallucination_silence_threshold=2.0` doar cu `word_timestamps=True` — sare peste tăcerile lungi suspecte.

## 8. Halucinații pe tăcere — cauză și filtrare

Whisper emite **întotdeauna** text pentru o fereastră de 30 s; fereastra goală e umplută cu clișee de subtitrare. Pe audio fără vorbire, „thank you” = 24.76% din textul inventat de large-v3, „thanks for watching” = 10.32%; 17.1% din fișierele cu tăcere adăugată au halucinații detectate ([Barański et al. 2025, sinteză](https://amical.ai/blog/whisper-hallucination)). OpenAI confirmă în [model card](https://huggingface.co/reach-vb/whisper-large-v3) că modelul „may include texts that are not actually spoken”.

Strategie în straturi (ordinea asta, nu alta):

1. **VAD** (elimină cauză) + tăierea tăcerii de ffmpeg (`silenceremove`).
2. `suppress_blank=True`, `compression_ratio_threshold=2.0–2.4`, `log_prob_threshold=-0.8`, `no_speech_threshold=0.5`.
3. Filtru post-decodare: segment cu `avg_logprob < -1.0` **și** `no_speech_prob > 0.5` → aruncă; text care se potrivește cu o listă de clișești („Mulțumesc pentru vizionare”, „Subtitles by …”, „Abonează-te”) **și** are vecinătate tăcută → aruncă. Verifică fiecare potrivire prin aliniere forțată, ca nu cumva politetea reală să fie ștearsă.
4. Nu abandona fallback-ul de temperatură pentru determinism — determinismul păstrează bucla.

## 9. Diarizare (opțional)

* [pyannote `community-1`](https://github.com/pyannote/pyannote-audio) (CC-BY-4.0, token HF) e upgrade față de 3.1: AMI (IHM) 17.0 vs 18.8 DER, VoxConverse 11.2, DIHARD-III 20.2, AliMeeting 20.3.
* Alternativă fără gating: NVIDIA NeMo `diar_sortformer_4spk-v1` (max 4 speakeri) sau lanțul TitaNet + clustering.
* Aderență: `word_timestamps=True` + suprapunerea intervalelor pe cuvinte; apoi raportează **cpWER**, nu WER — un transcript cu toate cuvintele corecte și speakerii inversați scorează 0 erori la WER simplu.
* Diarizarea nu ajută acuratețea textului; o facem doar când UI-ul cere etichete de speaker.

## 10. Evaluare WER (jiwer)

```python
import jiwer
from whisper_normalizer.basic import BasicTextNormalizer   # nu EnglishTextNormalizer pentru română!

scorer = jiwer.process_words(ref_norm, hyp_norm)   # jiwer 4.x: compute_measures() nu mai există
```

* WER = (S+D+I)/N, **agregat pe total de cuvinte** (corpus WER), nu media WER-urilor per fișier.
* Normalizăm **identic** referința și ipoteza și fixăm versiunea: schimbarea normalizatorului mișcă WER mai mult decât schimbarea modelului. `EnglishTextNormalizer` **elimină diacriticele** ([regula 8](https://kurianbenoy.github.io/whisper_normalizer/english.html)) — pe română ascunde exact erorile frecvente (ș/ț cedilă vs virgulă, „manastiri” vs „mănăstiri”). Folosește `BasicTextNormalizer(remove_diacritics=False)` plus reguli proprii pentru cedilie vs virgulă.
* Include clipuri **doar-tăcere** cu referință goală: WER nu poate împărți la zero, deci numărăm insertunile lor separat, ca rată de halucinație.
* Bootstrap cu 1000 resample-uri pe speakeri/fișiere + CI 95%; diferența mai mică decât CI-ul nu e un câștig defensabil.
* Set minim de aur: 20–30 clipuri RO + 20 EN, transcriptate uman, acoperind: tăcere, muzică, SNR slab, nume proprii, cifre, code-switching Romglish. Rulează-l la fiecare schimbare de model/prompt/parametri.
* Ținte: EN ~4–6% (turbo, FLEURS), RO ~6–9% stoc, ~4–5% cu fine-tune ro pe conversație.

## 11. Alți parametri care mișc acuratețea

* `language="ro"` / `"en"` **explicit**, mereu. Dacă trebuie detecție: `language_detection_segments=3–5` + `language_detection_threshold=0.5` (altfel votează un singur window de 30 s).
* `chunk_length=30` (implicit). 15–20 s = progres mai fin dar mai multe tăieturi de context; nu urca peste 30, modelul e antrenat pe ferestre de 30 s.
* `clip_timestamps` ignoră `vad_filter` — util pentru sari peste intro/outro, nu ca substitut de VAD.
* `without_timestamps=False` e obligatoriu pentru SRT; `max_initial_timestamp=1.0` previne un prim segment care începe înainte de semnal.
* `suppress_tokens=[-1]` (implicit) suprimă `<|silent|>`; pentru un fine-tune care emite etichete `[S1]` trebuie desuprimate tokenii de paranteză, altfel nu mai pot fi produși.
* `cpu_threads` / `num_workers`: pe CPU, `int8` + 4–8 thread-uri; batched pipeline-ul (`batch_size=16`) e cel mai mare câștig de throughput pe GPU, cu aceeași acuratețe.

## 12. Greșeli românești frecvente și mitigări

| Eroare | Mitigare |
| --- | --- |
| diacritice lipsă / cedilie `ş ţ` în loc de `ș ț` | normalizare NFC + tabel de substituție la intrare **și** la ieșire; niciodată scor cu diacriticele pliate |
| cifre scrise în litere vs cifre arabă | alege o convenție în `initial_prompt` și normalizează identic ambii text în scor |
| nume proprii și anglicisme (Romglish) | `hotwords` + `eek/whisper-turbo-ro-en` (26.6 → 11.7 WER pe engleză în vorbire românească) |
| propoziții tăiate la clipuri <3 s | `min_speech_duration_ms=250` + `speech_pad_ms` mărit; verifică dacă VAD-ul e vinovat, nu modelul |
| „Mulțumesc pentru vizionare!” final | secțiunea 8 |

## 13. Surse principale

* [faster-whisper sursă: `transcribe.py`, `vad.py`](https://github.com/SYSTRAN/faster-whisper) — valori implicite, VAD, `hotwords`.
* [openai/whisper `transcribe.py`](https://github.com/openai/whisper/blob/main/whisper/transcribe.py) și [model card large-v3](https://huggingface.co/reach-vb/whisper-large-v3) — praguri, fallback, limitări asumate.
* [Open ASR Leaderboard](https://huggingface.co/papers/2510.06961) și [benchmark 12 limbi, 1749 transcrieri](https://vocova.app/blog/ai-transcription-accuracy-benchmark-2026) — turbo vs large-v3.
* [eek/whisper-turbo-ro-en](https://huggingface.co/eek/whisper-turbo-ro-en), [IonGrozea/whisper-large-v3-ro-turbo](https://huggingface.co/IonGrozea/whisper-large-v3-ro-turbo), [readerbench/whisper-ro](https://huggingface.co/readerbench/whisper-ro), [Modern Speech Recognition for Romanian (MDPI)](https://www.mdpi.com/2076-3417/16/4/1928) — stadiul RO.
* [WhisperX (arXiv 2303.00747)](https://arxiv.org/abs/2303.00747), [pyannote-audio](https://github.com/pyannote/pyannote-audio), [jiwer](https://github.com/jitsi/jiwer) — timing, diarizare, scorare.

## 14. Preseturi

| Parametru | **Rapid** | **Echilibrat** (default) | **Maxim** |
| --- | --- | --- | --- |
| model | `turbo` / `eek/whisper-turbo-ro-en` | `turbo` (ro/en) | `large-v3` |
| device / compute_type | cpu / `int8` | cuda / `int8_float16` | cuda / `float16` |
| batch_size | 8 | 16 | 8 (sequential) |
| language | `"ro"` / `"en"` fix | fix | fix + `multilingual=False` |
| beam_size / best_of / patience | 1 / 1 / 1 | 5 / 5 / 1.5 | 5 / 5 / 2.0 |
| temperature | (0.0, 0.2, 0.4, 0.6, 0.8, 1.0) | același | același + `log_prob_threshold=-0.8` |
| compression_ratio_threshold | 2.4 | 2.2 | 2.0 |
| no_speech_threshold | 0.6 | 0.55 | 0.5 |
| condition_on_previous_text | **False** | **False** | False (`prompt_reset_on_temperature=0.3`) |
| vad_filter | True | True | True |
| vad_parameters | thr 0.5, pad 400, `max_speech_duration_s=30` | thr 0.45, pad 600, `min_silence_duration_ms=1000`, max 30 | thr 0.35, pad 800, `min_speech_duration_ms=250`, max 30 |
| initial_prompt | stil, o propoziție | stil | stil |
| hotwords | off | listă ≤80 tokeni | listă a doua trecere folosește prima ca ghid |
| word_timestamps | False | True | True + `hallucination_silence_threshold=2.0` |
| post-filter halucinații | listă minimă | listă + logprob | listă + aliniere forțată |
| diarizare | off | off | pyannote community-1 + cpWER |
| audio | 16 kHz mono, highpass 80, loudnorm | + afftdn doar la SNR slab | + A/B raw vs denoised, 2-pass loudnorm |

**Regula de aur:** modifică un singur knob o dată, pe un clip de 3 minute care conține toate cele 4 declanșatoare (tăcere lungă, muzică, SNR slab, clip scurt ne-english umplut la 30 s), și câștigă-l în jiwer înainte să-l promovezi.
