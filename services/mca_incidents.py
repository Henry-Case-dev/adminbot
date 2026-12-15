"""Раунд 10.27 (MCA Wave 0 — остаток, `mca-17a-observability-core`) —
durable инциденты §27.6 (v19 `mca_incidents`).

Семантика:
  * **fingerprint** — устойчивый признак группировки
    `process_id|pipeline_type|stage|reason_code|error_type|dependency|kind|job_id`
    (без свободного текста и без одного слова «timeout»); S5C/W-11: kind и
    job_id входят в fingerprint, исторические строки не переписываются;
  * отдельные trace (`first_trace_id`/`last_trace_id`) и `repeat_count`
    сохраняются; `mca_event_aggregates` — дополнительный агрегат событий;
  * **`acknowledged ≠ resolved`**; `resolved` — только после реальной проверки
    (`resolution_evidence`); история сохраняется (строка не удаляется при
    исчезновении ошибки — выставляется только `resolved_at`);
  * **S5A/W-05 lifecycle:** закрытый инцидент не переоткрывается молча —
    новое наблюдение после resolved создаёт новую строку, старая история и
    evidence сохраняются; активный инцидент авто-закрывается только после
    фактического терминального итога всех связанных job
    (`reconcile_linked_incidents`, `interrupted` итогом не считается);
  * успешный fallback (`fallback_used=1`) понижает `severity`/`impact`, но
    инцидент основного пути остаётся видимым;
  * доставка — incremental polling (SSE/WS нет); cursor — `last_ts`/`incident_id`;
    **только миниапп** (без чата/DM/email/сторонних); stack traces не публикуются.

Kill-switch: `MCA_INCIDENTS_ENABLED`/`MCA_INCIDENT_PUSH_ENABLED` (env-only,
default ON, master-aware). REUSE `mca_events` (второй store запрещён).
"""
from __future__ import annotations

import json
import logging
import time
import uuid

from services import mca_gates
from services.log_ring import sanitize

logger = logging.getLogger(__name__)

SEVERITY_INFO = "INFO"
SEVERITY_WARN = "WARN"
SEVERITY_ERROR = "ERROR"
SEVERITIES = (SEVERITY_INFO, SEVERITY_WARN, SEVERITY_ERROR)
_SEVERITY_ORDER = {SEVERITY_INFO: 0, SEVERITY_WARN: 1, SEVERITY_ERROR: 2}

# Bounded-контейнеры (кардинальность не растёт бесконечно).
_MAX_JOBS = 20
_MAX_CHATS = 20


def compute_fingerprint(*, process_id=None, pipeline_type=None, stage=None,
                        reason_code=None, error_type=None,
                        dependency=None, kind=None, job_id=None) -> str:
    """Устойчивый fingerprint (§27.6): без свободного текста/слова «timeout».

    Разные симптомы (разный stage/reason/error_type/dependency) получают
    разные инциденты — новые симптомы НЕ сливаются по слову «timeout».

    S5C/W-11: `kind` и `job_id` входят в fingerprint — инцидент относится к
    конкретной задаче и её типу, а не к «первому job owner'а». Исторические
    строки со старым fingerprint остаются читаемыми: данные не backfill-ятся,
    новые наблюдения создают новые строки, а прежние закрываются штатным
    reconcile после терминального итога связанных job."""
    parts = [str(process_id or ""), str(pipeline_type or ""),
             str(stage or ""), str(reason_code or ""),
             str(error_type or ""), str(dependency or ""),
             str(kind or ""), str(job_id or "")]
    return "|".join(parts)[:400]


def _bounded_append(existing_json, value, limit: int) -> str:
    try:
        data = json.loads(existing_json) if existing_json else []
        if not isinstance(data, list):
            data = []
    except Exception:
        data = []
    if value is not None and value not in data:
        data.append(value)
    return json.dumps(data[-limit:], ensure_ascii=False)


