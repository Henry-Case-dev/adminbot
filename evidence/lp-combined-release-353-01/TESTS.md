# TESTS — LP-COMBINED-RELEASE-353-01 (2.58.353)

Python: `/scratch/oc-abvenv312/bin/python` (3.12.16), pytest 9.2.0; Node 22.24.
Все команды выполнялись из корня worktree; логи — в `checks/`.

| Срез | Команда/объём | Результат | Лог |
|---|---|---|---|
| version contract | `tests.version_contract.assert_version_contract()` + `declared_version()` | **APP_VERSION 2.58.353, declared 2.58.353, VERSION_CONTRACT_OK** | `checks/version-import-smoke.txt` |
| import/schema/factory smoke | импорт `config.settings`, `services.database`, `services.shop_store`, `services.prompt_registry`; `seal_integrity()` | **APP_VERSION 2.58.353 / migration_max 65 / shop_schema 56 / factory_set 1ade908a92cc / seal_integrity {} / IMPORT_OK** | `checks/version-import-smoke.txt` |
| prompt audit/pin | `pytest -q tests/test_evol018_prompt_audit.py` | **12 passed**; `402 files / 96 candidates / 94 closed / 2 allowlist / 0 outside` (промпты/fingerprint не менялись; +1 non-prompt gate module) | `checks/prompt-audit.txt` |
| P0 vote integrity | `pytest -q tests/test_p0_vote_integrity_audit_01.py` | **24 passed** | `checks/vote-integrity-24.txt` |
| memory archive cap OFF | `pytest -q tests/test_p0_experience_archive_cap_off.py` | **2 passed** | `checks/memory-cap-2.txt` |
| vote/lifecycle/store/durable broad | adaptive, lifecycle, handlers, single-rule, store, write-contention, effects, pin-gate, result-delivery, native-notification, P0AB recovery/reconcile, timers/policy | **257 passed** | `checks/vote-broad.txt` |
| T01 focused | `pytest -q tests/test_shop_vote_active_deadline_t01_fix_01.py` | **4 passed** | `checks/t01-focused.txt` |
| T01 broad | shop panel/dynamic/checkout/visual/web/vote/moderation/UX/acceptance suite | **611 passed** | `checks/t01-broad.txt` |
| P0D focused | P0D duplication, direct_chat, RLR, smart_cache, phrases, prompt/checkup/static suite | **417 passed** | `checks/p0d-focused.txt` |
| F01 prompt suite | focused 4 + PVR backend/state, prompt inheritance, conflict no-write, audit, versioning, readback, migrations, prompt truth | **190 passed** | `checks/f01-prompt.txt` |
| F01 JS | `node --check web/app.js`; reload contract; version card | **NODE_CHECK_OK; PVR reload OK; PVR-S4-CARD-OK** | `checks/f01-js.txt`, `checks/compile-node-diff.txt` |
| combined slices | LP combined integration/residual, checkup tools, dream, vision, watchdog, latency, backup single-copy, sqlite gate/stress | **129 passed** | `checks/combined-slices.txt` |
| F8 registry | `pytest -q tests/test_round1025_f8_registry.py` | **20 passed, 9 failed** — все 9 base-identical на `905eb294d`; meta-provenance проходит | `checks/f8-registry.txt`, `checks/f8-base-identical.txt`, `checks/f8-meta.txt` |
| compileall | `compileall -q services handlers config web tools scripts tests` | **exit 0** | `checks/compile-node-diff.txt` |
| node/JS/targeted + diff check | node check, JS markers, `git diff --check` | **OK / exit 0** | `checks/compile-node-diff.txt` |

Пояснение к 9 failed `test_round1025_f8_registry.py`: существующее
base-identical расхождение param-registry артефактов/ожиданий, не связанное с
version/vote/docs изменениями; на чистом архиве базы `905eb294d` те же 9
тестов падают идентично (`checks/f8-base-identical.txt`), meta-provenance
проходит. Тесты не ослаблялись.
