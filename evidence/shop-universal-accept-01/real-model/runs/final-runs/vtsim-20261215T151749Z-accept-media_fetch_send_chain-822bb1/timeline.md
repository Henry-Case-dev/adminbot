# Virtual Telegram run vtsim-20261215T151749Z-accept-media_fetch_send_chain-822bb1

- Scenario: accept-media_fetch_send_chain
- Verdict: PASS
- Seed: 17
- Commit: 0b3baf26d57a65aee86a90ffd90a9a95ae7a5d3f
- Checks: 2 (2 ok)

- Final virtual time: 1797347870

[0001] t=1797347870 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, скачай вот эту картинку https://media.example.test/accept/photo.png и пришли её в этот чат","user_id":7001}
[0002] t=1797347870 virtual_telegram:media_sent {"chat_id":-1005778012842,"filename":"med_67623e0e5380a39ead444ebf6c63c21e@-1005778012842.png","media_kind":"photo","message_id":1001,"mime":"","size":488}
[0003] t=1797347870 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Держи, photo.png, 488 байт веса - кот наверняка тяжелее'
[0004] t=1797347870 product_observation:assistant_turn {"bot_messages":["[photo]","Держи, photo.png, 488 байт веса - кот наверняка тяжелее"],"tools":["fetch_article","execute_web_search","fetch_media","send_media"],"user_id":7001}
[0005] t=1797347870 check:check media_fetch_send_chain:real_model_triggered_media_tools: expected=True actual=True OK
[0006] t=1797347870 check:check media_fetch_send_chain:actual_photo_bytes_sent_to_chat: expected=True actual=True OK
[0007] t=1797347870 check:verdict verdict=PASS
