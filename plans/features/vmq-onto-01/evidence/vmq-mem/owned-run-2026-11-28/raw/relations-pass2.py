#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""VMQ-MEM-07 relations, pass 2 (Reviewer): exact product predicate, edge
provenance coverage, and a synthetic canonical control on the temp copy."""
import asyncio
import json
import os
import sqlite3
import sys
import time

BASE = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\release-2-58-262-b37b6ffb27dd-61a4cd31"
COPY = r"C:\Users\main\AppData\Local\Temp\opencode\rev-vmq-owned\compact-v49-rel-copy.db"
CHAT = -1002661910336
TOPK = 20


def ro(path, writable=False):
    c = sqlite3.connect(path if writable else
                        ("file:" + path.replace("\\", "/") + "?mode=ro&immutable=1"),
                        uri=not writable)
    c.row_factory = sqlite3.Row
    if not writable:
        c.execute("PRAGMA query_only=ON")
    return c


PRODUCT_SQL = (
    "SELECT e.id edge_id, e.relation_type, e.fact_id, e.origin, e.weight, "
    "s.entity_name source_name, t.entity_name target_name "
    "FROM edges e JOIN nodes s ON s.id = e.source_id "
    "JOIN nodes t ON t.id = e.target_id "
    "WHERE e.chat_id = ? AND ((s.entity_name IN (%(ph)s) "
    "AND s.entity_type = 'user') OR (t.entity_name IN (%(ph)s) "
    "AND t.entity_type = 'user')) "
    "AND e.origin != 'bot_direct_reply' "
    "AND s.origin != 'bot_direct_reply' AND t.origin != 'bot_direct_reply' "
    "ORDER BY e.weight DESC, e.id DESC LIMIT ?")


def expected(c, names):
    ph = ",".join("?" for _ in names)
    rows = c.execute(PRODUCT_SQL % {"ph": ph},
                     (CHAT, *names, *names, TOPK))
    return [dict(r) for r in rows]


def edge_prov(c):
    """edge_id -> set(source_ref_id) via typed edge links (as aggregate_edges)."""
    out = {}
    try:
        for r in c.execute(
                "SELECT r.entity_id AS edge_id, l.source_ref_id AS ref "
                "FROM mca_source_refs r JOIN mca_evidence_links l "
                "ON l.subject_ref_id = r.source_ref_id "
                "WHERE r.chat_id = ? AND r.entity_type = 'graph_edge'",
                (CHAT,)):
            out.setdefault(int(r["edge_id"]), set()).add(r["ref"])
    except sqlite3.Error:
        pass
    return out


async def main():
    os.chdir(BASE)
    sys.path.insert(0, BASE)
    import dotenv
    dotenv.load_dotenv(r"C:\Code\Python\adminbot\.env", override=False)
    import aiosqlite
    from services.database import DatabaseService
    from services import mca_retrieval_context as rc
    from services import entity_merge as em

    res = {"artifact_kind": "vmq_mem07_relations_pass2", "run_owner": "Reviewer",
           "code_sha": os.popen("git rev-parse HEAD").read().strip()}
    c = ro(COPY)
    prov = edge_prov(c)
    res["edge_evidence_links"] = {
        "edges_with_typed_source_ref": len(prov),
        "chat_edges": c.execute("SELECT COUNT(*) FROM edges").fetchone()[0],
    }
    top = c.execute(
        "SELECT n.id, n.entity_name, COUNT(*) n FROM edges e "
        "JOIN nodes s ON s.id=e.source_id JOIN nodes t ON t.id=e.target_id "
        "JOIN nodes n ON n.id = CASE WHEN s.entity_type='user' THEN s.id "
        "ELSE t.id END "
        "WHERE e.chat_id=? AND e.origin!='bot_direct_reply' "
        "AND s.origin!='bot_direct_reply' AND t.origin!='bot_direct_reply' "
        "AND n.entity_type='user' GROUP BY n.id ORDER BY n DESC LIMIT 5",
        (CHAT,)).fetchall()
    subjects = [{"name": "Вася", "query": "охарактеризуй Васю по его сообщениям"}]
    subjects += [{"name": r["entity_name"],
                  "query": "что известно о %s в этом чате?" % r["entity_name"]}
                 for r in top]

    ds = DatabaseService(COPY)
    ds.db = await aiosqlite.connect(
        "file:" + COPY.replace("\\", "/") + "?mode=ro&immutable=1", uri=True)
    ds.db.row_factory = aiosqlite.Row
    await ds.db.execute("PRAGMA query_only=ON")

    def measure(names_query, name, links):
        exp = expected(c, [name])
        proj_ids = [l.get("edge_id") for l in links]
        mismatch = 0
        for link in links:
            raw = c.execute(
                "SELECT e.relation_type, s.entity_name sn, t.entity_name tn "
                "FROM edges e JOIN nodes s ON s.id=e.source_id "
                "JOIN nodes t ON t.id=e.target_id WHERE e.id=?",
                (link.get("edge_id"),)).fetchone()
            if raw is None or raw["relation_type"] != link.get("relation_type") \
                    or raw["sn"] != link.get("source_name") \
                    or raw["tn"] != link.get("target_name"):
                mismatch += 1
        no_fact = [l.get("edge_id") for l in links if l.get("fact_id") in (None, "")]
        no_fact_with_ref = [e for e in no_fact if prov.get(int(e))]
        fact_confirmed = 0
        fact_missing = 0
        for link in links:
            fid = link.get("fact_id")
            if fid in (None, ""):
                continue
            row = c.execute("SELECT status FROM graph_facts WHERE id=?",
                            (int(fid),)).fetchone()
            if row is None:
                fact_missing += 1
            elif row["status"] == "confirmed":
                fact_confirmed += 1
        return {
            "expected_ids": [r["edge_id"] for r in exp],
            "projected_ids": proj_ids,
            "exact_match": [r["edge_id"] for r in exp] == proj_ids,
            "fabricated_no_raw_edge": sum(
                1 for e in proj_ids if c.execute(
                    "SELECT 1 FROM edges WHERE id=?", (e,)).fetchone() is None),
            "fabricated_mismatch": mismatch,
            "no_fact_id": len(no_fact),
            "no_fact_but_typed_ref": len(no_fact_with_ref),
            "no_fact_no_provenance": len(no_fact) - len(no_fact_with_ref),
            "fact_confirmed": fact_confirmed,
            "fact_missing": fact_missing,
            "lost_vs_expected": len([i for i in (r["edge_id"] for r in exp)
                                     if i not in proj_ids]),
            "extra_vs_expected": len([i for i in proj_ids
                                      if i not in [r["edge_id"] for r in exp]]),
        }

    out = {}
    for s in subjects:
        card = await ds.get_persona_card(CHAT, s["name"], TOPK, int(time.time()))
        links = [dict(x) for x in (card or {}).get("links") or ()]
        rel = await rc.retrieve(ds, None, rc.RetrievalRequest(
            chat_id=CHAT, query=s["query"], mode="specific", top_k=TOPK,
            channels=(), include_relations=True, subject_names=(s["name"],),
            memory_scope="historical"))
        rels = [dict(x) for x in (getattr(rel, "relations", ()) or ())]
        out[s["name"]] = {
            "links": len(links), "relations": len(rels),
            "projection_equals_links": [
                x.get("edge_id") for x in rels] == [l.get("edge_id") for l in links],
            **measure(s["query"], s["name"], links),
        }
    res["exact_shipped"] = out
    await ds.db.close()

    # ---- synthetic canonical control (temp copy only, clearly labelled)
    w = sqlite3.connect(COPY)
    w.execute("PRAGMA query_only=OFF")
    before = w.execute(
        "SELECT COUNT(*) FROM mca_entity_canonical").fetchone()[0]
    vasya = w.execute("SELECT id FROM nodes WHERE entity_name='Вася' "
                      "AND entity_type='fact' LIMIT 1").fetchone()
    other = w.execute("SELECT id FROM nodes WHERE entity_type='user' "
                      "AND entity_name='aleksey' LIMIT 1").fetchone()
    rows = []
    if vasya and other:
        rows.append((CHAT, "fact", int(vasya[0]), int(other[0])))
        rows.append((CHAT, "fact", 1675, int(other[0])) if int(vasya[0]) != 1675
                    else (CHAT, "fact", 1676, int(other[0])))
    for chat, typ, member, canon in rows:
        w.execute(
            "INSERT OR IGNORE INTO mca_entity_canonical (chat_id, entity_type,"
            " member_node_id, canonical_node_id, resolution, stable_kind,"
            " stable_value, method, confidence, status, created_at, updated_at)"
            " VALUES (?,?,?,?, 'merged','uid','synthetic-control','control',"
            " 'confirmed','active',0,0)", (chat, typ, member, canon))
    w.commit()
    after = w.execute("SELECT COUNT(*) FROM mca_entity_canonical").fetchone()[0]
    res["synthetic_canonical_control"] = {
        "note": "rows inserted on the Reviewer temp COPY only, to prove the "
                "links path does not read mca_entity_canonical; not product data",
        "rows_before": before, "rows_after": after,
        "members": [r[2] for r in rows], "canonicals": [r[3] for r in rows],
    }
    c2 = ro(COPY, writable=False)
    ds2 = DatabaseService(COPY)
    ds2.db = await aiosqlite.connect(
        "file:" + COPY.replace("\\", "/") + "?mode=ro&immutable=1", uri=True)
    ds2.db.row_factory = aiosqlite.Row
    await ds2.db.execute("PRAGMA query_only=ON")
    again = {}
    for s in subjects:
        card = await ds2.get_persona_card(CHAT, s["name"], TOPK, int(time.time()))
        links = [dict(x) for x in (card or {}).get("links") or ()]
        again[s["name"]] = {"links": len(links),
                            "same_ids": [l.get("edge_id") for l in links]
                            == out[s["name"]]["projected_ids"]}
    res["after_canonical_control"] = again
    # canonical-aware library path for Вася's fact node (not wired into links)
    vasya_id = int(vasya[0]) if vasya else None
    agg = []
    if vasya_id:
        agg = await em.aggregate_edges(ds2, CHAT, source_id=vasya_id, limit=500)
    res["aggregate_edges_after_control"] = {
        "subject_node": vasya_id, "aggregated": len(agg),
        "fact_id_present": sum(1 for a in agg if a.fact_ids),
        "sample": [(a.edge_id, a.relation_type, list(a.fact_ids))
                   for a in agg[:3]],
    }
    await ds2.db.close()
    c2.close()
    w.close()
    print("===JSON_BEGIN===")
    print(json.dumps(res, default=str, ensure_ascii=True))
    print("===JSON_END===")


if __name__ == "__main__":
    asyncio.run(main())