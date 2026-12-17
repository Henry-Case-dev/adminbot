#!/usr/bin/env python3
"""Real-model live check for NOSTALGIA-OUTPUT-TRUNCATION-01 on the populated
virtual Telegram stand (isolated SQLite; production DB/Telegram untouched).

Run on the product host with its venv:

    ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env \
      PYTHONPATH=/tmp/nostalgia364/cand \
      /var/www/admin_bot/venv/bin/python \
      evidence/nostalgia-output-truncation-364/run_live_364.py \
      --evidence-dir /tmp/nostalgia364/evidence --commit <sha>
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

# Load product secrets in-process only (never echoed) before product imports.
_ENV_FILE = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
_ENV_LOADED = False
if _ENV_FILE:
    try:
        from dotenv import load_dotenv as _load_dotenv
        _ENV_LOADED = bool(_load_dotenv(_ENV_FILE, override=False))
    except Exception:
        _ENV_LOADED = False

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def _json_safe(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_json_safe(v) for v in value]
    return str(value)


async def _run(commit: str) -> dict:
    report: dict = {
        "candidate_commit": commit,
        "env_file_loaded": bool(_ENV_LOADED),
        "started_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "checks": [],
        "ordinary": [],
        "initiative": [],
        "nostalgia_writer": [],
        "llm_calls": [],
        "limits": [
            "Virtual Telegram transport and isolated temp SQLite only; "
            "production DB/Telegram untouched.",
            "Real product LLMClient built from .env/hot config (read-only); "
            "secrets are never recorded.",
            "Files in evidence/ run_live_364.py are test support, not product runtime.",
        ],
    }
    cache = None
    env = None
    tmp = None
    try:
        from tests.support import virtual_semantic as vs
        from services import hot_config as hot

        try:
            cache = await vs.load_product_config_cache()
        except Exception:
            cache = None
        report["hot_cache_loaded"] = bool(cache is not None)
        if not vs.has_product_llm():
            report["error"] = "no effective product LLM configuration"
            report["verdict"] = "FAIL"
            return report
        llm = vs.build_product_llm()
        report["model"] = vs.model_identity(llm)

        async def _wrap_completion(method_name: str, label: str):
            original = getattr(llm, method_name, None)
            if not callable(original):
                return
            async def wrapped(*args, **kwargs):
                completion = await original(*args, **kwargs)
                try:
                    text = str(getattr(completion, "text", completion) or "")
                    report["llm_calls"].append({
                        "stage": label,
                        "chars": len(text),
                        "finish_reason": str(
                            getattr(completion, "finish_reason", "") or ""),
                    })
                except Exception:
                    pass
                return completion
            setattr(llm, method_name, wrapped)

        await _wrap_completion("generate_with_metadata", "chat")
        await _wrap_completion("generate_worker_with_metadata", "worker")

        from scripts import run_direct_social_acceptance as rsa

        args = SimpleNamespace(llm=llm)
        env, tmp = await rsa._scenario_setup(args, seed=364)
        env.observer.clear_plans()

        def _check(name, expected, actual, ok=None):
            if ok is None:
                ok = expected == actual
            report["checks"].append({
                "name": name, "expected": expected,
                "actual": actual, "ok": bool(ok)})
            return bool(ok)

        async def _latest_ledger(chat_id):
            try:
                cur = await env.db.db.execute(
                    "SELECT output_id, tg_message_id, content_text, output_kind, "
                    "source_feature FROM mca_bot_outputs WHERE chat_id = ? "
                    "ORDER BY output_id DESC LIMIT 1", (int(chat_id),))
                row = await cur.fetchone()
                return dict(row) if row is not None else None
            except Exception:
                return None

        # ── ordinary replies through real Dispatcher -> L1 -> Writer -> send
        ordinary_inputs = [
            ("ordinary_long_paragraphs",
             "Бот, объясни в двух отдельных абзацах, зачем чату помнить "
             "старые разговоры и как это влияет на общение. Пиши по-русски."),
            ("ordinary_short",
             "Бот, сколько будет 13 умножить на 6? Ответь только числом."),
        ]
        for idx, (name, text) in enumerate(ordinary_inputs, start=1):
            before = len(env.session.messages)
            turn = await env.send_user(
                user_id=rsa.OLYA, text=text, tg_id=6400 + idx)
            replies = [r for r in turn.get("replies") or []
                       if str(r.get("text") or "").strip()]
            reply_text = "\n".join(str(r.get("text") or "") for r in replies)
            ledger = await _latest_ledger(env.chat_id)
            item = {
                "name": name,
                "input": text,
                "replies": [
                    {"message_id": r.get("message_id"),
                     "chars": len(str(r.get("text") or "")),
                     "text": str(r.get("text") or "")}
                    for r in replies],
                "reply_chars": len(reply_text),
                "ledger": ledger,
            }
            report["ordinary"].append(item)
            _check(f"{name}_reply_delivered", True, bool(reply_text))
            _check(f"{name}_not_error_phrase", True,
                   not any(rsa._norm(p) and rsa._norm(reply_text) == rsa._norm(p)
                           for p in rsa._ERROR_PHRASES))
            if ledger is not None and ledger.get("content_text") is not None:
                _check(f"{name}_ledger_matches_delivered", True,
                       rsa._norm(str(ledger.get("content_text"))) ==
                       rsa._norm(reply_text))

        # ── initiative replies through real handle_initiative + Direct Writer
        now = int(time.time())
        r1 = await env.seed_message(
            user_id=rsa.OLYA,
            text="Слушайте, в субботу в парке обещают бесплатный джазовый "
                 "фестиваль, может сходить всем чатом?",
            tg_id=6411, timestamp=now - 120)
        r2 = await env.seed_message(
            user_id=rsa.LYOKHA,
            text="Я бы сходил, только не знаю, будет ли там где сесть.",
            tg_id=6412, timestamp=now - 110)
        result, turn = await rsa._initiative_turn(
            env, goal="поддержать общую идею сходить на джазовый фестиваль",
            addressee_user_id=None, refs_row_ids=[r1, r2],
            correlation_id="nostalgia-out-364-inc-1")
        replies = [r for r in turn.get("replies") or []
                   if str(r.get("text") or "").strip()]
        reply_text = "\n".join(str(r.get("text") or "") for r in replies)
        ledger = await _latest_ledger(env.chat_id)
        report["initiative"].append({
            "name": "initiative_shared_topic",
            "status": str(result.get("status") or ""),
            "goal": "поддержать общую идею сходить на джазовый фестиваль",
            "replies": [
                {"message_id": r.get("message_id"),
                 "chars": len(str(r.get("text") or "")),
                 "text": str(r.get("text") or "")}
                for r in replies],
            "reply_chars": len(reply_text),
            "ledger": ledger,
        })
        _check("initiative_sent", "sent", str(result.get("status") or ""))
        _check("initiative_reply_delivered", True, bool(reply_text))
        if ledger is not None and ledger.get("content_text") is not None:
            _check("initiative_ledger_matches_delivered", True,
                   rsa._norm(str(ledger.get("content_text"))) ==
                   rsa._norm(reply_text))

        # ── nostalgia writer real generation + unified delivery
        from services import nostalgia_worker as nw
        from services import mca_intents as mi
        from services.nostalgia_prompts import (
            clean_llm_text, parse_nostalgia_answer, is_unchanged_response)

        worker = nw.NostalgiaWorker(
            env.db, memory=None, store=None, llm=llm,
            bot=env.stack.bot, bot_id=int(getattr(env.stack.bot, "id", 0) or 0))
        candidates = [
            {
                "kind": "year_back", "fact_id": None, "weight": 0.7,
                "text": "[Оля 2025-12-18]: в пятницу после работы мы "
                        "устроили во дворе чаепитие с печеньем и спорили "
                        "о старых сериалах",
                "year_lines": [
                    "[Оля 2025-12-18]: в пятницу после работы мы устроили "
                    "во дворе чаепитие с печеньем и спорили о старых сериалах",
                ],
                "golden_lines": [],
            },
            {
                "kind": "year_back", "fact_id": None, "weight": 0.9,
                "text": "[Лёха 2024-12-18]: на даче под ливнем жарили шашлык, "
                        "Сава уронил мангал, а Оля спасала маринад зонтом",
                "year_lines": [
                    "[Лёха 2024-12-18]: на даче под ливнем жарили шашлык, "
                    "Сава уронил мангал, а Оля спасала маринад зонтом",
                ],
                "golden_lines": [],
            },
            {
                "kind": "year_back", "fact_id": None, "weight": 0.8,
                "text": "[Кирилл 2023-12-18]: купил на распродаже 512 ГБ "
                        "памяти для телефона, чтобы запустить локальную "
                        "модель, но телефон всё равно грелся как утюг",
                "year_lines": [
                    "[Кирилл 2023-12-18]: купил на распродаже 512 ГБ памяти "
                    "для телефона, чтобы запустить локальную модель, но "
                    "телефон всё равно грелся как утюг",
                ],
                "golden_lines": [],
            },
        ]
        for idx, candidate in enumerate(candidates, start=1):
            raw = await worker._llm_once(candidate, env.chat_id)
            verdict, content = parse_nostalgia_answer(raw or "")
            clean = clean_llm_text(
                content if verdict == "say" else (raw or ""))
            entry = {
                "name": f"nostalgia_writer_{idx}",
                "raw": str(raw or ""),
                "raw_chars": len(str(raw or "")),
                "verdict": verdict,
                "clean": clean,
                "clean_chars": len(clean),
                "refused": is_unchanged_response(raw),
            }
            if clean and not entry["refused"]:
                cand = mi.candidate_from_trigger(
                    trigger_kind="nostalgia_due", chat_id=env.chat_id,
                    source="nostalgia", prepared_text_ref="nostalgia:year_back",
                    reason_code="default")
                situation = mi.InitiativeSituation(
                    trigger_kind="nostalgia_due", chat_id=env.chat_id,
                    direct_pending=False, same_event_pending=False,
                    sensitive_moment=False, relations_ok=True,
                    bot_replied_recently=False, reply_needed=False,
                    topic_open=True, open_intent_ids=None,
                    requested_source="nostalgia")
                msg_start = len(env.session.messages)
                rich_start = len(env.session.rich_messages)
                res = await rsa._dcs.handle_initiative(
                    bot=env.stack.bot, chat_id=env.chat_id,
                    situation=situation, candidates=[cand],
                    prepared_text=clean, db=env.db,
                    correlation_id=f"nostalgia-out-364-nost-{idx}")
                delivered = env._collect_new_bot_outputs(msg_start, rich_start)
                delivered_text = "\n".join(
                    str(r.get("text") or "") for r in delivered
                    if str(r.get("text") or "").strip())
                ledger = await _latest_ledger(env.chat_id)
                clean_norm = rsa._norm(clean)
                delivered_norm = rsa._norm(delivered_text)
                words_preserved = (clean_norm.split() ==
                                   delivered_norm.split())
                exact_match = clean_norm == delivered_norm
                only_trailing_punct = bool(
                    clean_norm and delivered_norm
                    and clean_norm.startswith(delivered_norm)
                    and delivered_norm == clean_norm.rstrip(".!?…"))
                entry.update({
                    "initiative_status": str(res.get("status") or ""),
                    "delivered_text": delivered_text,
                    "delivered_chars": len(delivered_text),
                    "delivered_exact_match": exact_match,
                    "delivered_preserves_words": words_preserved,
                    "style_policy_diff": (
                        "" if exact_match else
                        ("trailing_punctuation_removed"
                         if only_trailing_punct else "other")),
                    "ledger": ledger,
                })
                _check(f"nostalgia_writer_{idx}_delivered_preserves_words",
                       True, words_preserved)
                _check(f"nostalgia_writer_{idx}_style_diff_honest",
                       True, exact_match or only_trailing_punct)
                _check(f"nostalgia_writer_{idx}_initiative_sent",
                       "sent", entry["initiative_status"])
            report["nostalgia_writer"].append(entry)

    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        report["finished_at_utc"] = time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if env is not None:
            try:
                await env.close()
            except Exception:
                pass
        if tmp is not None:
            try:
                tmp.cleanup()
            except Exception:
                pass
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:
                pass
    report["verdict"] = (
        "PASS" if report.get("checks")
        and all(c.get("ok") for c in report["checks"])
        and "error" not in report else "FAIL")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence-dir", required=True)
    ap.add_argument("--commit", default="uncommitted")
    args = ap.parse_args(argv)
    report = asyncio.run(_run(args.commit))
    out = Path(args.evidence_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "live-results.json").write_text(
        json.dumps(_json_safe(report), ensure_ascii=False, indent=2),
        encoding="utf-8")
    print(json.dumps({
        "verdict": report.get("verdict"),
        "checks": len(report.get("checks") or []),
        "failed": [c["name"] for c in report.get("checks") or []
                   if not c.get("ok")],
        "error": report.get("error"),
    }, ensure_ascii=False), flush=True)
    return 0 if report.get("verdict") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
