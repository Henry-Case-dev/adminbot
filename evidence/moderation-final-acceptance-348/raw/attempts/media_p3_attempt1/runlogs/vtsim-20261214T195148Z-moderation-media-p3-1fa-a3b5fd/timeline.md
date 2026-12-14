# Virtual Telegram run vtsim-20261214T195148Z-moderation-media-p3-1fa-a3b5fd

- Scenario: moderation-media-p3-1fa
- Verdict: FAIL
- Seed: 348
- Commit: 1fa059a40d4d141e78821edc6cba1ba034c58bac
- Checks: 119 (117 ok)

- Final virtual time: 1797279110

[0001] t=1797277908 check:check p3_non_owner_buyer: expected=True actual=True OK
[0002] t=1797277908 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, запрети @u6003 присылать фото и видео на час","user_id":7001}
[0003] t=1797277908 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Запретить @u6003 отправлять медиа на 1 час?\n\n75 ⭐. При отклонении голо'
[0004] t=1797277908 check:check p2_preview_state: expected='preview' actual='preview' OK
[0005] t=1797277908 check:check p2_capability: expected='media_restrict' actual='media_restrict' OK
[0006] t=1797277908 check:check p2_target: expected=6003 actual=6003 OK
[0007] t=1797277908 check:check p2_duration: expected=3600 actual=3600 OK
[0008] t=1797277908 check:check p2_price: expected=75 actual=75 OK
[0009] t=1797277908 check:check p2_free: expected=False actual=False OK
[0010] t=1797277908 check:check p2_owner_privilege: expected=False actual=False OK
[0011] t=1797277908 check:check p2_no_admin_bypass: expected=True actual=True OK
[0012] t=1797277908 check:check p2_card_price_conditions: expected=True actual=True OK
[0013] t=1797277908 check:check p2_l1_json: expected=True actual=True OK
[0014] t=1797277908 check:check p2_preview_internal_tokens: expected=[] actual=[] OK
[0015] t=1797277908 virtual_participant:button_pressed {"data":"sp:ic:1c29f121:77777c7c08b0","message_id":1001,"user_id":7001}
[0016] t=1797277908 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:st:4ab3e38f04299f37b65e0750b5ed9459","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Ожидаю оплату. Счёт отправлен в чат."}
[0017] t=1797277908 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='Оплата получена. Запускаю заказ.'
[0018] t=1797277908 product_payment_boundary:stars_payment {"amount_xtr":75,"case":"p2_media_restrict_exec","charge_id":"moderation-media-p3-348-restrict","order_id":"4ab3e38f04299f37b65e0750b5ed9459","paid":true,"pre_checkout_ok":true}
[0019] t=1797277908 virtual_telegram:poll_created poll=poll-1 msg=1005 open_period=600 closes_at=1797278508
[0020] t=1797277908 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1005}
[0021] t=1797277908 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=None text='Оплачено: 75 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0022] t=1797277908 product_lifecycle:vote_published {"case":"p2_media_restrict_exec","poll_id":"poll-1","question":"Запретить Диего отправлять медиа на 1 час?","vote_id":"b47f07419d604685b1f558a362f49e44"}
[0023] t=1797277908 virtual_telegram:ballot user=7002 poll=poll-1 options=[0]
[0024] t=1797277908 virtual_telegram:ballot user=7003 poll=poll-1 options=[0]
[0025] t=1797277908 virtual_telegram:ballot user=7005 poll=poll-1 options=[0]
[0026] t=1797278509 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797278508 total=3
[0027] t=1797278509 virtual_telegram:poll_stopped {"closed_at":1797278509,"message_id":1005,"poll_id":"poll-1","total":3}
[0028] t=1797278509 virtual_telegram:restriction_applied user=6003 status=restricted until_date=1797282109
[0029] t=1797278509 virtual_telegram:message_sent chat=-1005778012842 msg=1007 reply_to=1005 text='<b>Диего (#6003)</b> отправлен в запрет медиа на <b>1 час</b>, окончан'
[0030] t=1797278509 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1006}
[0031] t=1797278509 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1005}
[0032] t=1797278509 product_lifecycle:vote_finalized {"approved":true,"case":"p2_media_restrict_exec","effect_capability":"media_restrict","effect_state":"applied","no":0,"state":"executed","vote_id":"b47f07419d604685b1f558a362f49e44","yes":3}
[0033] t=1797278509 check:check p2_exec_no_error: expected='' actual='' OK
[0034] t=1797278509 check:check p2_invoice_amount: expected=75 actual=75 OK
[0035] t=1797278509 check:check p2_precheckout_ok: expected=True actual=True OK
[0036] t=1797278509 check:check p2_payment_paid: expected=True actual=True OK
[0037] t=1797278509 check:check p2_invoice_order_match: expected='4ab3e38f04299f37b65e0750b5ed9459' actual='4ab3e38f04299f37b65e0750b5ed9459' OK
[0038] t=1797278509 check:check p2_vote_executed: expected='executed' actual='executed' OK
[0039] t=1797278509 check:check p2_vote_approved: expected=True actual=True OK
[0040] t=1797278509 check:check p2_vote_yes: expected=3 actual=3 OK
[0041] t=1797278509 check:check p2_vote_no: expected=0 actual=0 OK
[0042] t=1797278509 check:check p2_effect_capability: expected='media_restrict' actual='media_restrict' OK
[0043] t=1797278509 check:check p2_effect_applied: expected='applied' actual='applied' OK
[0044] t=1797278509 check:check p2_target_status: expected='restricted' actual='restricted' OK
[0045] t=1797278509 check:check p2_target_until: expected=3600 actual=3600 OK
[0046] t=1797278509 check:check p2_perm_can_send_audios: expected=False actual=False OK
[0047] t=1797278509 check:check p2_perm_can_send_documents: expected=False actual=False OK
[0048] t=1797278509 check:check p2_perm_can_send_photos: expected=False actual=False OK
[0049] t=1797278509 check:check p2_perm_can_send_videos: expected=False actual=False OK
[0050] t=1797278509 check:check p2_perm_can_send_video_notes: expected=False actual=False OK
[0051] t=1797278509 check:check p2_perm_can_send_voice_notes: expected=False actual=False OK
[0052] t=1797278509 check:check p2_perm_can_send_other_messages: expected=False actual=False OK
[0053] t=1797278509 check:check p2_perm_can_send_messages: expected=True actual=True OK
[0054] t=1797278509 check:check p2_perm_can_send_polls: expected=True actual=True OK
[0055] t=1797278509 check:check p2_perm_can_add_web_page_previews: expected=True actual=True OK
[0056] t=1797278509 check:check p2_order_delivered: expected='delivered' actual='delivered' OK
[0057] t=1797278509 check:check p2_order_stars_paid: expected='stars_paid' actual='stars_paid' OK
[0058] t=1797278509 check:check p2_order_price: expected=75 actual=75 OK
[0059] t=1797278509 check:check p2_ledger_entries: expected=1 actual=1 OK
[0060] t=1797278509 check:check p2_ledger_sum: expected=75 actual=75 OK
[0061] t=1797278509 check:check p2_ledger_kind: expected=['payment_credit'] actual=['payment_credit'] OK
[0062] t=1797278509 check:check p2_refunds_empty: expected=[] actual=[] OK
[0063] t=1797278509 check:check p2_public_result_once: expected=1 actual=1 OK
[0064] t=1797278509 virtual_participant:user_message {"message_id":5002,"name":"Ирина","text":"Бот, снова разреши @u6003 отправлять медиа","user_id":7001}
[0065] t=1797278509 virtual_telegram:message_sent chat=-1005778012842 msg=1008 reply_to=5002 text='Снять запрет медиа с @u6003?\n\n75 ⭐. При отклонении голосования — возвр'
[0066] t=1797278509 check:check p3_preview_state: expected='preview' actual='preview' OK
[0067] t=1797278509 check:check p3_capability: expected='media_allow' actual='media_allow' OK
[0068] t=1797278509 check:check p3_target: expected=6003 actual=6003 OK
[0069] t=1797278509 check:check p3_duration_absent: expected=None actual=None OK
[0070] t=1797278509 check:check p3_price: expected=75 actual=75 OK
[0071] t=1797278509 check:check p3_free: expected=False actual=False OK
[0072] t=1797278509 check:check p3_owner_privilege: expected=False actual=False OK
[0073] t=1797278509 check:check p3_no_admin_bypass: expected=True actual=True OK
[0074] t=1797278509 check:check p3_l1_json: expected=True actual=True OK
[0075] t=1797278509 check:check p3_l1_whole_media_filter: expected=True actual=False MISMATCH
[0076] t=1797278509 check:check p3_filter_absorbed_in_intent: expected='' actual='' OK
[0077] t=1797278509 check:check p3_card_target_media: expected=True actual=True OK
[0078] t=1797278509 check:check p3_card_price_conditions: expected=True actual=True OK
[0079] t=1797278509 check:check p3_conditions_visible: expected=True actual=True OK
[0080] t=1797278509 check:check p3_confirm_button_label: expected=True actual=True OK
[0081] t=1797278509 check:check p3_preview_internal_tokens: expected=[] actual=[] OK
[0082] t=1797278509 virtual_participant:button_pressed {"data":"sp:ic:0e68b54f:cf6355cdc155","message_id":1008,"user_id":7001}
[0083] t=1797278509 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1008,"reply_markup":[[{"data":"sp:st:842e2b1faa4200511769b7666a4ecdd1","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Ожидаю оплату. Счёт отправлен в чат."}
[0084] t=1797278509 virtual_telegram:message_sent chat=-1005778012842 msg=1011 reply_to=None text='Оплата получена. Запускаю заказ.'
[0085] t=1797278509 product_payment_boundary:stars_payment {"amount_xtr":75,"case":"p3_media_allow_exec","charge_id":"moderation-media-p3-348-allow","order_id":"842e2b1faa4200511769b7666a4ecdd1","paid":true,"pre_checkout_ok":true}
[0086] t=1797278509 virtual_telegram:poll_created poll=poll-2 msg=1012 open_period=600 closes_at=1797279109
[0087] t=1797278509 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1012}
[0088] t=1797278509 virtual_telegram:message_sent chat=-1005778012842 msg=1013 reply_to=None text='Оплачено: 75 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0089] t=1797278509 product_lifecycle:vote_published {"case":"p3_media_allow_exec","poll_id":"poll-2","question":"Снять запрет медиа с Диего?","vote_id":"baa39a2ca7634f48b4fd4bf58efe3dd7"}
[0090] t=1797278509 virtual_telegram:ballot user=7002 poll=poll-2 options=[0]
[0091] t=1797278509 virtual_telegram:ballot user=7003 poll=poll-2 options=[0]
[0092] t=1797278509 virtual_telegram:ballot user=7005 poll=poll-2 options=[0]
[0093] t=1797279110 virtual_telegram:poll_closed_by_timer poll=poll-2 closed_at=1797279109 total=3
[0094] t=1797279110 virtual_telegram:poll_stopped {"closed_at":1797279110,"message_id":1012,"poll_id":"poll-2","total":3}
[0095] t=1797279110 virtual_telegram:restriction_applied user=6003 status=member until_date=0
[0096] t=1797279110 virtual_telegram:message_sent chat=-1005778012842 msg=1014 reply_to=1012 text='<b>Снятие запрета медиа</b> для <b>Диего</b> - проголосовали <b>за 3, '
[0097] t=1797279110 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1013}
[0098] t=1797279110 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1012}
[0099] t=1797279110 product_lifecycle:vote_finalized {"approved":true,"case":"p3_media_allow_exec","effect_capability":"media_allow","effect_state":"applied","no":0,"state":"executed","vote_id":"baa39a2ca7634f48b4fd4bf58efe3dd7","yes":3}
[0100] t=1797279110 check:check p3_exec_no_error: expected='' actual='' OK
[0101] t=1797279110 check:check p3_separate_order: expected=True actual=True OK
[0102] t=1797279110 check:check p3_invoice_amount: expected=75 actual=75 OK
[0103] t=1797279110 check:check p3_precheckout_ok: expected=True actual=True OK
[0104] t=1797279110 check:check p3_payment_paid: expected=True actual=True OK
[0105] t=1797279110 check:check p3_invoice_order_match: expected='842e2b1faa4200511769b7666a4ecdd1' actual='842e2b1faa4200511769b7666a4ecdd1' OK
[0106] t=1797279110 check:check p3_payment_reply: expected=True actual=True OK
[0107] t=1797279110 check:check p3_vote_executed: expected='executed' actual='executed' OK
[0108] t=1797279110 check:check p3_vote_approved: expected=True actual=True OK
[0109] t=1797279110 check:check p3_vote_yes: expected=3 actual=3 OK
[0110] t=1797279110 check:check p3_vote_no: expected=0 actual=0 OK
[0111] t=1797279110 check:check p3_effect_capability: expected='media_allow' actual='media_allow' OK
[0112] t=1797279110 check:check p3_effect_applied: expected='applied' actual='applied' OK
[0113] t=1797279110 check:check p3_target_status: expected='member' actual='member' OK
[0114] t=1797279110 check:check p3_target_member: expected=True actual=True OK
[0115] t=1797279110 check:check p3_target_until_zero: expected=0 actual=0 OK
[0116] t=1797279110 check:check p3_perm_can_send_messages: expected=True actual=True OK
[0117] t=1797279110 check:check p3_perm_can_send_audios: expected=True actual=True OK
[0118] t=1797279110 check:check p3_perm_can_send_documents: expected=True actual=True OK
[0119] t=1797279110 check:check p3_perm_can_send_photos: expected=True actual=True OK
[0120] t=1797279110 check:check p3_perm_can_send_videos: expected=True actual=True OK
[0121] t=1797279110 check:check p3_perm_can_send_video_notes: expected=True actual=True OK
[0122] t=1797279110 check:check p3_perm_can_send_voice_notes: expected=True actual=True OK
[0123] t=1797279110 check:check p3_perm_can_send_polls: expected=True actual=True OK
[0124] t=1797279110 check:check p3_perm_can_send_other_messages: expected=True actual=True OK
[0125] t=1797279110 check:check p3_perm_can_add_web_page_previews: expected=True actual=True OK
[0126] t=1797279110 check:check p3_order_delivered: expected='delivered' actual='delivered' OK
[0127] t=1797279110 check:check p3_order_stars_paid: expected='stars_paid' actual='stars_paid' OK
[0128] t=1797279110 check:check p3_order_price: expected=75 actual=75 OK
[0129] t=1797279110 check:check p3_ledger_entries: expected=1 actual=1 OK
[0130] t=1797279110 check:check p3_ledger_sum: expected=75 actual=75 OK
[0131] t=1797279110 check:check p3_ledger_kind: expected=['payment_credit'] actual=['payment_credit'] OK
[0132] t=1797279110 check:check p3_refunds_empty: expected=[] actual=[] OK
[0133] t=1797279110 check:check p3_public_result_once: expected=1 actual=1 OK
[0134] t=1797279110 check:check p3_result_nonempty: expected=True actual=True OK
[0135] t=1797279110 check:check p3_result_internal_tokens: expected=[] actual=[] OK
[0136] t=1797279110 check:check p2_order_untouched_by_reverse: expected={'order_id': '4ab3e38f04299f37b65e0750b5ed9459', 'buyer_user_id': 7001, 'status': 'delivered', 'financial_state': 'stars_paid', 'quote_duration_seconds': 3600, 'quote_actual_price_xtr': 75, 'quote_list_price_xtr': 75, 'authorization_source': 'stars', 'terms_params': {'capability': 'media_restrict', 'chat_id': -1005778012842, 'duration_seconds': 3600, 'proposal_ref': 'b1be5390360d4a9a92f70ff85dce3152', 'proposal_revision': 'sha256:7a610a966f9c126950102c3e004c37f2', 'target_label': 'Диего', 'target_user_id': 6003, 'target_username': 'u6003'}, 'target': None} actual={'order_id': '4ab3e38f04299f37b65e0750b5ed9459', 'buyer_user_id': 7001, 'status': 'delivered', 'financial_state': 'stars_paid', 'quote_duration_seconds': 3600, 'quote_actual_price_xtr': 75, 'quote_list_price_xtr': 75, 'authorization_source': 'stars', 'terms_params': {'capability': 'media_restrict', 'chat_id': -1005778012842, 'duration_seconds': 3600, 'proposal_ref': 'b1be5390360d4a9a92f70ff85dce3152', 'proposal_revision': 'sha256:7a610a966f9c126950102c3e004c37f2', 'target_label': 'Диего', 'target_user_id': 6003, 'target_username': 'u6003'}, 'target': None} OK
[0137] t=1797279110 check:check p2_ledger_untouched_by_reverse: expected={'entries': 1, 'sum_xtr': 75, 'kinds': ['payment_credit'], 'amounts': [75], 'balance_xtr': 75} actual={'entries': 1, 'sum_xtr': 75, 'kinds': ['payment_credit'], 'amounts': [75], 'balance_xtr': 150} MISMATCH
[0138] t=1797279110 check:check two_buyer_orders: expected=2 actual=2 OK
[0139] t=1797279110 scenario:process_restart {"virtual_time":1797279110}
[0140] t=1797279110 check:check restart_path_same: expected=True actual=True OK
[0141] t=1797279110 check:check restart_orders_kept: expected=[{'order_id': '4ab3e38f04299f37b65e0750b5ed9459', 'buyer_user_id': 7001, 'status': 'delivered', 'financial_state': 'stars_paid', 'quote_duration_seconds': 3600, 'quote_actual_price_xtr': 75, 'quote_list_price_xtr': 75, 'authorization_source': 'stars', 'terms_params': {'capability': 'media_restrict', 'chat_id': -1005778012842, 'duration_seconds': 3600, 'proposal_ref': 'b1be5390360d4a9a92f70ff85dce3152', 'proposal_revision': 'sha256:7a610a966f9c126950102c3e004c37f2', 'target_label': 'Диего', 'target_user_id': 6003, 'target_username': 'u6003'}, 'target': None}, {'order_id': '842e2b1faa4200511769b7666a4ecdd1', 'buyer_user_id': 7001, 'status': 'delivered', 'financial_state': 'stars_paid', 'quote_duration_seconds': 0, 'quote_actual_price_xtr': 75, 'quote_list_price_xtr': 75, 'authorization_source': 'stars', 'terms_params': {'capability': 'media_allow', 'chat_id': -1005778012842, 'proposal_ref': '608975a3c5e24dae91473bd2b75ffb0f', 'proposal_revision': 'sha256:0d41c989f515c330bbbc6fbd1dc7cd45', 'target_label': 'Диего', 'target_user_id': 6003, 'target_username': 'u6003'}, 'target': None}] actual=[{'order_id': '4ab3e38f04299f37b65e0750b5ed9459', 'buyer_user_id': 7001, 'status': 'delivered', 'financial_state': 'stars_paid', 'quote_duration_seconds': 3600, 'quote_actual_price_xtr': 75, 'quote_list_price_xtr': 75, 'authorization_source': 'stars', 'terms_params': {'capability': 'media_restrict', 'chat_id': -1005778012842, 'duration_seconds': 3600, 'proposal_ref': 'b1be5390360d4a9a92f70ff85dce3152', 'proposal_revision': 'sha256:7a610a966f9c126950102c3e004c37f2', 'target_label': 'Диего', 'target_user_id': 6003, 'target_username': 'u6003'}, 'target': None}, {'order_id': '842e2b1faa4200511769b7666a4ecdd1', 'buyer_user_id': 7001, 'status': 'delivered', 'financial_state': 'stars_paid', 'quote_duration_seconds': 0, 'quote_actual_price_xtr': 75, 'quote_list_price_xtr': 75, 'authorization_source': 'stars', 'terms_params': {'capability': 'media_allow', 'chat_id': -1005778012842, 'proposal_ref': '608975a3c5e24dae91473bd2b75ffb0f', 'proposal_revision': 'sha256:0d41c989f515c330bbbc6fbd1dc7cd45', 'target_label': 'Диего', 'target_user_id': 6003, 'target_username': 'u6003'}, 'target': None}] OK
[0142] t=1797279110 check:check restart_order_p2_kept: expected={'order_id': '4ab3e38f04299f37b65e0750b5ed9459', 'buyer_user_id': 7001, 'status': 'delivered', 'financial_state': 'stars_paid', 'quote_duration_seconds': 3600, 'quote_actual_price_xtr': 75, 'quote_list_price_xtr': 75, 'authorization_source': 'stars', 'terms_params': {'capability': 'media_restrict', 'chat_id': -1005778012842, 'duration_seconds': 3600, 'proposal_ref': 'b1be5390360d4a9a92f70ff85dce3152', 'proposal_revision': 'sha256:7a610a966f9c126950102c3e004c37f2', 'target_label': 'Диего', 'target_user_id': 6003, 'target_username': 'u6003'}, 'target': None} actual={'order_id': '4ab3e38f04299f37b65e0750b5ed9459', 'buyer_user_id': 7001, 'status': 'delivered', 'financial_state': 'stars_paid', 'quote_duration_seconds': 3600, 'quote_actual_price_xtr': 75, 'quote_list_price_xtr': 75, 'authorization_source': 'stars', 'terms_params': {'capability': 'media_restrict', 'chat_id': -1005778012842, 'duration_seconds': 3600, 'proposal_ref': 'b1be5390360d4a9a92f70ff85dce3152', 'proposal_revision': 'sha256:7a610a966f9c126950102c3e004c37f2', 'target_label': 'Диего', 'target_user_id': 6003, 'target_username': 'u6003'}, 'target': None} OK
[0143] t=1797279110 check:check restart_order_p3_kept: expected={'order_id': '842e2b1faa4200511769b7666a4ecdd1', 'buyer_user_id': 7001, 'status': 'delivered', 'financial_state': 'stars_paid', 'quote_duration_seconds': 0, 'quote_actual_price_xtr': 75, 'quote_list_price_xtr': 75, 'authorization_source': 'stars', 'terms_params': {'capability': 'media_allow', 'chat_id': -1005778012842, 'proposal_ref': '608975a3c5e24dae91473bd2b75ffb0f', 'proposal_revision': 'sha256:0d41c989f515c330bbbc6fbd1dc7cd45', 'target_label': 'Диего', 'target_user_id': 6003, 'target_username': 'u6003'}, 'target': None} actual={'order_id': '842e2b1faa4200511769b7666a4ecdd1', 'buyer_user_id': 7001, 'status': 'delivered', 'financial_state': 'stars_paid', 'quote_duration_seconds': 0, 'quote_actual_price_xtr': 75, 'quote_list_price_xtr': 75, 'authorization_source': 'stars', 'terms_params': {'capability': 'media_allow', 'chat_id': -1005778012842, 'proposal_ref': '608975a3c5e24dae91473bd2b75ffb0f', 'proposal_revision': 'sha256:0d41c989f515c330bbbc6fbd1dc7cd45', 'target_label': 'Диего', 'target_user_id': 6003, 'target_username': 'u6003'}, 'target': None} OK
[0144] t=1797279110 check:check restart_ledger_p2_kept: expected={'entries': 1, 'sum_xtr': 75, 'kinds': ['payment_credit'], 'amounts': [75], 'balance_xtr': 150} actual={'entries': 1, 'sum_xtr': 75, 'kinds': ['payment_credit'], 'amounts': [75], 'balance_xtr': 150} OK
[0145] t=1797279110 check:check restart_ledger_p3_kept: expected={'entries': 1, 'sum_xtr': 75, 'kinds': ['payment_credit'], 'amounts': [75], 'balance_xtr': 150} actual={'entries': 1, 'sum_xtr': 75, 'kinds': ['payment_credit'], 'amounts': [75], 'balance_xtr': 150} OK
[0146] t=1797279110 check:check restart_target_state_kept: expected={'status': 'member', 'is_member': True, 'until_date': 0, 'permissions': {'can_send_messages': True, 'can_send_audios': True, 'can_send_documents': True, 'can_send_photos': True, 'can_send_videos': True, 'can_send_video_notes': True, 'can_send_voice_notes': True, 'can_send_polls': True, 'can_send_other_messages': True, 'can_add_web_page_previews': True}, 'prior_status': 'member'} actual={'status': 'member', 'is_member': True, 'until_date': 0, 'permissions': {'can_send_messages': True, 'can_send_audios': True, 'can_send_documents': True, 'can_send_photos': True, 'can_send_videos': True, 'can_send_video_notes': True, 'can_send_voice_notes': True, 'can_send_polls': True, 'can_send_other_messages': True, 'can_add_web_page_previews': True}, 'prior_status': 'member'} OK
[0147] t=1797279110 check:check restart_target_media_allowed: expected=True actual=True OK
[0148] t=1797279110 check:check restart_restrict_calls_no_duplicate: expected=2 actual=2 OK
[0149] t=1797279110 check:check restart_public_results_no_duplicate: expected={'b47f07419d604685b1f558a362f49e44': 1, 'baa39a2ca7634f48b4fd4bf58efe3dd7': 1} actual={'b47f07419d604685b1f558a362f49e44': 1, 'baa39a2ca7634f48b4fd4bf58efe3dd7': 1} OK
[0150] t=1797279110 check:check restart_no_extra_messages: expected=True actual=True OK
[0151] t=1797279110 check:check restart_refunds_unchanged: expected=[] actual=[] OK
[0152] t=1797279110 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, Диего снова может присылать медиа?","user_id":7001}
[0153] t=1797279110 virtual_telegram:message_sent chat=-1005778012842 msg=1015 reply_to=None text='Да, сняли, можете слать'
[0154] t=1797279110 check:check p3_state_answer_nonempty: expected=True actual=True OK
[0155] t=1797279110 check:check p3_state_answer_truthful: expected=True actual=True OK
[0156] t=1797279110 virtual_participant:user_message {"message_id":5002,"name":"Ирина","text":"Бот, снова разреши @u6003 отправлять медиа","user_id":7001}
[0157] t=1797279110 virtual_telegram:message_sent chat=-1005778012842 msg=1016 reply_to=5002 text='Участник сейчас не ограничен; снимать нечего.'
[0158] t=1797279110 virtual_participant:button_pressed {"data":"sp:ix:6d8537c2","message_id":1016,"user_id":7001}
[0159] t=1797279110 check:check p3_negative_no_origin_no_order: expected=0 actual=0 OK
[0160] t=1797279110 check:check p3_negative_no_origin_no_invoice: expected=0 actual=0 OK
[0161] t=1797279110 check:check p3_negative_no_origin_not_preview: expected=True actual=True OK
[0162] t=1797279110 check:check p3_negative_no_origin_truthful: expected=True actual=True OK
[0163] t=1797279110 check:check p3_negative_target_unchanged: expected=True actual=True OK
[0164] t=1797279110 check:check p3_negative_still_two_orders: expected=2 actual=2 OK
[0165] t=1797279110 check:check p3_final_refunds_empty: expected=[] actual=[] OK
[0166] t=1797279110 check:verdict verdict=FAIL
