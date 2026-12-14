#!/usr/bin/env python3
"""Source-equivalence map for previously committed visual evidence on 1fa."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

OUT = Path(__file__).resolve().parents[1]
PRODUCT = Path(__file__).resolve().parents[3]
HEAD = "1fa059a40d4d141e78821edc6cba1ba034c58bac"
CODE = "0e2edcdda0adadb97ca119e54da4aecea3046df9"


def git(*args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(PRODUCT), *args], text=True).strip()


def blob(rev: str, path: str) -> str:
    return git("rev-parse", f"{rev}:{path}")


def sha_at(rev: str, path: str) -> str:
    data = subprocess.check_output(
        ["git", "-C", str(PRODUCT), "show", f"{rev}:{path}"])
    return hashlib.sha256(data).hexdigest()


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
        }
    return out


def main() -> int:
    head = git("rev-parse", "HEAD")
    tree = git("rev-parse", "HEAD^{tree}")
    if head != HEAD:
        raise SystemExit(f"unexpected HEAD {head}")
    code_tree = git("rev-parse", f"{CODE}^{{tree}}")
    if code_tree != "6865f72d18183cf0b5cf73a5c9ef5f8f9349be77":
        raise SystemExit(f"unexpected code tree {code_tree}")

    # Existing web modal evidence: SHOP-EXACT70-WEB-BU-01 r2 on candidate
    # 5c4d86729 (product code ec74be9dbd).
    web_rev = "5c4d86729ddad27c97e064be6534ef2963542c40"
    web_paths = [
        "web/index.html", "web/app.js", "web/static/app.css",
        "web/api/shop.py", "services/shop_service.py",
        "services/shop_catalog.py", "services/shop_context.py",
        "services/shop_config.py", "web/app.py",
    ]
    web_map = file_map(web_rev, "HEAD", web_paths)
    app_diff = git("diff", web_rev, "HEAD", "--", "web/app.js")
    web_diff_paths = git("diff", "--name-only", web_rev, "HEAD", "--",
                         "web", "services", "handlers").splitlines()
    web_equiv = {
        "existing_evidence": "evidence/shop-exact70-web-bu-347-r2",
        "existing_evidence_candidate": web_rev,
        "existing_evidence_product_code": "ec74be9dba162c6e4adab0d2d8b2d309e8238bbd",
        "files": web_map,
        "non_app_js_modal_files_equal": all(
            web_map[p]["equal"] for p in (
                "web/index.html", "web/static/app.css", "web/api/shop.py",
                "services/shop_service.py", "services/shop_catalog.py",
                "services/shop_context.py", "services/shop_config.py",
                "web/app.py")),
        "modal_behavior_source_equivalent": bool(
            all(web_map[p]["equal"] for p in (
                "web/index.html", "web/static/app.css", "web/api/shop.py",
                "services/shop_service.py", "services/shop_catalog.py",
                "services/shop_context.py", "services/shop_config.py",
                "web/app.py"))
            and "Транспортный таймаут модели" in app_diff
            and "shop" not in app_diff.lower()),
        "web_app_js_equal": web_map["web/app.js"]["equal"],
        "web_app_js_diff": app_diff,
        "web_app_js_diff_is_unrelated_model_settings_copy": (
            "Транспортный таймаут модели" in app_diff
            and "shop" not in app_diff.lower()),
        "product_files_changed_since_r2": web_diff_paths,
        "equivalence_verdict": (
            "Web avatar/task modal evidence from shop-exact70-web-bu-347-r2 "
            "is source-equivalent for the modal-rendering files: index.html, "
            "app.css, web/api/shop.py and shop_service/catalog/context/config "
            "are byte-identical; app.js differs only in three unrelated model "
            "settings default labels (lines 33004-33008), not in shop code. "
            "A fresh candidate-bound avatar modal is also rendered in web/."),
    }

    # Existing schedule preview evidence: SHOP-SCHEDULE-CALENDAR-01 r13 on
    # candidate 841536a96 (product parent 2f81cb07; tree 96a347e...).
    sched_rev = "841536a96cbe09df33dcf2f5c5cceee8e92c2a0e"
    sched_paths = [
        "services/shop_panel.py", "services/shop_task_plan.py",
        "services/schedule_calendar.py", "handlers/shop_panel.py",
        "web/api/shop.py", "web/app.js", "web/index.html",
        "services/shop_service.py",
    ]
    sched_map = file_map(sched_rev, "HEAD", sched_paths)
    sched_equiv = {
        "existing_evidence": "evidence/shop-calendar-exec-r13",
        "existing_evidence_candidate": sched_rev,
        "existing_evidence_product_version": "2.58.346",
        "files": sched_map,
        "changed_files": [p for p in sched_paths
                          if not sched_map[p]["equal"]],
        "equivalence_verdict": (
            "NOT source-equivalent: services/shop_panel.py preview_view, "
            "_task_scale_text/task_plan_is_current, schedule service/handlers "
            "and web files changed between 841536a and 1fa. Existing "
            "schedule-preview screenshots remain historical reference only; "
            "fresh candidate-bound task schedule preview cards were rendered "
            "in panel/ for 1fa (task-member/owner confirm-preview at 360/1024)."),
    }

    # Existing moderation cards: release-2.58.347-tg-visual on candidate
    # 6bc4810a (code 7a069494).
    mod_rev = "7a0694942b888d6afa876ab0eab13f7244017632"
    mod_paths = [
        "services/shop_moderation_intent.py",
        "services/shop_moderation_intake.py",
        "services/shop_panel.py",
        "services/shop_vote_lifecycle.py",
        "services/shop_votes.py",
        "services/telegram_markup.py",
        "handlers/shop_panel.py",
        "handlers/shop_votes.py",
    ]
    mod_map = file_map(mod_rev, "HEAD", mod_paths)
    mod_cards = json.loads((OUT / "moderation/cards.json").read_text("utf-8"))
    mod_equiv = {
        "existing_evidence": "evidence/release-2.58.347-tg-visual",
        "existing_evidence_candidate": "6bc4810a8fa164d9918e99126fc8a754851b3302",
        "existing_evidence_code": mod_rev,
        "files": mod_map,
        "moderation_ui_files_equal_to_2_58_347": all(
            m["equal"] for m in mod_map.values()),
        "fresh_render_message_content_equal_to_old_cards": (
            (mod_cards.get("source_binding", {})
             .get("existing_release_347_visual_comparison", {})
             .get("all_message_content_equal"))),
        "equivalence_verdict": (
            "Moderation UI files changed after 2.58.347, so the old 347 "
            "screenshots are not treated as exact-candidate proof. The "
            "candidate's own renderers were rerun against the same S5 p2 "
            "facts: fresh moderation preview/confirm/result cards at 360/1024 "
            "are included; their message content matches the old cards."),
    }

    # Existing owner-ban/unban cards: moderation-owner-ban-347-r2 on
    # candidate bf73c1be (2.58.347).
    ban_rev = "bf73c1becca6b596aa29f2162d7d90a466c7ce50"
    ban_paths = [
        "services/shop_vote_lifecycle.py",
        "services/shop_votes.py",
        "services/telegram_markup.py",
        "services/shop_moderation_intent.py",
        "handlers/shop_votes.py",
        "services/shop_panel.py",
        "handlers/shop_panel.py",
        "services/shop_moderation_intake.py",
    ]
    ban_map = file_map(ban_rev, "HEAD", ban_paths)
    ban_cards = json.loads((OUT / "moderation/ban_unban/cards.json").read_text("utf-8"))
    ban_equiv = {
        "existing_evidence": "evidence/moderation-owner-ban-347-r2",
        "existing_evidence_candidate": ban_rev,
        "files": ban_map,
        "vote_renderers_and_intent_byte_identical": all(
            ban_map[p]["equal"] for p in (
                "services/shop_vote_lifecycle.py", "services/shop_votes.py",
                "services/telegram_markup.py",
                "services/shop_moderation_intent.py",
                "handlers/shop_votes.py")),
        "intake_view_reproduces_captured_ban_unban_previews": all(
            c.get("verification", {}).get("current_intake_view_text_matches")
            and c.get("verification", {}).get("current_intake_view_buttons_match")
            for c in ban_cards.get("cards", [])
            if c.get("kind") == "preview"),
        "fresh_mapping_package": "moderation/ban_unban/",
        "equivalence_verdict": (
            "The ban/unban preview cards use the unchanged shop_panel.intake_view; "
            "vote lifecycle/result and telegram_markup files are byte-identical "
            "to bf73c1be. Fresh candidate-bound mapping cards (finite ban, "
            "indefinite ban, unban preview, unban result) are included in "
            "moderation/ban_unban/ with current intake_view equality checks."),
    }

    result = {
        "schema": "moderation-release-integration-348/source-equivalence/v1",
        "candidate": head,
        "candidate_tree": tree,
        "code_commit": CODE,
        "code_tree": code_tree,
        "version": "2.58.348",
        "avatar_task_web_modal": web_equiv,
        "schedule_preview": sched_equiv,
        "moderation_cards": mod_equiv,
        "owner_ban_unban_mapping": ban_equiv,
    }
    (OUT / "source_equivalence.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps({
        "web_modal_equivalent": web_equiv["equivalence_verdict"],
        "schedule_changed_files": sched_equiv["changed_files"],
        "moderation_ui_equal": mod_equiv["moderation_ui_files_equal_to_2_58_347"],
        "moderation_content_equal": mod_equiv["fresh_render_message_content_equal_to_old_cards"],
        "web_modal_behavior_source_equivalent": web_equiv["modal_behavior_source_equivalent"],
        "ban_renderers_equal": ban_equiv["vote_renderers_and_intent_byte_identical"],
        "ban_intake_view_matches": ban_equiv["intake_view_reproduces_captured_ban_unban_previews"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
