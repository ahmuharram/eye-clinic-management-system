"""
Analytics warehouse: a star schema in the ``analytics`` schema, loaded
incrementally from the program's tables.

    python -m data_engineering.warehouse init       # create the schema
    python -m data_engineering.warehouse run        # load (first run = full)
    python -m data_engineering.warehouse run --full # rebuild every fact table
    python -m data_engineering.warehouse status     # last runs

How a normal (incremental) run works
    1. Dimensions (doctors, patients, services, dates) are refreshed. They
       are small, and an upsert only writes rows that really changed.
    2. Facts are reloaded for a time window: everything since the last
       successful run, minus a safety margin (``--lookback-days``, default 7).
       Upserts make a run repeatable: loading the same window twice gives
       the same warehouse.
    3. An invoice is reloaded when it is new OR when it received a payment
       inside the window, because payments change its paid amount.
    4. Rows that were deleted in the program are removed here too (prune).
    5. Totals are compared with the source (counts and money). If anything
       differs the run is marked ``warn`` and says which numbers differ.
       A ``--full`` run fixes edits to old rows, which a window cannot see.

Two runs cannot overlap (advisory lock).
"""

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import text

from data_engineering._common import get_engine

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "sql" / "analytics_schema.sql"
LOCK_KEY = 872_001   # any fixed number, shared by every run
DEFAULT_TZ = "Africa/Cairo"

AGE_BAND_SQL = """
    CASE WHEN {age} IS NULL OR {age} < 0 THEN 'unknown'
         WHEN {age} < 18 THEN '0-17'
         WHEN {age} < 40 THEN '18-39'
         WHEN {age} < 60 THEN '40-59'
         ELSE '60+' END
"""

# date key (20261223) of a timestamp, in the clinic's time zone
DATE_KEY = "TO_CHAR({col} AT TIME ZONE :tz, 'YYYYMMDD')::int"


def init(engine):
    """Create (or update) the schema, tables and views."""

    sql = SCHEMA_FILE.read_text(encoding="utf-8")

    with engine.begin() as conn:
        conn.exec_driver_sql(sql)
        conn.execute(text("""
            INSERT INTO analytics.dim_date
            SELECT TO_CHAR(ts, 'YYYYMMDD')::int, ts::date,
                   EXTRACT(year FROM ts), EXTRACT(quarter FROM ts),
                   EXTRACT(month FROM ts), TO_CHAR(ts, 'FMMonth'),
                   EXTRACT(day FROM ts), EXTRACT(week FROM ts),
                   EXTRACT(isodow FROM ts), TO_CHAR(ts, 'FMDay'),
                   EXTRACT(isodow FROM ts) IN (6, 7)
            -- Whole days counted as integers and added to a DATE, then
            -- turned into a timestamp WITHOUT time zone. A series of
            -- timestamps lost a day in Africa/Cairo, and TO_CHAR on a date
            -- silently converts it with the session time zone, which merged
            -- two days in Pacific/Apia. Both are avoided here.
            FROM (SELECT (DATE '1900-01-01' + g)::timestamp AS ts
                  FROM generate_series(
                      0, DATE '2100-12-31' - DATE '1900-01-01') AS s(g)) days
            ON CONFLICT (date_key) DO NOTHING
        """))


