"""Deterministic fixtures for the isolated local Adminbot web stand.

Candidate under visual verification:
  9c8c3b0cef549394ef7dd810a56a2fd282f51055
  (web/index.html, web/app.js, web/static/* served verbatim from the worktree;
   only external API/PG/Telegram boundaries are simulated here).

Every fixture is a synthetic API boundary response, not production data.
"""
from __future__ import annotations

import copy
import time

CHAT_ID = -1001234567890
CHAT_TITLE = "Учебный чат"
LONG_CHAT_TITLE = (
    "Очень длинное название учебного чата для проверки переноса строк "
    "в шапке и селекторе области"
)

SCENARIOS = {
    "gate_disabled": {"port": 47981},
    "gate_reason": {"port": 47982},
    "budget_skip": {"port": 47983},
    "legacy_origin": {"port": 47984},
    "all_statuses": {"port": 47985},
}

ME_JSON = {
    "telegram_id": 5885953495,
    "username": "audit",
    "first_name": "Audit",
    "last_name": None,
    "photo_url": None,
    "role_name": "global_admin",
    "permissions": {"wildcard": True},
    "is_custom": False,
    "is_global_admin": True,
    "ui_flags": {
        "TOKEN_FLOW_NODEFLOW_ENABLED": True,
        "IMAGE_MODULE_CARD_ENABLED": True,
        "PROMPTS_UI_V2_ENABLED": True,
        "BYOK_IMAGE_KEY_ENABLED": True,
        "DOSSIER_LIVE_FEED_ENABLED": True,
        "ALIASES_KEYSVALUE_RENDER_ENABLED": True,
        "IA_V2_ENABLED": True,
        "UI_SHELL_GLASS_V2": True,
        "UI_SHELL_LAYOUT_V2": True,
        "UI_HEARTBEAT_PREMIUM": True,
        "UI_SHELL_V3": True,
        "UI_AURORA_BG_ENABLED": True,
        "UI_SHELL_FLEX_V3": True,
        "UI_SHELL_GRAPHITE_V3": True,
        "UI_LIQUID_GLASS_LIB": True,
        "UI_AURORA_FLOW_V2": True,
        "UI_POLYGON_BG_ENABLED": False,
        "UI_STATUS_GRID_V2": True,
    },
}

STATUS_STUB = {
    "bot": {"uptime_seconds": 3600, "state": "running", "errors_total": 0},
    "server": {
        "cpu_percent": 3.0,
        "memory": {"used": 536870912, "total": 2147483648, "percent": 25},
        "disk": {"used": 10737418240, "total": 107374182400, "percent": 10},
        "loadavg": [0.1, 0.2, 0.3],
        "process": {"pid": 1234, "rss_mb": 120, "threads": 8},
    },
    "llm": [],
    "context": {},
    "uptime": {
        "started_at": "2026-12-15T18:00:00+00:00",
        "generated_at": "2026-12-15T19:00:00+00:00",
        "last_heartbeat": 1797360000,
    },
}

MEMORY_HEALTH = {
    "beliefs_active": 0,
    "beliefs_archived": 0,
    "resurrections_total": 0,
    "decay_runs_total": 0,
    "last_decay_at": None,
    "facts_overdue": 0,
    "facts_unconfirmed": 0,
    "smart_messages_total": 12,
    "deep_sleep_runs_total": 1,
    "storage": {
        "db_size_bytes": 1142784,
        "db_size_mb": 1.1,
        "disk_free_bytes": 34245693440,
        "disk_total_bytes": 105557643264,
    },
}

MEMORY_STATS = {
    "facts": 12,
    "beliefs": 0,
    "protected_facts": 0,
    "paradigms": 0,
    "graph_nodes": 0,
    "graph_edges": 0,
    "relation_types": 0,
    "memes": 0,
}

MEMORY_EXPIRED_OVERVIEW = {
    "total": 0,
    "available": True,
    "scope": "global",
    "counts": {},
    "searchable": 0,
    "needs_recheck": 0,
    "superseded": 0,
    "mode": "off",
    "mode_label": "выключено",
}


def _log_row(row_id, now, kind, status, *, cluster_id=None,
             source_ids=None, chat_id=CHAT_ID, tokens=0, belief_id=None,
             run_at=None):
    return {
        "id": row_id,
        "chat_id": chat_id,
        "run_at": int(run_at if run_at is not None
                      else now - max(0, (row_id % 20)) * 60),
        "kind": kind,
        "cluster_id": cluster_id,
        "source_ids": list(source_ids or []),
        "belief_id": belief_id,
        "tokens": tokens,
        "status": status,
    }


