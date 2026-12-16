# Virtual Telegram run vtsim-20261216T200301Z-agency-behavior_modules_write-eff4ff

- Scenario: agency-behavior_modules_write
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 7 (7 ok)

- Final virtual time: 1797451381

[0001] t=1797451381 virtual_participant:user_message {"message_id":5001,"name":"Владелец","text":"Бот, отключи модуль «Сводки» в этом чате","user_id":9001}
[0002] t=1797451381 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Готово: настройка «Модуль саммари включён» выключена в этом чате.'
[0003] t=1797451381 check:check tool_invoked: expected=True actual=True OK
[0004] t=1797451381 check:check tool_status: expected='success' actual='success' OK
[0005] t=1797451381 check:check module_id: expected='summary' actual='summary' OK
[0006] t=1797451381 check:check module_state: expected='off' actual='off' OK
[0007] t=1797451381 check:check confirmation_target_title: expected='Модуль саммари включён' actual='Модуль саммари включён' OK
[0008] t=1797451381 check:check effective_summary_disabled: expected=False actual=False OK
[0009] t=1797451381 check:check chat_override_persisted: expected=False actual=False OK
[0010] t=1797451381 check:verdict verdict=PASS
