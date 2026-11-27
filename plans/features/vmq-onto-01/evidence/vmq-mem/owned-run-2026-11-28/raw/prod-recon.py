"""Reviewer-owned production recon (READ-ONLY, one SSH connection)."""
import json
import sys
sys.path.insert(0, r"C:\Users\main\.config\opencode\WorkspaceData\accept\p0-hc")
import _ssh_common as S

SCRIPT = r'''
set -e
cd /var/www/admin_bot
echo "HEAD=$(git rev-parse HEAD 2>/dev/null)"
echo "VERSION=$(cat VERSION 2>/dev/null || true)"
echo "SERVICE=$(systemctl is-active admin_bot)"
ls -la local_database.db 2>/dev/null || ls -la *.db 2>/dev/null | head -5
DB=$(ls -1 local_database.db 2>/dev/null | head -1)
echo "DBSIZE=$(stat -c%s "$DB")"
sqlite3 "file:$DB?mode=ro" <<'SQL'
PRAGMA query_only=ON;
SELECT 'user_version', * FROM pragma_user_version;
SELECT 'graph_facts', COUNT(*) FROM graph_facts;
SELECT 'graph_facts_vec', COUNT(*) FROM graph_facts_vec;
SELECT 'edges', COUNT(*) FROM edges;
SELECT 'nodes', COUNT(*) FROM nodes;
SELECT 'nodes_user', COUNT(*) FROM nodes WHERE entity_type='user';
SELECT 'canonical_total', COUNT(*) FROM mca_entity_canonical;
SELECT 'canonical_active', COUNT(*) FROM mca_entity_canonical WHERE status='active';
SELECT 'canonical_by_type', entity_type, COUNT(*) FROM mca_entity_canonical GROUP BY entity_type;
SELECT 'merge_events', COUNT(*) FROM mca_merge_events;
SELECT 'vasya_user_nodes', COUNT(*) FROM nodes WHERE entity_name IN ('Вася','Васю','Васе') AND entity_type='user';
SELECT 'vasya_fact_nodes', COUNT(*) FROM nodes WHERE entity_name IN ('Вася','Васю','Васе') AND entity_type='fact';
SELECT 'generations', index_name, generation, status, provider FROM mca_embedding_index_generations;
SQL
'''

code, out = 0, ""
c = S.connect()
try:
    code, out = S.run(c, SCRIPT, timeout=90)
finally:
    c.close()
print("EXIT", code)
print(out)
