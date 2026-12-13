# Virtual Telegram run vtsim-20261213T004254Z-owner-free-virtual-acceptance-04614f

- Scenario: owner-free-virtual-acceptance
- Verdict: PASS
- Seed: 41
- Commit: 53602fccdb93bfb69b1c921d8ef50f70a7d29447
- Checks: 33 (33 ok)

- Final virtual time: 1797123776

[0001] t=1797122574 virtual_participant:user_message {"name":"Владелец","text":"замуть U11 на час","user_id":9001}
[0002] t=1797122574 product_semantic:intake_preview {"buttons":["Начать голосование","Изменить","Отмена"],"case":"mute","effective_price_xtr":75,"free":true,"owner_privilege":true,"price_xtr":0,"status":"preview"}
[0003] t=1797122574 check:check mute:preview: expected='preview' actual='preview' OK
[0004] t=1797122574 check:check mute:free: expected=True actual=True OK
[0005] t=1797122574 check:check mute:owner_privilege: expected=True actual=True OK
[0006] t=1797122574 check:check mute:payable_zero: expected=0 actual=0 OK
[0007] t=1797122574 check:check mute:public_price_kept: expected=75 actual=75 OK
[0008] t=1797122574 check:check mute:confirm_label: expected='Начать голосование' actual='Начать голосование' OK
[0009] t=1797122574 product_semantic:intake_confirm {"case":"mute","free_authorized":true,"invoice_sent":false,"order_id":"ff675abb2f95ad5aa4db9db64719a438","status":"purchased"}
[0010] t=1797122574 check:check mute:purchased: expected='purchased' actual='purchased' OK
[0011] t=1797122574 check:check mute:admin_bypass: expected='admin_bypass' actual='admin_bypass' OK
[0012] t=1797122574 check:check mute:no_payment: expected=False actual=False OK
[0013] t=1797122574 check:check mute:no_ledger: expected=[] actual=[] OK
[0014] t=1797122574 check:check mute:no_invoice: expected=[] actual=[] OK
[0015] t=1797122574 check:check mute:order_count: expected=1 actual=1 OK
[0016] t=1797122574 virtual_telegram:poll_created poll=poll-1 msg=1001 open_period=600 closes_at=1797123174
[0017] t=1797122574 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1001}
[0018] t=1797122574 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Бесплатно. Одобрено, если «За» больше «Против».'
[0019] t=1797122574 product_lifecycle:vote_published {"case":"mute","options":null,"poll_id":"poll-1","question":"Замутить U11 на 1 час?","vote_id":"15defceccce34cdca5e11ba70d9b1b0d"}
[0020] t=1797122574 virtual_telegram:ballot user=9001 poll=poll-1 options=[0]
[0021] t=1797122574 virtual_telegram:ballot user=12 poll=poll-1 options=[0]
[0022] t=1797122574 virtual_telegram:ballot user=13 poll=poll-1 options=[0]
[0023] t=1797123175 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797123174 total=3
[0024] t=1797123175 virtual_telegram:poll_stopped {"closed_at":1797123175,"message_id":1001,"poll_id":"poll-1","total":3}
[0025] t=1797123175 virtual_telegram:restriction_applied user=11 status=restricted until_date=1797126775
[0026] t=1797123175 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=1001 text='Голосование прошло: 3 за, 0 против. Действие выполнено. <b>Инициатор:<'
[0027] t=1797123175 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0028] t=1797123175 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1001}
[0029] t=1797123175 product_lifecycle:vote_finalized {"approved":true,"case":"mute","effect_capability":"mute","effect_state":"applied","no":0,"state":"executed","vote_id":"15defceccce34cdca5e11ba70d9b1b0d","yes":3}
[0030] t=1797123175 check:check mute:vote_executed: expected='executed' actual='executed' OK
[0031] t=1797123175 check:check mute:vote_approved: expected=True actual=True OK
[0032] t=1797123175 check:check mute:effect_applied: expected='applied' actual='applied' OK
[0033] t=1797123175 virtual_telegram:restriction_applied user=None status=None until_date=None
[0034] t=1797123175 check:check mute:target_status: expected='restricted' actual='restricted' OK
[0035] t=1797123175 check:check mute:cannot_send: expected=False actual=False OK
[0036] t=1797123175 check:owner_free_case_result {"case":"mute","ok":true}
[0037] t=1797123175 virtual_participant:user_message {"name":"Владелец","text":"предложи новую личность: говори коротко и по делу","user_id":9001}
[0038] t=1797123175 product_semantic:intake_preview {"buttons":["Начать голосование","Изменить","Отмена"],"case":"personality_vote","effective_price_xtr":75,"free":true,"owner_privilege":true,"price_xtr":0,"status":"preview"}
[0039] t=1797123175 check:check personality_vote:preview: expected='preview' actual='preview' OK
[0040] t=1797123175 check:check personality_vote:free: expected=True actual=True OK
[0041] t=1797123175 check:check personality_vote:owner_privilege: expected=True actual=True OK
[0042] t=1797123175 check:check personality_vote:payable_zero: expected=0 actual=0 OK
[0043] t=1797123175 check:check personality_vote:public_price_kept: expected=75 actual=75 OK
[0044] t=1797123175 check:check personality_vote:confirm_label: expected='Начать голосование' actual='Начать голосование' OK
[0045] t=1797123175 product_semantic:intake_confirm {"case":"personality_vote","free_authorized":true,"invoice_sent":false,"order_id":"2b8285ab69b60d15341d4ddbb1a37ef7","status":"purchased"}
[0046] t=1797123175 check:check personality_vote:purchased: expected='purchased' actual='purchased' OK
[0047] t=1797123175 check:check personality_vote:admin_bypass: expected='admin_bypass' actual='admin_bypass' OK
[0048] t=1797123175 check:check personality_vote:no_payment: expected=False actual=False OK
[0049] t=1797123175 check:check personality_vote:no_ledger: expected=[] actual=[] OK
[0050] t=1797123175 check:check personality_vote:no_invoice: expected=[] actual=[] OK
[0051] t=1797123175 check:check personality_vote:order_count: expected=2 actual=2 OK
[0052] t=1797123175 virtual_telegram:poll_created poll=poll-2 msg=1004 open_period=600 closes_at=1797123775
[0053] t=1797123175 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1004}
[0054] t=1797123175 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=None text='Предложение новой личности для этого чата. Полный текст ниже — неизмен'
[0055] t=1797123175 product_lifecycle:vote_published {"case":"personality_vote","options":null,"poll_id":"poll-2","question":"Принять предложенную личность на 1 дн.?","vote_id":"9746419ec8eb4a9b9daf88f9cabe7a29"}
[0056] t=1797123175 virtual_telegram:ballot user=9001 poll=poll-2 options=[0]
[0057] t=1797123175 virtual_telegram:ballot user=12 poll=poll-2 options=[0]
[0058] t=1797123175 virtual_telegram:ballot user=13 poll=poll-2 options=[0]
[0059] t=1797123776 virtual_telegram:poll_closed_by_timer poll=poll-2 closed_at=1797123775 total=3
[0060] t=1797123776 virtual_telegram:poll_stopped {"closed_at":1797123776,"message_id":1004,"poll_id":"poll-2","total":3}
[0061] t=1797123776 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=1004 text='Голосование прошло: 3 за, 0 против. Новая личность применена. <b>Иници'
[0062] t=1797123776 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1005}
[0063] t=1797123776 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1004}
[0064] t=1797123776 product_lifecycle:vote_finalized {"approved":true,"case":"personality_vote","effect_capability":null,"effect_state":null,"no":0,"state":"executed","vote_id":"9746419ec8eb4a9b9daf88f9cabe7a29","yes":3}
[0065] t=1797123776 check:check personality_vote:vote_executed: expected='executed' actual='executed' OK
[0066] t=1797123776 check:check personality_vote:vote_approved: expected=True actual=True OK
[0067] t=1797123776 product_effect:persona_applied {"case":"personality_vote","overrides":"предложи новую личность: говори коротко и по делу","writes":1}
[0068] t=1797123776 check:check personality_vote:persona_written: expected=True actual=True OK
[0069] t=1797123776 check:check personality_vote:persona_contains_proposal: expected=True actual=True OK
[0070] t=1797123776 check:owner_free_case_result {"case":"personality_vote","ok":true}
[0071] t=1797123776 check:verdict verdict=PASS
