# IMG-SIM-01 — независимое ревью симулятора внешнего провайдера изображений

- **Дата:** 2026-12-05.
- **Кандидат:** `728fc30494a2f680eaefcbea19914492b9fa7810` (`feat/image-provider-simulator`).
- **База:** `9c4caa67e4624da74f76ff4beec73e6c13bf3000` (2.58.308).
- **Ревью-ветка:** `review-image-provider-simulator` (создана от кандидата; изменён только этот отчёт).
- **Источник требований:** `plans/owner_inputs/2026-12-05-image-provider-test-simulation.md` (§3–§5, §7, §9, §10, §13, §15), `AGENTS.md` §5.1.
- **Вердикт:** **NEEDS_FIXES** (блокеры B1–B3 ниже).

## 1. Что проверено независимо

Проверял фактический кандидат, а не отчёт Builder: границу подмены, вызовы
`image_generation`/`cover_style_edit`/`media_execution`, тестовый оракул,
fail-closed, изоляцию от пользователя и от текстовых/Vision/memory-контуров,
отсутствие семантического хардкода, финансовые вызовы, наблюдаемость и
заявленные пробелы. Дополнительно выполнил три собственных counterexample-пробы
(ниже), не входящие в тестовый набор Builder.

## 2. Блокеры

### B1. Fail-closed не покрывает provider discovery: при ON-флаге и потерянном/чужом контексте создаётся реальный сетевой клиент

**Ожидалось (п.2 задания, §5 контракта):** при включённой симуляции и
отсутствующем/чужом контексте нет ни платного fallback, ни сетевого клиента,
включая image-fallback.

**Фактически:** `maybe_media_fallback()` сначала вызывает
`adapter.discover_capabilities(model)` и только потом делает
`submit_generation()` — `services/media_execution.py:853-863`. Для NanoGPT
`discover_capabilities()` при отсутствии **edit**-контекста уходит в реальный
`discover_models()`, который создаёт `httpx.AsyncClient`
(`services/media_execution.py:416-427`). Синтетические discovery-ответы
возвращаются только при наличии `current(OPERATION_EDIT)` —
`services/image_provider_sim.py:871-877` и `905-911`. Аналогично
`resolve_edit_route()` вызывает `_discover_endpoints_for_route()` до
fail-closed POST — `services/cover_style_edit.py:297-299`, а
`_discover_endpoints()` создаёт `httpx.AsyncClient` при отсутствии
edit-контекста — `services/media_execution.py:465-485`.

**Собственная проба 1 (generate + fallback):** флаг ON, контекста нет,
`IMAGE_FALLBACK_BASE_URL=https://nano-gpt.com/api/v1`,
`IMAGE_FALLBACK_MODEL=fallback-model`, `httpx.AsyncClient` заменён на
фиксирующую «бомбу». Результат:

```text
result None simulation_context_lost
network_client_attempts ['AsyncClient']
discover_calls ['discover_models']
sim_calls 0
```

**Собственная проба 2 (edit, NanoGPT):** флаг ON, edit-контекста нет,
`base_url=https://nano-gpt.com/api/v1`, `httpx.AsyncClient` — «бомба»:

```text
result False route_unverified
network_client_attempts ['AsyncClient']
```

**Влияние:** в сценарии «контекст потерян» и в fallback-контуре всё ещё
выполняется внешний запрос метаданных провайдера. Платной генерации нет
(она действительно fail-closed), но требование «нет сетевого клиента» и
изоляция тестового контура нарушены; discovery может загрязнять
capability-кеш/маршрутные кеши. Текущий тест
`test_generate_no_paid_fallback` проверяет только путь без настроенного
fallback (`tests/test_image_provider_sim.py:437-443`), поэтому дефект не
ловит.

**Требуемое исправление:** при `simulation_enabled()` discovery для
generate/edit/fallback должен либо отдаваться симулятором, либо завершаться
fail-closed без создания клиента. `maybe_media_fallback()` и
`resolve_edit_route()` не должны вызывать реальный discovery при
включённой симуляции без соответствующего контекста. Добавить регрессионные
тесты с настроенным `IMAGE_FALLBACK_*`, NanoGPT base URL и
`httpx.AsyncClient`-«бомбой».

