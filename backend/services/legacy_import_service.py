"""
Import of the old system's history (eye_center.db, SQLite).

* The old file is opened READ ONLY and never changed.
* "Preview" runs the whole import for real inside a transaction and then
  rolls it back, so the numbers and problems shown are exactly what the
  real import would do and nothing is written.
* Importing the same file again adds nothing twice (legacy_import_map).
* One bad record never stops the rest: it is listed in the report.

What is imported
  patients      the patient list (same national ID = same patient)
  doctors       names only (percentages and balances are not carried over)
  prices        the service price list and the contract names
  visits        each old case becomes a visit with an invoice (the
                procedures as lines) and its payments, with the OLD dates

Old cash payments are marked as already handed over to the safe, so they
do not show up in today's drawer.

Not imported (reported with their row counts): users, treasury ledger,
expenses, stock, purchases, suppliers, employees, attendance, salaries,
doctor payouts / fees / adjustments, claims, patient files.
"""

import os
import re
import sqlite3
from datetime import datetime
from decimal import Decimal


from backend.models.billing import Billing
from backend.models.billing_item import BillingItem
from backend.models.contracts import Contract
from backend.models.doctor import Doctor
from backend.models.doctor_finance import Handover
from backend.models.legacy import LegacyMap
from backend.models.patient import Patient
from backend.models.payment import Payment
from backend.models.service_price import ServicePrice
from backend.models.visit import Visit
from backend.security.authorization import requires
from backend.security.session import get_current_user
from backend.services import payment_service
from backend.services.audit_service import log_action
from backend.services.patient_service import (
    find_patient_by_national_id,
    normalize_national_id,
    parse_national_id,
)

PARTS = ("patients", "doctors", "prices", "visits")

PART_NAMES = {
    "patients": "Patients",
    "doctors": "Doctors (names)",
    "prices": "Price list and contracts",
    "visits": "Visits, invoices and payments",
}

EYE = {"R": "Right eye", "L": "Left eye", "B": "Both eyes"}

METHOD = {"cash": "Cash", "transfer": "Bank transfer", "credit": "Card"}

NOT_IMPORTED = (
    ("users", "Staff accounts (create them again in Users)"),
    ("ledger", "Treasury ledger"),
    ("expenses", "Expenses"),
    ("employees", "Employees"),
    ("attendance", "Staff attendance"),
    ("salary_payments", "Salary payments"),
    ("handovers", "Drawer handovers"),
    ("doctor_payouts", "Doctor payouts"),
    ("doctor_fees", "Doctor package fees"),
    ("doctor_adjustments", "Doctor adjustments"),
    ("claims", "Claims"),
    ("patient_files", "Patient files (copy the uploads folder separately)"),
    ("items", "Stock items"),
    ("stock_moves", "Stock movements"),
    ("purchases", "Purchases"),
    ("suppliers", "Suppliers"),
)


class LegacyImportError(Exception):
    pass


# ======================================================================
# The old file
# ======================================================================

class _Old:

    """The old file (read only) and the names of its tables."""

    def __init__(self, conn, tables):
        self.conn = conn
        self.tables = tables

    def execute(self, *args):
        return self.conn.execute(*args)

    def close(self):
        self.conn.close()


def open_old(path):

    if not path or not os.path.isfile(path):
        raise LegacyImportError("Choose the old eye_center.db file.")

    try:
        # read only; immutable also stops SQLite creating journal files
        uri = "file:" + path.replace("\\", "/").replace("?", "%3f") \
            + "?mode=ro&immutable=1"
        conn = sqlite3.connect(uri, uri=True, timeout=10)
        conn.row_factory = sqlite3.Row

        tables = {
            row[0] for row in
            conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    except sqlite3.Error as error:
        raise LegacyImportError(f"This is not a readable database: {error}")

    if not {"patients", "cases", "procedures", "payments"} <= tables:
        conn.close()
        raise LegacyImportError(
            "This does not look like the old Eye Center database "
            "(patients, cases, procedures or payments are missing).")

    return _Old(conn, tables)


def _rows(conn, table, order="id"):

    if table not in conn.tables:
        return []

    columns = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}

    sql = f"SELECT * FROM {table}"

    if order in columns:
        sql += f" ORDER BY {order}"

    return [dict(r) for r in conn.execute(sql)]


def _count(conn, table):

    if table not in conn.tables:
        return 0

    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


