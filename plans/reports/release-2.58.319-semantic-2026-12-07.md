# Release 2.58.319 — DIRECT-CHAT-SEMANTIC-P0-LIVE-01 assembly

## Assembly

- **Base (production):** `6ee484a1880e55c29017311a7cbfc183220d05e3` (2.58.318)
- **Candidate (approved):** `1eae115bca0d46bfad53bdcf99d027b6ef31a75a`
- **Branch:** `release/2.58.319-semantic`
- **Cherry-picked commits:** `edb51dd28` (adjacent bold spans + own-thread reply
  anchor), `69a086341` (reply-anchor semantics, absolute period bounds,
  content/attribution plan).
- **Code/version SHA:** `8778a81ed5f0aaac20aec77a1f2cf1e34cbdc133`
- **Code tree:** `2eaa18aa07359b8cb4c87ded22ba014ced35dbb8`
- **Version:** `2.58.319`
- The evidence commit sits on top of the code/version SHA; the final branch tip
  is that evidence commit.

## Diff scope (vs `6ee484a1`)

30 files = 25 approved candidate files + 5 version-pin files. No shop, web,
moderation, cleanup, delivery or unrelated speech file is added or changed.
Production 2.58.318 files remain byte-identical to `6ee484a1` (cherry-pick
merged cleanly; no file overlap). No schema, DDL, migration, flag, endpoint or
new mechanism.

## Versioned prompt changes

- `direct.base.l1_planner` — label `l1-planner-reply-anchor-content`, seal
  `d619decec7b4`.
- `direct.base.l2_writer` — label `l2-writer-material-attribution-subject`,
  seal `2f9686947328`.
- `FACTORY_SET_SHA256_12 = 7a36e0049ab5`.
- `tests/test_evol018_prompt_audit.py` passes (seals/fingerprint consistent).

## Version pins

`APP_VERSION` `2.58.318` → `2.58.319` in exactly 5 files / 9 occurrences:

- `config/settings.py` (1)
- `plans/docs/param-registry-round1025.meta.md` (1)
- `tests/test_q07_field_stats.py` (3)
- `tools/ui_mod_acl_m4b2_status_e2e.py` (3)
- `tools/ui_mod_acl_m4b3_status_e2e.py` (1)

Only version strings changed.

## Tests (assembled tree)

- C1 (`test_direct_chat_concurrency.py`) + C2
  (`test_mca22_core_round1027.py`) + E1
  (`test_asap8_v6_wc_direct_d04.py`) + stand
  (`test_direct_chat_semantic_stand.py`) + semantic P0
  (`test_direct_chat_semantic_p0.py`) + `test_rc_direct_self_correction.py` +
  `test_p0t_reply_target.py` → **202 passed**.
- Candidate-touched broad set (22 files) → **485 passed, 1 failed**;
  the single failure is
  `test_asap2_clar_contract.py::test_24_truncated_window_and_branch_are_honest`,
  which fails identically on the candidate base and is environment-related
  (window-text/apparatus), not a release regression.
- Prompt/pins (`test_evol018_prompt_audit.py`, `test_prompt_migrations.py`,
  `test_q07_field_stats.py`) → **61 passed**.
- Direct (`test_direct_chat.py`) → **161 passed**.
- Egress (`test_p0_hc_egress_c2.py`, `test_p0_hc_telegram_egress.py`) →
  **109 passed**.
- Shop quick (`test_shop_live_corrective_01.py`,
  `test_shop_ux_corrective_01.py`) → **23 passed**.
- `test_release_manifest.py` → 18 failed on this Windows host with
  `OSError: [WinError 6]` inside `subprocess` (environment; the same module
  passed in the 2.58.318 Linux assembly report). Not a content failure.
- `py_compile` on every changed Python file → OK.
- `git diff --check` → clean.

## Not executed

- Live/model stand for positive P-classes (P01/P03–P07/P09/P12–P15) was **not**
  executed here: no configured LLM/provider in the assembly environment. It
  must run with production env + temporary DB after deploy.
- No deploy, SSH, Gateway, live Telegram/Mini App, Stars or production DB
  action was performed.

## Rollback

Code-only rollback to `6ee484a1880e55c29017311a7cbfc183220d05e3` (2.58.318).
No schema or data change to revert.
