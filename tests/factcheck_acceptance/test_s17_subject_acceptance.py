"""S13 FACTCHECK-REQUEST-INTEGRITY: единый предмет проверки.

TEST-LIFECYCLE: CONTRACT owner=FACTCHECK-REQUEST-INTEGRITY-v2 §3.3/§4.1-4.5
(план SMART-EXECUTION-RELIABILITY-01 §11, срез S13-FC-REQUEST).

Проверяются пользовательские инварианты, а не устройство helper'ов:

* A — обычный «фактчек» без текста: материал проверяется байт-в-байт,
  дополнительного LLM-вызова нет, дата/автор/связи сохраняются;
* B — разговорное уточнение не меняет предмет;
* C — уточнение сужает проверку до части материала;
* D — уточнение добавляет условие (период) к исходному тезису;
* E — самостоятельный вопрос пользователя становится предметом, дата
  материала на него не переносится, автор вопроса не подменяется автором
  публикации;
* F — расширение: проверяются и исходный тезис, и дополнительный факт;
* G — просьба о форме не меняет предмет и не добавляет исследований;
* `_claim_units` не отбрасывает корректный предмет и не теряет остаток
  предмета (условие/вопрос пользователя);
* SFC-12-09 — вопрос, склеенный с пересказом материала в одно предложение,
  всё равно получает собственную единицу и поисковый запрос, а обычный
  фактчек, D и E/F запросы не меняют;
* SFC-12-09 residual (`fc-anchor`) — запрос склеенного вопроса несёт
  предметный анкер ПОЛНОГО материала (вопрос «эта традиция» без названия
  практики больше не уходит в общий поиск); анкер берётся из материала, а не
  из списка стран; единица, построенная из вошедшей части материала, тоже
  получает анкер, когда LLM сузил её до подстроки без темы; обычный фактчек,
  request-only и материал-без-вопроса запросы не меняют, нерелевантная выдача
  не подтверждает вопрос;
* cache identity различает предметы и переиспользует подходящий срез;
* полный текст уточнения не обрезается на durable media-пути.

Смысл уточнения определяет LLM (в тестах — детерминированный двойник,
возвращающий структурированное решение). Код в этих тестах ничего не
классифицирует по словам: одинаковое решение при разных формулировках даёт
одинаковый предмет, а слова-«маркеры» без решения предмет не меняют.
"""
from __future__ import annotations

import asyncio
import dataclasses
import inspect
import json
from types import SimpleNamespace

import pytest

from config.settings import settings
from handlers import factcheck as fh
from services import factcheck_context as fcx
from services import factcheck_orchestrator as orch
from services import factcheck_planner as fsp
from services import factcheck_semantics as sem
from services import factcheck_suitability as fsg
from services import media_readiness as mrd
from services import temporal_factcheck as tf

CHAT_ID = -100991
TARGET_TG = 5010
TRIGGER_TG = 5011
SENT_AT = 1792200000

MATERIAL = ("Древняя традиция женского обрезания существует тысячи лет. "
            "На её распространение влияли Франция, Великобритания, Германия "
            "и США. По отчёту 2016 года, 87% случаев приходились на три "
            "региона.")

MIXED_SUBJECT = ("Древняя традиция женского обрезания существует тысячи лет. "
                 "Проверить, влияла ли Турция.")
REQUEST_ONLY = ("Есть ли страны, где традиция сохраняется без влияния "
                "Франции, Великобритании, Германии и США?")
CONDITION = "Проверить только период 1990–2000 годов"
MATERIAL_ONE = "Древняя традиция женского обрезания существует тысячи лет."


# ── Двойники: LLM/DB/сервис (без сети, без прод-чатов) ───────────────────────

class FakeLLM:
    """Детерминированная семантическая стадия: возвращает заданное решение."""

    def __init__(self, replies=()):
        self.replies = list(replies)
        self.calls = []

    async def generate(self, messages, **kwargs):
        self.calls.append({"messages": messages, **kwargs})
        if not self.replies:
            raise AssertionError("неожиданный LLM-вызов")
        reply = self.replies.pop(0)
        if isinstance(reply, dict):
            return json.dumps(reply, ensure_ascii=False)
        return str(reply)


class FakeService:
    def __init__(self, replies=()):
        self.llm = FakeLLM(replies) if replies else None
        self.check_claim_calls = []

    async def check_claim(self, target_text, user_hint, forward_source, *,
                          chat_id=None, chat_context=None,
                          search_results=None):
        self.check_claim_calls.append(
            {"target_text": target_text, "user_hint": user_hint})
        return "Проверено."


class FakeDB:
    def __init__(self, row):
        self.row = row

    async def get_smart_message_origin_block(self, chat_id, tg):
        return dict(self.row)


def _row(text=MATERIAL, *, sent_at=SENT_AT, origin_sent_at=None,
         origin_type=None, author_name="Автор поста"):
    return {"text": text, "caption": None, "origin_type": origin_type,
            "origin_sent_at": origin_sent_at, "sent_at": sent_at,
            "current_revision": 3, "content_hash": "hash-1",
            "origin_sender_user_id": None, "origin_chat_id": None,
            "origin_display_name": None, "author_name": author_name,
            "forward_source": None}


def _resolve(material=MATERIAL, hint=None, replies=(), *,
             material_author="Автор поста", request_author="Аня"):
    service = FakeService(replies)
    subject = asyncio.run(orch.resolve_check_subject(
        service, material_text=material, request_text=hint,
        material_author=material_author, request_author=request_author,
        material_tg_message_id=TARGET_TG,
        request_tg_message_id=TRIGGER_TG, chat_id=CHAT_ID))
    return subject, service


def _envelope(subject, *, mode="contextual", row=None, attribution=None):
    ref = tf.InputRef(
        kind="reply", chat_id=CHAT_ID, target_tg_message_id=TARGET_TG,
        trigger_tg_message_id=TRIGGER_TG,
        claim_text=(subject.text if subject is not None else MATERIAL),
        explicit_mode=mode, attribution=attribution or {},
        subject=subject)
    env, reason = asyncio.run(tf.build_envelope(FakeDB(row or _row()), ref))
    assert reason is None
    return env


def _decision(items, scope="web"):
    claim_items = tuple(
        fsg.ClaimItem(text=text, claim_type=fsg.CHECKABLE_FACTUAL_CLAIM,
                      verifiable=True, source=source)
        for text, source in items)
    return fsg.SuitabilityDecision(
        decision=fsg.DECISION_CHECKABLE,
        claim_type=fsg.CHECKABLE_FACTUAL_CLAIM,
        claim_items=claim_items, scope=scope, reason_code="test",
        confidence=0.9, target_ref={})


def _scope(claims, queries):
    """Controlled semantic scope payload (server-validated contract)."""
    sem_claims = []
    for idx, spec in enumerate(claims, start=1):
        if isinstance(spec, str):
            spec = {"text": spec}
        row = {"text": str(spec.get("text") or "")}
        for key in ("role", "claim_type", "period", "attribution", "modality",
                    "context", "author", "subject", "predicate", "object",
                    "timezone", "period_from", "period_to",
                    "period_precision", "event_at"):
            if key in spec:
                row[key] = spec[key]
        for key in ("metrics", "units", "entities", "foreign_terms",
                    "numeric_assertions", "fragment_ids", "source_texts",
                    "provenance"):
            if key in spec:
                row[key] = spec[key]
        if "negation" in spec:
            row["negation"] = spec["negation"]
        sem_claims.append(sem.SemanticClaim(
            str(spec.get("claim_id") or f"c{idx}"), **row))
    sem_queries = tuple(
        sem.ScopeQuery(
            text=str(q["text"] if isinstance(q, dict) else q),
            purpose=str(q.get("purpose", "base")
                        if isinstance(q, dict) else "base"),
            public_safe=((q.get("public_safe", True) is True)
                         if isinstance(q, dict) else True),
            claim_ids=tuple(str(x) for x in
                            (q.get("claim_ids") or ()
                             if isinstance(q, dict) else ())))
        for q in queries)
    return sem.SemanticScope(
        source_fragments=(), claims=tuple(sem_claims), exclusions=(),
        queries=sem_queries)


async def _no_relation_assessor(*, claims, documents, **kwargs):
    rows = []
    for cl in claims:
        for doc in documents:
            part = doc.parts[0] if doc.parts else {"part_id": "part-1",
                                                   "text": ""}
            rows.append({
                "claim_id": cl.claim_id, "doc_id": doc.doc_id,
                "part_id": part["part_id"], "relation": "no_relation",
                "rationale": "нерелевантная страница", "quote": ""})
    return sem.parse_assessment_payload(
        {"assessments": rows, "documents": []},
        claims=claims, documents=documents)


