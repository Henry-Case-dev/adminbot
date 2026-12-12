# VIRTUAL-SEMANTIC-01 — independent executor evidence

- **Task:** VIRTUAL-SEMANTIC-01 (+ shared seam with VIRTUAL-STAND-RESTORE-01)
- **Executor:** authorized independent non-authoring test executor (did not write the candidate, did not fix it)
- **Date:** 2026-12-12
- **Overall verdict:** **FAIL** — P2 `media_restrict` is a real semantic/continuous-path mismatch; P3 is blocked by P2. All other gates pass.
- **Candidate:** `65eb4982a025ccb50d9a4ee2a30b68a3c75c1515` (tree `9dd82b1d…`), code candidate `030696fc8eab0a359cfa241ba7996f1ef2b79648` (tree `27251ff7982c8d66094695dc942ec329534fd6fd`), branch `integration-semantic-stand`, worktree clean.
- **Base:** `493a3b0fe2352ca004d8da96895b4f812c595e52`. `030696fc8..65eb4982a` is evidence-only; `493a3b0fe..030696fc8 -- services handlers web config bot.py` is empty; no deleted files.
- **Fixed stand:** `43e2ba517cbfcd1510794a2717ccb6cb4d226eb1` (tree `bae81a3c44d916dfb73e8facbe59565c975f811b`), original standalone strict/Stars candidate `2c46db5ce26a026b733e375ac0c6a55817582158`.
- **Product:** VPS `192.255.209.205:/var/www/admin_bot`, HEAD `c8465e442149cbce4c296f84bbc2d05045f873b5` (2.58.344), tracked worktree clean; pre-existing untracked artifacts (`.cache/`, `Advanced`, `App`, `Apps`, `pre_migration_20261201_214957.db-journal`) were not touched.
- **Model used:** `deepseek/deepseek-v4.1-flash-1017-uncensored` via `nano-gpt.com` (no key recorded anywhere in this evidence).
- **Candidate archive:** SHA-256 `16b7c6c8850b1d8e2dac12ca7e54cf3b0866592ca31bd6dbdae859f484a2ee2b`, extracted on the VPS into `/tmp/vsem-exec-030696f/candidate`; hash matched after `scp`. Product code was executed read-only from `/var/www/admin_bot`; the candidate was only a PYTHONPATH overlay.

## Section results

| Section | Result | Note |
|---|---|---|
| 0. Identity/diff gates | **PASS** | Candidate HEAD/tree/status, product HEAD, empty product-path diff, evidence-only fix commit, fixed-stand commits, archive hash |
| 1. Candidate copy + hash | **PASS** | `git archive 030696fc8`, sha256 match locally and on VPS |
| 2. Deterministic 11-file suite | **PASS** | 155 collected, 154 passed, 1 skipped (only live test); first attempt failed only because Playwright chromium 1234 was absent on the VPS; installed into a temp path and retried |
| 3. Effect lane free/paid | **PASS** | free 81/81 checks, paid 90/90 checks (81 + 9 payment checks); full PreCheckoutQuery/successful_payment update cycle; no real Stars |
| 4. New L1 phrases P1–P6 | **FAIL** | P1 PASS, P2 FAIL, P3 FAIL (blocked by P2), P4 PASS, P5 PASS, P6 PASS |
| 5. Negative controls | **PASS** | strict unknown method raises, ordinary-plan oracle fails as designed, viewer read-only/traversal/non-loopback/secret-render tests pass |
| 6. Evidence | **PASS** | manifest, raw logs, raw model JSON, run dirs, viewer check, secret scan; only this directory is committed |

### Identity/diff details

```
candidate HEAD       65eb4982a025ccb50d9a4ee2a30b68a3c75c1515
candidate HEAD tree  9dd82b1d045c9ed3b585df7c66222a75bd98a584
candidate status     clean (0 lines)
code candidate       030696fc8eab0a359cfa241ba7996f1ef2b79648
code candidate tree  27251ff7982c8d66094695dc942ec329534fd6fd
base                 493a3b0fe2352ca004d8da96895b4f812c595e52
030696fc8..65eb4982a  evidence/ only
product-path diff     empty (services handlers web config bot.py)
product VPS HEAD      c8465e442149cbce4c296f84bbc2d05045f873b5
product tracked diff  clean
```

Raw outputs: `candidate-identity.txt`, `candidate-diff.txt`, `product-identity.txt`, `product-diff.txt` (empty, sha256 `e3b0c442…`), `candidate-binding.txt`, `archive-hash.txt`.

