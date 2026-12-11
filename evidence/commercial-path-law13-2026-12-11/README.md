# COMMERCIAL-PATH-LAW13-01 — сквозные проверки A–K

Задача: `COMMERCIAL-PATH-LAW13-01`, родитель `MODERATION-COMPLETE-01`.
Worktree: `/home/node/.local/share/opencode/worktree/76e8b5/mod-law13`.
База: `702ea58a0` (интегрированный HEAD на старте).
Коммит проверок: **`de7e37d2684b1b328919c7d509bdb43231295bd6`**.

## Что добавлено

* `tests/test_commercial_path_law13_e2e.py` — 14 тестов A–K.
* `tests/support/vote_simulation.py` — только тестовая инфраструктура:
  * `FakeTelegramSession.ban_raises` — отказ внешнего `BanChatMember`;
  * `FakeTelegramSession.refunds` / `RefundStarPayment` — запись фактического
    вызова возврата на границе Telegram;
  * необязательный `build_stack(access_port=...)`, чтобы сценарии владельца и
    chat-admin использовали реальный `ShopContextProvider`, а не подменяли
    продуктовую авторизацию.
  Продуктовый код не изменялся.

Сценарии используют реальные `ShopModerationIntake`, `ShopPaymentService`,
`OrderService`, `SQLiteShopStore`, `ShopVoteStore`,
`ShopVoteLifecycle`, `ShopOrderExecuteWorker`, `action_grants` и обработчики
панели/Mini App API на временной SQLite. Telegram — существующий
`FakeTelegramSession` за настоящим `aiogram.Bot`; это симуляция только
внешнего Bot API, а не проверяемой логики. Реальные Stars и Test Server не
использовались. Оплата входит только через реальный
`handle_successful_payment`.

## Команда и сырой результат

```
/scratch/temp/recovery-evidence/venv-adminbot/bin/python -m pytest \
  tests/test_commercial_path_law13_e2e.py -q
```

Сырой вывод: `evidence/commercial-path-law13-2026-12-11/pytest-raw.txt`.

```
..............                                                           [100%]
14 passed, 1 warning in 5.71s
exit=0
```

Предупреждение — только `PytestDeprecationWarning` pytest-asyncio о
`asyncio_default_fixture_loop_scope`; к проверкам отношения не имеет.

Дополнительная проверка совместности с уже существующими контрактами:

```
python -m pytest tests/test_commercial_path_law13_e2e.py \
       tests/test_commercial_path_parity_01.py \
       tests/test_moderation_pricing_arch_01.py -q
-> 85 passed

python -m pytest tests/test_vote_simulation_acceptance.py \
       tests/test_shop_vote_lifecycle_adaptive.py \
       tests/test_shop_single_rule_votes.py \
       tests/test_shop_vote_native_notification.py \
       tests/test_shop_vote_identity_integration.py -q
-> 101 passed
```

## Матрица A–K

| Пункт | Тест | Итог |
| --- | --- | --- |
| A. Естественная просьба обычного участника: цель, цена, подтверждение, invoice, оплата, голосование, кик, журнал | `test_a_natural_paid_kick_full_journey` | PASS |
| B. Тот же кик через `/shop` → «Модерация» → тариф → участник → подтверждение | `test_b_paid_kick_through_shop_panel` | PASS |
| C. Эквивалентность через catalog/Mini App API: payload, effective price, describe/confirm/checkout | `test_c_mini_app_api_matches_the_same_kick_checkout` | PASS для API-контракта; rendered UI — GAP (см. ниже) |
| D. Owner bypass освобождает оплату, но не голос/исполнение/проверки | `test_d_owner_bypass_waives_payment_not_vote_or_checks` | PASS |
| E. Обычный Telegram-admin без bypass платит и проходит общий контракт | `test_e_chat_admin_pays_the_same_contract` | PASS |
| F. Намеренно бесплатный 0/явная бесплатность; free не отменяет голосование | `test_f_intentionally_free_kick_still_requires_the_vote`, `test_f_legacy_product_free_and_fixed_zero_are_real_free_regimes` | PASS |
| G. Изменение цены до окончательного подтверждения = новое согласование | `test_g_price_change_before_confirm_needs_a_fresh_agreement` | PASS |
| H. Наследование/override/disable, два чата; отсутствие цены ≠ free | `test_h_inheritance_override_disable_and_missing_price` | PASS |
| I. Вложенное платное действие в составном поручении не обходит авторизацию | `test_i_composite_task_cannot_embed_a_paid_moderation_action` | PASS на общем классификаторе/компиляторе free-task; полный запуск составного директив-раннера не входит (см. GAP) |
| J. Закрытие счёта/отказ/expiry без исполнения | `test_j_closed_refused_and_expired_invoices_do_not_execute` | PASS |
| K. Отказ голосования → фактический возврат | `test_k_vote_rejection_refunds_and_reports_no_action` | PASS |
| K. Ошибка исполнения после одобрения (цель вышла) → фактический возврат | `test_k_execution_error_after_approval_refunds_and_never_claims_applied` | PASS |
| K. Неизвестный исход Telegram при эффекте | `test_k_telegram_failure_goes_to_manual_review_not_partial_success` | PARTIAL/GAP: нет частичного успеха, но и нет автоматического возврата — `refund_attention` / ручная сверка |

## Что именно доказывается независимо

