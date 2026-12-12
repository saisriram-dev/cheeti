# Cheeti test matrix (F15 bug hunt)

Every state machine in the code, its allowed and forbidden moves, and where two features
touch. Each row names the test that guards it: `sc_*` = `tests/scenarios/test_sc_*.py`,
other names are the older test files in `tests/`. "Forbidden" = the server refuses it
(the HTTP status in brackets).

## 1. Listing (`listings.status`)

| From | To | How | Allowed? | Guard |
|---|---|---|---|---|
| (none) | active | voice / text / sample / Talk save | yes (free plan: 25 active max, else 402) | test_plans, sc_money |
| active | closed | "L01 rented out", `/fix status closed`, Talk | yes; with a signed+locked co-deal as listing broker it first asks "who took it?" (409 `ask_closed_to`) | test_trust, sc_codeal |
| closed | active | "L01 available again", `/fix status active` | yes; SafeSplit: due → cancelled, held → needs both PINs, released/settled → unchanged | sc_codeal (7) |
| active | active (amend) | "L01 rent 35 thousand" | yes; a signed agreement keeps its frozen terms | sc_codeal (8) |
| any | (deleted) | merge into another listing | yes, unless it has a network intro (409) | test_duplicates |
| any | (deleted) | account delete | yes (non-demo); demo = reset to seeds | sc_privacy (12) |
| closed | shared | `PUT /api/network/share` | **no** (400 "Only active listings can be shared") | test_network |

## 2. Deal (`deals.stage`)

new → sent → visit → negotiating → closed / lost; any stage may jump to any other by PATCH.

