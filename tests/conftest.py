import os

# Must be set before anything imports backend.database.db, so the tests
# never touch the real PostgreSQL database.
os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database.db import Base
import backend.models  # noqa: F401  (registers all tables)

from backend.security.session import (
    set_current_user,
    clear_current_user,
    SessionUser
)


@pytest.fixture()
def db():
    """A fresh in-memory database for every test."""

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    Base.metadata.create_all(engine)

    session = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False
    )()

    yield session

    session.close()
    engine.dispose()


@pytest.fixture(autouse=True)
def no_login_between_tests():
    clear_current_user()
    yield
    clear_current_user()


@pytest.fixture()
def login_as():
    """login_as("Receptionist") acts as a logged-in user with that role."""

    def _login(role, user_id=1, username="tester"):
        set_current_user(
            SessionUser(id=user_id, username=username, role=role)
        )

    return _login
