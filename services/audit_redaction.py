"""FCT-905: формальная маскировка секретов в audit/storage полях фактчека.

Переиспользует существующие R17-маскеры (`log_ring.sanitize` для
сконфигурированных секретов/префиксов и `llm_client._mask_secrets` для пар
`api_key=…`/`token: …`/Bearer/Basic). Не является семантическим фильтром:
смысл тезиса и формулировки ответа не меняются; только значения,
похожие на секреты, заменяются на `***` до записи/показа/внешнего поиска.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def mask_text(value):
    """Замаскировать секреты в строке; нестроковые значения не меняются."""
    if not isinstance(value, str) or not value:
        return value
    masked = value
    try:
        from services import log_ring
        masked = log_ring.sanitize(masked)
    except Exception:      # pragma: no cover — fail-safe: не рвём запись
        logger.debug("[audit_redaction] log_ring sanitize failed",
                     exc_info=True)
    try:
        from services.llm_client import _mask_secrets
        masked = _mask_secrets(masked)
    except Exception:      # pragma: no cover — fail-safe
        logger.debug("[audit_redaction] llm mask failed", exc_info=True)
    return masked


def mask_value(value):
    """Рекурсивно замаскировать строки в JSON-подобном значении."""
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, dict):
        return {key: mask_value(val) for key, val in value.items()}
    if isinstance(value, list):
        return [mask_value(val) for val in value]
    if isinstance(value, tuple):
        return tuple(mask_value(val) for val in value)
    return value


def contains_secret(value) -> bool:
    """True, если маскировка меняет строку (формальный признак секрета)."""
    if not isinstance(value, str) or not value:
        return False
    return mask_text(value) != value