@requires("import.legacy")
def inspect_file(path):

    """Row counts of the old file, for the first screen."""

    conn = open_old(path)

    try:
        counts = {t: _count(conn, t) for t in (
            "patients", "doctors", "services", "contracts", "cases",
            "procedures", "payments")}

        left_out = [
            (label, _count(conn, table)) for table, label in NOT_IMPORTED
            if _count(conn, table)
        ]
    finally:
        conn.close()

    return {"counts": counts, "left_out": left_out}


# ======================================================================
# Small helpers
# ======================================================================

def _text(value):

    return str(value if value is not None else "").strip()


def split_name(value):

    """'شحاته حسين عمر --' -> ('شحاته', 'حسين عمر')"""

    words = [w for w in _text(value).split(" ") if w.strip("-–—")]

    if not words:
        return "", ""

    return words[0], " ".join(words[1:])


def _parse_dt(value):

    """'2026-10-20 10:30' / '2026-10-20' / '20/10/2026' -> datetime or None."""

    text = _text(value)

    if not text:
        return None

    match = re.match(
        r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[ T](\d{1,2}):(\d{2}))?", text)

    if match:
        y, m, d, hh, mm = match.groups()
    else:
        match = re.match(
            r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})(?:[ T](\d{1,2}):(\d{2}))?",
            text)
        if not match:
            return None
        d, m, y, hh, mm = match.groups()

    try:
        return datetime(int(y), int(m), int(d), int(hh or 12), int(mm or 0))
    except ValueError:
        return None


def _money(value):

    try:
        return Decimal(str(value or 0)).quantize(Decimal("0.01"))
    except Exception:
        return Decimal("0.00")


def _set_when(obj, when, *names):

    """Gives a record its OLD date, in whichever date column it has."""

    if not when:
        return

    for name in names:
        if hasattr(type(obj), name):
            setattr(obj, name, when)
            return


def _mapped(db, kind):

    return {
        row.old_id: row.new_id
        for row in db.query(LegacyMap).filter(LegacyMap.kind == kind)
    }


def _remember(db, kind, old_id, new_id):

    db.add(LegacyMap(kind=kind, old_id=old_id, new_id=new_id))


class _Report:

    def __init__(self):
        self.counts = {}
        self.issues = []

    def count(self, key, amount=1):
        self.counts[key] = self.counts.get(key, 0) + amount

    def issue(self, kind, ref, text):
        self.issues.append({"kind": kind, "ref": str(ref), "text": text})

    def as_dict(self):
        return {"counts": self.counts, "issues": self.issues}


def _next_number(db, model_column, lock_name):

    """First free number after the highest one, counted once; the caller
    adds one for every record."""

    from backend.database.concurrency import lock

    lock(db, lock_name)

    highest = 0

    for (number,) in db.query(model_column).all():
        digits = "".join(ch for ch in (number or "") if ch.isdigit())
        if digits:
            highest = max(highest, int(digits))

    return highest


# ======================================================================
# The parts
# ======================================================================

def _import_patients(db, conn, report, progress):

    known = _mapped(db, "patient")

    for old in _rows(conn, "patients"):

        if old["id"] in known:
            report.count("patients_before")
            continue

        ref = f"{old.get('name')} / {old.get('national_id')}"

        try:
            with db.begin_nested():

                number = normalize_national_id(old.get("national_id"))

                patient = find_patient_by_national_id(db, number) \
                    if number else None

                if patient is not None:
                    _remember(db, "patient", old["id"], patient.id)
                    report.count("patients_matched")
                    continue

                first, last = split_name(old.get("name"))
                decoded = parse_national_id(number)

                gender = {"M": "Male", "F": "Female"}.get(
                    _text(old.get("gender")).upper()
                ) or (decoded["gender"] if decoded else None)

                patient = Patient(
                    patient_code="",
                    first_name=first or "Unknown",
                    last_name=last or "",
                    phone=re.sub(r"[^\d+]", "", _text(old.get("phone"))),
                    national_id=number,
                    gender=gender,
                    date_of_birth=decoded["date_of_birth"] if decoded else None,
                    notes=_text(old.get("notes")) or None,
                )

                _set_when(patient, _parse_dt(old.get("created_at")),
                          "created_at")

                db.add(patient)
                db.flush()

                patient.patient_code = f"P{patient.id:06d}"

                _remember(db, "patient", old["id"], patient.id)
                report.count("patients_new")

                if not decoded:
                    report.issue(
                        "patient", ref,
                        "The national ID is not a valid 14-digit Egyptian "
                        "ID (no date of birth)")

        except Exception as error:
            report.issue("patient", ref, str(error))

    progress("Patients done")