def _refresh_dimensions(conn):

    conn.execute(text("""
        INSERT INTO analytics.dim_doctor
            (doctor_id, doctor_code, doctor_name, specialty, active)
        SELECT id, doctor_code, btrim(first_name || ' ' || last_name),
               specialty, COALESCE(active, true)
        FROM doctors
        ON CONFLICT (doctor_id) DO UPDATE SET
            doctor_code = EXCLUDED.doctor_code,
            doctor_name = EXCLUDED.doctor_name,
            specialty   = EXCLUDED.specialty,
            active      = EXCLUDED.active
        WHERE (analytics.dim_doctor.doctor_code, analytics.dim_doctor.doctor_name,
               analytics.dim_doctor.specialty, analytics.dim_doctor.active)
              IS DISTINCT FROM
              (EXCLUDED.doctor_code, EXCLUDED.doctor_name,
               EXCLUDED.specialty, EXCLUDED.active)
    """))

    conn.execute(text("""
        INSERT INTO analytics.dim_patient
            (patient_id, gender, birth_year, registered_date, first_visit_ts)
        SELECT p.id, p.gender, EXTRACT(year FROM p.date_of_birth)::int,
               (p.created_at AT TIME ZONE :tz)::date, fv.first_ts
        FROM patients p
        LEFT JOIN (SELECT patient_id, MIN(visit_date) AS first_ts
                   FROM visits GROUP BY patient_id) fv
               ON fv.patient_id = p.id
        ON CONFLICT (patient_id) DO UPDATE SET
            gender          = EXCLUDED.gender,
            birth_year      = EXCLUDED.birth_year,
            registered_date = EXCLUDED.registered_date,
            first_visit_ts  = EXCLUDED.first_visit_ts
        WHERE (analytics.dim_patient.gender, analytics.dim_patient.birth_year,
               analytics.dim_patient.registered_date,
               analytics.dim_patient.first_visit_ts)
              IS DISTINCT FROM
              (EXCLUDED.gender, EXCLUDED.birth_year,
               EXCLUDED.registered_date, EXCLUDED.first_visit_ts)
    """), {"tz": _TZ.get()})

    conn.execute(text("""
        INSERT INTO analytics.dim_service (service_name, category)
        SELECT n.name, MAX(sp.category)
        FROM (SELECT DISTINCT lower(btrim(COALESCE(NULLIF(description, ''),
                                                  'unspecified'))) AS name
              FROM billing_items) n
        LEFT JOIN service_prices sp ON lower(btrim(sp.name)) = n.name
        GROUP BY n.name
        ON CONFLICT (service_name) DO UPDATE SET category = EXCLUDED.category
        WHERE analytics.dim_service.category IS DISTINCT FROM EXCLUDED.category
    """))


class _Tz:
    """The time zone for the current run (kept simple: one run at a time)."""

    value = DEFAULT_TZ

    def get(self):
        return self.value


_TZ = _Tz()