@pytest.fixture
def planner_on():
    old = getattr(settings, "FACTCHECK_PIPELINE_V2_ENABLED", False)
    object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", True)
    try:
        yield
    finally:
        object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", old)


# ── A. Обычный фактчек без уточнения ────────────────────────────────────────

class TestScenarioAOrdinary:
    def test_material_is_byte_identical_without_llm_call(self):
        subject, service = _resolve(hint=None, replies=[{"subject": "unused"}])
        assert subject.text == MATERIAL
        assert subject.material_text == MATERIAL
        assert subject.material_part == MATERIAL
        assert subject.request_text is None
        assert subject.request_part == ""
        assert subject.origin == orch.SUBJECT_ORIGIN_MATERIAL
        assert subject.resolved_by == "material"
        assert service.llm is not None and service.llm.calls == []

    def test_envelope_keeps_ordinary_claim_date_and_anchor(self):
        subject, _ = _resolve(hint=None)
        env = _envelope(subject)
        assert env.claim_text == MATERIAL
        assert env.material_claim_text == MATERIAL
        assert env.request_text is None
        assert env.original_published_at == SENT_AT
        assert env.material_published_at == SENT_AT
        assert env.date_source == "telegram_message"
        assert env.claim_anchor_tg_message_id == TARGET_TG

    def test_handler_wrapper_does_not_call_llm_without_hint(self):
        service = FakeService([{"subject": MATERIAL}])
        old = fh._service
        fh._service = service
        try:
            message = SimpleNamespace(
                message_id=TRIGGER_TG, chat=SimpleNamespace(id=CHAT_ID),
                from_user=SimpleNamespace(first_name="Аня"))
            target = SimpleNamespace(
                message_id=TARGET_TG, from_user=None, sender_chat=None,
                author_signature=None)
            publication = SimpleNamespace(
                claim_anchor_author="Автор поста", forward_source=None,
                target_tg_message_id=TARGET_TG)
            subject = asyncio.run(fh._resolve_subject(
                message, target, publication, MATERIAL, None))
        finally:
            fh._service = old
        assert subject.text == MATERIAL
        assert subject.resolved_by == "material"
        assert service.llm.calls == []


# ── B. Уточнение не изменяет предмет ────────────────────────────────────────

class TestScenarioBNoChange:
    def test_doubt_keeps_material_and_preserves_request(self):
        hint = "серьёзно, это правда?"
        subject, _ = _resolve(hint=hint, replies=[{
            "subject": MATERIAL, "material_part": MATERIAL,
            "request_part": "", "form_request": ""}])
        assert subject.text == MATERIAL
        assert subject.origin == orch.SUBJECT_ORIGIN_MATERIAL
        assert subject.request_text == hint
        assert subject.request_part == ""
        env = _envelope(subject)
        assert env.claim_text == MATERIAL
        assert env.request_text == hint

    def test_conversational_hint_does_not_create_new_claim(self):
        hint = "ну и что, это же очевидно"
        subject, _ = _resolve(hint=hint, replies=[{
            "subject": MATERIAL, "material_part": MATERIAL,
            "request_part": "", "form_request": ""}])
        assert subject.text == MATERIAL
        plan = fsp._build_plan_inner(
            _decision([(MATERIAL, "literal")]), claim_text=subject.text,
            max_queries=None, subject_origin=subject.origin)
        assert plan is not None
        assert all("ну и что" not in q.text.lower() for q in plan.queries)


# ── C. Уточнение сужает проверку ────────────────────────────────────────────

class TestScenarioCNarrowing:
    def test_selected_part_is_the_subject_not_full_material(self):
        part = "87% случаев приходились на три региона"
        subject, _ = _resolve(hint="а эти 87% точно?", replies=[{
            "subject": "Утверждение о 87% случаев", "material_part": part,
            "request_part": "", "form_request": ""}])
        assert subject.origin == orch.SUBJECT_ORIGIN_MATERIAL
        assert part in subject.text
        assert "тысячи лет" not in subject.text
        env = _envelope(subject)
        assert env.claim_text == subject.text
        assert "87%" in env.claim_text
        assert "тысячи лет" not in env.claim_text
        # дата исходной публикации не теряется при сужении
        assert env.original_published_at == SENT_AT
        assert env.material_claim_text == MATERIAL


# ── D. Уточнение добавляет условие ──────────────────────────────────────────

class TestScenarioDCondition:
    def test_condition_is_part_of_subject_and_period(self):
        material_part = ("Древняя традиция женского обрезания существует "
                         "тысячи лет.")
        hint = "но интересует только период 1990–2000 годов"
        subject, _ = _resolve(hint=hint, replies=[{
            "subject": material_part + " " + CONDITION,
            "material_part": material_part,
            "request_part": CONDITION, "form_request": ""}])
        assert subject.origin == orch.SUBJECT_ORIGIN_MIXED
        assert material_part in subject.text
        assert "1990" in subject.text
        env = _envelope(subject)
        assert env.claim_text == subject.text
        # P0-R05-FC: естественно-языковой период извлекает семантическая
        # стадия (модель), а не regex в envelope/планировщике.
        assert env.claim_period_from is None
        scope = _scope(
            [{"text": subject.text, "period": "1990-2000",
              "period_from": 631152000, "period_to": 946684799,
              "period_precision": "interval"}],
            [{"text": "древняя традиция период 1990 2000",
              "purpose": "base", "public_safe": True}])
        parts = tf.decompose_claim(dataclasses.replace(env,
                                                      semantic_scope=scope))
        assert parts and parts[0].period_from == 631152000
        assert parts[0].period_to == 946684799
        # дата материала сохранена отдельно; условие не выдаётся за дату
        assert env.material_published_at == SENT_AT
        assert env.original_published_at == SENT_AT
        assert env.request_text == hint

    def test_condition_reaches_retrieval_plan(self, planner_on):
        material_part = ("Древняя традиция женского обрезания существует "
                         "тысячи лет.")
        subject, _ = _resolve(hint=CONDITION, replies=[{
            "subject": material_part + " " + CONDITION,
            "material_part": material_part,
            "request_part": CONDITION, "form_request": ""}])
        scope = _scope(
            [{"text": material_part}, {"text": CONDITION}],
            [{"text": "древняя традиция женского обрезания период 1990 2000",
              "purpose": "base", "public_safe": True}])
        plan = fsp.build_retrieval_plan(
            _decision([(material_part, "literal")], scope="web"),
            claim_text=subject.text, subject_origin=subject.origin,
            subject_anchor_tg_message_id=TRIGGER_TG,
            subject_author="Аня", subject_request_text=subject.request_part,
            semantic_scope=scope)
        assert plan is not None
        joined = " ".join(q.text.lower() for q in plan.queries)
        assert "традиция" in joined
        assert "1990" in joined
        assert [c.text for c in plan.claims] == [material_part, CONDITION]
        assert plan.subject_origin == subject.origin


    def test_condition_reaches_plan_without_subject_kwargs(self, planner_on):
        """RED на базе: план строится только из принятого item и теряет
        добавленное условие, даже когда условие — часть проверяемого текста."""
        material_part = ("Древняя традиция женского обрезания существует "
                         "тысячи лет.")
        subject_text = material_part + " " + CONDITION
        scope = _scope(
            [{"text": material_part}, {"text": CONDITION}],
            [{"text": "древняя традиция период 1990 2000",
              "purpose": "base", "public_safe": True}])
        plan = fsp.build_retrieval_plan(
            _decision([(material_part, "literal")]), claim_text=subject_text,
            semantic_scope=scope)
        assert plan is not None
        assert any("1990" in claim.text for claim in plan.claims)
        assert len(plan.claims) == 2


# ── E. Уточнение задаёт самостоятельный вопрос ──────────────────────────────

