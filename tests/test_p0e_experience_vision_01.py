"""P0E-EXPERIENCE-VISION-01 (2026-12-16): fresh stream vs history + vision 429.

E01: production log `fresh_stream_lag lag_rows=1557077 pending_rows=70
cursor_rowid=533975 max_id=2484579` (2.58.350) is explained by real COUNT
semantics on a sparse global id sequence: `max_id - cursor` is not a row
count (deleted rows/other chats), and the measured value included years-old
history before the fresh-lane boundary. Fresh lane was working, but history
was reported as fresh lag and consumed up to 36 LLM batches/pass. These tests
pin:
  * COUNT semantics vs id distance; independently measured fresh vs history;
  * pending counter semantics (70 discovered-not-extracted events is distinct);
  * fresh stream priority + bounded history budget (no balance burn);
  * durable cursor/retry/checkpoint across LLM outage and restart; no loss/dup.

E02: provider 429 on dedicated free VL model must remain transient capability
(not `no_vision` / incapable), respect cooldown/Retry-After without probe spam,
retry the durable media job, recover automatically, cover album siblings, and
give honest status/UX without sending media to a text-only fallback or
inventing visual analysis.
"""
import asyncio
import json
import struct
import time
import zlib
from contextlib import contextmanager

import pytest
from aiogram.types import Chat, Message, PhotoSize, User

from config.settings import settings
from services import hot_config
from services import hot_config as hot
from services import mca_events
from services import mca_experience_jobs as mj
from services import mca_vision
from services import media_readiness as mr
from services.database import DatabaseService
from services.task_supervisor import TaskJobStore
import datetime as _dt

CHAT_A = -100900001
CHAT_B = -100900002
VISION_CHAT = -1005550099


@pytest.fixture(autouse=True)
def _clean_event_buffer():
    mca_events.reset_pending()
    yield
    mca_events.reset_pending()


class _FakeHot:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def get(self, key, default=None):
        return self.values.get(key, default)


def _hot(values: dict | None = None):
    return _FakeHot(values or {})


class _RecordingLLM:
    """Records msg ids from the built prompt; returns valid empty JSON."""

    def __init__(self, *, fail_calls: int = 0):
        self.calls = 0
        self.fail_calls = int(fail_calls)
        self.batches: list[set[int]] = []

    async def generate(self, messages, **kwargs):
        self.calls += 1
        ids = _msg_ids_in_prompt(messages)
        self.batches.append(set(ids))
        if self.calls <= self.fail_calls:
            raise RuntimeError("provider unavailable")
        return "[]"


def _msg_ids_in_prompt(messages) -> set[int]:
    try:
        content = str(messages[1]["content"])
    except (KeyError, IndexError, TypeError):
        return set()
    out: set[int] = set()
    for chunk in content.split("[msg:")[1:]:
        try:
            out.add(int(chunk.split(" ")[0]))
        except (TypeError, ValueError):
            continue
    return out


async def _db(tmp_path, name="p0e.db") -> DatabaseService:
    d = DatabaseService(str(tmp_path / name))
    await d.initialize()
    return d


async def _msg(db, chat_id: int, text: str, *, ts: int | None = None) -> int:
    ts = int(time.time()) if ts is None else int(ts)
    cur = await db.db.execute(
        "INSERT INTO smart_messages (user_id, chat_id, text, reply_to_id, "
        "timestamp, media_type, author_name, is_forward, tg_message_id) "
        "VALUES (42, ?, ?, NULL, ?, 'text', 'u', 0, NULL)",
        (int(chat_id), text, ts))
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


async def _mark_done(db) -> None:
    await db.db.execute(
        "UPDATE task_jobs SET status = 'completed', finished_at = 0 "
        "WHERE kind = ? AND status IN ('running','queued')",
        (mj.REVIEW_JOB_KIND,))
    await db.db.commit()


# ═══════════════════════ E01: measurement semantics ════════════════════════

