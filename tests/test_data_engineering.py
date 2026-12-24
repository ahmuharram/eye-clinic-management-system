"""
Tests for data_engineering (generator, quality checks, warehouse, load test).

The pure-Python tests always run. The database tests need PostgreSQL and
are skipped unless a test database is named. Easiest: create an EMPTY
database whose name contains "test" and give its name, together with the
usual DB_HOST, DB_PORT, DB_USER and DB_PASSWORD settings:

    createdb eyeclinic_de_test
    set DE_TEST_DB_NAME=eyeclinic_de_test

(Or give a complete URL in DE_TEST_DATABASE_URL. Characters such as @ or /
in a password must then be percent-encoded, which DE_TEST_DB_NAME avoids.)

They drop and recreate all tables in that database, so the database name
must contain the word "test" or they refuse to run.
"""

import os
import random
from datetime import date

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL, make_url

from data_engineering import loadtest, quality, synthetic, warehouse
from data_engineering._common import age_band, status_for

def _test_url():

    url = os.environ.get("DE_TEST_DATABASE_URL")

    if url:
        return url

    name = os.environ.get("DE_TEST_DB_NAME")

    if not name:
        return None

    # URL.create escapes special characters in the password
    return URL.create(
        "postgresql+psycopg2",
        username=os.environ["DB_USER"],
        password=os.environ.get("DB_PASSWORD"),
        host=os.environ.get("DB_HOST", "localhost"),
        port=int(os.environ.get("DB_PORT", "5432")),
        database=name,
    ).render_as_string(hide_password=False)


TEST_URL = _test_url()


# ------------------------------------------------------------ pure Python

def test_national_id_layout():
    rng = random.Random(1)

    for male in (True, False):
        nid = synthetic.make_national_id(rng, date(1987, 3, 9), male)
        assert len(nid) == 14 and nid.isdigit()
        assert nid[0] == "2"
        assert nid[1:7] == "870309"
        assert nid[7:9] == "88"          # born abroad: cannot be a real person
        assert (int(nid[12]) % 2 == 1) == male

    assert synthetic.make_national_id(rng, date(2005, 1, 2), True)[0] == "3"


def test_phone_is_an_egyptian_mobile_number():
    rng = random.Random(2)
    for _ in range(50):
        phone = synthetic.make_phone(rng)
        assert len(phone) == 11 and phone.startswith("01")
        assert phone[2] in "0125"


def test_status_rule_matches_the_program():
    assert status_for(100, 100) == "Paid"
    assert status_for(100, 250) == "Paid"
    assert status_for(100, 40) == "Partial"
    assert status_for(100, 0) == "Unpaid"
    assert status_for(0, 0) == "Unpaid"


def test_age_bands():
    assert age_band(None) == "unknown"
    assert age_band(-1) == "unknown"
    assert [age_band(a) for a in (0, 17, 18, 39, 40, 59, 60, 95)] == [
        "0-17", "0-17", "18-39", "18-39", "40-59", "40-59", "60+", "60+"]


def test_every_check_is_well_formed():
    names = [c.name for c in quality.CHECKS]
    assert len(names) == len(set(names))

    for check in quality.CHECKS:
        assert check.severity in ("error", "warning", "info")
        assert check.sql.strip().upper().startswith("SELECT")
        assert "id" in check.sql.lower()


def test_every_injected_defect_has_a_check():
    names = {c.name for c in quality.CHECKS}
    assert set(synthetic.DIRTY_PLAN) <= names


def test_schema_file_has_no_personal_columns():
    lines = warehouse.SCHEMA_FILE.read_text(encoding="utf-8").lower().splitlines()
    sql = "\n".join(l for l in lines if not l.strip().startswith("--"))
    for forbidden in ("first_name", "last_name", "national_id", "phone",
                      "address", "email"):
        # the doctor dimension may keep staff names, nothing else
        assert forbidden not in sql.replace("doctor_name", "")


# ---------------------------------------------------------- PostgreSQL

needs_pg = pytest.mark.skipif(
    not TEST_URL, reason="set DE_TEST_DB_NAME to run database tests")


@pytest.fixture()
def engine():

    name = make_url(TEST_URL).database or ""
    assert "test" in name, "refusing to wipe a database without 'test' in its name"

    from data_engineering._common import load_models
    import importlib
    import pkgutil
    import backend.models as models_package

    for module in pkgutil.iter_modules(models_package.__path__):
        importlib.import_module(f"backend.models.{module.name}")

    metadata = load_models()
    eng = create_engine(TEST_URL)

    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS analytics CASCADE"))

    metadata.drop_all(eng)
    metadata.create_all(eng)

    yield eng

    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS analytics CASCADE"))

    eng.dispose()


