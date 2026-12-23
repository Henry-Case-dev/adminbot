# Release 2.58.379 shop — predeploy independent Reviewer confirmation

Reviewed integration candidate (prior PASS):
`4f4681e10866e96722d4fe2eedc99a6e8f23ce49` (tree
`4f7a28088a17220b979563b9cfd1558936dfca09`; branch
`release/2.58.379-shop`; parent chain to production 2.58.378 R06 release ref
`607474712601bcf9208727fae4e7fcc2077e234b`).

Reviewed release-fix candidate (targeted recheck PASS):
`3be32bd009b2198f513083177e34eeba47c1b709` (tree
`4b7277fb2095b476bbbff275e8bb0b667f35641f`; parent `4f4681e10`; branch
`release/2.58.379-shop` = origin ref). Independent reports:
`independent-review/integration-review/REVIEW.md`,
`independent-review/integration-review2/REVIEW.md`.

**Verdict: PASS — engineering approval to deploy this candidate.** Targeted
recheck confirmed the release-blocking notice logical-key fix: `id(message)`
removed, stable `_event_delivery_key` (message/ephemeral/update/callback-hash,
server nonce fallback), no `id(obj)` keys left in shop paths; key probes 16/16,
P08 6/6, R06 matrix 231/231 in two runs, full shop suite 2437 passed / 2
documented historical failures, focused R06 26 passed, changed files limited
to `handlers/shop_panel.py`, integration README and two test files; no
prompt/PERMsoc/settings/version edits.

Release executor delta checked on the release branch: only
`CHANGELOG.md`, `README.md`, `config/settings.py` (`APP_VERSION` line only,
2.58.378 → 2.58.379 prefix with Prior history preserved),
`plans/docs/param-registry-round1025.meta.md`, five version fixture literals,
and copied independent-review/evidence files. **Product runtime is identical
to reviewed candidate `3be32bd00`.** Protected boundaries unchanged:
`AGENTS.md` 0 diff vs 2.58.378, owner prompt files 0, initiative decision
files 0, PERMsoc 0, schema constants `66/56/55`, additive migration
`shop_window_deliveries_v66`. `FACTORY_SET_SHA256_12 0926fa66c65f`,
`seal_integrity {}` (only shop `shop.task_plan`/`shop.moderation.intent`
labels/seals changed by reviewed candidate).

Rollback base: production 2.58.378 `a793ed63f68785b340c278657f6b29dae2489d4b`
/ release ref `607474712601bcf9208727fae4e7fcc2077e234b`; additive v66 tables
are read-only/compatible with old code, so code-only rollback after writer
quiesce needs no DB downgrade/restore.

External residuals unchanged: real Telegram A/B/V accounts, official ephemeral
client visibility/disappearance, real Stars/refunds and real LLM semantic
previews remain NOT_VERIFIED; R06 real product-LLM behavioral 72 samples
remain honest `blocked_no_product_llm`.
