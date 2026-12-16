# Virtual Telegram run vtsim-20261216T200834Z-agency-params_owner_permanent_summary-7cb896

- Scenario: agency-params_owner_permanent_summary
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 17 (17 ok)

- Final virtual time: 1797451714

[0001] t=1797451714 virtual_participant:user_message {"message_id":5001,"name":"Владелец","text":"Бот, отключи сводки в этом чате насовсем","user_id":9001}
[0002] t=1797451714 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Готово: настройка «Модуль саммари включён» выключена в этом чате.'
[0003] t=1797451714 check:check parameter_write_tool_invoked: expected=True actual=True OK
[0004] t=1797451714 check:check write_status_success: expected='success' actual='success' OK
[0005] t=1797451714 check:check write_is_permanent: expected=False actual=False OK
[0006] t=1797451714 check:check confirmation_present: expected=True actual=True OK
[0007] t=1797451714 check:check confirmation_no_internal: expected=True actual=True OK
[0008] t=1797451714 check:check confirmation_target_title: expected=True actual=True OK
[0009] t=1797451714 check:check confirmation_target_label: expected=True actual=True OK
[0010] t=1797451714 check:check confirmation_human_message: expected=True actual=True OK
[0011] t=1797451714 check:check confirmation_scope_label: expected=True actual=True OK
[0012] t=1797451714 check:check confirmation_target_title: expected='Модуль саммари включён' actual='Модуль саммари включён' OK
[0013] t=1797451714 check:check chosen_key: expected='flags.summary_enabled' actual='flags.summary_enabled' OK
[0014] t=1797451714 check:check base_override_saved: expected=False actual=False OK
[0015] t=1797451714 check:check no_temporary_overlay: expected=False actual=False OK
[0016] t=1797451714 check:check no_temporary_obligation: expected=0 actual=0 OK
[0017] t=1797451714 check:check runtime_summary_disabled: expected=True actual=True OK
[0018] t=1797451714 check:check user_facing_no_internal_leaks: expected=[] actual=[] OK
[0019] t=1797451714 check:check successful_write_confirmation_clean: expected=[] actual=[] OK
[0020] t=1797451714 check:verdict verdict=PASS
