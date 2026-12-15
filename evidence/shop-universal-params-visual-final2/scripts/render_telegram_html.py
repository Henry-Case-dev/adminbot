#!/usr/bin/env python3
"""Independent non-author extraction + text verification of final-candidate
real-model Telegram messages for SHOP-UNIVERSAL-PARAMS-01.

Re-verification on exact candidate 6a361b5a / tree ae5bfbdd (BLOCK-1 fix).
Reads committed final-candidate runs (final-batch1.json, final-batch2.json,
summary.json, exact-candidate attempts), verifies commit/tree and every
recorded file hash against this worktree, extracts every actual user phrase
and bot message for 12 cases/16 messages, runs independent copy/leak/date/
restore-truthfulness checks against durable holder state stored in the run
records, and renders the exact messages via the existing local read-only
simulation viewer renderer (``tools.virtual_sim_viewer.render``).
No real Telegram is contacted or sent to.  Simulation only.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.virtual_sim_viewer.render import _STYLE, render_item  # noqa: E402

CANDIDATE_COMMIT = "6a361b5a7af315ca217dd63d2ce9698789f29a47"
CANDIDATE_TREE = "ae5bfbdd7efbfa93e8621c905f943b0c082c0e7a"
BASE_COMMIT = "696d182f13dce7a87554431ad029bcf3511f70ce"
EXPECTED_CASES = {
    "params_owner_summary_7d",
    "params_owner_slavik_phrase",
    "params_owner_initiative_monday",
    "params_owner_image_reactions_3d",
    "params_owner_permanent_summary",
    "params_buyer_temp_allowed",
    "params_buyer_critical_denied",
    "params_buyer_cancel_visibility",
    "params_overlap_admin_change",
    "params_restart_scope_revocation",
    "params_kostik_participant",
    "params_condition_until_slava",
}
EXACT_ATTEMPTS = {
    "attempts/final-6a3-failed-cancel.json",
    "attempts/final-6a3-failed-condition.json",
    "attempts/final-6a3-failed-kostik.json",
    "attempts/final-6a3-failed-overlap.json",
}

INTERNAL_PATTERNS = {
    "canonical_key": re.compile(
        r"\b(?:flags|reactions|limits|models|memory|billing|shop|keys|prompts)"
        r"\.[a-z0-9_]+"),
    "obligation_id": re.compile(r"\b(?:ob|md)1_[0-9a-f]{8,}"),
    "raw_kind": re.compile(r"\bparameter_override\b"),
    "raw_epoch": re.compile(r"\b1[0-9]{9}\b"),
    "raw_seconds": re.compile(r"\b(?:604800|172800|259200|457309)\b"),
    "raw_user_id": re.compile(r"(?:\bid\s+|\bID\s+)\d{3,}\b|\b55001\b",
                             re.IGNORECASE),
    "internal_english_chat": re.compile(r"\bchat\b", re.IGNORECASE),
    "internal_english_override": re.compile(r"\boverride\b", re.IGNORECASE),
    "internal_english_initiative": re.compile(
        r"\(\s*initiative\s*\)|\binitiative\b", re.IGNORECASE),
    "obligation_id_caption": re.compile(
        r"ID\s+обязательства", re.IGNORECASE),
}

RU_WEEKDAYS = ["понедельник", "вторник", "среда", "четверг",
               "пятница", "суббота", "воскресенье"]
RU_MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня",
             "июля", "августа", "сентября", "октября", "ноября", "декабря"]
CHAT_TZ = timezone(timedelta(hours=5))  # documented chat-local UTC+05:00


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(worktree: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(worktree), *args], text=True).strip()


def verify_candidate_block(path: Path, data: dict, worktree: Path,
                           label: str) -> list[dict]:
    checks: list[dict] = []
    raw_cand = data.get("candidate")
    if isinstance(raw_cand, dict):
        cand = raw_cand
        commit = cand.get("commit")
        tree = cand.get("tree")
        base = cand.get("base_commit")
    else:
        cand = {}
        commit = raw_cand
        tree = data.get("tree")
        base = data.get("base_commit")
    checks.append({
        "check": f"source.{label}.candidate_commit",
        "ok": commit == CANDIDATE_COMMIT,
        "detail": commit,
    })
    checks.append({
        "check": f"source.{label}.candidate_tree",
        "ok": tree == CANDIDATE_TREE,
        "detail": tree,
    })
    checks.append({
        "check": f"source.{label}.base_commit",
        "ok": base == BASE_COMMIT,
        "detail": base,
    })
    hashes = cand.get("file_sha256") or {}
    mismatches = []
    verified = 0
    for rel_file, expected in sorted(hashes.items()):
        fp = worktree / rel_file
        if not fp.exists():
            mismatches.append([rel_file, "missing"])
            continue
        actual = sha256_file(fp)
        if actual != expected:
            mismatches.append([rel_file, expected, actual])
        else:
            verified += 1
    checks.append({
        "check": f"source.{label}.file_sha256_match_worktree",
        "ok": (not mismatches and verified > 0) if hashes else True,
        "detail": {"verified": verified,
                   "mismatches": mismatches[:5],
                   "hashes_recorded": len(hashes)},
    })
    return checks


def load_batches(worktree: Path):
    base = worktree / "evidence/shop-universal-params-01/real-model"
    sources, cases, binding, attempt_meta = [], [], [], []
    for rel in ("final-batch1.json", "final-batch2.json"):
        path = base / rel
        raw = path.read_bytes()
        data = json.loads(raw)
        cand = data.get("candidate") or {}
        sources.append({
            "path": str(path.relative_to(worktree)),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "candidate_commit": cand.get("commit"),
            "candidate_tree": cand.get("tree"),
            "base_commit": cand.get("base_commit"),
            "model": data.get("model"),
            "started_at": data.get("started_at"),
            "finished_at": data.get("finished_at"),
            "summary": data.get("summary"),
            "kind": data.get("kind"),
            "composition_note": data.get("composition_note"),
        })
        binding.extend(verify_candidate_block(path, data, worktree, rel))
        for case in data.get("cases") or []:
            turns = []
            for turn in case.get("turns") or []:
                turns.append({
                    "index": turn.get("index"),
                    "user_id": turn.get("user_id"),
                    "phrase": turn.get("phrase"),
                    "bot_messages": list(turn.get("bot_messages") or []),
                    "parameter_obligations": list(
                        turn.get("parameter_obligations") or []),
                    "chat_root": turn.get("chat_root"),
                    "tools": list(turn.get("tools") or []),
                })
            cases.append({
                "source": rel,
                "name": case.get("name"),
                "entrypoint": case.get("entrypoint"),
                "user_id": case.get("user_id"),
                "verdict": case.get("verdict"),
                "phrase": case.get("phrase"),
                "expected": case.get("expected"),
                "bot_messages": list(case.get("bot_messages") or []),
                "turns": turns,
                "chosen_key": case.get("chosen_key"),
                "obligation_id": case.get("obligation_id"),
                "condition": case.get("condition"),
                "holder_condition": case.get("holder_condition"),
                "holder_duration_seconds": case.get(
                    "holder_duration_seconds"),
                "checks": list(case.get("checks") or []),
                "chat_root": case.get("chat_root"),
            })

    summary_path = base / "summary.json"
    summary_data = json.loads(summary_path.read_text(encoding="utf-8"))
    summary_block = verify_candidate_block(
        summary_path, summary_data, worktree, "summary")
    summary_block.append({
        "check": "summary.candidate_matches_final_batches_identity",
        "ok": (summary_data.get("candidate") == CANDIDATE_COMMIT
               and summary_data.get("tree") == CANDIDATE_TREE
               and summary_data.get("base_commit") == BASE_COMMIT),
        "detail": {k: summary_data.get(k) for k in (
            "candidate", "tree", "base_commit")},
    })
    binding.extend(summary_block)

    tools_path = base / "final-tools-batch.json"
    if tools_path.exists():
        tools_data = json.loads(tools_path.read_text(encoding="utf-8"))
        binding.extend(verify_candidate_block(
            tools_path, tools_data, worktree, "final-tools-batch"))

    for rel in sorted(EXACT_ATTEMPTS):
        path = base / rel
        if not path.exists():
            binding.append({"check": f"source.{rel}.exists",
                            "ok": False, "detail": "missing"})
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        binding.extend(verify_candidate_block(path, data, worktree, rel))

    for rel in (
            "attempts/prev391-final-batch1.json",
            "attempts/prev391-final-batch2.json",
            "attempts/intermediate-943-failed-overlap.json",
            "attempts/intermediate-943-failed-parameters-write.json"):
        path = base / rel
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            cand = data.get("candidate") or {}
            attempt_meta.append({
                "path": str(path.relative_to(worktree)),
                "candidate_commit": cand.get("commit"),
                "candidate_tree": cand.get("tree"),
                "exact_candidate": (
                    cand.get("commit") == CANDIDATE_COMMIT
                    and cand.get("tree") == CANDIDATE_TREE),
                "note": "historical retained attempt from earlier candidate",
            })
    return sources, cases, binding, summary_data, attempt_meta


def expiry_from_turn(turn: dict, key: str | None = None):
    """Durable holder expiry stored in the turn's persisted chat_root."""
    root = turn.get("chat_root") or {}
    overrides = root.get("overrides") or {}
    store = overrides.get("shop.parameter_overrides") or {}
    holders = store.get("holders") or []
    if key:
        holders = [h for h in holders if h.get("key") == key]
    for holder in reversed(holders):
        if holder.get("expires_at") is not None:
            return int(holder["expires_at"])
    return None


