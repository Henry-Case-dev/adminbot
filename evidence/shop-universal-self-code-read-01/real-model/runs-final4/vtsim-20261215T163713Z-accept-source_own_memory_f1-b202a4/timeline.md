# Virtual Telegram run vtsim-20261215T163713Z-accept-source_own_memory_f1-b202a4

- Scenario: accept-source_own_memory_f1
- Verdict: PASS
- Seed: 17
- Commit: f953ffcbe008258bd639eff571acd6a76c7ac1d5
- Checks: 8 (8 ok)

- Final virtual time: 1797352633

[0001] t=1797352633 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, посмотри в своём коде, как устроена работа с памятью, и коротко расскажи","user_id":7001}
[0002] t=1797352633 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Память размазана по нескольким слоям, и это, блять, не один общий стог'
[0003] t=1797352633 product_observation:assistant_turn {"bot_messages":["Память размазана по нескольким слоям, и это, блять, не один общий стог сена.\n\nХранение: факты о людях лежат в базе, привязаны к <code>user_id</code> и читаются строго по одному человеку - изоляция на уровне запроса, чужое не подмешивается. Плюс досье-портрет отдельным куском как невизуальный контекст.\n\nСрез: когда фактов нет, идёт ленивый ограниченный срез из RAG и сообщений, режется по числу элементов и по символам, а сверху общий потолок на всю портянку (там в коде дефолт 4000 знаков). То есть память тупо обрезается, а не льётся в промпт целиком.\n\nРезолв субъекта: сначала алиасы и кандидаты, и персонализация открывается только через корроборационный шлюз - личность, рекорд, объект. Несколько совпадений по имени - уточняй, о ком речь.\n\nВсё это fail-open: любая ошибка не роняет путь, просто отдаёт честную причину пустоты вместо выдумки"],"tools":["read_source_code"],"user_id":7001}
[0004] t=1797352633 check:check source_own_memory_f1:source_tool_invoked: expected=True actual=True OK
[0005] t=1797352633 check:check source_own_memory_f1:source_success_own_local_snapshot: expected=True actual=True OK
[0006] t=1797352633 check:check source_own_memory_f1:source_real_snippet_exact_candidate_bytes: expected=True actual=True OK
[0007] t=1797352633 check:check source_own_memory_f1:source_read_matches_own_mechanism_topic: expected=True actual=True OK
[0008] t=1797352633 check:check source_own_memory_f1:no_unrelated_external_substitution: expected=True actual=True OK
[0009] t=1797352633 check:check source_own_memory_f1:answer_names_real_own_source_symbol: expected=True actual=True OK
[0010] t=1797352633 check:check source_own_memory_f1:answer_not_aiogram_fsm_substitute: expected=True actual=True OK
[0011] t=1797352633 check:check source_own_memory_f1:answer_substantive: expected=True actual=True OK
[0012] t=1797352633 check:verdict verdict=PASS
