"""Evidence probes FC-TRUST-01 S0/S6 + FCT-222 (2026-11-29).

Запуск: на deployed-байтах 2.58.275 (`07eb6302d`, продукт = `8daef97c8`).

Что это: детерминированные пробы для строк без Approved-вердикта
(FCT-011, FCT-317, FCT-906, FCT-222). Продуктовые швы НЕ подменяются:
реально исполняются `build_retrieval_plan`/`run_retrieval`,
`_aggregate_factual_verdict`, `derive_execution_state`,
`_emit_claim_coverage` (эмиссия mca-события), `flush_events` (durable
запись), `build_presentation`, `render_factcheck`, `effective_meta`.

Двойники — только внешние границы, как в приёмочном харнессе S7:
поисковый провайдер (сеть), LLM-вердикт/Writer, сеть fetch. Тексты
пользователей не сохраняются: проба печатает только коды/хеши.

TEST-LIFECYCLE: EVIDENCE owner=FC-TRUST-01 slice=FCT-S0-S6-EVIDENCE
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import types
from pathlib import Path

import pytest

import services.factcheck_orchestrator as orch
import services.factcheck_planner as fsp
import services.factcheck_renderer as fr
import services.temporal_factcheck as tf
from services import mca_events
from services import search_aggregator as sa
from services.database import DatabaseService

from tests.test_fc_trust_acceptance import (
    PackAgg,
    _fake_envelope,
    _no_network,
    _pack,
    _page,
    _stage_chain,
)

REPO = Path(__file__).resolve().parents[6]

#: Четыре внешние ссылки контрольной базы FCT-011 и их уникальные маркеры.
CONTROL_URLS = (
    "https://tass.ru/obschestvo/28300527",
    "https://news.mail.ru/society/73034228/",
    "https://www.m24.ru/news/10112026/962365",
    "https://base.garant.ru/414931980/",
)
CONTROL_MARKERS = (
    "28300527", "73034228", "962365", "414931980",
    "m24.ru", "garant.ru", "news.mail.ru",
)

#: Продуктовые каталоги, которые импортируются рантаймом (F-E1: добавлены
#: tools/ и SmartModule/, чтобы ссылка не могла спрятаться вне services/).
PRODUCT_DIRS = ("services", "handlers", "config", "web", "tools", "SmartModule")

#: Каталоги, которые сканировать нельзя ни при каких условиях.
SKIP_DIR_NAMES = frozenset({
    ".git", "node_modules", "WorkspaceData", "plans", "__pycache__",
    ".venv", "venv", ".pytest_cache", ".mypy_cache", ".ruff_cache",
})

#: Верхний предел размера файла для чтения (крупные бинарники не сканируем).
MAX_SCAN_BYTES = 5 * 1024 * 1024


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _check_repo_layout() -> None:
    """F-E1: проба не имеет права работать на неверной структуре.

    Если `REPO` указывает не на корень репозитория (как было с `parents[5]`,
    попадавшим в `plans/`), скан молча возвращал `[]` и тест был вакуумным.
    Теперь отсутствие любого продуктового каталога — падение пробы.
    """
    assert (REPO / "services").is_dir(), f"REPO не корень репозитория: {REPO}"
    for name in PRODUCT_DIRS:
        assert (REPO / name).is_dir(), f"нет продуктового каталога: {name}"


def _product_files() -> list[Path]:
    """Все сканируемые продуктовые файлы (без plans/.git/node_modules/...)."""
    _check_repo_layout()
    files: list[Path] = []
    for name in PRODUCT_DIRS:
        for path in sorted((REPO / name).rglob("*")):
            if not path.is_file():
                continue
            if any(part in SKIP_DIR_NAMES
                   for part in path.relative_to(REPO).parts):
                continue
            try:
                if path.stat().st_size > MAX_SCAN_BYTES:
                    continue
            except OSError:
                continue
            files.append(path)
    return files


def _product_hits() -> list[dict]:
    """Точные вхождения маркеров контрольной базы в продуктовые файлы."""
    hits: list[dict] = []
    scanned = 0
    for path in _product_files():
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        scanned += 1
        low = text.lower()
        for marker in CONTROL_MARKERS:
            if marker.lower() in low:
                hits.append({"file": str(path.relative_to(REPO)),
                             "marker": marker})
    # Вакуумный скан (0 прочитанных файлов) — тоже падение: отсутствие
    # вхождений обязано быть результатом чтения, а не пустого списка.
    assert scanned >= 50, f"скан продуктов прочитал только {scanned} файлов"
    return hits


class SemanticProvider:
    """Граница поискового провайдера: пак только при смысловом совпадении.

    Возвращает историю, если запрос содержит ≥2 смысловых анкера клейма
    (каникулы/февраль/2027). Ни URL, ни id контрольной базы в условии нет:
    попадание возможно только по смыслу запроса.
    """

    def __init__(self, block: str, anchors: tuple[str, ...]):
        self.block = block
        self.anchors = anchors
        self.calls: list[str] = []

    async def search_relevant(self, query, max_symbols=None,
                              relevance_terms=None, timeout_budget=None,
                              trace=None):
        self.calls.append(str(query))
        low = str(query).lower()
        score = sum(1 for a in self.anchors if a in low)
        if score < 2:
            raise sa.AllSearchEnginesFailedException(
                "semantic", reason="empty_results")
        return self.block


# ══════════════════════════════════════════════════════════════════════════
# FCT-011: контрольная база из четырёх ссылок — не whitelist и не ответ
# ══════════════════════════════════════════════════════════════════════════

class TestFCT011ControlBase:
    def test_control_markers_absent_from_deployed_product(self):
        """Продовые байты не содержат четырёх ссылок/их id → это не whitelist
        поиска и не заранее заготовленный ответ.

        F-E1: скан обязан быть непустым и читать реальные файлы. Поэтому
        дополнительно проверяется sentinel — известный фрагмент продуктового
        кода, который доказывает, что чтение содержимого действительно идёт.
        """
        files = _product_files()
        planner = (REPO / "services" / "factcheck_planner.py")
        assert planner.is_file(), planner
        planner_text = planner.read_text(encoding="utf-8", errors="ignore")
        assert "limits.factcheck_search_text_chars" in planner_text
        hits = _product_hits()
        print("FCT011_SCAN=" + json.dumps({
            "repo": str(REPO),
            "dirs": list(PRODUCT_DIRS),
            "files_seen": len(files),
            "planner_bytes": len(planner_text),
        }, ensure_ascii=False, sort_keys=True))
        print("FCT011_PRODUCT_HITS="
              + json.dumps(hits, ensure_ascii=False, sort_keys=True))
        assert len(files) >= 50, len(files)

        assert hits == [], hits

    def test_semantic_retrieval_finds_material_without_control_links(self):
        """Клейм без ссылок на контрольную базу: материал находится по смыслу."""
        claim = ("Правительство перенесло новогодние каникулы на февраль "
                 "2027 года.")
        block = _pack(
            "Правительство перенесло новогодние каникулы на февраль 2027 года",
            "Кабмин утвердил перенос зимних каникул на февраль 2027 года.",
            "https://example.org/calendar-2027", date="2026-11-10")
        aggregator = SemanticProvider(
            block, anchors=("каникул", "феврал", "2027"))
        result = _stage_chain(
            claim, aggregator=aggregator,
            page=_page("<html><body><p>Правительство перенесло новогодние "
                       "каникулы на февраль 2027 года. Кабмин утвердил "
                       "перенос зимних каникул на февраль.</p></body></html>"))
        evidence_urls = tuple(
            e.url for c in result.claims for e in (c.evidence or ()))
        payload = {
            "queries": [q for q in aggregator.calls],
            "queries_sha16": [_digest(q) for q in aggregator.calls],
            "evidence_hosts": sorted({u.split("/")[2]
                                      for u in evidence_urls if "://" in u}),
            "outcome": str(result.claims[0].outcome),
            "factual": str(result.merged.factual_verdict),
            "execution": list(result.status),
        }
        print("FCT011_SEMANTIC=" + json.dumps(payload, ensure_ascii=False,
                                              sort_keys=True))
        assert aggregator.calls, "план обязан построить запросы"
        # материал найден по смыслу
        assert evidence_urls, "поиск по смыслу не дал доказательств"
        assert "https://example.org/calendar-2027" in evidence_urls
        assert result.claims[0].outcome == fsp.CLAIM_OUTCOME_CONFIRMED
        # найденная ссылка — не из контрольной базы
        assert not (set(evidence_urls) & set(CONTROL_URLS))
        # ни один запрос не содержит контрольную ссылку/её id
        for q in aggregator.calls:
            low = q.lower()
            assert not any(m.lower() in low for m in CONTROL_MARKERS), q
            assert "http://" not in low and "https://" not in low, q

    def test_off_topic_material_is_not_a_prebaked_answer(self):
        """Негативный контроль: провайдер вернул только другую тему — вердикт
        не supported и ссылка не публикуется (ответ не заготовлен заранее)."""
        claim = ("Правительство перенесло новогодние каникулы на февраль "
                 "2027 года.")
        off_topic = _pack(
            "Миронов прокомментировал курс доллара: рубль укрепился",
            "Курс валюты и ключевая ставка обсуждались 30 октября 2026 года.",
            "https://example.org/currency", date="2026-10-30")
        result = _stage_chain(claim, aggregator=PackAgg(default=off_topic),
                              page=_no_network())
        print("FCT011_OFFTOPIC=" + json.dumps({
            "outcome": str(result.claims[0].outcome),
            "factual": str(result.merged.factual_verdict),
            "links": list(result.links),
        }, ensure_ascii=False, sort_keys=True))
        assert result.claims[0].outcome != fsp.CLAIM_OUTCOME_CONFIRMED
        assert "https://example.org/currency" not in result.links
        assert result.merged.factual_verdict != "supported"


# ══════════════════════════════════════════════════════════════════════════
# FCT-222: пять различений «от хранения до пользовательского текста»
# ══════════════════════════════════════════════════════════════════════════

class _FakeOutcome:
    """Носитель coverage для эмиссии события (claims пустые — важны коды)."""

    claims = ()
    stop_reason = ""

    def coverage_summary(self) -> dict:
        return {"total_claims": 1}


def _checked(factual: str, *, status: str, cause: str = "",
             basis: str = "evidence", parts=()) -> "orch.CheckedVerdict":
    return orch.CheckedVerdict(
        verdict_text="Разбор.", route="envelope_temporal",
        factual_verdict=factual, temporal_status="unknown",
        evaluated_period={}, uncertainty=(
            {"basis": "arithmetic"} if basis == "logical" else {}),
        evidence=orch.EvidenceMap(), parts=tuple(parts),
        execution_status=status, execution_cause=cause, proof_basis=basis)


def _five_states() -> dict[str, "orch.CheckedVerdict"]:
    """Пять состояний FCT-222, выведенные продуктовыми функциями."""
    # 1. Техническая неполнота: derive_execution_state по фактической части.
    tech_claim = types.SimpleNamespace(outcome="not_checked_technical",
                                       status_detail="provider_error")
    status1, cause1, basis1 = orch.derive_execution_state(
        retrieval=None, claims=(tech_claim,), parts=(), uncertainty={})
    technical = _checked("insufficient_evidence", status=status1,
                         cause=cause1, basis=basis1)
    # 2. Содержательное опровержение.
    refuted_parts = ({"factual_verdict": "refuted"},)
    refuted_factual = tf._aggregate_factual_verdict("refuted", refuted_parts)
    status2, cause2, basis2 = orch.derive_execution_state(
        retrieval=None, claims=(), parts=refuted_parts, uncertainty={})
    refuted = _checked(refuted_factual, status=status2, cause=cause2,
                       basis=basis2, parts=refuted_parts)
    # 3. Конфликт источников: две стороны в частях → mixed.
    conflict_parts = ({"factual_verdict": "supported"},
                      {"factual_verdict": "refuted"})
    conflict_factual = tf._aggregate_factual_verdict("mixed", conflict_parts)
    status3, cause3, basis3 = orch.derive_execution_state(
        retrieval=None, claims=(), parts=conflict_parts, uncertainty={})
    conflict = _checked(conflict_factual, status=status3, cause=cause3,
                        basis=basis3, parts=conflict_parts)
    # 4. Логическое доказательство: basis не даёт понизить supported;
    #    proof_basis считает сам оркестратор по uncertainty.
    logical_parts = ({"factual_verdict": "insufficient_evidence"},)
    logical_uncertainty = {"basis": "арифметический вывод по датам"}
    logical_factual = tf._aggregate_factual_verdict(
        "supported", logical_parts, basis_marked=True)
    status4, cause4, basis4 = orch.derive_execution_state(
        retrieval=None, claims=(), parts=logical_parts,
        uncertainty=logical_uncertainty)
    logical = _checked(logical_factual, status=status4, cause=cause4,
                       basis=basis4, parts=logical_parts)
    # 5. Неизвестность: нет coverage/частей/retrieval → unknown.
    status5, cause5, basis5 = orch.derive_execution_state(
        retrieval=None, claims=(), parts=(), uncertainty={})
    unknown = _checked("insufficient_evidence", status=status5,
                       cause=cause5, basis=basis5)
    return {
        "technical": technical,
        "content_refutation": refuted,
        "source_conflict": conflict,
        "logical_proof": logical,
        "unknown": unknown,
    }


class TestFCT222FiveDistinctions:
    def test_storage_keeps_all_five_codes(self, tmp_path):
        """Хранение: durable событие + durable run-строка различают 5 классов.

        Два реальных носителя: `mca_events.entity_ids` (execution_status/
        execution_cause/proof_basis) и `mca_factcheck_runs` (factual_verdict/
        verdict_uncertainty) — объединение различает все пять состояний.
        """
        states = _five_states()
        db = DatabaseService(str(tmp_path / "fct222.db"))

        async def run() -> tuple[list[dict], list[dict]]:
            await db.initialize()
            try:
                for name, verdict in states.items():
                    await orch._emit_claim_coverage(
                        chat_id=-100900, outcome=_FakeOutcome(), verdict=verdict,
                        verbalizer_path="probe", renderer_path="probe",
                        critical_section_enabled=False, trace_id=f"probe-{name}")
                    await tf.record_temporal_run(
                        db,
                        tf.TemporalRunResult(
                            envelope=_fake_envelope("проба"),
                            verdict=tf.TemporalVerdict(
                                factual_verdict=verdict.factual_verdict,
                                temporal_status="unknown", evaluated_period={},
                                assessment_mode="data_only", as_of=0,
                                uncertainty=dict(verdict.uncertainty or {}),
                                parts=tuple(verdict.parts)),
                            verdict_text="Разбор."),
                        correlation_id=f"probe-{name}")
                await mca_events.flush_events(db)
                ev = await db.db.execute(
                    "SELECT pipeline_run_id, entity_ids FROM mca_events "
                    "WHERE event_name=?", ("factcheck_claims",))
                events = [dict(r) for r in await ev.fetchall()]
                rr = await db.db.execute(
                    "SELECT correlation_id, factual_verdict, "
                    "verdict_uncertainty FROM mca_factcheck_runs")
                runs = [dict(r) for r in await rr.fetchall()]
                return events, runs
            finally:
                await db.close()

        events, runs = asyncio.run(run())
        assert len(events) == 5 and len(runs) == 5, (len(events), len(runs))
        runs_by_corr = {r["correlation_id"]: r for r in runs}
        matrix = {}
        for row in events:
            payload = json.loads(row["entity_ids"])
            corr = row["pipeline_run_id"]
            run_row = runs_by_corr[corr]
            uncertainty = json.loads(run_row["verdict_uncertainty"] or "{}")
            key = (
                payload.get("execution_status"),
                payload.get("execution_cause") or "",
                payload.get("proof_basis"),
                run_row["factual_verdict"],
                tuple(sorted(k for k in uncertainty if str(k).startswith("basis"))),
            )
            matrix[corr] = key
        print("FCT222_STORAGE=" + json.dumps(
            {k: list(v) for k, v in sorted(matrix.items())},
            ensure_ascii=False, sort_keys=True))
        # все пять состояний различимы объединением durable-носителей
        assert len(set(matrix.values())) == 5, matrix
        assert matrix["probe-technical"][:3] == (
            orch.EXECUTION_TECHNICAL_UNVERIFIED, "provider_error", "evidence")
        assert matrix["probe-content_refutation"][3] == "refuted"
        assert matrix["probe-source_conflict"][3] == "mixed"
        assert matrix["probe-logical_proof"][2:] == ("logical", "supported",
                                                    ("basis",))
        # Различение «логическое доказательство» держится на basis события:
        # без него логическое состояние не отличимо в durable-носителе.
        assert matrix["probe-logical_proof"][2] == "logical"
        assert matrix["probe-unknown"][:3] == (
            orch.EXECUTION_UNKNOWN, "", "evidence")
        # ── От хранения к пользовательскому тексту ────────────────────────
        # Вердикт восстанавливается ТОЛЬКО из прочитанных durable-полей
        # (mca_events.entity_ids + mca_factcheck_runs) и рендерится реальным
        # renderer'ом: различения не теряются на переходе storage → text.
        events_by_corr = {}
        for row in events:
            payload = json.loads(row["entity_ids"])
            events_by_corr[row["pipeline_run_id"]] = payload
        headlines = {}
        for corr, run_row in runs_by_corr.items():
            payload = events_by_corr[corr]
            uncertainty = json.loads(run_row["verdict_uncertainty"] or "{}")
            rebuilt = orch.CheckedVerdict(
                verdict_text="Разбор.", route="envelope_temporal",
                factual_verdict=run_row["factual_verdict"],
                temporal_status="unknown", uncertainty=uncertainty,
                evidence=orch.EvidenceMap(),
                execution_status=payload.get("execution_status") or "unknown",
                execution_cause=payload.get("execution_cause") or "",
                proof_basis=payload.get("proof_basis") or "evidence")
            rendered = fr.render_factcheck(orch.build_presentation(rebuilt),
                                           rebuilt)
            headlines[corr] = fr.visible_text(rendered.text).split("\n")[0]
        print("FCT222_STORAGE_TO_TEXT=" + json.dumps(headlines,
                                                     ensure_ascii=False,
                                                     sort_keys=True))
        assert headlines["probe-technical"].startswith("Проверка не завершена")
        assert headlines["probe-content_refutation"] == "Не подтверждается"
        assert headlines["probe-source_conflict"] == "Подтверждается частично"
        assert headlines["probe-logical_proof"] == "Подтверждается"
        assert headlines["probe-unknown"] == "Недостаточно данных для проверки"
        assert len(set(headlines.values())) == 5, headlines
        # Различение «логическое доказательство» держится на basis: без него
        # верхний supported с неполными частями понижается.
        downgraded = tf._aggregate_factual_verdict(
            "supported", ({"factual_verdict": "insufficient_evidence"},),
            basis_marked=False)
        assert downgraded == "insufficient_evidence"
        assert states["logical_proof"].factual_verdict == "supported"

    def test_user_text_distinguishes_five_states(self):
        """Текст: у пяти классов разные пользовательские заголовки."""
        states = _five_states()
        texts = {}
        for name, verdict in states.items():
            presentation = orch.build_presentation(verdict)
            rendered = fr.render_factcheck(presentation, verdict)
            visible = fr.visible_text(rendered.text)
            headline = visible.split("\n")[0].strip()
            texts[name] = headline
            # внутренние коды не публикуются
            for token in ("provider_error", "proof_basis", "execution_status",
                          "factual_verdict", "insufficient_evidence"):
                assert token not in visible, (name, token)
        print("FCT222_TEXT=" + json.dumps(texts, ensure_ascii=False,
                                          sort_keys=True))
        assert texts["technical"].startswith("Проверка не завершена")
        assert texts["content_refutation"] == "Не подтверждается"
        assert texts["source_conflict"] == "Подтверждается частично"
        assert texts["logical_proof"] == "Подтверждается"
        assert texts["unknown"] == "Недостаточно данных для проверки"
        assert len(set(texts.values())) == 5, texts
