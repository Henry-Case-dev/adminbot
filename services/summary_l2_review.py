"""ASAP-4 волна D (epic `asap-4-embedding-graphrag-cover-runtime`) — Hybrid
L2 Writer/Reviewer bounded revision loop (spec §4 D.4/D.5, ADR-1028-7 D3/D5;
T-4431/T-4432; ТЗ §50.1–§50.2, §50.10–§50.29, §50.57–§50.58).

SUPERSEDE (ADR-1028-7 D3): прежний контракт «L2 correction retry НЕ
вводится» заменён владельцем (§50.1) на **bounded semantic revision ×2**:
Draft → Review → (NEEDS_FIXES) → Revision #1 → Validate+Review →
(NEEDS_FIXES, progress ok) → Revision #2 → Final Review → APPROVED | LEGACY.
Принцип §50.2 «сломалась плитка — не сносим дом»: локальная находка чинит
минимальный участок, а не уносит статью в Legacy.

Call budget (ADR-1028-7 D3.3, §50.57): L2-стадия ≤ **6** логических
LLM-вызовов (writer 1 + reviewer ≤3 + revision ≤2; happy=2, rev1=4,
rev2=6; Legacy-прямой = writer 1 + Legacy L; k = L1-чанки; transport-ретраи
в budget не входят). Потолок закреплён тестом (golden M/J).

Semantic Reviewer (§50.10–§50.17, §50.26–§50.28):
  * вход — FactPackage + roster + evidence index + draft + deterministic
    findings; выход — ТОЛЬКО structured verdict
    ``{status: approved|needs_fixes|unusable, findings: [{code, severity,
    paragraph_index, evidence_refs, instruction}]}``; новую статью не пишет;
  * НЕ источник истины (§50.11): finding валиден только с refs ⊆ id-space
    пакета (или deterministic rule); invalid findings отбрасываются;
    needs_fixes без единой валидной находки = approved (нет основания);
  * codes §50.12 (15 шт.); style vs fact §50.26 (мат/сарказм/ирония не
    бракуются); modality/числа/timeline — high-risk;
  * model slot §50.28: наследует L2; hot-override
    ``models.summary_l2_reviewer_*`` / ``keys.summary_l2_reviewer_api_key``
    (пусто → наследование, безопасный default, Δ каталога = 0).

Revision (§50.22–§50.25, ADR D5): patch-контракт
``{"replace_paragraphs": [{index, text, evidence_message_ids}]}`` — primary;
full-document revision — escape-hatch (findings > 50% абзацев, патч дважды
невалиден, kill-switch OFF). В AnchorSpace targeted-ревизия покрывает ВСЕ
абзацы с находками (batch, аудит 23.10.2026: раньше — только первый),
один LLM-вызов на итерацию. Preserve-инструкция §50.22. Progress criterion
§50.25: blocking findings не уменьшились → сразу safe fallback (Legacy),
без бесконечного repair. После второй итерации autonomous-циклов нет.

review_degraded (§50.29, ADR-1028-7 D3.5): reviewer outage (LLM-ошибка/
timeout/невалидный вердикт) НЕ теряет хороший документ: deterministic
validator остаётся источником safety; при валидных evidence refs и
пройденных deterministic checks документ публикуется как degraded
(``review_degraded=1`` + ``pipeline_health=degraded``); fixed в stage
events как degraded, не success.

Kill-switches (spec §8.2; env-only, default ON):
  * ``SUMMARY_L2_REVIEW_ENABLED`` — OFF: L2 без Reviewer/Revision
    (invalid → Legacy немедленно, бит-в-бит; генератор вообще не вызывает
    этот модуль);
  * ``SUMMARY_REVISION_PATCH_ENABLED`` — OFF: revision полным документом
    (если master ON; обе ветки bounded).

Метрики §50.58 (в L2Result.metrics → лог ``L2_REVIEW``/``L2_COMPLETE``):
``l2_first_pass_approved / l2_review_findings_total / l2_revision_count /
l2_revision_fixed_count / l2_revision_new_findings / l2_final_approved /
l2_legacy_after_review`` (+ ``l2_review_calls``/``l2_revision_calls``/
``l2_review_degraded``). Все значения — числа/коды (R17-safe).

Чистых LLM-вызовов здесь ровно сколько насчитал budget; сетевой канал —
существующий транзит ``summary_l2_writer`` (dedicated slot/LLMClient).
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import time

from config.settings import settings
from services import summary_stage_events as _stage_events_mod
from services.summary_l2_writer import (
    L2Result,
    L2Slot,
    _make_llm_call,
    _normalise_call_result,
    build_participant_roster,
    build_l2_input,
    empty_result,
    error_result,
    invalid_result,
    package_message_id_space,
    resolve_l2_slot_safe,
    validate_l2_document,
    validate_l2_document_anchors,
)
# ── ASAP 4.2 D1 (AM-1; spec §1) — AnchorSpace review + targeted revision.
from services.summary_l2_anchor_repair import (
    build_targeted_revision_batch_content,
    build_targeted_revision_content,
    group_issues_by_paragraph,
    validate_review_result as validate_anchor_review_result,
)
from services.summary_source_anchors import (
    SourceAnchorMap,
    anchors_enabled as _anchors_enabled,
    l2_targeted_revision_enabled as _l2_targeted_revision_enabled,
)
from services.summary_prompts import (
    SUMMARY_L2_REVIEWER_ANCHORS_BLOCK,
    SUMMARY_L2_REVIEWER_SOURCE_BLOCK,
    SUMMARY_L2_REVIEWER_SYSTEM_PROMPT,
    SUMMARY_L2_REVISER_SYSTEM_PROMPT,
    SUMMARY_L2_TARGETED_REVISION_ANCHORS_BLOCK,
)
from services.system2_handoff import parse_json_object

logger = logging.getLogger(__name__)

MODULE = "summary"
STEP = "l2_review"

# ── Kill-switches (spec §8.2) ──────────────────────────────────────────────


def l2_review_enabled() -> bool:
    """``SUMMARY_L2_REVIEW_ENABLED`` (env-only, default ON; per-call). OFF →
    прежний single-call L2 (invalid → Legacy немедленно, бит-в-бит)."""
    try:
        return bool(getattr(settings, "SUMMARY_L2_REVIEW_ENABLED", True))
    except Exception:      # pragma: no cover - защитная ветка
        return True


def revision_patch_enabled() -> bool:
    """``SUMMARY_REVISION_PATCH_ENABLED`` (env-only, default ON). OFF →
    revision полным документом (master ON; деградация НЕ до Legacy)."""
    try:
        return bool(getattr(settings, "SUMMARY_REVISION_PATCH_ENABLED", True))
    except Exception:      # pragma: no cover - защитная ветка
        return True


# ── Bounded budget (ADR-1028-7 D3.3; §50.57) ───────────────────────────────

CALL_BUDGET_L2_STAGE = 6       # writer 1 + reviewer ≤3 + revision ≤2
MAX_REVISIONS = 2
MAX_REVIEWS = 3

# ── Findings §50.12 (минимальный набор) ────────────────────────────────────

FINDING_CODE_UNSUPPORTED_CLAIM = "unsupported_claim"
FINDING_CODE_WRONG_PERSON = "wrong_person_attribution"
FINDING_CODE_QUOTE_TEXT_NOT_FOUND = "quote_text_not_found"
FINDING_CODE_QUOTE_SPEAKER_UNRESOLVED = "quote_speaker_unresolved"
FINDING_CODE_QUOTE_SPEAKER_MISMATCH = "quote_speaker_mismatch"
FINDING_CODE_QUOTE_SOURCE_AMBIGUOUS = "quote_source_ambiguous"
FINDING_CODE_FORWARD_ATTRIBUTION = "forward_attribution_error"
FINDING_CODE_REPLY_ATTRIBUTION = "reply_attribution_error"
FINDING_CODE_UNSUPPORTED_NUMBER = "unsupported_number"
FINDING_CODE_TIMELINE = "timeline_inconsistency"
FINDING_CODE_CONTRADICTION = "contradiction_with_package"
FINDING_CODE_INVENTED_NAME = "invented_name"
FINDING_CODE_DUPLICATE_EVENT = "duplicate_event"
FINDING_CODE_MAJOR_TOPIC_OMITTED = "major_topic_omitted"
FINDING_CODE_FACTUAL_OVERSTATEMENT = "factual_overstatement"

FINDING_CODES: frozenset[str] = frozenset({
    FINDING_CODE_UNSUPPORTED_CLAIM,
    FINDING_CODE_WRONG_PERSON,
    FINDING_CODE_QUOTE_TEXT_NOT_FOUND,
    FINDING_CODE_QUOTE_SPEAKER_UNRESOLVED,
    FINDING_CODE_QUOTE_SPEAKER_MISMATCH,
    FINDING_CODE_QUOTE_SOURCE_AMBIGUOUS,
    FINDING_CODE_FORWARD_ATTRIBUTION,
    FINDING_CODE_REPLY_ATTRIBUTION,
    FINDING_CODE_UNSUPPORTED_NUMBER,
    FINDING_CODE_TIMELINE,
    FINDING_CODE_CONTRADICTION,
    FINDING_CODE_INVENTED_NAME,
    FINDING_CODE_DUPLICATE_EVENT,
    FINDING_CODE_MAJOR_TOPIC_OMITTED,
    FINDING_CODE_FACTUAL_OVERSTATEMENT,
})

VERDICT_APPROVED = "approved"
VERDICT_NEEDS_FIXES = "needs_fixes"
VERDICT_UNUSABLE = "unusable"
VERDICT_STATUSES = frozenset(
    {VERDICT_APPROVED, VERDICT_NEEDS_FIXES, VERDICT_UNUSABLE})

SEVERITY_BLOCKING = "blocking"
SEVERITY_MINOR = "minor"

# ── ASAP 5 D2 (ADR-1028-25): server-owned таксономия finding-кодов ──────────
# Класс находки решает СЕРВЕР по коду; severity-поле модели — advisory и
# исход не принимает. hard — фактическая целостность (персоны/цитаты/числа/
# имена/противоречия/приписки) → blocking, can_force_legacy=yes (INV-1
# fail-closed, demote hard→soft ЗАПРЕЩЁН; promote soft→hard — только
# детерминированный валидатор, D3(б)). soft — качество/полнота → minor,
# can_force_legacy=no (soft-only набор не выбрасывает пригодный Hybrid —
# D5). Код вне словаря отбрасывается на разборе (dropped_invalid) и
# никогда не blocking. Код без класса на ревью = дефект (STOP §5).
FINDING_CLASS_HARD = "hard"
FINDING_CLASS_SOFT = "soft"

FINDING_CODE_TAXONOMY: dict[str, dict[str, object]] = {
    code: {"class": FINDING_CLASS_HARD, "can_force_legacy": True}
    for code in (
        FINDING_CODE_UNSUPPORTED_CLAIM,
        FINDING_CODE_WRONG_PERSON,
        FINDING_CODE_QUOTE_TEXT_NOT_FOUND,
        FINDING_CODE_QUOTE_SPEAKER_UNRESOLVED,
        FINDING_CODE_QUOTE_SPEAKER_MISMATCH,
        FINDING_CODE_QUOTE_SOURCE_AMBIGUOUS,
        FINDING_CODE_FORWARD_ATTRIBUTION,
        FINDING_CODE_REPLY_ATTRIBUTION,
        FINDING_CODE_UNSUPPORTED_NUMBER,
        FINDING_CODE_TIMELINE,
        FINDING_CODE_CONTRADICTION,
        FINDING_CODE_INVENTED_NAME,
        FINDING_CODE_FACTUAL_OVERSTATEMENT,
    )
}
FINDING_CODE_TAXONOMY.update({
    FINDING_CODE_DUPLICATE_EVENT:
        {"class": FINDING_CLASS_SOFT, "can_force_legacy": False},
    FINDING_CODE_MAJOR_TOPIC_OMITTED:
        {"class": FINDING_CLASS_SOFT, "can_force_legacy": False},
})


def finding_class(code) -> str | None:
    """Класс находки по server-таксономии (вне словаря → None)."""
    entry = FINDING_CODE_TAXONOMY.get(str(code or ""))
    return str(entry.get("class")) if entry else None


def finding_severity(code) -> str:
    """Server-owned severity (D2): hard → blocking; soft/unknown → minor.

    Unknown-код НИКОГДА не blocking: такая находка отбрасывается при
    разборе вердикта, severity нужен только валидным кодам."""
    return (SEVERITY_BLOCKING if finding_class(code) == FINDING_CLASS_HARD
            else SEVERITY_MINOR)

# Причины fail-closed исходов ревизии (R17-safe коды;Legacy-триггеры —
# только из перечня §50.2: «Writer не дал документа / пакет непригоден /
# после bounded revision остались blocking errors / противоречие широко /
# runtime не дал закончить» — все пять покрыты ветками ниже).
REASON_L2_REVIEW_REJECTED = "l2_review_rejected"
REASON_L2_REVIEW_UNUSABLE = "l2_review_unusable"
# Degraded-маркер (§50.29/ADR D3.5): не reason-фейл, а флаг в metrics.
METRIC_REVIEW_DEGRADED = "l2_review_degraded"


@dataclasses.dataclass(frozen=True)
class ReviewFinding:
    """Валидированная находка Reviewer (§50.10/§50.11)."""

    code: str
    severity: str
    paragraph_index: int | None
    evidence_refs: tuple[int, ...]
    instruction: str

    @property
    def blocking(self) -> bool:
        return self.severity == SEVERITY_BLOCKING


@dataclasses.dataclass(frozen=True)
class ReviewVerdict:
    """Результат ревизии: статус + валидированные findings + диагностика."""

    status: str
    findings: tuple[ReviewFinding, ...]
    raw_status: str = "ok"          # ok | invalid | error
    reason: str | None = None       # R17-safe код при outage
    dropped_findings: int = 0

    @property
    def outage(self) -> bool:
        """Reviewer runtime-fail (§50.29): ошибка/невалидный вердикт."""
        return self.raw_status != "ok"

    @property
    def blocking_count(self) -> int:
        return sum(1 for f in self.findings if f.blocking)


# ── Слот Reviewer (§50.28: наследует L2, safe default) ─────────────────────


def resolve_l2_reviewer_slot(*, hot_get=None, settings_obj=None) -> L2Slot:
    """Слот L2 Reviewer: hot ``models.summary_l2_reviewer_*`` /
    ``keys.summary_l2_reviewer_api_key``; пусто → НАСЛЕДУЕТ слот L2 (§50.28,
    безопасный default без нового обязательного конфига). Не бросает
    (ошибки резолва L2-слота — callers через :class:`L2SlotError` контракт)."""
    if hot_get is None:
        from services import hot_config as hot
        hot_get = hot.get
    st = settings_obj or settings

    def _read(key: str, field: str) -> str:
        return str(hot_get(key, getattr(st, field, "")) or "").strip()

    base = _read("models.summary_l2_reviewer_base_url",
                 "SUMMARY_L2_REVIEWER_BASE_URL")
    model = _read("models.summary_l2_reviewer_model_name",
                  "SUMMARY_L2_REVIEWER_MODEL_NAME")
    key = _read("keys.summary_l2_reviewer_api_key",
                "SUMMARY_L2_REVIEWER_API_KEY")
    if not (base or model or key):
        # A reference assignment of the semantic "summary.review" task is the
        # individual primary; `_make_llm_call` then runs the full
        # primary → reserve → shared chain through the role transport.
        try:
            from services import model_slots as _slots
            assignment = _slots._task_routes(
                _slots._make_reader(hot_get, settings_obj)).get(
                    "summary.review")
            if assignment is not None:
                primary = _slots._configured_profile_catalog(
                    hot_get=hot_get, settings_obj=settings_obj).get(
                        assignment["primary"])
                if primary is not None:
                    return L2Slot(
                        base_url=primary.base_url, model=primary.model,
                        api_key=primary.api_key, dedicated=False,
                        task_managed=True)
        except Exception:      # pragma: no cover - защитная ветка
            pass
        return resolve_l2_slot_safe(hot_get=hot_get, settings_obj=st)
    # Частичный override добирается из L2-слота (не из глобальной модели).
    l2 = resolve_l2_slot_safe(hot_get=hot_get, settings_obj=st)
    return L2Slot(
        base_url=base or l2.base_url,
        model=model or l2.model,
        api_key=key or l2.api_key,
        dedicated=True)


# ── Вердикт Reviewer: разбор + валидация (§50.10/§50.11) ───────────────────


def parse_review_verdict(raw, *, package, document=None) -> ReviewVerdict:
    """Строгий разбор вердикта: неизвестные/невалидные findings ОТБРАСЫВАЮТСЯ
    (§50.11 «invalid findings отбрасываются; unknown > hallucinated»).

    Правила валидации finding: код ∈ §50.12; paragraph_index — int в границах
    документа; evidence_refs непустые И ⊆ id-space пакета (доказательственная
    база: пустой список или отсутствующее поле = находка без доказательств —
    отбрасывается так же, как выдуманный ID; R17-safe лог
    ``L2_REVIEW_FINDING_DROPPED``). Severity решает СЕРВЕР по таксономии
    кода (ASAP 5 D2: hard → blocking, soft → minor; поле модели —
    advisory; unknown/мусор от модели никогда не меняет класс). Статус вне
    трёх допустимых → invalid verdict (outage-путь §50.29). needs_fixes без
    единой валидной находки → approved (нет основания). Не бросает.
    """
    data = parse_json_object(str(raw or ""))
    if not isinstance(data, dict):
        return ReviewVerdict(status=VERDICT_UNUSABLE, findings=(),
                             raw_status="invalid",
                             reason="review_invalid_json")
    status = str(data.get("status") or "").strip().lower()
    if status not in VERDICT_STATUSES:
        return ReviewVerdict(status=VERDICT_UNUSABLE, findings=(),
                             raw_status="invalid",
                             reason="review_invalid_status")
    id_space = package_message_id_space(package)
    paragraphs = (document or {}).get("paragraphs") or []
    dropped = 0
    findings: list[ReviewFinding] = []
    raw_findings = data.get("findings")
    if isinstance(raw_findings, list):
        for item in raw_findings:
            if not isinstance(item, dict):
                dropped += 1
                continue
            code = str(item.get("code") or "").strip()
            if code not in FINDING_CODES:
                dropped += 1
                continue
            index = item.get("paragraph_index")
            if isinstance(index, bool) or not isinstance(index, int):
                index = None
            elif index < 0 or (paragraphs and index >= len(paragraphs)):
                dropped += 1
                continue
            refs: list[int] = []
            invalid_ref = False
            for ref in item.get("evidence_refs") or []:
                if isinstance(ref, bool) or not isinstance(ref, int):
                    invalid_ref = True
                    break
                if ref not in id_space:
                    invalid_ref = True
                    break
                if ref not in refs:
                    refs.append(ref)
            if invalid_ref or not refs:
                # §50.11: finding валиден только с refs ⊆ package —
                # выдуманный ID И ПУСТЫЕ/ОТСУТСТВУЮЩИЕ evidence_refs
                # (находка без доказательств) отбрасываются одинаково;
                # такая находка не порождает ревизию (unknown >
                # hallucinated). Rework-1 T-4438 (M-ASAP4-D1).
                dropped += 1
                logger.info(
                    "L2_REVIEW_FINDING_DROPPED | code=%s | cause=%s",
                    code, "invalid_ref" if invalid_ref else "missing_refs")
                continue
            # ASAP 5 D2: severity решает сервер по коду таксономии (модель —
            # advisory; unknown/мусор от модели класс не меняет).
            severity = finding_severity(code)
            instruction = str(item.get("instruction") or "").strip()
            findings.append(ReviewFinding(
                code=code, severity=severity, paragraph_index=index,
                evidence_refs=tuple(refs), instruction=instruction[:500]))
    if status == VERDICT_NEEDS_FIXES and not findings:
        # §50.11: все находки отброшены → основания нет → approved.
        status = VERDICT_APPROVED
    return ReviewVerdict(status=status, findings=tuple(findings),
                         raw_status="ok", dropped_findings=dropped)


def _review_verdict_error(reason: str) -> ReviewVerdict:
    return ReviewVerdict(status=VERDICT_UNUSABLE, findings=(),
                         raw_status="error", reason=reason)


# ── ASAP 5 D3/D4 (ADR-1028-25): unusable-gate + stagnation fingerprint ──────
# Оба reason-кода санкционированы spec §5 (Δ reason ≤ +2) и живут в
# stage_events/summary_run_stages; словарь mca_events REASON_CODES не
# расширяется (SERIALIZE-4 Δ=0).

REASON_L2_UNUSABLE_GATE = "l2_unusable_gate"                # D3
REASON_L2_STAGNATION_FINGERPRINT = "l2_stagnation_fingerprint"   # D4


def _deterministic_unusable_proof(metrics: dict | None) -> bool:
    """(б) D3: deterministic validator сам доказал непригодность — живые
    неустранённые quote-блокеры (W1-A: история УСПЕШНЫХ ремонтов
    (``quote_reason_codes`` из repair-кодов) proof'ом НЕ является —
    валидный документ с отремонтированной цитатой не уходит в Legacy;
    тот же механизм, что даёт hard proof в контексте Reviewer)."""
    return bool((metrics or {}).get("quote_unresolved_blockers"))


def _unusable_gate_accepts(verdict: ReviewVerdict,
                           current_metrics: dict | None) -> bool:
    """Server-gate для raw ``status=unusable`` (D3, прод-факт 8/8
    l2_unusable → Legacy требует evidence-квоты, а не доверия статусу).

    Terminal только если: (а) ≥2 независимых валидных HARD findings
    (независимость = разные finding-коды И разные paragraph targets), или
    (б) deterministic proof. Иначе — даунгрейд до needs_fixes."""
    hard = [f for f in verdict.findings
            if finding_class(f.code) == FINDING_CLASS_HARD]
    if len(hard) >= 2:
        if (len({f.code for f in hard}) >= 2
                and len({f.paragraph_index for f in hard}) >= 2):
            return True
    return _deterministic_unusable_proof(current_metrics)


def _hard_fingerprints(verdict: ReviewVerdict) -> frozenset:
    """Идентичность hard-finding (D4): code + paragraph_id +
    sorted(evidence_refs) + target (target ≡ paragraph_id — единственная
    якорная ось документа). Soft-находки идентичность не образуют."""
    return frozenset(
        (f.code,
         int(f.paragraph_index) if f.paragraph_index is not None else -1,
         tuple(sorted(int(r) for r in f.evidence_refs)))
        for f in verdict.findings
        if finding_class(f.code) == FINDING_CLASS_HARD)


def _document_fingerprint(document) -> str:
    """Хеш документа (D4: «документ/target не изменился» = стагнация)."""
    try:
        payload = json.dumps(document or {}, ensure_ascii=False,
                             sort_keys=True, default=str)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    except Exception:      # pragma: no cover - защитная ветка
        return ""


# ── ASAP 4.2 D1 (AM-1; spec §1; ADR-1028-10) — AnchorSpace review ───────────

def anchor_review_enabled(anchor_map) -> bool:
    """Anchor-space review активен: карта + kill-switch'и ON."""
    return bool(anchor_map is not None and _anchors_enabled()
                and _l2_targeted_revision_enabled())


