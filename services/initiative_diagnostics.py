"""SOUL-1 W5 (SOUL-18.2/18.4/18.5) — жизнеспособность инициативы без вранья.

Задача слайса: показать ЧЕСТНУЮ воронку наблюдателя за окно, отделить
`health` (тики/задачи живы) от `outcome` (инициативное сообщение реально
доставлено), объяснить причины молчания и дать владельцу безопасную
проверку «Проверить инициативу» с полным trace до mock send.

Принципы модуля:
* **нули видны как нули** — ни одно плечо не подменяется «здоровьем»;
* **никаких выдуманных чисел** — если durable-данных нет, поле получает
  ``None``/``null`` и честную пометку о покрытии окна (``coverage``);
* **R17-safe** — наружу уходят только коды/числа/ID; сырой текст чата
  остаётся в БД и никогда не попадает в payload (исключение — ``preview``
  диагностики, и он предназначен владельцу, а не в логи/события);
* **диагностика не подменяет отправку** — mock-прогон не пишет воронку и
  не создаёт ни одного сообщения в чате.

Источники (все существующие):
* ``task_jobs`` kind='initiative.observe' — durable checkpoint-payload
  наблюдателя (накопительные счётчики + per-chat состояние);
* ``mca_events`` — оконные события воронки (ts-фильтр); читаются как есть
  (`SELECT *`), поэтому модуль не зависит от наличия необязательных колонок
  в старой БД; machine-токены берутся из существующей колонки `entity_ids`;
* ``mca_bot_outputs`` — source of truth доставленных инициативных сообщений
  (``tg_message_id``, ``correlation_id``, ``content_hash``);
* ``smart_messages`` — живой трафик чата (для отделения «задушено» от
  «в чате тихо»).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from services import initiative_observer as obs

logger = logging.getLogger(__name__)

#: События воронки инициативы (оконные COUNT).
SCAN_EVENT = "initiative_observer_scan"
OPPORTUNITY_EVENT = "initiative_opportunity"
DECIDED_EVENT = "initiative_decided"
WRITER_GENERATED_EVENT = "initiative_writer_generated"
WRITER_UNAVAILABLE_EVENT = "initiative_writer_unavailable"
RECHECK_PASSED_EVENT = "initiative_recheck_passed"
SENT_EVENT = "initiative_sent"
DIAGNOSTIC_EVENT = "initiative_observer_diagnostic"
MANIFEST_EVENT = "initiative_delivery_manifest"
CHECK_EVENT = "initiative_diagnostics_check"

INITIATIVE_EVENTS = (
    SCAN_EVENT, OPPORTUNITY_EVENT, DECIDED_EVENT, WRITER_GENERATED_EVENT,
    WRITER_UNAVAILABLE_EVENT, RECHECK_PASSED_EVENT, SENT_EVENT,
    DIAGNOSTIC_EVENT,
)

#: Плечо доставки в ledger (source of truth факта отправки).
OUTPUT_KIND_INITIATIVE = "initiative_reply"

#: Границы вердикта «живой чат» (SOUL-18.5: 2000+ сообщений за сутки).
BUSY_MESSAGES_PER_DAY = 2000
#: Сколько подряд идущих решений-молчаний считаем «затяжным молчанием».
SILENT_STREAK_MIN = 3
#: Максимум строк в компактных списках ответа (не аналитическая стена).
LIST_LIMIT = 5
#: Ограничение выборки событий окна (bounded чтение).
EVENT_ROWS_MAX = 4000
#: Сколько секунд без тика наблюдателя считаем «heartbeat не живой».
HEARTBEAT_STALE_SECONDS = 3 * 300


def _now(ts=None) -> int:
    return int(time.time() if ts is None else int(ts))


def _int(value, default: int = 0) -> int:
    try:
        if value is None:
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def _tokens_of(row: dict) -> list[str]:
    """Machine-токены события из колонки `entity_ids` (JSON-список)."""
    raw = row.get("entity_ids")
    if not raw:
        return []
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return []
    if isinstance(data, dict):
        return [str(k) for k in data.keys()] + [str(v) for v in data.values()]
    if isinstance(data, (list, tuple)):
        return [str(item) for item in data]
    return [str(data)]


def _token_value(tokens: list[str], prefix: str) -> str:
    marker = prefix + ":"
    for token in tokens:
        text = str(token)
        if text.startswith(marker):
            value = text[len(marker):]
            return "" if value == "-" else value
    return ""


def _split_decision_status(raw) -> tuple[str, str]:
    """G2: `status` = `action.delivery_kind` (`reply.text`, `react.react`).

    Старые события (до 24.10.2026) писали только action без `.` — читаются
    ровно как раньше: `("reply", "")`. Незнакомый формат не теряется:
    первая часть остаётся действием."""
    text = str(raw or "")
    action, _, kind = text.partition(".")
    return action, kind


async def _event_rows(db, since_ts: int, chat_id: int | None,
                      names: tuple | None = None) -> list[dict]:
    """События окна как словари (`SELECT *`; схема-терпимо)."""
    try:
        sql = "SELECT * FROM mca_events WHERE ts >= ?"
        params: list = [int(since_ts)]
        if names:
            sql += " AND event_name IN (" + ",".join("?" * len(names)) + ")"
            params.extend(names)
        if chat_id is not None:
            sql += " AND chat_id = ?"
            params.append(int(chat_id))
        sql += " ORDER BY ts DESC LIMIT ?"
        params.append(EVENT_ROWS_MAX)
        cursor = await db.db.execute(sql, tuple(params))
        return [dict(r) for r in await cursor.fetchall() or ()]
    except Exception:
        logger.warning("[w5] events read failed — zeros", exc_info=True)
        return []


# ── оконные COUNT событий ──────────────────────────────────────────────────

async def _events_window(db, since_ts: int, chat_id: int | None) -> dict:
    rows = await _event_rows(db, since_ts, chat_id, INITIATIVE_EVENTS)
    out = {name: 0 for name in INITIATIVE_EVENTS}
    for row in rows:
        name = str(row.get("event_name") or "")
        if name in out:
            out[name] += 1
    return out


async def _opportunities_by_kind(db, since_ts: int,
                                 chat_id: int | None) -> dict:
    """Возможности по видам (stage='opportunity:<kind>:<action>')."""
    rows = await _event_rows(db, since_ts, chat_id, (OPPORTUNITY_EVENT,))
    out: dict[str, int] = {}
    for row in rows:
        stage = str(row.get("stage") or "")
        parts = stage.split(":")
        if len(parts) < 3 or parts[0] != "opportunity" or parts[1] == "none":
            continue
        kind = parts[1] or "unknown"
        out[kind] = out.get(kind, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


async def _decision_rows(db, since_ts: int, chat_id: int | None,
                         limit: int = LIST_LIMIT) -> list[dict]:
    """Последние решения (action/outcome/reason) — без сырого текста."""
    rows = await _event_rows(db, since_ts, chat_id, (DECIDED_EVENT,))
    out: list[dict] = []
    for row in rows[:max(1, int(limit))]:
        code = str(row.get("reason_code") or "")
        tokens = _tokens_of(row)
        action, delivery_kind = _split_decision_status(row.get("status"))
        out.append({
            "ts": _int(row.get("ts")),
            "action": action,
            "delivery_kind": delivery_kind,
            "delivery": _token_value(tokens, "delivery"),
            "target_message_id": _token_value(tokens, "tgt"),
            "target_user_id": _token_value(tokens, "tgt_user"),
            "addressee_user_id": _token_value(tokens, "addr"),
            "correlation_id": (str(row.get("trace_id") or "")
                               or _token_value(tokens, "corr")),
            "outcome": str(row.get("outcome") or ""),
            "reason_code": code,
            "reason_label": obs.reason_label(code),
            "intent_id": _token_value(tokens, "intent"),
            "stage": str(row.get("stage") or ""),
        })
    return out


async def _silence_reasons(db, since_ts: int, chat_id: int | None,
                           limit: int = LIST_LIMIT) -> list[dict]:
    """Распределение причин молчания (решения + отказы до отправки)."""
    rows = await _event_rows(db, since_ts, chat_id, (DECIDED_EVENT,))
    counts: dict[str, int] = {}
    for row in rows:
        outcome = str(row.get("outcome") or "")
        if outcome not in ("silent", "cancelled", "skipped"):
            continue
        code = str(row.get("reason_code") or "") or "reason_not_recorded"
        counts[code] = counts.get(code, 0) + 1
    out = [{"reason_code": code, "label": obs.reason_label(code),
            "count": count}
           for code, count in counts.items()]
    out.sort(key=lambda item: -item["count"])
    return out[:max(1, int(limit))]


async def _action_counts(db, since_ts: int, chat_id: int | None) -> dict:
    rows = await _event_rows(db, since_ts, chat_id, (DECIDED_EVENT,))
    out = {"say": 0, "react": 0, "silent": 0, "cancelled": 0, "other": 0}
    for row in rows:
        # G2: `action.delivery_kind`; старая запись без `.` — только action.
        action, _kind = _split_decision_status(row.get("status"))
        if str(row.get("outcome") or "") == "cancelled":
            out["cancelled"] += 1
            continue
        if action in ("say", "react", "silent"):
            out[action] += 1
        else:
            out["other"] += 1
    return out


async def _last_ts(db, since_ts: int, chat_id: int | None,
                   names: tuple) -> dict:
    rows = await _event_rows(db, since_ts, chat_id, names)
    out = {name: 0 for name in names}
    for row in rows:
        name = str(row.get("event_name") or "")
        if name in out:
            out[name] = max(out[name], _int(row.get("ts")))
    return out


# ── durable-счётчики: оконная дельта по checkpoint-payload ─────────────────

def _payload_counters(row: dict) -> dict:
    try:
        data = json.loads((row.get("payload") or "") or "{}")
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    counters = data.get("counters")
    return counters if isinstance(counters, dict) else {}


def _job_stamp(row: dict) -> int:
    return _int(row.get("finished_at") or row.get("updated_at")
                or row.get("created_at"), 0)


async def _job_history(db, limit: int = 400) -> list[dict]:
    try:
        cursor = await db.db.execute(
            "SELECT payload, status, finished_at, updated_at, created_at "
            "FROM task_jobs WHERE kind = ? ORDER BY COALESCE(finished_at, "
            "updated_at, created_at) DESC LIMIT ?",
            (obs.OBSERVE_JOB_KIND, max(2, int(limit))))
        return [dict(r) for r in await cursor.fetchall()]
    except Exception:
        logger.warning("[w5] job history read failed", exc_info=True)
        return []


def _window_baseline(rows: list[dict], since_ts: int) -> tuple[dict, str, int]:
    """Базовая точка окна: САМЫЙ СТАРЫЙ прогон внутри окна.

    Так дельта (latest − baseline) описывает ровно окно с точностью до
    шага планировщика, а не «окно + произвольный хвост до предыдущего
    прогона». Покрытие честное: если история наблюдателя не дотягивается
    до начала окна, это видно как ``partial``/``insufficient``.
    """
    if not rows:
        return {}, "insufficient", 0
    inside = [row for row in rows if _job_stamp(row) > int(since_ts)]
    if not inside:
        return {}, "insufficient", 0
    baseline_row = inside[-1]
    delta_span = _job_stamp(rows[0]) - _job_stamp(baseline_row)
    oldest_reaches_back = _job_stamp(rows[-1]) <= int(since_ts)
    coverage = "full" if oldest_reaches_back else "partial"
    return _payload_counters(baseline_row), coverage, delta_span


async def _counter_deltas(db, since_ts: int) -> tuple[dict, str, dict]:
    rows = await _job_history(db)
    if not rows:
        return {}, "insufficient", {}
    newest = _payload_counters(rows[0])
    if len(rows) == 1:
        # единственный прогон: раскладывать накопленное по окну нельзя
        return dict(newest), "insufficient", newest
    baseline, coverage, _span = _window_baseline(rows, since_ts)
    if not baseline:
        return {}, "insufficient", newest
    delta: dict[str, int] = {}
    keys = ("passes", "observed", "eligible", "evals", "opportunities",
            "silent_decisions", "react_decisions", "sent", "intents_created",
            "writer_unavailable", "eval_unavailable", "errors",
            "scan_skipped")
    for key in keys:
        diff = _int(newest.get(key)) - _int(baseline.get(key))
        delta[key] = diff if diff > 0 else 0
    return delta, coverage, newest


async def _eval_skip_delta(db, since_ts: int) -> tuple[dict, str]:
    rows = await _job_history(db)
    if not rows:
        return {}, "insufficient"
    newest = dict(_payload_counters(rows[0]).get("eval_skips") or {})
    if len(rows) == 1:
        return {str(k): _int(v) for k, v in newest.items() if _int(v) > 0}, \
            "insufficient"
    baseline_row_counters, coverage, _span = _window_baseline(rows, since_ts)
    if not baseline_row_counters:
        return {}, "insufficient"
    baseline = dict(baseline_row_counters.get("eval_skips") or {})
    delta: dict[str, int] = {}
    for code, value in newest.items():
        diff = _int(value) - _int(baseline.get(code))
        if diff > 0:
            delta[str(code)] = diff
    return delta, coverage


# ── доставка и манифест ────────────────────────────────────────────────────

async def _delivered_rows(db, since_ts: int, chat_id: int | None) -> list[dict]:
    """Доставленные инициативные сообщения из ledger (R17-safe поля)."""
    out: list[dict] = []
    try:
        sql = ("SELECT output_id, chat_id, tg_message_id, sent_at, "
               "correlation_id, content_hash, delivery_status, "
               "LENGTH(COALESCE(content_text, '')) AS chars "
               "FROM mca_bot_outputs WHERE sent_at >= ? AND output_kind = ?")
        params: list = [int(since_ts), OUTPUT_KIND_INITIATIVE]
        if chat_id is not None:
            sql += " AND chat_id = ?"
            params.append(int(chat_id))
        sql += " ORDER BY sent_at DESC LIMIT 200"
        cursor = await db.db.execute(sql, tuple(params))
        for row in await cursor.fetchall() or ():
            row = dict(row)
            out.append({
                "output_id": _int(row.get("output_id")),
                "chat_id": _int(row.get("chat_id")),
                "message_id": (None if row.get("tg_message_id") is None
                               else _int(row.get("tg_message_id"))),
                "ts": _int(row.get("sent_at")),
                "correlation_id": str(row.get("correlation_id") or ""),
                "content_hash": str(row.get("content_hash") or ""),
                "chars": _int(row.get("chars")),
                "delivery_status": str(row.get("delivery_status") or ""),
            })
    except Exception:
        logger.warning("[w5] ledger read failed — sends empty", exc_info=True)
    return out


async def _manifest_refs(db, since_ts: int, chat_id: int | None) -> dict:
    """Core/Style/identity ревизии доставленных инициатив (по correlation_id).

    Источник — событие ``initiative_delivery_manifest``, которое пишет путь
    отправки инициативы (ревизии из единого Compose/Composer-манифеста).
    Нет события → пустая карта: панель обязана честно сказать «нет данных»,
    а не подставлять текущие значения задним числом."""
    rows = await _event_rows(db, since_ts, chat_id, (MANIFEST_EVENT,))
    refs: dict[str, dict] = {}
    for row in rows:
        tokens = _tokens_of(row)
        parsed = {
            "core_revision": _token_value(tokens, "core"),
            "style_policy_revision": _token_value(tokens, "style"),
            "identity_revision": _token_value(tokens, "identity"),
            "manifest_id": _token_value(tokens, "manifest"),
            "composer": _token_value(tokens, "composer"),
            "delivery": _token_value(tokens, "delivery"),
            "delivery_form": _token_value(tokens, "form"),
            "reply_to": _token_value(tokens, "reply"),
            "delivery_mismatch": _token_value(tokens, "mismatch"),
            "manifest_ts": _int(row.get("ts")),
            "manifest_message_id": None,
        }
        msg_token = _token_value(tokens, "msg")
        if msg_token:
            parsed["manifest_message_id"] = _int(msg_token)
        if not parsed["core_revision"]:
            # fallback: сводка в config_version (старые/усечённые события)
            parsed.update(_parse_manifest_version(
                str(row.get("config_version") or "")))
        correlation = _token_value(tokens, "corr")
        if correlation and correlation not in refs:
            refs[correlation] = parsed
        mid = parsed.get("manifest_message_id")
        if mid:
            refs["msg:%d" % int(mid)] = parsed
    return refs


def _parse_manifest_version(raw: str) -> dict:
    """Сводка `config_version` → словарь (три формата).

    Новый (24.10.2026): `core.<rev>_style.<rev>_ident.<rev>_man.<id>_c.<on>`
    — единственный формат, переживающий R17 code-валидатор (≤64 символа,
    только `[A-Za-z0-9_.:-]`); полные ревизии — в токенах события.
    Старый `core=<rev>;style=...` читается как раньше (обратная
    совместимость уже записанных событий)."""
    out = {"core_revision": "", "style_policy_revision": "",
           "identity_revision": "", "manifest_id": "", "composer": ""}
    text = str(raw or "")
    if not text:
        return out
    keys = {"core": "core_revision", "style": "style_policy_revision",
            "ident": "identity_revision", "identity": "identity_revision",
            "man": "manifest_id", "manifest": "manifest_id",
            "c": "composer", "composer": "composer"}
    if "=" not in text and "_" in text:
        for part in text.split("_"):
            key, _, value = part.partition(".")
            target = keys.get(key.strip())
            value = value.strip()
            if target and value and value != "-":
                out[target] = value
        return out
    if "=" not in text:
        return out
    for part in text.split(";"):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        target = keys.get(key.strip())
        value = value.strip()
        if target and value and value != "-":
            out[target] = value
    return out


def _manifest_ref_for_row(row: dict, refs: dict) -> dict:
    ref = refs.get(str(row.get("correlation_id") or "")) or {}
    if not ref and row.get("message_id") is not None:
        ref = refs.get("msg:%d" % int(row["message_id"])) or {}
    return ref or {}


def _duplicates(rows: list[dict]) -> int:
    """Сколько доставок продублировали уже отправленный текст (окно)."""
    counts: dict[str, int] = {}
    for row in rows:
        h = str(row.get("content_hash") or "")
        if not h:
            continue
        counts[h] = counts.get(h, 0) + 1
    return sum(max(0, value - 1) for value in counts.values())


async def _latency(db, since_ts: int, chat_id: int | None) -> dict:
    """Задержка «текст сгенерирован → доставлено» по связке намерения."""
    samples: list[int] = []
    generated_rows = await _event_rows(db, since_ts, chat_id,
                                      (WRITER_GENERATED_EVENT,))
    sent_rows = await _event_rows(db, since_ts, chat_id, (SENT_EVENT,))
    generated = {}
    for row in generated_rows:
        intent = _token_value(_tokens_of(row), "intent")
        if intent:
            generated[intent] = _int(row.get("ts"))
    for row in sent_rows:
        intent = _token_value(_tokens_of(row), "intent")
        if not intent:
            continue
        start = generated.get(intent)
        if start is None:
            continue
        delta = _int(row.get("ts")) - int(start)
        if delta >= 0:
            samples.append(delta)
    samples.sort()
    if not samples:
        return {"p50": None, "max": None, "samples": 0}
    return {"p50": samples[(len(samples) - 1) // 2], "max": samples[-1],
            "samples": len(samples)}


# ── сборка окна ────────────────────────────────────────────────────────────

async def collect_window(db, *, hours: int = 24, chat_id: int | None = None,
                         now: int | None = None) -> dict:
    """Честная воронка за окно (нули — как нули). Никогда не бросает."""
    now_ts = _now(now)
    hours = 48 if int(hours or 24) >= 48 else 24
    since = now_ts - hours * 3600
    events = await _events_window(db, since, chat_id)
    counters, coverage, _latest = await _counter_deltas(db, since)
    eval_skips, _skip_cov = await _eval_skip_delta(db, since)
    by_kind = await _opportunities_by_kind(db, since, chat_id)
    decisions = await _decision_rows(db, since, chat_id)
    silence = await _silence_reasons(db, since, chat_id)
    delivered_rows = await _delivered_rows(db, since, chat_id)
    manifest_refs = await _manifest_refs(db, since, chat_id)
    sends: list[dict] = []
    for row in delivered_rows[:LIST_LIMIT]:
        ref = _manifest_ref_for_row(row, manifest_refs)
        sends.append({
            "ts": row["ts"],
            "message_id": row["message_id"],
            "correlation_id": row["correlation_id"],
            "chars": _int(row.get("chars")),
            "output_kind": OUTPUT_KIND_INITIATIVE,
            "delivery_status": row["delivery_status"],
            "core_revision": str(ref.get("core_revision") or ""),
            "style_policy_revision": str(ref.get("style_policy_revision") or ""),
            "identity_revision": str(ref.get("identity_revision") or ""),
            "manifest_id": str(ref.get("manifest_id") or ""),
            "composer": str(ref.get("composer") or ""),
            # G1/G7 (аудит 24.10.2026): фактическая форма доставки и цель
            # reply из существующего события манифеста (без сырого текста).
            "delivery": str(ref.get("delivery") or ""),
            "delivery_form": str(ref.get("delivery_form") or ""),
            "reply_to": str(ref.get("reply_to") or ""),
            "delivery_mismatch": str(ref.get("delivery_mismatch") or ""),
            "ledger_output_id": row["output_id"],
        })
    latency = await _latency(db, since, chat_id)
    last = await _last_ts(db, since, chat_id, (
        SCAN_EVENT, OPPORTUNITY_EVENT, DECIDED_EVENT, SENT_EVENT))
    all_actions = await _action_counts(db, since, chat_id)
    refusals = [row for row in decisions
                if str(row.get("outcome") or "") == "cancelled"]
    delivered_events = int(events.get(SENT_EVENT) or 0)
    delivered_ledger = len(delivered_rows)
    delivered_counters = int(counters.get("sent") or 0)
    # Источник истины доставки — ledger; события и durable-счётчики идут
    # рядом и служат honest-фолбэком, когда ledger выключен/пуст.
    delivered = (delivered_ledger or delivered_events
                 or delivered_counters)
    return {
        "hours": hours,
        "coverage": coverage,
        "coverage_note": (
            "история прогонов наблюдателя дотягивается до начала окна"
            if coverage == "full" else
            "история прогонов наблюдателя короче окна — числа покрывают "
            "меньшее время"),
        "scans": int(counters.get("passes") or 0),
        "scan_events": int(events.get(SCAN_EVENT) or 0),
        "observed": int(counters.get("observed") or 0),
        "eligible": int(counters.get("eligible") or 0),
        "evals": int(counters.get("evals") or 0),
        "opportunities": int(counters.get("opportunities") or 0),
        "opportunities_by_kind": by_kind,
        "decisions": all_actions,
        "silence_by_reason": silence,
        "intents_created": int(counters.get("intents_created") or 0),
        "writer_generated": int(events.get(WRITER_GENERATED_EVENT) or 0),
        "writer_unavailable": int(counters.get("writer_unavailable") or 0),
        "send_attempts": int(events.get(RECHECK_PASSED_EVENT) or 0),
        "delivered": delivered,
        "delivered_ledger": delivered_ledger,
        "delivered_events": delivered_events,
        "delivered_counters": delivered_counters,
        "refusals": len(refusals) or int(all_actions.get("cancelled") or 0),
        "duplicates": _duplicates(delivered_rows),
        "eval_skips": eval_skips,
        "errors": int(counters.get("errors") or 0),
        "diagnostics": int(events.get(DIAGNOSTIC_EVENT) or 0),
        "latency_seconds": latency,
        "last": {
            "scan_ts": _int(last.get(SCAN_EVENT), 0),
            "opportunity_ts": _int(last.get(OPPORTUNITY_EVENT), 0),
            "decision_ts": _int(last.get(DECIDED_EVENT), 0),
            "delivered_ts": (sends[0]["ts"] if sends else 0),
            "send_attempt_ts": 0,
        },
        "decisions_recent": decisions,
        "refusals_recent": refusals[:LIST_LIMIT],
        "sends": sends,
        # EVOL-014: отдельный объект. Цифры мемов не входят в delivered/
        # opportunities текстовой инициативы.
        "meme": await _meme_snapshot(db, chat_id),
    }


async def _meme_snapshot(db, chat_id: int | None) -> dict:
    """Снимок мемов. Ошибка чтения не роняет воронку инициативы."""
    try:
        from services import meme_initiative as meme
        ledger = await asyncio.to_thread(meme.open_ledger, db)
        return await asyncio.to_thread(
            meme.analytics_snapshot, ledger, chat_id=chat_id)
    except Exception:
        logger.warning("[w5] meme snapshot failed — empty", exc_info=True)
        return {
            "output_kind": "meme_initiative",
            "separate_from_initiative": True,
            "coverage": "unavailable",
            "counters": {},
            "skip_reasons": {},
            "attempts": [],
            "quota": None,
        }


# ── вердикт: health ≠ outcome ──────────────────────────────────────────────

def activity_verdict(window: dict, *, live_messages: int | None,
                     master_on: bool, chat_on: bool | None,
                     liveness: dict | None = None) -> dict:
    """Отделить «воронка жива» от «инициатива реально доставлена» (SOUL-18.5).

    Возвращает честный вердикт с предупреждением и рекомендацией; нули
    никогда не превращаются в «здорово»."""
    opp = _int(window.get("opportunities"))
    scans = _int(window.get("scans"))
    observed = _int(window.get("observed"))
    delivered = _int(window.get("delivered"))
    silent = _int((window.get("decisions") or {}).get("silent"))
    busy = live_messages is not None and \
        _int(live_messages) >= BUSY_MESSAGES_PER_DAY
    base = {
        "state": "no_data", "level": "info", "title": "", "warning": "",
        "recommendation": "", "reasons": [],
        "live_messages": live_messages,
        "thresholds": {"live_messages_busy": BUSY_MESSAGES_PER_DAY,
                       "silent_streak": SILENT_STREAK_MIN},
        "health": _health(liveness or {}, window),
        "counters": {"scans": scans, "observed": observed,
                     "opportunities": opp, "delivered": delivered,
                     "silent": silent},
        "silent_streak": _silent_streak(window.get("decisions_recent") or []),
    }
    base["reasons"] = _top_reasons(window)
    if not master_on or chat_on is False:
        base.update({
            "state": "disabled", "level": "warn",
            "title": "Наблюдение выключено",
            "warning": ("Инициатива не работает: мастер-гейт или разрешение "
                        "чата выключены — отсутствие сообщений ожидаемо, "
                        "воронка пуста по этой причине."),
            "recommendation": ("Включить наблюдателя инициативы (модуль "
                               "«Инициатива») и разрешение для этого чата."),
        })
        return base
    if not scans and not observed and not live_messages:
        base.update({
            "state": "no_data", "level": "info",
            "title": "Данных наблюдения нет",
            "warning": "",
            "recommendation": ("Проверить, что планировщик обслуживания "
                               "выполняется: тик наблюдателя идёт каждые "
                               "5 минут, но до первого прохода данных нет."),
        })
        return base
    if opp == 0 and busy:
        base.update({
            "state": "observer_silent_live_chat", "level": "warn",
            "title": "Возможности не находятся при живом чате",
            "warning": ("Чат активен (%d сообщений за сутки), но возможности "
                        "не находятся: это признак задушенных ворот "
                        "(scope, порог оценки, пауза), а не «всё хорошо»."
                        % _int(live_messages)),
            "recommendation": ("Сверить распределение пропусков ниже: если "
                               "доминирует «в чате пока мало новых "
                               "сообщений» или «интервал между проверками "
                               "ещё не прошёл» — задать мягкую цель проверки "
                               "или снизить порог; если «в окне было "
                               "обращение к боту» — чат разговаривает с "
                               "ботом напрямую, инициатива там не нужна."),
        })
        return base
    if opp == 0:
        base.update({
            "state": "low_activity", "level": "info",
            "title": "Низкая активность — молчание ожидаемо",
            "warning": "",
            "recommendation": ("Поводов не было, и живого трафика мало: "
                               "наблюдение не обязано писать. Пороги можно "
                               "не менять."),
        })
        return base
    if delivered == 0:
        base.update({
            "state": "opportunities_no_messages", "level": "warn",
            "title": "Возможности есть, сообщений нет",
            "warning": ("За окно найдено возможностей: %d, решений молчанием: "
                        "%d, доставлено: 0. Воронка жива, но инициативных "
                        "сообщений не было." % (opp, silent)),
            "recommendation": _no_message_recommendation(window),
        })
        return base
    base.update({
        "state": "ok", "level": "ok",
        "title": "Инициатива доставляется",
        "warning": "",
        "recommendation": "",
    })
    return base


def health_only(window: dict, liveness: dict | None = None) -> dict:
    """Только техническое здоровье (тик/прогоны) — БЕЗ вывода об отправках."""
    return _health(liveness or {}, window)


def _health(liveness: dict, window: dict) -> dict:
    ts = liveness.get("ts")
    ts_int = _int(ts, 0) if ts is not None else None
    fresh = (ts_int is not None and (_now() - ts_int) < HEARTBEAT_STALE_SECONDS)
    return {
        "heartbeat_ok": bool(fresh),
        "last_tick_ts": ts_int,
        "last_tick_status": str(liveness.get("status") or ""),
        "jobs_processed": _int(window.get("scans")),
        "note": "heartbeat≠outcome: тики и прогоны не являются отправкой",
    }


def _silent_streak(rows: list[dict]) -> int:
    streak = 0
    for row in rows:
        if str(row.get("outcome") or "") == "silent" or \
                str(row.get("action") or "") == "silent":
            streak += 1
        else:
            break
    return streak


def _top_reasons(window: dict, limit: int = LIST_LIMIT) -> list[dict]:
    counts: dict[str, int] = {}
    for item in window.get("silence_by_reason") or []:
        code = str(item.get("reason_code") or "")
        counts[code] = counts.get(code, 0) + _int(item.get("count"))
    for code, value in (window.get("eval_skips") or {}).items():
        counts[str(code)] = counts.get(str(code), 0) + _int(value)
    out = [{"reason_code": code, "label": obs.reason_label(code),
            "count": count}
           for code, count in counts.items() if count > 0]
    out.sort(key=lambda item: -item["count"])
    return out[:max(1, int(limit))]


def _no_message_recommendation(window: dict) -> str:
    reasons = _top_reasons(window, limit=3)
    if not reasons:
        return ("Посмотреть решения по чату: причин не записано — проверить "
                "путь decision → writer → recheck.")
    top = reasons[0]
    return ("Главная причина: %s (%d). Проверить плечи writer/recheck и "
            "причины решений ниже; при недоступном писателе повод "
            "откладывается в намерение, а не теряется." % (
                top["label"], top["count"]))


# ── полный payload для MiniApp ─────────────────────────────────────────────

async def collect_vitality(db, *, chat_id: int | None = None, hours: int = 24,
                           now: int | None = None,
                           liveness: dict | None = None,
                           llm_available: bool | None = None,
                           writer_available: bool | None = None) -> dict:
    """Одно место чтения диагностики инициативы (MiniApp: Статус).

    Возвращает воронку окна, отдельный вердикт ``health≠outcome``, реальное
    состояние ворот чата и компактные списки последних решений/отказов/
    доставок с ревизиями Core/Style. Никогда не бросает."""
    now_ts = _now(now)
    hours = 48 if int(hours or 24) >= 48 else 24
    master_on = bool(obs.observer_enabled())
    chat_on: bool | None = None
    if chat_id is not None:
        try:
            chat_on = bool(await obs.chat_observer_enabled(chat_id))
        except Exception:
            chat_on = None
    live: int | None = None
    if chat_id is not None:
        live = await obs.live_messages(db, chat_id, window_seconds=hours * 3600,
                                       now=now_ts)
    window = await collect_window(db, hours=hours, chat_id=chat_id, now=now_ts)
    verdict = activity_verdict(window, live_messages=live, master_on=master_on,
                               chat_on=chat_on, liveness=liveness or {})
    gates: dict = {}
    if chat_id is not None:
        try:
            gates = await obs.chat_block_state(
                db, chat_id, now=now_ts, llm_available=llm_available,
                writer_available=writer_available)
        except Exception:
            logger.warning("[w5] block state failed", exc_info=True)
            gates = {}
    return {
        "available": True,
        "now_ts": now_ts,
        "hours": hours,
        "chat_id": chat_id,
        "chat_scoped": chat_id is not None,
        "scope": {"master": master_on, "chat_enabled": chat_on},
        "windows": {("%dh" % hours): window},
        "window": window,
        "activity": verdict,
        "gates": gates,
        "decisions": list(window.get("decisions_recent") or []),
        "refusals": list(window.get("refusals_recent") or []),
        "sends": list(window.get("sends") or []),
    }


# ═════════════════════════════════════════════════════════════════════════════
# SOUL-18.4: «Проверить инициативу» — безопасный прогон до mock send
# ═════════════════════════════════════════════════════════════════════════════

#: Текст превью для владельца (не в логи и не в события).
PREVIEW_CHARS = 300
#: Защита от параллельных проверок (одна за раз).
_check_lock = None


class MockSendBot:
    """Бот-двойник: НИ ОДНОГО сетевого вызова.

    Используется безопасной проверкой инициативы: цепочка проходит целиком
    (оценка → решение → Writer → форма → recheck → чанки), а «отправка»
    фиксируется здесь. Ни одного сообщения в рабочую группу."""

    def __init__(self) -> None:
        self.id = None
        self.sent: list[dict] = []
        self.texts: list[str] = []

    async def send_message(self, chat_id, text, **kwargs):
        payload = str(text or "")
        self.texts.append(payload)
        self.sent.append({"chat_id": _int(chat_id), "chars": len(payload)})
        return _MockMessage()


class _MockMessage:
    """Сообщение-двойник: у него нет реального message_id (честно)."""

    message_id = None


def _get_check_lock():
    global _check_lock
    if _check_lock is None:
        import asyncio
        _check_lock = asyncio.Lock()
    return _check_lock


def _suppressed_emitters() -> tuple:
    """Эмиттеры воронки, которые mock-прогон обязан не вызывать.

    Диагностика не имеет права подменять реальные счётчики (SOUL-18.5:
    «инициативная воронка не подменяет отправки»)."""
    return ("note_decision", "note_writer_generated", "note_recheck_passed",
            "note_initiative_sent", "note_delivery_manifest")


def _noop_emitter(*args, **kwargs) -> None:
    """Заглушка эмиттеров на время mock-прогона (вызовы синхронные)."""
    return None


async def run_check(db, *, chat_id: int, hours: int = 24,
                    publish: bool = False, confirm_publish: bool = False,
                    writer_service=None, llm=None, bot=None,
                    now: int | None = None) -> dict:
    """Полный trace проверки инициативы без публикации по умолчанию.

    Один прогон: состояние ворот → окно → семантическая оценка (1 LLM-вызов)
    → решение → Writer (1 LLM-вызов) → проход формы → recheck → mock send.
    Ни одна отправка не выполняется, воронка не пишется. Реальная отправка —
    только при ``publish`` И включённой оси ``initiative_diagnostics_publish_
    enabled`` И ``confirm_publish=True`` (явное разрешение владельца).
    Никогда не бросает."""
    started = _now(now)
    trace: list[dict] = []
    out: dict[str, Any] = {
        "available": True, "chat_id": _int(chat_id), "hours": hours,
        "published": False, "publish_mode": "mock",
        "publish_disabled_reason": "", "trace": trace,
        "verdict": None, "decision": None,
        "writer": {"available": False},
        "mock_send": {"attempted": False, "would_send_chars": 0,
                      "preview": "", "preview_truncated": False, "chunks": 0,
                      "published": False},
        "llm_calls": 0, "duration_ms": 0,
    }
    if chat_id is None or int(chat_id) >= 0:
        trace.append(_step("chat", "blocked", "not_group",
                           "Инициатива работает только в групповых чатах"))
        out["duration_ms"] = max(0, _now() - started) * 1000
        return out
    from services import mca_gates
    from services import mca_intents as mi
    from services import direct_chat_service as dcs

    async with _get_check_lock():
        publish_axis = False
        try:
            publish_axis = bool(
                mca_gates.initiative_diagnostics_publish_enabled())
        except Exception:
            publish_axis = False

        # ── 1) ворота чата (read-only, без LLM) ──────────────────────────
        try:
            gates = await obs.chat_block_state(
                db, int(chat_id), now=started,
                llm_available=llm is not None,
                writer_available=writer_service is not None)
        except Exception:
            gates = {}
        blocked = [i for i in (gates.get("items") or [])
                   if i.get("status") == "block"]
        trace.append(_step(
            "gates", "blocked" if blocked else "ok",
            (blocked[0].get("reason_code") if blocked else ""),
            ("Сейчас мешает: " + str(blocked[0].get("label") or ""))
            if blocked else "Явных блокировок нет",
            value=(gates.get("state") or {}).get("pending")))
        out["gates"] = {"blocked_now": bool(gates.get("blocked_now")),
                        "items": gates.get("items") or [],
                        "effective": gates.get("effective") or {},
                        "soft_targets": gates.get("soft_targets") or {},
                        "state": gates.get("state") or {}}

        # ── 2) окно наблюдения (durable, без LLM) ────────────────────────
        runner = obs.InitiativeObserverRunner(db, bot=bot, llm=llm,
                                             writer_service=writer_service,
                                             alias_resolver=getattr(
                                                 writer_service, "aliases",
                                                 None))
        # INIT-ARCH-FIX (ТЗ §1.3): dry-run показывает окно ТОГО ЖЕ резолвера,
        # что боевой путь (база 10 → рост по накоплению → кап 200).
        try:
            window_limit = await runner._window_messages(  # noqa: SLF001
                int(chat_id), 0)
        except Exception:
            window_limit = obs.EVAL_WINDOW_BASE_MESSAGES
        try:
            rows = await runner._window_rows(int(chat_id), 0)  # noqa: SLF001
        except Exception:
            rows = []
        trace.append(_step(
            "window", "ok" if rows else "skipped",
            "" if rows else "not_enough_messages",
            "Свежих реплик в окне: %d" % len(rows), value=len(rows),
            limit=int(window_limit)))
        if not rows:
            out["duration_ms"] = max(0, _now() - started) * 1000
            return out

        # ── 3) семантическая оценка (ровно 1 LLM-вызов) ──────────────────
        if llm is None:
            trace.append(_step("evaluate", "skipped", "llm_unavailable",
                               "Оценщик недоступен — проверка невозможна"))
            out["duration_ms"] = max(0, _now() - started) * 1000
            return out
        try:
            verdict = await runner._evaluate_window(int(chat_id), rows)
        except Exception:
            verdict = None
        out["llm_calls"] = 1
        if verdict is None:
            trace.append(_step("evaluate", "error",
                               "semantic_eval_unavailable",
                               "Оценка не вернула разборчивый вердикт"))
            out["duration_ms"] = max(0, _now() - started) * 1000
            return out
        out["verdict"] = {
            "opportunity": bool(verdict.get("opportunity")),
            "kind": str(verdict.get("kind") or ""),
            "action": str(verdict.get("action") or ""),
            "horizon": str(verdict.get("horizon") or ""),
            "rationale": str(verdict.get("rationale") or ""),
        }
        trace.append(_step(
            "evaluate", "ok" if verdict.get("opportunity") else "skipped",
            "" if verdict.get("opportunity") else "no_opportunity",
            "Вердикт: %s / %s" % (verdict.get("kind") or "-",
                                  verdict.get("action") or "-")))
        if not verdict.get("opportunity"):
            out["duration_ms"] = max(0, _now() - started) * 1000
            return out

        # ── 4) решение → Writer → форма → recheck → mock send ────────────
        mock_bot = MockSendBot()
        style_seen: dict = {}
        original_style = getattr(dcs, "_style_initiative_text", None)

        async def _style_probe(text, cid, plan=None):
            styled, outcome = await original_style(text, cid, plan)
            style_seen["outcome"] = str(getattr(outcome, "applied", ""))
            style_seen["chars_in"] = len(str(text or ""))
            style_seen["chars_out"] = len(str(styled or ""))
            return styled, outcome

        suppressed: dict = {}
        use_mock = not (publish and publish_axis and confirm_publish)
        if use_mock:
            for name in _suppressed_emitters():
                if hasattr(mi, name):
                    suppressed[name] = getattr(mi, name)
                    setattr(mi, name, _noop_emitter)
            if original_style is not None:
                dcs._style_initiative_text = _style_probe
        from services import publication_coordination as _pubmod
        publication = None
        result: dict = {}
        try:
            intent_kind = ("open_dispute"
                           if str(verdict.get("kind")) == "dispute"
                           else "topic_interest")
            candidate = mi.candidate_from_trigger(
                trigger_kind="new_message", chat_id=int(chat_id),
                kind=intent_kind,
                source="memory", goal=str(verdict.get("goal") or ""),
                priority=1,
                reason_code="observer_%s" % (verdict.get("kind") or "unknown"))
            situation = mi.InitiativeSituation(
                trigger_kind="new_message", chat_id=int(chat_id),
                direct_pending=False, same_event_pending=False,
                sensitive_moment=False, relations_ok=True,
                bot_replied_recently=False, reply_needed=False,
                topic_open=True, open_intent_ids=None,
                requested_source="diagnostics")
            # P0A-INIT (REV-INIT-FIX): dry-run обязан идти ТОЙ ЖЕ цепочкой,
            # что боевой путь наблюдателя, — контекст эфемерного повода
            # собирает тот же производитель. Без него Writer/L1 видели
            # пустую цель («цель не указана») и проверка показывала неправду.
            opportunity_row = obs.build_opportunity_row(
                int(chat_id), kind=intent_kind,
                goal=str(verdict.get("goal") or ""),
                fallback=str(verdict.get("kind") or "development"),
                rows=rows, now=started,
                addressee_user_id=verdict.get("addressee_user_id"),
                rationale=verdict.get("rationale"))
            # ── INIT-COORD (03.11.2026) §3.5: координация публикации ТЕМ ЖЕ
            # швом, что у боевого пути (precheck → бронь → publish_guard →
            # release). Реальный прогон занимает бронь — иначе он невидим для
            # мема; dry-run бронь НЕ занимает (`claim=False`): он ничего не
            # публикует и состояние чата не трогает.
            publication = await _pubmod.open_text_publication(
                db, int(chat_id), holder_ref="diag%s" % _int(started),
                claim=not use_mock)
            out["publication"] = publication.as_dict()
            result = await dcs.handle_initiative(
                bot=(mock_bot if use_mock else bot), chat_id=int(chat_id),
                situation=situation, candidates=[candidate], db=db,
                writer_service=writer_service,
                correlation_id="diag%s" % _int(started),
                opportunity_row=opportunity_row,
                publish_guard=publication.guard) or {}
        except Exception:
            logger.warning("[w5] initiative check failed", exc_info=True)
            result = {"status": "error"}
        finally:
            if publication is not None:
                await publication.close(
                    published=(str((result or {}).get("status") or "") == "sent")
                    and not use_mock)
            for name, func in suppressed.items():
                setattr(mi, name, func)
            if original_style is not None:
                dcs._style_initiative_text = original_style

        status = str(result.get("status") or "error")
        decision = result.get("decision")
        reason_code = str(result.get("reason_code")
                          or getattr(decision, "reason_code", "") or "")
        out["decision"] = {
            "action": str(getattr(decision, "action", "") or ""),
            "reason_code": reason_code,
            "reason_label": obs.reason_label(reason_code),
            "status": status,
            "delivery_kind": str(result.get("delivery_kind") or ""),
        }
        if out["llm_calls"] == 1 and status in ("sent", "silent", "cancelled",
                                                "writer_failed"):
            out["llm_calls"] = 2
        trace.append(_step(
            "decision", "ok" if status == "sent" else "skipped",
            reason_code,
            "Решение: %s (%s)" % (out["decision"]["action"] or "-", status)))
        trace.append(_step(
            "writer", "ok" if result.get("generated") else "skipped",
            "" if result.get("generated") else "writer_failed",
            "Текст сгенерирован" if result.get("generated")
            else "Текст не сгенерирован"))
        if style_seen:
            trace.append(_step(
                "style", "ok", "", "Проход формы выполнен",
                value=style_seen.get("chars_out")))
        chunks = int(result.get("chunks") or len(mock_bot.sent) or 0)
        out["writer"] = {
            "available": bool(writer_service is not None),
            "generated": bool(result.get("generated")),
            "style": dict(style_seen),
        }
        if use_mock:
            text = str(mock_bot.texts[-1]) if mock_bot.texts else ""
            out["mock_send"] = {
                "attempted": bool(mock_bot.sent),
                "would_send_chars": (mock_bot.sent[0]["chars"]
                                     if mock_bot.sent else 0),
                "preview": text[:PREVIEW_CHARS],
                "preview_truncated": len(text) > PREVIEW_CHARS,
                "chunks": chunks,
                "published": False,
            }
            trace.append(_step(
                "mock_send", "ok" if mock_bot.sent else "skipped",
                "" if mock_bot.sent else (reason_code or "no_send"),
                ("Готово к отправке: %d символов в %d чанк(ах), НЕ отправлено"
                 % (out["mock_send"]["would_send_chars"], chunks))
                if mock_bot.sent else "Отправка не состоялась бы"))
        else:
            out["published"] = status == "sent"
            out["publish_mode"] = "real"
            trace.append(_step(
                "real_send", "ok" if status == "sent" else "skipped",
                reason_code,
                "РЕАЛЬНАЯ отправка с разрешения владельца: %s" % status))
        if publish and not (publish_axis and confirm_publish):
            out["publish_disabled_reason"] = (
                "publish_axis_off" if not publish_axis else "confirm_required")
        _emit_check_marker(chat_id=int(chat_id), published=out["published"],
                           decision=out["decision"])
        out["duration_ms"] = max(0, _now() - started) * 1000
        return out


def _emit_check_marker(*, chat_id: int, published: bool,
                       decision: dict) -> None:
    """Единственное событие проверки (явно не подменяет воронку)."""
    try:
        from services import mca_events
        mca_events.emit_mca_event(
            CHECK_EVENT,
            outcome="success" if published else "skipped",
            component="initiative", chat_id=int(chat_id),
            stage="diagnostics:%s" % ("published" if published else "mock"),
            reason_code=("initiative_check_published" if published
                         else "initiative_check_dry_run"),
            status=str(decision.get("action") or "") or None)
    except Exception:
        pass


def _step(stage: str, status: str, reason_code: str, label: str,
          *, value=None, limit=None) -> dict:
    return {"stage": str(stage), "status": str(status),
            "reason_code": str(reason_code or ""),
            "label": str(label or ""), "value": value, "limit": limit}


# ═════════════════════════════════════════════════════════════════════════════
# MEME-INIT-DIAG (P9): диагностика ПО КАЖДОМУ МЕХАНИЗМУ — одна точка для UI
# ═════════════════════════════════════════════════════════════════════════════
#: Версия формы ответа: потребитель (P4) читает её, чтобы не угадывать.
DIAG_SCHEMA_VERSION = 1
MECHANISM_TEXT = "text_initiative"
MECHANISM_MEME = "meme"

DATA_OK = "ok"
DATA_NO_DATA = "no_data"
#: «Данные устарели» — ТРЕТЬЕ состояние, а не синоним «нет данных»:
#: запись есть, но она старше собственного окна механизма (см. `stale_block`).
DATA_STALE = "stale"

#: Почему состояние свежести именно такое. Значения — машинные коды этого же
#: ответа (не `reason_code` пайплайна): они объясняют поле, а не поведение.
STALE_OLDER_THAN_WINDOW = "snapshot_older_than_window"
STALE_WINDOW_NOT_RECORDED = "window_not_recorded"
#: Основание окна свежести: у текста — его интервал оценки, у мема — его
#: собственный кулдаун. Оба значения ЗАПИСАНЫ механизмом, а не выбраны UI.
STALE_BASIS_EVAL_INTERVAL = "eval_interval"
STALE_BASIS_COOLDOWN = "cooldown"

#: Машинные коды «чего не хватает» в ЭТОМ ответе. Это НЕ `reason_code`
#: пайплайна: они не пишутся в события/`mca_events`/payload и не входят в
#: общий словарь `initiative_observer.REASON_LABELS`. Назначение — объяснить
#: пустое поле, а не изобрести новую причину поведения механизма.
NO_DATA_READ_FAILED = "read_failed"
NO_DATA_NO_OBSERVER_PAYLOAD = "no_observer_payload"
NO_DATA_NEVER_CHECKED = "never_checked"
NO_DATA_NO_DECISION = "no_decision_recorded"
NO_DATA_NO_RANDOM = "no_random_trace"
NO_DATA_NO_MEME_STATE = "no_meme_state"
NO_DATA_NO_ATTEMPTS = "no_attempts_journal"
NO_DATA_CHAT_REQUIRED = "chat_not_selected"

#: Остаток кулдауна считается ТОЛЬКО по собственному кулдауну механизма.
#: TTL брони (90/120/600 с) — аренда отправки, а не пауза механизма.
COOLDOWN_SCOPE = "mechanism_own"

#: Рассуждение о конфликте публикаций — единственный источник `publication`.
CONFLICT_CLEAR = "clear"
CONFLICT_ACTIVE = "conflict"
CONFLICT_UNKNOWN = "unknown"
#: Координация не прочитана (исключение). Значение ЗЕРКАЛИТ
#: `publication_coordination.COORDINATION_UNKNOWN`; тест сверяет их, чтобы
#: словарь не разъехался (импорт на уровне модуля дал бы цикл).
COORDINATION_UNKNOWN = "unknown"

#: КОНТРАКТ ДЛЯ P4 (админка): набор ключей блока механизма.
#: Все ключи присутствуют ВСЕГДА; «нет данных» — это ``null``/``None``,
#: ``available=false`` и код в ``no_data_reasons``, а не 0.
MECHANISM_BLOCK_FIELDS = (
    "mechanism", "output_kind", "source", "available", "data_state",
    "no_data_reasons", "ready", "ready_reason", "last_check_ts",
    "next_check_ts", "next_check_basis", "random", "conditions", "stages",
    "skip", "skip_recorded", "cooldown", "quota", "publication", "blocking",
    # P0 corrective §1: пять независимых осей (read-model, не новый контур).
    "configuration", "health", "readiness", "last_attempt", "last_delivery",
    # §P0IM-PB-VOCAB: свежесть записи — отдельные поля, а не ещё один вид
    # «нет данных» (`data_state = "stale"`).
    "stale", "stale_reason", "stale_age_seconds", "stale_window_seconds",
    "stale_window_basis",
    # §P0IM-S6-EFFECTIVE: доступность провайдера картинок — проекция
    # существующей `image_dependency` (не новая проверка/панель).
    "image_provider",
)
#: §P0IM-S6-EFFECTIVE: короткий блок доступности провайдера изображений.
IMAGE_PROVIDER_FIELDS = ("available", "configured", "module_enabled",
                         "reason", "health", "model", "source")
#: §P0IM-S6-EFFECTIVE: уже посчитанный heartbeat в том же overview-payload.
HEARTBEAT_FIELDS = ("ok", "last_tick_ts", "last_tick_status", "note")
#: Поля вложенных объектов (их нет, если объект ``null``).
DRAW_FIELDS = (
    "performed", "outcome", "value", "hit", "probability", "purpose",
    "draw_id", "source", "source_impl", "provider", "selected_source",
    "fallback", "fallback_reason", "policy_version", "attempts", "reason",
    "reason_label", "no_draw_reason", "ts",
)
PUBLICATION_FIELDS = (
    "available", "coordination", "degraded", "degraded_reason", "conflict",
    "conflict_state", "ok", "reason", "reason_label", "detail", "state",
    "holder_kind", "claimed_by", "other_kind", "other_age_seconds",
    "interval_seconds", "manual_priority_until", "manual_priority_active",
    "manual_priority_expired", "claim_expires_at", "checked_at",
)
COOLDOWN_FIELDS = ("scope", "own_seconds", "remaining_seconds", "basis",
                   "basis_ts")
QUOTA_FIELDS = ("scope", "limit", "used", "remaining", "unlimited",
                "limit_reached", "available", "next_reset", "delivered",
                "not_delivered", "not_delivered_reasons")
SKIP_FIELDS = ("code", "label", "origin")


def _int_or_none(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float_or_none(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _stamp_or_none(value) -> int | None:
    """Метка времени: ``0``/пусто → ``None`` («никогда»), а не 1970-01-01."""
    stamp = _int_or_none(value)
    return stamp if stamp is not None and stamp > 0 else None


def _scalar_dict(value) -> dict | None:
    """Только плоские скаляры: тексты/промпты/вложенные блобы не проходят.

    Условия механизма — это флаги/счётчики/коды; всё остальное в диагностику
    не попадает даже если механизм записал это в свой payload.
    """
    if not isinstance(value, dict) or not value:
        return None
    out: dict = {}
    for key, item in value.items():
        if item is None or isinstance(item, (bool, int, float, str)):
            out[str(key)] = item
    return out or None


def _unique(codes: list[str]) -> list[str]:
    seen: list[str] = []
    for code in codes:
        text = str(code or "")
        if text and text not in seen:
            seen.append(text)
    return seen


def draw_block(trace) -> dict | None:
    """Разложить трассировку случайного решения. Пусто → ``None``.

    Честные правила (§8 P8, п.4): `reason="probability_one"` значит, что draw
    НЕ выполнялся — это не «выигранный случай», поэтому `hit` не выдаётся.
    В ответ идут только поля ``DRAW_TRACE_FIELDS`` (R17-safe: коды/числа/ID).
    """
    if not isinstance(trace, dict) or not trace:
        return None
    data = {key: trace.get(key) for key in obs.DRAW_TRACE_FIELDS}
    reason = str(data.get("reason") or "")
    value = _float_or_none(data.get("value"))
    no_draw_reason = ""
    if reason == obs.DRAW_PROBABILITY_ONE:
        no_draw_reason = obs.DRAW_PROBABILITY_ONE
    elif data.get("deferred"):
        no_draw_reason = reason
    elif value is None:
        no_draw_reason = reason
    performed = not no_draw_reason
    return {
        "performed": performed,
        "outcome": "draw" if performed else "no_draw",
        "value": (value if performed else None),
        "hit": (bool(data.get("hit")) if performed else None),
        "probability": _float_or_none(data.get("probability")),
        "purpose": str(data.get("purpose") or ""),
        "draw_id": (str(data.get("draw_id") or "") or None),
        # Фактически использованный источник (выбранный — отдельным полем).
        "source": (str(data.get("source") or "") or None),
        "source_impl": (str(data.get("source_impl") or "") or None),
        "provider": (str(data["provider"]) if data.get("provider") else None),
        "selected_source": (str(data.get("selected_source") or "") or None),
        "fallback": bool(data.get("fallback_reason")),
        "fallback_reason": (str(data["fallback_reason"])
                            if data.get("fallback_reason") else None),
        "policy_version": (str(data.get("policy_version") or "") or None),
        "attempts": _int_or_none(data.get("attempts")) or 0,
        "reason": reason,
        "reason_label": (obs.reason_label(reason) if reason else ""),
        "no_draw_reason": no_draw_reason,
        "ts": _stamp_or_none(data.get("ts")),
    }


def publication_block(view, *, checked_at=None) -> dict | None:
    """Единственная правда о конфликте публикаций.

    Источник — снимок `PublicationCoordinator.precheck` (та же бронь, что у
    боевого пути). ``coordination="degraded"`` — это ДЕГРАДАЦИЯ, а не «всё
    хорошо»: брони нет, конфликт НЕИЗВЕСТЕН (``conflict: null``), а не «нет».
    ``coordination="unknown"`` — бронь НЕ ПРОЧИТАНА (исключение): ни
    доступности, ни причины не выдумываем.
    """
    if not isinstance(view, dict) or not view:
        return None
    coordination = str(view.get("coordination") or "ok")
    degraded = coordination == "degraded"
    unreadable = coordination == COORDINATION_UNKNOWN
    ok = view.get("ok")
    ok_bool = None if ok is None else bool(ok)
    if degraded or unreadable:
        conflict = None
    elif ok_bool is None:
        conflict = None
    else:
        conflict = not ok_bool
    if conflict is None:
        conflict_state = CONFLICT_UNKNOWN
    else:
        conflict_state = CONFLICT_ACTIVE if conflict else CONFLICT_CLEAR
    reason = str(view.get("reason") or "")
    until = _stamp_or_none(view.get("manual_priority_until"))
    checked = _stamp_or_none(view.get("checked_at") or checked_at)
    # §2: просроченный маркер ручного приоритета — НЕ текущий блок. Сырое
    # значение `until` остаётся (UI показывает его с TZ), но состояние
    # «активен/истёк» считается здесь, на сервере, а не клиентом.
    manual_active = bool(until and checked and int(until) > int(checked))
    manual_expired = bool(until and checked and int(until) <= int(checked))
    return {
        "available": not degraded and not unreadable,
        "coordination": coordination,
        "degraded": degraded,
        # precheck помечает degraded ровно одним случаем — отсутствием таблицы.
        "degraded_reason": (str(view.get("degraded_reason") or "")
                            or ("claim_table_absent" if degraded else "")),
        "conflict": conflict,
        "conflict_state": conflict_state,
        "ok": (None if (degraded or unreadable) else ok_bool),
        "reason": reason,
        "reason_label": (obs.reason_label(reason) if reason else ""),
        "detail": str(view.get("detail") or ""),
        "state": str(view.get("state") or ""),
        "holder_kind": str(view.get("holder_kind")
                           or view.get("holder") or ""),
        "claimed_by": str(view.get("holder") or ""),
        "other_kind": str(view.get("other_kind") or ""),
        "other_age_seconds": _int_or_none(view.get("other_age_seconds")),
        "interval_seconds": _int_or_none(view.get("interval_seconds")),
        "manual_priority_until": until,
        "manual_priority_active": manual_active,
        "manual_priority_expired": manual_expired,
        "claim_expires_at": _stamp_or_none(view.get("expires_at")),
        "checked_at": checked,
    }


def cooldown_block(own_seconds, *, now: int, basis_ts=None,
                   basis: str = "") -> dict:
    """Собственный остаток кулдауна механизма (НЕ TTL брони).

    ``remaining_seconds == 0`` — законный ноль (пауза истекла либо публикаций
    ещё не было, см. `basis`), а не «нет данных»: «никогда не проверяли»
    видно по ``last_check_ts is None``, это разные поля.
    """
    own = _int_or_none(own_seconds)
    stamp = _stamp_or_none(basis_ts)
    remaining: int | None = None
    if own is None:
        remaining = None
    elif own <= 0:
        remaining = 0
    elif stamp is None:
        remaining = 0
        basis = basis or "no_prior_publication"
    else:
        remaining = max(0, int(own) - max(0, int(now) - int(stamp)))
    return {
        "scope": COOLDOWN_SCOPE,
        "own_seconds": own,
        "remaining_seconds": remaining,
        "basis": basis,
        "basis_ts": stamp,
    }


def quota_block(*, limit, used, available: bool | None = None,
                next_reset=None, zero_means_unlimited: bool = True,
                delivered=None, not_delivered=None,
                not_delivered_reasons=None) -> dict:
    """Собственная квота механизма (сутки): лимит/использовано/остаток.

    ``zero_means_unlimited=True`` (текстовая инициатива: ``day_cap <= 0`` —
    «без дневного капа»), ``False`` (мемы: ``daily_limit <= 0`` — механизм
    фактически остановлен, боевой гейт отдаёт ``daily_quota_reached``).
    Нет данных → соответствующие поля ``null``, а не нули.

    P0IM-S5B-QUOTA: ``delivered``/``not_delivered``/``not_delivered_reasons``
    разделяют «слот израсходован» и «мем реально отправлен». Списанный слот
    при этом НЕ возвращается: списание означает реально оплаченный вызов
    провайдера, поэтому честный вариант — показать «израсходован без
    отправки» с причиной. Механизм без фактов доставки (текст) получает
    ``None`` — «нет данных», а не «0 неотправленных».
    """
    cap = _int_or_none(limit)
    spent = _int_or_none(used)
    unlimited = bool(cap is not None and cap <= 0 and zero_means_unlimited)
    limit_reached = bool(
        cap is not None and spent is not None and (
            spent >= cap if cap > 0 else not zero_means_unlimited))
    remaining: int | None = None
    if cap is not None and spent is not None:
        remaining = max(0, cap - spent) if cap > 0 else 0
    reasons: dict = {}
    for code, count in (not_delivered_reasons or {}).items():
        key = str(code or "")
        try:
            value = int(count)
        except (TypeError, ValueError):
            continue
        if value > 0:
            reasons[key] = value
    return {
        "scope": COOLDOWN_SCOPE,
        "limit": cap,
        "used": spent,
        "remaining": remaining,
        "unlimited": unlimited,
        "limit_reached": limit_reached,
        "available": available,
        "next_reset": next_reset,
        "delivered": _int_or_none(delivered),
        "not_delivered": _int_or_none(not_delivered),
        "not_delivered_reasons": reasons,
    }


def stale_block(last_check_ts, *, now_ts: int, window_seconds,
                window_basis: str) -> dict:
    """Свежесть записи, на которой построены числа блока (§P0IM-PB-VOCAB).

    «Данные устарели» — ОТДЕЛЬНОЕ состояние: запись есть (значит это НЕ «нет
    данных»), но она старше СОБСТВЕННОГО окна механизма. Окно берётся только
    из записанного значения (``eval_min_interval_seconds`` текста либо
    ``cooldown_seconds`` записи прохода мема); нет окна — честная причина
    ``window_not_recorded``, а не выдуманный порог. Просроченная запись при
    этом не выдаётся ни за «всё хорошо», ни за «сбоя не было».

    ``stale = false`` при ``stale_reason = ""`` означает «в пределах окна».
    Никогда не бросает.
    """
    stamp = _stamp_or_none(last_check_ts)
    window = _int_or_none(window_seconds)
    if window is not None and window <= 0:
        window = None
    age = None if stamp is None else max(0, int(now_ts) - int(stamp))
    out = {
        "stale": False,
        "stale_reason": "",
        "stale_age_seconds": age,
        "stale_window_seconds": window,
        "stale_window_basis": str(window_basis or "") if window else "",
    }
    if stamp is None:
        # Записи нет вовсе: это no_data (и его причины — в no_data_reasons),
        # а НЕ «устарело».
        return out
    if window is None:
        out["stale_reason"] = STALE_WINDOW_NOT_RECORDED
        return out
    if age is not None and age > window:
        out["stale"] = True
        out["stale_reason"] = STALE_OLDER_THAN_WINDOW
    return out


def _data_state(*, available: bool, stale: dict) -> str:
    """Одно слово о том, что видит потребитель: ok | no_data | stale."""
    if not available:
        return DATA_NO_DATA
    if stale.get("stale"):
        return DATA_STALE
    return DATA_OK


def skip_block(code, origin: str, label=None) -> dict | None:
    """Причина пропуска — ТОЛЬКО существующий код механизма (не выдуманный).

    ``origin`` говорит, откуда взята причина: ``gate``/``availability``/
    ``quota``/``cooldown``/``quiet_hours``/``publication`` — «почему не
    сработает сейчас», ``payload_state``/``journal`` — что записал последний
    проход. Пустой код → ``None`` («причины нет», а не «причина неизвестна»).
    """
    text = str(code or "")
    if not text:
        return None
    return {"code": text, "label": str(label or obs.reason_label(text)),
            "origin": str(origin or "")}


def _blocking_block(items) -> dict | None:
    """Что мешает механизму СЕЙЧАС (коды ворот, без смешивания механизмов)."""
    if not isinstance(items, list) or not items:
        return None
    blocked: list[dict] = []
    warned: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or "")
        if status not in ("block", "warn"):
            continue
        row = {"gate": str(item.get("gate") or ""), "status": status,
               "reason_code": str(item.get("reason_code") or ""),
               "label": str(item.get("label") or "")}
        (blocked if status == "block" else warned).append(row)
    return {"blocked": blocked, "warned": warned}


# ═════════════════════════════════════════════════════════════════════════════
# P0-INIT-MEME-UX-DIAG §1 — ПЯТЬ НЕЗАВИСИМЫХ ОСЕЙ механизма
# ═════════════════════════════════════════════════════════════════════════════
#: Пять осей — ЛОГИЧЕСКИЕ поля этого же read-model, а не новая БД, не
#: параллельная state machine и не второй диагностический конвейер. Каждая ось
#: выводится из УЖЕ существующих записей (module_registry/chat_params,
#: `chat_block_state`, журнал попыток мема, `mca_events`, `mca_bot_outputs`,
#: бронь публикации) и никогда не пишет сама.
AXIS_FIELDS = ("configuration", "health", "readiness", "last_attempt",
               "last_delivery")

CONFIGURATION_FIELDS = ("enabled", "source", "scope", "reason", "layers")
#: Один разрешающий/запрещающий гейт оси configuration с ЕГО слоем (P0IM-S6-
#: EFFECTIVE): «что именно решает» + «из какого слоя». Это существующие части
#: `_gate_parts`, отданные наружу без склейки в один `source`.
CONFIGURATION_LAYER_FIELDS = ("gate", "layer", "enabled", "source", "reason")
HEALTH_FIELDS = ("state", "dependencies")
DEPENDENCY_FIELDS = ("name", "state", "source")
READINESS_FIELDS = ("state", "reason", "reason_class", "next_eligible_at",
                    "next_basis")
LAST_ATTEMPT_FIELDS = ("at", "mode", "run_id", "outcome", "stop_stage",
                       "incomplete_historical")
LAST_DELIVERY_FIELDS = ("status", "at", "destination", "message_id", "run_id",
                        "reason_code")

#: Состояния оси readiness (§1). `ready` НЕ обещает публикацию — только
#: «механизм можно рассматривать сейчас».
READINESS_READY = "ready"
READINESS_WAITING = "waiting"
READINESS_BUSY = "busy"
READINESS_BLOCKED = "blocked"
READINESS_UNKNOWN = "unknown"

HEALTH_OK = "ok"
HEALTH_DEGRADED = "degraded"
HEALTH_ERROR = "error"
HEALTH_UNKNOWN = "unknown"

DELIVERY_CONFIRMED = "confirmed"
DELIVERY_UNKNOWN = "unknown"
DELIVERY_NEVER = "never"
#: P0IM-S5B-DELIVERY-FACT: попытка ЗАКРЫТА без отправки и это доказано её же
#: терминальной строкой. Отличается от `never` («журнала выводов пусто»):
#: тут известно и время, и точный код причины (`publisher_not_bound` и др.).
DELIVERY_NOT_DELIVERED = "not_delivered"

MODE_MANUAL = "manual"
MODE_AUTO = "auto"
MODE_UNKNOWN = "unknown"

#: Куда указывает `configuration.source` — эффективный источник решения.
#: `env`/`product` — глобальные оси (kill-switch/тумблер), `chat`/`global` —
#: выбор слоя чата (явный или унаследованный), дальше — настройки механизма.
SOURCE_ENV = "env"
SOURCE_PRODUCT = "product"
SOURCE_CHAT = "chat"
SOURCE_GLOBAL = "global"
SOURCE_MEME_SETTINGS = "meme_settings"
SOURCE_IMAGE = "image_module"
SOURCE_READ_FAILED = "read_failed"

# ═════════════════════════════════════════════════════════════════════════════
# P0IM-S6-EFFECTIVE / P0IM-S6-TZ — слой и пояс чата
# ═════════════════════════════════════════════════════════════════════════════
#: Слой, из которого реально пришло значение (`configuration.layers[].layer`).
#: `factory` — заводское значение (settings/дефолт модуля), а не чей-то выбор;
#: путать его с `global` запрещено: тогда «настройка не задана» читалась бы как
#: «настройка задана глобально» (P0IM-S6-EFFECTIVE).
LAYER_CHAT = "chat"
LAYER_GLOBAL = "global"
LAYER_FACTORY = "factory"
LAYER_ENV = "env"
LAYER_READ_FAILED = SOURCE_READ_FAILED

#: Пояс чата (P0IM-S6-TZ): имя + ИСТОЧНИК имени + смещение на момент снимка.
#: `utc_fallback` — пояс чата не задан ни на одном слое, взят названный
#: заводской пояс по умолчанию (`default_name`), а не часы сервера.
TZ_SOURCE_CHAT = "chat"
TZ_SOURCE_GLOBAL = "global"
TZ_SOURCE_FALLBACK = "utc_fallback"
TZ_DEFAULT_NAME = "UTC"
TIMEZONE_FIELDS = ("name", "source", "offset_seconds", "default_name",
                   "reason")
#: Блок времени ответа: ТОЛЬКО серверный штамп снимка и НАЗВАННЫЙ пояс.
TIME_FIELDS = ("generated_at", "basis", "timezone")

#: Классы причины readiness (закрытый словарь). Один класс — одна бытовая
#: причина в UI; код пайплайна остаётся в `reason`.
CLASS_COOLDOWN = "cooldown"
CLASS_NOT_ENOUGH = "not_enough_messages"
CLASS_QUOTA = "quota"
CLASS_QUIET = "quiet_hours"
CLASS_LOTTERY = "lottery"
CLASS_SCHEDULE = "schedule"
CLASS_COORDINATION = "coordination"
CLASS_DEFERRED = "deferred"
CLASS_MANUAL_PRIORITY = "manual_priority"
CLASS_BUSY = "busy"
CLASS_CONTENT = "content"
CLASS_DISABLED = "disabled"
CLASS_SCHEMA = "schema"
CLASS_PERMISSIONS = "permissions"
CLASS_PROVIDER = "provider"
CLASS_UNKNOWN = "unknown"

#: Код причины → класс. Только СУЩЕСТВУЮЩИЕ коды пайплайна
#: (`initiative_observer.SKIP_*` / `meme_initiative.SKIP_*`); незнакомый код
#: честно получает `unknown`, а не выдуманный класс.
REASON_CLASS_BY_CODE = {
    # текстовые ворота (`chat_block_state` + решения наблюдателя)
    "master_off": CLASS_DISABLED,
    "chat_disabled": CLASS_DISABLED,
    "not_group": CLASS_PERMISSIONS,
    "not_enough_messages": CLASS_NOT_ENOUGH,
    "empty_context": CLASS_CONTENT,
    "eval_not_due": CLASS_SCHEDULE,
    "anti_flood": CLASS_COOLDOWN,
    "min_gap": CLASS_COOLDOWN,
    "day_cap": CLASS_QUOTA,
    "topic_cap": CLASS_QUOTA,
    "eval_budget": CLASS_QUOTA,
    "context_duplicate": CLASS_CONTENT,
    "direct_address_seen": CLASS_CONTENT,
    "no_opportunity": CLASS_CONTENT,
    "semantic_eval_unavailable": CLASS_PROVIDER,
    "semantic_parse_error": CLASS_PROVIDER,
    "random_miss": CLASS_LOTTERY,
    "random_unavailable": CLASS_PROVIDER,
    # мем
    "disabled_by_setting": CLASS_DISABLED,
    "initiative_disabled": CLASS_DISABLED,
    "image_module_off": CLASS_DISABLED,
    "image_provider_not_configured": CLASS_PROVIDER,
    "image_provider_unhealthy": CLASS_PROVIDER,
    "cooldown_active": CLASS_COOLDOWN,
    "daily_quota_reached": CLASS_QUOTA,
    "quiet_hours": CLASS_QUIET,
    "no_random_hit": CLASS_LOTTERY,
    "low_activity": CLASS_NOT_ENOUGH,
    "schema_absent": CLASS_SCHEMA,
    "in_flight": CLASS_BUSY,
    "publish_blocked": CLASS_PERMISSIONS,
    "rights_revoked": CLASS_PERMISSIONS,
    "publication_expired": CLASS_COORDINATION,
    "publication_stale": CLASS_COORDINATION,
    "source_material_gone": CLASS_CONTENT,
    "slot_released": CLASS_SCHEDULE,
    "summary_failed": CLASS_PROVIDER,
    "joke_generation_failed": CLASS_PROVIDER,
    "joke_empty": CLASS_PROVIDER,
    "template_empty": CLASS_CONTENT,
    "no_joke_budget": CLASS_CONTENT,
    "image_generation_failed": CLASS_PROVIDER,
    "length_limit_unknown": CLASS_UNKNOWN,
    "cycle_exception": CLASS_UNKNOWN,
    # общая координация публикаций (коды брони)
    "publication_conflict": CLASS_COORDINATION,
    "publication_in_flight": CLASS_BUSY,
}

#: Классы, которые являются ОЖИДАНИЕМ (не OFF и не ошибка).
WAITING_CLASSES = frozenset({
    CLASS_COOLDOWN, CLASS_NOT_ENOUGH, CLASS_QUOTA, CLASS_QUIET, CLASS_LOTTERY,
    CLASS_SCHEDULE, CLASS_COORDINATION, CLASS_DEFERRED,
    CLASS_MANUAL_PRIORITY, CLASS_CONTENT,
})
#: Классы жёсткого отказа (не ожидание): `blocked`, но только если ось
#: configuration действительно не разрешает механизм.
HARD_CLASSES = frozenset({CLASS_DISABLED, CLASS_SCHEMA, CLASS_PERMISSIONS})

#: Сколько строк журнала попыток мема читаем, чтобы собрать группу попытки
#: (§3: одна попытка = все строки одного `job_id`; прежних 7 строк не хватало
#: и группа обрывалась на середине).
ATTEMPT_SCAN_ROWS = 200
#: Окно чтения `mca_events` для `last_attempt` текста (bounded).
TEXT_ATTEMPT_LOOKBACK_SECONDS = 30 * 86400
TEXT_ATTEMPT_EVENT_LIMIT = 120

#: Имена событий текстовой попытки (терминальные + публикационная семантика).
TEXT_ATTEMPT_EVENTS = (
    DECIDED_EVENT, SENT_EVENT, RECHECK_PASSED_EVENT, WRITER_GENERATED_EVENT,
    WRITER_UNAVAILABLE_EVENT, "initiative_reacted", "delivery_unknown",
)


def reason_class(code, detail: str = "") -> str:
    """Класс причины readiness по УЖЕ существующему коду.

    ``detail`` уточняет только отложенную публикацию и живой приоритет ручного
    `/meme` (эти два случая не имеют отдельного кода) — новых кодов не вводим.
    """
    text = str(code or "")
    if not text:
        return ""
    if text in ("publication_conflict", "in_flight", "publication_in_flight"):
        if str(detail or "") == "manual_priority":
            return CLASS_MANUAL_PRIORITY
        if str(detail or "") in ("deferred_pending", "deferred"):
            return CLASS_DEFERRED
    return REASON_CLASS_BY_CODE.get(text, CLASS_UNKNOWN)


def _iso_unix(value) -> int | None:
    """ISO-метка (`day.next_reset_iso`) → unix. Неразборчиво → ``None``."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return int(datetime.fromisoformat(text).timestamp())
    except (TypeError, ValueError):
        return None


