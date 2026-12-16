# Virtual Telegram run vtsim-20261216T184645Z-lp-checkout-expiry_abandon_restart-851f4a

- Scenario: lp-checkout-expiry_abandon_restart
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 16 (16 ok)

- Final virtual time: 1797446985

[0001] t=1797446804 virtual_participant:user_message {"message_id":201,"message_thread_id":null,"reply_to_message_id":null,"text":"/shop@adminbot","user_id":5885953495}
[0002] t=1797446804 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0003] t=1797446804 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:personality:0","text":"Изменить сразу"}],[{"data":"sp:start:personality_vote:0","text":"Через голосование"}],[{"data":"sp:home","text":"← Назад"}]],"text":"🧠 <b>Личность</b>\nМожешь временно изменить мой характер, манеру общения и поведение. Опиши, каким я должен стать.\n\nИзменить сразу — новая личность начнёт действовать после подтверждения.\nЧерез голосование — участники чата решат, принимать ли её."}
[0004] t=1797446804 virtual_participant:button_pressed {"data":"sp:per","message_id":1001,"user_id":5885953495}
[0005] t=1797446804 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='@owner, 🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я должен ст'
[0006] t=1797446804 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797446804 virtual_participant:button_pressed {"data":"sp:start:personality:0","message_id":1001,"user_id":5885953495}
[0008] t=1797446804 virtual_participant:user_message {"message_id":202,"message_thread_id":null,"reply_to_message_id":null,"text":"@adminbot коротко расскажи, что нового?","user_id":7002}
[0009] t=1797446804 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='В чате за последние сутки ничего особо нового - сплошная болтовня. Кос'
[0010] t=1797446985 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1002,"reply_markup":[],"text":"🧠 <b>Личность</b>\nОформление отменено: не было ответа. Ничего не списано и не запущено. Чтобы оформить заново, откройте /shop."}
[0011] t=1797446985 virtual_participant:user_message {"message_id":203,"message_thread_id":null,"reply_to_message_id":null,"text":"@adminbot как сам вообще?","user_id":5885953495}
[0012] t=1797446985 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='Живой, полный сил и дешёвого VPS, рутпасс вот сбросил без спроса - сам'
[0013] t=1797446985 virtual_participant:user_message {"message_id":204,"message_thread_id":null,"reply_to_message_id":null,"text":"/shop@adminbot","user_id":5885953495}
[0014] t=1797446985 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0015] t=1797446985 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1005,"reply_markup":[[{"data":"sp:start:personality:0","text":"Изменить сразу"}],[{"data":"sp:start:personality_vote:0","text":"Через голосование"}],[{"data":"sp:home","text":"← Назад"}]],"text":"🧠 <b>Личность</b>\nМожешь временно изменить мой характер, манеру общения и поведение. Опиши, каким я должен стать.\n\nИзменить сразу — новая личность начнёт действовать после подтверждения.\nЧерез голосование — участники чата решат, принимать ли её."}
[0016] t=1797446985 virtual_participant:button_pressed {"data":"sp:per","message_id":1005,"user_id":5885953495}
[0017] t=1797446985 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=1005 text='@owner, 🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я должен ст'
[0018] t=1797446985 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1005}
[0019] t=1797446985 virtual_participant:button_pressed {"data":"sp:start:personality:0","message_id":1005,"user_id":5885953495}
[0020] t=1797446985 check:check expiry_abandon_restart:open_prompt_shown: expected=True actual=True OK
[0021] t=1797446985 check:check expiry_abandon_restart:wait_default_three_minutes: expected=180 actual=180 OK
[0022] t=1797446985 check:check expiry_abandon_restart:other_participant_keeps_draft: expected=True actual=True OK
[0023] t=1797446985 check:check expiry_abandon_restart:other_participant_does_not_extend_wait: expected=True actual=True OK
[0024] t=1797446985 check:check expiry_abandon_restart:other_participant_gets_answer: expected=True actual=True OK
[0025] t=1797446985 check:check expiry_abandon_restart:sweep_closes_abandoned_checkout: expected='expired' actual='expired' OK
[0026] t=1797446985 check:check expiry_abandon_restart:sweep_detaches_old_window: expected=None actual=None OK
[0027] t=1797446985 check:check expiry_abandon_restart:no_order_or_invoice_after_expiry: expected=[0, 0] actual=[0, 0] OK
[0028] t=1797446985 check:check expiry_abandon_restart:expiry_sweep_timed_out: expected=1 actual=1 OK
[0029] t=1797446985 check:check expiry_abandon_restart:expired_not_in_l1_context: expected=False actual=False OK
[0030] t=1797446985 check:check expiry_abandon_restart:ordinary_turn_answered_by_writer: expected=True actual=True OK
[0031] t=1797446985 check:check expiry_abandon_restart:old_checkout_not_revived: expected='expired' actual='expired' OK
[0032] t=1797446985 check:check expiry_abandon_restart:no_new_draft_by_ordinary_message: expected=True actual=True OK
[0033] t=1797446985 check:check expiry_abandon_restart:still_no_order_or_invoice: expected=[0, 0] actual=[0, 0] OK
[0034] t=1797446985 check:check expiry_abandon_restart:explicit_new_start_is_fresh: expected=True actual=True OK
[0035] t=1797446985 check:check expiry_abandon_restart:old_token_stays_terminal: expected='expired' actual='expired' OK
[0036] t=1797446985 check:verdict verdict=PASS
