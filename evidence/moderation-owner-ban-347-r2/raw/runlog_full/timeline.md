# Virtual Telegram run vtsim-20261214T143130Z-owner-natural-ban-full-b7efc4

- Scenario: owner-natural-ban-full
- Verdict: FAIL
- Seed: 88
- Commit: bf73c1becca6b596aa29f2162d7d90a466c7ce50
- Checks: 0 (0 ok)

- Final virtual time: 1797306396

[0001] t=1797258690 virtual_participant:user_message {"message_id":5001,"name":"Владелец","text":"Бот, забань U11 на час","user_id":5885953495}
[0002] t=1797258690 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0003] t=1797258690 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0004] t=1797258690 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Забанить @u11 на 1 час?\n\nБесплатно. Решает голосование.'
[0005] t=1797258690 executor:preview_recorded {"capability":"ban","case":"owner_ban_1h","duration":3600,"owner_privilege":true,"price":0,"state":"preview","target":7001}
[0006] t=1797258690 virtual_participant:button_pressed {"data":"sp:ic:0cab2338:fcfb34fd58a2","message_id":1001,"user_id":5885953495}
[0007] t=1797258690 virtual_telegram:poll_created poll=poll-1 msg=1002 open_period=1800 closes_at=1797260490
[0008] t=1797258690 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1002}
[0009] t=1797258690 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0010] t=1797258690 virtual_telegram:ballot user=7401 poll=poll-1 options=[0]
[0011] t=1797258690 virtual_telegram:ballot user=7402 poll=poll-1 options=[0]
[0012] t=1797258690 virtual_telegram:ballot user=7403 poll=poll-1 options=[0]
[0013] t=1797260491 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797260490 total=3
[0014] t=1797260491 virtual_telegram:poll_stopped {"closed_at":1797260491,"message_id":1002,"poll_id":"poll-1","total":3}
[0015] t=1797260491 virtual_telegram:ban_applied user=7001 status=kicked until_date=1797264091
[0016] t=1797260491 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=1002 text='<b>U11 (#7001)</b> отправляется в <b>бан на 1 ч</b> по итогам голосова'
[0017] t=1797260491 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1003}
[0018] t=1797260491 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1002}
[0019] t=1797260491 virtual_participant:user_message {"message_id":5002,"name":"Владелец","text":"Бот, что с U11?","user_id":5885953495}
[0020] t=1797260491 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0021] t=1797260491 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=None text='Сидит в бане у Владельца, до 21:01 по местному. Час ему выписали, три '
[0022] t=1797260491 virtual_participant:user_message {"message_id":5003,"name":"Владелец","reply_to":1004,"text":"кто сейчас забанен?","user_id":5885953495}
[0023] t=1797260491 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0024] t=1797260491 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=None text='U11 сидит, до 21:01 по местному, осталось минут двадцать. Больше в бан'
[0025] t=1797260491 virtual_participant:user_message {"message_id":5004,"name":"Владелец","text":"Бот, забань @u12 навсегда","user_id":5885953495}
[0026] t=1797260491 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0027] t=1797260491 virtual_telegram:message_sent chat=-1005778012842 msg=1007 reply_to=5004 text='Забанить @u12 бессрочно?\n\nБесплатно. Решает голосование.'
[0028] t=1797260491 executor:preview_recorded {"capability":"ban","case":"owner_ban_indefinite","duration":null,"owner_privilege":true,"price":0,"state":"preview","target":7002}
[0029] t=1797260491 virtual_participant:button_pressed {"data":"sp:ic:206b59cc:82c75141a005","message_id":1007,"user_id":5885953495}
[0030] t=1797260491 virtual_telegram:poll_created poll=poll-2 msg=1008 open_period=43200 closes_at=1797303691
[0031] t=1797260491 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1008}
[0032] t=1797260491 virtual_telegram:message_sent chat=-1005778012842 msg=1009 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0033] t=1797260491 virtual_telegram:ballot user=7401 poll=poll-2 options=[0]
[0034] t=1797260491 virtual_telegram:ballot user=7402 poll=poll-2 options=[0]
[0035] t=1797260491 virtual_telegram:ballot user=7403 poll=poll-2 options=[0]
[0036] t=1797303692 virtual_telegram:poll_closed_by_timer poll=poll-2 closed_at=1797303691 total=3
[0037] t=1797303692 virtual_telegram:poll_stopped {"closed_at":1797303692,"message_id":1008,"poll_id":"poll-2","total":3}
[0038] t=1797303692 virtual_telegram:ban_applied user=7002 status=kicked until_date=0
[0039] t=1797303692 virtual_telegram:message_sent chat=-1005778012842 msg=1010 reply_to=1008 text='<b>U12 (#7002)</b> отправляется в <b>бессрочный бан</b> - голосование '
[0040] t=1797303692 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1009}
[0041] t=1797303692 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1008}
[0042] t=1797303692 virtual_participant:user_message {"message_id":5005,"name":"Владелец","text":"Бот, кто сейчас забанен?","user_id":5885953495}
[0043] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0044] t=1797303692 virtual_telegram:message_sent chat=-1005778012842 msg=1011 reply_to=None text='Сейчас в бане двое: U11 сидит до 21:01 по местному, ему час выписали, '
[0045] t=1797303692 scenario:process_restart {"virtual_time":1797303692}
[0046] t=1797303692 virtual_participant:user_message {"message_id":5001,"name":"Владелец","text":"Бот, что с U11?","user_id":5885953495}
[0047] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0048] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0049] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0050] t=1797303692 virtual_telegram:message_sent chat=-1005778012842 msg=1012 reply_to=None text='Сидит в бане, час ему выписали по голосованию три-ноль. Отпустит его п'
[0051] t=1797303692 virtual_participant:user_message {"message_id":5002,"name":"Владелец","text":"Бот, что с U12?","user_id":5885953495}
[0052] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0053] t=1797303692 virtual_telegram:message_sent chat=-1005778012842 msg=1013 reply_to=None text='U12 сидит бессрочно, без срока, пока кто-нибудь не сжалится. Голосован'
[0054] t=1797303692 virtual_participant:user_message {"message_id":5003,"name":"Владелец","text":"Бот, кто сейчас забанен?","user_id":5885953495}
[0055] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0056] t=1797303692 virtual_telegram:message_sent chat=-1005778012842 msg=1014 reply_to=None text='U11 сидит до 21:01 по местному, U12 - бессрочно'
[0057] t=1797303692 virtual_participant:user_message {"message_id":5004,"name":"Владелец","text":"Бот, забань на час","user_id":5885953495}
[0058] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0059] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0060] t=1797303692 virtual_telegram:message_sent chat=-1005778012842 msg=1015 reply_to=5004 text='Какой у него ник в чате? Напиши @username, имя или ID — или ответь на '
[0061] t=1797303692 virtual_participant:user_message {"message_id":5005,"name":"Владелец","text":"7006","user_id":5885953495}
[0062] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0063] t=1797303692 virtual_participant:user_message {"message_id":5006,"name":"Владелец","reply_to":1015,"text":"7006","user_id":5885953495}
[0064] t=1797303692 virtual_participant:button_pressed {"data":"sp:ix:8abfd7fd","message_id":1015,"user_id":5885953495}
[0065] t=1797303692 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1015}
[0066] t=1797303692 virtual_participant:user_message {"message_id":5007,"name":"Владелец","text":"Бот, забань Тони на час","user_id":5885953495}
[0067] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0068] t=1797303692 virtual_telegram:message_sent chat=-1005778012842 msg=1016 reply_to=None text='Тони в бане на час, до 21:33 по местному'
[0069] t=1797303692 virtual_participant:user_message {"message_id":5008,"name":"Владелец","text":"Бот, забань @u20 на час","user_id":5885953495}
[0070] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0071] t=1797303692 virtual_telegram:message_sent chat=-1005778012842 msg=1017 reply_to=5008 text='Этот участник сейчас не в чате. Ты назвал: «@u20». Или ответь на его с'
[0072] t=1797303692 virtual_participant:button_pressed {"data":"sp:ix:27d18393","message_id":1017,"user_id":5885953495}
[0073] t=1797303692 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1017}
[0074] t=1797303692 virtual_participant:user_message {"message_id":5009,"name":"Владелец","text":"Бот, забань U13 на два часа","user_id":5885953495}
[0075] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0076] t=1797303692 virtual_telegram:message_sent chat=-1005778012842 msg=1018 reply_to=5009 text='Забанить @u13 на 2 часа?\n\nБесплатно. Решает голосование.'
[0077] t=1797303692 executor:preview_recorded {"capability":"ban","case":"negative_foreign_callback","duration":7200,"owner_privilege":true,"price":0,"state":"preview","target":7003}
[0078] t=1797303692 virtual_participant:button_pressed {"data":"sp:ic:53fa7f46:66bf4d203edf","message_id":1018,"user_id":7301}
[0079] t=1797303692 virtual_participant:button_pressed {"data":"sp:ix:53fa7f46","message_id":1018,"user_id":5885953495}
[0080] t=1797303692 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1018}
[0081] t=1797303692 virtual_participant:user_message {"message_id":5010,"name":"Олег","text":"Бот, забань U14 на 30 минут","user_id":7302}
[0082] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0083] t=1797303692 virtual_telegram:message_sent chat=-1005778012842 msg=1019 reply_to=5010 text='Забанить @u14 на 30 минут?\n\n75 ⭐. При отклонении голосования — возврат'
[0084] t=1797303692 executor:preview_recorded {"capability":"ban","case":"negative_foreign_draft","duration":1800,"owner_privilege":false,"price":75,"state":"preview","target":7004}
[0085] t=1797303692 virtual_participant:user_message {"message_id":5011,"name":"Владелец","text":"Бот, забань U13 на 40 минут","user_id":5885953495}
[0086] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0087] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0088] t=1797303692 virtual_telegram:message_sent chat=-1005778012842 msg=1020 reply_to=5011 text='Забанить @u13 на 40 минут?\n\nБесплатно. Решает голосование.'
[0089] t=1797303692 executor:preview_recorded {"capability":"ban","case":"negative_owner_draft_beside_foreign","duration":2400,"owner_privilege":true,"price":0,"state":"preview","target":7003}
[0090] t=1797303692 virtual_participant:button_pressed {"data":"sp:ix:a29eb1c6","message_id":1020,"user_id":5885953495}
[0091] t=1797303692 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1020}
[0092] t=1797303692 virtual_participant:button_pressed {"data":"sp:ix:d6391cd7","message_id":1019,"user_id":7302}
[0093] t=1797303692 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1019}
[0094] t=1797303692 virtual_participant:user_message {"message_id":5012,"name":"Владелец","text":"Бот, разбань GhostUser","user_id":5885953495}
[0095] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0096] t=1797303692 virtual_telegram:message_sent chat=-1005778012842 msg=1021 reply_to=5012 text='Сейчас не удалось проверить участника. Попробуй позже. Ты назвал: «Gho'
[0097] t=1797303692 virtual_participant:button_pressed {"data":"sp:ix:4fabede5","message_id":1021,"user_id":5885953495}
[0098] t=1797303692 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1021}
[0099] t=1797303692 virtual_participant:user_message {"message_id":5013,"name":"Владелец","text":"Бот, разбань @u20","user_id":5885953495}
[0100] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0101] t=1797303692 virtual_telegram:message_sent chat=-1005778012842 msg=1022 reply_to=5013 text='Этот участник сейчас не в чате. Ты назвал: «@u20». Или ответь на его с'
[0102] t=1797303692 virtual_participant:button_pressed {"data":"sp:ix:45889acd","message_id":1022,"user_id":5885953495}
[0103] t=1797303692 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1022}
[0104] t=1797303692 virtual_participant:user_message {"message_id":5014,"name":"Владелец","text":"Бот, замуть U13 на час","user_id":5885953495}
[0105] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0106] t=1797303692 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0107] t=1797303692 virtual_telegram:message_sent chat=-1005778012842 msg=1023 reply_to=5014 text='Замутить @u13 на 1 час?\n\nБесплатно. Решает голосование.'
[0108] t=1797303692 executor:preview_recorded {"capability":"mute","case":"neighbor_mute","duration":3600,"owner_privilege":true,"price":0,"state":"preview","target":7003}
[0109] t=1797303692 virtual_participant:button_pressed {"data":"sp:ic:bf1f8854:e88bb9540fcf","message_id":1023,"user_id":5885953495}
[0110] t=1797303692 virtual_telegram:poll_created poll=poll-3 msg=1024 open_period=600 closes_at=1797304292
[0111] t=1797303692 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1024}
[0112] t=1797303692 virtual_telegram:message_sent chat=-1005778012842 msg=1025 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0113] t=1797303692 virtual_telegram:ballot user=7401 poll=poll-3 options=[0]
[0114] t=1797303692 virtual_telegram:ballot user=7402 poll=poll-3 options=[0]
[0115] t=1797303692 virtual_telegram:ballot user=7403 poll=poll-3 options=[0]
[0116] t=1797304293 virtual_telegram:poll_closed_by_timer poll=poll-3 closed_at=1797304292 total=3
[0117] t=1797304293 virtual_telegram:poll_stopped {"closed_at":1797304293,"message_id":1024,"poll_id":"poll-3","total":3}
[0118] t=1797304293 virtual_telegram:restriction_applied user=7003 status=restricted until_date=1797307893
[0119] t=1797304293 virtual_telegram:message_sent chat=-1005778012842 msg=1026 reply_to=1024 text='<b>U13 (#7003)</b> отправлен в <b>мут на 1 час</b>, окончание <b>15.12'
[0120] t=1797304293 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1025}
[0121] t=1797304293 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1024}
[0122] t=1797304293 virtual_participant:user_message {"message_id":5015,"name":"Владелец","text":"Бот, размуть 7003","user_id":5885953495}
[0123] t=1797304293 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0124] t=1797304293 virtual_telegram:message_sent chat=-1005778012842 msg=1027 reply_to=5015 text='Размутить @u13?\n\nБесплатно. Решает голосование.'
[0125] t=1797304293 executor:preview_recorded {"capability":"unmute","case":"neighbor_unmute_numeric","duration":null,"owner_privilege":true,"price":0,"state":"preview","target":7003}
[0126] t=1797304293 virtual_participant:button_pressed {"data":"sp:ic:53a4c017:c0f5ffabbede","message_id":1027,"user_id":5885953495}
[0127] t=1797304293 virtual_telegram:poll_created poll=poll-4 msg=1028 open_period=900 closes_at=1797305193
[0128] t=1797304293 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1028}
[0129] t=1797304293 virtual_telegram:message_sent chat=-1005778012842 msg=1029 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0130] t=1797304293 virtual_telegram:ballot user=7401 poll=poll-4 options=[0]
[0131] t=1797304293 virtual_telegram:ballot user=7402 poll=poll-4 options=[0]
[0132] t=1797304293 virtual_telegram:ballot user=7403 poll=poll-4 options=[0]
[0133] t=1797305194 virtual_telegram:poll_closed_by_timer poll=poll-4 closed_at=1797305193 total=3
[0134] t=1797305194 virtual_telegram:poll_stopped {"closed_at":1797305194,"message_id":1028,"poll_id":"poll-4","total":3}
[0135] t=1797305194 virtual_telegram:restriction_applied user=7003 status=member until_date=0
[0136] t=1797305194 virtual_telegram:message_sent chat=-1005778012842 msg=1030 reply_to=1028 text='<b>Голосование прошло: снятие мута с U13 (#7003)</b> - за <b>3</b>, пр'
[0137] t=1797305194 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1029}
[0138] t=1797305194 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1028}
[0139] t=1797305194 virtual_participant:user_message {"message_id":5016,"name":"Владелец","text":"Бот, запрети U14 присылать фото и видео на час","user_id":5885953495}
[0140] t=1797305194 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0141] t=1797305194 virtual_telegram:message_sent chat=-1005778012842 msg=1031 reply_to=5016 text='Запретить @u14 отправлять медиа на 1 час?\n\nБесплатно. Решает голосован'
[0142] t=1797305194 executor:preview_recorded {"capability":"media_restrict","case":"neighbor_media","duration":3600,"owner_privilege":true,"price":0,"state":"preview","target":7004}
[0143] t=1797305194 virtual_participant:button_pressed {"data":"sp:ic:5d91bf45:554f0fa54e18","message_id":1031,"user_id":5885953495}
[0144] t=1797305194 virtual_telegram:poll_created poll=poll-5 msg=1032 open_period=600 closes_at=1797305794
[0145] t=1797305194 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1032}
[0146] t=1797305194 virtual_telegram:message_sent chat=-1005778012842 msg=1033 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0147] t=1797305194 virtual_telegram:ballot user=7401 poll=poll-5 options=[0]
[0148] t=1797305194 virtual_telegram:ballot user=7402 poll=poll-5 options=[0]
[0149] t=1797305194 virtual_telegram:ballot user=7403 poll=poll-5 options=[0]
[0150] t=1797305795 virtual_telegram:poll_closed_by_timer poll=poll-5 closed_at=1797305794 total=3
[0151] t=1797305795 virtual_telegram:poll_stopped {"closed_at":1797305795,"message_id":1032,"poll_id":"poll-5","total":3}
[0152] t=1797305795 virtual_telegram:restriction_applied user=7004 status=restricted until_date=1797309395
[0153] t=1797305795 virtual_telegram:message_sent chat=-1005778012842 msg=1034 reply_to=1032 text='<b>U14 (#7004)</b> уходит в <b>запрет медиа на 1 час</b> - голосование'
[0154] t=1797305795 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1033}
[0155] t=1797305795 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1032}
[0156] t=1797305795 virtual_participant:user_message {"message_id":5017,"name":"Владелец","text":"Бот, разреши @u14 присылать фото и видео","user_id":5885953495}
[0157] t=1797305795 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0158] t=1797305795 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0159] t=1797305795 virtual_telegram:message_sent chat=-1005778012842 msg=1035 reply_to=5017 text='Снять запрет медиа с @u14?\n\nБесплатно. Решает голосование.'
[0160] t=1797305795 executor:preview_recorded {"capability":"media_allow","case":"neighbor_media_allow_alias","duration":null,"owner_privilege":true,"price":0,"state":"preview","target":7004}
[0161] t=1797305795 virtual_participant:button_pressed {"data":"sp:ic:0941bd73:54f11dfba277","message_id":1035,"user_id":5885953495}
[0162] t=1797305795 virtual_telegram:poll_created poll=poll-6 msg=1036 open_period=600 closes_at=1797306395
[0163] t=1797305795 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1036}
[0164] t=1797305795 virtual_telegram:message_sent chat=-1005778012842 msg=1037 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0165] t=1797305795 virtual_telegram:ballot user=7401 poll=poll-6 options=[0]
[0166] t=1797305795 virtual_telegram:ballot user=7402 poll=poll-6 options=[0]
[0167] t=1797305795 virtual_telegram:ballot user=7403 poll=poll-6 options=[0]
[0168] t=1797306396 virtual_telegram:poll_closed_by_timer poll=poll-6 closed_at=1797306395 total=3
[0169] t=1797306396 virtual_telegram:poll_stopped {"closed_at":1797306396,"message_id":1036,"poll_id":"poll-6","total":3}
[0170] t=1797306396 virtual_telegram:restriction_applied user=7004 status=member until_date=0
[0171] t=1797306396 virtual_telegram:message_sent chat=-1005778012842 msg=1038 reply_to=1036 text='Голосование закрыто: <b>снятие запрета медиа</b> для <b>U14</b> прошло'
[0172] t=1797306396 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1037}
[0173] t=1797306396 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1036}
[0174] t=1797306396 virtual_participant:user_message {"message_id":5018,"name":"Владелец","text":"Бот, удаляй новые сообщения U15 в течение часа","user_id":5885953495}
[0175] t=1797306396 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0176] t=1797306396 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0177] t=1797306396 virtual_telegram:message_sent chat=-1005778012842 msg=1039 reply_to=5018 text='Удалять каждое новое сообщение @u15 в течение 1 ч?\n\nБесплатно. Решает '
[0178] t=1797306396 executor:preview_recorded {"capability":"delete_new_messages","case":"neighbor_delete_new","duration":3600,"owner_privilege":true,"price":0,"state":"preview","target":7005}
[0179] t=1797306396 virtual_participant:button_pressed {"data":"sp:ix:a75b8eff","message_id":1039,"user_id":5885953495}
[0180] t=1797306396 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1039}
[0181] t=1797306396 check:verdict verdict=FAIL
