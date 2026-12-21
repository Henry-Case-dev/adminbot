# R05-ROUTE — эффективное назначение подключений, резерв ответов и UI статуса

Ветка: `feature/r05-route-fallback`; worktree `/scratch/worktrees/b09e23f3a1543f6e/R05-ROUTE-d3caf0741cc2-d32af729`; база `090e3257dab72a0fbc6dc79f376340762538ed69` (release/2.58.373-r04).

## Что было воспроизведено до исправления

- `raw/before-fix-repro.json`: санитизированная production-подобная конфигурация (чат NanoGPT, явный резерв APINet DeepSeek, активная память NanoGPT/Google, старый env `EMBEDDING_BASE_URL=https://apinet.cloud/v1`). Старый код включал APINet в `embedding` из **неактивного env**, не считал сохранённый `models.llm_fallback_*` явным chat-назначением и возвращал `embedding_only_endpoint` до HTTP. Резерв исчезал из `answers/service` цепочек; `probe_block(direct_fallback)` не делал ни одного HTTP-запроса.
- Production read-only (2026-12-20): HEAD `090e3257...`, `APP_VERSION 2.58.373` (`raw/production-identity.txt`). Фактическая конфигурация (`raw/production-effective-config-sanitized.json`, без ключей): `models.embedding_base_url=https://api.nano-gpt.com/api/v1` (активна), env `EMBEDDING_BASE_URL=https://apinet.cloud/v1` (неактивна), `models.llm_fallback_base_url=https://apinet.cloud/v1`, модель `deepseek-v4.1-flash` (сохранено через старый редактор), `models.text_connections=""`.

## Причина

1. `configured_endpoint_capabilities` объединял hot/DB и env/settings без вычисления эффективного значения слота: неактивный env APINet попадал в `embedding`.
2. Явно сохранённая пара `models.llm_fallback_*` учитывалась только как `legacy_fallback`, а не как доказанное chat-назначение; проверка также теряла модель/назначение и принимала только URL.
3. Кэш health в `status_service` был ключом только `module_id`; не разделялся по назначению/подключению/пути/модели/ревизии и не защищал от позднего результата старого probe.
4. UI «Статус → Модели» смешивал локальный отказ назначения с ответом провайдера, показывал «Фолбэк» и не раскрывал техническую причину.

## Исправление

- `services/provider_routing.py`: единое эффективное разрешение слотов (`effective_value`), контекст назначений с учётом неактивных env/DB значений и ревизии конфигурации; `chat_capability_denial` принимает модель/назначение/роль/задачу/наследование/подключение. Явный сохранённый старый резерв (config base+model+credential) допустим на общем адресе только при отличии chat-модели от активной embedding-модели; унаследованный из env резерв и действительно embedding-only адрес по-прежнему запрещены до HTTP. Нет исключений по домену/бренду/префиксу модели. Добавлены безопасные снимки `collect_effective_slots` (source/enabled/purpose/api/endpoint с существенным путём/model/connection_id/revision, без токенов и заголовков).
- `services/model_slots.py`: назначение/роль/задача/наследование/ID подключения переносятся в `TextModelProfile` от сохранения до кандидата; purpose хранится в записи подключения, для старых записей совместимо читается принадлежность реестру текстовых подключений.
- `services/llm_client.py`, `services/llm_probe.py`, `services/summary_llm_supervisor.py`: единая проверка назначения с моделью/назначением; чат-probe использует штатный chat-запрос; синтетический отказ помечается `synthetic/result_source=config_denial/provider_checked=false`.
- `services/status_service.py`: реестр строит карточки из эффективных значений, «Резерв ответов», `purpose/api/slot/source/config_revision`, синтетический отказ отделён от проверенного ответа; ключ health-кэша включает purpose, connection, нормализованный endpoint/path, model, credential fingerprint и config revision; монотонные `_health_seq`/`_health_epoch` не сбрасываются при инвалидации, поэтому поздний старый probe (в т.ч. после save с той же ревизией и тем же ключом) не перезаписывает новый; инвалидация при сохранении routing-настроек.
- `web/api/routes.py`: `effective_slots` возвращается в `GET/PUT /api/model-routing` и сохраняется/перечитывается после save/reopen; routing save инвалидирует health-кэш.
- `web/app.js`, `web/index.html`, `web/static/neural/neural.css`: строки моделей показывают роль/провайдера/модель/результат/время; техническая причина раскрывается кнопкой (click/клавиатура, aria-expanded/controls), строки с подписями на телефоне; кнопка результата, ссылка перехода и summary фактических слотов имеют цель ≥44px на всех ширинах; локальный конфликт «Проверьте назначение подключения» открывает нужный редактор (direct/embeddings/service); различаются доступ/лимит/недоступность сервиса/несовместимость API; статусы «Не проверено» и «Резерв ответов»; блок фактических слотов с ревизией и человекочитаемой причиной неактивности; редактор подключения показывает и сохраняет назначение (Ответы в чате / Память), не-chat подключения не предлагаются для текстовых задач.

