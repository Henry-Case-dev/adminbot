"""LP-11-B TOPIC-CONSOLIDATION — инкрементальная, возобновляемая разметка
уже сохранённых эпизодов по темам реестра `mca_topics` (LP-11-A).

Границы (план `epic-living-personality/plan-sections-11-12.md` §3 LP-11-B):

* **Один реестр, одна L1-память.** Темы создаются/переиспользуются только
  через `services.memory_topics` (`upsert_topic`/`link_episode`), ссылки — в
  `mca_topic_links`. Второго графа/второй памяти/переиндексации нет; векторы
  не считаются (никаких `_embed`).
* **LLM — только service-роль и только на ПАЧКУ эпизодов.** Один вызов на
  техническую порцию (batch), ноль вызовов на сообщение. Промпт получает
  готовые summary/title эпизодов и словарь существующих тем; разметка —
  данные, качество формулировок не является контрактом.
* **Идемпотентность по наблюдаемым фактам.** Уже связанный эпизод (есть
  строка в `mca_topic_links`) повторно не размечается: повторный прогон —
  no-op, `link_episode`/`upsert_topic` не плодят строк. Курсор durable-задачи
  (`task_jobs.payload`) двигается только после применённой пачки; при
  прерывании продолжение идёт с курсора, а уже связанные эпизоды исключаются
  NOT EXISTS-условием. `batch_input_hash` фиксируется в payload как
  защитный маркер «этот вход уже применён».
* **Честные failure semantics.** Ошибка/таймаут провайдера или нечитаемый
  ответ → пачка не применяется, счётчик `errors`, курсор сдвигается (не
  бесконечный повтор), остальные пачки продолжают выполняться; job
  завершается `paused` с причиной (`partial` в результате), а не ложным
  `completed`. Провайдер-независимые пачки не блокируются.
* **Coverage — только существующим путём.** Затронутые месяцы обновляются
  через `mca_exploration.merge_coverage` (MAX-upsert), `extractor_version`
  существующей строки не подменяется.
* **R17.** Наружу — id/ключи/числа/причины; сырой текст сообщений и summary
  в лог не пишутся.

Durable-обвязка — существующая очередь `task_jobs` (coalesce key
``memory.topics.consolidate:<chat_id>``); нового планировщика/воркера нет.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
import unicodedata
from datetime import datetime, timezone

from services import mca_exploration, mca_gates, memory_topics
from services.task_supervisor import (
    JOB_CANCELLED,
    JOB_COMPLETED,
    JOB_FAILED,
    JOB_QUEUED,
    JOB_RUNNING,
    TaskJobStore,
)

logger = logging.getLogger(__name__)

TOPIC_CONSOLIDATION_JOB_KIND = "memory.topics.consolidate"
TOPIC_CONSOLIDATION_OWNER = "lp11b"
JOB_PAUSED = "paused"          # durable-статус честной частичной паузы

COVERAGE_EXTRACTOR_VERSION = ""

#: Технический размер пачки (backpressure по реальному контексту провайдера,
#: НЕ продуктовая квота): пачка останавливается по числу эпизодов ИЛИ по
#: суммарной длине текста. Один эпизод длиннее лимита уходит целиком и один —
#: содержимое не обрезается ради экономии.
BATCH_MAX_EPISODES = 40
BATCH_MAX_CHARS = 24000

#: Технический предел идентичности метки: реестр LP-11-A принимает
#: `topic_key` ≤ 200 символов, а тема должна оставаться стабильным ключом.
LABEL_MAX_CHARS = 120
TOPIC_KEY_PREFIX = "t1-"
TOPIC_KEY_HASH_CHARS = 20

#: Сколько имён уже существующих тем передать модели как словарь (это данные,
#: а не инструкции). Write-путь всё равно сводит дубли по нормализованному
#: имени, поэтому усечение словаря не создаёт вторую тему.
PROMPT_EXISTING_NAMES_MAX_CHARS = 4000

#: Технический backoff повторного прогона чата после partial-результата
#: (retry/backpressure, не продуктовая квота; сбрасывается успехом).
RETRY_BACKOFF_SECONDS = 3600

#: Как часто тик обслуживания смотрит на неразмеченные эпизоды.
TOPIC_CONSOLIDATION_TICK_SECONDS = 900

_RESOLVE_DEPTH_MAX = 10
_MESSAGE_KEYS_MAX_PARSE = 100000

_WHITESPACE_RE = re.compile(r"\s+")
_LABEL_STRIP_CHARS = " \t\r\n.,;:!?'\"`«»“”„()[]{}<>—–-"
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)

#: chat_id → epoch-секунда, до которой повторный прогон не запускается после
#: partial. In-memory by design: рестарт не скрывает работу навсегда.
_retry_after: dict[int, int] = {}


# ── identity/normalization ─────────────────────────────────────────────────

def normalize_label(raw) -> tuple[str, str] | None:
    """(display, match_key) или None для пустой/непригодной метки.

    Нормализация — детерминированная и общая для чтения/записи: NFKC,
    схлопывание пробелов, обрезка обрамляющей пунктуации, casefold и
    `ё`→`е` для ключа сравнения. Display сохраняет исходную форму (первое
    вхождение), поэтому «Игры» и «игры» — одна тема, а не две.
    """
    text = unicodedata.normalize("NFKC", str(raw or ""))
    text = _WHITESPACE_RE.sub(" ", text).strip()
    text = text.strip(_LABEL_STRIP_CHARS)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    if not text:
        return None
    if len(text) > LABEL_MAX_CHARS:
        text = text[:LABEL_MAX_CHARS].rstrip()
    key = text.casefold().replace("ё", "е")
    if not key:
        return None
    return text, key


def topic_key_for_label(label_key: str) -> str:
    """Устойчивый `topic_key` из нормализованной метки (без LLM/случайности).

    Одинаковая метка в одинаковом чате всегда даёт один ключ, поэтому повтор
    и параллельный прогон не создают вторую строку `mca_topics`.
    """
    material = f"topic-label-v1:{str(label_key or '')}"
    digest = hashlib.sha1(material.encode("utf-8")).hexdigest()
    return f"{TOPIC_KEY_PREFIX}{digest[:TOPIC_KEY_HASH_CHARS]}"


def _episode_signature(episode: dict) -> str:
    return "\x1e".join((
        str(episode.get("episode_id") or ""),
        str(episode.get("title") or ""),
        str(episode.get("summary") or ""),
    ))


def batch_input_hash(episodes) -> str:
    """Input-set hash пачки: стабилен при том же наборе эпизодов/текста."""
    material = "\x1f".join(sorted(_episode_signature(ep) for ep in episodes))
    return hashlib.sha1(material.encode("utf-8")).hexdigest()


def coalesce_key(chat_id: int) -> str:
    """Unique coalesce key durable-задачи (singleflight per chat)."""
    return f"{TOPIC_CONSOLIDATION_JOB_KIND}:{int(chat_id)}"


def default_payload(chat_id: int) -> dict:
    return {
        "chat_id": int(chat_id),
        "cursor_ts": 0,
        "cursor_episode_id": "",
        "last_batch_hash": None,
        "counters": {
            "batches": 0,
            "episodes": 0,
            "episodes_linked": 0,
            "topics_created": 0,
            "topics_reused": 0,
            "links": 0,
            "unresolved": 0,
            "errors": 0,
            "resumed_skips": 0,
        },
        "last_reason": None,
    }


# ── существующие темы (реестр + словарь nodes(topic)) ──────────────────────

async def _load_topic_rows(db, chat_id: int) -> list[dict]:
    cursor = await db.db.execute(
        f"SELECT * FROM {memory_topics.MCA_TOPICS_TABLE} "
        "WHERE chat_id = ? ORDER BY topic_id ASC", (int(chat_id),))
    return [dict(row) for row in await cursor.fetchall()]


class TopicIndex:
    """Нормализованное имя → каноническая (не merged) строка темы."""

    def __init__(self, rows: list[dict]) -> None:
        self.rows_by_key = {str(row["topic_key"]): row for row in rows}
        self.by_label: dict[str, dict] = {}
        for row in rows:
            canonical = self._canonical(row)
            if canonical is None:
                continue
            # В словарь попадают и имя слитой темы, и имя канонической:
            # метка, которую модель помнит по старому имени, не создаёт
            # вторую тему после merge — она ведёт к канонической строке.
            for candidate in (row, canonical):
                name = str(candidate.get("name") or "").strip()
                if not name:
                    name = str(candidate.get("topic_key") or "")
                parsed = normalize_label(name)
                if parsed is None:
                    continue
                # Старейшая строка выигрывает при историческом дубле имён —
                # детерминированно и без переименования чужого имени.
                self.by_label.setdefault(parsed[1], canonical)

    def _canonical(self, row: dict) -> dict | None:
        seen: set[str] = set()
        current = row
        depth = 0
        while (current is not None
               and current.get("state") == memory_topics.TOPIC_STATE_MERGED
               and current.get("merged_into") and depth < _RESOLVE_DEPTH_MAX):
            key = str(current["merged_into"])
            if key in seen:
                return None
            seen.add(key)
            current = self.rows_by_key.get(key)
            depth += 1
        if current is not None and \
                current.get("state") == memory_topics.TOPIC_STATE_MERGED:
            return None
        return current

    def resolve(self, label_key: str) -> dict | None:
        return self.by_label.get(label_key)

    def remember(self, label_key: str, display: str, topic_key: str) -> None:
        if label_key in self.by_label:
            return
        self.by_label[label_key] = {
            "topic_key": str(topic_key),
            "name": str(display),
            "state": memory_topics.TOPIC_STATE_ACTIVE,
            "merged_into": None,
        }
        self.rows_by_key[str(topic_key)] = self.by_label[label_key]


async def _node_topic_names(db, chat_id: int) -> list[str]:
    """Имена `nodes(entity_type='topic')` — словарь подсказок для модели.

    Это НЕ идентичность темы (решение плана: реестр — `mca_topics`); имена
    только помогают формулировать метки в уже принятом языке чата.
    """
    cursor = await db.db.execute(
        "SELECT DISTINCT entity_name FROM nodes WHERE chat_id = ? "
        "AND entity_type = 'topic' ORDER BY entity_name", (int(chat_id),))
    return [str(row["entity_name"]) for row in await cursor.fetchall()
            if str(row["entity_name"] or "").strip()]


def _existing_names_for_prompt(index: TopicIndex,
                               node_names: list[str]) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for row in sorted(index.by_label.values(),
                      key=lambda item: (-int(item.get("last_ts") or 0),
                                        str(item.get("topic_key") or ""))):
        name = str(row.get("name") or "").strip()
        parsed = normalize_label(name)
        if parsed is None or parsed[1] in seen:
            continue
        seen.add(parsed[1])
        names.append(parsed[0])
    for name in node_names:
        parsed = normalize_label(name)
        if parsed is None or parsed[1] in seen:
            continue
        seen.add(parsed[1])
        names.append(parsed[0])
    bounded: list[str] = []
    used = 0
    for name in names:
        cost = len(name) + 3
        if bounded and used + cost > PROMPT_EXISTING_NAMES_MAX_CHARS:
            bounded.append("… (список сокращён)")
            break
        bounded.append(name)
        used += cost
    return bounded


# ── промпт/парсинг (ровно один LLM-вызов на пачку) ─────────────────────────

def build_system_prompt() -> str:
    return (
        "Ты размечаешь уже сохранённые эпизоды разговоров по темам.\n"
        "Верни СТРОГО один JSON-объект без markdown и без пояснений:\n"
        '{"assignments":[{"episode_id":"<id из входа>",'
        '"topics":["<тема>","<тема>"]}]}\n'
        "Правила:\n"
        "- используй только episode_id из входа; неизвестные id не выдумывай;\n"
        "- тем у эпизода может быть несколько; перечисляй короткие темы, "
        "которые действительно есть в его тексте;\n"
        "- если эпизод ни о чём конкретном, верни пустой список topics;\n"
        "- если подходящая тема уже есть в словаре существующих тем, "
        "используй её формулировку;\n"
        "- не добавляй факты, оценки и объяснения."
    )


def build_user_prompt(episodes: list[dict],
                      existing_names: list[str]) -> str:
    lines: list[str] = []
    if existing_names:
        lines.append("Существующие темы чата (по возможности переиспользуй):")
        lines.extend(f"- {name}" for name in existing_names)
        lines.append("")
    lines.append("Эпизоды (JSON, по одному в строке):")
    for episode in episodes:
        lines.append(json.dumps({
            "episode_id": str(episode.get("episode_id") or ""),
            "title": str(episode.get("title") or ""),
            "summary": str(episode.get("summary") or ""),
        }, ensure_ascii=False))
    return "\n".join(lines)


def _extract_json_object(raw) -> dict | None:
    text = str(raw or "").strip()
    if not text:
        return None
    fence = _JSON_FENCE_RE.search(text)
    if fence is not None:
        text = fence.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(text[start:end + 1])
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def parse_assignments(raw) -> list[dict] | None:
    """Валидированный список assignment'ов или None для нечитаемого ответа."""
    payload = _extract_json_object(raw)
    if payload is None:
        return None
    items = payload.get("assignments")
    if not isinstance(items, list):
        return None
    assignments: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        episode_id = str(item.get("episode_id") or "").strip()
        topics = item.get("topics")
        if not episode_id or not isinstance(topics, list):
            continue
        labels = [str(topic) for topic in topics if str(topic or "").strip()]
        assignments.append({"episode_id": episode_id, "topics": labels})
    return assignments


