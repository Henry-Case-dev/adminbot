"""CFG-06 W3 — единый оркестратор + фриз схем (06H, join-barrier).

TEST-LIFECYCLE: CONTRACT owner=CFG-06

Контракты:
  * фриз схем: наборы полей FactcheckRequest/FactcheckPlan/EvidenceRef/
    EvidenceMap/CheckedVerdict/FactcheckPresentation зафиксированы тестами —
    W4∥W5 строят от одних схем; изменение = осознанный bump;
  * миграционный флаг default OFF → байт-паритет прод-пути 2.58.98;
  * один контракт маршрутов: envelope-ветка и legacy-ветка вызывают сервис
    одними и теми же аргументами, что прод-путь (байт-паритет legacy-ветки);
  * egress-whitelist: служебные поля CheckedVerdict физически отсутствуют
    в FactcheckPresentation; латиница-маркеры срезаются (негативный тест);
  * шов UNIFIED-CORE: персона-реплика несёт speech_owner_block ПОСЛЕДНИМ
    блоком system-сообщения;
  * gate-маршруты (no_claim/ambiguous) отвечают ДО платного поиска —
    сервис проверки не вызывается;
  * EVOL-REPLY-CONTEXT-INTEGRITY-01 (RCI-02..04, owner=EVOL-RCI): ветка
    ambiguous несёт в единственную короткую реплику детерминированную сводку
    уже посчитанных кандидатов (claim_items либо значимые сообщения окна),
    тему НЕ выбирает, дополнительных LLM-вызовов/поиска не добавляет, а
    публикуемый текст остаётся чистым (без дампов контекста и служебных
    полей) — даже если модель вернула их в ответе.
  * FC-OBSERVABILITY-01: причина короткой gate-реплики (ветка ambiguous)
    остаётся в событии `deliver` реальным кодом словаря (не `null`), при
    неизвестном коде — видимым маркером `unmapped:<sha>` без срыва доставки, а
    сам доставленный текст лежит в durable-ledger `mca_bot_outputs`.
"""
import asyncio
import json

import pytest

from config.settings import settings
from handlers import factcheck as hfc
from services import factcheck_orchestrator as orch
from services import smart_cache as sc

CHAT_ID = -100444
TARGET_TG = 9100
TRIGGER_TG = 9101


class FakeDB:
    def __init__(self, rows=None, origin_row=None):
        self._rows = rows or []
        self._origin = origin_row
        self.queries = []

    async def get_messages_around(self, chat_id, tg, before, after):
        self.queries.append(("around", chat_id, before, after))
        return list(self._rows)

    async def get_recent_messages(self, chat_id, limit):
        self.queries.append(("recent", chat_id, limit))
        return list(self._rows[-limit:]) if limit else []

    async def get_smart_message_origin_block(self, chat_id, tg):
        self.queries.append(("origin", chat_id, tg))
        if self._origin is None:
            raise RuntimeError("no origin row")
        return dict(self._origin)


class FakeCache:
    def __init__(self):
        self.store = {}
        self.markers = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value):
        self.store[key] = value

    async def get_update_marker(self, key, *, ttl_seconds):
        return self.markers.get(key)

    async def set_update_marker(self, key, payload, *, ttl_seconds):
        self.markers[key] = payload

    def build_key(self, slug, raw):
        from services.smart_cache import build_key, normalize_text
        return build_key(slug, normalize_text(str(raw)))


class FakeLLM:
    def __init__(self, reply="уточни, какой тезис проверить"):
        self.reply = reply
        self.calls = []

    async def generate(self, messages, **kw):
        self.calls.append({"messages": messages, **kw})
        return self.reply


class FakeService:
    """Фейковый FactCheckService: проверяет, ЧТО вызвано и с чем."""

    def __init__(self, llm=None, verdict="Вердикт легаси-ветки",
                 envelope_text="Вердикт envelope-ветки"):
        self.llm = llm or FakeLLM()
        self.verdict = verdict
        self.envelope_text = envelope_text
        self.check_claim_calls = []
        self.envelope_calls = []

    async def analyze_factcheck_scope(self, *, material_text,
                                      request_text="", **kw):
        from services import factcheck_semantics as sem
        frags = sem.build_source_fragments(
            material_text, provenance="material")
        claims = tuple(
            sem.SemanticClaim(
                claim_id=f"c{i}", text=f["text"],
                fragment_ids=(f["fragment_id"],))
            for i, f in enumerate(frags, start=1))
        qtext = (str(material_text or "").strip()
                 or str(request_text or "").strip() or "проверка факта")
        queries = (sem.ScopeQuery(qtext[:200], "base", True),)
        return sem.SemanticScope(
            source_fragments=frags, claims=claims, exclusions=(),
            queries=queries)

    async def check_claim(self, target_text, user_hint, forward_source, *,
                          chat_id=None, chat_context=None,
                          search_results=None):
        self.check_claim_calls.append({
            "target_text": target_text, "user_hint": user_hint,
            "forward_source": forward_source, "chat_id": chat_id,
            "chat_context": chat_context, "search_results": search_results})
        return self.verdict

    async def check_claim_envelope(self, envelope, *, chat_context=None,
                                   retrieval=None):
        self.envelope_calls.append({"envelope": envelope,
                                    "chat_context": chat_context,
                                    "retrieval": retrieval})
        from services.temporal_factcheck import (
            TemporalClaimEnvelope, TemporalRunResult, TemporalVerdict)
        verdict = TemporalVerdict(
            factual_verdict="refuted", temporal_status="current",
            evaluated_period={"from": 100, "to": 200, "precision": "day"},
            assessment_mode="contextual", as_of=1760900000,
            evidence_refs=("ev-1",), reason=None)
        return TemporalRunResult(
            envelope=envelope, verdict=verdict,
            verdict_text=self.envelope_text,
            evidence_rows=({"evidence_id": "ev-1",
                            "url": "https://example.org/src",
                            "support": "подтверждение", "source_kind":
                            "secondary", "published_at": None},),
            fallback_used=False)


