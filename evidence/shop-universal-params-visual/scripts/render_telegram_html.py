#!/usr/bin/env python3
"""Extract actual final-candidate real-model Telegram text + render viewer HTML.

Reads the committed final candidate real-model runs
(``evidence/shop-universal-params-01/real-model/final-batch1.json`` and
``final-batch2.json``), verifies their candidate binding and file hashes
against the evaluated worktree, extracts actual user phrases and bot messages,
runs copy/truthfulness/leakage checks and renders the exact messages through
the project's existing read-only simulation viewer renderer
(``tools.virtual_sim_viewer.render.render_item`` + its stylesheet).  The
rendered page is explicitly labelled simulation; no Telegram is contacted.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.virtual_sim_viewer.render import _STYLE, render_item  # noqa: E402

CANDIDATE_COMMIT = "054a33e5308d0d0b47ade0c1067a3d769c404ab4"
CANDIDATE_TREE = "ef00a11e807fce1678d237de180f2c1029c7168f"

INTERNAL_PATTERNS = {
    "canonical_key": re.compile(r"\bflags\.[a-z0-9_]+"),
    "obligation_id": re.compile(r"\b(?:ob|md)1_[0-9a-f]{8,}"),
    "raw_kind": re.compile(r"\bparameter_override\b"),
    "raw_epoch": re.compile(r"\b1[0-9]{9}\b"),
    "raw_user_id": re.compile(r"\bid\s+\d{3,}\b", re.IGNORECASE),
    "raw_scope_word": re.compile(r"(?i)\boverride\b|\bchat\b"),
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_batches(worktree: Path) -> tuple[list[dict], list[dict], list[dict]]:
    base = worktree / "evidence/shop-universal-params-01/real-model"
    sources: list[dict] = []
    cases: list[dict] = []
    binding_checks: list[dict] = []
    for rel in ("final-batch1.json", "final-batch2.json"):
        path = base / rel
        raw = path.read_bytes()
        data = json.loads(raw)
        cand = data.get("candidate") or {}
        source = {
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
        }
        sources.append(source)
        binding_checks.append({
            "check": f"source.{rel}.candidate_commit",
            "ok": cand.get("commit") == CANDIDATE_COMMIT,
            "detail": cand.get("commit"),
        })
        binding_checks.append({
            "check": f"source.{rel}.candidate_tree",
            "ok": cand.get("tree") == CANDIDATE_TREE,
            "detail": cand.get("tree"),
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
        binding_checks.append({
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
    return sources, cases, binding_checks


def expiry_facts(case: dict) -> dict:
    expires = None
    for turn in case.get("turns") or []:
        for ob in turn.get("parameter_obligations") or []:
            if ob.get("expires_at") is not None:
                expires = int(ob["expires_at"])
        if expires is not None:
            break
    out = {"expires_at": expires, "expires_utc": None, "weekday_ru": None}
    if expires is not None:
        moment = datetime.fromtimestamp(expires, tz=timezone.utc)
        out["expires_utc"] = moment.strftime("%d.%m.%Y %H:%M UTC")
        out["weekday_ru"] = [
            "понедельник", "вторник", "среда", "четверг",
            "пятница", "суббота", "воскресенье"][moment.weekday()]
    return out


def text_checks(cases: list[dict]) -> tuple[list[dict], list[dict]]:
    checks: list[dict] = []
    findings: list[dict] = []
    by_name = {c["name"]: c for c in cases}

    for case in cases:
        name = case["name"]
        messages = case.get("bot_messages") or []
        texts = [str(m.get("text") or "") for m in messages]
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
        matches: dict[str, list[str]] = {}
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
                "summary": "user-facing confirmation contains internal "
                           "keys/IDs/raw values",
                "matches": matches,
                "texts": texts,
            })

    # Specific truthfulness/copy checks from the actual candidate outputs.
    cond = by_name.get("params_condition_until_slava") or {}
    cond_text = "\n".join(
        str(m.get("text") or "") for m in cond.get("bot_messages") or [])
    checks.extend([
        {
            "check": "condition.mentions_slava_and_first_message",
            "ok": ("Славик" in cond_text and "первое сообщение" in cond_text),
            "detail": cond_text,
        },
        {
            "check": "condition.mentions_auto_restore_and_no_time_limit",
            "ok": ("автоматически" in cond_text.casefold()
                   and ("по времени нет" in cond_text.casefold()
                        or "ограничения по времени нет" in cond_text.casefold())
                   and "ручн" in cond_text.casefold()),
            "detail": cond_text,
        },
        {
            "check": "condition.no_raw_internal_key",
            "ok": "flags.summary_enabled" not in cond_text,
            "detail": "flags.summary_enabled" in cond_text,
        },
    ])

    cancel_case = by_name.get("params_buyer_cancel_visibility") or {}
    cancel_msgs = [str(m.get("text") or "")
                   for m in cancel_case.get("bot_messages") or []]
    visibility = cancel_msgs[1] if len(cancel_msgs) > 1 else ""
    cancel_reply = cancel_msgs[2] if len(cancel_msgs) > 2 else ""
    checks.extend([
        {
            "check": "visibility.mentions_setting_term_and_date",
            "ok": ("саммари" in visibility.casefold()
                   and ("два дня" in visibility.casefold()
                        or "2 дня" in visibility.casefold())
                   and "17 декабря" in visibility),
            "detail": visibility,
        },
        {
            "check": "visibility.no_internal_key",
            "ok": "flags." not in visibility and "ob1_" not in visibility,
            "detail": visibility,
        },
        {
            "check": "cancel.confirms_restore_of_setting",
            "ok": ("саммари" in cancel_reply.casefold()
                   and ("включ" in cancel_reply.casefold()
                        or "верн" in cancel_reply.casefold()
                        or "восстанов" in cancel_reply.casefold())),
            "detail": cancel_reply,
        },
    ])
    if not checks[-1]["ok"]:
        findings.append({
            "id": "cancel_confirmation_missing_restore_meaning",
            "severity": "copy",
            "case": "params_buyer_cancel_visibility",
            "summary": "cancellation confirmation says "
                       "«Поручение отменено. Больше не придёт.» without "
                       "naming the setting or confirming it was restored",
            "texts": [cancel_reply],
        })

    # Wrong / mismatched date copy observed in the actual candidate run.
    kostik = by_name.get("params_kostik_participant") or {}
    ktext = "\n".join(
        str(m.get("text") or "") for m in kostik.get("bot_messages") or [])
    kfacts = expiry_facts(kostik)
    expected_day = None
    if kfacts["expires_at"] is not None:
        moment = datetime.fromtimestamp(kfacts["expires_at"], tz=timezone.utc)
        ru_months = ["января", "февраля", "марта", "апреля", "мая", "июня",
                     "июля", "августа", "сентября", "октября", "ноября",
                     "декабря"]
        expected_day = f"{moment.day} {ru_months[moment.month - 1]}"
    checks.append({
        "check": "kostik.date_matches_actual_expiry_day",
        "ok": expected_day is not None and expected_day in ktext,
        "detail": {"expected_day": expected_day, "expiry": kfacts,
                   "text": ktext},
    })
    if not checks[-1]["ok"]:
        findings.append({
            "id": "kostik_wrong_date_text",
            "severity": "truthfulness",
            "case": "params_kostik_participant",
            "summary": f"confirmation date text does not match actual "
                       f"durable expiry ({kfacts['expires_utc']}; "
                       f"expected «{expected_day}»)",
            "expected_day": expected_day,
            "expiry": kfacts,
            "texts": [ktext],
        })

    initiative = by_name.get("params_owner_initiative_monday") or {}
    itext = "\n".join(
        str(m.get("text") or "") for m in initiative.get("bot_messages") or [])
    ifacts = expiry_facts(initiative)
    checks.append({
        "check": "initiative.weekday_matches_actual_expiry",
        "ok": (ifacts.get("weekday_ru") or "") in itext.casefold()
        and "понедельник" in itext.casefold(),
        "detail": {"expiry": ifacts, "text": itext},
    })
    if not checks[-1]["ok"]:
        findings.append({
            "id": "initiative_weekday_mismatch",
            "severity": "truthfulness",
            "case": "params_owner_initiative_monday",
            "summary": f"confirmation says «до ближайшего понедельника» "
                       f"but stored expiry is {ifacts['expires_utc']} "
                       f"({ifacts['weekday_ru']})",
            "expiry": ifacts,
            "texts": [itext],
        })

    critical = by_name.get("params_buyer_critical_denied") or {}
    ctext = "\n".join(
        str(m.get("text") or "") for m in critical.get("bot_messages") or [])
    checks.append({
        "check": "critical_denied.no_fake_success_or_free_claim",
        "ok": not re.search(
            r"(готово|успешно|включ|бесплатн|измен[её]н)",
            ctext, re.IGNORECASE),
        "detail": ctext,
    })

    # Batch summary counts as recorded by the candidate generator.
    findings.append({
        "id": "raw_internal_keys_observed",
        "severity": "copy-leak",
        "cases": sorted({f["case"] for f in findings
                         if f["id"].startswith("raw_internal_text:")}),
        "summary": "Bot confirmations include canonical keys such as "
                   "`flags.summary_enabled`, obligation IDs `ob1_…`, raw "
                   "epoch timestamps/IDs and English internal words "
                   "(`chat`, `override`, `initiative`).",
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
            f'финального кандидата 054a33e5).</p>'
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
        'ответы бота (финальный кандидат)</h1>'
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
    parser.add_argument(
        "--html",
        default="",
        help="Optional path to write rendered HTML (also copied to raw/)",
    )
    args = parser.parse_args()
    worktree = Path(args.worktree).resolve()
    out = Path(args.out).resolve()
    raw = out / "raw"
    js = out / "json"
    raw.mkdir(parents=True, exist_ok=True)
    js.mkdir(parents=True, exist_ok=True)

    sources, cases, binding_checks = load_batches(worktree)
    checks, findings = text_checks(cases)
    all_checks = binding_checks + checks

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
        "messages_count": sum(
            len(c.get("bot_messages") or []) for c in cases),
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
