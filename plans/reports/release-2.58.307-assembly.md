# Release 2.58.307 — assembly (FROZEN candidate for independent review)

**Дата:** 2026-12-04
**Ветка:** `release-2-58-307` (создана от `599fe77eb`, production 2.58.306)
**Worktree:** `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\RELEASE-2-58-307-d78c383a9cd6-f67a8f44`
**Линия:** production-frozen `release-2-58-306` @ `599fe77eb`, НЕ master.
**Статус:** FROZEN. Деплой, рестарт, live-сообщения НЕ выполнялись.

## 1. Коммиты и merge-родители

| Роль | Commit | Merge-родители |
|---|---|---|
| База (production freeze 2.58.306) | `599fe77eb9c143becf054a7c2f96d616fc8a3ae7` | — |
| Interval term | `75c6c69d3` (`fix(interval): cover the requested schedule in the directive term`) | `1cbe2df79` = **`599fe77eb` + `75c6c69d3`** |
| Full-sequence delivery | `a6d286637` | `4c1d33efc` = **`1cbe2df79` + `a6d286637`** |
| Policy default-deny | `5ecca8998` (включает r1 `1f8d71fd8`) | `5804b7538` = **`4c1d33efc` + `5ecca8998`** |
| Shop credits + own-@mention | `478c9b913` | `d590938cf` = **`5804b7538` + `478c9b913`** |
| Shop duration limits | `a4f8a2dfb` (включает `45e3a4e4a`) | `b1e9d234a` = **`d590938cf` + `a4f8a2dfb`** |
| Grant-test clock (test-only) | `7d0789e98` | `9f8ecba87` = **`b1e9d234a` + `7d0789e98`** |
| Replan recovery | `ff9988199` | `ad01116bf` = **`9f8ecba87` + `ff9988199`** |
| Addressee resolution | `9fa5d1583` (включает `1a37f1582`) | `08702aae0` = **`ad01116bf` + `9fa5d1583`** |
| Editable pre-confirmation | `9598e5aaa` (включает `fb8d7f49d`) | `dece05919` = **`08702aae0` + `9598e5aaa`** |
| Version bump 2.58.307 | `92ff4192f` | — |
| CRLF-hygiene тестовых пин-файлов | `a19ce6435` (только `tests/test_p0_prompts_core.py`, `tests/test_expression_isolation_followup.py`, содержимое диффа +5/−1) | — |
| Review 1 (independent) | `6ca4d5251` / `plans/reports/release-2.58.307-review.md` | нашёл REL-307-F1 (blocking, merge-specific) |
| REL-307-F1 fix | `8fcc95279` (`fix(shop): plan validation must not reference the removed delivery cap`) | — |
| **Product freeze** | **`8fcc95279c769c00c178419557255c1d13d8dc97`** | кандидат для деплоя |
| Docs tip | этот отчёт (не деплоится) | — |

Провенанс каждого кандидата:

| Item | Candidate | Ветка | Review |
|---|---|---|---|
| 1 | `478c9b913` | `fix/shop-credits-mention-2026-12-04` | `plans/reports/review-shop-credits-mention-2026-12-04.md` — APPROVED_FOR_RELEASE_PREPARATION |
| 2 | `a4f8a2dfb` | `fix/shop-duration-limits-2026-12-04` | `plans/reports/review-shop-duration-limits-2026-12-04.md` — r2 APPROVED (DUR-01..05 закрыты) |
| 3 | `5ecca8998` | `fix/policy-default-deny-2026-12-04` | `plans/reports/review-policy-default-deny-2026-12-04.md` — r2 APPROVED (+ deploy drain condition) |
| 4 | `9fa5d1583` | `feat/addressee-resolution-2026-12-04` | `plans/reports/review-addressee-resolution-2026-12-04.md` — r2 APPROVED (F1/F2 закрыты) |
| 5 | `ff9988199` | `feat/shop-replan-recovery-2026-12-04` | `plans/reports/review-replan-recovery-2026-12-04.md` — APPROVED + prompt-merge conditions |
| 6 | `75c6c69d3` | `fix/interval-term-2026-12-04` | `plans/reports/review-interval-term-2026-12-04.md` — APPROVED |
| 7 | `a6d286637` | `feat/delivery-full-sequence-2026-12-04` | `plans/reports/review-delivery-full-sequence-2026-12-04.md` — APPROVED + F-1/F-3 |
| 8 | `7d0789e98` | `fix/grant-tests-clock-2026-12-04` | `plans/reports/lp-tests-clock-review-2026-12-04.md` — APPROVED (test-only) |
| 9 | `9598e5aaa` | `feat/editable-preconfirm` | `plans/reports/review-editable-preview-2026-12-04.md` — r2 APPROVED (controlled deploy) |

