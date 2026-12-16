# Virtual Telegram run vtsim-20261216T190950Z-extra-personality_vote_writer-445f55

- Scenario: extra-personality_vote_writer
- Verdict: FAIL
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 8 (3 ok)

- Final virtual time: 1797448190

[0001] t=1797448190 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797448190 virtual_participant:user_message {"message_id":201,"text":"/shop@adminbot","user_id":9001}
[0003] t=1797448190 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:start:personality:0","text":"Изменить сразу"}],[{"data":"sp:start:personality_vote:0","text":"Через голосование"}],[{"data":"sp:home","text":"← Назад"}]],"text":"🧠 <b>Личность</b>\nМожешь временно изменить мой характер, манеру общения и поведение. Опиши, каким я должен стать.\n\nИзменить сразу — новая личность начнёт действовать после подтверждения.\nЧерез голосование — участники чата решат, принимать ли её."}
[0004] t=1797448190 virtual_participant:button_pressed {"data":"sp:per","message_id":1001,"user_id":9001}
[0005] t=1797448190 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='@owner, 🗳 <b>Личность через голосование</b>\nОпишите предлагаемую лично'
[0006] t=1797448190 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0007] t=1797448190 virtual_participant:button_pressed {"data":"sp:start:personality_vote:0","message_id":1001,"user_id":9001}
[0008] t=1797448190 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=202 text='мои мозги расплавились от твоего бреда'
[0009] t=1797448190 virtual_participant:user_message {"message_id":202,"text":"Ты загадочный астроном: говори о звёздах и загадывай короткие загадки.","user_id":9001}
[0010] t=1797448190 check:check personality_vote_writer:personality_choice_offers_vote: expected=True actual=True OK
[0011] t=1797448190 check:check personality_vote_writer:vote_checkout_awaits_description: expected='awaiting_description' actual='awaiting_description' OK
[0012] t=1797448190 check:check personality_vote_writer:natural_description_reaches_content_confirm: expected='awaiting_content_confirm' actual='awaiting_description' MISMATCH
[0013] t=1797448190 check:check personality_vote_writer:description_saved: expected=True actual=False MISMATCH
[0014] t=1797448190 check:check personality_vote_writer:no_writer_during_checkout_answer: expected=0 actual=1 MISMATCH
[0015] t=1797448190 check:check personality_vote_writer:content_confirm_card_for_vote: expected=True actual=False MISMATCH
[0016] t=1797448190 check:check personality_vote_writer:owner_free_order_created: expected=1 actual=None MISMATCH
[0017] t=1797448190 check:check personality_vote_writer:no_invoice_for_owner_free: expected=0 actual=0 OK
[0018] t=1797448190 check:verdict verdict=FAIL
[0019] t=1797448190 check:verdict verdict=FAIL