def resolve_assignments(assignments: list[dict], batch_episode_ids: set[str],
                        index: TopicIndex) -> tuple[dict, dict]:
    """episode_id → {label_key: (topic_key, display)} + новые темы пачки.

    Дубли меток (в т.ч. «Игры»/«игры»/«ё») схлопываются в существующую тему;
    неизвестные метки получают детерминированный `topic_key`.
    """
    resolved: dict[str, dict] = {}
    new_topics: dict[str, str] = {}
    for assignment in assignments:
        episode_id = str(assignment.get("episode_id") or "")
        if episode_id not in batch_episode_ids:
            continue
        per_episode = resolved.setdefault(episode_id, {})
        for raw in assignment.get("topics") or ():
            parsed = normalize_label(raw)
            if parsed is None:
                continue
            display, label_key = parsed
            if label_key in per_episode:
                continue
            existing = index.resolve(label_key)
            if existing is not None:
                per_episode[label_key] = (
                    str(existing["topic_key"]),
                    str(existing.get("name") or display))
                continue
            key = topic_key_for_label(label_key)
            per_episode[label_key] = (key, display)
            new_topics.setdefault(key, display)
    return resolved, new_topics


# ── выборка эпизодов (keyset, без OFFSET, без повторной разметки) ──────────

async def _fetch_batch(db, chat_id: int, cursor_ts: int,
                       cursor_episode_id: str,
                       limit: int | None = None) -> list[dict]:
    if limit is None:
        limit = BATCH_MAX_EPISODES
    cursor = await db.db.execute(
        "SELECT e.episode_id, e.chat_id, e.title, e.summary, "
        "e.event_start_ts, e.event_end_ts, e.discovered_at, "
        "e.message_keys_json "
        "FROM mca_episodes e "
        "WHERE e.chat_id = ? "
        "AND (COALESCE(e.event_start_ts, 0) > ? "
        "OR (COALESCE(e.event_start_ts, 0) = ? AND e.episode_id > ?)) "
        "AND (TRIM(e.title) <> '' OR TRIM(e.summary) <> '') "
        "AND NOT EXISTS (SELECT 1 FROM mca_topic_links l "
        "WHERE l.chat_id = e.chat_id AND l.episode_id = e.episode_id) "
        "ORDER BY COALESCE(e.event_start_ts, 0) ASC, e.episode_id ASC "
        "LIMIT ?",
        (int(chat_id), int(cursor_ts), int(cursor_ts),
         str(cursor_episode_id or ""), max(1, int(limit))))
    return [dict(row) for row in await cursor.fetchall()]


