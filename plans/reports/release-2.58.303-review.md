# Independent release review — 2.58.303 (candidate `f25732a2f`)

**Дата:** 2026-12-03
**Reviewer:** independent adversarial release review
**Кандидат:** `f25732a2fad8064b33f474da711a0c2e758154d7`
(branch `release-2-58-303`)
**Линия/база:** production `release-2-58-302`, product freeze `a1d2f2bf7` (2.58.302);
tip линии `ef79fbed0` = `a1d2f2bf7` + 4 docs-коммита.
**Результат проверки:** продуктовая часть — чистая; блокирует только неполный
deploy-шаг в assembly-отчёте.

## Итоговый вердикт: NEEDS_FIXES

Причина ровно одна: assembly §7 не содержит обязательный шаг
`venv/bin/python tools/release_manifest.py` между checkout и restart. Без него
post-deploy identity check (`.deploy/release.json` == candidate SHA / version
2.58.303) не выполняется: при наличии манифеста 2.58.302 `deploy_identity`
вернёт `mismatch`/`sha_conflict` (доказано
`tests/test_release_manifest.py::test_moved_checkout_after_manifest_is_mismatch_with_both_shas`),
без манифеста identity будет unverified. Это docs-only исправление; продуктовый
кандидат, merge, версия, pins, schema и тесты — в порядке.

---

## 1. Merge integrity — PASS (перепроверено независимо)

* `6080c1143` — real merge с ровно двумя родителями:
  `ef79fbed0` (2.58.302 tip) и `79a05c0f0` (approved corrective). `git show --no-patch` подтверждает.
* Вся история `a1d2f2bf7..f25732a2f` — ровно:
  `eb9355c5d`, `2a34536e2`, `7bad04db4`, `ef79fbed0` (4 docs 2.58.302 line),
  `58ba2700f` + `79a05c0f0` (corrective), `6080c1143` (merge),
  `67b9c92a4` (bump), `f25732a2f` (assembly). Ничего постороннего.
* `git diff --stat 79a05c0f0 6080c1143 -- services bot.py tests config tools` — **пусто**
  (продуктовые файлы merge идентичны approved corrective).
* Хэш diff'а `a1d2f2bf7..79a05c0f0 -- services bot.py tests` ==
  хэш `ef79fbed0..6080c1143 -- services bot.py tests`
  (`64ce14521567d71cbcc9affc59551df76c56ced4`) — merge не менял ни строки corrective.
* `79a05c0f0..6080c1143` — только 3 docs-отчёта 2.58.302 (518 строк);
  `6080c1143..67b9c92a4` — bump 5/9; `67b9c92a4..f25732a2f` — assembly (1 файл).
* Итоговый product-diff `a1d2f2bf7..f25732a2f` = corrective (11 файлов) + bump
  (5 файлов) + docs; 20 файлов, 1832 insertions / 68 deletions.

## 2. Version contract — PASS (с одной неблокирующей оговоркой)

* `APP_VERSION = "2.58.303"`; ровно **5 файлов / 9 occurrences**, идентично
  шаблону `62cbd465d` (2.58.302): `config/settings.py` 1,
  `plans/docs/param-registry-round1025.meta.md` 1,
  `tests/test_q07_field_stats.py` 3, `tools/ui_mod_acl_m4b2_status_e2e.py` 3,
  `tools/ui_mod_acl_m4b3_status_e2e.py` 1.
* `git grep -c "2.58.303"` = эти 9; bump-diff = 18 строк (9-/9+).
  Остальные `2.58.302` — исторические ссылки в `plans/reports/*` и комментариях
  corrective («2.58.302 live acceptance»); не бампались. Stray bump нет.
* `tests/test_release_manifest.py` — **20 passed**: producer/identity/rollback
  действительно использует runtime `APP_VERSION` (включая version_conflict,
  moved checkout, rollback manifest).
