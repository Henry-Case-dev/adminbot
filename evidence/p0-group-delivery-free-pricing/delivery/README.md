# P0 2026-12-24 · групповая доставка и персональное меню

**Итог:** исправлен общий механизм групповой доставки/выбора канала (ТЗ §1 и уточнение владельца `plans/owner_inputs/2026-12-24-p0-group-delivery-amendment.md`). Ценообразование (§2 ТЗ) в этот hotfix не входит и не заявляется исправленным. Live Telegram, production deploy и версия не проверялись/не менялись.

- **База (ветка/worktree):** `4ca7ea6f07f97ca1148653d16625b1392bcc2627` (`docs(evidence)` поверх production-коммита; код совпадает с развёрнутым `e01594fa290e41404bebf38818541b4145aa97bd`, разница только в 17 файлах evidence).
- **Кандидат (product runtime/tests):** `6e2ba04e071251ec41dae5c6af1005f7261b9d98`, ветка `hotfix/p0-group-delivery`.
- **Формат проверки:** локальная управляемая Telegram-имитация (`aiogram.Bot` + fake session/recording transport), в одном тесте — настоящий `aiogram.Dispatcher`/`Update`; production только read-only recon. **Live Telegram/Sales/real participant НЕ запускались.**

## Производственный recon (read-only, ID обезличены)

Время сбора: `2026-12-23T22:06Z`. Секреты/токены/переписка/платёжные данные не печатались и не сохранялись.

| Факт | Значение |
|---|---|
| Развёрнутый коммит | `e01594fa290e41404bebf38818541b4145aa97bd`, ветка `release/2.58.385-final` |
| Версия | `APP_VERSION = "2.58.385"` (`config/settings.py`) |
| Процесс | `admin_bot.service` active, `/var/www/admin_bot/venv/bin/python bot.py`, Python 3.12.3 |
| Установленный aiogram | **3.31.0** (`importlib.metadata`), несмотря на `requirements.txt: aiogram>=3.31.0,<4.0.0` |
| Bot API | локальный `adminbot-telegram-bot-api` (`aiogram/telegram-bot-api:latest`, binary **Bot API 10.3**) на `127.0.0.1:8081` |
| Реальные возможности aiogram 3.31.0 в процессе | `SendMessage.model_fields` содержит `ephemeral_message_parameters`; `EphemeralMessageParameters` содержит `receiver_user_id`; `Bot` имеет `edit_ephemeral_message_text`, `edit_ephemeral_message_reply_markup`, `delete_ephemeral_message`; сериализация `SendMessage` содержит `ephemeral_message_parameters` с `receiver_user_id`/`callback_query_id`/`replace_callback_query_message` |
| Миграции | SQLite `local_database.db`: `schema_migrations` max = 67 (`ibm_bit_pool_v67`), соответствует 2.58.385 |
| Целевой чат (псевдоним) | `cbb8fd239` по sha256-id; тип `supergroup`, `is_forum` отсутствует (не форум); тема/тред не задан (`source_thread_id=None`) |
| Роль бота в целевом чате | `getChatMember`: `administrator`; права включают `can_delete_messages`, `can_restrict_members`, `can_pin_messages`, `can_manage_chat` и др.; админов в чате 3 |
| Настройки целевого чата (фрагмент) | `shop.products.moderation.enabled=true`, `shop.moderation.actions.kick.enabled=true`, `shop.moderation.allow_admin_moderation=true`; явного chat-override цены/режима для `kick` в `chat_profiles.chat_params` не обнаружено. В глобальном `bot_settings` присутствуют только ключи `shop.moderation.actions.{delete_new_messages,media_restrict,mute,temp_ban}.pricing_mode`, без цены/режима `kick` (точная причина отказа по цене — отдельный §2, здесь не исправлялась) |
| Следы инцидента | В `shop_panel_drafts` целевого чата три moderation-черновика пользователя `c20f9e03a` (16:09, 17:38, 17:42 UTC 23.12), все `stage=expired`, без заказа. В `shop_panel_deliveries` — 2 активных/завершённых buyer-доставки с `transport=private`, `source_chat_id=целевой чат`, `delivery_chat_id=инициатор` (16:09 и 17:38), и 2 observer-записи `transport=undelivered`/`cleanup_state=unavailable`. В journal 16:09:02 и 17:38:16 — `[shop-delivery] observer private failed | TelegramForbiddenError` |
| Восстановление истории | Точный текст сообщения инцидента и экран в истории не сохраняются в логах/БД (только метаданные черновиков). Маршрут и причина ниже установлены по коду/метаданным/логам и воспроизведены локально; формулировка переписки не публикуется и не придумывается |

