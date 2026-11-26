#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FACTCHECK-REQUEST-INTEGRITY v2 — read-only production live-canary harness.

Purpose
-------
Collect post-deploy evidence for the READY_FOR_LIVE rows of
``plans/features/smart-execution-reliability-01/requirements-map-fc-amendment.json``:

    SFC-5-10, SFC-7-06, SFC-12-02, SFC-12-07, SFC-12-09, SFC-13-01,
    SFC-13-03, SFC-14-03

The script runs *code identical to the deployed release checkout* through the
real FactCheck v2 entry point (``services.factcheck_orchestrator.run_factcheck``)
for synthetic chat content, and observes the real observability bundle that the
production pipeline emits (mca events, retrieval outcome, durable rows).

Hard safety contract (enforced by construction, not by convention)
------------------------------------------------------------------
* **No Telegram I/O.** No ``aiogram.Bot`` is constructed; every outbound
  transport (``send_message``/``send_chat_action``/``set_message_reaction``/
  ``edit_*``) is a local stub that only records what the pipeline tried to
  send. The typing indicator is disabled in memory (otherwise aiogram's
  ``ChatActionSender`` would call the network).
* **No writes into real chat history / profiles / analytics.** All synthetic
  messages live in a throw-away SQLite database (fresh ``DatabaseService``
  schema in a temp dir). Production PostgreSQL is opened read-only and only
  ``SELECT``-ed (``default_transaction_read_only=on``) for *effective-state*
  evaluation. LLM accounting/analytics sinks (``chat_usage``, provider trace)
  are stubbed in the client instance so real provider calls do not write
  usage rows into production PG.
* **No config persistence.** All overrides (hot-config shim, chat-params shim,
  smart-cache path, typing/summary-delay flags) are in-memory and restored in
  ``finally``. Nothing is written back.
* **Provider/search calls are opt-in and capped.** Without
  ``--allow-provider-calls`` no real LLM/search/page-fetch happens at all and
  the provider-dependent checks are reported as ``not_observed``. With the
  flag, every LLM call, every search call and every page fetch is counted
  against ``--max-provider-calls`` (default 120). The cap is a *measurement*
  boundary: a check is only started when the remaining budget covers its
  measured cost plus answer-stage margin (``CHECK_CALL_COSTS``), and a run that
  hits the cap mid-pipeline is reported as ``provider_cap_reached`` /
  ``not_observed`` — never as a semantic verdict.
* **No secrets / chat ids in output.** Real chats are reported as
  ``chat-1..chat-N``; search keys, bot tokens, e-mail-like values are
  redacted by pattern; message texts are only shown truncated and only for
  the synthetic canary chat.

This harness only *observes*. It never edits the map, never marks a
requirement VERIFIED, never deploys and never claims success for a run it
did not perform.

Usage (production host)
-----------------------
    cd /var/www/admin_bot
    venv/bin/python /tmp/fc_live_canary.py --json-out /tmp/fc_live_canary.json
    venv/bin/python /tmp/fc_live_canary.py --json-out /tmp/fc_live_canary.json \
        --allow-provider-calls --max-provider-calls 120

Budget: measured per-check costs are documented in ``CHECK_CALL_COSTS``
(ordinary 17, multipart+short 34, original 14, smoke 7; full suite ≈72). For
one check run it isolated, e.g. ``--checks original_production_scenario
--max-provider-calls 20``.

Exit code is 0 whenever the harness itself ran (check failures stay inside the
JSON). Exit code 2 means the harness could not even bootstrap (wrong cwd,
missing release modules, missing DB, ...); 1 is reserved for ``--self-test``
failures.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import dataclasses
import datetime as _dt
import hashlib
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

#: 1.2.0 (2026-11-14): effective-state read moved to the deployed
#: ``services.pg_db.PgDatabase`` pool (a direct ``asyncpg.connect(init=...)``
#: is rejected by the deployed asyncpg and silently collapsed the v2 flag to
#: the factory default); provider checks now report ``unavailable`` with the
#: exact PG error instead of ``pipeline_v2_disabled_effective`` when the
#: persisted layer was not read.
#: 1.3.0 (2026-11-14): `--expect-harness-sha256` binding preflight (same
#: contract as the SMART harness: mismatch → exit 2 before any check/network/
#: provider call, JSON without checks); the report now echoes
#: `expected_harness_sha256`/`harness_sha256_preflight`.
#: 1.4.0 (2026-11-15): the harness call cap is an explicit measurement state
#: (`provider_cap_reached`/`provider_budget_insufficient`, never a semantic
#: verdict; a check is skipped instead of being truncated mid-pipeline using
#: the measured ``CHECK_CALL_COSTS``); SFC-12-09 measurement strengthened
#: (material anchor must reach retrieval, answer stage must complete, country
#: stems any case + honest negative answer accepted); raw event fields kept so
#: cap refusal is distinguishable from provider failure; self-tests S19–S21.
#: 1.5.0 (2026-11-27): S12 provider follow-up (evidence-only) — новый check
#: `smoke_formulations` (SFC-14-03): две НЕЗАВИСИМЫЕ формулировки одного
#: проверяемого предмета + прежняя обычная проверка того же продукта, каждый
#: прогон с собственным durable-scope, структурным verdict/evidence и
#: проверкой, что синтетическая история чата не пополнилась. `budget_scenarios`
#: A честно берёт источник (`source`): обычную проверку, а при её отсутствии в
#: этом прогоне — реальный короткий smoke; поэтому бюджетные сценарии идут
#: ПОСЛЕ реальных прогонов (порядок не влияет на прежние наборы проверок).
#: Стоимость формулировок внесена в `CHECK_CALL_COSTS`, поэтому бюджет
#: проверяется до старта пайплайна.
HARNESS_VERSION = "1.5.0"
HARNESS_NAME = "fc_live_canary"

#: Evidence classes. ``production`` = the verdict is derived from a real
#: deployed-code run with the real transport (no scripted doubles standing in
#: for the subject under test) or from real read-only production state;
#: ``plumbing`` = the verdict is derived from scripted doubles / in-process
#: simulations and therefore must never be reported as production evidence;
#: ``unavailable`` = the required transport/state was absent, so the check has
#: no admissible evidence at all.
EVIDENCE_CLASSES = ("plumbing", "production", "unavailable")

#: Hard bounds for the offline self-test. The self-test must never hang: every
#: step is bounded locally and the whole run has an absolute watchdog.
SELF_TEST_STEP_TIMEOUT_S = 20.0
SELF_TEST_TOTAL_TIMEOUT_S = 75.0
SELF_TEST_WATCHDOG_GRACE_S = 5.0

#: Per-check bound for real runs (a single check may legitimately use the
#: production retrieval budget of up to 600 s).
CHECK_TIMEOUT_S = 900.0

#: Synthetic group chat. Never a real Telegram id (real ids are > 0 for DM and
#: negative supergroup ids start with -100<10 digits>; this one is a clearly
#: synthetic marker and it only ever exists inside the temporary database).
SYNTH_CHAT_ID = -1009900000001
SYNTH_USER_ID = 990000001
SYNTH_AUTHOR = "canary-author"
SYNTH_REQUESTER = "canary-requester"
SYNTH_BOT_ID = 990000099

#: Synthetic message id ranges (each scenario owns a disjoint range).
TG = {
    "ordinary_target": 900_101,
    "ordinary_trigger": 900_102,
    "multipart_target": 900_111,
    "multipart_trigger": 900_112,
    "short_context": 900_121,
    "short_target": 900_122,
    "short_trigger": 900_123,
    "original_material": 900_131,
    "original_trigger": 900_132,
    "smoke_target": 900_141,
    "smoke_trigger": 900_142,
    # SFC-14-03: две независимые формулировки того же предмета.
    "formulation_1_target": 900_151,
    "formulation_1_trigger": 900_152,
    "formulation_2_target": 900_153,
    "formulation_2_trigger": 900_154,
}

#: New factory values the deployed release must resolve when budgets are ON
#: (owner input 2026-11-14 §5.2). Used only as an acceptance probe, never
#: injected into behaviour.
FACTORY_BUDGETS_ON = {
    "base_seconds": 120.0,
    "max_seconds": 600.0,
    "refine_calls": 24,
    "total_queries": 64,
    "search_text_chars": 100_000,
    "page_size": 20,
    "claim_portion": 32,
}

#: Old caps that must NOT survive as hidden enforcement on the runtime path.
LEGACY_CAPS = {
    "base_seconds": 10.0,
    "max_seconds": 45.0,
    "refine_calls": 3,
    "search_text_chars": 8_000,
    "page_size": 4,
    "claim_portion": 8,
}

CHECK_REQ_MAP = {
    "ordinary_factcheck": ["SFC-12-02", "SFC-7-06", "SFC-13-01"],
    "multipart_and_short_reply": ["SFC-12-02"],
    "budget_scenarios": ["SFC-12-07", "SFC-5-10"],
    "metric_distinguishability": ["SFC-13-03"],
    "original_production_scenario": ["SFC-12-09"],
    "production_smoke": ["SFC-14-03"],
    "smoke_formulations": ["SFC-14-03"],
}

# ── Canary content (authored by the harness; no owner data is copied) ────────

MATERIAL_ORDINARY = (
    "Великая Китайская стена в её нынешнем виде в основном построена при "
    "династии Мин, а её общая длина с ответвлениями превышает 21 тысячу "
    "километров. Утверждение, что стену видно из космоса невооружённым "
    "глазом, многократно опровергалось."
)
TRIGGER_ORDINARY = "фактчек"

MATERIAL_MULTIPART = (
    "В 1969 году человек впервые высадился на Луну. "
    "Эйфелева башня была построена к Всемирной выставке 1889 года в Париже. "
    "Байкал — самое глубокое озеро на Земле. "
    "Пингвины обитают только в Южном полушарии."
)
TRIGGER_MULTIPART = "фактчек"

SHORT_CONTEXT_MATERIAL = (
    "Байкал — самое глубокое озеро на Земле, его максимальная глубина "
    "составляет около 1642 метров."
)
SHORT_REPLY = "А это точно?"

#: Owner source 2026-11-14 §1.1: the original production case. The material
#: message is a neutral restatement of the claims that were being discussed
#: (the owner's original message text is not reproduced verbatim because the
#: source does not quote it in full); the user's question is used verbatim.
MATERIAL_TRADITION = (
    "Женское обрезание — древняя традиция, она распространена во многих "
    "странах Африки и Ближнего Востока, и на её сохранение повлияли США."
)
TRIGGER_TRADITION = (
    "Фактчек, бот, реально есть страны с этой традицией на которые не "
    "влияли такие гегемоны как Франция/Великобритания/Германия/США?"
)

MATERIAL_SMOKE = (
    "На уровне моря вода закипает при температуре около 100 градусов "
    "Цельсия, а с ростом высоты температура кипения снижается."
)
TRIGGER_SMOKE = "фактчек"

#: SFC-14-03: ТОТ ЖЕ проверяемый предмет/утверждение (кипение воды при
#: пониженном давлении на высоте) в двух НЕЗАВИСИМЫХ формулировках — другие
#: слова и другой порядок, одна проверяемая величина на прогон, чтобы прогон
#: оставался коротким (стоимость в `CHECK_CALL_COSTS`). Авторские тексты
#: харнесса; данные владельца не используются.
MATERIAL_FORMULATION_1 = (
    "На высоте 3000 метров над уровнем моря вода закипает примерно при "
    "90 градусах Цельсия."
)
TRIGGER_FORMULATION_1 = "фактчек"

MATERIAL_FORMULATION_2 = (
    "Вода на высоте три километра закипает примерно при 90 градусах Цельсия, "
    "а не при 100."
)
TRIGGER_FORMULATION_2 = "фактчек, проверь"

#: Измеренная стоимость проверки в реальных provider/search/fetch вызовах
#: (deployed 2.58.202, live-canary `153116Z`/`083723Z`). Харнесс обязан
#: запускать проверку только при достаточном остатке лимита, иначе пайплайн
#: обрывается посередине (fallback-шаблон вместо ответа) и «семантический»
#: вердикт становится ложным.
CHECK_CALL_COSTS = {
    "ordinary_factcheck": 17,
    "multipart_and_short_reply": 34,
    "original_production_scenario": 14,   # + answer stage (analyst/validator/verbalize)
    "production_smoke": 7,
    # SFC-14-03: по одному короткому реальному фактчеку на формулировку.
    "smoke_alt_1": 7,
    "smoke_alt_2": 7,
}
#: Минимальный остаток лимита, при котором проверку вообще можно начинать:
#: измеренная стоимость + запас на повтор/фолбэк стадий ответа.
CHECK_CALL_MARGIN = 3
#: Единственный шаблон, которым продукт заменяет ответ при деградации
#: (`temporal_fallback_mode`). Он НЕ является ответом на вопрос: проверки
#: прямого ответа не должны его засчитывать.
FALLBACK_TEMPLATE_MARKERS = (
    "недостаточно данных для полной проверки утверждения",
    "недостаточно данных для проверки утверждения",
)
#: Признаки честного ОТРИЦАТЕЛЬНОГО ответа («влияния не подтверждено»,
#: «данных по странам нет») — это тоже прямой ответ на вопрос.
NEGATIVE_ANSWER_MARKERS = (
    "не подтвержд", "нет подтвержд", "не найдено подтвержд",
    "подтверждений нет", "нет данных", "данных нет",
    "не удалось найти", "не обнаружено", "нет свидетельств",
    "свидетельств нет", "опроверга", "не является доказательств",
    "доказательств нет", "не выявлено",
)
#: Уточнения, привязывающие отрицательный ответ именно к вопросу.
NEGATIVE_QUESTION_HINTS = (
    "по этому вопросу", "по вопросу", "по этим странам", "эти страны",
    "странам из вопроса", "по указанным странам", "по конкретным странам",
)


def _check_min_calls(name: str) -> int:
    """Сколько вызовов нужно, чтобы проверка дошла до стадии ответа."""
    cost = int(CHECK_CALL_COSTS.get(str(name or ""), 0) or 0)
    return cost + CHECK_CALL_MARGIN if cost else 0


def _budget_state(bundle, *, check_name: str | None = None) -> dict:
    """Явное состояние лимита харнесса для details проверки (не вердикт)."""
    cap = bool(getattr(bundle, "cap_reached", False))
    blocked = bool(getattr(bundle, "budget_blocked", False))
    calls = getattr(bundle, "calls", {}) or {}
    return {
        "provider_cap_reached": cap,
        "provider_budget_insufficient": blocked,
        "cap": {
            "denied_calls": getattr(bundle, "cap_denied_calls", 0),
            "kinds": list(getattr(bundle, "cap_kinds", []) or []),
            "max_calls": calls.get("max_calls"),
            "total": calls.get("total"),
            "this_run": calls.get("this_run"),
        } if cap else None,
        "call_costs": dict(CHECK_CALL_COSTS),
        "min_calls_required": _check_min_calls(
            check_name or getattr(bundle, "name", "")),
    }


# ═══════════════════════════════════════════════════════════════════════════
# Result model
# ═══════════════════════════════════════════════════════════════════════════


@dataclasses.dataclass
class CheckResult:
    id: str
    req_ids: list
    status: str                     # observed | not_observed | error
    summary: str
    details: dict = dataclasses.field(default_factory=dict)
    duration_s: float = 0.0
    evidence_class: str = "unavailable"   # plumbing | production | unavailable

    def as_dict(self) -> dict:
        if self.evidence_class not in EVIDENCE_CLASSES:
            raise ValueError(
                f"invalid evidence_class {self.evidence_class!r} for {self.id}")
        return {
            "id": self.id,
            "req_ids": list(self.req_ids),
            "status": self.status,
            "evidence_class": self.evidence_class,
            # A check can only claim production evidence when it is observed
            # AND its decisive transport was real (never a scripted double).
            "production_evidence": bool(self.status == "observed"
                                        and self.evidence_class == "production"),
            "summary": self.summary,
            "details": self.details,
            "duration_s": round(float(self.duration_s), 3),
        }


def _run_evidence_class(bundle) -> str:
    """Class of a check whose verdict rests on one ``run_scenario`` bundle."""
    if bundle is None or getattr(bundle, "status", None) != "observed":
        return "unavailable"
    if getattr(bundle, "transport", "real") != "real":
        return "plumbing"
    return "production"


#: Поля событий, которые нужны, чтобы отличить отказ LLM-стадии от отказа
#: провайдера и от исчерпания лимита харнесса. Только машинные коды (R17).
_EVENT_SCALAR_KEYS = ("finish_reason", "reason_code", "decision", "fallback_used",
                      "stage", "error_code", "degraded", "outcome")


def _event_view(event: dict) -> dict:
    """Событие прогона с машинными полями/нормализованными значениями."""
    value = {
        "event_name": str(event.get("event_name") or ""),
        "outcome": str(event.get("outcome") or ""),
        "level": str(event.get("level") or ""),
    }
    for source_name in ("fields", "normalized"):
        source = event.get(source_name)
        if not isinstance(source, dict):
            continue
        picked = {}
        for key in _EVENT_SCALAR_KEYS:
            if key not in source:
                continue
            item = source[key]
            if isinstance(item, bool) or isinstance(item, (int, float)):
                picked[key] = item
            elif item is None:
                picked[key] = None
            else:
                text = redact(item, limit=80)
                picked[key] = text
        if picked:
            value[source_name] = picked
    return value



class HarnessAbort(RuntimeError):
    """Bootstrap-level failure: the harness could not run at all."""


class ProviderCallsDisabled(RuntimeError):
    """Raised if a provider call is attempted without --allow-provider-calls."""


class ProviderCallCapReached(RuntimeError):
    """Raised when --max-provider-calls is exceeded during a run."""


# ═══════════════════════════════════════════════════════════════════════════
# Redaction / sanitising helpers
# ═══════════════════════════════════════════════════════════════════════════

_SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}\b"),
    re.compile(r"\b\d{6,12}:[A-Za-z0-9_\-]{25,}\b"),          # bot token
    re.compile(r"(?i)\b(api[_-]?key|token|secret|password)\b\s*[:=]\s*\S+"),
    re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"\b(?:postgres(?:ql)?|redis|mongodb)://\S+", re.IGNORECASE),
)


def redact(text: str, limit: int = 400) -> str:
    """Mask secrets and truncate free text for the JSON report."""
    value = str(text or "")
    for pattern in _SECRET_PATTERNS:
        value = pattern.sub("[redacted]", value)
    value = value.replace(str(SYNTH_CHAT_ID), "SYNTH_CHAT")
    value = re.sub(r"\s+", " ", value).strip()
    if len(value) > limit:
        value = value[:limit] + "…"
    return value


def tokens(text: str) -> set:
    """Lower-case content tokens (Cyrillic+Latin, >=4 chars) for overlap checks."""
    return {t.lower() for t in re.findall(r"[А-Яа-яЁёA-Za-z]{4,}", str(text or ""))}


def overlap_ratio(needle: str, haystack: str) -> float:
    base = tokens(needle)
    if not base:
        return 0.0
    return round(len(base & tokens(haystack)) / len(base), 3)


# ═══════════════════════════════════════════════════════════════════════════
# Call budget + recorders + transport stubs
# ═══════════════════════════════════════════════════════════════════════════


class CallBudget:
    """Counts real provider/search/fetch calls; enforces the harness cap.

    The cap is a *measurement* boundary, not a product verdict: an exhausted
    budget must be reported as such (`cap_hit`) instead of letting the product
    degrade into its fallback template and be judged as a semantic failure.
    """

    def __init__(self, allow: bool, max_calls: int) -> None:
        self.allow = bool(allow)
        self.max_calls = max(0, int(max_calls))
        self.llm = 0
        self.search = 0
        self.fetch = 0
        self.per_run = {"llm": 0, "search": 0, "fetch": 0}
        #: Кумулятивно: сколько charge-попыток отклонено лимитом.
        self.cap_hit = 0
        #: В пределах текущего прогона (сбрасывается `reset_run`).
        self.per_run_cap_hit = 0
        self.cap_kinds: list = []
        self.per_run_cap_kinds: list = []

    @property
    def total(self) -> int:
        return self.llm + self.search + self.fetch

    @property
    def remaining(self) -> int:
        return max(0, self.max_calls - self.total)

    def reset_run(self) -> None:
        self.per_run = {"llm": 0, "search": 0, "fetch": 0}
        self.per_run_cap_hit = 0
        self.per_run_cap_kinds = []

    def charge(self, kind: str) -> None:
        if not self.allow:
            raise ProviderCallsDisabled(
                "real provider calls are disabled (--allow-provider-calls)")
        if self.total >= self.max_calls:
            self.cap_hit += 1
            self.per_run_cap_hit += 1
            self.cap_kinds.append(str(kind))
            self.per_run_cap_kinds.append(str(kind))
            raise ProviderCallCapReached(
                f"provider call cap reached ({self.max_calls})")
        if kind == "llm":
            self.llm += 1
        elif kind == "search":
            self.search += 1
        elif kind == "fetch":
            self.fetch += 1
        self.per_run[kind] = int(self.per_run.get(kind, 0)) + 1

    def as_dict(self) -> dict:
        return {
            "allowed": self.allow,
            "max_calls": self.max_calls,
            "remaining": self.remaining,
            "llm_calls": self.llm,
            "search_calls": self.search,
            "page_fetch_calls": self.fetch,
            "total": self.total,
            "cap_hit": self.cap_hit,
            "cap_kinds": list(self.cap_kinds[-8:]),
            "cap_reached_this_run": self.per_run_cap_hit > 0,
            "cap_denied_calls_this_run": self.per_run_cap_hit,
            "cap_kinds_this_run": list(self.per_run_cap_kinds[-8:]),
        }


class Recorder:
    """Captures the observability bundle the pipeline emits during one run."""

    def __init__(self) -> None:
        self.events = []
        self.retrievals = []
        self.envelope_runs = []
        self.subjects = []
        self.plans = []
        self.publications = []
        self.delivered = []
        self._next_msg_id = 990_500_000
        self._originals = {}

    # -- lifecycle ---------------------------------------------------------
    def reset_run(self) -> None:
        self.events = []
        self.retrievals = []
        self.envelope_runs = []
        self.subjects = []
        self.plans = []
        self.publications = []
        self.delivered = []

    def next_message_id(self) -> int:
        self._next_msg_id += 1
        return self._next_msg_id

    # -- capture helpers ---------------------------------------------------
    def record_event(self, event_name, outcome=None, level=None, fields=None,
                     normalized=None) -> None:
        self.events.append({
            "event_name": str(event_name or ""),
            "outcome": str(outcome or ""),
            "level": str(level or ""),
            "fields": fields if isinstance(fields, dict) else {},
            "normalized": normalized if isinstance(normalized, dict) else {},
        })

    def event(self, name: str) -> dict | None:
        for item in self.events:
            if item["event_name"] == name:
                return item
        return None

    def events_named(self, name: str) -> list:
        return [item for item in self.events if item["event_name"] == name]

    def pipeline_run_id(self) -> str | None:
        for item in self.events:
            for blob in (item.get("normalized") or {}, item.get("fields") or {}):
                value = blob.get("pipeline_run_id")
                if value:
                    return str(value)
        return None

    def last_retrieval(self):
        return self.retrievals[-1] if self.retrievals else None

    def last_envelope_run(self):
        return self.envelope_runs[-1] if self.envelope_runs else None

    def last_subject(self):
        return self.subjects[-1] if self.subjects else None

    def last_plan(self):
        return self.plans[-1] if self.plans else None

    def last_publication(self):
        return self.publications[-1] if self.publications else None

    # -- install / restore -------------------------------------------------
    def install(self, *, llm, aggregator, modules, budget: CallBudget) -> None:
        """Patch every seam the harness needs; keeps the originals."""
        (mca_events, fs, orch, fsp, temporal, safe_fetch,
         llm_client) = modules
        self._originals = {
            "mca_emit": mca_events.emit_mca_event,
            "fs_emit": getattr(fs, "emit_mca_event", None),
            "llm_generate": llm.generate,
            "agg_search": getattr(aggregator, "search", None),
            "agg_search_relevant": getattr(aggregator, "search_relevant", None),
            "safe_fetch": safe_fetch.SafeFetcher.fetch_text,
            "orch_subject": orch.resolve_check_subject,
            "fsp_plan": fsp.build_retrieval_plan,
            "fsp_run": fsp.run_retrieval,
            "fs_publication": fs.resolve_claim_publication,
            "svc_envelope": None,
        }
        recorder = self

        def _emit(event_name, **kwargs):
            fields = {k: v for k, v in kwargs.items()
                      if k not in ("outcome", "level")}
            normalized = None
            try:
                normalized = self._originals["mca_emit"](
                    event_name,
                    outcome=kwargs.get("outcome", "success"),
                    level=kwargs.get("level", "INFO"),
                    **fields)
            except Exception:
                normalized = None
            recorder.record_event(event_name, kwargs.get("outcome"),
                                  kwargs.get("level"), fields, normalized)
            return normalized

        mca_events.emit_mca_event = _emit
        if self._originals.get("fs_emit") is not None:
            fs.emit_mca_event = _emit

        async def _generate(*args, **kwargs):
            budget.charge("llm")
            return await self._originals["llm_generate"](*args, **kwargs)

        llm.generate = _generate

        if self._originals.get("agg_search") is not None:
            orig_search = self._originals["agg_search"]

            async def _search(*args, **kwargs):
                budget.charge("search")
                return await orig_search(*args, **kwargs)

            aggregator.search = _search

        if self._originals.get("agg_search_relevant") is not None:
            orig_relevant = self._originals["agg_search_relevant"]

            async def _search_relevant(*args, **kwargs):
                budget.charge("search")
                return await orig_relevant(*args, **kwargs)

            aggregator.search_relevant = _search_relevant

        orig_fetch = self._originals["safe_fetch"]

        async def _fetch_text(safe_self, *args, **kwargs):
            budget.charge("fetch")
            return await orig_fetch(safe_self, *args, **kwargs)

        safe_fetch.SafeFetcher.fetch_text = _fetch_text

        orig_subject = self._originals["orch_subject"]

        async def _resolve_subject(*args, **kwargs):
            result = await orig_subject(*args, **kwargs)
            self.subjects.append(result)
            return result

        orch.resolve_check_subject = _resolve_subject

        orig_plan = self._originals["fsp_plan"]

        def _build_plan(*args, **kwargs):
            result = orig_plan(*args, **kwargs)
            self.plans.append(result)
            return result

        fsp.build_retrieval_plan = _build_plan

        orig_run_retrieval = self._originals["fsp_run"]

        async def _run_retrieval(*args, **kwargs):
            result = await orig_run_retrieval(*args, **kwargs)
            self.retrievals.append(result)
            return result

        fsp.run_retrieval = _run_retrieval
        # ``factcheck_service`` imported the function by name for the legacy
        # branch; the unified path goes through the orchestrator's module ref.
        if hasattr(fs, "run_retrieval"):
            fs.run_retrieval = _run_retrieval

        orig_publication = self._originals["fs_publication"]

        async def _resolve_publication(*args, **kwargs):
            result = await orig_publication(*args, **kwargs)
            self.publications.append(result)
            return result

        fs.resolve_claim_publication = _resolve_publication

        _ = temporal

    def install_envelope_capture(self, service) -> None:
        """Wrap ``service.check_claim_envelope`` to keep its TemporalRunResult."""
        if "svc_envelope" in self._originals and self._originals["svc_envelope"]:
            return
        orig = service.check_claim_envelope
        self._originals["svc_envelope"] = orig

        async def _check_envelope(*args, **kwargs):
            result = await orig(*args, **kwargs)
            self.envelope_runs.append(result)
            return result

        service.check_claim_envelope = _check_envelope

    def restore(self, *, llm, aggregator, modules) -> None:
        originals = self._originals or {}
        (mca_events, fs, orch, fsp, safe_fetch, _llm_client) = modules
        try:
            if originals.get("mca_emit"):
                mca_events.emit_mca_event = originals["mca_emit"]
            if originals.get("fs_emit") is not None:
                fs.emit_mca_event = originals["fs_emit"]
            if originals.get("llm_generate"):
                llm.generate = originals["llm_generate"]
            if originals.get("agg_search") is not None:
                aggregator.search = originals["agg_search"]
            if originals.get("agg_search_relevant") is not None:
                aggregator.search_relevant = originals["agg_search_relevant"]
            if originals.get("safe_fetch"):
                safe_fetch.SafeFetcher.fetch_text = originals["safe_fetch"]
            if originals.get("orch_subject"):
                orch.resolve_check_subject = originals["orch_subject"]
            if originals.get("fsp_plan"):
                fsp.build_retrieval_plan = originals["fsp_plan"]
            if originals.get("fsp_run"):
                fsp.run_retrieval = originals["fsp_run"]
                if hasattr(fs, "run_retrieval"):
                    fs.run_retrieval = originals["fsp_run"]
            if originals.get("fs_publication"):
                fs.resolve_claim_publication = originals["fs_publication"]
        except Exception:
            pass


