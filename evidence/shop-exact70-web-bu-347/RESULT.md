# RESULT — SHOP-EXACT70-WEB-BU-01, exact 6bc / 2.58.347

Независимый non-author visual executor. Продукт не редактировался. Проверка
выполнена на точном объединённом кандидате в одноразовом worktree; release
worktree, очередь, production, `.env`, SSH, Git push/deploy не затрагивались.

## Кандидат

| | |
|---|---|
| Release candidate | `6bc4810a8fa164d9918e99126fc8a754851b3302` (tree `56cd7ecb35c98f3dc3435561d2e9572242d0a715`) |
| Product code | `7a0694942b888d6afa876ab0eab13f7244017632` (tree `4534099541956190bd58813ab6a6f5c97fc91a04`) |
| Branch | `release/2.58.347-lp-fixes` (= `origin/release/2.58.347-lp-fixes`) |
| Version | `2.58.347` |
| Разница code → candidate | evidence-only; `git diff 7a06949..6bc -- web services config` пуст |

## Итоговый вердикт: FAIL

Общий shop web PASS по витрине, ценам, модалкам, admin-вкладкам, editor
сохранению и отсутствию ложного boot-тоста. **FAIL по подтверждённому
дефекту: Escape не закрывает checkout** — ни в полном web (`/web/#/shop`),
ни в compact (`/web/shop`), ни в Playwright, ни в Browser Use, ни на 390, ни
на 320. Точные file/line и минимальное исправление ниже.

| # | Проверка | Вердикт | Evidence |
|---|---|---|---|
| 1 | Участник 390/320: витрина, 6 карточек, free/paid-цены | **PASS** | `json/playwright-run.json`, `json/bu-member-run.json`, `png/*member*storefront.png` |
| 2 | Avatar modal: confirm disabled, нет file input, нет записи по клику | **PASS** | `json/playwright-run.json`, `json/bu-member-run.json`, `png/*avatar*.png` |
| 3 | Avatar modal: X / backdrop / Отмена закрывают | **PASS** | `json/*-run.json` (`after_x_open/after_overlay_open/after_cancel_open=false`) |
| 4 | **Escape закрывает checkout** | **FAIL** | `after_esc_open=true` во всех 8 BU/PW прогонах; см. §«Дефект Escape» |
| 5 | Task (free) и personality (paid) checkout: честные цена/область/тариф | **PASS** | `json/playwright-run.json`, `json/bu-member-run.json`, `png/*task*.png`, `png/*personality*.png` |
| 6 | Нет ложного access-тоста при boot (участник) | **PASS** | `bootToasts: []` в PW и BU на 390/320, main и compact |
| 7 | Нет 403/503 в `/api/shop*` | **PASS** | `shopNon200: []` у участника; у владельца только клиентские `AbortError` |
| 8 | Нет горизонтального overflow (390/320/1280) | **PASS** | `docScrollWidth == innerWidth` (390/320/1280, все 7 admin-вкладок) |
| 9 | Владелец 1280: 7 admin-вкладок | **PASS** | `json/playwright-run.json`, `json/bu-owner-run.json`, `png/*owner-1280-admin-*.png` |
| 10 | Владелец: реальные значения/цены товаров | **PASS** | `json/api-snapshot.json` (catalog 200) + product rows |
| 11 | Editor: сохранение и повторное открытие | **PASS** | task disabled → POST 200 «Настройки сохранены» → reopen disabled → restore enabled |
| 12 | Пустые/ошибочные состояния честные | **PASS** | orders empty «Подходящих заказов нет»; votes — «модуль не подключён» |
| 13 | Нет ложных тостов у владельца | **PASS** | `bootToasts: []`, `newToasts: []` в PW и BU |
| 14 | Served `index.html` / `app.js` / `app.css` = exact 6bc | **PASS** | `json/served-files-verify.json`, `served-files.json` |
| 15 | Supplemental: owner admin 320, 7 вкладок, status row без клипа | **PASS** | `json/playwright-owner-320.json`, `png/pw-owner-320-admin-*.png` |

## 1–2. Участник 390 и 320 (main + compact)

Оба драйвера, четыре прогона каждого (390 main, 390 compact, 320 main,
320 compact):

- карточек 6: personality, task, moderation, personality_vote, avatar,
  image_generation;
- цены на витрине: `от 10 ★`, `Бесплатно`, `от 25 ★`, `25 ★`, `от 5 ★`,
  `100 ★`; серверный `/api/shop/catalog` 200 даёт те же значения
  (`json/api-snapshot.json`);
- avatar: `data-shop-confirm` disabled, label «Пришлите фото в чат»,
  `input[type=file]` = 0, принудительный клик по disabled не создаёт
  `/api/shop/*` записей; в модалке явно «Аватар меняется во всех чатах»;
