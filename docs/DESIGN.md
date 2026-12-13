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

## Finale additions (8–13 Dec)

Everything below was built after Round 2, on the `finale` branch. Same stack and the same
single container: FastAPI + SQLite + Jinja2 + vanilla ES modules, no new services. The
Round 2 page `/` still works; the phone app is `/app` (hash routes, one module per page).

### Accounts + encryption

- **Brokers** log in with phone + 4-digit PIN. The PIN is never stored: PBKDF2-SHA256, 200,000
  rounds, a random salt. 5 wrong PINs lock the account for 5 minutes; `app/ratelimit.py`
  allows 10 tries a minute per IP and per broker (429 + Retry-After).
- **Sessions** are a random token in an HttpOnly, SameSite=Lax cookie (Secure over HTTPS),
  30 days. No session = the demo broker **B01**, so `/` and CI keep working with no login.
- **Ownership:** every listing, client, deal, intro and photo row has a `broker_id`; every query
  filters by it. Another broker's data is reachable only through the blind network rules.
- **Phone numbers** (owners, clients, brokers) are encrypted with Fernet (AES-128-CBC + HMAC).
  The key is derived (PBKDF2) from `CHEETI_SECRET`, or from a random secret file made once next
  to the DB, so demo mode needs no setup. A separate HMAC `phone_hash` finds a broker by phone
  without decrypting. Everything shown is masked `98XXXXXX10`; the full number needs the PIN
  again and is answered with `Cache-Control: no-store`. Every reveal is in the access log.
- **Migrations** (`app/migrations.py`) are numbered and run once per DB in `BEGIN IMMEDIATE`, so
  an old Round 2 database upgrades in place.

### Talk mode: the state machine

```
 start ──► listening(asking=start) ── first answer parsed ──► listening(asking=bhk | locality | rent/price)
                │                                                   │  one MUST field at a time,
                │ "repeat" / "help"                                 │  "don't know" skips it
                ▼                                                   ▼
          same question again                         listening(asking=extras)  (asked once)
                                                                    │
                                                                    ▼
                                              confirm ── "haan / avunu / yes" ──► saved (listing + matches)
                                                 │  └── "kaadu / no" ──► listening(asking=change)
                                                 └── "cancel" (any state) ──► cancelled (nothing saved)
```

Sessions live in memory (15-minute TTL, at most 200) and belong to the broker who started
them. After too many turns Cheeti reads back what it has and asks to confirm. The language is
decided again on every turn (picked > heard by Sarvam > the words; short answers keep it).

### The blind network protocol: what is hidden when

| Stage | The client's broker sees | The listing's broker sees |
|---|---|---|
| Listing not shared (default) | nothing | — |
| Shared, blind card | bhk, area, a ₹ band, match score, trust band. No id, owner, floor, notes, address or broker. The card id is an HMAC, so the listing id can't be read back. | — |
| Intro requested / countered | his proposed split | the client blind: no name, no phone; bhk, areas, budget band, parking, tenant, move-in, score, the split offer |
| One side accepts the other's last offer | partner name + city + masked phone + a WhatsApp link (a redirect: no full number in JSON), the listing (minus owner) | the same partner details, the client's first name + requirement |
| Declined / withdrawn | nothing more | nothing more |

Both brokers must agree on the **same** split before anything is revealed (at most 6 offers).
The reveal writes one deal into each pipeline and a draft SafeSplit agreement.

### Plans + billing

`app/plans.py` is one dict (Free / Pro / Team, prices in rupees); `app/entitlements.py` decides
limits and answers **402** with an upgrade payload the app turns into a sheet. Money is integer
paise everywhere. All payments go through `app/payments.py`: provider **sandbox** without keys
("SANDBOX · no real money moves"), **Razorpay** test mode with keys (orders, Checkout, signed
webhooks; a repeated payment event never counts twice). Cheeti's own bank never holds money; a
Razorpay payment lands in Cheeti's Razorpay merchant account, where the fee stays.

### SafeSplit: the 6 locks