class StubBot:
    """Records outbound calls; performs no network and no Telegram I/O."""

    id = SYNTH_BOT_ID
    token = "000000000:canary-not-a-real-token"

    def __init__(self, recorder: Recorder) -> None:
        self.recorder = recorder
        self.calls = []

    async def send_message(self, chat_id, text, **kwargs):
        message_id = self.recorder.next_message_id()
        self.calls.append({
            "method": "send_message",
            "chat_id": int(chat_id),
            "reply_to": kwargs.get("reply_to_message_id"),
            "parse_mode": kwargs.get("parse_mode"),
            "text": str(text or ""),
            "message_id": message_id,
        })
        self.recorder.delivered.append(self.calls[-1])
        return SimpleNamespace(message_id=message_id, chat=SimpleNamespace(id=chat_id))

    async def send_chat_action(self, chat_id, action, **kwargs):      # typing
        self.calls.append({"method": "send_chat_action", "chat_id": int(chat_id)})
        return True

    async def set_message_reaction(self, chat_id=None, message_id=None, **kwargs):
        self.calls.append({"method": "set_message_reaction",
                           "chat_id": chat_id, "message_id": message_id})
        return True

    async def edit_message_text(self, *args, **kwargs):
        self.calls.append({"method": "edit_message_text"})
        return True

    async def delete_message(self, *args, **kwargs):
        self.calls.append({"method": "delete_message"})
        return True


# ═══════════════════════════════════════════════════════════════════════════
# Bootstrap: settings, modules, identity, effective configuration
# ═══════════════════════════════════════════════════════════════════════════


class Runtime:
    """Everything the checks share: settings, modules, PG snapshot, shims."""

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = Path(repo_root)
        self.settings = None
        self.app_version = None
        self.modules = None
        self.pg = None               # PgSnapshot | None
        self.identity = {}
        self.health = {}
        self.overrides = []
        self.shim_events = {"hot_enter": 0, "hot_exit": 0,
                            "chat_enter": 0, "chat_exit": 0}
        self._restore = []
        self.tmpdir = None
        self.db = None
        self.db_path = None
        self.recorder = Recorder()
        self.budget = None
        self.bot = None
        self.llm = None
        self.aggregator = None
        self.service = None
        self.cache = None

    # -- import ------------------------------------------------------------
    def load_modules(self) -> None:
        root = str(self.repo_root)
        if root not in sys.path:
            sys.path.insert(0, root)
        if not (self.repo_root / "services" / "factcheck_orchestrator.py").is_file():
            raise HarnessAbort(
                f"release modules not found under {self.repo_root}; run with "
                "cwd=/var/www/admin_bot")
        from config import settings as settings_module
        from services import (budget_gate, chat_params, factcheck_orchestrator as orch,
                              factcheck_planner as fsp, factcheck_service as fs,
                              hot_config, llm_client, mca_events,
                              safe_fetch, search_aggregator, smart_cache,
                              temporal_factcheck as tf, worker_settings)
        self.settings = settings_module.settings
        self.app_version = getattr(settings_module, "APP_VERSION", None)
        self.modules = SimpleNamespace(
            settings_module=settings_module, settings=settings_module.settings,
            budget_gate=budget_gate, chat_params=chat_params, orch=orch,
            fsp=fsp, fs=fs, hot_config=hot_config, llm_client=llm_client,
            mca_events=mca_events, safe_fetch=safe_fetch,
            search_aggregator=search_aggregator, smart_cache=smart_cache,
            temporal=tf, worker_settings=worker_settings,
        )

    def patch_tuple(self):
        m = self.modules
        return (m.mca_events, m.fs, m.orch, m.fsp, m.temporal,
                m.safe_fetch, m.llm_client)

    # -- identity ----------------------------------------------------------
    def collect_identity(self) -> dict:
        try:
            from services.deploy_identity import collect_identity as _collect
        except Exception:
            _collect = None
        process_started = self._service_started_at()
        try:
            data = (_collect(str(self.repo_root),
                             process_started_at=process_started)
                    if _collect is not None else
                    {"code": "unavailable", "reason": "module_missing"})
        except Exception as exc:
            data = {"code": "unavailable", "reason": redact(str(exc), limit=160)}
        fallback = self._git_fallback()
        manifest_path = self.repo_root / ".deploy" / "release.json"
        manifest = None
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception:
                manifest = {"error": "unreadable"}
        head = data.get("checkout_sha") or fallback.get("head")
        self.identity = {
            "repo_root": str(self.repo_root),
            "git_head": head,
            "git_head_source": ("deploy_identity" if data.get("checkout_sha")
                                else "git_cli_fallback"),
            "branch": (data.get("local_identity") or {}).get("branch")
            or fallback.get("branch")
            or (data.get("artifact") or {}).get("release_branch"),
            "dirty": (data.get("dirty") if data.get("dirty") is not None
                      else fallback.get("dirty")),
            "deployed_sha": data.get("deployed_sha") or fallback.get("head"),
            "manifest": {
                "path": ".deploy/release.json",
                "present": manifest is not None,
                "deployed_sha": (manifest or {}).get("deployed_sha"),
                "version": (manifest or {}).get("version"),
                "deployed_at": (manifest or {}).get("deployed_at"),
                "effect": (manifest or {}).get("effect"),
            },
            "app_version_runtime": self.app_version,
            "identity_code": data.get("code"),
            "identity_reason": data.get("reason"),
            "version_provenance": data.get("version_provenance"),
            "upstream_head": data.get("upstream_head"),
            "service_started_at": process_started,
            "process_started_source": ("systemctl ActiveEnterTimestamp"
                                       if process_started else "unavailable"),
            "sources": (data.get("sources") or [])
            + (["git_cli"] if fallback.get("head") and not data.get(
                "checkout_sha") else []),
            "conflict": data.get("conflict") or [],
        }
        self.health = self._health_probe()
        return self.identity

    def _git_fallback(self) -> dict:
        """Read HEAD/branch/dirty with the git CLI (works in worktrees too)."""
        import subprocess

        def _run(*args) -> str:
            try:
                out = subprocess.run(
                    ["git", "-C", str(self.repo_root), *args],
                    capture_output=True, text=True, timeout=15)
                return (out.stdout or "").strip()
            except Exception:
                return ""

        head = _run("rev-parse", "HEAD")
        branch = _run("rev-parse", "--abbrev-ref", "HEAD")
        status = _run("status", "--porcelain")
        return {
            "head": head if re.fullmatch(r"[0-9a-f]{40}", head or "") else None,
            "branch": branch if branch and branch != "HEAD" else None,
            "dirty": (bool(status.splitlines()) if status is not None else None),
        }

    def _service_started_at(self):
        try:
            import subprocess
            out = subprocess.run(
                ["systemctl", "show", "-p", "ActiveEnterTimestamp", "--value",
                 "admin_bot"],
                capture_output=True, text=True, timeout=10)
            value = (out.stdout or "").strip()
            return value or None
        except Exception:
            return None

    def _health_probe(self) -> dict:
        url = "http://127.0.0.1:8000/healthz"
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:      # noqa: S310
                body = resp.read(400).decode("utf-8", "replace")
                status = int(getattr(resp, "status", 0) or 0)
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read(400).decode("utf-8", "replace")
            except Exception:
                pass
            status = int(getattr(exc, "code", 0) or 0)
        except Exception as exc:
            return {"url": url, "ok": False,
                    "error": redact(str(exc), limit=160),
                    "duration_ms": int((time.perf_counter() - started) * 1000)}
        parsed = None
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = None
        return {
            "url": url,
            "http": status,
            "version": (parsed or {}).get("version"),
            "status": (parsed or {}).get("status"),
            "body": redact(body, limit=160) if parsed is None else None,
            "duration_ms": int((time.perf_counter() - started) * 1000),
            "ok": bool(status == 200 and isinstance(parsed, dict)),
        }

    # -- read-only PostgreSQL snapshot ------------------------------------
    async def read_pg_snapshot(self) -> None:
        """Прочитать persisted-слой тем же путём, что и deployed-код.

        Транспорт — deployed ``services.pg_db.PgDatabase`` (asyncpg pool с
        json/jsonb-кодеками). Прямой ``asyncpg.connect(..., init=...)``
        несовместим: у ``connect()`` нет параметра ``init`` (он есть только у
        ``create_pool()``), поэтому такой вызов падал ещё до установки
        read-only и effective-флаг схлопывался в заводской False.

        Только чтение: SELECT'ы внутри ``transaction(readonly=True)``, DDL/сиды
        (``PgDatabase.init()``) не вызываются, пакеты не устанавливаются.
        """
        dsn = os.environ.get("POSTGRES_DSN") or ""
        if not dsn:
            self.pg = {"available": False, "reason": "POSTGRES_DSN missing",
                       "read_mode": "not_opened"}
            return
        pg = None
        try:
            from services.pg_db import PgDatabase

            pg = PgDatabase(dsn=dsn)
            await pg.connect()          # только пул; DDL/сиды НЕ вызываются
            if pg.pool is None:
                self.pg = {"available": False,
                           "reason": "pg pool unavailable (POSTGRES_DSN empty "
                                     "or create_pool failed)",
                           "read_mode": "not_opened"}
                return
            async with pg.pool.acquire() as conn:
                async with conn.transaction(readonly=True):
                    settings_rows = await conn.fetch(
                        "SELECT key, value, category, updated_at "
                        "FROM bot_settings")
                    profile_rows = await conn.fetch(
                        "SELECT chat_id, chat_params, updated_at "
                        "FROM chat_profiles")
        except Exception as exc:
            self.pg = {"available": False,
                       "reason": f"pg read failed: {redact(str(exc), 160)}",
                       "read_mode": "not_opened"}
            return
        finally:
            if pg is not None:
                try:
                    await pg.close()
                except Exception:
                    pass

        from services.param_catalog import normalize_value
        globals_map = {}
        for row in settings_rows:
            key = str(row["key"])
            try:
                globals_map[key] = normalize_value(key, row["value"])
            except Exception:
                globals_map[key] = row["value"]
        roots = {}
        for row in profile_rows:
            raw = row["chat_params"]
            if isinstance(raw, str):
                try:
                    raw = json.loads(raw)
                except Exception:
                    raw = {}
            roots[int(row["chat_id"])] = raw if isinstance(raw, dict) else {}
        self.pg = {
            "available": True,
            "global_count": len(globals_map),
            "chat_count": len(roots),
            "global_values": globals_map,
            "chat_roots": roots,
            "read_mode": ("services.pg_db.PgDatabase pool; "
                          "transaction(readonly=True); SELECT only"),
            "reason": None,
        }

    # -- in-memory overrides ----------------------------------------------
    @contextlib.contextmanager
    def hot_shim(self, *, extra: dict | None = None):
        """Install an in-memory hot-config view backed by the PG snapshot."""
        hot = self.modules.hot_config
        before = getattr(hot, "_cache", None)
        values = {}
        if self.pg and self.pg.get("available"):
            values.update(self.pg["global_values"])
        # Safety/timing overrides (no product behaviour depends on them):
        values["flags.typing_indicator_enabled"] = False
        values["limits.summary_chunk_delay"] = 0.0
        if extra:
            values.update(extra)
        shim = SimpleNamespace(get=lambda key, default=None: values.get(key, default))
        hot.set_config_cache(shim)
        self.shim_events["hot_enter"] = self.shim_events.get("hot_enter", 0) + 1
        try:
            yield values
        finally:
            hot.set_config_cache(before)
            self.shim_events["hot_exit"] = self.shim_events.get("hot_exit", 0) + 1

    @contextlib.contextmanager
    def chat_shim(self, roots: dict | None = None):
        """Install an in-memory chat-params view (read-only PG roots by default)."""
        cp = self.modules.chat_params
        before = getattr(cp, "_chat_params_cache", None)
        store = dict(roots) if roots is not None else dict(
            (self.pg or {}).get("chat_roots") or {})

        class _Shim:
            _items = {}

            async def get_chat_params(self, chat_id):
                return dict(store.get(int(chat_id), {}))

            async def get_chat_params_checked(self, chat_id):
                return dict(store.get(int(chat_id), {})), True

            async def get_chat_params_full(self, chat_id):
                return dict(store.get(int(chat_id), {})), None

            async def invalidate_chat(self, chat_id):
                return None

        shim = _Shim()
        shim._items = {int(k): (time.monotonic(), v, None) for k, v in store.items()}
        cp.set_chat_params_cache(shim)
        self.shim_events["chat_enter"] = self.shim_events.get("chat_enter", 0) + 1
        try:
            yield shim
        finally:
            cp.set_chat_params_cache(before)
            self.shim_events["chat_exit"] = self.shim_events.get("chat_exit", 0) + 1

    def smart_cache_into(self, db_path: str):
        """Point the smart-cache singleton at the temporary database."""
        sc = self.modules.smart_cache
        before = getattr(sc, "_cache_instance", None)
        cache = sc.SmartCache(db_path=str(db_path))
        sc._cache_instance = cache
        self.cache = cache
        return before

    # -- construction ------------------------------------------------------
    async def build_runtime(self) -> None:
        m = self.modules
        hot = m.hot_config
        settings = self.settings
        self.llm = HarnessLLMClient(
            hot.get("models.llm_base_url", settings.LLM_BASE_URL),
            hot.get("keys.llm_api_key", settings.LLM_API_KEY),
            hot.get("models.llm_model_name", settings.LLM_MODEL_NAME),
            hot.get("models.embedding_model_name", settings.EMBEDDING_MODEL_NAME),
            embed_base_url=hot.get("models.embedding_base_url",
                                   settings.EMBEDDING_BASE_URL),
            embed_api_key=hot.get("keys.embedding_api_key",
                                  settings.EMBEDDING_API_KEY),
        )
        self.aggregator = m.search_aggregator.SearchAggregator()
        self.service = m.fs.FactCheckService(
            self.aggregator, self.llm, memory=None, tool_router=None)
        self.bot = StubBot(self.recorder)
        self.budget = CallBudget(self._allow_provider_calls,
                                 self._max_provider_calls)
        self.budget.reset_run()

    def install_seams(self) -> None:
        self.recorder.install(llm=self.llm, aggregator=self.aggregator,
                              modules=self.patch_tuple(), budget=self.budget)
        self.recorder.install_envelope_capture(self.service)

    def restore_seams(self) -> None:
        try:
            self.recorder.restore(llm=self.llm, aggregator=self.aggregator,
                                  modules=self.patch_tuple())
        except Exception:
            pass

    # -- temporary database ------------------------------------------------
    async def prepare_db(self) -> None:
        m = self.modules
        self.tmpdir = tempfile.mkdtemp(prefix="fc-live-canary-")
        self.db_path = str(Path(self.tmpdir) / "canary.db")
        from services.database import DatabaseService
        self.db = DatabaseService(self.db_path)
        await self.db.initialize()
        rows = (
            (TG["ordinary_target"], MATERIAL_ORDINARY, None),
            (TG["ordinary_trigger"], TRIGGER_ORDINARY, TG["ordinary_target"]),
            (TG["multipart_target"], MATERIAL_MULTIPART, None),
            (TG["multipart_trigger"], TRIGGER_MULTIPART, TG["multipart_target"]),
            (TG["short_context"], "Кто-нибудь уже смотрел новый фильм?",
             None),
            (TG["short_target"], SHORT_CONTEXT_MATERIAL, None),
            (TG["short_trigger"], SHORT_REPLY, TG["short_target"]),
            (TG["original_material"], MATERIAL_TRADITION, None),
            (TG["original_trigger"], TRIGGER_TRADITION, TG["original_material"]),
            (TG["smoke_target"], MATERIAL_SMOKE, None),
            (TG["smoke_trigger"], TRIGGER_SMOKE, TG["smoke_target"]),
            (TG["formulation_1_target"], MATERIAL_FORMULATION_1, None),
            (TG["formulation_1_trigger"], TRIGGER_FORMULATION_1,
             TG["formulation_1_target"]),
            (TG["formulation_2_target"], MATERIAL_FORMULATION_2, None),
            (TG["formulation_2_trigger"], TRIGGER_FORMULATION_2,
             TG["formulation_2_target"]),
        )
        now = int(time.time())
        for offset, (tg_id, text, reply_to) in enumerate(rows):
            await self.db.db.execute(
                "INSERT INTO smart_messages (user_id, chat_id, text, "
                "reply_to_id, timestamp, media_type, author_name, is_forward, "
                "forward_source, tg_message_id) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (SYNTH_USER_ID, SYNTH_CHAT_ID, text, reply_to,
                 now - 600 + offset * 5, "text", SYNTH_AUTHOR, 0, "", tg_id))
        await self.db.db.commit()

    async def close_db(self) -> None:
        try:
            if self.db is not None:
                await self.db.close()
        except Exception:
            pass
        try:
            if self.cache is not None:
                await self.cache.close()
        except Exception:
            pass

    # -- misc --------------------------------------------------------------
    def db_query(self, sql: str, params=()):
        return _async_query(self.db, sql, params)


class HarnessLLMClient:
    """Real ``LLMClient`` with production-side sinks disabled.

    The class is resolved lazily so that this module can be imported without
    the project on ``sys.path`` (``--self-test`` import order).
    """

    def __new__(cls, *args, **kwargs):
        from services.llm_client import LLMClient

        class _NoSinkLLMClient(LLMClient):
            """No usage/analytics/provider-trace writes for canary calls."""

            async def _record_global_usage(self, *a, **k):  # noqa: D401
                return None

            async def _record_analytics(self, *a, **k):
                return None

            async def _record_embedding_analytics(self, *a, **k):
                return None

            def _record_sent_call(self, *a, **k):
                return None

            def _record_sent_attempts(self, *a, **k):
                return None

        return _NoSinkLLMClient(*args, **kwargs)


async def _async_query(db, sql: str, params=()):
    cur = await db.db.execute(sql, params)
    return await cur.fetchall()


# ═══════════════════════════════════════════════════════════════════════════
# Effective configuration snapshots (read-only)
# ═══════════════════════════════════════════════════════════════════════════


async def snapshot_effective(runtime: Runtime) -> dict:
    """Effective budget state + effective factcheck limits, with sources."""
    m = runtime.modules
    out = {}
    chat_labels = _chat_labels(runtime)
    with runtime.hot_shim(), runtime.chat_shim():
        try:
            syn = await m.budget_gate.resolve_budgets(SYNTH_CHAT_ID)
            out["synthetic_chat"] = {
                "budgets_state": syn.as_meta(),
                "limits": (await m.fsp.resolve_factcheck_limits(
                    SYNTH_CHAT_ID)).as_meta(),
            }
        except Exception as exc:
            out["synthetic_chat"] = {"error": redact(str(exc), 200)}
        chats = []
        for label, chat_id in chat_labels:
            entry = {"chat": label}
            try:
                state = await m.budget_gate.resolve_budgets(chat_id)
                entry["budgets_state"] = state.as_meta()
            except Exception as exc:
                entry["error"] = redact(str(exc), 160)
            try:
                limits = await m.fsp.resolve_factcheck_limits(chat_id)
                entry["factcheck_limits"] = limits.as_meta()
            except Exception as exc:
                entry["limits_error"] = redact(str(exc), 160)
            chats.append(entry)
        out["real_chats"] = chats
        try:
            global_state = await m.budget_gate.resolve_budgets(None)
            out["global"] = global_state.as_meta()
        except Exception as exc:
            out["global"] = {"error": redact(str(exc), 160)}
        out["pipeline_v2_enabled"] = _pipeline_v2_enabled(runtime)
        # Внутри шима: значение флага читается из установленного hot-слоя,
        # а `known` — из факта чтения PG (не из заводского дефолта).
        out["pipeline_v2"] = effective_pipeline_state(runtime)
    out["temporal_factcheck_enabled"] = _temporal_gate(runtime)
    out["pg"] = {
        "available": bool((runtime.pg or {}).get("available")),
        "global_count": (runtime.pg or {}).get("global_count"),
        "chat_count": (runtime.pg or {}).get("chat_count"),
        "reason": (runtime.pg or {}).get("reason"),
        "read_mode": (runtime.pg or {}).get("read_mode"),
    }
    return out


def _pipeline_v2_enabled(runtime: Runtime) -> bool:
    """Effective v2 master flag (reads the currently installed hot layer)."""
    try:
        return bool(runtime.modules.orch.pipeline_v2_enabled())
    except Exception:
        return False


def effective_pipeline_state(runtime: Runtime) -> dict:
    """Состояние master-флага v2 ВМЕСТЕ с достоверностью его источника.

    ``known=False`` ⇔ persisted-слой (PG) не прочитан: тогда любое значение
    флага было бы заводским дефолтом из ``settings`` и не описывало бы
    deployed-runtime. Проверки обязаны в этом случае сообщать ``unavailable``
    с точной ошибкой PG, а НЕ ``pipeline_v2_disabled_effective``: последнее
    утверждение допустимо только когда PG реально прочитан и значение false.
    """
    pg = runtime.pg or {}
    if not pg.get("available"):
        reason = str(pg.get("reason") or "PG snapshot not read")
        if not reason.startswith("pg read failed"):
            reason = f"pg read failed: {reason}"
        return {"known": False, "enabled": None,
                "reason": reason,
                "source": "unavailable"}
    return {
        "known": True,
        "enabled": _pipeline_v2_enabled(runtime),
        "reason": "",
        "source": ("hot PG flags.factcheck_pipeline_v2 → "
                   "env FACTCHECK_PIPELINE_V2_ENABLED → factory"),
    }


def _temporal_gate(runtime: Runtime) -> bool:
    try:
        from services import mca_gates
        return bool(mca_gates.temporal_factcheck_enabled())
    except Exception:
        return False


def _chat_labels(runtime: Runtime) -> list:
    roots = (runtime.pg or {}).get("chat_roots") or {}
    labels = []
    for index, chat_id in enumerate(sorted(roots), start=1):
        labels.append((f"chat-{index}", int(chat_id)))
    return labels


def model_capacity_snapshot(runtime: Runtime) -> dict:
    """Effective model capacity of the real route (no LLM call)."""
    m = runtime.modules
    out = {}
    for kind in ("primary", "fallback"):
        try:
            route = m.fs._route_capacity(runtime.llm, kind)
            out[kind] = route.as_meta() if route is not None else None
        except Exception as exc:
            out[kind] = {"error": redact(str(exc), 160)}
    return out


# ═══════════════════════════════════════════════════════════════════════════
# Run plumbing
# ═══════════════════════════════════════════════════════════════════════════


@dataclasses.dataclass
class RunBundle:
    name: str
    status: str
    error: str | None
    duration_s: float
    outcome: str | None
    correlation_id: str | None
    subject: dict
    publication: dict
    plan: dict
    retrieval: dict
    envelope: dict
    diagnostics: dict
    claims_event: dict
    delivered: dict
    db: dict
    calls: dict
    events: list
    admission: dict = dataclasses.field(default_factory=dict)
    transport: str = "real"          # real | stub  (stub = self-test doubles)
    #: Харнесс-лимит исчерпан ВНУТРИ этого прогона (продукт молча деградировал
    #: в fallback): вердикт проверки не семантический.
    cap_reached: bool = False
    cap_denied_calls: int = 0
    cap_kinds: list = dataclasses.field(default_factory=list)
    #: Прогон не начинался: остатка лимита не хватило на полный пайплайн.
    budget_blocked: bool = False

    def as_dict(self) -> dict:
        return dataclasses.asdict(self)


def _subject_view(subject) -> dict:
    if subject is None:
        return {}
    view = {}
    try:
        view = dict(subject.as_dict())
    except Exception:
        view = {}
    material = str(getattr(subject, "material_text", "") or "")
    text = str(getattr(subject, "text", "") or "")
    material_part = str(getattr(subject, "material_part", "") or "")
    request_part = str(getattr(subject, "request_part", "") or "")
    view.update({
        "has_text": bool(text.strip()),
        "text_chars": len(text),
        "material_chars": len(material),
        "text_overlaps_material": overlap_ratio(material, text) if material else None,
        "text_is_material": bool(text.strip()) and text.strip() == material.strip(),
        "text_preview": redact(text, limit=200),
        # Граница предмета: полный материал в тексте предмета или только часть
        # (R17-safe: длины и флаг, без текстов).
        "material_part_chars": len(material_part),
        "material_part_is_full_material": bool(
            material_part and material and material_part.strip() == material.strip()),
        "request_part_chars": len(request_part),
    })
    return view


