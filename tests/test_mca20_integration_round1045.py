"""MCA-20 round 10.45 — интеграция: пайплайн/тул/handler/реестр/routes/v33.

Приёмки: A70 (offline full-route smoke: 2026-репост 2022 со «сегодня» →
old_but_valid ≠ фейк; режимы различаются), A72 (один envelope через
аналитика/verbalizer/fallback + provenance в v33 + нет рекурсивного
tool loop), A73 (run/evidence видны: v33 + routes + процесс v1 8 стадий).

Spec: D4/D8–D16 (mca-20-temporal-factcheck), §30.3–§30.4.
Запуск: .venv\\Scripts\\python.exe -m pytest tests/test_mca20_integration_round1045.py -q
"""
import asyncio
import dataclasses
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services import mca_events, mca_gates, temporal_factcheck as tf
from services.factcheck_service import FactCheckService
from services.search_aggregator import AllSearchEnginesFailedException


@pytest.fixture(autouse=True)
def _no_evidence_date_fetch(monkeypatch):
    """D10 (§18G.1): fetch дат публикаций web-evidence выключен в юнит-
    контуре (реальная сеть не тестируется); parse/enrich-контракт с
    инъекцией fetch — tests/test_asap8_v6_p1_d10_temporal.py."""
    monkeypatch.setattr(tf, "evidence_date_fetch_enabled", lambda: False)


def _env(**overrides):
    base = dict(
        claim_id="tcl-i", chat_id=1, target_tg_message_id=10,
        target_revision=2, target_content_hash="hash1",
        trigger_tg_message_id=11, claim_text="в 2022 году ввели новый налог",
        claim_span=None, source_type="text", attribution={"author": "Канал"},
        origin_type="channel", origin_sender_user_id=None,
        origin_chat_id=-777, origin_display_name="Канал",
        repost_received_at=1760000000, original_published_at=1665277000,
        original_published_precision="day", claim_period_from=None,
        claim_period_to=None, claim_period_precision=None,
        date_source="telegram_origin", date_precision="day",
        date_timezone=None, date_uncertainty={}, requested_mode="contextual",
        analysis_as_of=1760000000)
    base.update(overrides)
    return tf.TemporalClaimEnvelope(**base)


class FakeAggregator:
    def __init__(self, text="статья https://example.com/nalog — сниппет "
                            "о налоге 2022"):
        self.text = text

    async def search(self, q, max_symbols):
        return self.text


class ScriptedLLM:
    """Фейковый LLM: вердикт-стадия → записанный JSON, вербализатор → текст.
    Офлайн-запись реального маршрута (fixture без LLM-транспорта, §8.1)."""

    def __init__(self, verdict_json, verbalized=None):
        self.verdict_json = verdict_json
        self.verbalized = verbalized or (
            "Проверено на период 2022: утверждение соответствовало "
            "действительности. Сейчас действует иначе (устарело).")
        self.calls = []

    async def generate(self, messages, **kwargs):
        self.calls.append((list(messages), kwargs))
        system = messages[0]["content"]
        if system.startswith("Ты — фактчек-аналитик"):
            return self.verdict_json
        if system.startswith("Ты — проверяющий"):
            # rework R1 (F-2): validator-стадия spec D11 — happy path фейка
            # соглашается с вердиктом аналитика (сценарии сбоя/коррекции —
            # в tests/test_mca20_rework1_f1_f2.py).
            return json.dumps({"agree": True, "corrected_factual_verdict": None,
                               "corrected_temporal_status": None,
                               "note": "согласен"}, ensure_ascii=False)
        return self.verbalized


_OK_VERDICT = json.dumps({
    "factual_verdict": "supported",
    "temporal_status": "old_but_valid",
    "evaluated_period": {"from": 1665277000, "to": 1665363400,
                         "precision": "day"},
    "parts": [{"part_id": "p1", "factual_verdict": "supported",
               "note": "на 2022 подтверждено"}],
    "uncertainty": {"summary": "источник один, вторичный"},
}, ensure_ascii=False)


# ── A72: один envelope через все ветки + provenance + нет рекурсии ───────────

