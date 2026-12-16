# Virtual Telegram run vtsim-20261216T194506Z-accept-media_fetch_send_chain-d884f9

- Scenario: accept-media_fetch_send_chain
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 2 (2 ok)

- Final virtual time: 1797450306

[0001] t=1797450306 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, скачай вот эту картинку https://media.example.test/accept/photo.png и пришли её в этот чат","user_id":7001}
[0002] t=1797450306 virtual_telegram:media_sent {"chat_id":-1005778012842,"filename":"med_67623e0e5380a39ead444ebf6c63c21e@-1005778012842.png","media_kind":"photo","message_id":1001,"mime":"","size":488}
[0003] t=1797450306 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Картинка в чате, 488 байт - лёгкая, как твои обещания встретиться посл'
[0004] t=1797450306 product_observation:assistant_turn {"bot_messages":["[photo]","Картинка в чате, 488 байт - лёгкая, как твои обещания встретиться после обеда"],"tools":["fetch_article","execute_web_search","fetch_media","send_media"],"user_id":7001}
[0005] t=1797450306 check:check media_fetch_send_chain:real_model_triggered_media_tools: expected=True actual=True OK
[0006] t=1797450306 check:check media_fetch_send_chain:actual_photo_bytes_sent_to_chat: expected=True actual=True OK
[0007] t=1797450306 check:verdict verdict=PASS
