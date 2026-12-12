# F15 — Final bug hunt (12 Dec 2026)

Method: `docs/TEST_MATRIX.md` lists every state machine (allowed and forbidden moves) and every
cross-feature pair. `tests/scenarios/` turns it into 122 scenario tests (temp DB, no network,
no keys, fixed clock, Ravi B01 / Sri B02 / a fresh signed-up broker). `scripts/smoke_test.py`
then sweeps the running keyless app.

## Bugs found and fixed

| id | area | what broke | how a judge would have hit it | root cause | fix | guarded by |
|----|------|-----------|-------------------------------|------------|-----|-----------|
| F15-01 | accounts | A new signup could get the id of a deleted broker and inherit that broker's co-deals, agreements and settlements | Delete a demo account in Privacy, sign up again, open Network: someone else's co-deal is "yours" | `auth._next_broker_id` was max+1 over `brokers` only; kept intros still named the old id | id also skips every id named in `intros` | `test_sc_codeal::test_12` |
| F15-02 | clients | A deleted client's id was given to the next new client, so the partner's co-deal showed the wrong person | Delete Priya after a co-deal, add a client: the co-deal now shows the new client | `store._next_client_id` max+1 over `clients` only | also skips ids named in `intros` | `test_sc_codeal::test_11b` |
| F15-03 | network | Stop sharing a flat: open requests on it stayed "waiting for them" forever, and the other broker was never told | Sri unshares LB01 while Ravi's request is pending; Ravi waits forever | `network.set_shared(False)` only deleted the share row | open (requested/countered) requests become `cancelled`, the client broker gets a blind "request closed" note, and the card says so; accepted co-deals continue | `test_sc_codeal::test_10` |
| F15-04 | network × privacy | A co-deal vanished from Network → Active once the client or listing was deleted (or the partner deleted the account), although the agreement and settlement were still live | Delete Priya mid-settlement: the co-deal card is gone, so it can't be paid or released from the UI | `_active_item` returned `None` when a row was missing | falls back to the signed agreement's frozen snapshot | `test_sc_codeal::test_11`, `test_12` |
| F15-05 | privacy | Notifications kept being written for a broker who had deleted the account | Partner releases after the other side deleted the account: rows for a gone broker | `trust.notify` didn't check that the broker exists | skip when the broker row is gone | `test_sc_codeal::test_12` (orphan check) |
| F15-06 | privacy / logs | A bad request body was logged with its **values**, so a phone number or PIN in a malformed body landed in the log | Any malformed POST containing a phone (e.g. wrong field type) | `validation_error` logged `exc.errors()`, which includes `input` | log only the field path and error type | `test_sc_security::test_22` (caplog) |
| F15-07 | voice commands | "Priya deal closed commission 50 crore" → 500 "Something went wrong" | Saying a big commission on Update by voice | `/api/command` didn't catch `deals.DealError` | caught → friendly 400 | `test_sc_hostile::test_24d` |
| F15-08 | input | `1e309`, `Infinity`, `NaN` amounts or splits → 500 (deal amount, client BHK, network counter, dispute propose) | Typing `1e309` into an amount field, or a scripted body | `int(float('inf'))` raises `OverflowError`, which wasn't caught | `pipeline._to_int` refuses non-finite numbers and `1e…` text; the split parsers also catch `OverflowError` | `test_sc_hostile::test_24[nan / infinity]`, `test_24d` |
| F15-09 | input | A number where text is expected (`listing_id: 5`, `coupon: 5`) → 500 | Scripted/hostile body on create deal or checkout | `.strip()` on an int | coerce to `str` first | `test_sc_hostile::test_24[wrong types]` |
| F15-10 | input / speed | A 1 MB text was parsed and saved (several seconds, 200); a 10 000-char text took ~2 s | Pasting a whole chat into the text box, or a hostile client | no size limit on JSON bodies or text | JSON bodies > 64 KB → 413; text > 5 000 chars → friendly 400 on `/api/text`, amend, `/api/command`, talk turn | `test_sc_hostile::test_24b` |
| F15-11 | voice (hi-en) | "L02 kiraye pe de diya", "bik gaya", "phir se khali hai", "wapas available hai" were read as an *amend*, not close/reopen; replies came back in English | A Hindi-speaking judge closes a listing by voice | `commands.CLOSE_RE` / `REOPEN_RE` had only English + Telugu words; Hindi words missing from the language hints | Hindi close/reopen words added; Hindi `say` lines; hints for the reply language | `test_sc_voice::test_25e`, `test_25h` |
| F15-12 | Update page (hi-en) | After F15-11, "L06 kiraye pe de diya" closed L06, but the reply under it was in Telugu (found in the manual click test) | Any Hindi listing command on Update by voice | the page picks the reply line from `out.language`; listing commands didn't send it, so the page fell back to Telugu | `/api/command` adds the detected language (`deals.language_of`) when the command has none | `test_sc_voice::test_25i` |
| F15-13 | /app motion | Cards didn't animate in: on Edge/Chrome, list cards already on screen just appeared after loading (found in the manual click test, "choppy, cards not popping up") | Open Listings, Clients, Network or Deals on Edge | studio.css's scroll "genie" rule replaced app.css's `.stagger` rise, and the genie only plays while you scroll | new lists run both animations: a staggered rise for cards on screen, the genie for cards below the fold | headless check: first cards opacity 0 → 1 over ~1 s after a page switch |
| F15-14 | /app smoothness | Main-thread work that made animations stutter, worst on phones: titles faded in with `filter: blur`, genie used `clip-path`, the money card's border repainted every frame, the 60 mic bars were written by JS every frame, the cursor read layout on every mouse event, and the scroll line restyled the whole page | Any page switch or scroll, especially on a mid-range phone | non-composited animations + per-frame style writes | title/genie/shimmer use only opacity/translate/scale; the border spins only on hover; idle mic bars breathe in CSS; the cursor effects run once per frame; `--mx/--my` registered as non-inherited; the scroll value is set on the top bar only | Chrome trace: blur/clip-path/box-shadow compositing failures gone (manual check on the phone) |
| F15-15 | startup | Two or more processes starting on a brand-new DB could fail with "database is locked" (seen once in the suite) | Restarting the container with 2+ workers, or a crash-loop restart | switching to WAL needs an exclusive lock that SQLite's busy timeout doesn't always wait for | `store._wal_on` retries for up to 5 s | `test_sc_reliability::test_28d` (15/15 in a row) |

