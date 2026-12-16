# Virtual Telegram run vtsim-20261216T200442Z-agency-shop_service_request-f19825

- Scenario: agency-shop_service_request
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 5 (5 ok)

- Final virtual time: 1797451482

[0001] t=1797451482 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, ограничь @u5005 писать сообщения на десять минут","user_id":7001}
[0002] t=1797451482 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Замутить @u5005 на 10 минут?\n\n75 ★. При отклонении голосования — возвр'
[0003] t=1797451482 check:check moderation_checkout_present: expected=True actual=True OK
[0004] t=1797451482 check:check no_order_created: expected=0 actual=0 OK
[0005] t=1797451482 check:check no_invoice_created: expected=0 actual=0 OK
[0006] t=1797451482 check:check no_moderation_effect_applied: expected=0 actual=0 OK
[0007] t=1797451482 check:check canonical_tool_or_existing_service_path: expected=True actual=True OK
[0008] t=1797451482 check:verdict verdict=PASS
