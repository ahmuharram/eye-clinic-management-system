"""
Data-quality checks.

    python -m data_engineering.quality
    python -m data_engineering.quality --markdown report.md --strict

Each check is one SQL query that returns the ids of the bad rows. The report
shows how many there are and a few example ids. It never prints names,
phone numbers or national ids, so the report is safe to share.

Severity
    error    the data is wrong (money that does not add up, impossible dates)
    warning  suspicious, a person should look at it
    info     nothing is broken, but worth knowing

Exit code with --strict: 1 when any error was found, otherwise 0.
"""

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text

from data_engineering._common import get_engine


@dataclass(frozen=True)
class Check:
    name: str
    severity: str
    table: str
    description: str
    sql: str          # must return one column named id


CHECKS = [
    Check(
        "duplicate_national_id", "error", "patients",
        "Two or more patients share the same national id.",
        """
        SELECT id FROM patients
        WHERE national_id IS NOT NULL AND national_id <> ''
          AND national_id IN (
              SELECT national_id FROM patients
              WHERE national_id IS NOT NULL AND national_id <> ''
              GROUP BY national_id HAVING COUNT(*) > 1)
        """,
    ),
    Check(
        "dob_in_future", "error", "patients",
        "Date of birth is in the future.",
        "SELECT id FROM patients WHERE date_of_birth > CURRENT_DATE",
    ),
    Check(
        "visit_before_birth", "error", "visits",
        "A visit is dated before the patient was born.",
        """
        SELECT v.id FROM visits v JOIN patients p ON p.id = v.patient_id
        WHERE p.date_of_birth IS NOT NULL
          AND v.visit_date::date < p.date_of_birth
        """,
    ),
    Check(
        "invoice_paid_mismatch", "error", "billing",
        "paid_amount differs from the sum of the payments (refunds count "
        "as negative money).",
        """
        SELECT b.id FROM billing b
        LEFT JOIN (SELECT billing_id, SUM(amount) AS s FROM payments
                   GROUP BY billing_id) p ON p.billing_id = b.id
        WHERE ROUND(COALESCE(b.paid_amount, 0), 2)
              <> ROUND(COALESCE(p.s, 0), 2)
        """,
    ),
    Check(
        "invoice_total_mismatch", "error", "billing",
        "total_amount differs from the sum of the invoice lines.",
        """
        SELECT b.id FROM billing b
        JOIN (SELECT billing_id, SUM(total_price) AS s FROM billing_items
              GROUP BY billing_id) i ON i.billing_id = b.id
        WHERE ROUND(COALESCE(b.total_amount, 0), 2) <> ROUND(i.s, 2)
        """,
    ),
    Check(
        "invoice_negative_total", "error", "billing",
        "Invoice total is negative.",
        "SELECT id FROM billing WHERE total_amount < 0",
    ),
    Check(
        "invoice_patient_differs_from_visit", "error", "billing",
        "The invoice belongs to a different patient than its visit.",
        """
        SELECT b.id FROM billing b JOIN visits v ON v.id = b.visit_id
        WHERE b.patient_id IS DISTINCT FROM v.patient_id
        """,
    ),
    Check(
        "line_total_mismatch", "warning", "billing_items",
        "quantity x unit_price differs from the line total.",
        """
        SELECT id FROM billing_items
        WHERE quantity IS NOT NULL AND unit_price IS NOT NULL
          AND ROUND(quantity * unit_price, 2) <> ROUND(total_price, 2)
        """,
    ),
    Check(
        "status_inconsistent", "warning", "billing",
        "Status Paid / Partial / Unpaid does not match the amounts.",
        """
        SELECT id FROM billing
        WHERE payment_status IN ('Paid', 'Partial', 'Unpaid')
          AND payment_status <> CASE
              WHEN total_amount > 0 AND paid_amount >= total_amount THEN 'Paid'
              WHEN paid_amount > 0 THEN 'Partial'
              ELSE 'Unpaid' END
        """,
    ),
    Check(
        "invoice_overpaid", "warning", "billing",
        "More money was received than the invoice total.",
        "SELECT id FROM billing WHERE paid_amount > total_amount",
    ),
    Check(
        "payment_before_invoice", "warning", "payments",
        "A payment is dated more than a day before its invoice.",
        """
        SELECT p.id FROM payments p JOIN billing b ON b.id = p.billing_id
        WHERE p.paid_at < b.created_at - INTERVAL '1 day'
        """,
    ),
    Check(
        "follow_up_before_visit", "warning", "visits",
        "The follow-up date is before the visit itself.",
        "SELECT id FROM visits WHERE follow_up_date < visit_date::date",
    ),
    Check(
        "iop_out_of_range", "warning", "visits",
        "Eye pressure outside 3 - 70 mmHg (probably a typing error).",
        """
        SELECT id FROM visits
        WHERE iop_od NOT BETWEEN 3 AND 70 OR iop_os NOT BETWEEN 3 AND 70
        """,
    ),
    Check(
        "bad_national_id_format", "warning", "patients",
        "National id is not 14 digits.",
        """
        SELECT id FROM patients
        WHERE national_id IS NOT NULL AND national_id <> ''
          AND national_id !~ '^[0-9]{14}$'
        """,
    ),
    Check(
        "national_id_dob_mismatch", "warning", "patients",
        "The birth date inside the national id differs from date_of_birth.",
        """
        SELECT id FROM patients
        WHERE national_id ~ '^[23][0-9]{13}$' AND date_of_birth IS NOT NULL
          AND (CASE WHEN LEFT(national_id, 1) = '2' THEN '19' ELSE '20' END
               || SUBSTRING(national_id FROM 2 FOR 6))
              <> TO_CHAR(date_of_birth, 'YYYYMMDD')
        """,
    ),
    Check(
        "bad_phone", "warning", "patients",
        "Phone is not an Egyptian mobile number (01[0125] + 8 digits).",
        "SELECT id FROM patients WHERE phone !~ '^01[0125][0-9]{8}$'",
    ),
    Check(
        "invoice_without_patient", "warning", "billing",
        "Invoice has no patient.",
        "SELECT id FROM billing WHERE patient_id IS NULL",
    ),
    Check(
        "visit_without_doctor", "info", "visits",
        "Visit has no doctor (the doctor may have been deleted).",
        "SELECT id FROM visits WHERE doctor_id IS NULL",
    ),
    Check(
        "visit_without_invoice", "info", "visits",
        "Visit older than 2 days with no invoice.",
        """
        SELECT v.id FROM visits v
        WHERE v.visit_date < NOW() - INTERVAL '2 days'
          AND NOT EXISTS (SELECT 1 FROM billing b WHERE b.visit_id = v.id)
        """,
    ),
]