def _publication_view(publication) -> dict:
    if publication is None:
        return {}
    text = str(getattr(publication, "text", "") or "")
    media = getattr(publication, "media", None)
    return {
        "target_source": str(getattr(publication, "target_source", "") or ""),
        "augmented": bool(getattr(publication, "augmented", False)),
        "reply_to_tg_id": bool(getattr(publication, "reply_to_tg_id", None)),
        "claim_anchor_author": bool(
            str(getattr(publication, "claim_anchor_author", "") or "")),
        "text_chars": len(text),
        "media_dependency": (publication.media_dependency()
                             if hasattr(publication, "media_dependency") else None),
        "has_image": bool(getattr(publication, "has_image", False)),
        "image_count": int(getattr(media, "image_count", 0) or 0)
        if media is not None else 0,
    }


def _plan_view(plan) -> dict:
    if plan is None:
        return {}
    queries = tuple(getattr(plan, "queries", ()) or ())
    return {
        "queries": len(queries),
        "needs_web": bool(getattr(plan, "needs_web", False)),
        "claims": len(tuple(getattr(plan, "claims", ()) or ())),
        "intents": [str(getattr(q, "intent", "") or "") for q in queries][:12],
        "query_previews": [redact(getattr(q, "text", ""), limit=140)
                           for q in queries][:8],
        # Полные тексты запросов (без них нельзя проверить, что предметный
        # анкер материала реально дошёл до поиска; тексты сгенерированы
        # харнессом/продуктом из синтетического материала, не из чужих данных).
        "query_texts": [redact(getattr(q, "text", ""), limit=300)
                        for q in queries][:8],
        "subject_origin": str(getattr(plan, "subject_origin", "") or ""),
        "subject_fingerprint": bool(getattr(plan, "subject_fingerprint", "")),
        "claim_anchors": len(tuple(getattr(plan, "claim_anchors", ()) or ())),
    }


def _retrieval_view(outcome) -> dict:
    if outcome is None:
        return {}
    claims = tuple(getattr(outcome, "claims", ()) or ())
    refs = tuple(getattr(getattr(outcome, "evidence_map", None), "refs", ()) or ())
    view = dict(outcome.coverage_summary()) if hasattr(
        outcome, "coverage_summary") else {}
    view.update({
        "queries_attempted": int(getattr(outcome, "queries_attempted", 0) or 0),
        "queries_used": int(getattr(outcome, "queries_used", 0) or 0),
        "candidates": sum(int(getattr(c, "candidates", 0) or 0) for c in claims),
        "opened": sum(int(getattr(c, "opened", 0) or 0) for c in claims),
        "claim_units": len(claims),
        "refs": len(refs),
        "evidence_chars": sum(len(str(getattr(r, "support", "") or ""))
                              for r in refs),
        "stop_reason": str(getattr(outcome, "stop_reason", "") or ""),
        "budget_exhausted": bool(getattr(outcome, "budget_exhausted", False)),
        "provider_failures": int(getattr(outcome, "provider_failures", 0) or 0),
        "empty_results": int(getattr(outcome, "empty_results", 0) or 0),
        "irrelevant_results": int(getattr(outcome, "irrelevant_results", 0) or 0),
        "fetch_errors": int(getattr(outcome, "fetch_errors", 0) or 0),
        "fetch_skipped_deadline": int(getattr(outcome, "fetch_skipped_deadline", 0) or 0),
        "fetch_skipped_budget": int(getattr(outcome, "fetch_skipped_budget", 0) or 0),
        "budget_seconds": getattr(outcome, "budget_seconds", None),
        "budgets_enabled": bool(getattr(outcome, "budgets_enabled", True)),
        "budget_source": str(getattr(outcome, "budget_source", "") or ""),
        "search_text_chars": int(getattr(outcome, "search_text_total_chars", 0) or 0),
        "search_text_portions": len(tuple(
            getattr(outcome, "search_text_portions", ()) or ())),
        "search_text_truncated": bool(
            getattr(outcome, "search_text_truncated", False)),
        "attempted_queries": [redact(q, limit=140) for q in
                              tuple(getattr(outcome, "attempted_queries", ()) or ())][:10],
        "per_claim": [
            {
                "claim_id": str(getattr(c, "claim", None).claim_id
                                if getattr(c, "claim", None) else ""),
                "queries": int(getattr(c, "queries_count", 0) or 0),
                "candidates": int(getattr(c, "candidates", 0) or 0),
                "opened": int(getattr(c, "opened", 0) or 0),
                "search_status": str(getattr(c, "search_status", "") or ""),
                "outcome": str(getattr(c, "outcome", "") or ""),
                "budget_exhausted": bool(getattr(c, "budget_exhausted", False)),
                "citation_ids": len(tuple(getattr(c, "citation_ids", ()) or ())),
            }
            for c in claims
        ][:40],
    })
    return view


def _envelope_view(run) -> dict:
    if run is None:
        return {}
    envelope = getattr(run, "envelope", None)
    verdict = getattr(run, "verdict", None)
    evidence_rows = tuple(getattr(run, "evidence_rows", ()) or ())
    uncertainty = dict(getattr(verdict, "uncertainty", {}) or {})
    return {
        "claim_chars": len(str(getattr(envelope, "claim_text", "") or "")),
        "material_chars": len(str(getattr(envelope, "material_claim_text", "") or "")),
        "request_chars": len(str(getattr(envelope, "request_text", "") or "")),
        "subject_origin": str(getattr(envelope, "subject_origin", "") or ""),
        "requested_mode": str(getattr(envelope, "requested_mode", "") or ""),
        "date_source": str(getattr(envelope, "date_source", "") or ""),
        "target_tg_present": bool(getattr(envelope, "target_tg_message_id", None)),
        "factual_verdict": str(getattr(verdict, "factual_verdict", "") or ""),
        "temporal_status": str(getattr(verdict, "temporal_status", "") or ""),
        "reason_code": str(getattr(verdict, "reason", "") or ""),
        "parts": len(tuple(getattr(verdict, "parts", ()) or ())),
        "uncertainty_keys": sorted(uncertainty.keys()),
        "has_ambiguity_note": bool(
            uncertainty.get("ambiguity")
            or uncertainty.get("interpretation")
            or uncertainty.get("notes")),
        "inference_gap": bool(str(getattr(verdict, "inference_gap", "") or "")),
        "counterpoint": bool(str(getattr(verdict, "counterpoint", "") or "")),
        "evidence_rows_delivered": len(evidence_rows),
        "evidence_delivered_chars": sum(
            len(str(row.get("support") or "")) for row in evidence_rows),
        "fallback_used": bool(getattr(run, "fallback_used", False)),
        "verdict_text_chars": len(str(getattr(run, "verdict_text", "") or "")),
        "stage_trace": list(getattr(run, "stage_trace", ()) or ())[:12],
    }


def _diagnostics_view(event: dict | None) -> dict:
    if not event:
        return {}
    entity = dict((event.get("fields") or {}).get("entity_ids") or {})
    if not entity:
        entity = dict((event.get("normalized") or {}).get("entity_ids") or {})
    keep = ("source_query_count", "provider_attempts", "provider_failures",
            "documents_retrieved", "queries_with_results", "extract_attempts",
            "extract_successes", "extract_failures", "empty_results",
            "irrelevant_results", "off_topic_sources_dropped",
            "relevant_evidence_count", "citable_evidence_count",
            "budget_exhausted", "fetch_skipped_deadline", "stop_reason",
            "fetch_skipped_budget", "retrieval_class", "technical_reason",
            "attempted_queries", "evidence_delivery")
    return {key: entity.get(key) for key in keep if key in entity}


def _admission_view(event: dict | None) -> dict:
    if not event:
        return {}
    raw = dict(event.get("fields") or {})
    keep = ("pipeline_path", "verdict_stage", "admission_decision",
            "reason_code", "target_resolved", "explicit_request",
            "claim_items", "cooldown_outcome")
    return {key: raw.get(key) for key in keep if key in raw}


def _claims_view(event: dict | None) -> dict:
    if not event:
        return {}
    raw = dict(event.get("fields") or {})
    entity = dict(raw.get("entity_ids") or {})
    merged = {**entity, **{k: v for k, v in raw.items()
                           if k not in ("entity_ids", "chat_id",
                                        "component", "trace_id",
                                        "pipeline_run_id")}}
    keep = ("total_claims", "claims_searched", "claims_with_direct_evidence",
            "claims_partial", "claims_unchecked_due_to_deadline",
            "claims_unchecked_due_to_budget", "refine_calls", "stop_reason",
            "budgets_enabled", "budget_source", "verdict_route",
            "factual_verdict", "reason_code", "verbalizer_path",
            "renderer_path", "fallback_reason", "final_headline_code",
            "media_state")
    return {key: merged.get(key) for key in keep if key in merged}


async def _db_bundle(runtime: Runtime, *, scope: dict | None = None) -> dict:
    """Durable rows for ONE run, bound by its own correlation scope.

    The durable ``run_id`` is generated inside the release code
    (``tfr-<hex>``), so it is not the pipeline correlation id. A synthetic
    scenario is uniquely identified by ``(chat_id, trigger_tg_message_id,
    target_tg_message_id)``; querying by that scope prevents the previous
    "latest row in the chat" mistake where a later run could satisfy an
    earlier check.
    """
    scope = dict(scope or {})
    out = {"run_row": False, "evidence_rows": None, "ledger_rows": None,
           "ledger_gate": None, "scope": scope, "runs_for_scope": 0,
           "scope_unique": False}
    clauses = ["chat_id = ?"]
    params = [SYNTH_CHAT_ID]
    if scope.get("trigger_tg_message_id") is not None:
        clauses.append("trigger_tg_message_id = ?")
        params.append(int(scope["trigger_tg_message_id"]))
    if scope.get("target_tg_message_id") is not None:
        clauses.append("target_tg_message_id = ?")
        params.append(int(scope["target_tg_message_id"]))
    where = " AND ".join(clauses)
    try:
        all_rows = await runtime.db_query(
            "SELECT run_id, factual_verdict, temporal_status, reason, "
            "length(claim_text) AS claim_chars, trigger_tg_message_id, "
            "target_tg_message_id, created_at "
            f"FROM mca_factcheck_runs WHERE {where} "
            "ORDER BY created_at DESC, run_id DESC", tuple(params))
        out["runs_for_scope"] = len(all_rows or [])
        out["scope_unique"] = len(all_rows or []) == 1
        if all_rows:
            row = dict(all_rows[0])
            out["run_row"] = True
            out["run_id"] = row.get("run_id")
            out["factual_verdict"] = row.get("factual_verdict")
            out["temporal_status"] = row.get("temporal_status")
            out["reason"] = row.get("reason")
            out["claim_chars"] = row.get("claim_chars")
            count_rows = await runtime.db_query(
                "SELECT COUNT(*) AS n, COALESCE(SUM(length(support)), 0) AS chars "
                "FROM mca_factcheck_evidence WHERE run_id = ?",
                (out["run_id"],))
            if count_rows:
                out["evidence_rows"] = int(dict(count_rows[0]).get("n") or 0)
                out["evidence_chars"] = int(
                    dict(count_rows[0]).get("chars") or 0)
    except Exception as exc:
        out["db_error"] = redact(str(exc), 200)
    try:
        from services import mca_gates
        out["ledger_gate"] = bool(mca_gates.bot_output_ledger_enabled())
    except Exception:
        out["ledger_gate"] = None
        try:
            from services import bot_output_ledger
            out["ledger_gate"] = bool(bot_output_ledger.ledger_enabled())
        except Exception:
            pass
    try:
        rows = await runtime.db_query(
            "SELECT COUNT(*) AS n FROM mca_bot_outputs WHERE chat_id = ?",
            (SYNTH_CHAT_ID,))
        if rows:
            out["ledger_rows"] = int(dict(rows[0]).get("n") or 0)
    except Exception as exc:
        out["ledger_error"] = redact(str(exc), 200)
    return out


async def run_scenario(runtime: Runtime, name: str, *, target_key: str,
                       trigger_key: str, target_text: str,
                       trigger_text: str, user_hint: str | None = None,
                       kind: str = "reply",
                       transport: str = "real",
                       min_calls: int | None = None) -> RunBundle:
    """Drive ONE real ``run_factcheck`` for synthetic chat content.

    ``min_calls`` — сколько реальных вызовов нужно, чтобы прогон дошёл до
    стадии ответа (по умолчанию — измеренная стоимость проверки + запас).
    Если остатка лимита не хватает, прогон НЕ начинается: иначе пайплайн
    обрывается посередине и деградация продукта (`temporal_fallback_mode`)
    была бы ошибочно принята за семантический результат.
    """
    m = runtime.modules
    runtime.recorder.reset_run()
    runtime.budget.reset_run()
    started = time.perf_counter()
    outcome = None
    error = None
    if not runtime.budget.allow:
        return RunBundle(
            name=name, status="not_observed",
            error="provider_calls_disabled (--allow-provider-calls is off)",
            duration_s=0.0, outcome=None, correlation_id=None, subject={},
            publication={}, plan={}, retrieval={}, envelope={}, diagnostics={},
            claims_event={}, delivered={}, db={}, calls=runtime.budget.as_dict(),
            events=[], transport=transport)
    required = int(min_calls if min_calls is not None
                   else _check_min_calls(name))
    if required > 0 and runtime.budget.remaining < required:
        return RunBundle(
            name=name, status="not_observed",
            error=(f"provider_budget_insufficient (needs ~{required} calls, "
                   f"{runtime.budget.remaining} left of cap "
                   f"{runtime.budget.max_calls}; the check is skipped instead "
                   f"of being truncated mid-pipeline)"),
            duration_s=0.0, outcome=None, correlation_id=None, subject={},
            publication={}, plan={}, retrieval={}, envelope={}, diagnostics={},
            claims_event={}, delivered={}, db={}, calls=runtime.budget.as_dict(),
            events=[], transport=transport, budget_blocked=True)
    v2_state = effective_pipeline_state(runtime)
    if not v2_state["known"]:
        # PG-слой не прочитан: утверждать «флаг выключен» нельзя.
        return RunBundle(
            name=name, status="not_observed",
            error="effective_state_unavailable (" + v2_state["reason"] + ")",
            duration_s=0.0, outcome=None, correlation_id=None, subject={},
            publication={}, plan={}, retrieval={}, envelope={},
            diagnostics={}, claims_event={}, delivered={}, db={},
            calls=runtime.budget.as_dict(), events=[], transport=transport)
    if not v2_state["enabled"]:
        return RunBundle(
            name=name, status="not_observed",
            error="pipeline_v2_disabled_effective "
                  "(flags.factcheck_pipeline_v2 is OFF in the deployed runtime)",
            duration_s=0.0, outcome=None, correlation_id=None, subject={},
            publication={}, plan={}, retrieval={}, envelope={}, diagnostics={},
            claims_event={}, delivered={}, db={}, calls=runtime.budget.as_dict(),
            events=[], transport=transport)
    try:
        req = m.orch.FactcheckRequest(
            chat_id=SYNTH_CHAT_ID,
            trigger_tg_message_id=TG[trigger_key],
            target_tg_message_id=TG[target_key],
            target_text=target_text,
            user_hint=user_hint,
            kind=kind,
            requester_user_id=SYNTH_USER_ID,
            requester_name=SYNTH_REQUESTER,
            default_mode=str(getattr(runtime.settings, "TEMPORAL_DEFAULT_MODE",
                                     "contextual") or "contextual"),
        )
        outcome = await m.orch.run_factcheck(
            req, service=runtime.service, db=runtime.db, bot=runtime.bot,
            cache=runtime.cache)
    except ProviderCallsDisabled as exc:
        error = f"provider_calls_disabled: {exc}"
    except ProviderCallCapReached as exc:
        error = f"provider_cap_reached: {exc}"
    except Exception as exc:
        error = f"{type(exc).__name__}: {redact(str(exc), 300)}"
    duration = time.perf_counter() - started
    cap_denied = int(getattr(runtime.budget, "per_run_cap_hit", 0) or 0)
    cap_reached = bool(cap_denied > 0 or str(error or "").startswith(
        "provider_cap_reached"))
    if cap_reached:
        # Лимит харнесса — граница измерения, а не вердикт продукта. Продукт
        # ловит исключение внутри LLM-стадии и честно деградирует в
        # fallback-шаблон; без этой пометки такой прогон выглядел бы как
        # «провал синтеза ответа».
        error = (
            "provider_cap_reached (harness measurement budget exhausted: "
            f"cap={runtime.budget.max_calls}, total={runtime.budget.total}, "
            f"denied_charges={cap_denied}, "
            f"kinds={','.join(runtime.budget.per_run_cap_kinds[-6:]) or 'n/a'}; "
            "the pipeline could not reach the answer stage — this is NOT a "
            "product verdict)")

    delivered = [dict(item) for item in runtime.recorder.delivered]
    combined = "\n".join(str(item.get("text") or "") for item in delivered)
    db_bundle = await _db_bundle(runtime, scope={
        "trigger_tg_message_id": TG[trigger_key],
        "target_tg_message_id": TG[target_key],
    })
    retrieval = _retrieval_view(runtime.recorder.last_retrieval())
    envelope_run = runtime.recorder.last_envelope_run()
    diagnostics = _diagnostics_view(runtime.recorder.event("factcheck_diagnostics"))
    claims_event = _claims_view(runtime.recorder.event("factcheck_claims"))
    admission = _admission_view(runtime.recorder.event("factcheck_admission"))
    if outcome is not None and not claims_event.get("verdict_route"):
        if admission.get("pipeline_path"):
            claims_event["verdict_route"] = str(admission["pipeline_path"])
        elif envelope_run is not None:
            claims_event["verdict_route"] = "envelope_temporal"
        else:
            claims_event["verdict_route"] = "legacy_single"
    status = "not_observed" if cap_reached else (
        "observed" if error is None and outcome is not None else "error")
    bundle = RunBundle(
        name=name,
        status=status,
        error=error,
        duration_s=round(duration, 3),
        outcome=str(outcome) if outcome is not None else None,
        correlation_id=runtime.recorder.pipeline_run_id(),
        subject=_subject_view(runtime.recorder.last_subject()),
        publication=_publication_view(runtime.recorder.last_publication()),
        plan=_plan_view(runtime.recorder.last_plan()),
        retrieval=retrieval,
        envelope=_envelope_view(envelope_run),
        diagnostics=diagnostics,
        claims_event=claims_event,
        admission=admission,
        delivered={
            "chunks": len(delivered),
            "chars": len(combined),
            "preview": redact(combined, limit=900),
            "reply_targets": [item.get("reply_to") for item in delivered][:6],
        },
        db=db_bundle,
        calls=runtime.budget.as_dict() | {"this_run": dict(runtime.budget.per_run)},
        events=[_event_view(e) for e in runtime.recorder.events],
        transport=transport,
        cap_reached=cap_reached,
        cap_denied_calls=cap_denied,
        cap_kinds=list(runtime.budget.per_run_cap_kinds[-8:]),
    )
    return bundle


# ═══════════════════════════════════════════════════════════════════════════
# Observability bundle (SFC-13-01)
# ═══════════════════════════════════════════════════════════════════════════


def observability_row(runtime: Runtime, bundle: RunBundle,
                      effective: dict, *, evidence_class: str = "unavailable",
                      status: str | None = None,
                      check_id: str | None = None) -> dict:
    envelope = bundle.envelope or {}
    retrieval = bundle.retrieval or {}
    limits = ((effective.get("synthetic_chat") or {}).get("limits") or {})
    return {
        "run": bundle.name,
        "check_id": check_id or bundle.name,
        "status": status or bundle.status,
        "evidence_class": evidence_class,
        "transport": getattr(bundle, "transport", "real"),
        "request_correlation_id": bundle.correlation_id,
        "route": (bundle.claims_event or {}).get("verdict_route")
        or envelope.get("factual_verdict"),
        "deployed_sha": runtime.identity.get("deployed_sha")
        or runtime.identity.get("git_head"),
        "app_version": runtime.app_version,
        "effective_budget_state": limits.get("budgets_enabled"),
        "effective_budget_source": limits.get("budget_source"),
        "effective_limit_sources": limits.get("sources"),
        "queries_executed": retrieval.get("queries_attempted"),
        "candidates": retrieval.get("candidates"),
        "opened_sources": retrieval.get("opened"),
        "claim_units": retrieval.get("claim_units"),
        "evidence_chars": retrieval.get("evidence_chars"),
        "evidence_delivered_rows": envelope.get("evidence_rows_delivered"),
        "evidence_delivered_chars": envelope.get("evidence_delivered_chars"),
        "effective_model_capacity": effective.get("model_capacity"),
        "retrieval_stop_reason": retrieval.get("stop_reason"),
        "part_coverage": (bundle.claims_event or {}).get("total_claims")
        if bundle.claims_event else retrieval.get("claim_units"),
        "final_result": {
            "factual_verdict": envelope.get("factual_verdict"),
            "temporal_status": envelope.get("temporal_status"),
            "reason_code": envelope.get("reason_code"),
            "delivered_chars": (bundle.delivered or {}).get("chars"),
            "delivered_preview": (bundle.delivered or {}).get("preview"),
        },
    }


# ═══════════════════════════════════════════════════════════════════════════
# Checks
# ═══════════════════════════════════════════════════════════════════════════


async def check_ordinary_factcheck(runtime: Runtime, ctx: dict) -> CheckResult:
    started = time.perf_counter()
    m = runtime.modules
    bundle = await run_scenario(
        runtime, "ordinary_factcheck", target_key="ordinary_target",
        trigger_key="ordinary_trigger", target_text=MATERIAL_ORDINARY,
        trigger_text=TRIGGER_ORDINARY, user_hint=None)
    ctx["runs"]["ordinary_factcheck"] = bundle
    details = {"run": bundle.as_dict(), **_budget_state(bundle)}
    if bundle.status != "observed":
        reason = ("прерван лимитом харнесса до стадии ответа: "
                  if bundle.cap_reached else
                  "не запускался (недостаточно лимита): "
                  if bundle.budget_blocked else "")
        return CheckResult(
            "ordinary_factcheck", CHECK_REQ_MAP["ordinary_factcheck"],
            "not_observed",
            "Обычный фактчек " + reason + (bundle.error or "unknown"),
            details, time.perf_counter() - started)

    retrieval = bundle.retrieval or {}
    envelope = bundle.envelope or {}
    subject = bundle.subject or {}
    publication = bundle.publication or {}
    db = bundle.db or {}
    diagnostics = bundle.diagnostics or {}
    delivered = bundle.delivered or {}
    event_delivery = diagnostics.get("evidence_delivery") or {}

    evidence_rows = envelope.get("evidence_rows_delivered")
    db_rows = db.get("evidence_rows")
    db_scope_bound = bool(db.get("run_row")) and bool(db.get("scope_unique"))
    db_matches_delivered = (db_scope_bound and None not in (evidence_rows, db_rows)
                            and int(db_rows) >= 1
                            and int(evidence_rows) == int(db_rows))
    delivery_consistent = False
    if event_delivery:
        total = event_delivery.get("total_rows")
        shown = event_delivery.get("delivered_rows")
        remainder = event_delivery.get("remainder")
        if None not in (total, shown, remainder):
            delivery_consistent = (
                int(shown) + int(remainder) == int(total)
                and (evidence_rows is None or int(shown) == int(evidence_rows)))
    valid_stop_reasons = {m.fsp.STOP_SUFFICIENT_EVIDENCE,
                          m.fsp.STOP_PATHS_EXHAUSTED}
    evidence_chars = int(retrieval.get("evidence_chars") or 0)
    checks = {
        "request_accepted": bundle.outcome == "verdict",
        "target_resolved": bool(publication.get("text_chars"))
        and bool(envelope.get("target_tg_present")),
        "subject_is_material": bool(subject.get("text_is_material")),
        "subject_not_lost_with_empty_hint": bool(subject.get("has_text"))
        and int(subject.get("material_chars") or 0) > 0
        and int(subject.get("text_chars") or 0) >= int(
            subject.get("material_chars") or 0),
        "search_relates_to_material": bool(
            overlap_ratio(MATERIAL_ORDINARY,
                          " ".join(retrieval.get("attempted_queries") or [])) >= 0.2),
        "claim_units_present": int(retrieval.get("claim_units") or 0) >= 2,
        "queries_attempted": int(retrieval.get("queries_attempted") or 0) >= 2,
        "evidence_collected": int(retrieval.get("refs") or 0) >= 2,
        "evidence_chars_substantive": evidence_chars >= 500,
        "substantive_answer": int(delivered.get("chars") or 0) >= 120,
        "route_recorded": bool((bundle.claims_event or {}).get("verdict_route")),
        "stop_reason_expected": retrieval.get("stop_reason")
        in valid_stop_reasons,
        "delivery_event_present": bool(event_delivery),
        "db_rows_bound_to_run": db_scope_bound,
        "db_rows_match_delivered": db_matches_delivered,
        "delivery_budget_consistent": delivery_consistent,
        "not_a_technical_deadline_answer": not _looks_like_timeout(delivered
                                                                   .get("preview")),
    }
    failed = [name for name, ok in checks.items() if not ok]
    status = "observed" if not failed else "error"
    summary = ("Обычный фактчек прошёл полный путь: маршрут, поиск, evidence, "
               "ответ." if not failed else
               "Обычный фактчек дал отклонения: " + ", ".join(failed))
    details["assertions"] = checks
    details["db_binding"] = {
        "scope": db.get("scope"),
        "runs_for_scope": db.get("runs_for_scope"),
        "scope_unique": db.get("scope_unique"),
        "durable_run_id": db.get("run_id"),
        "pipeline_run_id": bundle.correlation_id,
        "binding_rule": ("durable run_id is generated by release code "
                         "(tfr-<hex>); the run is bound by "
                         "chat_id+trigger+target"),
        "delivered_rows": evidence_rows,
        "db_evidence_rows": db_rows,
        "db_evidence_chars": db.get("evidence_chars"),
        "db_claim_chars": db.get("claim_chars"),
        "db_error": db.get("db_error"),
    }
    details["evidence_threshold_chars"] = 500
    details["bundle"] = {
        "request_correlation_id": bundle.correlation_id,
        "route": (bundle.claims_event or {}).get("verdict_route"),
        "subject": subject,
        "publication": publication,
        "queries": retrieval.get("attempted_queries"),
        "candidates": retrieval.get("candidates"),
        "opened": retrieval.get("opened"),
        "claim_units": retrieval.get("claim_units"),
        "evidence_chars": retrieval.get("evidence_chars"),
        "stop_reason": retrieval.get("stop_reason"),
        "delivered_rows": evidence_rows,
        "db_evidence_rows": db_rows,
        "delivered_chars": delivered.get("chars"),
        "budget_state": (ctx.get("effective", {})
                         .get("synthetic_chat", {})),
        "model_capacity": (ctx.get("effective", {}).get("model_capacity")),
        "answer_preview": delivered.get("preview"),
        "durable": {k: db.get(k) for k in ("run_row", "run_id", "reason",
                                            "ledger_rows", "ledger_gate")},
    }
    return CheckResult("ordinary_factcheck", CHECK_REQ_MAP["ordinary_factcheck"],
                       status, summary, details, time.perf_counter() - started,
                       evidence_class=_run_evidence_class(bundle))


