#!/usr/bin/env python3
"""Small behavioral RED/GREEN probe (no external services)."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path


async def run(source: Path) -> dict:
    if str(source) not in sys.path:
        sys.path.insert(0, str(source))
    os.environ["IMAGE_ARTIFACT_DIR"] = tempfile.mkdtemp(prefix="media-probe-")
    results = {}

    def check(name, fn):
        try:
            results[name] = {"ok": bool(fn()), "detail": ""}
        except Exception as exc:
            results[name] = {"ok": False,
                             "detail": f"{type(exc).__name__}: {exc}"}

    from services import managed_directives as md
    from services import shop_task_plan as stp
    from services.database import DatabaseService

    check("event_time_trigger_grammar",
          lambda: "weekdays" in (md._validate_trigger({
              "kind": "event", "event": "message", "weekdays": [0, 1],
              "tz": "UTC"})[0] or {}))
    check("deliver_media_step_grammar",
          lambda: bool(md._validate_steps([{
              "action": "deliver",
              "media": {"asset_id": "med_" + "a" * 32}}])[0]))
    try:
        from services import media_references as mr
        results["durable_media_reference_module"] = {
            "ok": hasattr(mr, "extract_media_descriptor"),
            "detail": ""}
    except Exception as exc:
        results["durable_media_reference_module"] = {
            "ok": False, "detail": f"{type(exc).__name__}: {exc}"}

    async def event_media_store():
        tmp = tempfile.mkdtemp(prefix="media-probe-db-")
        db = DatabaseService(str(Path(tmp) / "probe.db"))
        await db.initialize()
        try:
            grant = (await __import__(
                "services.action_grants", fromlist=["issue_grant"]).issue_grant(
                db, kind="paid_directive", owner_user_id=1, chat_id=-1001,
                capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
                scope={"params": {"directive": True}},
                source_kind="manual_admin", order_id="probe",
                ttl_seconds=3600, now=1700000000)).grant
            created = await md.create_directive(
                db, owner_user_id=1, chat_id=-1001,
                steps=[{"action": "noop"}],
                trigger={"kind": "event", "event": "photo",
                         "has_media": True, "media_kind": "photo"},
                grant_id=grant.grant_id,
                grant_generation=grant.generation,
                limits={"max_runs": 2}, expires_at=1700003600,
                admin_verified=True, now=1700000000)
            assert created.ok, created.reason_code
            await md.notify_event(db, {
                "event_key": "msg:-1001:1:photo", "kind": "photo",
                "kinds": ["message", "photo"], "chat_id": -1001,
                "user_id": 2, "message_id": 1, "has_media": True,
                "media_kind": "photo", "reply_to_bot": False, "text": "кот",
                "media": {"kind": "photo", "file_id": "fid-probe",
                          "file_unique_id": "u-probe",
                          "mime": "image/png", "filename": "p.png"}},
                now=1700000000)
            rows = await (await db.db.execute(
                "SELECT content_json FROM %s" %
                md.ACTION_DIRECTIVE_EVENTS_TABLE)).fetchall()
            content = json.loads(rows[0]["content_json"])
            return bool(content.get("media", {}).get("asset_id"))
        finally:
            await db.close()

    results["event_media_persisted"] = {
        "ok": await event_media_store(), "detail": ""}

    def planner_event_time_grammar():
        val = stp.validate_plan(json.dumps({
            "steps": [{"action": "deliver", "text": "ok"}],
            "trigger": {"kind": "event", "event": "message",
                        "weekdays": [0, 1, 2, 3, 4],
                        "time_window": {"start": "09:00", "end": "18:00"}},
            "limits": {"max_runs": 2},
            "expires_at": 1797246000,
        }), allowed_tools=[], now=1797242400,
            timezone="Europe/Moscow")
        trigger = (val.plan or {}).get("trigger") or {}
        return bool(val.ok and trigger.get("weekdays") == [0, 1, 2, 3, 4]
                    and trigger.get("time_window")
                    and trigger.get("tz") == "Europe/Moscow")

    check("planner_event_time_grammar", planner_event_time_grammar)
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=str(
        Path(__file__).resolve().parents[2]))
    parser.add_argument("--output", default="")
    args = parser.parse_args()
    data = asyncio.run(run(Path(args.source).resolve()))
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0 if all(v.get("ok") for v in data.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
