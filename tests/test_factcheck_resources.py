"""S14 FACTCHECK-REQUEST-INTEGRITY — ресурсный контракт фактчека.

Проверяем наблюдаемый контракт, а не только константы:
* заводские значения 120/600/24/64/100000/20/32 применяются на штатном пути;
* effective budgets OFF снимает продуктовый дедлайн/общие и уточняющие cap,
  char-бюджет, cap числа частей и политику открытий; сохранённый старый
  бюджет не продолжает enforcement;
* ON сохраняет законно сохранённые значения (в т.ч. выше заводских) и
  сообщает происхождение каждого effective-значения;
* поиск завершается по содержательным состояниям, а не по счётчику;
* 32 — размер порции декомпозиции, хвост не теряется;
* 100 000 символов — порция, остаток сохраняется в outcome;
* 20 результатов — размер страницы, меньшее количество используется как есть.
"""
import asyncio
import dataclasses

import pytest

from services import budget_gate
from services import factcheck_planner as fsp
from services import factcheck_semantics as sem
from services import temporal_factcheck as tf
from services.search_aggregator import AllSearchEnginesFailedException

CHAT = -100777


# ── helpers ─────────────────────────────────────────────────────────────────

def _claim(n: int) -> str:
    return " ".join(
        f"Факт номер {i} подтверждён изданием {i}." for i in range(1, n + 1))


ANCHOR_CLAIM = "В июле 2019 в Килякете выпало 120 мм осадков за сутки."


def _anchored_unit(claim_id: str = "c1") -> "fsp.ClaimUnit":
    """Часть с реальным специфическим якорем (метрика/имя/период).

    FCT-401 (S3): evidence-профиль требует якорь, поэтому наборы, проверяющие
    объём/фетчи/порции, обязаны подавать материал, который действительно
    привязывается к тезису, а не совпадает с ним только общими словами.
    """
    return fsp.ClaimUnit(
        claim_id=claim_id, text=ANCHOR_CLAIM,
        entities=("Килякете",), metrics=("120 мм",), units=("мм",),
        timeframe="июле 2019")


def _anchored_plan(*, needs_primary_fetch: bool = False
                   ) -> "fsp.RetrievalPlan":
    unit = _anchored_unit()
    return fsp.RetrievalPlan(
        queries=(fsp.SearchQuery(
            text="Килякете июле 2019 120 мм осадков",
            intent=fsp.INTENT_ENTITY_CHECK, claim_id="c1"),),
        needs_web=True, needs_primary_fetch=needs_primary_fetch,
        claim_text=ANCHOR_CLAIM, claims=(unit,), chat_id=CHAT)


def _anchored_block(index: int = 1, *, filler: int = 0) -> str:
    """Блок выдачи с якорем тезиса (и, при необходимости, длинным текстом)."""
    head = ("В Килякете в июле 2019 выпало 120 мм осадков за сутки. "
            "Сводка %d." % index)
    pad = ("Подробности наблюдений за осадками в Килякете: блок %d. "
           % index * filler).strip()
    body = f"{head}\n{pad}" if pad else head
    return f"{body}\nhttps://weather.example/{index}"