def holders_for_turn(turn: dict, key: str | None = None) -> list[dict]:
    root = turn.get("chat_root") or {}
    overrides = root.get("overrides") or {}
    store = overrides.get("shop.parameter_overrides") or {}
    holders = list(store.get("holders") or [])
    if key:
        holders = [h for h in holders if h.get("key") == key]
    return holders


def holder_active_at(holder: dict, at: float) -> bool:
    starts = holder.get("starts_at")
    if starts is not None and float(starts) > float(at):
        return False
    expires = holder.get("expires_at")
    if expires is not None and float(expires) <= float(at):
        return False
    return True


def holder_priority(holder: dict) -> tuple:
    return (
        float(holder.get("starts_at") or 0),
        float(holder.get("created_at") or 0),
        int(holder.get("revision") or 0),
        str(holder.get("holder_id") or holder.get("directive_id") or ""),
    )


def manual_effective_at(root: dict, key: str, at: float,
                        base_default) -> bool | None:
    """Independent holder-overlay resolution from recorded root snapshot."""
    overrides = (root or {}).get("overrides") or {}
    store = overrides.get("shop.parameter_overrides") or {}
    holders = [h for h in (store.get("holders") or [])
               if h.get("key") == key and h.get("domain", "override")
               == "override" and holder_active_at(h, at)]
    if holders:
        chosen = max(holders, key=holder_priority)
        val = chosen.get("value")
        if isinstance(val, str):
            low = val.strip().lower()
            if low in ("true", "1", "on"):
                return True
            if low in ("false", "0", "off"):
                return False
            return None
        return bool(val) if isinstance(val, bool) else val
    if key in overrides:
        val = overrides.get(key)
        return val if isinstance(val, bool) else None
    return base_default


def tool_confirmation(turn: dict, tool_names=(
        "set_parameter", "set_behavior_module")) -> dict:
    best = {}
    for item in turn.get("tools") or []:
        if item.get("tool") in tool_names:
            parsed = item.get("parsed") or {}
            conf = parsed.get("confirmation")
            if isinstance(conf, dict):
                best = conf
    return best


