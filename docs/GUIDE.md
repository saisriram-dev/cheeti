# Cheeti — your guide

This guide explains the app in plain words. Read it once before you demo.

---

## 1. What Cheeti is

- A broker **speaks** a flat (Telugu-English or English). Cheeti **writes it down** as a clean listing card.
- It **finds the clients** who fit that flat and **writes the WhatsApp message** for each one.
- It also reads **WhatsApp broker-group chats**, keeps the inventory **fresh by voice**, and reads out a **daily brief**.

**Who it is for:** small property brokers in Hyderabad. They work from their phone and from WhatsApp groups.

**The problem:** brokers hate typing. Their flats live in voice notes, WhatsApp groups and paper slips ("cheeti" = a small paper slip). Details get lost, the same flat is posted five times, and a client waits while the broker searches. Cheeti turns one voice note into a listing, a match and a message in a few seconds.

---

## 2. How to run it

You need **Docker Desktop** running.

### Without keys (demo mode, like a judge)

1. Make sure there is **no `.env` file** (or rename it to `env.off`).
2. Run:
   ```
   docker compose up --build
   ```
3. Open **http://localhost:8000**.
4. The badge at the top says **Demo**. Voice uses the browser (Chrome or Edge). The 5 samples work.

### With keys (live mode)

1. Copy `.env.example` to `.env`.
2. Fill in:
   ```
   SARVAM_API_KEY=your real key
   GEMINI_API_KEY=your real key     (optional)
   GEMINI_MODEL=gemini-model-name   (optional)
   ```
3. Run `docker compose up --build` again.
4. The badge now says **Live · Sarvam**. The mic now records audio and sends it to Sarvam. You also get the **Upload voice notes** button.

### How to stop it

- If it runs in the window: press **Ctrl + C**, then `docker compose down`.
- If you started it with `-d`: run `docker compose down`.

The database lives inside the container. After `docker compose down`, the next start begins fresh with the sample data again.

### Check that everything works (1 minute)

With the app running, run `python scripts/smoke_test.py`, or `python scripts/smoke_test.py --live` with keys. Every line should say **PASS**.

---

## 3. A tour of the page

The page is one long page. From top to bottom:

### Top bar
- **Cheeti చీటీ** logo: jumps back to the top.
- **How it works · The app · Business** links: scroll to those sections (only on wide screens).
- **?** button: shows 3 quick tips (Speak here → Check here → Send here). These tips also appear by themselves on the first visit.
- **Badge**: **Demo** (no key) or **Live · Sarvam** (key set). Hover over it to see what it means.
- **Try it**: jumps to the app.

### Hero (the dark part at the top)
- Big title "Speak a property. We'll write the slip." with a paper slip showing sample s1.
- **Start talking**: scrolls to the app and starts the mic.
- **Play a sample**: scrolls to the app and runs sample s1.

### The app
At the top are 3 steps: **1 Speak · 2 Check · 3 Send**. Tap a step to jump to that part. Below are **4 tabs**. On a phone they sit at the bottom of the screen.

#### Tab 1 — New (New listing)
**Left side, the input card:**
- **Big round mic**: tap, speak a flat, tap again.
  - Demo mode: the browser listens (Chrome/Edge). It stops by itself after 2 seconds of silence.
  - Live mode: it records audio and sends it to Sarvam. The timer and wave move while it records.
  - In Firefox you see: "Voice needs Chrome or Edge — type below or try a sample".
- **Or try a sample**: 4 listing samples (s1–s4). Each has a speaker icon, which means a real recording exists.
- **Upload voice notes** (live mode only): pick one or more audio files. Each file becomes one listing, shown as a strip of notes you can switch between.
- **Or type what the broker said** + **Make the listing**: type a listing as text.

**Right side, the story:** after you speak, a card appears with 4 numbered parts:
1. **What we heard**
   - For samples, a **"Demo: saved transcript"** tag and an audio player with the real recording.
   - The original words (Telugu-English). Some words are underlined: hover or tap them to see what they mean, for example "iravai enimidi velu → 28,000".
   - The English translation.
   - **Timing chips**: Speech · Read · Match · Total (plus Audio in live mode). These show how fast each step was.
