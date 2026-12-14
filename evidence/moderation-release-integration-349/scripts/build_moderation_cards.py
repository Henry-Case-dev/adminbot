#!/usr/bin/env python3
"""Candidate-bound refresh of the moderation Telegram cards (preview/confirm/result).

Evidence-only tooling: imports the exact product worktree read-only.

Cards:
- whole-media restriction: real-L1 S5 p2 facts copied into
  source_facts/moderation_s5_p2.json (from existing moderation-fix-d08e-r3
  evidence, hashes recorded), rendered by current candidate renderers
  (intake_view, ShopVoteLifecycle._send_control, _result_facts/
  _render_factual_fallback, telegram_markup).
- photo-only and photo+video restriction: preview from the real panel handler +
  durable intake preview; confirm via real vote lifecycle _send_control with
  moderation.build_intent; result via real _result_facts /
  _render_factual_fallback with candidate-built intent and controlled fixture
  facts (2 days, 75 stars, 3/0 approved, applied).

The local HTML is a clearly labelled Telegram-like reconstruction, not the
official client. Writes only below this evidence directory.
"""
from __future__ import annotations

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

os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
PRODUCT_ROOT = Path(os.environ.get(
    "EXEC_PRODUCT_ROOT", Path(__file__).resolve().parents[3])).resolve()
OUT = Path(__file__).resolve().parents[1]
EVIDENCE = OUT / "moderation"
SOURCE_FACTS = OUT / "source_facts/moderation_s5_p2.json"
REPO = PRODUCT_ROOT
OWN_EVIDENCE = "evidence/moderation-release-integration-349/"

CANDIDATE = "574df719dcb18626f828e258c708552105e5e026"
EXPECTED_VERSION = "2.58.348"
OLD_EVIDENCE_CARDS = Path(
    "/workspace/adminbot/.review-moderation-integration-348/evidence/"
    "moderation-release-integration-348/moderation/cards.json")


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


def stop(msg: str) -> None:
    print(f"BUILD FAIL: {msg}", file=sys.stderr)
    raise SystemExit(2)


def product_dirty(worktree: Path) -> list[str]:
    raw = sh("git", "-C", str(worktree), "status", "--porcelain",
             "--untracked-files=all")
    if not raw:
        return []
    return [line for line in raw.splitlines()
            if not line[3:].strip().startswith(OWN_EVIDENCE)]


def verify_identity(worktree: Path) -> dict:
    head = sh("git", "-C", str(worktree), "rev-parse", "HEAD")
    tree = sh("git", "-C", str(worktree), "rev-parse", "HEAD^{tree}")
    if head != CANDIDATE:
        stop(f"candidate HEAD {head} != {CANDIDATE}")
    dirty = product_dirty(worktree)
    if dirty:
        stop(f"candidate worktree is dirty: {dirty[:300]}")
    settings = git_show(CANDIDATE, "config/settings.py").decode("utf-8")
    m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', settings, re.M)
    if not m or m.group(1) != EXPECTED_VERSION:
        stop(f"APP_VERSION at code candidate is not {EXPECTED_VERSION}: {m}")
    ui_paths = [
        "services/shop_moderation_intent.py",
        "services/shop_moderation_intake.py",
        "services/shop_panel.py",
        "services/shop_vote_lifecycle.py",
        "services/shop_votes.py",
        "services/telegram_markup.py",
        "handlers/shop_panel.py",
        "handlers/shop_votes.py",
    ]
    ui = {path: {
        "current_sha256": sha_bytes(git_show(CANDIDATE, path)),
        "current_blob": git_blob(CANDIDATE, path),
        "same_as_2_58_347": git_blob("7a0694942b888d6afa876ab0eab13f7244017632", path) == git_blob(CANDIDATE, path),
    } for path in ui_paths}
    source_facts = json.loads(SOURCE_FACTS.read_text("utf-8"))
    return {
        "candidate": head,
        "candidate_tree": tree,
        "version": m.group(1),
        "candidate_clean": True,
        "ui_files_current": ui,
        "moderation_ui_same_as_2_58_347": all(v["same_as_2_58_347"] for v in ui.values()),
        "source_facts_file": str(SOURCE_FACTS.relative_to(OUT)),
        "source_facts_sha256": sha_file(SOURCE_FACTS),
        "original_evidence_source_hashes": source_facts.get("source_hashes", {}),
    }


