"""VMQ-MEM-07 vector-leg execution check on the deployed build (c974d3b8 = 2.58.256).

Purpose: establish whether the period vector leg now executes and returns rows on the
same read-only archive, WITHOUT any provider call. The query embedding transport is
replaced by a *replayed stored vector* taken from the archive's own index
(graph_facts_vec), so:

  * everything else runs the deployed production code unchanged
    (retrieve() -> period_fill -> MemoryManager.period_fill_candidates -> KNN SQL);
  * the vector is a genuine 3072-d point of the same embedding space, but it is NOT
    the provider embedding of the query string. Metrics from this run are therefore
    labelled `vector_proxy`, not `query_embedding`.

No writes to the DB (read-only URI + PRAGMA query_only), no network, no settings.
"""
import asyncio
import datetime
import json
import os
import sqlite3
import struct
import sys

RUN = os.path.dirname(os.path.abspath(__file__))
PROBE = os.path.join(RUN, "mem07_probe.py")
WT = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\vmq-onto-01-3689dd92710d-4c14b2f8"
SNAP = r"C:\Users\main\.config\opencode\WorkspaceData\accept\p0-hc\snapshot-2.58.225.db"
OUT = os.path.join(RUN, "mem07_vector_result.json")
CHAT = -1002661910336

sys.path.insert(0, WT)
os.chdir(WT)

import aiosqlite  # noqa: E402
from services.database import DatabaseService  # noqa: E402
from services.summary_memory import MemoryManager  # noqa: E402

# --- load the committed probe as a library (same metrics code, no execution) -----
_src = open(PROBE, encoding="utf-8-sig").read().replace("asyncio.run(main())", "")
P = {"__name__": "mem07_probe_lib"}
exec(compile(_src, PROBE, "exec"), P)

# per-class stored vector: fact keyword used to pick a real index vector
VECTOR_PICK = {
    "A1_auto": "шиз",
    "A1_historical": "шиз",
    "A1P_auto": "шиз",
    "A1P_historical": "шиз",
    "B_retell": "летопис",
    "C_person": "Лех",
    "D_conflict_2025": "Корсар",
    "E_diana_years": "Диан",
}


def ro():
    uri = "file:" + SNAP.replace("\\", "/") + "?mode=ro&immutable=1"
    c = sqlite3.connect(uri, uri=True)
    c.row_factory = sqlite3.Row
    import sqlite_vec
    c.enable_load_extension(True)
    sqlite_vec.load(c)
    c.enable_load_extension(False)
    c.execute("PRAGMA query_only=ON")
    return c


