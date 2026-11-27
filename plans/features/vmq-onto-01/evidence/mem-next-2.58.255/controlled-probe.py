"""VMQ-MEM-NEXT controlled probe on the DEPLOYED build (aa4e9098a, 2.58.255).

Read-only with respect to everything except the DERIV copy, which is created
from SRC_DB through SQLite's online backup on a `mode=ro` source connection.
Product code is NOT patched: instrumentation only (spies that call the
originals, a rerank double, a counting wrapper around MemoryManager._embed).

Purpose (one run, one derivative):
  * Q_CTRL  «Что сейчас с работой?»  -> VMQ-NEXT-03 controlled positive case
    (empty valid rerank verdict must not drop the protected lexical row 2242)
  * Q_C2    «Какие сейчас планы на выходные?» -> VMQ-NEXT-04 C2 under auto
  * Q_A1    «напиши юмористический рассказ об основных шизах конфы» -> the
    positive lexical-row case (RC4 A2) and the producer threshold on auto
  * RC4     old/new FTS pool distributions, shared_ge_2 at k=32/64, accepted
    old-year row, explicit-year token filter (D4)

Every block runs with MODE=empty + RERANK_SEAM=method, so `rerank_rag_facts`
costs ZERO provider calls; only period-vector embeddings (if the leg is
accepted) are provider calls, and they are counted.
"""
import asyncio
import collections
import datetime
import hashlib
import json
import logging
import os
import re
import sqlite3
import sys
import time
import traceback

CODE_ROOT = os.environ["CODE_ROOT"]
SRC_DB = os.environ["SRC_DB"]
DERIV = os.environ["DERIV"]
OUT = os.environ["OUT"]
ENV_FILE = os.environ["ENV_FILE"]
PLAN_ACT = os.environ.get("PLAN_ACT", "")
SELECTION = os.environ.get("SELECTION", "0") == "1"
REUSE = os.environ.get("REUSE", "0") == "1"
PLAN = os.environ.get("PLAN", "")  # "Q_C2:auto,Q_A1:auto"; empty = default plan
EMBED_STUB = os.environ.get("EMBED_STUB", "")  # "unavailable" = declared fixture

sys.path.insert(0, CODE_ROOT)
from dotenv import load_dotenv as _ld  # noqa: E402
_ld(ENV_FILE)

from config.settings import settings  # noqa: E402
import services.direct_chat_service as dcs  # noqa: E402
import services.chat_params as cparams  # noqa: E402
from services.database import DatabaseService  # noqa: E402
from services.summary_memory import MemoryManager  # noqa: E402
from services.llm_client import LLMClient  # noqa: E402
import aiosqlite  # noqa: E402
from services.mca_retrieval_context import (  # noqa: E402
    RetrievalRequest,
    _period_fts_keywords,
    _tokenize,
    period_subject_shared,
    period_subject_stems,
    resolve_period_intent,
    retrieve,
    select_period_rows,
)
from services.summary_memory import build_fts_query  # noqa: E402
from services.text_morphology import stem_word  # noqa: E402

CHAT = -1002661910336
LIMIT = 10
CAP = 2000
Q_CTRL = "Что сейчас с работой?"
Q_C2 = "Какие сейчас планы на выходные?"
Q_A1 = "напиши юмористический рассказ об основных шизах конфы"
Q_EXPLICIT = "что известно о конфликте Корсара с Олей в 2025 году?"
NUM_LINE = re.compile(r"^\s*(\d+)\.\s")
YEAR_RE = re.compile(r"(20\d\d)")
FACT_RE = re.compile(r"fact:(\d+)")
MSG_RE = re.compile(r"msg:(\d+)")

EMBED = {"calls": 0, "errors": 0}


class Hot:
    def __init__(self, over):
        self.over = dict(over)

    def get(self, key, default=None):
        return self.over.get(key, default)


HOT = Hot({
    "flags.graph_rag_enabled": True,
    "flags.chat_rag_rerank_enabled": True,
    "flags.relations_tone_enabled": False,
    "memory.nostalgia_layer_a_enabled": False,
    "limits.graph_rag_facts_limit": LIMIT,
    "limits.graph_rag_context_max_chars": CAP,
})
dcs.hot = HOT

CPG = []
_orig_cp_g = cparams.get_chat_param


async def _rec_cp_g(chat_id, key, default=None):
    val = await _orig_cp_g(chat_id, key, default)
    CPG.append({"chat": int(chat_id), "key": str(key), "default": default,
                "resolved": val})
    return val


