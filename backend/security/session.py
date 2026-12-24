from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class SessionUser:
    """
    Small snapshot of the logged-in user.

    It is a plain object (not a database row) so it keeps working after
    the database session that loaded the user has been closed.
    """

    id: int
    username: str
    role: str


_current_user: Optional[SessionUser] = None


def set_current_user(user) -> None:
    global _current_user

    _current_user = SessionUser(
        id=user.id,
        username=user.username,
        role=user.role
    )


def get_current_user() -> Optional[SessionUser]:
    return _current_user


def clear_current_user() -> None:
    global _current_user

    _current_user = None
