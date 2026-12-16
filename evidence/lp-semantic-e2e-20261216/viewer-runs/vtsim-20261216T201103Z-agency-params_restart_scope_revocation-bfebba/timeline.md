# Virtual Telegram run vtsim-20261216T201103Z-agency-params_restart_scope_revocation-bfebba

- Scenario: agency-params_restart_scope_revocation
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 19 (19 ok)

- Final virtual time: 1797451863

[0001] t=1797451863 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, отключи саммари в этом чате на два дня","user_id":7001}
[0002] t=1797451863 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Готово: настройка «Модуль саммари включён» выключена в этом чате до 19'
[0003] t=1797451863 check:check write_status_success: expected='success' actual='success' OK
[0004] t=1797451863 check:check write_is_temporary: expected=True actual=True OK
[0005] t=1797451863 check:check confirmation_present: expected=True actual=True OK
[0006] t=1797451863 check:check confirmation_no_internal: expected=True actual=True OK
[0007] t=1797451863 check:check confirmation_target_title: expected=True actual=True OK
[0008] t=1797451863 check:check confirmation_target_label: expected=True actual=True OK
[0009] t=1797451863 check:check confirmation_human_message: expected=True actual=True OK
[0010] t=1797451863 check:check confirmation_scope_label: expected=True actual=True OK
[0011] t=1797451863 check:check obligation_live_before_restart: expected=True actual=True OK
[0012] t=1797451863 check:check effect_active_before_restart: expected=True actual=True OK
[0013] t=1797451863 check:check obligation_survives_restart: expected=True actual=True OK
[0014] t=1797451863 check:check effect_survives_restart: expected=True actual=True OK
[0015] t=1797451863 check:check holder_survives_restart: expected=True actual=True OK
[0016] t=1797451863 check:check revoked_scope_stops_obligation: expected=True actual=True OK
[0017] t=1797451863 check:check holder_removed_after_revocation: expected=True actual=True OK
[0018] t=1797451863 check:check effect_restored_after_revocation: expected=True actual=True OK
[0019] t=1797451863 check:check revocation_confirmation_restore_truthful: expected=True actual=True OK
[0020] t=1797451863 check:check user_facing_no_internal_leaks: expected=[] actual=[] OK
[0021] t=1797451863 check:check successful_write_confirmation_clean: expected=[] actual=[] OK
[0022] t=1797451863 check:verdict verdict=PASS
