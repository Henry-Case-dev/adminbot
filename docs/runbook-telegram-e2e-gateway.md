# Telegram E2E gateway — RETIRED (historical runbook)

> **Retired.** The VPS Telethon unit is disabled/inactive with no autostart or
> timers, and the repository no longer exposes a Telethon login. The canonical
> executor is the local durable Telegram Web runner: see
> `docs/runbook-telegram-e2e-browser-runner.md`. This file is kept only as
> historical context for the old gateway. Do not run `gateway login`, do not
> probe or revive a Telethon session, and do not copy the quarantined session
> files.

Единый постоянный gateway для реальных Telegram E2E-проверок Adminbot в
каноническом чате «Тестовая» (`TEST_CHAT_ID = -1005778012842`). Это
инфраструктура инструментов, не runtime Adminbot: Telethon/Playwright живут
только в отдельном venv.

Архитектура:

```
агент (Builder/Reviewer/DevOps)
  python -m tools.telegram_e2e.gateway_cli ...
        │  один JSON-запрос
        ▼
SSH (существующий deploy-канал)
        │  python -m tools.telegram_e2e.gateway relay
        ▼
gateway (systemd, один процесс)
  ├── persistent Telethon session (MTProto, primary)
  ├── durable Playwright profile (screenshots/navigation, secondary)
  ├── один operation lock
  ├── scenario lock с TTL (checkout/moderation)
  └── canonical-chat guard
```

Один gateway-процесс владеет сессией и профилем. Второй агент не создаёт
свою сессию: он либо ждёт освобождения scenario-lock ограниченное время, либо
получает точный `busy`. Встроенная вкладка OpenCode — только top-level
fallback; субагент использует gateway.

## 1. Предварительные условия (DevOps)

- Ветка с `tools/telegram_e2e/gateway*.py` уже доставлена в production-checkout
  `/var/www/admin_bot` (штатный deploy). Gateway запускает код оттуда.
- Root SSH к VPS `192.255.209.205` (см. `deploy_commands.txt`, значения не
  печатать).
- Python 3.10+ (на VPS 3.12), `python3-venv`.
- TCP 443 к Telegram DC и `web.telegram.org` доступен (проверено).
- Свободное место: gateway хранит только session, profile и временные
  uploads/screenshots. Очистка — автоматическая (см. §8).

## 2. Пользователь и каталоги

```bash
useradd --system --home /var/lib/adminbot-e2e \
  --shell /usr/sbin/nologin adminbot-e2e || true
install -d -m 0700 -o adminbot-e2e -g adminbot-e2e /var/lib/adminbot-e2e
install -d -m 0750 -o adminbot-e2e -g adminbot-e2e /run/adminbot-e2e
install -d -m 0750 -o root -g adminbot-e2e /etc/adminbot-e2e
```

`/var/lib/adminbot-e2e` — durable данные (session, browser-profile, uploads,
screenshots). Никогда не размещать их в checkout/worktree/temp.

## 3. Изолированный venv

```bash
python3 -m venv /opt/adminbot-e2e/venv
/opt/adminbot-e2e/venv/bin/pip install --upgrade pip
/opt/adminbot-e2e/venv/bin/pip install \
  -r /var/www/admin_bot/tools/telegram_e2e/requirements.txt

# Только если нужны UI screenshots/navigation (as root; installs OS deps):
/opt/adminbot-e2e/venv/bin/python -m playwright install --with-deps chromium
```

Ничего из этого не устанавливается в runtime venv Adminbot.

## 4. Environment-файл (без секретов в git/логах)

```bash
install -m 0640 -o root -g adminbot-e2e /dev/null \
  /etc/adminbot-e2e/gateway.env
```

Заполнить по шаблону
`/var/www/admin_bot/tools/telegram_e2e/deploy/gateway.env.example`.
`TELEGRAM_API_ID`/`TELEGRAM_API_HASH` скопировать из существующего
`/var/www/admin_bot/.env` **не печатая значения**:

