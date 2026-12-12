# Virtual Telegram run vtsim-20261212T020022Z-semantic-populated-virtual-chat-a9f7bb

- Scenario: semantic-populated-virtual-chat
- Verdict: PASS
- Seed: 77
- Commit: 4d7194319988296ae8f71a4c04677ad859ccb358
- Checks: 13 (13 ok)

- Final virtual time: 1797040822

[0001] t=1797040822 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, замуть @u5005 на две минуты","user_id":7001}
[0002] t=1797040822 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Предложение на голосование\nДействие: ограничить отправку сообщений.\nУч'
[0003] t=1797040822 check:check primary_preview: expected='preview' actual='preview' OK
[0004] t=1797040822 check:check primary_target: expected=5005 actual=5005 OK
[0005] t=1797040822 check:check primary_duration: expected=120 actual=120 OK
[0006] t=1797040822 check:check primary_price: expected=75 actual=75 OK
[0007] t=1797040822 virtual_participant:user_message {"message_id":5002,"name":"Олег","text":"Бот, запрети @u6003 писать в чат на десять минут","user_id":7002}
[0008] t=1797040822 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=5002 text='Предложение на голосование\nДействие: ограничить отправку сообщений.\nУч'
[0009] t=1797040822 check:check alternative_preview: expected='preview' actual='preview' OK
[0010] t=1797040822 check:check alternative_target: expected=6003 actual=6003 OK
[0011] t=1797040822 check:check alternative_duration: expected=600 actual=600 OK
[0012] t=1797040822 check:check alternative_price: expected=75 actual=75 OK
[0013] t=1797040822 virtual_participant:user_message {"message_id":5003,"name":"Марина","text":"Бот, замуть Тони на пять минут","user_id":7003}
[0014] t=1797040822 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=5003 text='Под это имя подходят несколько участников. Кого именно ты имеешь в вид'
[0015] t=1797040822 check:check ambiguous_not_preview: expected=True actual=True OK
[0016] t=1797040822 check:check ambiguous_clarification_missing: expected=True actual=True OK
[0017] t=1797040822 virtual_participant:button_pressed {"data":"sp:ix:3fbc47d5","message_id":1001,"user_id":7001}
[0018] t=1797040822 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0019] t=1797040822 check:check cancel_state: expected='cancelled' actual='cancelled' OK
[0020] t=1797040822 check:check cancel_no_orders: expected=0 actual=0 OK
[0021] t=1797040822 check:check cancel_no_invoices: expected=0 actual=0 OK
[0022] t=1797040822 check:verdict verdict=PASS
