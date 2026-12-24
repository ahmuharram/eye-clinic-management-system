from datetime import date

import pytest

import backend.models.batch18  # noqa: F401  (creates the tables)
from backend.models.accounts import Attendance, Employee
from backend.services import staff_attendance_service as staff
from backend.services.staff_attendance_service import StaffError


@pytest.fixture(autouse=True)
def _reset():
    staff._wrong.clear()
    yield


# ---------- staff check-in ----------

def _employee(db, name="Mona"):
    e = Employee(name=name, active=True, salary=0)
    db.add(e); db.commit()
    return e


def test_check_in_out_without_pin(db, login_as):
    login_as("Receptionist")
    e = _employee(db)
    assert "checked in" in staff.punch(db, e.id, "in")
    with pytest.raises(StaffError):
        staff.punch(db, e.id, "in")
    assert "Time in" in staff.punch(db, e.id, "out")
    with pytest.raises(StaffError):
        staff.punch(db, e.id, "out")
    assert db.query(Attendance).count() == 1


def test_pin_is_required_and_locks_after_five_wrong(db, login_as):
    login_as("Administrator")
    e = _employee(db)
    staff.set_pin(db, e.id, "4321")
    login_as("Receptionist")
    for _ in range(5):
        with pytest.raises(StaffError):
            staff.punch(db, e.id, "in", "0000")
    with pytest.raises(StaffError) as err:
        staff.punch(db, e.id, "in", "4321")
    assert "Too many" in str(err.value)
    staff._wrong.clear()
    assert "checked in" in staff.punch(db, e.id, "in", "4321")


def test_only_admin_sets_pins(db, login_as):
    login_as("Receptionist")
    e = _employee(db)
    with pytest.raises(Exception):
        staff.set_pin(db, e.id, "1234")
    login_as("Administrator")
    with pytest.raises(StaffError):
        staff.set_pin(db, e.id, "12")


def test_doctor_role_cannot_use_the_staff_screen(db, login_as):
    login_as("Doctor")
    with pytest.raises(Exception):
        staff.list_employees(db)


def test_recent_log_shows_who_is_in(db, login_as):
    login_as("Receptionist")
    a, b = _employee(db, "A"), _employee(db, "B")
    staff.punch(db, a.id, "in")
    staff.punch(db, b.id, "in")
    staff.punch(db, b.id, "out")
    rows = staff.recent_log(db)
    assert [r["name"] for r in rows if r["present"]] == ["A"]
    assert len(rows) == 2
