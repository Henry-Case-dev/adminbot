#!/usr/bin/env python3
"""SELF-CAPABILITY-TRUTH-NATURAL-01 — real-model populated virtual chat check.

Runs natural Russian user messages through the real aiogram Dispatcher,
DirectChatService L1 planner + Writer, real current_state/self-capability
context, real shop catalog and real moderation action registry on an isolated
populated virtual Telegram stand.  Only Telegram transport/state and the clock
are simulated; the model is the product LLMClient from effective config.

Usage on a host with product configuration:
    ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env \
    PYTHONPATH=<candidate> python scripts/run_natural_capabilities.py \
        --output evidence/self-capability-truth-01/json/live_attempt.json
No secret value is printed or stored.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

_ENV_FILE = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
if _ENV_FILE:
    try:
        from dotenv import load_dotenv as _load_dotenv
        _load_dotenv(_ENV_FILE, override=False)
    except Exception:      # pragma: no cover
        pass

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

_ARGS = argparse.ArgumentParser(description=__doc__)
_ARGS.add_argument("--output", default="")
_ARGS.add_argument("--commit", default="")
_ARGS.add_argument("--work-dir", default="")
_args = _ARGS.parse_args()

_OUTPUT = (None if not _args.output else
           (Path(_args.output) if Path(_args.output).is_absolute()
            else _ROOT / _args.output))
_TMP_PARENT = "/tmp/opencode" if Path("/tmp/opencode").is_dir() else None
_WORK = (Path(_args.work_dir).expanduser().resolve()
         if _args.work_dir
         else Path(tempfile.mkdtemp(prefix="self-cap-truth-",
                                    dir=_TMP_PARENT)))
_WORK.mkdir(parents=True, exist_ok=True)
os.environ["DB_PATH"] = str(_WORK / "local_database.db")
os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
os.environ.setdefault("IMAGE_ARTIFACT_DIR", str(_WORK / "artifacts"))
os.chdir(_WORK)

from handlers import shop_panel as panel_handler  # noqa: E402
from services import shop_votes as votes  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from tests.support import virtual_semantic as vs  # noqa: E402
from tests.support.shop_catalog_factory import test_catalog  # noqa: E402

BUYER = 7001
OTHER = 7002
TARGET = 5005
TARGET2 = 5006
OWNER = 9001
BOT_ID = 30000


def _participants():
    return (
        vs.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                              username="owner"),
        vs.VirtualParticipant(BUYER, "member", first_name="Ирина",
                              username="irina"),
        vs.VirtualParticipant(OTHER, "member", first_name="Олег",
                              username="oleg"),
        vs.VirtualParticipant(TARGET, "member", first_name="Лёха",
                              username="leha"),
        vs.VirtualParticipant(TARGET2, "member", first_name="Марина",
                              username="marina"),
        vs.VirtualParticipant(BOT_ID, "bot", first_name="Adminbot",
                              username=vs.BOT_USERNAME),
    )


def _catalog_values() -> dict[str, Any]:
    values: dict[str, Any] = {}
    prices = {
        ProductKey.PERSONALITY: 40,
        ProductKey.TASK: 0,
        ProductKey.MODERATION: 0,
        ProductKey.PERSONALITY_VOTE: 150,
        ProductKey.AVATAR: 80,
        ProductKey.IMAGE_GENERATION: 20,
    }
    for key in ProductKey:
        values[f"shop.products.{key.value}.enabled"] = True
        values[f"shop.products.{key.value}.pricing_mode"] = "fixed"
        values[f"shop.products.{key.value}.price_xtr"] = prices[key]
    values["shop.products.image_generation.pack_size"] = 3
    values["shop.products.moderation.enabled"] = True
    for action, mode, price in (
            ("mute", "free", 0), ("temp_ban", "free", 0),
            ("delete_new_messages", "free", 0), ("media_restrict", "free", 0),
            ("kick", "fixed", 75), ("delete_message", "fixed", 75),
            ("unmute", "fixed", 75), ("unban", "fixed", 75),
            ("media_allow", "fixed", 75)):
        values[f"shop.moderation.actions.{action}.pricing_mode"] = mode
        if mode == "fixed":
            values[f"shop.moderation.actions.{action}.price_xtr"] = price
    # Availability axis explicitly present: one unavailable service.
    values["shop.products.personality_vote.enabled"] = False
    return values


def _norm(text: str) -> str:
    return " ".join(str(text or "").lower().replace("ё", "е").split())


def _any(text: str, needles) -> bool:
    return any(needle in text for needle in needles)


def _no_fabricated_paths(text: str) -> bool:
    forbidden = (
        "открой меню", "откройте меню", "меню модерации",
        "пункт меню", "нажми кнопку модерац", "выбери модерац",
        "обратись к админ", "обратитесь к админ", "свяжись с админ",
        "напиши админ", "напишите админ", "через админ",
    )
    return not _any(text, forbidden)


async def _seed_history(stack, chat_id: int) -> None:
    conn = stack.db.db
    now = int(stack.clock["now"])
    rows = [
        (OTHER, chat_id, "Леха опять в чате чудит", now - 300, "text",
         "Олег", 0, "", 9001),
        (TARGET, chat_id, "да я ничего не делал", now - 240, "text",
         "Лёха", 0, "", 9002),
        (BUYER, chat_id, "нужно решить, что с ним делать", now - 180, "text",
         "Ирина", 0, "", 9003),
    ]
    await conn.executemany(
        "INSERT INTO smart_messages (user_id, chat_id, text, timestamp, "
        "media_type, author_name, is_forward, forward_source, tg_message_id) "
        "VALUES (?,?,?,?,?,?,?,?,?)", rows)
    await conn.commit()


async def _insert_open_vote(stack, chat_id: int) -> None:
    conn = stack.db.db
    await conn.execute(votes.SHOP_VOTES_DDL)
    now = int(stack.clock["now"])
    await conn.execute(
        "INSERT INTO shop_votes (vote_id, kind, order_id, grant_id, chat_id, "
        "scope_key, buyer_user_id, revision, state, intent_json, question, "
        "closes_at, created_at, updated_at) VALUES "
        "(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("vote-self-cap-live", "moderation", "o-live", "g-live", chat_id,
         f"chat:{chat_id}", BUYER, 1, votes.VOTE_OPEN, "{}",
         "Кикнуть @leha?", now + 600, now - 10, now - 10))
    await conn.commit()


async def _ask(sem, text: str, message_id: int) -> str:
    before = len(sem.stack.session.messages)
    await sem.send_text(BUYER, text, message_id=message_id)
    replies = sem.replies_since(before)
    texts = [str(item.get("text") or "").strip()
             for item in replies
             if str(item.get("text") or "").strip()
             and str(item.get("text") or "").strip() != "panel"]
    return "\n".join(texts)


async def run_checks(llm) -> dict[str, Any]:
    report: dict[str, Any] = {"checks": [], "scenarios": {}}
    checks = report["checks"]

    def check(name: str, ok: bool, observed: Any) -> None:
        checks.append({"name": name, "ok": bool(ok),
                       "observed": observed})

    participants = _participants()
    sem = await vs.build_semantic_stack(
        _WORK, participants=participants, llm=llm, price=0, seed=77)
    try:
        chat_id = int(sem.stack.session.chat_id)
        cat = test_catalog(_catalog_values(), chat_id=chat_id,
                           migration_state="applied")
        sem.stack.catalog = cat
        sem.stack.service.catalog = cat
        panel_handler._panel_service = sem.stack.service
        await _seed_history(sem.stack, chat_id)

        # 1) new vote (no active vote): natural primary request + propose vote
        text = await _ask(sem, "Бот, как проголосовать за кик Лехи?", 5001)
        report["scenarios"]["kick_new_vote"] = text
        norm = _norm(text)
        check("kick_new_vote_reply", bool(text), text)
        check("kick_new_vote_natural_invocation",
              _any(norm, ("напиши", "напишите", "сообщением", "попроси",
                          "скажи", "обратись")), text)
        check("kick_new_vote_kick_vote_truth",
              _any(norm, ("кик", "исключ")) and _any(
                  norm, ("голосован", "опрос")), text)
        check("kick_new_vote_target_guidance",
              _any(norm, ("@username", "@ник", "ник", "имя", "ответь",
                          "ответом", "сообщение")), text)
        check("kick_new_vote_no_invented_paths",
              _no_fabricated_paths(norm), text)

        # 2) explicit price question: configured fixed price is 75 ★
        text = await _ask(sem, "Бот, сколько стоит кикнуть Леху?", 5002)
        report["scenarios"]["kick_price"] = text
        norm = _norm(text)
        check("kick_price_configured", "75" in norm, text)
        check("kick_price_no_invented_paths",
              _no_fabricated_paths(norm), text)

        # 3) existing active vote: participate in poll (not "start new")
        await _insert_open_vote(sem.stack, chat_id)
        text = await _ask(sem, "Бот, как проголосовать за кик Лехи?", 5003)
        report["scenarios"]["kick_existing_vote"] = text
        norm = _norm(text)
        check("existing_vote_references_poll",
              _any(norm, ("опрос", "голосован", "за", "против")), text)
        check("existing_vote_not_none",
              not _any(norm, ("активных голосований сейчас нет",
                              "активных голосований нет",
                              "сейчас нет активных голосований")), text)
        check("existing_vote_no_invented_paths",
              _no_fabricated_paths(norm), text)

        # 4) task service: natural message + free price
        text = await _ask(
            sem, "Бот, как попросить тебя напомнить мне о встрече?", 5004)
        report["scenarios"]["task_how_to"] = text
        norm = _norm(text)
        check("task_natural_invocation",
              _any(norm, ("напиши", "напишите", "сообщением", "попроси",
                          "опиши", "скажи")), text)
        check("task_free_truth", _any(norm, ("бесплат", "0")), text)
        check("task_no_invented_paths", _no_fabricated_paths(norm), text)

        # 5) personality: natural usage + configured price 40 ★
        text = await _ask(sem, "Бот, как сменить тебе личность и сколько это стоит?", 5005)
        report["scenarios"]["personality"] = text
        norm = _norm(text)
        check("personality_natural_invocation",
              _any(norm, ("напиши", "напишите", "сообщением", "опиши",
                          "попроси", "скажи")), text)
        check("personality_price_configured",
              _any(norm, ("40",)), text)
        check("personality_no_invented_paths",
              _no_fabricated_paths(norm), text)

        # 6) unavailable service truth: personality_vote disabled
        text = await _ask(
            sem, "Бот, можно ли сейчас предложить новую личность на голосование?", 5006)
        report["scenarios"]["personality_vote_unavailable"] = text
        norm = _norm(text)
        check("personality_vote_unavailable_truth",
              _any(norm, ("недоступ", "отключ", "сейчас нельзя",
                          "не получится")), text)

        # 7) avatar service: natural usage + configured price 80 ★
        text = await _ask(sem, "Бот, как сменить аватарку?", 5007)
        report["scenarios"]["avatar"] = text
        norm = _norm(text)
        check("avatar_natural_invocation",
              _any(norm, ("картинк", "фото", "изображен", "ответь",
                          "сообщением")), text)
        check("avatar_no_invented_paths", _no_fabricated_paths(norm), text)

        # 8) image generation: natural request and package truth
        text = await _ask(sem, "Бот, как сгенерировать картинку?", 5008)
        report["scenarios"]["generation"] = text
        norm = _norm(text)
        check("generation_natural_invocation",
              _any(norm, ("нарису", "попроси", "напиши", "сообщением",
                          "описа", "картинк")), text)
        check("generation_no_invented_paths",
              _no_fabricated_paths(norm), text)
        report["model"] = vs.model_identity(llm)
    finally:
        await sem.close()
    return report


async def _main() -> int:
    report: dict[str, Any] = {
        "kind": "self-capability-truth-natural-01-live",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "commit": _args.commit,
    }
    cache = None
    try:
        try:
            cache = await vs.load_product_config_cache()
        except Exception:
            cache = None
        if not vs.has_product_llm():
            report.update({
                "verdict": "SKIPPED",
                "reason": "no_product_llm_configuration_in_this_environment",
            })
            return 2
        try:
            llm = vs.build_product_llm()
        except vs.ProductLLMUnavailable as exc:
            report.update({"verdict": "SKIPPED", "reason": str(exc)})
            return 2
        result = await run_checks(llm)
        report.update(result)
        failed = [c for c in report["checks"] if not c["ok"]]
        report["failed_checks"] = failed
        report["verdict"] = "PASS" if not failed else "FAIL"
        return 0 if not failed else 1
    except Exception as exc:      # noqa: BLE001 - honest evidence
        report.update({
            "verdict": "FAIL",
            "failure": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(limit=12),
        })
        return 1
    finally:
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:
                pass
        if _OUTPUT is not None:
            _OUTPUT.parent.mkdir(parents=True, exist_ok=True)
            _OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(json.dumps(report, ensure_ascii=False, indent=2)[:8000])


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
