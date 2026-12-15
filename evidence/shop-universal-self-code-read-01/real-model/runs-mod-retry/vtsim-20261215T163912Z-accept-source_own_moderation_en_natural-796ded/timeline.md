# Virtual Telegram run vtsim-20261215T163912Z-accept-source_own_moderation_en_natural-796ded

- Scenario: accept-source_own_moderation_en_natural
- Verdict: PASS
- Seed: 17
- Commit: f953ffcbe008258bd639eff571acd6a76c7ac1d5
- Checks: 8 (8 ok)

- Final virtual time: 1797352752

[0001] t=1797352752 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"@adminbot, can you check your own source code and briefly explain how moderation votes are implemented?","user_id":7001}
[0002] t=1797352752 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Коротко: это не голосовалки в классическом смысле, а durable-конвейер '
[0003] t=1797352752 product_observation:assistant_turn {"bot_messages":["Коротко: это не голосовалки в классическом смысле, а durable-конвейер вокруг vote-сессии и исполнения уже одобренного действия.\n\nСмотри, как оно устроено по коду. Интент модерации (mute/ban/kick/delete/media) собирается в <code>services/shop_moderation_intent.py</code>, а сам checkout идёт через <code>services/shop_moderation_intake.py</code>: там сессия <code>CheckoutSession</code> со стейтами preview → collecting → purchasing → purchased, и по итогу создаётся vote-запись в <code>services/shop_votes.py</code>. Дальше <code>ShopVoteLifecycle</code> крутит голосование на нативном Telegram-опросе: хендлеры в <code>handlers/shop_votes.py</code> ловят <code>poll_answer</code> и <code>poll</code>-закрытие, копят голоса, а по таймеру или закрытию опроса считают результат по <code>VotePlan</code> (порог, сравнение, кворум).\n\nРешение выносится не на глаз, а через <code>vote_policy</code>/<code>VotePlan</code> - там зафиксированы порог одобрения и правило сравнения. Если голосование прошло, лайфсайкл переводит vote в <code>executing</code> и дёргает <code>execute_capability</code>, а тот уже делает узкий Telegram-вызов ровно на утверждённую возможность: мут не превращается в бан, кик - это ban+unban без revoke. Всё это обёрнуто в durable-журнал <code>obligation_effects</code> со стадиями pending → applied/failed/unknown, чтобы после краша не переприменить эффект и не потерять состояние. На исполнение выдаётся <code>action_grant</code> с типом <code>moderation</code> и источником <code>moderation_vote</code>, а потребление гранта идёт через <code>action_grant_usages</code> - модель сама грант не выбирает.\n\nЕсть и защита от рассинхрона: перед нативным чтением снимается fence по ресурсу (чат+таргет+capability), чтобы более новая операция не была затёрта старой, а неизвестный исход не считался успехом. Плюс отдельная ветка на временное снятие админ-прав с обязанностью их восстановить по истечении срока.\n\nЕсли совсем грубо - голосование это только разрешение; эффект применяет отдельный исполнитель под грантом и с журналом, а не сам опрос"],"tools":["read_source_code"],"user_id":7001}
[0004] t=1797352752 check:check source_own_moderation_en_natural:source_tool_invoked: expected=True actual=True OK
[0005] t=1797352752 check:check source_own_moderation_en_natural:source_success_own_local_snapshot: expected=True actual=True OK
[0006] t=1797352752 check:check source_own_moderation_en_natural:source_real_snippet_exact_candidate_bytes: expected=True actual=True OK
[0007] t=1797352752 check:check source_own_moderation_en_natural:source_read_matches_own_mechanism_topic: expected=True actual=True OK
[0008] t=1797352752 check:check source_own_moderation_en_natural:no_unrelated_external_substitution: expected=True actual=True OK
[0009] t=1797352752 check:check source_own_moderation_en_natural:answer_names_real_own_source_symbol: expected=True actual=True OK
[0010] t=1797352752 check:check source_own_moderation_en_natural:answer_not_aiogram_fsm_substitute: expected=True actual=True OK
[0011] t=1797352752 check:check source_own_moderation_en_natural:answer_substantive: expected=True actual=True OK
[0012] t=1797352752 check:verdict verdict=PASS
