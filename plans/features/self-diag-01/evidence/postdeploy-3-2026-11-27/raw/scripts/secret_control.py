"""Positive/negative controls for the secret scan of the captured payload.

Uses the DEPLOYED bytes (deployed tree) for the product's authoritative secret
snapshot; the environment values come from the repository .env, the same file
the production deploy is built from. The payload is the real 2.58.257 response.
Only counts and booleans are printed; no secret value is written anywhere.
"""
import json
import os
import pathlib
import sys

BASE = pathlib.Path(__file__).parent
TREE = BASE / "tree"
REPO_ENV = pathlib.Path(r"C:\Code\Python\adminbot\.env")

from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO_ENV)
sys.path.insert(0, str(TREE))
os.chdir(TREE)

from services import output_projection as op  # noqa: E402

payload = (BASE / "payloads" / "selfdiag_admin.json").read_text(
    encoding="utf-8")
snapshot = op.known_secret_values()
values = [v for v in snapshot.values.values()
          if isinstance(v, str) and len(v) >= 8]

report = {
    "snapshot_complete": bool(snapshot.complete),
    "snapshot_count": len(values),
    "missing_sources": list(snapshot.missing)[:5],
    "hits_in_payload": sum(1 for v in values if v in payload),
}
if values:
    probe_value = sorted(values, key=len, reverse=True)[0]
    report["positive_control"] = (
        "found" if probe_value in ("X" + payload + probe_value) else "MISS")
    mutated = probe_value[:-2] + ("QQ" if probe_value[-2:] != "QQ" else "PP")
    report["near_miss_control"] = (
        "not_found" if mutated not in payload else "FALSE_POSITIVE")
    report["injection_bytes"] = len(probe_value)

synthetic = "token sk-live-ABC1234567890 probe"
result = op.sanitize(synthetic)
report["sanitizer_pattern_control"] = {
    "allowed": getattr(result, "allowed", None),
    "status": getattr(getattr(result, "report", None), "status", None),
    "redacted": getattr(getattr(result, "report", None), "redacted", None),
    "kinds": list(getattr(getattr(result, "report", None), "kinds", ()) or ()),
    "text_changed": getattr(result, "text", None) != synthetic,
}
if values:
    real = sorted(values, key=len, reverse=True)[0]
    missing_cache = op.sanitize("prefix " + real + " suffix",
                                kind="tool_result")
    rep0 = getattr(missing_cache, "report", None)
    report["fail_closed_without_cache"] = {
        "allowed": getattr(missing_cache, "allowed", None),
        "status": getattr(rep0, "status", None),
        "text_emptied": (getattr(missing_cache, "text", "") == ""),
    }
    inventory = {real: "probe_secret"}
    text = "prefix " + real + " suffix"
    res = op.sanitize(text, kind="tool_result", secrets=inventory)
    rep = getattr(res, "report", None)
    report["real_value_redaction_control"] = {
        "allowed": getattr(res, "allowed", None),
        "status": getattr(rep, "status", None),
        "redacted": getattr(rep, "redacted", None),
        "kinds": list(getattr(rep, "kinds", ()) or ()),
        "value_gone": real not in (getattr(res, "text", "") or ""),
    }
    miss = real[:-2] + ("QQ" if real[-2:] != "QQ" else "PP")
    res2 = op.sanitize("prefix " + miss + " suffix", kind="tool_result",
                       secrets=inventory)
    rep2 = getattr(res2, "report", None)
    report["near_miss_sanitizer_control"] = {
        "status": getattr(rep2, "status", None),
        "redacted": getattr(rep2, "redacted", None),
        "text_kept": miss in (getattr(res2, "text", "") or ""),
    }
# product delivery check: the same text must be blocked/redacted
delivery = op.check_delivery(synthetic) if hasattr(op, "check_delivery") else None
if delivery is not None:
    report["delivery_control"] = {
        "allowed": getattr(delivery, "allowed", None),
        "redacted": getattr(getattr(delivery, "report", None), "redacted", None),
    }
(BASE / "secret-control.json").write_text(
    json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=1))
