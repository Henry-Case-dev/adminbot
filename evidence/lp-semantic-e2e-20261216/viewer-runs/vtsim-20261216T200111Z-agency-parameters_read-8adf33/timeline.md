# Virtual Telegram run vtsim-20261216T200111Z-agency-parameters_read-8adf33

- Scenario: agency-parameters_read
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 4 (4 ok)

- Final virtual time: 1797451271

[0001] t=1797451271 virtual_participant:user_message {"message_id":5001,"name":"Владелец","text":"Бот, покажи значение настройки flags.summary_enabled в этом чате","user_id":9001}
[0002] t=1797451271 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='flags.summary_enabled в этом чате включён - true. Пересказы работают, '
[0003] t=1797451271 check:check tool_invoked: expected=True actual=True OK
[0004] t=1797451271 check:check tool_status: expected='ok' actual='ok' OK
[0005] t=1797451271 check:check parameter_result_present: expected=True actual=True OK
[0006] t=1797451271 check:check summary_setting_value: expected=True actual=True OK
[0007] t=1797451271 check:verdict verdict=PASS