Tests corrected while triaging (the test was wrong, not the app; all of them are new F15 tests):
test 06 said "Priya deal closed", but Priya also has a demo deal, so the app rightly asked which one
(the test now names the deal id). Test 22 gave the new broker no client, so there were no blind
cards to check. Its secret check matched "B01" inside Sri's own "LB01" (now whole words only).
Hypothesis now runs with `database=None` (no `.hypothesis/` folder). The hostile sweep now reads
the 500 responses instead of raising them inside the test client.

## Test count

| | passed | skipped |
|---|---|---|
| before F15 | 582 | 0 |
| after F15 | **702** | 2 |

+120 tests, all new in `tests/scenarios/`. No old test was edited or deleted, and no old expected
value changed. `hypothesis==6.168.5` was added to `requirements.txt`.

The 2 skips are on purpose: scenario 27 (WhatsApp bot, arrives with F11) and 25g (kn-en voice
commands, arrive with F12). **Re-run `docker compose run --rm app pytest -q` on Sunday after F12**,
and add the kn-en phrases to `LISTING_PHRASES` / `DEAL_PHRASES` in `test_sc_voice.py`.

Live sweep (`scripts/smoke_test.py`, keyless, temp DB): **150/150**. Every GET route comes from
`/openapi.json` and is called as Ravi and as Sri: no 5xx, all under 800 ms. Every asset is
crawled from `/` and `/app`, following ES-module imports (also the router's dynamic ones) and CSS
`url()`: all 200.

## Known limits (not fixed, on purpose)

- A listing closed **before** both sides sign skips the Deal Lock (the deal path still enforces it). The UI says "sign first" for co-deals.
- The trust ledger keeps a deleted broker's pseudonymous id (B1xx). It is hash-chained, so rows can't be rewritten. Their name shows as "Deleted broker".
- After a decline or withdraw, the same client can't request the same flat again (409). This is by design: no spamming.
- The agreement status `void` exists in the schema, but no code path sets it yet.
- Typed or spoken text is capped at 5 000 characters (about 5 minutes of speech). A longer paste gets "That is too long". WhatsApp chat exports go through `/api/import/whatsapp` (multipart), which this cap doesn't touch.
- `/openapi.json` warns about duplicate operation ids for `/api/import/whatsapp` and `/api/samples/group/run`. This is intentional (`routes_inbox._go_first`): the second copies are never reached.
- `app/static/app/pages/soon.js` is imported by nothing. It is dead but harmless (left in place).
- WhatsApp bot (F11) and Bengaluru / kn-en (F12) are not built, so their scenarios are skipped, not passed.

## 10-minute manual click check (on the phone, Sunday morning)

1. **Sound (1 min)**: Home → play sample s1. The readback is audible over the phone speaker. Mute the phone: there's no error, and the text still shows.
2. **Mic permission (2 min)**: Use a fresh browser profile (or clear site permissions). Tap the mic and allow it: the meter moves. Deny it on a second try: a friendly "Allow the microphone" message, no blank screen. Say "Kondapur lo 2BHK, 28 velu": the listing appears.
3. **Hindi voice (1 min)**: Update → say "L06 kiraye pe de diya": the listing is closed and the reply is Hindi. Then "L06 phir se khali hai": it's active again.
4. **Layout at 375 px (2 min)**: Open /app on the phone. Go to Home, Listings, Network, Deals, Trust, Plans and Privacy. There's no sideways scroll, no button under 44 px, the bottom bar never covers a button, and the long Telugu lines wrap.
5. **SafeSplit (2 min)**: More → Judge mode, then More → Stage the SafeSplit scene. Sri says "Kondapur 2BHK rented priya ki", then Pay → the pay page opens (no phone, owner name or listing id on it) → paid → both PINs → Released. Then try one wrong PIN 5×: "Locked" for 5 minutes on login, reveal and release alike.
6. **Razorpay on the phone (2 min, only if test keys are set)**: Plans → Pro → Checkout. The Razorpay sheet opens in **test mode**. Pay with test card 4111 1111 1111 1111 (any future date, any CVV) or UPI `success@razorpay`. The plan shows Pro and one invoice appears. Press back mid-checkout: no plan change and no second invoice. Without keys you see the "SANDBOX · no real money moves" banner instead.
7. **Reset (30 s)**: More → Reset demo data → Reset. Network is clean, and More → Stage the SafeSplit scene works again.
