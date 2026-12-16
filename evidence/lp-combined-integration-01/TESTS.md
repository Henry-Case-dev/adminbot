# TESTS — combined candidate `239d43f84ac2464989c8c8cda3bcade3f0c764ae`

Python: `/scratch/oc-abvenv312/bin/python` (3.12.16), pytest 9.2.0; Node 22.24.
Все команды выполнялись из корня worktree; логи — в `checks/`.

| Срез | Команда/объём | Результат | Лог |
|---|---|---|---|
| P0 new (AB/C/D/E) | `test_p0ab_*`, `test_p0c_*`, `test_p0d_*`, `test_p0e_*` | **78 passed** | `checks/p0-new.txt` |
| P0AB targeted | 20 файлов из approved P0AB README (vote lifecycle/store/panel/durable/moderation) | **405 passed** | `checks/p0ab-targeted.txt` |
| P0/LLM/latency focused | P0AB/C/D/E new + latency + llm_client/lifecycle/transport + summary supervisor + model_role + probe | **331 passed, 2 failed** (base-identical) | `checks/p0-llm-batch.txt` |
| P0D scoped/related clean | 17 файлов direct_chat/smart_cache/RLR/P0D/target/concurrency/fallback | **491 passed** | `checks/p0d-scoped-clean.txt` |
| P0E experience | 14 approved experience файлов | **222 passed** | `checks/p0e-experience.txt` |
| P0E vision | 13 approved vision файлов | **269 passed, 38 skipped** | `checks/p0e-vision.txt` |
| Vision+SQLite+P0 new combined | vision/sqlite gate/stress/P0AB/C/D/E new | **420 passed, 38 skipped** | `checks/vision-sqlite-p0new.txt` |
| Shop checkout UX + fixes targeted | shop UX new, prompt lib new, watchdog new, vision new, dream new, checkup tools new, sqlite gate/stress, backup snapshot | **129 passed** | `checks/fixes-targeted.txt` |
| Shop broad | `tests/test_shop*.py` | **2326 passed, 0 failed** | `checks/shop-broad.txt` |
| Moderation + schema/prompt migrations | `tests/test_moderation*.py`, combined schema tests, prompt migrations | **580 passed, 5 failed** (base-identical) | `checks/moderation-prompt-migration.txt` |
| Direct/RLR/prompt/checkup broad | `tests/test_direct_*.py tests/test_rlr_*.py tests/test_prompt_*.py tests/test_checkup*.py test_evol018_prompt_audit test_smart_p0_checkup test_prompt_library_inheritance` | **1130 passed, 15 failed** (base-identical) | `checks/direct-prompt-checkup.txt` |
| Prompt parity | prompt baseline/versioning/history/PVR/checkup/audit/migrations/inheritance | **326 passed, 6 failed, 1 skipped** (base-identical) | `checks/prompt-parity.txt` |
| Prompt audit | `tests/test_evol018_prompt_audit.py` | **12 passed** | `checks/prompt-audit.txt` |
| Backup suite | 18 файлов backup/retention/schema/memory/migrations | **429 passed** | `checks/backup-suite.txt` |
| Watchdog targeted | 11 файлов watchdog/incidents/migrations/task-event | **231 passed, 2 failed** (base-identical BOM AST) | `checks/watchdog-targeted.txt` |
| Dream suite | 14 файлов dream/deep sleep/feature gates/memory/self facts | **349 passed** | `checks/dream-suite.txt` |
| Checkup tools | 16 файлов checkup/diagnostic/evidence/tool schema/self-code | **558 passed** | `checks/checkup-tools.txt` |
| Universal/residual/self-code | agency/scope/media/params/self-code/residual/price display | **239 passed** | `checks/universal-residual.txt` |
| SQLite+web+schema combined | gate/stress/write contention/web prompts/combined schema | **24 passed** | `checks/sqlite-web-schema.txt` |
| Sense latency experience | `test_mca16_experience_block_a_round1039.py -k not graph_facts` | **21 passed** | `checks/experience-latency.txt` |
| Combined schema unit | `tests/test_lp_combined_integration_01.py` | **2 passed** | `checks/schema-combined.txt` |
| Schema rollback/smoke | old P0 2.58.351 code on v65/shop56 DB; combined migration check | **OLD_CODE_INIT_OK**; old reads shop OK | `checks/schema-migration-rollback.txt` |
| JS full | все `tests/js/*.js` | **134 passed / 20 failed**, все 20 — base-identical subset | `checks/js-all.txt` |
| JS targeted | shop lifecycle + prompt version card + PVR UI state + shop/prompt/speech/meme/w4/soul UI | **OK** (`SHOP-CHECKOUT-LIFECYCLE-UX-OK`, `PVR-S4-CARD-OK`, `PVR-UI-STATE-OK`, …) | `checks/js-targeted.txt` |
| Node check | `node --check web/app.js` | **OK** | `checks/node-check.txt`, `checks/js-targeted.txt` |
| compileall | `compileall -q services handlers config web tools scripts tests` | **exit 0** | `checks/compileall.txt` |
| import/version/schema/factory smoke | импорт модулей; версия/schema/seal_integrity | **2.58.351 / max migration 65 / shop 56 / factory 1ade908a92cc / seal_integrity {} / IMPORT_OK** | `checks/import-smoke.txt` |
| diff check | `git diff --check 03cfcb3cd..HEAD -- . :!evidence :!plans` | **exit 0**; в owner input из P0 release есть исторические trailing spaces, файл не менялся | `checks/diff-check.txt` |

Кандидат-специфичных падений не обнаружено; все перечисленные failed node id
совпадают с base-identical списками в `BASE-FAILURES.md`.
