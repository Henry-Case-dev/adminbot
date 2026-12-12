# Review — VIRTUAL-STAND-RESTORE-01 (independent Reviewer)

- **Date:** 2026-12-12
- **Verdict:** FIXES_REQUESTED (not APPROVED)
- **Claimed candidate:** `64d8c206c93fe8b0677e6e3b4ca51c49581a712a` (worktree `virtual-stand`, tree `d94ae671...`); evidence worktree HEAD `2541b375f...`; integrated cherry-picks `8002acf48` + `d3ed99030` on the feature branch (HEAD `500220379...`).
- **Identity note:** the Reviewer session had read/glob/grep only (no shell/pytest/Playwright/Browser Use), so exact hashes/diff were not independently reproduced. A separate authorized test executor must verify candidate identity and run the checks below.
- **Evidence reviewed:** `evidence/virtual-stand-64d8c206c/`; saved run `runs/vtsim-20261211T191550Z-populated-parallel-votes-stars-8e38f9/`.
- **Builder raw counts (not independent):** `pytest-restored-and-shop` 113 passed / 1 skipped; `populated` 1 passed; `commercial-law13` 14 passed. Raw 113 vs the assignment's "110" must be reconciled by the independent run; README says 113 and composition adds up. The only skip is `test_real_semantic_log_renders_ingress_and_title` ("real semantic run evidence is not available") — honest semantic gap.

## Confirmed defects

**B1 — fake success for unknown Telegram methods (blocking, static).**
`tests/support/virtual_telegram_sim.py:369-380`: on `AssertionError` from the base `FakeTelegramSession`, the adapter returns `True` when `strict=False`; `strict` defaults to `False` (`:178`, `:792`). The base `tests/support/vote_simulation.py:389-393` explicitly forbids invented success. `tests/test_virtual_telegram_sim_state.py:284-291` pins the lenient success. Owner Law 12 §5.2 and `plans/owner_inputs/2026-12-09-telegram-stars-payment-simulation.md:42,105` require unknown operations not to receive fake success. Fix: default `strict=True` / remove `return True`; update the test and all scenario builders.

**B2 — "virtual Stars" is not an independent external economy (blocking gap vs owner source).**
`FakeTelegramSession`/`VirtualTelegramSession` have no virtual buyer/bot balances, no `GetStarTransactions` history and no independent transaction journal; only `invoices`/`refunds` exist (`vote_simulation.py:146-156,349-355,373-388`). `purchase()` still calls `handle_successful_payment()` directly (`:735-753`), skipping the pre-checkout/successful_payment cycle required by owner input §§3–5. `stars_balance=100` in the populated test is the product ledger, not an external Telegram balance. The README calls it "virtual Stars" but does not record the missing external economy. Owner input `2026-12-09-telegram-stars-payment-simulation.md` §§2–5 requires: independent balances per buyer and bot; invoices/payment state; unique transaction ids; debit/refund history; refund linked to the original payment; `SendInvoice`, `CreateInvoiceLink`, `AnswerPreCheckoutQuery`, `RefundStarPayment`, `GetStarTransactions`, `GetMyStarBalance`; Red→Green tests; connect the existing `shop_router` (with `shop_votes_router`) or the full semantic dispatcher; do not call `mark_paid()` directly in end-to-end scenarios; only a confirmed `successful_payment` authorizes execution.

**B3 — viewer reads mode from the wrong field (blocking, static).**
`tests/support/virtual_telegram_log.start_run` writes `mode` only inside `config` (`:235-248`; `ScenarioRun.open` `:119-130`), while `tools/virtual_sim_viewer/model.py:1362` and `:867` read only `metadata["mode"]`. The populated scenario passes `config={"mode": "deterministic"}` (`tests/test_virtual_telegram_sim_populated.py:99-105`) and the saved `run.json` has no top-level `mode`, so a semantic run would render as "Детерминированный (без вызовов моделей)". Fix: write top-level `mode` or read `config.mode`; add an integration test through `start_run`, not only synthetic `_write_run`; regenerate the evidence run.

## Evidence / acceptance gaps

**B4 — no independent execution or Browser Use (blocking acceptance gap).** All pytest/Playwright/viewer-check results are Builder-run; `viewer-check.txt` is CLI/HTTP, not a browser. Independent proof of "product untouched", test/support/tools/evidence-only diff, and independent Browser Use (desktop 1440/1024, mobile 390×844 and landscape, index/run/replay/running/empty/FAIL/100 participants, no horizontal scroll, banner «СИМУЛЯЦИЯ», virtual/real time, no external requests) is missing. Reviewer missing independent proof = not approval. A separate authorized non-authoring test executor must run it.

