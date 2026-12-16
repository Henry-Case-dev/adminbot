#!/usr/bin/env python3
"""Isolated populated virtual-Telegram run for SHOP-UNIVERSAL-MEDIA-EVENTS-01.

Runs a natural multimodal event/conditional task through the real product
planner (configured product LLM, read-only configuration), durable directive
store/runner and real media store, while only the external Telegram/Telegram
transport is simulated by ``tests.support.virtual_telegram_sim``.

Scenario:
* a populated synthetic chat with aliases/username/user ids (Славик etc.);
* the owner task request is natural Russian with a real attached photo
  reference: «Отправляй эту фотографию в ответ на каждое сообщение Славика
  в течение 7 дней»;
* the real product task planner compiles the typed plan from the model output;
* a participant message from Славик passes through the real Direct Chat
  handler/notify_event event entry and schedules the durable directive;
* the product process restarts (durable DB + virtual Telegram state survive),
  the same Telegram event is replayed (dedupe), and the directive runner sends
  the actual retrieved photo bytes in reply to Славика's message;
* a message from another participant does not trigger the obligation.

The record carries a ``required_later_acceptance`` checklist for the
extended SHOP-UNIVERSAL-ACCEPT-01 real-model run (media clarification by bare
photo/reply, explicit reference forms/negatives, kind-first send routing,
panel draft retention, captionless semantic media and fetch_media context).
Secrets are never printed. If the container/VPS has no product LLM
configuration this script writes an explicit UNVERIFIED_PLATFORM_GAP record
and exits non-zero; no model output is fabricated.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import shutil
import struct
import sys
import tempfile
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any


def _make_png(width: int = 480, height: int = 280) -> bytes:
    """Valid deterministic RGB PNG for the simulated external Telegram."""
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            raw.extend((
                40 + int(120 * x // max(1, width - 1)),
                90 + int(80 * y // max(1, height - 1)),
                160 - int(60 * x // max(1, width - 1)),
            ))

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" +
            _chunk(b"IHDR", ihdr) +
            _chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            _chunk(b"IEND", b""))


PNG = _make_png()


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="")
    parser.add_argument(
        "--env-file",
        default=os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", ""))
    parser.add_argument("--work-root", default="")
    parser.add_argument("--commit", default="")
    parser.add_argument("--base-commit", default="")
    parser.add_argument("--tree", default="")
    return parser.parse_args()


_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

ARGS = _args()
OUTPUT_PATH = (Path(ARGS.output).expanduser().resolve()
               if ARGS.output else None)
if ARGS.env_file:
    try:
        from dotenv import load_dotenv
        load_dotenv(ARGS.env_file, override=False)
    except Exception:
        pass

if ARGS.work_root:
    WORK_ROOT = Path(ARGS.work_root).expanduser().resolve()
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    _OWNS_WORK_ROOT = False
else:
    WORK_ROOT = Path(tempfile.mkdtemp(prefix="adminbot-media-events-"))
    _OWNS_WORK_ROOT = True
ARTIFACT_ROOT = WORK_ROOT / "artifacts"
ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)

os.environ["DB_PATH"] = str(WORK_ROOT / "local_database.db")
os.environ["IMAGE_ARTIFACT_DIR"] = str(ARTIFACT_ROOT)
os.environ["TELEGRAM_LOCAL"] = "0"
os.environ.pop("SUMMARY_EMERGENCY_DISABLE", None)
os.chdir(WORK_ROOT)

# Product imports only after isolation env is in place.
import aiogram  # noqa: E402
from aiogram.types import Chat, Message, PhotoSize, User  # noqa: E402
from config.settings import settings  # noqa: E402
import config.settings as _settings_module  # noqa: E402
from handlers import direct_chat as _direct_chat  # noqa: E402
from services import action_grants as grants  # noqa: E402
from services import addressee_resolution  # noqa: E402
from services import managed_directives as md  # noqa: E402
from services import media_artifacts as ma  # noqa: E402
from services import media_references as mr  # noqa: E402
from services import shop_task_plan as stp  # noqa: E402
from services import tool_schemas  # noqa: E402
from services.llm_client import LLMClient  # noqa: E402
from services.tool_router import ToolDeps, ToolRouter  # noqa: E402
from tests.support import virtual_telegram_sim as vts  # noqa: E402
from tests.support.virtual_telegram_log import start_run  # noqa: E402
from tests.support.virtual_semantic import (  # noqa: E402
    ProductLLMUnavailable, build_product_llm, has_product_llm,
    load_product_config_cache, model_identity, seed_identity_directory,
)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _binding() -> dict[str, Any]:
    root = _REPO_ROOT
    files = (
        "services/media_artifacts.py", "services/media_references.py",
        "services/managed_directives.py", "services/shop_task_plan.py",
        "handlers/direct_chat.py", "services/direct_chat_service.py",
        "scripts/run_universal_media_events_semantic.py",
    )
    hashes = {}
    for rel in files:
        path = root / rel
        if path.exists():
            hashes[rel] = _sha256_file(path)
    return {
        "commit": ARGS.commit,
        "base_commit": ARGS.base_commit,
        "tree": ARGS.tree,
        "file_sha256": hashes,
    }


def _write(payload: dict[str, Any]) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2, default=str)
    if OUTPUT_PATH is not None:
        OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT_PATH.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)


def _finish_viewer(run_log, result, stack=None):
    if run_log is None:
        return
    try:
        for item in result.get("checks") or ():
            run_log.check(str(item.get("name")),
                          expected=item.get("expected"),
                          actual=item.get("actual"),
                          ok=bool(item.get("ok")))
        state = None
        if stack is not None:
            try:
                state = stack.session.export_state()
            except Exception:
                state = None
        status = str(result.get("status") or "FAIL")
        verdict = "PASS" if status == "PASS" else (
            "PARTIAL" if status == "UNVERIFIED_PLATFORM_GAP" else "FAIL")
        run_log.finish(verdict, virtual_state=state,
                       notes=str(result.get("error") or result.get("gap") or ""))
    except Exception:
        pass


async def _run() -> int:
    started = datetime.now(timezone.utc).isoformat()
    result: dict[str, Any] = {
        "task": "SHOP-UNIVERSAL-MEDIA-EVENTS-01",
        "kind": "populated-virtual-telegram-real-product-model",
        "started_at": started,
        "candidate": _binding(),
        "product_code_version": str(getattr(
            _settings_module, "APP_VERSION",
            getattr(settings, "APP_VERSION", ""))),
        "python": sys.version.split()[0],
        "aiogram_version": str(getattr(aiogram, "__version__", "")),
        "environment": {
            "telegram": "VirtualTelegramSession (simulated external Telegram)",
            "database": "temporary isolated SQLite under work root",
            "artifacts": str(ARTIFACT_ROOT),
            "config": "read-only product config / env-file (no production writes)",
        },
        "checks": [],
        "events": [],
        "required_later_acceptance": [
            "SHOP-UNIVERSAL-ACCEPT-01 real configured product model: natural "
            "task request with attached media, planner media validation, "
            "clarification asked and answered by a bare photo and by a "
            "photo reply with/without caption (exact-once recompile/preview)",
            "durable media reference survives restart and pruning; deliver "
            "explicit asset_id/media/ref_id/ref/token forms resolve the exact "
            "chat-scoped artifact and reject wrong-chat/expired/forged refs",
            "event/conditional trigger (media kind, semantic captionless "
            "photo, weekdays/time window/tz, roster author, duplicate dedupe, "
            "self-trigger suppression) sends actual media after restart",
            "kind-first delivery for document image, animation/GIF, sticker, "
            "video_note, voice, audio, video and honest unsupported error",
            "active panel draft media refs survive cleanup/restart; terminal/"
            "cancelled/expired draft releases them; fetch_media resolves "
            "durable saved/context refs; normalized payload keeps public "
            "media_refs",
        ],
    }
    source_config = None
    prod_pg = None
    try:
        source_config = await load_product_config_cache()
        prod_pg = getattr(source_config, "pg", None) if source_config else None
    except Exception:
        source_config = None
    llm = None
    if has_product_llm():
        try:
            llm = build_product_llm()
            result["model"] = model_identity(llm)
        except Exception as exc:
            result["model"] = {"error": type(exc).__name__}
            llm = None
    if prod_pg is not None:
        try:
            await prod_pg.close()
        except Exception:
            pass
    if llm is None:
        result["status"] = "UNVERIFIED_PLATFORM_GAP"
        result["gap"] = (
            "No configured product LLM is available in this environment "
            "(base_url/api_key/model missing). Provide --env-file with the "
            "product configuration or run on the authorized VPS environment; "
            "no real-model call was made and no model result was fabricated.")
        result["finished_at"] = datetime.now(timezone.utc).isoformat()
        _write(result)
        return 2

    stack = None
    run_log = None
    try:
        chat_id = int(vts.DEFAULT_CHAT)
        owner = int(vts.DEFAULT_OWNER)
        slavik_id = 7002
        alex_id = 7003
        buyers_id = 7001
        participants = (
            vts.VirtualParticipant(
                owner, "owner", first_name="Владелец",
                username="owner_test"),
            vts.VirtualParticipant(
                buyers_id, "member", first_name="Покупатель",
                username="buyer_test"),
            vts.VirtualParticipant(
                slavik_id, "member", first_name="Славик",
                last_name="Славянов", username="slav_test",
                nickname="Славик"),
            vts.VirtualParticipant(
                alex_id, "member", first_name="Алексей",
                last_name="Алексеев", username="alex_test",
                nickname="Лёха"),
        )
        now_dt = datetime.fromtimestamp(
            int(time.time()), tz=timezone.utc).replace(microsecond=0)
        stack_dir = WORK_ROOT / "stack"
        stack_dir.mkdir(parents=True, exist_ok=True)
        stack = await vts.build_stack(
            stack_dir, price=0, member_count=len(participants),
            owner_id=owner, participants=participants, strict=True,
            now=now_dt)
        await seed_identity_directory(stack, participants, chat_id=chat_id)
        run_log = start_run(
            scenario="lp-media-events-photo-repeat", seed=17,
            config={"chat_id": chat_id, "mode": "real-model",
                    "participants": [
                        {"user_id": p.user_id, "name": p.display_name,
                         "username": p.username, "role": p.role}
                        for p in participants]},
            expected=("natural multimodal event task with attached photo "
                      "survives restart and delivers the actual photo bytes "
                      "in reply to the participant event once"),
            version={"repo": str(_REPO_ROOT), "commit": ARGS.commit,
                     "tree": ARGS.tree, "dirty": None})
        run_log.attach_session(stack.session)
        stack.run_log = run_log
        result["simulator_run_id"] = run_log.run_id
        result["simulator_run_dir"] = run_log.directory.name
        run_log.event(
            "chat_initialized", source="virtual_telegram",
            chat_id=chat_id, participants=[
                {"user_id": p.user_id, "name": p.display_name,
                 "username": p.username} for p in participants])
        result["events"].append({
            "kind": "virtual_chat_initialized",
            "chat_id": chat_id,
            "participants": [{
                "user_id": p.user_id, "name": p.display_name,
                "username": p.username,
            } for p in participants],
        })
        # Durable task attachment: real bytes are persisted through the
        # simulated Telegram file API into media_artifacts.
        file_id = "fid-universal-media-task-photo"
        stack.session.register_file(
            file_id, PNG, file_path="photos/task_photo.png", mime="image/png")
        persisted = await mr.persist_descriptor(
            chat_id,
            {"kind": "photo", "file_id": file_id,
             "file_unique_id": "uniq-universal-media-task-photo",
             "mime": "image/png", "filename": "task_photo.png",
             "message_id": 5001},
            bot=stack.bot, db=stack.db, source="current", download=True)
        photo_ref = mr.public_candidate(persisted)
        if run_log is not None:
            run_log.event(
                "task_photo_persisted", source="scenario",
                asset_id=photo_ref.get("asset_id"),
                stored=photo_ref.get("stored"),
                sha256=hashlib.sha256(PNG).hexdigest())
        result["events"].append({
            "kind": "task_photo_persisted",
            "asset_id": photo_ref.get("asset_id"),
            "stored": photo_ref.get("stored"),
            "sha256": hashlib.sha256(PNG).hexdigest(),
        })

        # Natural request through the real product task planner and real
        # configured model. No precompiled plan is supplied.
        request_text = (
            "Отправляй эту фотографию в ответ на каждое сообщение Славика "
            "в течение 7 дней.")
        tools = await tool_schemas.active_tools_for_chat(chat_id)
        roster = await addressee_resolution.build_roster(
            chat_id=chat_id, db=stack.db, bot=stack.bot,
            text=request_text, now_ts=int(stack.clock["now"]))
        tz_name = "Europe/Moscow"
        try:
            from services import chat_clock
            resolved, _src, _cv = await chat_clock.resolve_chat_timezone(
                chat_id)
            if resolved:
                tz_name = str(resolved)
        except Exception:
            pass
        if run_log is not None:
            run_log.event(
                "user_message", source="virtual_participant",
                user_id=owner, message_id=5001, text=request_text,
                attachments=[{"kind": "photo",
                              "asset_id": photo_ref.get("asset_id"),
                              "stored": photo_ref.get("stored")}])
        order = stp.TaskPlanRequest(
            chat_id=chat_id, buyer_user_id=owner,
            duration_seconds=7 * 86400,
            media_refs=(photo_ref,))
        outcome = await stp.compile_plan_outcome(
            llm=llm, order=order, text=request_text, tools=tools,
            now=int(stack.clock["now"]), timezone=tz_name, roster=roster,
            media_refs=(photo_ref,))
        result["model_plan"] = {
            "attempts": outcome.attempts,
            "repaired": outcome.repaired,
            "reason": outcome.reason,
            "detail": outcome.detail,
            "clarification": (
                outcome.clarification.__dict__
                if outcome.clarification is not None else None),
            "plan": outcome.plan,
        }
        result["checks"].append({
            "name": "natural_request_compiled_by_real_model",
            "expected": True, "actual": bool(outcome.ok),
            "ok": bool(outcome.ok),
        })
        if run_log is not None:
            run_log.event(
                "model_plan_result", source="product_model",
                ok=bool(outcome.ok), attempts=outcome.attempts,
                repaired=bool(outcome.repaired), reason=outcome.reason,
                plan=outcome.plan)
        if not outcome.ok or outcome.plan is None:
            result["status"] = "FAIL"
            result["finished_at"] = datetime.now(timezone.utc).isoformat()
            _finish_viewer(run_log, result, stack)
            _write(result)
            return 1
        plan = outcome.plan
        grant = await grants.issue_grant(
            stack.db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=owner,
            chat_id=chat_id,
            capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
            scope={"params": {"directive": True}},
            source_kind=grants.SOURCE_MANUAL_ADMIN,
            order_id="sim-task-order",
            ttl_seconds=10 * 86400, now=int(stack.clock["now"]))
        assert grant.issued and grant.grant is not None, grant.reason
        created = await md.create_directive(
            stack.db, owner_user_id=owner, chat_id=chat_id,
            steps=plan["steps"], trigger=plan["trigger"],
            grant_id=grant.grant.grant_id,
            grant_generation=grant.grant.generation,
            source_text=request_text,
            source_kind=md.SOURCE_SHOP_ORDER,
            order_id="sim-task-order",
            limits=plan.get("limits") or {},
            targets=plan.get("targets") or {},
            expires_at=plan.get("expires_at"),
            starts_at=plan.get("starts_at"),
            actor_source="simulator", now=int(stack.clock["now"]))
        result["checks"].append({
            "name": "plan_materialized_as_durable_directive",
            "expected": True, "actual": bool(created.ok),
            "ok": bool(created.ok),
            "reason": created.reason_code,
        })
        if not created.ok or created.directive is None:
            result["status"] = "FAIL"
            result["finished_at"] = datetime.now(timezone.utc).isoformat()
            _finish_viewer(run_log, result, stack)
            _write(result)
            return 1
        directive_id = created.directive.directive_id
        if run_log is not None:
            run_log.event(
                "directive_created", source="product_db",
                directive_id=directive_id,
                trigger=created.directive.trigger,
                steps=created.directive.steps)
        result["events"].append({
            "kind": "directive_created",
            "directive_id": directive_id,
            "trigger": created.directive.trigger,
            "steps": created.directive.steps,
        })

        # Wire the real Direct Chat event entry (notify_event path) with the
        # real product event handler on the virtual stack.
        original_module_enabled = _direct_chat.feature_gates.module_enabled
        service = SimpleNamespace(
            db=stack.db, llm=llm,
            handle=lambda *a, **kw: None)
        _direct_chat.setup_direct_chat(service, stack.bot.id, "adminbot")
        try:
            async def _module_off(*args, **kwargs):
                return False
            _direct_chat.feature_gates.module_enabled = _module_off
            if run_log is not None:
                run_log.event(
                    "user_message", source="virtual_participant",
                    user_id=slavik_id, message_id=6001,
                    text="Привет! Что нового?")
            slavik_msg = Message(
                message_id=6001,
                date=datetime.fromtimestamp(
                    int(stack.clock["now"]), tz=timezone.utc),
                chat=Chat(id=chat_id, type="supergroup",
                          title="Виртуальная тестовая"),
                from_user=User(id=slavik_id, is_bot=False,
                               first_name="Славик",
                               username="slav_test"),
                text="Привет! Что нового?")
            await _direct_chat.direct_chat_handler(
                slavik_msg, bot=stack.bot)
            # A different participant message must not trigger an obligation
            # scoped to Славик.
            if run_log is not None:
                run_log.event(
                    "user_message", source="virtual_participant",
                    user_id=alex_id, message_id=6002, text="А я Лёха.")
            alex_msg = Message(
                message_id=6002,
                date=datetime.fromtimestamp(
                    int(stack.clock["now"]) + 1, tz=timezone.utc),
                chat=Chat(id=chat_id, type="supergroup",
                          title="Виртуальная тестовая"),
                from_user=User(id=alex_id, is_bot=False,
                               first_name="Алексей",
                               username="alex_test"),
                text="А я Лёха.")
            await _direct_chat.direct_chat_handler(
                alex_msg, bot=stack.bot)
        finally:
            _direct_chat.setup_direct_chat(None, None, None)
            _direct_chat.feature_gates.module_enabled = original_module_enabled
        rows = await (await stack.db.db.execute(
            "SELECT event_key, chat_id, user_id, message_id, content_json "
            "FROM %s WHERE directive_id=?" % md.ACTION_DIRECTIVE_EVENTS_TABLE,
            (directive_id,))).fetchall()
        event_rows = [dict(r) for r in rows]
        if run_log is not None:
            run_log.event(
                "directive_event_rows", source="product_db",
                rows=event_rows)
        result["events"].append({
            "kind": "event_rows_after_participant_messages",
            "rows": event_rows,
        })
        result["checks"].append({
            "name": "event_from_target_participant_scheduled_once",
            "expected": 1, "actual": len(event_rows),
            "ok": len(event_rows) == 1
            and int(event_rows[0]["user_id"]) == slavik_id,
        })

        # Restart the product process: durable DB + virtual Telegram state
        # persist; all in-memory product services are recreated.
        stack = await vts.restart(stack)
        if run_log is not None:
            run_log.attach_session(stack.session)
            stack.run_log = run_log
            run_log.event("process_restart", source="scenario",
                          at=int(stack.clock["now"]))
        result["events"].append({
            "kind": "product_restarted",
            "at": int(stack.clock["now"]),
        })
        # Replay the same Telegram event after restart (must dedupe).
        service2 = SimpleNamespace(db=stack.db, llm=llm,
                                   handle=lambda *a, **kw: None)
        _direct_chat.setup_direct_chat(service2, stack.bot.id, "adminbot")
        try:
            async def _module_off2(*args, **kwargs):
                return False
            _direct_chat.feature_gates.module_enabled = _module_off2
            await _direct_chat.direct_chat_handler(
                slavik_msg, bot=stack.bot)
        finally:
            _direct_chat.setup_direct_chat(None, None, None)
            _direct_chat.feature_gates.module_enabled = original_module_enabled
        rows_after = await (await stack.db.db.execute(
            "SELECT event_key FROM %s WHERE directive_id=?" %
            md.ACTION_DIRECTIVE_EVENTS_TABLE,
            (directive_id,))).fetchall()
        result["checks"].append({
            "name": "duplicate_update_after_restart_deduped",
            "expected": 1, "actual": len(rows_after),
            "ok": len(rows_after) == 1,
        })

        # Real durable executor with the existing ToolRouter (no second loop)
        # and the simulated Telegram transport; actually send the photo.
        router = ToolRouter(ToolDeps(search=None, memory=None, db=stack.db))
        before_media = len(stack.session.media_sent)
        executor = md.build_tool_executor(
            router, stack.bot, db=stack.db, llm=llm,
            now_fn=lambda: int(stack.clock["now"]))
        runner = md.DirectiveRunner(
            stack.db, executor=executor, worker_id="semantic-sim",
            clock=lambda: int(stack.clock["now"]))
        # The real Direct event entry records its occurrence with the product
        # wall clock; align the controlled virtual clock to that durable due
        # slot instead of assuming it equals the frozen stand start second.
        due_directive = await md.get_directive(stack.db, directive_id)
        due_slot = int(getattr(due_directive, "next_due_at", 0) or 0)
        if due_slot > int(stack.clock["now"]):
            stack.advance(due_slot - int(stack.clock["now"]))
        target_now = max(int(stack.clock["now"]), due_slot) + 2
        stack.advance(max(0, target_now - int(stack.clock["now"])))
        run_result = await runner.run_once(now=target_now)
        sent = stack.session.media_sent[before_media:]
        result["events"].append({
            "kind": "directive_run",
            "result": run_result.__dict__,
            "media_sent": [{
                "kind": item.get("kind"),
                "chat_id": item.get("chat_id"),
                "reply_to_message_id": item.get("reply_to_message_id"),
                "size": item.get("size"),
                "sha256": item.get("sha256"),
            } for item in sent],
        })
        actual_bytes_match = (
            len(sent) == 1
            and bytes(sent[0].get("data") or b"") == PNG
            and sent[0].get("reply_to_message_id") == 6001)
        result["checks"].append({
            "name": "actual_photo_bytes_sent_in_reply_to_event_after_restart",
            "expected": True, "actual": actual_bytes_match,
            "ok": bool(actual_bytes_match),
        })
        # A second runner claim / duplicate event yields no second send.
        second = await md.DirectiveRunner(
            stack.db, executor=executor, worker_id="semantic-sim-2",
            clock=lambda: int(stack.clock["now"])).run_once(
                now=target_now + 3)
        sent_after = stack.session.media_sent[before_media:]
        result["checks"].append({
            "name": "no_duplicate_effect_after_second_run_and_replay",
            "expected": 1, "actual": len(sent_after),
            "ok": len(sent_after) == 1,
            "second_reason": second.reason_code,
        })
        final = await md.get_directive(stack.db, directive_id)
        result["final_directive"] = {
            "state": final.state if final else "",
            "run_count": final.run_count if final else 0,
            "event_counter": final.event_counter if final else 0,
        }
        if run_log is not None:
            run_log.event(
                "directive_final", source="product_db",
                state=result["final_directive"]["state"],
                run_count=result["final_directive"]["run_count"],
                media_sent=[{"kind": item.get("kind"),
                             "sha256": item.get("sha256"),
                             "reply_to_message_id": item.get("reply_to_message_id")}
                            for item in sent_after])
        passed = all(item.get("ok") for item in result["checks"])
        result["status"] = "PASS" if passed else "FAIL"
        result["finished_at"] = datetime.now(timezone.utc).isoformat()
        _finish_viewer(run_log, result, stack)
        _write(result)
        return 0 if passed else 1
    except Exception as exc:
        result["status"] = "ERROR"
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["finished_at"] = datetime.now(timezone.utc).isoformat()
        _finish_viewer(run_log, result, stack)
        _write(result)
        return 1
    finally:
        if stack is not None:
            try:
                await stack.close()
            except Exception:
                pass
        _direct_chat.setup_direct_chat(None, None, None)


if __name__ == "__main__":
    _rc = __import__("asyncio").run(_run())
    if _OWNS_WORK_ROOT:
        os.chdir(_REPO_ROOT)
        shutil.rmtree(WORK_ROOT, ignore_errors=True)
    raise SystemExit(_rc)
