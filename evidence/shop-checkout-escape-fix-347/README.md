# SHOP-CHECKOUT-ESCAPE-FIX-01 — Esc закрывает checkout магазина (2.58.347)

## Итог

Подтверждённый дефект exact-70 исправлен минимально: checkout магазина
входит в существующий единый back-stack и закрывается на `Escape` тем же
`shopCancelIntake()`, что X, backdrop и «Отмена». Compact `/web/shop`
регистрирует тот же глобальный `Esc` до раннего `return` в `mounted()`.
Шаблон модалки, X/backdrop/«Отмена», лейаут и другие продуктовые поведения
не менялись.

| | |
|---|---|
| Base | `e190000bc0ab459788bec7780d1e787c75f63ad5` (tree `4fd27335…`) |
| Product code | `7a0694942b888d6afa876ab0eab13f7244017632` (tree `4534099541956190bd58813ab6a6f5c97fc91a04`) |
| Fix commit | `ec74be9dba162c6e4adab0d2d8b2d309e8238bbd` (tree `86ddb3415e822ae554284edfe5700df062193b7d`) |
| Branch | `fix/shop-checkout-escape-347` |
| Version | `2.58.347` |
| Product diff | только `web/app.js`; `web/index.html`, `web/shop.html`, `web/static/app.css`, `web/app.py` не изменены |
| Тесты | `tests/js/shop_checkout_escape_test.js`, регистрация в `tests/test_webapp_js_unit.py` |

## Причина и исправление

Исходный дефект и точные места: `evidence/shop-exact70-web-bu-347/RESULT.md`
(commit `4c78d93a7`), 8/8 прогонов main/compact, 320/390 — `after_esc_open=true`.

Причина:

- `web/app.js:backStackLayers(vm)` не содержал checkout, поэтому глобальный
  `Esc → escClose() → backStackClose()` не видел открытую модалку;
- compact `/web/shop` в `mounted()` возвращался до `_appVm = this` и
  регистрации `_onKeydown`, поэтому глобального `Esc` там не было вообще;
- `shopCancelIntake()` уже был реальным закрывателем X/backdrop/«Отмены»,
  но из `Esc` не вызывался.

Исправление:

1. `backStackLayers(vm)`: при `vm.shopCheckoutProduct` добавлен слой
   `shop-checkout` (сразу под палитрой, выше shell-слоёв).
2. `backStackClose(vm)`: `case 'shop-checkout'` вызывает существующий
   `vm.shopCancelIntake()` и сообщает, что слой закрыт. Второго закрывателя
   и дублирующего вызова `shopCloseCheckout()` нет.
3. Регистрация глобального `Esc` вынесена в общий `_bindGlobalKeydown(vm,
   withPaletteHotkey)`: полный `/web/` вызывает её с хоткеем палитры, compact
   `/web/shop` — без него, до раннего `return`. Палитра в compact не
   появляется.

Проверка поведения `shopCancelIntake` при busy/сессии осталась прежней: `Esc`
идёт через тот же метод, что и кнопки, поэтому не создаёт второй путь отмены.

## Обязательные проверки

| Проверка | Результат | Лог |
|---|---|---|
| Targeted JS/DOM regression на base `e190` | **RED**: 3/3 сценария падают (нет слоя checkout, нет compact listener) | `logs/red-e190-js.log` |
| Targeted JS/DOM regression на fix | **GREEN**: `SHOP-CHECKOUT-ESCAPE-OK` | `logs/green-fix-js.log` |
| `node --check web/app.js` | 0 | `logs/static-checks.log` |
| `node --check tests/js/shop_checkout_escape_test.js` | 0 | `logs/static-checks.log` |
| `py_compile tests/test_webapp_js_unit.py` | 0 | `logs/static-checks.log` |
| `git diff --check` | 0 | `logs/static-checks.log` |
| Shop JS unit (`shop_ui`, `shop_chat_config_web`, `shop_checkout_offer_summary`, `shop_duration_selection`, новый regression) | **6 passed** | `logs/pytest-shop-js.log` |
| Shop web/UI (`test_shop_web.py`, `test_shop_ui_backend.py`, `test_shop_ui_css_320.py`, `test_shop_ui_rebuild_fix_255a.py`) | **121 passed** | `logs/pytest-shop-web.log` |
| `tests/test_webapp_asap_ui02_delta.py` | 16 passed, 1 pre-existing CSS failure; на base те же 16/1 | `logs/pytest-asap-ui02.log`, `logs/pytest-asap-ui02-base.log` |
| Полный `tests/test_webapp_js_unit.py` | fix: 43 passed / 13 failed; base: 42 passed / те же 13 failed (падения не связаны с изменением) | `logs/pytest-js-unit-full-fix.log`, `logs/pytest-js-unit-full-base.log` |

