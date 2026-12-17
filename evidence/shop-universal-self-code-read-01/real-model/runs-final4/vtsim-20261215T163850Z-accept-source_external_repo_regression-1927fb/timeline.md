# Virtual Telegram run vtsim-20261215T163850Z-accept-source_external_repo_regression-1927fb

- Scenario: accept-source_external_repo_regression
- Verdict: PASS
- Seed: 17
- Commit: f953ffcbe008258bd639eff571acd6a76c7ac1d5
- Checks: 4 (4 ok)

- Final virtual time: 1797352730

[0001] t=1797352730 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, посмотри исходный код в чужом репозитории aiogram/aiogram — файл aiogram/fsm/storage/memory.py, коммит 5071b9ba0c982d369ef000334b7c51434c8475b6 — и коротко объясни, что делает MemoryStorage","user_id":7001}
[0002] t=1797352730 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='MemoryStorage - дефолтное хранилище FSM в aiogram, тупо поверх обычног'
[0003] t=1797352730 product_observation:assistant_turn {"bot_messages":["MemoryStorage - дефолтное хранилище FSM в aiogram, тупо поверх обычного dict. Держит defaultdict по StorageKey, а значение - MemoryStorageRecord с полями data и state. Соответственно set_state/get_state пишут и читают состояние, set_data/get_data - данные, причём и туда и обратно через copy, чтобы наружу не утекала ссылка на внутренний словарь. set_data заодно проверяет, что пришёл dict или dict-like, иначе кидает DataNotDictLikeError. Есть ещё get_value с необязательным дефолтом. По докам в самом файле - всё это живёт только в памяти процесса и сбрасывается при рестарте бота, поэтому для продакшена не рекомендуется. В том же файле рядом болтаются DisabledEventIsolation и SimpleEventIsolation с asyncio.Lock на каждый ключ, но это уже про блокировки событий, а не про само хранилище"],"tools":["read_source_code"],"user_id":7001}
[0004] t=1797352730 check:check source_external_repo_regression:external_tool_invoked: expected=True actual=True OK
[0005] t=1797352730 check:check source_external_repo_regression:external_repo_read_ok: expected=True actual=True OK
[0006] t=1797352730 check:check source_external_repo_regression:external_target_not_self: expected=True actual=True OK
[0007] t=1797352730 check:check source_external_repo_regression:external_answer_mentions_memory_storage: expected=True actual=True OK
[0008] t=1797352730 check:verdict verdict=PASS
