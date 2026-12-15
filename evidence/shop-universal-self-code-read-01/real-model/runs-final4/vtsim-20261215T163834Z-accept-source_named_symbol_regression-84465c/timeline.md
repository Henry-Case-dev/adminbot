# Virtual Telegram run vtsim-20261215T163834Z-accept-source_named_symbol_regression-84465c

- Scenario: accept-source_named_symbol_regression
- Verdict: PASS
- Seed: 17
- Commit: f953ffcbe008258bd639eff571acd6a76c7ac1d5
- Checks: 10 (10 ok)

- Final virtual time: 1797352714

[0001] t=1797352714 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, посмотри в своём коде функцию save_smart_message и коротко объясни, что она делает","user_id":7001}
[0002] t=1797352714 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Она вставляет сообщение чата в таблицу smart_messages и заодно кладёт '
[0003] t=1797352714 product_observation:assistant_turn {"bot_messages":["Она вставляет сообщение чата в таблицу smart_messages и заодно кладёт текст в FTS-индекс, чтобы потом по нему искалось. Возвращает id новой строки.\n\nМетаданные тоже пишет: tg_message_id для reply-цепочек, forward-источник, origin-блок, thread_id, media_group_id, поля цитаты. Если user_id не пустой - дёргает touch_user_meta, но в fail-open, сбой этого шага сохранение не роняет.\n\nВ конце коммит. Отдельно от неё есть save_smart_message_identity - та уже get-or-*** по (chat_id, tg_message_id), чтобы повторное наблюдение того же сообщения не плодило дубли, а правка шла версией"],"tools":["read_source_code"],"user_id":7001}
[0004] t=1797352714 check:check source_named_symbol_regression:source_tool_invoked: expected=True actual=True OK
[0005] t=1797352714 check:check source_named_symbol_regression:source_success_own_local_snapshot: expected=True actual=True OK
[0006] t=1797352714 check:check source_named_symbol_regression:source_real_snippet_exact_candidate_bytes: expected=True actual=True OK
[0007] t=1797352714 check:check source_named_symbol_regression:source_read_matches_own_mechanism_topic: expected=True actual=True OK
[0008] t=1797352714 check:check source_named_symbol_regression:no_unrelated_external_substitution: expected=True actual=True OK
[0009] t=1797352714 check:check source_named_symbol_regression:answer_names_real_own_source_symbol: expected=True actual=True OK
[0010] t=1797352714 check:check source_named_symbol_regression:answer_not_aiogram_fsm_substitute: expected=True actual=True OK
[0011] t=1797352714 check:check source_named_symbol_regression:answer_substantive: expected=True actual=True OK
[0012] t=1797352714 check:check source_named_symbol_regression:named_symbol_path_is_services_database: expected=True actual=True OK
[0013] t=1797352714 check:check source_named_symbol_regression:named_symbol_answer_describes_table_or_save: expected=True actual=True OK
[0014] t=1797352714 check:verdict verdict=PASS
