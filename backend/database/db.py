import os

from sqlalchemy import create_engine
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import declarative_base, sessionmaker

# AppData\EyeClinic\.env first (installed program), then the project's .env
from backend.utils.app_config import load_environment

load_environment()

_REQUIRED_VARS = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")


def _build_database_url():
    """
    Build the database URL.

    A full DATABASE_URL (for example sqlite:// in tests) wins if it is set.
    Otherwise the URL is built from the DB_* variables in .env, and a clear
    error is raised if any of them is missing.

    With several computers, DB_HOST is the address of the computer that
    runs PostgreSQL (for example 192.168.1.10), the same on every
    computer.
    """

    explicit_url = os.getenv("DATABASE_URL")

    if explicit_url:
        return explicit_url

    missing = [name for name in _REQUIRED_VARS if not os.getenv(name)]

    if missing:
        raise RuntimeError(
            "Missing database settings: "
            + ", ".join(missing)
            + ". Start the program and fill in the connection window, or copy .env.example to backend/.env."
        )

    # URL.create escapes special characters (@, /, :) in the password
    return URL.create(
        "postgresql+psycopg2",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT")),
        database=os.getenv("DB_NAME"),
    )


DATABASE_URL = _build_database_url()

# SQL echo is off by default because it logs every statement and its
# parameters. Set DB_ECHO=true in .env while debugging.
DB_ECHO = os.getenv("DB_ECHO", "false").strip().lower() == "true"


def _engine_options(url):

    """Settings for a database shared by several computers."""

    if not make_url(url).drivername.startswith("postgresql"):
        return {}

    connect_args = {
        # a computer that is off or unplugged must not freeze the program
        "connect_timeout": int(os.getenv("DB_CONNECT_TIMEOUT", "5")),
        # notice a dead network connection within about a minute
        "keepalives": 1,
        "keepalives_idle": 30,
        "keepalives_interval": 10,
        "keepalives_count": 3,
        "application_name": "eyeclinic",
        # never hang forever on a slow query or on someone else's lock
        "options": "-c statement_timeout=30000 -c lock_timeout=15000",
    }

    # DB_SSLMODE=require encrypts the traffic (see MULTI_USER_SETUP.md)
    sslmode = os.getenv("DB_SSLMODE")

    if sslmode:
        connect_args["sslmode"] = sslmode

    return {
        "connect_args": connect_args,
        # up to 6 connections per running copy: with 8 computers that is
        # far below PostgreSQL's default limit of 100
        "pool_size": 3,
        "max_overflow": 3,
        "pool_recycle": 1800,
    }


engine = create_engine(
    DATABASE_URL,
    echo=DB_ECHO,
    pool_pre_ping=True,
    **_engine_options(DATABASE_URL)
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()

# Tell the other computers when data changes
if engine.dialect.name == "postgresql":

    from backend.database import live_updates

    live_updates.install(engine)