def chat_timezone(chat_id, *, now_ts: int | None = None) -> dict:
    """Пояс ЭТОГО чата с названным источником и смещением (P0IM-S6-TZ).

    Источник ровно один — существующий `meme_initiative.resolve_timezone`
    (тот же, что у боевого `day_window`), поэтому витрина и механизм не могут
    разойтись. Слой чата читается в СТРОГОМ режиме: сбой чтения даёт
    ``name=None``/``source=read_failed`` — «неизвестно», а не подставленный
    UTC. Когда пояс не задан ни на одном слое — это ФАКТ, и он называется:
    ``source=utc_fallback`` + ``default_name`` (часовой пояс сервера не
    подставляется никогда).
    """
    stamp = _int(now_ts if now_ts is not None else _now(), 0)
    try:
        from services import meme_initiative as meme
        name, source = meme.resolve_timezone(int(chat_id) if chat_id is not None
                                             else None, strict=True)
    except Exception:
        logger.warning("[diag] chat timezone read failed | chat=%s",
                       chat_id, exc_info=True)
        return {"name": None, "source": SOURCE_READ_FAILED,
                "offset_seconds": None, "default_name": TZ_DEFAULT_NAME,
                "reason": "timezone_read_failed"}
    name = str(name or "")
    source = str(source or "")
    if not name:
        return {"name": None, "source": SOURCE_READ_FAILED,
                "offset_seconds": None, "default_name": TZ_DEFAULT_NAME,
                "reason": "timezone_empty"}
    offset = None
    try:
        moment = datetime.fromtimestamp(int(stamp), timezone.utc)
        resolved = moment.astimezone(ZoneInfo(name)).utcoffset()
        if resolved is not None:
            offset = int(resolved.total_seconds())
    except Exception:
        # Имя зоны не разрешилось в смещение: пояс назван, смещение — нет.
        offset = None
    return {"name": name, "source": source, "offset_seconds": offset,
            "default_name": TZ_DEFAULT_NAME, "reason": ""}


