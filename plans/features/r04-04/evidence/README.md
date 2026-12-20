# R04-04 — случайность, статус и серверный выбор

Ветка: `feature/r04-04-qrng`. Product/tests/visual commit round-2 (clean candidate для rendered evidence): `ba61d5e00f5038d53632bd32de317bb0ce65a731`. Предыдущие product-коммиты: visual round-1 `144323027f6972021a36f7cc5fe370223fc833ec`, functional `4eb1260f67fb87b44af7b119289461d37c6d005b`, initial `4f84145e5408fb3b4f0c53cf6c1ac1c451c7dc5d`; evidence/probe provenance `a0e2005d67d3e5b9b26cc915bca125946f0411d2`. База: `382df005505f8198b5255a1c8a0d6b2a32d0d422` (deployed 2.58.370 `591674872`, canonical base). Версия не поднималась; deploy не выполнялся.

## Диагностика (сначала, параллельно с UI)

- Полная карта путей/функций, подтвержденные причины и обезличенная трасса — `diagnostics.md`.
- Production read-only снимок (без ключей, полного CRN, случайных значений и содержимого чатов) — `raw/production_diagnostics.json` (валидный JSON, проверен `python -m json.tool`).
- IBM падает не из-за маски CRN/черновика: сохранённый CRN валиден и не замаскирован, ключ/CRN передаются верно; IBM отклоняет доступ токена к экземпляру (`account ... does not have access to the instance`, read-only проверка 20.12). Последняя успешная партия IBM — 05.12, с 08.12 все job'ы `invalid_instance` (32 попытки). Текущий fingerprint IBM совпадает с партиями 29.11–05.12.
- `random.fallback_order=[]` в production — осознанно сохранённое пустое значение (23.11, `state=set`), не потеря сериализации/миграции; заводской порядок не подменяет его.
- Локальный откат разрешён (`memory.random_fallback_to_pseudorandom=true`), основной режим `quantum`, IBM без пригодного запаса → локальная выдача по политике; ANU (1053) и LfDR (1023) вне effective order и не расходуются.
- ANU «Проверено» было следствием старого `state=active` (активация 05.10), а не проверки доступа; LfDR имел запас, но check был отключен в HTML и отклонялся `/api/random/test` (422); ANU-scoped state содержал чужой код `invalid_instance` из dream-fallback.

## Round-1 independent findings — исправлено

1. **Route security-contract regression.** Локальная переменная в `web/api/routes.py` переименована `removed_keys_for_guard` → `reset_selector_keys`; `tests/routes_contract.py` больше не видит ложный helper check. `tests/test_mca10b_random_applications_block_d_round1041.py::test_blockE_f8_check_green_and_baselines` снова проходит на кандидате (ранее падал только кандидат; база проходила).
2. **LfDR healthy check state coherence.** `_apply_lfdr_check_health` обновляет состояние доступа LfDR по ручной проверке, не подменяя `last_success_at` (факт пополнения); `status_snapshot` после reload выводит согласованное состояние из свежей durable-проверки; UI `randomProviderStateInfo` считает свежую healthy-проверку `доступ проверен` и в session-, и в durable-пути, а ошибку — `проверка не прошла` с человеческой причиной в карточке/строке проверки. Тесты: `test_lfdr_check_state_coherent_after_reload_and_failure`, JS-блок (g).
3. **Fallback reason propagation / attribution.** `status_snapshot` отдаёт `fallback_reason`/`fallback_provider`/`blocker` для quantum-перехода и упорядоченные `skip_reasons`; `status_service` пробрасывает их; UI `_randomSourceView`/`randomActivityView` больше не теряют `skip_reasons`, summary/current state/forecast используют фактического провайдера каждого пропуска, показывают причину в последнем использовании; `randomUsesView` читает `details.fallback_reason`. Тесты: `test_matrix2...`, `test_multi_skip_transition_reasons_ordered`, JS single- и multi-skip (IBM→ANU, ANU empty→IBM invalid→LfDR).
4. **Check bound to config fingerprint.** `_record_check_result` сохраняет `config_fp` в событии `random_check` и in-memory; `status_snapshot` отсекает проверки другого fingerprint (IBM key/CRN, ANU key, LfDR стабильный `lfdr-public-v1`), сохраняя историю в `mca_events`; черновик (`persisted=false`) сохранённую проверку не перетирает, singleflight/cooldown сохранены. Тест: `test_ibm_check_fingerprint_bound_and_stale_filtered` (reload до/после смены ключа, черновик, история в events).
5. **Evidence/diagnostics (nonblocking).** `production_diagnostics.json` исправлен в валидный JSON; `rendered_before.json` переснят из канонического base `382df0055` через `git archive … web` (не `/workspace/adminbot`), `rendered_after.json` — с чистого кандидата; stale `last_fallback_at` обнуляется при очищенной причине (сервер и UI); `qrngPersist` проверяет `randomUiToken` (scope/tab/module) в дополнение к `scopeEpoch` — покрыто JS-тестом; этот README и `tests_summary.txt` обновлены с честными счётчиками и списком pre-existing падений.


