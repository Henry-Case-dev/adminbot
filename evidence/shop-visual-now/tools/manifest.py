"""Build the compact evidence manifest from the actual run directories.

Usage: ``python evidence/shop-visual-now/tools/manifest.py <candidate> <tree>``
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path("/scratch/evidence/virtual-telegram-sim")
OUT = Path(__file__).resolve().parents[1] / "manifest.json"

#: scenario -> (before run id, after run id, rendered html stem)
RUNS = {
    "home_cards_prompts": (
        "vtsim-20261212T140309Z-shop-visual-home-cards-prompts-9c80f8",
        "vtsim-20261212T144508Z-shop-visual-home-cards-prompts-087b32",
        "home-cards-prompts",
    ),
    "personality_checkout": (
        "vtsim-20261212T140309Z-shop-visual-personality-checkout-982ac5",
        "vtsim-20261212T144508Z-shop-visual-personality-checkout-1bff4a",
        "personality-checkout",
    ),
    "personality_vote_preview": (
        "vtsim-20261212T140310Z-shop-visual-personality-vote-preview-7ddda9",
        "vtsim-20261212T144509Z-shop-visual-personality-vote-preview-1c39fa",
        "personality-vote-preview",
    ),
    "lists_terminal": (
        "vtsim-20261212T140310Z-shop-visual-lists-terminal-686fb1",
        "vtsim-20261212T144509Z-shop-visual-lists-terminal-7420a8",
        "lists-terminal",
    ),
    "owner_free_moderation_preview": (
        "vtsim-20261212T140310Z-shop-visual-owner-free-moderation-preview-ae8683",
        "vtsim-20261212T144510Z-shop-visual-owner-free-moderation-preview-6cb852",
        "owner-free-moderation-preview",
    ),
    "cancel_state": (
        None,
        "vtsim-20261212T144510Z-shop-visual-cancel-state-3ad2e2",
        "cancel-state",
    ),
}


def _run_summary(run_id: str | None) -> dict | None:
    if not run_id:
        return None
    directory = ROOT / run_id
    summary_path = directory / "summary.json"
    meta_path = directory / "run.json"
    events_path = directory / "events.jsonl"
    if not directory.is_dir():
        return {"run_id": run_id, "missing": True}
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    summary = (json.loads(summary_path.read_text(encoding="utf-8"))
               if summary_path.exists() else {})
    types: dict[str, int] = {}
    checks: list[dict] = []
    if events_path.exists():
        for line in events_path.read_text(encoding="utf-8").splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = str(event.get("type") or "")
            types[kind] = types.get(kind, 0) + 1
            if kind == "check":
                checks.append(event.get("data") or {})
    return {
        "run_id": run_id,
        "directory": str(directory),
        "scenario": meta.get("scenario"),
        "seed": meta.get("seed"),
        "version": meta.get("version"),
        "verdict": summary.get("verdict"),
        "checks": len(checks),
        "failed_checks": [c for c in checks if not c.get("ok")],
        "event_types": dict(sorted(types.items())),
    }


def main() -> int:
    candidate = sys.argv[1] if len(sys.argv) > 1 else ""
    tree = sys.argv[2] if len(sys.argv) > 2 else ""
    product = sys.argv[3] if len(sys.argv) > 3 else candidate
    product_tree = sys.argv[4] if len(sys.argv) > 4 else ""
    scenarios = {}
    for name, (before, after, stem) in RUNS.items():
        scenarios[name] = {
            "before": _run_summary(before),
            "after": _run_summary(after),
            "render_before_html": f"render/final/before/{stem}.html",
            "render_after_html": f"render/final/after/{stem}.html",
            "shots_before": f"shots/final/before/{stem}",
            "shots_after": f"shots/final/after/{stem}",
        }
    payload = {
        "task": "SHOP-NATIVE-PANEL-01",
        "lane": "visual-revision-telegram",
        "base_commit": "012e9d9a7d3d590ded8e5444007676f3534d83b2",
        "base_parent": "05658eb1bd3893fe354ae8c45d9f7213f6a9d743",
        "candidate_commit": candidate,
        "candidate_tree": tree,
        "product_commit": product,
        "product_tree": product_tree,
        "changed_product_file": "services/shop_panel.py",
        "reviewer_r2_fixes": "evidence/shop-visual-now/reviewer-r2-fixes.md",
        "observation_extension": [
            "tests/support/virtual_telegram_sim.py (record edits + keyboards)",
            "tools/virtual_sim_viewer/model.py (render model)",
            "tools/virtual_sim_viewer/render.py (read-only keyboard CSS)",
        ],
        "observation_extension_owner": "sole viewer owner; frozen 1e6eb1a keyboard extension; not edited by this lane",
        "probe": "tests/test_shop_visual_now.py",
        "run_root": str(ROOT),
        "scenarios": scenarios,
        "known_rendering_limits": [
            "Headless Chromium in this container has no emoji font; emoji and "
            "⭐ appear as tofu boxes (□). The produced strings contain the "
            "real emoji; a Telegram client renders them.",
            "The deterministic probe has no product LLM/intake; the vote "
            "preview is rendered by the real catalog + preview_view after a "
            "real tariff callback. Natural-language intake is covered by the "
            "existing semantic stand/tests, not this visual probe.",
            "The shared viewer process is frozen in memory; the static HTML "
            "uses the same viewer renderer with the additive keyboard model "
            "and is used for rendered screenshots.",
        ],
        "retained": [
            "evidence/shop-visual-now/render/final/before/*.html",
            "evidence/shop-visual-now/render/final/after/*.html",
            "evidence/shop-visual-now/shots/final/before/**/*.png",
            "evidence/shop-visual-now/shots/final/after/**/*.png",
            "evidence/shop-visual-now/reviewer-r2-fixes.md",
            "evidence/shop-visual-now/checksums.sha256",
            "shared run dirs under /scratch/evidence/virtual-telegram-sim",
        ],
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    print(OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
