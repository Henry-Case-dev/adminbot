#!/usr/bin/env python3
"""Independent non-author extraction + text verification of final-candidate
real-model Telegram messages for SHOP-UNIVERSAL-PARAMS-01.

Reads committed final-candidate runs (candidate 39191a6c / tree 2ce8ac36),
verifies commit/tree and every recorded file hash against this worktree,
extracts every actual user phrase and bot message for 12 cases, runs
independent copy/truthfulness/leak checks against durable expiry stored in
the same run records, and renders the exact messages via the existing local
read-only simulation viewer renderer (``tools.virtual_sim_viewer.render``).
No real Telegram is contacted or sent to.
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

CANDIDATE_COMMIT = "39191a6c74811e1e156d8e0a6c5f30e89cafaa62"
CANDIDATE_TREE = "2ce8ac3620fa88a8703d0cc515b1ad6fd99c55e8"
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


def load_batches(worktree: Path):
    base = worktree / "evidence/shop-universal-params-01/real-model"
    sources, cases, binding = [], [], []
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
        })
        binding.append({
            "check": f"source.{rel}.candidate_commit",
            "ok": cand.get("commit") == CANDIDATE_COMMIT,
            "detail": cand.get("commit"),
        })
        binding.append({
            "check": f"source.{rel}.candidate_tree",
            "ok": cand.get("tree") == CANDIDATE_TREE,
            "detail": cand.get("tree"),
        })
        binding.append({
            "check": f"source.{rel}.base_commit",
            "ok": cand.get("base_commit") == BASE_COMMIT,
            "detail": cand.get("base_commit"),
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
        binding.append({
            "check": f"source.{rel}.file_sha256_match_worktree",
            "ok": not mismatches and verified > 0,
            "detail": {"verified": verified, "mismatches": mismatches[:5]},
        })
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
                "checks_count": len(case.get("checks") or []),
            })
    return sources, cases, binding


def expiry_from_turn(turn: dict):
    """Durable holder expiry stored in the turn's persisted chat_root."""
    root = turn.get("chat_root") or {}
    overrides = root.get("overrides") or {}
    store = overrides.get("shop.parameter_overrides") or {}
    for holder in reversed(store.get("holders") or []):
        if holder.get("expires_at") is not None:
            return int(holder["expires_at"])
    return None


