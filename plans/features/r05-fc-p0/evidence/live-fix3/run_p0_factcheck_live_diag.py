#!/usr/bin/env python3
"""Evidence-only diagnostic wrapper around the hardened P0 runner.

Captures SAFE structured stage JSON/text for public synthetic runner scenarios:
- selected input structured blocks (claims/verdict/defects) and parsed JSON
  outputs of assessment/verdict/validator/Writer-verification stages;
- Writer/repair prose answers and repair defect metadata.

No hidden reasoning, credentials, tokens or private data: reasoning tags are
stripped, reasoning-like keys dropped, long fields bounded, secret-like
patterns redacted. Output goes to per-case `diagnostics_<case>.jsonl` under
the runner output directory. Product path and runner mechanics are unchanged.
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import run_p0_factcheck_live as runner

_JSON_STEPS = {
    "semantic_assess_evidence", "temporal_verdict", "temporal_validator",
    "temporal_fallback", "semantic_verify_writer",
}
_PROSE_STEPS = {"temporal_verbalize", "temporal_verbalize_repair"}
_INPUT_BLOCKS = (
    "verified_claims", "assessments", "number_mentions", "uncertainty",
    "answer_text", "claim", "temporal_context", "claim_parts",
    "verdict_draft", "claim_coverage", "claim_passage_assessments",
    "previous_defects", "claims", "context",
)
_KEY_LIMITS = {
    "support": 700, "support_full": 700, "quote": 700, "snippet": 700,
    "rationale": 2500, "summary": 2500, "text": 6000,
}
_GLOBAL_LIMIT = 4000
_SECRET_PATTERNS = (
    (re.compile(r"sk-[A-Za-z0-9_\-]{8,}"), "[REDACTED]"),
    (re.compile(r"Bearer\s+[A-Za-z0-9._\-]{8,}", re.I), "Bearer [REDACTED]"),
    (re.compile(r"(?i)(api[_-]?key|token|password)\s*[:=]\s*\S+"),
     r"\1=[REDACTED]"),
)
_ORIG_RUN_CASE = runner._run_case
_ORIG_CALL = runner.RecordingLLM._call
_DIAG_PATH: Path | None = None


def _strip_reasoning(text: str) -> str:
    value = str(text or "")
    for pat in (r"<think>.*?</think>", r"<reasoning>.*?</reasoning>"):
        value = re.sub(pat, "", value, flags=re.IGNORECASE | re.DOTALL)
    value = re.sub(r"<think>.*", "", value, flags=re.I | re.S)
    return value


def _scrub_string(value: str, *, limit: int = _GLOBAL_LIMIT) -> str:
    text = _strip_reasoning(value)
    for pat, repl in _SECRET_PATTERNS:
        text = pat.sub(repl, text)
    if len(text) > limit:
        text = text[:limit] + f"…[truncated:{len(text)}]"
    return text


def _sanitize(obj, *, key: str = ""):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            ks = str(k)
            kl = ks.lower()
            if any(x in kl for x in (
                    "reasoning", "thought", "chain_of_thought", "cot_")):
                continue
            out[ks] = _sanitize(v, key=ks)
        return out
    if isinstance(obj, list):
        return [_sanitize(x, key=key) for x in obj[:200]]
    if isinstance(obj, str):
        return _scrub_string(obj, limit=_KEY_LIMITS.get(key, _GLOBAL_LIMIT))
    return obj


def _try_json(text: str):
    raw = _strip_reasoning(text).strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I | re.S)
    for cand in (raw, html.unescape(raw)):
        try:
            parsed = json.loads(cand)
            if isinstance(parsed, (dict, list)):
                return parsed
        except Exception:
            pass
    start = raw.find("{")
    end = raw.rfind("}")
    if 0 <= start < end:
        try:
            parsed = json.loads(raw[start:end + 1])
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return None


def _extract_blocks(text: str) -> dict:
    blocks: dict = {}
    for name in _INPUT_BLOCKS:
        m = re.search(rf"<{name}>(.*?)</{name}>", text, re.DOTALL)
        if not m:
            continue
        raw = m.group(1).strip()
        parsed = _try_json(raw)
        limit = 8000 if name in ("answer_text", "claim", "temporal_context") else 2000
        blocks[name] = parsed if parsed is not None else _scrub_string(raw, limit=limit)
    marker = "ВЕРДИКТ (JSON):"
    idx = text.find(marker)
    if idx >= 0:
        payload = _try_json(text[idx + len(marker):])
        if payload is not None:
            blocks["verdict_payload"] = payload
    return blocks


def _extract_text(raw) -> str:
    if hasattr(raw, "content"):
        return str(getattr(raw, "content", "") or "")
    if isinstance(raw, dict):
        return str(raw.get("content") or raw.get("text") or "")
    return str(raw or "")


async def _diag_call(self, method: str, args: tuple, kwargs: dict):
    raw = await _ORIG_CALL(self, method, args, kwargs)
    path = _DIAG_PATH
    step = str(kwargs.get("step") or "")
    if path is None or step not in (_JSON_STEPS | _PROSE_STEPS):
        return raw
    try:
        messages = args[0] if args else kwargs.get("messages")
        user_text = ""
        if isinstance(messages, (list, tuple)):
            for item in messages:
                if isinstance(item, dict) and item.get("role") == "user":
                    user_text = str(item.get("content") or "")
        output_text = _extract_text(raw)
        rec = {
            "ts_utc": datetime.now(timezone.utc).isoformat(),
            "step": step,
            "method": method,
            "correlation_id": kwargs.get("correlation_id"),
            "chat_id": kwargs.get("chat_id"),
        }
        input_blocks = _extract_blocks(user_text) if user_text else {}
        if input_blocks:
            rec["input"] = _sanitize(input_blocks)
        if step in _JSON_STEPS:
            parsed = _try_json(output_text)
            if parsed is not None:
                rec["output_json"] = _sanitize(parsed)
            else:
                rec["output_parse_error"] = True
                rec["output_text"] = _scrub_string(output_text, limit=2500)
        else:
            rec["output_text"] = _scrub_string(output_text, limit=6000)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass
    return raw


async def _diag_run_case(case, args, *rest, **kwargs):
    global _DIAG_PATH
    case_id = str(case.get("id") or "case")
    out_root = Path(getattr(args, "out", ".")).expanduser().resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    _DIAG_PATH = out_root / f"diagnostics_{case_id}.jsonl"
    try:
        return await _ORIG_RUN_CASE(case, args, *rest, **kwargs)
    finally:
        _DIAG_PATH = None


def main(argv: list[str] | None = None) -> int:
    runner.RecordingLLM._call = _diag_call
    runner._run_case = _diag_run_case
    return int(runner.main(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    raise SystemExit(main())
