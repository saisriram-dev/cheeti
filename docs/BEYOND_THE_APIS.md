# Beyond the APIs: what Cheeti built itself

We call only a few outside services: Sarvam turns voice into text and speaks the reply back, Gemini is optional, and Razorpay handles payments. Everything below is our own code in this repo (branch `finale`, commit `802bb0a`), and a test proves each row. The suite has 796 passing tests (1 skipped: the WhatsApp bot) (13 Dec), runs offline, and needs no keys.

## What we built ourselves, not an API call

| Area | What it does | File | Test that proves it |
|---|---|---|---|
| **Logic: parser** | Turns a spoken listing or client requirement into up to 18 listing fields (BHK, locality, rent/price, deposit, floor, parking, tenant, dates…). Each field gets a colour: green, amber, grey or red | `app/parse.py` | `tests/test_parse.py::test_sample_listings` |
| **Logic: spoken numbers** | Reads Telugu (*iravai enimidi velu* = 28,000, *koti iravai laksha* = 1.2 Cr), Hindi (on for Hindi text only) and English number words, plus 28k, lakh and crore | `app/parse.py`, `app/lang/te.json`, `hi.json`, `en.json` | `tests/test_parse.py::test_rent_number_forms`, `tests/test_accuracy.py::test_every_hindi_number_1_to_100` |
| **Logic: two-reader check** | Parses Sarvam's English *and* romanized transcripts. English wins and the gaps are filled from the romanized one. A disagreement on BHK, rent, price or area becomes a spoken question | `app/pipeline.py` (`merge_readers`, `read_listing`) | `tests/test_readers.py::test_different_rent_keeps_english_and_adds_a_check` |
| **Logic: matcher** | Uses the same score both ways (flat → clients, client → flats): budget, area + nearby areas, parking, tenant, move-in date, furnishing. Top 3, score 50 or more, never a closed flat | `app/match.py` | `tests/test_match.py::test_s1_matches_priya_rahul_anjali_not_meena_or_farhan`, `test_closed_listing_never_matches` |
| **Logic: voice commands** | *"Kondapur 2BHK rented out"*, *"L02 rent reduced to 29 thousand"*, *"L06 kiraye pe de diya"*, *"Priya deal closed"*. If two flats fit, it asks which one | `app/commands.py`, `app/deals.py` (`voice`) | `tests/test_updates.py::test_two_kondapur_2bhk_asks_which`, `tests/scenarios/test_sc_voice.py::test_25e_listing_commands_route_in_every_language` |
| **Logic: Talk mode** | A hands-free conversation. It asks only what's missing, one question at a time, reads it back, then saves on "haan". "kaadu, 30 velu" fixes a field, "aapu" cancels, and the language follows the broker | `app/talk.py` | `tests/test_talk.py::test_telugu_conversation_saves_listing`, `tests/scenarios/test_sc_voice.py::test_26b_kaadu_then_fix_then_haan_saves_the_fix` |
| **Logic: read-back** | Speaks the card back the way a broker would say it (Telugu-English, Hindi-English or English), under 350 characters | `app/share.py` (`listing_readback`) | `tests/test_readback.py::test_s1_readback_reads_every_said_field` |
| **Logic: group inbox** | Reads a WhatsApp group export (Android or iPhone, .txt or .zip), merges reposts of the same flat and finds client requirements | `app/inbox.py` | `tests/test_inbox.py::test_kondapur_reposts_merged` |
| **Data: localities** | 157 Hyderabad localities with aliases (KPHB = Kukatpally) and nearby areas. Fuzzy matching with `difflib`. Each broker can teach it new areas | `app/data/localities.json`, `app/areas.py` | `tests/test_accuracy.py::test_new_localities_and_aliases`, `test_learned_area_is_only_for_that_broker` |
| **Data: seeds** | Fake sample clients and listings labelled "(sample)", 2 demo brokers labelled "(demo)", seed network shares, demo deals | `app/data/seed_*.json`, `app/deals.py` (`seed_demo`) | `tests/test_reliability.py::test_seeds_never_overwrite_existing_rows` |
| **Data: eval sets** | 75 labelled sentences (50 dev, 10 held-out, 15 held-out v2). The scorer reports raw and normalised accuracy, plus "wrong but green" | `eval/test_set.csv`, `eval/run_eval.py` | `tests/test_accuracy.py::test_eval_writes_results_json` |
| **Data: trust ledger** | A SafeSplit event log with one SHA-256 hash chain per co-deal. `verify_chain` recomputes every hash | `app/trust.py` (`append`, `verify_chain`) | `tests/test_trust.py::test_tampering_one_ledger_row_breaks_the_chain`, `test_ledger_is_append_only_in_code` |
| **Fallback: no key** | Without a Sarvam key: browser voice, saved samples, typing. Key routes answer 400 `key not set` | `app/config.py`, `app/main.py` | `tests/test_readers.py::test_voice_routes_still_need_a_key`, `tests/test_health.py::test_health_demo_mode` |
| **Fallback: vendor down** | If Sarvam fails, the broker sees a friendly message and "try a sample". If Gemini fails or is slow (5 s), Cheeti uses the rules only | `app/stt.py` (`friendly`), `app/llm.py` (`ask`) | `tests/test_readers.py::test_sarvam_error_is_friendly_json`, `tests/test_llm.py::test_timeout_means_rules_only` |
| **Fallback: no mic** | A plain message for each browser mic error (denied, none found, busy, unsupported browser) | `app/static/app/voice.js` (`VOICE_ERRORS`) | **No automated test** (browser-only). Manual check: step 2 of the click check in `BUGS_FOUND.md` |
| **Fallback: no network** | Every request has a 20 s timeout and never throws: "Can't reach Cheeti right now… retry". A retry or double tap replays the first answer (Idempotency-Key) | `app/static/app/api.js`, `app/idempotency.py` | `tests/test_duplicates.py::test_same_key_twice_same_answer_one_row` (server side; the browser message has no automated test) |
| **Fallback: bad payment** | A bad checkout or webhook signature marks nothing paid. A webhook replay is a no-op. Without keys it uses the sandbox | `app/payments.py`, `app/routes_payments.py` | `tests/test_payments.py::test_bad_checkout_signature_marks_nothing_paid`, `test_webhook_bad_signature_is_refused`, `tests/scenarios/test_sc_money.py::test_19d_bad_signatures_change_nothing` |

