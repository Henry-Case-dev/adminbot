"""R04-04 QRNG matrix: controlled provider responses, pools, checks, DTO.

Проверяет 10 строк обязательной матрицы R04-04.4 на управляемых ответах
адаптеров (без реальной сети/IBM/ANU/LfDR):
  1 IBM stock -> IBM; другие пулы не тронуты
  2 IBM fail -> ANU с причиной перехода
  3 IBM+ANU fail -> LfDR с правильным именем
  4 явный пустой резерв + локальный откат -> локально, чужие пулы целы
  5 все недоступны, откат выключен -> deferred/пропуск без скрытого PRNG
  6 явный локальный режим -> локально, без ложной аварии IBM
  7 нет/старое событие -> отдельная дата последнего события, без свежести
  8 восстановление источника -> приоритетный источник снова первый
  9 LfDR check: ошибка/таймаут/пустое тело/повреждённый/валидно, запас цел
 10 сохранение/повторное открытие/reset к наследованию, права/секреты
"""
import asyncio
import json
import time
import types

import pytest

from services import mca_random_source as mrs
from services.database import DatabaseService

ORDER = mrs.SETTING_FALLBACK_ORDER
PRIMARY = mrs.SETTING_PRIMARY_PROVIDER
FB = mrs.SETTING_PROVIDER_FALLBACK_ENABLED


class FakeClock:
    def __init__(self, start=1000.0):
        self.now = float(start)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += float(seconds)


async def fresh_db(path):
    db = DatabaseService(str(path))
    await db.initialize()
    return db


@pytest.fixture
def mem(monkeypatch):
    values = {}

    async def fake(key, chat_id, default):
        return values.get(key, default)

    monkeypatch.setattr(mrs, "_read_memory_setting", fake)
    return values


@pytest.fixture
def cfg(monkeypatch):
    values = {}

    def fake(key, default):
        return values.get(key, default)

    monkeypatch.setattr(mrs, "_hot_setting", fake)
    return values


async def insert(db, provider, values, *, fp=None, created_at=None):
    return await mrs.RandomStore(db).insert_batch(
        mrs.AnuBatch(values=list(values), data_type="uint16",
                     length=len(values), provider=provider),
        config_fingerprint=fp, created_at=created_at)


def make_service(db, cfg, *, clock=None, auto_refill=False):
    svc = mrs.RandomSourceService(db, auto_refill=auto_refill,
                                  clock=clock or FakeClock())
    return svc


def ibm_ready(cfg):
    cfg[mrs.SETTING_IBM_KEY] = "ibm-test-key-0123456789abcdef"
    cfg[mrs.SETTING_IBM_CRN] = (
        "crn:v1:bluemix:public:quantum-computing:us-east:a/x:y::")


def anu_ready(cfg, key="anu-test-key"):
    cfg[mrs.SETTING_KEY] = key
    return mrs.key_fingerprint(key)


# ── 1. IBM доступен, запас пригоден ────────────────────────────────────────
@pytest.mark.asyncio
async def test_matrix1_ibm_available_consumes_only_ibm(tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "m1.db")
    try:
        ibm_ready(cfg)
        anu_fp = anu_ready(cfg)
        cfg[ORDER] = ["anu", "lfdr"]
        await insert(db, mrs.PROVIDER_ID_IBM, [1, 2, 3],
                     fp=cfg[mrs.SETTING_IBM_KEY] and mrs.key_fingerprint(
                         "|".join((cfg[mrs.SETTING_IBM_KEY],
                                   cfg[mrs.SETTING_IBM_CRN],
                                   mrs.IBM_INSTANCE_DEFAULT,
                                   mrs.IBM_REGION_DEFAULT,
                                   mrs.IBM_CHANNEL))))
        await insert(db, mrs.PROVIDER_ID_ANU, [4, 5, 6], fp=anu_fp)
        await insert(db, mrs.PROVIDER_ID_LFDR, [7, 8, 9])
        svc = make_service(db, cfg)
        draw = await svc.draw_index(3, chat_id=1, purpose="p")
        assert draw.source == "quantum"
        assert draw.provider_id == mrs.PROVIDER_ID_IBM
        assert draw.fallback_reason is None
        snap = await svc.status_snapshot(1)
        assert snap["provider_reserve"][mrs.PROVIDER_ID_IBM] == 2
        assert snap["provider_reserve"][mrs.PROVIDER_ID_ANU] == 3
        assert snap["provider_reserve"][mrs.PROVIDER_ID_LFDR] == 3
        assert snap["effective_provider"] == mrs.PROVIDER_ID_IBM
    finally:
        await db.close()


# ── 2. IBM отказал, резерв ANU → LfDR, ANU пригоден ────────────────────────
@pytest.mark.asyncio
async def test_matrix2_ibm_failure_falls_to_anu_with_reason(tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "m2.db")
    try:
        ibm_ready(cfg)
        anu_fp = anu_ready(cfg)
        cfg[ORDER] = ["anu", "lfdr"]
        await insert(db, mrs.PROVIDER_ID_ANU, [4, 5, 6], fp=anu_fp)
        await insert(db, mrs.PROVIDER_ID_LFDR, [7, 8, 9])
        svc = make_service(db, cfg)
        svc._note_ibm_failure("invalid_instance", stage="instance",
                              reason="account has no access to instance")
        draw = await svc.draw_index(2, chat_id=1, purpose="p")
        assert draw.source == "quantum"
        assert draw.provider_id == mrs.PROVIDER_ID_ANU
        assert draw.fallback_reason == "invalid_instance"
        rows = await svc.recent_draws(limit=5)
        assert rows[-1]["provider"] == "anu"
        assert rows[-1]["fallback_reason"] == "invalid_instance"
        snap = await svc.status_snapshot(1)
        assert snap["provider_reserve"][mrs.PROVIDER_ID_IBM] == 0
        assert snap["provider_reserve"][mrs.PROVIDER_ID_ANU] == 2
        assert snap["provider_reserve"][mrs.PROVIDER_ID_LFDR] == 3
        assert snap["effective_provider"] == mrs.PROVIDER_ID_ANU
        assert snap["fallback_reason"] == "invalid_instance"
        assert snap["fallback_provider"] == mrs.PROVIDER_ID_IBM
        assert snap["blocker"] == "invalid_instance"
        assert snap["forecast"]["skipped"] == [
            {"provider": "ibm_quantum", "reason": "invalid_instance"}]
        from services.status_service import StatusService
        orig = mrs.get_service
        mrs.get_service = lambda db=None: svc
        try:
            block = await StatusService().random_source_snapshot(
                chat_id=1, chat_scope_allowed=True)
        finally:
            mrs.get_service = orig
        assert block["blocker"] == "invalid_instance"
        assert block["skip_reasons"] == [
            {"provider": "ibm_quantum", "reason": "invalid_instance"}]
    finally:
        await db.close()


# ── 3. IBM и ANU недоступны, LfDR пригоден ────────────────────────────────
@pytest.mark.asyncio
async def test_matrix3_falls_to_lfdr_and_names_it(tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "m3.db")
    try:
        ibm_ready(cfg)
        # ANU key есть, запаса нет; IBM с ошибкой; LfDR с запасом.
        cfg[mrs.SETTING_KEY] = "anu-test-key"
        cfg[ORDER] = ["anu", "lfdr"]
        await insert(db, mrs.PROVIDER_ID_LFDR, [7, 8, 9])
        svc = make_service(db, cfg)
        svc._note_ibm_failure("invalid_instance", stage="instance")
        draw = await svc.draw_index(2, chat_id=1, purpose="p")
        assert draw.source == "quantum"
        assert draw.provider_id == mrs.PROVIDER_ID_LFDR
        assert draw.fallback_reason == "invalid_instance"
        snap = await svc.status_snapshot(1)
        by_id = {p["id"]: p for p in snap["providers"]}
        assert by_id[mrs.PROVIDER_ID_LFDR]["title"] == "LfDR QRNG"
        assert snap["effective_provider"] == mrs.PROVIDER_ID_LFDR
        assert snap["provider"] == mrs.PROVIDER_ID_LFDR
        assert snap["entropy_class"] == mrs.ENTROPY_CLASS_HARDWARE
    finally:
        await db.close()


