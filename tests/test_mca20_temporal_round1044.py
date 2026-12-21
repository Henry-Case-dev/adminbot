"""MCA-20 round 10.44 — контрактные тесты ядра временного фактчека (A/B/D).

Приёмки: A69 (старый forward + относительное «сегодня» → проверка от
original date, актуальность отделена), A70 (одинаковый claim в разные
даты/режимы → разные кеш-ключи; устаревший не выдан за свежий), A71
(неизвестная/спорная дата → unknown не заменён now; historical ≠ knowable),
A72-фрагменты (unknown origin без выдуманных message/date).

Spec: D1–D7/D9–D13 (mca-20-temporal-factcheck), §30.1–§30.3.
Запуск: .venv\\Scripts\\python.exe -m pytest tests/test_mca20_temporal_round1044.py -q
"""
import asyncio
import dataclasses
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services import mca_events
from services import factcheck_semantics as sem
from services import temporal_factcheck as tf
from services.search_aggregator import AllSearchEnginesFailedException


@pytest.fixture(autouse=True)
def _no_evidence_date_fetch(monkeypatch):
    """D10 (§18G.1): fetch дат публикаций web-evidence выключен в юнит-
    контуре (реальная сеть не тестируется); контракт parse/enrich —
    tests/test_asap8_v6_p1_d10_temporal.py."""
    monkeypatch.setattr(tf, "evidence_date_fetch_enabled", lambda: False)


# ── D1/CA-20-14: TemporalClaimEnvelope — новый frozen-DTO ───────────────────

class TestEnvelopeDto:
    def test_frozen_after_build(self):
        env = tf.TemporalClaimEnvelope(
            claim_id="tcl-1", chat_id=1, target_tg_message_id=10,
            target_revision=2, target_content_hash="h",
            trigger_tg_message_id=11, claim_text="текст", claim_span=None,
            source_type="text", attribution={}, origin_type="channel",
            origin_sender_user_id=None, origin_chat_id=-777,
            origin_display_name="Канал", repost_received_at=1760000000,
            original_published_at=1600000000,
            original_published_precision="day",
            claim_period_from=None, claim_period_to=None,
            claim_period_precision=None,
            date_source="telegram_origin", date_precision="day",
            date_timezone=None, date_uncertainty={},
            requested_mode="contextual", analysis_as_of=1760000000)
        with pytest.raises(dataclasses.FrozenInstanceError):
            env.claim_text = "подмена"

    def test_ca_20_14_symbol_not_reused(self):
        """Символ `ClaimEnvelope` занят mca-22 (services/claim_envelope.py):
        mca-20 экспортирует ТОЛЬКО TemporalClaimEnvelope; DTO mca-22 не
        расширяется (grep-гарантия: у класса mca-22 нет temporal-полей)."""
        import services.claim_envelope as ce
        import services.temporal_factcheck as tmod
        assert not hasattr(tmod, "ClaimEnvelope")
        assert hasattr(tmod, "TemporalClaimEnvelope")
        mca22_fields = {f.name for f in
                        dataclasses.fields(ce.ClaimEnvelope)}
        temporal_fields = {f.name for f in
                           dataclasses.fields(tmod.TemporalClaimEnvelope)}
        assert not ({"date_source", "requested_mode", "analysis_as_of"}
                    & mca22_fields)
        assert {"date_source", "requested_mode", "analysis_as_of"} \
            <= temporal_fields

    def test_field_contract_s30_1(self):
        """Поля ровно §30.1 `:1763` (сокращать нельзя — provenance A72)."""
        names = {f.name for f in
                 dataclasses.fields(tf.TemporalClaimEnvelope)}
        required = {
            "claim_id", "chat_id", "target_tg_message_id", "target_revision",
            "target_content_hash", "trigger_tg_message_id", "claim_text",
            "claim_span", "source_type", "attribution", "origin_type",
            "repost_received_at", "original_published_at",
            "original_published_precision", "claim_period_from",
            "claim_period_to", "date_source", "date_timezone",
            "date_uncertainty", "requested_mode", "analysis_as_of",
            "related_asset_id", "related_analysis_revision"}
        assert required <= names


# ── D2/D3: единый resolver из канонических метаданных ───────────────────────

class FakeDb:
    def __init__(self, rows=None):
        self.rows = rows or {}

    async def get_smart_message_origin_block(self, chat_id, tg_id):
        return self.rows.get((chat_id, tg_id))


