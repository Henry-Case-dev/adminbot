# F8 — Карта экранов `screen-map-round1025.md` (ADR-1025-21 D3)

> Сгенерировано `tools/gen_param_registry_round1025.py` (read-only). Провенанс — `param-registry-round1025.meta.md`.
> Инвариант «ни один параметр не остался без нового места»: `set(param_key) ⊇ REGISTRY(783)`, «без места» = 0. Неизвестные ключи (нет в каталоге) → секция `registry-only` реестра.
> `ui_visibility ∈ {visible,hidden,api-only}`; **api-only ≠ сохранено** (REQ-F8-08). Секреты без открытого значения (R17).

| old_screen | param_key | new_screen | read_api | write_api | ui_visibility | secret | hidden | status |
|---|---|---|---|---|---|---|---|---|
| .env (infra) | api_token | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | true | false | new |
| .env (infra) | betterstack_host | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| Генерация изображений | billing.image_pack_price_xtr | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Генерация изображений | billing.image_paid_pack_size | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Генерация изображений | billing.image_resume_pending_request | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Генерация изображений | billing.image_stars_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| .env (infra) | checkup_log_unit | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| .env (infra) | checkup_log_window_lines | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| .env (infra) | cobalt_api_url | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| .env (infra) | cobalt_http_proxy | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | true | false | new |
| Справка (legacy info-content) | content.info_how_it_works | Справка | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Справка (legacy info-content) | content.intelligence_guide | Справка | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Справка (legacy info-content) | content.media_public_base_url | Справка | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Справка (legacy info-content) | content.media_share_dir | Справка | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Справка (legacy info-content) | content.no_key_reply | Справка | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| .env (infra) | db_path | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| .env (infra) | download_dir | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| .env (infra) | embedding_fallback_max_retries | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| .env (infra) | embedding_fallback_timeout_seconds | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| PERMsoc | flags.alan_replies_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.belief_decay_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.bot_self_awareness_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Бюджеты | flags.budgets_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| PERMsoc | flags.character_layers_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| PERMsoc | flags.character_speech_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Прямые ответы | flags.chat_autonomous_reply_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Прямые ответы | flags.chat_context_budgets_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | flags.chat_decision_ignore_trivial_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Прямые ответы | flags.chat_decision_image_reactions_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Прямые ответы | flags.chat_decision_reactions_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Прямые ответы | flags.chat_importance_keep_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | flags.chat_mood_enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | OK |
| Память | flags.chat_rag_rerank_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | flags.chat_running_summary_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | flags.chat_silence_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | flags.chat_silent_ack_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Прямые ответы | flags.chat_style_anchors_enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | OK |
| Диагностика | flags.checkup_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Диагностика | flags.checkup_memory_metrics_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | flags.common_media_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | flags.common_work_media_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Диагностика | flags.db_wal_checkpoint_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | flags.dead_page_post_on_join | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.deep_sleep_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.dig_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.dig_pre_gate_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | flags.direct_chat_botword_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | flags.direct_l1_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Прямые ответы | flags.direct_l1_fallback_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Скачивание медиа | flags.download_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.embed_cache_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Транскрипт голосовых и видео | flags.enable_voice_transcription | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.episodes_backfill_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | flags.episodes_compiler_facade_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | flags.episodes_continuation_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | flags.episodes_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Фактчек | flags.factcheck_critique_section_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Фактчек | flags.factcheck_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Фактчек | flags.factcheck_pipeline_v2 | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Фактчек | flags.factcheck_suitability_gate | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Фактчек | flags.factcheck_wide_context | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | flags.graph_dedup_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.graph_episode_merge_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.graph_fact_touch_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.graph_mmr_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.graph_rag_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.graph_review_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.graph_time_decay_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.graph_user_quota_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Генерация изображений | flags.image_generation_module_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | flags.initiative_diagnostics_publish_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | flags.initiative_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | flags.initiative_observer_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | flags.intent_decision_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | flags.intent_heartbeat_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Участники и отношения | flags.irony_filter_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | flags.kostik_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | flags.legacy_traits_migration_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Диагностика | flags.llm_cb_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Лор чата | flags.lore_auto_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | flags.lore_compiler_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Лор чата | flags.lore_inject_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Лор чата | flags.lore_worker_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.memory_backup_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.memory_commands_user_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.memory_communities_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | flags.memory_search_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| PERMsoc | flags.mimic_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | flags.mimic_forwards_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | flags.olya_always_send | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | flags.olya_caption_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | flags.olya_caption_mention_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | flags.olya_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | flags.olya_repost_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | flags.permsoc_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.persona_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | flags.postprocess_form_guard_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Участники и отношения | flags.relations_tone_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Поиск | flags.search_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Поиск | flags.search_rerank_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Диагностика | flags.self_diag_repo_origin | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| PERMsoc | flags.self_model_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | flags.send_recheck_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| PERMsoc | flags.slavik_catchall_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| PERMsoc | flags.slavik_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Поиск | flags.social_source_dvach_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Поиск | flags.social_sources_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | flags.stories_manage_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | flags.stories_vitrina_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| PERMsoc | flags.style_scope_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Саммаризация | flags.summary_admin_only | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Саммаризация | flags.summary_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Саммаризация | flags.summary_hybrid_l1_repair_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Саммаризация | flags.summary_hybrid_l1_retry_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Саммаризация | flags.summary_hybrid_l2_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Саммаризация | flags.summary_legacy_fallback_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Саммаризация | flags.summary_streaming_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Диагностика | flags.throttle_persistent_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | flags.trait_rules_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Прямые ответы | flags.typing_indicator_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | flags.vec_int8_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Выжимка видео | flags.video_summary_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Распознавание изображений | flags.vision_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | flags.vision_media_animated_stickers | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | flags.vision_media_gif_animations | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | flags.vision_media_photo_docs | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | flags.vision_media_static_stickers | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | flags.vision_media_video_previews | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Веб-страницы | flags.webpage_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Скачивание медиа | flags.ytdlp_for_youtube | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| .env (infra) | info_text_file | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| Инициатива | initiative.day_window_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | initiative.enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | initiative.eval_llm_budget_per_day | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | initiative.eval_min_interval_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | initiative.eval_min_messages | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | initiative.frequency_profile | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | initiative.max_replies_per_day | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | initiative.max_replies_per_topic | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | initiative.min_gap_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | initiative.observation_target_interval_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | initiative.soft_target_replies_per_day | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | initiative.trigger_probability | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Поиск | keys.diffbot_token | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Прямые ответы | keys.direct_l1_api_key | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| LLM Провайдеры | keys.embedding_api_key | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| LLM Провайдеры | keys.embedding_fallback_api_key | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| LLM Провайдеры | keys.embedding_fallback_api_key_2 | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| LLM Провайдеры | keys.embedding_quota_group_labels | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Поиск | keys.exa_api_key | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| LLM Провайдеры | keys.groq_api_key | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| LLM Провайдеры | keys.image_api_key | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| LLM Провайдеры | keys.image_style_api_key | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| LLM Провайдеры | keys.intel_bg_api_key | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| LLM Провайдеры | keys.intel_history_api_key | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| LLM Провайдеры | keys.intel_reflection_api_key | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| Поиск | keys.langsearch_api_key | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| LLM Провайдеры | keys.llm_api_key | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| LLM Провайдеры | keys.llm_fallback_api_key | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| LLM Провайдеры | keys.media_share_secret | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| LLM Провайдеры | keys.openrouter_api_key | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| Случайность | keys.random_ibm_api_key | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Случайность | keys.random_ibm_channel | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Случайность | keys.random_ibm_crn | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Случайность | keys.random_ibm_instance | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Случайность | keys.random_ibm_region | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Случайность | keys.random_quantum_api_key | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Случайность | keys.random_quantum_batch_length | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Случайность | keys.random_quantum_buffer_max_values | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Случайность | keys.random_quantum_data_type | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Случайность | keys.random_quantum_endpoint | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Случайность | keys.random_quantum_plan | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Случайность | keys.random_quantum_provider | Модули | нет API (hidden) | нет API (hidden) | hidden | true | true | new |
| Случайность | keys.random_quantum_refill_low_watermark | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Случайность | keys.random_quantum_request_timeout_seconds | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| LLM Провайдеры | keys.service_primary_api_key | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| LLM Провайдеры | keys.service_reserve_api_key | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Саммаризация | keys.summary_l1_api_key | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Саммаризация | keys.summary_l2_api_key | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Поиск | keys.tavily_api_key | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| LLM Провайдеры | keys.vision_api_key | ИИ | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | new |
| Выжимка видео | keys.youtube_cookies_file | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| Выжимка видео | keys.youtube_transcript_proxy_password | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| Выжимка видео | keys.youtube_transcript_proxy_url | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| Выжимка видео | keys.youtube_transcript_proxy_username | Модули | GET /api/config (маска {configured,last4}); GET /api/config/keys/own; GET /api/config/keys/status | PUT /api/config/keys/own; DELETE /api/config/keys/own/{key_name} | visible | true | false | OK |
| PERMsoc | limits.alan_greeting_cooldown | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | limits.alan_reply_interval | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | limits.alan_silence_greeting_hours | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Промпты | limits.anticliche_max_patterns | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | limits.archive_memory_retention_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.belief_archive_threshold | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.belief_decay_per_month | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.belief_inactivity_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.belief_resonance_penalty | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.belief_resonance_threshold | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_branch_context_hops | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_budget_anchors_ratio | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | OK |
| Прямые ответы | limits.chat_budget_branch_ratio | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_budget_global_ratio | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_budget_map_ratio | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.chat_budget_rag_ratio | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_budget_reserve_ratio | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_budget_response_ratio | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | OK |
| Прямые ответы | limits.chat_budget_target_ratio | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_budget_thread_ratio | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_burst_limit | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Бюджеты | limits.chat_context_budget_tokens | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_context_fill_ratio | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | OK |
| Прямые ответы | limits.chat_cooldown_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_current_question_max_chars | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | OK |
| Прямые ответы | limits.chat_direct_reply_ttl_days | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_global_context_limit | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_global_context_max_chars | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Бюджеты | limits.chat_global_context_max_tokens | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Бюджеты | limits.chat_global_key_budget_requests | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Бюджеты | limits.chat_global_key_budget_tokens | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_level2_max_chars | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_level2_min_raw_count | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_lock_max_entries | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | OK |
| Диагностика | limits.chat_lock_wait_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_map_participants_cap | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_map_participants_hours | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.chat_rag_dedup_overlap_ratio | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_running_summary_tail | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_silence_after_cooldowns | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_style_anchor_max_chars | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | OK |
| Прямые ответы | limits.chat_style_anchors_count | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | OK |
| Прямые ответы | limits.chat_temperature_balanced | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_temperature_chatty | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_temperature_precise | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_temperature_preset_default | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_thread_max_chars | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_thread_max_depth | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Бюджеты | limits.chat_thread_max_tokens | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.chat_timezone | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | limits.checkup_cooldown_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Диагностика | limits.checkup_max_input_symbols | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Диагностика | limits.checkup_max_symbols | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | limits.common_cooldown | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | limits.danger_cooldown | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Диагностика | limits.db_wal_checkpoint_hours | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | limits.dead_page_caption_max_chars | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | limits.dead_page_cooldown | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | limits.dead_page_max_forward_retries | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.deep_sleep_max_paradigms_per_run | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.deep_sleep_tokens_per_day | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.deep_sleep_top_k | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.dig_graph_hop_depth | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.dig_max_facts | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.dig_max_snippets | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.dig_max_symbols | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.dig_year_back_window_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.direct_l1_context_tokens | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Прямые ответы | limits.direct_l1_max_output_tokens | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Прямые ответы | limits.direct_l1_temperature | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Прямые ответы | limits.direct_l1_timeout_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Скачивание медиа | limits.download_cooldown | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.embed_cache_max_rows | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.embed_cache_ttl_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Фактчек | limits.factcheck_claim_portion | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Фактчек | limits.factcheck_context_after | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Фактчек | limits.factcheck_context_before | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Фактчек | limits.factcheck_context_messages | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | OK |
| Фактчек | limits.factcheck_cooldown_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Фактчек | limits.factcheck_excerpt_chars | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Фактчек | limits.factcheck_max_queries_total | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Фактчек | limits.factcheck_max_symbols | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Фактчек | limits.factcheck_page_size | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Фактчек | limits.factcheck_primary_fetches | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Фактчек | limits.factcheck_refine_calls | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Фактчек | limits.factcheck_retrieval_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Фактчек | limits.factcheck_retrieval_seconds_max | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Фактчек | limits.factcheck_search_text_chars | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | limits.full_memory_retention_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | limits.gif_interval | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_compression_log_retention_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_dedup_similarity_high | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_dedup_similarity_low | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_dedup_weight_bonus | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_edge_weight_increment | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_episode_merge_batch | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_episode_merge_interval_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_episode_merge_max_facts_per_cluster | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_extract_max_triplets | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_fact_touch_extend_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_fact_ttl_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_fact_weight_archive | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_fact_weight_bot | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_fact_weight_direct | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_facts_per_user_quota | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_hist_fresh_tiebreak | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | limits.graph_hist_horizon_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | limits.graph_hist_max_share | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | limits.graph_hist_rel_floor | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | limits.graph_memorize_batch_retry_backoff | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_memorize_max_batch_retries | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_mmr_fetch_k | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_mmr_fetch_k_historical | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | limits.graph_mmr_lambda | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_purge_protect_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_purge_protect_weight | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_rag_context_max_chars | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_rag_facts_limit | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_review_interval_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_time_decay_floor | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_time_decay_half_life_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_top_edges_limit | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.graph_unconfirmed_retention_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Генерация изображений | limits.image_daily_limit | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Генерация изображений | limits.image_free_per_user_per_chat_daily | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Генерация изображений | limits.image_freq_limit_burst | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Генерация изображений | limits.image_freq_limit_cooldown_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Генерация изображений | limits.image_freq_limit_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Генерация изображений | limits.image_freq_limit_mode | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | limits.import_history_retention_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Диагностика | limits.info_cooldown_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Инициатива | limits.intent_candidates_max | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.intent_defer_backoff_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.intent_heartbeat_batch_max | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.intent_max_attempts | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.intent_retention_days | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| PERMsoc | limits.kostik_reply_probability | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Лор чата | limits.lore_generate_cooldown | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Лор чата | limits.lore_inject_max_chars | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Лор чата | limits.lore_max_words | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Лор чата | limits.lore_min_message_chars | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Лор чата | limits.lore_min_messages | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Лор чата | limits.lore_tick_minutes | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Лор чата | limits.lore_window_max_chars | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Лор чата | limits.lore_window_max_messages | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Саммаризация | limits.max_summary_parts | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Выжимка видео | limits.media_share_max_mb | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Выжимка видео | limits.media_share_ttl_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.memory_backup_hour | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.memory_backup_keep | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.memory_commands_remember_ttl_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | limits.mimic_cooldown | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | limits.mimic_min_words | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | limits.olya_cooldown | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Инициатива | limits.qnd_activity_max_factor | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_activity_min_factor | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_activity_target_mps | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_budget_factor | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_cadence_floor_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_cadence_shape | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_event_debounce_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_event_min_interval_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_freshness_horizon_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_heartbeat_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_initiative_max_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_initiative_min_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_initiative_publication_max | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_initiative_publication_min | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_lease_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_memory_quality_reference | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Ностальгия | limits.qnd_nostalgia_max_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Ностальгия | limits.qnd_nostalgia_min_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Ностальгия | limits.qnd_nostalgia_publication_max | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Ностальгия | limits.qnd_nostalgia_publication_min | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_publication_tau | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_publication_theta | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_silence_factor | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_silence_hours | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_stale_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_w_activity | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_w_freshness | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_w_memory | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_w_recent | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_w_relevance | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Инициатива | limits.qnd_w_significance | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | limits.rag_stale_after_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Участники и отношения | limits.relations_acquaintance_min_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Участники и отношения | limits.relations_acquaintance_min_msg | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Участники и отношения | limits.relations_api_max_users | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Участники и отношения | limits.relations_decay_half_life_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Участники и отношения | limits.relations_downgrade_msg_30d | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Участники и отношения | limits.relations_hold_absent_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Участники и отношения | limits.relations_inject_max_chars | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Участники и отношения | limits.relations_recalc_ttl_minutes | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Участники и отношения | limits.relations_regular_min_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Участники и отношения | limits.relations_regular_min_msg | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Участники и отношения | limits.relations_scan_max_rows | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Участники и отношения | limits.relations_stage_change_min_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Участники и отношения | limits.relations_veteran_min_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Участники и отношения | limits.relations_veteran_min_msg | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.running_summary_ttl_minutes | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Поиск | limits.search_candidates_limit | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Поиск | limits.search_candidates_mode | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Поиск | limits.search_capacity_chars | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Поиск | limits.search_capacity_mode | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Поиск | limits.search_context_messages | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Поиск | limits.search_context_mode | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Поиск | limits.search_cooldown_mode | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Поиск | limits.search_cooldown_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Поиск | limits.search_deadline_mode | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Поиск | limits.search_deadline_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Поиск | limits.search_max_symbols | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Поиск | limits.search_provider_timeout_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Поиск | limits.search_response_mode | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Поиск | limits.search_strategy_mode | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Поиск | limits.search_strategy_provider_ids | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Поиск | limits.search_tool_timeout_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| PERMsoc | limits.selfdev_cooldown | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | limits.slavic_photo_interval | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | limits.slavik_mimic_cooldown | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | limits.slavik_mimic_min_words | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.smartmodule_concurrency_per_chat | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Диагностика | limits.smartmodule_concurrency_wait_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Транскрипт голосовых и видео | limits.stt_groq_max_upload_mb | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Транскрипт голосовых и видео | limits.stt_openrouter_max_upload_mb | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Имена | limits.summary_aliases | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Саммаризация | limits.summary_chunk_delay | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Саммаризация | limits.summary_compress_batch | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Саммаризация | limits.summary_hybrid_context_chars | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Саммаризация | limits.summary_hybrid_context_tokens | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Саммаризация | limits.summary_hybrid_max_chars | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Саммаризация | limits.summary_hybrid_response_mode | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Саммаризация | limits.summary_hybrid_target_chars | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Саммаризация | limits.summary_hybrid_target_paragraphs | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Саммаризация | limits.summary_max_context_chars | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Саммаризация | limits.summary_max_context_tokens | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Саммаризация | limits.summary_max_message_chars | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.summary_max_window_messages | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.summary_rag_l2_limit | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | limits.summary_rag_l3_limit | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Саммаризация | limits.summary_retry_once_pause | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Саммаризация | limits.summary_stream_edit_interval_group | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Саммаризация | limits.summary_stream_edit_interval_private | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Саммаризация | limits.summary_throttle_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Саммаризация | limits.summary_timezone | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | OK |
| Память | limits.summary_window_hours | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | limits.typing_interval_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Транскрипт голосовых и видео | limits.video_stt_timeout_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Выжимка видео | limits.video_summary_min_chars | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Транскрипт голосовых и видео | limits.video_transcribe_max_duration_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Транскрипт голосовых и видео | limits.video_transcribe_max_size_mb | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Распознавание изображений | limits.vision_association_window_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | limits.vision_chat_rate | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | limits.vision_image_max_dimension | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | limits.vision_job_backoff_base_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | limits.vision_job_backoff_max_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | limits.vision_job_lease_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | limits.vision_job_lifetime_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | limits.vision_job_max_recoveries | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | limits.vision_pending_intent_ttl_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | limits.vision_queue_capacity | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | limits.vision_queue_wait_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | limits.vision_readiness_wait_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Распознавание изображений | limits.vision_user_rate | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Транскрипт голосовых и видео | limits.voice_max_duration_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Веб-страницы | limits.webpage_cooldown_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Веб-страницы | limits.webpage_max_symbols | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | limits.work_cooldown | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Бюджеты | limits.worker_budget_jitter_minutes | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Бюджеты | limits.worker_budget_tz | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Бюджеты | limits.worker_daily_llm_calls_global | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Бюджеты | limits.worker_daily_llm_calls_per_chat | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Бюджеты | limits.worker_daily_llm_tokens_global | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Бюджеты | limits.worker_daily_llm_tokens_per_chat | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Бюджеты | limits.worker_priority_order | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Выжимка видео | limits.youtube_cooldown_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Выжимка видео | limits.youtube_max_symbols | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Выжимка видео | limits.youtube_transcript_proxy_domain | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| Выжимка видео | limits.youtube_transcript_proxy_locations | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Выжимка видео | limits.youtube_transcript_proxy_port | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| Выжимка видео | limits.youtube_transcript_proxy_retries | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| .env (infra) | local_bot_api_url | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| .env (infra) | log_ring_max_entries | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| .env (infra) | logtail_source_token | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | true | false | new |
| .env (infra) | media_base | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| Сон | memory.deep_sleep_hour | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Сон | memory.deep_sleep_trigger | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Сон | memory.dream_cluster_overlap_tokens | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Сон | memory.dream_distillations_per_day | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Сон | memory.dream_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Сон | memory.dream_importance_sum_threshold | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Сон | memory.dream_initial_window_hours | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Сон | memory.dream_max_chats_per_run | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Сон | memory.dream_max_clusters_per_run | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Сон | memory.dream_min_new_facts_per_chat | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Сон | memory.dream_quiet_check_minutes | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Сон | memory.dream_repeat_threshold | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Сон | memory.dream_tick_minutes | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Сон | memory.dream_tokens_per_day | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Сон | memory.dream_window_end_hour | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Сон | memory.dream_window_start_hour | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | memory.experience_archive_per_run_max | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | memory.experience_archive_revisit_window_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | memory.experience_archive_staleness_days | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | memory.experience_fresh_stream_lag_warn_threshold | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | memory.experience_fresh_tail_rows | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | memory.experience_learning_enabled | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | memory.experience_lesson_min_explicit_confirmations | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | memory.experience_lesson_min_global_confirmations | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | memory.experience_lesson_min_local_confirmations | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | memory.experience_lesson_min_technical_confirmations | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | memory.experience_review_cadence | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | memory.experience_semantic_chats_per_pass | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | memory.experience_semantic_per_chat_max | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Память | memory.infinite_retention | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_aggressiveness | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_cooldown_hours | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_golden_min_days | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_golden_min_importance | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_hint_max_chars | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_history_depth_years | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Ностальгия | memory.nostalgia_layer_a_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_layer_a_max_hints | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_max_per_day | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_min_silence_minutes | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_pause_hours | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_quiet_end_hour | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_quiet_start_hour | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_tick_minutes | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_unanswered_max | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Ностальгия | memory.nostalgia_year_back_days_window | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Случайность | memory.random_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Случайность | memory.random_exploration_probability | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Случайность | memory.random_fallback_to_pseudorandom | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Случайность | memory.random_sleep_exploration_probability | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Случайность | memory.random_source | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Случайность | memory.random_uses_archive_sample | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Случайность | memory.random_uses_association_pair | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Случайность | memory.random_uses_belief_review | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Случайность | memory.random_uses_conversation_variant | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Случайность | memory.random_uses_memory_recall | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Случайность | memory.random_uses_ui_visualization | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| LLM Провайдеры | models.chat_model_context_window | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Прямые ответы | models.direct_l1_base_url | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Прямые ответы | models.direct_l1_model_name | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.embedding_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.embedding_dim | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.embedding_display_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.embedding_fallback1_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.embedding_fallback1_model | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.embedding_fallback1_quota_group | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.embedding_fallback2_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.embedding_fallback2_display_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.embedding_fallback2_model | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.embedding_fallback2_quota_group | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.embedding_fallback_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.embedding_fallback_display_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.embedding_fallback_model | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.embedding_model_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.groq_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.groq_display_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.groq_max_concurrency | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.groq_max_retries | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.groq_min_interval | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.groq_timeout | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.groq_transcribe_model | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.image_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.image_get_mode | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.image_model | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.image_style_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.image_style_model | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.intel_bg_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.intel_bg_display_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.intel_bg_model_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.intel_history_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.intel_history_display_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.intel_history_model_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.intel_reflection_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.intel_reflection_display_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.intel_reflection_model_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_cb_cooldown_seconds | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_cb_failure_threshold | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_display_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_fallback_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_fallback_display_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_fallback_max_retries | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_fallback_model | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_fallback_timeout_seconds | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_max_retries | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_model_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_retry_backoff_base | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_retry_backoff_cap | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_retry_jitter_max | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_timeout | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.llm_total_budget | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.openrouter_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.openrouter_display_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.openrouter_timeout | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.openrouter_transcribe_display_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.openrouter_transcribe_model | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.service_primary_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.service_primary_model_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.service_reserve_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.service_reserve_model_name | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Саммаризация | models.summary_l1_base_url | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Саммаризация | models.summary_l1_model_name | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Саммаризация | models.summary_l2_base_url | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Саммаризация | models.summary_l2_model_name | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.token_safety_multiplier | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.tokenizer_encoding | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.video_fallback_model | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.video_primary_model | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.video_timeout_seconds | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | OK |
| LLM Провайдеры | models.vision_api_base_url | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.vision_api_type | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.vision_max_output_tokens | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.vision_model | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.vision_reasoning | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| LLM Провайдеры | models.vision_structured_output | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| .env (infra) | postgres_db | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| .env (infra) | postgres_dsn | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | true | false | new |
| .env (infra) | postgres_password | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | true | false | new |
| .env (infra) | postgres_user | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| Промпты | prompts.checkup_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Промпты | prompts.compress_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Промпты | prompts.direct_chat_synthesizer_system_prompt | ИИ | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Промпты | prompts.direct_chat_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Промпты | prompts.direct_chat_verbalizer_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.direct_l1_planner_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.extract_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Промпты | prompts.factcheck_analyst_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.factcheck_critique_directive | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.factcheck_subject_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.factcheck_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Промпты | prompts.factcheck_verbalizer_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.meme_image | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.meme_joke | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.search_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Промпты | prompts.summary_cover_style | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.summary_cover_style_id | ИИ | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Промпты | prompts.summary_editor_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.summary_l1_clusterizer_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.summary_l2_writer_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.summary_narrator_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.summary_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Промпты | prompts.verbilizer_default_mode | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.verbilizer_mode_casual | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.verbilizer_mode_deep_research | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.verbilizer_mode_serious | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Промпты | prompts.webpage_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Промпты | prompts.youtube_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Промпты | prompts.youtube_video_system_prompt | ИИ | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Случайность | random.fallback_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Случайность | random.fallback_order | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Случайность | random.ibm.http_timeout_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Случайность | random.ibm.job_max_age_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Случайность | random.ibm.max_inflight | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Случайность | random.ibm.max_jobs_per_day | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Случайность | random.ibm.max_qpu_seconds_per_day | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Случайность | random.ibm.poll_interval_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Случайность | random.primary_provider | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| PERMsoc | reactions.admin_user_id | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.alan_greeting_dir | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.alan_mimic_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.alan_user_id | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.alan_username | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Саммаризация | reactions.allowed_summary_ids | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | reactions.chat_botword_pattern | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Прямые ответы | reactions.chat_mood_negative_words | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | OK |
| Прямые ответы | reactions.chat_mood_positive_words | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | OK |
| PERMsoc | reactions.common_media_base | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.danger_words | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.dead_page_dir | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.dead_page_relay_channel_id | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.dead_page_source_channel_id | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.dead_page_source_channel_username | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.gif_path | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.goodmorning_media_dir | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.goodmorning_target_chat_ids | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.goodmorning_time | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.goodmorning_tz | PERMsoc | нет API (hidden) | нет API (hidden) | hidden | false | true | OK |
| PERMsoc | reactions.kostik_replies | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.kostik_user_id | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.kucha_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Память | reactions.memory_backup_dir | Память | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.mimic_victim_user_ids | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.olya_caption_text | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.olya_media_base | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.olya_media_type | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.olya_saveasbot_channel_ids | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.olya_saveasbot_user_ids | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.olya_user_id | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.slavic_photo_path | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.slavic_random_dir | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.slavik_user_id | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| Саммаризация | reactions.summary_target_chat_ids | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.vasya_enabled | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.war_channel_ids | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.war_channel_usernames | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| PERMsoc | reactions.war_replies | PERMsoc | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | OK |
| .env (infra) | sentry_dsn | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | true | false | new |
| Диагностика | shop.auction.enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Диагностика | shop.auction.factor_millis | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Диагностика | shop.auction.moderation_actions | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Диагностика | shop.auction.products | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Диагностика | shop.moderation.actions.delete_message.enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.delete_message.free_upto_seconds | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.delete_message.price_xtr | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.delete_message.pricing_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.delete_message.tiers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.delete_new_messages.enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.delete_new_messages.free_upto_seconds | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.delete_new_messages.price_xtr | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.delete_new_messages.pricing_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.delete_new_messages.tiers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.kick.enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.kick.free_upto_seconds | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.kick.price_xtr | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.kick.pricing_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.kick.tiers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.media_allow.enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.media_allow.free_upto_seconds | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.media_allow.price_xtr | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.media_allow.pricing_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.media_allow.tiers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.media_restrict.enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.media_restrict.free_upto_seconds | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.media_restrict.price_xtr | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.media_restrict.pricing_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.media_restrict.tiers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.mute.enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.mute.free_upto_seconds | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.mute.price_xtr | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.mute.pricing_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.mute.tiers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.temp_ban.enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.temp_ban.free_upto_seconds | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.temp_ban.price_xtr | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.temp_ban.pricing_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.temp_ban.tiers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.unban.enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.unban.free_upto_seconds | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.unban.price_xtr | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.unban.pricing_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.unban.tiers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.unmute.enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.unmute.free_upto_seconds | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.unmute.price_xtr | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.unmute.pricing_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.moderation.actions.unmute.tiers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.payment_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.avatar.enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.avatar.payment_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.avatar.price_xtr | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.avatar.pricing_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.avatar.tiers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.image_generation.enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.image_generation.payment_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.image_generation.price_xtr | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.image_generation.pricing_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.image_generation.tiers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.moderation.enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.moderation.payment_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.moderation.price_xtr | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.moderation.pricing_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.moderation.tiers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.personality.enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.personality.payment_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.personality.price_xtr | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.personality.pricing_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.personality.tiers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.personality_vote.enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.personality_vote.payment_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.personality_vote.price_xtr | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.personality_vote.pricing_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.personality_vote.tiers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.task.enabled | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.task.payment_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.task.price_xtr | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.task.pricing_mode | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.products.task.tiers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.votes.adaptive_quorum | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.votes.microgroup_owner_confirmation | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.votes.poll_seconds | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.votes.quorum | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| Диагностика | shop.votes.session_ttl_seconds | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config (X-Chat-Id); DELETE /api/config/chat/{key} (сброс override) | visible | false | false | new |
| Диагностика | shop.votes.timers | Модули | нет API (hidden) | нет API (hidden) | hidden | false | true | new |
| .env (infra) | shop_payload_secret | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | true | false | new |
| .env (infra) | telegram_api_files_dir | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| .env (infra) | telegram_api_hash | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | true | false | new |
| .env (infra) | telegram_api_id | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | true | false | new |
| Фактчек | temporal.default_mode | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| Фактчек | temporal.tool_enabled | Модули | GET /api/config; GET /api/config/params-meta | POST /api/config | visible | false | false | new |
| .env (infra) | uptime_events_retention_hours | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| .env (infra) | web_port | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |
| .env (infra) | webapp_url | .env (инфраструктура, вне UI) | нет API (env-only) | нет API (env-only) | api-only | false | false | new |

## registry-only (неизвестные каталогу параметры)

Нет: множество `internal_key` каталога == множество `REGISTRY` == 783; все ключи получили новое место. Расхождений нет.