### Установленный маршрут инцидента

1. Групповой запрос (обычное сообщение) попал в персональную выдачу магазина (`send_personal_message` → `services/shop_window_delivery.deliver_owner`).
2. `_ephemeral_supported(bot)` проверял **номер версии** `aiogram.__version__` и требовал `>= (3, 34)`. В production установлен `3.31.0`, поэтому проверка возвращала `False`, хотя реальные поля моделей и методы ephemeral API в этом пакете присутствуют (подтверждено introspection + сериализацией на сервере).
3. Как следствие, групповой сценарий сразу уходил в `_send_private` инициатору в ЛС (сохранённые delivery-записи `transport=private`), а копии наблюдателям также пытались уйти в ЛС и падали с `TelegramForbiddenError` (наблюдатель не открывал ЛС боту).
4. Дополнительный дефект того же механизма: `deliver_owner` искал существующее окно на редактирование **до** выбора канала и без привязки к `source_chat_id/thread/transport`, поэтому ранее открытое `private`-окно могло перехватить новый групповой запрос и редактироваться в ЛС.

## Что изменено

### `services/shop_window_delivery.py`
- `_ephemeral_supported`: проверка фактической возможности установленного пакета (поля `SendMessage.ephemeral_message_parameters`, `EphemeralMessageParameters.receiver_user_id`, методы `send/edit/delete_ephemeral_*`), без порога версии; явный `supports_ephemeral` для тестовых двойников сохранён.
- Новый выбор канала **до** поиска окна: `desired_owner_transport` (групповое событие → ephemeral; ЛС-событие/явный DM-переход → private; `force_private` не переопределяет групповое событие). Поиск существующей записи — `matching_owner_delivery` только по точной области `recipient/role/transport/source_chat/source_thread`.
- `deliver_owner`: групповой сценарий использует ephemeral (`chat_id` исходной группы, `message_thread_id` темы, `receiver_user_id` инициатора, `callback_query_id` для callback/без прав админа, `reply_parameters.ephemeral_message_id` для входящего ephemeral-ответа). Старое `private`-окно не редактируется и не перехватывает запрос, если групповой канал доступен.
- При технической недоступности группового персонального канала (нет ephemeral-возможности/прав/отправка невозможна) разрешён DM-fallback персонального меню согласно уточнению владельца; при неудачной отправке в обоих каналах — один нейтральный публичный ответ в исходную группу/тему на исходную реплику: `send_group_unavailable` (`«Не получилось открыть меню здесь.»`, кнопка «Открыть меню» через короткоживущий непрозрачный ключ `sp:open:<token>`, привязанный к инициатору/чату/теме/сессии/ревизии; без ephemeral-возможности — только безопасная общая deep-link кнопка, либо текст «Меню здесь сейчас недоступно.» без кнопки). В публичной части нет цели/заказа/цены/персональных кнопок/платёжных данных. Если не удаётся записать даже в группу — фиксируется `undelivered`-запись/лог, успех не подделывается, ЛС не используется.
- Неуспешное редактирование старого окна сохраняет его читаемым без кнопок (не удаляет до фактической замены); неуспешное редактирование ephemeral заменяется новым ephemeral в той же группе/теме (без DM-перехода из-за временного сбоя edit). Повторное открытие того же состояния не создаёт заказ/счёт/голос/санкцию (доставка не выполняет бизнес-действие).
- Очистка неожиданной публичной доставки/неверного получателя/чата/темы (`_neutralize_unexpected_ephemeral`) сохранена и распространена на новый путь; при таком инциденте DM-fallback не выполняется, публичный ответ нейтральный.
- Фото-предпросмотр (`deliver_owner_photo`) использует тот же выбор канала: ephemeral в группе/теме, DM только при технической недоступности, без публичной картинки.
- Копии наблюдателям: в группе только ephemeral для администраторов; при недоступности — честная `undelivered`, без автоматического DM (наблюдательская копия не является персональным меню покупателя).
- `lookup_event_delivery`/`lookup_event_deliveries`: для групповых событий проверяется совпадение `source_chat_id`/`source_thread_id`/transport, для ЛС — private; чужая/устаревшая/из другой темы кнопка не получает привязку.