| Move | Allowed? | Guard |
|---|---|---|
| any → closed on a network deal, agreement **draft** | **no** (409 `need: sign`) | sc_codeal (6) |
| any → closed on a network deal, agreement **signed** | yes → one settlement (collector = me, or partner with `collected_by: partner`) | sc_codeal (4, 5) |
| closed → closed again | yes, no second settlement | sc_codeal (4) |
| SafeSplit reopen | closed/lost → negotiating | sc_codeal (7) |
| closed elsewhere (other partner's client took it) | open → lost "listing closed elsewhere" | sc_codeal (3) |
| unknown stage | **no** (400) | sc_hostile |
| second deal for the same (broker, listing, client) | returns the first one (200) | test_duplicates |

## 3. Network intro (`intros.status`)

| From | Action (who) | To | Forbidden variants |
|---|---|---|---|
| — | request (client broker, card 60+) | requested | same pair again (409); stale/unshared/closed listing (404); free plan 2nd request this month (402); paused network (423) |
| requested | accept (listing broker) | accepted (reveal, 2 deals, draft agreement) | accept with a different split (409); client broker accepting (404); listing no longer active (409) |
| requested | counter (listing broker) | countered | same split as on the table (409); 7th offer (409) |
| requested | decline (listing broker) | declined (nothing revealed) | — |
| countered | agree (client broker) | accepted | listing broker agreeing (404) |
| countered | counter back (client broker) | requested | — |
| requested / countered | withdraw (client broker) | withdrawn | withdraw after accept/decline (409) |
| requested / countered | listing **unshared** (listing broker) | **cancelled** (client broker told) | — |
| accepted / declined / withdrawn / cancelled | any action | — | all refused (409) |

Guards: test_network, sc_network (16), sc_codeal (10).

## 4. Agreement (`agreements.status`)

| From | To | How | Forbidden |
|---|---|---|---|
| — | draft | intro accepted (one per intro) | a second agreement (UNIQUE intro_id) |
| draft | draft (one side signed) | sign with PIN | wrong PIN (403), locked (423), same side twice (409), outsider (404) |
| draft | signed (+90-day Deal Lock) | second side signs | — |
| signed | (closure) settled / elsewhere / challenged / ended | listing close, deal close, challenge, 7 days pass | close question can't be skipped (409) |
| any | void | (no code path sets void today) | signing a void agreement (409) |

Terms (split, fees, estimate) never change after creation; a rename after account delete
marks `redacted` and `hash_ok` false while the stored hash stays the original. (sc_privacy)

## 5. Settlement (`settlements.status`)

| From | To | Trigger | Forbidden |
|---|---|---|---|
| — | due | listing closed to partner's client / network deal closed | a 2nd open settlement per co-deal (partial UNIQUE index) |
| — | disputed | challenge of a "closed elsewhere" within 7 days | challenge after 7 days, by the closer, or twice (409) |
| due | due (new amount) | collector sets amount | non-collector (403); after due (409) |
| due / overdue | awaiting_payment (safesplit) | checkout | paying a direct-claimed one (409) |
| due / overdue / awaiting(safesplit) | awaiting_payment (direct) | "I paid my partner ₹X" | non-collector (403) |
| awaiting_payment (safesplit) / overdue | held | sandbox paid / Razorpay verified | unverified (409), amount mismatch (ignored) |
| due / awaiting(safesplit) | overdue | 7 days pass (tick) | — |
| held | released | both PINs, or 72 h with no open dispute | open dispute (409), not held (409) |
| awaiting(direct) | settled_direct | partner confirms with PIN | collector confirming (403) |
| awaiting(direct) | disputed | partner denies | — |
| due/overdue/awaiting/held | disputed | either party | after release (409) |
| disputed | due / released | partner agrees to the last proposal with PIN | agreeing to my own proposal (409) |
| due / overdue / awaiting | cancelled | listing reopened | — |
| held | cancelled (refund) | listing reopened + BOTH PINs | one PIN only (stays held) |
| released / settled_direct | — | reopen | unchanged ("already settled") |

Guards: test_trust, test_payments, sc_codeal (1-9, 13, 14).

## 6. Dispute (`disputes.status`)

open → (proposals by either side) → resolved when the OTHER side agrees with a PIN.
Forbidden: agreeing to your own proposal (409), acting on a resolved dispute (409),
outsiders (404). (test_trust, sc_codeal 8/14)

## 7. Plan (`brokers.plan` + `plan_until` / `trial_ends_at`)

| From | To | How | Notes |
|---|---|---|---|
| — | pro trial (14 d) | signup | |
| trial | free | trial end passes (on read) | sc_money (18) |
| free | pro / team | checkout + confirm (one invoice) | double confirm 409; webhook replay no-op; bad signature nothing changes (sc_money 19) |
| pro (same) | pro (+period) | pay again | adds on to plan_until |
| pro / team | cancelled flag | `POST /api/billing/cancel` | stays until plan_until, then free (sc_money 18) |
| paid | free | plan_until passes (on read) | sc_money (18) |
| no session | pro (demo) | always | "/" and CI never hit a limit |

## 8. Session / lockout

| State | Event | Next |
|---|---|---|
| no session | any request | acts as demo B01 (via_default) |
| logged in | 30 days | expired (deleted on next read) |
| tries 0-3 | wrong PIN on login / reveal / verify / sign / release / cancel / agree / delete | tries+1 |
| tries 4 | wrong PIN anywhere | locked 5 min (423 everywhere, even with the right PIN) |
| any | right PIN | tries 0 |
| any | > 10 tries a minute per IP/phone (login, reveal, verify, delete) | 429 |

Guards: test_accounts, test_privacy, sc_security (23).

## 9. Talk mode (in memory, `talk._sessions`)

listening(start) → listening(bhk/locality/rent/price/extras) → confirm → saved;
confirm → change → confirm; any → cancelled ("cancel", "aapu", "vaddu", "ruko").
Forbidden: a turn after saved/cancelled (409); another broker's session (404); expired (404).
Cancel saves nothing; "kaadu, 30 velu" at confirm fixes then "haan" saves the fix;
language follows each turn. (test_talk, sc_voice 26)

## 10. WhatsApp link

| Thing | Rule | Guard |
|---|---|---|
| Partner broker link | only for an ACCEPTED intro of mine, a 302 to wa.me (number never in JSON) | test_network |
| Share / group texts | never a phone number or owner name | sc_privacy (22) |
| WhatsApp bot (F11) | **not built yet**: scenario 27 is skipped until F11 lands | sc_reliability |

## Cross-feature table

| A × B | Where they touch | What must hold | Guard |
|---|---|---|---|
| deals × network | accept makes one deal per side; deal close runs SafeSplit | one settlement per co-deal, both deals closed with each share | sc_codeal 1, 4, 5 |
| network × SafeSplit | two accepted co-deals on one listing | rented to one: settlement only with that one; the other "closed elsewhere" → ends after 7 days | sc_codeal 3 |
| network × listing share | unshare with open requests | open requests cancelled; accepted co-deals continue | sc_codeal 10 |
| SafeSplit × plans | fee % frozen in the signed terms | plan changes later never change the split or fees | sc_codeal 9 |
| SafeSplit × overdue × network | overdue collector | 423 on requests, his shares hidden, unpaused when paid | sc_codeal 13 |
| privacy delete × network/SafeSplit | partner keeps agreement + ledger | "Deleted broker", nothing else of his left, his ids never reused | sc_privacy 12 |
| privacy delete (client) × co-deal | the client row is gone | co-deal + settlement still work from the signed snapshot; the client id is never reused | sc_codeal 11 |
| voice commands × deals × SafeSplit | "Priya deal closed", "rented priya ki", "I paid my partner 13500" | same rules as the buttons (sign first, one settlement) | test_trust, sc_codeal 6 |
| voice commands × hostile amounts | "commission 50 crore" | friendly 400, never 500 | sc_hostile |
| demo reset × everything | reset of B01 or B02 at any stage | no orphan rows; staging the SafeSplit scene works again | sc_reset 15 |
| plans × voice | free 30 voice notes | typed never counts; month rollover resets | sc_money 17 |
| teams × listings | member removed | loses team listings at once | sc_money 20 |
| every route × other broker's ids | B02 with B01's ids | 403/404, never data | sc_security 21 |
| every POST/PUT/PATCH × hostile body | empty / 1 MB / emoji / script / SQL / NaN / 1e309 / wrong types | 4xx friendly, never 500 | sc_hostile 24 |
| F12 city (kn-en) × matching | Bengaluru localities | **not built yet** (F12): re-run this suite after F12 | — |
| DB file × processes | missing DB, migration twice, 2 processes at once | works, one copy of each seed | sc_reliability 28 |
