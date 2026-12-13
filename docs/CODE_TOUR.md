# Cheeti code tour

Written on 12 Dec 2026 from branch `finale` at commit `802bb0a`. Every file and function named here exists in that commit. Where something is not built, this tour says so.

- **Part A** is for Ashwin and needs no coding.
- **Part B** is for Sri Ram (tech lead).
- **Part C** has 15 questions a mentor or investor will likely ask, with answers that hold for this code.

---

## PART A: Cheeti on one page (for Ashwin)

### 10 plain facts

1. A Hyderabad broker **speaks a flat** in Telugu-English, Hindi-English or English. Cheeti turns it into a listing card, finds the clients who fit, and writes the WhatsApp message for each one.
2. The **understanding is our own code**, not an AI call. Sarvam only turns the voice into text, and our rules read the text. Gemini is optional: it may only fill a field our rules left empty.
3. Each field gets a **colour**: green = sure, amber = check this, grey = not said, red = must fix. When the two readings of a voice note disagree, Cheeti asks, for example *"Rent 28,000 or 26,000?"*.
4. **Phone numbers are locked.** They are encrypted on the server and shown as `98XXXXXX10`. A full number only appears after you type your PIN again, and never in anything you share.
5. **Talk mode** is hands-free. Cheeti asks only for what is missing, one question at a time, reads it back, and saves when you say "haan".
6. **Deals and money.** Every client-to-flat pair is a deal (new → sent → visit → negotiating → closed / lost; no token stage). Deals store the commission in whole rupees; SafeSplit and billing count integer paise.
7. **The blind network.** Other brokers see only *"2BHK · Kondapur · ₹28k–30k"*. Names, owner and exact rent are revealed when **both** brokers agree on the split; the 90-day lock starts when both PIN-confirm the agreement.
8. **SafeSplit** protects the shared commission. Both brokers PIN-confirm the agreement. For 90 days, closing the flat in Cheeti asks *who took it?* (a close done outside Cheeti is not seen). The money goes through a licensed payment company; Cheeti's own bank never holds it, but with Razorpay the fee sits in Cheeti's Razorpay merchant account. There are disputes, and a trust score.
9. **Plans:** Free (₹0), Pro (₹499 a month) and Team (₹1,999 a month). The prices live in one file, `app/plans.py`.
10. **Also built (13 Dec):** Kannada-English / Bengaluru mode (`app/lang/kn.json`, city-aware localities, demo broker Namma Homes), **Long recording** (one 5-minute note → several listings + client requirements: `app/segments.py`, `app/longnote.py`, `app/routes_long.py`), the **Trust card** before an intro (`app/trust_score.py`, `components/trustcard.js`), the **dispute counter-proposal** (agree or propose another, `app/trust.py`) and **Export my data** (`lib/download.js`).
11. **Not built yet:** the WhatsApp bot (F11, next), photos in listings, live payments (Razorpay test mode only), client follow-up reminders, Kannada voice *commands* (Kannada-English listings and Talk work).

### The main screens and the file that runs each

