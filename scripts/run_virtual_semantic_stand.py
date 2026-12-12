#!/usr/bin/env python3
"""Run one real semantic pass on the populated virtual Telegram stand.

The real product path is exercised end to end on an isolated SQLite database
and a virtual Telegram chat:

    natural participant phrase
      -> ShopModerationIntake.describe (real configured LLMClient)
      -> typed moderation intent (capability / duration / target)
      -> server pricing + preview
      -> confirm (real checkout authorization)
      -> native poll (real vote lifecycle)
      -> virtual participant ballots
      -> moderation effect on virtual Telegram
      -> durable order status + ledger

Only Telegram and the database location are simulated.  The LLM is the real
product client from the hot config (ConfigCache/LLMClient), so the capability,
term and target are the model's semantic decision, not a canned mapping.

This script is test/observability support, not product runtime.  It does not
touch production files, the production SQLite database or the Telegram Bot
API.  Secrets are never printed: only the model name and status fields are
reported.

Usage (on the host that has the product config)::

    PYTHONPATH=/tmp/virtual-semantic-id:/var/www/admin_bot \
        /var/www/admin_bot/venv/bin/python run_virtual_semantic_stand.py \
        --out /tmp/virtual-semantic-id/evidence \
        --source-commit <worktree-sha>

Exit codes: 0 all properties passed, 1 a property failed, 2 LLM config is
missing/unusable, 3 unexpected runtime error.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path

# Make the stand importable both from the repo (tests/support) and from a /tmp
# copy on the product host (vsim_support).
_HERE = Path(__file__).resolve()
for _path in (_HERE.parent, _HERE.parent.parent):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

try:  # pragma: no cover - path depends on where the script runs
    from tests.support.virtual_semantic import (
        build_product_llm,
        has_product_llm,
        load_product_config_cache,
        model_identity,
    )
    from tests.support.virtual_semantic_scenario import (
        SemanticCase,
        build_intake,
        run_semantic_case,
        seed_identity_directory,
    )
    from tests.support.virtual_telegram_log import start_run
    from tests.support.virtual_telegram_sim import (
        DEFAULT_BUYER,
        DEFAULT_OWNER,
        VirtualParticipant,
        build_stack,
    )
except ImportError:  # pragma: no cover - product-host /tmp layout
    from vsim_support.virtual_semantic import (
        build_product_llm,
        has_product_llm,
        load_product_config_cache,
        model_identity,
    )
    from vsim_support.virtual_semantic_scenario import (
        SemanticCase,
        build_intake,
        run_semantic_case,
        seed_identity_directory,
    )
    from vsim_support.virtual_telegram_log import start_run
    from vsim_support.virtual_telegram_sim import (
        DEFAULT_BUYER,
        DEFAULT_OWNER,
        VirtualParticipant,
        build_stack,
    )

from handlers.shop_votes import setup_shop_votes
from services import shop_votes as votes

BOT_ID = 30000
TARGET_MUTE = 11
TARGET_MEDIA = 12
ACTOR = DEFAULT_BUYER
POLL_SECONDS = 600


class RecordingLLM:
    """Delegate to the real client and keep the raw decision for evidence.

    The proxy changes no behaviour: every call is forwarded unchanged and the
    returned payload is stored only for the local evidence report.
    """

    def __init__(self, client) -> None:
        self.client = client
        self.calls: list[dict] = []
        self.current_case = ""

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        started = time.monotonic()
        raw = await self.client.generate_background(
            messages, purpose=purpose, deadline=deadline,
            max_attempts=max_attempts)
        self.calls.append({
            "case": self.current_case,
            "purpose": str(purpose or ""),
            "duration_ms": int((time.monotonic() - started) * 1000),
            "out_chars": len(raw),
            "raw": raw,
        })
        return raw


def _people() -> list[VirtualParticipant]:
    return [
        VirtualParticipant(DEFAULT_OWNER, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(DEFAULT_BUYER, "member", first_name="Покупатель",
                           username="buyer"),
        VirtualParticipant(TARGET_MUTE, "member", first_name="U11",
                           username="u11"),
        VirtualParticipant(TARGET_MEDIA, "member", first_name="U12",
                           username="u12"),
        VirtualParticipant(13, "member", first_name="U13", username="u13"),
        VirtualParticipant(BOT_ID, "bot", first_name="Бот",
                           username="adminbot"),
    ]


def _cases(price: int) -> list[SemanticCase]:
    return [
        SemanticCase(
            case_id="mute",
            text="замуть U11 на час",
            actor=ACTOR,
            capability="mute",
            duration_seconds=3600,
            target_user_id=TARGET_MUTE,
            final_status="restricted",
            permissions={"can_send_messages": False},
            price=price,
            yes_voters=(ACTOR, 12, 13),
        ),
        SemanticCase(
            case_id="media_restrict",
            text="запрети U12 отправлять медиа на неделю",
            actor=ACTOR,
            capability="media_restrict",
            duration_seconds=604800,
            target_user_id=TARGET_MEDIA,
            final_status="restricted",
            permissions={"can_send_messages": True,
                         "can_send_photos": False,
                         "can_send_videos": False},
            price=price,
            yes_voters=(ACTOR, 11, 13),
        ),
        SemanticCase(
            case_id="media_allow",
            text="сними запрет медиа с U12",
            actor=ACTOR,
            capability="media_allow",
            target_user_id=TARGET_MEDIA,
            final_status="member",
            permissions={"can_send_messages": True,
                         "can_send_photos": True},
            price=price,
            yes_voters=(ACTOR, 11, 13),
        ),
    ]


def _set_policy() -> None:
    policy = votes.VotePolicy(poll_seconds=POLL_SECONDS, quorum=0)
    votes.vote_policy = lambda *a, **k: policy
    import services.shop_vote_lifecycle as lifecycle_module
    lifecycle_module.vote_policy = lambda *a, **k: policy


def _git_head(cwd: str) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", cwd, "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=15, check=False)
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _write_transcript(directory: Path, *, model: str, source_commit: str,
                      product_commit: str, price: int, verdict: str,
                      results: list, llm_calls: list) -> None:
    by_case: dict[str, list[dict]] = {}
    for call in llm_calls:
        by_case.setdefault(str(call.get("case") or ""), []).append(call)
    lines = [
        "# Виртуальный семантический стенд",
        "",
        f"- Источник (worktree): {source_commit or 'n/a'}",
        f"- Продуктовый код на хосте: {product_commit or 'n/a'}",
        f"- Модель: {model}",
        f"- Цена сценария: {price} XTR (0 = бесплатная авторизация)",
        f"- Итог: {verdict}",
        "",
        "Стенд: настоящий Dispatcher/сервисы/интент/цены/голосование/эффект/"
        "SQLite. Виртуальны только Telegram и расположение БД. LLM — реальный "
        "продуктовый клиент из hot-конфига.",
        "",
    ]
    for result in results:
        record = result.record
        lines.append(f"## {record['case_id']}: «{record['text']}»")
        for call in by_case.get(record["case_id"], []):
            raw = " ".join(str(call.get("raw") or "").split())
            lines.append(
                f"- LLM ({call.get('duration_ms')} мс): {raw[:600]}")
        preview = record.get("preview") or {}
        lines.append(
            "- Разобрано продуктом: capability={} duration={} target={} "
            "price={} ({}).".format(
                preview.get("capability"), preview.get("duration_seconds"),
                preview.get("target_user_id"), preview.get("price_xtr"),
                "бесплатно" if preview.get("free") else "платно"))
        confirm = record.get("confirm") or {}
        lines.append(
            f"- Подтверждение: {confirm.get('status')} "
            f"order={confirm.get('order_id')} "
            f"free_authorized={confirm.get('free_authorized')}.")
        vote = record.get("vote_result") or {}
        lines.append(
            "- Голосование: state={} yes={} no={} approved={} "
            "effect={}/{}.".format(
                vote.get("state"), vote.get("yes"), vote.get("no"),
                vote.get("approved"), vote.get("effect_capability"),
                vote.get("effect_state")))
        state = record.get("target_state") or {}
        lines.append(
            "- Виртуальный Telegram: status={} until={} permissions={}.".format(
                state.get("status"), state.get("until_date"),
                {k: v for k, v in (state.get("permissions") or {}).items()
                 if v is False} or "все отправки разрешены"))
        order = record.get("order") or {}
        ledger = record.get("ledger") or {}
        lines.append(
            "- Заказ: {} ({}); ledger entries={} sum={} balance={}.".format(
                order.get("status"), order.get("financial_state"),
                ledger.get("entries"), ledger.get("order_sum_xtr"),
                ledger.get("balance_xtr")))
        lines.append(f"- Свойство: {'PASS' if result.ok else 'FAIL'}")
        if record.get("fail"):
            lines.append(f"- Причина отказа: {record['fail']}")
        lines.append("")
    (directory / "transcript.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")


async def _run(args) -> int:
    out = Path(args.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    product_repo = args.product_repo or str(Path(__file__).resolve().parent)
    product_commit = args.product_commit or _git_head(product_repo)

    if args.skip_llm:
        return 2
    # Read-only product hot config; .env/settings remain the fallback.
    cache = await load_product_config_cache()
    if not has_product_llm():
        print("config_missing: real LLM configuration is unavailable")
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:      # noqa: BLE001 - process ends
                pass
        return 2
    client = build_product_llm()
    model_name = str(model_identity(client).get("model") or "")

    _set_policy()
    people = _people()
    cases = _cases(int(args.price))
    recording = RecordingLLM(client)
    version = {
        "commit": str(args.source_commit or ""),
        "product_commit": product_commit,
        "product_repo": product_repo,
        "dirty": None,
    }
    run = start_run(
        scenario="virtual-semantic-stand",
        seed=int(args.seed),
        config={
            "mode": "semantic",
            "model": model_name,
            "price_xtr": int(args.price),
            "chat_size": len(people),
            "poll_seconds": POLL_SECONDS,
            "participants": [p.__dict__ for p in people],
            "phrases": [c.text for c in cases],
        },
        expected=("natural phrase -> real LLM capability/duration/target -> "
                  "checkout -> native vote -> moderation effect -> order/ledger"),
        version=version,
        root=out,
    )
    stack = None
    results = []
    runtime_error = ""
    try:
        stack = await build_stack(
            Path(args.workdir), price=int(args.price),
            member_count=len(people), participants=people,
            seed=int(args.seed), strict=True)
        run.attach_session(stack.session)
        stack.run_log = run
        await seed_identity_directory(stack, people)
        # The semantic stand has no Observer: its participant messages are
        # recorded as virtual ingress, not faked into the product DB.

        intake = build_intake(stack, recording)
        setup_shop_votes(intake=intake, lifecycle=stack.lifecycle)

        for case in cases:
            recording.current_case = case.case_id
            before = len(recording.calls)
            result = await run_semantic_case(
                stack, intake, run, case,
                actor_name=f"U{case.actor}")
            results.append(result)
            for call in recording.calls[before:]:
                run.event(
                    "llm_call", source="product_semantic",
                    stage="shop_moderation_intent",
                    model=model_name, status="ok",
                    summary=(f"purpose={call['purpose']}; "
                             f"out_chars={call['out_chars']}; "
                             f"case={call['case']}"))
                print(f"llm: case={call['case']} "
                      f"duration_ms={call['duration_ms']} "
                      f"out_chars={call['out_chars']}")
        verdict = ("PASS" if all(check["ok"] for check in run.checks)
                   else "FAIL")
        run.finish(verdict, virtual_state=stack.session.export_state())
    except Exception as exc:      # noqa: BLE001 - honest runtime failure
        runtime_error = f"{exc.__class__.__name__}: {exc}"
        run.error(runtime_error)
        run.finish("FAIL", virtual_state=(
            stack.session.export_state() if stack is not None else None))
    finally:
        if stack is not None:
            await stack.close()
        try:
            await client.close()
        except Exception:      # noqa: BLE001 - teardown only
            pass
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:      # noqa: BLE001 - teardown only
                pass

    directory = run.directory
    report = {
        "run_id": run.run_id,
        "directory": str(directory),
        "source_commit": str(args.source_commit or ""),
        "product_commit": product_commit,
        "product_repo": product_repo,
        "model": model_name,
        "price_xtr": int(args.price),
        "runtime_error": runtime_error,
        "verdict": ("FAIL" if runtime_error else
                    ("PASS" if all(c["ok"] for c in run.checks) else "FAIL")),
        "checks": list(run.checks),
        "llm_calls": [
            {k: v for k, v in call.items() if k != "raw"}
            for call in recording.calls
        ],
        "cases": [
            {
                "case_id": item.case_id,
                "text": item.text,
                "ok": item.ok,
                "record": item.record,
            }
            for item in results
        ],
    }
    (directory / "semantic_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True,
                   default=str) + "\n",
        encoding="utf-8")
    _write_transcript(
        directory, model=model_name,
        source_commit=str(args.source_commit or ""),
        product_commit=product_commit, price=int(args.price),
        verdict=report["verdict"], results=results,
        llm_calls=recording.calls)

    for item in results:
        preview = item.record.get("preview") or {}
        print(f"case={item.case_id} ok={item.ok} "
              f"capability={preview.get('capability')} "
              f"duration={preview.get('duration_seconds')} "
              f"target={preview.get('target_user_id')} "
              f"order={(item.record.get('order') or {}).get('status')}")
    failed = [c["name"] for c in run.checks if not c["ok"]]
    print(f"run={directory.name} verdict={report['verdict']} "
          f"checks={len(run.checks)} failed={failed}")
    print(f"evidence={directory}")
    if runtime_error:
        print(f"runtime_error={runtime_error}")
        return 3
    return 0 if report["verdict"] == "PASS" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True,
                        help="evidence root (a run directory is created)")
    parser.add_argument("--workdir", default="/tmp",
                        help="temporary SQLite directory for this run")
    parser.add_argument("--price", type=int, default=0,
                        help="moderation price in XTR (0 = free)")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--source-commit", default="",
                        help="worktree commit that produced this script")
    parser.add_argument("--product-repo", default="",
                        help="product checkout whose code is executed")
    parser.add_argument("--product-commit", default="",
                        help="explicit product commit (else git HEAD)")
    parser.add_argument("--skip-llm", action="store_true",
                        help="prove config detection without calling a model")
    args = parser.parse_args(argv)
    return asyncio.run(_run(args))


if __name__ == "__main__":
    sys.exit(main())
