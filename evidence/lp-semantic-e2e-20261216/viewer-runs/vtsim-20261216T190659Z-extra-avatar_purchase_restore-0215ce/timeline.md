# Virtual Telegram run vtsim-20261216T190659Z-extra-avatar_purchase_restore-0215ce

- Scenario: extra-avatar_purchase_restore
- Verdict: FAIL
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 12 (5 ok)

- Final virtual time: 1797448019

[0001] t=1797448019 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=201 text='👤 <b>Аватар</b>\nВыбери срок:\n\nСуть: смена аватарки бота, картинку приш'
[0002] t=1797448019 virtual_participant:user_message {"message_id":201,"text":"Бот, смени аватар, пожалуйста","user_id":7001}
[0003] t=1797448019 virtual_participant:user_message {"message_id":202,"photo":{"file_id":"fid-avatar-invalid"},"text":"[photo]","user_id":7001}
[0004] t=1797448019 virtual_participant:user_message {"message_id":203,"photo":{"file_id":"fid-avatar-source"},"text":"[photo]","user_id":7001}
[0005] t=1797448019 check:check avatar_purchase_restore:natural_request_opens_image_wait: expected='awaiting_image' actual='awaiting_duration' MISMATCH
[0006] t=1797448019 check:check avatar_purchase_restore:no_order_before_image: expected=0 actual=0 OK
[0007] t=1797448019 check:check avatar_purchase_restore:prompt_asks_for_image_human: expected=True actual=False MISMATCH
[0008] t=1797448019 check:check avatar_purchase_restore:avatar_profile_unchanged_before_purchase: expected='baseline-unique' actual='baseline-unique' OK
[0009] t=1797448019 check:check avatar_purchase_restore:invalid_image_no_order: expected=0 actual=0 OK
[0010] t=1797448019 check:check avatar_purchase_restore:invalid_image_no_profile_change: expected='baseline-unique' actual='baseline-unique' OK
[0011] t=1797448019 check:check avatar_purchase_restore:valid_photo_reaches_preview: expected='preview' actual='awaiting_duration' MISMATCH
[0012] t=1797448019 check:check avatar_purchase_restore:preview_shows_global_scope_warning: expected=True actual=False MISMATCH
[0013] t=1797448019 check:check avatar_purchase_restore:preview_shows_member_price_80: expected=True actual=False MISMATCH
[0014] t=1797448019 check:check avatar_purchase_restore:preview_no_order_before_confirm: expected=0 actual=0 OK
[0015] t=1797448019 check:check avatar_purchase_restore:avatar_order_created: expected=1 actual=None MISMATCH
[0016] t=1797448019 check:check avatar_purchase_restore:preview_price_matches: expected=True actual=False MISMATCH
[0017] t=1797448019 check:verdict verdict=FAIL
[0018] t=1797448019 check:verdict verdict=FAIL
