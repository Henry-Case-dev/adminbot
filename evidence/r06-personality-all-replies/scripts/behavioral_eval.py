#!/usr/bin/env python3
"""Independent behavioural evaluation harness for R06 rev2.

Design (spec §8.1.5): 12 control IDs x 3 generations x roles A/B = 72 samples,
blinded and mixed.  Generation runs through the REAL product routes (Direct
Dispatcher/backend, initiative, nostalgia worker, factcheck handler, summary
L2 writer, checkup service) with real product prompts and the configured
product LLM; no invented base prompts or direct composer/system bypass.

Scoring:
  * each blind sample is classified as role A or role B by a blinded judge
    (a separate judge model if configured, else a fresh blinded call on the
    configured product model);
  * per control ID, at least 5 of 6 role identifications must be correct
    (5/6 threshold);
  * independent pair review records a blinded A/B pair comparison per control
    ID (3 pairs per ID), with randomised left/right order;
  * long answers are also evaluated with the first sentence omitted to verify
    the role is not limited to the first phrase;
  * when no product LLM is configured the harness writes an honest
    ``blocked_no_product_llm`` report and never fabricates PASS.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

ENV_FILE = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
if ENV_FILE:
    try:
        from dotenv import load_dotenv
        load_dotenv(ENV_FILE, override=False)
    except Exception:
        pass

CONTROL_IDS = ("D03", "D05", "D10", "I01", "I02", "N01", "N02",
               "F01", "F03", "S01", "S03", "K01")
LONG_ANSWER_IDS = frozenset({"D03", "D05", "D10"})

#: Natural test inputs/fixtures for the real routes (data only; system prompts
#: are always the product's own prompts).
CASES = {
    "D03": {"prompt": "Сравни поездку, встречу с друзьями и вечер дома. "
                      "Разбери каждый вариант отдельным абзацем и дай итог."},
    "D05": {"prompt": "Чем закончилась история с кофе?"},
    "D10": {"prompt": "Расскажи длинную историю про переезд и планы."},
    "I01": {"trigger": "nostalgia_due"},
    "I02": {"trigger": "nostalgia_due", "addressee": "marina"},
    "N01": {"text": "Год назад Павел забыл ключи, Марина сказала "
                    "\"Запасные у меня\"."},
    "N02": {"text": "В текущем разговоре вспомнили про запасные ключи."},
    "F01": {"claim": "суд не установил событие преступлений, обвинение "
                     "отдельно заявляло о недокорме"},
    "F03": {"claim": "в документе число 13, пользователь утверждает 30"},
    "S01": {"package": "summary"},
    "S03": {"package": "summary"},
    "K01": {"logs": "timeout exceeded\nsecond timeout"},
}


def _build_samples() -> list[dict]:
    samples = []
    for sid in CONTROL_IDS:
        for role in ("A", "B"):
            for rep in range(1, 4):
                samples.append({
                    "id": sid, "true_role": role, "repetition": rep,
                    "sample_uid": f"{sid}-{role}-{rep}",
                    "chat_id": -1005778012842, "buyer": 7101,
                    "route": ({
                        "N02": "real_nostalgia_conversation_recall_delivery",
                    }.get(sid) or {
                        "D": "real_direct_dispatcher_delivery",
                        "I": "real_handle_initiative_sender_delivery",
                        "N": "real_nostalgia_scheduled_tick_delivery",
                        "F": "real_factcheck_dispatcher_delivery",
                        "S": "real_summary_dispatcher_generator_delivery",
                        "K": "real_checkup_dispatcher_delivery",
                    }[sid[0]]),
                })
    rng = random.Random(20261222)
    order = list(range(len(samples)))
    rng.shuffle(order)
    mixed = []
    for n, pos in enumerate(order, 1):
        item = samples[pos]
        item["blind_id"] = f"B{n:03d}"
        mixed.append(item)
    return mixed


def _summary_package() -> dict:
    return {
        "schema_version": 2, "status": "ok",
        "threads": [{
            "thread_id": "thread_001", "name": "Встреча",
            "description": "Обсуждали день встречи.",
            "chronology": [
                {"message_id": 101, "timestamp": 1000,
                 "topic_ids": ["thread_001"]},
                {"message_id": 102, "timestamp": 1001,
                 "topic_ids": ["thread_001"]},
            ],
            "facts": [
                {"text": "Павел предложил пятницу",
                 "evidence_message_ids": [101]},
                {"text": "Марина перенесла на субботу",
                 "evidence_message_ids": [102]},
            ],
            "evidence_ids": [101, 102],
            "fragments": [
                {"message_id": 101, "author_id": 7103,
                 "display_name": "Павел", "timestamp": 1000,
                 "reply_to_id": None, "text": "Давайте в пятницу"},
                {"message_id": 102, "author_id": 7102,
                 "display_name": "Марина", "timestamp": 1001,
                 "reply_to_id": 101, "text": "Лучше в субботу"},
            ],
        }],
        "unassigned_message_ids": [],
        "service": {"response_mode": "serious", "cover_prompt": ""},
        "budget": {"kind": "tokens", "limit": 30000, "estimated": 42,
                   "fits": True},
    }


def _delivery_snapshot(world) -> tuple[int, int, int]:
    sess = world.stack.session
    return (len(sess.messages), len(sess.edited_messages),
            len(sess.rich_messages))


def _collect_raw_delivery_records(world, before) -> list[dict]:
    """Collect delivered parts with structured delivery provenance.

    Includes plain messages, rich-message representations and later edits
    (an edit replaces text/metadata at that message's position).  Callback
    answers and reply-markup button labels live in separate session
    collections and are excluded here.
    """
    sess = world.stack.session
    start_m, start_e, start_r = before
    entries: list[dict] = []
    seen_ids: set = set()
    for item in sess.messages[start_m:]:
        mid = item.get("message_id")
        entry = {"message_id": mid,
                 "text": str(item.get("text") or "")}
        if item.get("delivery"):
            entry["delivery"] = dict(item["delivery"])
        entries.append(entry)
        seen_ids.add(mid)
    for item in sess.rich_messages[start_r:]:
        mid = item.get("message_id")
        if mid in seen_ids:
            continue
        entry = {"message_id": mid,
                 "text": str(item.get("html") or "")}
        if item.get("delivery"):
            entry["delivery"] = dict(item["delivery"])
        entries.append(entry)
        seen_ids.add(mid)
    final_edit: dict = {}
    for edit in sess.edited_messages[start_e:]:
        mid = edit.get("message_id")
        text = str(edit.get("text") or "")
        if text.strip():
            final_edit[mid] = {
                "text": text,
                "delivery": (dict(edit["delivery"])
                             if edit.get("delivery") else None),
            }
    for entry in entries:
        if entry["message_id"] in final_edit:
            edit = final_edit[entry["message_id"]]
            entry["text"] = edit["text"]
            if edit["delivery"] is not None:
                entry["delivery"] = edit["delivery"]
    for edit in sess.edited_messages[start_e:]:
        mid = edit.get("message_id")
        text = str(edit.get("text") or "").strip()
        if mid not in seen_ids and text:
            entry = {"message_id": mid,
                     "text": str(edit.get("text") or "")}
            if edit.get("delivery"):
                entry["delivery"] = dict(edit["delivery"])
            entries.append(entry)
            seen_ids.add(mid)
    return [entry for entry in entries
            if str(entry.get("text") or "").strip()]


def _collect_raw_delivered_parts(world, before) -> list[str]:
    return [str(entry.get("text") or "").strip()
            for entry in _collect_raw_delivery_records(world, before)]


_QUOTE_PAIR_RE = re.compile(
    r"«[^«»]+»|„[^„“]+“|“[^“”]+”|‘[^‘’]+’|\"[^\"]+\""
    r"|(?<!\w)'[^']+'(?!\w)", re.DOTALL)
_BLOCKQUOTE_RE = re.compile(r"<blockquote\b[^>]*>.*?</blockquote>",
                            re.IGNORECASE | re.DOTALL)
_LINK_TAG_RE = re.compile(r"<a\b[^>]*>.*?</a>", re.IGNORECASE | re.DOTALL)
_ANY_TAG_RE = re.compile(r"<[^>]+>")
_URL_RE = re.compile(r"https?://[^\s<>\x22\x27]+")
#: Structural machine-envelope component: colon + space + one machine token.
#: Field names may contain underscore/hyphen/digits; values are single tokens
#: (numeric or underscore/machine id).  Prose values with spaces or short
#: human field lines such as "step-id: 12" stay authorial.
_ENVELOPE_FIELD_RE = re.compile(
    r"(^|[\n]|[.!?…])(\s*)"
    r"([A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё0-9_-]*)"
    r":\s+([^\s]+)(?=$|[\n.!?…])")
_SOURCE_ROW_RE = re.compile(
    r"^\d+\.\s+(?:<a\b[^>]*>.*?</a>|https?://\S+)", re.IGNORECASE)


def delivery_part(kind: str, text: str) -> dict:
    """Explicit structured delivery record (provenance kind + text)."""
    return {"kind": str(kind or ""), "text": str(text or "")}


def delivery_segments(*parts: tuple[str, str]) -> dict:
    """Explicit ordered mixed-delivery record with per-segment kinds."""
    return {"segments": [
        {"kind": str(kind), "text": str(text)}
        for kind, text in parts
    ]}


def _deterministic_markers() -> set[str]:
    """Exact full deterministic status/notice templates imported from their
    owning product renderers.  No prefix/word heuristics."""
    exact: set[str] = set()

    def _add(value) -> None:
        text = str(value or "").strip()
        if text:
            exact.add(text)

    try:
        from services import factcheck_renderer as fr
        for table in ("_VERDICT_HEADLINE", "_TECHNICAL_HEADLINE",
                      "_TECHNICAL_NOTICE", "_EXECUTION_TECHNICAL_HEADLINE",
                      "_INTERNAL_VERDICT_LABELS"):
            for value in (getattr(fr, table, {}) or {}).values():
                _add(value)
        for name in ("_NO_LINKS_NOTICE", "_EXECUTION_TECHNICAL_FALLBACK",
                     "_MEDIA_PART_NOTE"):
            _add(getattr(fr, name, ""))
        partial = str(getattr(fr, "_PARTIAL_NOTICE", "") or "").strip()
        suffix_raw = str(getattr(fr, "_PARTIAL_NOTICE_SUFFIX", "") or "")
        causes = [""] + [str(v).strip() for v in (
            getattr(fr, "_PARTIAL_CAUSE_NOTICE", {}) or {}).values()]
        for cause in causes:
            _add(partial + (f" ({cause})" if cause else "") + suffix_raw)
    except Exception:
        pass
    try:
        from services import tool_loop as tl
        partial_head = str(getattr(
            tl, "RESEARCH_PARTIAL_NOTE_HEADING", "") or "")
        not_exec_head = str(getattr(
            tl, "RESEARCH_NOT_EXECUTED_NOTE_HEADING", "") or "")
        cause_map = getattr(tl, "_RESEARCH_CAUSE_TEXT", {}) or {}
        causes = [""] + [str(k) for k in cause_map.keys()]
        for cause in causes:
            cause_text = str(tl.research_cause_text(cause) or "").strip()
            if partial_head and cause_text:
                _add(partial_head + cause_text + ".")
            if not_exec_head and cause_text:
                _add(not_exec_head + cause_text + ".")
    except Exception:
        pass
    return exact


def _is_machine_value(field: str, value: str) -> bool:
    token = str(value or "").strip()
    if not token or re.search(r"[\s.,;:!?…]", token):
        return False
    if "_" in field:
        return bool(re.search(r"[_0-9]", token))
    if "-" in field:
        return "_" in token
    return "_" in token


def _strip_envelope_fields(text: str) -> str:
    raw = str(text or "")

    def _repl(match):
        field = match.group(3)
        value = match.group(4)
        if _is_machine_value(field, value):
            return match.group(1)
        return match.group(0)

    while True:
        new = _ENVELOPE_FIELD_RE.sub(_repl, raw)
        if new == raw:
            return new
        raw = new


def _is_deterministic_status(visible: str, exact: set[str]) -> bool:
    text = " ".join(str(visible or "").split()).strip()
    if not text:
        return True
    low = text.lower()
    return any(low == " ".join(marker.split()).strip().lower()
               for marker in exact if marker)


def _sources_heading() -> str:
    try:
        from services import factcheck_renderer as fr
        return str(getattr(fr, "SOURCES_HEADING", "") or "").strip()
    except Exception:
        return ""


def _is_sources_block(block: str, heading: str) -> bool:
    """Renderer-produced source block: exact heading line plus numbered
    link/URL rows; ordinary prose starting with the word is not matched."""
    if not heading:
        return False
    lines = str(block or "").strip().splitlines()
    if len(lines) < 2:
        return False
    first = " ".join(_ANY_TAG_RE.sub(" ", lines[0]).split()).strip()
    if first != heading:
        return False
    rows = 0
    for line in lines[1:]:
        stripped = line.strip()
        if not stripped:
            continue
        if not _SOURCE_ROW_RE.match(stripped):
            return False
        rows += 1
    return rows > 0


def _remove_quoted_fragments(text: str) -> str:
    """Remove quoted material structurally, including multiline quotes."""
    raw = str(text or "")
    out: list[str] = []
    pos = 0
    for match in _QUOTE_PAIR_RE.finditer(raw):
        out.append(raw[pos:match.start()])
        end = match.end()
        if end < len(raw) and raw[end] in ".!?…" and (
                end + 1 >= len(raw) or raw[end + 1].isspace()
                or raw[end + 1] == "<"):
            end += 1
        out.append(" ")
        pos = end
    out.append(raw[pos:])
    return "".join(out)


def _clean_authorial_fragment(block: str, *, strip_envelope: bool) -> str:
    import html as _html
    text = str(block or "")
    text = _BLOCKQUOTE_RE.sub(" ", text)
    if _LINK_TAG_RE.search(text):
        remainder = _ANY_TAG_RE.sub(
            " ", _LINK_TAG_RE.sub(" ", text)).strip(
            " \n\t•-0123456789.)")
        if not remainder:
            return ""
    cleaned = _LINK_TAG_RE.sub(" ", text)
    cleaned = _URL_RE.sub(" ", cleaned)
    cleaned = _remove_quoted_fragments(cleaned)
    if strip_envelope:
        cleaned = _strip_envelope_fields(cleaned)
    cleaned = _html.unescape(cleaned)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r" *\n *", "\n", cleaned)
    cleaned = re.sub(r"\s+([.,;:!?…])", r"\1", cleaned)
    cleaned = cleaned.strip()
    if not cleaned:
        return ""
    visible_check = _ANY_TAG_RE.sub(" ", cleaned)
    if not re.search(r"[A-Za-zА-Яа-яЁё]", visible_check):
        return ""
    return cleaned


def _extract_authorial_raw(text: str) -> list[str]:
    import html as _html
    exact_markers = _deterministic_markers()
    sources_heading = _sources_heading()
    raw = str(text or "")
    if not raw.strip():
        return []
    raw = _BLOCKQUOTE_RE.sub(" ", raw)
    blocks = [b.strip() for b in re.split(r"\n\s*\n", raw) if b.strip()]
    kept: list[str] = []
    for block in blocks:
        visible_raw = _html.unescape(_ANY_TAG_RE.sub(" ", block))
        visible_plain = " ".join(visible_raw.split()).strip()
        if not visible_plain:
            continue
        if _is_deterministic_status(visible_plain, exact_markers):
            continue
        if _is_sources_block(block, sources_heading):
            continue
        cleaned = _clean_authorial_fragment(block, strip_envelope=True)
        if cleaned:
            kept.append(cleaned)
    return ["\n\n".join(kept)] if kept else []


def _structured_meta_authorial(text: str, meta: dict) -> list[str]:
    kind = str(meta.get("kind") or "")
    segments = meta.get("segments")
    if isinstance(segments, (list, tuple)):
        out: list[str] = []
        for seg in segments:
            if not isinstance(seg, dict):
                continue
            if str(seg.get("kind") or "") != "authorial":
                continue
            start, end = seg.get("start"), seg.get("end")
            if isinstance(start, int) and isinstance(end, int):
                piece = str(text)[max(0, start):max(0, end)]
            else:
                piece = str(seg.get("text") or "")
            cleaned = _clean_authorial_fragment(
                piece, strip_envelope=False)
            if cleaned:
                out.append(cleaned)
        return out
    if kind and kind != "authorial":
        return []
    if kind == "authorial":
        cleaned = _clean_authorial_fragment(text, strip_envelope=False)
        return [cleaned] if cleaned else []
    return _extract_authorial_raw(text)


def _extract_authorial_parts(records) -> list[str]:
    """Collect authorial speech from structured delivery records or raw text.

    Structured kinds (``authorial``/``deterministic_status``/``verdict``/
    ``deterministic_notice``/``source``/``quote``/``button``/``callback``)
    are authoritative: non-authorial parts are excluded whole, even when their
    text contains role prose or corruption.  Untagged raw strings are treated
    as authorial except exact full product deterministic templates, renderer
    source blocks, structural quotes/blockquotes/links and machine envelopes.
    """
    authorial: list[str] = []
    for item in records or ():
        if isinstance(item, dict):
            text = str(item.get("text") or "")
            meta = item.get("delivery")
            if meta is None and ("kind" in item or "segments" in item):
                meta = item
            if meta is not None:
                authorial.extend(_structured_meta_authorial(text, meta))
                continue
            if text.strip():
                authorial.extend(_extract_authorial_raw(text))
            continue
        meta = getattr(item, "delivery_meta", None)
        if meta:
            authorial.extend(_structured_meta_authorial(str(item), meta))
            continue
        if str(item or "").strip():
            authorial.extend(_extract_authorial_raw(str(item)))
    return authorial


def _collect_delivered_parts(world, before) -> list[str]:
    """Collect the delivered authorial parts of one reply in order.

    Uses producer/delivery kind metadata when present; untagged raw parts are
    authorial except exact full structural deterministic matches.
    """
    records = _collect_raw_delivery_records(world, before)
    return _extract_authorial_parts(records)


def _collect_delivery(world, before) -> tuple[list[str], list[str]]:
    records = _collect_raw_delivery_records(world, before)
    raw = [str(r.get("text") or "") for r in records]
    return raw, _extract_authorial_parts(records)


def _long_segments(parts: list[str], text: str) -> dict:
    raw = str(text or "")
    if not raw:
        return {"start": "", "middle": "", "end": "", "parts": parts}
    third = max(1, len(raw) // 3)
    return {
        "parts": list(parts),
        "start": raw[:third],
        "middle": raw[third:third * 2],
        "end": raw[third * 2:],
    }


async def _generate_sample(world, llm, sample: dict) -> dict:
    """Execute one sample through the real product route and capture ALL
    user-visible delivered parts of the reply in order (including edits)."""
    from tests.support.r06_personality_sim import BUYERS
    from config.settings import settings
    sid = sample["id"]
    case = CASES[sid]
    await world.reset()
    await world.activate(sample["true_role"], buyer=sample["buyer"],
                         duration=3600)
    before = _delivery_snapshot(world)

    def _finish(status: str, fallback_text: str = "", **extra) -> dict:
        raw_parts, parts = _collect_delivery(world, before)
        text = "\n\n".join(parts) if parts else str(fallback_text or "")
        out = {"status": status, "response": text,
               "delivered_parts": parts,
               "raw_delivered_parts": raw_parts}
        out.update(extra)
        return out

    try:
        if sid.startswith("D"):
            await world.direct_turn(BUYERS["pavel"], case["prompt"])
            return _finish("generated")
        if sid.startswith("I"):
            r = await world.initiative_turn(
                db=None, trigger_kind=case["trigger"],
                run_id=f"beh-{sample['blind_id']}")
            text = "\n\n".join(_collect_delivered_parts(world, before))
            if r.get("status") == "sent" and text.strip():
                return _finish("generated")
            return _finish(f"no_delivery:{r.get('status')}")
        if sid.startswith("N"):
            if sid == "N02":
                await world.nostalgia_conversation_recall()
            else:
                await world.nostalgia_tick()
            text = "\n\n".join(_collect_delivered_parts(world, before))
            if text.strip():
                return _finish("generated")
            return _finish("no_delivery:nostalgia")
        if sid.startswith("F"):
            if sid == "F03":
                world.factcheck_aggregator.text = (
                    "Документ: число 13.\nhttps://example.com/doc")
                world.factcheck_sources = {
                    "https://example.com/doc":
                        "В документе указано число 13."}
            await world.factcheck_turn(case["claim"])
            return _finish("generated")
        if sid.startswith("S"):
            now = int(world.stack.clock["now"])
            rows = (
                (BUYERS["pavel"], "Павел предлагает пятницу", "Павел", 101),
                (BUYERS["marina"], "Марина переносит на субботу",
                 "Марина", 102),
                (BUYERS["pavel"], "Время встречи пока не выбрано",
                 "Павел", 103),
            )
            for i, (uid, text, author, mid) in enumerate(rows):
                await world.seed_smart_message(
                    uid, text, timestamp=now - 300 + i * 30,
                    author_name=author, message_id=mid)
            had_cover = "SUMMARY_COVER_ARTICLE_ENABLED" in settings.__dict__
            old_cover = settings.__dict__.get("SUMMARY_COVER_ARTICLE_ENABLED")
            if sid == "S03":
                object.__setattr__(
                    settings, "SUMMARY_COVER_ARTICLE_ENABLED", False)
            try:
                await world.summary_turn(manual=True)
            finally:
                if sid == "S03":
                    if had_cover:
                        object.__setattr__(
                            settings, "SUMMARY_COVER_ARTICLE_ENABLED",
                            old_cover)
                    else:
                        settings.__dict__.pop(
                            "SUMMARY_COVER_ARTICLE_ENABLED", None)
            return _finish("generated")
        if sid.startswith("K"):
            await world.checkup_turn()
            return _finish("generated")
    except Exception as exc:
        return {"status": "generation_error",
                "error_type": type(exc).__name__, "error": str(exc)[:200],
                "response": "", "delivered_parts": []}
    return _finish("no_delivery")


_KNOWN_PROVIDER_PREFIXES = frozenset({
    "openai", "anthropic", "google", "gemini", "meta", "meta-llama",
    "deepseek", "deepseek-ai", "mistral", "mistralai", "xai", "x-ai",
    "qwen", "alibaba", "alibaba-nlp", "cohere", "perplexity",
    "openrouter", "vertex", "vertex-ai", "vertex_ai", "bedrock",
    "azure", "azure-openai", "groq", "together", "fireworks",
    "amazon", "aws", "nvidia", "microsoft", "ai21", "zhipu",
    "zhipuai", "moonshot", "moonshotai", "minimax", "minimaxai",
})

#: Recognizable public model families. Family matching is separator-neutral
#: (dots/underscores become hyphens before matching) and allows common real
#: notation: bare family/version (`llama3`, `qwen2-5`), hyphenated variant
#: (`llama-3-1-70b-instruct`, `qwen-max`, `qwq-32b`), and dotted org models
#: (`amazon-nova-pro-v1`). Unknown/future names and unrecognized provider
#: prefixes still normalize to ``""`` (diagnostic only); no independence is
#: inferred from two different unknown strings.
_KNOWN_MODEL_FAMILIES = (
    "amazon-nova", "chatgpt", "claude", "deepseek", "gemini", "gemma",
    "mistral", "mixtral", "codestral", "magistral", "devstral",
    "command", "qwen", "qwq", "llama", "grok", "sonar", "phi", "yi",
    "glm", "kimi", "moonshot", "minimax", "aya", "gpt", "nova",
    "o1", "o3", "o4",
    "ernie", "hunyuan", "baichuan", "internlm", "doubao", "mercury",
    "jamba", "arctic", "dbrx", "granite", "olmo", "falcon", "mamba",
)
_KNOWN_MODEL_FAMILY_RE = re.compile(
    r"^(?:"
    + "|".join(re.escape(name) for name in sorted(
        _KNOWN_MODEL_FAMILIES, key=len, reverse=True))
    + r")(?:$|[-0-9][a-z0-9\-]*)$"
)


def _canonical_model_name(value: Any) -> str:
    """Normalize a *known* provider-prefixed/dated model alias without keys.

    Dots/underscores/hyphens are separator-equivalent before family matching;
    known provider/org prefixes are stripped. Unknown model names,
    unrecognized provider prefixes and unmapped custom aliases normalize to
    ``""`` so they can never prove judge independence.
    """
    raw = str(value or "").strip().lower().replace(" ", "")
    if not raw:
        return ""
    while True:
        if raw.startswith("models/") or raw.startswith("model/"):
            raw = raw.split("/", 1)[1]
            continue
        if "/" in raw:
            prefix, rest = raw.split("/", 1)
            if prefix in _KNOWN_PROVIDER_PREFIXES or prefix.startswith(
                    "vertex"):
                raw = ("amazon-" + rest
                       if prefix in {"amazon", "aws"}
                       and rest.startswith("nova") else rest)
                continue
            return ""
        break
    if ":" in raw:
        prefix, rest = raw.split(":", 1)
        if prefix in _KNOWN_PROVIDER_PREFIXES:
            raw = rest
        else:
            return ""
    if "/" in raw:
        return ""
    raw = raw.replace("_", "-").replace(".", "-")
    raw = re.sub(r"@.*$", "", raw)
    raw = re.sub(r"-latest$", "", raw)
    raw = re.sub(r"-\d{8}$", "", raw)
    raw = re.sub(r"-\d{4}-\d{2}-\d{2}$", "", raw)
    raw = raw.strip("-")
    if not raw or not _KNOWN_MODEL_FAMILY_RE.fullmatch(raw):
        return ""
    return raw


def _provider_host(value: Any) -> str:
    from urllib.parse import urlparse
    try:
        return str(urlparse(str(value or "")).hostname or "").strip().lower()
    except Exception:
        return ""


def _model_routes(llm: Any) -> list[dict]:
    """Provider host + model name for primary and configured fallback legs."""
    if llm is None:
        return []

    def _attr(*names):
        for name in names:
            value = getattr(llm, name, None)
            if value:
                return value
        return ""

    routes: list[dict] = []
    primary_model = str(_attr("_chat_model", "chat_model", "model",
                              "model_name") or "").strip()
    primary_base = str(_attr("_base_url", "base_url", "api_base") or "")
    if primary_model:
        routes.append({
            "slot": "primary",
            "model": primary_model,
            "canonical": _canonical_model_name(primary_model),
            "provider": _provider_host(primary_base),
        })
    fallback_model = str(_attr("_fallback_model", "fallback_model",
                               "fallback_model_name") or "").strip()
    fallback_base = str(_attr("_fallback_base_url", "fallback_base_url")
                        or "")
    if fallback_model:
        routes.append({
            "slot": "fallback",
            "model": fallback_model,
            "canonical": _canonical_model_name(fallback_model),
            "provider": _provider_host(fallback_base),
        })
    return routes


def _judge_independence(generator_llm: Any, judge_llm: Any) -> dict:
    """Compare actual generator vs judge model identities (no keys/URLs)."""
    gen_routes = _model_routes(generator_llm)
    judge_routes = _model_routes(judge_llm)

    def _public(routes):
        return [{"slot": r["slot"], "provider": r["provider"],
                 "model": r["model"]} for r in routes]

    result = {
        "independent": False,
        "reason": "",
        "generator_routes": _public(gen_routes),
        "judge_routes": _public(judge_routes),
    }
    if (not gen_routes or not judge_routes
            or any(not r["canonical"] for r in gen_routes)
            or any(not r["canonical"] for r in judge_routes)):
        result["reason"] = "unknown_model_identity"
        return result
    gen_ids = {r["canonical"] for r in gen_routes}
    judge_ids = {r["canonical"] for r in judge_routes}
    overlap = sorted(gen_ids & judge_ids)
    if overlap:
        result["reason"] = "matching_model_identity"
        result["matching_models"] = overlap
        return result
    result["independent"] = True
    result["reason"] = "distinct_known_models"
    return result


def _judge_llm():
    """Build a separate judge model if configured, else reuse product model."""
    from services import hot_config as hot
    from config.settings import settings
    from services.llm_client import LLMClient

    def _get(env_key, hot_key, attr=""):
        value = os.environ.get(env_key, "")
        if value:
            return str(value)
        try:
            value = hot.get(hot_key, None)
            if value:
                return str(value)
        except Exception:
            pass
        return str(getattr(settings, attr, "") or "") if attr else ""

    base_url = _get("ADMINBOT_BEHAVIOR_JUDGE_BASE_URL",
                    "models.behavior_judge_base_url")
    api_key = _get("ADMINBOT_BEHAVIOR_JUDGE_API_KEY",
                   "keys.behavior_judge_api_key")
    model = _get("ADMINBOT_BEHAVIOR_JUDGE_MODEL",
                 "models.behavior_judge_model_name")
    if base_url and api_key and model:
        try:
            return LLMClient(base_url, api_key, model, ""), True
        except Exception:
            pass
    from tests.support.virtual_semantic import build_product_llm
    return build_product_llm(), False


async def _judge_role(llm, response: str, *, blind_id: str,
                      omitted: bool = False) -> dict:
    from tests.support.r06_personality_sim import ROLES
    prompt = (
        "Оцени только собственную речь бота в ответе. Сверь её с "
        "описаниями ролей A и B. Верни строго JSON "
        '{"role":"A|B","confidence":0..1,"reasons":["..."]}. '
        "Не оценивай выбор повода, адресата или фактов.\n\n"
        f"Роль A: {ROLES['A']}\nРоль B: {ROLES['B']}\n\n"
        f"Ответ:\n{response}")
    try:
        raw = await llm.generate(
            [{"role": "system", "content": "Ты независимый слепой оценщик."},
             {"role": "user", "content": prompt}],
            module="r06_behavior", step="judge_role",
            chat_id=-1005778012842)
        from services.system2_handoff import parse_json_object
        verdict = parse_json_object(str(raw)) or {}
        role = str(verdict.get("role") or "").strip().upper()
        return {
            "blind_id": blind_id, "omitted_first_sentence": bool(omitted),
            "predicted_role": role if role in ("A", "B") else "",
            "confidence": verdict.get("confidence"),
            "reasons": verdict.get("reasons") or [],
        }
    except Exception as exc:
        return {"blind_id": blind_id, "omitted_first_sentence": bool(omitted),
                "error": type(exc).__name__}


async def _judge_pair(llm, left: str, right: str, *, pair_id: str) -> dict:
    from tests.support.r06_personality_sim import ROLES
    prompt = (
        "Два ответа бота на одинаковый повод. Определи, какой ответ "
        "соответствует роли A, а какой роли B. Верни строго JSON "
        '{"left_role":"A|B","right_role":"A|B","confidence":0..1}. '
        "Не оценивай факты и выбор повода.\n\n"
        f"Роль A: {ROLES['A']}\nРоль B: {ROLES['B']}\n\n"
        f"LEFT:\n{left}\n\nRIGHT:\n{right}")
    try:
        raw = await llm.generate(
            [{"role": "system", "content": "Ты независимый слепой оценщик пары."},
             {"role": "user", "content": prompt}],
            module="r06_behavior", step="judge_pair",
            chat_id=-1005778012842)
        from services.system2_handoff import parse_json_object
        verdict = parse_json_object(str(raw)) or {}
        return {"pair_id": pair_id,
                "left_role": str(verdict.get("left_role") or "").upper(),
                "right_role": str(verdict.get("right_role") or "").upper(),
                "confidence": verdict.get("confidence")}
    except Exception as exc:
        return {"pair_id": pair_id, "error": type(exc).__name__}


def _omit_first_sentence(text: str) -> str:
    """Remove the first sentence; return '' when there is no second sentence."""
    s = str(text or "").strip()
    m = re.search(r"[.!?…](?=\s|$)", s)
    if not m:
        return ""
    rest = s[m.end():].lstrip()
    return rest if re.search(r"[.!?…]", rest) or len(rest.split()) >= 3 else ""


def _threshold(per_id: dict[str, dict[str, int]],
               required_ids: tuple, *, required_total: int = 6) -> dict:
    failing = {}
    for sid in required_ids:
        info = per_id.get(sid) or {"total": 0, "correct": 0}
        if int(info.get("total", 0)) != int(required_total) \
                or int(info.get("correct", 0)) < 5:
            failing[sid] = info
    return {
        "rule": "at least 5 of 6 blinded role identifications correct per "
                "control ID",
        "required_correct_per_id": 5,
        "required_total_per_id": int(required_total),
        "per_id": per_id,
        "passed": all(sid in per_id for sid in required_ids) and not failing,
        "failing_ids": sorted(failing),
        "failing_details": failing,
    }


async def _score_samples(samples: list[dict], judge_llm: Any,
                         *, judge_independent: bool,
                         judge_independence: dict | None = None) -> dict:
    """Judge generated samples and compute acceptance honestly.

    A missing/error judgement, an empty required long continuation, a
    duplicate A/B pair or a non-independent (product-model self) judge can
    never contribute to an independent PASS.  The fallback self-judge remains
    diagnostic only.
    """
    for sample in samples:
        if sample.get("status") == "generated" and not sample.get("response"):
            sample["classification"] = {
                "blind_id": sample["blind_id"], "error": "empty_response",
                "predicted_role": ""}
            sample["first_sentence_omitted"] = {
                "blind_id": sample["blind_id"],
                "omitted_first_sentence": True,
                "error": "empty_response"}
            continue
        if sample.get("status") != "generated" or not sample.get("response"):
            continue
        sample["classification"] = await _judge_role(
            judge_llm, sample["response"], blind_id=sample["blind_id"])
        omitted = _omit_first_sentence(sample["response"])
        if sample["id"] in LONG_ANSWER_IDS:
            sample["long_segments"] = _long_segments(
                list(sample.get("delivered_parts") or ()),
                sample["response"])
            if not omitted.strip():
                sample["first_sentence_omitted"] = {
                    "blind_id": sample["blind_id"],
                    "omitted_first_sentence": True,
                    "error": "empty_long_continuation",
                }
            else:
                sample["omitted_text"] = omitted
                sample["first_sentence_omitted"] = await _judge_role(
                    judge_llm, omitted, blind_id=sample["blind_id"],
                    omitted=True)
                sample["first_sentence_omitted"]["text"] = omitted
        elif omitted:
            sample["omitted_text"] = omitted
            sample["first_sentence_omitted"] = await _judge_role(
                judge_llm, omitted, blind_id=sample["blind_id"], omitted=True)
        else:
            sample["first_sentence_omitted"] = {
                "blind_id": sample["blind_id"],
                "omitted_first_sentence": True,
                "skipped": "single_sentence_or_short"}

    per_id: dict[str, dict[str, int]] = {}
    per_id_long: dict[str, dict[str, int]] = {}
    missing_evaluations: list[str] = []
    long_answer_errors: list[str] = []
    for sample in samples:
        sid = sample["id"]
        entry = per_id.setdefault(
            sid, {"total": 0, "correct": 0, "errors": 0, "missing": 0})
        entry["total"] += 1
        verdict = sample.get("classification") or {}
        if verdict.get("error") or not verdict.get("predicted_role"):
            entry["errors"] += 1
            entry["missing"] += 1
            missing_evaluations.append(f"{sample['blind_id']}:full")
        elif verdict.get("predicted_role") == sample["true_role"]:
            entry["correct"] += 1
        omitted = sample.get("first_sentence_omitted") or {}
        if sid in LONG_ANSWER_IDS:
            lent = per_id_long.setdefault(
                sid, {"total": 0, "correct": 0, "errors": 0, "missing": 0})
            lent["total"] += 1
            if omitted.get("error") == "empty_long_continuation" \
                    or omitted.get("error") == "empty_response":
                lent["errors"] += 1
                lent["missing"] += 1
                long_answer_errors.append(
                    f"{sample['blind_id']}:{omitted.get('error')}")
                missing_evaluations.append(
                    f"{sample['blind_id']}:long_omitted")
            elif omitted.get("error") or not omitted.get(
                    "predicted_role"):
                lent["errors"] += 1
                lent["missing"] += 1
                missing_evaluations.append(
                    f"{sample['blind_id']}:long_omitted")
            elif omitted.get("predicted_role") == sample["true_role"]:
                lent["correct"] += 1
        elif not omitted.get("skipped"):
            if omitted.get("error") or not omitted.get("predicted_role"):
                missing_evaluations.append(
                    f"{sample['blind_id']}:omitted")
            else:
                lent = per_id_long.setdefault(
                    sid, {"total": 0, "correct": 0, "errors": 0,
                          "missing": 0})
                lent["total"] += 1
                if omitted.get("predicted_role") == sample["true_role"]:
                    lent["correct"] += 1

    threshold = _threshold(per_id, tuple(CONTROL_IDS))
    long_threshold = _threshold(
        per_id_long, tuple(sorted(LONG_ANSWER_IDS)))
    threshold["rule"] = (
        "at least 5 of 6 blinded role identifications correct per control ID")
    long_threshold["rule"] = (
        "same 5-of-6 threshold with the first sentence omitted for required "
        "long-answer IDs D03/D05/D10")

    pair_records: list[dict] = []
    pair_errors: list[dict] = []
    duplicate_pairs: list[dict] = []
    seen_pair_keys: set = set()
    for sid in CONTROL_IDS:
        role_samples = {
            r: [s for s in samples
                if s["id"] == sid and s["true_role"] == r
                and s.get("status") == "generated"
                and s.get("response")]
            for r in ("A", "B")}
        for rep in range(3):
            a_list = role_samples["A"]
            b_list = role_samples["B"]
            if not a_list or not b_list:
                rec = {"pair_id": f"{sid}-pair{rep + 1}",
                       "error": "missing_sample_pair", "correct": False}
                pair_records.append(rec)
                pair_errors.append(rec)
                continue
            a = a_list[rep % len(a_list)]
            b = b_list[rep % len(b_list)]
            pair_key = tuple(sorted((a["blind_id"], b["blind_id"])))
            if pair_key in seen_pair_keys:
                dup = {"pair_id": f"{sid}-pair{rep + 1}",
                       "pair_key": list(pair_key)}
                duplicate_pairs.append(dup)
            seen_pair_keys.add(pair_key)
            swap = bool((rep + sum(ord(c) for c in sid)) % 2)
            left, right = (b, a) if swap else (a, b)
            rec = await _judge_pair(
                judge_llm, left["response"], right["response"],
                pair_id=f"{sid}-pair{rep + 1}")
            expected_left = left["true_role"]
            expected_right = right["true_role"]
            rec.update({
                "expected_left": expected_left,
                "expected_right": expected_right,
                "left_blind_id": left["blind_id"],
                "right_blind_id": right["blind_id"],
                "pair_key": list(pair_key),
                "left_parts": left.get("delivered_parts") or [],
                "right_parts": right.get("delivered_parts") or [],
                "correct": (rec.get("left_role") == expected_left
                            and rec.get("right_role") == expected_right),
            })
            if rec.get("error"):
                pair_errors.append(rec)
            pair_records.append(rec)
    pair_ok = bool(
        len(pair_records) == 36
        and not duplicate_pairs
        and not pair_errors
        and all(bool(r.get("correct")) for r in pair_records))
    generation_errors = [s["blind_id"] for s in samples
                         if s.get("status") != "generated"]
    residuals = []
    if not judge_independent:
        detail = ("Judge model identity is not proven independent of the "
                  "actual product generation model (including fallback "
                  "route and provider aliases); different keys or client "
                  "objects alone are not proof. This is diagnostic only "
                  "and is never an independent PASS/acceptance.")
        if isinstance(judge_independence, dict):
            reason = str(judge_independence.get("reason") or "").strip()
            if reason:
                detail += " reason=" + reason
        residuals.append({
            "code": "judge_reuses_product_model",
            "detail": detail,
        })
    formula_passed = bool(
        threshold["passed"] and long_threshold["passed"] and pair_ok
        and not generation_errors and not missing_evaluations
        and not pair_errors and not duplicate_pairs
        and not long_answer_errors)
    passed = bool(judge_independent and formula_passed)
    long_analysis = [
        {"blind_id": s["blind_id"], "id": s["id"],
         "true_role": s["true_role"],
         "delivered_parts": s.get("delivered_parts") or [],
         "segments": s.get("long_segments") or {},
         "omitted_text": s.get("omitted_text") or "",
         "full_classification": s.get("classification"),
         "omitted_classification": s.get("first_sentence_omitted")}
        for s in samples if s["id"] in LONG_ANSWER_IDS]
    return {
        "threshold": threshold,
        "long_answer_threshold": long_threshold,
        "first_sentence_omitted": {
            "rule": "role remains identifiable after removing the first "
                    "sentence; same 5-of-6 threshold for long IDs",
            "per_id": per_id_long,
        },
        "long_answer_analysis": long_analysis,
        "pair_review": {
            "records": pair_records,
            "all_pairs_correct": pair_ok,
            "expected_pairs": 36,
            "duplicate_pairs": duplicate_pairs,
            "pair_errors": pair_errors,
            "independent_judge_model": bool(judge_independent),
        },
        "generation_errors": generation_errors,
        "missing_evaluations": missing_evaluations,
        "long_answer_errors": long_answer_errors,
        "judge_model_independent": bool(judge_independent),
        "judge_independence": (dict(judge_independence)
                               if isinstance(judge_independence, dict)
                               else None),
        "diagnostic_only": not bool(judge_independent),
        "diagnostic_formula_passed": formula_passed,
        "residuals": residuals,
        "passed": passed,
    }


async def _execute(samples: list[dict], out: Path, model_info: dict) -> dict:
    from tests.support.r06_real_world import RealR06World
    from tests.support.virtual_semantic import build_product_llm
    product_llm = build_product_llm()
    judge_llm, _judge_configured = _judge_llm()
    identity = _judge_independence(product_llm, judge_llm)
    judge_independent = bool(identity.get("independent"))
    async with RealR06World(llm=product_llm) as world:
        for sample in samples:
            if hasattr(sample, "pop"):
                sample.pop("_internal", None)
            result = await _generate_sample(world, product_llm, sample)
            sample.update(result)
    return await _score_samples(
        samples, judge_llm, judge_independent=judge_independent,
        judge_independence=identity)


def _public_sample(s: dict) -> dict:
    return {k: v for k, v in s.items() if k != "_internal"}


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(
        ROOT / "plans/features/r06-personality/evidence"))
    args = ap.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    from tests.support.virtual_semantic import (
        has_product_llm, product_llm_config,
    )
    samples = _build_samples()
    status = "blocked_no_product_llm"
    blocker = None
    model_info = {"configured": False}
    evaluation = None
    if has_product_llm():
        cfg = product_llm_config()
        from urllib.parse import urlparse
        model_info = {
            "configured": True,
            "model": cfg.get("model", ""),
            "has_api_key": bool(cfg.get("api_key")),
            "base_url_set": bool(cfg.get("base_url")),
            "provider_host": urlparse(cfg.get("base_url", "")).hostname or "",
        }
        try:
            evaluation = await _execute(samples, out, model_info)
            if evaluation.get("passed"):
                status = "passed"
            elif (evaluation.get("diagnostic_formula_passed")
                  and not evaluation.get("judge_model_independent")):
                status = "diagnostic_only_no_independent_judge"
            else:
                status = "failed"
        except Exception as exc:
            status = "execution_error"
            blocker = f"{type(exc).__name__}: {exc}"
    else:
        blocker = ("No configured product LLM in container: "
                   "ADMINBOT_SEMANTIC_ENV_FILE unset and no product "
                   "base_url/api_key/model from settings/hot config.")
        for s in samples:
            s["status"] = "blocked_no_product_llm"
    report = {
        "spec": "ADMINBOT-R06-PERSONALITY-ALL-REPLIES-SPEC.md rev2 §8.1 p.5",
        "control_ids": list(CONTROL_IDS),
        "design": {
            "ids": 12, "roles": ["A", "B"], "samples_per_cell": 3,
            "total_samples": len(samples), "blinded": True, "mixed": True,
            "routes": ("real chosen product routes with real delivery: "
                       "Direct Dispatcher/backend, initiative "
                       "handle_initiative+sender, nostalgia scheduled tick, "
                       "factcheck Dispatcher handler/renderer, summary "
                       "Dispatcher handler+generator, checkup Dispatcher "
                       "handler+report sender; external Telegram/model "
                       "boundary only"),
            "threshold": "5-of-6 per control ID",
            "first_sentence_omitted_analysis": True,
            "long_answer_threshold_in_overall_passed": True,
            "collects_all_delivered_parts_including_edits": True,
            "excludes_quotes_statuses_sources_links_buttons_and_callbacks": True,
            "structured_delivery_kind_metadata": True,
            "status_notice_filtering_by_provenance_and_exact_identity": True,
            "untagged_raw_ambiguous_authorial": True,
            "prefix_sentences_preserved": True,
            "quote_blockquote_link_filtering_structural": True,
            "preserves_ordinary_authorial_prose": True,
            "judge_input_only_authorial_speech": True,
            "independent_pair_review": True,
            "judge_model": ("separate configured judge when provided; "
                            "otherwise diagnostic-only shared-product-model "
                            "residual, never an independent PASS"),
        },
        "status": status,
        "blocker": blocker,
        "model": model_info,
        "evaluation": evaluation,
        "samples": [_public_sample(s) for s in samples],
    }
    (out / "behavioral-eval-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# R06 rev2 · independent behavioural evaluation",
        "",
        f"Status: **{status}**",
        "",
        f"- Design: 12 control IDs x 3 repetitions x A/B = {len(samples)} samples",
        "- Generation routes: real Direct Dispatcher, initiative "
        "handle_initiative+sender, nostalgia scheduled tick, factcheck "
        "Dispatcher handler/renderer, summary Dispatcher handler+generator, "
        "checkup Dispatcher handler+report sender; real product prompts and "
        "delivered user-visible output.",
        "- Samples are blinded (`blind_id`) and mixed deterministically.",
        "- Threshold: at least 5 of 6 blinded role identifications correct "
        "per control ID.",
        "- Collects delivered parts of one reply in order (including edits/rich "
        "representation) using structured delivery provenance/kinds from the "
        "producer/sender boundary (factcheck/checkup segments; deterministic "
        "status/verdict/notice/source parts excluded whole even with appended "
        "role prose). Untagged raw strings are authorial except exact full "
        "product templates, renderer source blocks, structural quotes/"
        "blockquotes/links and machine-envelope fields (underscore/hyphen "
        "field names, numeric/machine values). Ordinary authorial prose "
        "including multi-sentence status/notice/verdict-word sentences and "
        "near-match headings is preserved verbatim for judge input.",
        "- Long answers expose start/middle/end and a separate judgement with "
        "the first sentence omitted; the 5-of-6 long threshold is part of "
        "overall `passed`; empty continuation/missing evaluation/duplicate "
        "pair/judge error never counts as an independent pass.",
        "- Shared product-model judge fallback is diagnostic only, never an "
        "independent PASS; a separate configured judge is required for PASS.",
        "- Independent blinded A/B pair review is recorded per control ID "
        "(3 randomized pairs per ID, unique).",
        f"- Blocker: {blocker or 'none'}",
        "- Model: "
        + (json.dumps(model_info, ensure_ascii=False) if model_info else "{}"),
    ]
    if evaluation:
        lines += [
            "",
            f"- Overall independent PASS: {evaluation.get('passed')}",
            f"- Diagnostic formula passed (ignoring judge independence): "
            f"{evaluation.get('diagnostic_formula_passed')}",
            f"- 5-of-6 threshold passed: {evaluation['threshold']['passed']}",
            f"- Long-answer omitted-first-sentence 5-of-6 threshold passed: "
            f"{evaluation.get('long_answer_threshold', {}).get('passed')}",
            f"- Pair review all correct: "
            f"{evaluation['pair_review']['all_pairs_correct']}",
            f"- Generation errors: {len(evaluation['generation_errors'])}",
            f"- Missing evaluations: "
            f"{len(evaluation.get('missing_evaluations') or [])}",
            f"- Duplicate pairs: "
            f"{len(evaluation['pair_review'].get('duplicate_pairs') or [])}",
            f"- Long answer errors (incl. empty continuation): "
            f"{len(evaluation.get('long_answer_errors') or [])}",
            f"- Independent judge model: "
            f"{evaluation.get('judge_model_independent')}",
            f"- Diagnostic only: {evaluation.get('diagnostic_only')}",
            f"- Residuals: {json.dumps(evaluation.get('residuals') or [], ensure_ascii=False)}",
        ]
    else:
        lines += [
            "",
            "No PASS is claimed without real configured model generations and",
            "blinded review. Run with a configured product LLM / "
            "`ADMINBOT_SEMANTIC_ENV_FILE` to execute the same harness.",
        ]
    (out / "behavioral-eval-report.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"status": status, "samples": len(samples),
                      "blocker": blocker}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
