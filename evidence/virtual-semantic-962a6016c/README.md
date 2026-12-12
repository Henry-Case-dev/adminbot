# VIRTUAL-SEMANTIC-01 — реальный LLM доведён до коммерческого эффекта

Задача: `VIRTUAL-SEMANTIC-01` (parent `EPIC-LIVING-PERSONALITY`, P0).
Проверенный кандидат: `962a6016c` (кодовая база — `a1a465bfb`, поверх
восстановленного стенда `493a3b0fe`). Продуктовый код на живом хосте:
`c8465e442149cbce4c296f84bbc2d05045f873b5` (`/var/www/admin_bot`).

## Что доказано

На восстановленном населённом виртуальном Telegram-стенде
(`tests/support/virtual_telegram_sim.py`) пройден настоящий семантический
путь естественной фразы участника до фактического эффекта:

```
естественная фраза участника
  -> ShopModerationIntake.describe (реальный LLMClient из hot config)
  -> типизированное намерение: capability / duration / target
  -> серверная цена и preview
  -> подтверждение (реальный checkout / free authorization)
  -> нативный опрос (реальный vote lifecycle)
  -> голоса виртуальных участников через реальный Dispatcher (PollAnswer)
  -> модерационный эффект (restrict_chat_member) на виртуальном Telegram
  -> durable-заказ + изолированный SQLite ledger
```

Реальны: `Dispatcher`, `ShopModerationIntake`, `services.shop_moderation_intent`,
каталог/цены, checkout/orders, `ShopVoteLifecycle`, обработчики `PollAnswer`,
эффект модерации, SQLite-хранилища. Виртуальны только транспорт/состояние
Telegram и расположение БД; модель — настоящая, продуктовая
(`deepseek/deepseek-v4.1-flash-1017-uncensored` через `nano-gpt.com`).

## Прогоны

Два прогона на VPS, изолированная БД в `/tmp`, секреты не печатались:

| Прогон | Цена | Проверок | Итог | Ledger |
|---|---|---|---|---|
| `free/` | 0 ⭐ | 45/45 | **PASS** | 0 (бесплатная авторизация) |
| `paid/` | 75 ⭐ | 48/48 | **PASS** | по 75 ⭐ за заказ, итог 225 ⭐ |

### Три независимые естественные фразы (реальный LLM)

| Фраза | capability | duration | target | Эффект |
|---|---|---|---|---|
| «замуть U11 на час» | `mute` | 3600 | 11 | restricted, `can_send_messages=False` |
| «запрети U12 отправлять медиа на неделю» | `media_restrict` | 604800 | 12 | restricted, медиа-права `False`, текст разрешён |
| «сними запрет медиа с U12» | `media_allow` | — | 12 | member, медиа-права восстановлены |

`transcript.md` каждого прогона содержит фактический сырой JSON ответа модели
(например, `{"capability":"mute","duration_seconds":3600,"target_ref":"p1",
"target_username":"u11"}`), поэтому видно, что capability/срок/цель выбрала
модель, а не подстановка. Продукт затем сам разрешил цель в `user_id` через
канонический roster/identity directory.

Каждый кейс: preview -> confirm -> опрос -> голоса «За» (3) -> timer ->
`vote_state=executed`, `approved=True`, `effect_state=applied`, заказ
`delivered`. В paid-прогоне: invoice -> реальная граница
`handle_successful_payment` (симуляция факта оплаты, без настоящего списания
Stars) -> `financial_state=stars_paid`, ledger-credit 75 ⭐ на заказ.

## Отрицательные/граничные свойства (детерминированно, без ключей)

`tests/test_virtual_semantic_stand.py` (3 теста, реальный продуктовый путь,
заморожен только транспорт модели):

1. полный путь mute -> media_restrict -> media_allow на реальном стэнде;
2. неизвестная цель «U99» -> clarification, без заказа/счёта/опроса;
3. чужая (не из магазина) медиа-запрет -> `protected_restriction`, без заказа.

## Как воспроизвести

```bash
# локально (без ключей): детерминированная механика + соседние стенды
python -m pytest tests/test_virtual_semantic_stand.py \
  tests/test_virtual_semantic_harness.py tests/test_virtual_semantic_live.py \
  tests/test_virtual_telegram_sim_populated.py \
  tests/test_virtual_sim_viewer.py tests/test_virtual_sim_viewer_real_run.py -q

# на хосте с продуктовой конфигурацией (изолированный temp DB, без production):
cd /var/www/admin_bot
PYTHONPATH=/tmp/virtual-semantic-<id>:/var/www/admin_bot \
  /var/www/admin_bot/venv/bin/python /tmp/virtual-semantic-<id>/run_virtual_semantic_stand.py \
  --out /tmp/virtual-semantic-<id>/evidence-free \
  --workdir /tmp/virtual-semantic-<id>/work-free --price 0 \
  --source-commit 962a6016c --product-repo /var/www/admin_bot

# платный вариант: --price 75 (факт оплаты вводится через реальную границу
# handle_successful_payment; настоящие Stars не списываются)
```

Модель и ключ читаются тем же продуктовым путём, что у бота: `config.settings`
+ read-only `ConfigCache._load_all` (без DDL/сидов), затем `LLMClient`. В
отчётах только имя модели; ключи, `.env` и токены не выводятся и не пишутся.

## Результаты проверок

- `pytest-effect-and-stand.txt` — 46 passed, 2 skipped (живой LLM-тест
  пропускается без `ADMINBOT_VIRTUAL_SEMANTIC_LIVE=1`).
- `pytest-virtual-adjacent.txt` — 73 passed (state/vote/populated/viewer и
  `test_shop_acceptance_virtual_e2e.py`).
- `compile-and-diff-check.txt` — `compileall` и `git diff --check` чисто.

## Связь с L1-preview lane

Соседний прогон `evidence/virtual-semantic-4d71943/` покрывает естественный
вход через реальный `Dispatcher` -> Direct Chat L1 -> intake -> preview/cancel
(без исполнения эффекта). Этот каталог (`virtual-semantic-962a6016c/`)
покрывает следующий участок: подтверждение -> голосование -> эффект ->
заказ/ledger. Вместе они покрывают путь до результата; отдельного второго
симулятора/классификатора не добавлено.

## Ограничения

- Полный production polling/L1 внутри этого каталога не запускался (это
  отдельный lane `4d71943`); гонки с реальным Telegram/Stars не проверялись.
- Paid-прогон использует реальную границу `handle_successful_payment`, но не
  настоящий Telegram Test Server/Stars; это изолированная финансовая проверка.
- Free-прогон по определению не создаёт ledger-credit (цена 0).