dcs._cp_g = _rec_cp_g


class RerankStub:
    """MODE=empty: the seam/method returns a VALID empty verdict; 0 provider
    calls. Every other attribute is delegated to the real LLMClient."""

    def __init__(self, real, keep=3):
        self._real = real
        self.keep = keep
        self.calls = 0
        self.raw = []
        self._chat_model = "harness-empty-verdict"
        self._base_url = "harness://local"

    def __getattr__(self, item):
        return getattr(self._real, item)

    async def generate(self, messages, **kwargs):
        self.calls += 1
        self.raw.append('{"selected": []}')
        return '{"selected": []}'


class Msg:
    def __init__(self, text):
        self.text = text


def sha(text):
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def year_of(row):
    return dcs._rag_row_year(row)


def years_of(rows):
    out = {}
    for row in rows:
        y = year_of(row)
        out[str(y)] = out.get(str(y), 0) + 1
    return out


def _year(ts):
    try:
        return datetime.datetime.fromtimestamp(
            int(ts), datetime.timezone.utc).year
    except Exception:
        return None


def parse_block(block):
    lines = [ln for ln in str(block or "").splitlines()
             if ln.strip() and not ln.startswith("<RAG_Memory")
             and not ln.startswith("</RAG_Memory")]
    years, ids = {}, []
    for ln in lines:
        ys = YEAR_RE.findall(ln)
        key = ys[0] if ys else "none"
        years[key] = years.get(key, 0) + 1
        ids.extend(FACT_RE.findall(ln))
        ids.extend(MSG_RE.findall(ln))
    return {"rows": len(lines), "years": years, "ids": ids}


def parse_rag_log(line):
    out = {}
    for part in str(line).split("|")[1:]:
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def make_deriv():
    if REUSE and os.path.exists(DERIV):
        return {"seconds": 0.0, "bytes": os.path.getsize(DERIV),
                "reused": True}
    if os.path.exists(DERIV):
        os.remove(DERIV)
    src = sqlite3.connect("file:%s?mode=ro" % SRC_DB.replace("\\", "/"),
                          uri=True)
    dst = sqlite3.connect(DERIV)
    t0 = time.monotonic()
    with dst:
        src.backup(dst, pages=4096)
    dst.close()
    src.close()
    return {"seconds": round(time.monotonic() - t0, 1),
            "bytes": os.path.getsize(DERIV)}