## Real vs sandbox

| Thing | Real today | Sandbox / not yet |
|---|---|---|
| Voice | Sarvam `saaras:v4` speech-to-text + `bulbul:v3` voice, when the key is set | No key: browser voice + saved sample transcripts |
| Payments | Razorpay **test mode** orders, checkout and signed webhooks, when the keys are set | No keys: "SANDBOX · no real money moves". Live mode is not switched on |
| Split payouts | Recorded per broker, exactly as agreed, after plan fees (the fee is computed but not collected on the cash path or in the sandbox) | Automatic bank payout needs Razorpay Route, which is not activated |
| WhatsApp | `wa.me` share links and group-export import | The WhatsApp bot (F11) is not built (next) |
| Languages | Telugu-English, Hindi-English, English and Kannada-English (Bengaluru mode), in parsing, read-back and Talk mode | Kannada voice *commands* |
| Long recording | One 5-minute note → several listings + client requirements (`app/segments.py`, `app/longnote.py`); audio in memory only, dropped once heard | — |
| Trust card | One explainable score before any intro, both directions (`app/trust_score.py`) | — |
| Export my data | A JSON file of all your data (`/api/me/export`, `lib/download.js`) | — |
| Not built | — | Photos, live payments, client follow-up reminders |
| People and data | Accounts, PINs, encryption, the network and SafeSplit all run for real | Sample clients, listings and the 2 demo brokers are fake, and labelled so |
