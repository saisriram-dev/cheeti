# Cheeti: answers for mentors and the jury

Written on 13 Dec 2026 from branch `finale` at commit `f3c4761`, by reading the code. Every file, function and number below is in the code at that commit. Where the code does not do something, this page says **not handled**.

Test count: **796 passed, 1 skipped** (the WhatsApp bot scenario) on 13 Dec, from `docker compose run --rm app pytest -q`.

---

## 1. Feature map (feature → file → test that proves it)

All tests are in `tests/`; `sc/` means `tests/scenarios/`.

| Feature | Files | Test |
|---|---|---|
| Voice note → listing card | `app/pipeline.py`, `app/main.py` | `test_readers.py::test_different_rent_keeps_english_and_adds_a_check` |
| Rules parser (te-en / hi-en / en numbers, 157 localities) | `app/parse.py`, `app/lang/*.json` | `test_parse.py::test_sample_listings`, `test_accuracy.py::test_every_hindi_number_1_to_100` |
| Optional Gemini second reader (fills only empty fields) | `app/llm.py` | `test_llm.py::test_timeout_means_rules_only` |
| Matcher (same score both ways) | `app/match.py` | `test_match.py::test_s1_matches_priya_rahul_anjali_not_meena_or_farhan` |
| Read-back + voice reply | `app/share.py`, `app/tts.py` | `test_readback.py::test_s1_readback_reads_every_said_field` |
| WhatsApp group-export inbox | `app/inbox.py` | `test_inbox.py::test_kondapur_reposts_merged` |
| Voice updates + Today's brief | `app/commands.py`, `app/brief.py` | `test_updates.py::test_two_kondapur_2bhk_asks_which` |
| Phone app at `/app` | `app/templates/app.html`, `app/static/app/main.js` | `test_pages.py::test_app_pages_serve_the_shell` |
| Accounts: phone + PIN, demo brokers | `app/auth.py` | `test_accounts.py::test_five_wrong_pins_lock_for_five_minutes` |
| Privacy: encrypted phones, reveal with PIN, export, delete | `app/crypto.py`, `app/privacy.py` | `test_privacy.py::test_reveal_owner_number_needs_the_right_pin` |
| Talk mode (hands-free) | `app/talk.py` | `sc/test_sc_voice.py::test_26b_kaadu_then_fix_then_haan_saves_the_fix` |
| Deals + money | `app/deals.py` | `test_deals.py::test_estimate_rent_sale_and_split` |
| Blind co-broking network | `app/network.py` | `test_network.py::test_request_is_blind_for_listing_broker` |
| Plans, limits (402), invoices | `app/plans.py`, `app/entitlements.py`, `app/billing.py` | `test_plans.py::test_free_second_network_request_402_pro_never_blocked` |
| Team plan | `app/teams.py` | `test_plans.py::test_team_invite_join_dashboard_and_limits` |
| Payments (sandbox / Razorpay test mode) | `app/payments.py`, `app/routes_payments.py` | `test_payments.py::test_bad_checkout_signature_marks_nothing_paid` |
| SafeSplit agreement + PIN signing | `app/trust.py` (`create_agreement`, `sign`) | `test_trust.py::test_signing_needs_the_right_pin` |
| Deal Lock ("who took it?") | `app/trust.py` (`ask_who`, `on_listing_closed`) | `test_trust.py::test_answer_in_the_same_sentence_closes_to_priya` |
| Settlement, hold, release | `app/trust.py` (`checkout`, `_mark_paid`, `_release`) | `sc/test_sc_codeal.py::test_01_signed_codeal_rented_to_partner_client_settles_and_releases` |
| Cash path | `app/trust.py` (`direct`, `direct_confirm`) | `sc/test_sc_codeal.py::test_14a_direct_payment_confirmed_with_pin` |
| Disputes + evidence pack | `app/trust.py` (`open_dispute`, `propose`, `agree`, `evidence`) | `sc/test_sc_codeal.py::test_14c_held_money_disputed_then_new_split_agreed_releases` |
| Trust score + network pause | `app/trust.py` (`_score_from`, `paused_ids`) | `test_trust.py::test_overdue_pauses_the_network_until_paid` |
| Hash-chained ledger | `app/trust.py` (`append`, `_verify`) | `test_trust.py::test_tampering_one_ledger_row_breaks_the_chain` |
| Judge mode, stage the SafeSplit scene, Stats | `app/demo.py`, `app/metrics.py` | `test_demo_tools.py::test_stage_then_rented_settlement_pay_release` |
| Duplicate listings / merge | `app/dupes.py` | `test_duplicates.py::test_possible_duplicate_listing_and_merge_moves_deals` |
| Double-tap safety | `app/idempotency.py` | `test_duplicates.py::test_same_key_twice_same_answer_one_row` |
| Data isolation between brokers | every `routes_*.py` | `sc/test_sc_security.py::test_21_another_broker_with_b01s_ids_gets_nothing_on_every_route` |
| Kannada-English (Bengaluru mode) | `app/lang/kn.json`, `app/areas.py` (city-aware localities) | `tests/test_bengaluru.py`, `sc/test_sc_voice.py::test_25g…` |
| Long recording (5-min note → several listings + clients) | `app/segments.py`, `app/longnote.py`, `app/routes_long.py` | `tests/test_long_recording.py` |
| Trust card before an intro | `app/trust_score.py`, `components/trustcard.js` | `tests/test_trust_card.py`, `tests/test_final_round.py` |
| Dispute counter-proposal | `app/trust.py` (`propose`, `agree`) | `tests/test_trust.py` |
| Export my data | `app/privacy.py` (`export`), `lib/download.js` | `tests/test_privacy.py`, `tests/test_final_round.py` |
| **Not built:** WhatsApp bot (F11, next), photos, live payments, client follow-up reminders | — | `sc/test_sc_reliability.py::test_27…` is **skipped** |

