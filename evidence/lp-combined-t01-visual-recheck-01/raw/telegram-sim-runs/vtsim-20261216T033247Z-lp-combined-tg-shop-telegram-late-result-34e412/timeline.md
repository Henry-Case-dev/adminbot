# Virtual Telegram run vtsim-20261216T033247Z-lp-combined-tg-shop-telegram-late-result-34e412

- Scenario: lp-combined-tg-shop-telegram-late-result
- Verdict: PASS
- Seed: 1234
- Commit: 38c24c2a34261a70b55ff36ecbf2cd6e594fa805
- Checks: 9 (9 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_participant:user_message {"message_id":900,"name":"Покупатель","text":"/shop@adminbot","user_id":7001}
[0002] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0003] t=1797325200 virtual_participant:callback_pressed {"button_text":"🧠 Личность","callback_data":"sp:start:personality:0","message_id":1001,"name":"U7001","user_id":7001}
[0004] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я должен стать.\n\nОт'
[0005] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0006] t=1797325200 virtual_participant:user_message {"message_id":910,"name":"Покупатель","text":"Поздняя личность","user_id":7001}
[0007] t=1797325200 virtual_participant:callback_pressed {"button_text":"Отмена","callback_data":"sp:x:5d7e862b","message_id":1002,"name":"U7001","user_id":7001}
[0008] t=1797325200 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[],"text":"Оформление отменено."}
[0009] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1002}
[0010] t=1797325200 check:check telegram-late-result.home_has_personality_start: expected=True actual=True OK
[0011] t=1797325200 check:check telegram-late-result.draft_open: expected=True actual=True OK
[0012] t=1797325200 check:check telegram-late-result.model_call_inflight_before_cancel: expected=True actual=True OK
[0013] t=1797325200 check:check telegram-late-result.cancelled_before_result: expected=True actual=True OK
[0014] t=1797325200 check:check telegram-late-result.late_result_ignored_keeps_cancelled: expected=True actual=True OK
[0015] t=1797325200 check:check telegram-late-result.no_order_or_invoice_after_late_result: expected=True actual=True OK
[0016] t=1797325200 check:check telegram-late-result.no_late_card_or_reply: expected=True actual=True OK
[0017] t=1797325200 check:check telegram-late-result.no_writer_reply_duplicate: expected=True actual=True OK
[0018] t=1797325200 check:check telegram-late-result.cancelled_card_copy: expected=True actual=True OK
[0019] t=1797325200 check:verdict verdict=PASS
