#!/usr/bin/env python3
"""Build the three Telegram moderation cards for the exact 2.58.347 candidate.

The script is evidence-only: it imports the exact candidate product modules
(read-only), takes the preview text/buttons from the real-L1 S2 run and the
paid 2-day moderation facts from the real-L1 S5 run, and calls the candidate's
own renderers for every user-facing string and button.  It does not modify the
candidate, the product, the queue or any external service.

Run with the Playwright-capable venv used by the release evidence:
  PYTHONDONTWRITEBYTECODE=1 /scratch/oc-abvenv312/bin/python \
    evidence/release-2.58.347-tg-visual/scripts/build_cards.py
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

REPO = Path("/workspace/adminbot")
EVIDENCE = REPO / "evidence/release-2.58.347-tg-visual"
SOURCE = REPO / "evidence/moderation-fix-d08e-r3"

CANDIDATE = "6bc4810a8fa164d9918e99126fc8a754851b3302"
CANDIDATE_TREE = "56cd7ecb35c98f3dc3435561d2e9572242d0a715"
CODE = "7a0694942b888d6afa876ab0eab13f7244017632"
CODE_TREE = "4534099541956190bd58813ab6a6f5c97fc91a04"
MOD_FIX = "74fcbadcfcdce7e44f12365b5391d519288b764e"
MOD_TREE = "43e547f67eee9dfbaaa246c6c73717255cc95e18"
BASE = "255a8d143cc13b577590b9c6b2e68048c35c23a0"
EXPECTED_VERSION = "2.58.347"

UI_FILES = [
    "services/shop_moderation_intent.py",
    "services/shop_moderation_intake.py",
    "services/shop_panel.py",
    "services/shop_vote_lifecycle.py",
    "services/shop_votes.py",
    "services/telegram_markup.py",
    "handlers/shop_panel.py",
    "handlers/shop_votes.py",
]

FORBIDDEN_PLAIN = [
    "fingerprint", "capability", "target_user_id", "target_username",
    "target_label", "media_restrict", "media_allow", "until_date",
    "stars_paid", "refund_pending", "callback_data", "session_id",
    "order_id", "vote_id", "payload", "shopmod:", "sp:ic", "sp:ie",
    "sp:ix", "sp:st", "sp:mine", "sp:close", "NULL", "None",
]


def sh(*args: str, binary: bool = False):
    out = subprocess.check_output(args, cwd=str(REPO))
    return out if binary else out.decode("utf-8").strip()


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    return sha_bytes(path.read_bytes())


def git_show(rev: str, path: str) -> bytes:
    return sh("git", "show", f"{rev}:{path}", binary=True)


def git_blob(rev: str, path: str) -> str:
    return sh("git", "rev-parse", f"{rev}:{path}")


def rel(path: Path) -> str:
    return str(path.relative_to(REPO))


def stop(msg: str) -> None:
    print(f"BUILD FAIL: {msg}", file=sys.stderr)
    raise SystemExit(2)


def verify_identity(worktree: Path) -> dict:
    head = sh("git", "-C", str(worktree), "rev-parse", "HEAD")
    tree = sh("git", "-C", str(worktree), "rev-parse", "HEAD^{tree}")
    if head != CANDIDATE:
        stop(f"candidate HEAD {head} != {CANDIDATE}")
    if tree != CANDIDATE_TREE:
        stop(f"candidate tree {tree} != {CANDIDATE_TREE}")
    code_tree = sh("git", "-C", str(worktree), "rev-parse",
                   f"{CODE}^{{tree}}")
    if code_tree != CODE_TREE:
        stop(f"code tree {code_tree} != {CODE_TREE}")
    mod_tree = sh("git", "-C", str(worktree), "rev-parse",
                  f"{MOD_FIX}^{{tree}}")
    if mod_tree != MOD_TREE:
        stop(f"moderation tree {mod_tree} != {MOD_TREE}")
    dirty = sh("git", "-C", str(worktree), "status", "--porcelain")
    if dirty:
        stop(f"candidate worktree is dirty: {dirty[:300]}")
    evidence_only = sh("git", "diff-tree", "--no-commit-id",
                       "--name-only", "-r", CANDIDATE).splitlines()
    if not evidence_only or any(not p.startswith("evidence/")
                                for p in evidence_only):
        stop(f"candidate commit touches non-evidence files: {evidence_only[:20]}")
    for ancestor in (MOD_FIX, BASE):
        sh("git", "merge-base", "--is-ancestor", ancestor, CODE)
    ui = {}
    for path in UI_FILES:
        old = git_blob(MOD_FIX, path)
        new = git_blob(CODE, path)
        ui[path] = {
            "moderation_fix_blob": old,
            "candidate_blob": new,
            "same": old == new,
            "moderation_fix_sha256": sha_bytes(git_show(MOD_FIX, path)),
            "candidate_sha256": sha_bytes(git_show(CODE, path)),
        }
        if old != new:
            stop(f"UI file differs between {MOD_FIX} and {CODE}: {path}")
    settings = git_show(CODE, "config/settings.py").decode("utf-8")
    m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', settings, re.M)
    if not m or m.group(1) != EXPECTED_VERSION:
        stop(f"APP_VERSION at code candidate is not {EXPECTED_VERSION}: {m}")
    app_version_candidate = m.group(1)
    settings_candidate = git_show(CANDIDATE, "config/settings.py").decode("utf-8")
    if 'APP_VERSION = "2.58.347"' not in settings_candidate:
        stop("candidate config/settings.py does not declare 2.58.347")
    source_hashes = {}
    for path in sorted(SOURCE.rglob("*")):
        if path.is_file():
            source_hashes[rel(path)] = {
                "sha256": sha_file(path), "bytes": path.stat().st_size}
    return {
        "candidate": head,
        "candidate_tree": tree,
        "code_commit": CODE,
        "code_tree": code_tree,
        "moderation_fix": MOD_FIX,
        "moderation_tree": mod_tree,
        "base": BASE,
        "version": app_version_candidate,
        "candidate_clean": True,
        "candidate_commit_scope": evidence_only,
        "ui_file_binding": ui,
        "source_evidence_sha256": source_hashes,
    }


def load_sources() -> tuple[dict, dict, dict]:
    s2 = json.loads((SOURCE / "real-l1/s2-dialog.json").read_text("utf-8"))
    s5 = json.loads((SOURCE / "real-l1/s5-run/reverse_report.json").read_text("utf-8"))
    steps = {int(s["index"]): s for s in s2["steps"]}
    if 2 not in steps or not steps[2].get("replies"):
        stop("real-L1 S2 step 2 is missing")
    p2 = s5["cases"][0]["record"]
    preview = p2["preview"]
    vote = p2["vote"]
    vote_result = p2["vote_result"]
    target_state = p2["target_state"]
    payment = p2["payment"]

    # The p2 poll timer is a real virtual-Telegram event, not a renderer
    # default.  p3 (reverse) has its own 600 s timer and must never be used.
    event_files = sorted((SOURCE / "real-l1/s5-run").glob("*/events.jsonl"))
    if len(event_files) != 1:
        stop(f"expected one S5 events.jsonl, got {event_files!r}")
    event_path = event_files[0]
    p2_poll_id = str(vote.get("poll_id") or "")
    p3_poll_id = str((s5.get("reverse_record") or {}).get("vote", {}).get("poll_id") or "")
    event_polls: dict[str, int] = {}
    for line in event_path.read_text("utf-8").splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        data = event.get("data") or {}
        if event.get("type") == "poll_created" and data.get("poll_id"):
            event_polls[str(data["poll_id"])] = int(data.get("open_period") or 0)
    if p2_poll_id not in event_polls:
        stop(f"p2 poll {p2_poll_id!r} is absent from {event_path}")
    p2_event_seconds = event_polls[p2_poll_id]
    p3_event_seconds = event_polls.get(p3_poll_id)

    quote = str((p2.get("order") or {}).get("quote") or "")
    match = re.search(r"'poll': \{\s*'duration_seconds':\s*(\d+)", quote)
    if match is None:
        stop("p2 quote has no vote_policy_snapshot.poll.duration_seconds")
    p2_quote_seconds = int(match.group(1))
    if p2_event_seconds != p2_quote_seconds:
        stop(f"p2 poll timer mismatch: event={p2_event_seconds} "
             f"quote={p2_quote_seconds}")
    if p2_event_seconds != 3600:
        stop(f"p2 poll timer {p2_event_seconds} != required 3600")
    if p3_event_seconds == p2_event_seconds:
        stop("p2/p3 poll timers must not be conflated")

    checks = {
        "s5_preview_price_xtr": preview.get("price_xtr"),
        "s5_preview_duration_seconds": preview.get("duration_seconds"),
        "s5_preview_target_user_id": preview.get("target_user_id"),
        "payment_amount_xtr": payment.get("amount_xtr"),
        "vote_yes": vote_result.get("yes"),
        "vote_no": vote_result.get("no"),
        "vote_approved": vote_result.get("approved"),
        "effect_state": vote_result.get("effect_state"),
        "effect_capability": vote_result.get("effect_capability"),
        "effect_until": target_state.get("until_date"),
        "vote_id": vote.get("vote_id"),
        "order_id": p2.get("order_id"),
        "s5_app_version": (s5.get("identity") or {}).get("app_version"),
        "p2_poll_seconds": p2_event_seconds,
        "p2_poll_seconds_quote": p2_quote_seconds,
        "p2_poll_id": p2_poll_id,
        "p3_poll_seconds": p3_event_seconds,
        "p3_poll_id": p3_poll_id,
    }
    expected = {
        "s5_preview_price_xtr": 75,
        "s5_preview_duration_seconds": 172800,
        "s5_preview_target_user_id": 6003,
        "payment_amount_xtr": 75,
        "vote_yes": 3,
        "vote_no": 0,
        "vote_approved": True,
        "effect_state": "applied",
        "effect_capability": "media_restrict",
        "effect_until": 1797421139,
        "p2_poll_seconds": 3600,
        "p2_poll_seconds_quote": 3600,
    }
    for key, want in expected.items():
        if checks.get(key) != want:
            stop(f"real-L1 S5 fact {key}={checks.get(key)!r} != {want!r}")
    if checks["effect_until"] - checks["s5_preview_duration_seconds"] <= 0:
        stop("effect_until is not after the applied term")
    if (s5.get("identity") or {}).get("product_commit") != MOD_FIX:
        stop("S5 real-L1 product_commit is not the moderation fix")
    return s2, s5, {"facts": checks, "p2": p2, "steps": steps,
                    "p2_events": rel(event_path)}


def build_preview(s5: dict) -> dict:
    """Preview from the same real-L1 S5 p2 flow as confirm/result (2 days)."""
    from services import shop_panel
    from services.shop_moderation_intake import STATUS_PREVIEW
    p2 = s5["cases"][0]["record"]
    reply = p2["replies"][0]
    text = reply["text"]
    markup = reply["reply_markup"]["inline_keyboard"]
    action_by_prefix = {"ic": "confirm", "ie": "edit", "ix": "cancel"}
    buttons = [{
        "text": cell["text"],
        "callback_data": cell["callback_data"],
        "action": action_by_prefix[cell["callback_data"].split(":")[1]],
    } for row in markup for cell in row]
    token = buttons[0]["callback_data"].split(":")[2]
    fingerprint = buttons[0]["callback_data"].split(":")[3]
    # The exact candidate panel renderer must reproduce the real-L1 control.
    view = shop_panel.intake_view(
        SimpleNamespace(token=token, tariff_deadline_epoch=None),
        SimpleNamespace(status=STATUS_PREVIEW, text=text,
                        preview={"price_xtr": 75, "free": False,
                                 "fingerprint": fingerprint}))
    rendered = [{"text": b.text, "callback_data": b.data,
                 "action": action_by_prefix[b.data.split(":")[1]]}
                for row in view.rows for b in row]
    if view.text != text:
        stop("candidate intake_view preview text differs from real-L1 S5 p2")
    if rendered != buttons:
        stop(f"candidate intake_view preview buttons differ from real-L1 S5: "
             f"{rendered!r} != {buttons!r}")
    return {
        "id": "preview",
        "stage": "preview",
        "source": "real-L1 S5 p2 owner moderation card + candidate "
                  "services.shop_panel.intake_view",
        "messages": [{
            "kind": "bubble",
            "text": text,
            "html": html.escape(text.replace("⭐", "★")),
            "buttons": buttons,
        }],
        "expected_contains": [
            "Запретить @u6003 отправлять медиа на 2 дня?",
            "75 ★", "При отклонении голосования — возврат.",
        ],
        "expected_buttons": ["Оплатить 75 ★", "Изменить", "Отмена"],
        "source_facts": {
            "price_xtr": 75, "duration_seconds": 172800,
            "target_user_id": 6003, "target_username": "u6003",
            "fingerprint": fingerprint,
        },
    }


def build_confirm(s5: dict, poll_seconds: int) -> dict:
    from services import shop_moderation_intent as moderation
    from services import shop_vote_lifecycle as lifecycle
    from services import shop_votes as votes
    p2 = s5["cases"][0]["record"]
    preview = p2["preview"]
    vote = p2["vote"]
    vote_result = p2["vote_result"]
    target_state = p2["target_state"]
    intent = {
        "capability": "media_restrict",
        "target_user_id": int(preview["target_user_id"]),
        "target_label": preview["target_label"],
        "target_username": "u6003",
        "duration_seconds": int(preview["duration_seconds"]),
        "cadence": 1,
        "reason": "",
        "decision_mode": votes.DECISION_POLL,
        "initiator_user_id": 7001,
    }
    draft = moderation.IntentDraft(
        capability="media_restrict", target_user_id=6003,
        target_label=preview["target_label"], target_username="u6003",
        duration_seconds=int(preview["duration_seconds"]), cadence=1,
        reason="")
    question = moderation.build_question(draft)
    if int(poll_seconds) % 60 == 0:
        poll_footer = f"Открытое голосование, {int(poll_seconds) // 60} мин"
    else:
        poll_footer = f"Открытое голосование, {int(poll_seconds)} сек"
    policy = SimpleNamespace(quorum=0, poll_seconds=int(poll_seconds),
                             cleanup_guaranteed=True)
    order = SimpleNamespace(quote=SimpleNamespace(actual_price_xtr=75),
                            buyer_user_id=7001,
                            chat_id=-1005778012842)

    class FakeBot:
        def __init__(self):
            self.sent = []

        async def send_message(self, **kwargs):
            self.sent.append(kwargs)
            return SimpleNamespace(message_id=1009)

    bot = FakeBot()
    lc = lifecycle.ShopVoteLifecycle(
        store=SimpleNamespace(), orders=SimpleNamespace(), bot=bot,
        grants=SimpleNamespace())

    async def capture() -> None:
        await lc._send_control(
            vote["vote_id"], kind=votes.KIND_MODERATION, intent=intent,
            proposal_text="", chat_id=-1005778012842, policy=policy,
            order=order, target_facts=None,
            decision_mode=votes.DECISION_POLL, effective_quorum=0,
            eligible_voters=None, free=False)

    asyncio.run(capture())
    if len(bot.sent) != 1:
        stop(f"candidate _send_control produced {len(bot.sent)} messages")
    sent = bot.sent[0]
    text = sent["text"]
    keyboard = sent["reply_markup"].inline_keyboard
    buttons = [{"text": b.text, "callback_data": b.callback_data,
                "action": "cancel-vote"}
               for row in keyboard for b in row]
    expected_button = {"text": "Отменить предложение",
                       "callback_data": f"shopmod:cancel:{vote['vote_id']}",
                       "action": "cancel-vote"}
    if buttons != [expected_button]:
        stop(f"unexpected confirm keyboard: {buttons!r}")
    if "Оплачено: 75 ★" not in text or "Одобрено" not in text:
        stop(f"unexpected confirm text: {text!r}")
    return {
        "id": "confirm",
        "stage": "confirm",
        "source": "real-L1 S5 p2 facts (paid 75 ★, 2 days, approved 3/0, "
                  "effect applied) + candidate ShopVoteLifecycle._send_control "
                  "and moderation.build_question",
        "messages": [
            {
                "kind": "poll",
                "question": question,
                "options": ["За", "Против"],
                "anonymous": False,
                "open_period": int(poll_seconds),
                "footer": poll_footer,
            },
            {
                "kind": "bubble",
                "text": text,
                "html": html.escape(text),
                "buttons": buttons,
            },
        ],
        "expected_contains": [
            "Запретить Сергей отправлять медиа на 2 дня?",
            "За", "Против", poll_footer,
            "Оплачено: 75 ★",
            "Одобрено, если «За» больше «Против». При отклонении — возврат.",
        ],
        "expected_buttons": ["Отменить предложение"],
        "source_facts": {
            "price_xtr": 75,
            "duration_seconds": int(preview["duration_seconds"]),
            "target_user_id": 6003,
            "vote_id": vote["vote_id"],
            "yes": vote_result["yes"], "no": vote_result["no"],
            "approved": vote_result["approved"],
            "effect_state": vote_result["effect_state"],
            "effect_until": target_state["until_date"],
            "poll_seconds": int(poll_seconds),
            "poll_seconds_source": "S5 p2 events.jsonl open_period / "
                                   "vote_policy_snapshot.poll.duration_seconds",
        },
    }


def build_result(s5: dict) -> dict:
    from services import shop_vote_lifecycle as lifecycle
    from services import shop_votes as votes
    from services import telegram_markup
    from services.shop_votes import Ballot, VoteRecord, VOTE_EXECUTED
    p2 = s5["cases"][0]["record"]
    preview = p2["preview"]
    vote = p2["vote"]
    vote_result = p2["vote_result"]
    target_state = p2["target_state"]
    payment = p2["payment"]
    effect_until = int(target_state["until_date"])
    duration = int(preview["duration_seconds"])
    applied_at = effect_until - duration
    now = applied_at
    vote_row = VoteRecord(
        vote_id=vote["vote_id"], kind=votes.KIND_MODERATION,
        order_id=p2["order_id"], grant_id="grant:s5-p2",
        chat_id=-1005778012842, scope_key="chat:-1005778012842",
        buyer_user_id=7001, revision=1, state=VOTE_EXECUTED,
        intent={
            "capability": "media_restrict", "target_user_id": 6003,
            "target_label": preview["target_label"], "target_username": "u6003",
            "duration_seconds": duration, "cadence": 1,
            "decision_mode": votes.DECISION_POLL,
            "initiator_user_id": 7001, "indefinite": False,
        },
        question="Запретить Сергей отправлять медиа на 2 дня?",
        proposal_text="",
        result={
            "approved": True, "yes": int(vote_result["yes"]),
            "no": int(vote_result["no"]),
            "effect_capability": "media_restrict", "effect_reason": "",
            "effect_state": "applied", "effect_term_seconds": duration,
            "effect_until": effect_until, "effect_applied_at": applied_at,
        },
        execution_ref="directive:s5-p2", failure_reason="",
        policy_schema_version=0)

    class Store:
        def get(self, vote_id):
            return vote_row if vote_id == vote_row.vote_id else None

        def ballots(self, vote_id):
            return [
                Ballot(vote_id=vote_id, user_id=uid, option_ids=(0,),
                       update_order=i, updated_at=applied_at + i)
                for i, uid in enumerate((7001, 7002, 7003), start=1)
            ]

    order = SimpleNamespace(
        quote=SimpleNamespace(actual_price_xtr=int(payment["amount_xtr"])),
        payment=SimpleNamespace(amount_xtr=int(payment["amount_xtr"])),
        financial_state="stars_paid", status="delivered", refund=None)

    class Orders:
        def __init__(self):
            self.store = SimpleNamespace(get=lambda oid: order)

    class DB:
        def get_tg_identity(self, uid):
            return {
                6003: {"first_name": "Сергей", "username": "u6003"},
                7001: {"first_name": "Ирина", "username": "u7001"},
            }.get(int(uid))

    lc = lifecycle.ShopVoteLifecycle(
        store=Store(), orders=Orders(), bot=SimpleNamespace(),
        grants=SimpleNamespace(), db=DB(), now_fn=lambda: now)

    async def render() -> tuple[dict, str, str]:
        facts = await lc._result_facts(vote_row)
        text = lc._render_factual_fallback(facts)
        rendered = telegram_markup.render_telegram_html(text)
        return facts, text, rendered

    facts, text, rendered = asyncio.run(render())
    if "Действие выполнено." not in text or "Запрет медиа" not in text:
        stop(f"unexpected result text: {text!r}")
    if "3 за, 0 против" not in text or "2 дн." not in text:
        stop(f"result text lost the vote/term fact: {text!r}")
    return {
        "id": "result",
        "stage": "result",
        "source": "real-L1 S5 p2 facts + candidate "
                  "ShopVoteLifecycle._result_facts / "
                  "_render_factual_fallback + telegram_markup",
        "messages": [{
            "kind": "bubble",
            "text": text,
            "html": rendered,
            "buttons": [],
        }],
        "expected_contains": [
            "Голосование прошло: 3 за, 0 против.",
            "Действие выполнено.",
            "Запрет медиа", "Сергей (#6003)",
            "Срок: 2 дн.", "Окончание: 2026-12-16 11:38 UTC",
            "Голосование: 3 за, 0 против.",
        ],
        "expected_buttons": [],
        "source_facts": {
            "vote_id": vote["vote_id"], "order_id": p2["order_id"],
            "target_user_id": 6003, "duration_seconds": duration,
            "effect_until": effect_until, "effect_applied_at": applied_at,
            "yes": vote_result["yes"], "no": vote_result["no"],
            "approved": vote_result["approved"],
            "effect_state": vote_result["effect_state"],
            "price_xtr": int(payment["amount_xtr"]),
        },
        "result_facts": facts,
    }


def page_html(card: dict) -> str:
    parts: list[str] = []
    for message in card["messages"]:
        if message["kind"] == "poll":
            options = "".join(
                f'<button type="button" class="poll-option" '
                f'data-action="poll-{i}" data-poll-option="{i}">'
                f'<span class="poll-mark" aria-hidden="true"></span>'
                f'<span class="poll-label">{html.escape(label)}</span>'
                f'</button>'
                for i, label in enumerate(message["options"]))
            parts.append(
                '<section class="poll" aria-label="Голосование">'
                f'<div class="poll-question">{html.escape(message["question"])}</div>'
                f'<div class="poll-options">{options}</div>'
                f'<div class="poll-footer">{html.escape(message["footer"])}</div>'
                '</section>')
        elif message["kind"] == "bubble":
            buttons = ""
            if message.get("buttons"):
                buttons = '<div class="keyboard">' + "".join(
                    f'<button type="button" class="inline-btn" '
                    f'data-action="{html.escape(btn.get("action", "button"))}" '
                    f'data-callback="{html.escape(btn.get("callback_data") or "")}">'
                    f'{html.escape(str(btn["text"]).replace("⭐", "★"))}'
                    f'</button>'
                    for btn in message["buttons"]) + "</div>"
            body = message.get("html") or html.escape(message["text"])
            parts.append(f'<div class="bubble"><div class="bubble-body">'
                         f'{body}</div>{buttons}</div>')
        else:
            stop(f"unknown message kind: {message['kind']}")
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Модерация — {html.escape(card['stage'])} — 2.58.347</title>
<style>
:root {{ color-scheme: dark; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; padding: 0; background: #0e1621; }}
body {{
  color: #e9eef5; font: 15px/1.45 -apple-system, "Segoe UI", Roboto,
  "DejaVu Sans", sans-serif; min-height: 100vh; overflow-x: visible;
}}
.chat {{
  width: 100%; max-width: 680px; margin: 0 auto; padding: 16px 12px 28px;
  display: flex; flex-direction: column; gap: 10px;
}}
.bubble, .poll {{
  width: fit-content; max-width: min(560px, 100%); min-width: 0;
  background: #182533; border-radius: 14px; padding: 10px 12px;
  overflow-wrap: anywhere; word-break: break-word;
}}
.bubble-body {{ white-space: pre-wrap; overflow-wrap: anywhere; }}
.bubble-body b {{ font-weight: 600; }}
.bubble-body code {{
  background: rgba(255, 255, 255, .07); border-radius: 4px;
  padding: 0 3px; font-size: 13px;
}}
.keyboard {{
  display: grid; gap: 6px; margin-top: 9px; width: 100%;
}}
.inline-btn, .poll-option {{
  appearance: none; -webkit-appearance: none; border: 0; margin: 0;
  font: inherit; color: #e9eef5; background: #22344a; border-radius: 9px;
  min-width: 0; max-width: 100%; overflow-wrap: anywhere;
  cursor: pointer; text-align: center;
}}
.inline-btn {{ padding: 9px 12px; width: 100%; }}
.poll {{ background: #182533; }}
.poll-question {{ font-weight: 600; margin-bottom: 9px; }}
.poll-options {{ display: flex; flex-direction: column; gap: 6px; }}
.poll-option {{
  display: flex; align-items: center; gap: 9px; width: 100%;
  padding: 8px 10px; text-align: left; background: #22344a;
}}
.poll-mark {{
  width: 17px; height: 17px; flex: 0 0 17px; border-radius: 50%;
  border: 2px solid #8fa3b8; background: transparent;
}}
.poll-option[aria-pressed="true"] .poll-mark {{ background: #6ab3f3; }}
.poll-footer {{ margin-top: 9px; color: #8fa3b8; font-size: 13px; }}
.inline-btn:hover, .poll-option:hover {{ background: #2a405a; }}
.inline-btn:focus-visible, .poll-option:focus-visible {{
  outline: 2px solid #6ab3f3; outline-offset: 2px;
}}
.inline-btn:active, .poll-option:active {{ background: #1c2b3d; }}
</style></head><body data-card="{html.escape(card['id'])}"
 data-candidate="{CANDIDATE}" data-version="{EXPECTED_VERSION}">
<main class="chat" role="log" aria-label="Карточка модерации">
{''.join(parts)}
</main>
<script>
(function () {{
  window.__clicks = [];
  document.addEventListener('click', function (event) {{
    var button = event.target.closest('button[data-action]');
    if (!button) return;
    var record = {{
      action: button.getAttribute('data-action'),
      callback: button.getAttribute('data-callback') || null,
      label: (button.innerText || '').trim(),
      poll_option: button.getAttribute('data-poll-option')
    }};
    window.__clicks.push(record);
    if (record.poll_option !== null) {{
      button.setAttribute('aria-pressed', 'true');
    }}
  }});
}})();
</script>
</body></html>"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worktree", default=os.environ.get(
        "CANDIDATE_WORKTREE", "/tmp/opencode/tg-visual-347/wt"))
    args = parser.parse_args()
    worktree = Path(args.worktree).resolve()
    if not (worktree / "config/settings.py").exists():
        stop(f"candidate worktree not found: {worktree}")
    identity = verify_identity(worktree)
    s2, s5, source = load_sources()

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(worktree))
    from config.settings import APP_VERSION
    if APP_VERSION != EXPECTED_VERSION:
        stop(f"imported APP_VERSION {APP_VERSION} != {EXPECTED_VERSION}")

    cards = [build_preview(s5), build_confirm(
        s5, int(source["facts"]["p2_poll_seconds"])), build_result(s5)]
    (EVIDENCE / "html").mkdir(parents=True, exist_ok=True)
    for card in cards:
        (EVIDENCE / "html" / f"{card['id']}.html").write_text(
            page_html(card), encoding="utf-8")

    # The existing source must remain untouched by this read-only import.
    dirty_after = sh("git", "-C", str(worktree), "status", "--porcelain")
    if dirty_after:
        stop(f"candidate worktree became dirty after import: {dirty_after[:300]}")

    report = {
        "schema": "release-2.58.347-tg-visual/cards/v1",
        "candidate": CANDIDATE,
        "candidate_tree": CANDIDATE_TREE,
        "code_commit": CODE,
        "code_tree": CODE_TREE,
        "version": APP_VERSION,
        "glyph_substitution": "⭐ → ★ inside the local HTML only; "
                              "captured product text keeps ⭐",
        "surface": "Telegram moderation cards: preview / confirm / result",
        "not_official_client": True,
        "source_binding": {
            "s2": "evidence/moderation-fix-d08e-r3/real-l1/s2-dialog.json",
            "s5": "evidence/moderation-fix-d08e-r3/real-l1/s5-run/reverse_report.json",
            "s5_app_version": source["facts"]["s5_app_version"],
            "s5_product_commit": MOD_FIX,
            "p2_events": source["p2_events"],
            "p2_poll_id": source["facts"]["p2_poll_id"],
            "p2_poll_seconds": source["facts"]["p2_poll_seconds"],
            "p2_poll_seconds_quote": source["facts"]["p2_poll_seconds_quote"],
            "p3_poll_seconds_not_used": source["facts"]["p3_poll_seconds"],
            "ui_file_equality": identity["ui_file_binding"],
        },
        "independent_expectations": source["facts"],
        "cards": cards,
    }
    (EVIDENCE / "cards.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    (EVIDENCE / "identity.json").write_text(
        json.dumps(identity, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps({
        "verdict": "BUILT",
        "candidate": CANDIDATE,
        "version": APP_VERSION,
        "cards": [c["id"] for c in cards],
        "html": sorted(p.name for p in (EVIDENCE / "html").glob("*.html")),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
