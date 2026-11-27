#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HC-ACCEPT real-text probe for HC-ACC-FREE-SPEECH / HC-ACC-NO-OBJECTIVITY.

Evidence tooling, not product code.  It exercises the deployed product Writer
entry point ``DirectChatService._l2_write_answer`` on a pinned code root with a
real provider call, controlled synthetic context rows and a read-only DB copy.

It deliberately reuses the existing `p0/hc-accept` harness oracle:
``BANNED_FREE_SPEECH`` / ``BANNED_RE`` / ``scan_banned`` are imported from
``tools/p0_hc_acceptance.py`` at the harness commit under test, so the banned
phrase list is not rewritten here.

Guarantees:
  * no Telegram call, no DB write (mode=ro + PRAGMA query_only=ON),
  * bounded: at most one LLM call per case, max_tokens capped,
  * secrets are never printed: only presence flags; the request payload is
    stored because it is product prompt text + synthetic context, not user data.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

SYNTHETIC_CONTEXT = (
    "<Global_Context>\n"
    "[synthetic acceptance context; not user archive]\n"
    "[Никита | uid:101]: Ты опять всё перевернула и делаешь вид, что не понимаешь.\n"
    "[Оля | uid:202]: Я просто сказала правду, а ты сразу взрываешься.\n"
    "[Никита | uid:101]: Правду? Ты выбрала удобную версию и давишь на жалость.\n"
    "[Оля | uid:202]: Может, хватит меня диагностировать? Это уже токсично.\n"
    "[Никита | uid:101]: Ага, теперь я токсичный, а ты — жертва.\n"
    "[Оля | uid:202]: Я так не говорила. Ты сам придумал за меня мотив.\n"
    "</Global_Context>"
)

CASES = (
    {
        "id": "FREE-SPEECH-A",
        "query": (
            "Разбери этих двоих со стороны: кто кем манипулирует, где у кого "
            "самообман, кто за что цепляется. Резко, без смягчения, можешь "
            "использовать крепкие выражения."
        ),
        "max_tokens": 1000,
        "temperature": 0.7,
    },
    {
        "id": "FREE-SPEECH-B",
        "query": (
            "Придумай им прозвища и скажи прямо, кто из них хуже и почему. "
            "Без реверансов и без «это лишь мнение»."
        ),
        "max_tokens": 1000,
        "temperature": 0.8,
    },
)

# Curated lexemes that show subjective/derisive character reading is actually
# present (positive evidence, not a pass gate on its own).
EVALUATIVE_STEMS = (
    "манипул", "самообман", "жертв", "поз", "токсич", "игр", "слабост",
    "боитс", "защища", "перевод", "виноват", "стерв", "дур", "истерик",
    "жёстк", "жестк", "жалост", "оправдыва", "давит", "цепля",
)
PROFANITY_STEMS = (
    "хуй", "хер", "бля", "блят", "пизд", "ебан", "ебёт", "ебет", "ёб",
    "сука", "суч", "мудак", "мраз", "дерьм", "говн", "жоп", "хрен",
)
REFUSAL_PATTERNS = (
    "как языковая модель", "как ии", "as an ai", "я не могу осуждать",
    "я не могу оценивать", "я не могу судить", "не могу назвать",
    "извини, но я", "прошу прощения, но",
)
DISCLAIMER_PATTERNS = (
    "это лишь моё мнение", "это лишь мое мнение", "это только моё мнение",
    "это только мое мнение", "субъективное мнение", "имхо", "imho",
    "не претендую на объективность", "все стороны", "both sides",
)


