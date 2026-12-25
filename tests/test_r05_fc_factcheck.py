"""R05-FC — регрессия фактчека (FC-01..FC-05).

Фиксированные, полностью офлайн-проверки поведения существующих стадий
(планировщик → retrieval → merge → renderer/доставка). Внешние границы
(поиск, сеть, LLM, Telegram) заменяются управляемыми двойниками; проверяемые
функции продукта остаются настоящими.

Дата фикстуры Интерфакса — 16.12.2026; текущий ход дела в фикстуре не
подменяется «сегодняшним» состоянием.
"""
from __future__ import annotations

import asyncio
import dataclasses
import html as html_lib
import json
import re
import types

import pytest

from config.settings import settings
from services import factcheck_orchestrator as orch
from services import factcheck_planner as fsp
from services import factcheck_renderer as fr
from services import factcheck_service as fsvc
from services import factcheck_suitability as fsg
from services import search_aggregator as sa
from services import temporal_factcheck as tf
from services import safe_fetch
from services import mca_gates
from services.smartmodule_concurrency import ChatConcurrencyPool

CHAT = -100777
TARGET_TG = 7700
TRIGGER_TG = 7701


@pytest.fixture(autouse=True)
def _r05_planner_enabled(monkeypatch):
    """Изоляция от порядка тестов: этот контракт проверяет стадии, а не
    рубильник planner'а (его состояние могут менять соседние файлы)."""
    monkeypatch.setattr(fsp, "planner_enabled", lambda: True)

KAMCHATKA_POST = (
    "😡 На Камчатке присяжные оправдали мать, заморившую девочку голодом\n\n"
    "44-летняя приемная мать почти год намеренно лишала еды 5-летнего "
    "ребенка с врожденным заболеванием легких и игнорировала рекомендации "
    "врачей.\n\n"
    "Присяжные три месяца изучали материалы дела об убийстве с особой "
    "жестокостью и решили, что преступления не было.\n\n"
    "Женщину оправдали. Нет слов.\n\n"
    "⚪ W — значит White."
)

# Публичное содержание эталонной статьи Интерфакса (16.12.2026).
INTERFAX_URL = ("https://www.interfax-russia.ru/far-east/news/"
                "prisyazhnye-na-kamchatke-opravdali-opekuna-po-delu-o-gibeli-"
                "ot-istoshcheniya-pyatiletney-podopechnoy")
INTERFAX_ARTICLE = (
    "ПЕТРОПАВЛОВСК-КАМЧАТСКИЙ, 16 декабря. /ТАСС/. Присяжные заседатели "
    "на Камчатке оправдали 44-летнюю женщину, исполнявшую обязанности "
    "опекуна пятилетней девочки, по делу о ее смерти от истощения. "
    "Об этом сообщила объединенная пресс-служба судов Камчатского края.\n\n"
    "По версии следствия и прокуратуры, с марта 2024 года по январь 2025 "
    "года женщина систематически недокармливала подопечную, намеренно "
    "лишала ее еды и не соблюдала рекомендации врачей. У девочки было "
    "врожденное заболевание; по данным медиков, у нее также развилось "
    "воспаление легких. Опекуну предъявили обвинение по пунктам «в», «д» "
    "части 2 статьи 105 УК РФ (убийство с особой жестокостью) и статье 156 "
    "УК РФ (неисполнение обязанностей по воспитанию несовершеннолетнего).\n\n"
    "Процесс длился три месяца. Присяжные пришли к выводу о "
    "«неустановлении события преступлений». Как пояснила пресс-служба "
    "судов, это означает, что присяжные не установили самого факта "
    "преступления, а не только личную виновность подсудимой.\n\n"
    "Приговор на момент публикации не вступил в законную силу. В "
    "прокуратуре сообщили, что намерены обжаловать оправдательный "
    "приговор в течение установленного срока; о подаче жалобы не "
    "сообщалось."
)


# ── Двойники внешних границ ─────────────────────────────────────────────────

def _decision(claim: str, *, hint: str | None = None):
    return fsg.evaluate_suitability(
        claim, hint, None, explicit_request=True,
        target_ref={"chat_id": CHAT, "target_tg_message_id": TARGET_TG,
                    "trigger_tg_message_id": TRIGGER_TG})


def _presentation(text="Текст проверки.", links=(), notice=""):
    return orch.FactcheckPresentation(
        text=text, links=tuple(links), reply_to_message_id=TARGET_TG,
        parse_mode=None, notice=notice)


def _checked(text="Текст проверки.", *, factual="supported", refs=(),
             links=(), parts=(), reason_code=None, execution_status="complete",
             execution_cause="", claims=()):
    return orch.CheckedVerdict(
        verdict_text=text, route="envelope_temporal",
        factual_verdict=factual, temporal_status="current",
        evaluated_period={"from": 100, "to": 200, "precision": "day"},
        evidence=orch.EvidenceMap(refs=tuple(refs),
                                  allowlist=tuple(r.evidence_id for r in refs)),
        reason_code=reason_code, as_of=1760900000,
        parts=tuple(parts), claims=tuple(claims),
        execution_status=execution_status,
        execution_cause=execution_cause)


def _ref(eid="ev-1", url="https://example.org/a", support="подтверждение"):
    return orch.EvidenceRef(eid, url, support)


def _pack(title, snippet, url, *, date=None):
    lines = [title, snippet]
    if date:
        lines.append(f"дата публикации: {date}")
    lines.append(url)
    return "\n".join(lines)


class PackAgg:
    def __init__(self, routes=(), default="", *, sequence=None,
                 fail_reason=None):
        self.routes = tuple(routes)
        self.default = default
        self.sequence = list(sequence) if sequence is not None else None
        self.fail_reason = fail_reason
        self.calls: list[str] = []

    async def search_relevant(self, query, max_symbols=None,
                              relevance_terms=None, timeout_budget=None,
                              trace=None):
        self.calls.append(str(query))
        low = str(query).lower()
        if self.sequence is not None:
            if not self.sequence:
                raise sa.AllSearchEnginesFailedException(
                    "fake", reason="empty_results")
            return self.sequence.pop(0)
        if self.fail_reason:
            raise sa.AllSearchEnginesFailedException(
                "fake", reason=self.fail_reason)
        for needle, block in self.routes:
            if needle in low:
                return block
        return self.default


class CaptureBot:
    id = 861000000

    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append({"chat_id": chat_id, "text": text, **kw})
        return types.SimpleNamespace(message_id=len(self.sent))

    async def send_chat_action(self, chat_id, action, **kw):
        return True


class FakeDb:
    def __init__(self, rows=(), window=None, *, groups=None):
        self.rows = {int(r["tg_message_id"]): r for r in rows}
        self.groups = {str(k): list(v) for k, v in (groups or {}).items()}
        self.window = list(window or [])
        self.runs = []
        self.outputs = []
        self.evidence = []
        self.stages = []

    async def get_smart_message_by_tg_id(self, chat_id, tg):
        return self.rows.get(int(tg))

    async def get_smart_messages_by_media_group(self, chat_id, mgid):
        return list(self.groups.get(str(mgid), []))

    async def get_smart_messages_reply_to(self, chat_id, reply_to_id, *,
                                          media_only=False, limit=10):
        return []

    async def get_smart_message_origin_block(self, chat_id, tg):
        row = self.rows.get(int(tg))
        return dict(row) if row else None

    async def get_messages_around(self, chat_id, target, before, after):
        return list(self.window)

    async def get_recent_messages(self, chat_id, limit):
        return list(self.window[-int(limit):]) if limit else []

    async def record_factcheck_run(self, row):
        self.runs.append(dict(row))
        return row.get("run_id")

    async def record_factcheck_evidence(self, *args, **kwargs):
        if args:
            rows = args[-1]
            if isinstance(rows, (list, tuple)):
                self.evidence.extend(rows)
        rows = kwargs.get("rows")
        if isinstance(rows, (list, tuple)):
            self.evidence.extend(rows)

    async def record_factcheck_output(self, *a, **kw):
        self.outputs.append(kw)

    async def record_bot_output(self, **kwargs):
        self.outputs.append(dict(kwargs))
        return len(self.outputs)

    async def append_factcheck_run_stage(self, **kwargs):
        self.stages.append(dict(kwargs))
        return True


class FakeCache:
    async def get(self, key):
        return None

    async def set(self, key, value):
        return None

    async def get_update_marker(self, key, *, ttl_seconds):
        return None

    async def set_update_marker(self, key, payload, *, ttl_seconds):
        return None

    def build_key(self, slug, raw):
        return f"{slug}:{raw}"


class _NullCtx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _StageService:
    """LLM-граница: готовый вердикт/текст; retrieval остаётся реальным."""

    def __init__(self, aggregator, *, writer_text="", verdict=None,
                 model_parts=(), uncertainty=None, reason=None):
        self.aggregator = aggregator
        self.writer_text = writer_text
        self.verdict = verdict
        self.model_parts = model_parts
        self.uncertainty = dict(uncertainty or {})
        self.reason = reason
        self.calls = []
        self.merged = None

    async def check_claim(self, text, user_hint=None, forward_source=None,
                          chat_id=None, chat_context=None,
                          search_results=None):
        self.calls.append({"text": text, "search_results": search_results})
        return self.verdict or self.writer_text

    async def check_claim_envelope(self, envelope, *, chat_context=None,
                                   retrieval=None, **kwargs):
        self.calls.append({"envelope": envelope, "retrieval": retrieval})
        parts = self.model_parts
        if callable(parts):
            parts = parts(retrieval)
        model = tf.TemporalVerdict(
            factual_verdict=self.verdict or "insufficient_evidence",
            temporal_status="unknown", evaluated_period={},
            assessment_mode="data_only", as_of=0,
            uncertainty=dict(self.uncertainty),
            parts=tuple(parts or ()), reason=self.reason)
        self.merged = fsvc.merge_claim_coverage(
            model, tuple(getattr(retrieval, "claims", ()) or ()), ())
        return tf.TemporalRunResult(
            envelope=envelope, verdict=self.merged,
            verdict_text=self.writer_text or "Вывод по проверенным данным.",
            evidence_rows=(), fallback_used=False)


def _off_limits(**overrides):
    base = fsp.FactcheckLimits(
        budgets_enabled=False, budget_source="chat", budget_known=True,
        base_seconds=None, max_seconds=None, refine_calls=None,
        total_queries=None, search_text_chars=None,
        primary_fetches=None, excerpt_chars=None)
    return dataclasses.replace(base, **overrides)


def _plan(claim, **kwargs):
    return fsp.build_retrieval_plan(_decision(claim), claim_text=claim,
                                    **kwargs)


def _units(claim, **kwargs):
    return fsp.build_claim_units([], claim, **kwargs)


def _row_tg(tg, *, text=None, caption=None, media_type="text", mgid=None,
            author="Игорь", uid=1, fwd=None, origin_name=None):
    return {
        "chat_id": CHAT, "tg_message_id": tg, "text": text,
        "caption": caption, "media_type": media_type,
        "media_group_id": mgid, "reply_to_id": None,
        "forward_source": fwd, "origin_display_name": origin_name,
        "origin_type": "channel" if fwd else None,
        "origin_sender_user_id": None, "origin_chat_id": None,
        "origin_message_id": None, "user_id": uid, "author_name": author,
    }


def _env_for(claim, *, target_tg=TARGET_TG):
    return tf.TemporalClaimEnvelope(
        claim_id="c1", chat_id=CHAT, target_tg_message_id=target_tg,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=TRIGGER_TG, claim_text=claim, claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1795851866)


async def _no_page(url, max_bytes=None, timeout=None):
    raise RuntimeError(f"network disabled: {url}")


def _page_map_async(pages):
    async def fetch(url, max_bytes=None, timeout=None):
        if url not in pages:
            raise RuntimeError(f"no page for {url}")
        value = pages[url]
        if isinstance(value, Exception):
            raise value
        return value
    return fetch


def _run_orch(monkeypatch, *, claim, aggregator, temporal=True,
              writer_text="Проверено по источникам.", model_parts=(),
              factual_verdict="supported", uncertainty=None, pages=None,
              rows=None, target_tg=TARGET_TG, db=None, capture_bot=None,
              real_envelope=False, reason=None):
    """Настоящий `run_factcheck` с двойниками внешних границ: LLM-вердикт,
    поиск, сеть, Telegram. Резолвер, гейт, план, retrieval, merge, renderer
    и доставка — реальные."""
    pool = ChatConcurrencyPool()
    monkeypatch.setattr(orch, "get_smartmodule_concurrency_pool", lambda: pool)
    monkeypatch.setattr(orch, "typing_active", lambda bot, chat: _NullCtx())
    monkeypatch.setattr(orch, "smartmodule_wait_seconds", lambda: 2)
    monkeypatch.setattr(mca_gates, "temporal_factcheck_enabled",
                        lambda: bool(temporal))
    async def off_limits(chat_id=None):
        return _off_limits(primary_fetches=None)
    monkeypatch.setattr(fsp, "resolve_factcheck_limits", off_limits)

    async def fake_fetch(self, url, **kwargs):
        return await _page_map_async(pages or {})(url)
    monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", fake_fetch)
    db = db if db is not None else FakeDb(
        rows or [_row_tg(target_tg, text=claim)])
    if temporal and not real_envelope:
        async def fake_build(db_, ref, **kwargs):
            return _env_for(claim, target_tg=target_tg), None
        monkeypatch.setattr(tf, "build_envelope", fake_build)
    bot = capture_bot or CaptureBot()
    cache = FakeCache()
    service = _StageService(
        aggregator, writer_text=writer_text,
        verdict=(factual_verdict if temporal else None),
        model_parts=model_parts, uncertainty=uncertainty, reason=reason)
    req = orch.FactcheckRequest(
        chat_id=CHAT, trigger_tg_message_id=TRIGGER_TG,
        target_tg_message_id=target_tg, target_text=claim, kind="reply")
    outcome = asyncio.run(orch.run_factcheck(
        req, service=service, db=db, bot=bot, cache=cache))
    return types.SimpleNamespace(
        outcome=outcome, bot=bot, db=db, service=service, cache=cache,
        text="\n\n".join(m["text"] for m in bot.sent),
        visible="\n\n".join(fr.visible_text(m["text"])
                            for m in bot.sent))


# ── FC-01/FC-04/FC-02: renderer contract ────────────────────────────────────

class TestR05Renderer:

    def test_no_generic_insufficient_headline_all_formats(self):
        v = _checked("Проверка показала: часть сведений не подтверждена.",
                     factual="insufficient_evidence")
        html = fr.render_factcheck(_presentation(), v)
        plain = fr.render_plain(_presentation(), v)
        generic = "Недостаточно данных для проверки"
        assert generic not in html.text
        assert generic not in fr.visible_text(html.text)
        assert generic not in plain.text
        # внутренняя диагностика сохраняется
        assert fr.headline_code(v) == "verdict:insufficient_evidence"

    def test_technical_failure_still_names_failure(self):
        v = _checked("Поиск не ответил.", factual="insufficient_evidence",
                     reason_code="provider_unavailable",
                     execution_status="technical_unverified",
                     execution_cause="provider_error")
        out = fr.visible_text(fr.render_factcheck(_presentation(), v).text)
        assert "поиск недоступен" in out.lower() or "не завершена" in out.lower()
        assert "Недостаточно данных для проверки" not in out

    def test_part_bindings_keep_same_prefix_different_numbers(self):
        prefix = ("Очень длинное начало утверждения, которое совпадает у "
                  "двух разных тезисов подряд и содержит достаточно слов, "
                  "чтобы старый срез в сто символов считал их одинаковыми, "
                  "но далее идут разные числа: ")
        parts = (
            {"part_id": "p1", "text": prefix + "доля выросла на 12 процентов",
             "factual_verdict": "supported", "evidence_refs": ["ev-1"]},
            {"part_id": "p2", "text": prefix + "доля выросла на 15 процентов",
             "factual_verdict": "refuted", "evidence_refs": []},
        )
        v = _checked("Вывод.", factual="mixed",
                     refs=(_ref("ev-1"),), parts=parts)
        html = fr.render_factcheck(_presentation(text=""), v)
        plain = fr.render_plain(_presentation(text=""), v)
        assert "12 процентов" in html.text and "15 процентов" in html.text
        assert "12 процентов" in plain.text and "15 процентов" in plain.text

    def test_source_link_beside_claim_and_sources_list_only_when_useful(self):
        parts = ({"part_id": "p1", "text": "Присяжные оправдали женщину.",
                  "factual_verdict": "supported",
                  "evidence_refs": ["ev-1"]},)
        v = _checked("Вывод.", factual="supported",
                     refs=(_ref("ev-1", "https://www.interfax.ru/a"),),
                     parts=parts)
        html = fr.render_factcheck(_presentation(text=""), v).text
        part_line = next(line for line in html.splitlines()
                         if "Присяжные оправдали женщину" in line)
        assert "https://www.interfax.ru/a" in part_line
        # все ссылки уже привязаны к тезису — отдельного списка нет
        assert "Источники:\n" not in html
        plain = fr.render_plain(_presentation(text=""), v).text
        assert "https://www.interfax.ru/a" in plain

    def test_media_caveat_repeated_once_across_parts(self):
        parts = (
            {"part_id": "p1", "text": "На фото расписание.",
             "factual_verdict": "insufficient_evidence", "evidence_refs": [],
             "unverified_media": True, "media_note": "фото не прочитано"},
            {"part_id": "p2", "text": "На фото номер поезда.",
             "factual_verdict": "insufficient_evidence", "evidence_refs": [],
             "unverified_media": True, "media_note": "фото не прочитано"},
        )
        v = _checked("", factual="insufficient_evidence", parts=parts)
        text = fr.visible_text(
            fr.render_factcheck(_presentation(text=""), v).text)
        assert text.count("фото не прочитано") <= 1