@pytest.mark.asyncio
async def test_e01_sparse_ids_count_vs_id_distance_and_fresh_history_split(
        tmp_path):
    hot_config.set_config_cache(_hot({
        "memory.experience_fresh_stream_lag_warn_threshold": 500,
    }))
    db = await _db(tmp_path, "e01_sparse.db")
    try:
        # Interleaved chats → shared global id sequence is sparse per chat.
        ids_a: list[int] = []
        ids_b: list[int] = []
        ok_ts = int(time.time()) - 3600
        for i in range(850):
            ids_a.append(await _msg(db, CHAT_A, f"a{i}", ts=ok_ts - i))
            if i % 3 == 0:
                ids_b.append(await _msg(db, CHAT_B, f"b{i}",
                                        ts=ok_ts - i))
        for i in range(70):
            ids_b.append(await _msg(db, CHAT_B, f"bnew{i}", ts=ok_ts + i))
        # Deleted rows inside CHAT_A history → real id gaps (like prod).
        deleted_a = {ids_a[60], ids_a[61], ids_a[400], ids_a[401]}
        for row_id in deleted_a:
            await db.db.execute("DELETE FROM smart_messages WHERE id = ?",
                                (row_id,))
        await db.db.commit()
        ids_a = [x for x in ids_a if x not in deleted_a]

        cursor_a = ids_a[20]
        boundary_a = ids_a[700]          # first row after old history split
        lane_cursor_a = ids_a[720]       # fresh cursor advanced later
        cursor_b = ids_b[5]
        expected_history_a = sum(
            1 for x in ids_a if cursor_a < x < boundary_a)
        expected_fresh_a = sum(1 for x in ids_a if x > lane_cursor_a)
        expected_fresh_b = sum(1 for x in ids_b if x > cursor_b)
        expected_rows = expected_history_a + expected_fresh_a + expected_fresh_b
        max_a = ids_a[-1]
        assert expected_history_a > 500       # history exceeds warn threshold
        assert expected_fresh_a + expected_fresh_b < 500

        runner = mj.ExperienceReviewRunner(db)
        payload = {
            "counters": mj.default_counters(),
            f"{mj.SEMANTIC_CURSOR_PREFIX}{CHAT_A}": cursor_a,
            f"{mj.SEMANTIC_CURSOR_PREFIX}{CHAT_B}": cursor_b,
            mj.SEMANTIC_FRESH_KEY: {
                str(CHAT_A): {"boundary": boundary_a,
                              "cursor": lane_cursor_a}},
            mj.SEMANTIC_PENDING_KEY: {str(CHAT_B): 70},
            mj.SEMANTIC_PENDING_SINCE_KEY: {str(CHAT_B): ok_ts},
        }
        now = int(time.time())
        lag = await runner._measure_semantic_lag(payload, now=now)
        assert lag["available"] is True
        assert lag["rows"] == expected_rows
        assert lag["history_rows"] == expected_history_a
        assert lag["fresh_rows"] == expected_fresh_a + expected_fresh_b
        assert lag["rows"] == lag["history_rows"] + lag["fresh_rows"]
        # Arithmetic max_id - cursor is NOT the row count (sparse ids/deletions).
        id_distance_a = max_a - cursor_a
        assert id_distance_a > expected_history_a + expected_fresh_a
        assert lag["worst_history_chat"] == CHAT_A
        assert lag["worst_history_rows"] == expected_history_a
        assert lag["worst_fresh_rows"] == max(expected_fresh_a,
                                              expected_fresh_b)
        # Independent per-chat fresh split proves same sequence scope.
        assert lag["fresh_rows_by_chat"][str(CHAT_A)] == expected_fresh_a
        assert lag["history_rows_by_chat"][str(CHAT_A)] == expected_history_a
        assert lag["fresh_rows_by_chat"][str(CHAT_B)] == expected_fresh_b

        payload[mj.SEMANTIC_LAG_KEY] = lag
        snapshot = mj.semantic_progress_snapshot(payload, now=now)
        assert snapshot["pending_rows"] == 70          # discovered-not-extracted
        assert snapshot["lag_rows"] == expected_rows   # measured COUNT total
        assert snapshot["fresh_lag_rows"] == (
            expected_fresh_a + expected_fresh_b)
        assert snapshot["history_lag_rows"] == expected_history_a

        # Fresh lag is small (< threshold) even though total history > 500:
        # historical backlog must NOT be emitted as fresh_stream_lag.
        worst_fresh = max(expected_fresh_a, expected_fresh_b)
        runner._note_fresh_lag(payload)
        assert payload["counters"]["fresh_stream_lag_rows"] == worst_fresh
        assert payload["counters"]["fresh_stream_history_lag_rows"] == (
            expected_history_a)
        assert payload["counters"]["fresh_stream_pending_rows"] == 70
        await mca_events.flush_events(db)
        cur = await db.db.execute(
            "SELECT COUNT(*) AS c FROM mca_events WHERE event_name = ?",
            ("experience.fresh_stream_lag",))
        assert int((await cur.fetchone())["c"]) == 0

        # When fresh lag truly exceeds the threshold, event reports fresh
        # values and keeps history/total separately (no conflation).
        hot_config.set_config_cache(_hot({
            "memory.experience_fresh_stream_lag_warn_threshold": 5,
        }))
        runner._note_fresh_lag(payload)
        await mca_events.flush_events(db)
        cur = await db.db.execute(
            "SELECT usage_json FROM mca_events WHERE event_name = ? "
            "ORDER BY id DESC LIMIT 1", ("experience.fresh_stream_lag",))
        row = await cur.fetchone()
        assert row is not None
        usage = json.loads(row["usage_json"])
        assert usage["lag_rows"] == worst_fresh
        assert usage["fresh_lag_rows"] == usage["lag_rows"]
        assert usage["history_lag_rows"] == expected_history_a
        assert usage["total_lag_rows"] == expected_rows
        assert usage["pending_rows"] == 70
        assert usage["lag_rows"] < usage["total_lag_rows"]
    finally:
        hot_config.set_config_cache(None)
        await db.close()


