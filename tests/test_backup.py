import os
from pathlib import Path

import pytest

from backend.services import backup_service as bs


class _Url:
    drivername = "postgresql+psycopg2"
    host = "localhost"
    port = 5432
    username = "clinic"
    password = "s3cret@/:"
    database = "eyeclinic"


@pytest.fixture()
def fake_pg(monkeypatch, tmp_path):
    calls = []

    monkeypatch.setattr(bs, "_connection", lambda: _Url())
    monkeypatch.setattr(bs, "find_pg_tool", lambda name: name)

    def fake_run(arguments):
        calls.append(arguments)
        if arguments[0] == "pg_dump":
            Path(arguments[arguments.index("-f") + 1]).write_bytes(b"data")
        return None

    monkeypatch.setattr(bs, "_run", fake_run)
    monkeypatch.setattr(bs, "default_backup_dir", lambda: tmp_path / "safe")
    (tmp_path / "safe").mkdir()
    return calls


def test_backup_command_has_no_password(db, login_as, fake_pg, tmp_path):
    login_as("Administrator")

    path = bs.create_backup(db, tmp_path / "x")

    assert path.suffix == ".backup" and path.is_file()
    command = fake_pg[0]
    assert "-Fc" in command and "eyeclinic" in command
    assert not any("s3cret" in part for part in command)


def test_receptionist_cannot_back_up_or_restore(db, login_as, tmp_path):
    login_as("Receptionist")

    with pytest.raises(PermissionError):
        bs.create_backup(db, tmp_path / "x")

    with pytest.raises(PermissionError):
        bs.restore_backup(db, tmp_path / "x.backup")


def test_auto_backup_keeps_only_newest(db, login_as, fake_pg, tmp_path):
    login_as("Administrator")

    folder = tmp_path / "auto"
    folder.mkdir()
    for day in range(1, 6):
        (folder / f"auto_2026-01-0{day}_00-00-00.backup").write_bytes(b"x")

    bs.auto_backup(db, folder, keep=3)

    names = sorted(p.name for p in folder.glob("auto_*.backup"))
    assert len(names) == 3 and names[0] != "auto_2026-01-01_00-00-00.backup"


def test_restore_makes_safety_copy_first(db, login_as, fake_pg, tmp_path,
                                         monkeypatch):
    login_as("Administrator")
    monkeypatch.setattr(bs.database.engine, "dispose", lambda: None)
    monkeypatch.setattr(bs.database, "SessionLocal", lambda: db)

    source = tmp_path / "old.backup"
    source.write_bytes(b"x")

    safety = bs.restore_backup(db, source)

    kinds = [c[0] + (":" + c[1] if c[1] == "--list" else "") for c in fake_pg]
    assert kinds[0] == "pg_restore:--list"
    assert kinds[1] == "pg_dump"
    assert kinds[-1] == "pg_restore"
    assert "--single-transaction" in fake_pg[-1]
    assert safety.name.startswith("before_restore_")


def test_missing_file_is_refused(db, login_as, fake_pg, tmp_path):
    login_as("Administrator")

    with pytest.raises(bs.BackupError):
        bs.restore_backup(db, tmp_path / "nope.backup")