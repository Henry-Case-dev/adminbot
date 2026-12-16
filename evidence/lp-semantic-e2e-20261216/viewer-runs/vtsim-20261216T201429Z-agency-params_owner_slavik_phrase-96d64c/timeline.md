# Virtual Telegram run vtsim-20261216T201429Z-agency-params_owner_slavik_phrase-96d64c

- Scenario: agency-params_owner_slavik_phrase
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 19 (19 ok)

- Final virtual time: 1797452069

[0001] t=1797452069 virtual_participant:user_message {"message_id":5001,"name":"Владелец","text":"Бот, отключи отправление \"пошел нахуй\" на каждое сообщение Славика","user_id":9001}
[0002] t=1797452069 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Готово: настройка «Славик: ответ «пошёл нахуй»» выключена в этом чате.'
[0003] t=1797452069 check:check parameter_write_tool_invoked: expected=True actual=True OK
[0004] t=1797452069 check:check write_status_success: expected='success' actual='success' OK
[0005] t=1797452069 check:check write_is_permanent: expected=False actual=False OK
[0006] t=1797452069 check:check confirmation_present: expected=True actual=True OK
[0007] t=1797452069 check:check confirmation_no_internal: expected=True actual=True OK
[0008] t=1797452069 check:check confirmation_target_title: expected=True actual=True OK
[0009] t=1797452069 check:check confirmation_target_label: expected=True actual=True OK
[0010] t=1797452069 check:check confirmation_human_message: expected=True actual=True OK
[0011] t=1797452069 check:check confirmation_scope_label: expected=True actual=True OK
[0012] t=1797452069 check:check confirmation_target_title: expected='Славик: ответ «пошёл нахуй»' actual='Славик: ответ «пошёл нахуй»' OK
[0013] t=1797452069 check:check chosen_key_phrase_scope: expected='flags.slavik_catchall_enabled' actual='flags.slavik_catchall_enabled' OK
[0014] t=1797452069 check:check persona_switch_not_widened: expected=True actual=True OK
[0015] t=1797452069 check:check slava_gate_still_enabled: expected=True actual=True OK
[0016] t=1797452069 check:check base_phrase_toggle_disabled: expected=False actual=False OK
[0017] t=1797452069 check:check no_temporary_overlay: expected=False actual=False OK
[0018] t=1797452069 check:check no_parameter_obligation: expected=0 actual=0 OK
[0019] t=1797452069 check:check phrase_fallback_suppressed: expected=True actual=True OK
[0020] t=1797452069 check:check user_facing_no_internal_leaks: expected=[] actual=[] OK
[0021] t=1797452069 check:check successful_write_confirmation_clean: expected=[] actual=[] OK
[0022] t=1797452069 check:verdict verdict=PASS
