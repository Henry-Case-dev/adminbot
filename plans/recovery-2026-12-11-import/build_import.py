import json, sqlite3, os, sys

ROOT = "/workspace/adminbot"
ARCH = os.path.join(ROOT, "plans/archive/registries-2026-12-03/progress_scope.json")
DB = os.path.join(ROOT, "plans/workflow.db")
OUT = os.path.join(ROOT, "plans/progress_scope.import.json")
MANIFEST = os.path.join(ROOT, "plans/recovery-2026-12-11-import/manifest.json")

arch = json.load(open(ARCH, encoding="utf-8"))
tasks = [dict(t) for t in arch["tasks"]]

# shift archive positions to leave room at the top
for t in tasks:
    if isinstance(t.get("queue_position"), int):
        t["queue_position"] += 1

by_id = {t["id"]: t for t in tasks}

# --- current recovery tasks ---
con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = [json.loads(r[0]) for r in con.execute("SELECT payload FROM tasks ORDER BY position,id")]
con.close()

for t in cur:
    if t["id"].startswith("REC3-"):
        t["status"] = "CANCELLED"
        t["cancellation_reason"] = "Точный дубликат R3-*; подтверждено владельцем 2026-12-11."
        t["result"] = "Duplicate of R3-*; cancelled."
    tasks.append(t)
    by_id[t["id"]] = t

# --- obsolete / superseded registry entries ---
for tid, reason in {
    "ADAPTIVE-VOTE-01": "Отменено позднейшим решением владельца: единое правило голосования, без кворума/микрогрупп/адаптивной явки.",
}.items():
    if tid in by_id:
        by_id[tid]["status"] = "CANCELLED"
        by_id[tid]["cancellation_reason"] = reason

# --- epic and moderation slices ---
def task(tid, title, status, parent, pos, scope, acceptance, source, blocked=None, priority="P0"):
    return {
        "id": tid, "title": title, "status": status, "priority": priority,
        "queue_position": pos, "parent_id": parent, "blocked_by": blocked or [],
        "scope": scope, "acceptance": acceptance, "source_path": source,
        "created_at": "2026-12-11T08:05:00.000Z",
        "result": None,
    }

epic_id = "EPIC-LIVING-PERSONALITY"
tasks.append(task(
    epic_id,
    "EPIC-LIVING-PERSONALITY — модерация, магазин, оплата, личность и пользовательские пути",
    "IN_PROGRESS", None, 1,
    "Завершить модерацию, затем остальные задачи эпика: магазин, коммерческие пути, личность, разовые/длительные/бессрочные поручения, аватары, Stars/оплата/возвраты, активные услуги, администрирование, Floating Shop Window, естественные предложения.",
    "Все дочерние задачи эпика приняты по Law 11–13 и доставлены; модерация полностью завершена и проверена сквозным путём.",
    "plans/recovery-2026-12-11-import/source_evidence/last-known-queue-and-audit.md",
))
by_id[epic_id] = tasks[-1]

mod_id = "MODERATION-COMPLETE-01"
tasks.append(task(
    mod_id,
    "Модерация — завершение товарного состояния",
    "IN_PROGRESS", epic_id, 2,
    "Довести модерацию до законченного состояния по 2026-12-07-moderation-complete, 2026-12-09-moderation-target-resolution-intake, 2026-12-10-moderation-pricing-architecture, 2026-12-10-moderation-342-regressions, 2026-12-10-moderation-effective-preview-selector, 2026-12-10-commercial-path-integrity-law13.",
    "Сквозная приёмка модерации: цена/тариф, голосование, исполнение, уведомления, возвраты, восстановление; UI desktop/mobile/Mini App; Law 13.",
    "plans/owner_inputs/2026-12-07-moderation-complete.md",
))
by_id[mod_id] = tasks[-1]