* A: preview показывает `200 ★` и кнопку «Подтвердить и оплатить»; до оплаты
  нет ни заказа, ни счёта, ни опроса, ни кика. После оплаты появляется
  `PAYMENT_CREDIT` на 200 в ledger и опрос; кик появляется только после
  голосования. Проверяется фактический `BanChatMember` + `UnbanChatMember`
  (виртуальный Telegram), финальный `DELIVERED`, `STARS_PAID`.
* B: реальный пользовательский путь `/shop` → карточка модерации → тариф,
  ответ на сообщение участника, отрисованная карточка с кнопкой
  `sp:ic:...`, подтверждение, счёт 200, затем та же оплата/голос/кик.
* C: реальный `_catalog_payload` отдаёт `kick.price_xtr = 200`;
  `POST`-путь ручной формы для модерации возвращает
  `semantic_intake_required`; `shop_describe`/`shop_confirm` создают тот же
  заказ/счёт 200, после чего оплата/голос/кик идут через общий сервис.
* D: owner preview — free, `ADMIN_BYPASS`, `actual_price_xtr=0`, без счёта и
  ledger; при этом опрос публикуется, голос обязателен, кик выполняется.
  Второй preview с ушедшим участником на confirm получает clarification и не
  создаёт второй заказ/счёт.
* E: `is_chat_admin=True` не даёт bypass: цена 200, `STARS`, счёт и оплата,
  затем общий эффект.
* F: action-level free 0 даёт `ZERO_PRICE`, счёт не выставляется, но опрос и
  кик после голосования обязательны. Отдельно проверены legacy product
  fixed 0 и legacy explicit 75; отсутствующая цена one-shot — `INVALID`, не
  free.
* G: после смены каталога 200→250 старый confirm отклоняется
  `price_changed` без заказа/счёта; `refresh_preview` показывает 250 и новый
  fingerprint; только новое подтверждение создаёт счёт 250.
* H: чат A наследует 200, чат B с override получает 50; счёт A не меняется;
  disabled-действие и отсутствующая one-shot цена не создают счёт.
* I: `free_tasks.build_steps` для composite-задачи с
  `chat_history/image_generation/moderation/kick_member` оставляет только
  свободный `get_recent_history`; `generate_image`, `moderate_message`,
  `kick_member` отфильтрованы общим `is_free_loop_tool`.
* J: отмена preview, закрытие счёта, отказ pre-checkout с неверной суммой и
  expiry не создают голос/опрос/эффект; ledger пуст.
* K (отказ голосования): `VOTE_REJECTED`, нет кика, заказ
  `REFUND_PENDING`, ledger `ADJUSTMENT.requires_refund=True`; реальный
  `TelegramRefundAPI` вызывает `RefundStarPayment`, заказ становится
  `REFUNDED`, outbox пуст.
* K (ошибка после одобрения, цель недоступна): `VOTE_FAILED`, нет кика,
  `REFUND_PENDING`, фактический возврат через тот же порт.
* K (неизвестный Telegram-исход): состояние остаётся `executing`, заказ
  переходит в `REFUND_ATTENTION`; `applied` не объявляется, автоматического
  возврата нет. Это существующая политика ручной сверки для
  недоказанного внешнего эффекта; ниже отмечено как GAP, а не как PASS
  «фактического возврата».

## GAP / непроверенное

1. **Реальный L1 не использован.** В изолированном стенде нет настроенной
   модели; семантический вход подаётся через frozen typed intent (та же
   форма, что замораживает платный UI). Intake, цены, заказ, оплата и
   исполнение — настоящие, но понимание свободной речи и выбор действия
   моделью этим прогоном не доказаны. Нужен live-семантический прогон.
2. **Mini App rendered UI.** C выполняет реальные FastAPI-функции и
   catalog payload, но не отрисовывает Mini App в браузере (кнопки, экраны,
   ошибки, narrow viewport). Требуется отдельная live/Playwright-приёмка
   витрины и окна оформления.
3. **K, неизвестный исход Telegram.** При ошибке `BanChatMember` после
   оплаты заказ остаётся `executing`/`REFUND_ATTENTION` (ручная сверка), без
   автоматического возврата и без видимого пользователю итогового
   сообщения в этом стенде. Это не частичный успех, но и не немедленный
   фактический возврат. Требуется решение владельца/продукта: считать ли
   ручную сверку достаточной «компенсацией по политике» или нужен
   автоматический возврат/уведомление для unknown-исхода.
4. **I — уровень инварианта.** Проверен общий free/paid classifier и
   компилятор шагов free-task. Полный прогон составного поручения через
   durable directive runner с попыткой вложенного moderation-шага не
   выполнялся; классификатор — тот же гейт, который использует executor.
5. **H — два чата на одном изолированном стеке.** Коммерческий resolver
   выдаёт разные scoped-каталоги для A и B; отдельные живые Telegram-сессии
   в двух чатах не поднимались. Для A/B проверен счёт, полный эффект — на A.
6. Реальные Stars, Telegram Test Server, платёжные провайдеры и production
   не задействованы; финансовые факты вводились через реальный payment
   boundary и проверялись по независимому ledger/order state.

## Сохранённые пути

* `tests/test_commercial_path_law13_e2e.py` — обязательные сценарии A–K.
* `tests/support/vote_simulation.py` — расширение существующего стенда
  (внешние отказы/возвраты и access-порт), без продуктовой логики.
* `evidence/commercial-path-law13-2026-12-11/README.md`,
  `pytest-raw.txt` — компактное evidence.

Временные probe-скрипты вне репозитория удалены. Секреты, деплой и
production-изменения не выполнялись.
