# Virtual Telegram run vtsim-20261221T121737Z-p0-fc-A5-c28b48

- Scenario: p0-fc-A5
- Verdict: PASS
- Seed: 2026
- Commit: b31f2d5f94f9969fef71a0bff965d25d0d92b481
- Checks: 3 (3 ok)

- Final virtual time: 1797855457

[0001] t=1797855457 virtual_participant:user_message {"message_id":5000,"name":"Пользователь","reply_to_message_id":null,"text":"фактчек Плутон исключили из Солнечной системы в 2006 году. С тех пор он вообще не планета","user_id":7001}
[0002] t=1797855457 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5000 text='• Плутон исключили из Солнечной системы в 2006 году. — данных недостат'
[0003] t=1797855457 product:handler_finished {"duration_ms":466005,"message_id":5000,"new_bot_calls":94}
[0004] t=1797855457 check:check delivered_text_present: expected=True actual=True OK
[0005] t=1797855457 check:check factcheck_run_recorded: expected=True actual=True OK
[0006] t=1797855457 check:check provider_attempt_observed: expected=True actual=True OK
[0007] t=1797855457 check:verdict verdict=PASS
