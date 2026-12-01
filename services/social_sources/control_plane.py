"""LP-12-C (EPIC-LIVING-PERSONALITY §12.6) — social-sources control plane.

Один слой поверх уже существующих частей LP-12-A/B:

* effective-статус — `capability_registry.resolve("social_sources")`
  (per-platform substates, мастер поиска AND секция AND platform-ось,
  chat override/ACL — канонический `feature_gates`; второго ACL нет);
* «Проверить» — реальные публичные операции dvach через `DvachAdapter`
  (`SafeFetcher`, без shell), с честными исходами по каждой операции.
  Проверка **ничего не выключает**: `record_outcome` здесь не вызывается,
  сбой остаётся наблюдаемым, но capability recoverable;
* каталог досок — живой `/api/mobile/v2/boards` (кэш свежести адаптера),
  без захардкоженной таблицы;
* исходы решений/вызовов — существующий `mca_events` (component
  `social_sources`), второго журнала нет.

R17: наружу только коды/числа/короткие безопасные причины; ключи/секреты
не читаются и не возвращаются (у публичного dvach их нет).
"""
from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime, timezone

from services.social_sources import boards as _boards
from services.social_sources import contract as _contract
from services.social_sources import dvach as _dvach

PLATFORM = "dvach"
#: Технические границы одной пробы (транспорт/память, не продуктовая квота).
PROBE_BOARDS_TIMEOUT = 20.0
PROBE_BROWSE_TIMEOUT = 25.0
PROBE_READ_TIMEOUT = 30.0

_THREAD_RE = re.compile(r"^\d{1,12}$")
_BOARD_RE = re.compile(r"^[A-Za-z0-9_\-]{1,32}$")

#: Человекочитаемые названия (совпадают с capability-registry LP-12-B).
PLATFORM_TITLES: dict[str, str] = {
    "x": "X / Twitter",
    "reddit": "Reddit",
    "hn": "Hacker News",
    "youtube": "YouTube",
    "linkedin": "LinkedIn",
    "instagram": "Instagram",
    "appstore": "App Store",
    "dvach": "Двач (2ch)",
}

#: Операции, которые реально есть у публичного адаптера (остальное —
#: честный unsupported, без имитации).
_DVACH_PUBLIC_OPS = ("browse", "read")
_DVACH_UNSUPPORTED = {
    "search": "no_native_search",
    "archive": "no_native_archive",
}

_OUTCOME_BY_STATUS = {
    _contract.STATUS_OK: "success",
    _contract.STATUS_PARTIAL: "success",
    _contract.STATUS_UNSUPPORTED: "skipped",
    _contract.STATUS_ERROR: "failed",
}

_SKIP_ERROR_REASONS = frozenset({
    "invalid_arguments", "invalid_url", "invalid_platform",
    "invalid_operation", "thread_required", "thread_required_for_post",
    "board_required", "invalid_source", "browse_does_not_accept_thread",
    "thread_url_required", "unknown_field", "board_not_allowed",
})