@pytest.mark.asyncio
async def test_e01_discovery_70_pending_is_distinct_from_measured_lag(tmp_path):
    hot_config.set_config_cache(_hot())
    db = await _db(tmp_path, "e01_pending70.db")
    try:
        for i in range(70):
            await _msg(db, CHAT_A, f"pending {i}")
        runner = mj.ExperienceReviewRunner(db)
        payload = {
            "counters": mj.default_counters(),
            mj.SEMANTIC_WATERMARK_KEY: 0,
            mj.SEMANTIC_PENDING_KEY: {},
        }
        discovered = await runner._semantic_discover(payload)
        assert discovered == 70
        assert payload[mj.SEMANTIC_PENDING_KEY][str(CHAT_A)] == 70
        lag = await runner._measure_semantic_lag(payload)
        assert lag["fresh_rows"] == 70
        assert lag["history_rows"] == 0
        payload[mj.SEMANTIC_LAG_KEY] = lag
        snap = mj.semantic_progress_snapshot(payload)
        assert snap["pending_rows"] == 70
        assert snap["lag_rows"] == 70
        assert snap["fresh_lag_rows"] == 70
        assert snap["history_lag_rows"] == 0
    finally:
        hot_config.set_config_cache(None)
        await db.close()


# ═══════════════════════ E01: fresh priority + history bound ═══════════════

