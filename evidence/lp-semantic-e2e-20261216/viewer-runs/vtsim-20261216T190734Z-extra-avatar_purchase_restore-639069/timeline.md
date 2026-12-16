# Virtual Telegram run vtsim-20261216T190734Z-extra-avatar_purchase_restore-639069

- Scenario: extra-avatar_purchase_restore
- Verdict: FAIL
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 19 (13 ok)

- Final virtual time: 1797451655

[0001] t=1797448054 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=201 text='👤 <b>Аватар</b>\nПришлите изображение или ответьте на сообщение с карти'
[0002] t=1797448054 virtual_participant:user_message {"message_id":201,"text":"Бот, смени аватар на час, пожалуйста","user_id":7001}
[0003] t=1797448054 virtual_participant:user_message {"message_id":202,"photo":{"file_id":"fid-avatar-invalid"},"text":"[photo]","user_id":7001}
[0004] t=1797448054 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:c:e2880acd:80:52f0debeb4bc","text":"Подтвердить и оплатить"}],[{"data":"sp:bk:e2880acd","text":"← Назад"},{"data":"sp:e:e2880acd","text":"Изменить"}],[{"data":"sp:x:e2880acd","text":"Отмена"}]],"text":"👤 <b>Аватар</b>\nИзображение: выбрано\nОбласть действия: во всех чатах\nСрок: 1 час\nСтоимость: 80 ★\n\n⚠️ Изменение затронет все чаты, а не только эту беседу."}
[0005] t=1797448054 virtual_participant:user_message {"message_id":203,"photo":{"file_id":"fid-avatar-source"},"text":"[photo]","user_id":7001}
[0006] t=1797448054 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:c:e2880acd:80:52f0debeb4bc","text":"Подтвердить и оплатить"}],[{"data":"sp:bk:e2880acd","text":"← Назад"},{"data":"sp:e:e2880acd","text":"Изменить"}],[{"data":"sp:x:e2880acd","text":"Отмена"}]],"text":"👤 <b>Аватар</b>\nИзображение: выбрано\nОбласть действия: во всех чатах\nСрок: 1 час\nСтоимость: 80 ★\n\n⚠️ Изменение затронет все чаты, а не только эту беседу.\n\n⚠️ Не получилось. Звёзды не списаны."}
[0007] t=1797448054 virtual_participant:button_pressed {"data":"sp:c:e2880acd:80:52f0debeb4bc","message_id":1001,"user_id":7001}
[0008] t=1797451655 check:check avatar_purchase_restore:natural_request_opens_image_wait: expected='awaiting_image' actual='awaiting_image' OK
[0009] t=1797451655 check:check avatar_purchase_restore:no_order_before_image: expected=0 actual=0 OK
[0010] t=1797451655 check:check avatar_purchase_restore:prompt_asks_for_image_human: expected=True actual=True OK
[0011] t=1797451655 check:check avatar_purchase_restore:avatar_profile_unchanged_before_purchase: expected='baseline-unique' actual='baseline-unique' OK
[0012] t=1797451655 check:check avatar_purchase_restore:invalid_image_no_order: expected=0 actual=0 OK
[0013] t=1797451655 check:check avatar_purchase_restore:invalid_image_no_profile_change: expected='baseline-unique' actual='baseline-unique' OK
[0014] t=1797451655 check:check avatar_purchase_restore:valid_photo_reaches_preview: expected='preview' actual='preview' OK
[0015] t=1797451655 check:check avatar_purchase_restore:preview_shows_global_scope_warning: expected=True actual=True OK
[0016] t=1797451655 check:check avatar_purchase_restore:preview_shows_member_price_80: expected=True actual=True OK
[0017] t=1797451655 check:check avatar_purchase_restore:preview_no_order_before_confirm: expected=0 actual=0 OK
[0018] t=1797451655 check:check avatar_purchase_restore:avatar_order_created: expected=1 actual=1 OK
[0019] t=1797451655 check:check avatar_purchase_restore:preview_price_matches: expected=True actual=False MISMATCH
[0020] t=1797451655 check:check avatar_purchase_restore:owner_free_no_invoice: expected=0 actual=0 OK
[0021] t=1797451655 check:check avatar_purchase_restore:avatar_order_delivered: expected=<OrderStatus.DELIVERED: 'delivered'> actual=<OrderStatus.QUOTED: 'quoted'> MISMATCH
[0022] t=1797451655 check:check avatar_purchase_restore:profile_applied_source_bytes: expected='6d51886dfe7a705c56b82c34aa9987d3a8f0d0a6c6c2544c8789f3fff1f5a557' actual='ba730be62d6721c301781a97dc5dc2f2d2b99cd6b537d0c4500393d7175bf04a' MISMATCH
[0023] t=1797451655 check:check avatar_purchase_restore:profile_changed_from_baseline: expected=False actual=True MISMATCH
[0024] t=1797451655 check:check avatar_purchase_restore:avatar_session_applied: expected='applied' actual='' MISMATCH
[0025] t=1797451655 check:check avatar_purchase_restore:lifecycle_restored_baseline: expected='ba730be62d6721c301781a97dc5dc2f2d2b99cd6b537d0c4500393d7175bf04a' actual='ba730be62d6721c301781a97dc5dc2f2d2b99cd6b537d0c4500393d7175bf04a' OK
[0026] t=1797451655 check:check avatar_purchase_restore:avatar_session_restored: expected='restored' actual='' MISMATCH
[0027] t=1797451655 check:verdict verdict=FAIL
[0028] t=1797451655 check:verdict verdict=FAIL