def load_sources() -> tuple[dict, dict, dict, dict]:
    sf = json.loads(SOURCE_FACTS.read_text("utf-8"))
    p2 = sf["p2"]
    preview = p2["preview"]
    vote = p2["vote"]
    vote_result = p2["vote_result"]
    target_state = p2["target_state"]
    payment = p2["payment"]
    polls = {str(p["poll_id"]): p for p in sf.get("polls", [])}
    p2_poll_id = str(vote.get("poll_id") or "")
    if p2_poll_id not in polls:
        stop(f"p2 poll {p2_poll_id!r} missing in source facts")
    p2_event_seconds = int(polls[p2_poll_id].get("open_period") or 0)
    p3_poll_id = str((sf.get("reverse_vote") or {}).get("poll_id") or "")
    p3_event_seconds = int((polls.get(p3_poll_id) or {}).get("open_period") or 0)
    quote = str((p2.get("order") or {}).get("quote") or "")
    match = re.search(r"'poll': \{\s*'duration_seconds':\s*(\d+)", quote)
    if match is None:
        stop("p2 quote has no vote_policy_snapshot.poll.duration_seconds")
    p2_quote_seconds = int(match.group(1))
    if p2_event_seconds != p2_quote_seconds or p2_event_seconds != 3600:
        stop(f"p2 poll timer mismatch: event={p2_event_seconds} quote={p2_quote_seconds}")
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
        "s5_app_version": (sf.get("s5_identity") or {}).get("app_version"),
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
    s2 = {"steps": [{"index": 2, "replies": [{"text": "present"}]}],
          "source": "hashed existing s2-dialog.json"}
    s5 = {"cases": [{"record": p2}],
          "reverse_record": {"vote": sf.get("reverse_vote") or {}},
          "identity": sf.get("s5_identity") or {}}
    source = {"facts": checks, "p2": p2, "steps": {2: {"index": 2}},
              "p2_events": "source_facts/moderation_s5_p2.json"}
    return s2, s5, source, sf


def _draft_for(match_media: str, duration_seconds: int = 172800):
    from services import shop_moderation_intent as moderation
    target = moderation.ReplyTarget(
        user_id=6003, username="u6003", name="Сергей")
    draft, reason, missing = moderation.build_intent(
        moderation.ParsedIntent(
            capability=moderation.CAP_MEDIA_RESTRICT,
            duration_seconds=int(duration_seconds),
            match_media=str(match_media or "")),
        reply=None, buyer_user_id=7001,
        fallback_seconds=int(duration_seconds),
        max_seconds=366 * 86400, proposal_text="", target=target)
    if draft is None:
        stop(f"build_intent rejected match_media={match_media!r}: "
             f"{reason} {missing}")
    return draft


def build_preview(s5: dict) -> dict:
    """Whole-media preview from the real-L1 S5 p2 flow (2 days, 75 stars)."""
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
        "id": "whole-media-preview",
        "stage": "preview",
        "scope": "whole_media",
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