- X, backdrop (`@click.self`) и «Отмена» закрывают;
- task: «Стоимость — Бесплатно», область «В выбранном чате»;
- personality: тариф 1 час / 10 ★, область «В выбранном чате»;
- boot-тостов нет; `shopNon200` пуст; горизонтального overflow нет
  (390→390, 320→320).

Compact `/web/shop` — тот же storefront/checkout без admin-shell
(`hasAdminShell=false`, `adminOpenBtn=false` у участника), тоже без тостов,
overflow и shop-ошибок.

## 3. Boot-тост — исчез (PASS)

На 70a34a62 при boot был тост «Доступ запрещён: нет доступа к чату»
(`/api/chat_lore/chats` 503, `/api/config/keys/status` 403). На 6bc:

- в Playwright и Browser Use `__toastLog` = `[]` у участника на 390 и 320,
  main и compact; `toastsNow` пуст; `data-shop-error`/`notice` пусты;
- в фоновом логе остаётся один не-shop запрос `/api/chat_lore/chats` 503
  (стенд без chat_lore-хранилища), но он **не показывает тост и не влияет на
  shop**; это внешняя граница стенда, не shop-запрос;
- причина исчезновения тоста видна в кандидате: `loadScopeSettings()`
  (`web/app.js:7711-7727`) для обычного участника с member-доступом больше не
  вызывает admin-only `loadConfig()`/`loadKeyStatus()`, поэтому
  `/api/config/keys/status` 403 и `/api/config` не порождают
  «Доступ запрещён: нет доступа к чату»;
- у владельца фоновые `/api/memory/*` 503 и `/api/chat_lore/chats` 503 также
  без тостов.

## 4. Дефект: Escape не закрывает checkout (FAIL)

Фактическое поведение подтверждено двумя независимыми драйверами:

- Playwright: `after_esc_open=true` на 390 и 320 для `/web/#/shop` и
  `/web/shop`;
- Browser Use (CDP `Input.dispatchKeyEvent` keyDown/keyUp Escape):
  `after_esc_open=true` во всех четырёх прогонах;
- X/backdrop/Отмена при этом закрывают (`after_x_open=false`,
  `after_overlay_open=false`, `after_cancel_open=false`).

Причина — shop checkout не входит в существующий глобальный Esc/back-stack:

| Файл:строки | Что там |
|---|---|
| `web/index.html:18432-18445` | checkout-модалка `data-shop-checkout`: есть `@click.self` и X/Отмена, но нет Esc-обработчика/перевода фокуса |
| `web/app.js:3161-3183` | `backStackLayers(vm)` — список слоёв; `shopCheckoutProduct` отсутствует |
| `web/app.js:3192-3234` | `backStackClose(vm)` — switch закрывает palette/module/access/…, но не shop checkout |
| `web/app.js:35696-35701` | `shopCancelIntake()` — реальный закрыватель X/backdrop/Отмены; из Esc не вызывается |
| `web/app.js:16266-16271` | compact `mounted()` рано возвращается до `_appVm = this` и регистрации `_onKeydown` (`16361-16373`), поэтому в `/web/shop` глобального Esc нет вообще |

**Ожидалось:** Esc закрывает checkout так же, как X/«Отмена»/backdrop.
**Фактически:** модалка остаётся открытой; клавиатурный пользователь не может
её закрыть, пока не найдёт X/Отмену/backdrop. Блокирует пункт приёмки 3.

Минимальное исправление (owning-механизм, без правки шаблона модалки):

```js
// web/app.js, backStackLayers(vm): shop checkout — верхний слой над shell
if (vm.paletteOpen) ids.push('palette');
if (vm.shopCheckoutProduct) ids.push('shop-checkout');
// ...

// web/app.js, switch (stack[0]) in backStackClose(vm):
case 'shop-checkout':
  if (typeof vm.shopCancelIntake !== 'function') return false;
  vm.shopCancelIntake();   // same async closer as X / backdrop / Отмена
  return true;
```

Для compact `/web/shop` дополнительно зарегистрировать тот же глобальный
Esc до раннего return в `mounted()` (или вынести регистрацию `_onKeydown` в
общий helper и вызвать его в compact-ветке); после этого
`escClose() → backStackClose() → shop-checkout → shopCancelIntake()`
закрывает checkout и на compact-странице.

Примечание (same-contract, не блокирует этот пункт): admin-редактор
`data-shop-admin-editor` по коду также не входит в back-stack; Esc его,
вероятно, не закрывает, но отдельным сценарием это в данном прогоне не
проверялось. При исправлении слоя стоит решить, добавлять ли
`shopAdminDraft` с его guard несохранённых изменений.

## 5. Владелец 1280 (и supplemental 320)

- admin открывается, 7 вкладок: Товары, Голосования, История решений,
  Заказы, Активные действия, Финансы, Настройки; у каждой `aria-selected`
  активной ровно одна, содержимое присутствует, overflow нет;