# ── 4. Явный OFF авторезерва: только основной, чужие пулы целы ─────────────
# R05B §3.2/§4: прежний сценарий «сохранённый [] = только основной» перенесён
# на явный `random.fallback_enabled=false`; пустой сохранённый список при
# включённом резерве теперь означает автоматический порядок (Q1).
@pytest.mark.asyncio
async def test_matrix4_explicit_fallback_off_uses_local_without_other_pools(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "m4.db")
    try:
        ibm_ready(cfg)
        anu_fp = anu_ready(cfg)
        cfg[FB] = False
        cfg[ORDER] = ["anu", "lfdr"]
        mem[mrs.SETTING_FALLBACK] = True
        await insert(db, mrs.PROVIDER_ID_ANU, [4, 5, 6], fp=anu_fp)
        await insert(db, mrs.PROVIDER_ID_LFDR, [7, 8, 9])
        svc = make_service(db, cfg)
        svc._note_ibm_failure("invalid_instance", stage="instance")
        draw = await svc.draw_index(2, chat_id=1, purpose="p")
        assert draw.source == "pseudorandom"
        assert draw.provider == mrs.PROVIDER_PRNG
        assert draw.fallback_reason == "invalid_instance"
        snap = await svc.status_snapshot(1)
        assert snap["selected_source"] == "quantum"
        assert snap["effective_source"] == "pseudorandom"
        assert snap["effective_order"] == [mrs.PROVIDER_ID_IBM]
        assert snap["fallback_order_mode"] == "primary_only"
        # Сохранённый ручной порядок не потерян при OFF.
        assert snap["fallback_order_raw"] == ["anu", "lfdr"]
        assert snap["fallback_order_state"] == "set"
        assert snap["provider_reserve"][mrs.PROVIDER_ID_ANU] == 3
        assert snap["provider_reserve"][mrs.PROVIDER_ID_LFDR] == 3
        assert snap["provider_reserve"][mrs.PROVIDER_ID_IBM] == 0
    finally:
        await db.close()


# ── 5. Все разрешённые недоступны, откат выключен ─────────────────────────
@pytest.mark.asyncio
async def test_matrix5_all_unavailable_local_fallback_off_defers(tmp_path,
                                                                  cfg, mem):
    db = await fresh_db(tmp_path / "m5.db")
    try:
        ibm_ready(cfg)
        anu_fp = anu_ready(cfg)
        cfg[ORDER] = ["anu"]
        mem[mrs.SETTING_FALLBACK] = False
        await insert(db, mrs.PROVIDER_ID_LFDR, [7, 8, 9])
        await insert(db, mrs.PROVIDER_ID_ANU, [4, 5, 6], fp=anu_fp)
        svc = make_service(db, cfg)
        # У ANU пустой запас своего fingerprint
        await db.db.execute(
            "UPDATE mca_random_batches SET reserved_upto = length "
            "WHERE provider = ?", (mrs.PROVIDER_ID_ANU,))
        await db.db.commit()
        svc._note_ibm_failure("permission_denied", stage="permission")
        draw = await svc.draw_index(2, chat_id=1, purpose="p")
        assert draw.deferred is True
        assert draw.index is None
        assert draw.reason in ("permission_denied", "reserve_empty")
        assert await svc.recent_draws(limit=5) == []
        snap = await svc.status_snapshot(1)
        assert snap["effective_source"] == "deferred"
        assert snap["provider_reserve"][mrs.PROVIDER_ID_LFDR] == 3
    finally:
        await db.close()


# ── 6. Явно выбран локальный режим ─────────────────────────────────────────
@pytest.mark.asyncio
async def test_matrix6_explicit_local_mode_no_ibm_alarm(tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "m6.db")
    try:
        ibm_ready(cfg)
        mem[mrs.SETTING_SOURCE] = "pseudorandom"
        svc = make_service(db, cfg)
        svc._note_ibm_failure("invalid_instance", stage="instance")
        snap = await svc.status_snapshot(1)
        assert snap["selected_source"] == "pseudorandom"
        assert snap["effective_source"] == "pseudorandom"
        assert snap["fallback_reason"] is None
        assert snap["prng_active"] is False
        draw = await svc.draw_index(3, chat_id=1, purpose="p")
        assert draw.source == "pseudorandom"
        assert draw.fallback_reason is None
        rows = await svc.recent_draws(limit=5)
        assert rows and rows[-1]["fallback_reason"] is None
    finally:
        await db.close()


# ── 7. Нет событий / старое событие ────────────────────────────────────────
@pytest.mark.asyncio
async def test_matrix7_no_fresh_confirmation_and_separate_last_event(
        tmp_path, cfg, mem, monkeypatch):
    db = await fresh_db(tmp_path / "m7.db")
    try:
        anu_fp = anu_ready(cfg)
        cfg[PRIMARY] = "anu"
        cfg[ORDER] = []
        svc = make_service(db, cfg)
        # Нет событий использования, но есть старое пополнение.
        await insert(db, mrs.PROVIDER_ID_ANU, [1, 2, 3], fp=anu_fp,
                     created_at=1_700_000_000)
        snap = await svc.status_snapshot(1)
        assert snap["last_batch"]["created_at"] == 1_700_000_000
        assert await svc.last_use(chat_id=None) is None
        # Старое событие использования — отдельная дата, не «сейчас».
        draw = await svc.draw_index(2, chat_id=1, purpose="old")
        assert draw.source == "quantum"
        last_use = await svc.last_use(chat_id=None)
        assert last_use["created_at"] >= 1_700_000_000
        assert last_use["provider_id"] == "anu"

        from services.status_service import StatusService
        fake = svc

        orig = mrs.get_service
        monkeypatch.setattr(mrs, "get_service", lambda db=None: fake)
        block = await StatusService().random_source_snapshot(
            chat_id=None, is_global_admin=True)
        assert block["last_use"]["provider_id"] == "anu"
        assert block["last_event_at"] is not None
        assert block["last_event_kind"] in ("use", "refill", "check")
        # Без прав глобального админа last_use не раскрывается.
        block_limited = await StatusService().random_source_snapshot(
            chat_id=None, is_global_admin=False)
        assert block_limited["last_use"] is None
        assert orig is not None
    finally:
        await db.close()


# ── 8. Источник восстановился ──────────────────────────────────────────────
@pytest.mark.asyncio
async def test_matrix8_recovered_source_returns_to_priority(tmp_path, cfg,
                                                             mem):
    db = await fresh_db(tmp_path / "m8.db")
    try:
        ibm_ready(cfg)
        anu_fp = anu_ready(cfg)
        cfg[ORDER] = ["anu", "lfdr"]
        ibm_fp = mrs.key_fingerprint("|".join((
            cfg[mrs.SETTING_IBM_KEY], cfg[mrs.SETTING_IBM_CRN],
            mrs.IBM_INSTANCE_DEFAULT, mrs.IBM_REGION_DEFAULT,
            mrs.IBM_CHANNEL)))
        await insert(db, mrs.PROVIDER_ID_ANU, [4, 5, 6], fp=anu_fp)
        svc = make_service(db, cfg)
        svc._note_ibm_failure("invalid_instance", stage="instance")
        # Пока IBM недоступен и без запаса — используется ANU.
        first = await svc.draw_index(2, chat_id=1, purpose="p")
        assert first.provider_id == mrs.PROVIDER_ID_ANU
        assert first.fallback_reason == "invalid_instance"
        # Проверка доступа восстановила IBM + новая партия -> снова IBM.
        svc._note_ibm_success(job={"backend": "ibm_hw",
                                   "state": "access_checked"})
        await insert(db, mrs.PROVIDER_ID_IBM, [1, 2, 3], fp=ibm_fp)
        second = await svc.draw_index(2, chat_id=1, purpose="p")
        assert second.source == "quantum"
        assert second.provider_id == mrs.PROVIDER_ID_IBM
        assert second.fallback_reason is None
        snap = await svc.status_snapshot(1)
        assert snap["effective_provider"] == mrs.PROVIDER_ID_IBM
        assert snap["provider_reserve"][mrs.PROVIDER_ID_ANU] == 2
    finally:
        await db.close()


