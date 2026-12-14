#!/usr/bin/env python3
"""Candidate-bound deterministic visual fixture for the Telegram event result.

The real configured external LLM providers were unavailable during this
candidate's verification (403 insufficient_user_quota on the configured apinet
provider and 401 invalid_api_key on the production provider).  This script is
therefore a clearly labelled deterministic/controlled fixture, not a semantic
model run:

* real product entrypoint: ``handlers.direct_chat.direct_chat_handler`` builds
  the event payload and calls ``services.managed_directives.notify_event``;
* real durable store: SQLite DatabaseService + action_directive_events row;
* real execution path: ``DirectiveRunner`` -> loop step -> _loop_data_block ->
  LLM boundary (the only controlled dependency) -> real sender call.

The controlled LLM fails closed unless the actual persisted event text is in
the loop prompt, then returns a short deterministic advice string.  The JSON
captures the actual persisted event text, the actual loop prompt and the
actual text passed to the real sender for rendering.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

CHAT = -1001234567890
USER = 7001
BOT_ID = 12345
BOT_USERNAME = "test_bot"
EVENT_TEXT = "Иду надолго в парк, жарко, солнце, дождя не обещают."
FIXTURE_ANSWER = "Жарко и солнечно: возьми воду, панаму и лёгкую одежду."


def _prepare_imports(source: Path) -> None:
    sys.path.insert(0, str(source))


async def run(source: Path, out_dir: Path) -> dict:
    _prepare_imports(source)
    from aiogram.dispatcher.event.bases import UNHANDLED
    from aiogram.types import Chat, Message, User

    from handlers import direct_chat as dc_mod
    from services import action_grants as grants
    from services import managed_directives as md
    from services.database import DatabaseService
    from services.llm_client import LLMChatResult

    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="shop-event-ctx-") as tmp:
        db = DatabaseService(str(Path(tmp) / "fixture.db"))
        await db.initialize()
        now = int(time.time())
        try:
            grant_result = await grants.issue_grant(
                db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=USER,
                chat_id=CHAT,
                capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
                scope={"params": {"directive": True}},
                source_kind=grants.SOURCE_MANUAL_ADMIN,
                order_id="fixture-" + uuid.uuid4().hex,
                ttl_seconds=3600, now=now)
            assert grant_result.issued and grant_result.grant is not None
            grant = grant_result.grant
            created = await md.create_directive(
                db, owner_user_id=USER, chat_id=CHAT,
                steps=[{"action": "loop",
                        "goal": "Дай короткий совет по новому сообщению.",
                        "tools": ["execute_web_search"]}],
                trigger={"kind": "event", "event": "message",
                         "user_id": USER},
                grant_id=grant.grant_id,
                grant_generation=grant.generation,
                limits={"max_runs": 5}, expires_at=now + 3600,
                source_text=("В ближайшие десять минут помогай мне "
                             "собираться на прогулку. Когда я напишу, какая "
                             "погода и куда собираюсь, ответь одним коротким "
                             "сообщением, что лучше взять с собой."),
                now=now)
            assert created.ok and created.directive is not None, created.reason_code

            service = SimpleNamespace(
                db=db, llm=None,
                handle=lambda *a, **kw: None)
            dc_mod.setup_direct_chat(service, BOT_ID, BOT_USERNAME)
            original_gate = dc_mod.feature_gates.module_enabled

            async def _module_off(*args, **kwargs):
                return False

            dc_mod.feature_gates.module_enabled = _module_off
            try:
                message = Message(
                    message_id=60,
                    date=datetime.fromtimestamp(now, tz=timezone.utc),
                    chat=Chat(id=CHAT, type="supergroup", title="Тестовая"),
                    from_user=User(id=USER, is_bot=False,
                                   first_name="Покупатель"),
                    text=EVENT_TEXT,
                )
                handler_result = await dc_mod.direct_chat_handler(
                    message, bot=object())
            finally:
                dc_mod.feature_gates.module_enabled = original_gate
                dc_mod.setup_direct_chat(None, None, None)
            assert handler_result is UNHANDLED

            cursor = await db.db.execute(
                "SELECT event_key, chat_id, user_id, message_id, content_json "
                "FROM %s WHERE directive_id=?" % md.ACTION_DIRECTIVE_EVENTS_TABLE,
                (created.directive.directive_id,))
            rows = [dict(r) for r in await cursor.fetchall()]
            assert len(rows) == 1
            content = json.loads(rows[0]["content_json"])
            assert content.get("text") == EVENT_TEXT

            prompts: list[str] = []

            class DeterministicLLM:
                async def generate_chat(self, messages, *, temperature=None,
                                        tools=None, tool_choice="auto",
                                        chat_id=None, **kwargs):
                    prompt = "\n".join(str(m.get("content") or "")
                                       for m in messages or ())
                    prompts.append(prompt)
                    if content["text"] not in prompt:
                        raise AssertionError(
                            "event text missing from loop prompt")
                    return LLMChatResult(content=FIXTURE_ANSWER,
                                         tool_calls=None,
                                         finish_reason="stop")

                async def generate(self, messages, **kwargs):
                    return FIXTURE_ANSWER

            class FakeRouter:
                async def dispatch(self, name, arguments, ctx):
                    return ""

            sent: list[dict] = []

            async def sender(chat_id, text, reply_to=None):
                sent.append({"chat_id": int(chat_id), "text": str(text),
                             "reply_to": reply_to})
                return 9001 + len(sent)

            class NoopOverrides:
                async def get(self, chat_id):
                    return None

                async def apply(self, chat_id, document):
                    return True

                async def clear(self, chat_id, *, order_id="", directive_id=""):
                    return True

                async def get_for_user(self, chat_id, user_id):
                    return None

                async def apply_for_user(self, chat_id, user_id, document):
                    return True

                async def clear_for_user(self, chat_id, user_id, *,
                                         order_id="", directive_id=""):
                    return True

            directive = await md.get_directive(
                db, created.directive.directive_id)
            run_at = max(int(time.time()),
                         int(directive.next_due_at or now))
            llm = DeterministicLLM()
            executor = md.build_tool_executor(
                FakeRouter(), None, sender=sender, db=db, llm=llm,
                overrides=NoopOverrides(), now_fn=lambda: run_at)
            run = await md.DirectiveRunner(
                db, executor=executor, worker_id="fixture").run_once(
                    now=run_at)
            assert run.ok and run.steps_run == 1, run
            assert len(sent) == 1 and sent[0]["text"] == FIXTURE_ANSWER
            assert len(prompts) == 1 and EVENT_TEXT in prompts[0]

            result = {
                "mode": "deterministic-controlled-fixture",
                "not_a_semantic_model_run": True,
                "label_ru": (
                    "Детерминированная фикстура: внешняя LLM-граница заменена "
                    "контролируемым ответом; событие, хранилище, loop-данные и "
                    "доставка — реальный продуктовый путь."),
                "event_message": {
                    "chat_id": CHAT, "user_id": USER, "message_id": 60,
                    "author_label": "Покупатель",
                    "text": content["text"],
                    "content_stored": content,
                    "event_key": rows[0]["event_key"],
                },
                "execution": {
                    "directive_id": created.directive.directive_id,
                    "steps_run": run.steps_run,
                    "loop_prompt": prompts[0],
                    "fixture_answer": FIXTURE_ANSWER,
                    "delivered": sent,
                },
                "checks": {
                    "event_row_content_has_text": content.get("text") == EVENT_TEXT,
                    "loop_prompt_contains_event_text": EVENT_TEXT in prompts[0],
                    "one_delivery": len(sent) == 1,
                    "delivery_matches_fixture": sent[0]["text"] == FIXTURE_ANSWER,
                },
            }
            binding_path = source / "SOURCE_BINDING.json"
            if binding_path.exists():
                binding = json.loads(binding_path.read_text(encoding="utf-8"))
                result["source_binding"] = {
                    "candidate": binding.get("candidate"),
                    "candidate_tree": binding.get("candidate_tree"),
                    "product_files_checked": binding.get("product_files_checked"),
                    "result": binding.get("result"),
                }
            else:
                result["source_binding"] = {"source": str(source),
                                            "note": "direct source path"}
            (out_dir / "deterministic-run.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8")
            return result
        finally:
            await db.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    result = asyncio.run(run(Path(args.source).resolve(),
                             Path(args.out).resolve()))
    print(json.dumps({
        "mode": result["mode"],
        "candidate": result["source_binding"].get("candidate"),
        "checks": result["checks"],
        "delivered": result["execution"]["delivered"],
    }, ensure_ascii=False, indent=2))
    return 0 if all(result["checks"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
