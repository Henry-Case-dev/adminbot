# Тестирование, E2E и релизная дисциплина

## Уровни проверок

| Уровень | Что доказывает | Где |
|---|---|---|
| Unit/contract | локальные контракты, схемы, миграции, чистые функции | `tests/test_*.py` |
| Integration | реальные сервисы/БД/обработчики без внешней сети | `tests/` + фикстуры `conftest.py` |
| Симуляция внешнего мира | события/провайдеры/время в изолированном контуре | тестовые стабы на границе |
| Telegram E2E | реальная доставка/кнопки/опросы/ответы | `tools/telegram_e2e/` |
| Реальный внешний API | совместимость/качество, если нельзя симулировать | точечно, по поручению |

Mock не выдаётся за live; симуляция не подменяет бизнес-логику. Для визуальных изменений
обязательны **оба** инструмента: Playwright и независимый Browser Use.

## Запуск

```bash
python -m pytest tests/ -q            # весь сьют (см. pytest.ini: testpaths=tests, timeout=60)
python -m pytest tests/test_<area>.py -q
node --check web/app.js               # JS-синтаксис
```

`pytest.ini` задаёт таймаут и маркеры подсистем; корневой `conftest.py` выставляет
`ADMINBOT_SKIP_DOTENV=1`, чтобы боевой `.env` не участвовал в тестах. Полный прогон —
по фактическому изменению и риску, не «на каждый локальный чих»; затронутые проверки
повторяются при изменении контура.

## Telegram E2E

Единственный harness — `tools/telegram_e2e/` (Telegram Web + постоянный профиль, Gateway/CLI).
Операции: `python -m tools.telegram_e2e.browser_gateway serve`,
`python -m tools.telegram_e2e.gateway_cli --mode local ...`. Канонический чат — только
«Тестовая» (`config/test_environment.py`), `assert_test_chat()` перед действием. Живые тесты
сохраняются; `cleanup` не удаляет продуктовую историю. Подробности —
`.opencode/skills/adminbot-telegram-e2e/SKILL.md`, `docs/runbook-telegram-e2e-browser-runner.md`,
`docs/runbook-telegram-e2e-gateway.md`.

## Независимое ревью

Builder не принимает собственную работу. Reviewer проверяет фактические требования, механизм
успешного теста (не только зелёный прогон), безопасность/данные, отсутствие регрессий. Green
tests сами по себе недостаточны. Находки чинятся в том же scope, затем re-review затронутых
контрактов.

## Релиз

* Кандидат фиксируется коммитом; рабочее дерево/release-line не путать с deployed ref.
* Production: VPS `192.255.209.205`, каталог `/var/www/admin_bot`, штатный
  `git pull --ff-only` + `systemctl restart admin_bot` (по действующему `deploy_commands.txt`).
* Проверка: `/healthz`/`/api/health`, фактическая версия (`APP_VERSION` в `config/settings.py`),
  схема БД, effective-state изменённых функций, smoke/live, ошибки. Наличие кода в Git ≠ доставка.
* Откат: cold revert проверенного ref/тега; soft kill-switch только если он предусмотрен и
  проверен. Сессия SSH не аннулирует delivery transaction — сверить состояние и продолжить.
* `media/` — production-артефакт: доставляется и проверяется как код.

Версия в дереве обновляется release-коммитами (`config/settings.py` и связанные метаданные);
не хардкодить номер в документации — смотреть фактический `APP_VERSION` и `/healthz`.

## Evidence

Компактно: команда, результат, commit/ref, ключевые метрики/хеши, ограничения. Крупные логи и
скриншоты — только если уникальны и нужны для проверки; дубли/устаревшие кеши не хранятся.
Не выдавать «не проверено» за доказанное; внешняя блокировка называется точным prerequisite.

См. `AGENTS.md` §5–§7, `plans/ARCHITECTURE.md` §9.
