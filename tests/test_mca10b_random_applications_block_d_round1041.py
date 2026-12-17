"""MCA-10b `mca-10b-random-applications` — focused-тесты блока D
(T-5060 живая визуализация §14.11 / T-5061 наблюдаемость / блок E —
каталог `random.uses.*` + F8-переиздание; ADR-1028-17 D11/D12/D16;
приёмка A35 + OFF-честность витрины).

Покрытие:
  * A35/T-5060: ID показанного события существует в журнале; метка
    источника = фактический (actual_source); открытие/чтение витрины —
    БЕЗ внешних QRNG/LLM-вызовов; Δ routes = 0; OFF (master или
    `random.uses.ui_visualization`) → живая часть честно выключена;
    chat scope/R17 (чужой чат без прав — события не отдаются);
  * T-5061: процесс `random.uses` v1 в реестре (code-declared, стадии =
    lifecycle, widget-ID строки §27.1, gate-resolver); OFF → честный
    disabled; trace `mca_pipeline_runs` — сквозной выбор→проверка→исход;
  * Блок E (санкция §13.2/D16): REGISTRY 504→510 (+6 PG-only bool
    `memory.random_uses_*`, группа memory_random существующая, per-chat,
    не-секреты), GROUPS/_TAB_BY_GROUP/TAB_RULES без роста, F8 `--check`
    зелёный, f8_baseline/catalog_baseline консистентны.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from services import mca_events, mca_gates
from services import param_catalog as pc
from services import mca_exploration as mx
from services import mca_random_source as mrs
from services.database import DatabaseService
from services.status_service import StatusService

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _clean_state():
    mca_events.reset_pending()
    mx.reset_delivery_pendings()
    yield
    mca_events.reset_pending()
    mx.reset_delivery_pendings()


async def _fresh_db(tmp_path, name="mca10b_d.db") -> DatabaseService:
    db = DatabaseService(str(tmp_path / name))
    await db.initialize()
    return db


class FakeSource:
    """Детерминированный источник (explored-путь, quantum-метка)."""

    def __init__(self, probability=0.0, index=0):
        self.probability = probability
        self.index = index
        self.prob_calls = 0
        self.index_calls = 0

    async def choose(self, primary, alternatives, **kwargs):
        return await mrs.ExplorationPolicy(self).choose(
            primary, alternatives, **kwargs)

    async def draw_probability(self, **kwargs):
        self.prob_calls += 1
        return mrs.DrawResult(value=self.probability, source="quantum",
                              draw_id="prob-draw")

    async def draw_index(self, n, **kwargs):
        self.index_calls += 1
        return mrs.DrawResult(index=self.index, source="quantum",
                              draw_id="sel-draw")


class _Cand:
    """Минимальный допустимый кандидат (R17-safe ID)."""

    candidate_id = "c1"
    admissible = True
    candidate_version = 1
    source_refs = ()


# ── A35/T-5060: витрина применений ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_A35_shown_event_exists_in_journal_and_source_actual(
        tmp_path, monkeypatch):
    """ID показанного события существует в журнале; метка источника =
    actual_source (фактический, не запрошенный); детали — R17-safe."""
    db = await _fresh_db(tmp_path)
    src = FakeSource(probability=0.0, index=0)
    monkeypatch.setattr(mx, "get_source", lambda db=None: src)
    choice, result = await mx.choose_conversation_alternative(
        db, chat_id=-5, primary=None, pool=[_Cand()], source=src,
        requested_source="anu")
    assert choice is not None and choice.explored
    assert choice.source == "quantum"
    await mca_events.flush_events(db)
    snap = await StatusService.random_uses_snapshot(db=db,
        chat_id=-5, chat_scope_allowed=True)
    assert snap["enabled"] is True and snap["scope"] == "chat"
    assert snap["events"], "событие применения ожидается в ленте"
    ev = snap["events"][0]
    shown_id = (ev.get("details") or {}).get("operation_id")
    assert shown_id
    # ID показанного события существует в durable-журнале
    rows = await mca_events.query_events(db, chat_id=-5, component="random",
                                         limit=50)
    journal_ids = {(r.get("entity_ids") or "") for r in rows}
    assert any(shown_id in blob for blob in journal_ids)
    # источник в витрине = фактический (quantum)
    details = ev.get("details") or {}
    assert details.get("actual_source") == "quantum"
    await db.close()


@pytest.mark.asyncio
async def test_A35_snapshot_makes_no_external_calls(tmp_path, monkeypatch):
    """Открытие/чтение витрины не делает QRNG/LLM-вызовов (A35/THR-12):
    чтение журнала работает даже при недоступном RandomSourceService; курсор
    = max(ts) событий; повтор — это чтение тех же записанных данных."""

    def _boom(db=None):
        raise AssertionError("витрина не должна вызывать источник случайности")

    monkeypatch.setattr(mrs, "get_service", _boom)
    db = await _fresh_db(tmp_path)
    mca_events.emit_mca_event(
        "random_uses", outcome=mca_events.OUTCOME_SUCCESS, component="random",
        stage="conversation_variant", chat_id=-5,
        entity_ids={"purpose": "conversation_variant", "selected": "c1",
                    "actual_source": "quantum"})
    await mca_events.flush_events(db)
    snap = await StatusService.random_uses_snapshot(db=db,
        chat_id=-5, chat_scope_allowed=True)
    assert snap["enabled"] is True
    assert snap["cursor"] == max(int(e["ts"]) for e in snap["events"])
    assert snap["events"][0]["details"]["selected"] == "c1"
    await db.close()


@pytest.mark.asyncio
async def test_A35_off_hides_live_part(tmp_path, monkeypatch):
    """OFF (master или `random.uses.ui_visualization=false`) → живая часть
    честно выключена (enabled=false, без событий); остаётся статичный блок
    10a (на координатор/события не влияет)."""
    db = await _fresh_db(tmp_path)
    mca_events.emit_mca_event(
        "random_uses", outcome=mca_events.OUTCOME_SUCCESS, component="random",
        stage="belief_review", chat_id=-5, entity_ids={"purpose": "x"})
    await mca_events.flush_events(db)
    monkeypatch.setattr(mca_gates, "random_uses_enabled", lambda: False)
    snap = await StatusService.random_uses_snapshot(db=db,
        chat_id=-5, chat_scope_allowed=True)
    assert snap == {"enabled": False, "events": [], "cursor": None,
                    "scope": ""}
    monkeypatch.setattr(mca_gates, "random_uses_enabled", lambda: True)

    async def _vis_off(db_, use, chat_id=None, default=True):
        return use != mx.USE_UI_VISUALIZATION

    monkeypatch.setattr(mx, "use_enabled", _vis_off)
    snap = await StatusService.random_uses_snapshot(db=db,
        chat_id=-5, chat_scope_allowed=True)
    assert snap["enabled"] is False and snap["events"] == []
    await db.close()


@pytest.mark.asyncio
async def test_A35_chat_scope_and_no_foreign_events(tmp_path):
    """Права/chat scope: без чата и без global-админ прав события не
    отдаются (scope=restricted); чужой чат не виден (R17/THR-11)."""
    db = await _fresh_db(tmp_path)
    mca_events.emit_mca_event(
        "random_uses", outcome=mca_events.OUTCOME_SUCCESS, component="random",
        stage="memory_recall", chat_id=-5, entity_ids={"purpose": "x"})
    await mca_events.flush_events(db)
    snap = await StatusService.random_uses_snapshot(db=db,
        chat_id=None, is_global_admin=False,
        chat_scope_allowed=False)
    assert snap["events"] == [] and snap["scope"] == "restricted"
    snap_other = await StatusService.random_uses_snapshot(db=db,
        chat_id=-99, chat_scope_allowed=True)
    assert snap_other["events"] == []      # чужой чат
    await db.close()


# ── T-5061: реестр/trace/матрица ────────────────────────────────────────────

def test_T5061_registry_declares_random_uses():
    """Процесс `random.uses` v1 code-declared (прецедент random.source):
    стадии = lifecycle §14.5, widget-ID строки §27.1 — контракт mca-17c,
    gate-resolver master-выключателя, события единого словаря."""
    from services import mca_process_registry as reg
    proc = reg.get_process("random.uses")
    assert proc is not None and proc.version == "1"
    assert proc.stages == ("candidate", "selected", "checking", "accepted",
                           "rejected", "deferred", "failed")
    assert proc.widget_id == "Случайность и её применения"
    assert proc.enabled_gate == "MCA_RANDOM_USES_ENABLED"
    assert proc.owner_feature == "mca-10b"
    assert set(proc.event_names) == {"random_uses", "random_uses_lifecycle",
                                     "random_uses_background"}
    assert reg._GATE_RESOLVERS.get("MCA_RANDOM_USES_ENABLED") == \
        "random_uses_enabled"
    pv = reg.get_pipeline("random.uses")
    assert pv is not None and pv.stage("selected") is not None
    assert "checking" in pv.required_stages


def test_T5061_registry_off_honest_disabled(monkeypatch):
    """Master OFF → честный `disabled` в реестре (не «работает»); без
    событий → `not_run` (честная матрица §27.1)."""
    from services import mca_process_registry as reg
    proc = reg.get_process("random.uses")
    monkeypatch.setattr(mca_gates, "random_uses_enabled", lambda: False)
    assert reg.runtime_status(proc) == reg.STATUS_DISABLED
    monkeypatch.setattr(mca_gates, "random_uses_enabled", lambda: True)
    assert reg.runtime_status(proc, event_names_present=frozenset()) == \
        reg.STATUS_NOT_RUN
    assert reg.runtime_status(
        proc, event_names_present=frozenset({"random_uses"})) == \
        reg.STATUS_IMPLEMENTED


@pytest.mark.asyncio
async def test_T5061_trace_run_choice_check_outcome(tmp_path, monkeypatch):
    """Trace `mca_pipeline_runs`: сквозной переход выбор → проверка → исход
    одного operation; события несут pipeline_run_id; run закрыт честным
    итогом; R17 (только ID/коды)."""
    db = await _fresh_db(tmp_path)
    src = FakeSource(probability=0.0, index=0)
    monkeypatch.setattr(mx, "get_source", lambda db=None: src)
    choice, result = await mx.choose_conversation_alternative(
        db, chat_id=-5, primary=None, pool=[_Cand()], source=src)
    assert choice is not None
    cursor = await db.db.execute(
        "SELECT pipeline_run_id, pipeline_type, pipeline_version, status, "
        "reason_code FROM mca_pipeline_runs WHERE pipeline_type = "
        "'random.uses' ORDER BY started_at DESC LIMIT 1")
    row = await cursor.fetchone()
    assert row is not None
    run = dict(row)
    assert run["pipeline_version"] == "1"
    assert run["status"] == "succeeded"
    assert run["pipeline_run_id"]
    await mca_events.flush_events(db)
    events = await mca_events.query_run_events(db, run["pipeline_run_id"])
    assert [e["event_name"] for e in events if
            e["event_name"].startswith("random_uses")]
    assert all(e.get("pipeline_run_id") == run["pipeline_run_id"]
               for e in events)
    blob = json.dumps(events, ensure_ascii=False)
    assert "prepared_text" not in blob and "summary" not in blob
    await db.close()


# ── Блок E: каталог + F8 (санкция §13.2/D16) ────────────────────────────────

def test_blockE_catalog_random_uses_keys():
    """+6 PG-only bool `memory.random_uses_*` в существующей группе
    memory_random: per-chat, не-секреты, все default ON (read-path
    fail-open True); GROUPS/_TAB_BY_GROUP/TAB_RULES без роста."""
    from services import param_catalog as pc
    # P0-FACTCHECK §6.3 (FC-06C, round 10.48): 587 → 586 (−2 мёртвых
    # TTL-ключа TEMPORAL_FRESHNESS_*, кеш вердиктов удалён W1).
    # EVOL-031 (30.10.2026): 586 → 581 (−5 ключей Exact Match Cache /
    # direct_dedup, replay готовых ответов удалён; вкладка smart_cache
    # снята) → 581/119/117/22.
    # QND-NONDET (10.11.2026): +32 REGISTRY / +2 GROUPS / +2 mapped (группы
    # limits_qnd|limits_qnd_nostalgia на существующих вкладках), TAB_RULES 22.
    assert len(pc.REGISTRY) == pc.EXPECTED_REGISTRY_SIZE
    assert len(pc.GROUPS) == 123
    assert len(pc._TAB_BY_GROUP) == 121
    assert len(pc.TAB_RULES) == 23
    uses = [f"memory.random_uses_{u}" for u in sorted(mx.USES)]
    assert len(uses) == 6
    for key in uses:
        spec = pc.get_by_pg_key(key)
        assert spec is not None, key
        assert spec.group == "memory_random"
        assert spec.type == "bool" and spec.secret is False
        assert spec.per_chat is True
        assert spec.category == "memory"
        assert pc.group_tab(spec.group) is not None
    # master kill-switch в каталог НЕ входит (env-only, прецедент mca-16)
    assert pc.get_by_pg_key("memory.random_uses_enabled") is None
    # секрет-счётчик: 33 (mca-10b) + 1 (ASAP 7 F2: keys.direct_l1_api_key,
    # secret=True; F4 secret-осей НЕ добавлял — 13 флагов не секреты)
    # + 3 EPIC-SHOP-01 union (SHOP_PAYLOAD_SECRET,
    # keys.service_primary_api_key, keys.service_reserve_api_key) → 37.
    secrets = [s for s in pc.REGISTRY.values() if s.secret]
    assert len(secrets) == 37


def test_blockE_f8_check_green_and_baselines():
    """F8 ADR-1026-2: `--check` зелёный на новой фиксации каталога
    (REGISTRY 510, delta 99); fixtures консистентны; Δ routes = 0."""
    res = subprocess.run(
        [sys.executable, str(ROOT / "tools/gen_param_registry_round1025.py"),
         "--check"], capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stdout + res.stderr
    # ASAP 5 (asap5-final-fixes, T-5256, санкция §5): 523→529 (+6 PG-only
    # профилей embeddings); delta 112→118.
    # ASAP 7 (F2 direct_l1 + F4 §3.2, переиздание общих фикс одним окном):
    # live 560 (538 + 9 direct_l1 + 13 stories/character); gen --check
    # печатает текущий счётчик реестра. SOUL-1 W5: 572 → 575 (+3 PG-only
    # ключа инициативы: мягкие цели ×2 + ось реальной отправки).
    # CFG-02B (19.10.2026, §02B.1/§02B.2, ADR-1031-1): 575 → 579 (+4
    # limits_images: тумблер частоты + серия + пауза + режим счёта).
    # P0-FACTCHECK §6.3 (FC-06C, round 10.48): 587 → 586 (−2 мёртвых
    # TTL-ключа TEMPORAL_FRESHNESS_*).
    # EVOL-031 (30.10.2026): 586 → 581 (−5 Exact Match Cache / direct_dedup).
    # EVOL §5 W5 review-fix B1 (31.10.2026): 581 → 583 (+2 ключа подачи
    # фактчека: флаг раздела + директива «Критического разноса»).
    # MEMORY-07 волны 3-4 (08.11.2026): 583 … 597 → 598 (+1 PG-only ключ
    # сообществ flags.memory_communities_enabled).
    # MOD-ACL-UX-01 amendment (09.11.2026): 598 … 606 (+11 PG-only ключей
    # семантического контракта уроков).
    # QND-NONDET (10.11.2026): 606 → 638 (+32: limits.qnd_* и compat-мэппинг
    # initiative.trigger_probability).
    assert str(pc.EXPECTED_REGISTRY_SIZE) in res.stdout
    fx = json.loads((ROOT / "tests/fixtures/round1025/f8_baseline.json")
                    .read_text(encoding="utf-8"))
    assert fx["counts"]["REGISTRY"] == pc.EXPECTED_REGISTRY_SIZE
    assert fx["counts"]["GROUPS"] == 123
    assert fx["counts"]["TAB_BY_GROUP"] == 121
    assert fx["counts"]["TAB_RULES"] == 23
    # v6.3 B01 (W1-CHAT-INTEL): delta 150→160 (+10 INITIATIVE_*, все new).
    # SOUL-1 mobile-prompts (2026-10-16): delta 160→161 (+1 L1 Planner).
    # ASAP-VISION-SYNC-01 wave2 (31.10.2026): 177→189 (+12 PG-only ключей
    # распознавания: предел ответа/режимы модели + границы ожидания и жизни
    # медиа-задачи). FC-06C/EVOL-031 сняли ключи исторически — набор не
    # пересчитывался.
    # SHOP-AUCTION-01 (Wave 2 B, 2.58.299): delta 299→302 (+3 auction-ключа).
    # SHOP-CONFIG-SIMPLIFICATION-01 / NOSTALGIA-OUTPUT-TRUNCATION-01: reissue
    # фикстуры под фактический каталог 768/368 (удалён 1 ключ из inventory).
    assert fx["counts"]["delta"] == 368
    cb = json.loads((ROOT / "tests/fixtures/round1025/catalog_baseline.json")
                    .read_text(encoding="utf-8"))
    assert len(cb["registry_keys"]) == pc.EXPECTED_REGISTRY_SIZE
    for key in ("memory.random_uses_belief_review",
                "memory.random_uses_ui_visualization"):
        assert key in cb["registry_keys"]
    # routes: mca-18 (ADR-1028-18 D8/D10, CA-18-8, round 10.42) — routes +4
    # в существующем экране «Личность» (self-model compact + rules
    # pause/resume/sources); rework M-1: GET .../sources фильтрует по
    # source_observation_ids правила (review M-1); хэш переутверждён
    # осознанно (L-F11S-1; прецедент mca-10a POST /api/random/test).
    # Каталог Δ=0 (errata).
    # MCA-19 (10.43 Wave 2, ADR-1028-19 D4/D15): routes +2 в mod_vision
    # (POST /api/vision/test + GET /api/vision/state) — хэш переутверждён
    # осознанно (L-F11S-1; синхронно с ROUTES_SHA256_F11 в
    # test_round1025_f8_registry).
    # MCA-20 (round 10.44, ADR-1028-20 D11/D13): routes +2 в «Аналитике»
    # (GET /api/factcheck/temporal/runs[/{run_id}]) — хэш переутверждён
    # осознанно (L-F11S-1; tools/_mca20_reissue_f8.py).
    # P0 round1028 (таксономия секретов, W1-B): secret_mask в
    # /api/params/meta строго по spec.secret — контентных Δ-routes нет;
    # re-pin синхронно с ROUTES_SHA256_F11.
    # ASAP 7 (F3): аддитивный ключ `modules` в GET /api/config (реестр
    # ModuleSpec → фронт); routes-набор без роста, hash переутверждён.
    # ASAP 8 F9 (dc9ca1c, REV-F9 Approved): routes +2 (/api/youtube/proxy/
    # health|test); этот байт-пин был пропущен переизданием F9 (pre-existing
    # red на HEAD F5) — синхронизирован.
    # ASAP 8 v6 Wave C re-pin (D03/D04, 14.10.2026): routes-pin больше НЕ
    # хардкодится — единый источник истины ROUTES_SHA256_F11 из
    # test_round1025_f8_registry (дрейф между копиями пина исключён).
    from tests.routes_contract import assert_routes_contract_intact
    assert_routes_contract_intact()