def scalar(engine, sql, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def silent(*_):
    pass


@needs_pg
def test_generator_is_repeatable_and_clean_removes_everything(engine):
    first = synthetic.generate(engine, patients=300, seed=7, log=silent)
    nid = scalar(engine, "SELECT national_id FROM patients ORDER BY id LIMIT 1")

    synthetic.clean(engine)
    assert scalar(engine, "SELECT COUNT(*) FROM patients") == 0
    assert scalar(engine, "SELECT COUNT(*) FROM billing") == 0

    second = synthetic.generate(engine, patients=300, seed=7, log=silent)
    assert {k: v for k, v in first.items() if k != "seconds"} == \
           {k: v for k, v in second.items() if k != "seconds"}
    assert scalar(engine, "SELECT national_id FROM patients "
                          "ORDER BY id LIMIT 1") == nid


@needs_pg
def test_generator_refuses_a_database_with_real_patients(engine):
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO patients (patient_code, first_name, last_name, phone)"
            " VALUES ('P000001', 'Real', 'Person', '01000000000')"))

    with pytest.raises(SystemExit):
        synthetic.generate(engine, patients=10, log=silent)


@needs_pg
def test_clean_keeps_real_patients(engine):
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO patients (patient_code, first_name, last_name, phone)"
            " VALUES ('P900001', 'Real', 'Person', '01000000000')"))

    synthetic.generate(engine, patients=40, seed=3, allow_non_empty=True,
                       log=silent)
    assert scalar(engine, "SELECT COUNT(*) FROM patients") == 41

    synthetic.clean(engine)

    assert scalar(engine, "SELECT COUNT(*) FROM patients") == 1
    assert scalar(engine, "SELECT first_name FROM patients") == "Real"


@needs_pg
def test_generated_data_obeys_the_programs_rules(engine):
    synthetic.generate(engine, patients=400, seed=5, log=silent)

    # status follows the amounts, money adds up, nothing is in the future
    assert scalar(engine, """
        SELECT COUNT(*) FROM billing
        WHERE payment_status <> CASE
            WHEN total_amount > 0 AND paid_amount >= total_amount THEN 'Paid'
            WHEN paid_amount > 0 THEN 'Partial' ELSE 'Unpaid' END""") == 0
    assert scalar(engine, "SELECT COUNT(*) FROM visits "
                          "WHERE visit_date > now()") == 0
    assert scalar(engine, "SELECT COUNT(*) FROM payments "
                          "WHERE paid_at > now()") == 0
    assert scalar(engine, "SELECT COUNT(*) FROM patients "
                          "WHERE national_id NOT LIKE '_______88%'") == 0

    results = quality.run_checks(engine)
    errors = [r["name"] for r in results
              if r["severity"] == "error" and r["count"]]
    warnings = [r["name"] for r in results
                if r["severity"] == "warning" and r["count"]]

    assert errors == []
    assert warnings == []


@needs_pg
def test_quality_checks_find_exactly_the_injected_defects(engine):
    injected = synthetic.generate(
        engine, patients=1500, seed=11, dirty=True, log=silent)["injected"]

    found = {r["name"]: r["ids"] for r in quality.run_checks(engine)}

    assert set(injected) == set(synthetic.DIRTY_PLAN)

    for name, ids in injected.items():
        assert found[name] == ids, name


@needs_pg
def test_strict_exit_code(engine):
    synthetic.generate(engine, patients=300, seed=2, log=silent)
    assert quality.main(["--url", TEST_URL, "--strict"]) == 0

    synthetic.clean(engine)
    synthetic.generate(engine, patients=1500, seed=2, dirty=True, log=silent)
    assert quality.main(["--url", TEST_URL, "--strict"]) == 1
    assert quality.main(["--url", TEST_URL]) == 0     # without --strict


@needs_pg
def test_quality_report_contains_no_personal_data(engine):
    synthetic.generate(engine, patients=300, seed=4, dirty=True, log=silent)
    results = quality.run_checks(engine)
    report = quality.to_markdown(results, quality.table_sizes(engine))

    with engine.connect() as conn:
        name = conn.execute(text(
            "SELECT first_name FROM patients LIMIT 1")).scalar()
        phone = conn.execute(text("SELECT phone FROM patients LIMIT 1")).scalar()

    assert phone not in report
    assert f"| {name}" not in report


