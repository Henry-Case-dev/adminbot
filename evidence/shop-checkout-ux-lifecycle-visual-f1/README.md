# SHOP-CHECKOUT-UX-LIFECYCLE-01 — независимая визуальная перепроверка после исправлений

Не-авторский исполнитель визуальной проверки (non-author visual re-verification
executor). Проверялся точный продуктовый кандидат
`03a96c7668faac93c9f19e7712f8e3fdf9e83ad5`
(tree `69e0e0ccde165f225ffebafa24241d4a2dfa1117`), база
`a763df868eec9debe2c34aefe7c921d3be7d0616`.

Работа выполнена в worktree
`/scratch/worktrees/b09e23f3a1543f6e/SHOP-CHECKOUT-UX-LIFECYCLE-VISUAL-F1`
на ветке `evidence/shop-checkout-ux-lifecycle-visual-f1`, HEAD на момент
проверки `67d517df83bf0f1177a5c6c8607fb7d75f2aadf1` (tree
`f863298f8f64d286ef2ab4de8967ddce99d1b828`). Это доказано в
`raw/head-refs.txt`, `raw/product-vs-candidate.txt`,
`checks/builder-binding.txt`: исполняемые продуктовые файлы (`web/`,
`services/`, `handlers/`, `config/`, `tests/`, `scripts/`, `tools/` и др.)
байт-идентичны `03a96c76`; отличие HEAD от кандидата — только
evidence-коммит Builder `67d517df` в `evidence/shop-checkout-ux-lifecycle-01/`
(новый evidence-коммит — его дочерний). Продуктовый код, тесты, workflow,
production, версии и `AGENTS.md` не изменялись; добавлен только пакет
`evidence/shop-checkout-ux-lifecycle-visual-f1/**`.

## Что проверено и чем

| Поверхность | Инструмент | Проверок | PNG | Итог |
|---|---|---:|---:|---|
| Web admin `/web/#/shop` и Mini App `/web/shop` | Playwright Chromium на локальном изолированном реальном FastAPI/SQLite стенде | 1030/1030 | 38 | PASS |
| Web admin `/web/#/shop` и Mini App `/web/shop` | независимый MCP Browser Use `browser_exec` (собственный Chromium, не Playwright; отдельный экземпляр стенда) | 865/865 | 38 | PASS |
| Telegram-панели | реальный aiogram Dispatcher/handlers/ShopPaymentService/SQLite + `tests/support/virtual_telegram_sim.py` + локальный read-only `tools/virtual_sim_viewer/render.py` | 197/197 | 10 | PASS |

Итого **2092/2092 проверок PASS**, **86 PNG**. Проверки охватывают
позитивные, негативные, ошибочные и граничные сценарии; зелёный счётчик
не является финальным одобрением.

### Что именно проверено на Web/Mini App (реальный локальный стенд)

Стенд `scripts/stand.py` поднимает настоящий `web.app.create_app`, реальные
`web/shop.html`, `web/index.html`, `web/app.js`, статику, shop-роутеры,
`ShopPaymentService`, `ShopConfigResolver`, `OrderService`,
`SQLiteShopStore`, `ShopModerationIntake`, `ShopVoteStore`,
`ShopVoteLifecycle`, реальный `PRODUCT_SPECS`/SQLite. Симулированы только
внешние границы (помечено в стенде и JSON): Telegram initData/членство,
Stars-оплата, семантическая модель намерения, внешняя карта живости
эффектов и внешнее хранилище `bot_settings`/`chat_params`; ошибки/задержки
`POST /orders/{id}/cancel` дополнительно имитируются на границе транспорта
для проверки UI loading/error. Это не официальный клиент Telegram и не
production.

Проверены 1440×900, 1280×900, 390×844, 320×640 на обеих поверхностях
(`/web/#/shop` и `/web/shop`):
- витрина и модальные окна всех 6 товаров: краткое вступление, пояснения,
  примеры, как оформить, следующее действие, стоимость; цены/тарифы/лимиты/
  условия/размер пакета и бесплатный лимит следуют серверной конфигурации
  (включая вариацию конфигурации и скрытие отключённых товаров);
- пакет генераций: поля промпта нет, «Что нарисовать» отсутствует, кнопка
  «Купить 5 генераций за 40 ★» активна; реальный клик создаёт настоящий
  заказ `awaiting_payment` с `quote_terms.pack_size=5`, без `target` и без
  `resume_prompt`, плюс счёт; в Playwright и независимом Browser Use;