# ── 9. LfDR check: ошибка/таймаут/пустое/повреждён/валидно + singleflight ──
def _lfdr_http(responses, calls):
    async def http_get(url, headers, params, timeout):
        calls.append({"url": url, "headers": headers, "params": params})
        item = responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        if callable(item):
            return await item()
        status, hdrs, text = item
        return mrs._HttpResponse(status=status, headers=hdrs, text=text)

    return http_get


@pytest.mark.asyncio
async def test_matrix9_lfdr_check_results_and_no_reserve_change(tmp_path,
                                                                cfg, mem):
    db = await fresh_db(tmp_path / "m9.db")
    try:
        clock = FakeClock()
        calls = []

        async def slow_ok():
            await asyncio.sleep(0.05)
            return mrs._HttpResponse(
                200, {}, json.dumps({"length": 1, "qrn": "5e"}))

        responses = [
            (500, {}, '{"error": "boom"}'),
            asyncio.TimeoutError(),
            (200, {}, ""),
            (200, {}, '{"length": 1, "qrn": "zz"}'),
            slow_ok,
        ]
        client = mrs.LfdrClient(
            http_get=_lfdr_http(responses, calls), min_interval=0.0,
            circuit_fails=10, circuit_cooldown=1.0, clock=clock)
        svc = mrs.RandomSourceService(db, auto_refill=False, clock=clock)
        svc.set_lfdr_client(client)
        await insert(db, mrs.PROVIDER_ID_LFDR, [1, 2, 3])
        before_reserve = await svc.provider_reserve()
        cur_b = await db.db.execute(
            "SELECT COUNT(*), COALESCE(SUM(length),0) FROM mca_random_batches")
        before_batches = await cur_b.fetchone()
        cur_d = await db.db.execute(
            "SELECT COUNT(*) FROM mca_random_draws")
        before_draws = await cur_d.fetchone()

        blockers = []
        for _ in range(4):
            res = await svc.lfdr_check_connection()
            assert res["healthy"] is False
            blockers.append(res["blocker"])
            clock.advance(20.0)     # сброс min_interval/backoff/cooldown
        assert blockers == ["provider_unavailable", "timeout",
                            "validation_failed", "validation_failed"]
        clock.advance(20.0)
        ok = await svc.lfdr_check_connection()
        assert ok["healthy"] is True
        assert ok["length"] == 1
        assert ok["deposited"] is False
        assert ok["persisted"] is True
        assert ok["requires_key"] is False
        # Диагностика не зачислила партию/расход/refill.
        assert await svc.provider_reserve() == before_reserve
        cur_b2 = await db.db.execute(
            "SELECT COUNT(*), COALESCE(SUM(length),0) FROM mca_random_batches")
        after_batches = await cur_b2.fetchone()
        cur_d2 = await db.db.execute(
            "SELECT COUNT(*) FROM mca_random_draws")
        after_draws = await cur_d2.fetchone()
        assert tuple(after_batches) == tuple(before_batches)
        assert tuple(after_draws) == tuple(before_draws)
        snap = await svc.status_snapshot(1)
        lfdr = [p for p in snap["providers"] if p["id"] == "lfdr"][0]
        assert lfdr["last_check"]["healthy"] is True
        assert lfdr["last_check_at"] is not None
        assert lfdr["last_refill_at"] is not None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_matrix9_lfdr_check_singleflight_and_cooldown(tmp_path, cfg,
                                                             mem):
    db = await fresh_db(tmp_path / "m9c.db")
    try:
        calls = []
        started = asyncio.Event()

        async def slow():
            started.set()
            await asyncio.sleep(0.05)
            return mrs._HttpResponse(
                200, {}, json.dumps({"length": 1, "qrn": "7f"}))

        client = mrs.LfdrClient(
            http_get=_lfdr_http([slow, slow], calls), min_interval=0.0,
            circuit_fails=10, circuit_cooldown=1.0, clock=FakeClock())
        svc = mrs.RandomSourceService(db, auto_refill=False, clock=FakeClock())
        svc.set_lfdr_client(client)
        first, second = await asyncio.gather(
            svc.lfdr_check_connection(), svc.lfdr_check_connection())
        assert first["healthy"] is True and second["healthy"] is True
        assert len(calls) == 1, "singleflight: один запрос на параллельные клики"
        third = await svc.lfdr_check_connection()
        assert third["cooldown"] is True
        assert third["retry_after_seconds"] >= 1
        assert len(calls) == 1
    finally:
        await db.close()


# ── IBM: классификация доступа, singleflight и черновик не меняет сохранённое
class _FakeIbm:
    def __init__(self, result=None, delay=0.0):
        self.calls = []
        self.result = result or {}
        self.delay = delay

    async def check_access(self, **kwargs):
        self.calls.append(dict(kwargs))
        if self.delay:
            await asyncio.sleep(self.delay)
        return dict(self.result)

    def status(self):
        return {"fails": 0, "circuit_open_until": 0.0}


@pytest.mark.asyncio
async def test_ibm_check_draft_isolated_singleflight_and_access_code(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "ibmcheck.db")
    try:
        ibm_ready(cfg)
        fake = _FakeIbm(result={
            "provider": "ibm_quantum", "healthy": True, "blocker": None,
            "stage": None, "reason": "", "checked_at": int(time.time()),
            "selected_backend": "ibm_hw", "plan": "Open", "usage": {},
            "instance": "open-instance", "region": "us-east",
        }, delay=0.03)
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        svc.set_ibm_client(fake)
        # Черновой ключ не меняет сохранённый health/config.
        draft = await svc.ibm_check_access(draft_key="draft-key-other")
        assert draft["persisted"] is False
        assert draft["deposited"] is False
        assert svc._ibm_health.get("last_error") is None
        assert svc._ibm_health.get("state") == "unverified"
        # Сохранённый ключ: singleflight + cooldown + запись проверки.
        a, b = await asyncio.gather(svc.ibm_check_access(),
                                    svc.ibm_check_access())
        assert a["healthy"] is True and b["healthy"] is True
        # 1 draft + 1 coalesced saved (оба вызова saved один HTTP)
        assert len(fake.calls) == 2
        assert a["persisted"] is True
        again = await svc.ibm_check_access()
        assert again["cooldown"] is True
        assert len(fake.calls) == 2
        # Классификация формулировки IBM «account ... does not have access»
        code = mrs._ibm_error_code(RuntimeError(
            "The given API token is associated with an account that does not "
            "have access to the instance ***."))
        assert code == "permission_denied"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_stale_ibm_error_not_current_after_config_change(tmp_path,
                                                               cfg, mem):
    db = await fresh_db(tmp_path / "stale.db")
    try:
        ibm_ready(cfg)
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        svc._note_ibm_failure("invalid_instance", stage="instance",
                              reason="old config error")
        assert svc._ibm_state() == "degraded"
        # Меняем конфигурацию: старая ошибка не текущее состояние.
        cfg[mrs.SETTING_IBM_KEY] = "new-ibm-key-0123456789abcdef"
        assert svc._ibm_state() == "unverified"
        assert svc._ibm_blocker() == "provider_unavailable"
        snap = await svc.status_snapshot(1)
        ibm = [p for p in snap["providers"] if p["id"] == "ibm_quantum"][0]
        assert ibm["last_error"] is None
        assert ibm["last_reason"] is None
        # Сохранённая в state причина IBM-класса не приписывается ANU.
        await svc._store.write_state(last_fallback_reason="invalid_instance",
                                     key_fingerprint=mrs.key_fingerprint(
                                         "old-anu-key"))
        snap2 = await svc.status_snapshot(1)
        assert snap2["last_fallback_reason"] is None
    finally:
        await db.close()


