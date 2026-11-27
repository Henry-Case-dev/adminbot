#!/usr/bin/env python3
# VMQ-ONTO-01 evidence probe -- deployed 2.58.257 / 9516c9125, read-only.
# ASCII-only source: the Cyrillic query strings below are \u escapes so that
# piping this file through a Windows shell cannot corrupted them.
#
# Runs two independent measurements on the SAME archive and code:
#   (A) deterministic path  : no embedding provider (StubLLM) -- comparable to
#       the 2.58.256 artifact methodology (FTS/DB leg).
#   (B) archive query path  : real query embeddings (bounded: 2 scenarios),
#       so the vector leg of the period fill is actually executed.
# For every period scenario the same accepted set is replayed through
#   - the pre-fix append rule  (first `budget` ranked candidates)
#   - the deployed reserve rule (`mca_retrieval_context.reserve_period_append`)
# which makes the MEM-07 before/after comparison archival-data independent.
#
# Read-only: the archive is opened with mode=ro&immutable=1 + PRAGMA query_only=ON.
# No file is written on the host. The script prints one JSON document to stdout.

import asyncio
import collections
import datetime
import hashlib
import json
import os
import sqlite3
import sys
import time

BASE = os.environ.get("VMQ_BASE", "/var/www/admin_bot")
SNAP = os.environ.get(
    "VMQ_SNAP", BASE + "/backups/predeploy-258257-20261127T072559Z.db")
CHAT = -1002661910336
CONFLICT_MSG = 60823
CONFLICT_WINDOW = (60821, 60832)
UID_TOP = 138811255
PEOPLE = [(485008070, "P1"), (138811255, "P2_top_author"),
          (1313107079, "P3_history_2023_2024")]
TOP_K = 12
SLOT_DIV = 5
SMOKE = os.environ.get("VMQ_SMOKE") == "1"

Q_A1 = "\u043d\u0430\u043f\u0438\u0448\u0438 \u044e\u043c\u043e\u0440\u0438\u0441\u0442\u0438\u0447\u0435\u0441\u043a\u0438\u0439 \u0440\u0430\u0441\u0441\u043a\u0430\u0437 \u043e\u0431 \u043e\u0441\u043d\u043e\u0432\u043d\u044b\u0445 \u0448\u0438\u0437\u0430\u0445 \u043a\u043e\u043d\u0444\u044b"
Q_A1P = "\u043f\u0435\u0440\u0435\u0441\u043a\u0430\u0436\u0438, \u0447\u0442\u043e \u0432 \u0447\u0430\u0442\u0435 \u043f\u0438\u0441\u0430\u043b\u0438 \u043f\u0440\u043e \u0448\u0438\u0437\u043e\u0432 \u0438 \u043a\u043e\u043d\u0444\u0443"
Q_B = "\u043f\u0435\u0440\u0435\u0441\u043a\u0430\u0436\u0438 \u0438\u0441\u0442\u043e\u0440\u0438\u044e \u043a\u043e\u043d\u0444\u044b \u0441 \u0441\u0430\u043c\u043e\u0433\u043e \u043d\u0430\u0447\u0430\u043b\u0430"
Q_C = "\u043e\u0445\u0430\u0440\u0430\u043a\u0442\u0435\u0440\u0438\u0437\u0443\u0439 \u041b\u0435\u0445\u0443 \u043f\u043e \u0435\u0433\u043e \u0441\u043e\u043e\u0431\u0449\u0435\u043d\u0438\u044f\u043c \u0432 \u0447\u0430\u0442\u0435"
Q_D = "\u0447\u0442\u043e \u0438\u0437\u0432\u0435\u0441\u0442\u043d\u043e \u043e \u043a\u043e\u043d\u0444\u043b\u0438\u043a\u0442\u0435 \u041a\u043e\u0440\u0441\u0430\u0440\u0430 \u0441 \u041e\u043b\u0435\u0439 \u0432 2025 \u0433\u043e\u0434\u0443?"
Q_E = "\u043a\u0430\u043a \u043c\u0435\u043d\u044f\u043b\u043e\u0441\u044c \u043e\u0442\u043d\u043e\u0448\u0435\u043d\u0438\u0435 \u0447\u0430\u0442\u0430 \u043a \u0414\u0438\u0430\u043d\u0435 \u0437\u0430 \u0433\u043e\u0434\u044b?"
Q_PERSON = "\u0447\u0442\u043e \u0442\u044b \u0437\u043d\u0430\u0435\u0448\u044c \u043f\u0440\u043e %s?"
T_SHIZ = "\u0448\u0438\u0437"
T_KONF = "\u043a\u043e\u043d\u0444"
T_LEKH = "\u043b\u0435\u0445"
T_DIAN = "\u0434\u0438\u0430\u043d"
T_OTNOSH = "\u043e\u0442\u043d\u043e\u0448"
T_KORSAR = "\u043a\u043e\u0440\u0441\u0430\u0440"
T_KONFLIKT = "\u043a\u043e\u043d\u0444\u043b\u0438\u043a\u0442"
T_LORE = "\u043b\u043e\u0440"
T_LETOPIS = "\u043b\u0435\u0442\u043e\u043f\u0438\u0441"
P_SHIZ = "%\u0448\u0438\u0437%"
P_SHIZ_BROAD = "%\u043a\u043e\u043d\u0444%"
P_LEKH = "%\u041b\u0435\u0445%"
P_DIAN = "%\u0414\u0438\u0430\u043d%"
P_KORSAR = "%\u041a\u043e\u0440\u0441\u0430\u0440%"
P_KONFLIKT = "%\u043a\u043e\u043d\u0444\u043b\u0438\u043a\u0442%"
P_OL = "%\u041e\u043b%"
NAME_LEKHA = "\u041b\u0435\u0445\u0430"
NAME_DIANA = "\u0414\u0438\u0430\u043d\u0430"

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


