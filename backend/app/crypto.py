"""Encrypt and decrypt Tenant model API keys at rest (conventions §7).

The master key lives in ``ENCRYPTION_KEY`` and never leaves the backend.
Ciphertext is safe for a text column and is never returned to a browser or
written to a log.
"""

from cryptography.fernet import Fernet
from cryptography.fernet import InvalidToken

from app.config import get_settings
from app.errors import AppError

_UNREADABLE_MESSAGE = "The saved API key cannot be read. Please enter the key again."


def _cipher() -> Fernet:
    """A fresh cipher per call. The key can change between calls in tests."""
    return Fernet(get_settings().encryption_key.encode("ascii"))


def encrypt(plain: str) -> str:
    """Lock a secret. Safe to store in a text column."""
    return _cipher().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt(ciphertext: str) -> str:
    """Unlock a secret. Never echo the ciphertext in the error."""
    try:
        return _cipher().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        # Wrong master key, edited row, or a malformed token. All the same to
        # the caller, and none of it is safe to repeat back.
        raise AppError("key_unreadable", _UNREADABLE_MESSAGE, 500) from None