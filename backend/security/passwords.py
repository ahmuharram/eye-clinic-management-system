import bcrypt

MIN_PASSWORD_LENGTH = 8

# bcrypt only uses the first 72 bytes (newer versions reject longer input)
MAX_PASSWORD_BYTES = 72


def validate_password_strength(password: str) -> None:
    """Raise ValueError with a clear message if the password is too weak."""

    if not password or len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
        )

    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ValueError(
            "Password is too long (maximum 72 bytes)."
        )

    if not any(c.isalpha() for c in password):
        raise ValueError(
            "Password must contain at least one letter."
        )

    if not any(c.isdigit() for c in password):
        raise ValueError(
            "Password must contain at least one number."
        )


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()

    hashed = bcrypt.hashpw(
        password.encode("utf-8"),
        salt
    )

    return hashed.decode("utf-8")


def verify_password(
        plain_password: str,
        hashed_password: str
):
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8")
        )

    except ValueError:
        # Malformed hash or over-long password: treat as a failed login
        return False
