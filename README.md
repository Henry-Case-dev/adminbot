# AdminBot

Личный Telegram-бот для чатов владельца: реакции и релеи на участников, SmartModule
(саммари, фактчек, поиск, пересказ ссылок и видео, расшифровка голоса), память с GraphRAG,
прямой диалог и Telegram Mini App для управления.

> **Версия:** фактическая — `APP_VERSION` в `config/settings.py` (и `GET /healthz` на проде).
> Номер не дублируется в README, чтобы не расходиться с кодом и release-line.

## Быстрый старт

```bash
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env             # заполнить токены/ключи; .env не коммитится
python bot.py
```

Локальный Bot API, Cobalt, POT-provider и PostgreSQL поднимаются `docker-compose.yml`
(для скачивания видео/локального Telegram API/настроек). Мини-апп доступен на `WEB_PORT`,
статический UI — `/web/`.

## Документация

| Что | Где |
|---|---|
| Постоянные правила и границы | `AGENTS.md` |
| Актуальная архитектура | `plans/ARCHITECTURE.md`, `plans/docs/architecture/` |
| Паспорт проекта/стек/DDL | `plans/project.md` |
| Переменные `.env` | `docs/environment.md` |
| Тексты ответов и медиа | `docs/content-and-media.md` |
| Telegram E2E | `.opencode/skills/adminbot-telegram-e2e/SKILL.md`, `docs/runbook-telegram-e2e-*.md` |
| Диск/retention | `docs/runbook-disk-retention.md`, `docs/deploy-disk-retention-t4506.md` |
| Требования | `plans/current_task.md`, `plans/owner_inputs/`, `plans/features/` |
| История (полный прежний README) | `plans/archive/README-full-2026-12-06.md` |

## Что умеет бот

* **Реакции и релеи** — Слава, Леха, Костик, Вася/Админ, Оля, общие медиа, mimic,
  dead page, war-alert, goodmorning. Включаются/выключаются в TMA или `.env`.
* **Summary** — сводка обсуждения: Hybrid-пайплайн (окно → L1-карта → FactPackage → L2-статья)
  с обложкой и честной деградацией до Legacy/plain.
* **Direct chat** — обращение «бот, …», reply/mention/автономный триггер: контекст, L1-план,
  инструменты, ответ в характере; многошаговые поручения и честные ограничения.
* **Память** — L1-окно, FTS-поиск, граф фактов/эмбеддинги, Сон/убеждения, Ностальгия,
  лор/досье, эпизоды. Импорт истории и retention — `manage.py`.
* **FactCheck** — проверка утверждения по источникам с вердиктом и цитатами.
* **Search/Web/YouTube/Video** — умный поиск, пересказ страниц, YouTube и видео
  (мультимодально либо по субтитрам/аудио), скачивание медиа.
* **Voice** — расшифровка голосовых и кружков.
* **Images** — генерация изображений и стили обложек Summary (квоты раздельны).
* **TMA** — настройки чатов/ролей/ключей, память, аналитика, статус, логи, справка,
  управление жизненным циклом.

Подробности и контракты — в картах подсистем; пользовательские тексты — `info_text.md`
(правится `/edit_info`, не вручную).

## Настройки и секреты

* Приоритет значений: per-chat override → горячая настройка в PostgreSQL → код-дефолт
  `config/settings.py`. Полный справочник переменных — `docs/environment.md`.
* Ключи/секреты в UI и логах — только `{configured, last4}`; полные значения не коммитятся и
  не печатаются. Локальное хранение секретов утечкой не считается (`AGENTS.md` §7.1).
* `.env` — локальный; в git только `.env.example` с плейсхолдерами.

## Деплой

Production: VPS `192.255.209.205`, каталог `/var/www/admin_bot`.
Штатный процесс — по действующему `deploy_commands.txt`:

```bash
git pull --ff-only
sudo systemctl restart admin_bot
curl -fsS https://admin-bot.duckdns.org/healthz
```

Проверяются фактическая версия/ref, `/healthz`, схема БД, настройки изменённых функций и
smoke/ошибки. Код в Git ≠ доставка. Старый VPS `198.46.175.136` декомиссирован 29.10.2026 —
не использовать. Детали и ограничения SSH — `AGENTS.md` §7.

## Тестирование

```bash
python -m pytest tests/ -q
python -m pytest tests/test_<area>.py -q
node --check web/app.js
```

`pytest.ini`: `testpaths=tests`, таймаут 60 с; `conftest.py` выставляет `ADMINBOT_SKIP_DOTENV=1`,
поэтому боевой `.env` в тестах не участвует. Полный прогон — по объёму изменения и риску;
затронутые проверки повторяются при изменении контура. Живые сценарии — через Telegram E2E
в «Тестовой» (см. skill/runbook); мок не выдаётся за live.

## Мониторинг

* `GET /healthz` (публичный статус/версия), `GET /api/health`.
* TMA → «Статус»: CPU/RAM/диск, логи из ring-buffer с маскировкой секретов, аптайм
  (`uptime_events`), health провайдеров.
* Sentry — исключения; Better Stack — стрим логов через `services/betterstack_handler.py`
  (`Authorization: Bearer`, без токена в URL); при отсутствии хоста хендлер не создаётся.
* На сервере: `journalctl -u admin_bot`; диск — `python manage.py disk audit`,
  `python manage.py disk cleanup --apply` по runbook.
* Сжатие статики — Caddy **zstd + gzip**; brotli в runtime — **WONTFIX** (только build-time
  для шрифтов), см. `plans/ARCHITECTURE.md` §11.

## Известные нюансы

* В BotFather у бота должен быть **выключен privacy mode** — иначе он не видит сообщения группы.
* Бот должен быть админом канала dead page (`DEAD_PAGE_RELAY_CHANNEL_ID`).
* Новые чаты приходят с выключенными тяжёлыми модулями (Сон/Ностальгия/Авто-лор) —
  это Opt-In, а не поломка; включает админ.
* Импортированная история и ручные правки досье иммутабельны; «забудь всё» намеренно не
  работает — только конкретика.
* Без `sqlite-vec` бот деградирует до текстового поиска (WARNING в логе, в чате незаметно).
* Мультимодальный просмотр медиа требует `MEDIA_SHARE_SECRET` и доступного
  `MEDIA_PUBLIC_BASE_URL`; иначе — честный fallback на STT/субтитры.
* Полный список исторических нюансов и деталей — в архивном README.

## Структура репозитория

См. `plans/ARCHITECTURE.md` §3 и `plans/project.md`. Коротко: `bot.py` (entrypoint),
`handlers/` (Telegram), `services/` (логика), `web/` (TMA/API), `SmartModule/` (голос),
`config/`, `tests/`, `tools/`, `docs/`, `plans/`.
