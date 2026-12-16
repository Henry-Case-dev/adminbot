# Reuse / equivalence — prior real-model and visual evidence → candidate 7eecf718

## Exact lineage

- `ddf0d602426cec6d2bb9775478c6ab9d6f2a12ab` — combined 2.58.352 candidate,
  tree `9d50edf66abdd96ae37e10f91f348de6c2400a32`.
- `d04d56a435767df12dfc498ef97bf93f7f748251` — F-01 fix on top of combined,
  tree `b199fae45ac18f1dfc5a1cadf2341784647e5932`.
- `38c24c2a34261a70b55ff36ecbf2cd6e594fa805` — T-01 display-only fix.
- `18b39bb3bc867a93bc54ddee2a8629c8d4535547` — P0-D authorial error phrases
  restoration; Law 14 in `2ba2cfbbd`.
- `905eb294deb0429d3cd2e006e5295bd330484021` — merge on
  `release/2.58.352-lp` containing T-01, F-01, P0-D restore and Law 14; tree
  `5b58214a23afcc859b9aff5f50c1f8960d8a4674`.
- `7eecf71820609f7858388f5bc44c37f8c6405b0c` — exact final combined 2.58.353
  candidate, tree `76e70e9901625b02a0bcf4b5dc9935a7403e8926`. Direct child
  chain from `905eb294d` adds vote integrity (native options/spool/gate,
  fail-closed reconciliation), memory archive cap OFF when budgets OFF, and
  version/docs/tests/evidence.

`d04d56a4` is an ancestor of `905eb294d` (and of `7eecf718`); `ddf0d602` is an
ancestor of `d04d56a4`.

## Real-model evidence (actual provenance)

1. **Combined semantic acceptance 8/8 cases, 71/71 checks** — package
   `evidence/shop-universal-accept-combined` at
   `/workspace/adminbot/.evidence-accept-combined` / worktree
   `SHOP-UNIVERSAL-ACCEPT-COMBINED`, branch
   `evidence/shop-universal-accept-combined@b98775c502a6a098979f0d07920c4a73d7d7c56a`.
   Stored `real-model/acceptance-summary.json` binds it to **`ddf0d602`**
   (2.58.352), model `nano-gpt.com` /
   `deepseek/deepseek-v4.1-flash-1017-uncensored`, 38 accepted LLM events
   (65 across all attempts, 5 failed attempts preserved).
   Note: follow-up text referred to "d04d56a4 (8/8 71/71)"; the saved package
   itself is bound to `ddf0d602`. This was not silently relabeled.
2. **F-01 real-model recheck 2/2 cases, 10/10 checks** — package
   `evidence/shop-universal-accept-f01-recheck` at
   `/workspace/adminbot/.evidence-accept-f01-recheck`, branch
   `evidence/shop-universal-accept-f01-recheck@b2f6c31496c2c367b665420f9d4a57d93d602515`.
   Bound to **`d04d56a4`**: `f01_prompt_reload_checkup_real` **6/6** (HTTP
   save/retry/409/new-op, real `CheckupService` system starts with saved V2,
   real answer marker `F01_REAL_RELOAD_V2_OK`, telemetry chat/layer/hash
   matched), `checkup_saved_prompt_real` **4/4** (saved global prompt
   2728 chars ≠ factory 3462, method `global`). 2 accepted LLM events
   (3 across attempts, 2 failed attempts preserved).

## Why semantic evidence remains valid for `7eecf718`

Compare `d04d56a4 → 7eecf718` and `905eb294d → 7eecf718`:
- **No prompt/L1/Writer semantic changes:** `services/prompt_registry.py`,
  `handlers/direct_chat.py` and prompt/Writers files are unchanged between
  `d04d56a4` and `7eecf718`; factory fingerprint `1ade908a92cc` and
  `seal_integrity {}` identical; audit categories 96/94/2/0 unchanged
  (files 401→402 due to non-prompt `services/telegram_update_gate.py`).
- **T-01:** `handlers/shop_panel.py` + `web/api/shop.py` display-only
  calculation of active-vote deadline from durable `closes_at`; no L1/Writer/
  prompt effect; tested on exact candidate (4 focused passed).
- **P0-D / Law 14:** `services/direct_chat_service.py` only restores
  deterministic error fallback selection
  `random.choice(CHAT_ERROR_PHRASES)` in both error branches, preserving
  P0-D delivery dedup/diagnostics; it is not the free-form Writer/L1 answer
  path. Exact candidate deterministic tests: **316 passed** P0D/direct/prompt
  file slice and **10 passed** Law14-specific selector; author pool exact
  tuple unchanged in `services/smartmodule_phrases.py`. Visual/functional
  Law14 evidence on `905eb294d` (`lp-combined-p0d-law14-visual-recheck-01`)
  **241/241 checks**, 12 PNG; `direct_chat_service.py` unchanged from
  `905eb294d` to `7eecf718`.
- **Vote integrity:** `handlers/shop_votes.py` adds update ack gate and native
  poll options extraction; `services/shop_vote_lifecycle.py`/`shop_votes.py`
  fail closed on lost native updates; no prompt/L1/Writer and no Telegram
  copy/keyboard text change. Exact candidate: **24 passed** dedicated P0
  integrity tests (incl production-shape 14/10 vs durable 12/10 no-effect
  fail-closed) and **304 passed** vote/lifecycle/spool/gate broad slice.
- **Memory cap:** `services/mca_experience_jobs.py` removes archive/history
  caps only when budgets are OFF; exact candidate **2 passed** dedicated
  tests; no prompt change.
- **Version/docs:** `config/settings.py` 2.58.353, README/CHANGELOG,
  param meta, prompt-versioning contract pin/tests/evidence; no product
  behavior in semantic paths.

## Visual reuse

- `lp-combined-visual-accept-01` (`ddf0d602`): Web/MiniApp combined
  1385/1387 (2 fails = F-01 finding), Browser Use 208/208.
- `lp-combined-f01-visual-recheck-01` (`d04d56a4`): Playwright 921/922
  (single fail = pre-existing O-01 LOW 320px scrollable strip), Browser Use
  241/241, 270/270 HTTP keys, F-01 server probe 6/6.
- `lp-combined-t01-visual-recheck-01` (`38c24c2a`): Telegram populated
  simulator/viewer **1974/1974**, 125 PNG.
- `lp-combined-p0d-law14-visual-recheck-01` (`905eb294d`): **241/241**,
  12 PNG, Law14 audit no active contradictions.
- Between `905eb294d` and `7eecf718`, `git diff --name-only ... -- web/
  SmartModule/ media/` is empty; no HTML/CSS/JS/markup/keyboard/copy changes
  except dynamic version source in settings/docs. Therefore prior rendered
  evidence remains applicable by equivalence; exact-`7eecf718` re-render was
  not performed in this fast pass (honestly recorded in `GAPS.md`).