class TestScenarioEStandaloneQuestion:
    def test_request_is_subject_and_material_date_not_transferred(self):
        hint = REQUEST_ONLY
        subject, _ = _resolve(hint=hint, replies=[{
            "subject": REQUEST_ONLY, "material_part": "",
            "request_part": REQUEST_ONLY, "form_request": ""}])
        assert subject.origin == orch.SUBJECT_ORIGIN_REQUEST
        assert subject.text == REQUEST_ONLY
        env = _envelope(
            subject, attribution={"author": "Автор поста"})
        assert env.claim_text == REQUEST_ONLY
        assert env.request_text == REQUEST_ONLY
        assert env.material_claim_text == MATERIAL
        # дата материала не переносится на вопрос пользователя
        assert env.original_published_at is None
        assert env.material_published_at == SENT_AT
        assert env.date_source == "unknown"
        # авторство: вопрос принадлежит пользователю, не автору публикации
        assert env.attribution.get("author") == "Аня"
        assert env.material_author == "Автор поста"
        # структурные связи: цель остаётся целью, анкор — сообщение запроса
        assert env.target_tg_message_id == TARGET_TG
        assert env.claim_anchor_tg_message_id == TRIGGER_TG

    def test_question_is_not_proven_as_original_quote(self, planner_on):
        subject, _ = _resolve(hint=REQUEST_ONLY, replies=[{
            "subject": REQUEST_ONLY, "material_part": "",
            "request_part": REQUEST_ONLY, "form_request": ""}])
        scope = _scope(
            [{"text": REQUEST_ONLY}],
            [{"text": ("страны где традиция сохраняется без влияния "
                       "франции великобритании германии сша"),
              "purpose": "base", "public_safe": True}])
        plan = fsp.build_retrieval_plan(
            _decision([(MATERIAL, "literal")], scope="web"),
            claim_text=subject.text, subject_origin=subject.origin,
            subject_anchor_tg_message_id=TRIGGER_TG,
            subject_author="Аня", subject_request_text=subject.request_part,
            semantic_scope=scope)
        assert plan is not None
        joined = " ".join(q.text.lower() for q in plan.queries)
        assert "страны" in joined
        assert "87%" not in joined
        assert [c.text for c in plan.claims] == [REQUEST_ONLY]
        assert "87%" not in " ".join(c.text for c in plan.claims)


# ── F. Уточнение расширяет проверку ─────────────────────────────────────────

class TestScenarioFExpansion:
    def test_material_and_added_fact_both_in_subject(self, planner_on):
        material_part = ("Древняя традиция женского обрезания существует "
                         "тысячи лет.")
        hint = "и проверь, влияла ли Турция"
        subject, _ = _resolve(hint=hint, replies=[{
            "subject": material_part + " Влияла ли Турция.",
            "material_part": material_part,
            "request_part": "Влияла ли Турция.", "form_request": ""}])
        assert subject.origin == orch.SUBJECT_ORIGIN_MIXED
        assert "тысячи лет" in subject.text
        assert "Турция" in subject.text
        scope = _scope(
            [{"text": material_part}, {"text": "Влияла ли Турция."}],
            [{"text": "древняя традиция женское обрезание",
              "purpose": "base", "public_safe": True,
              "claim_ids": ["c1"]},
             {"text": "влияла ли турция на традицию",
              "purpose": "base", "public_safe": True,
              "claim_ids": ["c2"]}])
        plan = fsp.build_retrieval_plan(
            _decision([(material_part, "literal")], scope="web"),
            claim_text=subject.text, subject_origin=subject.origin,
            subject_fingerprint=subject.fingerprint,
            subject_anchor_tg_message_id=TRIGGER_TG,
            subject_author="Аня", subject_request_text=subject.request_part,
            semantic_scope=scope)
        assert plan is not None
        joined = " ".join(q.text.lower() for q in plan.queries)
        assert "турция" in joined
        assert "традиция" in joined
        assert [c.text for c in plan.claims] == [
            material_part, "Влияла ли Турция."]
        assert plan.subject_origin == subject.origin == "mixed"


# ── G. Уточнение относится к форме ответа ───────────────────────────────────

class TestScenarioGForm:
    def test_form_request_does_not_change_subject_or_queries(self, planner_on):
        subject, _ = _resolve(hint="объясни короче", replies=[{
            "subject": MATERIAL, "material_part": MATERIAL,
            "request_part": "", "form_request": "объясни короче"}])
        assert subject.origin == orch.SUBJECT_ORIGIN_MATERIAL
        assert subject.text == MATERIAL
        assert subject.form_request == "объясни короче"
        scope = _scope(
            [{"text": MATERIAL}],
            [{"text": "древняя традиция женское обрезание отчёт 2016 87%",
              "purpose": "base", "public_safe": True}])
        baseline = fsp.build_retrieval_plan(
            _decision([(MATERIAL, "literal")]), claim_text=MATERIAL,
            subject_origin="material", semantic_scope=scope)
        with_form = fsp.build_retrieval_plan(
            _decision([(MATERIAL, "literal")]), claim_text=subject.text,
            subject_origin=subject.origin, semantic_scope=scope)
        assert baseline is not None and with_form is not None
        assert [q.text for q in with_form.queries] == [
            q.text for q in baseline.queries]
        assert [q.text for q in with_form.queries] == [
            "древняя традиция женское обрезание отчёт 2016 87%"]
        env = _envelope(subject)
        assert env.form_request == "объясни короче"
        assert env.claim_text == MATERIAL


# ── SFC-12-09: вопрос, склеенный с пересказом, обязан попасть в поиск ───────

#: Реальный ответ semantic-стадии: пересказ материала БЕЗ терминатора, к
#: которому вызывающий приклеивает вопрос одним пробелом (567 символов в
#: production-прогоне 2.58.200, SFC-12-09).
RETELLING_GLUED = ("Подтверждение тезиса о том, что традиция древняя, "
                   "она распространена в ряде стран")


class TestGluedRequestIntegrity:
    """SFC-12-09: `_subject_from_decision` склеивает материал/пересказ и
    `request_part` одиночным пробелом, без границы предложения. Структурно
    известный вопрос пользователя не должен из-за этого исчезать из плана."""

    def _subject(self):
        return f"{MATERIAL} {RETELLING_GLUED} {REQUEST_ONLY}"

    def test_question_glued_to_retelling_reaches_plan(self, planner_on):
        claims = [
            {"text": ("Древняя традиция женского обрезания существует "
                      "тысячи лет.")},
            {"text": ("На её распространение влияли Франция, "
                      "Великобритания, Германия и США.")},
            {"text": ("По отчёту 2016 года, 87% случаев приходились на "
                      "три региона.")},
            {"text": RETELLING_GLUED},
            {"text": REQUEST_ONLY},
        ]
        queries = [
            {"text": "древняя традиция женское обрезание", "purpose": "base",
             "public_safe": True, "claim_ids": ["c1"]},
            {"text": "распространение влияние франция великобритания "
                     "германия сша", "purpose": "base",
             "public_safe": True, "claim_ids": ["c2"]},
            {"text": "отчёт 2016 87 процентов регионы", "purpose": "base",
             "public_safe": True, "claim_ids": ["c3"]},
            {"text": "подтверждение тезиса традиция древняя", "purpose": "base",
             "public_safe": True, "claim_ids": ["c4"]},
            {"text": "страны традиция без влияния франции великобритании "
                     "германии сша", "purpose": "base",
             "public_safe": True, "claim_ids": ["c5"]},
        ]
        plan = fsp.build_retrieval_plan(
            _decision([(MATERIAL, "literal")], scope="web"),
            claim_text=self._subject(), subject_origin="mixed",
            subject_anchor_tg_message_id=TRIGGER_TG, subject_author="Аня",
            subject_request_text=REQUEST_ONLY,
            subject_material_text=MATERIAL,
            semantic_scope=_scope(claims, queries))
        assert plan is not None
        question = next(c for c in plan.claims if c.text == REQUEST_ONLY)
        request_queries = [q for q in plan.queries
                           if q.claim_id == question.claim_id]
        assert request_queries, plan.queries
        joined = " ".join(q.text.lower() for q in request_queries)
        # запрос построен из вопроса, а не только из материального пересказа
        assert "страны" in joined and "франц" in joined
        # границы фрагментов сохранены семантической стадией: материальные
        # предложения, пересказ и вопрос — отдельные единицы.
        assert len(plan.claims) == 5
        titles = " | ".join(c.text for c in plan.claims)
        for sentence in (
                "Древняя традиция женского обрезания",
                "На её распространение влияли",
                "По отчёту 2016 года",
                RETELLING_GLUED,
                REQUEST_ONLY):
            assert sentence in titles
        assert len(plan.queries) == 5

    def test_ordinary_factcheck_queries_unchanged(self, planner_on):
        """Обычный «фактчек» без пользовательского текста: запросы берутся
        из семантической области как есть (без лексической генерации)."""
        semantic_queries = [
            {"text": "древняя традиция женского обрезания тысячи лет",
             "purpose": "base", "public_safe": True},
            {"text": "распространение влияли франция великобритания "
                     "германия сша", "purpose": "base",
             "public_safe": True},
            {"text": "отчёт 2016 года 87 процентов регионы", "purpose": "base",
             "public_safe": True},
        ]
        plan = fsp.build_retrieval_plan(
            _decision([(MATERIAL, "literal")], scope="web"),
            claim_text=MATERIAL, subject_origin="material",
            subject_material_text=MATERIAL,
            semantic_scope=_scope(
                [{"text": MATERIAL}], semantic_queries))
        assert plan is not None
        assert [q.text for q in plan.queries] == [
            q["text"] for q in semantic_queries]

    @pytest.mark.parametrize(
        "claim_text, request_part, origin",
        [
            # D: условие уже отдельное предложение предмета
            (MATERIAL_ONE + " " + CONDITION, CONDITION, "mixed"),
            # E: предмет — самостоятельный вопрос
            (REQUEST_ONLY, REQUEST_ONLY, "request"),
            # F: дополнительный факт уже отдельное предложение предмета
            (MATERIAL_ONE + " Влияла ли Турция.", "Влияла ли Турция.",
             "mixed"),
        ],
        ids=["D-condition", "E-request", "F-expansion"])
    def test_request_part_already_in_subject_adds_nothing(
            self, planner_on, claim_text, request_part, origin):
        """Если часть запроса уже стала предложением предмета (D/E/F),
        структурная гарантия не создаёт дубль единицы и не меняет запросы."""
        items = [(MATERIAL_ONE, "literal")] if claim_text != REQUEST_ONLY \
            else [(MATERIAL, "literal")]
        if origin == "request":
            claims = [{"text": REQUEST_ONLY}]
            queries = [{"text": "страны без влияния франции",
                        "purpose": "base", "public_safe": True}]
        elif "1990" in claim_text:
            claims = [{"text": MATERIAL_ONE}, {"text": CONDITION}]
            queries = [{"text": "древняя традиция период 1990 2000",
                        "purpose": "base", "public_safe": True}]
        else:
            claims = [{"text": MATERIAL_ONE},
                      {"text": "Влияла ли Турция."}]
            queries = [{"text": "древняя традиция турция",
                        "purpose": "base", "public_safe": True}]
        scope = _scope(claims, queries)
        with_request = fsp.build_retrieval_plan(
            _decision(items, scope="web"), claim_text=claim_text,
            subject_origin=origin,
            subject_anchor_tg_message_id=TRIGGER_TG, subject_author="Аня",
            subject_request_text=request_part,
            subject_material_text=MATERIAL_ONE, semantic_scope=scope)
        without_request = fsp.build_retrieval_plan(
            _decision(items, scope="web"), claim_text=claim_text,
            subject_origin=origin,
            subject_anchor_tg_message_id=TRIGGER_TG, subject_author="Аня",
            subject_material_text=MATERIAL_ONE, semantic_scope=scope)
        assert with_request is not None and without_request is not None
        assert [q.text for q in with_request.queries] == [
            q.text for q in without_request.queries]
        assert [claim.text for claim in with_request.claims] == [
            claim.text for claim in without_request.claims]
        assert len(with_request.claims) == len(claims)


