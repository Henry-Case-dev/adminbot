#!/usr/bin/env python3
"""Candidate-bound deterministic fixture for a multimodal event delivery.

Runs the real product path (direct_chat_handler -> notify_event -> durable
action_directive_events -> DirectiveRunner -> deliver media -> media_send) on
an isolated SQLite DB and the simulated external Telegram transport
(VirtualTelegramSession). The capture is explicitly a controlled deterministic
fixture, not a real-model semantic run and not the official Telegram client.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import os
import struct
import sys
import tempfile
import time
import uuid
import zlib
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

EVENT_TEXT = "Привет! Что нового?"
CAPTION = "Держи фото"


def _make_png(width: int = 480, height: int = 280) -> bytes:
    """Valid deterministic RGB PNG (no external imaging dependency)."""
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


def _prepare(source: Path) -> None:
    if str(source) not in sys.path:
        sys.path.insert(0, str(source))


async def run(source: Path, out_dir: Path, *, commit: str = "",
              base_commit: str = "", tree: str = "") -> dict:
    _prepare(source)
    os.environ["DB_PATH"] = tempfile.mktemp(prefix="evidence-db-",
                                            suffix=".sqlite")
    out_dir.mkdir(parents=True, exist_ok=True)
    from aiogram import Bot
    from aiogram.dispatcher.event.bases import UNHANDLED
    from aiogram.types import Chat, Message, User

    from handlers import direct_chat as dc_mod
    from services import action_grants as grants
    from services import managed_directives as md
    from services import media_artifacts as ma
    from services.database import DatabaseService
    from tests.support.virtual_telegram_sim import (
        BOT_ID, BOT_TOKEN, VirtualParticipant, VirtualTelegramSession,
    )

    chat_id = -1005778012842
    slavik_id = 7002
    now = int(time.time())
    with tempfile.TemporaryDirectory(prefix="media-events-fixture-") as tmp:
        os.environ["IMAGE_ARTIFACT_DIR"] = str(Path(tmp) / "artifacts")
        db = DatabaseService(str(Path(tmp) / "fixture.db"))
        await db.initialize()
        try:
            art = await ma.store_telegram_bytes_async(
                chat_id, PNG, kind="photo", mime="image/png",
                filename="event_photo.png", db=db)
            grant_result = await grants.issue_grant(
                db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=9001,
                chat_id=chat_id,
                capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
                scope={"params": {"directive": True}},
                source_kind=grants.SOURCE_MANUAL_ADMIN,
                order_id="fixture-" + uuid.uuid4().hex,
                ttl_seconds=3600, now=now)
            assert grant_result.issued and grant_result.grant is not None
            grant = grant_result.grant
            created = await md.create_directive(
                db, owner_user_id=9001, chat_id=chat_id,
                steps=[{"action": "deliver", "text": CAPTION,
                        "media": {"asset_id": art.asset_id},
                        "reply_to": {"$ref": "event.message_id"}}],
                trigger={"kind": "event", "event": "message",
                         "user_id": slavik_id},
                grant_id=grant.grant_id,
                grant_generation=grant.generation,
                limits={"max_runs": 3}, expires_at=now + 3600,
                admin_verified=True, source_text=(
                    "Отправляй это фото в ответ на сообщения Славика"),
                now=now)
            assert created.ok and created.directive is not None, created.reason_code

            session = VirtualTelegramSession(
                chat_id=chat_id, owner_id=9001, member_count=2, strict=True,
                participants=(
                    VirtualParticipant(9001, "owner", first_name="Владелец",
                                       username="owner_test"),
                    VirtualParticipant(slavik_id, "member",
                                       first_name="Славик",
                                       last_name="Славянов",
                                       username="slav_test"),
                ))
            bot = Bot(BOT_TOKEN, session=session)
            service = SimpleNamespace(db=db, llm=None,
                                      handle=lambda *a, **kw: None)
            original_gate = dc_mod.feature_gates.module_enabled
            dc_mod.setup_direct_chat(service, BOT_ID, "adminbot")

            async def _module_off(*args, **kwargs):
                return False

            dc_mod.feature_gates.module_enabled = _module_off
            try:
                message = Message(
                    message_id=6001,
                    date=datetime.fromtimestamp(now, tz=timezone.utc),
                    chat=Chat(id=chat_id, type="supergroup",
                              title="Тестовая"),
                    from_user=User(id=slavik_id, is_bot=False,
                                   first_name="Славик",
                                   username="slav_test"),
                    text=EVENT_TEXT)
                handler_result = await dc_mod.direct_chat_handler(
                    message, bot=bot)
                # Duplicate same update is one occurrence/one effect.
                await dc_mod.direct_chat_handler(message, bot=bot)
            finally:
                dc_mod.feature_gates.module_enabled = original_gate
                dc_mod.setup_direct_chat(None, None, None)

            rows = await (await db.db.execute(
                "SELECT event_key, chat_id, user_id, message_id, content_json "
                "FROM %s WHERE directive_id=?" %
                md.ACTION_DIRECTIVE_EVENTS_TABLE,
                (created.directive.directive_id,))).fetchall()
            assert len(rows) == 1, len(rows)
            content = json.loads(rows[0]["content_json"])

            executor = md.build_tool_executor(
                None, bot, db=db, now_fn=lambda: now + 1)
            run_result = await md.DirectiveRunner(
                db, executor=executor, worker_id="deterministic",
                clock=lambda: now + 1).run_once(now=now + 1)
            assert run_result.ok and run_result.steps_run == 1, run_result
            assert len(session.media_sent) == 1, session.media_sent
            sent = session.media_sent[0]
            assert bytes(sent.get("data") or b"") == PNG
            assert sent.get("kind") == "photo"
            assert sent.get("reply_to_message_id") == 6001

            (out_dir / "reply-photo.png").write_bytes(PNG)
            result = {
                "mode": "deterministic-controlled-fixture",
                "not_a_semantic_model_run": True,
                "label_ru": (
                    "Локальная реконструкция интерфейса Telegram (не "
                    "официальный клиент). Виртуальный Telegram, "
                    "детерминированный прогон."),
                "source_binding": {
                    "candidate_commit": str(commit),
                    "base_commit": str(base_commit),
                    "candidate_tree": str(tree),
                    "file_sha256": {
                        "handlers/direct_chat.py": hashlib.sha256(
                            (source / "handlers/direct_chat.py").read_bytes()
                        ).hexdigest(),
                        "services/managed_directives.py": hashlib.sha256(
                            (source / "services/managed_directives.py")
                            .read_bytes()).hexdigest(),
                        "services/media_artifacts.py": hashlib.sha256(
                            (source / "services/media_artifacts.py")
                            .read_bytes()).hexdigest(),
                    },
                },
                "event_message": {
                    "chat_id": chat_id,
                    "user_id": slavik_id,
                    "message_id": 6001,
                    "author_label": "Славик",
                    "text": content.get("text") or "",
                    "event_key": rows[0]["event_key"],
                },
                "execution": {
                    "directive_id": created.directive.directive_id,
                    "handler_result": str(handler_result),
                    "duplicate_events_stored": len(rows),
                    "media_sent_count": len(session.media_sent),
                    "delivered": [{
                        "kind": sent.get("kind"),
                        "caption": sent.get("caption") or CAPTION,
                        "reply_to_message_id": sent.get("reply_to_message_id"),
                        "size": sent.get("size"),
                        "sha256": sent.get("sha256"),
                        "artifact_id": art.asset_id,
                    }],
                    "caption": CAPTION,
                    "photo_matches_stored_artifact": (
                        hashlib.sha256(PNG).hexdigest() == art.sha256),
                },
            }
            (out_dir / "deterministic-run.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8")
            return result
        finally:
            await db.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=str(
        Path(__file__).resolve().parents[2]))
    parser.add_argument("--out", required=True)
    parser.add_argument("--commit", default="")
    parser.add_argument("--base-commit", default="")
    parser.add_argument("--tree", default="")
    args = parser.parse_args()
    result = asyncio.run(run(Path(args.source).resolve(),
                             Path(args.out).resolve(),
                             commit=args.commit,
                             base_commit=args.base_commit,
                             tree=args.tree))
    print(json.dumps({
        "mode": result["mode"],
        "event_text": result["event_message"]["text"],
        "media_sent_count": result["execution"]["media_sent_count"],
        "photo_matches_stored_artifact": result["execution"][
            "photo_matches_stored_artifact"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
