# -*- coding: utf-8 -*-
"""VMQ-TIME-05 read-only SQL analysis on the pinned 2.58.225 snapshot.

No product code, no writes, no LLM/Telegram/deploy.  Opens the snapshot with
mode=ro + query_only=ON and emits compact JSON/CSV evidence.
"""
import csv
import datetime as dt
import json
import os
import sqlite3
import time
from collections import Counter

DB = r"C:\Users\main\.config\opencode\WorkspaceData\accept\p0-hc\snapshot-2.58.225.db"
CHAT = -1002661910336
HALF_LIFE = 60.0          # GRAPH_TIME_DECAY_HALF_LIFE_DAYS factory default
FLOOR = 0.1               # GRAPH_TIME_DECAY_FLOOR factory default
QUOTA = 50                # GRAPH_FACTS_PER_USER_QUOTA factory default
LIMIT = 10                # GRAPH_RAG_FACTS_LIMIT effective (pinned config)
TOKEN = "\u044d\u0442\u043e"  # neutral high-frequency token, used only for FTS/density probes
OUT = os.path.dirname(os.path.abspath(__file__))

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
con.row_factory = sqlite3.Row
con.execute("PRAGMA query_only=ON")


def q(sql, params=()):
    t0 = time.time()
    rows = [dict(r) for r in con.execute(sql, params).fetchall()]
    return rows, round(time.time() - t0, 2)


def one(sql, params=()):
    rows, sec = q(sql, params)
    return (rows[0] if rows else {}), sec


def scalar(sql, params=()):
    row = con.execute(sql, params).fetchone()
    return row[0] if row else None


def year(ts):
    if ts is None:
        return None
    return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).year


def pctl(values, p):
    if not values:
        return None
    s = sorted(values)
    k = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return s[k]


def hist(rows, col, total=None):
    """rows already GROUP BY year and carry COUNT(*) AS c."""
    t = total if total is not None else sum(int(r["c"]) for r in rows)
    out = []
    for r in sorted(rows, key=lambda x: (x[col] is None, x[col])):
        y = r[col]
        c = int(r["c"])
        out.append({"year": y, "count": c,
                    "share_of_total": round(c / t, 6) if t else None})
    return out


result = {
    "schema": "vmq-time05-sql-analysis-1",
    "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    "snapshot": {
        "path": DB,
        "sha256": "b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7",
        "size_bytes": 4721844224,
        "read_mode": "file:...?mode=ro; PRAGMA query_only=ON",
        "schema_user_version": None,
        "journal_mode": None,
        "quick_check": "ok (separate run, 116.6 s)",
    },
    "chat_id": CHAT,
    "code_anchor": {
        "release": "2.58.225",
        "sha": "1b7d43333b5be8fcbceff2fc82ff8436e5947e9d",
        "note": "predeploy snapshot of production 2.58.225; code refs read from the same release tree",
    },
    "settings_defaults_used": {
        "GRAPH_TIME_DECAY_HALF_LIFE_DAYS": HALF_LIFE,
        "GRAPH_TIME_DECAY_FLOOR": FLOOR,
        "GRAPH_FACTS_PER_USER_QUOTA": QUOTA,
        "GRAPH_RAG_FACTS_LIMIT": LIMIT,
        "effective_override_note": "pinned effective-config.json exposes only selected flags; runtime hot overrides for these limits are not in the SQLite snapshot",
    },
    "queries": {},
}

# ── 0. snapshot identity ────────────────────────────────────────────────────
result["snapshot"]["schema_user_version"] = scalar("PRAGMA user_version")
result["snapshot"]["journal_mode"] = scalar("PRAGMA journal_mode")
r, sec = one("SELECT MAX(timestamp) AS as_of FROM smart_messages WHERE chat_id = ?", (CHAT,))
AS_OF = int(r["as_of"])
result["snapshot"]["as_of_ts"] = AS_OF
result["snapshot"]["as_of_utc"] = dt.datetime.fromtimestamp(AS_OF, dt.timezone.utc).isoformat()
result["queries"]["as_of"] = {
    "sql": "SELECT MAX(timestamp) AS as_of FROM smart_messages WHERE chat_id = ?",
    "sec": sec,
}

# ── 1. counts / provenance ──────────────────────────────────────────────────
r, sec = one("SELECT COUNT(*) c, MIN(timestamp) mn, MAX(timestamp) mx FROM smart_messages WHERE chat_id = ?", (CHAT,))
counts = {"smart_messages": r}
r, sec = one("SELECT COUNT(*) c FROM graph_facts WHERE chat_id = ?", (CHAT,))
counts["graph_facts"] = r
r, sec = q("SELECT status, COUNT(*) c FROM graph_facts WHERE chat_id = ? GROUP BY status", (CHAT,))
counts["graph_facts_by_status"] = {x["status"]: x["c"] for x in r}
r, sec = q("SELECT origin, COUNT(*) c FROM graph_facts WHERE chat_id = ? GROUP BY origin", (CHAT,))
counts["graph_facts_by_origin"] = {x["origin"]: x["c"] for x in r}
r, sec = one("SELECT COUNT(*) c FROM graph_facts_fts")
counts["graph_facts_fts"] = r
r, sec = one("SELECT COUNT(*) c FROM smart_messages_fts")
counts["smart_messages_fts"] = r
r, sec = one("SELECT COUNT(*) c FROM graph_facts_vec_rowids")
counts["graph_facts_vec_rowids"] = r
r, sec = one("SELECT COUNT(*) c FROM smart_archive_rowids")
counts["smart_archive_rowids"] = r
r, sec = one("SELECT COUNT(*) c FROM smart_archive_facts")
counts["smart_archive_facts"] = r
r, sec = one("SELECT COUNT(*) c FROM mca_episodes WHERE chat_id = ?", (CHAT,))
counts["mca_episodes"] = r
r, sec = one("SELECT COUNT(*) c FROM mca_experience_episodes")
counts["mca_experience_episodes"] = r
r, sec = one("SELECT COUNT(*) c FROM nodes WHERE chat_id = ?", (CHAT,))
counts["nodes"] = r
r, sec = one("SELECT COUNT(*) c FROM edges WHERE chat_id = ?", (CHAT,))
counts["edges"] = r
r, sec = one("SELECT COUNT(*) c FROM protected_facts WHERE chat_id = ?", (CHAT,))
counts["protected_facts"] = r
r, sec = one("SELECT COUNT(*) c FROM users_meta WHERE chat_id = ?", (CHAT,))
counts["users_meta"] = r
result["counts"] = counts