**Провенанс `172ef4c44` (PROD-EXEC-FOLLOWUP-01): отдельного merge не требуется и он не выполнялся.**
`172ef4c44` влит в 2.58.306 merge-коммитом `e9f64b9cc`, который является предком базы `599fe77eb`;
`75c6c69d3` создан непосредственно от `599fe77eb`, поэтому `172ef4c44` — его предок
(`git merge-base --is-ancestor 172ef4c44 75c6c69d3` = yes). Итоговый набор 2.58.307 содержит его ровно один раз.

**`7d0789e98` включён осознанно и это заявлено явно:** foundation-тесты этого релиза
(`tests/test_shop_union_grants.py` ×3, `tests/test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`)
на чистой базе `599fe77eb` падают (`grant_unavailable`: пин `NOW=2026-12-02` + 3600 s срок против реальных часов),
а с `7d0789e98` проходят. Проверено: base 4 failed / candidate 4 passed на тех же четырёх node id.

**Не входят в 2.58.307 (и не вливались):**
`a6a14e3f`/`a79bf9f2` (plan delivery shape) — отдельный следующий релиз вместе с lexical remainder;
`05e7290c0` (lexical removal). `a6d286637` от них не зависит и вокруг них не переставлялся.

## 2. Version bump

`APP_VERSION = "2.58.307"`. Ровно **5 файлов / 9 вхождений**:

| Файл | Вхождений |
|---|---|
| `config/settings.py` | 1 (`APP_VERSION`) |
| `plans/docs/param-registry-round1025.meta.md` | 1 (`**APP_VERSION:**`) |
| `tests/test_q07_field_stats.py` | 3 |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 (`PROD_VERSION`) |

`2.58.306` после bump остаётся только как провенанс в `tests/test_interval_term_2026_12_04.py`
(`"(2.58.306 live)"` — версия, где наблюдался дефект). `tests/version_contract.py` /
`tests/test_release_manifest.py` проверяют согласованность, а не конкретное число: **20 passed**.

## 3. Prompt seals / pins — честный однократный пересчёт

Prompt-конфликты разрешены по смыслу: `shop.task_plan` (replan → `-05`), `shop.moderation.intent`
(addressee → `-02`), новый `shop.moderation.edit_intent` (editable → `-01`). Общий roster-блок сделан
data-only (имена полей задаёт consumer: moderation — `target_ref`/`target_username`/`needs_clarification`,
task-planner — `targets.addressed_ref`/`needs`), поэтому два контракта не противоречат друг другу.
Пин набора пересчитан ОДИН раз из фактического реестра после всех merge:

| Проверка | Значение |
|---|---|
| `FACTORY_SET_SHA256_12` | `e7526810f638` |
| `factory_set_fingerprint()` | `e7526810f638` (совпадает) |
| `seal_integrity()` | `{}` |
| `shop.task_plan` | `('shop-task-plan-05', '02654a5d4149')` |
| `shop.moderation.intent` | `('shop-moderation-intent-02', '183dbd4b7540')` |
| `shop.moderation.edit_intent` | `('shop-moderation-edit-intent-01', 'a6e3755a7738')` |
| двойной литерал в тестах | `tests/test_expression_isolation_followup.py`, `tests/test_p0_prompts_core.py` = `e7526810f638` |
| `tests/test_evol018_prompt_audit.py` | 85 кандидатов / 83 закрыто / 2 allowlist / 0 outside |
| `docs/prompt-versioning-contract.md` §2/§5 | 371 файл / 85 кандидатов / 83 закрыто |

