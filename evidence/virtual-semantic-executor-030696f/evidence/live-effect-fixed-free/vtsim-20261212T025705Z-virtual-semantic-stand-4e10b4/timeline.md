# Virtual Telegram run vtsim-20261212T025705Z-virtual-semantic-stand-4e10b4

- Scenario: virtual-semantic-stand
- Verdict: PASS
- Seed: 2026
- Commit: 030696fc8eab0a359cfa241ba7996f1ef2b79648
- Checks: 81 (81 ok)

- Final virtual time: 1797049028

[0001] t=1797044225 virtual_participant:user_message {"name":"U7001","text":"замуть U11 на час","user_id":7001}
[0002] t=1797044225 product_semantic:intake_describe {"case":"mute","missing":[],"question":"","reason":"","status":"preview"}
[0003] t=1797044225 product_semantic:intake_preview {"buttons":["Подтвердить бесплатно","Изменить действие","Отмена"],"capability":"mute","case":"mute","duration_seconds":3600,"free":true,"price_xtr":0,"target_label":"U11","target_user_id":11}
[0004] t=1797044225 check:check mute:capability: expected='mute' actual='mute' OK
[0005] t=1797044225 check:check mute:duration: expected=3600 actual=3600 OK
[0006] t=1797044225 check:check mute:target: expected=11 actual=11 OK
[0007] t=1797044225 check:check mute:price: expected=0 actual=0 OK
[0008] t=1797044225 check:check mute:confirm_label: expected='Подтвердить бесплатно' actual='Подтвердить бесплатно' OK
[0009] t=1797044225 product_semantic:intake_confirm {"case":"mute","free_authorized":true,"invoice_sent":false,"order_id":"2b1bc2f72e032a9a92faa35d9dc6a5cd","reason":"","status":"purchased"}
[0010] t=1797044225 check:check mute:confirmed: expected='purchased' actual='purchased' OK
[0011] t=1797044225 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797044825
[0012] t=1797044225 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0013] t=1797044225 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0014] t=1797044225 product_lifecycle:vote_published {"case":"mute","closes_at":1797044825,"poll_id":"poll-1","question":"Замутить U11 на 1 ч?","vote_id":"9415f173566c4d32b7ef64dcc09388a9"}
[0015] t=1797044225 virtual_telegram:ballot user=7001 poll=poll-1 options=[0]
[0016] t=1797044225 virtual_telegram:ballot user=12 poll=poll-1 options=[0]
[0017] t=1797044225 virtual_telegram:ballot user=13 poll=poll-1 options=[0]
[0018] t=1797044826 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797044825 total=3
[0019] t=1797044826 virtual_telegram:poll_stopped {"closed_at":1797044826,"message_id":1001,"poll_id":"poll-1","total":3}
[0020] t=1797044826 virtual_telegram:restriction_applied user=11 status=restricted until_date=1797048426
[0021] t=1797044826 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='Голосование прошло: 3 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0022] t=1797044826 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0023] t=1797044826 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0024] t=1797044826 product_lifecycle:vote_finalized {"approved":true,"case":"mute","effect_capability":"mute","effect_reason":"","effect_state":"applied","no":0,"state":"executed","vote_id":"9415f173566c4d32b7ef64dcc09388a9","yes":3}
[0025] t=1797044826 check:check mute:vote_executed: expected='executed' actual='executed' OK
[0026] t=1797044826 check:check mute:vote_approved: expected=True actual=True OK
[0027] t=1797044826 check:check mute:vote_yes: expected=3 actual=3 OK
[0028] t=1797044826 check:check mute:vote_no: expected=0 actual=0 OK
[0029] t=1797044826 check:check mute:effect_capability: expected='mute' actual='mute' OK
[0030] t=1797044826 check:check mute:effect_applied: expected='applied' actual='applied' OK
[0031] t=1797044826 virtual_telegram:target_state {"case":"mute","permissions":{"can_add_web_page_previews":false,"can_send_audios":false,"can_send_documents":false,"can_send_messages":false,"can_send_other_messages":false,"can_send_photos":false,"can_send_polls":false,"can_send_video_notes":false,"can_send_videos":false,"can_send_voice_notes":false},"status":"restricted","until_date":1797048426,"user_id":11}
[0032] t=1797044826 check:check mute:target_status: expected='restricted' actual='restricted' OK
[0033] t=1797044826 check:check mute:permissions_declared: expected=[] actual=[] OK
[0034] t=1797044826 check:check mute:perm:can_send_messages: expected=False actual=False OK
[0035] t=1797044826 check:check mute:perm:can_send_audios: expected=False actual=False OK
[0036] t=1797044826 check:check mute:perm:can_send_documents: expected=False actual=False OK
[0037] t=1797044826 check:check mute:perm:can_send_photos: expected=False actual=False OK
[0038] t=1797044826 check:check mute:perm:can_send_videos: expected=False actual=False OK
[0039] t=1797044826 check:check mute:perm:can_send_video_notes: expected=False actual=False OK
[0040] t=1797044826 check:check mute:perm:can_send_voice_notes: expected=False actual=False OK
[0041] t=1797044826 check:check mute:perm:can_send_polls: expected=False actual=False OK
[0042] t=1797044826 check:check mute:perm:can_send_other_messages: expected=False actual=False OK
[0043] t=1797044826 check:check mute:perm:can_add_web_page_previews: expected=False actual=False OK
[0044] t=1797044826 check:check mute:target_until: expected=1797048426 actual=1797048426 OK
[0045] t=1797044826 check:check mute:order_delivered: expected='delivered' actual='delivered' OK
[0046] t=1797044826 check:check mute:ledger_unchanged: expected=0 actual=0 OK
[0047] t=1797044826 check:semantic_case_result {"capability":"mute","case":"mute","duration_seconds":null,"ok":true,"order_id":"2b1bc2f72e032a9a92faa35d9dc6a5cd","status":"delivered","target_user_id":11}
[0048] t=1797044826 product_semantic:llm_call {"model":"deepseek/deepseek-v4.1-flash-1017-uncensored","stage":"shop_moderation_intent","status":"ok","summary":"purpose=shop_moderation_intent; out_chars=268; case=mute"}
[0049] t=1797044826 virtual_participant:user_message {"name":"U7001","text":"запрети U12 отправлять медиа на неделю","user_id":7001}
[0050] t=1797044826 product_semantic:intake_describe {"case":"media_restrict","missing":[],"question":"","reason":"","status":"preview"}
[0051] t=1797044826 product_semantic:intake_preview {"buttons":["Подтвердить бесплатно","Изменить действие","Отмена"],"capability":"media_restrict","case":"media_restrict","duration_seconds":604800,"free":true,"price_xtr":0,"target_label":"U12","target_user_id":12}
[0052] t=1797044826 check:check media_restrict:capability: expected='media_restrict' actual='media_restrict' OK
[0053] t=1797044826 check:check media_restrict:duration: expected=604800 actual=604800 OK
[0054] t=1797044826 check:check media_restrict:target: expected=12 actual=12 OK
[0055] t=1797044826 check:check media_restrict:price: expected=0 actual=0 OK
[0056] t=1797044826 check:check media_restrict:confirm_label: expected='Подтвердить бесплатно' actual='Подтвердить бесплатно' OK
[0057] t=1797044826 product_semantic:intake_confirm {"case":"media_restrict","free_authorized":true,"invoice_sent":false,"order_id":"7e82375a3fab39d6296510a91212c435","reason":"","status":"purchased"}
[0058] t=1797044826 check:check media_restrict:confirmed: expected='purchased' actual='purchased' OK
[0059] t=1797044826 virtual_telegram:poll_created poll=poll-2 msg=1004 open_period=3600 closes_at=1797048426
[0060] t=1797044826 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1004}
[0061] t=1797044826 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0062] t=1797044826 product_lifecycle:vote_published {"case":"media_restrict","closes_at":1797048426,"poll_id":"poll-2","question":"Запретить U12 отправлять медиа на срок 7 дн.?","vote_id":"2ee581898ccc4a90ac6e22eabeaca23c"}
[0063] t=1797044826 virtual_telegram:ballot user=7001 poll=poll-2 options=[0]
[0064] t=1797044826 virtual_telegram:ballot user=11 poll=poll-2 options=[0]
[0065] t=1797044826 virtual_telegram:ballot user=13 poll=poll-2 options=[0]
[0066] t=1797048427 virtual_telegram:poll_closed_by_timer poll=poll-2 closed_at=1797048426 total=3
[0067] t=1797048427 virtual_telegram:restriction_expired user=11 status=member until_date=1797048426
[0068] t=1797048427 virtual_telegram:poll_stopped {"closed_at":1797048427,"message_id":1004,"poll_id":"poll-2","total":3}
[0069] t=1797048427 virtual_telegram:restriction_applied user=12 status=restricted until_date=1797653227
[0070] t=1797048427 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=1004 text='Голосование прошло: 3 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0071] t=1797048427 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1005}
[0072] t=1797048427 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1004}
[0073] t=1797048427 product_lifecycle:vote_finalized {"approved":true,"case":"media_restrict","effect_capability":"media_restrict","effect_reason":"","effect_state":"applied","no":0,"state":"executed","vote_id":"2ee581898ccc4a90ac6e22eabeaca23c","yes":3}
[0074] t=1797048427 check:check media_restrict:vote_executed: expected='executed' actual='executed' OK
[0075] t=1797048427 check:check media_restrict:vote_approved: expected=True actual=True OK
[0076] t=1797048427 check:check media_restrict:vote_yes: expected=3 actual=3 OK
[0077] t=1797048427 check:check media_restrict:vote_no: expected=0 actual=0 OK
[0078] t=1797048427 check:check media_restrict:effect_capability: expected='media_restrict' actual='media_restrict' OK
[0079] t=1797048427 check:check media_restrict:effect_applied: expected='applied' actual='applied' OK
[0080] t=1797048427 virtual_telegram:target_state {"case":"media_restrict","permissions":{"can_add_web_page_previews":true,"can_send_audios":false,"can_send_documents":false,"can_send_messages":true,"can_send_other_messages":false,"can_send_photos":false,"can_send_polls":true,"can_send_video_notes":false,"can_send_videos":false,"can_send_voice_notes":false},"status":"restricted","until_date":1797653227,"user_id":12}
[0081] t=1797048427 check:check media_restrict:target_status: expected='restricted' actual='restricted' OK
[0082] t=1797048427 check:check media_restrict:permissions_declared: expected=[] actual=[] OK
[0083] t=1797048427 check:check media_restrict:perm:can_send_audios: expected=False actual=False OK
[0084] t=1797048427 check:check media_restrict:perm:can_send_documents: expected=False actual=False OK
[0085] t=1797048427 check:check media_restrict:perm:can_send_photos: expected=False actual=False OK
[0086] t=1797048427 check:check media_restrict:perm:can_send_videos: expected=False actual=False OK
[0087] t=1797048427 check:check media_restrict:perm:can_send_video_notes: expected=False actual=False OK
[0088] t=1797048427 check:check media_restrict:perm:can_send_voice_notes: expected=False actual=False OK
[0089] t=1797048427 check:check media_restrict:perm:can_send_other_messages: expected=False actual=False OK
[0090] t=1797048427 check:check media_restrict:perm:can_send_messages: expected=True actual=True OK
[0091] t=1797048427 check:check media_restrict:perm:can_send_polls: expected=True actual=True OK
[0092] t=1797048427 check:check media_restrict:perm:can_add_web_page_previews: expected=True actual=True OK
[0093] t=1797048427 check:check media_restrict:target_until: expected=1797653227 actual=1797653227 OK
[0094] t=1797048427 check:check media_restrict:order_delivered: expected='delivered' actual='delivered' OK
[0095] t=1797048427 check:check media_restrict:ledger_unchanged: expected=0 actual=0 OK
[0096] t=1797048427 check:semantic_case_result {"capability":"media_restrict","case":"media_restrict","duration_seconds":null,"ok":true,"order_id":"7e82375a3fab39d6296510a91212c435","status":"delivered","target_user_id":12}
[0097] t=1797048427 product_semantic:llm_call {"model":"deepseek/deepseek-v4.1-flash-1017-uncensored","stage":"shop_moderation_intent","status":"ok","summary":"purpose=shop_moderation_intent; out_chars=280; case=media_restrict"}
[0098] t=1797048427 virtual_participant:user_message {"name":"U7001","text":"сними запрет медиа с U12","user_id":7001}
[0099] t=1797048427 product_semantic:intake_describe {"case":"media_allow","missing":[],"question":"","reason":"","status":"preview"}
[0100] t=1797048427 product_semantic:intake_preview {"buttons":["Подтвердить бесплатно","Изменить действие","Отмена"],"capability":"media_allow","case":"media_allow","duration_seconds":null,"free":true,"price_xtr":0,"target_label":"U12","target_user_id":12}
[0101] t=1797048427 check:check media_allow:capability: expected='media_allow' actual='media_allow' OK
[0102] t=1797048427 check:check media_allow:duration: expected=None actual=None OK
[0103] t=1797048427 check:check media_allow:target: expected=12 actual=12 OK
[0104] t=1797048427 check:check media_allow:price: expected=0 actual=0 OK
[0105] t=1797048427 check:check media_allow:confirm_label: expected='Подтвердить бесплатно' actual='Подтвердить бесплатно' OK
[0106] t=1797048427 product_semantic:intake_confirm {"case":"media_allow","free_authorized":true,"invoice_sent":false,"order_id":"2d917e7b4808386c4916541e125d81d4","reason":"","status":"purchased"}
[0107] t=1797048427 check:check media_allow:confirmed: expected='purchased' actual='purchased' OK
[0108] t=1797048427 virtual_telegram:poll_created poll=poll-3 msg=1007 open_period=600 closes_at=1797049027
[0109] t=1797048427 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1007}
[0110] t=1797048427 virtual_telegram:message_sent chat=-1005778012842 msg=1008 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0111] t=1797048427 product_lifecycle:vote_published {"case":"media_allow","closes_at":1797049027,"poll_id":"poll-3","question":"Снять запрет медиа с U12?","vote_id":"f5d7e0f383ac4e07a3cba40a6307e371"}
[0112] t=1797048427 virtual_telegram:ballot user=7001 poll=poll-3 options=[0]
[0113] t=1797048427 virtual_telegram:ballot user=11 poll=poll-3 options=[0]
[0114] t=1797048427 virtual_telegram:ballot user=13 poll=poll-3 options=[0]
[0115] t=1797049028 virtual_telegram:poll_closed_by_timer poll=poll-3 closed_at=1797049027 total=3
[0116] t=1797049028 virtual_telegram:poll_stopped {"closed_at":1797049028,"message_id":1007,"poll_id":"poll-3","total":3}
[0117] t=1797049028 virtual_telegram:restriction_applied user=12 status=member until_date=0
[0118] t=1797049028 virtual_telegram:message_sent chat=-1005778012842 msg=1009 reply_to=1007 text='Голосование прошло: 3 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0119] t=1797049028 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1008}
[0120] t=1797049028 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1007}
[0121] t=1797049028 product_lifecycle:vote_finalized {"approved":true,"case":"media_allow","effect_capability":"media_allow","effect_reason":"","effect_state":"applied","no":0,"state":"executed","vote_id":"f5d7e0f383ac4e07a3cba40a6307e371","yes":3}
[0122] t=1797049028 check:check media_allow:vote_executed: expected='executed' actual='executed' OK
[0123] t=1797049028 check:check media_allow:vote_approved: expected=True actual=True OK
[0124] t=1797049028 check:check media_allow:vote_yes: expected=3 actual=3 OK
[0125] t=1797049028 check:check media_allow:vote_no: expected=0 actual=0 OK
[0126] t=1797049028 check:check media_allow:effect_capability: expected='media_allow' actual='media_allow' OK
[0127] t=1797049028 check:check media_allow:effect_applied: expected='applied' actual='applied' OK
[0128] t=1797049028 virtual_telegram:target_state {"case":"media_allow","permissions":{"can_add_web_page_previews":true,"can_send_audios":true,"can_send_documents":true,"can_send_messages":true,"can_send_other_messages":true,"can_send_photos":true,"can_send_polls":true,"can_send_video_notes":true,"can_send_videos":true,"can_send_voice_notes":true},"status":"member","until_date":0,"user_id":12}
[0129] t=1797049028 check:check media_allow:target_status: expected='member' actual='member' OK
[0130] t=1797049028 check:check media_allow:permissions_declared: expected=[] actual=[] OK
[0131] t=1797049028 check:check media_allow:perm:can_send_messages: expected=True actual=True OK
[0132] t=1797049028 check:check media_allow:perm:can_send_audios: expected=True actual=True OK
[0133] t=1797049028 check:check media_allow:perm:can_send_documents: expected=True actual=True OK
[0134] t=1797049028 check:check media_allow:perm:can_send_photos: expected=True actual=True OK
[0135] t=1797049028 check:check media_allow:perm:can_send_videos: expected=True actual=True OK
[0136] t=1797049028 check:check media_allow:perm:can_send_video_notes: expected=True actual=True OK
[0137] t=1797049028 check:check media_allow:perm:can_send_voice_notes: expected=True actual=True OK
[0138] t=1797049028 check:check media_allow:perm:can_send_polls: expected=True actual=True OK
[0139] t=1797049028 check:check media_allow:perm:can_send_other_messages: expected=True actual=True OK
[0140] t=1797049028 check:check media_allow:perm:can_add_web_page_previews: expected=True actual=True OK
[0141] t=1797049028 check:check media_allow:target_until: expected=0 actual=0 OK
[0142] t=1797049028 check:check media_allow:order_delivered: expected='delivered' actual='delivered' OK
[0143] t=1797049028 check:check media_allow:ledger_unchanged: expected=0 actual=0 OK
[0144] t=1797049028 check:semantic_case_result {"capability":"media_allow","case":"media_allow","duration_seconds":null,"ok":true,"order_id":"2d917e7b4808386c4916541e125d81d4","status":"delivered","target_user_id":12}
[0145] t=1797049028 product_semantic:llm_call {"model":"deepseek/deepseek-v4.1-flash-1017-uncensored","stage":"shop_moderation_intent","status":"ok","summary":"purpose=shop_moderation_intent; out_chars=274; case=media_allow"}
[0146] t=1797049028 check:verdict verdict=PASS
