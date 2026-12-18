# Infinity – Bookings, Payments & Messages Pipeline

Technical assessment. Django + SQLite.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
export ANTHROPIC_API_KEY=...   # optional, see "AI classification"
```

## Run

```bash
python manage.py reset_data --yes   # start from an empty dataset (keeps admin users)
python manage.py process            # run it twice: the second run must change nothing
python manage.py createsuperuser && python manage.py runserver   # browse results at /admin
```

## Structure

| App        | Responsibility |
|------------|----------------|
| `crm`      | Simulated CRM: `Customer`, dedup by normalized email |
| `bookings` | `Booking` import from the spreadsheet export |
| `payments` | `PaymentEvent`, `POST /webhooks/payments/` |
| `support`  | `CustomerMessage` + AI classifiers |
| `core`     | `ReviewItem` (human review queue) and the `process` command |

Input files live in `data/` (renamed to English: `reservas.csv` → `bookings.csv`,
`avisos_de_pago.json` → `payment_notifications.json`,
`mensajes_clientes.csv` → `customer_messages.csv`). Their contents are unchanged.

## How duplicates are prevented

TODO

## Data issues found

TODO

## Decisions & assumptions

TODO

## Left out (and why)

TODO

## How I used AI

TODO