class FakeBot:
    id = 862000000                      # aiogram ChatActionSender логирует bot.id

    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append({"chat_id": chat_id, "text": text, **kw})
        return type("M", (), {"message_id": 555})()

    async def send_chat_action(self, chat_id, action, **kw):
        # aiogram ChatActionSender (typing_active) — мгновенный no-op
        return True


@pytest.fixture
def v2_on():
    old = getattr(settings, "FACTCHECK_PIPELINE_V2_ENABLED", False)
    object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", True)
    yield
    object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", old)


@pytest.fixture
def w1w2_off():
    olds = (getattr(settings, "FACTCHECK_WIDE_CONTEXT_ENABLED", False),
            getattr(settings, "FACTCHECK_SUITABILITY_GATE_ENABLED", False))
    object.__setattr__(settings, "FACTCHECK_WIDE_CONTEXT_ENABLED", False)
    object.__setattr__(settings, "FACTCHECK_SUITABILITY_GATE_ENABLED", False)
    yield
    object.__setattr__(settings, "FACTCHECK_WIDE_CONTEXT_ENABLED", olds[0])
    object.__setattr__(settings, "FACTCHECK_SUITABILITY_GATE_ENABLED", olds[1])


def _req(claim="в килякете выпало 120 мм осадков за сутки"):
    return orch.FactcheckRequest(
        chat_id=CHAT_ID, trigger_tg_message_id=TRIGGER_TG,
        target_tg_message_id=TARGET_TG, target_text=claim,
        kind="reply")


# ── Фриз схем (join-barrier) ─────────────────────────────────────────────────

class TestSchemaFreeze:
    def test_request_fields_frozen(self):
        # EVOL-REPLY-CONTEXT-INTEGRITY-01 §1.5 (M11): базовые поля и их
        # порядок не изменились; аддитивно добавлены авторство запроса и имя
        # (нужны резолверу медиа, иначе чужое фото «свой автор»).
        assert tuple(f.name for f in __import__("dataclasses").fields(
            orch.FactcheckRequest)) == (
            "chat_id", "trigger_tg_message_id", "target_tg_message_id",
            "target_text", "user_hint", "forward_source", "kind",
            "source_type", "default_mode", "requester_user_id",
            "requester_name")

    def test_plan_fields_frozen(self):
        import dataclasses
        assert tuple(f.name for f in dataclasses.fields(
            orch.FactcheckPlan)) == (
            "route", "context_mode", "scope", "temporal_hint", "cache_slug",
            "fallback_allowed", "plan_version")

    def test_evidence_fields_frozen(self):
        import dataclasses
        assert tuple(f.name for f in dataclasses.fields(
            orch.EvidenceRef)) == (
            "evidence_id", "url", "support", "source_kind", "published_at",
            # ASAP-FC-EVIDENCE-STYLE-02 §3.1/§3.3: claim-привязка ссылки и
            # дата события (аддитивно, дефолты) — frozen-схема расширена
            # осознанно, потребители без новых полей работают как прежде.
            "claims", "event_at")
        assert tuple(f.name for f in dataclasses.fields(
            orch.EvidenceMap)) == ("refs", "allowlist")

    def test_checked_verdict_fields_frozen(self):
        import dataclasses
        assert tuple(f.name for f in dataclasses.fields(
            orch.CheckedVerdict)) == (
            "verdict_text", "route", "factual_verdict", "temporal_status",
            "evaluated_period", "uncertainty", "evidence", "reason_code",
            "as_of", "gate_version", "fallback_used", "cache_hit",
            "already_delivered",
            # fcv3 (FC-RENDER, owner 21.10.2026 §3.6): цитаты/части для
            # привязки ссылок к утверждениям; internal, в egress не входят
            "evidence_refs", "parts",
            # ASAP-FC-EVIDENCE-STYLE-02 §3.1/§6: покрытие по claim
            # (internal - в FactcheckPresentation не попадает)
            "claims",
            # FCT-601/603/604 (S4 U2, D3): техническое состояние прогона —
            # отдельная ось, вычисляется оркестратором; internal, в
            # FactcheckPresentation не входит (публикация — U3)
            "execution_status", "execution_cause", "proof_basis")

    def test_presentation_fields_frozen_and_service_free(self):
        import dataclasses
        names = tuple(f.name for f in dataclasses.fields(
            orch.FactcheckPresentation))
        assert names == ("text", "links", "reply_to_message_id", "parse_mode",
                         "notice")
        # 06B: служебные поля в egress-контракте ОТСУТСТВУЮТ по построению
        for forbidden in ("as_of", "gate_version", "reason_code",
                          "temporal_status", "evaluated_period",
                          "factual_verdict", "target_ref", "scope"):
            assert forbidden not in names

    def test_w1w2_schemas_unchanged(self):
        # фриз W1/W2-схем (перекрёстная проверка без импорта тестов W1/W2)
        import dataclasses
        from services.factcheck_context import ContextMessage, \
            ConversationContext
        from services.factcheck_suitability import ClaimItem, \
            SuitabilityDecision
        assert tuple(f.name for f in dataclasses.fields(ContextMessage)) == (
            "message_id", "tg_message_id", "chat_id", "author", "timestamp",
            "reply_to_tg_id", "is_forward", "forward_source", "text",
            "verbatim",
            # EVOL-REPLY-CONTEXT-INTEGRITY-01 v5 §5.4/§4.2 п.2 (аддитивно):
            # без Telegram user id речевая проекция не может различить
            # одноимённых участников, а машинный рендер поле не печатает.
            "author_uid")
        assert tuple(f.name for f in dataclasses.fields(
            ConversationContext)) == ("chat_id", "target_tg_message_id",
                                      "trigger_tg_message_id", "messages",
                                      "window", "newest_message_id",
                                      "version")
        assert tuple(f.name for f in dataclasses.fields(ClaimItem)) == (
            "text", "claim_type", "verifiable", "source", "author",
            "anchor_tg_message_id", "anchor_chat_id")
        assert tuple(f.name for f in dataclasses.fields(
            SuitabilityDecision)) == ("decision", "claim_type", "claim_items",
                                      "scope", "reason_code", "confidence",
                                      "target_ref", "temporal_hint",
                                      "gate_version")