## Visual round-1 findings — исправлено

1. **Явный локальный режим сразу обновляет сводку/цепочку/карточки без reload.** `saveConfigItem` для random-ключей вызывает `_applyRandomConfigSideEffects`: для `memory.random_source=pseudorandom` немедленно применяет оптимистичную проекцию (`_applyLocalRandomModeProjection`: `selected/effective=pseudorandom`, `blocker/fallback/skip` очищены, forecast локальный), затем сверяет `/api/status`; при возврате в `quantum` до ответа показывает честную загрузку. Покрыто JS-тестом (j) и rendered-сценарием `explicit_local`: после выбора селектора без reload — `Выбран локальный режим.` / `Квантовые источники не опрашиваются — выбран локальный режим.` / «Сейчас используется» `локальный генератор (выбран в настройках)` / цепочка `локальный (режим выбран)` / badge `выбран локальный режим`; в chat-scope тот же немедленный результат (rendered `scope.chat_local`).
2. **LfDR healthy check согласован во всех путях (session + reload).** Серверная `_apply_lfdr_check_health` + fingerprint-bound durable check (functional round-1) и UI `checkHealthy/checkFailed` дают `доступ проверен` одновременно в badge, main row, state text, строке последней проверки и результате; после reload durable last_check сохраняет `доступ проверен`; ошибка даёт `проверка не прошла`/причину. Rendered-сценарий проверяет `не проверено` отсутствует в badge/state/summary row при наличии `доступ проверен`, и повторно после reload; JS-тесты покрывают session, durable, error.
3. **Switch scope на Random загружает статус новой области.** `_isRandomSettingsActive()` + `setActiveChat`/watch.activeChatId/setTab теперь запускают `loadStatus()` для активной страницы «Случайность» при смене области и возврате; старые запросы отбрасываются `scopeEpoch`/AbortController/`_statusToken`; UI показывает `data-random-status-kind` (`loading` — `Загружаем состояние случайности…`, строки `загрузка…`; `error` — `Не удалось получить состояние случайности: …`, строки `ошибка загрузки`, кнопка `Повторить загрузку`; `ready` — данные). Rendered-сценарий: delayed full status → loading → chat data; chat explicit local → immediate local; `status_http=503` → error + retry → ready data без reload. JS-тест проверяет вызов loadStatus при `setActiveChat`, notice loading/error, и отбрасывание позднего ответа старого scope.


## Round-2 findings — исправлено

