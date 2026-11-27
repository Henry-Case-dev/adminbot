# -*- coding: utf-8 -*-
"""FCT-301 probe: публичный класс для смешанного исхода retrieval.

Запуск (из корня соответствующего checkout):
    python plans/features/fc-trust-01/evidence/fct-s3-retrieval-remaining-2026-11-28/raw/probe_fct301_class.py

Печатает класс для трёх реальных форм RetrievalOutcome: 429 + соседняя пустая
выдача, только пустая выдача, только 429. На базе c0db22aa9 первые две формы
неразличимы (no_usable_results), на кандидате — rate_limited/search_failed.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services import factcheck_planner as fsp  # noqa: E402
from services import factcheck_service as fsvc  # noqa: E402


def outcome(**overrides):
    base = dict(evidence_map=None, search_text="", queries_attempted=0,
                queries_used=0, refs_collected=0, fetch_errors=0,
                budget_exhausted=False)
    base.update(overrides)
    try:
        return fsp.RetrievalOutcome(**base)
    except TypeError:          # на базе нет новых полей
        base.pop("rate_limits", None)
        base.pop("provider_timeouts", None)
        base.pop("cancelled", None)
        base.pop("stop_reason", None)
        return fsp.RetrievalOutcome(**base)


cases = {
    "mixed_429_and_empty": dict(
        queries_attempted=3, provider_failures=1, empty_results=2),
    "empty_only": dict(queries_attempted=2, empty_results=2),
    "rate_limit_only": dict(queries_attempted=2, provider_failures=1),
}
for name, kwargs in cases.items():
    extra = {}
    if name == "mixed_429_and_empty":
        extra = dict(rate_limits=1, stop_reason=fsp.STOP_RATE_LIMIT)
    elif name == "rate_limit_only":
        extra = dict(rate_limits=1)
    try:
        print("%-22s -> %s" % (name, fsvc.classify_retrieval(
            outcome(**kwargs, **extra))))
    except Exception as exc:       # база: новых полей/классов нет
        print("%-22s -> ERROR %s: %s" % (name, type(exc).__name__, exc))
print("classes:", sorted(k for k in dir(fsvc)
                         if k.startswith("RETRIEVAL_")))