- реальные цены: personality 10–50 ★ / 3 тарифа; personality_vote 25 ★;
  task 0 ★ — бесплатно; moderation 25–100 ★ / 2 тарифа; avatar 5–15 ★ /
  2 тарифа; image_generation 100 ★;
- editor `Дать поручение`: включён → выключен → «Сохранить» → POST
  `/api/shop/admin/catalog/task` 200, notice «Настройки сохранены», строка
  «Выключен / Покупка недоступна» → повторное открытие показывает
  `enabled=false` → возврат в «Включён / Можно купить»;
- orders empty: «Подходящих заказов нет»; `/api/shop/admin/orders` 200 с
  `count:0` (заказы в стенде не сидировались — это честное пустое состояние,
  не фиктивные данные);
- votes: «Активные голосования недоступны: модуль не подключён» —
  честная ошибка стенда, не выдана за «0 голосований»;
- timers: реальный редактор (mute, 5 строк), readonly=false;
- ложных тостов нет: `bootToasts=[]`, `newToasts=[]`;
- `shopNon200` у владельца: только `AbortError` для устаревших
  `/api/shop/catalog` и `/api/shop/admin/overview` при быстрых переключениях
  вкладок — это клиентская отмена, не HTTP 403/503. Реальных 4xx/5xx
  shop-ответов нет.

Supplemental owner 320: 7 вкладок, `docScrollWidth=320`, settings status row
`scrollWidth == clientWidth` (304/304) — 320 admin status clip не
воспроизводится.

## 6. Served-файлы

`verify_served.py` сравнил фактические байты стенда с `git show 6bc:<path>`:

| Файл | Match | Примечание |
|---|---|---|
| `web/index.html` | PASS | served version substitution `2.58.347` нормализована обратно к `__APP_VERSION__` |
| `web/app.js` | PASS | byte-for-byte |
| `web/static/app.css` | PASS | byte-for-byte (0 version tokens) |
| `web/api/shop.py`, `services/shop_service.py`, `services/shop_catalog.py`, `services/shop_context.py`, `services/shop_config.py`, `web/app.py` | PASS | disk == commit 6bc |
| `web/shop.html` | contractual | served page = shop.html + store/checkout fragments из index.html; проверено, что admin-shell отсутствует, версия подставлена |

Никакие served-файлы не подменялись; стенд запускал exact checkout 6bc.

## Ограничения / честные границы

- Стенд изолированный: настоящие `web.app.create_app`, shop-роутеры,
  `ShopPaymentService`/`OrderService`/`SQLiteShopStore`/`ShopVoteStore`/
  `ShopModerationIntake`; симулированы только внешние границы Telegram/Stars,
  профиль аватара, LLM-фикстуры planner/intent и внешнее хранилище
  `chat_params`/`bot_settings` (in-memory, чтобы editor save шёл через
  настоящий route → resolver → повторное чтение). Product-код не изменялся.
- Заказы в стенде не сидировались; проверялось честное пустое состояние
  orders, а не order-detail. Это не влияет на дефект Escape и boot-тост.
- `/api/chat_lore/chats`, `/api/memory/embeddings`,
  `/api/memory/embedding-change` в стенде 503 из-за отсутствия
  соответствующих хранилищ/модулей; тостов не дают, shop не затрагивают.
- Browser Use доступен и подключён (локальный CDP `bub7560d33`), это не
  Playwright-only: собственные BU-скриншоты и JSON приложены. Облачный
  браузер не использовался.
- Production Telegram/Stars, реальные пользовательские данные и секреты не
  использовались.

## Evidence

Каталог: `/workspace/adminbot/evidence/shop-exact70-web-bu-347/`

- `json/playwright-run.json` — полный Playwright member/main/compact/owner,
  api/toast/overflow/модалки/editor;
- `json/playwright-summary.json` — сжатая сводка;
- `json/bu-member-run.json`, `json/bu-owner-run.json` — независимый Browser
  Use, полные логи кликов/тостов/API;
- `json/api-snapshot.json` — read-only серверный oracle: catalog/orders/
  balance/admin overview/config keys/executor state;
- `json/served-files-verify.json`, `json/executor_meta.json`,
  `json/playwright-owner-320.json`;
- `png/` — PW и BU скриншоты member 390/320 (main+compact), avatar/task/
  personality/final, owner 1280 (7 вкладок + editor before/after/reopen/
  restored), owner 320;
- `scripts/` — `launch_stand.py`, `pw_scenario.py`, `pw_owner_320.py`,
  `bu_member.py`, `bu_owner.py`, `snapshot_api.py`, `verify_served.py`;
- `logs/` — Playwright run, Browser Use member/owner, stand, verify;
- `html/` — served index/shop; `source/` — served app.js/app.css;
- `identity.json`, `served-files.json`, `SHA256SUMS`.

## Очистка

Сервер остановлен; одноразовый worktree был clean
(`git status --porcelain` пуст), evidence сохранён, worktree и временный
run-root удалены. Release worktree и очередь не трогались.
