# Доставка 2.58.307 — production

**Дата:** 2026-12-03/04 (UTC), окно деплоя 21:26:14–21:26:16 UTC.
**Кандидат:** `8fcc95279c769c00c178419557255c1d13d8dc97` (product freeze; docs-tip `0290fe3fe` не выкатывался).
**Ревью:** `plans/reports/release-2.58.307-review.md` — r2 APPROVED_FOR_RELEASE_PREPARATION (REL-307-F1 закрыт); сборка `plans/reports/release-2.58.307-assembly.md`.
**База / откат:** `599fe77eb9c143becf054a7c2f96d616fc8a3ae7` (2.58.306, был развёрнут).
**Вердикт:** **DELIVERED, остаточных блокеров нет.** Откат не требовался.

## 1. Предусловие: drain shop-worker (default-deny review §6)

Проверка непосредственно перед рестартом (read-only, тот же сеанс, что и checkout):

```
DRAIN_OPEN_WITHOUT_EXECREF=0 []
DRAIN_EXECUTING=0 BEHAVIOR=0 []
DRAIN_SHOP_JOBS=0 []
DRAIN_TOTALS paid=0 authorized_unpaid=0 executing=0
DRAIN_RC=0
```

Оплаченных/авторизованных заказов без `execution_ref` нет, `EXECUTING`-заказов нет,
заданий shop-воркера в `queued/running` нет; drain завершён без ожидания (нечего
завершать/отменять). Заказов всего 25: `delivered` 18, `cancelled` 7.
Отдельно отменённая ранее модерация не в счёте — она в `cancelled`.

## 2. Кандидат и checkout

- `release-2-58-307` отсутствовала на origin — не-force push ровно docs-tip
  `0290fe3fe` (freeze `8fcc95279` — его предок): `* [new branch] 0290fe3fe -> release-2-58-307`;
  `git ls-remote origin refs/heads/release-2-58-307` = `0290fe3fe`.
- На сервере: `git fetch --prune origin` → `FREEZE_OBJECT_PRESENT`, `ANCESTRY_OK`
  (`599fe77eb` предок `8fcc95279`), `REMOTE_CONTAINS_FREEZE` → `git checkout -B release/2.58.307 8fcc95279`.
- `git rev-parse HEAD` после checkout = `8fcc95279c769c00c178419557255c1d13d8dc97`;
  tracked-dirty 0; `APP_VERSION = "2.58.307"`.
- До деплоя фактическая identity (прочитанный `.deploy/release.json`): `deployed_sha=599fe77eb`,
  `version=2.58.306`, `effect=deploy`, `previous_sha=f892c0358`.

## 3. Манифест и рестарт

- `.deploy/release.json` записан **до** рестарта (`tools/release_manifest.py`, rc=0):
  ```json
  {"deployed_at":"2026-12-03T21:26:14.301983Z","deployed_sha":"8fcc95279c769c00c178419557255c1d13d8dc97",
   "dirty_tracked":false,"effect":"deploy","previous_sha":"599fe77eb9c143becf054a7c2f96d616fc8a3ae7",
   "previous_version":"2.58.306","release_branch":"release/2.58.307","schema":1,"version":"2.58.307"}
  ```
- Один `systemctl restart admin_bot`, rc=0 (21:26:14Z). Юнит: `active/running`,
  `MainPID=3575761`, `NRestarts=0`, `ExecMainStatus=0`, старт процесса **21:26:16Z**.

## 4. Идентичность, runtime, health

- `deploy_identity.collect_identity(process_started_at=21:26:16Z)` →
  `code=verified_deployed`, `deployed_sha == checkout_sha == 8fcc95279`, `dirty=false`,
  `manifest_stale=false`, `version_provenance={runtime 2.58.307, manifest 2.58.307, consistent=true}`,
  `conflict=[]`.
- Локально `127.0.0.1:8000/healthz` — 3 запроса подряд: `HTTP 200 {"status":"ok","version":"2.58.307"}`.
- Публично `https://admin-bot.duckdns.org/healthz` → `HTTP 200 {"status":"ok","version":"2.58.307"}`.
- `git rev-parse HEAD` в финальной проверке — `8fcc95279…` (не менялся).

## 5. Схема, настройки, pins

- `PRAGMA user_version=59`; 161 таблица, 277 индексов; `schema_migrations` 48 / max 59;
  миграций v60+ нет, pending нет; DDL не менялся (схема та же, restore БД не нужен).
- Константы релиза: `ACTION_GRANTS_SCHEMA_VERSION=52`, `_SCHEMA_VERSION_MANAGED_DIRECTIVES=54`,
  `_SCHEMA_VERSION_SHOP_CLAIMS=59`.
