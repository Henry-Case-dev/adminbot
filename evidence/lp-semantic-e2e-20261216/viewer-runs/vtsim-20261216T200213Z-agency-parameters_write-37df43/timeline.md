# Virtual Telegram run vtsim-20261216T200213Z-agency-parameters_write-37df43

- Scenario: agency-parameters_write
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 9 (9 ok)

- Final virtual time: 1797451333

[0001] t=1797451333 virtual_participant:user_message {"message_id":5001,"name":"Владелец","text":"Бот, измени настройку flags.summary_enabled для этого чата на false","user_id":9001}
[0002] t=1797451333 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Готово: настройка «Модуль саммари включён» выключена в этом чате.'
[0003] t=1797451333 check:check tool_invoked: expected=True actual=True OK
[0004] t=1797451333 check:check tool_status: expected='success' actual='success' OK
[0005] t=1797451333 check:check tool_scope: expected='chat' actual='chat' OK
[0006] t=1797451333 check:check tool_key: expected='flags.summary_enabled' actual='flags.summary_enabled' OK
[0007] t=1797451333 check:check tool_value_requests_false: expected=True actual=True OK
[0008] t=1797451333 check:check confirmation_target_title: expected='Модуль саммари включён' actual='Модуль саммари включён' OK
[0009] t=1797451333 check:check confirmation_new_value_label: expected='выключена' actual='выключена' OK
[0010] t=1797451333 check:check chat_override_persisted: expected=False actual=False OK
[0011] t=1797451333 check:check effective_summary_disabled: expected=False actual=False OK
[0012] t=1797451333 check:verdict verdict=PASS