r, sec = one("""
    SELECT
      SUM(target_user IS NOT NULL) target_user,
      SUM(subject_ref_id IS NOT NULL) subject_ref_id,
      SUM(speaker_author_id IS NOT NULL) speaker_author_id,
      SUM(tg_message_id IS NOT NULL) tg_message_id,
      SUM(source_ids IS NOT NULL) source_ids,
      SUM(subject_ref_id IS NOT NULL AND target_user IS NULL) ref_without_name,
      COUNT(*) total
    FROM graph_facts WHERE chat_id = ?
""", (CHAT,))
result["provenance"] = r
result["queries"]["provenance"] = {"sql": "see provenance block", "sec": sec}

r, sec = q("""
    SELECT origin,
           SUM(tg_message_id IS NOT NULL) tg_message_id,
           SUM(source_ids IS NOT NULL) source_ids,
           COUNT(*) total
    FROM graph_facts WHERE chat_id = ? GROUP BY origin ORDER BY total DESC
""", (CHAT,))
result["provenance_by_origin"] = r

# ── 2. G1 year histograms ──────────────────────────────────────────────────
Y = "CAST(strftime('%Y', COALESCE(NULLIF(message_timestamp,0), created_at), 'unixepoch') AS INT)"
Y_MSG = "CAST(strftime('%Y', message_timestamp, 'unixepoch') AS INT)"
Y_CRE = "CAST(strftime('%Y', created_at, 'unixepoch') AS INT)"
Y_LC = "CAST(strftime('%Y', last_confirmed_at, 'unixepoch') AS INT)"

series = {}
r, sec = q(f"SELECT {Y_MSG} y, COUNT(*) c FROM graph_facts WHERE chat_id = ? GROUP BY y ORDER BY y", (CHAT,))
series["graph_facts_message_timestamp"] = hist(r, "y")
r, sec = q(f"SELECT {Y} y, COUNT(*) c FROM graph_facts WHERE chat_id = ? GROUP BY y ORDER BY y", (CHAT,))
series["graph_facts_rag_ts"] = hist(r, "y")
r, sec = q(f"SELECT {Y_CRE} y, COUNT(*) c FROM graph_facts WHERE chat_id = ? GROUP BY y ORDER BY y", (CHAT,))
series["graph_facts_created_at"] = hist(r, "y")
r, sec = q(f"SELECT {Y_LC} y, COUNT(*) c FROM graph_facts WHERE chat_id = ? GROUP BY y ORDER BY y", (CHAT,))
series["graph_facts_last_confirmed_at"] = hist(r, "y")
r, sec = q(f"SELECT {Y} y, COUNT(*) c FROM graph_facts WHERE chat_id = ? AND status='confirmed' GROUP BY y ORDER BY y", (CHAT,))
series["graph_facts_confirmed_rag_ts"] = hist(r, "y")
r, sec = q(f"SELECT {Y_MSG} y, COUNT(*) c FROM graph_facts WHERE chat_id = ? AND origin='history_import' GROUP BY y ORDER BY y", (CHAT,))
series["graph_facts_history_import_message_ts"] = hist(r, "y")
r, sec = q(f"SELECT {Y_MSG} y, COUNT(*) c FROM graph_facts WHERE chat_id = ? AND origin!='history_import' AND message_timestamp IS NOT NULL GROUP BY y ORDER BY y", (CHAT,))
series["graph_facts_non_import_message_ts"] = hist(r, "y")
r, sec = q("SELECT CAST(strftime('%Y', timestamp, 'unixepoch') AS INT) y, COUNT(*) c FROM smart_messages WHERE chat_id = ? GROUP BY y ORDER BY y", (CHAT,))
series["smart_messages_timestamp"] = hist(r, "y")
r, sec = q("SELECT CAST(strftime('%Y', event_start_ts, 'unixepoch') AS INT) y, COUNT(*) c FROM mca_episodes WHERE chat_id = ? GROUP BY y ORDER BY y", (CHAT,))
series["mca_episodes_event_start_ts"] = hist(r, "y")
r, sec = q("SELECT CAST(strftime('%Y', discovered_at, 'unixepoch') AS INT) y, COUNT(*) c FROM mca_episodes WHERE chat_id = ? GROUP BY y ORDER BY y", (CHAT,))
series["mca_episodes_discovered_at"] = hist(r, "y")
r, sec = q("SELECT CAST(strftime('%Y', created_at, 'unixepoch') AS INT) y, COUNT(*) c FROM mca_experience_episodes GROUP BY y ORDER BY y")
series["mca_experience_episodes_created_at"] = hist(r, "y")
r, sec = q("SELECT CAST(substr(last_updated,1,4) AS INT) y, COUNT(*) c FROM edges WHERE chat_id = ? GROUP BY y ORDER BY y", (CHAT,))
series["edges_last_updated"] = hist(r, "y")
r, sec = q("SELECT CAST(strftime('%Y', window_from, 'unixepoch') AS INT) y, COUNT(*) c FROM summary_source_windows WHERE chat_id = ? GROUP BY y ORDER BY y", (CHAT,))
series["summary_source_windows_from"] = hist(r, "y")