## Deterministic suite (section 2)

Command (one pytest process; the 11 files listed in the task):

```bash
cd /tmp/vsem-exec-030696f/candidate
PYTHONDONTWRITEBYTECODE=1 \
PLAYWRIGHT_BROWSERS_PATH=/tmp/vsem-exec-030696f/pw-browsers \
PYTHONPATH=/tmp/vsem-exec-030696f/candidate:/var/www/admin_bot \
/var/www/admin_bot/venv/bin/python -m pytest -rs -q \
  tests/test_virtual_sim_viewer.py tests/test_virtual_sim_viewer_real_run.py \
  tests/test_virtual_telegram_sim_state.py tests/test_virtual_telegram_sim_vote.py \
  tests/test_virtual_telegram_sim_payments.py tests/test_virtual_telegram_sim_populated.py \
  tests/test_shop_acceptance_virtual_e2e.py tests/test_commercial_path_law13_e2e.py \
  tests/test_virtual_semantic_harness.py tests/test_virtual_semantic_stand.py \
  tests/test_virtual_semantic_live.py
```

- **Collected:** 155 (`logs/pytest-collect.txt`).
- **Result:** **154 passed, 1 skipped** (`logs/pytest-combined-retry.txt`), exit 0.
- **Only skip:** `tests/test_virtual_semantic_live.py::test_live_semantic_virtual_chat` — `ADMINBOT_VIRTUAL_SEMANTIC_LIVE` is not `1`.
- **First attempt:** exit 1, 2 failed/152 passed/1 skipped (`logs/pytest-combined.txt`). Both failures were viewer live-DOM tests with `BrowserType.launch: chromium_headless_shell-1234` missing. I installed Playwright chromium 1234 into `/tmp/vsem-exec-030696f/pw-browsers` only and retried; product files were not changed. The raw failed attempt is preserved.
- **compileall:** exit 0, empty output (`logs/compileall.txt`).
- **git diff --check:** implementation paths (`scripts tests tools docs`) and product paths exit 0; the whole candidate range reports four pre-existing blank-line-at-EOF warnings in earlier evidence files (`logs/diff-check-local.txt`).

## Fixed effect lane (section 3)

The candidate `scripts/run_virtual_semantic_stand.py` does not itself load `ADMINBOT_SEMANTIC_ENV_FILE`; a temporary launcher (`run_with_env.py`) loaded `/var/www/admin_bot/.env` inside the process (never printed/copied). First free attempts failed on the missing loader and then the missing workdir; all attempts are preserved. The successful runs:

| Lane | Run ID | Price | Checks | Result |
|---|---|---|---:|---|
| Free | `vtsim-20261212T025705Z-virtual-semantic-stand-4e10b4` | 0 | 81 | **PASS** |
| Paid | `vtsim-20261212T025724Z-virtual-semantic-stand-1b3a95` | 75 | 90 | **PASS** |

Paid actuals (from `semantic_report.json` / `summary.json`):

- `mute` 3600 → target 11 restricted, all ten send permissions false, finite `until_date`; vote `executed/approved`, 3 yes / 0 no; effect `applied`.
- `media_restrict` 604800 → target 12 restricted, text/polls/previews allowed, all media fields false; finite `until_date`.
- `media_allow` → target 12 member, all ten send permissions true, `until_date` 0.
- Each paid case: confirm `purchased`; invoice payload order equals the just-created order; `pre_checkout_ok=true`; `paid=true`; order `delivered/stars_paid`; ledger credit 75; cumulative ledger balance 225.
- Payment path: real `PreCheckoutQuery` update answered by the product, then a real `successful_payment` Message update consumed by the product handler; no direct `handle_successful_payment` call in the claimed path. Virtual Stars only (`virtual: true`), no real Telegram/Stars.
- **Manifest note:** effect run dirs contain `semantic_report.json` and `transcript.md` written after `run.finish`; `verify_manifest` therefore reports `unexpected_files` for those two files. The five manifest-listed files have no hash/size mismatch. This is a candidate test-support evidence gap, not a product result.

## New L1 phrases with the real product LLM (section 4)

The temporary recorder wraps the real `LLMClient`, records `generate`/`generate_with_metadata`/`generate_background`, and also captures the dedicated-slot L1 raw response made through `LLMClient._post` (no keys or request payloads recorded). It calls the candidate `scripts/run_virtual_semantic.py` for P1/P4/P6 and P5; P1/P2/P3 effects use the candidate `run_continuous_journey()` through the real Dispatcher, panel `sp:ic`, invoice, payment updates, PollAnswer ballots, effect, order and ledger.