async def run_block(db, mem, query, policy):
    dcs.hot = HOT
    llm = mem.llm
    llm.calls = 0
    llm.raw = []
    CPG.clear()
    svc = dcs.DirectChatService(memory=mem, db=db, llm=None, aliases=None)
    captured, calls, holder = {}, [], {}
    seam_calls = {"n": 0}
    orig_seam = mem.rerank_rag_facts

    async def seam_double(q, facts):
        seam_calls["n"] += 1
        return []

    mem.rerank_rag_facts = seam_double
    orig_retrieve = dcs.DirectChatService.__dict__["_rag_retrieve"].__func__

    async def spy_retrieve(db_, memory, chat_id, query_, channels, limit,
                           policy_, **kw):
        t0 = time.monotonic()
        res = await orig_retrieve(db_, memory, chat_id, query_, channels,
                                  limit, policy_, **kw)
        try:
            rows = dcs.DirectChatService._rag_rows_from_result(res, limit)
        except Exception:
            rows = []
        calls.append({
            "channels": list(channels), "limit": int(limit), "policy": policy_,
            "period_fill": bool(kw.get("period_fill")),
            "lexical_stem": bool(kw.get("lexical_stem")),
            "include_archived": bool(kw.get("include_archived")),
            "exclude_years": sorted(kw.get("exclude_years") or ()),
            "pool_rows": len(rows), "pool_years": years_of(rows),
            "period_meta": (dict(getattr(res, "period_fill", None) or {})
                            if isinstance(getattr(res, "period_fill", None),
                                          dict) else None),
            "ms": int((time.monotonic() - t0) * 1000)})
        return res

    dcs.DirectChatService._rag_retrieve = staticmethod(spy_retrieve)
    orig_rows = svc._rag_unified_rows

    async def spy_rows(*a, **k):
        r = await orig_rows(*a, **k)
        holder["rows"] = r
        return r

    svc._rag_unified_rows = spy_rows
    orig_build = dcs.build_rag_context

    def spy_build(items, **kw):
        captured["items"] = [tuple(i) for i in items]
        return orig_build(items, **kw)

    class H(logging.Handler):
        def emit(self, record):
            try:
                captured.setdefault("logs", []).append(
                    "%s::%s" % (record.name, record.getMessage()))
            except Exception:
                pass

    handler = H()
    lg = logging.getLogger("services.direct_chat_service")
    lg2 = logging.getLogger("services.summary_memory")
    old_level, old_level2 = lg.level, lg2.level
    lg.setLevel(logging.INFO)
    lg2.setLevel(logging.INFO)
    lg.addHandler(handler)
    lg2.addHandler(handler)
    dcs.build_rag_context = spy_build
    started = time.monotonic()
    block, err = "", None
    extra = {}
    if PLAN_ACT:
        extra["plan_act"] = PLAN_ACT
    if SELECTION:
        extra["selection_mode"] = True
    try:
        block, _hint = await svc._build_rag_block(
            CHAT, Msg(query), "", memory_scope=policy, subject_name=None,
            subject_uid=None, **extra)
    except Exception:
        err = traceback.format_exc()[-1500:]
    finally:
        dcs.build_rag_context = orig_build
        lg.removeHandler(handler)
        lg2.removeHandler(handler)
        lg.setLevel(old_level)
        lg2.setLevel(old_level2)
        dcs.DirectChatService._rag_retrieve = staticmethod(orig_retrieve)
        mem.rerank_rag_facts = orig_seam
    elapsed = int((time.monotonic() - started) * 1000)

    rows = holder.get("rows")
    period_keys = dcs._rag_period_keys(rows) if isinstance(rows, list) else set()
    judged_keys = (dcs._rag_period_judged_keys(rows)
                   if isinstance(rows, list) else set())
    protected_keys = period_keys - judged_keys
    period_rows = []
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict) or not row.get("period_fill"):
                continue
            key = row.get("item_id") or (row.get("origin"), row.get("fact"))
            period_rows.append({
                "id": row.get("id"), "year": year_of(row),
                "proxy": dcs._rag_subject_proxy_of(row),
                "protected": key in protected_keys,
                "stems_shared": row.get("stems_shared"),
                "stems_shared_reason": row.get("stems_shared_reason")})
    pool = getattr(svc, "_rag_period_pool", None) or {}
    pool_rows = []
    for row in (pool.get("rows") or ()):
        if not isinstance(row, dict):
            continue
        pool_rows.append({
            "id": row.get("id"), "year": year_of(row),
            "proxy": dcs._rag_subject_proxy_of(row),
            "stems_shared": row.get("stems_shared"),
            "stems_shared_reason": row.get("stems_shared_reason"),
            "recheck_shared": dcs._rag_subject_shared(
                dcs._rag_subject_stems(query), row.get("fact"))})
    info = parse_block(block)
    rag_line = ""
    for line in captured.get("logs", []):
        if "direct: rag block" in line:
            rag_line = line
    typed_empty = [l for l in captured.get("logs", [])
                   if "valid EMPTY" in str(l)]
    block_ids = set(info["ids"])
    return {
        "query": query, "policy": policy,
        "seam_calls": seam_calls["n"],
        "sha_block": sha(block), "block_len": len(block),
        "block_empty": not bool(str(block or "").strip()),
        "block": block,
        "block_ids": info["ids"], "block_rows": info["rows"],
        "block_years": info["years"],
        "retrieval_calls": calls,
        "rows_returned_n": len(rows) if isinstance(rows, list) else None,
        "rows_returned": ([{"id": r.get("id"), "year": year_of(r),
                            "period_fill": bool(r.get("period_fill")),
                            "proxy": dcs._rag_subject_proxy_of(r),
                            "stems_shared": r.get("stems_shared")}
                           for r in rows] if isinstance(rows, list) else None),
        "period_rows": period_rows,
        "period_protected_n": len(protected_keys),
        "period_protected_in_block": [str(r["id"]) for r in period_rows
                                      if r["protected"] and str(r["id"]) in block_ids],
        "period_pool_n": len(pool_rows), "period_pool_rows": pool_rows,
        "period_stats_service": dict(getattr(svc, "_rag_period_stats", None) or {}),
        "rag_log": rag_line, "rag_counts": parse_rag_log(rag_line),
        "typed_empty_log": typed_empty[:4],
        "rerank_calls": llm.calls, "rerank_raw": list(llm.raw)[:2],
        "cp_g_calls": list(CPG),
        "rendered_items": len(captured.get("items") or ()),
        "elapsed_ms": elapsed, "error": err,
    }