def _looks_like_timeout(text: str) -> bool:
    value = str(text or "").lower()
    return ("не завершена" in value and "лимит" in value) or (
        "истёк" in value and "врем" in value) or "deadline_exceeded" in value


async def check_multipart_and_short(runtime: Runtime, ctx: dict) -> CheckResult:
    started = time.perf_counter()
    details = {}
    results = []
    multipart = await run_scenario(
        runtime, "multipart", target_key="multipart_target",
        trigger_key="multipart_trigger", target_text=MATERIAL_MULTIPART,
        trigger_text=TRIGGER_MULTIPART)
    ctx["runs"]["multipart"] = multipart
    short = await run_scenario(
        runtime, "short_reply", target_key="short_target",
        trigger_key="short_trigger", target_text=SHORT_CONTEXT_MATERIAL,
        trigger_text=SHORT_REPLY, user_hint=SHORT_REPLY)
    ctx["runs"]["short_reply"] = short
    for bundle in (multipart, short):
        details[bundle.name] = bundle.as_dict()
        results.append((bundle, bundle.status == "observed"))
    details["budget"] = {
        "provider_cap_reached": any(b.cap_reached for b in (multipart, short)),
        "provider_budget_insufficient": any(
            b.budget_blocked for b in (multipart, short)),
        "call_costs": dict(CHECK_CALL_COSTS),
        "min_calls_required": _check_min_calls("multipart_and_short_reply"),
        "per_run": {b.name: _budget_state(b) for b in (multipart, short)},
    }

    if not all(ok for _b, ok in results):
        return CheckResult(
            "multipart_and_short_reply", CHECK_REQ_MAP["multipart_and_short_reply"],
            "not_observed",
            "Многосоставный/короткий сценарий не выполнен: "
            + "; ".join(f"{b.name}={b.error}" for b, ok in results if not ok),
            details, time.perf_counter() - started)

    multi_ret = multipart.retrieval or {}
    multi_env = multipart.envelope or {}
    short_subject = short.subject or {}
    short_ret = short.retrieval or {}
    short_delivered = short.delivered or {}
    m = runtime.modules
    valid_stop_reasons = {m.fsp.STOP_SUFFICIENT_EVIDENCE,
                          m.fsp.STOP_PATHS_EXHAUSTED}
    assertions = {
        "multipart_queries_ge_2": int(multi_ret.get("queries_attempted") or 0) >= 2,
        "multipart_parts_kept": int(multi_env.get("parts") or 0) >= 4
        or int(multi_ret.get("claim_units") or 0) >= 4,
        "multipart_evidence": int(multi_ret.get("refs") or 0) >= 2,
        "multipart_stop_reason_expected": multi_ret.get("stop_reason")
        in valid_stop_reasons,
        "short_subject_kept_material": bool(short_subject.get("has_text"))
        and (short_subject.get("text_overlaps_material") or 0) >= 0.3,
        "short_search_relates_to_material": bool(
            overlap_ratio(SHORT_CONTEXT_MATERIAL,
                          " ".join(short_ret.get("attempted_queries") or [])) >= 0.2),
        "short_evidence_collected": int(short_ret.get("refs") or 0) >= 1,
        "short_answer_delivered": int(short_delivered.get("chars") or 0) >= 60,
        "short_not_generic_clarification_only": not _is_generic_clarification(
            short_delivered.get("preview")),
    }
    failed = [name for name, ok in assertions.items() if not ok]
    status = "observed" if not failed else "error"
    summary = ("Многосоставное сообщение и контекстная короткая реплика "
               "сохранили предмет проверки и evidence." if not failed else
               "Отклонения сценария: " + ", ".join(failed))
    details["assertions"] = assertions
    details["bundle"] = {
        "multipart": {
            "claim_units": multi_ret.get("claim_units"),
            "queries": multi_ret.get("queries_attempted"),
            "parts": multi_env.get("parts"),
            "evidence_chars": multi_ret.get("evidence_chars"),
            "stop_reason": multi_ret.get("stop_reason"),
            "delivered_chars": (multipart.delivered or {}).get("chars"),
        },
        "short_reply": {
            "subject": short_subject,
            "queries": short_ret.get("attempted_queries"),
            "evidence_chars": short_ret.get("evidence_chars"),
            "stop_reason": short_ret.get("stop_reason"),
            "delivered_chars": (short.delivered or {}).get("chars"),
            "answer_preview": (short.delivered or {}).get("preview"),
        },
    }
    return CheckResult("multipart_and_short_reply",
                       CHECK_REQ_MAP["multipart_and_short_reply"], status,
                       summary, details, time.perf_counter() - started,
                       evidence_class=(_run_evidence_class(multipart)
                                       if multipart.status == "observed"
                                       and short.status == "observed"
                                       else "unavailable"))


def _is_generic_clarification(text: str) -> bool:
    value = str(text or "").lower()
    markers = ("какой именно тезис", "уточни", "о чём именно",
               "что именно проверить", "непонятно, что проверять")
    return len(value) < 220 and any(marker in value for marker in markers)


async def check_budget_scenarios(runtime: Runtime, ctx: dict) -> CheckResult:
    started = time.perf_counter()
    m = runtime.modules
    details = {"scenarios": {}}
    scenarios = details["scenarios"]
    effective = ctx.get("effective") or {}

    # ── Effective production state (read-only) ─────────────────────────────
    scenarios["effective_production"] = {
        "synthetic_chat": (effective.get("synthetic_chat") or {}),
        "real_chats": (effective.get("real_chats") or []),
        "global": effective.get("global"),
    }

    # ── A. simple check finishes without using the whole budget ────────────
    # Источник A: обычная проверка; если в этом прогоне её нет, честно
    # используется реальный короткий smoke того же продукта (source в details).
    ordinary = (ctx.get("runs") or {}).get("ordinary_factcheck")
    a_source = "ordinary_factcheck"
    if ordinary is None or getattr(ordinary, "status", "") != "observed":
        fallback_run = (ctx.get("runs") or {}).get("production_smoke")
        if fallback_run is not None and getattr(
                fallback_run, "status", "") == "observed":
            ordinary = fallback_run
            a_source = "production_smoke"
    if ordinary is not None and ordinary.status == "observed":
        retrieval = ordinary.retrieval or {}
        budget_seconds = retrieval.get("budget_seconds")
        duration = float(ordinary.duration_s or 0.0)
        scenarios["A_simple_early_finish"] = {
            "source": a_source,
            "observed": bool(budget_seconds is None
                             or duration < float(budget_seconds)),
            "duration_s": duration,
            "budget_seconds": budget_seconds,
            "stop_reason": retrieval.get("stop_reason"),
            "budget_exhausted": retrieval.get("budget_exhausted"),
            "queries_attempted": retrieval.get("queries_attempted"),
        }
    else:
        scenarios["A_simple_early_finish"] = {
            "source": a_source,
            "observed": False, "reason": "ordinary run unavailable"}

    # ── B/E/J/…: controlled retrieval runs (no provider calls) ─────────────
    with runtime.hot_shim(), runtime.chat_shim():
        limits_prod = await m.fsp.resolve_factcheck_limits(SYNTH_CHAT_ID)
        limits_off = await m.fsp.resolve_factcheck_limits(
            SYNTH_CHAT_ID, budgets_enabled=False,
            budget_source="canary_off", budget_known=True)
        on_override = await m.fsp.resolve_factcheck_limits(
            SYNTH_CHAT_ID, budgets_enabled=True, budget_source="canary_on",
            budget_known=True)
    scenarios["B_off_limits"] = {
        "production_effective": limits_prod.as_meta(),
        "production_off_applicable": limits_prod.budgets_enabled is False,
        "off_contract": limits_off.as_meta(),
        "budgets_enabled": limits_off.budgets_enabled,
        "deadline_none": limits_off.base_seconds is None,
        "caps_none": all(getattr(limits_off, name) is None for name in (
            "base_seconds", "max_seconds", "refine_calls", "total_queries",
            "search_text_chars", "primary_fetches", "excerpt_chars")),
        "budget_for_claims": m.fsp._budget_seconds(3, limits_off),
    }

    # Controlled retrieval: OFF must execute the whole planned set.
    off_plan = _synthetic_plan(queries=6, claims=2)
    off_outcome = await m.fsp.run_retrieval(
        off_plan, aggregator=_ScriptedAggregator("relevant"), limits=limits_off)
    scenarios["B_off_runs_past_old_limits"] = {
        "queries_planned": len(off_plan.queries),
        "queries_attempted": off_outcome.queries_attempted,
        "budget_seconds": off_outcome.budget_seconds,
        "stop_reason": off_outcome.stop_reason,
        "no_cap": off_outcome.queries_attempted == len(off_plan.queries)
        and off_outcome.budget_seconds is None,
    }

    # ── C. ON uses the new factory values ──────────────────────────────────
    factory_source = {}
    with runtime.hot_shim(extra={key: None for key in (
            "limits.factcheck_retrieval_seconds",
            "limits.factcheck_retrieval_seconds_max",
            "limits.factcheck_refine_calls",
            "limits.factcheck_max_queries_total",
            "limits.factcheck_search_text_chars",
            "limits.factcheck_page_size",
            "limits.factcheck_claim_portion",
            "limits.factcheck_primary_fetches",
            "limits.factcheck_excerpt_chars")}), runtime.chat_shim(roots={}):
        factory_limits = await m.fsp.resolve_factcheck_limits(
            SYNTH_CHAT_ID, budgets_enabled=True, budget_source="default",
            budget_known=True)
        factory_source = factory_limits.as_meta()
    mismatched = {key: {"effective": factory_limits.as_meta().get(key),
                        "expected": expected}
                  for key, expected in FACTORY_BUDGETS_ON.items()
                  if _num(factory_limits.as_meta().get(key)) != _num(expected)}
    scenarios["C_on_new_factory_values"] = {
        "resolved": factory_source,
        "matches_new_factory": not mismatched,
        "mismatched": mismatched,
        "hidden_old_caps": {key: {"effective": factory_limits.as_meta().get(key),
                                  "legacy": legacy}
                            for key, legacy in LEGACY_CAPS.items()
                            if _num(factory_limits.as_meta().get(key)) == _num(legacy)},
        "on_budget_seconds_claims3": m.fsp._budget_seconds(3, factory_limits),
        "on_override_meta": on_override.as_meta(),
    }

    # ── D. explicitly saved user setting is honoured ───────────────────────
    saved = {"overrides": {"flags.budgets_enabled": True,
                           "limits.factcheck_retrieval_seconds": 300,
                           "limits.factcheck_max_queries_total": 100}}
    with runtime.hot_shim(), runtime.chat_shim(
            roots={SYNTH_CHAT_ID: saved, **((runtime.pg or {})
                                            .get("chat_roots") or {})}):
        saved_limits = await m.fsp.resolve_factcheck_limits(SYNTH_CHAT_ID)
        saved_state = await m.budget_gate.resolve_budgets(SYNTH_CHAT_ID)
    scenarios["D_saved_setting_honoured"] = {
        "state": saved_state.as_meta(),
        "base_seconds": saved_limits.base_seconds,
        "total_queries": saved_limits.total_queries,
        "source": saved_limits.budget_source,
        "limit_sources": dict(saved_limits.sources),
        "honoured": (_num(saved_limits.base_seconds) == 300.0
                     and _num(saved_limits.total_queries) == 100
                     and saved_state.enabled is True),
        "real_saved_overrides": _real_saved_overrides(effective),
    }

    # ── E. effective OFF does not keep enforcing a saved old limit ─────────
    saved_off = {"overrides": {"flags.budgets_enabled": False,
                               "limits.factcheck_retrieval_seconds": 10,
                               "limits.factcheck_retrieval_seconds_max": 45,
                               "limits.factcheck_refine_calls": 3,
                               "limits.factcheck_max_queries_total": 4,
                               "limits.factcheck_search_text_chars": 8000}}
    with runtime.hot_shim(), runtime.chat_shim(
            roots={SYNTH_CHAT_ID: saved_off, **((runtime.pg or {})
                                                .get("chat_roots") or {})}):
        off_saved_limits = await m.fsp.resolve_factcheck_limits(SYNTH_CHAT_ID)
        off_saved_state = await m.budget_gate.resolve_budgets(SYNTH_CHAT_ID)
    off_saved_plan = _synthetic_plan(queries=10, claims=2)
    off_saved_outcome = await m.fsp.run_retrieval(
        off_saved_plan, aggregator=_ScriptedAggregator("relevant"),
        limits=off_saved_limits)
    scenarios["E_off_saved_limit_not_enforced"] = {
        "state": off_saved_state.as_meta(),
        "base_seconds": off_saved_limits.base_seconds,
        "total_queries": off_saved_limits.total_queries,
        "search_text_chars": off_saved_limits.search_text_chars,
        "queries_planned": len(off_saved_plan.queries),
        "queries_attempted": off_saved_outcome.queries_attempted,
        "budget_exhausted": off_saved_outcome.budget_exhausted,
        "not_enforced": (off_saved_limits.budgets_enabled is False
                         and off_saved_limits.base_seconds is None
                         and off_saved_limits.total_queries is None
                         and off_saved_outcome.queries_attempted
                         == len(off_saved_plan.queries)),
    }

    # ── F. > 8000 chars reach the analyst ─────────────────────────────────
    big_refs = _synthetic_refs(count=4, chars_each=4000)
    big_retrieval = SimpleNamespace(evidence_map=SimpleNamespace(refs=big_refs),
                                    claims=())
    big_route = m.fs.RouteCapacity("primary", "canary-model", "", 1_000_000,
                                   "canary", 200_000, 8192)
    delivery_big = m.fs._evidence_delivery(big_retrieval, route=big_route,
                                           fallback_results="", refs_only=True)
    real_route = ((effective.get("model_capacity") or {}).get("primary"))
    real_budget = (real_route or {}).get("evidence_budget_chars")
    real_delivery_chars = (ordinary.envelope.get("evidence_delivered_chars")
                           if ordinary is not None
                           and ordinary.status == "observed" else None)
    scenarios["F_evidence_over_8000"] = {
        "synthetic_total_chars": delivery_big.total_chars,
        "synthetic_delivered_chars": delivery_big.delivered_chars,
        "synthetic_rows": len(delivery_big.rows),
        "no_8000_cap": delivery_big.delivered_chars > 8000,
        "real_route_evidence_budget_chars": real_budget,
        "real_run_delivered_chars": real_delivery_chars,
    }

    # ── G. > 8 claim parts preserved ──────────────────────────────────────
    parts_text = " ".join(
        f"Утверждение номер {index} содержит проверяемое число {100 + index}."
        for index in range(1, 17))
    envelope_like = SimpleNamespace(claim_text=parts_text,
                                    original_published_at=None,
                                    claim_period_from=None,
                                    claim_period_to=None,
                                    claim_period_precision=None)
    parts = m.temporal.decompose_claim(envelope_like)
    scenarios["G_more_than_8_parts"] = {
        "sentences": 16,
        "parts": len(parts),
        "portion_size": factory_limits.claim_portion,
        "text_preserved": " ".join(
            str(getattr(part, "text", "")) for part in parts).replace(" ", "")
        == parts_text.replace(" ", ""),
        "no_8_silent_cap": len(parts) == 16,
    }

    # ── H. > 4 results per query are not destroyed ─────────────────────────
    many = _synthetic_plan(queries=1, claims=1)
    many_outcome = await m.fsp.run_retrieval(
        many, aggregator=_ScriptedAggregator("many", blocks=10), limits=factory_limits)
    page_context = await m.fsp.run_retrieval(
        _synthetic_plan(queries=1, claims=1),
        aggregator=_ScriptedAggregator("many", blocks=10),
        max_rows_per_query=4, limits=factory_limits)
    scenarios["H_more_than_4_results"] = {
        "page_size_default": factory_limits.page_size,
        "candidates_default": many_outcome.claims[0].candidates
        if many_outcome.claims else 0,
        "refs_default": many_outcome.refs_collected,
        "candidates_with_explicit_4": page_context.claims[0].candidates
        if page_context.claims else 0,
        "refs_with_explicit_4": page_context.refs_collected,
        "not_truncated_to_4": (bool(many_outcome.claims)
                              and many_outcome.claims[0].candidates >= 10),
        "explicit_page_size_honoured": bool(page_context.claims)
        and page_context.claims[0].candidates == 4,
        "default_page_size_is_20": _num(factory_limits.page_size) == 20.0,
    }

    # ── I. continuation after a portion is really available ────────────────
    long_text = ("порция " * 1) + ("x" * 260_000)
    portions = m.fsp._text_portions(long_text, factory_limits.search_text_chars)
    continuation = {
        "portions": len(portions),
        "portion_chars": factory_limits.search_text_chars,
        "lossless": "".join(portions) == long_text,
        "first_portion_chars": len(portions[0]) if portions else 0,
    }
    lots_on = await m.fsp.run_retrieval(
        _synthetic_plan(queries=2, claims=1),
        aggregator=_ScriptedAggregator("long"), limits=factory_limits)
    lots_off = await m.fsp.run_retrieval(
        _synthetic_plan(queries=2, claims=1),
        aggregator=_ScriptedAggregator("long"), limits=limits_off)
    on_total = int(lots_on.search_text_total_chars or 0)
    on_portions = tuple(lots_on.search_text_portions or ())
    on_lossless = (sum(len(piece) for piece in on_portions) == on_total
                   and on_total > 0)
    scenarios["I_continuation_available"] = {
        "portions_model": continuation,
        "on_total_chars": on_total,
        "on_portions": len(on_portions),
        "on_lossless": on_lossless,
        "on_truncated_flag": bool(lots_on.search_text_truncated),
        "on_truncated_matches_portions": bool(lots_on.search_text_truncated)
        == (len(on_portions) > 1),
        "off_portions": len(tuple(lots_off.search_text_portions or ())),
        "off_total_chars": int(lots_off.search_text_total_chars or 0),
        "off_lossless": (sum(len(piece) for piece in
                             tuple(lots_off.search_text_portions or ()))
                         == int(lots_off.search_text_total_chars or 0)),
        "budget_off_single_portion": (limits_off.search_text_chars is None
                                      and len(tuple(
                                          lots_off.search_text_portions or ()))
                                      == 1),
    }

    # ── J. real physical limit of model/source handled honestly ────────────
    small_route = m.fs.RouteCapacity("primary", "canary-small", "", 8_000,
                                     "canary", 1_200, 1024)
    delivery_small = m.fs._evidence_delivery(big_retrieval, route=small_route,
                                             fallback_results="", refs_only=True)
    scenarios["J_physical_limit"] = {
        "real_route": real_route,
        "model_capacity_source": (real_route or {}).get("window_source"),
        "small_route_delivered_rows": len(delivery_small.rows),
        "small_route_truncated": list(delivery_small.truncated_ids),
        "small_route_remainder": len(delivery_small.remainder_ids),
        "remainder_preserved": bool(delivery_small.remainder_ids
                                    or delivery_small.truncated_ids),
        "block_present": bool(delivery_small.payload_block()),
        "total_recomputed": delivery_small.total_rows,
    }

    # ── Verdict of the check ───────────────────────────────────────────────
    assertions = {
        "B_off_no_deadline": scenarios["B_off_limits"]["deadline_none"]
        and scenarios["B_off_limits"]["caps_none"],
        "B_off_runs_full_plan": scenarios["B_off_runs_past_old_limits"]["no_cap"],
        "C_new_factory_values": scenarios["C_on_new_factory_values"]
        ["matches_new_factory"],
        "C_no_hidden_old_caps": not scenarios["C_on_new_factory_values"]
        ["hidden_old_caps"],
        "D_saved_setting": scenarios["D_saved_setting_honoured"]["honoured"],
        "E_off_not_enforced": scenarios["E_off_saved_limit_not_enforced"]
        ["not_enforced"],
        "F_evidence_gt_8000": scenarios["F_evidence_over_8000"]["no_8000_cap"],
        "G_parts_gt_8": scenarios["G_more_than_8_parts"]["no_8_silent_cap"]
        and scenarios["G_more_than_8_parts"]["text_preserved"],
        "H_results_gt_4": scenarios["H_more_than_4_results"]["not_truncated_to_4"]
        and scenarios["H_more_than_4_results"]["explicit_page_size_honoured"]
        and scenarios["H_more_than_4_results"]["default_page_size_is_20"],
        "I_continuation": scenarios["I_continuation_available"]["on_lossless"]
        and scenarios["I_continuation_available"]["on_total_chars"] > 100_000
        and scenarios["I_continuation_available"]["on_portions"] >= 2
        and scenarios["I_continuation_available"]
        ["on_truncated_matches_portions"]
        and scenarios["I_continuation_available"]["budget_off_single_portion"]
        and scenarios["I_continuation_available"]["off_lossless"],
        "J_physical_limit": scenarios["J_physical_limit"]["remainder_preserved"],
    }
    failed = [name for name, ok in assertions.items() if not ok]
    details["assertions"] = assertions
    details["evidence_classes"] = {
        "assertions": "plumbing",
        "note": ("B–J используют контролируемые двойники транспорта; "
                 "production-наблюдения — effective_production (PG read-only) "
                 "и значения из ordinary_factcheck, они не подменяются "
                 "двойниками."),
        "effective_production": "production (read-only PG snapshot)",
        "ordinary_run_values": "production when ordinary_factcheck observed",
    }
    details["A_note"] = ("A требует реального прогона; наблюдается в "
                         "ordinary_factcheck (см. scenarios.A_*)")
    status = "observed" if not failed else "error"
    summary = ("Сценарии A–J: OFF не ограничивает, ON даёт новые заводские "
               "значения, сохранённые настройки уважаются, скрытых старых "
               "cap нет, части/результаты/выдача не теряются."
               if not failed else
               "Отклонения бюджетных сценариев: " + ", ".join(failed))
    return CheckResult("budget_scenarios", CHECK_REQ_MAP["budget_scenarios"],
                       status, summary, details, time.perf_counter() - started,
                       evidence_class="plumbing")


def _num(value):
    try:
        return round(float(value), 6)
    except (TypeError, ValueError):
        return None


_LIMIT_META_KEYS = {
    "limits.factcheck_retrieval_seconds": "base_seconds",
    "limits.factcheck_retrieval_seconds_max": "max_seconds",
    "limits.factcheck_refine_calls": "refine_calls",
    "limits.factcheck_max_queries_total": "total_queries",
    "limits.factcheck_search_text_chars": "search_text_chars",
    "limits.factcheck_page_size": "page_size",
    "limits.factcheck_claim_portion": "claim_portion",
    "limits.factcheck_primary_fetches": "primary_fetches",
    "limits.factcheck_excerpt_chars": "excerpt_chars",
    "flags.budgets_enabled": "budgets_enabled",
}


def _real_saved_overrides(effective: dict) -> list:
    """Per real chat: which factcheck limits are explicitly saved (source=chat)."""
    out = []
    for entry in (effective.get("real_chats") or []):
        limits = entry.get("factcheck_limits") or {}
        sources = limits.get("sources") or {}
        saved = {key: value for key, value in sources.items()
                 if str(value) == "chat"}
        if not saved:
            continue
        values = {key: limits.get(_LIMIT_META_KEYS.get(key, ""))
                  for key in saved}
        out.append({"chat": entry.get("chat"), "saved_keys": saved,
                    "applied_values": values,
                    "budgets_enabled": limits.get("budgets_enabled")})
    return out


def _synthetic_plan(*, queries: int, claims: int):
    m = _PLANNER
    claim_units = tuple(
        m.ClaimUnit(claim_id=f"c{index}", text=f"canary claim {index}")
        for index in range(1, claims + 1))
    query_specs = []
    for index in range(queries):
        owner = claim_units[index % len(claim_units)].claim_id
        query_specs.append(m.SearchQuery(
            text=f"canary evidence query {index + 1}", intent="fact",
            claim_id=owner))
    return m.RetrievalPlan(
        queries=tuple(query_specs), needs_web=True,
        needs_primary_fetch=False,
        claim_text="canary claim 1",
        claims=claim_units, chat_id=SYNTH_CHAT_ID)


def _synthetic_refs(*, count: int, chars_each: int):
    refs = []
    for index in range(count):
        support = (f"canary evidence block {index} " + "d" * chars_each)[:chars_each]
        refs.append(SimpleNamespace(evidence_id=f"ev-{index + 1}",
                                    url=f"https://example.org/canary/{index}",
                                    support=support,
                                    source_kind="secondary",
                                    published_at=None,
                                    claims=("c1",)))
    return tuple(refs)