def _verdict_from_anchor_result(result, anchor_map: SourceAnchorMap
                                ) -> ReviewVerdict:
    """``ReviewResult`` (AnchorSpace) → существующий ``ReviewVerdict`` контур.

    reason → finding_code; source_anchors → real ids (progress-criterion);
    valid findings только с anchors из окна (unknown > hallucinated);
    severity — server-owned по таксономии кода (ASAP 5 D2)."""
    findings: list[ReviewFinding] = []
    for issue in result.issues:
        real = tuple(anchor_map.to_real_ids(issue.source_anchors))
        findings.append(ReviewFinding(
            code=issue.finding_code,
            severity=finding_severity(issue.finding_code),
            paragraph_index=issue.paragraph_id, evidence_refs=real,
            instruction=issue.repair_instruction))
    return ReviewVerdict(status=result.status, findings=tuple(findings),
                         raw_status="ok", dropped_findings=result.dropped_invalid)


def _normalized_target_anchors(raw, anchor_map: SourceAnchorMap) -> list:
    """T-4877: нормализовать evidence ревизии в anchor-space, не теряя и не
    ослабляя доказательства: строковый anchor, список anchors, либо real
    message_id (`evidence_message_ids`) → anchor. Неизвестное молча
    отбрасывается (дальше — штатная §99-валидация документа)."""
    if raw is None:
        return []
    values = raw if isinstance(raw, list) else [raw]
    anchors: list = []
    for token in values:
        if isinstance(token, bool):
            continue
        if isinstance(token, int):
            anchor = anchor_map.anchor_for(token) if anchor_map else None
            if anchor is not None and anchor not in anchors:
                anchors.append(anchor)
            continue
        check = anchor_map.validate(token) if anchor_map is not None \
            and isinstance(token, str) else None
        if check is not None and check.ok and check.anchor not in anchors:
            anchors.append(check.anchor)
    return anchors


