# R05-UX evidence — Status / AI-models / Connections / Modules

Задача: `R05-UX` (UX-01 «Статус», UX-02 «ИИ, подключения и модули») по
`plans/ADMINBOT-R05-FACTCHECK-ROUTING-UI-SPEC.md` §5.

## Идентичность и границы

- Base commit: `090e3257dab72a0fbc6dc79f376340762538ed69`
  (`release/2.58.373-r04`).
- Product fix commit (после независимой проверки): `22a689fb7d976566667eba97f93bdbc69d2e47f1`
  (предыдущий candidate `16d92a79239ec643139b5be90eb49fb2dbf08f8b`).
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/R05-UX-6ec6cb91e764-1d2a55b2`,
  ветка `feature/r05-ux-screens`.
- Версия не повышалась: `2.58.373`.
- Production/Telegram/Gateway/Stars/личный профиль не затрагивались; деплой
  не выполнялся; `workflow_tasks` не закрывались.
- Изменённый продуктовый код:
  - `web/index.html`, `web/app.js`, `web/static/neural/neural.css`,
    `web/static/app.css`, `web/static/neural/neural-frame.js`;
  - `services/status_service.py` (`_safe_base_url`, additive `base_url` в
    LLM-карточках статуса), `services/log_ring.py` (`period_snapshot`),
    `web/api/routes.py` (additive `period` в `/api/status/logs`);
  - `services/module_registry.py` + два JSON-снимка (описание «Фактчек»).
- Тесты: `tests/js/r05_ux_screens_test.js`,
  `tests/test_r05_ux_screens.py`; обновлены ожидания изменившихся
  UI-контрактов в существующих тестах (см. ниже).

## Среда и методика

- `Chromium 156.0.8078.129` (Debian 12, `/usr/bin/chromium`), headless через
  Playwright `1.66.1` (`/scratch/r05-venv312`), Python `3.12.16`.
- ОС: `Linux 6.18.58.1-microsoft-standard-WSL2 x86_64` (изолированный
  контейнер).
- DPR `1`, viewport: `360×740` (touch), `390×844` (touch), `768×1024`
  (touch), `1280×900`, `1920×1080`; text zoom — `documentElement.style.zoom=1.25`
  на 390 и 1280; keyboard — `390×430` с фокусом в поиске.
- Это реальные `web/`-файлы кандидата/базы, отрисованные в Chromium, а не
  Telegram Desktop/Android Mini App. Сеть — только loopback
  `fixture_server.py`; внешние сервисы и production недоступны.
- Fixture: синтетический, независимый сервер
  (`scripts/fixture_server.py`, `--root`), без production-данных, секретов,
  реальных участников и эффектов. Длинные ID/URL, 288 слотов доступности с
  паузами/сбоями, 5 групп модулей, квоты, ошибки сохранения и отказы —
  синтетические.
- NeuralScene: штатный режим `auto` (в прогоне эффективно `full`).

Воспроизведение:

```bash
# before — байты base commit в отдельном каталоге
mkdir -p /tmp/r05-base && git archive 090e3257dab72a0fbc6dc79f376340762538ed69 \
  | tar -x -C /tmp/r05-base
python plans/features/r05-ux/evidence/scripts/capture_ux.py \
  --tag before --root /tmp/r05-base \
  --outdir "$PWD/plans/features/r05-ux/evidence" --skip-interactions

# after — текущий worktree
python plans/features/r05-ux/evidence/scripts/capture_ux.py \
  --tag after --root "$PWD" \
  --outdir "$PWD/plans/features/r05-ux/evidence"
