#!/usr/bin/env python3
"""Write identity/checks/hashes for the 349 visual evidence package."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

OUT = Path(__file__).resolve().parents[1]
PRODUCT = Path(__file__).resolve().parents[3]
OWN = "evidence/moderation-release-integration-349/"
HEAD = "574df719dcb18626f828e258c708552105e5e026"
VERSION = "2.58.348"
WORKTREE = "/scratch/worktrees/b09e23f3a1543f6e/MODERATION-RELEASE-INTEGRATION-349-EXEC"
BRANCH = "evidence/moderation-release-integration-349"


def git(*args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(PRODUCT), *args], text=True).strip()


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    head = git("rev-parse", "HEAD")
    tree = git("rev-parse", "HEAD^{tree}")
    if head != HEAD:
        raise SystemExit(f"unexpected HEAD {head}")
    status_lines = git("status", "--porcelain", "--untracked-files=all").splitlines()
    foreign = [line for line in status_lines
               if not line[3:].strip().startswith(OWN)]
    if foreign:
        raise SystemExit(f"foreign worktree changes: {foreign[:10]}")

    panel = json.loads((OUT / "panel/cards.json").read_text("utf-8"))
    panel_checks = json.loads((OUT / "panel/checks.json").read_text("utf-8"))
    moderation = json.loads((OUT / "moderation/cards.json").read_text("utf-8"))
    moderation_checks = json.loads(
        (OUT / "moderation/pw/checks.json").read_text("utf-8"))
    ban = json.loads((OUT / "moderation/ban_unban/cards.json").read_text("utf-8"))
    ban_checks = json.loads(
        (OUT / "moderation/ban_unban/checks.json").read_text("utf-8"))
    web = json.loads((OUT / "web/json/results.json").read_text("utf-8"))
    bu = json.loads(
        (OUT / "web/browser_use/results.json").read_text("utf-8"))
    src = json.loads((OUT / "source_equivalence.json").read_text("utf-8"))

    key_files = {
        path: info["new_sha256"] for path, info in src["key_files"].items()
    }
    identity = {
        "schema": "moderation-release-integration-349/identity/v1",
        "role": "non-author visual evidence executor",
        "evidence_scope": "NEW evidence/moderation-release-integration-349/** only",
        "worktree": WORKTREE,
        "branch": BRANCH,
        "candidate": head,
        "candidate_tree": tree,
        "version": VERSION,
        "product_version_source": "config/settings.py APP_VERSION",
        "product_surface": ("product/tests/workflow/production read-only; no deploy; "
                            "no real Telegram/Stars/owner browser"),
        "key_product_file_sha256": key_files,
        "source_equivalence": "source_equivalence.json",
        "not_official_client": True,
        "engines": {
            "panel_and_ban_playwright": panel_checks.get("chromium_version"),
            "moderation_playwright": moderation_checks.get("chromium_version"),
            "web_playwright": web.get("browser"),
            "web_browser_use": bu.get("driver"),
        },
        "outputs": {
            "panel": {
                "cards": len(panel["cards"]),
                "widths": [360, 1024],
                "scenarios": panel_checks.get("counts", {}).get("scenarios"),
                "passed": panel_checks.get("counts", {}).get("passed"),
                "state_assertions": len(panel.get("state_assertions", [])),
                "screenshots": panel_checks.get("counts", {}).get("screenshots"),
                "checks": "panel/checks.json",
                "cards_json": "panel/cards.json",
            },
            "moderation": {
                "cards": len(moderation["cards"]),
                "widths": [360, 1024],
                "checks": moderation_checks.get("counts"),
                "screenshots": moderation_checks.get("counts", {}).get("screenshots"),
                "cards_json": "moderation/cards.json",
                "checks_json": "moderation/pw/checks.json",
            },
            "moderation_ban_unban": {
                "cards": len(ban["cards"]),
                "widths": [360, 1024],
                "checks": ban_checks.get("counts"),
                "screenshots": ban_checks.get("counts", {}).get("screenshots"),
                "cards_json": "moderation/ban_unban/cards.json",
                "checks_json": "moderation/ban_unban/checks.json",
            },
            "web_playwright": {
                "runs": len(web.get("runs", [])),
                "verdict": web.get("verdict"),
                "aggregate": web.get("aggregate"),
                "results": "web/json/results.json",
            },
            "web_browser_use": {
                "runs": len(bu.get("runs", [])),
                "verdict": bu.get("verdict"),
                "aggregate": bu.get("aggregate"),
                "results": "web/browser_use/results.json",
                "raw_exec_log": "web/browser_use/raw_exec_log.json",
                "screenshots": len([
                    p for p in (OUT / "web/browser_use").glob("*.png")
                ]),
            },
        },
        "fixes_verified": {
            "B1_tier_priced_avatar_first_confirm": (
                "panel/cards.json -> scenarios.avatar-member-tiered-confirm / "
                "avatar-owner-tiered-confirm: first click of rendered preview "
                "callback sp:c:<token>:15:<fp> proceeds without stale warning, "
                "member 1x 15★ invoice + awaiting_payment order, owner 0 invoices "
                "+ authorized_unpaid/admin_bypass; stale price/tier/term "
                "negatives rejected with 0 orders/invoices; cancel 0 order/invoice."
            ),
            "B2_independent_browser_use_web_refusal": (
                "web/browser_use/results.json + raw_exec_log.json + 6 raw PNGs: "
                "Browser Use drove its own Chromium on main 1280, main 390 and "
                "compact 390; canonical task_schedule_unreachable notice matches "
                "response, no overflow/tokens, order quoted/payment null, 0 "
                "invoices/ledger, balance 0. PASS 3/3."
            ),
        },
        "honest_gaps": [
            "Local Chromium reconstructions of Telegram cards; not the official Telegram client.",
            "No real Telegram delivery, real Stars payment or production deploy.",
            "Panel uses virtual Telegram transport (FakeBot/FakeCallback/FakeMessage) with real handlers/service/SQLite.",
            "Web stand simulates external Telegram/Stars/settings storage and task planner (LLM); product app/routers/service/store/catalog/ACL are real.",
            "Whole-media moderation cards use existing real-L1 S5 p2 facts (2.58.346) rendered by current 574 code; no new live LLM run on 574.",
            "Unban preview/result reuse existing captured product evidence with current intake_view/hash verification; finite/indefinite ban previews are fresh on 574.",
            "Local HTML shows ⭐ as ★ due to container emoji font; captured product JSON keeps ⭐.",
        ],
    }
    (OUT / "IDENTITY.json").write_text(
        json.dumps(identity, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    (OUT / "identity.txt").write_text(
        "\n".join([
            "MODERATION-RELEASE-INTEGRATION-01 (349) — identity",
            f"candidate (integration product): {head}",
            f"candidate tree: {tree}",
            f"version: {VERSION}",
            f"worktree: {WORKTREE}",
            f"branch: {BRANCH}",
            "product edits: none (read-only); evidence write scope: evidence/moderation-release-integration-349/**",
            "not official Telegram client; no real Telegram/Stars/deploy",
            "",
        ]),
        encoding="utf-8")
    (OUT / "checks/product_identity.txt").write_text(
        "\n".join([f"{sha}:{path}" for path, sha in sorted(key_files.items())])
        + "\n",
        encoding="utf-8")
    commands = f"""# Exact commands for MODERATION-RELEASE-INTEGRATION-349 visual evidence