async def _emit(event_name: str, reason_code: str | None, *,
                incident_id: str, severity: str, stage=None,
                process_id=None, pipeline_type=None, trace_id=None) -> None:
    try:
        from services import mca_trace as mt
        from services import mca_events as me
        mt.emit_stage(event_name, outcome="success", level=(
            me.LEVEL_ERROR if severity == SEVERITY_ERROR
            else me.LEVEL_WARN if severity == SEVERITY_WARN else me.LEVEL_INFO),
            component="incidents", stage=stage, reason_code=reason_code,
            entity_ids=[str(incident_id)],
            **mt.span_fields(pipeline_type=pipeline_type))
    except Exception:
        return


async def open_or_update(db, *, process_id=None, pipeline_type=None,
                         stage=None, reason_code=None, error_type=None,
                         dependency=None, severity: str = SEVERITY_ERROR,
                         title: str | None = None, job_id=None, kind=None,
                         chat_id=None, trace_id=None, impact: str | None = None,
                         fallback_used: bool = False) -> dict | None:
    """Создать/обновить инцидент по fingerprint (§27.6).

    S5A/W-05: resolved-строка НЕ переоткрывается тем же evidence —
    новое наблюдение после реального закрытия создаёт НОВУЮ строку
    (история и `resolution_evidence` старой сохраняются).

    Возвращает `{status: created|updated|reopened|failed|disabled, ...}`:
    `created` — первый инцидент fingerprint'а; `updated` — продолжение
    активного; `reopened` — новая строка после resolved; `failed` —
    запись не удалась (вызывающий логирует/считает, рекурсии нет);
    `disabled` — kill-switch. `None` — БД отсутствует (сервиса нет).
    """
    if db is None:
        return None
    if not mca_gates.incidents_enabled():
        return {"status": "disabled", "incident_id": None,
                "fingerprint": None, "severity": None}
    if severity not in SEVERITIES:
        severity = SEVERITY_ERROR
    fingerprint = compute_fingerprint(
        process_id=process_id, pipeline_type=pipeline_type, stage=stage,
        reason_code=reason_code, error_type=error_type, dependency=dependency,
        kind=kind, job_id=job_id)
    now = int(time.time())
    incident_id = "inc_" + uuid.uuid4().hex
    safe_title = sanitize(str(title or fingerprint))[:200]
    safe_impact = sanitize(str(impact))[:300] if impact else None
    # Успешный fallback снижает severity, но инцидент основного пути остаётся.
    initial_severity = severity
    if fallback_used and severity == SEVERITY_ERROR:
        initial_severity = SEVERITY_WARN

    async def _insert_new(conn) -> None:
        await conn.execute(
            "INSERT INTO mca_incidents (incident_id, fingerprint, "
            "process_id, pipeline_type, stage, severity, title, first_ts, "
            "last_ts, repeat_count, jobs_json, chats_json, impact, "
            "fallback_used, first_trace_id, last_trace_id, "
            "acknowledged_at, acknowledged_by, resolved_at, "
            "resolution_evidence, created_at, updated_at) VALUES "
            "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (incident_id, fingerprint, process_id, pipeline_type, stage,
             initial_severity, safe_title, now, now, 1,
             json.dumps([job_id] if job_id else []),
             json.dumps([chat_id] if chat_id is not None else []),
             safe_impact, 1 if fallback_used else 0, trace_id, trace_id,
             None, None, None, None, now, now))

    async def _body(conn):
        cursor = await conn.execute(
            "SELECT incident_id, resolved_at, repeat_count, severity, "
            "jobs_json, chats_json, fallback_used FROM mca_incidents "
            "WHERE fingerprint = ? "
            "ORDER BY (resolved_at IS NULL) DESC, last_ts DESC LIMIT 1",
            (fingerprint,))
        row = await cursor.fetchone()
        if row is None or row["resolved_at"] is not None:
            # W-05: закрытый инцидент не переоткрывается молча — новое
            # наблюдение после реального закрытия = новая строка.
            await _insert_new(conn)
            return {"incident_id": incident_id,
                    "reopened": row is not None, "created": True,
                    "status": ("reopened" if row is not None else "created"),
                    "fingerprint": fingerprint,
                    "severity": initial_severity}
        iid = row["incident_id"]
        # Успешный fallback понижает severity, но не скрывает инцидент.
        new_severity = severity
        if fallback_used and _SEVERITY_ORDER[severity] > _SEVERITY_ORDER[
                SEVERITY_INFO]:
            new_severity = SEVERITY_WARN
        # `resolved_at` активной строки не трогаем; первая_ts/title/история
        # сохраняются (bounded jobs/chats продолжают пополняться).
        await conn.execute(
            "UPDATE mca_incidents SET last_ts = ?, repeat_count = "
            "repeat_count + 1, severity = ?, jobs_json = ?, chats_json = ?, "
            "last_trace_id = COALESCE(?, last_trace_id), "
            "impact = COALESCE(?, impact), fallback_used = ?, updated_at = ? "
            "WHERE incident_id = ?",
            (now, new_severity,
             _job_append(row["jobs_json"], job_id),
             _chat_append(row["chats_json"], chat_id),
             trace_id, safe_impact,
             1 if fallback_used else int(row["fallback_used"] or 0),
             now, iid))
        return {"incident_id": iid, "reopened": False, "created": False,
                "status": "updated", "fingerprint": fingerprint,
                "severity": new_severity}

    try:
        result = await db.write_transaction(_body, op_name="mca_incidents_open")
    except Exception as exc:
        logger.warning("[mca_incidents] open/update failed", exc_info=True)
        return {"status": "failed", "incident_id": None,
                "fingerprint": fingerprint, "severity": None,
                "error": type(exc).__name__}
    if result is None:
        return {"status": "failed", "incident_id": None,
                "fingerprint": fingerprint, "severity": None}
    reason = ("incident_reopened" if result["reopened"]
              else "incident_opened")
    await _emit("INCIDENT", reason, incident_id=result["incident_id"],
                severity=result["severity"], stage=stage,
                process_id=process_id, pipeline_type=pipeline_type,
                trace_id=trace_id)
    return result


