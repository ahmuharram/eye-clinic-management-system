"""
Finds out WHERE the program freezes.

While a FreezeWatch exists, a timer on the window thread notes the time
once per half second. A helper thread looks at that note: if the window
thread has been silent for more than `seconds`, the stacks of all threads
are written to  %APPDATA%\\EyeClinic\\freeze.log, again after 1 and 5
minutes if it stays stuck, and a line says when it came back.  Nothing is
written while the program is healthy.

The helper thread only takes a snapshot with sys._current_frames() while
holding the Python lock, which is safe.  (The first version used
faulthandler's dump_traceback_later, which reads the window thread's
frames without the lock and crashed python312.dll when the dump happened
while the program was running.)
"""

import sys
import threading
import time
import traceback
from datetime import datetime

from PyQt6.QtCore import QTimer

from backend.utils.app_config import config_dir

REPORT_AGAIN_AFTER = (60, 300)


class FreezeWatch:

    def __init__(self, parent, name, seconds=6):

        self.name = name
        self.seconds = seconds

        path = config_dir() / "freeze.log"

        # keep the file small
        try:
            if path.exists() and path.stat().st_size > 1_500_000:
                path.write_text("(older entries removed)\n", encoding="utf-8")
        except OSError:
            pass

        self._file = open(path, "a", encoding="utf-8", buffering=1)
        self._file.write(
            f"\n=== watching '{name}' since {datetime.now():%Y-%m-%d %H:%M:%S}\n"
        )

        self._main_id = threading.main_thread().ident
        self._beat_time = time.monotonic()
        self._stop = threading.Event()

        self.timer = QTimer(parent)
        self.timer.timeout.connect(self._beat)
        self.timer.start(500)

        self._thread = threading.Thread(
            target=self._watch, name="freeze-watch", daemon=True
        )
        self._thread.start()

    def _beat(self):

        self._beat_time = time.monotonic()

    def _watch(self):

        limits = [self.seconds] + list(REPORT_AGAIN_AFTER)
        reported = 0
        stuck_since = None

        while not self._stop.wait(1.0):

            age = time.monotonic() - self._beat_time

            if age < self.seconds:

                if reported and stuck_since is not None:
                    self._write(
                        f"--- {self.name}: responding again after about "
                        f"{time.monotonic() - stuck_since:.0f} s "
                        f"({datetime.now():%H:%M:%S})\n"
                    )

                reported = 0
                stuck_since = None
                continue

            if stuck_since is None:
                stuck_since = self._beat_time

            if reported < len(limits) and age >= limits[reported]:

                reported += 1
                self._dump(age)

    def _dump(self, age):

        names = {t.ident: t.name for t in threading.enumerate()}
        lines = [
            f"Window thread silent for {age:.0f} s "
            f"({datetime.now():%H:%M:%S})\n"
        ]

        for ident, frame in sys._current_frames().items():

            if ident == threading.get_ident():
                continue

            label = "main window thread" if ident == self._main_id \
                else names.get(ident, "thread")

            lines.append(f"Thread {ident:#x} ({label}) (most recent call last):\n")
            lines.extend(traceback.format_stack(frame))
            lines.append("\n")

        self._write("".join(lines))

    def _write(self, text):

        try:
            self._file.write(text)
        except (OSError, ValueError):
            pass

    def stop(self):

        self._stop.set()
        self.timer.stop()

        if self._thread.is_alive() and \
                threading.current_thread() is not self._thread:
            self._thread.join(2)

        try:
            self._file.close()
        except OSError:
            pass


_crash_file = None


def record_crashes():

    """
    Writes what the program was doing when it dies suddenly, to
    %APPDATA%\\EyeClinic\\crash.log:
      * a hard crash (the window just disappears) -> every thread's stack;
      * an error nobody caught -> the full traceback, then the old
        error handler still runs (dialogs and the normal log keep working).
    """

    global _crash_file

    import faulthandler
    import sys
    import time
    import traceback

    try:
        path = config_dir() / "crash.log"

        if path.exists() and path.stat().st_size > 1_000_000:
            path.write_text("(older entries removed)\n", encoding="utf-8")

        _crash_file = open(path, "a", encoding="utf-8", buffering=1)
        _crash_file.write(
            "\n=== started " + time.strftime("%Y-%m-%d %H:%M:%S") + "\n"
        )

        faulthandler.enable(file=_crash_file, all_threads=True)

    except Exception:
        return

    previous = sys.excepthook

    def hook(kind, value, trace):

        try:
            _crash_file.write(
                "\n--- uncaught error "
                + time.strftime("%H:%M:%S") + "\n"
                + "".join(traceback.format_exception(kind, value, trace))
            )
            _crash_file.flush()
        except Exception:
            pass

        previous(kind, value, trace)

    sys.excepthook = hook


def watch_whole_program(app, seconds=8):

    """
    Called once in main.py: watches the window thread for the whole run.
    Never raises: if the log cannot be written the program just runs
    without the watch.
    """

    record_crashes()

    try:
        watch = FreezeWatch(app, "whole program", seconds=seconds)
        app.aboutToQuit.connect(watch.stop)
        return watch

    except Exception:
        return None
