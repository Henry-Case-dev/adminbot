# Telegram E2E — live subagent smoke over the deployed SSH gateway

Date: 2026-12-03 (gateway times are UTC 2026-12-02 evening)
Candidate: detached `74f62aa0a` in clean worktree
`.../ADMINBOT-TELEGRAM-E2E-01-46e1c78d0c96-d0e1b3bf`
Mode: `--mode ssh` — the OpenCode subagent drives the deployed
`adminbot-e2e-gateway.service` on the VPS, not a local/browser session.

## Итог

**BLOCKED — live send/read/cleanup не выполнены.** Gateway CLI и SSH-транспорт
работают, но MTProto-сессия выделенного тестового аккаунта
(`LightNight33`) **отозвана на стороне Telegram**
(`AuthKeyUnregisteredError`). Поэтому фактическая отправка в канонический чат
невозможна без интерактивного повторного входа владельцем в TTY.

Живой прогон **не подделывался**: оба `send` вернули `ok=false`,
`code=not_authorized`; сообщение не создавалось.

Дополнительно найден **дефект**: `status`/`auth-status` некоторое время
показывали `authorized=true` из устаревшего кэша после отзыва сессии.

## Environment (имена только; значения не печатались)

```
ADMINBOT_E2E_SSH_KEY, ADMINBOT_E2E_SSH_HOST, ADMINBOT_E2E_SSH_USER,
ADMINBOT_E2E_REMOTE_DIR=/opt/adminbot-e2e/app
canonical chat id = -1005778012842
```

Все вызовы — `py -3 -m tools.telegram_e2e.gateway_cli --mode ssh ...` из
чистого worktree. Глобальные опции — до подкоманды.

## 1. Status / auth-status (начальное состояние)

```
status    (2026-12-02T20:57:01Z) gateway_pid=3139447
  telethon.connected = true
  telethon.authorized = true
  telethon.user = LightNight33 (user_id 9190579388)
  canonical_chat = { id: -1005778012842, title: "Тестовая" }
  scenario_lock.held = false
  browser.profile_state = "fresh", cdp_configured = false

auth-status (2026-12-02T20:57:09Z)
  authorized = true, state = "authorized", transport = "telethon",
  next_action = "ready"
```

`scenario_lock.held=false` — блокировки сценария нет. `browser` в состоянии
`fresh` (durable browser profile не авторизован), поэтому браузерный fallback
также недоступен без интерактивного входа.

## 2. Первый `send` (попытка живого сообщения)

Текст: `E2E gateway self-check 2026-12-03 subagent-ses_dc77`
(Session ID prefix `ses_dc77`; полный session id в артефакт не пишется.)

```
request_id = 8fef4222fbd14be481d05a85d5461822
ok = false
error.code = "not_authorized"
error.message = "the Telethon session is not authorized as a user;
                 authorize the dedicated test account first"
error.retryable = false
gateway_pid = 3139447
produced_at = 2026-12-02T20:57:22Z
```

**Message id: НЕТ.** Сообщение не отправлено; в чате ничего не появилось.

## 3. Причина (журнал gateway, read-only)

```
Dec 02 20:33:19  telethon connecting ... Connection complete
Dec 02 20:33:20  request op=auth_status ok=True
Dec 02 20:34:42  telethon.client.updates Cannot get difference since the
                 account is not logged in: AuthKeyUnregisteredError
Dec 02 20:57:22  WARNING op failed op=send request_id=8fef... code=not_authorized
                  error=NotAuthorized
```

`AuthKeyUnregisteredError` — ключ MTProto-сессии недействителен, то есть
сессия тестового аккаунта завершена/отозвана на стороне Telegram. Это внешний
prerequisite, а не дефект CLI: свежий коннект в 20:59–21:00 тоже возвращает
`not_authorized`.

## 4. Дефект: устаревший кэш авторизации в status/auth-status

