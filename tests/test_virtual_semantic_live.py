"""Live semantic run on the virtual populated chat with the real product LLM.

This test is intentionally skipped unless both:

* the product LLM configuration is present in this process
  (``config.settings``/``hot_config`` — the live host loads its own env), and
* ``ADMINBOT_VIRTUAL_SEMANTIC_LIVE=1`` explicitly opts in to spending real
  model calls.

It is never replaced by a mock: the deterministic harness test covers the
structural wiring.  Run it on the host that owns the product configuration.
"""
from __future__ import annotations

import os

import pytest

from scripts import run_virtual_semantic as driver
from tests.support import virtual_semantic as vs


def _live_requested() -> bool:
    return os.environ.get("ADMINBOT_VIRTUAL_SEMANTIC_LIVE") == "1"


pytestmark = [
    pytest.mark.skipif(not _live_requested(),
                       reason="set ADMINBOT_VIRTUAL_SEMANTIC_LIVE=1 to spend "
                              "real model calls"),
]


@pytest.mark.asyncio
async def test_live_semantic_virtual_chat(tmp_path):
    cache = await vs.load_product_config_cache()
    try:
        if not vs.has_product_llm():
            pytest.skip("no effective product LLM configuration "
                        "(hot config / settings)")
        llm = vs.build_product_llm()
        args = driver._parser().parse_args([
            "--evidence-dir", str(tmp_path / "evidence"),
            "--commit", os.environ.get(
                "ADMINBOT_VIRTUAL_SEMANTIC_COMMIT", ""),
            "--product-commit", os.environ.get(
                "ADMINBOT_VIRTUAL_SEMANTIC_PRODUCT_COMMIT", ""),
            "--price", "75",
        ])
        outcome = await driver.run_scenario(args, llm)
    finally:
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:      # noqa: BLE001
                pass
    assert outcome.verdict == "PASS", outcome.transcript["failed_checks"]
    checks = {item["name"]: item for item in outcome.checks}
    assert checks["primary_preview"]["actual"] == "preview"
    assert checks["cancel_no_charge"]["actual"] == 0
    assert checks["cancel_no_orders"]["actual"] == 0
