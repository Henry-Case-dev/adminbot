# fix/e2e-test-preservation-01 — сохранить живые тесты в «Тестовой»

**Дата:** 2026-12-05
**Ветка:** `fix/e2e-test-preservation-01`
**Кандидат:** база `master` `34dcc1cbb` (см. «База» ниже)
**Источник:** `plans/owner_inputs/2026-12-05-paid-moderation-and-test-preservation.md` §1
**Статус:** реализовано и покрыто локальными тестами; live-очистка не запускалась, deploy не выполнялся.

## База

Задание указывало базу `8f90f4eea` (release-2-58-312), но в этой линии
**отсутствует `tools/telegram_e2e/` вообще** (`git cat-file -e
8f90f4eea:tools/telegram_e2e/gateway.py` → path not in commit). Весь механизм
удаления живёт только в линии `master`. Поэтому ветка переставлена на
актуальный `master` `34dcc1cbb`; иначе правка была бы невозможна. Это
единственное изменение базы, код release-линии не затрагивался.

## Где реально удалялись запросы

Цепочка, приводившая к массовому удалению после успешного прогона:

1. **CLI → gateway**
   - `tools/telegram_e2e/gateway_cli.py:194` — subcommand `cleanup`
     (`--message-id` / `--last`), `:332` собирает операцию `CLEANUP`.
   - `tools/telegram_e2e/gateway.py:1225` `_dispatch_cleanup` — legacy-путь
     gateway: `runner.delete_own_messages(args["ids"])` /
     `runner.delete_last_own(args["last"])`.
   - `tools/telegram_e2e/browser_gateway.py:1063` `_cleanup` — рабочий
     browser-путь: `own_message_ids()` затем
     `runner.delete_own_messages(ids)`.
   - `tools/telegram_e2e/__main__.py:154`, `:337` — прямой CLI без gateway,
     тот же `delete_own_messages` / `delete_last_own`.
2. **Валидация операции**
   - `tools/telegram_e2e/protocol.py:390` `_validate_cleanup` — принимала
     `ids`/`last` и не имела понятия «продуктовые сообщения».
3. **Фактическое удаление**
   - `tools/telegram_e2e/browser.py:1317` `BrowserRunner.delete_own_messages`
     → `self.page.delete_messages(to_delete)` (`:1365`) — удаление пузырей
     тестового аккаунта в Telegram Web.
   - `tools/telegram_e2e/runner.py:624` `TelegramRunner.delete_own_messages`
     → `self.client.delete_messages(...)` (`:660`).
4. **Сценарии**
   - `tools/telegram_e2e/runner.py:851` — `delete_own_messages` входил в
     `ACTIONS`, поэтому обычный `scenario` мог удалять сообщения.
5. **Инструкции агентам**
   - `.opencode/skills/adminbot-telegram-e2e/SKILL.md:48/413/541` и
     `docs/runbook-telegram-e2e-browser-runner.md:232/251`,
     `docs/runbook-telegram-e2e-gateway.md:174` показывали `cleanup --last`
     как обычный шаг после теста.
   - В `AGENTS.md:75` старая формулировка разрешала cleanup «собственных
     тестовых артефактов» без различия продуктового сообщения и служебного
     файла.

Именно `cleanup`/`delete_own_messages` удалял запросы тестового аккаунта,
оставляя ответы бота с `Deleted message`; успешное завершение теста было
единственным триггером.

## Что изменено

- **Default deny.** `BrowserRunner.delete_own_messages` и
  `TelegramRunner.delete_own_messages` получили `full_wipe=False` по
  умолчанию. Если в загруженном окне есть собственные сообщения, обычный
  вызов поднимает типизированный `CleanupRefused(SafetyError)` и **не
  вызывает** `delete_messages`. Это же действует для `delete_last_own`.
  Чужие сообщения по-прежнему отклоняются всегда, в том числе при
  `full_wipe=True`.
- **Явный full-wipe.** Добавлен отдельный флаг `--full-wipe` в обоих CLI
  (`gateway_cli`, `__main__`) и поле `full_wipe: bool` в протоколе
  (`cleanup`). Только он разрешает удаление продуктовых сообщений; это
  отдельная операция по отдельному поручению владельца, не автоматический
  teardown.
- **Сценарии больше не удаляют.** `delete_own_messages` убран из
  `runner.ACTIONS` и добавлен в `SCENARIO_FORBIDDEN_ACTIONS`
  (`browser_guards.py`); scenario с таким шагом получает `ForbiddenAction`
  до авторизации/сети. Обходного teardown-пути нет.
- **Служебные артефакты отдельно.** `artifacts-cleanup`
  (`uploads/screenshots/логи`, старше N часов) не менялся и остаётся
  отдельной операцией. Автоматическая очистка окон магазина
  (`services/shop_panel_store.py`, `handlers/shop_panel.py`) не тронута и не
  используется для истории тестов.
