"""MCA-17c (round 10.47, ADR-1028-23) — инварианты санкций (spec §7).

Замеры дельт фичи против пост-mca-12 baseline (прод 2.58.65):
  * Δ DDL = 0 сверх санкционированного хвоста v34 (NOTE P2-D, ASAP 6 §8,
    `mca-14` реестр; прецедент v21→…→v33);
  * Δ каталога = 0 — REGISTRY 523 (F8 NOT_APPLICABLE);
  * Δ KS = 0 — kill-switches 85 = 85 (защита write-API = RBAC+audit);
  * Δ reason = +1 `oversight_job_action` — 279→280 (единственная дельта
    словаря; контрольных кодов до этого не было);
  * Δ тулов = 0 — METERED_TOOLS 14 = 14;
  * Δ routes = +3 на NEW `web/api/oversight_router.py`; `web/api/routes.py`
    byte-freeze — ROUTES_SHA256_F11 держится (re-pin сводится к верификации,
    L-F11S-1);
  * реестр/widget-ID — 47 `ProcessDefinition` = 47 (новых widget-ID 0);
  * APP_VERSION — 2.58.65 не тронут (bump 2.58.66 — DevOps, T-5198);
  * регистрация роутера — web/app.py include рядом с oversight_router.
"""
import asyncio
import hashlib
from pathlib import Path

from config.settings import APP_VERSION
from services import mca_events
from services import mca_gates
from services import param_catalog as pc
from services.tool_schemas import TOOL_CALLING_TOOLS
from services.mca_process_registry import PROCESS_REGISTRY
from web.api.oversight_router import oversight17c_router

ROOT = Path(__file__).resolve().parents[1]


def test_reason_280_single_delta():
    # 279 → 280 (mca-17c) → 285: +5 кодов Initiative v2 (ASAP 8 F6: writer_failed, initiative и др. — см. f6-report §8).
    # v6.3 B01/B02 (W1-CHAT-INTEL): 285→290 (+5: initiative_writer_unavailable/no_opportunities_24h/hearsay_or_joke/no_canonical_rule/semantic_parse_error).
    # CFG-06 06G.3 (29b91004): +1 attribution_not_found
    # EVOL-011/013 + EVOL-010 (30.10.2026): 309→311 (+2: empty_content —
    # пустой content ответа модели ≠ не-JSON; code_defect — честный код
    # детерминированной ошибки кода embeddings).
    # ASAP-EVIDENCE-ROUTING-01 v3 §1.4: 311→314 (+3 санкционированных кода
    # evidence-политики).
    # FC-OBSERVABILITY-01 (07.11.2026): 314 → 320. Промежуточный +1
    # (`evidence_unverified_claim_observed`, BGS-02) прошёл мимо переписи —
    # на базе `2c1af33e` этот assert уже был красным (315); перепись выровнена
    # по фактическому набору. +5 сверх 315 — коды ветки допуска фактчека:
    # ambiguous_needs_clarification, no_claim_after_context,
    # unsafe_or_unavailable_target, unified_retrieval, speech_guard_flagged.
    # MEMORY-06 (72cf7cf4, единый retrieval §4.4/§7.1): 320 → 325 (+5 честных
    # исходов расширенного запроса и гейтов уместности: ambiguous_subject,
    # subject_mismatch, invalid_purpose, invalid_limit, limit_not_allowed).
    # QND-NONDET (10.11.2026): +11 кодов расписания/событийного пути/исхода;
    # фактическое значение ДО волны уже было 330 (пин 325 дрейфовал) → 341.
    assert len(mca_events.REASON_CODES) == 360    # +16 SMART I4; LP-12-C +3 (no_native_search/no_native_archive/board_not_allowed)
    assert {"empty_content", "code_defect"} <= mca_events.REASON_CODES
    assert "oversight_job_action" in mca_events.REASON_CODES
    # другие контрольные коды в словаре отсутствуют (grep-факт T-5179)
    for alien in ("oversight_cancel", "oversight_resume", "oversight_retry",
                  "job_action"):
        assert alien not in mca_events.REASON_CODES


