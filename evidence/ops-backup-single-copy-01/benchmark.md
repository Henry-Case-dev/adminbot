# Benchmark — OPS-BACKUP-SINGLE-COPY-01

Date: 2026-12-15 UTC. Environment: isolated container `/scratch`, 24 vCPU,
zstd 1.5.5, SQLite 3.40.1 (Python 3.12.16 aiosqlite 0.22.1), `sqlite3`
Python stdlib; synthetic realistic local DB 403,226,624 bytes (~385 MiB):
messages text (Russian words/JSON-like payload), structured embeddings BLOBs
(mixed zeros + deterministic pseudo-random), JSON events; WAL mode with a live
writer connection open. Not production data; production sample ratio is only a
small read-only sample (see baseline README).

| Operation (unified lifecycle) | Time | Result |
|---|---:|---|
| Online Backup API + PRAGMA integrity_check + publish (uncompressed `.db`) | 2.14 s | 403,226,624 B |
| zstd `-3 --check -T1` standalone (403 MB file) | 0.46 s | 65,388,391 B (ratio 0.162) |
| zstd `-1 --check -T1` standalone | 0.25 s | 65,734,440 B (ratio 0.163) |
| Unified compressed snapshot total (copy + integrity + zstd + roundtrip SHA + publish/manifest) | 2.10 s | 65,388,391 B `.db.zst` |
| Deep verify (decompress to temp + integrity_check) | 2.15 s | ok |
| Restore (decompress + integrity_check + atomic replace) | 1.79 s | ok |
| `VACUUM INTO` alone on same DB (comparison, no integrity check) | 0.59 s | 403,226,624 B |

`VACUUM INTO` 0.59 s for 403 MB is a single write/rewrite; it does not include
the verification/rollback overhead and runs on a live source connection.
Online Backup API was chosen
because it reads a pinned WAL snapshot on a separate read-only connection
without rewriting the whole database and without blocking the bot connection;
VACUUM INTO and sqlite3 CLI remain fallbacks.

Compression ratio and speed are local synthetic measurements; production
compression must be measured by the actual post-deploy run (`backup ensure`
with `--json`) and is reported as a gap in README.