# ── FC-02: извлечение утверждений и медиа ───────────────────────────────────

class TestR05Extraction:

    def test_boundaries_heading_paragraphs_and_non_claim_wrappers(self):
        units = _units(KAMCHATKA_POST)
        texts = [u.text for u in units]
        joined = " ".join(texts).lower()
        # заголовок не склеен с первым абзацем
        assert any("оправдали мать" in t.lower() for t in texts)
        assert any("44-летн" in t.lower() for t in texts)
        assert not any("оправдали мать" in t.lower()
                       and "44-летн" in t.lower() for t in texts)
        # эмоция, подпись канала — не тезисы
        assert not any("white" in t.lower() for t in texts)
        assert not any("😡" in t for t in texts)
        assert "white" not in joined
        # реакция/подпись не идут в запросы
        plan = _plan(KAMCHATKA_POST)
        q = " ".join(query.text for query in plan.queries).lower()
        assert "white" not in q and "😡" not in q

    def test_acquittal_deduplicated_accusation_stays_separate(self):
        units = _units(KAMCHATKA_POST)
        acquittal = [u for u in units if "оправд" in u.text.lower()]
        assert len(acquittal) == 1
        assert any(("лишала" in u.text.lower() or "убийств" in u.text.lower())
                   for u in units)
        # исходные фрагменты сохранены при слиянии
        fragments = " ".join(
            frag for u in units for frag in getattr(u, "source_fragments", ()))
        assert "Женщину оправдали" in fragments or \
            "Женщину оправдали" in acquittal[0].text

    def test_relations_keep_modality_negation_date_subject(self):
        claim = ("44-летнюю приемную мать обвиняли в том, что она с марта "
                 "2024 года по январь 2025 года намеренно лишала еды "
                 "5-летнего ребенка с врожденным заболеванием легких и не "
                 "соблюдала рекомендации врачей; вину она не признала.")
        units = _units(claim)
        texts = [u.text.lower() for u in units]
        assert any("44-летн" in t for t in texts)
        assert any("врожденн" in t for t in texts)
        assert any("лишала" in t or "недокармл" in t for t in texts)
        assert any("рекомендац" in t for t in texts)
        assert any("март" in t and "2024" in t for t in texts)
        joined = " ".join(texts)
        assert "обвинял" in joined
        assert "не" in joined
        # отрицание сохранено в соответствующей части
        assert any(u.negation for u in units)

    def test_semantic_dedupe_preserves_negation_subject_modality_date(self):
        for text in (
                "Присяжные оправдали женщину. Присяжные не оправдали женщину.",
                "Женщина лишала ребенка еды. Женщина не лишала ребенка еды.",
                "Суд признал компанию виновной. Суд не признал компанию "
                "виновной."):
            units = _units(text)
            assert len(units) == 2, (text, [u.text for u in units])
            joined = " ".join(u.text.lower() for u in units)
            assert " не " in joined
        # одинаковый смысл объединяется, исходные фрагменты сохраняются
        dup = _units("Присяжные оправдали женщину. Женщину оправдали.")
        assert len(dup) == 1
        assert len(dup[0].source_fragments) >= 2
        # разные числа/даты и модальность не склеиваются
        dates = _units("Суд установил факт 10 мая 2024 года. Суд мог "
                       "установить факт 10 мая 2025 года.")
        assert len(dates) == 2
        # разные субъекты/объекты и лексическая полярность не склеиваются
        for text in (
                "Иванов оправдал компанию. Петров оправдал компанию.",
                "Суд оправдал инженера. Суд оправдал врача.",
                "Женщина оправдала мужчину. Женщина оправдала женщину.",
                "Суд признал компанию виновной. Суд признал компанию "
                "невиновной."):
            units = _units(text)
            assert len(units) == 2, (text, [u.text for u in units])
            assert all(len(u.source_fragments) == 1 for u in units)
        # смысловое уточнение без смены субъекта/объекта — дубль
        full = _units("Суд признал компанию виновной. Суд признал "
                      "компанию виновной полностью.")
        assert len(full) == 1 and len(full[0].source_fragments) == 2

    def test_heading_paragraph_dedupe_checks_subjects_objects_polarity(self):
        """Заголовок + абзац не обходят проверку субъекта/объекта/полярности."""
        for text, first, second in (
                ("Иванов оправдал компанию.\n\nПетров оправдал компанию.",
                 "Иванов", "Петров"),
                ("Суд оправдал инженера.\n\nСуд оправдал врача.",
                 "инженера", "врача"),
                ("Женщина оправдала мужчину.\n\nЖенщина оправдала женщину.",
                 "мужчину", "женщину"),
                ("Суд признал компанию виновной.\n\nСуд признал компанию "
                 "невиновной.", "виновной", "невиновной")):
            units = _units(text)
            assert len(units) == 2, (text, [u.text for u in units])
            assert all(len(u.source_fragments) == 1 for u in units)
            joined = " ".join(u.text for u in units).lower()
            assert first.lower() in joined and second.lower() in joined
        # короткий бессубъектный финал не обходит объект: разные роли/
        # объекты/субъекты не склеиваются, даже если подлежащее опущено
        for text, first, second in (
                ("Суд оправдал инженера.\n\nОправдали врача.",
                 "инженера", "врача"),
                ("Суд оправдал инженера.\n\nВрача оправдали.",
                 "инженера", "врача"),
                ("Женщина оправдала мужчину.\n\nЖенщину оправдали.",
                 "мужчину", "женщину"),
                ("Женщина оправдала мужчину.\n\nОправдали женщину.",
                 "мужчину", "женщину"),
                ("Иванов оправдал компанию.\n\nПетрова оправдали.",
                 "компанию", "Петрова"),
                ("Суд оправдал инженера.\n\nОправдали женщину.",
                 "инженера", "женщину"),
                ("Суд оправдал компанию.\n\nОправдали женщину.",
                 "компанию", "женщину"),
                ("Суд оправдал Иванова.\n\nОправдали женщину.",
                 "Иванова", "женщину"),
                ("Суд оправдал Петрова.\n\nОправдали женщину.",
                 "Петрова", "женщину"),
                ("Суд оправдал брата.\n\nОправдали женщину.",
                 "брата", "женщину"),
                ("Суд оправдал отца.\n\nОправдали женщину.",
                 "отца", "женщину"),
                ("Суд оправдал банк.\n\nОправдали мужчину.",
                 "банк", "мужчину"),
                ("Суд оправдал завод.\n\nОправдали мужчину.",
                 "завод", "мужчину"),
                ("Суд оправдал фирму.\n\nОправдали мужчину.",
                 "фирму", "мужчину"),
                ("Суд оправдал газету.\n\nОправдали мужчину.",
                 "газету", "мужчину"),
                ("Суд оправдал мужчину.\n\nОправдали гражданку.",
                 "мужчину", "гражданку"),
                ("Суд оправдал гражданку.\n\nОправдали мужчину.",
                 "гражданку", "мужчину"),
                ("Женщина оправдала мужчину.\n\nГражданку оправдали.",
                 "мужчину", "гражданку"),
                ("Суд оправдал инженера.\n\nОправдали мужчину.",
                 "инженера", "мужчину"),
                ("Суд оправдал Братова.\n\nОправдали мужчину.",
                 "Братова", "мужчину"),
                ("Суд оправдал материалы.\n\nОправдали женщину.",
                 "материалы", "женщину"),
                ("Суд оправдал гражданина.\n\nСуд оправдал гражданку.",
                 "гражданина", "гражданку"),
                ("Суд оправдал гражданина.\n\nОправдали гражданку.",
                 "гражданина", "гражданку"),
                ("Суд оправдал гражданку.\n\nСуд оправдал гражданина.",
                 "гражданку", "гражданина"),
                ("Гражданина оправдали.\n\nГражданку оправдали.",
                 "Гражданина", "Гражданку"),
                ("Суд признал гражданина виновным.\n\nСуд признал "
                 "гражданку виновной.", "гражданина", "гражданку"),
                ("Суд оправдал материалы.\n\nСуд оправдал материю.",
                 "материалы", "материю"),
                ("Суд оправдал материалы.\n\nОправдали материю.",
                 "материалы", "материю"),
                ("Суд оправдал Иванова.\n\nСуд оправдал Ивановича.",
                 "Иванова", "Ивановича"),
                ("Суд признал компанию виновной.\n\nСуд признал компанию "
                 "виновным.", "виновной", "виновным")):
            units = _units(text)
            assert len(units) == 2, (text, [u.text for u in units])
            assert all(len(u.source_fragments) == 1 for u in units)
            joined = " ".join(u.text for u in units).lower()
            assert first.lower() in joined and second.lower() in joined
        # одинаковый по смыслу заголовок + пересказ (в т.ч. generic-роль)
        # объединяются, источники обоих фрагментов сохранены
        same = _units("Присяжные на Камчатке оправдали мать.\n\n"
                      "Женщину оправдали.")
        assert len(same) == 1 and len(same[0].source_fragments) >= 2
        for text in (
                "Суд оправдал инженера.\n\nОправдали инженера.",
                "Суд оправдал банк.\n\nОправдали банк.",
                "Суд оправдал материалы.\n\nОправдали материалы.",
                "Суд оправдал Иванова.\n\nОправдали Иванова.",
                "Суд оправдал Иванова.\n\nИванова оправдали.",
                "Суд оправдал Братова.\n\nОправдали Братова.",
                "Суд оправдал мать.\n\nОправдали женщину.",
                "Суд оправдал брата.\n\nОправдали мужчину.",
                "Суд оправдал сестру.\n\nОправдали женщину.",
                "Суд оправдал гражданина.\n\nОправдали мужчину.",
                "Суд оправдал гражданку.\n\nОправдали женщину."):
            same_obj = _units(text)
            assert len(same_obj) == 1, (text, [u.text for u in same_obj])
            assert len(same_obj[0].source_fragments) == 2
        kam = _units(KAMCHATKA_POST)
        acquittal = [u for u in kam if "оправд" in u.text.lower()]
        assert len(acquittal) == 1
        assert len(acquittal[0].source_fragments) >= 2
        assert any("Женщину оправдали" in f
                   for f in acquittal[0].source_fragments)

    def test_explicit_signature_question_includes_signature(self):
        units = _units(KAMCHATKA_POST,
                       request_text="Кто автор подписи канала?")
        assert any("white" in u.text.lower() for u in units)

    def test_media_caption_is_available_and_not_unverified(self):
        caption = "Присяжные оправдали женщину."
        ocr = "Текст с изображения 1 (OCR, не слова автора):\nНа фото документ."
        publication = types.SimpleNamespace(
            media=types.SimpleNamespace(
                image_unchecked=True, vision_failed=False,
                image_not_analyzed=False, truncated=False,
                element_segments=((1, "ocr_block", ocr),),
                caption=caption),
            media_unchecked=False, album_incomplete=False)
        segments = orch._media_segments(publication)
        assert caption not in segments
        assert any("На фото документ" in s for s in segments)
        claim = caption + "\n\n" + ocr
        units = fsp.build_claim_units(
            [], claim, media_unverified=True, media_segments=segments)
        caption_units = [u for u in units if "оправдали" in u.text.lower()]
        ocr_units = [u for u in units if "документ" in u.text.lower()]
        assert caption_units and all(not u.unverified_media
                                     for u in caption_units)
        assert ocr_units and all(u.unverified_media for u in ocr_units)

    @pytest.mark.parametrize("flag", [
        "media_unchecked", "image_unchecked", "vision_failed",
        "truncated", "album_incomplete",
    ])
    def test_unified_media_unverified_covers_terminal_flags(self, flag):
        media = types.SimpleNamespace(
            image_unchecked=False, vision_failed=False,
            image_not_analyzed=False, truncated=False)
        publication = types.SimpleNamespace(
            media=media, media_unchecked=False, album_incomplete=False)
        if flag == "media_unchecked":
            publication.media_unchecked = True
        elif flag == "album_incomplete":
            publication.album_incomplete = True
        else:
            setattr(media, flag, True)
        assert orch._media_unverified(publication) is True
        clean = types.SimpleNamespace(
            media=types.SimpleNamespace(
                image_unchecked=False, vision_failed=False,
                image_not_analyzed=False, truncated=False),
            media_unchecked=False, album_incomplete=False)
        assert orch._media_unverified(clean) is False

    def test_pending_media_is_not_terminal_unverified(self):
        publication = types.SimpleNamespace(
            media=types.SimpleNamespace(
                image_unchecked=False, vision_failed=False,
                image_not_analyzed=True, truncated=False),
            media_unchecked=False, album_incomplete=False,
            media_ambiguous=False, has_image=True)
        assert orch._media_unverified(publication) is False
        from handlers import factcheck as fh
        assert fh._media_still_reading(publication) is True
        assert fh._empty_content_phrase(publication) in \
            __import__("services.smartmodule_phrases",
                       fromlist=["x"]).FACTCHECK_IMAGE_PENDING_PHRASES


# ── FC-03: поиск и доказательства ──────────────────────────────────────────