result["g1"] = {
    "series": series,
    "graph_facts_total": counts["graph_facts"]["c"],
    "graph_facts_null_message_timestamp": None,
    "rag_ts_2026": None,
    "rag_ts_2026_share": None,
    "message_ts_2026_share": None,
    "old_2022_2025_facts": None,
}
r, sec = one("SELECT SUM(message_timestamp IS NULL) c FROM graph_facts WHERE chat_id = ?", (CHAT,))
result["g1"]["graph_facts_null_message_timestamp"] = r["c"]
by_rag = {x["year"]: x["count"] for x in series["graph_facts_rag_ts"]}
by_msg = {x["year"]: x["count"] for x in series["graph_facts_message_timestamp"]}
total = counts["graph_facts"]["c"]
result["g1"]["rag_ts_2026"] = by_rag.get(2026, 0)
result["g1"]["rag_ts_2026_share"] = round(by_rag.get(2026, 0) / total, 6)
result["g1"]["message_ts_2026_share"] = round(by_msg.get(2026, 0) / total, 6)
result["g1"]["old_2022_2025_facts"] = sum(by_rag.get(y, 0) for y in (2022, 2023, 2024, 2025))
result["queries"]["g1"] = {
    "sql_year_expr": Y,
    "sql_message_year_expr": Y_MSG,
    "note": "rag_ts = COALESCE(message_timestamp, created_at) matches _search_graph_facts docstring at 2.58.225",
}

# ── 3. decay / freshness / quota ───────────────────────────────────────────
facts, sec = q("""
    SELECT id, weight, status, last_confirmed_at, message_timestamp, created_at,
           target_user, subject_ref_id, importance, expires_at, origin
    FROM graph_facts WHERE chat_id = ? AND status = 'confirmed'
""", (CHAT,))
result["queries"]["decay_facts_load"] = {"sec": sec, "rows": len(facts)}

ages, weffs, factors = [], [], []
floor_hits = 0
cf_ages, cf_weffs, cf_floor = [], [], 0
for f in facts:
    w = float(f["weight"] or 0.5)
    lc = f["last_confirmed_at"] or AS_OF
    age = max(0.0, (AS_OF - int(lc)) / 86400.0)
    factor = 0.5 ** (age / HALF_LIFE)
    weff = max(FLOOR, w * factor)
    ages.append(age); factors.append(factor); weffs.append(weff)
    if abs(weff - FLOOR) < 1e-12:
        floor_hits += 1
    rag_ts = f["message_timestamp"] or f["created_at"] or AS_OF
    cage = max(0.0, (AS_OF - int(rag_ts)) / 86400.0)
    cfactor = 0.5 ** (cage / HALF_LIFE)
    cweff = max(FLOOR, w * cfactor)
    cf_ages.append(cage); cf_weffs.append(cweff)
    if abs(cweff - FLOOR) < 1e-12:
        cf_floor += 1

top100_w = {f["id"] for f in sorted(facts, key=lambda x: (-float(x["weight"] or 0), -int(x["id"])))[:100]}
top100_eff = {f["id"] for f in sorted(facts, key=lambda x: (-max(FLOOR, float(x["weight"] or 0) * (0.5 ** (max(0.0, (AS_OF - int(x["last_confirmed_at"] or AS_OF)) / 86400.0) / HALF_LIFE))), -int(x["id"])))[:100]}
top100_cf = {f["id"] for f in sorted(facts, key=lambda x: (-max(FLOOR, float(x["weight"] or 0) * (0.5 ** (max(0.0, (AS_OF - int(x["message_timestamp"] or x["created_at"] or AS_OF)) / 86400.0) / HALF_LIFE))), -int(x["id"])))[:100]}

result["decay"] = {
    "basis": "last_confirmed_at (code at 2.58.225, operative policy only)",
    "now_ts": AS_OF,
    "half_life_days": HALF_LIFE,
    "floor": FLOOR,
    "facts_confirmed": len(facts),
    "created_at_range_utc": [
        dt.datetime.fromtimestamp(min(int(f["created_at"]) for f in facts), dt.timezone.utc).isoformat(),
        dt.datetime.fromtimestamp(max(int(f["created_at"]) for f in facts), dt.timezone.utc).isoformat(),
    ],
    "last_confirmed_at_range_utc": [
        dt.datetime.fromtimestamp(min(int(f["last_confirmed_at"] or f["created_at"]) for f in facts), dt.timezone.utc).isoformat(),
        dt.datetime.fromtimestamp(max(int(f["last_confirmed_at"] or f["created_at"]) for f in facts), dt.timezone.utc).isoformat(),
    ],
    "age_days": {"min": round(min(ages), 2), "p10": round(pctl(ages, 10), 2),
                 "p50": round(pctl(ages, 50), 2), "p90": round(pctl(ages, 90), 2),
                 "max": round(max(ages), 2)},
    "decay_factor": {"min": round(min(factors), 4), "p10": round(pctl(factors, 10), 4),
                     "p50": round(pctl(factors, 50), 4), "p90": round(pctl(factors, 90), 4),
                     "max": round(max(factors), 4)},
    "w_eff": {"min": round(min(weffs), 4), "p10": round(pctl(weffs, 10), 4),
              "p50": round(pctl(weffs, 50), 4), "p90": round(pctl(weffs, 90), 4),
              "max": round(max(weffs), 4)},
    "floor_hits": floor_hits,
    "floor_share": round(floor_hits / len(facts), 6),
    "top100_weight_vs_weff_overlap": len(top100_w & top100_eff),
    "counterfactual_message_date_basis": {
        "note": "NOT the code basis; shows what the same formula would do if aged from rag_ts",
        "floor_hits": cf_floor,
        "floor_share": round(cf_floor / len(facts), 6),
        "top100_weight_vs_cf_overlap": len(top100_w & top100_cf),
        "age_days_p50": round(pctl(cf_ages, 50), 2),
    },
    "policy_note": "at 2.58.225 _effective_weight applies decay only for policy='operative'; historical/auto return weight unchanged (summary_memory.py:1141-1177)",
}

# freshness bonus: eligibility only; code path inactive on direct RAG
eligible_fresh = sum(1 for f in facts if (AS_OF - int(f["message_timestamp"] or f["created_at"] or AS_OF)) < 365 * 86400)
result["freshness_bonus"] = {
    "constant": 12.0,
    "code": "mca_retrieval_context.py:484,1407; applied only when sent_at and not no_age_bias",
    "direct_rag": "inactive: preserve_channel_order=True (direct_chat_service.py:15417) bypasses typed_rank_score",
    "episode_path": "inactive: no_age_bias=True (direct_chat_service.py:11192)",
    "eligible_facts_within_365d": eligible_fresh,
    "eligible_share": round(eligible_fresh / len(facts), 6),
    "verdict": "REJECTED as active mechanism on the measured direct/episode paths; eligibility is counterfactual",
}