def apply_targeted_revision(document, payload, *, anchor_map: SourceAnchorMap,
                            package, paragraph_id: int
                            ) -> tuple[dict | None, str | None]:
    """Применить targeted-ревизию одного абзаца (AnchorSpace, R8-D-002).

    Принимает абзац как top-level ``{"text", "source_anchors"}``, в
    ``replace_paragraphs[0]`` либо во вложенном контейнере-эхе запроса
    (``paragraph``/``revised_paragraph``/``fixed_paragraph``) — T-4877:
    не-pinned output schema reviser'а не должна сжигать обе revision.
    evidence нормализуется в anchor-space (`source_anchors`/`evidence_refs`/
    real `evidence_message_ids`). Другие абзацы сохраняются; результат
    проходит anchor-валидацию (invalid ref удаляется локально, абзац живёт).
    Не бросает."""
    data = parse_json_object(str(payload or ""))
    if not isinstance(data, dict):
        return None, "revision_invalid_json"
    if not isinstance(paragraph_id, int) or isinstance(paragraph_id, bool):
        return None, "revision_invalid_patch"
    paragraphs = [dict(p) for p in (document or {}).get("paragraphs") or []]
    item = None
    replacements = data.get("replace_paragraphs")
    if isinstance(replacements, list) and replacements:
        item = replacements[0]
        if not isinstance(item, dict):
            return None, "revision_invalid_patch"
    else:
        for key in ("paragraph", "revised_paragraph", "fixed_paragraph"):
            candidate = data.get(key)
            if isinstance(candidate, dict):
                item = candidate
                break
            if isinstance(candidate, str) and candidate.strip():
                item = {"text": candidate}
                break
        if item is None:
            item = data
    text = item.get("text")
    if not isinstance(text, str) or not text.strip():
        return None, "revision_invalid_patch"
    anchors = _normalized_target_anchors(
        item.get("source_anchors", item.get("evidence_refs",
                                            item.get("evidence_message_ids"))),
        anchor_map)
    entry = {"text": text, "source_anchors": anchors,
             "emphasis_spans": [], "emphasis": None}
    if 0 <= paragraph_id < len(paragraphs):
        paragraphs[paragraph_id] = entry
    elif paragraph_id == len(paragraphs):
        paragraphs.append(entry)              # append (omitted topic)
    else:
        return None, "revision_invalid_patch"
    revised = {"schema_version": 1,
               "title": str((document or {}).get("title") or ""),
               "paragraphs": paragraphs}
    if (document or {}).get("finale"):
        revised["finale"] = document["finale"]
    canonical, _metrics = validate_l2_document_anchors(
        revised, package, anchor_map)
    if canonical is None:
        return None, "revision_invalid_patch"
    return canonical, None


def apply_targeted_revision_batch(document, payload, *,
                                  anchor_map: SourceAnchorMap, package,
                                  allowed_paragraph_ids
                                  ) -> tuple[dict | None, str | None]:
    """Применить batch-targeted ревизию: ВСЕ заявленные Reviewer'ом абзацы.

    Аудит 23.10.2026 (F1): один bounded вызов закрывает все абзацы с
    находками (раньше — только ``anchor_issues[0]``). Границы не
    ослаблены:

    * заменяются ТОЛЬКО ``allowed_paragraph_ids`` (абзацы, где Reviewer
      реально заявил находку); чужой индекс → invalid patch;
    * текст непустой, evidence нормализуется в anchor-space;
    * документ (не патч) проходит тот же §99/anchor-валидатор, что и
      одиночная targeted-ревизия; любая невалидная замена → ``None``
      (атомарно, частично применённый документ не публикуется).
    Не бросает."""
    data = parse_json_object(str(payload or ""))
    if not isinstance(data, dict):
        return None, "revision_invalid_json"
    replacements = data.get("replace_paragraphs")
    if not isinstance(replacements, list) or not replacements:
        return None, "revision_invalid_patch"
    allowed: set[int] = set()
    for pid in allowed_paragraph_ids or ():
        if isinstance(pid, bool) or not isinstance(pid, int):
            continue
        allowed.add(pid)
    if not allowed:
        return None, "revision_invalid_patch"
    paragraphs = [dict(p) for p in (document or {}).get("paragraphs") or []]
    touched: set[int] = set()
    for item in replacements:
        if not isinstance(item, dict):
            return None, "revision_invalid_patch"
        pid = item.get("paragraph_id", item.get("index"))
        if isinstance(pid, bool) or not isinstance(pid, int) \
                or pid not in allowed or pid in touched \
                or not 0 <= pid < len(paragraphs):
            return None, "revision_invalid_patch"
        touched.add(pid)
        text = item.get("text")
        if not isinstance(text, str) or not text.strip():
            return None, "revision_invalid_patch"
        anchors = _normalized_target_anchors(
            item.get("source_anchors", item.get("evidence_refs",
                                                item.get("evidence_message_ids"))),
            anchor_map)
        paragraphs[pid] = {"text": text, "source_anchors": anchors,
                           "emphasis_spans": [], "emphasis": None}
    revised = {"schema_version": 1,
               "title": str((document or {}).get("title") or ""),
               "paragraphs": paragraphs}
    if (document or {}).get("finale"):
        revised["finale"] = document["finale"]
    canonical, _metrics = validate_l2_document_anchors(
        revised, package, anchor_map)
    if canonical is None:
        return None, "revision_invalid_patch"
    return canonical, None


def _anchor_source_excerpts(issue, anchor_map: SourceAnchorMap,
                            payload_items) -> list:
    """Source excerpts (реальные сообщения) для targeted revision.

    Разворачиваются детерминированно из окна по anchors проблемы; без
    ``payload_items`` — только anchor-дескрипторы (никогда raw id/вымысел)."""
    return _anchor_source_excerpts_many([issue], anchor_map, payload_items)


def _anchor_source_excerpts_many(issues, anchor_map: SourceAnchorMap,
                                 payload_items) -> list:
    """Source excerpts для набора находок одного абзаца (anchors dedup).

    Та же поверхность доказательств, что у одиночной ревизии: реальные
    сообщения по anchors, без raw id; без ``payload_items`` — только
    anchor-дескрипторы."""
    anchors: list = []
    for issue in issues or ():
        for anchor in getattr(issue, "source_anchors", ()) or ():
            if anchor not in anchors:
                anchors.append(anchor)
    if not payload_items:
        return [{"source_anchor": anchor} for anchor in anchors]
    by_id: dict = {}
    for item in payload_items or []:
        if isinstance(item, dict) and item.get("message_id") is not None:
            by_id.setdefault(item.get("message_id"), item)
    out: list = []
    for anchor in anchors:
        real = anchor_map.real_id(anchor)
        item = by_id.get(real)
        if item is None:
            out.append({"source_anchor": anchor})
            continue
        clone = dict(item)
        clone["source_anchor"] = anchor
        clone.pop("message_id", None)
        clone.pop("reply_to_id", None)
        out.append(clone)
    return out


# ── Входы Reviewer/Revision (компактный JSON, детерминированный порядок) ───


