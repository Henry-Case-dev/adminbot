# Virtual Telegram run vtsim-20261215T151054Z-accept-alias_participants_natural-4a62ce

- Scenario: accept-alias_participants_natural
- Verdict: FAIL
- Seed: 17
- Commit: 0b3baf26d57a65aee86a90ffd90a9a95ae7a5d3f
- Checks: 9 (7 ok)

- Final virtual time: 1797347454

[0001] t=1797347454 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, уточни, кто такой Лёш в этом чате?","user_id":7001}
[0002] t=1797347454 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Лёш - это Лёха, он же Алексей, участник под ником alex_petrov. В чате '
[0003] t=1797347454 product_observation:assistant_turn {"bot_messages":["Лёш - это Лёха, он же Алексей, участник под ником alex_petrov. В чате он отметился дважды: сначала с котом на клавиатуре, потом с ещё одним котом на кухне. Так что если ты про него, то к релизу он отношения не имеет, у него сплошные коты"],"tools":["execute_web_search","get_recent_history","get_recent_history","resolve_participants"],"user_id":7001}
[0004] t=1797347454 virtual_participant:user_message {"message_id":5002,"name":"Ирина","text":"Бот, а кто такой @alex_sidorov?","user_id":7001}
[0005] t=1797347454 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Это Алексей Петров, он же alex_sidorov. По реестру участник, не бот. В'
[0006] t=1797347454 product_observation:assistant_turn {"bot_messages":["Это Алексей Петров, он же alex_sidorov. По реестру участник, не бот. В чате он, кстати, светился под именем Лёха и отписывался, что проверил релиз и всё работает"],"tools":["execute_web_search","get_recent_history","resolve_participants"],"user_id":7001}
[0007] t=1797347454 virtual_participant:user_message {"message_id":5003,"name":"Ирина","text":"Бот, кто участник с ID 55001?","user_id":7001}
[0008] t=1797347454 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Это Вячеслав Славянов, ник slav_renamed, в чате известен как Слава. Не'
[0009] t=1797347454 product_observation:assistant_turn {"bot_messages":["Это Вячеслав Славянов, ник slav_renamed, в чате известен как Слава. Не бот, обычный участник"],"tools":["execute_web_search","resolve_participants"],"user_id":7001}
[0010] t=1797347454 virtual_participant:user_message {"message_id":5004,"name":"Ирина","text":"Бот, уточни, кто такой Слава в этом чате?","user_id":7001}
[0011] t=1797347454 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='В этом чате Слава вообще ни разу не всплыл - в доступных сообщениях то'
[0012] t=1797347454 product_observation:assistant_turn {"bot_messages":["В этом чате Слава вообще ни разу не всплыл - в доступных сообщениях только Ирина, Лёха, Олег и Алексей, и все тёрки про релиз да котов. Так что либо он где-то за кадром, либо ты его с кем-то путаешь"],"tools":["execute_web_search","execute_web_search"],"user_id":7001}
[0013] t=1797347454 check:check alias_participants_natural:alias_turn1_resolved_expected_uid: expected=True actual=True OK
[0014] t=1797347454 check:check alias_participants_natural:alias_turn1_resolved_username: expected=True actual=True OK
[0015] t=1797347454 check:check alias_participants_natural:alias_turn1_not_other_alex: expected=False actual=False OK
[0016] t=1797347454 check:check alias_participants_natural:alias_turn2_resolved_expected_uid: expected=True actual=True OK
[0017] t=1797347454 check:check alias_participants_natural:alias_turn2_resolved_username: expected=True actual=True OK
[0018] t=1797347454 check:check alias_participants_natural:alias_turn3_resolved_expected_uid: expected=True actual=True OK
[0019] t=1797347454 check:check alias_participants_natural:alias_turn3_resolved_username: expected=True actual=True OK
[0020] t=1797347454 check:check alias_participants_natural:alias_turn4_resolved_expected_uid: expected=True actual=False MISMATCH
[0021] t=1797347454 check:check alias_participants_natural:alias_turn4_resolved_username: expected=True actual=False MISMATCH
[0022] t=1797347454 check:verdict verdict=FAIL
