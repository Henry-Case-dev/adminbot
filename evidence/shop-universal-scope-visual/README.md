# SHOP-UNIVERSAL-SCOPE-01 — F1 follow-up независимые визуальные доказательства

Не-авторский исполнитель визуальных доказательств. Повторная проверка
исправленного кандидата
`91b0a412ed3d2770dcc5226f8896b3d53ada78e5`
(tree `d8d883d955033ed4153df6a83dd0cf3512bd0d47`, parent
`a1223e2e806722e578215863ec387c568d8337ae`) на ветке
`evidence/shop-universal-scope-visual-f1` в worktree
`/scratch/worktrees/b09e23f3a1543f6e/SHOP-UNIVERSAL-SCOPE-VISUAL-F1`
(HEAD `696d182f13dce7a87554431ad029bcf3511f70ce` — evidence-коммит F1-логов
поверх продуктового кандидата).

Предыдущий пакет заменён свежими артефактами на кандидате `91b0a412`; старые
notes/скриншоты не используются. Изменён только пакет
`evidence/shop-universal-scope-visual/**`; продуктовый код, тесты, старые
ветки, workflow и production не менялись.

## Проверенные области (exact scopes)

1. `Админка магазина: настройка области видимости и делегирования поручений (общая и для чата)`
2. `Mini App/веб-поверхности: ошибки/состояния недоступных возможностей поручения`

Локальный реальный FastAPI/Web/Mini App стенд (шаблон, `app.js`, `app.css`,
shop-роутеры, сервисы, SQLite) на `/web/#/shop` и `/web/shop`; owner и
обычный member; 1280×900, 390×844, 320×640. Внешние границы симулированы
(Telegram Bot API/членство/токен initData, Telegram Stars, внешнее
`chat_params`, L1-модель намерения, глобальное `bot_settings`, состояние
ограничений). Это **не** официальный клиент Telegram.

## Драйверы и результаты

| Драйвер | Проверки | PASS | FAIL | PNG | Сырые данные |
|---|---:|---:|---:|---:|---|
| Playwright Chromium | 497 | 497 | 0 | 80 | `json/playwright_checks.json`, `raw/playwright_*` |
| Независимый MCP Browser Use (`browser_exec`, свой Chromium, не Playwright) | 352 | 352 | 0 | 67 | `json/browseruse_checks.json`, `raw/browseruse-*` |
| Доп. Browser Use скриншоты/проверки F1 | 8 | 8 | 0 | 8 | `json/browseruse_f1_screens.json`, `raw/browseruse-f1-screens-log.txt` |
| Реальный backend task/ToolRouter (`set_parameter`) | 14 | 14 | 0 | — | `json/f1_backend_checks.json`, `raw/f1-backend-log.txt` |

Всего 147 PNG, `findings = []`, `page_errors = []`, новых дефектов не
обнаружено.

## F1 — правдивая запись групп параметров в области чата (подтверждено)

- **All-global-only группа `models_main`:** в области чата write-select
  disabled, с видимым пояснением и `title`: «В группе только общие настройки
  бота — в отдельном чате они не меняются.»; сохранённый через API
  `param_groups_write.models_main = allow` не показывается как разрешённый
  (select остаётся «Наследуется»), а effective API для
  `models.llm_model_name` — `deny` / `not_per_chat`.
- **Смешанная группа `memory_random`:** write-select доступен для per-chat
  подмножества с правдивым пояснением «В чате меняются только параметры,
  доступные для отдельного чата; общие настройки остаются
  заблокированными.»; `memory.random_uses_conversation_variant` effective
  `allow`; `random.primary_provider` (global-only) — `deny` / `not_per_chat`;
  группа `effective_write = mixed`, `chat_write_mixed = true`.
- **Глобальная область:** контрол группы `models_main` остаётся доступным
  без chat-note; сохранение/переоткрытие/перезагрузка работают; chat override
  не влияет на глобальную политику/каталог.
- **Сохранение/сброс:** group allow в чате сохраняется/переоткрывается/
  перезагружается; `models_main` allow не делает global-only параметры
  effective allow; reset возвращает наследование; глобальная область не
  затронута.
- **Реальная запись через task/ToolRouter:** `set_parameter` для
  `models.llm_model_name` и `random.primary_provider` в чате/глобале
  отклоняется (`not_per_chat`/denied), per-chat
  `memory.random_uses_conversation_variant` в чате успешно пишется; global-admin
  owner не может через chat override записать global-only параметры в global
  scope; при явном глобальном group allow глобальная запись работает.
- Проверено на 1280/390/320 (owner); скриншоты групп прокручены к целевым
  строкам (`pw-owner-1280-task-scope-chat-models-main-group.png`,
  `pw-owner-1280-task-scope-chat-memory-random-group.png`,
  `browseruse-f1-owner-1280-models-main-allow-saved.png` и др.).

## Предыдущие исправления и сценарии перепроверены

- **Админ-строка выключенного товара:** «Выключен»/«Покупка недоступна»,
  «Тестировать» disabled с причиной/tooltip «Товар выключен — тестовый запуск
  недоступен. Включите его в настройках.», та же схема для других выключенных
  товаров; защищённый вызов показывает видимое admin-notice и не открывает
  checkout; включённые task/personality открывают checkout с admin-баннером;
  «мёртвых» активных кнопок нет.
- **Цена task:** owner/member missing/invalid → одинаковая правдивая ошибка
  конфигурации, «Недоступно», disabled «Покупка недоступна», без «Для вас
  бесплатно»/«Бесплатно»; paid owner 500 ★ + одна метка «Для вас бесплатно»;
  explicit 0 → «Бесплатно» без привилегии; admin explicit launch работает.
- **Global-only параметры:** пояснение, `title`, `aria-describedby`, disabled
  select в чате; в общей области редактируются; критичные locked.
- **Пустой поиск:** доступный `role="status"` «Ничего не найдено» во всех
  вкладках; группы возвращаются при пустом запросе.
- **Внутренние ключи:** не видны в обычных строках; человеческие
  название/описание; ключ только в data-атрибуте; поиск по ключу и сохранение
  работают.
- **Админ-область:** вкладки/поиск/группы/expand-collapse/гейты/критичные
  locks/global/chat inherit-override-reset/save/reopen/reload/effective API;
  scope-only без изменения цен; «Настройки сохранены.».
- **Ошибки/доступ:** member 403 (global/chat/save) без утечки; API 422/403 с
  безопасным сообщением и сохранением черновика; `scope_invalid` с явным
  сообщением без контролов; Web/Mini App owner/member на 1280/390/320; без
  overflow/обрезки/токенов.

## Границы и честные пробелы

- Локальный изолированный стенд, не официальный клиент Telegram; реальные
  Telegram/Stars/production и живые LLM не проверялись; платежи и внешние
  вызовы не выполнялись.
- UI-ошибки 422/403 проверялись имитацией границы ответа; `scope_invalid` —
  реальное состояние сервера стенда; backend-проверка F1 использует реальные
  `task_scope`/`universal_capabilities`/`ToolRouter` с изолированными
  in-memory кэшами.
- В `raw/playwright_console.json` только несвязанные admin-boot 503
  изолированного стенда; `page_errors = []`.
- Секреты/initData отредактированы (`<redacted>`); production-данных и
  секретов в пакете нет.
- Workflow-задача не отмечалась. Артефакты: `identity.json`, `json/`, `raw/`,
  `png/`, `checks/`, `RESULT.md`, `SHA256SUMS`.