2. **The listing**
   - A big title (e.g. "2BHK · Kondapur") and the big rent or price.
   - The **read-back** in Telugu-English, with English below it.
   - A line like "2 things to check" or "All the must-have details are here".
   - **Field chips**:
     - **Green** = heard. Tap to change it.
     - **Yellow** = a must-have is missing (rent or sale, BHK, area name, rent — or price for a sale), or the two readers disagreed. It shows a question like "What's the rent? / Rent enta?" and a box to answer.
     - **Grey "not said"** = a nice-to-have is missing (deposit, floor…). Tap to add it.
     - **Red** = Cheeti did not know the area. Pick it from the dropdown.
   - **🔊 Hear it**: reads the read-back out loud. Live: Sarvam's Telugu voice. Demo: the device voice.
   - **🎤 Say a fix**: speak a correction, e.g. "rent 27 thousand". Only the fields you say change.
   - **Type a fix** box + **Fix it**: the same, but typed.
   - The ID tag (e.g. **L009**) and freshness chips (e.g. "Listed today").
   - **+ New listing** and **✕**: start over.
3. **Clients who fit**: the top 3 saved clients (score 50+). Each one has a **score bar**, reasons (✓ good, ~ close, ✗ bad, ? unknown), and a **Send to Priya on WhatsApp** button. The best one has a **Best fit** ribbon.
4. **Send** (phone numbers are never shared):
   - **Share listing on WhatsApp**: opens WhatsApp with the client message.
   - **Post to broker group**: opens WhatsApp with the short "AVAILABLE · 2BHK · Kondapur…" post.
   - **🖼️ Make a share card**: makes a square PNG picture of the listing. On a phone it opens the share sheet; on a laptop it downloads. It has no owner name and no phone number.
   - **Copy text**: copies the message.
   - **See the messages first**: opens a preview of both texts.

