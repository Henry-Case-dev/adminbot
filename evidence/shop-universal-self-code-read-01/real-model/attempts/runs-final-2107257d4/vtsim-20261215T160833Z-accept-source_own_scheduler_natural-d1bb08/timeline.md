# Virtual Telegram run vtsim-20261215T160833Z-accept-source_own_scheduler_natural-d1bb08

- Scenario: accept-source_own_scheduler_natural
- Verdict: PASS
- Seed: 17
- Commit: 2107257d4e316450a96175d2ac20fb11dbc8313e
- Checks: 8 (8 ok)

- Final virtual time: 1797350913

[0001] t=1797350913 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, как в твоём коде устроены планировщик и очередь отложенных задач? Посмотри исходники и коротко объясни.","user_id":7001}
[0002] t=1797350913 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='В коде это не отдельный бодрый воркер с очередью, а тонкий адаптер <co'
[0003] t=1797350913 product_observation:assistant_turn {"bot_messages":["В коде это не отдельный бодрый воркер с очередью, а тонкий адаптер <code>services/free_tasks.py</code> поверх уже существующего durable-рантайма директив (<code>managed_directives</code>): сам модуль ничего не исполняет и второго планировщика не заводит - прямо так и написано в шапке файла.\n\nПланировщик там общий на всю систему: <code>start_scheduler(worker_id=&quot;directive-scheduler&quot;)</code> в <code>bot.py</code>, а <code>free_tasks</code> только кладёт задачу в тот же стор/исполнитель. Отложенная задача - это строка директивы со статусом и полем <code>next_due_at</code>, а не объект в памяти. Триггер выбирается в <code>_trigger_and_limits</code>: повторяющаяся превращается в <code>interval</code> с <code>every_seconds</code>, а <code>repeat</code> становится бюджетом <code>max_runs</code> (без него - бесконечно, пока не отменят), разовая - в <code>at</code> с конкретным <code>due</code>.\n\nОтложенность решается сравнением времени: <code>is_immediate = not recurring and due &lt;= now</code>. Если срок в будущем, <code>submit_plan</code> возвращает <code>DEFERRED</code> и Writer может сразу квитнуть, а исполнение потом подхватывает фоновый <code>claim_due</code>. Немедленные, наоборот, создаются в той же INSERT-транзакции уже залоченными под текущий воркер, чтобы фоновый цикл не спиздил строку между созданием и запуском; если процесс сдохнет - лиз истечёт и сработает обычное восстановление.\n\nИдемпотентность держится на <code>_stable_key</code>: хеш от chat_id, message_id, текста, срока и целей, так что повтор того же хода не плодит дубликат, а правка задачи даёт новый ключ.\n\nОтмена идёт через <code>cancel_directive</code> с CAS по generation - параллельный тик либо успевает раньше, либо получает отказ. Причём если модель не назвала конкретную цель, а живая строка одна, её всё равно не отменяют вслепую: сначала уточнение, потому что человек мог спрашивать про уже закрытую задачу.\n\nВнутри исполнения есть ещё durable-очередь <code>task_jobs</code> (<code>TaskJobStore</code>) с <code>queued → running → terminal</code>, heartbeat и watchdog - вот это уже настоящая очередь задач, а не отложек"],"tools":["read_source_code"],"user_id":7001}
[0004] t=1797350913 check:check source_own_scheduler_natural:source_tool_invoked: expected=True actual=True OK
[0005] t=1797350913 check:check source_own_scheduler_natural:source_success_own_local_snapshot: expected=True actual=True OK
[0006] t=1797350913 check:check source_own_scheduler_natural:source_real_snippet_exact_candidate_bytes: expected=True actual=True OK
[0007] t=1797350913 check:check source_own_scheduler_natural:source_read_matches_own_mechanism_topic: expected=True actual=True OK
[0008] t=1797350913 check:check source_own_scheduler_natural:no_unrelated_external_substitution: expected=True actual=True OK
[0009] t=1797350913 check:check source_own_scheduler_natural:answer_names_real_own_source_symbol: expected=True actual=True OK
[0010] t=1797350913 check:check source_own_scheduler_natural:answer_not_aiogram_fsm_substitute: expected=True actual=True OK
[0011] t=1797350913 check:check source_own_scheduler_natural:answer_substantive: expected=True actual=True OK
[0012] t=1797350913 check:verdict verdict=PASS