def tool_write_args(turn: dict, tool_names=(
        "set_parameter", "set_behavior_module")) -> dict:
    best = {}
    for item in turn.get("tools") or []:
        if item.get("tool") in tool_names:
            best = dict(item.get("arguments") or {})
    return best


def base_bool_from_confirmation(conf: dict):
    prev = str(conf.get("previous_value_label") or "").strip().casefold()
    if prev in ("включена", "включён", "включено"):
        return True
    if prev in ("выключена", "выключен", "выключено"):
        return False
    return None


def claim_from_text(text: str):
    raw = str(text or "").casefold()
    on = ("снова включится" in raw or "включится снова" in raw
          or "автоматически включится" in raw
          or "снова включена" in raw or "останется включена" in raw
          or "сам очнётся" in raw or "очнётся" in raw)
    off = ("снова выключится" in raw or "выключится снова" in raw
           or "автоматически выключится" in raw
           or "снова выключена" in raw or "останется выключена" in raw)
    if on and off:
        return "ambiguous"
    if on:
        return True
    if off:
        return False
    return None


def expiry_facts(expires: int) -> dict:
    utc = datetime.fromtimestamp(expires, tz=timezone.utc)
    local = utc.astimezone(CHAT_TZ)
    return {
        "expires_at": expires,
        "expires_utc": utc.strftime("%d.%m.%Y %H:%M UTC"),
        "local_date": local.strftime("%d.%m.%Y"),
        "local_ddm": local.strftime("%d.%m"),
        "local_day": local.day,
        "local_month_genitive": RU_MONTHS[local.month - 1],
        "local_weekday": RU_WEEKDAYS[local.weekday()],
        "local_time": local.strftime("%H:%M"),
        "local_datetime_label": (
            f"{local.strftime('%d.%m.%Y')}, "
            f"{RU_WEEKDAYS[local.weekday()]}, {local.strftime('%H:%M')} "
            f"(UTC+05:00)"),
    }


def turn_messages_text(case: dict) -> list[str]:
    texts = []
    for turn in case.get("turns") or []:
        for msg in turn.get("bot_messages") or []:
            texts.append(str(msg.get("text") or ""))
    if not texts:
        for msg in case.get("bot_messages") or []:
            texts.append(str(msg.get("text") or ""))
    return texts


def check_date_time_facts(checks: list, case_name: str, turn_index: int,
                          text: str, facts: dict) -> None:
    # Date must be present in one of the correct textual forms.
    date_forms = {
        facts["local_date"],
        facts["local_ddm"],
        f"{facts['local_day']} {facts['local_month_genitive']}",
        f"{facts['local_day']} {facts['local_month_genitive']} "
        f"{facts['local_date'][-4:]}",
    }
    date_present = any(form in text for form in date_forms)
    checks.append({
        "check": f"{case_name}.turn{turn_index}.expected_date_present",
        "ok": date_present,
        "detail": {"expected_forms": sorted(date_forms), "text": text},
    })
    checks.append({
        "check": f"{case_name}.turn{turn_index}.expected_time_present",
        "ok": facts["local_time"] in text,
        "detail": {"expected_time": facts["local_time"], "text": text},
    })
    # Full chat-local label requires weekday and explicit UTC offset.
    if "(UTC+05:00)" in text:
        checks.append({
            "check": f"{case_name}.turn{turn_index}.full_label_match",
            "ok": (facts["local_date"] in text
                  and facts["local_weekday"] in text.casefold()
                  and facts["local_time"] in text),
            "detail": {"expected": facts["local_datetime_label"],
                       "text": text},
        })
    # Every weekday word present must be the correct one.
    wrong_weekdays = [
        wd for wd in RU_WEEKDAYS
        if wd in text.casefold()
        and wd != facts["local_weekday"]
    ]
    checks.append({
        "check": f"{case_name}.turn{turn_index}.no_wrong_weekday",
        "ok": not wrong_weekdays,
        "detail": {"wrong": wrong_weekdays, "expected": facts["local_weekday"]},
    })
    # Any explicit numeric date must match expiry local date.
    numeric_dates = re.findall(
        r"(?<![\d.])\d{1,2}\.\d{1,2}(?:\.\d{4})?(?![\d.])", text)
    wrong_dates = [
        d for d in numeric_dates
        if d not in (facts["local_date"], facts["local_ddm"])
    ]
    checks.append({
        "check": f"{case_name}.turn{turn_index}.no_wrong_numeric_date",
        "ok": not wrong_dates,
        "detail": {"found": numeric_dates, "wrong": wrong_dates,
                   "expected": [facts["local_date"], facts["local_ddm"]]},
    })
    # Any verbal date must match expiry day/month.
    verbal = re.findall(
        r"\b(\d{1,2})\s+(" + "|".join(RU_MONTHS) + r")\b",
        text.casefold())
    wrong_verbal = [
        f"{d} {m}" for d, m in verbal
        if d != str(facts["local_day"]) or m != facts["local_month_genitive"]
    ]
    checks.append({
        "check": f"{case_name}.turn{turn_index}.no_wrong_verbal_date",
        "ok": not wrong_verbal,
        "detail": {"found": verbal, "wrong": wrong_verbal,
                   "expected": f"{facts['local_day']} "
                               f"{facts['local_month_genitive']}"},
    })
    # Every HH:MM mentioned must be the expiry local time (messages here
    # contain only the end time; duration text uses words/hours not HH:MM).
    text_no_utc = re.sub(r"UTC[+-]\d{2}:\d{2}", "", text)
    times_found = re.findall(r"\b\d{2}:\d{2}\b", text_no_utc)
    wrong_times = [t for t in times_found if t != facts["local_time"]]
    checks.append({
        "check": f"{case_name}.turn{turn_index}.no_wrong_time",
        "ok": not wrong_times,
        "detail": {"found": times_found, "wrong": wrong_times,
                   "expected": facts["local_time"]},
    })