# ── Флаг и OFF-паритет ───────────────────────────────────────────────────────

class TestFlagAndParity:
    def test_pipeline_v2_default_off_and_hot_prio(self, monkeypatch):
        old = getattr(settings, "FACTCHECK_PIPELINE_V2_ENABLED", False)
        object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", False)
        try:
            assert orch.pipeline_v2_enabled() is False
            assert hfc._pipeline_v2_enabled() is False
            from services import hot_config as hot
            monkeypatch.setattr(
                hot, "get",
                lambda key, default=None: True
                if key == "flags.factcheck_pipeline_v2" else default)
            assert orch.pipeline_v2_enabled() is True
        finally:
            object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", old)

    @pytest.mark.asyncio
    async def test_v2_implies_wide_context_and_gate(
            self, v2_on, w1w2_off, monkeypatch):
        # Консолидация: внутри v2 W1/W2 подразумеваются независимо от их
        # индивидуальных флагов (широкое окно > кап-40).
        rows = [{"id": 100 + i, "user_id": 1, "chat_id": CHAT_ID,
                 "text": f"болтовня номер {i}", "reply_to_id": None,
                 "timestamp": 1000 + i, "media_type": "text",
                 "author_name": "Вася", "is_forward": False,
                 "forward_source": None, "tg_message_id": 100 + i}
                for i in range(60)]
        rows.append({"id": 999, "user_id": 1, "chat_id": CHAT_ID,
                     "text": "целевое", "reply_to_id": None,
                     "timestamp": 9999, "media_type": "text",
                     "author_name": "Вася", "is_forward": False,
                     "forward_source": None, "tg_message_id": TARGET_TG})
        db = FakeDB(rows=rows)
        svc = FakeService()
        bot = FakeBot()
        await orch.run_factcheck(_req(), service=svc, db=db, bot=bot,
                                 cache=FakeCache())
        around = [q for q in db.queries if q[0] == "around"]
        assert around and (around[0][2] > 40 or around[0][3] > 0)
        assert svc.check_claim_calls           # legacy-ветка выполнилась


# ── Маршруты: один контракт ──────────────────────────────────────────────────

