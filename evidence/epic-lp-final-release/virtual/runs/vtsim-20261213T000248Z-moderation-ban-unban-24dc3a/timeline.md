# Virtual Telegram run vtsim-20261213T000248Z-moderation-ban-unban-24dc3a

- Scenario: moderation-ban-unban
- Verdict: PASS
- Seed: 22
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 7 (7 ok)

- Final virtual time: 1797121370

[0001] t=1797120168 product_db:shop_order_created {"buyer":7001,"duration_seconds":3600,"order_id":"382a2f60f60f4c1cbe1799a04a47e6ea","price":0,"product":"moderation","status":"authorized_unpaid"}
[0002] t=1797120168 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797120768
[0003] t=1797120168 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0004] t=1797120168 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0005] t=1797120168 product_db:shop_execution {"order_id":"382a2f60f60f4c1cbe1799a04a47e6ea","ref":"","status":"completed"}
[0006] t=1797120168 virtual_telegram:ballot user=11 poll=poll-1 options=[0]
[0007] t=1797120769 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797120768 total=1
[0008] t=1797120769 virtual_telegram:poll_stopped {"closed_at":1797120769,"message_id":1001,"poll_id":"poll-1","total":1}
[0009] t=1797120769 virtual_telegram:ban_applied user=5005 status=kicked until_date=1797124369
[0010] t=1797120769 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='Голосование прошло: 1 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0011] t=1797120769 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0012] t=1797120769 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0013] t=1797120769 product_db:vote_result {"failure_reason":"","order_id":"382a2f60f60f4c1cbe1799a04a47e6ea","result":{"approval":{"comparison":"strictly_greater","denominator":2,"numerator":1},"approved":true,"closed_source":"stop_poll","effect_applied_at":1797120769,"effect_capability":"ban","effect_indefinite":false,"effect_periodic":false,"effect_ref":"ban:5005:1797124369","effect_state":"applied","effect_term_seconds":3600,"effect_until":1797124369,"eligible":1,"native_total":1,"no":0,"period_recorded":1,"public_result":{"attempts":1,"claimed_at":1797120769,"message_id":1003,"sent_at":1797120769,"state":"sent","token":"84b45d4dac71465a93cfc86a424c1dd3"},"reason":"","recorded":1,"stopped":true,"valid":1,"yes":1},"state":"executed","vote_id":"f3cfb1b69ed44cf1ab49fb4781afad03"}
[0014] t=1797120769 product_db:order_state {"order_id":"382a2f60f60f4c1cbe1799a04a47e6ea","status":"delivered"}
[0015] t=1797120769 check:check ban_status: expected='kicked' actual='kicked' OK
[0016] t=1797120769 check:check ban_not_member: expected=False actual=False OK
[0017] t=1797120769 check:check ban_vote_executed: expected='executed' actual='executed' OK
[0018] t=1797120769 product_db:shop_order_created {"buyer":7001,"duration_seconds":3600,"order_id":"e1d29e7a01e74b2bb6b6c45d4c28f5ec","price":0,"product":"moderation","status":"authorized_unpaid"}
[0019] t=1797120769 virtual_telegram:poll_created poll=poll-2 msg=1004 open_period=600 closes_at=1797121369
[0020] t=1797120769 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1004}
[0021] t=1797120769 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0022] t=1797120769 product_db:shop_execution {"order_id":"e1d29e7a01e74b2bb6b6c45d4c28f5ec","ref":"","status":"completed"}
[0023] t=1797120769 virtual_telegram:ballot user=11 poll=poll-2 options=[0]
[0024] t=1797121370 virtual_telegram:poll_closed_by_timer poll=poll-2 closed_at=1797121369 total=1
[0025] t=1797121370 virtual_telegram:poll_stopped {"closed_at":1797121370,"message_id":1004,"poll_id":"poll-2","total":1}
[0026] t=1797121370 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1005}
[0027] t=1797121370 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1004}
[0028] t=1797121370 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=1004 text='Голосование прошло: 1 за, 0 против. Действие не применено. <b>Инициато'
[0029] t=1797121370 product_db:vote_result {"failure_reason":"protected_restriction","order_id":"e1d29e7a01e74b2bb6b6c45d4c28f5ec","result":{"approval":{"comparison":"strictly_greater","denominator":2,"numerator":1},"approved":true,"closed_source":"stop_poll","eligible":1,"native_total":1,"no":0,"period_recorded":1,"public_result":{"attempts":1,"claimed_at":1797121370,"message_id":1006,"sent_at":1797121370,"state":"sent","token":"af52a306133e431eb9669695fe1f4b1a"},"reason":"","recorded":1,"stopped":true,"valid":1,"yes":1},"state":"failed","vote_id":"12d3e8f7145141d2b04534ed727e2f6f"}
[0030] t=1797121370 product_db:order_state {"order_id":"e1d29e7a01e74b2bb6b6c45d4c28f5ec","status":"cancelled"}
[0031] t=1797121370 check:check manual_unban_refused: expected='failed' actual='failed' OK
[0032] t=1797121370 check:check manual_unban_reason: expected='protected_restriction' actual='protected_restriction' OK
[0033] t=1797121370 check:check manual_unban_keeps_ban: expected='kicked' actual='kicked' OK
[0034] t=1797121370 check:check manual_unban_order_cancelled: expected=<OrderStatus.CANCELLED: 'cancelled'> actual=<OrderStatus.CANCELLED: 'cancelled'> OK
[0035] t=1797121370 check:verdict verdict=PASS