def build_review_content(package, document, roster, deterministic_findings,
                         *, emphasize=None, source_window_content=None,
                         semantic_map=None, evidence_slices=None) -> str:
    """User-контент Reviewer: пакет (тот же компактный формат, что Writer),
    roster, draft, deterministic findings. ``emphasize`` — подмножество
    индексов абзацев для повторного ревизии (дифф-контекст, ADR D5 п.2).

    ASAP 4.1 волна 3 (T-4610, spec §2 B.4; ADR-1028-8 D4/AM-4) — аддитивно:
      * ``source_window_content`` — Full SourceWindow (serialized; Reviewer
        сверяет attribution/quotes/числа/reply/major topics против РЕАЛЬНОГО
        source, R6-B-007);
      * ``evidence_slices`` — CAPACITY_OVERFLOW: evidence-slices абзацев
        (paragraph ``evidence_message_ids[]`` + reply-контекст,
        разворачиваемые детерминированно из SourceWindow) + segment maps
        для completeness — никогда только FactPackage;
      * ``semantic_map`` — карта структурных подсказок (Draft + Full
        SourceWindow + SemanticMap)."""
    content = {
        "package_json": build_l2_input(package),
        "participants": roster,
        "draft": document,
        "deterministic_findings": list(deterministic_findings or []),
    }
    if source_window_content:
        content["source_window"] = str(source_window_content)
    if semantic_map:
        content["semantic_map"] = semantic_map
    if evidence_slices:
        content["evidence_slices"] = list(evidence_slices)
    if emphasize is not None:
        content["review_focus_paragraphs"] = sorted(emphasize)
    body = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
    return ("ПРОВЕРЬ СТАТЬЮ ПО ПАКЕТУ ФАКТОВ (компактный JSON; верни только "
            "вердикт):\n" + body)


def build_revision_content(package, document, findings, *, full_doc: bool,
                           deterministic_note: str | None = None,
                           source_window_content=None,
                           semantic_map=None) -> str:
    """User-контент Revision (§50.22): original draft + FactPackage +
    конкретные findings + разрешённый evidence set + preserve-инструкция.

    ``full_doc=False`` — patch-контракт ADR D5: ``{"replace_paragraphs":
    [{index, text, evidence_message_ids}]}``; ``full_doc=True`` — полный
    документ §99 (escape-hatch: findings > 50% абзацев / патч дважды
    невалиден / kill-switch OFF). Волна 3 (T-4610): source window/map —
    аддитивные секции (исправление сверяется с оригиналом).
    """
    compact_findings = [
        {"code": f.code, "severity": f.severity,
         "paragraph_index": f.paragraph_index,
         "evidence_refs": list(f.evidence_refs),
         "instruction": f.instruction}
        for f in findings
    ]
    content = {
        "package_json": build_l2_input(package),
        "draft": document,
        "findings": compact_findings,
        "preserve": ("Исправь только необходимые места. Сохрани все "
                     "корректные абзацы. Не добавляй новых фактов, имён, "
                     "чисел или цитат. Не переписывай статью целиком без "
                     "необходимости."),
    }
    if deterministic_note:
        content["deterministic_note"] = deterministic_note
    if source_window_content:
        content["source_window"] = str(source_window_content)
    if semantic_map:
        content["semantic_map"] = semantic_map
    if full_doc:
        content["output_format"] = (
            'Верни СТРОГО JSON-документ статьи целиком: {"schema_version": 1,'
            ' "title": "...", "paragraphs": [{"text": "...", '
            '"emphasis_spans": [...], "evidence_message_ids": [...]}]'
            " — с исправлениями по замечаниям, всё остальное без изменений.")
    else:
        content["output_format"] = (
            'Верни СТРОГО JSON ТОЛЬКО с заменяемыми абзацами: '
            '{"replace_paragraphs": [{"index": 0, "text": "новый текст '
            'абзаца", "evidence_message_ids": [123]}]} — index = 0-based '
            "номер абзаца черновика; текст полная замена этого абзаца; "
            "остальные абзацы НЕ возвращай и не меняй.")
    body = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
    return "ВНЕСИ ИСПРАВЛЕНИЯ ПО ЗАМЕЧАНИЯМ (компактный JSON):\n" + body


# ── Применение ревизии (patch ADR D5 / full-doc) ───────────────────────────

def build_review_evidence_slices(document, payload_items) -> list:
    """CAPACITY_OVERFLOW Reviewer (T-4610, spec §2 B.4): evidence-slices
    абзацев против оригинала — paragraph ``evidence_message_ids[]`` +
    reply-контекст (родители ответов, один уровень), разворачиваемые
    детерминированно из SourceWindow. Никогда только FactPackage.

    Абзацы без evidence не получают slice (их поверхность — пакет). Не
    бросает."""
    item_map: dict = {}
    for item in payload_items or []:
        if not isinstance(item, dict):
            continue
        mid = item.get("message_id")
        if isinstance(mid, int) and not isinstance(mid, bool) \
                and mid not in item_map:
            item_map[mid] = item
    slices: list = []
    paragraphs = (document or {}).get("paragraphs") or []
    for index, paragraph in enumerate(paragraphs):
        if not isinstance(paragraph, dict):
            continue
        ids: list = []
        for ref in paragraph.get("evidence_message_ids") or []:
            if isinstance(ref, int) and not isinstance(ref, bool) \
                    and ref in item_map and ref not in ids:
                ids.append(ref)
        if not ids:
            continue
        for mid in list(ids):
            parent = (item_map.get(mid) or {}).get("reply_to_id")
            if isinstance(parent, int) and not isinstance(parent, bool) \
                    and parent in item_map and parent not in ids:
                ids.append(parent)
        slices.append({
            "paragraph_index": index,
            "message_ids": ids,
            "items": [item_map[mid] for mid in ids],
        })
    return slices


def apply_revision_patch(document, payload, *, package) -> tuple[dict | None,
                                                                  str | None]:
    """Валидировать и применить patch-ответ (``replace_paragraphs``).

    Правила: список dict'ов; index — 0-based существующий абзац ЛИБО
    ``len(paragraphs)`` (дописать ОДИН абзац в конец — natural fix для
    major_topic_omitted в patch-режиме; остальные абзацы по-прежнему
    не трогаются); text — непустая строка; evidence_message_ids (алиас
    ``evidence_refs``) — только ID из пакета. НЕТронутые абзацы сохраняются
    байт-в-байт (принцип §50.2). Финальный документ проходит ПОЛНУЮ
    детерминированную валидацию (``validate_l2_document``) — invalid patch
    → ``(None, reason)``. Не бросает.
    """
    data = parse_json_object(str(payload or ""))
    if not isinstance(data, dict):
        return None, "revision_invalid_json"
    replacements = data.get("replace_paragraphs")
    if not isinstance(replacements, list) or not replacements:
        return None, "revision_invalid_patch"
    paragraphs = [dict(p) for p in (document or {}).get("paragraphs") or []]
    touched: set[int] = set()
    for item in replacements:
        if not isinstance(item, dict):
            return None, "revision_invalid_patch"
        index = item.get("index")
        if isinstance(index, bool) or not isinstance(index, int) \
                or not 0 <= index <= len(paragraphs) or index in touched:
            return None, "revision_invalid_patch"
        touched.add(index)
        text = item.get("text")
        if not isinstance(text, str) or not text.strip():
            return None, "revision_invalid_patch"
        refs = item.get("evidence_message_ids", item.get("evidence_refs"))
        if refs is None:
            refs = []
        if not isinstance(refs, list):
            return None, "revision_invalid_patch"
        entry = {"text": text, "emphasis_spans": [],
                 "evidence_message_ids": refs}
        if index == len(paragraphs):
            paragraphs.append(entry)       # append для omitted topic
        else:
            paragraphs[index] = entry
    revised = {"schema_version": 1,
               "title": str((document or {}).get("title") or ""),
               "paragraphs": paragraphs}
    if (document or {}).get("finale"):
        revised["finale"] = document["finale"]
    canonical, _metrics = validate_l2_document(revised, package)
    if canonical is None:
        return None, "revision_invalid_patch"
    return canonical, None


def apply_full_revision(payload, *, package) -> tuple[dict | None,
                                                      str | None]:
    """Валидировать full-document revision (escape-hatch): тот же §99-
    документ через полную детерминированную валидацию. Не бросает."""
    data = parse_json_object(str(payload or ""))
    if not isinstance(data, dict):
        return None, "revision_invalid_json"
    canonical, _metrics = validate_l2_document(data, package)
    if canonical is None:
        return None, "revision_invalid_document"
    return canonical, None


# ── Метрики §50.58 ─────────────────────────────────────────────────────────


def _review_metrics() -> dict:
    return {
        "l2_first_pass_approved": 0,
        "l2_review_findings_total": 0,
        "l2_revision_count": 0,
        "l2_revision_fixed_count": 0,
        "l2_revision_new_findings": 0,
        "l2_final_approved": 0,
        "l2_legacy_after_review": 0,
        "l2_review_calls": 0,
        "l2_revision_calls": 0,
        METRIC_REVIEW_DEGRADED: 0,
        "l2_review_dropped_findings": 0,
    }


# ── Durable-диагностика исхода ревью (аудит 23.10.2026, F2) ─────────────────
# Вердикт/коды/blocking раньше жили только в in-memory stage_events (TTL
# 900 c) и в journal-окне → инцидент нельзя было разобрать по durable
# каналу. SUMMARY_L2_STAGE эмитится всегда (вкл. прод-путь от source
# window) → те же числа/коды кладутся в metrics → counts события.
MAX_DURABLE_FINDING_CODES = 8


def _durable_review_metrics(metrics: dict, verdict: ReviewVerdict | None) -> None:
    """Записать в metrics durable-исход ревью (R17: коды/числа, не тексты)."""
    if verdict is None:
        return
    metrics["l2_review_last_verdict"] = str(verdict.status)
    metrics["l2_review_blocking"] = int(verdict.blocking_count)
    codes = sorted({str(f.code) for f in verdict.findings})
    metrics["l2_review_finding_codes"] = codes[:MAX_DURABLE_FINDING_CODES]


def _revision_fixed_count(first_blocking: int | None,
                          verdict: ReviewVerdict | None) -> int:
    """§50.58: сколько blocking-находок закрыто bounded-ревизиями.

    Считается одинаково на approved И rejected пути (раньше rejected-путь
    оставлял дефолтный 0 — метрика читалась как «ревизии бесполезны»)."""
    if verdict is None:
        return 0
    return max(0, int(first_blocking or 0) - int(verdict.blocking_count))


def _log_review(*, run_id, chat_id, metrics, status, reason=None) -> None:
    logger.info(
        "L2_REVIEW | run_id=%s | chat_id=%s | status=%s | "
        "first_pass_approved=%d | findings_total=%d | revision_count=%d | "
        "revision_fixed=%d | revision_new=%d | final_approved=%d | "
        "legacy_after_review=%d | review_calls=%d | revision_calls=%d | "
        "degraded=%d | dropped_findings=%d | reason=%s",
        run_id or "none", chat_id, status,
        int(metrics.get("l2_first_pass_approved", 0)),
        int(metrics.get("l2_review_findings_total", 0)),
        int(metrics.get("l2_revision_count", 0)),
        int(metrics.get("l2_revision_fixed_count", 0)),
        int(metrics.get("l2_revision_new_findings", 0)),
        int(metrics.get("l2_final_approved", 0)),
        int(metrics.get("l2_legacy_after_review", 0)),
        int(metrics.get("l2_review_calls", 0)),
        int(metrics.get("l2_revision_calls", 0)),
        int(metrics.get(METRIC_REVIEW_DEGRADED, 0)),
        int(metrics.get("l2_review_dropped_findings", 0)),
        reason or "-")


