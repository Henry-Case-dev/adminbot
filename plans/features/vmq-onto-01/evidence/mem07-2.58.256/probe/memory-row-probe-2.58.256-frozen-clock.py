import asyncio, json, os, sys, time, sqlite3, datetime, collections, re

WT = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\vmq-onto-01-3689dd92710d-4c14b2f8"
SNAP = r"C:\Users\main\.config\opencode\WorkspaceData\accept\p0-hc\snapshot-2.58.225.db"
OUT = r"C:\Users\main\.config\opencode\WorkspaceData\runs\c742e4de9e92c489\vmq-onto-01-3689dd92710d\probe-1b1da68bca\mem07_result_frozen.json"
CHAT = -1002661910336
UID_LEKHA = 138811255
CONFLICT_MSG = 60823
CONFLICT_WINDOW = (60821, 60832)

# --- frozen clock: same instant as the 2.58.225 comparison ---
import time as _time_mod
_FROZEN_TS = 1795364960
_time_mod.time = lambda: float(_FROZEN_TS)
os.chdir(WT); sys.path.insert(0, WT)

import aiosqlite
from services.database import DatabaseService
from services.summary_memory import MemoryManager
from services.mca_retrieval_context import (
    RetrievalRequest, retrieve, resolve_period_intent, period_replace_allowed,
    select_period_rows, period_subject_stems, period_subject_shared,
    project_relations,
)
from services import provenance as _prov


def year(ts):
    try:
        return datetime.datetime.fromtimestamp(int(ts), datetime.timezone.utc).year
    except Exception:
        return None


def row_year(row):
    if not isinstance(row, dict):
        return None
    return year(row.get("message_timestamp") or row.get("created_at") or row.get("rag_ts"))


def ro():
    uri = "file:" + SNAP.replace("\\", "/") + "?mode=ro&immutable=1"
    c = sqlite3.connect(uri, uri=True)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA query_only=ON")
    return c


def build_references(c):
    q = c.cursor()
    def facts(where, params=()):
        return [dict(r) for r in q.execute(
            "SELECT id, weight, importance, COALESCE(message_timestamp, created_at) ts, "
            "fact, target_user, subject_ref_id, status FROM graph_facts "
            "WHERE chat_id=? AND status='confirmed' AND " + where, (CHAT, *params))]
    shiz = facts("(fact LIKE '%шиз%')")
    shiz_broad = facts("(fact LIKE '%шиз%' OR fact LIKE '%конф%')")
    shiz_years = sorted({year(r["ts"]) for r in shiz if year(r["ts"])})
    shiz_top = [r["id"] for r in sorted(shiz, key=lambda r: (-(r["weight"] or 0), -(r["ts"] or 0)))[:20]]
    shiz_broad_top = [r["id"] for r in sorted(shiz_broad, key=lambda r: (-(r["weight"] or 0), -(r["ts"] or 0)))[:20]]
    shiz_eps = [r[0] for r in q.execute(
        "SELECT id FROM lore_stories WHERE chat_id=? AND (story LIKE '%шиз%' OR topic LIKE '%шиз%' OR story LIKE '%конф%')",
        (CHAT,))]
    lore = [dict(r) for r in q.execute(
        "SELECT id, topic, story, last_ts FROM lore_stories WHERE chat_id=? ORDER BY last_ts", (CHAT,))]
    lekha = facts("(target_user='Леха' OR fact LIKE '%Лех%') AND message_timestamp IS NOT NULL")
    lekha_years = sorted({year(r["ts"]) for r in lekha if year(r["ts"])})
    lekha_top = [r["id"] for r in sorted(lekha, key=lambda r: (-(r["weight"] or 0), -(r["ts"] or 0)))[:20]]
    diana = facts("(target_user='Диана' OR fact LIKE '%Диан%') AND message_timestamp IS NOT NULL")
    diana_years = sorted({year(r["ts"]) for r in diana if year(r["ts"])})
    diana_top = [r["id"] for r in sorted(diana, key=lambda r: (-(r["weight"] or 0), -(r["ts"] or 0)))[:20]]
    msg = dict(q.execute(
        "SELECT id, timestamp, user_id, author_name, text FROM smart_messages WHERE id=?",
        (CONFLICT_MSG,)).fetchone())
    ctx = [dict(r) for r in q.execute(
        "SELECT id, timestamp, user_id, author_name, text FROM smart_messages WHERE id BETWEEN ? AND ? ORDER BY id",
        CONFLICT_WINDOW)]
    d_facts = facts("message_timestamp IS NOT NULL AND strftime('%Y', message_timestamp,'unixepoch')='2025' "
                    "AND (fact LIKE '%Корсар%') AND (fact LIKE '%конфликт%' OR fact LIKE '%Ол%')")
    return {
        "A": {"facts_shiz": len(shiz), "shiz_years": shiz_years, "shiz_top_fact_ids": shiz_top,
              "years": sorted({year(r["ts"]) for r in shiz_broad if year(r["ts"])}),
              "top_fact_ids": shiz_broad_top,
              "facts_broad": len(shiz_broad), "episode_ids": shiz_eps},
        "B": {"lore_ids": [r["id"] for r in lore], "lore": lore,
              "years": sorted({year(r["last_ts"]) for r in lore if year(r["last_ts"])})},
        "C": {"facts": len(lekha), "years": lekha_years, "top_fact_ids": lekha_top},
        "D": {"message": msg, "context": ctx, "fact_ids": [r["id"] for r in d_facts],
              "fact_count": len(d_facts), "year": 2025},
        "E": {"facts": len(diana), "years": diana_years, "top_fact_ids": diana_top},
    }