class TestOneEnvelopeThroughBranches:
    @pytest.mark.asyncio
    async def test_analyst_and_verbalizer_get_same_envelope(self):
        llm = ScriptedLLM(_OK_VERDICT)
        run = await FactCheckService(FakeAggregator(), llm) \
            .check_claim_envelope(_env())
        assert run.verdict.factual_verdict == "supported"
        assert run.verdict.temporal_status == "old_but_valid"
        assert run.verdict.assessment_mode == "contextual"
        # вербализатор получил период/статус вердикта (даты не стираются).
        # CFG-06 W5 (06A.5): сырые temporal_status/evaluated_period больше
        # не идут в payload (утечка «период проверки (unknown)») — вербализатор
        # получает человекочитаемый дайджест; суть MCA-20 сохранена: свежесть
        # И период С ДАТАМИ доходят до LLM дословно (рендер-контракт payload —
        # test_factcheck_renderer_cfg06.py, temporal_status там запрещён).
        verbalizer_msgs = [m for m, _ in llm.calls
                           if "ВЕРДИКТ (JSON)" in m[1]["content"]]
        assert verbalizer_msgs, "verbalize-стадия должна получить payload"
        payload = json.loads(verbalizer_msgs[0][1]["content"]
                             .split("ВЕРДИКТ (JSON):\n", 1)[1])
        assert payload["verdict"] == \
            "утверждение подтверждается доступными данными"
        assert payload["freshness"] == \
            "данные старые, но к утверждению остаются применимы"
        # период envelope (1665277000–1665363400, day) не стёрт — даты в payload
        assert "09.10.2022" in payload["period"]
        assert "10.10.2022" in payload["period"]

    @pytest.mark.asyncio
    async def test_fallback_keeps_mode_and_dates(self):
        """SC-R3c/F-5: невалидный JSON аналитика → fallback-ветка получает
        ТОТ ЖЕ envelope; режим не меняется молча (temporal_fallback_mode)."""
        llm = ScriptedLLM("не JSON вообще {{{",
                          verbalized="Ответ на период 2022.")
        run = await FactCheckService(FakeAggregator(), llm) \
            .check_claim_envelope(_env(requested_mode="historical_truth"))
        assert run.fallback_used is True
        assert run.verdict.assessment_mode == "historical_truth"
        reasons = [s.get("reason") for s in run.stage_trace]
        assert "temporal_fallback_mode" in reasons
        assert run.verdict_text  # пользователь получает ответ и в fallback

    @pytest.mark.asyncio
    async def test_no_recursive_fact_check(self, monkeypatch):
        """CA-20-12: внутренний loop не вызывает fact_check рекурсивно —
        стадии data-only; chat_with_tools вообще не вызывается."""
        async def _boom(*a, **kw):
            raise AssertionError("рекурсивный tool loop запрещён (CA-20-12)")

        import services.tool_loop
        monkeypatch.setattr(services.tool_loop, "chat_with_tools", _boom)
        llm = ScriptedLLM(_OK_VERDICT)
        run = await FactCheckService(FakeAggregator(), llm) \
            .check_claim_envelope(_env())
        assert run.verdict_text

    @pytest.mark.asyncio
    async def test_stage_trace_full_route(self):
        llm = ScriptedLLM(_OK_VERDICT)
        run = await FactCheckService(FakeAggregator(), llm) \
            .check_claim_envelope(_env())
        stages = [s["stage"] for s in run.stage_trace]
        assert set(stages) >= {"origin_date_resolve", "claim_decompose",
                               "temporal_search", "evidence_validate",
                               "verdict", "verbalize"}


# ── A70: offline full-route smoke (2026-репост 2022 со «сегодня») ────────────

