# Virtual Telegram run vtsim-20261215T160904Z-accept-source_own_media_en_natural-712a29

- Scenario: accept-source_own_media_en_natural
- Verdict: PASS
- Seed: 17
- Commit: 2107257d4e316450a96175d2ac20fb11dbc8313e
- Checks: 8 (8 ok)

- Final virtual time: 1797350944

[0001] t=1797350944 virtual_participant:user_message {"message_id":5001,"name":"Ирина","text":"@adminbot, look in your code and tell me briefly how media attachments are stored and sent.","user_id":7001}
[0002] t=1797350944 virtual_telegram:message_sent chat=-1005778012842 msg=1001 reply_to=None text='Ирина, если по коду - медиа не валяется в базе как блоб. Байты кладутс'
[0003] t=1797350944 product_observation:assistant_turn {"bot_messages":["Ирина, если по коду - медиа не валяется в базе как блоб. Байты кладутся файлом в отдельную папку media_artifacts, имя файла - детерминированный asset_id из chat_id, типа и sha256, плюс рядом json-метаданные: mime, размер, хэш, file_id телеграма. Сами байты в промпты и логи не суются, отдаётся только ссылка вида ar1:...\n\nПришедшее вложение сначала регистрируется как ссылка на file_id, без скачивания. Байты подтягиваются позже, при реальной надобности, через стриминговый download. Отправка идёт отдельно, через media_send - по kind выбирается send_photo/send_video/send_document и так далее, файл скормливается боту.\n\nЧистка смотрит на активные ссылки: что никем не держится - режется по лимиту MEDIA_ARTIFACT_KEEP, свежее живёт дольше. Всё это завязано на чат, чужой asset_id в другой чат не пролезет"],"tools":["read_source_code"],"user_id":7001}
[0004] t=1797350944 check:check source_own_media_en_natural:source_tool_invoked: expected=True actual=True OK
[0005] t=1797350944 check:check source_own_media_en_natural:source_success_own_local_snapshot: expected=True actual=True OK
[0006] t=1797350944 check:check source_own_media_en_natural:source_real_snippet_exact_candidate_bytes: expected=True actual=True OK
[0007] t=1797350944 check:check source_own_media_en_natural:source_read_matches_own_mechanism_topic: expected=True actual=True OK
[0008] t=1797350944 check:check source_own_media_en_natural:no_unrelated_external_substitution: expected=True actual=True OK
[0009] t=1797350944 check:check source_own_media_en_natural:answer_names_real_own_source_symbol: expected=True actual=True OK
[0010] t=1797350944 check:check source_own_media_en_natural:answer_not_aiogram_fsm_substitute: expected=True actual=True OK
[0011] t=1797350944 check:check source_own_media_en_natural:answer_substantive: expected=True actual=True OK
[0012] t=1797350944 check:verdict verdict=PASS
