# Virtual Telegram run vtsim-20261214T144247Z-owner-natural-unban-focused-5c632b

- Scenario: owner-natural-unban-focused
- Verdict: PASS
- Seed: 91
- Commit: bf73c1becca6b596aa29f2162d7d90a466c7ce50
- Checks: 0 (0 ok)

- Final virtual time: 1797304369

[0001] t=1797259367 virtual_participant:user_message {"message_id":5001,"name":"Владелец","text":"Бот, забань U11 навсегда","user_id":5885953495}
[0002] t=1797259367 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0003] t=1797259367 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Забанить @u11 бессрочно?\n\nБесплатно. Решает голосование.'
[0004] t=1797259367 executor:preview_recorded {"capability":"ban","case":"focus_ban_indefinite","duration":null,"owner_privilege":true,"price":0,"state":"preview","target":7001}
[0005] t=1797259367 virtual_participant:button_pressed {"data":"sp:ic:592d1b16:b8037f8b5ed1","message_id":1001,"user_id":5885953495}
[0006] t=1797259367 virtual_telegram:poll_created poll=poll-1 msg=1002 open_period=43200 closes_at=1797302567
[0007] t=1797259367 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1002}
[0008] t=1797259367 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0009] t=1797259367 virtual_telegram:ballot user=7401 poll=poll-1 options=[0]
[0010] t=1797259367 virtual_telegram:ballot user=7402 poll=poll-1 options=[0]
[0011] t=1797259367 virtual_telegram:ballot user=7403 poll=poll-1 options=[0]
[0012] t=1797302568 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797302567 total=3
[0013] t=1797302568 virtual_telegram:poll_stopped {"closed_at":1797302568,"message_id":1002,"poll_id":"poll-1","total":3}
[0014] t=1797302568 virtual_telegram:ban_applied user=7001 status=kicked until_date=0
[0015] t=1797302568 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=1002 text='<b>Цель:</b> U11 (#7001) - <b>бессрочный бан</b>. Голосование: <b>за 3'
[0016] t=1797302568 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1003}
[0017] t=1797302568 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1002}
[0018] t=1797302568 virtual_participant:user_message {"message_id":5002,"name":"Владелец","text":"Бот, замуть U11 на 10 минут","user_id":5885953495}
[0019] t=1797302568 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0020] t=1797302568 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=5002 text='Этот участник сейчас не в чате. Ты назвал: «U11». Или ответь на его со'
[0021] t=1797302568 virtual_participant:button_pressed {"data":"sp:ix:f47cf5fb","message_id":1005,"user_id":5885953495}
[0022] t=1797302568 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1005}
[0023] t=1797302568 virtual_participant:user_message {"message_id":5003,"name":"Владелец","text":"Бот, разбань U11","user_id":5885953495}
[0024] t=1797302568 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0025] t=1797302568 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=5003 text='Разбанить @u11?\n\nБесплатно. Решает голосование.'
[0026] t=1797302568 executor:preview_recorded {"capability":"unban","case":"focus_unban","duration":null,"owner_privilege":true,"price":0,"state":"preview","target":7001}
[0027] t=1797302568 virtual_participant:button_pressed {"data":"sp:ic:1ed3f075:97bd518d428c","message_id":1006,"user_id":5885953495}
[0028] t=1797302568 virtual_telegram:poll_created poll=poll-2 msg=1007 open_period=1800 closes_at=1797304368
[0029] t=1797302568 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1007}
[0030] t=1797302568 virtual_telegram:message_sent chat=-1005778012842 msg=1008 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0031] t=1797302568 virtual_telegram:ballot user=7401 poll=poll-2 options=[0]
[0032] t=1797302568 virtual_telegram:ballot user=7402 poll=poll-2 options=[0]
[0033] t=1797302568 virtual_telegram:ballot user=7403 poll=poll-2 options=[0]
[0034] t=1797304369 virtual_telegram:poll_closed_by_timer poll=poll-2 closed_at=1797304368 total=3
[0035] t=1797304369 virtual_telegram:poll_stopped {"closed_at":1797304369,"message_id":1007,"poll_id":"poll-2","total":3}
[0036] t=1797304369 virtual_telegram:unban_applied user=7001 status=member until_date=0
[0037] t=1797304369 virtual_telegram:message_sent chat=-1005778012842 msg=1009 reply_to=1007 text='<b>U11</b> разбанен - голосование прошло <b>за 3, против 0</b>, эффект'
[0038] t=1797304369 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1008}
[0039] t=1797304369 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1007}
[0040] t=1797304369 virtual_participant:user_message {"message_id":5004,"name":"Владелец","text":"Бот, что с U11?","user_id":5885953495}
[0041] t=1797304369 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0042] t=1797304369 virtual_telegram:message_sent chat=-1005778012842 msg=1010 reply_to=None text='Забанили бессрочно, потом тут же разбанили - оба голосования 3:0, оба '
[0043] t=1797304369 check:verdict verdict=PASS
