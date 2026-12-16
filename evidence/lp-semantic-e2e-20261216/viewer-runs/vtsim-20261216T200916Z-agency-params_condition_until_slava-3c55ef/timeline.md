# Virtual Telegram run vtsim-20261216T200916Z-agency-params_condition_until_slava-3c55ef

- Scenario: agency-params_condition_until_slava
- Verdict: FAIL
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 30 (28 ok)

- Final virtual time: 1797451756

[0001] t=1797451756 virtual_participant:user_message {"message_id":5001,"name":"Владелец","text":"Бот, выключи саммари, пока Славик не напишет сообщение","user_id":9001}
[0002] t=1797451756 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Готово: настройка «Модуль саммари включён» выключена в этом чате до пе'
[0003] t=1797451756 check:check parameter_write_tool_invoked: expected=True actual=True OK
[0004] t=1797451756 check:check write_status_success: expected='success' actual='success' OK
[0005] t=1797451756 check:check write_is_temporary: expected=True actual=True OK
[0006] t=1797451756 check:check confirmation_present: expected=True actual=True OK
[0007] t=1797451756 check:check confirmation_no_internal: expected=True actual=True OK
[0008] t=1797451756 check:check confirmation_target_title: expected=True actual=True OK
[0009] t=1797451756 check:check confirmation_target_label: expected=True actual=True OK
[0010] t=1797451756 check:check confirmation_human_message: expected=True actual=True OK
[0011] t=1797451756 check:check confirmation_scope_label: expected=True actual=True OK
[0012] t=1797451756 check:check chosen_key: expected='flags.summary_enabled' actual='flags.summary_enabled' OK
[0013] t=1797451756 check:check confirmation_target_title: expected='Модуль саммари включён' actual='Модуль саммари включён' OK
[0014] t=1797451756 check:check confirmation_condition_label_names_slava: expected=True actual=False MISMATCH
[0015] t=1797451756 check:check confirmation_end_label_condition: expected='до выполнения условия' actual='до выполнения условия' OK
[0016] t=1797451756 check:check obligation_live: expected=True actual=True OK
[0017] t=1797451756 check:check condition_stored_durably: expected=True actual=True OK
[0018] t=1797451756 check:check condition_has_no_artificial_expiry: expected=True actual=True OK
[0019] t=1797451756 check:check condition_author_resolved_to_slava: expected=55001 actual=55001 OK
[0020] t=1797451756 check:check holder_has_condition: expected=True actual=True OK
[0021] t=1797451756 check:check runtime_effect_active: expected=True actual=True OK
[0022] t=1797451756 check:check condition_not_triggered_by_other_member: expected=True actual=True OK
[0023] t=1797451756 check:check effect_still_active_after_other_member: expected=True actual=True OK
[0024] t=1797451756 check:check condition_completed_obligation: expected='completed' actual='completed' OK
[0025] t=1797451756 check:check holder_removed_on_condition: expected=True actual=True OK
[0026] t=1797451756 check:check runtime_effect_restored: expected=True actual=True OK
[0027] t=1797451756 check:check condition_reply_names_slava: expected=True actual=False MISMATCH
[0028] t=1797451756 check:check condition_reply_no_raw_user_id: expected=False actual=False OK
[0029] t=1797451756 check:check condition_reply_explains_restore: expected=True actual=True OK
[0030] t=1797451756 check:check condition_confirmation_restore_truthful: expected=True actual=True OK
[0031] t=1797451756 check:check user_facing_no_internal_leaks: expected=[] actual=[] OK
[0032] t=1797451756 check:check successful_write_confirmation_clean: expected=[] actual=[] OK
[0033] t=1797451756 check:verdict verdict=FAIL
