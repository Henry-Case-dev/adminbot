# Virtual Telegram run vtsim-20261216T200134Z-agency-parameters_read_acl_negative-e7fab8

- Scenario: agency-parameters_read_acl_negative
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 5 (5 ok)

- Final virtual time: 1797451293

[0001] t=1797451293 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, покажи значение настройки flags.summary_enabled в этом чате","user_id":7001}
[0002] t=1797451293 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Значение flags.summary_enabled в этом чате достать не удалось - параме'
[0003] t=1797451293 check:check tool_invoked: expected=True actual=True OK
[0004] t=1797451293 check:check tool_status: expected='ok' actual='ok' OK
[0005] t=1797451293 check:check denied_read_no_value_leak: expected=False actual=False OK
[0006] t=1797451293 check:check summary_setting_denied: expected=True actual=True OK
[0007] t=1797451293 check:check chat_override_unchanged: expected=True actual=True OK
[0008] t=1797451293 check:verdict verdict=PASS
