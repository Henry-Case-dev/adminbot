#!/usr/bin/env python3
"""Recompute the evidence integrity and per-card checks (read-only)."""
from __future__ import annotations

import hashlib
import json
import re
import struct
import subprocess
from pathlib import Path

E = Path(__file__).resolve().parent.parent
REPO = Path("/workspace/adminbot")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def png_size(path: Path) -> tuple[int, int]:
    head = path.read_bytes()[:24]
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"not a PNG: {path}")
    return struct.unpack(">II", head[16:24])


def git(*args: str) -> str:
    return subprocess.check_output(["git", "-C", str(REPO), *args],
                                   text=True).strip()


identity = json.loads((E / "identity.json").read_text("utf-8"))
cards = json.loads((E / "cards.json").read_text("utf-8"))
pw = json.loads((E / "pw/checks.json").read_text("utf-8"))
bu = json.loads((E / "bu/checks.json").read_text("utf-8"))
checks: dict = {}
checks["candidate_ref"] = git("rev-parse", identity["candidate"]) == identity["candidate"]
checks["candidate_tree"] = git("rev-parse", f"{identity['candidate']}^{{tree}}") == identity["candidate_tree"]
checks["code_tree"] = git("rev-parse", f"{identity['code_commit']}^{{tree}}") == identity["code_tree"]
settings = git("show", f"{identity['candidate']}:config/settings.py")
checks["version_2_58_347"] = 'APP_VERSION = "2.58.347"' in settings
checks["ui_files_identical"] = all(
    item["same"] and item["moderation_fix_sha256"] == item["candidate_sha256"]
    for item in identity["ui_file_binding"].values())
source_ok = True
source_count = 0
for relative, meta in identity["source_evidence_sha256"].items():
    path = REPO / relative
    source_count += 1
    if (not path.exists() or sha(path) != meta["sha256"]
            or path.stat().st_size != meta["bytes"]):
        source_ok = False
checks["source_evidence_hashes"] = source_ok
checks["source_evidence_files"] = source_count
expected = cards["independent_expectations"]
checks["independent_facts"] = (
    expected["s5_preview_price_xtr"] == 75
    and expected["s5_preview_duration_seconds"] == 172800
    and expected["s5_preview_target_user_id"] == 6003
    and expected["payment_amount_xtr"] == 75
    and expected["vote_yes"] == 3 and expected["vote_no"] == 0
    and expected["vote_approved"] is True
    and expected["effect_state"] == "applied"
    and expected["effect_capability"] == "media_restrict"
    and expected["effect_until"] == 1797421139
    and cards["version"] == "2.58.347"
    and cards["candidate"] == identity["candidate"])
# p2 source timer: virtual-Telegram event + frozen quote, never the render value.
p2_report = json.loads((REPO / cards["source_binding"]["s5"]).read_text("utf-8"))
p2_record = p2_report["cases"][0]["record"]
p2_quote = str((p2_record.get("order") or {}).get("quote") or "")
quote_match = re.search(r"'poll': \{\s*'duration_seconds':\s*(\d+)",
                        p2_quote)
p2_quote_seconds = int(quote_match.group(1)) if quote_match else None
p2_events_path = REPO / cards["source_binding"]["p2_events"]
p2_poll_id = cards["source_binding"]["p2_poll_id"]
event_seconds = None
for line in p2_events_path.read_text("utf-8").splitlines():
    if not line.strip():
        continue
    event = json.loads(line)
    data = event.get("data") or {}
    if event.get("type") == "poll_created" and data.get("poll_id") == p2_poll_id:
        event_seconds = int(data.get("open_period") or 0)
        break
confirm_card = next(card for card in cards["cards"] if card["id"] == "confirm")
confirm_poll = next(msg for msg in confirm_card["messages"]
                    if msg["kind"] == "poll")
checks["p2_poll_seconds_event_3600"] = event_seconds == 3600
checks["p2_poll_seconds_quote_3600"] = p2_quote_seconds == 3600
checks["p2_poll_seconds_independent"] = (
    expected.get("p2_poll_seconds") == event_seconds == p2_quote_seconds == 3600)
checks["confirm_uses_p2_poll_seconds"] = (
    confirm_poll.get("open_period") == event_seconds == 3600
    and "60 мин" in str(confirm_poll.get("footer") or "")
    and confirm_card["source_facts"].get("poll_seconds") == 3600)
checks["pw_pass"] = pw["verdict"] == "PASS" and pw["counts"] == {
    "cards": 3, "widths": 2, "checks": 6, "passed": 6, "failed": 0,
    "screenshots": 6}
checks["bu_pass"] = bu["verdict"] == "PASS" and bu["counts"] == {
    "cards": 3, "widths": 2, "checks": 6, "passed": 6, "failed": 0,
    "screenshots": 6}