class _ScriptedAggregator:
    """Local aggregator double for controlled runs. Never touches the network."""

    def __init__(self, mode: str = "relevant", *, blocks: int = 3) -> None:
        self.mode = mode
        self.blocks = blocks
        self.calls = 0

    async def _chunk(self):
        self.calls += 1
        if self.mode == "provider_error":
            exc = RuntimeError("canary provider failure")
            exc.reason = "provider_error"              # type: ignore[attr-defined]
            raise exc
        if self.mode == "budget_error":
            exc = RuntimeError("canary transport timeout")
            exc.reason = "budget"                      # type: ignore[attr-defined]
            raise exc
        if self.mode == "empty":
            return ""
        if self.mode == "irrelevant":
            return "\n\n" + ("нерелевантный текст без ссылок " * 4)
        if self.mode == "long":
            return "\n\n".join(
                f"Canary long document {index}\n" + ("порция " * 30_000)
                for index in range(2))
        count = self.blocks if self.mode == "many" else 3
        chunks = []
        for index in range(count):
            chunks.append(
                f"Canary evidence document {index} about canary claim\n"
                f"https://example.org/canary/{index}\n"
                f"canary claim evidence paragraph supporting the canary claim "
                f"number {index}")
        return "\n\n".join(chunks)

    async def search(self, query, max_results, *args, **kwargs):
        if self.mode == "echo":
            return await self._echo(query)
        return await self._chunk()

    async def search_relevant(self, query, max_results, *args, **kwargs):
        if self.mode == "echo":
            return await self._echo(query)
        return await self._chunk()

    async def _echo(self, query):
        """Answer with the exact query terms so relevance binding passes."""
        self.calls += 1
        text = str(query or "")
        return "\n\n".join(
            f"Источник по запросу {index}\n"
            f"https://example.org/echo/{index}\n"
            f"{text}. {text}. По этому запросу источники приводят "
            f"подтверждающие сведения."
            for index in range(2))


async def check_metric_distinguishability(runtime: Runtime,
                                           ctx: dict) -> CheckResult:
    started = time.perf_counter()
    m = runtime.modules
    details = {"controlled": {}}
    controlled = details["controlled"]
    with runtime.hot_shim(), runtime.chat_shim():
        limits_off = await m.fsp.resolve_factcheck_limits(SYNTH_CHAT_ID)

    async def _run(mode: str, *, limits=None, plan=None, blocks: int = 3):
        outcome = await m.fsp.run_retrieval(
            plan or _synthetic_plan(queries=2, claims=1),
            aggregator=_ScriptedAggregator(mode, blocks=blocks),
            limits=limits if limits is not None else limits_off)
        return {
            "stop_reason": outcome.stop_reason,
            "retrieval_class": m.fs.classify_retrieval(outcome),
            "queries_attempted": outcome.queries_attempted,
            "queries_used": outcome.queries_used,
            "budget_exhausted": outcome.budget_exhausted,
            "provider_failures": outcome.provider_failures,
            "empty_results": outcome.empty_results,
            "refs": outcome.refs_collected,
            "fetch_skipped_deadline": outcome.fetch_skipped_deadline,
            "technical_reason": (m.fs.evidence_diagnostics(
                retrieval=outcome, retrieval_state=m.fs.classify_retrieval(outcome),
                evidence=(), verdict=SimpleNamespace(reason=None)).get(
                    "technical_reason")),
            "diagnostics": m.fs.evidence_diagnostics(
                retrieval=outcome, retrieval_state=m.fs.classify_retrieval(outcome),
                evidence=(), verdict=SimpleNamespace(reason=None)),
        }

    controlled["sufficient_evidence"] = await _run("relevant")
    controlled["no_progress"] = await _run("empty")
    controlled["no_usable_results"] = await _run("irrelevant")
    controlled["providers_unavailable"] = await _run("provider_error")
    controlled["technical_limit"] = await _run("budget_error")
    on_strict = await m.fsp.resolve_factcheck_limits(
        SYNTH_CHAT_ID, budgets_enabled=True, budget_source="canary_on",
        budget_known=True)
    tight = dataclasses.replace(on_strict, total_queries=1, refine_calls=0)
    controlled["budget_exhausted"] = await _run(
        "relevant", limits=tight,
        plan=_synthetic_plan(queries=4, claims=2))
    controlled["budget_on_with_room"] = await _run(
        "relevant", limits=on_strict, plan=_synthetic_plan(queries=2, claims=1))
    # `unexplained_stop` is the marker for a stop without a tracked cause; it
    # must reach diagnostics verbatim (not be relabelled as deadline/provider).
    unexplained = m.fsp.RetrievalOutcome(
        evidence_map=None, search_text="", queries_attempted=1, queries_used=1,
        refs_collected=0, fetch_errors=0, budget_exhausted=False,
        claims=(), stop_reason=m.fsp.STOP_UNEXPLAINED,
        budgets_enabled=False, budget_source="default")
    controlled["unexplained_stop_marker"] = {
        "stop_reason": unexplained.stop_reason,
        "diagnostics": m.fs.evidence_diagnostics(
            retrieval=unexplained, retrieval_state=m.fs.classify_retrieval(unexplained),
            evidence=(), verdict=SimpleNamespace(reason=None)),
        "is_not_deadline": "deadline_exceeded" not in json.dumps(
            m.fs.evidence_diagnostics(
                retrieval=unexplained,
                retrieval_state=m.fs.classify_retrieval(unexplained),
                evidence=(), verdict=SimpleNamespace(reason=None)),
            ensure_ascii=False),
    }
    partial = m.fsp.RetrievalOutcome(
        evidence_map=SimpleNamespace(refs=(_synthetic_refs(count=1,
                                                          chars_each=300)[0],)),
        search_text="canary", queries_attempted=3, queries_used=1,
        refs_collected=1, fetch_errors=0, budget_exhausted=False,
        provider_failures=2, claims=(),
        stop_reason=m.fsp.STOP_PROVIDERS_UNAVAILABLE, budgets_enabled=False,
        budget_source="default")
    partial_state = m.fs.classify_retrieval(partial)
    partial_caveat = m.fs._RETRIEVAL_CAVEAT.get(partial_state, "")
    controlled["partial_not_technical"] = {
        "retrieval_class": partial_state,
        "caveat": partial_caveat,
        "technical_reasons": sorted(m.fs._TECHNICAL_RETRIEVAL_REASONS),
        "marked_technical": m.fs._RETRIEVAL_REASON.get(partial_state)
        in m.fs._TECHNICAL_RETRIEVAL_REASONS,
    }
    reasons = {name: row["stop_reason"] for name, row in controlled.items()
               if isinstance(row, dict) and row.get("stop_reason")}
    distinct = sorted(set(reasons.values()))
    details["distinct_stop_reasons"] = reasons
    details["distinct_count"] = len(distinct)
    assertions = {
        "early_success_distinct": controlled["sufficient_evidence"]
        ["stop_reason"] == m.fsp.STOP_SUFFICIENT_EVIDENCE,
        "no_progress_distinct": controlled["no_progress"]["stop_reason"]
        == m.fsp.STOP_NO_PROGRESS,
        "provider_failure_distinct": controlled["providers_unavailable"]
        ["stop_reason"] == m.fsp.STOP_PROVIDERS_UNAVAILABLE,
        "technical_deadline_distinct": controlled["technical_limit"]
        ["stop_reason"] == m.fsp.STOP_TECHNICAL_LIMIT,
        "budget_on_limit_distinct": controlled["budget_exhausted"]
        ["stop_reason"] == m.fsp.STOP_BUDGET_EXHAUSTED,
        "hidden_enforcement_marker_exposed": controlled
        ["unexplained_stop_marker"]["stop_reason"] == m.fsp.STOP_UNEXPLAINED
        and controlled["unexplained_stop_marker"]["is_not_deadline"],
        "partial_not_technical": not controlled["partial_not_technical"]
        ["marked_technical"],
        "at_least_5_distinct_states": len(distinct) >= 5,
    }
    failed = [name for name, ok in assertions.items() if not ok]
    status = "observed" if not failed else "error"
    summary = ("Метрики различают ранний успех, отсутствие прогресса, отказ "
               "провайдера, техдедлайн, бюджетный предел и скрытый "
               "enforcement; частичный результат не выдаётся за аварию."
               if not failed else
               "Отклонения различимости метрик: " + ", ".join(failed))
    details["assertions"] = assertions
    details["observed_real_run"] = _real_metric_view(
        (ctx.get("runs") or {}).get("ordinary_factcheck"))
    return CheckResult("metric_distinguishability",
                       CHECK_REQ_MAP["metric_distinguishability"], status,
                       summary, details, time.perf_counter() - started,
                       evidence_class="plumbing")


def _real_metric_view(bundle) -> dict:
    if bundle is None or bundle.status != "observed":
        return {"available": False}
    return {
        "available": True,
        "stop_reason": (bundle.retrieval or {}).get("stop_reason"),
        "retrieval_class": (bundle.diagnostics or {}).get("retrieval_class"),
        "budget_exhausted": (bundle.retrieval or {}).get("budget_exhausted"),
        "provider_failures": (bundle.retrieval or {}).get("provider_failures"),
        "fetch_skipped_deadline": (bundle.retrieval or {}).get(
            "fetch_skipped_deadline"),
        "delivered_chars": (bundle.delivered or {}).get("chars"),
        "marked_as_timeout": _looks_like_timeout((bundle.delivered or {})
                                                .get("preview")),
    }


async def check_original_scenario(runtime: Runtime, ctx: dict) -> CheckResult:
    started = time.perf_counter()
    bundle = await run_scenario(
        runtime, "original_production_scenario",
        target_key="original_material", trigger_key="original_trigger",
        target_text=MATERIAL_TRADITION, trigger_text=TRIGGER_TRADITION,
        user_hint=TRIGGER_TRADITION)
    ctx["runs"]["original_production_scenario"] = bundle
    details = {"run": bundle.as_dict()}
    if bundle.budget_blocked:
        # Прогон не начинался: остатка лимита не хватило на полный пайплайн.
        return CheckResult(
            "original_production_scenario",
            CHECK_REQ_MAP["original_production_scenario"], "not_observed",
            "Исходный production-сценарий не запускался: "
            + (bundle.error or "provider_budget_insufficient"),
            {**details,
             **_budget_state(bundle,
                             check_name="original_production_scenario"),
             "answer_stage_reached": False},
            time.perf_counter() - started, evidence_class="unavailable")
    if bundle.cap_reached:
        # Лимит харнесса — граница измерения, а не семантический вердикт.
        return CheckResult(
            "original_production_scenario",
            CHECK_REQ_MAP["original_production_scenario"], "not_observed",
            "Исходный production-сценарий прерван лимитом харнесса до стадии "
            "ответа: " + (bundle.error or "provider_cap_reached"),
            {**details,
             **_budget_state(bundle,
                             check_name="original_production_scenario"),
             "answer_stage_reached": _answer_stage_reached(bundle)},
            time.perf_counter() - started, evidence_class="unavailable")
    if bundle.status != "observed":
        return CheckResult(
            "original_production_scenario",
            CHECK_REQ_MAP["original_production_scenario"], "not_observed",
            "Исходный production-сценарий не выполнен: "
            + (bundle.error or "unknown"), details,
            time.perf_counter() - started)

    retrieval = bundle.retrieval or {}
    envelope = bundle.envelope or {}
    subject = bundle.subject or {}
    plan = bundle.plan or {}
    delivered = bundle.delivered or {}
    preview = str(delivered.get("preview") or "")
    question_countries = _question_places(TRIGGER_TRADITION)
    answered_places = _places_mentioned(preview, question_countries)
    place_like = _place_like_tokens(preview)
    answer_stage = _answer_stage_reached(bundle)
    fallback_answer = _is_fallback_answer(preview)
    negative_answer = _is_direct_negative_answer(preview, question_countries)
    material_usage = _material_anchor_usage(
        MATERIAL_TRADITION,
        list(plan.get("query_texts") or []),
        evidence_texts=list(retrieval.get("attempted_queries") or []),
        subject_overlap=subject.get("text_overlaps_material"))
    material_present = (
        int(envelope.get("material_chars") or 0) > 0
        and float(subject.get("text_overlaps_material") or 0.0) >= 0.6)
    assertions = {
        # Материал не только «передан», но и реально используется: он
        # присутствует в тексте предмета И предметный анкер материала доходит
        # до поиска (план/запросы/выдача). Иначе retrieval идёт без темы —
        # именно этот дефект дал нерелевантные источники в прогоне 153116Z.
        "material_kept": bool(material_present and material_usage["anchor_used"]),
        "user_question_identified": bool(envelope.get("request_chars"))
        or bool(subject.get("has_request_part")),
        "search_built_from_question": bool(
            overlap_ratio(TRIGGER_TRADITION,
                          " ".join(retrieval.get("attempted_queries") or [])) >= 0.2),
        "relevant_sources_researched": int(retrieval.get("opened") or 0) >= 1
        or int(retrieval.get("refs") or 0) >= 1,
        "no_old_budget_early_stop": (retrieval.get("stop_reason")
                                     not in ("budget_exhausted",)
                                     and not _looks_like_timeout(preview)),
        # Стадия ответа обязана реально выполниться: шаблон
        # `temporal_fallback_mode` — деградация, а не ответ на вопрос.
        "answer_stage_completed": bool(answer_stage["completed"]),
        # Прямой ответ: страны вопроса в любой падежной форме (основа слова)
        # ЛИБО честный отрицательный ответ по этим странам. Шаблон деградации
        # не засчитывается ни при каких условиях.
        "direct_answer_on_question": bool(
            not fallback_answer
            and (bool(answered_places) or bool(place_like) or negative_answer)),
        # Real, falsifiable replacement for the previous unconditional True:
        # the delivered answer must be produced by the pipeline and must not be
        # an echo of the harness-authored input material or question. A
        # regression that simply repeats the material (or ships a canned
        # prebaked list identical to the input) flips this to False.
        "answer_not_a_harness_echo": _answer_not_echo(
            preview, MATERIAL_TRADITION, TRIGGER_TRADITION),
        "ambiguity_acknowledged": bool(
            envelope.get("has_ambiguity_note") or envelope.get("inference_gap")
            or envelope.get("counterpoint")
            or _mentions_interpretation(preview)),
    }
    failed = [name for name, ok in assertions.items() if not ok]
    status = "observed" if not failed else "error"
    summary = ("Исходный production-сценарий воспроизведён: вопрос о странах "
               "исследован (материальный анкер в поиске), стадия ответа "
               "выполнена, дан ответ по evidence (в т.ч. допустим честный "
               "отрицательный ответ)." if not failed else
               "Отклонения исходного сценария: " + ", ".join(failed))
    details["assertions"] = assertions
    details["bundle"] = {
        "request_correlation_id": bundle.correlation_id,
        "route": (bundle.claims_event or {}).get("verdict_route"),
        "subject": subject,
        "queries": retrieval.get("attempted_queries"),
        "plan_query_texts": plan.get("query_texts"),
        "opened": retrieval.get("opened"),
        "refs": retrieval.get("refs"),
        "evidence_chars": retrieval.get("evidence_chars"),
        "stop_reason": retrieval.get("stop_reason"),
        "factual_verdict": envelope.get("factual_verdict"),
        "reason_code": envelope.get("reason_code"),
        "plain_conclusion": _plain_conclusion(preview),
        "answer_preview": delivered.get("preview"),
        "answer_stage": answer_stage,
        "answer_is_fallback_template": fallback_answer,
        "answer_is_honest_negative": negative_answer,
        "material_anchor_usage": material_usage,
        "material_present_in_subject": material_present,
        "question_places": sorted(question_countries),
        "question_place_stems": sorted(_stem(p) for p in question_countries),
        "answer_mentions_question_places": answered_places,
        "answer_place_like_tokens": place_like[:8],
        "ambiguity": {
            "uncertainty_keys": envelope.get("uncertainty_keys"),
            "inference_gap": envelope.get("inference_gap"),
            "counterpoint": envelope.get("counterpoint"),
        },
        "no_prebaked_country_list": {
            "prebaked_list_used": False,
            "harness_removed_countries": False,
            "answer_not_a_harness_echo": assertions["answer_not_a_harness_echo"],
            "explanation": ("Запрос отправлен ровно текстом пользователя; "
                            "список стран и политический вывод харнесс не "
                            "формирует и не подмешивает; ответ не повторяет "
                            "входной материал/вопрос харнесса."),
        },
    }
    return CheckResult("original_production_scenario",
                       CHECK_REQ_MAP["original_production_scenario"], status,
                       summary, details, time.perf_counter() - started,
                       evidence_class=_run_evidence_class(bundle))


_QUESTION_STOPWORDS = {"фактчек", "бот", "реально", "такие", "такой", "которые",
                       "которых", "не", "на", "и", "в", "с", "как", "это"}

#: Падежные окончания для сравнения по основе слова. Это НЕ список стран:
#: основа считается от слова из вопроса/ответа, внешнего словаря нет.
_STEM_SUFFIXES = ("иями", "ями", "ами", "его", "ому", "ему", "ией", "ей",
                  "ой", "ых", "их", "ий", "ии", "ия", "ию", "ие", "ые",
                  "ая", "ое", "ы", "а", "у", "е", "и", "я", "ь", "й", "о")


def _fold(text: str) -> str:
    """Нижний регистр + ё→е (сравнение не зависит от регистра/ё)."""
    return str(text or "").lower().replace("ё", "е")


def _stem(word: str) -> str:
    """Грубая основа слова: отсечение одного падежного окончания.

    Достаточно для сопоставления «Франция/Франции/Францией» без списков
    географических названий и без морфологического словаря.
    """
    value = re.sub(r"[^a-zа-я0-9]", "", _fold(word))
    for suffix in _STEM_SUFFIXES:
        base = value[: len(value) - len(suffix)]
        if value.endswith(suffix) and len(base) >= 4:
            return base
    return value


def _places_mentioned(text: str, places) -> list:
    """Названные в тексте места вопроса — по основе слова (любой падеж)."""
    hay = [_stem(token) for token in _norm_words(text)]
    found = []
    for place in sorted(places or ()):
        stem = _stem(place)
        if len(stem) < 3:
            continue
        if stem in hay or any(token.startswith(stem) and len(stem) >= 5
                              for token in hay):
            found.append(place)
    return found


def _is_fallback_answer(text: str) -> bool:
    """Ответ — шаблон деградации продукта, а не ответ на вопрос."""
    lowered = _fold(text)
    return any(marker in lowered for marker in FALLBACK_TEMPLATE_MARKERS)


def _is_direct_negative_answer(text: str, places=()) -> bool:
    """Честный ОТРИЦАТЕЛЬНЫЙ ответ («влияния не подтверждено») — тоже ответ.

    Шаблон деградации исключён; отрицание должно быть привязано к вопросу:
    названы его места либо явно сказано «по этому вопросу/этим странам».
    """
    if _is_fallback_answer(text):
        return False
    lowered = _fold(text)
    if not any(marker in lowered for marker in NEGATIVE_ANSWER_MARKERS):
        return False
    if _places_mentioned(text, places):
        return True
    return any(hint in lowered for hint in NEGATIVE_QUESTION_HINTS)


def _material_topic_anchors(material: str, limit: int = 2) -> list:
    """Тематические основы материала (начало утверждения), без словарей."""
    head = re.split(r"[.!?;:—–]", _fold(str(material or "")), maxsplit=1)[0]
    stems: list = []
    for token in re.findall(r"[а-яa-z0-9]{5,}", head):
        stem = _stem(token)
        if stem and stem not in stems:
            stems.append(stem)
        if len(stems) >= limit:
            break
    return stems


def _material_anchor_usage(material: str, plan_queries, *,
                           evidence_texts=None,
                           subject_overlap: float | None = None) -> dict:
    """Дошёл ли предметный анкер материала до поиска (план/выдача).

    Это и есть «материал реально использован»: presence в предмете без
    анкера в запросах даёт retrieval без темы (дефект прогона 153116Z).
    """
    anchors = _material_topic_anchors(material)
    queries = [str(item or "") for item in (plan_queries or ())]
    haystack = " ".join(queries)
    if evidence_texts:
        haystack += " " + " ".join(str(item or "") for item in evidence_texts)
    hay = [_stem(token) for token in _norm_words(haystack)]
    hits = [anchor for anchor in anchors if anchor in hay]
    return {
        "anchors": list(anchors),
        "hits": hits,
        "anchor_used": bool(hits),
        "query_chars": sum(len(item) for item in queries),
        "evidence_texts": len(list(evidence_texts or ())),
        "subject_overlap_full": subject_overlap,
    }


def _answer_stage_reached(bundle) -> dict:
    """Выполнилась ли стадия ответа (вердикт + вербализация), не деградация."""
    envelope = getattr(bundle, "envelope", None) or {}
    events = list(getattr(bundle, "events", []) or [])
    trace = list(envelope.get("stage_trace") or [])
    stages: list = []
    for item in trace:
        if isinstance(item, dict):
            name = str(item.get("stage") or "")
        else:
            # Штатный `stage_trace` продукта — строковое представление словаря
            # (`"{'stage': 'verdict', ...}"`), поэтому имя стадии извлекается
            # терпимо и к dict, и к строке.
            match = re.search(r"['\"]stage['\"]\s*:\s*['\"]([^'\"]+)['\"]",
                              str(item or ""))
            name = match.group(1) if match else str(item or "").split(":")[0]
        stages.append(name.strip())
    failed_events = [
        str(event.get("event_name") or "") for event in events
        if str(event.get("outcome") or "") in ("error", "failed")
        or str(event.get("level") or "").upper() in ("ERROR", "WARN")
    ]
    fallback_used = bool(envelope.get("fallback_used"))
    reason = str(envelope.get("reason_code") or "")
    verdict_ok = "verdict" in stages
    verbalize_ok = any(stage.startswith("verbalize") for stage in stages)
    completed = bool(
        not (fallback_used and reason == "temporal_fallback_mode")
        and "temporal_verdict" not in failed_events
        and not ({"temporal_verdict", "temporal_verbalize"}
                 & set(failed_events))
        and (verdict_ok if trace else True)
        and (verbalize_ok if trace else True))
    return {
        "completed": completed,
        "fallback_used": fallback_used,
        "reason_code": reason,
        "stage_trace": [str(item) for item in trace][:12],
        "stages": stages[:12],
        "failed_events": failed_events[:8],
        "this_run_llm_calls": int(((getattr(bundle, "calls", {}) or {})
                                   .get("this_run") or {}).get("llm", 0) or 0),
    }


def _question_places(text: str) -> set:
    """Country-like tokens taken from the question itself (no external list)."""
    found = set()
    raw = str(text or "")
    for match in re.finditer(r"\b([А-ЯЁ][а-яё\-]{3,})\b", raw):
        word = match.group(1)
        if word.lower() in _QUESTION_STOPWORDS:
            continue
        found.add(word)
    for match in re.finditer(r"\b([А-ЯЁ]{2,6})\b", raw):
        word = match.group(1)
        if word.lower() in _QUESTION_STOPWORDS:
            continue
        found.add(word)
    return found


def _place_like_tokens(text: str) -> list:
    out = []
    for match in re.finditer(r"\b([А-ЯЁ][а-яё]{2,}(?:ия|ея|стан|ланд|ика|ы|а))\b",
                             str(text or "")):
        word = match.group(1)
        if word.lower() in {"проверка", "источники", "вывод", "традиция"}:
            continue
        out.append(word)
    return out[:12]


def _mentions_interpretation(text: str) -> bool:
    value = str(text or "").lower()
    return any(marker in value for marker in (
        "интерпрет", "трактов", "понима", "смысл", "неоднознач",
        "зависит от того", "в узком", "в широком"))


def _plain_conclusion(text: str) -> str:
    value = re.sub(r"https?://\S+", "", str(text or ""))
    value = re.sub(r"\s+", " ", value).strip()
    return redact(value, limit=300)


def _norm_words(text: str) -> list:
    value = re.sub(r"https?://\S+", " ", str(text or "").lower())
    return re.findall(r"[а-яёa-z0-9]{3,}", value)


def _answer_not_echo(answer: str, *sources: str) -> bool:
    """True when the delivered answer is not just the harness input repeated.

    Falsifiable by construction: an answer equal (or nearly equal) to any
    harness-authored material/question returns False, so a regression that
    echoes the request instead of producing a researched answer fails the
    check instead of passing an unconditional assertion.
    """
    words = _norm_words(answer)
    if len(words) < 8:
        return False
    answer_set = set(words)
    for source in sources:
        source_words = _norm_words(source)
        if not source_words:
            continue
        source_set = set(source_words)
        overlap = len(answer_set & source_set) / float(len(answer_set))
        if overlap >= 0.85:
            return False
    lowered = str(answer or "").lower()
    if lowered.strip() == str(TRIGGER_TRADITION or "").lower().strip():
        return False
    return True



async def check_production_smoke(runtime: Runtime, ctx: dict) -> CheckResult:
    started = time.perf_counter()
    identity = runtime.identity or {}
    health = runtime.health or {}
    effective = ctx.get("effective") or {}
    bundle = await run_scenario(
        runtime, "production_smoke", target_key="smoke_target",
        trigger_key="smoke_trigger", target_text=MATERIAL_SMOKE,
        trigger_text=TRIGGER_SMOKE)
    ctx["runs"]["production_smoke"] = bundle
    head = (identity.get("git_head") or "").lower()
    manifest_sha = ((identity.get("manifest") or {}).get("deployed_sha") or "").lower()
    deployed = (identity.get("deployed_sha") or "").lower()
    version = (identity.get("manifest") or {}).get("version")
    v2_state = effective.get("pipeline_v2") or {}
    v2_known = bool(v2_state.get("known"))
    identity_checks = {
        "git_head_present": len(head) == 40,
        "manifest_present": bool((identity.get("manifest") or {}).get("present")),
        "manifest_sha_matches_head": bool(head and manifest_sha == head),
        "deployed_sha_matches_head": bool(head and deployed == head),
        "app_version_matches_manifest": bool(
            version and str(version) == str(runtime.app_version)),
        "health_200": bool(health.get("ok")),
        "health_version_matches": bool(
            version and str(health.get("version")) == str(version)),
        # Состояние флага известно только при прочитанном persisted-слое;
        # иначе это заводской дефолт, а не факт deployed-runtime.
        "v2_pipeline_state_known": v2_known,
        "v2_pipeline_effective": bool(v2_state.get("enabled")) if v2_known
        else False,
    }
    run_checks = {}
    if bundle.status == "observed":
        run_checks = {
            "answer_delivered": int((bundle.delivered or {}).get("chars") or 0) > 0,
            "route_recorded": bool(((bundle.claims_event or {})
                                    .get("verdict_route"))),
            "not_timeout_answer": not _looks_like_timeout(
                (bundle.delivered or {}).get("preview")),
        }
    failed_identity = [name for name, ok in identity_checks.items() if not ok]
    failed_run = [name for name, ok in run_checks.items() if not ok]
    if bundle.budget_blocked:
        status = "not_observed"
        summary = ("Identity снят, но smoke-фактчек не запускался: "
                   + (bundle.error or "provider_budget_insufficient"))
    elif bundle.cap_reached:
        status = "not_observed"
        summary = ("Identity снят, но smoke-фактчек прерван лимитом харнесса "
                   "до стадии ответа (не отказ провайдера): "
                   + (bundle.error or "provider_cap_reached"))
    elif bundle.status != "observed":
        status = "not_observed"
        summary = ("Identity снят, но smoke-фактчек не выполнен: "
                   + (bundle.error or "unknown"))
    else:
        status = "observed" if not (failed_identity or failed_run) else "error"
        summary = ("Production smoke: identity/health сходятся, короткий "
                   "фактчек дошёл до ответа." if status == "observed" else
                   "Отклонения smoke: " + ", ".join(failed_identity + failed_run))
    return CheckResult(
        "production_smoke", CHECK_REQ_MAP["production_smoke"], status, summary,
        {
            "identity": identity,
            "health": health,
            "identity_assertions": identity_checks,
            "run_assertions": run_checks,
            "run": bundle.as_dict(),
            **_budget_state(bundle, check_name="production_smoke"),
            "safety": _safety_block(runtime),
            "effective": {
                "pipeline_v2_enabled": effective.get("pipeline_v2_enabled"),
                "pipeline_v2": effective.get("pipeline_v2"),
                "temporal_enabled": effective.get("temporal_factcheck_enabled"),
                "budgets": (effective.get("synthetic_chat") or {}),
            },
        },
        time.perf_counter() - started,
        evidence_class=_run_evidence_class(bundle))