1. **Local→quantum: честная загрузка вместо stale local.** В `_applyLocalRandomModeProjection` предыдущее `selected_source` фиксируется ДО изменения (`wasLocal`); при возврате из локального режима `statusData.random` немедленно очищается (`null`), `statusError/statusDetailError` сбрасываются, поэтому `randomStatusNotice()` показывает `loading`, badge/rows `загрузка…`, line 3 `Загружаем состояние случайности…`, now/chain/forecast не показывают stale `локальный режим`. После ответа `/api/status` проекция сверяется с сервером; при ошибке — честный `error` с кнопкой повтора и без маскировки stale local. Добавлен deterministic JS-тест (l) и rendered-сценарий `return_quantum`: delayed 1500 ms `loading` → `ready` (IBM + локальный fallback) → `status_http=503` error/retry → `ready`.
2. **Random reload slow full-status: без self-abort и stuck idle.** В `setTab` запуск `loadStatus` для `mod_random` перенесён в else-ветку ПОСЛЕ `_abortStatusRequests('leave')` и выполняется также при частичном `statusData` без `random` (`!statusData || !statusData.random`); при уходе с Random на другую вкладку abort сохранён. Reload с задержкой full `/api/status` 1500 ms теперь показывает `loading` (`Загружаем состояние случайности…`, строки `загрузка…`) и затем данные; reload с `503` показывает error+retry и восстанавливается по кнопке. JS-тест (m) проверяет порядок `abort`→`loadStatus` и сохранение abort при уходе; rendered-сценарий `slow_reload` проверяет loading→ready→error/retry.

## Реализация

### Сервер
- `services/mca_random_source.py`: `ProviderResolution` с `skip_reasons`/`fallback_reason`; причина перехода пишется в draw-журнал и отдается в статусе; IBM access-denial классифицируется как `permission_denied` отдельно от `invalid_instance`; IBM access check: singleflight+cooldown, черновик не меняет сохранённый health/config; `last_check*` (durable `random_check` с `config_fp`), `last_refill*`, `last_use`, `forecast`; LfDR check через существующий `LfdrClient` (фиксированный URL, origin-guard, валидация типа/диапазона/длины/пустого тела, таймаут, breaker/min-interval, cooldown/singleflight), без записи партии/расхода/refill/квоты; `_mark_fallback` пишет ANU-state только для ANU; stale foreign/old-fingerprint коды не текущие; stale `last_fallback_at` очищается.
- `services/status_service.py`: pass-through новых полей, scoped `last_use` (global admin/разрешенный чат; чужим ролям не раскрывается), `last_event_at/kind`.
- `services/mca_exploration.py`: `actual_provider` + `fallback_reason` в `random.uses` событиях.
- `web/api/routes.py`: `/api/random/test` принимает `lfdr`; глобальный `POST /api/config` `mode=inherit` для `random.primary_provider` / `random.fallback_order` / `random.fallback_enabled` (атомарное удаление строки → заводское значение; прочие ключи по-прежнему 422), права/optimistic guard сохранены; имя локальной переменной не ломает routes-contract.

### UI
- `web/app.js`, `web/index.html`, `web/static/app.css`:
  - три строки сводки: выбранный режим/основной источник + резерв, последний запрос с датой/источником/причиной, текущее препятствие и действие; отдельно прогноз следующего запроса и дата последнего события;
  - warning под тумблером при включенном резервировании с пустой цепочкой; предпросмотр итоговой цепочки с локальным откатом; «Проверить IBM», «Настроить резерв», сброс primary/резерва к наследованию;
  - один редактор каждого параметра; адаптивные строки провайдеров без обрезки (320–1600; на узком — отдельные строки);
  - карточки IBM/ANU/LfDR разделяют «Ключ», «Последняя проверка доступа», «Последнее пополнение»; IBM read-only доступ не запускает QPU; измерение IBM — явное подтверждаемое действие с предупреждением о квоте;
  - LfDR-кнопка разблокирована через существующий `/api/random/test`, показывает время/результат/повтор; диагностическая выборка не расходует запас;
  - единые провайдерные имена/состояния/время во всех представлениях; удалён жёсткий `квантовый (ANU)`; причины переходов атрибутированы фактическим провайдерам;
  - поздние ответы проверок/сохранения из старого scope/вкладки отбрасываются (`randomUiToken` + `scopeEpoch`); ошибка восстанавливает кнопку.

Промпты, вероятности действий, личность, ключи и платный режим не изменялись.

## Матрица R04-04.4 (управляемые ответы адаптеров)

