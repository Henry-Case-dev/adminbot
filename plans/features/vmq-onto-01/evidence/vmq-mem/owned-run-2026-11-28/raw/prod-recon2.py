import sys
sys.path.insert(0, r"C:\Users\main\.config\opencode\WorkspaceData\accept\p0-hc")
import _ssh_common as S

SCRIPT = r"""
cd /var/www/admin_bot
python3 - <<'PY'
import sqlite3, json
c = sqlite3.connect("file:/var/www/admin_bot/local_database.db?mode=ro", uri=True)
c.execute("PRAGMA query_only=ON")
def one(sql, *a):
    return c.execute(sql, a).fetchall()
res = {}
res["user_version"] = one("PRAGMA user_version")[0][0]
for t in ("graph_facts","graph_facts_vec","edges","nodes","mca_entity_canonical",
          "mca_merge_events","mca_source_refs"):
    try: res[t] = one("SELECT COUNT(*) FROM %s" % t)[0][0]
    except Exception as e: res[t] = "ERR:%s" % str(e)[:60]
res["nodes_by_type"] = one("SELECT entity_type, COUNT(*) FROM nodes GROUP BY 1 ORDER BY 2 DESC")
res["canonical_by_type"] = one("SELECT entity_type, status, COUNT(*) FROM mca_entity_canonical GROUP BY 1,2")
res["vasya_user"] = one("SELECT COUNT(*) FROM nodes WHERE entity_name IN ('Вася','Васю','Васе') AND entity_type='user'")[0][0]
res["vasya_fact"] = one("SELECT COUNT(*) FROM nodes WHERE entity_name IN ('Вася','Васю','Васе') AND entity_type='fact'")[0][0]
res["edges_chat_top"] = one("SELECT chat_id, COUNT(*) FROM edges GROUP BY 1 ORDER BY 2 DESC LIMIT 5")
res["gens"] = one("SELECT index_name, generation, status, provider FROM mca_embedding_index_generations")
print(json.dumps(res, ensure_ascii=False, default=str))
PY
"""
c = S.connect()
try:
    code, out = S.run(c, SCRIPT, timeout=120)
finally:
    c.close()
print("EXIT", code)
print(out)
