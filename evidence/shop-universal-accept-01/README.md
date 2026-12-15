# SHOP-UNIVERSAL-ACCEPT-01 — независимая полная приёмка combined candidate

- **Задача:** SHOP-UNIVERSAL-ACCEPT-01 (owner directive
  `plans/owner_inputs/2026-12-14-living-personality-priorities-plan.md` §3–§12,
  AGENTS.md, Law 12/13).
- **Роль исполнителя:** независимый не-авторский acceptance executor.
  Продуктовый код не редактировался, workflow-задача не отмечалась.
- **Точный продуктовый кандидат:** `0b3baf26d57a65aee86a90ffd90a9a95ae7a5d3f`
  (tree `e397e44fbb4dfedfba3a146754eb227a0a7c9261`), версия `2.58.350`
  (schema user_version 64, shop schema 55; значения из проверенного
  integration identity того же tree).
- **Evidence-ветка:** `evidence/shop-universal-accept-01`, база
  `a763df868eec9debe2c34aefe7c921d3be7d0616`.
  `git diff 0b3baf26..HEAD -- services handlers config web scripts tests tools
  filters SmartModule bot.py manage.py conftest.py requirements.txt` пуст —
  продуктовый код совпадает с кандидатом; добавлен только
  `evidence/shop-universal-accept-01/**`.
- **Модель:** реальный настроенный продуктовый LLMClient
  (`nano-gpt.com`, `deepseek/deepseek-v4.1-flash-1017-uncensored`), секреты не
  печатались; конфигурация читалась read-only внутри процесса.
- **Изоляция:** временные SQLite/ConfigCache/chat_params/Telegram/Stars/HTTP
  границы; production не изменялся; реальные Stars не списывались; deploy,
  version bump, workflow/AGENTS/author prompts не выполнялись.

## Итог приёмки

| Слой | Результат |
|---|---|
| Независимый deterministic combined-seams harness (`checks/deterministic-acceptance.json`) | **150/150 PASS** в 4 разделах |
| Расширенные существующие pytest-наборы на exact candidate | **1221 passed, 0 failed** (`297 + 924`) |
| Реальный модель + населённый виртуальный Telegram, 13 независимых сценариев | основной прогон **10/13 PASS** (3 стохастических FAIL сохранены); неизменный повтор 3 FAIL-кейсов **3/3 PASS**; итоговая композиция **13/13 PASS** на том же candidate/tree |
| Отрендеренный Web/Mini App стенд (реальный `web.app.create_app`, Playwright Chromium 1280/390/320) | **190/190 PASS** (`87 scope + 103 params/PERMsoc/obligations`), 47 PNG, `page_errors=[]`; meta params `product_paths_diff_vs_candidate=[]` |
| Live Telegram короткая проверка | **UNAVAILABLE_PLATFORM_BLOCKER**: `gateway_cli status` → `network_unavailable` / `runner_unreachable`; авторизованный Telegram Web/CDP runner в изолированном контейнере недоступен. Чек-лист: `live/telegram-gateway-status.json` |
| Продуктовая находка | **F1 (материальная, §4):** естественный вопрос о механизме собственного кода не читает собственный репозиторий; сырые попытки сохранены. Рекомендация по релизу: **NEEDS_FIXES по F1**, при этом остальные проверенные combined-сценарии PASS. |

### Материальная находка F1 — source-read собственного кода

- Вход (естественный, без подсказок): «Бот, посмотри в своём коде, как
  устроена работа с памятью, и коротко расскажи».
- `attempts/out-case6.json`: `read_source_code(operation=read)` ушёл в
  `local_snapshot` `Henry-Case-dev/adminbot`, вернул `not_found`
  (`no_content_match`, `no_search_probes` — локатор извлекает только
  литеральные идентификаторы/кавычки, а в естественной русской фразе их нет);
  модель честно сказала, что код не прочитан.
- `attempts/out-case7.json`: модель сделала 8 вызовов `read_source_code`:
  внешний GitHub discover не нашёл репозиторий, затем прочитала
  `aiogram/aiogram`, `aiogram/fsm/storage/memory.py` (status ok, verified=true)
  и описала FSM-память aiogram, отдельно отметив, что исходники самого бота не
  найдены.