def time_block(chat_id, *, now_ts: int | None = None) -> dict:
    """`time` ответа: СЕРВЕРНЫЙ штамп снимка + названный пояс чата.

    Клиент не имеет права подписывать снимок часами браузера, поэтому базис
    времени приходит здесь целиком: `generated_at` — момент сборки ответа,
    `timezone` — что именно показывать и из какого слоя это взято.
    """
    stamp = _int(now_ts if now_ts is not None else _now(), 0)
    return {
        "generated_at": stamp,
        "basis": "server_snapshot",
        "timezone": chat_timezone(chat_id, now_ts=stamp),
    }


def _layer_of(part: dict) -> str:
    """Слой гейта: явный `layer` части, иначе — выведенный из `source`.

    Явный `layer` ставится там, где `source` о слое не говорит (настройки
    механизма могут быть как chat, так и global, и заводским значением).
    """
    explicit = str(part.get("layer") or "")
    if explicit:
        return explicit
    source = str(part.get("source") or "")
    if source in (LAYER_CHAT, LAYER_GLOBAL, LAYER_FACTORY, LAYER_ENV,
                  LAYER_READ_FAILED):
        return source
    if source == SOURCE_MEME_SETTINGS or source == SOURCE_IMAGE:
        return LAYER_CHAT
    if source == SOURCE_PRODUCT:
        return LAYER_GLOBAL
    if source == SOURCE_ENV:
        return LAYER_ENV
    if source == SOURCE_READ_FAILED:
        return LAYER_READ_FAILED
    return ""