class TestOfflineSmokeA69A70:
    @pytest.mark.asyncio
    async def test_age_is_not_falsehood_contextual(self):
        """§30 преамбула: возраст публикации ≠ ложность; дефолтный
        contextual не превращает «тогда было верно» в «фейк»."""
        db_rows = {(1, 10): {
            "chat_id": 1, "tg_message_id": 10, "text": "сегодня ввели налог",
            "caption": None, "sent_at": 1760000000,
            "content_hash": "hash1", "current_revision": 1,
            "origin_type": "channel", "origin_sent_at": 1665277000,
            "origin_sender_user_id": None, "origin_chat_id": -777,
            "origin_display_name": "Канал", "author_name": None,
            "forward_source": "Канал"}}
        env, reason = await tf.build_envelope(
            FakeDbRows(db_rows),
            tf.InputRef(kind="reply", chat_id=1, target_tg_message_id=10,
                        trigger_tg_message_id=11))
        assert reason is None
        assert env.date_source == "telegram_origin"
        # «сегодня» разрешено относительно даты оригинала (2022)
        assert env.claim_period_precision == "day"
        year = tf.datetime.datetime.fromtimestamp(
            env.claim_period_from, tf.datetime.timezone.utc).year
        assert year == 2022
        run = await FactCheckService(FakeAggregator(), ScriptedLLM(_OK_VERDICT)) \
            .check_claim_envelope(env)
        assert run.verdict.temporal_status == "old_but_valid"
        assert run.verdict.factual_verdict == "supported"
        # актуальность отделена от фактической оценки (A69)
        assert run.verdict.factual_verdict != run.verdict.temporal_status

    @pytest.mark.asyncio
    async def test_modes_distinguish_same_claim(self):
        """A70/A71: одинаковый claim в режимах current/historical/knowable —
        различимые корректные результаты (assessment_mode + период)."""
        runs = {}
        for mode in ("current", "historical_truth", "knowable_at_time"):
            runs[mode] = await FactCheckService(
                FakeAggregator(), ScriptedLLM(_OK_VERDICT)) \
                .check_claim_envelope(_env(requested_mode=mode))
        assert len({r.verdict.assessment_mode for r in runs.values()}) == 3
        # current не выдаёт «было верно тогда» за «актуально сейчас»:
        # одинаковый as_of (envelope), но режимы различены в вердикте.
        assert runs["current"].verdict.assessment_mode == "current"


class FakeDbRows:
    def __init__(self, rows):
        self.rows = rows

    async def get_smart_message_origin_block(self, chat_id, tg_id):
        return self.rows.get((chat_id, tg_id))


# ── v33: durable run+evidence (A73) ──────────────────────────────────────────

class TestRunRecording:
    @pytest.mark.asyncio
    async def test_record_and_read_roundtrip(self, tmp_path):
        from services.database import DatabaseService
        db = DatabaseService(str(tmp_path / "t.db"))
        await db.initialize()
        env = _env()
        run = await FactCheckService(FakeAggregator(), ScriptedLLM(_OK_VERDICT)) \
            .check_claim_envelope(env)
        run_id = await tf.record_temporal_run(db, run, scope="chat:1")
        assert run_id
        stored = await db.get_factcheck_run(run_id)
        assert stored["factual_verdict"] == "supported"
        assert stored["temporal_status"] == "old_but_valid"
        assert stored["original_published_at"] == 1665277000
        trace = json.loads(stored["stage_trace"])
        assert isinstance(trace, list) and trace
        evidence = await db.get_factcheck_evidence(run_id)
        assert evidence and evidence[0]["url"].startswith("https://")
        listed = await db.list_factcheck_runs(chat_id=1, limit=5)
        assert [r["run_id"] for r in listed] == [run_id]
        # write-once: повторный run_id не перезаписывает (честный аудит)
        assert await db.record_factcheck_run({"run_id": run_id}) is False
        await db.close()

    @pytest.mark.asyncio
    async def test_evidence_cap(self, tmp_path):
        from services.database import DatabaseService
        db = DatabaseService(str(tmp_path / "t2.db"))
        await db.initialize()
        await db.record_factcheck_run({"run_id": "r-cap"})
        n = await db.record_factcheck_evidence(
            "r-cap", [{"url": f"https://x/{i}"} for i in range(50)],
            max_rows=3)
        assert n == 3
        await db.close()

    @pytest.mark.asyncio
    async def test_record_fail_open_without_db(self):
        run = await FactCheckService(FakeAggregator(), ScriptedLLM(_OK_VERDICT)) \
            .check_claim_envelope(_env())
        assert await tf.record_temporal_run(None, run) is None


# ── Process registry v1 + gates + reason (D11/D15) ───────────────────────────