# ---------------------------------------------------------------- references

def build_references(c):
    q = c.cursor()

    def facts(where, params=()):
        return [dict(r) for r in q.execute(
            "SELECT id, weight, importance, "
            "COALESCE(message_timestamp, created_at) ts, fact, "
            "target_user, subject_ref_id, status, tg_message_id, source_ids, "
            "origin FROM graph_facts "
            "WHERE chat_id=? AND status='confirmed' AND " + where,
            (CHAT, *params))]

    shiz = facts("(fact LIKE ?)", (P_SHIZ,))
    shiz_broad = facts("(fact LIKE ? OR fact LIKE ?)", (P_SHIZ, P_SHIZ_BROAD))
    shiz_years = sorted({year(r["ts"]) for r in shiz if year(r["ts"])})
    shiz_top = [r["id"] for r in sorted(
        shiz, key=lambda r: (-(r["weight"] or 0), -(r["ts"] or 0)))[:20]]
    shiz_broad_top = [r["id"] for r in sorted(
        shiz_broad, key=lambda r: (-(r["weight"] or 0),
                                   -(r["ts"] or 0)))[:20]]
    shiz_eps = [r[0] for r in q.execute(
        "SELECT id FROM lore_stories WHERE chat_id=? AND "
        "(story LIKE ? OR topic LIKE ? OR story LIKE ?)",
        (CHAT, P_SHIZ, P_SHIZ, P_SHIZ_BROAD))]
    lore = [dict(r) for r in q.execute(
        "SELECT id, topic, last_ts FROM lore_stories WHERE chat_id=? "
        "ORDER BY last_ts", (CHAT,))]
    lekha = facts("(target_user=? OR fact LIKE ?) AND "
                  "message_timestamp IS NOT NULL", (NAME_LEKHA, P_LEKH))
    lekha_years = sorted({year(r["ts"]) for r in lekha if year(r["ts"])})
    lekha_top = [r["id"] for r in sorted(
        lekha, key=lambda r: (-(r["weight"] or 0), -(r["ts"] or 0)))[:20]]
    diana = facts("(target_user=? OR fact LIKE ?) AND "
                  "message_timestamp IS NOT NULL", (NAME_DIANA, P_DIAN))
    diana_years = sorted({year(r["ts"]) for r in diana if year(r["ts"])})
    diana_top = [r["id"] for r in sorted(
        diana, key=lambda r: (-(r["weight"] or 0), -(r["ts"] or 0)))[:20]]
    msg = q.execute(
        "SELECT id, timestamp, user_id, length(COALESCE(text,'')) AS text_len "
        "FROM smart_messages WHERE id=?", (CONFLICT_MSG,)).fetchone()
    ctx_rows = [dict(r) for r in q.execute(
        "SELECT id, timestamp, user_id FROM smart_messages "
        "WHERE id BETWEEN ? AND ? ORDER BY id", CONFLICT_WINDOW)]
    d_facts = facts("message_timestamp IS NOT NULL AND "
                    "strftime('%Y', message_timestamp,'unixepoch')='2025' "
                    "AND (fact LIKE ?) AND (fact LIKE ? OR fact LIKE ?)",
                    (P_KORSAR, P_KONFLIKT, P_OL))
    return {
        "A": {"facts_shiz": len(shiz), "shiz_years": shiz_years,
              "shiz_top_fact_ids": shiz_top,
              "years": sorted({year(r["ts"]) for r in shiz_broad
                               if year(r["ts"])}),
              "top_fact_ids": shiz_broad_top,
              "facts_broad": len(shiz_broad),
              "episode_ids": shiz_eps},
        "B": {"lore_total": len(lore),
              "lore_years": hist([year(r["last_ts"]) for r in lore]),
              "lore_ids": [r["id"] for r in lore]},
        "C": {"facts": len(lekha), "years": lekha_years,
              "top_fact_ids": lekha_top},
        "D": {"message_present": bool(msg),
              "message_year": year(msg["timestamp"]) if msg else None,
              "context_ids": [r["id"] for r in ctx_rows],
              "fact_ids": [r["id"] for r in d_facts],
              "fact_count": len(d_facts), "year": 2025},
        "E": {"facts": len(diana), "years": diana_years,
              "top_fact_ids": diana_top},
    }


