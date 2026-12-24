"""
Fake data generator.

    python -m data_engineering.synthetic --patients 50000 --seed 1
    python -m data_engineering.synthetic --patients 500 --dirty
    python -m data_engineering.synthetic --clean

Everything it writes is marked so it can be removed again:

* patients: ``notes = 'SYNTHETIC'`` and national ids with governorate code 88
  (Egyptian ids with 88 mean "born abroad", so they cannot belong to a real
  person here)
* doctors: e-mail ends with ``@example.invalid``
* invoices, visits, payments, appointments belong to those patients

SAFETY: if the database already holds patients that are not synthetic, the
generator stops. It must never be pointed at the clinic's real database.
"""

import argparse
import random
import sys
import time
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import text

from data_engineering._common import get_engine, load_models, status_for

MARK = "SYNTHETIC"
FAKE_EMAIL_DOMAIN = "example.invalid"
CHUNK = 5000

MALE = ["Ahmed", "Mohamed", "Mahmoud", "Omar", "Youssef", "Khaled", "Hassan",
        "Ibrahim", "Mostafa", "Karim", "Tarek", "Amr", "Sherif", "Walid",
        "Adel", "Samir", "Hany", "Ramy", "Nader", "Hossam", "Ali", "Saeed",
        "Fady", "Ziad", "Mina", "Bassem", "Ashraf", "Magdy", "Essam", "Wael"]
FEMALE = ["Fatma", "Mona", "Sara", "Nour", "Heba", "Aya", "Dina", "Salma",
          "Rania", "Mariam", "Yasmin", "Nada", "Laila", "Hoda", "Amira",
          "Reem", "Eman", "Doaa", "Shaimaa", "Rasha", "Noha", "Samar",
          "Esraa", "Marwa", "Menna", "Jana", "Farida", "Hala", "Gehad", "Dalia"]
LAST = ["Hassan", "Ibrahim", "Mahmoud", "Salem", "Fawzy", "Nasser", "Saad",
        "Abdelaziz", "Farouk", "Mansour", "Soliman", "Gad", "Younis", "Zaki",
        "Metwally", "Khalil", "Shehata", "Amin", "Sabry", "Lotfy", "Hamdy",
        "Ragab", "Said", "Fahmy", "Badawy", "Kamel", "Taha", "Morsy", "Awad",
        "Elsayed", "Helal", "Radwan", "Ghoneim", "Aboelnaga", "Darwish"]
STREETS = ["Main Street", "Station Road", "Nile Street", "Park Avenue",
           "Market Street", "School Road", "Garden Street", "Canal Road"]

DOCTORS = [("Sara", "Lindqvist", "Cornea and refractive"),
           ("Omar", "Haddad", "Retina"),
           ("Lina", "Moreau", "Glaucoma"),
           ("Karim", "Novak", "Cataract surgery"),
           ("Nadia", "Okafor", "Paediatric ophthalmology"),
           ("Tomas", "Berg", "General ophthalmology"),
           ("Yara", "Castillo", "Oculoplastics"),
           ("Idris", "Varga", "Neuro-ophthalmology")]

DIAGNOSES = [("Myopia", 22), ("Hyperopia", 8), ("Astigmatism", 12),
             ("Presbyopia", 14), ("Dry eye syndrome", 11),
             ("Allergic conjunctivitis", 6), ("Cataract", 9),
             ("Glaucoma suspect", 4), ("Primary open-angle glaucoma", 3),
             ("Diabetic retinopathy", 3), ("Keratoconus", 2),
             ("Blepharitis", 3), ("Normal examination", 3)]
COMPLAINTS = ["Blurred vision", "Eye redness", "Itching", "Headache with reading",
              "Watering", "Routine check", "Floaters", "Eye pain",
              "Difficulty seeing at night", "Follow-up"]
ACUITY = ["6/6", "6/9", "6/12", "6/18", "6/24", "6/36", "6/60", "CF"]