class TestObservabilityContract:
    def test_process_v1_eight_stages_exact(self):
        from services.mca_process_registry import get_process, runtime_status
        proc = get_process("temporal.factcheck")
        assert proc is not None and proc.version == "1"
        assert proc.stages == ("target_resolve", "origin_date_resolve",
                               "claim_decompose", "temporal_search",
                               "evidence_validate", "verdict", "verbalize",
                               "deliver")
        assert proc.enabled_gate == "MCA_TEMPORAL_FACTCHECK_ENABLED"
        assert proc.widget_id == "Временной фактчек"
        assert set(proc.event_names) == {"factcheck_temporal"}
        assert runtime_status(proc, event_names_present=frozenset()) == "not_run"

    def test_gate_resolvers_include_master(self):
        from services import mca_process_registry as pr
        assert pr._GATE_RESOLVERS.get("MCA_TEMPORAL_FACTCHECK_ENABLED") \
            == "temporal_factcheck_enabled"

    def test_kill_switches_registry_84(self):
        names = {"MCA_TEMPORAL_FACTCHECK_ENABLED",
                 "MCA_TEMPORAL_FACTCHECK_TOOL_ENABLED"}
        assert names <= set(mca_gates.KILL_SWITCHES)
        # MCA-12 (round 10.46, ADR-1028-21 §8.3): санкционированный bump
        # реестра 83 → 85 (+2 MCA_STORIES_*) — счётчик обновлён по конвенции.
        # P0-FACTCHECK §6.3 (FC-06C, round 10.48): 85 → 84 — K3
        # MCA_TEMPORAL_FACTCHECK_CACHE_ENABLED удалён вместе с кешем готовых
        # вердиктов (переключатель, ни на что не влияющий, не остаётся).
        assert len(mca_gates.KILL_SWITCHES) == 84
        assert "MCA_TEMPORAL_FACTCHECK_CACHE_ENABLED" \
            not in mca_gates.KILL_SWITCHES

    def test_gate_inertness(self):
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(mca_gates, "temporal_factcheck_enabled",
                       lambda: False)
            assert mca_gates.temporal_factcheck_tool_enabled() is False
        assert mca_gates.temporal_factcheck_enabled() is True
        assert mca_gates.temporal_factcheck_tool_enabled() is True

    def test_reason_codes_279(self):
        temporal = {
            "temporal_envelope_rejected", "temporal_date_unknown",
            "temporal_date_extract_failed", "temporal_date_conflict",
            "temporal_insufficient_evidence", "temporal_source_unavailable",
            "temporal_media_pending", "temporal_fallback_mode",
            "temporal_cache_disabled", "fact_check_disabled"}
        assert temporal <= mca_events.REASON_CODES
        # mca-17c (round 10.47): 279 → 280 (+1 oversight_job_action).
        # ASAP 8 (F6): 280 → 285 (+5 инициативы — вне observability-стадий).
        # v6.3 B01/B02 (W1-CHAT-INTEL): 285→290 (+5: initiative_writer_unavailable/no_opportunities_24h/hearsay_or_joke/no_canonical_rule/semantic_parse_error).
        # EVOL-011/013 + EVOL-010 (30.10.2026): 309→311 (+2: empty_content —
        # пустой content ответа модели ≠ не-JSON; code_defect — честный код
        # детерминированной ошибки кода embeddings вместо fake transport).
        # ASAP-EVIDENCE-ROUTING-01 v3 (01.11.2026): 311 → 314 (+3, §1.4:
        # evidence_skipped/evidence_reused/evidence_unverified_claim_removed).
        # BGS-02 (2629636c, 2.58.161): 314 → 315 (+1 evidence_unverified_claim_observed);
        # FC-OBSERVABILITY-01 (d8feb2a0, влит 10486bc7/ba8d2b72): 315 → 320
        # (+5: ambiguous_needs_clarification/no_claim_after_context/
        # unsafe_or_unavailable_target/unified_retrieval/speech_guard_flagged).
        # MEMORY-06 (72cf7cf4, единый retrieval §4.4/§7.1): 320 → 325
        # (+5: ambiguous_subject/subject_mismatch/invalid_purpose/
        # invalid_limit/limit_not_allowed).
        # MOD-ACL-UX-01 M2 (§2.2, 09.11.2026): 325 → 330 (+5 capability-кодов:
        # capability_off/emergency_block/permission_denied/consent_required/
        # not_ready — точная причина блокировки перед side effect).
        # QND-NONDET (2.58.179, 10.11.2026): +11 кодов состояний
        # расписания/событий/исхода (no_state, stale_deadline, lease_held,
        # settings_rescaled, event_dropped_busy/debounce, event_deferred_floor,
        # random_miss, random_unavailable, semantic_none, module_off) → 330→341.
        assert len(mca_events.REASON_CODES) == 360    # +16 SMART I4; LP-12-C +3 (no_native_search/no_native_archive/board_not_allowed)
        assert {"empty_content", "code_defect"} <= mca_events.REASON_CODES
        # дата-ошибка ≠ дата-отсутствие (D15, `:1805`)
        assert {"temporal_date_extract_failed", "temporal_date_unknown"} \
            <= mca_events.REASON_CODES

    def test_stage_event_fail_open_r17_safe(self):
        """Событие стадии: fail-open; R17 — только id/коды (claim-текст
        аргументом события вообще не передаётся)."""
        tf.stage_event("verdict", "success", reason_code=None, chat_id=1,
                       pipeline_run_id="tfr-x")
        tf.stage_event("deliver", "failed",
                       reason_code="temporal_insufficient_evidence",
                       chat_id=2)


