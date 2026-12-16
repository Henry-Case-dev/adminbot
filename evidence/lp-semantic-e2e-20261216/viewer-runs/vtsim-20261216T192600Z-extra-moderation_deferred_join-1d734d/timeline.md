# Virtual Telegram run vtsim-20261216T192600Z-extra-moderation_deferred_join-1d734d

- Scenario: extra-moderation_deferred_join
- Verdict: FAIL
- Seed: 17
- Commit: 864e7a2bda60e493f7b03e5531f6545375727e6b
- Checks: 7 (2 ok)

- Final virtual time: 1797449160

[0001] t=1797449160 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=201 text='Цена настроена некорректно.'
[0002] t=1797449160 virtual_participant:user_message {"message_id":201,"text":"Бот, запрети @alex_petrov писать сообщения в этот чат на 20 минут","user_id":7001}
[0003] t=1797449160 check:check moderation_deferred_join:target_present_before_request: expected='member' actual='member' OK
[0004] t=1797449160 check:check moderation_deferred_join:natural_request_builds_moderation_preview: expected=True actual=False MISMATCH
[0005] t=1797449160 check:check moderation_deferred_join:preview_targets_alex_petrov: expected=True actual=False MISMATCH
[0006] t=1797449160 check:check moderation_deferred_join:preview_term_20_minutes: expected=True actual=False MISMATCH
[0007] t=1797449160 check:check moderation_deferred_join:preview_price_75_member: expected=True actual=False MISMATCH
[0008] t=1797449160 check:check moderation_deferred_join:no_order_before_confirm: expected=0 actual=0 OK
[0009] t=1797449160 check:check moderation_deferred_join:confirm_creates_paid_moderation_order: expected=(1, 75) actual=(None, None) MISMATCH
[0010] t=1797449160 check:verdict verdict=FAIL
[0011] t=1797449160 check:verdict verdict=FAIL