# quota
quota_rows, sec = q("""
    SELECT target_user,
           COUNT(*) total,
           SUM(status='confirmed' AND (expires_at IS NULL OR expires_at > ?)) active_confirmed
    FROM graph_facts
    WHERE chat_id = ? AND target_user IS NOT NULL
    GROUP BY target_user ORDER BY active_confirmed DESC
""", (AS_OF, CHAT))
ref_rows, sec = q("""
    SELECT subject_ref_id,
           COUNT(*) total,
           SUM(status='confirmed' AND (expires_at IS NULL OR expires_at > ?)) active_confirmed
    FROM graph_facts
    WHERE chat_id = ? AND subject_ref_id IS NOT NULL
    GROUP BY subject_ref_id ORDER BY active_confirmed DESC
""", (AS_OF, CHAT))
r, sec = one("SELECT SUM(status='archived_fact') c FROM graph_facts WHERE chat_id = ?", (CHAT,))
archived = r["c"]
r, sec = one("SELECT SUM(expires_at IS NOT NULL AND expires_at <= ?) c FROM graph_facts WHERE chat_id = ?", (AS_OF, CHAT))
expired = r["c"]
result["quota"] = {
    "quota": QUOTA,
    "target_user_groups": len(quota_rows),
    "target_user_max_active": quota_rows[0]["active_confirmed"] if quota_rows else 0,
    "target_user_groups_ge_50": sum(1 for x in quota_rows if (x["active_confirmed"] or 0) >= QUOTA),
    "target_user_groups_ge_40": sum(1 for x in quota_rows if (x["active_confirmed"] or 0) >= 40),
    "subject_ref_groups": len(ref_rows),
    "subject_ref_max_active": ref_rows[0]["active_confirmed"] if ref_rows else 0,
    "subject_ref_groups_ge_50": sum(1 for x in ref_rows if (x["active_confirmed"] or 0) >= QUOTA),
    "archived_fact_rows": archived,
    "expired_confirmed_rows_at_as_of": expired,
    "protected_facts": counts["protected_facts"]["c"],
    "verdict": "quota is not a binding boundary on this snapshot: 0 target_user groups reach 50 active confirmed facts and there are 0 archived_fact rows",
}

# ── 4. profile selection ───────────────────────────────────────────────────
def rag_year(f):
    return year(f["message_timestamp"] or f["created_at"])


def valid_now(f):
    return f["status"] == "confirmed" and (f["expires_at"] is None or int(f["expires_at"]) > AS_OF)


def top_years(rows, n=10):
    return [rag_year(f) for f in rows[:n]]


by_ref = {}
for f in facts:
    if f["subject_ref_id"] is not None:
        by_ref.setdefault(f["subject_ref_id"], []).append(f)

profile = {"subject_ref_groups_ge_10_active": 0, "operative_all_2026": 0,
           "whole_all_2026": 0, "historical_multiperiod_ge_2_years": 0,
           "distinct_year_counts_historical": {}, "examples": []}
for ref, group in sorted(by_ref.items(), key=lambda kv: -len(kv[1])):
    active = [f for f in group if valid_now(f)]
    if len(active) < 10:
        continue
    profile["subject_ref_groups_ge_10_active"] += 1
    op = sorted(active, key=lambda f: (-float(f["weight"] or 0), -int(f["created_at"] or 0), -int(f["id"])))
    op_years = top_years(op)
    whole = sorted(active, key=lambda f: (-int(valid_now(f)), -float(f["weight"] or 0), -(int(f["message_timestamp"] or f["created_at"] or 0)), -int(f["id"])))
    wh_years = top_years(whole)
    if all(y == 2026 for y in op_years):
        profile["operative_all_2026"] += 1
    if all(y == 2026 for y in wh_years):
        profile["whole_all_2026"] += 1
    # historical multiperiod: 5 person + 5 unattributed (year quota 1/year)
    person = sorted(active, key=lambda f: (-int(valid_now(f)), -float(f["weight"] or 0), -(int(f["message_timestamp"] or f["created_at"] or 0)), -int(f["id"])))[:5]
    extra_pool = [f for f in facts if f["id"] not in {x["id"] for x in person}]
    extra = sorted(extra_pool, key=lambda f: (-int(valid_now(f)), -float(f["weight"] or 0), -(int(f["message_timestamp"] or f["created_at"] or 0)), -int(f["id"])))
    seen_year = Counter()
    extra_sel = []
    for f in extra:
        y = rag_year(f)
        if seen_year[y] < 1:
            extra_sel.append(f); seen_year[y] += 1
        if len(extra_sel) >= 5:
            break
    hist_years = top_years(person + extra_sel)
    d = len(set(hist_years))
    profile["distinct_year_counts_historical"][d] = profile["distinct_year_counts_historical"].get(d, 0) + 1
    if d >= 2:
        profile["historical_multiperiod_ge_2_years"] += 1
    if len(profile["examples"]) < 3:
        profile["examples"].append({"subject_ref_id": ref, "active": len(active),
                                    "operative_years": op_years, "whole_years": wh_years,
                                    "historical_years": hist_years})

# legacy target_user groups
by_name = {}
for f in facts:
    if f["target_user"]:
        by_name.setdefault(f["target_user"], []).append(f)
legacy = {"groups_ge_10_active": 0, "operative_all_2026": 0, "whole_all_2026": 0, "examples": []}
for name, group in sorted(by_name.items(), key=lambda kv: -len(kv[1])):
    active = [f for f in group if valid_now(f)]
    if len(active) < 10:
        continue
    legacy["groups_ge_10_active"] += 1
    op = sorted(active, key=lambda f: (-float(f["weight"] or 0), -int(f["created_at"] or 0), -int(f["id"])))
    wh = sorted(active, key=lambda f: (-int(valid_now(f)), -float(f["weight"] or 0), -(int(f["message_timestamp"] or f["created_at"] or 0)), -int(f["id"])))
    oy, wy = top_years(op), top_years(wh)
    if all(y == 2026 for y in oy):
        legacy["operative_all_2026"] += 1
    if all(y == 2026 for y in wy):
        legacy["whole_all_2026"] += 1
    if len(legacy["examples"]) < 3:
        legacy["examples"].append({"active": len(active), "operative_years": oy, "whole_years": wy})