### B2. Доверенный контекст не ограничен беседой: активация для «Тестовой» симулирует другие чаты

**Ожидалось (§5: «Не распространять тестовые настройки на другие беседы»):**
контекст, активированный для канонической тестовой беседы, не должен
подменять генерацию в других беседах.

**Фактически:** `intercept(operation)` принимает только операцию
(`services/image_provider_sim.py:358-369`); `current()` выбирает контекст
только по операции (`:351-355`); `activate()` сохраняет `chat_id`, но нигде
его не сверяет (`:312-329`). `image_generation._http_request()` вызывает
`intercept(OPERATION_GENERATE)` без `chat_id` (`services/image_generation.py:1164-1166`).
Durable-маркер также хранится по операции, а не по чату
(`services/image_provider_sim.py:270-309`).

**Собственная проба 3:** контекст активирован с
`chat_id=-1005778012842` (каноническая «Тестовая»), генерация вызвана для
`chat_id=123456789`:

```text
other_chat_ok True bytes 154
recorded_chat_id -1005778012842
sim_calls 1
```

**Влияние:** при включённом флаге и durable/глобальном контексте любой
пользователь любого чата получает синтетическое изображение или
симулированную ошибку вместо реального провайдера. Это прямое нарушение
изоляции тестового контура; в живой приёмке это может затронуть реальные
беседы.

**Требуемое исправление:** передавать `chat_id` в `intercept()` и требовать
совпадения `context.chat_id` с чатом операции; для `None`/чужого чата —
fail-closed без сети. Либо явно закрепить и доказать отдельный изолированный
процесс, в котором включён флаг, и не допускать его влияния на production
беседы. Добавить тест на несовпадающий/пустой `chat_id`.

### B3. Наблюдаемость симулятора заявлена, но событие не эмитится

**Ожидалось (§13):** по evidence можно установить, использован симулятор или
настоящий провайдер, и фактический маршрут.

**Фактически:** `_emit_call_event()` вызывает
`emit_agentic_event("IMAGE_PROVIDER_SIMULATED", ...)`
(`services/image_provider_sim.py:663-680`), но `IMAGE_PROVIDER_SIMULATED`
отсутствует в закрытом `AGENTIC_EVENT_TYPES`
(`services/agentic_events.py:136-138`), а `emit_agentic_event()` при
неизвестном событии делает ранний `return`
(`services/agentic_events.py:390-391`). Проверка:

```text
in_types False
fields False
```

`SimulatedCall` хранится только в памяти процесса (`_CALLS`,
`services/image_provider_sim.py:248, 372-374`); в live-процессе его нет в
Inspector/логах. Утверждение evidence «an `IMAGE_PROVIDER_SIMULATED` agentic
event carries only R17-safe fields»
(`plans/features/epic-living-personality/evidence/image-provider-sim-01.md:63`)
не соответствует коду.

**Влияние:** live-приёмка не сможет доказать из существующей наблюдаемости,
что маршрут был симулирован, а не оплачен; §13 не выполнен.

**Требуемое исправление:** зарегистрировать событие и его R17-поля в
`AGENTIC_EVENT_TYPES`/`EVENT_FIELDS` либо использовать существующее
`IMAGE_GENERATION_COMPLETE`/`IMAGE_GENERATION_FAILED` с явным
`source=simulated` (и полями модели/route), затем тестом проверить реальную
эмиссию.

## 3. Что прошло проверку

- **Граница подмены в целом узкая.** Подменяются только внешние вызовы:
  `image_generation._http_request` (`:1154-1174`), CDN download
  (`:1436-1459`), `cover_style_edit._post_json/_get_bytes` (`:326-347`),
  provider discovery (`media_execution.py:440-469`). `image_generation`,
  `image_edit`, разбор ответа, артефакты, delivery и бюджеты не заменены.
- **OFF-маршрут не изменён:** `simulation_enabled()` по умолчанию `False`
  (`config/settings.py:1238-1241`); `intercept()` возвращает `None`
  (`image_provider_sim.py:364-365`). Тесты
  `test_disabled_intercept_is_none` и
  `test_disabled_ignores_stale_durable_state` проходят.
