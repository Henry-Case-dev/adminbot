#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""VMQ-MEM-07: Reviewer measurement of the relations surface (fabricated vs
lost links) on the archive, and of the same surface in a state where
`mca_entity_canonical` is filled by the product's own merge backfill.

Read-only for the product and for production. Only the Reviewer's own temp
copy of the archive is written to (canonical population).
"""
import asyncio
import collections
import datetime
import json
import os
import sqlite3
import sys
import time

BASE = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\release-2-58-262-b37b6ffb27dd-61a4cd31"
SNAP = r"C:\Users\main\AppData\Local\Temp\opencode\rev-vmq-owned\compact-v49-rev.db"
COPY = r"C:\Users\main\AppData\Local\Temp\opencode\rev-vmq-owned\compact-v49-rel-copy.db"
CHAT = -1002661910336
SUBJECT_LIMIT = 5
TOPK = 20


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def ro_uri(p):
    return "file:" + p.replace("\\", "/") + "?mode=ro&immutable=1"


def ro(path):
    c = sqlite3.connect(ro_uri(path), uri=True)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA query_only=ON")
    return c


def edge_rows(c, names):
    """Raw edges that the product's own persona-card query would select."""
    names = [str(n) for n in names if str(n or "").strip()]
    if not names:
        return []
    ph = ",".join("?" for _ in names)
    sql = (
        "SELECT e.id edge_id, e.relation_type, e.fact_id, e.origin, "
        "e.weight, e.last_updated, "
        "s.id source_id, s.entity_name source_name, s.entity_type source_type, "
        "s.origin source_origin, "
        "t.id target_id, t.entity_name target_name, t.entity_type target_type, "
        "t.origin target_origin "
        "FROM edges e JOIN nodes s ON s.id = e.source_id "
        "JOIN nodes t ON t.id = e.target_id "
        "WHERE e.chat_id = ? AND ("
        "(s.entity_name IN (%s) AND s.entity_type = 'user') OR "
        "(t.entity_name IN (%s) AND t.entity_type = 'user'))" 
        "ORDER BY e.weight DESC, e.id DESC LIMIT ?")
    return [dict(r) for r in c.execute(sql % (ph, ph),
                                       (CHAT, *names, *names, TOPK))]


def subject_edges_all(c, name):
    ph = "%s"
    sql = (
        "SELECT e.id edge_id, e.relation_type, e.fact_id, e.origin, e.weight, "
        "s.entity_name source_name, s.entity_type source_type, s.origin "
        "source_origin, t.entity_name target_name, t.entity_type target_type, "
        "t.origin target_origin "
        "FROM edges e JOIN nodes s ON s.id = e.source_id "
        "JOIN nodes t ON t.id = e.target_id "
        "WHERE e.chat_id = ? AND (s.entity_name = ? OR t.entity_name = ?)")
    return [dict(r) for r in c.execute(sql, (CHAT, name, name))]


def eligible(rows):
    return [r for r in rows
            if r["origin"] != "bot_direct_reply"
            and r["source_origin"] != "bot_direct_reply"
            and r["target_origin"] != "bot_direct_reply"]


def fact_state(c, fact_id):
    if fact_id in (None, ""):
        return "no_fact_id"
    row = c.execute("SELECT id, status, source_ids, tg_message_id, "
                    "subject_ref_id FROM graph_facts WHERE id=?",
                    (int(fact_id),)).fetchone()
    if row is None:
        return "fact_missing"
    return "fact_%s" % (row["status"] or "unknown")


async def open_ds(path, readonly=True):
    import aiosqlite
    from services.database import DatabaseService
    d = DatabaseService(path)
    d.db = await aiosqlite.connect(ro_uri(path), uri=True) if readonly else await aiosqlite.connect(path)
    d.db.row_factory = aiosqlite.Row
    if readonly:
        await d.db.execute("PRAGMA query_only=ON")
    await d.db.execute("PRAGMA busy_timeout=15000")
    return d