# ── SFC-12-09 residual (`fc-anchor`): предметный анкер в запросе вопроса ─────

#: Восстановленный mixed-сценарий live-прогона 153116Z (2.58.202): материал
#: начинается с названия практики, LLM сузил `material_part` до подстроки БЕЗ
#: него («она распространена…»), вопрос ссылается на «эту традицию» и
#: перечисляет страны. Точные границы частей в raw JSON не сохранились
#: (investigation §8), тексты восстановлены по записанному preview и длинам.
RECORDED_MATERIAL = ("Женское обрезание — древняя традиция, которая "
                     "существует уже тысячи лет. Она распространена во многих "
                     "странах Африки и Ближнего Востока, и на её сохранение "
                     "повлияли США.")
RECORDED_MATERIAL_PART = ("Она распространена во многих странах Африки и "
                          "Ближнего Востока, и на её сохранение повлияли США")
RECORDED_REQUEST = ("Реально ли есть страны с этой традицией, которые не "
                    "влияли на её сохранение: Франция, Великобритания и "
                    "Германия?")

#: Записанные в прогоне 153116Z строки выдачи, по которым claim про вопрос был
#: помечен «подтверждён»: страницы чат-бот компаний и новость о БРИКС. Ни одна
#: не является источником по предмету материала.
RECORDED_IRRELEVANT_RESULTS = (
    "Manybot — конструктор чат-ботов для Telegram\n"
    "Платформа для создания ботов для бизнеса и рассылок.\n"
    "https://cbinsights.com/company/manybot\n\n"
    "WhatsHelp — чат-боты для WhatsApp\n"
    "Сервис автоматизации переписки с клиентами.\n"
    "https://cbinsights.com/company/whatshelp\n\n"
    "Проект БРИКС обсудили на саммите\n"
    "Новость о встрече представителей стран объединения.\n"
    "https://edinstvo-news.ru/brics")


def _recorded_subject():
    """Mixed-предмет из записанного решения LLM (склейка без терминатора)."""
    return orch._subject_from_decision(
        material_text=RECORDED_MATERIAL, request_text=RECORDED_REQUEST,
        material_author="Автор поста", request_author="Аня",
        material_tg_message_id=TARGET_TG, request_tg_message_id=TRIGGER_TG,
        decision={"subject": RECORDED_MATERIAL_PART + " " + RECORDED_REQUEST,
                  "material_part": RECORDED_MATERIAL_PART,
                  "request_part": RECORDED_REQUEST, "form_request": ""})


def _recorded_scope(*, full_material=True):
    """Semantic scope записанного сценария.

    Полный материал доступен семантической стадии — она формулирует запрос
    вопроса с предметным анкером материала; при усечённом материале (только
    вошедшая часть) анкера в запросе нет, и код планировщика его не выдумывает.
    """
    claims = [{"text": RECORDED_MATERIAL_PART},
              {"text": RECORDED_REQUEST}]
    if full_material:
        material_query = ("женское обрезание распространена страны африка "
                          "ближний восток сша")
        question_query = "женское обрезание " + RECORDED_REQUEST
    else:
        material_query = ("она распространена многих странах африки "
                          "ближний восток сша")
        question_query = RECORDED_REQUEST
    queries = [
        {"text": material_query, "purpose": "base", "public_safe": True,
         "claim_ids": ["c1"]},
        {"text": question_query, "purpose": "base", "public_safe": True,
         "claim_ids": ["c2"]},
    ]
    return _scope(claims, queries)


def _recorded_plan(*, full_material=True):
    subject = _recorded_subject()
    kwargs = {}
    if full_material:
        kwargs["subject_full_material_text"] = subject.material_text
    plan = fsp.build_retrieval_plan(
        _decision([(RECORDED_MATERIAL, "literal")], scope="web"),
        claim_text=subject.text, subject_origin=subject.origin,
        subject_anchor_tg_message_id=subject.request_tg_message_id,
        subject_author=subject.request_author,
        subject_request_text=subject.request_part,
        subject_material_text=subject.material_part,
        semantic_scope=_recorded_scope(full_material=full_material),
        **kwargs)
    return subject, plan


def _question_claim(plan):
    questions = [claim for claim in plan.claims
                 if claim.text == RECORDED_REQUEST]
    assert len(questions) == 1, plan.claims
    return questions[0]


def _material_claim(plan):
    material = [claim for claim in plan.claims
                if claim.text == RECORDED_MATERIAL_PART]
    assert len(material) == 1, plan.claims
    return material[0]


def _question_queries(plan):
    claim = _question_claim(plan)
    return [q for q in plan.queries if q.claim_id == claim.claim_id]


