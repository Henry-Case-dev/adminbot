"""D6-20 migration evidence: fresh DB reaches v49, table/index/book row exist."""
import asyncio
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\self-diag-01-0ccfa8fbf52b-fbaf7c20")

from services.database import DatabaseService


async def _run(path):
    db = DatabaseService(path)
    await db.initialize()
    await db.close()


def _read(path):
    conn = sqlite3.connect(path)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        table = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND "
            "name='self_diag_samples'").fetchone()
        index = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='index' AND "
            "name='idx_self_diag_samples_ts'").fetchone()
        book = conn.execute(
            "SELECT version, name FROM schema_migrations WHERE version=49"
        ).fetchall()
        return version, table, index, book
    finally:
        conn.close()


async def main():
    tmp = tempfile.mkdtemp(prefix="d6_migration_")
    path = os.path.join(tmp, "mig.db")
    await _run(path)
    first = _read(path)
    await _run(path)
    second = _read(path)
    print("db_path_kind=tmp")
    print("user_version_first=%s user_version_second=%s"
          % (first[0], second[0]))
    print("schema_migrations_v49_first=%s second=%s" % (first[3], second[3]))
    print("table_ddl=%s" % (first[1][0] if first[1] else None))
    print("index_ddl=%s" % (first[2][0] if first[2] else None))
    assert first[0] == 49 and second[0] == 49
    assert first[3] == [(49, "self_diag_samples_v49")]
    assert second[3] == first[3]
    assert first[1] and first[2]
    print("migration_ok=true reinit_noop=true")


if __name__ == "__main__":
    asyncio.run(main())