# (description, price, weight): what an invoice line can be
SERVICES = [("Consultation", 300, 40), ("Follow-up visit", 150, 25),
            ("Refraction test", 150, 15), ("OCT scan", 600, 8),
            ("Visual field test", 450, 5), ("Corneal topography", 500, 3),
            ("Fundus photography", 400, 4), ("Eye drops", 120, 12),
            ("Glasses prescription", 100, 10), ("YAG laser", 2500, 1.2),
            ("Cataract surgery (phaco)", 15000, 0.8),
            ("Intravitreal injection", 6000, 0.6)]
METHODS = [("Cash", 60), ("Card", 20), ("Instapay", 10), ("Wallet", 7),
           ("Bank transfer", 3)]
APPT_TYPES = ["Consultation", "Follow-up", "Procedure"]
# days between two visits of the same patient, with their weights
VISIT_GAPS = [(7, 10), (14, 15), (30, 25), (60, 15), (90, 15),
              (180, 12), (365, 8)]

# every defect that --dirty injects, so the quality checks can be tested
DIRTY_PLAN = {
    "duplicate_national_id": 2,      # two pairs of patients, 4 rows
    "dob_in_future": 2,
    "visit_before_birth": 2,
    "invoice_paid_mismatch": 3,
    "invoice_total_mismatch": 3,
    "bad_phone": 3,
    "bad_national_id_format": 2,
}


def _weighted(rng, pairs):
    values, weights = zip(*pairs)
    return rng.choices(values, weights=weights, k=1)[0]


def make_national_id(rng, dob, male):
    """14 digits in the Egyptian layout, governorate code 88 (born abroad)."""

    century = "2" if dob.year < 2000 else "3"
    serial = rng.randint(0, 999)
    gender_digit = rng.choice([1, 3, 5, 7, 9] if male else [0, 2, 4, 6, 8])
    check = rng.randint(0, 9)

    return (
        f"{century}{dob:%y%m%d}88{serial:03d}{gender_digit}{check}"
    )


def _iop(rng):
    """Eye pressure in mmHg: mostly 12-20, never absurd."""

    return round(min(40.0, max(6.0, rng.gauss(15.5, 3))), 1)


def make_phone(rng):
    return "01" + rng.choice("0125") + "".join(
        str(rng.randint(0, 9)) for _ in range(8)
    )


def _tables():
    load_models()

    from backend.models.appointment import Appointment
    from backend.models.billing import Billing
    from backend.models.billing_item import BillingItem
    from backend.models.doctor import Doctor
    from backend.models.patient import Patient
    from backend.models.payment import Payment
    from backend.models.visit import Visit

    return {
        "patient": Patient.__table__,
        "doctor": Doctor.__table__,
        "visit": Visit.__table__,
        "billing": Billing.__table__,
        "item": BillingItem.__table__,
        "payment": Payment.__table__,
        "appointment": Appointment.__table__,
    }


def _insert(conn, table, rows):
    for start in range(0, len(rows), CHUNK):
        conn.execute(table.insert(), rows[start:start + CHUNK])


def _next_id(conn, table_name):
    return conn.execute(
        text(f"SELECT COALESCE(MAX(id), 0) + 1 FROM {table_name}")
    ).scalar()


def _fix_sequence(conn, table_name):
    conn.execute(text(
        f"SELECT setval(pg_get_serial_sequence('{table_name}', 'id'), "
        f"(SELECT COALESCE(MAX(id), 1) FROM {table_name}))"
    ))


def real_patients_exist(conn):
    return conn.execute(text(
        "SELECT EXISTS (SELECT 1 FROM patients "
        "WHERE notes IS DISTINCT FROM :m)"
    ), {"m": MARK}).scalar()


