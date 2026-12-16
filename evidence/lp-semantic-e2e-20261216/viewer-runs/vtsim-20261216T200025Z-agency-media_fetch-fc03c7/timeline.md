# Virtual Telegram run vtsim-20261216T200025Z-agency-media_fetch-fc03c7

- Scenario: agency-media_fetch
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 5 (5 ok)

- Final virtual time: 1797451225

[0001] t=1797451225 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, скачай картинку https://media.example.test/simulated/photo.png и сохрани её, пока не отправляй","user_id":7001}
[0002] t=1797451225 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Скачал, лежит сохранённая, отправлять не буду - 696 байт, png'
[0003] t=1797451225 check:check tool_invoked: expected=True actual=True OK
[0004] t=1797451225 check:check tool_status: expected='ok' actual='ok' OK
[0005] t=1797451225 check:check artifact_persisted: expected=True actual=True OK
[0006] t=1797451225 check:check artifact_bytes_match: expected='135e2121dde8f45b626c63967c17055f1ac2d6f16be4013c3c750b77aabf6b40' actual='135e2121dde8f45b626c63967c17055f1ac2d6f16be4013c3c750b77aabf6b40' OK
[0007] t=1797451225 check:check media_not_sent: expected=0 actual=0 OK
[0008] t=1797451225 check:verdict verdict=PASS