def layer_block(parts: list[dict] | None) -> list[dict]:
    """`configuration.layers`: каждый гейт со своим слоем, без склейки.

    Порядок и состав совпадают с боевым порядком гейтов (`_gate_parts` →
    `_meme_configuration_parts`). Это НЕ вторая интерпретация status: агрегат
    (`enabled`/`source`) считается ниже, из этих же частей.
    """
    out: list[dict] = []
    for item in (parts or []):
        if not isinstance(item, dict):
            continue
        enabled = item.get("enabled")
        out.append({
            "gate": str(item.get("name") or ""),
            "layer": _layer_of(item),
            "enabled": None if enabled is None else bool(enabled),
            "source": str(item.get("source") or ""),
            "reason": str(item.get("reason") or ""),
        })
    return out


def configuration_block(parts: list[dict] | None) -> dict:
    """Ось configuration: `enabled` только из ЯВНОГО значения настройки.

    * ``false`` — есть явный OFF (env/product/чат/настройка механизма/
      image-модуль); источник и область — того слоя, который выключил;
    * ``null`` — ось не читается (сбой чтения). Это НЕ «выключено»: витрина
      обязана показать «неизвестно», а не OFF;
    * ``true`` — все гейты разрешают. `source` — слой, который разрешил:
      ``chat`` (явный выбор чата) или ``global`` (унаследовано/глобально).

    Кулдаун, квота, тихие часы, нехватка сообщений, жребий, тик и координация
    сюда не попадают ВООБЩЕ: они живут в оси readiness.
    """
    items = [item for item in (parts or []) if isinstance(item, dict)]
    layers = layer_block(items)
    off = [item for item in items if item.get("enabled") is False]
    if off:
        first = off[0]
        return {
            "enabled": False,
            "source": str(first.get("source") or SOURCE_READ_FAILED),
            "scope": str(first.get("scope") or "global"),
            "reason": str(first.get("reason") or ""),
            "layers": layers,
        }
    unknown = [item for item in items if item.get("enabled") is None]
    if unknown or not items:
        first = unknown[0] if unknown else {}
        return {
            "enabled": None,
            "source": SOURCE_READ_FAILED,
            "scope": str(first.get("scope") or "global"),
            "reason": str(first.get("reason") or NO_DATA_READ_FAILED),
            "layers": layers,
        }
    # Разрешающий слой называется честно: чатовые настройки (выбор чата,
    # `MemeSettings`) — это НЕ «global». Две чата с разными настройками обязаны
    # отличаться в витрине, иначе «разница между чатами» не видна (§1).
    chat_parts = [item for item in items if str(item.get("scope")) == "chat"]
    global_parts = [item for item in items if str(item.get("scope")) != "chat"]
    if chat_parts:
        return {
            "enabled": True,
            "source": _chat_permit_source(chat_parts),
            "scope": "mixed" if global_parts else "chat",
            "reason": "",
            "layers": layers,
        }
    return {
        "enabled": True,
        "source": str(global_parts[0].get("source") or SOURCE_PRODUCT),
        "scope": "global",
        "reason": "",
        "layers": layers,
    }