def _load_facts(conn, since):
    """Reload the facts for the window. since=None means everything."""

    tz = _TZ.get()
    p = {"tz": tz, "since": since}
    counts = {}

    counts["fact_visit"] = conn.execute(text(f"""
        INSERT INTO analytics.fact_visit
            (visit_id, date_key, visit_ts, patient_id, doctor_id,
             age_at_visit, age_band, diagnosis, is_first_visit,
             has_follow_up, iop_od, iop_os)
        SELECT v.id, {DATE_KEY.format(col='v.visit_date')}, v.visit_date,
               v.patient_id, v.doctor_id, ag.age,
               {AGE_BAND_SQL.format(age='ag.age')},
               initcap(NULLIF(btrim(v.diagnosis), '')),
               v.visit_date = dp.first_visit_ts,
               v.follow_up_date IS NOT NULL, v.iop_od, v.iop_os
        FROM visits v
        JOIN patients pt ON pt.id = v.patient_id
        JOIN analytics.dim_patient dp ON dp.patient_id = v.patient_id
        CROSS JOIN LATERAL (
            SELECT DATE_PART('year', AGE((v.visit_date AT TIME ZONE :tz)::date,
                                         pt.date_of_birth))::int AS age
        ) ag
        WHERE (CAST(:since AS timestamptz) IS NULL
               OR v.visit_date >= CAST(:since AS timestamptz))
        ON CONFLICT (visit_id) DO UPDATE SET
            date_key = EXCLUDED.date_key, visit_ts = EXCLUDED.visit_ts,
            patient_id = EXCLUDED.patient_id, doctor_id = EXCLUDED.doctor_id,
            age_at_visit = EXCLUDED.age_at_visit,
            age_band = EXCLUDED.age_band, diagnosis = EXCLUDED.diagnosis,
            is_first_visit = EXCLUDED.is_first_visit,
            has_follow_up = EXCLUDED.has_follow_up,
            iop_od = EXCLUDED.iop_od, iop_os = EXCLUDED.iop_os
    """), p).rowcount

    # invoices that must be reloaded: new ones, and ones paid inside the window
    conn.execute(text("""
        CREATE TEMP TABLE _affected_invoices ON COMMIT DROP AS
        SELECT id FROM billing
        WHERE CAST(:since AS timestamptz) IS NULL
           OR created_at >= CAST(:since AS timestamptz)
        UNION
        SELECT billing_id FROM payments
        WHERE CAST(:since AS timestamptz) IS NOT NULL
          AND paid_at >= CAST(:since AS timestamptz)
    """), p)

    counts["fact_invoice"] = conn.execute(text(f"""
        INSERT INTO analytics.fact_invoice
            (invoice_id, invoice_number, date_key, created_at, patient_id,
             visit_id, doctor_id, total_amount, paid_amount, balance,
             payment_status, line_count)
        SELECT b.id, b.invoice_number,
               {DATE_KEY.format(col='b.created_at')}, b.created_at,
               dp.patient_id, b.visit_id, v.doctor_id,
               COALESCE(b.total_amount, 0), COALESCE(b.paid_amount, 0),
               COALESCE(b.total_amount, 0) - COALESCE(b.paid_amount, 0),
               b.payment_status, COALESCE(lc.line_count, 0)
        FROM billing b
        JOIN _affected_invoices a ON a.id = b.id
        LEFT JOIN (
            -- counted once for all invoices (a hash join), not once per
            -- invoice: that would need an index on billing_items.billing_id
            SELECT bi.billing_id, COUNT(*) AS line_count
            FROM billing_items bi
            JOIN _affected_invoices ai ON ai.id = bi.billing_id
            GROUP BY bi.billing_id
        ) lc ON lc.billing_id = b.id
        LEFT JOIN visits v ON v.id = b.visit_id
        LEFT JOIN analytics.dim_patient dp ON dp.patient_id = b.patient_id
        ON CONFLICT (invoice_id) DO UPDATE SET
            invoice_number = EXCLUDED.invoice_number,
            date_key = EXCLUDED.date_key, created_at = EXCLUDED.created_at,
            patient_id = EXCLUDED.patient_id, visit_id = EXCLUDED.visit_id,
            doctor_id = EXCLUDED.doctor_id,
            total_amount = EXCLUDED.total_amount,
            paid_amount = EXCLUDED.paid_amount, balance = EXCLUDED.balance,
            payment_status = EXCLUDED.payment_status,
            line_count = EXCLUDED.line_count
    """), p).rowcount

    # lines are replaced as a block: they can be added or removed on an
    # unpaid invoice, so an upsert alone would leave deleted lines behind
    conn.execute(text("""
        DELETE FROM analytics.fact_invoice_line
        WHERE invoice_id IN (SELECT id FROM _affected_invoices)
    """))

    counts["fact_invoice_line"] = conn.execute(text("""
        INSERT INTO analytics.fact_invoice_line
            (item_id, invoice_id, date_key, service_key, quantity,
             unit_price, total_price)
        SELECT bi.id, bi.billing_id, fi.date_key, ds.service_key,
               bi.quantity, bi.unit_price, bi.total_price
        FROM billing_items bi
        JOIN _affected_invoices a ON a.id = bi.billing_id
        JOIN analytics.fact_invoice fi ON fi.invoice_id = bi.billing_id
        JOIN analytics.dim_service ds ON ds.service_name =
             lower(btrim(COALESCE(NULLIF(bi.description, ''), 'unspecified')))
        ON CONFLICT (item_id) DO UPDATE SET
            invoice_id = EXCLUDED.invoice_id, date_key = EXCLUDED.date_key,
            service_key = EXCLUDED.service_key, quantity = EXCLUDED.quantity,
            unit_price = EXCLUDED.unit_price,
            total_price = EXCLUDED.total_price
    """), p).rowcount

    counts["fact_payment"] = conn.execute(text(f"""
        INSERT INTO analytics.fact_payment
            (payment_id, invoice_id, date_key, paid_at, patient_id,
             doctor_id, amount, method, is_refund)
        SELECT pay.id, pay.billing_id,
               {DATE_KEY.format(col='pay.paid_at')}, pay.paid_at,
               fi.patient_id, fi.doctor_id, pay.amount, pay.method,
               pay.amount < 0
        FROM payments pay
        JOIN analytics.fact_invoice fi ON fi.invoice_id = pay.billing_id
        WHERE (CAST(:since AS timestamptz) IS NULL
               OR pay.paid_at >= CAST(:since AS timestamptz))
        ON CONFLICT (payment_id) DO UPDATE SET
            invoice_id = EXCLUDED.invoice_id, date_key = EXCLUDED.date_key,
            paid_at = EXCLUDED.paid_at, patient_id = EXCLUDED.patient_id,
            doctor_id = EXCLUDED.doctor_id, amount = EXCLUDED.amount,
            method = EXCLUDED.method, is_refund = EXCLUDED.is_refund
    """), p).rowcount

    return counts