async def _synthetic_history_rows(runtime: Runtime) -> int | None:
    """Сколько сообщений в истории СИНТЕТИЧЕСКОГО чата (temp DB)."""
    try:
        rows = await runtime.db_query(
            "SELECT COUNT(*) AS n FROM smart_messages WHERE chat_id = ?",
            (SYNTH_CHAT_ID,))
        if rows:
            return int(dict(rows[0]).get("n") or 0)
    except Exception:
        return None
    return None


def _formulation_view(bundle: RunBundle | None) -> dict:
    """Структурные оси одного реального прогона (без вывода текста целиком)."""
    if bundle is None:
        return {"present": False}
    delivered = bundle.delivered or {}
    db = bundle.db or {}
    retrieval = bundle.retrieval or {}
    return {
        "present": True,
        "status": bundle.status,
        "error": bundle.error,
        "duration_s": bundle.duration_s,
        "route": (bundle.claims_event or {}).get("verdict_route"),
        "delivered_chars": int(delivered.get("chars") or 0),
        "delivered_preview": redact(str(delivered.get("preview") or ""), 300),
        "fallback_template": _is_fallback_answer(
            str(delivered.get("preview") or "")),
        "timeout_answer": _looks_like_timeout(
            str(delivered.get("preview") or "")),
        "run_row": bool(db.get("run_row")),
        "evidence_rows": db.get("evidence_rows"),
        "evidence_chars": db.get("evidence_chars"),
        "ledger_rows_for_synthetic_chat": db.get("ledger_rows"),
        "queries_attempted": retrieval.get("queries_attempted"),
        "budget_seconds": retrieval.get("budget_seconds"),
        "budget_exhausted": retrieval.get("budget_exhausted"),
        "stop_reason": retrieval.get("stop_reason"),
        "provider_calls_this_run": (bundle.calls or {}).get("this_run"),
    }


async def check_smoke_formulations(runtime: Runtime, ctx: dict) -> CheckResult:
    """SFC-14-03: 2 независимые формулировки + обычная проверка без деградации.

    Все три прогона — реальные (`run_scenario`) на deployed-продукте: обычная
    (baseline `production_smoke`, тот же предмет в прежней формулировке) и две
    независимые формулировки того же предмета. Проверяется не «текст нравится»,
    а структурный результат: verdict/route, evidence rows, доставленный ответ,
    durable run row, отсутствие шаблона деградации и отсутствие записей в
    историю чатов.
    """
    started = time.perf_counter()
    details: dict[str, Any] = {
        "subject": "температура кипения воды против высоты/давления",
        "formulations": {
            "baseline": MATERIAL_SMOKE,
            "formulation_1": MATERIAL_FORMULATION_1,
            "formulation_2": MATERIAL_FORMULATION_2,
        },
        "runs": {},
    }
    runs = ctx.get("runs") or {}
    baseline = runs.get("production_smoke")
    if baseline is None or getattr(baseline, "status", "") != "observed":
        details["baseline_source"] = "run_inside_check"
        baseline = await run_scenario(
            runtime, "production_smoke", target_key="smoke_target",
            trigger_key="smoke_trigger", target_text=MATERIAL_SMOKE,
            trigger_text=TRIGGER_SMOKE, min_calls=7)
        ctx["runs"]["production_smoke"] = baseline
    else:
        details["baseline_source"] = "check_production_smoke"

    history_before = await _synthetic_history_rows(runtime)
    alt_1 = await run_scenario(
        runtime, "smoke_alt_1", target_key="formulation_1_target",
        trigger_key="formulation_1_trigger",
        target_text=MATERIAL_FORMULATION_1,
        trigger_text=TRIGGER_FORMULATION_1, min_calls=7)
    ctx["runs"]["smoke_alt_1"] = alt_1
    alt_2 = await run_scenario(
        runtime, "smoke_alt_2", target_key="formulation_2_target",
        trigger_key="formulation_2_trigger",
        target_text=MATERIAL_FORMULATION_2,
        trigger_text=TRIGGER_FORMULATION_2, min_calls=7)
    ctx["runs"]["smoke_alt_2"] = alt_2
    history_after = await _synthetic_history_rows(runtime)

    views = {
        "baseline": _formulation_view(baseline),
        "formulation_1": _formulation_view(alt_1),
        "formulation_2": _formulation_view(alt_2),
    }
    details["runs"] = views
    details["synthetic_history"] = {
        "rows_before": history_before,
        "rows_after": history_after,
        "new_rows": (None if history_before is None or history_after is None
                     else int(history_after) - int(history_before)),
    }

    def _structurally_ok(view: dict) -> bool:
        return bool(
            view.get("status") == "observed"
            and int(view.get("delivered_chars") or 0) > 0
            and not view.get("fallback_template")
            and not view.get("timeout_answer")
            and view.get("route")
            and view.get("run_row")
            and int(view.get("evidence_rows") or 0) >= 1)

    failed = [name for name, view in views.items()
              if not _structurally_ok(view)]
    details["structurally_ok"] = {name: _structurally_ok(view)
                                  for name, view in views.items()}
    details["failed_runs"] = failed
    # Деградация относительно baseline: новые формулировки не должны терять
    # route/evidence/ответ, которые есть у обычной проверки того же предмета.
    degraded_vs_baseline = [
        name for name in ("formulation_1", "formulation_2")
        if views[name].get("present")
        and not _structurally_ok(views[name])]
    details["degraded_vs_baseline"] = degraded_vs_baseline

    echo_failures = []
    for name, bundle, source, trigger in (
            ("baseline", baseline, MATERIAL_SMOKE, TRIGGER_SMOKE),
            ("formulation_1", alt_1, MATERIAL_FORMULATION_1,
             TRIGGER_FORMULATION_1),
            ("formulation_2", alt_2, MATERIAL_FORMULATION_2,
             TRIGGER_FORMULATION_2)):
        preview = str((bundle.delivered or {}).get("preview") or "") if bundle else ""
        if not _answer_not_echo(preview, source, trigger):
            echo_failures.append(name)
    details["answer_echo_failures"] = echo_failures

    new_rows = details["synthetic_history"]["new_rows"]
    if failed:
        status = ("not_observed"
                  if any(views[name].get("error") for name in failed)
                  and all(views[name].get("error") for name in failed)
                  else "error")
        summary = ("Формулировки SFC-14-03 не дали структурного результата: "
                   + ", ".join(
                       f"{name}={views[name].get('error') or views[name].get('status')}"
                       for name in failed))
    elif new_rows not in (0, None):
        status = "error"
        summary = ("Фактчек записал строки в историю синтетического чата: "
                   f"{new_rows} новых")
    elif echo_failures:
        status = "error"
        summary = "Ответ повторяет вход харнесса: " + ", ".join(echo_failures)
    else:
        status = "observed"
        summary = ("Сквозной фактчек на 2 формулировках одного предмета + "
                   "обычная проверка: route/evidence/ответ у всех трёх, "
                   "история чатов не изменена")
    return CheckResult(
        "smoke_formulations", CHECK_REQ_MAP["smoke_formulations"], status, summary,
        {
            **details,
            "budget": {
                "baseline": _budget_state(baseline),
                "formulation_1": _budget_state(alt_1),
                "formulation_2": _budget_state(alt_2),
            },
            "safety": _safety_block(runtime),
        },
        time.perf_counter() - started,
        evidence_class=("production"
                        if status == "observed"
                        and baseline is not None
                        and all(getattr(b, "transport", "real") == "real"
                                for b in (baseline, alt_1, alt_2))
                        else "unavailable"))


def _safety_block(runtime: Runtime) -> dict:
    """Machine-checkable statement of what the harness did NOT touch."""
    bot_calls = len(getattr(runtime.bot, "calls", []) or [])
    pg = runtime.pg or {}
    pg_available = bool(pg.get("available"))
    return {
        "telegram_bot_class": type(runtime.bot).__name__,
        "telegram_bot_is_stub": isinstance(runtime.bot, StubBot),
        "real_telegram_bot_constructed": not isinstance(runtime.bot, StubBot),
        "outbound_calls_recorded": bot_calls,
        "outbound_delivered_to_telegram": 0,
        "synthetic_chat_id": "SYNTH_CHAT",
        "real_chat_history_written": False,
        "production_pg": {
            "opened": pg_available,
            "mode": str(pg.get("read_mode") or (
                "read_only (services.pg_db pool; transaction(readonly=True))"
                if pg_available else "not_opened")),
            "reason": pg.get("reason"),
            "global_count": pg.get("global_count"),
            "chat_count": pg.get("chat_count"),
        },
        "config_persisted": False,
        "in_memory_overrides_restored": bool(
            runtime.shim_events.get("hot_enter")
            and runtime.shim_events.get("hot_enter")
            == runtime.shim_events.get("hot_exit")
            and runtime.shim_events.get("chat_enter")
            == runtime.shim_events.get("chat_exit")),
        "shim_events": dict(runtime.shim_events),
        "provider_calls_allowed": bool(getattr(runtime.budget, "allow", False)),
        "provider_calls_total": int(getattr(runtime.budget, "total", 0)),
        "provider_call_cap": int(getattr(runtime.budget, "max_calls", 0)),
    }


# ═══════════════════════════════════════════════════════════════════════════
# Self-test / dry-run
# ═══════════════════════════════════════════════════════════════════════════


class _NetworkGuard:
    """Blocks every outbound socket/dns call during the offline self-test.

    The self-test must never depend on the network: if any release-code path
    tries to reach a provider, the attempt fails immediately and loudly
    instead of hanging on an unbounded connect/read.
    """

    def __init__(self) -> None:
        self.armed = False
        self.ever_armed = False
        self.hits: list = []
        self._saved: dict = {}

    def __enter__(self):
        def _make(what: str):
            def _blocked(*args, **kwargs):
                target = None
                if what in ("connect", "connect_ex") and len(args) > 1:
                    target = args[1]
                elif args:
                    target = args[0]
                self.hits.append(f"{what}:{target!r}")
                raise ProviderCallsDisabled(
                    f"network is disabled during --self-test ({what} {target!r})")
            return _blocked

        self._saved = {
            "connect": socket.socket.connect,
            "connect_ex": socket.socket.connect_ex,
            "create_connection": socket.create_connection,
            "getaddrinfo": socket.getaddrinfo,
        }
        socket.socket.connect = _make("connect")
        socket.socket.connect_ex = _make("connect_ex")
        socket.create_connection = _make("create_connection")
        socket.getaddrinfo = _make("getaddrinfo")
        self.armed = True
        self.ever_armed = True
        return self

    def __exit__(self, exc_type, exc, tb):
        for name, value in self._saved.items():
            if name == "connect":
                socket.socket.connect = value
            elif name == "connect_ex":
                socket.socket.connect_ex = value
            elif name == "create_connection":
                socket.create_connection = value
            else:
                socket.getaddrinfo = value
        self.armed = False
        return False


_SELF_TEST_LOCK = threading.Lock()
_SELF_TEST_STATE: dict = {
    "checks": {}, "current": "not_started", "started_at": None,
    "deadline": None, "step_started_at": None,
}


def _self_test_snapshot() -> dict:
    with _SELF_TEST_LOCK:
        return {
            "checks": dict(_SELF_TEST_STATE.get("checks") or {}),
            "current_step": _SELF_TEST_STATE.get("current"),
            "started_at": _SELF_TEST_STATE.get("started_at"),
            "deadline": _SELF_TEST_STATE.get("deadline"),
            "step_started_at": _SELF_TEST_STATE.get("step_started_at"),
        }


def _exit_after_flush(code: int) -> None:
    """Terminate immediately after flushing (no lingering non-daemon threads)."""
    try:
        sys.stdout.flush()
    except Exception:
        pass
    try:
        sys.stderr.flush()
    except Exception:
        pass
    os._exit(int(code))


# ── Assertion predicates (shared by checks, self-test and its negative
#    controls: a broken contract must flip these to False) ───────────────────


def _assert_db_counts(delivered_rows, db: dict | None) -> bool:
    db = db or {}
    if not db.get("run_row") or not db.get("scope_unique"):
        return False
    if delivered_rows is None or db.get("evidence_rows") is None:
        return False
    return int(db["evidence_rows"]) >= 1 and int(db["evidence_rows"]) == int(
        delivered_rows)


def _assert_stop_reasons(states: dict, fsp) -> bool:
    expected = {
        "relevant": fsp.STOP_SUFFICIENT_EVIDENCE,
        "empty": fsp.STOP_NO_PROGRESS,
        "provider_error": fsp.STOP_PROVIDERS_UNAVAILABLE,
        "budget_error": fsp.STOP_TECHNICAL_LIMIT,
    }
    return all(states.get(key) == value for key, value in expected.items())


def _assert_parts(parts, text: str, *, expected: int = 16) -> bool:
    parts = tuple(parts or ())
    if len(parts) != int(expected):
        return False
    joined = " ".join(str(getattr(part, "text", "")) for part in parts)
    return joined.replace(" ", "") == str(text or "").replace(" ", "")


def _assert_candidates(outcome, *, minimum: int = 10) -> bool:
    claims = tuple(getattr(outcome, "claims", ()) or ())
    candidates = sum(int(getattr(claim, "candidates", 0) or 0)
                     for claim in claims)
    return bool(claims) and candidates >= int(minimum)


def _assert_capacity(delivery, *, more_than: int = 8000) -> bool:
    return int(getattr(delivery, "delivered_chars", 0) or 0) > int(more_than)


def _assert_remainder(delivery) -> bool:
    rows = tuple(getattr(delivery, "rows", ()) or ())
    remainder = tuple(getattr(delivery, "remainder_ids", ()) or ())
    total = int(getattr(delivery, "total_rows", 0) or 0)
    payload = ""
    try:
        payload = delivery.payload_block()
    except Exception:
        payload = ""
    if not payload or not rows or not remainder:
        return False
    return len(rows) + len(remainder) == total