#### Tab 2 — Find (Find for a client) = "Ask your inventory"
- Type or speak (small mic button) what a client needs, e.g. "Client Priya, 2BHK in Kondapur or Gachibowli, budget 30k, car parking".
- **Find matching flats** shows the top flats, each with a score, reasons and **Send this flat to Priya on WhatsApp**.
- **Or try a sample** runs s5 (Priya's requirement).
- **Hear it** reads out the top matches. **Copy requirement** copies the text.

#### Tab 3 — Import (Import a group) = "Group inbox"
- The card explains how to export a WhatsApp group (⋮ → More → Export chat).
- **Upload chat export (.txt or .zip)**: your real export.
- **Try a sample group chat**: a fake broker group.
- You see a **summary**: 13 messages → 7 listings found → 5 unique (2 reposts merged) → 1 client requirement, and 1 voice note skipped in demo mode because it needs a Sarvam key.
- Then you see **one card per flat**. Each card shows how many times it was posted and by how many brokers, its top client match, **Open listing** and **Share card**.
- The **Client requirements** section shows the requirement found in the chat, with **Open in Find for a client**.
- Sender names are only counted, never shown. Phone numbers are masked.

#### Tab 4 — Inventory (My inventory)
- **Today's brief** (dark card) + **Hear today's brief**: reads out loud, for example "14 active listings, 6 new today, 3 listings over 14 days old — check they're still free. Best match: Priya — Kondapur 2BHK ₹28,000." Chips show *active*, *new today* and *stale — still free?*.
- **Update by voice**: type or speak (small mic) an update and press **Update my listings**:
  - "Kondapur 2BHK rented out" → marks it closed. Closed flats never match again.
  - "L06 available again" → opens it again.
  - "L02 rent reduced to 29 thousand" → changes only the rent.
  - If more than one flat fits, Cheeti asks **"Which listing?"** and shows buttons.
  - A result card shows **old → new** values and has a **Hear it** button.
- **My listings**: every flat, newest first, with freshness chips ("Listed 3 days ago", amber "16 days old — still free?", grey "Rented" / "Sold"). Each one has **Rented out** (or **Sold**) / **Available again** buttons and **Share card**.
- **My clients (sample)**: the saved fake clients and what they want.

### Gemini second reader (hidden helper, no button)
- Only on when `GEMINI_API_KEY` and `GEMINI_MODEL` are set. Then `/api/health` says `"llm": "gemini"`.
- After the rules parser runs, Gemini is asked **only about fields that are still empty**. The rules always win.
- Every answer from Gemini is checked (wrong field names or values are dropped). If Gemini is slow (over 5 seconds) or fails, Cheeti just uses the rules.
- You will not see a button. You may just see fewer grey "not said" chips.

### Below the app
- **How it works**: 5 steps (Voice → Two readers → Rules parser → Matcher → WhatsApp).
- **The honest number**: **74%** of fields right on 10 notes the parser never saw, with a bar for each field.
- **Why brokers care**: 3 big lines.
- **What's next — Round 3**: 4 ideas, clearly marked "not built yet".
- **Footer**: **Open the app** button, privacy notes, "Sample people are fake".

---

## 4. The 5 samples

| Sample | What it is | What it shows |
|---|---|---|
| **s1** | Telugu-English · 2BHK Kondapur | **The best one.** Real Telugu numbers ("iravai enimidi velu" = ₹28,000, "moodo floor" = 3rd floor, "advance rendu nelalu" = 2 × rent = ₹56,000). Every field is green. 3 clients match: Priya 90, Rahul 85, Anjali 65. |
| **s2** | English · 3BHK Gachibowli | Plain English. Rent 45,000, deposit 1 lakh, fully furnished. Matches Sneha 95 and Ravi 75. Only "facing" is grey. |
| **s3** | Missing details · 1BHK Madhapur | A short note: "rent padihenu velu (15,000), bachelors ok". It shows lots of **grey "not said"** chips. Tap one to add it. Matches Vikram and Divya at 70. |
| **s4** | Noisy room · 3BHK for sale Kukatpally | A **sale**. "koti iravai laksha" = ₹1.2 Crore, "ammakaniki" = for sale. Matches Kiran 80. |
| **s5** | Client requirement (in Find) | Priya needs a 2BHK, Kondapur or Gachibowli, budget 30k, car parking, before Dec 15 → top flats L01, L02 (and the s1 flat if you ran it first). |

**Best for the video: s1** (it shows Telugu understanding and 3 matches), then **s5** (the reverse search), then the **sample group chat**.

To show a **yellow** chip, type: `2BHK in Kondapur, car parking, family only` (no rent, no "for rent"). You will see two yellow chips: "Rent or sale? / Adde aa, ammakam aa?" and "What's the rent? / Rent enta?".
To show a **red** chip, type an area Cheeti doesn't know, e.g. `2BHK in Rampur, rent 20 thousand`.

---

## 5. The 2:50 demo video — click path

Start keyless, or live if your keys work (live is more impressive). Before recording, run `docker compose down` then `up`, so the data is fresh. Use Chrome, and set the window to phone size or full laptop.

| Time | Click | Say |
|---|---|---|
| 0:00–0:15 | The page is at the top (hero). | "This is Cheeti. Hyderabad property brokers live on WhatsApp and hate typing. Cheeti lets them just speak." |
| 0:15–0:25 | Click **Play a sample**. | "Here a broker speaks a flat in Telugu-English, the way they really talk." |
| 0:25–0:55 | Let the s1 audio play. Hover over **iravai enimidi velu**. | "Cheeti understood 'iravai enimidi velu' as 28,000 rupees, 'moodo floor' as third floor, and 'two months advance' as 56,000. Every field is green." |
| 0:55–1:05 | Click **🔊 Hear it**. | "It reads it back in Telugu-English, so the broker can check without reading." |
| 1:05–1:20 | In **Type a fix**, type `rent 27 thousand`, then **Fix it**. | "A wrong number? Just say the fix. Only the rent changes, and the matches update." |
| 1:20–1:40 | Scroll to **Clients who fit**. Point at Priya's reasons. | "Three saved clients fit. Each score has reasons: within budget, wants Kondapur, car parking." |
| 1:40–1:55 | Click **Send to Priya on WhatsApp** (WhatsApp opens; close it). Then click **Make a share card**. | "One tap writes the WhatsApp message. No phone number is ever shared. There's also an image card for status or groups." |
| 1:55–2:10 | Click the **Find** tab, then the s5 sample. | "It works the other way too: speak what a client needs, and get the best flats from your inventory." |
| 2:10–2:30 | Click the **Import** tab, then **Try a sample group chat**. | "Brokers drown in group chats. Drop in a WhatsApp export: 13 messages became 5 unique flats, reposts merged, and a client requirement was found." |
| 2:30–2:45 | Click the **Inventory** tab. Type `L06 rented out`, then **Update my listings**. Click **Hear today's brief**. | "Keep it fresh by voice: 'rented out' and it never matches again. And every morning, a spoken brief." |
| 2:45–2:50 | Scroll to **The honest number** (74%). | "We tested on notes it never saw: 74% of fields right, and anything missing is asked, not guessed. That's Cheeti." |

Tip: if live voice works, replace 0:15–0:55 with a real mic recording of you saying the s1 sentence.

---

## 6. How it works inside

```
 Broker's voice / typed text / sample / WhatsApp export
        │
        ▼
 ┌──────────────┐  no key: browser speech (Chrome)
 │ Speech       │  key:    Sarvam saaras:v4 → English text + romanized Telugu text
 └──────┬───────┘
        ▼
 ┌──────────────┐  rules + Telugu word list (app/lang/te.json) + fuzzy area match
 │ Parser       │  two readers: English + romanized; disagree → yellow + question
 │ (+ Gemini)   │  optional Gemini fills only empty fields
 └──────┬───────┘
        ▼
 ┌──────────────┐        ┌──────────────┐
 │ SQLite store │◄──────►│ Matcher      │ listing ↔ clients, score + reasons
 └──────┬───────┘        └──────┬───────┘
        ▼                       ▼
 ┌──────────────────────────────────────┐
 │ Share: client msg, group post,       │──► wa.me links (WhatsApp opens)
 │ read-back (Sarvam bulbul:v3 voice)   │──► 🔊 Hear it
 └──────────────────────────────────────┘
```

**One paragraph per file:**

- **app/main.py** — The web server (FastAPI). It shows the page, has the main API (samples, text, amend, fix, listings, clients, stt, notes, tts), and turns every error into a friendly message. It also loads every `routes_*.py` file by itself.
- **app/config.py** — Reads the keys from environment variables. A key that is empty or starts with "your_" counts as missing, which means demo mode.
- **app/parse.py** — The brain. It turns a sentence into fields: numbers (English and Telugu words, "28k", "1.2 crore"), BHK, area, rent, deposit, floor, facing, parking, tenant, dates and owner. It masks phone numbers first. It also reads client requirements.
- **app/lang/te.json** and **en.json** — The word lists: Telugu number words (iravai = 20, velu = thousand…), ordinals and directions.
- **app/pipeline.py** — The glue. Text → parser (one or two readers, then Gemini) → save → match → share, and it builds the RESULT the page draws. It also handles amend and fix.
- **app/llm.py** — The optional Gemini second reader. It only fills empty fields, checks every value, and gives up after 5 seconds.
- **app/match.py** — Scores a flat against a client (budget, area, nearby area, parking, family/bachelor, move-in date, furnishing). The same rules work both ways. It keeps the top 3 with a score of 50 or more.
- **app/share.py** — Writes the WhatsApp client message, the broker-group post, the wa.me links and the read-back. It never includes a phone number.
- **app/store.py** — The SQLite database. It loads the sample clients and listings on the first start and saves new listings as L009, L010…
- **app/stt.py, app/audio.py, app/sarvam.py** — Live voice. audio.py turns any recording into small 16 kHz WAV pieces (using ffmpeg in the container). stt.py sends them to Sarvam and gets English + romanized text.
- **app/tts.py** — Sends the read-back text to Sarvam bulbul:v3 and gets a WAV back (cached).
- **app/inbox.py + app/routes_inbox.py** — Group inbox. Reads a WhatsApp .txt/.zip export, splits it into messages, finds listings and requirements, merges reposts of the same flat (same BHK, area and deal, price within 5%), and saves them.
- **app/commands.py + app/routes_update.py** — Voice updates ("rented out", "available again", "rent reduced to…") and the `/api/brief` route.
- **app/brief.py** — Builds Today's brief: active, new today, stale (over 14 days) and the best fresh match, in English and Telugu-English.
- **app/templates/index.html** — The one HTML page (Tailwind from a CDN).
- **app/static/app.js** — All the page logic: mic, samples, chips, fixes, matches, share card, tabs, group inbox, inventory and brief.
- **app/static/fx.js + styles.css** — Looks and motion only (animations, colours). If the animation libraries fail to load, the page still works.
- **tests/** — 133 offline tests (no internet, no keys). **eval/** — the accuracy test (RESULTS.md). **scripts/smoke_test.py** — checks a running app end to end.

---

## 7. Ten likely judge questions

1. **Why not just use ChatGPT/Gemini to read the listing?**
   Rules are fast, free, work offline and can explain every field. Gemini is optional and only fills gaps. The rules always win, so it never invents a rent.
2. **How accurate is it?**
   On 10 notes it never saw, written by a teammate after the parser was frozen: **74% of fields right**. On our own dev notes it is 100%, but that number doesn't count. Missing fields are asked, not guessed.
3. **What is the biggest weakness?**
   Area names. Locality was right in only 3 of 10 because those areas aren't in our list yet. Also, 15% of fields were green but wrong. The next fix is "flag, don't guess".
4. **Does it work without internet or keys?**
   Without keys, yes: the samples, typing and browser voice (Chrome) all work. Live Telugu voice needs a Sarvam key and internet.
5. **What if Sarvam gets expensive or stops?**
   The app still runs: browser voice, typing, samples. Speech is in one small file (stt.py/tts.py), so another provider can be swapped in.
6. **Privacy?**
   Phone numbers are masked the moment they are heard and never shared. Audio is not stored. Sender names in group chats are only counted.
7. **Does it send WhatsApp messages by itself?**
   No. It opens WhatsApp with the message ready; the broker presses send. Real sending (WhatsApp Business API) is a Round 3 idea.
8. **How do you know two posts are the same flat?**
   Same deal, BHK and area, rent/price within 5%, and the same floor if both say one. The first post is kept and gaps are filled from the copies.
9. **What are "two readers"?**
   Sarvam gives an English translation and a romanized Telugu version. We read both. If they disagree on rent, price, BHK or area size, the field turns yellow and Cheeti asks.
10. **Why Telugu-English?**
    That's how Hyderabad brokers actually talk ("rent iravai enimidi velu"). Normal forms and apps expect English typing, which they avoid.

---

## 8. Troubleshooting

| Problem | Fix |
|---|---|
| **"port is already allocated" / 8000 in use** | Another copy is running. Run `docker compose down`, or close the other app using port 8000. |
| **Docker error "cannot connect to the Docker daemon"** | Start Docker Desktop and wait until it says "running". |
| **Mic does nothing / "not allowed"** | Click the lock icon in the address bar → Microphone → Allow. Use `http://localhost:8000`, not an IP address (browsers block the mic on non-https IPs). |
| **"Voice needs Chrome or Edge"** | You are in Firefox or Safari. Use Chrome or Edge, or type, or use a sample. |
| **"key not set"** | You are in demo mode. Add `SARVAM_API_KEY` to `.env` and restart with `docker compose up --build`. |
| **Badge still says Demo after adding the key** | The key line is empty or still says `your_...`, or you didn't restart. Check `.env`, then `docker compose down` and `docker compose up --build`. |
| **Live voice is slow or shows an error** | Sarvam may be slow or the network down. Press **Retry** or **Try a sample**. The sample transcripts never need the network. |
| **Page looks unstyled / plain** | The page loads Tailwind and fonts from the internet. Check your connection. The app still works, it just looks plainer. |
| **Old test listings everywhere** | `docker compose down` then `docker compose up`: the database resets to the sample data. |

Bonus: on a phone, use the laptop's IP address (e.g. `http://192.168.1.5:8000`). Typing and samples work, but the mic needs https or localhost.
