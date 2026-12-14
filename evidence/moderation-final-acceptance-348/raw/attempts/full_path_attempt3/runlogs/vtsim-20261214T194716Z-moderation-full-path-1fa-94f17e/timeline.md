# Virtual Telegram run vtsim-20261214T194716Z-moderation-full-path-1fa-94f17e

- Scenario: moderation-full-path-1fa
- Verdict: FAIL
- Seed: 348
- Commit: 1fa059a40d4d141e78821edc6cba1ba034c58bac
- Checks: 105 (52 ok)

- Final virtual time: 1797277635

[0001] t=1797277635 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, замуть Сергея на час","user_id":7001}
[0002] t=1797277635 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=5001 text='Возможны несколько участников. Кого ты имеешь в виду? Напиши @username'
[0003] t=1797277635 check:check full_path_preview_state: expected='preview' actual='collecting' MISMATCH
[0004] t=1797277635 check:check full_path_capability: expected='mute' actual='mute' OK
[0005] t=1797277635 check:check full_path_target: expected=6003 actual=None MISMATCH
[0006] t=1797277635 check:check full_path_duration: expected=3600 actual=3600 OK
[0007] t=1797277635 check:check full_path_price: expected=75 actual=None MISMATCH
[0008] t=1797277635 check:check full_path_free: expected=False actual=False OK
[0009] t=1797277635 check:check full_path_owner_privilege: expected=False actual=None MISMATCH
[0010] t=1797277635 check:check full_path_no_admin_bypass: expected=True actual=True OK
[0011] t=1797277635 check:check full_path_non_owner_buyer: expected=True actual=True OK
[0012] t=1797277635 check:check full_path_l1_real_json: expected=True actual=True OK
[0013] t=1797277635 check:check full_path_card_target_action: expected=True actual=False MISMATCH
[0014] t=1797277635 check:check full_path_card_duration: expected=True actual=True OK
[0015] t=1797277635 check:check full_path_card_price_conditions: expected=True actual=False MISMATCH
[0016] t=1797277635 check:check full_path_conditions_visible: expected=True actual=False MISMATCH
[0017] t=1797277635 check:check full_path_confirmed_button_label: expected=True actual=False MISMATCH
[0018] t=1797277635 check:check full_path_internal_tokens_preview: expected=[] actual=[] OK
[0019] t=1797277635 check:check full_path_preview_message_id: expected=True actual=True OK
[0020] t=1797277635 check:check foreign_callback_buyer_no_order: expected=0 actual=0 OK
[0021] t=1797277635 check:check foreign_callback_foreign_no_order: expected=0 actual=0 OK
[0022] t=1797277635 check:check foreign_callback_no_invoice: expected=0 actual=0 OK
[0023] t=1797277635 check:check foreign_callback_preview_intact: expected='preview' actual='collecting' MISMATCH
[0024] t=1797277635 check:check foreign_callback_target_intact: expected=6003 actual=None MISMATCH
[0025] t=1797277635 check:check foreign_callback_alert: expected=True actual=False MISMATCH
[0026] t=1797277635 check:check full_path_confirm_no_error: expected='' actual='no_current_confirm_button' MISMATCH
[0027] t=1797277635 check:check full_path_confirmed_state: expected='purchased' actual=None MISMATCH
[0028] t=1797277635 check:check full_path_order_created: expected=1 actual=0 MISMATCH
[0029] t=1797277635 check:check full_path_order_id_present: expected=True actual=False MISMATCH
[0030] t=1797277635 check:check full_path_invoice_amount: expected=75 actual=0 MISMATCH
[0031] t=1797277635 check:check full_path_invoice_order_match: expected='' actual=None MISMATCH
[0032] t=1797277635 check:check full_path_precheckout_ok: expected=True actual=False MISMATCH
[0033] t=1797277635 check:check full_path_payment_paid: expected=True actual=False MISMATCH
[0034] t=1797277635 check:check full_path_payment_reply: expected=True actual=False MISMATCH
[0035] t=1797277635 check:check full_path_vote_published: expected=True actual=False MISMATCH
[0036] t=1797277635 check:check full_path_vote_question_target_action: expected=True actual=False MISMATCH
[0037] t=1797277635 check:check full_path_vote_executed: expected='executed' actual=None MISMATCH
[0038] t=1797277635 check:check full_path_vote_approved: expected=True actual=None MISMATCH
[0039] t=1797277635 check:check full_path_vote_yes: expected=3 actual=None MISMATCH
[0040] t=1797277635 check:check full_path_vote_no: expected=0 actual=None MISMATCH
[0041] t=1797277635 check:check full_path_effect_capability: expected='mute' actual=None MISMATCH
[0042] t=1797277635 check:check full_path_effect_applied: expected='applied' actual=None MISMATCH
[0043] t=1797277635 check:check full_path_target_status: expected='restricted' actual=None MISMATCH
[0044] t=1797277635 check:check full_path_target_member: expected=True actual=None MISMATCH
[0045] t=1797277635 check:check full_path_target_until_duration: expected=3600 actual=None MISMATCH
[0046] t=1797277635 check:check full_path_perm_can_send_messages: expected=False actual=False OK
[0047] t=1797277635 check:check full_path_perm_can_send_audios: expected=False actual=False OK
[0048] t=1797277635 check:check full_path_perm_can_send_documents: expected=False actual=False OK
[0049] t=1797277635 check:check full_path_perm_can_send_photos: expected=False actual=False OK
[0050] t=1797277635 check:check full_path_perm_can_send_videos: expected=False actual=False OK
[0051] t=1797277635 check:check full_path_perm_can_send_video_notes: expected=False actual=False OK
[0052] t=1797277635 check:check full_path_perm_can_send_voice_notes: expected=False actual=False OK
[0053] t=1797277635 check:check full_path_perm_can_send_polls: expected=False actual=False OK
[0054] t=1797277635 check:check full_path_perm_can_send_other_messages: expected=False actual=False OK
[0055] t=1797277635 check:check full_path_perm_can_add_web_page_previews: expected=False actual=False OK
[0056] t=1797277635 check:check full_path_order_delivered: expected='delivered' actual=None MISMATCH
[0057] t=1797277635 check:check full_path_order_stars_paid: expected='stars_paid' actual=None MISMATCH
[0058] t=1797277635 check:check full_path_order_duration: expected=3600 actual=None MISMATCH
[0059] t=1797277635 check:check full_path_order_price: expected=75 actual=None MISMATCH
[0060] t=1797277635 check:check full_path_order_no_admin_bypass: expected=True actual=True OK
[0061] t=1797277635 check:check full_path_ledger_entries: expected=1 actual=None MISMATCH
[0062] t=1797277635 check:check full_path_ledger_sum: expected=75 actual=None MISMATCH
[0063] t=1797277635 check:check full_path_ledger_kind: expected=['payment_credit'] actual=None MISMATCH
[0064] t=1797277635 check:check full_path_refunds_empty: expected=[] actual=None MISMATCH
[0065] t=1797277635 check:check full_path_public_result_once: expected=1 actual=0 MISMATCH
[0066] t=1797277635 check:check full_path_result_message_nonempty: expected=True actual=False MISMATCH
[0067] t=1797277635 check:check full_path_result_mentions_target: expected=True actual=False MISMATCH
[0068] t=1797277635 check:check full_path_result_internal_tokens: expected=[] actual=[] OK
[0069] t=1797277635 check:check full_path_restrict_call_once: expected=1 actual=0 MISMATCH
[0070] t=1797277635 virtual_participant:user_message {"message_id":5002,"name":"Ирина","text":"Бот, что с Сергеем?","user_id":7001}
[0071] t=1797277635 virtual_telegram:message_sent chat=-1005778012842 msg=1002 reply_to=None text='Какой именно Сергей? Их в чате может быть несколько, и что с ним прове'
[0072] t=1797277635 virtual_participant:user_message {"message_id":5003,"name":"Ирина","text":"Бот, кто сейчас в муте?","user_id":7001}
[0073] t=1797277635 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1001,"reply_markup":[[{"data":"sp:bk:433b2fdb","text":"← Назад"},{"data":"sp:ix:433b2fdb","text":"Отмена"}]],"text":"Какой у него ник в чате? Или ответь на его сообщение."}
[0074] t=1797277635 check:check state_answer_what_nonempty: expected=True actual=True OK
[0075] t=1797277635 check:check state_answer_what_truthful: expected=True actual=False MISMATCH
[0076] t=1797277635 check:check state_answer_who_nonempty: expected=True actual=False MISMATCH
[0077] t=1797277635 check:check state_answer_who_truthful: expected=True actual=False MISMATCH
[0078] t=1797277635 scenario:process_restart {"virtual_time":1797277635}
[0079] t=1797277635 check:check restart_path_same: expected=True actual=True OK
[0080] t=1797277635 check:check restart_orders_kept: expected=[] actual=[] OK
[0081] t=1797277635 check:check restart_order_snapshot_kept: expected={'order_id': '', 'buyer_user_id': None, 'status': '', 'financial_state': '', 'quote_duration_seconds': None, 'quote_actual_price_xtr': None, 'quote_list_price_xtr': None, 'authorization_source': '', 'terms_params': {}, 'target': None} actual={'order_id': '', 'buyer_user_id': None, 'status': '', 'financial_state': '', 'quote_duration_seconds': None, 'quote_actual_price_xtr': None, 'quote_list_price_xtr': None, 'authorization_source': '', 'terms_params': {}, 'target': None} OK
[0082] t=1797277635 check:check restart_ledger_kept: expected={'entries': 0, 'sum_xtr': 0, 'kinds': [], 'amounts': [], 'balance_xtr': 0} actual={'entries': 0, 'sum_xtr': 0, 'kinds': [], 'amounts': [], 'balance_xtr': 0} OK
[0083] t=1797277635 check:check restart_target_state_kept: expected={'status': 'member', 'is_member': True, 'until_date': 0, 'permissions': {}, 'prior_status': 'member'} actual={'status': 'member', 'is_member': True, 'until_date': 0, 'permissions': {}, 'prior_status': 'member'} OK
[0084] t=1797277635 check:check restart_target_still_restricted: expected='restricted' actual='member' MISMATCH
[0085] t=1797277635 check:check restart_restrict_calls_no_duplicate: expected=0 actual=0 OK
[0086] t=1797277635 check:check restart_public_results_no_duplicate: expected={} actual={} OK
[0087] t=1797277635 check:check restart_no_extra_messages: expected=True actual=True OK
[0088] t=1797277635 check:check restart_refunds_unchanged: expected=[] actual=[] OK
[0089] t=1797277635 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"Бот, что с Сергеем?","user_id":7001}
[0090] t=1797277635 virtual_telegram:message_sent chat=-1005778012842 msg=1003 reply_to=None text='Какой именно Сергей? Их в чате может быть несколько, и что с ним прове'
[0091] t=1797277635 check:check state_answer_after_restart_nonempty: expected=True actual=True OK
[0092] t=1797277635 check:check state_answer_after_restart_truthful: expected=True actual=False MISMATCH
[0093] t=1797277635 virtual_participant:user_message {"message_id":5002,"name":"Ирина","text":"Бот, замуть Дмитрия на час","user_id":7001}
[0094] t=1797277635 virtual_telegram:message_sent chat=-1005778012842 msg=1004 reply_to=5002 text='Возможны несколько участников. Кого ты имеешь в виду? Напиши @username'
[0095] t=1797277635 check:check stale_initial_preview: expected='preview' actual='collecting' MISMATCH
[0096] t=1797277635 check:check stale_initial_target: expected=6004 actual=None MISMATCH
[0097] t=1797277635 check:check stale_initial_duration: expected=3600 actual=3600 OK
[0098] t=1797277635 virtual_participant:user_message {"message_id":5003,"name":"Ирина","text":"Бот, замуть на час","user_id":7001}
[0099] t=1797277635 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1004,"reply_markup":[[{"data":"sp:bk:3e067d6a","text":"← Назад"},{"data":"sp:ix:3e067d6a","text":"Отмена"}]],"text":"Какой у него ник в чате? Напиши @username, имя или ID — или ответь на его сообщение."}
[0100] t=1797277635 virtual_participant:button_pressed {"data":"sp:ix:3e067d6a","message_id":1004,"user_id":7001}
[0101] t=1797277635 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1004,"reply_markup":[],"text":"Оформление отменено."}
[0102] t=1797277635 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1004}
[0103] t=1797277635 check:check no_target_no_order: expected=0 actual=0 OK
[0104] t=1797277635 check:check no_target_no_invoice: expected=0 actual=0 OK
[0105] t=1797277635 check:check no_target_not_preview: expected=True actual=True OK
[0106] t=1797277635 check:check no_target_question_or_reply: expected=True actual=True OK
[0107] t=1797277635 check:check no_target_no_effect: expected='member' actual='member' OK
[0108] t=1797277635 virtual_participant:user_message {"message_id":5004,"name":"Ирина","text":"Бот, замуть Тони на час","user_id":7001}
[0109] t=1797277635 virtual_telegram:message_sent chat=-1005778012842 msg=1005 reply_to=5004 text='Какой у него ник в чате? Напиши @username, имя или ID — или ответь на '
[0110] t=1797277635 virtual_participant:button_pressed {"data":"sp:ix:ab79c0af","message_id":1005,"user_id":7001}
[0111] t=1797277635 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1005,"reply_markup":[],"text":"Оформление отменено."}
[0112] t=1797277635 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1005}
[0113] t=1797277635 check:check ambiguous_no_order: expected=0 actual=0 OK
[0114] t=1797277635 check:check ambiguous_no_invoice: expected=0 actual=0 OK
[0115] t=1797277635 check:check ambiguous_not_preview: expected=True actual=True OK
[0116] t=1797277635 check:check ambiguous_question_or_reply: expected=True actual=True OK
[0117] t=1797277635 check:check ambiguous_both_untouched: expected=True actual=True OK
[0118] t=1797277635 virtual_participant:user_message {"message_id":5005,"name":"Ирина","text":"Бот, замуть @u7201 на час","user_id":7001}
[0119] t=1797277635 virtual_telegram:message_sent chat=-1005778012842 msg=1006 reply_to=5005 text='Этот участник сейчас не в чате. Ты назвал: «@u7201». Или ответь на его'
[0120] t=1797277635 virtual_participant:button_pressed {"data":"sp:ix:27186a61","message_id":1006,"user_id":7001}
[0121] t=1797277635 virtual_telegram:message_edited {"chat_id":-1005778012842,"message_id":1006,"reply_markup":[],"text":"Оформление отменено."}
[0122] t=1797277635 virtual_telegram:message_deleted {"chat_id":-1005778012842,"message_id":1006}
[0123] t=1797277635 check:check not_member_no_order: expected=0 actual=0 OK
[0124] t=1797277635 check:check not_member_no_invoice: expected=0 actual=0 OK
[0125] t=1797277635 check:check not_member_not_preview: expected=True actual=True OK
[0126] t=1797277635 check:check not_member_honest_refusal: expected=True actual=True OK
[0127] t=1797277635 check:check not_member_target_untouched: expected='left' actual='left' OK
[0128] t=1797277635 check:check final_single_buyer_order: expected=1 actual=0 MISMATCH
[0129] t=1797277635 check:check final_no_refunds: expected=[] actual=[] OK
[0130] t=1797277635 check:check final_still_delivered: expected='delivered' actual='' MISMATCH
[0131] t=1797277635 check:check final_ledger_single: expected=1 actual=0 MISMATCH
[0132] t=1797277635 check:verdict verdict=FAIL
