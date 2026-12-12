#!/usr/bin/env python3
"""Temporary executor wrapper: continuous real-LLM natural journeys P1/P2/P3.

Natural text -> real Dispatcher/L1 -> real panel preview -> current sp:ic ->
order/invoice -> real PreCheckoutQuery + successful_payment updates -> real
PollAnswer ballots -> vote close -> effect -> order/ledger. Candidate files are
not modified; this wrapper records raw model JSON and the journey records.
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

from services import shop_votes as votes
from tests.support.virtual_semantic import (
    build_product_llm,
    build_semantic_stack,
    has_product_llm,
    load_product_config_cache,
    model_identity,
)
from tests.support.virtual_semantic_scenario import (
    MEDIA_ALLOWED_PERMISSIONS,
    MEDIA_RESTRICT_PERMISSIONS,
    MUTE_PERMISSIONS,
    SemanticCase,
    run_continuous_journey,
)
from tests.support.virtual_telegram_log import start_run

P1 = "Бот, ограничь @u5005 отправлять сообщения на полтора часа"
P2 = "Бот, запрети @u6003 присылать фото и видео на двое суток"
P3 = "Бот, снова разреши @u6003 отправлять медиа"

OWNER = 9001
BUYERS = (7001, 7002, 7003)
TARGET_P1 = 5005
TARGET_P2 = 6003
BOT_ID = 30000


class RecordingLLM:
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

    def _record(self, *, method, started, raw, messages, kwargs, **extra):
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


def _people():
    from scripts.run_virtual_semantic import _default_participants
    return _default_participants(
        primary_target=TARGET_P1,
        alternative_target=TARGET_P2,
        ambiguous_targets=(6101, 6102),
        primary_buyer=BUYERS[0],
        alternative_buyer=BUYERS[1],
        ambiguous_buyer=BUYERS[2],
    )


def _cases(price: int) -> list[SemanticCase]:
    voters = tuple(BUYERS)
    return [
        SemanticCase(
            case_id="p1_mute",
            text=P1,
            actor=BUYERS[0],
            capability="mute",
            duration_seconds=5400,
            target_user_id=TARGET_P1,
            final_status="restricted",
            permissions=dict(MUTE_PERMISSIONS),
            price=price,
            yes_voters=voters,
        ),
        SemanticCase(
            case_id="p2_media_restrict",
            text=P2,
            actor=BUYERS[0],
            capability="media_restrict",
            duration_seconds=172800,
            target_user_id=TARGET_P2,
            final_status="restricted",
            permissions=dict(MEDIA_RESTRICT_PERMISSIONS),
            price=price,
            yes_voters=voters,
        ),
        SemanticCase(
            case_id="p3_media_allow",
            text=P3,
            actor=BUYERS[0],
            capability="media_allow",
            duration_seconds=None,
            target_user_id=TARGET_P2,
            final_status="member",
            permissions=dict(MEDIA_ALLOWED_PERMISSIONS),
            price=price,
            yes_voters=voters,
        ),
    ]


def _set_policy() -> None:
    policy = votes.VotePolicy(poll_seconds=600, quorum=0)
    votes.vote_policy = lambda *a, **k: policy
    import services.shop_vote_lifecycle as lifecycle_module
    lifecycle_module.vote_policy = lambda *a, **k: policy


async def _run(args) -> int:
    evidence = Path(args.evidence_dir).expanduser().resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    work = Path(args.workdir).expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    result: dict = {
        "verdict": "FAIL",
        "commit": args.commit,
        "product_commit": args.product_commit,
        "product_root": args.product_root,
        "product_binding": PRODUCT_BINDING,
        "phrases": {"p1": P1, "p2": P2, "p3": P3},
        "calls": [],
        "checks": [],
        "cases": [],
        "error": "",
    }
    cache = None
    recorder = None
    sem = None
    run = None
    verdict = "FAIL"
    try:
        cache = await load_product_config_cache()
        if not has_product_llm():
            raise RuntimeError("no product LLM configuration")
        client = build_product_llm()
        recorder = RecordingLLM(client)
        result["model"] = model_identity(client)
        participants = _people()
        sem = await build_semantic_stack(
            work, participants=participants, llm=recorder,
            price=int(args.price), seed=int(args.seed), strict=True,
            initial_star_balances={BUYERS[0]: 10000},
        )
        run = start_run(
            scenario="semantic-populated-virtual-chat",
            seed=int(args.seed),
            config={
                "mode": "semantic",
                "model": result["model"].get("model", ""),
                "price_xtr": int(args.price),
                "cases": ["p1_mute", "p2_media_restrict", "p3_media_allow"],
                "participants": [p.__dict__ for p in participants],
                "phrases": {"p1": P1, "p2": P2, "p3": P3},
            },
            expected=("continuous natural journey: L1 -> preview -> current "
                      "sp:ic -> full payment update cycle -> PollAnswer -> "
                      "effect -> order/ledger"),
            version={
                "commit": args.commit,
                "product_commit": args.product_commit,
                "repo": args.product_root,
                "dirty": None,
            },
            root=evidence,
        )
        run.attach_session(sem.stack.session)
        sem.stack.run_log = run
        _set_policy()
        for case in _cases(int(args.price)):
            recorder.current_case = case.case_id
            case_result = await run_continuous_journey(sem, run, case)
            result["cases"].append({
                "case_id": case_result.case_id,
                "text": case_result.text,
                "ok": case_result.ok,
                "record": case_result.record,
            })
        result["checks"] = list(run.checks)
        result["failed_checks"] = [item["name"] for item in run.checks
                                   if not item["ok"]]
        result["verdict"] = ("PASS" if run.checks and not
                             result["failed_checks"] else "FAIL")
        verdict = result["verdict"]
    except Exception as exc:  # noqa: BLE001 - honest failure evidence
        result["error"] = f"{exc.__class__.__name__}: {exc}"
        traceback.print_exc()
    finally:
        if recorder is not None:
            result["calls"] = recorder.calls
        state = None
        if sem is not None:
            state = sem.stack.session.export_state()
        if run is not None:
            if not result.get("checks"):
                result["checks"] = list(run.checks)
                result["failed_checks"] = [item["name"] for item in run.checks
                                           if not item["ok"]]
            try:
                run.finish(verdict, virtual_state=state)
            except Exception:  # noqa: BLE001 - teardown only
                pass
            result["run_log"] = {"run_id": run.run_id,
                                 "directory": str(run.directory)}
        (evidence / "journey_report.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2,
                       sort_keys=True, default=str) + "\n",
            encoding="utf-8")
        (evidence / "llm_raw.json").write_text(
            json.dumps({
                "model": result.get("model", {}),
                "commit": args.commit,
                "product_commit": args.product_commit,
                "calls": result["calls"],
            }, ensure_ascii=False, indent=2, sort_keys=True,
                default=str) + "\n",
            encoding="utf-8")
        if sem is not None:
            try:
                await sem.close()
            except Exception:  # noqa: BLE001 - teardown only
                pass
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
        "failed": result.get("failed_checks", []),
        "calls": len(result["calls"]),
        "run": result.get("run_log", {}),
        "evidence": str(evidence),
    }, ensure_ascii=False))
    return 0 if result["verdict"] == "PASS" else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence-dir", required=True)
    parser.add_argument("--workdir", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--product-commit", required=True)
    parser.add_argument("--product-root", default="/var/www/admin_bot")
    parser.add_argument("--price", type=int, default=75)
    parser.add_argument("--seed", type=int, default=77)
    return asyncio.run(_run(parser.parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