* `tests/test_release_manifest.py::test_version_unchanged` (через
  `tests/version_contract.py`) — **1 passed**: runtime == `config/settings.py` ==
  meta `**APP_VERSION:**`, `web/index.html` содержит `__APP_VERSION__`.
* `tests/test_q07_field_stats.py` — passed; UI harness constants
  (`PROD_VERSION`, `status_version`, `config_version`) не покрыты отдельным
  propagation-тестом, но это test-harness данные, не runtime-контракт. Отмечено
  как неблокирующая оговорка.

## 3. Pins / seals — PASS (не laundering)

* `sha12(SHOP_TASK_PLAN_SYSTEM_PROMPT) = fdb020f0d8d8` ==
  `FACTORY_REVISION_SEALS["shop.task_plan"][1]`; label `shop-task-plan-04` ==
  `FACTORY_REVISION_LABELS`.
* `FACTORY_SET_SHA256_12 = e55b2833e4bf` == `factory_set_fingerprint()`.
* Диff `services/prompt_registry.py` меняет только `shop.task_plan` (label,
  seal, set-pin). Диff `services/shop_task_plan.py` — только текст
  `SHOP_TASK_PLAN_SYSTEM_PROMPT`. Других prompt-блоков/файлов не тронуто.
* `test_evol018_prompt_audit.py` — green; `test_p0_prompts_core.py` и
  `test_expression_isolation_followup.py` сверяют литерал с фактической
  печатью набора; `test_task_plan_prompt_pins_match_registry` — 1 passed.
  Значения совпадают с r2-кандидатом `79a05c0f0` (пересчёт в corrective).

## 4. Schema — PASS (миграции нет)

* `git diff --quiet a1d2f2bf7 f25732a2f -- services/database.py` → **exit 0**
  (байт-идентичен базе; также с `ef79fbed0`).
* `DIRECTIVES_SCHEMA_VERSION = 54`, `ACTION_GRANTS_SCHEMA_VERSION = 52` —
  те же, что на `a1d2f2bf7`; diff по этим константам пуст.
* Действующая схема — **v59** (`_migrate_shop_claims_v59`); в diff `services`
  нет ни одной новой строки `CREATE TABLE|ALTER TABLE|CREATE INDEX|DROP TABLE|
  MIGRATION_STEP|SCHEMA_VERSION`.
* `extend_grant_expiry` использует существующую `action_grants.expires_at`
  (колонка есть в DDL); новые поля плана (`deliver.text` список, `clock.*`,
  `loop.separate`) живут в существующих `trigger_json`/`steps_json`/
  `limits_json`. Code-only release; backup/restore не нужен.

## 5. Tests — PASS (изолированная копия `f25732a2f`)

| Набор | Результат |
|---|---|
| `tests/test_prod_agentic_delivery_258302.py` | **18 passed** |
| Targeted 14 файлов + `test_evol018_prompt_audit.py` (pointer deselected) | **350 passed, 1 deselected** |
| Broad `-k "shop or directive or schedule_calendar or action_grant"` | **786 passed, 4 failed** |
| `tests/test_release_manifest.py` | **20 passed** |
| `tests/test_q07_field_stats.py` | passed |
| `tests/test_release_manifest.py::test_version_unchanged` | **1 passed** |
| `compileall` изменённых `.py` | exit 0 |
| `git diff --check a1d2f2bf7 f25732a2f` | exit 0 |

* 4 broad-падения — ровно pre-existing на `a1d2f2bf7` (проверено в r1/r2 review
  на той же базе): `test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`
  + 3 `test_shop_union_grants` (`grant_unavailable`). Base broad = 785/4; release
  = 786/4 (+1 новый `test_directive_missing_notifies_buyer`, матчит `directive`).
  Новых падений нет.
* Pre-existing pointer `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`
  падает на `a1d2f2bf7` и на release (deselect в targeted). Других скрытых/
  удалённых тестов нет.

## 6. Deployment / rollback — NEEDS_FIXES (один обязательный шаг отсутствует)

### REL-303-DEPLOY-01 (блокирующий, docs-only)

