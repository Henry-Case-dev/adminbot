# Virtual Telegram run vtsim-20261215T163820Z-accept-source_own_media_en_natural-aa1c00

- Scenario: accept-source_own_media_en_natural
- Verdict: PASS
- Seed: 17
- Commit: f953ffcbe008258bd639eff571acd6a76c7ac1d5
- Checks: 8 (8 ok)

- Final virtual time: 1797352700

[0001] t=1797352700 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"@adminbot, look in your code and tell me briefly how media attachments are stored and sent.","user_id":7001}
[0002] t=1797352700 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Ирина, если по коду: вложения не сваливаются в кучу, а живут в отдельн'
[0003] t=1797352700 product_observation:assistant_turn {"bot_messages":["Ирина, если по коду: вложения не сваливаются в кучу, а живут в отдельном каталоге media_artifacts под управляемым артефактным стором. У каждой штуки свой id вида med_<sha256 от чата, типа и содержимого>, рядом в сайдкаре лежит мета - имя, mime, размер, sha256, chat_id. Байты пишутся атомарно через временный файл и replace, чтобы не поймать обрезанный огрызок.\n\nХранится не только файл: для телеграмных вложений в мету кладут долгоживущий file_id и file_unique_id, но в промпты и логи их не суют. Если байты ещё не скачаны, сайдкар живёт как ссылка, а hydrate_telegram_reference потом вытягивает содержимое через стриминговый media_download и кладёт под тем же asset_id.\n\nОтправка идёт через media_send: send_media по пути и send_media_asset по байтам или пути, тип угадывается по mime, если не задан явно. А перед этим media_references резолвит, что именно слать - текущее вложение, реплай, событие или сохранённый артефакт, и при неоднозначности честно падает с ambiguous_media_reference, а не хватает случайный файл.\n\nЧистка тоже есть: prune_artifacts удаляет невостребованные хвосты, но защищает всё, на что висят активные ссылки - и файловые маркеры, и ar1-токены в живых строках БД со сверкой чата и срока"],"tools":["read_source_code"],"user_id":7001}
[0004] t=1797352700 check:check source_own_media_en_natural:source_tool_invoked: expected=True actual=True OK
[0005] t=1797352700 check:check source_own_media_en_natural:source_success_own_local_snapshot: expected=True actual=True OK
[0006] t=1797352700 check:check source_own_media_en_natural:source_real_snippet_exact_candidate_bytes: expected=True actual=True OK
[0007] t=1797352700 check:check source_own_media_en_natural:source_read_matches_own_mechanism_topic: expected=True actual=True OK
[0008] t=1797352700 check:check source_own_media_en_natural:no_unrelated_external_substitution: expected=True actual=True OK
[0009] t=1797352700 check:check source_own_media_en_natural:answer_names_real_own_source_symbol: expected=True actual=True OK
[0010] t=1797352700 check:check source_own_media_en_natural:answer_not_aiogram_fsm_substitute: expected=True actual=True OK
[0011] t=1797352700 check:check source_own_media_en_natural:answer_substantive: expected=True actual=True OK
[0012] t=1797352700 check:verdict verdict=PASS