---

## 2. Co-broking end to end: Ravi, Priya, Sri

**Setup.** Ravi Realty (B01, demo plan **Pro**, so a 7% fee) has client Priya: 2BHK, Kondapur or Gachibowli, up to ₹30,000. Sri Homes (B02, demo plan **Free**, so a 10% fee) has a 2BHK in Gachibowli at ₹28,000 and has switched on network sharing for it (`network.set_shared`, which writes a `network_shares` row). Ravi is the **client broker** and Sri is the **listing broker**.

**1. The match.** Ravi opens Network, which calls `GET /api/network/opportunities` and then `network.opportunities` → `_candidates`. The code takes every *active, shared* listing of *other* brokers, skipping any broker whose network is paused. It scores each one against each of Ravi's clients with `match.score`:
- budget fits (28,000 ≤ 30,000): **+30**
- Gachibowli is one of her areas: **+35**
- tenant type compatible: **+5**

That makes **70**. Car parking (+10), ready by the move-in date (+10) and furnishing (+5) would add more if they were given. A card appears only at **60 or more** (`MIN_SCORE`), and at most 10 cards are shown.

**2. What each broker sees while it is blind.**
- **Ravi's card** (`blind_listing`) shows 2BHK, rent, Gachibowli, **₹28k–30k** (a ₹2,000 band from `rent_band`), furnishing, parking, tenant, available-from, the score and reasons, and Sri's **trust band + settled count** (`trust.chips_in`). It does **not** show Sri's name, the listing id, the owner, the floor, the notes or the exact rent. The card id is `op_` + an HMAC (`_token`), so the listing id can't be read back from it.
- **Sri's request** (`network.incoming` → `blind_client`) shows rent, 2BHK, the areas Kondapur and Gachibowli, a **budget band ₹30k–32k**, parking, tenant, move-in, furnishing, the score, and Ravi's trust band. It does **not** show Priya's name or phone, or Ravi's name.