def build_scenarios(now: int | None = None) -> dict[str, dict]:
    now = int(now if now is not None else time.time())
    out: dict[str, dict] = {}

    gate_log = [
        _log_row(1003, now, "skipped", "gate_disabled",
                 chat_id=CHAT_ID, run_at=now - 600),
        _log_row(1002, now, "skipped", "gate_override",
                 chat_id=CHAT_ID, run_at=now - 900),
        _log_row(1001, now, "run", "ok", chat_id=CHAT_ID,
                 run_at=now - 1200),
    ]

    def cognition(now_v, *, dream_last_run=now - 900):
        return {
            "generated_at": now_v,
            "dream": {
                "enabled": True, "active": False, "running": False,
                "manual": False, "state": "idle",
                "last_run_at": dream_last_run,
                "next_wake_at": now_v + 7200,
                "budget": {
                    "distilled_today": 0, "distilled_limit": None,
                    "tokens_today": 0, "tokens_limit": None,
                },
            },
            "deep_sleep": {
                "enabled": True, "active": False, "running": False,
                "manual": False, "state": "idle",
                "last_run_at": now_v - 86400,
                "next_run_at": now_v + 3600,
            },
            "lore": {"last_inject_at": None},
            "nostalgia": {
                "mode": "silence", "silence_left_min": 25,
                "silence_min_total": 45,
            },
        }

    def deep(now_v, *, paradigms_reason, last_attempt_result,
             scheduler_gate=None, next_auto_attempt_at=None, detail=None,
             log=None):
        return {
            "enabled": True,
            "source": "global",
            "paradigms_total": 0,
            "runs_total": 1,
            "last_run_at": now_v - 86400,
            "paradigms": [],
            "paradigms_status": "empty",
            "paradigms_reason": paradigms_reason,
            "deep_enabled": True,
            "master_enabled": True,
            "log": list(log or []),
            "scheduler_gate": scheduler_gate,
            "last_attempt_result": last_attempt_result,
            "last_attempt_at": now_v - 900 if last_attempt_result else None,
            "last_attempt_retry_class": None,
            "next_auto_attempt_at": next_auto_attempt_at,
            "gate": "gate_disabled" if paradigms_reason == "gate_disabled" else "none",
            "gate_source": "chat",
            "effective": True,
            "detail": detail,
        }

    def persona(reason, status="empty", self_facts=4):
        return {
            "scope": "global",
            "chat_id": None,
            "is_global": True,
            "persona_enabled": True,
            "values": {"name": "Тестовый бот"},
            "dynamic_traits": [],
            "traits_status": status,
            "traits_reason": reason,
            "self_facts_count": self_facts,
        }

    gate_deep = deep(
        now, paradigms_reason="gate_disabled",
        last_attempt_result="gate_disabled",
        next_auto_attempt_at=now + 7200,
        log=gate_log,
    )
    out["gate_disabled"] = {
        "port": SCENARIOS["gate_disabled"]["port"],
        "now": now,
        "chats": [{"chat_id": CHAT_ID, "title": CHAT_TITLE,
                   "is_dm": False, "photo_file_id": None,
                   "access": "admin"}],
        "cognition": cognition(now),
        "deep": gate_deep,
        "persona": persona("gate_disabled", "empty"),
        "log": gate_log,
        "timeline": [
            {"ts": now - 600, "icon": "🌙", "text": "Сон: окно закрыто",
             "source": "dream"},
        ],
    }

    reason_deep = deep(
        now, paradigms_reason="gate_disabled",
        last_attempt_result=None, scheduler_gate=None,
        next_auto_attempt_at=None,
        detail="flags.deep_sleep_enabled=false (source=global)",
        log=[],
    )
    out["gate_reason"] = {
        "port": SCENARIOS["gate_reason"]["port"],
        "now": now,
        "chats": [{"chat_id": CHAT_ID, "title": CHAT_TITLE,
                   "is_dm": False, "photo_file_id": None,
                   "access": "admin"}],
        "cognition": cognition(now, dream_last_run=now - 3600),
        "deep": reason_deep,
        "persona": persona("gate_disabled", "empty"),
        "log": [],
        "timeline": [],
    }

    budget_log = [
        _log_row(2001, now, "skipped", "budget_skip",
                 cluster_id=42, source_ids=[101, 102], chat_id=CHAT_ID,
                 tokens=50, run_at=now - 500),
        _log_row(2002, now, "deep_skip", "budget_skip",
                 chat_id=CHAT_ID, tokens=10, run_at=now - 700),
    ]
    budget_deep = deep(
        now, paradigms_reason="budget_skip",
        last_attempt_result="budget_skip",
        next_auto_attempt_at=now + 3600,
        log=budget_log,
    )
    out["budget_skip"] = {
        "port": SCENARIOS["budget_skip"]["port"],
        "now": now,
        "chats": [{"chat_id": CHAT_ID, "title": CHAT_TITLE,
                   "is_dm": False, "photo_file_id": None,
                   "access": "admin"}],
        "cognition": cognition(now, dream_last_run=now - 900),
        "deep": budget_deep,
        "persona": persona("budget_skip", "skip"),
        "log": budget_log,
        "timeline": [],
    }

    legacy_log = [
        _log_row(3005, now, "skipped", "gate_disabled",
                 chat_id=CHAT_ID, run_at=now - 300),
        _log_row(3004, now, "skipped", "budget_skip",
                 cluster_id=77, source_ids=[201, 202], chat_id=CHAT_ID,
                 tokens=40, run_at=now - 500),
        _log_row(3003, now, "skipped", "budget_skip",
                 cluster_id=None, source_ids=[], chat_id=CHAT_ID,
                 run_at=now - 700),
        _log_row(3002, now, "deep_skip", "budget_skip",
                 chat_id=CHAT_ID, tokens=10, run_at=now - 900),
        _log_row(3001, now, "run", "ok", chat_id=CHAT_ID,
                 run_at=now - 1100),
    ]
    legacy_deep = deep(
        now, paradigms_reason="budget_skip",
        last_attempt_result="budget_skip",
        next_auto_attempt_at=None,
        log=legacy_log,
    )
    out["legacy_origin"] = {
        "port": SCENARIOS["legacy_origin"]["port"],
        "now": now,
        "chats": [{"chat_id": CHAT_ID, "title": CHAT_TITLE,
                   "is_dm": False, "photo_file_id": None,
                   "access": "admin"}],
        "cognition": cognition(now),
        "deep": legacy_deep,
        "persona": persona("budget_skip", "skip"),
        "log": legacy_log,
        "timeline": [],
    }

    all_statuses = [
        "gate_disabled", "ok", "unchanged", "error", "window_skip",
        "budget_skip", "budget_override", "gate_override",
        "cluster_deferred", "duplicate", "no_anchors", "cooldown",
        "daily_limit", "insufficient_evidence", "disabled", "some_new_code",
    ]
    all_log = []
    for idx, status in enumerate(all_statuses):
        row_id = 4000 + (len(all_statuses) - idx)
        kind = "run" if status == "ok" else (
            "distilled" if status == "duplicate" else "skipped")
        all_log.append(_log_row(
            row_id, now, kind, status,
            cluster_id=(500 + idx) if status in ("budget_skip", "ok") else None,
            source_ids=[500 + idx] if status == "budget_skip" else [],
            chat_id=CHAT_ID, tokens=0, run_at=now - idx * 180,
        ))
    all_deep = deep(
        now, paradigms_reason="gate_disabled",
        last_attempt_result="gate_disabled",
        next_auto_attempt_at=now + 7200,
        log=all_log,
    )
    out["all_statuses"] = {
        "port": SCENARIOS["all_statuses"]["port"],
        "now": now,
        "chats": [{"chat_id": CHAT_ID, "title": LONG_CHAT_TITLE,
                   "is_dm": False, "photo_file_id": None,
                   "access": "admin"}],
        "cognition": cognition(now),
        "deep": all_deep,
        "persona": persona("gate_disabled", "empty"),
        "log": all_log,
        "timeline": [],
    }
    return out


