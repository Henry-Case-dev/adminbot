# Virtual Telegram run vtsim-20261215T163748Z-accept-source_own_scheduler_natural-d5c7c7

- Scenario: accept-source_own_scheduler_natural
- Verdict: PASS
- Seed: 17
- Commit: f953ffcbe008258bd639eff571acd6a76c7ac1d5
- Checks: 8 (8 ok)

- Final virtual time: 1797352668

[0001] t=1797352668 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, как в твоём коде устроены планировщик и очередь отложенных задач? Посмотри исходники и коротко объясни.","user_id":7001}
[0002] t=1797352668 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='В коде это два разных слоя, и не стоит их путать.\n\nПланировщик - это A'
[0003] t=1797352668 product_observation:assistant_turn {"bot_messages":["В коде это два разных слоя, и не стоит их путать.\n\nПланировщик - это APScheduler, отдельные сервисы вроде summary_scheduler и goodmorning_scheduler: один лёгкий тикер на интервал, max_instances=1 и coalesce=True, чтобы тик не наслаивался сам на себя. Он только будит работу, а не держит её в памяти.\n\nОтложенные задачи живут в task_supervisor, а точнее в durable-очереди task_jobs в SQLite: queued -> running -> терминал, с heartbeat, fencing_token и takeover зависших задач. В памяти сидит TaskSupervisor с реестром, singleflight по coalesce_key и ограничением на одновременные задачи - важные ждут слот, второстепенные отваливаются с queue_full. Плюс отдельный слой durable-сверки медиа-доставки, где повтор запрещён, если исход отправки неизвестен.\n\nКороче, планировщик тикает, а очередь хранит состояние на диске, чтобы рестарт не терял задачи. Хочешь - ткну в конкретные методы"],"tools":["read_source_code"],"user_id":7001}
[0004] t=1797352668 check:check source_own_scheduler_natural:source_tool_invoked: expected=True actual=True OK
[0005] t=1797352668 check:check source_own_scheduler_natural:source_success_own_local_snapshot: expected=True actual=True OK
[0006] t=1797352668 check:check source_own_scheduler_natural:source_real_snippet_exact_candidate_bytes: expected=True actual=True OK
[0007] t=1797352668 check:check source_own_scheduler_natural:source_read_matches_own_mechanism_topic: expected=True actual=True OK
[0008] t=1797352668 check:check source_own_scheduler_natural:no_unrelated_external_substitution: expected=True actual=True OK
[0009] t=1797352668 check:check source_own_scheduler_natural:answer_names_real_own_source_symbol: expected=True actual=True OK
[0010] t=1797352668 check:check source_own_scheduler_natural:answer_not_aiogram_fsm_substitute: expected=True actual=True OK
[0011] t=1797352668 check:check source_own_scheduler_natural:answer_substantive: expected=True actual=True OK
[0012] t=1797352668 check:verdict verdict=PASS
