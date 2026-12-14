# Проверочные логи SHOP-PRICE-DISPLAY-349-01

Каталог намеренно не подпадает под `.gitignore` (`logs/` игнорируется);
`checks/*.txt` отслеживаются Git.

Продуктовый кандидат для GREEN-логов:
`b9e6360e8d07b88ba7f5a451f81018a08b91360d`
(предыдущий кандидат `35c847d4a72ee55dec479b60f364588fbdb2e4a5`).
База: `6c8a4bd01d944669ba9bde8f729184904909be52`.
Тестовый запуск: Python 3.12.16 (`/home/node/.venvs/adminbot/bin/python`),
Node v22.24.0.

Команды и файлы:

- `red-base-new-tests.txt` — чистая архивная копия базы `6c8a4bd01...` +
  текущий `tests/test_shop_price_display_349_01.py`:
  `pytest tests/test_shop_price_display_349_01.py -q --disable-warnings`
  (7 failed).
- `green-new-tests.txt` — кандидат:
  `pytest tests/test_shop_price_display_349_01.py -q --disable-warnings`
  (7 passed).
- `green-affected-tests.txt` — кандидат:
  `pytest tests/test_shop_price_display_349_01.py tests/test_owner_free_stale_offer_01.py tests/test_shop_owner_free_privilege_01.py tests/test_shop_panel.py tests/test_shop_visual_now.py tests/test_shop_avatar_effect.py tests/test_shop_avatar_tier_confirm_01.py tests/test_shop_admin_free_status_rev50.py tests/test_moderation_342_regressions.py tests/test_shop_live_tier_rev31.py tests/test_shop_interface_lifecycle_rev14.py tests/test_shop_ux_overhaul_01.py tests/test_commercial_confirm_law13_01.py tests/test_moderation_pricing_arch_01.py tests/test_shop_web.py -q --disable-warnings`
  (402 passed).
- `targeted-shop-moderation-commercial.txt` — кандидат:
  `pytest tests/test_shop*.py tests/test_moderation*.py tests/test_commercial*.py tests/test_owner_free*.py -q --disable-warnings`
  (2602 passed, 5 failed — все 5 базовые, см. ниже).
- `targeted-avatar-generation-web.txt` — кандидат:
  `pytest tests/test_avatar*.py tests/test_avatars*.py tests/test_image_generation*.py tests/test_shop_task_event_context_01.py tests/test_webapp_api.py tests/test_webapp_js_unit.py tests/test_webapp_avatars_ui.py tests/test_webapp_tma_fixes_ui.py tests/test_webapp_parity_smoke.py tests/test_web_handlers.py tests/test_web_prompts.py -q --disable-warnings`
  (423 passed, 15 failed — все 15 базовые, см. ниже).
- `base-identical-failures.txt` — те же падающие тесты/файлы на чистой
  архивной копии базы `6c8a4bd01...`:
  20 failed, 54 passed; совпадает с 5+15 падениями целевых прогонов
  кандидата.
- `js-shop-tests.txt` — `for f in tests/js/shop_*.js tests/js/moderation_preview_selector_test.js tests/js/moderation_timers_preview_race_test.js; do node "$f"; done`
  — все 8 файлов OK.

Визуальные артефакты `png/` и `json/telegram_views.json`,
`json/web_visual_checks.json`, `json/stand-meta.json` относятся к предыдущему
продуктовому коммиту `35c847d4a72ee55dec479b60f364588fbdb2e4a5` и оставлены
для независимого исполнителя B2; для кандидата `b9e6360e...` Builder не
заявляет визуальный PASS и не добавлял Browser Use.