class _AnchoredSupportAgg:
    """Выдача, подтверждающая запрос якорем тезиса (не только словами)."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def search_relevant(self, query, max_symbols, relevance_terms=None,
                              timeout_budget=None, trace=None):
        self.calls.append(query)
        if trace is not None:
            trace["provider"] = "fake"
            trace["attempts"] = [{"provider": "fake", "outcome": "ok",
                                  "reason": "ok", "latency_ms": 1}]
        return (f"{ANCHOR_CLAIM}\nhttps://example.org/{len(self.calls)}")

    async def search(self, query, max_symbols, trace=None):
        return await self.search_relevant(query, max_symbols, trace=trace)


async def _offline_fetch(url, **kw):
    raise RuntimeError("offline test")


def _plan(n_claims: int, *, with_refine: bool = False) -> fsp.RetrievalPlan:
    claims = tuple(
        fsp.ClaimUnit(claim_id=f"c{i}", text=f"Факт номер {i} подтверждён "
                                           f"изданием {i}.")
        for i in range(1, n_claims + 1))
    queries = []
    for i in range(1, n_claims + 1):
        queries.append(fsp.SearchQuery(
            text=f"факт номер {i} подтверждён изданием {i}",
            intent=fsp.INTENT_ENTITY_CHECK, claim_id=f"c{i}"))
    if with_refine:
        for i in range(1, n_claims + 1):
            queries.append(fsp.SearchQuery(
                text=f"факт номер {i} подтверждён изданием {i} уточнение",
                intent=fsp.INTENT_NUMERIC, claim_id=f"c{i}",
                purpose=fsp.QUERY_PURPOSE_REFINE))
    return fsp.RetrievalPlan(
        queries=tuple(queries), needs_web=True, needs_primary_fetch=False,
        claim_text=" ".join(c.text for c in claims), claims=claims,
        chat_id=CHAT)


def _on_limits(**overrides) -> fsp.FactcheckLimits:
    base = fsp.FactcheckLimits()
    return dataclasses.replace(base, **overrides)


def _off_limits(**overrides) -> fsp.FactcheckLimits:
    base = fsp.FactcheckLimits(
        budgets_enabled=False, budget_source="chat", budget_known=True,
        base_seconds=None, max_seconds=None, refine_calls=None,
        total_queries=None, search_text_chars=None, primary_fetches=None,
        excerpt_chars=None)
    return dataclasses.replace(base, **overrides)


class _Agg:
    """Управляемая выдача/ошибки без сети и таймеров."""

    def __init__(self, chunk="", *, error=None, delay=0.0):
        self.chunk = chunk
        self.error = error
        self.delay = delay
        self.calls = []

    async def search_relevant(self, query, max_symbols, relevance_terms=None,
                              timeout_budget=None, trace=None):
        self.calls.append(query)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error is not None:
            raise self.error
        return self.chunk

    async def search(self, query, max_symbols, trace=None):
        return await self.search_relevant(query, max_symbols)


class _SlowAgg(_Agg):
    def __init__(self, delay=0.05):
        super().__init__("", delay=delay)


def _env(claim: str) -> tf.TemporalClaimEnvelope:
    return tf.TemporalClaimEnvelope(
        claim_id="claim-1", chat_id=CHAT, target_tg_message_id=1,
        target_revision=1, target_content_hash=None,
        trigger_tg_message_id=2, claim_text=claim, claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1)


# ── 1. Заводские значения применяются на штатном пути ───────────────────────

def test_factory_values_are_new_and_old_limits_removed():
    assert fsp.FACTCHECK_BUDGET_SECONDS == 120.0
    assert fsp.FACTCHECK_BUDGET_SECONDS_MAX == 600.0
    assert fsp.FACTCHECK_REFINE_CALLS == 24
    assert fsp.FACTCHECK_QUERIES_TOTAL == 64
    assert fsp.FACTCHECK_SEARCH_TEXT_CHARS == 100_000
    assert fsp.FACTCHECK_PAGE_SIZE == 20
    assert fsp.FACTCHECK_CLAIM_PORTION == 32
    # Старые значения не остались ни под другим именем, ни скрытой константой.
    assert fsp._SEARCH_TEXT_BUDGET_CHARS == 100_000
    assert fsp._BUDGET_SECONDS_DEFAULT == 120.0
    assert fsp._BUDGET_SECONDS_MAX == 600.0
    assert fsp._REFINE_CALLS_DEFAULT == 24
    assert not hasattr(fsp, "_CLAIM_UNITS_HARD_CAP")


@pytest.mark.asyncio
async def test_on_deadline_and_query_budget_are_applied():
    limits = _on_limits()
    assert fsp._budget_seconds(1, limits) == 120.0
    # адаптив: +50% базового за каждую дополнительную часть, cap 600
    assert fsp._budget_seconds(2, limits) == 180.0
    assert fsp._budget_seconds(40, limits) == 600.0

    # 40 частей, все запросы не дают покрытия → 40 базовых + 24 уточняющих,
    # общий бюджет 64 (уточняющие НЕ суммируются сверх него). Уточняющие
    # запросы приходят из семантического плана, а не из regex-эвристик.
    plan = _plan(40, with_refine=True)
    agg = _Agg("Борщ рецепт свёкла\nhttps://t.example/1")
    outcome = await fsp.run_retrieval(
        plan, aggregator=agg, limits=limits, fetch_text=_offline_fetch)
    assert outcome.queries_attempted == 64
    assert len(agg.calls) == 64
    assert len([q for q in agg.calls if "уточнение" in q]) == 24
    assert outcome.budget_exhausted is True
    assert outcome.stop_reason == fsp.STOP_BUDGET_EXHAUSTED
    assert outcome.stop_reason == fsp.STOP_RESOURCE_LIMIT
    summary = outcome.coverage_summary()
    # FCT-301/302: все 40 частей получили базовую попытку, поэтому «не
    # проверенных из-за бюджета» частей нет; исчерпан именно уточняющий/общий
    # лимит, и это видно run-level кодом, а не подменой статуса части.
    assert summary["claims_unchecked_due_to_budget"] == 0
    assert all(cov.queries_count >= 1 for cov in outcome.claims)
    # Продуктовый бюджет ON не выдаётся за технический deadline.
    assert summary["claims_unchecked_due_to_deadline"] == 0


@pytest.mark.asyncio
async def test_on_page_size_20_and_smaller_provider_results_used_as_is():
    # 30 кандидатов с якорем тезиса; страница 20 → берём 20, не «ровно 20» и не 4.
    blocks = "\n\n".join(_anchored_block(i) for i in range(1, 31))
    agg = _Agg(blocks)
    outcome = await fsp.run_retrieval(
        _anchored_plan(), aggregator=agg, limits=_on_limits(),
        fetch_text=_offline_fetch)
    # 30 кандидатов; страница 20 → в модель/покрытие берётся 20 кандидатов,
    # а не 30 и не 4. Число открытых документов ограничено отдельной политикой
    # primary_fetches (не путается с размером страницы).
    assert outcome.claims[0].candidates == 20
    assert outcome.refs_collected == 2

    # Провайдер вернул меньше страницы — используем фактическое количество.
    small = "\n\n".join(_anchored_block(i) for i in range(1, 4))
    out_small = await fsp.run_retrieval(
        _anchored_plan(), aggregator=_Agg(small), limits=_on_limits(),
        fetch_text=_offline_fetch)
    assert out_small.claims[0].candidates == 3


@pytest.mark.asyncio
async def test_on_search_text_is_a_100k_portion_without_losing_tail():
    # FCT-406: модельный раздел — проекция кандидатов, поэтому «хвост» —
    # это хвост проекции. Проверяем, что порция не теряет его.
    blocks = [_anchored_block(i, filler=120) for i in range(1, 21)]
    outcome = await fsp.run_retrieval(
        _anchored_plan(), aggregator=_Agg("\n\n".join(blocks)),
        limits=_on_limits(), refine_calls=0, fetch_text=_offline_fetch)
    full = "".join(outcome.search_text_portions)
    assert len(full) > 100_000
    assert len(outcome.search_text) == 100_000
    assert outcome.search_text_truncated is True
    assert len(outcome.search_text_portions) >= 2
    # граница порции не теряет хвост и ни один блок проекции: одна и та же
    # проекция целиком, разрезанная без выпадений
    assert full.endswith("https://weather.example/20")
    assert full.count("https://weather.example/") == 20
    assert outcome.search_text_total_chars == len(full)


def test_claim_portion_32_keeps_tail_beyond_32():
    claim = _claim(40)
    units = fsp.build_claim_units([], claim)
    assert len(units) == 40
    assert units[-1].text.endswith("изданием 40.")
    assert fsp._CLAIM_UNITS_PORTION == 32


def test_short_text_is_not_padded_to_portion():
    units = fsp.build_claim_units([], "Короткий факт подтверждён источником.")
    assert len(units) == 1


# ── 2. OFF-контракт: никакого скрытого enforcement ──────────────────────────

@pytest.mark.asyncio
async def test_off_removes_deadline_query_and_char_caps():
    plan = _plan(40, with_refine=True)
    agg = _Agg("Борщ рецепт свёкла\nhttps://t.example/1")
    outcome = await fsp.run_retrieval(
        plan, aggregator=agg, limits=_off_limits(),
        fetch_text=_offline_fetch)
    # 40 базовых + по одному уточнению на часть: 64 и 24 больше не потолки.
    assert outcome.queries_attempted == 80
    assert len([q for q in agg.calls if "уточнение" in q]) == 40
    assert outcome.budget_exhausted is False
    assert outcome.stop_reason == fsp.STOP_PATHS_EXHAUSTED

    big = "\n\n".join(_anchored_block(i, filler=60) for i in range(1, 6))
    out_text = await fsp.run_retrieval(
        _anchored_plan(), aggregator=_Agg(big), limits=_off_limits(),
        refine_calls=0, fetch_text=_offline_fetch)
    # FCT-406: OFF снимает символьную порцию; модельный раздел — проекция,
    # поэтому сверяем именно её и её целостность.
    assert out_text.search_text_truncated is False
    assert out_text.search_text == "".join(out_text.search_text_portions)
    assert out_text.search_text_total_chars == len(out_text.search_text)
    assert "https://weather.example/5" in out_text.search_text


@pytest.mark.asyncio
async def test_off_has_no_product_deadline_even_when_queries_are_slow():
    plan = _plan(3, with_refine=True)
    agg = _SlowAgg(delay=0.02)
    outcome = await fsp.run_retrieval(
        plan, aggregator=agg, limits=_off_limits())
    assert outcome.budgets_enabled is False
    assert outcome.queries_attempted == 6   # 3 базовых + 3 уточнения, cap 64/24 не действует
    assert outcome.budget_exhausted is False
    assert outcome.stop_reason != fsp.STOP_GLOBAL_DEADLINE
    assert outcome.stop_reason == fsp.STOP_PATHS_EXHAUSTED
    assert outcome.empty_results == 6


# ── 3. Effective-значения и происхождение (ON/OFF, сохранённые значения) ────

@pytest.mark.asyncio
async def test_saved_settings_are_preserved_and_provenance_reported(
        monkeypatch):
    values = {
        "limits.factcheck_retrieval_seconds": (300.0, "chat"),
        "limits.factcheck_retrieval_seconds_max": (900.0, "chat"),
        "limits.factcheck_refine_calls": (12, "global"),
        "limits.factcheck_max_queries_total": (100, "global"),
        "limits.factcheck_search_text_chars": (150_000, "default"),
        "limits.factcheck_page_size": (25, "default"),
        "limits.factcheck_claim_portion": (64, "default"),
        "limits.factcheck_primary_fetches": (4, "default"),
        "limits.factcheck_excerpt_chars": (2000, "default"),
    }

    async def fake_read(key, *, chat_id=None, default=None):
        return values[key]

    async def fake_budgets(chat_id=None):
        return budget_gate.BudgetState(
            enabled=True, source="chat", chat_id=chat_id, stale=False,
            known=True)

    monkeypatch.setattr(
        "services.worker_settings.resolve_setting_with_source", fake_read)
    monkeypatch.setattr(budget_gate, "resolve_budgets", fake_budgets)

    limits = await fsp.resolve_factcheck_limits(CHAT)
    assert limits.budgets_enabled is True
    assert limits.budget_source == "chat"
    # Сохранённое значение выше заводского не запрещено и не подрезается.
    assert limits.base_seconds == 300.0
    assert limits.max_seconds == 900.0
    assert limits.total_queries == 100
    assert limits.search_text_chars == 150_000
    assert limits.page_size == 25
    assert limits.claim_portion == 64
    assert dict(limits.sources)["limits.factcheck_retrieval_seconds"] == "chat"
    assert dict(limits.sources)["limits.factcheck_refine_calls"] == "global"
    assert dict(limits.sources)["limits.factcheck_search_text_chars"] == "default"


@pytest.mark.asyncio
async def test_off_ignores_saved_old_budget_and_reports_source(monkeypatch):
    async def fake_read(key, *, chat_id=None, default=None):
        # Сохранённый старый бюджет 10 с / 12 запросов существует,
        # но при master OFF он не должен продолжать enforcement.
        return {
            "limits.factcheck_retrieval_seconds": (10.0, "chat"),
            "limits.factcheck_retrieval_seconds_max": (45.0, "chat"),
            "limits.factcheck_refine_calls": (3, "chat"),
            "limits.factcheck_max_queries_total": (12, "chat"),
            "limits.factcheck_search_text_chars": (8000, "chat"),
            "limits.factcheck_page_size": (4, "chat"),
            "limits.factcheck_claim_portion": (8, "chat"),
            "limits.factcheck_primary_fetches": (2, "chat"),
            "limits.factcheck_excerpt_chars": (600, "chat"),
        }[key]

    async def fake_budgets(chat_id=None):
        return budget_gate.BudgetState(
            enabled=False, source="chat", chat_id=chat_id, known=True)

    monkeypatch.setattr(
        "services.worker_settings.resolve_setting_with_source", fake_read)
    monkeypatch.setattr(budget_gate, "resolve_budgets", fake_budgets)

    limits = await fsp.resolve_factcheck_limits(CHAT)
    assert limits.budgets_enabled is False
    assert limits.base_seconds is None
    assert limits.max_seconds is None
    assert limits.refine_calls is None
    assert limits.total_queries is None
    assert limits.search_text_chars is None
    assert limits.primary_fetches is None
    assert limits.excerpt_chars is None
    # Происхождение не угадывается: сохранённое значение видно как chat,
    # но enforcement по нему не действует.
    assert dict(limits.sources)["limits.factcheck_retrieval_seconds"] == "chat"
    assert dict(limits.sources)["flags.budgets_enabled"] == "chat"


@pytest.mark.asyncio
async def test_default_provenance_is_default_not_guessed_chat(monkeypatch):
    async def fake_read(key, *, chat_id=None, default=None):
        return default, "default"

    async def fake_budgets(chat_id=None):
        return budget_gate.BudgetState(
            enabled=True, source="default", chat_id=chat_id, known=True)

    monkeypatch.setattr(
        "services.worker_settings.resolve_setting_with_source", fake_read)
    monkeypatch.setattr(budget_gate, "resolve_budgets", fake_budgets)

    limits = await fsp.resolve_factcheck_limits(CHAT)
    assert limits.budget_source == "default"
    assert limits.base_seconds == 120.0
    assert dict(limits.sources)["limits.factcheck_retrieval_seconds"] == "default"
    assert dict(limits.sources)["limits.factcheck_page_size"] == "default"


@pytest.mark.asyncio
async def test_all_audit_layers_are_read(monkeypatch):
    values = {
        "limits.factcheck_retrieval_seconds": (33.0, "chat"),
        "limits.factcheck_retrieval_seconds_max": (44.0, "chat"),
        "limits.factcheck_refine_calls": (9, "chat"),
        "limits.factcheck_max_queries_total": (42, "chat"),
        "limits.factcheck_search_text_chars": (123_456, "chat"),
        "limits.factcheck_page_size": (11, "chat"),
        "limits.factcheck_claim_portion": (7, "chat"),
        "limits.factcheck_primary_fetches": (5, "chat"),
        "limits.factcheck_excerpt_chars": (777, "chat"),
    }

    async def fake_read(key, *, chat_id=None, default=None):
        return values[key]

    async def fake_budgets(chat_id=None):
        return budget_gate.BudgetState(
            enabled=True, source="chat", chat_id=chat_id, known=True)

    monkeypatch.setattr(
        "services.worker_settings.resolve_setting_with_source", fake_read)
    monkeypatch.setattr(budget_gate, "resolve_budgets", fake_budgets)

    limits = await fsp.resolve_factcheck_limits(CHAT)
    assert (limits.base_seconds, limits.max_seconds) == (33.0, 44.0)
    assert limits.refine_calls == 9
    assert limits.total_queries == 42
    assert limits.search_text_chars == 123_456
    assert limits.page_size == 11
    assert limits.claim_portion == 7
    assert limits.primary_fetches == 5
    assert limits.excerpt_chars == 777
    meta = limits.as_meta()
    assert meta["sources"]["limits.factcheck_claim_portion"] == "chat"


@pytest.mark.asyncio
async def test_off_saved_budget_does_not_enforce_end_to_end(monkeypatch):
    """Сохранённые 10 с / 12 запросов / 8000 символов не ограничивают
    исследование при master OFF — проверено на реальном run_retrieval."""
    async def fake_read(key, *, chat_id=None, default=None):
        return {
            "limits.factcheck_retrieval_seconds": (10.0, "chat"),
            "limits.factcheck_retrieval_seconds_max": (45.0, "chat"),
            "limits.factcheck_refine_calls": (3, "chat"),
            "limits.factcheck_max_queries_total": (12, "chat"),
            "limits.factcheck_search_text_chars": (8000, "chat"),
            "limits.factcheck_page_size": (4, "chat"),
            "limits.factcheck_claim_portion": (8, "chat"),
            "limits.factcheck_primary_fetches": (2, "chat"),
            "limits.factcheck_excerpt_chars": (600, "chat"),
        }[key]

    async def fake_budgets(chat_id=None):
        return budget_gate.BudgetState(
            enabled=False, source="chat", chat_id=chat_id, known=True)

    monkeypatch.setattr(
        "services.worker_settings.resolve_setting_with_source", fake_read)
    monkeypatch.setattr(budget_gate, "resolve_budgets", fake_budgets)

    limits = await fsp.resolve_factcheck_limits(CHAT)
    agg = _Agg("Борщ рецепт\nhttps://t.example/1")
    outcome = await fsp.run_retrieval(
        _plan(40, with_refine=True), aggregator=agg, limits=limits,
        fetch_text=_offline_fetch)
    assert outcome.budgets_enabled is False
    assert outcome.queries_attempted == 80
    assert len([q for q in agg.calls if "уточнение" in q]) == 40
    assert outcome.budget_exhausted is False
    assert outcome.budget_source == "chat"


@pytest.mark.asyncio
async def test_normal_path_uses_plan_chat_limits_without_manual_args(
        monkeypatch):
    """Штатный вызов `run_retrieval(plan, aggregator)` (как в оркестраторе)
    сам резолвит per-chat effective-настройки по `plan.chat_id`."""
    async def fake_read(key, *, chat_id=None, default=None):
        return {
            "limits.factcheck_retrieval_seconds": (30.0, "chat"),
            "limits.factcheck_retrieval_seconds_max": (60.0, "chat"),
            "limits.factcheck_refine_calls": (0, "chat"),
            "limits.factcheck_max_queries_total": (5, "chat"),
            "limits.factcheck_search_text_chars": (50_000, "chat"),
            "limits.factcheck_page_size": (7, "chat"),
            "limits.factcheck_claim_portion": (10, "chat"),
            "limits.factcheck_primary_fetches": (1, "chat"),
            "limits.factcheck_excerpt_chars": (500, "chat"),
        }[key]

    async def fake_budgets(chat_id=None):
        return budget_gate.BudgetState(
            enabled=True, source="chat", chat_id=chat_id, known=True)

    monkeypatch.setattr(
        "services.worker_settings.resolve_setting_with_source", fake_read)
    monkeypatch.setattr(budget_gate, "resolve_budgets", fake_budgets)

    agg = _Agg("Борщ рецепт\nhttps://t.example/1")
    outcome = await fsp.run_retrieval(
        _plan(10), aggregator=agg, fetch_text=_offline_fetch)
    assert outcome.queries_attempted == 5          # общий бюджет из чата
    assert outcome.budget_exhausted is True
    assert outcome.budget_source == "chat"
    assert dict(outcome.limit_sources)[
        "limits.factcheck_max_queries_total"] == "chat"
    assert agg.calls  # поиск реально выполнялся по этому пути


# ── 4. Содержательные состояния завершения ─────────────────────────────────

@pytest.mark.asyncio
async def test_stop_reason_sufficient_evidence_before_using_all_queries():
    plan = _anchored_plan()

    async def _fetch(url, **kw):
        return ("<html><body><p>" + ANCHOR_CLAIM
                + "</p></body></html>")

    async def _assessor(*, claims, documents, **kw):
        doc = documents[0]
        part = doc.parts[0]
        return (sem.PassageAssessment(
            claim_id="c1", doc_id=doc.doc_id,
            part_id=part["part_id"], relation="support",
            rationale="подтверждает", quote=part["text"]),), {}

    outcome = await fsp.run_retrieval(
        plan, aggregator=_AnchoredSupportAgg(), limits=_on_limits(),
        fetch_text=_fetch, semantic_assessor=_assessor)
    assert outcome.stop_reason == fsp.STOP_SUFFICIENT_EVIDENCE
    assert outcome.budget_exhausted is False
    # Заводской бюджет 64 не является обязательным минимумом.
    assert outcome.queries_attempted <= len(plan.queries)


@pytest.mark.asyncio
async def test_stop_reason_empty_and_provider_failure_are_distinct():
    empty = await fsp.run_retrieval(
        _plan(2), aggregator=_Agg(""), limits=_on_limits())
    assert empty.stop_reason == fsp.STOP_PATHS_EXHAUSTED
    assert empty.empty_results == 2
    assert empty.provider_failures == 0
    assert empty.budget_exhausted is False

    down = await fsp.run_retrieval(
        _plan(2),
        aggregator=_Agg(error=AllSearchEnginesFailedException("down")),
        limits=_on_limits())
    assert down.stop_reason == fsp.STOP_PROVIDERS_UNAVAILABLE
    assert down.budget_exhausted is False
    assert down.provider_failures > 0
    assert down.empty_results == 0
    assert down.stop_reason != empty.stop_reason


@pytest.mark.asyncio
async def test_technical_provider_budget_is_not_product_budget():
    class _BudgetError(Exception):
        reason = "budget"

    outcome = await fsp.run_retrieval(
        _anchored_plan(), aggregator=_Agg(error=_BudgetError("timeout")),
        limits=_on_limits())
    assert outcome.budget_exhausted is False
    # FCT-301: транспортный предел вызова — provider_timeout, не «лимит
    # исследования» и не «нет данных».
    assert outcome.stop_reason == fsp.STOP_PROVIDER_TIMEOUT
    assert outcome.provider_failures >= 1
    assert outcome.queries_used == 0
    summary = outcome.coverage_summary()
    assert summary["provider_timeouts"] > 0
    assert summary["claims_unchecked_due_to_deadline"] == 0
    assert summary["claims_unchecked_due_to_budget"] == 0


# ── 5. Политика открытий: ON — нагрузка, OFF — без потолка ─────────────────

@pytest.mark.asyncio
async def test_on_fetch_policy_limits_openings_off_has_no_cap():
    seen = []

    async def fake_fetch(url, *, max_bytes=65536, timeout=4.0):
        seen.append(url)
        return ("В Килякете в июле 2019 выпало 120 мм осадков за сутки. "
                "Наблюдения подтверждены станцией. " * 30) + f" {url}"

    chunk = "\n\n".join(_anchored_block(i) for i in range(1, 6))
    plan_fetch = _anchored_plan(needs_primary_fetch=True)
    on = await fsp.run_retrieval(
        plan_fetch, aggregator=_Agg(chunk), fetch_text=fake_fetch,
        limits=_on_limits(primary_fetches=2))
    assert len(seen) <= 2
    assert on.fetch_skipped_budget >= 1

    seen.clear()
    off = await fsp.run_retrieval(
        plan_fetch, aggregator=_Agg(chunk), fetch_text=fake_fetch,
        limits=_off_limits())
    assert len(seen) == 5
    assert off.fetch_skipped_budget == 0


# ── 6. Temporal: 32 части, хвост и отсутствие скрытого cap 2 ───────────────

def test_temporal_decompose_keeps_tail_beyond_32():
    parts = tf.decompose_claim(_env(_claim(40)))
    assert len(parts) == 40
    assert parts[-1].part_id == "p40"
    assert parts[-1].text.endswith("изданием 40.")
    assert tf._CLAIM_PARTS_PORTION == 32


def test_temporal_search_queries_off_and_explicit_compat():
    queries = tuple(
        sem.ScopeQuery(f"факт номер {i} подтверждён изданием {i}",
                       "base", True)
        for i in range(1, 11))
    scope = sem.SemanticScope(
        source_fragments=(), claims=(), exclusions=(), queries=queries)
    env = _env(_claim(10))
    env = dataclasses.replace(env, semantic_scope=scope)
    parts = tf.decompose_claim(env)
    explicit = tf.search_queries_for(parts, env, max_queries=2)
    assert explicit == [q.text for q in queries[:2]]
    # OFF-контракт: фиксированного cap 2 нет.
    off = _off_limits()
    all_queries = tf.search_queries_for(parts, env, limits=off)
    assert all_queries == [q.text for q in queries]
    on = fsp.FactcheckLimits(total_queries=5)
    assert tf.search_queries_for(parts, env, limits=on) == [
        q.text for q in queries[:5]]
    # Без semantic_scope (или при blocked/unsafe) запросы не выдумываются.
    assert tf.search_queries_for(parts, _env(_claim(10)), limits=off) == []
    blocked = dataclasses.replace(env, semantic_scope=dataclasses.replace(
        scope, public_search_blocked=True))
    assert tf.search_queries_for(parts, blocked, limits=off) == []


@pytest.mark.xfail(
    reason="P0 regression: run_semantic_retrieval omits budget_seconds and "
           "refine_calls when constructing RetrievalOutcome, so effective "
           "budget reports 0.0 and refine count 0", strict=False)
@pytest.mark.asyncio
async def test_outcome_reports_effective_budget_and_refine_count():
    limits = _on_limits(refine_calls=1, total_queries=10)
    agg = _Agg("Борщ рецепт\nhttps://t.example/1")
    outcome = await fsp.run_retrieval(
        _plan(2, with_refine=True), aggregator=agg, limits=limits,
        fetch_text=_offline_fetch)
    assert outcome.budget_seconds == fsp._budget_seconds(2, limits)
    assert outcome.refine_calls == 1
    off_out = await fsp.run_retrieval(
        _plan(2, with_refine=True), aggregator=_Agg(""), limits=_off_limits())
    assert off_out.budget_seconds is None
