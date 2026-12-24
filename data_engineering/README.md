# Data engineering tools

Four small tools that sit next to the clinic program and work on its
PostgreSQL database. They show the data side of the project: realistic test
data, query performance, a warehouse for reporting, and data quality.

| Tool | What it does |
|---|---|
| `synthetic` | Fills a **test** database with fake patients, visits, invoices and payments (50,000 patients in about 15 seconds) |
| `loadtest` | Times the queries the program runs and shows which ones read a whole table |
| `warehouse` | Builds a star schema in the `analytics` schema, loaded incrementally and repeatably |
| `quality` | Runs 19 data-quality checks and writes a report (ids only, no personal data) |

Run them from the project folder, with the same `.env` as the program, or
point them at another database with `--url` or `DE_DATABASE_URL`.

```powershell
python -m data_engineering generate --patients 50000 --seed 1
python -m data_engineering loadtest --runs 20 --markdown loadtest.md
python -m data_engineering warehouse run
python -m data_engineering quality --markdown quality.md --strict
python -m data_engineering generate --clean        # remove the fake data again
```

> **Never run `generate` on the clinic's real database.** It stops if it finds
> any patient that is not marked `SYNTHETIC`. `loadtest` only reads, but it
> still puts load on the server, so use a copy. `warehouse` and `quality`
> only read the program's tables; the warehouse writes to its own schema.

## Fake data (`synthetic`)

* Same `--seed` gives the same data, so results can be compared.
* National ids use governorate code 88 ("born abroad"), so they cannot belong
  to a real person in the layout the program uses. Names come from short
  lists and are combined at random.
* The data follows the program's own rules: invoice status from the amounts,
  refunds as negative payments, nothing dated in the future, nobody seen
  before they were born (the quality checks found that bug in my first
  version of the generator).
* `--dirty` injects known defects (duplicate ids, impossible dates, money that
  does not add up). The tests check that `quality` finds exactly those rows.

## Query load test (`loadtest`)

Measured on one machine, PostgreSQL 16, with 50,000 patients, 90,873 visits,
85,548 invoices, 119,335 invoice lines and 80,373 payments. The database and
the test ran on the same computer, so network time is **not** included.
Median of 20 runs, in milliseconds.

| Query | Without indexes | With `sql/performance_indexes.sql` |
|---|---:|---:|
| Patients page: list all patients (50,000 rows) | 104.7 | 104.5 |
| Search patients by name (contains) | 23.1 | 0.9 |
| Search patients by phone (contains) | 14.5 | 0.2 |
| Find a patient by national id | 2.4 | 0.1 |
| One patient's visit history | 3.0 | 0.1 |
| One patient's invoices | 2.6 | 0.1 |
| One invoice's lines and payments | 3.6 | 0.1 |
| Revenue of one day | 0.2 | 0.2 |
| One month's revenue by doctor | 12.1 | 6.6 |
| Unpaid and partial invoices (about 18,000 rows) | 18.2 | 18.5 |
| Visits of one day (dashboard) | 4.5 | 0.1 |
| One doctor's appointments for one day | 3.4 | 0.2 |

What this says:

* A single clinic stays fast. Even at 50,000 patients (many years of
  history) every lookup is a few milliseconds, with or without indexes.
* The indexes remove the full-table reads, so lookups no longer get slower as
  the history grows. They are optional and safe to run twice.
* Two queries do not improve, for a reason an index cannot fix: the Patients
  page and the unpaid list ask for tens of thousands of rows at once. At that
  size the cost is moving and drawing the rows, not finding them. Paging the
  list (50 rows at a time) is the next improvement if a clinic ever gets there.
* The unpaid share in the fake data (about 20 %) is higher than a real clinic
  would have, so that last row is a worst case.

## Warehouse (`warehouse`)

Star schema in the `analytics` schema, created by `sql/analytics_schema.sql`
(safe to paste into pgAdmin, safe to run twice).

```
dim_date  dim_doctor  dim_patient  dim_service
fact_visit   fact_invoice   fact_invoice_line   fact_payment
etl_run  (one row per load, with the reconciliation result)
v_daily_revenue  v_monthly_by_doctor  v_top_services
v_outstanding_balances  v_visits_by_age_and_diagnosis
```

Design decisions:

* **No personal data.** Patients appear only as a number, gender, birth year
  and dates. No name, phone, address or national id. A test enforces this.
* **Incremental and repeatable.** A normal run reloads a time window (since
  the last good run minus 7 days). Every load is an upsert, so loading the
  same window twice changes nothing. An invoice is reloaded when it is new
  *or* when it received a payment in the window, because payments change its
  paid amount.
* **Deletes follow.** Rows deleted in the program are removed from the
  warehouse on the next run (`pruned` in the run log).
* **Reconciliation.** Every run compares row counts and money totals with the
  source. If they differ the run is marked `warn`. The usual cause is an edit
  to an old row, which a time window cannot see; `--full` rebuilds everything.
* **No overlapping runs** (advisory lock), and a failed run is recorded in
  `etl_run` with its error message.
* Dates use the clinic's time zone (`--timezone`, default `Africa/Cairo`).

Timing with the 50,000-patient database: first (full) load 6.7 s; a following
incremental load 0.8 s.

Example question the views answer:

```sql
SELECT year, month, doctor_name, invoiced, collected, outstanding
FROM analytics.v_monthly_by_doctor
ORDER BY year DESC, month DESC, invoiced DESC;
```

## Data quality (`quality`)

Each check is one SQL query that returns the ids of the bad rows. Errors
mean wrong data (money that does not add up, duplicate national ids,
impossible dates), warnings mean suspicious data (phone or national id
format, status that does not match the amounts), info means worth knowing.
`--strict` makes the exit code 1 when any error is found, so it can run in
a scheduled job or in continuous integration.

## Tests

Create an empty database whose name contains "test" (pgAdmin: Create >
Database), then, in the same terminal where DB_HOST, DB_PORT, DB_USER and
DB_PASSWORD are set:

```powershell
$env:DE_TEST_DB_NAME = "eyeclinic_de_test"
python -m pytest tests/test_data_engineering.py
```

Without `DE_TEST_DB_NAME` the database tests are skipped (7 run, 15
skip). The tests drop and recreate all tables in that database, so they
refuse to run unless its name contains "test".
