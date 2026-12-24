import zipfile

from backend.services import feedback_service as fb


def test_secrets_are_blanked():
    text = ("connect postgresql://clinic:Secr3t!@10.0.0.5/db\n"
            "password = hunter2\nPASSWD: abc\napi_key=XYZ\nnormal line")
    out = fb.redact(text)
    assert "Secr3t" not in out and "hunter2" not in out and "abc" not in out and "XYZ" not in out
    assert "postgresql://clinic:***@10.0.0.5/db" in out and "normal line" in out


def test_bundle_has_the_right_files_and_nothing_secret(db, login_as, tmp_path, monkeypatch):
    login_as("Administrator")
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "app.log").write_text("read ok\npassword=logpass\n")
    (cfg / "freeze.log").write_text("frozen at x")
    (cfg / "login.json").write_text('{"password": "jsonpass"}')
    (cfg / ".env").write_text("DB_PASSWORD=dbpass")
    monkeypatch.setattr(fb, "config_dir", lambda: cfg)

    path = fb.make_bundle(db, "It froze when I pressed Print", folder=tmp_path)

    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        text = "".join(z.read(n).decode() for n in names)

    assert "what_happened.txt" in names and "database_check.txt" in names
    assert "logs/app.log" in names and "logs/freeze.log" in names
    assert not any("json" in n or ".env" in n for n in names)
    assert "logpass" not in text and "jsonpass" not in text and "dbpass" not in text
    assert "It froze when I pressed Print" in text and "Computer:" in text


def test_missing_tables_are_reported(db, login_as):
    login_as("Administrator")
    report = fb.health_report(db)
    assert "Tables the program expects" in report


def test_whatsapp_link_goes_to_the_developer(db, login_as, monkeypatch):
    login_as("Administrator")
    monkeypatch.setattr(fb, "DEVELOPER_WHATSAPP", "491234567890")
    url = fb.whatsapp_url("It froze & stopped", "C:/Users/x/Desktop/a.zip")
    assert url.startswith("https://wa.me/491234567890?text=")
    assert "%26" in url and " " not in url and "a.zip" in url


def test_no_developer_number_means_no_link(db, login_as, monkeypatch):
    login_as("Administrator")
    monkeypatch.setattr(fb, "DEVELOPER_WHATSAPP", "")
    assert fb.whatsapp_url("It froze", "C:/Users/x/Desktop/a.zip") == ""