## Обязательные сценарии

| Сценарий | Тест |
|---|---|
| Явный DeepSeek резерв + активная память на другом адресе + старый APINet env | `test_r05_explicit_deepseek_reserve_survives_stale_apinet_embedding_env`, `TestR05StatusResolution::test_production_like_explicit_reserve_probes_chat` |
| Один адрес, две явные модели разных назначений; ошибка одной не портит другую | `test_r05_same_url_two_explicit_models_own_adapters_and_error_isolation` |
| Только embedding-подключение + унаследованный legacy URL → ноль chat-запросов | `test_embedding_only_legacy_fallback_is_rejected_for_chat_and_reserve`, `test_r05_embedding_only_plus_inherited_legacy_url_zero_chat_http`, `TestR05StatusResolution::test_synthetic_denial_separate_from_provider_result` |
| Два подключения одного хоста с разными путями/ключами | `test_r05_two_connections_same_host_different_paths_keys_isolated` |
| Смена назначения без рестарта + старый probe в полёте | `test_r05_purpose_change_and_inflight_stale_probe_do_not_overwrite`, `test_r05_invalidation_between_probes_same_key_discards_late_old_result`, `test_api_connection_purpose_save_reopen_snapshot_and_cache_invalidation` |
| Контролируемый отказ основной модели → фактический резерв | `test_r05_controlled_primary_failure_uses_actual_reserve_chat` |
| Совместимое чтение старой записи подключения | `test_r05_old_connection_record_without_purpose_compat_read_is_chat_only` |
| Кэш/UI-контракт | `test_health_cache_keys_split_by_purpose_connection_path_model_revision`, `tests/js/r05_route_ui_test.js` |

## Проверки