# ── LfDR check state coherence + reload ─────────────────────────────────────
@pytest.mark.asyncio
async def test_lfdr_check_state_coherent_after_reload_and_failure(tmp_path):
    from services import mca_events
    db = await fresh_db(tmp_path / "lfdr_state.db")
    orig_hot, orig_mem = mrs._hot_setting, mrs._read_memory_setting
    cfg, mem = {}, {}
    mrs._hot_setting = lambda key, default: cfg.get(key, default)

    async def _mem(key, chat_id, default):
        return mem.get(key, default)

    mrs._read_memory_setting = _mem
    try:
        clock = FakeClock()
        calls = []

        async def ok():
            calls.append("ok")
            return mrs._HttpResponse(
                200, {}, json.dumps({"length": 1, "qrn": "5e"}))

        async def fail():
            calls.append("fail")
            return mrs._HttpResponse(500, {}, '{"error":"boom"}')

        client = mrs.LfdrClient(
            http_get=_lfdr_http([ok, fail], calls), min_interval=0.0,
            circuit_fails=10, circuit_cooldown=1.0, clock=clock)
        svc = mrs.RandomSourceService(db, auto_refill=False, clock=clock)
        svc.set_lfdr_client(client)
        await insert(db, mrs.PROVIDER_ID_LFDR, [1, 2, 3])
        res = await svc.lfdr_check_connection()
        assert res["healthy"] is True
        snap = await svc.status_snapshot(1)
        lfdr = [p for p in snap["providers"] if p["id"] == "lfdr"][0]
        assert lfdr["state"] == "active"
        assert lfdr["last_check"]["healthy"] is True
        assert lfdr["last_check"]["config_fp"] == "lfdr-public-v1"
        await mca_events.flush_events(db)
        # «Перезапуск» процесса: новый сервис, без in-memory health; durable
        # свежая проверка даёт то же согласованное состояние.
        svc2 = mrs.RandomSourceService(db, auto_refill=False, clock=clock)
        snap2 = await svc2.status_snapshot(1)
        lfdr2 = [p for p in snap2["providers"] if p["id"] == "lfdr"][0]
        assert lfdr2["state"] == "active"
        assert lfdr2["last_check"]["healthy"] is True
        assert lfdr2["last_check_at"] is not None
        # Ошибка проверки после cooldown -> degraded, причина сохранена.
        clock.advance(20.0)
        bad = await svc.lfdr_check_connection()
        assert bad["healthy"] is False
        assert bad["blocker"] == "provider_unavailable"
        snap3 = await svc.status_snapshot(1)
        lfdr3 = [p for p in snap3["providers"] if p["id"] == "lfdr"][0]
        assert lfdr3["state"] == "degraded"
        assert lfdr3["last_error"] == "provider_unavailable"
        assert lfdr3["last_check"]["healthy"] is False
        assert lfdr3["last_check"]["blocker"] == "provider_unavailable"
        await mca_events.flush_events(db)
        svc3 = mrs.RandomSourceService(db, auto_refill=False, clock=clock)
        snap4 = await svc3.status_snapshot(1)
        lfdr4 = [p for p in snap4["providers"] if p["id"] == "lfdr"][0]
        assert lfdr4["state"] == "degraded"
        assert lfdr4["last_check"]["healthy"] is False
    finally:
        mrs._hot_setting, mrs._read_memory_setting = orig_hot, orig_mem
        await db.close()


@pytest.mark.asyncio
async def test_lfdr_check_summary_projection_immediate_and_pool_invariant(
        tmp_path, cfg, mem, monkeypatch):
    """Cold-start summary must expose coherent LfDR check state immediately,
    without waiting for full /api/status; pools/deposits stay untouched."""
    from services.status_service import StatusService
    db = await fresh_db(tmp_path / "lfdr_summary.db")
    try:
        clock = FakeClock()
        svc = mrs.RandomSourceService(db, auto_refill=False, clock=clock)
        await insert(db, mrs.PROVIDER_ID_LFDR, [1, 2, 3])
        calls = []
        responses = [
            (200, {}, json.dumps({"length": 1, "qrn": "5e"})),
            (500, {}, '{"error":"boom"}'),
        ]
        svc.set_lfdr_client(mrs.LfdrClient(
            http_get=_lfdr_http(responses, calls), min_interval=0.0,
            circuit_fails=10, circuit_cooldown=1.0, clock=clock))
        orig = mrs.get_service
        mrs.get_service = lambda db=None: svc
        try:
            before = await svc.status_snapshot(1)
            st = StatusService()
            st.llm_registry = lambda: []

            async def boom(*a, **k):
                raise AssertionError("heavy path must not run in summary")

            st._quantum_snapshot = boom
            st.experience_snapshot = boom
            st.intent_snapshot = boom
            st.permsoc_telemetry = boom

            res = await svc.lfdr_check_connection()
            assert res["healthy"] is True and res["deposited"] is False
            out = await st.build_snapshot(None, quick=True,
                                          include_random=True,
                                          chat_scope_allowed=True)
            assert out["quantum"] is None and out["experience"] is None
            rnd = out["random"]
            lfdr = [p for p in rnd["providers"] if p["id"] == "lfdr"][0]
            assert lfdr["state"] == "active"
            assert lfdr["last_check"]["healthy"] is True
            assert lfdr["last_check_at"] is not None
            assert rnd["lfdr_state"] == "active"
            assert rnd["provider_reserve"] == before["provider_reserve"]
            assert rnd["reserve_remaining"] == before["reserve_remaining"]
            assert rnd["draws"] == before["draws"]
            last_batch = await svc.status_snapshot(1)
            assert last_batch["last_batch"] == before["last_batch"]

            clock.advance(20.0)
            bad = await svc.lfdr_check_connection()
            assert bad["healthy"] is False
            assert bad["blocker"] == "provider_unavailable"
            out2 = await st.build_snapshot(None, quick=True,
                                           include_random=True,
                                           chat_scope_allowed=True)
            rnd2 = out2["random"]
            lfdr2 = [p for p in rnd2["providers"] if p["id"] == "lfdr"][0]
            assert lfdr2["state"] == "degraded"
            assert lfdr2["last_check"]["healthy"] is False
            assert lfdr2["last_error"] == "provider_unavailable"
            assert rnd2["lfdr_state"] == "degraded"
            assert rnd2["provider_reserve"] == before["provider_reserve"]
            assert rnd2["reserve_remaining"] == before["reserve_remaining"]
            assert rnd2["draws"] == before["draws"]
            after = await svc.status_snapshot(1)
            assert after["last_batch"] == before["last_batch"]
        finally:
            mrs.get_service = orig
    finally:
        await db.close()