def _import_doctors(db, conn, report, progress):

    from backend.services.doctor_service import generate_doctor_code

    known = _mapped(db, "doctor")

    have = {
        f"{d.first_name} {d.last_name or ''}".strip().lower(): d
        for d in db.query(Doctor)
    }

    for old in _rows(conn, "doctors"):

        if old["id"] in known:
            continue

        name = " ".join(_text(old.get("name")).split())

        try:
            with db.begin_nested():

                doctor = have.get(name.lower())

                if doctor is None:

                    first, last = split_name(name)

                    doctor = Doctor(
                        doctor_code=generate_doctor_code(db),
                        first_name=first or name or "Doctor",
                        last_name=last or "-",
                        specialty="",
                        phone="",
                        email="",
                    )

                    if hasattr(Doctor, "active"):
                        doctor.active = bool(old.get("active", 1))

                    db.add(doctor)
                    db.flush()

                    have[name.lower()] = doctor
                    report.count("doctors_new")
                else:
                    report.count("doctors_matched")

                _remember(db, "doctor", old["id"], doctor.id)

        except Exception as error:
            report.issue("doctor", name, str(error))

    progress("Doctors done")


def _import_prices(db, conn, report, progress):

    known = _mapped(db, "service")

    have = {s.name: s for s in db.query(ServicePrice)}

    for old in _rows(conn, "services"):

        if old["id"] in known:
            continue

        name = _text(old.get("name"))

        try:
            with db.begin_nested():

                price = have.get(name)

                if price is None:
                    price = ServicePrice(
                        name=name, category=_text(old.get("category")) or None,
                        price=_money(old.get("price")),
                        is_active=bool(old.get("active", 1)))
                    db.add(price)
                    db.flush()
                    have[name] = price
                    report.count("prices_new")
                else:
                    report.count("prices_matched")

                _remember(db, "service", old["id"], price.id)

        except Exception as error:
            report.issue("price", name, str(error))

    contracts = {c.name: c for c in db.query(Contract)}

    for old in _rows(conn, "contracts"):

        name = _text(old.get("name"))

        if not name or name in contracts:
            continue

        try:
            with db.begin_nested():
                contract = Contract(name=name, active=True)
                db.add(contract)
                db.flush()
                contracts[name] = contract
                report.count("contracts_new")
        except Exception as error:
            report.issue("contract", name, str(error))

    progress("Price list done")