#: Порядок предпочтения при выборе «самого глубокого» разрешающего слоя чата:
#: явный выбор чата → настройки механизма → модуль зависимости.
_CHAT_SOURCE_PRECEDENCE = (SOURCE_CHAT, SOURCE_MEME_SETTINGS, SOURCE_IMAGE,
                           SOURCE_GLOBAL)


def _chat_permit_source(chat_parts: list[dict]) -> str:
    """Источник разрешения на чатовом слое (не «global» и не выдумка)."""
    seen = {str(item.get("source") or "") for item in chat_parts}
    for source in _CHAT_SOURCE_PRECEDENCE:
        if source in seen:
            return source
    return str(chat_parts[0].get("source") or SOURCE_GLOBAL)


def health_block(dependencies: list[dict] | None) -> dict:
    """Ось health: техническая исправность, НЕ разрешение и НЕ исход.

    ``error`` — жёсткая техническая неисправность (журнал/провайдер картинок),
    ``degraded`` — деградация существующего шва (нет таблицы брони),
    ``unknown`` — нет доказательства (в том числе осознанно выключенная
    зависимость). Отсутствие данных никогда не превращается в «всё хорошо».
    """
    items = [{"name": str(item.get("name") or ""),
              "state": str(item.get("state") or HEALTH_UNKNOWN),
              "source": str(item.get("source") or "")}
             for item in (dependencies or []) if isinstance(item, dict)]
    states = [item["state"] for item in items]
    if HEALTH_ERROR in states:
        state = HEALTH_ERROR
    elif HEALTH_DEGRADED in states:
        state = HEALTH_DEGRADED
    elif states and all(item == HEALTH_OK for item in states):
        state = HEALTH_OK
    else:
        state = HEALTH_UNKNOWN
    return {"state": state, "dependencies": items}


def dependency(name: str, state: str, source: str) -> dict:
    """Зависимость оси health: имя + состояние + фактический производитель."""
    return {"name": str(name), "state": str(state), "source": str(source)}


def readiness_block(*, enabled, state: str, reason: str = "",
                    reason_code: str = "", detail: str = "",
                    next_eligible_at=None, next_basis: str = "") -> dict:
    """Ось readiness: «можно ли рассматривать сейчас» и доказанное время.

    ``blocked`` ставится ТОЛЬКО при ``configuration.enabled is False`` или
    жёстком отказе прав/schema. Ожидание (кулдаун, квота, тихие часы, нехватка
    сообщений, жребий, тик, координация, отложенный артефакт, живой ручной
    приоритет) — ``waiting``; свежая отправка/бронь — ``busy``.

    ``next_eligible_at`` приходит ТОЛЬКО из уже посчитанного факта; иначе
    ``null`` и основание ``unknown`` — «следующий тик / время неизвестно».
    """
    stamp = _int_or_none(next_eligible_at)
    return {
        "state": str(state),
        "reason": str(reason_code or ""),
        "reason_class": str(reason or ""),
        "next_eligible_at": (stamp if stamp else None),
        "next_basis": str(next_basis or ("unknown" if not stamp else "")),
    }


def _readiness_state(class_: str, *, enabled) -> str:
    if enabled is False:
        return READINESS_BLOCKED
    if class_ in HARD_CLASSES:
        if class_ == CLASS_DISABLED and enabled is None:
            # Нечитаемая ось configuration: пайплайн fail-closed отказал, но
            # назвать механизм «выключенным» нельзя — это «неизвестно» (§2).
            return READINESS_UNKNOWN
        return READINESS_BLOCKED
    if class_ == CLASS_BUSY:
        return READINESS_BUSY
    if class_ in WAITING_CLASSES:
        return READINESS_WAITING
    return READINESS_UNKNOWN


#: Код ожидания свежей брони — существующий код мема (не новый).
SKIP_IN_FLIGHT_CODE = "in_flight"


def _claim_busy(claim_state: str, claim_expires_at, now_ts: int) -> bool:
    """Живая бронь (`claimed|sending`): просроченная — НЕ ожидание."""
    if str(claim_state or "") not in ("claimed", "sending"):
        return False
    expires = _int_or_none(claim_expires_at)
    return expires is None or int(expires) > int(now_ts)


def _readiness_candidates(*, state: str, cooldown: dict | None,
                          quiet_end, quota: dict | None,
                          pub_block: dict | None, next_check,
                          next_basis: str, now_ts: int) -> list[tuple]:
    """Доказанные моменты «раньше этого механизм не сможет».

    ТОЛЬКО уже посчитанные факты (закрытый список §1): собственный кулдаун от
    `last_provider_ts`, конец разобранных тихих часов, `day.next_reset_iso`
    квоты, конец межтипового интервала публикаций и живой ручной приоритет.
    ETA не выводится из периодичности: `availability().next_check_ts`,
    подставляющий `now` при отсутствии кулдауна, сюда не попадает.
    """
    if state not in (READINESS_WAITING, READINESS_READY, READINESS_BUSY):
        return []
    out: list[tuple] = []
    own = _int_or_none((cooldown or {}).get("own_seconds"))
    basis_ts = _int_or_none((cooldown or {}).get("basis_ts"))
    if own is not None and own > 0 and basis_ts is not None:
        finish = int(basis_ts) + int(own)
        if finish > int(now_ts):
            out.append((finish, "cooldown"))
    quiet = _int_or_none(quiet_end)
    if quiet is not None and int(quiet) > int(now_ts):
        out.append((int(quiet), "quiet_hours"))
    if (quota or {}).get("limit_reached"):
        reset = _iso_unix((quota or {}).get("next_reset"))
        if reset is not None and reset > int(now_ts):
            out.append((reset, "quota_next_reset"))
    if isinstance(pub_block, dict) and pub_block:
        other_age = _int_or_none(pub_block.get("other_age_seconds"))
        interval = _int_or_none(pub_block.get("interval_seconds"))
        other_kind = str(pub_block.get("other_kind") or "")
        holder_kind = str(pub_block.get("holder_kind") or "")
        checked = _int_or_none(pub_block.get("checked_at")) or int(now_ts)
        if (other_age is not None and interval is not None and interval > 0
                and other_kind and other_kind != holder_kind
                and other_age < interval):
            out.append((int(checked) + int(interval) - int(other_age),
                        "cross_type_interval"))
        if pub_block.get("manual_priority_active"):
            until = _int_or_none(pub_block.get("manual_priority_until"))
            if until is not None and until > int(now_ts):
                out.append((int(until), "manual_priority_until"))
    if str(next_basis or "") == "eval_interval":
        stamp = _int_or_none(next_check)
        if stamp is not None and int(stamp) > int(now_ts):
            out.append((int(stamp), "eval_interval"))
    return out


def _readiness_next(*, state: str, klass: str, code: str,
                    candidates: list[tuple]) -> tuple:
    """Максимум по активным ограничениям = «не раньше»; иначе null/unknown."""
    if not candidates:
        return (None, ("none" if state == READINESS_READY else "unknown"),
                klass, code)
    stamp, basis = max(candidates, key=lambda item: item[0])
    return int(stamp), str(basis), klass, code


def text_readiness(*, skip: dict | None, available: bool, enabled,
                   next_check=None, next_basis: str = "",
                   now_ts: int) -> dict:
    """Ось readiness ТЕКСТОВОЙ инициативы (готовые факты, без новых часов)."""
    code = str((skip or {}).get("code") or "")
    klass = reason_class(code) if code else ""
    if enabled is False:
        state = READINESS_BLOCKED
        klass = klass or CLASS_DISABLED
        code = code or "chat_disabled"
    elif code:
        # Текущая причина посчитана по ЖИВЫМ воротам, а не по истории журнала:
        # она информативнее, чем «о механизме нет записей».
        state = _readiness_state(klass, enabled=enabled)
    elif not available:
        state, klass = READINESS_UNKNOWN, CLASS_UNKNOWN
    else:
        state, klass = READINESS_READY, ""
    next_at, basis, klass, code = _readiness_next(
        state=state, klass=klass, code=code,
        candidates=_readiness_candidates(
            state=state, cooldown=None, quiet_end=None, quota=None,
            pub_block=None, next_check=next_check, next_basis=next_basis,
            now_ts=now_ts))
    return {"state": state, "reason": klass, "reason_code": code,
            "next_eligible_at": next_at, "next_basis": basis}


def meme_readiness(*, skip: dict | None, available: bool, enabled,
                   cooldown: dict | None, quiet_end, quota: dict | None,
                   pub_block: dict | None, inflight: bool = False,
                   claim_state: str = "", claim_expires_at=None,
                   publication_unreadable: bool = False,
                   next_check=None, next_basis: str = "", now_ts: int) -> dict:
    """Ось readiness МЕМА.

    ``busy`` — свежий inflight журнала или живая бронь `claimed|sending`
    (`expires_at` в будущем). Просроченная бронь ожиданием НЕ является.
    ``publication_unreadable`` — бронь не прочитана (исключение): состояние
    неизвестно, причина не выдумывается (§2).
    """
    code = str((skip or {}).get("code") or "")
    detail = (str((pub_block or {}).get("detail") or "")
              if code in ("publication_conflict", "publication_in_flight",
                          "in_flight") else "")
    klass = reason_class(code, detail) if code else ""
    if enabled is False:
        state = READINESS_BLOCKED
        klass = klass or CLASS_DISABLED
        code = code or "disabled_by_setting"
    elif publication_unreadable:
        state, klass, code = READINESS_UNKNOWN, CLASS_UNKNOWN, NO_DATA_READ_FAILED
    elif _claim_busy(claim_state, claim_expires_at, now_ts) or inflight:
        # Живая бронь/inflight — факт из журнала и координации, он информативнее
        # отсутствия записей о прошлых попытках.
        state, klass = READINESS_BUSY, CLASS_BUSY
        code = code or SKIP_IN_FLIGHT_CODE
    elif code:
        state = _readiness_state(klass, enabled=enabled)
    elif not available:
        state, klass = READINESS_UNKNOWN, CLASS_UNKNOWN
    else:
        state, klass = READINESS_READY, ""
    next_at, basis, klass, code = _readiness_next(
        state=state, klass=klass, code=code,
        candidates=_readiness_candidates(
            state=state, cooldown=cooldown, quiet_end=quiet_end, quota=quota,
            pub_block=pub_block, next_check=next_check,
            next_basis=next_basis, now_ts=now_ts))
    return {"state": state, "reason": klass, "reason_code": code,
            "next_eligible_at": next_at, "next_basis": basis}


def attempt_block(*, at=None, mode: str = MODE_UNKNOWN, run_id: str = "",
                  outcome: str = "", stop_stage: str = "",
                  incomplete: bool = False) -> dict:
    """Ось last_attempt: одна ПОПЫТКА, а не «проверка» и не «публикация».

    `run_id` — непустой родитель (журнал мема `job_id` / `mca_events.trace_id`).
    Пустой исторический идентификатор НЕ склеивается по времени или тексту: он
    помечается ``incomplete_historical`` и остаётся отдельной строкой.
    """
    return {
        "at": _stamp_or_none(at),
        "mode": str(mode or MODE_UNKNOWN),
        "run_id": str(run_id or ""),
        "outcome": str(outcome or ""),
        "stop_stage": str(stop_stage or ""),
        "incomplete_historical": bool(incomplete or not str(run_id or "")),
    }


def delivery_block(*, status: str = DELIVERY_NEVER, at=None, destination=None,
                   message_id=None, run_id: str = "",
                   reason_code: str = "") -> dict:
    """Ось last_delivery: «сообщение РЕАЛЬНО ушло», а не «сгенерировали».

    ``confirmed`` — только запись `record_delivered_output`/`mca_bot_outputs`
    с `tg_message_id`. `sent` без id — ``unknown``. Пусто — ``never``.
    `considered`/`generated`/`deferred` доставкой не являются никогда.

    ``not_delivered`` — попытка закрыта без отправки, и её терминальная строка
    это доказала; тогда ``reason_code`` несёт ТОЧНУЮ причину
    (`publisher_not_bound`), а не общий код исхода. `run_id` у таких строк —
    родитель попытки, чтобы факт был привязан к своей записи журнала.
    """
    stamp = _stamp_or_none(at)
    return {
        "status": str(status),
        "at": stamp,
        "destination": _int_or_none(destination),
        "message_id": _int_or_none(message_id),
        "run_id": str(run_id or ""),
        "reason_code": str(reason_code or ""),
    }


def _apply_axes(block: dict, axes: dict) -> dict:
    """Аддитивно положить пять осей в существующий блок механизма."""
    for name in AXIS_FIELDS:
        block[name] = axes.get(name) or {}
    return block


