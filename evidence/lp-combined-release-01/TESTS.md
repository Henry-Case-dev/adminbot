> Исторический прогон версии 2.58.352; актуальные проверки 2.58.353 — `evidence/lp-combined-release-353-01/TESTS.md`.

# TESTS — LP-COMBINED-RELEASE-01 (2.58.352)

Python: `/scratch/oc-abvenv312/bin/python` (3.12.16), pytest 9.2.0; Node 22.24.
Команды выполнялись из корня worktree; логи — в `checks/`.

| Срез | Команда/объём | Результат | Лог |
|---|---|---|---|
| version contract | `tests.version_contract.assert_version_contract()` + `declared_version()` | **APP_VERSION 2.58.352, declared 2.58.352, VERSION_CONTRACT_OK** | `checks/version-import-smoke.txt` |
| import/schema/factory smoke | импорт `config.settings`, `services.database`, `services.shop_store`, `services.prompt_registry`; `seal_integrity()` | **APP_VERSION 2.58.352 / migration_max 65 / shop_schema 56 / factory_set 1ade908a92cc / seal_integrity {} / IMPORT_OK** | `checks/version-import-smoke.txt` |
| prompt audit/pin | `pytest -q tests/test_evol018_prompt_audit.py` | **12 passed** | `checks/prompt-audit.txt` |
| selected schema/prompt/version tests | `test_evol018_prompt_audit`, `test_lp_combined_integration_01`, `test_prompt_library_inheritance_01`, `test_release_manifest`, `test_prompt_versioning_enforcement`, `test_prompt_migrations`, `test_deploy_identity_d4c`, `test_round1025_f8_registry::TestRegistry::test_meta_provenance` | **133 passed** | `checks/selected-tests-clean.txt` |
| full selected set incl f8 registry | те же + весь `test_round1025_f8_registry.py` | **152 passed, 9 failed** — все 9 в untouched param-registry artifacts/контрактах (`test_round1025_f8_registry.py`), version-meta test проходит; входные файлы и тест идентичны базе | `checks/selected-tests.txt`, `checks/base-scope-check.txt` |
| compileall | `compileall -q services handlers config web tools scripts tests` | **exit 0** | `checks/compile-node-diff.txt` |
| node | `node --check web/app.js`; `node tests/js/shop_checkout_lifecycle_ux_test.js`; `node tests/js/prompt_version_card_test.js` | **NODE_CHECK_OK; SHOP-CHECKOUT-LIFECYCLE-UX-OK; SHOP-CHECKOUT-LIFECYCLE-CANCEL-OK; PVR-S4-CARD-OK** | `checks/compile-node-diff.txt` |
| diff check | `git diff --check d8c94e787 -- .` | **exit 0** | `checks/compile-node-diff.txt` |
| product scope | `git diff --name-status d8c94e787 ddf0d6024 -- . ':!evidence'`; `git diff --stat ... -- services/ handlers/ web/ tools/ scripts/ bot.py manage.py` | только `CHANGELOG.md`, `README.md`, `config/settings.py` (1/1 строка), `plans/docs/param-registry-round1025.meta.md`; поведенческие пути пусты | `checks/product-scope-check.txt`, `checks/base-scope-check.txt` |

Пояснение к 9 failed `test_round1025_f8_registry.py`: это существующее
расхождение артефактов каталога параметров (`param_catalog` 703/361 против
зафиксированных 703/302, устаревшая screen-map), не связанное с bump версии.
Ни один из входных файлов этих проверок не изменялся относительно базы
(`checks/base-scope-check.txt`: пустой diff); version-meta test
(`assert APP_VERSION in meta`) проходит. Тесты не ослаблялись.