cd {WORKTREE}

# 1. Scope 3 Telegram panel (tier-priced avatar + task confirm/cancel/result)
PYTHONDONTWRITEBYTECODE=1 ADMINBOT_SKIP_DOTENV=1 TMPDIR=/tmp/opencode/panel-probe-349 PYTHONPATH=$PWD \\
  /scratch/oc-abvenv312/bin/python evidence/moderation-release-integration-349/scripts/build_panel_cards.py
PYTHONDONTWRITEBYTECODE=1 \\
  /scratch/oc-abvenv312/bin/python evidence/moderation-release-integration-349/scripts/render_panel.py

# 2. Scope 1 moderation media-scope cards (whole/photo-only/photo+video preview/confirm/result)
PYTHONDONTWRITEBYTECODE=1 ADMINBOT_SKIP_DOTENV=1 TMPDIR=/tmp/opencode/panel-probe-349 PYTHONPATH=$PWD \\
  /scratch/oc-abvenv312/bin/python evidence/moderation-release-integration-349/scripts/build_moderation_cards.py
PYTHONDONTWRITEBYTECODE=1 \\
  /scratch/oc-abvenv312/bin/python evidence/moderation-release-integration-349/scripts/render_moderation.py

# 3. Scope 1 ban/unban cards
PYTHONDONTWRITEBYTECODE=1 ADMINBOT_SKIP_DOTENV=1 PYTHONPATH=$PWD \\
  /scratch/oc-abvenv312/bin/python evidence/moderation-release-integration-349/scripts/build_owner_ban_cards.py
