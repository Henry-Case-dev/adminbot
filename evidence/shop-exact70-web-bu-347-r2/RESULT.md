# RESULT — SHOP-EXACT70-WEB-BU-01 r2: exact-70 after Escape fix (2.58.347)

Независимый non-author visual executor. Продукт не редактировался. Проверка
выполнена на точном кандидате `5c4d86729` в существующем evidence-worktree;
release worktree, очередь, production, `.env`, SSH, реальный Telegram/Stars
не затрагивались.

## Кандидат

| | |
|---|---|
| Кандидат | `5c4d86729ddad27c97e064be6534ef2963542c40` (tree `82988a57d60faf7227315c468a7a7b78a4876949`) |
| Product code | `ec74be9dba162c6e4adab0d2d8b2d309e8238bbd` (tree `86ddb3415e822ae554284edfe5700df062193b7d`) |
| Ветка | `evidence/shop-exact70-web-bu-347-r2` |
| Версия | `2.58.347` |
| Diff product code → candidate | пусто (`git diff ec74be9db..5c4d86729 -- web services config` = 0) |
| Изменение с прошлого exact-70 `6bc4810` | `web/app.js` (+45/−13), новый JS-регресс и его регистрация; это одобренный fix `ec74be9db` |

## Итоговый вердикт: PASS

| # | Проверка | Вердикт | Evidence |
|---|---|---|---|
| 1 | **Escape закрывает открытый checkout** (main + compact, 320/360/390/1280) | **PASS 16/16** (8 PW + 8 BU) | `json/playwright-run.json`, `json/bu-member-run-*.json` |
| 2 | **Повторный Esc не даёт второго cancel**: реальный preview-сеанс + два быстрых Esc → ровно один `POST /api/shop/cancel`, модалка закрыта; третий Esc без модалки cancel не повторяет | **PASS 8/8** (320/390 × main/compact × PW/BU) | `repeated_esc` в тех же JSON |
| 3 | X, backdrop (`@click.self`) и «Отмена» по-прежнему закрывают | **PASS**: каждый закрыватель сначала фиксирует открытую модалку, затем закрытие | те же JSON |
| 4 | Витрина, 6 карточек, цены, task free / personality paid | **PASS** | `json/playwright-run.json`, `json/bu-member-run-*.json`, `json/api-snapshot.json` |
| 5 | Avatar: confirm disabled, нет file input, нет записи по клику | **PASS** | те же JSON |
| 6 | Нет ложного boot-тоста у участника и владельца | **PASS**: `bootToasts=[]`, `newToasts=[]` во всех прогонах | те же JSON |
| 7 | Нет shop 403/503/4xx/5xx | **PASS**: у участника пусто; у владельца только клиентские `AbortError` (отмена устаревших запросов) | те же JSON |
| 8 | Нет горизонтального overflow (320/360/390/1280) | **PASS**: `docScrollWidth <= innerWidth` во всех member/owner прогонах | те же JSON |
| 9 | Владелец 1280: 7 admin-вкладок, реальные товары/цены | **PASS** | `json/playwright-run.json`, `json/bu-owner-run.json`, `json/api-snapshot.json` |
| 10 | Editor: выключить → «Сохранить» → POST 200 «Настройки сохранены» → reopen disabled → restore enabled | **PASS** | `json/playwright-run.json`, `json/bu-owner-run.json` |
| 11 | Честные пустые/недоступные состояния | **PASS**: orders «Подходящих заказов нет»; votes — «модуль не подключён» | те же JSON |
| 12 | Owner 320: 7 вкладок, status row без клипа | **PASS** | `json/playwright-owner-320.json` |
| 13 | Served `index.html` / `app.js` / `app.css` = exact candidate | **PASS** | `json/served-files-verify.json`, `served-files.json` |
| 14 | Независимый oracle по сырым JSON | **PASS 462/462** | `json/verdict.json`, `logs/verdict.log` |

## Escape — подтверждение исправления

Прошлый exact-70 (`6bc4810`, product `7a06949`) падал 8/8: `after_esc_open=true`.
На `ec74be9db` checkout входит в единый back-stack (`shop-checkout →
shopCancelIntake()`), а compact `/web/shop` регистрирует глобальный Esc до
раннего `return` в `mounted()`. Поведение подтверждено двумя независимыми
движками на exact candidate:

| Surface | 320 | 360 | 390 | 1280 |
|---|---|---|---|---|
| `/web/#/shop` PW / BU | PASS / PASS | PASS / PASS | PASS / PASS | PASS / PASS |
| `/web/shop` PW / BU | PASS / PASS | PASS / PASS | PASS / PASS | PASS / PASS |