@pytest.mark.asyncio
async def test_e01_fresh_first_history_bounded_no_loss_dup_and_outage_resume(
        tmp_path):
    hot_config.set_config_cache(_hot({
        "memory.experience_semantic_batches_per_run": 6,
        "memory.experience_semantic_run_budget_seconds": 3600,
        "memory.experience_semantic_batch_rows_max": 50,
        "memory.experience_semantic_chats_per_pass": 6,
        "memory.experience_semantic_per_chat_max": 50,
        "memory.experience_semantic_fresh_lane_lag_rows": 50,
        "memory.experience_archive_per_run_max": 50,
    }))
    db = await _db(tmp_path, "e01_priority.db")
    try:
        old_ids = [await _msg(db, CHAT_A, f"old {i}") for i in range(300)]
        new_ids = [await _msg(db, CHAT_A, f"new {i}") for i in range(20)]
        job_id = await mj.enqueue_experience_review(db)
        payload = await _payload_of(db)
        payload[f"{mj.SEMANTIC_CURSOR_PREFIX}{CHAT_A}"] = 0
        payload[mj.SEMANTIC_FRESH_KEY] = {
            str(CHAT_A): {"boundary": new_ids[0],
                          "cursor": new_ids[0] - 1}}
        payload[mj.SEMANTIC_WATERMARK_KEY] = new_ids[-1]
        payload[mj.SEMANTIC_PENDING_KEY] = {}
        await _set_payload(db, job_id, payload)

        llm = _RecordingLLM()
        assert await mj.tick_experience_review(db, llm=llm) == "completed"
        # Fresh rows first (all 20 in one batch), then at most 50 history rows.
        assert llm.calls == 2
        assert llm.batches[0] == set(new_ids)
        assert llm.batches[1] == set(old_ids[:50])
        payload = await _payload_of(db)
        assert payload[f"{mj.SEMANTIC_CURSOR_PREFIX}{CHAT_A}"] == old_ids[49]
        lane = payload[mj.SEMANTIC_FRESH_KEY][str(CHAT_A)]
        assert lane["cursor"] == new_ids[-1]
        assert payload["counters"]["semantic_fresh_rows"] == 20
        assert payload["counters"]["semantic_history_rows"] == 50
        assert payload["counters"]["semantic_history_rows_capped"] >= 1
        lag = payload[mj.SEMANTIC_LAG_KEY]
        assert lag["fresh_rows"] == 0
        assert lag["history_rows"] == 250
        assert lag["rows"] == 250

        # Next pass: new inflow still goes first; history continues durably.
        await _mark_done(db)
        inflow = [await _msg(db, CHAT_A, f"inflow {i}") for i in range(5)]
        llm2 = _RecordingLLM()
        assert await mj.tick_experience_review(db, llm=llm2) == "completed"
        assert llm2.batches[0] == set(inflow)
        assert llm2.batches[1] == set(old_ids[50:100])
        payload = await _payload_of(db)
        assert payload[f"{mj.SEMANTIC_CURSOR_PREFIX}{CHAT_A}"] == old_ids[99]
        assert payload[mj.SEMANTIC_FRESH_KEY][str(CHAT_A)]["cursor"] == \
            inflow[-1]

        # LLM outage: durable cursors/checkpoint stay; no loss; retry later.
        await _mark_done(db)
        outage_rows = [await _msg(db, CHAT_A, f"outage {i}")
                       for i in range(2)]
        failing = _RecordingLLM(fail_calls=50)
        assert await mj.tick_experience_review(
            db, llm=failing) == "completed"
        payload = await _payload_of(db)
        assert payload[f"{mj.SEMANTIC_CURSOR_PREFIX}{CHAT_A}"] == old_ids[99]
        lane = payload[mj.SEMANTIC_FRESH_KEY][str(CHAT_A)]
        assert lane["cursor"] == inflow[-1]
        assert int(lane.get("retry_at") or 0) > int(time.time())
        assert payload["counters"]["semantic_llm_unavailable"] >= 1

        # Recovery (retry due) processes the same rows once, no duplicates.
        await _mark_done(db)
        payload[mj.SEMANTIC_FRESH_KEY][str(CHAT_A)]["retry_at"] = 0
        payload[mj.SEMANTIC_FRESH_KEY][str(CHAT_A)].pop("attempts", None)
        payload[mj.SEMANTIC_FRESH_KEY][str(CHAT_A)].pop("row_limit", None)
        jobs = await db.db.execute(
            "SELECT job_id FROM task_jobs WHERE kind = ? ORDER BY rowid DESC "
            "LIMIT 1", (mj.REVIEW_JOB_KIND,))
        latest = await jobs.fetchone()
        await _set_payload(db, latest["job_id"], payload)
        recovered = _RecordingLLM()
        assert await mj.tick_experience_review(
            db, llm=recovered) == "completed"
        assert recovered.batches[0] == set(outage_rows)
        payload = await _payload_of(db)
        assert payload[mj.SEMANTIC_FRESH_KEY][str(CHAT_A)]["cursor"] == \
            outage_rows[-1]
        # Full history remains accounted (old rows not lost/skipped).
        assert payload[f"{mj.SEMANTIC_CURSOR_PREFIX}{CHAT_A}"] == old_ids[149]
        # No row was sent twice by the recovered pass.
        seen: set[int] = set()
        for batch in recovered.batches:
            assert not (seen & batch)
            seen |= batch
    finally:
        hot_config.set_config_cache(None)
        await db.close()