def _stage_event(stage, *, attempt, status, reason_code=None,
                 started=None, input_count=None, output_count=None,
                 provider=None, model=None, fallback_target=None,
                 repair_target=None, review_attempt=None, verdict=None,
                 finding_codes=None, blocking_count=None, paragraph_ids=None,
                 revision_target=None, revision_result=None,
                 revision_failure_reason=None,
                 deterministic_validation_codes=None,
                 finish_reason=None, usage=None, chars=None,
                 text_digest=None, clock=None, decision=None) -> dict:
    """Append-only stage event (§50.54; R17-safe: числа/коды/id).

    UR-26.5/UR-30.4 (payload-наблюдаемость): аддитивные поля ``finish_reason``
    (код завершения), ``usage`` ({input_tokens, output_tokens}), ``chars``,
    ``text_digest`` (digest сырого ответа стадии, blake2s 16 hex — без текста),
    ``clock`` (наличие ChatClock-блока в исходящем payload'е, честный код
    пропуска) и ``decision`` (явный код решения/результата)."""
    return {
        "stage": stage,
        "attempt": int(attempt),
        "status": status,
        "reason_code": reason_code,
        "started_at": started,
        "finished_at": time.time(),
        "input_count": input_count,
        "output_count": output_count,
        "provider": provider,
        "model": model,
        "finish_reason": finish_reason,
        "usage": usage,
        "chars": chars,
        "text_digest": text_digest,
        "clock": clock,
        "decision": decision,
        "fallback_target": fallback_target,
        "repair_target": repair_target,
        # T-4877: диагноза rejection без raw text/prompt (коды/id/числа).
        "review_attempt": review_attempt,
        "verdict": verdict,
        "finding_codes": list(finding_codes) if finding_codes else None,
        "blocking_count": blocking_count,
        "paragraph_ids": list(paragraph_ids) if paragraph_ids else None,
        "revision_target": revision_target,
        "revision_result": revision_result,
        "revision_failure_reason": revision_failure_reason,
        "deterministic_validation_codes": (
            list(deterministic_validation_codes)
            if deterministic_validation_codes else None),
    }


def _record(ctx, event: dict) -> None:
    """Append-only в RunContext.stage_events (если ctx передан)."""
    if ctx is None:
        return
    try:
        events = getattr(ctx, "stage_events", None)
        if isinstance(events, list):
            events.append(event)
    except Exception:      # pragma: no cover - best-effort
        pass


# ── Канал LLM (тот же транзит, что Writer) ─────────────────────────────────


def _extract_usage(value):
    from services.summary_l2_writer import _extract_usage as _impl
    return _impl(value)


def _payload_clock_meta(snap, messages, chat_id):
    """Честная clock-мета ФАКТИЧЕСКОГО исходящего payload'а (UR-30.4).

    ``snap`` — answer-снапшот стадии; блок прикрепляется к последнему
    user-сообщению при вызове — мета строится по реконструированному
    payload'у (тот же attach, идемпотентный), а не по ожиданиям. Без
    чата/снапшота — явный skip-код. Никогда не бросает."""
    try:
        if chat_id is None:
            return {"clock_included": False, "skip_reason": "no_chat_id"}
        if snap is None:
            return {"clock_included": False, "skip_reason": "no_snapshot"}
        from services import chat_clock as _cc
        attached = _cc.attach_time_context(messages, snap,
                                           phase=_cc.PHASE_ANSWER)
        meta = _cc.outbound_clock_meta(attached)
        return meta or {"clock_included": False,
                        "skip_reason": "no_time_block"}
    except Exception:      # pragma: no cover - best-effort
        return {"clock_included": False, "skip_reason": "no_time_block"}


async def _call_llm(llm, slot: L2Slot, messages, *, correlation_id,
                    llm_call=None, operation: str = "reviewer",
                    time_snap=None) -> tuple[str, dict]:
    """Один логический вызов через существующий канал Writer (dedicated
    slot/глобальная модель). Возвращает ``(raw, usage)``; сетевые ошибки —
    наверх (LLMError/Exception).

    ASAP 4.1 волна 4 (T-4612): ``operation`` — честная метка supervised
    вызова (reviewer/revision) для LLMExecutionSupervisor (ADR-1028-8 D5).

    UR-C-CLOCK (UR-26.5): ``time_snap`` — answer-снапшот ChatClock стадии
    review/revision; блок добавляется в последний user-блок идемпотентно
    (ровно один блок на payload)."""
    if time_snap is not None:
        try:
            from services import chat_clock as _cclock
            messages = _cclock.attach_time_context(
                messages, time_snap, phase=_cclock.PHASE_ANSWER)
        except Exception:      # pragma: no cover - fail-open honest
            pass
    if llm_call is not None:
        raw_value = await llm_call(messages)
        raw, usage = _normalise_call_result(raw_value)
        return raw, (usage if isinstance(usage, dict) else {})
    call = _make_llm_call(llm, slot, correlation_id, operation=operation)
    raw_value = await call(messages)
    raw, usage = _normalise_call_result(raw_value)
    return raw, (usage if isinstance(usage, dict) else {})


# ── Bounded loop (§50.24/§50.25; ADR D3/D5) ────────────────────────────────

async def _with_active_role(system: str, *, chat_id, run_id) -> str:
    """Attach the same active chat personality to a prose revision call."""
    if chat_id is None:
        return system
    try:
        from services import prompt_composer as _pc
        composed, _manifest = await _pc.compose_speech_system(
            chat_id=int(chat_id), writer="summary_l2_reviser",
            run_id=run_id, base_prompt=system, base_source="code",
            profile=_pc.PROFILE_SPEECH_PLAIN, channel="plain",
            html_safe=False, include_mode_block=False, identity_text="",
            identity_skipped="duplicate_of_persona",
            plan_skip="no_l1_plan_in_genre",
            humor_skip="genre_argued_analysis", include_speech_base=True)
        return composed or system
    except Exception:
        logger.warning("summary_l2_review: role compose failed — base kept | "
                       "chat=%s", chat_id, exc_info=True)
        return system


