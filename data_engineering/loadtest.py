"""
Query load test: how fast are the queries the program runs, and how does
that change as the database grows?

    python -m data_engineering.loadtest
    python -m data_engineering.loadtest --runs 30 --markdown loadtest.md

Each query is run several times with different, randomly chosen values
(a different patient, a different day...). The report shows the median and
the slowest 5 % (p95) in milliseconds, how many rows came back, and whether
PostgreSQL had to read a whole big table (a "Seq Scan") to answer.

Run it on a test database filled with the generator. Never on the live one.
"""

import argparse
import json
import random
import statistics
import sys
import time
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text

from data_engineering._common import get_engine

BIG_TABLE_ROWS = 20_000   # a Seq Scan on a table bigger than this is flagged


@dataclass(frozen=True)
class Query:
    name: str
    sql: str
    pick: str   # which sample parameters it needs
    note: str = ""


QUERIES = [
    Query("patients: list all (Patients page opens)",
          "SELECT * FROM patients ORDER BY id DESC", "",
          "the page loads every row"),
    Query("patients: search by name (contains)",
          "SELECT id FROM patients WHERE first_name ILIKE :name "
          "OR last_name ILIKE :name", "name"),
    Query("patients: search by phone (contains)",
          "SELECT id FROM patients WHERE phone ILIKE :phone", "phone"),
    Query("patients: find by national id",
          "SELECT id FROM patients WHERE national_id = :nid", "nid"),
    Query("patient: visit history",
          "SELECT * FROM visits WHERE patient_id = :pid "
          "ORDER BY visit_date DESC", "pid"),
    Query("patient: invoices",
          "SELECT * FROM billing WHERE patient_id = :pid "
          "ORDER BY created_at DESC", "pid"),
    Query("invoice: lines and payments",
          "SELECT bi.*, p.amount FROM billing_items bi "
          "LEFT JOIN payments p ON p.billing_id = bi.billing_id "
          "WHERE bi.billing_id = :bid", "bid"),
    Query("revenue: one day (cash drawer)",
          "SELECT method, SUM(amount) FROM payments "
          "WHERE paid_at >= :day AND paid_at < :day + INTERVAL '1 day' "
          "GROUP BY method", "day"),
    Query("revenue: one month by doctor",
          "SELECT d.id, SUM(b.total_amount) FROM billing b "
          "JOIN visits v ON v.id = b.visit_id "
          "JOIN doctors d ON d.id = v.doctor_id "
          "WHERE b.created_at >= :month AND "
          "b.created_at < :month + INTERVAL '1 month' GROUP BY d.id",
          "month"),
    Query("billing: unpaid and partial invoices",
          "SELECT b.id, p.first_name FROM billing b "
          "JOIN patients p ON p.id = b.patient_id "
          "WHERE b.payment_status <> 'Paid' ORDER BY b.created_at DESC",
          ""),
    Query("dashboard: visits in one day",
          "SELECT COUNT(*) FROM visits "
          "WHERE visit_date >= :day AND visit_date < :day + INTERVAL '1 day'",
          "day"),
    Query("appointments: one doctor, one day",
          "SELECT * FROM appointments WHERE doctor_id = :did "
          "AND appointment_date >= :day "
          "AND appointment_date < :day + INTERVAL '1 day'", "did_day"),
]


def sample_values(conn, rng):
    """Pick real values from the database so the queries find something."""

    def col(sql):
        return [r[0] for r in conn.execute(text(sql))]

    return {
        "pid": col("SELECT id FROM patients ORDER BY random() LIMIT 200"),
        "bid": col("SELECT id FROM billing ORDER BY random() LIMIT 200"),
        "nid": col("SELECT national_id FROM patients "
                   "WHERE national_id IS NOT NULL ORDER BY random() LIMIT 200"),
        "phone": col("SELECT SUBSTRING(phone FROM 4 FOR 5) FROM patients "
                     "ORDER BY random() LIMIT 200"),
        "name": col("SELECT first_name FROM patients "
                    "ORDER BY random() LIMIT 200"),
        "day": col("SELECT DISTINCT visit_date::date FROM visits "
                   "ORDER BY 1 DESC LIMIT 400"),
        "month": col("SELECT DISTINCT date_trunc('month', visit_date)::date "
                     "FROM visits"),
        "did": col("SELECT id FROM doctors"),
    }


