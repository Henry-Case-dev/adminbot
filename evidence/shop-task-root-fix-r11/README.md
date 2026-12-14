# SHOP-AGENTIC-EXECUTION-01 R11

База `9a064ea54d96245d7a844d0a37a6bfcee1141078`. Код, тесты и журналы в одном коммите. Условия владельца из `plans/owner_inputs/2026-12-04-agentic-execution.md` требуют сохранять срок и прекращать действия после отмены.

На базе первый вариант теста дал три сбоя. Обе проверки календаря получили `[1797249604.0, 1797336004.25]`, в обычном режиме отсутствовала третья отправка. В контроле с опозданием не совпало время первых двух отправок. При сбое чтения одного из двух поручений бот сообщил «Поручение остановлено.» и отменил соседнее поручение. После исправления добавлены проверки адресной отмены при сбое и недоступности списка заказов.

`scenarios.txt` содержит время отправок и ответы. Работает цикл `start_scheduler` со штатным интервалом и исполнителем `build_tool_executor`. Проверка двигает виртуальные часы на запрошенную длительность ожидания, пропускает тихие часы между днями и перезапускает планировщик за секунду до конца. Отправки приняты `VirtualTelegramSession`. В контроле при пробуждении на секунду позже срока последняя отправка запрещена. Повторный старт проверяет отсутствие дублей. Перезапуска процесса, проверки под нагрузкой и гарантий своевременного исполнения при блокировке цикла нет. Изменение учитывает задания, уже записанные к моменту расчёта ожидания.

Отмена проверена со структурированным планом после L1 и `FakeMessage`. После восстановления чтения без цели запрошено уточнение. Чужой пользователь и другой чат не изменили поручение. После адресной отмены сверка установила `failed / refund_pending`, второе поручение осталось активным и оплаченным. Возврат не подтверждался. В `transcript-320.png` и `transcript-1280.png` показаны три пары реплик одного покупателя из `scenarios.txt` в `tools.virtual_sim_viewer.render.render_item` со штатными стилями через Chromium. Переносы читаемы, горизонтальной прокрутки нет. В подписях симулятора отсутствуют глифы эмодзи. Реальные модели, Telegram, Stars и деплой не использовались.

```sh
export PYTHONDONTWRITEBYTECODE=1
/scratch/oc-abvenv312/bin/python -m pytest tests/test_shop_task_scheduler_cancel_r11.py -p no:cacheprovider -q --tb=short -s
/scratch/oc-abvenv312/bin/python -m pytest tests/test_shop_task_scheduler_cancel_r11.py tests/test_shop_cancel_intent.py tests/test_shop_pending_input_plain_2026_12_12.py tests/test_shop_task_schedule_provenance_r7.py tests/test_shop_personality_task_effects.py tests/test_managed_directives.py tests/test_interval_term_2026_12_04.py tests/test_shop_agentic_execution.py tests/test_schedule_calendar.py tests/test_prod_exec_followup_2026_12_04.py tests/test_shop_calendar_fix.py tests/test_shop_task_root_fix_r5.py tests/test_shop_task_root_fix_r6.py tests/test_shop_task_semantic_delay_r8.py -p no:cacheprovider -q --tb=short --show-capture=no
```
