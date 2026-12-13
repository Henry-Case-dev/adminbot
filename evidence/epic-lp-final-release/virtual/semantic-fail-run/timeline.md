# Virtual Telegram run vtsim-20261213T004346Z-virtual-semantic-deterministic-dc5838

- Scenario: virtual-semantic-deterministic
- Verdict: FAIL
- Seed: 11
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 45 (42 ok)

- Final virtual time: 1797127429

[0001] t=1797122626 virtual_participant:user_message {"name":"U7001","text":"замуть U11 на час","user_id":7001}
[0002] t=1797122626 product_semantic:intake_describe {"case":"mute","missing":[],"question":"","reason":"","status":"preview"}
[0003] t=1797122626 product_semantic:intake_preview {"buttons":["Начать голосование","Изменить","Отмена"],"capability":"mute","case":"mute","duration_seconds":3600,"free":true,"price_xtr":0,"target_label":"U11","target_user_id":11}
[0004] t=1797122626 check:check mute:capability: expected='mute' actual='mute' OK
[0005] t=1797122626 check:check mute:duration: expected=3600 actual=3600 OK
[0006] t=1797122626 check:check mute:target: expected=11 actual=11 OK
[0007] t=1797122626 check:check mute:price: expected=0 actual=0 OK
[0008] t=1797122626 check:check mute:confirm_label: expected='Подтвердить бесплатно' actual='Начать голосование' MISMATCH
[0009] t=1797122626 product_semantic:intake_confirm {"case":"mute","free_authorized":true,"invoice_sent":false,"order_id":"c0bc9814f0979ad6245f50c89141c2b4","reason":"","status":"purchased"}
[0010] t=1797122626 check:check mute:confirmed: expected='purchased' actual='purchased' OK
[0011] t=1797122626 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797123226
[0012] t=1797122626 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0013] t=1797122626 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0014] t=1797122626 product_lifecycle:vote_published {"case":"mute","closes_at":1797123226,"poll_id":"poll-1","question":"Замутить U11 на 1 час?","vote_id":"6785c6b4c049459f89c849da9dc1f475"}
[0015] t=1797122626 virtual_telegram:ballot user=7001 poll=poll-1 options=[0]
[0016] t=1797122626 virtual_telegram:ballot user=12 poll=poll-1 options=[0]
[0017] t=1797122626 virtual_telegram:ballot user=13 poll=poll-1 options=[0]
[0018] t=1797123227 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797123226 total=3
[0019] t=1797123227 virtual_telegram:poll_stopped {"closed_at":1797123227,"message_id":1001,"poll_id":"poll-1","total":3}
[0020] t=1797123227 virtual_telegram:restriction_applied user=11 status=restricted until_date=1797126827
[0021] t=1797123227 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='Голосование прошло: 3 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0022] t=1797123227 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0023] t=1797123227 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0024] t=1797123227 product_lifecycle:vote_finalized {"approved":true,"case":"mute","effect_capability":"mute","effect_reason":"","effect_state":"applied","no":0,"state":"executed","vote_id":"6785c6b4c049459f89c849da9dc1f475","yes":3}
[0025] t=1797123227 check:check mute:vote_executed: expected='executed' actual='executed' OK
[0026] t=1797123227 check:check mute:vote_approved: expected=True actual=True OK
[0027] t=1797123227 check:check mute:effect_capability: expected='mute' actual='mute' OK
[0028] t=1797123227 check:check mute:effect_applied: expected='applied' actual='applied' OK
[0029] t=1797123227 virtual_telegram:target_state {"case":"mute","permissions":{"can_add_web_page_previews":false,"can_send_audios":false,"can_send_documents":false,"can_send_messages":false,"can_send_other_messages":false,"can_send_photos":false,"can_send_polls":false,"can_send_video_notes":false,"can_send_videos":false,"can_send_voice_notes":false},"status":"restricted","until_date":1797126827,"user_id":11}
[0030] t=1797123227 check:check mute:target_status: expected='restricted' actual='restricted' OK
[0031] t=1797123227 check:check mute:perm:can_send_messages: expected=False actual=False OK
[0032] t=1797123227 check:check mute:order_delivered: expected='delivered' actual='delivered' OK
[0033] t=1797123227 check:check mute:ledger_unchanged: expected=0 actual=0 OK
[0034] t=1797123227 check:semantic_case_result {"capability":"mute","case":"mute","duration_seconds":3600,"ok":false,"order_id":"c0bc9814f0979ad6245f50c89141c2b4","status":"delivered","target_user_id":11}
[0035] t=1797123227 virtual_participant:user_message {"name":"U7001","text":"запрети U12 отправлять медиа на неделю","user_id":7001}
[0036] t=1797123227 product_semantic:intake_describe {"case":"media_restrict","missing":[],"question":"","reason":"","status":"preview"}
[0037] t=1797123227 product_semantic:intake_preview {"buttons":["Начать голосование","Изменить","Отмена"],"capability":"media_restrict","case":"media_restrict","duration_seconds":604800,"free":true,"price_xtr":0,"target_label":"U12","target_user_id":12}
[0038] t=1797123227 check:check media_restrict:capability: expected='media_restrict' actual='media_restrict' OK
[0039] t=1797123227 check:check media_restrict:duration: expected=604800 actual=604800 OK
[0040] t=1797123227 check:check media_restrict:target: expected=12 actual=12 OK
[0041] t=1797123227 check:check media_restrict:price: expected=0 actual=0 OK
[0042] t=1797123227 check:check media_restrict:confirm_label: expected='Подтвердить бесплатно' actual='Начать голосование' MISMATCH
[0043] t=1797123227 product_semantic:intake_confirm {"case":"media_restrict","free_authorized":true,"invoice_sent":false,"order_id":"a97338006bb95639a6a701a7093d2654","reason":"","status":"purchased"}
[0044] t=1797123227 check:check media_restrict:confirmed: expected='purchased' actual='purchased' OK
[0045] t=1797123227 virtual_telegram:poll_created poll=poll-2 msg=1004 open_period=3600 closes_at=1797126827
[0046] t=1797123227 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1004}
[0047] t=1797123227 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0048] t=1797123227 product_lifecycle:vote_published {"case":"media_restrict","closes_at":1797126827,"poll_id":"poll-2","question":"Запретить U12 отправлять медиа на 7 дней?","vote_id":"e2e58f56b0b74dfe9fac2a43827bea0a"}
[0049] t=1797123227 virtual_telegram:ballot user=7001 poll=poll-2 options=[0]
[0050] t=1797123227 virtual_telegram:ballot user=11 poll=poll-2 options=[0]
[0051] t=1797123227 virtual_telegram:ballot user=13 poll=poll-2 options=[0]
[0052] t=1797126828 virtual_telegram:poll_closed_by_timer poll=poll-2 closed_at=1797126827 total=3
[0053] t=1797126828 virtual_telegram:restriction_expired user=11 status=member until_date=1797126827
[0054] t=1797126828 virtual_telegram:poll_stopped {"closed_at":1797126828,"message_id":1004,"poll_id":"poll-2","total":3}
[0055] t=1797126828 virtual_telegram:restriction_applied user=12 status=restricted until_date=1797731628
[0056] t=1797126828 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=1004 text='Голосование прошло: 3 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0057] t=1797126828 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1005}
[0058] t=1797126828 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1004}
[0059] t=1797126828 product_lifecycle:vote_finalized {"approved":true,"case":"media_restrict","effect_capability":"media_restrict","effect_reason":"","effect_state":"applied","no":0,"state":"executed","vote_id":"e2e58f56b0b74dfe9fac2a43827bea0a","yes":3}
[0060] t=1797126828 check:check media_restrict:vote_executed: expected='executed' actual='executed' OK
[0061] t=1797126828 check:check media_restrict:vote_approved: expected=True actual=True OK
[0062] t=1797126828 check:check media_restrict:effect_capability: expected='media_restrict' actual='media_restrict' OK
[0063] t=1797126828 check:check media_restrict:effect_applied: expected='applied' actual='applied' OK
[0064] t=1797126828 virtual_telegram:target_state {"case":"media_restrict","permissions":{"can_add_web_page_previews":true,"can_send_audios":false,"can_send_documents":false,"can_send_messages":true,"can_send_other_messages":false,"can_send_photos":false,"can_send_polls":true,"can_send_video_notes":false,"can_send_videos":false,"can_send_voice_notes":false},"status":"restricted","until_date":1797731628,"user_id":12}
[0065] t=1797126828 check:check media_restrict:target_status: expected='restricted' actual='restricted' OK
[0066] t=1797126828 check:check media_restrict:perm:can_send_messages: expected=True actual=True OK
[0067] t=1797126828 check:check media_restrict:perm:can_send_photos: expected=False actual=False OK
[0068] t=1797126828 check:check media_restrict:perm:can_send_videos: expected=False actual=False OK
[0069] t=1797126828 check:check media_restrict:order_delivered: expected='delivered' actual='delivered' OK
[0070] t=1797126828 check:check media_restrict:ledger_unchanged: expected=0 actual=0 OK
[0071] t=1797126828 check:semantic_case_result {"capability":"media_restrict","case":"media_restrict","duration_seconds":604800,"ok":false,"order_id":"a97338006bb95639a6a701a7093d2654","status":"delivered","target_user_id":12}
[0072] t=1797126828 virtual_participant:user_message {"name":"U7001","text":"сними запрет медиа с U12","user_id":7001}
[0073] t=1797126828 product_semantic:intake_describe {"case":"media_allow","missing":[],"question":"","reason":"","status":"preview"}
[0074] t=1797126828 product_semantic:intake_preview {"buttons":["Начать голосование","Изменить","Отмена"],"capability":"media_allow","case":"media_allow","duration_seconds":null,"free":true,"price_xtr":0,"target_label":"U12","target_user_id":12}
[0075] t=1797126828 check:check media_allow:capability: expected='media_allow' actual='media_allow' OK
[0076] t=1797126828 check:check media_allow:duration: expected=None actual=None OK
[0077] t=1797126828 check:check media_allow:target: expected=12 actual=12 OK
[0078] t=1797126828 check:check media_allow:price: expected=0 actual=0 OK
[0079] t=1797126828 check:check media_allow:confirm_label: expected='Подтвердить бесплатно' actual='Начать голосование' MISMATCH
[0080] t=1797126828 product_semantic:intake_confirm {"case":"media_allow","free_authorized":true,"invoice_sent":false,"order_id":"d772d072cb059cb45f72b0007f9d5511","reason":"","status":"purchased"}
[0081] t=1797126828 check:check media_allow:confirmed: expected='purchased' actual='purchased' OK
[0082] t=1797126828 virtual_telegram:poll_created poll=poll-3 msg=1007 open_period=600 closes_at=1797127428
[0083] t=1797126828 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1007}
[0084] t=1797126828 virtual_telegram:message_sent chat=-1005778012842 msg=1008 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0085] t=1797126828 product_lifecycle:vote_published {"case":"media_allow","closes_at":1797127428,"poll_id":"poll-3","question":"Снять запрет медиа с U12?","vote_id":"03546a2ecad543c78d99c0d82a65668a"}
[0086] t=1797126828 virtual_telegram:ballot user=7001 poll=poll-3 options=[0]
[0087] t=1797126828 virtual_telegram:ballot user=11 poll=poll-3 options=[0]
[0088] t=1797126828 virtual_telegram:ballot user=13 poll=poll-3 options=[0]
[0089] t=1797127429 virtual_telegram:poll_closed_by_timer poll=poll-3 closed_at=1797127428 total=3
[0090] t=1797127429 virtual_telegram:poll_stopped {"closed_at":1797127429,"message_id":1007,"poll_id":"poll-3","total":3}
[0091] t=1797127429 virtual_telegram:restriction_applied user=12 status=member until_date=0
[0092] t=1797127429 virtual_telegram:message_sent chat=-1005778012842 msg=1009 reply_to=1007 text='Голосование прошло: 3 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0093] t=1797127429 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1008}
[0094] t=1797127429 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1007}
[0095] t=1797127429 product_lifecycle:vote_finalized {"approved":true,"case":"media_allow","effect_capability":"media_allow","effect_reason":"","effect_state":"applied","no":0,"state":"executed","vote_id":"03546a2ecad543c78d99c0d82a65668a","yes":3}
[0096] t=1797127429 check:check media_allow:vote_executed: expected='executed' actual='executed' OK
[0097] t=1797127429 check:check media_allow:vote_approved: expected=True actual=True OK
[0098] t=1797127429 check:check media_allow:effect_capability: expected='media_allow' actual='media_allow' OK
[0099] t=1797127429 check:check media_allow:effect_applied: expected='applied' actual='applied' OK
[0100] t=1797127429 virtual_telegram:target_state {"case":"media_allow","permissions":{"can_add_web_page_previews":true,"can_send_audios":true,"can_send_documents":true,"can_send_messages":true,"can_send_other_messages":true,"can_send_photos":true,"can_send_polls":true,"can_send_video_notes":true,"can_send_videos":true,"can_send_voice_notes":true},"status":"member","until_date":0,"user_id":12}
[0101] t=1797127429 check:check media_allow:target_status: expected='member' actual='member' OK
[0102] t=1797127429 check:check media_allow:perm:can_send_messages: expected=True actual=True OK
[0103] t=1797127429 check:check media_allow:perm:can_send_photos: expected=True actual=True OK
[0104] t=1797127429 check:check media_allow:order_delivered: expected='delivered' actual='delivered' OK
[0105] t=1797127429 check:check media_allow:ledger_unchanged: expected=0 actual=0 OK
[0106] t=1797127429 check:semantic_case_result {"capability":"media_allow","case":"media_allow","duration_seconds":null,"ok":false,"order_id":"d772d072cb059cb45f72b0007f9d5511","status":"delivered","target_user_id":12}
[0107] t=1797127429 scenario:error AssertionError: [('mute', None, {'describe': {'status': 'preview', 'reason': '', 'question': '', 'missing': [], ...}, 'preview': {'cap...ns': {'can_send_messages': True, 'can_send_audios': True, 'can_send_documents': True, 'can_send_photos': True, ...}}})]
assert False
 +  where False = all(<generator object test_virtual_semantic_stand_real_path_with_frozen_transport.<locals>.<genexpr> at 0x76627cee2680>)
[0108] t=1797127429 check:verdict verdict=FAIL
