# Release 2.58.306 — независимое review (release, не повторное review логики)

**Дата:** 2026-12-04
**Reviewer:** независимый (не автор payload)
**Продуктовый freeze:** `599fe77eb9c143becf054a7c2f96d616fc8a3ae7`
**Ветка:** `release-2-58-306` (tip `0057c9b2b` — docs-only assembly-отчёт)
**Worktree:** `.../RELEASE-2-58-306-0ba6b7e3a4ce-196abb69` (read-only review)
**База:** production `f892c035801f75370f6ce40cc44b4ec5812420e3` (2.58.305)
**Payload:** `172ef4c442b0d8f5b4c6dd6746f981c96fbe5f08` (APPROVED_FOR_RELEASE_PREPARATION, `review-prod-exec-followup-2026-12-04.md` §r6)

## Вердикт: **APPROVED_FOR_DEPLOY**

Продуктовый freeze `599fe77eb` содержит ровно утверждённый payload; блокирующих находок нет.
Обязательны штатные postdeploy-проверки (§5) и отдельный live-шаг приёмки (§6).

## 1. Целостность merge

- Merge `e9f64b9cc7fbad4c3f7adf0296b363eb5521e99f`: parents ровно
  `f892c0358` + `172ef4c44` (`git log --format='%H %P'`).
- Payload `172ef4c44` имеет parent `f892c0358` — чужих коммитов нет.
- Diff `f892c0358..599fe77eb`: 7 файлов, +325/−9 — ровно fix (2 файла) + bump (5 файлов),
  ничего лишнего; удалённых/переименованных файлов 0.
- Fix-файлы байт-идентичны payload:
  `services/managed_directives.py` = `460780a4ee94ae3b20ac60ada4b78691eb4d2372`,
  `tests/test_exec_interval_grant_2026_12_04.py` = `50e1e8a6180772e7bf81b79e7476048f0384f3d5`
  (blob в `172ef4c44` и `599fe77eb` совпадает).
- Tip ветки `0057c9b2b` — только `plans/reports/release-2.58.306-assembly.md` (+184).
  **Деплой обязан брать `599fe77eb` явно** (assembly §7.2 так и предписывает); при checkout tip-а
  identity даст `0057c9b2b` (см. §5).

## 2. Версия

- `2.58.306` — ровно **5 файлов / 9 вхождений** (`git grep -n '2\.58\.306' 599fe77eb`):
  `config/settings.py`:1, `plans/docs/param-registry-round1025.meta.md`:1,
  `tests/test_q07_field_stats.py`:3, `tools/ui_mod_acl_m4b2_status_e2e.py`:3,
  `tools/ui_mod_acl_m4b3_status_e2e.py`:1.
- `2.58.305` остаётся ровно в 2 исторических формах нового теста:
  `"(2.58.305 live)"` и `"(release-2-58-305)"` — provenance, не пропущенный bump.
- `tests/version_contract.py::assert_version_contract()` — **OK** на freeze
  (runtime == литерал settings == release-метаданные; `__APP_VERSION__`).
- `tests/test_release_manifest.py`: 30 passed / 1 failed (флейк, §4.5); 2 повторных
  прогона файла: 20 passed, затем 19 passed + тот же 1 flake → интермиттентный.

## 3. Pins / schema

- `factory_set_fingerprint() = e55b2833e4bf` == `FACTORY_SET_SHA256_12`;
  `shop.task_plan` label `shop-task-plan-04`, seal `('shop-task-plan-04','fdb020f0d8d8')`.
  `services/prompt_registry.py` отсутствует в diff (laundering нет).
- `services/database.py` байт-идентичен: `afd16c5dbf6e4eee6033b45f0888783196693fe2`
  на базе, freeze и в рабочем дереве.
- DDL/`SCHEMA_VERSION` в diff: **0** совпадений. `DIRECTIVES_SCHEMA_VERSION=54`,
  `ACTION_GRANTS_SCHEMA_VERSION=52`, `SHOP_CLAIMS_SCHEMA_VERSION=59`; свежая БД на freeze
  даёт `PRAGMA user_version = 59` без новых миграций.
- Fix использует существующий guarded `action_grants.extend_grant_expiry(not_before=...)`
  (сигнатура совпадает); меняется только `expires_at` активного гранта.

## 4. Тесты (собственные прогоны на freeze, venv проекта)

1. `tests/test_exec_interval_grant_2026_12_04.py` — **3 passed**.
   RED на базе проверен независимо: файл-проба в baseline-worktree `f892c0358` →
   **1 failed, 2 passed**, падение ровно по контракту (`assert 2 == 3`, третий
   оплаченный запуск терялся на `grant_expired`).
2. `tests/test_prod_exec_followup_2026_12_04.py` — **61 passed**.
3. `tests/test_managed_directives.py` + `tests/test_schedule_calendar.py` — **69 passed**.
4. `tests/test_vote_simulation_acceptance.py -rX` — **25 passed**, xfail **0**.
5. Broad `-k "shop or vote or grant or managed_directive or schedule_calendar"` —
   **818 passed, 4 failed**, 24517 deselected (203.9 s). Те же 4 падения воспроизведены
   на базе `f892c0358` (4 failed, 0 passed): `test_shop_durable::...grant_union...` и
   3× `test_shop_union_grants`. Pre-existing, не регрессия.