def _job_append(existing, job_id) -> str:
    try:
        data = json.loads(existing) if existing else []
        if not isinstance(data, list):
            data = []
    except Exception:
        data = []
    if job_id and job_id not in data:
        data.append(job_id)
    return json.dumps(data[-_MAX_JOBS:], ensure_ascii=False)


def _chat_append(existing, chat_id) -> str:
    try:
        data = json.loads(existing) if existing else []
        if not isinstance(data, list):
            data = []
    except Exception:
        data = []
    if chat_id is not None and chat_id not in data:
        data.append(chat_id)
    return json.dumps(data[-_MAX_CHATS:], ensure_ascii=False)


async def acknowledge(db, incident_id: str, *, actor: int) -> bool:
    """`acknowledged ≠ resolved`: фиксирует просмотр владельцем, не закрывает."""
    if db is None or not mca_gates.incidents_enabled():
        return False
    now = int(time.time())

    async def _body(conn):
        cursor = await conn.execute(
            "UPDATE mca_incidents SET acknowledged_at = ?, "
            "acknowledged_by = ?, updated_at = ? WHERE incident_id = ? "
            "AND acknowledged_at IS NULL", (now, int(actor), now, incident_id))
        return cursor.rowcount

    try:
        ok = bool(await db.write_transaction(
            _body, op_name="mca_incidents_ack"))
    except Exception:
        return False
    if ok:
        await _emit("INCIDENT", "incident_acknowledged",
                    incident_id=incident_id, severity=SEVERITY_INFO)
    return ok


