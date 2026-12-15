# Проверки combined candidate `ca37352bb` (2.58.351)

Runtime: `/scratch/oc-abvenv312/bin/python` (CPython 3.12.16, pytest 9.2.0),
Node.js v22.24.0. Все Python-запуски — с `PYTHONDONTWRITEBYTECODE=1` и
`-p no:cacheprovider`; P0D/часть direct — также `ADMINBOT_SKIP_DOTENV=1`.
Логи — в `checks/*.txt`.

## Сводка результатов

| Набор | Команда/состав | Результат | Лог |
|---|---|---|---|
| P0AB targeted (A/B/F + vote lifecycle/panel) | 20 файлов из `evidence/p0ab-.../README.md` | **405 passed** (108.72s) | `checks/p0ab-targeted.txt` |
| P0AB moderation/shop extras | 9 файлов (intent/intake/prod-fix/reservation/admin-rights/reverse/owner-free/core/durable) | **348 passed** (34.34s) | `checks/p0ab-moderation-shop-extras.txt` |
| P0AB F01 schema/vote upgrade | 2 теста `test_p0ab_durable_moderation_recovery.py` | **2 passed** | `checks/p0ab-f01-schema.txt` |
| P0AB B stress (realistic DB + concurrent callback) | `benchmark_reconcile.py --delivered 4000 --events 10 --idem 10 --executing 80 --ticks 8` | base tick med **327.5ms** max **355.0ms**, loop gap max **355.5ms**, callback max **354.1ms**; candidate tick med **3.47ms** max **12.33ms**, loop gap max **5.97ms**, callback max **3.18ms**; all 40 terminal delivered | `checks/p0ab-benchmark-base.json`, `checks/p0ab-benchmark-candidate.json`, `.stderr` |
| P0C new | `tests/test_p0c_provider_routing_recovery.py` | **26 passed** (3.81s) | `checks/p0c-new.txt` |
| P0C extended | p0c + llm_client/circuit/probe + model_role/task/connections/compatibility + status/webapp_status/status_service + embed fallback + completion metadata + direct_chat + exp_e trunc/lag + summary supervisor asap41/wave8 + hotfix logging + sxr_i2 stream + embed identity/meta/asap5/asap6 + webapp_api (24 files) | **818 passed** (91.53s) | `checks/p0c-extended.txt` |
| P0C moderation/vote | p0c + single_rule_votes + vote_policy + moderation_production_fix | **114 passed** (16.89s) | `checks/p0c-moderation113.txt` |
| P0C embedding | `test_embedding_control_plane_asap4.py` + `test_p0_embed_503_failover.py` | **85 passed, 3 failed** (same 3 on base, см. BASE-FAILURES) | `checks/p0c-embedding85.txt` |
| P0D dedicated (D01/dedup) | `tests/test_p0d_reply_duplication_quality.py` | **4 passed** (9.38s) | `checks/p0d-single.txt` |
| P0D scoped related | 11 файлов из `evidence/p0d-.../checks/test_runs_summary.txt` | **313 passed** (41.74s) | `checks/p0d-scoped.txt` |
| P0D related clean | 6 файлов direct/smartmodule/rlr/semantic | **178 passed** (6.99s) | `checks/p0d-related-clean.txt` |
| P0D known untouched fallback file | `tests/test_direct_fallback_recompose_asap32.py` | **5 failed, 3 passed**; same 5 on base | `checks/p0d-fallback-recompose.txt`, `checks/base-embed-direct-fallback.txt` |
| P0D visual package integrity | `sha256sum -c SHA256SUMS` в `evidence/p0d-reply-duplication-quality-visual` | **OK** (all files); продуктовые SHA256 direct_chat_service/response_freshness/smart_cache/smartmodule_phrases совпадают с `identity.json` P0D | `checks/p0d-visual-sha256.txt`, `checks/p0d-product-sha256.txt` |
| P0E experience | 14 файлов из approved report command | **222 passed** (57.52s) | `checks/p0e-experience.txt` |
| P0E vision | 13 файлов из approved report command | **269 passed, 38 skipped** (51.83s) | `checks/p0e-vision.txt` |
| P0E new tests | `tests/test_p0e_experience_vision_01.py` | **9 passed** (2.96s) | `checks/p0e-new9.txt` |
| Prompt/version contract | prompt audit/versioning/field/baseline/p0 prompts/migrations | **129 passed, 2 failed** (both base-identical) | `checks/prompt-contract.txt`, `checks/base-prompt-contract.txt` |
| Broad shop+moderation | `tests/test_shop_*.py tests/test_moderation*.py` (all matching) | **2585 passed, 6 failed** (332s); base same 6 | `checks/broad-shop-moderation.txt`, `checks/base-broad-shop-moderation.txt` |
| Broad direct/RLR/smart | `test_direct*.py test_rlr*.py test_smart_cache*.py test_smartmodule*.py test_p0d*.py ...` | **1000 passed, 11 failed** (124.7s); base same 11 + 5 new tests | `checks/broad-direct-rlr.txt`, `checks/base-broad-direct-rlr.txt` |
| Broad LLM/status/web | `test_status*.py test_webapp*.py test_llm*.py test_model_*.py test_embed*.py test_selfdiag*.py ...` | **2404 passed, 109 failed** (310.5s); base **2400 passed, 113 failed**; candidate-only failures = **0** | `checks/broad-llm-status-web.txt`, `checks/base-broad-llm-status-web.txt` |
| Known misc baseline failures | 6 node ids из P0C baseline list | candidate **6 failed**; base **6 failed** | `checks/candidate-misc-known-failures.txt`, `checks/base-misc-known-failures.txt` |
| JS tests | все `tests/js/*.js` по отдельности | **129 pass / 23 fail**; base **127 pass / 25 fail**; candidate failures — подмножество base, candidate-only = 0 | `checks/js-tests.txt`, `checks/base-js-tests.txt` |
| Node syntax | `node --check web/app.js` | OK | `checks/node-check.txt` |
| Compileall | `python -m compileall -q services config handlers web bot.py manage.py tools scripts tests` | exit 0 | `checks/compileall.txt` |
| Import/smoke | импорт ключевых модулей + `assert_version_contract` + версия/схема/печати | OK: `2.58.351`, shop 56, factory `487057e586e7` | `checks/import-smoke.txt` |
| Diff hygiene | `git diff --check 4e3eee74f..HEAD -- . ':!evidence/**'` | exit 0 | `checks/diff-check.txt` |

