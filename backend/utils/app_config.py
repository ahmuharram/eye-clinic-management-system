"""
Where the program keeps its database settings, and how to check them.

Settings file (same on every computer):
    Windows:  %APPDATA%\\EyeClinic\\.env
    Anywhere: the .env next to the project (used while developing)

The settings file in AppData wins when both exist, and it is outside the
program folder so installing a new version never erases it.
"""

import os
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

APP_NAME = "EyeClinic"

DB_KEYS = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")


def config_dir():

    base = os.environ.get("APPDATA")

    folder = (Path(base) if base else Path.home() / ".config") / APP_NAME

    folder.mkdir(parents=True, exist_ok=True)

    return folder


def env_path():

    return config_dir() / ".env"


def load_environment():

    """Read the settings file(s) into the environment. Safe to call twice."""

    path = env_path()

    if path.is_file():
        load_dotenv(path, override=False, interpolate=False)

    # the project's own .env (development)
    load_dotenv(interpolate=False)


def database_settings_present():

    if os.getenv("DATABASE_URL"):
        return True

    return all(os.getenv(key) for key in DB_KEYS)


def current_settings():

    return {
        "host": os.getenv("DB_HOST", ""),
        "port": os.getenv("DB_PORT", "5432"),
        "name": os.getenv("DB_NAME", ""),
        "user": os.getenv("DB_USER", ""),
        "password": os.getenv("DB_PASSWORD", ""),
    }


def _quote(value):

    # single quotes: no ${...} expansion; only \ and ' need an escape
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def validate(host, port, name, user, password):

    """The cleaned values, or ValueError with a readable text."""

    host = (host or "").strip()
    name = (name or "").strip()
    user = (user or "").strip()
    password = password or ""

    if not host or any(ch.isspace() for ch in host):
        raise ValueError("Enter the server address, for example 192.168.1.10.")

    try:
        port = int(str(port).strip())
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise ValueError("The port must be a number (usually 5432).")

    if not name:
        raise ValueError("Enter the database name.")

    if not user:
        raise ValueError("Enter the database user.")

    if not password:
        raise ValueError("Enter the database password.")

    if "\n" in password or "\r" in password:
        raise ValueError("The password cannot contain a new line.")

    return host, port, name, user, password


def save_settings(host, port, name, user, password):

    """
    Write the five DB_* settings to the AppData file. Other lines in the
    file (for example PG_BIN_DIR) are kept.
    """

    host, port, name, user, password = validate(
        host, port, name, user, password
    )

    path = env_path()

    new = {
        "DB_HOST": host,
        "DB_PORT": str(port),
        "DB_NAME": name,
        "DB_USER": user,
        "DB_PASSWORD": password,
    }

    kept = []

    if path.is_file():

        for line in path.read_text(encoding="utf-8").splitlines():

            key = line.split("=", 1)[0].strip()

            if key not in new:
                kept.append(line)

    lines = kept + [f"{key}={_quote(value)}" for key, value in new.items()]

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    os.environ.update(new)

    # the full URL of an old run would win over the new values
    os.environ.pop("DATABASE_URL", None)

    return path


def read_saved_settings():

    """What the AppData file holds (for tests and the settings window)."""

    path = env_path()

    return dotenv_values(path, interpolate=False) if path.is_file() else {}


def friendly_error(error):

    text = str(error).strip().splitlines()[0] if str(error).strip() else ""
    low = text.lower()

    if "password authentication failed" in low:
        return "The user or password is wrong."

    if "no pg_hba.conf entry" in low:
        return ("The server refused this computer. Add this computer's "
                "network to pg_hba.conf on the server and restart "
                "PostgreSQL.")

    if "does not exist" in low and "database" in low:
        return "That database name does not exist on the server."

    if "timeout" in low or "could not connect" in low or "refused" in low \
            or "could not translate host" in low or "unreachable" in low:
        return ("Cannot reach the server. Check that the server computer "
                "is on, the address is right, and the firewall allows "
                "port 5432.")

    return text or "Unknown connection problem."


def test_connection(host, port, name, user, password, timeout=5):

    """
    ("ok" | "warn" | "error", message). Never raises.
    """

    try:
        import psycopg2
    except ImportError:
        return "error", "The database driver (psycopg2) is not installed."

    try:
        connection = psycopg2.connect(
            host=host, port=int(port), dbname=name, user=user,
            password=password, connect_timeout=timeout,
            application_name="eyeclinic-setup",
        )

    except Exception as error:
        return "error", friendly_error(error)

    try:

        with connection.cursor() as cursor:

            cursor.execute("SELECT to_regclass('public.patients')")

            has_tables = cursor.fetchone()[0] is not None

        if not has_tables:
            return "warn", (
                "Connected to the server, but this database has no clinic "
                "tables. Check the database name."
            )

        return "ok", "Connected. The clinic database was found."

    except Exception as error:
        return "error", friendly_error(error)

    finally:
        connection.close()


def test_current_connection():

    """Test the settings that are in the environment right now."""

    if os.getenv("DATABASE_URL"):
        return "ok", "Using DATABASE_URL."

    s = current_settings()

    try:
        return test_connection(
            s["host"], s["port"], s["name"], s["user"], s["password"]
        )
    except Exception as error:
        return "error", friendly_error(error)