```bash
grep -E '^TELEGRAM_API_(ID|HASH)=' /var/www/admin_bot/.env \
  >> /etc/adminbot-e2e/gateway.env
chown root:adminbot-e2e /etc/adminbot-e2e/gateway.env
chmod 0640 /etc/adminbot-e2e/gateway.env
```

Проверить только имена переменных, не значения. `TELEGRAM_API_HASH` не должен
попадать в shell history, journal, отчёты или evidence.

## 5. systemd unit

```bash
install -m 0644 \
  /var/www/admin_bot/tools/telegram_e2e/deploy/adminbot-e2e-gateway.service \
  /etc/systemd/system/adminbot-e2e-gateway.service
systemctl daemon-reload
systemctl enable adminbot-e2e-gateway
```

До первого запуска выполнить однократную авторизацию (§6).

## 6. Login is retired (owner action moved)

Do **not** run any old `gateway login`, QR, phone, 2FA or relogin helper: that
path has been removed and the protocol `login` op returns
`transport_retired`.

The owner signs in once through the local Telegram Web runner instead:

```powershell
python -m tools.telegram_e2e.browser_gateway serve
# owner signs in manually in the visible Chromium window
python -m tools.telegram_e2e.browser_gateway check
```

Exact procedure: `docs/runbook-telegram-e2e-browser-runner.md`. Never paste a
QR token or login code into an agent, prompt, log or artifact. The quarantined
VPS session files stay untouched as historical evidence.

## 7. Проверка после установки

На VPS:

```bash
systemctl status adminbot-e2e-gateway --no-pager
journalctl -u adminbot-e2e-gateway -n 50 --no-pager
ls -l /run/adminbot-e2e/gateway.sock    # srw-rw---- adminbot-e2e
```

Локально (агентский shell, Paramiko уже установлен; секреты не нужны):

```bash
python -m tools.telegram_e2e.gateway_cli status
python -m tools.telegram_e2e.gateway_cli auth-status
python -m tools.telegram_e2e.gateway_cli diagnose
```

Ожидаемо для текущего канонического runner: `auth-status` сообщает
`transport=browser`, `telethon=retired`; `diagnose` рекомендует
`browser_runner`. Пути профиля и API hash не выводятся.

Клиент берёт SSH-параметры из env (`ADMINBOT_E2E_SSH_HOST/PORT/USER/PASSWORD/
KEY`) или из `deploy_commands.txt`; значения не печатаются. Удалённые пути
переопределяются `ADMINBOT_E2E_REMOTE_PYTHON` (default
`/opt/adminbot-e2e/venv/bin/python`), `ADMINBOT_E2E_REMOTE_DIR`
(`/var/www/admin_bot`), `ADMINBOT_E2E_REMOTE_UPLOADS`
(`/var/lib/adminbot-e2e/uploads`).

## 8. Использование и конкурентность

Основные операции (структурированный JSON, не LLM-текст):

```bash
gateway_cli status | auth-status | diagnose
gateway_cli send --text "..." | --photo file.png --caption "..." | --album a.jpg b.jpg
gateway_cli reply --message-id 123 --text "..."
gateway_cli click --message-id 456 --text "Подтвердить"
gateway_cli vote --message-id 789 --option 0 --option 2
gateway_cli messages --limit 20 [--ids 1 2] [--search "..."]
gateway_cli wait --query "готово" --seconds 120 --since-id 700
gateway_cli delivery --message-id 700
gateway_cli member --user-id 42
gateway_cli screenshot --label after-moderation
gateway_cli scenario --file scenario.json
gateway_cli cleanup --last 5 | --message-id 1 2   # default refuses product messages
# gateway_cli cleanup ... --full-wipe             # separate owner instruction only
gateway_cli artifacts-cleanup --older-than-hours 72
```

`cleanup` по умолчанию сохраняет естественные запросы тестового аккаунта,
ответы бота, фотографии, вложения, голосования и результаты исполнения:
успешный прогон не удаляет сообщения и владелец видит полную
последовательность. Полная очистка истории «Тестовой» — только по отдельному
поручению владельца и только с явным `--full-wipe`. Служебные артефакты
(uploads/screenshots/логи) удаляет отдельная `artifacts-cleanup`;
автоматическая очистка окон магазина — другая продуктовая операция и для
истории тестов не используется.

