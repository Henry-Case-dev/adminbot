# Virtual Telegram run vtsim-20261213T000248Z-moderation-apply-unmute-expiry-3fc8b0

- Scenario: moderation-apply-unmute-expiry
- Verdict: PASS
- Seed: 21
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 16 (16 ok)

- Final virtual time: 1797124970

[0001] t=1797120168 product_db:shop_order_created {"buyer":7001,"duration_seconds":3600,"order_id":"c80237997844495cb604e98b3aad97eb","price":0,"product":"moderation","status":"authorized_unpaid"}
[0002] t=1797120168 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797120768
[0003] t=1797120168 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0004] t=1797120168 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0005] t=1797120168 product_db:shop_execution {"order_id":"c80237997844495cb604e98b3aad97eb","ref":"","status":"completed"}
[0006] t=1797120168 virtual_telegram:ballot user=11 poll=poll-1 options=[0]
[0007] t=1797120769 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797120768 total=1
[0008] t=1797120769 virtual_telegram:poll_stopped {"closed_at":1797120769,"message_id":1001,"poll_id":"poll-1","total":1}
[0009] t=1797120769 virtual_telegram:restriction_applied user=5005 status=restricted until_date=1797124369
[0010] t=1797120769 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='Голосование прошло: 1 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0011] t=1797120769 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0012] t=1797120769 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0013] t=1797120769 product_db:vote_result {"failure_reason":"","order_id":"c80237997844495cb604e98b3aad97eb","result":{"approval":{"comparison":"strictly_greater","denominator":2,"numerator":1},"approved":true,"closed_source":"stop_poll","effect_applied_at":1797120769,"effect_capability":"mute","effect_indefinite":false,"effect_periodic":false,"effect_ref":"mute:5005:1797124369","effect_state":"applied","effect_term_seconds":3600,"effect_until":1797124369,"eligible":1,"native_total":1,"no":0,"period_recorded":1,"public_result":{"attempts":1,"claimed_at":1797120769,"message_id":1003,"sent_at":1797120769,"state":"sent","token":"ccc474dc15764ed09eb58230523772da"},"reason":"","recorded":1,"stopped":true,"valid":1,"yes":1},"state":"executed","vote_id":"adc3ecab29d74549aa88b9ac22ad0d29"}
[0014] t=1797120769 product_db:order_state {"order_id":"c80237997844495cb604e98b3aad97eb","status":"delivered"}
[0015] t=1797120769 check:check applied_status: expected='restricted' actual='restricted' OK
[0016] t=1797120769 check:check applied_is_member: expected=True actual=True OK
[0017] t=1797120769 check:check applied_until_matches_state: expected=1797124369 actual=1797124369 OK
[0018] t=1797120769 check:check applied_until_is_clock_plus_term: expected=1797124369 actual=1797124369 OK
[0019] t=1797120769 check:check applied_send_denied: expected=False actual=False OK
[0020] t=1797120769 check:check vote_executed: expected='executed' actual='executed' OK
[0021] t=1797120769 check:check order_delivered: expected=<OrderStatus.DELIVERED: 'delivered'> actual=<OrderStatus.DELIVERED: 'delivered'> OK
[0022] t=1797120769 check:check bot_result_approved: expected=True actual=True OK
[0023] t=1797124369 virtual_telegram:restriction_expired user=5005 status=member until_date=1797124369
[0024] t=1797124369 check:check clock_expiry_restored: expected='member' actual='member' OK
[0025] t=1797124369 check:check clock_expiry_until_cleared: expected=0 actual=0 OK
[0026] t=1797124369 check:check clock_expiry_vote_stays_executed: expected='executed' actual='executed' OK
[0027] t=1797124369 check:check clock_expiry_order_delivered: expected=<OrderStatus.DELIVERED: 'delivered'> actual=<OrderStatus.DELIVERED: 'delivered'> OK
[0028] t=1797124369 product_db:shop_order_created {"buyer":7001,"duration_seconds":3600,"order_id":"25bcb669ca7343c0815fb3a2d6f3dce4","price":0,"product":"moderation","status":"authorized_unpaid"}
[0029] t=1797124369 virtual_telegram:poll_created poll=poll-2 msg=1004 open_period=600 closes_at=1797124969
[0030] t=1797124369 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1004}
[0031] t=1797124369 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0032] t=1797124369 product_db:shop_execution {"order_id":"25bcb669ca7343c0815fb3a2d6f3dce4","ref":"","status":"completed"}
[0033] t=1797124369 virtual_telegram:ballot user=11 poll=poll-2 options=[0]
[0034] t=1797124970 virtual_telegram:poll_closed_by_timer poll=poll-2 closed_at=1797124969 total=1
[0035] t=1797124970 virtual_telegram:poll_stopped {"closed_at":1797124970,"message_id":1004,"poll_id":"poll-2","total":1}
[0036] t=1797124970 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1005}
[0037] t=1797124970 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1004}
[0038] t=1797124970 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=1004 text='Голосование прошло: 1 за, 0 против. Действие не применено. <b>Инициато'
[0039] t=1797124970 product_db:vote_result {"failure_reason":"protected_restriction","order_id":"25bcb669ca7343c0815fb3a2d6f3dce4","result":{"approval":{"comparison":"strictly_greater","denominator":2,"numerator":1},"approved":true,"closed_source":"stop_poll","eligible":1,"native_total":1,"no":0,"period_recorded":1,"public_result":{"attempts":1,"claimed_at":1797124970,"message_id":1006,"sent_at":1797124970,"state":"sent","token":"ffaf3324b38146cabb3fcda4f68ee670"},"reason":"","recorded":1,"stopped":true,"valid":1,"yes":1},"state":"failed","vote_id":"6558f9e6c8394e5e9d48da0a840d7b1e"}
[0040] t=1797124970 product_db:order_state {"order_id":"25bcb669ca7343c0815fb3a2d6f3dce4","status":"cancelled"}
[0041] t=1797124970 check:check manual_unmute_refused: expected='failed' actual='failed' OK
[0042] t=1797124970 check:check manual_unmute_reason: expected='protected_restriction' actual='protected_restriction' OK
[0043] t=1797124970 check:check manual_unmute_keeps_restriction: expected='restricted' actual='restricted' OK
[0044] t=1797124970 check:check manual_unmute_order_cancelled: expected=<OrderStatus.CANCELLED: 'cancelled'> actual=<OrderStatus.CANCELLED: 'cancelled'> OK
[0045] t=1797124970 check:verdict verdict=PASS