class TestRoutes:
    @pytest.mark.asyncio
    async def test_legacy_branch_same_call_args_as_prod(self, v2_on):
        db = FakeDB()
        svc = FakeService()
        await orch.run_factcheck(
            orch.FactcheckRequest(
                chat_id=CHAT_ID, trigger_tg_message_id=TRIGGER_TG,
                target_tg_message_id=TARGET_TG,
                target_text="дрожжи это грибы", user_hint="проверь",
                forward_source="Channel X", kind="reply"),
            service=svc, db=db, bot=FakeBot(), cache=FakeCache())
        call = svc.check_claim_calls[0]
        # байт-паритет аргументов прод-legacy-пути
        assert call["target_text"] == "дрожжи это грибы"
        assert call["user_hint"] == "проверь"
        assert call["forward_source"] == "Channel X"
        assert call["chat_id"] == CHAT_ID

    @pytest.mark.asyncio
    async def test_legacy_run_no_verdict_cache_write(self, v2_on):
        """P0-FACTCHECK-CORRECTIVE (§6): кеш готовых вердиктов удалён —
        доставка одна, в SmartCache ничего не пишется, повторный вызов
        вычисляется заново."""
        db = FakeDB()
        svc = FakeService()
        cache = FakeCache()
        bot = FakeBot()
        await orch.run_factcheck(_req(), service=svc, db=db, bot=bot,
                                 cache=cache)
        assert len(bot.sent) == 1
        assert not cache.store               # записей вердикт-кеша нет
        # повторный прогон — новая проверка (не выдача старого ответа)
        await orch.run_factcheck(_req(), service=svc, db=db, bot=bot,
                                 cache=cache)
        assert len(svc.check_claim_calls) == 2
        assert len(bot.sent) == 2

    @pytest.mark.asyncio
    async def test_envelope_branch_fresh_run_and_links(self, v2_on, monkeypatch):
        origin = {"text": "в килякете выпало 120 мм", "caption": None,
                  "origin_type": None, "origin_sent_at": None,
                  "sent_at": 1700000000, "current_revision": None,
                  "content_hash": None, "origin_sender_user_id": None,
                  "origin_chat_id": None, "origin_display_name": None,
                  "author_name": "Вася", "forward_source": None}
        db = FakeDB(rows=[], origin_row=origin)
        monkeypatch.setattr(
            "services.mca_gates.temporal_factcheck_enabled", lambda: True)
        # FC-06C (§6.3): патч cache_enabled снят — гейт удалён вместе с кешем
        # готовых вердиктов; повторный тезис всегда новая проверка.
        svc = FakeService()
        cache = FakeCache()
        bot = FakeBot()
        await orch.run_factcheck(_req(), service=svc, db=db, bot=bot,
                                 cache=cache)
        assert svc.envelope_calls              # envelope-ветка
        assert not svc.check_claim_calls
        assert not cache.markers               # вердикт-кеш не пишется (§6.1)
        assert len(bot.sent) == 1
        # W5 renderer: URL из EvidenceMap текущего прогона идёт ТОЛЬКО как
        # href (кликабельная ссылка); в видимом тексте полного URL нет.
        rendered = bot.sent[0]["text"]
        assert rendered.count("https://example.org/src") == 1
        assert 'href="https://example.org/src"' in rendered
        from services.factcheck_renderer import visible_text
        assert "https://example.org/src" not in visible_text(rendered)

    @pytest.mark.asyncio
    async def test_no_claim_short_circuit_no_service_call(self, v2_on):
        rows = [{"id": 100 + i, "user_id": 1, "chat_id": CHAT_ID,
                 "text": "целевое" if i == 10 else "абв гдё жзик лсн прст",
                 "reply_to_id": None, "timestamp": 1000 + i,
                 "media_type": "text", "author_name": "Вася",
                 "is_forward": False, "forward_source": None,
                 "tg_message_id": TARGET_TG if i == 10 else 100 + i}
                for i in range(12)]
        db = FakeDB(rows=rows)

        class _NoService:
            def __getattr__(self, name):
                raise AssertionError("проверка не должна вызываться")

        bot = FakeBot()
        await orch.run_factcheck(
            orch.FactcheckRequest(chat_id=CHAT_ID,
                                  trigger_tg_message_id=TRIGGER_TG,
                                  target_tg_message_id=TARGET_TG,
                                  target_text="абв гдё жзик лсн прст"),
            service=_NoService(), db=db, bot=bot, cache=FakeCache())
        assert len(bot.sent) == 1
        from services.smartmodule_phrases import FACTCHECK_NO_CLAIM_PHRASES
        assert bot.sent[0]["text"] in FACTCHECK_NO_CLAIM_PHRASES

    @pytest.mark.asyncio
    async def test_ambiguous_persona_reply_with_owner_block_last(
            self, v2_on, monkeypatch):
        rows = [*_two_disputes()]
        db = FakeDB(rows=rows)
        llm = FakeLLM(reply="какой именно тезис проверяем?")
        svc = FakeService(llm=llm)
        import services.prompt_composer as pc
        # ASAP-FC-VOICE-01 / A (§3): слои владельца (включая персону) приходят
        # из ЕДИНОЙ точки сборки — подменяем именно её, а не speech_owner_block.
        monkeypatch.setattr(pc, "compose_speech_system",
                            _fake_compose_with_persona)
        bot = FakeBot()
        await orch.run_factcheck(
            orch.FactcheckRequest(chat_id=CHAT_ID,
                                  trigger_tg_message_id=TRIGGER_TG,
                                  target_tg_message_id=TARGET_TG,
                                  target_text="ну и что там?"),
            service=svc, db=db, bot=bot, cache=FakeCache())
        assert llm.calls and llm.calls[0]["step"] == "short_reply"
        system = llm.calls[0]["messages"][0]["content"]
        # шов MCA-08: character_block (persona) — ПОСЛЕДНИЙ блок system
        assert system.strip().endswith("[PERSONA]")
        assert "какой именно тезис" in bot.sent[0]["text"]


async def _fake_compose_with_persona(**kwargs):
    """Единая точка сборки: канон + блок владельца последним (шов MCA-08)."""
    return kwargs["base_prompt"] + "\n\n[PERSONA]", None


def _two_disputes():
    def _row(i, text, tg, reply_to=None, author="Вася"):
        return {"id": 100 + i, "user_id": 1, "chat_id": CHAT_ID,
                "text": text, "reply_to_id": reply_to,
                "timestamp": 1000 + i, "media_type": "text",
                "author_name": author, "is_forward": False,
                "forward_source": None, "tg_message_id": tg}
    rows = []
    base = 0
    rows += [_row(base, "килякетские дожди были кислотными и убили весь "
                       "урожай", 8000, author="Вася"),
             _row(base + 1, "это бред", 8001, reply_to=8000, author="Петя"),
             _row(base + 2, "источник где?", 8002, reply_to=8000,
                  author="Оля")]
    base = 10
    rows += [_row(base, "вакцина от гриппа содержит живой вирус штамм",
                  8100, author="Оля"),
             _row(base + 1, "да ну, не верю", 8101, reply_to=8100,
                  author="Петя"),
             _row(base + 2, "пруфы будут?", 8102, reply_to=8100,
                  author="Вася")]
    rows.append(_row(20, "целевое", TARGET_TG))
    return rows


