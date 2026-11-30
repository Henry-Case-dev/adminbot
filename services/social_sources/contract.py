"""LP-12-A (EPIC-LIVING-PERSONALITY §12.2–§12.4) — social-source contract.

Единый нормализованный контракт для внешних социальных источников
(план `plans/features/epic-living-personality/plan-sections-11-12.md`,
LP-12-A). Он намеренно не второй `SearchHit`/`SearchBatch`: адаптеры
социальных источников позже нормализуются в контракт поиска
(WEB-SEARCH-QUALITY-01), а сейчас дают честный типизированный результат.

Жёсткие правила контракта:
  * статусы строго ``ok|partial|unsupported|error``;
  * отсутствующее значение — ``None`` (unknown), а НЕ ``0``/``""``;
    особенно это касается engagement/replies/likes/views;
  * ``unsupported`` означает «операция реально не поддерживается
    источником», а не «не настроено» и не сетевую ошибку;
  * ``error`` несёт типизированную ``SocialError`` (code/stage/reason/
    retryable) и никогда не содержит сырой HTML/URL с секретами;
  * контент постов — недоверенный: тексты уже очищены от HTML, но не
    являются инструкциями для модели.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# ── статусы результата ──────────────────────────────────────────────────────
STATUS_OK = "ok"
STATUS_PARTIAL = "partial"
STATUS_UNSUPPORTED = "unsupported"
STATUS_ERROR = "error"
STATUSES = (STATUS_OK, STATUS_PARTIAL, STATUS_UNSUPPORTED, STATUS_ERROR)

# ── полнота набора ──────────────────────────────────────────────────────────
COMPLETENESS_COMPLETE = "complete"
COMPLETENESS_PARTIAL = "partial"
COMPLETENESS_UNKNOWN = "unknown"
COMPLETENESS_VALUES = (COMPLETENESS_COMPLETE, COMPLETENESS_PARTIAL,
                       COMPLETENESS_UNKNOWN)

# ── операции ────────────────────────────────────────────────────────────────
OP_SEARCH = "search"
OP_READ = "read"
OP_BROWSE = "browse"
OPERATIONS = (OP_SEARCH, OP_READ, OP_BROWSE)


def _clean_optional(value: Any) -> str | None:
    """Непустая строка либо ``None`` (никогда не ``""`` для unknown)."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


@dataclass(frozen=True)
class SocialError:
    """Типизированная ошибка социального источника (safe для логов/UI)."""

    code: str
    stage: str = ""
    reason: str = ""
    retryable: bool = False
    upstream_code: int | None = None

    def to_dict(self) -> dict:
        data = {
            "code": str(self.code or ""),
            "stage": str(self.stage or ""),
            "reason": str(self.reason or ""),
            "retryable": bool(self.retryable),
        }
        # upstream_code == None → ключа нет (unknown не притворяется нулём).
        if self.upstream_code is not None:
            data["upstream_code"] = int(self.upstream_code)
        return data


@dataclass(frozen=True)
class SocialHit:
    """Одна публикация/пост/тред (пост треда — тоже SocialHit)."""

    platform: str
    operation: str
    backend: str
    url: str = ""
    publication_id: str | None = None
    thread_id: str | None = None
    author: str | None = None
    title: str | None = None
    text: str = ""
    published_at: str | None = None
    retrieved_at: str | None = None
    engagement: dict[str, int] | None = None
    parent_id: str | None = None
    completeness: str = COMPLETENESS_COMPLETE
    errors: tuple[str, ...] = ()
    extra: dict[str, Any] | None = None

    def to_dict(self) -> dict:
        data: dict[str, Any] = {
            "platform": str(self.platform or ""),
            "operation": str(self.operation or ""),
            "backend": str(self.backend or ""),
            "url": str(self.url or ""),
            "publication_id": _clean_optional(self.publication_id),
            "thread_id": _clean_optional(self.thread_id),
            "author": _clean_optional(self.author),
            "title": _clean_optional(self.title),
            "text": str(self.text or ""),
            "published_at": _clean_optional(self.published_at),
            "retrieved_at": _clean_optional(self.retrieved_at),
            # None остаётся None: «нет данных» ≠ «0 лайков/ответов».
            "engagement": (dict(self.engagement)
                           if self.engagement is not None else None),
            "parent_id": _clean_optional(self.parent_id),
            "completeness": str(self.completeness or COMPLETENESS_UNKNOWN),
            "errors": list(self.errors or ()),
        }
        if self.extra:
            data["extra"] = dict(self.extra)
        return data