| # | Условие | Результат | Доказательство |
|---|---|---|---|
| 1 | IBM доступен, запас пригоден | Выдача IBM, расход только IBM | `test_matrix1_ibm_available_consumes_only_ibm` |
| 2 | IBM отказал, ANU→LfDR, ANU пригоден | Выдача ANU + `fallback_reason=invalid_instance`, status blocker/fallback_provider/skip_reasons согласованы | `test_matrix2_ibm_failure_falls_to_anu_with_reason` |
| 3 | IBM+ANU недоступны, LfDR пригоден | Выдача LfDR, имя LfDR QRNG; multi-skip причины упорядочены по провайдерам | `test_matrix3_falls_to_lfdr_and_names_it`, `test_multi_skip_transition_reasons_ordered`, JS |
| 4 | Явно пустой резерв, локальный откат | Локальная выдача, ANU/LfDR не расходуются | `test_matrix4_explicit_empty_reserve_uses_local_without_other_pools` |
| 5 | Все разрешенные недоступны, откат выключен | `deferred`, без скрытого PRNG, пулы целы | `test_matrix5_all_unavailable_local_fallback_off_defers` |
| 6 | Явно выбран локальный режим | Локальный по настройке, без ложной аварии IBM | `test_matrix6_explicit_local_mode_no_ibm_alarm` + JS |
| 7 | Нет/старое событие | `last_use=None`/дата события отдельно; без свежего подтверждения | `test_matrix7_no_fresh_confirmation_and_separate_last_event` |
| 8 | Источник восстановился | Приоритетный IBM снова выбран первым | `test_matrix8_recovered_source_returns_to_priority` |
| 9 | LfDR ошибка/таймаут/пустое/повреждённое/валидно | Различимые блокеры, повтор/singleflight/cooldown, запас/draws не изменены; healthy check → state active/checked после reload, error → degraded/reason | `test_matrix9_lfdr_check_results_and_no_reserve_change`, `test_matrix9_lfdr_check_singleflight_and_cooldown`, `test_lfdr_check_state_coherent_after_reload_and_failure`, API, JS |
| 10 | Сохранение/открытие, смена области/роли | Явный `[]` vs absent сохраняются; сброс к наследованию удаляет строку; посторонняя настройка не трогает резерв; секреты не эхо; RBAC global admin; stale-контекст сохранения | `tests/test_r04_04_qrng_api.py`, `tests/test_qrng_p3_selector.py`, JS (stale response/persist) |

## Проверки (`raw/tests_summary.txt`)

- JS `node --check web/app.js` + Python compile + `git diff --check` — OK.
- 8 JS-наборов (включая новый `tests/js/r04_04_random_ui_test.js` и расширенные проверки round-1) — PASS.
- `tests/test_mca10b_random_applications_block_d_round1041.py::test_blockE_f8_check_green_and_baselines` (route-contract/F8) — PASS (candidate-fixed).
- Новые Python тесты `tests/test_r04_04_qrng_matrix.py` + `tests/test_r04_04_qrng_api.py`: **19 passed**.
- Расширенный 18-файловый набор random/QRNG Python: **398 passed, 5 failed**. Все 5 падений — pre-existing на базе `382df0055` (подтверждено независимым base-логом `review-source-inputs-admin-ui-r2-corrective-04/r04-04-functional/raw/py_failing6_base.log`: там `5 failed, 1 passed`):
  - `test_qrng_p1_isolation.py::TestRandomBatchProvenanceMigration::test_columns_and_step_registry` (user_version 65 vs устаревшее ожидание 48);
  - `test_qrng_p1_isolation.py::TestRandomBatchProvenanceMigration::test_idempotent_and_legacy_rows_preserved` (то же);
  - `test_qrng_p1_isolation.py::TestProviderOperationRbac::test_api_status_has_no_key_fingerprint` (pre-existing `map_fingerprint` в `random.field`, одинаково на базе);
  - `test_mca10a_random_source_block_c_round1037.py::TestCatalogContract::test_settings_defaults` (pre-existing Settings count);
  - `test_mca10a_random_source_block_e_round1037.py::test_reason_codes_additive_only` (pre-existing unmapped reason codes).
  Ранее шестое падение (`test_blockE_f8_check_green_and_baselines`) было регрессией кандидата и теперь исправлено/проходит.
