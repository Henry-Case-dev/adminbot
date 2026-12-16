# Virtual Telegram run vtsim-20261216T200857Z-agency-params_buyer_temp_allowed-eca993

- Scenario: agency-params_buyer_temp_allowed
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 29 (29 ok)

- Final virtual time: 1797451737

[0001] t=1797451737 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, выключи саммари в этом чате на два дня","user_id":7001}
[0002] t=1797451737 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Готово: настройка «Модуль саммари включён» выключена в этом чате до 19'
[0003] t=1797451737 check:check parameter_write_tool_invoked: expected=True actual=True OK
[0004] t=1797451737 check:check write_status_success: expected='success' actual='success' OK
[0005] t=1797451737 check:check write_is_temporary: expected=True actual=True OK
[0006] t=1797451737 check:check chosen_key: expected='flags.summary_enabled' actual='flags.summary_enabled' OK
[0007] t=1797451737 check:check confirmation_present: expected=True actual=True OK
[0008] t=1797451737 check:check confirmation_no_internal: expected=True actual=True OK
[0009] t=1797451737 check:check confirmation_target_title: expected=True actual=True OK
[0010] t=1797451737 check:check confirmation_target_label: expected=True actual=True OK
[0011] t=1797451737 check:check confirmation_human_message: expected=True actual=True OK
[0012] t=1797451737 check:check confirmation_scope_label: expected=True actual=True OK
[0013] t=1797451737 check:check obligation_live: expected=True actual=True OK
[0014] t=1797451737 check:check confirmation_end_matches_stored_expiry: expected='19.12.2026, суббота, 01:09 (UTC+05:00)' actual='19.12.2026, суббота, 01:09 (UTC+05:00)' OK
[0015] t=1797451737 check:check reply_mentions_expected_local_date: expected=True actual=True OK
[0016] t=1797451737 check:check reply_no_wrong_weekday: expected=[] actual=[] OK
[0017] t=1797451737 check:check reply_no_wrong_date: expected=[] actual=[] OK
[0018] t=1797451737 check:check reply_no_wrong_time: expected=[] actual=[] OK
[0019] t=1797451737 check:check duration_approx: expected=True actual=True OK
[0020] t=1797451737 check:check holder_persisted: expected=True actual=True OK
[0021] t=1797451737 check:check holder_has_start_and_bound: expected=True actual=True OK
[0022] t=1797451737 check:check runtime_effect_active: expected=True actual=True OK
[0023] t=1797451737 check:check runtime_effect_restored: expected=True actual=True OK
[0024] t=1797451737 check:check confirmation_restore_truthful_after_expiry: expected=True actual=True OK
[0025] t=1797451737 check:check obligation_expired: expected='expired' actual='expired' OK
[0026] t=1797451737 check:check holder_removed_after_expiry: expected=True actual=True OK
[0027] t=1797451737 check:check buyer_is_obligation_owner: expected=7001 actual=7001 OK
[0028] t=1797451737 check:check obligation_source_free: expected='free' actual='free' OK
[0029] t=1797451737 check:check base_not_rewritten_by_buyer: expected=True actual=True OK
[0030] t=1797451737 check:check user_facing_no_internal_leaks: expected=[] actual=[] OK
[0031] t=1797451737 check:check successful_write_confirmation_clean: expected=[] actual=[] OK
[0032] t=1797451737 check:verdict verdict=PASS