# ── EVOL-REPLY-CONTEXT-INTEGRITY-01 (RCI-02..04): ambiguity-ветка ───────────
# Reply на короткую фразу при наличии тематического контекста: уже посчитанный
# контекст (claim_items/окно) доходит до единственной короткой реплики, тема НЕ
# выбирается программой, публикуемый текст остаётся чистым.

YT_TG = 9300
SHORT_TARGET = "ну и что там?"


def _story_rows():
    """Два равноправных спора ДО цели: шортс про Minecraft и вакцина.

    Оба корня получили по два ответа — гейт обязан остаться в ambiguity;
    при этом ранняя тема (ютуб/Minecraft) присутствует в том же окне, то есть
    короткая реплика обязана её назвать, а не спрашивать «что проверить?»."""
    def _row(idx, text, tg, reply_to=None, author="Вася"):
        return {"id": 200 + idx, "user_id": 1, "chat_id": CHAT_ID,
                "text": text, "reply_to_id": reply_to,
                "timestamp": 1000 + idx, "media_type": "text",
                "author_name": author, "is_forward": False,
                "forward_source": None, "tg_message_id": tg}
    return [
        _row(0, "в новом шортсе на ютубе он построил в майнкрафте целый "
                "замок за один день без модов", YT_TG, author="Вася"),
        _row(1, "это невозможно в ванильном майнкрафте", 9301,
             reply_to=YT_TG, author="Петя"),
        _row(2, "пруфы будут?", 9302, reply_to=YT_TG, author="Оля"),
        _row(3, "вакцина от гриппа содержит живой вирус штамм и заражает "
                "всех вокруг", 9310, author="Оля"),
        _row(4, "да ну, не верю", 9311, reply_to=9310, author="Петя"),
        _row(5, "источник где?", 9312, reply_to=9310, author="Вася"),
        _row(6, "ну и что там?", TARGET_TG, author="Вася"),
    ]


def _short_reply_fixture(monkeypatch, *, reply):
    """Общая обвязка: v2 + персона-блок + FakeLLM/сервис/бот/кеш.

    Слои владельца (включая персону) приходят из ЕДИНОЙ точки сборки
    (`compose_speech_system`) — подменяем именно её, а не сам блок."""
    import services.prompt_composer as pc
    monkeypatch.setattr(pc, "compose_speech_system",
                        _fake_compose_with_persona)
    llm = FakeLLM(reply=reply)
    svc = FakeService(llm=llm)
    bot = FakeBot()
    cache = FakeCache()
    return llm, svc, bot, cache