def _row(origin_type="channel", origin_sent_at=1600000000, sent_at=1760000000,
         text="в 2019 году всё было иначе", current_revision=3,
         content_hash="abc"):
    return {
        "chat_id": 1, "tg_message_id": 10, "text": text, "caption": None,
        "sent_at": sent_at, "content_hash": content_hash,
        "current_revision": current_revision, "origin_type": origin_type,
        "origin_sent_at": origin_sent_at, "origin_sender_user_id": None,
        "origin_chat_id": -777, "origin_display_name": "Канал X",
        "author_name": None, "forward_source": "Канал X"}


class TestBuildEnvelope:
    @pytest.mark.asyncio
    async def test_telegram_origin_wins(self):
        db = FakeDb({(1, 10): _row()})
        env, reason = await tf.build_envelope(
            db, tf.InputRef(kind="reply", chat_id=1,
                            target_tg_message_id=10,
                            trigger_tg_message_id=11))
        assert reason is None
        assert env.date_source == "telegram_origin"
        assert env.original_published_at == 1600000000
        assert env.repost_received_at == 1760000000
        assert env.target_revision == 3
        assert env.target_content_hash == "abc"

    @pytest.mark.asyncio
    async def test_hidden_user_has_date(self):
        """D5: hidden_user — обычный MessageOrigin со date; скрытый автор
        ≠ неизвестная дата (SC-R2c)."""
        db = FakeDb({(1, 10): _row(origin_type="hidden_user",
                                   origin_sent_at=1600000000)})
        env, _ = await tf.build_envelope(
            db, tf.InputRef(kind="reply", chat_id=1,
                            target_tg_message_id=10))
        assert env.date_source == "telegram_origin"
        assert env.original_published_at == 1600000000

    @pytest.mark.asyncio
    async def test_plain_message_uses_message_date(self):
        db = FakeDb({(1, 10): _row(origin_type=None, origin_sent_at=None,
                                   sent_at=1650000000)})
        env, _ = await tf.build_envelope(
            db, tf.InputRef(kind="reply", chat_id=1,
                            target_tg_message_id=10))
        assert env.date_source == "telegram_message"
        assert env.original_published_at == 1650000000

    @pytest.mark.asyncio
    async def test_unknown_target_rejected_without_invention(self):
        """D2: невалидный target → отказ (`temporal_envelope_rejected`),
        без выдуманных подстановок."""
        db = FakeDb({})
        env, reason = await tf.build_envelope(
            db, tf.InputRef(kind="reply", chat_id=1,
                            target_tg_message_id=404))
        assert env is None
        assert reason == "temporal_envelope_rejected"

    @pytest.mark.asyncio
    async def test_tool_free_text_explicit_unknown(self):
        """D3/SC-R1c: tool без цели → free_text + explicit unknown origin;
        message/date не придумываются, now не подставляется."""
        env, reason = await tf.build_envelope(
            None, tf.InputRef(kind="tool", chat_id=5, claim_text="курс 100"))
        assert reason is None
        assert env.source_type == "free_text"
        assert env.date_source == "unknown"
        assert env.date_precision == "unknown"
        assert env.date_uncertainty == {"origin": "explicit_unknown"}
        assert env.original_published_at is None
        assert env.target_tg_message_id is None
        assert not env.origin_known

    @pytest.mark.asyncio
    async def test_envelope_keeps_canonical_dates_and_no_text_regex(self):
        """P0: envelope stores authoritative Telegram dates; claimed period
        comes from the model semantic scope, not regex over post text."""
        db = FakeDb({(1, 10): _row(origin_sent_at=1600000000,
                                   text="в 2019 году всё было иначе")})
        env, _ = await tf.build_envelope(
            db, tf.InputRef(kind="reply", chat_id=1,
                            target_tg_message_id=10))
        assert env.date_source == "telegram_origin"
        assert env.original_published_at == 1600000000
        assert env.claim_period_from is None
        assert env.date_uncertainty.get("conflicts") in (None, [])
        assert env.date_uncertainty.get("notes") in (None, [])

    @pytest.mark.asyncio
    async def test_invalid_text_date_is_not_recorded_by_regex(self):
        """P0: malformed text dates are not parsed by code; the model owns
        period meaning and unknown stays unknown."""
        db = FakeDb({(1, 10): _row(text="случилось 45.45.2022, говорят")})
        env, _ = await tf.build_envelope(
            db, tf.InputRef(kind="reply", chat_id=1,
                            target_tg_message_id=10))
        assert env.claim_period_from is None
        assert env.date_uncertainty.get("notes") in (None, [])
        # with a model scope the safe valid period is used only as supplied
        scope = sem.SemanticScope((), (sem.SemanticClaim(
            "c1", "случилось 45.45.2022, говорят", period="2022",
            period_from=1640995200, period_to=1672531199,
            period_precision="year"),), (), ())
        part = tf.decompose_claim(dataclasses.replace(
            env, semantic_scope=scope))[0]
        assert part.period_from == 1640995200


