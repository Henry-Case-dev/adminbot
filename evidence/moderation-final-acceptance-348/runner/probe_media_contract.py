#!/usr/bin/env python3
"""Deterministic contract probe for P3 whole-media media_allow filter subsets.

Read-only: calls the real candidate `services.shop_moderation_intent.build_intent`
with the accepted/refused filter shapes from the existing contract tests.  It
supplements, and never replaces, the real-L1/Writer scenarios.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ENV_FILE = __import__("os").environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
if ENV_FILE:
    try:
        from dotenv import load_dotenv
        load_dotenv(ENV_FILE, override=False)
    except Exception:  # noqa: BLE001
        pass

from services import shop_moderation_intent as mi  # noqa: E402


WHOLE_MEDIA_MARKERS = (
    "media", "all", "any", "all_media", "all media", "all-media",
    "media_all", "медиа", "все", "всё", "все медиа", "все-медиа",
)
WHOLE_BLOCKED_KINDS = (
    "photo,video,document,animation,audio,voice,video_note,sticker"
)
REFUSED_ALLOW_FILTERS = (
    "photo", "video", "photo,video", "photo_video", "video_note",
    "photo,text", "text", "poll", "media,photo", "photos-with-cats",
    "photo,video,document,animation,audio,voice,video_note,sticker,text",
)


def _target():
    return mi.ReplyTarget(user_id=6003, name="Сергей", username="u6003")


def _build(capability: str, *, match_media: str = "",
           duration: int | None = None):
    return mi.build_intent(
        mi.ParsedIntent(capability=capability, duration_seconds=duration,
                        match_media=match_media),
        reply=None, buyer_user_id=1, fallback_seconds=None,
        max_seconds=366 * 86400, proposal_text="test", target=_target())


def _result(capability: str, match_media: str, duration: int | None):
    intent, reason, missing = _build(
        capability, match_media=match_media, duration=duration)
    return {
        "capability": capability,
        "match_media_input": match_media,
        "duration_seconds_input": duration,
        "intent": None if intent is None else {
            "capability": intent.capability,
            "match_media": intent.match_media,
            "duration_seconds": intent.duration_seconds,
        },
        "reason": reason,
        "missing": list(missing),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    checks: list[dict] = []

    def check(name: str, expected, actual):
        ok = expected == actual
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": ok})
        return ok

    cases = []
    for marker in WHOLE_MEDIA_MARKERS:
        r = _result("media_allow", marker, None)
        cases.append(r)
        check(f"allow_accepts_marker:{marker}", True,
              r["reason"] == "" and r["intent"] is not None
              and r["intent"]["capability"] == "media_allow"
              and r["intent"]["match_media"] == "")
    for raw in REFUSED_ALLOW_FILTERS:
        r = _result("media_allow", raw, None)
        cases.append(r)
        check(f"allow_refuses:{raw}", True,
              r["intent"] is None
              and r["reason"] == "condition_not_applicable"
              and r["missing"] == [])
    r = _result("media_allow", WHOLE_BLOCKED_KINDS, None)
    cases.append(r)
    check("allow_accepts_complete_blocked_set", True,
          r["reason"] == "" and r["intent"] is not None
          and r["intent"]["match_media"] == "")
    r = _result("media_allow", "", None)
    cases.append(r)
    check("allow_without_filter_unchanged", True,
          r["reason"] == "" and r["intent"] is not None
          and r["intent"]["capability"] == "media_allow"
          and r["intent"]["match_media"] == "")
    for raw in ("photo_video", "photo,video"):
        r = _result("media_restrict", raw, 172800)
        cases.append(r)
        check(f"restrict_keeps_{raw}", True,
              r["reason"] == "" and r["intent"] is not None
              and r["intent"]["capability"] == "media_restrict"
              and r["intent"]["match_media"] == ""
              and r["intent"]["duration_seconds"] == 172800)
    for raw in ("media", "медиа"):
        r = _result("media_restrict", raw, 172800)
        cases.append(r)
        check(f"restrict_absorbs_{raw}", True,
              r["reason"] == "" and r["intent"] is not None
              and r["intent"]["capability"] == "media_restrict"
              and r["intent"]["match_media"] == "")
    r = _result("mute", "media", 172800)
    cases.append(r)
    check("mute_whole_media_resolves_restrict", True,
          r["reason"] == "" and r["intent"] is not None
          and r["intent"]["capability"] == "media_restrict"
          and r["intent"]["match_media"] == "")
    r = _result("delete_new_messages", "photo", 3600)
    cases.append(r)
    check("standing_delete_keeps_photo_filter", True,
          r["reason"] == "" and r["intent"] is not None
          and r["intent"]["capability"] == "delete_new_messages"
          and r["intent"]["match_media"] == "photo")

    failed = [c["name"] for c in checks if not c["ok"]]
    result = {
        "probe": "media_allow_filter_subsets",
        "source": "services/shop_moderation_intent.py",
        "checks": checks,
        "checks_total": len(checks),
        "checks_passed": len([c for c in checks if c["ok"]]),
        "checks_failed": len(failed),
        "failed_checks": failed,
        "cases": cases,
        "verdict": "PASS" if not failed else "FAIL",
    }
    out = Path(args.out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2,
                              sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": result["verdict"],
                      "checks_total": result["checks_total"],
                      "checks_passed": result["checks_passed"],
                      "checks_failed": result["checks_failed"],
                      "failed_checks": failed}, ensure_ascii=False))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