def _prune(conn):
    """Remove warehouse rows whose source row was deleted in the program."""

    removed = {}

    for fact, key, source in (
        ("fact_payment", "payment_id", "payments"),
        ("fact_invoice_line", "item_id", "billing_items"),
        ("fact_invoice", "invoice_id", "billing"),
        ("fact_visit", "visit_id", "visits"),
    ):
        removed[fact] = conn.execute(text(
            f"DELETE FROM analytics.{fact} f WHERE NOT EXISTS "
            f"(SELECT 1 FROM {source} s WHERE s.id = f.{key})"
        )).rowcount

    removed["dim_patient"] = conn.execute(text(
        "DELETE FROM analytics.dim_patient d WHERE NOT EXISTS "
        "(SELECT 1 FROM patients s WHERE s.id = d.patient_id)"
    )).rowcount

    return removed


def _reconcile(conn):
    """Compare the warehouse with the source. Returns (ok, details)."""

    pairs = {
        "patients": ("SELECT COUNT(*) FROM patients",
                     "SELECT COUNT(*) FROM analytics.dim_patient"),
        "visits": ("SELECT COUNT(*) FROM visits",
                   "SELECT COUNT(*) FROM analytics.fact_visit"),
        "invoices": ("SELECT COUNT(*) FROM billing",
                     "SELECT COUNT(*) FROM analytics.fact_invoice"),
        "invoice_total": (
            "SELECT COALESCE(SUM(total_amount), 0) FROM billing",
            "SELECT COALESCE(SUM(total_amount), 0) FROM analytics.fact_invoice"),
        "invoice_paid": (
            "SELECT COALESCE(SUM(paid_amount), 0) FROM billing",
            "SELECT COALESCE(SUM(paid_amount), 0) FROM analytics.fact_invoice"),
        "invoice_lines": ("SELECT COUNT(*) FROM billing_items",
                          "SELECT COUNT(*) FROM analytics.fact_invoice_line"),
        "payments": ("SELECT COUNT(*) FROM payments",
                     "SELECT COUNT(*) FROM analytics.fact_payment"),
        "payment_total": (
            "SELECT COALESCE(SUM(amount), 0) FROM payments",
            "SELECT COALESCE(SUM(amount), 0) FROM analytics.fact_payment"),
    }

    details, ok = {}, True

    for name, (src_sql, dwh_sql) in pairs.items():
        src = float(conn.execute(text(src_sql)).scalar())
        dwh = float(conn.execute(text(dwh_sql)).scalar())
        match = abs(src - dwh) < 0.005
        ok = ok and match
        details[name] = {"source": src, "warehouse": dwh, "match": match}

    return ok, details


