# Independent review — P0A-VOTE-PREFLIGHT-BACKUP-01 (preflight/evidence only)

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d84620ab2ffe3acHP8VlSFtuw5` (2026-12-16). This is the Reviewer verdict,
> not an Orchestrator approval, and NOT deployment approval. Reviewer inspected
> read-only worktree `/workspace/adminbot/.review-p0a` at evidence HEAD
> `341b565db8eb3f07b947f4f33eee324d8e264df4`.

## Verdict: READY_TO_SHIP (preflight/evidence task only)

**Base:** `4e3eee74f12f699126854d752602b107262f3a1d` (production master)
**Reviewed evidence HEAD:** `341b565db8eb3f07b947f4f33eee324d8e264df4`
(branch `evidence/p0a-vote-preflight-2026-12-16`)
**Recommended `review_ref`:** `evidence/p0a-vote-preflight-2026-12-16/REVIEW.md`

## Independent verification (read-only files)

- Owner directive §3.1/3.2–3.4/§10, repo AGENTS and all 7 evidence files read.
- JSON/MD consistency: deployed SHA/version/health/systemd/PID/single process/
  0 restarts; schema `user_version=64`, `schema_migrations` 53/max64, shop 55,
  170 tables/306 indexes/6 triggers; active vote/order/grant/policy/deadline/
  poll/message/pin/control IDs; order/claim/idempotency/events; directive/
  claims/paused jobs/moderation restrictions/checkouts; provider/effective-chain
  summary; runtime signals; disk figures; backup path/size/SHA; restore test.
- Arithmetic: deadline `2026-12-15T18:07:17Z` + 43200s =
  `2026-12-16T06:07:17Z` (`closes_at=1797401237`); ballots 12+10+1=23 persisted
  vs native 14+10=24 -> missing 2 «За», correctly correlated (not overclaimed
  as proven) with exactly two `poll_answer` lock failures (updates
  `873352897`, `873353237`).
- Checksum consistency: SHA-256
  `e810230f76e7ecb502cee163fcc5b44a084aa9df2330cf3f24f023ee4a31a980` and size
  `12,863,688,704` match across `backup-checksum.txt`, `backup.md`,
  `restore-verification.md`, `production-snapshot.json`, `README.md`.
- Sanitization: no keys/tokens/credentials/message/personality text/target
  username; authorization_ref masked, key presence only booleans,
  `media_share_secret=false`, IDs only. Evidence only 7 intended files;
  `backups/` gitignored.
- Deployment gate: explicitly does not authorize restart/deploy; preserves
  active vote invariants, no DB rollback, quiesce single worker, post-deploy
  ID/deadline/vote checks, time-dependent backup note (fresh backup required
  before actual deploy), lost-vote/SQLite-lock/loop-lag findings handed to P0AB,
  APINet chat fallback fact handed to P0C; no claim full P0 solved.

## Blocking findings

None for preflight/evidence task.

## Non-blocking notes / gaps

- Reviewer read-only filesystem/no shell/live access cannot independently
  verify production host state/backup bytes/checksum/disk/Telegram getChat/
  systemd/prod untouched; evidence internally consistent and granular.
- Restore copy reused backup full `integrity_check=ok` (byte-identical SHA
  verified) instead of rerunning integrity on copy; documented/reasonable.
- `backup.md` source-before-backup DB size differs from snapshot time due normal
  elapsed growth; timestamp implicit, not contradiction.
- README header cites §3.1/3.4/9/10 omits §3.2/3.3 though snapshot/gate cover
  invariants.
- Snapshot time-bound (21:23–21:25Z); natural new votes may arrive and deadline
  still ahead, correctly disclosed.

## Russian outcome

Preflight и backup gate выполнены корректно и могут быть приняты как
evidence-задача. Факты production, активного голосования, backup, restore и
deployment gate согласованы, без секретов/приватного содержимого; риски
(2 голоса «За», две ошибки database is locked по poll_answer, loop lag, APINet
chat fallback, свежий backup перед деплоем) честно переданы в P0AB/P0C. Это
не одобрение рестарта/деплоя и не закрытие P0.