```

`before` widths/shots пересняты тем же измерителем, что и `after`, для
сопоставимости. Интерактивные `before_*_1280.jpg` (`status_problem`,
`status_stale`, `cog_zero`, `ai_editor`, `modules_empty`, `ai_save_error`)
сохранены из исходного baseline-прогона до правок.

## Файлы evidence

- `raw/capture_before.json`, `raw/capture_after.json` — метрики всех
  viewport/zoom/keyboard, интерактивные проверки и Decrypt-пробы.
- `raw/blockers_before.json`, `raw/blockers_after.json` — отдельная
  геометрия B1/B2/B3 и поиска на base/candidate.
- `scripts/capture_ux.py`, `scripts/fixture_server.py`,
  `scripts/verify_blockers.py` — воспроизводимый захват, синтетический
  сервер и проверка исправлений независимой проверки.
- `shots/before_*.jpg` / `shots/after_*.jpg` — ключевые экраны и
  состояния, включая `after_models_*` (360/390/600/768/860/1024/1280/1920),
  `after_modules_chat_*` и `after_modules_global_1280`,
  `after_ai_role_save_failure_1280`, `after_ai_search_human_1280`.
  Секретов, реальных переписок и ID участников нет.

## Сопоставимые результаты до/после

| Проверка | Before (base) | After |
|---|---|---|
| Горизонтальное переполнение `docOverflow/mainOverflow` на 360/390/768/1280/1920 | 0/0 на всех страницах | 0/0 на всех страницах |
| Вспомогательный текст < 12px (`smallFontCount`) | 0 | 0 |
| Видимые сенсорные цели < 44px на 360/390/768 | 0 | 0 |
| Заголовок «Мозг» в `nc-home-brain-frame` | есть (`brainTitle=true`) | удалён, рамка `vertical-flat` без выступа/разрыва (`brainTitle=false`); остальные рамки с заголовками |
| Шапка 390 при zoom 125% / keyboard | бренд обрезан (`Admin…`), scope-строка сжата | `data-header-fit=stack`, бренд `Adminbot` и «Весь бот ▾» читаются целиком, переполнения нет |
| ИИ: вкладки | «Текстовые модели / Медиа / Эмбеддинги / Надёжность», 3+1 | «Ответы / Медиа / Память / Сбои и повторы», сетка 4 / 2×2 / компактный список |
| ИИ: редактор | «Скрыть редактор», форма вне экрана | «Настроить» открывает редактор сразу под карточками (зазор 14px), фокус в первом поле, «Отмена», возврат фокуса |
| ИИ: подключения | высокие формы/широкие строки, секции вне общей ширины | компактные строки «Сервис · назначение · состояние · Изменить/Удалить»; поля, ключ, замена и удаление только в раскрытой строке/модалке |
| Модули | 5 узких карточек, «Весь бот» и дата в каждой, обрывы, «Включено · измерение не подтверждено» | адаптивная сетка ≥300px, общая область/время группы один раз, раздельные «Включено/Выключено» и «Работает / Пока нет запусков / Не удалось проверить / Измерение не подтверждено / Нет данных о запусках», без обрезки смысла |
| Ширина карточек ИИ (медиа/память, 1280) | 5/3 строки, много мелких целей | 4 компактные строки, меньше мелких целей (см. `raw/*`: `ai_media`/`ai_embed` `tinyTargetCount` уменьшились) |

Ключевые скриншоты:

- Статус: `before_status_1280/390`, `after_status_1280/390/360/1920`,
  `after_status_health_1280/390/1920`, `after_status_models_390`,
  `after_status_map_390`, `after_status_stale_1280`,
  `after_status_stopped_1280`, `after_cog_zero_1280`,
  `after_status_textzoom_390`, `after_analytics_denied_1280`.
- ИИ: `after_ai_text_1280/390/1920`, `after_ai_embed_1280`,
  `after_ai_reliability_1280`, `after_ai_editor_1280`,
  `after_ai_editor_dirty_1280`, `after_ai_connections_1280`,
  `after_ai_connection_edit_1280`, `after_ai_save_error_1280`,
  `after_ai_keyboard_390`, `after_ai_textzoom_390`.
- Модули: `before_modules_1280/390`, `after_modules_1280/390/768/1920`,
  `after_modules_attention_1280`, `after_modules_empty_1280`,
  `after_modules_keyboard_390`, `after_modules_textzoom_390`.

## Исправления по независимой проверке (B1–B3)

### B1. Статус: таблица моделей на 768 px и промежуточных ширинах
- `neural.css`: ниже 4-колоночной таблицы (`<=900px`, покрывает 600/768/860
  и mobile) рендерятся подписанные одноколоночные строки; legacy-правила
  `max-width:860px` с явными `grid-column/grid-row` нейтрализованы
  (`!important` в новых селекторах), заголовок таблицы скрыт.
- Для 4-колоночного режима (`>900px`: 1024/1280/1920) все строки и заголовок
  используют общий шаблон с фиксированной 4-й колонкой
  `minmax(72px, 0.35fr)`, поэтому x-координаты заголовка и ячеек совпадают;
  длинный ID переносится внутри ячейки, кнопка «Копировать» остаётся внутри
  строки.
- `raw/blockers_after.json:models`: PASS на 360/390/600/768/860/1024/1280/1920
  (0 overflow, 0 <12px, корректные колонки/подписи, заголовок совпадает с
  ячейками, row0 h: 235/219/198/162/142/66/66/49). Base
  `raw/blockers_before.json` показывает сломанную/иную разметку.
- Скриншоты: `shots/after_models_{360,390,600,768,860,1024,1280,1920}.jpg` и
  `before_models_*.jpg`.

### B2. Модули в чатовом scope: tri-state внутри карточки
- `neural.css`: `.module-card .module-control-row` снова вертикальный
  (`flex-direction: column; align-items:flex-start; min-width:0; max-width:100%`),
  `.module-tristate` внутри строки `display:flex; flex-wrap:wrap; max-width:100%; min-width:0`.
- `raw/blockers_after.json:modules`: PASS global и chat на
  360/390/768/1280/1920 — `tri.scrollWidth <= clientWidth`, все 3 кнопки
  внутри card/tri, нет перекрытий соседних карточек/кнопок, touch-высота
  `>=44px` на 360/390/768, шрифты `>=12px`.
  Base `blockers_before.json` воспроизводит chat-overflow на 1280/1920
  (`tri 268>208/212`, кнопка вне карточки) и базовый 360/768.
- Скриншоты: `shots/after_modules_chat_{360,390,768,1280,1920}.jpg`,
  `after_modules_global_1280.jpg` (+ base `before_*`).

### B3. Редактор ролей: неудачное сохранение не теряет правки
- `web/app.js`: `saveBlock` снимает снимок `blockDrafts` до записи; ветка
  частичного/полного провала больше не вызывает `loadConfig` безусловно;
  при частичном успехе reload выполняется, после чего восстанавливаются
  черновики несохранённых ключей; при полном провале или исключении (включая
  409) черновики и `blockSaveError[b.id]` сохраняются, редактор остаётся
  открытым; успешное сохранение по-прежнему очищает черновики и reload-ит
  конфиг. В шаблоне добавлен inline `role=alert[data-block-save-error]` с
  текстом ошибки и подсказкой повторить «Сохранить».
- `raw/blockers_after.json:save_failure`: после HTTP 503 input =
  «Несохранённая правка R05», `blockDrafts` содержит значение, dirty-badge=1,
  редактор видим, inline error показан; после снятия fault повторное
  «Сохранить» сохраняет значение, очищает dirty/inline error, reload
  подтверждает persisted value. `passFailurePreserved=true`,
  `passRetryPersisted=true`. Base: `DeepSeek V4.1 Flash`, drafts `{}`.
- Скриншот: `after_ai_role_save_failure_1280.jpg` (base:
  `before_ai_save_failure_1280.jpg`); `capture_after.json:interactions.ai_role_save_failure`.

### Nonblocking
- Поиск «Когда отвечать» больше не показывает ложную карточку «Ничего не
  найдено по запросу» (`!(activeTab === 'llm_providers' &&
  modelTaskGroups.length)` в условии empty-search); для несогласованного
  запроса карточка остаётся. `blockers_after.json:search.pass=true`,
  `capture_after.json:ai_search.falseEmptySearchVisible=false`,
  скриншот `after_ai_search_human_1280.jpg`.
- Длительность доступности теперь «1 день» / «2 дня» / «5 дней» (склонение
  в `_neuralDurationRu`), проверено `blockers_after.json:models.1280.availTitle`
  = «Резерв памяти · доступность за 1 день» и тестом.
- Продвинутые `providerAdvancedBlocks` (`search_keys`, `media_share`)
  остаются legacy-формами внутри закрытого по умолчанию
  «Дополнительные параметры» — не блокирует и не расширялось в этой правке.

## Проверенные пользовательские сценарии (after, 1280; `raw/capture_after.json`)

- **Статус / доступность / ошибки.** Заголовок доступности: объект + период +
  процент из исходных данных (98,2% для 288 слотов, 3 паузы не считаются
  успехом; детали: шаг, покрытие, точки, агрегация). «Ошибки: 1 за период» и
  «Предупреждения: 1 за период» кликаются → `logLevel=ERROR/WARNING`,
  `logSummaryOnly=false`, журнал видим; показан конкретный период журнала
  (`журнал: 18.12 21:58 — 20.12 22:56`). Строка «Время проверки на часах»
  отсутствует.
- **Сердцебиение / бот.** При `status_stale=true` показан stale-статус и текст
  «Данные устарели», норма не рисуется; CPU подписан «CPU, %» и согласован по
  времени замера. При `stopped` доступна только кнопка «Запустить»; её
  подтверждение показывает «Запустить бота?» / «Отмена» / «Выполнить».
- **Карта.** При нуле узлов: счётчики разделяют «в базе 120 узлов · 80 связей»,
  «загружено 0 узлов · 0 связей», «на экране 0 узлов · 0 связей»; показана
  причина «в этой области нет фактов и связей» и «Открыть в Памяти»; кнопки
  «Показать больше» нет.
- **Копирование ID.** Кнопка «Копировать» в строке модели копирует полный ID
  (`deepseek-v4.1-flash-2026-12-revision-with-a-very-long-model-identifier-0001`);
  clipboard совпал с текстом ячейки. Адрес провайдера отделён от ID.
- **ИИ-редактор.** Открытие «Настроить»: заголовок «Настройка · Ответы в чате»,
  первый input получает фокус, кнопка остаётся «Настроить»/`aria-expanded=true`;
  несохранённая правка помечается «Есть несохранённые правки», «Отмена»
  закрывает редактор и возвращает фокус на «Настроить»; повторное открытие
  сохраняет черновик. «Сохранить» сохраняет значение (после reload
  `DeepSeek V4.1 Flash R05`) и снимает dirty-бейдж.
- **ИИ-поиск и детали.** Поиск «circuit breaker» открывает «Дополнительные
  параметры» и показывает 2 параметра группы «Пауза после ошибок и защита» с
  техническим `LLM_CB_FAILURE_THRESHOLD`; поиск «Когда отвечать» находит
  задачу; техническое имя «Планировщик ответа (L1) · direct.l1» доступно в
  `<details>`.
- **Подключения.** Модалка редактирования: `role=dialog`, фокус внутри,
  `input[type=password]` пуст, в DOM только маска/«Ключ настроен»; «Отмена»
  возвращает фокус на «Изменить». Создание «R05 fixture connection» проходит,
  ключ `TEST-SIMULATED-KEY-R05` в DOM не попадает (0 вхождений), удаление
  возвращает 3 строки. Ошибка сохранения (fixture 503): «Не удалось сохранить
  подключение», модалка и введённое название не теряются.
- **Модули.** 5 групп имеют общие `data-module-group-scope` и
  `data-module-group-checked`; карточки отдельно показывают включённость и
  работу, включая «Пока нет запусков», «Не удалось проверить», «Нет данных о
  запусках», «Измерение не подтверждено». Фильтр «Требуют внимания» оставляет
  одну карточку «Фактчек» с «Не удалось проверить». Пустой поиск:
  «Ничего не найдено.» + одна кнопка «Очистить поиск».
- **Права и область.** Для `limited` (`isGlobalAdmin=false`) карточка
  «Аналитика» показывает «Расходы и лимиты по чатам» и «Доступ закрыт: нужны
  права глобального администратора»; клик не меняет маршрут (`#/`) и
  объясняет ограничение тостом. Глобальная область использует один
  переключатель без дублирующего GLOBAL-бейджа; навигация «В чате» отделена
  от «Доступы».
- **Decrypt.** Проба фиксирует реальные цели `NeuralScene._revealComposition`:
  статус — `nc-home-hero` + health-блок (покрыты summary, brain-frame,
  quick-links, models, health); ИИ — search/tabs/role-cards/pane/connections;
  модули — toolbar/module-group (покрывают module-catalog/cards/groups).
  После обновления счётчиков/диагностики (статус, ИИ) и в покое (модули)
  новых композиций/оверлеев нет (`noRestart=true`, epoch не менялся).
- `pageerrors`: `[]`.

## Тесты

Прошли после финальных правок:

- JS: `r05_ux_screens_test.js` (включая новый unit на `saveBlock` failure →
  draft/error preserved без reload, success → clear+reload; CSS responsive
  breakpoint/общий 4-й track/tri-state; поиск; склонение «день»),
  `round1025_f11_status_grid_test.js`, `admin_ui_r2_ascii_addendum_test.js`,
  `asap8_v63_w3_status_logs_test.js`, `round1025_f4_catalog_ui_test.js`,
  `qrng_p4_random_ui_test.js`, `evol_glass_seam_test.js`,
  `mod_acl_ux_m4a_w2a_tabs_freshness_test.js`,
  `mod_acl_ux_m5c_corrective_test.js`, `asap8_v63_w3_modules_ui_test.js`,
  `round1025_design_tokens_test.js` — все 11 PASS.
- Python: `tests/test_r05_ux_screens.py`, `tests/test_model_routing_ui.py`,
  `tests/test_model_routing_render.py`, `tests/test_log_ring.py`,
  `tests/test_status_service.py`, `tests/test_asap8_v6_c06a_status_ui.py` —
  `95 passed, 1 skipped`.
- `git diff --check` — чисто.
- Обновлены ожидания изменившейся копии/контрактов:
  `admin_ui_r2_ascii_addendum_test.js` (убранная отладочная строка часов),
  `test_model_routing_ui.py` (новые вкладки/названия и отсутствие повторного
  заголовка), `qrng_p4_random_ui_test.js` (последняя группа «Сбои и
  повторы»), `round1025_f4_catalog_ui_test.js` и
  `mod_acl_ux_m4_review_fixes_test.js` (текст пустого поиска без дубля
  кнопки), `evol_glass_seam_test.js` (разрешён `neural-frame.js` для
  titleless-варианта рамки; legacy glass-файлы по-прежнему байт-в-байт).

Базовые (не вызванные этой задачей) падения на
`090e3257dab72a0fbc6dc79f376340762538ed69`, подтверждённые прогоном на
отдельной распаковке base:

- JS: `asap8_w2_shell_mobile_nav_test.js`,
  `mod_acl_ux_m4_review_fixes_test.js` (D1 hit-area),
  `round1020_ui_rework_test.js`, `round1020_ui_test.js`,
  `round1021_ui_audit_test.js`,
  `round1025_hotfix10_glass_geometry_bg_test.js`, `routing_test.js`.
- Python: `test_model_routing_registry_coverage.py` (2),
  `test_mod_acl_ux_01_m4_module_params.py` (3),
  `test_mod_acl_ux_01_m4_catalog.py` (1), а также наборы
  `test_webapp_f11_round1025.py`, `test_status_section_ui_merge_round1019.py`,
  `test_webapp_asap_cover_ui_v21.py`,
  `test_webapp_evol_w10_sections.py`, `test_webapp_evol_w11_controls.py`
  (20 падений на base; после правок — 19, одно старое падение
  `TestEvolStatusOrderWave2::test_health_javascript_map` больше не
  воспроизводится). Часть e2e-тестов падает из-за отсутствующего
  Playwright-браузера в окружении, не из-за кода.

## Ограничения и неустранённые наблюдения

- Живой Telegram Desktop/Android Mini App, реальный Gateway/профиль и
  production-приёмка не выполнялись (не входит в локальную задачу Builder;
  профиль/Gateway не трогались).
- Text zoom проверен через CSS zoom 1.25 на 390/1280, не через изменение
  системного масштаба шрифта в Telegram WebView.
- В холодном headless-прогоне начальная Decrypt-композиция статуса иногда
  стартует с задержкой/не успевает до первого кадра; то же наблюдалось на base
  (в контрольной пробе base 3/8 холодных запусков не показали активный
  `revealItems`). В candidate дополнительно исправлена отмена ожидающего
  retry при повторном уведомлении того же маршрута; покрытие новых блоков
  зафиксировано по фактическим целям `_revealComposition` (см. `decrypt` в
  `raw/capture_after.json`).
- На desktop (>1199px) порог 44px к сенсорным целям не применяется; на
  touch-ширинах 360/390/768 видимых целей <44px нет (0).
- Остальные старые замечания из base-набора тестов не исправлялись и не
  расширяли область этой задачи.
- После независимой проверки исправлены все 3 блокирующих пункта (B1–B3) и
  два nonblocking-пункта (ложная пустая карточка поиска, склонение «день»);
  продвинутые legacy-формы остаются за закрытым disclosure.
- Живая приёмка Telegram Desktop/Android Mini App и production-доставка
  по-прежнему не выполнялись (R05-RELEASE/DevOps/Reviewer).
