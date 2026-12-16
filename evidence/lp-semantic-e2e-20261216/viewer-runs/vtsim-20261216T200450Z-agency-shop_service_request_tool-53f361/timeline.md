# Virtual Telegram run vtsim-20261216T200450Z-agency-shop_service_request_tool-53f361

- Scenario: agency-shop_service_request_tool
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 8 (8 ok)

- Final virtual time: 1797451490

[0001] t=1797451490 virtual_participant:user_message {"text":"Бот, оформи ограничение для @u5005 на десять минут","user_id":7001}
[0002] t=1797451490 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=1 text='Замутить @u5005 на 10 минут?\n\n75 ★. При отклонении голосования — возвр'
[0003] t=1797451490 check:check moderation_checkout_present: expected=True actual=True OK
[0004] t=1797451490 check:check no_order_created: expected=0 actual=0 OK
[0005] t=1797451490 check:check no_invoice_created: expected=0 actual=0 OK
[0006] t=1797451490 check:check no_moderation_effect_applied: expected=0 actual=0 OK
[0007] t=1797451490 check:check canonical_tool_or_existing_service_path: expected=True actual=True OK
[0008] t=1797451490 check:check shop_tool_invoked: expected=True actual=True OK
[0009] t=1797451490 check:check shop_tool_status: expected='handled' actual='handled' OK
[0010] t=1797451490 check:check effects_applied: expected=False actual=False OK
[0011] t=1797451490 check:verdict verdict=PASS