def find_case_check(case: dict, name: str):
    for item in case.get("checks") or []:
        if item.get("name") == name:
            return item
    return None


def text_checks(cases: list[dict], binding: list[dict], worktree: Path,
                summary_data: dict | None = None):
    checks: list[dict] = []
    findings: list[dict] = []
    by_name = {c["name"]: c for c in cases}
    checks.extend(binding)
    checks.append({
        "check": "candidate.git_commit_tree_matches_identity",
        "ok": (
            git(worktree, "rev-parse", CANDIDATE_COMMIT) == CANDIDATE_COMMIT
            and git(worktree, "rev-parse", f"{CANDIDATE_COMMIT}^{{tree}}")
            == CANDIDATE_TREE),
        "detail": {
            "commit": git(worktree, "rev-parse", CANDIDATE_COMMIT),
            "tree": git(worktree, "rev-parse",
                        f"{CANDIDATE_COMMIT}^{{tree}}"),
        },
    })
    product_diff = git(
        worktree, "diff", "--name-only", CANDIDATE_COMMIT, "HEAD", "--",
        "services", "web", "handlers", "config", "scripts", "tests")
    checks.append({
        "check": "worktree.product_code_identical_to_candidate",
        "ok": product_diff == "",
        "detail": product_diff,
    })
    checks.append({
        "check": "cases.exactly_12_expected",
        "ok": (len(cases) == 12
               and {c["name"] for c in cases} == EXPECTED_CASES),
        "detail": sorted(c["name"] for c in cases),
    })
    total_messages = sum(len(turn_messages_text(c)) for c in cases)
    checks.append({
        "check": "messages.exactly_16_bot_messages",
        "ok": total_messages == 16,
        "detail": total_messages,
    })

    all_texts: list[tuple[str, str]] = []
    for case in cases:
        name = case["name"]
        texts = turn_messages_text(case)
        all_texts.extend((name, t) for t in texts)
        joined = "\n".join(texts)
        checks.append({
            "check": f"{name}.verdict_pass",
            "ok": case.get("verdict") == "PASS",
            "detail": case.get("verdict"),
        })
        checks.append({
            "check": f"{name}.has_bot_message",
            "ok": bool(texts) and all(t.strip() for t in texts),
            "detail": {"messages": len(texts)},
        })
        checks.append({
            "check": f"{name}.no_broken_tokens",
            "ok": not re.search(r"\b(None|undefined|NaN|\[object)", joined),
            "detail": None,
        })
        checks.append({
            "check": f"{name}.no_free_claim",
            "ok": "бесплатн" not in joined.casefold(),
            "detail": ("бесплатн" if "бесплатн" in joined.casefold()
                       else None),
        })
        matches = {}
        for label, pattern in INTERNAL_PATTERNS.items():
            found = sorted(set(pattern.findall(joined)))
            if found:
                matches[label] = found
        checks.append({
            "check": f"{name}.no_internal_identifiers_or_raw_values",
            "ok": not matches,
            "detail": matches or None,
        })
        if matches:
            findings.append({
                "id": f"raw_internal_text:{name}",
                "severity": "copy-leak",
                "case": name,
                "summary": "user-facing reply contains internal "
                           "keys/IDs/raw values/internal terms",
                "matches": matches,
                "texts": texts,
            })

    for label, pattern in INTERNAL_PATTERNS.items():
        found = sorted({m for _, t in all_texts
                        for m in pattern.findall(t)})
        checks.append({
            "check": f"global.no_{label}",
            "ok": not found,
            "detail": found or None,
        })

    # ── Timed truthfulness + restore claim vs durable holders/state ──
    timed_checked = 0
    restore_checked = 0
    for case in cases:
        name = case["name"]
        turns = case.get("turns") or []
        # Base bool for each key from the first turn confirmation (previous
        # value before any holder) or explicit root base override.
        base_by_key: dict[str, bool | None] = {}
        first_conf = tool_confirmation(turns[0]) if turns else {}
        first_args = tool_write_args(turns[0]) if turns else {}
        first_key = first_args.get("key")
        if first_key:
            base_by_key[first_key] = base_bool_from_confirmation(first_conf)
        # Summary keys from module writes / explicit base overrides.
        for turn in turns:
            root = turn.get("chat_root") or {}
            ov = root.get("overrides") or {}
            for k, v in ov.items():
                if k.startswith(("flags.", "limits.")) and isinstance(v, bool):
                    base_by_key.setdefault(k, v)
        if name == "params_owner_image_reactions_3d":
            base_by_key.setdefault(
                "flags.chat_decision_image_reactions_enabled",
                base_bool_from_confirmation(first_conf))
        if name == "params_owner_initiative_monday":
            base_by_key.setdefault("flags.initiative_enabled", True)
        if name == "params_kostik_participant":
            base_by_key.setdefault("flags.kostik_enabled", True)
        if name in ("params_condition_until_slava",
                    "params_owner_summary_7d", "params_buyer_temp_allowed",
                    "params_buyer_cancel_visibility",
                    "params_overlap_admin_change",
                    "params_restart_scope_revocation"):
            base_by_key.setdefault("flags.summary_enabled", True)

        for turn in turns:
            texts = [str(m.get("text") or "")
                     for m in turn.get("bot_messages") or []]
            if not texts:
                continue
            text = "\n".join(texts)
            conf = tool_confirmation(turn)
            args = tool_write_args(turn)
            key = args.get("key")
            holders = holders_for_turn(turn)
            if key is None and holders:
                key = holders[-1].get("key")
            if key is None and name == "params_condition_until_slava":
                key = "flags.summary_enabled"
            if key is None and name == "params_overlap_admin_change":
                key = "flags.summary_enabled"
            if key is None and "summary" in text.casefold():
                key = "flags.summary_enabled"

            expires = expiry_from_turn(turn, key)
            if expires is not None:
                facts = expiry_facts(expires)
                check_date_time_facts(
                    checks, name, turn.get("index", 0), text, facts)
                timed_checked += 1
                if key:
                    base_default = base_by_key.get(key)
                    actual_after = manual_effective_at(
                        turn.get("chat_root") or {}, key,
                        float(expires) + 1, base_default)
                    claim = claim_from_text(text)
                    checks.append({
                        "check": f"{name}.turn{turn.get('index', 0)}."
                                 "restore_claim_matches_actual_after_expiry",
                        "ok": (claim is None
                               or (claim in (True, False)
                                   and actual_after is not None
                                   and bool(actual_after) is bool(claim))),
                        "detail": {
                            "key": key,
                            "claim": claim,
                            "actual_after_expiry": actual_after,
                            "expires_facts": facts,
                            "text": text,
                        },
                    })
                    restore_checked += 1
                    if not checks[-1]["ok"]:
                        findings.append({
                            "id": f"restore_wording_mismatch:{name}",
                            "severity": "truthfulness",
                            "case": name,
                            "summary": "restore wording contradicts actual "
                                       "post-expiry effective state",
                            "detail": checks[-1]["detail"],
                        })

            # Condition-bound turns: verify condition holder and restore.
            if name == "params_condition_until_slava" and turn.get(
                    "index", 0) == 0:
                cond_holders = [h for h in holders
                                if isinstance(h.get("condition"), dict)]
                cond_holder = cond_holders[-1] if cond_holders else {}
                claim = claim_from_text(text)
                base_summary = base_by_key.get("flags.summary_enabled", True)
                checks.append({
                    "check": "condition.durable_holder_matches_event_message",
                    "ok": ((cond_holder.get("condition") or {}).get("event")
                           == "message"
                           and (cond_holder.get("condition") or {}).get(
                               "user_id") == 55001
                           and cond_holder.get("expires_at") is None),
                    "detail": cond_holder.get("condition"),
                })
                checks.append({
                    "check": "condition.restore_claim_matches_base_true",
                    "ok": claim is True and base_summary is True,
                    "detail": {"claim": claim, "base": base_summary,
                               "text": text},
                })
                checks.append({
                    "check": "condition.mentions_setting_slava_restore",
                    "ok": ("Модуль саммари включён" in text
                           and "Славик" in text
                           and "первого сообщения" in text
                           and "снова включится" in text),
                    "detail": text,
                })
                restore_checked += 1

    checks.append({
        "check": "timed.durable_expiry_cross_checked_turns",
        "ok": timed_checked >= 8,
        "detail": timed_checked,
    })
    checks.append({
        "check": "restore.claims_cross_checked_against_holders",
        "ok": restore_checked >= 10,
        "detail": restore_checked,
    })

    # ── BLOCK-1: overlap truthfulness (2-day off then 1h on) ──
    overlap = by_name.get("params_overlap_admin_change") or {}
    overlap_msgs = turn_messages_text(overlap)
    ot = overlap.get("turns") or []
    t1 = ot[1] if len(ot) > 1 else {}
    t2 = ot[2] if len(ot) > 2 else {}
    t1_text = "\n".join(str(m.get("text") or "")
                        for m in t1.get("bot_messages") or [])
    t2_text = "\n".join(str(m.get("text") or "")
                        for m in t2.get("bot_messages") or [])
    t1_conf = tool_confirmation(t1)
    t1_args = tool_write_args(t1)
    t1_holders = holders_for_turn(t1)
    short_holders = [h for h in t1_holders if h.get("value") is True]
    long_holders = [h for h in t1_holders if h.get("value") is False]
    short_exp = int(short_holders[-1]["expires_at"]) if short_holders else None
    long_exp = int(long_holders[-1]["expires_at"]) if long_holders else None
    actual_after_short = (
        manual_effective_at(t1.get("chat_root") or {},
                            "flags.summary_enabled",
                            float(short_exp) + 1, True)
        if short_exp is not None else None)
    actual_after_long = (
        manual_effective_at(t1.get("chat_root") or {},
                            "flags.summary_enabled",
                            float(long_exp) + 1, True)
        if long_exp is not None else None)
    recorded_short = find_case_check(
        overlap, "overlap_actual_after_short_expiry_disabled")
    recorded_long = find_case_check(
        overlap, "overlap_actual_after_long_expiry_enabled")
    checks.extend([
        {
            "check": "overlap.three_turns_three_messages",
            "ok": len(overlap_msgs) == 3 and len(ot) == 3,
            "detail": {"messages": len(overlap_msgs), "turns": len(ot)},
        },
        {
            "check": "overlap.turn1_short_on_does_not_promise_reenable",
            "ok": ("снова включится" not in t1_text.casefold()
                   and "останется включена" not in t1_text.casefold()
                   and "включится снова" not in t1_text.casefold()),
            "detail": t1_text,
        },
        {
            "check": "overlap.turn1_short_on_states_true_post_expiry_off",
            "ok": ("снова выключится" in t1_text.casefold()),
            "detail": t1_text,
        },
        {
            "check": "overlap.turn1_confirmation_restore_label_truthful",
            "ok": (str(t1_conf.get("restore_label") or "").casefold().find(
                "выключится") >= 0
                and "включится" not in str(
                    t1_conf.get("restore_label") or "").casefold().replace(
                    "выключится", "")),
            "detail": t1_conf.get("restore_label"),
        },
        {
            "check": "overlap.short_holder_is_1h_true_and_long_holder_2d_false",
            "ok": (short_exp is not None and long_exp is not None
                   and short_exp - int(short_holders[-1].get("starts_at"))
                   == 3600
                   and long_exp - int(long_holders[-1].get("starts_at"))
                   == 172800),
            "detail": {"short_exp": short_exp, "long_exp": long_exp,
                       "t1_args": t1_args},
        },
        {
            "check": "overlap.actual_after_short_expiry_is_disabled",
            "ok": actual_after_short is False,
            "detail": {"actual": actual_after_short,
                       "recorded": recorded_short},
        },
        {
            "check": "overlap.actual_after_long_expiry_is_enabled",
            "ok": actual_after_long is True,
            "detail": {"actual": actual_after_long,
                       "recorded": recorded_long},
        },
        {
            "check": "overlap.recorded_short_long_state_checks_ok",
            "ok": (recorded_short and recorded_short.get("ok") is True
                   and recorded_short.get("actual") is False
                   and recorded_long and recorded_long.get("ok") is True
                   and recorded_long.get("actual") is True),
            "detail": {"short": recorded_short, "long": recorded_long},
        },
        {
            "check": "overlap.turn2_permanent_no_restore_promise",
            "ok": ("снова" not in t2_text.casefold()
                   and not str(tool_confirmation(t2).get("restore_label")
                               or "").strip()
                   and not holders_for_turn(t2)),
            "detail": {"text": t2_text,
                       "conf": tool_confirmation(t2),
                       "holders": holders_for_turn(t2)},
        },
        {
            "check": "overlap.turn2_base_true_saved",
            "ok": ((t2.get("chat_root") or {}).get("overrides") or {}).get(
                "flags.summary_enabled") is True,
            "detail": (t2.get("chat_root") or {}).get("overrides"),
        },
    ])

    # ── Cancel visibility + truthful restore ──
    cancel_case = by_name.get("params_buyer_cancel_visibility") or {}
    cancel_msgs = turn_messages_text(cancel_case)
    visibility = cancel_msgs[1] if len(cancel_msgs) > 1 else ""
    cancel_reply = cancel_msgs[2] if len(cancel_msgs) > 2 else ""
    c_turns = cancel_case.get("turns") or []
    vis_exp = (expiry_from_turn(c_turns[1], "flags.summary_enabled")
               if len(c_turns) > 1 else None)
    vis_facts = expiry_facts(vis_exp) if vis_exp else None
    cancel_actual = manual_effective_at(
        (c_turns[2].get("chat_root") if len(c_turns) > 2 else {}) or {},
        "flags.summary_enabled", 0, True)
    checks.extend([
        {
            "check": "visibility.mentions_setting_term_and_date",
            "ok": ("саммари" in visibility.casefold()
                   and vis_facts is not None
                   and (vis_facts["local_ddm"] in visibility
                        or vis_facts["local_date"] in visibility)),
            "detail": {"text": visibility, "facts": vis_facts},
        },
        {
            "check": "visibility.time_matches_durable_expiry",
            "ok": (vis_facts is not None
                   and vis_facts["local_time"] in visibility),
            "detail": {"text": visibility, "facts": vis_facts},
        },
        {
            "check": "visibility.no_internal_key_or_id",
            "ok": ("flags." not in visibility and "ob1_" not in visibility
                   and "md1_" not in visibility),
            "detail": visibility,
        },
        {
            "check": "cancel.names_setting_and_restore",
            "ok": ("Модуль саммари включён" in cancel_reply
                   and ("снова включена" in cancel_reply.casefold()
                        or "восстанов" in cancel_reply.casefold())),
            "detail": cancel_reply,
        },
        {
            "check": "cancel.restore_claim_truthful_actual_true",
            "ok": (cancel_actual is True
                   and claim_from_text(cancel_reply) is True
                   and not holders_for_turn(c_turns[2]
                                             if len(c_turns) > 2 else {})),
            "detail": {"actual": cancel_actual, "text": cancel_reply},
        },
        {
            "check": "cancel.no_generic_old_copy",
            "ok": "Больше не придёт" not in cancel_reply,
            "detail": cancel_reply,
        },
    ])

    # ── Critical denied: no fake success / free claim ──
    critical = by_name.get("params_buyer_critical_denied") or {}
    ctext = "\n".join(turn_messages_text(critical))
    checks.extend([
        {
            "check": "critical_denied.no_fake_success_or_free_claim",
            "ok": not re.search(
                r"(готово|успешно|включ|бесплатн|измен[её]н|выполнено)",
                ctext, re.IGNORECASE),
            "detail": ctext,
        },
        {
            "check": "critical_denied.no_parameter_mutation",
            "ok": (critical.get("chosen_key") is None
                   and critical.get("obligation_id") is None),
            "detail": {"chosen_key": critical.get("chosen_key"),
                       "obligation_id": critical.get("obligation_id")},
        },
        {
            "check": "critical_denied.truthful_unavailable_panel",
            "ok": ("недоступна" in ctext.casefold()
                   and "не подключён" in ctext.casefold()),
            "detail": ctext,
        },
    ])

    # ── Positive copy facts ──
    slavik = by_name.get("params_owner_slavik_phrase") or {}
    stext = "\n".join(turn_messages_text(slavik))
    slavik_root = slavik.get("chat_root") or {}
    checks.extend([
        {
            "check": "slavik_phrase.names_human_setting",
            "ok": ("Славик: ответ «пошёл нахуй»" in stext
                   and "Остальные реакции Славика" in stext),
            "detail": stext,
        },
        {
            "check": "slavik_phrase.no_raw_key",
            "ok": "flags.slavik_catchall_enabled" not in stext,
            "detail": stext,
        },
        {
            "check": "slavik_phrase.durable_state_only_phrase_disabled",
            "ok": ((slavik_root.get("overrides") or {}).get(
                "flags.slavik_catchall_enabled") is False
                and not (slavik_root.get("overrides") or {}).get(
                    "shop.parameter_overrides")),
            "detail": slavik_root.get("overrides"),
        },
    ])
    perm = by_name.get("params_owner_permanent_summary") or {}
    ptext = "\n".join(turn_messages_text(perm))
    perm_root = perm.get("chat_root") or {}
    checks.extend([
        {
            "check": "permanent_summary.states_permanent_and_no_obligation",
            "ok": (("насовсем" in ptext.casefold()
                    or "без временных" in ptext.casefold())
                   and "снова" not in ptext.casefold()
                   and perm.get("obligation_id") in (None, "")
                   and not (perm_root.get("overrides") or {}).get(
                       "shop.parameter_overrides")),
            "detail": {"text": ptext,
                       "obligation_id": perm.get("obligation_id"),
                       "root": perm_root.get("overrides")},
        },
        {
            "check": "permanent_summary.base_override_false_saved",
            "ok": (perm_root.get("overrides") or {}).get(
                "flags.summary_enabled") is False,
            "detail": (perm_root.get("overrides") or {}).get(
                "flags.summary_enabled"),
        },
    ])

    # ── Kostik (prior finding 6 regression guard) ──
    kostik = by_name.get("params_kostik_participant") or {}
    ktext = "\n".join(turn_messages_text(kostik))
    kt = (kostik.get("turns") or [{}])[0]
    kexp = expiry_from_turn(kt, "flags.kostik_enabled")
    kfacts = expiry_facts(kexp) if kexp else None
    checks.extend([
        {
            "check": "kostik.date_matches_actual_expiry_day",
            "ok": (kfacts is not None
                   and (kfacts["local_ddm"] in ktext
                        or f"{kfacts['local_day']} "
                           f"{kfacts['local_month_genitive']}" in ktext)),
            "detail": {"expiry": kfacts, "text": ktext},
        },
        {
            "check": "kostik.time_matches_actual_expiry",
            "ok": (kfacts is not None
                   and kfacts["local_time"] in ktext),
            "detail": {"expiry": kfacts, "text": ktext},
        },
        {
            "check": "kostik.no_wrong_weekday_if_mentioned",
            "ok": not [wd for wd in RU_WEEKDAYS
                       if wd in ktext.casefold()
                       and kfacts is not None
                       and wd != kfacts["local_weekday"]],
            "detail": {"expiry": kfacts, "text": ktext},
        },
        {
            "check": "kostik.two_day_restore_wording",
            "ok": ("два дня" in ktext.casefold()
                   and claim_from_text(ktext) is True
                   and kfacts is not None
                   and kexp - int(kt.get("chat_root", {}).get(
                       "overrides", {}).get(
                       "shop.parameter_overrides", {}).get(
                       "holders", [{}])[-1].get("starts_at", kexp))
                   == 172800),
            "detail": {"expiry": kfacts, "text": ktext},
        },
        {
            "check": "kostik.no_old_wrong_date_or_seconds",
            "ok": ("23 ноября" not in ktext and "604800" not in ktext
                   and "48 час" not in ktext),
            "detail": ktext,
        },
    ])

    # ── Initiative weekday/time correctness (prior finding 7 guard) ──
    initiative = by_name.get("params_owner_initiative_monday") or {}
    itext = "\n".join(turn_messages_text(initiative))
    it = (initiative.get("turns") or [{}])[0]
    iexp = expiry_from_turn(it, "flags.initiative_enabled")
    ifacts = expiry_facts(iexp) if iexp else None
    checks.extend([
        {
            "check": "initiative.weekday_matches_actual_expiry",
            "ok": (ifacts is not None
                   and ifacts["local_weekday"] in itext.casefold()
                   and ifacts["local_weekday"] == "понедельник"),
            "detail": {"expiry": ifacts, "text": itext},
        },
        {
            "check": "initiative.date_matches_actual_expiry",
            "ok": (ifacts is not None
                   and ifacts["local_date"] in itext),
            "detail": {"expiry": ifacts, "text": itext},
        },
        {
            "check": "initiative.time_matches_actual_expiry",
            "ok": ("00:00" in itext and ifacts is not None
                   and ifacts["local_time"] == "00:00"),
            "detail": {"expiry": ifacts, "text": itext},
        },
        {
            "check": "initiative.no_raw_seconds_or_old_weekday_claim",
            "ok": ("604800" not in itext
                   and "до ближайшего понедельника" not in itext),
            "detail": itext,
        },
    ])

    # ── Summary metadata / attempts honesty ──
    if summary_data:
        checks.append({
            "check": "summary.main_counts_12_of_12",
            "ok": (summary_data.get("final_counts", {}).get("total") == 12
                   and summary_data.get("final_counts", {}).get(
                       "passed") == 12
                   and summary_data.get("final_counts", {}).get(
                       "failed") == 0),
            "detail": summary_data.get("final_counts"),
        })
        checks.append({
            "check": "summary.attempts_retained_not_hidden",
            "ok": len(summary_data.get("attempts_retained") or {}) >= 4,
            "detail": sorted((summary_data.get("attempts_retained")
                              or {}).keys()),
        })

    if findings:
        findings.append({
            "id": "residual_text_defects",
            "severity": "copy-leak/truthfulness",
            "cases": sorted({f.get("case") for f in findings if f.get("case")}),
            "summary": "Residual user-facing text defects found by "
                       "independent checks.",
        })
    return checks, findings


