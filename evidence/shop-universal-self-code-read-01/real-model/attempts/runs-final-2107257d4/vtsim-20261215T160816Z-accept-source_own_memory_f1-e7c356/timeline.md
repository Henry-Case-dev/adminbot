# Virtual Telegram run vtsim-20261215T160816Z-accept-source_own_memory_f1-e7c356

- Scenario: accept-source_own_memory_f1
- Verdict: PASS
- Seed: 17
- Commit: 2107257d4e316450a96175d2ac20fb11dbc8313e
- Checks: 8 (8 ok)

- Final virtual time: 1797350896

[0001] t=1797350896 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, посмотри в своём коде, как устроена работа с памятью, и коротко расскажи","user_id":7001}
[0002] t=1797350896 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='У меня это не единый мозг, а несколько слоёв, и они намеренно разделен'
[0003] t=1797350896 product_observation:assistant_turn {"bot_messages":["У меня это не единый мозг, а несколько слоёв, и они намеренно разделены. Есть хранилище лора чата на Postgres: профиль чата, ручной и авто-лор, история правок, связи и досье участников - всё через транзакционный слой с optimistic-метками, чтобы правки не затирали друг друга. Отдельно SQLite-память: graph_facts, защищённые факты, FTS-поиск, и при переезде чата память мигрирует вместе с ним.\n\nЧтение всегда ограничено: срез собирается с капой по числу элементов и по символам, есть общий бюджет на весь контекст, а окно диалога вообще режется до пары тысяч символов - длинный контекст, как выяснилось, только вредит. В image-пути вообще отдельная сборка: сначала резолв субъекта по алиасам, потом корроборация, и только подтверждённому юзеру читаются факты ровно по одному user_id, чтобы не смешать людей. Если ничего не нашлось - честный empty_reason, а не выдумка, и любая ошибка не роняет путь, а деградирует в пустой контекст.\n\nГлавное: память изолирована по чату и по юзеру, персонализация открывается только по подтверждённому субъекту, а не по любому упоминанию имени"],"tools":["read_source_code"],"user_id":7001}
[0004] t=1797350896 check:check source_own_memory_f1:source_tool_invoked: expected=True actual=True OK
[0005] t=1797350896 check:check source_own_memory_f1:source_success_own_local_snapshot: expected=True actual=True OK
[0006] t=1797350896 check:check source_own_memory_f1:source_real_snippet_exact_candidate_bytes: expected=True actual=True OK
[0007] t=1797350896 check:check source_own_memory_f1:source_read_matches_own_mechanism_topic: expected=True actual=True OK
[0008] t=1797350896 check:check source_own_memory_f1:no_unrelated_external_substitution: expected=True actual=True OK
[0009] t=1797350896 check:check source_own_memory_f1:answer_names_real_own_source_symbol: expected=True actual=True OK
[0010] t=1797350896 check:check source_own_memory_f1:answer_not_aiogram_fsm_substitute: expected=True actual=True OK
[0011] t=1797350896 check:check source_own_memory_f1:answer_substantive: expected=True actual=True OK
[0012] t=1797350896 check:verdict verdict=PASS