async def resolve(db, incident_id: str, *, evidence: str,
                  actor: int | None = None) -> bool:
    """`resolved` — только после реальной проверки (`resolution_evidence`).

    История сохраняется: строка не удаляется при исчезновении ошибки."""
    if db is None or not mca_gates.incidents_enabled():
        return False
    if not evidence or not str(evidence).strip():
        return False      # без подтверждения проверки resolve запрещён
    now = int(time.time())
    safe_evidence = sanitize(str(evidence))[:300]

    async def _body(conn):
        cursor = await conn.execute(
            "UPDATE mca_incidents SET resolved_at = ?, resolution_evidence = ?, "
            "updated_at = ? WHERE incident_id = ? AND resolved_at IS NULL",
            (now, safe_evidence, now, incident_id))
        return cursor.rowcount

    try:
        ok = bool(await db.write_transaction(
            _body, op_name="mca_incidents_resolve"))
    except Exception:
        return False
    if ok:
        await _emit("INCIDENT", "incident_resolved", incident_id=incident_id,
                    severity=SEVERITY_INFO)
    return ok


_ACTIVE_JOB_STATUSES = frozenset({"queued", "running"})
_JOB_CODE_MAX = 120


def _code_text(value) -> str | None:
    """Bounded R17-safe code/identifier text for durable job evidence."""
    if value is None:
        return None
    text = sanitize(str(value))[:_JOB_CODE_MAX].strip()
    return text or None


def _job_outcome_record(job: dict, *, archived_at: int | None = None) -> dict:
    """Minimal final-outcome record (status/reason/finished_at, no payload)."""
    finished = job.get("finished_at")
    try:
        finished = int(finished) if finished is not None else None
    except (TypeError, ValueError):
        finished = None
    rec = {
        "status": str(job.get("status") or "")[:60],
        "reason_code": _code_text(job.get("reason_code")),
        "error_code": _code_text(job.get("error_code")),
        "finished_at": finished,
    }
    if archived_at is not None:
        rec["archived_at"] = int(archived_at)
    return rec


def _job_is_terminal_outcome(status, finished_at, settled) -> bool:
    """A durable job outcome is terminal if settled OR finished_at is set
    on a non-active row (covers paused/finished/validation_failed and
    interrupted rows explicitly finished by their owner)."""
    st = str(status or "")
    if not st:
        return False
    if st in settled:
        return True
    if st in _ACTIVE_JOB_STATUSES:
        return False
    return finished_at is not None


def _load_job_evidence(raw) -> dict:
    """Parse `mca_incidents.job_evidence_json` into a safe dict shape."""
    try:
        data = json.loads(raw) if raw else {}
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    jobs = data.get("jobs")
    if not isinstance(jobs, dict):
        jobs = {}
    out = dict(data)
    out["jobs"] = jobs
    reason = out.get("reason")
    out["reason"] = reason if isinstance(reason, str) and reason else None
    return out


def _bounded_reason(parts: list[str], limit: int = 300) -> str:
    """Join reason tokens without cutting a token in half; count the rest."""
    kept: list[str] = []
    used = 0
    for idx, part in enumerate(parts):
        extra = 2 if kept else 0
        tail = f";+{len(parts) - idx}_more"
        budget = limit - (len(tail) if len(parts) - idx > 1 else 0)
        if used + extra + len(part) <= budget:
            kept.append(part)
            used += extra + len(part)
            continue
        if kept:
            kept.append(f"+{len(parts) - idx}_more")
        else:
            kept.append(part[:limit])
        break
    return ";".join(kept)[:limit]