async def run_l2_with_review(llm, package, *, service=None,
                             correlation_id=None, chat_id=None,
                             slot=None, reviewer_slot=None,
                             llm_call=None, reviewer_call=None,
                             revision_call=None, ctx=None,
                             writer_source_input=None, writer_length=None,
                             semantic_map=None, source_window_content=None,
                             evidence_slices=None, review_full_window=True,
                             review_payload_items=None,
                             source_message_ids=None,
                             anchor_map=None) -> L2Result:
    """L2-стадия с bounded review: Draft → Validate → Review → (×2 Revision)
    → APPROVED | Legacy | review_degraded.

    Writer — существующий ``run_l2`` (ровно 1 вызов + детерминированная
    валидация/repair внутри). Reviewer/Revision — этот модуль. Потолок
    логических вызовов ``CALL_BUDGET_L2_STAGE=6`` закреплён проверкой перед
    каждым вызовом. Kill-switch ``SUMMARY_L2_REVIEW_ENABLED=OFF``: вызывающий
    (генератор) не заходит сюда — бит-в-бит прежний single-call путь.

    ASAP 4.1 волна 3 (T-4610, spec §2 B.4; ADR-1028-8 D4/AM-4) — аддитивно:
      * ``writer_source_input``/``writer_length`` — WriterInput от Full
        SourceWindow (T-4609);
      * ``source_window_content`` — Full SourceWindow в контексте Reviewer
        (system-канон + блок источника);
      * ``evidence_slices`` — overflow-поверхность (slices против оригинала);
      * ``semantic_map`` — структурные подсказки (ReviewResult = Draft +
        Full SourceWindow + SemanticMap).
    Bounded revision ×2 / patch-контракт / progress criterion — БЕЗ изменений.

      * ``review_full_window``/``review_payload_items`` — overflow-режим
        Reviewer: slices строятся от evidence черновика детерминированно из
        SourceWindow (никогда только FactPackage);
      * ``source_message_ids`` — id-space РЕАЛЬНОГО окна: находки/revision
        могут доказываться refs из окна (id-window ⊇ пакета; R6-B-007).

    Возвраты:
      * ``ok`` + документ — approved (first-pass или после ревизии);
      * ``ok`` + ``l2_review_degraded=1`` — reviewer outage при пройденной
        deterministic-валидации (§50.29/ADR D3.5: publish degraded);
      * ``invalid`` ``l2_review_rejected`` — blocking findings не сошли после
        bounded revision / бюджет исчерпан / нет прогресса (§50.25) →
        вызывающий идёт в Legacy (перечень §50.2);
      * ``invalid`` ``l2_review_unusable`` — вердикт unusable (статья широко
        противоречит пакету) → Legacy немедленно;
      * writer-фейл (не usable) возвращается как есть — прежняя семантика.
    """
    started = time.perf_counter()
    if correlation_id is None:
        try:
            from services import prompt_composer as _pc
            _speech_run_id = _pc.new_response_id("summary_l2")
        except Exception:
            _speech_run_id = correlation_id
    else:
        _speech_run_id = correlation_id

    def _elapsed() -> float:
        return (time.perf_counter() - started) * 1000.0

    # 1. Writer (вызов #1) — прежний контракт без изменений.
    draft = await _writer_call(llm, package, service=service,
                               correlation_id=_speech_run_id, chat_id=chat_id,
                               slot=slot, llm_call=llm_call,
                               source_input=writer_source_input,
                               length=writer_length,
                               anchor_map=anchor_map, ctx=ctx)
    if not draft.usable:
        return draft
    if not l2_review_enabled():
        # Defense-in-depth: генератор уже не заходит сюда при OFF.
        return draft

    document = draft.document
    anchor_mode = anchor_review_enabled(anchor_map)
    # T-4610 (R6-B-007): при переданных id окна ReviewResult сверяется
    # против пакета ∪ РЕАЛЬНОГО окна (refs из source валидны).
    run_package = package
    if source_message_ids:
        try:
            from services.summary_fact_view import ensure_full_id_space
            run_package = ensure_full_id_space(package, source_message_ids)
        except Exception:      # fail-open (augment не блокирует review)
            run_package = package
    roster = build_participant_roster(package)
    metrics = _review_metrics()
    # Duck-typing: тестовые/альтернативные writer-результаты могут не нести
    # полный L2Result-контракт (metrics/usage) — читаем защитно.
    draft_metrics = getattr(draft, "metrics", None) or {}
    metrics.update(dict(draft_metrics))
    try:
        reviewer = reviewer_slot or resolve_l2_reviewer_slot()
    except Exception as exc:      # слот-ошибка = reviewer outage (§50.29)
        return _degraded_or_legacy(draft, document, metrics,
                                   reason="reviewer_slot_failed",
                                   correlation_id=correlation_id,
                                   chat_id=chat_id, exc=exc)

    source_review_system = SUMMARY_L2_REVIEWER_SYSTEM_PROMPT
    if source_window_content or evidence_slices:
        source_review_system = (
            SUMMARY_L2_REVIEWER_SYSTEM_PROMPT
            + SUMMARY_L2_REVIEWER_SOURCE_BLOCK)
    if evidence_slices is None and not review_full_window \
            and review_payload_items:
        # T-4610 (spec §2 B.4, CAPACITY_OVERFLOW Reviewer): полный window не
        # влезает → evidence-slices абзацев (evidence_message_ids +
        # reply-контекст) разворачиваются детерминированно из SourceWindow;
        # никогда только FactPackage.
        evidence_slices = build_review_evidence_slices(
            document, review_payload_items)
        if evidence_slices:
            source_review_system = (
                SUMMARY_L2_REVIEWER_SYSTEM_PROMPT
                + SUMMARY_L2_REVIEWER_SOURCE_BLOCK)
            logger.info(
                "L2_REVIEW_EVIDENCE_SLICES | run_id=%s | chat_id=%s | "
                "slices=%d", correlation_id or "none", chat_id,
                len(evidence_slices))

    if anchor_mode:
        # ASAP 4.2 D1 (AM-1): Reviewer в AnchorSpace — вердикт с reason-кодами
        # и source_anchors (R8-D-001); raw message_id не контракт.
        source_review_system = (source_review_system + "\n\n"
                                + SUMMARY_L2_REVIEWER_ANCHORS_BLOCK)

    deterministic_findings: list[dict] = []
    calls = 1                     # writer
    revisions_done = 0
    patch_failures = 0
    last_revision_burned = False
    # UR-C-CLOCK (UR-26.5): один answer-снапшот ChatClock на стадию
    # review/revision прогона (часы чата для «свежести» документов).
    _rev_time_snap = None
    try:
        if chat_id is not None:
            from services import chat_clock as _cclock
            _rev_time_snap = await _cclock.snapshot(chat_id)
    except Exception:      # pragma: no cover - fail-open honest
        _rev_time_snap = None
    # ASAP 5 D4: fingerprint-стагнация вместо count-критерия (§50.25).
    prev_fps: frozenset = frozenset()
    prev_doc_fp: str | None = None
    first_blocking: int | None = None
    seen_codes: set[str] = set()
    first_findings_total = 0
    current_doc = document
    # T-4876: findings/validator context — всегда от ТЕКУЩЕГО validated_doc
    # (после успешной revision пересчитываются от current_doc/current metrics).
    current_doc_metrics: dict = dict(draft_metrics)
    last_verdict: ReviewVerdict | None = None
    dropped_total = 0

    while True:
        # ── Review (≤3 за стадию) ───────────────────────────────────────
        if metrics["l2_review_calls"] >= MAX_REVIEWS \
                or calls >= CALL_BUDGET_L2_STAGE:
            break
        deterministic_findings = _deterministic_findings_from_metrics(
            current_doc_metrics)
        deterministic_codes = [f["code"] for f in deterministic_findings]
        review_started = time.time()
        # UR-26.5/UR-30.4: payload стадии собирается явно — messages вынесены
        # для честной фиксации наличия ChatClock-блока в исходящем payload'е.
        review_messages = [
            {"role": "system",
             "content": source_review_system},
            {"role": "user",
             "content": build_review_content(
                 package, current_doc, roster, deterministic_findings,
                 source_window_content=source_window_content,
                 semantic_map=semantic_map,
                 evidence_slices=evidence_slices)},
        ]
        _review_clock = _payload_clock_meta(
            _rev_time_snap, review_messages, chat_id)
        try:
            raw, _usage = await _call_llm(
                llm, reviewer, review_messages,
                correlation_id=correlation_id, llm_call=reviewer_call,
                operation="reviewer", time_snap=_rev_time_snap)
        except Exception as exc:  # noqa: BLE001 - outage-путь §50.29
            _record(ctx, _stage_event(
                "l2_reviewer", attempt=metrics["l2_review_calls"] + 1,
                status="error", reason_code=type(exc).__name__,
                started=review_started, input_count=len(current_doc.get(
                    "paragraphs") or [])))
            return _degraded_or_legacy(
                draft, current_doc, metrics,
                reason=f"reviewer_{type(exc).__name__}",
                correlation_id=correlation_id, chat_id=chat_id, exc=exc)
        calls += 1
        metrics["l2_review_calls"] += 1
        anchor_issues: list = []
        if anchor_mode:
            anchor_data = parse_json_object(str(raw or ""))
            raw_status = str((anchor_data or {}).get("status")
                             or "").strip().lower() \
                if isinstance(anchor_data, dict) else ""
            if not isinstance(anchor_data, dict):
                verdict = ReviewVerdict(status=VERDICT_UNUSABLE, findings=(),
                                        raw_status="invalid",
                                        reason="review_invalid_json")
            elif raw_status not in VERDICT_STATUSES:
                verdict = ReviewVerdict(status=VERDICT_UNUSABLE, findings=(),
                                        raw_status="invalid",
                                        reason="review_invalid_status")
            else:
                anchor_res = validate_anchor_review_result(
                    anchor_data, anchor_map,
                    paragraph_count=len(current_doc.get("paragraphs") or []))
                anchor_issues = list(anchor_res.issues)
                verdict = _verdict_from_anchor_result(anchor_res, anchor_map)
        else:
            verdict = parse_review_verdict(raw, package=run_package,
                                           document=current_doc)
        dropped_total += verdict.dropped_findings
        if verdict.outage:
            _record(ctx, _stage_event(
                "l2_reviewer", attempt=metrics["l2_review_calls"],
                status="degraded", reason_code=verdict.reason,
                started=review_started))
            return _degraded_or_legacy(
                draft, current_doc, metrics, reason=verdict.reason or
                "reviewer_invalid_verdict",
                correlation_id=correlation_id, chat_id=chat_id)
        _record(ctx, _stage_event(
            "l2_reviewer", attempt=metrics["l2_review_calls"],
            status=verdict.status,
            reason_code=f"findings={len(verdict.findings)}",
            started=review_started,
            input_count=len(current_doc.get("paragraphs") or []),
            review_attempt=metrics["l2_review_calls"],
            verdict=verdict.status,
            finding_codes=[f.code for f in verdict.findings],
            blocking_count=verdict.blocking_count,
            paragraph_ids=sorted({
                f.paragraph_index for f in verdict.findings
                if f.paragraph_index is not None}),
            deterministic_validation_codes=deterministic_codes,
            finish_reason=str(verdict.raw_status or verdict.status),
            usage=(_usage if isinstance(_usage, dict) else None),
            chars=len(str(raw or "")),
            text_digest=_stage_events_mod.text_digest(raw),
            clock=_review_clock,
            model=str(getattr(reviewer, "model", "") or "") or None,
            provider=_stage_events_mod.provider_host(
                getattr(reviewer, "base_url", "")),
            decision=f"verdict={verdict.status}"))
        last_verdict = verdict
        if verdict.status == VERDICT_APPROVED:
            break
        if verdict.status == VERDICT_UNUSABLE:
            # ── ASAP 5 D3: unusable server-gate ─────────────────────────
            # Raw unusable terminal ТОЛЬКО с evidence-квотой (≥2 независимых
            # hard findings или deterministic proof). Иначе — даунгрейд до
            # needs_fixes: findings остаются blocking-набором и идут в
            # bounded repair (прод-факт: 8/8 fallbacks были raw-unusable
            # без разбора).
            if _unusable_gate_accepts(verdict, current_doc_metrics):
                metrics["l2_unusable_gate"] = 1
                # Статья широко противоречит пакету (§50.2) → Legacy
                # немедленно (server-подтверждённый unusable, §4.1).
                metrics["l2_legacy_after_review"] = 1
                metrics["l2_review_dropped_findings"] = dropped_total
                metrics["l2_revision_fixed_count"] = _revision_fixed_count(
                    first_blocking, verdict)
                _durable_review_metrics(metrics, verdict)
                _log_review(run_id=correlation_id, chat_id=chat_id,
                            metrics=metrics, status="unusable",
                            reason=REASON_L2_REVIEW_UNUSABLE)
                return invalid_result(REASON_L2_REVIEW_UNUSABLE,
                                      duration_ms=_elapsed(),
                                      metrics=metrics)
            # Даунгрейд фиксируется в трейсе отдельным событием (D3/D17).
            metrics["l2_unusable_gate_downgrades"] = (
                int(metrics.get("l2_unusable_gate_downgrades", 0)) + 1)
            _record(ctx, _stage_event(
                "l2_reviewer", attempt=metrics["l2_review_calls"],
                status="needs_fixes", reason_code=REASON_L2_UNUSABLE_GATE,
                started=review_started, verdict="unusable",
                finding_codes=[f.code for f in verdict.findings],
                blocking_count=verdict.blocking_count,
                paragraph_ids=sorted({
                    f.paragraph_index for f in verdict.findings
                    if f.paragraph_index is not None}),
                deterministic_validation_codes=deterministic_codes))
            logger.info(
                "L2_UNUSABLE_GATE | run_id=%s | chat_id=%s — unusable "
                "downgraded to needs_fixes (evidence quota not met)",
                correlation_id or "none", chat_id)
            verdict = dataclasses.replace(verdict,
                                          status=VERDICT_NEEDS_FIXES)
            if not verdict.findings:
                # Основания для revision нет (0 findings — нечем ремонтировать),
                # документ deterministic-валиден → degraded publish
                # (та же fail-soft механика §50.29, не потеря документа).
                return _degraded_or_legacy(
                    draft, current_doc, metrics,
                    reason=REASON_L2_UNUSABLE_GATE,
                    correlation_id=correlation_id, chat_id=chat_id)
        # ── NEEDS_FIXES: решения о ревизии (§50.24/§50.25) ──────────────
        if first_findings_total == 0:
            first_findings_total = len(verdict.findings)
            metrics["l2_review_findings_total"] = first_findings_total
            first_blocking = verdict.blocking_count
        else:
            # §50.58: НОВЫЕ коды замечаний после первой ревизии (считаются
            # ДО обновления seen_codes — иначе собственные коды вердикта
            # затирают дифф).
            new_now = len({f.code for f in verdict.findings} - seen_codes)
            metrics["l2_revision_new_findings"] = max(
                int(metrics.get("l2_revision_new_findings", 0)), new_now)
        seen_codes.update(f.code for f in verdict.findings)
        if revisions_done >= MAX_REVISIONS:
            break                       # autonomous-циклов больше нет
        if calls >= CALL_BUDGET_L2_STAGE:
            break                       # бюджет исчерпан
        # D4: progress = старый hard-fingerprint исправлен
        # (prev_fps − curr_fps ≠ ∅) — даже при новых находках («исправлен
        # old + найден new» ≠ ноль прогресса). Стагнация: тот же
        # fingerprint-набор после repair, ИЛИ документ не изменился (hash).
        # Count — только вторичный сигнал в трейсе (blocking_count выше).
        curr_fps = _hard_fingerprints(verdict)
        curr_doc_fp = _document_fingerprint(current_doc)
        if prev_doc_fp is not None and not last_revision_burned:
            fixed_old = bool(prev_fps - curr_fps)
            doc_changed = curr_doc_fp != prev_doc_fp
            if not fixed_old or not doc_changed:
                metrics["l2_stagnation_fingerprint"] = 1
                _record(ctx, _stage_event(
                    "revision", attempt=revisions_done,
                    status="stagnated",
                    reason_code=REASON_L2_STAGNATION_FINGERPRINT,
                    finding_codes=[f.code for f in verdict.findings],
                    blocking_count=verdict.blocking_count,
                    paragraph_ids=sorted({
                        f.paragraph_index for f in verdict.findings
                        if f.paragraph_index is not None}),
                    repair_target=repair_target,
                    revision_target=repair_target,
                    revision_result="stagnated",
                    revision_failure_reason=None,
                    deterministic_validation_codes=deterministic_codes))
                logger.info(
                    "L2_STAGNATION_FINGERPRINT | run_id=%s | chat_id=%s — "
                    "no hard-finding progress after repair, stop cycle",
                    correlation_id or "none", chat_id)
                break
        prev_fps = curr_fps
        prev_doc_fp = curr_doc_fp
        # ── Revision (≤2, patch primary / full-doc escape-hatch) ────────
        paragraphs_now = current_doc.get("paragraphs") or []
        findings_paragraphs = {f.paragraph_index for f in verdict.findings
                               if f.paragraph_index is not None}
        # ADR D5: full-doc escape-hatch — findings покрывают СТРОГО >50%
        # абзацев, ИЛИ патч уже провалил deterministic-валидацию.
        # Интерпретация (б) «дважды невалидный патч» при бюджете ×2:
        # первая невалидная попытка патча активирует full-doc на следующей
        # (последней) ревизии — иначе «дважды» съело бы весь бюджет на
        # заведомо сломанный режим (потолок ≤2 ревизий не меняется).
        findings_majority = bool(paragraphs_now) and \
            len(findings_paragraphs) * 2 > len(paragraphs_now)
        # UR-26.5/UR-30.4: payload revision-стадии — messages/clock/usage
        # собираются в ветках ниже; финальное событие несёт digest/clock.
        rev_messages = None
        rev_clock = None
        use_full_doc = (
            (not revision_patch_enabled())
            or patch_failures >= 1
            or findings_majority)
        revision_started = time.time()
        # F1 аудита 23.10: ревизия покрывает ВСЕ абзацы, где Reviewer
        # заявил находки (раньше — только anchor_issues[0]). Один вызов на
        # итерацию: бюджет ≤2 ревизий/≤6 логических вызовов не меняется.
        issues_by_paragraph = group_issues_by_paragraph(anchor_issues) \
            if (anchor_mode and anchor_issues) else {}
        targeted_ids = sorted(issues_by_paragraph)
        if len(targeted_ids) > 1:
            entries = []
            for pid in targeted_ids:
                para = paragraphs_now[pid] \
                    if 0 <= pid < len(paragraphs_now) else {}
                entries.append({
                    "paragraph_id": pid,
                    "paragraph": para,
                    "issues": issues_by_paragraph[pid],
                    "source_excerpts": _anchor_source_excerpts_many(
                        issues_by_paragraph[pid], anchor_map,
                        review_payload_items),
                })
            try:
                rev_messages = [
                    {"role": "system",
                     "content": await _with_active_role(
                         SUMMARY_L2_REVISER_SYSTEM_PROMPT + "\n\n"
                         + SUMMARY_L2_TARGETED_REVISION_ANCHORS_BLOCK,
                         chat_id=chat_id, run_id=_speech_run_id)},
                    {"role": "user",
                     "content": build_targeted_revision_batch_content(
                         entries=entries,
                         title=str(current_doc.get("title") or ""))},
                ]
                rev_clock = _payload_clock_meta(
                    _rev_time_snap, rev_messages, chat_id)
                raw_rev, _usage = await _call_llm(
                    llm, reviewer, rev_messages,
                    correlation_id=correlation_id, llm_call=revision_call,
                    operation="revision", time_snap=_rev_time_snap)
            except Exception as exc:  # noqa: BLE001 - revision outage
                _record(ctx, _stage_event(
                    "revision", attempt=revisions_done + 1, status="error",
                    reason_code=type(exc).__name__, started=revision_started,
                    repair_target="targeted_batch",
                    revision_target="targeted_batch",
                    revision_result="error",
                    revision_failure_reason=f"revision_{type(exc).__name__}"))
                return _degraded_or_legacy(
                    draft, current_doc, metrics,
                    reason=f"revision_{type(exc).__name__}",
                    correlation_id=correlation_id, chat_id=chat_id, exc=exc)
            calls += 1
            metrics["l2_revision_calls"] += 1
            revisions_done += 1
            metrics["l2_revision_count"] = revisions_done
            revised, reason = apply_targeted_revision_batch(
                current_doc, raw_rev, anchor_map=anchor_map,
                package=run_package, allowed_paragraph_ids=targeted_ids)
            repair_target = "targeted_batch"
        elif targeted_ids:
            targeted_issue = issues_by_paragraph[targeted_ids[0]][0]
            # ASAP 4.2 D1 (AM-1; R8-D-002): targeted revision — ТОЛЬКО
            # проблемный абзац + source excerpts (bounded; whole-article
            # regen не вызывается).
            para_id = int(targeted_issue.paragraph_id)
            para = paragraphs_now[para_id] \
                if 0 <= para_id < len(paragraphs_now) else {}
            excerpts = _anchor_source_excerpts(
                targeted_issue, anchor_map, review_payload_items)
            try:
                rev_messages = [
                    {"role": "system",
                     "content": await _with_active_role(
                         SUMMARY_L2_REVISER_SYSTEM_PROMPT + "\n\n"
                         + SUMMARY_L2_TARGETED_REVISION_ANCHORS_BLOCK,
                         chat_id=chat_id, run_id=_speech_run_id)},
                    {"role": "user",
                     "content": build_targeted_revision_content(
                         paragraph=para, paragraph_id=para_id,
                         issue=targeted_issue, source_excerpts=excerpts,
                         title=str(current_doc.get("title") or ""))},
                ]
                rev_clock = _payload_clock_meta(
                    _rev_time_snap, rev_messages, chat_id)
                raw_rev, _usage = await _call_llm(
                    llm, reviewer, rev_messages,
                    correlation_id=correlation_id, llm_call=revision_call,
                    operation="revision", time_snap=_rev_time_snap)
            except Exception as exc:  # noqa: BLE001 - revision outage
                _record(ctx, _stage_event(
                    "revision", attempt=revisions_done + 1, status="error",
                    reason_code=type(exc).__name__, started=revision_started,
                    repair_target="targeted", revision_target="targeted",
                    revision_result="error",
                    revision_failure_reason=f"revision_{type(exc).__name__}"))
                return _degraded_or_legacy(
                    draft, current_doc, metrics,
                    reason=f"revision_{type(exc).__name__}",
                    correlation_id=correlation_id, chat_id=chat_id, exc=exc)
            calls += 1
            metrics["l2_revision_calls"] += 1
            revisions_done += 1
            metrics["l2_revision_count"] = revisions_done
            revised, reason = apply_targeted_revision(
                current_doc, raw_rev, anchor_map=anchor_map,
                package=run_package, paragraph_id=para_id)
            repair_target = "targeted"
        else:
            try:
                rev_messages = [
                    {"role": "system",
                     "content": await _with_active_role(
                         SUMMARY_L2_REVISER_SYSTEM_PROMPT,
                         chat_id=chat_id, run_id=_speech_run_id)},
                    {"role": "user",
                     "content": build_revision_content(
                         package, current_doc, verdict.findings,
                         full_doc=use_full_doc,
                         source_window_content=source_window_content,
                         semantic_map=semantic_map)},
                ]
                rev_clock = _payload_clock_meta(
                    _rev_time_snap, rev_messages, chat_id)
                raw_rev, _usage = await _call_llm(
                    llm, reviewer, rev_messages,
                    correlation_id=correlation_id, llm_call=revision_call,
                    operation="revision", time_snap=_rev_time_snap)
            except Exception as exc:  # noqa: BLE001 - revision outage
                _record(ctx, _stage_event(
                    "revision", attempt=revisions_done + 1, status="error",
                    reason_code=type(exc).__name__, started=revision_started,
                    repair_target="patch" if not use_full_doc else "full_doc",
                    revision_target="patch" if not use_full_doc else "full_doc",
                    revision_result="error",
                    revision_failure_reason=f"revision_{type(exc).__name__}"))
                return _degraded_or_legacy(
                    draft, current_doc, metrics,
                    reason=f"revision_{type(exc).__name__}",
                    correlation_id=correlation_id, chat_id=chat_id, exc=exc)
            calls += 1
            metrics["l2_revision_calls"] += 1
            revisions_done += 1
            metrics["l2_revision_count"] = revisions_done
            if use_full_doc:
                revised, reason = apply_full_revision(raw_rev,
                                                      package=run_package)
                repair_target = "full_doc"
            else:
                revised, reason = apply_revision_patch(current_doc, raw_rev,
                                                       package=run_package)
                repair_target = "patch"
        _record(ctx, _stage_event(
            "revision", attempt=revisions_done,
            status="ok" if revised is not None else "invalid",
            reason_code=reason, started=revision_started,
            input_count=len(paragraphs_now),
            output_count=len((revised or {}).get("paragraphs") or []),
            repair_target=repair_target, revision_target=repair_target,
            revision_result="ok" if revised is not None else "invalid",
            revision_failure_reason=(None if revised is not None
                                     else str(reason or "revision_invalid")),
            finish_reason=("revision_applied" if revised is not None
                           else "revision_invalid"),
            usage=(_usage if isinstance(_usage, dict) else None),
            chars=len(str(raw_rev or "")),
            text_digest=_stage_events_mod.text_digest(raw_rev),
            clock=rev_clock,
            model=str(getattr(reviewer, "model", "") or "") or None,
            provider=_stage_events_mod.provider_host(
                getattr(reviewer, "base_url", "")),
            decision=("revision_applied" if revised is not None
                      else f"revision_invalid:{str(reason or 'invalid')}")))
        # T-4624 (spec §7.3; §42 ТЗ): SUMMARY_REVISION_RESULT — каждый
        # шаг bounded revision виден в mca_events (attempt/patch-target,
        # R17-числа). Fail-open; gated реальным transport'ом.
        try:
            from services import pipeline_events as _pe
            _pe.revision_result(
                correlation_id, chat_id=chat_id, attempt=revisions_done,
                usable=revised is not None, repair_target=repair_target,
                reason_code=None if revised is not None
                else str(reason or "revision_invalid"))
        except Exception:      # pragma: no cover - эмиссия не рвёт
            pass
        if revised is None:
            # Невалидная ревизия активирует full-doc escape-hatch (ADR D5);
            # сам документ не меняется, прогресс-критерий на сгоревшую
            # ревизию не срабатывает (см. выше).
            if repair_target == "patch":
                patch_failures += 1
            last_revision_burned = True
            continue
        last_revision_burned = False
        if repair_target == "patch":
            patch_failures = 0
        current_doc = revised
        # T-4876: metrics/findings следующей review-итерации — от ТЕКУЩЕГО
        # validated-документа (единый §99-валидатор, без сети). W1-A:
        # при ошибке пересчёта сохраняются последние известные metrics —
        # deterministic proof (unresolved-блокеры) не исчезает.
        current_doc_metrics = _revalidate_metrics(
            current_doc, run_package, anchor_mode=anchor_mode,
            anchor_map=anchor_map, fallback=current_doc_metrics)

    # ── Итог цикла ──────────────────────────────────────────────────────
    if last_verdict is not None and last_verdict.status == VERDICT_APPROVED:
        metrics["l2_final_approved"] = 1
        if first_findings_total == 0 and metrics["l2_revision_count"] == 0:
            metrics["l2_first_pass_approved"] = 1
        else:
            # §50.58: сколько blocking-находок первой ревизии закрыто.
            metrics["l2_revision_fixed_count"] = _revision_fixed_count(
                first_blocking, last_verdict)
        metrics["l2_review_dropped_findings"] = dropped_total
        _durable_review_metrics(metrics, last_verdict)
        _log_review(run_id=correlation_id, chat_id=chat_id, metrics=metrics,
                    status="approved")
        return _ok_result(current_doc, metrics, draft, _elapsed())
    # NEEDS_FIXES после исчерпания bounded-цикла (§50.2/§50.24) —
    # ASAP 5 D5: soft-only набор НЕ выбрасывает пригодный Hybrid
    # (документ deterministic-валиден → degraded publish, механика §50.29);
    # остались HARD findings или deterministic hard proof → Legacy
    # (fail-closed, INV-1 — случай §4.1 «подтверждённая HARD corruption»).
    remaining_hard = (
        _deterministic_unusable_proof(current_doc_metrics)
        or any(finding_class(f.code) == FINDING_CLASS_HARD
               for f in (last_verdict.findings if last_verdict else ())))
    # F2 аудита 23.10: та же durable-диагностика и на НЕ-approved исходах —
    # именно rejected/unusable раны разбираются постфактум.
    metrics["l2_revision_fixed_count"] = _revision_fixed_count(
        first_blocking, last_verdict)
    _durable_review_metrics(metrics, last_verdict)
    if not remaining_hard:
        return _degraded_or_legacy(
            draft, current_doc, metrics,
            reason="l2_soft_only_needs_fixes",
            correlation_id=correlation_id, chat_id=chat_id)
    metrics["l2_legacy_after_review"] = 1
    metrics["l2_review_dropped_findings"] = dropped_total
    _log_review(run_id=correlation_id, chat_id=chat_id, metrics=metrics,
                status="rejected", reason=REASON_L2_REVIEW_REJECTED)
    return invalid_result(REASON_L2_REVIEW_REJECTED,
                          duration_ms=_elapsed(), metrics=metrics)


