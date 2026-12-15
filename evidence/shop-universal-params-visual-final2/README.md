# SHOP-UNIVERSAL-PARAMS-01 — повторная не-авторская визуальная проверка после BLOCK-1 (candidate 6a361b5a)

Не-авторский исполнитель визуальной проверки после исправления BLOCK-1.
Проверялся точный продуктовый кандидат
`6a361b5a7af315ca217dd63d2ce9698789f29a47` (tree
`ae5bfbdd7efbfa93e8621c905f943b0c082c0e7a`), база
`696d182f13dce7a87554431ad029bcf3511f70ce`. Работа выполнена в worktree
`/scratch/worktrees/b09e23f3a1543f6e/SHOP-UNIVERSAL-PARAMS-VISUAL-FINAL2` на
ветке `evidence/shop-universal-params-visual-final2` (исполненный HEAD при
прогоне `d9e7f8125a259a75205bed9117794506861e066a`, tree
`7e3df7bf469b927a0cfcf02012b75604b28a3b51`; commit этого evidence-пакета
указан в handoff). Продуктовый код и тесты не изменялись:
`git diff 6a361b5a..HEAD -- services web handlers config scripts tests` пуст;
добавлен только пакет `evidence/shop-universal-params-visual-final2/**`.
Полная привязка — `identity.json`, `checks/candidate-binding.txt`.

## Итог

| Поверхность | Инструмент | Проверки | PNG | Итог |
|---|---|---:|---:|---|
| Web/Mini App стенд (реальное приложение, изолированные внешние границы) | Playwright Chromium, 1280×900/390×844/320×640 | **109/109**, 0 failed | 31 | PASS, findings 0 |
| Тот же стенд, независимый прогон | MCP Browser Use `browser_exec` (свой Chromium, не Playwright) | **99/99**, 0 failed | 27 | PASS, findings 0 |
| Telegram-текст финального кандидата | извлечение фактических сообщений из `final-batch1/2.json` + локальный `tools.virtual_sim_viewer.render` | **225/225**, 0 failed | (PNG выше) | PASS, findings 0 |
| **Всего** | | **433/433** | **58 PNG** | findings 0 |

BLOCK-1 закрыт: в `params_overlap_admin_change` подтверждение на «включи
саммари на один час» при действующем двухдневном отключении говорит «после
окончания срока настройка снова выключится» (не «снова включится»), и это
совпадает с durable holders (после 1 часа действует оставшийся false-holder;
после 2 дней — база true). Все прежние findings 1–3 и 5–9 закрыты/подтверждены
без регрессии, новых находок нет; подробная таблица и точные цитаты —
`findings.md`, `result.md`, `checks/telegram-text.txt`,
`checks/obligations-labels.txt`.

## Что реально отрендерено

Стенд — локально поднятое реальное приложение `web.app.create_app` из
оцениваемого worktree (шаблоны, `app.js`/`app.css`, роутеры,
`ShopPaymentService`, SQLite-хранилища). Симулированы только внешние границы:
Telegram Bot API/членство/Stars, внешнее хранилище `chat_params` (in-memory
через канонический `services.chat_params` seam), внешний `bot_settings`
(`IsolatedCache`, заполненный по реальному `param_catalog`/Settings-дефолтам),
L1-модель намерения, task-planner, очередь/гранты и состояние ограничений.
Stand-only маршруты `/__visual__/*` вызывают реальные продуктовые пути
(`ToolRouter.dispatch('set_parameter')`, `obligations_admin`,
`current_state`, реальный cancel/POST config через UI). Это не официальный
клиент Telegram.

### Web surfaces

1. **Settings → PERMsoc** (`/web/#/permsoc`, реальный `GET/POST /api/config`):
   карточка «Славик: ответ «пошёл нахуй»» под блоком «Славик» видна без поиска
   и после поиска `пошёл`; описание читаемо через раскрытие «Что это?»; сырой
   `flags.slavik_catchall_enabled` остаётся только вторичным `tech-key` с
   копированием, не заголовком. На 1280×900, 390×844, 320×640 нет
   clipping/overflow. Пустой поиск `нет-совпадений-zzz` показывает
   `[data-empty-search]` с `role="status"`, `aria-live="polite"` и текстом
   «Ничего не найдено по запросу «нет-совпадений-zzz».», owner-оболочек 0.
   Существующие тумблеры PERMsoc работают (owner «Костик» и карточка
   `flags.olya_caption_enabled` меняют состояние через реальный POST и сервер,
   затем восстановлены).
   Скриншоты: `png/pw-*-settings-permsoc-*.png`,
   `png/browseruse-*-settings-permsoc-*.png`.