def now_iso() -> str:
    """ISO-8601 UTC без микросекунд (публичный helper для API-слоя)."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


#: Внутренний алиас (существующие вызовы) — публичное имя выше.
_now_iso = now_iso


def _error_payload(exc: BaseException) -> dict:
    """Безопасная ошибка операции (без URL/секретов)."""
    if isinstance(exc, asyncio.TimeoutError):
        return {"code": "probe_timeout", "reason": "timeout",
                "retryable": True}
    return {"code": "probe_error", "reason": type(exc).__name__,
            "retryable": True}


def _social_error(result) -> dict | None:
    if result is None or result.safe_error is None:
        return None
    return result.safe_error.to_dict()


def _operation_from_social(operation: str, result, **extra) -> dict:
    """Операция из типизированного `SocialResult` (R17-safe, без hits)."""
    batch = result.batch
    out = {
        "operation": operation,
        "status": str(result.status or _contract.STATUS_ERROR),
        "count": int(batch.count) if batch is not None else 0,
        "completeness": (batch.completeness if batch is not None
                         else _contract.COMPLETENESS_UNKNOWN),
        "message": str(result.message or ""),
    }
    error = _social_error(result)
    if error is not None:
        out["error"] = error
    out.update(extra)
    return out


def _operation_error(operation: str, exc: BaseException, **extra) -> dict:
    out = {"operation": operation, "status": _contract.STATUS_ERROR,
           "count": 0, "error": _error_payload(exc)}
    out.update(extra)
    return out


def platform_operations(platform: str, substate) -> list[dict]:
    """Что РЕАЛЬНО доступно платформе (публичное/архив/авторизация).

    dvach: browse/read — публично; search/archive — подтверждённо отсутствуют
    (live 404, LP-12-A). Остальные платформы: адаптера нет → ``unsupported``
    по всем операциям (наличие ключа/CLI не выдаётся за работающий поиск).
    """
    if platform != PLATFORM:
        return [{"operation": op, "state": "unsupported",
                 "reason": "no_backend"}
                for op in ("browse", "read", "search", "archive")]
    status = str(getattr(substate, "status", "") or "")
    reason = str(getattr(substate, "reason_code", "") or "")
    if status in ("ready", "disabled", "temporarily_unavailable",
                  "quota_exhausted"):
        base_state = status
    else:
        base_state = "unsupported"
    ops: list[dict] = []
    for op in _DVACH_PUBLIC_OPS:
        ops.append({"operation": op, "state": base_state,
                    "reason": reason if base_state != "ready" else ""})
    for op, why in _DVACH_UNSUPPORTED.items():
        ops.append({"operation": op, "state": "unsupported", "reason": why})
    return ops


async def control_plane_status(chat_id=None, *, db=None, capability=None,
                               cache=None) -> dict:
    """Effective-статус для админ-панели. Сети не делает."""
    from services import capability_registry as caps
    from services.social_sources import gates as _gates

    cap = capability
    if cap is None:
        cap = await caps.resolve("social_sources", chat_id=chat_id)
    substates = {str(s.capability_id).split(":", 1)[-1]: s
                 for s in (cap.substates or ())}
    platforms: list[dict] = []
    for pid in _gates.SOCIAL_PLATFORMS:
        sub = substates.get(pid)
        platforms.append({
            "id": pid,
            "title": PLATFORM_TITLES.get(pid, pid),
            "status": str(getattr(sub, "status", "unknown") or "unknown"),
            "reason_code": str(getattr(sub, "reason_code", "") or ""),
            "detail": str(getattr(sub, "detail", "") or ""),
            "tryable": bool(getattr(sub, "tryable", False)),
            "operations": platform_operations(pid, sub),
        })
    allowed = list(_boards.get_allowed_boards(cache))
    outcomes = await recent_outcomes(db, chat_id) if db is not None else []
    return {
        "ok": True,
        "chat_id": chat_id,
        "checked_at": _now_iso(),
        "master": bool(await _gates.search_master_enabled(chat_id)),
        "section": bool(await _gates.section_enabled(chat_id)),
        "effective": {
            "status": str(cap.status or "unknown"),
            "reason_code": str(cap.reason_code or ""),
            "detail": str(cap.detail or ""),
            "source": str(cap.source or ""),
        },
        "platforms": platforms,
        "dvach_boards": {
            "boards": allowed,
            "count": len(allowed),
            "all_boards_allowed": not allowed,
        },
        "outcomes": outcomes,
        "probe_available": True,
    }


def _make_adapter(*, adapter=None, fetcher=None):
    if adapter is not None:
        return adapter, False
    return _dvach.DvachAdapter(fetcher=fetcher), True


async def _close_adapter(adapter, owned: bool) -> None:
    if not owned:
        return
    try:
        await adapter.aclose()
    except Exception:          # pragma: no cover - защитная ветка
        pass


async def _bounded(coro, timeout: float):
    return await asyncio.wait_for(coro, timeout=timeout)


async def probe_platform(platform: str, *, board: str | None = None,
                         thread: str | None = None, adapter=None,
                         fetcher=None) -> dict:
    """Реальная проба публичных операций площадки (сейчас только dvach).

    Пробует: каталог досок → обзор выбранной доски → чтение треда. Каждая
    операция ограничена по времени. ``search``/``archive`` честно
    ``unsupported`` без сети. **Ничего не отключает**: `record_outcome` не
    вызывается, поэтому сбой пробы не создаёт cooldown/disablement.
    """
    started = time.monotonic()
    pid = str(platform or "").strip().lower()
    if pid != PLATFORM:
        return {
            "ok": False, "platform": pid, "checked_at": _now_iso(),
            "latency_ms": 0, "status": "unsupported",
            "reason_code": "no_backend",
            "message": "у площадки нет публичного адаптера",
            "operations": [],
        }
    adapter, owned = _make_adapter(adapter=adapter, fetcher=fetcher)
    operations: list[dict] = []
    chosen_board = None
    try:
        try:
            catalog = await _bounded(
                adapter.list_boards(force_refresh=True),
                PROBE_BOARDS_TIMEOUT)
            operations.append(_operation_from_social("boards", catalog))
            if catalog.ok and catalog.hits:
                chosen_board = catalog.hits[0].publication_id
        except Exception as exc:      # noqa: BLE001 — контракт: не бросать
            operations.append(_operation_error("boards", exc))
        requested_board = str(board or "").strip().lower()
        if requested_board and _BOARD_RE.match(requested_board):
            chosen_board = requested_board
        browse_result = None
        if chosen_board:
            try:
                browse_result = await _bounded(
                    adapter.read_board(chosen_board, source="index"),
                    PROBE_BROWSE_TIMEOUT)
                operations.append(_operation_from_social(
                    "browse", browse_result, board=chosen_board))
            except Exception as exc:      # noqa: BLE001
                operations.append(_operation_error(
                    "browse", exc, board=chosen_board))
        else:
            operations.append({"operation": "browse",
                               "status": "not_attempted",
                               "reason": "no_board_available"})
        target_thread = (str(thread or "").strip()
                         if thread and _THREAD_RE.match(str(thread).strip())
                         else "")
        if not target_thread and browse_result is not None \
                and browse_result.ok and browse_result.hits:
            target_thread = str(browse_result.hits[0].publication_id or "")
        if chosen_board and target_thread:
            try:
                read_result = await _bounded(
                    adapter.read_thread(chosen_board, target_thread),
                    PROBE_READ_TIMEOUT)
                operations.append(_operation_from_social(
                    "read", read_result, board=chosen_board,
                    thread=target_thread))
            except Exception as exc:      # noqa: BLE001
                operations.append(_operation_error(
                    "read", exc, board=chosen_board, thread=target_thread))
        else:
            operations.append({"operation": "read",
                               "status": "not_attempted",
                               "reason": ("no_thread_found"
                                          if chosen_board
                                          else "no_board_available")})
    finally:
        await _close_adapter(adapter, owned)
    operations.append({"operation": "search", "status": "unsupported",
                       "reason": "no_native_search"})
    operations.append({"operation": "archive", "status": "unsupported",
                       "reason": "no_native_archive"})
    reachable = [op for op in operations
                 if op.get("status") in (_contract.STATUS_OK,
                                         _contract.STATUS_PARTIAL)]
    return {
        "ok": bool(reachable),
        "platform": pid,
        "checked_at": _now_iso(),
        "latency_ms": int((time.monotonic() - started) * 1000),
        "status": ("ok" if reachable else "unavailable"),
        "operations": operations,
    }


#: Кэш результата каталога на процесс: адаптер создаётся на запрос, поэтому
#: его собственный TTL-кэш сам по себе не экономит повторные 1.5 MB выдачи.
#: Данные публичные и R17-safe; TTL — тот же, что у адаптера.
_CATALOG_TTL_SECONDS = float(_dvach.BOARDS_TTL_SECONDS)
_catalog_cache: dict = {"ts": 0.0, "result": None}


def _cached_catalog_result():
    result = _catalog_cache.get("result")
    if result is None:
        return None
    try:
        ts = float(_catalog_cache.get("ts") or 0.0)
    except (TypeError, ValueError):
        return None
    if (time.time() - ts) > _CATALOG_TTL_SECONDS:
        return None
    return result


async def board_catalog(*, force_refresh: bool = False, adapter=None,
                        fetcher=None, cache=None) -> dict:
    """Живой каталог досок (кэш) + отметка разрешённых."""
    use_process_cache = adapter is None
    result = None
    if use_process_cache and not force_refresh:
        result = _cached_catalog_result()
    if result is None:
        adapter_obj, owned = _make_adapter(adapter=adapter, fetcher=fetcher)
        try:
            try:
                result = await _bounded(
                    adapter_obj.list_boards(force_refresh=force_refresh),
                    PROBE_BOARDS_TIMEOUT)
            except Exception as exc:      # noqa: BLE001
                return {"ok": False, "checked_at": _now_iso(), "count": 0,
                        "boards": [], "error": _error_payload(exc),
                        "allowed": list(_boards.get_allowed_boards(cache)),
                        "all_boards_allowed": not _boards.get_allowed_boards(
                            cache)}
        finally:
            await _close_adapter(adapter_obj, owned)
        if use_process_cache and result.status in (
                _contract.STATUS_OK, _contract.STATUS_PARTIAL):
            _catalog_cache["ts"] = time.time()
            _catalog_cache["result"] = result
    allowed = list(_boards.get_allowed_boards(cache))
    if result.status not in (_contract.STATUS_OK, _contract.STATUS_PARTIAL):
        return {"ok": False, "checked_at": _now_iso(), "count": 0,
                "boards": [], "error": _social_error(result),
                "allowed": allowed, "all_boards_allowed": not allowed}
    items: list[dict] = []
    for hit in result.hits:
        extra = hit.extra or {}
        items.append({
            "id": str(hit.publication_id or ""),
            "title": str(hit.title or ""),
            "category": str(extra.get("category") or ""),
            "description": str(hit.text or "")[:240],
            "allowed": (not allowed) or str(hit.publication_id) in allowed,
        })
    return {
        "ok": True,
        "checked_at": _now_iso(),
        "count": len(items),
        "boards": items,
        "allowed": allowed,
        "all_boards_allowed": not allowed,
    }


class CatalogUnavailable(RuntimeError):
    """Живой каталог недоступен → сохранять/валидировать нечем."""


async def save_boards(cache, ids, *, adapter=None, fetcher=None) -> dict:
    """Сохранить разрешённые доски ПОСЛЕ валидации по живому каталогу.

    При недоступном каталоге или наличии невалидных id запись НЕ выполняется:
    прежнее сохранённое значение остаётся нетронутым (preserve on save).
    """
    catalog = await board_catalog(force_refresh=True, adapter=adapter,
                                  fetcher=fetcher, cache=cache)
    if not catalog.get("ok"):
        raise CatalogUnavailable(str(catalog.get("error") or "catalog"))
    catalog_ids = [item["id"] for item in catalog.get("boards") or ()]
    if not catalog_ids:
        # Живой каталог «ok», но пуст — валидировать нечем, не пишем.
        raise CatalogUnavailable("catalog_empty")
    accepted, rejected = _boards.validate_boards(ids, catalog_ids)
    # Preserve existing stored values: уже сохранённая доска, выпавшая из
    # живого каталога, не теряется при сохранении набора; отклоняются только
    # НОВЫЕ неизвестные id. Это и есть «preserve existing values on save».
    current = set(_boards.get_allowed_boards(cache))
    preserved: list[str] = []
    blocking: list[dict] = []
    for item in rejected:
        if item.get("reason") == "unknown_board" and item.get("id") in current:
            preserved.append(str(item["id"]))
        else:
            blocking.append(item)
    if preserved:
        accepted = tuple(dict.fromkeys(list(accepted) + preserved))
    if blocking:
        return {"ok": False, "boards": list(_boards.get_allowed_boards(cache)),
                "rejected": blocking,
                "all_boards_allowed": not _boards.get_allowed_boards(cache)}
    await _boards.save_allowed_boards(cache, accepted)
    return {"ok": True, "boards": list(accepted), "rejected": [],
            "all_boards_allowed": not accepted}


async def recent_outcomes(db, chat_id=None, limit: int = 20) -> list[dict]:
    """Последние исходы социальных вызовов из СУЩЕСТВУЮЩЕГО `mca_events`."""
    try:
        from services import mca_events
        rows = await mca_events.query_events(
            db, chat_id=chat_id, component="social_sources",
            limit=max(1, min(100, int(limit))))
    except Exception:          # pragma: no cover - телеметрия fail-open
        return []
    out: list[dict] = []
    for row in rows or ():
        out.append({
            "ts": int(row.get("ts") or 0),
            "event_name": str(row.get("event_name") or ""),
            "outcome": str(row.get("outcome") or ""),
            "status": str(row.get("status") or ""),
            "reason_code": str(row.get("reason_code") or ""),
            "duration_ms": int(row.get("duration_ms") or 0),
            "trace_id": str(row.get("trace_id") or ""),
        })
    return out


def outcome_fields(payload: dict) -> dict:
    """Разобрать ToolResult социального инструмента в поля mca_event."""
    status = str(payload.get("status") or "")
    reason = str(payload.get("reason") or "")
    inner = payload.get("result") or {}
    if not isinstance(inner, dict):
        inner = {}
    operation = str(inner.get("operation") or "")
    platform = str(inner.get("platform") or "")
    if status == _contract.STATUS_ERROR:
        outcome = ("skipped" if reason in _SKIP_ERROR_REASONS else "failed")
    else:
        outcome = _OUTCOME_BY_STATUS.get(status, "skipped")
    if status == "disabled":
        reason_code = "module_off"
    elif reason in ("no_native_search", "no_native_archive"):
        reason_code = reason
    elif reason == "board_not_allowed":
        reason_code = "board_not_allowed"
    elif status == _contract.STATUS_ERROR:
        # Ошибка валидации — не сбой провайдера: причина остаётся в
        # `status`/`message` инструмента, а provider-код не выдумывается.
        reason_code = ("" if reason in _SKIP_ERROR_REASONS
                       else "provider_unavailable")
    else:
        reason_code = ""
    return {
        "outcome": outcome,
        "status": status,
        "reason_code": reason_code,
        "platform": platform,
        "operation": operation,
    }


__all__ = [
    "PLATFORM", "PLATFORM_TITLES", "PROBE_BOARDS_TIMEOUT",
    "PROBE_BROWSE_TIMEOUT", "PROBE_READ_TIMEOUT",
    "platform_operations", "control_plane_status", "probe_platform",
    "board_catalog", "CatalogUnavailable", "save_boards", "recent_outcomes",
    "outcome_fields", "now_iso",
]
