import functools

from backend.security.session import get_current_user
from backend.utils.permissions import (
    has_permission,
    ALL_PERMISSIONS
)


def require_role(user, allowed_roles):

    if user is None:
        raise PermissionError(
            "You must be logged in."
        )

    if user.role not in allowed_roles:
        raise PermissionError(
            "You are not authorized to perform this action."
        )


def can(*permissions):
    """
    True if the logged-in user has at least one of the given
    permissions. Use it in the screens to hide or disable buttons:

        self.add_button.setVisible(can("doctors.create"))

    Hiding a button is only convenience. The real check is the
    @requires(...) decorator on the service function.
    """

    user = get_current_user()

    if user is None:
        return False

    return any(
        has_permission(user.role, permission)
        for permission in permissions
    )


def require_permission(*pages):
    """
    Raise PermissionError unless the logged-in user's role has at
    least one of the given permission names
    (see backend/utils/permissions.py).
    """

    user = get_current_user()

    if user is None:
        raise PermissionError(
            "You must be logged in."
        )

    if not any(has_permission(user.role, page) for page in pages):
        raise PermissionError(
            "You are not authorized to perform this action."
        )


def requires(*pages):
    """Decorator form of require_permission."""

    unknown = set(pages) - ALL_PERMISSIONS

    if unknown:
        raise ValueError(
            f"Unknown permission(s): {sorted(unknown)}"
        )

    def decorator(func):

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            require_permission(*pages)
            return func(*args, **kwargs)

        return wrapper

    return decorator