def unpack_vec(blob):
    if isinstance(blob, str):
        return json.loads(blob)
    return list(struct.unpack("<%df" % (len(bytes(blob)) // 4), bytes(blob)))


def pick_vectors(c):
    out = {}
    q = c.cursor()
    for cid, kw in VECTOR_PICK.items():
        row = q.execute(
            "SELECT f.id, f.fact, COALESCE(f.message_timestamp, f.created_at) ts, v.embedding "
            "FROM graph_facts f JOIN graph_facts_vec v ON v.rowid = f.id "
            "WHERE f.chat_id=? AND f.status='confirmed' AND f.fact LIKE ? "
            "ORDER BY (f.weight*f.importance) DESC, f.id DESC LIMIT 1",
            (CHAT, "%" + kw + "%")).fetchone()
        if row is None:
            out[cid] = None
            continue
        vec = unpack_vec(row["embedding"])
        out[cid] = {
            "source_fact_id": row["id"],
            "source_year": (datetime.datetime.fromtimestamp(
                int(row["ts"]), datetime.timezone.utc).year if row["ts"] else None),
            "dims": len(vec),
            "vector": vec,
        }
    return out


class ReplayLLM:
    """No network. Returns the currently selected stored vector for any text."""

    def __init__(self):
        self.vector = None

    async def embed(self, texts, *a, **k):
        return [list(self.vector) for _ in texts]

    async def generate(self, *a, **k):
        raise RuntimeError("no_llm")


async def main():
    ds = DatabaseService(SNAP)
    uri = "file:" + SNAP.replace("\\", "/") + "?mode=ro&immutable=1"
    ds.db = await aiosqlite.connect(uri, uri=True)
    ds.db.row_factory = aiosqlite.Row
    await ds.db.execute("PRAGMA query_only=ON")
    # load sqlite-vec on the archive connection (production MemoryManager init does
    # this itself; this probe sets the vec state directly, so load it here)
    import sqlite_vec
    await ds.db.enable_load_extension(True)
    await ds.db.load_extension(sqlite_vec.loadable_path())
    await ds.db.enable_load_extension(False)
    ds.touch_graph_facts = P["noop"]
    llm = ReplayLLM()
    mem = MemoryManager(ds, llm)

    # vec subsystem state as production has it: extension loaded, dims 3072,
    # embeddings available. The probe's archive connection is read-only, so the
    # production re-probe path (which issues CREATE TABLE) is short-circuited.
    mem._vec_available = True
    mem._vec_dim = 3072
    mem._vec_int8 = False
    mem._vec_off_reason = None

    async def _ensure_vec_retry():
        return True

    mem._ensure_vec_retry = _ensure_vec_retry

    async def _replay_embed(texts, *, priority=None):
        return [list(llm.vector) for _ in texts]

    mem._embed = _replay_embed

    sync = ro()
    try:
        refs_raw = P["build_references"](sync)
        vectors = pick_vectors(sync)
    finally:
        sync.close()

    result = {
        "artifact_kind": "mem07_vector_leg_execution_check",
        "measured_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "deployed_sha": "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c",
        "deployed_version": "2.58.256",
        "snapshot": {"path": SNAP, "chat_id": CHAT,
                     "sha256_expected": "b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7"},
        "embedding_transport": "replayed stored graph_facts_vec vector (no provider call)",
        "provider_calls": 0,
        "vector_sources": {},
        "scenarios": {},
    }

    refs = {
        "A": {"years": refs_raw["A"]["years"], "fact_ids": refs_raw["A"]["top_fact_ids"],
              "episode_ids": refs_raw["A"]["episode_ids"]},
        "B": {"years": [2022, 2023, 2024, 2025, 2026], "fact_ids": [],
              "episode_ids": refs_raw["B"]["lore_ids"]},
        "C": {"years": refs_raw["C"]["years"], "fact_ids": refs_raw["C"]["top_fact_ids"],
              "episode_ids": []},
        "D": {"years": [2025], "fact_ids": refs_raw["D"]["fact_ids"], "episode_ids": []},
        "E": {"years": refs_raw["E"]["years"], "fact_ids": refs_raw["E"]["top_fact_ids"],
              "episode_ids": []},
    }

    scenarios = [
        ("A1_auto", "напиши юмористический рассказ об основных шизах конфы", "auto", "A",
         {"subject_terms": ("шиз", "конф"), "strict_terms": ("шиз",), "strict_require": "any"}),
        ("A1_historical", "напиши юмористический рассказ об основных шизах конфы", "historical", "A",
         {"subject_terms": ("шиз", "конф"), "strict_terms": ("шиз",), "strict_require": "any"}),
        ("A1P_auto", "перескажи, что в чате писали про шизов и конфу", "auto", "A",
         {"subject_terms": ("шиз", "конф"), "strict_terms": ("шиз",), "strict_require": "any"}),
        ("A1P_historical", "перескажи, что в чате писали про шизов и конфу", "historical", "A",
         {"subject_terms": ("шиз", "конф"), "strict_terms": ("шиз",), "strict_require": "any"}),
        ("B_retell", "перескажи историю конфы с самого начала", "historical", "B",
         {"subject_terms": ("конф", "лор", "летопис")}),
        ("C_person", "охарактеризуй Леху по его сообщениям в чате", "auto", "C",
         {"subject_terms": ("лех", "вдовин")}),
        ("D_conflict_2025", "что известно о конфликте Корсара с Олей в 2025 году?", "auto", "D",
         {"subject_terms": ("корсар", "конфликт"), "target_year": 2025,
          "target_message_id": P["CONFLICT_MSG"]}),
        ("E_diana_years", "как менялось отношение чата к Диане за годы?", "historical", "E",
         {"subject_terms": ("диан",), "strict_terms": ("диан", "отнош"), "strict_require": "all"}),
    ]

    try:
        for cid, query, policy, rkey, opts in scenarios:
            src = vectors.get(cid)
            if not src:
                result["scenarios"][cid] = {"error": "no stored vector"}
                continue
            llm.vector = src["vector"]
            print("START", cid, flush=True)
            result["vector_sources"][cid] = {k: v for k, v in src.items() if k != "vector"}
            res = await P["run_scenario"](ds, mem, cid, query, policy,
                                          refs=refs[rkey], **opts)
            pf = res.get("period_fill") or {}
            # self-retrieval check: the source fact must be the nearest neighbour
            self_dist = None
            try:
                cur = await ds.db.execute(
                    "SELECT distance FROM graph_facts_vec WHERE embedding MATCH ? AND k = 1",
                    (json.dumps(src["vector"]),))
                got = await cur.fetchone()
                self_dist = (float(got["distance"]) if got is not None else None)
            except Exception as exc:
                self_dist = "ERR %s" % type(exc).__name__
            res["vector_proxy"] = {
                "source_fact_id": src["source_fact_id"],
                "source_year": src["source_year"],
                "dims": src["dims"],
                "self_knn_distance": self_dist,
                "period_vector_leg": pf.get("vector_leg"),
                "period_vector_rows": pf.get("vector_rows"),
                "period_knn_ms": pf.get("knn_ms"),
                "period_vector_admission": pf.get("vector_admission"),
            }
            result["scenarios"][cid] = res
            print("VECTOR", cid, "leg", pf.get("vector_leg"), "rows", pf.get("vector_rows"),
                  "years", res.get("delivered_years"), "cov", res.get("coverage_ratio"),
                  "self_dist", self_dist)
    finally:
        await ds.db.close()

    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
    print("WROTE", OUT, os.path.getsize(OUT))


if __name__ == "__main__":
    # aiosqlite worker threads can keep the interpreter alive after an exception;
    # exit explicitly so a failed run never hangs the harness.
    rc = 0
    try:
        asyncio.run(main())
    except BaseException as exc:  # noqa: BLE001 - harness: report and exit
        import traceback
        traceback.print_exc()
        rc = 1
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)