@pytest.mark.asyncio
async def test_e01_multichat_history_budget_isolated_and_durable_restart(
        tmp_path):
    hot_config.set_config_cache(_hot({
        "memory.experience_semantic_batches_per_run": 4,
        "memory.experience_semantic_run_budget_seconds": 3600,
        "memory.experience_semantic_batch_rows_max": 50,
        "memory.experience_semantic_per_chat_max": 50,
        "memory.experience_archive_per_run_max": 50,
    }))
    path = tmp_path / "e01_multi.db"
    db = await _db(tmp_path, "e01_multi.db")
    try:
        a_old = [await _msg(db, CHAT_A, f"a old {i}") for i in range(120)]
        b_old = [await _msg(db, CHAT_B, f"b old {i}") for i in range(120)]
        job_id = await mj.enqueue_experience_review(db)
        payload = await _payload_of(db)
        for cid in (CHAT_A, CHAT_B):
            payload[f"{mj.SEMANTIC_CURSOR_PREFIX}{cid}"] = 0
            # All rows are historical tail before fresh boundary.
            payload.setdefault(mj.SEMANTIC_FRESH_KEY, {})[str(cid)] = {
                "boundary": (a_old[-1] if cid == CHAT_A else b_old[-1]) + 1,
                "cursor": (a_old[-1] if cid == CHAT_A else b_old[-1])}
        payload[mj.SEMANTIC_WATERMARK_KEY] = max(a_old[-1], b_old[-1])
        payload[mj.SEMANTIC_PENDING_KEY] = {}
        await _set_payload(db, job_id, payload)
        llm = _RecordingLLM()
        assert await mj.tick_experience_review(db, llm=llm) == "completed"
        payload = await _payload_of(db)
        # Shared history budget 50 respected across both chats.
        assert payload["counters"]["semantic_history_rows"] == 50
        assert len(llm.batches) == 1
        assert payload[mj.SEMANTIC_LAG_KEY]["history_rows"] == 190
        # Restart durable: next run inherits both cursors and continues.
        before_a = payload[f"{mj.SEMANTIC_CURSOR_PREFIX}{CHAT_A}"]
        before_b = payload[f"{mj.SEMANTIC_CURSOR_PREFIX}{CHAT_B}"]
        assert max(before_a, before_b) > 0
        await db.close()
        db = DatabaseService(str(path))
        await db.initialize()
        await _mark_done(db)
        llm2 = _RecordingLLM()
        assert await mj.tick_experience_review(db, llm=llm2) == "completed"
        payload2 = await _payload_of(db)
        assert payload2[f"{mj.SEMANTIC_CURSOR_PREFIX}{CHAT_A}"] >= before_a
        assert payload2[f"{mj.SEMANTIC_CURSOR_PREFIX}{CHAT_B}"] >= before_b
        assert payload2["counters"]["semantic_history_rows"] == 50
        # All processed rows across both passes are unique.
        seen: set[int] = set()
        for batch in list(llm.batches) + list(llm2.batches):
            assert not (seen & batch)
            seen |= batch
        assert len(seen) == 100
    finally:
        hot_config.set_config_cache(None)
        await db.close()


# ═══════════════════════ E02: vision 429 / album / recovery ════════════════

@contextmanager
def _patched_settings(**kw):
    saved = {k: getattr(settings, k) for k in kw}
    for key, value in kw.items():
        object.__setattr__(settings, key, value)
    try:
        yield
    finally:
        for key, value in saved.items():
            object.__setattr__(settings, key, value)


def _patched_hot(monkeypatch, mapping: dict):
    real_get = hot.get

    def _get(key, default=None):
        if key in mapping:
            return mapping[key]
        return real_get(key, default)
    monkeypatch.setattr(hot, "get", _get)


@pytest.fixture(autouse=True)
def _clean_vision_state():
    mca_vision.reset_runtime()
    mca_vision.reset_capability_cache()
    yield
    mca_vision.reset_runtime()
    mca_vision.reset_capability_cache()


@pytest.fixture()
def _vision_env():
    with _patched_settings(VISION_ENABLED=True, LLM_API_KEY="main-key",
                           VISION_API_KEY="", VISION_API_BASE_URL="",
                           VISION_MODEL="", VISION_API_TYPE="openai_compatible"):
        yield


def _err_body(message="rate limited", code="429"):
    return {"error": {"message": message, "code": code}}