- **Постоянное правило — один раз.** `AGENTS.md` §6: живые запросы, ответы,
  фото, вложения, голосования и результаты сохраняются; успех не удаляет;
  `cleanup` по умолчанию отказывает; служебные файлы — `artifacts-cleanup`;
  окна магазина — отдельная операция; полная очистка — только по отдельному
  поручению владельца через `--full-wipe`.
- **Skill/runbook** обновлены только в операционных местах (примеры CLI,
  описание cleanup, список scenario-действий); правило не дублируется по
  разным документам.

## Как теперь безопасно по умолчанию

- Обычный `cleanup --last N` / `cleanup --message-id ...` возвращает
  `safety_error`/`CleanupRefused` и ничего не удаляет.
- Обычный `scenario` не может удалять сообщения.
- `--full-wipe` требует явного намерения и отдельного поручения владельца;
  без него история читается целиком.
- `artifacts-cleanup` продолжает убирать только служебные файлы.

## Тесты

Окружение: `C:\Code\Python\adminbot\.venv\Scripts\python.exe`, изолированный
worktree, live Telegram не использовался.

```
python -m pytest tests/test_telegram_e2e_cleanup_policy.py \
  tests/test_telegram_e2e_runner.py tests/test_telegram_e2e_browser.py \
  tests/test_telegram_e2e_browser_gateway.py tests/test_telegram_e2e_gateway.py \
  -q --timeout=180
→ 302 passed, 2 skipped in 23.40s
```

Новый `tests/test_telegram_e2e_cleanup_policy.py` проверяет:

- `cleanup` без флага нормализуется в `full_wipe=False`;
- `full_wipe` должен быть boolean, неизвестный `mode` отклоняется;
- оба CLI по умолчанию не ставят full-wipe, флаг ставит его явно;
- сценарий с `delete_own_messages` отклоняется guard'ом и не
  зарегистрирован в `ACTIONS`;
- `artifacts_cleanup` остаётся другой операцией и не принимает `full_wipe`.

Дополнительно в существующих наборах:

- `BrowserRunner`: default `CleanupRefused` без вызова DOM-delete; full-wipe
  удаляет; foreign-сообщение отклоняется и при full-wipe;
- `TelegramRunner`: default `CleanupRefused` без `client.delete_messages`;
  full-wipe удаляет; foreign отклоняется;
- gateway: `full_wipe` прокидывается в runner (`False` по умолчанию, `True`
  при флаге), `cleanup`/`artifacts_cleanup` остаются разными операциями.

Проверки:

```
python -m py_compile <изменённые .py>          → rc=0
git diff --check                               → rc=0
```

## Ограничения и остаточный риск

- `--full-wipe` — операционное подтверждение (явный флаг + поручение
  владельца), а не криптографический токен; локальный IPC-gateway технически
  может передать `full_wipe=true`, если вызывающий уже имеет доступ к
  gateway. Это ожидаемо: gateway и его lock — доверенная локальная граница.
- Старые внешние скрипты/привычки, которые вызывали `cleanup --last` после
  успеха, теперь получат `safety_error`; это намеренная остановка, а не
  регрессия. При необходимости удаления — только отдельное поручение
  владельца и `--full-wipe`.
- Live-очистка и любые действия в реальной «Тестовой» **не выполнялись**.
- Deploy не выполнялся.

## Файлы

- `tools/telegram_e2e/errors.py` — `CleanupRefused`.
- `tools/telegram_e2e/browser.py`, `tools/telegram_e2e/runner.py` —
  default-deny + `full_wipe`.
- `tools/telegram_e2e/browser_gateway.py`, `tools/telegram_e2e/gateway.py` —
  проброс `full_wipe`.
- `tools/telegram_e2e/protocol.py`, `tools/telegram_e2e/gateway_cli.py`,
  `tools/telegram_e2e/__main__.py` — флаг/валидация.
- `tools/telegram_e2e/browser_guards.py` — scenario guard.
- `AGENTS.md`, `.opencode/skills/adminbot-telegram-e2e/SKILL.md`,
  `docs/runbook-telegram-e2e-browser-runner.md`,
  `docs/runbook-telegram-e2e-gateway.md` — правило и операционные команды.
- `tests/test_telegram_e2e_cleanup_policy.py` + обновлённые
  `tests/test_telegram_e2e_browser.py`,
  `tests/test_telegram_e2e_runner.py`,
  `tests/test_telegram_e2e_browser_gateway.py`.
- `plans/owner_inputs/2026-12-05-paid-moderation-and-test-preservation.md` —
  сохранён исходный документ владельца.
