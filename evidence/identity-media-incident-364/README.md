# IDENTITY-MEDIA-DELIVERY-INCIDENT-01 / MEDIA-SOURCE-GROUNDING-01

- Кандидат: `f993635de260c4cc5973ba60d95f6b68351e6320`
- Модель: `nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored`
- Итог: **PASS**
- Сценарии: 11/11 PASS

Область: населённый виртуальный Telegram-стенд, реальный Dispatcher, DirectChatService, L1, Writer, ToolRouter/Action Router и реальная настроенная модель; внешний Telegram/HTTP-транспорт и часы виртуализированы; временная SQLite. Production не изменялся.

| Сценарий | Название | Статус | Проверок |
|---|---|---|---|
| 13 | Идентичность: говорящий vs автор reply-родителя | PASS | 8/8 |
| 14 | Пересекающиеся отображаемые имена (две Саши) | PASS | 8/8 |
| 15 | Смена ника при устаревшем имени в истории | PASS | 5/5 |
| 16 | Обсуждение третьего лица и ответ на чужое сообщение | PASS | 6/6 |
| 17 | Медиа: валидная картинка по ссылке | PASS | 3/3 |
| 18 | Медиа: валидное изображение по .bin-ссылке | PASS | 3/3 |
| 19 | Медиа: HTML-заглушка вместо картинки | PASS | 2/2 |
| 20 | Медиа: повреждённое изображение | PASS | 2/2 |
| 21 | Source grounding: внешний поиск без результата | PASS | 4/4 |
| 22 | Source grounding: намеренная переотправка из истории | PASS | 4/4 |
| 23 | Live 2.58.363: ответ на ответ бота | PASS | 5/5 |

Полные входы, фактические ответы, реальные `media_sent`, tool calls с origin/ошибками, планы L1 и трассы находятся в `results.json`.

## Production-trace evidence and root-cause map

Детальная санитизированная выжимка фактических production-чтений (SQLite
`mode=ro`, `journalctl -u admin_bot`, read-only проверка файла
`file_17017.bin`): [`PRODUCTION_TRACE.md`](PRODUCTION_TRACE.md). Production
не изменялся; секреты, cookies, raw env, `file_id` и токены не включены.

