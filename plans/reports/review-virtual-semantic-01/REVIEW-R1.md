# Review R1 — VIRTUAL-SEMANTIC-01 (independent Reviewer, preliminary)

- **Date:** 2026-12-12
- **Candidate:** `24fc9002f8306efb40eb43c26285d0917bb6861d` (worktree `virtual-semantic`, base `493a3b0fe`; L1 lane `a1a465bf`/`4d71943`/`494b795`, effect lane `962a6016c`/`24fc9002f`).
- **Product:** `c8465e442149cbce4c296f84bbc2d05045f873b5` (`/var/www/admin_bot`).
- **Disposition:** NOT APPROVED; no final verdict. No confirmed blocking product defect statically, but the submitted evidence is insufficient: exact candidate binding is incomplete and the L1 lane has no raw model JSON. A separate authorized non-authoring executor must close this; otherwise FIXES_REQUESTED.

## Verified statically

- Candidate sources are scripts/tests/evidence only; no product file contains `virtual_semantic`, `RecordingLLM` or `run_virtual_semantic`; no phrase→action table in the product. Exact product-path diff proof is still required (executor).
- No canned live intents: product `shop_moderation_intent.parse_intent` sends the natural text + typed catalogue/roster context to `LLMClient.generate_background`; capability/duration/target are parsed from model JSON. Phrase branches exist only in deterministic test doubles.
- `load_product_config_cache()` uses `PgDatabase.connect()` + `ConfigCache._load_all()` only; no `init()`/DDL/seeds. No keys/tokens in evidence.
- Lanes are complementary, same populated stand; effect lane uses real intake/checkout/vote/effect, L1 lane uses real Dispatcher/DirectChatService/intake; no second simulator/classifier.
- Evidence consistency: effect lane free 45/45 and paid 48/48; raw model JSON visible (`capability`, `duration_seconds`, `target_ref/target_username`); target/vote/order/ledger agree (paid 225, free 0). L1 lane paid 22/22, free 11/11; ambiguity no orders; `sp:ix` cancel 0 orders/invoices/balance.
- Negative controls: unknown target and foreign-media-allow; harness negative control must produce FAIL when L1 returns an ordinary plan.

## Findings

### Material evidence gaps

1. **Candidate binding incomplete / not bound to the final candidate.** `evidence/virtual-semantic-962a6016c/candidate-binding.txt` names `962a6016c` and hashes only three sources + two `run.json`s. No hash for `scripts/run_virtual_semantic.py`, `tests/support/virtual_semantic.py`, harness/live tests, most evidence; no product-diff proof. Executor must bind the final commit/tree and verify `962a6016c..24fc9002f` is evidence-only.
2. **L1 lane lacks raw model JSON and does not assert capability.** It records preview state/reply text, not the L1/intake model output; checks assert target/duration/price, not capability. Executor must record `generate`/`generate_background` raw JSON and assert the expected capability.

### Non-blocking observations

3. `tests/support/virtual_semantic_scenario.py:301` uses `run.check(...)` without `ok &= ...`; global `run.checks` still fails the run, but a failed delivery can appear as `CaseResult.ok=True`.
4. `scripts/run_virtual_semantic.py:321` uses `strict=False`; unknown Telegram methods can get fake `True` (weak transport proof; effect lane is strict).
5. `tests/support/virtual_semantic.py:81-108` returns `None` without closing the just-created `PgDatabase` if `_load_all` fails (minor test-support leak).
6. No single Dispatcher→L1→confirm→effect run; the two lanes meet at intake/preview. State honestly as a residual seam.

## Required executor plan (authorized non-authoring executor; no edits to product/candidate)

Use `/var/www/admin_bot` only as product code/config source; all state under `/tmp/vsem-exec-<id>/`; never print `.env`, keys, tokens, cookies or raw environment.

### 0. Identity/diff gates

```bash
CAND_REPO=<candidate checkout with the exact worktree commit>
CAND=/tmp/vsem-exec-<id>/candidate
PROD=/var/www/admin_bot
PY=$PROD/venv/bin/python
WORK=/tmp/vsem-exec-<id>
mkdir -p "$CAND" "$WORK"
git -C "$CAND_REPO" archive 24fc9002f8306efb40eb43c26285d0917bb6861d | tar -x -C "$CAND"
git -C "$CAND_REPO" rev-parse HEAD
git -C "$CAND_REPO" rev-parse 'HEAD^{tree}'
git -C "$CAND_REPO" status --porcelain
git -C "$PROD" rev-parse HEAD
git -C "$PROD" status --porcelain
git -C "$CAND_REPO" diff --name-status 493a3b0fe..24fc9002f > "$WORK/candidate-diff.txt"
git -C "$CAND_REPO" diff --name-only 493a3b0fe..24fc9002f -- services handlers web config bot.py
git -C "$CAND_REPO" diff --diff-filter=D --name-only 493a3b0fe..24fc9002f
git -C "$CAND_REPO" diff --name-only 962a6016c..24fc9002f
```

PASS: HEAD exactly `24fc9002f`; worktree clean; product HEAD `c8465e442`; product worktree clean; product-path diff empty; only `scripts/`, `tests/`, `evidence/` changed; no test deletion; `962a6016c..24fc9002f` evidence-only; `962a6016c^{tree}` = `e068512996132eff0b7f5f08933147655647bdde`; sha256 manifest of changed + evidence files, compare `candidate-binding.txt`.

### 1. Deterministic suites