Единственное падение `test_webapp_asap_ui02_delta` —
`test_no_magic_z_index_outside_decorative_in_card` (числовые `z-index` в
`app.css:2033/10528`); CSS не изменялся, падение воспроизведено на base.

## Локальный браузерный прогон (Playwright)

Изолированный стенд: настоящие `web.app.create_app`, shop-роутеры,
`ShopPaymentService`/`OrderService`/`SQLiteShopStore`; симулирована только
внешняя граница Telegram/Stars, состояние — во временном run-root. Product
код не подменялся.

Участник `7002` (внешний факт членства стенда), 6 прогонов:

| Surface | Ширина | Esc открыт→закрыт | X | Backdrop | «Отмена» | overflow | shop non-200 |
|---|---|---|---|---|---|---|---|
| `/web/#/shop` | 360×800 | PASS | PASS | PASS | PASS | нет | 0 |
| `/web/#/shop` | 390×844 | PASS | PASS | PASS | PASS | нет | 0 |
| `/web/#/shop` | 1280×900 | PASS | PASS | PASS | PASS | нет | 0 |
| `/web/shop` | 360×800 | PASS | PASS | PASS | PASS | нет | 0 |
| `/web/shop` | 390×844 | PASS | PASS | PASS | PASS | нет | 0 |
| `/web/shop` | 1280×900 | PASS | PASS | PASS | PASS | нет | 0 |

Каждый прогон сначала фиксирует, что модалка действительно открыта
(`*_modal_before=true`), затем проверяет ровно один способ закрытия. В 6/6
`esc_closed=true`, `x_closed=true`, `overlay_closed=true`,
`cancel_closed=true`; `Esc` без модалки не ломает витрину. Тосты — `[]`.
Скриншоты: `png/pw-{main,compact}-{360,390,1280}-{storefront,esc-before,esc-after}.png`
— `esc-before` показывает открытый checkout, `esc-after` — закрытый после
`Escape`. JSON: `json/playwright-escape.json`.

Served-файлы: `json/served-files-verify.json` — `web/app.js` совпадает с
fix-коммитом byte-for-byte; `index.html`/`app.css` совпадают после штатной
подстановки версии; `web/shop.html` проверен контрактно (фрагменты
store/checkout из `index.html`, admin-shell отсутствует). Полные копии
served-исходников не сохранялись: в evidence остались SHA-256 и сам лог.

## Evidence

- `identity.json` — base/fix/tree/branch/wall-clock run;
- `diff.patch` — полный diff product+test;
- `json/executor_meta.json` — изолированный стенд, идентичности, каталог;
- `json/playwright-escape.json` — 6 прогонов, все проверки и API-лог;
- `json/served-files-verify.json` — served vs commit SHA-256;
- `logs/` — RED/GREEN, syntax, pytest, Playwright, stand, verify-served;
- `png/` — 18 скриншотов (6 прогонов × storefront/esc-before/esc-after);
- `scripts/` — `launch_stand.py`, `pw_escape.py`, `verify_served.py`;
- `SHA256SUMS` — контрольные суммы файлов evidence.

## Ограничения и очистка

- Browser Use автором не запускался; независимый re-run — отдельный шаг.
- Реальный Telegram, Stars, production, секреты и очередь не затрагивались.
- Стенд остановлен; run-root `/tmp/opencode/shop-checkout-escape-347/run/`
  одноразовый и в репозиторий не входит.
- Worktree удаляется после push; release worktree не изменялся.