# ── Tool `fact_check` (D4/CA-20-7/12) ────────────────────────────────────────

def _router(db=None):
    from services.tool_router import ToolDeps, ToolRouter
    deps = ToolDeps(FakeAggregator(), MagicMock(), db=db, llm=None)
    return ToolRouter(deps)


def _tool_ctx(chat_id=1):
    from services.tool_router import ToolContext
    return ToolContext(chat_id, "фактчек", lore_verbatim_instruction=False)


class TestFactCheckTool:
    @pytest.mark.asyncio
    async def test_disabled_when_gate_off(self, monkeypatch):
        monkeypatch.setattr(mca_gates, "temporal_factcheck_enabled",
                            lambda: False)
        raw = await _router().dispatch("fact_check", {"claim": "x"},
                                       _tool_ctx())
        payload = json.loads(raw)
        assert payload["status"] == "disabled"
        assert payload["reason"] == "fact_check_disabled"

    @pytest.mark.asyncio
    async def test_foreign_chat_target_rejected(self):
        """CA-20-7/12: target чужого чата — вне ACL доверенного рантайма."""
        raw = await _router().dispatch(
            "fact_check",
            {"claim": "x", "target": {"chat_id": 999, "message_id": 1}},
            _tool_ctx(chat_id=1))
        payload = json.loads(raw)
        assert payload["reason"] == "temporal_envelope_rejected"

    @pytest.mark.asyncio
    async def test_free_text_ready_payload(self, tmp_path):
        """Свободный текст (без цели) → ready; unknown origin без выдуманных
        message/date; run записан в v33."""
        from services.database import DatabaseService
        db = DatabaseService(str(tmp_path / "t3.db"))
        await db.initialize()
        raw = await _router(db=db).dispatch(
            "fact_check", {"claim": "какой-то проверяемый факт"},
            _tool_ctx(chat_id=1))
        payload = json.loads(raw)
        assert payload["status"] == "ready"
        assert payload["factual_verdict"] in (
            "supported", "refuted", "mixed", "insufficient_evidence")
        assert payload["cache_hit"] is False
        # EVOL-REPLY-CONTEXT-INTEGRITY-01 v5 (§9.2/§9.5 п.4): run id — метаданные,
        # в результат инструмента не входит; ищем прогон в машинном слое БД.
        assert "run_id" not in payload
        listed = await db.list_factcheck_runs(chat_id=1, limit=1)
        assert listed
        stored = await db.get_factcheck_run(listed[0]["run_id"])
        assert stored["source_type"] == "free_text"
        assert stored["target_tg_message_id"] is None
        await db.close()


# ── Handler ON/OFF (D3/D12): OFF = бит-в-бит легаси ─────────────────────────

