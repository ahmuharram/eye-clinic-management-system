import sqlite3
from decimal import Decimal

import pytest

from backend.models.billing import Billing
from backend.models.billing_item import BillingItem
from backend.models.contracts import Contract
from backend.models.doctor import Doctor
from backend.models.legacy import LegacyMap
from backend.models.patient import Patient
from backend.models.payment import Payment
from backend.models.service_price import ServicePrice
from backend.models.visit import Visit
from backend.services import legacy_import_service as li

SCHEMA = """
CREATE TABLE users(id INTEGER PRIMARY KEY, username TEXT, password_hash TEXT, full_name TEXT, role TEXT, active INTEGER);
CREATE TABLE contracts(id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE doctors(id INTEGER PRIMARY KEY, name TEXT NOT NULL, share_pct REAL DEFAULT 0, active INTEGER DEFAULT 1);
CREATE TABLE services(id INTEGER PRIMARY KEY, name TEXT, category TEXT, price REAL, active INTEGER DEFAULT 1);
CREATE TABLE patients(id INTEGER PRIMARY KEY, name TEXT, gender TEXT, national_id TEXT UNIQUE, phone TEXT, notes TEXT, created_at TEXT);
CREATE TABLE cases(id INTEGER PRIMARY KEY, code TEXT, patient_id INTEGER, eye TEXT, contract_id INTEGER, claim_id INTEGER,
                   created_at TEXT, created_by INTEGER, notes TEXT, kind TEXT, doctor_id INTEGER);
CREATE TABLE procedures(id INTEGER PRIMARY KEY, case_id INTEGER, service_id INTEGER, eye TEXT, doctor_id INTEGER, price REAL,
                        pay_method TEXT, date TEXT, notes TEXT, created_by INTEGER, payer TEXT);
CREATE TABLE payments(id INTEGER PRIMARY KEY, case_id INTEGER, claim_id INTEGER, amount REAL, method TEXT, date TEXT, note TEXT,
                      created_by INTEGER, handover_id INTEGER);
CREATE TABLE ledger(id INTEGER PRIMARY KEY, x TEXT);
CREATE TABLE expenses(id INTEGER PRIMARY KEY, x TEXT);
"""


@pytest.fixture()
def old(tmp_path):
    path = tmp_path / "eye_center.db"
    c = sqlite3.connect(path)
    c.executescript(SCHEMA)
    c.executemany("INSERT INTO contracts(id,name) VALUES(?,?)", [(1, "شركة الأمل"), (2, "التأمين الصحي")])
    c.executemany("INSERT INTO doctors(id,name,share_pct,active) VALUES(?,?,?,?)",
                  [(1, "هاني سعيد محمد", 40, 1), (2, "منى فؤاد", 30, 0)])
    c.executemany("INSERT INTO services(id,name,category,price,active) VALUES(?,?,?,?,?)",
                  [(1, "كشف", "كشف", 200, 1), (2, "حقن داخل العين", "إجراء", 3000, 1)])
    c.executemany("INSERT INTO patients VALUES(?,?,?,?,?,?,?)", [
        (1, "سارة علي حسن", "F", "29805140112345", "01011111111", "ملاحظة", "2025-03-01 10:00"),
        (2, "عمر نبيل", "M", "30001010112341", "01022222222", "", "2025-04-02 11:30"),
        (3, "رقم غريب", "M", "A1234567", "01033333333", "", "2025-05-02 09:00"),
    ])
    c.executemany("INSERT INTO cases(id,code,patient_id,eye,contract_id,created_at,notes) VALUES(?,?,?,?,?,?,?)", [
        (1, "C-0001", 1, "R", None, "2025-03-01 10:05", ""),
        (2, "C-0002", 1, "B", 1, "2025-06-10 12:00", "متابعة"),
        (3, "C-0003", 2, "L", None, "2025-07-01 09:30", ""),
        (4, "C-0004", 99, "L", None, "2025-07-01 09:30", ""),         # patient missing
    ])
    c.executemany("INSERT INTO procedures(id,case_id,service_id,eye,doctor_id,price,pay_method,date) VALUES(?,?,?,?,?,?,?,?)", [
        (1, 1, 1, "R", 1, 200, "cash", "2025-03-01"),
        (2, 2, 2, "B", 1, 3000, "credit", "2025-06-10"),
        (3, 2, 1, "B", 2, 200, "cash", "2025-06-10"),
        (4, 3, 1, "L", 1, 200, "transfer", "2025-07-01"),
    ])
    c.executemany("INSERT INTO payments(id,case_id,amount,method,date,note) VALUES(?,?,?,?,?,?)", [
        (1, 1, 200, "cash", "2025-03-01", ""),
        (2, 2, 200, "cash", "2025-06-10", "كشف"),
        (3, 3, 200, "transfer", "2025-07-01", ""),
    ])
    c.executemany("INSERT INTO ledger VALUES(?,?)", [(1, "a"), (2, "b")])
    c.execute("INSERT INTO users VALUES(1,'admin','x','مدير','admin',1)")
    c.commit()
    c.close()
    return str(path)


ALL = list(li.PARTS)


def _real_savepoints_only(db):
    # SQLite's driver commits at a SAVEPOINT, so "rolled back" cannot be
    # shown there; PostgreSQL (what the clinic runs) does it properly.
    if db.get_bind().dialect.name == "sqlite":
        pytest.skip("rollback check needs PostgreSQL")


def test_preview_changes_nothing_but_reports_everything(db, login_as, old):
    login_as("Administrator")

    result = li.run_import(db, old, ALL, commit=False)

    assert not result["saved"]
    c = result["counts"]
    assert c["patients_new"] >= 3 and c["visits_new"] == 3 and c["payments_new"] == 3
    _real_savepoints_only(db)
    assert db.query(Patient).count() == 0 and db.query(Billing).count() == 0
    assert db.query(LegacyMap).count() == 0