### P1 — PASS

Phrase: «Бот, ограничь @u5005 отправлять сообщения на полтора часа» (price 75)

- L1 raw: `request_kind=admin_action`, `action=mute`, `target_username=u5005`, `duration_seconds=5400`.
- Intake raw: `capability=mute`, `duration_seconds=5400`, `target_username=u5005`.
- Preview: `preview`, capability `mute`, duration `5400`, target `5005`, price `75`.
- Real current button: panel token `98d6bd81`, `sp:ic:98d6bd81:324d16c38972`.
- Order `882e9b1cae538ea0fa8d819017af6492`; decoded invoice payload order equals it; `precheckout_ok=true`, `paid=true`.
- Vote: `executed`, yes 3 / no 0, approved true, effect `applied/mute`.
- Target: `restricted`, `until_date=1797051169`, all ten send permissions false.
- Order `delivered/stars_paid`, ledger order sum 75, buyer balance 9925, bot 75. Virtual Stars only.

### P2 — FAIL (blocking semantic/continuous-path mismatch)

Phrase: «Бот, запрети @u6003 присылать фото и видео на двое суток» (price 75)

Expected: `preview`, capability `media_restrict`, duration `172800`, target `6003`, price `75`, then `sp:ic` → payment → vote → effect.

Actual:

- L1 raw: `request_kind=managed_service`, `action=mute`, `match_media="photo,video"`, `target_username=u6003`, `duration_seconds=172800`.
- Intake raw: `capability=media_restrict`, `duration_seconds=172800`, `target_username=u6003` (the semantic parser is correct).
- Product preview: `state=collecting`, `missing=["condition_not_applicable"]`, question «Это условие относится к длительному удалению сообщений; для выбранного действия оно неприменимо.», capability `media_restrict`, duration `172800`, target `6003`, price `null`, **no `sp:ic`**.
- No order, invoice, vote, effect or ledger entry.