def trim_batch(episodes: list[dict]) -> list[dict]:
    """Ограничить пачку техническим объёмом текста (минимум один эпизод)."""
    chosen: list[dict] = []
    used = 0
    for episode in episodes:
        size = len(str(episode.get("title") or "")) + \
            len(str(episode.get("summary") or ""))
        if chosen and used + size > BATCH_MAX_CHARS:
            break
        chosen.append(episode)
        used += size
    return chosen


def _batch_cursor(episodes: list[dict]) -> tuple[int, str]:
    last = episodes[-1]
    return (int(last.get("event_start_ts") or 0),
            str(last.get("episode_id") or ""))


def already_applied(payload: dict, cursor: tuple[int, str],
                    input_hash: str) -> bool:
    """Защитный маркер: этот вход уже применён на этой позиции курсора."""
    if not input_hash:
        return False
    if payload.get("last_batch_hash") != input_hash:
        return False
    return (int(payload.get("cursor_ts") or 0) == int(cursor[0])
            and str(payload.get("cursor_episode_id") or "") == str(cursor[1]))


# ── применение пачки (только публичный API реестра LP-11-A) ────────────────

async def apply_batch(db, chat_id: int, resolved: dict, new_topics: dict,
                      known_keys: set[str], *, now: int | None = None) -> dict:
    """Создать отсутствующие темы и идемпотентно связать эпизоды.

    `known_keys` — ключи, существовавшие до пачки: только они определяют
    «создано vs переиспользовано». Никаких прямых INSERT в реестр.
    """
    stamp = int(now if now is not None else time.time())
    counters = {"topics_created": 0, "topics_reused": 0, "links": 0,
                "episodes_linked": 0}
    for topic_key, display in new_topics.items():
        row = await memory_topics.upsert_topic(
            db, chat_id, topic_key, name=display, now=stamp)
        if row is not None:
            if str(topic_key) in known_keys:
                counters["topics_reused"] += 1
            else:
                counters["topics_created"] += 1
                known_keys.add(str(topic_key))
    linked_episodes: set[str] = set()
    for episode_id, labels in resolved.items():
        for topic_key, _display in labels.values():
            result = await memory_topics.link_episode(
                db, chat_id, topic_key, episode_id=episode_id, now=stamp)
            if result is None:
                continue
            counters["links"] += 1
            linked_episodes.add(str(episode_id))
    counters["episodes_linked"] = len(linked_episodes)
    return counters


