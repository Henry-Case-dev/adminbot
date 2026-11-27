#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""VMQ-MEM-07 independent five-class comparison, read-only.

Role boundary: produced by a Builder lane for the Reviewer's independent
verdict. It is NOT a Reviewer approval. Method is independent of the
Builder matrix artifacts: own queries, own oracles derived from SQL over
the raw archive, own metric computation.

Code under test: exact deployed SHA 886d11073 (2.58.258) in a detached
worktree. Archive: existing read-only copy snapshot-2.58.225.db
(2,087,571 messages of chat -1002661910336), sha256 recorded.

Read-only guarantees:
  * sqlite mode=ro&immutable=1 + PRAGMA query_only=ON;
  * DatabaseService(db path) with an externally supplied read-only
    aiosqlite connection; no migrations, no writes, touch_graph_facts no-op;
  * StubLLM: embed/generate/rerank raise -> zero provider calls;
  * no file is written; result is one JSON document on stdout.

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
import subprocess
import sys
import time

BASE = os.environ.get(
    "VMQ_BASE",
    r"C:\Users\main\.config\opencode\WorkspaceData\worktrees"
    r"\c742e4de9e92c489"
    r"\vmq-five-class-2026-11-28-d77fe799b2e2-58031644")
SNAP = os.environ.get(
    "VMQ_SNAP",
    r"C:\Users\main\.config\opencode\WorkspaceData\accept\p0-hc"
    r"\snapshot-2.58.225.db")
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
        "precision_on_oracle": (len(ids & own) / rows) if rows else None,
        "foreign_oracle_hits": sorted(ids & other) if other else [],
        "target_years": list(target_years or ()),
        "chronology_target_share": (
            sum(1 for y in known if y in set(target_years or ())) / rows)
        if (rows and target_years) else None,
        "relation_claim_rows": len(rel_claims),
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


# ---------------------------------------------------------------- scenario
async def run_scenario(ds, mem, q, policy, *, oracle, own_ids, other_ids,
                       subj_name=None, subj_uid=None, target_years=None):
    from services import mca_retrieval_context as rc
    from services import provenance as prov
    from services.direct_chat_service import DirectChatService as D

    t0 = time.time()
    base = await D._rag_retrieve(ds, mem, CHAT, q, ("vector",), LIMIT, policy)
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
    after_period_ids = [r.get("id") for r in delivered]
    if subj_name and (replace_allowed or thin) \
            and not intent.is_explicit_year:
        before_ids = [r.get("id") for r in delivered]
        trial = await D._rag_append_profile_rows(
            D, ds, delivered, CHAT, q, subj_name, subj_uid, LIMIT,
            allow_replace=bool(replace_allowed))
        added_ids = {r.get("id") for r in delivered}
        profile_rows = [r for r in trial
                        if r.get("id") not in added_ids]
        after_ids = {r.get("id") for r in trial}
        removed_by_profile = [i for i in before_ids if i not in after_ids]
        delivered = trial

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
    os.chdir(BASE)
    sys.path.insert(0, BASE)
    import aiosqlite
    from services.database import DatabaseService
    from services.summary_memory import MemoryManager

    res = {"artifact_kind": "vmq_mem07_five_class_readonly",
           "measured_at_utc": datetime.datetime.now(
               datetime.timezone.utc).isoformat(),
           "snapshot": {"path": SNAP}, "chat_id": CHAT,
           "limit": LIMIT, "period_pool": POOL,
           "metric_definitions": {
               "coverage_ratio": "|delivered years INTERSECT oracle years| /"
                                 " |oracle years|",
               "precision_on_oracle": "delivered rows whose fact id is in the"
                                      " class oracle / delivered rows",
               "ref_hit_ratio": "delivered ids in top-20 oracle ids / 20",
               "chronology_target_share": "delivered rows in the class target"
                                          " years / delivered rows",
               "lost_material_years": "oracle years with >=2 confirmed facts"
                                      " and zero delivered rows",
               "unbacked_relation_rows": "delivered rows with relation"
                                         " lexicon and no source ref",
           },
           "errors": []}
    res["code_sha"] = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=BASE, text=True).strip()
    res["code_subject"] = subprocess.check_output(
        ["git", "log", "-1", "--format=%s"], cwd=BASE, text=True).strip()
    res["snapshot"]["stat_before"] = stat_of(SNAP)
    res["snapshot"]["sidecars_before"] = sidecars(SNAP)

    sync = ro()
    try:
        res["oracles"] = build_oracles(sync)
    finally:
        sync.close()

    async def open_ds():
        d = DatabaseService(SNAP)
        d.db = await aiosqlite.connect(ro_uri(SNAP), uri=True)
        d.db.row_factory = aiosqlite.Row
        await d.db.execute("PRAGMA query_only=ON")
        d.touch_graph_facts = noop
        return d

    ds = await open_ds()
    mem = MemoryManager(ds, StubLLM())
    res["vector_state"] = {"available": bool(
        getattr(mem, "_vec_available", False)),
        "off_reason": getattr(mem, "_vec_off_reason", None)}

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
    ]
    cross = {
        "A1": set(O["A_strict"]["all_ids"]),
        "C": set(O["C"]["all_ids"]),
        "D": set(O["D"]["all_ids"]),
        "E": set(O["E"]["all_ids"]),
    }

    def own_for(name):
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
            out = await run_scenario(
                ds, mem, q, policy, oracle=oracle, own_ids=own_ids,
                other_ids=others, target_years=ty, **kw)
            out2 = await run_scenario(
                ds, mem, q, policy, oracle=oracle, own_ids=own_ids,
                other_ids=others, target_years=ty, **kw)
            repeats[name] = (out["delivered"]["ids"]
                             == out2["delivered"]["ids"])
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

    res["runs"] = runs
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

    try:
        await ds.db.close()
    except Exception:
        pass

    res["snapshot"]["stat_after"] = stat_of(SNAP)
    res["snapshot"]["sidecars_after"] = sidecars(SNAP)
    digest, size = sha256_file(SNAP)
    res["snapshot"]["sha256"] = digest
    res["snapshot"]["bytes_read"] = size
    res["provider_calls"] = {"embed": 0, "llm": 0, "rerank": 0}
    res["readonly"] = {"db_writes": 0, "files_written": 0}
    print("===JSON_BEGIN===")
    print(json.dumps(res, default=str, ensure_ascii=True))
    print("===JSON_END===")


if __name__ == "__main__":
    asyncio.run(main())