def counts(engine):
    return {
        "visits": scalar(engine, "SELECT COUNT(*) FROM analytics.fact_visit"),
        "invoices": scalar(engine, "SELECT COUNT(*) FROM analytics.fact_invoice"),
        "payments": scalar(engine, "SELECT COUNT(*) FROM analytics.fact_payment"),
    }


@needs_pg
def test_warehouse_init_is_idempotent(engine):
    warehouse.init(engine)
    warehouse.init(engine)
    assert scalar(engine, "SELECT COUNT(*) FROM analytics.dim_date") == \
        (date(2100, 12, 31) - date(1900, 1, 1)).days + 1


@needs_pg
@pytest.mark.parametrize("zone", ["Africa/Cairo", "Pacific/Apia",
                                  "Europe/Berlin", "UTC"])
def test_date_dimension_is_complete_in_every_time_zone(engine, zone):
    # a series of timestamps lost a day in Africa/Cairo: every calendar day
    # must exist, or a load would fail on the missing date
    zoned = create_engine(
        TEST_URL, connect_args={"options": f"-c timezone={zone}"})

    try:
        warehouse.init(zoned)
        total = scalar(zoned, "SELECT COUNT(*) FROM analytics.dim_date")
        missing = scalar(zoned, """
            SELECT COUNT(*) FROM generate_series(
                0, DATE '2100-12-31' - DATE '1900-01-01') g
            WHERE NOT EXISTS (
                SELECT 1 FROM analytics.dim_date
                WHERE full_date = DATE '1900-01-01' + g)""")
    finally:
        zoned.dispose()

    assert total == (date(2100, 12, 31) - date(1900, 1, 1)).days + 1
    assert missing == 0


@needs_pg
def test_warehouse_full_then_incremental(engine):
    synthetic.generate(engine, patients=400, seed=9, log=silent)

    first = warehouse.run(engine, log=silent)
    assert first["mode"] == "full" and first["status"] == "ok"
    assert counts(engine) == {
        "visits": scalar(engine, "SELECT COUNT(*) FROM visits"),
        "invoices": scalar(engine, "SELECT COUNT(*) FROM billing"),
        "payments": scalar(engine, "SELECT COUNT(*) FROM payments"),
    }

    before = counts(engine)
    second = warehouse.run(engine, log=silent)
    assert second["mode"] == "incremental" and second["status"] == "ok"
    assert counts(engine) == before                       # repeatable
    assert second["loaded"]["fact_visit"] < first["loaded"]["fact_visit"]


@needs_pg
def test_incremental_run_picks_up_new_rows_and_new_payments(engine):
    synthetic.generate(engine, patients=300, seed=9, log=silent)
    warehouse.run(engine, log=silent)

    with engine.begin() as conn:
        pid = conn.execute(text("SELECT MIN(id) FROM patients")).scalar()
        # an old, still unpaid invoice (created long before the window)
        old = conn.execute(text("""
            SELECT id, total_amount FROM billing
            WHERE payment_status = 'Unpaid' AND created_at < now() - interval '90 days'
            LIMIT 1""")).one()
        conn.execute(text("""
            INSERT INTO payments (billing_id, receipt_number, amount, method)
            VALUES (:b, 'RCT-NEW001', :a, 'Cash')"""),
            {"b": old.id, "a": old.total_amount})
        conn.execute(text("""
            UPDATE billing SET paid_amount = total_amount,
                               payment_status = 'Paid' WHERE id = :b"""),
            {"b": old.id})
        conn.execute(text(
            "INSERT INTO visits (patient_id, visit_date, diagnosis) "
            "VALUES (:p, now(), '  glaucoma suspect ')"), {"p": pid})

    before = counts(engine)
    result = warehouse.run(engine, log=silent)

    assert result["mode"] == "incremental" and result["status"] == "ok"
    assert counts(engine)["visits"] == before["visits"] + 1
    assert counts(engine)["payments"] == before["payments"] + 1
    assert scalar(engine, "SELECT payment_status FROM analytics.fact_invoice "
                          "WHERE invoice_id = :i", i=old.id) == "Paid"
    assert scalar(engine, "SELECT COUNT(*) FROM analytics.fact_visit "
                          "WHERE diagnosis = 'Glaucoma Suspect'") >= 1