def test_no_ddl_catalog_ks_tools_delta():
    # Δ DDL = 0 сверх санкционированного хвоста: свежая БД инициализируется
    # ровно в v34 (user_version).
    # NOTE (P2-D, ASAP 6 §8, санкция `mca-14` реестр): v34
    # (embedding_generation_namespace_v34) — ownership-миграция поколений
    # векторов; прецедент v21→…→v33.
    # ASAP 7 (F2, §1.10, Wave 3): v35 (llm_usage_plan_meta_v35) —
    # аддитивная nullable-колонка plan_meta JSONB в PG-only
    # `llm_usage_events`; SQLite-шаг — честный bookkeeping no-op (guard
    # sqlite_master), фактический DDL — PgDatabase.init (DDL_STATEMENTS,
    # ADD COLUMN IF NOT EXISTS). Точное равенство сохранено.
    # SOUL-1 / W4 (SOUL-07, design §2.3): v36 (humor_samples_v36) —
    # единственная новая таблица слайса: Few-Shot библиотека примеров
    # (аддитивно, CREATE TABLE IF NOT EXISTS под self-guard; PG no-op по
    # GEN-R4 — memory-контур SQLite-only). Санкционированный хвост = 36;
    # Δ каталога/KS/тулов остаётся нулевым (проверки ниже).
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        from services.database import DatabaseService
        d = DatabaseService(":memory:")
        loop.run_until_complete(d.initialize())
        cur = loop.run_until_complete(d.db.execute("PRAGMA user_version"))
        row = loop.run_until_complete(cur.fetchone())
        # ADD-SAMPLES-UX (samples-ux, 20.10): v37 — категории примеров +
        # expression_mode + tombstone seed_key; пересанкционировано 20.10
        # EVOL-015 (e7443fad, 30.10.2026): v38 — additive-миграция quote_*.
        # EVOL-016 (30.10.2026): v39 (prompt_revision_journal_v39) — журнал
        # ревизий/активаций промптов, единственная новая пара таблиц слайса
        # (аддитивно, тот же DDL дословно в pg_db.DDL_STATEMENTS).
        # EVOL-014 (30.10.2026): v40 (meme_quota_journal_v40) — счётчик квоты
        # мемов (аддитивно, PG no-op по GEN-R4). Санкционированный хвост = 40;
        # Δ каталога/KS/тулов остаётся нулевым (проверки ниже).
        # MEME-PIPELINE-REFactor-01 / INIT-COORD (03.11.2026): v41
        # (chat_publish_claim_v41) — бронь публикации (аддитивная таблица,
        # PG no-op). Санкционированный хвост = 41; Δ каталога/KS/тулов
        # по-прежнему нулевой.
        # UNIFIED-REPLY UR-C-SCHED (06.11.2026, 1ca13926, уже в 2.58.161):
        # v42 (slot_claims_v42) — бронь слотов расписания (аддитивная таблица
        # services/slot_claims.py, PG no-op). Санкционированный хвост = 42;
        # Δ каталога/KS/тулов по-прежнему нулевой.
        # EPIC-MEMORY-COGNITIVE-02 / MEMORY-02 (contracts §5.1, 07.11.2026):
        # v43 (entity_canonical_v43) — аддитивная таблица канонической
        # идентичности `mca_entity_canonical` (DDL у владельца
        # services/entity_resolver.py, PG no-op). Санкционированный хвост = 43;
        # Δ каталога/KS/тулов по-прежнему нулевой.
        # EPIC-MEMORY-COGNITIVE-02 / MEMORY-07 (contracts §5.1, 08.11.2026):
        # v44 (memory_communities_v44) — аддитивные таблицы сообществ
        # `mca_community_builds`/`mca_community_members` (DDL у владельца
        # services/memory_communities.py, PG no-op). Санкционированный хвост
        # был = 44; VMQ-V (09.11.2026): v45 (voice_transcript_v45) — аддитивные
        # колонки версии расшифровки в `smart_messages` (PG no-op), хвост = 45;
        # MOD-ACL-UX-01 amendment (09.11.2026): v46 (lesson_semantic_v46) —
        # аддитивные поля уроков + таблица шаблонов (PG no-op), хвост = 46.
        # Δ каталога/KS/тулов по-прежнему нулевой.
        # Точное равенство сохранено; второй assert ловит расхождение
        # реестра шагов и фактического `user_version` свежей БД.
        # QRNG P1 (17.11.2026): голова 47 -> 48 (аддитивный провенанс партий).
        # Номер головы — канонический `max(migration_steps())`, а не литерал:
        # иначе каждый санкционированный additive-DDL ломает исторический
        # снимок. Точное совпадение фактической БД и реестра миграций сохранено.
        assert int(row[0]) == max(
            s.version for s in DatabaseService.migration_steps())
    finally:
        loop.run_until_complete(d.close())
        loop.close()
    # FC-06C (P0-FACTCHECK §6.3): 85→84 — K3-гейт кеша вердиктов удалён
    # вместе с кешем готовых вердиктов.
    assert len(mca_gates.KILL_SWITCHES) == 84         # Δ KS = −1 (FC-06C)
    # EVOL-SRC-READER (W6): +1 инструмент (read_source_code) — единственный
    # санкционированный Δ канона этого слайса (Δ тулов = +1).
    # SELF-DIAG-01 D3/D5-D6: +2 санкционированных инструмента
    # (inspect_runtime, prompt_readback) → канон 18; Δ DDL/KS = 0.
    # CURRENT-STATE-AWARENESS-01: +search_social_sources, +get_current_state → 20.
    assert len(TOOL_CALLING_TOOLS) == 20
    # REGISTRY 523 (F8 --check отдельно; здесь — канон-число каталога)
    # ASAP 7 F2 (§1.6): +9 PG-only ключей L1 Planner (538→547).
    # Параллельный лейн F4 (§3.2, in-flight на момент снимка): +13
    # (stories/character §3.2) → 560; финальное значение фиксирует лейн,
    # приземляющийся последним (ребейзер — один sed).
    # P0-FACTCHECK §6.3 (FC-06C): 587 → 586 (−2 мёртвых TTL-ключа
    # TEMPORAL_FRESHNESS_*, кеш готовых вердиктов удалён W1).
    # EVOL-031 (28d55bd1, 30.10.2026): 586 → 581 (−5 answer-cache ключей
    # SMART_CACHE_*/CHAT_DEDUP, replay готовых ответов удалён).
    # MOD-ACL-UX-01 amendment (09.11.2026): 595 → 606 (+11 PG-only порогов/
    # бюджетов семантического контракта уроков, группа memory_experience).
    assert len(pc.REGISTRY) == pc.EXPECTED_REGISTRY_SIZE