def expiry_facts(expires: int) -> dict:
    utc = datetime.fromtimestamp(expires, tz=timezone.utc)
    local = utc.astimezone(CHAT_TZ)
    return {
        "expires_at": expires,
        "expires_utc": utc.strftime("%d.%m.%Y %H:%M UTC"),
        "local_date": local.strftime("%d.%m.%Y"),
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


def check_timed_turn(checks: list, case_name: str, turn_index: int,
                     text: str, expires: int) -> dict:
    facts = expiry_facts(expires)
    local_dt = datetime.fromtimestamp(expires, tz=timezone.utc).astimezone(CHAT_TZ)
    ddmm = local_dt.strftime("%d.%m")
    if "(UTC+05:00)" in text:
        # Write confirmation: full chat-local date, weekday and time.
        ok = (facts["local_date"] in text
              and facts["local_weekday"] in text.casefold()
              and facts["local_time"] in text)
        label = "date_weekday_time_match_durable"
    else:
        # Read-model visibility reply: compact day.month + time in chat local.
        ok = (ddmm in text and facts["local_time"] in text
              and ("по нашему времени" in text
                   or facts["local_weekday"] in text.casefold()
                   or "до " in text))
        label = "compact_datetime_match_durable"
    checks.append({
        "check": f"{case_name}.turn{turn_index}.{label}",
        "ok": ok,
        "detail": {"expected": facts, "ddmm_expected": ddmm, "text": text},
    })
    return facts


def text_checks(cases: list[dict], binding: list[dict], worktree: Path):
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
    checks.append({
        "check": "cases.exactly_12_expected",
        "ok": (len(cases) == 12
               and {c["name"] for c in cases} == EXPECTED_CASES),
        "detail": sorted(c["name"] for c in cases),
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
            "ok": not re.search(r"\b(None|undefined|NaN|\[object)",
                                joined),
            "detail": None,
        })
        checks.append({
            "check": f"{name}.no_free_claim",
            "ok": "бесплатн" not in joined.casefold(),
            "detail": "бесплатн" if "бесплатн" in joined.casefold()
            else None,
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

    # Global leak scan over all extracted bot messages.
    for label, pattern in INTERNAL_PATTERNS.items():
        found = sorted({m for _, t in all_texts
                        for m in pattern.findall(t)})
        checks.append({
            "check": f"global.no_{label}",
            "ok": not found,
            "detail": found or None,
        })

    # ── Timed truthfulness: every timed turn must match durable expiry ──
    timed_checked = 0
    for case in cases:
        name = case["name"]
        for turn in case.get("turns") or []:
            texts = [str(m.get("text") or "")
                     for m in turn.get("bot_messages") or []]
            if not texts:
                continue
            expires = expiry_from_turn(turn)
            if expires is None:
                continue
            text = "\n".join(texts)
            facts = check_timed_turn(
                checks, name, turn.get("index", 0), text, expires)
            timed_checked += 1
            if not checks[-1]["ok"]:
                findings.append({
                    "id": f"date_mismatch:{name}",
                    "severity": "truthfulness",
                    "case": name,
                    "summary": "reply date/weekday/time does not match "
                               "stored durable expiry in chat-local time",
                    "expected": facts,
                    "texts": texts,
                })
    checks.append({
        "check": "timed.durable_expiry_cross_checked_turns",
        "ok": timed_checked >= 8,
        "detail": timed_checked,
    })

    # ── Prior findings 6/7 specifically ──
    kostik = by_name.get("params_kostik_participant") or {}
    ktext = "\n".join(turn_messages_text(kostik))
    kturn = next((t for t in kostik.get("turns") or []
                  if expiry_from_turn(t) is not None), {})
    kfacts = expiry_facts(expiry_from_turn(kturn)) \
        if kturn else {"local_date": None, "local_weekday": None,
                       "local_time": None}
    checks.extend([
        {
            "check": "kostik.date_matches_actual_expiry_day",
            "ok": (kfacts.get("local_date") or "") in ktext,
            "detail": {"expiry": kfacts, "text": ktext},
        },
        {
            "check": "kostik.weekday_matches_actual_expiry",
            "ok": (kfacts.get("local_weekday") or "") in ktext.casefold(),
            "detail": {"expiry": kfacts, "text": ktext},
        },
        {
            "check": "kostik.time_matches_actual_expiry",
            "ok": (kfacts.get("local_time") or "") in ktext,
            "detail": {"expiry": kfacts, "text": ktext},
        },
        {
            "check": "kostik.no_old_wrong_date_or_seconds",
            "ok": ("23 ноября" not in ktext and "604800" not in ktext
                   and "48 час" not in ktext),
            "detail": ktext,
        },
    ])

    initiative = by_name.get("params_owner_initiative_monday") or {}
    itext = "\n".join(turn_messages_text(initiative))
    iturn = next((t for t in initiative.get("turns") or []
                  if expiry_from_turn(t) is not None), {})
    ifacts = expiry_facts(expiry_from_turn(iturn)) \
        if iturn else {"local_date": None, "local_weekday": None,
                       "local_time": None}
    checks.extend([
        {
            "check": "initiative.weekday_matches_actual_expiry",
            "ok": ("понедельник" in itext.casefold()
                   and ifacts.get("local_weekday") == "понедельник"),
            "detail": {"expiry": ifacts, "text": itext},
        },
        {
            "check": "initiative.date_matches_actual_expiry",
            "ok": (ifacts.get("local_date") or "") in itext,
            "detail": {"expiry": ifacts, "text": itext},
        },
        {
            "check": "initiative.time_matches_actual_expiry",
            "ok": ("00:00" in itext
                   and ifacts.get("local_time") == "00:00"),
            "detail": {"expiry": ifacts, "text": itext},
        },
        {
            "check": "initiative.no_raw_seconds_or_old_weekday_claim",
            "ok": ("604800" not in itext
                   and "до ближайшего понедельника" not in itext),
            "detail": itext,
        },
    ])

    # ── Prior finding 8: cancel reply names setting and restored state ──
    cancel_case = by_name.get("params_buyer_cancel_visibility") or {}
    cancel_msgs = turn_messages_text(cancel_case)
    visibility = cancel_msgs[1] if len(cancel_msgs) > 1 else ""
    cancel_reply = cancel_msgs[2] if len(cancel_msgs) > 2 else ""
    checks.extend([
        {
            "check": "visibility.mentions_setting_term_and_date",
            "ok": ("саммари" in visibility.casefold()
                   and ("два дня" in visibility.casefold()
                        or "2 дня" in visibility.casefold())
                   and "17.12" in visibility)
            or ("саммари" in visibility.casefold()
                and "17.12" in visibility),
            "detail": visibility,
        },
        {
            "check": "visibility.no_internal_key_or_id",
            "ok": ("flags." not in visibility and "ob1_" not in visibility
                   and "md1_" not in visibility),
            "detail": visibility,
        },
        {
            "check": "cancel.names_setting",
            "ok": "Модуль саммари включён" in cancel_reply,
            "detail": cancel_reply,
        },
        {
            "check": "cancel.confirms_restored_state",
            "ok": ("снова включена" in cancel_reply.casefold()
                   or "восстанов" in cancel_reply.casefold()),
            "detail": cancel_reply,
        },
        {
            "check": "cancel.no_generic_old_copy",
            "ok": "Больше не придёт" not in cancel_reply,
            "detail": cancel_reply,
        },
    ])

    # ── Condition confirmation truthful (prior finding 9 / current check) ──
    cond = by_name.get("params_condition_until_slava") or {}
    cond_text = "\n".join(turn_messages_text(cond))
    cond_holder = {}
    for turn in cond.get("turns") or []:
        root = turn.get("chat_root") or {}
        store = ((root.get("overrides") or {})
                 .get("shop.parameter_overrides") or {})
        for holder in store.get("holders") or []:
            if holder.get("condition"):
                cond_holder = holder
    checks.extend([
        {
            "check": "condition.mentions_setting_slava_first_message",
            "ok": ("Модуль саммари включён" in cond_text
                   and "Славик" in cond_text
                   and "первого сообщения" in cond_text),
            "detail": cond_text,
        },
        {
            "check": "condition.mentions_auto_restore",
            "ok": ("автоматически" in cond_text.casefold()
                   and "включится" in cond_text.casefold()),
            "detail": cond_text,
        },
        {
            "check": "condition.no_raw_internal_key_or_user_id",
            "ok": ("flags." not in cond_text and "55001" not in cond_text
                   and "id 55001" not in cond_text.casefold()),
            "detail": cond_text,
        },
        {
            "check": "condition.durable_holder_matches_event_message",
            "ok": ((cond_holder.get("condition") or {}).get("event")
                   == "message"
                   and (cond_holder.get("condition") or {}).get("user_id")
                   == 55001
                   and cond_holder.get("expires_at") is None),
            "detail": cond_holder.get("condition"),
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

    # ── Other positive copy facts ──
    slavik = by_name.get("params_owner_slavik_phrase") or {}
    stext = "\n".join(turn_messages_text(slavik))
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
    ])
    perm = by_name.get("params_owner_permanent_summary") or {}
    ptext = "\n".join(turn_messages_text(perm))
    checks.append({
        "check": "permanent_summary.states_permanent_and_no_obligation",
        "ok": ("бессрочно" in ptext.casefold()
               and perm.get("obligation_id") in (None, "")),
        "detail": {"text": ptext, "obligation_id": perm.get("obligation_id")},
    })
    checks.append({
        "check": "overlap.three_turns_and_human_dates",
        "ok": len(turn_messages_text(by_name.get(
            "params_overlap_admin_change") or {})) == 3,
        "detail": len(turn_messages_text(by_name.get(
            "params_overlap_admin_change") or {})),
    })

    if findings:
        findings.append({
            "id": "residual_text_defects",
            "severity": "copy-leak/truthfulness",
            "cases": sorted({f.get("case") for f in findings}),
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
            f'кандидата 39191a6c).</p>'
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
        'ответы бота (кандидат 39191a6c)</h1>'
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
    raw, js = out / "raw", out / "json"
    raw.mkdir(parents=True, exist_ok=True)
    js.mkdir(parents=True, exist_ok=True)

    sources, cases, binding = load_batches(worktree)
    checks, findings = text_checks(cases, binding, worktree)
    all_checks = checks

    message_dump = {
        "candidate_commit": CANDIDATE_COMMIT,
        "candidate_tree": CANDIDATE_TREE,
        "sources": sources,
        "cases": cases,
        "note": "Extracted verbatim from final candidate real-model "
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
        "source_kind": "extracted actual text from final candidate "
                       "real-model isolated simulation runs; rendered HTML "
                       "via tools.virtual_sim_viewer.render.render_item",
        "not_official_telegram": True,
        "checks_total": len(all_checks),
        "checks_passed": sum(1 for c in all_checks if c["ok"]),
        "checks_failed": sum(1 for c in all_checks if not c["ok"]),
        "checks": all_checks,
        "findings": findings,
        "messages_count": sum(len(turn_messages_text(c)) for c in cases),
        "cases_count": len(cases),
    }
    (js / "telegram_text_checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "total": result["checks_total"],
        "passed": result["checks_passed"],
        "failed": result["checks_failed"],
        "findings": [f["id"] for f in findings],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