async def run_self_test(runtime: Runtime, *,
                        step_timeout: float = SELF_TEST_STEP_TIMEOUT_S,
                        total_timeout: float = SELF_TEST_TOTAL_TIMEOUT_S) -> dict:
    """Local, provider-free, strictly bounded validation of the harness."""
    global _PLANNER
    m = runtime.modules
    _PLANNER = m.fsp
    checks: dict = {}
    values: dict = {}
    started = time.perf_counter()
    deadline = started + float(total_timeout)
    with _SELF_TEST_LOCK:
        _SELF_TEST_STATE.update({
            "checks": checks, "current": "start", "started_at": started,
            "deadline": deadline, "step_started_at": started})

    def _record(name, ok, **extra):
        checks[name] = {"ok": bool(ok), **extra}
        with _SELF_TEST_LOCK:
            _SELF_TEST_STATE["checks"] = dict(checks)

    async def _step(name, fn, *, timeout=None):
        remaining = deadline - time.perf_counter()
        if remaining <= 0.5:
            _record(name, False, skipped_due_to_deadline=True)
            return None
        budget = min(float(timeout or step_timeout), remaining)
        with _SELF_TEST_LOCK:
            _SELF_TEST_STATE["current"] = name
            _SELF_TEST_STATE["step_started_at"] = time.perf_counter()
        t0 = time.perf_counter()
        try:
            ok, extra = await asyncio.wait_for(fn(), timeout=budget)
        except asyncio.TimeoutError:
            _record(name, False, timed_out=True, timeout_s=round(budget, 1))
            return None
        except ProviderCallsDisabled as exc:
            _record(name, False, network_attempted=True,
                    error=redact(str(exc), 200))
            return None
        except Exception as exc:
            _record(name, False,
                    error=f"{type(exc).__name__}: {redact(str(exc), 220)}")
            return None
        extra = dict(extra or {})
        extra.setdefault("duration_s", round(time.perf_counter() - t0, 3))
        _record(name, ok, **extra)
        return extra

    # ── steps ─────────────────────────────────────────────────────────────
    async def _s0_harness_hash():
        digest = _self_sha256()
        ok = bool(re.fullmatch(r"[0-9a-f]{64}", digest or ""))
        return ok, {"sha256": digest, "source": "own file bytes"}

    async def _s1_publication():
        await runtime.prepare_db()
        runtime.smart_cache_into(runtime.db_path)
        pub = await m.fs.resolve_claim_publication(
            runtime.db, SYNTH_CHAT_ID, TG["ordinary_target"],
            base_text=MATERIAL_ORDINARY,
            trigger_tg_message_id=TG["ordinary_trigger"],
            requester_user_id=SYNTH_USER_ID, requester_name=SYNTH_REQUESTER,
            target_source="stored_reply")
        values["publication"] = pub
        text = str(getattr(pub, "text", "") or "")
        ok = (text.strip() == MATERIAL_ORDINARY
              and str(getattr(pub, "target_source", "")) == "stored_reply")
        return ok, {"target_source": getattr(pub, "target_source", None),
                    "text_chars": len(text)}

    async def _s2_subject():
        subject = await m.orch.resolve_check_subject(
            runtime.service, material_text=MATERIAL_ORDINARY, request_text=None,
            material_tg_message_id=TG["ordinary_target"],
            request_tg_message_id=TG["ordinary_trigger"],
            chat_id=SYNTH_CHAT_ID)
        values["subject"] = subject
        return (subject.text == MATERIAL_ORDINARY
                and subject.resolved_by == "material"), {
            "origin": subject.origin, "resolved_by": subject.resolved_by}

    async def _s3_envelope():
        subject = values["subject"]
        envelope, reject = await m.temporal.build_envelope(
            runtime.db,
            m.temporal.InputRef(kind="reply", chat_id=SYNTH_CHAT_ID,
                                target_tg_message_id=TG["ordinary_target"],
                                trigger_tg_message_id=TG["ordinary_trigger"],
                                hint=None, subject=subject),
            default_mode="contextual")
        values["envelope"] = envelope
        return (envelope is not None
                and str(getattr(envelope, "claim_text", "")) == MATERIAL_ORDINARY
                and getattr(envelope, "target_tg_message_id", None)
                == TG["ordinary_target"]), {
            "reject": reject,
            "claim_chars": len(str(getattr(envelope, "claim_text", "") or ""))}

    async def _s4_gate():
        from services import factcheck_suitability as fsg
        subject = values["subject"]
        decision, _context = await fsg.evaluate_with_expansion(
            runtime.db, SYNTH_CHAT_ID, claim_text=MATERIAL_ORDINARY,
            user_hint=None, target_tg_message_id=TG["ordinary_target"],
            trigger_tg_message_id=TG["ordinary_trigger"],
            cache=runtime.cache, explicit_request=True,
            subject_text=subject.text)
        values["decision"] = decision
        return (decision is not None
                and decision.decision == fsg.DECISION_CHECKABLE), {
            "decision": getattr(decision, "decision", None),
            "claim_items": len(getattr(decision, "claim_items", ()) or ())}

    async def _s5_plan():
        subject = values["subject"]
        with runtime.hot_shim(extra={"flags.factcheck_pipeline_v2": True}):
            plan = m.fsp.build_retrieval_plan(
                values["decision"], claim_text=MATERIAL_ORDINARY,
                subject_origin=subject.origin,
                subject_fingerprint=subject.fingerprint,
                subject_anchor_tg_message_id=subject.request_tg_message_id,
                subject_author=subject.request_author,
                subject_request_text=subject.request_part,
                subject_material_text=subject.material_part)
        values["plan"] = plan
        return bool(plan is not None and len(plan.queries) >= 1), {
            "queries": len(plan.queries) if plan else 0,
            "needs_web": bool(plan.needs_web) if plan else None}

    async def _s6_off_plan():
        with runtime.hot_shim(), runtime.chat_shim():
            limits_off = await m.fsp.resolve_factcheck_limits(
                SYNTH_CHAT_ID, budgets_enabled=False,
                budget_source="canary_off", budget_known=True)
        values["limits_off"] = limits_off
        off_plan = _synthetic_plan(queries=6, claims=2)
        off_out = await m.fsp.run_retrieval(
            off_plan, aggregator=_ScriptedAggregator("relevant"),
            limits=limits_off)
        return (off_out.queries_attempted == len(off_plan.queries)
                and off_out.budget_seconds is None
                and off_out.budgets_enabled is False), {
            "attempted": off_out.queries_attempted,
            "planned": len(off_plan.queries),
            "budget_seconds": off_out.budget_seconds,
            "budgets_enabled": off_out.budgets_enabled}

    async def _s7_stop_reasons():
        states = {}
        for mode in ("relevant", "empty", "provider_error", "budget_error"):
            out = await m.fsp.run_retrieval(
                _synthetic_plan(queries=2, claims=1),
                aggregator=_ScriptedAggregator(mode),
                limits=values["limits_off"])
            states[mode] = out.stop_reason
        values["stop_states"] = states
        return _assert_stop_reasons(states, m.fsp), {"states": states}

    async def _s8_evidence_packing():
        refs = _synthetic_refs(count=4, chars_each=4000)
        retrieval = SimpleNamespace(evidence_map=SimpleNamespace(refs=refs),
                                    claims=())
        big = m.fs._evidence_delivery(
            retrieval,
            route=m.fs.RouteCapacity("primary", "canary", "", 1_000_000,
                                     "canary", 200_000, 8192),
            fallback_results="", refs_only=True)
        small = m.fs._evidence_delivery(
            retrieval,
            route=m.fs.RouteCapacity("primary", "canary", "", 8_000, "canary",
                                     1_200, 1024),
            fallback_results="", refs_only=True)
        values["delivery_big"] = big
        values["delivery_small"] = small
        ok = (_assert_capacity(big) and _assert_remainder(small)
              and int(big.total_chars or 0) >= 16000
              and int(big.delivered_chars or 0) == int(big.total_chars or 0))
        return ok, {"big_chars": big.delivered_chars,
                    "small_remainder": len(small.remainder_ids),
                    "small_truncated": len(small.truncated_ids),
                    "payload_block": bool(small.payload_block())}

    async def _s9_parts():
        parts_text = " ".join(f"Проверяемое утверждение {i} о числе {100 + i}."
                              for i in range(1, 17))
        parts = m.temporal.decompose_claim(SimpleNamespace(
            claim_text=parts_text, original_published_at=None,
            claim_period_from=None, claim_period_to=None,
            claim_period_precision=None))
        values["parts_text"] = parts_text
        values["parts"] = parts
        return _assert_parts(parts, parts_text), {
            "parts": len(parts),
            "text_preserved": " ".join(
                str(getattr(part, "text", "")) for part in parts).replace(
                    " ", "") == parts_text.replace(" ", "")}

    async def _s10_results_and_portions():
        many = await m.fsp.run_retrieval(
            _synthetic_plan(queries=1, claims=1),
            aggregator=_ScriptedAggregator("many", blocks=10),
            limits=values["limits_off"])
        portions = m.fsp._text_portions("x" * 260_000, 100_000)
        values["many_outcome"] = many
        ok = (_assert_candidates(many)
              and "".join(portions) == "x" * 260_000 and len(portions) == 3)
        return ok, {
            "candidates": sum(int(getattr(c, "candidates", 0) or 0)
                              for c in (many.claims or ())),
            "portions": len(portions)}

    async def _s11_redaction():
        sample = redact("key=sk-abcdefghijklmnop "
                        "token=123456:AAAABBBBCCCCDDDDEEEEFFFFGGGGHHHH")
        ok = ("sk-abcdefghij" not in sample and "123456:AAAA" not in sample
              and "[redacted]" in sample)
        return ok, {"sample": sample}

    async def _s12_pipeline_plumbing():
        plumbing = await _self_test_pipeline(runtime)
        values["self_test_pipeline"] = plumbing
        return bool(plumbing.get("ok", False)), {
            key: value for key, value in plumbing.items() if key != "ok"}

    async def _s13_factory_values():
        with runtime.hot_shim(extra={key: None for key in (
                "limits.factcheck_retrieval_seconds",
                "limits.factcheck_retrieval_seconds_max",
                "limits.factcheck_refine_calls",
                "limits.factcheck_max_queries_total",
                "limits.factcheck_search_text_chars",
                "limits.factcheck_page_size",
                "limits.factcheck_claim_portion")}), runtime.chat_shim(roots={}):
            factory_limits = await m.fsp.resolve_factcheck_limits(
                SYNTH_CHAT_ID, budgets_enabled=True, budget_source="default")
        meta = factory_limits.as_meta()
        return all(_num(meta.get(key)) == _num(value)
                   for key, value in FACTORY_BUDGETS_ON.items()), {
            "resolved": {key: meta.get(key) for key in FACTORY_BUDGETS_ON}}

    async def _s14_assertion_sensitivity():
        results = {}
        good_states = dict(values.get("stop_states") or {})
        broken_states = dict(good_states)
        broken_states["empty"] = m.fsp.STOP_SUFFICIENT_EVIDENCE
        results["stop_reasons_positive"] = _assert_stop_reasons(
            good_states, m.fsp)
        results["stop_reasons_negative"] = not _assert_stop_reasons(
            broken_states, m.fsp)

        parts16 = values.get("parts")
        text16 = values.get("parts_text") or ""
        text8 = " ".join(f"Проверяемое утверждение {i} о числе {100 + i}."
                         for i in range(1, 9))
        parts8 = m.temporal.decompose_claim(SimpleNamespace(
            claim_text=text8, original_published_at=None,
            claim_period_from=None, claim_period_to=None,
            claim_period_precision=None))
        results["parts_positive"] = _assert_parts(parts16, text16)
        results["parts_negative"] = (not _assert_parts(parts8, text16)
                                     and not _assert_parts(parts16, text8))

        many10 = values.get("many_outcome")
        two = await m.fsp.run_retrieval(
            _synthetic_plan(queries=1, claims=1),
            aggregator=_ScriptedAggregator("many", blocks=2),
            limits=values.get("limits_off"))
        results["candidates_positive"] = _assert_candidates(many10)
        results["candidates_negative"] = not _assert_candidates(two)

        refs = _synthetic_refs(count=4, chars_each=4000)
        retrieval = SimpleNamespace(evidence_map=SimpleNamespace(refs=refs),
                                    claims=())
        capped = m.fs._evidence_delivery(
            retrieval,
            route=m.fs.RouteCapacity("primary", "canary", "", 8_000, "canary",
                                     8_000, 1024),
            fallback_results="", refs_only=True)
        results["capacity_positive"] = _assert_capacity(
            values.get("delivery_big"))
        results["capacity_negative"] = not _assert_capacity(capped)
        results["remainder_negative"] = not _assert_remainder(
            values.get("delivery_big"))

        good_db = {"run_row": True, "scope_unique": True, "evidence_rows": 2}
        wrong_count = {"run_row": True, "scope_unique": True,
                       "evidence_rows": 3}
        duplicated = {"run_row": True, "scope_unique": False,
                      "evidence_rows": 2}
        results["db_counts_positive"] = _assert_db_counts(2, good_db)
        results["db_counts_negative"] = (
            not _assert_db_counts(2, wrong_count)
            and not _assert_db_counts(2, duplicated)
            and not _assert_db_counts(None, good_db))

        answer = ("По доступным источникам практика сохраняется в части "
                  "регионов, однако влияние США и европейских держав "
                  "различается: вывод зависит от страны и периода.")
        results["answer_echo_positive"] = _answer_not_echo(
            answer, MATERIAL_TRADITION, TRIGGER_TRADITION)
        results["answer_echo_negative"] = not _answer_not_echo(
            MATERIAL_TRADITION, MATERIAL_TRADITION, TRIGGER_TRADITION)
        return all(results.values()), {"negative_controls": results}

    async def _s16_pg_state_semantics():
        """Preflight-семантика: нет PG → `unavailable`, а не «флаг выключен».

        Positive + negative control: при прочитанном PG и значении false
        причина обязана быть именно `pipeline_v2_disabled_effective`.
        """
        saved_pg = runtime.pg
        saved_budget = runtime.budget
        observed: dict = {}
        try:
            runtime.budget = CallBudget(True, 10 ** 6)
            runtime.pg = {
                "available": False,
                "reason": ("pg read failed: connect() got an unexpected "
                           "keyword argument 'init'"),
                "read_mode": "not_opened",
            }
            with runtime.hot_shim(), runtime.chat_shim():
                failed = await run_scenario(
                    runtime, "self_test_pg_unavailable",
                    target_key="ordinary_target",
                    trigger_key="ordinary_trigger",
                    target_text=MATERIAL_ORDINARY,
                    trigger_text=TRIGGER_ORDINARY, transport="stub")
                failed_state = effective_pipeline_state(runtime)
            observed["pg_unavailable"] = {
                "status": failed.status, "error": failed.error,
                "effective_state": failed_state}
            runtime.pg = {
                "available": True, "global_count": 0, "chat_count": 0,
                "global_values": {}, "chat_roots": {},
                "read_mode": "self_test_synthetic", "reason": None,
            }
            with runtime.hot_shim(
                    extra={"flags.factcheck_pipeline_v2": False}), \
                    runtime.chat_shim():
                disabled = await run_scenario(
                    runtime, "self_test_v2_off",
                    target_key="ordinary_target",
                    trigger_key="ordinary_trigger",
                    target_text=MATERIAL_ORDINARY,
                    trigger_text=TRIGGER_ORDINARY, transport="stub")
                disabled_state = effective_pipeline_state(runtime)
            observed["pg_known_flag_off"] = {
                "status": disabled.status, "error": disabled.error,
                "effective_state": disabled_state}
        finally:
            runtime.pg = saved_pg
            runtime.budget = saved_budget

        unavailable = observed["pg_unavailable"]
        disabled = observed["pg_known_flag_off"]
        unavailable_error = str(unavailable.get("error") or "")
        disabled_error = str(disabled.get("error") or "")
        ok = (
            unavailable["status"] == "not_observed"
            and unavailable_error.startswith("effective_state_unavailable")
            and "unexpected keyword argument 'init'" in unavailable_error
            and "pipeline_v2_disabled_effective" not in unavailable_error
            and (unavailable.get("effective_state") or {}).get("known") is False
            and disabled["status"] == "not_observed"
            and "pipeline_v2_disabled_effective" in disabled_error
            and "effective_state_unavailable" not in disabled_error
            and (disabled.get("effective_state") or {}).get("known") is True
            and (disabled.get("effective_state") or {}).get("enabled") is False)
        return ok, {"observed": observed}

    async def _s17_pg_read_wiring():
        """PG-чтение использует deployed `PgDatabase`, только SELECT, read-only.

        Без сети/БД: подменяем класс пула и проверяем ФАКТ вызовов (readonly
        transaction + отсутствие не-SELECT SQL). Это структурная проверка
        проводки, а не production-доказательство.
        """
        from services import pg_db as _pgdb

        calls: dict = {"sql": [], "readonly": [], "closed": False}

        class _FakeTransaction:
            def __init__(self, conn, readonly):
                self.conn = conn
                self.readonly = readonly

            async def __aenter__(self):
                calls["readonly"].append(bool(self.readonly))
                return self.conn

            async def __aexit__(self, *exc_info):
                return False

        class _FakeConn:
            async def fetch(self, sql, *params):
                calls["sql"].append(" ".join(str(sql).split()))
                if "bot_settings" in sql:
                    return [{"key": "flags.factcheck_pipeline_v2",
                             "value": True, "category": "flags",
                             "updated_at": None}]
                if "chat_profiles" in sql:
                    return [{"chat_id": 424242,
                             "chat_params": {"overrides": {"a": 1}},
                             "updated_at": None}]
                return []

            def transaction(self, *, readonly=False):
                return _FakeTransaction(self, readonly)

        class _FakePool:
            def acquire(self):
                class _Ctx:
                    async def __aenter__(self_inner):
                        return _FakeConn()

                    async def __aexit__(self_inner, *exc_info):
                        return False

                return _Ctx()

            async def close(self):
                calls["closed"] = True

        class _FakePgDatabase:
            def __init__(self, dsn=None):
                self.dsn = dsn
                self.pool = None

            async def connect(self):
                self.pool = _FakePool()

            async def close(self):
                calls["closed"] = True
                self.pool = None

        saved = _pgdb.PgDatabase
        saved_pg = runtime.pg
        saved_dsn = os.environ.get("POSTGRES_DSN")
        os.environ["POSTGRES_DSN"] = "postgresql://canary@fake/db"
        _pgdb.PgDatabase = _FakePgDatabase
        observed: dict = {"calls": calls}
        try:
            runtime.pg = None
            await runtime.read_pg_snapshot()
            observed["pg"] = {
                "available": (runtime.pg or {}).get("available"),
                "global_count": (runtime.pg or {}).get("global_count"),
                "chat_count": (runtime.pg or {}).get("chat_count"),
                "read_mode": (runtime.pg or {}).get("read_mode"),
                "reason": (runtime.pg or {}).get("reason"),
            }
            observed["global_values"] = dict(
                (runtime.pg or {}).get("global_values") or {})
            observed["chat_roots"] = {
                str(k): v for k, v in
                ((runtime.pg or {}).get("chat_roots") or {}).items()}
            # Значение флага читается из установленного hot-слоя: проверяем,
            # что снимок PG действительно доезжает до effective-состояния.
            with runtime.hot_shim(), runtime.chat_shim():
                observed["state"] = effective_pipeline_state(runtime)
        finally:
            _pgdb.PgDatabase = saved
            runtime.pg = saved_pg
            if saved_dsn is None:
                os.environ.pop("POSTGRES_DSN", None)
            else:
                os.environ["POSTGRES_DSN"] = saved_dsn

        sql = calls["sql"]
        ok = (
            observed["pg"]["available"] is True
            and observed["pg"]["global_count"] == 1
            and observed["pg"]["chat_count"] == 1
            and "PgDatabase" in str(observed["pg"]["read_mode"])
            and calls["readonly"] and all(calls["readonly"])
            and len(sql) == 2
            and all(statement.lstrip().upper().startswith("SELECT")
                    for statement in sql)
            and observed["global_values"].get(
                "flags.factcheck_pipeline_v2") is True
            and "424242" in observed["chat_roots"]
            and (observed["state"] or {}).get("known") is True
            and (observed["state"] or {}).get("enabled") is True)
        return ok, observed

    async def _s18_expected_sha_preflight():
        """`--expect-harness-sha256`: mismatch → exit 2 ДО проверок/сети.

        Поведенческая часть — реальный дочерний процесс с чужим sha. Он
        завершается в `_main` до `load_modules()`, поэтому ни сети, ни БД,
        ни provider-вызовов не происходит; JSON (если запрошен) не содержит
        ни одной проверки.
        """
        import shutil as _shutil
        import subprocess as _subprocess
        import tempfile as _tempfile

        actual = _self_sha256()
        observed: dict = {
            "match": _expected_sha_preflight(actual, actual),
            "mismatch": _expected_sha_preflight("0" * 64, actual),
            "malformed": _expected_sha_preflight("not-a-sha", actual),
            "absent": _expected_sha_preflight("", actual),
        }
        workdir = _tempfile.mkdtemp(prefix="fc-sha-preflight-")
        mismatch_json = os.path.join(workdir, "mismatch.json")
        child_env = dict(os.environ)
        child_env["ADMINBOT_SKIP_DOTENV"] = "1"
        child_env["POSTGRES_DSN"] = ""
        try:
            child = _subprocess.run(
                [sys.executable, str(Path(__file__).resolve()),
                 "--repo-root", str(runtime.repo_root),
                 "--expect-harness-sha256", "0" * 64,
                 "--json-out", mismatch_json],
                capture_output=True, text=True, timeout=120, env=child_env)
            observed["process"] = {
                "exit": int(child.returncode),
                "stdout": redact((child.stdout or "").strip(), 200),
                "stderr": redact((child.stderr or "").strip(), 200),
            }
            payload: dict = {}
            if os.path.isfile(mismatch_json):
                try:
                    payload = json.loads(Path(mismatch_json).read_text(
                        encoding="utf-8"))
                except Exception:
                    payload = {}
            observed["payload"] = {
                "checks": len(payload.get("checks") or []),
                "harness_sha256": payload.get("harness_sha256"),
                "expected_harness_sha256": payload.get(
                    "expected_harness_sha256"),
                "preflight_reason": (payload.get("preflight_failed")
                                     or {}).get("reason"),
            }
        finally:
            _shutil.rmtree(workdir, ignore_errors=True)

        observed["payload"]["observed_sha_matches_file"] = (
            observed["payload"].get("harness_sha256") == actual)
        observed["payload"]["expected_sha_echoed"] = (
            observed["payload"].get("expected_harness_sha256") == "0" * 64)
        ok = (
            observed["match"]["ok"] is True
            and observed["match"]["requested"] is True
            and observed["mismatch"]["ok"] is False
            and observed["mismatch"]["reason"] == "harness_sha256_mismatch"
            and observed["malformed"]["ok"] is False
            and observed["absent"]["ok"] is True
            and observed["absent"]["requested"] is False
            and observed["process"]["exit"] == 2
            and "PREFLIGHT FAILED" in observed["process"]["stderr"]
            and observed["payload"]["checks"] == 0
            and observed["payload"]["preflight_reason"]
            == "harness_sha256_mismatch"
            and observed["payload"]["observed_sha_matches_file"]
            and observed["payload"]["expected_sha_echoed"])
        return ok, observed

    async def _s19_provider_cap_semantics():
        """Исчерпанный лимит — состояние измерения, а не семантический вердикт.

        (a) тот же пайплайн с бюджетом 3 обязан дать `provider_cap_reached`,
        (b) чистый бюджет обязан дойти до стадии ответа,
        (c) проверки `original_production_scenario`/`production_smoke` на
        cap-бандле обязаны вернуть `not_observed` + явный флаг (не `error`),
        (d) при нехватке остатка прогон вообще не стартует
        (`provider_budget_insufficient`).
        """
        import sys as _sys

        module = _sys.modules[__name__]
        capped = await _self_test_pipeline(runtime, budget_max=3)
        clean = values.get("self_test_pipeline") or {}
        observed: dict = {
            "capped": {k: capped.get(k) for k in (
                "status", "error", "cap_reached", "cap_denied_calls",
                "budget_blocked", "delivered_chars", "answer_stage")},
            "clean": {k: clean.get(k) for k in (
                "status", "cap_reached", "answer_stage")},
        }

        def _fake_bundle(*, cap: bool, blocked: bool) -> RunBundle:
            bundle = _empty_bundle(
                "original_production_scenario")
            bundle.status = "not_observed"
            bundle.error = ("provider_cap_reached (harness measurement "
                            "budget exhausted: denied_charges=1)" if cap else
                            "provider_budget_insufficient (needs ~17 calls, "
                            "4 left of cap 20)")
            bundle.cap_reached = cap
            bundle.budget_blocked = blocked
            bundle.cap_denied_calls = 1 if cap else 0
            bundle.cap_kinds = ["llm"] if cap else []
            bundle.calls = {"max_calls": 20, "total": 20,
                            "this_run": {"llm": 1, "search": 0, "fetch": 0}}
            return bundle

        async def _run_check(func, bundle, ctx_extra=None):
            saved = module.run_scenario

            async def _fake_run(*args, **kwargs):
                return bundle

            module.run_scenario = _fake_run
            try:
                return await func(runtime, ctx_extra if ctx_extra is not None
                                  else {"runs": {}})
            finally:
                module.run_scenario = saved

        cap_result = await _run_check(
            check_original_scenario, _fake_bundle(cap=True, blocked=False))
        blocked_result = await _run_check(
            check_original_scenario, _fake_bundle(cap=False, blocked=True))
        smoke_cap = await _run_check(
            check_production_smoke, _fake_bundle(cap=True, blocked=False),
            {"runs": {}, "effective": {}})
        observed["check_cap"] = {
            "status": cap_result.status,
            "evidence_class": cap_result.evidence_class,
            "provider_cap_reached": (cap_result.details or {}).get(
                "provider_cap_reached"),
            "summary": redact(cap_result.summary, 200),
        }
        observed["check_budget_blocked"] = {
            "status": blocked_result.status,
            "provider_budget_insufficient": (blocked_result.details or {}).get(
                "provider_budget_insufficient"),
            "provider_cap_reached": (blocked_result.details or {}).get(
                "provider_cap_reached"),
        }
        observed["smoke_cap"] = {
            "status": smoke_cap.status,
            "provider_cap_reached": (smoke_cap.details or {}).get(
                "provider_cap_reached"),
            "summary": redact(smoke_cap.summary, 200),
        }
        ok = (
            capped.get("status") == "not_observed"
            and capped.get("cap_reached") is True
            and int(capped.get("cap_denied_calls") or 0) >= 1
            and str(capped.get("error") or "").startswith("provider_cap_reached")
            and "NOT a product verdict" in str(capped.get("error") or "")
            and clean.get("status") == "observed"
            and clean.get("cap_reached") is False
            and bool((clean.get("answer_stage") or {}).get("completed"))
            and cap_result.status == "not_observed"
            and cap_result.evidence_class == "unavailable"
            and (cap_result.details or {}).get("provider_cap_reached") is True
            and "лимитом" in cap_result.summary
            and blocked_result.status == "not_observed"
            and (blocked_result.details or {}).get(
                "provider_budget_insufficient") is True
            and (blocked_result.details or {}).get(
                "provider_cap_reached") is False
            and smoke_cap.status == "not_observed"
            and (smoke_cap.details or {}).get("provider_cap_reached") is True
            and "не отказ провайдера" in smoke_cap.summary)
        return ok, observed

    async def _s20_answer_measurement_predicates():
        """Страны в любом падеже, честный отрицательный ответ, анкер материала."""
        places = _question_places(TRIGGER_TRADITION)
        stems = {
            "Франция": _stem("Франция"),
            "Франции": _stem("Франции"),
            "Великобритания": _stem("Великобритания"),
            "Великобритании": _stem("Великобритании"),
            "Германия": _stem("Германия"),
            "Германии": _stem("Германии"),
            "США": _stem("США"),
        }
        nominative = _places_mentioned(
            "Франция и Великобритания не влияли на традицию", places)
        genitive = _places_mentioned(
            "по Франции и Великобритании данных нет", places)
        instrumental = _places_mentioned(
            "влияние Францией и Германией не подтверждено", places)
        unrelated = _places_mentioned("Китай и Бразилия — другие страны", places)
        template = ("Недостаточно данных для полной проверки утверждения. "
                    "Источники: 1. example.ru — пересказ")
        honest_negative = ("По этим странам данных нет: влияние Франции и "
                           "Великобритании не подтверждено источниками.")
        honest_negative_by_place = ("Влияние Германии на сохранение традиции "
                                    "не подтверждено найденными источниками.")
        defect_queries = [
            "Распространено она распространена во многих странах африки "
            "ближнего востока",
            "Франция Великобритания Германия реально страны этой традицией "
            "которые не влияли",
        ]
        fixed_queries = ["женское обрезание Франция Великобритания влияние"]
        weak_queries = ["страны африки традиция"]
        defect_usage = _material_anchor_usage(
            MATERIAL_TRADITION, defect_queries, subject_overlap=0.833)
        fixed_usage = _material_anchor_usage(
            MATERIAL_TRADITION, fixed_queries, subject_overlap=0.833)
        weak_usage = _material_anchor_usage(
            MATERIAL_TRADITION, weak_queries, subject_overlap=0.833)
        observed = {
            "places": sorted(places),
            "stems": stems,
            "nominative": nominative,
            "genitive": genitive,
            "instrumental": instrumental,
            "unrelated": unrelated,
            "template_is_fallback": _is_fallback_answer(template),
            "template_is_direct_negative": _is_direct_negative_answer(
                template, places),
            "honest_negative": _is_direct_negative_answer(
                honest_negative, places),
            "honest_negative_by_place": _is_direct_negative_answer(
                honest_negative_by_place, places),
            "material_anchor_defect": defect_usage,
            "material_anchor_fixed": fixed_usage,
            "material_anchor_weak_presence": weak_usage,
        }
        ok = (
            len(places) >= 4
            and stems.get("Франция") == stems.get("Франции") == "франц"
            and stems.get("Великобритания") == stems.get("Великобритании")
            and len(nominative) == 2
            and len(genitive) == 2
            and len(instrumental) == 2
            and not unrelated
            and _is_fallback_answer(template) is True
            and _is_direct_negative_answer(template, places) is False
            and _is_direct_negative_answer(honest_negative, places) is True
            and _is_direct_negative_answer(
                honest_negative_by_place, places) is True
            and defect_usage["anchor_used"] is False
            and fixed_usage["anchor_used"] is True
            and weak_usage["anchor_used"] is False
            and bool(_material_topic_anchors(MATERIAL_TRADITION)))
        return ok, observed

    async def _s21_original_scenario_predicates_flip():
        """153116Z-подобный бандл → error; исправленный бандл → observed.

        Доказывает, что усиленные предикаты (`material_kept`,
        `answer_stage_completed`, `direct_answer_on_question`) действительно
        различают «нет стадии ответа/нет анкера» и честный ответ.
        """
        import sys as _sys

        module = _sys.modules[__name__]
        trace_ok = [
            "{'stage': 'temporal_search', 'outcome': 'success'}",
            "{'stage': 'verdict', 'outcome': 'success'}",
            "{'stage': 'verbalize', 'outcome': 'success'}",
        ]
        trace_fallback = [
            "{'stage': 'temporal_search', 'outcome': 'success'}",
            "{'stage': 'verdict', 'outcome': 'success', "
            "'reason': 'temporal_fallback_mode'}",
            "{'stage': 'verbalize', 'outcome': 'skipped', "
            "'reason': 'temporal_fallback_mode'}",
        ]
        defect_queries = [
            "Распространено она распространена во многих странах африки "
            "ближнего востока",
            "Франция Великобритания Германия реально страны этой традицией "
            "которые не влияли",
        ]
        fixed_queries = [
            "женское обрезание Франция Великобритания Германия традицией "
            "влияние",
        ]
        fallback_preview = (
            "Недостаточно данных для полной проверки утверждения. Источники: "
            "1. edinstvo-news.ru — пересказ 2. cbinsights.com/company/manybot "
            "— пересказ")
        fixed_preview = (
            "По найденным источникам влияние Франции и Великобритании на эту "
            "практику не подтверждено: данные по странам расходятся.\n"
            "Источники: 1. example.org/article — исследование")

        def _bundle(*, queries, preview, fallback, trace, reason):
            bundle = _empty_bundle("original_production_scenario")
            bundle.status = "observed"
            bundle.outcome = "verdict"
            bundle.correlation_id = "corr-selftest"
            bundle.subject = {
                "material_chars": len(MATERIAL_TRADITION),
                "text_overlaps_material": 0.833,
                "has_request_part": True,
                "request_part_chars": len(TRIGGER_TRADITION),
            }
            bundle.plan = {"queries": len(queries), "query_texts": queries,
                           "query_previews": queries}
            bundle.retrieval = {
                "attempted_queries": queries, "refs": 3, "opened": 0,
                "evidence_chars": 1200, "stop_reason": "sufficient_evidence",
                "provider_failures": 0,
            }
            bundle.envelope = {
                "material_chars": len(MATERIAL_TRADITION),
                "request_chars": len(TRIGGER_TRADITION),
                "fallback_used": fallback, "reason_code": reason,
                "stage_trace": trace, "evidence_rows_delivered": 3,
                "inference_gap": not fallback,
            }
            bundle.delivered = {"preview": preview, "chars": len(preview)}
            bundle.calls = {"this_run": {"llm": 3 if not fallback else 1}}
            bundle.events = ([{"event_name": "temporal_verdict",
                               "outcome": "error", "level": "WARN"}]
                             if fallback else [])
            return bundle

        async def _run(bundle):
            saved = module.run_scenario

            async def _fake_run(*args, **kwargs):
                return bundle

            module.run_scenario = _fake_run
            try:
                return await check_original_scenario(runtime, {"runs": {}})
            finally:
                module.run_scenario = saved

        defect = await _run(_bundle(
            queries=defect_queries, preview=fallback_preview, fallback=True,
            trace=trace_fallback, reason="temporal_fallback_mode"))
        fixed = await _run(_bundle(
            queries=fixed_queries, preview=fixed_preview, fallback=False,
            trace=trace_ok, reason="insufficient_evidence"))
        defect_failed = [name for name, ok in
                         ((defect.details or {}).get("assertions") or {}).items()
                         if not ok]
        fixed_assertions = (fixed.details or {}).get("assertions") or {}
        observed = {
            "defect": {"status": defect.status, "failed": defect_failed},
            "fixed": {"status": fixed.status,
                      "assertions": fixed_assertions,
                      "anchor": ((fixed.details or {}).get("bundle") or {}).get(
                          "material_anchor_usage")},
        }
        ok = (
            defect.status == "error"
            and "material_kept" in defect_failed
            and "answer_stage_completed" in defect_failed
            and "direct_answer_on_question" in defect_failed
            and fixed.status == "observed"
            and all(fixed_assertions.values()))
        return ok, observed

    guard = _NetworkGuard()
    # Offline self-test никогда не читает PG. Чтобы plumbing-шаги (S12/S16)
    # исполнялись с ЯВНО объявленным источником effective-состояния, подставляем
    # синтетический read-only снимок; настоящий PG-слой здесь не открывается.
    saved_pg = runtime.pg
    runtime.pg = {
        "available": True, "global_count": 0, "chat_count": 0,
        "global_values": {}, "chat_roots": {},
        "read_mode": "self_test_synthetic (offline self-test: PG not opened)",
        "reason": None, "source": "self_test_synthetic",
    }
    try:
        with guard:
            try:
                await _step("S0_harness_sha256", _s0_harness_hash)
                await _step("S1_publication_target", _s1_publication)
                await _step("S2_material_subject", _s2_subject)
                await _step("S3_envelope", _s3_envelope)
                await _step("S4_gate", _s4_gate)
                await _step("S5_plan", _s5_plan)
                await _step("S6_off_full_plan", _s6_off_plan)
                await _step("S7_stop_reasons", _s7_stop_reasons)
                await _step("S8_evidence_packing", _s8_evidence_packing)
                await _step("S9_parts", _s9_parts)
                await _step("S10_results_and_portions",
                            _s10_results_and_portions)
                await _step("S11_redaction", _s11_redaction)
                await _step("S12_pipeline_plumbing", _s12_pipeline_plumbing,
                            timeout=max(step_timeout, 30.0))
                await _step("S13_factory_values", _s13_factory_values)
                await _step("S14_assertion_sensitivity",
                            _s14_assertion_sensitivity)
                await _step("S16_pg_state_semantics",
                            _s16_pg_state_semantics,
                            timeout=max(step_timeout, 20.0))
                await _step("S17_pg_read_wiring", _s17_pg_read_wiring)
                await _step("S18_expected_sha_preflight",
                            _s18_expected_sha_preflight,
                            timeout=max(step_timeout, 60.0))
                await _step("S19_provider_cap_semantics",
                            _s19_provider_cap_semantics,
                            timeout=max(step_timeout, 45.0))
                await _step("S20_answer_measurement_predicates",
                            _s20_answer_measurement_predicates)
                await _step("S21_original_scenario_predicates_flip",
                            _s21_original_scenario_predicates_flip)
            finally:
                try:
                    await asyncio.wait_for(runtime.close_db(), timeout=10.0)
                except Exception:
                    pass
    finally:
        runtime.pg = saved_pg

    network = {"guard_armed": bool(guard.ever_armed),
               "attempts": list(guard.hits)[:5]}
    _record("S15_no_network_attempts",
            bool(guard.ever_armed) and not guard.hits, **network)
    passed = bool(checks) and all(item["ok"] for item in checks.values())
    return {
        "passed": passed,
        "checks": checks,
        "network_guard": network,
        "pg_snapshot_mode": "self_test_synthetic (PG not opened offline)",
        "duration_s": round(time.perf_counter() - started, 3),
        "bounds": {"step_timeout_s": float(step_timeout),
                   "total_timeout_s": float(total_timeout)},
    }