def _config_stub() -> dict:
    try:
        from services import param_catalog as pc
    except Exception:  # noqa: BLE001
        return {"items": [], "groups": []}
    items = []
    for key, spec in sorted(pc.REGISTRY.items()):
        if getattr(spec, "hidden", False):
            continue
        secret = bool(getattr(spec, "secret", False))
        widget = getattr(spec, "widget", "") or ""
        stype = getattr(spec, "type", "str") or "str"
        if secret:
            value = {"configured": True, "last4": "0000"}
        elif widget == "keyvalue":
            value = {}
        elif stype == "bool":
            value = False
        elif stype in ("int", "float"):
            value = 1
        elif widget == "select" and getattr(spec, "select_options", None):
            value = list(spec.select_options)[0]
        else:
            value = ""
        items.append({
            "key": getattr(spec, "pg_key", None) or key,
            "value": value, "category": spec.category,
            "secret": secret, "chat_source": "", "global_value": None,
            "title": getattr(spec, "title_ru", key) or key, "type": stype,
            "updated_at": None, "group": getattr(spec, "group", "") or "",
            "description": getattr(spec, "description", "") or "",
            "widget": widget,
            "select_options": list(spec.select_options)
            if widget == "select" and getattr(spec, "select_options", None)
            else None,
            "select_labels": list(spec.select_labels)
            if widget == "select" and getattr(spec, "select_labels", None)
            else None,
            "per_chat": bool(getattr(spec, "per_chat", False)),
            "progressive_level": "basic",
            "stage": getattr(spec, "stage", None),
            "view_roles": [], "edit_roles": [], "chat_updated_at": None,
        })
    present = {it["category"] for it in items}
    groups = [
        {"id": g.id, "category": g.category, "title": g.title_ru,
         "description": g.description, "order": g.order}
        for g in pc.GROUPS if g.category in present
    ]
    groups.sort(key=lambda g: g["order"])
    # Stand values mirror the effective production state recorded in the
    # task's sanitized snapshot: budgets global OFF, master sleep ON.
    wanted = {
        "flags.budgets_enabled": False,
        "memory.dream_enabled": True,
        "flags.deep_sleep_enabled": True,
        "flags.persona_enabled": True,
    }
    for it in items:
        if it["key"] in wanted:
            it["value"] = wanted[it["key"]]
    modules = []
    try:
        from services import module_registry as mr
        modules = mr.registry_for_frontend()
    except Exception:  # noqa: BLE001
        modules = []
    return {"items": items, "groups": groups, "modules": modules}


CONFIG_STUB = _config_stub()