# ── coverage строго через merge_coverage ──────────────────────────────────

def _month_bounds(period: str) -> tuple[int, int] | None:
    try:
        year, month = (int(part) for part in str(period).split("-"))
        start = datetime(year, month, 1, tzinfo=timezone.utc)
        end = (datetime(year + 1, 1, 1, tzinfo=timezone.utc) if month == 12
               else datetime(year, month + 1, 1, tzinfo=timezone.utc))
        return int(start.timestamp()), int(end.timestamp())
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _period_of_ts(ts) -> str | None:
    try:
        return time.strftime("%Y-%m", time.gmtime(int(ts)))
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _episode_period(episode: dict) -> str | None:
    return _period_of_ts(episode.get("event_start_ts")
                         or episode.get("discovered_at") or 0)


def _episode_message_keys(episode: dict) -> list[str]:
    raw = episode.get("message_keys_json")
    if isinstance(raw, list):
        return [str(key) for key in raw if key]
    if raw in (None, "", b""):
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []
    return [str(key) for key in parsed[:_MESSAGE_KEYS_MAX_PARSE] if key]


async def refresh_coverage(db, chat_id: int, episodes: list[dict],
                           *, now: int | None = None) -> dict:
    """Обновить `mca_archive_coverage` затронутых месяцев существующим путём.

    Определения совпадают с `compute_chat_coverage`: msgs_total — сообщения
    месяца, verified_unique — уникальные ключи сообщений эпизодов месяца
    (не больше msgs_total), episodes — число эпизодов месяца. MAX-upsert
    `merge_coverage` не занижает прежние значения; `extractor_version`
    существующей строки сохраняется. Уже записанный `msgs_total` не
    понижается (иначе MAX по verified мог бы дать share > 1 при усечённом
    архиве).
    """
    by_period: dict[str, list[dict]] = {}
    for episode in episodes:
        period = _episode_period(episode)
        if period is not None:
            by_period.setdefault(period, []).append(episode)
    updated: dict[str, dict] = {}
    for period, rows in sorted(by_period.items()):
        bounds = _month_bounds(period)
        if bounds is None:
            continue
        cursor = await db.db.execute(
            "SELECT msgs_total, verified_unique FROM mca_archive_coverage "
            "WHERE chat_id = ? AND period = ?", (int(chat_id), period))
        existing = await cursor.fetchone()
        cursor = await db.db.execute(
            "SELECT COUNT(*) AS c FROM smart_messages "
            "WHERE chat_id = ? AND timestamp >= ? AND timestamp < ?",
            (int(chat_id), bounds[0], bounds[1]))
        row = await cursor.fetchone()
        actual_total = int(row["c"] or 0) if row is not None else 0
        recorded_total = (int(existing["msgs_total"] or 0)
                          if existing is not None else 0)
        total = max(actual_total, recorded_total)
        if total <= 0:
            continue
        keys: set[str] = set()
        for episode in rows:
            keys.update(_episode_message_keys(episode))
        verified = min(len(keys), total)
        await mca_exploration.merge_coverage(
            db, int(chat_id), period, msgs_total=total,
            verified_unique=verified, episodes=len(rows),
            extractor_version=COVERAGE_EXTRACTOR_VERSION,
            preserve_extractor_version=True)
        updated[period] = {"msgs_total": total,
                           "verified_unique": verified,
                           "episodes": len(rows)}
    return updated