# ── Multi-skip chain ANU(empty) -> IBM(invalid) -> LfDR ────────────────────
@pytest.mark.asyncio
async def test_multi_skip_transition_reasons_ordered(tmp_path, cfg, mem,
                                                       monkeypatch):
    db = await fresh_db(tmp_path / "multiskip.db")
    try:
        ibm_ready(cfg)
        anu_fp = anu_ready(cfg)
        cfg[PRIMARY] = "anu"
        cfg[ORDER] = ["ibm_quantum", "lfdr"]
        # ANU пуст (партия есть, но весь запас израсходован).
        anu_batch = await insert(db, mrs.PROVIDER_ID_ANU, [4, 5, 6],
                                 fp=anu_fp)
        await db.db.execute(
            "UPDATE mca_random_batches SET reserved_upto = length "
            "WHERE batch_id = ?", (anu_batch,))
        await db.db.commit()
        await insert(db, mrs.PROVIDER_ID_LFDR, [7, 8, 9])
        svc = make_service(db, cfg)
        svc._note_ibm_failure("invalid_instance", stage="instance")
        snap = await svc.status_snapshot(1)
        assert snap["effective_provider"] == mrs.PROVIDER_ID_LFDR
        assert snap["skip_reasons"] == [
            {"provider": "anu", "reason": "reserve_empty"},
            {"provider": "ibm_quantum", "reason": "invalid_instance"},
        ]
        assert snap["forecast"]["skipped"] == snap["skip_reasons"]
        assert snap["fallback_reason"] == "reserve_empty"
        assert snap["fallback_provider"] == "anu"
        draw = await svc.draw_index(2, chat_id=1, purpose="p")
        assert draw.provider_id == mrs.PROVIDER_ID_LFDR
        assert draw.fallback_reason == "reserve_empty"
        from services.status_service import StatusService
        orig = mrs.get_service
        mrs.get_service = lambda db=None: svc
        try:
            block = await StatusService().random_source_snapshot(
                chat_id=1, chat_scope_allowed=True)
        finally:
            mrs.get_service = orig
        assert block["skip_reasons"] == snap["skip_reasons"]
        assert block["blocker"] == "reserve_empty"
        assert block["fallback_provider"] == "anu"
    finally:
        await db.close()


# ── Durable check bound to config fingerprint; stale check filtered ─────────
@pytest.mark.asyncio
async def test_ibm_check_fingerprint_bound_and_stale_filtered(tmp_path, cfg,
                                                               mem):
    from services import mca_events
    db = await fresh_db(tmp_path / "fpcheck.db")
    try:
        ibm_ready(cfg)
        result = {
            "provider": "ibm_quantum", "healthy": True, "blocker": None,
            "stage": None, "reason": "", "checked_at": int(time.time()),
            "selected_backend": "ibm_hw", "plan": "Open", "usage": {},
            "instance": "open-instance", "region": "us-east",
        }
        fake = _FakeIbm(result)
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        svc.set_ibm_client(fake)
        checked = await svc.ibm_check_access()
        assert checked["healthy"] is True and checked["persisted"] is True
        old_fp = svc._ibm_config_fingerprint()
        await mca_events.flush_events(db)
        # Новый сервис (рестарт) при той же конфигурации видит свежую проверку.
        svc2 = mrs.RandomSourceService(db, auto_refill=False,
                                       clock=FakeClock())
        snap_same = await svc2.status_snapshot(1)
        ibm_same = [p for p in snap_same["providers"]
                    if p["id"] == "ibm_quantum"][0]
        assert ibm_same["last_check"]["healthy"] is True
        assert ibm_same["last_check"]["config_fp"] == old_fp
        assert ibm_same["state"] == "active"
        # Черновик key/CRN: persisted=false, сохранённую проверку не перетирает.
        draft = await svc2.ibm_check_access(
            draft_key="draft-other-0123456789abcdef")
        assert draft["persisted"] is False
        await mca_events.flush_events(db)
        snap_after_draft = await svc2.status_snapshot(1)
        ibm_draft = [p for p in snap_after_draft["providers"]
                     if p["id"] == "ibm_quantum"][0]
        assert ibm_draft["last_check"]["healthy"] is True
        assert ibm_draft["last_check"]["config_fp"] == old_fp
        # Меняем сохранённый ключ: старая проверка больше не текущая,
        # но историческое событие остаётся в mca_events.
        cfg[mrs.SETTING_IBM_KEY] = "new-ibm-key-0123456789abcdef"
        snap_changed = await svc2.status_snapshot(1)
        ibm_changed = [p for p in snap_changed["providers"]
                       if p["id"] == "ibm_quantum"][0]
        assert ibm_changed["last_check"] is None
        assert ibm_changed["last_check_at"] is None
        assert ibm_changed["state"] == "unverified"
        cur = await db.db.execute(
            "SELECT COUNT(*) FROM mca_events WHERE event_name = 'random_check' "
            "AND provider = 'ibm_quantum'")
        row = await cur.fetchone()
        assert int(row[0]) >= 2     # persisted check + draft check history
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_last_check_events_query_uses_component_index(tmp_path):
    """R04-04 live 2.58.372: случайные check-события редки; запрос обязан
    идти по существующему индексу (chat_id, component), а не сканировать
    весь mca_events по idx_ts."""
    db = await fresh_db(tmp_path / "check_plan.db")
    try:
        cur = await db.db.execute(
            "EXPLAIN QUERY PLAN SELECT ts, provider, event_name, outcome, "
            "reason_code, stage, entity_ids FROM mca_events "
            "WHERE chat_id IS NULL AND component = 'random' "
            "AND event_name = 'random_check' "
            "ORDER BY ts DESC, id DESC LIMIT 40")
        rows = await cur.fetchall()
        plan = " ".join(str(tuple(r)) for r in rows)
        assert "idx_mca_events_chat_component" in plan, plan
        assert "SCAN mca_events USING INDEX idx_mca_events_ts" not in plan
        # Реальный durable check читается тем же путём (компонент random,
        # chat_id NULL) и не зависит от полного сканирования.
        from services import mca_events
        mca_events.emit_mca_event(
            "random_check", outcome="success", level="INFO", component="random",
            provider="lfdr", stage="access",
            entity_ids={"healthy": True, "persisted": True,
                        "deposited": False, "length": 1,
                        "latency_ms": 5, "reason": None,
                        "config_fp": "lfdr-public-v1"})
        await mca_events.flush_events(db)
        events = await mrs.RandomStore(db).last_check_events()
        assert events["lfdr"]["healthy"] is True
        assert events["lfdr"]["latency_ms"] == 5
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_r05b_invalid_primary_with_fallback_off_reports_primary_only(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "n1.db")
    try:
        ibm_ready(cfg)
        cfg[mrs.SETTING_PRIMARY_PROVIDER] = "lizaonair"
        cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = False
        cfg[ORDER] = ["anu", "lfdr"]
        svc = make_service(db, cfg)
        res = await svc.resolve_selection(1)
        assert res.primary_setting_state == "requires_resolution"
        assert res.fallback_order_mode == "primary_only"
        assert res.effective_order == ("ibm_quantum",)
        assert res.fallback_order == ()
        snap = await svc.status_snapshot(1)
        assert snap["fallback_order_mode"] == "primary_only"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_r05b_healthy_primary_above_watermark_does_not_refill_reserve(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "q9b.db")
    try:
        cfg[mrs.SETTING_PRIMARY_PROVIDER] = "anu"
        cfg[ORDER] = ["lfdr"]
        cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
        cfg[mrs.SETTING_BATCH_LENGTH] = 4
        anu_fp = anu_ready(cfg)
        await insert(db, mrs.PROVIDER_ID_ANU, list(range(300)), fp=anu_fp)
        svc = make_service(db, cfg, auto_refill=True)
        selection = await svc.resolve_selection(1)
        assert selection.effective_order == ("anu", "lfdr")
        assert selection.provider_reserve["anu"] == 300
        calls = []
        svc._schedule_refill = lambda *a, **k: calls.append(a)
        svc._maybe_schedule_refill(selection)
        assert calls == [], "здоровый основной выше watermark не запускает refill"
        result = await svc.refill_if_needed()
        assert result["status"] == "skipped", result
        assert result["reason"] == "watermark_ok"
        assert result["provider"] == "anu"
        assert (await svc.provider_reserve()).get("lfdr", 0) == 0, (
            "нижний резерв LfDR не пополняется, пока основной ANU в норме")
    finally:
        await db.close()


