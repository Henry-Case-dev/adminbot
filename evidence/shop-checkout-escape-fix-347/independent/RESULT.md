# RESULT — SHOP-CHECKOUT-ESCAPE-FIX-01, independent re-run

Независимая targeted-проверка исправления Escape на exact candidate
`0b9a2004dab16369a6f8db365929aabf1f60c3b2` (fix
`ec74be9dba162c6e4adab0d2d8b2d309e8238bbd`, tree
`86ddb3415e822ae554284edfe5700df062193b7d`) на ветке
`fix/shop-checkout-escape-347`, база release `e190000b`.

Продукт не редактировался. Проверялись обе точки входа и регрессии закрытия,
а не весь shop scope.

## Вердикт: PASS

Escape закрывает checkout на `/web/#/shop` и compact `/web/shop` на 360,
390 и 1280. X, backdrop и «Отмена» закрывают. Повторный Escape не даёт
двойного закрытия/второго cancel; Escape без модалки не ломает витрину.
Shop non-200 = 0, overflow нет, тостов нет, JS/page errors нет.

| Проверка | Playwright | Browser Use |
|---|---|---|
| `/web/#/shop` 360: Esc/X/backdrop/Отмена | **PASS** | **PASS** |
| `/web/#/shop` 390: Esc/X/backdrop/Отмена | **PASS** | **PASS** |
| `/web/#/shop` 1280: Esc/X/backdrop/Отмена | **PASS** | **PASS** |
| `/web/shop` 360: Esc/X/backdrop/Отмена | **PASS** | **PASS** |
| `/web/shop` 390: Esc/X/backdrop/Отмена | **PASS** | **PASS** |
| `/web/shop` 1280: Esc/X/backdrop/Отмена | **PASS** | **PASS** |
| Double Escape: закрыто один раз, второго cancel нет | **PASS** 6/6 | **PASS** 6/6 |
| Escape без модалки: витрина остаётся | **PASS** 6/6 | **PASS** 6/6 |
| Overflow | **PASS** 6/6 | **PASS** 6/6 |
| Shop non-200 | **0** | **0** |
| Тосты | **0** | **0** |

## Что именно проверено

Каждый прогон сначала открывал реальную checkout-модалку
(`*_modal_before=true`), затем проверял ровно один способ закрытия; при
повторном открытии предыдущая модалка закрывалась принудительно, чтобы
следующий способ стартовал из открытого состояния.

- `Escape`: нажатие клавиши в Playwright (`page.keyboard.press`) и реальное
  CDP `Input.dispatchKeyEvent` keyDown/keyUp в Browser Use; модалка
  закрывается.
- `X`, backdrop (`@click.self`), «Отмена»: закрывают.
- Double Escape: два keydown/keyup без ожидания; модалка закрывается, число
  вызовов `/api/shop/cancel` не увеличивается (`double_esc_cancel_calls_delta
  = 0`), тостов нет.
- Escape без модалки: модалка не появляется, карточки остаются, route/path
  не меняется.
- Shop non-200: `[]` во всех 12 прогонах; `shopHttpErrors=[]`.
- Overflow: `docScrollWidth == innerWidth` для 360/390/1280, main и compact.
- Playwright: 6/6 `ok=true`; Browser Use: 6/6 `ok=true`.
- Browser Use JS errors (`window.onerror`/`unhandledrejection`): `[]` 6/6.

## Fixed code path

Fix commit `ec74be9` меняет только `web/app.js` (+ два теста):

1. `backStackLayers(vm)`: checkout добавлен слоем `shop-checkout` под
   палитрой.
2. `backStackClose(vm)`: `case 'shop-checkout'` вызывает существующий
   `vm.shopCancelIntake()` и возвращает `true`; второго закрывателя нет.
3. `_bindGlobalKeydown(vm, withPaletteHotkey)`: глобальный Esc регистрируется
   и для compact `/web/shop` до раннего `return` в `mounted()`, без хоткея
   палитры.

Проверено фактическое поведение, а не наличие строк.

## Served-файлы и diff

- `web/app.js`: served SHA-256
  `e096da769386f686f4c65099dd52e7e44b9caf844c652f359e86612fd5bf16cc`
  == candidate `0b9a2004` == fix `ec74be9`; на base `e190000b` другой SHA
  (`f67443a1...`) — served-байты действительно содержат fix, не подменены.
- `web/index.html` (после штатной подстановки `2.58.347`), `web/shop.html`,
  `web/static/app.css`, `web/app.py` — не изменились между base и fix;
  `candidate_equals_base=true`.
- Product diff `e190000b..ec74be9`: ровно
  `A tests/js/shop_checkout_escape_test.js`,
  `M tests/test_webapp_js_unit.py`, `M web/app.js`.
- `ec74be9..0b9a2004`: пустой product delta (evidence-only commits).

## Targeted tests

- `node tests/js/shop_checkout_escape_test.js` на fix:
  `SHOP-CHECKOUT-ESCAPE-OK`, exit 0.
- `pytest -q tests/test_webapp_js_unit.py::test_js_unit_shop_checkout_escape`:
  1 passed.
- Negative probe: тот же JS regression с `APP_JS` = base `e190000b`
  падает (`FAIL main: checkout is one back-stack layer...`,
  `FAIL compact: mounted registers Escape...`) — тест действительно ловит
  исходный дефект, а не только зелёный fix.

## Честные ограничения

- В полном `/web/` остаётся фоновый `GET /api/chat_lore/chats` → 503 в
  изолированном стенде (нет chat_lore-хранилища). Это non-shop запрос,
  известная граница стенда; он не даёт тоста, не влияет на checkout, и в
  Playwright отмечен как `knownNonShopHttpErrors`, а не как shop-ошибка.
  Compact `/web/shop` такого запроса не делает.
- Проверялся именно checkout/closing scope, не весь shop/admin scope;
  заказы не сидировались (для этого фикса не требуются).
- Production Telegram/Stars, production DB/секреты, очередь, release
  worktree, SSH и деплой не затрагивались.
- Browser Use доступен и подключён (локальный CDP `bub7560d33`), это не
  Playwright-only: отдельные BU JSON/PNG/логи приложены. Облачный браузер не
  использовался; созданные вкладки закрыты.

## Evidence

`evidence/shop-checkout-escape-fix-347/independent/`

- `pw/json/playwright-escape.json`, `pw/png/` — Playwright 6 прогонов;
- `bu/json/bu-escape.json`, `bu/png/` — независимый Browser Use 6 прогонов;
- `served-verify/` — `served-files-verify.json`, diff и served-байты;
- `logs/` — стенд, Playwright, Browser Use, targeted checks, served-verify;
- `identity.json`, `executor_meta.json`, `README.md`, `SHA256SUMS`.

## Очистка

Сервер остановлен, порт закрыт; одноразовый worktree был clean перед
evidence-коммитом, evidence сохранён и запушен, worktree и run-root удалены.