def person_data(c, alias, uid):
    q = c.cursor()
    name_row = q.execute(
        "SELECT author_name FROM smart_messages WHERE user_id=? AND "
        "chat_id=? AND COALESCE(author_name,'')<>'' "
        "GROUP BY author_name ORDER BY COUNT(*) DESC LIMIT 1",
        (uid, CHAT)).fetchone()
    name = str(name_row["author_name"] if name_row else "")
    msg_years = {
        str(r["y"]): r["c"] for r in q.execute(
            "SELECT strftime('%Y', timestamp, 'unixepoch') AS y, COUNT(*) AS c "
            "FROM smart_messages WHERE chat_id=? AND user_id=? "
            "GROUP BY y ORDER BY y", (CHAT, uid)) if r["y"]}
    fact_years = {
        str(r["y"]): r["c"] for r in q.execute(
            "SELECT strftime('%Y', COALESCE(message_timestamp, created_at), "
            "'unixepoch') AS y, COUNT(*) AS c FROM graph_facts "
            "WHERE chat_id=? AND status='confirmed' AND "
            "(subject_ref_id=? OR target_user=? OR fact LIKE ?) "
            "GROUP BY y ORDER BY y", (CHAT, uid, name, "%" + name + "%"))
        if r["y"]} if name else {}
    return {"alias": alias, "uid": uid, "name_present": bool(name),
            "messages_by_year": msg_years, "confirmed_facts_by_year": fact_years}


# ---------------------------------------------------------------- metric core

def cand_dict(c):
    return {
        "entity_type": str(c.entity_type), "entity_id": str(c.entity_id),
        "channel": str(c.channel), "year": year(c.sent_at),
        "sent_at": int(c.sent_at or 0), "source_ref_id": c.source_ref_id,
        "provenance_backed": bool(c.provenance_backed),
        "author_id": c.author_id,
        "subject_entity_id": c.subject_entity_id,
        "preview_len": len(str(c.preview or "")),
    }


def rel_dict(r):
    return {"edge_id": r.get("edge_id"), "fact_id": r.get("fact_id"),
            "origin": str(r.get("origin") or ""),
            "has_unsupported_sources": bool(r.get("has_unsupported_sources")),
            "year": r.get("year")}


def text_of(row):
    return str((row or {}).get("fact") or "").casefold()


def fact_id(row):
    try:
        return int((row or {}).get("id"))
    except (TypeError, ValueError):
        return None


REL_VERBS = ("\u043e\u0441\u043a\u043e\u0440\u0431\u0438\u043b",
             "\u043e\u0441\u043a\u043e\u0440\u0431\u043b\u044f\u0435\u0442",
             "\u0443\u0442\u0432\u0435\u0440\u0436\u0434\u0430\u0435\u0442",
             "\u0443\u043f\u043e\u043c\u0438\u043d\u0430\u0435\u0442",
             "\u0441\u0447\u0438\u0442\u0430\u0435\u0442",
             "\u043a\u043e\u043d\u0444\u043b\u0438\u043a\u0442",
             "\u043e\u0442\u043d\u043e\u0441\u0438\u0442\u0441\u044f")


def has_source(row):
    return bool(row.get("source_ids") or row.get("tg_message_id")
                or row.get("subject_ref_id") or row.get("source_ref_id"))


def compute(delivered, candidates, relations, *, ref_years, ref_fact_ids,
            ref_episode_ids, subject_terms, strict_terms=None,
            strict_require=None, target_year=None, target_message_id=None):
    delivered = [r for r in (delivered or ()) if isinstance(r, dict)]
    candidates = [c if isinstance(c, dict) else cand_dict(c)
                  for c in (candidates or ())]
    relations = list(relations or ())
    rows = len(delivered)
    known = [y for y in (row_year(r) for r in delivered) if y]
    ref_years = list(ref_years or [])
    hit_years = sorted(set(known) & set(ref_years))
    coverage = (len(hit_years) / len(ref_years)) if ref_years else None
    ref_fact_ids = set(ref_fact_ids or [])
    delivered_facts = {fact_id(r) for r in delivered if fact_id(r)}
    fact_hits = sorted(delivered_facts & ref_fact_ids)
    ref_episode_ids = {str(x) for x in (ref_episode_ids or ())}
    ep_hits = sorted({str(c.get("entity_id")) for c in candidates
                      if str(c.get("entity_type")) == "episode"
                      and str(c.get("entity_id")) in ref_episode_ids})
    subj = tuple(str(t).casefold() for t in (subject_terms or ()))
    rel_matches = [r for r in delivered
                   if any(t in text_of(r) for t in subj)] if subj else []
    strict_matches = []
    if strict_terms:
        st = tuple(str(t).casefold() for t in strict_terms)
        for r in delivered:
            txt = text_of(r)
            ok = (all(t in txt for t in st) if strict_require == "all"
                  else any(t in txt for t in st))
            if ok:
                strict_matches.append(r)
    target_inside = None
    if target_year is not None and known:
        target_inside = sum(1 for y in known
                            if int(y) == int(target_year)) / len(known)
    relation_claims = [r for r in delivered
                       if any(v in text_of(r) for v in REL_VERBS)]
    unbacked = [r for r in relation_claims if not has_source(r)]
    unsupported = [r for r in relations if r.get("has_unsupported_sources")]
    target_msg_hit = None
    if target_message_id is not None:
        target_msg_hit = any(str(c.get("entity_type")) == "message"
                             and str(c.get("entity_id")) == str(target_message_id)
                             for c in candidates)
    return {
        "rows": rows,
        "delivered_years": hist(known),
        "old_rows_2025_or_earlier": sum(1 for y in known if y <= 2025),
        "ref_years": ref_years,
        "coverage_hit_years": hit_years,
        "coverage_ratio": coverage,
        "fact_hits": fact_hits,
        "fact_hit_count": len(fact_hits),
        "ref_fact_count": len(ref_fact_ids),
        "fact_coverage": ((len(fact_hits) / len(ref_fact_ids))
                          if ref_fact_ids else None),
        "episode_hit_count": len(ep_hits),
        "ref_episode_count": len(ref_episode_ids),
        "relevance": (len(rel_matches) / rows) if rows else None,
        "strict_matches": len(strict_matches) if strict_terms else None,
        "strict_relevance": ((len(strict_matches) / rows)
                             if (strict_terms and rows) else None),
        "target_year": target_year,
        "chronological_accuracy": target_inside,
        "target_message_id": target_message_id,
        "target_message_hit": target_msg_hit,
        "relation_claim_rows": len(relation_claims),
        "unbacked_relation_like_rows": len(unbacked),
        "unsupported_relation_edges": len(unsupported),
    }