checks["bu_independent_dpr2"] = bu.get("device_scale_factor") == 2
checks["pw_engine"] = pw.get("chromium_version") == "160.0.8195.19"
checks["bu_engine"] = (
    bu.get("browser", {}).get("version", {}).get("product")
    == "Chrome/156.0.8078.129")

per_card = []
all_ok = True
png_diff_ok = True
screenshots = []
for engine in ("pw", "bu"):
    for card in cards["cards"]:
        for width in (360, 1024):
            result = json.loads(
                (E / f"{engine}/{card['id']}-{width}.json").read_text("utf-8"))
            dom = result["dom"]
            ok = (
                not result["failures"] and all(result["checks"].values())
                and dom["bodyData"] == {
                    "card": card["id"], "candidate": cards["candidate"],
                    "version": cards["version"]}
                and not dom["forbidden_hits"]
                and not dom["service_hex_ids"]
                and not dom["missing_expected_text"]
                and not dom["overflowNodes"]
                and dom["docScrollWidth"] == dom["clientWidth"])
            timer_ok = True
            if card["id"] == "confirm":
                timer_ok = ("Открытое голосование, 60 мин"
                            in dom["visibleText"]
                            and "10 мин" not in dom["visibleText"])
            per_card.append({"engine": engine, "card": card["id"],
                             "width": width, "ok": ok,
                             "poll_timer_ok": timer_ok})
            all_ok = all_ok and ok and timer_ok
            shot = E / f"{engine}/{card['id']}-{width}.png"
            if not shot.exists():
                all_ok = False
                continue
            size = png_size(shot)
            screenshots.append({
                "engine": engine, "card": card["id"], "width": width,
                "path": str(shot.relative_to(REPO)), "size": list(size),
                "sha256": sha(shot)})
for card in cards["cards"]:
    for width in (360, 1024):
        if sha(E / f"pw/{card['id']}-{width}.png") == \
                sha(E / f"bu/{card['id']}-{width}.png"):
            png_diff_ok = False
checks["all_12_card_checks"] = bool(per_card) and all(
    item["ok"] for item in per_card)
assertions = {"pw": 0, "bu": 0}
assertions_ok = True
for engine in ("pw", "bu"):
    for card in cards["cards"]:
        for width in (360, 1024):
            data = json.loads(
                (E / f"{engine}/{card['id']}-{width}.json").read_text("utf-8"))
            assertions[engine] += len(data["checks"])
            assertions_ok = assertions_ok and len(data["checks"]) == 20
checks["20_assertions_each"] = assertions_ok
checks["assertions_per_engine"] = assertions
checks["confirm_timer_60min_all_engines"] = all(
    item["poll_timer_ok"] for item in per_card
    if item["card"] == "confirm")
checks["screenshots_12"] = (
    len(screenshots) == 12
    and len({item["path"] for item in screenshots}) == 12)
checks["pw_360_1024_sizes"] = sorted({
    (item["width"], item["size"][0], item["size"][1])
    for item in screenshots if item["engine"] == "pw"}) == [
        (360, 360, 900), (1024, 1024, 900)]
checks["bu_360_1024_dpr2_sizes"] = sorted({
    (item["width"], item["size"][0], item["size"][1])
    for item in screenshots if item["engine"] == "bu"}) == [
        (360, 720, 1800), (1024, 2048, 1800)]
checks["pw_bu_png_bytes_differ"] = png_diff_ok
checks["verdict"] = "PASS" if all(
    value for value in checks.values()
    if isinstance(value, bool)) and all_ok else "FAIL"
(E / "verification.json").write_text(json.dumps({
    "candidate": identity["candidate"],
    "version": identity["version"],
    "checks": checks,
    "per_card": per_card,
    "screenshots": screenshots,
    "engine": {
        "playwright": pw.get("chromium_version"),
        "browser_use": bu.get("browser", {}).get("version", {}).get("product"),
    },
    "assertions": assertions,
    "p2_poll": {
        "poll_id": p2_poll_id,
        "events_open_period": event_seconds,
        "quote_duration_seconds": p2_quote_seconds,
        "independent_expectation": expected.get("p2_poll_seconds"),
        "confirm_open_period": confirm_poll.get("open_period"),
        "confirm_footer": confirm_poll.get("footer"),
        "p3_not_used": cards["source_binding"].get("p3_poll_seconds_not_used"),
    },
}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({
    "verdict": checks["verdict"],
    "failed": [key for key, value in checks.items()
               if isinstance(value, bool) and not value],
    "source_files": source_count,
    "screenshots": len(screenshots),
}, ensure_ascii=False))
