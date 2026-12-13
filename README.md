# Cheeti — speak a property, get it listed and matched

[![CI](https://github.com/saisriram-dev/cheeti/actions/workflows/ci.yml/badge.svg)](https://github.com/saisriram-dev/cheeti/actions/workflows/ci.yml)

**A Hyderabad property broker speaks a flat in Telugu-English or English; Cheeti turns it into a verified listing card, matches it to his clients and writes the WhatsApp messages.**

> Brokers live on the phone and hate typing. Their inventory sits in WhatsApp groups and paper chits.
> Cheeti listens to one voice note, fills a dozen fields, reads them back and asks only for what's missing.
> Then it finds the clients who fit and gives him a ready-to-send WhatsApp message — never a phone number.

Built for **India Runs on Voice — Round 2 (Livelihoods and small business)**, and kept building for the **finale (Round 3, demo on 13 Dec)**: see [Finale build](#finale-build-813-dec).

🌐 **Live app (finale):** [cheeti-finale.onrender.com](https://cheeti-finale.onrender.com/) · phone app at [/app](https://cheeti-finale.onrender.com/app) (the first load after a quiet spell takes ~15 s while Render wakes up)

🎬 **Demo video (Round 2):** [youtu.be/4Y2sUTBV9JU](https://youtu.be/4Y2sUTBV9JU)

**Built and working today (13 Dec):** Talk mode (hands-free) · Telugu-English, Hindi-English, English + Kannada-English (Bengaluru mode) · Long recording (one 5-minute note → several listings + client requirements) · Trust card before an intro · blind co-broking network with a PIN-confirmed split · SafeSplit through a licensed payment company (Razorpay **test mode**) · dispute counter-proposal (agree or propose another) · Export my data. **Not built:** the WhatsApp bot (next), photos, live payments, client follow-up reminders. Tests: **796 passed, 1 skipped** (the WhatsApp bot scenario), offline, no keys.

---

## Run in 2 minutes

No setup? Try the hosted version at **https://cheeti-finale.onrender.com/app**. To run it yourself:

```bash
docker compose up --build
```

Open **http://localhost:8000**. It works with **no keys**: browser voice (Chrome / Edge) and the five saved samples.

### Telugu voice

Copy `.env.example` to `.env` and add a Sarvam key:

```
SARVAM_API_KEY=<your Sarvam key>
```

Restart with `docker compose up --build`. The badge changes to **Live · Sarvam voice**. You can now record or upload Telugu-English voice notes and hear the read-back in a Telugu voice.

---

## Finale build (8–13 Dec)

Everything in this section was **built after Round 2**, on the `finale` branch. The Round 2 page at `/` still works as before; the new phone app lives at **`/app`**.

| Feature | What it does | Where |
|---|---|---|
| **Phone app + accounts** | Phone-first app (bottom tabs on a phone, side nav on desktop). Log in with phone + 4-digit PIN, or one tap as a demo broker. Every listing, client, deal and intro belongs to one broker. | `/app`, `app/auth.py` |
| **Privacy center** | Phone numbers encrypted at rest and masked (`98XXXXXX10`); a full number needs your PIN again. Access log, export as JSON, delete everything. Auto-lock after 5 idle minutes. | `#/privacy`, `app/crypto.py`, `app/privacy.py` |
| **Talk mode** | Hands-free: Cheeti asks only for what's missing, one question at a time, reads it back and saves on "haan". Replies in the language you spoke. | `#/talk`, `app/talk.py` |
| **Accuracy 2.0 + Hindi-English** | Hindi-English number words and phrases, a held-out test set, an optional AI second reader that may only fill fields the rules missed. | `app/lang/hi.json`, `eval/` |
| **Deals + money** | Every client ↔ flat is a deal (new → sent → visit → negotiating → closed / lost; no separate token stage) with the commission estimated and earned, in whole rupees (SafeSplit and billing use integer paise). | `#/deals`, `app/deals.py` |
| **Blind co-broking network** | Share a listing blind: other brokers see bhk, area and a ₹ band only. Names are revealed when both agree on the split; the 90-day lock starts when both PIN-confirm the agreement. | `#/network`, `app/network.py` |
| **Plans + billing** | Free / Pro / Team, limits that answer HTTP 402 with an upgrade sheet, GST invoices, Team plan (up to 5 brokers: a dashboard and the team's listings in one view). Sandbox checkout without keys, Razorpay test mode with keys. | `#/plans`, `app/plans.py`, `app/billing.py` |
| **Cheeti SafeSplit** | The 6 locks for co-broking money (below): PIN-confirmed agreement, Deal Lock, payment through a licensed payment company (sandbox without keys), cash path, disputes + evidence, trust score + network pause. | `#/trust`, `app/trust.py`, `app/payments.py` |
| **Bengaluru mode (Kannada-English)** | Kannada-English number words and Bengaluru localities; a Bengaluru broker (Namma Homes (demo)) hears replies in Kannada-English. Voice *commands* in Kannada are not built yet. | `app/lang/kn.json`, `app/areas.py` |
| **Long recording** | One voice note of up to 5 minutes → several listings and client requirements, each saved and matched like a short note. Audio stays in memory only and is dropped as soon as it is heard (ffmpeg's temp file is deleted at once). | `#/long`, `app/segments.py`, `app/longnote.py` |
| **Trust card before an intro** | One explainable score (level, score or "New", 3–4 reasons, "Why this score?") shown on both blind cards before Accept / Request intro; never a name or number. Trust filter in Settings; "trust enta?" by voice. | `app/trust_score.py`, `components/trustcard.js` |
| **Dispute counter-proposal** | In a SafeSplit dispute the other broker can agree, or propose another split. | `app/trust.py` |
| **Export my data** | Privacy → Export my data downloads `cheeti-my-data-YYYY-MM-DD.json` (laptop + Android Chrome; falls back to the share sheet, then a new tab). | `#/privacy`, `lib/download.js` |
| **Proof + demo tools** | Stats from real rows (voice-to-card median / p90, runs by language, accuracy, plans, SafeSplit totals, "chain verified"). Judge mode, a 7-stop Judge tour, "Stage the SafeSplit scene". | `#/stats`, More → Demo controls, `app/metrics.py`, `app/demo.py` |

**Not built yet** (honestly): the WhatsApp bot (next; the keys are read, nothing listens yet), photos in listings, live payments (Razorpay is in test mode only), client follow-up reminders.

### Plans + billing

| Plan | Price | Limits | Cheeti fee on a closed network deal |
|---|---|---|---|
| Free | ₹0 | 30 voice notes, 25 active listings, 1 network intro request a month | 10% of your share |
| Pro | ₹499 / month | unlimited (fair use 1,000 voice notes) | 7% |
| Team | ₹1,999 / month | up to 5 brokers, a team dashboard and the team's listings in one view | 5% |

Prices are in `app/plans.py` (one dict); GST 18% is added at checkout. Coupon `FOUNDING299` gives Pro at ₹299 / month. A request without a session is the demo broker Ravi (Pro), so `/` and CI never hit a limit.

### SafeSplit: the 6 locks

1. **Agreement hash.** An accepted intro gets a co-broking agreement: a frozen terms snapshot (split, fees, 90-day protection, rules) and its SHA-256. Both brokers PIN-confirm it (consent recorded with the hash; not a legal e-signature).
2. **Deal Lock.** For 90 days after both PIN-confirm, closing the flat *in Cheeti* asks *who took it?* (a close done outside Cheeti is not seen). The partner's client means a settlement is due; his own client or someone else means the partner is told at once and can challenge within 7 days.
3. **Payment through a licensed payment company.** The commission is paid through `app/payments.py` (Razorpay test mode with keys; sandbox without keys; Route on-hold transfers are not activated, so this is not a legal escrow account). It is split exactly as agreed, minus each side's plan fee, and released when both confirm, or 72 hours after payment at the next check (no background job) if nobody disputes. Cheeti's own bank never holds the money; with Razorpay the payment lands in Cheeti's Razorpay merchant account and the fee sits there. The fee is computed on every settlement but not collected on the cash path or in the sandbox.
4. **Cash path.** "I paid my partner ₹X" → the partner confirms with his PIN, or disputes.
5. **Disputes + evidence.** Either broker can freeze the money before release. The evidence pack holds the signed agreement + hash, every split offer, the close event, payments and the ledger.
6. **Trust score + network pause.** A score from the append-only, hash-chained `trust_ledger`; an overdue settlement pauses that broker's network until he pays. A "paid directly" claim or an open dispute stops the overdue clock.

### For judges: 60 seconds

1. Open **`/app`** → **More** → **Demo controls** → **Judge mode**. Demo data resets, you're in as **Ravi Realty (demo)**, and the 7-stop **Judge tour** starts on Home (Esc skips it).
2. **Stage the SafeSplit scene** (More → Demo controls) makes a signed 50/50 co-deal between Ravi and Sri Homes for *Priya (sample)* ↔ Sri's Kondapur 2BHK. Switch to Sri Homes (demo), say or type *"Kondapur 2BHK rented priya ki"* in **Update by voice**, then pay (sandbox) and release.
3. **More → Stats** shows the proof numbers. A dash (—) means there is no data yet; nothing is made up.

---

## What you can do

- **Speak a listing:** tap the mic and say *"Kondapur lo 2BHK, rent iravai enimidi velu, family ki matrame"*. You get a listing card with green / amber / grey / red fields.
- **Hear it + Say a fix:** Cheeti reads the card back. Say *"rent 27 thousand"* and only that field changes.
- **Matches:** the top 3 saved clients, each with a score, the reasons (✓ / ~ / ✗) and a **Send on WhatsApp** button. You can also share the listing or post it to your broker group.
- **Ask your inventory:** say or type a client requirement (*"Client Priya, 2BHK in Kondapur or Gachibowli, budget 30k, car parking"*). You get the matching listings with reasons, a WhatsApp button each and a spoken summary. Sample **s5** runs it.
- **Group inbox:** drop a WhatsApp broker-group export (*WhatsApp → group → ⋮ → More → Export chat*, `.txt` or `.zip`). Every listing message becomes a card, reposts of the same flat are merged (*Seen 3× · 2 brokers*), and client requirements come with their matching listings. **Try a group chat (sample)** runs it with no keys. Sender names are only counted; phone numbers are masked.
- **Voice updates + Today's brief:** switch to **Update** and say *"Kondapur 2BHK rented out"* or *"L02 rent reduced to 29 thousand"*. Listings older than 14 days get a *"still free?"* chip. **🔊 Today's brief** reads out what's active, new and stale.
- **Share card:** **🖼️ Share card** on any listing draws a 1080×1080 image (BHK, locality, rent or price and up to 5 details — never the owner or a phone number). On a phone it opens the share sheet; on a computer it downloads the PNG.
- **Phone-ready:** add it to your home screen (web app manifest + icon). Under 640px a bottom bar keeps the mic and Today's brief in reach.
- **Samples s1–s5:** these play the broker's recording (if the file is present) and run its saved transcript, labelled *Demo: saved transcript*. No keys needed.

---

## How it works

```mermaid
flowchart LR
    MIC["🎤 Mic / voice notes"] --> STT["Sarvam saaras:v4<br/>translate + translit"]
    MIC -. demo mode .-> BROWSER["Browser speech<br/>(en-IN)"]
    STT --> R1["Reader 1: English"]
    STT --> R2["Reader 2: romanized<br/>Telugu-English"]
    R1 --> MERGE["Two readers merged<br/>disagreements → checks"]
    R2 --> MERGE
    BROWSER --> PARSE
    MERGE --> PARSE["Parser<br/>numbers · Telugu words · localities"]
    PARSE --> MATCH["Matcher<br/>budget · area · parking · tenant · date"]
    MATCH --> SHARE["Share<br/>WhatsApp client message + group post"]
    MATCH --> READ["Read-back<br/>Telugu-English + English"]
    READ --> TTS["Sarvam bulbul:v3<br/>(device voice in demo mode)"]
    CHAT["💬 WhatsApp group export<br/>.txt / .zip"] --> INBOX["Group inbox<br/>split messages · merge reposts<br/>find requirements"]
    INBOX --> PARSE
    MATCH --> DB[("SQLite inventory<br/>listed_on · status")]
    CMD["🗣️ Voice update<br/>'Kondapur 2BHK rented out'"] --> DB
    DB --> BRIEF["🔊 Today's brief<br/>active · new · stale"]
    BRIEF --> TTS
    SHARE --> CARD["🖼️ Share card<br/>1080×1080 PNG (canvas)"]
    SHARE --> WA["💬 WhatsApp<br/>wa.me links (broker taps Send)"]
    WABOT["🤖 WhatsApp bot<br/>(next, not built)"] -.-> PARSE

    subgraph FINALE["Finale build: /app"]
        AUTH["👤 Accounts<br/>phone + PIN · sessions<br/>every row has broker_id"]
        PRIV["🔒 Privacy<br/>Fernet-encrypted phones · masked<br/>PIN to reveal · export · delete"]
        TALK["🗣️ Talk mode<br/>listening → asking → confirm → saved"]
        DEALS["💰 Deals + money<br/>sent → visit → negotiating → closed (₹)"]
        NET["🤝 Blind network<br/>blind cards · split offers · reveal on agree"]
        SAFE["🛡️ SafeSplit<br/>PIN-confirmed agreement · Deal Lock · payment"]
        PAY["🏦 payments.py<br/>Razorpay or sandbox"]
        PLANS["📋 Plans<br/>Free · Pro · Team · 402 limits"]
        STATS["📊 Stats<br/>metrics table · eval results · ledger check"]
    end
    AUTH --> DB
    PRIV --> DB
    TALK --> PARSE
    MATCH --> DEALS
    DB --> NET
    NET --> DEALS
    NET --> SAFE
    SAFE --> PAY
    PLANS --> PAY
    PARSE --> STATS
    SAFE --> LEDGER[("trust_ledger<br/>append-only, hash-chained")]
```

- **Two readers:** Sarvam returns an English translation and a romanized transcript. Both are parsed. The English one wins, and the romanized one fills the gaps. If they disagree on BHK, rent, price or area, the field turns amber and asks: *"Rent 28,000 or 26,000? / Rent 28,000 aa 26,000 aa?"*
- **Parser** (`app/parse.py`): reads digits, "28k", English number words and Telugu number words (*iravai enimidi velu* = 28,000, *koti iravai laksha* = 1.2 Cr). It also reads Telugu ordinals and directions, and does fuzzy locality matching with `difflib`.
- **Matcher** (`app/match.py`): uses the same scoring in both directions (listing → clients, client → listings). It only matches the same deal type, never matches closed listings, and returns the top 3 with a score of 50 or more.
- **Stack:** Python 3.11 + FastAPI, SQLite, Jinja2 pages, vanilla JavaScript ES modules and Tailwind from its CDN. There is no build step. Design notes: [docs/DESIGN.md](docs/DESIGN.md).

---

## Tests

```bash
docker compose run --rm app pytest -q
```

The tests run fully offline: no network, no keys and no ffmpeg. **796 passed, 1 skipped** (the WhatsApp bot scenario, not built) on 13 Dec. CI runs the same suite on every push (badge above).

## Results

Accuracy on 75 typed test sentences (text, not recorded audio), field by field, is in **[RESULTS.md](RESULTS.md)**.

---

## Privacy

| What | How |
|---|---|
| Phone numbers (owners, clients, brokers) | Encrypted at rest (Fernet, key from `CHEETI_SECRET` or a generated secret file next to the DB), shown masked `98XXXXXX10`. The full number appears only after PIN re-entry. Never in shared texts, group posts, share cards, network cards, logs or default API responses. |
| PIN | Never stored: PBKDF2-SHA256 (200,000 rounds) with a salt. 5 wrong tries lock for 5 minutes; 10 tries a minute per IP or broker answer 429. |
| Audio | Deleted within the request: a voice note is written to a temp folder only for ffmpeg, sent to Sarvam for transcription and deleted before the request ends; only the text listing is saved. |
| Your data vs other brokers | Every row belongs to one broker. Other brokers see your listings only as blind network cards, and only if you share them. |
| Access log, export, delete | In the Privacy center. Delete removes your listings, clients and account; a SafeSplit agreement the other broker needs keeps your name as "Deleted broker", and the trust ledger keeps your broker id (like `B07`). |
| Stats | The metrics table holds only source, language and timings: no text, no broker, no phone. |
| Samples | All sample people are fake and labelled **(sample)**; demo brokers are labelled **(demo)**. |

## What is real vs simulated

| Real | Simulated / demo |
|---|---|
| Sarvam speech-to-text (saaras:v4) and text-to-speech (bulbul:v3), when a key is set | Clients and seed listings are fake samples |
| Parser, two-reader check, matcher, read-back and WhatsApp messages — all running locally | Samples s1–s5 use a **saved transcript** (no live speech-to-text call), labelled in the UI |
| SQLite inventory: new and fixed listings are saved | WhatsApp buttons open a `wa.me` share link; nothing is sent automatically |
| Browser speech recognition in demo mode (Chrome / Edge) | Demo-mode read-back uses the device's own voice, not Sarvam |
| Group inbox reads real WhatsApp exports (Android + iPhone, .txt or .zip) | The sample group chat and its brokers are fake |
| Accounts, PIN login, encrypted phone numbers, privacy export + delete | Demo brokers Ravi Realty (demo) and Sri Homes (demo) with demo PINs 1111 / 2222 |
| Blind network matching, split offers, the reveal | Seed network shares; both demo brokers are run by us |
| Plan limits (402), invoices with GST, Team dashboard + team listings | **Sandbox checkout without keys: "SANDBOX · no real money moves"** |
| Razorpay **test mode** orders, checkout and webhooks when the keys are set | Razorpay test mode moves no real money; live mode is not switched on |
| SafeSplit: agreement hash, Deal Lock, settlements, disputes, hash-chained trust ledger (verified on the Stats page) | Payouts in sandbox are marked "paid out (sandbox)"; on-hold transfers need a Razorpay Route account |
| Stats: every number is counted from real rows on the server | Speech cost is an estimate (≈ ₹0.25 per 30-second note), labelled so |

---

## Where Cheeti goes next

> **Roadmap: none of this is built yet.** Today Cheeti works in Telugu-English, Hindi-English, English and Kannada-English (Bengaluru mode). Built since Round 2: see [Finale build](#finale-build-813-dec).

**Every language Sarvam supports.** Next comes every language Sarvam Saaras understands: Assamese, Bengali, Bodo, Dogri, Gujarati, Kannada, Kashmiri, Konkani, Maithili, Malayalam, Manipuri, Marathi, Nepali, Odia, Punjabi, Sanskrit, Santali, Sindhi, Tamil, Telugu and Urdu (+ English). Sarvam Bulbul can also speak Hindi, Bengali, Tamil, Telugu, Kannada, Malayalam, Marathi, Gujarati, Punjabi, Odia and English, so Cheeti can talk back in those too. Each new language needs one word file and 20 test clips.

**More features on the way:**
- 📸 Photos in listings
- 💬 Real WhatsApp sending (Business API)
- 💬 The WhatsApp bot (speak to Cheeti inside WhatsApp)
- 🔔 Client follow-up reminders
- 💳 Live payments (today: Razorpay test mode)
- 📄 Rent agreements in one tap
- 📊 Weekly broker insights
- ✨ Your idea here: when 3 or more pilot brokers ask for the same thing, it goes on the roadmap.

---

## Team

- Sai Sri Ram Pitta — [@saisriram-dev](https://github.com/saisriram-dev)
- Ashwin Konakalla — [@ashwinkonakalla](https://github.com/ashwinkonakalla)

Built by voice with **Wispr Flow**.
