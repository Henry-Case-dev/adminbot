#!/usr/bin/env python3
"""Negative controls against the deployed 2.58.345 product code.

No candidate product tree is importable: the caller must put the harness-only
overlay first and /var/www/admin_bot second. The script asserts the loaded
product files/version before testing.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from services import shop_moderation_intent as smi
import config.settings as settings

ROOT = Path("/var/www/admin_bot").resolve()


def _bind() -> dict:
    services_file = Path(smi.__file__).resolve()
    if ROOT not in services_file.parents:
        raise SystemExit(f"product shadowing: {services_file}")
    if str(settings.APP_VERSION) != "2.58.345":
        raise SystemExit(f"version mismatch: {settings.APP_VERSION!r}")
    return {
        "product_root": str(ROOT),
        "shop_moderation_intent_file": str(services_file),
        "shop_moderation_intent_sha256": hashlib.sha256(
            services_file.read_bytes()).hexdigest(),
        "app_version": str(settings.APP_VERSION),
    }


def _target(user_id: int, username: str) -> smi.ReplyTarget:
    return smi.ReplyTarget(
        user_id=int(user_id), username=username, name=f"U{user_id}",
        source="negative-control")


def _build(parsed: smi.ParsedIntent, target: smi.ReplyTarget):
    return smi.build_intent(
        parsed, reply=None, buyer_user_id=7001,
        fallback_seconds=3600, max_seconds=0,
        proposal_text="negative control", target=target)


def _case(name: str, parsed: smi.ParsedIntent, target: smi.ReplyTarget,
          expect) -> dict:
    intent, reason, missing = _build(parsed, target)
    actual = {
        "intent": None if intent is None else {
            "capability": intent.capability,
            "target_user_id": intent.target_user_id,
            "duration_seconds": intent.duration_seconds,
            "match_media": intent.match_media,
            "cadence": intent.cadence,
        },
        "reason": reason,
        "missing": list(missing),
    }
    ok = expect(actual)
    return {"name": name, "ok": bool(ok), "expected": "see predicate",
            "actual": actual}


def main() -> int:
    binding = _bind()
    target = _target(6003, "u6003")
    mute_target = _target(5005, "u5005")
    cases = [
        _case(
            "media_restrict_text_filter_condition_not_applicable",
            smi.ParsedIntent(capability="media_restrict",
                             duration_seconds=3600, match_media="text"),
            target,
            lambda a: a["reason"] == "condition_not_applicable"
            and a["intent"] is None),
        _case(
            "media_restrict_unknown_filter_condition_not_applicable",
            smi.ParsedIntent(capability="media_restrict",
                             duration_seconds=3600, match_media="bogus"),
            target,
            lambda a: a["reason"] == "condition_not_applicable"
            and a["intent"] is None),
        _case(
            "plain_mute_unchanged",
            smi.ParsedIntent(capability="mute", duration_seconds=3600),
            mute_target,
            lambda a: a["intent"] is not None
            and a["intent"]["capability"] == "mute"
            and a["intent"]["match_media"] == ""
            and a["intent"]["target_user_id"] == 5005),
        _case(
            "delete_new_keeps_match_media",
            smi.ParsedIntent(capability="delete_new_messages",
                             duration_seconds=3600, match_media="photo",
                             cadence=2),
            target,
            lambda a: a["intent"] is not None
            and a["intent"]["capability"] == "delete_new_messages"
            and a["intent"]["match_media"] == "photo"
            and a["intent"]["cadence"] == 2),
        _case(
            "media_restrict_absorbs_comma_photo_video",
            smi.ParsedIntent(capability="media_restrict",
                             duration_seconds=172800,
                             match_media="photo,video"),
            target,
            lambda a: a["intent"] is not None
            and a["intent"]["capability"] == "media_restrict"
            and a["intent"]["match_media"] == ""),
        _case(
            "finite_mute_photo_video_normalizes_to_media_restrict",
            smi.ParsedIntent(capability="mute", duration_seconds=172800,
                             match_media="photo,video"),
            target,
            lambda a: a["intent"] is not None
            and a["intent"]["capability"] == "media_restrict"
            and a["intent"]["match_media"] == ""),
        _case(
            "media_restrict_underscore_photo_video_still_rejected",
            smi.ParsedIntent(capability="media_restrict",
                             duration_seconds=172800,
                             match_media="photo_video"),
            target,
            lambda a: a["reason"] == "condition_not_applicable"
            and a["intent"] is None),
    ]
    result = {
        "product_binding": binding,
        "cases": cases,
        "passed": sum(1 for item in cases if item["ok"]),
        "total": len(cases),
        "verdict": "PASS" if all(item["ok"] for item in cases) else "FAIL",
    }
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
