# Virtual Telegram run vtsim-20261212T020049Z-semantic-populated-virtual-chat-4ac3c8

- Scenario: semantic-populated-virtual-chat
- Verdict: PASS
- Seed: 77
- Commit: 4d7194319988296ae8f71a4c04677ad859ccb358
- Checks: 7 (7 ok)

- Final virtual time: 1797040849

[0001] t=1797040849 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, замуть @u5005 на две минуты","user_id":7001}
[0002] t=1797040849 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Предложение на голосование\nДействие: ограничить отправку сообщений.\nУч'
[0003] t=1797040849 check:check primary_preview: expected='preview' actual='preview' OK
[0004] t=1797040849 check:check primary_target: expected=5005 actual=5005 OK
[0005] t=1797040849 check:check primary_duration: expected=120 actual=120 OK
[0006] t=1797040849 check:check primary_price: expected=0 actual=0 OK
[0007] t=1797040849 virtual_participant:button_pressed {"data":"sp:ix:98a8df79","message_id":1001,"user_id":7001}
[0008] t=1797040849 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0009] t=1797040849 check:check cancel_state: expected='cancelled' actual='cancelled' OK
[0010] t=1797040849 check:check cancel_no_orders: expected=0 actual=0 OK
[0011] t=1797040849 check:check cancel_no_invoices: expected=0 actual=0 OK
[0012] t=1797040849 check:verdict verdict=PASS