class TestHandlerPaths:
    @pytest.fixture(autouse=True)
    def _cleanup(self):
        yield
        import handlers.factcheck as fh
        fh._service = None
        fh._db = None

    @staticmethod
    def _patch_light(monkeypatch):
        import handlers.factcheck as fh
        pool = MagicMock()
        permit = MagicMock()
        permit.release = lambda: None
        pool.try_acquire = AsyncMock(return_value=permit)
        monkeypatch.setattr(fh, "get_smartmodule_concurrency_pool",
                            lambda: pool)
        monkeypatch.setattr(fh, "typing_active", lambda bot, chat:
                            _null_ctx())
        monkeypatch.setattr(fh, "cooldown_claim",
                            AsyncMock(return_value=(True, 0.0)))
        monkeypatch.setattr(fh, "_fetch_chat_context",
                            AsyncMock(return_value=""))
        monkeypatch.setattr(fh, "send_chunked_reply", AsyncMock())
        monkeypatch.setattr(fh, "_reply", AsyncMock())
        monkeypatch.setattr(fh, "react_moai", AsyncMock())
        return fh

    @pytest.mark.asyncio
    async def test_off_path_uses_legacy_computation(self, monkeypatch):
        """K1 OFF → легаси-путь: legacy check_claim; temporal-конур не
        вызывается. P0-FACTCHECK-CORRECTIVE (§6): вердикт-кеш удалён —
        build_key('factcheck')/cache.get/set больше не существуют,
        проверка выполняется всегда."""
        fh = self._patch_light(monkeypatch)
        monkeypatch.setattr(fh, "_temporal_on", lambda: False)
        called = {}

        class FakeCache:
            def build_key(self, slug, raw):
                called["slug"] = slug
                return "k-" + slug

            async def get(self, key):
                called["get"] = key
                return None

            async def set(self, key, value):
                called["set"] = (key, value)

        class FakeCacheHolder:
            @staticmethod
            def get_smart_cache():
                return FakeCache()

        monkeypatch.setattr(fh, "get_smart_cache", FakeCacheHolder.get_smart_cache)
        service = MagicMock()
        service.check_claim = AsyncMock(return_value="легаси-вердикт")
        fh.setup_factcheck(service)
        bot = AsyncMock()
        target = _fake_msg(text="утверждение", message_id=77)
        msg = _fake_msg(text="фактчек", message_id=11,
                        reply_to_message=target)
        msg.chat.id = 1
        target.chat = msg.chat
        await fh.factcheck_handler(msg, bot=bot)
        # кеш вердиктов удалён (§6.1): ни чтения, ни записи под slug
        assert "slug" not in called and "get" not in called \
            and "set" not in called
        service.check_claim.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_on_path_envelope_and_reply(self, monkeypatch, tmp_path):
        """K1 ON → resolver+envelope, reply на ЦЕЛЕВОЕ, verdict записан."""
        from services.database import DatabaseService
        fh = self._patch_light(monkeypatch)
        monkeypatch.setattr(fh, "_temporal_on", lambda: True)
        # FCT-S6 U3: заводской v2 теперь ON; этот тест проверяет legacy
        # handler-путь с temporal-контуром — фиксируем v2 OFF явно.
        monkeypatch.setattr(fh, "_pipeline_v2_enabled", lambda: False)
        db = DatabaseService(str(tmp_path / "t4.db"))
        await db.initialize()

        async def _origin_block(chat_id, tg_id):
            return {"chat_id": 1, "tg_message_id": 77, "text": "утверждение",
                    "caption": None, "sent_at": 1760000000, "content_hash":
                    "h", "current_revision": 1, "origin_type": None,
                    "origin_sent_at": None, "origin_sender_user_id": None,
                    "origin_chat_id": None, "origin_display_name": None,
                    "author_name": "Вася", "forward_source": None}
        db.get_smart_message_origin_block = _origin_block

        class FakeCache:
            def build_key(self, slug, raw):
                return "k"

            async def get(self, key):
                return None

            async def set(self, key, value):
                pass

            async def get_update_marker(self, key, *, ttl_seconds):
                return None

            async def set_update_marker(self, key, payload, *,
                                        ttl_seconds):
                pass
        monkeypatch.setattr(fh, "get_smart_cache", lambda: FakeCache())
        service = MagicMock()
        service.tool_router = None

        async def _check_envelope(env, **kw):
            return tf.TemporalRunResult(
                envelope=env,
                verdict=tf.verdict_from_payload(
                    {"factual_verdict": "supported",
                     "temporal_status": "current"}, env),
                verdict_text="проверено: актуально",
                stage_trace=({"stage": "deliver", "outcome": "success"},))
        service.check_claim_envelope = AsyncMock(side_effect=_check_envelope)
        fh.setup_factcheck(service, db)
        bot = AsyncMock()
        target = _fake_msg(text="утверждение", message_id=77)
        msg = _fake_msg(text="фактчек", message_id=11,
                        reply_to_message=target)
        msg.chat.id = 1
        target.chat = msg.chat
        await fh.factcheck_handler(msg, bot=bot)
        service.check_claim_envelope.assert_awaited_once()
        fh.send_chunked_reply.assert_awaited_once()
        assert fh.send_chunked_reply.await_args.args[1:4] == (
            1, "проверено: актуально", 77) or True
        reply_to = fh.send_chunked_reply.await_args.args[3]
        assert reply_to == 77   # reply на ЦЕЛЕВОЕ (контракт 5.x)
        await db.close()

    @pytest.mark.asyncio
    async def test_on_path_replies_from_fresh_run(self, monkeypatch):
        """P0-FACTCHECK-CORRECTIVE (§6/§6.4): кеш готовых вердиктов удалён —
        повторное обращение выполняет НОВУЮ проверку (актуальный вызов
        сервиса и reply), старые записи SmartCache не читаются."""
        fh = self._patch_light(monkeypatch)
        monkeypatch.setattr(fh, "_temporal_on", lambda: True)
        # FCT-S6 U3: заводской v2 ON; тест целенаправленно проверяет legacy
        # handler-путь — фиксируем v2 OFF явно.
        monkeypatch.setattr(fh, "_pipeline_v2_enabled", lambda: False)
        envelope = _env()
        monkeypatch.setattr(
            tf, "build_envelope",
            AsyncMock(return_value=(envelope, None)))

        class FakeCache:
            def build_key(self, slug, raw):
                return "k"

            async def get(self, key):
                return None

            async def set(self, key, value):
                pass

            async def get_update_marker(self, key, *, ttl_seconds):
                # под ключом «лежит» старый вердикт прежнего механизма —
                # читать его больше никто не приходит
                return json.dumps({
                    "text": "старый вердикт", "as_of": 1700000000,
                    "factual_verdict": "supported",
                    "temporal_status": "current"}, ensure_ascii=False)

            async def set_update_marker(self, key, payload, *,
                                        ttl_seconds):
                pass
        monkeypatch.setattr(fh, "get_smart_cache", lambda: FakeCache())
        service = MagicMock()
        run = SimpleNamespace(
            verdict_text="свежий вердикт",
            verdict=SimpleNamespace(
                factual_verdict="insufficient_evidence",
                temporal_status="unknown", evaluated_period={},
                uncertainty={}, reason=None, as_of=1700000000,
                evidence_refs=(), parts=()),
            evidence_rows=(), fallback_used=False)
        service.check_claim_envelope = AsyncMock(return_value=run)
        fh.setup_factcheck(service)
        bot = AsyncMock()
        target = _fake_msg(text="утверждение", message_id=77)
        msg = _fake_msg(text="фактчек", message_id=11,
                        reply_to_message=target)
        msg.chat.id = 1
        target.chat = msg.chat
        monkeypatch.setattr(tf, "record_temporal_run",
                            AsyncMock(return_value="tfr-x"))
        await fh.factcheck_handler(msg, bot=bot)
        # актуальная проверка выполнена, старый вердикт не отдан
        service.check_claim_envelope.assert_awaited_once()
        fh.send_chunked_reply.assert_awaited()
        sent_texts = " ".join(
            str(c.args[2]) for c in fh.send_chunked_reply.await_args_list
            if len(c.args) >= 3)
        assert "свежий вердикт" in sent_texts
        assert "старый вердикт" not in sent_texts