**3. Request.** Ravi taps Request with his share, 50% by default. That calls `POST /api/network/request` → `request_intro`, which makes an intro with status `requested`. The route first checks `trust.pause_state` (423 if Ravi is overdue) and `entitlements.guard` (the Free plan allows 1 request a month, then 402; Ravi is Pro).

**4. Accept with a split.** Sri can accept, counter or decline (`/api/network/requests/{id}/accept|counter|decline`). Counters go back and forth, with at most 6 offers (`MAX_OFFERS`). When one side agrees to the split on the table, `_finalize` runs in **one transaction**:
- It checks that the listing is still active.
- It makes **two deals** at stage `sent`, one for each broker. Each gets `commission_expected = estimate × own %`, which is ₹14,000 each.
- It sets the intro to `accepted`. This is **the reveal**: Ravi sees the full listing except the owner's name and number (notes are masked), plus Sri's name, city, masked phone and a WhatsApp redirect. Sri sees Priya's first name and her requirement.
- It calls `trust.create_agreement`, which makes a **draft** agreement.

**5. The agreement, PIN signing and the hash.**
- `build_terms` freezes a snapshot. It contains the parties, the flat summary, `client_first_name`, the split 50/50, the **fees from each broker's plan at that moment** (7% for Ravi, 10% for Sri), `commission_estimate_rupees = 28,000` (one month's rent, `deals.estimate`), 90 protection days, and 5 plain lines in en / te-en / hi-en.
- `terms_hash` = SHA-256 of the canonical JSON (sorted keys, no spaces).
- Each broker signs with `POST /api/trust/agreements/{id}/sign {pin}`. `_check_pin` uses the same PBKDF2 check and 5-try lockout as login. Each signature adds a `signed` row to the ledger with the terms hash.
- When the second broker signs, the status becomes `signed` and `lock_until` = now + 90 days (signed today, that is 13 Mar 2027). An `agreement_signed` row goes into the ledger.
- Changing the rent or plan later never changes the terms (`test_08`, `test_09`).

**6. Deal Lock.** Until `lock_until`, **every** listing Sri closes in Cheeti first runs `trust.ask_who`. It looks at all of Sri's signed, still-open co-deals (`_locked`), not only this flat. If there is one, the close returns 409 with the question *"Who rented it — Priya (Ravi Realty's client), your own client, or someone else?"*. Ravi's own network deal also can't be marked closed until both have signed (`require_signed`, 409 `need: sign`).

**7. Sri says "Gachibowli 2BHK rented priya ki".** `POST /api/command` tries `deals.voice` first (Sri has no Priya of his own, so that returns None), then `trust.voice`, then `commands.run_command`. That finds the flat, sees the intent "closed" and calls `close_listing`. There, `trust.answer_in` finds "priya" in the same sentence, which means `partner_client` on this intro. The listing is closed and `on_listing_closed` → `_settle_with` does the rest:
- makes **settlement S… with status `due`**, collector = **Sri** (the closer), amount = the frozen estimate of **₹28,000**, due in 7 days
- sets the agreement's closure to `settled`
- adds a `closed` row to the ledger
- moves both deals to `closed`, with earned = each share
- sends Ravi: *"Your share ₹14,000 is due by …"*

If Sri says only "Gachibowli 2BHK rented", he gets the question. A short answer such as "Priya ki" within 15 minutes (`trust_pending`) closes it the same way.

**8. The money breakdown** (`trust.breakdown`, integer paise, half rounded up):

| | Paise | Rupees |
|---|---|---|
| Total commission | 2,800,000 | ₹28,000 |
| Ravi's share (50%) | 1,400,000 | ₹14,000 |
| Ravi's Cheeti fee: 7% **of his share** | 98,000 | ₹980 |
| **Ravi's net** | 1,302,000 | **₹13,020** |
| Sri's share (50%) | 1,400,000 | ₹14,000 |
| Sri's Cheeti fee: 10% **of his share** | 140,000 | ₹1,400 |
| **Sri's net** | 1,260,000 | **₹12,600** |
| **Cheeti fee total** | 238,000 | **₹2,380** (8.5% of the commission) |