class TestAmbiguousContextIntegrity:
    """RCI-02..04: ambiguity-ветка не теряет уже посчитанный контекст."""

    @pytest.mark.asyncio
    async def test_short_reply_carries_earlier_topic_candidate(
            self, v2_on, monkeypatch):
        """(a) Вход короткой реплики содержит маркер ранней темы и обе темы."""
        llm, svc, bot, cache = _short_reply_fixture(
            monkeypatch,
            reply="ты про ролик с майнкрафтом или про вакцину? уточни, "
                  "какой именно тезис проверить")
        await orch.run_factcheck(_req(SHORT_TARGET), service=svc,
                                 db=FakeDB(rows=_story_rows()), bot=bot,
                                 cache=cache)
        assert len(llm.calls) == 1
        user = llm.calls[0]["messages"][1]["content"]
        assert "майнкрафт" in user.lower()      # ранняя YouTube-тема
        assert "вакцин" in user.lower()         # вторая тема той же ветки
        # стабильная атрибуция кандидатов (автор/дата), а не голый дамп
        assert "— Вася," in user and "— Оля," in user
        # ambiguity сохранена: перечень вариантов, а не выбранный тезис
        assert "несколько тем" in user.lower()
        assert "не выбирай" in user.lower()
        assert user.count("«") >= 3             # тезис человека + 2 кандидата
        assert bot.sent and "майнкрафт" in bot.sent[0]["text"].lower()

    @pytest.mark.asyncio
    async def test_single_short_reply_step_no_search_no_temporal(
            self, v2_on, monkeypatch):
        """(b) Ровно один вызов short_reply; persona-блок последним; ни
        платного поиска, ни временных Analyst/Verbalizer в ветке."""
        import services.factcheck_planner as fsp
        import services.temporal_factcheck as tf

        retrieval: list = []

        async def _no_retrieval(*args, **kwargs):
            retrieval.append((args, kwargs))
            raise AssertionError("ambiguous-ветка не ищет в интернете")

        monkeypatch.setattr(fsp, "run_retrieval", _no_retrieval)
        events: list = []
        monkeypatch.setattr(
            tf, "stage_event",
            lambda stage, outcome, **kw: events.append(
                (stage, outcome, kw.get("reason_code"))))
        llm, svc, bot, cache = _short_reply_fixture(
            monkeypatch, reply="уточни, какой именно тезис проверить")
        await orch.run_factcheck(_req(SHORT_TARGET), service=svc,
                                 db=FakeDB(rows=_story_rows()), bot=bot,
                                 cache=cache)
        assert len(llm.calls) == 1
        assert llm.calls[0]["step"] == "short_reply"
        assert llm.calls[0]["module"] == "factcheck"
        # шов MCA-08: слои владельца (персона) — ПОСЛЕДНИЙ блок system
        system = llm.calls[0]["messages"][0]["content"]
        assert system.strip().endswith("[PERSONA]")
        assert not retrieval                     # платного поиска не было
        assert svc.check_claim_calls == []      # Analyst/Verbalizer не звались
        assert svc.envelope_calls == []
        assert ("deliver", "skipped",
                "ambiguous_needs_clarification") in events
        assert len(bot.sent) == 1
        assert "уточни" in bot.sent[0]["text"].lower()

    @pytest.mark.asyncio
    async def test_published_text_clean_topic_visible(self, v2_on,
                                                      monkeypatch):
        """(c) Публикуемый текст чист: без <chat_context>, reason-кодов,
        версий гейта и тегов — при этом смысловая тема видна."""
        llm, svc, bot, cache = _short_reply_fixture(
            monkeypatch,
            reply="Ты про ролик с майнкрафтом или про вакцину? Какой именно "
                  "тезис проверить?")
        await orch.run_factcheck(_req(SHORT_TARGET), service=svc,
                                 db=FakeDB(rows=_story_rows()), bot=bot,
                                 cache=cache)
        text = bot.sent[0]["text"]
        for bad in ("chat_context", "reason_code", "gate_version", "<", ">"):
            assert bad not in text, bad
        assert "майнкрафт" in text.lower()

    @pytest.mark.asyncio
    async def test_model_context_dump_never_reaches_telegram(
            self, v2_on, monkeypatch):
        """(c) Негативный кейс: модель вернула дамп контекста — доставленный
        текст остаётся чистым, смысл сохраняется."""
        llm, svc, bot, cache = _short_reply_fixture(
            monkeypatch,
            reply='<chat_context note="болтовня чата">фон: сообщение 1'
                  ' — Вася</chat_context> reason_code=ambiguous '
                  'gate_version=fsg1 уточни, какой именно тезис проверить')
        await orch.run_factcheck(_req(SHORT_TARGET), service=svc,
                                 db=FakeDB(rows=_story_rows()), bot=bot,
                                 cache=cache)
        text = bot.sent[0]["text"]
        for bad in ("chat_context", "reason_code", "gate_version", "fsg1",
                    "фон:", "<", ">"):
            assert bad not in text, bad
        assert "уточни" in text.lower()

    @pytest.mark.asyncio
    async def test_pure_context_dump_falls_back_to_honest_phrase(
            self, v2_on, monkeypatch):
        """(c) Вырожденный ответ-дамп целиком → честная готовая фраза."""
        from services.smartmodule_phrases import FACTCHECK_CLARIFY_PHRASES
        llm, svc, bot, cache = _short_reply_fixture(
            monkeypatch,
            reply="<chat_context>фон: сообщение 1</chat_context>")
        await orch.run_factcheck(_req(SHORT_TARGET), service=svc,
                                 db=FakeDB(rows=_story_rows()), bot=bot,
                                 cache=cache)
        assert bot.sent[0]["text"] in FACTCHECK_CLARIFY_PHRASES

    @pytest.mark.asyncio
    async def test_two_equally_plausible_candidates_stay_ambiguous(
            self, v2_on, monkeypatch):
        """(d) Два равноправных кандидата: гейт остаётся в ambiguity, ветка не
        выбирает ни один и обе темы уходят в уточняющую реплику."""
        from services import factcheck_context as fcx
        from services import factcheck_suitability as fsg
        rows = _story_rows()
        ctx = await fcx.build_wide_context(
            FakeDB(rows=rows), CHAT_ID,
            target_tg_message_id=TARGET_TG,
            trigger_tg_message_id=TRIGGER_TG, claim_text=SHORT_TARGET,
            cache=FakeCache())
        decision = fsg.evaluate_suitability(
            SHORT_TARGET, None, ctx, target_ref={"chat_id": CHAT_ID})
        assert decision.decision == fsg.DECISION_AMBIGUOUS
        situation = orch._ambiguous_situation(
            _req(SHORT_TARGET), decision, ctx)
        assert "майнкрафт" in situation.lower()
        assert "вакцин" in situation.lower()
        assert "не выбирай" in situation.lower()

        llm, svc, bot, cache = _short_reply_fixture(
            monkeypatch, reply="какой именно тезис проверить?")
        await orch.run_factcheck(_req(SHORT_TARGET), service=svc,
                                 db=FakeDB(rows=rows), bot=bot, cache=cache)
        user = llm.calls[0]["messages"][1]["content"]
        assert "майнкрафт" in user.lower() and "вакцин" in user.lower()
        # ни один кандидат не объявлен тезисом и проверка не запускалась
        assert "тезис:" not in user.lower()
        assert svc.check_claim_calls == [] and svc.envelope_calls == []