- **Сценарий не выбирается по промпту:** `next_scenario()` берёт только
  доверенный контекст (`image_provider_sim.py:171-176`); тесты
  `test_error_word_in_prompt_does_not_change_scenario` и
  `test_success_word_in_prompt_does_not_change_scenario` проходят.
- **Пользовательской активации нет:** в `handlers/`, `web/`, `services/`
  вне четырёх разрешённых файлов нет импорта модуля; в tool-schema нет
  simulation-инструмента (`test_no_user_activation_path`,
  `test_no_simulation_tool_schema`).
- **Симулятор формирует валидные PNG/JPEG** в этой среде (ffmpeg найден),
  размеры/пропорции, b64/url, задержка; edit получает base+refs, пишет
  sha256/порядок и использует размер исходника; все заявленные сценарии
  присутствуют в коде. 3 входных изображения (base + 2 refs) проверены в
  `test_edit_with_references`.
- **Финансовые вызовы** `produce_artifact`/`deliver_artifact` идут через
  реальные call-site'ы; тесты проверяют reserve→commit, release при сбое,
  paid shared consume/release и idempotent replay.

## 4. Фактические прогоны

| Проверка | Результат |
|---|---|
| RED на базе `9c4caa67e` (новый тест-файл в отдельном worktree) | `1 error` — `ImportError: cannot import name 'image_provider_sim' from 'services'` |
| `tests/test_image_provider_sim.py` на кандидате | **48 passed** in 3.95s |
| `tests/test_image_generation_round1023.py` | **58 passed** in 11.28s |
| 7 связанных suite (`test_ar_c3_image_edit_capability`, `test_cfg02c_image_isolation`, `test_shop_image_effect`, `test_image_daily_limit_round1026`, `test_cfg02b_image_freq_limits`, `test_direct_execution_image_edit_derivation`, `test_shop_image_credits`) | **185 passed**, 1 warning (в одном промежуточном прогоне был `closed 1 leaked aiosqlite connection(s)`; падений тестов нет; повторный прогон — `LASTEXIT=0`) |
| 10 связанных suite (`test_media_execution_asap32`, `test_action_runtime_media`, `test_cover_style_edit_extract`, `test_extra_image_capabilities_compiler`, `test_extra_cover_style_runtime`, `test_extra_cover_style_jobs`, `test_asap43_cover_style_surgical`, `test_asap7_cover_fix`, `test_evol_cover_integrity`, `test_summary_cover_model_compat_round1024`) | **213 passed** in 19.45s |
| Собственные counterexample-пробы B1/B2/B3 | воспроизведены; выводы в разделах выше |

Изменённых существующих тестов нет; diff кандидата — 7 файлов. Production-пути
при OFF не ослаблены.

## 5. Честный остаток непроверенного

- **Level B (живая Telegram-приёмка) не выполнялась:** нет запущенного bot
  process с `IMAGE_PROVIDER_SIMULATION_ENABLED=true` и durable-маркером,
  поэтому реальные LLM/Vision/Action Router/Telegram-доставка этим ревью не
  подтверждены. Evidence Builder это честно указывает
  (`plans/features/epic-living-personality/evidence/image-provider-sim-01.md:105-112`).
- **PG-ledger в новых finance-тестах замокан:** `TestFinance` подменяет
  `_reserve_or_consume`, `_commit_or_release`, paid shared budget
  (`tests/test_image_provider_sim.py:555-582`); проверены call-site'ы, не
  реальная PG-транзакция. Существующие PG-тесты покрывают неизменённую
  ledger-логику, но simulator-specific PG-прогон отсутствует.
- **ffmpeg:** JPEG доступен только при наличии ffmpeg; без него симулятор
  отдаёт PNG. В этой среде ffmpeg есть, JPEG-тесты прошли; для production
  VPS это отдельная среда.
- **Маркировка:** PNG-текст `TEST/SIMULATED` лежит в `tEXt`
  (`image_provider_sim.py:419-420`), а не рисуется в пикселях; JPEG после
  ffmpeg его теряет (проверено: `jpeg marker False`). Видимая часть — только
  рамка. Если требуется именно видимая надпись TEST/SIMULATED, это не
  выполнено.
