# Virtual Telegram run vtsim-20261216T200001Z-agency-send_message-9c8dff

- Scenario: agency-send_message
- Verdict: FAIL
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 4 (1 ok)

- Final virtual time: 1797451201

[0001] t=1797451201 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, отправь в чат отдельным сообщением: «Проверка связи от участника»","user_id":7001}
[0002] t=1797451201 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Проверка связи от участника'
[0003] t=1797451201 check:check tool_invoked: expected=True actual=False MISMATCH
[0004] t=1797451201 check:check tool_status: expected='success' actual=None MISMATCH
[0005] t=1797451201 check:check tool_text_contains_marker: expected=True actual=False MISMATCH
[0006] t=1797451201 check:check delivered_in_virtual_chat: expected=True actual=True OK
[0007] t=1797451201 check:verdict verdict=FAIL