async def _gate_parts(chat_id: int) -> list[dict]:
    """Гейты разрешения, которые читает боевой путь (для оси configuration).

    Источники — те же, что у `_initiative_on`/`consider_chat`: эффективный
    гейт модуля (`module_registry`), мастер-флаг наблюдателя и тумблер чата
    через единый резолвер `chat_params`. Ни один сбой чтения не выдаётся за
    OFF: ось получает ``None`` и причина `read_failed`.
    """
    parts: list[dict] = []
    try:
        from services import module_registry as registry
        _requested, effective, source = registry.effective_gate("initiative")
        parts.append({
            "name": "module_gate",
            "enabled": None if effective is None else bool(effective),
            "source": (SOURCE_ENV if source == "emergency_env"
                       else SOURCE_PRODUCT),
            "scope": "global",
            "layer": (LAYER_ENV if source == "emergency_env" else LAYER_GLOBAL),
            "reason": ("" if effective else (
                "master_off" if source == "emergency_env"
                else "chat_disabled")),
        })
    except Exception:
        parts.append({"name": "module_gate", "enabled": None,
                      "source": SOURCE_READ_FAILED, "scope": "global",
                      "layer": LAYER_READ_FAILED,
                      "reason": NO_DATA_READ_FAILED})
    try:
        observer_on = bool(obs.observer_enabled())
        parts.append({
            "name": "observer",
            "enabled": observer_on,
            "source": SOURCE_PRODUCT,
            "scope": "global",
            "layer": LAYER_GLOBAL,
            "reason": "" if observer_on else "master_off",
        })
    except Exception:
        parts.append({"name": "observer", "enabled": None,
                      "source": SOURCE_READ_FAILED, "scope": "global",
                      "layer": LAYER_READ_FAILED,
                      "reason": NO_DATA_READ_FAILED})
    try:
        state = await obs.chat_capability_state(int(chat_id))
    except Exception:
        state = None
    if state is None:
        parts.append({"name": "chat_toggle", "enabled": None,
                      "source": SOURCE_READ_FAILED, "scope": "chat",
                      "layer": LAYER_READ_FAILED,
                      "reason": NO_DATA_READ_FAILED})
    else:
        raw_source = str(getattr(state, "source", "") or "")
        chat_selected = raw_source == "chat"
        runtime = getattr(state, "effective_runtime", None)
        # P0IM-S6-EFFECTIVE: заводское значение (`source=default`) — это НЕ
        # «глобальная настройка». Иначе «настройку никто не задавал» читалось
        # бы как «её задали глобально» — разные слои, разные решения.
        layer = (LAYER_CHAT if chat_selected
                 else (LAYER_FACTORY if raw_source == "default"
                       else LAYER_GLOBAL))
        parts.append({
            "name": "chat_toggle",
            "enabled": None if runtime is None else bool(runtime),
            "source": (SOURCE_CHAT if chat_selected else SOURCE_GLOBAL),
            "scope": "chat" if chat_selected else "global",
            "layer": layer,
            "reason": ("" if runtime else
                       str(getattr(state, "reason_code", "") or
                           "chat_disabled")),
        })
    return parts


async def _meme_settings_layer(chat_id: int, cfg) -> tuple[str, bool]:
    """Слой настройки `meme.enabled`: `chat|global|factory`, и признак «прочитано».

    Читается тем же резолвером, что и боевой `load_settings`
    (`chat_params.get_chat_param_sourced`), поэтому слой — факт, а не догадка:
    `chat` — сохранённый override этого чата, `global` — общая настройка,
    `factory` — заводское значение модуля. Сбой чтения слоя означает, что
    назвать слой нельзя, — витрина обязана сказать «неизвестно»
    (P0IM-S6-EFFECTIVE), а не «настройка не задана».
    """
    from services import meme_initiative as meme
    from services import chat_params as params
    resolver = getattr(params, "get_chat_param_sourced", None)
    if not callable(resolver):
        return LAYER_READ_FAILED, False
    try:
        sourced, layer = await resolver(
            int(chat_id), meme.KEY_ENABLED, meme.DEFAULT_ENABLED)
    except Exception:
        logger.warning("[diag] meme settings layer read failed | chat=%s",
                       chat_id, exc_info=True)
        return LAYER_READ_FAILED, False
    layer = str(layer or "")
    if layer not in (LAYER_CHAT, LAYER_GLOBAL, LAYER_FACTORY):
        return LAYER_READ_FAILED, False
    return layer, True


async def _meme_configuration_parts(chat_id: int, cfg, image_view, *,
                                    own_settings: bool = True) -> list[dict]:
    """Гейты мема: те же, что у текста + `MemeSettings` + image-модуль.

    `image_dependency.module_enabled=false` — это КОНФИГУРАЦИЯ (source
    `image_module`), а не health: провайдер, schema и его исправность живут в
    оси health. Отличить «выключено настройкой» от «сбой чтения» позволяет
    существующий код причины: деградация чтения приходит как
    `image_provider_not_configured`, а не как `image_module_off`.

    ``own_settings=False`` — настройки передал вызывающий: слой настройки
    здесь не читается (иначе резолвер описывал бы не тот объект, который
    реально пришёл), значение остаётся тем, что у пайплайна.
    """
    parts = await _gate_parts(chat_id)
    if cfg is None:
        parts.append({"name": "meme_settings", "enabled": None,
                      "source": SOURCE_READ_FAILED, "scope": "chat",
                      "layer": LAYER_READ_FAILED,
                      "reason": NO_DATA_READ_FAILED})
    elif not own_settings:
        enabled = bool(getattr(cfg, "enabled", False))
        parts.append({
            "name": "meme_settings",
            "enabled": enabled,
            "source": SOURCE_MEME_SETTINGS,
            "scope": "chat",
            "layer": "",
            "reason": "" if enabled else "disabled_by_setting",
        })
    else:
        layer, known = await _meme_settings_layer(chat_id, cfg)
        if not known:
            # Настройку прочитать не удалось (или пайплайн взял fail-open
            # дефолт). «Выключено настройкой» здесь — выдумка: ось получает
            # `null` и причину сбоя чтения, а не `false`.
            parts.append({"name": "meme_settings", "enabled": None,
                          "source": SOURCE_READ_FAILED, "scope": "chat",
                          "layer": LAYER_READ_FAILED,
                          "reason": NO_DATA_READ_FAILED})
        else:
            enabled = bool(getattr(cfg, "enabled", False))
            parts.append({
                "name": "meme_settings",
                "enabled": enabled,
                "source": SOURCE_MEME_SETTINGS,
                "scope": "chat",
                "layer": layer,
                "reason": "" if enabled else "disabled_by_setting",
            })
    view = image_view if isinstance(image_view, dict) else {}
    # §P0IM-S6-EFFECTIVE: гейт image-модуля называется ВСЕГДА, а не только
    # когда он выключен. `enabled` — существующее поле
    # `image_dependency.module_enabled`; провайдер/schema его исправность
    # остаются на оси health, поэтому выключенный модуль и недоступный
    # провайдер не склеиваются в один ответ.
    if view:
        module_enabled = view.get("module_enabled")
        enabled = None if module_enabled is None else bool(module_enabled)
        reason = "" if enabled else str(view.get("reason")
                                       or "image_module_off")
        parts.append({"name": "image_module", "enabled": enabled,
                      "source": SOURCE_IMAGE, "scope": "global",
                      "layer": LAYER_GLOBAL, "reason": reason})
    else:
        # Зависимость не прочитана вовсе: «включено» не выдумывается.
        parts.append({"name": "image_module", "enabled": None,
                      "source": SOURCE_IMAGE, "scope": "global",
                      "layer": LAYER_GLOBAL,
                      "reason": NO_DATA_READ_FAILED})
    return parts


def _image_health_dependency(image_view) -> dict:
    """Состояние image-зависимости для оси health (по существующему снимку)."""
    view = image_view if isinstance(image_view, dict) else {}
    source = "meme_initiative.image_dependency"
    reason = str(view.get("reason") or "")
    if reason == "image_module_off":
        # Модуль выключен НАСТРОЙКОЙ: это configuration, а не неисправность.
        return dependency("image", HEALTH_UNKNOWN, source)
    if reason in ("image_provider_not_configured", "image_provider_unhealthy"):
        return dependency("image", HEALTH_ERROR, source)
    if view.get("available"):
        return dependency("image", HEALTH_OK, source)
    return dependency("image", HEALTH_UNKNOWN, source)


def _publication_dependency(publication: dict | None) -> dict:
    """Состояние координации публикаций для оси health (без новых проверок)."""
    view = publication if isinstance(publication, dict) else {}
    if not view:
        return dependency("publication_precheck", HEALTH_UNKNOWN,
                          "PublicationCoordinator.precheck")
    coordination = str(view.get("coordination") or "ok")
    if coordination == "degraded":
        # Таблицы брони нет: это ДЕГРАДАЦИЯ, а не «конфликта нет».
        return dependency("publication_precheck", HEALTH_DEGRADED,
                          "PublicationCoordinator.precheck")
    if coordination != "ok":
        # Бронь не прочитана (исключение): причина неизвестна.
        return dependency("publication_precheck", HEALTH_UNKNOWN,
                          "PublicationCoordinator.precheck")
    return dependency("publication_precheck", HEALTH_OK,
                      "PublicationCoordinator.precheck")


async def _output_row(db, chat_id, kinds, *, only_with_id: bool) -> dict | None:
    """Одна строка журнала выводов: последняя (по времени) с id или любая.

    ``only_with_id=True`` — фильтр в САМОМ запросе, поэтому подтверждённая
    доставка не зависит от того, сколько более новых строк без id появилось
    после неё. Ошибка чтения → ``None`` (вызывающий различает «пусто» и «сбой»
    по флагу).
    """
    kinds = [str(kind) for kind in (kinds or []) if str(kind)]
    if not kinds:
        return None
    sql = ("SELECT output_id, chat_id, tg_message_id, sent_at, "
           "correlation_id, output_kind FROM mca_bot_outputs "
           "WHERE chat_id = ? AND output_kind IN ("
           + ",".join("?" * len(kinds)) + ")")
    params: list = [_int(chat_id)] + kinds
    if only_with_id:
        # `IS NOT NULL AND <> ''` — целочисленный id ИЛИ текстовая колонка в PG.
        sql += " AND tg_message_id IS NOT NULL AND tg_message_id <> ''"
    sql += " ORDER BY sent_at DESC, output_id DESC LIMIT 1"
    cursor = await db.db.execute(sql, tuple(params))
    found = await cursor.fetchone()
    return dict(found) if found is not None else None


async def _last_delivery(db, chat_id, output_kinds, *,
                         sent_evidence: bool = False,
                         attempt_at=None, run_id: str = "") -> dict:
    """Последняя ПОДТВЕРЖДЁННАЯ доставка механизма в этом чате.

    Читается существующий журнал выводов (`mca_bot_outputs`). «Подтверждено» —
    ТОЛЬКО запись с `tg_message_id`, причём берётся **последняя строка, у
    которой есть id**: фильтр стоит в запросе, поэтому любое число более новых
    записей без id не прячет доказанную доставку (и более поздний id
    побеждает более ранний). Нет ни одной строки с id: строки без id вообще
    есть → ``unknown``; журнал пуст, но есть доказательство отправки →
    ``unknown``; пусто → ``never``.
    """
    confirmed = None
    any_row = None
    failed = False
    try:
        confirmed = await _output_row(db, chat_id, output_kinds,
                                      only_with_id=True)
        if confirmed is None:
            any_row = await _output_row(db, chat_id, output_kinds,
                                        only_with_id=False)
    except Exception:
        failed = True
        logger.warning("[diag] last delivery read failed", exc_info=True)
    if confirmed is not None:
        return delivery_block(
            status=DELIVERY_CONFIRMED, at=confirmed.get("sent_at"),
            destination=confirmed.get("chat_id") or chat_id,
            message_id=_int_or_none(confirmed.get("tg_message_id")),
            run_id=str(confirmed.get("correlation_id") or ""))
    if any_row is not None:
        # Записи есть, id ни у одной: отправка не доказана — не выдаём за
        # доставку, но и «никогда» сказать нельзя.
        return delivery_block(status=DELIVERY_UNKNOWN,
                              at=any_row.get("sent_at"), destination=chat_id,
                              run_id=run_id)
    if sent_evidence:
        return delivery_block(status=DELIVERY_UNKNOWN, at=attempt_at,
                              destination=chat_id, run_id=run_id)
    if failed:
        return delivery_block(status=DELIVERY_UNKNOWN, at=None,
                              destination=chat_id, run_id=run_id)
    return delivery_block(status=DELIVERY_NEVER, at=None,
                          destination=chat_id, run_id=run_id)


def _meme_last_attempt(rows: list[dict]) -> dict:
    """Терминальная строка САМОЙ СВЕЖЕЙ группы `job_id` журнала мема.

    Одна попытка = все строки одного непустого `job_id`. Пустой исторический
    `job_id` НЕ склеивается ни по времени, ни по тексту: такая строка остаётся
    отдельной попыткой с меткой ``incomplete_historical``.
    """
    groups: dict[str, list[dict]] = {}
    order: list[str] = []
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        key = str(row.get("job_id") or "")
        if not key:
            key = "row:" + str(row.get("attempt_id") or "")
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(row)
    if not order:
        return attempt_block()
    key = order[0]
    items = groups[key]
    try:
        from services import meme_initiative as meme
        stage_order = {stage: idx for idx, stage in enumerate(meme.STAGES)}
    except Exception:                       # pragma: no cover - defensive
        stage_order = {}
    terminal = max(
        items,
        key=lambda row: (stage_order.get(str(row.get("stage")), len(stage_order)),
                         _int(row.get("ts"))))
    facts = {}
    try:
        from services import meme_initiative as meme
        facts = meme.parse_attempt_facts(terminal)
    except Exception:
        facts = {}
    mode = MODE_UNKNOWN
    try:
        from services import meme_initiative as meme
        raw_mode = meme.attempt_mode_of(facts)
    except Exception:
        raw_mode = ""
    if raw_mode in (MODE_MANUAL, MODE_AUTO):
        mode = raw_mode
    else:
        for item in facts.get("events") or ():
            if not isinstance(item, dict):
                continue
            raw = str(item.get("mode") or "")
            if raw == "manual":
                mode = MODE_MANUAL
                break
            if raw in ("automatic", "auto"):
                mode = MODE_AUTO
                break
    incomplete = key.startswith("row:")
    return attempt_block(
        at=max((_int(row.get("ts")) for row in items), default=0),
        mode=mode,
        run_id="" if incomplete else key,
        outcome=str(terminal.get("outcome") or ""),
        stop_stage=str(terminal.get("stage") or ""),
        incomplete=incomplete)


def _meme_sent_evidence(rows: list[dict]) -> bool:
    """Есть ли в журнале доказательство ОТПРАВКИ без записи в ledger выводов."""
    try:
        from services import meme_initiative as meme
    except Exception:                        # pragma: no cover - defensive
        return False
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        if str(row.get("outcome") or "") == "published":
            return True
        try:
            facts = meme.parse_attempt_facts(row)
        except Exception:
            continue
        for item in facts.get("events") or ():
            if (isinstance(item, dict)
                    and str(item.get("name") or "") == "publication_sent"
                    and item.get("delivered") is not False):
                return True
    return False


def _meme_last_closure(rows: list[dict]) -> dict:
    """Факт доставки ТЕРМИНАЛЬНОЙ строки самой свежей попытки (или ``{}``).

    Источник — только то, что записал сам пайплайн: `publication.delivery`
    (или одноимённый ключ этапа publish) терминальной строки. Ничего не
    досчитывается: нет ключа — пустой словарь, и ось остаётся как была.
    """
    try:
        from services import meme_initiative as meme
    except Exception:                        # pragma: no cover - defensive
        return {}
    attempt = _meme_last_attempt(rows)
    if not attempt or not attempt.get("at"):
        return {}
    key = str(attempt.get("run_id") or "")
    group = [row for row in rows or () if isinstance(row, dict)
             and (str(row.get("job_id") or "") == key if key
                  else "row:" + str(row.get("attempt_id") or ""))]
    if not group:
        return {}
    # Читается САМАЯ СВЕЖАЯ строка группы, в фактах которой есть записанный
    # факт доставки: он появляется только на публикационном пути, поэтому
    # служебные строки этапов (у них доставки нет вовсе) его не подменяют.
    for row in sorted(group, key=lambda item: _int(item.get("ts")),
                      reverse=True):
        facts = meme.parse_attempt_facts(row)
        publication = facts.get("publication")
        publication = publication if isinstance(publication, dict) else {}
        delivery = str(publication.get("delivery")
                       or facts.get("delivery") or "")
        if delivery in ("not_sent", "unknown"):
            return {
                "at": row.get("ts"),
                "run_id": key,
                "delivery": delivery,
                "reason_code": meme.attempt_cause_code(row),
            }
    return {}


def _apply_attempt_closure(delivery: dict, closure: dict,
                           chat_id: int) -> dict:
    """Ось доставки с учётом закрытия БЕЗ отправки (P0IM-S5B-DELIVERY-FACT).

    Подтверждённая отправка не переписывается: это отдельный факт и он
    остаётся главным (`confirmed`). Если же доставки нет, а попытка закрыта
    без отправки, пустое «ещё не доставлял» заменяется честным
    «не доставлено · <код причины>» — иначе потеря остаётся невидимой.
    """
    if not closure:
        return delivery
    status = str((delivery or {}).get("status") or "")
    if status == DELIVERY_CONFIRMED:
        return delivery
    state = str(closure.get("delivery") or "")
    if state == "not_sent":
        return delivery_block(
            status=DELIVERY_NOT_DELIVERED, at=closure.get("at"),
            destination=chat_id, run_id=str(closure.get("run_id") or ""),
            reason_code=str(closure.get("reason_code") or ""))
    if state == "unknown" and status != DELIVERY_UNKNOWN:
        return delivery_block(
            status=DELIVERY_UNKNOWN, at=closure.get("at"),
            destination=chat_id, run_id=str(closure.get("run_id") or ""))
    return delivery