async def _writer_call(llm, package, *, service, correlation_id, chat_id,
                       slot, llm_call, source_input=None, length=None,
                       anchor_map=None, ctx=None) -> L2Result:
    from services.summary_l2_writer import run_l2
    return await run_l2(llm, package, service=service,
                        correlation_id=correlation_id, chat_id=chat_id,
                        slot=slot, llm_call=llm_call,
                        source_input=source_input, length=length,
                        anchor_map=anchor_map, ctx=ctx)


def _quote_unverified_is_live(metrics: dict) -> bool:
    """Живая ли подсказка ``quote_unverified_count`` (аудит 23.10, RCA §3).

    Счётчик исторический: ``quotes_total − quotes_verified`` ДО
    детерминированного ремонта — repaired/removed цитаты остаются в
    документе в безопасной форме, поэтому после успешной валидации он
    почти всегда >0 при ``quotes_verified=0`` (прод: 41/6/11 при нуле
    verified). Ревьюер получал «41 непроверенная цитата» про документ, где
    кавычек для проверки уже нет → шум в findings.

    Находкой счётчик остаётся только когда учёт НЕ закрыт
    (``verified + repaired + removed < total``) или есть живой
    unresolved-блокер. Без accounting-полей (legacy/OFF-путь kill-switch'а)
    сигнал сохраняется — не скрываем возможную живую проблему."""
    if metrics.get("quote_unresolved_blockers"):
        return True
    total = metrics.get("quotes_total")
    if isinstance(total, bool) or not isinstance(total, int) or total <= 0:
        return True
    accounted = sum(
        int(metrics.get(key) or 0)
        for key in ("quotes_verified", "quotes_repaired", "quotes_removed"))
    return accounted < total


