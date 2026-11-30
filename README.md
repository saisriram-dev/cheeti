# Cheeti — speak a property, get it listed and matched

[![CI](https://github.com/saisriram-dev/cheeti/actions/workflows/ci.yml/badge.svg)](https://github.com/saisriram-dev/cheeti/actions/workflows/ci.yml)

**A Hyderabad property broker speaks a flat in Telugu-English or English; Cheeti turns it into a verified listing card, matches it to his clients and writes the WhatsApp messages.**

> Brokers live on the phone and hate typing. Their inventory sits in WhatsApp groups and paper chits.
> Cheeti listens to one voice note, fills a dozen fields, reads them back and asks only for what's missing.
> Then it finds the clients who fit and gives him a ready-to-send WhatsApp message — never a phone number.

Built for **India Runs on Voice — Round 2 (Livelihoods and small business)**.

🌐 **Live app:** [cheeti-0ijz.onrender.com](https://cheeti-0ijz.onrender.com/) (free Render instance — first load may take ~30 s to wake up)

🎬 **Demo video:** [youtu.be/4Y2sUTBV9JU](https://youtu.be/4Y2sUTBV9JU)

---

## Run in 2 minutes

No setup? Try the hosted version at **https://cheeti-0ijz.onrender.com/**. To run it yourself:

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
```

- **Two readers:** Sarvam returns an English translation and a romanized transcript. Both are parsed. The English one wins, and the romanized one fills the gaps. If they disagree on BHK, rent, price or area, the field turns amber and asks: *"Rent 28,000 or 26,000? / Rent 28,000 aa 26,000 aa?"*
- **Parser** (`app/parse.py`): reads digits, "28k", English number words and Telugu number words (*iravai enimidi velu* = 28,000, *koti iravai laksha* = 1.2 Cr). It also reads Telugu ordinals and directions, and does fuzzy locality matching with `difflib`.
- **Matcher** (`app/match.py`): uses the same scoring in both directions (listing → clients, client → listings). It only matches the same deal type, never matches closed listings, and returns the top 3 with a score of 50 or more.
- **Stack:** Python 3.11 + FastAPI, SQLite, one Jinja2 page, one vanilla JS file and Tailwind from its CDN. There is no build step.

---

## Tests

```bash
docker compose run --rm app pytest -q
```

The tests run fully offline: no network, no keys and no ffmpeg. CI runs the same suite on every push (badge above).

## Results

Accuracy on the recorded samples, field by field, and the timings are in **[RESULTS.md](RESULTS.md)**.

---

## Privacy

- **Phone numbers are masked** (`98XXXXXX10`) the moment they are heard, and they never appear in any shared message or broker-group post.
- **Audio is not stored.** Voice notes are sent to Sarvam for transcription and then dropped; only the text listing is saved, in a local SQLite file.
- All sample people are fake and labelled **(sample)**.

## What is real vs simulated

| Real | Simulated / demo |
|---|---|
| Sarvam speech-to-text (saaras:v4) and text-to-speech (bulbul:v3), when a key is set | Clients and seed listings are fake samples |
| Parser, two-reader check, matcher, read-back and WhatsApp messages — all running locally | Samples s1–s5 use a **saved transcript** (no live speech-to-text call), labelled in the UI |
| SQLite inventory: new and fixed listings are saved | WhatsApp buttons open a `wa.me` share link; nothing is sent automatically |
| Browser speech recognition in demo mode (Chrome / Edge) | Demo-mode read-back uses the device's own voice, not Sarvam |
| Group inbox reads real WhatsApp exports (Android + iPhone, .txt or .zip) | The sample group chat and its brokers are fake |

---

## Where Cheeti goes next

> **Roadmap: none of this is built yet.** Today Cheeti works in Telugu-English and English only.

**Every language Sarvam supports.** Next comes every language Sarvam Saaras understands: Assamese, Bengali, Bodo, Dogri, Gujarati, Hindi, Kannada, Kashmiri, Konkani, Maithili, Malayalam, Manipuri, Marathi, Nepali, Odia, Punjabi, Sanskrit, Santali, Sindhi, Tamil, Telugu and Urdu (+ English). Sarvam Bulbul can also speak Hindi, Bengali, Tamil, Telugu, Kannada, Malayalam, Marathi, Gujarati, Punjabi, Odia and English, so Cheeti can talk back in those too. Each new language needs one word file and 20 test clips.

**More features on the way:**
- 📸 Photos in listings
- 💬 Real WhatsApp sending (Business API)
- 🤝 Co-broking between brokers
- 👥 Team inventory for small agencies
- 📄 Rent agreements in one tap
- 📊 Weekly broker insights
- ✨ Your idea here: when 3 or more pilot brokers ask for the same thing, it goes on the roadmap.

---

## Team

- Sai Sri Ram Pitta — [@saisriram-dev](https://github.com/saisriram-dev)
- Ashwin Konakalla — [@ashwinkonakalla](https://github.com/ashwinkonakalla)

Built by voice with **Wispr Flow**.
