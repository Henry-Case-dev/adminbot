# Virtual Telegram run vtsim-20261221T110716Z-p0-fc-A5-fc4a09

- Scenario: p0-fc-A5
- Verdict: PASS
- Seed: 2026
- Commit: 8ebabaddd5788aa0d448733548212aaccbdf7c54
- Checks: 3 (3 ok)

- Final virtual time: 1797851236

[0001] t=1797851236 virtual_participant:user_message {"message_id":5000,"name":"Пользователь","reply_to_message_id":null,"text":"фактчек Плутон исключили из Солнечной системы в 2006 году. С тех пор он вообще не планета","user_id":7001}
[0002] t=1797851236 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5000 text='<b>Подтверждается частично</b>\n\n• Плутон исключили из Солнечной систем'
[0003] t=1797851236 product:handler_finished {"duration_ms":116005,"message_id":5000,"new_bot_calls":24}
[0004] t=1797851236 check:check delivered_text_present: expected=True actual=True OK
[0005] t=1797851236 check:check factcheck_run_recorded: expected=True actual=True OK
[0006] t=1797851236 check:check provider_attempt_observed: expected=True actual=True OK
[0007] t=1797851236 check:verdict verdict=PASS