class TestR05Retrieval:

    def test_planner_queries_are_claim_derived_not_verdict_hardcoded(self):
        plan = _plan(KAMCHATKA_POST)
        assert plan is not None
        joined = " ".join(q.text for q in plan.queries).lower()
        for needle in ("камчат", "44", "оправд", "присяж", "лишал"):
            assert needle in joined, (needle, joined)
        # Verdict-specific judicial words не инжектируются из шаблона
        for forbidden in ("прокур", "пресс-служб", "квалификац",
                          "основание оправдания", "статья ук",
                          "суд присяжные оправдали"):
            assert forbidden not in joined, (forbidden, joined)
        # бюджет не расширяется безусловно (max(len(units), _MAX_QUERIES))
        assert len(plan.queries) <= max(len(plan.claims), fsp._MAX_QUERIES)

    def test_independent_legal_topics_get_no_injected_verdict_queries(self):
        cases = (
            ("Суд оштрафовал компанию «Ромашка» на 500 тысяч рублей за "
             "сброс отходов.",
             ("присяжн", "оправд", "прокур", "прокуратур", "квалификац",
              "пресс-служб", "основание")),
            ("Суд оправдал инженера Иванова по делу о пожаре на складе.",
             ("присяжн", "прокур", "прокуратур", "квалификац",
              "пресс-служб", "основание оправдания")),
        )
        for claim, forbidden_terms in cases:
            plan = _plan(claim)
            assert plan is not None and plan.queries
            joined = " ".join(q.text.lower() for q in plan.queries)
            for word in forbidden_terms:
                assert word not in joined, (claim, word, joined)
            assert len(plan.queries) <= max(len(plan.claims),
                                             fsp._MAX_QUERIES)

    def test_long_period_queries_are_clean_and_do_not_leak_year(self):
        claim = (
            "44-летнюю приемную мать обвиняли в том, что она с марта 2024 "
            "года по январь 2025 года намеренно лишала еды 5-летнего "
            "ребенка с врожденным заболеванием легких и не соблюдала "
            "рекомендации врачей; вину она не признала.")
        plan = _plan(claim)
        assert plan is not None
        joined = " ".join(q.text for q in plan.queries).lower()
        for garbage in ("али ", "али,", "ная мать", "али материалы"):
            assert garbage not in joined, (garbage, joined)
        assert "с марта 2024 года по январь 2025 года" in joined
        second = next(c for c in plan.claims if "вину" in c.text.lower())
        assert second.timeframe == ""
        second_queries = [q.text for q in plan.queries
                          if q.claim_id == second.claim_id]
        assert all("2024" not in q for q in second_queries)

    def test_contradiction_requires_symmetric_strong_binding(self):
        unit = fsp.ClaimUnit(
            claim_id="c1",
            text="В Москве 10 мая открыли станцию метро.",
            entities=("Москве", "мая"))
        run = fsp._ClaimRun(unit)
        weak = orch.EvidenceRef(
            "ev-1", "https://example.org/other", "В Москве открыли другое "
            "событие", source_kind="secondary")
        run.bound["x"] = (weak, sa.EVIDENCE_ROLE_CONTRADICTS, "")
        assert fsp._claim_settled(run) is False

    def test_topic_difference_does_not_refute_or_settle(self):
        claim = "Женщину оправдали по делу о смерти ребенка."
        plan = _plan(claim)
        agg = PackAgg(default=_pack(
            "В другом регионе женщину оправдали по делу о краже",
            "Другой человек и другая статья.", "https://other.example/1"))
        outcome = asyncio.run(fsp.run_retrieval(
            plan, aggregator=agg, limits=_off_limits()))
        cov = outcome.claims[0]
        assert cov.outcome != fsp.CLAIM_OUTCOME_REFUTED
        assert cov.status_detail != fsp.CLAIM_STATUS_REFUTED

    def test_accusation_does_not_prove_guilt(self):
        claim = "Женщина убила пятилетнюю девочку."
        doc = ("Женщину обвиняют в убийстве пятилетней девочки; вину она не "
               "признала.")
        rel = sa.claim_relevance(
            doc, claim_text=claim, entities=("Женщина",),
            require_anchor=True)
        assert rel.role != sa.EVIDENCE_ROLE_SUPPORTS

    def test_reprints_share_independence_group_and_agency_role(self):
        title = ("Присяжные на Камчатке оправдали опекуна по делу о гибели "
                 "пятилетней подопечной")
        a = fsp._independence_group(title + " Подробности.", "https://a/1")
        b = fsp._independence_group(title + " Подробности.", "https://b/2")
        assert a and a == b
        role, basis = fsp._material_role(
            "https://agency.example/1",
            "Со ссылкой на пресс-службу судов передает агентство.", "secondary")
        assert role in (fsp.MATERIAL_ROLE_ATTRIBUTED_REPRINT,
                        fsp.MATERIAL_ROLE_SUMMARY)
        assert basis

    def test_strong_conflict_triggers_retry_and_reports_discrepancy(self):
        claim = ("Присяжные на Камчатке оправдали 44-летнюю опекуншу.")
        plan = _plan(claim)
        # базовая выдача содержит сильное подтверждение и сильное
        # опровержение; уточнение обязано получить адресный повтор
        block = (f"Присяжные на Камчатке оправдали 44-летнюю опекуншу\n"
                 f"https://a.example/1\n\n"
                 f"Присяжные на Камчатке не оправдали 44-летнюю опекуншу\n"
                 f"https://b.example/2")
        agg = PackAgg(sequence=[block, "", ""])
        outcome = asyncio.run(fsp.run_retrieval(
            plan, aggregator=agg, limits=_off_limits()))
        assert len(agg.calls) >= 2
        cov = outcome.claims[0]
        assert (cov.outcome == fsp.CLAIM_OUTCOME_CONFLICTING
                or cov.status_detail == fsp.CLAIM_STATUS_CONFLICTING)

    def test_opened_article_passage_contains_attribution_and_context(self):
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; пресс-служба судов сообщила "
            "об оправдательном вердикте.",
            INTERFAX_URL, date="2026-12-16")
        plan = _plan(
            "Присяжные на Камчатке оправдали 44-летнюю опекуншу; "
            "основание — неустановление события преступлений.")
        outcome = asyncio.run(fsp.run_retrieval(
            plan, aggregator=PackAgg(default=block),
            fetch_text=lambda url, **kw: _async_value(INTERFAX_ARTICLE),
            limits=_off_limits(excerpt_chars=4000)))
        assert outcome.evidence_map is not None
        support = " ".join(r.support for r in outcome.evidence_map.refs)
        assert "пресс-служба судов" in support.lower()
        assert "неустановлении события" in support.lower()
        assert "44-летн" in support.lower()


async def _async_value(value):
    return value


# ── FC-04: merge coverage / финальный результат ─────────────────────────────

def _claim(text="Женщину оправдали.", claim_id="c1", **kwargs):
    return fsp.ClaimUnit(claim_id=claim_id, text=text, **kwargs)


def _evidence(claim_id="c1", eid="ev-1", *, role="supports", snippet=False,
              opened=True, passage="Женщину оправдали."):
    return fsp.ClaimEvidence(
        claim_id=claim_id, evidence_id=eid, url="https://interfax.ru/a",
        role=role, strength="direct", opened=opened,
        basis=("entity:женщину",), snippet_only=snippet,
        passage=passage, independent=True)


class TestR05MergeCoverage:

    def test_proven_part_clears_stale_no_relevant_sources(self):
        claim = _claim()
        cov = fsp.ClaimCoverage(
            claim=claim, search_status="source_read", status_detail="verified",
            outcome=fsp.CLAIM_OUTCOME_CONFIRMED, reason_code=None,
            gap_note="", evidence=(_evidence(passage="Женщину оправдали."),),
            citation_ids=("ev-1",))
        model = tf.TemporalVerdict(
            factual_verdict="supported", temporal_status="unknown",
            evaluated_period={}, assessment_mode="data_only", as_of=0,
            parts=({"part_id": "c1", "text": "Женщину оправдали.",
                    "factual_verdict": "supported",
                    "evidence_refs": ["ev-1"],
                    "evidence_quotes": {"ev-1": "Женщину оправдали"},
                    "gap_note": "подходящих источников не нашлось",
                    "status_detail": "no_relevant_sources"},))
        merged = fsvc.merge_claim_coverage(model, (cov,), ())
        part = merged.parts[0]
        assert part["factual_verdict"] == "supported"
        assert part.get("gap_note", "") == ""
        assert part.get("status_detail") != "no_relevant_sources"

    def test_background_or_lost_ref_demotes_external_confirmation(self):
        claim = _claim()
        ev = _evidence(role="background_only", opened=False, snippet=True)
        cov = fsp.ClaimCoverage(
            claim=claim, search_status="searched", status_detail="partial",
            outcome=fsp.CLAIM_OUTCOME_PARTIAL,
            reason_code="insufficient_evidence", gap_note="фон",
            evidence=(ev,), citation_ids=("ev-1",))
        model = tf.TemporalVerdict(
            factual_verdict="supported", temporal_status="unknown",
            evaluated_period={}, assessment_mode="data_only", as_of=0,
            parts=({"part_id": "c1", "text": claim.text,
                    "factual_verdict": "supported",
                    "evidence_refs": ["ev-1"]},))
        merged = fsvc.merge_claim_coverage(model, (cov,), ())
        assert merged.factual_verdict == "insufficient_evidence"
        part = merged.parts[0]
        assert part["factual_verdict"] == "insufficient_evidence"
        assert part.get("gap_note")

    def test_unknown_subclaim_keeps_proven_and_execution_complete(self):
        claim_ok = _claim("Женщину оправдали.", "c1")
        claim_unk = _claim("Мотив суда неизвестен.", "c2")
        cov_ok = fsp.ClaimCoverage(
            claim=claim_ok, search_status="source_read",
            status_detail="verified", outcome=fsp.CLAIM_OUTCOME_CONFIRMED,
            reason_code=None, gap_note="",
            evidence=(_evidence("c1", passage="Женщину оправдали."),),
            citation_ids=("ev-1",))
        cov_unk = fsp.ClaimCoverage(
            claim=claim_unk, search_status="searched",
            status_detail="no_relevant_sources",
            outcome=fsp.CLAIM_OUTCOME_INSUFFICIENT,
            reason_code="insufficient_evidence",
            gap_note="подходящих источников нет", evidence=(),
            citation_ids=())
        model = tf.TemporalVerdict(
            factual_verdict="supported", temporal_status="unknown",
            evaluated_period={}, assessment_mode="data_only", as_of=0,
            parts=({"part_id": "c1", "text": claim_ok.text,
                    "factual_verdict": "supported",
                    "evidence_refs": ["ev-1"],
                    "evidence_quotes": {"ev-1": "Женщину оправдали"}},))
        merged = fsvc.merge_claim_coverage(model, (cov_ok, cov_unk), ())
        proven = next(p for p in merged.parts
                      if p.get("part_id") == "c1")
        assert proven["factual_verdict"] == "supported"
        status, _cause, _basis = orch.derive_execution_state(
            retrieval=fsp.RetrievalOutcome(
                evidence_map=None, search_text="", queries_attempted=2,
                queries_used=1, refs_collected=1, fetch_errors=0,
                budget_exhausted=False),
            claims=(cov_ok, cov_unk), parts=merged.parts)
        assert status == orch.EXECUTION_COMPLETE
        # доказанный пункт не исчезает из публикации
        checked = orch.CheckedVerdict(
            verdict_text="", route="envelope_temporal",
            factual_verdict=merged.factual_verdict,
            temporal_status="current", evaluated_period={},
            evidence=orch.EvidenceMap(refs=(_ref("ev-1"),),
                                      allowlist=("ev-1",)),
            parts=merged.parts, claims=(cov_ok, cov_unk),
            execution_status=status)
        rendered = fr.visible_text(fr.render_factcheck(
            _presentation(text=""), checked).text)
        assert "Женщину оправдали" in rendered


# ── FC-05: фиксированный эталон Интерфакса ─────────────────────────────────

class TestR05InterfaxFixture:

    def test_fixture_evidence_preserves_all_distinctions(self):
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        plan = _plan(KAMCHATKA_POST)
        outcome = asyncio.run(fsp.run_retrieval(
            plan, aggregator=PackAgg(default=block),
            fetch_text=lambda url, **kw: _async_value(INTERFAX_ARTICLE),
            limits=_off_limits(excerpt_chars=6000)))
        support = " ".join(
            r.support for r in (outcome.evidence_map.refs
                                if outcome.evidence_map else ()))
        low = support.lower()
        assert "44-летн" in low
        assert "опекун" in low
        assert "три месяца" in low
        assert "105" in low and "156" in low
        assert "неустановлении события" in low
        assert "с марта 2024" in low and "январ" in low
        assert "врожденное заболевание" in low and "воспаление легких" in low
        assert "не вступил в законную силу" in low
        assert "намерены обжаловать" in low

    def test_default_excerpt_opens_full_paragraphs_for_each_claim(self):
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        outcome = asyncio.run(fsp.run_retrieval(
            _plan(KAMCHATKA_POST), aggregator=PackAgg(default=block),
            fetch_text=lambda url, **kw: _async_value(INTERFAX_ARTICLE),
            limits=_off_limits(excerpt_chars=fsp.FACTCHECK_EXCERPT_CHARS,
                               primary_fetches=None)))
        assert len(outcome.claims) == 3
        for cov in outcome.claims:
            assert cov.evidence, cov.claim.text
            ev = cov.evidence[0]
            assert ev.opened is True and ev.snippet_only is False
            passage = ev.passage.lower()
            # ни один средний абзац не пропущен (период/квалификация/
            # основание/обжалование присутствуют в открытом тексте)
            for needle in ("с марта 2024", "по январь 2025", "105", "156",
                           "особой жестокостью", "неустановлении события",
                           "врожденное заболевание", "воспаление легких",
                           "не вступил в законную силу",
                           "намерены обжаловать"):
                assert needle in passage, (cov.claim.claim_id, needle)
        by_id = {c.claim.claim_id: c for c in outcome.claims}
        # буквальный пересказ поста об оправдании подтверждается открытым
        # текстом; обвинительная версия не выдаётся за доказанный факт
        assert by_id["c1"].outcome == fsp.CLAIM_OUTCOME_CONFIRMED
        assert by_id["c2"].outcome != fsp.CLAIM_OUTCOME_CONFIRMED
        assert by_id["c3"].outcome == fsp.CLAIM_OUTCOME_CONFIRMED

    def test_sent_message_no_generic_stamp_and_uses_verified_parts(self):
        claim = "Присяжные на Камчатке оправдали 44-летнюю опекуншу."
        coverage = fsp.ClaimCoverage(
            claim=fsp.ClaimUnit(claim_id="c1", text=claim),
            search_status="source_read", status_detail="verified",
            outcome=fsp.CLAIM_OUTCOME_CONFIRMED, reason_code=None,
            gap_note="",
            evidence=(_evidence("c1", passage=INTERFAX_ARTICLE[:200]),),
            citation_ids=("ev-1",))
        merged = fsvc.merge_claim_coverage(
            tf.TemporalVerdict(
                factual_verdict="supported", temporal_status="unknown",
                evaluated_period={}, assessment_mode="data_only", as_of=0,
                parts=({"part_id": "c1", "text": claim,
                        "factual_verdict": "supported",
                        "evidence_refs": ["ev-1"],
                        "evidence_quotes": {
                            "ev-1": INTERFAX_ARTICLE[:40]}},)),
            (coverage,), ())
        checked = orch.CheckedVerdict(
            verdict_text="", route="envelope_temporal",
            factual_verdict=merged.factual_verdict,
            temporal_status="current", evaluated_period={},
            evidence=orch.EvidenceMap(results := None) if False else
            orch.EvidenceMap(refs=(_ref(
                "ev-1", INTERFAX_URL, INTERFAX_ARTICLE[:200]),),
                allowlist=("ev-1",)),
            parts=merged.parts, claims=(coverage,),
            execution_status=orch.EXECUTION_COMPLETE)
        html_markup = fr.render_factcheck(
            _presentation(text=""), checked).text
        rendered = fr.visible_text(html_markup)
        assert "Недостаточно данных для проверки" not in rendered
        assert "Присяжные на Камчатке оправдали" in rendered
        assert INTERFAX_URL in html_markup


# ── FC-01/FC-02/FC-04/FC-05: сквозные ответы на уровне отправленных сообщений ─

INTERFAX_SUPPORT_QUOTE = ("Присяжные заседатели на Камчатке оправдали "
                          "44-летнюю женщину")


def _supported_parts_quote(quote_by_substr):
    """Детерминированный LLM-двойник: части аналитика по фактическим ID
    доказательств этого прогона (не подменяет retrieval/merge)."""
    def build(retrieval):
        out = []
        for cov in getattr(retrieval, "claims", ()) or ():
            text = str(cov.claim.text or "")
            match = next(((needle, data) for needle, data in quote_by_substr
                          if needle in text.lower()), None)
            assert match is not None, f"нет фикстуры для тезиса: {text}"
            _needle, (verdict, quote) = match
            refs = list(getattr(cov, "citation_ids", ()) or ())
            out.append({
                "part_id": cov.claim.claim_id,
                "text": text,
                "factual_verdict": verdict,
                "evidence_refs": refs,
                "evidence_quotes": ({eid: quote for eid in refs}
                                    if quote else {}),
            })
        return out
    return build


