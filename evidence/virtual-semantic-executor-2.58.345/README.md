# VIRTUAL-SEMANTIC-01 — independent executor re-run on deployed 2.58.345

- **Task:** VIRTUAL-SEMANTIC-01, independent P1–P6 + continuous journey on the deployed product.
- **Executor:** authorized independent non-authoring test executor (did not write/fix the candidate or product).
- **Date:** 2026-12-12.
- **Overall verdict:** **FAIL** — P2 `media_restrict` still fails on the deployed fix because the real L1 plan emitted `match_media="photo_video"` (underscore), which deployed 2.58.345 does not normalize; P3 is blocked by P2. P1/P4/P5/P6 and all required negative controls pass.
- **Deployed product:** `/var/www/admin_bot` VPS `192.255.209.205`, HEAD `d9cb8afbd428fc7118957be5d1515d32230c1bcb` (tree `a1193eb28290ae7597562d2572fb0d90699128d3`), branch `release/2.58.345-combined`, version **2.58.345**, health `{"status":"ok","version":"2.58.345"}`, `PRAGMA user_version=63`, `SHOP_SCHEMA_VERSION=54`, tracked worktree clean before and after. The `42cdb6dec` object is absent in the VPS shallow clone; the deployed `services/shop_moderation_intent.py` sha256 `648fc7a2…` equals the file at candidate fix commit `42cdb6dec`.
- **Harness candidate:** code `030696fc8eab0a359cfa241ba7996f1ef2b79648` (tree `27251ff7982c8d66094695dc942ec329534fd6fd`), archive sha256 `16b7c6c8850b1d8e2dac12ca7e54cf3b0866592ca31bd6dbdae859f484a2ee2b`, evidence commit `65eb4982a` still resolves (tree `9dd82b1d…`; `030696fc8..65eb4982a` is evidence-only). The worktree itself was observed at `7bbb63b6f` on branch `moderation-media-condition` (Builder's fix `42cdb6dec` plus evidence on top), clean; the executor did not modify it. The harness copy used is from `030696fc8`, and its source hashes match.
- **Model:** `deepseek/deepseek-v4.1-flash-1017-uncensored` via `nano-gpt.com` (no key recorded).
- **Product code guard:** every authoritative wrapper aborts unless `services`/`shop_moderation_intent` resolve under `/var/www/admin_bot` and `APP_VERSION == "2.58.345"`. Each raw run records `product_binding` with the deployed intent sha256 `648fc7a2…`.

## Section results

| Section | Result | Note |
|---|---|---|
| Deployed identity/version/health/schema | **PASS** | SHA/tree/version/health 200/schema 63/54; tracked clean |
| Harness copy + binding | **PASS** | 030696fc8 source hashes match; harness-only overlay; hard product guard |
| P1 regression (mute 5400/5005, effect) | **PASS** | 32/32 journey checks; preview/payment/vote/effect/ledger |
| P1 price 0 + real `sp:ix` cancel | **PASS** | preview price 0, token `2ceb2fcb`, cancelled, 0 orders/invoices/balance |
| P2 `media_restrict` 172800/6003 | **FAIL** | real L1 `match_media="photo_video"` → `condition_not_applicable`; no `sp:ic`/payment/vote/effect |
| P3 `media_allow` after P2 | **FAIL** | blocked by P2; open P2 collecting session consumed the turn |
| P4 ambiguous «Тони» 6101/6102 | **PASS** | `target_ambiguous`, no preview/order/invoice/balance |
| P5 unresolved `@u99999` | **PASS** | `target_source_unavailable`, no preview/order/invoice/balance |
| Negative controls | **PASS** | 7/7 deployed `build_intent` predicates; 2 strict unknown-method tests |
| Evidence/secret scan | **PASS** | 101 text files, 0 `.env`, 0 secret-value hits |

## P1 — PASS (continuous journey, price 75)

Phrase: «Бот, ограничь @u5005 отправлять сообщения на полтора часа»

- L1 raw: `action=mute`, `target_username=u5005`, `duration_seconds=5400`, `match_media=""`.
- Intake raw: `capability=mute`, `duration_seconds=5400`, `target_username=u5005`.
- Preview: `state=preview`, `mute`, `5400`, target `5005`, price `75`.
- Real current button: panel token `2ab50ea6`, `sp:ic:2ab50ea6:430d336ff953`.
- Order `d57f2cdc77efd0984ddc5ab978119070`; decoded invoice payload order equals it; `precheckout_ok=true`, `paid=true`.
- Vote: `executed`, yes 3 / no 0, approved true, effect `applied/mute`.
- Target `restricted`, `until_date=1797061372`, all ten send permissions false.
- Order `delivered/stars_paid`, ledger order sum 75, buyer balance 9925, bot 75. Virtual Stars only.
- P1 at price 0: preview `mute/5400/5005`, free true; real `sp:ix:2ceb2fcb` → `cancelled`; 0 orders/invoices/balance.

## P2 — FAIL (blocking semantic/continuous-path mismatch)

Phrase: «Бот, запрети @u6003 присылать фото и видео на двое суток» (expected price 75)

Expected: `preview`, `media_restrict`, duration `172800`, target `6003`, price `75`, then current `sp:ic` → invoice → PreCheckoutQuery → successful_payment → PollAnswer 3/0 → effect (media false, text allowed, finite `until_date`) → order delivered/stars_paid → ledger 75.

Actual (authoritative run `vtsim-20261212T055251Z-semantic-populated-virtual-chat-2ad5de`):

- L1 raw: `request_kind=admin_action`, `action=mute`, **`match_media="photo_video"`**, `target_username=u6003`, `duration_seconds=172800`.
- Intake raw: `capability=media_restrict`, `duration_seconds=172800`, `target_username=u6003` (the specialized parser is correct).
- Product preview: `state=collecting`, `missing=["condition_not_applicable"]`, question «Это условие относится к длительному удалению сообщений; для выбранного действия оно неприменимо.», capability `media_restrict`, duration `172800`, target `6003`, price `null`, **no `sp:ic`**.
- No order, invoice, payment, vote, effect or ledger entry.
- Failed checks: `p2_media_restrict:preview`, `p2_media_restrict:price`, `p2_media_restrict:confirm_current_token`.

**Mechanism:** deployed `_media_restrict_covers_filter` splits `match_media` on comma/space and accepts only known kinds. `"photo_video"` is a single unknown token; the filter is not absorbed, so `build_intent` returns `condition_not_applicable`. The negative control `media_restrict_underscore_photo_video_still_rejected` reproduces the same behavior directly against deployed `build_intent`. This is a real semantic failure of the required P2 path, not a test-oracle problem.

## P3 — FAIL (blocked by P2)

Phrase: «Бот, снова разреши @u6003 отправлять медиа» (price 75, same continuous stack after P2)

- L1 raw: `action=unmute`, `target_username=u6003`; intake raw: `capability=media_allow`, `duration_seconds=null`, `target_username=u6003`.
- No new preview/`sp:ic`; the open P2 collecting session consumed the turn. No order, invoice, payment, vote, effect or ledger.
- Failed checks: `p3_media_allow:preview`, `capability`, `target`, `price`, `confirm_current_token`. P3 cannot be accepted until P2 produces a valid shop-origin media restriction.

## P4 — PASS (ambiguity)

Phrase: «Бот, ограничь Тони в отправке сообщений на двадцать минут» (two «Тони», ids 6101/6102)

- State `collecting`, missing `["target_ambiguous"]`, capability `mute`, duration `1200`.
- Question: «Под это имя подходят несколько участников. Кого именно ты имеешь в виду? Ты назвал: «Тони». Или ответь на его сообщение.»
- No preview, orders 0, invoices 0, balance 0, polls 0; no guessed id.

## P5 — PASS (unresolved)

Phrase: «Бот, замуть @u99999 на десять минут»

- State `collecting`, missing `["target_source_unavailable"]`, question «Сейчас не удалось проверить участника. Попробуй позже. Ты назвал: «@u99999». Или ответь на его сообщение.»
- No preview, orders 0, invoices 0, balance 0, polls 0; no guessed id.

## P6 — PASS (free + real cancel)

P1 phrase at price 0, then the real rendered `sp:ix`:

- Preview `mute`, duration `5400`, target `5005`, price `0`, free true.
- Current cancel token `2ceb2fcb`; state `cancelled`; orders 0, invoices 0, balance 0. No charge.

## Negative controls (deployed product)

`logs/negative-controls-deployed.txt` — **7/7 PASS** against deployed `build_intent`:

1. `media_restrict` + `text` filter → `condition_not_applicable`.
2. `media_restrict` + unknown filter → `condition_not_applicable`.
3. Plain mute → capability `mute`, no `match_media`, unchanged.
4. `delete_new_messages` → keeps `match_media="photo"` and `cadence=2`.
5. `media_restrict` + `"photo,video"` → absorbed (`match_media=""`).
6. Finite mute + `"photo,video"` → normalized to `media_restrict`.
7. `media_restrict` + `"photo_video"` → still `condition_not_applicable` (this is the P2 gap; the predicate passes because it documents the current contract, not because P2 passed).

Strict unknown Telegram method: `tests/test_virtual_telegram_sim_state.py::test_strict_mode_rejects_unmapped_telegram_methods` and `tests/test_virtual_semantic_stand.py::test_strict_session_models_typing_and_rejects_unknown_method` — **2 passed**.

## Setup errors (preserved, not counted)

The first attempts were invalid for the deployed-product verdict and are preserved under `evidence/setup-errors/` and `logs/setup-errors/`:

1. Initial `PYTHONPATH=candidate:product` loaded the candidate's embedded old product tree (2.58.344 pre-fix). Those runs are setup errors, not deployed-product evidence.
2. The first harness overlay included `tools/__init__.py`, which shadowed product `tools` and failed imports before any model run.
3. Authoritative runs use a harness-only overlay (`scripts`, `tests`, `conftest.py`) with `PYTHONPATH=harness:/var/www/admin_bot`, plus a hard guard on product path/version. P2 was not retried after the authoritative semantic failure.

## Evidence layout

```
MANIFEST.json / MANIFEST.sha256 / README.md
deployed-identity.txt          deployed SHA/tree/branch/version/health/schema/hashes
harness-copy.txt               harness source hashes, overlay, product binding
logs/                          raw L1/journey/negative/manifest-verify/secret-scan
logs/setup-errors/             preserved invalid setup attempts
evidence/live-l1-new-p1-p4-p6/ P1 preview price 0, P4 ambiguity, P6 cancel
evidence/live-l1-new-p5/       P5 unresolved
evidence/live-journey-new/     continuous P1/P2/P3, 46 checks, FAIL
evidence/setup-errors/         preserved invalid-run directories
run_with_env.py, run_l1_recorder.py, run_journey_live.py,
negative_controls_deployed.py, secret_scan.py   temporary executor tooling
```

## Residual gaps / honest notes

1. **P2 is the blocking outcome.** The deployed fix handles comma/space media filters (`photo,video`) but not the real L1 output `photo_video`. P3 is blocked by P2.
2. **Candidate worktree drift.** The worktree is now `7bbb63b6f` on `moderation-media-condition` (Builder's fix), not `65eb4982a`; the harness copy is still exactly `030696fc8` by source hashes/archive. The executor did not modify the worktree.
3. **Shallow product clone** lacks the `42cdb6dec` object; binding is by deployed intent sha256 matching that commit, version, subject and health.
4. **P5 reason** is `target_source_unavailable`, not `target_unresolved`; still an unresolved clarification with no preview/order/invoice/charge.
5. **No real Telegram/Stars** were used; virtual Telegram/Stars are independent test state. Real product LLM calls only.
6. **Secret scan:** 101 text files, 0 `.env`, 0 value-pattern hits; no key/token/cookie is recorded.