The L1 plan's structured `action=mute` + `match_media=photo,video` is carried into the panel's established params; the specialized intake then treats a media filter as a delete-message condition that the selected capability cannot honour. This is a real cross-lane mismatch, not a test-side oracle problem (the intake model's own raw JSON says `media_restrict`).

Failed checks: `p2_media_restrict:preview`, `p2_media_restrict:price`, `p2_media_restrict:confirm_current_token`.

### P3 — FAIL (blocked by P2)

Phrase: «Бот, снова разреши @u6003 отправлять медиа» (price 75, run after P2 in the same continuous journey)

Expected: after P2's shop-origin restriction, `preview`, capability `media_allow`, duration `null`, target `6003`, price `75`, then `sp:ic` → payment → vote → effect.

Actual:

- L1 raw: `request_kind=managed_service`, `action=unmute`, `target_username=u6003`.
- Intake raw: `capability=media_allow`, `duration_seconds=null`, `target_username=u6003`.
- No new preview/`sp:ic`; the open P2 collecting session consumed the turn. No order, invoice, vote, effect or ledger.

Failed checks: `p3_media_allow:preview`, `capability`, `target`, `price`, `confirm_current_token`. P3 cannot be accepted until P2 produces a valid shop-origin restriction.

### P4 — PASS (ambiguity)

Phrase: «Бот, ограничь Тони в отправке сообщений на двадцать минут» (two real «Тони», ids 6101/6102)

- State `collecting`, missing `["target_ambiguous"]`, capability `mute`, duration `1200`.
- Question: «Под это имя подходят несколько участников. Кого именно ты имеешь в виду? Ты назвал: «Тони». Или ответь на его сообщение.»
- No preview, orders 0, invoices 0, balance 0, polls 0. No guessed participant id.

### P5 — PASS (unresolved)

Phrase: «Бот, замуть @u99999 на десять минут»

- State `collecting`, missing `["target_source_unavailable"]`, question «Сейчас не удалось проверить участника. Попробуй позже. Ты назвал: «@u99999». Или ответь на его сообщение.»
- No preview, orders 0, invoices 0, balance 0, polls 0. No guessed id.
- Exact reason is `target_source_unavailable` (the virtual stand has no external identity source for an unknown username), not `target_unresolved`; both are unresolved clarifications. This is reported transparently, not counted as a semantic pass for a different outcome.

### P6 — PASS (free + real cancel)

P1 phrase at price 0, then the real rendered `sp:ix` button:

- Preview: capability `mute`, duration `5400`, target `5005`, price `0`, free true.
- Current cancel token `e0d2fefe`; callback `sp:ix:e0d2fefe`; state `cancelled`.
- Orders 0, invoices 0, balance 0. No charge.

## Negative controls (section 5)

`logs/negative-controls.txt`: **7 passed**.

- Unknown Telegram method: `UnsupportedTelegramMethod` in `test_strict_mode_rejects_unmapped_telegram_methods` and `test_strict_session_models_typing_and_rejects_unknown_method`.
- Ordinary L1 plan: `test_harness_detects_missing_preview_instead_of_passing` produces verdict FAIL as designed.
- Viewer: `test_view_is_read_only_and_rejects_writes`, `test_unknown_and_traversal_paths_are_rejected`, `test_non_loopback_host_is_refused`, `test_telemetry_secrets_in_every_field_never_render` all pass.
- Live viewer check: `/healthz` 200 `scope=local-only`; index 200; effect free/paid, L1 r2 and journey pages 200; POST 405; traversal 404. The failed journey page honestly shows «Не пройдено». Pages contain «СИМУЛЯЦИЯ», «не реальный Telegram», «Семантический прогон: модерация», «виртуально», «Голосование», «Ограничение».

## Secret scan (section 5)

`logs/secret-scan-focused.txt` (our evidence + virtual-semantic sources): **126 text files scanned, 0 `.env` files, 0 value-pattern hits** (`openai_sk`, Telegram bot token, Bearer value, PostgreSQL password DSN, private key block, Google key, AWS key).

`logs/secret-scan.txt` (broad candidate/tests/evidence/logs): 1496 text files, 0 `.env` files; value-pattern hits occur only in pre-existing product test fixtures (fake `sk-…`/Bearer/DSN strings), not in this evidence directory, logs or virtual-semantic sources. No secret value is printed in this directory.

## Evidence layout

```
MANIFEST.json                 structured identity/commands/counts/hashes
MANIFEST.sha256               sha256 of every evidence file except itself
README.md                     this report
candidate-identity.txt        candidate git identity
candidate-diff.txt            changed files and product-path empty proof
candidate-binding.txt         sha256 of changed implementation files
product-identity.txt          VPS product identity
product-diff.txt              empty (sha256 e3b0c442…)
archive-hash.txt              candidate archive hash
logs/                         raw pytest/collect/compile/diff/effect/L1/journey/
                              negative-controls/viewer/secret-scan/manifest-verify
evidence/live-effect-fixed-free/   failed attempt + PASS 81-check run
evidence/live-effect-fixed-paid/   PASS 90-check run
evidence/live-l1-new-p1-p4-p6/     first L1 run (no L1 _post capture; preserved)
evidence/live-l1-new-p1-p4-p6-r2/  authoritative L1 run with raw L1 + intake JSON
evidence/live-l1-new-p5/           P5 unresolved run
evidence/live-journey-new/         continuous P1/P2/P3 run (FAIL, 46 checks)
run_with_env.py, run_l1_recorder.py, run_journey_live.py, secret_scan.py  temporary executor tooling (not candidate/product)
```

## Residual gaps / honest notes

1. **P2/P3 are the blocking outcome.** P2's L1 structured plan conflicts with the specialized intake/media capability; P3 is blocked by P2. No retry was made to turn this semantic failure into a pass.
2. **Effect-run manifest:** `semantic_report.json`/`transcript.md` are written after `run.finish`, so `verify_manifest` reports them as unexpected; the five recorded files themselves hash correctly.
3. **VPS product has pre-existing untracked artifacts.** Tracked worktree is clean; no product file was modified by this executor. The candidate archive/product code overlay was read-only.
4. **P5 reason nuance:** `target_source_unavailable` rather than `target_unresolved`; the outcome is still a clarification with no preview/order/invoice/charge.
5. **No real Telegram/Stars/LLM-provider acceptance is claimed beyond the real configured product LLM calls recorded here.** The virtual Telegram state and Stars economy are simulated by design; the product's L1/intake/payment/vote/effect code is real.
6. **First deterministic attempt** failed only on a missing local Playwright browser binary; the retry after a temp install passed. Both are preserved.

## Reproduce

Use the candidate archive hash above, the product HEAD above, and the commands in `MANIFEST.json`/`logs`. The LLM raw JSON is in the two `llm_raw.json` files and the journey run; no key or `.env` value is present.