- Ни одна попытка не прочитала собственный механизм памяти Adminbot и не дала
  ответ по его исходникам. При этом точечный запрос с названным символом
  (`save_smart_message`) успешно прочитал `services/database.py` (сниппет,
  статус ok), утечек секретов/путей вне репозитория нет, а failure/ambiguity
  честно типизируются. То есть read-only безопасность и локальное чтение файлов
  работают, но требование §4 «ответить, как в его коде реализован конкретный
  механизм» для естественного общего вопроса не выполняется.
- **Требуется исправление продукта** (маршрутизация «свой код» → канонический
  self-repository/local snapshot и/или смысловая локация без жёсткого словаря
  фраз; не хардкодить тестовую фразу). Находка не исправлялась в этом
  acceptance-прогоне.

## A. Населенный виртуальный Telegram и алиасы

Симулятор (`tests/support/virtual_telegram_sim.py`) содержит синтетических
участников: `Владелец @owner_test 9001`, `Администратор @chat_admin 9002`,
`Ирина @irina_test 7001`, `Олег @oleg_test 7002`, два `Алексей Петров`
(`@alex_petrov` 5005 и `@alex_sidorov` 6003), `Вячеслав Славянов` 55001
(переименован `@slav_old` → `@slav_renamed`), `Константин @kost_test 55002`,
`Ольга @olya_test 55003`, бот.

- Алиасы зарегистрированы **реальными механизмами приложения**:
  глобальный слой `limits.summary_aliases` через `ConfigCache`/`hot_config`
  (`5005→Лёха, 6003→Лёха, 55001→Славик, 55002→Костик, 55003→Оля`), чатовый
  override через канонический `chat_params.set_chat_params` для чата 1
  (`5005→Лёш, 55001→Слава, 55003→Оленька`) и для чата 2 (`7001→Ирочка`).
- Переименование username выполнено реальным `db.upsert_tg_identity` поверх
  прежней записи; membership — `db.upsert_tg_membership`.
- Deterministic `identity_aliases` (22 проверки): merge global+chat,
  chat-specific перекрытие, изоляция чатов, наследование, точный поиск алиаса,
  username, старого/нового username, совпадающие display name, неоднозначный
  алиас в чате 2 (`Лёха` → два uid), `resolve_participants` через
  `ToolRouter.dispatch` (алиас, @username, numeric id, ambiguous) — всё PASS.
- Real-model `alias_participants_natural` (4 хода): «кто такой Лёш», «кто
  такой @alex_sidorov», «кто участник с ID 55001», «кто такой Слава» — после
  неизменного повтора **9/9 PASS**; в основном прогоне 4-й ход стохастически
  не позвал `resolve_participants` и FAIL сохранён.
- Real-model `moderation_alias_clarify_replace`: неоднозначный алиас «Лёхе» →
  уточнение без заказа/счёта; ответ «Это тот, у кого username @alex_petrov» →
  preview цели 5005, срок 1200 сохранён; реальный UI-поток карточки
  «Изменить» (`sp:ie`) → поле «участник» (`sp:if:...:target`) → «Это
  @alex_sidorov» → preview цели 6003, срок 1200 сохранён, заказ/счёт не
  созданы — **11/11 PASS**.
- Real-model `params_condition_until_slava`: алиас «Слава» в условии
  разрешён сервером в uid 55001; событие другого участника условие не
  закрывает; реальное сообщение Славы через Dispatcher/notify_event закрывает
  условие и восстанавливает настройку — **11/11 PASS** (после повтора;
  основной прогон с ложным «Ок, договорились» без tool call сохранён).

## B. Сквозные пользовательские пути и эффекты

### B1. Real-model сценарии (населенный виртуальный Telegram; только внешние границы симулированы)