2. **Shop admin → Активные действия** (`/web/#/shop`): реальные временное и
   условное обязательства `flags.summary_enabled=false` дают карточки с
   «цель настройка «Модуль саммари включён»», «Порядок: однократно · Окончание:
   <дата UTC>» и «Порядок: по условию · Окончание: до выполнения условия»,
   строку `[data-shop-action-schedule]`, без `parameter_override` и без
   overflow/clipping. Пустое состояние, confirm-диалог, отмена через UI,
   восстановление базы и очистка holder'ов подтверждены. Скриншоты:
   `png/pw-*-active-actions*.png`, `png/browseruse-*-active-actions*.png`.
3. **Редактор «Дать поручение» → «Параметры»**: строка
   `flags.slavik_catchall_enabled` с заголовком и описанием читаема на всех
   трёх размерах, без обрезки/overflow и без сырого ключа как основного.
   Скриншоты: `png/pw-*-task-scope-*.png`,
   `png/browseruse-*-task-scope-param.png`.
4. **Mini App compact `/web/shop` (390)**: витрина без admin-shell/каталога,
   overflow 0. Скриншоты: `png/pw-390-miniapp-storefront.png`,
   `png/browseruse-390-miniapp-storefront.png`.

### Telegram text surfaces

Из exact-candidate `evidence/shop-universal-params-01/real-model/final-batch1.json`
(7/7 PASS) и `final-batch2.json` (5/5 PASS, прозрачная композиция
exact-candidate прогонов по `composition_note`) извлечены 16 фактических
сообщений бота по 12 кейсам. Привязка проверена: commit/tree совпадают с
`6a361b5a`/`ae5bfbdd`, все 26 записей `file_sha256` в каждом финальном батче
совпадают с файлами worktree; `summary.json`, `final-tools-batch.json` и
exact-candidate failed-attempts также сверены. Точный текст —
`raw/telegram-messages.json`, HTML — `raw/telegram-render-all.html` (рендер
существующим `render_item`/`_STYLE` с явной плашкой «СИМУЛЯЦИЯ · не реальный
Telegram»); скриншоты — `png/pw-*-telegram-*.png`,
`png/browseruse-*-telegram-*.png`. Сообщения в реальный Telegram не
отправлялись.

Проверки: ноль `flags.*`/`ob1_`/`md1_`/`parameter_override`/Unix epoch/raw
seconds/`55001`/английских `chat`/`override`/`initiative`; даты, время и (где
указан) день недели совпадают с durable expiry; restore-формулировки сверены с
durable holders/base (включая BLOCK-1 overlap, отмену и условие); отмена
называет настройку и восстановленное состояние; нет ложного успеха и
«бесплатно».

## Честные границы

- Только локальный изолированный стенд; официальный клиент Telegram, живые
  Telegram/Stars, production и деплой не проверялись и не затрагивались.
- Telegram-поверхность проверена по фактическому тексту exact-candidate
  real-model JSON и локальному read-only просмотрщику, а не по скриншоту
  официального клиента/live-отправке.
- `final-batch2.json` — прозрачная композиция exact-candidate прогонов; failed
  stochastic attempts сохранены в builder evidence.
- Browser Use проверял DOM/вёрстку/состояния/скриншоты; отдельный лог
  console/pageerror вёлся Playwright (`page_errors=[]`; 35 общих консольных
  error от несвязанных boot-эндпоинтов 503/500).
- Шрифтовой fallback headless Chromium в локальном Telegram-просмотрщике
  показывает часть emoji квадратами (документированное ограничение рендерера);
  точный исходный текст сохранён в JSON.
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
