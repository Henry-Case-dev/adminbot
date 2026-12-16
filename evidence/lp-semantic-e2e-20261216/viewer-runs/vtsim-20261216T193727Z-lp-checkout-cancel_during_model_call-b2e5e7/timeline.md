# Virtual Telegram run vtsim-20261216T193727Z-lp-checkout-cancel_during_model_call-b2e5e7

- Scenario: lp-checkout-cancel_during_model_call
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 6 (6 ok)

- Final virtual time: 1797449847

[0001] t=1797449847 virtual_participant:user_message {"message_id":201,"message_thread_id":null,"reply_to_message_id":null,"text":"/shop@adminbot","user_id":5885953495}
[0002] t=1797449847 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0003] t=1797449847 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:personality:0","text":"Изменить сразу"}],[{"data":"sp:start:personality_vote:0","text":"Через голосование"}],[{"data":"sp:home","text":"← Назад"}]],"text":"🧠 <b>Личность</b>\nМожешь временно изменить мой характер, манеру общения и поведение. Опиши, каким я должен стать.\n\nИзменить сразу — новая личность начнёт действовать после подтверждения.\nЧерез голосование — участники чата решат, принимать ли её."}
[0004] t=1797449847 virtual_participant:button_pressed {"data":"sp:per","message_id":1001,"user_id":5885953495}
[0005] t=1797449847 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='@owner, 🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я должен ст'
[0006] t=1797449847 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797449847 virtual_participant:button_pressed {"data":"sp:start:personality:0","message_id":1001,"user_id":5885953495}
[0008] t=1797449847 virtual_participant:user_message {"message_id":202,"message_thread_id":null,"reply_to_message_id":null,"text":"Стань весёлым экскурсоводом по космосу.","user_id":5885953495}
[0009] t=1797449847 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[],"text":"Оформление отменено."}
[0010] t=1797449847 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0011] t=1797449847 virtual_participant:button_pressed {"data":"sp:x:1d6ed0a1","message_id":1002,"user_id":5885953495}
[0012] t=1797449847 check:check cancel_during_model_call:cancelled_during_call: expected='cancelled' actual='cancelled' OK
[0013] t=1797449847 check:check cancel_during_model_call:late_result_does_not_revive: expected='cancelled' actual='cancelled' OK
[0014] t=1797449847 check:check cancel_during_model_call:late_result_not_written: expected='' actual='' OK
[0015] t=1797449847 check:check cancel_during_model_call:late_result_no_order_or_invoice: expected=[0, 0] actual=[0, 0] OK
[0016] t=1797449847 check:check cancel_during_model_call:late_result_no_writer: expected=0 actual=0 OK
[0017] t=1797449847 check:check cancel_during_model_call:no_live_draft_left: expected=None actual=None OK
[0018] t=1797449847 check:verdict verdict=PASS