def params_for(q, samples, rng):

    if q.pick == "":
        return {}
    if q.pick == "pid":
        return {"pid": rng.choice(samples["pid"])}
    if q.pick == "bid":
        return {"bid": rng.choice(samples["bid"])}
    if q.pick == "nid":
        return {"nid": rng.choice(samples["nid"])}
    if q.pick == "phone":
        return {"phone": f"%{rng.choice(samples['phone'])}%"}
    if q.pick == "name":
        return {"name": f"%{rng.choice(samples['name'])[:4]}%"}
    if q.pick == "day":
        return {"day": rng.choice(samples["day"])}
    if q.pick == "month":
        return {"month": rng.choice(samples["month"])}
    if q.pick == "did_day":
        return {"did": rng.choice(samples["did"]),
                "day": rng.choice(samples["day"])}
    raise ValueError(q.pick)


def seq_scans(plan, minimum_rows):
    """Names of big tables read completely, from an EXPLAIN (FORMAT JSON)."""

    found = set()

    def walk(node):
        if node.get("Node Type") == "Seq Scan" and \
                node.get("Plan Rows", 0) * 1 >= 0:
            rows = node.get("Actual Rows", 0) * max(
                1, node.get("Actual Loops", 1))
            if node.get("Rows Removed by Filter", 0) + rows >= minimum_rows:
                found.add(node.get("Relation Name"))
        for child in node.get("Plans", []):
            walk(child)

    walk(plan[0]["Plan"])
    return sorted(found)


def run_loadtest(engine, runs=20, seed=1):

    rng = random.Random(seed)
    results = []

    with engine.connect() as conn:

        sizes = {t: conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
                 for t in ("patients", "visits", "billing", "billing_items",
                           "payments", "appointments")}

        if not sizes["patients"]:
            raise SystemExit("The database is empty. Run the generator first.")

        samples = sample_values(conn, rng)

        for q in QUERIES:
            times, rows = [], 0

            for _ in range(runs):
                params = params_for(q, samples, rng)
                started = time.perf_counter()
                fetched = conn.execute(text(q.sql), params).fetchall()
                times.append((time.perf_counter() - started) * 1000)
                rows = max(rows, len(fetched))

            times.sort()
            plan = conn.execute(
                text("EXPLAIN (ANALYZE, FORMAT JSON) " + q.sql),
                params_for(q, samples, rng)
            ).scalar()

            results.append({
                "query": q.name, "note": q.note,
                "median_ms": round(statistics.median(times), 2),
                "p95_ms": round(times[int(len(times) * 0.95) - 1], 2),
                "rows": rows,
                "seq_scans": seq_scans(plan, BIG_TABLE_ROWS),
            })

    return sizes, results


def to_markdown(sizes, results):

    lines = [
        "# Query load test", "",
        f"Generated {datetime.now():%Y-%m-%d %H:%M}", "",
        "Rows: " + ", ".join(f"{k} {v:,}" for k, v in sizes.items()), "",
        "| Query | Median ms | p95 ms | Rows returned | Reads whole table |",
        "|---|---:|---:|---:|---|",
    ]

    for r in results:
        lines.append(
            f"| {r['query']} | {r['median_ms']} | {r['p95_ms']} | "
            f"{r['rows']:,} | {', '.join(r['seq_scans']) or '-'} |")

    return "\n".join(lines) + "\n"


def main(argv=None):

    parser = argparse.ArgumentParser(description="Query load test.")
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--markdown")
    parser.add_argument("--json")
    parser.add_argument("--url")
    args = parser.parse_args(argv)

    sizes, results = run_loadtest(get_engine(args.url), args.runs, args.seed)

    print("Rows:", ", ".join(f"{k} {v:,}" for k, v in sizes.items()))
    print(f"{'query':<46}{'median':>9}{'p95':>9}{'rows':>10}  full scan")

    for r in results:
        print(f"{r['query']:<46}{r['median_ms']:>8.1f}ms{r['p95_ms']:>7.1f}ms"
              f"{r['rows']:>10,}  {', '.join(r['seq_scans']) or '-'}")

    if args.markdown:
        with open(args.markdown, "w", encoding="utf-8") as f:
            f.write(to_markdown(sizes, results))

    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"sizes": sizes, "results": results}, f, indent=2)

    return 0


if __name__ == "__main__":
    sys.exit(main())
