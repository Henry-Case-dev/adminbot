# Virtual Telegram run vtsim-20261216T200037Z-agency-send_media-ab5705

- Scenario: agency-send_media
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 4 (4 ok)

- Final virtual time: 1797451236

[0001] t=1797451236 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, отправь в чат картинку по ссылке https://media.example.test/simulated/photo.png","user_id":7001}
[0002] t=1797451236 virtual_telegram:media_sent {"chat_id":-1005778012842,"filename":"med_8d8d5a69d2234b2fc746c5cbcec5958c@-1005778012842.png","media_kind":"photo","message_id":1001,"mime":"","size":696}
[0003] t=1797451236 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Кинул, лови'
[0004] t=1797451236 check:check send_media_tool_invoked: expected=True actual=True OK
[0005] t=1797451236 check:check media_actually_sent: expected=1 actual=1 OK
[0006] t=1797451236 check:check sent_bytes_match: expected='135e2121dde8f45b626c63967c17055f1ac2d6f16be4013c3c750b77aabf6b40' actual='135e2121dde8f45b626c63967c17055f1ac2d6f16be4013c3c750b77aabf6b40' OK
[0007] t=1797451236 check:check sent_via_photo: expected='photo' actual='photo' OK
[0008] t=1797451236 check:verdict verdict=PASS