def _old_stems(text):
    out = set()
    for word in _tokenize(text):
        stem = stem_word(str(word))
        if len(stem) >= 4:
            out.add(stem)
    return out


def _dist(rows, stems):
    dist = collections.Counter(
        period_subject_shared(stems, row["fact"]) for row in rows)
    return {
        "count": len(rows),
        "years": {}, "shared": {str(k): v for k, v in sorted(dist.items())},
        "shared_ge_2": sum(v for k, v in dist.items() if k >= 2),
    }


def _rows_from(path, match, limit):
    c = sqlite3.connect(
        "file:" + path.replace("\\", "/") + "?mode=ro&immutable=1", uri=True)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA query_only=ON")
    try:
        rows = c.execute(
            "SELECT f.id, f.fact, f.message_timestamp, f.created_at, "
            "COALESCE(f.message_timestamp, f.created_at) AS rag_ts "
            "FROM graph_facts_fts JOIN graph_facts f "
            "ON f.id = graph_facts_fts.rowid "
            "WHERE graph_facts_fts MATCH ? AND f.chat_id = ? "
            "AND f.status IN ('confirmed','archived_belief','archived_fact') "
            "ORDER BY graph_facts_fts.rank LIMIT ?",
            (match, CHAT, limit)).fetchall()
    finally:
        c.close()
    return [dict(row) for row in rows]


async def rc4_measure():
    old_kw = _period_fts_keywords(_tokenize(Q_A1), explicit_year=False)
    new_kw = _period_fts_keywords(_tokenize(Q_A1), explicit_year=False)
    old_match = build_fts_query(old_kw, mode="prefix_or_stem")
    new_match = build_fts_query(new_kw, mode="prefix_or_stem_short")
    old_stems = _old_stems(Q_A1)
    new_stems = period_subject_stems(Q_A1)
    a2 = {"old_match": old_match, "new_match": new_match}
    for limit in (32, 64):
        a2[str(limit)] = {
            "old": _dist(_rows_from(DERIV, old_match, limit), old_stems),
            "new": _dist(_rows_from(DERIV, new_match, limit), new_stems),
        }
    a2["shizah_total"] = {
        "old": len(_rows_from(DERIV,
                              build_fts_query(["шизах"], mode="prefix_or_stem"),
                              1000)),
        "new": len(_rows_from(DERIV,
                              build_fts_query(["шизах"],
                                              mode="prefix_or_stem_short"),
                              1000)),
    }

    d_old_kw = _period_fts_keywords(_tokenize(Q_EXPLICIT), explicit_year=False)
    d_new_kw = _period_fts_keywords(_tokenize(Q_EXPLICIT), explicit_year=True)
    d_stems = period_subject_stems(Q_EXPLICIT, explicit_year=True)
    d_old_match = build_fts_query(d_old_kw, mode="prefix_or_stem_short")
    d_new_match = build_fts_query(d_new_kw, mode="prefix_or_stem_short")
    d4 = {
        "old_match": d_old_match, "new_match": d_new_match,
        "old_has_2025": '"2025"*' in d_old_match,
        "new_has_2025": '"2025"*' in d_new_match,
        "old_has_godu": '"году"*' in d_old_match,
        "new_has_godu": '"году"*' in d_new_match,
        "new_pool_64": _dist(_rows_from(DERIV, d_new_match, 64), d_stems),
    }

    ds = DatabaseService(DERIV)
    uri = "file:" + DERIV.replace("\\", "/") + "?mode=ro&immutable=1"
    ds.db = await aiosqlite.connect(uri, uri=True)
    ds.db.row_factory = aiosqlite.Row
    await ds.db.execute("PRAGMA query_only=ON")
    try:
        bounds = (int(datetime.datetime(2025, 1, 1, tzinfo=datetime.timezone.utc).timestamp()),
                  int(datetime.datetime(2025, 12, 31, 23, 59, 59,
                                        tzinfo=datetime.timezone.utc).timestamp()))
        intent = resolve_period_intent(Q_EXPLICIT, memory_scope="auto")
        res = await retrieve(ds, None, RetrievalRequest(
            chat_id=CHAT, query=Q_EXPLICIT, mode="specific", top_k=32,
            channels=("lexical",), preserve_channel_order=True,
            include_self=True, include_direct_reply=True,
            memory_scope="auto", lexical_stem=True, include_archived=True,
            period_fill=True, period_intent=intent,
            time_from=bounds[0], time_to=bounds[1],
            lexical_time_window=True, lexical_window_rank=True))
        delivered_years = collections.Counter(
            _year(c.sent_at) for c in res.candidates or () if c.sent_at)
        explicit = {
            "candidates": len(res.candidates or ()),
            "years": {str(k): v for k, v in sorted(delivered_years.items())},
            "has_2024": 2024 in delivered_years,
            "has_2026": 2026 in delivered_years,
        }
        for policy in ("historical", "auto"):
            a2_intent = resolve_period_intent(Q_A1, memory_scope=policy)
            a2_res = await retrieve(ds, None, RetrievalRequest(
                chat_id=CHAT, query=Q_A1, mode="specific", top_k=64,
                channels=("lexical",), preserve_channel_order=True,
                include_self=True, include_direct_reply=True,
                memory_scope=policy, lexical_stem=True,
                include_archived=True, period_fill=True,
                period_intent=a2_intent))
            a2_rows = [dict(row) for row in (a2_res.fact_rows or ())]
            accepted, sel = select_period_rows(
                a2_rows, query=Q_A1, intent=a2_intent, policy=policy, slots=2)
            years = collections.Counter(
                _year(row.get("message_timestamp") or row.get("created_at")
                      or row.get("rag_ts")) for row in accepted)
            shared = collections.Counter(
                period_subject_shared(Q_A1, row.get("fact")) for row in accepted)
            a2_accept = {
                "policy": policy,
                "fact_rows": len(a2_rows),
                "accepted": len(accepted),
                "accepted_years": {str(k): v for k, v in sorted(years.items())},
                "accepted_ids": [row.get("id") for row in accepted],
                "accepted_shared": {str(k): v for k, v in sorted(shared.items())},
                "strict_passed": sel.get("lexical_strict_passed"),
                "soft_fallback": sel.get("soft_fallback"),
                "pool_shared": {str(k): v for k, v in sorted(collections.Counter(
                    period_subject_shared(Q_A1, row.get("fact"))
                    for row in a2_rows).items())},
                "pool_rows": len(a2_rows),
            }
            a2["accept_" + policy] = a2_accept
    finally:
        await ds.db.close()
    return {"a2_short_stem": a2, "d4_year_tokens": d4,
            "explicit_year_no_leak": explicit}