Assembly §7 (строки 108-117) после `git checkout -B release/2.58.303
origin/release-2-58-303` и identity-проверки сразу делает
`systemctl restart admin_bot`. Не хватает штатного шага из README (строки
63-73) и канонического деплоя:

```
venv/bin/python tools/release_manifest.py        # effect=deploy
# или: venv/bin/python tools/release_manifest.py --restart
```

Без него `.deploy/release.json` остаётся от 2.58.302 (или отсутствует), а §8
требует `.deploy/release.json`/`ADMINBOT_DEPLOYED_SHA` == candidate SHA.
`deploy_identity` в этом случае даст `mismatch`/`sha_conflict` (манифест vs
git HEAD) — доказано тестом
`test_release_manifest.py::test_moved_checkout_after_manifest_is_mismatch_with_both_shas`;
без манифеста/env identity будет unverified. Исправление: вставить шаг
producer'а (effect=deploy) после checkout/identity и до restart; в §8
проверить `deployed_sha == f25732a2f`, `version == 2.58.303`.

### Неблокирующие замечания

* §7 шаг 2 использует `git fetch` + `git checkout -B release/2.58.303
  origin/release-2-58-303`, а не `git pull --ff-only`. Для production checkout
  на `release/2.58.302` это эквивалентный и фактически применённый в 2.58.302
  способ смены ветки; exact identity проверяется шагом 3. Формулировку
  «pull --ff-only» в отчёте стоит привести к фактической команде.
* §8 journal-check не содержит точной команды (`journalctl -u admin_bot
  --since ...`) и не перечисляет известные pre-existing `worker_lost`/
  anticliche ERROR-классы 2.58.302 — deployer может принять их за регрессию.
* §8 functional smoke назван «read-only», но at-order/multi-message/clock.local
  — это live-записи; нужно явно указать тестовый чат («Тестовая»/
  `TEST_CHAT_ID`) и cleanup, чтобы не трогать рабочие чаты.
* §8 disk/retention корректен: `python manage.py disk audit` +
  `python manage.py disk cleanup --apply` (deploy-pool keep=2) — команды в
  `manage.py` существуют.

### Rollback — PASS

* Target `a1d2f2bf7` — предок release, checkout/restart code-only, схема та же
  (v59), backup/restore не нужен.
* Caveat точен: директивы 2.58.303-синтаксиса (`deliver.text` список, `clock.*`,
  `loop.separate`) старым кодом не исполнятся; продлённые `expires_at` грантов
  останутся в БД; перед checkout отменить/дождаться такие активные директивы
  (`cancel_directive`/admin cancel). Branch-level revert `git revert -m 1
  6080c1143` + bump-revert; деплой `a1d2f2bf7` проще.
* Production host state (HEAD/branch/manifest/disk) независимо не проверен:
  SSH из review-окружения недоступен (`Permission denied (publickey,password)`),
  повторные попытки не делались (fail2ban). Команды синтаксически валидны и
  совпадают с фактическим деплоем 2.58.302; state проверяется на deploy-шаге.

## 7. Риски 2.58.303 для production (beyond corrective scope)

1. **At-order grant lifetime:** `extend_grant_expiry` продлевает грант до
   `at + 300 c`; для заказа, назначенного далеко в будущем, грант живёт до
   этого `at`. Оплаченный срок больше не ограничивает исполнение — намеренно
   для P2, но это расширение scope авторизации.
2. **Старые in-flight at-orders:** директивы, созданные до deploy с коллизией
   `expires_at == at`, ретроактивно не лечатся; они могут истечь, но новый
   `settle_directive` notifier отправит buyer-visible уведомление (не silent).
3. **`loop.separate` cap 20:** ответ >20 абзацев усекается до 20; сигнал только
   WARNING-лог, пользователь не видит, что часть отброшена.
4. **Multi-message burst:** до 20 сообщений подряд на батч; возможен Telegram
   flood/rate-limit (штатный `_send_once`/retry не проверялся live).
