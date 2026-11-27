# -*- coding: utf-8 -*-
"""Probe E on 2.58.257: effective vision route (hot loaded), one real VLM
analysis, downstream consumer state, and L1 action-space capture."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, "/var/www/admin_bot")
os.chdir("/var/www/admin_bot")

import config.settings  # noqa: E402
from config.settings import settings  # noqa: E402

OUT: dict = {}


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

    return {
        "ready_by_model_24h": rows(
            "SELECT analyzer_provider, analyzer_model, COUNT(*) n, "
            "MAX(completed_at) last FROM mca_media_analyses "
            "WHERE status IN ('ready','no_text') "
            "AND completed_at >= strftime('%s','now') - 24*3600 "
            "GROUP BY analyzer_provider, analyzer_model ORDER BY n DESC"),
        "ready_after_deploy": rows(
            "SELECT COUNT(*) n, MIN(completed_at) first, MAX(completed_at) last "
            "FROM mca_media_analyses WHERE status='ready' "
            "AND completed_at >= ?", (1795764632,)),
        "ready_sample": rows(
            "SELECT id, asset_id, analyzer_model, ocr_blocks IS NOT NULL has_ocr, "
            "length(COALESCE(visual_description,'')) desc_len, completed_at "
            "FROM mca_media_analyses WHERE status='ready' "
            "ORDER BY completed_at DESC LIMIT 3"),
        "delivery_consumer": rows(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND (name LIKE '%vision%' OR name LIKE '%media%')"),
    }


async def vision_hot():
    from services import mca_vision as mv
    from services import hot_config as hot
    out = {}
    route = mv.resolve_route()
    out["route"] = {"model": route.model, "base_url": route.base_url,
                    "source": route.source, "api_type": route.api_type,
                    "config_revision": route.config_revision}
    out["route_config_problem"] = mv.route_config_problem(route)
    out["vision_key_fp"] = mv._key_fingerprint(mv.api_key_for(route))
    out["main_key_fp"] = mv._key_fingerprint(hot.get("keys.llm_api_key", "") or "")
    out["same_key"] = out["vision_key_fp"] == out["main_key_fp"]
    try:
        verdict = await mv.probe_connection(route)
        out["probe"] = {"capability": verdict.capability,
                        "reason": verdict.reason,
                        "detail": str(verdict.detail or "")[:120]}
    except Exception as exc:
        out["probe"] = "ERR %s: %s" % (type(exc).__name__, str(exc)[:160])
    return out


async def one_asset_analysis():
    from services import mca_vision as mv
    from services.local_bot_api import build_local_api_session
    from services.media_download import download_api_file_bytes
    from aiogram import Bot
    c = ro()
    row = dict(c.execute(
        "SELECT asset_id, chat_id, tg_message_id, asset_kind, file_id, mime, "
        "byte_size, width, height, media_group_id FROM mca_media_assets "
        "WHERE mime LIKE 'image/%' ORDER BY created_at DESC LIMIT 1").fetchone())
    c.close()
    bot = Bot(token=settings.API_TOKEN,
              session=build_local_api_session(settings.LOCAL_BOT_API_URL))
    out = {"asset": {k: row[k] for k in row if k != "file_id"}}
    diag = {}
    try:
        data = await download_api_file_bytes(bot, row["file_id"],
                                             site="lvs-e", diagnostics=diag)
        out["download"] = {"bytes": len(data), "diag": diag,
                           "sha256": hashlib.sha256(data).hexdigest()}
        image = mv.validate_image_bytes(data, declared_mime=row["mime"] or "")
        out["validated"] = {"mime": image.mime, "w": image.width,
                            "h": image.height}
        analysis = await mv.analyze_image_bytes(image,
                                                chat_id=int(row["chat_id"]))
        out["analysis"] = {
            "status": analysis.status,
            "ocr_blocks": len(analysis.ocr_blocks or []),
            "description_head": str(analysis.visual_description or "")[:300],
            "description_len": len(analysis.visual_description or ""),
            "uncertainty": list(analysis.uncertainty or [])[:5],
            "confidence": analysis.self_reported_confidence,
            "error_reason": analysis.error_reason,
            "diagnostics": analysis.diagnostics}
        # downstream: real DB methods on a throw-away DB, same rows
        from services.media_readiness import assess_asset
        from services.database import DatabaseService
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        db = DatabaseService(tmp.name)
        try:
            await db.initialize()
            rec = {"asset_id": row["asset_id"], "chat_id": row["chat_id"],
                   "tg_message_id": row["tg_message_id"],
                   "asset_kind": row["asset_kind"], "file_id": row["file_id"],
                   "mime": image.mime, "byte_size": image.byte_size,
                   "width": image.width, "height": image.height,
                   "media_group_id": row.get("media_group_id"),
                   "file_unique_id": "", "size_variant": ""}
            await db.upsert_media_asset(rec)
            scope = mv.access_scope_for(int(row["chat_id"]))
            aid = await db.record_media_analysis({
                "asset_id": row["asset_id"], "access_scope": scope,
                "analysis_schema_version": 1,
                "analyzer_provider": (analysis.diagnostics or {}).get(
                    "provider", ""),
                "analyzer_model": (analysis.diagnostics or {}).get("model", ""),
                "analyzer_config_revision": (analysis.diagnostics or {}).get(
                    "config_revision", ""),
                "prompt_version": "probe", "quality_profile": "default",
                "status": "running", "revision": 1})
            ok = await db.finish_media_analysis(
                aid, expected_revision=1, status=analysis.status,
                ocr_blocks=analysis.ocr_blocks or [],
                visual_description=analysis.visual_description,
                uncertainty=analysis.uncertainty or [],
                self_reported_confidence=analysis.self_reported_confidence,
                error_reason=analysis.error_reason or None)
            state = await assess_asset(db, chat_id=int(row["chat_id"]),
                                      asset=rec)
            out["downstream"] = {"analysis_id": aid, "finish_ok": ok,
                                 "state": state.analysis_status,
                                 "reason": state.reason_code,
                                 "desc_len": len(state.visual_description or ""),
                                 "desc_head": str(
                                     state.visual_description or "")[:150],
                                 "ocr_blocks": len(state.ocr_blocks or []),
                                 "model": state.model}
        finally:
            try:
                await db.close()
            except Exception:
                pass
            try:
                os.unlink(tmp.name)
            except Exception:
                pass
    except Exception as exc:
        out["error"] = "%s: %s" % (type(exc).__name__, str(exc)[:200])
    finally:
        try:
            await bot.session.close()
        except Exception:
            pass
    return out


async def l1_actions():
    import probe_common as pc
    pc._install_tap()
    llm = await pc.build_client()
    real_generate = llm.generate
    captured: list = []

    async def tapped(*a, **kw):
        if kw.get("step") == "l1_planner" and len(captured) < 3:
            msgs = a[0] if a else kw.get("messages") or []
            joined = "\n".join(str(m.get("content") if isinstance(m, dict)
                                   else m) for m in msgs)
            keep = [ln.strip()[:260] for ln in joined.splitlines()
                    if any(t in ln.upper() for t in
                           ("ACTION", "REACT", "SILENT", "REPLY"))]
            captured.append({"allowed_lines": keep[:8]})
        return await real_generate(*a, **kw)
    llm.generate = tapped
    turns = []
    for label, text, reply in (
            ("R1_emoji_only", "😂😂😂 ну ты даёшь", True),
            ("R2_nu_takoe", "Бот, ну такое", False),
            ("R3_ambient_tired", "устал сегодня, весь день созвоны", False),
    ):
        turns.append(await pc.run_turn(llm, label, text, reply_to_bot=reply))
    return {"action_space": captured, "turns": turns}


async def main(out_path):
    import probe_common as pc
    await pc.load_hot()
    OUT["db"] = db_facts()
    OUT["vision"] = await vision_hot()
    try:
        OUT["asset_analysis"] = await one_asset_analysis()
    except Exception as exc:
        OUT["asset_analysis"] = "ERR %s: %s" % (type(exc).__name__,
                                                str(exc)[:200])
    try:
        OUT["l1_actions"] = await l1_actions()
    except Exception as exc:
        OUT["l1_actions"] = "ERR %s: %s" % (type(exc).__name__, str(exc)[:200])
    json.dump(OUT, open(out_path, "w"), ensure_ascii=True, indent=1,
              default=str)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
    print("probe_e_done")
