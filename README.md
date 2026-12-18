# Infinity – Bookings, Payments & Messages Pipeline

Technical assessment. Django + SQLite, no UI beyond the Django admin.

The program loads bookings into a simulated CRM, applies payment provider events received as
webhooks, classifies customer messages with AI, and sends everything that doesn't add up to a
human review queue. **Running it twice in a row changes nothing.**

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
cp .env.example .env    # optional: set ANTHROPIC_API_KEY. Without it, a keyword classifier is used
```

## Run

```bash
python manage.py reset_data --yes   # start from an empty dataset (admin users are kept)
python manage.py process            # 1st run: loads everything
python manage.py process            # 2nd run: everything reported as unchanged / duplicate
python manage.py test               # 12 tests

python manage.py createsuperuser && python manage.py runserver   # results at http://localhost:8000/admin
```

`process` runs four steps and prints counters for each:

1. **Bookings & customers** from `data/bookings.csv`.
2. **Payment events** from `data/payment_notifications.json`, each one POSTed to our own webhook
   (`POST /webhooks/payments/`) to simulate the provider.
3. **Customer messages** from `data/customer_messages.csv`, imported and classified.
4. **Cross-check** of payment complaints against the payment events we recorded.

Everything that needs a person ends up in **Core → Review items** in the admin, with the reason and
the facts in the detail.

## Structure

| App        | Contents |
|------------|----------|
| `crm`      | `Customer` (the simulated CRM) |
| `bookings` | `Booking`, spreadsheet import |
| `payments` | `PaymentEvent`, webhook view, payment rules |
| `support`  | `CustomerMessage`, classifiers, payment cross-check |
| `core`     | `ReviewItem` (review queue), `process` and `reset_data` commands |

Input files were renamed to English (`reservas.csv` → `bookings.csv`,
`avisos_de_pago.json` → `payment_notifications.json`, `mensajes_clientes.csv` → `customer_messages.csv`).
Their contents are unchanged.

## How a payment is never registered twice

All in `payments/services.py::process_notification`:

1. **Fast check.** If a `PaymentEvent` with that `event_id` exists, return `duplicate` and do nothing.
   This handles normal provider retries (`evt_002` arrives twice).
2. **The actual guarantee.** `PaymentEvent.event_id` is `unique=True` in the database. Two concurrent
   deliveries can both pass step 1; the second `create` then raises `IntegrityError`, which is caught
   and returned as `duplicate`. Everything runs in `transaction.atomic()`, so the booking update is
   rolled back too. Covered by `test_concurrent_delivery_is_caught_by_unique_constraint`.
3. **Double charges with different event ids** (`evt_007` / `evt_008` on `R-1020`). Step 1 and 2
   can't see these: for the database they are two different events. A business rule does: if the
   booking is already fully paid and another approved payment for the same amount arrives within
   10 minutes (`DUPLICATE_CHARGE_WINDOW_SECONDS`), it is stored but **not applied**, and flagged
   `possible_double_charge`.

Every event is stored, even the ones that don't apply, so the next delivery is recognized as a
duplicate. The webhook answers `200` to duplicates: an error would make the provider keep retrying.

### Idempotency in the other steps

- **Customers:** matched by normalized email (trimmed, lowercased), falling back to phone.
- **Bookings:** matched by `booking_ref`. The spreadsheet only sets the status **on creation**: after
  that, status belongs to the payment events. Otherwise the second run would reset `R-1003` from
  `confirmed` back to `pending_payment`.
- **Messages:** classified messages are never sent to the model again. If a message's text changes,
  its classification is cleared and it is reclassified.
- **Review items:** unique on (kind, object, reason), so the same problem is flagged only once.

## Data issues found

**`reservas.csv`**

| Row | Issue | Handling |
|-----|-------|----------|
| R-1005 / R-1001 | Same customer: lowercase name without accents, email with capitals and a trailing space | Merged by normalized email |
| R-1013 / R-1002 | Same customer, email in capitals | Merged by normalized email |
| R-1021 / R-1004 | Same customer with two real bookings | One customer, two bookings (not an error) |
| R-1007 | Exact duplicate row | Ignored, counted as `duplicate_rows` |
| R-1006 | No email | Created without email, flagged `missing_email` |
| R-1014 | Invalid email (`federico.castro@gmail`) | Created without email, flagged `invalid_email` |
| R-1008 | Negative amount (-6100) | Amount left empty, flagged `invalid_amount`. Not auto-corrected: it's money |
| R-1016 | Empty amount | Flagged `invalid_amount` |
| R-1009 | Date as `23/05/2027` | Parsed (`YYYY-MM-DD` and `DD/MM/YYYY` accepted) |

**`avisos_de_pago.json`**

| Event | Issue | Handling |
|-------|-------|----------|
| evt_002 | Delivered twice, same id | Second one ignored as `duplicate` |
| evt_007 / evt_008 | Same booking (R-1020) and amount, 70 s apart, different ids | First applied, second flagged `possible_double_charge` |
| evt_005 | Pays 1200 of 2400 (R-1018) | Applied, booking `partially_paid`, flagged `partial_payment` |
| evt_006 | Booking R-9999 doesn't exist | Stored, flagged `unknown_booking` |
| evt_009 | Approved payment on a cancelled booking (R-1010) | Not applied, flagged `payment_on_cancelled_booking` (refund?) |
| evt_003, evt_010 | Rejected / pending | Stored, booking unchanged |

**`mensajes_clientes.csv`**, cross-checked with payments

| Message | Issue | Handling |
|---------|-------|----------|
| M-04 (R-1005) | Reports two charges; we recorded only one (evt_002) | Flagged `claim_contradicts_records` |
| M-09 (R-1017) | Says they paid; there is no payment event for that booking | Flagged `no_payment_on_record` |
| M-02 (R-1006) | Card rejected | Consistent with evt_003: not flagged |
| M-05 | Small talk / vague | Low confidence → review |
| M-06 | Two intents (passenger name + installments) | Multiple intents → review |
| M-07 | "Quiero cancelar." — not one of the example categories | Added a `cancellation` category |

## Decisions & assumptions

- **Django, no DRF.** One endpoint receiving JSON doesn't need it. The ORM, unique constraints,
  transactions and the admin cover the rest. If the integration grew (more providers, query
  endpoints, auth), DRF would be the next step.
- **Payments as webhooks.** That's how providers work. The view is thin; all logic is in the service,
  so the demo (`process` replaying the JSON through Django's test `Client`, in process, no server
  needed) and a real delivery go through the same code.
- **Review queue instead of failing.** Rows with problems are still loaded and flagged, so a booking
  isn't lost because its email is wrong.
- **`on_delete=PROTECT`** on payment events and messages: a booking with payments can't be deleted
  by accident. A booking that is no longer valid should be `cancelled`, not deleted.
- **Messages are classified only.** A `cancellation` message doesn't cancel anything. Review is
  triggered only when the AI is unsure (confidence < 0.75), finds more than one intent, picks
  `other`, or fails.

### Assumption: a booking can be paid in more than one payment

This was **not stated in the brief**. I inferred it from the data: `evt_005` pays exactly half of
`R-1018`, and `M-06` asks whether the remaining *balance* ("saldo") can be paid in installments.

- A partial payment **is applied** (the money did come in), the booking moves to `partially_paid`,
  and it is **still flagged** (`partial_payment`) in case partial payments aren't actually allowed.
- When the rest arrives and the total matches, the booking moves to `confirmed`.
- If partial payments weren't allowed, the stricter rule is a one-line change: send any amount that
  doesn't match the total to review without applying it.

Known limitation: two equal partial payments with different event ids (1200 + 1200 a minute apart
on a 2400 booking) are read as deposit + balance, not as a possible double charge. The double-charge
rule only triggers once the booking is fully paid.

### AI classification and the fallback

Two classifiers behind the same interface (Strategy pattern), picked by `get_classifier()`:

- `ClaudeClassifier` when `ANTHROPIC_API_KEY` is set. Structured output is enforced with a forced
  tool call whose `category` field is an enum, so the model can't invent categories. The prompt and
  the schema are built from `CATEGORY_DESCRIPTIONS`.
- `FallbackClassifier` (keyword rules) when there's no key, so the program runs anyway.

If Claude fails mid-run, the message is **not** reclassified by rules: it stays unclassified, is
flagged `classification_failed`, and the next run retries it (the flag is then resolved).

Rules don't have a real confidence, so the fallback uses fixed values: one category matched → 0.8;
several → main + secondary (review); just a question → `inquiry` 0.5 (review); nothing → `other`
0.3 (review). On the sample data both classifiers agree on every main category. The difference is
`M-10` ("is there room for one more friend?"): Claude flags it as ambiguous (booking change or
availability question), the rules don't.

The model can vary slightly between runs on borderline messages (this API version doesn't expose
`temperature`). It doesn't affect idempotency: classified messages aren't sent again.

## Left out (and why)

- **More message categories**, e.g. `feedback` ("I really enjoyed the trip"). Today it falls into
  `other`, which always goes to review, so nothing is lost. Adding one is an entry in
  `CustomerMessage.Category`, a description in `CATEGORY_DESCRIPTIONS` and a migration.
- **Acting on the category** (routing, automations). Deciding what to automate per category and
  what stays with a person, like cancellations, is a separate step.
- **AI-drafted replies.** A `suggested_reply` built from the message plus the cross-check facts, for
  a person to edit and send. Left out because the brief asks to classify, and a draft about money
  needs safeguards (the model must not promise refunds nobody approved).
- **Secondary intents aren't stored**, so the payment cross-check only looks at the main category
  (`M-06` isn't cross-checked; it's already in review for multiple intents).
- **Webhook signature verification.** Real providers sign their requests; there's a `TODO` in the view.
- **Real integrations** (HubSpot, Airtable, the payment provider): simulated with SQLite as the brief allows.
- **Concurrency in SQLite.** `select_for_update()` is a no-op there (SQLite locks the whole DB); it
  matters on Postgres. The unique constraint holds in both.

## How I used AI

I used Claude as a pair programmer throughout: to analyze the sample data and spot the issues
before writing code, to discuss design options, and to generate most of the code, which I reviewed
and ran step by step.

The decisions were mine, for example: building it in Django with payments arriving as webhooks; treating partial
payments as an explicit, documented assumption; not forcing every cancellation into review
(classifying is not acting); and leaving AI-drafted replies as future work. I also asked for
explanations of each part (the `process` command, the payment rules) before moving on, and checked
every step against the data in the admin.

Inside the program, AI is used only for message classification (Claude, `claude-haiku-5-5` by
default, configurable with `ANTHROPIC_MODEL`).
