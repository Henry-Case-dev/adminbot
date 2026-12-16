#!/usr/bin/env python3
"""Independent non-author HTTP/API probe for F-01 prompt save after reload.

Runs on the exact candidate tree using the real FastAPI app, real config/prompt
routes, ConfigCache/ChatParams and prompt journal/release-policy seams. Only the
external PostgreSQL boundary and Telegram initData auth are simulated via the
existing test doubles (no product code modified).
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any


def _find_repo_root(start: Path) -> Path:
    for candidate in (start, *start.parents):
        if (candidate / "bot.py").exists() and (candidate / "services").is_dir():
            return candidate
    raise RuntimeError("cannot locate product repository root")


ROOT = _find_repo_root(Path(__file__).resolve().parent)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402
from pytest import MonkeyPatch  # noqa: E402

from services import chat_params as cp_mod  # noqa: E402
from services import hot_config as hc_mod  # noqa: E402
from services import prompt_factory as pf  # noqa: E402
from services import prompt_registry as pr  # noqa: E402
from services import prompt_release_policy as prp  # noqa: E402
from services.config_cache import ConfigCache  # noqa: E402
from tests.test_evol016_prompt_activation import FactoryEdition  # noqa: E402
from tests.test_prompt_library_inheritance_01 import (  # noqa: E402
    _ChatPgConn, _PgChatJournal,
)
from tests.test_webapp_api import ADMIN_ID, _FakePg, _hdr  # noqa: E402
from web.api import routes as routes_mod  # noqa: E402
from web.app import create_app  # noqa: E402

BLOCK = "summary.base.narrator"
KEY = "prompts.summary_narrator_system_prompt"
CHAT_A = -1009101
CHAT_B = -1009102
FACTORY_A = "ЗАВОДСКАЯ A (F-01 independent recheck).\n"
GLOBAL_1 = "ГЛОБАЛЬНАЯ 1 (F-01 recheck): рассказчик.\n"
GLOBAL_2 = "ГЛОБАЛЬНАЯ 2 (F-01 recheck): обновлено.\n"
V1 = "ЛОКАЛЬНАЯ V1 (F-01 recheck): первая правка до reload.\n"
V2 = "ЛОКАЛЬНАЯ V2 (F-01 recheck): вторая правка после reload.\n"


def sha12(text: str) -> str:
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()[:12]


def main() -> int:
    checks: list[dict[str, Any]] = []

    def check(name: str, expected: Any, actual: Any, detail: Any = None):
        ok = expected == actual
        item = {"name": name, "expected": expected, "actual": actual,
                "ok": bool(ok)}
        if detail is not None:
            item["detail"] = detail
        checks.append(item)
        return ok

    mp = MonkeyPatch()
    edition = FactoryEdition(mp)
    edition.set_edition(BLOCK, "narrator-a", FACTORY_A)
    original_prompt_journal = routes_mod._prompt_journal
    original_default_journal = prp.default_journal
    client = None
    client2 = None
    try:
        mp.setattr("web.api.deps.settings",
                   SimpleNamespace(API_TOKEN="123456:TEST_TOKEN_FOR_API_TESTS"))
        conn = _ChatPgConn(
            role_rows=[
                {"role_name": "admin", "permissions": {"wildcard": True},
                 "is_custom": False},
                {"role_name": "user", "permissions": {}, "is_custom": False},
            ],
            admin_rows=[
                {"telegram_id": ADMIN_ID, "role_name": "admin",
                 "added_by": None,
                 "created_at": "2026-12-15T00:00:00+00:00"},
            ],
        )
        conn.ensure_profile(CHAT_A)
        conn.ensure_profile(CHAT_B)
        cache = ConfigCache(pg=_FakePg(conn), retry_attempts=1, retry_delay=0)
        journal = _PgChatJournal(conn, cache)
        routes_mod._prompt_journal = lambda cache_: journal
        prp.default_journal = lambda cache_: journal
        chat_cache = cp_mod.ChatParamsCache(cache.pg)
        cp_mod.set_chat_params_cache(chat_cache)
        hc_mod.set_config_cache(cache)
        routes_mod._PROMPT_OP_RESULTS.clear()
        client = TestClient(create_app(cache))
        client.__enter__()
        asyncio.run(prp.apply_release(
            cache, release_id="f01-recheck-cutover", store=journal,
            blocks=[BLOCK]))
        # release policy active after apply_release; keep behavior explicit
        pr.set_release_policy_active(True)

        def hdr_chat(chat_id, user_id=ADMIN_ID):
            return {**_hdr(user_id), "X-Chat-Id": str(chat_id)}

        def token(chat_id):
            return env_conn.profiles[int(chat_id)]["updated_at"]

        def override(chat_id, key=KEY):
            return (env_conn.profiles[int(chat_id)].get("overrides") or {}).get(key)

        def cfg_value(chat_id, key=KEY):
            r = client.get("/api/config", headers=hdr_chat(chat_id))
            assert r.status_code == 200, r.text
            item = next(i for i in r.json()["items"] if i["key"] == key)
            return item.get("value"), r.json().get("updated_at")

        def versions(key, chat_id):
            r = client.get(f"/api/prompts/{key}/versions",
                           headers=hdr_chat(chat_id))
            assert r.status_code == 200, r.text
            return r.json()

        def chat_events(block_id, chat_id):
            return [a for a in journal.activations
                    if a.block_id == block_id and a.scope == "chat"
                    and a.chat_id == chat_id]

        env_conn = conn
        # Save global first (also exercises normal path).
        r = client.post("/api/config", json={"items": [
            {"key": KEY, "value": GLOBAL_1}]}, headers=_hdr(ADMIN_ID))
        check("global_save_200", 200, r.status_code, r.text[:300])
        check("global_value_persisted", GLOBAL_1,
              (cfg_value(CHAT_A)[0] if False else cache.get(KEY)))

        tok0 = token(CHAT_A)
        revs_before = set(journal.revisions)
        events_before = len(chat_events(BLOCK, CHAT_A))
        body1 = {"items": [{"key": KEY, "value": V1}],
                 "updated_at": tok0, "operation_id": "op-1"}
        r1 = client.post("/api/config", json=body1,
                         headers=hdr_chat(CHAT_A))
        body1_json = r1.json() if r1.status_code == 200 else {}
        tok1 = token(CHAT_A)
        view1 = versions(KEY, CHAT_A)
        rev1 = view1.get("effective_revision_id")
        check("chat_v1_save_200_applies", (200, V1, "chat_override"),
              (r1.status_code, override(CHAT_A), view1.get("effective_origin")),
              r1.text[:400])
        check("chat_v1_revision_and_hash",
              (True, True, 1),
              (bool(rev1), view1.get("effective_content_hash") == sha12(V1),
               len(chat_events(BLOCK, CHAT_A)) - events_before))
        revs_after_first = set(journal.revisions)
        events_after_first = len(chat_events(BLOCK, CHAT_A))
        tok_after_first = tok1

        # Exact retry same payload/op id must be idempotent: same response,
        # same server token, no new revision/activation.
        r_retry = client.post("/api/config", json=body1,
                              headers=hdr_chat(CHAT_A))
        view_retry = versions(KEY, CHAT_A)
        check("same_payload_retry_idempotent_same_response",
              (200, True, True),
              (r_retry.status_code, r_retry.json() == body1_json,
               token(CHAT_A) == tok1),
              r_retry.text[:300])
        check("same_payload_retry_no_new_revision_or_event",
              (sorted(revs_after_first), events_after_first, rev1, V1,
               tok_after_first),
              (sorted(set(journal.revisions)),
               len(chat_events(BLOCK, CHAT_A)),
               view_retry.get("effective_revision_id"), override(CHAT_A),
               token(CHAT_A)))

        # Simulated page reload reusing op-1 with changed V2 and fresh token:
        # must not silently skip. Contract returns 409 operation_id_conflict,
        # no write, no revision/event, no token bump.
        body2 = {"items": [{"key": KEY, "value": V2}],
                 "updated_at": tok1, "operation_id": "op-1"}
        r2 = client.post("/api/config", json=body2,
                         headers=hdr_chat(CHAT_A))
        detail2 = (r2.json().get("detail") if r2.status_code == 409
                   else r2.json())
        view2 = versions(KEY, CHAT_A)
        check("reused_op_changed_payload_409_conflict",
              (409, "operation_id_conflict", []),
              (r2.status_code, detail2.get("code"),
               detail2.get("applied")), detail2)
        check("conflict_no_silent_write_or_revision_or_event",
              (V1, rev1, tok_after_first, sorted(revs_after_first),
               events_after_first),
              (override(CHAT_A), view2.get("effective_revision_id"),
               token(CHAT_A), sorted(set(journal.revisions)),
               len(chat_events(BLOCK, CHAT_A))))

        # New page operation id applies V2, creates rev2, preserves history.
        tok2 = token(CHAT_A)
        body3 = {"items": [{"key": KEY, "value": V2}],
                 "updated_at": tok2,
                 "operation_id": "op-page2-unique-1"}
        r3 = client.post("/api/config", json=body3,
                         headers=hdr_chat(CHAT_A))
        view3 = versions(KEY, CHAT_A)
        rev2 = view3.get("effective_revision_id")
        history_rev_ids = {x.get("revision_id")
                           for x in view3.get("revisions") or []}
        check("new_page_op_applies_v2_new_revision",
              (200, V2, rev2 != rev1),
              (r3.status_code, override(CHAT_A), rev2 != rev1),
              r3.text[:300])
        check("new_revision_hash_and_history_preserved",
              (True, True, True, sha12(V2)),
              (rev1 in history_rev_ids and rev2 in history_rev_ids,
               rev1 in set(journal.revisions),
               view3.get("effective_content_hash") == sha12(V2),
               view3.get("effective_content_hash")),
              {"rev1": rev1, "rev2": rev2})
        check("chat_global_layer_unchanged",
              GLOBAL_1, cache.get(KEY))
        # Chat B independent (no override / inherits global).
        view_b = versions(KEY, CHAT_B)
        check("other_chat_isolated", ("global", None),
              (view_b.get("effective_origin"), override(CHAT_B)))

        # Reopen/restart persistence over same durable conn/journal.
        cache2 = ConfigCache(pg=_FakePg(conn), retry_attempts=1,
                             retry_delay=0)
        chat_cache2 = cp_mod.ChatParamsCache(cache2.pg)
        cp_mod.set_chat_params_cache(chat_cache2)
        hc_mod.set_config_cache(cache2)
        client2 = TestClient(create_app(cache2))
        client2.__enter__()
        r_open = client2.get(f"/api/prompts/{KEY}/versions",
                             headers=hdr_chat(CHAT_A))
        view_open = r_open.json()
        cfg_open = client2.get("/api/config", headers=hdr_chat(CHAT_A)).json()
        val_open = next(i for i in cfg_open["items"]
                        if i["key"] == KEY).get("value")
        check("restart_reopen_persists_v2_and_history",
              (200, True, V2, True, True),
              (r_open.status_code,
               view_open.get("effective_revision_id") == rev2,
               val_open,
               rev1 in {x.get("revision_id") for x in
                        view_open.get("revisions") or []},
               rev2 in {x.get("revision_id") for x in
                        view_open.get("revisions") or []}),
              {"effective": view_open.get("effective_revision_id"),
               "rev2": rev2})
        # Restore prior V1 from existing history endpoint; V2 must not vanish
        # from history (journal/audit intact).
        r_restore = client2.post(
            f"/api/prompts/{KEY}/activate",
            json={"revision_id": rev1,
                  "expected_updated_at": token(CHAT_A)},
            headers=hdr_chat(CHAT_A))
        view_rest = versions(KEY, CHAT_A)
        hist_rest = {x.get("revision_id")
                     for x in view_rest.get("revisions") or []}
        check("history_restore_v1_keeps_both_revisions",
              (200, True, V1, True, True),
              (r_restore.status_code,
               (r_restore.json() or {}).get("applied")
               if r_restore.status_code == 200 else False,
               override(CHAT_A), rev1 in hist_rest, rev2 in hist_rest),
              r_restore.text[:300])

        # Global prompt same-op payload conflict as well (no silent skip on
        # global scope): use a second op id and check server value stays.
        glob_tok = client.get("/api/config").json().get("updated_at")
        gbody1 = {"items": [{"key": KEY, "value": GLOBAL_2}],
                  "operation_id": "gop-1"}
        if glob_tok:
            gbody1["updated_at"] = glob_tok
        gr1 = client.post("/api/config", json=gbody1, headers=_hdr(ADMIN_ID))
        gbody2 = {"items": [{"key": KEY, "value": GLOBAL_1}],
                  "operation_id": "gop-1"}
        if glob_tok:
            gbody2["updated_at"] = client.get("/api/config").json().get(
                "updated_at")
        gr2 = client.post("/api/config", json=gbody2, headers=_hdr(ADMIN_ID))
        gdetail = (gr2.json().get("detail") if gr2.status_code == 409
                   else gr2.json())
        check("global_reused_op_changed_payload_409",
              (200, 409, "operation_id_conflict"),
              (gr1.status_code, gr2.status_code, gdetail.get("code")),
              {"r1": gr1.text[:200], "r2": gr2.text[:300]})
        check("global_conflict_keeps_v2_value",
              GLOBAL_2, cache.get(KEY))
        # Chat override still V1 restored and not overwritten by global change.
        check("chat_override_survives_global_change", V1, override(CHAT_A))

    finally:
        try:
            if client2 is not None:
                client2.__exit__(None, None, None)
        except Exception:
            pass
        try:
            if client is not None:
                client.__exit__(None, None, None)
        except Exception:
            pass
        routes_mod._prompt_journal = original_prompt_journal
        prp.default_journal = original_default_journal
        cp_mod.set_chat_params_cache(None)
        hc_mod.set_config_cache(None)
        pr.set_release_policy_active(False)
        pr.set_retired_blocks(())
        pf._HISTORY_FROZEN = False
        pr.reset_cache()
        routes_mod._PROMPT_OP_RESULTS.clear()
        mp.undo()

    result = {
        "task": "SHOP-UNIVERSAL-ACCEPT-F01-RECHECK",
        "kind": "independent-http-api-f01-reload-conflict-probe",
        "date_utc": datetime.now(timezone.utc).isoformat(),
        "candidate": {
            "commit": "d04d56a435767df12dfc498ef97bf93f7f748251",
            "tree": "b199fae45ac18f1dfc5a1cadf2341784647e5932",
            "version": "2.58.352",
        },
        "checks_total": len(checks),
        "checks_passed": sum(1 for c in checks if c["ok"]),
        "checks_failed": sum(1 for c in checks if not c["ok"]),
        "failed_checks": [c["name"] for c in checks if not c["ok"]],
        "checks": checks,
        "all_pass": all(c["ok"] for c in checks),
        "surface": "real FastAPI app/routes/ConfigCache/ChatParams/prompt registry/journal; "
                   "in-memory PostgreSQL boundary + Telegram initData simulated; local isolated stand",
    }
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    print(json.dumps({k: result[k] for k in (
        "checks_total", "checks_passed", "checks_failed", "failed_checks",
        "all_pass")}, ensure_ascii=False))
    return 0 if result["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
