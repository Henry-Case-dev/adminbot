#!/usr/bin/env python3
"""Names/counts-only secret scan. Never prints a matched value."""
import re
import sys
from pathlib import Path

ROOTS = [
    Path("/tmp/vsem-exec-030696f/candidate/scripts"),
    Path("/tmp/vsem-exec-030696f/candidate/tests"),
    Path("/tmp/vsem-exec-030696f/candidate/tools/virtual_sim_viewer"),
    Path("/tmp/vsem-exec-030696f/candidate/evidence/virtual-stand-030696fc8"),
    Path("/tmp/vsem-exec-030696f/evidence"),
    Path("/tmp/vsem-exec-030696f/logs"),
]
VALUE_PATTERNS = {
    "openai_sk": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    "telegram_bot_token": re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}"),
    "bearer_value": re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{12,}"),
    "postgres_dsn_password": re.compile(
        r"postgres(?:ql)?://[^\s/@:]+:[^\s/@]+@"),
    "private_key_block": re.compile(
        r"BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY"),
    "google_api_key": re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
    "aws_access_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
}
NAME_PATTERN = re.compile(
    r"(?im)^\s*(?:export\s+)?[A-Z0-9_]*(?:API_KEY|TOKEN|PASSWORD|PASSWD|"
    r"SECRET|COOKIE|DSN)[A-Z0-9_]*\s*=")

scanned = 0
skipped = 0
value_hits: dict[str, list[tuple[str, int]]] = {
    name: [] for name in VALUE_PATTERNS}
name_hits: list[tuple[str, int]] = []
env_files: list[str] = []
for root in ROOTS:
    if not root.exists():
        continue
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.name == ".env" or path.name.startswith(".env."):
            env_files.append(str(path))
            continue
        try:
            size = path.stat().st_size
        except OSError:
            skipped += 1
            continue
        if size > 2_000_000:
            skipped += 1
            continue
        try:
            raw = path.read_bytes()
        except OSError:
            skipped += 1
            continue
        if b"\x00" in raw[:4096]:
            skipped += 1
            continue
        text = raw.decode("utf-8", errors="ignore")
        scanned += 1
        rel = str(path)
        for name, pattern in VALUE_PATTERNS.items():
            count = len(pattern.findall(text))
            if count:
                value_hits[name].append((rel, count))
        matches = len(NAME_PATTERN.findall(text))
        if matches:
            name_hits.append((rel, matches))

print(f"scanned_text_files: {scanned}")
print(f"skipped_binary_or_large: {skipped}")
print(f"env_files_found: {len(env_files)}")
for item in env_files:
    print(f"  env_file_name: {item}")
print("value_pattern_hits:")
for name, hits in value_hits.items():
    total = sum(count for _path, count in hits)
    print(f"  {name}: files={len(hits)} matches={total}")
    for path, count in hits[:10]:
        print(f"    {path}: {count}")
print("key_name_assignments (names only, NOT values):")
total_names = sum(count for _path, count in name_hits)
print(f"  files={len(name_hits)} matches={total_names}")
for path, count in name_hits[:20]:
    print(f"    {path}: {count}")