- `raw/pytest-r05-focused.txt`: **559 passed** (актуальный кандидат, команда указана в файле; включает `test_p0c_provider_routing_recovery.py`, `test_model_connections.py`, `test_status_service.py`, probe/client/model-role/task-routing/status-web контракты).
- `raw/pytest-r05-relevant.txt`: 539 passed, 4 failed — все 4 подтверждены на чистом архиве базы `090e...` (устаревшие ожидания тестов `test_settings_persistence_round1014`: `TestCatalogInvariant::test_counts_unchanged`, оба `test_global_config_save_*` из-за старой сигнатуры `_post_config_global`, `test_rag_block_cap_is_per_chat`); те же базовые падения `tests/test_status_section_ui_merge_round1019.py`, `tests/test_webapp_evol_w10_sections.py`, `tests/js/routing_test.js`, `tests/js/round1025_f5_models_test.js` не связаны с R05. Отдельно `tests/test_model_routing_registry_coverage.py` (2 теста) падает на базе из-за существующего BOM в `services/image_stars_credits_20261107.py` (файл не изменялся R05).
- `raw/syntax-node-checks.txt`: `py_compile` rc=0, `node --check web/app.js` rc=0, новые/затронутые node-контракты `R05-ROUTE-UI-OK` (включая `healthReasonText` для `not_configured`/локального конфликта и 44px CSS), `ADMIN-UI-R2-FULL-MIGRATION-OK`, `WAVE2-UX-TABS-OK`, `git diff --check base..HEAD` rc=0 (весь diff, включая evidence).
- `raw/ui-touch-measurements.json`: локальная Chromium-проверка отрисованного кандидата (синтетические `/api/*`, реальные `web/index.html`, `web/app.js`, CSS): 360/390/768/1280/1920, кнопка результата 44px, summary слотов 44/58px, ссылка 44px, горизонтального overflow нет; управление назначением подключения 44px, сохранение/перезагрузка меняет назначение и строку подключения; ссылка из статуса открывает direct-редактор.
- Дополнительно уточнено: подключение с явным не-chat назначением отклоняется до HTTP даже вне адресов активных embeddings (`purpose_not_chat`/`embedding_only_endpoint`); тест `test_r05_old_connection_record_without_purpose_compat_read_is_chat_only` проверяет это и `collect_effective_slots` для подключения с `purpose=embeddings`.
- `raw/after-fix-repro.json`: `PASS` — резерв в цепочках, `probe_block(direct_fallback)` уходит на `https://apinet.cloud/v1/chat/completions`.
- `raw/stale-probe-after.json`: независимый probe после исправления: `stale_overwrote_new:false`, кэш содержит новый `ok:true` результат после позднего старого `ok:false`.
- `raw/production-effective-slots-candidate.json`: снимок эффективных слотов кандидата на санитизированной production-конфигурации: `answers.reserve` enabled, source=config, purpose_evidence=explicit_saved_reserve; APINet и old fallback env в `inactive`; унаследованная embedding-модель отмечена `model_source=inherited` и `model_inherited_from`; ревизия `45677b04382c`.

## Live probe рабочего резерва (production, без изменения конфигурации)

- `raw/production-live-reserve-probe-256.json`: один минимальный `POST https://apinet.cloud/v1/chat/completions` с production-ключом резерва из PG (ключ не печатался), модель `deepseek-v4.1-flash`, сообщение «Reply with one short word: pong», `max_tokens=256`: HTTP 200, returned_model `deepseek-v4.1-flash-1017`, content получен, 2007 мс.
- Первая попытка (`raw/production-live-reserve-probe.json`, `max_tokens=16`) вернула HTTP 200, finish_reason=stop, content пуст (reasoning занял диагностический бюджет); это честно оставлено в evidence, не выдаётся за успех. В рабочем probe-контракте такой исход предусмотрен как `reasoning_only`, а не ошибка.
- Probe выполнен напрямую по production-адресу/учётным данным резерва; на production в этот момент развёрнут старый код `090e...`, поэтому это подтверждает работоспособность подключения/резерва, но не работу исправленного кода/UI на production.

## Остаточные ограничения и план R05-RELEASE

- Деплой/смена версии/изменение production-конфигурации в этой задаче не выполнялись.
- После независимого review и штатного деплоя R05-RELEASE: проверить `/healthz`, версию/static/ref; `GET /api/model-routing` — снимок `effective_slots` (APINet reserve enabled, purpose_evidence explicit_saved_reserve, неактивный env APINet в `inactive`); в «Статус → Модели» строка «Резерв ответов» показывает роль/провайдера/модель/результат/время и НЕ содержит локальный отказ; раскрытие причины по клику/клавиатуре на desktop/mobile; «Проверить» для `direct_fallback` отправляет `/chat/completions` и обновляет статус; проверить отсутствие `embedding_only_endpoint`/ложных OK в логах; при необходимости откат к предыдущей сборке. Контролируемый отказ primary в production не создавать — покрыт изолированным тестом.
- Отрисованный UI проверен локально в Chromium на синтетических API-данных (desktop/tablet/mobile 360–1920); живая проверка Telegram WebView/Android Mini App и реального production после штатного деплоя остаётся в R05-RELEASE.
