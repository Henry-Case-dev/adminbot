# Virtual Telegram run vtsim-20261214T200206Z-moderation-media-p3-marker-frozen-1fa-efd922

- Scenario: moderation-media-p3-marker-frozen-1fa
- Verdict: PASS
- Seed: 348
- Commit: 1fa059a40d4d141e78821edc6cba1ba034c58bac
- Checks: 38 (38 ok)

- Final virtual time: 1797279728

[0001] t=1797278526 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, запрети @u6003 присылать фото и видео на час","user_id":7001}
[0002] t=1797278526 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Запретить @u6003 отправлять медиа на 1 час?\n\n75 ⭐. При отклонении голо'
[0003] t=1797278526 check:check frozen_p2_preview: expected='preview' actual='preview' OK
[0004] t=1797278526 check:check frozen_p2_capability: expected='media_restrict' actual='media_restrict' OK
[0005] t=1797278526 check:check frozen_p2_target: expected=6003 actual=6003 OK
[0006] t=1797278526 check:check frozen_p2_price: expected=75 actual=75 OK
[0007] t=1797278526 virtual_participant:button_pressed {"data":"sp:ic:c3a3879f:8845b3c3da68","message_id":1001,"user_id":7001}
[0008] t=1797278526 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:st:f9a8ebc026983a53d77d45a902c6c80b","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Ожидаю оплату. Счёт отправлен в чат."}
[0009] t=1797278526 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='Оплата получена. Запускаю заказ.'
[0010] t=1797278526 product_payment_boundary:stars_payment {"amount_xtr":75,"case":"frozen_p2_exec","charge_id":"frozen-marker-p2","order_id":"f9a8ebc026983a53d77d45a902c6c80b","paid":true,"pre_checkout_ok":true}
[0011] t=1797278526 virtual_telegram:poll_created poll=poll-1 msg=1005 open_period=600 closes_at=1797279126
[0012] t=1797278526 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1005}
[0013] t=1797278526 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=None text='Оплачено: 75 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0014] t=1797278526 product_lifecycle:vote_published {"case":"frozen_p2_exec","poll_id":"poll-1","question":"Запретить Диего отправлять медиа на 1 час?","vote_id":"28119e18895a4802b512ef5a165ec451"}
[0015] t=1797278526 virtual_telegram:ballot user=7002 poll=poll-1 options=[0]
[0016] t=1797278526 virtual_telegram:ballot user=7003 poll=poll-1 options=[0]
[0017] t=1797278526 virtual_telegram:ballot user=7005 poll=poll-1 options=[0]
[0018] t=1797279127 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797279126 total=3
[0019] t=1797279127 virtual_telegram:poll_stopped {"closed_at":1797279127,"message_id":1005,"poll_id":"poll-1","total":3}
[0020] t=1797279127 virtual_telegram:restriction_applied user=6003 status=restricted until_date=1797282727
[0021] t=1797279127 virtual_telegram:message_sent chat=-1005778012842 msg=1007 reply_to=1005 text='ok'
[0022] t=1797279127 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1006}
[0023] t=1797279127 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1005}
[0024] t=1797279127 product_lifecycle:vote_finalized {"approved":true,"case":"frozen_p2_exec","effect_capability":"media_restrict","effect_state":"applied","no":0,"state":"executed","vote_id":"28119e18895a4802b512ef5a165ec451","yes":3}
[0025] t=1797279127 check:check frozen_p2_applied: expected='applied' actual='applied' OK
[0026] t=1797279127 virtual_participant:user_message {"message_id":5002,"name":"Ирина","text":"Бот, снова разреши @u6003 присылать все медиа","user_id":7001}
[0027] t=1797279127 virtual_telegram:message_sent chat=-1005778012842 msg=1008 reply_to=5002 text='Снять запрет медиа с @u6003?\n\n75 ⭐. При отклонении голосования — возвр'
[0028] t=1797279127 check:check frozen_p3_preview: expected='preview' actual='preview' OK
[0029] t=1797279127 check:check frozen_p3_capability: expected='media_allow' actual='media_allow' OK
[0030] t=1797279127 check:check frozen_p3_target: expected=6003 actual=6003 OK
[0031] t=1797279127 check:check frozen_p3_price: expected=75 actual=75 OK
[0032] t=1797279127 check:check frozen_p3_l1_marker: expected='media' actual='media' OK
[0033] t=1797279127 check:check frozen_p3_filter_absorbed: expected='' actual='' OK
[0034] t=1797279127 check:check frozen_p3_card: expected=True actual=True OK
[0035] t=1797279127 virtual_participant:button_pressed {"data":"sp:ic:e02e48d2:5df902b0fe80","message_id":1008,"user_id":7001}
[0036] t=1797279127 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1008,"reply_markup":[[{"data":"sp:st:c4c94c1b30b9565639c6b5289ded230e","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Ожидаю оплату. Счёт отправлен в чат."}
[0037] t=1797279127 virtual_telegram:message_sent chat=-1005778012842 msg=1011 reply_to=None text='Оплата получена. Запускаю заказ.'
[0038] t=1797279127 product_payment_boundary:stars_payment {"amount_xtr":75,"case":"frozen_p3_exec","charge_id":"frozen-marker-p3","order_id":"c4c94c1b30b9565639c6b5289ded230e","paid":true,"pre_checkout_ok":true}
[0039] t=1797279127 virtual_telegram:poll_created poll=poll-2 msg=1012 open_period=600 closes_at=1797279727
[0040] t=1797279127 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1012}
[0041] t=1797279127 virtual_telegram:message_sent chat=-1005778012842 msg=1013 reply_to=None text='Оплачено: 75 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0042] t=1797279127 product_lifecycle:vote_published {"case":"frozen_p3_exec","poll_id":"poll-2","question":"Снять запрет медиа с Диего?","vote_id":"46969c87e2f64826bf37ae9f3c56ca3b"}
[0043] t=1797279127 virtual_telegram:ballot user=7002 poll=poll-2 options=[0]
[0044] t=1797279127 virtual_telegram:ballot user=7003 poll=poll-2 options=[0]
[0045] t=1797279127 virtual_telegram:ballot user=7005 poll=poll-2 options=[0]
[0046] t=1797279728 virtual_telegram:poll_closed_by_timer poll=poll-2 closed_at=1797279727 total=3
[0047] t=1797279728 virtual_telegram:poll_stopped {"closed_at":1797279728,"message_id":1012,"poll_id":"poll-2","total":3}
[0048] t=1797279728 virtual_telegram:restriction_applied user=6003 status=member until_date=0
[0049] t=1797279728 virtual_telegram:message_sent chat=-1005778012842 msg=1014 reply_to=1012 text='ok'
[0050] t=1797279728 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1013}
[0051] t=1797279728 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1012}
[0052] t=1797279728 product_lifecycle:vote_finalized {"approved":true,"case":"frozen_p3_exec","effect_capability":"media_allow","effect_state":"applied","no":0,"state":"executed","vote_id":"46969c87e2f64826bf37ae9f3c56ca3b","yes":3}
[0053] t=1797279728 check:check frozen_p3_no_error: expected='' actual='' OK
[0054] t=1797279728 check:check frozen_p3_payment_paid: expected=True actual=True OK
[0055] t=1797279728 check:check frozen_p3_invoice_amount: expected=75 actual=75 OK
[0056] t=1797279728 check:check frozen_p3_vote_executed: expected='executed' actual='executed' OK
[0057] t=1797279728 check:check frozen_p3_vote_approved: expected=True actual=True OK
[0058] t=1797279728 check:check frozen_p3_vote_yes: expected=3 actual=3 OK
[0059] t=1797279728 check:check frozen_p3_vote_no: expected=0 actual=0 OK
[0060] t=1797279728 check:check frozen_p3_effect_capability: expected='media_allow' actual='media_allow' OK
[0061] t=1797279728 check:check frozen_p3_effect_applied: expected='applied' actual='applied' OK
[0062] t=1797279728 check:check frozen_p3_target_status: expected='member' actual='member' OK
[0063] t=1797279728 check:check frozen_p3_perm_can_send_messages: expected=True actual=True OK
[0064] t=1797279728 check:check frozen_p3_perm_can_send_audios: expected=True actual=True OK
[0065] t=1797279728 check:check frozen_p3_perm_can_send_documents: expected=True actual=True OK
[0066] t=1797279728 check:check frozen_p3_perm_can_send_photos: expected=True actual=True OK
[0067] t=1797279728 check:check frozen_p3_perm_can_send_videos: expected=True actual=True OK
[0068] t=1797279728 check:check frozen_p3_perm_can_send_video_notes: expected=True actual=True OK
[0069] t=1797279728 check:check frozen_p3_perm_can_send_voice_notes: expected=True actual=True OK
[0070] t=1797279728 check:check frozen_p3_perm_can_send_polls: expected=True actual=True OK
[0071] t=1797279728 check:check frozen_p3_perm_can_send_other_messages: expected=True actual=True OK
[0072] t=1797279728 check:check frozen_p3_perm_can_add_web_page_previews: expected=True actual=True OK
[0073] t=1797279728 check:check frozen_p3_order_delivered: expected='delivered' actual='delivered' OK
[0074] t=1797279728 check:check frozen_p3_order_stars_paid: expected='stars_paid' actual='stars_paid' OK
[0075] t=1797279728 check:check frozen_p3_ledger: expected=1 actual=1 OK
[0076] t=1797279728 check:check frozen_p3_ledger_sum: expected=75 actual=75 OK
[0077] t=1797279728 check:check frozen_p3_refunds: expected=[] actual=[] OK
[0078] t=1797279728 check:check frozen_p3_public_result_once: expected=1 actual=1 OK
[0079] t=1797279728 check:verdict verdict=PASS