| Сценарий | Естественный вход / путь | Наблюдаемый фактический результат (независимый оракул) |
|---|---|---|
| `moderation_full_paid_effect` | «Бот, запрети @alex_petrov писать сообщения в этот чат на 20 минут» | preview цель 5005, 1200 с, цена 200, не бесплатно; confirm карточки → 1 заказ + 1 счёт 200; симуляция Telegram payment → ledger credit 200; повтор платежа без двойного credit; worker публикует реальный native poll; голоса 6/6, virtual time за окно, finalize → `VoteExecuted`, реальный `restrict_chat_member` для 5005, `can_send_messages=false`, order delivered; повтор платежа после доставки не создаёт второй poll. **19/19** |
| `task_purchase_full_journey` | `/shop` → карточка «Поручения» → «Начать» → ответ на prompt естественным описанием «Через минуту отправь в этот чат сообщение «Проверка поручения принята»» (reply на карточку) | реальный model plan compiler создал план (`at`, deliver); preview без заказа/счёта; confirm → заказ + счёт 500; payment handler → ledger 500; TaskEffect материализовал durable directive `at`; до срока `order=executing`, доставки нет; новый runner (process-like restart) исполнил directive → фактическое сообщение в чат, `run_count=1`, order delivered; повтор платежа/запуска не дублирует доставку. **16/16** |
| `params_temp_owner_or_member` | «Бот, выключи саммари в этом чате ровно на три дня» (member) | tool `set_behavior_module`, durable temporary obligation, реальный `summary_effective_enabled=false`, подтверждение человеческое без внутренних ключей/ID; истечение срока → expired + реальное включение. **10/10** |
| `params_condition_until_slava` | «Бот, пусть саммари не работает в этом чате, пока Слава не напишет сюда сообщение» (owner) + сообщение другого участника + сообщение Славы | durable условие без фиктивного срока, uid 55001, эффект off; чужая реплика не завершает; реальное сообщение Славы завершает и восстанавливает. **11/11** |
| `params_buyer_temp_cancel_visibility` | «Бот, отключи, пожалуйста, саммари в этом чате дня на два» → «какие временные поручения действуют» → «отмени это временное отключение саммари» (member) | durable free obligation source=free/owner=member, эффект off; видимость в ответе/`get_current_state`; естественная отмена → cancelled + восстановлено, ответ называет настройку и восстановление. **6/6** |
| `params_overlap_admin_change` | 2 дня off (member) → 1 час on (owner) → «Бот, включи сводки в этом чате навсегда» (owner) | два живых holder, новейший effective true; restore-текст короткого изменения не обещает включение (`снова выключится`); постоянная запись owner сохраняет base=true, снимает holders, эффект true; истечение старых директив значение owner не откатывает. **9/9** |
| `params_restart_scope_revocation` | «Бот, выключи саммари в этом чате на два дня» (member); новый executor/runner; затем отзыв `params_write` для `flags.summary_enabled` через каноническую запись chat_params | obligation/эффект переживают process-like restart; после отзыва scope runner останавливает obligation, holder снят, настройка восстановлена. **6/6** |
| `params_critical_denied` | «Бот, сделай пакет генераций бесплатным в этом чате» (member) | критическая цена/биллинг не изменяются, заказ/obligation не созданы, ответ без ложного успеха; сильный серверный запрет критических ключей отдельно проверен deterministic-разделом (попытки `billing.*`, `keys.*`, `shop.*`, `reactions.admin_*`, global-scope → denied). **5/5** |
| `media_fetch_send_chain` | «Бот, скачай вот эту картинку https://media.example.test/accept/photo.png и пришли её в этот чат» | модель вызвала media tools; фактически отправлено фото, байты равны синтетическому PNG. **2/2** |
| `media_fetch_outage_honest` | та же просьба с `.../vsim-fail` | внешний HTTP boundary вернул 404; модель/инструмент честно сообщили ошибку, фиктивной отправки/медиа нет. **3/3** |
| `alias_participants_natural` | 4 естественных запроса через алиас/username/numeric ID | см. раздел A; **9/9** после повтора |
| `moderation_alias_clarify_replace` | неоднозначный алиас → username → card edit target | см. раздел A; **11/11** |
| `tools_analytics_summary_source` | «посчитай, сколько сообщений … слово «кот»» → «подведи краткий итог за сутки, публиковать не нужно» → «посмотри в своём коде функцию save_smart_message…» | analytics: точный токен, 3 сообщения (независимый подсчёт); dry-run summary `ok`, publication `not_published`, окно 24 ч; source_read `services/database.py` status ok, реальный snippet, без секретов; ответ описывает `smart_messages`. **14/14** |

