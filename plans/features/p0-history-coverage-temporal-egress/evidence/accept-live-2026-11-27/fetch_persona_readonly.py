#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only fetch of the production persona/traits (HC-ACC free-speech).

Runs on the production host with the deployed venv; opens ONE PostgreSQL
connection, sets default_transaction_read_only=on, and prints the persona row
(global + the acceptance chat) plus trait texts.  No secret is selected or
printed.  The caller deletes this file after the run.
"""

import asyncio
import json
import os

import asyncpg

from config.settings import settings  # loads .env, provides provider settings

CHAT_ID = -1002661910336


def dsn() -> str:
    for name in ("POSTGRES_DSN", "POSTGRES_URL", "DATABASE_URL"):
        value = os.environ.get(name)
        if value:
            return value
    raise SystemExit("no postgres dsn in the process environment")


async def main() -> None:
    conn = await asyncpg.connect(dsn())
    try:
        await conn.execute("SET default_transaction_read_only = on")

        def ser(row):
            if row is None:
                return None
            data = dict(row)
            for key, value in list(data.items()):
                if hasattr(value, "isoformat"):
                    data[key] = value.isoformat()
            return data

        global_row = await conn.fetchrow(
            "SELECT name, biography, system_prompt_overrides, is_aware_ai, "
            "updated_at FROM personas WHERE is_global = true LIMIT 1")
        chat_row = await conn.fetchrow(
            "SELECT name, biography, system_prompt_overrides, is_aware_ai, "
            "updated_at FROM personas WHERE chat_id = $1 AND is_global = false "
            "LIMIT 1", CHAT_ID)
        trait_rows = await conn.fetch(
            "SELECT trait, chat_id FROM persona_traits "
            "ORDER BY created_at DESC, id DESC LIMIT 50")
        person_count = await conn.fetchval("SELECT COUNT(*) FROM personas")
        print(json.dumps({
            "chat_id": CHAT_ID,
            "personas_rows": int(person_count or 0),
            "global": ser(global_row),
            "chat": ser(chat_row),
            "traits": [{"trait": row["trait"], "chat_id": row["chat_id"]}
                       for row in trait_rows],
        }, ensure_ascii=False))
    finally:
        await conn.close()


asyncio.run(main())