- `raw/rendered_before.json` (из `git archive 382df0055 web`, root `/tmp/opencode/r04-base-382`, `git_commit=base-archive-382df0055…`, `worktree_status=[]`) и `raw/rendered_after.json` (root — этот worktree, `git_commit=ba61d5e00f5038d53632bd32de317bb0ce65a731`, `worktree_status=[]`): одинаковый production-like fixture combo (IBM `invalid_instance` без запаса, явный пустой резерв, локальный откат, ANU 1053, LfDR 1023) на ширинах **320, 360, 390, 412, 768, 1024, 1366, 1440, 1600** CSS px; UI не содержит зашитых значений примера.
  - after: 0 ошибок страницы, 0 горизонтального переполнения `document`/`main`, `providerRowsOverflow=[]`, 3 строки сводки на всех ширинах; warning под тумблером виден; LfDR-кнопка активна (`Проверить подключение`), draft preview `Итоговая цепочка после сохранения: IBM Quantum → локальный (псевдослучайный, откат)`; строки провайдеров на узких ширинах разложены отдельно без обрезки.
  - after `interactions`: explicit local (1440) — немедленная локальная сводка/цепочка/now без reload; local→quantum — при задержке full 1500 ms сначала `loading` (`Загружаем состояние случайности…`, badge/rows `загрузка…`, без stale local), затем `ready` (IBM + локальный fallback), при `503` — error/retry → ready; LfDR success (1440) — badge/main row/state/last check/result `доступ проверен` + reload; scope switch — `loading` → chat data → chat explicit local немедленно → `status_http=503` error/retry → ready; slow reload — `loading` → ready, `503` error/retry → ready. Скриншоты `after_local_1440.jpg`, `after_return_quantum_{loading,ready,error,retry}_1440.jpg`, `after_lfdr_1440.jpg`, `after_lfdr_reload_1440.jpg`, `after_scope_{loading,data,chat_local,error,retry}_1440.jpg`, `after_reload_slow_{loading,ready}_1440.jpg`, `after_reload_{error,retry}_1440.jpg`.
  - before: строк сводки нет, LfDR-кнопка `disabled=True`, прежняя карточка без warning/предпросмотра/сброса.
  - Скриншоты: `shots/before_random_*.jpg`, `shots/after_random_*.jpg` + interaction shots (61 файл; summary/keys/diag на 390/1440, draft на 390, round-2 local→quantum/reload сценарии). Headless Chromium; Telegram Web/Android/Desktop не проверялись.

## Что остаётся live / postdeploy / заблокировано

- Production не изменялся и не деплоился. После доставки по R04-06 нужны postdeploy-проверки: `/api/status.random` (новые поля, согласованность check/state), живая проверка LfDR через `POST /api/random/test` в разрешённом контексте без изменения запаса и подтверждение реальной выдачи через штатного потребителя (в тестовом контексте или по свежему естественному событию) с сопоставлением движения запаса. Успешная проверка доступа/старый запас/локальная выдача не объявляются исправлением всего QRNG.
- IBM в production остаётся недоступен по доступу к сохранённому экземпляру (read-only проверка 20.12: account не имеет access к instance). Автоматически ключи/CRN/платный режим не менялись; требуется авторизованное действие владельца (согласовать аккаунт ключа и экземпляр/CRN либо выбрать ANU/LfDR резерв / сбросить пустой резерв).
- Пустой резерв `[]` в production оставлен как есть (осознанное значение); UI показывает предупреждение и даёт сбросить к наследованию/настроить ANU/LfDR.
- Реальный внешний endpoint LfDR из production не вызывался (только контролируемые ответы адаптера; read-only production касалась IBM check). Нужна postdeploy-проверка LfDR без записи в запас.
- Реальные Telegram Android/Desktop и production UI не проверялись в этой задаче; визуальная приёмка — local fixture только.