def _ok_body(text="описание"):
    return {"choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 4}}


class _ProbeTransport:
    def __init__(self, script=None, default=None):
        self.calls: list[dict] = []
        self._script = list(script or [])
        self._default = default if default is not None else (200, _ok_body())

    async def __call__(self, url, *, payload, headers, timeout):
        self.calls.append({"url": url, "payload": payload,
                           "headers": dict(headers)})
        item = self._script.pop(0) if self._script else self._default
        if isinstance(item, BaseException):
            raise item
        return item


@pytest.mark.asyncio
async def test_e02_probe_429_is_transient_cooldown_no_spam_and_recovers(
        monkeypatch, _vision_env):
    _patched_hot(monkeypatch, {
        "models.vision_api_base_url": "https://openrouter.ai/api/v1",
        "models.vision_model": "nvidia/nemotron-3.5-super-vl:free",
        "keys.vision_api_key": "vision-key",
    })
    route = mca_vision.resolve_route()
    t = _ProbeTransport(script=[
        (429, _err_body("rate limit", "429")),
        (429, _err_body("rate limit", "429")),
        (200, _ok_body()),
    ])
    v1 = await mca_vision.probe_connection(route=route, transport=t)
    assert v1.capability == "rate_limited"
    assert v1.reason == "vision_rate_limited"
    assert v1.capability != "no_vision"
    assert v1.retry_after >= 300.0
    assert v1.rate_limit_streak == 1
    # Cached cooldown: repeated ensure_capability does NOT re-probe.
    for _ in range(5):
        cached = await mca_vision.ensure_capability(route=route, transport=t)
        assert cached.capability == "rate_limited"
    assert len(t.calls) == 1
    state = await mca_vision.resolve_effective_state()
    assert state.effective_enabled is False
    assert state.reason == "vision_rate_limited"
    assert state.capability == "rate_limited"
    assert "лимит" in state.visible_reason.lower()

    # Simulate cooldown expiry (checked_at older than retry_after): one
    # controlled probe happens; second 429 increases backoff (streak 2).
    stale = mca_vision.CapabilityVerdict(
        v1.capability, v1.reason, v1.image_input,
        time.monotonic() - v1.retry_after - 1, v1.detail,
        retry_after=v1.retry_after, rate_limit_streak=1)
    mca_vision.store_capability(route, stale)
    assert (await mca_vision.resolve_effective_state()
            ).reason == "capability_check_pending"
    v2 = await mca_vision.ensure_capability(route=route, transport=t)
    assert v2.capability == "rate_limited"
    assert v2.retry_after > v1.retry_after
    assert v2.rate_limit_streak == 2
    assert len(t.calls) == 2

    # Automatic recovery after cooldown without restart/manual reset.
    stale2 = mca_vision.CapabilityVerdict(
        v2.capability, v2.reason, v2.image_input,
        time.monotonic() - v2.retry_after - 1, v2.detail,
        retry_after=v2.retry_after, rate_limit_streak=2)
    mca_vision.store_capability(route, stale2)
    v3 = await mca_vision.ensure_capability(route=route, transport=t)
    assert v3.capability == "ok"
    state_ok = await mca_vision.resolve_effective_state()
    assert state_ok.effective_enabled is True
    assert len(t.calls) == 3


@pytest.mark.asyncio
async def test_e02_probe_retry_after_header_respected(monkeypatch,
                                                      _vision_env):
    _patched_hot(monkeypatch, {
        "models.vision_api_base_url": "https://openrouter.ai/api/v1",
        "models.vision_model": "nvidia/nemotron-3.5-super-vl:free",
        "keys.vision_api_key": "vision-key",
    })
    route = mca_vision.resolve_route()

    async def header_transport(url, *, payload, headers, timeout):
        return 429, _err_body(), 7200.0

    verdict = await mca_vision.probe_connection(route=route,
                                                transport=header_transport)
    assert verdict.capability == "rate_limited"
    assert verdict.retry_after == 7200.0
    # Cooldown expiry respects provider Retry-After (not 90s default).
    assert not mca_vision._capability_expired(
        verdict, verdict.checked_at)
    assert mca_vision._capability_expired(
        verdict, verdict.checked_at - 7201.0)


def _png(width=8, height=8, const=b"\x10\x20\x30"):
    def chunk(tag, data):
        raw = tag + data
        return (struct.pack(">I", len(data)) + raw
                + struct.pack(">I", zlib.crc32(raw) & 0xFFFFFFFF))
    row = b"\x00" + const * width
    body = zlib.compress(row * height)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2,
                                         0, 0, 0))
            + chunk(b"IDAT", body) + chunk(b"IEND", b""))


class _VisionBot:
    def __init__(self, blobs):
        self.blobs = blobs

    async def get_file(self, file_id):
        class _F:
            pass
        f = _F()
        f.file_id = file_id
        return f

    async def download(self, tg_file, destination=None):
        destination.write(self.blobs[tg_file.file_id])


def _photo(tg_id: int, *, serial: int = 1, group: str | None = None):
    return Message(
        message_id=tg_id,
        date=_dt.datetime(2026, 12, 15, 12, 0, 0,
                          tzinfo=_dt.timezone.utc),
        chat=Chat(id=VISION_CHAT, type="supergroup", title="T"),
        from_user=User(id=42, is_bot=False, first_name="Вася"),
        media_group_id=group,
        photo=[PhotoSize(file_id=f"fid_{tg_id}_{serial}",
                         file_unique_id=f"uniq_{tg_id}_{serial}",
                         width=800, height=600, file_size=12345)])


async def _vision_db(tmp_path, name="e02.db"):
    db = await _db(tmp_path, name)
    mca_vision.bind_runtime(db)
    return db