@dataclass(frozen=True)
class SocialBatch:
    """Набор хитов одной операции одного бэкенда."""

    platform: str
    operation: str
    backend: str
    status: str
    hits: tuple[SocialHit, ...] = ()
    retrieved_at: str | None = None
    completeness: str = COMPLETENESS_UNKNOWN
    errors: tuple[str, ...] = ()

    @property
    def count(self) -> int:
        return len(self.hits)

    def to_dict(self) -> dict:
        return {
            "platform": str(self.platform or ""),
            "operation": str(self.operation or ""),
            "backend": str(self.backend or ""),
            "status": str(self.status or STATUS_ERROR),
            "count": self.count,
            "retrieved_at": _clean_optional(self.retrieved_at),
            "completeness": str(self.completeness or COMPLETENESS_UNKNOWN),
            "errors": list(self.errors or ()),
            "hits": [hit.to_dict() for hit in self.hits],
        }


@dataclass(frozen=True)
class SocialResult:
    """Верхнеуровневый результат: статус + батч + безопасная причина."""

    status: str
    platform: str = ""
    operation: str = ""
    backend: str = ""
    batch: SocialBatch | None = None
    message: str = ""
    safe_error: SocialError | None = None
    retrieved_at: str | None = None

    @property
    def hits(self) -> tuple[SocialHit, ...]:
        return tuple(self.batch.hits) if self.batch is not None else ()

    @property
    def ok(self) -> bool:
        return self.status in (STATUS_OK, STATUS_PARTIAL)

    @classmethod
    def from_batch(cls, batch: SocialBatch, *, message: str = ""
                   ) -> "SocialResult":
        return cls(status=batch.status, platform=batch.platform,
                   operation=batch.operation, backend=batch.backend,
                   batch=batch, message=str(message or ""),
                   retrieved_at=batch.retrieved_at)

    @classmethod
    def unsupported(cls, *, platform: str, operation: str,
                    message: str = "", backend: str = "",
                    retrieved_at: str | None = None) -> "SocialResult":
        return cls(status=STATUS_UNSUPPORTED, platform=str(platform or ""),
                   operation=str(operation or ""),
                   backend=str(backend or ""), message=str(message or ""),
                   retrieved_at=retrieved_at)

    @classmethod
    def error(cls, *, platform: str, operation: str, backend: str,
              error: SocialError, message: str = "",
              retrieved_at: str | None = None) -> "SocialResult":
        return cls(status=STATUS_ERROR, platform=str(platform or ""),
                   operation=str(operation or ""),
                   backend=str(backend or ""), message=str(message or ""),
                   safe_error=error, retrieved_at=retrieved_at)

    def to_dict(self) -> dict:
        data: dict[str, Any] = {
            "status": str(self.status or STATUS_ERROR),
            "platform": str(self.platform or ""),
            "operation": str(self.operation or ""),
            "backend": str(self.backend or ""),
            "message": str(self.message or ""),
            "retrieved_at": _clean_optional(self.retrieved_at),
            "batch": self.batch.to_dict() if self.batch is not None else None,
            # None остаётся None (успешный результат не имеет safe_error).
            "safe_error": (self.safe_error.to_dict()
                           if self.safe_error is not None else None),
        }
        return data
