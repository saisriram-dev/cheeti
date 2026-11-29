# Cheeti 2.0 — Design

## Problem

A property broker in Hyderabad hears about 10–30 new flats a day: on calls, at sites and in
WhatsApp broker groups. Today he keeps them in his head, a notebook or a scrolling chat. Typing a
proper listing takes several minutes, so most never get written down, and a client who asks
"2BHK in Kondapur under 30k?" gets a vague answer. He thinks and speaks in Telugu-English mix,
uses money words like *iravai enimidi velu* and *koti iravai laksha*, and names areas by their
nicknames (KPHB).

**Goal:** he speaks a listing once and gets a correct, structured card. He confirms it by
listening, fixes it by voice, and gets ready-to-send WhatsApp messages for matching clients and
his broker group. A wrong number can cost him the deal, so being correct matters more than
filling in every field.

## Architecture

```
 mic / voice note / sample / typed text
        │
        ▼
 audio.py (ffmpeg → 16 kHz WAV, 28 s chunks)       browser SpeechRecognition (keyless)
        │                                                   │
        ▼                                                   │
 stt.py  Sarvam saaras:v4 ── translate → English ─┐         │
                          └─ translit → romanized ┤         │
                                                  ▼         ▼
 pipeline.py   parse.py (rules) ×2 readers → merge → field status (green/yellow/grey/red)
                    │
                    ├─ match.py   score vs clients / listings (same rules both ways)
                    ├─ share.py   read-back (te + en), client msg, broker-group post, wa.me links
                    └─ store.py   SQLite (listings + clients, seeded on first run)
        │
        ▼
 main.py + routes_*.py (FastAPI)  →  index.html + app.js (vanilla, Tailwind CDN)
        │
        ▼
 tts.py  Sarvam bulbul:v3 read-back   |   browser speechSynthesis (keyless)
```

Everything runs in one container (`docker compose up --build`) with no other services. Route
groups added later live in their own `app/routes_<name>.py` and are picked up automatically.

## Key decisions and trade-offs

| Decision | Why | Cost |
|---|---|---|
| **Rules first, optional LLM** | The parser (`parse.py`) is deterministic, needs no network and takes milliseconds. It can be tested offline and explained field by field. An LLM (Gemini, optional milestone) is only meant to help with what the rules miss, never to override a field the rules found. | Unusual phrasings need new rules. The eval set shows where. |
| **Flag, don't guess** | A missing MUST field turns yellow with a question ("Rent enta?"). An unknown area turns red with a dropdown. Defaults (deal=rent, type=flat) are never counted as "found". | More taps for the broker on messy input, but a wrong number is never shown as confirmed. |
| **Two readers** | Sarvam returns an English translation *and* a romanized transcript. The English parse is primary, and the romanized parse fills its gaps. If they disagree on bhk, rent, price or area, the field turns yellow with a check question. | Two STT calls per chunk (run in parallel). Typed and browser speech have only one reader. |
| **One adapter file per vendor** | All Sarvam HTTP code is in `stt.py` and `tts.py`. Gemini will get its own file. The parser, matcher and UI never import a vendor. | Swapping a vendor means editing one file. |
| **Cache by hash** | STT results are cached by the audio's SHA-256 and TTS audio by a hash of model + language + text (in-memory LRU). Replaying a sample or pressing "Hear it" again is free and instant. | The cache is per process and is lost on restart. |
| **Keyless mode** | With no `.env`, the app still runs fully: browser speech in and out, saved samples, typing. Endpoints that need a key return `400 {"error": "key not set"}`. A key counts as missing if it is empty or starts with `your_`. | Browser speech is English (en-IN) only and needs Chrome or Edge. |

## Failure modes and fallbacks

| Failure | What the broker sees |
|---|---|
| No Sarvam key | Demo badge. Browser voice, samples and typing still work. |
| Sarvam down, slow (30 s timeout), 401/429 | A friendly message plus "Try a sample". Details go only to the server log. |
| Firefox / no SpeechRecognition | "Voice needs Chrome or Edge — type below or try a sample". |
| Bad, empty or too-long audio (>5 min / 25 MB) | A plain-language message, e.g. "That recording was empty". |
| Number misheard | Two readers disagree, the field turns yellow and asks "Rent 28,000 or 26,000?". The "Heard:" line shows which words became which number. |
| Area not recognised | Red chip with a locality dropdown. Matching never guesses an area. |
| Field missing | Yellow chip with an English and Telugu question, an inline input and "Say a fix". |
| Phone number spoken | Masked to `98XXXXXX10` and removed before numbers are read. It never appears in shared text. |
| Any unexpected server error | A JSON error, never a stack trace. The UI shows a message with Retry. |

## Metrics

- **Parser quality** (`python eval/run_eval.py`): per-field accuracy, overall field accuracy,
  exact-row accuracy and **wrong-but-green rate** (a field shown as confirmed with a wrong
  value, the error that hurts most). Results are split by language (te-en / en) and by split
  (dev / heldout). Dev rows are for building. Heldout rows are written separately and never used
  to tune the parser; the script hides their failure details on purpose. Target: wrong-but-green
  ≈ 0%, even when overall accuracy is lower.
- **Speed**: every result carries `timings_ms` (speech, parse, match, total), shown as chips in
  the UI. Parse and match take milliseconds; speech-to-text is most of the total.
- **Product**: time from speaking to a sent WhatsApp message, number of fixes per listing, and
  share of listings with no yellow fields.

## What I'd build next

1. **LLM help only for yellow fields.** Send just the transcript and the missing field names,
   accept only values that also appear in the text, and keep the result yellow until confirmed.
2. **A larger heldout set** from real broker voice notes (with consent and anonymised), with
   the eval run in CI and failing the build if the wrong-but-green rate goes up.
3. **Telugu-script input.** Parse Telugu script directly instead of relying only on Sarvam's
   romanization.
4. **A lasting cache and multi-broker accounts.** A SQLite-backed STT/TTS cache, one inventory
   per broker, and optional co-broking between trusted brokers.
5. **WhatsApp Business API** to receive group posts and voice notes directly instead of using
   exports.