def clean(engine):
    """
    Remove everything this tool created. Real patients are never touched:
    if the database also holds real patients, only the synthetic rows go.
    """

    with engine.begin() as conn:

        if not real_patients_exist(conn):
            # Everything in the database is synthetic: TRUNCATE is
            # thousands of times faster than deleting row by row (a row
            # delete scans every table that points to patients).
            # CASCADE also empties tables that depend on these rows, such
            # as doctor earnings, which only hold derived demo data here.
            conn.execute(text(
                "TRUNCATE patients, visits, billing, billing_items, "
                "payments, appointments, doctors RESTART IDENTITY CASCADE"))
            return

        ids = "(SELECT id FROM patients WHERE notes = :m)"

        params = {"m": MARK}

        conn.execute(text(
            "DELETE FROM payments WHERE billing_id IN (SELECT id FROM "
            f"billing WHERE patient_id IN {ids})"), params)
        conn.execute(text(
            "DELETE FROM billing_items WHERE billing_id IN (SELECT id FROM "
            f"billing WHERE patient_id IN {ids})"), params)
        conn.execute(text(
            f"DELETE FROM billing WHERE patient_id IN {ids}"), params)
        conn.execute(text(
            f"DELETE FROM appointments WHERE patient_id IN {ids}"), params)
        conn.execute(text(
            f"DELETE FROM visits WHERE patient_id IN {ids}"), params)
        conn.execute(text("DELETE FROM patients WHERE notes = :m"), params)
        conn.execute(text(
            "DELETE FROM doctors WHERE email LIKE :d"
        ), {"d": f"%@{FAKE_EMAIL_DOMAIN}"})