PYTHONDONTWRITEBYTECODE=1 \\
  /scratch/oc-abvenv312/bin/python evidence/moderation-release-integration-349/scripts/render_ban_cards.py

# 4. Scope 2 Web/Mini App Playwright refusal state (main 320/390/1280, compact 390)
rm -rf /tmp/opencode/mod-349-web-root && mkdir -p /tmp/opencode/mod-349-web-root
PYTHONDONTWRITEBYTECODE=1 ADMINBOT_SKIP_DOTENV=1 \\
  /scratch/oc-abvenv312/bin/python evidence/moderation-release-integration-349/scripts/web_stand.py \\
  --worktree $PWD --root /tmp/opencode/mod-349-web-root --port 48449 > evidence/moderation-release-integration-349/checks/web_stand.txt 2>&1 &
PYTHONDONTWRITEBYTECODE=1 \\
  /scratch/oc-abvenv312/bin/python evidence/moderation-release-integration-349/scripts/web_run.py \\
  --base http://127.0.0.1:48449 --root /tmp/opencode/mod-349-web-root
# stop stand, clean /tmp/opencode/mod-349-web-root

# 5. Scope 2 mandatory independent Browser Use refusal state (fresh stand port 48450)
rm -rf /tmp/opencode/mod-349-web-root && mkdir -p /tmp/opencode/mod-349-web-root
PYTHONDONTWRITEBYTECODE=1 ADMINBOT_SKIP_DOTENV=1 \\
  /scratch/oc-abvenv312/bin/python evidence/moderation-release-integration-349/scripts/web_stand.py \\
  --worktree $PWD --root /tmp/opencode/mod-349-web-root --port 48450 > evidence/moderation-release-integration-349/checks/web_stand_bu.txt 2>&1 &
# inside Browser Use browser_exec (Code Mode), with helpers global:
#   path = "<worktree>/evidence/moderation-release-integration-349/scripts/browser_use_web_scenario.py"
#   g = dict(globals()); g["__name__"] = "mod349_bu_scenario"
#   exec(compile(open(path, encoding="utf-8").read(), path, "exec"), g)
#   print(json.dumps(g["run_scenario"](), ensure_ascii=False, indent=2))
# saved raw result: web/browser_use/results.json, web/browser_use/raw_exec_log.json

# 6. Source equivalence / identity / hashes
PYTHONDONTWRITEBYTECODE=1 \\
  /scratch/oc-abvenv312/bin/python evidence/moderation-release-integration-349/scripts/source_equivalence.py
PYTHONDONTWRITEBYTECODE=1 \\
  /scratch/oc-abvenv312/bin/python evidence/moderation-release-integration-349/scripts/finalize_evidence.py

# 7. Worktree cleanliness: only evidence/moderation-release-integration-349/** changed
git status --porcelain --untracked-files=all | grep -v '^?? evidence/moderation-release-integration-349/'
"""
    (OUT / "checks/commands.txt").write_text(commands, encoding="utf-8")

    # SHA256SUMS over all files except SHA256SUMS itself (and no pycache)
    files = sorted(
        p for p in OUT.rglob("*")
        if p.is_file() and p.name != "SHA256SUMS"
        and "__pycache__" not in p.parts)
    lines = [f"{sha(p)}  {p.relative_to(OUT).as_posix()}" for p in files]
    (OUT / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({
        "candidate": head,
        "candidate_tree": tree,
        "files_hashed": len(files),
        "foreign_status_lines": len(foreign),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