result["profile"] = {"subject_ref": profile, "legacy_target_user": legacy,
                     "note": "old imported facts carry message_timestamp 2022-2025 but no subject_ref_id/target_user; whole scope therefore stays 2026 for attributed people"}

# ── 5. FTS probes ──────────────────────────────────────────────────────────
r, sec = one("SELECT COUNT(*) c FROM graph_facts_fts JOIN graph_facts g ON g.id=graph_facts_fts.rowid WHERE graph_facts_fts MATCH ? AND g.chat_id = ?", (TOKEN, CHAT))
graph_fts_total = r["c"]
r, sec = q(f"SELECT {Y} y, COUNT(*) c FROM graph_facts_fts JOIN graph_facts g ON g.id=graph_facts_fts.rowid WHERE graph_facts_fts MATCH ? AND g.chat_id = ? GROUP BY y ORDER BY y", (TOKEN, CHAT))
graph_fts_hist = hist(r, "y")
r, sec = one("SELECT COUNT(*) c FROM smart_messages_fts JOIN smart_messages m ON m.id=smart_messages_fts.rowid WHERE smart_messages_fts MATCH ? AND m.chat_id = ?", (TOKEN, CHAT))
msg_fts_total = r["c"]
r, sec = q("SELECT CAST(strftime('%Y', m.timestamp, 'unixepoch') AS INT) y, COUNT(*) c FROM smart_messages_fts JOIN smart_messages m ON m.id=smart_messages_fts.rowid WHERE smart_messages_fts MATCH ? AND m.chat_id = ? GROUP BY y ORDER BY y", (TOKEN, CHAT))
msg_fts_hist = hist(r, "y")
result["fts"] = {
    "token": "neutral high-frequency token (not an acceptance query; no text emitted)",
    "graph_facts_fts_rows": counts["graph_facts_fts"]["c"],
    "smart_messages_fts_rows": counts["smart_messages_fts"]["c"],
    "graph_facts_token_hits": graph_fts_total,
    "graph_facts_token_years": graph_fts_hist,
    "smart_messages_token_hits": msg_fts_total,
    "smart_messages_token_years": msg_fts_hist,
    "year_filter_in_code": "none in search_messages_fts (database.py:9463-9535); year only via optional since_ts/until_ts from the request",
}

# ── 6. episodes ────────────────────────────────────────────────────────────
r, sec = q("SELECT mapping_status, COUNT(*) c FROM mca_episodes WHERE chat_id = ? GROUP BY mapping_status", (CHAT,))
ep_status = {x["mapping_status"]: x["c"] for x in r}
ep_counts, sec = one("SELECT SUM(message_keys_json != '[]') keys_nonempty, SUM(claims_json != '[]') claims_nonempty, SUM(participants_json != '[]') participants_nonempty, COUNT(*) total FROM mca_episodes WHERE chat_id = ?", (CHAT,))
result["episodes"] = {
    "total": counts["mca_episodes"]["c"],
    "years_event_start": series["mca_episodes_event_start_ts"],
    "mapping_status": ep_status,
    "message_keys_nonempty": ep_counts["keys_nonempty"],
    "claims_nonempty": ep_counts["claims_nonempty"],
    "participants_nonempty": ep_counts["participants_nonempty"],
    "story_episode_links": scalar("SELECT COUNT(*) FROM mca_story_episode_links"),
    "experience_episodes": counts["mca_experience_episodes"]["c"],
    "note": "episode pool is old-heavy but small (212 for 2.09M messages); all rows are mapping_status=unmapped",
}

# ── 7. Летописец density windows / graph slice ─────────────────────────────
buckets, sec = q("SELECT timestamp/1800 AS b, COUNT(*) c FROM smart_messages WHERE chat_id = ? GROUP BY b ORDER BY c DESC LIMIT 20", (CHAT,))
bucket_stats, sec2 = one("SELECT COUNT(*) buckets, MAX(c) mx, AVG(c) avg FROM (SELECT timestamp/1800 b, COUNT(*) c FROM smart_messages WHERE chat_id = ? GROUP BY b)", (CHAT,))
top3_share, sec3 = one("SELECT SUM(c) s FROM (SELECT timestamp/1800 b, COUNT(*) c FROM smart_messages WHERE chat_id = ? GROUP BY b ORDER BY c DESC LIMIT 3)", (CHAT,))
top_bucket_years = [year(int(x["b"]) * 1800) for x in buckets[:10]]
result["lore_density"] = {
    "all_messages_30min_buckets": bucket_stats["buckets"],
    "max_bucket_messages": bucket_stats["mx"],
    "avg_bucket_messages": round(bucket_stats["avg"], 2),
    "top3_bucket_message_share": round((top3_share["s"] or 0) / counts["smart_messages"]["c"], 6),
    "top10_bucket_years": top_bucket_years,
    "top20": [{"bucket_start_utc": dt.datetime.fromtimestamp(int(x["b"]) * 1800, dt.timezone.utc).isoformat(), "messages": x["c"]} for x in buckets],
}