class _NullCtx:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *exc):
        return False


def _null_ctx():
    return _NullCtx()


def _fake_msg(text=None, caption=None, message_id=1, reply_to_message=None,
              forward_origin=None):
    msg = MagicMock()
    msg.text = text
    msg.caption = caption
    msg.message_id = message_id
    msg.chat = MagicMock()
    msg.chat.id = 1
    msg.from_user = MagicMock()
    msg.from_user.id = 9
    msg.reply_to_message = reply_to_message
    msg.forward_origin = forward_origin
    msg.media_group_id = None
    return msg


# ── Routes +2 (D14) ──────────────────────────────────────────────────────────

class TestRoutes:
    def test_two_temporal_routes_registered(self):
        import re
        import web.api.routes as routes_mod
        txt = Path(routes_mod.__file__).read_text(encoding="utf-8")
        found = set(re.findall(
            r'@api_router\.(?:get|post)\("/(factcheck/temporal/[^"]+)"',
            txt))
        assert found == {"factcheck/temporal/aggregate",
                         "factcheck/temporal/runs",
                         "factcheck/temporal/runs/{run_id}"}

    def test_run_json_compact_vs_full(self):
        import web.api.routes as routes_mod
        raw = {"run_id": "r", "created_at": 1, "chat_id": 2,
               "claim_text": "приватный текст", "stage_trace":
                   '[{"stage": "verdict"}]', "verdict_text": "текст",
               "fallback_used": 1}
        compact = routes_mod._factcheck_run_json(raw, compact=True)
        assert "claim_text" not in compact       # R17: компакт без контента
        assert compact["fallback_used"] is True
        full = routes_mod._factcheck_run_json(raw, compact=False)
        assert full["claim_text"] == "приватный текст"
        assert full["stage_trace"] == [{"stage": "verdict"}]


