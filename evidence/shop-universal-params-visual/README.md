# SHOP-UNIVERSAL-PARAMS-01 — независимая визуальная проверка (candidate 054a33e5)

Не-авторский исполнитель визуальной проверки. Проверялся точный продуктовый
кандидат `054a33e5308d0d0b47ade0c1067a3d769c404ab4` (tree
`ef00a11e807fce1678d237de180f2c1029c7168f`), база
`696d182f13dce7a87554431ad029bcf3511f70ce`. Работа выполнена в worktree
`/scratch/worktrees/b09e23f3a1543f6e/SHOP-UNIVERSAL-PARAMS-VISUAL` на ветке
`evidence/shop-universal-params-visual` (HEAD при прогоне
`a3aacef0dd78bed80007029c198eef4e2f3b67be`). Продуктовый код и тесты не
изменялись: `git diff 054a33e5..HEAD -- services web handlers config scripts
tests` пуст, добавлен только пакет `evidence/shop-universal-params-visual/**`.
Полная привязка — `identity.json`, `checks/candidate-binding.txt`.

## Итог

| Поверхность | Инструмент | Проверки | PNG | Итог |
|---|---|---:|---:|---|
| Web/Mini App стенд (реальное приложение, изолированные внешние границы) | Playwright Chromium, 1280×900/390×844/320×640 | **60/60**, 0 failed | 24 | PASS по рендеру/вёрстке; 12 findings |
| Тот же стенд, независимый прогон | MCP Browser Use `browser_exec` (свой Chromium, не Playwright) | **51/51**, 0 failed | 18 | PASS по рендеру/вёрстке; 12 findings |
| Telegram-текст финального кандидата | извлечение фактических сообщений из `final-batch1/2.json` + локальный `tools/virtual_sim_viewer.render` | **75** (62 pass / 13 fail) | (в составе PNG выше) | 12/12 кейсов PASS; 13 проваленных копирайтинг/достоверность проверок — findings |
| **Всего** | | **186** (173 pass / 13 fail) | **42 PNG** | findings не скрыты |

Ноль `page_errors` в Playwright. 25 консольных error-записей — общие
«Failed to load resource» от несвязанных boot-эндпоинтов изолированной
админки (503: memory/chat_lore/overrides-map), не от затронутых config/shop
поверхностей; в `raw/playwright-console.json` они сохранены как есть.

## Что реально отрендерено

Стенд — локально поднятое реальное приложение `web.app.create_app` из
оцениваемого worktree (шаблоны, `app.js`/`app.css`, роутеры, `ShopPaymentService`,
SQLite-хранилища). Симулированы только внешние границы: Telegram Bot
API/членство/Stars, внешнее хранилище `chat_params` (in-memory через
канонический `services.chat_params` seam), внешний `bot_settings`
(`IsolatedCache`, заполненный по реальному `param_catalog`/Settings-дефолтам,
как production-сид), L1-модель намерения, task-planner, очередь/гранты и
состояние ограничений. Stand-only маршруты `/__visual__/*` вызывают реальные
продуктовые пути (`ToolRouter.dispatch('set_parameter')`,
`obligations_admin.list_obligations`, `current_state`, реальный cancel через
UI). Это не официальный клиент Telegram.

### 1. Каталог параметров (веб, Playwright + Browser Use)

- **Редактор «Дать поручение» → «Параметры»** (`/web/#/shop`, поиск
  `пошёл`): строка `flags.slavik_catchall_enabled` отображается человекочитаемо
  — заголовок `Славик: ответ «пошёл нахуй»`, группа `Функции PERMsoc:
  рубильники`, описание `Отправлять «пошёл нахуй» на каждое сообщение
  Славика, когда не сработали другие реакции. Выключишь — этот ответ
  пропадёт, остальные реакции Славика останутся.` На 1280×900, 390×844,
  320×640: без обрезки/горизонтального overflow, контролы не обрезаны, сырой
  ключ не показывается как основной текст. Скриншоты:
  `png/pw-*-task-scope-param.png`, `png/browseruse-*-task-scope-param.png`.
- **Настройки → PERMsoc** (`/web/#/permsoc`, реальный `GET /api/config`):
  API содержит элемент с корректными title/description/group, но на
  отрендеренной странице карточки/строки нет ни до, ни после поиска `пошёл`;
  поиск оставляет шесть пустых owner-блоков без сообщения «Ничего не
  найдено». Это finding `settings_permsoc_missing_catalog_row` +
  `settings_permsoc_empty_search_shell` (см. `findings.md`). Скриншоты:
  `png/pw-*-settings-permsoc-search.png`,
  `png/browseruse-*-settings-permsoc-search.png`.
- **Mini App compact `/web/shop` (390)**: только витрина, без admin-shell и
  без каталога/настроек; overflow нет. Скриншоты:
  `png/pw-390-miniapp-storefront.png`,
  `png/browseruse-390-miniapp-storefront.png`.

### 2. Активные поручения (веб + read-model, Playwright + Browser Use)

Через реальный `set_parameter` созданы два временных изменения
`flags.summary_enabled=false` в чате: со сроком `172800` сек и с условием
`ends_when={event: message, user_id: 55001}`. Реальные
`obligations_admin.list_obligations` и `current_state` дают корректные
человеческие подписи: target `настройка «Модуль саммари включён»` (без
`parameter_override`), recurrence `однократно`/`по условию`, end
`17.12.2026 11:07 UTC` / `до 17.12 11:07 UTC` и `до выполнения условия`;
`render_block` содержит `настройка «Модуль саммари включён»` и `до
выполнения условия`. После отмены через UI (`Отменить это
поручение/временную личность?`): live-список пуст, история содержит обе
записи со state `отменено` и человеческим target, holder'ы сняты, базовое
`flags.summary_enabled=true` сохранено. Полные факты —
`checks/obligations-labels.txt`, `raw/obligations-current-state-*.json`.