async def _enqueue_vision(db, msg):
    assets = await mca_vision.register_intake_assets(db, msg)
    await mca_vision.enqueue_intake_jobs(db, msg, assets)
    store = TaskJobStore(db)
    jobs = [j for j in await store.active()
            if j.get("kind") == mca_vision.VISION_JOB_KIND
            and j.get("status") == "queued"
            and json.loads(j.get("payload") or "{}").get("asset_id")
            == assets[0]]
    return assets[0], jobs[0]["job_id"]


async def _claim(db, job_id):
    store = TaskJobStore(db)
    assert await store.mark_running(job_id)
    job = await store.get(job_id) or {}
    job["attempt"] = int(job.get("attempt") or 1)
    return job


@pytest.mark.asyncio
async def test_e02_job_gate_429_retries_and_album_recovers_without_fallback(
        tmp_path, monkeypatch, _vision_env):
    _patched_hot(monkeypatch, {
        "models.llm_base_url": "https://main.example/v1",
        "models.llm_model_name": "main-text-only",
        "keys.llm_api_key": "main-key",
        "models.vision_api_base_url": "https://openrouter.ai/api/v1",
        "models.vision_model": "nvidia/nemotron-3.5-super-vl:free",
        "keys.vision_api_key": "vision-key",
    })
    db = await _vision_db(tmp_path, "e02_album.db")
    try:
        group = "album-e02"
        m1 = _photo(901, serial=1, group=group)
        m2 = _photo(902, serial=2, group=group)
        a1, j1 = await _enqueue_vision(db, m1)
        a2, j2 = await _enqueue_vision(db, m2)
        bot = _VisionBot({
            "fid_901_1": _png(10, 10, b"\x01\x01\x01"),
            "fid_902_2": _png(11, 11, b"\x02\x02\x02"),
        })
        # Probe returns 429: transient capability, NOT no_vision/terminal.
        t = _ProbeTransport(
            script=[(429, _err_body("rate limit", "429"))],
            default=(200, _ok_body(json.dumps({
                "ocr_blocks": [],
                "visual_description": "альбомный кадр",
                "uncertainty": [],
                "self_reported_confidence": 0.8}))))
        job1 = await _claim(db, j1)
        await mca_vision.process_asset_job(job1, db=db, bot=bot, transport=t)
        store = TaskJobStore(db)
        row1 = await store.get(j1)
        assert row1["status"] == "queued"
        assert row1["reason_code"] == "vision_rate_limited"
        assert int(row1["next_retry_at"] or 0) > int(time.time())
        assert len(t.calls) == 1          # one probe, only dedicated model/url
        assert t.calls[0]["url"].startswith("https://openrouter.ai/")
        assert t.calls[0]["payload"]["model"] == (
            "nvidia/nemotron-3.5-super-vl:free")
        # Sibling while cooldown active: no second probe, also retry queued.
        job2 = await _claim(db, j2)
        await mca_vision.process_asset_job(job2, db=db, bot=bot, transport=t)
        row2 = await store.get(j2)
        assert row2["status"] == "queued"
        assert row2["reason_code"] == "vision_rate_limited"
        assert len(t.calls) == 1
        # No ready analysis and no false visual content while unavailable.
        scope = mca_vision.access_scope_for(VISION_CHAT)
        assert await db.get_ready_analysis(a1, scope) is None
        assert await db.get_ready_analysis(a2, scope) is None
        readiness = mr.MediaReadiness(
            chat_id=VISION_CHAT, target_message_id=901,
            association_status=mr.ASSOC_RESOLVED,
            analysis_status=mr.ANALYSIS_UNAVAILABLE,
            reason_code="vision_rate_limited", media_dependent=True)
        block = readiness.evidence_block()
        assert "НЕ проверено" in block
        assert "частоту запросов" in block.lower()
        assert "visual_description" not in block
        assert "альбомный кадр" not in block

        # Recovery: cooldown elapsed, provider works; both album jobs retry
        # and complete with distinct per-asset calls (no merge/collapse).
        route = mca_vision.resolve_route()
        old = time.monotonic() - 1000
        mca_vision.store_capability(route, mca_vision.CapabilityVerdict(
            "rate_limited", "vision_rate_limited", None, old, "http_429",
            retry_after=300.0, rate_limit_streak=1))
        t2 = _ProbeTransport(default=(200, _ok_body(json.dumps({
            "ocr_blocks": [],
            "visual_description": "готовый кадр",
            "uncertainty": [],
            "self_reported_confidence": 0.8}))))
        for jid in (j1, j2):
            job = await _claim(db, jid)
            job["created_at"] = int(time.time())
            await mca_vision.process_asset_job(job, db=db, bot=bot,
                                               transport=t2)
            assert (await store.get(jid))["status"] == "completed"
        ready1 = await db.get_ready_analysis(a1, scope)
        ready2 = await db.get_ready_analysis(a2, scope)
        assert ready1 is not None and ready2 is not None
        assert ready1["visual_description"] == "готовый кадр"
        assert ready2["visual_description"] == "готовый кадр"
        # Only dedicated route used: no media sent to text-only main model.
        assert all(c["url"].startswith("https://openrouter.ai/")
                   for c in t.calls + t2.calls)
        assert all(c["payload"]["model"]
                   != "main-text-only" for c in t.calls + t2.calls)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_e02_text_only_main_never_used_as_silent_media_fallback(
        tmp_path, monkeypatch, _vision_env):
    """Dedicated vision route rate-limited: main text-only model is NOT tried
    and tool/media turn reports honest unavailable status (no false analysis).
    """
    _patched_hot(monkeypatch, {
        "models.llm_base_url": "https://main.example/v1",
        "models.llm_model_name": "main-text-only",
        "keys.llm_api_key": "main-key",
        "models.vision_api_base_url": "https://openrouter.ai/api/v1",
        "models.vision_model": "nvidia/nemotron-3.5-super-vl:free",
        "keys.vision_api_key": "vision-key",
    })
    db = await _vision_db(tmp_path, "e02_tool.db")
    try:
        route = mca_vision.resolve_route()
        mca_vision.store_capability(route, mca_vision.CapabilityVerdict(
            "rate_limited", "vision_rate_limited", None, time.monotonic(),
            "http_429", retry_after=300.0, rate_limit_streak=1))
        msg = _photo(910, serial=1)
        assets = await mca_vision.register_intake_assets(db, msg)
        assert assets
        calls = []

        async def transport(url, *, payload, headers, timeout):
            calls.append({"url": url, "model": payload.get("model")})
            return 200, _ok_body()

        res = await mca_vision.recognize_target(
            db, chat_id=VISION_CHAT, reply_tg_id=910, wait_seconds=0,
            transport=transport)
        assert res["status"] == "unavailable"
        assert res["reason"] == "vision_rate_limited"
        assert "лимит" in res["visible_reason"].lower()
        assert not res.get("visual_description")
        assert calls == []                # cached rate limit: no probe spam
        assert mca_vision.resolve_route().model == (
            "nvidia/nemotron-3.5-super-vl:free")
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_e02_no_false_analysis_in_media_readiness_while_rate_limited(
        tmp_path, monkeypatch, _vision_env):
    _patched_hot(monkeypatch, {
        "models.vision_api_base_url": "https://openrouter.ai/api/v1",
        "models.vision_model": "nvidia/nemotron-3.5-super-vl:free",
        "keys.vision_api_key": "vision-key",
    })
    # Postgen outcome maps rate-limited without content claims.
    from services import postgen_vision as pv
    state = mca_vision.EffectiveVisionState(
        requested=True, effective_enabled=False,
        reason="vision_rate_limited",
        visible_reason="Превышен лимит запросов провайдера",
        source="dedicated", model="nvidia/nemotron-3.5-super-vl:free",
        base_url="https://openrouter.ai/api/v1",
        capability="rate_limited", config_revision="x")
    outcome = pv._outcome_from_state(state)
    assert outcome.status == pv.STATUS_RATE_LIMITED
    assert not outcome.has_content
    block = pv.render_direct_block(outcome)
    assert 'status="rate_limited"' in block
    assert "visual_description" not in block
    assert pv.tool_payload(outcome)["status"] == pv.STATUS_RATE_LIMITED
    assert "visual_description" not in pv.tool_payload(outcome)

    # MediaReadiness honest note/evidence (text chat continues; image unknown).
    readiness = mr.MediaReadiness(
        chat_id=VISION_CHAT, target_message_id=920,
        association_status=mr.ASSOC_RESOLVED,
        analysis_status=mr.ANALYSIS_UNAVAILABLE,
        reason_code="vision_rate_limited", media_dependent=True)
    assert not readiness.ready
    assert readiness.failed
    note = readiness.honest_note()
    assert "распознать не удалось" in note
    assert "частоту запросов" in note.lower()
    assert "визуальное описание" not in readiness.evidence_block()