| Screen | Address | File |
|---|---|---|
| Landing page + classic workspace (Round 2) | `/` | `app/templates/index.html`, `app/static/app.js` |
| Phone app shell (tabs, side nav) | `/app` | `app/templates/app.html`, `app/static/app/main.js`, `router.js`, `components/shell.js` |
| Log in / welcome | `#/login`, `#/welcome` | `pages/login.js`, `pages/welcome.js` |
| Home (big mic, today's brief) | `#/home` | `pages/home.js` |
| Listings / one listing | `#/listings`, `#/listings/L01` | `pages/listings.js`, `pages/listing.js` |
| Clients / one client | `#/clients`, `#/clients/C01` | `pages/clients.js`, `pages/client.js` |
| Deals | `#/deals` | `pages/deals.js` |
| Talk mode | `#/talk` | `pages/talk.js` |
| Update by voice | `#/update` | `pages/update.js` |
| Ask inventory / Group inbox | `#/ask`, `#/inbox` | `pages/ask.js`, `pages/inbox.js` |
| Network / one co-deal (SafeSplit) | `#/network`, `#/network/deal/N001` | `pages/network.js`, `pages/codeal.js` |
| Trust score | `#/trust` | `pages/trust.js` |
| Plans / pay / team | `#/plans`, `#/pay/…`, `#/team` | `pages/plans.js`, `pages/pay.js`, `pages/team.js` |
| Privacy center | `#/privacy` | `pages/privacy.js` |
| Stats (proof numbers) | `#/stats` | `pages/stats.js` |
| More (demo controls, Judge mode) | `#/more` | `pages/more.js` |

All `pages/` files are in `app/static/app/pages/`.

### Real vs sandbox / test mode

| Real (runs today) | Sandbox, test or sample |
|---|---|
| Sarvam speech-to-text and voice reply, when the key is set | Without a key: the browser's own voice and 5 saved sample transcripts |
| The parser, matcher, read-back and WhatsApp texts | WhatsApp buttons open a `wa.me` link, and the broker taps Send. Nothing is sent automatically |
| Accounts, PINs, encryption, export and delete | The demo brokers Ravi Realty (demo) and Sri Homes (demo), and all sample clients |
| The blind network, split offers and the reveal | Seed network shares. We run both demo brokers |
| SafeSplit agreements, Deal Lock, disputes, the hash-chained ledger | Payouts without keys are marked "paid out (sandbox)" |
| Razorpay **test mode** orders and webhooks, when the keys are set | Without keys: **"SANDBOX · no real money moves"**. Live Razorpay is not switched on |

### 5 numbers we can say out loud

| # | Number | Where it comes from |
|---|---|---|
| 1 | **98%** of fields read correctly (428 of 437, 75 test sentences) | `RESULTS.md` |
| 2 | **92%** on the held-out sentences (60 of 65 fields), written by a teammate and kept from the coding agent | `RESULTS.md`, held-out row |
| 3 | **2 of 437** fields shown green while wrong (rounds to 0%) | `RESULTS.md` |
| 4 | **796 tests passing**, 1 skipped on purpose (WhatsApp bot) | `docker compose run --rm app pytest -q` on 13 Dec |
| 5 | Voice-to-card time: **—** | The Stats page measures it from real runs. Read it off Stats on the day; there is no saved number |

---

## PART B: Technical tour (for Sri Ram)

### B1. One voice note, step by step (live mode, the Home mic in `/app`)

1. **Record.** `pages/home.js` → `bindBigMic` → `voice.js capture()`. With a Sarvam key, `record()` runs MediaRecorder (60 s cap). Without one, `listen()` runs browser SpeechRecognition (en-IN) and hands back text, so step 3 becomes `POST /api/text` with `source: "speech"`.
2. **Send.** `voice.js sendNote()` → `api.js api("/api/notes")` sends a multipart POST. Every write carries an `Idempotency-Key` (one per tap, see `lib/busy.js`).
3. **Middleware** (`app/main.py`), in this order: `limit_json` (JSON over 64 KB → 413), `idempotent_posts` (the same key again replays the first answer), `security_headers`, `revalidate_static`.
4. **Route** `main.voice_notes()`. No key → 400 `{"error": "key not set"}`. Then `_uploads()`, `auth.current_broker()` (no cookie = demo B01), and `over_limit(broker, "voice_note", "active_listing")` → `entitlements.guard` (402 with an upgrade payload).
5. **Audio** `main._hear()` reads and closes the upload. `audio.prepare()` runs in a thread: `to_wav()` (ffmpeg to 16 kHz mono in a temp folder that is deleted in `finally`; over 25 MB refused), then a length check (under 0.3 s or over 5 min refused), then `split_wav()` into chunks of 28 s or less.
6. **Speech-to-text** `stt.transcribe()`: a cache keyed by the audio SHA-256 (64 entries). For every chunk, both Sarvam `saaras:v4` modes, `translate` (English) and `translit` (romanized), run in parallel with `asyncio.gather`. `language_of()` picks te-en, hi-en or en.
7. **Two readers** `main._note_result()` → `pipeline.run_listing(two_readers=True)` → `read_listing()`:
   - `parse.parse_listing(text_en)` gives the primary reading.
   - `parse.parse_listing(text_original, language)` gives the backup reading.
   - `merge_readers()`: English wins, and the romanized reading fills the gaps. A disagreement on `bhk/rent/price/area_sqft` becomes a **check**.
   - `llm.fill()` lets Gemini fill only the fields that are still empty, and only if both its key and model are set.
8. **Save** `pipeline.save_new_listing()`: `privacy.mask_phones()` on the transcripts, `heard_list()`, `fuzzy_for()` (fuzzy-only fields stay amber), `privacy.owner_phone_meta()` (the full number is stored encrypted only), then `store.save_listing()`.
9. **Result** `pipeline.listing_result()`: `parse.listing_fields()` (colours), `match.match_listing()` against this broker's clients (top 3, score 50+), `share.client_message()` + `wa_link()`, `share.listing_readback()`, `share.listing_share()`. Then `with_double()` → `dupes.possible_listing()`.
10. **Count** `metrics.record(result, "voice")` (timing includes the convert step) and `entitlements.record(owner, "voice_note", n)`.
11. **Reply.** The browser shows the card (`components/result.js`). `voice.js say()` → `POST /api/tts` → `tts.speak()` (Sarvam `bulbul:v3`), or the device voice in demo mode.

Typed text and browser speech skip steps 5–7. `pipeline.run_text()` uses one reader (`detect_language()` on the words).

### B2. Fallbacks: what fails, and what Cheeti does

| What fails | What Cheeti does | Where |
|---|---|---|
| No Sarvam key | Demo mode: browser voice (en-IN) + samples s1–s5. `/api/stt`, `/api/notes`, `/api/tts` → 400 `key not set` | `config.demo_mode`, `main.py` |
| Sarvam rejects the key, is out of quota, or times out | Friendly message + 502/503/504 with "try a sample". Details go to the log only | `stt.friendly`, `stt.network_error` |
| Bad, empty, too short or too long audio; ffmpeg fails | 400 with a plain reason. With several files, one bad file doesn't sink the others | `audio.AudioError`, `main.voice_notes` |
| Gemini off, down, slow (over 5 s), or answers nonsense | The rules' answer only (`{}` from `llm.ask`). Gemini's values are re-checked by `llm.clean` | `llm.ask`, `llm.fill` |
| The two readers disagree | The field turns amber + a spoken question | `pipeline.merge_readers` |
| Unknown locality | Red field + an "add this area" chip. A learned area is per broker | `parse.new_area_offer`, `app/areas.py` |
| No mic or mic denied (browser) | A friendly line per error ("Allow the microphone…", "Type it, or try a sample") | `voice.js VOICE_ERRORS` |
| Browser has no SpeechRecognition (e.g. Firefox) | "Voice needs Chrome or Edge here. Type it, or try a sample." | `voice.js` |
| No network or a slow server (browser) | `api()` never throws: a 20 s timeout, "Can't reach Cheeti right now. Check your connection and retry." | `static/app/api.js` |
| Double tap or retry of a write | The same `Idempotency-Key` → the first answer is replayed (24 h); a 5xx is not kept | `app/idempotency.py` |
| No Razorpay keys | Sandbox provider, labelled "SANDBOX · no real money moves" | `payments.provider` |
| Razorpay doesn't answer or refuses | `PaymentError` → a friendly 502/400. Nothing is marked paid | `payments._call` |
| Bad payment or webhook signature | 400. Nothing is marked paid, and nothing changes | `payments.verify`, `verify_webhook` |
| Razorpay Route not active | Release is recorded by Cheeti; it never claims a bank payout | `trust._payout_note`, `payments.route_failed` |
| Free plan limit reached | 402 + upgrade sheet (`components/upgrade.js`) | `entitlements.PlanLimit` |
| Hostile input (1 MB text, NaN, 1e309, wrong types) | 413 / friendly 400, never a 500 | `main.limit_json`, `pipeline._to_int` |
| Any unexpected error | 500 `{"error": "Something went wrong. Try a sample."}`, stack trace in the log only | `main.unexpected_error` |
| Brand-new or deleted DB file, 2+ processes starting together | Migrations + seeds run once; WAL switch retried for up to 5 s | `store.init_db`, `store._wal_on` |
| WhatsApp keys set | **Nothing listens yet** (F11 not built). `config.whatsapp_enabled()` only shows in `/api/health` | `config.py` |

### B3. State machines

The full allowed and forbidden moves, with the test for each, are in `docs/TEST_MATRIX.md`. Short versions:

**Listing** (`listings.status`)

| From | To | How |
|---|---|---|
| — | active | voice / text / sample / Talk save (Free plan: 25 active max) |
| active | closed | "L01 rented out", `/fix status closed`. With a signed co-deal it first asks *who took it?* (409 `ask_closed_to`) |
| closed | active | "L01 available again". SafeSplit: due → cancelled; held → needs both PINs |

**Deal** (`deals.stage`, `deals.STAGES`)

| Stages | Rule |
|---|---|
| new → sent → visit → negotiating → closed / lost | Any stage can move to any other by PATCH. A network deal can't close until the agreement is signed (409 `need: sign`) |

**Intro** (`intros.status`)

| From | Action | To |
|---|---|---|
| — | request (client broker, card score 60+) | requested |
| requested | accept / counter / decline (listing broker) | accepted / countered / declined |
| countered | agree / counter back (client broker) | accepted / requested |
| requested, countered | withdraw (client broker) / unshare (listing broker) | withdrawn / cancelled |

There are at most 6 offers (`network.MAX_OFFERS`). The other states are final.

**Agreement** (`agreements.status` + `closure` JSON)

| From | To | How |
|---|---|---|
| — | draft | intro accepted (one per intro) |
| draft | signed (+90-day Deal Lock) | both sides PIN-confirm |
| signed | closure: settled / elsewhere / challenged / ended | listing or deal close, challenge, 7 days pass |
| — | void | exists in the schema; **no code sets it** |

**Settlement** (`settlements.status`)

| From | To | Trigger |
|---|---|---|
| — | due | closed to the partner's client / network deal closed |
| due, overdue | awaiting_payment | checkout (SafeSplit) or "I paid my partner ₹X" (direct) |
| due, awaiting (SafeSplit) | overdue | 7 days pass (`trust._tick`) |
| awaiting / overdue | held | sandbox paid or Razorpay verified |
| held | released | both PINs, or 72 hours after payment, at the next check, with no open dispute |
| awaiting (direct) | settled_direct / disputed | the partner confirms with PIN / denies |
| any before release | disputed | either party |
| due, overdue, awaiting / held | cancelled | listing reopened (held needs both PINs: a refund) |

**Dispute** (`disputes.status`): open → proposals by either side → resolved when the **other** side agrees with a PIN.

**Plan** (`brokers.plan`)

| From | To | How |
|---|---|---|
| signup | Pro trial (14 days) | `entitlements.trial_values` |
| trial / paid | free | the end date passes (checked on read) |
| free | pro / team | checkout + confirm (one invoice) |
| pro / team | cancelled flag | stays until `plan_until`, then free |
| no session | pro | always (demo B01), so `/` and CI never hit a limit |

**Talk mode** (in memory, `talk._sessions`: 15-minute TTL, at most 200 sessions)

| state | asking | Next |
|---|---|---|
| listening | start → bhk → locality → rent / price → extras | the next missing field, or confirm (after 8 turns at most) |
| confirm | confirm | "haan" → saved; "kaadu, 30 velu" → fixed, confirm again; "no" → change |
| listening | change | back to confirm |
| saved / cancelled | — | a further turn → 409; "cancel / aapu / vaddu / ruko" at any time → cancelled |

### B4. The SafeSplit ledger hash chain

- **Table:** `trust_ledger` (migration `m010_safesplit`). There is **one chain per co-deal** (`intro_id`).
- **Writing:** `trust.append(conn, intro_id, actor, event, data, moment)`.
  - `prev` = the hash of the chain's last row, or `GENESIS` (64 zeros).
  - `row = {intro_id, at, actor, event, data, prev_hash}`.
  - `hash = SHA-256(prev + _canon(row))`, where `_canon` is JSON with sorted keys and no spaces.
- **Checking:** `trust.verify_chain(intro_id)` → `_verify()` walks the rows in id order. It recomputes every hash from the one before. The first mismatch returns `{ok: False, broken_at: row id}`.
- **Where it shows:** `metrics.safesplit()` runs `_verify` on every chain for the Stats page ("chain verified").
- **Append-only:** no code path updates or deletes ledger rows. `tests/test_trust.py::test_ledger_is_append_only_in_code` searches `app/*.py` for `UPDATE|DELETE FROM trust_ledger`. There is **no database trigger**: the chain *detects* an edited row (`test_tampering_one_ledger_row_breaks_the_chain`), but it doesn't stop someone with file access from rewriting a whole chain. The chain isn't anchored anywhere outside the DB.
- **Agreement hash:** `trust.terms_hash()` is a SHA-256 of the frozen terms (split, fees, 90-day protection, rules). The `redacted` flag added after an account delete is not part of it.
- **Trust score:** `trust._score_from()` uses only ledger events of agreements that still exist. It starts at 70; +5 per settlement (up to +25), +5 if 2+ settlements and no disputes; −15 per overdue, −20 per dispute lost. Bands: Trusted 80+, New 50+, Low below that.

### B5. The blind network: what is hidden, and when

| Moment | The other broker sees | Hidden | Code |
|---|---|---|---|
| A listing is shared | bhk, deal, type, locality, **₹ band**, furnishing, parking, tenant, available-from, score, trust band + settled count | listing id, owner, floor, notes, exact amount, broker name/id | `network.blind_listing`, `trust.chips_in` |
| Opportunity card id | `op_` + 24 hex of an HMAC of (viewer, client, listing) | the listing id can't be read back; it is re-derived on request | `network._token` |
| Request received | the client's deal, bhk, areas, **budget band**, parking, tenant, move-in, furnishing, score | client name and phone | `network.blind_client` |
| Declined / withdrawn / cancelled | nothing more | everything | `network._stop` |
| **Accepted** (both agreed on the split) | the full listing and the client's first name | the owner name and phone (`revealed_listing` drops them; notes masked) | `network._finalize`, `revealed_listing` |
| Partner's WhatsApp | a 302 redirect to `wa.me` | the number never sits in JSON | `network.whatsapp_link` |
| Overdue broker | their shares drop out of every card | — | `trust.paused_ids` |

### B6. Security

| Topic | How | Code |
|---|---|---|
| PIN storage | PBKDF2-SHA256, 200,000 rounds, random salt per broker. Compared with `hmac.compare_digest` | `auth._hash_pin`, `_check_pin` |
| PIN lockout | 5 wrong PINs → locked 5 minutes (423) on login, reveal, verify, sign, release, cancel, agree and delete alike | `auth.MAX_TRIES`, `LOCK_SECONDS` |
| Rate limit | Over 10 tries a minute per IP or per broker/phone → 429. The phone key is an HMAC, never the number | `app/ratelimit.py` |
| Sessions | Random 32-byte token cookie `cheeti_session`, 30 days. Logout and "log out all devices" | `auth.py`, `routes_auth.py` |
| Encryption at rest | Fernet. The key is PBKDF2 of `CHEETI_SECRET`, or of a generated `cheeti.secret` file next to the DB | `app/crypto.py` |
| Phone lookup without storing it | HMAC-SHA256 `lookup_hash` | `crypto.lookup_hash` |
| Masking | `98XXXXXX10` in every default response; transcripts masked before saving; share texts pass through `share.scrub` | `crypto.mask_phone`, `privacy.mask_phones` |
| Full number | Only `POST /api/listings/{id}/owner-phone` / `/api/clients/{id}/phone` with the PIN; logged in the access log | `privacy.owner_phone`, `client_phone` |
| Logs | Validation errors log only the field path + type, never the values | `main.validation_error` |
| Idempotency | Table `idempotency` keyed by (key, broker, route), 24 h. Not used for auth, webhook, `/pay/`, TTS or demo routes | `app/idempotency.py` |
| Razorpay checkout | HMAC-SHA256 of `"<our stored order id>|<payment_id>"` with the key secret must match, and only **our** stored order ids are checked | `payments.verify`, `routes_payments.confirm` |
| Razorpay webhook | HMAC-SHA256 of the **raw body** with `RAZORPAY_WEBHOOK_SECRET`. Event id de-duplicated in `payment_events`; only `payment.captured` / `order.paid` act | `payments.verify_webhook`, `routes_payments.webhook` |
| Headers | `nosniff`, `frame-ancestors 'none'`, `X-Frame-Options: DENY`, strict referrer | `main.SECURITY_HEADERS` |
| Data isolation | Every row has `broker_id`. Another broker's id gets 403/404 on every route | `tests/scenarios/test_sc_security.py` |

### B7. Payments: Razorpay test mode vs sandbox

- **Choosing the provider:** `payments.provider()` returns `razorpay` when both `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` are set, else `sandbox`. `test_mode()` is true when the key id starts with `rzp_test_`. The badge says "Razorpay TEST mode · test money only" or "SANDBOX · no real money moves".
- **Sandbox:** `create_order()` returns `sbx_<ref>_<hex>`. `verify()` accepts it because no money moves. On release, each payout says "paid out (sandbox)".
- **Razorpay:**
  1. `_razorpay_order()` → `POST /v1/orders` (paise, INR, receipt, notes).
  2. The browser opens Standard Checkout (`static/app/razorpay.js`).
  3. The browser sends the result to `/api/payments/razorpay/confirm`, which checks the signature.
  4. The webhook does the same server to server. Whichever comes first completes the payment once.
  5. Split payouts use Route transfers on hold (`transfer_on_hold`, `release_hold`). If Route isn't active, release is "recorded by Cheeti (bank payout after Razorpay Route activation)".
- **Rules:** money is integer paise only (`create_order` refuses anything else). Cheeti's own bank never holds money, but a Razorpay payment lands in Cheeti's Razorpay merchant account and the fee stays there. The fee is computed but not collected on the cash path or in the sandbox. Live mode is not switched on.

### B8. Tests, CI, eval

| What | Count | Command |
|---|---|---|
| Unit + scenario tests (offline: temp DB, no keys, no network, no ffmpeg) | **796 passed, 1 skipped** (13 Dec). The skip: the WhatsApp bot scenario (F11) | `docker compose run --rm app pytest -q` |
| Scenario tests only | 60 test functions in 8 files (some parametrised, so more cases) | `docker compose run --rm app pytest -q tests/scenarios` |
| Live smoke test against a running app | 150/150 keyless on 12 Dec (`BUGS_FOUND.md`) | `python scripts/smoke_test.py [base_url] [--live]` |
| Parser eval | 75 rows: 50 dev, 10 held-out, 15 held-out v2 | `python eval/run_eval.py [path/to/test_set.csv] [--out results.json]` |
| Load test | no saved result | `python scripts/load_test.py --base http://localhost:8000 --per-broker 50` |
| DB backup | — | `python scripts/backup_db.py --out backups` |

- **CI** (`.github/workflows/ci.yml`) runs on every push and pull request:
  - `tests`: Python 3.11 runs `pip install -r requirements.txt` then `pytest -q`.
  - `judge-sim`: fresh checkout, no `.env`, `docker compose up --build -d`, then checks that `GET /` contains "cheeti", that `/api/health` has `demo_mode":true`, and that `POST /api/text` returns "Kondapur".
- **Watch out:** the Stats page reads `eval/results.json`, which is the **60-row run of 10 Dec**. `RESULTS.md` is the **75-row run of 12 Dec**. Both show held-out 92% (60/65), but the "all" numbers differ. Running `python eval/run_eval.py` again would rewrite `results.json` and bring the Stats page in line with `RESULTS.md`.

---

## PART C: 15 questions a mentor or investor will ask

1. **"Isn't this just a wrapper around Sarvam and Gemini?"**
   No. Sarvam only turns audio into text. Reading the fields (`app/parse.py`, ~1,000 lines), the two-reader check, the matcher, the read-back, Talk mode and SafeSplit are our own code. Gemini is off unless its key + model are set, and it may only fill fields the rules left empty.

2. **"What happens if Sarvam is down or there's no key?"**
   With no key, it runs in demo mode: browser speech and saved samples, plus typing, which works fully. If Sarvam fails, the broker gets a friendly message with "try a sample" (`stt.friendly`), never a crash.

3. **"How accurate is it, and how do you know you didn't overfit?"**
   It reads 98% of fields (428/437) on 75 test sentences. On held-out rows that a teammate wrote and kept from the coding agent, it reads 92% (60/65), and `run_eval.py` prints failure details for dev rows only.

4. **"Why rules and not an LLM for parsing?"**
   Rules are instant, free, work offline, and never invent a rent. Only 2 of 437 fields came out green while wrong. Anything unsure is shown amber.

5. **"How do you protect a broker's inventory and phone numbers?"**
   Phones are Fernet-encrypted at rest and masked everywhere. A full number needs the PIN again and is logged. Other brokers see only blind cards, and only of listings the broker chose to share.

6. **"What stops two brokers from cutting Cheeti out after the intro?"**
   For 90 days after both PIN-confirm, closing that flat in Cheeti makes Cheeti ask *who took it?*. A "not your client" answer can be challenged for 7 days. Honestly, a deal closed entirely offline, without telling Cheeti, can't be detected by this code.

7. **"Does Cheeti hold the money? Are you licensed?"**
   No. Every payment goes through `app/payments.py` to Razorpay (a licensed payment company), or a labelled sandbox. Only Razorpay test mode has been used. Automatic split payouts need Razorpay Route, which isn't activated yet.

8. **"How do you make money?"**
   Pro is ₹499/month and Team ₹1,999/month (the `FOUNDING299` coupon gives Pro at ₹299). There is also a fee on closed network deals of 10% / 7% / 5% of the broker's share, by plan. No real revenue yet: payments are sandbox or test mode.

9. **"Which languages work today?"**
   Telugu-English, Hindi-English, English and Kannada-English (Bengaluru mode), in parsing, read-back and Talk mode. Kannada-English uses `app/lang/kn.json` and the Bengaluru localities in `app/data/cities/`; the broker's city picks the localities. Not built: Kannada voice *commands* (like "LK01 hoytu").

10. **"Is the WhatsApp bot real?"**
    No. The keys are read (`config.whatsapp_enabled`) but no route listens. Today WhatsApp means `wa.me` share links and importing group exports. Note: the Pro plan's feature list in `plans.py` already says "WhatsApp bot".

11. **"How do you know it works?"**
    796 offline tests pass (1 skipped on purpose), including 60 scenario tests built from a state-machine matrix (`docs/TEST_MATRIX.md`). CI also starts the app keyless like a judge would. The F15 bug hunt found and fixed 15 bugs (`BUGS_FOUND.md`).

12. **"Can someone guess a 4-digit PIN?"**
    After 5 wrong tries anywhere, the account locks for 5 minutes. More than 10 tries a minute per IP or account gets a 429. PINs are stored only as PBKDF2 hashes (200,000 rounds).

13. **"What if someone edits the database to change a deal record?"**
    Each SafeSplit event is hash-chained, so editing one row breaks `verify_chain`, and the Stats page shows it. It detects tampering but can't prevent it: there's no DB trigger and no outside anchor.

14. **"Will it scale?"**
    It is one FastAPI app on one SQLite file in WAL mode, with every write in one short transaction. That fits a pilot; we have no measured capacity number to quote. Moving to Postgres would mean rewriting `store.connect` and the SQL that uses SQLite features.

15. **"How fast is voice to card?"**
    The Stats page measures it from real runs (median and p90, convert time included) and shows "—" until there is data. We have no saved number, so read it off Stats on demo day.

---

**Read these first:** `app/pipeline.py` (the whole voice-to-card path in one file) and `app/trust.py` (SafeSplit: agreements, settlements, ledger).