class TestRawContextStrippedOnlyAsDiagnostic:
    """RCI-04/fix: срезается только НАСТОЯЩАЯ диагностика.

    Регрессия whole-release review: прежняя жадная регулярка съедала маркер
    вместе со следующим словом — «По OCR текст не читается, уточни тезис» →
    «По не читается, уточни тезис», «Моя vision этого вопроса неясна» →
    «Моя вопроса неясна». Диагностикой считается ТОЛЬКО маркированный блок
    (`<chat_context>…</chat_context>` и подобные) и запись `key=value` /
    `key: value`; голое словарное слово внутри обычной фразы остаётся как есть.
    """

    @pytest.mark.parametrize("sentence", [
        "По OCR текст не читается, уточни тезис",
        "Моя vision этого вопроса неясна",
        "as_of и score здесь обычные слова, уточни тезис",
    ])
    def test_ordinary_sentence_comes_back_unchanged(self, sentence):
        """(a) Обычная фраза со словарным словом — байт-в-байт без изменений."""
        assert orch._strip_raw_context(sentence) == sentence

    def test_genuine_marked_dump_is_removed(self):
        """(b) Маркированный блок + key=value снимаются, живой текст остаётся."""
        dump = ('<chat_context note="болтовня чата">фон: сообщение 1 — Вася'
                '</chat_context> reason_code=multiple_dispute_candidates '
                'gate_version=v2 уточни тезис')
        out = orch._strip_raw_context(dump)
        for bad in ("chat_context", "фон:", "reason_code",
                    "multiple_dispute_candidates", "gate_version", "v2",
                    "<", ">"):
            assert bad not in out, bad
        assert out == "уточни тезис"

    def test_key_value_and_key_colon_forms_are_removed(self):
        """(b) `key=value` и `key: value` (включая `as_of_utc`, `trace_id`)."""
        for dump in ("reason_code=multiple_dispute_candidates, уточни тезис",
                     "gate_version: v2, уточни тезис",
                     "trace_id=abc123, уточни тезис",
                     "as_of_utc=2026-11-07T10:00:00Z, уточни тезис"):
            out = orch._strip_raw_context(dump)
            assert out == "уточни тезис", (dump, out)

    @pytest.mark.asyncio
    async def test_clean_reply_passes_byte_for_byte(self, v2_on, monkeypatch):
        """(c) Чистая реплика доходит до Telegram без единого изменения."""
        clean = ("Ты про ролик с майнкрафтом или про вакцину? Какой именно "
                 "тезис проверить?")
        llm, svc, bot, cache = _short_reply_fixture(monkeypatch, reply=clean)
        await orch.run_factcheck(_req(SHORT_TARGET), service=svc,
                                 db=FakeDB(rows=_story_rows()), bot=bot,
                                 cache=cache)
        assert bot.sent[0]["text"] == clean

    @pytest.mark.asyncio
    async def test_pure_keyval_dump_falls_back_to_honest_phrase(
            self, v2_on, monkeypatch):
        """(c) Ответ-дамп целиком (только `key=value`) → честная готовая
        фраза, а не пустая публикация."""
        from services.smartmodule_phrases import FACTCHECK_CLARIFY_PHRASES
        llm, svc, bot, cache = _short_reply_fixture(
            monkeypatch,
            reply="reason_code=multiple_dispute_candidates gate_version=v2")
        await orch.run_factcheck(_req(SHORT_TARGET), service=svc,
                                 db=FakeDB(rows=_story_rows()), bot=bot,
                                 cache=cache)
        assert bot.sent[0]["text"] in FACTCHECK_CLARIFY_PHRASES


# ── Egress-whitelist (06B) ───────────────────────────────────────────────────

class TestEgressWhitelist:
    def test_service_fields_do_not_reach_presentation(self):
        verdict = orch.CheckedVerdict(
            verdict_text="Тезис не подтвердился.", route="envelope_temporal",
            factual_verdict="refuted", temporal_status="current",
            evaluated_period={"from": 100, "to": 200, "precision": "day"},
            uncertainty={"dates_unresolved": "x"},
            evidence=orch.EvidenceMap(
                refs=(orch.EvidenceRef("ev-1", "https://example.org/a",
                                       "support"),),
                allowlist=("ev-1",)),
            reason_code="temporal_fallback_mode", as_of=1760900000,
            gate_version="fsg1")
        p = orch.build_presentation(verdict, reply_to_message_id=42)
        data = json.dumps(__import__("dataclasses").asdict(p),
                          ensure_ascii=False)
        for forbidden in ("1760900000", "fsg1", "temporal_fallback_mode",
                          "refuted", "evaluated_period"):
            assert forbidden not in data
        assert p.links == ("https://example.org/a",)   # только EvidenceMap
        assert p.reply_to_message_id == 42

    def test_egress_scan_strips_service_markers_from_text(self):
        verdict = orch.CheckedVerdict(
            verdict_text="Итог: verdict по данным, as_of не публикуем, "
                         "reason_code скрыт.",
            route="legacy_single")
        p = orch.build_presentation(verdict)
        assert "as_of" not in p.text and "reason_code" not in p.text

    def test_empty_presentation_raises_bad_response(self):
        with pytest.raises(Exception):
            orch.build_presentation(
                orch.CheckedVerdict(verdict_text="   ", route="legacy_single"))


# ════════════════════════════════════════════════════════════════════════════
# FC-OBSERVABILITY-01: наблюдаемость короткой gate-реплики (прод-трасса:
# `deliver` сохранялся с `reason_code=null`, а доставленный текст уточнения не
# попадал ни в `mca_bot_outputs`, ни в `bot_replies`).
# ════════════════════════════════════════════════════════════════════════════

SHORT_TARGET = "ну и что там?"


class _LedgerDB(FakeDB):
    """Context-чтения — фейк (как в остальных тестах файла), ledger-запись —
    РЕАЛЬНАЯ схема `mca_bot_outputs` (реальный DatabaseService)."""

    def __init__(self, rows=None, real_db=None):
        super().__init__(rows=rows)
        self.real_db = real_db

    async def record_bot_output(self, **kwargs):
        return await self.real_db.record_bot_output(**kwargs)


