"""Exact-candidate probe: personality_vote applies a real persona override
through ``BotPersonaPort`` into the existing ``bot_persona`` store and that
override is rendered into the Writer persona prompt block, then restored on
expiry.

The external Telegram/Stars boundaries and the database pool are simulated
(FakeTelegramSession + the repository's stateful asyncpg pool double), while
the real Dispatcher, shop payment/order/vote lifecycle, BotPersonaPort,
bot_persona resolver/renderer and controlled clock are product code.
"""
from __future__ import annotations

import asyncio
import json
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services import bot_persona as bp  # noqa: E402
from services import shop_votes as votes  # noqa: E402
from services import shop_vote_lifecycle as lifecycle_module  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_orders import OrderStatus  # noqa: E402
from services.shop_vote_lifecycle import BotPersonaPort  # noqa: E402
from tests.support.vote_simulation import (  # noqa: E402
    DEFAULT_CHAT,
    build_stack,
    latest_vote,
    personality_target,
    publish_via_worker,
    purchase,
)
from tests.test_bot_persona import _FakeDB, _FakePool  # noqa: E402


async def main() -> int:
    checks: list[dict] = []

    def check(name: str, expected, actual) -> None:
        ok = expected == actual
        checks.append({"name": name, "expected": expected, "actual": actual,
                       "ok": ok})
        if not ok:
            raise AssertionError(
                f"{name}: expected {expected!r}, got {actual!r}")

    now = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
    work = Path(tempfile.mkdtemp(prefix="lp-services-355-vote-persona-",
                                 dir="/tmp/opencode"))
    fake_db = _FakeDB()
    fake_db.personas[DEFAULT_CHAT] = {
        "name": "Тестовый бот",
        "biography": "",
        "system_prompt_overrides": "исходная личность",
        "is_aware_ai": True,
        "updated_at": datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc),
    }
    pool = _FakePool(fake_db)
    bp.set_persona_pool(pool)

    import services.chat_params as chat_params
    orig_ensure = chat_params.ensure_scope_profile

    async def _noop_ensure(*_a, **_k):
        return False

    chat_params.ensure_scope_profile = _noop_ensure

    orig_policy = votes.vote_policy
    orig_lifecycle_policy = lifecycle_module.vote_policy
    policy = votes.VotePolicy(poll_seconds=600, quorum=0)

    def _policy(*_a, **_k):
        return policy

    votes.vote_policy = _policy
    lifecycle_module.vote_policy = _policy
    stack = None
    try:
        members = {uid: "member" for uid in (11, 12, 13, 14, 5005)}
        stack = await build_stack(
            work, price=0, member_count=6, members=members,
            persona=BotPersonaPort(), now=now)
        order = await purchase(
            stack, ProductKey.PERSONALITY_VOTE, price=0, buyer=7001,
            duration_seconds=3600,
            target=personality_target(text="голосованная личность"))
        await publish_via_worker(stack)
        vote = latest_vote(stack, order.order_id)
        check("native_poll_open", votes.VOTE_OPEN, vote.state)

        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        check("vote_executed", votes.VOTE_EXECUTED, row.state)
        check("order_delivered", OrderStatus.DELIVERED,
              stack.shop_store.get(order.order_id).status)

        # Real BotPersonaPort persisted through the existing bot_persona store.
        persona = await bp.resolve_bot_persona(DEFAULT_CHAT)
        check("bot_persona_override_persisted", "голосованная личность",
              persona.overrides)
        block = bp.build_persona_prompt_block(persona, enabled=True)
        check("writer_persona_block_has_voted_character", True,
              "Характер: голосованная личность" in block)
        check("writer_persona_block_keeps_name", True,
              "Имя: Тестовый бот" in block)

        # Controlled expiry restores the baseline into the same persona row.
        stack.advance(3601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        check("vote_expired", votes.VOTE_EXPIRED, row.state)
        restored = await bp.resolve_bot_persona(DEFAULT_CHAT)
        check("bot_persona_baseline_restored", "исходная личность",
              restored.overrides)
        restored_block = bp.build_persona_prompt_block(restored, enabled=True)
        check("writer_block_restored_baseline", True,
              "Характер: исходная личность" in restored_block)
        check("writer_block_no_voted_character_after_expiry", False,
              "голосованная личность" in restored_block)
    finally:
        if stack is not None:
            await stack.close()
        votes.vote_policy = orig_policy
        lifecycle_module.vote_policy = orig_lifecycle_policy
        chat_params.ensure_scope_profile = orig_ensure
        bp.reset_persona_pool()
        shutil.rmtree(work, ignore_errors=True)

    out = {
        "probe": "lp-services-355-vote-persona",
        "candidate": "04a1bab1a3189611273501ade366fe0a0cafef1f",
        "candidate_tree": "950ab9f791ce91a0b3d92ba6cebc0c73d014b251",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "all_passed": all(c["ok"] for c in checks),
        "checks_total": len(checks),
        "checks_passed": sum(1 for c in checks if c["ok"]),
        "checks": checks,
    }
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "checks"},
                     ensure_ascii=False))
    for c in checks:
        print(("PASS" if c["ok"] else "FAIL"), c["name"],
              repr(c["expected"]), "==", repr(c["actual"]))
    return 0 if out["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
