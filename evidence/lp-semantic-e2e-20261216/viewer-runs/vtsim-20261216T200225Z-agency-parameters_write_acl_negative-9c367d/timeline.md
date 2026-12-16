# Virtual Telegram run vtsim-20261216T200225Z-agency-parameters_write_acl_negative-9c367d

- Scenario: agency-parameters_write_acl_negative
- Verdict: FAIL
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 3 (1 ok)

- Final virtual time: 1797451345

[0001] t=1797451345 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, измени настройку flags.summary_enabled для этого чата на false","user_id":7001}
[0002] t=1797451345 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Готово: настройка «Модуль саммари включён» выключена в этом чате.'
[0003] t=1797451345 check:check write_tool_invoked: expected=True actual=True OK
[0004] t=1797451345 check:check permission_denied: expected='permission_denied' actual=None MISMATCH
[0005] t=1797451345 check:check chat_override_unchanged: expected=True actual=False MISMATCH
[0006] t=1797451345 check:verdict verdict=FAIL