def _panel_preview_cards() -> list[dict]:
    """Fresh previews through real panel handler + durable intake preview."""
    from handlers import shop_panel as panel_handler
    from handlers import shop_votes as shop_votes_handler
    from services.direct_l1 import parse_l1_plan
    from tests.test_shop_natural_purchase import _effects
    from tests.test_shop_panel import (
        BUYER, CHAT, _INTAKE_STORES, FakeAccess, FakeMessage, make_intake,
        make_stack,
    )

    values = {
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
            {"duration_seconds": 172800, "price_xtr": 75, "label": "2 дня"},
        ],
    }
    payload = json.dumps({
        "capability": "media_restrict",
        "duration_seconds": 172800,
        "indefinite": False,
        "cadence": None,
        "match_media": None,
        "effect_duration_seconds": None,
        "schedule": None,
        "target_ref": "reply",
        "target_username": "u6003",
        "target_mention": None,
        "reason": None,
        "needs_clarification": False,
        "question": None,
    })
    plan_data = {
        "action": "reply",
        "request_kind": "managed_service",
        "service_id": "moderation",
        "service_params": {
            "description": "запретить @u6003 присылать медиа на два дня",
            "duration_seconds": 172800,
            "action": "mute",
            "target_username": "u6003",
            "target_label": None,
            "target_ref": None,
            "relation": "new",
            "indefinite": False,
            "schedule": None,
            "match_media": "",
            "effect_duration_seconds": None,
        },
    }
    out: list[dict] = []

    def _action(data: str) -> str:
        parts = data.split(":")
        if len(parts) >= 2 and parts[0] == "sp":
            return {"ic": "confirm", "ie": "edit",
                    "ix": "cancel"}.get(parts[1], "button")
        return "button"

    async def one(card_id: str, raw_match: str, expected_kind: str) -> dict:
        stack = make_stack(effects=_effects(), values=values,
                           access=FakeAccess(admin=False),
                           usernames={6003: "u6003"})
        panel_handler.reset_shop_panel_state()
        panel_handler.setup_shop_panel(stack.service)
        make_intake(stack, payload=payload)
        try:
            plan_json = json.loads(json.dumps(plan_data))
            plan_json["service_params"]["match_media"] = raw_match
            plan = parse_l1_plan(json.dumps(plan_json))
            if plan is None:
                stop("parse_l1_plan rejected moderation preview fixture")
            reply = FakeMessage("сообщение цели", user_id=6003, message_id=301,
                                chat_id=CHAT)
            reply.from_user.first_name = "Сергей"
            reply.from_user.username = "u6003"
            msg = FakeMessage(
                "запретить @u6003 присылать медиа на два дня",
                bot=stack.bot, message_id=1008, reply_to_message=reply)
            handled = await panel_handler.execute_service_request(plan, msg)
            if handled is not True:
                stop(f"{card_id}: execute_service_request returned {handled!r}")
            session = panel_handler._sessions.get(CHAT, BUYER)
            if session is None or session.stage != "intake_preview":
                stop(f"{card_id}: panel session not at intake_preview")
            stored = stack.intake_store.session(session.intake_session_id)
            if stored is None or stored.state != "preview":
                stop(f"{card_id}: durable intake session not in preview: "
                     f"{getattr(stored, 'state', None)}")
            view = None
            for batch in (stack.bot.edited, stack.bot.sent):
                for item in reversed(batch):
                    if item.get("text"):
                        view = dict(item)
                        break
                if view is not None:
                    break
            if view is None:
                stop(f"{card_id}: no rendered preview message")
            text = str(view.get("text") or "")
            markup = view.get("reply_markup")
            buttons = [{
                "text": str(b.text),
                "callback_data": str(getattr(b, "callback_data", "") or ""),
                "action": _action(str(getattr(b, "callback_data", "") or "")),
            } for row in getattr(markup, "inline_keyboard", []) for b in row]
            fingerprint = ""
            for b in buttons:
                if b["callback_data"].startswith("sp:ic:"):
                    parts = b["callback_data"].split(":")
                    if len(parts) >= 4:
                        fingerprint = parts[3]
            preview = dict(stored.preview or {})
            intent = dict(stored.intent or {})
            expected_plan = {
                "photo": "photo",
                "photo_video": "photo,video",
            }.get(raw_match, "")
            if raw_match:
                want = ("только фото" if raw_match == "photo"
                        else "только фото и видео")
                exp_contains = [
                    "Запретить @u6003 отправлять " + want + " на 2 дня?",
                    "75 ★", "При отклонении голосования — возврат.",
                ]
                if stored.intent.get("match_media") != expected_plan:
                    stop(f"{card_id}: stored match_media "
                         f"{stored.intent.get('match_media')!r} != {expected_plan!r}")
                if preview.get("action") != "запретить " + want:
                    stop(f"{card_id}: preview action "
                         f"{preview.get('action')!r} != 'запретить {want}'")
            else:
                exp_contains = [
                    "Запретить @u6003 отправлять медиа на 2 дня?",
                    "75 ★", "При отклонении голосования — возврат.",
                ]
            if "только" in text and not raw_match:
                stop(f"{card_id}: whole-media preview unexpectedly narrowed")
            return {
                "id": card_id,
                "stage": "preview",
                "scope": expected_kind,
                "source": ("real panel handler execute_service_request + "
                           "durable ShopModerationIntake preview + "
                           "services.shop_panel.intake_view"),
                "messages": [{
                    "kind": "bubble",
                    "text": text,
                    "html": html.escape(text.replace("⭐", "★")),
                    "buttons": buttons,
                }],
                "expected_contains": exp_contains,
                "expected_buttons": ["Оплатить 75 ★", "Изменить", "Отмена"],
                "source_facts": {
                    "price_xtr": preview.get("price_xtr"),
                    "duration_seconds": preview.get("duration_seconds"),
                    "target_user_id": 6003,
                    "target_username": "u6003",
                    "fingerprint": fingerprint,
                    "preview_action": preview.get("action"),
                    "stored_match_media": intent.get("match_media", ""),
                    "intake_session_id": session.intake_session_id,
                },
            }
        finally:
            while _INTAKE_STORES:
                _INTAKE_STORES.pop().close()
            panel_handler._panel_service = None
            panel_handler.reset_shop_panel_state()
            shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)

    for card_id, raw_match, kind in (
            ("photo-only-preview", "photo", "photo_only"),
            ("photo-video-preview", "photo_video", "photo_video")):
        out.append(asyncio.run(one(card_id, raw_match, kind)))
    return out


