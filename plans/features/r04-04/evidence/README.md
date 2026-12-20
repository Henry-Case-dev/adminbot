# R04-04 — случайность, статус и серверный выбор

Ветка: `feature/r04-04-qrng`. Product commit: `4f84145e5408fb3b4f0c53cf6c1ac1c451c7dc5d`. База: `382df005505f8198b5255a1c8a0d6b2a32d0d422` (master = deployed 2.58.370 `591674872` + evidence-only delta). Версия не поднималась; deploy не выполнялся.

## Диагностика (сначала, параллельно с UI)

- Полная карта путей/функций, подтвержденные причины и обезличенная трасса — `diagnostics.md`.
- Production read-only снимок (без ключей, полного CRN, случайных значений и содержимого чатов) — `raw/production_diagnostics.json`.
- Подтверждено: IBM падает не из-за маски CRN/черновика — сохранённый CRN валиден и не замаскирован, ключ/CRN передаются верно; IBM отклоняет доступ токена к экземпляру (`account ... does not have access to the instance`, read-only проверка 20.12). Последняя успешная партия IBM — 05.12, с 08.12 все job'ы `invalid_instance` (32 попытки). Текущий fingerprint IBM совпадает с партиями 29.11–05.12.
- `random.fallback_order=[]` в production — осознанно сохранённое пустое значение (23.11, `state=set`), не потеря сериализации/миграции; заводской порядок не подменяет его.
- Локальный откат разрешён (`memory.random_fallback_to_pseudorandom=true`), основной режим `quantum`, IBM без пригодного запаса → локальная выдача по политике; ANU (1053) и LfDR (1023) вне effective order и не расходуются.
- ANU «Проверено» было следствием старого `state=active` (активация 05.10), а не проверки доступа; LfDR имел запас, но check был отключен в HTML и отклонялся `/api/random/test` (422); ANU-scoped state содержал чужой код `invalid_instance` из dream-fallback.

## Реализация

### Сервер
- `services/mca_random_source.py`:
  - единый `ProviderResolution` с `skip_reasons`/`fallback_reason`; причина перехода (например, `invalid_instance`) записывается в draw-журнал и отдается в статусе;
  - IBM: классификация отказа доступа (`permission_denied`) отдельно от `invalid_instance`; singleflight+cooldown read-only проверки доступа; черновик не меняет сохранённый health/config; stale-ошибка старого fingerprint не показывается как текущая; сохранённый `last_check` (durable `random_check` event) отдельно от `last_refill`;
  - ANU/LfDR: отдельные check/refill/use; `_mark_fallback` пишет ANU-state только для ANU; чужие/устаревшие коды не атрибутируются ANU; LfDR check через существующий `LfdrClient` (фиксированный URL, origin-guard, валидация типа/диапазона/длины/пустого тела, таймаут, breaker/min-interval, cooldown/singleflight), без записи партии/расхода/refill/квоты;
  - provider DTO: `last_check*`, `last_refill*`, `last_use`, `forecast`, `skip_reasons`, `last_event_at/kind`.
- `services/status_service.py`: pass-through новых полей, scoped `last_use` (global admin/разрешенный чат; чужим ролям не раскрывается), `last_event_at/kind`.
- `services/mca_exploration.py`: `actual_provider` + `fallback_reason` в `random.uses` событиях (без второго механизма).
- `web/api/routes.py`: `POST /api/random/test` принимает `lfdr`; глобальный `POST /api/config` `mode=inherit` для `random.primary_provider` / `random.fallback_order` / `random.fallback_enabled` (атомарное удаление строки → заводское значение; прочие ключи по-прежнему 422), optimistic/permission guard сохранены.

### UI
- `web/app.js`, `web/index.html`, `web/static/app.css`:
  - три строки сводки в начале карточки: выбранный режим/основной источник + резерв, последний запрос с датой/источником, текущее препятствие и действие; отдельно прогноз следующего запроса и дата последнего события;
  - явный warning под тумблером при включенном резервировании с пустой цепочкой; предпросмотр итоговой цепочки с локальным откатом перед сохранением; кнопки «Проверить IBM» и «Настроить резерв»; сброс primary/резерва к наследованию;
  - один редактор каждого параметра; провайдерные строки без обрезки, на узком экране имя/состояние/запас отдельными строками (CSS grid + container query + media fallback 320–1600);
  - карточки IBM/ANU/LfDR разделяют «Ключ», «Последняя проверка доступа», «Последнее пополнение»; IBM read-only доступ не запускает QPU; измерение IBM остаётся явным подтверждаемым действием с предупреждением о квоте;
  - LfDR-кнопка разблокирована через существующий `/api/random/test`, показывает время/результат/повтор; диагностическая выборка не расходует запас;
  - все представления (Статус, «Случайность», recent draws, random.uses, `/api/status.quantum`) используют единые провайдерные имена/состояния; удалён жёсткий `квантовый (ANU)`;
  - поздние ответы проверок/сохранения из старого scope/вкладки отбрасываются (`randomUiToken`); ошибка восстанавливает кнопку.

Промпты, вероятности действий, личность и настройки ключей/платного режима не изменялись.

## Матрица R04-04.4 (управляемые ответы адаптеров)