### `handlers/shop_panel.py`
- `_deliver_main_view` больше не ищет/редактирует окно до выбора канала — делегирует `deliver_owner`; старые private-окна не перехватывают групповой запрос; убран `force_private` heuristic по существующему private-окну.
- `_edit_session_message`: канал выбирается по событию до поиска записи; активные private-маркеры не удаляются как публичные group-сообщения; терминальная карточка `done` сохраняет прежнюю durable-семантику.
- `send_personal_message` передаёт `session_token`/revision для безопасного повтора; `_reply` больше не дублирует публичный fallback (централизованно в `deliver_owner`); `open_shop_panel` не дублирует нейтральный ответ.
- Добавлен обработчик `sp:open:<token>`: проверяет владельца, чат, тему, срок, валидность сессии/`intake`-сессии; чужое нажатие отклоняется без открытия чужой сессии; владелец безопасно переоткрывает то же состояние (панель/сессия/`intake`), без нового заказа/счёта/голоса.
- `_send_private` сохранён как осознанный переход в ЛС для персональных разделов «Мои покупки»/«Мои активные услуги» (история/платежи); прямые ЛС-отправки `_private_neutral`/`_reissue_owner_link`/`_send_private_chooser` защищены от группового события; deep-link `/start shop_...` продолжает явно начатый DM-диалог.
- Публичные сообщения услуг (опросы/итоги/исполнение) не переводились в персональные и остаются в группе существующими сервисами.

### `handlers/shop_votes.py`
- Для ephemeral-карточек сохраняется `ephemeral_message_id` как идентификатор prompt-сообщения; продолжение ответом в группе сопоставляется с ephemeral id (а не нулевым `message_id`).
- Отрисовка исходов/уточнений идёт через общий персональный транспорт; ревизии/сессии/fingerprint кнопок сохранены.

### Уточнение владельца (amendment)
Принято буквально: персональное меню не является конфиденциальностью публичных действий; инициатор/цель/действие/голосование/результат/исполнение остаются публичными как раньше. Основной канал — исходный чат/тема (ephemeral). DM-fallback персонального меню разрешён только при технической невозможности доставить его в группе (например, бот не админ/нет ephemeral-возможности), а не из-за старого private-окна или временного сбоя редактирования. Публичные сообщения не переводятся в ЛС; нет дублирования personal+public; оплата/счёт по-прежнему только в ЛС (приватность платёжных реквизитов), «Мои покупки»/история остаются приватным осознанным переходом.

## До/после: локальный управляемый probe

Команда: `/scratch/r05-venv312/bin/python evidence/p0-group-delivery-free-pricing/delivery/probe_before_after.py`
(база загружается из git `4ca7ea6f...`, текущий модуль — кандидат; без сети и без production).

Фактический вывод:
```
probe_capability fields=send_ephemeral=True params_receiver=True
  base(aiogram.__version__='3.31.0')=False
  current(aiogram.__version__='3.31.0')=True
probe_group_old_private[base]: ok=True ephemeral=0 private_sends=0 old_private_edits=1 edited_ids=[555]
probe_group_old_private[current]: ok=True ephemeral=1 private_sends=0 old_private_edits=0 edited_ids=[]
probe_neutral_failure[base]: ok=False reason=private_unavailable public=0 private=0 text=None
probe_neutral_failure[current]: ok=False reason=private_unavailable public=1 private=0 text=Не получилось открыть меню здесь.
```

## Локальные тесты

Команда (Python 3.12, `/scratch/r05-venv312/bin/python`, aiogram 3.34.0):
```
pytest -q \
  tests/test_p0_group_delivery_2026_12_24.py \
  tests/test_shop_panel.py tests/test_shop_moderation_intake.py \
  tests/test_shop_vote_effects.py tests/test_shop_vote_result_delivery.py \
  tests/test_moderation_numeric_target_plain_2026_12_14.py \
  tests/test_shop_visual_now.py \
  tests/test_shop_private_windows_2026_12_23.py \
  tests/test_shop_window_float_acceptance_01.py \
  tests/test_shop_window_lifecycle_02.py tests/test_shop_window_cleanup_03.py \
  tests/test_audit_addressee_unmute_shop_2026_12_23.py \
  tests/test_shop_acceptance_virtual_e2e.py \
  tests/test_shop_pending_input_plain_2026_12_12.py --timeout=90
```
Результат: **416 passed** (2 незначительных deprecation/urllib warning).