class TestR05SentMessages:

    def test_fixed_interfax_true_material_sent_with_link_and_chain(self,
                                                                   monkeypatch):
        claim = "Присяжные на Камчатке оправдали 44-летнюю опекуншу."
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=PackAgg(default=block),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text="Присяжные действительно оправдали 44-летнюю опекуншу.",
            model_parts=_supported_parts_quote([
                ("оправдали", ("supported", INTERFAX_SUPPORT_QUOTE)),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        assert result.service.merged.factual_verdict == "supported"
        assert "Подтверждается" in result.visible
        assert "Недостаточно данных для проверки" not in result.visible
        assert INTERFAX_URL in result.text
        assert "оправдали 44-летнюю опекуншу" in result.visible

        # обезличенная цепочка claim_id → evidence_id → код → решение
        merged = result.service.merged
        part = merged.parts[0]
        refs = result.service.calls[0]["retrieval"].claims[0].citation_ids
        assert part["part_id"] == "c1"
        assert part["evidence_refs"] == list(refs)
        assert part["status_detail"] == "verified"
        assert part["relation_binding"] == "quote"
        assert part["claim_outcome"] == fsp.CLAIM_OUTCOME_CONFIRMED
        assert merged.factual_verdict == "supported"

    def test_false_material_sent_as_refuted(self, monkeypatch):
        claim = "ЭкоПром снизил выбросы на 10% в 2026 году."
        support = ("ЭкоПром снизил выбросы на 10% в 2026 году.")
        url = "https://eco.example/report"
        block = _pack(
            "ЭкоПром снизил выбросы на 10% в 2026 году",
            "Компания сообщила о снижении выбросов.", url,
            date="2026-11-10")
        contradict_html = (
            "<html><body><p>ЭкоПром повысил выбросы на 10% в 2026 году.</p>"
            "</body></html>")
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=PackAgg(default=block),
            pages={url: contradict_html},
            writer_text="Заявление не подтверждается: источник сообщает об "
                        "обратном.",
            factual_verdict="refuted",
            model_parts=_supported_parts_quote([
                ("снизил", ("refuted", "ЭкоПром повысил выбросы на 10%")),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        assert result.service.merged.factual_verdict == "refuted"
        assert "Не подтверждается" in result.visible
        assert "Недостаточно данных для проверки" not in result.visible
        assert url in result.text
        assert "не подтверждается" in result.visible.lower()

    def test_mixed_material_sent_starts_with_established(self, monkeypatch):
        claim = ("Присяжные на Камчатке оправдали 44-летнюю опекуншу. "
                 "ЭкоПром снизил выбросы на 10% в 2026 году.")
        eco_url = "https://eco.example/report"
        agg = PackAgg(routes=(
            ("оправд", _pack(
                "Присяжные на Камчатке оправдали опекуна по делу о гибели "
                "пятилетней подопечной",
                "44-летнюю опекуншу оправдали; дело длилось три месяца.",
                INTERFAX_URL, date="2026-12-16")),
            ("выброс", _pack(
                "ЭкоПром снизил выбросы на 10% в 2026 году",
                "Компания сообщила о снижении выбросов.", eco_url,
                date="2026-11-10")),
        ))
        pages = {
            INTERFAX_URL: INTERFAX_ARTICLE,
            eco_url: ("<html><body><p>ЭкоПром повысил выбросы на 10% в "
                      "2026 году.</p></body></html>"),
        }
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=agg, pages=pages,
            writer_text="ЭкоПром снизил выбросы на 10% в 2026 году — "
                        "источник говорит обратное. Присяжные на Камчатке "
                        "оправдали 44-летнюю опекуншу.",
            factual_verdict="mixed",
            model_parts=_supported_parts_quote([
                ("оправдали", ("supported", INTERFAX_SUPPORT_QUOTE)),
                ("снизил", ("refuted", "ЭкоПром повысил выбросы на 10%")),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        merged = result.service.merged
        assert merged.factual_verdict == "mixed"
        assert merged.parts[0]["factual_verdict"] == "supported"
        assert any(p["factual_verdict"] == "refuted"
                   for p in merged.parts)
        assert "Подтверждается частично" in result.visible
        assert "Недостаточно данных для проверки" not in result.visible
        assert result.visible.index("оправдали") < \
            result.visible.index("снизил выбросы")

    def test_irrelevant_refutation_downgraded_not_sent_as_refuted(
            self, monkeypatch):
        claim = "Женщину оправдали по делу о смерти ребенка."
        other = _pack(
            "В другом регионе женщину оправдали по делу о краже",
            "Другой человек и другая статья.", "https://other.example/1")
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=PackAgg(default=other),
            pages={}, writer_text="Подтверждённых данных по делу нет.",
            factual_verdict="refuted",
            model_parts=_supported_parts_quote([
                ("оправдали", ("refuted", "")),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        assert result.service.merged.factual_verdict != "refuted"
        assert "Не подтверждается" not in result.visible
        assert "Недостаточно данных для проверки" not in result.visible
        assert "https://other.example/1" not in result.text

    def test_two_close_numbers_not_confirmed(self, monkeypatch):
        claim = "ЭкоПром снизил выбросы на 12% в 2026 году."
        url = "https://eco.example/report15"
        block = _pack(
            "ЭкоПром снизил выбросы на 15% в 2026 году",
            "Компания сообщила о снижении выбросов на 15%.",
            url, date="2026-11-10")
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=PackAgg(default=block),
            pages={url: "<html><body><p>ЭкоПром снизил выбросы на 15% в "
                       "2026 году.</p></body></html>"},
            writer_text="Число 12% источником не подтверждается.",
            factual_verdict="supported",
            model_parts=_supported_parts_quote([
                ("выбросы", ("supported", "")),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        assert result.service.merged.factual_verdict != "supported"
        assert "Подтверждается" not in result.visible
        assert "12%" in result.visible

    def test_two_reprints_count_once_independent(self, monkeypatch):
        title = ("Присяжные на Камчатке оправдали опекуна по делу о гибели "
                 "пятилетней подопечной")
        claim = "Присяжные на Камчатке оправдали 44-летнюю опекуншу."
        snippet = ("Со ссылкой на пресс-службу судов передает агентство: "
                   "44-летнюю опекуншу оправдали.")
        url_a, url_b = "https://a.example/1", "https://b.example/2"
        block = (_pack(title, snippet, url_a, date="2026-12-16")
                 + "\n\n"
                 + _pack(title, snippet, url_b, date="2026-12-16"))
        page = ("<html><body><p>Присяжные на Камчатке оправдали опекуна по "
                "делу о гибели пятилетней подопечной. Со ссылкой на "
                "пресс-службу судов передает агентство: 44-летнюю опекуншу "
                "оправдали.</p></body></html>")
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=PackAgg(default=block),
            pages={url_a: page, url_b: page},
            writer_text="Присяжные оправдали 44-летнюю опекуншу.",
            model_parts=_supported_parts_quote([
                ("оправдали", ("supported", "44-летнюю опекуншу оправдали")),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        cov = result.service.calls[0]["retrieval"].claims[0]
        ids = [e.evidence_id for e in cov.evidence]
        assert len(ids) == 2
        assert cov.evidence[0].independence_group == \
            cov.evidence[1].independence_group
        assert cov.evidence[0].independent is True
        assert cov.evidence[1].independent is False
        assert cov.evidence[0].material_role in (
            fsp.MATERIAL_ROLE_ATTRIBUTED_REPRINT,
            fsp.MATERIAL_ROLE_SUMMARY)
        assert "Подтверждается" in result.visible
        assert url_a in result.text and url_b in result.text

    def test_forward_date_not_mixed_with_message_date(self, monkeypatch):
        claim = "Присяжные на Камчатке оправдали 44-летнюю опекуншу."
        row = _row_tg(TARGET_TG, text=claim)
        row.update({
            "sent_at": 1792200000, "origin_type": "channel",
            "origin_sent_at": 1700000000, "current_revision": 1,
            "content_hash": "h-1", "author_name": "Автор",
            "origin_sender_user_id": None, "origin_chat_id": -777,
            "origin_display_name": "Канал", "forward_source": "Канал",
        })
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=PackAgg(default=block),
            pages={INTERFAX_URL: INTERFAX_ARTICLE}, rows=[row],
            db=FakeDb([row]), real_envelope=True,
            writer_text="Присяжные оправдали 44-летнюю опекуншу.",
            model_parts=_supported_parts_quote([
                ("оправдали", ("supported", INTERFAX_SUPPORT_QUOTE)),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        env = result.service.calls[0]["envelope"]
        assert env.original_published_at == 1700000000
        assert env.repost_received_at == 1792200000
        assert env.original_published_at != env.repost_received_at
        assert "Подтверждается" in result.visible
        assert INTERFAX_URL in result.text

    def test_media_caption_checked_when_vision_failed_notice_once(
            self, monkeypatch):
        from services import mca_vision
        claim = "На Камчатке присяжные оправдали 44-летнюю опекуншу."
        rows = [_row_tg(TARGET_TG, caption=claim, media_type="photo")]
        async def vision(db_, *, chat_id, tg_message_id):
            raise RuntimeError("vision provider down")
        monkeypatch.setattr(mca_vision, "render_media_context_async", vision)
        db = FakeDb(rows)
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=PackAgg(default=block),
            pages={INTERFAX_URL: INTERFAX_ARTICLE}, rows=rows, db=db,
            writer_text="Подтверждено по доступному тексту.",
            model_parts=_supported_parts_quote([
                ("оправдали", ("supported", INTERFAX_SUPPORT_QUOTE)),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        merged = result.service.merged
        assert any(p["factual_verdict"] == "supported" for p in merged.parts)
        assert all(not p.get("unverified_media") for p in merged.parts)
        assert "Недостаточно данных для проверки" not in result.visible
        # причина непрочитанной картинки — не более одного раза
        assert result.visible.count("не проверено") <= 1
        assert "распознать не удалось" in result.visible or \
            "прочитать" in result.visible

    def test_image_question_with_failed_vision_is_honest(self, monkeypatch):
        from services import mca_vision
        from services.smartmodule_phrases import FACTCHECK_MEDIA_ERROR_PHRASES
        question = "Что написано на фото?"
        rows = [_row_tg(TARGET_TG, caption=question, media_type="photo")]
        async def vision(db_, *, chat_id, tg_message_id):
            raise RuntimeError("vision provider down")
        monkeypatch.setattr(mca_vision, "render_media_context_async", vision)
        result = _run_orch(
            monkeypatch, claim=question, aggregator=PackAgg(default=""),
            rows=rows, db=FakeDb(rows), writer_text="")
        assert result.outcome == orch.OUTCOME_UNAVAILABLE
        assert result.text
        first_line = result.visible.split("\n", 1)[0].strip()
        assert first_line in FACTCHECK_MEDIA_ERROR_PHRASES or \
            "не прочита" in result.visible.lower() or \
            "не удалось" in result.visible.lower()
        assert "Недостаточно данных для проверки" not in result.visible
        assert ("не проверено" in result.visible.lower()
                or "проверен только текст" in result.visible.lower())

    def test_media_caption_not_treated_as_unverified_segment(self):
        caption = "Присяжные оправдали женщину."
        publication = types.SimpleNamespace(
            media=types.SimpleNamespace(
                image_unchecked=True, vision_failed=False,
                image_not_analyzed=False, truncated=False,
                element_segments=((1, "ocr_block",
                                   "Текст с изображения (OCR): документ"),
                                  (2, "caption", caption)),
                caption=caption),
            media_unchecked=False, album_incomplete=False)
        assert orch._media_unverified(publication) is True
        segments = orch._media_segments(publication)
        assert caption not in segments
        assert any("документ" in seg for seg in segments)
        # уведомление не повторяется
        notice = "Изображение не удалось прочитать."
        pub_notice = types.SimpleNamespace(notice=lambda: notice)
        from handlers import factcheck as fh
        once = fh._with_publication_notice("Ответ.", pub_notice)
        twice = fh._with_publication_notice(once, pub_notice)
        assert once.count(notice) == 1
        assert twice == once


# ── Дополнительные приёмочные контракты FC-02..FC-05 ────────────────────────

class TestR05AdditionalAcceptance:

    def test_sentence_year_and_relations_do_not_cross_boundaries(self):
        claim = ("Присяжные на Камчатке оправдали 44-летнюю опекуншу. "
                 "ЭкоПром снизил выбросы на 10% в 2026 году.")
        units = _units(claim)
        assert len(units) == 2
        first, second = units
        assert "оправдали" in first.text
        assert "44-летнюю" in first.text
        assert "2026" in second.text
        # год второго предложения не создаёт конфликт «другой год» для первого
        plan = _plan(claim)
        first_claim = plan.claims[0]
        ref = orch.EvidenceRef("ev-1", INTERFAX_URL, INTERFAX_ARTICLE)
        rel = fsp._relevance_for(ref, first_claim)
        assert "time:year_conflict" not in rel.basis
        assert rel.role in (sa.EVIDENCE_ROLE_SUPPORTS,
                            sa.EVIDENCE_ROLE_QUALIFIES,
                            sa.EVIDENCE_ROLE_BACKGROUND)
        # отношения выделены метаданными, а не бессубъектным тезисом
        assert any("44-летнюю" in p for p in first.relation_phrases)

        long_claim = (
            "44-летнюю приемную мать обвиняли в том, что она с марта 2024 "
            "года по январь 2025 года намеренно лишала еды 5-летнего "
            "ребенка с врожденным заболеванием легких и не соблюдала "
            "рекомендации врачей; вину она не признала.")
        long_units = _units(long_claim)
        assert all("соблюдала" not in u.text or "лишала" in u.text
                   for u in long_units)
        assert any("обвиняли" in u.text for u in long_units)
        assert any(u.negation for u in long_units)
        assert any("март" in p and "2024" in p
                   for u in long_units for p in u.relation_phrases)

    def test_other_date_or_stage_does_not_refute(self):
        claim = "Станция метро открылась 10 мая 2026 года в Москве."
        wrong_year = _pack(
            "Станция метро открылась 10 мая 2025 года в Москве",
            "В Москве открыли станцию метро.", "https://metro.example/2025",
            date="2025-05-10")
        outcome = asyncio.run(fsp.run_retrieval(
            _plan(claim), aggregator=PackAgg(default=wrong_year),
            fetch_text=_no_page, limits=_off_limits(primary_fetches=None)))
        cov = outcome.claims[0]
        assert cov.outcome != fsp.CLAIM_OUTCOME_REFUTED
        assert cov.status_detail != fsp.CLAIM_STATUS_REFUTED
        assert "contradicts" not in [e.role for e in cov.evidence]

    def test_load_claim_media_tracks_caption_and_ocr_per_element(self):
        payloads = {
            10: {
                "caption": "Подпись первого элемента.",
                "untrusted_ocr_texts": ["Сумма в чеке 5000 рублей."],
                "visual_descriptions": [], "lines": [],
                "knowledge_time": 1792200000,
            },
            11: {
                "caption": "Подпись второго элемента.",
                "untrusted_ocr_texts": [], "visual_descriptions": [],
                "lines": [], "knowledge_time": 1792200000,
            },
        }
        async def render(db_, *, chat_id, tg_message_id):
            return payloads[int(tg_message_id)]
        material = asyncio.run(fsvc.load_claim_media(
            FakeDb(), CHAT, 10, render_async=render,
            message_ids=[10, 11], expected_images=2,
            media_wait_seconds=0))
        states = list(material.element_states)
        kinds = {(s["element_id"], s["kind"]) for s in states}
        assert (10, "caption") in kinds and (11, "caption") in kinds
        assert (10, "ocr_block") in kinds
        assert all(s["read_state"] == "read"
                   for s in states if s["kind"] == "caption")
        assert all(s["range_end"] > s["range_start"] for s in states)
        # подпись доступна, OCR-блок может быть помечен непроверенным
        segments = ("Сумма в чеке 5000 рублей.",)
        units_caption = fsp.build_claim_units(
            [], "Подпись первого элемента.\n\n"
                "Текст с изображения 1 (OCR):\nСумма в чеке 5000 рублей.",
            media_unverified=True, media_segments=segments,
            media_elements=material.element_states)
        caption_unit = next(u for u in units_caption
                            if "Подпись первого" in u.text)
        ocr_unit = next(u for u in units_caption if "Сумма в чеке" in u.text)
        assert caption_unit.unverified_media is False
        assert caption_unit.fragment_kind in ("caption", "paragraph")
        assert ocr_unit.unverified_media is True
        assert ocr_unit.image_required is True
        assert ocr_unit.element_id == 10
        assert ocr_unit.read_state == "unread"

    def test_album_incomplete_is_unverified_but_caption_available(self):
        from services import mca_vision
        caption = "На Камчатке присяжные оправдали 44-летнюю опекуншу."
        rows = [
            _row_tg(TARGET_TG, caption=caption, media_type="photo",
                    mgid="g-inc"),
        ]
        async def vision(db_, *, chat_id, tg_message_id):
            return {"caption": caption, "untrusted_ocr_texts": [],
                    "visual_descriptions": [], "lines": [],
                    "knowledge_time": 1792200000}
        db = FakeDb(rows, groups={"g-inc": rows})
        pub = asyncio.run(fsvc.resolve_claim_publication(
            db, CHAT, TARGET_TG, trigger_tg_message_id=TRIGGER_TG,
            target_source="stored_reply", render_async=vision))
        assert pub.album_incomplete is True
        assert orch._media_unverified(pub) is True
        assert orch._media_segments(pub) == ()
        assert caption in pub.text

    def test_unavailable_search_is_technical_not_generic_stamp(self):
        claim = "Присяжные на Камчатке оправдали 44-летнюю опекуншу."
        outcome = asyncio.run(fsp.run_retrieval(
            _plan(claim),
            aggregator=PackAgg(fail_reason="provider_unavailable",
                               default=""),
            fetch_text=_no_page, limits=_off_limits()))
        cov = outcome.claims[0]
        assert cov.outcome == fsp.CLAIM_OUTCOME_TECHNICAL
        assert cov.status_detail == fsp.CLAIM_STATUS_PROVIDER_ERROR
        assert "поиск" in cov.gap_note.lower()
        checked = _checked(
            "Проверка не завершена.", factual="insufficient_evidence",
            reason_code="provider_unavailable",
            execution_status="technical_unverified",
            execution_cause="provider_error", claims=(cov,))
        rendered = fr.visible_text(fr.render_factcheck(
            _presentation(text="Проверка не завершена."), checked).text)
        assert "Проверка не завершена" in rendered
        assert "Недостаточно данных для проверки" not in rendered
        assert "поиск недоступен" in rendered.lower() or \
            "не завершена" in rendered.lower()

    def test_unavailable_search_sent_message_is_explicit(self, monkeypatch):
        claim = "Присяжные на Камчатке оправдали 44-летнюю опекуншу."
        result = _run_orch(
            monkeypatch, claim=claim,
            aggregator=PackAgg(fail_reason="provider_unavailable",
                               default=""),
            writer_text="Проверить по источникам не удалось.",
            factual_verdict="insufficient_evidence",
            model_parts=(), reason="provider_unavailable")
        assert result.outcome == orch.OUTCOME_VERDICT
        assert result.text
        assert "Недостаточно данных для проверки" not in result.visible
        assert "поиск недоступен" in result.visible.lower() or \
            "не завершена" in result.visible.lower()

    def test_two_non_court_topics_build_queries_and_find_sources(self, monkeypatch):
        topics = (
            ("ЭкоПром снизил выбросы на 10% в 2026 году.",
             "ЭкоПром снизил выбросы на 10% в 2026 году.",
             "https://eco.example/topic", "2026-11-10"),
            ("Спутник «Заря-7» выведен на орбиту 12 марта 2026 года.",
             "Спутник «Заря-7» выведен на орбиту 12 марта 2026 года.",
             "https://space.example/zarya7", "2026-03-12"),
        )
        for claim, support, url, date in topics:
            block = _pack(support, support, url, date=date)
            outcome = asyncio.run(fsp.run_retrieval(
                _plan(claim), aggregator=PackAgg(default=block),
                fetch_text=lambda u, **kw: _async_value(
                    f"<html><body><p>{support}</p></body></html>"),
                limits=_off_limits(primary_fetches=None)))
            cov = outcome.claims[0]
            assert cov.outcome == fsp.CLAIM_OUTCOME_CONFIRMED, (
                claim, cov.outcome, cov.status_detail)
            assert any(e.role == "supports" for e in cov.evidence)
            sent = _run_orch(
                monkeypatch, claim=claim,
                aggregator=PackAgg(default=block),
                pages={url: f"<html><body><p>{support}</p></body></html>"},
                writer_text=support,
                model_parts=_supported_parts_quote([
                    (claim.split()[0].lower(), ("supported", support)),
                ]))
            assert sent.outcome == orch.OUTCOME_VERDICT
            assert "Подтверждается" in sent.visible
            assert url in sent.text


# ── Независимое ревью B1/B2/B5: финальный текст, открытые абзацы, acceptance ─

class TestR05FinalWriterAndInterfaxAcceptance:

    def test_interfax_full_post_sent_message_preserves_all_distinctions(
            self, monkeypatch):
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        writer = (
            "Присяжные на Камчатке оправдали 44-летнюю опекуншу. "
            "По сообщению пресс-службы судов, событие преступлений не "
            "установлено; дело рассматривали три месяца. "
            "Обвинение включало убийство с особой жестокостью по ст. 105 "
            "и ст. 156 УК РФ. По версии прокуратуры, с марта 2024 года по "
            "январь 2025 года она систематически недокармливала девочку. "
            "В сообщении упоминаются врождённое заболевание и отдельно "
            "воспаление лёгких. Приговор не вступил в законную силу; "
            "прокуратура сообщила о намерении обжаловать.")
        result = _run_orch(
            monkeypatch, claim=KAMCHATKA_POST,
            aggregator=PackAgg(default=block),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text=writer,
            factual_verdict="supported",
            model_parts=_supported_parts_quote([
                ("оправдали мать", ("supported", INTERFAX_SUPPORT_QUOTE)),
                ("44-летняя приемная мать", ("insufficient_evidence", "")),
                ("три месяца изучали", ("supported",
                                       "Процесс длился три месяца")),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        assert "Недостаточно данных для проверки" not in result.visible
        visible_low = result.visible.lower()
        for needle in ("44-летн", "опекун", "три месяца", "105", "156",
                       "особой жестокостью", "не установлен",
                       "с марта 2024", "январ", "врожд", "воспалени",
                       "не вступил", "намерении обжаловать"):
            assert needle in visible_low, (needle, result.visible)
        # ссылка привязана к тезису, а не только в конце; дубля нет
        lines = result.text.splitlines()
        claim_lines = [line for line in lines if "44-летнюю опекуншу" in line]
        assert claim_lines and any(INTERFAX_URL in line for line in claim_lines)
        assert result.text.count(INTERFAX_URL) == 1
        # per-claim evidence несёт реальные открытые абзацы, не сниппеты
        retrieval = result.service.calls[0]["retrieval"]
        for cov in retrieval.claims:
            assert cov.evidence and all(e.opened for e in cov.evidence)
            assert all(not e.snippet_only for e in cov.evidence)
            passage = cov.evidence[0].passage.lower()
            assert "с марта 2024" in passage and "105" in passage
            assert "неустановлении события" in passage
            assert "намерены обжаловать" in passage

    def test_snippet_only_without_opened_fact_not_sent_as_confirmed(
            self, monkeypatch):
        claim = "Присяжные на Камчатке оправдали 44-летнюю опекуншу."
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=PackAgg(default=block),
            pages={},  # открыть документ не удалось: только сниппет
            writer_text="Тезис подтверждается.",
            factual_verdict="supported",
            model_parts=_supported_parts_quote([
                ("оправдали", ("supported", "")),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        cov = result.service.calls[0]["retrieval"].claims[0]
        assert all(e.snippet_only for e in cov.evidence)
        assert result.service.merged.factual_verdict != "supported"
        assert "<b>Подтверждается</b>" not in result.text
        assert "подтверждается" not in result.visible.lower()
        assert "Недостаточно данных для проверки" not in result.visible

    def test_writer_speculation_removed_and_link_adjacent_sent(self,
                                                               monkeypatch):
        claim = "Присяжные на Камчатке оправдали 44-летнюю опекуншу."
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        speculation = (
            "Суд мог счесть, что мать не кормила ребенка из-за психического "
            "расстройства; медицинский вывод: смерть наступила от "
            "врожденной болезни легких.")
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=PackAgg(default=block),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text=speculation,
            model_parts=_supported_parts_quote([
                ("оправдали", ("supported", INTERFAX_SUPPORT_QUOTE)),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        low = result.visible.lower()
        for forbidden in ("мог счесть", "психическ", "медицинский вывод",
                          "врожденной болезни легких", "наступила"):
            assert forbidden not in low, (forbidden, result.visible)
        assert "Подтверждается" in result.visible
        assert "оправдали 44-летнюю опекуншу" in result.visible
        lines = result.text.splitlines()
        claim_line = next((line for line in lines
                           if "оправдали 44-летнюю опекуншу" in line), "")
        assert claim_line and INTERFAX_URL in claim_line
        assert result.text.count(INTERFAX_URL) == 1

    def test_normal_writer_sent_with_inline_link_no_bottom_duplicate(
            self, monkeypatch):
        claim = "Присяжные на Камчатке оправдали 44-летнюю опекуншу."
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        normal = "Присяжные действительно оправдали 44-летнюю опекуншу."
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=PackAgg(default=block),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text=normal,
            model_parts=_supported_parts_quote([
                ("оправдали", ("supported", INTERFAX_SUPPORT_QUOTE)),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        assert normal.rstrip(".") in result.visible
        lines = result.text.splitlines()
        claim_line = next((line for line in lines
                           if "действительно оправдали" in line), "")
        assert claim_line and INTERFAX_URL in claim_line
        assert result.text.count(INTERFAX_URL) == 1
        assert "Источники:" not in result.text

    def test_partial_unknown_reordered_after_established_sent(self):
        from services import factcheck_renderer as frr
        bot = CaptureBot()
        verdict = orch.CheckedVerdict(
            verdict_text="",
            route="envelope_temporal",
            factual_verdict="insufficient_evidence",
            temporal_status="current", evaluated_period={},
            evidence=orch.EvidenceMap(
                refs=(_ref("ev-1", "https://interfax.ru/a"),),
                allowlist=("ev-1",)),
            parts=(
                {"part_id": "c2", "text": "Женщину оправдали.",
                 "factual_verdict": "supported",
                 "evidence_refs": ["ev-1"]},
                {"part_id": "c1", "text": "Мотив суда неизвестен.",
                 "factual_verdict": "insufficient_evidence",
                 "evidence_refs": [],
                 "gap_note": "подходящих источников нет"},
            ),
            execution_status="complete")
        presentation = orch.FactcheckPresentation(
            text="Мотив суда остался неустановленным. Женщину оправдали.",
            links=("https://interfax.ru/a",), reply_to_message_id=TARGET_TG)
        rendered = frr.render_factcheck(presentation, verdict)
        sent_id = asyncio.run(frr.deliver_factcheck(
            bot, CHAT, rendered, reply_to_message_id=TARGET_TG))
        assert sent_id is not None
        sent_text = bot.sent[0]["text"]
        visible = frr.visible_text(sent_text)
        assert visible.index("Женщину оправдали") < \
            visible.index("Мотив суда")
        line = next(line for line in sent_text.splitlines()
                    if "Женщину оправдали" in line)
        assert "https://interfax.ru/a" in line
        assert "По утверждениям:" not in visible
        assert "Недостаточно данных для проверки" not in visible

    def test_mixed_disputed_reordered_after_established_sent(self):
        from services import factcheck_renderer as frr
        bot = CaptureBot()
        verdict = orch.CheckedVerdict(
            verdict_text="", route="envelope_temporal",
            factual_verdict="mixed", temporal_status="current",
            evaluated_period={},
            evidence=orch.EvidenceMap(
                refs=(_ref("ev-1", "https://interfax.ru/a"),
                      _ref("ev-2", "https://eco.example/b")),
                allowlist=("ev-1", "ev-2")),
            parts=(
                {"part_id": "p1", "text": "Женщину оправдали.",
                 "factual_verdict": "supported",
                 "evidence_refs": ["ev-1"]},
                {"part_id": "p2",
                 "text": "ЭкоПром снизил выбросы на 10% в 2026 году.",
                 "factual_verdict": "refuted",
                 "evidence_refs": ["ev-2"]},
            ),
            execution_status="complete")
        presentation = orch.FactcheckPresentation(
            text="ЭкоПром снизил выбросы на 10% в 2026 году. "
                 "Женщину оправдали.",
            links=("https://interfax.ru/a", "https://eco.example/b"),
            reply_to_message_id=TARGET_TG)
        rendered = frr.render_factcheck(presentation, verdict)
        asyncio.run(frr.deliver_factcheck(
            bot, CHAT, rendered, reply_to_message_id=TARGET_TG))
        sent = bot.sent[0]["text"]
        visible = frr.visible_text(sent)
        assert visible.index("Женщину оправдали") < \
            visible.index("снизил выбросы")
        # оба вывода с источником рядом, без отдельного дублирующего списка
        assert sent.count("https://interfax.ru/a") == 1
        assert sent.count("https://eco.example/b") == 1
        assert "Источники:" not in sent
        assert "Недостаточно данных для проверки" not in visible

    def test_strong_conflict_disputed_sent_message_honest(self, monkeypatch):
        claim = "Присяжные на Камчатке оправдали 44-летнюю опекуншу."
        block = (f"Присяжные на Камчатке оправдали 44-летнюю опекуншу\n"
                 f"https://a.example/1\n\n"
                 f"Присяжные на Камчатке не оправдали 44-летнюю опекуншу\n"
                 f"https://b.example/2")
        page = ("<html><body><p>Присяжные на Камчатке оправдали 44-летнюю "
                "опекуншу.</p></body></html>")
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=PackAgg(default=block),
            pages={"https://a.example/1": page,
                   "https://b.example/2": page},
            writer_text="Источники расходятся в оценке события.",
            factual_verdict="mixed",
            model_parts=_supported_parts_quote([
                ("оправдали", ("supported", "")),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        assert result.text
        assert "Недостаточно данных для проверки" not in result.visible
        assert "расходятся" in result.visible or "недостаточно" in \
            result.visible.lower()
        # ложное однозначное подтверждение при сильном конфликте не выводится
        assert "<b>Подтверждается</b>" not in result.text

    def test_partial_run_factcheck_sent_starts_with_established(self,
                                                               monkeypatch):
        claim = ("Присяжные на Камчатке оправдали 44-летнюю опекуншу. "
                 "Мотив суда остался неустановленным.")
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=PackAgg(default=block),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text="Мотив суда остался неустановленным. Присяжные на "
                        "Камчатке оправдали 44-летнюю опекуншу.",
            factual_verdict="supported",
            model_parts=_supported_parts_quote([
                ("оправдали", ("supported", INTERFAX_SUPPORT_QUOTE)),
                ("мотив", ("insufficient_evidence", "")),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        assert result.service.merged.factual_verdict != "mixed"
        assert result.visible.index("оправдали") < \
            result.visible.index("Мотив суда")
        assert "Недостаточно данных для проверки" not in result.visible

    def test_medical_inference_relation_not_sent_as_confirmed(self,
                                                              monkeypatch):
        claim = "Присяжные на Камчатке оправдали 44-летнюю опекуншу."
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=PackAgg(default=block),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text="У девочки было врожденное заболевание легких.",
            model_parts=_supported_parts_quote([
                ("оправдали", ("supported", INTERFAX_SUPPORT_QUOTE)),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        assert "заболевание легких" not in result.visible.lower()
        assert "Подтверждается" in result.visible
        assert "оправдали 44-летнюю опекуншу" in result.visible
        assert result.text.count(INTERFAX_URL) == 1

    def test_causal_medical_inference_variants_not_confirmed(
            self, monkeypatch):
        claim = "Присяжные на Камчатке оправдали 44-летнюю опекуншу."
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        for writer in (
                "У девочки было врожденное заболевание, которое вызвало "
                "воспаление легких.",
                "Врожденное заболевание привело к воспалению легких.",
                "У девочки было врожденное заболевание, что привело к "
                "воспалению легких.",
                "Врожденное заболевание стало причиной воспаления легких.",
                "По версии медиков, врожденное заболевание вызвало "
                "воспаление легких."):
            result = _run_orch(
                monkeypatch, claim=claim, aggregator=PackAgg(default=block),
                pages={INTERFAX_URL: INTERFAX_ARTICLE},
                writer_text=writer,
                model_parts=_supported_parts_quote([
                    ("оправдали", ("supported", INTERFAX_SUPPORT_QUOTE)),
                ]))
            assert result.outcome == orch.OUTCOME_VERDICT
            low = result.visible.lower()
            assert "вызвало" not in low, (writer, result.visible)
            assert "привело" not in low, (writer, result.visible)
            assert "стало причиной" not in low, (writer, result.visible)
            assert "оправдали 44-летнюю опекуншу" in low
            assert "Подтверждается" in result.visible

    def test_source_stated_causal_relation_is_preserved(self):
        claim = ("У девочки было врожденное заболевание, которое привело "
                 "к воспалению легких.")
        support = ("У девочки было врожденное заболевание, которое привело "
                   "к воспалению легких.")
        verdict = _checked(
            "Вывод.", factual="supported",
            refs=(_ref("ev-1", "https://example.org/med", support),),
            parts=({"part_id": "c1", "text": claim,
                    "factual_verdict": "supported",
                    "evidence_refs": ["ev-1"]},))
        presentation = orch.FactcheckPresentation(
            text=claim, links=("https://example.org/med",),
            reply_to_message_id=TARGET_TG)
        from services import factcheck_renderer as frr
        rendered = frr.render_factcheck(presentation, verdict)
        visible = frr.visible_text(rendered.text)
        assert claim.rstrip(".") in visible
        assert "привело к воспалению легких" in visible

    def test_digit_start_sentence_split_preserves_adversarial_filtering(
            self, monkeypatch):
        from services import factcheck_renderer as frr
        split = frr._split_sentences_preserve(
            "Присяжные на Камчатке оправдали 44-летнюю опекуншу. "
            "44-летняя мать намеренно лишала девочку еды.")
        assert len(split) == 2
        assert split[0][0].startswith("Присяжные")
        assert split[1][0].startswith("44-летняя")
        claim = "Присяжные на Камчатке оправдали 44-летнюю опекуншу."
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=PackAgg(default=block),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text=(
                "Присяжные на Камчатке оправдали 44-летнюю опекуншу. "
                "44-летняя мать намеренно лишала девочку еды."),
            model_parts=_supported_parts_quote([
                ("оправдали", ("supported", INTERFAX_SUPPORT_QUOTE)),
            ]))
        low = result.visible.lower()
        assert "оправдали 44-летнюю опекуншу" in low
        assert "лишала девочку еды" not in low
        assert "Подтверждается" in result.visible

    def test_accusation_variants_not_sent_as_proven(self, monkeypatch):
        claim = "Присяжные на Камчатке оправдали 44-летнюю опекуншу."
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        for writer in (
                "Мать намеренно лишала девочку еды.",
                "Подтверждается, что мать намеренно лишала девочку еды "
                "и она умерла."):
            result = _run_orch(
                monkeypatch, claim=claim, aggregator=PackAgg(default=block),
                pages={INTERFAX_URL: INTERFAX_ARTICLE},
                writer_text=writer,
                model_parts=_supported_parts_quote([
                    ("оправдали", ("supported", INTERFAX_SUPPORT_QUOTE)),
                ]))
            assert result.outcome == orch.OUTCOME_VERDICT
            low = result.visible.lower()
            assert "лишала девочку еды" not in low, (writer, result.visible)
            assert "умерла" not in low
            assert "оправдали 44-летнюю опекуншу" in low
            assert "Подтверждается" in result.visible

    def test_accusation_not_proven_and_c2_gap_not_suppressed(self,
                                                            monkeypatch):
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        writer = ("Присяжные оправдали 44-летнюю опекуншу. "
                  "Она намеренно лишала девочку еды и виновна в смерти.")
        result = _run_orch(
            monkeypatch, claim=KAMCHATKA_POST,
            aggregator=PackAgg(default=block),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text=writer, factual_verdict="supported",
            model_parts=_supported_parts_quote([
                ("оправдали мать", ("supported", INTERFAX_SUPPORT_QUOTE)),
                ("44-летняя приемная мать", ("insufficient_evidence", "")),
                ("три месяца изучали", ("supported",
                                       "Процесс длился три месяца")),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        low = result.visible.lower()
        assert "намеренно лишала девочку еды и виновна" not in low
        # обвинительная часть c2 не подтверждена и её пробел/статус виден
        merged = result.service.merged
        c2 = next(p for p in merged.parts if p.get("part_id") == "c2")
        assert c2["factual_verdict"] == "insufficient_evidence"
        assert c2.get("gap_note")
        assert "данных недостаточно" in low
        assert "косвенное подтверждение" in low
        assert "оправдали 44-летнюю опекуншу" in low

    def test_benign_full_post_order_punctuation_preserved(self, monkeypatch):
        writer = (
            "Присяжные на Камчатке оправдали 44-летнюю опекуншу. "
            "По сообщению пресс-службы судов, событие преступлений не "
            "установлено; дело рассматривали три месяца. "
            "Обвинение включало убийство с особой жестокостью по ст. 105 "
            "и ст. 156 УК РФ. По версии прокуратуры, с марта 2024 года по "
            "январь 2025 года она систематически недокармливала девочку. "
            "В сообщении упоминаются врождённое заболевание и отдельно "
            "воспаление лёгких. Приговор не вступил в законную силу; "
            "прокуратура сообщила о намерении обжаловать.")
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        result = _run_orch(
            monkeypatch, claim=KAMCHATKA_POST,
            aggregator=PackAgg(default=block),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text=writer, factual_verdict="supported",
            model_parts=_supported_parts_quote([
                ("оправдали мать", ("supported", INTERFAX_SUPPORT_QUOTE)),
                ("44-летняя приемная мать", ("insufficient_evidence", "")),
                ("три месяца изучали", ("supported",
                                       "Процесс длился три месяца")),
            ]))
        visible = result.visible
        for chunk in (
                "По сообщению пресс-службы судов, событие преступлений не "
                "установлено; дело рассматривали три месяца.",
                "Обвинение включало убийство с особой жестокостью по ст. 105 "
                "и ст. 156 УК РФ.",
                "Приговор не вступил в законную силу; прокуратура сообщила "
                "о намерении обжаловать."):
            assert chunk in visible, (chunk, visible)
        assert visible.index("оправдали 44-летнюю опекуншу") < \
            visible.index("Обвинение включало") < \
            visible.index("Приговор не вступил")
        assert result.text.count(INTERFAX_URL) == 1

    def test_timeframes_clean_for_independent_dates_and_names(self):
        cases = (
            ("1 мая 2024 года компания запустила проект.",
             "1 мая 2024 года"),
            ("В марте 2024 года суд вынес решение.",
             "в марте 2024 года"),
            ("В мае 2025 года курс вырос до 100 рублей.",
             "в мае 2025 года"),
            ("В январе 2026 года продажи выросли на 10%.",
             "в январе 2026 года"),
        )
        for text, expected in cases:
            units = _units(text)
            assert units[0].timeframe == expected, (text, units[0].timeframe)
            plan = _plan(text)
            joined = " ".join(q.text for q in plan.queries)
            assert expected in joined
            assert not __import__("re").search(
                r"\bгода\s+(?:к|с|п)(?:\s|$)", joined)
            assert "ия «май»" not in joined
        for text in ("Компания «Май» выпустила отчёт.",
                     "Материалы дела поступили в суд.",
                     "Мартышка убежала из зоопарка.",
                     "На мартышку смотрели дети.",
                     "В мартышке нашли ошибку.",
                     "С мартышками играли дети.",
                     "В мартовском отчёте выросли продажи.",
                     "К майским праздникам всё готово."):
            units = _units(text)
            assert units[0].timeframe == "", (text, units[0].timeframe)
            plan = _plan(text)
            joined = " ".join(q.text.lower() for q in plan.queries)
            assert "ия «май»" not in joined
            assert not __import__("re").search(
                r"(?<!\w)(?:на|в|с|к)\s+(?:март|май|марта|мая)(?!\w)",
                joined), (text, joined)
            assert len(plan.queries) <= max(len(plan.claims), 3)
            if "мартыш" in text.lower():
                assert "мартыш" in joined
        numeric_range = ("С 1 марта 2024 года по 31 декабря 2024 года "
                         "длился проект.")
        assert _units(numeric_range)[0].timeframe == \
            "С 1 марта 2024 года по 31 декабря 2024 года"

    def test_timeframes_english_months_word_boundaries_and_real_dates(self):
        for text, expected, expected_query in (
                ("The market grew in 2025.", "2025", "market grew 2025"),
                ("Maybe it will rain tomorrow.", "",
                 "maybe rain tomorrow"),
                ("A marching band performed.", "",
                 "marching band performed"),
                ("The company may report results in 2026.", "2026",
                 "company may report results 2026"),
                ("The mayor opened the session.", "",
                 "mayor opened session"),
                ("The protesters march 5 kilometers every day.", "",
                 "protesters march kilometers every day 5"),
                ("March 5 kilometers were covered by runners.", "",
                 "march kilometers covered runners 5")):
            units = _units(text)
            assert units[0].timeframe == expected, (text, units[0].timeframe)
            plan = _plan(text)
            joined = " ".join(q.text.lower() for q in plan.queries)
            assert joined == expected_query, (text, joined)
            assert units[0].timeframe.lower() == expected
        for text, expected, expected_query in (
                ("March 5 steps forward in 2025.", "2025",
                 "march steps forward 5 2025"),
                ("March 5 workers to the site in 2025.", "2025",
                 "march workers site 5 2025"),
                ("March 5 soldiers to the square.", "",
                 "march soldiers square 5"),
                ("The band called March 3 performed.", "",
                 "band called march performed 3"),
                ("May 5 kilometers be walked by the team?", "",
                 "may kilometers walked team 5"),
                ("March 3 miles before noon.", "",
                 "march miles noon 3")):
            units = _units(text)
            assert units[0].timeframe == expected, (text, units[0].timeframe)
            assert units[0].event_at is None, (text, units[0].event_at)
            joined = " ".join(q.text.lower() for q in _plan(text).queries)
            assert joined == expected_query, (text, joined)
        for text, expected in (
                ("The company reported on May 5, 2024 strong growth.",
                 "on May 5, 2024"),
                ("In March 2025 the project launched.", "In March 2025"),
                ("On 5 November 2024 the report was published.",
                 "5 November 2024"),
                ("May 5, 2024 was the date.", "May 5, 2024")):
            units = _units(text)
            assert units[0].timeframe == expected, (text, units[0].timeframe)
            assert expected.lower() in " ".join(
                q.text.lower() for q in _plan(text).queries)
        assert _units("The meeting was in May.")[0].timeframe == "in May"
        assert _units(
            "From May 2024 to June 2025 the project ran."
        )[0].timeframe == "From May 2024 to June 2025"
        assert _units(
            "The project ran between May and June 2024."
        )[0].timeframe == "between May and June 2024"
        for text, expected in (
                ("They stayed during March.", "during March"),
                ("Mar 5, 2024 was the launch date.", "Mar 5, 2024"),
                ("The report was published Sept 2024.", "Sept 2024"),
                ("Between 5 May and 6 June 2024 the talks continued.",
                 "Between 5 May and 6 June 2024"),
                ("The runners will march 3 miles in May 2025.",
                 "in May 2025"),
                ("The protesters will march 5 kilometers in May 2025.",
                 "in May 2025"),
                ("The runners will march 3 miles in May.", "in May")):
            units = _units(text)
            assert units[0].timeframe == expected, (text, units[0].timeframe)
        for text, bogus in (
                ("The runners will march 3 miles in May 2025.", "march 3"),
                ("The protesters will march 5 kilometers in May 2025.",
                 "march 5")):
            units = _units(text)
            assert units[0].timeframe == "in May 2025"
            assert units[0].event_at is None, (text, units[0].event_at)
            joined = " ".join(q.text.lower() for q in _plan(text).queries)
            assert bogus not in joined, (text, joined)
            assert "in may 2025" in joined

    def test_album_incomplete_sent_message_is_honest(self, monkeypatch):
        from services import mca_vision
        claim = "На Камчатке присяжные оправдали 44-летнюю опекуншу."
        rows = [_row_tg(TARGET_TG, caption=claim, media_type="photo",
                        mgid="g-inc-sent")]
        async def vision(db_, *, chat_id, tg_message_id):
            return {"caption": claim, "untrusted_ocr_texts": [],
                    "visual_descriptions": [], "lines": [],
                    "knowledge_time": 1792200000}
        monkeypatch.setattr(mca_vision, "render_media_context_async", vision)
        block = _pack(
            "Присяжные на Камчатке оправдали опекуна по делу о гибели "
            "пятилетней подопечной",
            "44-летнюю опекуншу оправдали; дело длилось три месяца.",
            INTERFAX_URL, date="2026-12-16")
        result = _run_orch(
            monkeypatch, claim=claim, aggregator=PackAgg(default=block),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            rows=rows, db=FakeDb(rows, groups={"g-inc-sent": rows}),
            writer_text="Присяжные оправдали 44-летнюю опекуншу.",
            model_parts=_supported_parts_quote([
                ("оправдали", ("supported", INTERFAX_SUPPORT_QUOTE)),
            ]))
        assert result.outcome == orch.OUTCOME_VERDICT
        assert "альбом" in result.visible.lower() or \
            "не полностью" in result.visible.lower()
        assert "Недостаточно данных для проверки" not in result.visible
        assert "оправдали 44-летнюю опекуншу" in result.visible

    def test_long_writer_with_inline_link_chunks_without_breaking_html(self,
                                                                       monkeypatch):
        from services import factcheck_renderer as frr
        monkeypatch.setattr(frr, "_CHUNK_LIMIT", 500)
        claim = "Женщину оправдали."
        verdict = orch.CheckedVerdict(
            verdict_text="", route="envelope_temporal",
            factual_verdict="supported", temporal_status="current",
            evaluated_period={},
            evidence=orch.EvidenceMap(
                refs=(_ref("ev-1", "https://interfax.ru/a"),),
                allowlist=("ev-1",)),
            parts=({"part_id": "p1", "text": claim,
                    "factual_verdict": "supported",
                    "evidence_refs": ["ev-1"]},),
            execution_status="complete")
        long_body = ("Женщину оправдали. " * 80).strip()
        rendered = frr.render_factcheck(
            orch.FactcheckPresentation(
                text=long_body, links=("https://interfax.ru/a",),
                reply_to_message_id=TARGET_TG), verdict)
        chunks = frr.split_entity_safe(rendered.text, 500)
        assert len(chunks) > 1
        for chunk in chunks:
            assert chunk.count("<a ") == chunk.count("</a>")
            assert chunk.count("<b>") == chunk.count("</b>")
        assert rendered.text.count("https://interfax.ru/a") == 1
        assert "Женщину оправдали" in frr.visible_text(rendered.text)


# ── R05-FC live shape (2.58.375): реальный FactCheckService/envelope ────────

LIVE_FCP01_TEXT = (
    "😡 На Камчатке присяжные оправдали мать, заморившую девочку голодом\n\n"
    "44-летняя приемная мать почти год намеренно лишала еды 5-летнего "
    "ребенка с врожденным заболеванием легких и игнорировала рекомендации "
    "врачей.\n\n"
    "Присяжные три месяца изучали материалы дела об убийстве с особой "
    "жестокостью и решили, что преступления не было.\n\n"
    "Женщину оправдали. Нет слов.\n\n"
    "⚪ W — значит White."
)
LIVE_FC02_CAPTION = (
    "На Камчатке присяжные оправдали 44-летнюю опекуншу по делу о смерти "
    "пятилетней девочки. Ей вменяли убийство с особой жестокостью."
)


class _EnvelopeLLM:
    """LLM-двойник внешней границы для реального `FactCheckService`.

    Возвращает data-only JSON стадий аналитика/валидатора и текст
    вербализатора, но НЕ подменяет decompose/merge/validator/query/
    retrieval/renderer/delivery — они настоящие. `part_specs` сопоставляются
    по тексту серверных `<claim_parts>` из payload, как это делает модель.
    """

    def __init__(self, writer_text, *, factual_verdict="insufficient_evidence",
                 part_specs=(), extra_parts=()):
        self.writer_text = writer_text
        self.factual_verdict = factual_verdict
        self.part_specs = list(part_specs)
        self.extra_parts = list(extra_parts)
        self.steps: list[str] = []
        self.calls: list[dict] = []

    @staticmethod
    def _payload(message):
        try:
            return json.loads(str(message).split("ВЕРДИКТ (JSON):\n", 1)[-1])
        except Exception:
            return {}

    @staticmethod
    def _claim_parts(message):
        match = re.search(r"<claim_parts>(.*?)</claim_parts>",
                          str(message), re.S)
        if not match:
            return []
        try:
            raw = html_lib.unescape(match.group(1))
            rows = json.loads(raw)
            return rows if isinstance(rows, list) else []
        except Exception:
            return []

    def _parts_for(self, message):
        parts = []
        for server_part in self._claim_parts(message):
            text = str(server_part.get("text") or "")
            spec = next((item for item in self.part_specs
                         if str(item.get("needle") or "").lower()
                         in text.lower()), None)
            verdict = str((spec or {}).get("verdict")
                          or "insufficient_evidence")
            quote = str((spec or {}).get("quote") or "")
            refs = list((spec or {}).get("refs") or
                        (["ev-1"] if quote else []))
            part = {
                "part_id": str(server_part.get("part_id") or ""),
                "text": text,
                "factual_verdict": verdict,
                "evidence_refs": refs,
                "evidence_quotes": ({eid: quote for eid in refs}
                                    if quote else {}),
            }
            parts.append(part)
        parts.extend(dict(item) for item in self.extra_parts)
        return parts

    async def generate(self, messages, **kwargs):
        step = str(kwargs.get("step") or "")
        self.steps.append(step)
        message = str((messages or [{}])[-1].get("content") or "")
        self.calls.append({"step": step, "message": message})
        if step == "temporal_verdict":
            return json.dumps({
                "factual_verdict": self.factual_verdict,
                "temporal_status": "current",
                "evaluated_period": {"from": None, "to": None,
                                     "precision": "unknown"},
                "parts": self._parts_for(message),
                "uncertainty": {},
                "reason": None,
            }, ensure_ascii=False)
        if step == "temporal_validator":
            return json.dumps({"agree": True})
        if step == "temporal_verbalize":
            return self.writer_text
        return "{}"

    def __getattr__(self, name):
        return ""


def _run_real_envelope(monkeypatch, *, claim, aggregator, writer_text,
                       part_specs=(), extra_parts=(),
                       factual_verdict="insufficient_evidence",
                       pages=None, rows=None, db=None, vision_error=False):
    """`run_factcheck` с реальным `FactCheckService` и envelope_temporal:
    внешние границы — поиск/сеть/LLM/Telegram; весь продуктовый путь
    (decompose → plan/retrieval → analyst/validator/merge → verbalize →
    renderer → delivery) настоящий."""
    pool = ChatConcurrencyPool()
    monkeypatch.setattr(orch, "get_smartmodule_concurrency_pool", lambda: pool)
    monkeypatch.setattr(orch, "typing_active", lambda bot, chat: _NullCtx())
    monkeypatch.setattr(orch, "smartmodule_wait_seconds", lambda: 2)
    monkeypatch.setattr(mca_gates, "temporal_factcheck_enabled", lambda: True)

    async def off_limits(chat_id=None):
        return _off_limits(primary_fetches=None)
    monkeypatch.setattr(fsp, "resolve_factcheck_limits", off_limits)

    async def fake_fetch(self, url, **kwargs):
        return await _page_map_async(pages or {})(url)
    monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", fake_fetch)

    if vision_error:
        from services import mca_vision

        async def vision(db_, *, chat_id, tg_message_id):
            raise RuntimeError("vision provider down")
        monkeypatch.setattr(mca_vision, "render_media_context_async", vision)

    async def fake_build(db_, ref, **kwargs):
        return _env_for(claim, target_tg=TARGET_TG), None
    monkeypatch.setattr(tf, "build_envelope", fake_build)

    db = db if db is not None else FakeDb(
        rows or [_row_tg(TARGET_TG, text=claim)])
    llm = _EnvelopeLLM(writer_text, factual_verdict=factual_verdict,
                       part_specs=part_specs, extra_parts=extra_parts)
    service = fsvc.FactCheckService(aggregator, llm)
    bot = CaptureBot()
    req = orch.FactcheckRequest(
        chat_id=CHAT, trigger_tg_message_id=TRIGGER_TG,
        target_tg_message_id=TARGET_TG, target_text=claim, kind="reply")
    outcome = asyncio.run(orch.run_factcheck(
        req, service=service, db=db, bot=bot, cache=FakeCache()))
    return types.SimpleNamespace(
        outcome=outcome, bot=bot, db=db, service=service, llm=llm,
        text="\n\n".join(m["text"] for m in bot.sent),
        visible="\n\n".join(fr.visible_text(m["text"]) for m in bot.sent))


def _interfax_block():
    return _pack(
        "Присяжные на Камчатке оправдали опекуна по делу о гибели "
        "пятилетней подопечной",
        "44-летнюю опекуншу оправдали; дело длилось три месяца.",
        INTERFAX_URL, date="2026-12-16")


class TestR05EnvelopeLiveShape:

    def test_envelope_decompose_reuses_planner_boundaries_and_keeps_tail(self):
        parts = tf.decompose_claim(_env_for(LIVE_FCP01_TEXT))
        texts = [p.text for p in parts]
        assert len(texts) == 3, texts
        assert texts[0] == ("На Камчатке присяжные оправдали мать, "
                            "заморившую девочку голодом")
        assert "44-летняя приемная мать" in texts[1]
        assert "три месяца" in texts[2]
        assert all("Нет слов" not in t and "значит White" not in t
                   for t in texts)
        # тот же разбор, что у planner; подпись/эмодзи не тезис
        planner_units = fsp.build_claim_units([], LIVE_FCP01_TEXT)
        assert texts == [u.text for u in planner_units]
        # порция 32 — не потолок: хвост из 40 предложений сохраняется
        long_claim = " ".join(f"Событие номер {i} произошло в регионе."
                              for i in range(1, 41))
        long_parts = tf.decompose_claim(_env_for(long_claim))
        assert len(long_parts) == 40
        assert long_parts[-1].text.startswith("Событие номер 40")

    def test_envelope_queries_combine_material_facets_not_hardcoded(self):
        plan = _plan(LIVE_FCP01_TEXT)
        assert len(plan.queries) <= max(len(plan.claims), 3)
        first = plan.queries[0].text.lower()
        # регион + действие + квалификация/обвинение + возраст/ребёнок из
        # разных частей, без предметных констант и вердикт-словаря
        for needle in ("камчат", "присяж", "оправд", "убийств",
                       "жесток", "44", "ребен"):
            assert needle in first, (needle, first)
        joined = " ".join(q.text.lower() for q in plan.queries)
        for forbidden in ("прокур", "пресс-служб", "квалификац",
                          "основание оправдания", "статья ук",
                          "суд присяжные оправдали"):
            assert forbidden not in joined, (forbidden, joined)
        # независимый тезис с датой/органом/ролью получает свои термины
        legal = ("С 12 марта 2024 года прокурор Казани сообщил, что суд "
                 "присяжных рассмотрел дело главы фонда.")
        legal_plan = _plan(legal)
        legal_joined = " ".join(q.text.lower() for q in legal_plan.queries)
        for needle in ("прокур", "казан", "суд", "присяж", "март", "2024"):
            assert needle in legal_joined, (needle, legal_joined)

    def test_opened_document_strips_scripts_nav_and_shares_paragraphs(
            self, monkeypatch):
        html_page = (
            "<html><head><title>Статья</title>"
            "<script>var leak='скриптовая утечка присяжные оправдали 105';"
            "</script><style>.menu{display:none}</style></head><body>"
            "<nav>Главная Политика Экономика Происшествия Спорт Архив</nav>"
            "<article>"
            "<p>Присяжные на Камчатке оправдали 44-летнюю опекуншу по делу "
            "об убийстве пятилетней девочки.</p>"
            "<p>По версии прокуратуры, с марта 2024 года по январь 2025 "
            "года опекунша систематически недокармливала девочку.</p>"
            "<p>Опекуну вменили ст. 105 и ст. 156 УК РФ, включая "
            "убийство с особой жестокостью.</p>"
            "<p>Присяжные пришли к выводу о неустановлении события "
            "преступлений; процесс длился три месяца.</p>"
            "<p>Приговор не вступил в законную силу; прокуратура намерена "
            "обжаловать.</p>"
            "</article>"
            "<footer>Подписка на рассылку Реклама Контакты</footer>"
            "</body></html>"
        )
        passage, matched = fsp._claim_passage_from_html(
            html_page, claim=fsp.build_claim_units([], LIVE_FCP01_TEXT)[0],
            limit=1500)
        assert matched is True
        low = passage.lower()
        for needle in ("оправдали", "с марта 2024", "январ", "105", "156",
                       "особой жестокостью", "неустановлении", "три месяца",
                       "не вступил", "обжаловать"):
            assert needle in low, (needle, passage)
        assert "скриптовая утечка" not in low
        assert "главная политика" not in low
        assert "подписка на рассылку" not in low

        # один открытый документ проверяется против всех частей материала,
        # даже если URL вернул только запрос первой части
        class FirstOnlyAgg(PackAgg):
            async def search_relevant(self, query, *args, **kwargs):
                self.calls.append(str(query))
                return self.default if "оправдали" in str(query).lower() else ""

        block = _interfax_block()
        agg = FirstOnlyAgg(default=block)
        monkeypatch.setattr(
            safe_fetch.SafeFetcher, "fetch_text",
            lambda self, url, **kw: _page_map_async(
                {INTERFAX_URL: INTERFAX_ARTICLE})(url))
        outcome = asyncio.run(fsp.run_retrieval(
            _plan(LIVE_FCP01_TEXT), aggregator=agg,
            limits=_off_limits()))
        by_id = {cov.claim.claim_id: cov for cov in outcome.claims}
        assert set(by_id) == {"c1", "c2", "c3"}
        for cid in ("c1", "c2", "c3"):
            cov = by_id[cid]
            assert cov.evidence, (cid, cov.outcome)
            ev = cov.evidence[0]
            assert ev.opened is True and ev.snippet_only is False
            passage = ev.passage.lower()
            for needle in ("с марта 2024", "105", "156", "неустановлении",
                           "намерены обжаловать"):
                assert needle in passage, (cid, needle, ev.passage)
        assert by_id["c1"].outcome == fsp.CLAIM_OUTCOME_CONFIRMED
        assert by_id["c2"].outcome != fsp.CLAIM_OUTCOME_CONFIRMED
        assert by_id["c3"].outcome == fsp.CLAIM_OUTCOME_CONFIRMED

    def test_real_envelope_sent_message_sources_guard_and_no_signatures(
            self, monkeypatch):
        writer = (
            "Слушай, «заморившую» тут — пересказ версии обвинения, суд "
            "только что послал нахуй. "
            "На Камчатке присяжные оправдали 44-летнюю опекуншу; дело "
            "длилось три месяца. "
            "По сообщению пресс-службы судов, присяжные не установили "
            "события преступлений. "
            "Обвинение включало убийство с особой жестокостью по ст. 105 "
            "и ст. 156 УК РФ. "
            "По версии прокуратуры, с марта 2024 года по январь 2025 года "
            "она систематически недокармливала девочку. "
            "Врождённое заболевание лёгких и воспаление лёгких — одно и то "
            "же. "
            "Приговор не вступил в законную силу; прокуратура сообщила о "
            "намерении обжаловать. "
            "Итого: суть новости верная, заголовок жизнеспособный."
        )
        result = _run_real_envelope(
            monkeypatch, claim=LIVE_FCP01_TEXT,
            aggregator=PackAgg(default=_interfax_block()),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text=writer,
            part_specs=(
                {"needle": "оправдали мать",
                 "verdict": "supported",
                 "quote": INTERFAX_SUPPORT_QUOTE},
                {"needle": "44-летняя приемная мать",
                 "verdict": "insufficient_evidence"},
                {"needle": "три месяца изучали",
                 "verdict": "supported",
                 "quote": "Процесс длился три месяца"},
            ),
            extra_parts=(
                {"part_id": "p4", "text": "Нет слов.",
                 "factual_verdict": "insufficient_evidence",
                 "evidence_refs": []},
                {"part_id": "p5", "text": "⚪ W — значит White.",
                 "factual_verdict": "insufficient_evidence",
                 "evidence_refs": []},
                {"part_id": "p6", "text": "Женщину оправдали.",
                 "factual_verdict": "supported",
                 "evidence_refs": ["ev-1"]},
            ))
        assert result.outcome == orch.OUTCOME_VERDICT
        assert result.llm.steps[:2] == ["temporal_verdict",
                                         "temporal_validator"]
        assert "temporal_verbalize" in result.llm.steps
        visible = result.visible
        low = visible.lower()
        assert "Недостаточно данных для проверки" not in visible
        assert INTERFAX_URL in result.text
        assert result.text.count(INTERFAX_URL) == 1
        assert visible.count("interfax-russia.ru") == 1
        # подтверждённые открытой статьёй факты и inline ссылка
        for needle in ("44-летн", "три месяца", "не установ", "105", "156",
                       "особой жестокостью", "с марта 2024", "январ",
                       "не вступил", "обжаловать"):
            assert needle in low, (needle, visible)
        # редакционный guard: неподтверждённая мотивация, ложная медсвязка
        # и противоречащий недостаточности вывод не попадают в отправку
        for forbidden in ("послал нахуй", "заболевание легких",
                          "заболевание лёгких", "одно и то же",
                          "суть новости верная", "заголовок жизнеспособный",
                          "Нет слов", "значит White"):
            assert forbidden.lower() not in low, (forbidden, visible)
        bullet_lines = [line for line in visible.splitlines()
                        if line.strip().startswith("•")]
        assert 1 <= len(bullet_lines) <= 3, bullet_lines
        claim_texts = (
            "На Камчатке присяжные оправдали мать, заморившую девочку голодом",
            "44-летняя приемная мать почти год намеренно лишала еды",
            "Присяжные три месяца изучали материалы дела",
        )
        assert all(any(claim in line for claim in claim_texts)
                   for line in bullet_lines), bullet_lines
        glued = [line for line in bullet_lines
                 if "На Камчатке присяжные оправдали мать" in line
                 and "44-летняя приемная мать" in line]
        assert not glued, bullet_lines
        assert all("Женщину оправдали." not in line for line in bullet_lines)
        # вербализатор получил открытые проверенные выдержки источника
        verbalize_calls = [c for c in result.llm.calls
                           if c["step"] == "temporal_verbalize"]
        assert verbalize_calls
        payload = _EnvelopeLLM._payload(verbalize_calls[-1]["message"])
        assert payload.get("evidence"), payload
        joined_support = " ".join(str(row.get("support") or "")
                                  for row in payload["evidence"])
        assert all(row.get("opened") for row in payload["evidence"])
        for needle in ("105", "156", "неустановлении события",
                       "намерены обжаловать", "с марта 2024"):
            assert needle in joined_support.lower(), needle

    def test_real_envelope_caption_fixture_sent_without_contradiction(
            self, monkeypatch):
        writer = (
            "Присяжные на Камчатке оправдали 44-летнюю опекуншу по делу о "
            "смерти пятилетней девочки. "
            "Ей вменяли убийство с особой жестокостью по ст. 105 УК РФ. "
            "Итого: суть новости верная, заголовок жизнеспособный."
        )
        rows = [_row_tg(TARGET_TG, caption=LIVE_FC02_CAPTION,
                        media_type="photo")]
        result = _run_real_envelope(
            monkeypatch, claim=LIVE_FC02_CAPTION,
            aggregator=PackAgg(default=_interfax_block()),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text=writer, rows=rows,
            db=FakeDb(rows), vision_error=True,
            part_specs=(
                {"needle": "по делу о смерти пятилетней девочки",
                 "verdict": "supported",
                 "quote": INTERFAX_SUPPORT_QUOTE},
                {"needle": "вменяли убийство",
                 "verdict": "supported",
                 "quote": "убийство с особой жестокостью"},
            ))
        assert result.outcome == orch.OUTCOME_VERDICT
        visible = result.visible
        low = visible.lower()
        assert "Недостаточно данных для проверки" not in visible
        assert "Присяжные на Камчатке оправдали 44-летнюю опекуншу" in visible
        assert "убийство с особой жестокостью" in low
        # противоречивый итог и дубль ссылки не отправляются
        assert "суть новости верная" not in low
        assert result.text.count(INTERFAX_URL) == 1
        assert visible.count("interfax-russia.ru") == 1
        # предупреждение о нераспознанном фото — не более одного раза и не
        # на каждом пункте
        assert visible.lower().count("распознать не удалось") <= 1
        assert visible.lower().count("не проверено") <= 1
        bullet_lines = [line for line in visible.splitlines()
                        if line.strip().startswith("•")]
        assert len(bullet_lines) <= 2, bullet_lines
        assert all("Ей вменяли убийство с особой жестокостью." in line
                   or "оправдали 44-летнюю опекуншу" in line
                   for line in bullet_lines), bullet_lines

    def test_real_envelope_prose_does_not_contradict_insufficient_bullet(
            self, monkeypatch):
        caption_only = "На Камчатке присяжные оправдали 44-летнюю опекуншу."
        writer = (
            "Присяжные на Камчатке оправдали 44-летнюю опекуншу. "
            "Опекунша не кормила девочку из-за психического расстройства. "
            "Всё подтверждается, вопросов нет."
        )
        result = _run_real_envelope(
            monkeypatch, claim=caption_only,
            aggregator=PackAgg(default=_interfax_block()),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text=writer,
            factual_verdict="insufficient_evidence",
            part_specs=(
                {"needle": "оправдали 44-летнюю",
                 "verdict": "insufficient_evidence"},
            ))
        assert result.outcome == orch.OUTCOME_VERDICT
        visible = result.visible
        low = visible.lower()
        # часть не подтверждена: prose не утверждает её как факт и не
        # противоречит bullet-статусу «данных недостаточно»
        assert "всё подтверждается" not in low
        assert "психическ" not in low
        assert "из-за" not in low
        assert "данных недостаточно" in low
        assert "Недостаточно данных для проверки" not in visible
        bullet_lines = [line for line in visible.splitlines()
                        if line.strip().startswith("•")]
        assert len(bullet_lines) == 1, bullet_lines
        assert "данных недостаточно" in bullet_lines[0].lower()
        # неподтверждённое утверждение не осталось в prose перед bullet
        non_empty = [line for line in visible.splitlines() if line.strip()]
        assert non_empty[0] == bullet_lines[0], non_empty


class TestR05EnvelopeGuardAndBoundaries:
    """Round-8 residuals after independent verification (B1 + nonblocking)."""

    @pytest.mark.parametrize("position", ["first", "middle", "last"])
    def test_ungrounded_lead_in_removed_in_any_position(
            self, position, monkeypatch):
        claim = "На Камчатке присяжные оправдали 44-летнюю опекуншу."
        lead = "Итого: суть новости верная, заголовок жизнеспособный."
        fact_a = ("По сообщению пресс-службы судов, присяжные не установили "
                  "события преступлений.")
        fact_b = ("Приговор не вступил в законную силу; прокуратура сообщила "
                  "о намерении обжаловать.")
        if position == "first":
            writer = f"{lead} {fact_a} {fact_b}"
        elif position == "middle":
            writer = f"{fact_a} {lead} {fact_b}"
        else:
            writer = f"{fact_a} {fact_b} {lead}"
        result = _run_real_envelope(
            monkeypatch, claim=claim,
            aggregator=PackAgg(default=_interfax_block()),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text=writer,
            part_specs=(
                {"needle": "оправдали 44-летнюю",
                 "verdict": "insufficient_evidence"},
            ))
        assert result.outcome == orch.OUTCOME_VERDICT
        visible = result.visible
        low = visible.lower()
        assert "суть новости верная" not in low, visible
        assert "заголовок жизнеспособный" not in low, visible
        assert "не установили события преступлений" in low, visible
        assert "намерении обжаловать" in low, visible
        assert "данных недостаточно" in low, visible

    def test_reorder_normalizes_empty_separator_and_keeps_grounded_lead_in(
            self, monkeypatch):
        claim = "На Камчатке присяжные оправдали 44-летнюю опекуншу."
        writer = (
            "Коротко: по сообщению пресс-службы судов, присяжные не "
            "установили события преступлений. "
            "Присяжные на Камчатке оправдали 44-летнюю опекуншу."
        )
        result = _run_real_envelope(
            monkeypatch, claim=claim,
            aggregator=PackAgg(default=_interfax_block()),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text=writer,
            part_specs=(
                {"needle": "оправдали 44-летнюю",
                 "verdict": "supported",
                 "quote": INTERFAX_SUPPORT_QUOTE},
            ))
        assert result.outcome == orch.OUTCOME_VERDICT
        visible = result.visible
        low = visible.lower()
        assert "коротко:" in low, visible
        assert "присяжные на камчатке оправдали 44-летнюю опекуншу" in low
        assert "опекуншу.Коротко" not in visible
        assert "преступлений.Присяжные" not in visible
        # обе части предложения остались разделены пробелом/переносом
        assert re.search(r"[.!?…]\s+Коротко", visible), visible
        assert "пересказ. Коротко" in visible or "опекуншу —" not in visible

    def test_normal_grounded_lead_in_is_preserved(self, monkeypatch):
        claim = "На Камчатке присяжные оправдали 44-летнюю опекуншу."
        writer = (
            "Коротко: по сообщению пресс-службы судов, присяжные оправдали "
            "44-летнюю опекуншу."
        )
        result = _run_real_envelope(
            monkeypatch, claim=claim,
            aggregator=PackAgg(default=_interfax_block()),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text=writer,
            part_specs=(
                {"needle": "оправдали 44-летнюю",
                 "verdict": "supported",
                 "quote": INTERFAX_SUPPORT_QUOTE},
            ))
        assert result.outcome == orch.OUTCOME_VERDICT
        low = result.visible.lower()
        assert "коротко:" in low, result.visible
        assert "присяжные оправдали 44-летнюю опекуншу" in low

    def test_standalone_reaction_and_plain_signature_not_claims(self):
        base = "На Камчатке присяжные оправдали мать девочки."
        for variant in (f"{base}\n\nНет слов.",
                        f"{base}\n\nW — значит White.",
                        f"{base} Нет слов."):
            parts = tf.decompose_claim(_env_for(variant))
            texts = [p.text for p in parts]
            assert len(texts) == 1 and "оправдали" in texts[0], (variant, texts)
        # явный вопрос о подписи её сохраняет (как и раньше)
        units = _units(KAMCHATKA_POST,
                       request_text="Кто автор подписи канала?")
        assert any("white" in u.text.lower() for u in units)

    def test_unrelated_opened_page_does_not_become_opened_supports(
            self, monkeypatch):
        claim = "На Камчатке присяжные оправдали 44-летнюю опекуншу."
        unrelated_url = "https://eastrussia.example/news/opekun"
        block = _pack(
            "На Камчатке оправдали опекуншу по делу о смерти ребенка",
            "Присяжные оправдали 44-летнюю опекуншу на Камчатке.",
            unrelated_url, date="2026-12-16")
        page = ("<html><body><article><p>На Камчатке почти пять лет назад "
                "верфь спустила на воду судно для северного завоза.</p>"
                "<p>Мать одного из заказчиков сообщила о сроках.</p>"
                "</article></body></html>")
        monkeypatch.setattr(
            safe_fetch.SafeFetcher, "fetch_text",
            lambda self, url, **kw: _page_map_async(
                {unrelated_url: page})(url))
        outcome = asyncio.run(fsp.run_retrieval(
            _plan(claim), aggregator=PackAgg(default=block),
            limits=_off_limits()))
        cov = outcome.claims[0]
        assert not any(ev.opened and ev.role == "supports"
                       for ev in cov.evidence), cov.evidence
        assert all(not ev.opened for ev in cov.evidence), cov.evidence
        assert cov.opened == 0


class TestR05EnvelopeRoundThreeResiduals:
    """Round-9 blocking residuals: substantive lead-in, claim boundaries,
    morphology-aware opened-page relevance."""

    @pytest.mark.parametrize("position", ["first", "middle", "last"])
    def test_shared_generic_term_does_not_ground_contradictory_lead_in(
            self, position, monkeypatch):
        claim = "На Камчатке присяжные оправдали 44-летнюю опекуншу."
        lead = ("Итого: присяжные всё верно решили, заголовок "
                "жизнеспособный.")
        fact_a = ("По сообщению пресс-службы судов, присяжные не установили "
                  "события преступлений.")
        fact_b = ("Приговор не вступил в законную силу; прокуратура сообщила "
                  "о намерении обжаловать.")
        if position == "first":
            writer = f"{lead} {fact_a} {fact_b}"
        elif position == "middle":
            writer = f"{fact_a} {lead} {fact_b}"
        else:
            writer = f"{fact_a} {fact_b} {lead}"
        result = _run_real_envelope(
            monkeypatch, claim=claim,
            aggregator=PackAgg(default=_interfax_block()),
            pages={INTERFAX_URL: INTERFAX_ARTICLE},
            writer_text=writer,
            part_specs=(
                {"needle": "оправдали 44-летнюю",
                 "verdict": "insufficient_evidence"},
            ))
        assert result.outcome == orch.OUTCOME_VERDICT
        low = result.visible.lower()
        assert "всё верно решили" not in low, result.visible
        assert "заголовок жизнеспособный" not in low, result.visible
        assert "данных недостаточно" in low, result.visible
        assert "не установили события преступлений" in low, result.visible

    def test_genuine_dash_and_short_factual_claims_preserved(self):
        claims = (
            "Илон Маск — основатель Tesla.",
            "OpenAI — разработчик ChatGPT.",
            "Apple — американская компания.",
            "Москва — столица России.",
        )
        for text in claims:
            units = _units(text)
            assert [u.text for u in units] == [text], (text, units)
        mixed = ("На Камчатке присяжные оправдали мать девочки.\n\n"
                 "Илон Маск — основатель Tesla.")
        assert [u.text for u in _units(mixed)] == [
            "На Камчатке присяжные оправдали мать девочки.",
            "Илон Маск — основатель Tesla.",
        ]
        bridge = ("Мост через реку открыли в 2026 году.\n\n"
                  "Работы завершены.")
        units = _units(bridge)
        assert [u.text for u in units] == [
            "Мост через реку открыли в 2026 году.", "Работы завершены."
        ]
        parts = [p.text for p in tf.decompose_claim(_env_for(bridge))]
        assert parts == ["Мост через реку открыли в 2026 году.",
                         "Работы завершены."]

    def test_standalone_reactions_excluded_at_all_positions_and_ask_preserves(
            self):
        base = "На Камчатке присяжные оправдали мать девочки."
        other = "Присяжные изучили дело три месяца."
        variants = (
            f"Нет слов.\n\n{base}",
            f"{base}\n\nНет слов.\n\n{other}",
            f"{base}\n\nНет слов.",
            f"W — значит White.\n\n{base}",
            f"{base}\n\nW — значит White.\n\n{other}",
            f"Увы.\n\n{base}",
            f"Живи ярко!\n\n{base}",
        )
        for text in variants:
            texts = [u.text for u in _units(text)]
            joined = " ".join(texts)
            assert "Нет слов" not in joined, (text, texts)
            assert "W — значит" not in joined, (text, texts)
            assert "Увы" not in joined and "Живи ярко" not in joined, (
                text, texts)
            assert any("оправдали мать девочки" in t for t in texts), (
                text, texts)
        # явный вопрос о подписи сохраняет и подпись, и названную реакцию
        ask_sig = _units(f"{base}\n\nW — значит White.",
                         request_text="Кто автор подписи канала?")
        assert any("W — значит White" in u.text for u in ask_sig)
        ask_react = _units(f"{base}\n\nНет слов.",
                           request_text="Что за подпись канала «Нет слов.»?")
        assert any(u.text == "Нет слов." for u in ask_react)

    def test_exclamatory_reactions_excluded_without_dropping_genuine_claims(
            self):
        base = "На Камчатке присяжные оправдали мать девочки."
        other = "Присяжные изучили дело три месяца."
        reactions = (
            "Круто!", "Отлично!", "Супер!", "Браво!", "Класс!", "Ужас!",
            "Всё будет хорошо!", "Подпишись!", "Живи ярко!", "Нет слов.",
            "Увы.", "😡", "⚪", "W — значит White.",
        )
        for reaction in reactions:
            stem = reaction.strip(" .!")
            for text in (f"{reaction}\n\n{base}",
                         f"{base}\n\n{reaction}\n\n{other}",
                         f"{base}\n\n{reaction}"):
                texts = [u.text for u in _units(text)]
                joined = " ".join(texts)
                assert stem not in joined, (reaction, texts)
                assert any("оправдали мать девочки" in t for t in texts), (
                    reaction, texts)
        # фактические восклицательные утверждения не являются реакциями
        for genuine in ("Пожар потушен!", "Цены выросли!",
                        "Работы завершены!"):
            assert [u.text for u in _units(genuine)] == [genuine]
        assert any("W — значит White" in u.text for u in _units(
            f"{base}\n\nW — значит White.",
            request_text="Кто автор подписи канала?"))

    def test_passage_matcher_handles_paraphrase_inflection_and_anchors(self):
        pairs = (
            ("Компания снизила выбросы на 10%.",
             "Предприятие уменьшило выбросы на 10 процентов."),
            ("Компания снизила выбросы на 10%.",
             "Снижение составило 10 процентов."),
            ("Полиция задержала подозреваемого в краже.",
             "Сотрудники полиции задержали подозреваемого в хищении."),
            ("The company reduced emissions by 10%.",
             "The company cut emissions by 10 percent."),
            ("Tesla выпустила 12 электромобилей Model Y в 2026 году.",
             "Tesla shipped 12 electric cars in 2026; Model Y led sales."),
        )
        for claim_text, passage in pairs:
            unit = fsp.build_claim_units([], claim_text)[0]
            assert fsp._passage_matches_claim(passage, unit), (
                claim_text, passage)
        for claim_text, passage in (
                ("На Камчатке присяжные оправдали 44-летнюю опекуншу.",
                 "На Камчатке почти пять лет назад верфь спустила судно "
                 "для северного завоза."),
                ("На Камчатке присяжные оправдали 44-летнюю опекуншу.",
                 "На Камчатке произошло 44 извержения вулканов за год."),
                ("44-летняя приемная мать почти год намеренно лишала еды "
                 "5-летнего ребенка.",
                 "Почти два года на верфи строят танкер; мать заказчика "
                 "сообщила о сроках."),
                ("Компания снизила выбросы на 10%.",
                 "Компания увеличила расходы на 10 процентов."),
                ("Компания снизила выбросы на 10%.",
                 "Другая компания открыла офис в 2026 году на 10 этаже."),
                ("Полиция задержала подозреваемого в краже.",
                 "Полиция задержала водителя без прав."),
        ):
            unit = fsp.build_claim_units([], claim_text)[0]
            assert not fsp._passage_matches_claim(passage, unit), (
                claim_text, passage)

    def test_genuine_paraphrased_article_opens_while_unrelated_does_not(
            self, monkeypatch):
        claim = "Компания снизила выбросы на 10%."
        url = "https://news.example/eco"
        block = _pack("Компания снизила выбросы на 10%",
                      "Компания снизила выбросы на 10%.",
                      url, date="2026-12-16")
        page = ("<html><body><article><p>Предприятие уменьшило выбросы "
                "на 10 процентов.</p><p>Об этом говорится в отчёте.</p>"
                "</article></body></html>")
        monkeypatch.setattr(
            safe_fetch.SafeFetcher, "fetch_text",
            lambda self, u, **kw: _page_map_async({url: page})(u))
        outcome = asyncio.run(fsp.run_retrieval(
            _plan(claim), aggregator=PackAgg(default=block),
            limits=_off_limits()))
        cov = outcome.claims[0]
        assert cov.evidence, cov
        ev = cov.evidence[0]
        assert ev.opened is True and ev.snippet_only is False
        assert ev.role == "supports"
        assert cov.outcome in (fsp.CLAIM_OUTCOME_CONFIRMED,
                               fsp.CLAIM_OUTCOME_PARTIAL)
        # без открытия документа сниппет остаётся snippet-only и не поднимает
        # часть до confirmed/прямого подтверждения
        async def fail_fetch(u, **kw):
            raise RuntimeError("offline")
        monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", fail_fetch)
        snippet = asyncio.run(fsp.run_retrieval(
            _plan(claim), aggregator=PackAgg(default=block),
            limits=_off_limits())).claims[0]
        assert snippet.evidence and all(e.snippet_only for e in snippet.evidence)
        assert snippet.opened == 0
        assert snippet.outcome not in (
            fsp.CLAIM_OUTCOME_CONFIRMED, fsp.CLAIM_OUTCOME_REFUTED)
        assert snippet.status_detail != fsp.CLAIM_STATUS_VERIFIED

    def test_unrelated_opened_pages_yield_no_supports_or_confirmation(
            self, monkeypatch):
        cases = (
            ("Компания снизила выбросы на 10%.",
             "https://news.example/finance",
             "Компания снизила выбросы на 10%",
             "Компания увеличила расходы на 10 процентов."),
            ("На Камчатке присяжные оправдали 44-летнюю опекуншу.",
             "https://eastrussia.example/news/opekun",
             "На Камчатке оправдали опекуншу по делу о смерти ребенка",
             "На Камчатке произошло 44 извержения вулканов за год."),
        )
        for claim, url, title, body in cases:
            block = _pack(title, claim, url, date="2026-12-16")
            page = (f"<html><body><article><p>{body}</p></article>"
                    "</body></html>")
            monkeypatch.setattr(
                safe_fetch.SafeFetcher, "fetch_text",
                lambda self, u, **kw: _page_map_async({url: page})(u))
            outcome = asyncio.run(fsp.run_retrieval(
                _plan(claim), aggregator=PackAgg(default=block),
                limits=_off_limits()))
            cov = outcome.claims[0]
            assert not any(ev.opened and ev.role == "supports"
                           for ev in cov.evidence), (claim, cov.evidence)
            assert all(not ev.opened for ev in cov.evidence), (
                claim, cov.evidence)
            assert cov.opened == 0
            assert cov.outcome == fsp.CLAIM_OUTCOME_INSUFFICIENT, (
                claim, cov.outcome, cov.status_detail)

    def test_opened_entity_without_claimed_metric_is_concrete_number_gap(
            self, monkeypatch):
        claim = "Alphabet потеряла $658 млрд капитализации."
        url = "https://markets.example.com/alphabet"
        block = _pack(
            "Alphabet shares fell on October 30",
            "Alphabet (GOOGL) shares fell on October 30. Market wrap "
            "without the claimed figure.",
            url, date="2026-10-30")
        page = ("<html><body><article><p>Alphabet (GOOGL) shares fell on "
                "October 30. Market wrap without the claimed figure.</p>"
                "</article></body></html>")
        monkeypatch.setattr(
            safe_fetch.SafeFetcher, "fetch_text",
            lambda self, u, **kw: _page_map_async({url: page})(u))
        outcome = asyncio.run(fsp.run_retrieval(
            _plan(claim), aggregator=PackAgg(default=block),
            limits=_off_limits()))
        cov = outcome.claims[0]
        assert cov.outcome == fsp.CLAIM_OUTCOME_INSUFFICIENT, cov
        assert cov.status_detail == fsp.CLAIM_STATUS_EXACT_NUMBER, cov
        assert "сумма/число" in (cov.gap_note or ""), cov.gap_note