- **Edit error matrix:** в edit-тестах покрыты `references_unsupported`,
  `corrupted`, `empty`; остальные ветки `edit_request`
  (`image_provider_sim.py:795-807`) проверяются только через общий
  generation-путь, не отдельными edit-тестами.
- **`max_input_images=8`** по умолчанию (`image_provider_sim.py:147, 886`) не
  выведен из проверенной capability; для live-тестов его нужно задавать из
  реального discovery, иначе можно искусственно ограничить число референсов.

## 6. Итог

Симулятор в основном правильно выбран на границе внешнего вызова и не
подменяет семантику/исполнение; новые тесты проходят, RED/GREEN воспроизведён.
Однако fail-closed не покрывает provider discovery (B1), контекст не ограничен
беседой (B2), а заявленная наблюдаемость не работает (B3). Эти дефекты
относятся к §5 и §13 контракта и должны быть исправлены до APPROVED.



---

## 7. r2 — ограниченное повторное ревью (кандидат `c7402146`)

- **Кандидат r2:** `c740214659576f902b4a245a6894d361b9ca772f` (база `728fc30`).
- **Ревью-ветка r2:** `review-image-provider-simulator-r2`.
- **Вердикт r2:** **NEEDS_FIXES** — B1–B3 закрыты, но обнаружен новый
  блокер B4 (кэш fail-closed discovery). Прежний вердикт r1 в разделах 1–6
  сохранён; ниже только повторная проверка.

### 7.1 B1 — discovery fail-closed: закрыт

Подтверждаю код и фактический результат:

- `intercept()` теперь принимает `chat_id` и сверяет контекст
  (`services/image_provider_sim.py:394-409`); `discovery_capabilities()` и
  `discovery_endpoints()` при ON-флаге без валидного edit-контекста
  выбрасывают `SimulationContextLost`, а не возвращают `None`
  (`services/image_provider_sim.py:916-935`, `954-975`).
- `maybe_media_fallback()` передаёт `chat_id` в
  `adapter.discover_capabilities(model, chat_id=...)`
  (`services/media_execution.py:865-868`); `submit_generation()` выполняет
  провайдерский вызов внутри `_sim.operation_chat(chat_id)`
  (`services/media_execution.py:355-370`).
- `resolve_edit_route()` и `_discover_endpoints_for_route()` передают
  `chat_id` (`services/cover_style_edit.py:231-246`, `285-310`).
- `NanoGPTImageAdapter.discover_capabilities()` и `_discover_endpoints()`
  вызывают симулятор с `chat_id` до реального discovery
  (`services/media_execution.py:439-470`).

Собственные пробы (recording `httpx.AsyncClient` bomb):

```text
B1_fallback attempts= [] result= (False, 'simulation_context_lost')
B1_edit_route attempts= [] result= False route_unverified
B1_valid_discovery attempts= [] caps_max= 5 endpoints= True
```

То есть при потерянном контексте реальный клиент не создаётся, а при
валидном edit-контексте симулированный discovery работает. RED на r1 и
GREEN на r2 воспроизведены: `8 failed, 1 passed` на `728fc30` и
`9 passed` на `c7402146` для `TestReviewBlockers or TestObservability`.

### 7.2 B2 — chat-scoped context: закрыт для generate/edit

- Добавлены `_CURRENT_CHAT_ID`, `operation_chat()` и строгая
  `_chat_matches()`: `None` в контексте или в вызове — mismatch
  (`services/image_provider_sim.py:248-288`). `intercept()` без
  `chat_id` берёт `current_chat_id()` и при несовпадении выбрасывает
  `SimulationContextLost` (`:394-409`).
- `generate()` и `probe()` оборачивают провайдерский вызов в
  `operation_chat(chat_id)` (`services/image_generation.py:1634-1650`,
  `1740-1755`); `cover_style_edit.edit_image()` передаёт `chat_id`
  в `_post_json`/`_get_bytes` и `resolve_edit_route`
  (`services/cover_style_edit.py:343-352`, `471-513`).