Новый файл `tests/test_p0_group_delivery_2026_12_24.py` (13 тестов) покрывает:
- capability по реальным полям/методам при `aiogram.__version__='3.31.0'` (и negative для отсутствующего transport surface);
- групповой `/shop` в форуме/теме с существующим старым private-окном: одно ephemeral-окно инициатору в исходном чате/теме, ноль private send/edit, старое private-окно не редактируется;
- сбой редактирования ephemeral → замена в той же группе/теме без DM, без заказа/счёта;
- non-admin бот: DM-fallback персонального меню разрешён (уточнение владельца);
- non-admin + закрытая ЛС: один нейтральный публичный ответ в теме на исходную реплику, кнопка «Открыть меню» с непрозрачным ключом; чужое нажатие отклонено и ничего не отправляет/не открывает; нажатие инициатора переоткрывает меню ephemeral через `callback_query_id` без DM;
- transport без ephemeral: DM-fallback; при закрытой ЛС — нейтральный ответ с общей deep-link кнопкой без персонального токена;
- неожиданная публичная доставка / неверный получатель / неверная тема: очистка через delete/neutralize, ноль DM, нейтральный публичный ответ без персональных данных;
- рестарт: SQLite сохраняет ephemeral-binding; повторный `/shop` редактирует его, старое private-окно не перехватывает;
- продолжение уточнения ответом на ephemeral-карточку использует ephemeral prompt id и исходный чат;
- нейтральная кнопка для `intake`-сессии переоткрывает то же модерационное состояние через callback ephemeral;
- один тест с настоящим `aiogram.Dispatcher`/`Update`/`Message` и `FakeTelegramSession`: `/shop` в форуме/теме с предсуществующим private-окном → ephemeral в теме, `messages == []`, private-окно не редактируется.

Существующие тесты магазина/голосований/публичных результатов/окон обновлены только там, где старые ожидания противоречили новому контракту (нейтральный публичный ответ при полной недоступности вместо «ничего», фактическая capability-проверка вместо версии, приватный callback для проверки конкурентного редактирования private-окна); проверки отсутствия чужих заказов/счетов и публичных утечек сохранены/усилены.

## Границы приёмки, residual и честные пробелы

- **Сделано и доказано локально:** общий механизм выбора канала/области окна, ephemeral-доставка в группу/тему, защита от перехвата старым private-окном, DM-fallback только при технической недоступности группового канала (по уточнению), нейтральный fallback/retry с привязкой и защитой от чужого клика, очистка неожиданной публичной/чужой доставки, сохранение публичных сообщений/голосований/результатов существующими сервисами, отсутствие счетов/заказов при повторном открытии.
- **Не проверялось (live):** реальный Telegram Web/клиент, фактическая видимость ephemeral-сообщений у участников, 15-секундное окно callback/ephemeral в реальном Bot API, реальный production deploy/версия, реальные санкции/голосование на выделенном аккаунте. Это не заявляется как live PASS.
- **Production-факт без изменения:** установленный `aiogram 3.31.0` уже поддерживает ephemeral API; обновление пакета/`requirements.txt` не требовалось и не выполнялось. Локальный test venv использует aiogram 3.34.0, поэтому production-версия дополнительно проверена read-only introspection/сериализацией на сервере.
- **Отдельный §2 (цена):** не исправлялся в этой ветке; production-настройки целевого чата зафиксированы выше, чтобы не смешивать с delivery-исправлением. Закрытие P0 целиком требует отдельного исправления/проверки цены и фактического live/выделенного теста по ТЗ.
- **Остаточные риски:** старые `private`-окна в production не мигрировались и не удалялись (они больше не перехватывают новые групповые запросы, но могут оставаться в ЛС); observer-копии при недоступности ephemeral теперь честно `undelivered` (без DM); доставка ephemeral клиенту не гарантируется Telegram, серверная очистка/повторное открытие предусмотрены; в production журнал не содержит текста исходной переписки, поэтому историческая формулировка инцидента не восстанавливалась.
