# -*- coding: utf-8 -*-
"""Vision live probe on deployed 2.58.257 (in-process, real Bot API, real VLM).

No Telegram sends. Prod SQLite is opened read-only; the media store writes go
to a throw-away DatabaseService DB (real schema/real methods).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import time

sys.path.insert(0, "/var/www/admin_bot")
os.chdir("/var/www/admin_bot")

import config.settings  # noqa: E402
from config.settings import settings  # noqa: E402

OUT: dict = {}


def prod_ro():
    return sqlite3.connect(
        "file:/var/www/admin_bot/local_database.db?mode=ro", uri=True,
        timeout=15)


def pick_assets() -> dict:
    c = prod_ro()
    c.row_factory = sqlite3.Row

    def rows(sql, args=()):
        return [dict(r) for r in c.execute(sql, args).fetchall()]

    out = {}
    out["latest_image"] = (rows(
        "SELECT asset_id, chat_id, tg_message_id, asset_kind, file_id, mime, "
        "byte_size, width, height, media_group_id, content_hash "
        "FROM mca_media_assets WHERE mime LIKE 'image/%' AND file_id IS NOT NULL "
        "AND file_id != '' ORDER BY created_at DESC LIMIT 3"))
    out["album"] = rows(
        "SELECT asset_id, chat_id, tg_message_id, file_id, mime, byte_size, "
        "media_group_id FROM mca_media_assets WHERE media_group_id IS NOT NULL "
        "AND media_group_id != '' AND mime LIKE 'image/%' "
        "ORDER BY created_at DESC LIMIT 6")
    out["analyses_96h"] = rows(
        "SELECT status, COUNT(*) n FROM mca_media_analyses "
        "WHERE created_at >= strftime('%s','now') - 96*3600 "
        "GROUP BY status")
    out["analyses_ready_recent"] = rows(
        "SELECT id, asset_id, status, analyzer_model, analyzer_provider, "
        "revision, completed_at FROM mca_media_analyses "
        "WHERE status IN ('ready','no_text') AND completed_at IS NOT NULL "
        "ORDER BY completed_at DESC LIMIT 5")
    out["vision_job_errors"] = rows(
        "SELECT reason_code, error_code, COUNT(*) n, MAX(finished_at) last "
        "FROM task_jobs WHERE kind='vision.media' AND status='failed' "
        "GROUP BY reason_code, error_code")
    out["download_events"] = rows(
        "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%download%'")
    c.close()
    return out


def make_bot(local: bool):
    from aiogram import Bot
    from services.local_bot_api import (build_local_api_session,
                                        telegram_local_mode_enabled)
    if local and telegram_local_mode_enabled():
        return Bot(token=settings.API_TOKEN,
                   session=build_local_api_session(settings.LOCAL_BOT_API_URL))
    return Bot(token=settings.API_TOKEN)


async def dl(bot, file_id, **kw):
    from services.media_download import (MediaDownloadError,
                                         download_api_file_bytes)
    diag: dict = {}
    t0 = time.perf_counter()
    try:
        data = await download_api_file_bytes(bot, file_id, site="lvs-probe",
                                             diagnostics=diag, **kw)
        return {"ok": True, "bytes": len(data), "sha256": hashlib.sha256(
            data).hexdigest(), "diagnostics": diag,
            "elapsed_s": round(time.perf_counter() - t0, 2), "_data": data}
    except MediaDownloadError as exc:
        return {"ok": False, "stage": str(getattr(exc, "stage", "")),
                "error_class": str(getattr(exc, "error_class", "")),
                "retryable": bool(getattr(exc, "retryable", False)),
                "detail": str(exc)[:160], "diagnostics": diag,
                "elapsed_s": round(time.perf_counter() - t0, 2)}
    except Exception as exc:
        return {"ok": False, "stage": "unexpected",
                "error_class": type(exc).__name__, "detail": str(exc)[:160],
                "diagnostics": diag,
                "elapsed_s": round(time.perf_counter() - t0, 2)}


async def main(out_path: str) -> None:
    from services import mca_vision
    from services.media_download import local_api_enabled
    from services.local_bot_api import bot_api_mode
    from services.database import DatabaseService

    OUT["assets"] = pick_assets()
    bot = make_bot(True)
    OUT["bot_api_mode"] = bot_api_mode(bot)

    cand = OUT["assets"]["latest_image"]
    if not cand:
        OUT["error"] = "no image asset"
        json.dump(OUT, open(out_path, "w"), ensure_ascii=True, indent=1,
                  default=str)
        return
    asset = cand[0]
    file_id = asset["file_id"]

    # 1) real download, local Bot API path
    OUT["download_real"] = await dl(bot, file_id, attempts=3, sleep=1.0,
                                    timeout=30.0)
    data = OUT["download_real"].pop("_data", None)
    if data:
        OUT["download_real"]["declared_byte_size"] = asset.get("byte_size")
        OUT["download_real"]["byte_size_match"] = (
            asset.get("byte_size") in (None, len(data)))

    # 2) concurrent repeat of the same file id
    if data:
        r1, r2 = await asyncio.gather(dl(bot, file_id, attempts=1,
                                         timeout=30.0),
                                      dl(bot, file_id, attempts=1,
                                         timeout=30.0))
        OUT["concurrent_same_id"] = {
            "both_ok": bool(r1.get("ok") and r2.get("ok")),
            "same_sha": r1.get("sha256") == r2.get("sha256") ==
                        OUT["download_real"].get("sha256"),
            "bytes": [r1.get("bytes"), r2.get("bytes")]}

    # 3) real failure classes
    OUT["nonexistent_id_local"] = await dl(bot, "AgACAgIAAxkBAAIBogZzzzzz",
                                           attempts=1, timeout=15.0)
    cloud = make_bot(False)
    OUT["cloud_session_mode"] = bot_api_mode(cloud)
    OUT["nonexistent_id_cloud"] = await dl(cloud, "AgACAgIAAxkBAAIBogZzzzzz",
                                           attempts=1, timeout=20.0)

    # 4) album: two real ids from one media group (if present)
    album = [a for a in OUT["assets"]["album"]
             if a["media_group_id"] == (OUT["assets"]["album"][0]
                                        ["media_group_id"] if OUT["assets"]
                                        ["album"] else None)][:2]
    if len(album) >= 2:
        res = await asyncio.gather(*[dl(bot, a["file_id"], attempts=1,
                                        timeout=30.0) for a in album])
        OUT["album_pair"] = {"media_group_id": album[0]["media_group_id"],
                             "results": [{k: v for k, v in r.items()
                                          if k != "_data"} for r in res]}

    # 5) validate + real VLM analysis + downstream context state
    if data:
        from services.mca_vision import (analyze_image_bytes,
                                         validate_image_bytes)
        try:
            image = validate_image_bytes(data,
                                         declared_mime=asset.get("mime") or "")
            OUT["validate"] = {"mime": image.mime, "width": image.width,
                               "height": image.height,
                               "byte_size": image.byte_size}
        except Exception as exc:
            OUT["validate"] = "ERR %s: %s" % (type(exc).__name__,
                                              str(exc)[:120])
            image = None
        if image is not None:
            t0 = time.perf_counter()
            try:
                analysis = await analyze_image_bytes(
                    image, chat_id=int(asset["chat_id"]))
                OUT["analysis"] = {
                    "status": analysis.status,
                    "ocr_blocks": len(analysis.ocr_blocks or []),
                    "visual_description": str(
                        analysis.visual_description or "")[:400],
                    "uncertainty": list(analysis.uncertainty or [])[:5],
                    "confidence": analysis.self_reported_confidence,
                    "error_reason": analysis.error_reason,
                    "diagnostics": analysis.diagnostics,
                    "elapsed_s": round(time.perf_counter() - t0, 2)}
            except Exception as exc:
                OUT["analysis"] = "ERR %s: %s" % (type(exc).__name__,
                                                  str(exc)[:200])
            # downstream store+consume on a throw-away DB with real methods
            tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
            tmp.close()
            db = DatabaseService(tmp.name)
            try:
                await db.initialize()
                rec = {"asset_id": asset["asset_id"], "chat_id": asset["chat_id"],
                       "tg_message_id": asset["tg_message_id"],
                       "asset_kind": asset["asset_kind"],
                       "file_id": file_id, "mime": image.mime,
                       "byte_size": image.byte_size, "width": image.width,
                       "height": image.height,
                       "media_group_id": asset.get("media_group_id"),
                       "file_unique_id": "", "size_variant": ""}
                await db.upsert_media_asset(rec)
                a = OUT.get("analysis")
                if isinstance(a, dict):
                    aid = await db.record_media_analysis({
                        "asset_id": asset["asset_id"],
                        "access_scope": mca_vision.access_scope_for(
                            int(asset["chat_id"])),
                        "analysis_schema_version": 1,
                        "analyzer_provider": (a.get("diagnostics") or {}).get(
                            "provider", ""),
                        "analyzer_model": (a.get("diagnostics") or {}).get(
                            "model", ""),
                        "analyzer_config_revision": (a.get("diagnostics")
                                                    or {}).get(
                            "config_revision", ""),
                        "prompt_version": "probe",
                        "quality_profile": "default",
                        "status": "running", "revision": 1})
                    ok = await db.finish_media_analysis(
                        aid, expected_revision=1, status=a["status"],
                        ocr_blocks=[], visual_description=a["visual_description"],
                        uncertainty=a["uncertainty"],
                        self_reported_confidence=a["confidence"],
                        error_reason=a["error_reason"] or None)
                    from services.media_readiness import assess_asset
                    state = await assess_asset(db, chat_id=int(asset["chat_id"]),
                                               asset=rec)
                    OUT["downstream"] = {
                        "analysis_id": aid, "finish_ok": ok,
                        "state_status": state.analysis_status,
                        "reason_code": state.reason_code,
                        "description_len": len(state.visual_description or ""),
                        "description_head": str(
                            state.visual_description or "")[:150],
                        "model": state.model}
            except Exception as exc:
                OUT["downstream"] = "ERR %s: %s" % (type(exc).__name__,
                                                    str(exc)[:200])
            finally:
                try:
                    await db.close()
                except Exception:
                    pass
                try:
                    os.unlink(tmp.name)
                except Exception:
                    pass
    await bot.session.close()
    try:
        await cloud.session.close()
    except Exception:
        pass
    json.dump(OUT, open(out_path, "w"), ensure_ascii=True, indent=1,
              default=str)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
    print("vision_probe_done")