5. **Prompt change:** `shop.task_plan` (`shop-task-plan-04`) применяется ко всем
   новым task-планам; поведение планировщика меняется намеренно (separate
   messages, `clock.*`); пользовательские manual-override сохраняются штатным
   activation-путём.
6. **`_execute_job` silent-cancel gap** (pre-existing, задокументирован в
   corrective freeze report §6 как non-blocking): сбой применения эффекта
   (`effect_failed`, `execution_error/timeout`, `executor_unavailable`,
   `directive_missing` теперь уведомляет, но прочие пути — нет) может закрыть
   free-заказ без buyer-visible notice. Вне корневой причины live-P2; release
   его не расширяет.
7. **Новые buyer-visible notices** (terminal expired/failed, `directive_missing`)
   — намеренные; для paid+attention формулировка «возврат звёзд оформляется»
   остаётся косметически неточной (attention = ручной разбор).
8. **Live Telegram E2E** на release-кандидате не выполнялся (deploy не
   выполнялся) — post-deploy proof, агентом.

## 8. Итог

- Merge/версия/pins/schema/тесты — **PASS**, продуктовая часть чистая,
  регрессий нет.
- Deploy-процедура — **NEEDS_FIXES** из-за отсутствующего
  `tools/release_manifest.py` шага; после добавления (docs-only) release готов
  к deploy.

---

# r2 docs-only re-check — candidate `3e8b65a8a` (parent `f25732a2f`)

**Дата:** 2026-12-03
**Кандидат r2:** `3e8b65a8a54b357931144f77bf7de421face73da`
(branch `release-2-58-303`, parent `f25732a2f`)
**Вердикт r2:** **NEEDS_FIXES** — один блокирующий docs-gap: checkout-цель §7
не совпадает с SHA-ассертом после docs-коммита.

## 1. Docs-only — PASS

`git diff --stat f25732a2f..3e8b65a8a` — ровно один файл:
`plans/reports/release-2.58.303-assembly.md` (+41/-15). Ничего под `.py`,
prompts/pins, migrations, config, `.env` нет. `git diff --name-status` — только
`M` этого файла. Продуктовый `.py`-diff идентичен до/после docs-коммита
(см. §7 ниже).

## 2. Manifest step / assertions — ЧАСТИЧНО; блокирует SHA-цель (REL-303-DEPLOY-02)

§7 теперь содержит шаг 4 `venv/bin/python tools/release_manifest.py`
(effect `deploy` default; пишет `.deploy/release.json`) и шаг 5 с ассертами
`deployed_sha == f25732a2f`, `version == "2.58.303"`, `effect == "deploy"`.
Сам шаг и объяснение failure modes (`sha_conflict`/`mismatch` при старом
манифесте, `local_unverified` без манифеста) корректны и закрывают
REL-303-DEPLOY-01 **при условии, что checkout действительно `f25732a2f`**.

**Но checkout-цель не `f25732a2f`:**

* §7 шаг 2: `git fetch origin --prune` → `git checkout -B release/2.58.303
  origin/release-2-58-303`.
* Локальная ветка `release-2-58-303` сейчас на **`3e8b65a8a`**
  (`git branch -vv`, `git show-ref`); remote `origin/release-2-58-303`
  ещё не существует (`git ls-remote --heads origin release-2-58-303` пусто).
* §7 шаг 1 `git push origin release-2-58-303` опубликует tip **`3e8b65a8a`**;
  шаг 2 получит **`3e8b65a8a`**, а шаг 3 проверяет `git rev-parse HEAD ==
  f25732a2f` → **провал identity-гейта**. Шаг 4 запишет манифест с
  `deployed_sha = 3e8b65a8a`; шаг 5 ассертит `== f25732a2f` → **провал**.
* То есть `sha_conflict`/`local_unverified` не устранены как написано:
  deploy, следующий §7 буквально, не проходит собственный identity-check.
  Продуктовый код `f25732a2f` и `3e8b65a8a` идентичен (docs-only), поэтому
  проблема чисто в согласовании target/ассертов, но это блокирующий docs-gap.

