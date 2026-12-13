# Virtual Telegram run vtsim-20261213T000249Z-vote-change-retract-6f5828

- Scenario: vote-change-retract
- Verdict: PASS
- Seed: 23
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 8 (8 ok)

- Final virtual time: 1797121371

[0001] t=1797120169 product_db:shop_order_created {"buyer":7001,"duration_seconds":600,"order_id":"e7d127eb05ad481a9263e8fdad90053c","price":0,"product":"moderation","status":"authorized_unpaid"}
[0002] t=1797120169 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797120769
[0003] t=1797120169 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0004] t=1797120169 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0005] t=1797120169 product_db:shop_execution {"order_id":"e7d127eb05ad481a9263e8fdad90053c","ref":"","status":"completed"}
[0006] t=1797120169 virtual_telegram:ballot user=11 poll=poll-1 options=[0]
[0007] t=1797120169 virtual_telegram:ballot user=12 poll=poll-1 options=[0]
[0008] t=1797120169 virtual_telegram:ballot user=13 poll=poll-1 options=[0]
[0009] t=1797120169 virtual_telegram:ballot user=13 poll=poll-1 options=[1]
[0010] t=1797120770 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797120769 total=3
[0011] t=1797120770 virtual_telegram:poll_stopped {"closed_at":1797120770,"message_id":1001,"poll_id":"poll-1","total":3}
[0012] t=1797120770 virtual_telegram:restriction_applied user=5005 status=restricted until_date=1797121370
[0013] t=1797120770 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='Голосование прошло: 2 за, 1 против. Действие выполнено. <b>Инициатор:<'
[0014] t=1797120770 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0015] t=1797120770 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0016] t=1797120770 product_db:vote_result {"failure_reason":"","order_id":"e7d127eb05ad481a9263e8fdad90053c","result":{"approval":{"comparison":"strictly_greater","denominator":2,"numerator":1},"approved":true,"closed_source":"stop_poll","effect_applied_at":1797120770,"effect_capability":"mute","effect_indefinite":false,"effect_periodic":false,"effect_ref":"mute:5005:1797121370","effect_state":"applied","effect_term_seconds":600,"effect_until":1797121370,"eligible":3,"native_total":3,"no":1,"period_recorded":3,"public_result":{"attempts":1,"claimed_at":1797120770,"message_id":1003,"sent_at":1797120770,"state":"sent","token":"c0568ce5ca4f4cac816d7b0216690602"},"reason":"","recorded":3,"stopped":true,"valid":3,"yes":2},"state":"executed","vote_id":"aa4f9a29db1145879e68ee924d47f8fc"}
[0017] t=1797120770 product_db:order_state {"order_id":"e7d127eb05ad481a9263e8fdad90053c","status":"delivered"}
[0018] t=1797120770 check:check changed_yes: expected=2 actual=2 OK
[0019] t=1797120770 check:check changed_no: expected=1 actual=1 OK
[0020] t=1797120770 check:check changed_approved: expected=True actual=True OK
[0021] t=1797120770 check:check changed_order_delivered: expected=<OrderStatus.DELIVERED: 'delivered'> actual=<OrderStatus.DELIVERED: 'delivered'> OK
[0022] t=1797120770 product_db:shop_order_created {"buyer":7001,"duration_seconds":600,"order_id":"8d548e5ae717407da2d7a1b081f9cae3","price":0,"product":"moderation","status":"authorized_unpaid"}
[0023] t=1797120770 virtual_telegram:poll_created poll=poll-2 msg=1004 open_period=600 closes_at=1797121370
[0024] t=1797120770 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1004}
[0025] t=1797120770 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0026] t=1797120770 product_db:shop_execution {"order_id":"8d548e5ae717407da2d7a1b081f9cae3","ref":"","status":"completed"}
[0027] t=1797120770 virtual_telegram:ballot user=11 poll=poll-2 options=[0]
[0028] t=1797120770 virtual_telegram:ballot user=12 poll=poll-2 options=[1]
[0029] t=1797120770 virtual_telegram:ballot user=13 poll=poll-2 options=[0]
[0030] t=1797120770 virtual_telegram:ballot user=13 poll=poll-2 options=[] RETRACTED
[0031] t=1797121371 virtual_telegram:poll_closed_by_timer poll=poll-2 closed_at=1797121370 total=2
[0032] t=1797121371 virtual_telegram:restriction_expired user=5005 status=member until_date=1797121370
[0033] t=1797121371 virtual_telegram:poll_stopped {"closed_at":1797121371,"message_id":1004,"poll_id":"poll-2","total":2}
[0034] t=1797121371 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1005}
[0035] t=1797121371 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1004}
[0036] t=1797121371 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=1004 text='Голосование завершилось ничьей: 1 за, 1 против. Действие не выполнено.'
[0037] t=1797121371 product_db:vote_result {"failure_reason":"vote_not_passed","order_id":"8d548e5ae717407da2d7a1b081f9cae3","result":{"approval":{"comparison":"strictly_greater","denominator":2,"numerator":1},"approved":false,"closed_source":"stop_poll","eligible":2,"native_total":2,"no":1,"period_recorded":2,"public_result":{"attempts":1,"claimed_at":1797121371,"message_id":1006,"sent_at":1797121371,"state":"sent","token":"7a5e75a7b7c54d18b124a623b798f9d3"},"reason":"tie","recorded":2,"stopped":true,"valid":2,"yes":1},"state":"rejected","vote_id":"7922415ada7f42fbbaceee4b5fb7c940"}
[0038] t=1797121371 product_db:order_state {"order_id":"8d548e5ae717407da2d7a1b081f9cae3","status":"cancelled"}
[0039] t=1797121371 check:check retracted_yes: expected=1 actual=1 OK
[0040] t=1797121371 check:check retracted_no: expected=1 actual=1 OK
[0041] t=1797121371 check:check retracted_rejected_reason: expected='tie' actual='tie' OK
[0042] t=1797121371 check:check retracted_order_cancelled: expected=<OrderStatus.CANCELLED: 'cancelled'> actual=<OrderStatus.CANCELLED: 'cancelled'> OK
[0043] t=1797121371 check:verdict verdict=PASS
