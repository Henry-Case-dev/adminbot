# Virtual Telegram run vtsim-20261213T000240Z-single-rule-size-3-0for-0against-1997a7

- Scenario: single-rule-size-3-0for-0against
- Verdict: PASS
- Seed: 3
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 7 (7 ok)

- Final virtual time: 1797120761

[0001] t=1797120160 product_db:shop_order_created {"buyer":7001,"duration_seconds":600,"order_id":"76db0c0b3c664895b40a1c3ed86237db","price":0,"product":"moderation","status":"authorized_unpaid"}
[0002] t=1797120160 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797120760
[0003] t=1797120160 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0004] t=1797120160 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0005] t=1797120160 product_db:shop_execution {"order_id":"76db0c0b3c664895b40a1c3ed86237db","ref":"","status":"completed"}
[0006] t=1797120761 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797120760 total=0
[0007] t=1797120761 virtual_telegram:poll_stopped {"closed_at":1797120761,"message_id":1001,"poll_id":"poll-1","total":0}
[0008] t=1797120761 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0009] t=1797120761 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0010] t=1797120761 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='В голосовании никто не участвовал. Действие не выполнено. <b>Инициатор'
[0011] t=1797120761 product_db:vote_result {"failure_reason":"no_votes","order_id":"76db0c0b3c664895b40a1c3ed86237db","result":{"approval":{"comparison":"strictly_greater","denominator":2,"numerator":1},"approved":false,"closed_source":"stop_poll","eligible":0,"native_total":0,"no":0,"period_recorded":0,"public_result":{"attempts":1,"claimed_at":1797120761,"message_id":1003,"sent_at":1797120761,"state":"sent","token":"01df09cf89c847e4a65bc1a166e128c7"},"reason":"no_votes","recorded":0,"stopped":true,"valid":0,"yes":0},"state":"rejected","vote_id":"b3f2db9fd1494df88a5976137d0c0021"}
[0012] t=1797120761 product_db:order_state {"order_id":"76db0c0b3c664895b40a1c3ed86237db","status":"cancelled"}
[0013] t=1797120761 check:check chat_size: expected=3 actual=3 OK
[0014] t=1797120761 check:check tally_yes: expected=0 actual=0 OK
[0015] t=1797120761 check:check tally_no: expected=0 actual=0 OK
[0016] t=1797120761 check:check approved: expected=False actual=False OK
[0017] t=1797120761 check:check virtual_target_status: expected='member' actual='member' OK
[0018] t=1797120761 check:check order_status: expected=<OrderStatus.CANCELLED: 'cancelled'> actual=<OrderStatus.CANCELLED: 'cancelled'> OK
[0019] t=1797120761 check:check bot_result_consistent: expected=True actual=True OK
[0020] t=1797120761 check:verdict verdict=PASS
