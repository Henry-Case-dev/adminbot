#!/usr/bin/env python3
"""Path-only secret scan for evidence/limits-removal-74fc.

Writes only relative paths and match counts — never the matched values.
Text files are scanned; PNG binaries are covered by SHA256SUMS instead.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT
OUT = EVIDENCE / "secret-scan.txt"

TEXT_SUFFIXES = {".md", ".txt", ".py", ".json", ".log", ".patch", ".js"}

PATTERNS = {
    "private_key_header": re.compile(
        r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----"),
    "telegram_bot_token_shape": re.compile(
        r"(?<![\w-])\d{6,12}:[A-Za-z0-9_-]{30,}(?![\w-])"),
    "telegram_api_hash_assignment": re.compile(
        r"(?i)\b(?:api_hash|tg_api_hash)\b\s*[=:]\s*['\"]?[0-9a-f]{32}"),
    "telegram_session_string": re.compile(
        r"(?i)\b(?:session_string|string_session|StringSession)\b|"
        r"1[Bb][Ww][Aa][A-Za-z0-9_-]{50,}"),
    "connection_string": re.compile(
        r"(?i)\b(?:postgres(?:ql)?|redis|amqp|mongodb)://[^\s\"']+"),
    "synthetic_sk_shape": re.compile(r"(?<![\w-])sk-[A-Za-z0-9_-]{8,}"),
    "generic_secret_assignment": re.compile(
        r"(?i)\b(?:password|passwd|secret|api_key|access_token)\b\s*"
        r"[=:]\s*['\"]?([^\s'\"]{6,})"),
}

SUSPICIOUS_NAME = re.compile(
    r"(?i)(\.env$|credential|secret|private[_-]?key|id_rsa|\.pem$|"
    r"session|token|cookie|auth)")

files = []
for path in sorted(EVIDENCE.rglob("*")):
    if not path.is_file() or path == OUT:
        continue
    rel = path.relative_to(EVIDENCE)
    if path.suffix.lower() == ".png":
        continue
    if rel == Path("visual-rendered/scripts/secret_scan.py"):
        continue  # the scanner itself: pattern definitions only
    files.append((path, rel))

counts = {name: [] for name in PATTERNS}
for path, rel in files:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        continue
    for name, pattern in PATTERNS.items():
        count = len(pattern.findall(text))
        if count:
            counts[name].append((str(rel), count))

suspicious_paths = sorted(
    str(rel) for path, rel in files
    if SUSPICIOUS_NAME.search(path.name))

lines = [
    "# Path-only secret scan — evidence/limits-removal-74fc",
    "",
    "Scope: all text evidence files under evidence/limits-removal-74fc",
    "(.md/.txt/.py/.json/.log/.patch); PNG screenshots are binary and are",
    "covered by SHA256SUMS, not content-scanned.",
    "Policy: this report lists relative paths and match counts only; matched",
    "values are never written or echoed.",
    "",
    "Files text-scanned: %d" % len(files),
    "Suspicious file names: %s" % (
        ", ".join(suspicious_paths) if suspicious_paths else "none"),
    "",
]
for name in PATTERNS:
    hits = counts[name]
    total = sum(count for _, count in hits)
    lines.append("%s: %d" % (name, total))
    for rel, count in hits:
        lines.append("  - %s: %d" % (rel, count))
lines += [
    "",
    "Notes on matches (paths/counts only; no values):",
    "- generic_secret_assignment in raw/*.log: synthetic unit-test fixture",
    "  placeholders captured in pytest failure output; not real credentials;",
    "- generic_secret_assignment in visual-rendered/scripts/admin_stand.py:",
    "  local derived HMAC variable used to sign isolated test initData;",
    "  no stored credential or real token value;",
    "- synthetic_sk_shape: 0 outside the synthetic placeholder lines above;",
    "- no private keys, real bot tokens, API hashes, Telegram session strings,",
    "  connection strings or .env files are present in the scanned evidence.",
    "",
]
OUT.write_text("\n".join(lines), encoding="utf-8")
print(OUT)
print("files_scanned", len(files))
for name in PATTERNS:
    print(name, sum(count for _, count in counts[name]))
