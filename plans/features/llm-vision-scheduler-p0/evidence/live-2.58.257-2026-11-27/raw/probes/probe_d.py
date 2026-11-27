# -*- coding: utf-8 -*-
"""Probe D on 2.58.257: vision route probe + L1 action-space capture."""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys

sys.path.insert(0, "/var/www/admin_bot")
os.chdir("/var/www/admin_bot")

import config.settings  # noqa: E402
from config.settings import settings  # noqa: E402

OUT: dict = {}
CHAT_ID = -1001234567890


def ro():
    c = sqlite3.connect(
        "file:/var/www/admin_bot/local_database.db?mode=ro", uri=True,
        timeout=15)
    c.row_factory = sqlite3.Row
    return c


def db_facts():
    c = ro()

    def rows(s, a=()):
        return [dict(r) for r in c.execute(s, a).fetchall()]

    out = {}
    out["vision_fail_detail"] = rows(
        "SELECT job_id, status, reason_code, error_code, attempt, created_at, "
        "finished_at FROM task_jobs WHERE kind='vision.media' "
        "AND status != 'completed' ORDER BY finished_at DESC LIMIT 12")
    out["vision_ok_recent"] = rows(
        "SELECT job_id, status, reason_code, created_at, finished_at "
        "FROM task_jobs WHERE kind='vision.media' AND status='completed' "
        "ORDER BY finished_at DESC LIMIT 5")
    out["analysis_status_72h"] = rows(
        "SELECT status, error_reason, COUNT(*) n, MIN(started_at) first, "
        "MAX(completed_at) last FROM mca_media_analyses "
        "WHERE started_at >= strftime('%s','now') - 72*3600 "
        "GROUP BY status, error_reason")
    out["media_assets_72h"] = rows(
        "SELECT asset_kind, mime, COUNT(*) n FROM mca_media_assets "
        "WHERE created_at >= strftime('%s','now') - 72*3600 "
        "GROUP BY asset_kind, mime")
    c.close()
    return out


async def vision_route_facts():
    from services import mca_vision as mv
    out = {}
    route = mv.resolve_route()
    out["route"] = {k: getattr(route, k, None) for k in
                    ("model", "base_url", "source", "dedicated",
                     "api_type", "config_revision")}
    try:
        out["route_config_problem"] = mv.route_config_problem(route)
    except Exception as exc:
        out["route_config_problem"] = "ERR %s" % type(exc).__name__
    try:
        main_route = mv._main_route()
        out["main_route"] = {"base": main_route[0], "model": main_route[1]}
    except Exception as exc:
        out["main_route"] = "ERR %s" % type(exc).__name__
    try:
        out["key_fingerprint_vision"] = mv._key_fingerprint(
            mv.api_key_for(route))
    except Exception as exc:
        out["key_fingerprint_vision"] = "ERR %s" % type(exc).__name__
    try:
        from services import hot_config as hot
        main_key = hot.get("keys.llm_api_key", "") or ""
        out["key_fingerprint_main"] = mv._key_fingerprint(main_key)
        out["vision_key_fp_equals_main"] = (
            out["key_fingerprint_vision"] == out["key_fingerprint_main"])
    except Exception as exc:
        out["key_fingerprint_main"] = "ERR %s" % type(exc).__name__
    try:
        verdict = await mv.probe_connection(route)
        out["probe"] = {"capability": verdict.capability,
                        "reason": verdict.reason,
                        "detail": str(verdict.detail or "")[:120]}
    except Exception as exc:
        out["probe"] = "ERR %s: %s" % (type(exc).__name__, str(exc)[:160])
    return out


async def l1_actions():
    import probe_common as pc
    await pc.load_hot()
    pc._install_tap()
    llm = await pc.build_client()
    captured: list = []
    real_generate = llm.generate

    async def tapped(*a, **kw):
        if kw.get("step") == "l1_planner" and not captured:
            msgs = a[0] if a else kw.get("messages") or []
            joined = "\n".join(str(m.get("content") if isinstance(m, dict)
                                   else m) for m in msgs)
            keep = [ln for ln in joined.splitlines()
                    if any(t in ln.upper() for t in
                           ("ACTION", "REACT", "SILENT", "REPLY"))]
            captured.append([ln[:300] for ln in keep[:8]])
            captured.append({"payload_kwargs": {k: str(v)[:60] for k, v in
                                               kw.items() if k != "messages"}})
        return await real_generate(*a, **kw)
    llm.generate = tapped

    turns = []
    for label, text, reply in (
            ("R1_emoji_only", "😂😂😂 ну ты даёшь", True),
            ("R2_nu_takoe", "Бот, ну такое", False),
            ("R3_ambient_tired", "устал сегодня, весь день созвоны", False),
    ):
        turns.append(await pc.run_turn(llm, label, text, reply_to_bot=reply))
    return {"action_space_lines": captured, "turns": turns}


async def main(out_path):
    import probe_common as pc
    OUT["db"] = db_facts()
    OUT["vision"] = await vision_route_facts()
    try:
        OUT["l1_actions"] = await l1_actions()
    except Exception as exc:
        OUT["l1_actions"] = "ERR %s: %s" % (type(exc).__name__, str(exc)[:200])
    json.dump(OUT, open(out_path, "w"), ensure_ascii=True, indent=1,
              default=str)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
    print("probe_d_done")