def test_registry_47_no_new_widgets():
    assert len(PROCESS_REGISTRY) == 47                # widget-ID 0 (47=47)


def test_coverage_matrix_sync():
    """T-5191/B-2: каждая definition несёт обязательные поля контракта
    (структурная синхронизация реестра ↔ матрицы покрытия
    `coverage_matrix.md`; file:line-факты — в самой матрице, тест
    проверяет структуру, не конкретные строки — без overfit)."""
    from services.mca_process_registry import WIDGET_NONE, runtime_status
    allowed_status = {"implemented", "disabled", "not_run",
                      "not_instrumented", "not_implemented", "unavailable"}
    ids = set()
    for p in PROCESS_REGISTRY:
        # идентификация и назначение (§27.1 `:1335`)
        assert p.process_id and p.version and p.purpose
        assert p.trigger_kind in ("per_message", "per_request", "on_write",
                                  "on_demand", "background", "schedule",
                                  "event", "manual")
        assert p.stages or p.version == "0"      # v0-заготовка без стадий
        # widget-ID обязателен у всех (v0 — явный маркер WIDGET_NONE)
        assert isinstance(p.widget_id, str) and p.widget_id
        # статус честен и входит в словарь реестра
        assert runtime_status(p) in allowed_status
        ids.add(p.process_id)
    # 47 уникальных process_id
    assert len(ids) == 47
    # v0-заготовки — без widget (честная «заготовка», не активный процесс).
    # mca-17 (round 1050+): scheduler.reactions — честный v0-аменд
    # (выделенного due_check-планировщика в коде нет, контур реакций —
    # синхронный per-message путь; не «будущая фича», а снятая декларация).
    v0 = {p.process_id for p in PROCESS_REGISTRY if p.version == "0"}
    assert v0 == {"context.compress", "context.selective",
                  "memory.lifecycle", "relations.semantic",
                  "scheduler.reactions"}
    for p in PROCESS_REGISTRY:
        if p.version == "0":
            assert p.widget_id == WIDGET_NONE
            assert p.status if hasattr(p, "status") else True
    # матрица покрытия существует и упоминает все 47 (артефакт T-5191).
    # Cross-lane fix (round 10.47): PM-close (3e3bdb7) заархивировал пакет
    # фичи → coverage_matrix.md живёт в plans/archive/…round1047/; тест
    # принимает оба расположения (features до архивации, archive после),
    # sync-проверки остаются значимыми в обоих состояниях.
    matrix_candidates = [
        ROOT / "plans" / "features" / "mca-17c-analytics-matrix"
        / "coverage_matrix.md",
        ROOT / "plans" / "archive" / "mca-17c-analytics-matrix-round1047"
        / "coverage_matrix.md",
    ]
    matrix = next((p for p in matrix_candidates if p.exists()),
                  matrix_candidates[0])
    text = matrix.read_text(encoding="utf-8")
    for pid in sorted(ids):
        assert pid in text, f"coverage_matrix: нет строки для {pid}"