@needs_pg
def test_warehouse_follows_deletes_and_full_rebuild_fixes_old_edits(engine):
    synthetic.generate(engine, patients=300, seed=9, log=silent)
    warehouse.run(engine, log=silent)

    with engine.begin() as conn:
        victim = conn.execute(text(
            "SELECT id FROM billing ORDER BY id LIMIT 1")).scalar()
        conn.execute(text("DELETE FROM payments WHERE billing_id = :b"),
                     {"b": victim})
        conn.execute(text("DELETE FROM billing_items WHERE billing_id = :b"),
                     {"b": victim})
        conn.execute(text("DELETE FROM billing WHERE id = :b"), {"b": victim})
        # an edit to an old visit, outside the reload window
        conn.execute(text("""
            UPDATE visits SET diagnosis = 'Edited later'
            WHERE id = (SELECT MIN(id) FROM visits)"""))

    result = warehouse.run(engine, log=silent)

    assert scalar(engine, "SELECT COUNT(*) FROM analytics.fact_invoice "
                          "WHERE invoice_id = :b", b=victim) == 0
    assert result["pruned"]["fact_invoice"] == 1
    # the old edit is not seen by an incremental run; the reconciliation
    # cannot see it either (counts and money are unchanged)
    assert scalar(engine, "SELECT COUNT(*) FROM analytics.fact_visit "
                          "WHERE diagnosis = 'Edited Later'") == 0

    warehouse.run(engine, full=True, log=silent)
    assert scalar(engine, "SELECT COUNT(*) FROM analytics.fact_visit "
                          "WHERE diagnosis = 'Edited Later'") == 1


@needs_pg
def test_reconciliation_warns_when_money_differs(engine):
    synthetic.generate(engine, patients=200, seed=9, log=silent)
    warehouse.run(engine, log=silent)

    with engine.begin() as conn:
        # an edit to an OLD invoice total: the window does not see it
        conn.execute(text("""
            UPDATE billing SET total_amount = total_amount + 10
            WHERE id = (SELECT id FROM billing
                        WHERE created_at < now() - interval '60 days'
                        ORDER BY id LIMIT 1)"""))

    result = warehouse.run(engine, log=silent)
    assert result["status"] == "warn"
    assert result["reconciliation"]["invoice_total"]["match"] is False
    assert "--full" in result["message"]

    assert warehouse.run(engine, full=True, log=silent)["status"] == "ok"


@needs_pg
def test_warehouse_stores_no_personal_data(engine):
    synthetic.generate(engine, patients=100, seed=1, log=silent)
    warehouse.run(engine, log=silent)

    inspector = inspect(engine)
    columns = {
        f"{table}.{col['name']}"
        for table in inspector.get_table_names(schema="analytics")
        for col in inspector.get_columns(table, schema="analytics")
    }

    assert {c for c in columns if c.startswith("dim_patient.")} == {
        "dim_patient.patient_id", "dim_patient.gender",
        "dim_patient.birth_year", "dim_patient.registered_date",
        "dim_patient.first_visit_ts"}

    for column in columns:
        name = column.split(".")[1]
        assert name not in ("first_name", "last_name", "phone",
                            "national_id", "address", "email")


@needs_pg
def test_warehouse_views_answer_business_questions(engine):
    synthetic.generate(engine, patients=300, seed=6, log=silent)
    warehouse.run(engine, log=silent)

    # money collected per month in the views equals the source
    assert float(scalar(engine,
        "SELECT SUM(net_collected) FROM analytics.v_daily_revenue")) == \
        pytest.approx(float(scalar(engine,
            "SELECT SUM(amount) FROM payments")))
    assert scalar(engine, "SELECT COUNT(*) FROM analytics.v_top_services") > 3
    assert scalar(engine,
        "SELECT COUNT(*) FROM analytics.v_outstanding_balances") == \
        scalar(engine, "SELECT COUNT(*) FROM billing "
                       "WHERE total_amount - paid_amount > 0")


@needs_pg
def test_loadtest_runs_every_query(engine):
    synthetic.generate(engine, patients=200, seed=1, log=silent)
    sizes, results = loadtest.run_loadtest(engine, runs=2)

    assert sizes["patients"] == 200
    assert len(results) == len(loadtest.QUERIES)
    assert all(r["median_ms"] >= 0 for r in results)
    assert "Median ms" in loadtest.to_markdown(sizes, results)
