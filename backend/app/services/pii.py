"""PII masking for anything shown in run history, approvals and logs (data stays raw only inside the engine)."""
from __future__ import annotations

import re
from typing import Any

EMAIL = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
CARD = re.compile(r"\b(?:\d[ -]?){12,15}(\d{4})\b")
SSN = re.compile(r"\b\d{3}[- ]\d{2,3}[- ](\d{3,4})\b")
PHONE = re.compile(r"(?<!\d)(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]?\d{3}[ .-]?(\d{4})(?!\d)")
SENSITIVE_KEYS = {"ssn", "sin", "password", "secret", "token", "iban", "card_number", "dob", "date_of_birth"}


def mask_text(s: str) -> str:
    s = EMAIL.sub(lambda m: f"{m.group(1)}***@{m.group(2)}", s)
    s = CARD.sub(lambda m: f"**** **** **** {m.group(1)}", s)
    s = SSN.sub(lambda m: f"***-***-{m.group(1)}", s)
    s = PHONE.sub(lambda m: f"***-***-{m.group(1)}", s)
    return s


def mask(value: Any, key: str | None = None) -> Any:
    if key and key.lower() in SENSITIVE_KEYS and value not in (None, ""):
        return "[redacted]"
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, dict):
        return {k: mask(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [mask(v) for v in value]
    return value