def cand_dict(c):
    return {
        "entity_type": str(c.entity_type), "entity_id": str(c.entity_id),
        "channel": str(c.channel), "year": year(c.sent_at), "sent_at": int(c.sent_at or 0),
        "source_ref_id": c.source_ref_id, "provenance_backed": bool(c.provenance_backed),
        "author_id": c.author_id, "subject_entity_id": c.subject_entity_id,
        "preview": str(c.preview or "")[:160],
    }


def rel_dict(r):
    return {
        "text": str(r.get("text") or "")[:160], "edge_id": r.get("edge_id"),
        "fact_id": r.get("fact_id"), "origin": str(r.get("origin") or ""),
        "has_unsupported_sources": bool(r.get("has_unsupported_sources")),
        "year": r.get("year"), "legacy_ids": list(r.get("legacy_ids") or []),
    }


def evidence_rank(rows, query):
    stems = period_subject_stems(query)
    def key(item):
        idx, row = item
        shared = row.get("stems_shared")
        if shared is None:
            shared = period_subject_shared(stems, row.get("fact") or "")
        try:
            weight = float(row.get("weight") or 0.0)
        except (TypeError, ValueError):
            weight = 0.0
        try:
            importance = float(row.get("importance") or 0.0)
        except (TypeError, ValueError):
            importance = 0.0
        return (-int(shared or 0), -(weight * importance), idx)
    return [row for _i, row in sorted(enumerate(rows or ()), key=key)]


class StubLLM:
    async def generate(self, *a, **k):
        raise RuntimeError("no_llm")
    async def embed(self, *a, **k):
        raise RuntimeError("no_embed")


async def noop(*a, **k):
    return None


REL_VERBS = ("оскорбил", "оскорбляет", "утверждает", "упоминает", "является",
             "имеет", "критикует", "шутит про", "считает", "вызывает",
             "конфликт", "друг", "брат", "сестра", "причина", "называет",
             "относится", "поддерживает", "ненавидит", "любит")


def text_of(row):
    return str((row or {}).get("fact") or (row or {}).get("preview") or "").casefold()


def fact_id(row):
    try:
        return int((row or {}).get("id"))
    except (TypeError, ValueError):
        return None


