#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a compact local SQLite snapshot (schema v49) from the existing
read-only archive snapshot, for the VMQ-MEM-07 vector-leg rerun.

Nothing here touches production. Source is opened mode=ro.  Only tables the
read-only retrieval probe can reach are copied; graph_facts and
graph_facts_vec are restricted to the archive chat, smart_messages keeps
(timestamp, chat_id) only, embedding_cache keeps the schema but no rows.
"""
import json
import os
import sqlite3
import sys
import time

import sqlite_vec

SRC = r"C:\Users\main\.config\opencode\WorkspaceData\accept\p0-hc\snapshot-2.58.225.db"
DST = r"C:\Users\main\AppData\Local\Temp\opencode\vmq-vec\compact-v49.db"
CHAT = -1002661910336

SKIP = {
    "smart_messages", "smart_messages_fts", "graph_facts", "graph_facts_fts",
    "graph_facts_vec", "embedding_cache", "task_jobs", "message_revisions",
    "message_source_records", "meme_initiative_attempt", "mca_events",
    "mca_community_members", "schema_migrations", "sqlite_sequence",
}
SKIP_PREFIX = ("graph_facts_fts_", "graph_facts_vec_", "smart_archive_",
               "smart_messages_fts_")


def ro_uri(p):
    return "file:" + p.replace("\\", "/") + "?mode=ro"


def main():
    os.makedirs(os.path.dirname(DST), exist_ok=True)
    if os.path.exists(DST):
        os.remove(DST)
    src = sqlite3.connect(ro_uri(SRC), uri=True)
    src.enable_load_extension(True)
    src.load_extension(sqlite_vec.loadable_path())
    src.enable_load_extension(False)
    src.row_factory = sqlite3.Row

    dst = sqlite3.connect(DST)
    dst.enable_load_extension(True)
    dst.load_extension(sqlite_vec.loadable_path())
    dst.enable_load_extension(False)
    dst.execute("PRAGMA journal_mode=OFF")
    dst.execute("PRAGMA synchronous=OFF")
    dst.execute("PRAGMA temp_store=MEMORY")
    dst.execute("PRAGMA cache_size=-200000")

    master = {}
    for r in src.execute(
            "SELECT name, type, sql FROM sqlite_master "
            "WHERE type IN ('table','view')"):
        master[r["name"]] = (r["type"], r["sql"] or "")

    def create_ddl(name):
        typ, sql = master[name]
        if not sql:
            return False
        dst.execute(sql)
        return True

    def copy_rows(name, where="1=1", params=(), columns=None):
        typ, sql = master[name]
        if not sql:
            return 0
        if columns is None:
            columns = [c[1] for c in src.execute(
                'PRAGMA table_info("%s")' % name)]
        col_sql = ",".join('"%s"' % c for c in columns)
        ph = ",".join("?" for _ in columns)
        cur = src.execute(
            'SELECT %s FROM "%s" WHERE %s' % (col_sql, name, where),
            params)
        n = 0
        while True:
            batch = cur.fetchmany(5000)
            if not batch:
                break
            dst.executemany(
                'INSERT INTO "%s" (%s) VALUES (%s)' % (name, col_sql, ph),
                [tuple(row) for row in batch])
            n += len(batch)
        return n

    t0 = time.time()
    copied = {}
    counts = {n: src.execute('SELECT COUNT(*) FROM "%s"' % n).fetchone()[0]
              for n in master if master[n][0] == "table" and master[n][1]
              and "VIRTUAL TABLE" not in master[n][1].upper()}

    # 1) small tables, full copy (schema + rows)
    for name, (typ, sql) in sorted(master.items()):
        if typ != "table" or not sql or "VIRTUAL TABLE" in sql.upper():
            continue
        if name in SKIP or name.startswith(SKIP_PREFIX):
            continue
        if counts.get(name, 0) > 120000:
            continue
        if not create_ddl(name):
            continue
        copied[name] = copy_rows(name)
        print("copy", name, copied[name], "rows", flush=True)

    # 2) graph_facts: archive chat only
    create_ddl("graph_facts")
    copied["graph_facts"] = copy_rows(
        "graph_facts", "chat_id=?", (CHAT,))
    print("copy graph_facts(chat)", copied["graph_facts"], flush=True)

    # 3) graph_facts_fts (external content) + rebuild
    create_ddl("graph_facts_fts")
    dst.execute("INSERT INTO graph_facts_fts(graph_facts_fts) VALUES('rebuild')")
    print("fts rebuilt", flush=True)

    # 4) smart_messages: timestamps only for the archive chat
    create_ddl("smart_messages")
    cur = src.execute(
        "SELECT id, chat_id, timestamp FROM smart_messages WHERE chat_id=?",
        (CHAT,))
    n = 0
    while True:
        batch = cur.fetchmany(20000)
        if not batch:
            break
        dst.executemany(
            "INSERT INTO smart_messages(id, chat_id, timestamp) "
            "VALUES (?, ?, ?)", [tuple(r) for r in batch])
        n += len(batch)
    copied["smart_messages(ts)"] = n
    print("copy smart_messages(ts)", n, flush=True)

    # 5) embedding_cache: schema only
    create_ddl("embedding_cache")

    # 6) graph_facts_vec: chat rows, float-canonical column only.
    # The probe exercises the exact float MATCH path (MemoryManager._vec_int8
    # is False); the int8 column is a coarse pre-stage in production and is
    # re-ranked by the same float vectors, so the float table is the
    # canonical space and keeps the copy smaller.
    dst.execute(
        "CREATE VIRTUAL TABLE graph_facts_vec USING vec0("
        "embedding float[3072] distance_metric=cosine, "
        "+fact_id INTEGER, +chat_id INTEGER, +origin TEXT, "
        "+expires_at INTEGER)")
    cur = src.execute(
        "SELECT rowid, fact_id, chat_id, origin, expires_at, embedding "
        "FROM graph_facts_vec WHERE chat_id=?", (CHAT,))
    n = 0
    while True:
        batch = cur.fetchmany(1000)
        if not batch:
            break
        dst.executemany(
            "INSERT INTO graph_facts_vec(rowid, fact_id, chat_id, origin, "
            "expires_at, embedding) VALUES (?, ?, ?, ?, ?, ?)",
            [tuple(r) for r in batch])
        n += len(batch)
    copied["graph_facts_vec(chat)"] = n
    print("copy graph_facts_vec(chat)", n, flush=True)

    # 7) v49 additive migration effect (self_diag_samples)
    sys.path.insert(0, r"C:\Users\main\.config\opencode\WorkspaceData\worktrees"
                       r"\c742e4de9e92c489"
                       r"\fct-s3-2-58-259-283094bf500a-36555664")
    from services import self_diag_samples
    dst.execute(self_diag_samples.SELF_DIAG_SAMPLES_DDL_SQLITE)
    for stmt in self_diag_samples.SELF_DIAG_SAMPLES_INDEX_DDL:
        dst.execute(stmt)
    dst.execute("PRAGMA user_version=49")
    dst.commit()

    dst.execute("ANALYZE")
    dst.commit()
    qc = dst.execute("PRAGMA quick_check").fetchone()[0]
    meta = {
        "source": SRC,
        "source_user_version": src.execute("PRAGMA user_version").fetchone()[0],
        "target_user_version": dst.execute("PRAGMA user_version").fetchone()[0],
        "quick_check": qc,
        "copied": copied,
        "target_bytes": os.path.getsize(DST),
        "build_seconds": round(time.time() - t0, 2),
        "graph_facts_chat": dst.execute(
            "SELECT COUNT(*) FROM graph_facts").fetchone()[0],
        "graph_facts_vec_chat": dst.execute(
            "SELECT COUNT(*) FROM graph_facts_vec").fetchone()[0],
        "fts_rows": dst.execute(
            "SELECT COUNT(*) FROM graph_facts_fts").fetchone()[0],
        "smart_messages_rows": dst.execute(
            "SELECT COUNT(*) FROM smart_messages").fetchone()[0],
        "generations": dst.execute(
            "SELECT COUNT(*) FROM mca_embedding_index_generations").fetchone()[0],
    }
    dst.close()
    src.close()
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