`tests/test_evol018_prompt_audit.py`, `test_p0_prompts_core.py`, `test_expression_isolation_followup.py`,
`test_prompt_field_audit.py`, `test_release_manifest.py` → **58 passed, 1 failed**; единственное падение —
`test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` (`direct.base.synthesizer`),
воспроизведено идентично на чистой базе `599fe77eb` (**pre-existing**, не связан с релизом).

## 4. Schema — миграции НЕТ (доказано)

- `git rev-parse 599fe77eb:services/database.py` == `git hash-object services/database.py`
  == `afd16c5dbf6e4eee6033b45f0888783196693fe2` → **байт-идентичен**.
- В diff `599fe77eb..HEAD` по `services/ handlers/ web/ config/ bot.py` нет ни одной добавленной строки
  `CREATE TABLE|ALTER TABLE|DROP TABLE|CREATE INDEX|DROP INDEX|SCHEMA_VERSION=|MIGRATION_STEP` (пусто).
- `DIRECTIVES_SCHEMA_VERSION = 54`, `ACTION_GRANTS_SCHEMA_VERSION = 52` (без изменений).
- Действующая схема остаётся **v59**; новых `pre_migration_*.db` не будет.

**Вердикт: code-only release, schema v59, DDL 0, backup/restore не требуется. Owner settings не переписываются.**

`tools/release_manifest.py --dry-run` в release-worktree (без записи): `deployed_sha=8fcc95279`,
`version=2.58.307`, `effect=deploy`, `dirty_tracked=false`, `release_branch=release-2-58-307`.
`previous_sha=null` ожидаемо: в чистом worktree нет `.deploy/release.json`; на production там `599fe77eb` / `2.58.306`.

## 5. Изменённые файлы

`599fe77eb..HEAD`: **67 файлов, +8798 / −715** (после восстановления CRLF в двух пин-тестах;
без CRLF-шума). Ключевые: `services/managed_directives.py` (+893),
`services/shop_moderation_intake.py` (+982), `services/shop_task_plan.py` (+778),
`services/addressee_resolution.py` (new 465), `services/shop_moderation_intent.py` (+427),
`handlers/shop_panel.py` (+279), `services/shop_panel.py` (+279), action policy/runtime/registry,
`services/image_credits.py` (+91), `services/shop_catalog.py` (+93), prompt registry (+51), 9 новых
test-файлов (addressee, interval term, full sequence, policy deny, duration limits, editable preview,
shop live fixes, replan recovery, `tests/support/grant_clock.py`) и расширенные существующие,
`services/database.py` — не изменён.

## 6. Merge-решения по конфликтам (по смыслу, без потери approved-поведения)

1. **`managed_directives.py` (full-sequence + interval-term + policy-deny)**: авто-merge, затем ревью
   объединённого кода; term-floor и per-part cursor сосуществуют, `_delivery_result` теперь сравнивает
   `sent_count` с `len(units)` (F-1), FloodWait-retry через `with_live_gate` → `gate.assert_live()`
   перепроверяет live-состояние после ожидания (F-3); добавлены тесты на оба.
2. **`shop_moderation_intake/intent` (addressee + limits + editable)**:
   - `_clarify` принимает одновременно typed pending intent (editable) и `established` addressee;
     сохранённый addressee не теряется при уточнении;
   - `_describe_moderation` завершается общим `_finalize_moderation` (editable) и сохраняет
     roster/established-резолв, разрешение неоднозначности и 60 s-минимум (limits);
   - `confirm` сохраняет CAS `preview -> purchasing` + revision-guard (`preview_changed`) и
     предоплатный `verify_target` (addressee);
   - `edit_field` для адресата: identity берётся только из reply/roster/stored addressee;
     `target_mention` из edit-промпта — cross-check (exact roster match), не identity-key;
   - fingerprint покрывает product, params, duration, price и live-conflict (термин входит).
3. **`prompt_registry.py`**: три пары label/seal и общий fingerprint — пересчитаны один раз (см. §3).
4. **`bot.py` / `smartmodule_utils.py`**: directive sender стал gate-aware объектом; `send_chunked_reply`
   получил необязательный `retry_guard` (без него поведение байт-в-байт прежнее).
5. **Тесты**: фикстуры editable/limits, которые опирались на неуточнённое display-name упоминание,
   переведены на структурный `target_ref="reply"` (семантика addressee: неразрешённое имя → уточнение,
   а не fallback на reply). Ассерты сохранены/усилены, ни один тест не удалён и не ослаблен.