# ── R05B Q1–Q9: новый fallback-контракт, IBM-диагностика, резервы ──────────
@pytest.mark.asyncio
async def test_q1_legacy_saved_empty_with_fallback_on_uses_anu_automatically(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "q1.db")
    try:
        ibm_ready(cfg)
        anu_fp = anu_ready(cfg)
        cfg[ORDER] = []          # унаследованная старая пустая запись
        cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
        await insert(db, mrs.PROVIDER_ID_ANU, [4, 5, 6], fp=anu_fp)
        await insert(db, mrs.PROVIDER_ID_LFDR, [7, 8, 9])
        svc = make_service(db, cfg)
        draw = await svc.draw_index(2, chat_id=1, purpose="q1")
        assert draw.source == "quantum"
        assert draw.provider_id == mrs.PROVIDER_ID_ANU
        assert draw.fallback_reason == "reserve_empty"
        rows = await svc.recent_draws(limit=5)
        assert rows and rows[-1]["source"] == "quantum"
        assert rows[-1]["provider"] == "anu"
        assert rows[-1]["fallback_reason"] == "reserve_empty"
        snap = await svc.status_snapshot(1)
        assert snap["fallback_order_mode"] == "automatic"
        assert snap["fallback_order"] == ["anu", "lfdr"]
        assert snap["effective_order"] == ["ibm_quantum", "anu", "lfdr"]
        assert snap["provider_reserve"]["anu"] == 2
        assert snap["provider_reserve"]["lfdr"] == 3, "LfDR не расходуется"
        assert snap["reserve_total"] == 5
        assert snap["reserve_reachable"] == 5
        assert snap["forecast"]["order_mode"] == "automatic"
        last_use = await svc.last_use()
        assert last_use is None or last_use["provider_id"] == "anu"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q2_absent_order_auto_uses_lfdr_when_ibm_and_anu_empty(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "q2.db")
    try:
        ibm_ready(cfg)
        cfg[mrs.SETTING_PRIMARY_PROVIDER] = "ibm_quantum"
        # строки random.fallback_order нет (как после сброса к наследованию)
        assert ORDER not in cfg
        await insert(db, mrs.PROVIDER_ID_LFDR, [7, 8, 9])
        svc = make_service(db, cfg)
        snap = await svc.status_snapshot(1)
        assert snap["fallback_order_mode"] == "automatic"
        assert snap["effective_order"] == ["ibm_quantum", "anu", "lfdr"]
        draw = await svc.draw_index(2, chat_id=1, purpose="q2")
        assert draw.source == "quantum"
        assert draw.provider_id == mrs.PROVIDER_ID_LFDR
        rows = await svc.recent_draws(limit=5)
        assert rows[-1]["provider"] == "lfdr"
        assert rows[-1]["source"] == "quantum"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q3_manual_order_respected_without_attracting_excluded(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "q3.db")
    try:
        ibm_ready(cfg)
        anu_fp = anu_ready(cfg)
        cfg[ORDER] = ["lfdr", "anu"]
        await insert(db, mrs.PROVIDER_ID_LFDR, [7, 8, 9])
        await insert(db, mrs.PROVIDER_ID_ANU, [4, 5, 6], fp=anu_fp)
        svc = make_service(db, cfg)
        first = await svc.draw_index(2, chat_id=1, purpose="q3a")
        assert first.provider_id == mrs.PROVIDER_ID_LFDR
        assert (await svc.provider_reserve())["lfdr"] == 2
        # Меняем ручной непустой порядок: остаётся только ANU; LfDR исключён.
        cfg[ORDER] = ["anu"]
        second = await svc.draw_index(2, chat_id=1, purpose="q3b")
        assert second.provider_id == mrs.PROVIDER_ID_ANU
        row = await db.db.execute(
            "SELECT provider FROM mca_random_draws WHERE purpose='q3b'")
        assert (await row.fetchone())["provider"] == "anu"
        assert (await svc.provider_reserve())["lfdr"] == 2, (
            "исключённый LfDR не привлечён и не израсходован")
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q4_explicit_off_primary_only_local_or_deferred_pools_intact(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "q4.db")
    try:
        ibm_ready(cfg)
        anu_fp = anu_ready(cfg)
        cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = False
        cfg[ORDER] = []
        await insert(db, mrs.PROVIDER_ID_ANU, [4, 5, 6], fp=anu_fp)
        await insert(db, mrs.PROVIDER_ID_LFDR, [7, 8, 9])
        mem[mrs.SETTING_FALLBACK] = True
        svc = make_service(db, cfg)
        draw = await svc.draw_index(2, chat_id=1, purpose="q4")
        assert draw.source == "pseudorandom"
        assert draw.provider == mrs.PROVIDER_PRNG
        assert (await svc.provider_reserve()) == {
            mrs.PROVIDER_ID_ANU: 3, mrs.PROVIDER_ID_LFDR: 3}
        mem[mrs.SETTING_FALLBACK] = False
        again = await svc.draw_index(2, chat_id=1, purpose="q4b")
        assert again.deferred is True and again.index is None
        assert again.reason in ("provider_unconfigured", "reserve_empty",
                                "provider_unavailable")
        assert (await svc.provider_reserve()) == {
            mrs.PROVIDER_ID_ANU: 3, mrs.PROVIDER_ID_LFDR: 3}
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q5_all_empty_refill_fail_then_success_auto_quantum(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "q5.db")
    try:
        cfg[mrs.SETTING_PRIMARY_PROVIDER] = "lfdr"
        cfg[ORDER] = []
        cfg[mrs.SETTING_BATCH_LENGTH] = 4
        cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
        cfg[mrs.SETTING_KEY] = ""
        mem[mrs.SETTING_FALLBACK] = True
        lfdr_batch = json.dumps({
            "length": 4, "qrn": "5e5e5e5e"})
        calls = []
        clock = FakeClock()
        responses = [(500, {}, '{"error":"boom"}'), (200, {}, lfdr_batch)]
        svc = make_service(db, cfg, clock=clock)
        svc.set_lfdr_client(mrs.LfdrClient(
            http_get=_lfdr_http(responses, calls), min_interval=0.0,
            circuit_fails=10, circuit_cooldown=1.0, clock=clock))
        failed = await svc.refill_if_needed(force=True)
        assert failed["status"] == "failed"
        before = await svc.draw_index(4, chat_id=1, purpose="q5a")
        assert before.deferred is True or before.source == "pseudorandom"
        clock.advance(10.0)
        # Последующий успех без рестарта → автоматический квантовый расход.
        ok = await svc.refill_if_needed(force=True)
        assert ok["status"] == "completed", ok
        assert ok["provider"] == "lfdr"
        draw = await svc.draw_index(4, chat_id=1, purpose="q5b")
        assert draw.source == "quantum"
        assert draw.provider_id == mrs.PROVIDER_ID_LFDR
        assert (await svc.provider_reserve())["lfdr"] == 3
    finally:
        await db.close()