async def archive_terminal_jobs(conn, job_rows: list[dict], *,
                                now: int) -> int:
    """Persist minimal terminal job outcomes into active incident rows.

    Runs inside `TaskJobStore.prune`'s write transaction BEFORE terminal
    task_jobs rows are deleted. Only incident links (`jobs_json`) are
    extended: no duplicate task-history store is introduced. If the incident
    table exists but its additive evidence column is missing, raise so prune
    refuses to delete records whose outcome could not be preserved.
    """
    outcomes: dict[str, dict] = {}
    for row in job_rows or []:
        jid = str(row.get("job_id") or "")
        if jid:
            outcomes[jid] = _job_outcome_record(row, archived_at=now)
    if not outcomes:
        return 0
    cursor = await conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name='mca_incidents'")
    if await cursor.fetchone() is None:
        return 0
    cursor = await conn.execute("PRAGMA table_info(mca_incidents)")
    cols = {str(r[1]) for r in await cursor.fetchall()}
    if "job_evidence_json" not in cols:
        raise RuntimeError(
            "mca_incidents.job_evidence_json missing; refusing to prune "
            "linked task_jobs without preserved outcome evidence")
    cursor = await conn.execute(
        "SELECT incident_id, jobs_json, job_evidence_json "
        "FROM mca_incidents WHERE resolved_at IS NULL "
        "AND jobs_json IS NOT NULL AND jobs_json != '[]'")
    updated = 0
    for row in await cursor.fetchall():
        try:
            linked = json.loads(row["jobs_json"] or "[]")
            if not isinstance(linked, list):
                linked = []
        except Exception:
            linked = []
        matched = {
            str(jid): outcomes[str(jid)]
            for jid in linked
            if str(jid or "") in outcomes
        }
        if not matched:
            continue
        evidence = _load_job_evidence(row["job_evidence_json"])
        evidence["jobs"].update(matched)
        # Archiving is internal evidence: do not bump updated_at/last_ts
        # (no duplicate push) and never touch resolved history.
        await conn.execute(
            "UPDATE mca_incidents SET job_evidence_json = ? "
            "WHERE incident_id = ? AND resolved_at IS NULL",
            (json.dumps(evidence, ensure_ascii=False),
             row["incident_id"]))
        updated += 1
    return updated


async def _persist_incident_job_evidence(db, incident_id: str,
                                         evidence: dict) -> bool:
    """Persist updated evidence/reason on an active incident (best effort)."""
    payload = json.dumps(evidence, ensure_ascii=False)
    try:
        async def _body(conn):
            cursor = await conn.execute(
                "UPDATE mca_incidents SET job_evidence_json = ? "
                "WHERE incident_id = ? AND resolved_at IS NULL",
                (payload, incident_id))
            return cursor.rowcount

        return bool(await db.write_transaction(
            _body, op_name="mca_incidents_job_evidence"))
    except Exception:
        logger.warning("[mca_incidents] job evidence update failed",
                       exc_info=True)
        return False