6. **CRLF-шум**: два prompt-пин-теста были случайно нормализованы в LF; восстановлены CRLF
   (`a19ce6435`), дифф к базе снова +5/−1.
7. **REL-307-F1 (после ревью `6ca4d5251`)**: `_step_schema_detail` (`services/shop_task_plan.py`)
   читал `managed_directives.MAX_DELIVER_MESSAGES`, удалённый `a6d286637`; каждая ветка была
   зелёной отдельно, merged релиз падал `AttributeError` на любом невалидном плане с
   multi-message `deliver` → `task_compiler_failed` после оплаты. Сравнение с капом убрано
   полностью (upstream валидатор не ограничивает длину), осталась только проверка пустой
   последовательности; устаревший docstring «same hard cap» в `_separate_answer_parts`
   исправлен. Аудит удалённых `a6d286637` символов: их два — `MAX_DELIVER_MESSAGES` (только
   историческое упоминание в отчётах/тест-докстринге) и `_split_separate_messages`
   (переиздан без капа; вызывающие совместимы).

## 7. Тесты (release worktree, venv проекта)

### Targeted (candidate `8fcc95279`)

| Набор | Результат |
|---|---|
| credits, duration, vote lifecycle, personality/task, addressee, moderation intent/intake, vote store, editable preview, votes handlers, panel, web (12 файлов) | **310 passed** |
| replan, interval term, exec interval grant, full sequence, policy default-deny, union grants, durable, vote simulation, managed directives, schedule calendar, prod agentic delivery, task delivery state, shop agentic execution, action runtime ×2, action grants, diagnostic policy, smartmodule utils, prod exec followup (19 файлов) | **581 passed** |
| REL-307-F1 focused: replan + full sequence + prod agentic delivery + managed directives + interval term + prod exec followup + task delivery state | **179 passed** |
| REL-307-F1 adjacent: personality/task, shop agentic execution, policy, duration, editable preview, moderation intake, addressee, live fixes | **199 passed** |
| prompt audit / pins / field audit / release manifest | **58 passed, 1 failed** (pre-existing `direct.base.synthesizer`, идентично на базе) |
| `compileall` (services, handlers, web, config, bot.py, tools) | exit 0 |
| `git diff --check 599fe77eb..HEAD` | exit 0 |

### REL-307-F1 — RED/GREEN (merge-specific)

Симптом (до фикса): `services/shop_task_plan.py:518` читал удалённый `managed_directives.MAX_DELIVER_MESSAGES`.

- **RED** (фикс временно откатан, `git checkout -- services/shop_task_plan.py`, новые тесты уже есть):
  `pytest tests/test_shop_replan_recovery_2026_12_04.py -k "removed_delivery_cap or repaired_not_dropped"`
  → **2 failed**, оба `AttributeError: module 'services.managed_directives' has no attribute 'MAX_DELIVER_MESSAGES'`
  в `services/shop_task_plan.py:518`.
- **GREEN** (фикс на месте): те же 2 теста → **2 passed**; весь replan-файл → **15 passed**.
- Контроль: тот же невалидный план **без** `deliver` даёт тот же `steps_invalid`/repairable detail (`steps[0]`),
  т.е. поведение не изменилось; multi-message `deliver` больше не участвует в сравнении с капом.
- E2E-контур: `invalid json → invalid multi-message plan → invalid multi-message plan` вызывает ровно
  **3** вызова модели (план доходит до repair-контура), detail `steps[1] … tool` есть в repair-сообщении;
  до фикса второй вызов бросал `AttributeError` (→ `task_compiler_failed` после оплаты без repair).
- Аудит класса: `git grep MAX_DELIVER_MESSAGES` — только исторические тексты отчётов и тест-докстринг;
  второй удалённый `a6d286637` символ `_split_separate_messages` переиздан без капа, вызывающие совместимы.

### Broad `-k "shop or vote or grant or managed_directive or schedule_calendar or delivery"`

| Tree | Результат |
|---|---|
| Candidate `8fcc95279` | **1290 passed, 4 failed**, 24202 deselected (226.75 s) |
| Clean baseline `599fe77eb` (detached worktree) | **1173 passed, 8 failed**, 24158 deselected (217.85 s) |