async def measure(ds, subjects, c, label):
    from services import mca_retrieval_context as rc
    out = {}
    for subj in subjects:
        name = subj["name"]
        query = subj["query"]
        card = await ds.get_persona_card(CHAT, name, TOPK, int(time.time()))
        links = [dict(x) for x in (card or {}).get("links") or ()]
        request = rc.RetrievalRequest(
            chat_id=CHAT, query=query, mode="specific", top_k=TOPK,
            channels=(), include_relations=True,
            subject_names=(name,), memory_scope="historical")
        rel = await rc.retrieve(ds, None, request)
        relations = [dict(x) for x in (getattr(rel, "relations", ()) or ())]
        raw_all = subject_edges_all(c, name)
        raw_sel = edge_rows(c, [name])
        raw_sel_rc = edge_rows(c, [query, name])
        proj = []
        for link in links:
            eid = link.get("edge_id")
            raw = c.execute(
                "SELECT e.id, e.relation_type, e.fact_id, e.origin, e.weight, "
                "s.entity_name sn, t.entity_name tn, s.entity_type st, "
                "t.entity_type tt FROM edges e "
                "JOIN nodes s ON s.id=e.source_id "
                "JOIN nodes t ON t.id=e.target_id "
                "WHERE e.id=? AND e.chat_id=?", (eid, CHAT)).fetchone()
            proj.append({
                "edge_id": eid,
                "relation_type": link.get("relation_type"),
                "source_name": link.get("source_name"),
                "target_name": link.get("target_name"),
                "fact_id": link.get("fact_id"),
                "origin": link.get("origin"),
                "weight": link.get("weight"),
                "in_raw_edges": raw is not None,
                "raw_mismatch": (None if raw is None else (
                    raw["relation_type"] != link.get("relation_type")
                    or raw["sn"] != link.get("source_name")
                    or raw["tn"] != link.get("target_name"))),
                "fact_state": fact_state(c, link.get("fact_id")),
            })
        proj_ids = {p["edge_id"] for p in proj}
        elig = eligible(raw_sel)
        lost = [r["edge_id"] for r in elig if r["edge_id"] not in proj_ids]
        out[name] = {
            "label": label,
            "query_masked": query.replace(name, "<subject>"),
            "raw_edges_touching_name": len(raw_all),
            "raw_edges_eligible_by_name_and_type": len(elig),
            "raw_edges_selected_by_query_limit": len(raw_sel),
            "persona_card_links": len(links),
            "relations_projection": len(relations),
            "projected": proj,
            "fabricated_no_raw_edge": sum(1 for p in proj
                                          if not p["in_raw_edges"]),
            "fabricated_mismatch": sum(1 for p in proj
                                       if p["raw_mismatch"]),
            "unbacked_no_fact_id": sum(1 for p in proj
                                       if p["fact_state"] == "no_fact_id"),
            "unbacked_fact_missing": sum(1 for p in proj
                                         if p["fact_state"] == "fact_missing"),
            "backed_confirmed": sum(1 for p in proj
                                    if p["fact_state"] == "fact_confirmed"),
            "lost_eligible": len(lost),
            "lost_ids_sample": lost[:10],
            "relation_texts": [r.get("text") for r in relations][:8],
            "projection_ids": sorted(x for x in proj_ids if x is not None),
            "raw_eligible_ids": [r["edge_id"] for r in elig],
            "raw_rc_names_selected": len(raw_sel_rc),
        }
    return out