**Fix (docs-only):** выбрать один target и согласовать все шаги:

* **Option A (соответствует вашему `f25732a2f`):** §7 шаг 2 — явный
  `git checkout -B release/2.58.303 f25732a2f` (product freeze; docs-коммит
  `3e8b65a8a` остаётся review-артефактом, не деплоится), шаги 3/5/§8
  оставить на `f25732a2f`. Требует, чтобы deploy не следовал tip
  `origin/release-2-58-303` (иначе снова `3e8b65a8a`).
* **Option B (деплой tip ветки):** §7 шаг 2 оставить
  `origin/release-2-58-303` (= `3e8b65a8a`), а шаги 3/5/§8 переписать на
  `3e8b65a8a`. Продуктовый `.py` байт-идентичен `f25732a2f` (docs-only diff),
  поэтому это безопасно и даёт checkout с исправленным assembly.

Рекомендую Option B (деплой фактического tip `3e8b65a8a`) или Option A с
явным `f25732a2f`; главное — убрать противоречие «checkout `3e8b65a8a` /
assert `f25732a2f`».

## 3. Один command set checkout — PASS (по форме), но см. §2

§7 больше не содержит второго «эквивалента git pull --ff-only»; остался один
набор `git fetch` + `git checkout -B`. Противоречие с SHA-ассертом осталось
(см. §2), это и есть блокирующий пункт.

## 4. Journal — PASS

§8: `journalctl -u admin_bot --since "<deploy start ISO>" --no-pager`
(пример `--since "2026-12-03 21:00"`). Названы известные pre-existing классы
2.58.302: restart-индуцированные `worker_lost` INCIDENT и антишумовые
anticliche fetch-ERROR; новый класс/заметный рост частоты — разбирать.

## 5. Smoke read-only + functional acceptance — PASS

§8 deploy-smoke теперь строго read-only (`/healthz`, `/api/status`, `/info`,
`/shop`-панель, registry/pins, read-only счётчики БД; «в deploy-гейте НЕТ
write-действий»). Functional acceptance вынесен отдельным live-step только в
каноническом `config/test_environment.py::TEST_CHAT_ID` («Тестовая»), с
созданием at-order/multi-message/interval `clock.local` и cleanup
(`tools/telegram_e2e` delete + admin cancel); рабочие/личные чаты не трогаются.

## 6. Rollback — PASS

§9 зеркалит forward: checkout `a1d2f2bf7` → `venv/bin/python
tools/release_manifest.py --effect rollback` → проверить `.deploy/release.json`
(`deployed_sha == a1d2f2bf7`, `version == "2.58.302"`, `effect == "rollback"`)
→ `systemctl restart admin_bot`. R3-caveat (2.58.303-синтаксис директив,
продлённые `expires_at` грантов, отмена перед checkout) сохранён. Branch-level
revert `git revert -m 1 6080c1143` + bump-revert + тот же `--effect rollback`
описан как альтернатива.

## 7. Product content unchanged — PASS

* `git diff --stat f25732a2f..3e8b65a8a -- '*.py'` — **пусто** (docs-коммит
  не добавляет `.py`).
* `git diff a1d2f2bf7..f25732a2f -- '*.py'` hash ==
  `git diff a1d2f2bf7..3e8b65a8a -- '*.py'` hash
  (`27cecfe284221b8feb8c1e5baef26e51b77425d3`) — 14 `.py` файлов:
  corrective + version bump, без иных изменений.
* `git diff --check a1d2f2bf7 3e8b65a8a` — exit 0.

## 8. Итог r2

MERGE/версия/pins/schema/тесты/rollback/journal/smoke — в порядке; product
content не изменён. Блокирует только несогласованная checkout-цель §7:
`origin/release-2-58-303` = `3e8b65a8a`, а assert'ы — `f25732a2f`. После
согласования (Option A или B) release готов к deploy. **NEEDS_FIXES.**
