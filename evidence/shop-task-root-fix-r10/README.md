# SHOP-AGENTIC-EXECUTION-01 · F1–F3

База `7a64359acf03af619c2f3d012955bc28a0f58d11`, дерево `7b7b16735868f86a6b18f556e919b750c9d1b335`. Код и проверки в том же коммите, что и этот файл.

До исправлений календарное поручение выполнилось дважды вместо трёх раз. Интервальный контроль прошёл. В обоих случаях с подменой черновика и выбором personality новый черновик оказался на предпросмотре. При отмене бесплатного и оплаченного поручений обе директивы остались активными.

```sh
# exit 1, 3 failed, 2 passed
/scratch/oc-abvenv312/bin/python -m pytest tests/test_shop_task_schedule_provenance_r7.py tests/test_shop_pending_input_plain_2026_12_12.py -k 'three_inclusive or task_replaced' -q --tb=short --show-capture=no
# exit 1, 2 failed до F2. После F2 exit 0, 2 passed до добавления третьего случая
/scratch/oc-abvenv312/bin/python -m pytest tests/test_shop_cancel_intent.py -k pending_task -q --tb=short --show-capture=no
# exit 0, 345 passed до форматирования
/scratch/oc-abvenv312/bin/python -m pytest tests/test_shop_cancel_intent.py tests/test_shop_pending_input_plain_2026_12_12.py tests/test_shop_task_schedule_provenance_r7.py tests/test_shop_personality_task_effects.py tests/test_managed_directives.py tests/test_interval_term_2026_12_04.py tests/test_shop_agentic_execution.py tests/test_schedule_calendar.py tests/test_prod_exec_followup_2026_12_04.py tests/test_shop_calendar_fix.py tests/test_shop_task_root_fix_r5.py tests/test_shop_task_root_fix_r6.py tests/test_shop_task_semantic_delay_r8.py -q --tb=short --show-capture=no
# exit 0, 9 passed, 61 deselected после форматирования
/scratch/oc-abvenv312/bin/python -m pytest tests/test_shop_cancel_intent.py tests/test_shop_pending_input_plain_2026_12_12.py tests/test_shop_task_schedule_provenance_r7.py -k 'pending_task_cancel or task_replaced or three_inclusive' -q --tb=short --show-capture=no
# exit 0
git diff --check
```

F1. Новый экземпляр DirectiveRunner на каждом слоте, ожидаемые даты вычислены независимо. В обоих расписаниях зафиксированы три вызова deliver, последний при until = expires_at. На следующей секунде дубля нет. Повторная сверка worker не меняет delivered.

F2. На входе обработчика задан структурированный план. Подтверждена остановка только выбранной директивы. В другом чате того же покупателя либо при точном выборе из двух поручений в одном чате оставшееся поручение выполнилось один раз. После сверки бесплатный заказ cancelled, оплаченный failed / refund_pending. Возврат не подтверждался.

F3. Обычное сообщение через Dispatcher и Direct с заданным ответом L1. После замены токена или изменения ревизии сохранились новый текст и стадия черновика, Writer не вызывался.

В проверках использованы изолированные хранилища и виртуальное время. Пересоздавались исполнители, процесс не перезапускался. Ответы об отмене проверены на уровне текста. Реальные модели, Telegram, Stars, отрисовка в клиенте и развёртывание не проверялись. Предупреждения окружения касались PySocks и области asyncio fixtures.