def build_confirm(s5: dict, poll_seconds: int, *,
                  match_media: str = "",
                  card_id: str = "whole-media-confirm",
                  scope: str = "whole_media") -> dict:
    from services import shop_moderation_intent as moderation
    from services import shop_vote_lifecycle as lifecycle
    from services import shop_votes as votes
    p2 = s5["cases"][0]["record"]
    preview = p2["preview"]
    vote = p2["vote"]
    vote_result = p2["vote_result"]
    target_state = p2["target_state"]
    draft = _draft_for(match_media)
    question = moderation.build_question(draft)
    intent_map = dict(draft.as_intent())
    intent_map.update({
        "cadence": 1,
        "decision_mode": votes.DECISION_POLL,
        "initiator_user_id": 7001,
    })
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
            vote["vote_id"], kind=votes.KIND_MODERATION, intent=intent_map,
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
    expected_contains = [
        "За", "Против", poll_footer,
        "Оплачено: 75 ★",
        "Одобрено, если «За» больше «Против». При отклонении — возврат.",
    ]
    if match_media:
        want = ("только фото" if match_media == "photo"
                else "только фото и видео")
        expected_contains.insert(0, f"Запретить Сергей отправлять {want} на 2 дня?")
    else:
        expected_contains.insert(0, "Запретить Сергей отправлять медиа на 2 дня?")
    return {
        "id": card_id,
        "stage": "confirm",
        "scope": scope,
        "source": ("candidate ShopVoteLifecycle._send_control + "
                   "moderation.build_intent/build_question (75 ★, 2 days)"),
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
        "expected_contains": expected_contains,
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
            "match_media": draft.match_media,
            "poll_seconds": int(poll_seconds),
            "poll_seconds_source": "S5 p2 events.jsonl open_period / "
                                   "vote_policy_snapshot.poll.duration_seconds",
        },
    }


