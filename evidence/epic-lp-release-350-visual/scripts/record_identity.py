#!/usr/bin/env python3
"""Record exact candidate/tree/product/UI hashes for this evidence package."""
from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parents[1]
RELEASE = "960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d"
PRODUCT = "8046e01ad2fad570649790e4c6afbca259930318"
PRODUCT_TREE = "4fb3ff7243f0623f17539c45dd32cf70ed1d3d28"
RELEASE_TREE = "c885277d53b03e629f66026a45f2de7ae50046b2"
FILES = [
    "web/app.js", "web/index.html", "web/static/app.css",
    "web/api/shop.py", "services/shop_commercial_display.py",
    "services/shop_panel.py", "handlers/shop_panel.py",
    "services/shop_moderation_intake.py",
    "services/shop_moderation_intent.py",
    "services/shop_vote_lifecycle.py",
    "services/shop_catalog.py", "services/shop_service.py",
    "services/shop_orders.py", "services/direct_chat_service.py",
    "services/shop_avatar.py",
]


def git(*args: str) -> str:
    return subprocess.check_output(["git", "-C", str(ROOT), *args],
                                   text=True).strip()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    status = git("status", "--short").splitlines()
    product_diff = git(
        "diff", "--name-only", PRODUCT, "HEAD", "--", ".", ":!evidence/**")
    product_diff_wt = git(
        "diff", "--name-only", PRODUCT, "--", ".", ":!evidence/**")
    hashes = {}
    lines = []
    for rel in FILES:
        path = ROOT / rel
        digest = sha256(path)
        hashes[rel] = digest
        lines.append(f"{digest}  {rel}")
    data = {
        "task": "EPIC-LP-RELEASE-350-01 non-authoring visual evidence executor",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "worktree": str(ROOT),
        "branch": git("branch", "--show-current"),
        "release_candidate": RELEASE,
        "release_candidate_tree_expected": RELEASE_TREE,
        "release_candidate_tree_actual": git("rev-parse", RELEASE + "^{tree}"),
        "head_commit_at_run": git("rev-parse", "HEAD"),
        "head_tree_at_run": git("rev-parse", "HEAD^{tree}"),
        "code_candidate": PRODUCT,
        "code_candidate_tree_expected": PRODUCT_TREE,
        "code_candidate_tree_actual": git("rev-parse", PRODUCT + "^{tree}"),
        "product_diff_vs_code_candidate_commit": product_diff.splitlines(),
        "product_diff_vs_code_candidate_worktree": product_diff_wt.splitlines(),
        "status_short_at_identity_time": status,
        "product_ui_file_sha256": hashes,
        "note": "Only new evidence/epic-lp-release-350-visual/** and doc typo "
                "fixes under evidence/epic-lp-release-350-01/** were changed "
                "by this executor; product code/tests/workflow/production "
                "were not modified. Release candidate 960994a0f adds only the "
                "epic-lp-release-350-01 evidence package on top of code "
                "candidate 8046e01ad.",
    }
    (OUT / "identity.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    (OUT / "checks" / "identity.txt").write_text(
        "\n".join([
            f"release_candidate={RELEASE}",
            f"release_candidate_tree={data['release_candidate_tree_actual']}",
            f"code_candidate={PRODUCT}",
            f"code_candidate_tree={data['code_candidate_tree_actual']}",
            f"head_commit_at_run={data['head_commit_at_run']}",
            f"head_tree_at_run={data['head_tree_at_run']}",
            f"branch={data['branch']}",
            f"product_diff_vs_code_candidate_commit={product_diff!r}",
            f"product_diff_vs_code_candidate_worktree={product_diff_wt!r}",
            "product_ui_file_sha256:",
            *lines,
        ]) + "\n", encoding="utf-8")
    print("IDENTITY_RECORDED", data["release_candidate_tree_actual"],
          len(hashes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
