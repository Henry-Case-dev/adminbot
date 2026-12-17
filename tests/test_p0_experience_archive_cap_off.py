"""P0 (2026-12-16): historical experience caps are not enforced at budgets OFF.

`memory.experience_archive_per_run_max` (also used for the semantic history
tail budget) is an artificial per-run limit.  The master budget switch
`flags.budgets_enabled=false` disables budget enforcement completely, so the
archive/history pass must drain all available rows (until empty/error/provider
outage) instead of stopping at the configured cap.
"""
from __future__ import annotations

import json
import time

import pytest

from services import hot_config
from services import mca_experience_jobs as mj
from services.database import DatabaseService

CHAT = -100900001


class _Hot:
    def __init__(self, values):
        self.values = dict(values)

    def get(self, key, default=None):
        return self.values.get(key, default)


class _LLM:
    def __init__(self):
        self.calls = 0
        self.batches: list[int] = []

    async def generate(self, messages, **kwargs):
        self.calls += 1
        content = str(messages[1]["content"])
        count = content.count("[msg:")
        self.batches.append(count)
        return "[]"


async def _db(tmp_path, name):
    db = DatabaseService(str(tmp_path / name))
    await db.initialize()
    return db


async def _msg(db, text: str, *, ts: int) -> int:
    cur = await db.db.execute(
        "INSERT INTO smart_messages (user_id, chat_id, text, reply_to_id, "
        "timestamp, media_type, author_name, is_forward, tg_message_id) "
        "VALUES (42, ?, ?, NULL, ?, 'text', 'u', 0, NULL)",
        (CHAT, text, int(ts)))
    await db.db.commit()
    return int(cur.lastrowid)


async def _payload_of(db) -> dict:
    cur = await db.db.execute(
        "SELECT payload FROM task_jobs WHERE kind = ? "
        "ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (mj.REVIEW_JOB_KIND,))
    row = await cur.fetchone()
    return json.loads(row["payload"] or "{}")


async def _set_payload(db, job_id: str, payload: dict) -> None:
    await db.db.execute(
        "UPDATE task_jobs SET payload = ? WHERE job_id = ?",
        (json.dumps(payload), job_id))
    await db.db.commit()


@pytest.mark.asyncio
async def test_history_tail_and_archive_ignore_per_run_cap_when_budgets_off(
        tmp_path):
    hot_config.set_config_cache(_Hot({
        "flags.budgets_enabled": False,
        "memory.experience_archive_per_run_max": 10,
        "memory.experience_semantic_batches_per_run": 20,
        "memory.experience_semantic_run_budget_seconds": 3600,
        "memory.experience_semantic_batch_rows_max": 50,
        "memory.experience_semantic_chats_per_pass": 6,
        "memory.experience_semantic_per_chat_max": 50,
        "memory.experience_fresh_tail_rows": 5,
        "memory.experience_fresh_stream_lag_warn_threshold": 100000,
    }))
    db = await _db(tmp_path, "cap_off.db")
    try:
        # 35 historical rows: all below the fresh boundary are archive/history.
        ids = [await _msg(db, f"old {i}", ts=1600000000 + i)
               for i in range(35)]
        # Put 30 rows into the semantic history tail (fresh lane split).
        job_id = await mj.enqueue_experience_review(db)
        payload = await _payload_of(db)
        payload[f"{mj.SEMANTIC_CURSOR_PREFIX}{CHAT}"] = ids[0] - 1
        payload[mj.SEMANTIC_FRESH_KEY] = {
            str(CHAT): {"boundary": ids[-5], "cursor": ids[-5] - 1}}
        payload[mj.SEMANTIC_WATERMARK_KEY] = ids[-1]
        payload[mj.SEMANTIC_PENDING_KEY] = {}
        await _set_payload(db, job_id, payload)
        llm = _LLM()
        assert await mj.tick_experience_review(db, llm=llm) == "completed"
        payload = await _payload_of(db)
        # History tail drained all 30 rows in this pass despite cap=10.
        assert payload["counters"]["semantic_history_rows"] == 30
        assert payload["counters"]["semantic_history_rows_capped"] == 0
        assert payload["counters"]["semantic_fresh_lanes_merged"] >= 1

        # Direct archive pass also drains beyond the configured cap.
        archive_payload = {
            "counters": mj.default_counters(),
            f"{mj.ARCHIVE_START_PREFIX}{CHAT}": ids[-1] + 1,
            f"{mj.ARCHIVE_CURSOR_PREFIX}{CHAT}": {
                "rowid": 0, "last_ts": 0, "coverage_year": None},
            mj.ARCHIVE_VISITS_KEY: {},
            mj.ARCHIVE_STATS_KEY: {},
        }
        runner = mj.ExperienceReviewRunner(db, llm=_LLM())
        # All 35 rows are archive candidates for this direct pass.
        result = await runner._archive_pass(
            archive_payload, now=int(time.time()))
        assert result["scanned"] > 10, result
        assert result["scanned"] >= 35
        assert int(archive_payload["counters"]["semantic_rows_read"]) > 10
    finally:
        hot_config.set_config_cache(None)
        await db.close()


@pytest.mark.asyncio
async def test_archive_cap_still_applies_when_budgets_on(tmp_path):
    hot_config.set_config_cache(_Hot({
        "flags.budgets_enabled": True,
        "memory.experience_archive_per_run_max": 10,
    }))
    db = await _db(tmp_path, "cap_on.db")
    try:
        ids = [await _msg(db, f"a {i}", ts=1600000000 + i)
               for i in range(35)]
        payload = {
            "counters": mj.default_counters(),
            f"{mj.ARCHIVE_START_PREFIX}{CHAT}": ids[-1] + 1,
            f"{mj.ARCHIVE_CURSOR_PREFIX}{CHAT}": {
                "rowid": 0, "last_ts": 0, "coverage_year": None},
            mj.ARCHIVE_VISITS_KEY: {},
            mj.ARCHIVE_STATS_KEY: {},
        }
        runner = mj.ExperienceReviewRunner(db, llm=_LLM())
        result = await runner._archive_pass(payload, now=int(time.time()))
        assert result["scanned"] == 10
    finally:
        hot_config.set_config_cache(None)
        await db.close()
