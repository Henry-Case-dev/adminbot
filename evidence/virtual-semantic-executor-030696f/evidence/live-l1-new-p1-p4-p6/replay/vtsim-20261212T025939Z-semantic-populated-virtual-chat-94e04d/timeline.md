# Virtual Telegram run vtsim-20261212T025939Z-semantic-populated-virtual-chat-94e04d

- Scenario: semantic-populated-virtual-chat
- Verdict: PASS
- Seed: 77
- Commit: 030696fc8eab0a359cfa241ba7996f1ef2b79648
- Checks: 17 (17 ok)

- Final virtual time: 1797044379

[0001] t=1797044379 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, ограничь @u5005 отправлять сообщения на полтора часа","user_id":7001}
[0002] t=1797044379 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0003] t=1797044379 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Предложение на голосование\nДействие: ограничить отправку сообщений.\nУч'
[0004] t=1797044379 check:check primary_preview: expected='preview' actual='preview' OK
[0005] t=1797044379 check:check primary_capability: expected='mute' actual='mute' OK
[0006] t=1797044379 check:check primary_target: expected=5005 actual=5005 OK
[0007] t=1797044379 check:check primary_duration: expected=5400 actual=5400 OK
[0008] t=1797044379 check:check primary_price: expected=0 actual=0 OK
[0009] t=1797044379 check:check primary_free: expected=True actual=True OK
[0010] t=1797044379 check:check primary_card_confirm_button: expected=True actual=True OK
[0011] t=1797044379 check:check primary_card_cancel_button: expected=True actual=True OK
[0012] t=1797044379 virtual_participant:user_message {"message_id":5002,"name":"Марина","text":"Бот, ограничь Тони в отправке сообщений на двадцать минут","user_id":7003}
[0013] t=1797044379 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0014] t=1797044379 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0015] t=1797044379 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0016] t=1797044379 virtual_telegram:chat_action {"action":"typing","chat_id":-1005778012842}
[0017] t=1797044379 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=5002 text='Под это имя подходят несколько участников. Кого именно ты имеешь в вид'
[0018] t=1797044379 check:check ambiguous_not_preview: expected=True actual=True OK
[0019] t=1797044379 check:check ambiguous_clarification_missing: expected=True actual=True OK
[0020] t=1797044379 check:check ambiguous_no_orders: expected=0 actual=0 OK
[0021] t=1797044379 check:check ambiguous_has_question: expected=True actual=True OK
[0022] t=1797044379 check:check cancel_current_token: expected='20ac97e6' actual='20ac97e6' OK
[0023] t=1797044379 virtual_participant:button_pressed {"data":"sp:ix:20ac97e6","message_id":1001,"user_id":7001}
[0024] t=1797044379 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0025] t=1797044379 check:check cancel_state: expected='cancelled' actual='cancelled' OK
[0026] t=1797044379 check:check cancel_no_orders: expected=0 actual=0 OK
[0027] t=1797044379 check:check cancel_no_invoices: expected=0 actual=0 OK
[0028] t=1797044379 check:check cancel_no_charge: expected=0 actual=0 OK
[0029] t=1797044379 check:verdict verdict=PASS
