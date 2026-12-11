# Release 2.58.343 — deployment record

Date: 2026-12-11
Candidate: `73c812605d99246a2c3ef9b5dc43e8ba5122577a`
Base/rollback: `c3605f163fa539f068f5149eb53e9f7bebea8457` (2.58.342)

## Deployment

- Production: `192.255.209.205`, `/var/www/admin_bot`, branch `release/2.58.343-combined`.
- Delivered via thin Git bundle from the production base (`c3605f163..73c812605`), fetched into the VPS repo and fast-forwarded. Exact SHA verified on the VPS.
- `systemctl restart admin_bot`: active, `NRestarts=0`.
- `/healthz` local and external `https://admin-bot.duckdns.org/healthz`: HTTP 200 `{"status":"ok","version":"2.58.343"}`.
- `APP_VERSION=2.58.343`; `PRAGMA user_version=63`; no new DDL (schema 63, shop schema 54).
- Disk after deploy: 63G used / 31G free (67%).
- Pre-existing runtime log noise: IBM Quantum `invalid_instance` for the random source; not introduced by this release and not related to moderation.

## Accepted engineering evidence

- `tests/test_moderation_342_regressions.py` — 11 passed.
- `tests/test_commercial_path_law13_e2e.py` — 14 passed.
- Pricing/media/admin/seals focused — 110 + 202 passed; prompt seals `shop-moderation-intent-07` / `edit-intent-05`, factory `a2142f7b565c`.
- Broad `pytest -k "moderation or shop"` — 1837 passed, 2 known unrelated failures (fake `_Bot`; order-dependent shop UI test).
- Independent rendered UI — Playwright + Browser Use, desktop/mobile/Mini App-like viewports, 0 console/page errors, evidence `evidence/moderation-ui-live-2026-12-11/`.
- Final independent integration review: Approved for controlled deployment.

## Remaining product-acceptance gaps (not DONE)

- Live semantic L1 / real Telegram / TMA auth / real Stars were not run. Law 13 uses frozen typed intents; Telegram is `FakeTelegramSession`; Mini App is API/fixtures; Stars are virtual.
  - A read-only production probe of `parse_intent` with the env LLM key returned 401 `invalid_api_key` (the runtime key lives in the DB/hot config, not the SSH env). No retry was made; this probe does not prove live semantics.
- Final UI polish `6d25aa4e9` was verified by JS + Builder Playwright, not a second independent Browser Use pass.
- Production one-shot prices for `media_allow`, `unban`, `unmute`, `kick`, `delete_message` remain fail-closed until configured/verified in the target chat.
- Unknown Telegram outcome after payment intentionally goes to `REFUND_ATTENTION` / manual review, not automatic refund.

These gaps require targeted post-deploy acceptance; they do not invalidate the deployed engineering candidate.