class _FakeIbmFull:
    def __init__(self, *, check_result=None, fetch_error=None,
                 check_delay=None, started=None, release=None):
        self.calls = []
        self.fetch_calls = []
        self.result = check_result or {
            "provider": "ibm_quantum", "healthy": True, "blocker": None,
            "stage": None, "reason": "", "checked_at": int(time.time()),
            "selected_backend": "ibm_hw", "plan": "Open", "usage": {},
            "instance": "open-instance", "region": "us-east",
        }
        self.fetch_error = fetch_error
        self.check_delay = check_delay
        self.started = started
        self.release = release

    async def check_access(self, **kwargs):
        self.calls.append(dict(kwargs))
        if self.started is not None:
            self.started.set()
        if self.release is not None:
            await self.release.wait()
        if self.check_delay:
            await asyncio.sleep(self.check_delay)
        return dict(self.result)

    async def fetch(self, **kwargs):
        self.fetch_calls.append(dict(kwargs))
        if self.fetch_error is not None:
            raise self.fetch_error
        batch = mrs.AnuBatch(
            values=[11, 12, 13], data_type="uint16", length=3,
            provider=mrs.PROVIDER_ID_IBM,
            provenance={"job_id": "Q6-JOB", "backend": "ibm_hw",
                        "usage_seconds": 0.5})
        deposit = kwargs.get("deposit")
        if deposit is not None:
            batch.provenance["batch_id"] = await deposit(batch)
        return batch

    def status(self):
        return {"fails": 0, "circuit_open_until": 0.0}

    def available(self):
        return True


@pytest.mark.asyncio
async def test_q6_ibm_access_clears_blocker_refill_then_draw_without_anu_spend(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "q6.db")
    try:
        ibm_ready(cfg)
        anu_fp = anu_ready(cfg)
        cfg[ORDER] = ["anu", "lfdr"]
        cfg[mrs.SETTING_IBM_MAX_JOBS_PER_DAY] = 10
        await insert(db, mrs.PROVIDER_ID_ANU, [4, 5, 6], fp=anu_fp)
        svc = make_service(db, cfg)
        fake = _FakeIbmFull()
        svc.set_ibm_client(fake)
        svc._note_ibm_failure("permission_denied", stage="permission")
        assert await svc._ibm_skip_reason() == "permission_denied"
        before_batches = await (await db.db.execute(
            "SELECT COUNT(*) FROM mca_random_batches")).fetchone()
        # 1) Успешная проверка доступа (ключ тот же) снимает блокер,
        # НЕ создаёт партию и НЕ списывает ANU.
        checked = await svc.ibm_check_access()
        assert checked["healthy"] is True
        assert checked["persisted"] is True
        assert checked["config_matches"] is True
        assert checked["deposited"] is False
        assert await svc._ibm_skip_reason() is None
        assert svc._ibm_health["last_error"] is None
        after_check = await (await db.db.execute(
            "SELECT COUNT(*) FROM mca_random_batches")).fetchone()
        assert after_check[0] == before_batches[0]
        assert (await svc.provider_reserve())["anu"] == 3
        # 2) Фактическое пополнение IBM (durable job/батч) — отдельный факт.
        refilled = await svc.refill_if_needed(force=True)
        assert refilled["status"] == "completed", refilled
        assert refilled["provider"] == "ibm_quantum"
        assert (await svc.provider_reserve())["anu"] == 3, "ANU не списан заранее"
        assert (await svc.provider_reserve())["ibm_quantum"] == 3
        # 3) Следующий расход снова идёт к основному IBM; ANU цел.
        draw = await svc.draw_index(2, chat_id=1, purpose="q6")
        assert draw.source == "quantum"
        assert draw.provider_id == mrs.PROVIDER_ID_IBM
        assert (await svc.provider_reserve())["anu"] == 3
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q7_stale_during_check_draft_and_corrupt_order_no_foreign_spend(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "q7.db")
    try:
        ibm_ready(cfg)
        anu_fp = anu_ready(cfg)
        started = asyncio.Event()
        release = asyncio.Event()
        fake = _FakeIbmFull(started=started, release=release)
        svc = make_service(db, cfg)
        svc.set_ibm_client(fake)
        task = asyncio.create_task(svc.ibm_check_access())
        await asyncio.wait_for(started.wait(), timeout=1.0)
        cfg[mrs.SETTING_IBM_KEY] = "new-ibm-key-0123456789abcdef"
        release.set()
        stale = await task
        assert stale["stale"] is True
        assert stale["persisted"] is False
        assert stale["config_matches"] is False
        assert svc._ibm_health["last_error"] is None
        assert "ibm_quantum" not in svc._last_checks
        # Черновой ответ не меняет сохранённый статус.
        draft = await svc.ibm_check_access(draft_key="draft-key-other")
        assert draft["persisted"] is False
        assert svc._ibm_health["last_error"] is None
        # Повреждённый JSON порядка не превращается в allow-all.
        cfg[mrs.SETTING_IBM_KEY] = "ibm-test-key-0123456789abcdef"
        cfg[ORDER] = "not-json"
        cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
        await insert(db, mrs.PROVIDER_ID_ANU, [4, 5, 6], fp=anu_fp)
        await insert(db, mrs.PROVIDER_ID_LFDR, [7, 8, 9])
        mem[mrs.SETTING_FALLBACK] = True
        svc2 = make_service(db, cfg)
        snap = await svc2.status_snapshot(1)
        assert snap["fallback_order_state"] == "requires_resolution"
        assert snap["fallback_order_raw"] == "not-json"
        assert snap["fallback_order_mode"] == "invalid_normalized"
        assert snap["effective_order"] == ["ibm_quantum"]
        draw = await svc2.draw_index(2, chat_id=1, purpose="q7")
        assert draw.source in ("pseudorandom", "deferred")
        assert (await svc2.provider_reserve()) == {
            mrs.PROVIDER_ID_ANU: 3, mrs.PROVIDER_ID_LFDR: 3}
        # Частично повреждённый список: защитная нормализация оставляет
        # только валидный остаток, не подключая выбывший/лишний провайдер.
        cfg[ORDER] = ["anu", "lizaonair", "anu"]
        svc3 = make_service(db, cfg)
        snap3 = await svc3.status_snapshot(1)
        assert snap3["fallback_order_state"] == "requires_resolution"
        assert snap3["effective_order"] == ["ibm_quantum", "anu"]
        assert (await svc3.provider_reserve())["lfdr"] == 3
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q8_concurrent_last_primary_value_unique_and_refill_single_job(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "q8.db")
    try:
        ibm_ready(cfg)
        anu_fp = anu_ready(cfg)
        cfg[ORDER] = ["anu"]
        ibm_fp = mrs.key_fingerprint("|".join((
            cfg[mrs.SETTING_IBM_KEY], cfg[mrs.SETTING_IBM_CRN],
            mrs.IBM_INSTANCE_DEFAULT, mrs.IBM_REGION_DEFAULT,
            mrs.IBM_CHANNEL)))
        await insert(db, mrs.PROVIDER_ID_IBM, [7], fp=ibm_fp)
        await insert(db, mrs.PROVIDER_ID_ANU, [1, 2, 3], fp=anu_fp)
        svc = make_service(db, cfg)
        a, b = await asyncio.gather(
            svc.draw_index(2, chat_id=1, purpose="q8a"),
            svc.draw_index(2, chat_id=1, purpose="q8b"))
        assert sorted([a.provider_id, b.provider_id]) == ["anu", "ibm_quantum"]
        assert a.source == b.source == "quantum"
        rows = await svc.recent_draws(limit=10)
        assert len(rows) == 2
        assert len({r["draw_id"] for r in rows}) == 2
        res = await svc.provider_reserve()
        assert res.get("ibm_quantum", 0) == 0
        assert res["anu"] == 2
    finally:
        await db.close()
    # Повторное пополнение не создаёт дубликат задания (singleflight).
    from services.task_supervisor import reset_task_supervisor
    reset_task_supervisor()
    db2 = await fresh_db(tmp_path / "q8refill.db")
    try:
        cfg2 = {}
        vals = {mrs.SETTING_PRIMARY_PROVIDER: "lfdr",
                mrs.SETTING_BATCH_LENGTH: 4}
        orig_hot = mrs._hot_setting
        mrs._hot_setting = lambda key, default: vals.get(key, default)
        try:
            started = asyncio.Event()
            calls = []

            async def slow_http(url, headers, params, timeout):
                calls.append(1)
                started.set()
                await asyncio.sleep(0.05)
                return mrs._HttpResponse(
                    200, {},
                    json.dumps({"length": 4, "qrn": "5e5e5e5e"}))

            svc2 = mrs.RandomSourceService(db2, auto_refill=False)
            svc2.set_lfdr_client(mrs.LfdrClient(
                http_get=slow_http, min_interval=0.0))
            first = asyncio.create_task(svc2.refill_if_needed(force=True))
            await asyncio.wait_for(started.wait(), timeout=1.0)
            second = await svc2.refill_if_needed(force=True)
            await first
            assert len(calls) == 1, "singleflight: один запрос на два вызова"
            cur = await db2.db.execute(
                "SELECT COUNT(*) FROM task_jobs WHERE kind = 'refill'")
            assert int((await cur.fetchone())[0]) == 1
            assert second["status"] in ("completed", "running", "deferred")
        finally:
            mrs._hot_setting = orig_hot
    finally:
        reset_task_supervisor()
        await db2.close()