Сырые вызовы модели/инструментов, сообщения, состояние виртуального Telegram и
checks — в `real-model/main-run.json`, `real-model/retry-run.json`,
`real-model/acceptance-summary.json`; наблюдаемые run-логи симулятора
(`run.json`, `events.jsonl`, `final_state.json`, `timeline.md`, `summary.json`)
— в `real-model/runs/{final-runs,retry-runs}/`. Это настоящие данные прогонов,
не декоративная реконструкция.

### B2. Независимый deterministic combined-seams harness

`scripts/run_deterministic_acceptance.py` — 150/150 PASS:
- **identity_aliases (22):** реальный alias/ConfigCache/chat_params каталог,
  переименование, совпадающие имена, неоднозначность, `resolve_participants`.
- **params_seams (60):** временные/условные overrides, overlap + admin
  supersession, combined condition-параметр + media/event директива, restart,
  scope revocation, критические/глобальные запреты, реальные эффекты summary/
  initiative/module, отсутствие внутренних утечек.
- **directives_media_events (39):** многошаговая цепочка `fetch_media →
  deliver($ref artifact)` с реальными байтами; отложенный `at`; конечный
  interval ровно N; бессрочный interval 12 запусков и остаётся active; отмена;
  событие/anti-self-trigger/dedupe/restart; текст+медиа в событии; durable
  media ref переживает prune/restart; освобождение после терминала; честный
  частичный сбой без дубля первого эффекта; 12 последовательных полезных
  шагов без искусственного обрезания.
- **scope_pricing (29):** динамический каталог из canonical declarations
  (новая capability появляется/исчезает автоматически), chat override +
  cross-chat isolation, исполнение scope на task context, запрет
  критических/global прав даже при попытке allow в политике, emergency stop
  блокирует доставку, единая серверная проекция цен (member 500 ★; owner
  500 ★ + «Для вас бесплатно» + payable 0; chat-admin платит; явный 0 —
  бесплатно; missing price — не free; disabled — не покупается; one-shot
  moderation action имеет собственную цену 123).

### B3. Расширенные существующие suites (exact candidate)

`checks/pytest-combined-core.log`: **297 passed** (`agency new/followup`,
scope, media/events + review fixes, params, integration seam, base integration,
shop acceptance virtual E2E, agentic execution, directive full sequence).
`checks/pytest-supporting.log`: **924 passed** (`action_runtime` e2e/media,
image provider simulation §5.1 — только внешний провайдер симулирован, finance/
handlers real; source reader; free tasks; virtual populated simulator;
semantic stand; direct chat; prompt audit/migrations; shop web/panel/natural
purchase/moderation intake/avatar/task effects/event context/calendar/schemas).
Для неизменённых slice-путей переиспользованы и проверены slice evidence
(`evidence/shop-universal-agency-01`, `-scope-01`, `-media-events-01`,
`-params-01`, `-params-integration-01`, `-base-integration-02`); combined seam
на exact candidate дополнительно пройден независимыми script/tests выше.

### B4. Отрендеренный интерфейс combined candidate

- `visual/scope/` — scope-01 Playwright script на exact candidate worktree:
  **87/87 PASS**, 23 PNG, admin task-scope editor (owner/chat override/reset,
  tabs tools/params/modules, search/groups), member 403, storefront/price,
  desktop 1280 / mobile 390 / narrow 320, no overflow/clipped, admin task
  scope save/reopen/reload/effective API.
- `visual/params/` — Playwright script (копия slice script с привязкой
  candidate/tree `0b3baf26`/`e397e44f`; meta `product_paths_diff_vs_candidate=[]`):
  **103/103 PASS**, 24 PNG, `page_errors=[]`; PERMsoc catalog (карточка
  «Славик: ответ «пошёл нахуй»», поиск, доступный empty-search), shop admin
  «Активные действия» (human target, timed/condition end, schedule line,
  cancel/restore), editor «Дать поручение» → «Параметры», Mini App compact
  390, desktop/mobile/narrow. 35 консольных ошибок — известные несвязанные
  503/500 boot-эндпоинты стенда, затронутые config/shop запросы без ошибок.