mod_children = [
    ("MODERATION-PRICING-01", "Модерация — единая сетка тарифов, free_upto и админ-полномочия",
     "2026-12-10-moderation-pricing-architecture.md"),
    ("MODERATION-342-REGRESSIONS-01", "Модерация — регрессии 2.58.342 (free_upto media/delete_new, сохранение, витрина, layout, stale warnings)",
     "2026-12-10-moderation-342-regressions.md"),
    ("MODERATION-PREVIEW-SELECTOR-01", "Модерация — эффективный предпросмотр рядом с условной бесплатностью, без нижнего селектора",
     "2026-12-10-moderation-effective-preview-selector.md"),
    ("MODERATION-TARGET-RESOLUTION-01", "Модерация — каноническая цель по имени/алиасу/username/ID/контексту",
     "2026-12-09-moderation-target-resolution-intake.md"),
    ("COMMERCIAL-PATH-LAW13-01", "Коммерческий путь — сквозная эквивалентность и Law 13",
     "2026-12-10-commercial-path-integrity-law13.md"),
]
for i, (tid, title, src) in enumerate(mod_children, start=3):
    tasks.append(task(tid, title, "READY", mod_id, i,
                      "Реализовать и проверить соответствующее требование; не дублировать уже доставленное в 2.58.340–342 без регрессии.",
                      "Law 13: естественный вход → цена/авторизация → голосование → эффект/возврат; UI desktop/mobile/Mini App; независимое evidence.",
                      "plans/owner_inputs/" + src))
    by_id[tid] = tasks[-1]

# attach shop tasks to the epic
shop_ids = [t["id"] for t in tasks if t["id"].startswith("SHOP-")]
for sid in shop_ids:
    if sid in by_id and not by_id[sid].get("parent_id"):
        by_id[sid]["parent_id"] = epic_id

# attach the delivered moderation executor as a child of moderation
if "SHOP-EXEC-MODERATION-VOTE-01" in by_id:
    by_id["SHOP-EXEC-MODERATION-VOTE-01"]["parent_id"] = mod_id
    by_id["SHOP-EXEC-MODERATION-VOTE-01"]["status"] = "READY_TO_SHIP"
    by_id["SHOP-EXEC-MODERATION-VOTE-01"]["recovery_note"] = "Доставлено в 2.58.297; требуется повторная приёмка под единым голосованием 2.58.340 и Law 13."

# --- owner inputs: archive + recovered pack ---
inputs = list(arch.get("owner_inputs", []))
manifest = json.load(open(MANIFEST, encoding="utf-8"))
for i, item in enumerate(manifest["inputs"], start=1):
    inputs.append({
        "id": f"OI-RECOVERY-2026-12-11-{i:02d}",
        "path": "plans/owner_inputs/" + item["file"],
        "source": item["source"],
        "provenance": item["kind"],
        "reconciled": True,
        "target_task_ids": [mod_id],
        "note": "Recovered 2026-12-11; filename may be a recovery alias, not a proven historical path.",
    })

scope = {
    "schema": "openworkflow-progress-scope-v1",
    "focus": {"task_id": epic_id, "reason": "Приоритет владельца 2026-12-11: модерация, затем весь EPIC-LIVING-PERSONALITY."},
    "tasks": tasks,
    "owner_inputs": inputs,
    "recovery_import": {
        "date": "2026-12-11",
        "archive": "plans/archive/registries-2026-12-03/progress_scope.json",
        "recovery_pack": "plans/recovery-2026-12-11-import",
        "note": "Historical statuses are as of the recovered snapshot; delivery re-verified only where evidence exists.",
    },
}

json.dump(scope, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("tasks", len(tasks), "owner_inputs", len(inputs), "focus", epic_id)
print("cancelled", sum(1 for t in tasks if t.get("status") == "CANCELLED"))
for t in tasks:
    if t["id"] in (epic_id, mod_id) or t["id"].startswith("MODERATION-") or t["id"].startswith("COMMERCIAL-PATH"):
        print(t["id"], t["status"], t.get("parent_id"), t.get("queue_position"))