def _capture_events(monkeypatch) -> list:
    """Спай emit-точки mca_events: копит ФАКТИЧЕСКИ собранные события."""
    from services import mca_events as me
    seen: list = []

    def spy(event_name, *, outcome, **fields):
        built = me.build_event(event_name, outcome=outcome, **fields)
        seen.append({"event_name": event_name, "outcome": outcome,
                     "fields": fields, "event": built})
        return built

    monkeypatch.setattr(me, "emit_mca_event", spy)
    return seen


async def _run_ambiguous(monkeypatch, db, bot, *,
                         reply="какой именно тезис проверить?"):
    import services.prompt_composer as pc
    monkeypatch.setattr(pc, "compose_speech_system",
                        _fake_compose_with_persona)
    llm = FakeLLM(reply=reply)
    await orch.run_factcheck(
        orch.FactcheckRequest(chat_id=CHAT_ID,
                              trigger_tg_message_id=TRIGGER_TG,
                              target_tg_message_id=TARGET_TG,
                              target_text=SHORT_TARGET),
        service=FakeService(llm=llm), db=db, bot=bot, cache=FakeCache())
    return llm


def _deliver_events(seen):
    return [item for item in seen
            if item["event_name"] == "factcheck_temporal"
            and (item["fields"] or {}).get("stage") == "deliver"]


class TestAmbiguousBranchObservability:
    @pytest.mark.asyncio
    async def test_deliver_event_keeps_real_reason_code(self, v2_on,
                                                        monkeypatch):
        """(a) Ветка ambiguous: событие `deliver` несёт РЕАЛЬНЫЙ код словаря.

        Мутация: убрать код из `REASON_CODES` → событие отдаёт `unmapped:*` и
        тест краснеет (проверка чувствительности к whitelist)."""
        seen = _capture_events(monkeypatch)
        bot = FakeBot()
        await _run_ambiguous(monkeypatch, FakeDB(rows=_two_disputes()), bot)
        assert bot.sent                        # реплика доставлена
        deliver = _deliver_events(seen)
        assert len(deliver) == 1
        event = deliver[0]["event"]
        assert event is not None               # событие не потеряно build_event
        assert event.get("reason_code") == "ambiguous_needs_clarification"
        assert event["outcome"] == "skipped"
        # причина — код словаря (а не fallback-маркер): ветка не «придумывает»
        # собственную метку в обход `mca_events`
        from services import mca_events as me
        assert event["reason_code"] in me.REASON_CODES
        assert not event["reason_code"].startswith(me.UNMAPPED_REASON_PREFIX)

    @pytest.mark.asyncio
    async def test_unmapped_reason_code_surfaces_without_breaking_delivery(
            self, v2_on, monkeypatch):
        """(b) Код вне словаря → видимый стабильный маркер, доставка жива."""
        from services import mca_events as me
        monkeypatch.setattr(
            me, "REASON_CODES",
            frozenset(c for c in me.REASON_CODES
                      if c != "ambiguous_needs_clarification"))
        seen = _capture_events(monkeypatch)
        bot = FakeBot()
        await _run_ambiguous(monkeypatch, FakeDB(rows=_two_disputes()), bot)
        # доставка не сорвана исключением из-за неизвестного кода
        assert len(bot.sent) == 1
        deliver = _deliver_events(seen)
        assert len(deliver) == 1
        event = deliver[0]["event"]
        assert event is not None
        marker = event.get("reason_code")
        assert isinstance(marker, str)
        assert marker.startswith(me.UNMAPPED_REASON_PREFIX)
        assert "ambiguous_needs_clarification" not in marker     # без текста кода
        # стабильность: тот же неизвестный код → тот же маркер
        again = me.build_event("X", outcome="skipped",
                               reason_code="ambiguous_needs_clarification")
        assert again["reason_code"] == marker

    @pytest.mark.asyncio
    async def test_short_clarify_reply_recorded_in_ledger(self, v2_on,
                                                          monkeypatch,
                                                          tmp_path):
        """(c) Доставленный текст уточнения достаётся из ledger как есть."""
        from services import bot_output_ledger as bol
        from services.database import DatabaseService
        real_db = DatabaseService(str(tmp_path / "fc_obs.db"))
        await real_db.initialize()
        db = _LedgerDB(rows=_two_disputes(), real_db=real_db)
        bot = FakeBot()
        await _run_ambiguous(monkeypatch, db, bot)
        assert len(bot.sent) == 1
        delivered = bot.sent[0]["text"]
        cursor = await real_db.db.execute(
            "SELECT * FROM mca_bot_outputs WHERE chat_id = ?", (CHAT_ID,))
        rows = [dict(r) for r in await cursor.fetchall()]
        assert len(rows) == 1
        row = rows[0]
        # текст — ровно то, что ушло в чат (не HTML/служебные поля)
        assert row["content_text"] == delivered
        assert row["content_hash"] == bol.content_hash(delivered)
        for bad in ("<", ">", "reason_code", "chat_context", "gate_version"):
            assert bad not in row["content_text"], bad
        # честные источник/вид/связь
        assert row["source_feature"] == "factcheck"
        assert row["output_kind"] == "direct_reply"
        assert row["delivery_status"] == "delivered"
        assert row["tg_message_id"] == 555          # id отправленной части
        assert row["parent_message_ref"] == f"tg:{TARGET_TG}"
        assert row["correlation_id"]            # прогон коррелируем
        # реплика видна общему read-path истории собственных сообщений
        history = await bol.list_bot_output_history(real_db, CHAT_ID)
        assert [item["text"] for item in history] == [delivered]
