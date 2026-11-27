"""Encryption of stored secrets at rest (Fernet, with key rotation)."""
from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from stapel_core.secrets import get_secret

from .conf import integrations_settings

SECRET_NAME = "STAPEL_INTEGRATIONS_ENCRYPTION_KEY"


class EncryptionNotConfigured(Exception):
    """No usable key. Nothing is ever stored in the clear instead."""


class SecretUnreadable(Exception):
    """The stored secret was encrypted with a key that is no longer listed."""


def _keys() -> list:
    keys = integrations_settings.INTEGRATIONS_ENCRYPTION_KEYS
    if not keys:
        keys = get_secret(SECRET_NAME, default="") or ""
    if isinstance(keys, str):
        keys = keys.split(",")
    return [k.strip() for k in keys if k and k.strip()]


def _fernet() -> MultiFernet:
    keys = _keys()
    if not keys:
        raise EncryptionNotConfigured(f"set INTEGRATIONS_ENCRYPTION_KEYS or the secret {SECRET_NAME}")
    try:
        return MultiFernet([Fernet(k) for k in keys])
    except (ValueError, TypeError) as exc:
        raise EncryptionNotConfigured("an encryption key is not a Fernet key") from exc


def is_configured() -> bool:
    try:
        _fernet()
    except Exception:  # an unreachable secret store is "not configured" too
        return False
    return True


def encrypt(token: str) -> str:
    return _fernet().encrypt(token.encode("utf-8")).decode("ascii")


def decrypt(stored: str) -> str:
    try:
        return _fernet().decrypt(stored.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise SecretUnreadable("the stored secret cannot be decrypted") from exc


def rotate(stored: str) -> str:
    """*stored* re-encrypted with the newest key."""
    try:
        return _fernet().rotate(stored.encode("ascii")).decode("ascii")
    except InvalidToken as exc:
        raise SecretUnreadable("the stored secret cannot be decrypted") from exc