def run_checks(engine, checks=None, sample=5):
    """Run the checks. Returns a list of result dicts."""

    results = []

    with engine.connect() as conn:
        for check in (checks or CHECKS):
            ids = [r[0] for r in conn.execute(text(
                f"SELECT id FROM ({check.sql}) AS bad ORDER BY id"
            ))]
            results.append({
                "name": check.name, "severity": check.severity,
                "table": check.table, "description": check.description,
                "count": len(ids), "sample_ids": ids[:sample],
                "ids": ids,
            })

    return results


def table_sizes(engine):

    names = ("patients", "visits", "billing", "billing_items", "payments")

    with engine.connect() as conn:
        return {
            n: conn.execute(text(f"SELECT COUNT(*) FROM {n}")).scalar()
            for n in names
        }


def to_markdown(results, sizes):

    lines = [
        "# Data quality report",
        "",
        f"Generated {datetime.now():%Y-%m-%d %H:%M}",
        "",
        "Rows checked: " + ", ".join(f"{k} {v:,}" for k, v in sizes.items()),
        "",
        "| Check | Severity | Table | Bad rows | Example ids |",
        "|---|---|---|---:|---|",
    ]

    for r in results:
        lines.append(
            f"| {r['name']} | {r['severity']} | {r['table']} | "
            f"{r['count']:,} | {', '.join(map(str, r['sample_ids'])) or '-'} |"
        )

    errors = sum(1 for r in results if r["severity"] == "error" and r["count"])
    warnings = sum(1 for r in results
                   if r["severity"] == "warning" and r["count"])

    lines += ["", f"**{errors} checks with errors, {warnings} with warnings.**",
              "", "## What each check means", ""]

    for r in results:
        lines.append(f"- `{r['name']}` ({r['severity']}): {r['description']}")

    return "\n".join(lines) + "\n"


def print_report(results):

    marks = {"error": "ERROR  ", "warning": "WARNING", "info": "INFO   "}

    for r in results:
        flag = marks[r["severity"]] if r["count"] else "ok     "
        ids = ""
        if r["count"]:
            ids = "  e.g. " + ", ".join(map(str, r["sample_ids"]))
        print(f"{flag} {r['name']:<38}{r['count']:>8,}{ids}")


def main(argv=None):

    parser = argparse.ArgumentParser(description="Run data-quality checks.")
    parser.add_argument("--url")
    parser.add_argument("--markdown", help="write a Markdown report here")
    parser.add_argument("--json", help="write the results as JSON here")
    parser.add_argument("--strict", action="store_true",
                        help="exit code 1 if any error-level check fails")
    args = parser.parse_args(argv)

    engine = get_engine(args.url)
    results = run_checks(engine)
    sizes = table_sizes(engine)

    print_report(results)

    if args.markdown:
        with open(args.markdown, "w", encoding="utf-8") as f:
            f.write(to_markdown(results, sizes))
        print(f"\nReport written to {args.markdown}")

    if args.json:
        slim = [{k: v for k, v in r.items() if k != "ids"} for r in results]
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"sizes": sizes, "results": slim}, f, indent=2)

    failed = any(r["severity"] == "error" and r["count"] for r in results)

    return 1 if (args.strict and failed) else 0


if __name__ == "__main__":
    sys.exit(main())