# ── D6/A69: относительные даты от автора фрагмента ──────────────────────────

class TestRelativeDates:
    @pytest.mark.asyncio
    async def test_today_resolves_to_original_2022_not_repost(self):
        """Model period is attached to the original date; repost date is
        kept separately and never substituted for the claimed period."""
        db = FakeDb({(1, 10): _row(origin_sent_at=1665277000,  # 2022-10-09
                                   sent_at=1760000000,         # 2025/26 repost
                                   text="сегодня случилось страшное")})
        env, _ = await tf.build_envelope(
            db, tf.InputRef(kind="reply", chat_id=1,
                            target_tg_message_id=10))
        assert env.original_published_at == 1665277000
        assert env.repost_received_at == 1760000000
        assert env.claim_period_from is None  # no regex over "сегодня"
        scope = sem.SemanticScope((), (sem.SemanticClaim(
            "c1", "сегодня случилось страшное", period="9 октября 2022",
            period_from=1665277000, period_to=1665363399,
            period_precision="day"),), (), ())
        part = tf.decompose_claim(dataclasses.replace(
            env, semantic_scope=scope))[0]
        year = tf.datetime.datetime.fromtimestamp(
            part.period_from, tf.datetime.timezone.utc).year
        assert year == 2022, "период «сегодня» обязан лечь на 2022, не на репост"
        assert part.period_from != env.repost_received_at

    def test_relative_without_author_date_stays_unknown(self):
        """No author date and no model period -> unknown; now not substituted."""
        env = _env_for_cache(claim_text="сегодня всё плохо",
                             original_published_at=None,
                             original_published_precision=None,
                             date_source="unknown", date_precision="unknown")
        parts = tf.decompose_claim(env)
        assert parts and parts[0].period_from is None
        assert parts[0].period_to is None and parts[0].precision is None
        period = tf._default_evaluated_period(env)
        assert period == {"from": None, "to": None, "precision": "unknown"}

    def test_tz_unknown_day_becomes_boundary_interval(self):
        """D6/TH-9 (tzr1): неизвестный TZ → интервал пограничных суток."""
        start, end = tf.tz_unknown_interval(1000000, 1086400)
        assert end - start == 86400 + 2 * 14 * 3600

    @pytest.mark.asyncio
    async def test_claim_period_beats_publication_for_content(self):
        """Model's claim period (2019) drives the part even if post is 2026."""
        db = FakeDb({(1, 10): _row(origin_sent_at=None, sent_at=1760000000,
                                   text="в 2019 году всё было иначе")})
        env, _ = await tf.build_envelope(
            db, tf.InputRef(kind="reply", chat_id=1,
                            target_tg_message_id=10))
        assert env.claim_period_precision is None
        scope = sem.SemanticScope((), (sem.SemanticClaim(
            "c1", "в 2019 году всё было иначе", period="2019",
            period_from=1546300800, period_to=1577836799,
            period_precision="year"),), (), ())
        enriched = dataclasses.replace(env, semantic_scope=scope)
        part = tf.decompose_claim(enriched)[0]
        assert part.precision == "year"
        assert tf.datetime.datetime.fromtimestamp(
            part.period_from, tf.datetime.timezone.utc).year == 2019
        assert env.original_published_at == 1760000000


# ── D7: режимы проверки ──────────────────────────────────────────────────────

class TestModes:
    def test_current_request(self):
        assert tf.resolve_requested_mode("фактчек, это сейчас правда?") \
            == ("current", True)

    def test_historical_request(self):
        assert tf.resolve_requested_mode("а было ли это верно тогда?") \
            == ("historical_truth", True)

    def test_knowable_only_explicit(self):
        assert tf.resolve_requested_mode("что автор мог знать на тот момент?") \
            == ("knowable_at_time", True)
        # knowable НИКОГДА автоматически: обычный текст → дефолт владельца.
        assert tf.resolve_requested_mode("обычное утверждение") \
            == ("contextual", False)

    def test_owner_default_used_and_validated(self):
        assert tf.resolve_requested_mode(None, "current") == ("current", False)
        # невалидный каталог-дефолт → безопасный contextual
        assert tf.resolve_requested_mode(None, "nonsense") \
            == ("contextual", False)


