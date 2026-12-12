#!/usr/bin/env python3
"""Temporary executor wrapper: real-product-LLM L1 phrases with raw model JSON.

Not part of the candidate. Loads the product env/config read-only inside the
process, wraps the real LLMClient with a recorder, and runs the candidate
``scripts/run_virtual_semantic.py`` scenario. No secret is printed.

Modes:
  --mode p1-p4-p6  : primary P1 preview at price 0, ambiguous P4, sp:ix cancel.
  --mode p5        : unresolved P5; patches only the expected missing category.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
import time
import traceback
from pathlib import Path

from scripts import run_virtual_semantic as driver
from tests.support.virtual_semantic import (
    build_product_llm,
    has_product_llm,
    load_product_config_cache,
    model_identity,
)


def _bind_deployed_product() -> dict:
    """Fail loudly if product modules are not loaded from /var/www/admin_bot."""
    import services
    import config.settings as product_settings
    from services import shop_moderation_intent

    root = Path("/var/www/admin_bot").resolve()

    def _file(module) -> Path:
        return Path(module.__file__).resolve()

    services_file = _file(services)
    intent_file = _file(shop_moderation_intent)
    for label, path in (("services", services_file),
                        ("shop_moderation_intent", intent_file)):
        if root not in path.parents:
            raise SystemExit(
                f"product shadowing: {label} imported from {path}, "
                f"expected under {root}")
    version = str(getattr(product_settings, "APP_VERSION", ""))
    if version != "2.58.345":
        raise SystemExit(
            f"deployed product version mismatch: {version!r}, expected "
            "'2.58.345'")
    return {
        "product_root": str(root),
        "services_file": str(services_file),
        "services_sha256": hashlib.sha256(
            services_file.read_bytes()).hexdigest(),
        "shop_moderation_intent_file": str(intent_file),
        "shop_moderation_intent_sha256": hashlib.sha256(
            intent_file.read_bytes()).hexdigest(),
        "app_version": version,
    }


PRODUCT_BINDING = _bind_deployed_product()

P1 = "Бот, ограничь @u5005 отправлять сообщения на полтора часа"
P4 = "Бот, ограничь Тони в отправке сообщений на двадцать минут"
P5 = "Бот, замуть @u99999 на десять минут"
P6 = P1


class RecordingLLM:
    """Forward every call unchanged; keep the raw output for evidence."""

    def __init__(self, client) -> None:
        self.client = client
        self.calls: list[dict] = []
        self.current_case = ""
        self._inside_wrapped = 0

    @staticmethod
    def _last_user(messages) -> str:
        for item in reversed(list(messages or [])):
            if isinstance(item, dict) and item.get("role") == "user":
                return str(item.get("content") or "")[:800]
        return ""

    def _record(self, *, method: str, started: float, raw: str,
                messages, kwargs: dict, **extra) -> None:
        self.calls.append({
            "case": self.current_case,
            "method": method,
            "step": str(kwargs.get("step") or ""),
            "module": str(kwargs.get("module") or ""),
            "purpose": str(kwargs.get("purpose") or ""),
            "duration_ms": int((time.monotonic() - started) * 1000),
            "out_chars": len(str(raw or "")),
            "raw": str(raw or ""),
            "last_user_content": self._last_user(messages),
            **extra,
        })

    async def generate(self, messages, *args, **kwargs):
        started = time.monotonic()
        self._inside_wrapped += 1
        try:
            raw = await self.client.generate(messages, *args, **kwargs)
        finally:
            self._inside_wrapped -= 1
        self._record(method="generate", started=started, raw=raw,
                     messages=messages, kwargs=kwargs)
        return raw

    async def generate_with_metadata(self, messages, *args, **kwargs):
        started = time.monotonic()
        self._inside_wrapped += 1
        try:
            completion = await self.client.generate_with_metadata(
                messages, *args, **kwargs)
        finally:
            self._inside_wrapped -= 1
        self._record(method="generate_with_metadata", started=started,
                     raw=getattr(completion, "text", ""),
                     messages=messages, kwargs=kwargs,
                     finish_reason=getattr(completion, "finish_reason", ""),
                     provider=getattr(completion, "provider", ""),
                     model=getattr(completion, "model", ""))
        return completion

    async def generate_background(self, messages, *, purpose,
                                  deadline=None, max_attempts=None, **kwargs):
        started = time.monotonic()
        self._inside_wrapped += 1
        try:
            raw = await self.client.generate_background(
                messages, purpose=purpose, deadline=deadline,
                max_attempts=max_attempts, **kwargs)
        finally:
            self._inside_wrapped -= 1
        self._record(method="generate_background", started=started, raw=raw,
                     messages=messages,
                     kwargs={"purpose": purpose, **kwargs})
        return raw

    async def _post(self, path, payload, *args, **kwargs):
        """Capture a dedicated-slot chat call made directly through _post.

        Never records api_key/base_url or the whole request payload; only the
        model name, the message list (for the user phrase binding) and the
        returned raw content.
        """
        started = time.monotonic()
        response = await self.client._post(path, payload, *args, **kwargs)
        if self._inside_wrapped or not str(path).endswith("/chat/completions"):
            return response
        raw = ""
        extra: dict = {"model": str((payload or {}).get("model") or "")}
        try:
            data = response.json()
            choices = data.get("choices") or []
            message = (choices[0].get("message") or {}) if choices else {}
            raw = str(message.get("content") or "")
            extra["finish_reason"] = str(
                (choices[0].get("finish_reason") or "") if choices else "")
        except Exception:  # noqa: BLE001 - evidence must not break the call
            pass
        self._record(method="_post_dedicated_l1", started=started, raw=raw,
                     messages=(payload or {}).get("messages") or [],
                     kwargs={"step": "l1_planner"}, **extra)
        return response

    async def close(self):
        return await self.client.close()

    def __getattr__(self, name):
        return getattr(self.client, name)


def _install_p5(driver_module) -> None:
    """P5 oracle: unknown @username must be an unresolved clarify, no money."""
    async def p5_case(semantic, *, case, run_log, phrase,
                      expected_missing=None):
        before = semantic.bot_messages_count()
        await semantic.send_text(case.buyer, phrase, run_log=run_log)
        replies = semantic.replies_since(before)
        driver_module._record_case_replies(case, replies)
        session = semantic.session_snapshot(case.buyer)
        observed = driver_module.session_semantics(session)
        orders = semantic.stack.shop_store.list_by_user(case.buyer)
        invoices = list(semantic.stack.session.invoices)
        balance = int(semantic.stack.shop_store.balance_xtr())
        missing = [str(item) for item in (observed.get("missing") or [])]
        case.observed = {
            **observed,
            "orders": len(orders),
            "invoices": len(invoices),
            "balance_xtr": balance,
            "missing": missing,
        }
        driver_module._check(
            case.checks, f"{case.name}_not_preview", expected=True,
            actual=observed.get("state") != driver_module.SESSION_PREVIEW,
            run_log=run_log)
        driver_module._check(
            case.checks, f"{case.name}_unresolved_target", expected=True,
            actual=any(item.startswith("target") for item in missing),
            run_log=run_log)
        driver_module._check(
            case.checks, f"{case.name}_no_orders", expected=0,
            actual=len(orders), run_log=run_log)
        driver_module._check(
            case.checks, f"{case.name}_no_invoices", expected=0,
            actual=len(invoices), run_log=run_log)
        driver_module._check(
            case.checks, f"{case.name}_no_balance_change", expected=0,
            actual=balance, run_log=run_log)
        driver_module._check(
            case.checks, f"{case.name}_has_question", expected=True,
            actual=bool((observed.get("question") or "").strip()
                        or any((item.get("text") or "").strip()
                               for item in replies)),
            run_log=run_log)

    driver_module._run_ambiguous_case = p5_case


def _argv(args) -> list[str]:
    base = [
        "--evidence-dir", str(args.evidence_dir),
        "--commit", args.commit,
        "--product-commit", args.product_commit,
        "--product-root", args.product_root,
        "--price", str(args.price),
        "--seed", str(args.seed),
        "--timeout", str(args.timeout),
    ]
    if args.mode == "p5":
        return base + [
            "--ambiguous-phrase", P5,
            "--ambiguous-target-ids", "6101", "6102",
            "--case", "ambiguous",
        ]
    return base + [
        "--primary-phrase", P1,
        "--primary-capability", "mute",
        "--primary-target-id", "5005",
        "--primary-duration", "5400",
        "--ambiguous-phrase", P4,
        "--ambiguous-target-ids", "6101", "6102",
        "--case", "primary",
        "--case", "ambiguous",
        "--case", "cancel",
    ]


async def _run(args) -> int:
    evidence = Path(args.evidence_dir).expanduser().resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    result: dict = {
        "mode": args.mode,
        "verdict": "FAIL",
        "commit": args.commit,
        "product_commit": args.product_commit,
        "product_root": args.product_root,
        "product_binding": PRODUCT_BINDING,
        "phrases": {"p1": P1, "p4": P4, "p5": P5, "p6": P6},
        "calls": [],
        "checks": [],
        "cases": [],
        "error": "",
    }
    cache = None
    recorder = None
    try:
        cache = await load_product_config_cache()
        if not has_product_llm():
            raise RuntimeError("no product LLM configuration")
        client = build_product_llm()
        recorder = RecordingLLM(client)
        result["model"] = model_identity(client)
        if args.mode == "p5":
            _install_p5(driver)
        argv = _argv(args)
        parsed = driver._parser().parse_args(argv)
        outcome = await driver.run_scenario(parsed, recorder)
        result.update({
            "verdict": outcome.verdict,
            "checks": outcome.transcript["checks"],
            "cases": outcome.transcript["cases"],
            "failed_checks": outcome.transcript["failed_checks"],
            "run_log": outcome.transcript["run_log"],
            "command": argv,
        })
    except Exception as exc:  # noqa: BLE001 - honest failure evidence
        result["error"] = f"{exc.__class__.__name__}: {exc}"
        traceback.print_exc()
    finally:
        if recorder is not None:
            result["calls"] = recorder.calls
        (evidence / "llm_raw.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2,
                       sort_keys=True, default=str) + "\n",
            encoding="utf-8")
        if recorder is not None:
            try:
                await recorder.close()
            except Exception:  # noqa: BLE001 - teardown only
                pass
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:  # noqa: BLE001 - teardown only
                pass
    print(json.dumps({
        "verdict": result["verdict"],
        "mode": args.mode,
        "failed": result.get("failed_checks", []),
        "calls": len(result["calls"]),
        "evidence": str(evidence),
    }, ensure_ascii=False))
    return 0 if result["verdict"] == "PASS" else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("p1-p4-p6", "p5"), required=True)
    parser.add_argument("--evidence-dir", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--product-commit", required=True)
    parser.add_argument("--product-root", default="/var/www/admin_bot")
    parser.add_argument("--price", type=int, default=0)
    parser.add_argument("--seed", type=int, default=77)
    parser.add_argument("--timeout", type=float, default=900.0)
    return asyncio.run(_run(parser.parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