def run(engine, full=False, lookback_days=7, tz=DEFAULT_TZ, log=print):
    """Load the warehouse. Returns a dict describing the run."""

    _TZ.value = tz
    init(engine)

    with engine.begin() as conn:

        last_cutoff = conn.execute(text(
            "SELECT source_cutoff FROM analytics.etl_run "
            "WHERE status IN ('ok', 'warn') AND mode IN ('full', 'incremental') "
            "ORDER BY run_id DESC LIMIT 1"
        )).scalar()

        mode = "full" if (full or last_cutoff is None) else "incremental"

        run_id, cutoff, since = conn.execute(text("""
            INSERT INTO analytics.etl_run (mode, source_cutoff, since)
            VALUES (:mode, clock_timestamp(),
                    CASE WHEN :mode = 'full' THEN NULL
                         ELSE CAST(:last AS timestamptz)
                              - make_interval(days => :lb) END)
            RETURNING run_id, source_cutoff, since
        """), {"mode": mode, "last": last_cutoff,
               "lb": int(lookback_days)}).one()

    try:
        with engine.begin() as conn:

            got = conn.execute(text(
                "SELECT pg_try_advisory_xact_lock(:k)"), {"k": LOCK_KEY}
            ).scalar()

            if not got:
                raise RuntimeError("Another warehouse load is running.")

            # The program's connection cancels any statement after 30 s,
            # which suits screens but not a batch load. Only for this run.
            conn.execute(text("SET LOCAL statement_timeout = 0"))

            if mode == "full":
                conn.execute(text(
                    "TRUNCATE analytics.fact_payment, "
                    "analytics.fact_invoice_line, analytics.fact_invoice, "
                    "analytics.fact_visit"))

            _refresh_dimensions(conn)
            loaded = _load_facts(conn, since)
            removed = _prune(conn)
            ok, recon = _reconcile(conn)

            status = "ok" if ok else "warn"
            message = None if ok else (
                "Totals differ from the source. Run with --full to rebuild "
                "(edits to rows older than the window are not seen by an "
                "incremental run).")

            conn.execute(text("""
                UPDATE analytics.etl_run
                SET finished_at = clock_timestamp(), status = :s,
                    rows_loaded = CAST(:rows AS jsonb),
                    reconciliation = CAST(:rec AS jsonb), message = :m
                WHERE run_id = :id
            """), {"s": status, "id": run_id, "m": message,
                   "rows": json.dumps({"loaded": loaded, "pruned": removed}),
                   "rec": json.dumps(recon)})

    except Exception as exc:
        with engine.begin() as conn:
            conn.execute(text(
                "UPDATE analytics.etl_run SET finished_at = clock_timestamp(),"
                " status = 'failed', message = :m WHERE run_id = :id"
            ), {"m": str(exc)[:500], "id": run_id})
        raise

    result = {"run_id": run_id, "mode": mode, "status": status,
              "loaded": loaded, "pruned": removed,
              "reconciliation": recon, "message": message}

    log(f"Warehouse run {run_id} ({mode}): {status}. "
        f"Loaded {loaded}. Pruned {removed}.")

    if message:
        log(message)

    return result


def status(engine, limit=10):

    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT run_id, mode, status, started_at, finished_at, "
            "rows_loaded FROM analytics.etl_run ORDER BY run_id DESC "
            "LIMIT :n"), {"n": limit}).all()

    return rows


def main(argv=None):

    parser = argparse.ArgumentParser(description="Analytics warehouse.")
    parser.add_argument("command", choices=["init", "run", "status"])
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--lookback-days", type=int, default=7)
    parser.add_argument("--timezone", default=DEFAULT_TZ,
                        help="clinic time zone, used for 'which day is it'")
    parser.add_argument("--url")
    args = parser.parse_args(argv)

    engine = get_engine(args.url)

    if args.command == "init":
        init(engine)
        print("Schema 'analytics' is ready.")
    elif args.command == "run":
        result = run(engine, args.full, args.lookback_days, args.timezone)
        return 0 if result["status"] == "ok" else 2
    else:
        for r in status(engine):
            print(r)

    return 0


if __name__ == "__main__":
    sys.exit(main())
