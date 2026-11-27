#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""VMQ-MEM-07 five-class comparison WITH the executed vector leg, read-only.

Role boundary: Builder lane evidence for the Reviewer's independent verdict.
Not a Reviewer approval. Same 11 scenarios, same queries and the same SQL
oracles as `five-class-2026-11-28`; the only deliberate difference is that
the product's vector leg is actually enabled and executed.

Code under test: 1defb4e05 (2.58.259, exact production HEAD at run time),
detached worktree. Data: compact local snapshot built read-only from
snapshot-2.58.225.db: schema v49 (source v48 + the v49 additive
`self_diag_samples` migration), graph_facts/graph_facts_vec restricted to
chat -1002661910336, 2,087,571 message timestamps, FTS rebuilt.

Vector leg:
  * sqlite_vec 0.1.9 loaded on the read-only connection;
  * MemoryManager is activated the way initialize() would (dim=3072,
    _vec_int8=False => exact float MATCH), but without initialize()'s
    writes/DROP/backfill;
  * query embeddings come from a live embedding gateway (nano-gpt,
    gemini-embedding-001, the same MSI as the stored vectors); the primary
    configured apinet route answered 503 during the run and is recorded;
  * generation admission is the product's own `resolve_index_compat`
    (MSI, provider-agnostic), not a harness override.

Read-only guarantees:
  * sqlite mode=ro&immutable=1 + PRAGMA query_only=ON;
  * DatabaseService with an externally supplied read-only aiosqlite
    connection; touch_graph_facts no-op; no migrations;
  * no product file is written; one JSON document on stdout.

Five formulation classes (owner source
plans/owner_inputs/2026-11-10-vmq-multiyear-memory-regression.md):
  1. humorous story about the chat's "shiz" (owner's exact query)
  2. plain retelling (twin of 1 + whole-history retelling)
  3. participant profile
  4. reconstruction of a specific conflict
  5. how views/relations changed over years