- оформление: шаги/подсказки/итоговая стоимость, реальный preview
  модерации, устаревшие условия (refresh без заказа), отмена, пустой ввод,
  черновик, Esc/фокус/контраст, loading/empty/error, реальный клик оплаты;
- «Активные действия»: строки соответствуют API, один срок/отсчёт на строку,
  chat/scope labels, `мут — Лёха`, счётчик реального голосования из
  `shop_votes.closes_at` (600 с, не 24-часовой срок роли), истёкшие/
  остановленные/перебитые скрыты; у каждой stoppable-строки одна кнопка
  «Остановить»/«Отменить», привязанная к `can_cancel`/`cancel_kind`/
  `cancel_label` и `order_id`; у avatar/vote кнопки нет;
- отмена/остановка: подтверждение называет обязательство (dismiss ничего не
  меняет), ошибка 503 показывает человеческое сообщение и сохраняет строку,
  loading показывает «Останавливаю…» и disabled, реальный клик вызывает
  endpoint, меняет состояние ровно одного обязательства, пишет один
  `cancel_active_session` с `actor_source=shop_web`, остальные активные
  обязательства сохраняются; строка в «Покупках» становится «Отменено»;
  чужой заказ → 404, оплаченный avatar → 409 с честным сообщением;
- «Покупки»: «Действует…»/«Идёт голосование» у активных (не «Выполнено»),
  «Отменено» у остановленной, «Заменена новой услугой» у перебитой,
  «Выполнено» только у действительно завершённой; содержательное опознание
  обязательства во всех строках;
- адаптивность/доступность: нет горизонтального overflow/offscreen/clipped,
  нет page errors; табы `role=tab`, кнопки `type=button`, модалка
  `role=dialog/aria-modal`, закрытие Esc, видимый focus, контраст ≥4.5 для
  ключевого текста, размеры текста ≥11px.

### Telegram-поверхности (локальная симуляция, не официальный клиент)

`scripts/telegram_checks.py` использует существующий виртуальный
Telegram-симулятор (реальный Dispatcher, реальные `handlers.shop_panel` и
сервисы/`SQLitePanelDraftStore`, виртуальный транспорт и виртуальные часы;
внешние LLM/planner/effect заморожены) и существующий локальный read-only
viewer. Сценарии:
- `telegram-main-nested`: главное меню, компактный набор кнопок, вложенные
  пояснения/примеры всех категорий, различие немедленной личности и
  голосования, условия/цены/правила голосования модерации, срок/возврат
  аватара, пакет/баланс/бесплатный лимит генераций;
- `telegram-disabled-hidden`: отключённые товары скрыты;
- `telegram-checkout-clarify`: prompt-карточка, подтверждение содержания
  («Да» ещё не запускает), выбор срока, preview с итоговой стоимостью,
  уточнение модерации, реальный intake-preview;
- `telegram-expired-stale`: терминальная истёкшая карточка без клавиатуры,
  старые callback не возрождают заказ, новый явный старт открывает новое
  оформление;
- `telegram-active-history`: активные всех категорий, главное меню с
  областью чата, две одинаковые личности «Пират» в разных чатах
  (`чат: Тестовая` / `чат: Семейный чат`) в строках и компактных (≤64)
  различных кнопках, привязанных к `order_id`; нажатие останавливает
  только выбранную; «Мои покупки» и история показывают содержательные
  детали и правдивые статусы; «мут — Лёха»; перебитая исключена из
  активных, но показана «Заменена новой услугой» в покупках/истории;
  часовой пояс `Asia/Yekaterinburg` даёт `16.12 14:00` в активных,
  покупках и карточке статуса (без немаркированного `09:00`); при
  отсутствии чата/часового пояса формат явно `UTC` (`16.12 09:00 UTC`).

## Что является чем (честное разделение)

- **Отрендеренный локальный UI:** PNG и DOM/API-захваты Playwright и
  независимого Browser Use на локальном стенде реального кода кандидата.
  Это локальный Chromium, не официальный Telegram.
