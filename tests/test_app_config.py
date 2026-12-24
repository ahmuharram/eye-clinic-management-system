import pytest
from dotenv import dotenv_values

from backend.utils import app_config


@pytest.fixture()
def appdata(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    for key in app_config.DB_KEYS + ("DATABASE_URL",):
        monkeypatch.delenv(key, raising=False)
    return tmp_path


def test_settings_go_to_appdata_and_back(appdata):
    path = app_config.save_settings(
        "192.168.1.10", "5432", "clinic", "clinic_app", "secret")

    assert path == appdata / "EyeClinic" / ".env"

    saved = dotenv_values(path, interpolate=False)
    assert saved["DB_HOST"] == "192.168.1.10"
    assert saved["DB_NAME"] == "clinic"
    assert app_config.database_settings_present()


@pytest.mark.parametrize("password", [
    "plain", "with space", "it's", 'say "hi"', "back\\slash", "a$b${HOME}c",
    "#hash", "p@ss:word/x", "ünïcode-كلمة",
])
def test_awkward_passwords_survive(appdata, password):
    path = app_config.save_settings("h", 5432, "d", "u", password)

    assert dotenv_values(path, interpolate=False)["DB_PASSWORD"] == password


def test_other_lines_in_the_file_are_kept(appdata):
    folder = appdata / "EyeClinic"
    folder.mkdir()
    (folder / ".env").write_text(
        "PG_BIN_DIR=C:\\Program Files\\PostgreSQL\\16\\bin\n"
        "DB_HOST=old\n", encoding="utf-8")

    app_config.save_settings("new", 5432, "d", "u", "p")

    saved = dotenv_values(folder / ".env", interpolate=False)
    assert saved["PG_BIN_DIR"].startswith("C:")
    assert saved["DB_HOST"] == "new"


@pytest.mark.parametrize("args", [
    ("", 5432, "d", "u", "p"),
    ("has space", 5432, "d", "u", "p"),
    ("h", "abc", "d", "u", "p"),
    ("h", 70000, "d", "u", "p"),
    ("h", 5432, "", "u", "p"),
    ("h", 5432, "d", "", "p"),
    ("h", 5432, "d", "u", ""),
])
def test_bad_values_are_refused(appdata, args):
    with pytest.raises(ValueError):
        app_config.save_settings(*args)


def test_missing_settings_are_detected(appdata):
    assert not app_config.database_settings_present()


def test_friendly_errors():
    f = app_config.friendly_error
    assert "password is wrong" in f(Exception(
        'FATAL:  password authentication failed for user "x"'))
    assert "pg_hba" in f(Exception("no pg_hba.conf entry for host"))
    assert "database name" in f(Exception('database "zzz" does not exist'))
    assert "Cannot reach" in f(Exception(
        "connection to server at 1.2.3.4 failed: timeout expired"))


def test_unreachable_server_is_reported_not_raised():
    level, text = app_config.test_connection(
        "127.0.0.1", 1, "d", "u", "p", timeout=1)

    assert level == "error"
    assert text