**N1 — saved run has no cryptographic binding.** `candidate-binding.txt:12-26` hashes only sources, not the run directory; `run.json:113-116` is a self-reported commit. Add a sha256 manifest of the run directory and verify it independently.

**N2 — viewer UX copy.** `scenario_title` does not know `populated-parallel-votes-stars`; the index shows English "Populated parallel votes stars"; 11 `vote_5005_*`/`vote_5006_*` check names are absent from `CHECK_LABELS`, so the main panel shows 11× "Проверка сценария". Add title and labels (Law 11 UX-copy, non-blocking).

**N3 — README overclaim about aliases.** `README.md:65-69` mentions aliases, but all `nickname` fields in `run.json` are empty; add nicknames to the populated scenario or remove the claim.

**N4 — counters.** Raw 113/1 vs the assignment's "110"; README counts viewer "38" (39 collected). The independent run must record exact collect/pass/skip.

## What looks correct

- The populated run is not vacuous: checks read the real product `vote_store`, `shop_store`, order status and independent virtual `get_chat_member`; a wrong effect/ledger/vote fails the test, and PASS is computed from `all(check["ok"])`.
- The saved run is internally consistent: 41 events, 9 participants, two parallel polls, 4 interleaved ballots, 2 restrictions, 2 orders, ledger 100; the viewer renders it and the real-run test renders a genuine simulated run in a fresh process without importing bot/LLM.
- Viewer is statically safe (read-only, loopback-only, traversal validation, CSP, escaping, no bot imports).
- Isolation in the claimed path: throwaway SQLite, `FakeTelegramSession`, `TestPersonaPort`, `_Access` test seam, no network; `announce` only explicit CLI.
- No hidden skips: one explicit semantic-evidence skip; Playwright skipif did not trigger. No test weakening: `quorum=0` matches the current single-decision rule 2.58.344; negative `protected_restriction` for paid reverse is an honest current-contract limitation.
- Honest gaps: real LLM/L1 not run; semantic run absent; paid reverse positive not claimed; real Telegram/Stars not used; viewer local-only. No false live PASS.

## Independent executor commands (mandatory)

```bash
cd /home/node/.local/share/opencode/worktree/76e8b5/virtual-stand
git rev-parse HEAD
git rev-parse 64d8c^{tree}
git status --porcelain
git diff --name-only f06b503ae..64d8c
git diff --stat f06b503ae..64d8c
git diff --name-only f06b503ae..64d8c -- services handlers web config bot.py
git diff --name-only d3ed9903..HEAD -- tools/virtual_sim_viewer tests/support/virtual_telegram_sim.py tests/support/virtual_telegram_log.py tests/test_virtual_telegram_sim_populated.py tests/test_virtual_sim_viewer.py tests/test_virtual_sim_viewer_real_run.py tests/test_virtual_telegram_sim_state.py tests/test_virtual_telegram_sim_vote.py docs/runbook-virtual-sim-viewer.md
sha256sum tools/virtual_sim_viewer/*.py tests/support/virtual_telegram_log.py tests/support/virtual_telegram_sim.py tests/test_virtual_telegram_sim_populated.py tests/test_virtual_sim_viewer.py tests/test_virtual_sim_viewer_real_run.py tests/test_virtual_telegram_sim_state.py tests/test_virtual_telegram_sim_vote.py docs/runbook-virtual-sim-viewer.md
python -m pytest tests/test_virtual_sim_viewer.py tests/test_virtual_sim_viewer_real_run.py \
  tests/test_virtual_telegram_sim_state.py tests/test_virtual_telegram_sim_vote.py \
  tests/test_virtual_telegram_sim_populated.py tests/test_shop_acceptance_virtual_e2e.py -q
python -m pytest tests/test_commercial_path_law13_e2e.py -q
```

Negative controls: (1) disable effect/ledger/vote in a throwaway copy — populated must FAIL, not PASS; (2) `start_run(config={"mode":"semantic"})` + `load_view` must show semantic; (3) strict unknown method must raise `UnsupportedTelegramMethod`; (4) viewer XSS/traversal/read-only; (5) independent Browser Use across desktop/mobile/landscape and states; (6) sha256 manifest of the saved run.

## Russian outcome

Стенд и просмотрщик в основном восстановлены, populated-прогон настоящий и внутренне согласованный, тест не тавтологичен. APPROVED невозможен: lenient-режим выдаёт фиктивный успех неизвестным Telegram-методам; «virtual Stars» — продуктовый ledger, а не независимая виртуальная экономика и полный платёжный цикл; просмотрщик не читает фактический `mode`; нет независимого прогона, Browser Use, product-diff и хеш-привязки. Нужны исправления B1–B3, затем отдельный authorized test executor и повторное ревью.