@pytest.mark.asyncio
async def test_q9_foreign_large_pool_does_not_suppress_refill_and_status_split(
        tmp_path, cfg, mem):
    db = await fresh_db(tmp_path / "q9.db")
    try:
        ibm_ready(cfg)
        anu_fp = anu_ready(cfg)
        cfg[mrs.SETTING_PRIMARY_PROVIDER] = "anu"
        cfg[ORDER] = ["ibm_quantum"]
        cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
        await insert(db, mrs.PROVIDER_ID_ANU, list(range(10)), fp=anu_fp)
        await insert(db, mrs.PROVIDER_ID_LFDR, list(range(1500)))
        svc = make_service(db, cfg, auto_refill=True)
        snap = await svc.resolve_selection(1)
        assert snap.effective_order == ("anu", "ibm_quantum")
        assert snap.provider_reserve[mrs.PROVIDER_ID_ANU] == 10
        assert snap.provider_reserve[mrs.PROVIDER_ID_LFDR] == 1500
        assert snap.reserve_total == 1510
        assert snap.reserve_reachable == 10
        calls = []
        svc._schedule_refill = lambda *a, **k: calls.append(a)
        svc._maybe_schedule_refill(snap)
        assert calls, "большой запас исключённого LfDR не подавляет refill ANU"
        st = await svc.status_snapshot(1)
        assert st["reserve_total"] == 1510
        assert st["reserve_reachable"] == 10
        assert st["reserve_remaining"] == 1510
        assert st["provider_reserve"]["anu"] == 10
        assert st["provider_reserve"]["lfdr"] == 1500
        assert st["forecast"]["reserve_reachable"] == 10
        # StatusService передаёт те же раздельные поля в /api/status.
        from services.status_service import StatusService
        orig = mrs.get_service
        mrs.get_service = lambda db=None: svc
        try:
            block = await StatusService().random_source_snapshot(
                chat_id=1, chat_scope_allowed=True)
        finally:
            mrs.get_service = orig
        assert block["reserve_total"] == 1510
        assert block["reserve_reachable"] == 10
        assert block["fallback_order_mode"] == "manual"
        assert block["provider_reserve"]["anu"] == 10
        assert "ibm_diagnosis" in block
    finally:
        await db.close()


def _summary_draw(draw_id, *, chat_id=None, created_at=1000):
    return {
        "draw_id": draw_id, "created_at": created_at, "chat_id": chat_id,
        "purpose": "p", "source": "pseudorandom", "provider": "python-random",
        "batch_id": None, "value": 0.5, "candidates_json": None,
        "pool_size": None, "probability": None, "policy_version": "mca10a-v1",
        "selected_id": None, "fallback_reason": None,
        "config_version": "2.58.389",
    }


@pytest.mark.asyncio
async def test_summary_lightweight_isolated_and_defers_heavy(
        tmp_path, cfg, mem, monkeypatch):
    """Summary random: отдельное read-only соединение (не общая очередь
    main db), тяжёлые field/uses отложены, права/scope сохранены."""
    from services.status_service import StatusService
    db = await fresh_db(tmp_path / "summary_isolated.db")
    try:
        svc = mrs.RandomSourceService(db, auto_refill=False, clock=FakeClock())
        await insert(db, mrs.PROVIDER_ID_LFDR, [1, 2, 3])
        await db.close()
        # Переоткрываем реальный DatabaseService (с db_path) для summary.
        db = await fresh_db(tmp_path / "summary_isolated.db")
        monkeypatch.setattr(mrs, "_service", svc)
        svc.bind_db(db)
        await svc._store.journal_draw(_summary_draw("d-chat-1", chat_id=1))
        await svc._store.journal_draw(_summary_draw("d-chat-2", chat_id=2))
        st = StatusService()
        st.llm_registry = lambda: []

        async def boom_field(*a, **k):
            raise AssertionError("summary must not run heavy field block")

        async def boom_uses(*a, **k):
            raise AssertionError("summary must not run heavy uses snapshot")

        st._field_block = boom_field
        st.random_uses_snapshot = boom_uses

        # Любое обращение к общему aiosqlite-соединению = провал: summary
        # обязан читать отдельным mode=ro соединением.
        original_execute = db.db.execute

        async def no_shared(*a, **k):
            raise AssertionError("summary touched shared main db queue")

        monkeypatch.setattr(db.db, "execute", no_shared)

        out = await st.build_snapshot(
            None, ctx=types.SimpleNamespace(is_global_admin=True),
            quick=True, include_random=True, chat_scope_allowed=True)
        rnd = out["random"]
        assert rnd["enabled"] is True and rnd["available"] is True
        assert rnd["diagnostics_deferred"] is True
        assert rnd["field"]["ready"] is False
        assert rnd["field"]["state"] == "deferred"
        assert rnd["uses"]["deferred"] is True
        assert rnd["uses"]["enabled"] is None
        assert len(rnd["providers"]) == 3
        assert rnd["provider_reserve"]["lfdr"] == 3
        assert rnd["forecast"] is not None
        assert rnd["recent_draws_scope"] == "global"
        # Права/scope: чат без доступа не получает чужой журнал.
        chat_ok = await st.random_source_snapshot(
            chat_id=2, chat_scope_allowed=True, lightweight=True)
        assert chat_ok["recent_draws_scope"] == "chat"
        assert [d["draw_id"] for d in chat_ok["recent_draws"]] == ["d-chat-2"]
        assert chat_ok["field"]["scope"] == "chat"
        assert chat_ok["uses"]["scope"] == "chat"
        restricted = await st.random_source_snapshot(
            chat_id=2, chat_scope_allowed=False, lightweight=True)
        assert restricted["recent_draws_scope"] == "restricted"
        assert restricted["recent_draws"] == []
        assert restricted["field"]["scope"] == "restricted"
        non_admin = await st.random_source_snapshot(
            chat_id=None, is_global_admin=False, lightweight=True)
        assert non_admin["recent_draws_scope"] == "restricted"
        assert non_admin["recent_draws"] == []
        # Non-lightweight путь по-прежнему отдаёт тяжёлые блоки (полный
        # /api/status) и не ломается (возвращаем обычный shared execute).
        monkeypatch.setattr(db.db, "execute", original_execute)
        st_full = StatusService()
        st_full.llm_registry = lambda: []
        full = await st_full.random_source_snapshot(
            chat_id=None, is_global_admin=True, lightweight=False)
        assert full["field"]["ready"] is True
        assert "enabled" in full["uses"]
    finally:
        try:
            await db.close()
        except Exception:
            pass