- **Извлечённый фактический текст/клавиатуры Telegram-поверхности:** тексты
  карточек, сообщений, кнопок и `callback_data` в
  `json/telegram_simulator_checks.json` и `raw/telegram-sim-runs/` сняты с
  реальных aiogram-обработчиков/сервисов/SQLite кандидата, но через
  виртуальный Telegram-транспорт (симуляция). В PNG viewer локальный шрифт
  заменяет ⭐ на ★; точный текст с ⭐/эмодзи сохранён в JSON.
- **Реальная модель на точном кандидате:** не запускалась. Builder
  `attempt9` — валидный JSON, verdict `FAIL` на `03a96c76`, потому что
  внешний провайдер вернул 402/403 (документировано в
  `evidence/shop-checkout-ux-lifecycle-01/checks/real-model-provider-outage.txt`);
  его `captured_surface` содержит карточки/клавиатуры детерминированного
  fallback, а не реальный ответ модели. Это честный внешний пробел, не PASS.
  Предыдущий `attempt6` — валидный JSON `PASS` 42/42 на `9e0fd9e8`; ядро
  lifecycle (`services/shop_panel_store.py`, `direct_l1.py`,
  `direct_chat_service.py`, `chat_prompts.py`, `param_catalog.py`,
  `shop_votes.py`, `shop_moderation_intake.py`, `shop_orders.py`)
  байт-идентично между `9e0fd9e8` и `03a96c76`
  (`checks/candidate-vs-prior-real-model.txt`). Наш исполнитель платные
  внешние модельные вызовы не делал.
- **Builder evidence:** `SHA256SUMS` 40/40 OK, все real-model JSON валидны,
  identity/README соответствуют `03a96c76`, `render_shop_web.py` и его
  output проверены по hash/привязке; собственные независимые проверки выше
  выполнены на реальном стенде.

## Найденные дефекты и остаточные замечания

См. `FINDINGS.md` — все 7 продуктовых находок предыдущего визуального
пакета `evidence/shop-checkout-ux-lifecycle-visual/` (commit `97f2ce9c`)
закрыты фактическим поведением; новых продуктовых дефектов не обнаружено.
Сохранены только границы/пробелы: официальный Telegram/Stars/production/
deploy не проверялись; точный real-model прогон на финальном кандидате
внешне заблокирован квотой провайдера и не выдан за PASS; avatar/vote не
имеют кнопки остановки (`can_cancel=false`), как и ранее отмечено как
наблюдение, не новый дефект.

Краткие итоги: `result.md`; машинные результаты: `json/*.json`; сырые
логи/прогоны: `raw/`; контрольные суммы: `SHA256SUMS`.

## Воспроизведение

```bash
# стенд (реальный код кандидата; внешние границы симулированы)
mkdir -p /tmp/opencode/shop-scl-f1/{tmp,stand-pw,stand-bu}
/home/node/.venvs/adminbot/bin/python \
  evidence/shop-checkout-ux-lifecycle-visual-f1/scripts/stand.py \
  --root /tmp/opencode/shop-scl-f1/stand-pw --port 47986 &
TMPDIR=/tmp/opencode/shop-scl-f1/tmp \
STAND_URL=http://127.0.0.1:47986 STAND_ROOT=/tmp/opencode/shop-scl-f1/stand-pw \
/home/node/.venvs/adminbot/bin/python \
  evidence/shop-checkout-ux-lifecycle-visual-f1/scripts/playwright_checks.py \
  --out evidence/shop-checkout-ux-lifecycle-visual-f1

# второй стенд 47987 + выполнить scripts/browseruse_checks.py внутри MCP browser_exec
/home/node/.venvs/adminbot/bin/python \
  evidence/shop-checkout-ux-lifecycle-visual-f1/scripts/stand.py \
  --root /tmp/opencode/shop-scl-f1/stand-bu --port 47987 &
# в browser_exec:
# exec(compile(open('.../scripts/browseruse_checks.py').read(), '...', 'exec'), globals())

# Telegram виртуальный симулятор + локальный viewer
TMPDIR=/tmp/opencode/shop-scl-f1/tmp \
/home/node/.venvs/adminbot/bin/python \
  evidence/shop-checkout-ux-lifecycle-visual-f1/scripts/telegram_checks.py

# привязка/сводка Builder evidence
/home/node/.venvs/adminbot/bin/python \
  evidence/shop-checkout-ux-lifecycle-visual-f1/scripts/binding_checks.py
```