Exclusive scenario (checkout/moderation, несколько CLI-вызовов):

```bash
gateway_cli lock acquire --owner reviewer --ttl 180
# token из ответа передаётся в последующие mutating-вызовы:
gateway_cli --scenario-token <token> send --text "..."
gateway_cli lock release --token <token>
```

Пока lock держится, mutating-операции другого владельца получают `busy` с
точным holder/TTL; read-only (`status`, `messages`, `delivery`, `member`)
разрешены. Lock исчезает при TTL, release, crash или restart. Второй агент
может ограниченно ждать через `--wait-lock N`.

`delivery` читает Adminbot SQLite read-only (`settings.DB_PATH` или
`ADMINBOT_E2E_DB_PATH`). Сервисный пользователь `adminbot-e2e` должен иметь
read-доступ к файлу БД; не копировать БД в gateway-каталог. При отсутствии
доступа операция честно вернёт `adminbot_error`.

Uploads: CLI копирует файл по SFTP в
`/var/lib/adminbot-e2e/uploads`, передаёт владение сервисному пользователю и
отправляет только путь внутри этой директории. Gateway отклоняет любой путь
вне uploads. Успешно отправленный staged-файл удаляется.

## 9. Ошибки и коды выхода

`network_unavailable`, `not_authorized`, `session_revoked`,
`embedded_tab_unavailable`, `ui_automation_error`, `adminbot_error`,
`bad_request`, `safety_error`, `busy`, `timeout`, `rate_limited`,
`internal_error`.

Exit: `0` ok, `2` bad_request/safety, `3` not_authorized, `4`
session_revoked, `5` network_unavailable, `6` busy, `7` ui/embedded,
`8` adminbot, `9` timeout/rate_limited, `1` internal.

Перед автоматическим повтором mutating-операции после сетевой ошибки gateway
проверяет фактическое состояние (последние сообщения) и не отправляет дубль.
`click`/`vote`/`scenario`/`cleanup` не повторяются автоматически:
ответ помечает `may_have_succeeded=true`, вызывающий обязан проверить
`messages`/`delivery` перед повтором.

## 10. Обновление, откат, очистка

Обновление кода:

```bash
cd /var/www/admin_bot
git pull --ff-only
systemctl restart adminbot-e2e-gateway
```

Session и browser-profile сохраняются. Откат: остановить сервис, вернуть
предыдущий commit в `/var/www/admin_bot`, запустить снова; при необходимости
`systemctl disable --now adminbot-e2e-gateway`. Не удалять
`/var/lib/adminbot-e2e/lightnight.session` и `browser-profile`, если не
требуется новая авторизация владельца.

Очистка: gateway при старте удаляет uploads/screenshots старше 72 часов;
`artifacts-cleanup` делает то же по запросу. Это служебные файлы, не сообщения:
продуктовые тесты в «Тестовой» сохраняются. Session, profile и пользовательские
данные не затрагиваются.

## 11. Безопасность и остаточные риски

- Gateway слушает только Unix socket `/run/adminbot-e2e/gateway.sock`
  (0660) или loopback TCP; публичного bind нет.
- Данные `0700`, env `0640 root:adminbot-e2e`, umask `0077`.
- Любая операция адресуется только каноническому чату; `chat_id`, raw peer id,
  username, invite link отклоняются до Telethon.
- Нет канала исполнения кода: только whitelisted op + валидируемые args.
- SSH-клиент по умолчанию использует `AutoAddPolicy`, если не задан
  `ADMINBOT_E2E_SSH_KNOWN_HOSTS`. Для строгой проверки хоста задать known_hosts
  и отключить auto-add (будущее ужесточение).
- Upload handoff требует, чтобы deploy-SSH пользователь был root или владельцем
  `/var/lib/adminbot-e2e/uploads`; иначе отправка медиа вернёт понятную ошибку.
- Реальный live E2E считается доказанным только после фактического прогона
  Reviewer через gateway (реальные message id/JSON); unit-тесты с фейками —
  отдельный класс доказательств.