| # | Условие | Результат | Доказательство |
|---|---|---|---|
| 1 | IBM доступен, запас пригоден | Выдача IBM, расход только IBM | `tests/test_r04_04_qrng_matrix.py::test_matrix1_ibm_available_consumes_only_ibm` |
| 2 | IBM отказал, ANU→LfDR, ANU пригоден | Выдача ANU + `fallback_reason=invalid_instance` | `test_matrix2_ibm_failure_falls_to_anu_with_reason` |
| 3 | IBM+ANU недоступны, LfDR пригоден | Выдача LfDR, имя LfDR QRNG в статусе/провайдере | `test_matrix3_falls_to_lfdr_and_names_it` |
| 4 | Явно пустой резерв, локальный откат | Локальная выдача, ANU/LfDR не расходуются | `test_matrix4_explicit_empty_reserve_uses_local_without_other_pools` |
| 5 | Все разрешенные недоступны, откат выключен | `deferred`, без скрытого PRNG, пулы целы | `test_matrix5_all_unavailable_local_fallback_off_defers` |
| 6 | Явно выбран локальный режим | Локальный по настройке, без ложной аварии IBM | `test_matrix6_explicit_local_mode_no_ibm_alarm` + `tests/js/r04_04_random_ui_test.js` |
| 7 | Нет/старое событие | `last_use=None`/дата события отдельно; без свежего подтверждения | `test_matrix7_no_fresh_confirmation_and_separate_last_event` |
| 8 | Источник восстановился | Приоритетный IBM снова выбран первым | `test_matrix8_recovered_source_returns_to_priority` |
| 9 | LfDR ошибка/таймаут/пустое/повреждённое/валидно | Различимые `provider_unavailable`/`timeout`/`validation_failed`/`healthy`, повтор/singleflight/cooldown, запас и draws не изменены | `test_matrix9_lfdr_check_results_and_no_reserve_change`, `test_matrix9_lfdr_check_singleflight_and_cooldown`, `tests/test_r04_04_qrng_api.py`, `tests/test_qrng_p2_lfdr.py` |
| 10 | Сохранение/открытие, смена области/роли | Явный `[]` vs absent сохраняются; сброс к наследованию удаляет строку; посторонняя настройка не трогает резерв; секреты не эхо; RBAC global admin | `tests/test_r04_04_qrng_api.py`, `tests/test_qrng_p3_selector.py`, `tests/js/r04_04_random_ui_test.js` (stale context) |

## Проверки

- `raw/tests_summary.txt`: JS syntax + 8 JS-наборов (включая новый `r04_04_random_ui_test.js`) — OK; целевые Python наборы — **237 passed**. Отдельно известно о pre-existing падении `test_mca10a_random_source_block_e_round1037.py::test_reason_codes_additive_only` (воспроизводится и на базе `/workspace/adminbot`).
- `raw/rendered_before.json` / `raw/rendered_after.json`: локальный loopback fixture (реальные `web/` файлы worktree; production-like комбо: IBM `invalid_instance` без запаса, явный пустой резерв, локальный откат, ANU 1053, LfDR 1023) на ширинах **320, 360, 390, 412, 768, 1024, 1366, 1440, 1600** CSS px. До/после — одинаковый payload; UI не содержит зашитых значений примера.
  - after: 0 ошибок страницы, нет горизонтального переполнения `document`/`main` ни на одной ширине, `providerRowsOverflow=[]`, warning под тумблером видим, LfDR-кнопка активна и `Проверить подключение`, 3 строки сводки на всех ширинах, на 320/360/390/412/768 строки провайдеров разложены отдельными строками; на 1024+ — в одну строку без обрезки; draft preview: `Итоговая цепочка после сохранения: IBM Quantum → локальный (псевдослучайный, откат)`.
  - before: тех же строк сводки нет, LfDR-кнопка `disabled=True`, прежняя карточка без warning/предпросмотра/сброса.
  - Скриншоты: `shots/before_random_*.jpg`, `shots/after_random_*.jpg` (включая summary/keys/diag на 390/1440 и draft на 390). Это headless Chromium; Telegram Web/Android/Desktop не проверялись.
- `git diff --check` — чисто.

## Что остаётся live / postdeploy / заблокировано

- **Production не изменялся**: кандидат не задеплоен. После доставки по R04-06 нужны postdeploy-проверка: `/api/status.random` (новые поля, статус LfDR check), живая проверка LfDR через штатный `POST /api/random/test` в разрешённом контексте и подтверждение реальной выдачи через штатного потребителя (в тестовом контексте или по свежему естественному событию) с сопоставлением движения запаса; успешная проверка доступа/старый запас/локальная выдача не объявляются исправлением всего QRNG.
- **IBM в production остаётся недоступен по доступу** к сохранённому экземпляру: текущая конфигурация IBM (ключ+CRN) отвергается IBM как отсутствие доступа к instance (read-only проверка 20.12). Автоматически ключи/CRN/платный режим не менялись. Требуется авторизованное действие владельца (сверить аккаунт ключа и экземпляр/CRN IBM либо выбрать ANU/LfDR резерв / сбросить пустой резерв).
- Пустой резерв `[]` в production оставлен как есть (осознанное значение); UI теперь показывает предупреждение и даёт сбросить к наследованию/настроить ANU/LfDR.
- LfDR реальный внешний endpoint из production не вызывался (только контролируемые ответы адаптера; production read-only касалась IBM check). Нужна postdeploy-проверка LfDR без записи в запас.
- Реальные Telegram Android/Desktop и production UI не проверялись в этой задаче; визуальная приёмка — local fixture только.
