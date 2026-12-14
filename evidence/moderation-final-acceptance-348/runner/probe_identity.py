#!/usr/bin/env python3
"""Read-only identity/config probe for the isolated exact-1fa worktree.

Loads the product .env only inside this process; never prints secret values.
Does not call the model provider (scenario runs make the bounded attempts).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import harness_348 as h  # noqa: E402


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    import config.settings as settings_module
    from config.settings import settings
    from services.shop_store import SHOP_SCHEMA_VERSION
    from tests.support.virtual_semantic import (
        build_product_llm,
        has_product_llm,
        load_product_config_cache,
        model_identity,
    )
    identity = h.candidate_identity()
    cache = await load_product_config_cache()
    result = {
        "identity": identity,
        "app_version": str(getattr(settings_module, "APP_VERSION", "")),
        "shop_schema_version": str(SHOP_SCHEMA_VERSION),
        "config_cache_loaded": cache is not None,
        "has_product_llm": has_product_llm(),
        "python": sys.version,
        "model": None,
        "errors": [],
    }
    llm = None
    try:
        if has_product_llm():
            llm = build_product_llm()
            result["model"] = model_identity(llm)
    except Exception as exc:  # noqa: BLE001
        result["errors"].append(f"{exc.__class__.__name__}: {exc}")
    finally:
        if llm is not None:
            try:
                await llm.close()
            except Exception:  # noqa: BLE001
                pass
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:  # noqa: BLE001
                pass
    out = Path(args.out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2,
                              sort_keys=True, default=str) + "\n",
                   encoding="utf-8")
    print(json.dumps({
        "identity_ok": identity["ok"],
        "app_version": result["app_version"],
        "has_product_llm": result["has_product_llm"],
        "config_cache_loaded": result["config_cache_loaded"],
        "model": result["model"],
        "errors": result["errors"],
    }, ensure_ascii=False))
    return 0 if identity["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