async def _text_last_attempt(db, chat_id: int, *, now_ts: int,
                             entry: dict | None = None) -> dict:
    """Терминальная строка САМОЙ СВЕЖЕЙ группы `mca_events.trace_id`.

    `trace_id` — существующий родитель попытки текста (§17.1: run/correlation).
    Строки с пустым `trace_id` не склеиваются: они читаются как отдельная
    незавершённая историческая запись.

    ``entry`` — per-chat состояние прохода (`payload.chats[<id>]`): отказ на
    РАННЕМ гейте не пишет событий вовсе, но родитель попытки чата и время
    решения там есть (`last_run_id`/`last_decision`). Без этой ветки самая
    свежая попытка «ранний отказ» была бы невидима.
    """
    decision = {}
    if isinstance(entry, dict) and isinstance(entry.get("last_decision"), dict):
        decision = dict(entry["last_decision"])
    payload_run = ""
    decision_ts = 0
    if isinstance(entry, dict):
        payload_run = str(entry.get("last_run_id") or
                          decision.get("run_id") or "")
        decision_ts = _int(decision.get("ts"))
    refusal = bool(str(decision.get("skip_reason") or ""))
    rows: list[dict] = []
    try:
        names = TEXT_ATTEMPT_EVENTS
        sql = ("SELECT * FROM mca_events WHERE chat_id = ? AND ts >= ? "
               "AND (event_name IN (" + ",".join("?" * len(names)) + ") "
               "OR event_name LIKE 'publication_%' "
               "OR event_name LIKE 'initiative_publication_%') "
               "ORDER BY ts DESC LIMIT ?")
        cursor = await db.db.execute(
            sql, tuple([_int(chat_id),
                        int(now_ts) - TEXT_ATTEMPT_LOOKBACK_SECONDS]
                       + list(names) + [TEXT_ATTEMPT_EVENT_LIMIT]))
        rows = [dict(row) for row in await cursor.fetchall() or ()]
    except Exception:
        logger.warning("[diag] text attempt read failed", exc_info=True)
        rows = []
    groups: dict[str, list[dict]] = {}
    order: list[str] = []
    for row in rows:
        key = str(row.get("trace_id") or "")
        if not key:
            key = "row:" + str(row.get("id") or "")
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(row)
    if not order:
        if payload_run and decision_ts:
            return attempt_block(
                at=decision_ts, mode=MODE_AUTO, run_id=payload_run,
                outcome=("skipped" if refusal else ""),
                stop_stage=str(decision.get("skip_reason") or ""),
                incomplete=False)
        return attempt_block()
    key = order[0]
    items = groups[key]
    terminal = max(items, key=lambda row: _int(row.get("ts")))
    event_ts = _int(terminal.get("ts"))
    if payload_run and refusal and decision_ts >= event_ts:
        # Отказ на гейте ПОСЛЕ последней событийной попытки — она и есть
        # самая свежая; событий у неё нет, но родитель и время записаны.
        return attempt_block(
            at=decision_ts, mode=MODE_AUTO, run_id=payload_run,
            outcome="skipped",
            stop_stage=str(decision.get("skip_reason") or ""),
            incomplete=False)
    incomplete = key.startswith("row:")
    return attempt_block(
        at=event_ts,
        # Ручного пути у текстовой инициативы нет: событие пишет только
        # автоматический проход.
        mode=MODE_UNKNOWN if incomplete else MODE_AUTO,
        run_id="" if incomplete else key,
        outcome=str(terminal.get("outcome") or ""),
        stop_stage=(str(terminal.get("stage") or "")
                    or str(terminal.get("event_name") or "")),
        incomplete=incomplete)


async def text_mechanism_diagnostics(db, chat_id, *,
                                     now: int | None = None) -> dict:
    """Диагностика ТЕКСТОВОЙ инициативы (существующие payload/бронь).

    Числа берутся у того же read-model, что показывает ворота чата
    (`initiative_observer.chat_block_state`), поэтому диагностика не выводит
    своё мнение о состоянии механизма. Порядок причин «сейчас мешает» — тот
    же порядок ворот, что у боевого пути. `last_check_ts`/`next_check_ts`
    считаются на одном базисе (время проверки): дата в прошлом не выдаётся.
    Никогда не бросает.
    """
    now_ts = _now(now)
    cid = _int_or_none(chat_id)
    if cid is None:
        return _no_chat_block(MECHANISM_TEXT, obs.INITIATIVE_OUTPUT_KINDS[0])
    reasons: list[str] = []
    try:
        view = await obs.chat_block_state(db, cid, now=now_ts)
    except Exception:
        logger.warning("[diag] text mechanism state failed", exc_info=True)
        view = {}
    if not isinstance(view, dict):
        view = {}
    state = view.get("state") if isinstance(view.get("state"), dict) else {}
    effective = (view.get("effective")
                 if isinstance(view.get("effective"), dict) else {})
    if not state:
        reasons.append(NO_DATA_READ_FAILED)
    decision = (state.get("last_decision")
                if isinstance(state.get("last_decision"), dict) else {})
    age_eval = _int_or_none(state.get("last_eval_age_seconds"))

    last_check = _stamp_or_none(decision.get("ts"))
    if last_check is None and age_eval is not None:
        last_check = now_ts - max(0, age_eval)
    if last_check is None:
        # «Никогда»: проверок и решений не было — это не 01.01.1970 и не 0.
        reasons.append(NO_DATA_NEVER_CHECKED)
    if not decision:
        reasons.append(NO_DATA_NO_DECISION)
    available = last_check is not None

    interval = _int(effective.get("eval_min_interval_seconds"), 0)
    if last_check is None:
        # Проверки ещё не было → и «следующей» даты нет (None, не now).
        next_check, next_basis = None, NO_DATA_NEVER_CHECKED
    else:
        next_check = _stamp_or_none(state.get("next_eval_ts"))
        next_basis = "eval_interval" if interval > 0 else "every_pass"
        if next_check is None:
            next_basis = "unknown"
        elif next_check <= last_check:
            # F2: `last_check` — время РЕШЕНИЯ (пишется на каждом проходе),
            # `next_eval_ts` — оценка (`last_eval_ts + interval`). Если решение
            # записано позже расчётной даты оценки (проход был, оценки не было:
            # min_gap, антифлуд, конфликт, дневной кап, промах draw), «следующая
            # проверка» оказалась бы в прошлом. Оба поля — на одном базисе:
            # дата в прошлое не выдаётся, вместо неё честное «на ближайшем
            # проходе» (`every_pass`).
            next_check, next_basis = None, "every_pass"

    draw = draw_block(decision.get("random"))
    if draw is None:
        reasons.append(NO_DATA_NO_RANDOM)

    age_out = _int_or_none(state.get("last_initiative_output_age_seconds"))
    cooldown = cooldown_block(
        effective.get("min_gap_seconds"), now=now_ts,
        basis_ts=((now_ts - max(0, age_out)) if age_out is not None else None),
        basis=("last_initiative_publication" if age_out is not None
               else "no_prior_publication"))
    quota = quota_block(limit=effective.get("max_replies_per_day"),
                        used=state.get("sent_in_window"),
                        zero_means_unlimited=True)

    blocking = _blocking_block(view.get("items"))
    skip_recorded = skip_block(decision.get("skip_reason"), "payload_state",
                               label=decision.get("skip_label"))
    # «Сейчас мешает» — первый заблокированный гейт боевого порядка; иначе
    # остаётся записанная причина последнего прохода (она может быть старой и
    # потому лежит отдельным полем `skip_recorded`).
    skip = None
    for item in (blocking or {}).get("blocked") or ():
        if item.get("reason_code"):
            skip = skip_block(item["reason_code"], "gate",
                              label=item.get("label"))
            break
    ready = None if blocking is None else not blocking.get("blocked")

    # ── P0 corrective §1: пять осей (текст) ────────────────────────────────
    configuration = configuration_block(await _gate_parts(cid))
    publication_view = state.get("publication")
    health = health_block([
        dependency("event_log", (HEALTH_ERROR if NO_DATA_READ_FAILED in reasons
                                 else (HEALTH_OK if state else HEALTH_UNKNOWN)),
                   "initiative_observer.chat_block_state"),
        _publication_dependency(
            publication_view if isinstance(publication_view, dict) else None),
    ])
    readiness = readiness_block(
        enabled=configuration.get("enabled"),
        **text_readiness(skip=skip, available=available,
                         enabled=configuration.get("enabled"),
                         next_check=next_check, next_basis=next_basis,
                         now_ts=now_ts))
    last_attempt = await _text_last_attempt(db, cid, now_ts=now_ts,
                                            entry=state)
    sent_evidence = str(last_attempt.get("outcome") or "") in (
        "success", "sent", "published")
    last_delivery = await _last_delivery(
        db, cid, obs.INITIATIVE_OUTPUT_KINDS, sent_evidence=sent_evidence,
        attempt_at=last_attempt.get("at"),
        run_id=str(last_attempt.get("run_id") or ""))
    # §P0IM-PB-VOCAB: окно свежести текста — его СОБСТВЕННЫЙ интервал оценки
    # (записанная настройка `eval_min_interval_seconds`), а не выдуманный порог.
    stale = stale_block(last_check, now_ts=now_ts, window_seconds=interval,
                        window_basis=STALE_BASIS_EVAL_INTERVAL)

    return _apply_axes({
        "mechanism": MECHANISM_TEXT,
        "output_kind": obs.INITIATIVE_OUTPUT_KINDS[0],
        "source": "initiative_observer.chat_block_state",
        "available": available,
        "data_state": _data_state(available=available, stale=stale),
        "no_data_reasons": _unique(reasons),
        **stale,
        "ready": ready,
        "ready_reason": str((skip or {}).get("code") or ""),
        "last_check_ts": last_check,
        "next_check_ts": next_check,
        "next_check_basis": next_basis,
        "random": draw,
        "conditions": _scalar_dict(decision.get("conditions")),
        "stages": None,
        "skip": skip,
        "skip_recorded": skip_recorded,
        "cooldown": cooldown,
        "quota": quota,
        "publication": publication_block(publication_view, checked_at=now_ts),
        # §P0IM-S6-EFFECTIVE: у текста нет image-провайдера, но форма блока
        # одна — ключ есть всегда, значение честное `None`.
        "image_provider": None,
        "blocking": blocking,
    }, {
        "configuration": configuration,
        "health": health,
        "readiness": readiness,
        "last_attempt": last_attempt,
        "last_delivery": last_delivery,
    })


def _no_chat_block(mechanism: str, output_kind: str) -> dict:
    """Блок-заглушка «чат не выбран»: полная форма, ни одного выдуманного 0."""
    return _apply_axes({
        "mechanism": mechanism,
        "output_kind": output_kind,
        "source": "",
        "available": False,
        "data_state": DATA_NO_DATA,
        "no_data_reasons": [NO_DATA_CHAT_REQUIRED],
        # Записи нет — это «нет данных»; «устарело» здесь не выставляется и
        # окно не выдумывается (нет ни чата, ни записи).
        "stale": False,
        "stale_reason": "",
        "stale_age_seconds": None,
        "stale_window_seconds": None,
        "stale_window_basis": "",
        "ready": None,
        "ready_reason": "",
        "last_check_ts": None,
        "next_check_ts": None,
        "next_check_basis": NO_DATA_CHAT_REQUIRED,
        "random": None,
        "conditions": None,
        "stages": None,
        "skip": None,
        "skip_recorded": None,
        "cooldown": cooldown_block(None, now=0),
        "quota": quota_block(limit=None, used=None),
        "publication": None,
        "image_provider": None,
        "blocking": None,
    }, {
        # Чат не выбран — осей нет, но и «выключено» здесь нет: enabled=null.
        "configuration": {"enabled": None, "source": SOURCE_READ_FAILED,
                          "scope": "global", "reason": NO_DATA_CHAT_REQUIRED,
                          "layers": []},
        "health": health_block([
            dependency("chat_scope", HEALTH_UNKNOWN, "chat_id"),
        ]),
        "readiness": readiness_block(
            enabled=None, state=READINESS_UNKNOWN,
            reason=CLASS_UNKNOWN, reason_code=NO_DATA_CHAT_REQUIRED),
        "last_attempt": attempt_block(),
        "last_delivery": delivery_block(status=DELIVERY_NEVER),
    })


async def _initiative_on(chat_id: int) -> bool:
    """Реальный признак «инициатива включена» ДЛЯ ЭТОГО чата.

    Боевой путь мема проверяет ДВА гейта подряд (`consider_chat`
    :1458-1461): мастер-флаг наблюдателя и тумблер чата
    (`observer_enabled() and chat_observer_enabled(chat)`). Диагностика
    обязана спрашивать тот же признак, иначе она покажет «готов» там, где
    живой проход отказывает `initiative_disabled`. Fail-closed: сбой чтения
    = «выключено» (в отличие от «готово») — так честнее.
    """
    try:
        if not obs.observer_enabled():
            return False
    except Exception:
        return False
    try:
        return bool(await obs.chat_observer_enabled(chat_id))
    except Exception:
        return False


async def _meme_precheck(db, chat_id: int, ledger, now_ts: int) -> dict:
    """Снимок брони публикации глазами МЕМ-механизма (та же координация)."""
    from services import publication_coordination as pubmod
    coordinator = pubmod.PublicationCoordinator(
        db, store=pubmod.open_store(db, path=getattr(ledger, "path", None)))
    return await coordinator.precheck(
        int(chat_id), pubmod.KIND_MEME_INITIATIVE, now=now_ts,
        interval_seconds=await pubmod.resolve_cross_type_interval(chat_id))