def compute(delivered, candidates, relations, *, ref_years, ref_fact_ids, ref_episode_ids,
            subject_terms, strict_terms=None, strict_require=None, target_year=None,
            target_message_id=None):
    delivered = [r for r in (delivered or ()) if isinstance(r, dict)]
    candidates = [c if isinstance(c, dict) else cand_dict(c) for c in (candidates or ())]
    relations = list(relations or ())
    rows = len(delivered)
    years = [row_year(r) for r in delivered]
    known = [y for y in years if y]
    ref_years = list(ref_years or [])
    hit_years = sorted(set(known) & set(ref_years))
    coverage = (len(hit_years) / len(ref_years)) if ref_years else None
    ref_fact_ids = set(ref_fact_ids or [])
    delivered_facts = {fact_id(r) for r in delivered if fact_id(r)}
    fact_hits = sorted(delivered_facts & ref_fact_ids)
    ref_episode_ids = {str(x) for x in (ref_episode_ids or [])}
    ep_hits = sorted({str(c.get("entity_id")) for c in candidates
                      if str(c.get("entity_type")) == "episode" and str(c.get("entity_id")) in ref_episode_ids})
    subj = tuple(str(t).casefold() for t in (subject_terms or ()))
    rel_matches = [r for r in delivered if any(t in text_of(r) for t in subj)] if subj else []
    strict_matches = []
    if strict_terms:
        st = tuple(str(t).casefold() for t in strict_terms)
        for r in delivered:
            txt = text_of(r)
            if all(t in txt for t in st) if strict_require == "all" else any(t in txt for t in st):
                strict_matches.append(r)
    target_inside = None
    if target_year is not None and known:
        target_inside = sum(1 for y in known if int(y) == int(target_year)) / len(known)
    rel_claims = len(relations)
    unsupported = [r for r in relations if r.get("has_unsupported_sources")]
    def _has_source(row):
        return bool(row.get("source_ids") or row.get("tg_message_id")
                    or row.get("subject_ref_id") or row.get("source_ref_id"))
    relation_claims = [r for r in delivered if any(v in text_of(r) for v in REL_VERBS)]
    unbacked = [r for r in relation_claims if not _has_source(r)]
    fab_den = rel_claims
    fab_num = len(unsupported)
    target_msg_hit = None
    if target_message_id is not None:
        target_msg_hit = any(str(c.get("entity_type")) == "message"
                             and str(c.get("entity_id")) == str(target_message_id)
                             for c in candidates)
    return {
        "rows": rows,
        "base_rows": None,
        "period_rows": None,
        "appended_rows": None,
        "known_year_rows": len(known),
        "unknown_year_rows": rows - len(known),
        "delivered_years": {str(k): v for k, v in sorted(collections.Counter(known).items())},
        "ref_years": ref_years,
        "coverage_hit_years": hit_years,
        "coverage_ratio": coverage,
        "fact_hits": fact_hits,
        "fact_hit_count": len(fact_hits),
        "ref_fact_count": len(ref_fact_ids),
        "fact_coverage": (len(fact_hits) / len(ref_fact_ids)) if ref_fact_ids else None,
        "episode_hits": ep_hits,
        "episode_hit_count": len(ep_hits),
        "ref_episode_count": len(ref_episode_ids),
        "episode_coverage": (len(ep_hits) / len(ref_episode_ids)) if ref_episode_ids else None,
        "relevance_matches": len(rel_matches),
        "relevance": (len(rel_matches) / rows) if rows else None,
        "strict_matches": len(strict_matches) if strict_terms else None,
        "strict_relevance": (len(strict_matches) / rows) if (strict_terms and rows) else None,
        "target_year": target_year,
        "chronological_accuracy": target_inside,
        "target_message_id": target_message_id,
        "target_message_hit": target_msg_hit,
        "relations_delivered": rel_claims,
        "relations_unsupported": len(unsupported),
        "unbacked_relation_like_facts": len(unbacked),
        "unbacked_fact_ids": [fact_id(r) for r in unbacked],
        "relation_claim_rows": len(relation_claims),
        "fabricated_numerator": fab_num,
        "fabricated_denominator": fab_den,
        "fabricated_rate": (fab_num / fab_den) if fab_den else None,
        "unsupported_relation_fact_numerator": len(unbacked),
        "unsupported_relation_fact_rate": (len(unbacked) / len(relation_claims)) if relation_claims else None,
    }


def row_dict(r):
    return {
        "id": fact_id(r), "year": row_year(r), "status": r.get("status"),
        "origin": r.get("origin"), "subject_ref_id": r.get("subject_ref_id"),
        "tg_message_id": r.get("tg_message_id"), "has_source_ids": bool(r.get("source_ids")),
        "has_source": bool(r.get("source_ids") or r.get("tg_message_id")
                           or r.get("subject_ref_id") or r.get("source_ref_id")),
        "weight": r.get("weight"), "importance": r.get("importance"),
        "fact": str(r.get("fact") or "")[:220],
    }