# exact-ish density probe on the neutral token, same stride algorithm as lore_dense_dialogs
stride = max(1, -(-msg_fts_total // 300))
r, sec = q("""
    WITH hits AS (
      SELECT m.id AS id, m.timestamp AS timestamp,
             ROW_NUMBER() OVER (ORDER BY m.timestamp ASC, m.id ASC) AS rn
      FROM smart_messages m
      WHERE m.chat_id = ? AND m.id IN
        (SELECT rowid FROM smart_messages_fts WHERE smart_messages_fts MATCH ?)
    )
    SELECT id, timestamp FROM hits WHERE rn % ? = 0 ORDER BY timestamp ASC, id ASC LIMIT ?
""", (CHAT, TOKEN, stride, 300))
hit_ts = [int(x["timestamp"]) for x in r]
hits_bucket = Counter(ts // 1800 for ts in hit_ts)
top3 = sorted(hits_bucket.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
exact_buckets, sec_exact = q("""
    SELECT timestamp/1800 AS b, COUNT(*) c
    FROM smart_messages
    WHERE chat_id = ? AND id IN
      (SELECT rowid FROM smart_messages_fts WHERE smart_messages_fts MATCH ?)
    GROUP BY b ORDER BY c DESC LIMIT 5
""", (CHAT, TOKEN))
result["lore_density"]["token_probe"] = {
    "token_hits": msg_fts_total,
    "stride": stride,
    "sampled_hits": len(hit_ts),
    "sampled_years": dict(sorted(Counter(year(ts) for ts in hit_ts).items(), key=lambda kv: (kv[0] is None, kv[0]))),
    "stride_top3_windows": [{"start_utc": dt.datetime.fromtimestamp(b * 1800, dt.timezone.utc).isoformat(),
                             "hits": c, "year": year(b * 1800)} for b, c in top3],
    "exact_top5_windows": [{"start_utc": dt.datetime.fromtimestamp(int(x["b"]) * 1800, dt.timezone.utc).isoformat(),
                            "hits": x["c"], "year": year(int(x["b"]) * 1800)} for x in exact_buckets],
    "note": "neutral-token structural probe, not the acceptance topic; exact density is measured separately from the code's stride sample",
}

# lore_graph_slice: first 2000 nodes by id
first_nodes, sec = q("SELECT id FROM nodes WHERE chat_id = ? ORDER BY id LIMIT 2000", (CHAT,))
ids = [x["id"] for x in first_nodes]
placeholders = ",".join("?" * len(ids))
edges_slice, sec2 = q(f"""
    SELECT e.id, e.fact_id FROM edges e
    WHERE e.chat_id = ? AND (e.source_id IN ({placeholders}) OR e.target_id IN ({placeholders}))
""", (CHAT, *ids, *ids))
fact_ids = {e["fact_id"] for e in edges_slice if e["fact_id"] is not None}
fact_years = {}
if fact_ids:
    fp = ",".join("?" * len(fact_ids))
    r, _ = q(f"SELECT id, {Y} y FROM graph_facts WHERE id IN ({fp})", tuple(fact_ids))
    fact_years = {x["id"]: x["y"] for x in r}
slice_year_counts = Counter(fact_years.get(e["fact_id"]) for e in edges_slice if e["fact_id"] is not None)
result["lore_graph_slice"] = {
    "node_scan_limit": 2000,
    "nodes_total": counts["nodes"]["c"],
    "nodes_scanned": len(ids),
    "node_share_scanned": round(len(ids) / counts["nodes"]["c"], 6),
    "edges_adjacent_to_scanned_nodes": len(edges_slice),
    "edges_adjacent_with_fact_id": sum(1 for e in edges_slice if e["fact_id"] is not None),
    "edges_total": counts["edges"]["c"],
    "edge_share_adjacent": round(len(edges_slice) / counts["edges"]["c"], 6),
    "linked_fact_years": dict(sorted(slice_year_counts.items(), key=lambda kv: (kv[0] is None, kv[0]))),
    "note": "structural reproduction of the 2000-node scan; topic matching not measured",
}

# ── 8. branch table ────────────────────────────────────────────────────────
bt = []
bt.append({
    "branch": "G1 year histogram / density",
    "verdict": "CONFIRMED (histogram reproduced; 2026 share depends on timestamp basis)",
    "measured": f"graph_facts {total}: message_timestamp 2022=96, 2023=1419, 2024=1762, 2025=3891, 2026=3089, NULL=23167; rag_ts 2026={result['g1']['rag_ts_2026']} ({result['g1']['rag_ts_2026_share']:.1%}); old 2022-2025={result['g1']['old_2022_2025_facts']} ({result['g1']['old_2022_2025_facts']/total:.1%})",
    "not_measured": "exact 10.11 histogram denominator (22,889) is not the 2.58.225 snapshot; old-year counts match exactly, 2026/NULL split differs",
    "code_ref": "rag_ts = COALESCE(message_timestamp, created_at), summary_memory.py _search_graph_facts docstring",
})
bt.append({
    "branch": "Decay half-life 60 / floor 0.1",
    "verdict": "REJECTED as old-content penalty on this snapshot (basis last_confirmed_at; old facts are not floored); static multiplier confirmed; composition not measured",
    "measured": f"operative basis last_confirmed_at: ages {result['decay']['age_days']} days, factor p50={result['decay']['decay_factor']['p50']}, floor hits={floor_hits}/{len(facts)} ({floor_hits/len(facts):.1%}); top-100 weight/weff overlap={result['decay']['top100_weight_vs_weff_overlap']}/100; historical/auto = no decay by code; counterfactual message-date basis floors all 7168 old facts",
    "not_measured": f"actual top-k composition requires a query; counterfactual message-date basis would floor {cf_floor}/{len(facts)} ({cf_floor/len(facts):.1%}) overall",
    "code_ref": "summary_memory.py:1141-1177; operative-only branch",
})
bt.append({
    "branch": "Freshness bonus 12.0",
    "verdict": "REJECTED as active mechanism on direct RAG / episode path",
    "measured": f"eligible within 365d={eligible_fresh}/{len(facts)} ({eligible_fresh/len(facts):.1%}) if the bonus were active; direct RAG preserve_channel_order=True bypasses typed_rank_score; episodes no_age_bias=True",
    "not_measured": "other consumers (memory_search/dig with default channels) were not exercised",
    "code_ref": "mca_retrieval_context.py:484,1407; direct_chat_service.py:15417,11192",
})
bt.append({
    "branch": "Quota 50 as history boundary",
    "verdict": "REJECTED as binding boundary on this snapshot",
    "measured": f"target_user groups={len(quota_rows)}, max active={quota_rows[0]['active_confirmed'] if quota_rows else 0}, groups>=50={sum(1 for x in quota_rows if (x['active_confirmed'] or 0)>=QUOTA)}, archived_fact=0, expired confirmed={expired}",
    "not_measured": "quota behaviour under future growth; protected_facts=1",
    "code_ref": "settings.py:3039; database.py:12400-12445; summary_memory.py:5078-5105",
})
bt.append({
    "branch": "Profile 10 freshest",
    "verdict": "CONFIRMED for operative; whole scope stays 2026 because old facts are unattributed; historical multiperiod covers old years only via unattributed fallback",
    "measured": f"subject_ref groups>=10 active={profile['subject_ref_groups_ge_10_active']}, operative 10/10 2026={profile['operative_all_2026']}, whole 10/10 2026={profile['whole_all_2026']}, historical >=2 years={profile['historical_multiperiod_ge_2_years']}",
    "not_measured": "real query-level profile composition; only static SQL order reproduced",
    "code_ref": "database.py:12686-12742 (operative/whole), 12955-13105 (multiperiod)",
})
bt.append({
    "branch": "FTS year windows",
    "verdict": "CONFIRMED: no year predicate in FTS; old years are present in the index",
    "measured": f"smart_messages_fts={counts['smart_messages_fts']['c']}, token hits={msg_fts_total}, years={ {x['year']:x['count'] for x in msg_fts_hist} }; graph_facts_fts={counts['graph_facts_fts']['c']}, token hits={graph_fts_total}, years={ {x['year']:x['count'] for x in graph_fts_hist} }",
    "not_measured": "FTS latency on a year-bounded dig (not rerun)",
    "code_ref": "database.py:9463-9535; optional since_ts/until_ts only",
})
bt.append({
    "branch": "Episodes channel",
    "verdict": "CONFIRMED: episode pool is old-heavy, not 2026-dominant; reachability not measured",
    "measured": f"episodes={counts['mca_episodes']['c']}, event years={ {x['year']:x['count'] for x in series['mca_episodes_event_start_ts']} }, message_keys nonempty={ep_counts['keys_nonempty']}, mapping_status={ep_status}",
    "not_measured": "episode retrieval/ranking under a real query; episode-to-message reachability",
    "code_ref": "mca_episodes schema; direct_chat_service.py:11192 episode path",
})
bt.append({
    "branch": "Летописец density-window",
    "verdict": "CONFIRMED structurally: 30-min buckets, but the max_scan=300 stride sample flattens density and tie-breaks to earliest windows for high-frequency terms",
    "measured": f"buckets={bucket_stats['buckets']}, max={bucket_stats['mx']}, top-10 bucket years={top_bucket_years}; neutral-token exact top5={result['lore_density']['token_probe']['exact_top5_windows']}, stride top3={result['lore_density']['token_probe']['stride_top3_windows']}",
    "not_measured": "the acceptance topic and its 230,340-match window; 2000-node graph slice topic match",
    "code_ref": "database.py:9865-9945; 9756 (2000-node cap)",
})
bt.append({
    "branch": "Vector leg",
    "verdict": "NOT MEASURED",
    "measured": f"graph_facts_vec_rowids={counts['graph_facts_vec_rowids']['c']} / graph_facts {total} ({counts['graph_facts_vec_rowids']['c']/total:.1%}); smart_archive vec rows=0, smart_archive_facts=0",
    "not_measured": "vec0 extension unavailable in the local Python SQLite build ('no such module: vec0'); no KNN/cosine execution",
    "code_ref": "snapshot schema; vec0 shadow tables readable, vector payload not",
})
result["branch_table"] = bt

# ── 9. limitations / order control ─────────────────────────────────────────
result["limitations"] = [
    "Read-only SQL only; no LLM, Telegram, deploy, product code or writes.",
    "vec0 module is not available in the local SQLite build, so vector/KNN and smart_archive vector contents were not executed.",
    "The snapshot is a predeploy copy of 2.58.225 (as-of 2026-11-20T15:14:26Z); production continued afterwards.",
    "Runtime hot overrides for decay/quota are not in the SQLite snapshot; the static arithmetic uses factory defaults 60/0.1/50 and the pinned effective flag values.",
    "The 10.11 histogram denominator (22,889 facts) is not this snapshot; only the 2022-2025 counts (96/1419/1762/3891) match exactly.",
    "Query-level retrieval composition (top-k after cosine/FTS) was not re-executed; only static rank multipliers and SQL selections were measured.",
    "FTS/density probes use a neutral high-frequency token, not the acceptance topic; no message text or names are emitted.",
]
result["order_control"] = {
    "root_cause_artifact_added": "2026-11-10, commit db3bf22f8 (git log --diff-filter=A)",
    "closeout_artifact_added": "2026-11-19, commit cd6cd28eb",
    "first_time03_fix_release": "2.58.220, 2026-11-20 (d03027b1)",
    "statement": "the root-cause artifact predates the fix; this file does not claim the fix works or that VMQ-TIME-05 is closed",
}

result["queries"].update({
    "identity": "PRAGMA user_version; PRAGMA journal_mode; SELECT MAX(timestamp) AS as_of FROM smart_messages WHERE chat_id = ?",
    "counts": "SELECT COUNT(*) FROM smart_messages WHERE chat_id = ?; SELECT status, COUNT(*) FROM graph_facts WHERE chat_id = ? GROUP BY status; SELECT origin, COUNT(*) FROM graph_facts WHERE chat_id = ? GROUP BY origin; SELECT COUNT(*) FROM graph_facts_fts; SELECT COUNT(*) FROM smart_messages_fts; SELECT COUNT(*) FROM graph_facts_vec_rowids; SELECT COUNT(*) FROM smart_archive_rowids; SELECT COUNT(*) FROM smart_archive_facts",
    "g1_year_expr": "CAST(strftime('%Y', COALESCE(NULLIF(message_timestamp,0), created_at), 'unixepoch') AS INT)",
    "g1_facts": "SELECT <g1_year_expr> y, COUNT(*) c FROM graph_facts WHERE chat_id = ? GROUP BY y ORDER BY y",
    "g1_facts_message_ts": "SELECT CAST(strftime('%Y', message_timestamp, 'unixepoch') AS INT) y, COUNT(*) c FROM graph_facts WHERE chat_id = ? GROUP BY y ORDER BY y",
    "g1_messages": "SELECT CAST(strftime('%Y', timestamp, 'unixepoch') AS INT) y, COUNT(*) c FROM smart_messages WHERE chat_id = ? GROUP BY y ORDER BY y",
    "decay": "SELECT id, weight, status, last_confirmed_at, message_timestamp, created_at, target_user, subject_ref_id, importance, expires_at, origin FROM graph_facts WHERE chat_id = ? AND status = 'confirmed'",
    "quota": "SELECT target_user, COUNT(*) total, SUM(status='confirmed' AND (expires_at IS NULL OR expires_at > ?)) active_confirmed FROM graph_facts WHERE chat_id = ? AND target_user IS NOT NULL GROUP BY target_user ORDER BY active_confirmed DESC",
    "profile_operative": "SELECT id, fact, ... FROM graph_facts WHERE chat_id = ? AND (subject_ref_id = ? OR (subject_ref_id IS NULL AND target_user = ?)) AND status = 'confirmed' AND (expires_at IS NULL OR expires_at > ?) ORDER BY weight DESC, created_at DESC LIMIT 10",
    "profile_whole": "SELECT id, fact, ... FROM graph_facts WHERE chat_id = ? AND (subject_ref_id = ? OR (subject_ref_id IS NULL AND target_user = ?)) AND ((status='confirmed' AND (expires_at IS NULL OR expires_at > ?)) OR status='archived_fact') ORDER BY valid_now DESC, weight DESC, COALESCE(NULLIF(message_timestamp,0), created_at) DESC, id DESC LIMIT 10",
    "profile_historical": "WITH cand AS (SELECT ..., CAST(strftime('%Y', COALESCE(NULLIF(message_timestamp,0), created_at),'unixepoch') AS INT) yr, valid_now FROM graph_facts WHERE chat_id = ? AND <scope> AND <exclude> AND ((status='confirmed' AND (expires_at IS NULL OR expires_at > ?)) OR status='archived_fact')), ranked AS (SELECT *, ROW_NUMBER() OVER (PARTITION BY COALESCE(yr,0) ORDER BY valid_now DESC, weight DESC, COALESCE(NULLIF(message_timestamp,0), created_at) DESC, id DESC) rn FROM cand) SELECT * FROM ranked ORDER BY CASE WHEN rn <= ? THEN 0 ELSE 1 END, valid_now DESC, COALESCE(yr,0) DESC, rn LIMIT ?",
    "fts_messages": "SELECT COUNT(*) FROM smart_messages_fts JOIN smart_messages m ON m.id=smart_messages_fts.rowid WHERE smart_messages_fts MATCH ? AND m.chat_id = ?",
    "episodes": "SELECT CAST(strftime('%Y', event_start_ts, 'unixepoch') AS INT) y, COUNT(*) c FROM mca_episodes WHERE chat_id = ? GROUP BY y; SELECT mapping_status, COUNT(*) FROM mca_episodes WHERE chat_id = ? GROUP BY mapping_status",
    "lore_density": "SELECT timestamp/1800 AS b, COUNT(*) c FROM smart_messages WHERE chat_id = ? GROUP BY b ORDER BY c DESC LIMIT 20; WITH hits AS (SELECT m.id, m.timestamp, ROW_NUMBER() OVER (ORDER BY m.timestamp ASC, m.id ASC) rn FROM smart_messages m WHERE m.chat_id = ? AND m.id IN (SELECT rowid FROM smart_messages_fts WHERE smart_messages_fts MATCH ?)) SELECT id, timestamp FROM hits WHERE rn % ? = 0 ORDER BY timestamp ASC, id ASC LIMIT ?",
    "lore_graph_slice": "SELECT id FROM nodes WHERE chat_id = ? ORDER BY id LIMIT 2000; SELECT e.id, e.fact_id FROM edges e WHERE e.chat_id = ? AND (e.source_id IN (<ids>) OR e.target_id IN (<ids>))",
})

# ── 10. write artifacts ────────────────────────────────────────────────────
json_path = os.path.join(OUT, "time05-sql-analysis.json")
with open(json_path, "w", encoding="utf-8", newline="\n") as fh:
    json.dump(result, fh, ensure_ascii=False, indent=2)

csv_path = os.path.join(OUT, "time05-year-histograms.csv")
with open(csv_path, "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh, lineterminator="\n")
    w.writerow(["series", "year", "count", "share_of_total"])
    for name, rows in series.items():
        for x in rows:
            w.writerow([name, x["year"] if x["year"] is not None else "NULL", x["count"], x["share_of_total"]])

bt_path = os.path.join(OUT, "time05-branch-table.csv")
with open(bt_path, "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh, lineterminator="\n")
    w.writerow(["branch", "verdict", "measured", "not_measured", "code_ref"])
    for x in bt:
        w.writerow([x["branch"], x["verdict"], x["measured"], x["not_measured"], x["code_ref"]])

print(json.dumps({
    "json": json_path, "csv": csv_path, "branch_csv": bt_path,
    "counts": counts,
    "g1": result["g1"],
    "decay": {k: v for k, v in result["decay"].items() if k != "counterfactual_message_date_basis"},
    "quota": result["quota"],
    "profile": {"ref_groups": profile["subject_ref_groups_ge_10_active"],
                "op_all_2026": profile["operative_all_2026"],
                "whole_all_2026": profile["whole_all_2026"],
                "hist_ge2": profile["historical_multiperiod_ge_2_years"]},
    "fts": {"msg_hits": msg_fts_total, "graph_hits": graph_fts_total,
            "msg_years": {x["year"]: x["count"] for x in msg_fts_hist},
            "graph_years": {x["year"]: x["count"] for x in graph_fts_hist}},
    "lore": {"buckets": bucket_stats["buckets"], "top_years": top_bucket_years,
             "token_exact_top5": result["lore_density"]["token_probe"]["exact_top5_windows"],
             "token_stride_top3": result["lore_density"]["token_probe"]["stride_top3_windows"]},
}, ensure_ascii=False, indent=2))