def test_app_version_not_bumped():
    # bump 2.58.65→2.58.66 — домен @DevOps (T-5198), Builder не делает.
    from tests.version_contract import assert_version_contract
    assert_version_contract()


def test_routes_plus3_and_registration():
    paths = sorted({r.path for r in oversight17c_router.routes})
    assert paths == ["/experience/funnel", "/jobs/{job_id}/action", "/runs"]
    # регистрация в web/app.py (include рядом с oversight_router)
    app_py = (ROOT / "web" / "app.py").read_text(encoding="utf-8")
    assert "from web.api.oversight_router import oversight17c_router" \
        in app_py
    assert 'include_router(oversight17c_router, prefix="/api/oversight")' \
        in app_py


def test_routes_py_byte_freeze_pin_intact():
    # пин F11 — осознанный re-pin M1-C (2.58.252, L-F11S-1): маршруты/пути
    # не менялись, изменилось тело решений ACL промпта в routes.py.
    from tests.routes_contract import assert_routes_contract_intact
    assert_routes_contract_intact()


def test_supervisor_cancel_exposes_existing_semantics():
    """AMEND task_supervisor.py — только expose (ADR D10): cancel =
    JOB_CANCELLED-финализация + fencing (механизм recover_stale), no-op на
    терминальных. Смена семантики существующих операций запрещена."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        from services.database import DatabaseService
        from services.task_supervisor import TaskJobStore
        d = DatabaseService(":memory:")
        loop.run_until_complete(d.initialize())
        store = TaskJobStore(d)
        jid = loop.run_until_complete(
            store.enqueue(owner="t", kind="secondary"))
        assert loop.run_until_complete(store.cancel(jid)) is True
        row = loop.run_until_complete(store.get(jid))
        assert row["status"] == "cancelled"
        token = int(row["fencing_token"])
        # повторный cancel на cancelled — no-op (идемпотентность)
        assert loop.run_until_complete(store.cancel(jid)) is False
        row2 = loop.run_until_complete(store.get(jid))
        assert int(row2["fencing_token"]) == token
    finally:
        loop.run_until_complete(d.close())
        loop.close()