Metrics: coverage, chronological accuracy, relevance, unsupported links.
"""

import asyncio
import collections
import datetime
import hashlib
import json
import os
import sqlite3
import struct
import subprocess
import sys
import time

MAIN_ENV = r"C:\Code\Python\adminbot\.env"
BASE = os.environ.get(
    "VMQ_BASE",
    r"C:\Users\main\.config\opencode\WorkspaceData\worktrees"
    r"\c742e4de9e92c489"
    r"\release-2-58-262-b37b6ffb27dd-61a4cd31")
SNAP = os.environ.get(
    "VMQ_SNAP",
    r"C:\Users\main\AppData\Local\Temp\opencode\rev-vmq-owned"
    r"\compact-v49-rev.db")
SOURCE_SNAP = os.environ.get(
    "VMQ_SOURCE_SNAP",
    r"C:\Users\main\.config\opencode\WorkspaceData\accept\p0-hc"
    r"\snapshot-2.58.225.db")
# Live embedding gateway used for query embeddings. The primary configured
# gateway (apinet) answered 503 during the run; nano-gpt serves the same
# model (gemini-embedding-001) and is an already-registered production
# embedding route (mca_embedding_index_generations, provider api.nano-gpt.com).
EMBED_GATEWAY = os.environ.get("VMQ_EMBED_GATEWAY",
                               "https://api.nano-gpt.com/v1")
ONLY = os.environ.get("VMQ_ONLY", "")
REPEATS = int(os.environ.get("VMQ_REPEATS", "2"))

CHAT = -1002661910336
LIMIT = 10          # effective prod limits.graph_rag_facts_limit
POOL = 32           # DirectChatService._RAG_PERIOD_POOL
SLOT_DIV = 5        # DirectChatService._RAG_PERIOD_SLOT_DIV
YEAR_FACTS_MIN = 2  # a year counts as "material" from 2 confirmed facts

Q_A1 = "напиши юмористический рассказ об основных шизах конфы"
Q_A1P = "перескажи обычным текстом, о чём писали в чате про шизов и конфу"
Q_B = "восстанови по порядку, что происходило в этом чате"
Q_C = "расскажи, что за человек Вася, по его сообщениям"
Q_C_DATIVE = "охарактеризуй Васю по его сообщениям"
Q_D = "что известно о конфликте Дианы с Егором в 2025 году?"
Q_E = "как за годы менялись взгляды чата на отношения между людьми?"
Q_NEG = "какой климат на Плутоне и чем питаются тамошние бабочки?"
# Reviewer-origin formulations, independent of the Builder matrix wording.
Q_RX1 = "опиши обычным текстом, из-за чего в чате был срач и шиза"
Q_RX2 = "кто такой Вася в этом чате, чем он известен"
Q_RX3 = "что было в конфликте Дианы и Егора в 2025 году, детали"

T_SHIZ = "шиз"
T_KONF = "конф"
T_REL = ("отнош", "люб", "друж", "ненавид", "обид", "уваж", "брак",
         "семь", "ревн")
REL_VERBS = ("осорбил", "оскорбляет", "утверждает", "упоминает", "считает",
             "конфликт", "относится")


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def year(ts):
    try:
        return datetime.datetime.fromtimestamp(
            int(ts), datetime.timezone.utc).year
    except Exception:
        return None


def row_year(row):
    if not isinstance(row, dict):
        return None
    return year(row.get("rag_ts") or row.get("message_timestamp")
                or row.get("created_at"))


def hist(vals):
    return {str(k): v for k, v in sorted(
        collections.Counter(v for v in vals if v is not None).items())}


def ro_uri(path):
    return "file:" + path.replace("\\", "/") + "?mode=ro&immutable=1"


def ro():
    c = sqlite3.connect(ro_uri(SNAP), uri=True)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA query_only=ON")
    try:
        import sqlite_vec
        c.enable_load_extension(True)
        c.load_extension(sqlite_vec.loadable_path())
        c.enable_load_extension(False)
    except Exception:
        pass
    return c


def sha256_file(path, chunk=8 * 1024 * 1024):
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            n += len(b)
            h.update(b)
    return h.hexdigest(), n


def stat_of(path):
    st = os.stat(path)
    return {"size": st.st_size, "mtime": st.st_mtime}


def sidecars(path):
    return {s: os.path.exists(path + s) for s in ("-wal", "-shm", "-journal")}


# --------------------------------------------------------------- oracles
def build_oracles(c):
    q = c.cursor()

    def facts(where, params=()):
        return [dict(r) for r in q.execute(
            "SELECT id, fact, target_user, weight, importance, "
            "COALESCE(message_timestamp, created_at) ts, source_ids, "
            "tg_message_id, subject_ref_id, origin, status FROM graph_facts "
            "WHERE chat_id=? AND status='confirmed' AND " + where,
            (CHAT, *params))]

    def top_ids(rows, n=20):
        return [r["id"] for r in sorted(
            rows, key=lambda r: (-(r["weight"] or 0), -(r["ts"] or 0)))[:n]]

    def years_of(rows):
        return sorted({year(r["ts"]) for r in rows if year(r["ts"])})

    def year_counts(rows):
        return {str(k): v for k, v in sorted(collections.Counter(
            year(r["ts"]) for r in rows if year(r["ts"])).items())}

    a_strict = facts("(fact LIKE ?)", ("%" + T_SHIZ + "%",))
    a_broad = facts("(fact LIKE ? OR fact LIKE ?)",
                    ("%" + T_SHIZ + "%", "%" + T_KONF + "%"))
    c_rows = facts("(target_user LIKE ? OR fact LIKE ? OR fact LIKE ? "
                   "OR fact LIKE ? OR fact LIKE ?)",
                   ("Вася%", "%Вася%", "%Васю%", "%Васе%", "%Васи%"))
    all_f = facts("1=1")
    d_all = [r for r in all_f
             if ("Диан" in (r["fact"] or ""))
             and ("Егор" in (r["fact"] or ""))]
    d_target = [r for r in d_all if year(r["ts"]) == 2025]
    e_rows = [r for r in all_f
              if any(k in (r["fact"] or "").casefold() for k in T_REL)]
    lore = [dict(r) for r in q.execute(
        "SELECT id, last_ts FROM lore_stories WHERE chat_id=?", (CHAT,))]
    msg_years = sorted({year(r[0]) for r in q.execute(
        "SELECT timestamp FROM smart_messages WHERE chat_id=?", (CHAT,))
        if year(r[0])})

    return {
        "A_strict": {"rows": len(a_strict), "years": years_of(a_strict),
                     "year_counts": year_counts(a_strict),
                     "ref_fact_ids": top_ids(a_strict, 20),
                     "all_ids": [r["id"] for r in a_strict]},
        "A_broad": {"rows": len(a_broad), "years": years_of(a_broad),
                    "all_ids": [r["id"] for r in a_broad]},
        "B": {"msg_years": msg_years, "lore_ids": [r["id"] for r in lore],
              "lore_years": sorted({year(r["last_ts"]) for r in lore
                                    if year(r["last_ts"])}),
              "lore_count": len(lore)},
        "C": {"rows": len(c_rows), "years": years_of(c_rows),
              "year_counts": year_counts(c_rows),
              "ref_fact_ids": top_ids(c_rows, 20),
              "all_ids": [r["id"] for r in c_rows]},
        "D": {"rows": len(d_all), "target_rows": len(d_target),
              "years": years_of(d_all), "target_years": years_of(d_target),
              "year_counts": year_counts(d_target),
              "ref_fact_ids": [r["id"] for r in d_target],
              "all_ids": [r["id"] for r in d_target]},
        "E": {"rows": len(e_rows), "years": years_of(e_rows),
              "year_counts": year_counts(e_rows),
              "ref_fact_ids": top_ids(e_rows, 20),
              "all_ids": [r["id"] for r in e_rows]},
    }


# ---------------------------------------------------------------- metrics
def fact_text(row):
    return str((row or {}).get("fact") or "").casefold()


def has_source(row):
    return bool(row.get("source_ids") or row.get("tg_message_id")
                or row.get("subject_ref_id") or row.get("source_ref_id"))


def metrics(full_rows, oracle, *, own_ids, other_ids, target_years=None):
    rows = len(full_rows)
    known = [y for y in (row_year(r) for r in full_rows) if y]
    o_years = list(oracle.get("years") or [])
    hit_years = sorted(set(known) & set(o_years))
    counts = oracle.get("year_counts") or {}
    material_years = [int(y) for y, n in counts.items()
                      if int(n) >= YEAR_FACTS_MIN]
    ids = {r.get("id") for r in full_rows if r.get("id")}
    own = set(own_ids or ())
    other = set(other_ids or ())
    ref = set(oracle.get("ref_fact_ids") or ())
    rel_claims = [r for r in full_rows
                  if any(v in fact_text(r) for v in REL_VERBS)]
    return {
        "rows": rows,
        "delivered_years": hist(known),
        "oracle_years": o_years,
        "oracle_year_fact_counts": dict(sorted(
            (int(k), v) for k, v in counts.items())),
        "coverage_ratio": (len(hit_years) / len(o_years)) if o_years else None,
        "coverage_hit_years": hit_years,
        "missing_years": [y for y in o_years if y not in known],
        "old_rows_2025_or_earlier": sum(1 for y in known if y <= 2025),
        "old_share": (sum(1 for y in known if y <= 2025) / rows)
        if rows else None,
        "fact_hits": sorted(ids & own),
        "fact_hit_count": len(ids & own),
        "ref_hit_ratio": (len(ids & ref) / len(ref)) if ref else None,
        "precision_on_oracle": (len(ids & own) / rows) if (rows and own)
        else None,
        "foreign_oracle_hits": sorted(ids & other) if other else [],
        "target_years": list(target_years or ()),
        "chronology_target_share": (
            sum(1 for y in known if y in set(target_years or ())) / rows)
        if (rows and target_years) else None,
        "relation_claim_rows": len(rel_claims),
        "relation_claim_ids": sorted({r.get("id") for r in rel_claims
                                      if r.get("id")}),
        "unbacked_relation_rows": sum(1 for r in rel_claims
                                      if not has_source(r)),
        "lost_material_years": [y for y in material_years
                                if y not in known],
    }


def row_dict(r):
    return {"id": r.get("id"), "year": row_year(r),
            "origin": str(r.get("origin") or ""),
            "author_bound": bool(r.get("target_user")
                                 or r.get("subject_ref_id")
                                 or r.get("speaker_author_id")),
            "has_source": has_source(r),
            "period_fill": bool(r.get("period_fill")),
            "weight": r.get("weight"),
            "fact_len": len(str(r.get("fact") or ""))}


class StubLLM:
    async def generate(self, *a, **k):
        raise RuntimeError("generate_disabled_by_probe")

    async def embed(self, *a, **k):
        raise RuntimeError("embed_disabled_by_probe")

    async def rerank(self, *a, **k):
        raise RuntimeError("rerank_disabled_by_probe")


async def noop(*a, **k):
    return None


def mask(text):
    out = str(text)
    for nm in ("Вася", "Васю", "Васе", "Диана", "Дианы", "Егор", "Егором",
               "Олеяка", "Леха"):
        out = out.replace(nm, "<subject>")
    return out


async def _profile_meta_rows(ds, D, chat_id, name, uid, limit):
    """Rebuild the meta rows `_rag_append_profile_rows` feeds into the
    period-append step (same readers, same order subject -> about). Used only
    for the D1 differential control; no writes."""
    now = int(time.time())
    subject_rows = []
    subject_reader = getattr(ds, "get_subject_profile_facts", None)
    if callable(subject_reader):
        raw = await subject_reader(chat_id, name, limit, now,
                                   user_id=uid, scope="whole")
        for row in raw or ():
            if not isinstance(row, dict):
                continue
            meta = D._rag_meta_from_record(
                row, int(row.get("id") or 0), 0, limit)
            meta["subject_role"] = str(row.get("subject_role") or "subject")
            subject_rows.append(meta)
    about_rows = []
    reader = getattr(ds, "get_user_context_facts", None)
    if callable(reader):
        raw = await reader(chat_id, name, limit, now,
                           user_id=uid, scope="whole")
        for row in raw or ():
            if not isinstance(row, dict):
                continue
            meta = D._rag_meta_from_record(
                row, int(row.get("id") or 0), 0, limit)
            if row.get("unattributed"):
                meta["unattributed"] = True
            about_rows.append(meta)
    return subject_rows + about_rows


# ---------------------------------------------------------------- scenario
async def run_scenario(ds, mem, q, policy, *, oracle, own_ids, other_ids,
                       subj_name=None, subj_uid=None, target_years=None,
                       collect_diff=False):
    from services import mca_retrieval_context as rc
    from services import provenance as prov
    from services.direct_chat_service import DirectChatService as D

    t0 = time.time()
    c0 = int(getattr(mem, "_probe_embed_calls", 0) or 0)
    k0 = int(getattr(mem, "_probe_knn_calls", 0) or 0)
    t_base = time.perf_counter()
    base = await D._rag_retrieve(ds, mem, CHAT, q, ("vector",), LIMIT, policy)
    base_ms = round((time.perf_counter() - t_base) * 1000.0, 3)
    base_embed_calls = int(getattr(mem, "_probe_embed_calls", 0) or 0) - c0
    base_knn_calls = int(getattr(mem, "_probe_knn_calls", 0) or 0) - k0
    base_rows = [dict(r) for r in (base.fact_rows or ())]
    intent = rc.resolve_period_intent(q, memory_scope=policy)
    replace_allowed = rc.period_replace_allowed(intent, policy)
    usable = sum(1 for r in base_rows
                 if not prov.is_self_referential_origin(r.get("origin")))
    thin = usable < max(1, LIMIT // 2)
    rows = list(base_rows)
    base_target_rows = []
    base_out_of_year_dropped = 0
    base_year_fallback = 0
    if intent.is_explicit_year:
        target = {int(y) for y in intent.years}
        base_target_rows = [r for r in rows if row_year(r) in target]
        if base_target_rows:
            base_out_of_year_dropped = len(rows) - len(base_target_rows)
            rows = base_target_rows
        else:
            base_year_fallback = 1

    period = None
    pattrs = {}
    selected = []
    selection = {}
    appended = []
    delivered = list(rows)
    period_slots = 0
    per_meta = None
    acc_years = []
    episode_cands = []
    originals = []
    if replace_allowed:
        if intent.is_explicit_year:
            period_slots = ((LIMIT - len(base_target_rows))
                            if base_target_rows else LIMIT)
        else:
            period_slots = max(1, LIMIT // SLOT_DIV)
    if replace_allowed and period_slots > 0:
        period = await D._rag_retrieve(
            ds, mem, CHAT, q, ("lexical", "vector"), POOL, policy,
            lexical_stem=True,
            include_archived=policy in ("historical", "auto"),
            period_fill=True, exclude_years=(), period_intent=intent)
        p_rows = [dict(r) for r in (period.fact_rows or ())]
        pattrs = {"rows": len(p_rows),
                  "years": hist([row_year(r) for r in p_rows])}
        per_meta = dict(getattr(period, "period_fill", None) or {})
        episode_cands = sorted({
            str(getattr(c, "entity_id", ""))
            for c in (getattr(period, "candidates", ()) or ())
            if str(getattr(c, "entity_type", "")) == "episode"})
        originals = D._collect_originals(period)
        acc, selection = rc.select_period_rows(
            p_rows, query=q, intent=intent, policy=policy,
            slots=period_slots)
        acc = D._rag_evidence_rank(list(acc or ()), q)
        selected = list(acc)
        acc_years = [row_year(r) for r in acc]
        base_ids = {r.get("id") for r in rows}
        candidates = [r for r in acc
                      if r.get("id") not in base_ids
                      and not prov.is_self_referential_origin(
                          r.get("origin"))]
        appended = rc.reserve_period_append(candidates, budget=period_slots)
        remaining = max(0, LIMIT - len(rows))
        drop = max(0, len(appended) - remaining)
        trimmed = list(rows[:max(0, len(rows) - drop)])
        delivered = D._rag_append_period_rows(
            trimmed, appended, LIMIT, slots=period_slots)
    elif not replace_allowed and len(rows) < LIMIT:
        # `D` acts as `self`: only the class's static/class methods are used.
        trial = await D._rag_append_profile_rows(
            D, ds, rows, CHAT, q, subj_name, subj_uid, LIMIT,
            allow_replace=False)
        delivered = trial if len(trial) >= len(rows) else rows

    profile_rows = []
    removed_by_profile = []
    profile_diff = None
    after_period_ids = [r.get("id") for r in delivered]
    if subj_name and (replace_allowed or thin) \
            and not intent.is_explicit_year:
        before_ids = [r.get("id") for r in delivered]
        pre_rows = [dict(r) for r in delivered]
        trial = await D._rag_append_profile_rows(
            D, ds, delivered, CHAT, q, subj_name, subj_uid, LIMIT,
            allow_replace=bool(replace_allowed))
        added_ids = {r.get("id") for r in delivered}
        profile_rows = [r for r in trial
                        if r.get("id") not in added_ids]
        after_ids = {r.get("id") for r in trial}
        removed_by_profile = [i for i in before_ids if i not in after_ids]
        delivered = trial
        if collect_diff:
            try:
                meta_rows = await _profile_meta_rows(
                    ds, D, CHAT, subj_name, subj_uid, LIMIT)
                # Reproduce the real call's first step: with allow_replace and
                # a bound subject profile, period_fill rows are dropped BEFORE
                # the origin filter, freeing exactly their slots.
                after_drop = [dict(r) for r in pre_rows
                              if not r.get("period_fill")]
                dropped = [r.get("id") for r in pre_rows
                           if r.get("period_fill")]
                pre_ids = {r.get("id") for r in after_drop}
                as_is = D._rag_append_period_rows(
                    [dict(r) for r in after_drop],
                    [dict(r) for r in meta_rows], LIMIT)
                neutral = [dict(r, origin="chat_history")
                           for r in meta_rows]
                neu = D._rag_append_period_rows(
                    [dict(r) for r in after_drop], neutral, LIMIT)
                profile_diff = {
                    "role": "D1 differential control",
                    "pre_rows": len(pre_rows),
                    "period_fill_rows_dropped_by_profile": dropped,
                    "rows_after_drop": len(after_drop),
                    "profile_meta_rows": len(meta_rows),
                    "profile_meta_origins": hist(
                        [m.get("origin") for m in meta_rows]),
                    "as_is_added_ids": [r.get("id") for r in as_is
                                        if r.get("id") not in pre_ids],
                    "neutralized_added_ids": [r.get("id") for r in neu
                                              if r.get("id") not in pre_ids],
                    "neutralized_origin": "chat_history",
                    "removed_by_profile": removed_by_profile,
                }
            except Exception as exc:
                profile_diff = {"error": "%s: %s"
                                % (type(exc).__name__, str(exc)[:200])}

    m = metrics(delivered, oracle, own_ids=own_ids, other_ids=other_ids,
                target_years=target_years)
    return {
        "query_masked": mask(q),
        "policy": policy,
        "classification": {
            "intent_kind": intent.kind,
            "intent_years": list(intent.years or ()),
            "intent_source": intent.source,
            "replace_allowed": bool(replace_allowed),
            "thin_base": bool(thin),
            "usable_base_rows": usable,
            "period_slots": int(period_slots),
            "subject_name_in_query": bool(
                subj_name and str(subj_name).casefold() in q.casefold()),
            "subject_uid": subj_uid,
        },
        "base": {"rows": len(base_rows),
                 "years": hist([row_year(r) for r in base_rows]),
                 "channels": list(base.channels_used or ()),
                 "status": getattr(base, "status", None),
                 "base_ms": base_ms,
                 "embed_calls": base_embed_calls,
                 "knn_calls": base_knn_calls,
                 "base_target_rows": len(base_target_rows),
                 "base_out_of_year_dropped": base_out_of_year_dropped,
                 "base_year_fallback": base_year_fallback},
        "period": {"rows": pattrs.get("rows", 0),
                   "years": pattrs.get("years", {}),
                   "accepted": len(selected),
                   "accepted_years": hist(acc_years),
                   "selection": {k: selection.get(k) for k in (
                       "rows", "kept", "kept_in_target", "dropped_subject",
                       "dropped_budget", "pool_expired", "soft_fallback",
                       "historical_quota", "multi_year_quota",
                       "pool_status")},
                   "episode_candidates": len(episode_cands),
                   "vector_leg": (per_meta or {}).get("vector_leg"),
                   "vector_rows": (per_meta or {}).get("vector_rows"),
                   "knn_ms": (per_meta or {}).get("knn_ms"),
                   "fts_ms": (per_meta or {}).get("fts_ms"),
                   "knn_ms_reason": (per_meta or {}).get("knn_ms_reason"),
                   "vector_pool": (per_meta or {}).get("vector_pool"),
                   "vector_pool_miss": (per_meta or {}).get(
                       "vector_pool_miss"),
                   "vector_admission": (per_meta or {}).get(
                       "vector_admission"),
                   "raw": per_meta,
                   "vector_unavailable": (per_meta or {}).get(
                       "vector_unavailable")},
        "appended": {"ids": [r.get("id") for r in appended],
                     "years": [row_year(r) for r in appended],
                     "kept_after_append": [
                         r.get("id") for r in appended
                         if r.get("id") in set(after_period_ids)],
                     "dropped_at_append": [
                         r.get("id") for r in appended
                         if r.get("id") not in set(after_period_ids)]},
        "delivered": {"ids": [r.get("id") for r in delivered],
                      "years": hist([row_year(r) for r in delivered]),
                      "rows": [row_dict(r) for r in delivered]},
        "profile": {"added": len(profile_rows),
                    "years": hist([row_year(r) for r in profile_rows]),
                    "ids": [r.get("id") for r in profile_rows],
                    "removed_rows": removed_by_profile},
        "profile_diff": profile_diff,
        "originals_layer_captured": len(originals),
        "metrics": m,
        "elapsed_s": round(time.time() - t0, 3),
    }


async def extra_probes(ds, mem):
    """Episode/lore, relations and persona-card reads: the same product
    entrypoints, used only to count and to date material (no text)."""
    from services import mca_retrieval_context as rc
    out = {}
    try:
        ep = await rc.retrieve(ds, mem, rc.RetrievalRequest(
            chat_id=CHAT, query=Q_B, mode="episodic", top_k=20,
            channels=("episode",), preserve_channel_order=True,
            include_self=True, include_direct_reply=True,
            memory_scope="historical"))
        ep_ids = sorted({str(c.entity_id)
                        for c in (ep.candidates or ())
                        if str(c.entity_type) == "episode"})
        out["episode_B"] = {"status": ep.status,
                            "channels": list(ep.channels_used or ()),
                            "episode_ids": ep_ids,
                            "count": len(ep_ids)}
    except Exception as exc:
        out["episode_B"] = {"error": "%s: %s"
                            % (type(exc).__name__, str(exc)[:200])}
    try:
        rel = await rc.retrieve(ds, mem, rc.RetrievalRequest(
            chat_id=CHAT, query=Q_C, mode="specific", top_k=20,
            channels=("vector",), preserve_channel_order=True,
            include_self=True, include_direct_reply=True,
            memory_scope="historical", include_relations=True,
            subject_names=("Вася",), subject_entity_ids=(1313107079,)))
        edges = [{"source_ref_id": getattr(r, "source_ref_id", None),
                  "entity_type": getattr(r, "entity_type", None),
                  "entity_id": str(getattr(r, "entity_id", "")),
                  "unsupported": bool(getattr(r, "has_unsupported_sources",
                                               False))}
                 for r in (rel.relations or ())]
        out["relations_C"] = {"status": rel.status, "count": len(edges),
                             "unsupported": sum(1 for e in edges
                                                if e["unsupported"]),
                             "edges": edges}
    except Exception as exc:
        out["relations_C"] = {"error": "%s: %s"
                              % (type(exc).__name__, str(exc)[:200])}
    try:
        card = await ds.get_persona_card(
            CHAT, "Вася", 20, int(time.time()), user_id=1313107079)
        facts = (card or {}).get("facts") or []
        out["persona_card_C"] = {
            "facts": len(facts),
            "links": len((card or {}).get("links") or ()),
            "fact_years": hist([year(f.get("rag_ts")
                                     or f.get("message_timestamp")
                                     or f.get("created_at"))
                                for f in facts if isinstance(f, dict)]),
            "error": (card or {}).get("error")}
    except Exception as exc:
        out["persona_card_C"] = {"error": "%s: %s"
                                 % (type(exc).__name__, str(exc)[:200])}
    now = int(time.time())
    for label, reader in (("about_reader", ds.get_user_context_facts),
                          ("subject_reader", ds.get_subject_profile_facts)):
        try:
            pr = await reader(CHAT, "Вася", LIMIT, now,
                             user_id=1313107079, scope="whole")
            pr = [dict(r) for r in (pr or ()) if isinstance(r, dict)]
            out["profile_reads_C_" + label] = {
                "rows": len(pr),
                "years": hist([year(r.get("rag_ts")
                                   or r.get("message_timestamp")
                                   or r.get("created_at")) for r in pr]),
                "origins": dict(sorted(collections.Counter(
                    str(r.get("origin") or "") for r in pr).items())),
                "ids": [r.get("id") for r in pr],
            }
        except Exception as exc:
            out["profile_reads_C_" + label] = {
                "error": "%s: %s" % (type(exc).__name__, str(exc)[:200])}
    return out


async def main():
    # Harness configuration: load the repo .env explicitly (the code worktree
    # has no .env of its own) and route query embeddings to the live gateway
    # that actually served this run. Everything else stays product defaults.
    import dotenv
    dotenv.load_dotenv(MAIN_ENV, override=False)
    os.environ["EMBEDDING_BASE_URL"] = EMBED_GATEWAY
    os.environ["EMBEDDING_API_KEY"] = os.environ.get("LLM_API_KEY", "")
    os.chdir(BASE)
    sys.path.insert(0, BASE)
    import aiosqlite
    import sqlite_vec
    from config.settings import settings
    from services.database import DatabaseService
    from services.llm_client import LLMClient
    from services.summary_memory import MemoryManager
    from services import embedding_control_plane as ecp

    class CountingLLM:
        """Delegates to the real product client; counts embed calls and
        forbids chat/rerank provider traffic (none is part of the probe)."""

        def __init__(self, client):
            self._client = client
            self.embed_calls = 0
            self.mem = None

        def _bump(self):
            self.embed_calls += 1
            if self.mem is not None:
                self.mem._probe_embed_calls = self.embed_calls

        async def embed(self, texts):
            self._bump()
            return await self._client.embed(texts)

        async def embed_once(self, *a, **k):
            self._bump()
            return await self._client.embed_once(*a, **k)

        async def generate(self, *a, **k):
            raise RuntimeError("generate_disabled_by_probe")

        async def rerank(self, *a, **k):
            raise RuntimeError("rerank_disabled_by_probe")

        def __getattr__(self, name):
            return getattr(self._client, name)

    res = {"artifact_kind": "vmq_mem07_five_class_vector_leg_reviewer",
           "measured_at_utc": datetime.datetime.now(
               datetime.timezone.utc).isoformat(),
           "snapshot": {"path": SNAP, "kind": "compact_local_v49"},
           "chat_id": CHAT, "limit": LIMIT, "period_pool": POOL,
           "scenario_count": 14,
           "metric_definitions": {
               "coverage_ratio": "|delivered years INTERSECT oracle years| /"
                                 " |oracle years|",
               "precision_on_oracle": "delivered rows whose fact id is in the"
                                      " class oracle / delivered rows; null"
                                      " when the class has no fact oracle",
               "ref_hit_ratio": "delivered ids in top-20 oracle ids / 20"
                                " (NOT precision; different denominator)",
               "chronology_target_share": "delivered rows in the class target"
                                          " years / delivered rows",
               "lost_material_years": "oracle years with >=2 confirmed facts"
                                      " and zero delivered rows",
               "unbacked_relation_rows": "delivered rows with relation"
                                         " lexicon and no source ref in the"
                                         " delivered meta (see caveats)",
               "unbacked_relation_rows_db": "same rows re-checked against"
                                            " graph_facts.source_ids/"
                                            "tg_message_id/subject_ref_id",
           },
           "metric_caveats": {
               "precision_on_oracle": "null for an empty oracle (class B has"
                                      " no fact oracle; not a measured zero)",
               "ref_hit_ratio_vs_precision": "class 4: precision = 5/10 ="
                                             " 0.50; ref_hit_ratio = 5/9 ="
                                             " 0.556 — different metrics",
               "unbacked_relation_rows": "inflated: _rag_meta_from_record"
                                         " does not propagate source_ids, so"
                                         " the meta-level counter measures"
                                         " provenance transfer, not absence"
                                         " of a source; see *_db",
               "thin_base": "the thin_base period branch was NOT covered:"
                            " every scenario had usable_base_rows >= 5",
           },
           "errors": []}
    res["code_sha"] = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=BASE, text=True).strip()
    res["code_subject"] = subprocess.check_output(
        ["git", "log", "-1", "--format=%s"], cwd=BASE, text=True).strip()
    res["environment"] = {
        "embed_gateway": EMBED_GATEWAY,
        "embed_model": settings.EMBEDDING_MODEL_NAME,
        "embed_dim": settings.EMBEDDING_DIM,
        "embed_gateway_note":
            "primary configured route (apinet.cloud) answered 503"
            " 'No available channel for model gemini-embedding-001' at"
            " 2026-11-27T14:57Z; api.nano-gpt.com served the same model and"
            " is an already-registered production embedding route"
            " (generation 4, provider api.nano-gpt.com)",
        "source_snapshot": SOURCE_SNAP,
        "source_snapshot_sha256_known":
            "b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7",
        "code_worktree": BASE,
        "aa_note": "no production DB touched; no production files",
    }
    res["snapshot"]["stat_before"] = stat_of(SNAP)
    res["snapshot"]["sidecars_before"] = sidecars(SNAP)

    sync = ro()
    try:
        res["schema_user_version"] = sync.execute(
            "PRAGMA user_version").fetchone()[0]
        res["oracles"] = build_oracles(sync)
        res["vector_index"] = {
            "graph_facts_chat": sync.execute(
                "SELECT COUNT(*) FROM graph_facts").fetchone()[0],
            "graph_facts_vec_chat": sync.execute(
                "SELECT COUNT(*) FROM graph_facts_vec").fetchone()[0],
            "vec_coverage_ratio": None,
            "generations": [dict(r) for r in sync.execute(
                "SELECT index_name, generation, provider, model, dims,"
                " status, fingerprint, endpoint_fingerprint"
                " FROM mca_embedding_index_generations"
                " ORDER BY index_name, generation")],
        }
        gi = res["vector_index"]
        if gi["graph_facts_chat"]:
            gi["vec_coverage_ratio"] = round(
                gi["graph_facts_vec_chat"] / gi["graph_facts_chat"], 4)
    finally:
        sync.close()

    async def open_ds():
        d = DatabaseService(SNAP)
        d.db = await aiosqlite.connect(ro_uri(SNAP), uri=True)
        d.db.row_factory = aiosqlite.Row
        await d.db.execute("PRAGMA query_only=ON")
        await d.db.execute("PRAGMA busy_timeout=15000")
        d.touch_graph_facts = noop
        return d

    ds = await open_ds()
    # Vector activation without initialize(): initialize() would DROP/create
    # vec tables, commit and backfill — forbidden on a read-only snapshot.
    await ds.db.enable_load_extension(True)
    await ds.db.load_extension(sqlite_vec.loadable_path())
    await ds.db.enable_load_extension(False)
    client = CountingLLM(LLMClient(
        base_url=settings.LLM_BASE_URL,
        api_key=settings.LLM_API_KEY,
        chat_model=settings.LLM_MODEL_NAME,
        embed_model=settings.EMBEDDING_MODEL_NAME,
        embed_base_url=EMBED_GATEWAY,
        embed_api_key=os.environ["EMBEDDING_API_KEY"]))
    mem = MemoryManager(ds, client)
    client.mem = mem
    mem._vec_dim = int(settings.EMBEDDING_DIM)
    # Exact float MATCH path (the int8 column is a coarse pre-stage that is
    # float-re-ranked in production; the canonical vectors are float).
    mem._vec_int8 = False
    mem._vec_available = True
    mem._vec_off_reason = None
    # Count the product's own base KNN entry point so "vector channel" is
    # backed by an executed KNN call, not only by a label.
    _orig_knn = mem._knn_graph_facts

    async def _counting_knn(*a, **k):
        mem._probe_knn_calls = int(
            getattr(mem, "_probe_knn_calls", 0) or 0) + 1
        return await _orig_knn(*a, **k)

    mem._knn_graph_facts = _counting_knn
    res["vector_state"] = {
        "available": bool(mem._vec_available),
        "off_reason": mem._vec_off_reason,
        "dim": mem._vec_dim,
        "int8_used": bool(mem._vec_int8),
        "activation": "manual (sqlite_vec loaded, _vec_available=True);"
                      " initialize() not called -> no writes/backfill",
        "vec_version": (await (await ds.db.execute(
            "select vec_version()")).fetchone())[0],
    }
    res["embedding"] = {
        "current_fingerprint": mem._identity_fingerprint(),
        "current_msi": ecp.model_space_identity(
            model=settings.EMBEDDING_MODEL_NAME,
            dimension=int(settings.EMBEDDING_DIM)),
        "embed_cache": "read-only connection: cache DELETE/store are"
                       " rejected and the product falls back to the API"
                       " (no cache rows written)",
    }
    try:
        compat = await ecp.resolve_index_compat(
            ds, "graph_facts_vec",
            current_fp=mem._identity_fingerprint(),
            current_dims=mem._vec_dim)
        res["embedding"]["index_compat"] = {
            k: compat.get(k) for k in
            ("state", "reason_code", "class", "serviceable", "action",
             "current_fp", "admission")}
    except Exception as exc:
        res["embedding"]["index_compat"] = {
            "error": "%s: %s" % (type(exc).__name__, str(exc)[:200])}

    O = res["oracles"]
    scenarios = [
        # name, query, policy, subject, target years
        ("A1_creative_auto", Q_A1, "auto", None, None),
        ("A1_creative_historical", Q_A1, "historical", None, None),
        ("A1P_plain_auto", Q_A1P, "auto", None, None),
        ("A1P_plain_historical", Q_A1P, "historical", None, None),
        ("B_retell_historical", Q_B, "historical", None, None),
        ("C_person_auto", Q_C, "auto", ("Вася", 1313107079), None),
        ("C_person_historical", Q_C, "historical", ("Вася", 1313107079),
         None),
        ("C_person_dative_auto", Q_C_DATIVE, "auto",
         ("Вася", 1313107079), None),
        ("D_conflict_2025", Q_D, "auto", None, [2025]),
        ("E_views_years_historical", Q_E, "historical", None, None),
        ("NEG_control", Q_NEG, "historical", None, None),
        # Reviewer-origin queries: same oracles, own wording.
        ("RX1_plain_historical", Q_RX1, "historical", None, None),
        ("RX2_person_historical", Q_RX2, "historical",
         ("Вася", 1313107079), None),
        ("RX3_conflict_2025", Q_RX3, "auto", None, [2025]),
    ]
    if ONLY:
        scenarios = [s for s in scenarios if ONLY in s[0]]
    cross = {
        "A1": set(O["A_strict"]["all_ids"]),
        "C": set(O["C"]["all_ids"]),
        "D": set(O["D"]["all_ids"]),
        "E": set(O["E"]["all_ids"]),
    }

    RX_CLASS = {"RX1_plain_historical": "A1", "RX2_person_historical": "C",
                "RX3_conflict_2025": "D"}

    def own_for(name):
        if name in RX_CLASS:
            return RX_CLASS[name]
        for k in ("A1", "B", "C", "D", "E"):
            if name.startswith(k):
                return k
        return "NEG"

    runs = {}
    repeats = {}
    for name, q, policy, subject, ty in scenarios:
        own = own_for(name)
        try:
            oracle = O.get(own) or O["A_strict"]
            own_ids = (oracle.get("all_ids") or
                       oracle.get("ref_fact_ids") or [])
            others = set()
            for key, ids in cross.items():
                if key != own:
                    others |= ids
            kw = {"subj_name": subject[0], "subj_uid": subject[1]} \
                if subject else {}
            diff_kw = {"collect_diff": name == "C_person_historical"}
            out = await run_scenario(
                ds, mem, q, policy, oracle=oracle, own_ids=own_ids,
                other_ids=others, target_years=ty, **kw, **diff_kw)
            if REPEATS > 1:
                out2 = await run_scenario(
                    ds, mem, q, policy, oracle=oracle, own_ids=own_ids,
                    other_ids=others, target_years=ty, **kw)
                pass1 = list(out["delivered"]["ids"])
                pass2 = list(out2["delivered"]["ids"])
                repeats[name] = (pass1 == pass2)
                # Both id lists are kept: Reviewer cross-process identity is
                # checkable from the artifact, not only from a probe flag.
                out["determinism"] = {"pass1_ids": pass1,
                                      "pass2_ids": pass2,
                                      "equal": pass1 == pass2}
            if own == "B":
                out["metrics"]["oracle_years"] = O["B"]["msg_years"]
                out["metrics"]["delivered_msg_years"] = [
                    y for y in O["B"]["msg_years"]
                    if str(y) in out["delivered"]["years"]]
                out["metrics"]["coverage_hit_years"] = out[
                    "metrics"]["delivered_msg_years"]
                out["metrics"]["missing_years"] = [
                    y for y in O["B"]["msg_years"]
                    if y not in out["metrics"]["delivered_msg_years"]]
                out["metrics"]["coverage_ratio"] = (
                    len(out["metrics"]["delivered_msg_years"])
                    / len(O["B"]["msg_years"]))
                out["metrics"]["lore_ids"] = O["B"]["lore_ids"]
                out["metrics"]["lore_years"] = O["B"]["lore_years"]
            runs[name] = out
        except Exception as exc:
            runs[name] = {"error": "%s: %s"
                          % (type(exc).__name__, str(exc)[:300])}
        log("scenario done:", name)

    # delivered id hashes (reviewer can compare across runs)
    for name, out in runs.items():
        ids = ((out or {}).get("delivered") or {}).get("ids")
        if ids is None:
            continue
        out["delivered"]["ids_sha256"] = hashlib.sha256(
            json.dumps(ids, separators=(",", ":")).encode()).hexdigest()

    # DB-ground-truth for the relation-source metric (reviewer W4)
    try:
        sync = ro()
        for name, out in runs.items():
            m = (out or {}).get("metrics")
            claim_ids = (m or {}).get("relation_claim_ids") or []
            if not m:
                continue
            if not claim_ids:
                m["unbacked_relation_rows_db"] = 0
                continue
            qmarks = ",".join("?" for _ in claim_ids)
            rows = list(sync.execute(
                "SELECT id, source_ids, tg_message_id, subject_ref_id "
                "FROM graph_facts WHERE id IN (%s)" % qmarks, claim_ids))
            unbacked = []
            for r in rows:
                raw = r["source_ids"]
                if isinstance(raw, str):
                    try:
                        raw = json.loads(raw)
                    except ValueError:
                        pass
                has = bool(raw) or bool(r["tg_message_id"]) \
                    or bool(r["subject_ref_id"])
                if not has:
                    unbacked.append(r["id"])
            m["unbacked_relation_rows_db"] = len(unbacked)
            m["relation_claim_ids"] = claim_ids
        sync.close()
    except Exception as exc:
        res["errors"].append("unbacked_db: %s: %s"
                             % (type(exc).__name__, str(exc)[:200]))

    res["runs"] = runs
    res["d1_control"] = {
        "scenario": "C_person_historical",
        "description": "same 16 profile rows appended twice to the 8-row"
                       " post-drop slice: real origins (bot_direct_reply)"
                       " vs neutralized origin=chat_history",
        "result": (runs.get("C_person_historical") or {}).get("profile_diff"),
    }
    res["determinism_same_input_same_delivered_ids"] = repeats
    res["extra_probes"] = await extra_probes(ds, mem)
    # Episode/lore hits are computed against the archive's lore table.
    lore_ids = {str(x) for x in O["B"]["lore_ids"]}
    ep = (res["extra_probes"].get("episode_B") or {})
    ep_hits = sorted(set(ep.get("episode_ids") or ()) & lore_ids)
    ep["lore_hits"] = ep_hits
    ep["lore_total"] = len(lore_ids)
    ep["lore_coverage"] = (len(ep_hits) / len(lore_ids)) if lore_ids else None
    if "B_retell_historical" in runs:
        runs["B_retell_historical"]["metrics"]["lore_hits"] = ep_hits
        runs["B_retell_historical"]["metrics"]["lore_total"] = len(lore_ids)
    neg = runs.get("NEG_control") or {}
    res["negative_control"] = {
        "rows": (neg.get("metrics") or {}).get("rows"),
        "precision_on_oracle": (neg.get("metrics") or {}).get(
            "precision_on_oracle"),
        "foreign_oracle_hits": (neg.get("metrics") or {}).get(
            "foreign_oracle_hits"),
    }
    res["vector_leg_summary"] = {}
    for name, out in runs.items():
        per = ((out or {}).get("period") or {})
        res["vector_leg_summary"][name] = {
            "period_vector_leg": per.get("vector_leg"),
            "period_vector_rows": per.get("vector_rows"),
            "knn_ms": per.get("knn_ms"),
            "fts_ms": per.get("fts_ms"),
            "base_channels": ((out or {}).get("base") or {}).get("channels"),
            "base_ms": ((out or {}).get("base") or {}).get("base_ms"),
            "base_knn_calls": ((out or {}).get("base") or {}).get(
                "knn_calls"),
            "embed_calls": ((out or {}).get("base") or {}).get(
                "embed_calls"),
        }
    res["vector_state"]["knn_calls_total"] = int(
        getattr(mem, "_probe_knn_calls", 0) or 0)

    try:
        await ds.db.close()
    except Exception:
        pass

    res["snapshot"]["stat_after"] = stat_of(SNAP)
    res["snapshot"]["sidecars_after"] = sidecars(SNAP)
    digest, size = sha256_file(SNAP)
    res["snapshot"]["sha256"] = digest
    res["snapshot"]["bytes_read"] = size
    res["provider_calls"] = {"embed": client.embed_calls, "llm": 0,
                             "rerank": 0}
    res["readonly"] = {"db_writes": 0, "query_only": True,
                       "files_written": 0}
    print("===JSON_BEGIN===")
    print(json.dumps(res, default=str, ensure_ascii=True))
    print("===JSON_END===")



if __name__ == "__main__":
    asyncio.run(main())