def generate(engine, patients=1000, years=3, seed=1, dirty=False,
             allow_non_empty=False, log=print):
    """
    Fill the database with fake data. Returns a dict with the row counts
    (and, with dirty=True, the ids of the defects that were injected).
    """

    rng = random.Random(seed)
    T = _tables()
    started = time.perf_counter()

    with engine.begin() as conn:

        if real_patients_exist(conn) and not allow_non_empty:
            raise SystemExit(
                "This database contains patients that are not synthetic. "
                "The generator only runs on a test or demo database."
            )

        # -------- doctors
        doctor_rows = []
        next_doc = _next_id(conn, "doctors")
        next_code = conn.execute(text(
            "SELECT COALESCE(MAX(NULLIF(regexp_replace(doctor_code, "
            "'\\D', '', 'g'), '')::int), 0) + 1 FROM doctors"
        )).scalar()

        for i, (first, last, specialty) in enumerate(DOCTORS):
            doctor_rows.append({
                "id": next_doc + i,
                "doctor_code": f"D{next_code + i:04d}",
                "first_name": first, "last_name": last,
                "specialty": specialty,
                "phone": make_phone(rng),
                "email": f"{first}.{last}@{FAKE_EMAIL_DOMAIN}".lower(),
                "active": True, "slot_minutes": rng.choice([15, 20, 30]),
                "created_at": datetime(2020, 1, 1, tzinfo=timezone.utc),
            })

        _insert(conn, T["doctor"], doctor_rows)
        _fix_sequence(conn, "doctors")

        doctor_ids = [d["id"] for d in doctor_rows]
        # some doctors see far more patients than others
        doctor_weights = [rng.choice([1, 2, 3, 5]) for _ in doctor_ids]

        # -------- patients
        today = date.today()
        first_day = today - timedelta(days=int(365.25 * years))
        pid = _next_id(conn, "patients")
        patient_rows = []
        patient_meta = {}  # id -> (dob, registered)
        # national ids must stay unique, also across several runs
        used_nids = {r[0] for r in conn.execute(text(
            "SELECT national_id FROM patients "
            "WHERE national_id IS NOT NULL"))}

        for i in range(patients):
            male = rng.random() < 0.46
            first = rng.choice(MALE if male else FEMALE)
            last = rng.choice(LAST)
            age = int(min(95, max(1, rng.gauss(42, 22))))
            dob = today - timedelta(days=age * 365 + rng.randint(0, 364))
            # nobody is registered before they are born
            earliest = max(first_day, dob + timedelta(days=1))
            registered = earliest + timedelta(
                days=rng.randint(0, max(0, (today - earliest).days))
            )
            patient_id = pid + i
            national_id = make_national_id(rng, dob, male)
            while national_id in used_nids:
                national_id = make_national_id(rng, dob, male)
            used_nids.add(national_id)
            patient_rows.append({
                "id": patient_id,
                "patient_code": f"P{patient_id:06d}",
                "first_name": first, "last_name": last,
                "phone": make_phone(rng),
                "national_id": national_id,
                "gender": "Male" if male else "Female",
                "date_of_birth": dob,
                "address": f"{rng.randint(1, 120)} {rng.choice(STREETS)}",
                "notes": MARK,
                "created_at": datetime.combine(
                    registered, datetime.min.time(), timezone.utc),
            })
            patient_meta[patient_id] = (dob, registered)

        # -------- visits, invoices, items, payments, appointments
        visit_rows, bill_rows, item_rows = [], [], []
        pay_rows, appt_rows = [], []
        vid = _next_id(conn, "visits")
        bid = _next_id(conn, "billing")
        iid = _next_id(conn, "billing_items")
        payid = _next_id(conn, "payments")
        aid = _next_id(conn, "appointments")
        inv_no = conn.execute(text(
            "SELECT COALESCE(MAX(NULLIF(regexp_replace(invoice_number, "
            "'\\D', '', 'g'), '')::int), 0) + 1 FROM billing"
        )).scalar()
        rct_no = conn.execute(text(
            "SELECT COALESCE(MAX(NULLIF(regexp_replace(receipt_number, "
            "'\\D', '', 'g'), '')::int), 0) + 1 FROM payments"
        )).scalar()

        now = datetime.now(timezone.utc)

        for patient_id, (dob, registered) in patient_meta.items():

            n_visits = _weighted(rng, [(0, 8), (1, 38), (2, 25), (3, 15),
                                       (4, 8), (5, 4), (6, 2)])
            # first visit on the registration day, then follow-ups after
            # realistic gaps; nothing is dated in the future
            visit_days = [registered] if n_visits else []
            for _ in range(n_visits - 1):
                following = visit_days[-1] + timedelta(
                    days=max(1, _weighted(rng, VISIT_GAPS)
                             + rng.randint(-2, 2)))
                if following > today:
                    break
                visit_days.append(following)

            for k, visit_day in enumerate(visit_days):
                when = datetime.combine(
                    visit_day, datetime.min.time(), timezone.utc
                ) + timedelta(hours=rng.randint(9, 19),
                              minutes=rng.randint(0, 59))
                if when > now:
                    when = now - timedelta(hours=1)

                doctor_id = rng.choices(doctor_ids, doctor_weights)[0]
                diagnosis = _weighted(rng, DIAGNOSES)
                visit_id = vid
                vid += 1

                visit_rows.append({
                    "id": visit_id, "patient_id": patient_id,
                    "visit_date": when, "doctor_id": doctor_id,
                    "complaint": rng.choice(COMPLAINTS),
                    "diagnosis": diagnosis,
                    "treatment": "Eye drops" if rng.random() < 0.4 else None,
                    "va_od": rng.choice(ACUITY), "va_os": rng.choice(ACUITY),
                    "bcva_od": rng.choice(ACUITY[:4]),
                    "bcva_os": rng.choice(ACUITY[:4]),
                    "iop_od": _iop(rng), "iop_os": _iop(rng),
                    "follow_up_date": (
                        (when + timedelta(days=rng.choice([7, 14, 30, 90]))
                         ).date() if rng.random() < 0.45 else None),
                })

                appt_rows.append({
                    "id": aid, "patient_id": patient_id,
                    "doctor_id": doctor_id,
                    "appointment_date": when.replace(tzinfo=None),
                    "appointment_type": "Consultation" if k == 0
                    else rng.choice(APPT_TYPES),
                    "duration_minutes": 30,
                    "status": "Completed", "created_at": when,
                })
                aid += 1

                # about 6 visits in 100 have no invoice
                if rng.random() < 0.06:
                    continue

                lines = []
                wanted = 1 if k == 0 else rng.choice([1, 1, 2, 2, 3])
                names = ["Consultation" if k == 0 else "Follow-up visit"]
                while len(names) < wanted:
                    names.append(_weighted(
                        rng, [(s[0], s[2]) for s in SERVICES[2:]]))

                total = 0
                for name in names:
                    price = next(s[1] for s in SERVICES if s[0] == name)
                    qty = rng.randint(1, 3) if name == "Eye drops" else 1
                    line_total = price * qty
                    total += line_total
                    lines.append((name, qty, price, line_total))

                roll = rng.random()
                if roll < 0.80:
                    paid = total
                elif roll < 0.90:
                    paid = round(total * rng.choice([0.3, 0.5, 0.7]), 2)
                else:
                    paid = 0

                # recent invoices are more often still unpaid
                if (now - when).days < 7 and rng.random() < 0.3:
                    paid = 0

                billing_id = bid
                bid += 1

                bill_rows.append({
                    "id": billing_id, "patient_id": patient_id,
                    "visit_id": visit_id,
                    "invoice_number": f"INV-{inv_no:06d}",
                    "total_amount": total, "paid_amount": paid,
                    "payment_status": status_for(total, paid),
                    "created_at": when,
                })
                inv_no += 1

                for name, qty, price, line_total in lines:
                    item_rows.append({
                        "id": iid, "billing_id": billing_id,
                        "description": name, "quantity": qty,
                        "unit_price": price, "total_price": line_total,
                    })
                    iid += 1

                if paid > 0:
                    # a partial payment is sometimes paid in two steps
                    parts = [paid]
                    if status_for(total, paid) == "Partial" and \
                            rng.random() < 0.4:
                        first_part = round(paid * 0.6, 2)
                        parts = [first_part, round(paid - first_part, 2)]

                    for n, amount in enumerate(parts):
                        pay_rows.append({
                            "id": payid, "billing_id": billing_id,
                            "receipt_number": f"RCT-{rct_no:06d}",
                            "amount": amount,
                            "method": _weighted(rng, METHODS),
                            "paid_at": min(now, when + timedelta(
                                minutes=rng.randint(5, 90),
                                days=n * rng.randint(1, 20))),
                            "received_by": "reception",
                        })
                        payid += 1
                        rct_no += 1

        injected = {}

        if dirty:
            injected = _make_dirty(
                rng, patient_rows, visit_rows, bill_rows, item_rows,
                pay_rows, patient_meta
            )

        _insert(conn, T["patient"], patient_rows)
        _insert(conn, T["visit"], visit_rows)
        _insert(conn, T["billing"], bill_rows)
        _insert(conn, T["item"], item_rows)
        _insert(conn, T["payment"], pay_rows)
        _insert(conn, T["appointment"], appt_rows)

        for table in ("patients", "visits", "billing", "billing_items",
                      "payments", "appointments"):
            _fix_sequence(conn, table)

    result = {
        "doctors": len(doctor_rows), "patients": len(patient_rows),
        "visits": len(visit_rows), "invoices": len(bill_rows),
        "invoice_lines": len(item_rows), "payments": len(pay_rows),
        "appointments": len(appt_rows),
        "seconds": round(time.perf_counter() - started, 1),
        "injected": injected,
    }

    log(
        "Created {patients} patients, {visits} visits, {invoices} invoices, "
        "{invoice_lines} lines, {payments} payments, {appointments} "
        "appointments in {seconds} s".format(**result)
    )

    return result