# ── D9/D12/D13: кеш — составной ключ, bypass, freshness ─────────────────────

def _env_for_cache(**overrides):
    base = dict(
        claim_id="tcl-c", chat_id=1, target_tg_message_id=10,
        target_revision=1, target_content_hash="h", trigger_tg_message_id=11,
        claim_text="курс доллара 100", claim_span=None, source_type="text",
        attribution={}, origin_type="channel", origin_sender_user_id=None,
        origin_chat_id=-777, origin_display_name="X",
        repost_received_at=1760000000, original_published_at=1700000000,
        original_published_precision="day", claim_period_from=None,
        claim_period_to=None, claim_period_precision=None,
        date_source="telegram_origin", date_precision="day",
        date_timezone=None, date_uncertainty={}, requested_mode="contextual",
        analysis_as_of=1760000000)
    base.update(overrides)
    return tf.TemporalClaimEnvelope(**base)


# P0-FACTCHECK-CORRECTIVE (§6.1, решение владельца 28.10.2026): кеш готовых
# вердиктов Fact-check удалён — бывший класс TestCacheKey (составной ключ,
# freshness-bucket/TTL, legacy-slug изоляция) проверял удалённую механику;
# актуальный контракт «повторный тезис → новая проверка» покрывают тесты
# TestF3RepeatFreshRun (tests/test_factcheck_p0_fc.py) и W1-matrix.


# ── D11/D10: вердикт — раздельные оси, guard misleading_reuse ────────────────

class TestVerdictGuard:
    def test_misleading_reuse_is_model_owned_not_downgraded_by_markers(self):
        """P0: temporal_status meaning belongs to the model; server only
        validates the enum and does not rewrite it by lexical markers."""
        plain = _env_for_cache(claim_text="старое утверждение без маркеров")
        v = tf.verdict_from_payload(
            {"factual_verdict": "supported", "temporal_status":
             "misleading_reuse"}, plain)
        assert v.temporal_status == "misleading_reuse"

    def test_misleading_reuse_with_markers_kept(self):
        marked = _env_for_cache(claim_text="происходит прямо сейчас, только что")
        v = tf.verdict_from_payload(
            {"factual_verdict": "refuted",
             "temporal_status": "misleading_reuse"}, marked)
        assert v.temporal_status == "misleading_reuse"

    def test_enums_validated_no_false_refuted(self):
        env = _env_for_cache()
        v = tf.verdict_from_payload(
            {"factual_verdict": "totally_true", "temporal_status": "hype"},
            env)
        assert v.factual_verdict == "insufficient_evidence"
        assert v.temporal_status == "unknown"
        assert v.assessment_mode == env.requested_mode
        assert v.as_of == env.analysis_as_of   # as_of из envelope, не now

    def test_reason_must_be_in_dictionary(self):
        env = _env_for_cache()
        v = tf.verdict_from_payload(
            {"factual_verdict": "supported", "temporal_status": "current",
             "reason": "made_up_reason"}, env)
        assert v.reason is None
        v2 = tf.verdict_from_payload(
            {"factual_verdict": "supported", "temporal_status": "current",
             "reason": "temporal_date_conflict"}, env)
        assert v2.reason == "temporal_date_conflict"


# ── D8: декомпозиция и temporal search ───────────────────────────────────────

