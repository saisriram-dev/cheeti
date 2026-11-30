# Cheeti self-test report

**Date:** 2026-11-30 · **Commit tested:** `a67c195` (+ `scripts/smoke_test.py`) · **Machine:** Windows 11, Docker 29.9.3, Compose v5.7.1

How to re-run: start the app (`docker compose up --build -d`), then
`python scripts/smoke_test.py` (keyless) or `python scripts/smoke_test.py --live` (with Sarvam key).

## 1. Build + unit tests

| Check | Result |
| --- | --- |
| `docker compose build` | PASS |
| `docker compose run --rm app pytest -q` (offline, no keys) | PASS — 133 passed, 0 failed |

## 2. Smoke test against the running app

| Check | Keyless (no .env) | Live (.env) | Fresh clone from GitHub |
| --- | --- | --- | --- |
| GET / contains "Cheeti" | PASS | PASS | PASS |
| GET /api/health ok | PASS (demo_mode true, browser, llm off) | PASS (sarvam / sarvam / gemini) | PASS |
| GET /api/samples lists s1-s5 | PASS | PASS | PASS |
| s1 → Kondapur 2BHK, rent 28,000; matches Priya, Rahul, Anjali | PASS | PASS | PASS |
| s2 → 3BHK Gachibowli, rent 45,000, fully furnished | PASS | PASS | PASS |
| s3 → 1BHK Madhapur, rent 15,000 | PASS | PASS | PASS |
| s3 → missing fields (deposit, area) shown grey "not said" | PASS | PASS | PASS |
| s4 → 3BHK for sale, Kukatpally, price 1.2 Cr | PASS | PASS | PASS |
| s5 → requirement; L01 and L02 in the top matches | PASS | PASS | PASS |
| POST /api/text typed listing | PASS | PASS | PASS |
| Phone number masked (98XXXXXX10) and not in share text | PASS | PASS | PASS |
| Amend "deposit thirty thousand, first floor" changes only deposit + floor | PASS | PASS | PASS |
| Group sample: 13 messages / 7 listings / 5 unique / 2 merged / 1 requirement / 1 voice note skipped | PASS | PASS | PASS |
| Command "L06 rented out" → closed | PASS | PASS | PASS |
| Command "L06 available again" → active | PASS | PASS | PASS |
| GET /api/brief returns English + Telugu text | PASS | PASS | PASS |
| Share texts contain no 10-digit number (checked on every sample + typed) | PASS | PASS | PASS |
| /api/stt, /api/notes, /api/tts → 400 "key not set" | PASS (all 3) | n/a | PASS (all 3) |
| /api/stt real Sarvam call on s3.m4a | n/a | PASS — heard "In Madhapur, a 1 BHK rent is 15,000, okay for bachelors." (~2.0 s STT) | n/a |
| /api/tts real Sarvam call returns WAV | n/a | PASS | n/a |
| Every file in index.html returns 200: 5 local (`app.js`, `fx.js`, `styles.css`, `icon.svg`, `manifest.json`) + 7 CDN (Tailwind 3.4.17, GSAP 3.13.0 ×4, Lenis 1.3.4, Google Fonts) | PASS (12/12) | PASS (12/12) | PASS (12/12) |
| **Total** | **31/31** | **30/30** | **31/31** |

The fresh-clone test ran `git clone https://github.com/saisriram-dev/cheeti.git` into a temp folder, with no `.env`, then `docker compose up --build -d`, the smoke test, `docker compose down`, and deleted the folder.

## 3. Browser JS

| Check | Result |
| --- | --- |
| `node --check app/static/app.js` | PASS |
| `node --check app/static/fx.js` | PASS |
| `node --check` on the 2 inline `<script>` blocks of the rendered page | PASS |
| Headless Chrome load of `/`: console errors | PASS — none (only Tailwind's "CDN not for production" notice) |
| Layout at a true 375 px width (page inside a 375 px iframe) | PASS — no sideways scroll; header, mic card, samples and bottom tabs all fit |

## 4. What I fixed

Nothing. No bugs were found, and no app, test, Docker or CI files were changed. The only new files are `scripts/smoke_test.py` and this report.

## 5. Line count (code you wrote)

Counted: `app/**/*.py`, `app/static/*.js`, `app/static/*.css`, `app/templates/*.html`, `tests/`, `eval/`, `scripts/`. Not counted: `app/data`, `app/fixtures`, JSON.

**10,273 lines total (8,807 non-blank)** across 35 files. The biggest are `app.js` 2,980, `parse.py` 826, `fx.js` 677, `styles.css` 646, `index.html` 576, `inbox.py` 464 and `share.py` 434.

## 6. Things only a human can check

- **Mic permission:** in Chrome or Edge, click the mic, allow the microphone, speak, then check that the listing appears. Do it once keyless (browser voice) and once live (Sarvam).
- **Real Telugu voice:** speak a Telugu-English listing live, e.g. "Kondapur lo rendu BHK, adde iravai enimidi velu", and check the numbers.
- **"Hear it" audio:** check that the Telugu readback sounds natural and plays on a phone speaker.
- **WhatsApp opens:** tap "Send on WhatsApp" on a phone and check that the message is pre-filled with no phone number.
- **Share card image:** check that it downloads or shares and looks right.
- **Look at 375 px on a real phone:** check animations, the bottom tab bar, and the keyboard covering the text box.
- **Firefox:** the mic should show "Voice needs Chrome or Edge…".
- **Upload a real WhatsApp export (.zip)** from your own phone in Group inbox.