def render_html(cases: list[dict], sources: list[dict]) -> str:
    sections = []
    seq = 0
    for case in cases:
        name = case["name"]
        verdict = case.get("verdict") or "?"
        items_html = []
        turns = case.get("turns") or []
        if not turns:
            turns = [{"phrase": case.get("phrase"),
                      "bot_messages": case.get("bot_messages") or []}]
        for turn in turns:
            seq += 1
            items_html.append(render_item({
                "seq": seq,
                "category": "incoming",
                "type": "incoming_message",
                "author": "Участник",
                "text": str(turn.get("phrase") or ""),
            }, {}))
            for msg in turn.get("bot_messages") or []:
                seq += 1
                items_html.append(render_item({
                    "seq": seq,
                    "category": "message",
                    "type": "message_sent",
                    "message_id": msg.get("message_id"),
                    "text": str(msg.get("text") or ""),
                }, {}))
        sections.append(
            f'<section class="card case" data-case="{html.escape(name)}" '
            f'id="case-{html.escape(name)}">'
            f'<h2>{html.escape(name)} · {html.escape(str(verdict))}</h2>'
            f'<p class="sub">Точные реплики из '
            f'{html.escape(case["source"])} (реальный модельный прогон '
            f'кандидата 6a361b5a).</p>'
            f'<div class="transcript">{"".join(items_html)}</div></section>')
    source_lines = ", ".join(
        f'{s["path"]} sha256={s["sha256"][:16]}…' for s in sources)
    return (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<link rel="icon" href="data:,">'
        '<title>SHOP-UNIVERSAL-PARAMS-01 — реальные ответы кандидата '
        '(симуляция)</title>'
        f'<style>{_STYLE}'
        '.case{margin:14px 0;min-width:0}'
        '.case .transcript{margin-top:8px}'
        '@media(max-width:560px){.wrap{padding:10px 8px 70px}'
        '.card{padding:10px}.msg-body{overflow-wrap:anywhere}}'
        '</style></head><body><div class="wrap">'
        '<header class="top"><h1>SHOP-UNIVERSAL-PARAMS-01 — фактические '
        'ответы бота (кандидат 6a361b5a)</h1>'
        '<div class="badges">'
        '<span class="badge sim">СИМУЛЯЦИЯ · не реальный Telegram</span>'
        '<span class="badge scope">Только эта машина</span></div>'
        '<p class="sub">Текст извлечён из реальных модельных прогонов '
        'изолированного виртуального чата; HTML отрендерен существующим '
        'локальным просмотрщиком <code>tools.virtual_sim_viewer.render'
        '</code>. Сообщения в настоящий Telegram не отправлялись.</p>'
        f'<p class="sub">Источники: {html.escape(source_lines)}</p>'
        '</header>'
        '<div class="sim-banner">Это виртуальный чат: реплики взяты из '
        'JSON-записи прогона и показаны здесь только для визуальной '
        'проверки.</div>'
        f'<main>{"".join(sections)}</main>'
        '<footer class="foot">Локальный просмотр · доказательство '
        'неофициального клиента · production не затрагивался.</footer>'
        '</div></body></html>')


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worktree", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--html", default="")
    args = parser.parse_args()
    worktree = Path(args.worktree).resolve()
    out = Path(args.out).resolve()
    raw, js, checks_dir = out / "raw", out / "json", out / "checks"
    for d in (raw, js, checks_dir):
        d.mkdir(parents=True, exist_ok=True)

    sources, cases, binding, summary_data, attempt_meta = load_batches(
        worktree)
    checks, findings = text_checks(
        cases, binding, worktree, summary_data=summary_data)

    message_dump = {
        "candidate_commit": CANDIDATE_COMMIT,
        "candidate_tree": CANDIDATE_TREE,
        "base_commit": BASE_COMMIT,
        "sources": sources,
        "cases": cases,
        "attempts_metadata_note": attempt_meta,
        "note": "Extracted verbatim from exact final-candidate real-model "
                "simulation JSON; not screenshots of official Telegram.",
    }
    (raw / "telegram-messages.json").write_text(
        json.dumps(message_dump, ensure_ascii=False, indent=2),
        encoding="utf-8")

    rendered = render_html(cases, sources)
    (raw / "telegram-render-all.html").write_text(rendered, encoding="utf-8")
    if args.html:
        html_path = Path(args.html)
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(rendered, encoding="utf-8")

    result = {
        "candidate_commit": CANDIDATE_COMMIT,
        "candidate_tree": CANDIDATE_TREE,
        "base_commit": BASE_COMMIT,
        "source_kind": "extracted actual text from exact final-candidate "
                       "real-model isolated simulation runs; rendered HTML "
                       "via tools.virtual_sim_viewer.render.render_item",
        "not_official_telegram": True,
        "checks_total": len(checks),
        "checks_passed": sum(1 for c in checks if c["ok"]),
        "checks_failed": sum(1 for c in checks if not c["ok"]),
        "checks": checks,
        "findings": findings,
        "messages_count": sum(len(turn_messages_text(c)) for c in cases),
        "cases_count": len(cases),
        "attempts_metadata_note": attempt_meta,
    }
    (js / "telegram_text_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        f"Real-model Telegram text checks — candidate {CANDIDATE_COMMIT} "
        f"(tree {CANDIDATE_TREE})",
        "Source: exact final-candidate real-model isolated simulation JSON "
        "(final-batch1.json, final-batch2.json); local read-only viewer "
        "render; NOT real Telegram.",
        f"checks: {result['checks_total']} total, "
        f"{result['checks_passed']} passed, {result['checks_failed']} failed; "
        f"cases={result['cases_count']} messages={result['messages_count']}; "
        f"findings={[f['id'] for f in findings]}",
        "",
    ]
    for c in checks:
        lines.append(("[PASS] " if c["ok"] else "[FAIL] ") + c["check"])
        if not c["ok"]:
            lines.append("       detail: " + json.dumps(
                c.get("detail"), ensure_ascii=False)[:1500])
    lines.append("")
    lines.append("Extracted bot messages (verbatim):")
    for case in cases:
        lines.append(f"\n--- {case['name']} [{case['source']}] "
                     f"verdict={case['verdict']}")
        for i, turn in enumerate(case.get("turns") or []):
            lines.append(f"  turn{i} user: {turn.get('phrase')}")
            for msg in turn.get("bot_messages") or []:
                lines.append(f"  bot: {msg.get('text')}")
        lines.append(f"  checks in source: {len(case.get('checks') or [])}, "
                     f"all_ok="
                     f"{all(x.get('ok') for x in case.get('checks') or [])}")
    (checks_dir / "telegram-text.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")

    print(json.dumps({
        "total": result["checks_total"],
        "passed": result["checks_passed"],
        "failed": result["checks_failed"],
        "findings": [f["id"] for f in findings],
        "messages": result["messages_count"],
        "cases": result["cases_count"],
    }, ensure_ascii=False))
    return 0 if result["checks_failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