def _make_dirty(rng, patients, visits, bills, items, pays, meta):
    """Break a few rows on purpose. Returns the ids that were broken."""

    broken = {}

    def pick(rows, n, used):
        choices = [r for r in rows if r["id"] not in used]
        chosen = rng.sample(choices, n)
        used.update(r["id"] for r in chosen)
        return chosen

    used_p, used_b = set(), set()

    # same national id on two different patients (two pairs)
    pairs = pick(patients, 4, used_p)
    pairs[1]["national_id"] = pairs[0]["national_id"]
    pairs[3]["national_id"] = pairs[2]["national_id"]
    broken["duplicate_national_id"] = sorted(p["id"] for p in pairs)

    # a birth date in the future, on patients without visits, so the only
    # thing that changes is this one defect
    with_visits = {v["patient_id"] for v in visits}
    free = [p for p in patients
            if p["id"] not in with_visits and p["id"] not in used_p]
    chosen = rng.sample(free, DIRTY_PLAN["dob_in_future"])
    used_p.update(p["id"] for p in chosen)
    for p in chosen:
        p["date_of_birth"] = date.today() + timedelta(days=400)
    broken["dob_in_future"] = sorted(p["id"] for p in chosen)

    # a visit that happened before the patient was born
    by_patient = {}
    for v in visits:
        by_patient.setdefault(v["patient_id"], v)
    candidates = [v for v in by_patient.values()
                  if v["patient_id"] not in used_p]
    chosen = rng.sample(candidates, DIRTY_PLAN["visit_before_birth"])
    for v in chosen:
        used_p.add(v["patient_id"])
        dob = meta[v["patient_id"]][0]
        v["visit_date"] = datetime.combine(
            dob - timedelta(days=30), datetime.min.time(), timezone.utc)
    broken["visit_before_birth"] = sorted(v["id"] for v in chosen)

    chosen = pick(bills, DIRTY_PLAN["invoice_paid_mismatch"], used_b)
    for b in chosen:
        b["paid_amount"] = float(b["paid_amount"]) + 77
    broken["invoice_paid_mismatch"] = sorted(b["id"] for b in chosen)

    chosen = pick(bills, DIRTY_PLAN["invoice_total_mismatch"], used_b)
    for b in chosen:
        b["total_amount"] = float(b["total_amount"]) + 55
        b["payment_status"] = status_for(
            b["total_amount"], b["paid_amount"])
    broken["invoice_total_mismatch"] = sorted(b["id"] for b in chosen)

    chosen = pick(patients, DIRTY_PLAN["bad_phone"], used_p)
    for p in chosen:
        p["phone"] = "12345"
    broken["bad_phone"] = sorted(p["id"] for p in chosen)

    chosen = pick(patients, DIRTY_PLAN["bad_national_id_format"], used_p)
    for p in chosen:
        p["national_id"] = f"BAD{p['id']}"
    broken["bad_national_id_format"] = sorted(p["id"] for p in chosen)

    return broken


def main(argv=None):

    parser = argparse.ArgumentParser(
        description="Fill a TEST database with fake clinic data.")
    parser.add_argument("--patients", type=int, default=1000)
    parser.add_argument("--years", type=int, default=3,
                        help="how far back the history goes")
    parser.add_argument("--seed", type=int, default=1,
                        help="same seed = same data")
    parser.add_argument("--dirty", action="store_true",
                        help="inject known defects for the quality checks")
    parser.add_argument("--clean", action="store_true",
                        help="remove all synthetic data and stop")
    parser.add_argument("--url", help="database URL (default: DE_DATABASE_URL "
                        "or the program's own settings)")
    args = parser.parse_args(argv)

    engine = get_engine(args.url)

    target = engine.url
    print(f"Database: {target.database} on {target.host or 'local'}")

    if args.clean:
        clean(engine)
        print("Synthetic data removed.")
        return 0

    generate(engine, args.patients, args.years, args.seed, args.dirty)
    return 0


if __name__ == "__main__":
    sys.exit(main())
