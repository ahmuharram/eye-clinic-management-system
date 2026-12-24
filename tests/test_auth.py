import pytest

from backend.models.audit_log import AuditLog
from backend.security.session import get_current_user
from backend.services.auth_service import (
    authenticate_user,
    AuthenticationError,
    MAX_FAILED_ATTEMPTS
)
from backend.services.user_service import (
    create_user,
    update_user,
    delete_user
)

PASSWORD = "Strong123"


@pytest.fixture()
def admin(db):
    return create_user(
        db, None, "admin", PASSWORD, "Administrator"
    )


def test_first_user_can_be_created_without_login(db):
    user = create_user(db, None, "admin", PASSWORD, "Administrator")

    assert user.id is not None
    assert user.role == "Administrator"


def test_first_user_must_be_administrator(db):
    with pytest.raises(ValueError):
        create_user(db, None, "nurse", PASSWORD, "Receptionist")


def test_bootstrap_only_works_on_empty_table(db, admin):
    with pytest.raises(PermissionError):
        create_user(db, None, "second", PASSWORD, "Administrator")


def test_non_admin_cannot_create_users(db, admin):
    receptionist = create_user(db, admin, "rita", PASSWORD, "Receptionist")

    with pytest.raises(PermissionError):
        create_user(db, receptionist, "x", PASSWORD, "Doctor")


def test_weak_passwords_are_rejected(db):
    for bad in ["short1", "alllettersnodigit", "12345678"]:
        with pytest.raises(ValueError):
            create_user(db, None, "admin", bad, "Administrator")


def test_invalid_role_is_rejected(db, admin):
    with pytest.raises(ValueError):
        create_user(db, admin, "bob", PASSWORD, "Wizard")


def test_login_success_sets_session_user(db, admin):
    user = authenticate_user(db, "admin", PASSWORD)

    assert user is not None
    assert get_current_user().username == "admin"
    assert get_current_user().role == "Administrator"


def test_wrong_password_returns_none(db, admin):
    assert authenticate_user(db, "admin", "wrong") is None
    assert get_current_user() is None


def test_unknown_user_returns_none(db):
    assert authenticate_user(db, "nobody", "x") is None


def test_account_locks_after_too_many_failures(db, admin):
    for _ in range(MAX_FAILED_ATTEMPTS):
        assert authenticate_user(db, "admin", "wrong") is None

    # even the correct password is refused while locked
    with pytest.raises(AuthenticationError):
        authenticate_user(db, "admin", PASSWORD)


def test_disabled_account_cannot_log_in(db, admin):
    second_admin = create_user(db, admin, "boss", PASSWORD, "Administrator")
    update_user(db, admin, second_admin.id, "boss", "Administrator", False)

    with pytest.raises(AuthenticationError):
        authenticate_user(db, "boss", PASSWORD)


def test_cannot_deactivate_or_demote_last_admin(db, admin):
    # a second admin does the editing, then is disabled itself,
    # so `admin` is the only ACTIVE administrator left
    helper = create_user(db, admin, "helper", PASSWORD, "Administrator")
    update_user(db, admin, helper.id, "helper", "Administrator", False)

    with pytest.raises(ValueError, match="at least one active"):
        update_user(db, helper, admin.id, "admin", "Administrator", False)

    with pytest.raises(ValueError, match="at least one active"):
        update_user(db, helper, admin.id, "admin", "Doctor", True)


def test_cannot_deactivate_own_account(db, admin):
    with pytest.raises(ValueError, match="own account"):
        update_user(db, admin, admin.id, "admin", "Administrator", False)


def test_cannot_delete_own_account(db, admin):
    with pytest.raises(Exception, match="own account"):
        delete_user(db, admin, admin.id)


def test_cannot_delete_last_active_admin(db, admin):
    # a second, disabled admin may delete nobody; the active one is the last
    helper = create_user(db, admin, "helper", PASSWORD, "Administrator")
    update_user(db, admin, helper.id, "helper", "Administrator", False)

    with pytest.raises(ValueError, match="at least one active"):
        delete_user(db, helper, admin.id)


def test_login_is_written_to_audit_log(db, admin):
    authenticate_user(db, "admin", PASSWORD)

    actions = [row.action for row in db.query(AuditLog).all()]

    assert "USER_CREATED" in actions
    assert "LOGIN" in actions