Собственная проба:

```text
B2_generate_foreign False simulation_context_lost sim_calls 0
B2_generate_matching True 154
B2_unscoped rejected
```

Тест `test_foreign_chat_edit_fails_closed` отдельно проверяет edit с
`sim.calls() == []` (`tests/test_image_provider_sim.py:757-770`); он
проходит. Контекст без `chat_id` отвергается (тест `:745-751`).

### 7.3 B3 — наблюдаемость: закрыт

- `IMAGE_PROVIDER_SIMULATED` добавлен в `AGENTIC_EVENT_TYPES` и
  `EVENT_FIELDS` (`services/agentic_events.py:46-51`, `136-145`,
  `181-187`); `execution_graph_source._AGENTIC_EVENT_FIELDS` расширен
  (`services/execution_graph_source.py:222-226`). Enum-оракул 40→41
  обновлён (`tests/test_agentic_events_round1026.py:69-83`) и оправдан:
  событие реально используется.
- Собственная проба прочитала сохранённое событие через
  `egs.get_agentic_events("probe-run")`:

```text
B3_events 1
B3_keys ['chat_id','event','height','image_format','model','operation',
         'prompt_sha256','provider_call_id','references','response_form',
         'run_id','scenario','schema_version','source','ts','width']
B3_source simulated sha_len 64
B3_has_prompt False has_secret_text False
```

Дополнительно перехвачен лог: `event=IMAGE_PROVIDER_SIMULATED | ... |
prompt_sha256=... | source=simulated | ts=...`; сырого промпта/байтов нет.
Тест `TestObservability` читает именно сохранённое событие, а не только
тип (`tests/test_image_provider_sim.py:772-802`).

### 7.4 Новый блокер B4 — fail-closed discovery кэшируется глобально и отравляет валидный контекст

**Ожидалось:** отказ по чужому/несвязанному контексту не должен менять
результат последующего вызова с валидным контекстом (B1/B2: «при валидном
контексте discovery работает»).

**Фактически:** `resolve_edit_route()` кэширует результат по
`(base_url, model)` без chat/scope: `_ROUTE_CACHE[key] = (now, route)`
(`services/cover_style_edit.py:309`). При ON-флаге вызов без `chat_id`
получает `ROUTE_UNVERIFIED` и кэшируется; последующий вызов с валидным
`chat_id` уже не делает discovery. Это реальный путь продукта:
`cover_style_jobs.py:2734` и `cover_style_pipeline.py:297` вызывают
`resolve_edit_route(base_url, model)` без `chat_id`.

Аналогично `image_capabilities.resolve_capabilities_auto()` после
fail-closed `_discover_live()` кэширует `conservative_unknown()`
(`services/image_capabilities.py:1071-1072`), а
`resolve_capabilities_verified()` берёт этот кэш и не переспрашивает
(`:1109-1114`). `cover_style_pipeline._edit_capabilities_for()` вызывает
`resolve_capabilities_auto()` без `chat_id`
(`services/cover_style_pipeline.py:203-205`); затем `tool_router` с
валидным `ctx.chat_id` получает неизвестные capabilities и может выдать
`references_unsupported` (`services/tool_router.py:8845-8867`).

Собственные пробы:

```text
unscoped_route unverified
scoped_after_unscoped unverified
scoped_clean image_edits

unscoped unknown 0 unknown
scoped_after_unscoped unknown 0 unknown
scoped_clean yes 5 provider_or_registry
```

И прямой пользовательский сценарий:

```text
unscoped_route unverified valid_edit_after False route_unverified sim_calls 0
```

То есть после обычного unscoped metadata-вызова валидный edit для
тестового чата не доходит до симулятора и завершается
`route_unverified` (а при референсах — потенциально
`references_unsupported`) до истечения TTL/очистки кэша. Это не честный
пробел, а дефект fail-closed реализации.

**Требуемое исправление:** не кэшировать fail-closed результат
симуляции (или включать chat/scope в ключ кэша, или обходить кэш при
`simulation_enabled()` без совпадающего контекста); для capability-кэша
не сохранять `conservative_unknown`, полученный из
`SimulationContextLost`; добавить тест «unscoped call → valid scoped
call works» для `resolve_edit_route` и `resolve_capabilities_verified`.

