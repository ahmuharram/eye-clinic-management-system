import logging
import logging.handlers
import os

LOG_DIR = "logs"


def setup_logging():
    """
    Log to the console and to logs/eyeclinic.log (rotating, 1 MB x 5).

    The audit trail itself lives in the audit_log database table; these
    log lines are for troubleshooting.
    """

    os.makedirs(LOG_DIR, exist_ok=True)

    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    file_handler = logging.handlers.RotatingFileHandler(
        os.path.join(LOG_DIR, "eyeclinic.log"),
        maxBytes=1_000_000,
        backupCount=5,
        encoding="utf-8"
    )
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(file_handler)
    root.addHandler(console_handler)
