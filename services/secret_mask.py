"""P0 25.12.2026 — каноническая проверка маски секрета и редакция секретов.

Маска сохранённого ключа (`••••••••last4`) — исключительно визуальный
представитель состояния: она не может стать значением ключа и не должна
уходить провайдеру. Детектор общий для всех write/probe путей backend'а;
frontend зеркалит то же правило (прогоны маски из 4+ символов U+2022).
"""
from __future__ import annotations

import re

SECRET_MASK_BULLET = "\u2022"


def secret_tail(value) -> str | None:
    """A last-four hint must never reproduce a complete short credential."""
    text = str(value or "").strip()
    return text[-4:] if len(text) > 4 and not is_secret_mask_value(text) else None


SECRET_MASK_HINT_RU = (
    "Поле содержит маску сохранённого секрета — введите значение ключа заново")
_MASK_RUN_RE = re.compile(r"\u2022{4,}")

# R17: те же классы секретов, что и в llm_client/log_ring; отдельный
# модуль нужен, чтобы provider_routing не импортировал тяжёлый llm_client
# и не возникало циклических зависимостей.
_BEARER_RE = re.compile(r"(\bBearer\s+)[^\s,}\"']+", re.IGNORECASE)
_BASIC_RE = re.compile(r"(\bBasic\s+)[^\s,}\"']+", re.IGNORECASE)
_SECRET_PAIR_RE = re.compile(
    r"(\b(?:api[\s_-]?key|key|token|secret|authorization)\b)"
    r"(\s*\"?\s*[:=]\s*\"?)(?!Bearer\b|Basic\b)([^\"\s,}]{4,})",
    re.IGNORECASE)
_SECRET_VALUE_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:sk|gsk|tvly|xoxb|or)[_-][A-Za-z0-9_-]{6,}",
    re.IGNORECASE)


def is_secret_mask_value(value) -> bool:
    """True, если строка содержит визуальную маску ключа (4+ символов •)."""
    return isinstance(value, str) and bool(_MASK_RUN_RE.search(value))


def clean_secret_str(value) -> str:
    """Строковое значение без внешних пробелов; нестроки → ''."""
    return str(value or "").strip() if isinstance(value, str) else ""


def redact_secret_text(text, *secrets) -> str:
    """Маскирует переданные секреты (без учёта регистра) и общие шаблоны.

    Нужна для provider-origin полей (код/тип/сообщение/request_id), которые
    попадают в ответы probe, логи и UI. Никогда не бросает."""
    if not isinstance(text, str) or not text:
        return text if isinstance(text, str) else ""
    out = text
    for secret in secrets:
        if not isinstance(secret, str):
            continue
        value = secret.strip()
        if len(value) < 4:
            continue
        out = re.sub(re.escape(value), "***", out, flags=re.IGNORECASE)
    out = _BEARER_RE.sub(r"\1***", out)
    out = _BASIC_RE.sub(r"\1***", out)
    out = _SECRET_PAIR_RE.sub(r"\1\2***", out)
    out = _SECRET_VALUE_RE.sub("***", out)
    return out


def contains_secret_material(text, *secrets) -> bool:
    """True, если редакция изменила строку (значит там был секрет)."""
    if not isinstance(text, str) or not text:
        return False
    return redact_secret_text(text, *secrets) != text
