"""Signed, expiring links that prove control of an account's email address.

Nothing is stored. The signature covers the purpose, the account, the expiry
and the address; a reset link also covers the current password hash, so it
stops working the moment the password changes, which makes it single-use.
The key is derived from `SECRET_KEY` with its own label, like `signing.py`.
"""

from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import datetime, timedelta
from enum import StrEnum

from app.models.identity import User

_LABEL = b"bhashabench/account-link/v1"


class Purpose(StrEnum):
    RESET = "reset"
    VERIFY = "verify"


TTL = {Purpose.RESET: timedelta(hours=1), Purpose.VERIFY: timedelta(days=3)}


def _sign(secret: str, purpose: Purpose, user: User, expires: int) -> str:
    key = hmac.new(secret.encode("utf-8"), _LABEL, hashlib.sha256).digest()
    state = user.password_hash if purpose is Purpose.RESET else ""
    message = f"{purpose}|{user.id}|{expires}|{user.email}|{state}"
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).hexdigest()


def mint(secret: str, purpose: Purpose, user: User, *, now: datetime) -> str:
    expires = int((now + TTL[purpose]).timestamp())
    return f"{user.id.hex}.{expires}.{_sign(secret, purpose, user, expires)}"


def user_id_of(token: str) -> uuid.UUID | None:
    """Whose link this claims to be. Proves nothing; `valid` does."""
    try:
        return uuid.UUID(hex=token.split(".")[0])
    except ValueError:
        return None


def valid(secret: str, purpose: Purpose, user: User, token: str, *, now: datetime) -> bool:
    parts = token.split(".")
    if len(parts) != 3 or not (parts[1].isascii() and parts[1].isdigit()):
        return False
    expected = _sign(secret, purpose, user, int(parts[1][:15]))
    return hmac.compare_digest(expected.encode(), parts[2].encode()) and int(parts[1][:15]) > int(
        now.timestamp()
    )


__all__ = ["TTL", "Purpose", "mint", "user_id_of", "valid"]
