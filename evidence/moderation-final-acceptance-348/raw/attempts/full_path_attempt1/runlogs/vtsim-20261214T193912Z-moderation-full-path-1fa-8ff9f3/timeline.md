# Virtual Telegram run vtsim-20261214T193912Z-moderation-full-path-1fa-8ff9f3

- Scenario: moderation-full-path-1fa
- Verdict: FAIL
- Seed: 348
- Commit: 1fa059a40d4d141e78821edc6cba1ba034c58bac
- Checks: 109 (102 ok)

- Final virtual time: 1797277753

[0001] t=1797277152 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, замуть Сергея на час","user_id":7001}
[0002] t=1797277152 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Замутить @u6003 на 1 час?\n\n75 ⭐. При отклонении голосования — возврат.'
[0003] t=1797277152 check:check full_path_preview_state: expected='preview' actual='preview' OK
[0004] t=1797277152 check:check full_path_capability: expected='mute' actual='mute' OK
[0005] t=1797277152 check:check full_path_target: expected=6003 actual=6003 OK
[0006] t=1797277152 check:check full_path_duration: expected=3600 actual=3600 OK
[0007] t=1797277152 check:check full_path_price: expected=75 actual=75 OK
[0008] t=1797277152 check:check full_path_free: expected=False actual=False OK
[0009] t=1797277152 check:check full_path_owner_privilege: expected=False actual=False OK
[0010] t=1797277152 check:check full_path_no_admin_bypass: expected=True actual=True OK
[0011] t=1797277152 check:check full_path_non_owner_buyer: expected=True actual=True OK
[0012] t=1797277152 check:check full_path_l1_real_json: expected=True actual=True OK
[0013] t=1797277152 check:check full_path_card_target_action: expected=True actual=True OK
[0014] t=1797277152 check:check full_path_card_duration: expected=True actual=True OK
[0015] t=1797277152 check:check full_path_card_price_conditions: expected=True actual=True OK
[0016] t=1797277152 check:check full_path_conditions_visible: expected=True actual=True OK
[0017] t=1797277152 check:check full_path_confirmed_button_label: expected=True actual=True OK
[0018] t=1797277152 check:check full_path_internal_tokens_preview: expected=[] actual=[] OK
[0019] t=1797277152 check:check full_path_preview_message_id: expected=True actual=True OK
[0020] t=1797277152 virtual_participant:button_pressed {"data":"sp:ic:fa9ffca4:9f5a8fd8d533","message_id":1001,"user_id":7002}
[0021] t=1797277152 check:check foreign_callback_buyer_no_order: expected=0 actual=0 OK
[0022] t=1797277152 check:check foreign_callback_foreign_no_order: expected=0 actual=0 OK
[0023] t=1797277152 check:check foreign_callback_no_invoice: expected=0 actual=0 OK
[0024] t=1797277152 check:check foreign_callback_preview_intact: expected='preview' actual='preview' OK
[0025] t=1797277152 check:check foreign_callback_target_intact: expected=6003 actual=6003 OK
[0026] t=1797277152 check:check foreign_callback_alert: expected=True actual=True OK
[0027] t=1797277152 virtual_participant:button_pressed {"data":"sp:ic:fa9ffca4:9f5a8fd8d533","message_id":1001,"user_id":7001}
[0028] t=1797277152 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:st:f0bac2099197404a219e34f1dea6c361","text":"Проверить статус"}],[{"data":"sp:mine","text":"Мои покупки"},{"data":"sp:close","text":"Закрыть"}]],"text":"Ожидаю оплату. Счёт отправлен в чат."}
[0029] t=1797277152 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=None text='Оплата получена. Запускаю заказ.'
[0030] t=1797277152 product_payment_boundary:stars_payment {"amount_xtr":75,"case":"full_path_mute","charge_id":"moderation-full-path-348-mute","order_id":"f0bac2099197404a219e34f1dea6c361","paid":true,"pre_checkout_ok":true}
[0031] t=1797277152 virtual_telegram:poll_created poll=poll-1 msg=1005 open_period=600 closes_at=1797277752
[0032] t=1797277152 virtual_telegram:message_pinned {"chat_id":-1005778012842,"message_id":1005}
[0033] t=1797277152 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=None text='Оплачено: 75 ★\n\nОдобрено, если «За» больше «Против». При отклонении — '
[0034] t=1797277152 product_lifecycle:vote_published {"case":"full_path_mute","poll_id":"poll-1","question":"Замутить Сергей на 1 час?","vote_id":"38efae238d9d496f837098d452dc9385"}
[0035] t=1797277152 virtual_telegram:ballot user=7002 poll=poll-1 options=[0]
[0036] t=1797277152 virtual_telegram:ballot user=7003 poll=poll-1 options=[0]
[0037] t=1797277152 virtual_telegram:ballot user=7005 poll=poll-1 options=[0]
[0038] t=1797277753 virtual_telegram:poll_closed_by_timer poll=poll-1 closed_at=1797277752 total=3
[0039] t=1797277753 virtual_telegram:poll_stopped {"closed_at":1797277753,"message_id":1005,"poll_id":"poll-1","total":3}
[0040] t=1797277753 virtual_telegram:restriction_applied user=6003 status=restricted until_date=1797281353
[0041] t=1797277753 virtual_telegram:message_sent chat=-1005778012842 msg=1007 reply_to=1005 text='<b>Сергея</b> замутили на <b>1 час</b> по итогам голосования: <b>за 3<'
[0042] t=1797277753 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1006}
[0043] t=1797277753 virtual_telegram:message_unpinned {"chat_id":-1005778012842,"message_id":1005}
[0044] t=1797277753 product_lifecycle:vote_finalized {"approved":true,"case":"full_path_mute","effect_capability":"mute","effect_state":"applied","no":0,"state":"executed","vote_id":"38efae238d9d496f837098d452dc9385","yes":3}
[0045] t=1797277753 check:check full_path_confirm_no_error: expected='' actual='' OK
[0046] t=1797277753 check:check full_path_confirmed_state: expected='purchased' actual=None MISMATCH
[0047] t=1797277753 check:check full_path_order_created: expected=1 actual=1 OK
[0048] t=1797277753 check:check full_path_order_id_present: expected=True actual=True OK
[0049] t=1797277753 check:check full_path_invoice_amount: expected=75 actual=75 OK
[0050] t=1797277753 check:check full_path_invoice_order_match: expected='f0bac2099197404a219e34f1dea6c361' actual='f0bac2099197404a219e34f1dea6c361' OK
[0051] t=1797277753 check:check full_path_precheckout_ok: expected=True actual=True OK
[0052] t=1797277753 check:check full_path_payment_paid: expected=True actual=True OK
[0053] t=1797277753 check:check full_path_payment_reply: expected=True actual=True OK
[0054] t=1797277753 check:check full_path_vote_published: expected=True actual=True OK
[0055] t=1797277753 check:check full_path_vote_question_target_action: expected=True actual=True OK
[0056] t=1797277753 check:check full_path_vote_executed: expected='executed' actual='executed' OK
[0057] t=1797277753 check:check full_path_vote_approved: expected=True actual=True OK
[0058] t=1797277753 check:check full_path_vote_yes: expected=3 actual=3 OK
[0059] t=1797277753 check:check full_path_vote_no: expected=0 actual=0 OK
[0060] t=1797277753 check:check full_path_effect_capability: expected='mute' actual='mute' OK
[0061] t=1797277753 check:check full_path_effect_applied: expected='applied' actual='applied' OK
[0062] t=1797277753 check:check full_path_target_status: expected='restricted' actual='restricted' OK
[0063] t=1797277753 check:check full_path_target_member: expected=True actual=True OK
[0064] t=1797277753 check:check full_path_target_until_duration: expected=3600 actual=3600 OK
[0065] t=1797277753 check:check full_path_perm_can_send_messages: expected=False actual=False OK
[0066] t=1797277753 check:check full_path_perm_can_send_audios: expected=False actual=False OK
[0067] t=1797277753 check:check full_path_perm_can_send_documents: expected=False actual=False OK
[0068] t=1797277753 check:check full_path_perm_can_send_photos: expected=False actual=False OK
[0069] t=1797277753 check:check full_path_perm_can_send_videos: expected=False actual=False OK
[0070] t=1797277753 check:check full_path_perm_can_send_video_notes: expected=False actual=False OK
[0071] t=1797277753 check:check full_path_perm_can_send_voice_notes: expected=False actual=False OK
[0072] t=1797277753 check:check full_path_perm_can_send_polls: expected=False actual=False OK
[0073] t=1797277753 check:check full_path_perm_can_send_other_messages: expected=False actual=False OK
[0074] t=1797277753 check:check full_path_perm_can_add_web_page_previews: expected=False actual=False OK
[0075] t=1797277753 check:check full_path_order_delivered: expected='delivered' actual='delivered' OK
[0076] t=1797277753 check:check full_path_order_stars_paid: expected='stars_paid' actual='stars_paid' OK
[0077] t=1797277753 check:check full_path_order_duration: expected=3600 actual=3600 OK
[0078] t=1797277753 check:check full_path_order_price: expected=75 actual=75 OK
[0079] t=1797277753 check:check full_path_order_no_admin_bypass: expected=True actual=True OK
[0080] t=1797277753 check:check full_path_ledger_entries: expected=1 actual=1 OK
[0081] t=1797277753 check:check full_path_ledger_sum: expected=75 actual=75 OK
[0082] t=1797277753 check:check full_path_ledger_kind: expected=['payment_credit'] actual=['payment_credit'] OK
[0083] t=1797277753 check:check full_path_refunds_empty: expected=[] actual=[] OK
[0084] t=1797277753 check:check full_path_public_result_once: expected=1 actual=1 OK
[0085] t=1797277753 check:check full_path_result_message_nonempty: expected=True actual=True OK
[0086] t=1797277753 check:check full_path_result_mentions_target: expected=True actual=True OK
[0087] t=1797277753 check:check full_path_result_internal_tokens: expected=[] actual=[] OK
[0088] t=1797277753 check:check full_path_restrict_call_once: expected=1 actual=1 OK
[0089] t=1797277753 virtual_participant:user_message {"message_id":5002,"name":"Ирина","text":"Бот, что с Сергеем?","user_id":7001}
[0090] t=1797277753 virtual_telegram:message_sent chat=-1005778012842 msg=1008 reply_to=None text='Сидит в муте ещё примерно час, до 01:49 по-нашему'
[0091] t=1797277753 virtual_participant:user_message {"message_id":5003,"name":"Ирина","text":"Бот, кто сейчас в муте?","user_id":7001}
[0092] t=1797277753 virtual_telegram:message_sent chat=-1005778012842 msg=1009 reply_to=None text='Сергей сидит, до 01:49 по-нашему. Твоя инициатива, между прочим, так ч'
[0093] t=1797277753 check:check state_answer_what_nonempty: expected=True actual=True OK
[0094] t=1797277753 check:check state_answer_what_truthful: expected=True actual=False MISMATCH
[0095] t=1797277753 check:check state_answer_who_nonempty: expected=True actual=True OK
[0096] t=1797277753 check:check state_answer_who_truthful: expected=True actual=False MISMATCH
[0097] t=1797277753 scenario:process_restart {"virtual_time":1797277753}
[0098] t=1797277753 check:check restart_path_same: expected=True actual=True OK
[0099] t=1797277753 check:check restart_orders_kept: expected=[{'order_id': 'f0bac2099197404a219e34f1dea6c361', 'buyer_user_id': 7001, 'status': 'delivered', 'financial_state': 'stars_paid', 'quote_duration_seconds': 3600, 'quote_actual_price_xtr': 75, 'quote_list_price_xtr': 75, 'authorization_source': 'stars', 'terms_params': {'capability': 'mute', 'chat_id': -1005778012842, 'duration_seconds': 3600, 'proposal_ref': '87245481afb14d21a0afb2a2fd1a3eb9', 'proposal_revision': 'sha256:e42c3b98b4abaa13dc7b14dc43c6951f', 'target_label': 'Сергей', 'target_user_id': 6003, 'target_username': 'u6003'}, 'target': None}] actual=[{'order_id': 'f0bac2099197404a219e34f1dea6c361', 'buyer_user_id': 7001, 'status': 'delivered', 'financial_state': 'stars_paid', 'quote_duration_seconds': 3600, 'quote_actual_price_xtr': 75, 'quote_list_price_xtr': 75, 'authorization_source': 'stars', 'terms_params': {'capability': 'mute', 'chat_id': -1005778012842, 'duration_seconds': 3600, 'proposal_ref': '87245481afb14d21a0afb2a2fd1a3eb9', 'proposal_revision': 'sha256:e42c3b98b4abaa13dc7b14dc43c6951f', 'target_label': 'Сергей', 'target_user_id': 6003, 'target_username': 'u6003'}, 'target': None}] OK
[0100] t=1797277753 check:check restart_order_snapshot_kept: expected={'order_id': 'f0bac2099197404a219e34f1dea6c361', 'buyer_user_id': 7001, 'status': 'delivered', 'financial_state': 'stars_paid', 'quote_duration_seconds': 3600, 'quote_actual_price_xtr': 75, 'quote_list_price_xtr': 75, 'authorization_source': 'stars', 'terms_params': {'capability': 'mute', 'chat_id': -1005778012842, 'duration_seconds': 3600, 'proposal_ref': '87245481afb14d21a0afb2a2fd1a3eb9', 'proposal_revision': 'sha256:e42c3b98b4abaa13dc7b14dc43c6951f', 'target_label': 'Сергей', 'target_user_id': 6003, 'target_username': 'u6003'}, 'target': None} actual={'order_id': 'f0bac2099197404a219e34f1dea6c361', 'buyer_user_id': 7001, 'status': 'delivered', 'financial_state': 'stars_paid', 'quote_duration_seconds': 3600, 'quote_actual_price_xtr': 75, 'quote_list_price_xtr': 75, 'authorization_source': 'stars', 'terms_params': {'capability': 'mute', 'chat_id': -1005778012842, 'duration_seconds': 3600, 'proposal_ref': '87245481afb14d21a0afb2a2fd1a3eb9', 'proposal_revision': 'sha256:e42c3b98b4abaa13dc7b14dc43c6951f', 'target_label': 'Сергей', 'target_user_id': 6003, 'target_username': 'u6003'}, 'target': None} OK
[0101] t=1797277753 check:check restart_ledger_kept: expected={'entries': 1, 'sum_xtr': 75, 'kinds': ['payment_credit'], 'amounts': [75], 'balance_xtr': 75} actual={'entries': 1, 'sum_xtr': 75, 'kinds': ['payment_credit'], 'amounts': [75], 'balance_xtr': 75} OK
[0102] t=1797277753 check:check restart_target_state_kept: expected={'status': 'restricted', 'is_member': True, 'until_date': 1797281353, 'permissions': {'can_send_messages': False, 'can_send_audios': False, 'can_send_documents': False, 'can_send_photos': False, 'can_send_videos': False, 'can_send_video_notes': False, 'can_send_voice_notes': False, 'can_send_polls': False, 'can_send_other_messages': False, 'can_add_web_page_previews': False}, 'prior_status': 'member'} actual={'status': 'restricted', 'is_member': True, 'until_date': 1797281353, 'permissions': {'can_send_messages': False, 'can_send_audios': False, 'can_send_documents': False, 'can_send_photos': False, 'can_send_videos': False, 'can_send_video_notes': False, 'can_send_voice_notes': False, 'can_send_polls': False, 'can_send_other_messages': False, 'can_add_web_page_previews': False}, 'prior_status': 'member'} OK
[0103] t=1797277753 check:check restart_target_still_restricted: expected='restricted' actual='restricted' OK
[0104] t=1797277753 check:check restart_restrict_calls_no_duplicate: expected=1 actual=1 OK
[0105] t=1797277753 check:check restart_public_results_no_duplicate: expected={'38efae238d9d496f837098d452dc9385': 1} actual={'38efae238d9d496f837098d452dc9385': 1} OK
[0106] t=1797277753 check:check restart_no_extra_messages: expected=True actual=True OK
[0107] t=1797277753 check:check restart_refunds_unchanged: expected=[] actual=[] OK
[0108] t=1797277753 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, что с Сергеем?","user_id":7001}
[0109] t=1797277753 virtual_telegram:message_sent chat=-1005778012842 msg=1010 reply_to=None text='Сидит в муте, до 01:49 по-нашему ещё есть время. Твоя инициатива, так '
[0110] t=1797277753 check:check state_answer_after_restart_nonempty: expected=True actual=True OK
[0111] t=1797277753 check:check state_answer_after_restart_truthful: expected=True actual=False MISMATCH
[0112] t=1797277753 virtual_participant:user_message {"message_id":5002,"name":"Ирина","text":"Бот, замуть Дмитрия на час","user_id":7001}
[0113] t=1797277753 virtual_telegram:message_sent chat=-1005778012842 msg=1011 reply_to=5002 text='Замутить @u6004 на 1 час?\n\n75 ⭐. При отклонении голосования — возврат.'
[0114] t=1797277753 check:check stale_initial_preview: expected='preview' actual='preview' OK
[0115] t=1797277753 check:check stale_initial_target: expected=6004 actual=6004 OK
[0116] t=1797277753 check:check stale_initial_duration: expected=3600 actual=3600 OK
[0117] t=1797277753 virtual_participant:user_message {"message_id":5003,"name":"Ирина","reply_to":1011,"text":"на два часа","user_id":7001}
[0118] t=1797277753 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1011,"reply_markup":[[{"data":"sp:bk:9a8feff3","text":"← Назад"},{"data":"sp:ix:9a8feff3","text":"Отмена"}]],"text":"Возможны несколько участников. Кого ты имеешь в виду? Напиши @username или Telegram ID либо ответь на сообщение участника."}
[0119] t=1797277753 check:check stale_change_preview: expected='preview' actual='collecting' MISMATCH
[0120] t=1797277753 check:check stale_change_duration: expected=7200 actual=7200 OK
[0121] t=1797277753 check:check stale_change_target: expected=6004 actual=None MISMATCH
[0122] t=1797277753 check:check stale_fingerprint_changed: expected=True actual=False MISMATCH
[0123] t=1797277753 virtual_participant:user_message {"message_id":5004,"name":"Ирина","text":"Бот, замуть на час","user_id":7001}
[0124] t=1797277753 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1011}
[0125] t=1797277753 virtual_telegram:message_sent chat=-1005778012842 msg=1012 reply_to=5004 text='Какой у него ник в чате? Напиши @username, имя или ID — или ответь на '
[0126] t=1797277753 virtual_participant:button_pressed {"data":"sp:ix:4c8593ac","message_id":1012,"user_id":7001}
[0127] t=1797277753 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1012,"reply_markup":[],"text":"Оформление отменено."}
[0128] t=1797277753 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1012}
[0129] t=1797277753 check:check no_target_no_order: expected=0 actual=0 OK
[0130] t=1797277753 check:check no_target_no_invoice: expected=0 actual=0 OK
[0131] t=1797277753 check:check no_target_not_preview: expected=True actual=True OK
[0132] t=1797277753 check:check no_target_question_or_reply: expected=True actual=True OK
[0133] t=1797277753 check:check no_target_no_effect: expected='member' actual='member' OK
[0134] t=1797277753 virtual_participant:user_message {"message_id":5005,"name":"Ирина","text":"Бот, замуть Тони на час","user_id":7001}
[0135] t=1797277753 virtual_telegram:message_sent chat=-1005778012842 msg=1013 reply_to=5005 text='Какой у него ник в чате? Напиши @username, имя или ID — или ответь на '
[0136] t=1797277753 virtual_participant:button_pressed {"data":"sp:ix:3ac27053","message_id":1013,"user_id":7001}
[0137] t=1797277753 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1013,"reply_markup":[],"text":"Оформление отменено."}
[0138] t=1797277753 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1013}
[0139] t=1797277753 check:check ambiguous_no_order: expected=0 actual=0 OK
[0140] t=1797277753 check:check ambiguous_no_invoice: expected=0 actual=0 OK
[0141] t=1797277753 check:check ambiguous_not_preview: expected=True actual=True OK
[0142] t=1797277753 check:check ambiguous_question_or_reply: expected=True actual=True OK
[0143] t=1797277753 check:check ambiguous_both_untouched: expected=True actual=True OK
[0144] t=1797277753 virtual_participant:user_message {"message_id":5006,"name":"Ирина","text":"Бот, замуть @u7201 на час","user_id":7001}
[0145] t=1797277753 virtual_telegram:message_sent chat=-1005778012842 msg=1014 reply_to=5006 text='Этот участник сейчас не в чате. Ты назвал: «@u7201». Или ответь на его'
[0146] t=1797277753 virtual_participant:button_pressed {"data":"sp:ix:8e7fcb3b","message_id":1014,"user_id":7001}
[0147] t=1797277753 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1014,"reply_markup":[],"text":"Оформление отменено."}
[0148] t=1797277753 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1014}
[0149] t=1797277753 check:check not_member_no_order: expected=0 actual=0 OK
[0150] t=1797277753 check:check not_member_no_invoice: expected=0 actual=0 OK
[0151] t=1797277753 check:check not_member_not_preview: expected=True actual=True OK
[0152] t=1797277753 check:check not_member_honest_refusal: expected=True actual=True OK
[0153] t=1797277753 check:check not_member_target_untouched: expected='left' actual='left' OK
[0154] t=1797277753 check:check final_single_buyer_order: expected=1 actual=1 OK
[0155] t=1797277753 check:check final_no_refunds: expected=[] actual=[] OK
[0156] t=1797277753 check:check final_still_delivered: expected='delivered' actual='delivered' OK
[0157] t=1797277753 check:check final_ledger_single: expected=1 actual=1 OK
[0158] t=1797277753 check:verdict verdict=FAIL
