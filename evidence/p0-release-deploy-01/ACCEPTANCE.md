# P0 production deployment acceptance — release 2.58.351

- **Product candidate:** `ca37352bbc0eaa524cf2e2b84a08b21f285a47c7`
- **Deployed commit / branch:** `7a24af11b8eb3edb348b7160ec3fe4ef75f60df7`
  (`release/2.58.351-p0`, tree includes product tree
  `997dc3c0f8d785e1af6c99c42b93a512d384822c` + evidence docs)
- **Deployment evidence:** `evidence/p0-release-deploy-01/DEPLOY.md`
  (same evidence HEAD `f64133dc77443a058882fb6e450150213726bdda`)
- **Independent release review:** `evidence/p0-release-integration-01/REVIEW.md`
  (APPROVED / READY_TO_SHIP, candidate `ca37352bb`, evidence HEAD `7a24af11b`)
- **Production result:** version `2.58.351`, health HTTP 200 on local/public
  endpoint, service active/running PID 323661, NRestarts 0, tracked worktree
  clean, schema user_version 64 + additive shop schema 56
  (`shop_runtime_cursors`, `idx_shop_orders_status_order`), active vote/order
  IDs/deadline/ballots/pin/effect and all other active obligations preserved;
  pre-deploy backup `p0a-vote-preflight_2.58.350_20261215T210800Z.db`
  (SHA-256 `e810230f...`, integrity ok/restore verified) preserved, old
  backups untouched; no destructive migration/DB rollback/double worker;
  postflight logs show zero APINet `/chat/completions` calls and no lock
  errors/429/402/403 or retry storm.

## Matrix acceptance mapping (evidence levels separated honestly)

| ID | Verified by | Result |
|---|---|---|
| A01 | P0AB durable moderation suite: indefinite ban create/restart before first vote preserves IDs/deadline/order | PASS (tests) |
| A02 | P0AB ballots transactional/spool/replay/restart tests | PASS (tests + P0AB review) |
| A03 | P0AB duplicate callback/update/competing worker/idempotent tests | PASS (tests) |
| A04 | P0AB deadline-boundary concurrent vote/finalize atomic tests | PASS (tests) |
| A05 | P0AB downtime past deadline with all LLM/embeddings unavailable deterministic finalize/effect tests | PASS (tests/sim) |
| A06 | P0AB crash after decision before Telegram effect durable operation/claim/reconcile tests | PASS (tests) |
| A07 | P0AB Telegram applied/response lost/ambiguous reconcile, paid attention clearing tests | PASS (tests, incl B1 fix) |
| A08 | P0AB Telegram 429/5xx/permanent 403/generic BadRequest classification/refund tests | PASS (tests, incl B2 fix) |
| A09 | P0AB crash after effect before unpin/edit/notification durable cleanup outbox tests | PASS (tests) |
| A10 | P0AB strictly greater rule/tie/microchat/no hidden quorum tests | PASS (tests) |
| A11 | P0AB ban→legitimate unban, stale worker/order conflict tests | PASS (tests) |
| A12 | P0AB mute-over-mute/repeat ban/concurrent target semantics tests | PASS (tests) |
| A13 | P0AB owner-free/paid/repeat payment/entitlement tests | PASS (tests) |
| A14 | P0AB active indefinite/timed obligations preservation + production postflight pre==post | PASS (tests + live postflight) |
| B01 | P0AB realistic 4000 delivered×10×10 idempotency benchmark: base tick 331 ms/tick, SQL 8230–8449, loop gap 363 ms, callback max 362 ms → candidate tick median 2.75 ms/max 9.46 ms, SQL 67–68, loop gap 5.58 ms, P99 5.32 ms, callback max 1.91 ms, 40 delivered; post-deploy reconcile 43 ticks 0.15–3.64 ms, no lock wait/lag warning | PASS (benchmark + tests + live postflight) |
| C01 | P0C provider routing/capability/error taxonomy/circuit tests; production logs zero APINet chat incl `/api/status`, no storm | PASS (tests + live log check) |
| C02 | P0C routing/effective routes + NanoGPT recovery evidence (production successful L1/L2/semantic via NanoGPT after top-up at 21:29–21:35Z; post-deploy startup route validation primary NanoGPT, no 402/429 storm; embeddings fallback preserved) | PASS (prod read-only + postflight; no test prod user messages) |
| C03 | P0C APINet embeddings-only/failover/durable wait tests; production NanoGPT chat independent of APINet; zero APINet chat | PASS (tests + live log check) |
| D01 | P0D populated simulation D01 34/34 outage/recovery two participants, concurrent/duplicate update/post-send 10/10; independent visual 1639? (P0D visual 34/34+10/10, Playwright/Browser Use) and neutral fallback delivery in candidate; no user-visible regressions | PASS (tests + sim + visual review) |
| E01 | P0E experience sparse IDs/multi-chat/backlog/pending70/fresh/history split/priority/backoff/restart tests + API/report evidence | PASS (tests) |
| E02 | P0E vision 429 transient/cooldown/Retry-After/album/recovery/honest unavailable/no text-only fallback tests | PASS (tests) |
| F01 | P0AB isolated F01 migration/redeploy active vote preservation test + production deployment live postflight (vote/order/deadline/ballots/pin/effect preserved; schema additive; clean single worker) | PASS (tests + live postflight) |

## Open durable follow-up (not claimed passed)

The live active vote natural deadline is `2026-12-16T06:07:17Z`, still open at
deploy/postflight. Its actual outcome/effect Telegram ban/unpin/notifications
and absence of duplicate charge must be independently verified after the
deadline by follow-up task `P0A-LIVE-VOTE-OUTCOME-01`; not fabricated and not
part of this acceptance verdict. Two votes lost before P0 fix (native 14/10 vs
persisted 12/10/1) remain recorded honestly and were not altered manually.
