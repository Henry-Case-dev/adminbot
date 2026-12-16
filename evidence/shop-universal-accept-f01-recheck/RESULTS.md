# RESULTS — SHOP-UNIVERSAL-ACCEPT-F01-RECHECK

Кандидат: `d04d56a435767df12dfc498ef97bf93f7f748251` (tree
`b199fae45ac18f1dfc5a1cadf2341784647e5932`, 2.58.352).

## F-01 HTTP/API независимый probe (`checks/f01-http-probe.json`, 17/17)
- V1 chat save op `op-1`: 200, value V1, origin `chat_override`, revision rev1,
  1 новое chat activation event, hash V1 совпал.
- Exact retry same payload/op: 200, same response JSON, same chat token, no new
  revision/event.
- Reload reuse `op-1` V2 + fresh token: 409 `operation_id_conflict`,
  `applied=[]`, value V1, revision rev1, token unchanged, no new revision/event.
- New page op V2: 200, value V2, rev2 != rev1, hash V2 совпал, history retains
  rev1+rev2, global unchanged, other chat isolated.
- Reopen/restart persists V2+history; restore V1 via `/api/prompts/{KEY}/activate`
  applies local V1 and keeps rev1+rev2 in history.
- Global reused op with changed payload: 409 `operation_id_conflict`, global
  stays V2; chat override stays V1.

## Deterministic/pytest/JS counts
| Проверка | Результат |
|---|---|
| `run_combined_seams.py` | 93/93 PASS |
| `run_deterministic_acceptance.py` | 150/150 PASS |
| `f01-http-probe` | 17/17 PASS |
| pytest prompt/API batch (9 files) | 359 passed, 1 failed (`test_prompt_field_audit`, base-identical) |
| pytest checkup batch (6 files) | 163 passed, 4 failed (all base-identical) |
| pytest shop/moderation batch (5 files) | 280 passed |
| Релевантный Python итог | 802 passed, 5 failed; base `ddf0d602`: те же 5 failed |
| JS targeted | node check + new reload test + PVR/save UI tests all OK |
| JS full candidate | 155 total, 135 passed, 20 failed |
| JS full base `ddf0d602` | 154 total, 132 passed, 22 failed; candidate-only failures 0 |

## Real-model (`real-model/acceptance-summary.json`, 2 accepted cases, 10/10 checks)
- `f01_prompt_reload_checkup_real` (attempt3): PASS 6/6, 1 LLM call. HTTP V1 save,
  idempotent retry, 409 conflict on reused op+V2 no write, new op applies V2;
  real CheckupService system begins with saved V2 (`prompt_source=chat`,
  `prompt_layer=chat`, hash matched, `withheld=false`), real model answer
  contains `F01_REAL_RELOAD_V2_OK` (362 chars).
- `checkup_saved_prompt_real` (attempt1): PASS 4/4, 1 LLM call. Effective saved
  global checkup prompt 2728 chars ≠ factory 3462 resolved as global; system
  begins with saved prompt verbatim; telemetry hash matched; answer substantive.
- Preserved failed attempts: attempt1 F-01 case ERROR before LLM call
  (`Directory 'web' does not exist` harness cwd), checkup case PASS 4/4;
  attempt2 F-01 case FAIL 4/6 due harness wrong prompt key (F-01 HTTP checks all
  passed), 1 LLM call. Attempt3 PASS 6/6, 1 LLM call.
- Total all attempts: 3 LLM-call events; accepted composition 2 events.
- Model: `nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored`.

## Live
`python3 -m tools.telegram_e2e.gateway_cli --mode local status` → exit 5,
`ok=false`, `error.code=network_unavailable`, `details.reason=runner_unreachable`.
Live actions not performed; checklist in `live/telegram-gateway-status.json`.