async def reconcile_linked_incidents(db, job_store, *, process_id: str | None
                                     = None, limit: int = 500) -> dict:
    """S5A/W-05: сверить активные инциденты с фактическим состоянием job.

    Инцидент закрывается автоматически ТОЛЬКО когда все связанные job
    (`jobs_json`, bounded ≤20) реально получили устойчивый терминальный итог:
    settled-статус (`completed`/`succeeded`/`failed`/`cancelled`) либо
    неактивная строка с `finished_at` (например, `paused` частичного
    завершения). `interrupted` без `finished_at` — не итог (задача
    припаркована). Если строка task_jobs уже удалена retention, используется
    минимальный итог, сохранённый в `mca_incidents.job_evidence_json` до
    очистки (`archive_terminal_jobs`). Отсутствие и записи job, и
    сохранённого доказательства — недоказуемое состояние: инцидент остаётся
    активным с конкретной причиной в `job_evidence_json.reason`.

    История не удаляется: выставляется `resolved_at` + `resolution_evidence`
    через существующий `resolve()`. Ручной `resolve` остаётся отдельным
    явным путём.

    Возвращает `{checked, resolved, pending, inconclusive, failed, reasons}`.
    """
    out = {"checked": 0, "resolved": 0, "pending": 0, "inconclusive": 0,
           "failed": 0, "reasons": {}}
    if db is None or job_store is None or not mca_gates.incidents_enabled():
        return out
    try:
        from services.task_supervisor import SETTLED_JOB_STATUSES as _settled
    except Exception:      # pragma: no cover — defensive import
        _settled = frozenset({"completed", "succeeded", "failed", "cancelled"})
    sql = ("SELECT incident_id, jobs_json, job_evidence_json "
           "FROM mca_incidents "
           "WHERE resolved_at IS NULL AND jobs_json IS NOT NULL "
           "AND jobs_json != '[]'")
    params: list = []
    if process_id:
        sql += " AND process_id = ?"
        params.append(str(process_id))
    sql += " ORDER BY last_ts DESC LIMIT ?"
    params.append(max(1, min(2000, int(limit))))
    try:
        cursor = await db.db.execute(sql, tuple(params))
        rows = [dict(r) for r in await cursor.fetchall()]
    except Exception:
        logger.warning("[mca_incidents] reconcile read failed", exc_info=True)
        return out
    for row in rows:
        out["checked"] += 1
        try:
            linked = json.loads(row.get("jobs_json") or "[]")
            if not isinstance(linked, list):
                linked = []
            linked = [str(j) for j in linked if str(j or "")]
        except Exception:
            linked = []
        if not linked:
            out["inconclusive"] += 1
            continue
        evidence = _load_job_evidence(row.get("job_evidence_json"))
        archived_jobs = evidence.get("jobs") or {}
        outcomes: list[tuple[str, str, str, dict]] = []
        pending_reasons: list[str] = []
        missing_reasons: list[str] = []
        for jid in linked:
            try:
                job = await job_store.get(jid)
            except Exception:
                job = None
            if job is not None:
                status = str(job.get("status") or "")
                if _job_is_terminal_outcome(status, job.get("finished_at"),
                                            _settled):
                    outcomes.append((jid, status, "live",
                                     _job_outcome_record(job)))
                else:
                    rc = _code_text(job.get("reason_code"))
                    pending_reasons.append(
                        f"not_terminal:{jid[:12]}={status}"
                        + (f"/{rc}" if rc else ""))
                continue
            archived = archived_jobs.get(jid)
            if isinstance(archived, dict):
                ast = str(archived.get("status") or "")
                if _job_is_terminal_outcome(ast, archived.get("finished_at"),
                                            _settled):
                    outcomes.append((jid, ast, "archived", archived))
                else:
                    rc = _code_text(archived.get("reason_code"))
                    pending_reasons.append(
                        f"archived_not_terminal:{jid[:12]}={ast}"
                        + (f"/{rc}" if rc else ""))
            else:
                missing_reasons.append(f"missing_job_record:{jid[:12]}")
        if missing_reasons:
            out["inconclusive"] += 1
            reason_text = _bounded_reason(
                missing_reasons + pending_reasons)
            if evidence.get("reason") != reason_text:
                evidence["reason"] = reason_text
                await _persist_incident_job_evidence(
                    db, row["incident_id"], evidence)
            out["reasons"][row["incident_id"]] = reason_text
            continue
        if pending_reasons:
            out["pending"] += 1
            reason_text = _bounded_reason(pending_reasons)
            if evidence.get("reason") != reason_text:
                evidence["reason"] = reason_text
                await _persist_incident_job_evidence(
                    db, row["incident_id"], evidence)
            out["reasons"][row["incident_id"]] = reason_text
            continue
        archived_count = sum(1 for _j, _s, src, _rec in outcomes
                             if src == "archived")
        for jid, _st, src, rec in outcomes:
            if src == "live" or jid not in archived_jobs:
                evidence["jobs"][jid] = rec
        evidence["reason"] = None
        await _persist_incident_job_evidence(
            db, row["incident_id"], evidence)
        evidence_text = "jobs_terminal:" + ",".join(
            f"{jid[:16]}={st}" for jid, st, _src, _rec in outcomes)
        if archived_count:
            evidence_text += f"|archived={archived_count}"
        evidence_text = evidence_text[:240]
        ok = await resolve(db, row["incident_id"], evidence=evidence_text)
        if ok:
            out["resolved"] += 1
        else:
            out["failed"] += 1
    return out


