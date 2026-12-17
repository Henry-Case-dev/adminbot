> Исторический пакет версии 2.58.352 (combined release candidate до выделения срочного hotfix 2.58.352); актуальный combined-релиз — 2.58.353 в `evidence/lp-combined-release-353-01/`. Ниже сохранены исходные проверки и идентичность того кандидата.

# LP-COMBINED-RELEASE-01 — release candidate 2.58.352

Release-ветка `release/2.58.352-lp` от базы
`d8c94e7874846f34c48ed346d135c84d5484f9ae` (combined integration product
`239d43f84` + evidence/review). Устранён blocker ревью по version collision:
`2.58.351` сохранён как история развёрнутого P0, текущая версия поднята до
**2.58.352**. Поведенческий код, промпты, схема и тесты не изменялись —
только версия, документация и evidence. Production deploy/restart/writes,
`AGENTS.md` и `plans/workflow.db` не затрагивались.

| | |
|---|---|
| Base | `d8c94e7874846f34c48ed346d135c84d5484f9ae` |
| Product candidate | **`ddf0d602426cec6d2bb9775478c6ab9d6f2a12ab`** |
| Release branch | `release/2.58.352-lp` |
| APP_VERSION | **2.58.352** |
| Schema | global `PRAGMA user_version` **65** (additive `mca_incidents.job_evidence_json`), additive shop schema **56** |
| Prompt identity | `FACTORY_SET_SHA256_12 1ade908a92cc`, `seal_integrity {}`, `shop-moderation-intent-10`, `shop-moderation-edit-intent-06`; prompt audit `401/96/94/2/0` |
| Rollback | code-only на `2.58.351` после остановки писателей безопасен по схеме (старый код не читает nullable `job_evidence_json` и additive shop-объекты); БД поверх принятых голосов/заказов не откатывать — forward-fix |

## Что изменено относительно базы `d8c94e787`

- `config/settings.py`: `APP_VERSION` `2.58.351` → `2.58.352`, комментарий
  версии дополнен сводкой combined-релиза; историческое описание 2.58.351
  сохранено. Поведенческий diff отсутствует (`services/`, `handlers/`, `web/`,
  `tools/`, `scripts/`, `bot.py`, `manage.py` без изменений).
- `plans/docs/param-registry-round1025.meta.md`: `APP_VERSION 2.58.352`.
- `README.md`: текущая версия в двух местах — `2.58.352` (16.12.2026).
- `CHANGELOG.md`: добавлена отдельная запись `2.58.352` (universal
  tasks/agency/scope/media/events/params/self-code/residual, shop checkout
  lifecycle/UX и активные услуги, prompt library inheritance/checkup, backup
  single-copy, watchdog/vision/dream/latency/checkup-tools/sqlite, additive
  v65 + shop56, factory `1ade908a92cc`, rollback и отложенные live-пункты);
  запись 2.58.351 сохранена как история deployed P0.
- `evidence/lp-combined-integration-01/{README.md,identity.json,SHA256SUMS}`:
  отмечено, что кандидат `239d43f84` имел `2.58.351`, а release-ветка
  поднимает версию до `2.58.352`; исторические поля кандидата сохранены,
  контрольные суммы обновлены.

## Проверки

Кратко; команды/результаты/логи — `TESTS.md` и `checks/`.

- version contract / import smoke: **2.58.352 / v65 / shop 56 /
  factory 1ade908a92cc / seal_integrity {} / OK**.
- prompt audit/pin: **12 passed** (`401/96/94/2/0`).
- selected schema/prompt/version/deploy-identity tests: **133 passed**;
  отдельный прогон с `test_round1025_f8_registry.py` — 152 passed, 9
  base-identical failed (untouched param-registry artifacts; входные файлы
  и сам тест идентичны базе, version-meta test проходит).
- `compileall` exit 0; `node --check web/app.js` OK; targeted shop/prompt JS
  OK; `git diff --check` exit 0.
- scope diff: product paths vs base — только `CHANGELOG.md`, `README.md`,
  `config/settings.py`, `plans/docs/param-registry-round1025.meta.md`.

## Пробелы и отложенные пункты

См. `GAPS.md`: production deploy/restart/live Telegram/Stars/провайдеры не
выполнялись; combined rendered visual acceptance остаётся обязательным до
production deploy по review; исход активного P0-голосования — отдельный
follow-up; production backup adopt/cleanup — отдельный штатный шаг.