# ── durable job runner ────────────────────────────────────────────────────

class TopicConsolidationRunner:
    """Исполнитель durable-задачи (реентерабельный по `job_id`)."""

    def __init__(self, db, llm=None, *, cancel_cb=None) -> None:
        self._db = db
        self._llm = llm
        self._cancel_cb = cancel_cb
        self._store = TaskJobStore(db)
        self._fence = 0
        self._reason: str | None = None

    async def _load_payload(self, job_id: str) -> dict:
        cursor = await self._db.db.execute(
            "SELECT payload FROM task_jobs WHERE job_id = ?", (job_id,))
        row = await cursor.fetchone()
        try:
            data = json.loads(row["payload"] or "{}") if row else {}
        except (TypeError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        defaults = default_payload(int(data.get("chat_id") or 0))
        for key, value in defaults.items():
            data.setdefault(key, value)
        counters = data.get("counters")
        if not isinstance(counters, dict):
            counters = {}
            data["counters"] = counters
        for key, value in defaults["counters"].items():
            counters.setdefault(key, value)
        return data

    async def _checkpoint(self, job_id: str, payload: dict) -> None:
        payload_json = json.dumps(payload, ensure_ascii=False)
        now = int(time.time())

        async def _body(_conn):
            await self._db.db.execute(
                "UPDATE task_jobs SET payload = ?, progress_at = ?, "
                "updated_at = ? WHERE job_id = ?",
                (payload_json, now, now, job_id))
            return 1

        await self._db.write_transaction(
            _body, op_name="lp11b_topic_checkpoint")

    async def _finish(self, job_id: str, *, status: str,
                      reason_code: str | None = None,
                      payload: dict | None = None) -> None:
        if payload is not None:
            await self._checkpoint(job_id, payload)
        fence = getattr(self, "_fence", 0) or 0
        extra = {"fencing_token": fence} if fence else {}
        result_ref = None
        if payload is not None:
            result_ref = json.dumps({
                "status": "partial" if status == JOB_PAUSED else "complete",
                "reason": reason_code,
                "counters": payload.get("counters") or {},
            }, ensure_ascii=False)[:2000]
        await self._store.finish(job_id, status=status,
                                 reason_code=reason_code,
                                 result_ref=result_ref, **extra)

    def _cancelled(self) -> bool:
        if self._cancel_cb is None:
            return False
        try:
            return bool(self._cancel_cb())
        except Exception:
            return False

    async def _call_llm(self, chat_id: int, episodes: list[dict],
                        existing_names: list[str]) -> str:
        from services.model_slots import task_call_kwargs
        raw = await self._llm.generate(
            [{"role": "system", "content": build_system_prompt()},
             {"role": "user", "content": build_user_prompt(
                 episodes, existing_names)}],
            temperature=0.0, chat_id=int(chat_id),
            **task_call_kwargs("mca.exploration"))
        if isinstance(raw, str):
            return raw
        return str(getattr(raw, "text", "") or "")

    async def run(self, job_id: str) -> str:
        """Выполнить задачу до терминального статуса (реентерабельно)."""
        self._fence = 0
        self._reason = None
        if not mca_gates.topic_consolidation_enabled():
            await self._finish(job_id, status=JOB_CANCELLED,
                               reason_code="disabled")
            return JOB_CANCELLED
        payload = await self._load_payload(job_id)
        chat_id = int(payload["chat_id"])
        if not chat_id:
            await self._finish(job_id, status=JOB_FAILED,
                               reason_code="invalid_payload", payload=payload)
            return JOB_FAILED
        started = await self._store.mark_running(job_id)
        if not started:
            row = await self._store.get(job_id)
            return str((row or {}).get("status") or JOB_RUNNING)
        row = await self._store.get(job_id)
        self._fence = int((row or {}).get("fencing_token") or 0)
        if self._llm is None:
            await self._finish(job_id, status=JOB_PAUSED,
                               reason_code="llm_unavailable", payload=payload)
            return JOB_PAUSED

        index = TopicIndex(await _load_topic_rows(self._db, chat_id))
        known_keys = set(index.rows_by_key)
        existing_names = _existing_names_for_prompt(
            index, await _node_topic_names(self._db, chat_id))
        counters = payload["counters"]
        while True:
            if self._cancelled():
                await self._finish(job_id, status=JOB_CANCELLED,
                                   reason_code="cancelled", payload=payload)
                return JOB_CANCELLED
            await self._store.heartbeat(job_id)
            rows = await _fetch_batch(
                self._db, chat_id, int(payload.get("cursor_ts") or 0),
                str(payload.get("cursor_episode_id") or ""))
            if not rows:
                status = (JOB_PAUSED if int(counters.get("errors") or 0) > 0
                          else JOB_COMPLETED)
                reason = ("topic_consolidation_partial"
                          if status == JOB_PAUSED
                          else "topic_consolidation_completed")
                await self._finish(job_id, status=status, reason_code=reason,
                                   payload=payload)
                return status
            batch = trim_batch(rows)
            cursor = _batch_cursor(batch)
            input_hash = batch_input_hash(batch)
            if already_applied(payload, cursor, input_hash):
                # Тот же вход на той же позиции уже применён: не дублируем
                # строки/ссылки и не зовём провайдера повторно.
                counters["resumed_skips"] += 1
                payload["cursor_ts"], payload["cursor_episode_id"] = cursor
                await self._checkpoint(job_id, payload)
                continue
            try:
                raw = await self._call_llm(chat_id, batch, existing_names)
                assignments = parse_assignments(raw)
                if assignments is None:
                    raise ValueError("unreadable_llm_answer")
            except asyncio.CancelledError:
                await self._store.finish(
                    job_id, status="interrupted", reason_code="cancelled",
                    **({"fencing_token": self._fence}
                       if getattr(self, "_fence", 0) else {}))
                raise
            except Exception:
                # Провайдер/таймаут/нечитаемый ответ → честный partial,
                # остальные пачки не блокируются; эпизоды остаются
                # неразмеченными и будут подобраны следующим прогоном.
                counters["errors"] += 1
                self._reason = "model_unavailable"
                payload["cursor_ts"], payload["cursor_episode_id"] = cursor
                payload["last_reason"] = self._reason
                await self._checkpoint(job_id, payload)
                logger.warning(
                    "[lp11b] topic batch failed | chat=%s | reason=%s",
                    chat_id, self._reason)
                continue

            resolved, new_topics = resolve_assignments(
                assignments, {str(ep["episode_id"]) for ep in batch}, index)
            try:
                applied = await apply_batch(
                    self._db, chat_id, resolved, new_topics, known_keys)
                await refresh_coverage(self._db, chat_id, batch)
            except asyncio.CancelledError:
                await self._store.finish(
                    job_id, status="interrupted", reason_code="cancelled",
                    **({"fencing_token": self._fence}
                       if getattr(self, "_fence", 0) else {}))
                raise
            except Exception:
                counters["errors"] += 1
                self._reason = "apply_failed"
                payload["cursor_ts"], payload["cursor_episode_id"] = cursor
                payload["last_reason"] = self._reason
                await self._checkpoint(job_id, payload)
                logger.warning(
                    "[lp11b] topic batch apply failed | chat=%s", chat_id)
                continue

            for key in ("topics_created", "topics_reused", "links",
                        "episodes_linked"):
                counters[key] = int(counters.get(key) or 0) + int(
                    applied.get(key) or 0)
            counters["episodes"] += len(batch)
            counters["batches"] += 1
            counters["unresolved"] += max(
                0, len(batch) - int(applied.get("episodes_linked") or 0))
            # Новая тема этой пачки должна переиспользоваться следующими
            # пачками того же прогона (иначе вариант написания переименует
            # уже созданную тему).
            for topic_key, display in new_topics.items():
                parsed = normalize_label(display)
                if parsed is not None:
                    index.remember(parsed[1], display, topic_key)
            payload["cursor_ts"], payload["cursor_episode_id"] = cursor
            payload["last_batch_hash"] = input_hash
            await self._checkpoint(job_id, payload)


# ── enqueue/resume (существующая очередь) ──────────────────────────────────

async def get_active_job(db, chat_id: int) -> dict | None:
    cursor = await db.db.execute(
        "SELECT * FROM task_jobs WHERE coalesce_key = ? AND status IN (?, ?) "
        "ORDER BY created_at DESC LIMIT 1",
        (coalesce_key(chat_id), JOB_QUEUED, JOB_RUNNING))
    row = await cursor.fetchone()
    return dict(row) if row is not None else None


async def ensure_job(db, chat_id: int, *,
                     owner: str = TOPIC_CONSOLIDATION_OWNER) -> str:
    """Вернуть активную задачу чата или поставить новую (coalescing)."""
    store = TaskJobStore(db)
    active = await get_active_job(db, chat_id)
    if active is not None:
        if str(active.get("status")) == JOB_RUNNING:
            heartbeat_at = active.get("heartbeat_at")
            stale = (heartbeat_at is None
                     or time.time() - int(heartbeat_at) >
                     mca_gates.job_stale_seconds())
            if stale:
                await store.requeue(active["job_id"],
                                    reason_code="worker_lost")
        return str(active["job_id"])
    payload = json.dumps(default_payload(chat_id), ensure_ascii=False)
    return await store.enqueue(
        owner=owner, kind=TOPIC_CONSOLIDATION_JOB_KIND,
        coalesce_key=coalesce_key(chat_id), payload=payload, max_attempts=3)


def retry_blocked(chat_id: int, *, now: int | None = None) -> bool:
    until = _retry_after.get(int(chat_id))
    if not until:
        return False
    if int(now if now is not None else time.time()) >= int(until):
        _retry_after.pop(int(chat_id), None)
        return False
    return True


def _remember_partial(chat_id: int, *, now: int | None = None) -> None:
    _retry_after[int(chat_id)] = int(
        (now if now is not None else time.time()) + RETRY_BACKOFF_SECONDS)


async def _chat_ids_with_work(db) -> list[int]:
    cursor = await db.db.execute(
        "SELECT DISTINCT e.chat_id FROM mca_episodes e "
        "WHERE (TRIM(e.title) <> '' OR TRIM(e.summary) <> '') "
        "AND NOT EXISTS (SELECT 1 FROM mca_topic_links l "
        "WHERE l.chat_id = e.chat_id AND l.episode_id = e.episode_id) "
        "ORDER BY e.chat_id")
    return [int(row["chat_id"]) for row in await cursor.fetchall()]


async def _job_counters(db, job_id: str) -> dict:
    cursor = await db.db.execute(
        "SELECT payload, status FROM task_jobs WHERE job_id = ?", (job_id,))
    row = await cursor.fetchone()
    if row is None:
        return {}
    try:
        payload = json.loads(row["payload"] or "{}")
    except (TypeError, ValueError):
        return {"status": str(row["status"] or "")}
    counters = payload.get("counters")
    return dict(counters) if isinstance(counters, dict) else {
        "status": str(row["status"] or "")}


async def tick(db, *, llm, now: int | None = None) -> dict:
    """Тик обслуживания: разметить неразмеченные эпизоды всех чатов.

    Регистрируется в существующем `MemoryMaintenanceService`. Гейт читается
    здесь: OFF → ноль SQL и ноль LLM. Ошибка одного чата не рвёт остальные.
    """
    if not mca_gates.topic_consolidation_enabled():
        logger.debug("[lp11b] topic consolidation tick | gate OFF")
        return {"status": "disabled", "chats": 0, "jobs": []}
    stamp = int(now if now is not None else time.time())
    summary: dict = {"status": "ok", "chats": 0, "jobs": [],
                     "deferred": 0, "errors": 0}
    try:
        chat_ids = await _chat_ids_with_work(db)
    except Exception:
        logger.warning("[lp11b] topic candidates failed", exc_info=True)
        return {"status": "error", "reason": "candidate_scan_failed",
                "chats": 0, "jobs": []}
    summary["chats"] = len(chat_ids)
    for chat_id in chat_ids:
        if retry_blocked(chat_id, now=stamp):
            summary["deferred"] += 1
            continue
        try:
            job_id = await ensure_job(db, chat_id)
            status = await TopicConsolidationRunner(db, llm).run(job_id)
        except Exception:
            summary["errors"] += 1
            logger.warning("[lp11b] topic consolidation failed | chat=%s",
                           chat_id, exc_info=True)
            continue
        counters = await _job_counters(db, job_id)
        summary["jobs"].append({"chat_id": chat_id, "job_id": job_id,
                                "status": status})
        if status == JOB_PAUSED:
            _remember_partial(chat_id, now=stamp)
            summary["status"] = "partial"
        elif int(counters.get("unresolved") or 0) > 0:
            # Модель прочитала пачку, но не разметила часть эпизодов: прогон
            # честно завершён, однако повторять его каждые 15 минут нельзя —
            # неразмеченные эпизоды остаются для следующего прогона после
            # технического backoff (retry/backpressure, не квота).
            _remember_partial(chat_id, now=stamp)
            summary["status"] = "partial"
    return summary


__all__ = [
    "TOPIC_CONSOLIDATION_JOB_KIND",
    "TOPIC_CONSOLIDATION_TICK_SECONDS",
    "BATCH_MAX_EPISODES",
    "BATCH_MAX_CHARS",
    "LABEL_MAX_CHARS",
    "RETRY_BACKOFF_SECONDS",
    "normalize_label",
    "topic_key_for_label",
    "batch_input_hash",
    "coalesce_key",
    "default_payload",
    "build_system_prompt",
    "build_user_prompt",
    "parse_assignments",
    "resolve_assignments",
    "TopicIndex",
    "trim_batch",
    "already_applied",
    "apply_batch",
    "refresh_coverage",
    "TopicConsolidationRunner",
    "get_active_job",
    "ensure_job",
    "retry_blocked",
    "tick",
]
