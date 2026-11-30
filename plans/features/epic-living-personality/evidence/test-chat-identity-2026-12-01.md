# «Тестовая» — фактическая identity чата (read-only проверка Bot API)

Дата: 2026-12-01. Роль: независимая read-only проверка identity выделенного тестового чата (правило проекта «Тестовая», `POST-DEPLOY-TEST-CHAT-01`).
Кандидат production: `e07b5955a53e957f15b3f924be0fdca303a14f29` (2.58.278), хост `192.255.209.205:/var/www/admin_bot`. Сообщения не отправлялись, настройки/промпты/роли/файлы не менялись; записан только этот файл.

## Итог (канонический id для регистрации)

| Свойство | Значение |
|---|---|
| canonical Bot API `chat.id` | **`-1005778012842`** |
| `type` | **`supergroup`** |
| `title` | **«Тестовая»** |
| `username` | отсутствует (приватная супергруппа, `invite_link` есть) |
| `is_forum` | поле в ответе отсутствует → форумность не подтверждена и не предполагается |
| `migrate_to_chat_id` | отсутствует (миграции не было) |
| участников (`getChatMemberCount`) | 2 |
| бот | `8802473181` / `@PERMsoc_bot` («Базовичок»), статус `administrator` |

Сырой peer ID `5778012842` **не является** Bot API chat id: `getChat(5778012842)` → `400 Bad Request: chat not found`. Для супергруппы Bot API принимает только форму `-100…`; вариант обычной группы `-5778012842` тоже не резолвится (`chat not found`). Ожидание правила (`-1005778012842` при типе supergroup) подтверждено фактическим ответом, а не догадкой по названию.

## Условия измерения

- Python: `/var/www/admin_bot/venv/bin/python` (штатное venv, без новых зависимостей), `urllib` stdlib.
- Bot API endpoint: локальный Bot API сервер (`LOCAL_BOT_API_URL`, host `localhost:8081` из `.env`), т.е. те же ответы, что видит сам бот; токен читался из `/var/www/admin_bot/.env` (переменная `API_TOKEN`), значение не выводилось.
- Только read-only методы: `getMe`, `getChat`, `getChatMember`, `getChatMemberCount`, `getChatAdministrators`.
- SSH: одиночные последовательные сеансы по ключу, без ретраев авторизации, без параллельных подключений.

## Ответы API (sanitized, дословно)

### getMe

```json
{"ok": true, "result": {"id": 8802473181, "is_bot": true, "first_name": "Базовичок",
 "username": "PERMsoc_bot", "can_join_groups": true, "can_read_all_group_messages": true,
 "supports_inline_queries": true}}
```

### getChat(chat_id=5778012842) — сырой peer ID

```json
{"ok": false, "error_code": 400, "description": "Bad Request: chat not found"}
```

### getChat(chat_id=-1005778012842) — канонический id

```json
{"ok": true, "result": {"id": -1005778012842, "title": "Тестовая", "type": "supergroup",
 "invite_link": "https://t.me/+uHTgA1ZwuA05OTEy",
 "permissions": {"can_send_messages": true, "can_send_media_messages": true, "can_send_polls": true,
  "can_send_other_messages": true, "can_add_web_page_previews": true, "can_react_to_messages": true,
  "can_change_info": true, "can_invite_users": true, "can_pin_messages": true, "can_manage_topics": true},
 "join_to_send_messages": true, "max_reaction_count": 11, "accent_color_id": 0, "photo": {...}}}
```

(поле `photo` содержит `file_id`/`file_unique_id` чата — к identity отношения не имеет, приведено сокращённо)

### getChat(chat_id=-5778012842) — вариант обычной группы

```json
{"ok": false, "error_code": 400, "description": "Bad Request: chat not found"}
```

### getChatMember(chat_id=-1005778012842, user_id=8802473181)

```json
{"ok": true, "result": {"user": {"id": 8802473181, "is_bot": true, "username": "PERMsoc_bot"},
 "status": "administrator", "can_be_edited": false, "can_manage_chat": true,
 "can_change_info": true, "can_delete_messages": true, "can_invite_users": true,
 "can_restrict_members": true, "can_pin_messages": true, "can_manage_topics": true,
 "can_promote_members": false, "can_manage_video_chats": true, "can_manage_tags": true,
 "can_send_welcome_messages": true, "can_post_stories": true,
 "is_anonymous": false, "can_manage_voice_chats": true}}
```

Примечание по полям прав: у `ChatMemberAdministrator` нет отдельного `can_send_messages`/«can_read» — отправка регулируется `permissions.can_send_messages` самого чата (`true`), чтение — `getMe.can_read_all_group_messages` (`true`) плюс статус администратора. Фактического запрета на отправку нет.

### getChatMemberCount и getChatAdministrators

```json
{"ok": true, "result": 2}
```

Администраторы: бот `8802473181` (`administrator`) и владелец `5885953495` / `@Lightnight25` (`creator`). Т.е. членство бота подтверждено, чат принадлежит владельцу.

## Что это значит для кода

- Регистрировать тестовый чат нужно по `chat.id = -1005778012842` (64-bit signed int, тип `supergroup`); сырой `5778012842` в Bot API-вызовах даёт `chat not found` и не должен попадать в реестр как chat id.
- Сообщение о «raw peer ID, DC 2» совместимо с наблюдаемым: `5778012842` — MTProto-идентификатор канала без префикса; Bot API его не принимает. DC Bot API не раскрывает.
- В коде репозитория `5778012842` пока не зарегистрирован нигде, кроме документации (`AGENTS.md`, `plans/progress_scope.json`, owner inputs), — регистрация канонического id остаётся частью `POST-DEPLOY-TEST-CHAT-01`.

## Остаточная неопределённость

1. `is_forum` в ответе не пришёл; локальный Bot API может опускать это поле. Форумность не подтверждена и для E2E не требуется; если понадобятся топики — проверить отдельно, без догадок по названию.
2. `migrate_to_chat_id` отсутствует — это закрывает вопрос миграции группы в супергруппу: id стабилен.
3. Проверены только read-only свойства. Реальная отправка/получение в чате сознательно не выполнялись (запрет на сообщения в этой задаче).
