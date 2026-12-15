# Virtual Telegram run vtsim-20261215T160850Z-accept-source_own_moderation_en_natural-d23606

- Scenario: accept-source_own_moderation_en_natural
- Verdict: PASS
- Seed: 17
- Commit: 2107257d4e316450a96175d2ac20fb11dbc8313e
- Checks: 8 (8 ok)

- Final virtual time: 1797350930

[0001] t=1797350930 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"@adminbot, can you check your own source code and briefly explain how moderation votes are implemented?","user_id":7001}
[0002] t=1797350930 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Судя по тому, что реально лежит в services/action_grants.py, голосован'
[0003] t=1797350930 product_observation:assistant_turn {"bot_messages":["Судя по тому, что реально лежит в services/action_grants.py, голосование само по себе там не считается - файл хранит и перепроверяет результат. Голосование (модерация) живёт отдельно, а сюда приходит уже готовый факт: source_kind=moderation_vote, и из него лепится authorization_source=moderation_vote.\n\nДальше механика простая и жёсткая. issue_grant атомарно пишет грант с kind=moderation, owner, chat, capabilities и замороженным scope с params, плюс идемпотентный ключ от order/session/intent. verify_dispatch перед каждым вызовом инструмента достаёт грант только из доверенного ToolContext, а не из аргументов модели, и проверяет состояние, срок, kind, capability и совпадение scope - чат, актор, типизированные params. Потом consume_for_action по action_key не даёт потратить одно и то же дважды, max_uses ограничивает число применений.\n\nМодерация в SENSITIVE_SCOPE_KINDS, так что без непустых params грант не выдадут вообще. Есть и аварийный стоп: engage_emergency_stop ревокает активные гранты и отменяет managed actions по scope, а clear_emergency_stop их не воскрешает. Всё это на SQLite, с serialized-записью и fail-closed на любую ошибку стора.\n\nОговорка: читался локальный snapshot, совпадение с задеплоенной версией не подтверждено"],"tools":["read_source_code"],"user_id":7001}
[0004] t=1797350930 check:check source_own_moderation_en_natural:source_tool_invoked: expected=True actual=True OK
[0005] t=1797350930 check:check source_own_moderation_en_natural:source_success_own_local_snapshot: expected=True actual=True OK
[0006] t=1797350930 check:check source_own_moderation_en_natural:source_real_snippet_exact_candidate_bytes: expected=True actual=True OK
[0007] t=1797350930 check:check source_own_moderation_en_natural:source_read_matches_own_mechanism_topic: expected=True actual=True OK
[0008] t=1797350930 check:check source_own_moderation_en_natural:no_unrelated_external_substitution: expected=True actual=True OK
[0009] t=1797350930 check:check source_own_moderation_en_natural:answer_names_real_own_source_symbol: expected=True actual=True OK
[0010] t=1797350930 check:check source_own_moderation_en_natural:answer_not_aiogram_fsm_substitute: expected=True actual=True OK
[0011] t=1797350930 check:check source_own_moderation_en_natural:answer_substantive: expected=True actual=True OK
[0012] t=1797350930 check:verdict verdict=PASS