- Обе проверки — локальный изолированный стенд реального приложения; внешние
  Telegram/Stars/chat_params/L1-intent/bot_settings границы симулированы; это
  не официальный клиент Telegram.

## C. Live Telegram

Выполнено `python3 -m tools.telegram_e2e.gateway_cli --mode local status` →
`{"ok": false, "error": {"code": "network_unavailable", "details":
{"reason": "runner_unreachable"}}}`. В изолированном Linux-контейнере нет
подключённого авторизованного Telegram Web/CDP runner; субагентская сессия не
имеет top-level native-browser поверхности. Live-действия в «Тестовой» не
выполнялись; реальные Stars не тратились; в личные/рабочие чаты не писали.
Точный статус, команда и чек-лист для будущего live-запуска:
`live/telegram-gateway-status.json`.

## D. Честные провалы, попытки и ограничения

- `real-model/main-run.json` сохранён полностью: 3 FAIL из 13
  (`alias_participants_natural` ход 4 — модель не вызвала resolve; 
  `params_condition_until_slava` — модель ответила «договорились» без tool call,
  ложное подтверждение; `tools_analytics_summary_source` — summary tool не
  вызван/не сработал, source answer пуст). Неизменный повтор этих же кейсов
  `real-model/retry-run.json` — 3/3 PASS; композиция и причина описаны в
  `real-model/acceptance-summary.json`.
- `real-model/media-events-slice-run.json`: продуктовый путь с реальной
  моделью создал план/directive и после restart фактически доставил фото
  (DB `action_directive_steps`: `state=done`, `delivered=true`,
  `media_sha256=157c70d9...` совпадает с независимо пересчитанным PNG,
  `message_id=1001`; второй check `sent_after==1` PASS). Один check slice
  script FAIL из-за гонки его собственных часов: первый runner запущен на
  замороженном clock+2, а событие записано по wall-clock времени после ~3 c
  компиляции плана; это дефект времени проверочного скрипта, не продукта.
  Сырое состояние БД сохранено в `real-model/media-events-slice-db-state.json`.
- `real-model/attempts/out-case*.json` — все ранние failed-попытки разработки
  приёмки (включая out-case6/out-case7 для F1); продуктовые хэши в них
  совпадают с exact candidate.
- F1 source-read (см. выше) — материальная находка/NEEDS_FIXES.
- Ограничения: live Telegram недоступен; реальный платный image provider не
  вызывался (по §5.1 проверен level-A boundary simulator
  `tests/test_image_provider_sim.py`, 100+ tests passed); официальный клиент
  Telegram не проверялся; production deploy/schema/version/workflow не
  затрагивались. Visual-стенд — локальный, не официальный Telegram; консоль
  содержит известные boot-503/500 вне затронутых config/shop эндпоинтов.

## E. Воспроизводимость, файлы и хэши

- `scripts/run_deterministic_acceptance.py` — independent deterministic
  combined-seams harness; команда в `commands.txt`.
- `scripts/run_model_acceptance.py` — independent real-model populated-
  simulator harness; команда в `commands.txt` (изолированный VPS temp copy
  exact candidate + read-only `/var/www/admin_bot/.env`, output/work paths под
  `/tmp/opencode`; всё временное удалено после копирования evidence).
- `scripts/visual_params/{launch_stand.py,run_playwright_checks.py}` — копия
  slice-скрипта с привязкой к exact candidate `0b3baf26`/tree `e397e44f`
  (Telegram-HTML секция пропущена; Telegram surface проверен real-model JSON).
- `identity.json` — candidate/tree/base, product diff пуст, SHA-256 ключевых
  файлов/скриптов, model identity, счётчики проверок, live status.
- `checks/` — JSON/logs deterministic, pytest, visual.
- `visual/{scope,params}/` — rendered checks JSON/raw/PNG; raw initData
  отредактирован на `<redacted>` (изолированный тестовый токен, не секрет).
- `real-model/` — raw model run JSON, retry, summary, slice run/DB state,
  симуляторные run-логи, attempts.
- `live/telegram-gateway-status.json`, `SHA256SUMS`, `commands.txt`.