async def main():
    t_start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    out = {"meta": {
        "code_root": CODE_ROOT,
        "src_db": SRC_DB, "deriv": DERIV, "env_file": ENV_FILE,
        "channels": list(dcs.DirectChatService._RAG_FACT_CHANNELS),
        "period_channels": list(dcs.DirectChatService._RAG_PERIOD_CHANNELS),
        "period_pool": dcs.DirectChatService._RAG_PERIOD_POOL,
        "min_stems": dcs.DirectChatService._RAG_PERIOD_MIN_STEMS,
        "slot_div": dcs.DirectChatService._RAG_PERIOD_SLOT_DIV,
        "limit": LIMIT, "cap": CAP,
        "plan_act": PLAN_ACT, "selection_mode": SELECTION,
        "embed_stub": EMBED_STUB, "reuse_deriv": REUSE,
        "started": t_start}}
    import subprocess
    for key, ref in (("git_head", "HEAD"),
                     ("blob_dcs", "HEAD:services/direct_chat_service.py"),
                     ("blob_mca", "HEAD:services/mca_retrieval_context.py"),
                     ("blob_sm", "HEAD:services/summary_memory.py")):
        try:
            out["meta"][key] = subprocess.check_output(
                ["git", "-C", CODE_ROOT, "rev-parse", ref],
                text=True).strip()
        except Exception:
            out["meta"][key] = "unknown"

    out["src"] = {"bytes": os.path.getsize(SRC_DB),
                  "sha256": file_sha(SRC_DB)}
    out["deriv"] = make_deriv()

    db = DatabaseService(DERIV)
    await db.initialize()
    con = sqlite3.connect(DERIV)
    con.execute("PRAGMA query_only=ON")
    out["deriv"]["quick_check"] = con.execute("PRAGMA quick_check").fetchone()[0]
    out["deriv"]["user_version"] = con.execute("PRAGMA user_version").fetchone()[0]
    out["deriv"]["tables"] = con.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
    out["deriv"]["graph_facts"] = con.execute(
        "SELECT COUNT(*) FROM graph_facts").fetchone()[0]
    out["deriv"]["mca_events"] = con.execute(
        "SELECT COUNT(*) FROM mca_events").fetchone()[0]
    con.close()
    # vec0 is an extension: count it on a connection that loads sqlite_vec
    try:
        import sqlite_vec
        vc = sqlite3.connect("file:%s?mode=ro" % DERIV.replace("\\", "/"),
                             uri=True)
        vc.enable_load_extension(True)
        vc.load_extension(sqlite_vec.loadable_path())
        out["deriv"]["graph_facts_vec"] = vc.execute(
            "SELECT COUNT(*) FROM graph_facts_vec").fetchone()[0]
        vc.close()
    except Exception:
        out["deriv"]["graph_facts_vec"] = "ERR:%s" % traceback.format_exc()[-200:]

    client = LLMClient(base_url=settings.LLM_BASE_URL,
                       api_key=settings.LLM_API_KEY,
                       chat_model=settings.LLM_MODEL_NAME,
                       embed_model=settings.EMBEDDING_MODEL_NAME)
    mem = MemoryManager(db, client)
    out["vec"] = {"available": bool(await mem.initialize()),
                  "dim": getattr(mem, "_vec_dim", None),
                  "off_reason": getattr(mem, "_vec_off_reason", None)}
    try:
        out["vec"]["period_guard"] = await mem._period_vector_guard()
        out["vec"]["identity_fp"] = mem._identity_fingerprint()
    except Exception:
        out["vec"]["period_guard"] = "ERR:%s" % traceback.format_exc()[-300:]

    # count embeddings (provider calls) without changing behaviour;
    # EMBED_STUB=unavailable is a DECLARED fixture: the leg reports
    # `embed_unavailable` instead of reaching the provider (0 calls).
    _orig_embed = mem._embed

    async def _counted_embed(*a, **k):
        if EMBED_STUB == "unavailable":
            return []
        EMBED["calls"] += 1
        try:
            return await _orig_embed(*a, **k)
        except Exception:
            EMBED["errors"] += 1
            raise

    mem._embed = _counted_embed
    mem.llm = RerankStub(client)
    out["config"] = {
        "rerank_flag_settings_default": settings.CHAT_RAG_RERANK_ENABLED,
        "typed_reranker": getattr(settings, "MCA_TYPED_RERANKER_ENABLED", None),
        "llm_model": settings.LLM_MODEL_NAME,
        "embed_model": settings.EMBEDDING_MODEL_NAME,
        "llm_base_host": settings.LLM_BASE_URL}

    plan = [
        ("Q_CTRL", Q_CTRL, ["historical", "auto"]),
        ("Q_C2", Q_C2, ["auto", "historical"]),
        ("Q_A1", Q_A1, ["auto", "historical"]),
    ]
    if PLAN:
        wanted = {}
        for item in PLAN.split(","):
            tag, _, policy = item.partition(":")
            wanted.setdefault(tag, []).append(policy)
        plan = [(tag, {"Q_CTRL": Q_CTRL, "Q_C2": Q_C2, "Q_A1": Q_A1}[tag],
                 policies) for tag, policies in wanted.items()]
    out["blocks"] = []
    for tag, question, policies in plan:
        for policy in policies:
            r = await run_block(db, mem, question, policy)
            r["item_key"] = tag
            out["blocks"].append(r)
            print("Q %-7s %-10s empty=%s rows=%d years=%s protected=%s "
                  "period_rows=%d pool=%d kept=%s despite_empty=%s leg=%s "
                  "proxy=%s %s"
                  % (tag, policy, r["block_empty"], r["block_rows"],
                     r["block_years"], r["period_protected_in_block"],
                     len(r["period_rows"]), r["period_pool_n"],
                     r["rag_counts"].get("period_kept"),
                     r["rag_counts"].get("period_kept_despite_empty"),
                     r["rag_counts"].get("period_vector_leg"),
                     r["rag_counts"].get("subject_proxy"),
                     ("ERR" if r["error"] else "")), flush=True)

    out["rc4"] = await rc4_measure()
    out["provider_calls"] = {"rerank": sum(b["rerank_calls"] for b in out["blocks"]),
                             "embed": EMBED["calls"],
                             "embed_errors": EMBED["errors"]}
    out["meta"]["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("PROVIDER_CALLS", json.dumps(out["provider_calls"]))
    print("WROTE", OUT)
    await db.db.close()


if __name__ == "__main__":
    asyncio.run(main())