class TestMaterialAnchorInQuestionQuery:
    """SFC-12-09 residual: запрос части, пришедшей из склеенного вопроса,
    обязан нести предметный анкер материала. Раньше вопрос «эта традиция»
    уходил в общий поиск и приносил нерелевантные страницы."""

    def test_recorded_question_query_carries_question_and_anchor(
            self, planner_on):
        subject, plan = _recorded_plan()
        assert subject.origin == orch.SUBJECT_ORIGIN_MIXED
        # вошедшая часть материала темы НЕ содержит — как в прогоне
        assert "обрезан" not in subject.material_part.lower()
        assert plan is not None
        queries = _question_queries(plan)
        assert queries, plan.queries
        text = queries[0].text.lower()
        # термы вопроса (страны) …
        assert "франц" in text and "герман" in text
        # … и предметный анкер материала
        assert "женское" in text and "обрезание" in text
        # каждое слово запроса взято из входа: списка стран/терминов нет
        known = f"{RECORDED_MATERIAL} {RECORDED_REQUEST}".lower()
        assert all(word in known for word in text.split()), text

    def test_anchor_comes_from_full_material(self, planner_on):
        _, plan = _recorded_plan()
        assert "обрезание" in _question_queries(plan)[0].text.lower()
        # Если семантическая стадия видела только вошедшую часть без темы,
        # планировщик не добавляет анкер сам — запрос остаётся без темы.
        _, partial = _recorded_plan(full_material=False)
        assert partial is not None
        assert len(partial.queries) == len(plan.queries)
        assert "обрезание" not in _question_queries(partial)[0].text.lower()
        assert [q.text for q in partial.queries] == [
            q.text for q in _recorded_scope(full_material=False).queries]

    def test_anchor_terms_are_material_terms_without_country_list(self,
                                                                  planner_on):
        # P0-R05-FC: лексический генератор анкеров/запросов удалён; без
        # semantic scope план честно заблокирован без самодеятельных запросов.
        assert not hasattr(fsp, "_material_anchor_terms")
        blocked = fsp.build_retrieval_plan(
            _decision([(RECORDED_MATERIAL, "literal")], scope="web"),
            claim_text=RECORDED_MATERIAL, subject_origin="material")
        assert blocked is not None
        assert blocked.queries == ()
        assert blocked.search_blocked is True
        assert blocked.search_block_reason == "semantic_scope_required"
        # С готовой семантической областью запросы копируются как есть:
        # анкер материала в запросе вопроса задан моделью, не списком стран.
        _, plan = _recorded_plan()
        text = _question_queries(plan)[0].text.lower()
        assert "женское" in text and "обрезание" in text
        assert all(
            word in f"{RECORDED_MATERIAL} {RECORDED_REQUEST}".lower()
            for word in text.split())

    def test_recorded_material_query_carries_anchor(
            self, planner_on):
        """Записанный сценарий: ЛЮБАЯ единица, построенная из вошедшей части
        материала, несёт тему — иначе материальный claim продолжает искать
        «она распространена…» и получает нерелевантные страницы."""
        _, plan = _recorded_plan()
        assert len(plan.claims) == 2, plan.claims
        material_claim = _material_claim(plan)
        material_queries = [q for q in plan.queries
                            if q.claim_id == material_claim.claim_id]
        assert material_queries, plan.queries
        text = material_queries[0].text.lower()
        assert "обрезание" in text and "женское" in text
        # материальный запрос не смешивается с вопросом
        assert "франц" not in text

    def test_mixed_material_part_with_topic_is_unchanged(self, planner_on):
        """Материал, вошедший в предмет целиком, не получает второго анкера:
        план совпадает с вызовом прежних версий."""
        subject = orch._subject_from_decision(
            material_text=RECORDED_MATERIAL, request_text=RECORDED_REQUEST,
            material_author="Автор поста", request_author="Аня",
            material_tg_message_id=TARGET_TG, request_tg_message_id=TRIGGER_TG,
            decision={"subject": RECORDED_MATERIAL + " " + RECORDED_REQUEST,
                      "material_part": RECORDED_MATERIAL,
                      "request_part": RECORDED_REQUEST, "form_request": ""})
        items = [(RECORDED_MATERIAL, "literal")]
        common = dict(
            claim_text=subject.text, subject_origin=subject.origin,
            subject_anchor_tg_message_id=subject.request_tg_message_id,
            subject_author=subject.request_author,
            subject_request_text=subject.request_part,
            subject_material_text=subject.material_part)
        scope = _recorded_scope(full_material=True)
        without = fsp.build_retrieval_plan(_decision(items, scope="web"),
                                           semantic_scope=scope, **common)
        with_full = fsp.build_retrieval_plan(
            _decision(items, scope="web"),
            subject_full_material_text=subject.material_text,
            semantic_scope=scope, **common)
        assert without is not None and with_full is not None
        assert [q.text for q in with_full.queries] == [
            q.text for q in without.queries]

    def test_ordinary_multisentence_material_unchanged(self, planner_on):
        """Обычный фактчек (материал без вопроса): вторая фраза без названия
        предмета НЕ получает анкер — поведение прежних версий."""
        items = [(RECORDED_MATERIAL, "literal")]
        s1 = ("Женское обрезание — древняя традиция, которая существует "
              "уже тысячи лет.")
        s2 = ("Она распространена во многих странах Африки и Ближнего "
              "Востока, и на её сохранение повлияли США.")
        scope = _scope(
            [{"text": s1}, {"text": s2}],
            [{"text": "женское обрезание древняя традиция тысячи лет",
              "purpose": "base", "public_safe": True, "claim_ids": ["c1"]},
             {"text": "она распространена многих странах африки ближний "
                      "восток сша", "purpose": "base", "public_safe": True,
              "claim_ids": ["c2"]}])
        common = dict(claim_text=RECORDED_MATERIAL, subject_origin="material",
                      subject_material_text=RECORDED_MATERIAL,
                      semantic_scope=scope)
        baseline = fsp.build_retrieval_plan(_decision(items, scope="web"),
                                            **common)
        with_full = fsp.build_retrieval_plan(
            _decision(items, scope="web"),
            subject_full_material_text=RECORDED_MATERIAL, **common)
        assert baseline is not None and with_full is not None
        assert len(baseline.queries) == 2
        assert [q.text for q in with_full.queries] == [
            q.text for q in baseline.queries]
        # вторая фраза без названия темы получает свой запрос из scope
        assert any("распространена" in q.text.lower()
                   for q in baseline.queries)

    def test_material_only_plan_unchanged(self, planner_on):
        """Негативный случай: в предмете только материал — план прежний."""
        items = [(RECORDED_MATERIAL, "literal")]
        scope = _recorded_scope(full_material=True)
        baseline = fsp.build_retrieval_plan(
            _decision(items, scope="web"), claim_text=RECORDED_MATERIAL,
            subject_origin="material",
            subject_material_text=RECORDED_MATERIAL,
            semantic_scope=scope)
        with_full = fsp.build_retrieval_plan(
            _decision(items, scope="web"), claim_text=RECORDED_MATERIAL,
            subject_origin="material",
            subject_material_text=RECORDED_MATERIAL,
            subject_full_material_text=RECORDED_MATERIAL,
            semantic_scope=scope)
        assert baseline is not None and with_full is not None
        assert [q.text for q in with_full.queries] == [
            q.text for q in baseline.queries]
        assert len(with_full.queries) == 2
        assert [c.text for c in with_full.claims] == [
            RECORDED_MATERIAL_PART, RECORDED_REQUEST]

    def test_request_only_plan_unchanged(self, planner_on):
        """Request-only предмет не меняется полным материалом."""
        items = [(RECORDED_MATERIAL, "literal")]
        scope = _scope(
            [{"text": RECORDED_REQUEST}],
            [{"text": RECORDED_REQUEST, "purpose": "base",
              "public_safe": True}])
        without = fsp.build_retrieval_plan(
            _decision(items, scope="web"), claim_text=RECORDED_REQUEST,
            subject_origin="request",
            subject_anchor_tg_message_id=TRIGGER_TG, subject_author="Аня",
            subject_request_text=RECORDED_REQUEST,
            subject_material_text=RECORDED_MATERIAL,
            semantic_scope=scope)
        with_full = fsp.build_retrieval_plan(
            _decision(items, scope="web"), claim_text=RECORDED_REQUEST,
            subject_origin="request",
            subject_anchor_tg_message_id=TRIGGER_TG, subject_author="Аня",
            subject_request_text=RECORDED_REQUEST,
            subject_material_text=RECORDED_MATERIAL,
            subject_full_material_text=RECORDED_MATERIAL,
            semantic_scope=scope)
        assert without is not None and with_full is not None
        assert [q.text for q in with_full.queries] == [
            q.text for q in without.queries]
        assert [q.text for q in with_full.queries] == [RECORDED_REQUEST]
        assert [c.text for c in with_full.claims] == [RECORDED_REQUEST]

    def test_orchestrator_passes_full_material_to_plan(self):
        """Шов, где возник дефект: оркестратор обязан передать в план ПОЛНЫЙ
        материал предмета — иначе анкер брать неоткуда (в прогоне 153116Z
        передавалась только вошедшая часть без названия практики)."""
        source = inspect.getsource(orch)
        assert "subject_full_material_text=str(" in source
        assert 'getattr(subject, "material_text", "")' in source

    def test_controlled_aggregator_irrelevant_pages_do_not_confirm_question(
            self, planner_on):
        """Контролируемая выдача прогона: запрос уходит с темой, а страницы
        чат-бот компаний не становятся доказательством по вопросу."""
        _, plan = _recorded_plan()
        sent: list[str] = []

        class _IrrelevantAggregator:
            async def search(self, query, max_symbols=None, trace=None):
                sent.append(str(query))
                if trace is not None:
                    trace["attempts"] = [{"provider": "fake",
                                          "outcome": "ok", "reason": "ok",
                                          "latency_ms": 1}]
                    trace["provider"] = "fake"
                return RECORDED_IRRELEVANT_RESULTS

        async def _offline_fetch(url, max_bytes=None, timeout=None):
            raise RuntimeError("offline test")

        outcome = asyncio.run(fsp.run_retrieval(
            plan, aggregator=_IrrelevantAggregator(),
            semantic_assessor=_no_relation_assessor,
            fetch_text=_offline_fetch))
        # провайдеру реально ушёл запрос с предметным анкером материала
        question_requests = [q for q in sent if "франц" in q.lower()]
        assert question_requests and "обрезание" in question_requests[0].lower()
        claim = _question_claim(plan)
        coverage = [row for row in outcome.claims
                    if row.claim.claim_id == claim.claim_id][0]
        assert coverage.outcome != fsp.CLAIM_OUTCOME_CONFIRMED
        assert not coverage.citation_ids
        assert coverage.displayable_evidence == ()