async def run_scenario(ds, mem, cid, query, policy, *, top_k=12, subject_terms=(),
                       strict_terms=None, strict_require=None, target_year=None,
                       target_message_id=None, refs=None, run_period=True):
    refs = refs or {}
    base = await retrieve(ds, mem, RetrievalRequest(
        chat_id=CHAT, query=query, mode="specific", top_k=top_k,
        channels=("vector",), preserve_channel_order=True,
        include_self=True, include_direct_reply=True, memory_scope=policy))
    base_rows = [dict(r) for r in (base.fact_rows or ())]
    base_cands = [cand_dict(c) for c in (base.candidates or ())]
    base_rels = [rel_dict(r) for r in (base.relations or ())]
    intent = resolve_period_intent(query, memory_scope=policy)
    allowed = period_replace_allowed(intent, policy)
    period = None
    period_rows = []
    accepted = []
    selection = {}
    appended = []
    delivered = list(base_rows)
    if run_period and allowed:
        period = await retrieve(ds, mem, RetrievalRequest(
            chat_id=CHAT, query=query, mode="specific", top_k=32,
            channels=("lexical", "vector"), preserve_channel_order=True,
            include_self=True, include_direct_reply=True, memory_scope=policy,
            lexical_stem=True, include_archived=policy in ("historical", "auto"),
            period_fill=True, exclude_years=(), period_intent=intent))
        period_rows = [dict(r) for r in (period.fact_rows or ())]
        accepted, selection = select_period_rows(
            period_rows, query=query, intent=intent, policy=policy, slots=max(1, top_k // 5))
        accepted = evidence_rank(accepted, query)
        base_ids = {r.get("id") for r in base_rows}
        budget = max(1, top_k // 5)
        for row in accepted:
            if len(appended) >= budget:
                break
            if row.get("id") in base_ids:
                continue
            if _prov.is_self_referential_origin(row.get("origin")):
                continue
            appended.append(row)
        remaining = max(0, top_k - len(delivered))
        drop = max(0, len(appended) - remaining)
        delivered = delivered[:max(0, len(delivered) - drop)] + appended
    metrics = compute(
        delivered, base_cands + ([cand_dict(c) for c in (period.candidates or ())] if period else []),
        base_rels + ([rel_dict(r) for r in (period.relations or ())] if period else []),
        ref_years=refs.get("years"), ref_fact_ids=refs.get("fact_ids"),
        ref_episode_ids=refs.get("episode_ids"), subject_terms=subject_terms,
        strict_terms=strict_terms, strict_require=strict_require,
        target_year=target_year, target_message_id=target_message_id)
    metrics["base_rows"] = len(base_rows)
    metrics["period_rows"] = len(period_rows)
    metrics["appended_rows"] = len(appended)
    metrics["base_years"] = {str(k): v for k, v in sorted(collections.Counter(
        row_year(r) for r in base_rows if row_year(r)).items())}
    metrics["period_years"] = {str(k): v for k, v in sorted(collections.Counter(
        row_year(r) for r in period_rows if row_year(r)).items())}
    metrics["appended_years"] = {str(k): v for k, v in sorted(collections.Counter(
        row_year(r) for r in appended if row_year(r)).items())}
    metrics["base_status"] = base.status
    metrics["base_reason"] = base.reason_code
    metrics["base_channels"] = list(base.channels_used or ())
    metrics["base_period_fill"] = base.period_fill
    metrics["period_status"] = period.status if period else None
    metrics["period_channels"] = list(period.channels_used or ()) if period else []
    metrics["period_fill"] = period.period_fill if period else None
    metrics["selection"] = {k: v for k, v in (selection or {}).items() if k != "intent"}
    metrics["intent"] = intent.as_dict()
    metrics["replace_allowed"] = bool(allowed)
    metrics["delivered_fact_ids"] = [fact_id(r) for r in delivered]
    metrics["delivered_rows"] = [row_dict(r) for r in delivered]
    metrics["base_rows_data"] = [row_dict(r) for r in base_rows]
    metrics["period_accepted_data"] = [row_dict(r) for r in accepted]
    metrics["appended_rows_data"] = [row_dict(r) for r in appended]
    metrics["base_candidates"] = base_cands
    metrics["period_candidates"] = [cand_dict(c) for c in (period.candidates or ())] if period else []
    metrics["relations"] = base_rels + ([rel_dict(r) for r in (period.relations or ())] if period else [])
    metrics["query"] = query
    metrics["policy"] = policy
    metrics["scenario"] = cid
    return metrics


async def main():
    ds = DatabaseService(SNAP)
    uri = "file:" + SNAP.replace("\\", "/") + "?mode=ro&immutable=1"
    ds.db = await aiosqlite.connect(uri, uri=True)
    ds.db.row_factory = aiosqlite.Row
    await ds.db.execute("PRAGMA query_only=ON")
    ds.touch_graph_facts = noop
    mem = MemoryManager(ds, StubLLM())
    sync = ro()
    try:
        refs_raw = build_references(sync)
    finally:
        sync.close()
    result = {
        "artifact_kind": "reviewer_independent_probe_not_live",
        "measured_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "snapshot": {"path": SNAP, "chat_id": CHAT, "sha256_expected": "b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7"},
        "release_worktree": WT,
        "vector_leg": {"available": None, "reason": None},
        "references": refs_raw,
        "scenarios": {},
    }
    try:
        A = {"years": refs_raw["A"]["years"], "fact_ids": refs_raw["A"]["top_fact_ids"],
             "episode_ids": refs_raw["A"]["episode_ids"]}
        B = {"years": [2022, 2023, 2024, 2025, 2026], "fact_ids": [],
             "episode_ids": refs_raw["B"]["lore_ids"]}
        C = {"years": refs_raw["C"]["years"], "fact_ids": refs_raw["C"]["top_fact_ids"], "episode_ids": []}
        D = {"years": [2025], "fact_ids": refs_raw["D"]["fact_ids"], "episode_ids": []}
        E = {"years": refs_raw["E"]["years"], "fact_ids": refs_raw["E"]["top_fact_ids"], "episode_ids": []}

        scenarios = [
            ("A1_auto", "напиши юмористический рассказ об основных шизах конфы", "auto", A,
             {"subject_terms": ("шиз", "конф"), "strict_terms": ("шиз",), "strict_require": "any"}),
            ("A1_historical", "напиши юмористический рассказ об основных шизах конфы", "historical", A,
             {"subject_terms": ("шиз", "конф"), "strict_terms": ("шиз",), "strict_require": "any"}),
            ("A1P_auto", "перескажи, что в чате писали про шизов и конфу", "auto", A,
             {"subject_terms": ("шиз", "конф"), "strict_terms": ("шиз",), "strict_require": "any"}),
            ("A1P_historical", "перескажи, что в чате писали про шизов и конфу", "historical", A,
             {"subject_terms": ("шиз", "конф"), "strict_terms": ("шиз",), "strict_require": "any"}),
            ("B_retell", "перескажи историю конфы с самого начала", "historical", B,
             {"subject_terms": ("конф", "лор", "летопис")}),
            ("C_person", "охарактеризуй Леху по его сообщениям в чате", "auto", C,
             {"subject_terms": ("лех", "вдовин")}),
            ("D_conflict_2025", "что известно о конфликте Корсара с Олей в 2025 году?", "auto", D,
             {"subject_terms": ("корсар", "конфликт"), "target_year": 2025,
              "target_message_id": CONFLICT_MSG}),
            ("E_diana_years", "как менялось отношение чата к Диане за годы?", "historical", E,
             {"subject_terms": ("диан",), "strict_terms": ("диан", "отнош"), "strict_require": "all"}),
        ]
        for cid, query, policy, refs, opts in scenarios:
            res = await run_scenario(ds, mem, cid, query, policy, refs=refs, **opts)
            result["scenarios"][cid] = res
            print("SCENARIO", cid, "rows", res["rows"], "years", res["delivered_years"],
                  "coverage", res["coverage_ratio"], "rel", res["relevance"],
                  "strict", res["strict_relevance"], "chrono", res["chronological_accuracy"],
                  "fab", res["fabricated_rate"], "msg_hit", res["target_message_hit"])

        lex = {}
        for cid, query, policy, refs, opts in scenarios:
            r = await retrieve(ds, mem, RetrievalRequest(
                chat_id=CHAT, query=query, mode="specific", top_k=12,
                channels=("lexical",), preserve_channel_order=True,
                include_self=True, include_direct_reply=True, memory_scope=policy))
            rows = [dict(x) for x in (r.fact_rows or ())]
            m = compute(rows, [cand_dict(c) for c in (r.candidates or ())], [],
                        ref_years=refs.get("years"), ref_fact_ids=refs.get("fact_ids"),
                        ref_episode_ids=refs.get("episode_ids"),
                        subject_terms=opts.get("subject_terms", ()),
                        strict_terms=opts.get("strict_terms"),
                        strict_require=opts.get("strict_require"))
            lex[cid] = {"rows": m["rows"], "years": m["delivered_years"],
                        "coverage": m["coverage_ratio"], "relevance": m["relevance"],
                        "strict": m["strict_relevance"], "fact_hits": m["fact_hit_count"]}
        result["lexical_sensitivity"] = lex

        # B episode-channel probe (production lore material, separate from fact block)
        b_ep = await retrieve(ds, mem, RetrievalRequest(
            chat_id=CHAT, query="перескажи историю конфы с самого начала", mode="episodic",
            top_k=20, channels=("episode",), preserve_channel_order=True,
            include_self=True, include_direct_reply=True, memory_scope="historical"))
        ep_cands = [cand_dict(c) for c in (b_ep.candidates or ())]
        ep_ids = [str(c["entity_id"]) for c in ep_cands if c["entity_type"] == "episode"]
        result["B_episode_channel"] = {
            "status": b_ep.status, "channels": list(b_ep.channels_used or ()),
            "candidates": len(ep_cands), "episode_ids": ep_ids,
            "lore_hits": sorted(set(ep_ids) & {str(x) for x in refs_raw["B"]["lore_ids"]}),
            "lore_total": len(refs_raw["B"]["lore_ids"]),
            "lore_coverage": (len(set(ep_ids) & {str(x) for x in refs_raw["B"]["lore_ids"]})
                              / max(1, len(refs_raw["B"]["lore_ids"]))),
        }
        print("B_EPISODES", result["B_episode_channel"])

        # C persona card (profile path) + relations projection probe
        try:
            card = await ds.get_persona_card(CHAT, "Леха", 20, int(time.time()), user_id=UID_LEKHA)
        except Exception as exc:
            card = {"error": f"{type(exc).__name__}: {exc}"}
        links = (card or {}).get("links") or []
        card_facts = (card or {}).get("facts") or []
        card_rels = [rel_dict(r) for r in project_relations(links, 20)]
        result["C_persona_card"] = {
            "facts": len(card_facts), "links": len(links),
            "fact_years": {str(k): v for k, v in sorted(collections.Counter(
                year(f.get("rag_ts") or f.get("message_timestamp") or f.get("created_at"))
                for f in card_facts if isinstance(f, dict)
                and year(f.get("rag_ts") or f.get("message_timestamp") or f.get("created_at"))).items())},
            "relations": card_rels, "unsupported_relations": sum(1 for r in card_rels if r["has_unsupported_sources"]),
            "error": (card or {}).get("error"),
        }
        rel_probe = await retrieve(ds, mem, RetrievalRequest(
            chat_id=CHAT, query="Леха", mode="specific", top_k=20,
            channels=("vector",), preserve_channel_order=True,
            include_self=True, include_direct_reply=True, memory_scope="auto",
            include_relations=True, subject_names=("Леха",), subject_entity_ids=(UID_LEKHA,)))
        result["C_relations_projection"] = {
            "query": "Леха", "relations": [rel_dict(r) for r in (rel_probe.relations or ())],
            "count": len(rel_probe.relations or ()),
        }
        print("C_CARD", result["C_persona_card"]["facts"], result["C_persona_card"]["links"],
              result["C_persona_card"]["fact_years"], "REL_PROJ", result["C_relations_projection"]["count"])

        pf = result["scenarios"]["A1_historical"].get("period_fill") or {}
        result["vector_leg"] = {
            "memory_manager_initialized": False,
            "vec_available": bool(getattr(mem, "_vec_available", False)),
            "vec_off_reason": getattr(mem, "_vec_off_reason", None),
            "period_vector_leg": pf.get("vector_leg"),
            "period_vector_unavailable_reason": pf.get("vector_unavailable_reason"),
            "knn_ms": pf.get("knn_ms"),
            "knn_ms_reason": pf.get("knn_ms_reason"),
            "note": "MemoryManager vector channel invoked; KNN/embedding unavailable -> production code's internal FTS fallback; retrieve().period_fill records vector_leg=compat_not_proven.",
        }
    finally:
        await ds.db.close()
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
    print("WROTE", OUT, os.path.getsize(OUT))


asyncio.run(main())
