# SHOP-JOURNEYS-255A-PREVIEW-01 — preview re-run на точном кандидате 255a8d14

Кандидат: `255a8d143cc13b577590b9c6b2e68048c35c23a0`, tree
`9cbfeee4714e0618afab65b8c645c86826d53c1a`, `APP_VERSION = 2.58.346`.
Копия кода кандидата работала на авторизованном VPS в
`/tmp/shop-journeys-255a/candidate`; `/var/www/admin_bot` не изменялся,
сервис не перезапускался. Доказательства идентичности — `identity.txt`,
`identity.json`, `raw/j1_preview/report.json`.

## Что проверено

Повторён только J1 preview (и три preview-поверхности), полный J1–J5 на
60235 не дублировался. Реальные продуктовые сервисы: `Dispatcher`,
`DirectChatService`/L1, panel/intake, `ShopPaymentService` (не вызывался),
`services/shop_panel.preview_view`, task-plan compiler. Модель — реальная
продуктовая: `nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored`
(ключ не печатался; конфигурация прочитана read-only через продуктовый
`ConfigCache` → PostgreSQL `bot_settings`, `.env` LLM-ключи не использовались).
Виртуальны только Telegram-транспорт/чат и XTR-экономика
(`tests.support.virtual_telegram_sim`); реальные Telegram и Stars не
использовались.

### 1. Живой J1 preview с реальной L1 — PASS

Естественный путь: покупатель открыл `/shop` → «Поручение» → «Начать», затем
отправил **одно обычное сообщение без reply и без упоминания**:

> Бот, дай поручение: через две минуты напомни «Проверь заявки», повторяй
> каждые две минуты до шестой минуты включительно — всего три раза.

Реальная L1 вернула `relation=continue`, `request_kind=managed_service`,
`service_id=task`; реальный plan compiler заморозил 3 запуска
(`raw/j1_preview/model_calls.json`). Панель показала preview
(`raw/j1_preview/report.json`, `paid_preview`).

Проверки (28/28, `raw/j1_preview/report.json:checks`):

- «Оплата звёздами Telegram», «Звёзды спишутся при оплате счёта»,
  `/paysupport` — присутствуют;
- «При ошибке или отмене» и «не списываются» — отсутствуют;
- «Стоимость: 50 ⭐», «Масштаб: ≈ 3 запуска», реальный последний запуск —
  присутствуют;
- заказ/счёт до подтверждения не создаются.

### 2. Free и deadline preview на этом же кандидате — PASS

Обе карточки построены реальной функцией
`services.shop_panel.preview_view` кандидата (та же, что вызывает живая
панель), с тем же замороженным планом.

- Free (цена 0): «Стоимость: Бесплатно», нет «оплат», «звёзд», «списыва»,
  `/paysupport`, «возврат».
- Deadline (until-only, без `max_runs`): «Срок: каждые 2 минуты, до …»,
  последний запуск «около …», число запусков только «≈ 3 запуска» с
  оговоркой «точное число зависит от момента запуска»; точного обещания
  «3 раза» в сроке нет.

### 3. Рендер 320/1280 — PASS

`render_previews.py` (Playwright/Chromium, рендерер кандидата
`tools/virtual_sim_viewer`): paid/free/deadline, 3 × 2 viewport.
`rendered.json`: `scrollWidth == viewport` (320/1280), `overflow=[]`,
внутренних id/enum/JSON в видимом тексте нет. Скриншоты —
`screenshots/`. В контейнере нет emoji-шрифта, поэтому ⭐/пиктограммы в PNG
показаны квадратами; фактический текст с символами зафиксирован в
`rendered.json`, HTML и `raw/j1_preview/report.json`. Это ограничение
рендера, не продукта.

## Почему J2–J4 на 60235 остаются действительными

`git diff 60235b4a 255a8d14` по используемому J1–J5 набору меняет **только**
`services/shop_panel.py`; в нём изменён ровно блок копии `preview_view` для
платного поручения/fallback (17 строк). `task_failure_notice_text`,
`status_text` и остальные функции не изменены. Все остальные файлы
побайтно совпадают с 60235 (25/25, проверено in-process на VPS):