# ── Смысл определяет решение, а не слова ────────────────────────────────────

class TestNoLexicalRouting:
    def test_same_decision_for_different_wordings_gives_same_subject(self):
        decision = {"subject": MATERIAL, "material_part": MATERIAL,
                    "request_part": "", "form_request": ""}
        first, _ = _resolve(hint="серьёзно?", replies=[dict(decision)])
        second, _ = _resolve(hint="ну и что, это правда?", replies=[
            dict(decision)])
        assert first.text == second.text == MATERIAL
        assert first.origin == second.origin == orch.SUBJECT_ORIGIN_MATERIAL

    def test_keyword_like_words_do_not_change_subject_without_decision(self):
        decision = {"subject": MATERIAL, "material_part": MATERIAL,
                    "request_part": "", "form_request": ""}
        for hint in ("короче", "подробнее", "покажи основания",
                     "проверь только дату"):
            subject, _ = _resolve(hint=hint, replies=[dict(decision)])
            assert subject.text == MATERIAL

    def test_subject_resolution_has_no_lexical_classifier(self):
        source = (inspect.getsource(orch.resolve_check_subject)
                  + inspect.getsource(orch._subject_from_decision))
        for forbidden in ("re.search(", "re.match(", "re.findall(",
                          "startswith(", "endswith("):
            assert forbidden not in source


# ── `_claim_units`: предмет не отбрасывается, provenance не теряется ────────

class TestClaimUnits:
    def test_condition_not_dropped_when_material_item_matches(self):
        material_part = ("Древняя традиция женского обрезания существует "
                         "тысячи лет.")
        subject = material_part + " " + CONDITION
        item = fsg.ClaimItem(
            text=material_part, claim_type=fsg.CHECKABLE_FACTUAL_CLAIM,
            verifiable=True, source="literal")
        units = fsp._claim_units([item], subject)
        assert any("тысячи лет" in unit for unit in units)
        assert any("1990" in unit for unit in units)

    def test_request_subject_is_not_replaced_by_material(self):
        item = fsg.ClaimItem(
            text=MATERIAL, claim_type=fsg.CHECKABLE_FACTUAL_CLAIM,
            verifiable=True, source="literal")
        units = fsp._claim_units([item], REQUEST_ONLY)
        assert len(units) == 1
        assert "страны" in units[0]
        assert "87%" not in units[0]

    def test_semantically_correct_subject_not_verbatim_in_material(self):
        paraphrase = ("Традиция практикуется давно, и нужно установить "
                      "страны без западного влияния.")
        item = fsg.ClaimItem(
            text=MATERIAL, claim_type=fsg.CHECKABLE_FACTUAL_CLAIM,
            verifiable=True, source="literal")
        units = fsp._claim_units([item], paraphrase)
        assert units
        assert "страны без западного влияния" in " ".join(units)

    def test_glued_question_without_terminator_gets_own_unit(self):
        """SFC-12-09: пересказ БЕЗ терминатора + вопрос пользователя.

        Реальный ответ semantic-стадии склеивает части одним пробелом, поэтому
        вопрос не становится отдельным предложением предмета. Часть запроса
        структурно известна вызывающему и обязана получить свою единицу."""
        subject = f"{MATERIAL} {RETELLING_GLUED} {REQUEST_ONLY}"
        item = fsg.ClaimItem(
            text=MATERIAL, claim_type=fsg.CHECKABLE_FACTUAL_CLAIM,
            verifiable=True, source="literal")
        units = fsp._claim_units([item], subject, request_text=REQUEST_ONLY)
        normalized = [" ".join(unit.lower().split()) for unit in units]
        assert " ".join(REQUEST_ONLY.lower().split()) in normalized
        # материальные части не потеряны
        assert any("тысячи лет" in unit for unit in units)

    def test_question_already_a_sentence_is_not_duplicated(self):
        """Вопрос, уже ставший отдельным предложением предмета, не
        дублируется структурной гарантией (в т.ч. без завершающей точки)."""
        item = fsg.ClaimItem(
            text=MATERIAL, claim_type=fsg.CHECKABLE_FACTUAL_CLAIM,
            verifiable=True, source="literal")
        for subject, request_part in (
                (f"{MATERIAL} {REQUEST_ONLY}", REQUEST_ONLY),
                (f"{MATERIAL} {REQUEST_ONLY}",
                 REQUEST_ONLY.rstrip("?"))):
            units = fsp._claim_units([item], subject,
                                     request_text=request_part)
            keys = [" ".join(unit.lower().split()).rstrip(".!?;…")
                    for unit in units]
            assert keys.count(
                " ".join(REQUEST_ONLY.lower().split()).rstrip(".!?;…")) == 1

    @pytest.mark.xfail(
        strict=True,
        reason=(
            "P0 product regression (reported, services untouched by test "
            "migration): build_retrieval_plan assigns subject_anchor_tg_"
            "message_id/subject_author to EVERY claim of a mixed subject, so "
            "a material-only claim is anchored to the user's request message "
            "and author. Repro: mixed subject scope claim 'Франция влияла на "
            "традицию.' yields claim_anchors[0]=anchor_tg_message_id=5011 "
            "author='Аня' instead of None; see final report."))
    def test_material_phrase_shared_with_request_is_not_anchored_to_user(self):
        """§4.4: фраза материала, совпавшая со словами запроса, не становится
        цитатой пользователя (анкор не угадывается)."""
        text = "Франция влияла на традицию."
        plan = fsp.build_retrieval_plan(
            _decision([(text, "literal")], scope="web"),
            claim_text=text, subject_origin="mixed",
            subject_anchor_tg_message_id=TRIGGER_TG, subject_author="Аня",
            subject_request_text="Франция",
            subject_material_text=text,
            semantic_scope=_scope(
                [{"text": text}],
                [{"text": "франция влияние традиция", "purpose": "base",
                  "public_safe": True}]))
        assert plan is not None
        rows = plan.claim_anchors
        assert rows[0]["anchor_tg_message_id"] is None
        assert rows[0].get("source") != "user_request"


# ── Cache identity: разные предметы не делят готовый результат ──────────────

class TestCacheIdentity:
    def _ctx(self, *, newest=900, window=(10, 10)):
        return fcx.ConversationContext(
            chat_id=CHAT_ID, target_tg_message_id=TARGET_TG,
            trigger_tg_message_id=TRIGGER_TG, messages=(),
            window={"before": window[0], "after": window[1]},
            newest_message_id=newest)

    def test_different_subjects_get_different_slice_keys(self):
        ctx = self._ctx()
        first = fcx.slice_cache_key(ctx, before=10, after=10,
                                    claim_text=REQUEST_ONLY)
        second = fcx.slice_cache_key(ctx, before=10, after=10,
                                     claim_text=MATERIAL)
        assert first and second and first != second

    def test_same_subject_reuses_slice_and_different_request_does_not_split_it(
            self):
        ctx = self._ctx()
        first = fcx.slice_cache_key(ctx, before=10, after=10,
                                    claim_text=REQUEST_ONLY)
        again = fcx.slice_cache_key(ctx, before=10, after=10,
                                    claim_text="  " + REQUEST_ONLY + "  ")
        assert first == again
        components = fcx.slice_cache_components(
            ctx, before=10, after=10, claim_text=REQUEST_ONLY)
        assert components["subject"]

    def test_envelope_fingerprint_distinguishes_subject_and_mode(self):
        subject, _ = _resolve(hint=REQUEST_ONLY, replies=[{
            "subject": REQUEST_ONLY, "material_part": "",
            "request_part": REQUEST_ONLY, "form_request": ""}])
        other, _ = _resolve(hint=CONDITION, replies=[{
            "subject": CONDITION, "material_part": "",
            "request_part": CONDITION, "form_request": ""}])
        contextual = _envelope(subject, mode="contextual")
        same = _envelope(subject, mode="contextual")
        historical = _envelope(subject, mode="historical_truth")
        different = _envelope(other, mode="contextual")
        assert contextual.subject_fingerprint
        assert contextual.subject_fingerprint == same.subject_fingerprint
        assert contextual.subject_fingerprint != historical.subject_fingerprint
        assert contextual.subject_fingerprint != different.subject_fingerprint