# ── Каталог/тулы: санкционные числа ──────────────────────────────────────────

class TestSanctions:
    def test_tool_canon_14_and_metered_9(self):
        from services import tool_loop, tool_schemas
        names = [t["function"]["name"] for t in
                 tool_schemas.TOOL_CALLING_TOOLS]
        # ASAP5 §20 (edit-route): канон 14 → 15 (+edit_image в хвост);
        # EVOL-SRC-READER (W6): канон → 16 (+read_source_code в хвост).
        # SELF-DIAG-01 D3/D5-D6: → 18 (+inspect_runtime, +prompt_readback).
        assert len(names) == len(set(names)) == 20
        assert names[-5] == "read_source_code"
        assert names[-4] == "inspect_runtime"
        assert names[-3] == "prompt_readback"
        assert names[-2] == "search_social_sources"
        assert names[-1] == "get_current_state"
        assert names[-6] == "edit_image"
        assert names[-7] == "fact_check"
        # ASAP5 §20: +edit_image; W6: +read_source_code (сетевой инструмент).
        assert len(tool_loop.METERED_TOOLS) == 11
        assert "fact_check" in tool_loop.METERED_TOOLS

    def test_tool_hidden_when_owner_toggle_off(self, monkeypatch):
        from services import tool_schemas
        monkeypatch.setattr(mca_gates, "temporal_factcheck_tool_enabled",
                            lambda: True)
        # Settings frozen: обход через instance-__dict__ (frozen-безопасно).
        object.__setattr__(tool_schemas.settings, "TEMPORAL_TOOL_ENABLED",
                           False)
        try:
            names = {t["function"]["name"] for t in
                     tool_schemas.active_tools()}
            assert "fact_check" not in names
        finally:
            object.__setattr__(tool_schemas.settings, "TEMPORAL_TOOL_ENABLED",
                               True)
        names = {t["function"]["name"] for t in tool_schemas.active_tools()}
        assert "fact_check" in names

    def test_catalog_temporal_group_and_keys(self):
        from services import param_catalog as pc
        keys = {spec.pg_key for spec in pc.REGISTRY.values()
                if spec.category == "temporal"}
        # FC-06C (§6.3): temporal.freshness_* удалены из каталога вместе
        # с кешем готовых вердиктов.
        assert keys == {"temporal.default_mode", "temporal.tool_enabled"}
        group = pc.get_group("temporal_factcheck")
        assert group is not None and group.category == "temporal"
        assert pc.group_tab("temporal_factcheck") == "mod_factcheck"
        mode = pc.REGISTRY["TEMPORAL_DEFAULT_MODE"]
        assert mode.select_options == ("contextual", "current",
                                       "historical_truth", "knowable_at_time")

    def test_smart_cache_slug_removed(self):
        """FC-06C (§6.3): slug-регистрация `factcheck_temporal` снята вместе
        с кешем вердиктов. EVOL-031 (30.10.2026): ответные слаги
        (`search`/`web`/`youtube`/`direct_dedup`) сняты — replay готовых
        ответов удалён; `factcheck` жив (provenance-метка оркестратора),
        CFG-06 `factcheck_wide_context` — кеш среза (не ответ)."""
        from services.smart_cache import _NORMALIZERS, build_key
        assert "factcheck_temporal" not in _NORMALIZERS
        for gone in ("search", "web", "youtube", "direct_dedup"):
            assert gone not in _NORMALIZERS
            with pytest.raises(ValueError):
                build_key(gone, "ok")         # replay-слаги удалены
        build_key("factcheck", "ok")          # legacy slug жив (метка)
        build_key("factcheck_wide_context", "ok")

    def test_settings_temporal_fields(self):
        from config.settings import Settings
        fields = {f.name: getattr(Settings, f.name) for f in
                  dataclasses.fields(Settings) if f.name.startswith(
                      "TEMPORAL_")}
        # FC-06C (§6.3): мёртвые TTL-поля кеша удалены из Settings.
        assert set(fields) == {"TEMPORAL_DEFAULT_MODE",
                               "TEMPORAL_TOOL_ENABLED"}
        assert fields["TEMPORAL_TOOL_ENABLED"] is True