Падения candidate (все 4 — base-identical, воспроизведены поштучно на `599fe77eb`):

1. `tests/test_initiative_delivery_telemetry.py::test_send_records_actual_reply_form_and_ledger_parent`
2. `tests/test_initiative_delivery_telemetry.py::test_mismatch_chosen_reply_sent_chat_keeps_reason`
3. `tests/test_ur_f_inspector_step1.py::test_evicted_quoted_thread_line_reports_no_delivery`
4. `tests/test_ur_f_inspector_step1.py::test_quote_on_cut_header_line_still_reports_delivery`

Дополнительно baseline падает на 4 grant-тестах (`test_shop_durable` ×1, `test_shop_union_grants` ×3,
`grant_unavailable`), которые candidate проходит: это ровно то, что исправляет `7d0789e98`
(см. §1). Новых падений относительно базы нет; +115 passed = новые тесты релиза.

## 8. Registry / pins / settings

- `FACTORY_SET_SHA256_12 == factory_set_fingerprint() == e7526810f638`, `seal_integrity() == {}` (§3).
- `owner settings`/per-chat overrides не переписываются: релиз не добавляет ключей и не меняет реестр параметров
  (единственное упоминание версии в `param-registry` meta обновлено).
- Prompt-аудит: 85/83/2/0 (§3).

## 9. Deployment steps (в этой задаче НЕ выполнялись)

**Предусловие (из review-policy-default-deny §6, обязательно):**
дренировать shop-worker и до рестарта завершить или отменить
(а) оплаченные/авторизованные заказы без `execution_ref`, и
(б) заказы в `EXECUTING`, чей план содержит `behavior`-шаг.
Грант, выданный до деплоя, после деплоя не матчится (fail-closed, без двойного списания:
`grant_unavailable`), поэтому такие заказы нельзя оставлять «в полёте» через рестарт.
Не ослаблять capability-проверку, не добавлять `managed_behavior` в старый грант, не создавать второй грант.

1. Опубликовать ветку non-force: `git push origin release-2-58-307` (tip — freeze `8fcc95279`; docs-tip на продукт не влияет).
2. На production-хосте (`/var/www/admin_bot`, SSH `root@192.255.209.205`):
   `git fetch origin --prune` → `git checkout -B release/2.58.307 8fcc95279`.
3. Проверить exact identity до старта: `git rev-parse HEAD` == `8fcc95279c769c00c178419557255c1d13d8dc97`.
4. Записать deploy-manifest **до рестарта**: `venv/bin/python tools/release_manifest.py`
   (`effect=deploy`; tracked-дерево чистое). Проверить: `deployed_sha == 8fcc95279`,
   `version == "2.58.307"`, `effect == "deploy"`, `previous_sha == 599fe77eb`,
   `previous_version == "2.58.306"`, `dirty_tracked == false`.
   Если `previous_sha` не `599fe77eb` — остановиться и разобрать, рестарт не выполнять.
5. `systemctl restart admin_bot` (единственный штатный рестарт).
6. Дождаться `active`, выполнить post-deploy checks (§10).

## 10. Post-deploy checks (обязательны, агентские)

- **Identity:** `.deploy/release.json` / `ADMINBOT_DEPLOYED_SHA`: `verified_deployed`,
  `deployed_sha == checkout_sha == 8fcc95279`, `version_provenance={runtime 2.58.307, manifest 2.58.307, consistent=true}`,
  `dirty=false`; `git rev-parse HEAD` == `8fcc95279`.
- **Version/health:** `APP_VERSION == "2.58.307"`; `/healthz` HTTP 200 `{"status":"ok","version":"2.58.307"}`;
  `/api/status` (signed initData) `bot.version=2.58.307`, `state=polling`; unit active, `NRestarts=0`.
- **Schema:** `PRAGMA user_version=59`; в логе нет `migration v60+`; новых `pre_migration_*.db` — 0.
- **Loaded code:** `services.addressee_resolution` импортируется; `managed_directives._send_unit` и
  `_delivery_result(..., unit_total)` присутствуют; `shop_grants._capabilities_for` содержит `managed_behavior`.