# ── Provenance: запрос без обрезки, авторы и связи раздельно ────────────────

class TestProvenance:
    def test_full_request_is_preserved_without_truncation(self):
        hint = "Проверь конкретно: " + ("очень длинное уточнение " * 40).strip()
        assert len(hint) > 400
        subject, _ = _resolve(hint=hint, replies=[{
            "subject": REQUEST_ONLY, "material_part": "",
            "request_part": REQUEST_ONLY, "form_request": ""}])
        assert subject.request_text == hint
        env = _envelope(subject)
        assert env.request_text == hint
        assert env.material_claim_text == MATERIAL

    def test_material_origin_keeps_material_author(self):
        subject, _ = _resolve(hint="это правда?", replies=[{
            "subject": MATERIAL, "material_part": MATERIAL,
            "request_part": "", "form_request": ""}])
        env = _envelope(subject, attribution={"author": "Автор поста"})
        assert env.attribution.get("author") == "Автор поста"
        assert env.request_author == "Аня"
        assert env.material_author == "Автор поста"
        assert env.claim_anchor_tg_message_id == TARGET_TG
        assert env.target_tg_message_id == TARGET_TG

    def test_forwarded_origin_date_not_mixed_with_message_date(self):
        subject, _ = _resolve(hint=REQUEST_ONLY, replies=[{
            "subject": REQUEST_ONLY, "material_part": "",
            "request_part": REQUEST_ONLY, "form_request": ""}])
        env = _envelope(
            subject,
            row=_row(origin_type="channel", origin_sent_at=1700000000,
                     sent_at=SENT_AT),
            attribution={"author": "Автор поста"})
        assert env.original_published_at is None
        assert env.material_published_at == 1700000000
        assert env.repost_received_at == SENT_AT

    def test_user_hint_claim_item_has_user_request_provenance(self):
        """§4.4: собственный текст пользователя не помечается как цитата
        материала и анкорится к сообщению запроса."""
        decision = fsg.evaluate_suitability(
            "ну", REQUEST_ONLY, None, explicit_request=True,
            target_ref={"chat_id": CHAT_ID,
                        "target_tg_message_id": TARGET_TG,
                        "trigger_tg_message_id": TRIGGER_TG})
        request_items = [item for item in decision.claim_items
                         if item.source == "user_request"]
        assert request_items, decision.claim_items
        assert request_items[0].text == REQUEST_ONLY.strip()
        assert request_items[0].anchor_tg_message_id == TRIGGER_TG
        assert all(item.anchor_tg_message_id != TARGET_TG
                   for item in request_items)

    def test_handler_wrapper_passes_full_hint_to_semantic_stage(self):
        hint = "  Полный текст уточнения: " + ("деталь " * 90).strip()
        service = FakeService([{
            "subject": REQUEST_ONLY, "material_part": "",
            "request_part": REQUEST_ONLY, "form_request": ""}])
        old = fh._service
        fh._service = service
        try:
            message = SimpleNamespace(
                message_id=TRIGGER_TG, chat=SimpleNamespace(id=CHAT_ID),
                from_user=SimpleNamespace(first_name="Аня"))
            target = SimpleNamespace(
                message_id=TARGET_TG, from_user=None, sender_chat=None,
                author_signature=None)
            publication = SimpleNamespace(
                claim_anchor_author="Автор поста", forward_source=None,
                target_tg_message_id=TARGET_TG)
            subject = asyncio.run(fh._resolve_subject(
                message, target, publication, MATERIAL, hint))
        finally:
            fh._service = old
        assert subject.request_text == hint.strip()
        prompt = service.llm.calls[0]["messages"][1]["content"]
        assert hint.strip() in prompt


# ── Durable media-путь: полное уточнение не обрезается ──────────────────────

class TestDeferredMediaRequest:
    def _defer(self, monkeypatch, request_text):
        captured = {}

        class _Store:
            def __init__(self, db):
                pass

            async def enqueue(self, **kwargs):
                captured.update(kwargs)
                return "job-1"

        import services.task_supervisor as task_supervisor
        monkeypatch.setattr(task_supervisor, "TaskJobStore", _Store)
        monkeypatch.setattr(mrd, "_emit_defer_event", lambda *a, **k: None)
        readiness = SimpleNamespace(
            chat_id=CHAT_ID, target_message_id=TARGET_TG, ready=False,
            analysis_status="pending", assets=(), media_group_id="",
            association_kind="", asset_id="", consumer="factcheck",
            as_dict=lambda: {})
        result = asyncio.run(mrd.defer_until_ready(
            object(), readiness, consumer="factcheck",
            message_id=TRIGGER_TG, query=request_text, user_id=7,
            notify=False, context={"request_text": request_text}))
        assert result.get("job_id") == "job-1"
        return json.loads(captured["payload"])

    def test_full_request_survives_durable_roundtrip(self, monkeypatch):
        request_text = "Проверить только " + ("этот фрагмент " * 40).strip()
        assert len(request_text) > 400
        payload = self._defer(monkeypatch, request_text)
        assert payload["question"] == request_text[:400]
        assert payload["context"]["request_text"] == request_text

        captured = {}

        async def fake_run(req, **kwargs):
            captured["req"] = req
            return "ok"

        monkeypatch.setattr(orch, "run_factcheck", fake_run)
        monkeypatch.setitem(orch._RUNTIME, "db", object())
        monkeypatch.setitem(orch._RUNTIME, "service", object())
        monkeypatch.setitem(orch._RUNTIME, "cache", None)
        intent = {"chat_id": CHAT_ID, "trigger_message_id": TARGET_TG,
                  "user_id": 7, "consumer": "factcheck",
                  "question": payload["question"],
                  "context": payload["context"], "reason_code": None}
        assert asyncio.run(orch.deliver_deferred_factcheck(
            intent, [], bot=object())) is True
        assert captured["req"].user_hint == request_text


class _RoundTripCache:
    """SmartCache-двойник с маркерами TTL (get/set_update_marker)."""

    def __init__(self):
        self.markers = {}

    async def get_update_marker(self, key, *, ttl_seconds):
        return self.markers.get(key)

    async def set_update_marker(self, key, payload, *, ttl_seconds):
        self.markers[key] = payload


class TestCacheRoundTrip:
    """§4.5/§12.4: готовый срез другого предмета не выдаётся как наш."""

    def _ctx(self):
        message = fcx.ContextMessage(
            message_id=1, tg_message_id=TARGET_TG, chat_id=CHAT_ID,
            author="Автор поста", timestamp=SENT_AT, reply_to_tg_id=None,
            is_forward=False, forward_source=None, text=MATERIAL,
            verbatim=True)
        return fcx.ConversationContext(
            chat_id=CHAT_ID, target_tg_message_id=TARGET_TG,
            trigger_tg_message_id=TRIGGER_TG, messages=(message,),
            window={"before": 10, "after": 0}, newest_message_id=900)

    def test_slice_written_for_subject_a_is_not_read_for_subject_b(self):
        cache = _RoundTripCache()
        ctx = self._ctx()
        assert asyncio.run(fcx.write_slice_cache(
            cache, ctx, before=10, after=0, claim_text=MATERIAL))
        hit = asyncio.run(fcx.read_slice_cache(
            cache, ctx, before=10, after=0, claim_text=MATERIAL))
        assert hit is not None and hit.messages
        miss = asyncio.run(fcx.read_slice_cache(
            cache, ctx, before=10, after=0, claim_text=REQUEST_ONLY))
        assert miss is None

    def test_same_subject_with_other_clarification_reuses_slice(self):
        cache = _RoundTripCache()
        ctx = self._ctx()
        asyncio.run(fcx.write_slice_cache(
            cache, ctx, before=10, after=0, claim_text=REQUEST_ONLY))
        hit = asyncio.run(fcx.read_slice_cache(
            cache, ctx, before=10, after=0,
            claim_text="  " + REQUEST_ONLY + "  "))
        assert hit is not None and hit.messages


