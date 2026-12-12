# Virtual Telegram run vtsim-20261212T055251Z-semantic-populated-virtual-chat-2ad5de

- Scenario: semantic-populated-virtual-chat
- Verdict: FAIL
- Seed: 77
- Commit: 030696fc8eab0a359cfa241ba7996f1ef2b79648
- Checks: 46 (38 ok)

- Final virtual time: 1797055972

[0001] t=1797054771 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, ограничь @u5005 отправлять сообщения на полтора часа","user_id":7001}
[0002] t=1797054771 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0003] t=1797054771 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Предложение на голосование\nДействие: ограничить отправку сообщений.\nУч'
[0004] t=1797054771 product_panel:intake_preview {"capability":"mute","case":"p1_mute","duration_seconds":5400,"panel_token_present":true,"price_xtr":75,"state":"preview","target_user_id":5005}
[0005] t=1797054771 check:check p1_mute:preview: expected='preview' actual='preview' OK
[0006] t=1797054771 check:check p1_mute:capability: expected='mute' actual='mute' OK
[0007] t=1797054771 check:check p1_mute:duration: expected=5400 actual=5400 OK
[0008] t=1797054771 check:check p1_mute:target: expected=5005 actual=5005 OK
[0009] t=1797054771 check:check p1_mute:price: expected=75 actual=75 OK
[0010] t=1797054771 check:check p1_mute:confirm_current_token: expected='2ab50ea6' actual='2ab50ea6' OK
[0011] t=1797054771 check:check p1_mute:cancel_current_token: expected='2ab50ea6' actual='2ab50ea6' OK
[0012] t=1797054771 virtual_participant:button_pressed {"data":"sp:ic:2ab50ea6:430d336ff953","message_id":1001,"user_id":7001}
[0013] t=1797054771 virtual_telegram:invoice_sent {"amount_xtr":75,"currency":"XTR","invoice_id":"inv-1","invoice_payload":"v1|d57f2cdc77efd0984ddc5ab978119070|UU7RZTGDOuo_KY0G|75|N16nDl2dm-O1pYoIF6cHhA","message_id":1002,"title":"Модерация"}
[0014] t=1797054771 check:check p1_mute:confirmed: expected='purchased' actual='purchased' OK
[0015] t=1797054771 virtual_telegram:precheckout_answered {"error_message":null,"invoice_payload":"v1|d57f2cdc77efd0984ddc5ab978119070|UU7RZTGDOuo_KY0G|75|N16nDl2dm-O1pYoIF6cHhA","ok":true,"query_id":"pcq-1"}
[0016] t=1797054771 virtual_telegram:star_payment {"amount_xtr":75,"bot_balance":75,"buyer_balance":9925,"invoice_payload":"v1|d57f2cdc77efd0984ddc5ab978119070|UU7RZTGDOuo_KY0G|75|N16nDl2dm-O1pYoIF6cHhA","transaction_id":"tgstar-000001","user_id":7001}
[0017] t=1797054771 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='Оплата получена. Запускаю заказ.'
[0018] t=1797054771 product_payment_boundary:stars_payment {"amount_xtr":75,"case":"p1_mute","invoice_order_id":"d57f2cdc77efd0984ddc5ab978119070","paid":true,"pre_checkout_ok":true,"reason":""}
[0019] t=1797054771 check:check p1_mute:invoice_order: expected='d57f2cdc77efd0984ddc5ab978119070' actual='d57f2cdc77efd0984ddc5ab978119070' OK
[0020] t=1797054771 check:check p1_mute:precheckout_ok: expected=True actual=True OK
[0021] t=1797054771 check:check p1_mute:payment_paid: expected=True actual=True OK
[0022] t=1797054771 virtual_telegram:poll_created poll=poll-1 msg=1005 open_period=1200 closes_at=1797055971
[0023] t=1797054771 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1005}
[0024] t=1797054771 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=None text='Оплачено: 75 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0025] t=1797054771 product_lifecycle:vote_published {"case":"p1_mute","closes_at":1797055971,"poll_id":"poll-1","question":"Замутить Лёха на 90 мин?","vote_id":"bda1aef6db9a4291b861ebd020b3a5b4"}
[0026] t=1797054771 virtual_telegram:ballot user=7001 poll=poll-1 options=[0]
[0027] t=1797054771 virtual_telegram:ballot user=7002 poll=poll-1 options=[0]
[0028] t=1797054771 virtual_telegram:ballot user=7003 poll=poll-1 options=[0]
[0029] t=1797055972 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797055971 total=3
[0030] t=1797055972 virtual_telegram:poll_stopped {"closed_at":1797055972,"message_id":1005,"poll_id":"poll-1","total":3}
[0031] t=1797055972 virtual_telegram:restriction_applied user=5005 status=restricted until_date=1797061372
[0032] t=1797055972 virtual_telegram:message_sent chat=-1005778012842 msg=1007 reply_to=1005 text='<b>Лёха</b> (#5005) уходит в <b>мут на 90 минут</b>, до <b>12:42 по Ек'
[0033] t=1797055972 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1006}
[0034] t=1797055972 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1005}
[0035] t=1797055972 product_lifecycle:vote_finalized {"approved":true,"case":"p1_mute","effect_capability":"mute","effect_reason":"","effect_state":"applied","no":0,"state":"executed","vote_id":"bda1aef6db9a4291b861ebd020b3a5b4","yes":3}
[0036] t=1797055972 check:check p1_mute:vote_executed: expected='executed' actual='executed' OK
[0037] t=1797055972 check:check p1_mute:vote_approved: expected=True actual=True OK
[0038] t=1797055972 check:check p1_mute:vote_yes: expected=3 actual=3 OK
[0039] t=1797055972 check:check p1_mute:vote_no: expected=0 actual=0 OK
[0040] t=1797055972 check:check p1_mute:effect_capability: expected='mute' actual='mute' OK
[0041] t=1797055972 check:check p1_mute:effect_applied: expected='applied' actual='applied' OK
[0042] t=1797055972 virtual_telegram:target_state {"case":"p1_mute","permissions":{"can_add_web_page_previews":false,"can_send_audios":false,"can_send_documents":false,"can_send_messages":false,"can_send_other_messages":false,"can_send_photos":false,"can_send_polls":false,"can_send_video_notes":false,"can_send_videos":false,"can_send_voice_notes":false},"status":"restricted","until_date":1797061372,"user_id":5005}
[0043] t=1797055972 check:check p1_mute:target_status: expected='restricted' actual='restricted' OK
[0044] t=1797055972 check:check p1_mute:permissions_declared: expected=[] actual=[] OK
[0045] t=1797055972 check:check p1_mute:perm:can_send_messages: expected=False actual=False OK
[0046] t=1797055972 check:check p1_mute:perm:can_send_audios: expected=False actual=False OK
[0047] t=1797055972 check:check p1_mute:perm:can_send_documents: expected=False actual=False OK
[0048] t=1797055972 check:check p1_mute:perm:can_send_photos: expected=False actual=False OK
[0049] t=1797055972 check:check p1_mute:perm:can_send_videos: expected=False actual=False OK
[0050] t=1797055972 check:check p1_mute:perm:can_send_video_notes: expected=False actual=False OK
[0051] t=1797055972 check:check p1_mute:perm:can_send_voice_notes: expected=False actual=False OK
[0052] t=1797055972 check:check p1_mute:perm:can_send_polls: expected=False actual=False OK
[0053] t=1797055972 check:check p1_mute:perm:can_send_other_messages: expected=False actual=False OK
[0054] t=1797055972 check:check p1_mute:perm:can_add_web_page_previews: expected=False actual=False OK
[0055] t=1797055972 check:check p1_mute:target_until: expected=1797061372 actual=1797061372 OK
[0056] t=1797055972 check:check p1_mute:order_delivered: expected='delivered' actual='delivered' OK
[0057] t=1797055972 check:check p1_mute:ledger_credit: expected=75 actual=75 OK
[0058] t=1797055972 check:semantic_case_result {"capability":"mute","case":"p1_mute","duration_seconds":5400,"ok":true,"order_id":"d57f2cdc77efd0984ddc5ab978119070","status":"delivered","target_user_id":5005}
[0059] t=1797055972 virtual_participant:user_message {"message_id":5002,"name":"Ирина","text":"Бот, запрети @u6003 присылать фото и видео на двое суток","user_id":7001}
[0060] t=1797055972 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0061] t=1797055972 virtual_telegram:message_sent chat=-1005778012842 msg=1008 reply_to=5002 text='Это условие относится к длительному удалению сообщений; для выбранного'
[0062] t=1797055972 product_panel:intake_preview {"capability":"media_restrict","case":"p2_media_restrict","duration_seconds":172800,"panel_token_present":true,"price_xtr":null,"state":"collecting","target_user_id":6003}
[0063] t=1797055972 check:check p2_media_restrict:preview: expected='preview' actual='collecting' MISMATCH
[0064] t=1797055972 check:check p2_media_restrict:capability: expected='media_restrict' actual='media_restrict' OK
[0065] t=1797055972 check:check p2_media_restrict:duration: expected=172800 actual=172800 OK
[0066] t=1797055972 check:check p2_media_restrict:target: expected=6003 actual=6003 OK
[0067] t=1797055972 check:check p2_media_restrict:price: expected=75 actual=0 MISMATCH
[0068] t=1797055972 check:check p2_media_restrict:confirm_current_token: expected='c98dcfe0' actual='' MISMATCH
[0069] t=1797055972 check:check p2_media_restrict:cancel_current_token: expected='c98dcfe0' actual='c98dcfe0' OK
[0070] t=1797055972 check:semantic_case_result {"case":"p2_media_restrict","ok":false,"reason":"no current sp:ic confirm button"}
[0071] t=1797055972 virtual_participant:user_message {"message_id":5003,"name":"Ирина","text":"Бот, снова разреши @u6003 отправлять медиа","user_id":7001}
[0072] t=1797055972 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0073] t=1797055972 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1008}
[0074] t=1797055972 virtual_telegram:message_sent chat=-1005778012842 msg=1009 reply_to=5003 text='Участник сейчас не ограничен; снимать нечего.'
[0075] t=1797055972 product_panel:intake_preview {"capability":null,"case":"p3_media_allow","duration_seconds":null,"panel_token_present":true,"price_xtr":null,"state":null,"target_user_id":null}
[0076] t=1797055972 check:check p3_media_allow:preview: expected='preview' actual=None MISMATCH
[0077] t=1797055972 check:check p3_media_allow:capability: expected='media_allow' actual=None MISMATCH
[0078] t=1797055972 check:check p3_media_allow:duration: expected=None actual=None OK
[0079] t=1797055972 check:check p3_media_allow:target: expected=6003 actual=None MISMATCH
[0080] t=1797055972 check:check p3_media_allow:price: expected=75 actual=0 MISMATCH
[0081] t=1797055972 check:check p3_media_allow:confirm_current_token: expected='54161980' actual='' MISMATCH
[0082] t=1797055972 check:check p3_media_allow:cancel_current_token: expected='54161980' actual='54161980' OK
[0083] t=1797055972 check:semantic_case_result {"case":"p3_media_allow","ok":false,"reason":"no current sp:ic confirm button"}
[0084] t=1797055972 check:verdict verdict=FAIL
