# Shop live E2E — 2.58.297 (test chat «Тестовая»)

- Дата проверки: 2026-12-02, 23:25–23:45 local (UTC+12) / 11:25–11:45 UTC.
- Кандидат: `ce28a2943058b982208b01a119ac5d89459bd7bb` (APP_VERSION 2.58.297), по
  `plans/reports/release-2.58.297-delivery.md`. Собственная проверка identity/health
  production в этой задаче не выполнялась: live-сценарии не стартовали.
- Итог: **live-приёмка не выполнена — транспорт тестового пользователя не авторизован.**
  Продуктовый дефект не обнаружен и не заявляется; ни один сценарий не считается
  пройденным.

## Блокер: нет авторизованной сессии тестового аккаунта

Канонический чат подтверждён read-only через Bot API (`getChat`):
`-1005778012842`, `supergroup`, title «Тестовая», без username.
Администраторы: `LightNight33` (id 9190579388, administrator) — тестовый аккаунт,
`PERMsoc_bot` (id 8802473181, administrator), `Lightnight25` (id 5885953495, creator).
Бот — administrator, `can_delete_messages=true`, `can_restrict_members=true`.

Однако обе штатные транспорты тестового аккаунта не авторизованы:

1. **Telethon.** Прямое подключение из этой среды падает `ConnectionError` (таймауты
   TCP к DC Telegram); через временный loopback-ретранслятор соединение устанавливается,
   но `python -m tools.telegram_e2e --transport telethon whoami` возвращает
   `NotAuthorized: the Telethon session is not authorized as a user`.
   Проверка `lightnight.session` и `check_copy.session`:
   `is_user_authorized() == False` для обоих.
2. **Browser.** Durable browser profile существует (не сбрасывался), но
   `browser-check` возвращает:
   ```json
   {"state":"login_required","reason":"login_required","ui_variant":"a",
    "storage_present":true,"chat_title_matches":false}
   ```
   В профиле `number_of_accounts = "0"`; слоты `account1..4` содержат только
   «висячие» `dc2_auth_key`/`dc2_server_salt`/`sign_in_dc_id` без `userId`.
   Telegram Web `/a/` и `/k/` показывают экран QR-входа.
   Все четыре `dc2_auth_key` импортированы в отдельные временные Telethon-сессии
   (включая web API ID 2040): `get_me() == None`, авторизованного пользователя нет.
   Это не проблема выбора UI-варианта и не сетевой таймаут: ключи не дают входа.

Причина — не продуктовая: в хранилище тестового аккаунта нет действующей
авторизации (сессия отозвана/истекла либо профиль утратил состояние входа). Для
восстановления нужен вход в Telegram под `LightNight33` (код/2FA на телефон аккаунта
или QR-сканирование). Агент не может получить этот код самостоятельно; это внешний
prerequisite, а не QA владельца. После повторной авторизации `lightnight.session`
(и/или durable browser profile) приёмку нужно запустить заново с начала.

### Хронология диагностики (local UTC+12)

- 23:31 — `whoami --transport telethon`: `NotAuthorized`; прямое подключение —
  `ConnectionError` (TCP timeout), через loopback-ретранслятор — соединение есть.
- 23:31–23:32 — `is_user_authorized()`: `False` для `lightnight.session` и
  `check_copy.session`.
- 23:32 — `browser-check --cdp`: `login_required`; профиль существовал до запуска,
  `storage_present=true`.
- 23:35–23:38 — импорт четырёх `dc2_auth_key` в временные сессии: `get_me()=None`
  для всех; `number_of_accounts="0"`.
- 23:39 — read-only Bot API: чат `-1005778012842` «Тестовая», тестовый аккаунт
  administrator, бот administrator.

## Сценарии

| # | Сценарий | Статус | Причина |
|---|---|---|---|
| 1 | `/shop`, панель, 6 товаров, цены/кнопки | NOT RUN | нет авторизованного пользователя для отправки команды |
| 2 | Карточка товара, back/close, edit-in-place | NOT RUN | то же |
| 3 | Free personality: описание, preview, confirm, эффект, cancel | NOT RUN | то же |
| 4 | Free task: описание, preview, confirm, эффект, cancel | NOT RUN | то же |
| 5 | Moderation/personality_vote: reply-target, poll, cancel | NOT RUN | то же |
| 6 | Генерации: баланс/квота, доставка/списание | NOT RUN | то же |
| 7 | Admin free run | NOT RUN | то же |
| 8 | Cancel/restart, terminal state, отсутствие дублей | NOT RUN | то же |
| 9 | Cleanup тестовых сообщений/заказов | NOT APPLICABLE | ни одного сообщения/заказа не создано |

Ни один live-сценарий не выполнялся; сообщений в «Тестовую» не отправлялось,
callback-кнопки не нажимались, заказы/счета/списания не создавались. Поэтому
проверять «панель без технических id», edit-in-place, отсутствие invoice, эффект
personality/task, poll, баланс и terminal state было не на чем.

## Что проверено read-only

- Bot API `getMe`: `PERMsoc_bot` (8802473181).
- `getChat(-1005778012842)`: id/type/title совпадают с
  `config.test_environment.TEST_CHAT_ID` и `TEST_CHAT_TITLE`.
- `getChatAdministrators`: тестовый аккаунт `LightNight33` (9190579388) —
  administrator; creator `Lightnight25` (5885953495).
- `getChatMember(bot)`: administrator, права на удаление сообщений и ограничения есть.
- Каталог/цены/эффективный checkout через production API в этой задаче не
  запрашивались: это не заменяет live-сценарий и уже покрыто release-отчётом 2.58.297.

## Ограничения и вывод

- Live-приёмка магазина после 2.58.297 **не подтверждена**. Нельзя утверждать, что
  сценарии 1–9 работают или не работают; доказательств их выполнения нет.
- Продуктовый код не изменялся; дефектов продукта не выявлено.
- Сессия/профиль не сбрасывались и не удалялись; durable browser profile сохранён.
  Временные диагностические сессии, скрипты, loopback-ретранслятор и headless
  Chromium остановлены/удалены. Открытая для диагностики вкладка Telegram Web в
  браузере владельца закрыта. Тестовые сообщения и заказы отсутствуют.
- Для продолжения: восстановить авторизацию `LightNight33` (то же, что
  `lightnight.session` / durable profile) и перезапустить эту приёмку. Только после
  этого можно фиксировать pass/fail по каждому из девяти сценариев.