При этом **веб-вкладка «Управление магазином → Активные действия»** рисует
обе обязанности шаблонно: `Действие · … · активно · инициатор ID 7001 · с
15.12, 11:06 до 17.12, 11:06 · запусков 1` (срочная) и `Действие · … · с
15.12, 11:06 · запусков 1` (условная), плюс исходная фраза. Человеческого
target label, `по условию` и `до выполнения условия` на этой поверхности нет;
карточка условия выглядит как обычное действие только с датой старта. Сырой
`parameter_override` при этом не показывается. Это findings
`admin_actions_missing_human_target` и
`admin_actions_missing_condition_labels`. Пустое состояние
(`Активных управляемых действий нет.`) и отмена через UI работают на всех
трёх размерах без overflow. Скриншоты:
`png/pw-*-active-actions*.png`, `png/browseruse-*-active-actions*.png`.

### 3. Telegram-текст (фактические ответы финального кандидата)

Из `evidence/shop-universal-params-01/real-model/final-batch1.json` (7/7
PASS) и `final-batch2.json` (5/5 PASS) извлечены 16 фактических сообщений
бота по 12 кейсам. Привязка к кандидату проверена: commit/tree совпадают с
`054a33e5`/`ef00a11e`, все 26 записей `file_sha256` в каждом батче
совпадают с файлами worktree. Точный текст и исходные поля — в
`raw/telegram-messages.json`, HTML — в `raw/telegram-render-all.html`
(рендер существующим `render_item`/`_STYLE`, с явной плашкой «СИМУЛЯЦИЯ · не
реальный Telegram»); скриншоты — `png/pw-*-telegram-*.png`,
`png/browseruse-*-telegram-*.png`. Сообщения в реальный Telegram не
отправлялись.

Findings (подробно и с точными цитатами — `findings.md`,
`checks/telegram-text.txt`):

- **Сырые внутренние идентификаторы в 9 подтверждениях**: ключи
  `flags.summary_enabled`, `flags.slavik_catchall_enabled`,
  `flags.slavik_enabled`, `flags.vision_media_photo_docs`,
  `flags.chat_running_summary_enabled`; `ob1_…` (в т.ч. «ID обязательства»);
  epoch `1797590191`; английские `chat`/`override`/`(initiative)`; `id 55001`.
- **Неверная дата у Костика**: подтверждение говорит `до 23 ноября, ~15:41`,
  фактический срок — `2026-12-17 10:41 UTC` (17 декабря, четверг).
- **Несовпадение дня недели у инициативы**: текст обещает `до ближайшего
  понедельника`, фактический срок — `2026-12-22 10:52 UTC` (вторник).
- **Отмена без смысла восстановления**: `Поручение отменено. Больше не
  придёт.` не называет настройку и не подтверждает, что саммари снова
  включено; при этом фактическое состояние восстановилось.
- **Положительно**: условие «пока Славик не напишет» передано правдиво
  (первое сообщение, автоснятие, отсутствие срока, ручной возврат — кроме
  утечки ключа/id); ответ видимости называет саммари, два дня и `17 декабря`
  (день совпадает с UTC-сроком; локальная зона не проверялась независимо);
  «бесплатно»/фиктивного успеха в 16 сообщениях нет; отказ на критическую
  цену не заявляет успех или бесплатность (хотя отвечает общим экраном
  недоступности услуги).

## Честные границы

- Только локальный изолированный стенд; официальный клиент Telegram, живые
  Telegram/Stars, production и деплой не проверялись и не затрагивались.
- Telegram-поверхность проверена по фактическому тексту финального
  real-model JSON и локальному read-only просмотрщику, а не по скриншоту
  официального клиента/live-отправке.
- У `obligations_admin`/`current_state` в этом кандидате нет отдельного
  отрисованного браузерного экрана; их подписи проверены через реальный
  read-model/tool-output и сопоставлены с реально отрендеренной вкладкой
  «Активные действия».
- Browser Use проверял DOM/вёрстку/overflow/состояния, отдельный лог
  console/pageerror не вёлся; Playwright зафиксировал `page_errors=[]` и 25
  общих консольных error от несвязанных 503 boot-эндпоинтов.
- Шрифтовой fallback headless Chromium в локальном Telegram-просмотрщике
  показывает часть emoji квадратами (документированное ограничение
  рендерера); точный исходный текст сохранён в JSON.
- Это доказательство не является финальным одобрением; независимое ревью и
  решение остаются за Reviewer/Orchestrator. Workflow-задача не отмечалась.
- Временные стенды/логи в `/tmp/opencode` после прогона удалены; в пакете
  сохранены только компактные evidence-артефакты.

## Воспроизведение

Команды и точные параметры — `checks/commands.txt`. Скрипты —
`scripts/launch_stand.py`, `scripts/render_telegram_html.py`,
`scripts/run_playwright_checks.py`, `scripts/browseruse_checks.py`.
Скриншоты — `png/`, JSON-результаты — `json/`, сырые материалы — `raw/`,
контрольные суммы — `SHA256SUMS`.