def row_dict(r):
    return {
        "id": fact_id(r), "year": row_year(r), "status": r.get("status"),
        "origin": str(r.get("origin") or ""),
        "subject_ref_id": r.get("subject_ref_id"),
        "tg_message_id": r.get("tg_message_id"),
        "has_source_ids": bool(r.get("source_ids")),
        "period_fill": bool(r.get("period_fill")),
        "weight": r.get("weight"), "importance": r.get("importance"),
        "fact_len": len(str(r.get("fact") or "")),
    }


# ---------------------------------------------------------------- append rules

def _append_period_rows(rows, extra, limit, budget):
    """Byte-identical copy of the deployed
    DirectChatService._rag_append_period_rows body (classmethod, unchanged by
    the 2.58.257 MEM-07 fix). Kept local to avoid importing the whole
    telegram service in a read-only probe."""
    rows = list(rows or ())
    seen = {row.get("id") for row in rows}
    added = 0
    for row in extra or ():
        if added >= budget or len(rows) >= int(limit):
            break
        if row.get("id") in seen:
            continue
        if PROV.is_self_referential_origin(row.get("origin")):
            continue
        row["period_fill"] = True
        rows.append(row)
        seen.add(row.get("id"))
        added += 1
    return rows


def variant(base_rows, accepted, top_k, *, reserved):
    budget = max(1, top_k // SLOT_DIV)
    accepted = [dict(r) for r in (accepted or ())]
    base_ids = {r.get("id") for r in base_rows}
    candidates = []
    for row in accepted:
        if row.get("id") in base_ids:
            continue
        if PROV.is_self_referential_origin(row.get("origin")):
            continue
        candidates.append(row)
    to_append = (RESERVE(candidates, budget=budget) if reserved
                 else candidates[:budget])
    remaining = max(0, top_k - len(base_rows))
    drop = max(0, len(to_append) - remaining)
    trimmed = list(base_rows[:max(0, len(base_rows) - drop)])
    delivered = _append_period_rows(trimmed, to_append, top_k, budget)
    return {
        "budget": budget,
        "candidate_ids": [r.get("id") for r in candidates],
        "candidate_years": [row_year(r) for r in candidates],
        "appended_ids": [r.get("id") for r in to_append],
        "appended_years": [row_year(r) for r in to_append],
        "delivered": delivered,
    }


# ---------------------------------------------------------------- scenarios

class StubLLM:
    async def generate(self, *a, **k):
        raise RuntimeError("generate_disabled_by_probe")

    async def embed(self, *a, **k):
        raise RuntimeError("embed_disabled_by_probe")

    async def rerank(self, *a, **k):
        raise RuntimeError("rerank_disabled_by_probe")


def mask_names(text):
    if not text:
        return text
    out = str(text)
    for nm in (NAME_LEKHA, NAME_DIANA):
        out = out.replace(nm, "<subject>")
    return out


async def noop(*a, **k):
    return None


async def run_scenario(ds, mem, cid, query, policy, refs, opts):
    base = await RETRIEVE(ds, mem, REQ(
        chat_id=CHAT, query=query, mode="specific", top_k=TOP_K,
        channels=("vector",), preserve_channel_order=True,
        include_self=True, include_direct_reply=True, memory_scope=policy))
    base_rows = [dict(r) for r in (base.fact_rows or ())]
    base_cands = [cand_dict(c) for c in (base.candidates or ())]
    base_rels = [rel_dict(r) for r in (base.relations or ())]
    intent = RESOLVE_INTENT(query, memory_scope=policy)
    allowed = REPLACE_ALLOWED(intent, policy)
    period = None
    period_rows = []
    accepted = []
    selection = {}
    if allowed:
        period = await RETRIEVE(ds, mem, REQ(
            chat_id=CHAT, query=query, mode="specific", top_k=32,
            channels=("lexical", "vector"), preserve_channel_order=True,
            include_self=True, include_direct_reply=True,
            memory_scope=policy, lexical_stem=True,
            include_archived=policy in ("historical", "auto"),
            period_fill=True, exclude_years=(), period_intent=intent))
        period_rows = [dict(r) for r in (period.fact_rows or ())]
        accepted, selection = SELECT_PERIOD(
            period_rows, query=query, intent=intent, policy=policy,
            slots=max(1, TOP_K // SLOT_DIV))
    cands = base_cands + ([cand_dict(c) for c in (period.candidates or ())]
                          if period else [])
    rels = base_rels + ([rel_dict(r) for r in (period.relations or ())]
                        if period else [])
    out = {
        "scenario": cid, "query": mask_names(query), "policy": policy,
        "intent": intent.as_dict(), "replace_allowed": bool(allowed),
        "base_rows": len(base_rows), "base_years": hist(
            [row_year(r) for r in base_rows]),
        "base_status": base.status, "base_channels": list(
            base.channels_used or ()),
        "base_period_fill": base.period_fill,
        "period_rows": len(period_rows),
        "period_years": hist([row_year(r) for r in period_rows]),
        "accepted_ids": [r.get("id") for r in accepted],
        "accepted_years": [row_year(r) for r in accepted],
        "selection": selection,
        "period_fill": period.period_fill if period else None,
        "variants": {},
    }
    for label, reserved in (("classic_prefix", False),
                            ("reserved_oldrow", True)):
        v = variant(base_rows, accepted, TOP_K, reserved=reserved)
        m = compute(v["delivered"], cands, rels,
                    ref_years=refs.get("years"),
                    ref_fact_ids=refs.get("fact_ids"),
                    ref_episode_ids=refs.get("episode_ids"),
                    subject_terms=opts.get("subject_terms", ()),
                    strict_terms=opts.get("strict_terms"),
                    strict_require=opts.get("strict_require"),
                    target_year=opts.get("target_year"),
                    target_message_id=opts.get("target_message_id"))
        m["delivered_fact_ids"] = [fact_id(r) for r in v["delivered"]]
        m["delivered_rows"] = [row_dict(r) for r in v["delivered"]]
        m["budget"] = v["budget"]
        m["candidate_ids"] = v["candidate_ids"]
        m["candidate_years"] = v["candidate_years"]
        m["appended_ids"] = v["appended_ids"]
        m["appended_years"] = v["appended_years"]
        out["variants"][label] = m
    return out


def _scenario_refs(refs):
    A = {"years": refs["A"]["years"], "fact_ids": refs["A"]["top_fact_ids"],
         "episode_ids": refs["A"]["episode_ids"]}
    B = {"years": [2022, 2023, 2024, 2025, 2026], "fact_ids": [],
         "episode_ids": refs["B"]["lore_ids"]}
    C = {"years": refs["C"]["years"], "fact_ids": refs["C"]["top_fact_ids"],
         "episode_ids": []}
    D = {"years": [2025], "fact_ids": refs["D"]["fact_ids"],
         "episode_ids": []}
    E = {"years": refs["E"]["years"], "fact_ids": refs["E"]["top_fact_ids"],
         "episode_ids": []}
    return A, B, C, D, E


SCENARIOS = [
    ("A1_auto", Q_A1, "auto",
     {"subject_terms": (T_SHIZ, T_KONF), "strict_terms": (T_SHIZ,),
      "strict_require": "any"}),
    ("A1_historical", Q_A1, "historical",
     {"subject_terms": (T_SHIZ, T_KONF), "strict_terms": (T_SHIZ,),
      "strict_require": "any"}),
    ("A1P_auto", Q_A1P, "auto",
     {"subject_terms": (T_SHIZ, T_KONF), "strict_terms": (T_SHIZ,),
      "strict_require": "any"}),
    ("A1P_historical", Q_A1P, "historical",
     {"subject_terms": (T_SHIZ, T_KONF), "strict_terms": (T_SHIZ,),
      "strict_require": "any"}),
    ("B_retell", Q_B, "historical",
     {"subject_terms": (T_KONF, T_LORE, T_LETOPIS)}),
    ("C_person", Q_C, "auto", {"subject_terms": (T_LEKH,)}),
    ("D_conflict_2025", Q_D, "auto",
     {"subject_terms": (T_KORSAR, T_KONFLIKT), "target_year": 2025,
      "target_message_id": CONFLICT_MSG}),
    ("E_diana_years", Q_E, "historical",
     {"subject_terms": (T_DIAN,), "strict_terms": (T_DIAN, T_OTNOSH),
      "strict_require": "all"}),
]


async def measure_facts(ds, mem, refs, only=None):
    A, B, C, D, E = _scenario_refs(refs)
    refmap = {"A1": A, "A1P": A, "B": B, "C": C, "D": D, "E": E}
    out = {}
    for cid, query, policy, opts in SCENARIOS:
        if only and cid not in only:
            continue
        r = await run_scenario(ds, mem, cid, query, policy,
                               refmap[cid.split("_")[0]], opts)
        out[cid] = r
        rf = r["variants"]["reserved_oldrow"]
        cl = r["variants"]["classic_prefix"]
        log("SCEN", cid, "rows", rf["rows"], "years", rf["delivered_years"],
            "cov_fixed", rf["coverage_ratio"], "cov_classic",
            cl["coverage_ratio"], "appended", rf["appended_ids"])
    return out


# ---------------------------------------------------------------- people

def resolve_source(c, row):
    ids = []
    tg = row.get("tg_message_id")
    if tg:
        ids.append(("tg_message_id", int(tg)))
    raw = row.get("source_ids")
    if raw:
        try:
            parsed = json.loads(raw) if isinstance(raw, str) else raw
        except Exception:
            parsed = None
        if isinstance(parsed, list):
            for x in parsed[:5]:
                if isinstance(x, int):
                    ids.append(("source_ids", x))
                elif isinstance(x, str):
                    digits = "".join(ch for ch in x if ch.isdigit())
                    if digits:
                        ids.append(("source_ids", int(digits)))
    for kind, mid in ids:
        rec = c.execute(
            "SELECT id, timestamp, user_id, length(COALESCE(text,'')) AS "
            "text_len, COALESCE(text,'') AS text FROM smart_messages "
            "WHERE id=?", (mid,)).fetchone()
        if rec:
            txt = str(rec["text"] or "").casefold()
            return {"kind": kind, "message_id": int(rec["id"]),
                    "year": year(rec["timestamp"]),
                    "author_uid": rec["user_id"], "text_len": rec["text_len"],
                    "text": txt}
    return None


def source_checks(src, name, subject_terms):
    if not src:
        return {"resolved": False}
    txt = src.pop("text")
    nm = str(name or "").casefold()
    return {
        "resolved": True,
        "message_id": src["message_id"], "year": src["year"],
        "author_uid": src["author_uid"], "text_len": src["text_len"],
        "subject_name_in_text": bool(nm) and nm in txt,
        "subject_terms_in_text": any(t in txt for t in subject_terms),
    }


async def measure_people(ds, mem, refs_raw, c):
    out = {}
    now = int(time.time())
    for uid, alias in PEOPLE:
        if SMOKE and alias != "P1":
            continue
        p = person_data(c, alias, uid)
        name = ""
        row = c.execute(
            "SELECT author_name FROM smart_messages WHERE user_id=? AND "
            "chat_id=? AND COALESCE(author_name,'')<>'' "
            "GROUP BY author_name ORDER BY COUNT(*) DESC LIMIT 1",
            (uid, CHAT)).fetchone()
        if row:
            name = str(row["author_name"])
        p["name_present"] = bool(name)
        for scope in ("auto", "historical"):
            key = "profile_" + scope
            try:
                facts = await asyncio.wait_for(
                    ds.get_subject_profile_facts(CHAT, name, 10, now,
                                                 user_id=uid, scope=scope),
                    180)
            except Exception as exc:
                p[key] = {"error": type(exc).__name__}
                facts = None
            if facts is not None:
                p[key] = {
                    "facts": len(facts),
                    "years": hist([year(f.get("message_timestamp")
                                       or f.get("created_at")
                                       or f.get("rag_ts"))
                                   for f in facts if isinstance(f, dict)]),
                }
        try:
            periods = await asyncio.wait_for(
                ds.get_author_message_periods(CHAT, uid, 10), 180)
            p["author_message_periods"] = {
                "count": len(periods or ()),
                "years": hist([(r or {}).get("as_of_year")
                               for r in (periods or ())]),
            }
        except Exception as exc:
            p["author_message_periods"] = {"error": type(exc).__name__}
        q = Q_PERSON % name if name else ""
        p["query_masked"] = Q_PERSON % ("<subject:" + alias + ">") if name else ""
        for scope in ("auto", "historical"):
            try:
                res = await asyncio.wait_for(RETRIEVE(
                    ds, mem, REQ(chat_id=CHAT, query=q, mode="specific",
                                 top_k=10, channels=("vector",),
                                 preserve_channel_order=True,
                                 include_self=True, include_direct_reply=True,
                                 memory_scope=scope,
                                 subject_names=((name,) if name else ()),
                                 subject_entity_ids=(uid,))), 300)
                rows = [dict(r) for r in (res.fact_rows or ())]
                detail = []
                for r in rows:
                    src = resolve_source(c, r)
                    checks = source_checks(src, name, (T_LEKH, T_DIAN))
                    detail.append({"fact_id": r.get("id"),
                                   "year": row_year(r),
                                   "origin": str(r.get("origin") or ""),
                                   "has_source": has_source(r),
                                   "source": checks})
                p["retrieval_" + scope] = {
                    "rows": len(rows),
                    "years": hist([row_year(r) for r in rows]),
                    "old_rows_2025_or_earlier": sum(
                        1 for r in rows
                        if (row_year(r) or 9999) <= 2025),
                    "old_rows_with_resolved_source": sum(
                        1 for d in detail
                        if (d["year"] or 9999) <= 2025
                        and d["source"].get("resolved")),
                    "status": res.status,
                    "channels": list(res.channels_used or ()),
                    "detail": detail,
                }
            except Exception as exc:
                p["retrieval_" + scope] = {"error": type(exc).__name__,
                                           "text": str(exc)[:200]}
        out[alias] = p
        log("PERSON", alias, p.get("retrieval_auto", {}).get("years"),
            p.get("retrieval_historical", {}).get("years"))
    return out


# ---------------------------------------------------------------- episodes

async def measure_episode(ds, mem, refs_raw):
    res = await RETRIEVE(ds, mem, REQ(
        chat_id=CHAT, query=Q_B, mode="episodic", top_k=20,
        channels=("episode",), preserve_channel_order=True,
        include_self=True, include_direct_reply=True,
        memory_scope="historical"))
    cands = [cand_dict(c) for c in (res.candidates or ())]
    ep_ids = [str(c["entity_id"]) for c in cands
              if c["entity_type"] == "episode"]
    lore_ids = {str(x) for x in refs_raw["B"]["lore_ids"]}
    hits = sorted(set(ep_ids) & lore_ids)
    return {"status": res.status, "channels": list(res.channels_used or ()),
            "candidates": len(cands), "episode_ids": ep_ids,
            "lore_hits": hits, "lore_total": len(lore_ids),
            "lore_coverage": (len(hits) / max(1, len(lore_ids)))}


# ---------------------------------------------------------------- main

async def main():
    global PROV, RETRIEVE, REQ, RESOLVE_INTENT, REPLACE_ALLOWED
    global SELECT_PERIOD, RESERVE, PROJECT_RELATIONS

    os.chdir(BASE)
    sys.path.insert(0, BASE)

    result = {"artifact_kind": "vmq_evidence_measure_readonly",
              "measured_at_utc": datetime.datetime.now(
                  datetime.timezone.utc).isoformat(),
              "snapshot": {"path": SNAP},
              "chat_id": CHAT, "errors": []}
    if not os.path.exists(SNAP):
        result["errors"].append("snapshot_missing")
        print("===JSON_BEGIN===")
        print(json.dumps(result, default=str))
        print("===JSON_END===")
        return
    result["snapshot"]["stat_before"] = stat_of(SNAP)
    result["snapshot"]["sidecars_before"] = sidecars(SNAP)

    import aiosqlite
    from services.database import DatabaseService
    from services.summary_memory import MemoryManager
    import services.provenance as prov_mod
    from services import mca_retrieval_context as rc

    PROV = prov_mod
    RETRIEVE = rc.retrieve
    REQ = rc.RetrievalRequest
    RESOLVE_INTENT = rc.resolve_period_intent
    REPLACE_ALLOWED = rc.period_replace_allowed
    SELECT_PERIOD = rc.select_period_rows
    RESERVE = rc.reserve_period_append
    PROJECT_RELATIONS = rc.project_relations

    try:
        from config.settings import settings as app_settings
        result["settings"] = {
            "embedding_model_name": getattr(
                app_settings, "EMBEDDING_MODEL_NAME", None),
            "embedding_preprocessing": getattr(
                app_settings, "EMBEDDING_PREPROCESSING_VERSION", None),
            "embedding_key_configured": bool(
                getattr(app_settings, "EMBEDDING_API_KEY", "")),
            "llm_key_configured": bool(getattr(
                app_settings, "LLM_API_KEY", "")),
        }
    except Exception as exc:
        result["settings"] = {"error": type(exc).__name__}

    uri = ro_uri(SNAP)
    sync = ro()
    try:
        result["references"] = build_references(sync)
    finally:
        sync.close()

    async def open_ds():
        d = DatabaseService(SNAP)
        d.db = await aiosqlite.connect(uri, uri=True)
        d.db.row_factory = aiosqlite.Row
        await d.db.execute("PRAGMA query_only=ON")
        d.touch_graph_facts = noop
        return d

    async def embed_no_store(self, texts, vectors):
        return None

    async def no_cache(self, texts):
        return {}, list(texts)

    # ---- run A: deterministic path (no embedding provider)
    ds = await open_ds()
    mem = MemoryManager(ds, StubLLM())
    try:
        result["run_A_facts"] = await measure_facts(
            ds, mem, result["references"],
            only=("A1_historical",) if SMOKE else None)
        result["run_A_episode"] = await measure_episode(
            ds, mem, result["references"])
        try:
            card = await asyncio.wait_for(ds.get_persona_card(
                CHAT, NAME_LEKHA, 20, int(time.time()), user_id=UID_TOP), 180)
        except Exception as exc:
            card = {"error": type(exc).__name__}
        links = (card or {}).get("links") or []
        cf = (card or {}).get("facts") or []
        card_rels = [rel_dict(r) for r in PROJECT_RELATIONS(links, 20)]
        result["run_A_persona_card"] = {
            "facts": len(cf), "links": len(links),
            "fact_years": hist([year(f.get("rag_ts")
                                     or f.get("message_timestamp")
                                     or f.get("created_at"))
                                for f in cf if isinstance(f, dict)]),
            "relations": len(card_rels),
            "unsupported_relations": sum(
                1 for r in card_rels if r["has_unsupported_sources"]),
            "error": (card or {}).get("error") if isinstance(card, dict) else None,
        }
        rel_probe = await RETRIEVE(ds, mem, REQ(
            chat_id=CHAT, query=NAME_LEKHA, mode="specific", top_k=20,
            channels=("vector",), preserve_channel_order=True,
            include_self=True, include_direct_reply=True, memory_scope="auto",
            include_relations=True, subject_names=(NAME_LEKHA,),
            subject_entity_ids=(UID_TOP,)))
        result["run_A_relations"] = {
            "query_masked": "<subject:" + "P_LEKHA_ALIAS" + ">",
            "count": len(rel_probe.relations or ()),
            "relations": [rel_dict(r) for r in (rel_probe.relations or ())],
        }
        result["run_A_vector_state"] = {
            "vec_available": bool(getattr(mem, "_vec_available", False)),
            "vec_off_reason": getattr(mem, "_vec_off_reason", None),
        }
        sync = ro()
        try:
            result["people"] = await measure_people(
                ds, mem, result["references"], sync)
        finally:
            sync.close()
    finally:
        try:
            await ds.db.close()
        except Exception:
            pass

    # ---- run B: archive query path (real query embeddings, bounded)
    result["run_B"] = {"status": "skipped", "embed_calls": 0}
    if not SMOKE:
        try:
            from services.llm_client import LLMClient
            from services import hot_config as hot
            from config.settings import settings as s
            base_llm = LLMClient(
                hot.get("models.llm_base_url", s.LLM_BASE_URL),
                hot.get("keys.llm_api_key", s.LLM_API_KEY),
                hot.get("models.llm_model_name", s.LLM_MODEL_NAME),
                hot.get("models.embedding_model_name", s.EMBEDDING_MODEL_NAME),
                embed_base_url=hot.get("models.embedding_base_url",
                                       s.EMBEDDING_BASE_URL),
                embed_api_key=hot.get("keys.embedding_api_key",
                                      s.EMBEDDING_API_KEY),
            )
            counter = {"calls": 0, "texts": 0}
            orig_embed = base_llm.embed

            async def counted_embed(texts):
                counter["calls"] += 1
                counter["texts"] += len(list(texts or ()))
                return await orig_embed(list(texts))

            async def blocked(*a, **k):
                raise RuntimeError("generation_disabled_by_probe")

            base_llm.embed = counted_embed
            base_llm.generate = blocked
            if hasattr(base_llm, "generate_background"):
                base_llm.generate_background = blocked
            if hasattr(base_llm, "rerank"):
                base_llm.rerank = blocked
            ds2 = await open_ds()
            mem2 = MemoryManager(ds2, base_llm)
            mem2._embed_cache_lookup = no_cache.__get__(mem2)
            mem2._embed_cache_store = embed_no_store.__get__(mem2)
            try:
                result["run_B"]["facts"] = await measure_facts(
                    ds2, mem2, result["references"],
                    only=("A1_historical", "A1P_historical"))
                result["run_B"]["vector_state"] = {
                    "vec_available": bool(
                        getattr(mem2, "_vec_available", False)),
                    "vec_off_reason": getattr(mem2, "_vec_off_reason", None),
                }
                try:
                    result["run_B"]["identity"] = mem2._identity_fingerprint()
                except Exception as exc:
                    result["run_B"]["identity_error"] = type(exc).__name__
            finally:
                try:
                    await ds2.db.close()
                except Exception:
                    pass
                try:
                    await base_llm.close()
                except Exception:
                    pass
            result["run_B"]["status"] = "executed"
            result["run_B"]["embed_calls"] = counter["calls"]
            result["run_B"]["embed_texts"] = counter["texts"]
        except Exception as exc:
            result["run_B"] = {"status": "failed",
                               "error": "%s: %s" % (type(exc).__name__,
                                                    str(exc)[:300])}
    else:
        result["run_B"]["status"] = "skipped_smoke"

    result["snapshot"]["stat_after"] = stat_of(SNAP)
    result["snapshot"]["sidecars_after"] = sidecars(SNAP)
    if not SMOKE:
        try:
            digest, size = sha256_file(SNAP)
            result["snapshot"]["sha256"] = digest
            result["snapshot"]["bytes_read"] = size
        except Exception as exc:
            result["snapshot"]["sha256_error"] = type(exc).__name__

    print("===JSON_BEGIN===")
    print(json.dumps(result, default=str))
    print("===JSON_END===")


if __name__ == "__main__":
    asyncio.run(main())