Who pays whom: Sri collects the commission in real life and pays the **whole ₹28,000** into SafeSplit (`checkout` → `payments.create_order`). Alternatively the tenant or owner pays through the public link `/pay/pt_…`, which shows only *"Commission for a 2BHK in Gachibowli · ₹28,000"*. Sri can correct the total while it is due (`set_amount`); Ravi is told and can dispute it.

**9. Payment and release.**
- **Sandbox** (no keys): `paid` → `_mark_paid` sets the status to **held**, with `release_after` = +72 h.
- **Razorpay test mode:** the payment is marked paid only after the checkout signature or webhook HMAC checks out (`paid_by_order`).
- **Release** happens when both brokers confirm with their PIN (`release`). Otherwise it happens 72 h after payment if no dispute is open; this is done by `_tick`, which runs on the next trust read.
- `_release` records the payouts: Ravi ₹13,020 and Sri ₹12,600, each marked "paid out (sandbox)". The ₹2,380 is the difference. With Razorpay Route active and both payout accounts saved, `sync_route` makes on-hold transfers of each net amount and lifts them at release. **Route is not activated**, so the payout is "recorded by Cheeti".

**10. The cash path.** Sri says *"I paid my partner 14000"* (or *"Ravi ki 14000 icchanu"*). `trust.voice` → `_voice_direct` → `direct()` sets the status to `awaiting_payment`, method `direct`. Ravi then confirms with his PIN (`direct_confirm`, giving `settled_direct`) or denies (`direct_deny`, which opens a dispute with reason `not_paid`). **On the cash path the code collects no Cheeti fee.**

### Edge cases: what the code does today

**(a) The flat is rented to someone else.**
1. Sri says "…rented to someone else" (or "naa client ki"). The listing closes and `_closed_elsewhere` runs: no settlement, closure `elsewhere`, and Ravi is told he can **challenge within 7 days**.
2. If he does (`/api/trust/intros/{id}/challenge`), a settlement is created as `disputed` with the estimate amount, collector Sri, plus a dispute.
3. If nobody challenges, the next `_tick` after 7 days ends the co-deal (`codeal_ended`, deals `lost`, ₹0 owed).

**(b) Priya books a DIFFERENT flat of Sri's during the lock.**
- Closing *any* of Sri's listings asks "who took it?", with Priya listed first.
- "Priya ki" creates the settlement (trigger `client_closed`) at **that** flat's one-month-rent estimate and the same signed split. Agreement line 3 promises exactly this.
- **Gap:** if Sri answers "own client" for the other flat, nothing is recorded and Ravi is **not told**: `_closed_elsewhere` only runs for co-deals on the *same* listing.
- **Backstop:** Ravi can mark his own network deal closed with "partner collected" (`PATCH /api/deals/{id}` → `on_deal_closed`). That makes the settlement due from Sri.