def test_real_import_creates_history_with_old_dates(db, login_as, old):
    login_as("Administrator")

    result = li.run_import(db, old, ALL, commit=True)
    assert result["saved"]

    sara = db.query(Patient).filter(Patient.national_id == "29805140112345").one()
    assert (sara.first_name, sara.last_name) == ("سارة", "علي حسن")
    assert sara.gender == "Female" and str(sara.date_of_birth) == "1998-05-14"
    assert sara.patient_code == f"P{sara.id:06d}"

    assert db.query(Doctor).count() == 2
    assert {d.first_name for d in db.query(Doctor)} == {"هاني", "منى"}
    assert db.query(ServicePrice).count() == 2 and db.query(Contract).count() == 2

    invoices = db.query(Billing).filter(Billing.patient_id == sara.id).order_by(Billing.id).all()
    assert len(invoices) == 2
    first, second = invoices

    assert first.total_amount == Decimal("200.00") and first.payment_status == "Paid"
    assert first.created_at.year == 2025 and first.created_at.month == 3

    assert second.total_amount == Decimal("3200.00")
    assert second.paid_amount == Decimal("200.00") and second.payment_status == "Partial"
    items = db.query(BillingItem).filter(BillingItem.billing_id == second.id).all()
    assert sorted(i.description for i in items) == ["حقن داخل العين - Both eyes", "كشف - Both eyes"]

    pay = db.query(Payment).filter(Payment.billing_id == first.id).one()
    assert pay.paid_at.year == 2025 and pay.receipt_number.startswith("RCT-")
    assert pay.method == "Cash" and pay.handover_id is not None          # not in today's drawer
    bank = db.query(Payment).filter(Payment.method == "Bank transfer").one()
    assert bank.handover_id is None

    visit = db.get(Visit, second.visit_id)
    assert "Contract: شركة الأمل" in visit.notes and "Doctor: " in visit.notes
    assert visit.visit_date.month == 6

    # the case of a missing patient is reported, not imported
    assert any(i["kind"] == "visit" and "C-0004" in i["ref"] for i in result["issues"])

    numbers = [b.invoice_number for b in db.query(Billing)]
    assert len(numbers) == len(set(numbers))


def test_importing_twice_adds_nothing(db, login_as, old):
    login_as("Administrator")
    li.run_import(db, old, ALL, commit=True)

    counts = {m: db.query(m).count() for m in
              (Patient, Billing, Payment, Visit, Doctor, ServicePrice, Contract)}

    again = li.run_import(db, old, ALL, commit=True)

    assert counts == {m: db.query(m).count() for m in counts}
    assert again["counts"].get("visits_new", 0) == 0
    assert again["counts"].get("patients_new", 0) == 0


def test_existing_patient_is_reused(db, login_as, old):
    login_as("Administrator")
    mine = Patient(patient_code="P000001", first_name="Sara", last_name="Ali", phone="0100",
                   national_id="29805140112345")
    db.add(mine)
    db.commit()

    result = li.run_import(db, old, ["patients", "visits"], commit=True)

    assert result["counts"]["patients_matched"] == 1
    assert db.query(Patient).filter(Patient.national_id == "29805140112345").count() == 1
    assert db.query(Billing).filter(Billing.patient_id == mine.id).count() == 2


def test_visits_alone_pulls_in_the_patients(db, login_as, old):
    login_as("Administrator")
    result = li.run_import(db, old, ["visits"], commit=True)
    assert "patients" in result["parts"] and db.query(Billing).count() == 3


def test_inspect_lists_what_is_left_out(db, login_as, old):
    login_as("Administrator")
    info = li.inspect_file(old)
    assert info["counts"]["patients"] == 3 and info["counts"]["cases"] == 4
    labels = dict(info["left_out"])
    assert labels["Treasury ledger"] == 2 and labels["Staff accounts (create them again in Users)"] == 1


def test_old_file_is_never_changed(db, login_as, old):
    import hashlib, os
    before = hashlib.md5(open(old, "rb").read()).hexdigest()
    login_as("Administrator")
    li.run_import(db, old, ALL, commit=True)
    assert hashlib.md5(open(old, "rb").read()).hexdigest() == before
    assert sorted(os.listdir(os.path.dirname(old))) == ["eye_center.db"]


def test_wrong_files_are_refused(db, login_as, tmp_path):
    login_as("Administrator")
    bad = tmp_path / "x.db"
    sqlite3.connect(bad).execute("CREATE TABLE a(b)").connection.commit()
    with pytest.raises(li.LegacyImportError, match="does not look like"):
        li.inspect_file(str(bad))
    with pytest.raises(li.LegacyImportError):
        li.inspect_file(str(tmp_path / "missing.db"))
    junk = tmp_path / "junk.db"
    junk.write_text("not a database at all" * 50)
    with pytest.raises(li.LegacyImportError):
        li.inspect_file(str(junk))


def test_only_the_administrator_may_import(db, login_as, old):
    login_as("Receptionist")
    with pytest.raises(Exception):
        li.inspect_file(old)
    with pytest.raises(Exception):
        li.run_import(db, old, ALL)


def test_nothing_ticked_is_an_error(db, login_as, old):
    login_as("Administrator")
    with pytest.raises(li.LegacyImportError):
        li.run_import(db, old, [])


def test_stop_midway_rolls_everything_back(db, login_as, old):
    login_as("Administrator")
    with pytest.raises(li.LegacyImportError, match="Stopped"):
        li.run_import(db, old, ALL, commit=True, cancel=lambda: True)
    _real_savepoints_only(db)
    assert db.query(Patient).count() == 0 and db.query(LegacyMap).count() == 0
