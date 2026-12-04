"""Self-check for the encryption helper (build guide 06, step 1).

Drives the cipher directly: the guide requires this proof before any endpoint
exists. Every later key test goes through the HTTP API.
"""

import pytest

from app.crypto import decrypt, encrypt
from app.errors import AppError


@pytest.fixture()
def test_key(monkeypatch: pytest.MonkeyPatch, settings) -> str:
    """Use the suite's throwaway key, never the local one."""
    monkeypatch.setattr("app.crypto.get_settings", lambda: settings)
    return settings.encryption_key


def test_encrypt_returns_new_ciphertext_and_round_trips(test_key: str) -> None:
    first = encrypt("secret")
    second = encrypt("secret")

    assert first != second          # fresh IV each time
    assert first != "secret"
    assert decrypt(first) == "secret"
    assert decrypt(second) == "secret"


def test_tampered_ciphertext_raises_a_plain_error(test_key: str) -> None:
    ciphertext = encrypt("secret")
    tampered = ("A" if ciphertext[0] != "A" else "B") + ciphertext[1:]

    with pytest.raises(AppError) as caught:
        decrypt(tampered)

    error = caught.value
    assert error.code == "key_unreadable"
    assert error.status == 500
    assert error.message.strip()
    assert ciphertext not in error.message