## Команды (ключевые)

```bash
PY=/scratch/oc-abvenv312/bin/python
cd /scratch/worktrees/b09e23f3a1543f6e/P0-RELEASE-INTEGRATION-01

# P0AB targeted 405
$PY -m pytest -q -p no:cacheprovider \
  tests/test_p0ab_durable_moderation_recovery.py tests/test_p0ab_reconcile_performance.py \
  tests/test_shop_vote_lifecycle.py tests/test_shop_vote_lifecycle_adaptive.py \
  tests/test_shop_vote_result_delivery.py tests/test_shop_vote_native_notification.py \
  tests/test_shop_vote_pin_gate.py tests/test_shop_vote_effects.py \
  tests/test_shop_vote_periodic_obligation.py tests/test_shop_vote_write_contention.py \
  tests/test_shop_vote_store.py tests/test_shop_single_rule_votes.py \
  tests/test_vote_simulation_acceptance.py tests/test_shop_durable.py \
  tests/test_moderation_production_fix.py tests/test_moderation_reservation_ownership.py \
  tests/test_shop_votes_handlers.py tests/test_shop_panel.py \
  tests/test_shop_release_258297.py tests/test_shop_release_258298.py --disable-warnings

# P0C new / moderation / embedding / extended — см. TESTS.md таблицу и checks/;
# extended exact file list:
$PY -m pytest -q -p no:cacheprovider \
  tests/test_p0c_provider_routing_recovery.py tests/test_llm_client.py \
  tests/test_llm_circuit_breaker.py tests/test_llm_probe_routing.py \
  tests/test_model_role_routing.py tests/test_model_task_routing.py \
  tests/test_model_connections.py tests/test_model_provider_compatibility.py \
  tests/test_status_service.py tests/test_webapp_status_control.py \
  tests/test_embed_fallback_slots_routing.py tests/test_llm_completion_metadata_ur18.py \
  tests/test_direct_chat.py tests/test_exp_e_trunc_lag_amendment.py \
  tests/test_exp_e_lag_scheduling.py tests/test_summary_supervisor_asap41.py \
  tests/test_summary_wave8_supervisor_runs_asap41.py tests/test_hotfix_round1025_logging.py \
  tests/test_sxr_i2_fresh_stream_drain.py tests/test_embed_identity_compat.py \
  tests/test_embed_meta_wire.py tests/test_asap5_embedding_identity.py \
  tests/test_asap6_embedding_generations.py tests/test_webapp_api.py

# P0E experience/vision — точные команды в evidence/p0e-experience-vision-01/report.md
$PY -m pytest -q -p no:cacheprovider tests/test_p0e_experience_vision_01.py

# P0AB benchmark
PYTHONPATH=. $PY evidence/p0ab-durable-moderation-reconciliation-01/scripts/benchmark_reconcile.py \
  --label candidate --delivered 4000 --events 10 --idem 10 --executing 80 --ticks 8
# base: тот же скрипт с PYTHONPATH=/tmp/opencode/p0-release-base (git archive базы, затем удалён)
```

Примечание: P0C/P0D/P0E-логи в `checks/` — фактические прогоны combined
candidate; точные результаты P0C/P0D/P0E approved-веток сохранены в их
собственных evidence-каталогах (включены merge-коммитами). Наши прогоны
P0E совпали с approved (`222 passed`, `269 passed/38 skipped`, `9 passed`), P0D
(`4/313/178 passed`), P0C new (`26 passed`), P0AB targeted (`405 passed`).