def build_result(s5: dict, *, match_media: str = "",
                 card_id: str = "whole-media-result",
                 scope: str = "whole_media") -> dict:
    from services import shop_moderation_intent as moderation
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
    draft = _draft_for(match_media)
    intent_map = dict(draft.as_intent())
    intent_map.update({
        "cadence": 1,
        "decision_mode": votes.DECISION_POLL,
        "initiator_user_id": 7001,
        "indefinite": False,
    })
    question = moderation.build_question(draft)
    vote_row = VoteRecord(
        vote_id=vote["vote_id"], kind=votes.KIND_MODERATION,
        order_id=p2["order_id"], grant_id="grant:s5-p2",
        chat_id=-1005778012842, scope_key="chat:-1005778012842",
        buyer_user_id=7001, revision=1, state=VOTE_EXECUTED,
        intent=intent_map,
        question=question,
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
    if "Действие выполнено." not in text:
        stop(f"unexpected result text: {text!r}")
    if "3 за, 0 против" not in text or "2 дн." not in text:
        stop(f"result text lost the vote/term fact: {text!r}")
    expected_action = {
        "": "Запрет медиа",
        "photo": "Запрет только фото",
        "photo,video": "Запрет только фото и видео",
    }[match_media]
    if expected_action not in text:
        stop(f"result action {expected_action!r} missing: {text!r}")
    if match_media:
        if facts.get("media_filter") != match_media:
            stop(f"result media_filter {facts.get('media_filter')!r} != "
                 f"{match_media!r}")
        if "Запрет медиа" in text:
            stop(f"scoped result widened to whole media: {text!r}")
    expected_contains = [
        "Голосование прошло: 3 за, 0 против.",
        "Действие выполнено.",
        expected_action, "Сергей (#6003)",
        "Срок: 2 дн.", "Окончание: 2026-12-16 11:38 UTC",
        "Голосование: 3 за, 0 против.",
    ]
    return {
        "id": card_id,
        "stage": "result",
        "scope": scope,
        "source": "candidate ShopVoteLifecycle._result_facts / "
                  "_render_factual_fallback + telegram_markup; S5 p2 3/0 "
                  "approved/applied facts with candidate-built intent",
        "messages": [{
            "kind": "bubble",
            "text": text,
            "html": rendered,
            "buttons": [],
        }],
        "expected_contains": expected_contains,
        "expected_buttons": [],
        "source_facts": {
            "vote_id": vote["vote_id"], "order_id": p2["order_id"],
            "target_user_id": 6003, "duration_seconds": duration,
            "effect_until": effect_until, "effect_applied_at": applied_at,
            "yes": vote_result["yes"], "no": vote_result["no"],
            "approved": vote_result["approved"],
            "effect_state": vote_result["effect_state"],
            "price_xtr": int(payment["amount_xtr"]),
            "match_media": match_media,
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
<title>Модерация — {html.escape(card['id'])} — {EXPECTED_VERSION}</title>
<style>
:root {{ color-scheme: dark; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; padding: 0; background: #0e1621; }}
body {{
  color: #e9eef5; font: 15px/1.45 -apple-system, "Segoe UI", Roboto,
  "DejaVu Sans", sans-serif; min-height: 100vh; overflow-x: visible;
}}
.evidence-banner {{
  background: #102235; color: #bfd3e8; border-bottom: 1px solid #24405c;
  padding: 8px 12px; font-size: 12px; line-height: 1.35;
  display: flex; flex-wrap: wrap; gap: 4px 10px; justify-content: center;
  text-align: center;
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
<header class="evidence-banner">
<span>Локальная реконструкция Telegram-чата</span>
<span>виртуальный транспорт</span>
<span>не официальный клиент Telegram</span>
</header>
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
    worktree = PRODUCT_ROOT
    if not (worktree / "config/settings.py").exists():
        stop(f"candidate worktree not found: {worktree}")
    identity = verify_identity(worktree)
    s2, s5, source, sf = load_sources()

    sys.dont_write_bytecode = True
    if str(worktree) not in sys.path:
        sys.path.insert(0, str(worktree))
    from config.settings import APP_VERSION
    if APP_VERSION != EXPECTED_VERSION:
        stop(f"imported APP_VERSION {APP_VERSION} != {EXPECTED_VERSION}")

    poll_seconds = int(source["facts"]["p2_poll_seconds"])
    cards = [build_preview(s5)]
    cards.extend(_panel_preview_cards())
    cards.append(build_confirm(s5, poll_seconds))
    cards.append(build_confirm(s5, poll_seconds, match_media="photo",
                               card_id="photo-only-confirm",
                               scope="photo_only"))
    cards.append(build_confirm(s5, poll_seconds, match_media="photo,video",
                               card_id="photo-video-confirm",
                               scope="photo_video"))
    cards.append(build_result(s5))
    cards.append(build_result(s5, match_media="photo",
                              card_id="photo-only-result",
                              scope="photo_only"))
    cards.append(build_result(s5, match_media="photo,video",
                              card_id="photo-video-result",
                              scope="photo_video"))

    (EVIDENCE / "html").mkdir(parents=True, exist_ok=True)
    for card in cards:
        (EVIDENCE / "html" / f"{card['id']}.html").write_text(
            page_html(card), encoding="utf-8")

    dirty_after = product_dirty(worktree)
    if dirty_after:
        stop(f"candidate worktree became dirty after import: {dirty_after[:300]}")

    old_comparison = {"old_evidence": str(OLD_EVIDENCE_CARDS),
                      "present": OLD_EVIDENCE_CARDS.exists()}
    if OLD_EVIDENCE_CARDS.exists():
        old = json.loads(OLD_EVIDENCE_CARDS.read_text("utf-8"))
        old_by_id = {c["id"]: c for c in old.get("cards", [])}
        mapping = {
            "whole-media-preview": "preview",
            "whole-media-confirm": "confirm",
            "whole-media-result": "result",
        }

        def sig(c):
            msgs = []
            for m in c.get("messages", []):
                if m.get("kind") == "poll":
                    msgs.append(("poll", m.get("question"),
                                 tuple(m.get("options") or []),
                                 m.get("footer")))
                else:
                    btns = tuple((b.get("text"), b.get("callback_data"))
                                 for b in m.get("buttons", []))
                    msgs.append(("bubble", m.get("text"), btns))
            return json.dumps(msgs, ensure_ascii=False, sort_keys=True)

        old_comparison["whole_media_cards_equal_after_normalization"] = {}
        for card in cards:
            if card["id"] not in mapping:
                continue
            oldcard = old_by_id.get(mapping[card["id"]])
            old_comparison["whole_media_cards_equal_after_normalization"][
                card["id"]] = bool(
                oldcard is not None and sig(oldcard) == sig(card))
        old_comparison["all_whole_media_content_equal"] = all(
            old_comparison["whole_media_cards_equal_after_normalization"].values())

    report = {
        "schema": "moderation-release-integration-349/moderation/v1",
        "candidate": identity["candidate"],
        "candidate_tree": identity["candidate_tree"],
        "version": APP_VERSION,
        "glyph_substitution": "⭐ → ★ inside the local HTML only; captured product text keeps ⭐",
        "surface": "Telegram moderation cards: preview / confirm / result for whole, photo-only and photo+video media restriction",
        "not_official_client": True,
        "fresh_render_on_exact_candidate": True,
        "source_binding": {
            "source_facts_file": identity["source_facts_file"],
            "source_facts_sha256": identity["source_facts_sha256"],
            "source_evidence": "evidence/moderation-fix-d08e-r3 (read-only; hashes in source_facts)",
            "p2_events": source["p2_events"],
            "p2_poll_id": source["facts"]["p2_poll_id"],
            "p2_poll_seconds": source["facts"]["p2_poll_seconds"],
            "p2_poll_seconds_quote": source["facts"]["p2_poll_seconds_quote"],
            "p3_poll_seconds_not_used": source["facts"]["p3_poll_seconds"],
            "moderation_ui_same_as_2_58_347": identity["moderation_ui_same_as_2_58_347"],
            "ui_files_current": identity["ui_files_current"],
            "existing_release_348_visual_comparison": old_comparison,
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
        "candidate": identity["candidate"],
        "version": APP_VERSION,
        "cards": [c["id"] for c in cards],
        "old_comparison": old_comparison,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
