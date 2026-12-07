"""LP-11-A TOPIC-REGISTRY — устойчивая идентичность тем и детерминированные
агрегаты по уже сохранённой истории чата.

Границы (план `epic-living-personality/plan-sections-11-12.md` §3 LP-11-A):

* **Только детерминированная агрегация.** Никакого LLM, сети, эмбеддингов и
  «названий из головы»: счётчики/периоды/маркеры считаются SQL поверх
  `smart_messages`, `mca_episodes`, `mca_story_episode_links` и
  `mca_archive_coverage`. Имя/описание темы — данные, переданные вызывающим
  (LP-11-B), этот модуль их не сочиняет.
* **Один реестр, без второго графа.** `mca_topics` хранит стабильную
  идентичность темы (`topic_id` — неизменяемый PK, `topic_key` — стабильный
  ключ в чате), `mca_topic_links` — ссылки на эпизоды/истории. Таблицы
  `nodes`/`edges` не меняются, переиндексации нет.
* **Честные unknown/partial.** Запрошенный период без подтверждённого корпуса
  → `MetricResult.value = None` (`unsupported`, coverage `unknown`), а не
  «0 событий». Разрыв `mca_archive_coverage` → `partial` с явным списком
  периодов. Отсутствие у темы ссылок — измеренный ноль реестра, не «тема не
  обсуждалась».
* **Без двойного счёта.** Эпизод, принадлежащий нескольким темам, входит в
  счётчик каждой темы, но в общие итоги страницы — один раз (объединение
  множеств ID).
* **Стабильные ID при merge/split.** Слияние не удаляет исходную строку:
  `state='merged'`, `merged_into=<канонический topic_key>`, `topic_id` и
  `topic_key` сохраняются. Ссылки переносятся идемпотентно; повторная
  агрегация не создаёт дублей (`UNIQUE(topic_id, link_key)`).
* **R17.** Наружу — ID, ключи, числа, периоды, коды; сырой текст сообщений в
  лог не пишется (имена тем логируются только как факт наличия, не текстом).

Модуль — владелец DDL (прецедент `services.self_diag_samples`): v51 применяет
ровно эти выражения, второй копии в `database.py` нет.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import re
import statistics
import time
from datetime import datetime, timezone

from services import chat_statistics as chat_stats

logger = logging.getLogger(__name__)

MCA_TOPICS_TABLE = "mca_topics"
MCA_TOPIC_LINKS_TABLE = "mca_topic_links"
MEMORY_TOPICS_MIGRATION_STEP_NAME = "memory_topics_v51"

TOPIC_STATE_ACTIVE = "active"
TOPIC_STATE_MERGED = "merged"
TOPIC_STATES = frozenset({TOPIC_STATE_ACTIVE, TOPIC_STATE_MERGED})

UNIT_TOPICS = "topics"
UNIT_EPISODES = "episodes"
UNIT_MESSAGES = "messages"

TOPIC_METHOD = "topic_registry_sql_v1"

#: Фиксированное правило burst: z-score месячного числа сообщений по месяцам
#: с активностью. Меньше трёх активных месяцев — измерение невозможно.
BURST_METHOD = "zscore_month_messages_v1"
BURST_Z_THRESHOLD = 2.0
BURST_MIN_ACTIVE_MONTHS = 3

#: Фиксированное правило разрыва: между соседними активными месяцами
#: пропущено >= 2 полных календарных месяца.
GAP_MONTHS = 3

#: Технические пределы ответа (не продуктовые квоты): серия длиннее 50 лет и
#: список ссылок карточки не выгружаются целиком.
MAX_SERIES_POINTS = 600
EPISODE_LINKS_MAX = 200

_TOPIC_KEY_MAX = 200
_SQL_IN_CHUNK = 400
_RESOLVE_DEPTH_MAX = 10

_UNSET = object()

_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")
_YEAR_RE = re.compile(r"^(\d{4})$")
_MESSAGE_KEY_RE = re.compile(r"^(-?\d+):(tg|db):(\d+)$")

# ── DDL (v51): аддитивные таблицы, старый код их не читает ──────────────────
MCA_TOPICS_DDL_SQLITE = """
CREATE TABLE IF NOT EXISTS mca_topics (
    topic_id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    topic_key TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    first_ts INTEGER,
    last_ts INTEGER,
    state TEXT NOT NULL DEFAULT 'active'
        CHECK (state IN ('active', 'merged')),
    merged_into TEXT,
    revision INTEGER NOT NULL DEFAULT 1,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    UNIQUE (chat_id, topic_key)
)
"""

MCA_TOPIC_LINKS_DDL_SQLITE = """
CREATE TABLE IF NOT EXISTS mca_topic_links (
    link_id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,
    link_key TEXT NOT NULL,
    episode_id TEXT,
    story_id TEXT,
    source_ref_from TEXT,
    source_ref_to TEXT,
    weight REAL NOT NULL DEFAULT 1.0,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    UNIQUE (topic_id, link_key),
    CHECK (episode_id IS NOT NULL OR story_id IS NOT NULL)
)
"""

MCA_TOPIC_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_mca_topics_chat_state "
    "ON mca_topics (chat_id, state, last_ts)",
    "CREATE INDEX IF NOT EXISTS idx_mca_topic_links_chat_topic "
    "ON mca_topic_links (chat_id, topic_id)",
    "CREATE INDEX IF NOT EXISTS idx_mca_topic_links_episode "
    "ON mca_topic_links (episode_id)",
    "CREATE INDEX IF NOT EXISTS idx_mca_topic_links_story "
    "ON mca_topic_links (story_id)",
)


# ── общие утилиты ───────────────────────────────────────────────────────────

def _int_or_none(value) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _json_list(raw) -> list:
    if isinstance(raw, list):
        return raw
    if raw in (None, "", b""):
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def _normalize_key(topic_key) -> str:
    key = str(topic_key or "").strip()
    if not key:
        raise ValueError("topic_key обязателен")
    if len(key) > _TOPIC_KEY_MAX:
        raise ValueError("topic_key слишком длинный")
    return key


def _now(value=None) -> int:
    return int(value if value is not None else time.time())


def _chunks(items: list, size: int = _SQL_IN_CHUNK):
    for start in range(0, len(items), max(1, size)):
        yield items[start:start + size]


def _placeholders(count: int) -> str:
    return ", ".join("?" for _ in range(max(0, count)))


def _message_key_parts(key: str) -> tuple[str, int] | None:
    match = _MESSAGE_KEY_RE.match(str(key or ""))
    if not match:
        return None
    return match.group(2), int(match.group(3))


def _month_of_ts(ts) -> str | None:
    moment = _int_or_none(ts)
    if moment is None:
        return None
    try:
        return datetime.fromtimestamp(moment, tz=timezone.utc).strftime(
            "%Y-%m")
    except (OverflowError, OSError, ValueError):
        return None


def _day_of_ts(ts) -> str | None:
    moment = _int_or_none(ts)
    if moment is None:
        return None
    try:
        return datetime.fromtimestamp(moment, tz=timezone.utc).strftime(
            "%Y-%m-%d")
    except (OverflowError, OSError, ValueError):
        return None


def _week_of_ts(ts) -> str | None:
    moment = _int_or_none(ts)
    if moment is None:
        return None
    try:
        iso = datetime.fromtimestamp(
            moment, tz=timezone.utc).isocalendar()
    except (OverflowError, OSError, ValueError):
        return None
    return f"{iso.year}-W{iso.week:02d}"


def _month_index(period: str) -> int:
    year, month = period.split("-")
    return int(year) * 12 + (int(month) - 1)


def _month_bounds(period: str) -> tuple[int, int] | None:
    try:
        year, month = (int(part) for part in period.split("-"))
        start = datetime(year, month, 1, tzinfo=timezone.utc)
        if month == 12:
            end = datetime(year + 1, 1, 1, tzinfo=timezone.utc)
        else:
            end = datetime(year, month + 1, 1, tzinfo=timezone.utc)
        return int(start.timestamp()), int(end.timestamp())
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _period_months(period) -> list[str] | None:
    """`None|'all'` → все месяцы; `'YYYY'` → 12 месяцев; `'YYYY-MM'` → 1."""
    if period is None:
        return None
    value = str(period).strip()
    if not value or value.lower() == "all":
        return None
    match = _YEAR_RE.match(value)
    if match:
        year = int(match.group(1))
        return [f"{year:04d}-{month:02d}" for month in range(1, 13)]
    match = _MONTH_RE.match(value)
    if not match:
        raise ValueError("period должен быть YYYY или YYYY-MM")
    year, month = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        raise ValueError("period: месяц вне диапазона 1..12")
    return [f"{year:04d}-{month:02d}"]


# ── запись реестра ──────────────────────────────────────────────────────────

async def _fetch_topic_row(conn, chat_id: int, topic_ref) -> dict | None:
    if isinstance(topic_ref, int):
        cursor = await conn.execute(
            f"SELECT * FROM {MCA_TOPICS_TABLE} "
            "WHERE chat_id = ? AND topic_id = ?",
            (int(chat_id), int(topic_ref)))
    else:
        cursor = await conn.execute(
            f"SELECT * FROM {MCA_TOPICS_TABLE} "
            "WHERE chat_id = ? AND topic_key = ?",
            (int(chat_id), str(topic_ref)))
    row = await cursor.fetchone()
    return dict(row) if row is not None else None


async def _resolve_topic_row(conn, chat_id: int, topic_ref
                             ) -> tuple[dict | None, list[dict]]:
    """Строка темы + цепочка merge-редиректов (без циклов)."""
    row = await _fetch_topic_row(conn, chat_id, topic_ref)
    chain: list[dict] = []
    seen: set[str] = set()
    depth = 0
    while (row is not None and row.get("state") == TOPIC_STATE_MERGED
           and row.get("merged_into") and depth < _RESOLVE_DEPTH_MAX):
        chain.append(dict(row))
        target_key = str(row["merged_into"])
        if target_key in seen:
            break
        seen.add(target_key)
        row = await _fetch_topic_row(conn, chat_id, target_key)
        depth += 1
    return row, chain


def _topic_public_row(row: dict) -> dict:
    return {
        "topic_id": int(row["topic_id"]),
        "topic_key": str(row["topic_key"]),
        "name": str(row.get("name") or ""),
        "description": str(row.get("description") or ""),
        "state": str(row.get("state") or TOPIC_STATE_ACTIVE),
        "merged_into": row.get("merged_into"),
        "revision": int(row.get("revision") or 1),
        "first_ts": _int_or_none(row.get("first_ts")),
        "last_ts": _int_or_none(row.get("last_ts")),
        "created_at": _int_or_none(row.get("created_at")),
        "updated_at": _int_or_none(row.get("updated_at")),
    }


async def upsert_topic(db, chat_id: int, topic_key, *, name=_UNSET,
                       description=_UNSET, now=None) -> dict:
    """Создать/обновить тему с устойчивым `topic_key`.

    `name`/`description` — данные вызывающего (LP-11-B); `_UNSET` сохраняет
    прежнее значение. Изменение содержимого увеличивает `revision`; повтор с
    теми же значениями — no-op.
    """
    key = _normalize_key(topic_key)
    stamp = _now(now)

    async def _body(conn):
        row = await _fetch_topic_row(conn, chat_id, key)
        if row is None:
            cursor = await conn.execute(
                f"INSERT INTO {MCA_TOPICS_TABLE} (chat_id, topic_key, name, "
                "description, first_ts, last_ts, state, merged_into, revision, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (int(chat_id), key,
                 "" if name is _UNSET else str(name or ""),
                 "" if description is _UNSET else str(description or ""),
                 None, None, TOPIC_STATE_ACTIVE, None, 1, stamp, stamp))
            row = await _fetch_topic_row(conn, chat_id, key)
            row["_created"] = True
            row["_changed"] = bool(cursor.rowcount)
            return row
        new_name = row.get("name") if name is _UNSET else str(name or "")
        new_desc = (row.get("description") if description is _UNSET
                    else str(description or ""))
        changed = (new_name != (row.get("name") or "")
                   or new_desc != (row.get("description") or ""))
        if changed:
            await conn.execute(
                f"UPDATE {MCA_TOPICS_TABLE} SET name = ?, description = ?, "
                "revision = revision + 1, updated_at = ? WHERE topic_id = ?",
                (new_name, new_desc, stamp, int(row["topic_id"])))
            row = await _fetch_topic_row(conn, chat_id, key)
        row["_created"] = False
        row["_changed"] = bool(changed)
        return row

    result = await db.write_transaction(_body, op_name="mca_topics_upsert")
    return _topic_public_row(result)


async def _episode_link_material(conn, chat_id: int, *,
                                 episode_id: str | None,
                                 story_id: str | None) -> dict | None:
    """Диапазон source-ref и вес ссылки (без выдуманных значений)."""
    keys: list[str] = []
    if episode_id is not None:
        cursor = await conn.execute(
            "SELECT episode_id, message_keys_json FROM mca_episodes "
            "WHERE chat_id = ? AND episode_id = ?",
            (int(chat_id), str(episode_id)))
        row = await cursor.fetchone()
        if row is None:
            return None
        keys = [str(key) for key in _json_list(row["message_keys_json"])
                if key]
    else:
        cursor = await conn.execute(
            "SELECT story_id FROM mca_stories WHERE chat_id = ? AND story_id = ?",
            (int(chat_id), str(story_id)))
        if await cursor.fetchone() is None:
            return None
        cursor = await conn.execute(
            "SELECT l.episode_id, e.message_keys_json "
            "FROM mca_story_episode_links l "
            "JOIN mca_episodes e ON e.episode_id = l.episode_id "
            "AND e.chat_id = ? "
            "WHERE l.story_id = ? ORDER BY l.order_no, l.episode_id",
            (int(chat_id), str(story_id)))
        for row in await cursor.fetchall():
            keys.extend(str(key) for key in _json_list(row["message_keys_json"])
                        if key)
    unique = list(dict.fromkeys(keys))
    return {
        "source_ref_from": unique[0] if unique else None,
        "source_ref_to": unique[-1] if unique else None,
        "weight": float(len(unique) or 1),
    }


async def link_episode(db, chat_id: int, topic_key, *, episode_id=None,
                       story_id=None, weight=None, now=None) -> dict | None:
    """Идемпотентно связать тему с эпизодом ИЛИ историей (ровно одно).

    Диапазон source-ref и вес по умолчанию выводятся детерминированно из
    `message_keys_json` эпизода/истории. Повтор с теми же данными не меняет
    строку и не увеличивает `revision`. Неизвестный эпизод/история/тема →
    `None` (ничего не выдумывается).
    """
    if (episode_id is None) == (story_id is None):
        raise ValueError("нужен ровно один из episode_id/story_id")
    key = _normalize_key(topic_key)
    stamp = _now(now)

    async def _body(conn):
        topic, _ = await _resolve_topic_row(conn, chat_id, key)
        if topic is None:
            return None
        material = await _episode_link_material(
            conn, chat_id, episode_id=episode_id, story_id=story_id)
        if material is None:
            return None
        link_key = (f"ep:{episode_id}" if episode_id is not None
                    else f"st:{story_id}")
        link_weight = (float(weight) if weight is not None
                       else float(material["weight"]))
        cursor = await conn.execute(
            f"INSERT INTO {MCA_TOPIC_LINKS_TABLE} (topic_id, chat_id, "
            "link_key, episode_id, story_id, source_ref_from, source_ref_to, "
            "weight, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(topic_id, link_key) DO UPDATE SET "
            "episode_id=excluded.episode_id, story_id=excluded.story_id, "
            "source_ref_from=excluded.source_ref_from, "
            "source_ref_to=excluded.source_ref_to, weight=excluded.weight, "
            "updated_at=excluded.updated_at "
            f"WHERE {MCA_TOPIC_LINKS_TABLE}.episode_id IS NOT "
            "excluded.episode_id "
            f"OR {MCA_TOPIC_LINKS_TABLE}.story_id IS NOT excluded.story_id "
            f"OR {MCA_TOPIC_LINKS_TABLE}.source_ref_from IS NOT "
            "excluded.source_ref_from "
            f"OR {MCA_TOPIC_LINKS_TABLE}.source_ref_to IS NOT "
            "excluded.source_ref_to "
            f"OR {MCA_TOPIC_LINKS_TABLE}.weight IS NOT excluded.weight",
            (int(topic["topic_id"]), int(chat_id), link_key,
             str(episode_id) if episode_id is not None else None,
             str(story_id) if story_id is not None else None,
             material["source_ref_from"], material["source_ref_to"],
             link_weight, stamp, stamp))
        changed = int(cursor.rowcount or 0) > 0
        if changed:
            await conn.execute(
                f"UPDATE {MCA_TOPICS_TABLE} SET revision = revision + 1, "
                "updated_at = ? WHERE topic_id = ?",
                (stamp, int(topic["topic_id"])))
            topic = await _fetch_topic_row(
                conn, chat_id, int(topic["topic_id"]))
        return {
            "topic": _topic_public_row(topic),
            "link_key": link_key,
            "changed": changed,
            "weight": link_weight,
        }

    return await db.write_transaction(
        _body, op_name="mca_topic_link_episode")


async def merge_topics(db, chat_id: int, source_key, target_key, *,
                       now=None) -> dict | None:
    """Слить `source_key` в `target_key`, сохранив обе стабильные строки.

    Ссылки переносятся без дублей (`UNIQUE(topic_id, link_key)`), исходная
    тема остаётся `state='merged'` с `merged_into=target_key`. Повторный
    вызов с тем же результатом — no-op (revision не растёт).
    """
    source = _normalize_key(source_key)
    target = _normalize_key(target_key)
    stamp = _now(now)

    async def _body(conn):
        source_row, _ = await _resolve_topic_row(conn, chat_id, source)
        target_row, _ = await _resolve_topic_row(conn, chat_id, target)
        if source_row is None or target_row is None:
            return None
        if int(source_row["topic_id"]) == int(target_row["topic_id"]):
            return _topic_public_row(target_row)
        canonical_key = str(target_row["topic_key"])
        if (source_row.get("state") == TOPIC_STATE_MERGED
                and str(source_row.get("merged_into")) == canonical_key):
            return _topic_public_row(target_row)
        if source_row.get("state") == TOPIC_STATE_MERGED:
            # Уже слита в другую каноническую тему — не перепривязываем молча.
            return _topic_public_row(target_row)
        await conn.execute(
            f"INSERT INTO {MCA_TOPIC_LINKS_TABLE} (topic_id, chat_id, "
            "link_key, episode_id, story_id, source_ref_from, source_ref_to, "
            "weight, created_at, updated_at) SELECT ?, chat_id, link_key, "
            "episode_id, story_id, source_ref_from, source_ref_to, weight, "
            f"created_at, updated_at FROM {MCA_TOPIC_LINKS_TABLE} "
            "WHERE topic_id = ? AND 1=1 "
            "ON CONFLICT(topic_id, link_key) DO NOTHING",
            (int(target_row["topic_id"]), int(source_row["topic_id"])))
        cursor = await conn.execute(
            f"DELETE FROM {MCA_TOPIC_LINKS_TABLE} WHERE topic_id = ?",
            (int(source_row["topic_id"]),))
        moved = int(cursor.rowcount or 0)
        await conn.execute(
            f"UPDATE {MCA_TOPICS_TABLE} SET state = ?, merged_into = ?, "
            "revision = revision + 1, updated_at = ? WHERE topic_id = ?",
            (TOPIC_STATE_MERGED, canonical_key, stamp,
             int(source_row["topic_id"])))
        await conn.execute(
            f"UPDATE {MCA_TOPICS_TABLE} SET revision = revision + 1, "
            "updated_at = ? WHERE topic_id = ?",
            (stamp, int(target_row["topic_id"])))
        target_row = await _fetch_topic_row(
            conn, chat_id, int(target_row["topic_id"]))
        return _topic_public_row(target_row)

    result = await db.write_transaction(
        _body, op_name="mca_topics_merge")
    if result is not None:
        await reaggregate_topic(db, chat_id, result["topic_id"], now=now)
        row = await _fetch_topic_row(db.db, chat_id, int(result["topic_id"]))
        if row is not None:
            return _topic_public_row(row)
    return result


async def split_topic(db, chat_id: int, source_key, new_key, *, link_keys=None,
                      episode_ids=None, story_ids=None, now=None) -> dict:
    """Выделить часть ссылок `source_key` в новую тему `new_key`.

    `link_keys`/`episode_ids`/`story_ids` — явные селекторы (обязателен хотя
    бы один непустой). Новая тема создаётся с устойчивым `new_key`; исходная
    строка и её `topic_id` сохраняются. Повтор без оставшихся ссылок — no-op.
    """
    source = _normalize_key(source_key)
    new = _normalize_key(new_key)
    if source == new:
        raise ValueError("split: source_key и new_key должны различаться")
    selector_keys = {str(value) for value in (link_keys or ()) if value}
    selector_episodes = {str(value) for value in (episode_ids or ()) if value}
    selector_stories = {str(value) for value in (story_ids or ()) if value}
    if not (selector_keys or selector_episodes or selector_stories):
        raise ValueError("split: нужен хотя бы один селектор ссылок")
    stamp = _now(now)

    async def _body(conn):
        requested = await _fetch_topic_row(conn, chat_id, source)
        if requested is None:
            raise ValueError("split: исходная тема не найдена")
        if requested.get("state") == TOPIC_STATE_MERGED:
            raise ValueError("split: исходная тема уже слита")
        source_row = requested
        cursor = await conn.execute(
            f"SELECT * FROM {MCA_TOPIC_LINKS_TABLE} WHERE topic_id = ? "
            "ORDER BY link_id", (int(source_row["topic_id"]),))
        candidates = [dict(row) for row in await cursor.fetchall()]
        selected = [
            row for row in candidates
            if (not selector_keys or row["link_key"] in selector_keys)
            and (not selector_episodes
                 or str(row.get("episode_id")) in selector_episodes)
            and (not selector_stories
                 or str(row.get("story_id")) in selector_stories)
        ]
        new_row = await _fetch_topic_row(conn, chat_id, new)
        if not selected:
            # Ничего не выделяем: не создаём пустую тему как побочный эффект.
            return {"topic": (_topic_public_row(new_row)
                              if new_row is not None else None),
                    "moved": 0}
        if new_row is None:
            await conn.execute(
                f"INSERT INTO {MCA_TOPICS_TABLE} (chat_id, topic_key, name, "
                "description, first_ts, last_ts, state, merged_into, revision, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (int(chat_id), new, "", "", None, None, TOPIC_STATE_ACTIVE,
                 None, 1, stamp, stamp))
            new_row = await _fetch_topic_row(conn, chat_id, new)
        if new_row.get("state") == TOPIC_STATE_MERGED:
            raise ValueError("split: целевая тема слита")
        moved = 0
        for row in selected:
            await conn.execute(
                f"INSERT INTO {MCA_TOPIC_LINKS_TABLE} (topic_id, chat_id, "
                "link_key, episode_id, story_id, source_ref_from, "
                "source_ref_to, weight, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(topic_id, link_key) DO NOTHING",
                (int(new_row["topic_id"]), int(chat_id), row["link_key"],
                 row.get("episode_id"), row.get("story_id"),
                 row.get("source_ref_from"), row.get("source_ref_to"),
                 float(row.get("weight") or 1.0), row.get("created_at", stamp),
                 stamp))
            cursor = await conn.execute(
                f"DELETE FROM {MCA_TOPIC_LINKS_TABLE} "
                "WHERE link_id = ? AND topic_id = ?",
                (int(row["link_id"]), int(source_row["topic_id"])))
            moved += int(cursor.rowcount or 0)
        if moved:
            await conn.execute(
                f"UPDATE {MCA_TOPICS_TABLE} SET revision = revision + 1, "
                "updated_at = ? WHERE topic_id = ?",
                (stamp, int(source_row["topic_id"])))
            await conn.execute(
                f"UPDATE {MCA_TOPICS_TABLE} SET revision = revision + 1, "
                "updated_at = ? WHERE topic_id = ?",
                (stamp, int(new_row["topic_id"])))
        return {"topic": _topic_public_row(new_row), "moved": moved}

    result = await db.write_transaction(
        _body, op_name="mca_topics_split")
    if result["moved"]:
        await reaggregate_topic(db, chat_id, result["topic"]["topic_id"],
                                now=now)
        await reaggregate_topic(db, chat_id, source, now=now)
        row = await _fetch_topic_row(
            db.db, chat_id, int(result["topic"]["topic_id"]))
        if row is not None:
            result["topic"] = _topic_public_row(row)
    return result


# ── чтение эпизодов/сообщений для агрегатов ─────────────────────────────────

async def _load_topic_links(conn, chat_id: int, topic_id: int) -> list[dict]:
    cursor = await conn.execute(
        f"SELECT link_id, link_key, episode_id, story_id, source_ref_from, "
        f"source_ref_to, weight FROM {MCA_TOPIC_LINKS_TABLE} "
        "WHERE chat_id = ? AND topic_id = ? ORDER BY link_id",
        (int(chat_id), int(topic_id)))
    return [dict(row) for row in await cursor.fetchall()]


async def _expand_story_episodes(conn, chat_id: int,
                                 story_ids: list[str]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for chunk in _chunks(sorted(set(story_ids))):
        cursor = await conn.execute(
            "SELECT l.story_id, l.episode_id "
            "FROM mca_story_episode_links l "
            "JOIN mca_stories s ON s.story_id = l.story_id "
            "WHERE s.chat_id = ? AND l.story_id IN ("
            + _placeholders(len(chunk)) + ") "
            "ORDER BY l.story_id, l.order_no, l.episode_id",
            (int(chat_id), *chunk))
        for row in await cursor.fetchall():
            result.setdefault(str(row["story_id"]), []).append(
                str(row["episode_id"]))
    return result


async def _load_episodes(conn, chat_id: int,
                         episode_ids: list[str]) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for chunk in _chunks(sorted(set(episode_ids))):
        cursor = await conn.execute(
            "SELECT episode_id, event_start_ts, event_end_ts, "
            "participants_json, message_keys_json FROM mca_episodes "
            "WHERE chat_id = ? AND episode_id IN ("
            + _placeholders(len(chunk)) + ")",
            (int(chat_id), *chunk))
        for row in await cursor.fetchall():
            result[str(row["episode_id"])] = {
                "episode_id": str(row["episode_id"]),
                "event_start_ts": _int_or_none(row["event_start_ts"]),
                "event_end_ts": _int_or_none(row["event_end_ts"]),
                "participants": tuple(
                    str(value) for value in _json_list(
                        row["participants_json"]) if value not in (None, "")),
                "message_keys": tuple(
                    str(value) for value in _json_list(
                        row["message_keys_json"]) if value),
            }
    return result


async def _resolve_key_timestamps(conn, chat_id: int,
                                  keys: list[str]) -> dict[str, int]:
    db_ids: set[int] = set()
    tg_ids: set[int] = set()
    for key in keys:
        parts = _message_key_parts(key)
        if parts is None:
            continue
        kind, identifier = parts
        if kind == "db":
            db_ids.add(identifier)
        else:
            tg_ids.add(identifier)
    stamps: dict[str, int] = {}
    for chunk in _chunks(sorted(db_ids)):
        cursor = await conn.execute(
            "SELECT id, timestamp FROM smart_messages "
            "WHERE chat_id = ? AND id IN ("
            + _placeholders(len(chunk)) + ")",
            (int(chat_id), *chunk))
        for row in await cursor.fetchall():
            stamps[f"{int(chat_id)}:db:{int(row['id'])}"] = int(
                row["timestamp"])
    for chunk in _chunks(sorted(tg_ids)):
        cursor = await conn.execute(
            "SELECT tg_message_id, MIN(timestamp) AS timestamp "
            "FROM smart_messages WHERE chat_id = ? "
            "AND tg_message_id IN (" + _placeholders(len(chunk)) + ") "
            "GROUP BY tg_message_id",
            (int(chat_id), *chunk))
        for row in await cursor.fetchall():
            stamps[f"{int(chat_id)}:tg:{int(row['tg_message_id'])}"] = int(
                row["timestamp"])
    return stamps


@dataclasses.dataclass
class _TopicData:
    links: list[dict]
    episodes: dict[str, dict]
    timestamps: dict[str, int]
    episode_ids: set[str]
    message_keys: set[str]
    participants: set[str]


async def _load_topic_data(conn, chat_id: int, topic_id: int) -> _TopicData:
    links = await _load_topic_links(conn, chat_id, topic_id)
    story_ids = [str(link["story_id"]) for link in links
                 if link.get("story_id")]
    expanded = await _expand_story_episodes(conn, chat_id, story_ids)
    episode_ids: set[str] = set()
    for link in links:
        if link.get("episode_id"):
            episode_ids.add(str(link["episode_id"]))
        if link.get("story_id"):
            episode_ids.update(expanded.get(str(link["story_id"]), ()))
    episodes = await _load_episodes(conn, chat_id, sorted(episode_ids))
    message_keys: set[str] = set()
    participants: set[str] = set()
    for episode in episodes.values():
        message_keys.update(episode["message_keys"])
        participants.update(episode["participants"])
    timestamps = await _resolve_key_timestamps(
        conn, chat_id, sorted(message_keys))
    return _TopicData(
        links=links, episodes=episodes, timestamps=timestamps,
        episode_ids=episode_ids, message_keys=message_keys,
        participants=participants)


def _episode_anchor_ts(episode: dict,
                       timestamps: dict[str, int]) -> int | None:
    known = [timestamps[key] for key in episode["message_keys"]
             if key in timestamps]
    if known:
        return min(known)
    return episode["event_start_ts"] or episode["event_end_ts"]


# ── покрытие/период ─────────────────────────────────────────────────────────

def _coverage_summary(rows: dict[str, dict], months: list[str]) -> dict:
    """Статус покрытия для набора месяцев; пропуск строки = gap/partial."""
    periods: list[dict] = []
    gaps: list[str] = []
    complete = True
    for period in months:
        row = rows.get(period)
        if row is None:
            gaps.append(period)
            complete = False
            periods.append({"period": period, "present": False,
                            "status": "gap", "msgs_total": None,
                            "verified_unique": None, "share": None})
            continue
        total = int(row.get("msgs_total") or 0)
        verified = int(row.get("verified_unique") or 0)
        share = (verified / total) if total else None
        status = ("complete" if total > 0 and verified >= total
                  else ("partial" if total > 0 else "unknown"))
        if status != "complete":
            complete = False
        periods.append({"period": period, "present": True, "status": status,
                        "msgs_total": total, "verified_unique": verified,
                        "share": share})
    if not months:
        overall = "unknown"
    elif complete:
        overall = "complete"
    else:
        overall = "partial"
    return {"status": overall, "periods": periods, "gaps": gaps}


async def _coverage_rows(conn, chat_id: int,
                         months: list[str]) -> dict[str, dict]:
    if not months:
        return {}
    rows: dict[str, dict] = {}
    for chunk in _chunks(sorted(set(months))):
        cursor = await conn.execute(
            "SELECT period, msgs_total, verified_unique, episodes "
            "FROM mca_archive_coverage WHERE chat_id = ? AND period IN ("
            + _placeholders(len(chunk)) + ")",
            (int(chat_id), *chunk))
        for row in await cursor.fetchall():
            rows[str(row["period"])] = {
                "msgs_total": int(row["msgs_total"] or 0),
                "verified_unique": int(row["verified_unique"] or 0),
                "episodes": int(row["episodes"] or 0),
            }
    return rows


async def _chat_period_status(conn, chat_id: int, months: list[str]) -> dict:
    """Есть ли у запрошенного периода подтверждённый/сырой корпус.

    `unknown` — ни строк покрытия, ни сообщений: 0 не выдаётся за измерение.
    """
    months_with_messages: dict[str, int] = {}
    for period in months:
        bounds = _month_bounds(period)
        if bounds is None:
            continue
        cursor = await conn.execute(
            "SELECT COUNT(*) AS c FROM smart_messages "
            "WHERE chat_id = ? AND timestamp >= ? AND timestamp < ?",
            (int(chat_id), bounds[0], bounds[1]))
        row = await cursor.fetchone()
        count = int(row["c"] or 0) if row is not None else 0
        if count > 0:
            months_with_messages[period] = count
    coverage_rows = await _coverage_rows(conn, chat_id, months)
    known = bool(months_with_messages or coverage_rows)
    return {
        "status": "covered" if known else "unknown",
        "months_with_messages": months_with_messages,
        "coverage": (_coverage_summary(coverage_rows, months) if known else {
            "status": "unknown", "periods": [], "gaps": []}),
    }


# ── маркеры ─────────────────────────────────────────────────────────────────

def _monthly_activity(data: _TopicData) -> dict[str, dict]:
    """Месяц → {messages, episodes, min_ts, max_ts} (полная история темы)."""
    buckets: dict[str, dict] = {}

    def _bucket(period: str) -> dict:
        return buckets.setdefault(period, {
            "messages": 0, "episodes": 0, "min_ts": None, "max_ts": None})

    for key in data.message_keys:
        stamp = data.timestamps.get(key)
        period = _month_of_ts(stamp)
        if period is None:
            continue
        bucket = _bucket(period)
        bucket["messages"] += 1
        bucket["min_ts"] = (stamp if bucket["min_ts"] is None
                            else min(bucket["min_ts"], stamp))
        bucket["max_ts"] = (stamp if bucket["max_ts"] is None
                            else max(bucket["max_ts"], stamp))
    seen_episodes: set[str] = set()
    for episode_id, episode in data.episodes.items():
        if episode_id in seen_episodes:
            continue
        seen_episodes.add(episode_id)
        anchor = _episode_anchor_ts(episode, data.timestamps)
        period = _month_of_ts(anchor)
        if period is None:
            continue
        bucket = _bucket(period)
        bucket["episodes"] += 1
        if anchor is not None:
            bucket["min_ts"] = (anchor if bucket["min_ts"] is None
                                else min(bucket["min_ts"], anchor))
            bucket["max_ts"] = (anchor if bucket["max_ts"] is None
                                else max(bucket["max_ts"], anchor))
    return buckets


def _burst_marker(activity: dict[str, dict]) -> dict:
    active = [(period, int(info["messages"])) for period, info in
              sorted(activity.items()) if int(info["messages"]) > 0]
    if len(active) < BURST_MIN_ACTIVE_MONTHS:
        return {"measured": False, "method": BURST_METHOD,
                "threshold": BURST_Z_THRESHOLD,
                "reason": "insufficient_months",
                "active_months": len(active), "mean": None, "std": None,
                "months": []}
    counts = [count for _, count in active]
    mean = statistics.fmean(counts)
    std = statistics.pstdev(counts)
    months: list[dict] = []
    if std > 0:
        for period, count in active:
            zscore = (count - mean) / std
            if zscore >= BURST_Z_THRESHOLD:
                months.append({"period": period, "messages": count,
                               "zscore": round(zscore, 3)})
    return {"measured": True, "method": BURST_METHOD,
            "threshold": BURST_Z_THRESHOLD, "reason": None,
            "active_months": len(active), "mean": round(mean, 3),
            "std": round(std, 3), "months": months}


def _gap_markers(activity: dict[str, dict]) -> tuple[list[dict], list[dict]]:
    active = sorted(
        (period, info) for period, info in activity.items()
        if int(info["messages"]) > 0 or int(info["episodes"]) > 0)
    gaps: list[dict] = []
    returns: list[dict] = []
    for previous, current in zip(active, active[1:]):
        previous_period, previous_info = previous
        current_period, current_info = current
        distance = _month_index(current_period) - _month_index(previous_period)
        if distance < GAP_MONTHS:
            continue
        previous_max = previous_info.get("max_ts")
        current_min = current_info.get("min_ts")
        gap_days = None
        if previous_max is not None and current_min is not None:
            gap_days = max(0, int((current_min - previous_max) // 86400))
        gaps.append({"from_period": previous_period,
                     "to_period": current_period,
                     "missing_months": distance - 1,
                     "gap_days": gap_days})
        returns.append({"period": current_period,
                        "after_gap_months": distance,
                        "gap_days": gap_days})
    return gaps, returns


def _series_from_activity(activity: dict[str, dict],
                          months: list[str] | None) -> tuple[list[dict], bool]:
    periods = sorted(activity)
    if months is not None:
        allowed = set(months)
        periods = [period for period in periods if period in allowed]
    truncated = len(periods) > MAX_SERIES_POINTS
    if truncated:
        periods = periods[:MAX_SERIES_POINTS]
    return ([{"period": period,
              "episodes": int(activity[period]["episodes"]),
              "messages": int(activity[period]["messages"])}
             for period in periods], truncated)


# ── MetricResult ────────────────────────────────────────────────────────────

_HUMAN_LABELS = {
    UNIT_TOPICS: "зарегистрированных тем",
    UNIT_EPISODES: "эпизодов",
    UNIT_MESSAGES: "сообщений",
}


def _metric_result(*, unit: str, value: int | None, status: str,
                   chat_id: int, coverage: str, time_bounds: dict,
                   data_as_of: int | None, watermark: dict,
                   topic_key: str | None = None, period: str | None = None,
                   reason: str | None = None) -> chat_stats.MetricResult:
    spec = "|".join((
        TOPIC_METHOD, str(chat_id), str(topic_key or "-"),
        str(period or "all"), unit))
    digest = hashlib.sha1(spec.encode("utf-8")).hexdigest()
    return chat_stats.MetricResult(
        metric_id=f"tp:{digest[:12]}",
        status=status,
        value=(int(value) if value is not None else None),
        unit=unit,
        query_spec_hash=digest,
        human_label=_HUMAN_LABELS.get(unit, unit),
        scope={"chat_id": int(chat_id), "topic_key": topic_key,
               "period": period or "all"},
        coverage=coverage,
        time_bounds=dict(time_bounds),
        data_as_of=int(data_as_of or 0),
        watermark=dict(watermark),
        reason=reason,
        metric=unit,
        method=TOPIC_METHOD,
        method_label=TOPIC_METHOD,
    )


# ── агрегат одной темы ──────────────────────────────────────────────────────

def _aggregate_payload(*, row: dict, data: _TopicData, months: list[str] | None,
                       coverage: dict, period: str | None,
                       include_links: bool) -> tuple[dict, dict]:
    activity = _monthly_activity(data)
    full_series, truncated = _series_from_activity(activity, months)
    burst = _burst_marker(activity)
    gaps, returns = _gap_markers(activity)
    allowed = set(months) if months is not None else None

    window_episodes: set[str] = set()
    window_messages: set[str] = set()
    window_participants: set[str] = set()
    for episode_id, episode in data.episodes.items():
        anchor = _episode_anchor_ts(episode, data.timestamps)
        in_window = allowed is None
        if allowed is not None:
            if _month_of_ts(anchor) in allowed:
                in_window = True
            elif any(_month_of_ts(data.timestamps.get(key)) in allowed
                     for key in episode["message_keys"]):
                in_window = True
        if not in_window:
            continue
        window_episodes.add(episode_id)
        window_participants.update(episode["participants"])
        for key in episode["message_keys"]:
            stamp = data.timestamps.get(key)
            if allowed is None or _month_of_ts(stamp) in allowed:
                window_messages.add(key)

    stamps = [data.timestamps[key] for key in window_messages
              if key in data.timestamps]
    if not stamps and allowed is None:
        stamps = [event for event in
                  (_int_or_none(episode.get("event_start_ts"))
                   for episode in data.episodes.values()) if event is not None]
    if allowed is not None:
        stamps = [stamp for stamp in stamps
                  if _month_of_ts(stamp) in allowed]

    full_stamps = [data.timestamps[key] for key in data.message_keys
                   if key in data.timestamps]
    if not full_stamps:
        full_stamps = [event for event in
                       (_int_or_none(episode.get("event_start_ts"))
                        for episode in data.episodes.values())
                       if event is not None]
    full_first = min(full_stamps) if full_stamps else None
    full_last = max(full_stamps) if full_stamps else None
    days = {_day_of_ts(stamp) for stamp in stamps if _day_of_ts(stamp)}
    weeks = {_week_of_ts(stamp) for stamp in stamps if _week_of_ts(stamp)}
    month_keys = {_month_of_ts(stamp) for stamp in stamps
                  if _month_of_ts(stamp)}
    window_first = min(stamps) if stamps else None
    window_last = max(stamps) if stamps else None

    if not data.message_keys:
        time_source = "episode_events" if any(
            episode.get("event_start_ts")
            for episode in data.episodes.values()) else "unknown"
    elif all(key in data.timestamps for key in data.message_keys):
        time_source = "messages"
    elif not data.timestamps:
        time_source = "episode_events" if any(
            episode.get("event_start_ts")
            for episode in data.episodes.values()) else "unknown"
    else:
        time_source = "mixed"

    coverage_status = str(coverage.get("status") or "unknown")
    topic_metrics: dict[str, chat_stats.MetricResult] = {}
    for unit, value in ((UNIT_EPISODES, len(window_episodes)),
                        (UNIT_MESSAGES, len(window_messages))):
        if allowed is not None and coverage_status == "unknown":
            status = chat_stats.STATUS_UNSUPPORTED
            reported = None
            reason = "period_unknown"
        else:
            reported = int(value)
            status = ("partial" if coverage_status == "partial"
                      else chat_stats.STATUS_OK)
            reason = None
        topic_metrics[unit] = _metric_result(
            unit=unit, value=reported, status=status, chat_id=row["chat_id"],
            coverage=coverage_status,
            time_bounds={"from_ts": window_first, "to_ts": window_last},
            data_as_of=window_last, watermark={"max_timestamp": window_last},
            topic_key=str(row["topic_key"]), period=period, reason=reason)

    payload = _topic_public_row(row)
    payload.update({
        "first_ts": full_first,
        "last_ts": full_last,
        "counts": {
            "episodes": len(window_episodes),
            "messages": len(window_messages),
            "participants": len(window_participants),
            "active_days": len(days),
            "active_weeks": len(weeks),
            "active_months": len(month_keys),
        },
        "window": {"first_ts": window_first, "last_ts": window_last},
        "series": full_series,
        "series_truncated": truncated,
        "burst": burst,
        "gaps": gaps,
        "returns": returns,
        "coverage": coverage,
        "time_source": time_source,
        "metrics": topic_metrics,
    })
    if allowed is not None and coverage_status == "unknown":
        payload["counts"] = {
            "episodes": None, "messages": None, "participants": None,
            "active_days": None, "active_weeks": None, "active_months": None,
        }
        payload["series"] = []
        payload["burst"] = {"measured": False, "method": BURST_METHOD,
                            "threshold": BURST_Z_THRESHOLD,
                            "reason": "period_unknown", "active_months": 0,
                            "mean": None, "std": None, "months": []}
        payload["gaps"] = []
        payload["returns"] = []
        payload["window"] = {"first_ts": None, "last_ts": None}

    if include_links:
        rows = data.links[:EPISODE_LINKS_MAX]
        payload["links"] = [{
            "link_key": str(link["link_key"]),
            "episode_id": link.get("episode_id"),
            "story_id": link.get("story_id"),
            "source_ref_from": link.get("source_ref_from"),
            "source_ref_to": link.get("source_ref_to"),
            "weight": float(link.get("weight") or 1.0),
        } for link in rows]
        payload["links_total"] = len(data.links)
        payload["links_truncated"] = len(data.links) > len(rows)
        payload["episode_ids"] = sorted(data.episode_ids)[:EPISODE_LINKS_MAX]
        payload["episode_ids_total"] = len(data.episode_ids)
        payload["message_refs"] = sorted(data.message_keys)[:EPISODE_LINKS_MAX]
        payload["message_refs_total"] = len(data.message_keys)

    raw = {
        "episode_ids": set(window_episodes),
        "message_keys": set(window_messages),
        "participants": set(window_participants),
        "months": month_keys,
        "first_ts": window_first,
        "last_ts": window_last,
    }
    return payload, raw


async def aggregate_topic(db, chat_id: int, topic_ref, *, period=None,
                          include_links: bool = True, now=None) -> dict | None:
    """Агрегат темы по ID или `topic_key`; merge-редирект резолвится.

    Возвращает `None`, если тема не принадлежит чату. Для запрошенного
    периода без корпуса числа — `None`/`unsupported`, не ноль.
    """
    months = _period_months(period)
    conn = db.db
    row, chain = await _resolve_topic_row(conn, chat_id, topic_ref)
    if row is None:
        return None
    data = await _load_topic_data(conn, chat_id, int(row["topic_id"]))
    period_status = (await _chat_period_status(conn, chat_id, months)
                     if months is not None else None)
    if months is not None:
        coverage = period_status["coverage"]
    else:
        activity = _monthly_activity(data)
        coverage = _coverage_summary(
            await _coverage_rows(conn, chat_id, sorted(activity)),
            sorted(activity))
    payload, _ = _aggregate_payload(
        row=row, data=data, months=months, coverage=coverage,
        period=(period or "all"), include_links=include_links)
    payload["resolved_from"] = [
        {"topic_id": int(item["topic_id"]),
         "topic_key": str(item["topic_key"]),
         "state": str(item.get("state") or ""),
         "merged_into": item.get("merged_into")} for item in chain]
    if months is not None:
        payload["period_status"] = period_status["status"]
    payload["generated_at"] = _now(now)
    return payload


async def reaggregate_topic(db, chat_id: int, topic_ref, *, now=None) -> dict:
    """Пересчитать кэш `first_ts`/`last_ts` темы; повтор — no-op.

    Агрегаты счётчиков не кэшируются (считаются на чтении), поэтому повторный
    прогон идемпотентен: меняется только пара дат, если она реально устарела.
    """
    stamp = _now(now)
    conn = db.db
    row, _ = await _resolve_topic_row(conn, chat_id, topic_ref)
    if row is None:
        return {"updated": False, "reason": "not_found"}
    data = await _load_topic_data(conn, chat_id, int(row["topic_id"]))
    activity = _monthly_activity(data)
    stamps = [data.timestamps[key] for key in data.message_keys
              if key in data.timestamps]
    if not stamps:
        stamps = [event for event in
                  (_int_or_none(episode.get("event_start_ts"))
                   for episode in data.episodes.values()) if event is not None]
    first_ts = min(stamps) if stamps else None
    last_ts = max(stamps) if stamps else None
    changed = (first_ts != _int_or_none(row.get("first_ts"))
               or last_ts != _int_or_none(row.get("last_ts")))

    async def _body(conn_inner):
        await conn_inner.execute(
            f"UPDATE {MCA_TOPICS_TABLE} SET first_ts = ?, last_ts = ?, "
            "updated_at = ? WHERE topic_id = ?",
            (first_ts, last_ts, stamp, int(row["topic_id"])))
        return True

    if changed:
        await db.write_transaction(_body, op_name="mca_topics_reaggregate")
    return {"updated": bool(changed), "first_ts": first_ts,
            "last_ts": last_ts, "activity_months": len(activity)}


# ── список тем ──────────────────────────────────────────────────────────────

async def list_topics(db, chat_id: int, *, period=None, limit: int = 50,
                      offset: int = 0, include_merged: bool = False,
                      now=None, order: str = "recent") -> dict:
    """Каталог тем чата с точными агрегатами и MetricResult.

    `order="recent"` (по умолчанию) — прежняя страница по свежести.
    `order="messages"` — количественное ранжирование: агрегаты считаются для
    ВСЕХ активных тем, сортируются по точному числу сообщений, и только затем
    из полной совокупности берётся итоговая подборка `limit`/`offset`. Размер
    страницы не ограничивает исследование кандидатов.

    Итоги (`totals`) считаются объединением множеств: эпизод/сообщение, общие
    для нескольких тем, учитываются один раз. Для ранжирования итоги считаются
    по полной совокупности (`totals_scope="ranked_full_set"`).
    """
    months = _period_months(period)
    limit = max(1, int(limit))
    offset = max(0, int(offset))
    order = "messages" if str(order or "").strip().lower() == "messages" \
        else "recent"
    conn = db.db
    chat_period = (await _chat_period_status(conn, chat_id, months)
                   if months is not None else None)
    state_clause = "" if include_merged else " AND state = 'active'"
    cursor = await conn.execute(
        f"SELECT COUNT(*) AS c FROM {MCA_TOPICS_TABLE} "
        f"WHERE chat_id = ?{state_clause}", (int(chat_id),))
    total_count = int((await cursor.fetchone())["c"] or 0)
    if order == "messages":
        # Full candidate set: every registered topic, then exact aggregates,
        # then ranking. No LIMIT before the measurement.
        cursor = await conn.execute(
            f"SELECT * FROM {MCA_TOPICS_TABLE} WHERE chat_id = ?{state_clause} "
            "ORDER BY COALESCE(last_ts, 0) DESC, topic_id ASC",
            (int(chat_id),))
    else:
        cursor = await conn.execute(
            f"SELECT * FROM {MCA_TOPICS_TABLE} WHERE chat_id = ?{state_clause} "
            "ORDER BY COALESCE(last_ts, 0) DESC, topic_id ASC LIMIT ? OFFSET ?",
            (int(chat_id), limit, offset))
    rows = [dict(row) for row in await cursor.fetchall()]

    topics: list[dict] = []
    totals_raw = {"episode_ids": set(), "message_keys": set(),
                  "participants": set(), "months": set()}
    period_unknown = bool(months is not None
                          and chat_period["status"] == "unknown")
    for row in rows:
        data = await _load_topic_data(conn, chat_id, int(row["topic_id"]))
        if months is not None:
            coverage = chat_period["coverage"]
        else:
            activity = _monthly_activity(data)
            coverage = _coverage_summary(
                await _coverage_rows(conn, chat_id, sorted(activity)),
                sorted(activity))
        payload, raw = _aggregate_payload(
            row=row, data=data, months=months, coverage=coverage,
            period=(period or "all"), include_links=False)
        if months is not None and (payload["counts"]["episodes"] or 0) == 0 \
                and (payload["counts"]["messages"] or 0) == 0:
            continue
        if not period_unknown:
            totals_raw["episode_ids"].update(raw["episode_ids"])
            totals_raw["message_keys"].update(raw["message_keys"])
            totals_raw["participants"].update(raw["participants"])
            totals_raw["months"].update(raw["months"])
        topics.append(payload)

    ranked_total = None
    if order == "messages":
        # Rank the FULL measured set, then take the final selection.
        ranked_total = len(topics)

        def _rank_key(topic: dict):
            counts = topic.get("counts") or {}
            try:
                messages = int(counts.get("messages") or 0)
            except (TypeError, ValueError):
                messages = 0
            try:
                last_ts = int((topic.get("window") or {}).get("last_ts") or 0)
            except (TypeError, ValueError):
                last_ts = 0
            return (-messages, -last_ts, int(topic.get("topic_id") or 0))

        topics.sort(key=_rank_key)
        page_topics = topics[offset:offset + limit]
        has_more = offset + len(page_topics) < ranked_total
    else:
        page_topics = topics
        has_more = offset + len(rows) < total_count

    coverage_status = "unknown"
    if months is None:
        coverage = _coverage_summary(
            await _coverage_rows(conn, chat_id, sorted(totals_raw["months"])),
            sorted(totals_raw["months"]))
        coverage_status = coverage["status"]
    else:
        coverage = chat_period["coverage"]
        coverage_status = coverage["status"]

    if period_unknown:
        status = chat_stats.STATUS_UNSUPPORTED
    elif coverage_status == "partial":
        status = chat_stats.STATUS_PARTIAL
    else:
        status = chat_stats.STATUS_OK
    totals = {
        "topics": (ranked_total if ranked_total is not None
                   else len(page_topics)),
        "episodes": (None if period_unknown
                     else len(totals_raw["episode_ids"])),
        "messages": (None if period_unknown
                     else len(totals_raw["message_keys"])),
        "participants": (None if period_unknown
                         else len(totals_raw["participants"])),
    }
    # For ranking the totals and data_as_of describe the full measured set;
    # for the recency catalogue they keep the page semantics.
    stamp_topics = topics if order == "messages" else page_topics
    all_stamps = [
        stamp for stamp in (
            (topic.get("window") or {}).get("last_ts") for topic in stamp_topics)
        if stamp is not None]
    data_as_of = max(all_stamps) if all_stamps else None
    if period_unknown:
        totals["topics"] = None
    total_metrics = {}
    for unit in (UNIT_TOPICS, UNIT_EPISODES, UNIT_MESSAGES):
        value = None if period_unknown else totals[unit]
        total_metrics[unit] = _metric_result(
            unit=unit, value=value,
            status=(chat_stats.STATUS_UNSUPPORTED if period_unknown
                    else status),
            chat_id=chat_id, coverage=coverage_status,
            time_bounds={"from_ts": None, "to_ts": data_as_of},
            data_as_of=data_as_of,
            watermark={"max_timestamp": data_as_of},
            period=(period or "all"),
            reason=("period_unknown" if period_unknown else None))

    payload = {
        "enabled": True,
        "state": "ok",
        "chat_id": int(chat_id),
        "period": (period or "all"),
        "generated_at": _now(now),
        "limit": limit,
        "offset": offset,
        "has_more": has_more,
        "total_registered": total_count,
        "coverage": coverage,
        "period_status": (chat_period["status"] if months is not None
                          else "not_applicable"),
        "totals": totals,
        "totals_scope": ("ranked_full_set" if order == "messages"
                         else "page"),
        "topics": page_topics,
        "metrics": total_metrics,
        "order": order,
    }
    if ranked_total is not None:
        payload["ranked_total"] = ranked_total
    return payload


def jsonable(value):
    """Рекурсивно привести payload темы к JSON-совместимому виду.

    `MetricResult`/кортежи остаются типизированными внутри сервиса; наружу
    (read API и tool `query_chat_memory.topics`) уходит один и тот же
    JSON-снимок — второго представления измерения нет.
    """
    if dataclasses.is_dataclass(value):
        return jsonable(dataclasses.asdict(value))
    if isinstance(value, dict):
        return {key: jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    return value


def flatten_metric_results(payload: dict) -> tuple:
    """Все `MetricResult` из ответа (для NumericClaim/тестов)."""
    results: list = []
    for metric in (payload.get("metrics") or {}).values():
        if isinstance(metric, chat_stats.MetricResult):
            results.append(metric)
    for topic in payload.get("topics") or ():
        for metric in (topic.get("metrics") or {}).values():
            if isinstance(metric, chat_stats.MetricResult):
                results.append(metric)
    return tuple(results)


__all__ = [
    "MCA_TOPICS_TABLE",
    "MCA_TOPIC_LINKS_TABLE",
    "MEMORY_TOPICS_MIGRATION_STEP_NAME",
    "MCA_TOPICS_DDL_SQLITE",
    "MCA_TOPIC_LINKS_DDL_SQLITE",
    "MCA_TOPIC_INDEX_DDL",
    "TOPIC_STATE_ACTIVE",
    "TOPIC_STATE_MERGED",
    "UNIT_TOPICS",
    "UNIT_EPISODES",
    "UNIT_MESSAGES",
    "BURST_METHOD",
    "BURST_Z_THRESHOLD",
    "BURST_MIN_ACTIVE_MONTHS",
    "GAP_MONTHS",
    "MAX_SERIES_POINTS",
    "EPISODE_LINKS_MAX",
    "upsert_topic",
    "link_episode",
    "merge_topics",
    "split_topic",
    "reaggregate_topic",
    "aggregate_topic",
    "list_topics",
    "jsonable",
    "flatten_metric_results",
]
