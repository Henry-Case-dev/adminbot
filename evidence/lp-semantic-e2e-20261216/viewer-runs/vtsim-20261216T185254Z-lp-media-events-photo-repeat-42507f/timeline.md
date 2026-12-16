# Virtual Telegram run vtsim-20261216T185254Z-lp-media-events-photo-repeat-42507f

- Scenario: lp-media-events-photo-repeat
- Verdict: PASS
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 6 (6 ok)

- Final virtual time: 1797447179

[0001] t=1797447174 virtual_telegram:chat_initialized {"chat_id":-1005778012842,"participants":[{"name":"Владелец","user_id":9001,"username":"owner_test"},{"name":"Покупатель","user_id":7001,"username":"buyer_test"},{"name":"Славик","user_id":7002,"username":"slav_test"},{"name":"Лёха","user_id":7003,"username":"alex_test"}]}
[0002] t=1797447174 scenario:task_photo_persisted {"asset_id":"med_407fdf7f4275d0aa75b9f989dc13c2f6","sha256":"157c70d9fc2848daf24d9e10a9c6b24b3eb5531c139e45e77c2aebe9c4365862","stored":true}
[0003] t=1797447174 virtual_participant:user_message {"attachments":[{"asset_id":"med_407fdf7f4275d0aa75b9f989dc13c2f6","kind":"photo","stored":true}],"message_id":5001,"text":"Отправляй эту фотографию в ответ на каждое сообщение Славика в течение 7 дней.","user_id":9001}
[0004] t=1797447174 product_model:model_plan_result {"attempts":1,"ok":true,"plan":{"expires_at":1798051974,"limits":{},"preview":{"end":"через 7 дней (23.12.2026)","what":"Отправка фотографии в ответ на каждое сообщение Славика","when":"на каждое его сообщение","who":"Славик"},"starts_at":null,"steps":[{"action":"deliver","media":{"asset_id":"med_407fdf7f4275d0aa75b9f989dc13c2f6"},"reply_to":{"$ref":"event.message_id"},"text":""}],"targets":{},"trigger":{"event":"message","kind":"event","user_id":7002}},"reason":"","repaired":false}
[0005] t=1797447174 product_db:directive_created {"directive_id":"md1_404dc07ab41f400cb9e08f204803576a","steps":[{"action":"deliver","media":{"asset_id":"med_407fdf7f4275d0aa75b9f989dc13c2f6"},"reply_to":{"$ref":"event.message_id"},"text":""}],"trigger":{"event":"message","kind":"event","user_id":7002}}
[0006] t=1797447174 virtual_participant:user_message {"message_id":6001,"text":"Привет! Что нового?","user_id":7002}
[0007] t=1797447174 virtual_participant:user_message {"message_id":6002,"text":"А я Лёха.","user_id":7003}
[0008] t=1797447174 product_db:directive_event_rows {"rows":[{"chat_id":-1005778012842,"content_json":"{\"has_media\":false,\"kind\":\"message\",\"reply_to_bot\":false,\"text\":\"Привет! Что нового?\"}","event_key":"msg:-1005778012842:6001:message","message_id":6001,"user_id":7002}]}
[0009] t=1797447174 scenario:process_restart {"virtual_time":1797447174}
[0010] t=1797447174 scenario:process_restart {}
[0011] t=1797447179 virtual_telegram:media_sent {"chat_id":-1005778012842,"filename":"med_407fdf7f4275d0aa75b9f989dc13c2f6@-1005778012842.png","media_kind":"photo","message_id":1001,"mime":"","size":25872}
[0012] t=1797447179 product_db:directive_final {"media_sent":[{"kind":"photo","reply_to_message_id":6001,"sha256":"157c70d9fc2848daf24d9e10a9c6b24b3eb5531c139e45e77c2aebe9c4365862"}],"run_count":1,"state":"active"}
[0013] t=1797447179 check:check natural_request_compiled_by_real_model: expected=True actual=True OK
[0014] t=1797447179 check:check plan_materialized_as_durable_directive: expected=True actual=True OK
[0015] t=1797447179 check:check event_from_target_participant_scheduled_once: expected=1 actual=1 OK
[0016] t=1797447179 check:check duplicate_update_after_restart_deduped: expected=1 actual=1 OK
[0017] t=1797447179 check:check actual_photo_bytes_sent_in_reply_to_event_after_restart: expected=True actual=True OK
[0018] t=1797447179 check:check no_duplicate_effect_after_second_run_and_replay: expected=1 actual=1 OK
[0019] t=1797447179 check:verdict verdict=PASS
