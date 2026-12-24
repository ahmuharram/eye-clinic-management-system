from datetime import date

import pytest

from backend.services.patient_service import (
    DuplicateNationalIdError,
    create_patient,
    find_patient_by_national_id,
    national_id_mismatches,
    normalize_national_id,
    parse_national_id
)


def _patient(db, national_id, first="Sara"):
    return create_patient(
        db, first_name=first, last_name="Ali", phone="0100000000",
        national_id=national_id, gender="", date_of_birth=None,
        address="", notes=""
    )


# ---------- decoding ----------

def test_decodes_birth_date_and_gender():
    # 2 98 05 14 | 01 | 1234 | 5   -> 14/05/1998, serial digit 4 = female
    assert parse_national_id("29805140112345") == {
        "date_of_birth": date(1998, 5, 14), "gender": "Female"
    }

    # 3 = 2000s; the digit before the check digit is odd = male
    assert parse_national_id("30101010112315") == {
        "date_of_birth": date(2001, 1, 1), "gender": "Male"
    }


def test_leap_day_is_checked():
    assert parse_national_id("30002290112345")["date_of_birth"] == date(2000, 2, 29)
    assert parse_national_id("29902290112345") is None      # 1999 not leap


@pytest.mark.parametrize("bad", [
    "", "1234567", "2980514011234", "298051401123456",   # wrong length
    "19805140112345",                                    # century digit 1
    "29813140112345",                                    # month 13
    "29805149912345",                                    # governorate 99
    "39901010112345",                                    # born in the future
    "ABCDEFG1234567",
])
def test_not_decoded(bad):
    assert parse_national_id(bad) is None


def test_arabic_digits_are_converted():
    assert normalize_national_id(" ٢٩٨٠٥١٤٠١١٢٣٤٥ ") == "29805140112345"
    assert parse_national_id("٢٩٨٠٥١٤٠١١٢٣٤٥")["gender"] == "Female"


def test_mismatch_texts():
    assert national_id_mismatches("29805140112345", None, "") == []
    assert national_id_mismatches(
        "29805140112345", date(1998, 5, 14), "Female") == []

    problems = national_id_mismatches(
        "29805140112345", date(1990, 1, 1), "Male")
    assert len(problems) == 2

    # a passport or other ID is never compared
    assert national_id_mismatches("A1234567", date(1990, 1, 1), "Male") == []


# ---------- duplicates ----------

def test_duplicate_error_names_the_existing_patient(db, login_as):
    login_as("Receptionist")

    first = _patient(db, "12345678901234", "Sara")

    with pytest.raises(DuplicateNationalIdError) as caught:
        _patient(db, "12345678901234", "Other")

    assert caught.value.patient_code == first.patient_code
    assert "Sara" in caught.value.patient_name
    assert isinstance(caught.value, ValueError)   # old code still works


def test_arabic_digits_count_as_the_same_id(db, login_as):
    login_as("Receptionist")

    _patient(db, "29805140112345")

    with pytest.raises(DuplicateNationalIdError):
        _patient(db, "٢٩٨٠٥١٤٠١١٢٣٤٥", "Other")


def test_find_patient_by_national_id(db, login_as):
    login_as("Receptionist")

    sara = _patient(db, "29805140112345")

    assert find_patient_by_national_id(db, "29805140112345").id == sara.id
    assert find_patient_by_national_id(db, "29805140112345", exclude_id=sara.id) is None
    assert find_patient_by_national_id(db, "") is None
    assert find_patient_by_national_id(db, "99999999999999") is None
