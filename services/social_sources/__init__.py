"""LP-12-A social sources package (EPIC-LIVING-PERSONALITY §12).

Публичный контракт и адаптеры внешних социальных источников. В этом
слайсе реализован только dvach (2ch); поиск/архив 2ch честно
``unsupported`` (нативного API нет, проверено live-пробой 2026-12-01).
"""
from services.social_sources.contract import (
    COMPLETENESS_COMPLETE,
    COMPLETENESS_PARTIAL,
    COMPLETENESS_UNKNOWN,
    OP_BROWSE,
    OP_READ,
    OP_SEARCH,
    STATUS_ERROR,
    STATUS_OK,
    STATUS_PARTIAL,
    STATUS_UNSUPPORTED,
    SocialBatch,
    SocialError,
    SocialHit,
    SocialResult,
)

__all__ = [
    "COMPLETENESS_COMPLETE",
    "COMPLETENESS_PARTIAL",
    "COMPLETENESS_UNKNOWN",
    "OP_BROWSE",
    "OP_READ",
    "OP_SEARCH",
    "STATUS_ERROR",
    "STATUS_OK",
    "STATUS_PARTIAL",
    "STATUS_UNSUPPORTED",
    "SocialBatch",
    "SocialError",
    "SocialHit",
    "SocialResult",
]
