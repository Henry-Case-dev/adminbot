import datetime, json, sqlite3, sys

APP_DIR = "/var/www/admin_bot"
sys.path.insert(0, APP_DIR)

con = sqlite3.connect("file:local_database.db?mode=ro", uri=True, timeout=10)
con.row_factory = sqlite3.Row
cur = con.cursor()


def rows(sql, params=()):
    return [dict(r) for r in cur.execute(sql, params).fetchall()]


def scalar(sql, params=()):
    return cur.execute(sql, params).fetchone()[0]


def parse_json(raw):
    try:
        v = json.loads(raw) if raw else {}
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def norm_dir(r, moderation=False):
    targets = parse_json(r.get("targets_json"))
    kind = targets.get("kind")
    cap = targets.get("capability")
    if moderation and kind is None:
        kind = "moderation_deferred"
    out = {
        "directive_id": r["directive_id"],
        "owner_user_id": r["owner_user_id"],
        "chat_id": r["chat_id"],
        "scope_key": r["scope_key"],
        "order_id": r["order_id"],
        "obligation_id": r["obligation_id"],
        "grant_id": r["grant_id"],
        "plan_hash": r["plan_hash"],
        "revision": r["revision"],
        "generation": r["generation"],
        "state": r["state"],
        "kind": kind,
        "capability": cap,
        "chat_id": r["chat_id"],
        "deferred_reason": targets.get("deferred_reason"),
        "expires_at": r["expires_at"],
        "next_due_at": r["next_due_at"],
        "indefinite": bool(r["indefinite"]),
        "run_count": r["run_count"],
        "event_counter": r["event_counter"],
        "target_user_id": targets.get("target_user_id"),
        "target_username": targets.get("target_username"),
        "effect_state": r["effect_state"],
        "reconcile_state": r["reconcile_state"],
        "updated_at": r["updated_at"],
    }
    if moderation:
        out.update({
            "reason": r["reason"],
            "logical_end": targets.get("logical_end"),
            "target_user_id": targets.get("target_user_id"),
            "target_username": targets.get("target_username"),
            "vote_id": targets.get("vote_id"),
        })
    return out


all_dirs = rows("SELECT * FROM action_directives ORDER BY directive_id")
active_dirs = [d for d in all_dirs if d["state"] == "active"]
mod_dirs = [
    norm_dir(d, moderation=True)
    for d in active_dirs
    if parse_json(d.get("targets_json")).get("kind") == "moderation_deferred"
]

effect_rows = rows(
    "SELECT effect_kind, state, COUNT(*) AS n FROM obligation_effects "
    "GROUP BY effect_kind, state ORDER BY effect_kind, state"
)
orders_status = rows(
    "SELECT status, financial_state, COUNT(*) AS n FROM shop_orders "
    "GROUP BY status, financial_state ORDER BY status, financial_state"
)
votes_state = rows(
    "SELECT kind, state, COUNT(*) AS n FROM shop_votes "
    "GROUP BY kind, state ORDER BY kind, state"
)

orders_related = rows(
    "SELECT order_id, product_key, buyer_user_id, chat_id, status, financial_state, "
    "version, payment_charge_id, execution_ref, failure_reason, updated_at "
    "FROM shop_orders WHERE order_id=?",
    ("ad403a76eb6b7b47a2e2425df4504098",),
)
votes_related = rows(
    "SELECT vote_id, kind, order_id, state, execution_ref, failure_reason, "
    "policy_hash, result_json, updated_at "
    "FROM shop_votes WHERE vote_id=?",
    ("235506abaff844579b648dc51417decb",),
)

# Schema/pin facts
try:
    from services.shop_store import SHOP_SCHEMA_VERSION
except Exception as exc:
    SHOP_SCHEMA_VERSION = f"ERR:{type(exc).__name__}:{exc}"
try:
    from services.shop_votes import SHOP_VOTES_SCHEMA_VERSION
except Exception as exc:
    SHOP_VOTES_SCHEMA_VERSION = f"ERR:{type(exc).__name__}:{exc}"
try:
    from config.settings import APP_VERSION
except Exception as exc:
    APP_VERSION = f"ERR:{type(exc).__name__}:{exc}"
try:
    import services.prompt_registry as pr
    prompts = {
        "factory_set_sha256_12": pr.FACTORY_SET_SHA256_12,
        "factory_set_sha256_full": pr.factory_set_fingerprint(),
        "seal_integrity": pr.seal_integrity(),
    }
except Exception as exc:
    prompts = {"error": f"{type(exc).__name__}: {exc}"}

sm = cur.execute("SELECT COUNT(*), MAX(version) FROM schema_migrations").fetchone()
cur_tables = [r[0] for r in cur.execute(
    "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
out = {
    "app_version": str(APP_VERSION),
    "captured_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "counts": {
        "ballots": scalar("SELECT COUNT(*) FROM shop_vote_ballots"),
        "directives_active": len(active_dirs),
        "directives_total": len(all_dirs),
        "orders": scalar("SELECT COUNT(*) FROM shop_orders"),
        "votes": scalar("SELECT COUNT(*) FROM shop_votes"),
    },
    "directives_active": [norm_dir(d) for d in active_dirs],
    "directives_moderation": mod_dirs,
    "obligation_effects": effect_rows,
    "orders_status": orders_status,
    "orders_related": orders_related,
    "prompts": prompts,
    "schema": {
        "mca_incidents_columns": len(cur.execute("PRAGMA table_info(mca_incidents)").fetchall()),
        "schema_migrations_count": sm[0],
        "schema_migrations_max": sm[1],
        "shop_runtime_cursors": "shop_runtime_cursors" in cur_tables,
        "shop_schema_version_const": SHOP_SCHEMA_VERSION,
        "shop_votes_schema_version_const": SHOP_VOTES_SCHEMA_VERSION,
        "tg_chat_membership_rows": scalar("SELECT COUNT(*) FROM tg_chat_membership"),
        "user_version": scalar("PRAGMA user_version"),
        "table_count": len([t for t in cur_tables if not t.startswith("sqlite_")]),
    },
    "votes_related": votes_related,
    "votes_state": votes_state,
}
print(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
