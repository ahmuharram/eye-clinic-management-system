# Eye Clinic Management System

A desktop application for running an ophthalmology clinic: patients, eye
examinations, appointments, the waiting room, invoices and payments, doctor
earnings, inventory, insurance contracts and user accounts. Several reception
and doctor computers share one PostgreSQL database and see each other's
changes within a moment.

Built with **Python, PyQt6, SQLAlchemy and PostgreSQL**. It was developed for
and used in a real clinic; this repository is a generic copy with no patient
data, no clinic branding and a placeholder logo.

![Dashboard](docs/screenshots/dashboard.png)

## What it does

- **Patients** with a national-id helper (checks the id and reads birth date
  and gender from it), medical history, allergies, attached files and a
  complete visit and billing history.
- **Eye examinations**: visual acuity, best-corrected acuity, eye pressure,
  refraction, diagnosis, treatment and follow-up date per visit.
- **Appointments and waiting room**: doctor schedules, check-in, a live queue,
  reminders.
- **Billing**: price list, invoices with lines, payments in several methods,
  refunds as negative payments, numbered receipts, cash drawer and daily
  closing.
- **Doctors**: rates, earnings per doctor, statements and payouts.
- **Inventory**: items with batches and expiry dates, suppliers, stock in and
  out linked to invoices.
- **Contracts and claims** for companies and insurers.
- **Accounts and staff**: expenses, salaries, staff attendance with PINs.
- **Security**: five roles (Administrator, Receptionist, Accountant, Doctor,
  Inventory Manager) with per-action permissions, login lockout, automatic
  screen lock and an audit log of who changed what.
- **Arabic and English** interface, and PDF documents with correct Arabic
  shaping.
- **Operations**: backups, a Windows installer, and a legacy-data importer with
  a dry-run preview.

| Patients | Billing |
|---|---|
| ![Patients](docs/screenshots/patients.png) | ![Billing](docs/screenshots/billing.png) |

## How it is built

```
frontend/   PyQt6 windows, pages and widgets (QSS styling, i18n)
backend/
  models/       SQLAlchemy tables (about 50)
  services/     business rules; every screen goes through a service
  security/     passwords, sessions, permission checks (@requires)
  database/     engine, transactions, record locks, live updates
data_engineering/   test data, load test, analytics warehouse, quality checks
sql/                optional SQL (indexes, analytics schema)
tests/              pytest
```

Some design decisions worth a look:

- **Several users, one database.** Changes are announced with PostgreSQL
  `LISTEN/NOTIFY`, with a 60-second poll as a fallback, so every screen
  refreshes without anyone pressing a button. Two people creating an invoice at
  the same time take turns (a database lock), so numbers are not duplicated.
- **Hard limits instead of hangs.** The connection uses a 30-second statement
  timeout, a 15-second lock timeout and keep-alive settings, so a switched-off
  server computer cannot freeze a reception desk.
- **Permissions in one place.** Each service function declares what it needs
  (`@requires("billing.pay")`), so the rule holds whichever screen calls it.
- **Money is explicit.** Invoice status follows from the amounts, refunds are
  negative payments, and nothing is overwritten, so the payment list is a full
  history.
- **Freeze diagnostics.** A watchdog thread writes the stack of the main thread
  to a log if the window stops responding. It was added to track down a real
  table-refresh freeze found during testing.

## Data engineering

The `data_engineering` package works on the same database:

| Tool | What it does |
|---|---|
| `generate` | 50,000 fake patients with visits, invoices and payments in about 15 seconds. Refuses to run on a database with real patients |
| `loadtest` | Times the queries the program runs and shows which read a whole table |
| `warehouse` | Star schema in an `analytics` schema, loaded incrementally and repeatably, with no patient names or contact data |
| `quality` | 19 data-quality checks; the exit code can fail a scheduled job |

With 50,000 patients and about 90,000 visits, indexed lookups such as a
patient's history or a national-id search take about 0.1 ms instead of 3 ms
(name search: 23 ms to 0.9 ms). A full warehouse load takes about 6 seconds, an
incremental one under 1 second, and every run is reconciled against the source
(row counts and money totals). Details, design decisions and the measurements
are in [data_engineering/README.md](data_engineering/README.md).

## Tests

```powershell
python -m pytest                       # the application tests
$env:DE_TEST_DB_NAME = "eyeclinic_de_test"
python -m pytest                       # plus the 26 PostgreSQL tests
```

About 340 tests cover billing and payments, permissions, the legacy importer,
appointments, inventory, concurrency helpers, documents and the data tools.
The data tests were checked by breaking the code on purpose and confirming the
tests fail. Continuous integration runs everything against a PostgreSQL
service (`.github/workflows/tests.yml`).

## Try it

You need Python 3.12 and PostgreSQL 16 or newer. With Docker:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

copy .env.example backend\.env          # then edit backend\.env: DB_PASSWORD etc.
docker compose --env-file backend/.env up -d

python -m backend.database.create_tables
python -m backend.create_admin          # asks for an admin user name and password
python -m data_engineering generate --patients 5000
python main.py
```

Without Docker, create an empty database in your own PostgreSQL and put its
connection settings in `backend\.env` (`DB_HOST`, `DB_PORT`, `DB_NAME`,
`DB_USER`, `DB_PASSWORD`).

Use a database that holds only demo data: `generate` is for test databases.
How the Windows installer is built is described in
[docs/BUILD_AND_HANDOVER.md](docs/BUILD_AND_HANDOVER.md).

## About this copy

The original system runs in a real clinic. This copy has a generic name and
logo, contains no patient data, and every example record is generated.