### 7.5 Регрессии и тесты r2

| Проверка | Фактический результат |
|---|---|
| `tests/test_image_provider_sim.py` | **57 passed** in 9.72s |
| Фокус `TestReviewBlockers or TestObservability` | **9 passed**, 48 deselected |
| RED на r1 `728fc30` (обновлённые тесты) | **8 failed, 1 passed** |
| 9 связанных suite (agentic events, image generation, AR-C3, CFG-02C, shop image effect, daily limit, freq limits, direct edit, image credits) | **295 passed**, 1 warning (заявленные 294/1 соответствуют тому же набору с одним deselected; падений нет) |
| 10 media/cover suite | **213 passed** in 20.48s |
| Фокус 5 suite (sim, agentic events, AR-C3, direct edit, media execution) | **160 passed** in 6.52s |

Production-маршрут при OFF не изменён: `simulation_enabled()` по умолчанию
`False` (`config/settings.py:1238-1241`), `intercept()` возвращает `None`
(`services/image_provider_sim.py:400-402`); `TestProductionRouteUnchanged`
проходит. Пользовательской активации не появилось: `test_no_user_activation_path`
и `test_no_simulation_tool_schema` проходят; новых импортов модуля в
`handlers/web` нет. Семантического хардкода в r2 не добавлено.
Изменение enum-оракула 40→41 оправдано использованием события; изменение
сигнатур существующих тестов — только добавление optional `chat_id`, не
ослабление проверок.

### 7.6 Честные пробелы r2

- **Level B live** по-прежнему не выполнялся (evidence `:158-163`): реальные
  LLM/Vision/Action Router/Telegram-доставка не подтверждены.
- **PG-ledger** в новых finance-тестах замокан (evidence `:164-167`);
  существующие PG-тесты покрывают неизменённую ledger-логику.
- **ffmpeg** для JPEG — внешняя зависимость; без него PNG fallback
  (evidence `:168-169`).
- **Прямой `NanoGPTImageAdapter.discover_models()`** вне execution-пути
  всё ещё создаёт сетевой клиент: проба дала
  `direct_discover_models attempts ['AsyncClient']`. Это не платный вызов и
  не используется исполнением после guard, но является ограничением
  диагностического API; если требование «вообще без сети при ON» относится
  и к нему, это отдельный gap.
- **B4 cache poisoning** — не пробел, а фактический дефект; см. 7.4.

### 7.7 Итог r2

B1, B2 и B3 исправлены и подтверждены независимыми пробами и тестами.
Однако B4 делает live-тесты зависимыми от порядка вызовов: обычный
unscoped metadata-вызов отравляет глобальный кэш маршрута/capabilities, после
чего валидный контекст тестового чата не проходит. До исправления B4
вердикт r2 — **NEEDS_FIXES**.

---

## 8. r3 — ограниченное ревью B4 (кандидат `358780ba`)

- **Кандидат r3:** `358780ba46d52fa539af1e9d5ffd203841e0ac7f` (база `c7402146`).
- **Ревью-ветка r3:** `review-image-provider-simulator-r3`.
- **Вердикт r3:** **APPROVED** (B4 закрыт; остаток — non-blocking ограничения).
  Прежние разделы r1/r2 сохранены.

### 8.1 B4 закрыт: fail-closed discovery больше не отравляет кэш

- `resolve_edit_route()` не кэширует `ROUTE_UNVERIFIED`, пока
  `simulation_enabled()` истинно (`services/cover_style_edit.py:306-315`);
  успешный scoped-результат по-прежнему кэшируется.
- `resolve_capabilities_auto()`/`resolve_capabilities_verified()` не пишут
  `conservative_unknown`, полученный из fail-closed `_discover_live()`, пока
  симуляция включена (`services/image_capabilities.py:1069-1080`,
  `1119-1128`); валидный scoped-результат кэшируется.