В каждом прогоне сначала зафиксировано, что модалка реально открыта
(`esc_modal_before=true`), затем один настоящий `Escape` (Playwright keyboard /
CDP `Input.dispatchKeyEvent`) закрыл её. В 16/16 `esc_closed=true`; X, backdrop
и «Отмена» — тоже 16/16.

Повторный Esc проверен на настоящем durable preview: в checkout
`personality_vote` введён текст, нажато подтверждение, сервер вернул
`status=preview` с `session_id`; затем два быстрых `Escape` подряд. Результат
8/8: модалка закрыта, ровно **один** `POST /api/shop/cancel` (200), третий Esc
после закрытия не добавил второго cancel, витрина сохранилась. Это доказывает,
что исправление не создало дублирующий путь отмены.

## Витрина и прошлые PASS-поверхности

- 6 карточек: `personality`, `task`, `moderation`, `personality_vote`,
  `avatar`, `image_generation`; цены `от 10 ★`, `Бесплатно`, `от 25 ★`,
  `25 ★`, `от 5 ★`, `100 ★`; серверный `/api/shop/catalog` 200 даёт те же
  значения (`json/api-snapshot.json`).
- Avatar: `data-shop-confirm` disabled, label про фото в чат,
  `input[type=file]` = 0; принудительный клик по disabled не создаёт
  `/api/shop/*` записей.
- Task: «Стоимость — Бесплатно», область «В выбранном чате».
- Personality: тариф 1 час / 10 ★, область «В выбранном чате».
- Владелец: 7 вкладок (Товары, Голосования, История решений, Заказы,
  Активные действия, Финансы, Настройки), ровно одна активная; реальные цены
  10–50 / 25 / 0 / 25–100 / 5–15 / 100 ★; editor save/reopen/restore прошёл
  через реальный route и повторное чтение.
- Owner 320: 7 вкладок, `docScrollWidth=320`, status row `304/304` — клипа нет.
- Boot-тостов нет ни у участника, ни у владельца. Фоновые
  `/api/chat_lore/chats`, `/api/memory/embeddings`, `/api/memory/embedding-change`
  дают 503 в стенде, но не показывают тост и не влияют на shop.

## Наблюдение вне области исправления

`Escape` на admin-редакторе товара (`data-shop-admin-editor`) модалку не
закрывает (`editor_escape_observation.stillOpen=true`, PW). Это не регрессия
fix'а и не входит в SHOP-CHECKOUT-ESCAPE, который добавлял в back-stack только
checkout; зафиксировано честно, задачу не блокирует.

## Ограничения / честные границы

- Симулированы только внешние границы: Telegram Bot API/Stars, профиль
  аватара, transport LLM (intent/planner), внешнее хранилище
  `chat_params`/`bot_settings` (in-memory) и memory/chat_lore. Настоящими
  остались `web.app.create_app`, shop-роутеры, `ShopPaymentService`,
  `OrderService`, `SQLiteShopStore`, `ShopVoteStore`, `ShopModerationIntake`,
  каталог/цены/ACL и рендеринг.
- Реального Telegram WebView, реальных Stars и оплаты не было; движки —
  Playwright Chromium 160.0.8195.19 и независимый Browser Use Chrome
  156.0.8078.129 на временном профиле.
- Заказы не сидировались: проверено честное пустое состояние, не order-detail.
- Production, release worktree, очередь, секреты не затрагивались.

## Evidence

Каталог: `evidence/shop-exact70-web-bu-347-r2/`

- `identity.json` — candidate/tree/product/diff/drivers/matrix/gaps;
- `served-files.json`, `json/served-files-verify.json` — served-vs-commit;
- `json/playwright-run.json` — BW member 8 прогонов + owner 1280;
- `json/playwright-summary.json` — сводка;
- `json/playwright-owner-320.json` — owner 320;
- `json/bu-member-run-a.json`, `json/bu-member-run-b.json` — независимый BU,
  8 member-прогонов;
- `json/bu-owner-run.json` — BU owner 1280;
- `json/api-snapshot.json` — серверный oracle;
- `json/verdict.json` — 462/462 машинных проверок;
- `png/` — 154 скриншота (storefront, modal, esc-before/after, final; PW и BU);
- `logs/` — прогоны драйверов, стенд, served-verify, verdict;
- `html/`, `source/` — фактические served bytes;
- `scripts/` — стенд, PW/BU сценарии, snapshot, verify, verdict;
- `SHA256SUMS` — контрольные суммы evidence-файлов.