```
30e7c092230f21cf3c8de6e2ce3c25e6d98628e60266ed51601932e62b772e7b  config/settings.py
f0acd86b50bafa30bc3572a6b4c238b094b1f5f6f87646d088b77b43473986fc  handlers/direct_chat.py
0f541a47b666ce86775ebc0fc0f58e0edd3662fa416b7aadd2c0b24a733149c0  handlers/shop.py
e5d851295e161b4b27b87b5d66ecd783f00e6a9a05e96072697287f3cecafe41  handlers/shop_panel.py
bd1b69b87e515d25f465cb52c4c19630b3cf68841f4fbfef9f0295193749b173  handlers/shop_service_cancel.py
2240998a4b8c2e32c848a754e10c9fc9ef2cc1c34a01329568c5ce792ad0bd81  services/direct_chat_service.py
60c19d56d6ce193b97f77a68f8e372ac009231d12dd7e3b8aba79ac4edf97e71  services/direct_l1.py
ab57d87a84b8f515c1ceeb528d897275c043cb93fd29ccb1a619767dde80e1a4  services/free_tasks.py
bda0184d1aca6c944c887ae4e4fa9f6dbd46e06754d873ecbe00bd2e25de7e1f  services/managed_directives.py
15c68872216903dc47b1e624a75985bc45b0597492a9559366abce5e70351db7  services/shop_catalog.py
b4c4fd99f51c13f24eedda40fd51f08a7deed1c62aa4f2ec83096f7b26a246be  services/shop_execution.py
5434401f8b03388466f022b37e80ca534de3e7ec3c7de50747c99c1fbd87a6c4  services/shop_moderation_intake.py
da6b46151f1b4d74c8bd08cf23756427a5e3b4b4bb4ea872785d35b3389ffd24  services/shop_orders.py
1ef9b2ba5bfa036f00dc397ebbdf1bfec8660a0cceedad2c73c07e46af60a8ca  services/shop_panel_store.py
63751028ef53efac5b4eaf69688219d435af1e03533020aabbb4c4eb89cb4ca8  services/shop_service.py
e568b5f241b78804c96173144b1b1a1fbd0fe314c3f478876198a0e06b391f9c  services/shop_task_effect.py
5e094844ae90446afb85c8e691d819b9ed14736be5e1e3599b3b2c4cf9556aca  services/shop_task_plan.py
b9010d70257ab3a1b29e8bdb459aedfa40e2e4ffe6e9083ebae1063bd79cae93  services/stars_payments.py
8066b9ba0c124abab9776e0465a8401bd719a0d40c5b1490cb97fdd1a991fc3f  tests/support/grant_clock.py
b4e6d1ceaf5efa47dace3c705a9b4682740dce8b656a1cb84cbd68ac26d89a78  tests/support/virtual_semantic.py
616bb71ef0dab0f0a2d90dc18ede366484195b1eb84a32472efbaa538c5a1745  tests/support/virtual_semantic_scenario.py
03562c8989731d56874181842c79b1689c274ce1cc67a695830a18226d89a1aa  tests/support/virtual_telegram_log.py
595e4c18bf69ce5e62c049a6cf142d7bbbce47ff1aafe446d67745382e1e199e  tests/support/virtual_telegram_sim.py
e8978e07c212fa4663d2bece22ae45cb36a4b7eba714d47ad6741ec176d4244e  tests/support/vote_simulation.py
0627eec0f949eb91d615aeb02aed2a1025442bf4afe3b30d405aea98b49994c6  tools/virtual_sim_viewer/render.py
```

Изменённый файл:

```
74935c4ac92c953f9d66ce9b557e7a82097d01020f53784f35312b872faa3973  60235  services/shop_panel.py
c51ed9d3cbf101b5dafece9928457ecf41a03cc51c373556580aa4bb8a5d3b3a  255a   services/shop_panel.py
```

Отдельно: `web/api/shop.py` отличается от 60235 одним глифом звезды
(`\u2b50` → `★`, merge `d2665fcaf`); J1–J5 Telegram runners его не
импортируют, на сценарии он не влияет. Зафиксировано в `identity.json`.

## Что не подтверждено

- Официальный клиент Telegram и реальные Stars/платежи не проверялись;
  рендер — существующий виртуальный chat-renderer, не официальный клиент.
- Полный J1–J5 на 255a не перепрогонялся: J2–J4 не затронуты по хешам и по
  фактическому diff, J5/оплата не входят в copy-gap.
- Продуктовые тесты на 255a в этом прогоне не запускались (они уже
  выполнялись автором фикса; задача — preview re-run).

## Попытки

- `raw/j1_preview_attempt1/` — первый прогон, тоже PASS 28/28; в deadline-
  карточке тестовая подпись пользователя была «до 06:00», а фактический
  срок — 07:21 UTC. Это не продуктовый дефект: поправили только тестовую
  формулировку на производную от плана (07:23) и повторили прогон.
  Продуктовый код не менялся; финальный прогон — `raw/j1_preview/`.

## Воспроизведение

```bash
# на авторизованном хосте; кандидат собран git archive 255a8d14
cd /tmp/shop-journeys-255a
export SJ_CANDIDATE=$PWD/candidate SJ_EVIDENCE=$PWD/out/j1_preview
export PYTHONPATH=$SJ_CANDIDATE
/var/www/admin_bot/venv/bin/python runners/run_with_env.py \
  runners/j1_preview.py --evidence "$SJ_EVIDENCE" --work "$PWD/work/j1_preview"
# рендер (Playwright/Chromium) локально:
/scratch/oc-abvenv/bin/python runners/render_previews.py \
  --candidate candidate --evidence out/j1_preview --out out/rendered
```

## Состав evidence

```
README.md                  этот отчёт
identity.txt/.json         identity gate, tar commit id, 26 хешей, 25/25 same as 60235
raw/identity.err           stderr identity gate (без секретов)
raw/tar-identity.txt      tar commit id/payload/tar.gz hashes + note об удалении архива
raw/shop_panel_delta_60235_255a.diff  фактический delta shop_panel (один hunk preview copy)
raw/j1_preview/            финальный живой J1: report.json, model_calls.json (raw L1/plan),
                           visual_entries_j1.json, runs/… (события), stdout/stderr
raw/j1_preview_attempt1/   первый прогон (та же проверка; тестовая подпись deadline)
rendered.json              3 поверхности × 320/1280, scrollWidth/overflow/internal tokens
screenshots/               paid/free/deadline 320/1280 + HTML
runners/                   точные runner-скрипты и identity_expected.json
```

`raw/j1_preview/model_calls.json` содержит модельный L1-план и план компилера
(без системных промптов, ключей и session-данных).


Package count: 37 files total (36 payload files + `SHA256SUMS`); `SHA256SUMS` has 36 entries (the manifest itself is excluded).