def _import_visits(db, conn, report, progress, cancel):

    patients = _mapped(db, "patient")
    done = _mapped(db, "case")

    services = {r["id"]: r for r in _rows(conn, "services")}
    doctors = {r["id"]: r for r in _rows(conn, "doctors")}
    contracts = {r["id"]: r["name"] for r in _rows(conn, "contracts")}

    procedures, payments = {}, {}

    for row in _rows(conn, "procedures"):
        procedures.setdefault(row["case_id"], []).append(row)

    for row in _rows(conn, "payments"):
        payments.setdefault(row["case_id"], []).append(row)

    invoice_no = _next_number(db, Billing.invoice_number, "invoice_number")
    receipt_no = _next_number(db, Payment.receipt_number, "receipt_number")

    marker = None

    cases = _rows(conn, "cases")

    for index, old in enumerate(cases, start=1):

        if cancel and cancel():
            raise LegacyImportError("Stopped.")

        if old["id"] in done:
            report.count("visits_before")
            continue

        patient_id = patients.get(old["patient_id"])

        ref = f"case {old.get('code') or old['id']}"

        if patient_id is None:
            report.issue("visit", ref, "Its patient was not imported; skipped.")
            continue

        lines = procedures.get(old["id"], [])
        paid_rows = payments.get(old["id"], [])

        try:
            with db.begin_nested():

                when = _parse_dt(old.get("created_at"))

                names = []
                total = Decimal("0.00")
                items = []

                for line in lines:

                    service = services.get(line.get("service_id"), {})
                    label = _text(service.get("name")) or "Service"

                    eye = EYE.get(_text(line.get("eye")).upper())

                    description = f"{label} - {eye}" if eye else label

                    price = _money(line.get("price"))

                    items.append((description, price, line))
                    names.append(label)
                    total += price

                contract = contracts.get(old.get("contract_id"))

                notes = [f"Imported from the old system ({ref})"]

                if EYE.get(_text(old.get("eye")).upper()):
                    notes.append(EYE[_text(old["eye"]).upper()])

                if contract:
                    notes.append(f"Contract: {contract}")

                doctor_names = sorted({
                    _text(doctors.get(l.get("doctor_id"), {}).get("name"))
                    for l in lines if l.get("doctor_id")
                } - {""})

                if doctor_names:
                    notes.append("Doctor: " + ", ".join(doctor_names))

                if _text(old.get("notes")):
                    notes.append(_text(old["notes"]))

                visit = Visit(
                    patient_id=patient_id, complaint="", diagnosis="",
                    treatment=", ".join(dict.fromkeys(names)),
                    notes="\n".join(notes))

                _set_when(visit, when, "visit_date", "created_at")

                db.add(visit)
                db.flush()

                invoice_no += 1

                invoice = Billing(
                    patient_id=patient_id, visit_id=visit.id,
                    invoice_number=f"INV-{invoice_no:06d}")

                _set_when(invoice, when, "created_at")

                db.add(invoice)
                db.flush()

                for description, price, line in items:
                    db.add(BillingItem(
                        billing_id=invoice.id, description=description,
                        quantity=1, unit_price=price, total_price=price))

                invoice.total_amount = total

                db.flush()

                for pay in paid_rows:

                    amount = _money(pay.get("amount"))

                    if amount == 0:
                        continue

                    method = METHOD.get(_text(pay.get("method")).lower(), "Cash")

                    receipt_no += 1

                    payment = Payment(
                        billing_id=invoice.id,
                        receipt_number=f"RCT-{receipt_no:06d}",
                        amount=amount, method=method,
                        received_by="old system",
                        note=(_text(pay.get("note")) or "Old system")[:200])

                    _set_when(payment, _parse_dt(pay.get("date")) or when,
                              "paid_at")

                    if method == "Cash":
                        if marker is None:
                            marker = _handover_marker(db)
                        payment.handover_id = marker

                    db.add(payment)

                    report.count("payments_new")

                db.flush()

                payment_service.recalculate_invoice(db, invoice)

                _remember(db, "case", old["id"], visit.id)

                report.count("visits_new")
                report.count("invoice_total", total)

                if total == 0:
                    report.count("visits_without_lines")

        except Exception as error:
            report.issue("visit", ref, str(error))

        if index % 200 == 0:
            progress(f"Visits: {index} of {len(cases)}")

    progress("Visits done")


def _handover_marker(db):

    """One 'handover' that old cash payments belong to, so they are not
    counted as cash sitting in today's drawer."""

    existing = db.query(Handover).filter(
        Handover.note == "Imported from the old system").first()

    if existing:
        return existing.id

    user = get_current_user()

    handover = Handover(
        username=getattr(user, "username", "import"),
        full_name="Old system import", collected=0, doctors_paid=0, net=0,
        note="Imported from the old system")

    db.add(handover)
    db.flush()

    return handover.id


# ======================================================================
# Entry point
# ======================================================================

@requires("import.legacy")
def run_import(db, path, parts, commit=False, progress=None, cancel=None):

    """
    parts: some of PARTS. commit=False is the preview (everything is done
    and then rolled back). Returns {"counts", "issues", "saved"}.
    """

    progress = progress or (lambda text: None)

    parts = [p for p in PARTS if p in set(parts)]

    if not parts:
        raise LegacyImportError("Tick at least one thing to import.")

    # visits need the patients
    if "visits" in parts and "patients" not in parts:
        parts.insert(0, "patients")

    conn = open_old(path)
    report = _Report()

    try:
        try:
            if "patients" in parts:
                _import_patients(db, conn, report, progress)

            if "doctors" in parts:
                _import_doctors(db, conn, report, progress)

            if "prices" in parts:
                _import_prices(db, conn, report, progress)

            if "visits" in parts:
                _import_visits(db, conn, report, progress, cancel)

            if commit:
                log_action(
                    db, "LEGACY_IMPORT", "import", None,
                    f"{os.path.basename(path)}: "
                    + ", ".join(f"{k}={v}" for k, v in
                                sorted(report.counts.items())
                                if k != "invoice_total"))
                db.commit()
            else:
                db.rollback()

        except Exception:
            db.rollback()
            raise

    finally:
        conn.close()

    result = report.as_dict()
    result["saved"] = bool(commit)
    result["parts"] = parts
    result["invoice_total"] = report.counts.pop("invoice_total", Decimal("0"))
    result["counts"] = report.counts

    return result
