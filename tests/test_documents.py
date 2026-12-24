import datetime as dt

import pytest

from backend.services import document_service as d

INFO = {
    "name_ar": "عيادة العيون",
    "name_en": "Demo Eye Clinic",
    "address_ar": "المدينة، البلد",
    "address_en": "City, Country",
    "phone": "",
    "footer": "",
}

DATA = {
    "date": "17/12/2026",
    "patient": {"name": "شحاته حسين", "code": "P000001",
                "age": "58 years", "gender": "Male"},
    "doctor": {"name": "Dr. Alex Morgan", "specialty": "Ophthalmology"},
    "visit": {
        "complaint": "ضعف في الرؤية", "history": "Diabetic",
        "examination": "", "diagnosis": "Cataract", "treatment": "Surgery",
        "notes": "", "follow_up_date": dt.date(2026, 12, 31),
        "va_od": "6/18", "va_os": "6/9", "bcva_od": "", "bcva_os": "",
        "iop_od": "16.0", "iop_os": "15.0", "ref_od": "", "ref_os": "",
    },
    "items": [
        {"medication": "Tobradex", "dose": "1 drop",
         "frequency": "4 times daily", "duration": "7 days", "notes": ""},
        {"medication": "دموع صناعية", "dose": "", "frequency": "",
         "duration": "", "notes": ""},
    ],
}


def _is_pdf(path):
    return path.read_bytes()[:5] == b"%PDF-"


def test_shape_leaves_english_alone_and_changes_arabic():
    assert d.shape("Hello") == "Hello"
    assert d.shape("") == ""
    assert d.shape(None) == ""
    assert d.shape("مرحبا") != "مرحبا"


def test_has_arabic():
    assert d.has_arabic("abc م")
    assert not d.has_arabic("abc 123")


@pytest.mark.parametrize("name", ["prescription_pdf", "medical_report_pdf"])
def test_visit_documents_are_made(tmp_path, name):
    path = tmp_path / "x.pdf"
    getattr(d, name)(INFO, DATA, str(path))
    assert _is_pdf(path)


def test_sick_leave_and_referral(tmp_path):
    sick = tmp_path / "s.pdf"
    d.sick_leave_pdf(
        INFO, DATA, str(sick),
        {"days": 3, "from_date": dt.date(2026, 12, 17),
         "include_diagnosis": True, "notes": ""})
    assert _is_pdf(sick)

    ref = tmp_path / "r.pdf"
    d.referral_pdf(INFO, DATA, str(ref),
                   {"to": "Dr. X", "specialty": "", "reason": "Laser",
                    "notes": ""})
    assert _is_pdf(ref)


def test_prescription_without_medicines_still_prints(tmp_path):
    path = tmp_path / "p.pdf"
    d.prescription_pdf(INFO, {**DATA, "items": []}, str(path))
    assert _is_pdf(path)


def test_very_long_text_goes_over_two_pages(tmp_path):
    long_visit = {**DATA["visit"], "history": "word " * 3000}
    path = tmp_path / "long.pdf"
    d.medical_report_pdf(INFO, {**DATA, "visit": long_visit}, str(path))
    assert path.read_bytes().count(b"/Type /Page\n") >= 2 \
        or path.read_bytes().count(b"/Type /Page") >= 3


def test_receipt_and_invoice(tmp_path):
    receipt = tmp_path / "r.pdf"
    d.receipt_pdf(INFO, {
        "number": "R-1", "date": "17/12/2026", "patient": {"name": "Ali"},
        "invoice_number": "INV-1", "amount": 100, "method": "Cash",
        "received_by": "rita", "total": 300, "paid_total": 100,
        "balance": 200}, str(receipt))
    assert _is_pdf(receipt)

    invoice = tmp_path / "i.pdf"
    d.invoice_pdf(INFO, {
        "number": "INV-1", "date": "17/12/2026", "status": "Partial",
        "patient": {"name": "Ali"},
        "items": [{"description": "Exam", "quantity": 1,
                   "unit_price": 300, "total_price": 300}],
        "total": 300, "paid": 100, "balance": 200,
        "payments": [{"date": "17/12/2026", "method": "Cash",
                      "amount": 100}]}, str(invoice))
    assert _is_pdf(invoice)