1. **Agreement hash:** a frozen terms snapshot + SHA-256, PIN-confirmed by both brokers (not a legal e-signature).
2. **Deal Lock:** 90 days in which closing the flat in Cheeti asks *who took it?* (closes done outside Cheeti are not seen)
3. **Payment through a licensed payment company:** paid through `payments.py` (Route on-hold
   transfers not activated), split as agreed minus plan fees (computed, not collected on cash or
   sandbox), released on both confirms or 72 hours after payment, at the next check, with no dispute.
4. **Cash path:** "I paid my partner ₹X", confirmed by the partner's PIN.
5. **Disputes + evidence:** a freeze before release, and an evidence pack (agreement + hash,
   offers, close event, payments, ledger).
6. **Trust score + network pause:** from the append-only, hash-chained `trust_ledger`; an
   overdue settlement pauses the network; a "paid directly" claim or a dispute stops the overdue
   clock. The Stats page re-verifies every chain.

### Proof + demo tools (F10)

- **Metrics:** each pipeline run writes source, language, kind and timings (stt incl. audio
  convert, parse, match, total) to `metrics`, with no text, no broker and no phone. Stats shows
  voice notes, median and p90 voice-to-card (nearest rank), runs by language and source, an
  estimated speech cost (≈ ₹0.25 per 30-second note, labelled an estimate), accuracy from
  `eval/results.json`, brokers per plan, sandbox revenue, SafeSplit totals and "chain
  verified". A missing value is `None` and shows "—".
- **Judge mode** resets both demo brokers and logs in as Ravi; the **Judge tour** has 7 coach
  marks (mic → Talk mode → Deals → Network → Privacy → Plan → a co-deal's SafeSplit timeline).
- **Stage the SafeSplit scene** runs the real code path (request 50/50 → accept → both PIN-confirm with
  the demo PINs), so the judge demo jumps straight to "rented out → settlement → pay → release".
  A demo reset removes it, including the partner's half of the co-deal.

### Trade-offs

| Decision | Why | Cost |
|---|---|---|
| No session = demo broker B01 (Pro) | `/`, CI and a judge's first tap never hit a login or a limit | Anyone without a session edits the demo data; Reset puts it back |
| Fernet with a key from env or a local secret file | Zero setup in demo mode, real encryption at rest | Lose the secret file (no `CHEETI_SECRET`) and stored numbers can't be read |
| Blind cards scored by the same matcher | One set of rules, explainable reasons | A broker could probe bands by sharing many clients; cards stay coarse (₹ band) |
| SQLite for the ledger | One file, one container | Append-only is enforced by the code, not the database |
| Talk sessions in memory | Fast, nothing to clean up | A server restart drops half-finished conversations (nothing is saved until "haan") |
| Metrics without broker id | Not personal, survives resets, nothing to export or delete | Stats are per server, not per broker |

### Failure modes (finale)

| Failure | What happens |
|---|---|
| Wrong PIN 5 times | 423, locked for 5 minutes, same lockout for reveal and sign |
| Plan limit | 402 + an upgrade sheet; the work already done is not lost |
| No Razorpay keys | Sandbox checkout, clearly labelled; nothing leaves Cheeti |
| Razorpay webhook repeats or arrives late | Stored once per event id; a repeat changes nothing |
| Partner doesn't pay a settlement in 7 days | Overdue: his network is paused (423) until he pays |
| A tampered ledger row | Its chain fails verification; Stats shows "Chain broken" |
| A broker deletes his account mid co-deal | The agreement stays for the partner, his name shows as "Deleted broker"; ledger rows keep his broker id |
| A metrics write fails | Logged as a warning; the voice note still returns its card |
| `eval/results.json` missing | Accuracy shows "—" |

## What I'd build next

1. **LLM help only for yellow fields.** Send just the transcript and the missing field names,
   accept only values that also appear in the text, and keep the result yellow until confirmed.
2. **A larger heldout set** from real broker voice notes (with consent and anonymised), with
   the eval run in CI and failing the build if the wrong-but-green rate goes up.
3. **Telugu-script input.** Parse Telugu script directly instead of relying only on Sarvam's
   romanization.
4. **A lasting cache.** A SQLite-backed STT/TTS cache. (Multi-broker accounts and co-broking
   between brokers were built in the finale, above.)
5. **WhatsApp Business API** to receive group posts and voice notes directly instead of using
   exports.