- `bot_settings`: 566 записей, md5 `742d0464d39f23982afa401281ffefcc`, `max(updated_at)=2026-12-02 03:24:31.211731Z`
  — идентично pre-deploy (сверялось дважды, до и после).
- `.env`: size 8248, mtime 1796190109, sha256[:16] `35d55427e1fc6651` — без изменений; overrides не сбрасывались.
- Pins/печати на живом кандидате: `factory_set_fingerprint()=e7526810f638`; `seal_integrity()={}`;
  `shop.task_plan=('shop-task-plan-05','02654a5d4149')`,
  `shop.moderation.intent=('shop-moderation-intent-02','183dbd4b7540')`,
  `shop.moderation.edit_intent=('shop-moderation-edit-intent-01','a6e3755a7738')`.

## 6. Данные в окне деплоя

Post-deploy (до live-check) счётчики совпали с pre-deploy:
`action_directives 18`, `action_grants 25`, `shop_orders 25`, `shop_votes 5`, `shop_ledger 0`;
последняя директива/заказ не обновлялись. Новых строк за окно деплоя нет.

## 7. Журнал

- Первое окно (с 21:26:16Z до первой проверки): 230 строк, **0** ERROR/CRITICAL/Traceback/INCIDENT/HTTP 500.
- Позже в окне до 21:54Z: 2111 строк, 2 ERROR — `anticliche_worker` `sources_unavailable`/`fetch_error`
  (внешний источник Wikipedia недоступен), не связаны с релизом; 0 CRITICAL/INCIDENT/HTTP 500.
- `shop-vote lifecycle tick failed` — 3 предупреждения 21:44:52–21:45:12, класс **предсуществующий**:
  первые такие же записи в журнале — 18:23:31 (2.58.305), 18:44:57 и 19:02:18 (2.58.306),
  т.е. до этого релиза; после 21:45:12 не повторялись. Код-путь:
  `shop_vote_lifecycle.tick → recover_stale → shop_votes.expire_sessions → atomic (BEGIN IMMEDIATE)`.
  На релиз не списывается, но это реальный существующий дефект очистки сессий — на follow-up.

## 8. Диск

- `/`: 99G, used 58G, free 36G (62%).
- `python manage.py disk audit`: total 20.9 GiB (db_backup 1×7.4 GiB, deploy_backup 2×13.5 GiB,
  facts_export 9.4 MiB, jsonl 31.8 KiB, other 201 KiB), immutable 0, forecast 35.4 GiB/30d.
- `python manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0 (0.0 B) skipped=0 errors=0`
  (deploy-пул keep=2 соблюдён).

## 9. Контролируемая живая проверка editable pre-confirmation

Транспорт: канонический durable Telegram Web runner (`tools.telegram_e2e.browser_gateway serve`,
`ADMINBOT_E2E_BROWSER_MODE=attach`, CDP `http://127.0.0.1:9222`), чат «Тестовая»
(`-1005778012842`, заголовок сверен, identity `@LightNight35` verified). Scenario-lock взят
на время сценария (истёк сам), в конце runner остановлен.

### 9.1 Что отрендерилось и сработало (сырые message id)

| Шаг | Результат | id |
|---|---|---|
| `/shop` → панель | рендер панели, кнопки товаров | 297 |
| «Модерация» → карточка товара (Бесплатно, 1 час) | карточка | 297 |
| «Получить бесплатно» → запрос описания | «Назовите участника…» | 298 |
| «Отмена» | «Оформление отменено. Звёзды не списаны.» | 298 |
| `/shop` → «Решение конфы» → «Получить бесплатно» | запрос описания | 302 |
| описание «Пусть бот станет пиратом…» | **preview-карточка** с кнопками «Получить бесплатно / Изменить предложение / Изменить срок / ← Назад / Отмена» | 302 |
| **«Изменить срок»** | «Выберите новый срок: 1 день — Бесплатно» (сервер пересчитал preview) | 302 |
| выбор «1 день — Бесплатно» | карточка возвращена с confirm-строкой | 302 |
| **«Изменить предложение»** | «Опишите новое предложение одним сообщением.» | 302 |
| естественная правка «Сделай его пиратом, который зовёт меня капитаном» | новое «Личность: …» на той же карточке (новый fingerprint), цена/срок пересчитаны | 302 |
| второй preview того же товара (для проверки устаревшей карточки) | preview | 309 |
| **confirm свежей карточки** | «Бесплатный запуск подтверждён. Публикую голосование.»; опубликованы нативный опрос и неизменяемый текст предложения | 302 → poll **311**, proposal **312** |
| **опубликованное предложение: правка** | на карточке после публикации кнопок правки нет вообще (остались «Проверить статус / Мои покупки / Закрыть») — поверхность правки закрыта | 302 |
| **confirm устаревшей карточки** (309 отрендерена до появления активного голосования) | сервер отклонил: «В этом чате уже идёт другое коллективное голосование.»; заказ/счёт не создан | 309 |
| «Отменить предложение» | голосование и текст предложения удалены, заказ `cancelled`, ledger 0 | 312/311 |

