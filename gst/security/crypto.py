"""Encryption at rest for uploaded files, and keyed hashing for codes and tokens."""
from __future__ import annotations

import hashlib
import hmac
import secrets

from cryptography.fernet import Fernet, InvalidToken


class FileCipher:
    """Fernet (AES-128-CBC + HMAC-SHA256). One key from the environment in v1; rotation is v2 (D12)."""

    def __init__(self, key: str):
        self._fernet = Fernet(key.encode() if isinstance(key, str) else key)

    def encrypt(self, data: bytes) -> bytes:
        return self._fernet.encrypt(data)

    def decrypt(self, token: bytes) -> bytes:
        try:
            return self._fernet.decrypt(token)
        except InvalidToken as exc:
            raise ValueError("Stored file could not be decrypted (wrong key or corrupted)") from exc


def keyed_hash(secret_key: str, *parts: str) -> str:
    message = "\x1f".join(parts).encode("utf-8")
    return hmac.new(secret_key.encode("utf-8"), message, hashlib.sha256).hexdigest()


def constant_time_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def new_token() -> str:
    return secrets.token_urlsafe(32)


def new_otp(digits: int) -> str:
    return f"{secrets.randbelow(10 ** digits):0{digits}d}"