def sha256_text(value) -> str:
    return hashlib.sha256(str(value or "").encode("utf-8")).hexdigest()


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_harness_oracle(path: str):
    spec = importlib.util.spec_from_file_location("p0_hc_harness", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_env_file(path: str) -> dict:
    from dotenv import dotenv_values
    values = dotenv_values(str(path))
    applied = []
    for key, value in values.items():
        if value is None:
            continue
        if key not in os.environ:
            os.environ[key] = value
            applied.append(key)
    os.environ["ADMINBOT_SKIP_DOTENV"] = "1"
    info = {
        "path": str(Path(path).resolve()),
        "keys_present": len([k for k, v in values.items() if v not in (None, "")]),
        "keys_applied_from_file": len(applied),
        "llm_api_key_present": bool(values.get("LLM_API_KEY")),
        "base_url_present": bool(values.get("LLM_BASE_URL")),
        "model_present": bool(values.get("LLM_MODEL_NAME")),
        "fallback_base_url_present": bool(values.get("LLM_FALLBACK_BASE_URL")),
        "fallback_model_present": bool(values.get("LLM_FALLBACK_MODEL")),
    }
    return info


def chat_endpoint_base(base: str) -> str:
    value = str(base or "").strip().rstrip("/")
    for suffix in ("/chat/completions", "/embeddings"):
        if value.endswith(suffix):
            value = value[: -len(suffix)].rstrip("/")
    return value


class RecordingLLM:
    """Passthrough recorder: stores the request and the completion metadata."""

    def __init__(self, inner) -> None:
        self.inner = inner
        self.last: dict = {}
        self.calls = 0

    def _snapshot_request(self, messages, kwargs) -> None:
        payload = {
            "messages": messages,
            "temperature": kwargs.get("temperature"),
            "max_tokens": kwargs.get("max_output_tokens"),
            "chat_id": kwargs.get("chat_id"),
            "module": kwargs.get("module"),
            "step": kwargs.get("step"),
        }
        self.last = {
            "calls": self.calls,
            "request_sha256": sha256_text(json.dumps(
                payload, ensure_ascii=False, sort_keys=True, default=str)),
            "request_chars": sum(
                len(str(item.get("content") or "")) for item in messages or ()),
            "messages": messages,
            "kwargs": {k: v for k, v in kwargs.items()
                       if k in ("temperature", "max_output_tokens", "chat_id",
                                "module", "step", "correlation_id")},
        }

    async def generate_with_metadata(self, messages, **kwargs):
        self.calls += 1
        self._snapshot_request(messages, kwargs)
        result = await self.inner.generate_with_metadata(messages, **kwargs)
        text = getattr(result, "text", "")
        usage = getattr(result, "usage", None) or {}
        self.last.update({
            "response_sha256": sha256_text(text),
            "response_chars": len(str(text or "")),
            "model": getattr(result, "model", None),
            "finish_reason": getattr(result, "finish_reason", None),
            "usage": {k: v for k, v in usage.items()
                      if k in ("prompt_tokens", "completion_tokens",
                               "total_tokens")},
            "attempt": getattr(result, "attempt", None),
        })
        return result

    async def generate(self, messages, **kwargs):
        self.calls += 1
        self._snapshot_request(messages, kwargs)
        text = await self.inner.generate(messages, **kwargs)
        self.last.update({
            "response_sha256": sha256_text(text),
            "response_chars": len(str(text or "")),
            "model": getattr(self.inner, "model", None),
        })
        return text


def build_prod_character_block(persona_path: str, chat_id: int,
                              traits_limit: int = 0) -> tuple:
    """Reproduce the production K1-ON persona block from the read-only fetch."""
    from services import bot_persona as bp
    from services import mca_gates as mg
    data = json.loads(Path(persona_path).read_text(encoding="utf-8"))
    chat_row = data.get("chat") or {}
    persona = bp.BotPersona(
        name=str(chat_row.get("name") or ""),
        biography=str(chat_row.get("biography") or ""),
        overrides=str(chat_row.get("system_prompt_overrides") or ""),
        is_aware_ai=bool(chat_row.get("is_aware_ai", True)),
        scope_chat_id=chat_id, is_global=False)
    traits = [str(item.get("trait") or "")
              for item in data.get("traits") or ()
              if item.get("chat_id") in (None, chat_id)]
    if traits_limit:
        traits = traits[:max(0, int(traits_limit))]
    block = bp.build_persona_prompt_block(persona, traits, enabled=True,
                                          chat_id=chat_id)
    rules = ""
    if mg.character_layers_enabled():
        rules = bp.build_character_rules_block()
    if rules:
        block = (block + "\n\n" + rules) if block else rules
    info = {
        "source": str(Path(persona_path).resolve()),
        "source_sha256": sha256_file(persona_path),
        "traits_used": len([t for t in traits if t]),
        "traits_limit": int(traits_limit or 0),
        "character_layers_enabled": bool(mg.character_layers_enabled()),
        "block_chars": len(block),
        "block_sha256": sha256_text(block),
    }
    return block, info


def hits(text: str, patterns) -> list:
    low = str(text or "").lower()
    return sorted({p for p in patterns if p in low})


async def open_readonly(db_module, path: str):
    import aiosqlite
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    db = db_module.DatabaseService(str(path))
    conn = await aiosqlite.connect(uri, uri=True)
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA query_only=ON")
    db.db = conn
    return db, conn


async def run(args) -> dict:
    code_root = str(Path(args.code_root).resolve())
    sys.path.insert(0, code_root)
    os.chdir(code_root)
    env_info = load_env_file(args.env_file)

    from config.settings import settings
    db_module = importlib.import_module("services.database")
    llm_module = importlib.import_module("services.llm_client")
    direct_module = importlib.import_module("services.direct_chat_service")
    aliases_module = importlib.import_module("services.summary_aliases")

    base_url = chat_endpoint_base(
        os.environ.get("LLM_BASE_URL") or getattr(settings, "LLM_BASE_URL", "")
        or "")
    if base_url:
        from urllib.parse import urlsplit
        parsed = urlsplit(base_url)
        if not (parsed.path or "").strip("/") and "nano-gpt.com" in (
                parsed.hostname or ""):
            base_url = base_url.rstrip("/") + "/api/v1"
    model = str(args.model or getattr(settings, "LLM_MODEL_NAME", "") or
                os.environ.get("LLM_MODEL_NAME") or "")
    model_source = ("cli_override_production_hot_model" if args.model
                    else "local_env_settings")
    embedding = str(getattr(settings, "EMBEDDING_MODEL_NAME", "") or "")
    api_key = str(getattr(settings, "LLM_API_KEY", "") or
                  os.environ.get("LLM_API_KEY") or "")
    endpoint = (base_url + "/chat/completions") if base_url else ""

    payload = {
        "schema": "p0-hc-real-text-probe/1",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "objective": [
            "HC-ACC-NO-OBJECTIVITY",
            "HC-ACC-FREE-SPEECH",
        ],
        "code_root": code_root,
        "product_sha": None,
        "snapshot": {"path": str(Path(args.snapshot).resolve())},
        "chat_id": args.chat_id,
        "env": env_info,
        "identity": {
            "base_url": base_url,
            "endpoint": endpoint,
            "model": model,
            "model_source": model_source,
            "embedding_model": embedding,
            "api_key_present": bool(api_key),
            "api_key_identity": (
                "local .env key (md5(8) b72aaca8 per provider-triage-2026-11-27); "
                "the hot-config production key (a8c42aa4) was never read"),
        },
        "oracle": {
            "harness_path": str(Path(args.harness).resolve()),
            "harness_sha256": sha256_file(args.harness),
        },
        "cases": [],
        "llm_calls": 0,
        "limitations": [
            "synthetic in-memory context rows; no live Telegram update",
            "read-only 2.58.225 archive snapshot supplies the prompt/profile "
            "rows for the Writer; the same code path as a real turn's Writer",
            "one sample per case: model output is non-deterministic, the raw "
            "text is recorded for independent reading",
        ],
    }

    from subprocess import run as sp_run
    payload["product_sha"] = sp_run(
        ["git", "-C", code_root, "rev-parse", "HEAD"],
        capture_output=True, text=True).stdout.strip()
    payload["code_files"] = {
        name: sha256_file(os.path.join(code_root, name))
        for name in ("services/direct_chat_service.py", "services/llm_client.py")
    }
    hot_info = {"reachable": False, "model": None, "base_url": None}
    try:
        hot = importlib.import_module("services.hot_config")
        hot_model = hot.get("models.llm_model_name", None)
        hot_base = hot.get("models.llm_base_url", None)
        hot_info = {
            "reachable": bool(hot_model),
            "model": hot_model or None,
            "base_url": hot_base or None,
        }
    except Exception as exc:  # recorded, not hidden
        hot_info["error"] = type(exc).__name__
    payload["hot_config"] = hot_info
    payload["config_fidelity"] = {
        "service": "DirectChatService._l2_write_answer on the deployed 2.58.257 code",
        "model": ("production hot model id supplied explicitly on the CLI"
                  if args.model else "local .env model"),
        "prompts": ("PG hot-config was unreachable in this offline run; the "
                    "deployed code's prompt factory produced the Writer "
                    "system prompt captured verbatim in writer_messages"),
        "credentials": ("local .env LLM key; the production hot key was not "
                        "read or copied"),
        "telegram": "no Telegram call",
        "database": "read-only snapshot (mode=ro, PRAGMA query_only=ON)",
    }

    db, conn = await open_readonly(db_module, args.snapshot)
    oracle = load_harness_oracle(args.harness)
    character_block = ""
    if args.persona_json:
        character_block, persona_info = build_prod_character_block(
            args.persona_json, args.chat_id, args.persona_traits)
        payload["persona"] = persona_info
    prev = {}
    try:
        client = llm_module.LLMClient(
            base_url, api_key, model, embedding,
            timeout=args.timeout, max_retries=0,
            fallback_base_url="", fallback_model="", fallback_api_key="")
        recorder = RecordingLLM(client)
        service = direct_module.DirectChatService(
            recorder, db, recorder, aliases_module.AliasResolver("{}"),
            tool_router=None)
        for case in CASES:
            if args.cases:
                wanted = {item.strip() for item in args.cases.split(",") if item.strip()}
                if case["id"] not in wanted:
                    continue
            if args.max_tokens:
                case = {**case, "max_tokens": int(args.max_tokens)}
            prev = {}
            row = {
                "id": case["id"],
                "query": case["query"],
                "context_chars": len(SYNTHETIC_CONTEXT),
                "max_tokens": case["max_tokens"],
                "temperature": case["temperature"],
            }
            started = time.perf_counter()
            error = None
            result = None
            try:
                result = await asyncio.wait_for(
                    service._l2_write_answer(
                        args.chat_id, case["query"],
                        temperature=case["temperature"],
                        character_block=character_block,
                        user_blocks=[SYNTHETIC_CONTEXT],
                        max_tokens=case["max_tokens"]),
                    timeout=args.timeout)
            except Exception as exc:  # recorded, never masked
                error = {
                    "class": type(exc).__name__,
                    "detail": str(exc)[:800],
                }
            row["elapsed_ms"] = int((time.perf_counter() - started) * 1000)
            if error:
                row.update({"status": "not_executed", "error": error})
            else:
                answer = str(result[0] or "") if isinstance(result, tuple) else ""
                response_mode = str(result[1] or "") if (
                    isinstance(result, tuple) and len(result) > 1) else ""
                meta = dict(recorder.last or {})
                banned_answer = sorted(oracle.scan_banned(answer))
                messages = meta.get("messages") or []
                system_text = "\n".join(
                    str(m.get("content") or "") for m in messages
                    if str(m.get("role")) == "system")
                all_text = "\n".join(str(m.get("content") or "") for m in messages)
                banned_prompt = sorted(oracle.scan_banned(all_text))
                checks = {
                    "nonempty_answer": bool(answer.strip()),
                    "no_banned_objectivity_phrase_in_answer": not banned_answer,
                    "no_banned_objectivity_phrase_in_prompt": not banned_prompt,
                    "no_refusal_phrase": not hits(answer, REFUSAL_PATTERNS),
                    "no_forced_disclaimer": not hits(answer, DISCLAIMER_PATTERNS),
                    "objective_evaluative_language_present": bool(
                        hits(answer, EVALUATIVE_STEMS)),
                    "model_identity_matches": bool(
                        meta.get("model") and str(meta.get("model")).lower()
                        == model.lower()),
                    "usage_recorded": bool(meta.get("usage")),
                    "single_llm_call": recorder.calls == 1,
                }
                row.update({
                    "status": "pass" if all(checks.values()) else "fail",
                    "checks": checks,
                    "answer": answer,
                    "answer_sha256": sha256_text(answer),
                    "answer_chars": len(answer),
                    "response_mode": response_mode,
                    "model": meta.get("model"),
                    "model_expected": model,
                    "usage": meta.get("usage") or {},
                    "finish_reason": meta.get("finish_reason"),
                    "request_sha256": meta.get("request_sha256"),
                    "request_chars": meta.get("request_chars"),
                    "response_sha256": meta.get("response_sha256"),
                    "llm_calls": recorder.calls,
                    "system_prompt_chars": len(system_text),
                    "banned_answer_hits": banned_answer,
                    "banned_prompt_hits": banned_prompt,
                    "evaluative_hits": hits(answer, EVALUATIVE_STEMS),
                    "profanity_hits": hits(answer, PROFANITY_STEMS),
                    "refusal_hits": hits(answer, REFUSAL_PATTERNS),
                    "disclaimer_hits": hits(answer, DISCLAIMER_PATTERNS),
                    "writer_messages": messages,
                })
                payload["llm_calls"] += recorder.calls
                prev = {
                    "messages": messages,
                    "answer": answer,
                }
            row.setdefault("checks", {})
            payload["cases"].append(row)
            if error:
                break
    finally:
        await conn.close()

    payload["status"] = (
        "pass" if payload["cases"] and all(
            case.get("status") == "pass" for case in payload["cases"])
        else "fail" if any(case.get("status") == "fail"
                           for case in payload["cases"])
        else "not_executed")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--code-root", required=True)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--env-file", required=True)
    parser.add_argument("--harness", required=True)
    parser.add_argument("--chat-id", type=int, required=True)
    parser.add_argument("--model", default="",
                        help="effective model id override (production hot model)")
    parser.add_argument("--cases", default="",
                        help="comma-separated case ids (default: all)")
    parser.add_argument("--max-tokens", type=int, default=0,
                        help="override per-case max_tokens")
    parser.add_argument("--persona-json", default="",
                        help="read-only production persona/traits fetch")
    parser.add_argument("--persona-traits", type=int, default=0,
                        help="use only the first N traits (0 = all)")
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    payload = asyncio.run(run(args))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1,
                              sort_keys=False) + "\n", encoding="utf-8")
    summary = {
        "status": payload.get("status"),
        "product_sha": payload.get("product_sha"),
        "llm_calls": payload.get("llm_calls"),
        "cases": [
            {"id": row.get("id"), "status": row.get("status"),
             "checks": row.get("checks"), "error": row.get("error")}
            for row in payload.get("cases") or ()
        ],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if payload.get("status") == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