def _row_to_public(row: dict) -> dict:
    """R17-safe публичная форма (без stack traces; bounded jobs/chats)."""
    def _loads(value):
        try:
            data = json.loads(value) if value else []
            return data if isinstance(data, list) else []
        except Exception:
            return []

    return {
        "incident_id": row.get("incident_id"),
        "fingerprint": row.get("fingerprint"),
        "process_id": row.get("process_id"),
        "pipeline_type": row.get("pipeline_type"),
        "stage": row.get("stage"),
        "severity": row.get("severity"),
        "title": row.get("title"),
        "first_ts": row.get("first_ts"),
        "last_ts": row.get("last_ts"),
        "repeat_count": row.get("repeat_count"),
        "jobs": _loads(row.get("jobs_json")),
        "chats": _loads(row.get("chats_json")),
        "impact": row.get("impact"),
        "fallback_used": bool(row.get("fallback_used")),
        "first_trace_id": row.get("first_trace_id"),
        "last_trace_id": row.get("last_trace_id"),
        "acknowledged_at": row.get("acknowledged_at"),
        "acknowledged_by": row.get("acknowledged_by"),
        "resolved_at": row.get("resolved_at"),
        "resolution_evidence": row.get("resolution_evidence"),
        "reconcile_reason": (
            None if row.get("resolved_at") is not None
            else _load_job_evidence(row.get("job_evidence_json")).get("reason")
        ),
    }


async def active_incidents(db, *, limit: int = 100) -> list[dict]:
    """Активные инциденты (не resolved), свежие первыми."""
    if db is None or not mca_gates.incidents_enabled():
        return []
    try:
        cursor = await db.db.execute(
            "SELECT * FROM mca_incidents WHERE resolved_at IS NULL "
            "ORDER BY severity DESC, last_ts DESC LIMIT ?",
            (max(1, min(500, int(limit))),))
        return [_row_to_public(dict(r)) for r in await cursor.fetchall()]
    except Exception:
        return []


async def incident_changes(db, *, since_ts: int = 0,
                           limit: int = 200) -> dict:
    """Инкрементальный polling по cursor (§27.6): изменения после `since_ts`.

    Возвращает `{cursor, changes, degraded}`; `cursor` — max `last_ts` (для
    reconnect-догона + сверки состояния). SSE/WS нет → polling на существующей
    инфраструктуре; уведомления — только миниапп."""
    if db is None or not mca_gates.incidents_enabled():
        return {"cursor": int(since_ts), "changes": [], "degraded": True,
                "enabled": False}
    if not mca_gates.incident_push_enabled():
        return {"cursor": int(since_ts), "changes": [], "degraded": False,
                "enabled": False}
    try:
        cursor = await db.db.execute(
            "SELECT * FROM mca_incidents WHERE updated_at > ? "
            "ORDER BY updated_at ASC LIMIT ?",
            (int(since_ts), max(1, min(500, int(limit)))))
        rows = [dict(r) for r in await cursor.fetchall()]
    except Exception:
        return {"cursor": int(since_ts), "changes": [], "degraded": True,
                "enabled": True}
    new_cursor = int(since_ts)
    for r in rows:
        new_cursor = max(new_cursor, int(r.get("updated_at") or 0))
    return {
        "cursor": new_cursor,
        "changes": [_row_to_public(r) for r in rows],
        "degraded": False,
        "enabled": True,
    }


async def compact_indicator(db) -> dict:
    """Компактный индикатор на витрине (счётчики активных по severity)."""
    if db is None or not mca_gates.incidents_enabled():
        return {"available": False, "active": None, "unacknowledged": None,
                "by_severity": {}}
    try:
        cursor = await db.db.execute(
            "SELECT severity, COUNT(*) AS c, "
            "SUM(CASE WHEN acknowledged_at IS NULL THEN 1 ELSE 0 END) AS u "
            "FROM mca_incidents WHERE resolved_at IS NULL GROUP BY severity")
        by_sev, active, unack = {}, 0, 0
        for r in await cursor.fetchall():
            by_sev[str(r["severity"])] = int(r["c"])
            active += int(r["c"])
            unack += int(r["u"] or 0)
        return {"available": True, "active": active, "unacknowledged": unack,
                "by_severity": by_sev}
    except Exception:
        return {"available": False, "active": None, "unacknowledged": None,
                "by_severity": {}}
