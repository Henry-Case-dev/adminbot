# Virtual Telegram run vtsim-20261215T160917Z-accept-source_named_symbol_regression-2ff44e

- Scenario: accept-source_named_symbol_regression
- Verdict: PASS
- Seed: 17
- Commit: 2107257d4e316450a96175d2ac20fb11dbc8313e
- Checks: 10 (10 ok)

- Final virtual time: 1797350957

[0001] t=1797350957 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, посмотри в своём коде функцию save_smart_message и коротко объясни, что она делает","user_id":7001}
[0002] t=1797350957 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Это внутренний метод базы, который пихает сообщение чата в таблицу sma'
[0003] t=1797350957 product_observation:assistant_turn {"bot_messages":["Это внутренний метод базы, который пихает сообщение чата в таблицу smart_messages: user_id, chat_id, текст, reply_to_id, timestamp, тип медиа, имя автора, флаги пересылки и кучу опциональных полей вроде origin-блока, thread_id, media_group_id и метаданных цитаты. Если текст непустой, он ещё и закидывает его в FTS-индекс smart_messages_fts, чтобы потом по нему искалось. Плюс дёргает touch_user_meta по автору - обновляет счётчик сообщений и last_seen, причём fail-open, сбой этого шага сохранение не роняет. Возвращает id новой строки\n\nПо сути просто дешёвая запись сырья в корпус и поисковый индекс, без всякой дедупликации: повторный вызов на том же сообщении сделает вторую строку. Для канонического get-or-*** с версиями есть отдельный save_smart_message_identity"],"tools":["read_source_code"],"user_id":7001}
[0004] t=1797350957 check:check source_named_symbol_regression:source_tool_invoked: expected=True actual=True OK
[0005] t=1797350957 check:check source_named_symbol_regression:source_success_own_local_snapshot: expected=True actual=True OK
[0006] t=1797350957 check:check source_named_symbol_regression:source_real_snippet_exact_candidate_bytes: expected=True actual=True OK
[0007] t=1797350957 check:check source_named_symbol_regression:source_read_matches_own_mechanism_topic: expected=True actual=True OK
[0008] t=1797350957 check:check source_named_symbol_regression:no_unrelated_external_substitution: expected=True actual=True OK
[0009] t=1797350957 check:check source_named_symbol_regression:answer_names_real_own_source_symbol: expected=True actual=True OK
[0010] t=1797350957 check:check source_named_symbol_regression:answer_not_aiogram_fsm_substitute: expected=True actual=True OK
[0011] t=1797350957 check:check source_named_symbol_regression:answer_substantive: expected=True actual=True OK
[0012] t=1797350957 check:check source_named_symbol_regression:named_symbol_path_is_services_database: expected=True actual=True OK
[0013] t=1797350957 check:check source_named_symbol_regression:named_symbol_answer_describes_table_or_save: expected=True actual=True OK
[0014] t=1797350957 check:verdict verdict=PASS