class TestDecomposition:
    def test_multipart_own_periods(self):
        scope = sem.SemanticScope((), (
            sem.SemanticClaim(
                "c1", "В 2019 году цену подняли.", period="2019",
                period_from=1546300800, period_to=1577836799,
                period_precision="year"),
            sem.SemanticClaim(
                "c2", "А в 2024 её снова подняли.", period="2024",
                period_from=1704067200, period_to=1735689599,
                period_precision="year"),
        ), (), ())
        env = dataclasses.replace(
            _env_for_cache(claim_text="В 2019 году цену подняли. А в 2024 "
                                      "её снова подняли."),
            semantic_scope=scope)
        parts = tf.decompose_claim(env)
        assert [p.part_id for p in parts] == ["c1", "c2"]
        assert [p.precision for p in parts] == ["year", "year"]
        y0 = tf.datetime.datetime.fromtimestamp(
            parts[0].period_from, tf.datetime.timezone.utc).year
        y1 = tf.datetime.datetime.fromtimestamp(
            parts[1].period_from, tf.datetime.timezone.utc).year
        assert (y0, y1) == (2019, 2024)

    def test_numeric_claims_reuse_mca15_shape(self):
        """CA-20-3: model numeric assertions map to NumericClaim shape."""
        assertion = {"object": "город", "metric": "население",
                     "value": 1200000, "unit": "человек",
                     "sign": "+", "period": "2024", "base": "2020"}
        scope = sem.SemanticScope((), (sem.SemanticClaim(
            "c1", "город вырос на 1 200 000 человек",
            numeric_assertions=({**assertion, "valid": True,
                                 "problems": []},)),), (), ())
        env = dataclasses.replace(
            _env_for_cache(claim_text="город вырос на 1 200 000 человек"),
            semantic_scope=scope)
        parts = tf.decompose_claim(env)
        nums = [p.numeric for p in parts if p.numeric]
        assert nums and nums[0]["value"] == 1200000
        assert nums[0]["unit"] == "человек"
        assert nums[0]["metric_id"].startswith("fc:")
        assert parts[0].numeric_assertions[0]["value"] == 1200000

    def test_search_queries_come_only_from_semantic_scope(self):
        env_no_scope = _env_for_cache(claim_text="цены подняли",
                                      original_published_at=1546300800)
        assert tf.search_queries_for(
            tf.decompose_claim(env_no_scope), env_no_scope) == []
        scope = sem.SemanticScope((), (sem.SemanticClaim(
            "c1", "цены подняли"),), (), (
            sem.ScopeQuery("цены подняли 2019", "base", True),
            sem.ScopeQuery("{'private': true}", "base", False),))
        env = dataclasses.replace(env_no_scope, semantic_scope=scope)
        queries = tf.search_queries_for(tf.decompose_claim(env), env)
        assert queries == ["цены подняли 2019"]
        blocked = dataclasses.replace(scope, public_search_blocked=True,
                                      block_reason="private")
        env_blocked = dataclasses.replace(env_no_scope, semantic_scope=blocked)
        assert tf.search_queries_for(
            tf.decompose_claim(env_blocked), env_blocked) == []


# ── F-1/TH-5 (R3b): отказ поиска → honest insufficient, никогда refuted ─────

class TestNoFalseVerdicts:
    @staticmethod
    def _service(aggregator, llm):
        from services.factcheck_service import FactCheckService
        return FactCheckService(aggregator, llm)

    @pytest.mark.asyncio
    async def test_search_engines_down_gives_insufficient(self):
        class DownAggregator:
            async def search(self, q, max_symbols=None, **kw):
                raise AllSearchEnginesFailedException(
                    "engines down", reason="provider_error")

        class FakeLLM:
            async def generate(self, messages, **kwargs):
                return ("{\"factual_verdict\": \"supported\", "
                        "\"temporal_status\": \"current\"}")

        scope = sem.SemanticScope((), (sem.SemanticClaim(
            "c1", "курс доллара 100"),), (), (
            sem.ScopeQuery("курс доллара 100", "base", True),))
        env = dataclasses.replace(_env_for_cache(), semantic_scope=scope)
        run = await self._service(DownAggregator(), FakeLLM()) \
            .check_claim_envelope(env)
        assert run.verdict.factual_verdict == "insufficient_evidence"
        assert run.verdict.reason == "provider_unavailable"
        assert run.evidence_rows == ()

    @pytest.mark.asyncio
    async def test_missing_source_not_proof_of_fake(self):
        """F-2/CA-20-10: evidence without published_at keeps honest unknown;
        absence of a date is not proof of fabrication."""
        class FakeAggregator:
            async def search(self, q, max_symbols=None, **kw):
                return ("Статья\nСниппет без даты\nhttps://example.com/a")

        class FakeLLM:
            async def generate(self, messages, **kwargs):
                if "СТРОГО JSON" in messages[0]["content"] or \
                        messages[0]["content"].startswith("Ты — фактчек"):
                    return ("{\"factual_verdict\": \"insufficient_evidence\","
                            " \"temporal_status\": \"unknown\", "
                            "\"reason\": \"temporal_source_unavailable\"}")
                return "Недостаточно данных"

        scope = sem.SemanticScope((), (sem.SemanticClaim(
            "c1", "курс доллара 100"),), (), (
            sem.ScopeQuery("курс доллара 100", "base", True),))
        env = dataclasses.replace(_env_for_cache(), semantic_scope=scope)
        run = await self._service(FakeAggregator(), FakeLLM()) \
            .check_claim_envelope(env)
        assert run.verdict.factual_verdict == "insufficient_evidence"
        assert run.verdict.reason == "temporal_source_unavailable"
        assert run.evidence_rows and run.evidence_rows[0]["published_at"] is None
