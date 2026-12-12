# Virtual Telegram run vtsim-20261212T025724Z-virtual-semantic-stand-1b3a95

- Scenario: virtual-semantic-stand
- Verdict: PASS
- Seed: 2026
- Commit: 030696fc8eab0a359cfa241ba7996f1ef2b79648
- Checks: 90 (90 ok)

- Final virtual time: 1797049047

[0001] t=1797044244 virtual_participant:user_message {"name":"U7001","text":"замуть U11 на час","user_id":7001}
[0002] t=1797044244 product_semantic:intake_describe {"case":"mute","missing":[],"question":"","reason":"","status":"preview"}
[0003] t=1797044244 product_semantic:intake_preview {"buttons":["Подтвердить и оплатить","Изменить действие","Отмена"],"capability":"mute","case":"mute","duration_seconds":3600,"free":false,"price_xtr":75,"target_label":"U11","target_user_id":11}
[0004] t=1797044244 check:check mute:capability: expected='mute' actual='mute' OK
[0005] t=1797044244 check:check mute:duration: expected=3600 actual=3600 OK
[0006] t=1797044244 check:check mute:target: expected=11 actual=11 OK
[0007] t=1797044244 check:check mute:price: expected=75 actual=75 OK
[0008] t=1797044244 check:check mute:confirm_label: expected='Подтвердить и оплатить' actual='Подтвердить и оплатить' OK
[0009] t=1797044244 virtual_telegram:invoice_sent {"amount_xtr":75,"currency":"XTR","invoice_id":"inv-1","invoice_payload":"v1|cde06fdb1e6fa8301f1fdffa31543b4d|Um5i-LPNgUvke7ZK|75|H-_WEp2Z-yStfvrpkI3E5w","message_id":1001,"title":"Модерация"}
[0010] t=1797044244 product_semantic:intake_confirm {"case":"mute","free_authorized":false,"invoice_sent":true,"order_id":"cde06fdb1e6fa8301f1fdffa31543b4d","reason":"","status":"purchased"}
[0011] t=1797044244 check:check mute:confirmed: expected='purchased' actual='purchased' OK
[0012] t=1797044244 virtual_telegram:precheckout_answered {"error_message":null,"invoice_payload":"v1|cde06fdb1e6fa8301f1fdffa31543b4d|Um5i-LPNgUvke7ZK|75|H-_WEp2Z-yStfvrpkI3E5w","ok":true,"query_id":"pcq-1"}
[0013] t=1797044244 virtual_telegram:star_payment {"amount_xtr":75,"bot_balance":75,"buyer_balance":9925,"invoice_payload":"v1|cde06fdb1e6fa8301f1fdffa31543b4d|Um5i-LPNgUvke7ZK|75|H-_WEp2Z-yStfvrpkI3E5w","transaction_id":"tgstar-000001","user_id":7001}
[0014] t=1797044244 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Оплата получена. Запускаю заказ.'
[0015] t=1797044244 product_payment_boundary:stars_payment {"amount_xtr":75,"case":"mute","invoice_order_id":"cde06fdb1e6fa8301f1fdffa31543b4d","paid":true,"pre_checkout_ok":true,"reason":""}
[0016] t=1797044244 check:check mute:invoice_order: expected='cde06fdb1e6fa8301f1fdffa31543b4d' actual='cde06fdb1e6fa8301f1fdffa31543b4d' OK
[0017] t=1797044244 check:check mute:precheckout_ok: expected=True actual=True OK
[0018] t=1797044244 check:check mute:payment_paid: expected=True actual=True OK
[0019] t=1797044244 virtual_telegram:poll_created poll=poll-1 msg=1004 open_period=600 closes_at=1797044844
[0020] t=1797044244 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1004}
[0021] t=1797044244 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=None text='Оплачено: 75 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0022] t=1797044244 product_lifecycle:vote_published {"case":"mute","closes_at":1797044844,"poll_id":"poll-1","question":"Замутить U11 на 1 ч?","vote_id":"0c300c2140884f1aace1fa3e08233d1c"}
[0023] t=1797044244 virtual_telegram:ballot user=7001 poll=poll-1 options=[0]
[0024] t=1797044244 virtual_telegram:ballot user=12 poll=poll-1 options=[0]
[0025] t=1797044244 virtual_telegram:ballot user=13 poll=poll-1 options=[0]
[0026] t=1797044845 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797044844 total=3
[0027] t=1797044845 virtual_telegram:poll_stopped {"closed_at":1797044845,"message_id":1004,"poll_id":"poll-1","total":3}
[0028] t=1797044845 virtual_telegram:restriction_applied user=11 status=restricted until_date=1797048445
[0029] t=1797044845 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=1004 text='Голосование прошло: 3 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0030] t=1797044845 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1005}
[0031] t=1797044845 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1004}
[0032] t=1797044845 product_lifecycle:vote_finalized {"approved":true,"case":"mute","effect_capability":"mute","effect_reason":"","effect_state":"applied","no":0,"state":"executed","vote_id":"0c300c2140884f1aace1fa3e08233d1c","yes":3}
[0033] t=1797044845 check:check mute:vote_executed: expected='executed' actual='executed' OK
[0034] t=1797044845 check:check mute:vote_approved: expected=True actual=True OK
[0035] t=1797044845 check:check mute:vote_yes: expected=3 actual=3 OK
[0036] t=1797044845 check:check mute:vote_no: expected=0 actual=0 OK
[0037] t=1797044845 check:check mute:effect_capability: expected='mute' actual='mute' OK
[0038] t=1797044845 check:check mute:effect_applied: expected='applied' actual='applied' OK
[0039] t=1797044845 virtual_telegram:target_state {"case":"mute","permissions":{"can_add_web_page_previews":false,"can_send_audios":false,"can_send_documents":false,"can_send_messages":false,"can_send_other_messages":false,"can_send_photos":false,"can_send_polls":false,"can_send_video_notes":false,"can_send_videos":false,"can_send_voice_notes":false},"status":"restricted","until_date":1797048445,"user_id":11}
[0040] t=1797044845 check:check mute:target_status: expected='restricted' actual='restricted' OK
[0041] t=1797044845 check:check mute:permissions_declared: expected=[] actual=[] OK
[0042] t=1797044845 check:check mute:perm:can_send_messages: expected=False actual=False OK
[0043] t=1797044845 check:check mute:perm:can_send_audios: expected=False actual=False OK
[0044] t=1797044845 check:check mute:perm:can_send_documents: expected=False actual=False OK
[0045] t=1797044845 check:check mute:perm:can_send_photos: expected=False actual=False OK
[0046] t=1797044845 check:check mute:perm:can_send_videos: expected=False actual=False OK
[0047] t=1797044845 check:check mute:perm:can_send_video_notes: expected=False actual=False OK
[0048] t=1797044845 check:check mute:perm:can_send_voice_notes: expected=False actual=False OK
[0049] t=1797044845 check:check mute:perm:can_send_polls: expected=False actual=False OK
[0050] t=1797044845 check:check mute:perm:can_send_other_messages: expected=False actual=False OK
[0051] t=1797044845 check:check mute:perm:can_add_web_page_previews: expected=False actual=False OK
[0052] t=1797044845 check:check mute:target_until: expected=1797048445 actual=1797048445 OK
[0053] t=1797044845 check:check mute:order_delivered: expected='delivered' actual='delivered' OK
[0054] t=1797044845 check:check mute:ledger_credit: expected=75 actual=75 OK
[0055] t=1797044845 check:semantic_case_result {"capability":"mute","case":"mute","duration_seconds":null,"ok":true,"order_id":"cde06fdb1e6fa8301f1fdffa31543b4d","status":"delivered","target_user_id":11}
[0056] t=1797044845 product_semantic:llm_call {"model":"deepseek/deepseek-v4.1-flash-1017-uncensored","stage":"shop_moderation_intent","status":"ok","summary":"purpose=shop_moderation_intent; out_chars=268; case=mute"}
[0057] t=1797044845 virtual_participant:user_message {"name":"U7001","text":"запрети U12 отправлять медиа на неделю","user_id":7001}
[0058] t=1797044845 product_semantic:intake_describe {"case":"media_restrict","missing":[],"question":"","reason":"","status":"preview"}
[0059] t=1797044845 product_semantic:intake_preview {"buttons":["Подтвердить и оплатить","Изменить действие","Отмена"],"capability":"media_restrict","case":"media_restrict","duration_seconds":604800,"free":false,"price_xtr":75,"target_label":"U12","target_user_id":12}
[0060] t=1797044845 check:check media_restrict:capability: expected='media_restrict' actual='media_restrict' OK
[0061] t=1797044845 check:check media_restrict:duration: expected=604800 actual=604800 OK
[0062] t=1797044845 check:check media_restrict:target: expected=12 actual=12 OK
[0063] t=1797044845 check:check media_restrict:price: expected=75 actual=75 OK
[0064] t=1797044845 check:check media_restrict:confirm_label: expected='Подтвердить и оплатить' actual='Подтвердить и оплатить' OK
[0065] t=1797044845 virtual_telegram:invoice_sent {"amount_xtr":75,"currency":"XTR","invoice_id":"inv-2","invoice_payload":"v1|9b3d8fa1503d7dc20902f594f548b4f6|VatxKc7G5Xl6lUMb|75|zCAL1dhXA4iTPv4bIbT0Rw","message_id":1007,"title":"Модерация"}
[0066] t=1797044845 product_semantic:intake_confirm {"case":"media_restrict","free_authorized":false,"invoice_sent":true,"order_id":"9b3d8fa1503d7dc20902f594f548b4f6","reason":"","status":"purchased"}
[0067] t=1797044845 check:check media_restrict:confirmed: expected='purchased' actual='purchased' OK
[0068] t=1797044845 virtual_telegram:precheckout_answered {"error_message":null,"invoice_payload":"v1|9b3d8fa1503d7dc20902f594f548b4f6|VatxKc7G5Xl6lUMb|75|zCAL1dhXA4iTPv4bIbT0Rw","ok":true,"query_id":"pcq-2"}
[0069] t=1797044845 virtual_telegram:star_payment {"amount_xtr":75,"bot_balance":150,"buyer_balance":9850,"invoice_payload":"v1|9b3d8fa1503d7dc20902f594f548b4f6|VatxKc7G5Xl6lUMb|75|zCAL1dhXA4iTPv4bIbT0Rw","transaction_id":"tgstar-000002","user_id":7001}
[0070] t=1797044845 virtual_telegram:message_sent chat=-1005778012842 msg=1009 reply_to=None text='Оплата получена. Запускаю заказ.'
[0071] t=1797044845 product_payment_boundary:stars_payment {"amount_xtr":75,"case":"media_restrict","invoice_order_id":"9b3d8fa1503d7dc20902f594f548b4f6","paid":true,"pre_checkout_ok":true,"reason":""}
[0072] t=1797044845 check:check media_restrict:invoice_order: expected='9b3d8fa1503d7dc20902f594f548b4f6' actual='9b3d8fa1503d7dc20902f594f548b4f6' OK
[0073] t=1797044845 check:check media_restrict:precheckout_ok: expected=True actual=True OK
[0074] t=1797044845 check:check media_restrict:payment_paid: expected=True actual=True OK
[0075] t=1797044845 virtual_telegram:poll_created poll=poll-2 msg=1010 open_period=3600 closes_at=1797048445
[0076] t=1797044845 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1010}
[0077] t=1797044845 virtual_telegram:message_sent chat=-1005778012842 msg=1011 reply_to=None text='Оплачено: 75 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0078] t=1797044845 product_lifecycle:vote_published {"case":"media_restrict","closes_at":1797048445,"poll_id":"poll-2","question":"Запретить U12 отправлять медиа на срок 7 дн.?","vote_id":"81b3f2501a834944855e8bc83f13fedb"}
[0079] t=1797044845 virtual_telegram:ballot user=7001 poll=poll-2 options=[0]
[0080] t=1797044845 virtual_telegram:ballot user=11 poll=poll-2 options=[0]
[0081] t=1797044845 virtual_telegram:ballot user=13 poll=poll-2 options=[0]
[0082] t=1797048446 virtual_telegram:poll_closed_by_timer poll=poll-2 closed_at=1797048445 total=3
[0083] t=1797048446 virtual_telegram:restriction_expired user=11 status=member until_date=1797048445
[0084] t=1797048446 virtual_telegram:poll_stopped {"closed_at":1797048446,"message_id":1010,"poll_id":"poll-2","total":3}
[0085] t=1797048446 virtual_telegram:restriction_applied user=12 status=restricted until_date=1797653246
[0086] t=1797048446 virtual_telegram:message_sent chat=-1005778012842 msg=1012 reply_to=1010 text='Голосование прошло: 3 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0087] t=1797048446 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1011}
[0088] t=1797048446 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1010}
[0089] t=1797048446 product_lifecycle:vote_finalized {"approved":true,"case":"media_restrict","effect_capability":"media_restrict","effect_reason":"","effect_state":"applied","no":0,"state":"executed","vote_id":"81b3f2501a834944855e8bc83f13fedb","yes":3}
[0090] t=1797048446 check:check media_restrict:vote_executed: expected='executed' actual='executed' OK
[0091] t=1797048446 check:check media_restrict:vote_approved: expected=True actual=True OK
[0092] t=1797048446 check:check media_restrict:vote_yes: expected=3 actual=3 OK
[0093] t=1797048446 check:check media_restrict:vote_no: expected=0 actual=0 OK
[0094] t=1797048446 check:check media_restrict:effect_capability: expected='media_restrict' actual='media_restrict' OK
[0095] t=1797048446 check:check media_restrict:effect_applied: expected='applied' actual='applied' OK
[0096] t=1797048446 virtual_telegram:target_state {"case":"media_restrict","permissions":{"can_add_web_page_previews":true,"can_send_audios":false,"can_send_documents":false,"can_send_messages":true,"can_send_other_messages":false,"can_send_photos":false,"can_send_polls":true,"can_send_video_notes":false,"can_send_videos":false,"can_send_voice_notes":false},"status":"restricted","until_date":1797653246,"user_id":12}
[0097] t=1797048446 check:check media_restrict:target_status: expected='restricted' actual='restricted' OK
[0098] t=1797048446 check:check media_restrict:permissions_declared: expected=[] actual=[] OK
[0099] t=1797048446 check:check media_restrict:perm:can_send_audios: expected=False actual=False OK
[0100] t=1797048446 check:check media_restrict:perm:can_send_documents: expected=False actual=False OK
[0101] t=1797048446 check:check media_restrict:perm:can_send_photos: expected=False actual=False OK
[0102] t=1797048446 check:check media_restrict:perm:can_send_videos: expected=False actual=False OK
[0103] t=1797048446 check:check media_restrict:perm:can_send_video_notes: expected=False actual=False OK
[0104] t=1797048446 check:check media_restrict:perm:can_send_voice_notes: expected=False actual=False OK
[0105] t=1797048446 check:check media_restrict:perm:can_send_other_messages: expected=False actual=False OK
[0106] t=1797048446 check:check media_restrict:perm:can_send_messages: expected=True actual=True OK
[0107] t=1797048446 check:check media_restrict:perm:can_send_polls: expected=True actual=True OK
[0108] t=1797048446 check:check media_restrict:perm:can_add_web_page_previews: expected=True actual=True OK
[0109] t=1797048446 check:check media_restrict:target_until: expected=1797653246 actual=1797653246 OK
[0110] t=1797048446 check:check media_restrict:order_delivered: expected='delivered' actual='delivered' OK
[0111] t=1797048446 check:check media_restrict:ledger_credit: expected=75 actual=75 OK
[0112] t=1797048446 check:semantic_case_result {"capability":"media_restrict","case":"media_restrict","duration_seconds":null,"ok":true,"order_id":"9b3d8fa1503d7dc20902f594f548b4f6","status":"delivered","target_user_id":12}
[0113] t=1797048446 product_semantic:llm_call {"model":"deepseek/deepseek-v4.1-flash-1017-uncensored","stage":"shop_moderation_intent","status":"ok","summary":"purpose=shop_moderation_intent; out_chars=279; case=media_restrict"}
[0114] t=1797048446 virtual_participant:user_message {"name":"U7001","text":"сними запрет медиа с U12","user_id":7001}
[0115] t=1797048446 product_semantic:intake_describe {"case":"media_allow","missing":[],"question":"","reason":"","status":"preview"}
[0116] t=1797048446 product_semantic:intake_preview {"buttons":["Подтвердить и оплатить","Изменить действие","Отмена"],"capability":"media_allow","case":"media_allow","duration_seconds":null,"free":false,"price_xtr":75,"target_label":"U12","target_user_id":12}
[0117] t=1797048446 check:check media_allow:capability: expected='media_allow' actual='media_allow' OK
[0118] t=1797048446 check:check media_allow:duration: expected=None actual=None OK
[0119] t=1797048446 check:check media_allow:target: expected=12 actual=12 OK
[0120] t=1797048446 check:check media_allow:price: expected=75 actual=75 OK
[0121] t=1797048446 check:check media_allow:confirm_label: expected='Подтвердить и оплатить' actual='Подтвердить и оплатить' OK
[0122] t=1797048446 virtual_telegram:invoice_sent {"amount_xtr":75,"currency":"XTR","invoice_id":"inv-3","invoice_payload":"v1|0c4d0fb5e6b29357115616da97f4802d|caCrxh_k4SRH6nqO|75|bhEIdoXv6boTiBDdDOwg9A","message_id":1013,"title":"Модерация"}
[0123] t=1797048446 product_semantic:intake_confirm {"case":"media_allow","free_authorized":false,"invoice_sent":true,"order_id":"0c4d0fb5e6b29357115616da97f4802d","reason":"","status":"purchased"}
[0124] t=1797048446 check:check media_allow:confirmed: expected='purchased' actual='purchased' OK
[0125] t=1797048446 virtual_telegram:precheckout_answered {"error_message":null,"invoice_payload":"v1|0c4d0fb5e6b29357115616da97f4802d|caCrxh_k4SRH6nqO|75|bhEIdoXv6boTiBDdDOwg9A","ok":true,"query_id":"pcq-3"}
[0126] t=1797048446 virtual_telegram:star_payment {"amount_xtr":75,"bot_balance":225,"buyer_balance":9775,"invoice_payload":"v1|0c4d0fb5e6b29357115616da97f4802d|caCrxh_k4SRH6nqO|75|bhEIdoXv6boTiBDdDOwg9A","transaction_id":"tgstar-000003","user_id":7001}
[0127] t=1797048446 virtual_telegram:message_sent chat=-1005778012842 msg=1015 reply_to=None text='Оплата получена. Запускаю заказ.'
[0128] t=1797048446 product_payment_boundary:stars_payment {"amount_xtr":75,"case":"media_allow","invoice_order_id":"0c4d0fb5e6b29357115616da97f4802d","paid":true,"pre_checkout_ok":true,"reason":""}
[0129] t=1797048446 check:check media_allow:invoice_order: expected='0c4d0fb5e6b29357115616da97f4802d' actual='0c4d0fb5e6b29357115616da97f4802d' OK
[0130] t=1797048446 check:check media_allow:precheckout_ok: expected=True actual=True OK
[0131] t=1797048446 check:check media_allow:payment_paid: expected=True actual=True OK
[0132] t=1797048446 virtual_telegram:poll_created poll=poll-3 msg=1016 open_period=600 closes_at=1797049046
[0133] t=1797048446 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1016}
[0134] t=1797048446 virtual_telegram:message_sent chat=-1005778012842 msg=1017 reply_to=None text='Оплачено: 75 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0135] t=1797048446 product_lifecycle:vote_published {"case":"media_allow","closes_at":1797049046,"poll_id":"poll-3","question":"Снять запрет медиа с U12?","vote_id":"1d71020b2df348cc90408334385af378"}
[0136] t=1797048446 virtual_telegram:ballot user=7001 poll=poll-3 options=[0]
[0137] t=1797048446 virtual_telegram:ballot user=11 poll=poll-3 options=[0]
[0138] t=1797048446 virtual_telegram:ballot user=13 poll=poll-3 options=[0]
[0139] t=1797049047 virtual_telegram:poll_closed_by_timer poll=poll-3 closed_at=1797049046 total=3
[0140] t=1797049047 virtual_telegram:poll_stopped {"closed_at":1797049047,"message_id":1016,"poll_id":"poll-3","total":3}
[0141] t=1797049047 virtual_telegram:restriction_applied user=12 status=member until_date=0
[0142] t=1797049047 virtual_telegram:message_sent chat=-1005778012842 msg=1018 reply_to=1016 text='Голосование прошло: 3 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0143] t=1797049047 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1017}
[0144] t=1797049047 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1016}
[0145] t=1797049047 product_lifecycle:vote_finalized {"approved":true,"case":"media_allow","effect_capability":"media_allow","effect_reason":"","effect_state":"applied","no":0,"state":"executed","vote_id":"1d71020b2df348cc90408334385af378","yes":3}
[0146] t=1797049047 check:check media_allow:vote_executed: expected='executed' actual='executed' OK
[0147] t=1797049047 check:check media_allow:vote_approved: expected=True actual=True OK
[0148] t=1797049047 check:check media_allow:vote_yes: expected=3 actual=3 OK
[0149] t=1797049047 check:check media_allow:vote_no: expected=0 actual=0 OK
[0150] t=1797049047 check:check media_allow:effect_capability: expected='media_allow' actual='media_allow' OK
[0151] t=1797049047 check:check media_allow:effect_applied: expected='applied' actual='applied' OK
[0152] t=1797049047 virtual_telegram:target_state {"case":"media_allow","permissions":{"can_add_web_page_previews":true,"can_send_audios":true,"can_send_documents":true,"can_send_messages":true,"can_send_other_messages":true,"can_send_photos":true,"can_send_polls":true,"can_send_video_notes":true,"can_send_videos":true,"can_send_voice_notes":true},"status":"member","until_date":0,"user_id":12}
[0153] t=1797049047 check:check media_allow:target_status: expected='member' actual='member' OK
[0154] t=1797049047 check:check media_allow:permissions_declared: expected=[] actual=[] OK
[0155] t=1797049047 check:check media_allow:perm:can_send_messages: expected=True actual=True OK
[0156] t=1797049047 check:check media_allow:perm:can_send_audios: expected=True actual=True OK
[0157] t=1797049047 check:check media_allow:perm:can_send_documents: expected=True actual=True OK
[0158] t=1797049047 check:check media_allow:perm:can_send_photos: expected=True actual=True OK
[0159] t=1797049047 check:check media_allow:perm:can_send_videos: expected=True actual=True OK
[0160] t=1797049047 check:check media_allow:perm:can_send_video_notes: expected=True actual=True OK
[0161] t=1797049047 check:check media_allow:perm:can_send_voice_notes: expected=True actual=True OK
[0162] t=1797049047 check:check media_allow:perm:can_send_polls: expected=True actual=True OK
[0163] t=1797049047 check:check media_allow:perm:can_send_other_messages: expected=True actual=True OK
[0164] t=1797049047 check:check media_allow:perm:can_add_web_page_previews: expected=True actual=True OK
[0165] t=1797049047 check:check media_allow:target_until: expected=0 actual=0 OK
[0166] t=1797049047 check:check media_allow:order_delivered: expected='delivered' actual='delivered' OK
[0167] t=1797049047 check:check media_allow:ledger_credit: expected=75 actual=75 OK
[0168] t=1797049047 check:semantic_case_result {"capability":"media_allow","case":"media_allow","duration_seconds":null,"ok":true,"order_id":"0c4d0fb5e6b29357115616da97f4802d","status":"delivered","target_user_id":12}
[0169] t=1797049047 product_semantic:llm_call {"model":"deepseek/deepseek-v4.1-flash-1017-uncensored","stage":"shop_moderation_intent","status":"ok","summary":"purpose=shop_moderation_intent; out_chars=274; case=media_allow"}
[0170] t=1797049047 check:verdict verdict=PASS
