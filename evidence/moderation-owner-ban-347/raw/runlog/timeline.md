# Virtual Telegram run vtsim-20261214T124437Z-owner-natural-ban-full-725f08

- Scenario: owner-natural-ban-full
- Verdict: PASS
- Seed: 88
- Commit: 6bc4810a8fa164d9918e99126fc8a754851b3302
- Checks: 0 (0 ok)

- Final virtual time: 1797298481

[0001] t=1797252277 virtual_participant:user_message {"message_id":5001,"name":"Владелец","text":"Бот, забань U11 на час","user_id":5885953495}
[0002] t=1797252277 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0003] t=1797252277 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Забанить @u11 на 1 час?\n\nБесплатно. Решает голосование.'
[0004] t=1797252277 executor:preview_recorded {"capability":"ban","case":"owner_ban_1h","duration":3600,"owner_privilege":true,"price":0,"state":"preview","target":7001}
[0005] t=1797252277 virtual_participant:button_pressed {"data":"sp:ic:40b0838e:fcfb34fd58a2","message_id":1001,"user_id":5885953495}
[0006] t=1797252277 virtual_telegram:poll_created poll=poll-1 msg=1002 open_period=1800 closes_at=1797254077
[0007] t=1797252277 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1002}
[0008] t=1797252277 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0009] t=1797252277 virtual_telegram:ballot user=7401 poll=poll-1 options=[0]
[0010] t=1797252277 virtual_telegram:ballot user=7402 poll=poll-1 options=[0]
[0011] t=1797252277 virtual_telegram:ballot user=7403 poll=poll-1 options=[0]
[0012] t=1797254078 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797254077 total=3
[0013] t=1797254078 virtual_telegram:poll_stopped {"closed_at":1797254078,"message_id":1002,"poll_id":"poll-1","total":3}
[0014] t=1797254078 virtual_telegram:ban_applied user=7001 status=kicked until_date=1797257678
[0015] t=1797254078 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=1002 text='<b>U11 (#7001)</b> отправляется в бан на <b>1 час</b> - голосование за'
[0016] t=1797254078 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1003}
[0017] t=1797254078 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1002}
[0018] t=1797254078 virtual_participant:user_message {"message_id":5002,"name":"Владелец","text":"Бот, что с U11?","user_id":5885953495}
[0019] t=1797254078 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0020] t=1797254078 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=None text='Сидит в бане до 19:14 по местному, осталось около часа'
[0021] t=1797254078 virtual_participant:user_message {"message_id":5003,"name":"Владелец","reply_to":1004,"text":"кто сейчас забанен?","user_id":5885953495}
[0022] t=1797254078 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0023] t=1797254078 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=None text='U11, до 19:14 по местному'
[0024] t=1797254078 virtual_participant:user_message {"message_id":5004,"name":"Владелец","text":"Бот, забань @u12 навсегда","user_id":5885953495}
[0025] t=1797254078 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0026] t=1797254078 virtual_telegram:message_sent chat=-1005778012842 msg=1007 reply_to=5004 text='Забанить @u12 бессрочно?\n\nБесплатно. Решает голосование.'
[0027] t=1797254078 executor:preview_recorded {"capability":"ban","case":"owner_ban_indefinite","duration":null,"owner_privilege":true,"price":0,"state":"preview","target":7002}
[0028] t=1797254078 virtual_participant:button_pressed {"data":"sp:ic:8a299a2d:c0062d5a8c8c","message_id":1007,"user_id":5885953495}
[0029] t=1797254078 virtual_telegram:poll_created poll=poll-2 msg=1008 open_period=43200 closes_at=1797297278
[0030] t=1797254078 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1008}
[0031] t=1797254078 virtual_telegram:message_sent chat=-1005778012842 msg=1009 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0032] t=1797254078 virtual_telegram:ballot user=7401 poll=poll-2 options=[0]
[0033] t=1797254078 virtual_telegram:ballot user=7402 poll=poll-2 options=[0]
[0034] t=1797254078 virtual_telegram:ballot user=7403 poll=poll-2 options=[0]
[0035] t=1797297279 virtual_telegram:poll_closed_by_timer poll=poll-2 closed_at=1797297278 total=3
[0036] t=1797297279 virtual_telegram:poll_stopped {"closed_at":1797297279,"message_id":1008,"poll_id":"poll-2","total":3}
[0037] t=1797297279 virtual_telegram:ban_applied user=7002 status=kicked until_date=0
[0038] t=1797297279 virtual_telegram:message_sent chat=-1005778012842 msg=1010 reply_to=1008 text='<b>U12 (#7002)</b> отправляется в <b>бессрочный бан</b> - <b>за 3, про'
[0039] t=1797297279 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1009}
[0040] t=1797297279 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1008}
[0041] t=1797297279 virtual_participant:user_message {"message_id":5005,"name":"Владелец","text":"Бот, кто сейчас забанен?","user_id":5885953495}
[0042] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0043] t=1797297279 virtual_telegram:message_sent chat=-1005778012842 msg=1011 reply_to=None text='По журналу сейчас двое: U11 сидит на час до 19:14 по местному, а U12 у'
[0044] t=1797297279 scenario:process_restart {"virtual_time":1797297279}
[0045] t=1797297279 virtual_participant:user_message {"message_id":5001,"name":"Владелец","text":"Бот, что с U11?","user_id":5885953495}
[0046] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0047] t=1797297279 virtual_telegram:message_sent chat=-1005778012842 msg=1012 reply_to=None text='U11 в бане на час, до 19:14 по местному, осталось около часа'
[0048] t=1797297279 virtual_participant:user_message {"message_id":5002,"name":"Владелец","text":"Бот, что с U12?","user_id":5885953495}
[0049] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0050] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0051] t=1797297279 virtual_telegram:message_sent chat=-1005778012842 msg=1013 reply_to=None text='U12 улетел в бессрочный бан, голосование было 3-0, эффект уже применил'
[0052] t=1797297279 virtual_participant:user_message {"message_id":5003,"name":"Владелец","text":"Бот, кто сейчас забанен?","user_id":5885953495}
[0053] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0054] t=1797297279 virtual_telegram:message_sent chat=-1005778012842 msg=1014 reply_to=None text='U11 сидит на час до 19:14 по местному, а U12 улетел бессрочно'
[0055] t=1797297279 virtual_participant:user_message {"message_id":5004,"name":"Владелец","text":"Бот, забань на час","user_id":5885953495}
[0056] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0057] t=1797297279 virtual_telegram:message_sent chat=-1005778012842 msg=1015 reply_to=5004 text='Какой у него ник в чате? Напиши @username, имя или ID — или ответь на '
[0058] t=1797297279 virtual_participant:user_message {"message_id":5005,"name":"Владелец","text":"7006","user_id":5885953495}
[0059] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0060] t=1797297279 virtual_participant:user_message {"message_id":5006,"name":"Владелец","reply_to":1015,"text":"7006","user_id":5885953495}
[0061] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0062] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0063] t=1797297279 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1015}
[0064] t=1797297279 virtual_telegram:message_sent chat=-1005778012842 msg=1016 reply_to=5006 text='Забанить @u16 на 1 час?\n\nБесплатно. Решает голосование.'
[0065] t=1797297279 virtual_participant:button_pressed {"data":"sp:ix:9415ddeb","message_id":1016,"user_id":5885953495}
[0066] t=1797297279 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1016}
[0067] t=1797297279 virtual_participant:user_message {"message_id":5007,"name":"Владелец","text":"Бот, забань Тони на час","user_id":5885953495}
[0068] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0069] t=1797297279 virtual_telegram:message_sent chat=-1005778012842 msg=1017 reply_to=5007 text='Какой у него ник в чате? Напиши @username, имя или ID — или ответь на '
[0070] t=1797297279 virtual_participant:button_pressed {"data":"sp:ix:79dcd3a7","message_id":1017,"user_id":5885953495}
[0071] t=1797297279 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1017}
[0072] t=1797297279 virtual_participant:user_message {"message_id":5008,"name":"Владелец","text":"Бот, забань @u20 на час","user_id":5885953495}
[0073] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0074] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0075] t=1797297279 virtual_telegram:message_sent chat=-1005778012842 msg=1018 reply_to=5008 text='Этот участник сейчас не в чате. Ты назвал: «@u20». Или ответь на его с'
[0076] t=1797297279 virtual_participant:button_pressed {"data":"sp:ix:56c816da","message_id":1018,"user_id":5885953495}
[0077] t=1797297279 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1018}
[0078] t=1797297279 virtual_participant:user_message {"message_id":5009,"name":"Владелец","text":"Бот, забань U13 на два часа","user_id":5885953495}
[0079] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0080] t=1797297279 virtual_telegram:message_sent chat=-1005778012842 msg=1019 reply_to=5009 text='Забанить @u13 на 2 часа?\n\nБесплатно. Решает голосование.'
[0081] t=1797297279 executor:preview_recorded {"capability":"ban","case":"negative_foreign_callback","duration":7200,"owner_privilege":true,"price":0,"state":"preview","target":7003}
[0082] t=1797297279 virtual_participant:button_pressed {"data":"sp:ic:7f3f22b8:43c506fba369","message_id":1019,"user_id":7301}
[0083] t=1797297279 virtual_participant:button_pressed {"data":"sp:ix:7f3f22b8","message_id":1019,"user_id":5885953495}
[0084] t=1797297279 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1019}
[0085] t=1797297279 virtual_participant:user_message {"message_id":5010,"name":"Олег","text":"Бот, забань U14 на 30 минут","user_id":7302}
[0086] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0087] t=1797297279 virtual_telegram:message_sent chat=-1005778012842 msg=1020 reply_to=5010 text='Забанить @u14 на 30 минут?\n\n75 ⭐. При отклонении голосования — возврат'
[0088] t=1797297279 executor:preview_recorded {"capability":"ban","case":"negative_foreign_draft","duration":1800,"owner_privilege":false,"price":75,"state":"preview","target":7004}
[0089] t=1797297279 virtual_participant:user_message {"message_id":5011,"name":"Владелец","text":"Бот, забань U13 на 40 минут","user_id":5885953495}
[0090] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0091] t=1797297279 virtual_telegram:message_sent chat=-1005778012842 msg=1021 reply_to=5011 text='Забанить @u13 на 40 минут?\n\nБесплатно. Решает голосование.'
[0092] t=1797297279 executor:preview_recorded {"capability":"ban","case":"negative_owner_draft_beside_foreign","duration":2400,"owner_privilege":true,"price":0,"state":"preview","target":7003}
[0093] t=1797297279 virtual_participant:button_pressed {"data":"sp:ix:4c546c27","message_id":1021,"user_id":5885953495}
[0094] t=1797297279 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1021}
[0095] t=1797297279 virtual_participant:button_pressed {"data":"sp:ix:7778a6b8","message_id":1020,"user_id":7302}
[0096] t=1797297279 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1020}
[0097] t=1797297279 virtual_participant:user_message {"message_id":5012,"name":"Владелец","text":"Бот, замуть U13 на 10 минут","user_id":5885953495}
[0098] t=1797297279 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0099] t=1797297279 virtual_telegram:message_sent chat=-1005778012842 msg=1022 reply_to=5012 text='Замутить @u13 на 10 минут?\n\nБесплатно. Решает голосование.'
[0100] t=1797297279 executor:preview_recorded {"capability":"mute","case":"neighbor_mute","duration":600,"owner_privilege":true,"price":0,"state":"preview","target":7003}
[0101] t=1797297279 virtual_participant:button_pressed {"data":"sp:ic:64e7fe9b:3a88ea29f421","message_id":1022,"user_id":5885953495}
[0102] t=1797297279 virtual_telegram:poll_created poll=poll-3 msg=1023 open_period=600 closes_at=1797297879
[0103] t=1797297279 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1023}
[0104] t=1797297279 virtual_telegram:message_sent chat=-1005778012842 msg=1024 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0105] t=1797297279 virtual_telegram:ballot user=7401 poll=poll-3 options=[0]
[0106] t=1797297279 virtual_telegram:ballot user=7402 poll=poll-3 options=[0]
[0107] t=1797297279 virtual_telegram:ballot user=7403 poll=poll-3 options=[0]
[0108] t=1797297880 virtual_telegram:poll_closed_by_timer poll=poll-3 closed_at=1797297879 total=3
[0109] t=1797297880 virtual_telegram:poll_stopped {"closed_at":1797297880,"message_id":1023,"poll_id":"poll-3","total":3}
[0110] t=1797297880 virtual_telegram:restriction_applied user=7003 status=restricted until_date=1797298480
[0111] t=1797297880 virtual_telegram:message_sent chat=-1005778012842 msg=1025 reply_to=1023 text='<b>U13 (#7003)</b> уходит в мут на <b>10 минут</b> - голосование закры'
[0112] t=1797297880 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1024}
[0113] t=1797297880 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1023}
[0114] t=1797297880 virtual_participant:user_message {"message_id":5013,"name":"Владелец","text":"Бот, запрети U14 присылать фото и видео на час","user_id":5885953495}
[0115] t=1797297880 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0116] t=1797297880 virtual_telegram:message_sent chat=-1005778012842 msg=1026 reply_to=5013 text='Запретить @u14 отправлять медиа на 1 час?\n\nБесплатно. Решает голосован'
[0117] t=1797297880 executor:preview_recorded {"capability":"media_restrict","case":"neighbor_media","duration":3600,"owner_privilege":true,"price":0,"state":"preview","target":7004}
[0118] t=1797297880 virtual_participant:button_pressed {"data":"sp:ic:dbab35a8:3a2305f75a9e","message_id":1026,"user_id":5885953495}
[0119] t=1797297880 virtual_telegram:poll_created poll=poll-4 msg=1027 open_period=600 closes_at=1797298480
[0120] t=1797297880 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1027}
[0121] t=1797297880 virtual_telegram:message_sent chat=-1005778012842 msg=1028 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0122] t=1797297880 virtual_telegram:ballot user=7401 poll=poll-4 options=[0]
[0123] t=1797297880 virtual_telegram:ballot user=7402 poll=poll-4 options=[0]
[0124] t=1797297880 virtual_telegram:ballot user=7403 poll=poll-4 options=[0]
[0125] t=1797298481 virtual_telegram:poll_closed_by_timer poll=poll-4 closed_at=1797298480 total=3
[0126] t=1797298481 virtual_telegram:restriction_expired user=7003 status=member until_date=1797298480
[0127] t=1797298481 virtual_telegram:poll_stopped {"closed_at":1797298481,"message_id":1027,"poll_id":"poll-4","total":3}
[0128] t=1797298481 virtual_telegram:restriction_applied user=7004 status=restricted until_date=1797302081
[0129] t=1797298481 virtual_telegram:message_sent chat=-1005778012842 msg=1029 reply_to=1027 text='<b>U14</b> (#7004) уходит в <b>запрет медиа на 1 час</b> - до <b>2026-'
[0130] t=1797298481 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1028}
[0131] t=1797298481 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1027}
[0132] t=1797298481 virtual_participant:user_message {"message_id":5014,"name":"Владелец","text":"Бот, разбань U11","user_id":5885953495}
[0133] t=1797298481 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0134] t=1797298481 virtual_telegram:message_sent chat=-1005778012842 msg=1030 reply_to=5014 text='Этот участник сейчас не в чате.'
[0135] t=1797298481 executor:preview_recorded {"capability":"unban","case":"neighbor_unban","duration":null,"owner_privilege":null,"price":null,"state":"collecting","target":null}
[0136] t=1797298481 virtual_participant:button_pressed {"data":"sp:ix:26ea26f8","message_id":1030,"user_id":5885953495}
[0137] t=1797298481 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1030}
[0138] t=1797298481 virtual_participant:user_message {"message_id":5015,"name":"Владелец","text":"Бот, удаляй новые сообщения U15 в течение часа","user_id":5885953495}
[0139] t=1797298481 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0140] t=1797298481 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0141] t=1797298481 virtual_telegram:message_sent chat=-1005778012842 msg=1031 reply_to=5015 text='Не удалось разобрать просьбу. Опишите действие чуть иначе.'
[0142] t=1797298481 executor:preview_recorded {"capability":"delete_new_messages","case":"neighbor_delete_new","duration":3600,"owner_privilege":null,"price":null,"state":"collecting","target":null}
[0143] t=1797298481 virtual_participant:button_pressed {"data":"sp:ix:83102c74","message_id":1031,"user_id":5885953495}
[0144] t=1797298481 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1031}
[0145] t=1797298481 check:verdict verdict=PASS
