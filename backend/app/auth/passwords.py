"""Password hashing (argon2id) and policy.

Policy is length only (10-128): composition rules push people to predictable
substitutions, while length is what actually raises the cost of guessing.
"""
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

MIN_LENGTH = 10
MAX_LENGTH = 128

# PasswordHasher() defaults are argon2id with the library's current recommended parameters.
_hasher = PasswordHasher()

# Hashed with the same parameters as real hashes, so verifying against it costs the same time.
_DUMMY_HASH = _hasher.hash("groundx-dummy-password-for-timing-equalisation")


class PasswordPolicyError(ValueError):
    pass


def validate_password(password: str) -> None:
    if not (MIN_LENGTH <= len(password) <= MAX_LENGTH):
        raise PasswordPolicyError(
            f"password must be between {MIN_LENGTH} and {MAX_LENGTH} characters"
        )


def hash_password(password: str, hasher: PasswordHasher | None = None) -> str:
    return (hasher or _hasher).hash(password)


def verify_password(password_hash: str, password: str, hasher: PasswordHasher | None = None) -> bool:
    try:
        return (hasher or _hasher).verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str, hasher: PasswordHasher | None = None) -> bool:
    return (hasher or _hasher).check_needs_rehash(password_hash)


def verify_dummy(password: str) -> None:
    """Burn one verification so an unknown email takes as long as a wrong password."""
    verify_password(_DUMMY_HASH, password)
