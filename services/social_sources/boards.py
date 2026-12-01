"""LP-12-C (EPIC-LIVING-PERSONALITY §12.6) — dvach allowed-boards list.

Назначение: владелец управляет набором досок Двача, которые бот может
читать/обозревать. Это ОПЕРАЦИОННЫЙ список ресурсов, а НЕ второй продуктовый
переключатель: включение по-прежнему определяется существующими флагами
LP-12-B (`flags.search_enabled` AND `flags.social_sources_enabled` AND
`flags.social_source_dvach_enabled`). Нового мастера/ключа/копии настроек
здесь нет.

Жёсткие правила:

* **Нет захардкоженной таблицы досок.** Идентификаторы проверяются только по
  формату, а принадлежность каталогу — по ЖИВОМУ каталогу
  (`DvachAdapter.list_boards`, кэш свежести) в control-plane-слое. Здесь
  только разбор/валидация формы и хранилище.
* **Пустой список = без ограничения** (все публичные доски разрешены). Так
  заводское состояние ничего не сужает и не меняет поведение LP-12-B.
* Хранилище — существующий единый `ConfigCache`/`bot_settings` (одно место,
  не второй key/value-store). Ключ внутренний (вне продуктового каталога):
  список редактируется только штатной панелью «Социальные источники».
* Сохранение атомарно по смыслу: невалидный набор отклоняется ДО записи,
  прежнее сохранённое значение остаётся нетронутым.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Iterable

logger = logging.getLogger(__name__)

#: Внутренний ключ `bot_settings` (не продуктовый ParamSpec: список — ресурс,
#: а не «настройка с тумблером»; редактируется только control-plane-панелью).
DVACH_BOARDS_KEY = "social.dvach_allowed_boards"
#: Категория строки bot_settings (группировка существующего хранилища).
BOARDS_CATEGORY = "flags"

#: Форма id доски 2ch: тот же контракт, что `_BOARD_RE` адаптера LP-12-A.
_BOARD_RE = re.compile(r"^[A-Za-z0-9_\-]{1,32}$")


def _raw_value(cache=None) -> Any:
    """Значение из единого хранилища: cache (если дан) либо hot_config."""
    if cache is not None:
        try:
            return cache.get(DVACH_BOARDS_KEY, None)
        except Exception:      # pragma: no cover - защитная ветка
            logger.warning("[social-boards] cache read failed", exc_info=True)
            return None
    try:
        from services import hot_config as hot
        return hot.get(DVACH_BOARDS_KEY, None)
    except Exception:          # pragma: no cover - кэш не поднят
        return None


def boards_from_value(value: Any) -> tuple[str, ...]:
    """Нормализовать сохранённое значение в упорядоченный tuple валидных id.

    Принимает list/tuple, JSON-строку, dict ``{"boards": [...]}`` либо
    строку через запятую/пробел. Невалидные id отбрасываются (не угадываем),
    дубликаты схлопываются, порядок первого появления сохраняется.
    """
    if value is None:
        return ()
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return ()
        try:
            value = json.loads(text)
        except Exception:
            value = [part for part in re.split(r"[,\s]+", text) if part]
    if isinstance(value, dict):
        container = value
        value = container.get("boards")
        if value is None:
            value = container.get("items")
    if not isinstance(value, (list, tuple)):
        return ()
    seen: set[str] = set()
    out: list[str] = []
    for item in value:
        bid = str(item or "").strip().lower()
        if not bid or bid in seen or not _BOARD_RE.match(bid):
            continue
        seen.add(bid)
        out.append(bid)
    return tuple(out)


def get_allowed_boards(cache=None) -> tuple[str, ...]:
    """Действующий разрешённый список (пустой → без ограничения)."""
    return boards_from_value(_raw_value(cache))


def is_board_allowed(board: Any, allowed: Iterable[str] | None = None) -> bool:
    """Разрешена ли доска. Пустой список разрешает всё (LP-12-B поведение)."""
    name = str(board or "").strip().lower()
    if not name:
        return False
    items = tuple(allowed) if allowed is not None else get_allowed_boards()
    if not items:
        return True
    return name in items


def validate_boards(ids: Iterable[Any], catalog_ids: Iterable[str]
                    ) -> tuple[tuple[str, ...], list[dict]]:
    """Проверить набор против ЖИВОГО каталога.

    Возвращает ``(accepted, rejected)``; ``rejected`` — список
    ``{"id", "reason"}`` с причинами ``invalid_format``/``unknown_board``.
    Пустой каталог трактуется как «каталог неизвестен»: membership не
    проверяется (вызывающий слой сам решает, можно ли сохранять), форма —
    проверяется всегда.
    """
    catalog = {str(c).strip().lower() for c in (catalog_ids or ())}
    accepted: list[str] = []
    rejected: list[dict] = []
    seen: set[str] = set()
    for item in (ids or ()):
        bid = str(item or "").strip().lower()
        if not _BOARD_RE.match(bid):
            rejected.append({"id": str(item or ""),
                             "reason": "invalid_format"})
            continue
        if catalog and bid not in catalog:
            rejected.append({"id": bid, "reason": "unknown_board"})
            continue
        if bid in seen:
            continue
        seen.add(bid)
        accepted.append(bid)
    return tuple(accepted), rejected


async def save_allowed_boards(cache, boards: Iterable[str]) -> None:
    """Записать список в существующее хранилище (POSLE валидации)."""
    value = {"boards": list(boards or ())}
    await cache.set(DVACH_BOARDS_KEY, value, BOARDS_CATEGORY)


def payload_from_value(value: Any) -> dict:
    """R17-safe представление сохранённого значения для UI."""
    items = boards_from_value(value)
    return {"boards": list(items), "count": len(items),
            "all_boards_allowed": not items}


__all__ = [
    "DVACH_BOARDS_KEY", "BOARDS_CATEGORY",
    "boards_from_value", "get_allowed_boards", "is_board_allowed",
    "validate_boards", "save_allowed_boards", "payload_from_value",
]
