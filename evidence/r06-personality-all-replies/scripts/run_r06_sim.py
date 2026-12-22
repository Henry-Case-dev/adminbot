#!/usr/bin/env python3
"""Run the full R06 rev2 deterministic scenario matrix and write evidence."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from tests.support.r06_real_world import RealR06World  # noqa: E402
from tests.support.r06_personality_scenarios import (  # noqa: E402
    CD_EXTRA, SCENARIO_IDS, run_all_scenarios, scenario_variant_matrix,
)


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(
        ROOT / "plans/features/r06-personality/evidence"))
    ap.add_argument("--variants", default="O,A,B")
    ap.add_argument("--no-cd", action="store_true")
    args = ap.parse_args()
    variants = tuple(v for v in args.variants.split(",") if v)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    async with RealR06World() as world:
        results = await run_all_scenarios(
            world, variants=variants, include_cd=not args.no_cd)
    matrix = scenario_variant_matrix(include_cd=not args.no_cd)
    payload = {
        "spec": "ADMINBOT-R06-PERSONALITY-ALL-REPLIES-SPEC.md rev2",
        "mode": "real Dispatcher/handlers/shop/storage/sender simulation (external model boundary and clock simulated)",
        "total_ids": len(SCENARIO_IDS),
        "declared_variant_runs": len(matrix),
        "actual_runs": len(results),
        "passed": sum(1 for r in results if r.passed),
        "failed": sum(1 for r in results if not r.passed),
        "behavioral_eval_required_ids": sorted({
            r.scenario_id for r in results if r.behavioral_eval_required}),
        "c_d_extra_ids": list(CD_EXTRA),
        "results": [r.as_dict() for r in results],
    }
    (out_dir / "scenario-results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")
    lines = [
        "# R06 rev2 scenario results (real product-route simulation)",
        "",
        f"- IDs: {payload['total_ids']}",
        f"- Variant runs (O/A/B + C/D extras): {payload['actual_runs']}",
        f"- Passed: {payload['passed']} / Failed: {payload['failed']}",
        "- Execution: RealR06World runs real aiogram Dispatcher/routes and",
        "  virtual Telegram sender: Direct, shop panel/payment/worker/vote,",
        "  summary `/summary` handler+real generator, checkup/factcheck/",
        "  search/youtube/web handlers, nostalgia scheduled tick, initiative",
        "  `handle_initiative`, lore/public tool-delivery, free-task",
        "  `DirectiveRunner`, image provider boundary and real SQLite stores;",
        "  only external Telegram/model boundaries and clock are simulated.",
        "- External product LLM: not configured in this container; semantic",
        "  behavioral evaluation is a separate blocked harness, not claimed PASS.",
        "",
        "| ID | Variant | Result | Route | Checks |",
        "|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r.scenario_id} | {r.variant} | "
            f"{'PASS' if r.passed else 'FAIL'} | {r.route} | "
            f"{sum(1 for c in r.checks if c.ok)}/{len(r.checks)} |")
    (out_dir / "scenario-results.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({k: payload[k] for k in (
        "total_ids", "actual_runs", "passed", "failed")},
        ensure_ascii=False))
    return 0 if payload["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
