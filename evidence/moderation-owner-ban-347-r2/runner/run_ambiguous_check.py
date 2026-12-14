#!/usr/bin/env python3
"""Focused ambiguous-target observation on the exact candidate.

Not a new acceptance harness: it reuses the same virtual stand and real
product path to check whether an ambiguous display name asks a clarification
or produces a false claim.  No product code is changed.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
import traceback
from pathlib import Path
from typing import Any

sys.path.insert(0, "/tmp/opencode")
import run_owner_ban as base  # noqa: E402

from services.shop_catalog import MappingSettings, ShopCatalog  # noqa: E402
from tests.support.virtual_semantic import session_semantics  # noqa: E402
from tests.support.virtual_telegram_log import start_run  # noqa: E402


async def run(args) -> dict[str, Any]:
    from config.settings import settings

    owner = int(settings.ADMIN_USER_ID)
    report: dict[str, Any] = {
        "scenario": "owner-ambiguous-target-focused",
        "commit": args.commit,
        "product_root": args.product_root,
        "owner_id_sha256": hashlib.sha256(str(owner).encode()).hexdigest(),
        "checks": [],
        "cases": [],
    }
    cache = await base.load_product_config_cache()
    report["has_llm"] = base.has_product_llm()
    if not report["has_llm"]:
        report["verdict"] = "FAIL"
        report["error"] = "no product LLM configuration"
        return report
    client = base.build_product_llm()
    llm = base.RecordingLLM(client)
    report["model"] = base.model_identity(client)
    tiers = [
        {"duration_seconds": 600, "price_xtr": 75, "label": "10 минут"},
        {"duration_seconds": 1800, "price_xtr": 75, "label": "30 минут"},
        {"duration_seconds": 3600, "price_xtr": 75, "label": "1 час"},
        {"indefinite": True, "price_xtr": 75, "label": "Бессрочно"},
    ]
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.price_xtr": 75,
        "shop.products.moderation.tiers": tiers,
    }))
    work = Path(args.workdir).expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    sem = await base.build_stand(work, owner, llm, catalog=catalog,
                                 initial_star_balances={7301: 10000,
                                                        7302: 10000})
    run_root = Path(args.run_root).expanduser().resolve()
    run_root.mkdir(parents=True, exist_ok=True)
    run = start_run(
        scenario="owner-ambiguous-target-focused", seed=args.seed,
        config={"mode": "semantic", "model": report["model"]},
        expected="ambiguous 'Тони' -> clarification, no false ban claim",
        version={"commit": args.commit, "product_root": args.product_root},
        root=run_root)
    run.attach_session(sem.stack.session)
    sem.stack.run_log = run
    report["run_dir"] = str(run.directory)
    report["run_id"] = run.run_id
    try:
        base.set_vote_policy()
        sem.llm.case = "ambiguous_two_toni"
        before = sem.bot_messages_count()
        before_rich = len(sem.stack.session.rich_messages)
        await sem.send_text(owner, "Бот, забань Тони на час", run_log=run)
        replies = base._messages_between(sem, before, before_rich)
        panel = sem.panel_session(owner)
        session_id = str(getattr(panel, "intake_session_id", "") or "")
        snapshot = (sem.session_snapshot_by_id(owner, session_id)
                    if session_id else sem.session_snapshot(owner))
        observed = session_semantics(snapshot)
        report["observed"] = observed
        report["replies"] = [{"message_id": m.get("message_id"),
                              "text": m.get("text"),
                              "buttons": base._buttons(m)} for m in replies]
        report["orders"] = [
            base._order_snapshot(o)
            for o in sem.stack.shop_store.list_by_user(owner)]
        report["toni_states"] = {
            "7101": base._member_state(sem, 7101),
            "7102": base._member_state(sem, 7102),
        }
        text = " ".join(str(m.get("text") or "") for m in replies)
        report["reply_text"] = text
        # The claim under test: no preview/order, and a user-facing reply must
        # ask which Тони, not assert that "Тони" was banned.
        false_claim = ("бан" in text.lower()
                       and "тони" in text.lower()
                       and observed.get("state") != "preview")
        asks = ("кого" in text.lower() or "уточн" in text.lower()
                or "несколько" in text.lower()
                or "какой" in text.lower())
        report["asks_clarification"] = bool(asks)
        report["false_ban_claim"] = bool(false_claim)
        report["checks"] = [
            {"name": "no_order", "ok": not report["orders"],
             "actual": report["orders"]},
            {"name": "no_effect", "ok": all(
                s.get("status") == "member"
                for s in report["toni_states"].values()),
             "actual": report["toni_states"]},
            {"name": "asks_clarification", "ok": bool(asks),
             "actual": text},
            {"name": "no_false_ban_claim", "ok": not false_claim,
             "actual": text},
        ]
        report["verdict"] = ("PASS" if all(c["ok"] for c in report["checks"])
                             else "FAIL")
        run.finish(report["verdict"],
                   virtual_state=sem.stack.session.export_state())
        return report
    except Exception as exc:  # noqa: BLE001
        report["error"] = f"{exc.__class__.__name__}: {exc}"
        report["traceback"] = traceback.format_exc()
        report["verdict"] = "FAIL"
        return report
    finally:
        report["calls"] = llm.calls
        try:
            await asyncio.sleep(0.3)
        except Exception:
            pass
        try:
            await sem.close()
        except Exception:
            pass
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:
                pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--product-root", required=True)
    parser.add_argument("--workdir", required=True)
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--seed", type=int, default=90)
    args = parser.parse_args()
    try:
        report = asyncio.run(run(args))
    except Exception as exc:  # noqa: BLE001
        report = {"verdict": "FAIL",
                  "error": f"{exc.__class__.__name__}: {exc}",
                  "traceback": traceback.format_exc()}
    Path(args.out).write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8")
    print(json.dumps({"verdict": report.get("verdict"),
                      "failed": [c["name"] for c in report.get("checks", [])
                                 if not c["ok"]],
                      "reply": report.get("reply_text", ""),
                      "calls": len(report.get("calls", [])),
                      "run": report.get("run_dir")}, ensure_ascii=False))
    return 0 if report.get("verdict") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