async def meme_mechanism_diagnostics(db, chat_id, *, now: int | None = None,
                                     settings=None, ledger=None,
                                     image_health=None,
                                     publication=None) -> dict:
    """Диагностика МЕМ-механизма (журнал попыток + payload прохода + бронь).

    Отдельный блок: ничего не берётся из блока текстовой инициативы и ничего
    в него не подмешивается. Порядок причин «сейчас мешает» — тот же порядок
    гейтов, что у боевого `consider_chat` (включая тумблер инициативы чата и
    отсутствие таблицы брони), а `ready` вычисляется после причины пропуска.
    Никогда не бросает.
    """
    from services import meme_initiative as meme
    now_ts = _now(now)
    cid = _int_or_none(chat_id)
    if cid is None:
        return _no_chat_block(MECHANISM_MEME, meme.OUTPUT_KIND)
    reasons: list[str] = []
    ledger = (ledger if ledger is not None
              else await asyncio.to_thread(meme.open_ledger, db))
    if ledger is None:
        reasons.append(NO_DATA_NO_ATTEMPTS)

    payload = await obs.latest_observe_payload(db)
    if not payload:
        reasons.append(NO_DATA_NO_OBSERVER_PAYLOAD)
    meme_state = (payload.get("meme")
                  if isinstance(payload.get("meme"), dict) else {})
    if not meme_state:
        reasons.append(NO_DATA_NO_MEME_STATE)
    chats = (meme_state.get("chats")
             if isinstance(meme_state.get("chats"), dict) else {})
    entry = chats.get(str(cid)) if isinstance(chats, dict) else None
    entry = dict(entry) if isinstance(entry, dict) else {}

    if isinstance(publication, dict) and publication:
        pub_view: dict = dict(publication)
        pub_unreadable = str(pub_view.get("coordination") or "") == \
            COORDINATION_UNKNOWN
    else:
        pub_unreadable = False
        try:
            pub_view = await _meme_precheck(db, cid, ledger, now_ts)
        except Exception:
            # §2 (P0 corrective): исключение чтения брони — это «неизвестно»,
            # а НЕ «таблицы нет». Иначе витрина объявляла `schema_absent` и
            # блокировала механизм при живой таблице.
            logger.warning("[diag] meme publication precheck failed",
                           exc_info=True)
            pub_unreadable = True
            pub_view = {"ok": None, "coordination": COORDINATION_UNKNOWN,
                        "reason": "", "detail": "read_failed",
                        "holder_kind": "meme_initiative"}

    try:
        cfg = (settings if settings is not None
               else await meme.load_settings(chat_id))
    except Exception:
        cfg = None
    # Тот же комбинированный гейт, что у боевого `consider_chat`: мастер-флаг
    # И тумблер чата. Иначе блок показывал `ready=true` в чате, где мемы
    # выключены, а живой проход отказывал `initiative_disabled` (F1).
    initiative_on = await _initiative_on(cid)
    try:
        avail = await meme.availability(
            cid, settings=cfg, ledger=ledger, image_health=image_health,
            publication=pub_view, now=now_ts, initiative_on=initiative_on)
    except Exception:
        logger.warning("[diag] meme availability failed", exc_info=True)
        avail = {}
    diag = (avail.get("diagnostics")
            if isinstance(avail.get("diagnostics"), dict) else {})

    last_attempt: dict = {}
    eligible_facts: dict = {}
    rows: list[dict] = []
    if ledger is not None:
        try:
            # §3: группа попытки = все строки одного `job_id`, поэтому читаем
            # не `len(STAGES)` строк (группа обрывалась на середине), а
            # ограниченное окно журнала.
            rows = await asyncio.to_thread(
                ledger.attempts, cid, limit=ATTEMPT_SCAN_ROWS)
        except Exception:
            rows = []
        rows = [row for row in rows or () if isinstance(row, dict)]
        if rows:
            last_attempt = dict(rows[0])
        else:
            reasons.append(NO_DATA_NO_ATTEMPTS)
        for row in rows:
            if str(row.get("stage") or "") == meme.STAGE_ELIGIBLE:
                eligible_facts = meme.parse_attempt_facts(row)
                break
    last_attempt_ts = _stamp_or_none(last_attempt.get("ts"))
    last_attempt_reason = str(last_attempt.get("reason_code") or "")
    last_facts = meme.parse_attempt_facts(last_attempt) if last_attempt else {}

    last_check = _stamp_or_none(entry.get("last_check_ts")) or last_attempt_ts
    if last_check is None:
        reasons.append(NO_DATA_NEVER_CHECKED)
    available = last_check is not None

    own_cooldown = _int_or_none(getattr(cfg, "cooldown_seconds", None))
    basis_ts = None
    if ledger is not None:
        try:
            basis_ts = _stamp_or_none(await asyncio.to_thread(
                ledger.last_provider_ts, cid))
        except Exception:
            basis_ts = None
    cooldown = cooldown_block(
        own_cooldown, now=now_ts, basis_ts=basis_ts,
        basis=("last_provider_call" if basis_ts
               else "no_prior_provider_call"))
    cooldown_active = bool(
        own_cooldown is not None and own_cooldown > 0 and basis_ts is not None
        and (now_ts - int(basis_ts)) < int(own_cooldown))

    # P0IM-BAN-NOETA: `next_check_ts` — НЕ назначенное время, а доказанная нижняя
    # граница «последний вызов провайдера + кулдаун». Сброс суточной квоты,
    # тихие часы и произвольная запись прошлого прохода сюда НЕ подставляются:
    # иначе чужое время выдавалось бы за кулдаун (дефект ревью: квота →
    # «cooldown»). Запись прохода принимается только когда она САМА доказуема:
    # её `next_check_ts` равен `последний вызов провайдера + cooldown_seconds`
    # из той же записи. Иначе времени нет.
    recorded = _stamp_or_none(entry.get("next_check_ts"))
    if recorded is not None and int(recorded) <= int(now_ts):
        recorded = None
    recorded_cooldown = _int_or_none(entry.get("cooldown_seconds"))
    proven = None
    if basis_ts and recorded_cooldown and int(recorded_cooldown) > 0:
        candidate = int(basis_ts) + int(recorded_cooldown)
        if candidate > int(now_ts):
            proven = candidate
    next_check, next_basis = None, "unknown"
    if recorded is not None and proven is not None \
            and int(recorded) == int(proven):
        next_check, next_basis = int(recorded), "cooldown"
    elif own_cooldown is not None and own_cooldown > 0 and basis_ts:
        candidate = int(basis_ts) + int(own_cooldown)
        if candidate > int(now_ts):
            next_check, next_basis = candidate, "cooldown"

    trace = (entry.get("random") or diag.get("random")
             or eligible_facts.get("random") or last_facts.get("random"))
    draw = draw_block(trace)
    if draw is None:
        reasons.append(NO_DATA_NO_RANDOM)

    # ── собственная квота (сутки чата; тот же расчёт, что у боевого гейта) ──
    quota = quota_block(limit=None, used=None)
    quiet_active = False
    quiet_end: int | None = None
    try:
        stamp = datetime.fromtimestamp(int(now_ts), timezone.utc)
        day = meme.day_window(cid, stamp)
        limit = (_int_or_none(getattr(cfg, "daily_limit", None))
                 if cfg is not None else None)
        if limit is not None:
            view = await asyncio.to_thread(
                meme.quota_view, ledger, chat_id=cid, day=day, limit=limit)
            quota = quota_block(
                limit=view.get("limit"), used=view.get("spent"),
                available=bool(view.get("available")),
                next_reset=view.get("next_reset"), zero_means_unlimited=False,
                # P0IM-S5B-QUOTA: «израсходовано» ≠ «отправлено».
                delivered=view.get("delivered"),
                not_delivered=view.get("not_delivered"),
                not_delivered_reasons=view.get("not_delivered_reasons"))
        quiet_active = bool(cfg is not None and meme.quiet_hours_block(
            getattr(cfg, "quiet_hours", ""), stamp,
            str(getattr(day, "timezone_name", "UTC"))))
        if quiet_active:
            # Конец тихих часов — из УЖЕ разобранного `HH:MM-HH:MM`, не ETA из
            # периодичности: иначе readiness выдавал бы выдуманное время.
            quiet_end = meme.quiet_hours_end(
                getattr(cfg, "quiet_hours", ""), stamp,
                str(getattr(day, "timezone_name", "UTC")))
    except Exception:
        logger.warning("[diag] meme quota/quiet read failed", exc_info=True)

    # ── причина пропуска: ТЕКУЩЕЕ состояние в порядке боевых гейтов ─────────
    # Порядок = `consider_chat`: инициатива/настройки/image/журнал (availability)
    # → квота → свой кулдаун → тихие часы → отсутствие таблицы брони → бронь.
    pub_block = publication_block(pub_view, checked_at=now_ts)
    avail_reason = str(avail.get("reason") or "")
    skip = None
    if avail_reason and avail_reason != "ok":
        skip = skip_block(avail_reason, "availability")
    elif quota.get("limit_reached"):
        skip = skip_block(meme.SKIP_QUOTA, "quota")
    elif cooldown_active:
        skip = skip_block(meme.SKIP_COOLDOWN, "cooldown")
    elif quiet_active:
        skip = skip_block(meme.SKIP_QUIET, "quiet_hours")
    elif pub_block is not None and pub_block.get("degraded"):
        # Таблицы брони нет: боевой гейт отказывает `schema_absent`
        # (`detail="publish_claim_absent"`, `consider_chat` :1506-1507) — мем
        # не публикуется без координации. Деградация не выдаётся за «готов».
        skip = skip_block(meme.SKIP_SCHEMA, "publication")
    elif pub_view.get("ok") is False:
        # Код берётся из причины брони (боевая карта), не из нового словаря.
        pub_reason = str(pub_view.get("reason") or "")
        skip = skip_block(
            meme.SKIP_PUBLICATION_IN_FLIGHT
            if pub_reason == "publication_in_flight"
            else meme.SKIP_PUBLICATION_CONFLICT, "publication")
    skip_recorded = None
    if str(entry.get("reason") or "") in meme.SKIP_REASONS:
        skip_recorded = skip_block(entry.get("reason"), "payload_state")
    elif last_attempt_reason in meme.SKIP_REASONS:
        skip_recorded = skip_block(last_attempt_reason, "journal")

    # `ready` считается ПОСЛЕ `skip`: два поля одного блока не могут
    # противоречить («готов» рядом с собственной причиной пропуска).
    can_start = avail.get("available") if avail else None
    ready = None if can_start is None else (bool(can_start) and skip is None)
    ready_reason = str((skip or {}).get("code")
                       or ("" if ready else avail_reason))

    # ── P0 corrective §1: пять осей (мем) ──────────────────────────────────
    image_view = avail.get("image") if isinstance(avail.get("image"), dict) else {}
    # §P0IM-S6-EFFECTIVE: доступность image-ПРОВАЙДЕРА — проекция уже
    # посчитанной зависимости (`meme_initiative.image_dependency`), без
    # повторной проверки и без нового экрана.
    image_provider = {
        "available": (None if image_view.get("available") is None
                      else bool(image_view.get("available"))),
        "configured": (None if image_view.get("configured") is None
                       else bool(image_view.get("configured"))),
        "module_enabled": (None if image_view.get("module_enabled") is None
                           else bool(image_view.get("module_enabled"))),
        "reason": str(image_view.get("reason") or ""),
        "health": str(image_view.get("health") or ""),
        "model": str(image_view.get("model") or ""),
        "source": "meme_initiative.image_dependency",
    }
    configuration = configuration_block(
        await _meme_configuration_parts(cid, cfg, image_view,
                                        own_settings=settings is None))
    journal_ok = ledger is not None
    if journal_ok:
        try:
            journal_ok = bool(await asyncio.to_thread(ledger.table_present))
        except Exception:
            journal_ok = False
    health = health_block([
        dependency("attempt_journal",
                   HEALTH_OK if journal_ok else HEALTH_ERROR,
                   "meme_initiative.attempt_journal"),
        _publication_dependency(pub_view),
        _image_health_dependency(image_view),
    ])
    inflight = False
    if ledger is not None:
        try:
            inflight = bool(await asyncio.to_thread(
                ledger.fresh_inflight, cid, now_ts))
        except Exception:
            inflight = False
    readiness = readiness_block(
        enabled=configuration.get("enabled"),
        **meme_readiness(
            skip=skip, available=available,
            enabled=configuration.get("enabled"), cooldown=cooldown,
            quiet_end=quiet_end, quota=quota, pub_block=pub_block,
            inflight=inflight, claim_state=str(pub_view.get("state") or ""),
            claim_expires_at=pub_view.get("expires_at"),
            publication_unreadable=pub_unreadable,
            next_check=next_check, next_basis=next_basis, now_ts=now_ts))
    attempt = _meme_last_attempt(rows)
    last_delivery = await _last_delivery(
        db, cid, (meme.OUTPUT_KIND,), sent_evidence=_meme_sent_evidence(rows),
        attempt_at=attempt.get("at"),
        run_id=str(attempt.get("run_id") or ""))
    # P0IM-S5B-DELIVERY-FACT: попытка, закрытая без отправки, обязана читаться
    # как «не доставлено» с точной причиной, а не как «ещё не доставлял».
    last_delivery = _apply_attempt_closure(
        last_delivery, _meme_last_closure(rows), cid)
    # §P0IM-PB-VOCAB: окно свежести мема — его СОБСТВЕННЫЙ кулдаун из записи
    # прохода (`cooldown_seconds`). Запись прохода обновляется каждым
    # рассмотрением чата, поэтому «старше своего окна» = проход не доходил до
    # этого механизма заметно дольше его собственной паузы. Значение не берётся
    # из текущих настроек: читается только запись, на которой построены числа.
    stale = stale_block(
        last_check, now_ts=now_ts,
        window_seconds=entry.get("cooldown_seconds"),
        window_basis=STALE_BASIS_COOLDOWN)

    return _apply_axes({
        "mechanism": MECHANISM_MEME,
        "output_kind": meme.OUTPUT_KIND,
        "source": "meme_initiative attempt journal + meme.chats + claim",
        "available": available,
        "data_state": _data_state(available=available, stale=stale),
        "no_data_reasons": _unique(reasons),
        **stale,
        "ready": ready,
        "ready_reason": ready_reason,
        "last_check_ts": last_check,
        "next_check_ts": next_check,
        "next_check_basis": next_basis,
        "random": draw,
        "conditions": _scalar_dict(diag.get("conditions")),
        "stages": _scalar_dict(entry.get("conditions")),
        "skip": skip,
        "skip_recorded": skip_recorded,
        "cooldown": cooldown,
        "quota": quota,
        "publication": pub_block,
        # §P0IM-S6-EFFECTIVE: доступность провайдера картинок — существующая
        # зависимость, отданная наружу рядом с остальными фактами механизма.
        "image_provider": image_provider,
        "blocking": None,
    }, {
        "configuration": configuration,
        "health": health,
        "readiness": readiness,
        "last_attempt": attempt,
        "last_delivery": last_delivery,
    })


async def collect_mechanism_diagnostics(db, chat_id, *,
                                        now: int | None = None,
                                        meme_settings=None, ledger=None,
                                        image_health=None,
                                        publication=None) -> dict:
    """P9: ДВА отдельных блока диагностики для админки (P4) — одна точка.

    Форма ответа (``schema_version = 1``)::

        {
          "schema_version": 1,
          "generated_at": <int>,
          "chat_id": <int>,
          "text_initiative": {...},   # блок текстовой инициативы
          "meme": {...},              # блок мемов (независимый)
          "degraded": ["meme", ...],  # у кого coordination="degraded"
        }

    Честные правила (их нельзя нарушать потребителю):
    * ``available = false`` / ``data_state = "no_data"`` и ``null`` в полях —
      это «НЕТ ДАННЫХ», а не нули и не «всё хорошо»;
    * ``data_state = "stale"`` — ОТДЕЛЬНОЕ состояние (§P0IM-PB-VOCAB): запись
      есть (``available = true``), но она старше собственного окна механизма
      (``stale_window_basis`` = ``eval_interval`` у текста, ``cooldown`` у
      мема). Это не «нет данных»: числа показаны и помечены как несвежие.
      Нет записанного окна — ``stale_reason = "window_not_recorded"`` и порог
      не выдумывается; порог можно назвать только тогда, когда он записан;
    * ``last_check_ts = null`` значит «проверок не было НИКОГДА»
      (в журнале это ``0``); ``cooldown.remaining_seconds = 0`` — законный
      ноль, см. ``cooldown.basis``;
    * ``publication`` — единственная правда о конфликте публикаций;
      ``conflict = null`` при ``coordination = "degraded"`` = неизвестно;
    * ``random.performed = false`` + ``no_draw_reason = "probability_one"``
      значит, что draw НЕ выполнялся (а не «случай сработал»);
    * ``cooldown`` считается только по собственному кулдауну механизма
      (``scope = "mechanism_own"``), TTL брони 90/120/600 с — не кулдаун;
    * ``ready`` считается ПОСЛЕ ``skip``: ``ready = false``, если есть причина
      пропуска (два поля одного блока не противоречат друг другу). Гейты —
      ровно те, что у боевого пути: для мема это и мастер-флаг с тумблером
      чата (``initiative_disabled``), и отсутствие таблицы брони
      (``schema_absent``, ``origin="publication"``);
    * ``next_check_ts`` никогда не раньше ``last_check_ts``: оба поля — на
      одном базисе (время проверки); если расчётная дата оценки уже прошла к
      моменту последней проверки, дата не выдаётся —
      ``null`` + ``next_check_basis = "every_pass"`` («следующая попытка —
      ближайший проход»).

    Карта полей блока механизма (``MECHANISM_BLOCK_FIELDS``; все ключи есть
    всегда, «нет данных» = ``null``)::

        mechanism            "text_initiative" | "meme" — блоки не смешиваются
        output_kind          "initiative_reply" | "meme_initiative"
        source               откуда прочитано (строка-источник)
        available            есть ли данные о механизме (не «работает ли»)
        data_state           "ok" | "no_data" | "stale"
        no_data_reasons      коды отсутствующих данных (см. NO_DATA_*)
        ready                может ли механизм сработать сейчас; null=N/A
        ready_reason         код причины, почему нет ("" если нечего сказать)
        last_check_ts        int | null  — null = НИКОГДА (не 0 и не 1970)
        next_check_ts        int | null  — null = нет рассчитанной даты
        next_check_basis     "payload_state"|"cooldown"|"eval_interval"|
                             "every_pass"|"unknown"|"never_checked"|
                             "chat_not_selected"
        random               объект DRAW_FIELDS | null (draw не записан)
        conditions           плоские скаляры выполненных условий | null
        stages               счётчики стадий мема | null (у текста стадий нет)
        skip                 причина «сейчас не сработает» (SKIP_FIELDS)|null
        skip_recorded        что записал последний проход | null
        cooldown             COOLDOWN_FIELDS (always) — свой остаток
        quota                QUOTA_FIELDS (always) — своя квота суток
        publication          PUBLICATION_FIELDS | null (не проверялась)
        blocking             {"blocked":[...], "warned":[...]} | null
        configuration        CONFIGURATION_FIELDS  — «разрешено настройками»
        health               HEALTH_FIELDS         — исправность + зависимости
        readiness            READINESS_FIELDS      — «можно рассматривать сейчас»
        last_attempt         LAST_ATTEMPT_FIELDS   — одна ПОПЫТКА
        last_delivery        LAST_DELIVERY_FIELDS  — подтверждённая отправка

    Пять осей (P0-INIT-MEME-UX-DIAG §1) — ЛОГИЧЕСКИЕ поля этого ответа, а не
    новые таблицы/сервисы. Жёсткие правила осей:

    * ``configuration.enabled`` — ТОЛЬКО явное разрешение настройками:
      ``false`` ставит лишь явный OFF (env/продуктовый тумблер/выбор чата/
      настройки мема/image-модуль), ``null`` — нечитаемая ось (это НЕ «выкл»),
      ``true`` — все гейты разрешают. Кулдаун, квота, тихие часы, нехватка
      сообщений, жребий, ожидание тика и координация публикации в эту ось не
      попадают вообще: они живут в ``readiness``;
    * ``readiness.state``: ``blocked`` — только ``enabled=false`` или жёсткий
      отказ прав/schema; ожидания — ``waiting``; живая бронь/inflight — 
      ``busy``; нет данных — ``unknown``. ``next_eligible_at`` берётся ТОЛЬКО
      из уже посчитанного факта (кулдаун от ``last_provider_ts``, конец
      разобранных тихих часов, ``day.next_reset_iso``, конец межтипового
      интервала, живой ``manual_priority_until``, будущий ``next_eval_ts``
      текста) и иначе ``null``: ETA из периодичности не выдумывается, а
      ``availability().next_check_ts`` (подставляет ``now``) не используется;
    * ``ready`` (прежнее поле) и ``readiness`` — разные вещи: ``ready`` не
      перегружается в «разрешено», а ``readiness.state="ready"`` не обещает
      публикацию. Прошлый промах жребия/«L1 не нашёл повода» — исход ПОПЫТКИ
      (``skip_recorded``/``last_attempt``), а не искусственная пауза: в
      ``readiness`` он не превращается в выдуманное ожидание;
    * ``last_attempt`` — ровно одна попытка: терминальная строка группы
      ``job_id`` журнала мема / группы ``mca_events.trace_id`` текста. Пустой
      исторический идентификатор НЕ склеивается по времени или тексту — он
      помечен ``incomplete_historical`` и остаётся отдельной строкой;
    * ``last_delivery`` — только запись ``mca_bot_outputs`` с ``tg_message_id``
      (``confirmed``); «отправлено» без id — ``unknown``; пусто — ``never``;
      попытка мема, закрытая без отправки (терминальная строка записала
      ``delivery=not_sent``), — ``not_delivered`` с точным ``reason_code``
      (``publisher_not_bound`` и др.). ``considered``/``generated``/
      ``deferred`` доставкой не являются.

    ``skip.origin``: ``gate``/``availability``/``quota``/``cooldown``/
    ``quiet_hours``/``publication`` — текущее состояние; ``payload_state``/
    ``journal`` — запись прошлого прохода (может быть устаревшей, поэтому
    текущая причина и запись разведены в разные поля). ``origin=
    "publication"`` с ``code="schema_absent"`` = таблицы брони нет, мем не
    публикуется (деградация координации, а не «конфликта нет»).

    ``publication`` (``PUBLICATION_FIELDS``): ``coordination`` = "ok"|
    "degraded" (деградация ⇒ ``available=false``, ``conflict=null``,
    ``conflict_state="unknown"``) | "unknown" (бронь НЕ ПРОЧИТАНА: исключение
    при чтении ⇒ ``available=false``, ``conflict=null``, причина не
    выдумывается); ``conflict`` — единственный признак
    конфликта; ``holder_kind`` — механизм, ДЛЯ которого спросили бронь,
    ``claimed_by`` — кто реально держит бронь сейчас; ``other_kind``/
    ``other_age_seconds``/``interval_seconds`` — кто публиковал и сколько
    ещё действует межтиповой интервал; ``manual_priority_until`` — до какого
    момента действует приоритет ручного `/meme` (это НЕ кулдаун механизма), а
    ``manual_priority_active``/``manual_priority_expired`` — его ФАКТИЧЕСКОЕ
    состояние на момент ответа (истёкший маркер не является блокировкой).

    ``quota`` (``QUOTA_FIELDS``): ``limit_reached`` — упёрлись в предел
    (у мемов ``limit<=0`` тоже предел: механизм выключен лимитом; у текста
    ``cap<=0`` — «без капа», поэтому ``unlimited=true``). ``delivered``/
    ``not_delivered``/``not_delivered_reasons`` — у мемов факт доставки по
    списанным слотам (``not_delivered`` = «израсходован без отправки» +
    точная причина); у механизма без фактов доставки там ``null``/пусто.

    Никогда не бросает: сбой чтения даёт честный ``no_data``-блок.
    Ничего не пишет, ничего не отправляет, LLM не вызывает.
    """
    now_ts = _now(now)
    text_block = await text_mechanism_diagnostics(db, chat_id, now=now_ts)
    meme_block = await meme_mechanism_diagnostics(
        db, chat_id, now=now_ts, settings=meme_settings, ledger=ledger,
        image_health=image_health, publication=publication)
    # §P0IM-S6-EFFECTIVE: heartbeat уже считается существующим `_health`
    # (тот же источник — штамп тика наблюдателя, что у `initiative-vitality`),
    # поэтому в обзор он проецируется как есть, без второй проверки.
    liveness: dict = {}
    try:
        from services import memory_maintenance as mm
        liveness = dict(getattr(mm, "_initiative_observer_last_tick", {}) or {})
    except Exception:
        liveness = {}
    heartbeat = _health(liveness, {})
    degraded = []
    for block in (text_block, meme_block):
        pub = block.get("publication") or {}
        if pub.get("degraded"):
            degraded.append(str(block.get("mechanism") or ""))
    return {
        "schema_version": DIAG_SCHEMA_VERSION,
        "generated_at": now_ts,
        "chat_id": _int_or_none(chat_id),
        "time": time_block(chat_id, now_ts=now_ts),
        # §P0IM-S6-EFFECTIVE: уже посчитанные heartbeat_ok и провайдер
        # изображений — в том же payload, без нового экрана/панели.
        "heartbeat_ok": heartbeat.get("heartbeat_ok"),
        "heartbeat": {
            "ok": heartbeat.get("heartbeat_ok"),
            "last_tick_ts": heartbeat.get("last_tick_ts"),
            "last_tick_status": heartbeat.get("last_tick_status"),
            "note": heartbeat.get("note"),
        },
        "text_initiative": text_block,
        "meme": meme_block,
        "degraded": _unique(degraded),
    }
