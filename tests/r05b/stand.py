#!/usr/bin/env python3
"""R05B reviewer stand: existing ADMIN-UI-R2-CORRECTIVE-03 fixture server with
sanitized deterministic R05B extensions. Serves the REAL web/ tree only; never
touches production, Telegram, database or secrets.

Extensions over the existing stand (fixture-only data, no product code):
  * one extra sanitized chat so the scope list has 5 rows (P01 fixture);
  * canonical module catalog groups (5 cards in "Общение", 2 in "Память");
  * 10 model task rows in three groups (long task list for S06/scroll);
  * fixed wall clock so timestamps in payloads are stable.
"""
from __future__ import annotations
import argparse
import copy
import importlib.util
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT_DEFAULT = HERE.parents[1]
FIXED_TS = 1767225600.0  # 2026-01-01T00:00:00Z, synthetic fixture clock
FIXTURE_REL = "plans/features/admin-ui-r2-corrective-03/evidence/scripts/fixture_server.py"


def load_fixture(root: pathlib.Path):
    path = root / FIXTURE_REL
    if not path.exists():
        raise SystemExit("existing fixture stand not found: %s" % path)
    spec = importlib.util.spec_from_file_location("r05b_fixture_server", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def extend(mod):
    # Deterministic server clock.
    mod.time.time = lambda: FIXED_TS
    mod.iso = lambda ts=None: __import__("datetime").datetime.fromtimestamp(
        FIXED_TS if ts is None else ts, __import__("datetime").timezone.utc).isoformat()

    if not any(int(c["chat_id"]) == -1001987654323 for c in mod.CHATS):
        mod.CHATS.append({
            "chat_id": -1001987654323, "title": "Редакция", "is_dm": False,
            "is_admin": True, "photo_file_id": "fixture-photo-editorial",
        })
    group_map = {
        "summary": "communication", "random": "communication",
        "images": "communication", "vision": "communication",
        "reminders": "communication",
        "time": "memory", "budgets": "memory",
    }
    for m in mod.MODULES:
        g = group_map.get(m.get("id"))
        if g:
            m["catalog_group"] = g

    base_tasks = mod.default_model_state()["model_tasks"]
    groups = ["Внутренние задачи", "Проверка фактов", "Медиа и память"]
    tasks = []
    for i in range(10):
        if i < len(base_tasks):
            t = copy.deepcopy(base_tasks[i])
        else:
            t = {
                "id": "fixture.task%02d" % (i + 1),
                "label": "Задача %02d" % (i + 1),
                "group": groups[i % len(groups)],
                "description": "Синтетическая задача для проверки списка настроек.",
                "role": "service" if i % 2 else "answers",
                "role_label": "Служебная модель" if i % 2 else "Основная модель",
                "inherits": None, "source": "inherited",
                "source_label": "Наследует выбранную модель", "assignment": None,
                "inherited_label": "служебную модель" if i % 2 else "основную модель",
                "supports_reserve": not bool(i % 3), "reserve_reason": "",
                "role_chain_configured": True, "chain": [], "choices": [],
            }
            if i in (4, 7):
                t["source"] = "own"
                t["source_label"] = "Своя модель"
                t["assignment"] = {"mode": "own", "primary": "service.primary"}
        tasks.append(t)
    orig_default = mod.default_model_state
    def default_model_state_ext():
        state = orig_default()
        state["model_tasks"] = copy.deepcopy(tasks)
        return state
    mod.default_model_state = default_model_state_ext
    mod.reset_state()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8890)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--root", default=str(ROOT_DEFAULT))
    args = ap.parse_args()
    root = pathlib.Path(args.root).resolve()
    mod = load_fixture(root)
    mod.ROOT = root
    mod.WEB = root / "web"
    mod.STATIC = mod.WEB / "static"
    extend(mod)
    if not (mod.WEB / "index.html").exists():
        sys.exit("web/index.html not found under %s" % root)
    srv = mod.ThreadingHTTPServer((args.host, args.port), mod.Handler)
    srv.daemon_threads = True
    print("R05B stand: http://%s:%d/web/" % (args.host, args.port), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