- **Pins/registry:** `factory_set_fingerprint() == e7526810f638`; `shop.task_plan`/`shop.moderation.intent`/
  `shop.moderation.edit_intent` печати из §3; settings/overrides читаются без сброса.
- **Journal:** нет новых ERROR-классов; shop/directive/vote циклы живы.
- **Disk:** `python manage.py disk audit` и `disk cleanup --apply` (deploy-пул keep=2).
- **Controlled live rendered check (условие editable-preview R2-6, сразу после деплоя, rollback готов):**
  в каноническом тестовом чате «Тестовая» (`config/test_environment.py::TEST_CHAT_ID`, `-1005778012842`)
  через `tools.telegram_e2e` прогнать: preview-карточку, каждую field-кнопку (target/duration/action/proposal),
  естественную правку, confirm со старой карточки (должен быть отклонён `preview_changed`/alert),
  отказ правки опубликованного предложения; зафиксировать сырые message id. UI не считается проверенным
  до этой записи. Cleanup — только свои тестовые сообщения/сеансы.

## 11. Code-only rollback

- **Rollback target:** `599fe77eb` / **2.58.306** (предыдущий доставленный freeze).
- Последовательность: `git checkout 599fe77eb` → `venv/bin/python tools/release_manifest.py --effect rollback`
  (манифест запишет `previous_sha=8fcc95279` из текущего `.deploy/release.json`) → проверить
  (`deployed_sha == 599fe77eb`, `version == "2.58.306"`, `effect == "rollback"`) → `systemctl restart admin_bot`.
  Без перезаписи манифеста identity даст `sha_conflict`.
- Схема та же (v59), миграций нет, restore БД не требуется.
- Перед rollback безопасно отменить/дождаться активных директив и заказов, созданных под 2.58.307
  (grant `expires_at` — обычная колонка, DDL 0; новый код расширял срок в пределах лимитов).
- Branch-level revert не нужен: деплой `599fe77eb` эквивалентен и проще.

## 12. Остаточные (не блокирующие) наблюдения

- Replan: типизированное `task_parameters_required` пока не имеет buyer-facing consumer (вопрос+повтор
  после оплаты) — planner-side slice безопасен (fail-closed refund), но «clause 12» end-to-end
  закрывается отдельным seam-ом; в отчёте не выдаётся за доставленный UI.
- Interval term: коммерческий label `duration_seconds` в quote всё ещё считается от активации (короче
  фактического исполнения в пользу пользователя) — follow-up в quote/preview pipeline.
- Editable: `price_changed` (без смены revision) показывает unavailable, не fresh-card; legacy `/shop buy`
  остаётся whole-description edit (hidden compatibility path, fingerprint на confirm есть).
- `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface` — pre-existing (`direct.base.synthesizer`).
- Broad: 4 base-identical падения (§7) не связаны с изменёнными модулями.

## 13. Рабочие каталоги (retention)

- Release worktree `...\RELEASE-2-58-307-d78c383a9cd6-f67a8f44` — сохраняется до ревью/деплоя.
- Baseline worktree `...\RELEASE-2-58-307-BASE-96b7090e2b45-952f3ba9` (detached @ `599fe77eb`) —
  сохраняется до вердикта Reviewer, затем `unit-close`/`worktree remove` (без `--force`).
- Кандидатные worktree-ы не закрывались и не изменялись.

## 14. Итог

Release 2.58.307 собран на production-линии `599fe77eb`: девять одобренных единиц влиты real-merge
(все merge-родители в §1), версия `2.58.307` (5/9), пин `e7526810f638` и три печати пересчитаны один раз
из фактического реестра, `seal_integrity()` пуст, schema v59 без DDL, `services/database.py` байт-идентичен.
Targeted: 310 + 581 + 179 + 199 + 58/1 (pre-existing). Broad: candidate **1290/4** vs base **1173/8**;
все 4 падения candidate base-identical, 4 base-падения grant-тестов исправлены test-only `7d0789e98`
(включён осознанно, см. §1). REL-307-F1 из ревью `6ca4d5251` закрыт фиксом `8fcc95279` с RED/GREEN (§7).
**Product freeze `8fcc95279`; деплой не выполнялся. Ждёт ре-ревью и авторизованного деплоя.**
