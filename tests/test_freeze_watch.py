import os
import sys
import time

import pytest

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from frontend import freeze_watch


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_a_blocked_window_thread_is_written_to_the_log(app, tmp_path, monkeypatch):
    monkeypatch.setattr(freeze_watch, "config_dir", lambda: tmp_path)
    watch = freeze_watch.FreezeWatch(app, "test", seconds=1)
    app.processEvents()
    time.sleep(2.5)                      # the window thread is blocked here
    watch.stop()
    text = (tmp_path / "freeze.log").read_text(encoding="utf-8")
    assert "Thread" in text and "test_a_blocked_window_thread" in text


def test_recovery_is_logged(app, tmp_path, monkeypatch):
    monkeypatch.setattr(freeze_watch, "config_dir", lambda: tmp_path)
    watch = freeze_watch.FreezeWatch(app, "test", seconds=1)
    app.processEvents()
    time.sleep(2.2)
    end = time.time() + 2.5               # window thread works again
    while time.time() < end:
        app.processEvents()
        time.sleep(0.05)
    watch.stop()
    text = (tmp_path / "freeze.log").read_text(encoding="utf-8")
    assert "responding again" in text


def test_a_healthy_program_writes_nothing(app, tmp_path, monkeypatch):
    monkeypatch.setattr(freeze_watch, "config_dir", lambda: tmp_path)
    watch = freeze_watch.FreezeWatch(app, "test", seconds=2)
    end = time.time() + 2.5
    while time.time() < end:
        app.processEvents()
        time.sleep(0.05)
    watch.stop()
    text = (tmp_path / "freeze.log").read_text(encoding="utf-8")
    assert "Thread" not in text


def test_big_log_is_cut(app, tmp_path, monkeypatch):
    monkeypatch.setattr(freeze_watch, "config_dir", lambda: tmp_path)
    (tmp_path / "freeze.log").write_text("x" * 2_000_000)
    watch = freeze_watch.FreezeWatch(app, "test", seconds=5)
    watch.stop()
    assert (tmp_path / "freeze.log").stat().st_size < 10_000


def test_crash_log_records_uncaught_errors(tmp_path, monkeypatch):
    import sys
    monkeypatch.setattr(freeze_watch, "config_dir", lambda: tmp_path)
    seen = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: seen.append(a))
    freeze_watch.record_crashes()
    try:
        raise ValueError("boom for test")
    except ValueError:
        sys.excepthook(*sys.exc_info())
    text = (tmp_path / "crash.log").read_text(encoding="utf-8")
    assert "boom for test" in text and seen
    import faulthandler
    faulthandler.disable()
