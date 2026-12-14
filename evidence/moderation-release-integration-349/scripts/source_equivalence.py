#!/usr/bin/env python3
"""Source equivalence and reuse map for candidate 574df719d evidence (349)."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

OUT = Path(__file__).resolve().parents[1]
PRODUCT = Path(__file__).resolve().parents[3]
HEAD = "574df719dcb18626f828e258c708552105e5e026"
OLD_CANDIDATE = "1fa059a40d4d141e78821edc6cba1ba034c58bac"
VERSION = "2.58.348"

KEY_FILES = [
    "config/settings.py",
    "handlers/shop_panel.py",
    "handlers/shop_votes.py",
    "services/shop_panel.py",
    "services/shop_moderation_intake.py",
    "services/shop_moderation_intent.py",
    "services/shop_vote_lifecycle.py",
    "services/shop_vote_effects.py",
    "services/shop_votes.py",
    "services/telegram_markup.py",
    "services/shop_service.py",
    "services/shop_catalog.py",
    "services/shop_orders.py",
    "web/api/shop.py",
    "web/app.js",
    "web/index.html",
    "web/static/app.css",
]


def git(*args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(PRODUCT), *args], text=True).strip()


def git_bytes(*args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(PRODUCT), *args])


def blob(rev: str, path: str) -> str:
    return git("rev-parse", f"{rev}:{path}")


def sha_at(rev: str, path: str) -> str:
    return hashlib.sha256(git_bytes("show", f"{rev}:{path}")).hexdigest()


def file_map(rev_a: str, rev_b: str, paths: list[str]) -> dict:
    out = {}
    for path in paths:
        a = blob(rev_a, path)
        b = blob(rev_b, path)
        out[path] = {
            "old_rev": rev_a,
            "old_blob": a,
            "old_sha256": sha_at(rev_a, path),
            "new_rev": rev_b,
            "new_blob": b,
            "new_sha256": sha_at(rev_b, path),
            "equal": a == b,
            "changed": a != b,
        }
    return out


def main() -> int:
    head = git("rev-parse", "HEAD")
    tree = git("rev-parse", "HEAD^{tree}")
    if head != HEAD:
        raise SystemExit(f"unexpected HEAD {head}")
    old_tree = git("rev-parse", f"{OLD_CANDIDATE}^{{tree}}")
    changes = git("diff", "--name-only", OLD_CANDIDATE, HEAD, "--",
                  "web", "handlers", "services", "config").splitlines()
    key = file_map(OLD_CANDIDATE, HEAD, KEY_FILES)
    source_facts = json.loads(
        (OUT / "source_facts/moderation_s5_p2.json").read_text("utf-8"))
    raw_ban = PRODUCT / "evidence/moderation-owner-ban-347-r2/raw"
    raw_files = {}
    for name in ("full_report.json", "unban_report.json"):
        data = (raw_ban / name).read_bytes()
        raw_files[name] = {
            "path": str((raw_ban / name).relative_to(PRODUCT)),
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
        }
    web_stand = PRODUCT / "evidence/epic-lp-final-release/rendered/_exec/server_stack.py"
    result = {
        "schema": "moderation-release-integration-349/source-equivalence/v1",
        "candidate": head,
        "candidate_tree": tree,
        "version": VERSION,
        "previous_candidate_1fa": OLD_CANDIDATE,
        "previous_candidate_tree": old_tree,
        "changed_product_files_since_1fa": changes,
        "key_files": key,
        "fixes_merged": {
            "B1_avatar_tier_first_confirm": {
                "commit": "19aa819fbb8a5c4c1ce1c1407b312105b28f368a",
                "files": ["handlers/shop_panel.py", "services/shop_panel.py"],
                "verification": "panel/cards.json tier-priced member/owner first click + stale price/tier/term negatives",
            },
            "moderation_media_scope": {
                "commits": [
                    "9b25333a9", "ae9d681db", "c846a2e5b"
                ],
                "files": [
                    "services/shop_moderation_intent.py",
                    "services/shop_moderation_intake.py",
                    "services/shop_vote_lifecycle.py",
                    "services/shop_vote_effects.py",
                    "web/api/shop.py",
                ],
                "verification": "moderation/cards.json whole-media + photo-only + photo-video preview/confirm/result",
            },
            "retention_fix": {
                "commit": "40553fdcc",
                "note": "non-visual ops fix; no UI scope",
            },
        },
        "reuse_and_fresh_render": {
            "fresh_on_exact_candidate_574": [
                "panel/ (tier-priced avatar + task confirm/cancel/result, 13 cards x 2 widths)",
                "moderation/ (whole-media + photo-only + photo-video preview/confirm/result, 9 cards x 2 widths)",
                "moderation/ban_unban/ (fresh finite/indefinite ban previews; unban preview current intake_view verified; unban result existing raw capture)",
                "web/ (Playwright Chromium refusal state main 320/390/1280 + compact 390, avatar modal, 4 runs)",
                "web/browser_use/ (independent Browser Use main 1280, main 390, compact 390 refusal state; 3 runs, 6 screenshots)",
            ],
            "reused_external_inputs": {
                "moderation_s5_p2_real_l1_facts": {
                    "file": "source_facts/moderation_s5_p2.json",
                    "sha256": hashlib.sha256(
                        (OUT / "source_facts/moderation_s5_p2.json").read_bytes()).hexdigest(),
                    "origin": source_facts.get("source_evidence"),
                    "source_hashes": source_facts.get("source_hashes", {}),
                    "note": "Real-L1 S5 p2 facts from earlier moderation-fix-d08e-r3 evidence; rendered by current 574 code; no new live LLM run on 574.",
                },
                "owner_ban_unban_raw_capture": {
                    "existing_evidence": "evidence/moderation-owner-ban-347-r2",
                    "capture_commit": "bf73c1becca6b596aa29f2162d7d90a466c7ce50",
                    "raw_files": raw_files,
                    "used_for": "unban-preview (verified by current intake_view text/buttons equality) and unban-result captured product text; finite/indefinite ban previews freshly rendered on 574",
                },
                "web_stand_infrastructure": {
                    "path": str(web_stand.relative_to(PRODUCT)),
                    "sha256": hashlib.sha256(web_stand.read_bytes()).hexdigest(),
                    "note": "Committed project stand reused read-only by scripts/web_stand.py; real app routers/service/store/catalog/ACL; external Telegram/Stars/settings and task planner fixture simulated.",
                },
            },
            "old_candidate_visuals_not_used_as_proof": (
                "Old 1fa059a40/348 rendered screenshots are not treated as "
                "candidate proof; only the real-L1 S5 p2 facts and existing "
                "unban raw capture are reused with hashes. Whole-media card "
                "normalized content equals old 348 cards, confirmed in "
                "moderation/cards.json."
            ),
        },
    }
    (OUT / "source_equivalence.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps({
        "candidate": head,
        "changed_product_files_since_1fa": changes,
        "key_changed": [p for p, v in key.items() if v["changed"]],
        "written": "source_equivalence.json",
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