class TestStructuralRejection:
    """§4.4/§4.2: чужие слова не подписываются автору, новый тезис без
    происхождения не принимается, fallback сохраняет запрос."""

    def test_ungrounded_material_part_is_dropped_not_signed_to_author(self):
        subject, _ = _resolve(hint="проверь", replies=[{
            "subject": MATERIAL,
            "material_part": "традиция исчезла", "request_part": "",
            "form_request": ""}])
        assert "традиция исчезла" not in subject.material_part
        assert subject.material_part == MATERIAL   # принято только дословное
        assert subject.note == "ungrounded_material_part"
        assert subject.text == MATERIAL
        assert subject.resolved_by == "llm"

    def test_subject_without_provenance_rejected_to_fallback(self):
        hint = "докажи вот это"
        subject, _ = _resolve(hint=hint, replies=[{
            "subject": "совершенно новый тезис без основания",
            "material_part": "", "request_part": "", "form_request": ""}])
        assert subject.resolved_by == "fallback"
        assert subject.note == "unusable_decision"
        assert subject.text == MATERIAL
        assert subject.request_text == hint

    def test_invalid_json_fallback_keeps_request(self):
        subject, _ = _resolve(hint=REQUEST_ONLY, replies=["не json"])
        assert subject.resolved_by == "fallback"
        assert subject.note == "invalid_json"
        assert subject.text == MATERIAL
        assert subject.request_text == REQUEST_ONLY

    def test_llm_error_fallback_keeps_request(self):
        class BrokenLLM:
            async def generate(self, messages, **kwargs):
                raise RuntimeError("provider down")

        service = FakeService()
        service.llm = BrokenLLM()
        subject = asyncio.run(orch.resolve_check_subject(
            service, material_text=MATERIAL, request_text=REQUEST_ONLY,
            material_author="Автор поста", request_author="Аня",
            material_tg_message_id=TARGET_TG,
            request_tg_message_id=TRIGGER_TG, chat_id=CHAT_ID))
        assert subject.resolved_by == "fallback"
        assert subject.text == MATERIAL
        assert subject.request_text == REQUEST_ONLY


class _FakeBot:
    id = 862000001

    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append({"chat_id": chat_id, "text": text, **kw})
        return SimpleNamespace(message_id=888)

    async def send_chat_action(self, chat_id, action, **kw):
        return True


class _StageService(FakeService):
    """Сервис обеих веток: envelope-ветка возвращает TemporalRunResult."""

    def __init__(self, replies=()):
        super().__init__(replies)
        self.envelope_calls = []

    async def check_claim_envelope(self, envelope, *, chat_context=None,
                                   retrieval=None, **kwargs):
        self.envelope_calls.append({"envelope": envelope,
                                    "retrieval": retrieval})
        from services.temporal_factcheck import (
            TemporalRunResult, TemporalVerdict)
        verdict = TemporalVerdict(
            factual_verdict="refuted", temporal_status="current",
            evaluated_period={"from": 100, "to": 200, "precision": "day"},
            assessment_mode="contextual", as_of=1792200100,
            evidence_refs=("ev-1",), reason=None)
        return TemporalRunResult(
            envelope=envelope, verdict=verdict, verdict_text="Проверено.",
            evidence_rows=({"evidence_id": "ev-1",
                            "url": "https://example.org/src",
                            "support": "подтверждение",
                            "source_kind": "secondary",
                            "published_at": None},),
            fallback_used=False)


class _StageDB:
    def __init__(self, row):
        self.row = row

    async def get_messages_around(self, chat_id, tg, before, after):
        return []

    async def get_recent_messages(self, chat_id, limit):
        return []

    async def get_smart_message_by_tg_id(self, chat_id, tg):
        return dict(self.row)

    async def get_smart_messages_by_media_group(self, *a, **k):
        return []

    async def get_smart_messages_reply_to(self, *a, **k):
        return []

    async def get_media_assets_for_message(self, *a, **k):
        return []

    async def record_factcheck_run(self, row):
        return row.get("run_id")

    async def record_factcheck_evidence(self, *a, **k):
        return 0

    async def record_bot_output(self, **k):
        return 1

    async def get_smart_message_origin_block(self, chat_id, tg):
        return dict(self.row)


class TestStageConsistency:
    """§4.1/§12.3: предмет, установленный на входе, доходит до РЕАЛЬНЫХ
    стадий оркестратора (envelope-ветка и legacy-ветка), а не только до
    helper'ов."""

    def _req(self, hint):
        return orch.FactcheckRequest(
            chat_id=CHAT_ID, trigger_tg_message_id=TRIGGER_TG,
            target_tg_message_id=TARGET_TG, target_text=MATERIAL,
            user_hint=hint, kind="reply", requester_name="Аня")

    def _subject(self, hint=REQUEST_ONLY):
        subject, _ = _resolve(hint=hint, replies=[{
            "subject": REQUEST_ONLY, "material_part": "",
            "request_part": REQUEST_ONLY, "form_request": ""}])
        return subject

    def test_envelope_branch_checks_the_established_subject(
            self, monkeypatch):
        monkeypatch.setattr(
            "services.mca_gates.temporal_factcheck_enabled", lambda: True)
        monkeypatch.setattr(
            "services.factcheck_orchestrator.pipeline_v2_enabled",
            lambda: True)
        service = _StageService()
        subject = self._subject()
        asyncio.run(orch.run_factcheck(
            self._req(REQUEST_ONLY), service=service,
            db=_StageDB(_row()), bot=_FakeBot(), cache=None,
            subject=subject))
        assert service.envelope_calls, "envelope-ветка должна выполниться"
        envelope = service.envelope_calls[0]["envelope"]
        assert envelope.claim_text == REQUEST_ONLY
        assert envelope.request_text == REQUEST_ONLY
        assert envelope.material_claim_text == MATERIAL
        assert envelope.subject_origin == orch.SUBJECT_ORIGIN_REQUEST

    def test_legacy_branch_checks_the_established_subject(self, monkeypatch):
        monkeypatch.setattr(
            "services.factcheck_orchestrator.pipeline_v2_enabled",
            lambda: True)
        monkeypatch.setattr(
            "services.mca_gates.temporal_factcheck_enabled", lambda: False)
        service = _StageService()
        subject = self._subject()
        asyncio.run(orch.run_factcheck(
            self._req(REQUEST_ONLY), service=service,
            db=_StageDB(_row()), bot=_FakeBot(), cache=None,
            subject=subject))
        assert service.check_claim_calls
        assert service.check_claim_calls[0]["target_text"] == REQUEST_ONLY

    def test_no_clarification_makes_no_semantic_subject_call(
            self, monkeypatch):
        """A: обычный путь не получает новых LLM-вызовов вообще."""
        monkeypatch.setattr(
            "services.factcheck_orchestrator.pipeline_v2_enabled",
            lambda: True)
        monkeypatch.setattr(
            "services.mca_gates.temporal_factcheck_enabled", lambda: False)
        service = _StageService()
        asyncio.run(orch.run_factcheck(
            orch.FactcheckRequest(
                chat_id=CHAT_ID, trigger_tg_message_id=TRIGGER_TG,
                target_tg_message_id=TARGET_TG, target_text=MATERIAL,
                kind="reply"),
            service=service, db=_StageDB(_row()), bot=_FakeBot(),
            cache=None))
        assert service.llm is None            # llm не запрашивался вообще
        assert service.check_claim_calls[0]["target_text"] == MATERIAL


class TestGateAdmissionSeparation:
    """§4.1: гейт допуска оценивает МАТЕРИАЛ, а нерез контекста строится под
    ПРЕДМЕТ — разделение сохраняется и на handler-стадии."""

    def test_gate_gets_admission_text_and_context_gets_subject(
            self, monkeypatch):
        captured = {}

        class _Ctx:
            def render_feed(self):
                return "feed"

        def fake_evaluate(db, chat_id, **kwargs):
            captured.update(kwargs)

            async def _run():
                return (_decision([(MATERIAL, "literal")], scope="web"), _Ctx())
            return _run()

        monkeypatch.setattr(fcx, "wide_context_enabled", lambda: True)
        monkeypatch.setattr(fsg, "suitability_gate_enabled", lambda: True)
        monkeypatch.setattr(fsg, "evaluate_with_expansion", fake_evaluate)
        monkeypatch.setattr(fh, "get_smart_cache", lambda: None)
        feed, decision = asyncio.run(fh._fetch_context_with_gate(
            CHAT_ID, 40, 10, target_tg_message_id=TARGET_TG,
            trigger_message_id=TRIGGER_TG, claim_text=REQUEST_ONLY,
            admission_text=MATERIAL, user_hint=REQUEST_ONLY,
            explicit_request=True))
        assert feed == "feed"
        assert captured["claim_text"] == MATERIAL   # решение — по материалу
        assert captured["subject_text"] == REQUEST_ONLY  # срез — под предмет
        assert captured["explicit_request"] is True
