# Virtual Telegram run vtsim-20261212T020043Z-virtual-semantic-stand-84ed86

- Scenario: virtual-semantic-stand
- Verdict: PASS
- Seed: 2026
- Commit: 962a6016c
- Checks: 48 (48 ok)

- Final virtual time: 1797045646

[0001] t=1797040843 virtual_participant:user_message {"name":"U7001","text":"замуть U11 на час","user_id":7001}
[0002] t=1797040843 product_semantic:intake_describe {"case":"mute","missing":[],"question":"","reason":"","status":"preview"}
[0003] t=1797040843 product_semantic:intake_preview {"buttons":["Подтвердить и оплатить","Изменить действие","Отмена"],"capability":"mute","case":"mute","duration_seconds":3600,"free":false,"price_xtr":75,"target_label":"U11","target_user_id":11}
[0004] t=1797040843 check:check mute:capability: expected='mute' actual='mute' OK
[0005] t=1797040843 check:check mute:duration: expected=3600 actual=3600 OK
[0006] t=1797040843 check:check mute:target: expected=11 actual=11 OK
[0007] t=1797040843 check:check mute:price: expected=75 actual=75 OK
[0008] t=1797040843 check:check mute:confirm_label: expected='Подтвердить и оплатить' actual='Подтвердить и оплатить' OK
[0009] t=1797040843 product_semantic:intake_confirm {"case":"mute","free_authorized":false,"invoice_sent":true,"order_id":"2b15449c2b411aa69214a18d3f0d0a28","reason":"","status":"purchased"}
[0010] t=1797040843 check:check mute:confirmed: expected='purchased' actual='purchased' OK
[0011] t=1797040843 product_payment_boundary:stars_payment {"amount_xtr":75,"case":"mute","enqueued":true,"reason":null}
[0012] t=1797040843 check:check mute:payment_enqueued: expected=True actual=True OK
[0013] t=1797040843 virtual_telegram:poll_created poll=poll-1 msg=1002 open_period=600 closes_at=1797041443
[0014] t=1797040843 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1002}
[0015] t=1797040843 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Оплачено: 75 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0016] t=1797040843 product_lifecycle:vote_published {"case":"mute","closes_at":1797041443,"poll_id":"poll-1","question":"Замутить U11 на 1 ч?","vote_id":"efa97ed21427411c8d5114ccb975bde3"}
[0017] t=1797040843 virtual_telegram:ballot user=7001 poll=poll-1 options=[0]
[0018] t=1797040843 virtual_telegram:ballot user=12 poll=poll-1 options=[0]
[0019] t=1797040843 virtual_telegram:ballot user=13 poll=poll-1 options=[0]
[0020] t=1797041444 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797041443 total=3
[0021] t=1797041444 virtual_telegram:poll_stopped {"closed_at":1797041444,"message_id":1002,"poll_id":"poll-1","total":3}
[0022] t=1797041444 virtual_telegram:restriction_applied user=11 status=restricted until_date=1797045044
[0023] t=1797041444 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=1002 text='Голосование прошло: 3 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0024] t=1797041444 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1003}
[0025] t=1797041444 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1002}
[0026] t=1797041444 product_lifecycle:vote_finalized {"approved":true,"case":"mute","effect_capability":"mute","effect_reason":"","effect_state":"applied","no":0,"state":"executed","vote_id":"efa97ed21427411c8d5114ccb975bde3","yes":3}
[0027] t=1797041444 check:check mute:vote_executed: expected='executed' actual='executed' OK
[0028] t=1797041444 check:check mute:vote_approved: expected=True actual=True OK
[0029] t=1797041444 check:check mute:effect_capability: expected='mute' actual='mute' OK
[0030] t=1797041444 check:check mute:effect_applied: expected='applied' actual='applied' OK
[0031] t=1797041444 virtual_telegram:target_state {"case":"mute","permissions":{"can_add_web_page_previews":false,"can_send_audios":false,"can_send_documents":false,"can_send_messages":false,"can_send_other_messages":false,"can_send_photos":false,"can_send_polls":false,"can_send_video_notes":false,"can_send_videos":false,"can_send_voice_notes":false},"status":"restricted","until_date":1797045044,"user_id":11}
[0032] t=1797041444 check:check mute:target_status: expected='restricted' actual='restricted' OK
[0033] t=1797041444 check:check mute:perm:can_send_messages: expected=False actual=False OK
[0034] t=1797041444 check:check mute:order_delivered: expected='delivered' actual='delivered' OK
[0035] t=1797041444 check:check mute:ledger_credit: expected=75 actual=75 OK
[0036] t=1797041444 check:semantic_case_result {"capability":"mute","case":"mute","duration_seconds":3600,"ok":true,"order_id":"2b15449c2b411aa69214a18d3f0d0a28","status":"delivered","target_user_id":11}
[0037] t=1797041444 product_semantic:llm_call {"model":"deepseek/deepseek-v4.1-flash-1017-uncensored","stage":"shop_moderation_intent","status":"ok","summary":"purpose=shop_moderation_intent; out_chars=268; case=mute"}
[0038] t=1797041444 virtual_participant:user_message {"name":"U7001","text":"запрети U12 отправлять медиа на неделю","user_id":7001}
[0039] t=1797041444 product_semantic:intake_describe {"case":"media_restrict","missing":[],"question":"","reason":"","status":"preview"}
[0040] t=1797041444 product_semantic:intake_preview {"buttons":["Подтвердить и оплатить","Изменить действие","Отмена"],"capability":"media_restrict","case":"media_restrict","duration_seconds":604800,"free":false,"price_xtr":75,"target_label":"U12","target_user_id":12}
[0041] t=1797041444 check:check media_restrict:capability: expected='media_restrict' actual='media_restrict' OK
[0042] t=1797041444 check:check media_restrict:duration: expected=604800 actual=604800 OK
[0043] t=1797041444 check:check media_restrict:target: expected=12 actual=12 OK
[0044] t=1797041444 check:check media_restrict:price: expected=75 actual=75 OK
[0045] t=1797041444 check:check media_restrict:confirm_label: expected='Подтвердить и оплатить' actual='Подтвердить и оплатить' OK
[0046] t=1797041444 product_semantic:intake_confirm {"case":"media_restrict","free_authorized":false,"invoice_sent":true,"order_id":"3e66916e3380974670588356d607cf28","reason":"","status":"purchased"}
[0047] t=1797041444 check:check media_restrict:confirmed: expected='purchased' actual='purchased' OK
[0048] t=1797041444 product_payment_boundary:stars_payment {"amount_xtr":75,"case":"media_restrict","enqueued":true,"reason":null}
[0049] t=1797041444 check:check media_restrict:payment_enqueued: expected=True actual=True OK
[0050] t=1797041444 virtual_telegram:poll_created poll=poll-2 msg=1006 open_period=3600 closes_at=1797045044
[0051] t=1797041444 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1006}
[0052] t=1797041444 virtual_telegram:message_sent chat=-1005778012842 msg=1007 reply_to=None text='Оплачено: 75 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0053] t=1797041444 product_lifecycle:vote_published {"case":"media_restrict","closes_at":1797045044,"poll_id":"poll-2","question":"Запретить U12 отправлять медиа на срок 7 дн.?","vote_id":"96dd54fa2dbc430790097a87550c7d4f"}
[0054] t=1797041444 virtual_telegram:ballot user=7001 poll=poll-2 options=[0]
[0055] t=1797041444 virtual_telegram:ballot user=11 poll=poll-2 options=[0]
[0056] t=1797041444 virtual_telegram:ballot user=13 poll=poll-2 options=[0]
[0057] t=1797045045 virtual_telegram:poll_closed_by_timer poll=poll-2 closed_at=1797045044 total=3
[0058] t=1797045045 virtual_telegram:restriction_expired user=11 status=member until_date=1797045044
[0059] t=1797045045 virtual_telegram:poll_stopped {"closed_at":1797045045,"message_id":1006,"poll_id":"poll-2","total":3}
[0060] t=1797045045 virtual_telegram:restriction_applied user=12 status=restricted until_date=1797649845
[0061] t=1797045045 virtual_telegram:message_sent chat=-1005778012842 msg=1008 reply_to=1006 text='Голосование прошло: 3 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0062] t=1797045045 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1007}
[0063] t=1797045045 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1006}
[0064] t=1797045045 product_lifecycle:vote_finalized {"approved":true,"case":"media_restrict","effect_capability":"media_restrict","effect_reason":"","effect_state":"applied","no":0,"state":"executed","vote_id":"96dd54fa2dbc430790097a87550c7d4f","yes":3}
[0065] t=1797045045 check:check media_restrict:vote_executed: expected='executed' actual='executed' OK
[0066] t=1797045045 check:check media_restrict:vote_approved: expected=True actual=True OK
[0067] t=1797045045 check:check media_restrict:effect_capability: expected='media_restrict' actual='media_restrict' OK
[0068] t=1797045045 check:check media_restrict:effect_applied: expected='applied' actual='applied' OK
[0069] t=1797045045 virtual_telegram:target_state {"case":"media_restrict","permissions":{"can_add_web_page_previews":true,"can_send_audios":false,"can_send_documents":false,"can_send_messages":true,"can_send_other_messages":false,"can_send_photos":false,"can_send_polls":true,"can_send_video_notes":false,"can_send_videos":false,"can_send_voice_notes":false},"status":"restricted","until_date":1797649845,"user_id":12}
[0070] t=1797045045 check:check media_restrict:target_status: expected='restricted' actual='restricted' OK
[0071] t=1797045045 check:check media_restrict:perm:can_send_messages: expected=True actual=True OK
[0072] t=1797045045 check:check media_restrict:perm:can_send_photos: expected=False actual=False OK
[0073] t=1797045045 check:check media_restrict:perm:can_send_videos: expected=False actual=False OK
[0074] t=1797045045 check:check media_restrict:order_delivered: expected='delivered' actual='delivered' OK
[0075] t=1797045045 check:check media_restrict:ledger_credit: expected=75 actual=75 OK
[0076] t=1797045045 check:semantic_case_result {"capability":"media_restrict","case":"media_restrict","duration_seconds":604800,"ok":true,"order_id":"3e66916e3380974670588356d607cf28","status":"delivered","target_user_id":12}
[0077] t=1797045045 product_semantic:llm_call {"model":"deepseek/deepseek-v4.1-flash-1017-uncensored","stage":"shop_moderation_intent","status":"ok","summary":"purpose=shop_moderation_intent; out_chars=279; case=media_restrict"}
[0078] t=1797045045 virtual_participant:user_message {"name":"U7001","text":"сними запрет медиа с U12","user_id":7001}
[0079] t=1797045045 product_semantic:intake_describe {"case":"media_allow","missing":[],"question":"","reason":"","status":"preview"}
[0080] t=1797045045 product_semantic:intake_preview {"buttons":["Подтвердить и оплатить","Изменить действие","Отмена"],"capability":"media_allow","case":"media_allow","duration_seconds":null,"free":false,"price_xtr":75,"target_label":"U12","target_user_id":12}
[0081] t=1797045045 check:check media_allow:capability: expected='media_allow' actual='media_allow' OK
[0082] t=1797045045 check:check media_allow:duration: expected=None actual=None OK
[0083] t=1797045045 check:check media_allow:target: expected=12 actual=12 OK
[0084] t=1797045045 check:check media_allow:price: expected=75 actual=75 OK
[0085] t=1797045045 check:check media_allow:confirm_label: expected='Подтвердить и оплатить' actual='Подтвердить и оплатить' OK
[0086] t=1797045045 product_semantic:intake_confirm {"case":"media_allow","free_authorized":false,"invoice_sent":true,"order_id":"d48f517eeb93c3b9963967c1663ad855","reason":"","status":"purchased"}
[0087] t=1797045045 check:check media_allow:confirmed: expected='purchased' actual='purchased' OK
[0088] t=1797045045 product_payment_boundary:stars_payment {"amount_xtr":75,"case":"media_allow","enqueued":true,"reason":null}
[0089] t=1797045045 check:check media_allow:payment_enqueued: expected=True actual=True OK
[0090] t=1797045045 virtual_telegram:poll_created poll=poll-3 msg=1010 open_period=600 closes_at=1797045645
[0091] t=1797045045 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1010}
[0092] t=1797045045 virtual_telegram:message_sent chat=-1005778012842 msg=1011 reply_to=None text='Оплачено: 75 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0093] t=1797045045 product_lifecycle:vote_published {"case":"media_allow","closes_at":1797045645,"poll_id":"poll-3","question":"Снять запрет медиа с U12?","vote_id":"cb21067d04f741ab8e2e646520f02caa"}
[0094] t=1797045045 virtual_telegram:ballot user=7001 poll=poll-3 options=[0]
[0095] t=1797045045 virtual_telegram:ballot user=11 poll=poll-3 options=[0]
[0096] t=1797045045 virtual_telegram:ballot user=13 poll=poll-3 options=[0]
[0097] t=1797045646 virtual_telegram:poll_closed_by_timer poll=poll-3 closed_at=1797045645 total=3
[0098] t=1797045646 virtual_telegram:poll_stopped {"closed_at":1797045646,"message_id":1010,"poll_id":"poll-3","total":3}
[0099] t=1797045646 virtual_telegram:restriction_applied user=12 status=member until_date=0
[0100] t=1797045646 virtual_telegram:message_sent chat=-1005778012842 msg=1012 reply_to=1010 text='Голосование прошло: 3 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0101] t=1797045646 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1011}
[0102] t=1797045646 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1010}
[0103] t=1797045646 product_lifecycle:vote_finalized {"approved":true,"case":"media_allow","effect_capability":"media_allow","effect_reason":"","effect_state":"applied","no":0,"state":"executed","vote_id":"cb21067d04f741ab8e2e646520f02caa","yes":3}
[0104] t=1797045646 check:check media_allow:vote_executed: expected='executed' actual='executed' OK
[0105] t=1797045646 check:check media_allow:vote_approved: expected=True actual=True OK
[0106] t=1797045646 check:check media_allow:effect_capability: expected='media_allow' actual='media_allow' OK
[0107] t=1797045646 check:check media_allow:effect_applied: expected='applied' actual='applied' OK
[0108] t=1797045646 virtual_telegram:target_state {"case":"media_allow","permissions":{"can_add_web_page_previews":true,"can_send_audios":true,"can_send_documents":true,"can_send_messages":true,"can_send_other_messages":true,"can_send_photos":true,"can_send_polls":true,"can_send_video_notes":true,"can_send_videos":true,"can_send_voice_notes":true},"status":"member","until_date":0,"user_id":12}
[0109] t=1797045646 check:check media_allow:target_status: expected='member' actual='member' OK
[0110] t=1797045646 check:check media_allow:perm:can_send_messages: expected=True actual=True OK
[0111] t=1797045646 check:check media_allow:perm:can_send_photos: expected=True actual=True OK
[0112] t=1797045646 check:check media_allow:order_delivered: expected='delivered' actual='delivered' OK
[0113] t=1797045646 check:check media_allow:ledger_credit: expected=75 actual=75 OK
[0114] t=1797045646 check:semantic_case_result {"capability":"media_allow","case":"media_allow","duration_seconds":null,"ok":true,"order_id":"d48f517eeb93c3b9963967c1663ad855","status":"delivered","target_user_id":12}
[0115] t=1797045646 product_semantic:llm_call {"model":"deepseek/deepseek-v4.1-flash-1017-uncensored","stage":"shop_moderation_intent","status":"ok","summary":"purpose=shop_moderation_intent; out_chars=275; case=media_allow"}
[0116] t=1797045646 check:verdict verdict=PASS
