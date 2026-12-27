"""Redaction of secrets and personal data.

Everything the tool prints or stores (subprocess output, logcat, reports) goes
through :func:`redact`. Secret values come from environment variables whose
*names* are configured (`*_env` fields); their values are registered here and
never written anywhere.
"""

from __future__ import annotations

import os
import re
import threading
from collections.abc import Iterable

MIN_SECRET_LEN = 4

_lock = threading.Lock()
_registered: set[str] = set()

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # JSON Web Tokens: three base64url segments, the first one a JSON header.
    (re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}"), "[REDACTED:jwt]"),
    # Authorization: Bearer <token>
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 [REDACTED:token]"),
    # E-mail addresses
    (
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b"),
        "[REDACTED:email]",
    ),
    # International phone numbers (+CC ...)
    (
        re.compile(r"(?<![\w+])\+\d{1,3}[ -]?\d{2,4}[ -]?\d{3,4}[ -]?\d{3,4}(?!\w)"),
        "[REDACTED:phone]",
    ),
    # Egyptian mobile numbers (01X XXXX XXXX)
    (re.compile(r"(?<!\d)01[0125]\d{8}(?!\d)"), "[REDACTED:phone]"),
]


def register(value: str | None) -> None:
    """Register a secret value so it is masked in every later :func:`redact` call."""
    if value is None:
        return
    value = value.strip()
    if len(value) < MIN_SECRET_LEN:
        return
    with _lock:
        _registered.add(value)


def register_env(names: Iterable[str]) -> list[str]:
    """Register the values of the given environment variables. Returns the names that were set."""
    found: list[str] = []
    for name in names:
        value = os.environ.get(name)
        if value:
            register(value)
            found.append(name)
    return found


def clear_registered() -> None:
    """Forget all registered values (used by tests)."""
    with _lock:
        _registered.clear()


def redact(text: str) -> str:
    """Return *text* with registered secrets, JWTs, bearer tokens, e-mails and phones masked."""
    if not text:
        return text
    with _lock:
        secrets = sorted(_registered, key=len, reverse=True)
    for secret in secrets:
        text = text.replace(secret, "[REDACTED]")
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text
