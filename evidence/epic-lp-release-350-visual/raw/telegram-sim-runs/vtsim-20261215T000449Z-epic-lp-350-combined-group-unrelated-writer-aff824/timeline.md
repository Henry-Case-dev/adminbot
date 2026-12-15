# Virtual Telegram run vtsim-20261215T000449Z-epic-lp-350-combined-group-unrelated-writer-aff824

- Scenario: epic-lp-350-combined-group-unrelated-writer
- Verdict: PASS
- Seed: 350
- Commit: 960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d
- Checks: 5 (5 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_participant:user_message {"message_id":100,"name":"Покупатель","reply_to_message_id":null,"text":"/shop@adminbot","thread_id":null,"user_id":7001}
[0002] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nПокупки и поручения в этой беседе.\n\nСейчас'
[0003] t=1797325200 virtual_participant:callback_pressed {"button_text":"🧠 Личность","callback_data":"sp:start:personality:0","message_id":1001,"name":"Покупатель","user_id":7001}
[0004] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=1001 text='🧠 <b>Личность</b>\nНапиши обычным сообщением, каким я должен стать.'
[0005] t=1797325200 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1001}
[0006] t=1797325200 virtual_participant:user_message {"message_id":301,"name":"Покупатель","reply_to_message_id":null,"text":"как сам вообще?","thread_id":null,"user_id":7001}
[0007] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Норм, сам как?'
[0008] t=1797325200 check:check group-unrelated-writer.draft_remains: expected=True actual=True OK
[0009] t=1797325200 check:check group-unrelated-writer.writer_replied: expected=True actual=True OK
[0010] t=1797325200 check:check group-unrelated-writer.no_content_confirm_or_order: expected=True actual=True OK
[0011] t=1797325200 check:check group-unrelated-writer.distinct_shop_card_vs_writer: expected=True actual=True OK
[0012] t=1797325200 check:check group-unrelated-writer.shop_card_no_tokens: expected=True actual=True OK
[0013] t=1797325200 check:verdict verdict=PASS
