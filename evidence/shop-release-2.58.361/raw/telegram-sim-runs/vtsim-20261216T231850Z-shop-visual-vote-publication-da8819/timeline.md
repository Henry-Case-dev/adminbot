# Virtual Telegram run vtsim-20261216T231850Z-shop-visual-vote-publication-da8819

- Scenario: shop-visual-vote-publication
- Verdict: PASS
- Seed: 12
- Commit: b6bf0291a4d81e0db8d39e27598f4d2c1e7e19df
- Checks: 0 (0 ok)

- Final virtual time: 1797463127

[0001] t=1797463127 product_db:shop_order_created {"buyer":9001,"duration_seconds":3600,"order_id":"6a350be0152a4d6c91d2aecb2be7795b","price":0,"product":"moderation","status":"authorized_unpaid"}
[0002] t=1797463127 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797463727
[0003] t=1797463127 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0004] t=1797463127 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0005] t=1797463127 product_db:shop_order_created {"buyer":9001,"duration_seconds":3600,"order_id":"0b482ae019064bc6947be05b408bb382","price":0,"product":"personality_vote","status":"authorized_unpaid"}
[0006] t=1797463127 virtual_telegram:poll_created poll=poll-2 msg=1003 open_period=600 closes_at=1797463727
[0007] t=1797463127 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1003}
[0008] t=1797463127 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='Предложение новой личности для этого чата.\n\nОтвечать исключительно сти'
[0009] t=1797463127 check:verdict verdict=PASS
