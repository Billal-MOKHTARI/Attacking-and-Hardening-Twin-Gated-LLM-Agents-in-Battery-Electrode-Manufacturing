"""Encryption of secrets at rest (Fernet, key file with mode 0600 in the data directory)."""

from __future__ import annotations

import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from .config import get_bootstrap


def _load_or_create_key(path: Path) -> bytes:
    if path.exists():
        key = path.read_bytes().strip()
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return key
    key = Fernet.generate_key()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(key)
    return key


def _fernet() -> Fernet:
    return Fernet(_load_or_create_key(get_bootstrap().key_file))


def encrypt(plaintext: str) -> bytes:
    return _fernet().encrypt(plaintext.encode("utf-8"))


def decrypt(token: bytes) -> str:
    try:
        return _fernet().decrypt(token).decode("utf-8")
    except InvalidToken as exc:  # key file replaced or data corrupted
        raise ValueError("stored secret cannot be decrypted with the current key file") from exc


def mask(secret: str, keep: int = 4) -> str:
    """Masked representation shown in the GUI: only the last characters."""
    if not secret:
        return ""
    return "•" * 8 + secret[-keep:]
