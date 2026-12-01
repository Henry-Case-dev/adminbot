"""AR-C4 (ACTION-RUNTIME-01 / COMPOSITION-01) — RECONCILIATION-CANCEL.

Контракт слайса (план §3 AR-C4; COMP-14/15/16/17/21/22):
  * kill/restart между производством и доставкой → ТОТ ЖЕ артефакт
    доставляется один раз, 0 платных вызовов провайдера, 0 новых списаний;
  * рестарт после отправки, но до ledger-записи → сверка по correlation/idem
    ключу: одно сообщение, одно списание, второй отправки нет;
  * replay того же update → ни второй отправки, ни второго списания;
  * дублирующий/неизвестный исход Telegram → `delivery_unknown`, НИКОГДА не
    «неудача» с последующей повторной генерацией;
  * cancel/revoke до отправки → ничего не доставлено, прогон `cancelled`,
    артефакт помечен `not_delivered`;
  * возобновление принадлежит `(chat, actor, run)`: чужой ответ не трогает
    ожидающий запрос;
  * длинный durable-прогон не блокирует второй обычный ход.

Провайдер/Telegram — контролируемые подмены; реальная сеть не используется.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import time
import types

import pytest

from services import image_generation as ig
from services import mca_gates
from services import mca_intents
from services import media_readiness
from services import telegram_send
from services import worker_budget as wb
from services import task_supervisor as ts
from services.database import DatabaseService
from services.direct_chat_service import DirectChatService
from services.smartmodule_concurrency import ChatConcurrencyPool
from tests.test_image_daily_limit_round1026 import _Conn, make_pg

CHAT = -1009876543210
OTHER_CHAT = -1001111111111
ACTOR = 4242
STRANGER = 7777
ARTIFACT_BYTES = b"\x89PNG\r\n\x1a\nAR-C4-ARTIFACT"
TG_SENT_ID = 4321


# ── sqlite (durable: task_jobs / mca_media_assets / mca_bot_outputs) ───────


async def _db(tmp_path, name="ar_c4.db") -> DatabaseService:
    d = DatabaseService(str(tmp_path / name))
    await d.initialize()
    return d


# ── контролируемый PG-журнал резервов (только чтение сверки) ───────────────


class _ReconConn(_Conn):
    """`_Conn` из A5-тестов + read-only запросы AR-C4 (без новых записей)."""

    @staticmethod
    def _row(key, rec):
        return {
            "reservation_key": key, "chat_id": rec["chat_id"],
            "source": rec.get("source", ""),
            "message_id": rec.get("message_id"),
            "day": rec["day"], "status": rec["status"],
            "delivery_failed": bool(rec.get("delivery_failed")),
            "created_at": rec["created_at"],
        }

    async def fetchrow(self, sql, *args):
        if sql is wb.RESERVATION_OPEN_SQL:
            cutoff, limit = args
            rows = [self._row(key, rec) for key, rec in self.s["res"].items()
                    if rec["status"] == "reserved"
                    and rec["created_at"] <= cutoff]
            rows.sort(key=lambda item: item["created_at"])
            return rows[:max(1, int(limit))]
        if sql is wb.RESERVATION_STATE_SQL:
            (key,) = args
            rec = self.s["res"].get(key)
            return self._row(key, rec) if rec else None
        if sql is wb.RESERVATION_WINDOW_SQL:
            start, end, limit = args
            rows = [self._row(key, rec) for key, rec in self.s["res"].items()
                    if rec["status"] in ("reserved", "committed")
                    and start <= rec["created_at"] <= end]
            rows.sort(key=lambda item: item["created_at"])
            return rows[:max(1, int(limit))]
        return await super().fetchrow(sql, *args)


@pytest.fixture()
def pg_env(monkeypatch):
    pg, state = make_pg(conn_cls=_ReconConn)
    limits = {"global": 200, "chat": 60}

    async def _limit(scope, metric):
        return limits["global"] if scope == "global" else limits["chat"]

    async def _resolve(key, *, chat_id, default):
        return limits["chat"]

    async def _budgets_on(*_args, **_kwargs):
        return True

    from services import budget_gate
    monkeypatch.setattr(wb, "_metric_limit", _limit)
    monkeypatch.setattr(wb, "_resolve_limit", _resolve)
    monkeypatch.setattr(wb, "_chat_tz_name", lambda chat_id: "UTC")
    monkeypatch.setattr(budget_gate, "budgets_enabled", _budgets_on)
    wb.set_worker_budget_pg(pg)
    wb._last_purge_day = ""
    yield pg, state, limits
    wb.set_worker_budget_pg(None)


@pytest.fixture(autouse=True)
def _artifact_dir(tmp_path, monkeypatch):
    monkeypatch.setenv(ig.ARTIFACT_DIR_ENV, str(tmp_path / "artifacts"))
    monkeypatch.setattr(ig, "resolve_module_enabled",
                        _module_on(True))
    from services import hot_config as hot
    hot.set_config_cache(None)
    yield
    hot.set_config_cache(None)


def _module_on(value: bool):
    async def _resolve(_chat_id=None):
        return bool(value)
    return _resolve


def _fake_generate(monkeypatch):
    """Платный провайдер: любой вызов в сверке — провал теста."""
    calls = {"n": 0}

    async def _generate(*_args, **_kwargs):
        calls["n"] += 1
        raise AssertionError("provider must not be called by reconciliation")

    monkeypatch.setattr(ig, "generate", _generate)
    return calls


def _sender(sends, *, message_id=TG_SENT_ID, boom=False):
    async def _send(bot, chat_id, content, filename):
        sends.append({"chat_id": int(chat_id), "content": bytes(content),
                      "filename": filename})
        if boom:
            raise RuntimeError("telegram down")
        return message_id
    return _send


async def _seed_produced(db, pg, *, chat_id=CHAT, message_id=501,
                         content=ARTIFACT_BYTES, kind="generated"):
    """Durable состояние после AR-C3 `produce_artifact` (без доставки)."""
    artifact = ig.make_artifact(chat_id, content, kind=kind,
                               filename="gen.png", run_id="run-ar-c4",
                               action_id="generate")
    assert artifact is not None
    await ig.persist_artifact(db, artifact)
    idem_key = f"{chat_id}:{message_id}:tool"
    result = await wb.reserve_image(pg, chat_id=chat_id, idem_key=idem_key,
                                    source="tool", message_id=message_id)
    assert result.ok and result.status == "reserved"
    return artifact, idem_key


def _now():
    """Артефакт уже старше grace-окна (живое действие его не трогает)."""
    return time.time() + ts.DEFAULT_MEDIA_GRACE_SECONDS + 60


async def _receipts(db, chat_id, content_ref):
    cursor = await db.db.execute(
        "SELECT * FROM mca_bot_outputs WHERE chat_id = ? AND content_ref = ?",
        (int(chat_id), content_ref))
    return [dict(row) for row in await cursor.fetchall()]


async def _commit_counter(monkeypatch):
    calls = []

    async def _commit(pg, idem_key, *, delivery_failed=False):
        calls.append({"key": idem_key, "delivery_failed": bool(delivery_failed)})
        return await _orig_commit(pg, idem_key, delivery_failed=delivery_failed)

    _orig_commit = wb.commit_image
    monkeypatch.setattr(wb, "commit_image", _commit)
    return calls


# ═══════════════════════════════════════════════════════════════════════════
# 1) Kill/restart между produce и deliver → тот же артефакт, 1 отправка
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_restart_between_produce_and_deliver_redelivers_same_artifact(
        tmp_path, pg_env, monkeypatch):
    pg, state, _limits = pg_env
    db = await _db(tmp_path)
    provider = _fake_generate(monkeypatch)
    artifact, idem_key = await _seed_produced(db, pg)
    assert not await _receipts(db, CHAT, f"artifact:{artifact.asset_id}")
    sends: list[dict] = []

    summary = await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now(), send=_sender(sends))
    assert summary["delivered"] == 1
    # ТОТ ЖЕ артефакт: байты совпадают, платного вызова не было.
    assert len(sends) == 1
    assert sends[0]["content"] == ARTIFACT_BYTES
    assert provider["n"] == 0
    # Ровно одно списание (commit успеха), резерв закрыт.
    assert state.res[idem_key]["status"] == "committed"
    assert state.res[idem_key]["delivery_failed"] is False
    # Квитанция с реальным tg id.
    rows = await _receipts(db, CHAT, f"artifact:{artifact.asset_id}")
    assert len(rows) == 1 and rows[0]["tg_message_id"] == TG_SENT_ID
    # Durable-прогон завершён подтверждённым исходом.
    store = ts.TaskJobStore(db)
    job = await store.by_coalesce_key(ts.media_delivery_key(artifact.asset_id))
    assert job["status"] == ts.JOB_COMPLETED
    assert job["reason_code"] == ts.REASON_MEDIA_DELIVERED
    assert job["result_ref"] == f"artifact:{artifact.asset_id}"

    # ── рестарт: НОВЫЙ сервис над тем же файлом БД ────────────────────────
    db2 = DatabaseService(str(tmp_path / "ar_c4.db"))
    await db2.initialize()
    again = await ts.reconcile_media_deliveries(
        db2, bot=object(), pg=pg, now=_now() + 5, send=_sender(sends))
    assert again["delivered"] == 0
    assert len(sends) == 1                      # второй отправки нет
    assert state.res[idem_key]["status"] == "committed"
    assert len(await _receipts(db2, CHAT, f"artifact:{artifact.asset_id}")) == 1


# ═══════════════════════════════════════════════════════════════════════════
# 2) Рестарт после отправки, но до ledger-записи → 1 сообщение, 1 списание
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_restart_after_send_before_ledger_write_no_second_send(
        tmp_path, pg_env, monkeypatch):
    pg, state, _limits = pg_env
    db = await _db(tmp_path)
    _fake_generate(monkeypatch)
    artifact, idem_key = await _seed_produced(db, pg)
    # Штатный AR-C3 порядок: commit ДО ledger-записи; процесс умер между ними.
    await wb.commit_image(pg, idem_key, delivery_failed=False)
    assert state.res[idem_key]["status"] == "committed"
    commits = await _commit_counter(monkeypatch)
    sends: list[dict] = []

    summary = await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now(), send=_sender(sends))
    assert summary["receipt_missing"] == 1
    assert sends == []                          # сообщение уже доставлено
    assert commits == []                        # второго списания нет
    assert state.res[idem_key]["status"] == "committed"
    store = ts.TaskJobStore(db)
    job = await store.by_coalesce_key(ts.media_delivery_key(artifact.asset_id))
    assert job["reason_code"] == ts.REASON_RECEIPT_MISSING

    again = await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now() + 5, send=_sender(sends))
    assert again["receipt_missing"] == 1
    assert sends == [] and commits == []


@pytest.mark.asyncio
async def test_restart_with_claimed_attempt_is_delivery_unknown_once(
        tmp_path, pg_env, monkeypatch):
    """Попытка была (attempt=1) и исход неизвестен → без слепого повтора."""
    pg, state, _limits = pg_env
    db = await _db(tmp_path)
    _fake_generate(monkeypatch)
    artifact, idem_key = await _seed_produced(db, pg)
    plan = await ts.plan_media_delivery(
        db, asset_id=artifact.asset_id, chat_id=CHAT, idem_key=idem_key)
    assert plan["claimed"] is True
    # Процесс умер во время отправки: строка осталась running без heartbeat.
    await db.write_transaction(
        lambda conn: conn.execute(
            "UPDATE task_jobs SET heartbeat_at = ? WHERE job_id = ?",
            (int(time.time()) - 600, plan["job_id"])), op_name="simulate_crash")
    recovered = await ts.TaskJobStore(db).recover_stale(stale_after_seconds=60)
    assert plan["job_id"] in recovered
    commits = await _commit_counter(monkeypatch)
    sends: list[dict] = []

    summary = await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now(), send=_sender(sends))
    assert summary["delivery_unknown"] == 1
    assert sends == []                          # слепого повтора нет
    assert [c["delivery_failed"] for c in commits] == [True]
    assert state.res[idem_key]["status"] == "committed"
    store = ts.TaskJobStore(db)
    job = await store.by_coalesce_key(ts.media_delivery_key(artifact.asset_id))
    assert job["reason_code"] == ts.DELIVERY_UNKNOWN_REASON

    again = await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now() + 5, send=_sender(sends))
    assert sends == [] and len(commits) == 1


# ═══════════════════════════════════════════════════════════════════════════
# 3) Replay того же update → ни второй отправки, ни второго списания
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_replay_of_same_update_no_second_send_no_second_debit(
        tmp_path, pg_env, monkeypatch):
    pg, state, _limits = pg_env
    db = await _db(tmp_path)
    artifact, idem_key = await _seed_produced(db, pg)
    sends: list[dict] = []
    await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now(), send=_sender(sends))
    assert len(sends) == 1

    # Повторный приход того же update: штатный резерв возвращает replay.
    replay = await wb.reserve_image(pg, chat_id=CHAT, idem_key=idem_key,
                                    source="tool", message_id=501)
    assert replay.reason == "already" and replay.ok is True
    # Повторная доставка сверкой: квитанция уже есть → не кандидат.
    summary = await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now() + 1, send=_sender(sends))
    assert summary["candidates"] == 0
    assert len(sends) == 1
    assert state.res[idem_key]["status"] == "committed"
    rows = await _receipts(db, CHAT, f"artifact:{artifact.asset_id}")
    assert len(rows) == 1


# ═══════════════════════════════════════════════════════════════════════════
# 4) Неизвестный исход Telegram → delivery_unknown, не «неудача»
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_unknown_telegram_outcome_is_delivery_unknown_not_regeneration(
        tmp_path, pg_env, monkeypatch):
    pg, state, _limits = pg_env
    db = await _db(tmp_path)
    provider = _fake_generate(monkeypatch)
    artifact, idem_key = await _seed_produced(db, pg)
    sends: list[dict] = []

    summary = await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now(),
        send=_sender(sends, boom=True))
    assert summary["delivery_unknown"] == 1
    assert len(sends) == 1                      # одна попытка, не больше
    assert provider["n"] == 0                   # генерации не было
    assert state.res[idem_key]["status"] == "committed"
    assert state.res[idem_key]["delivery_failed"] is True
    assert not await _receipts(db, CHAT, f"artifact:{artifact.asset_id}")
    store = ts.TaskJobStore(db)
    job = await store.by_coalesce_key(ts.media_delivery_key(artifact.asset_id))
    assert job["reason_code"] == ts.DELIVERY_UNKNOWN_REASON

    # Повторная сверка не превращает unknown в «неудачу → перегенерировать».
    again = await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now() + 5, send=_sender(sends))
    assert again["delivery_unknown"] == 1
    assert len(sends) == 1 and provider["n"] == 0


# ═══════════════════════════════════════════════════════════════════════════
# 5) Cancel/revoke до отправки → ничего не доставлено, not_delivered
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_cancel_after_claim_before_send_delivers_nothing(
        tmp_path, pg_env, monkeypatch):
    pg, state, _limits = pg_env
    db = await _db(tmp_path)
    provider = _fake_generate(monkeypatch)
    artifact, idem_key = await _seed_produced(db, pg)
    sends: list[dict] = []
    revoked = {"on": False}

    def _revoke_before_send(*, context=None, recheck=None):
        # Отмена приходит МЕЖДУ пред-отправочной проверкой и отправкой.
        revoked["on"] = True
        return mca_intents.RecheckOutcome(True, "")

    store_cls = ts.TaskJobStore
    real_get = store_cls.get

    async def _get(self, job_id):
        row = await real_get(self, job_id)
        if revoked["on"] and row is not None \
                and str(row.get("status") or "") == ts.JOB_RUNNING:
            row = dict(row)
            row["status"] = ts.JOB_CANCELLED
        return row

    monkeypatch.setattr(mca_intents, "recheck_before_delivery",
                        _revoke_before_send)
    monkeypatch.setattr(store_cls, "get", _get)
    summary = await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now(), send=_sender(sends))
    assert summary["cancelled"] == 1
    assert sends == []                          # ничего не доставлено
    assert provider["n"] == 0
    store = ts.TaskJobStore(db)
    job = await store.by_coalesce_key(ts.media_delivery_key(artifact.asset_id))
    assert job["status"] == ts.JOB_CANCELLED
    assert job["reason_code"] == ts.REASON_ARTIFACT_NOT_DELIVERED
    assert job["result_ref"] == f"artifact:{artifact.asset_id}:not_delivered"
    assert not await _receipts(db, CHAT, f"artifact:{artifact.asset_id}")
    # Производство было оплачено → один commit с delivery_failed, не release.
    assert state.res[idem_key]["status"] == "committed"
    assert state.res[idem_key]["delivery_failed"] is True


@pytest.mark.asyncio
async def test_pre_cancelled_run_is_not_delivered(tmp_path, pg_env,
                                                  monkeypatch):
    pg, state, _limits = pg_env
    db = await _db(tmp_path)
    _fake_generate(monkeypatch)
    artifact, idem_key = await _seed_produced(db, pg)
    plan = await ts.plan_media_delivery(
        db, asset_id=artifact.asset_id, chat_id=CHAT, idem_key=idem_key)
    assert plan["claimed"] is True
    assert await ts.cancel_media_delivery(db, job_id=plan["job_id"]) is True
    sends: list[dict] = []

    summary = await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now(), send=_sender(sends))
    assert summary["cancelled"] == 1
    assert sends == []
    store = ts.TaskJobStore(db)
    job = await store.by_coalesce_key(ts.media_delivery_key(artifact.asset_id))
    assert job["status"] == ts.JOB_CANCELLED
    assert job["result_ref"] == f"artifact:{artifact.asset_id}:not_delivered"
    assert state.res[idem_key]["delivery_failed"] is True


@pytest.mark.asyncio
async def test_disabled_module_between_produce_and_deliver_delivers_nothing(
        tmp_path, pg_env, monkeypatch):
    pg, state, _limits = pg_env
    db = await _db(tmp_path)
    _fake_generate(monkeypatch)
    artifact, idem_key = await _seed_produced(db, pg)
    monkeypatch.setattr(ig, "resolve_module_enabled", _module_on(False))
    sends: list[dict] = []

    summary = await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now(), send=_sender(sends))
    assert summary["skipped"] == 1
    assert sends == []
    store = ts.TaskJobStore(db)
    job = await store.by_coalesce_key(ts.media_delivery_key(artifact.asset_id))
    assert job["status"] == ts.JOB_CANCELLED
    assert job["error_code"] == ts.REASON_MODULE_DISABLED
    assert state.res[idem_key]["delivery_failed"] is True


# ═══════════════════════════════════════════════════════════════════════════
# 6) Неоднозначная денежная пара → никаких действий (деньги не угадываются)
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_ambiguous_money_link_skips_without_send_or_debit(
        tmp_path, pg_env, monkeypatch):
    pg, state, _limits = pg_env
    db = await _db(tmp_path)
    _fake_generate(monkeypatch)
    artifact, idem_key = await _seed_produced(db, pg)
    # Второй открытый резерв того же чата в ту же секунду → пара неоднозначна.
    second = await wb.reserve_image(pg, chat_id=CHAT, idem_key=f"{CHAT}:502:tool",
                                    source="tool", message_id=502)
    assert second.ok
    sends: list[dict] = []

    summary = await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now(), send=_sender(sends))
    assert summary["skipped"] == 1 and summary["delivered"] == 0
    assert sends == []
    assert state.res[idem_key]["status"] == "reserved"
    assert state.res[f"{CHAT}:502:tool"]["status"] == "reserved"


@pytest.mark.asyncio
async def test_stale_committed_reservation_does_not_hijack_pairing(
        tmp_path, pg_env, monkeypatch):
    """Ближайшая денежная строка — своя; старая committed не перехватывает."""
    pg, state, _limits = pg_env
    db = await _db(tmp_path)
    _fake_generate(monkeypatch)
    # Старая (час назад) уже закрытая строка того же чата.
    old_key = f"{CHAT}:400:tool"
    await wb.reserve_image(pg, chat_id=CHAT, idem_key=old_key, source="tool",
                           message_id=400)
    state.res[old_key]["created_at"] -= datetime.timedelta(hours=1)
    await wb.commit_image(pg, old_key, delivery_failed=False)
    artifact, idem_key = await _seed_produced(db, pg)
    sends: list[dict] = []

    summary = await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now(), send=_sender(sends))
    assert summary["delivered"] == 1 and len(sends) == 1
    assert state.res[idem_key]["status"] == "committed"
    assert state.res[old_key]["status"] == "committed"


# ═══════════════════════════════════════════════════════════════════════════
# 7) Возобновление принадлежит (chat, actor, run)
# ═══════════════════════════════════════════════════════════════════════════


def _service(db) -> DirectChatService:
    service = object.__new__(DirectChatService)
    service.db = db
    return service


async def _pending_intent(db, *, user_id=ACTOR, trigger=10, linked=11):
    created = await media_readiness.register_pending_intent(
        db, chat_id=CHAT, trigger_message_id=trigger,
        question="что на фото?", user_id=user_id)
    assert created.get("job_id")
    linked_info = await media_readiness.link_pending_intent_for_message(
        db, chat_id=CHAT, tg_message_id=linked, asset_ids=[],
        author_user_id=user_id)
    assert linked_info is not None
    return created["job_id"]


@pytest.mark.asyncio
async def test_resume_intent_owned_by_actor_and_run(tmp_path):
    db = await _db(tmp_path)
    job_id = await _pending_intent(db)
    service = _service(db)
    message = types.SimpleNamespace(message_id=11)

    # Чужой ответ не возобновляет запрос (и не потребляет его).
    assert await service._claim_resume_intent(CHAT, message,
                                             user_id=STRANGER) is None
    # Владелец — возобновляет тот же прогон.
    intent = await service._claim_resume_intent(CHAT, message, user_id=ACTOR)
    assert intent is not None and intent["job_id"] == job_id
    # Намерение ещё НЕ потреблено: закрытие — только после доставки ответа.
    row = await ts.TaskJobStore(db).get(job_id)
    assert row["status"] in (ts.JOB_QUEUED, ts.JOB_RUNNING)


@pytest.mark.asyncio
async def test_cancelled_run_is_not_resumed_or_closed(tmp_path):
    db = await _db(tmp_path)
    job_id = await _pending_intent(db)
    service = _service(db)
    message = types.SimpleNamespace(message_id=11)
    intent = await service._claim_resume_intent(CHAT, message, user_id=ACTOR)
    assert intent is not None
    assert await ts.TaskJobStore(db).cancel(
        job_id, reason_code=ts.REASON_CANCELLED_BEFORE_DELIVERY) is True

    # Отменённый прогон не возобновляется.
    assert await service._claim_resume_intent(CHAT, message, user_id=ACTOR) is None
    # И не «потребляется» ходом как отвеченный: отмена остаётся отменой.
    await service._complete_resume_intent(intent)
    row = await ts.TaskJobStore(db).get(job_id)
    assert row["status"] == ts.JOB_CANCELLED


# ═══════════════════════════════════════════════════════════════════════════
# 8) Длинный durable-прогон не блокирует второй обычный ход
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_long_durable_run_does_not_block_second_turn(
        tmp_path, pg_env, monkeypatch):
    pg, _state, _limits = pg_env
    db = await _db(tmp_path)
    _fake_generate(monkeypatch)
    artifact, _idem_key = await _seed_produced(db, pg)
    from services import hot_config as hot

    class _HotCfg:
        def get(self, key, default=None):
            return 1 if key == "limits.smartmodule_concurrency_per_chat" \
                else default

    hot.set_config_cache(_HotCfg())
    started = asyncio.Event()
    release = asyncio.Event()

    async def _slow_send(bot, chat_id, content, filename):
        started.set()
        await release.wait()
        return TG_SENT_ID

    run = asyncio.create_task(ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now(), send=_slow_send))
    await started.wait()
    store = ts.TaskJobStore(db)
    job = await store.by_coalesce_key(ts.media_delivery_key(artifact.asset_id))
    assert job["status"] == ts.JOB_RUNNING          # durable-строка в работе

    # Параллельная сверка не вмешивается в живую попытку: ни отправки, ни
    # списания (COMP-21 — без гонки двух доставщиков одного артефакта).
    other_sends: list[dict] = []
    concurrent = await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now(), send=_sender(other_sends))
    assert concurrent["skipped"] == 1 and other_sends == []
    assert (await ts.TaskJobStore(db).get(job["job_id"]))["status"] \
        == ts.JOB_RUNNING

    pool = ChatConcurrencyPool()
    permit = await pool.try_acquire(CHAT, timeout=1.0)
    assert permit is not None                       # второй ход берёт слот чата
    try:
        # Обычная работа второго хода завершается, пока durable-строка running.
        await db.write_transaction(
            lambda conn: conn.execute(
                "INSERT INTO mca_bot_outputs (chat_id, output_kind, "
                "delivery_status, sent_at, created_at) VALUES (?,?,?,?,?)",
                (CHAT, "direct_reply", "delivered", int(time.time()),
                 int(time.time()))), op_name="second_turn")
    finally:
        permit.release()
    assert not run.done()
    release.set()
    summary = await run
    assert summary["delivered"] == 1


# ═══════════════════════════════════════════════════════════════════════════
# 9) Квитанция медиа-ветки: дописывается ровно недостающая строка
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_media_completion_branch_backfills_missing_receipt_once(
        tmp_path, pg_env, monkeypatch):
    pg, _state, _limits = pg_env
    db = await _db(tmp_path)
    _fake_generate(monkeypatch)
    artifact, _idem_key = await _seed_produced(db, pg)
    ctx = types.SimpleNamespace(
        action_delivery_receipt={"tg_message_id": 909},
        action_runtime_outputs={
            "step": types.SimpleNamespace(
                artifacts=[types.SimpleNamespace(ref_id=artifact.asset_id)])})

    assert await ts.ensure_media_receipts(
        db, chat_id=CHAT, ctx=ctx, correlation_id="corr-1") == 1
    rows = await _receipts(db, CHAT, f"artifact:{artifact.asset_id}")
    assert len(rows) == 1 and rows[0]["tg_message_id"] == 909
    # Идемпотентно: второй вызов ничего не дописывает.
    assert await ts.ensure_media_receipts(
        db, chat_id=CHAT, ctx=ctx, correlation_id="corr-1") == 0
    # Квитанция делает артефакт не-кандидатом сверки.
    sends: list[dict] = []
    summary = await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now(), send=_sender(sends))
    assert summary["candidates"] == 0 and sends == []


# ═══════════════════════════════════════════════════════════════════════════
# 10) Read-only сверка журнала + единый SendRecheck перед доставкой
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_reserved_without_commit_is_read_only(pg_env):
    pg, state, _limits = pg_env
    _artifact, idem_key = None, f"{CHAT}:601:tool"
    await wb.reserve_image(pg, chat_id=CHAT, idem_key=idem_key, source="tool",
                           message_id=601)
    before = json.dumps({k: dict(v) for k, v in state.res.items()},
                        default=str, sort_keys=True)

    rows = await wb.reserved_without_commit(pg, older_than_seconds=0)
    assert [row["reservation_key"] for row in rows] == [idem_key]
    after = json.dumps({k: dict(v) for k, v in state.res.items()},
                       default=str, sort_keys=True)
    assert after == before                     # запрос ничего не изменил
    # Терминальный исход убирает строку из сверки (только чтение).
    await wb.commit_image(pg, idem_key, delivery_failed=False)
    assert await wb.reserved_without_commit(pg, older_than_seconds=0) == []
    state_row = await wb.reservation_state(pg, idem_key)
    assert state_row["status"] == "committed"
    # Fail-open: нет pool (runtime-PG не привязан) → пусто/None, без исключений.
    wb.set_worker_budget_pg(None)
    assert await wb.reserved_without_commit(None, older_than_seconds=0) == []
    assert await wb.reservation_state(None, idem_key) is None


def test_send_recheck_is_the_existing_layer(monkeypatch):
    monkeypatch.setattr(mca_gates, "send_recheck_enabled", lambda: True)
    proceed = mca_intents.recheck_before_delivery(
        context=mca_intents.RecheckContext(enabled=True))
    assert proceed.proceed is True
    denied = mca_intents.recheck_before_delivery(
        context=mca_intents.RecheckContext(enabled=False))
    assert denied.proceed is False
    assert denied.reason_code == mca_intents.RECHECK_REASON_DISABLED
    # K4 OFF → подмножество: проверка не выполняется (паритет baseline).
    monkeypatch.setattr(mca_gates, "send_recheck_enabled", lambda: False)
    off = mca_intents.recheck_before_delivery(
        context=mca_intents.RecheckContext(enabled=False))
    assert off.proceed is True
    assert mca_intents.recheck_before_delivery(context=None).proceed is True


# ═══════════════════════════════════════════════════════════════════════════
# 12) Периодическая уборка (существующий vision worker) вызывает сверку
# ═══════════════════════════════════════════════════════════════════════════


class _FakeBot:
    """Минимальный транспорт: реальный путь `telegram_send.send_photo`."""

    def __init__(self, message_id=TG_SENT_ID):
        self.message_id = message_id
        self.calls: list[dict] = []

    async def send_photo(self, chat_id, photo, **kwargs):
        self.calls.append({"chat_id": int(chat_id),
                           "bytes": bytes(getattr(photo, "data", b"") or b""),
                           "kwargs": dict(kwargs)})
        return types.SimpleNamespace(message_id=self.message_id)


async def _age_produced(db, state, idem_key, *, seconds=600):
    """Состарить артефакт и резерв (сверка не трогает свежие действия)."""
    await db.write_transaction(
        lambda conn: conn.execute(
            "UPDATE mca_media_assets SET created_at = created_at - ?",
            (int(seconds),)), op_name="age_artifact")
    state.res[idem_key]["created_at"] -= datetime.timedelta(seconds=seconds)


@pytest.mark.asyncio
async def test_watchdog_maintenance_sweep_reaches_media_reconciliation(
        tmp_path, pg_env, monkeypatch):
    """Тик уборки → `_request_maintenance` → сверка AR-C4 (production seam)."""
    pg, state, _limits = pg_env
    db = await _db(tmp_path)
    provider = _fake_generate(monkeypatch)
    artifact, idem_key = await _seed_produced(db, pg)
    await _age_produced(db, state, idem_key)
    from services import mca_vision
    from services import media_readiness
    monkeypatch.setattr(media_readiness, "_RESUME_HANDLER", None)

    bot = _FakeBot()
    worker = mca_vision.VisionMediaWorker(db, bot)
    worker._store = ts.TaskJobStore(db)
    worker._request_maintenance()
    await worker.drain(timeout=15.0)

    assert len(bot.calls) == 1                    # доставка состоялась
    assert bot.calls[0]["bytes"] == ARTIFACT_BYTES
    assert provider["n"] == 0                     # платного вызова не было
    assert state.res[idem_key]["status"] == "committed"
    rows = await _receipts(db, CHAT, f"artifact:{artifact.asset_id}")
    assert len(rows) == 1 and rows[0]["tg_message_id"] == TG_SENT_ID
    store = ts.TaskJobStore(db)
    job = await store.by_coalesce_key(ts.media_delivery_key(artifact.asset_id))
    assert job["status"] == ts.JOB_COMPLETED

    # Следующий проход уборки не отправляет второй раз.
    worker._maint_at = 0.0
    worker._request_maintenance()
    await worker.drain(timeout=15.0)
    assert len(bot.calls) == 1


@pytest.mark.asyncio
async def test_watchdog_media_reconciliation_without_bot_is_inert(
        tmp_path, pg_env, monkeypatch):
    pg, state, _limits = pg_env
    db = await _db(tmp_path)
    _fake_generate(monkeypatch)
    artifact, idem_key = await _seed_produced(db, pg)
    await _age_produced(db, state, idem_key)
    from services import mca_vision
    from services import media_readiness
    monkeypatch.setattr(media_readiness, "_RESUME_HANDLER", None)

    worker = mca_vision.VisionMediaWorker(db, bot=None)
    worker._store = ts.TaskJobStore(db)
    await worker._maintenance_sweep()

    assert state.res[idem_key]["status"] == "reserved"   # деньги не тронуты
    assert await ts.TaskJobStore(db).by_coalesce_key(
        ts.media_delivery_key(artifact.asset_id)) is None
    assert not await _receipts(db, CHAT, f"artifact:{artifact.asset_id}")


# ═══════════════════════════════════════════════════════════════════════════
# 13) F1 (review r1): production-reaper (takeover_stale) → unknown outcome
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_reaper_terminal_unknown_outcome_is_delivery_unknown(
        tmp_path, pg_env, monkeypatch):
    """Захваченная попытка → репер `failed/attempts_exhausted` → unknown.

    Производственный путь: `mca_watchdog.sweep` → `takeover_stale`. Исход
    отправки НЕИЗВЕСТЕН: резерв закрывается одним commit(delivery_failed=True),
    строка получает `interrupted/delivery_unknown`, ложного `artifact_missing`
    нет, слепого повтора/платного вызова нет."""
    pg, state, _limits = pg_env
    db = await _db(tmp_path)
    provider = _fake_generate(monkeypatch)
    artifact, idem_key = await _seed_produced(db, pg)
    await _age_produced(db, state, idem_key)
    store = ts.TaskJobStore(db)
    plan = await ts.plan_media_delivery(
        db, asset_id=artifact.asset_id, chat_id=CHAT, idem_key=idem_key)
    assert plan["claimed"] is True
    # Процесс «завис» внутри отправки: attempt=1/1, heartbeat протух.
    await db.write_transaction(
        lambda conn: conn.execute(
            "UPDATE task_jobs SET heartbeat_at = ? WHERE job_id = ?",
            (int(time.time()) - 3600, plan["job_id"])), op_name="simulate_hang")

    from services import mca_vision
    from services import mca_watchdog
    from services import media_readiness
    monkeypatch.setattr(media_readiness, "_RESUME_HANDLER", None)
    bot = _FakeBot()
    worker = mca_vision.VisionMediaWorker(db, bot)
    worker._store = store
    # 1) Штатная уборка ДО репера: живую (running) попытку не трогает.
    await worker._maintenance_sweep()
    assert bot.calls == []

    # 2) Production-reaper: существующий watchdog, без recover_stale-подмены.
    result = await mca_watchdog.sweep(
        db, store, detect_progress_stall=False, track_incidents=False)
    assert plan["job_id"] in result["takeover"]["failed"]
    row = await store.get(plan["job_id"])
    assert row["status"] == ts.JOB_FAILED
    assert row["reason_code"] == "attempts_exhausted"

    # 3) Следующий проход сверки: честный unknown, без отправки.
    commits = await _commit_counter(monkeypatch)
    worker._maint_at = 0.0
    await worker._maintenance_sweep()
    assert bot.calls == []                       # слепого повтора нет
    assert provider["n"] == 0                    # перегенерации нет
    assert [c["delivery_failed"] for c in commits] == [True]   # ровно один
    assert state.res[idem_key]["status"] == "committed"
    assert state.res[idem_key]["delivery_failed"] is True
    row = await store.get(plan["job_id"])
    assert row["status"] == ts.JOB_INTERRUPTED
    assert row["reason_code"] == ts.DELIVERY_UNKNOWN_REASON
    assert row["error_code"] == ts.DELIVERY_UNKNOWN_REASON
    assert ts.has_delivery_unknown(row) is True
    assert ts.REASON_ARTIFACT_MISSING not in (
        str(row["reason_code"]), str(row["error_code"]))
    assert not await _receipts(db, CHAT, f"artifact:{artifact.asset_id}")

    # 4) Повторный проход: ни второй отправки, ни второго списания.
    worker._maint_at = 0.0
    await worker._maintenance_sweep()
    assert bot.calls == [] and len(commits) == 1
    assert (await store.get(plan["job_id"]))["reason_code"] \
        == ts.DELIVERY_UNKNOWN_REASON


# ═══════════════════════════════════════════════════════════════════════════
# 11) Провайдер не вызывается ни на одном пути сверки (0 платных вызовов)
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_reconciliation_never_calls_provider(tmp_path, pg_env,
                                                  monkeypatch):
    pg, state, _limits = pg_env
    db = await _db(tmp_path)
    provider = _fake_generate(monkeypatch)
    artifact, idem_key = await _seed_produced(db, pg)
    sends: list[dict] = []
    await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now(), send=_sender(sends))
    assert len(sends) == 1
    # Отодвинуть уже закрытую пару, чтобы следующая связка была однозначной.
    await _age_produced(db, state, idem_key, seconds=3600)
    # Артефакт с потерянными байтами (файл удалён): честный `artifact_missing`,
    # без доставки и без платного вызова.
    lost, lost_key = await _seed_produced(
        db, pg, message_id=502, content=b"\x89PNG\r\n\x1a\nLOST")
    (ig.artifact_dir() / lost.filename).unlink()
    commits = await _commit_counter(monkeypatch)
    await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now(), send=_sender(sends))
    assert provider["n"] == 0                    # провайдер не вызывался
    store = ts.TaskJobStore(db)
    lost_job = await store.by_coalesce_key(
        ts.media_delivery_key(lost.asset_id))
    assert lost_job["status"] == ts.JOB_FAILED
    assert lost_job["reason_code"] == ts.REASON_ARTIFACT_MISSING
    assert state.res[lost_key]["status"] == "committed"
    assert state.res[lost_key]["delivery_failed"] is True
    assert [c["delivery_failed"] for c in commits] == [True]
    # Настоящий «байтов нет» остаётся `failed/artifact_missing` (F1-ветка не
    # подменяет его на delivery_unknown) и не повторяется.
    await ts.reconcile_media_deliveries(
        db, bot=object(), pg=pg, now=_now() + 1, send=_sender(sends))
    lost_job = await store.by_coalesce_key(
        ts.media_delivery_key(lost.asset_id))
    assert lost_job["status"] == ts.JOB_FAILED
    assert lost_job["reason_code"] == ts.REASON_ARTIFACT_MISSING
    assert len(commits) == 1
    assert len(sends) == 1