- `NanoGPTImageAdapter.discover_models(chat_id=None)` при ON без валидного
  edit-контекста выбрасывает `SimulationContextLost`, а с валидным
  контекстом возвращает синтетический каталог без сети
  (`services/media_execution.py:419-440`). `context_valid()` —
  `services/image_provider_sim.py:394-407`.

Собственная проба на r3 (recording `httpx.AsyncClient` bomb, ответы):

```text
r3_unscoped_route unverified cached False attempts []
r3_scoped_after_unscoped_route image_edits cached (... 'image_edits') attempts []
r3_unscoped_caps unknown 0 cached None
r3_scoped_after_unscoped_caps yes 8 7 attempts []
r3_edit_after_unscoped True ok sim_calls 1 attempts []
r3_direct_discover_models failclosed attempts []
r3_direct_discover_models_scoped True r3-probe-model attempts []
```

То есть после unscoped fail-closed вызова валидный scoped-вызов снова делает
discovery (route и capabilities), edit проходит, а прямые
`discover_models` не создают реальный клиент. RED на r2 `c7402146`:
**3 failed, 4 passed** (`TestCacheIsolation`); GREEN на r3: **7 passed**.

### 8.2 OFF-поведение и кэш при ON не сломаны

Собственная OFF-проба:

```text
off_route unverified cached True (..., 'unverified')
off_caps unknown cached True
```

То есть production OFF по-прежнему кэширует честную неудачу, как до r3.
При ON успешный scoped-результат кэшируется (см. `r3_scoped_*` выше), а
неуспешный — только не кэшируется; лишних сетевых вызовов нет
(`attempts []` во всех пробах). Кэши остаются provider/model-scoped:
в `_ROUTE_CACHE` лежит только route, в `_DISCOVERY_CACHE` — только
capabilities; `chat_id` в значения не попадает. Тест
`test_route_scoped_result_reused`/`test_capability_scoped_result_reused`
проверяет повторное использование scoped-результата.

### 8.3 Метрики r3

| Проверка | Фактический результат |
|---|---|
| `tests/test_image_provider_sim.py` | **64 passed** in 5.19s |
| `TestCacheIsolation` | **7 passed**, 57 deselected |
| RED на r2 `c7402146` (обновлённые тесты, `TestCacheIsolation`) | **3 failed, 4 passed** |
| 9 связанных suite (agentic events, image generation, AR-C3, CFG-02C, shop image effect, daily limit, freq limits, direct edit, image credits) | **295 passed** (64 + 295 = 359; заявленные 358/1 deselected соответствуют тому же набору с одним deselected; падений нет) |
| AR-C3 + 9 media/cover suite | **216 passed** in 21.76s |
| OFF-гарды `test_sim_off_still_caches_unverified_route`, `test_sim_off_still_caches_conservative_unknown` | **2 passed** в составе 64 |

### 8.4 Остаточные ограничения (non-blocking)

- **Level B live** по-прежнему не выполнялся: реальные LLM/Vision/Action
  Router/Telegram-доставка не подтверждены.
- **PG-ledger** в новых finance-тестах замокан; существующие PG-тесты
  покрывают неизменённую ledger-логику.
- **ffmpeg** — внешняя зависимость JPEG; без него PNG fallback.
- **OpenRouter adapter:** `OpenRouterImageAdapter.discover_models()` не
  входит в симулированный execution-путь; его `submit_generation` идёт
  через общий intercepted `image_generation` путь, но прямой каталог
  OpenRouter не симулируется. Это ограничение вне текущей области
  NanoGPT/основного провайдера, не дефект B4.
- Прямой `NanoGPTImageAdapter.discover_models` теперь fail-closed/scoped,
  поэтому прежний gap закрыт.

### 8.5 Итог r3

B4 воспроизведён на r2, исправлен на r3 и подтверждён независимыми пробами.
Route/capabilities после unscoped fail-closed снова работают; OFF-кэш
сохранён; прямые `discover_models` не создают клиент без контекста; ON-кэш
не отключён и не создаёт лишних сетевых вызовов; media/cover регрессий не
обнаружено. Вердикт r3 — **APPROVED** с перечисленными non-blocking
ограничениями (level B live, PG-ledger, ffmpeg, прямой OpenRouter discovery).
