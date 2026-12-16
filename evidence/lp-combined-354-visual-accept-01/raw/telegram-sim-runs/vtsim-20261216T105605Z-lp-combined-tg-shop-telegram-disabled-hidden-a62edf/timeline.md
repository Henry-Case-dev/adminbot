# Virtual Telegram run vtsim-20261216T105605Z-lp-combined-tg-shop-telegram-disabled-hidden-a62edf

- Scenario: lp-combined-tg-shop-telegram-disabled-hidden
- Verdict: PASS
- Seed: 1234
- Commit: fc7e8a0dc0d3cd88e33092bc01a28fb0c8255ad2
- Checks: 4 (4 ok)

- Final virtual time: 1797325200

[0001] t=1797325200 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='🛒 <b>Магазин</b> — Adminbot\nЗдесь можно временно изменить мой характер'
[0002] t=1797325200 check:check telegram-disabled-hidden.avatar_hidden: expected=True actual=True OK
[0003] t=1797325200 check:check telegram-disabled-hidden.vote_hidden: expected=True actual=True OK
[0004] t=1797325200 check:check telegram-disabled-hidden.personality_immediate_direct: expected=True actual=True OK
[0005] t=1797325200 check:check telegram-disabled-hidden.compact_buttons_preserved: expected=True actual=True OK
[0006] t=1797325200 check:verdict verdict=PASS