class _StubCanaryLLM:
    """Canned-response LLM double for the local plumbing self-test only."""

    def __init__(self) -> None:
        self.calls = 0

    async def generate(self, messages, **kwargs):
        self.calls += 1
        step = str(kwargs.get("step") or "")
        if step == "temporal_verdict":
            return json.dumps({
                "factual_verdict": "mixed",
                "temporal_status": "current",
                "evaluated_period": {},
                "parts": [],
                "evidence_refs": ["ev-1"],
                "reason": "insufficient_evidence",
                "inference_gap": "",
                "counterpoint": "",
            }, ensure_ascii=False)
        if step == "temporal_validator":
            return json.dumps({"agree": True}, ensure_ascii=False)
        return ("По доступным источникам утверждение подтверждается частично: "
                "часть сведений совпадает, часть требует уточнения.")


async def _self_test_pipeline(runtime: Runtime,
                              *, budget_max: int = 10 ** 6) -> dict:
    """Drive the real ``run_factcheck`` once with a stub transport.

    This proves the harness plumbing (synthetic DB messages → publication →
    envelope → plan → retrieval → verdict → delivery → durable rows → events)
    without any network call. It is a *plumbing* check, never evidence for the
    acceptance rows. ``budget_max`` lets the self-test run the same pipeline
    with a deliberately exhausted budget to prove the cap is reported as a
    measurement state, not as a semantic failure.
    """
    m = runtime.modules
    saved_llm, saved_service, saved_budget = (
        runtime.llm, runtime.service, runtime.budget)
    saved_aggregator = runtime.aggregator
    stub_llm = _StubCanaryLLM()
    stub_aggregator = _ScriptedAggregator("echo")
    runtime.llm = stub_llm
    runtime.aggregator = stub_aggregator
    runtime.service = m.fs.FactCheckService(stub_aggregator, stub_llm)
    runtime.budget = CallBudget(True, int(budget_max))
    saved_fetch = m.safe_fetch.SafeFetcher.fetch_text

    async def _stub_fetch(safe_self, url, *args, **kwargs):
        return ("<html><body><p>Canary page for " + str(url)
                + " reports corroborating details about the checked claim.</p>"
                  "</body></html>")

    m.safe_fetch.SafeFetcher.fetch_text = _stub_fetch
    result = {"ok": False}
    try:
        runtime.install_seams()
        with runtime.hot_shim(extra={"flags.factcheck_pipeline_v2": True}):
            bundle = await run_scenario(
                runtime, "self_test_pipeline",
                target_key="ordinary_target",
                trigger_key="ordinary_trigger",
                target_text=MATERIAL_ORDINARY, trigger_text=TRIGGER_ORDINARY,
                transport="stub")
        result.update({
            "status": bundle.status,
            "error": bundle.error,
            "outcome": bundle.outcome,
            "cap_reached": bool(bundle.cap_reached),
            "cap_denied_calls": int(bundle.cap_denied_calls),
            "budget_blocked": bool(bundle.budget_blocked),
            "answer_stage": _answer_stage_reached(bundle),
            "delivered_chars": (bundle.delivered or {}).get("chars"),
            "route": (bundle.claims_event or {}).get("verdict_route"),
            "claims_event": bundle.claims_event or {},
            "diagnostics": bundle.diagnostics or {},
            "delivery_event_present": bool(
                (bundle.diagnostics or {}).get("evidence_delivery")),
            "stop_reason": (bundle.retrieval or {}).get("stop_reason"),
            "correlation_id_present": bool(bundle.correlation_id),
            "db_run_row": (bundle.db or {}).get("run_row"),
            "db_scope_unique": (bundle.db or {}).get("scope_unique"),
            "db_runs_for_scope": (bundle.db or {}).get("runs_for_scope"),
            "db_claim_chars": (bundle.db or {}).get("claim_chars"),
            "db_evidence_rows": (bundle.db or {}).get("evidence_rows"),
            "evidence_delivered": (bundle.envelope or {}).get(
                "evidence_rows_delivered"),
            "events": len(bundle.events or []),
            "event_names": [e.get("event_name") for e in (bundle.events or [])],
            "plan": bundle.plan or {},
            "retrieval": {
                "queries_attempted": (bundle.retrieval or {}).get(
                    "queries_attempted"),
                "refs": (bundle.retrieval or {}).get("refs"),
            },
            "llm_calls": runtime.budget.llm,
            "search_calls": runtime.budget.search,
        })
        result["ok"] = bool(
            bundle.status == "observed"
            and int(result["delivered_chars"] or 0) > 0
            and result["db_run_row"]
            and result["db_scope_unique"]
            and int(result["db_evidence_rows"] or 0) >= 1
            and int(result["evidence_delivered"] or 0)
            == int(result["db_evidence_rows"] or -1)
            and int(result["db_claim_chars"] or -1) == len(MATERIAL_ORDINARY)
            and result["correlation_id_present"]
            and result["route"]
            and result["delivery_event_present"]
            and result["stop_reason"] in (
                m.fsp.STOP_SUFFICIENT_EVIDENCE, m.fsp.STOP_PATHS_EXHAUSTED)
            and int(result["events"] or 0) > 0
            and not result["cap_reached"]
            and bool((result.get("answer_stage") or {}).get("completed")))
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {redact(str(exc), 300)}"
        result["traceback"] = redact(traceback.format_exc(), limit=1200)
    finally:
        runtime.restore_seams()
        runtime.llm, runtime.service, runtime.budget = (
            saved_llm, saved_service, saved_budget)
        runtime.aggregator = saved_aggregator
        m.safe_fetch.SafeFetcher.fetch_text = saved_fetch
    return result


async def run_dry_run(runtime: Runtime) -> dict:
    runtime.collect_identity()
    await runtime.read_pg_snapshot()
    effective = await snapshot_effective(runtime)
    effective["model_capacity"] = model_capacity_snapshot(runtime)
    return {
        "identity": runtime.identity,
        "health": runtime.health,
        "effective": effective,
        "allow_provider_calls": runtime._allow_provider_calls,
        "max_provider_calls": runtime._max_provider_calls,
    }


class _SelfTestWatchdog:
    """Absolute process-level backstop for ``--self-test``.

    Even if a release-code path blocks a thread in a C call that
    ``asyncio.wait_for`` cannot cancel, the watchdog writes the partial report
    and terminates the process, so the offline self-test can never exceed its
    declared bound.
    """

    def __init__(self, json_path: str, base_report: dict, seconds: float) -> None:
        self.json_path = str(json_path)
        self.base_report = dict(base_report)
        self.seconds = float(seconds)
        self.timer: threading.Timer | None = None
        self.fired = False

    def start(self) -> None:
        self.timer = threading.Timer(self.seconds, self._fire)
        self.timer.daemon = True
        self.timer.start()

    def cancel(self) -> None:
        if self.timer is not None:
            self.timer.cancel()

    def _fire(self) -> None:
        self.fired = True
        snapshot = _self_test_snapshot()
        payload = dict(self.base_report)
        payload["self_test"] = {
            "passed": False,
            "hard_timeout_s": self.seconds,
            "error": (f"self_test_hard_timeout after {self.seconds}s: "
                      "process terminated by watchdog"),
            "checks": snapshot.get("checks") or {},
            "current_step": snapshot.get("current_step"),
        }
        try:
            _write_json(self.json_path, payload)
        except Exception:
            pass
        try:
            print(json.dumps({
                "self_test_passed": False,
                "reason": "self_test_hard_timeout",
                "timeout_s": self.seconds,
                "current_step": snapshot.get("current_step"),
            }, ensure_ascii=False), flush=True)
        except Exception:
            pass
        _exit_after_flush(1)


def _candidate_binding(runtime: Runtime, identity: dict | None = None) -> dict:
    """Self-describing binding block: harness bytes + deployed candidate."""
    identity = dict(identity or {})
    try:
        fallback = runtime._git_fallback()
    except Exception:
        fallback = {}
    manifest_path = runtime.repo_root / ".deploy" / "release.json"
    manifest = None
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {"error": "unreadable"}
    head = str(identity.get("git_head") or fallback.get("head") or "").lower()
    branch = (identity.get("branch") or fallback.get("branch"))
    dirty = identity.get("dirty")
    if dirty is None:
        dirty = fallback.get("dirty")
    deployed = str(identity.get("deployed_sha") or head or "").lower()
    sha = _self_sha256()
    reasons = []
    status = "verified"
    if not re.fullmatch(r"[0-9a-f]{40}", head or ""):
        status = "missing"
        reasons.append("git_head_missing")
    if not re.fullmatch(r"[0-9a-f]{64}", sha or ""):
        status = "missing"
        reasons.append("harness_sha256_missing")
    if status != "missing":
        if manifest is None:
            reasons.append("release_manifest_absent")
        else:
            manifest_sha = str(manifest.get("deployed_sha") or "").lower()
            if manifest_sha and manifest_sha != head:
                status = "partial"
                reasons.append("release_manifest_sha_mismatch")
        if dirty:
            status = "partial"
            reasons.append("worktree_dirty")
        if identity.get("conflict"):
            status = "partial"
            reasons.append("identity_conflict")
    return {
        "harness_path": str(Path(__file__).resolve()),
        "harness_name": HARNESS_NAME,
        "harness_version": HARNESS_VERSION,
        "harness_sha256": sha,
        "harness_sha256_source": "sha256 of this file's bytes",
        "repo_root": str(runtime.repo_root),
        "app_version_runtime": runtime.app_version,
        "git_head": head or None,
        "git_head_source": (identity.get("git_head_source")
                            or ("git_cli_fallback" if fallback.get("head")
                                else "unavailable")),
        "branch": branch,
        "dirty": dirty,
        "deployed_sha": deployed or None,
        "identity_code": identity.get("identity_code"),
        "release_manifest": {
            "path": ".deploy/release.json",
            "present": manifest is not None,
            "deployed_sha": (manifest or {}).get("deployed_sha"),
            "version": (manifest or {}).get("version"),
            "deployed_at": (manifest or {}).get("deployed_at"),
        },
        "binding_status": status,
        "binding_reasons": reasons,
        "binding_rule": ("attach this JSON next to the harness file; the "
                         "harness_sha256 identifies the exact committed "
                         "harness bytes and git_head/deployed_sha identify "
                         "the release checkout the run observed"),
    }


# ═══════════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════════

_PLANNER = None


def _parse_args(argv: list) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="FACTCHECK-REQUEST-INTEGRITY v2 read-only live canary")
    parser.add_argument("--json-out", default="/tmp/fc_live_canary.json",
                        help="where to write the JSON report")
    parser.add_argument("--allow-provider-calls", action="store_true",
                        help="perform real LLM/search/page-fetch calls")
    parser.add_argument("--offline", action="store_true",
                        help="explicit offline mode: no provider/search/fetch "
                             "calls; provider-dependent checks stay "
                             "not_observed (same as omitting "
                             "--allow-provider-calls)")
    parser.add_argument("--max-provider-calls", type=int, default=120,
                        help="hard cap for real provider/search/fetch calls "
                             "across the whole run (default: 120; measured "
                             "full suite is ~72, see CHECK_CALL_COSTS); a "
                             "check is skipped instead of being truncated "
                             "mid-pipeline when the remaining budget is too "
                             "small")
    parser.add_argument("--dry-run", action="store_true",
                        help="bootstrap + effective state only; no runs")
    parser.add_argument("--self-test", action="store_true",
                        help="provider-free local validation of the harness")
    parser.add_argument("--self-test-timeout", type=float,
                        default=SELF_TEST_TOTAL_TIMEOUT_S,
                        help="absolute bound for the whole offline self-test")
    parser.add_argument("--self-test-step-timeout", type=float,
                        default=SELF_TEST_STEP_TIMEOUT_S,
                        help="per-step bound inside the offline self-test")
    parser.add_argument("--check-timeout", type=float, default=CHECK_TIMEOUT_S,
                        help="per-check bound for real canary runs")
    parser.add_argument("--checks", default="",
                        help="comma-separated subset of check ids")
    parser.add_argument("--repo-root", default="",
                        help="release checkout (default: current directory)")
    parser.add_argument("--expect-harness-sha256", default="",
                        help="optional binding pin: sha256 of this harness file; "
                             "a mismatch exits 2 before any check/network/"
                             "provider call (same contract as the SMART harness)")
    parser.add_argument("--keep-temp", action="store_true",
                        help="keep the temporary sqlite database")
    return parser.parse_args(argv)


async def _main(argv: list) -> int:
    args = _parse_args(argv)
    if args.offline and args.allow_provider_calls:
        print(json.dumps({"error": "--offline and --allow-provider-calls are "
                                   "mutually exclusive"}, ensure_ascii=False))
        return 2
    # Binding-preflight ДО любого импорта/сети/проверки: несовпадение sha256
    # harness'а означает, что прогон не привязан к ожидаемым байтам.
    actual_sha = _self_sha256()
    preflight = _expected_sha_preflight(
        getattr(args, "expect_harness_sha256", ""), actual_sha)
    if not preflight["ok"]:
        print("[canary] PREFLIGHT FAILED: "
              + str(preflight.get("message") or preflight["reason"])
              + "; no checks were run", file=sys.stderr)
        if str(getattr(args, "json_out", "") or ""):
            _write_json(args.json_out, {
                "schema": "fc-live-canary/v1",
                "harness": HARNESS_NAME,
                "harness_version": HARNESS_VERSION,
                "harness_sha256": actual_sha,
                "expected_harness_sha256": preflight["expected"],
                "started_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
                "preflight_failed": preflight,
                "checks": [],
                "observability": [],
            })
        return 2
    allow_provider_calls = bool(args.allow_provider_calls) and not bool(
        args.offline)
    repo_root = Path(args.repo_root or os.getcwd()).resolve()
    started_at = _dt.datetime.now(_dt.timezone.utc).isoformat()
    report = {
        "schema": "fc-live-canary/v1",
        "harness": HARNESS_NAME,
        "harness_version": HARNESS_VERSION,
        "harness_sha256": actual_sha,
        "expected_harness_sha256": preflight["expected"],
        "harness_sha256_preflight": preflight,
        "started_at": started_at,
        "repo_root": str(repo_root),
        "allow_provider_calls": allow_provider_calls,
        "offline": bool(args.offline or not allow_provider_calls),
        "max_provider_calls": int(args.max_provider_calls),
        "python": sys.version.split()[0],
        "checks": [],
        "observability": [],
        "limitations": [
            "Harness drives run_factcheck directly (the BinaryHandler seam is "
            "not exercised); the deployed v2 code path is identical.",
            "ToolRouter/tool-loop is not wired (envelope branch does not use "
            "it); lore/metric tools are not exercised.",
            "Media/Vision branches are out of scope for these rows.",
            "Synthetic chat lives in a temp SQLite DB; production PG is read "
            "read-only for effective-state only.",
            "Real provider answers vary between runs; evidence counts are "
            "observed, not fixed.",
            "Checks with evidence_class=plumbing use scripted transport "
            "doubles; they are never production evidence on their own.",
        ],
    }
    runtime = Runtime(repo_root)
    runtime._allow_provider_calls = allow_provider_calls
    runtime._max_provider_calls = max(0, int(args.max_provider_calls))

    # The self-test watchdog also covers module import / runtime construction:
    # the whole offline path is bounded, not just the individual steps.
    self_test_watchdog = None
    step_timeout = max(1.0, float(args.self_test_step_timeout))
    total_timeout = max(step_timeout, float(args.self_test_timeout))
    if args.self_test:
        report["candidate_binding"] = _candidate_binding(runtime)
        self_test_watchdog = _SelfTestWatchdog(
            args.json_out, report,
            total_timeout + SELF_TEST_WATCHDOG_GRACE_S)
        self_test_watchdog.start()
    try:
        runtime.load_modules()
    except Exception as exc:
        if self_test_watchdog is not None:
            self_test_watchdog.cancel()
        report["fatal"] = f"bootstrap_failed: {redact(str(exc), 300)}"
        report["traceback"] = redact(traceback.format_exc(), limit=1200)
        _write_json(args.json_out, report)
        _exit_after_flush(2)

    global _PLANNER
    _PLANNER = runtime.modules.fsp

    if args.self_test:
        watchdog = self_test_watchdog
        report["candidate_binding"] = _candidate_binding(runtime)
        t0 = time.perf_counter()
        try:
            with runtime.hot_shim(), runtime.chat_shim():
                await runtime.build_runtime()
                result = await asyncio.wait_for(
                    run_self_test(runtime, step_timeout=step_timeout,
                                  total_timeout=total_timeout),
                    timeout=total_timeout + 2.0)
        except asyncio.TimeoutError:
            snapshot = _self_test_snapshot()
            result = {
                "passed": False,
                "error": f"self_test_timeout after {total_timeout}s",
                "checks": snapshot.get("checks") or {},
                "current_step": snapshot.get("current_step"),
            }
        except Exception as exc:
            result = {"passed": False,
                      "error": f"{type(exc).__name__}: {redact(str(exc), 300)}",
                      "traceback": redact(traceback.format_exc(), limit=1500)}
        finally:
            watchdog.cancel()
        result.setdefault("duration_s", round(time.perf_counter() - t0, 3))
        result["bounded"] = {
            "step_timeout_s": step_timeout,
            "total_timeout_s": total_timeout,
            "watchdog_s": total_timeout + SELF_TEST_WATCHDOG_GRACE_S,
            "watchdog_fired": bool(watchdog.fired),
        }
        report["self_test"] = result
        report["checks"] = []
        _write_json(args.json_out, report)
        print(json.dumps({"self_test_passed": bool(result.get("passed")),
                          "duration_s": result.get("duration_s")},
                         ensure_ascii=False))
        _exit_after_flush(0 if result.get("passed") else 1)

    if args.dry_run:
        try:
            with runtime.hot_shim(), runtime.chat_shim():
                await runtime.build_runtime()
                report["dry_run"] = await run_dry_run(runtime)
        except Exception as exc:
            report["fatal"] = f"dry_run_failed: {redact(str(exc), 300)}"
            report["traceback"] = redact(traceback.format_exc(), limit=1200)
            _write_json(args.json_out, report)
            _exit_after_flush(2)
        report["candidate_binding"] = _candidate_binding(
            runtime, report["dry_run"].get("identity") or {})
        _write_json(args.json_out, report)
        print(json.dumps({"dry_run": True, "identity_code":
                          (report["dry_run"].get("identity") or {})
                          .get("identity_code")}, ensure_ascii=False))
        _exit_after_flush(0)

    # Full canary.
    ctx = {"runs": {}, "effective": {}, "_started": time.perf_counter()}
    try:
        runtime.collect_identity()
        await runtime.read_pg_snapshot()
        ctx["effective"] = await snapshot_effective(runtime)
        report["identity"] = runtime.identity
        report["health"] = runtime.health
        report["candidate_binding"] = _candidate_binding(
            runtime, runtime.identity)

        with runtime.hot_shim(), runtime.chat_shim():
            await runtime.build_runtime()
            ctx["effective"]["model_capacity"] = model_capacity_snapshot(runtime)
            report["effective"] = ctx["effective"]
            runtime.install_seams()
            try:
                if not allow_provider_calls:
                    report["note"] = (
                        "offline: real runs are not executed; "
                        "provider-dependent checks are not_observed and no "
                        "production evidence is produced.")
                else:
                    await runtime.prepare_db()
                    runtime.smart_cache_into(runtime.db_path)

                selected = _selected_checks(args.checks)
                order = [
                    ("ordinary_factcheck", check_ordinary_factcheck),
                    ("multipart_and_short_reply", check_multipart_and_short),
                    ("metric_distinguishability", check_metric_distinguishability),
                    ("original_production_scenario", check_original_scenario),
                    # `budget_scenarios` идёт ПОСЛЕ реальных прогонов: его
                    # сценарий A честно берёт самый простой доступный реальный
                    # прогон (обычная проверка → smoke), а не пустое место.
                    ("production_smoke", check_production_smoke),
                    ("budget_scenarios", check_budget_scenarios),
                    ("smoke_formulations", check_smoke_formulations),
                ]
                check_timeout = (float(args.check_timeout)
                                 if float(args.check_timeout) > 0 else None)
                for check_id, func in order:
                    if selected and check_id not in selected:
                        continue
                    try:
                        result = await asyncio.wait_for(
                            func(runtime, ctx), timeout=check_timeout)
                    except asyncio.TimeoutError:
                        result = CheckResult(
                            check_id, CHECK_REQ_MAP.get(check_id, []), "error",
                            f"check timeout after {check_timeout}s",
                            {"timed_out": True, "check_timeout_s": check_timeout},
                            0.0, evidence_class="unavailable")
                    except Exception as exc:
                        result = CheckResult(
                            check_id, CHECK_REQ_MAP.get(check_id, []), "error",
                            f"harness check crashed: {type(exc).__name__}: "
                            + redact(str(exc), 300),
                            {"traceback": redact(traceback.format_exc(),
                                                 limit=1500)},
                            0.0, evidence_class="unavailable")
                    report["checks"].append(result.as_dict())
                    report["observability"].append(
                        observability_row(
                            runtime,
                            _bundle_for_check(ctx, check_id, result.status),
                            ctx["effective"],
                            evidence_class=result.evidence_class,
                            status=result.status,
                            check_id=check_id))
            finally:
                runtime.restore_seams()
    except Exception as exc:
        report["fatal"] = f"canary_failed: {type(exc).__name__}: " + redact(
            str(exc), 300)
        report["traceback"] = redact(traceback.format_exc(), limit=1500)
    finally:
        try:
            await runtime.close_db()
        except Exception:
            pass
        try:
            if runtime.tmpdir and not args.keep_temp:
                import shutil
                shutil.rmtree(runtime.tmpdir, ignore_errors=True)
            elif runtime.tmpdir:
                report["temp_dir"] = runtime.tmpdir
        except Exception:
            pass

    report["finished_at"] = _dt.datetime.now(_dt.timezone.utc).isoformat()
    report["duration_s"] = round(time.perf_counter() - ctx["_started"], 3)
    report["call_budget"] = (runtime.budget.as_dict()
                             if runtime.budget is not None else None)
    report["check_call_costs"] = dict(CHECK_CALL_COSTS)
    report["check_call_margin"] = CHECK_CALL_MARGIN
    report["min_calls_per_check"] = {
        name: _check_min_calls(name) for name in CHECK_CALL_COSTS}
    report["safety"] = _safety_block(runtime)
    report["summary"] = _summary(report["checks"])
    _write_json(args.json_out, report)
    print(json.dumps({"checks": len(report["checks"]),
                      "observed": report["summary"]["observed"],
                      "not_observed": report["summary"]["not_observed"],
                      "errors": report["summary"]["error"],
                      "production_observed":
                          report["summary"]["production_observed"],
                      "by_evidence_class":
                          report["summary"]["by_evidence_class"]},
                     ensure_ascii=False))
    _exit_after_flush(0)


def _empty_bundle(name: str) -> RunBundle:
    return RunBundle(name=name, status="not_observed", error=None,
                     duration_s=0.0, outcome=None, correlation_id=None,
                     subject={}, publication={}, plan={}, retrieval={},
                     envelope={}, diagnostics={}, claims_event={},
                     delivered={}, db={}, calls={}, events=[])


def _bundle_for_check(ctx: dict, check_id: str, status: str) -> RunBundle:
    """Pick the run bundle that carries this check's evidence."""
    runs = ctx.get("runs") or {}
    if check_id == "multipart_and_short_reply":
        bundle = runs.get("multipart")
    elif check_id == "budget_scenarios":
        bundle = runs.get("ordinary_factcheck")
    elif check_id == "metric_distinguishability":
        bundle = runs.get("ordinary_factcheck")
    elif check_id == "smoke_formulations":
        bundle = runs.get("smoke_alt_1")
    else:
        bundle = runs.get(check_id)
    if bundle is not None:
        return bundle
    return _empty_bundle(check_id)


def _selected_checks(raw: str) -> set:
    return {item.strip() for item in str(raw or "").split(",") if item.strip()}


def _summary(checks: list) -> dict:
    counts = {"observed": 0, "not_observed": 0, "error": 0}
    by_class = {name: 0 for name in EVIDENCE_CLASSES}
    production_observed = 0
    for item in checks:
        status = str(item.get("status") or "")
        if status in counts:
            counts[status] += 1
        klass = str(item.get("evidence_class") or "unavailable")
        if klass not in by_class:
            klass = "unavailable"
        by_class[klass] += 1
        if status == "observed" and klass == "production":
            production_observed += 1
    return {
        **counts,
        "by_evidence_class": by_class,
        "production_observed": production_observed,
    }


def _self_sha256() -> str:
    try:
        return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    except Exception:
        return ""


def _expected_sha_preflight(expected: str, actual: str) -> dict:
    """Сверить ожидаемый sha256 harness с фактическим (до любых проверок).

    Контракт привязки тот же, что у SMART-харнесса: при несовпадении скрипт
    завершается кодом 2 ДО запуска проверок, сети и provider-вызовов; при
    совпадении (или если флаг не задан) прогон продолжается обычным порядком.
    """
    want = str(expected or "").strip().lower()
    got = str(actual or "").strip().lower()
    if not want:
        return {"requested": False, "ok": True, "expected": None,
                "actual": got or None, "reason": ""}
    if not re.fullmatch(r"[0-9a-f]{64}", want):
        return {"requested": True, "ok": False, "expected": want,
                "actual": got or None,
                "reason": "expected_sha256_malformed",
                "message": ("--expect-harness-sha256 must be 64 lowercase hex "
                            f"chars, got {want!r}")}
    if got != want:
        return {"requested": True, "ok": False, "expected": want,
                "actual": got or None,
                "reason": "harness_sha256_mismatch",
                "message": (f"harness sha256 mismatch: expected={want} "
                            f"actual={got or 'unreadable'}")}
    return {"requested": True, "ok": True, "expected": want, "actual": got,
            "reason": ""}


def _write_json(path: str, payload: dict) -> None:
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2,
                                 sort_keys=False), encoding="utf-8")


def main(argv: list | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        code = asyncio.run(_main(args))
    except KeyboardInterrupt:
        code = 130
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        code = 2
    _exit_after_flush(code)


if __name__ == "__main__":
    sys.exit(main())
