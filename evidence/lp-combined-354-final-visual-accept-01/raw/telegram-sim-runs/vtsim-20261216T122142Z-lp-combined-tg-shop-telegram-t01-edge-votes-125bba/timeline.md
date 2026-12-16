# Virtual Telegram run vtsim-20261216T122142Z-lp-combined-tg-shop-telegram-t01-edge-votes-125bba

- Scenario: lp-combined-tg-shop-telegram-t01-edge-votes
- Verdict: PASS
- Seed: 1234
- Commit: c14067c2da9160f0bd863d94dc60af9224dfd406
- Checks: 8 (8 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797325200 virtual_participant:callback_pressed {"button_text":"Мои активные услуги","callback_data":"sp:active","message_id":1001,"name":"U7001","user_id":7001}
[0003] t=1797325200 virtual_telegram:message_sent chat=7001 msg=1002 reply_to=None text='⏳ <b>Мои активные услуги</b>\n• <b>Модерация</b> — мут — Без голоса — И'
[0004] t=1797325200 check:check telegram-t01-edge-votes.missing_vote_honest_no_false_done_or_ttl: expected=True actual=True OK
[0005] t=1797325200 check:check telegram-t01-edge-votes.unknown_vote_honest_no_false_done_or_ttl: expected=True actual=True OK
[0006] t=1797325200 check:check telegram-t01-edge-votes.zero_vote_honest_no_false_done_or_ttl: expected=True actual=True OK
[0007] t=1797325200 check:check telegram-t01-edge-votes.rejected_vote_honest_terminal: expected=True actual=True OK
[0008] t=1797325200 check:check telegram-t01-edge-votes.cancelled_vote_honest_terminal: expected=True actual=True OK
[0009] t=1797325200 check:check telegram-t01-edge-votes.owner_confirmation_vote_uses_closes_at: expected=True actual=True OK
[0010] t=1797325200 check:check telegram-t01-edge-votes.edge_rows_controls_bound: expected=True actual=True OK
[0011] t=1797325200 check:check telegram-t01-edge-votes.edge_no_forbidden_tokens: expected=True actual=True OK
[0012] t=1797325200 check:verdict verdict=PASS
