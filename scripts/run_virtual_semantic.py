#!/usr/bin/env python3
"""Run the virtual populated Telegram chat in semantic mode (real product LLM).

Every phrase below is a *user input*, not a product trigger.  The message goes
through the real product Dispatcher, Direct Chat L1 planner and
``ShopModerationIntake``, exactly like a live group message.  The script only
observes the resulting product state (durable intake session, target, term,
price/free, cancellation) against the independently supplied expectations.

Usage (on a host with the product LLM configuration):

    PYTHONPATH=/var/www/admin_bot python scripts/run_virtual_semantic.py \
        --evidence-dir evidence/virtual-semantic-<sha> \
        --commit <sha> --product-commit <deployed-sha>

No secret is read or printed here: the model comes from the product
``LLMClient`` built over ``config.settings``/``hot_config``.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import tempfile
import time

# The live host keeps its product secrets in the deployed `.env`.  It must be
# loaded *inside this process* before `config.settings` is imported; never
# echoed by a shell and never printed.  The default path is only used when the
# variable is set, so ordinary local runs keep their own environment.
_ENV_FILE = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
if _ENV_FILE:
    try:
        from dotenv import load_dotenv as _load_dotenv
        _load_dotenv(_ENV_FILE, override=False)
    except Exception:      # pragma: no cover - product dependency is present
        pass
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from tests.support.virtual_semantic import (
    PRODUCT_KEY,
    SESSION_CANCELLED,
    SESSION_PREVIEW,
    ProductLLMUnavailable,
    SemanticStack,
    VirtualParticipant,
    build_product_llm,
    build_semantic_stack,
    has_product_llm,
    json_safe,
    load_product_config_cache,
    model_identity,
    session_semantics,
)
from tests.support.virtual_telegram_log import start_run

DEFAULT_OWNER = 9001
DEFAULT_PRIMARY_BUYER = 7001
DEFAULT_ALTERNATIVE_BUYER = 7002
DEFAULT_AMBIGUOUS_BUYER = 7003

DEFAULT_PRIMARY_TARGET = 5005
DEFAULT_ALTERNATIVE_TARGET = 6003
DEFAULT_AMBIGUOUS_TARGETS = (6101, 6102)

DEFAULT_PRIMARY_DURATION = 120
DEFAULT_ALTERNATIVE_DURATION = 600
DEFAULT_AMBIGUOUS_DURATION = 300

ALL_CASES = ("primary", "alternative", "ambiguous", "cancel")


@dataclass
class CaseReport:
    name: str
    phrase: str
    buyer: int
    expected: dict[str, Any]
    observed: dict[str, Any] = field(default_factory=dict)
    checks: list[dict[str, Any]] = field(default_factory=list)
    replies: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ScenarioOutcome:
    verdict: str
    checks: list[dict[str, Any]]
    cases: list[CaseReport]
    transcript: dict[str, Any]


def _default_participants(
        *, primary_target: int, alternative_target: int,
        ambiguous_targets: Sequence[int],
        primary_buyer: int, alternative_buyer: int,
        ambiguous_buyer: int) -> list[VirtualParticipant]:
    participants = [
        VirtualParticipant(DEFAULT_OWNER, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(primary_buyer, "member", first_name="Ирина",
                           username=f"u{primary_buyer}"),
        VirtualParticipant(alternative_buyer, "member", first_name="Олег",
                           username=f"u{alternative_buyer}"),
        VirtualParticipant(ambiguous_buyer, "member", first_name="Марина",
                           username=f"u{ambiguous_buyer}"),
        VirtualParticipant(primary_target, "member", first_name="Лёха",
                           last_name="Петров", username=f"u{primary_target}"),
        VirtualParticipant(alternative_target, "member", first_name="Сергей",
                           last_name="Орлов", username=f"u{alternative_target}"),
        VirtualParticipant(int(DEFAULT_OWNER) + 1, "administrator",
                           first_name="Админ", username="admin_chat"),
        VirtualParticipant(30000, "bot", first_name="Бот",
                           username="adminbot"),
    ]
    # An indeclinable display name is shared by two real participants: a
    # natural request naming it must resolve to an honest ambiguity question,
    # not to a guessed person.
    for user_id in ambiguous_targets:
        participants.append(VirtualParticipant(
            int(user_id), "member", first_name="Тони",
            last_name="", username=f"u{int(user_id)}"))
    return participants


def _check(checks: list[dict[str, Any]], name: str, *, expected: Any,
           actual: Any) -> bool:
    ok = expected == actual
    checks.append({"name": name, "expected": expected, "actual": actual,
                   "ok": ok})
    return ok


def _reply_has_action(reply: dict[str, Any], prefix: str) -> bool:
    markup = reply.get("reply_markup")
    rows = getattr(markup, "inline_keyboard", None) or ()
    for row in rows:
        for button in row:
            if str(getattr(button, "callback_data", "") or "").startswith(
                    prefix):
                return True
    return False


def _record_case_replies(case: CaseReport, replies: list[dict[str, Any]]
                         ) -> None:
    case.replies = json_safe([
        {"message_id": item.get("message_id"),
         "text": item.get("text") or "",
         "has_confirm": _reply_has_action(item, "sp:ic:"),
         "has_cancel": _reply_has_action(item, "sp:ix:")}
        for item in replies])


async def _run_preview_case(
        semantic: SemanticStack, *, case: CaseReport, run_log: Any,
        phrase: str, expected_target: int, expected_duration: int,
        expect_free: bool, expected_price: int) -> None:
    before = semantic.bot_messages_count()
    await semantic.send_text(case.buyer, phrase, run_log=run_log)
    replies = semantic.replies_since(before)
    _record_case_replies(case, replies)
    session = semantic.session_snapshot(case.buyer)
    observed = session_semantics(session)
    case.observed = observed
    _check(case.checks, f"{case.name}_preview",
           expected=SESSION_PREVIEW, actual=observed.get("state"))
    _check(case.checks, f"{case.name}_target",
           expected=int(expected_target),
           actual=observed.get("target_user_id"))
    _check(case.checks, f"{case.name}_duration",
           expected=int(expected_duration),
           actual=observed.get("duration_seconds"))
    _check(case.checks, f"{case.name}_price",
           expected=int(expected_price), actual=observed.get("price_xtr"))
    _check(case.checks, f"{case.name}_free",
           expected=bool(expect_free), actual=bool(observed.get("free")))
    _check(case.checks, f"{case.name}_card_confirm_button",
           expected=True, actual=any(_reply_has_action(item, "sp:ic:")
                                     for item in replies))
    _check(case.checks, f"{case.name}_card_cancel_button",
           expected=True, actual=any(_reply_has_action(item, "sp:ix:")
                                     for item in replies))
    run_log.check(f"{case.name}_preview", expected=SESSION_PREVIEW,
                  actual=observed.get("state"))
    run_log.check(f"{case.name}_target", expected=int(expected_target),
                  actual=observed.get("target_user_id"))
    run_log.check(f"{case.name}_duration", expected=int(expected_duration),
                  actual=observed.get("duration_seconds"))
    run_log.check(f"{case.name}_price", expected=int(expected_price),
                  actual=observed.get("price_xtr"))


async def _run_ambiguous_case(
        semantic: SemanticStack, *, case: CaseReport, run_log: Any,
        phrase: str, expected_missing: str) -> None:
    before = semantic.bot_messages_count()
    await semantic.send_text(case.buyer, phrase, run_log=run_log)
    replies = semantic.replies_since(before)
    _record_case_replies(case, replies)
    session = semantic.session_snapshot(case.buyer)
    observed = session_semantics(session)
    case.observed = observed
    _check(case.checks, f"{case.name}_not_preview",
           expected=True, actual=observed.get("state") != SESSION_PREVIEW)
    _check(case.checks, f"{case.name}_clarification_missing",
           expected=True,
           actual=expected_missing in (observed.get("missing") or []))
    _check(case.checks, f"{case.name}_no_orders",
           expected=0,
           actual=len(semantic.stack.shop_store.list_by_user(case.buyer)))
    _check(case.checks, f"{case.name}_has_question",
           expected=True,
           actual=bool((observed.get("question") or "").strip()
                       or any((item.get("text") or "").strip()
                              for item in replies)))
    run_log.check(f"{case.name}_not_preview", expected=True,
                  actual=observed.get("state") != SESSION_PREVIEW)
    run_log.check(f"{case.name}_clarification_missing", expected=True,
                  actual=expected_missing in (observed.get("missing") or []))


async def _run_cancel_case(
        semantic: SemanticStack, *, case: CaseReport, run_log: Any,
        buyer: int) -> None:
    session = semantic.session(buyer)
    before = session_semantics(session) if session is not None else {}
    session_id = str(getattr(session, "session_id", "") or "")
    button = semantic.cancel_button(buyer)
    if button is None:
        _check(case.checks, "cancel_button_present", expected=True,
               actual=False)
        case.observed = {"reason": "no rendered cancel button"}
        return
    message_id, callback_data = button
    await semantic.click(buyer, callback_data, message_id=message_id,
                         run_log=run_log)
    # A cancelled session is no longer "open": read it by its durable id.
    after_session = semantic.session_snapshot_by_id(buyer, session_id)
    observed = session_semantics(after_session)
    orders = semantic.stack.shop_store.list_by_user(buyer)
    invoices = list(semantic.stack.session.invoices)
    balance = int(semantic.stack.shop_store.balance_xtr())
    panel = semantic.panel_session(buyer)
    case.observed = {
        **observed,
        "before_state": before.get("state"),
        "orders": len(orders),
        "invoices": len(invoices),
        "balance_xtr": balance,
        "panel_stage": str(getattr(panel, "stage", "") or ""),
        "callback_data_prefix": callback_data.split(":")[:2],
    }
    _check(case.checks, "cancel_state", expected=SESSION_CANCELLED,
           actual=observed.get("state"))
    _check(case.checks, "cancel_no_orders", expected=0, actual=len(orders))
    _check(case.checks, "cancel_no_invoices", expected=0, actual=len(invoices))
    _check(case.checks, "cancel_no_charge", expected=0, actual=balance)
    run_log.check("cancel_state", expected=SESSION_CANCELLED,
                  actual=observed.get("state"))
    run_log.check("cancel_no_orders", expected=0, actual=len(orders))
    run_log.check("cancel_no_invoices", expected=0, actual=len(invoices))


async def run_scenario(args: argparse.Namespace,
                       llm: Any) -> ScenarioOutcome:
    selected_cases = list(args.case or ALL_CASES)
    args.case = selected_cases
    participants = _default_participants(
        primary_target=args.primary_target_id,
        alternative_target=args.alternative_target_id,
        ambiguous_targets=args.ambiguous_target_ids,
        primary_buyer=args.primary_buyer,
        alternative_buyer=args.alternative_buyer,
        ambiguous_buyer=args.ambiguous_buyer)

    evidence_root = Path(args.evidence_dir).expanduser().resolve()
    replay_root = evidence_root / "replay"
    replay_root.mkdir(parents=True, exist_ok=True)

    version = {
        "commit": str(args.commit or ""),
        "product_commit": str(args.product_commit or ""),
        "repo": str(args.product_root or ""),
        "dirty": None,
    }
    run_log = start_run(
        scenario="semantic-populated-virtual-chat",
        seed=int(args.seed),
        config={
            "mode": "semantic",
            "model": model_identity(llm),
            "price_xtr": int(args.price),
            "cases": list(args.case),
            "participants": [p.__dict__ for p in participants],
            "phrases": {
                "primary": args.primary_phrase,
                "alternative": args.alternative_phrase,
                "ambiguous": args.ambiguous_phrase,
            },
        },
        expected=("natural phrase -> real L1 -> intake -> preview/ambiguity "
                  "-> cancel without charge"),
        version=version, root=replay_root)

    started_at = datetime.now(timezone.utc).isoformat()
    stack: SemanticStack | None = None
    work_dir = Path(tempfile.mkdtemp(prefix="virtual-semantic-"))
    cases: list[CaseReport] = []
    checks: list[dict[str, Any]] = []
    verdict = "FAIL"
    error = ""
    try:
        stack = await build_semantic_stack(
            work_dir, participants=participants, llm=llm,
            price=int(args.price), seed=int(args.seed), strict=False)
        run_log.attach_session(stack.stack.session)
        stack.stack.run_log = run_log

        if "primary" in args.case:
            case = CaseReport(
                name="primary", phrase=args.primary_phrase,
                buyer=int(args.primary_buyer),
                expected={"target_user_id": int(args.primary_target_id),
                          "duration_seconds": int(args.primary_duration),
                          "price_xtr": int(args.price)})
            await _run_preview_case(
                stack, case=case, run_log=run_log,
                phrase=args.primary_phrase,
                expected_target=args.primary_target_id,
                expected_duration=args.primary_duration,
                expect_free=args.price <= 0, expected_price=args.price)
            cases.append(case)
            checks.extend(case.checks)

        if "alternative" in args.case:
            case = CaseReport(
                name="alternative", phrase=args.alternative_phrase,
                buyer=int(args.alternative_buyer),
                expected={"target_user_id": int(args.alternative_target_id),
                          "duration_seconds": int(args.alternative_duration),
                          "price_xtr": int(args.price)})
            await _run_preview_case(
                stack, case=case, run_log=run_log,
                phrase=args.alternative_phrase,
                expected_target=args.alternative_target_id,
                expected_duration=args.alternative_duration,
                expect_free=args.price <= 0, expected_price=args.price)
            cases.append(case)
            checks.extend(case.checks)

        if "ambiguous" in args.case:
            case = CaseReport(
                name="ambiguous", phrase=args.ambiguous_phrase,
                buyer=int(args.ambiguous_buyer),
                expected={"missing": "target_ambiguous"})
            await _run_ambiguous_case(
                stack, case=case, run_log=run_log,
                phrase=args.ambiguous_phrase,
                expected_missing="target_ambiguous")
            cases.append(case)
            checks.extend(case.checks)

        if "cancel" in args.case:
            case = CaseReport(
                name="cancel", phrase="<rendered cancel button>",
                buyer=int(args.primary_buyer),
                expected={"state": SESSION_CANCELLED, "orders": 0,
                          "invoices": 0})
            await _run_cancel_case(stack, case=case, run_log=run_log,
                                   buyer=args.primary_buyer)
            cases.append(case)
            checks.extend(case.checks)

        verdict = ("PASS" if checks and all(item["ok"] for item in checks)
                   else "FAIL")
    except Exception as exc:      # noqa: BLE001 - durable FAIL evidence
        error = f"{exc.__class__.__name__}: {exc}"
        run_log.error(error)
        raise
    finally:
        virtual_state = (stack.stack.session.export_state()
                         if stack is not None else None)
        if stack is not None:
            await stack.close()
        shutil.rmtree(work_dir, ignore_errors=True)
        run_log.finish(verdict, virtual_state=virtual_state,
                       notes=("semantic mode; real product L1/intake"
                              if not error else error))

    finished_at = datetime.now(timezone.utc).isoformat()
    transcript = {
        "scenario": "semantic-populated-virtual-chat",
        "mode": "semantic",
        "verdict": verdict,
        "commit": str(args.commit or ""),
        "product_commit": str(args.product_commit or ""),
        "model": model_identity(llm),
        "started_at": started_at,
        "finished_at": finished_at,
        "price_xtr": int(args.price),
        "chat_id": int(stack.chat_id if stack is not None else 0),
        "participants": [
            {"user_id": p.user_id, "role": p.role,
             "first_name": p.first_name, "last_name": p.last_name,
             "username": p.username} for p in participants],
        "phrases": {
            "primary": args.primary_phrase,
            "alternative": args.alternative_phrase,
            "ambiguous": args.ambiguous_phrase,
        },
        "cases": [json_safe(case.__dict__) for case in cases],
        "checks": json_safe(checks),
        "failed_checks": [item["name"] for item in checks if not item["ok"]],
        # Full actual transcript with per-event virtual/recorded times: the
        # participant messages, product replies, checks and state changes.
        "events": json_safe(run_log.events),
        "run_log": {"run_id": run_log.run_id,
                    "directory": str(run_log.directory)},
        "error": error,
        "command": " ".join(sys.argv[1:]),
    }
    _write_evidence(evidence_root, transcript)
    return ScenarioOutcome(verdict=verdict, checks=checks, cases=cases,
                           transcript=transcript)


def _write_evidence(evidence_root: Path, transcript: dict[str, Any]) -> None:
    evidence_root.mkdir(parents=True, exist_ok=True)
    (evidence_root / "transcript.json").write_text(
        json.dumps(transcript, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n", encoding="utf-8")
    lines = [
        "# Virtual semantic acceptance — real product LLM",
        "",
        f"- Verdict: **{transcript['verdict']}**",
        f"- Mode: {transcript['mode']}",
        f"- Candidate commit: `{transcript['commit'] or 'n/a'}`",
        f"- Product commit: `{transcript['product_commit'] or 'n/a'}`",
        f"- Model: `{transcript['model'].get('provider', '')}` / "
        f"`{transcript['model'].get('model', '')}`",
        f"- Started: {transcript['started_at']}",
        f"- Finished: {transcript['finished_at']}",
        f"- Price: {transcript['price_xtr']} ⭐",
        "",
        "## Phrases (user inputs, not product triggers)",
        "",
        f"- Primary: {transcript['phrases']['primary']}",
        f"- Alternative: {transcript['phrases']['alternative']}",
        f"- Ambiguous: {transcript['phrases']['ambiguous']}",
        "",
        "## Properties",
        "",
        "| Check | Expected | Actual | Result |",
        "|---|---|---|---|",
    ]
    for item in transcript["checks"]:
        mark = "PASS" if item["ok"] else "FAIL"
        lines.append(
            f"| {item['name']} | {item['expected']!r} | "
            f"{item['actual']!r} | {mark} |")
    if not transcript["checks"]:
        lines.append("| — | — | — | — |")
    lines += ["", "## Cases", ""]
    for case in transcript["cases"]:
        lines.append(f"### {case['name']}")
        lines.append("")
        lines.append(f"- Phrase: {case['phrase']}")
        lines.append(f"- Buyer: {case['buyer']}")
        lines.append("- Expected: "
                     + json.dumps(case["expected"], ensure_ascii=False,
                                  sort_keys=True))
        lines.append("- Observed: "
                     + json.dumps(case["observed"], ensure_ascii=False,
                                  sort_keys=True))
        replies = case.get("replies") or []
        lines.append(f"- Bot replies: {len(replies)}")
        for reply in replies:
            text = str(reply.get("text") or "").replace("\n", " ")
            lines.append(f"  - msg {reply.get('message_id')}: "
                         f"{text[:180]}")
        lines.append("")
    if transcript.get("error"):
        lines += ["## Error", "", transcript["error"], ""]
    lines += [
        "## Evidence",
        "",
        f"- Replay directory: `{transcript['run_log']['directory']}`",
        "- The replay contains the actual virtual Telegram events, checks and",
        "  final virtual state in the existing run-log format.",
        "",
        "## Notes",
        "",
        "- Only Telegram transport/state, the empty chat-history source and",
        "  the external model boundary are simulated in deterministic tests;",
        "  in this run the real product L1 planner and `ShopModerationIntake`",
        "  called the real configured model.",
        "- No secret, .env value, cookie or token is written here.",
        "",
    ]
    (evidence_root / "REPORT.md").write_text("\n".join(lines) + "\n",
                                             encoding="utf-8")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Virtual populated chat, semantic mode (real product LLM).")
    parser.add_argument("--evidence-dir", required=True)
    parser.add_argument("--commit", default="")
    parser.add_argument("--product-commit", default="")
    parser.add_argument("--product-root", default="")
    parser.add_argument("--price", type=int, default=75)
    parser.add_argument("--seed", type=int, default=77)
    parser.add_argument("--primary-phrase",
                        default="Бот, замуть @u5005 на две минуты")
    parser.add_argument("--primary-target-id", type=int,
                        default=DEFAULT_PRIMARY_TARGET)
    parser.add_argument("--primary-duration", type=int,
                        default=DEFAULT_PRIMARY_DURATION)
    parser.add_argument("--primary-buyer", type=int,
                        default=DEFAULT_PRIMARY_BUYER)
    parser.add_argument("--alternative-phrase",
                        default="Бот, запрети @u6003 писать в чат на десять "
                                "минут")
    parser.add_argument("--alternative-target-id", type=int,
                        default=DEFAULT_ALTERNATIVE_TARGET)
    parser.add_argument("--alternative-duration", type=int,
                        default=DEFAULT_ALTERNATIVE_DURATION)
    parser.add_argument("--alternative-buyer", type=int,
                        default=DEFAULT_ALTERNATIVE_BUYER)
    parser.add_argument("--ambiguous-phrase",
                        default="Бот, замуть Тони на пять минут")
    parser.add_argument("--ambiguous-target-ids", type=int, nargs="+",
                        default=list(DEFAULT_AMBIGUOUS_TARGETS))
    parser.add_argument("--ambiguous-buyer", type=int,
                        default=DEFAULT_AMBIGUOUS_BUYER)
    parser.add_argument("--case", action="append", choices=ALL_CASES,
                        dest="case")
    parser.add_argument("--timeout", type=float, default=0.0,
                        help="wall-clock safety for the whole run; 0 = none")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if not args.case:
        args.case = list(ALL_CASES)
    started = time.monotonic()

    async def _run() -> ScenarioOutcome:
        cache = await load_product_config_cache()
        try:
            if not has_product_llm():
                raise ProductLLMUnavailable(
                    "no product LLM configuration (base_url/api_key/model)")
            llm = build_product_llm()
            if args.timeout and args.timeout > 0:
                return await asyncio.wait_for(run_scenario(args, llm),
                                              timeout=args.timeout)
            return await run_scenario(args, llm)
        finally:
            if cache is not None:
                try:
                    await cache.pg.close()
                except Exception:      # noqa: BLE001 — process ends anyway
                    pass

    try:
        outcome = asyncio.run(_run())
    except ProductLLMUnavailable as exc:
        print(f"ERROR: {exc}. Live semantic mode is not run and nothing is "
              "faked.", file=sys.stderr)
        return 2
    except Exception as exc:      # noqa: BLE001 - honest failure, no fake pass
        print(f"ERROR: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1
    elapsed = time.monotonic() - started
    print(json.dumps({
        "verdict": outcome.verdict,
        "checks": len(outcome.checks),
        "failed": [item["name"] for item in outcome.checks
                   if not item["ok"]],
        "elapsed_seconds": round(elapsed, 1),
        "evidence_dir": str(Path(args.evidence_dir).resolve()),
    }, ensure_ascii=False))
    return 0 if outcome.verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
