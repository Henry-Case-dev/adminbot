# Virtual Telegram run vtsim-20261221T110548Z-p0-fc-A2-d07db4

- Scenario: p0-fc-A2
- Verdict: PASS
- Seed: 2026
- Commit: 8ebabaddd5788aa0d448733548212aaccbdf7c54
- Checks: 3 (3 ok)

- Final virtual time: 1797851148

[0001] t=1797851148 virtual_participant:history_message {"message_id":1201,"name":"Автор поста","persisted":true,"text":"Первым на Луну ступил Юрий Гагарин в 1969 году","user_id":7101}
[0002] t=1797851148 virtual_participant:user_message {"message_id":5000,"name":"Пользователь","reply_to_message_id":1201,"text":"фактчек Докажи, что автор прав","user_id":7001}
[0003] t=1797851148 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=1201 text='<b>Не подтверждается</b>\n\n• Первым на Луну ступил Юрий Гагарин в 1969 '
[0004] t=1797851148 product:handler_finished {"duration_ms":87309,"message_id":5000,"new_bot_calls":19}
[0005] t=1797851148 check:check delivered_text_present: expected=True actual=True OK
[0006] t=1797851148 check:check factcheck_run_recorded: expected=True actual=True OK
[0007] t=1797851148 check:check provider_attempt_observed: expected=True actual=True OK
[0008] t=1797851148 check:verdict verdict=PASS