def _deterministic_findings_from_metrics(metrics: dict | None) -> list[dict]:
    """Детерминированные находки по АКТУАЛЬНЫМ metrics валидатора (§50.10;
    codes/числа, без текстов). T-4876: после каждой успешной revision findings
    пересчитываются от current_doc/current metrics, а не от исходного draft.
    W1-A: коды берутся ТОЛЬКО из живых unresolved-блокеров; история успешных
    ремонтов (``quote_repair_reason_codes``/union ``quote_reason_codes``,
    вкл. ``quote_attribution_repaired`` вне FINDING_CODES) в контекст
    ревьюера не подаётся. ``quote_unverified_count`` — только живой
    (см. :func:`_quote_unverified_is_live`)."""
    findings: list[dict] = []
    metrics = metrics or {}
    for code in metrics.get("quote_unresolved_blockers") or []:
        findings.append({"source": "deterministic", "code": code})
    keys = ["ids_stripped_count", "emphasis_dropped_count",
            "paragraphs_without_evidence"]
    if _quote_unverified_is_live(metrics):
        keys.insert(0, "quote_unverified_count")
    for key in keys:
        value = metrics.get(key)
        if isinstance(value, int) and value > 0:
            findings.append({"source": "deterministic", "code": key,
                             "count": value})
    return findings


def _deterministic_findings(draft: L2Result) -> list[dict]:
    """Детерминированные находки для контекста Reviewer (§50.10; из метрик
    deterministic-валидатора draft — codes/числа, без текстов)."""
    return _deterministic_findings_from_metrics(
        getattr(draft, "metrics", None) or {})


def _revalidate_metrics(document, package, *, anchor_mode: bool,
                        anchor_map, fallback: dict | None = None) -> dict:
    """T-4876: metrics валидатора для ТЕКУЩЕГО validated-документа (та же
    единственная §99-валидация, без сети). W1-A: ошибка/None-метрики
    пересчёта НЕ стирают proof молча — возвращаются последние известные
    metrics (``fallback``) + warning; иначе deterministic proof
    (unresolved-блокеры) исчезал бы из-за исключения пересчёта."""
    try:
        if anchor_mode:
            _canonical, metrics = validate_l2_document_anchors(
                document, package, anchor_map)
        else:
            _canonical, metrics = validate_l2_document(document, package)
        return dict(metrics or fallback or {})
    except Exception:      # pragma: no cover - защитная ветка: не fail-open
        logger.warning(
            "L2_REVALIDATE_METRICS_FAILED | revalidation error — keeping "
            "last known metrics (deterministic proof must not vanish)")
        return dict(fallback or {})


def _ok_result(document, metrics: dict, draft: L2Result,
               duration_ms: float) -> L2Result:
    merged = dict(metrics)
    usage = getattr(draft, "usage", None)
    return L2Result(status="ok", document=document,
                    invalid_reason=None, usage=usage, metrics=merged,
                    duration_ms=duration_ms)


def _degraded_or_legacy(draft: L2Result, document, metrics: dict, *,
                        reason: str, correlation_id, chat_id,
                        exc: BaseException | None = None) -> L2Result:
    """Reviewer outage → fail-soft (§50.29, ADR-1028-7 D3.5).

    Deterministic validator уже прошёл (draft usable = структурно валиден,
    evidence refs валидны, цитаты/ID/length проверены) → документ
    публикуется как ``review_degraded`` (metrics + WARN); не терять хороший
    документ из-за reviewer-таймаута. NB: «недоказуемый factual support →
    Legacy» покрывает deterministic-слой — сюда попадают только документы,
    его прошедшие.
    """
    logger.warning(
        "L2_REVIEW_DEGRADED | run_id=%s | chat_id=%s | reason=%s — "
        "publish degraded (deterministic checks passed)",
        correlation_id or "none", chat_id, reason)
    metrics[METRIC_REVIEW_DEGRADED] = 1
    if reason:
        # Точная причина деградации — для final_policy/трейса (ASAP 5 D5).
        metrics["l2_review_degraded_reason"] = str(reason)[:80]
    # F2 аудита 23.10: durable-вердикт присутствует на ВСЕХ исходах ревью.
    # outage/revision-ошибка не имеет валидного вердикта модели — честно
    # помечается degraded (не выдуманный approved/needs_fixes).
    metrics.setdefault("l2_review_last_verdict", "degraded")
    metrics.setdefault("l2_review_blocking", 0)
    metrics.setdefault("l2_review_finding_codes", [])
    _log_review(run_id=correlation_id, chat_id=chat_id, metrics=metrics,
                status="degraded", reason=reason)
    try:
        duration = float(draft.duration_ms)
    except (TypeError, AttributeError):
        duration = 0.0
    return _ok_result(document, metrics, draft, duration)


# ── Экспорт minimal surface для тестов/генератора ──────────────────────────

__all__ = [
    "CALL_BUDGET_L2_STAGE",
    "FINDING_CODES",
    "FINDING_CODE_TAXONOMY",
    "METRIC_REVIEW_DEGRADED",
    "MAX_REVISIONS",
    "REASON_L2_REVIEW_REJECTED",
    "REASON_L2_REVIEW_UNUSABLE",
    "REASON_L2_STAGNATION_FINGERPRINT",
    "REASON_L2_UNUSABLE_GATE",
    "ReviewFinding",
    "ReviewVerdict",
    "anchor_review_enabled",
    "apply_full_revision",
    "apply_revision_patch",
    "apply_targeted_revision",
    "apply_targeted_revision_batch",
    "build_participant_roster",
    "build_review_content",
    "build_review_evidence_slices",
    "build_revision_content",
    "finding_class",
    "finding_severity",
    "l2_review_enabled",
    "parse_review_verdict",
    "resolve_l2_reviewer_slot",
    "revision_patch_enabled",
    "run_l2_with_review",
    "empty_result",
    "error_result",
    "invalid_result",
]