async def main():
    os.chdir(BASE)
    sys.path.insert(0, BASE)
    import dotenv
    dotenv.load_dotenv(r"C:\Code\Python\adminbot\.env", override=False)
    from config.settings import settings
    from services import entity_merge as em

    res = {"artifact_kind": "vmq_mem07_relations_measurement",
           "run_owner": "Reviewer",
           "measured_at_utc": datetime.datetime.now(
               datetime.timezone.utc).isoformat(),
           "chat_id": CHAT, "topk": TOPK}
    res["code_sha"] = os.popen("git rev-parse HEAD").read().strip()

    c = ro(SNAP)
    res["archive"] = {
        "edges_chat": c.execute("SELECT COUNT(*) FROM edges").fetchone()[0],
        "nodes_chat": c.execute("SELECT COUNT(*) FROM nodes").fetchone()[0],
        "nodes_user": c.execute(
            "SELECT COUNT(*) FROM nodes WHERE entity_type='user'").fetchone()[0],
        "canonical_rows": c.execute(
            "SELECT COUNT(*) FROM mca_entity_canonical").fetchone()[0],
        "edges_fact_id_null": c.execute(
            "SELECT COUNT(*) FROM edges WHERE fact_id IS NULL").fetchone()[0],
        "edges_bot_direct_reply": c.execute(
            "SELECT COUNT(*) FROM edges WHERE origin='bot_direct_reply'"
        ).fetchone()[0],
        "vasya_user_nodes": c.execute(
            "SELECT COUNT(*) FROM nodes WHERE entity_name='Вася' "
            "AND entity_type='user'").fetchone()[0],
        "vasya_fact_nodes": c.execute(
            "SELECT COUNT(*) FROM nodes WHERE entity_name='Вася' "
            "AND entity_type='fact'").fetchone()[0],
    }
    # top user-typed subjects by eligible edge count
    top = c.execute(
        "SELECT n.id, n.entity_name, COUNT(*) n FROM edges e "
        "JOIN nodes s ON s.id=e.source_id JOIN nodes t ON t.id=e.target_id "
        "JOIN nodes n ON n.id = CASE WHEN s.entity_type='user' THEN s.id "
        "ELSE t.id END "
        "WHERE e.chat_id=? AND e.origin!='bot_direct_reply' "
        "AND s.origin!='bot_direct_reply' AND t.origin!='bot_direct_reply' "
        "AND n.entity_type='user' GROUP BY n.id ORDER BY n DESC LIMIT ?",
        (CHAT, SUBJECT_LIMIT)).fetchall()
    subjects = [{"name": "Вася", "query": "охарактеризуй Васю по его сообщениям"}]
    for row in top:
        nm = row["entity_name"]
        subjects.append({"name": nm,
                         "query": "что известно о %s в этом чате?" % nm})
    res["subjects"] = [s["name"] for s in subjects]

    ds = await open_ds(SNAP, readonly=True)
    res["shipped_state"] = await measure(ds, subjects, c, "shipped")
    await ds.db.close()
    c.close()

    # ---- canonical-filled state, product backfill on a temp copy
    if os.path.exists(COPY):
        os.remove(COPY)
    import shutil
    shutil.copyfile(SNAP, COPY)
    ds2 = await open_ds(COPY, readonly=False)
    backfill = {}
    backfill["user_dry"] = await em.run_merge_backfill(
        ds2, chat_id=CHAT, entity_type="user", dry_run=True)
    backfill["fact_dry"] = await em.run_merge_backfill(
        ds2, chat_id=CHAT, entity_type="fact", dry_run=True)
    backfill["user_apply"] = await em.run_merge_backfill(
        ds2, chat_id=CHAT, entity_type="user", dry_run=False,
        require_gate=False)
    backfill["fact_apply"] = await em.run_merge_backfill(
        ds2, chat_id=CHAT, entity_type="fact", dry_run=False,
        require_gate=False)
    await ds2.db.close()
    for key in ("user_dry", "user_apply", "fact_dry", "fact_apply"):
        backfill[key].pop("reports", None)
    res["backfill"] = backfill

    c2 = ro(COPY)
    res["canonical_state"] = {
        "canonical_rows": c2.execute(
            "SELECT COUNT(*) FROM mca_entity_canonical").fetchone()[0],
        "canonical_by_type": [dict(r) for r in c2.execute(
            "SELECT entity_type, status, COUNT(*) n FROM mca_entity_canonical "
            "GROUP BY 1,2")],
        "edges_chat": c2.execute("SELECT COUNT(*) FROM edges").fetchone()[0],
    }
    ds3 = await open_ds(COPY, readonly=True)
    res["canonical_state_measurement"] = await measure(
        ds3, subjects, c2, "canonical_filled")
    # canonical-aware library path (not wired into retrieval): what it would
    # aggregate for the probe subject if it were wired.
    vasya = c2.execute(
        "SELECT id FROM nodes WHERE entity_name='Вася' AND "
        "entity_type='fact' LIMIT 1").fetchone()
    agg = []
    if vasya is not None:
        agg = await em.aggregate_edges(ds3, CHAT, source_id=int(vasya["id"]),
                                       limit=500)
    res["aggregate_edges_probe_subject"] = {
        "subject_node": int(vasya["id"]) if vasya is not None else None,
        "aggregated": len(agg),
        "rows_sample": [{"edge_id": a.edge_id,
                         "legacy_edge_ids": list(a.legacy_edge_ids),
                         "fact_ids": list(a.fact_ids),
                         "relation_type": a.relation_type,
                         "weight": a.weight} for a in agg[:5]],
    }
    await ds3.db.close()
    c2.close()
    print("===JSON_BEGIN===")
    print(json.dumps(res, default=str, ensure_ascii=True))
    print("===JSON_END===")


if __name__ == "__main__":
    asyncio.run(main())