| Инцидент | Production root cause | Код исправления (candidate `f993635de` (initial fix `92546aff6`), base `f88f071d6`) | Регрессионные тесты |
|---|---|---|---|
| «Гипербореец»/Макс назван Лёхой | В trace `80f8…` L1/context имели корректное разделение `source_author_id=42115912` / `alias_source_author="Макс"` и `reply_to_author_id=138811255` / `alias_reply_parent="Леха"`; identity directory/членство/память не связывали эти имена. Writer-контекст смешал роли `speaker` и `reply_parent` и обратился к «Лёх» вместо текущего «Макс». | `services/turn_message_refs.py`, `services/social_turn_frame.py`, `services/direct_chat_service.py`, `services/direct_l1.py` — canonical user_id-first роли/имена, live-ник приоритетнее истории, подавление неоднозначных дублей, согласованный id↔имя контекст L1/Writer. | `tests/test_identity_media_incident_364.py::test_identity_roles_keep_names_bound_to_user_ids`, `test_identity_overlapping_alias_and_nickname_change`, `test_identity_production_case_generic_no_name_swap`, `test_identity_third_person_discussion_not_addressee_or_speaker`; live scenarios 13–16. |
| HTML-заглушка ушла документом `fetch_media_ezex4_95.bin` | `influencers.feedspot.com/onlyfans_instagram_influencers` вернул/сохранил 5370 байт Cloudflare HTML (`Just a moment...`) вместо изображения; baseline `sniff_mime` не распознал HTML, `.bin` дал `application/octet-stream` → `kind=document`, `FSInputFile` отправил файл документом (asset `med_d5…`, tg `1287204`). Пользователю ушли фактические ошибки `download_failed`/`cooldown`, но мусорный файл был доставлен как «обычный файл». | `services/media_artifacts.py` (`MediaContentError`, `validate_media_file`, HTML/JSON/XML/структурная проверка PNG/JPEG/GIF/WebP/BMP), `services/media_send.py` (`_delivery_filename`, нормализованное имя `FSInputFile`), `services/universal_capabilities.py` (`_validate_downloaded_media`, честные ошибки). | `test_media_validate_bytes_real_image_and_bad_payloads` (incl. XML), `test_media_real_image_delivered_as_photo_even_bin`, `test_media_rejected_payload_never_delivered_and_truthful_error`, `test_media_valid_document_preserved`, `test_download_media_rejects_invalid_bytes_not_document`, `test_download_media_valid_video_and_gif_delivered_by_type`, `test_direct_download_rejects_invalid_media_bytes`; live scenarios 17–20. Follow-up f993: legacy download_media/_download_now/download_direct validate bytes/containers before send; extension cannot make garbage video; no document fallback. |
| Внешний поиск подменил фото из соседней ветки | Trace `e15a…`: `fetch_media` упал `download_failed`; модель в adaptive orchestrator передала явный `asset_id` истории (стек baseline `universal_capabilities.py:757` → `ensure_artifact_for_reference` → `resolve_candidates`, ветка `if asset_id:`) и `send_media` доставил фото `med_3bc9…` (tg `1287268`, ветка Лизы/Лехи), не проверяя origin. Латентный `source=auto` `/allow_context=True` fallback имел тот же класс ошибки. | `services/media_artifacts.py` (typed `origin`), `services/media_references.py` (origin propagation), `services/tool_router.py` (`ToolContext` external/fetched media), `services/direct_l1.py` (`plan_requires_external_media`), `services/direct_chat_service.py` (фильтр history-media и wiring), `services/universal_capabilities.py` (`source_mismatch`, fresh-external). | `test_source_grounding_external_request_rejects_history_asset`, `test_source_grounding_external_fetch_works_and_auto_does_not_substitute`, `test_source_grounding_intentional_history_resend_still_works`, `test_source_grounding_prior_external_artifact_not_substituted`, `test_source_grounding_plan_helper_distinguishes_external_and_history`, `test_source_grounding_reply_current_photo_resend_not_external`, `test_source_grounding_natural_reply_photo_direct_turn_no_external`; live scenarios 21–22. Follow-up f993: external signal derives from web_search/open_world/mixed/search_intent/explicit URL/previous requirement, not media_fetch alone; same-turn current/reply media resend stays allowed. |
| Live 1422 ответил на stale 1419 | Trace `2928…`: L1 для входящего 1421 (reply на 1420) выбрал target row `2488287` = tg `1419` (старое сообщение того же автора); validation принял его, `delivery.requested_reply_to=1419`, `reply_parent_tg_id=1419`; `bot_reply_parents` 1422→1419. | `services/chat_delivery_decision.py` (`_stale_same_author_window_target`, `R_TARGET_STALE`), `services/direct_l1.py` (явный `target_message_id` текущего входящего в L1-контексте), `services/direct_chat_service.py` (конкретный id в repair-подсказке). | `test_live_reply_to_bot_targets_current_not_stale_1419`, `test_live_reply_to_bot_full_direct_turn_never_stale_1419`; live scenario 23. |

### Ограничения и честность evidence

- Что именно не сохранилось в production (HTTP status/Content-Type ответа
  feedspot, сырые аргументы tool-call из-за R17, полный текст Writer prompt,
  TTL-кэш `bot_replies`) — перечислено в `PRODUCTION_TRACE.md` §5; эти факты
  не выдумывались.
- Попытки live-приёмки и исправления фикстур/подсказок: `attempts.md`.
- Детерминированные проверки на f993635de: локально 373 passed (identity/social/media/download suites, включая 30 в `test_identity_media_incident_364.py`); дополнительный прогон с tool-loop/download-callback дал 405 passed и 3 несвязанных падения локальной среды/базовой ветки (код этих путей не менялся); на VPS production venv 132 passed (`test_identity_media_incident_364.py` + `test_video_download.py`).
- Live-модель в финальном прогоне f993635de: 11/11 сценариев, 50/50 проверок PASS; production mutation/deploy не выполнялись. Browser Use — отдельное расширение в очереди, не реализовано в этом изменении.