Наблюдаемая последовательность:

| время (UTC) | вызов | результат |
|---|---|---|
| 20:57:01 | `status` | `authorized=true`, `connected=true` (из кэша) |
| 20:57:09 | `auth-status` | `authorized=true`, `duration_ms=0` (кэш `_me`) |
| 20:57:22 | `send` | `not_authorized` (реальный RPC вскрыл отзыв) |
| 20:59:52 | `status` | `authorized=false`, `connected=false`, `last_error=not_authorized` |

Причина в коде `tools/telegram_e2e/gateway.py` (candidate `74f62aa0a`):

- `_status()` отдаёт `authorized` как `self._me is not None`;
- `_telethon_state()` делает ранний `return TELE_READY` при
  `self._runner is not None and self._me is not None`, не проверяя
  `is_user_authorized()` / живость клиента.

Из-за этого после отзыва сессии gateway продолжает рапортовать
`authorized=true`, пока какой-либо реальный RPC не вызовет reconnect и не
обнаружит `not_authorized`. Тот же ложный `authorized=true` мог быть принят
за доказательство готовности до запуска этого прогона.

Замечание: это дефект наблюдаемости/состояния, а не причина блокировки.
Блокирует именно отозванная сессия.

## 5. Второй независимый `send` (проверка детерминизма)

Текст: `E2E gateway self-check 2026-12-03 subagent-ses_dc77-retry`

```
request_id = 19943605c96f43b5b869dadefaa4a25c
ok = false
error.code = "not_authorized", retryable = false
produced_at = 2026-12-02T21:01:05Z
```

Тот же отказ — проблема не транзиентная. **Message id: НЕТ.**

## 6. Read path

```
messages --search "E2E gateway self-check 2026-12-03"
  ok = false, code = "not_authorized"
```

Чтение также недоступно по той же причине. `cleanup` не вызывался: удалять
нечего (ни одно сообщение не создано), а `cleanup` — mutating-операция,
которая всё равно упала бы на авторизации.

## 7. Требуемое действие (owner-only, одно)

Повторный вход в MTProto требует телефона/кода/2FA тестового аккаунта; эти
данные не передаются через LLM/prompt/лог. Поэтому шаг выполняет владелец в
своём терминале:

1. На VPS остановить сервис:
   `systemctl stop adminbot-e2e-gateway`
2. В интерактивном TTY выполнить штатный вход:
   `python -m tools.telegram_e2e.gateway login`
   (QR/код остаются в терминале; ничего не копировать в чат).
3. Запустить сервис: `systemctl start adminbot-e2e-gateway`.
4. Агент проверяет `auth-status` → `authorized=true`, `state=authorized`,
   `user=LightNight33`, и повторяет send/read/cleanup.

## 8. Independence statement

- Все вызовы шли через `gateway_cli --mode ssh` по SSH к VPS-сервису
  `adminbot-e2e-gateway.service` (Unix-socket gateway, pid 3139447).
- **OpenCode `browse` / `browser` / `browser-use` / Playwright инструменты не
  вызывались ни на одном шаге.** Браузерный транспорт gateway тоже не
  использовался (`profile_state=fresh`, `cdp_configured=false`).
- Следовательно, доступ к gateway не зависит от какой-либо OpenCode
  browser-сессии; единственная зависимость — SSH-ключ и авторизованная
  MTProto-сессия на VPS.

## 9. Residue

Нет. Оба `send` вернули `ok=false` без message id; в каноническом чате ничего
не создано. Удалять нечего; история владельца не затрагивалась.

## 10. Итоговые идентификаторы

- Авторизованная identity (до отзыва): `LightNight33`, user_id `9190579388`.
- Канонический чат: `-1005778012842` «Тестовая».
- Message id попытки 1: **нет** (`not_authorized`).
- Message id попытки 2: **нет** (`not_authorized`).
- Deletion proof: **N/A** — сообщений не было.