Дополнительно сняты скриншоты состояния (вне репозитория):
`C:\Users\main\AppData\Local\AdminbotE2E\tmp\screenshots\20261203T214144Z-after-cancel-click.png`,
`…20261203T214203Z-state2.png`, `…20261203T214240Z-after-escape.png`, `…20261203T214929Z-before-cleanup.png`.

### 9.2 Что живой проверкой НЕ подтверждено (честно)

1. **Кнопки полей `target`/`action` (карточка модерации) не отрендерены.** В «Тестовой»
   активные участники — сам тестовый аккаунт (`LightBaller`) и владелец (`TROY KAWASAKI`,
   creator); оба защищены (`target_protected`/`target_self`). Остальные участники
   (`LightWorker`, `LightNight`) в ростер адресата не попадают: бот ответил
   «LightWorker нет в списке участников — уточните, кого именно заглушить?» (id 319).
   Указать цель можно только ответом на сообщение участника, а свежих сообщений от них нет.
   Это ограничение состава/активности канонического чата, а не дефект релиза: путь
   `target/action` покрыт тестами, но **не подтверждён живым рендером**.
2. **Литеральная ветка `preview_changed` по fingerprint не воспроизведена последовательным UI.**
   Любая материальная правка (срок/предложение) перерисовывает ту же карточку и меняет
   fingerprint вместе с кнопкой; устаревшая карточка остаётся только при внешнем изменении
   (конфликт/цена) или callback-replay, которых harness не умеет (один аккаунт, без
   произвольного callback data). Живой отказ устаревшей карточки получен по материальному
   изменению (активное голосование) — сервер отклонил confirm, заказ не создан (см. 9.1).
   Ветка `preview_changed` подтверждена тестами, не живым прогоном.
3. Legacy-путь `/shop buy голосование …` (карточка 314, fingerprint на confirm) отрендерился,
   но его «Изменить действие» (315) не породил новую карточку: свободный текст ответа (316)
   обработан обычным чат-движком (ответ 321), нового preview нет. Это поведение скрытого
   совместимого пути; для проверки устаревшей карточки он не пригодился. Сессия 314 отменена.

## 10. Артефакты живой проверки в данных

После live-check (отдельно от окна деплоя): `shop_orders 25→26` (бесплатный `personality_vote`,
`cancelled`), `action_grants 25→26`, `shop_votes 5→6` (`cancelled`, `buyer_cancelled`),
`action_directives 18` (без изменений), `shop_ledger 0` (0 XTR — реальные Stars не списывались).
Активных голосований/заказов/директив не осталось. Свои тестовые сообщения удалены:
296, 299, 300, 303, 304, 305, 307, 310, 313, 316, 317, 320 (`cleanup` подтвердил удаление
316/317/320; предыдущая пачка проверена повторным чтением — остались только они).
Карточки бота в тестовом чате закрыты/отменены.

## 11. Откат

Не выполнялся: все обязательные проверки прошли. Готовность подтверждена:
`599fe77eb` присутствует в checkout (предок HEAD, `ANCESTRY_OK`), откат кодовый
(`git checkout 599fe77eb` → `tools/release_manifest.py --effect rollback` → сверка
`deployed_sha=599fe77eb`/`2.58.306`/`rollback` → один рестарт), схема та же (v59),
миграций и restore БД не требуется; данных, созданных 2.58.307, в проде нет
(живые артефакты удалены/отменены).

## 12. Отклонения и ограничения

1. Ветки `release-2-58-307` не было на origin — не-force push docs-tip `0290fe3fe`;
   развёрнут ровно freeze `8fcc95279`, docs-tip не выкатывался.
2. Первый запуск runner был ограничен таймаутом процесса и завершился mid-flow; после
   этого runner перезапущен detached, сценарий продолжен без потери шагов. На данные/деплой
   не повлияло.
3. Открытый alert Telegram Web и панель Group Info блокировали клики; alert снят Escape
   (UI-восстановление, не Telegram-операция), панель закрыта — после этого клики работают.
4. `shop-vote lifecycle tick failed` — предсуществующий intermittent warning (первое
   появление 18:23:31 на 2.58.305), не регрессия релиза; рекомендован follow-up по
   `expire_sessions`/`atomic`.
5. Реальные Stars не использовались; все проверки — на бесплатных тарифах тестового чата.