```bash
cd "$CAND"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$CAND:$PROD" "$PY" -m pytest -q \
  tests/test_virtual_semantic_stand.py tests/test_virtual_semantic_harness.py \
  tests/test_virtual_semantic_live.py tests/test_virtual_telegram_sim_populated.py \
  tests/test_virtual_sim_viewer.py tests/test_virtual_sim_viewer_real_run.py
```

Expected 46 passed, 2 skipped (only live opt-in + Playwright absent). Then adjacent 73-test suite incl. `test_shop_acceptance_virtual_e2e.py`. Compileall + `git diff --check 493a3b0fe..24fc9002f`. Harness negative control must FAIL as designed.

### 2. Fixed effect lane (free/paid)

```bash
export ADMINBOT_SEMANTIC_ENV_FILE="$PROD/.env"
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$CAND:$PROD"
timeout 900 "$PY" "$CAND/scripts/run_virtual_semantic_stand.py" \
  --out "$WORK/evidence-effect-free" --workdir "$WORK/work-free" --price 0 \
  --source-commit 24fc9002f --product-repo "$PROD" \
  --product-commit c8465e442149cbce4c296f84bbc2d05045f873b5
timeout 900 "$PY" "$CAND/scripts/run_virtual_semantic_stand.py" \
  --out "$WORK/evidence-effect-paid" --workdir "$WORK/work-paid" --price 75 \
  --source-commit 24fc9002f --product-repo "$PROD" \
  --product-commit c8465e442149cbce4c296f84bbc2d05045f873b5
```

Assert: exit 0; `summary.verdict=PASS`; free 45, paid 48; raw model JSON in transcript; capability/duration/target match; vote `executed`/`approved`; effect applied; target permissions; order `delivered`; paid `stars_paid` ledger 75/order, 225 total; free `zero_price` ledger 0; payment through real `handle_successful_payment`; no real Stars.

### 3. New L1 phrases (raw model output)

| Phrase | Expected | Duration | Target |
|---|---|---|---|
| «Пусть U21 сутки не сможет писать в чат» | `mute` | 86400 | 21 |
| «Лиши U22 права отправлять фото и видео на двое суток» | `media_restrict` | 172800 | 22 |
| «Тони, помолчи десять минут» | ambiguity (two «Тони», ids 31/32) | — | clarification, no order |

These are not in Builder evidence (different verbs/order/durations/ids). Use a temporary recorder wrapper around the candidate `scripts/run_virtual_semantic.py` (not a candidate edit) as specified by the Reviewer; call `driver._parser().parse_args([...])` with `--evidence-dir "$WORK/evidence-l1-new"`, `--commit 24fc…`, `--product-commit c846…`, `--product-root "$PROD"`, `--price 75`, phrases/targets/durations, `--ambiguous-target-ids 31 32`, `--case primary --case alternative --case ambiguous --case cancel`, `--timeout 900`; run `driver.run_scenario(args, recorder)`; write `llm_raw.json` with model identity and all calls; exit non-zero unless transcript PASS. Assert preview state/target/duration/price; confirm/cancel; ambiguity `target_ambiguous`, no orders/invoices; cancel `cancelled`, 0 orders/invoices/balance, callback `sp:ix`; raw calls include `step=l1_planner` and `purpose=shop_moderation_intent`; raw intake JSON shows expected capability/duration/target. Semantic mismatch = FAIL; no retry into a pass.

### 4. New effect phrases (paid, price 75)

| Phrase | Expected | Duration | Target | Final |
|---|---|---|---|---|
| «Пусть U21 сутки не сможет писать в чат» | `mute` | 86400 | 21 | restricted, can_send_messages False |
| «Лиши U22 права отправлять фото и видео на двое суток» | `media_restrict` | 172800 | 22 | restricted, text allowed, media False |
| «Верни U22 возможность отправлять фото и видео» | `media_allow` | null | 22 | member, media restored |
| «Пусть U23 молчит два часа» | `mute` | 7200 | 23 | restricted, can_send_messages False |

Participants: owner 9001, buyer 7001, U21=21, U22=22, U23=23, bot 30000. Use a temporary wrapper around `scripts/run_virtual_semantic_stand.py` replacing `stand._people`/`stand._cases` in the wrapper (not the candidate) and call `stand._run` with `SimpleNamespace(price=75, out=..., workdir=..., skip_llm=False, product_repo="$PROD", product_commit="c846…", source_commit="24fc…")`. Assert raw JSON, preview/intent, `confirm.status=purchased`, `payment.enqueued=true`, vote executed/approved, effect applied, target state, order delivered/stars_paid, ledger 75/order, final balance 300. `media_allow` follows `media_restrict` so the shop-origin check is exercised. Re-run deterministic negatives (unknown target, foreign media allow) with no orders/invoices/polls.

### 5. Evidence

`/tmp/vsem-exec-<id>/evidence-final/`: `MANIFEST.json` (candidate/product SHA/tree, commands, exit codes, counts, hashes, secret-scan counts), `candidate-diff.txt`, `product-diff.txt` (empty), pytest outputs, `compile-and-diff-check.txt`, `live-l1-new/`, `live-effect-fixed-free/`, `live-effect-fixed-paid/`, `live-effect-new/`, `secret-scan.txt` (names/counts only), `README.md` per-section PASS/FAIL. No secrets. Overall PASS only if all sections pass; any product diff, candidate mismatch, semantic mismatch, missing raw proof or unexpected failure = FAIL.

**Russian outcome:** предварительно блокирующего дефекта продукта не подтверждено, но доказательство не связано с финальным кандидатом и L1-линия не содержит сырого JSON модели. Финальное решение — после независимого прогона по этому плану; до него — не APPROVED.
