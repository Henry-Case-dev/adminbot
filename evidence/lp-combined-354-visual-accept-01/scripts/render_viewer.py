#!/usr/bin/env python3
"""Render every recorded virtual-sim run with the existing read-only viewer.

Input: evidence/raw/telegram-sim-runs/<run_id>/ written by
tests/support/virtual_telegram_log.py from the real candidate handlers.
Output: evidence/raw/render/<run_id>.html + json/rendered_runs.json.
This is a local simulation viewer (not the official Telegram client).
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent
WORKTREE = EVIDENCE.parents[1]
sys.path.insert(0, str(WORKTREE))

from tools.virtual_sim_viewer.model import load_view  # noqa: E402
from tools.virtual_sim_viewer.render import render_run  # noqa: E402

RUNS_ROOT = EVIDENCE / "raw" / "telegram-sim-runs"
RENDER_DIR = EVIDENCE / "raw" / "render"
JSON_DIR = EVIDENCE / "json"

BASE_PROBES = {
    "lp-combined-tg-group-personality-owner": [
        "Меняем личность на эту?", "Запущено", "500 ⭐"],
    "lp-combined-tg-group-personality-member-reply": [
        "Привет, иностранец.", "Ожидаю оплату.", "500 ⭐"],
    "lp-combined-tg-group-unrelated-writer": [
        "Норм, сам как?", "Напиши обычным сообщением, каким я должен стать."],
    "lp-combined-tg-group-cancel": ["Оформление отменено."],
    "lp-combined-tg-group-expiry": [
        "Меняем личность на эту?", "После окна: стань спокойным радиоведущим."],
    "lp-combined-tg-group-forum-isolation": [
        "Меняем личность на эту?", "описание из темы Б"],
    "lp-combined-tg-moderation-media-subset-owner": [
        "Запускаю голосование.", "777 ⭐"],
    "lp-combined-tg-moderation-media-subset-member": [
        "Ожидаю оплату.", "777 ⭐"],
    "lp-combined-tg-shop-telegram-main-nested": [
        "Выбери услугу", "Промпт здесь не нужен", "Например:"],
    "lp-combined-tg-shop-telegram-disabled-hidden": [
        "Генерации", "Мои активные услуги"],
    "lp-combined-tg-shop-telegram-checkout-clarify": [
        "На какой срок", "Стоимость:"],
    "lp-combined-tg-shop-telegram-expired-stale": [
        "Оформление отменено", "не было ответа"],
    "lp-combined-tg-shop-telegram-active-history": [
        "Пират", "Семейный чат", "мут — Лёха",
        "Заменена новой услугой", "14:00"],
    "lp-combined-tg-shop-telegram-image-pack": [
        "Промпт здесь не нужен", "Пакет: 5 генераций", "750 ⭐",
        "Ожидаю оплату."],
    "lp-combined-tg-shop-telegram-vote-active": [
        "В процессе", "идёт голосование", "запрет медиа",
        "запрет медиа — Лёха", "Отменить: Модерация"],
    "lp-combined-tg-shop-telegram-late-result": ["Оформление отменено."],
    "lp-combined-tg-shop-telegram-t01-active-refresh": [
        "до 15.12 13:00", "до 15.12 15:00", "осталось 1 ч",
        "действует до 22.12 12:00", "действует до 16.12 14:00",
        "действует бессрочно", "Отменить:", "Остановить:",
        "Пират", "Отвечать Лёхе на латинском"],
    "lp-combined-tg-shop-telegram-t01-edge-votes": [
        "Без голоса", "Неизвестный", "Нулевой срок", "Отклонённый",
        "Отменённый", "Решает владелец", "Голосование отклонено",
        "Отменено", "Ожидает подтверждения владельца"],
    "lp-combined-tg-shop-moderation-deferred": [
        "Голосование прошло: 2 за, 0 против",
        "Участник сейчас отсутствует",
        "применится сразу после его возвращения",
        "действует бессрочно",
        "Остановить: Модерация — бан — Лёха",
        "Активных услуг пока нет."],
    "lp-combined-tg-shop-moderation-restore-applied": [
        "Отменено", "Действие выполнено",
        "Уточнение по голосованию: решение о бане принято",
        "Telegram показывает участника заблокированным",
        "бот сохраняет активную проверку ограничения",
        "действует бессрочно",
        "Остановить: Модерация — бан — Лёха"],
    "lp-combined-tg-shop-moderation-restore-deferred": [
        "Голосование прошло. Действие ожидает применения.",
        "Уточнение по голосованию: решение о бане принято",
        "Участник сейчас отсутствует, поэтому бан применится сразу после его возвращения"] ,
    "lp-combined-p0d-law14-outage-authorial-fallback": [
        "Да, снова на связи, всё в порядке."],
    "lp-combined-p0d-law14-equal-random-choice": [
        "мои мозги расплавились от твоего бреда"],
    "lp-combined-p0d-law14-delivery-dedup": [
        "Всё в порядке, отвечаю как обычно."],
}


def dynamic_probes() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    p = JSON_DIR / "telegram_shop_lifecycle.json"
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        cap = (data.get("captured_views") or {}).get("telegram-vote-active", {})
        exp = cap.get("expected_vote_deadline") or {}
        if exp.get("close_local_yekaterinburg"):
            out.setdefault("lp-combined-tg-shop-telegram-vote-active", []).append(
                "до " + str(exp["close_local_yekaterinburg"]))
    p = JSON_DIR / "telegram_checkup_checks.json"
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        cap = data.get("captured") or {}
        probes = []
        for key in ("chat_own", "inherit_global", "global_edited",
                    "restored_local"):
            delivered = str((cap.get(key) or {}).get("delivered") or "")
            if delivered:
                probes.append(delivered)
        # longer distinctive fragments in case cleanup normalizes punctuation
        probes += ["Сон для этого чата выключен",
                   "Короткий отчёт по глобальной редакции",
                   "Ответ после смены глобального промпта",
                   "Снова действует чатовая редакция"]
        out["lp-combined-tg-checkup-prompt-states"] = probes
    p = JSON_DIR / "telegram_shop_lifecycle.json"
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        cap = data.get("captured_views") or {}
        deferred = cap.get("moderation-deferred") or {}
        row = str(deferred.get("deferred_active_row") or "")
        out["lp-combined-tg-shop-moderation-deferred"] = (
            [row] if row else [])
        applied = cap.get("moderation-restore-applied") or {}
        probes = []
        for msg in (applied.get("restored_applied") or {}).get(
                "clarification_messages") or []:
            probes.append(str(msg.get("plain") or ""))
        if (applied.get("restored_active_row")):
            probes.append(str(applied["restored_active_row"]))
        out["lp-combined-tg-shop-moderation-restore-applied"] = [
            x for x in probes if x]
        deferred_restore = cap.get("moderation-restore-deferred") or {}
        probes = []
        for msg in (deferred_restore.get("restored_deferred") or {}).get(
                "clarification_messages") or []:
            probes.append(str(msg.get("plain") or ""))
        out["lp-combined-tg-shop-moderation-restore-deferred"] = [
            x for x in probes if x]
    p = JSON_DIR / "telegram_fallback_main.json"
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        probes = [str(x) for x in (data.get("fallback_messages") or []) if x]
        if data.get("recovered_message"):
            probes.append(str(data["recovered_message"]))
        out["lp-combined-p0d-law14-outage-authorial-fallback"] = probes
    p = JSON_DIR / "telegram_law14_equal_choice.json"
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        out["lp-combined-p0d-law14-equal-random-choice"] = [
            str(x) for x in (data.get("delivered_texts") or []) if x]
    p = JSON_DIR / "telegram_fallback_technical.json"
    if p.exists():
        out["lp-combined-p0d-law14-delivery-dedup"] = [
            "Всё в порядке, отвечаю как обычно."]
    return out


def main() -> int:
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    # remove stale render html files first (only inside evidence package)
    for stale in RENDER_DIR.glob("*.html"):
        stale.unlink()
    dyn = dynamic_probes()
    manifest = []
    for run_dir in sorted(RUNS_ROOT.iterdir()):
        if not run_dir.is_dir():
            continue
        run_json = run_dir / "run.json"
        if not run_json.exists():
            continue
        meta = json.loads(run_json.read_text(encoding="utf-8"))
        run_id = run_dir.name
        scenario = str(meta.get("scenario") or "")
        summary_path = run_dir / "summary.json"
        summary = (json.loads(summary_path.read_text(encoding="utf-8"))
                   if summary_path.exists() else {})
        model = load_view(run_id, root=RUNS_ROOT)
        page = render_run(model, "http://127.0.0.1:8760")
        out_path = RENDER_DIR / f"{run_id}.html"
        out_path.write_text(page, encoding="utf-8")
        probes = list(BASE_PROBES.get(scenario) or [])
        probes += list(dyn.get(scenario) or [])
        manifest.append({
            "run_id": run_id,
            "scenario": scenario,
            "title": model.get("title"),
            "html": str(out_path.relative_to(EVIDENCE)),
            "bytes": len(page.encode("utf-8")),
            "verdict": summary.get("verdict"),
            "checks": summary.get("checks"),
            "failed_checks": summary.get("failed_checks"),
            "visible_probes": probes,
            "candidate": (meta.get("version") or {}).get("commit"),
            "config_candidate": (meta.get("config") or {}).get("candidate")
                                or (meta.get("config") or {}).get(
                                    "product_candidate")
                                or (meta.get("config") or {}).get(
                                    "release_candidate"),
        })
    manifest.sort(key=lambda item: (item["scenario"], item["run_id"]))
    out = {
        "surface": "existing tools/virtual_sim_viewer/render.py local "
                   "read-only HTML; NOT official Telegram client",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "runs_total": len(manifest),
        "runs": manifest,
    }
    JSON_DIR.mkdir(parents=True, exist_ok=True)
    (JSON_DIR / "rendered_runs.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"RENDERED_RUNS total={len(manifest)} -> {RENDER_DIR}")
    for item in manifest:
        print(f"  {item['run_id']} | {item['scenario']} | "
              f"{item['verdict']} | checks={item['checks']} | "
              f"html_bytes={item['bytes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