6. `compileall` (.py) — exit 0; `git diff --check f892c0358..599fe77eb` — exit 0.
7. `tests/test_release_manifest.py::test_moved_checkout_after_manifest_is_mismatch_with_both_shas`
   — известный second-granularity flake. Механизм доказан детерминированно на **базе**:
   если commit попадает в следующую секунду после `deployed_at`, `collect_identity`
   возвращает `verified_running_checkout/manifest_stale` (probe на коде `f892c0358`
   с совпадающей версией), а тест ждёт `mismatch`. Файл и `services/deploy_identity.py`
   в diff отсутствуют; bump версии условие не меняет (версии совпадают и до, и после).
   **Не новый дефект и не блокер.**
8. Удалённых/ослабленных тестов нет; изменённые `tests/test_q07_field_stats.py` и
   tool-e2e — только version-строки.

## 5. Deploy / rollback

- Шаги исполнимы: push → fetch → `git checkout -B release/2.58.306 599fe77eb` →
  `rev-parse HEAD` → манифест **до рестарта** → `systemctl restart admin_bot` → проверки.
- `previous_sha=f892c0358` достижим: на проде `.deploy/release.json` от 2.58.305
  содержит `deployed_sha=f892c0358` / `2.58.305` (delivery 2.58.305, стр. 20).
  Проверка перед рестартом (`deployed_sha==599fe77eb`, `previous_sha==f892c0358`,
  `dirty_tracked=false`) — правильная: при несовпадении стоп.
- `tools/release_manifest.py --dry-run` в worktree вернул `deployed_sha=0057c9b2b`
  (tip с docs-коммитом) и **не создал** `.deploy/release.json` (side effect 0).
  Это подтверждает: манифест всегда отражает HEAD, поэтому checkout freeze обязателен.
- Post-deploy проверки конкретны и проверяемы: identity/`verified_deployed`,
  `/healthz` 200 `version 2.58.306`, `/api/status`, schema 59, символы
  `_scheduled_authorization_floor` + вызов `extend_grant_expiry`, pins `e55b2833e4bf`,
  журнал, disk audit/cleanup.
- Rollback на `f892c0358` + `--effect rollback` + restart — корректен (иначе
  `sha_conflict`); схема та же, restore не нужен.

**Про «продлённые гранты активных директив» (ответ на вопрос §5 задания).**
Продление выполняется только в `create_directive` в момент создания; backfill/стартовой
сверки нет. Поэтому:
- директивы, созданные **до** деплоя, продления **не получают**; их последний запуск
  ведёт себя ровно как в 2.58.305 (fail-closed `grant_expired`), это не регрессия;
- формулировка assembly §9 («активные на момент деплоя директивы получают продлённые
  гранты») неточна — стоит поправить в delivery-отчёте;
- для rollback продлённый `expires_at` безвреден: старая версия читает ту же колонку,
  DDL нет, `max_runs`/`until` не меняются, дополнительных запусков грант не создаёт.
  Совет «отменить/дождаться» безопасен, но отмена — не обязательное условие схемы;
  предпочтительно дождаться завершения (отмена уничтожает оплаченную работу), массово
  не отменять.
- Перед рестартом полезен read-only просмотр активных интервальных директив: если
  какая-то на границе срока, деплой её не лечит (поведение как на 2.58.305).

## 6. R6-OBS-1 (weekday-skipped grids) — решение

Для этого релиза **приемлемо, отдельный bound не требуется**:
- floor выводится из расписания (`first_due + (N-1)·period`, ограничение `until`,
  bounded grace = `min(period, INTERVAL_EXPIRY_GRACE_SECONDS)`), не произвольный TTL;
- при weekday-фильтре/позднем слоте формула может только **недо**-продлить грант,
  т.е. поведение остаётся fail-closed и не расширяет полномочия;
- сценарий (term заканчивается позже последнего номинального слота + grace) —
  pre-existing окно runner/grant, не регрессия 2.58.306; R6-OBS-2/3 также fail-closed.
Обязательный live-шаг приёмки (не deploy-gate): в «Тестовой» (`-1005778012842`)
интервальная задача с оплаченным сроком и отложенным планом → ровно N доставок,
`grant.expires_at ≈ created+240` (не `activation+180`), последний шаг проходит
`check_generation`; cleanup своих артефактов.

## 7. Блокирующие находки

Нет.

## 8. Неблокирующие замечания (в delivery-отчёт, не в код)

1. Поправить формулировку assembly §9 о «продлении активных на момент деплоя директив»
   (продление только при создании, без backfill).
2. Перед рестартом — read-only проверка активных интервальных директив; при
   необходимости дождаться их завершения.
3. Известный flake `test_release_manifest.py` (second-granularity) — существующий
   дефект теста, вне scope этого релиза; при желании отдельная задача.