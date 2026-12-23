# 2.58.379 release prep — BLOCKER (historical; RESOLVED by 3be32bd00)

**Resolution (23.12.2026):** fixed in reviewed integration candidate
`3be32bd009b2198f513083177e34eeba47c1b709` (`fix(shop): use stable event keys
for notice deliveries`; tree `4b7277fb2095b476bbbff275e8bb0b667f35641f`),
independently PASSed in `independent-review/integration-review2/REVIEW.md`.
`_event_delivery_key` replaces `id(message)` with stable message/ephemeral/
update/callback-hash keys (fresh server nonce when none); targeted probes
show repeated notices use distinct keys and P08 passes 6/6; R06 matrix
231/231 in two runs. This file and `checks/blocker/` preserve the honest
pre-fix blocker history from old candidate `4f4681e10`.

Original blocker record:


Candidate/runtime unchanged from reviewed integration
`4f4681e10866e96722d4fe2eedc99a6e8f23ce49` (tree
`4f7a28088a17220b979563b9cfd1558936dfca09`). Metadata edits are uncommitted
in the release worktree; nothing was committed/pushed/deployed to production.

## Failed mandatory check: R06 73-ID / 231-run matrix

- Command: `python evidence/r06-personality-all-replies/scripts/run_r06_sim.py --out-dir ...`
- Run 1: `passed=230, failed=1` — P08 variant A
  `repeat_cancel_notifications` actual third delivered text `''`.
- Run 2: `passed=229, failed=2` — P08 variants O and B, third delivered
  text `''`.
- Focused reproduction `checks/blocker/p08_run.py` failed
  `repeat_cancel_notifications` in 4/4 runs (P08 A or B), with NOTICE_LOG
  showing the same `logical_window` key repeated across distinct messages,
  e.g. `notice:-1005778012842:7101:126046688390800` used twice; second call
  outcome `ok=True reason='edited'` instead of a new delivery.

## Root cause (reviewed candidate code; no release delta)

`handlers/shop_panel.py:9005` (added by shop candidate commit `5fae7b070`):

```python
logical = f"notice:{int(chat_id)}:{int(user.id)}:{id(message)}"
```

`id(message)` is a Python object address, reused after the previous Telegram
Message object is freed. When a second/third service-cancel notice in the same
chat/user gets a reused `id`, `window_delivery.deliver_owner` finds the
existing active `purpose='notice'` delivery and edits that old message instead
of delivering a new one. Observable result: separate user requests receive no
new notice (or overwrite/edit the prior notice), and R06 P08
`repeat_cancel_notifications`/`repeat_notice_does_not_claim_cancel` fails
nondeterministically.

## Required fix (Builder, shop candidate; not permitted in this release task)

Use a stable unique per-event message key (e.g. Telegram `message_id`/update
id/unique nonce) instead of `id(message)`, add regression coverage for repeated
cancel/notice replies, rebuild/re-review the integrated candidate, then rerun
release metadata/checks/deploy.

## Checks completed on current tree (all unless noted)

- combined 93 passed; R06 focused 26 passed; P0/R05B non-browser smoke 242
  passed, 2 skipped (expected); release tools 77 passed; JS 12/12; param
  registry CHECK OK; compileall/node/diff OK; version meta APP_VERSION
  2.58.379; probes combined 20/20 and migration 5/5 PASS; schema constants
  66/56/55; `FACTORY_SET_SHA256_12 0926fa66c65f`, seal empty.
- R06 behavioral eval honestly `blocked_no_product_llm` (72 samples).
- R06 baseline compare 7/7 fixed, 0 candidate failures.
- Invariance vs 2.58.378 base: owner prompt files unchanged; only
  `services/prompt_registry.py` shop labels/seals changed; initiative decision
  files unchanged; `handle_initiative`/`plan_initiative_decision` 0 changed
  lines.
