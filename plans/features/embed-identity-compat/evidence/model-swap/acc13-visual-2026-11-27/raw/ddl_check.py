import glob
import hashlib
import json
import os
import sqlite3

BASE = "/var/www/admin_bot"
cands = [os.path.join(BASE, p) for p in
         ("local_database.db", "data/local_database.db",
          "admin_bot.db", "data/admin_bot.db")]
path = next((p for p in cands if os.path.exists(p)), None)
if path is None:
    found = [p for p in glob.glob(os.path.join(BASE, "**", "*.db"),
                                  recursive=True)
             if "/backups/" not in p]
    found.sort(key=lambda p: os.path.getsize(p), reverse=True)
    path = found[0] if found else None

out = {"base": BASE, "candidates": cands, "path": path}
if path is None:
    print(json.dumps(out, ensure_ascii=False))
    raise SystemExit(0)

out["bytes"] = os.path.getsize(path)
uri = "file:%s?mode=ro" % path.replace("?", "%3f")
con = sqlite3.connect(uri, uri=True, timeout=15)
try:
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    cur.execute("PRAGMA user_version")
    out["user_version"] = cur.fetchone()[0]
    cur.execute("SELECT type, name, sql FROM sqlite_master")
    rows = [dict(r) for r in cur.fetchall()]
    out["ddl_objects"] = len(rows)

    def _h(text):
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    out["ddl_sha16"] = _h("\n".join(sorted(
        "%s|%s|%s" % (r["type"], r["name"], r["sql"]) for r in rows)))
    out["ddl_sha16_empty"] = _h("".join(sorted(
        "%s|%s|%s" % (r["type"], r["name"], r["sql"]) for r in rows)))
    tables = sorted(r["name"] for r in rows
                    if r["type"] == "table"
                    and not r["name"].startswith("sqlite_"))
    out["tables"] = len(tables)
    out["table_names_hash"] = _h("\n".join(tables))
    out["table_names_hash_empty"] = _h("".join(tables))
    out["tables_sample"] = tables[:8]
    try:
        cur.execute("SELECT COUNT(*) FROM schema_migrations")
        out["schema_migrations"] = cur.fetchone()[0]
    except Exception as exc:
        out["schema_migrations"] = "ERR:%s" % type(exc).__name__
    try:
        cur.execute(
            "SELECT index_name, generation, status, model, dims, "
            "substr(fingerprint,1,12) AS fp12, "
            "substr(config_revision,1,80) AS cfg "
            "FROM mca_embedding_index_generations "
            "ORDER BY index_name, generation")
        out["generations"] = [dict(r) for r in cur.fetchall()]
    except Exception as exc:
        out["generations"] = "ERR:%s" % type(exc).__name__
    try:
        cur.execute("SELECT COUNT(*) FROM mca_embedding_index_generations "
                    "WHERE config_revision LIKE 'model_swap:%'")
        out["model_swap_rows"] = cur.fetchone()[0]
    except Exception as exc:
        out["model_swap_rows"] = "ERR:%s" % type(exc).__name__
    try:
        cur.execute("SELECT status, COUNT(*) AS c FROM task_jobs "
                    "GROUP BY status ORDER BY status")
        out["task_jobs_by_status"] = [dict(r) for r in cur.fetchall()]
    except Exception as exc:
        out["task_jobs_by_status"] = "ERR:%s" % type(exc).__name__
finally:
    con.close()
print(json.dumps(out, ensure_ascii=False))
