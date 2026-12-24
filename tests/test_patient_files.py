import io

import pytest
from PIL import Image

from backend.models.patient import Patient
from backend.services.file_service import (
    add_file, count_files, delete_file, get_file, list_files, shrink_image,
)


def picture(size=(3000, 2000), fmt="JPEG", mode="RGB"):
    out = io.BytesIO()
    Image.effect_noise(size, 80).convert(mode).save(out, fmt)
    return out.getvalue()


@pytest.fixture()
def patient(db, login_as):
    login_as("Administrator")
    p = Patient(patient_code="P1", first_name="Sara", last_name="A", phone="1")
    db.add(p); db.commit()
    return p


def test_big_photo_is_shrunk(db, patient):
    raw = picture()
    record = add_file(db, patient.id, "scan.jpeg", raw, "X-ray", "R", "left side")
    assert record.size < len(raw) and record.size <= 1_300_000
    name, mime, data = get_file(db, record.id)
    assert mime == "image/jpeg" and name == "scan.jpg"
    assert max(Image.open(io.BytesIO(data)).size) <= 1800
    rows = list_files(db, patient.id)
    assert rows[0]["kind"] == "X-ray" and rows[0]["eye"] == "R"
    assert "data" not in rows[0]
    assert count_files(db, patient.id) == 1


def test_png_with_transparency_stays_png(db, patient):
    out = io.BytesIO()
    Image.new("RGBA", (50, 50), (255, 0, 0, 10)).save(out, "PNG")
    record = add_file(db, patient.id, "a.png", out.getvalue(), "Photos")
    assert get_file(db, record.id)[1] == "image/png"


def test_pdf_kept_as_is(db, patient):
    pdf = b"%PDF-1.4\n" + b"x" * 100
    record = add_file(db, patient.id, "lab.pdf", pdf, "Lab results")
    assert get_file(db, record.id)[2] == pdf


def test_bad_files_refused(db, patient):
    with pytest.raises(Exception, match="only pictures"):
        add_file(db, patient.id, "virus.exe", b"MZ", "Other")
    with pytest.raises(Exception, match="not a real PDF"):
        add_file(db, patient.id, "fake.pdf", b"hello", "Other")
    with pytest.raises(Exception, match="not a readable picture"):
        add_file(db, patient.id, "fake.jpg", b"not a picture", "Other")
    with pytest.raises(Exception, match="empty"):
        add_file(db, patient.id, "e.jpg", b"", "Other")
    with pytest.raises(Exception, match="too big"):
        add_file(db, patient.id, "big.pdf", b"%PDF" + b"0" * (11 * 1024 * 1024), "Other")
    with pytest.raises(Exception, match="Patient not found"):
        add_file(db, 999, "a.jpg", picture((10, 10)), "Other")
    assert count_files(db, patient.id) == 0


def test_path_in_name_is_cut_and_kind_defaults(db, patient):
    record = add_file(db, patient.id, "C:\\secret\\..\\x.png", picture((20, 20), "PNG"), "Nonsense", "Z")
    assert "\\" not in record.filename and "/" not in record.filename
    assert record.kind == "Other" and record.eye is None


def test_delete_and_roles(db, patient, login_as):
    record = add_file(db, patient.id, "a.jpg", picture((20, 20)), "Other")
    login_as("Doctor")
    assert len(list_files(db, patient.id)) == 1
    add_file(db, patient.id, "b.jpg", picture((20, 20)), "Other")
    with pytest.raises(Exception):
        delete_file(db, record.id)
    login_as("Accountant")
    with pytest.raises(Exception):
        list_files(db, patient.id)
    with pytest.raises(Exception):
        add_file(db, patient.id, "c.jpg", picture((20, 20)), "Other")
    login_as("Receptionist")
    delete_file(db, record.id)
    with pytest.raises(Exception, match="no longer exists"):
        get_file(db, record.id)
    assert count_files(db, patient.id) == 1


def test_shrink_rejects_garbage():
    with pytest.raises(Exception):
        shrink_image(b"zzz")