**(c) Sri closes quietly and never tells Cheeti.**
- **Not detected.** The listing stays "active", and the lock just expires after 90 days.
- The only lever is Ravi's backstop in (b), when Ravi hears about it from Priya. Then 7 days later it is `overdue`, which pauses Sri's network (his shares drop out of everyone's cards, his requests get 423) and costs him −15 trust.
- Sri can stall by claiming "paid directly" or opening a dispute: neither state ever turns overdue.

**(d) A dispute.**
- Either broker can open one before release (`open_dispute`). The reasons are wrong_amount, not_paid, deal_not_closed or other.
- The status becomes `disputed` and the money is frozen: release is refused, and the 72 h auto-release skips it.
- Either side proposes a new split and/or amount; the **other** side agrees with a PIN (`agree`). If the money was paid, it releases at once on the new numbers. If not, the settlement goes back to `due` with a fresh 7 days.
- The evidence pack is at `GET …/evidence`.
- **No deadline and no arbiter in code.** The UI says "Cheeti team review within 48 h (pilot: done by hand)".

**(e) Priya backs out after the token.**
- A "token" is **not modelled**: there is no token stage, and the tenant's advance is not tracked.
- If Sri says "Gachibowli 2BHK available again", `on_reopened` decides by the settlement's state:
  - due / overdue / awaiting payment: it is **cancelled** and the co-deal reopens; the lock keeps running.
  - held: refunding needs **both PINs** (`cancel_held` → `payments.refund`).
  - already released or settled: the code only tells both brokers to "sort it out". A released settlement **can't be disputed**, so that case is **not handled**.
- If Ravi only says "Priya backed out", his deal moves to `lost` and SafeSplit is untouched.

**(f) One broker deletes his account mid-deal** (`privacy.delete_everything`, which needs DELETE + PIN; demo brokers are only reset).
- `keep_records` keeps the agreements, settlements and ledger for the partner and renames him "Deleted broker". His listings, clients, deals, sessions and notifications go.
- A held settlement auto-releases after 72 h (`test_12`).
- **Not handled:**
  - A settlement due *from* the deleted broker can never be paid.
  - A *draft* (unsigned) agreement can never be signed, so the partner's deal can never close (`require_signed`).
  - Route payouts fail without his payout account.
  - Reading the code, `hash_ok` will show **false** after the rename, because the hash covered the original names. No test checks this.

---

## 3. Trust score (`trust._score_from`)

```
score = 70 + min(25, 5 × S) + (5 if S ≥ 2 and D = 0) − 15 × O − 20 × L     (kept between 0 and 100)
```

- **S**: settlements `released` or `settled_direct` where **you were the collector**.
- **O**: `overdue` events where you were the collector. These count **forever**, even after you pay.
- **L**: disputes lost, meaning `dispute_resolved` rows where you made a proposal that was not the final one.
- **D**: disputes opened against you. These only remove the +5 bonus.
- **Bands:** 80 and up = Trusted, 50 and up = New, below 50 = Low.

The score comes only from ledger rows of agreements that still exist. Other brokers see only the band and the settled count, on blind cards.

**Worked example (Sri):**

| What happens | Score | Band |
|---|---|---|
| Starts | 70 | New |
| Priya settlement released (S=1) | 75 | New |
| A 2nd co-deal settled in cash and confirmed (S=2, D=0: +5 bonus) | 85 | Trusted |
| A 3rd goes overdue (O=1) | 70 | New |
| Then it is paid and released (S=3): 70+15+5−15 | 75 | New |
| A dispute against him that he loses (D=1, L=1): 70+15+0−15−20 | 50 | New, at the edge |

**Weaknesses:**
- The receiver of a share earns nothing for good behaviour.
- If one side proposes and the other just agrees, nobody counts as having "lost".
- Two accounts can settle tiny deals with each other to raise a score, because signup does not verify the phone number (see Q8).

---

## 4. Fallbacks: what fails and what the app does

| What fails | What the app does |
|---|---|
| No Sarvam key | Demo mode: browser speech (Chrome/Edge), samples s1–s5, typing. `/api/stt`, `/api/notes`, `/api/tts` → 400 `key not set` |
| Sarvam down, out of quota or slow | Friendly 502/503/504 with "try a sample"; details go to the log only (`stt.friendly`) |
| Gemini off, down, over 5 s or talking nonsense | The rules' answer only (`llm.ask` returns `{}`); good answers are cached (Fix 6) |
| The two readers disagree on bhk / rent / price / area | The field turns amber and Cheeti asks "Rent 28,000 or 26,000?" |
| Unknown locality | Red field + "add this area" (learned per broker) |
| Bad, short or long audio; ffmpeg error | 400 with a plain reason; one bad file doesn't sink the others |
| Mic denied, or no SpeechRecognition | A plain message per error, "Type it, or try a sample" (`voice.js`) |
| No network | `api.js` 20 s timeout, never throws: "Can't reach Cheeti… retry" |
| Double tap or retry | Same `Idempotency-Key` → the first answer is replayed |
| Render free server asleep (12.5 s wake, measured) | Step words show at once; `keepawake.js` pings `/api/health` every 10 min while a page is open |
| No Razorpay keys | Sandbox, labelled "SANDBOX · no real money moves" |
| Bad payment or webhook signature, wrong amount, replay | 400 or ignored; nothing is marked paid; event ids are de-duplicated |
| Razorpay Route not active | Payout is "recorded by Cheeti"; it never claims a bank payout |
| Free plan limit | 402 + upgrade sheet |
| Overdue settlement | The collector's network is paused (423) until he pays |
| Hostile input (1 MB, NaN, 1e309) | 413 or friendly 400, never a 500 |
| Any unexpected error | 500 "Something went wrong. Try a sample."; stack trace in the log only |
| DB file missing, or 4 processes starting together | Migrations and seeds run once; the WAL switch is retried |
| WhatsApp keys set | Nothing listens (F11 not built) |
| No background job | Overdue, 72 h release and the 7-day end happen on the next trust read (`tick`) |

---

## 5. The 15 hardest questions (about 20 seconds each)

1. **"Isn't this a wrapper around Sarvam?"** No. Sarvam turns voice into text, that's all. Reading the fields (`parse.py`, about 1,000 lines), the two-reader check, matching, Talk mode, the blind network and SafeSplit are our own code. Gemini is optional and may only fill empty fields.

2. **"How accurate is it really?"** Overall it is 98% of fields on 75 test sentences, but the dev rows were used for tuning. The honest number is held-out: **92% (60 of 65 fields)**, and rent on held-out is only 6 of 9. Anything unsure is shown amber. Only 2 of 437 fields were wrong while showing green. These are text transcripts, not audio.

3. **"Is a PIN signature legally binding?"** It is consent behind a PIN, plus a SHA-256 hash of the frozen terms and a hash-chained log. That makes it good evidence, but it is **not** a legal e-signature (no Aadhaar eSign or digital certificate). That is the next step.

4. **"What stops brokers cutting Cheeti out?"** Inside Cheeti, the Deal Lock asks "who took it?" for 90 days, the partner can challenge, the client broker can declare the close himself, and an overdue settlement pauses your network and costs trust. A deal closed fully offline can't be detected.

5. **"After the reveal, can Ravi just walk away?"** Yes. Names and details are revealed at **accept**, before signing, and the lock starts only when **both** have signed. Moving the reveal to after signing is a small change we would make next.

6. **"Do you hold money? Are you licensed?"** Cheeti has no bank account in the flow. All payments go through `payments.py` to Razorpay, a licensed payment aggregator, or the sandbox. Honestly: payments land in Cheeti's Razorpay merchant account, and the brokers' shares go out via Route. Route is not activated and we have only used test mode.

7. **"How do you make money?"** Two ways: Pro at ₹499 a month (₹299 with FOUNDING299) and Team at ₹1,999; and a fee of 10% / 7% / 5% of each broker's share. On a ₹28,000 deal that fee is ₹2,380. Today there is no real revenue, and the cash path charges no fee.

8. **"Can someone make fake accounts?"** Yes. Signup takes any phone number with no OTP (`auth.signup`). That means fake partners and an inflated trust score are possible. Phone OTP is first on the list.

9. **"Why would Sri accept a 10% fee?"** He keeps 90% of a deal he would not have had without Ravi's client, plus a contract, a payment record and a trust badge. On the Pro plan the fee is 7%.

10. **"Can a 4-digit PIN be guessed?"** 5 wrong tries lock the account for 5 minutes, everywhere a PIN is used, and more than 10 tries a minute gets 429. PINs are stored as PBKDF2 (200,000 rounds). That still means about a week per account for someone patient, so OTP or a longer PIN is needed before real money.

11. **"How safe are phone numbers?"** They are Fernet-encrypted at rest, masked as 98XXXXXX10, and a full number needs the PIN again and is logged. The key comes from `CHEETI_SECRET`, or from a file next to the database when that is unset. Someone who has the whole server has both.

12. **"What if someone edits the database?"** The hash chain *detects* it (Stats shows "chain verified"), but it doesn't *prevent* it: there is no DB trigger and no outside anchor.

13. **"Does the blind card leak anything?"** It shows a ₹2,000 band, the areas, and a trust band, never a name, phone or id (`test_22`). With few brokers in one area, someone could still guess.

14. **"Will it scale?"** It runs on one SQLite file in WAL mode with JSON rows. Timers run on reads, and the pay link checks every settlement in turn. That is fine for a pilot. We have no measured capacity, and Postgres plus a job runner come next.

15. **"Bengaluru and the WhatsApp bot?"** Bengaluru mode is built (13 Dec): Kannada-English numbers and words in `app/lang/kn.json`, Bengaluru localities picked by the broker's city, and the demo broker Namma Homes (demo). Kannada voice *commands* ("LK01 hoytu") are not built yet. The WhatsApp bot is not built (it is next): the keys are read, but no route listens. Today WhatsApp means `wa.me` links and importing group exports.

---

## 6. Honesty check

`cheeti_prompts_finale/PITCH.txt` is **not in the repo**, so I skipped it. The claims audit of 13 Dec, re-checked after the fix + reword commits:

**Fixed in code**
- **Dispute counter-offer.** A broker who received a proposal now sees it in full (total ₹, each side's share) with two buttons: **Agree (PIN)** and **Propose another** (pre-filled with their numbers). Agreeing uses the latest proposal's numbers. `trust._next_for`, `trust._proposal_view`, `test_trust.py::test_a_dispute_counter_proposal_is_agreed_with_its_numbers`.

**Reworded (README, docs and in-app text now match the code)**
- #1 Deals: no token stage; deals in whole rupees (paise only in SafeSplit + billing).
- #3 With Razorpay, the payment lands in Cheeti's Razorpay merchant account and the fee stays there; Cheeti's own bank never holds it.
- #4 The Deal Lock covers closes done in Cheeti only.
- #5 "PIN-confirmed", not "signed" (not a legal e-signature). Button verbs like "Sign with PIN" still say "sign".
- #6 Release happens 72 hours after payment, at the next check (no background job).
- #7 A "paid directly" claim or a dispute stops the overdue clock.
- #8 The Cheeti fee is computed, not collected on the cash path or in the sandbox.
- #10 RESULTS.md is 75 typed sentences, not audio.
- #11 Audio is "deleted within the request" (temp folder for ffmpeg, removed in `finally`).
- #12 After delete, ledger rows keep the broker id (like `B07`).
- #14 Names are revealed when both agree on the split; the 90-day lock starts when both PIN-confirm.
- #15 Test count is now 796 passed, 1 skipped (13 Dec).

**Still open (say it honestly if asked)**
1. **Escrow (#2):** sandbox by default, only Razorpay **test mode** used, Route on-hold transfers **not activated**; it is not a legal escrow account. The README now says so; a few code comments in `app/trust.py` still say "escrow".
2. **No background job (#6):** overdue, the 72-hour release and the 7-day end still wait for the next trust read.
3. **Offline closes (#4):** a close done outside Cheeti is still invisible; for a *different* flat, an "own client" answer isn't told to the partner.
4. **Reveal before lock (#14):** the reveal still happens before both PIN-confirm, so for that window there is no Deal Lock yet.
5. **Fee not collected (#8):** still not collected on cash or in the sandbox.
6. **GST invoices (#9):** `billing.GSTIN = "applied for"`, so invoices carry no real GST number.
7. **Voice-to-card time (#10):** still no saved number; read it off Stats on the day.
8. **Delete (#12):** the agreement hash stops verifying after the "Deleted broker" rename.
9. **Phone not verified (#13):** no OTP, so anyone can sign up with someone else's number.
10. **PITCH.txt** has not been checked (not in the repo).

The README *is* already honest about: the WhatsApp bot, photos, client follow-up reminders, sandbox labels, sample and demo labels, and live Razorpay being off. Kannada-English (Bengaluru mode) is now built and listed as built.
