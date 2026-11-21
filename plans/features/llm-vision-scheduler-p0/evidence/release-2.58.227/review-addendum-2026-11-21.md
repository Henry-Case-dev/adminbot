# Reviewer addendum 2.58.227: candidate-bound re-review `llm-vision-scheduler-p0`

Роль: **Reviewer** (независимый, subagent), DeepSeek V4.1 Flash 1017 (`opencode-go/deepseek-v4.1-flash`), сессия `ses_e029fd23affe4U0d2mfB65wmdd`.
Дата: **2026-11-21**. Режим: read-only по продукту, тестам, карте и evidence; единственная запись — этот артефакт.
Не выполнялись: SSH, production, БД, LLM/provider, деплой, правки `requirements-map.json`, `progress_scope.json`, `workflow_state.md`.

## 0. Машинная сводка

```json
{
  "artifact": "plans/features/llm-vision-scheduler-p0/evidence/release-2.58.227/review-addendum-2026-11-21.md",
  "role": "Reviewer",
  "reviewer_role": "Reviewer",
  "session": "ses_e029fd23affe4U0d2mfB65wmdd",
  "date": "2026-11-21",
  "verdict": "ADDENDUM_APPROVED_FOR_CANDIDATE_BINDING",
  "verdict_meaning": "Per-row acceptance re-approved on the deployed candidate c8cf54c1a. Not a release, delivery or VERIFIED-of-task decision; Orchestrator/PM bind it into the map.",
  "reviewed_sha": "c8cf54c1ad92e8039928c531efe70efe141704bd",
  "deployed_version": "2.58.227",
  "baseline_approved_content": "2b00ad03",
  "comparison_range": "2b00ad03..c8cf54c1a",
  "candidate_delta": {
    "range": "1cc019ad5..c8cf54c1a",
    "product_files": ["services/model_capacity.py", "config/settings.py"]
  },
  "rows_reviewed": 17,
  "rows_moved_to_verified": 16,
  "rows_kept_review": 1,
  "moved": ["LVS-L1-11", "LVS-L1-12", "LVS-L1-14", "LVS-L1-15", "LVS-L1-16", "LVS-L1-17", "LVS-L1-18", "LVS-L1-19", "LVS-L1-20", "LVS-L1-21", "LVS-L1-23", "LVS-L1-25", "LVS-L1-26", "LVS-L1-27", "LVS-L1-33", "LVS-EXEC-05"],
  "kept": ["LVS-L1-01"],
  "verified_surface_readdendum": {
    "rows": 13,
    "ids": ["LVS-L1-06", "LVS-L1-22", "LVS-L1-30", "LVS-L1-34", "LVS-VIS-04", "LVS-EXEC-01", "LVS-EXEC-03", "LVS-EXEC-06", "LVS-EXEC-07", "LVS-EXEC-08", "LVS-BASE-01", "LVS-BASE-02", "LVS-OUT-04"],
    "verdict": "Approved"
  },
  "map_binding_verdict_value": "Approved",
  "independent_runs": {
    "candidate_batch_a_10_files": "405 passed, 1 failed (pre-existing stale test) in 68.46s",
    "candidate_batch_b_9_files": "213 passed, 38 skipped, 1 failed (pre-existing admin UI order) in 20.26s",
    "test_p0_l1_model_switch": "49 passed",
    "test_llm_client": "116 passed",
    "test_asap7_direct_l1": "37 passed",
    "test_direct_l1_l1d_contract": "15 passed",
    "three_file_consumer_matrix": "168 passed",
    "test_media_download": "19 passed",
    "test_p0_vision_download_transport": "29 passed",
    "test_vision_adapt": "5 passed, 38 skipped (no PIL.Image in venv)",
    "base_1cc019ad5_same_failures": "test_direct_l1_corrective_r1.py: 1 failed/11 passed; test_p0_llm_transport_258206.py: 1 failed/31 passed",
    "own_probes": "8/8 passed (Appendix A)"
  },
  "gates": {
    "measured_now": {"plan": "errors=0", "review_L1": 37, "review_VIS": 8, "review_SCH": 6, "deploy_L1": 49, "deploy_VIS": 9, "deploy_SCH": 6},
    "projected_after_binding": {"review_L1": 22, "review_VIS": 7, "review_SCH": 6, "deploy_L1": 21, "deploy_VIS": 7, "deploy_SCH": 6},
    "projection_basis": "computed from requirements_gate.py rules after PM records this artifact as candidate-bound review evidence; not a measured gate output"
  },
  "findings": ["LVS-RV227-N01", "LVS-RV227-N02", "LVS-RV227-N03", "LVS-RV227-N04", "LVS-RV227-O01"],
  "executed": ["git", "pytest (local venv)", "requirements_gate.py check", "in-process probes"],
  "not_executed": ["ssh", "production", "db", "llm/provider", "deploy"]
}
```

## 1. Что именно проверялось

Задача — подтвердить или опровергнуть, что изменения после одобренного содержимого 2.58.215 (`2b00ad03`) не затронули acceptance 17 REVIEW-строк, и дать candidate-bound основание для привязки на deployed `c8cf54c1a`. Проверка выполнена по трём независимым осям:

1. **Diff по поверхностям строки** — не по списку PM: `git diff 2b00ad03..c8cf54c1a -- <files>` плюс AST-инвентарь изменённых функций (какая именно функция изменилась и лежит ли она на пути acceptance строки).
2. **Чтение реальных утверждений тестов**, на которые ссылаются строки: проверялась дискриминация (конкретные значения/классы), а не факт вызова.
3. **Независимое исполнение** на checkout `c8cf54c1a` (`...llm-vision-scheduler-p0-09bee2fc3ea3-a2bf0286`, tracked clean): обязательные и смежные батчи, плюс собственные probe-сценарии по рисковым местам (бюджет/маршрут/классификатор/override/аддитивная секция контекста).

Границы: acceptance строки проверялась против её собственного текста в `requirements-map.json` (`binding_2026_11_21`). Код/тесты/карта не изменялись.

## 2. Diff-инвентарь: что реально изменилось после 2.58.215

`git diff --stat 2b00ad03..c8cf54c1a -- services config handlers web database.py migrations prompts` = **33 файла, +9555/-1374**. Для LVS-поверхностей существенны только перечисленные ниже.

| Поверхность | Изменение 2b00ad03..c8cf54c1a | Отношение к acceptance 17 строк |
|---|---|---|
| `services/llm_client.py` | **пусто** (byte-identical) | Носитель L1-18/19/20/21/22/23/26 (нормализатор, классы, usage, retry-классы) — не менялся |
| `tests/test_llm_client.py`, `tests/test_asap7_direct_l1.py`, `tests/test_direct_l1_l1d_contract.py`, `tests/test_p0_l1_model_switch.py`, `tests/test_vision_adapt.py` | **пусто** | Те же тест-контракты, что одобрены; прогнаны на кандидате |
| `services/mca_vision.py` | **пусто** | VIS-04 breaker |
| `services/direct_l1.py` | **13+/1-**; AST: изменены только `build_l1_context` (+ необязательный `history_range_note`, + аддитивная секция `ОХВАТ ПЕРИОДА`) и `_cap_context` (+1 защищённое имя) | Ни одного hunk в route/transport/normalizer/budget/retry/correction |
| `services/direct_chat_service.py` | 129 hunk, +1243/-190; AST-инвентарь изменённых функций ниже | L1-relevant: `_plan_direct_l1` (+3/-1, аддитивный параметр), `_l1_tool_phase` (+13, HC-COV force), `_send_direct_answer` (+40/-2, markup-доставка), `_handle_turn` (+20/-4, проброс as_of/note/trace/legend) |
| `services/model_capacity.py` | **+72/-19**: `_adapter_nanogpt_entry`, `_resolve_uncached`, `_adapter_nanogpt_catalog`, аддитивное `max_output_source` | Это и есть изменение 2.58.227 (L1-07/08/10), одобрено delta review на `c8cf54c1a` |
| `config/settings.py` | +9/-2, 3 hunk: `MCA_RANDOM_MANUAL_CHECK_COOLDOWN_SECONDS`, дефолт `RANDOM_FALLBACK_TO_PSEUDORANDOM` True->False (QRNG), `APP_VERSION` 2.58.227 + release note | Ни одна L1-константа (таймауты/токены/флаги L1) не менялась |
| `services/media_download.py` | 362+/57-; AST: новый `download_api_file_to_path` (+295), `_aiogram_transport_to_path`, `_check_destination`, `_read_local_source` (+10/-2), `fetch_media_to_tmp` переписан, `local_api_enabled` (+7/-12) | EXEC-05: проверены redirect/TLS/traversal/token-safe/size на новых байтах |

AST-инвентарь `direct_chat_service.py` (изменённые функции): `_plan_direct_l1` +3/-1; `_l1_tool_phase` +13; `_send_direct_answer` +40/-2; `_handle_turn` +20/-4; `_build_user_content` +2/-2; `_compose_user_content` +2/-1; `_build_global_context_parts` +10/-2; `_build_rag_block` +13/-4; `_build_old_episodes` +232/-8; `_rag_*`; `_render_history_coverage`; `collect_history_segments`; `_capture_turn_history_sample`; `_apply_plan_memory_scope`; `_build_evidence_bundle`; `_context_row_line`; `_render_head`; `_l2_write_answer` +3; `_flush*`; `_participant_roster`.
**Не изменены** (AST-сравнение, по 100-482 строк): `_l1_capability_consistency`, `_l1_speech_hints`, `_l1_tool_subset`, `_attach_l1_plan_meta`, `_l1_usage_plan_meta`, `_l1_reply_block`, `_l1_reply_source`, `_l1_reply_total_chars`, `_l1_bounded`.

`git diff 2b00ad03..c8cf54c1a -- plans/features/llm-vision-scheduler-p0/evidence/l1/ .../evidence/vis/ .../evidence/release-2.58.215/ .../evidence/recon-2026-11-17.md` = **пусто**: исторические артефакты (implementation.md, tests.json, mutations.json, probe_base_ea9f760f.json, probe_candidate.json, recon) не переписаны.


## 3. 17 REVIEW-строк: per-row вердикт на `c8cf54c1a`

Формат: `Req | вердикт | candidate-bound доказательство | статус поверхности`.
Все прогоны — на checkout `c8cf54c1a`, команды в §6.

### 3.1. Переведены в VERIFIED (16)

**LVS-L1-11** — VERIFIED. Acceptance: dedicated L1 не смешивает endpoint/key; частичные конфигурации.
Доказательство: `TestL1RouteContract::test_dedicated_key_never_crosses_endpoint` PASS; `TestL1Turn::test_dedicated_without_key_skips_leg_never_leaks_key` PASS; probe P6 (чужой endpoint + пустой ключ -> `key_slot="none"`, `usable=False`; тот же endpoint -> ключ main, `usable=True`).
Поверхность: `direct_l1.py` — только контекст; `resolve_l1_model`/`_same_endpoint`/`resolve_l1_route` байт-идентичны.

**LVS-L1-12** — VERIFIED. Acceptance: L1 наследует транспорт, 15 s / 512 удалены из всех ветвей, тест на медленной/reasoning-модели.
Доказательство: `test_no_universal_15s_and_512` PASS (`l1_timeout_seconds() is None`, `l1_max_output_tokens() is None`, override читается обратно), `test_route_inherits_transport_and_plan_budget` PASS, `test_turn_source_has_no_local_15_second_wait` PASS, `test_deadline_follows_transport_policy_not_15s` PASS, `test_dedicated_deadline_follows_policy_too` PASS; probe P1 (бюджет 4608, не 512), P2 (timeout >= 60, не 15).
Поверхность: в `direct_l1.py`/`direct_chat_service.py`/`llm_client.py` нет `wait_for(15)`/`timeout=15`/`max_tokens=512` в L1-пути (только комментарии: `direct_l1.py:1182,1206,1207,2200`, `direct_chat_service.py:8018`); добавление `history_range_note` не меняет timeout/token.

**LVS-L1-14** — VERIFIED. Acceptance: input/output budget разделены; 1M контекста != 1M max_tokens; 512 не заменён скрытым потолком; нет необоснованно гигантского max_completion_tokens.
Доказательство: `TestL1RouteContract::test_output_budget_reasoning_and_ceiling` PASS, `TestEffectiveConfiguration::test_route_budget_matches_capability_max_output` PASS, `test_reasoning_model_gets_budget_above_512` PASS; probe P1: 2048 contract + 2048 reserve + 512 margin = 4608, потолок `L1_OUTPUT_CEILING_TOKENS=8192`, `max_output` модели — жёсткий потолок, owner_limit имеет приоритет; мутация reserve->0 даёт ровно 2560 (константа функциональна, не декоративна).
Поверхность: `l1_plan_output_budget` байт-идентичен; изменение `model_capacity` только добавляет реальный `max_output` (ужесточает потолок, не отменяет его).

**LVS-L1-15** — VERIFIED. Acceptance: per-attempt timeout, общий deadline, retry/backoff и отзывчивость разведены; медленная модель не уходит в молчаливый deterministic fallback через 15 s.
Доказательство: `test_deadline_follows_transport_policy_not_15s`, `test_dedicated_deadline_follows_policy_too`, `test_failed_dedicated_attempt_is_provider_fallback`, `test_plain_answer_is_success_not_fallback` PASS; probe P2: `route.timeout_seconds` из transport-политики (>=60), `deadline` отдельно.
Поверхность: `resolve_l1_route`/`run_l1_turn` байт-идентичны; `_handle_turn` меняет только as_of/note/trace/legend (не deadline).

**LVS-L1-16** — VERIFIED. Acceptance: при недоступных capability metadata — единый безопасный путь без микролимита; источник/уверенность/effective наблюдаемы; incompatible request-параметры корректируются; модель не подменяется.
Доказательство: `TestCapabilityLayer::test_estimated_1m_is_not_verified_window` PASS, `TestL1RouteContract::test_context_budget_estimate_is_labelled` PASS, `TestOutputFieldContract::test_incompatible_max_tokens_retries_with_other_field` PASS, `TestRetryMatrix::test_incompatible_param_corrections` PASS; probe P2/P3 (1M `estimated_unknown`, `window_verified=false`; proven-лимит сильнее).
Поверхность: изменена именно `model_capacity.py`; это и есть 2.58.227-фича (delta review `APPROVED_FOR_DEPLOY`, RED 2/5 -> GREEN 7/7).

**LVS-L1-17** — VERIFIED. Acceptance: computed=effective=sent для main и dedicated.
Доказательство: `TestOutputFieldContract::test_client_writes_route_field_and_reports_sent`, `test_turn_passes_route_field_to_main_leg`, `test_incompatible_max_tokens_retries_with_other_field`, `TestEffectiveConfiguration::test_route_budget_matches_capability_max_output`, `TestL1RouteContract::test_dedicated_generate_uses_route_output_field` PASS; `max_output_tokens_sent` в `llm_client.py:2583` считается из фактически отправленного body (`_sent_max_output_tokens(sent_body)`), файл байт-идентичен.

**LVS-L1-18** — VERIFIED. Acceptance: один общий нормализатор, третьей копии парсера нет, контракты Chat/Direct/Initiative/Factcheck/Summary проходят свои наборы.
Доказательство: `llm_client.py` байт-идентичен; `TestConsumerParsers::test_generate_chat_parts_text_and_reasoning_separate`, `test_generate_rejects_reasoning_only_with_reason` PASS; consumer-матрица трёх файлов **168 passed** на кандидате (116 + 37 + 15).
Поверхность: `direct_chat_service` правки не добавляют парсер: `git grep` по `choices`-разбору в `direct_l1.py`/`direct_chat_service.py` на `c8cf54c1a` пуст, весь разбор остаётся в байт-идентичном `llm_client.py`.

**LVS-L1-19** — VERIFIED. Acceptance: строка/null/пустая строка/content-parts — определённый исход без падения.
Доказательство: `TestResponseNormalizer::test_content_shapes` PASS; probe P5: content-parts склеиваются только из текстовых частей (image-part игнорируется), `"   "` -> `RESPONSE_KIND_EMPTY`, tool_calls -> отдельный kind.

**LVS-L1-20** — VERIFIED. Acceptance: reasoning-only и обрыв на reasoning — незавершённый вывод, не готовый план; reasoning не публикуется и не переносится в repair.
Доказательство: `test_reasoning_is_never_the_answer`, `TestConsumerParsers::test_generate_rejects_reasoning_only_with_reason`, `TestRetryMatrix::test_repair_prompt_does_not_carry_reasoning` PASS; probe P5: reasoning+finish_reason=length -> `truncated_reasoning`, `content is None`, `reasoning_only is True`.

**LVS-L1-21** — VERIFIED. Acceptance: tool_calls/finish_reason=tool_calls без content — отдельный класс, не "провайдер сломан", не валидный план.
Доказательство: `test_tool_calls_no_choices_and_http200_error` PASS, `TestRawChoicesShapes` 5 форм PASS; probe P5: `kind=tool_calls`, `content is None`, `len(tool_calls)==1`.

**LVS-L1-23** — VERIFIED. Acceptance: usage output/reasoning, stop/length, 429, 4xx incompatible, 5xx, timeout, отмена — свои классы и владелец повтора.
Доказательство: `test_failure_taxonomy` PASS, `TestRawChoicesShapes` PASS, `tests/test_llm_completion_metadata_ur18.py` PASS (в batch B), `test_llm_client.py` 116 passed; `classify_llm_failure`/`classify_chat_response` байт-идентичны.

**LVS-L1-25** — VERIFIED. Acceptance: восстановление после reasoning-only/length по первопричине, без слепого повтора; число попыток ограничено.
Доказательство: `TestRetryMatrix::test_length_and_reasoning_get_correction_not_blind_repeat`, `test_incompatible_param_corrections` PASS; `TestL1Turn::test_attempt_ceiling_per_leg` PASS; `next_l1_correction` байт-идентичен.

**LVS-L1-26** — VERIFIED. Acceptance: repair/retry/provider-fallback/deterministic-fallback, владелец повтора, нет удвоения попыток/двойной оплаты.
Доказательство: `L1_MAX_CALLS_PER_LEG = 3` в кандидате (`direct_l1.py:1222`); `test_attempt_ceiling_per_leg`, `TestRetryMatrix::test_transport_and_provider_classes_are_not_retried_here`, `TestL1Turn::test_failed_dedicated_attempt_is_provider_fallback` PASS; ownership map в `evidence/l1/implementation.md` не переписан (diff пусто).

**LVS-L1-27** — VERIFIED. Acceptance: silent/react/reply, force/gates и выбор capability сохранены; отказ планера не заставляет отвечать на всё.
Доказательство: `tests/test_asap7_direct_l1.py` (файл байт-идентичен) **37 passed**; `TestL1Turn::test_plain_answer_is_success_not_fallback` PASS; probe P4: единственное новое поведение планового пути (`_force_history_range_plan`) не трогает `silent`/`react`/`clarify`, не срабатывает при `needs_clarification`, при отсутствии объявленного `get_recent_history` и при уже запрошенном `chat_history`.
Наблюдение (не нарушение): HC-COV форсирует существующую capability `chat_history` только для reply-хода с активным `time_range` — намеренное поведение другого слайса, L1-27 не нарушает.

**LVS-L1-33** — VERIFIED. Acceptance: unknown ID с/без metadata, proven-предел меньше 1M, сохранённый ручной override; 1M не жёсткий лимит; override не перезаписан.
Доказательство: `TestCapabilityLayer::test_proven_limit_beats_estimate`, `test_estimated_1m_is_not_verified_window`, `TestL1RouteContract::test_context_budget_estimate_is_labelled`, `test_owner_override_wins_and_is_reported` PASS; probe P2/P3 (1M `estimated_unknown`; `record_proven_limit(200000)` -> 200000 `proven_limit`/`verified`), P7 (hot `models.chat_context_window_override=64000` -> 64000 `developer_override`, `confidence=override`, `estimated=false`).

**LVS-EXEC-05** — VERIFIED. Acceptance: безопасность/данные (BYOK, privacy, R17-логи, SSRF, Telegram token paths, CAS, idempotency, delivery), без дублей оплаченных действий.
Доказательство: `tests/test_media_download.py` **19 passed**, `tests/test_p0_vision_download_transport.py` **29 passed** на кандидате; `test_r17_secret_not_in_logs` PASS; новый streaming-путь `download_api_file_to_path` покрыт тестами (7 обращений в `test_media_download.py` + smoke voice 2.58.216).
Код на кандидате: `follow_redirects=False` в `_cloud_api_file_path` (getFile) и в облачном fetch файла; `verify=False`/ослабления TLS нет; локальные пути проходят `_is_within_root` (traversal -> None -> fallback), новый `_check_destination` проверяет пустой файл и `max_bytes`; назначение — только внутренний tmp (`fetch_media_to_tmp` -> `tmp_path`), данные провайдера путь не задают; R17: логируют id-префикс/хвост имени, не токен/URL.
Ограничение: CAS/доставка живут в `mca_vision`/vision-пайплайне (байт-идентичны), их live-строки остаются RFL.

### 3.2. Осталась REVIEW (1)

**LVS-L1-01** — **REVIEW (kept)**. Acceptance требует записанного реального маршрута до каждого исходящего HTTP-вызова, то есть фактического вызова на deployed-байтах; `live_required=true`, `live_when=preprod`, `expected_evidence=["live"]`.
Что подтверждено на кандидате: static-часть маршрута (`L1RouteSnapshot`, `resolve_l1_route`, `resolve_l1_model`, dedicated-нога, оба fallback) байт-идентична одобренной; `llm_client` байт-идентичен; recon-артефакт не переписан.
Почему не VERIFIED: реальный вызов на `2.58.227` невозможен — провайдер отдаёт `LLM HTTP 402 insufficient_balance` (внешнее ограничение); recon 2026-11-17 относится к 2.58.214 и фиксирует `z-ai/glm-5.3-uncensored`, тогда как прод-модель сейчас `deepseek-v4-flash` (решение владельца), то есть "маршрут на текущей модели" этим артефактом не доказан.
Рекомендация: не VERIFIED и не тихий REVIEW, а `READY_FOR_LIVE` с `live_when=postdeploy` и `postrelease_wait` (owner: DevOps исполнение/Reviewer verdict, trigger: успешный L1-вызов после снятия 402, next_check: первый успешный вызов в journal), как уже сделано для `LVS-OUT-01`. Это решение PM/Orchestrator; здесь статус не менялся.


## 4. 13 VERIFIED-строк на 2.58.215-поверхности: независимый addendum

PM уже привязал к `c8cf54c1a` inspection/test-записи, но deploy-гейт требует candidate-bound **review**-approval. Ниже — моё независимое подтверждение каждого основания на deployed `c8cf54c1a` (не пересказ PM).

| Req | Basis on c8cf54c1a | Мой independent check |
|---|---|---|
| `LVS-L1-22` | `llm_client.py` байт-идентичен; классы `provider_error`/`no_choices`/`invalid_payload` + HTTP-200-error | `test_llm_client.py` **116 passed**; `test_tool_calls_no_choices_and_http200_error` PASS; `RESPONSE_KIND_*` в кандидате |
| `LVS-L1-34` | матрица main+dedicated, 3 тест-файла байт-идентичны | 3-файловая матрица **168 passed** (116+37+15) |
| `LVS-L1-30` | RED->GREEN артефакты (`probe_base_ea9f760f.json`, `probe_candidate.json`, `mutations.json`) не переписаны; 7 мутаций (M1,M1b..M7) убиты | diff артефактов пусто; `tests/test_p0_l1_model_switch.py` **49 passed**; повторная проверка "нет 15 s/512" грепом |
| `LVS-L1-06` | нет ветвления по имени модели | `git grep -i glm c8cf54c1a -- services/model_capacity.py services/direct_l1.py services/llm_client.py` = 9 строк: 2 exact-registry + 7 комментариев/docstring, ветвления нет (`"glm-4": 131072`, `"glm4": 131072`); ни одного `if ... glm ...`; второго resolver нет |
| `LVS-VIS-04` | `mca_vision.py` + `test_vision_adapt.py` байт-идентичны | `test_vision_adapt.py` **5 passed, 38 skipped** (в venv нет `PIL.Image`; то же ограничение, что в binding, — окружение) |
| `LVS-EXEC-01` | product delta 2.58.227 — только `model_capacity.py` + новый тест; второго resolver/download/observability нет | `git diff --name-only 1cc019ad5..c8cf54c1a -- services config handlers web` = `services/model_capacity.py`, `config/settings.py` (settings — версия + QRNG-дефолт); новых сервисов нет |
| `LVS-EXEC-03` | arch-audit не переписан; cap-ы имеют источник | константы кандидата: `L1_PLAN_OUTPUT_TOKENS=2048`, `L1_OUTPUT_CEILING_TOKENS=8192`, `L1_MAX_CALLS_PER_LEG=3`; transport 180/360 подтверждён тестом; новых произвольных цифр в 2.58.227 нет (только аддитивное поле) |
| `LVS-EXEC-06` | deploy 2.58.227 по правилам, effective-state проверен | перечитал `deploy-2.58.227.json`: `identity.code=verified_deployed`, `deployed_sha=c8cf54c1a`, `previous_sha=1cc019ad5/2.58.226`, `dirty=false`, health local/public 200 `2.58.227`, `schema_post.user_version=48`, `schema_migrations_rows_sha256 pre==post`, `preservation.pre_equal_post=true` (548/3/192/190), `capacity_probe.live_precedence_enabled=true`; LVS-флаги в кандидате default `True` (`MODEL_CAPACITY_RESOLVER_ENABLED`, `SUMMARY_CAPACITY_LIVE_PRECEDENCE_ENABLED`) |
| `LVS-EXEC-07` | QA не переложен на владельца | в карте нет `verification_tier=owner_optional`; у 32 RFL `postrelease_wait.owner` = "DevOps (исполнение), Reviewer (verdict)" — агенты, не владелец |
| `LVS-EXEC-08` | durable-очередь не перекроена | карта: `queue_position=1`, `priority=P0`, `blocked_by=[]`; дубля эпика нет |
| `LVS-BASE-01` | recon не переписан, `ea9f760f` — предок | `git merge-base --is-ancestor ea9f760f c8cf54c1a` = exit 0; diff recon-артефакта пусто |
| `LVS-BASE-02` | артефакты 2.58.213 не переписаны | `git diff 2b00ad03..c8cf54c1a -- plans/features/mod-acl-ux-01/evidence/m4a/deploy-2.58.213.md plans/features/mod-acl-ux-01/evidence/release-2.58.213/binding-2026-11-17.md` пусто |
| `LVS-OUT-04` | close-out таблица собрана | сверил ключевые числа binding §5.1: `model_capacity.py` **+72/-19** (`git diff --numstat`: 72/19) — совпадает; deployed `c8cf54c1a`/2.58.227; RED 2 failed/5 passed воспроизведён delta review; GREEN 7/7 воспроизведён мной (в составе batch A) |

Ограничение addendum: `EXEC-06` опирается на deploy-артефакт DevOps (SSH/production я не выполнял и не должен был); это re-approval evidence, а не моя собственная прод-проверка.

## 5. Независимое исполнение: команды и результаты

Checkout: `...worktrees/c742e4de9e92c489/llm-vision-scheduler-p0-09bee2fc3ea3-a2bf0286` @ `c8cf54c1a`, tracked clean.
База сравнения: `...release-p0-hc-2-58-226-c7ff08520e12-3b02cfca` @ `1cc019ad5`, tracked clean.
Интерпретатор: `C:/Code/Python/adminbot/.venv/Scripts/python.exe` (3.12.0), `PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`.

| # | Команда (cwd = соответствующий checkout) | Результат |
|---|---|---|
| R1 | `pytest tests/test_p0_l1_model_switch.py tests/test_asap7_direct_l1.py tests/test_llm_client.py tests/test_direct_l1_l1d_contract.py tests/test_lvs_l1_discovery_partial.py tests/test_capacity_resolver_asap31.py tests/test_capacity_nanogpt_asap32.py tests/test_direct_l1_corrective_r1.py tests/test_summary_capacity_asap41.py tests/test_summary_l1_clusterizer.py -q` | **405 passed, 1 failed** (68.46 s); failed = `test_direct_l1_corrective_r1.py::test_build_l1_context_bot_replies_caps_and_limit` |
| R2 | `pytest tests/test_media_download.py tests/test_p0_vision_download_transport.py tests/test_vision_adapt.py tests/test_er08_limits_context.py tests/test_p0_llm_transport_258206.py tests/test_llm_completion_metadata_ur18.py tests/test_mem_time_l1_scope.py tests/test_direct_context_capacity_asap3.py tests/test_capacity_stage_d_smart.py -q` | **213 passed, 38 skipped, 1 failed** (20.26 s); failed = `test_p0_llm_transport_258206.py::TestAdminContract::test_llm_guard_is_visible_policy_group` |
| R3 | `pytest tests/test_p0_l1_model_switch.py -v` | **49 passed**; все node ID, цитируемые 17 строками, зелёные |
| R4 | `pytest tests/test_llm_client.py -q` / `test_asap7_direct_l1.py` / `test_direct_l1_l1d_contract.py` | **116** / **37** / **15** passed; матрица вместе **168 passed** |
| R5 | `pytest tests/test_media_download.py -q` / `test_p0_vision_download_transport.py` / `test_vision_adapt.py` | **19** / **29** passed; **5 passed, 38 skipped** (нет PIL) |
| R6 | те же два падающих файла на базе `1cc019ad5` | `test_direct_l1_corrective_r1.py`: **1 failed, 11 passed**; `test_p0_llm_transport_258206.py`: **1 failed, 31 passed** — те же node ID, падение идентично базе |
| R7 | собственные probe (Appendix A, 8 сценариев, без сети/LLM/БД) | **8 passed** |
| R8 | `git diff --name-status/--numstat/--stat 2b00ad03..c8cf54c1a -- services config handlers web database.py migrations prompts tests` | 33 файла, +9555/-1374; `llm_client.py`/`mca_vision.py`/5 тест-файлов отсутствуют в diff |
| R9 | AST-инвентарь функций (`ast` + `git show <rev>:path`) для `direct_chat_service.py`, `direct_l1.py`, `model_capacity.py`, `media_download.py` | `_l1_tool_subset` и др. идентичны; изменённые функции перечислены в §2 |
| R10 | `git grep -i glm c8cf54c1a -- ...`; `git merge-base --is-ancestor ea9f760f c8cf54c1a`; `git diff ... -- <BASE-02 files>` | 9 строк — 2 exact-registry + 7 комментариев; ancestry exit 0; diff пусто |

Дискриминация (проверял утверждения, не только зелёный прогон):
- `test_no_universal_15s_and_512` падал бы при возврате дефолтов (`is None` — строгая проверка отсутствия локального дефолта).
- `test_route_inherits_transport_and_plan_budget` фиксирует конкретные 180/360 и `2048 <= max_output <= 8192`.
- `test_dedicated_key_never_crosses_endpoint` проверяет `key_slot="none"`/`usable=False` для чужого endpoint и `usable=True` для того же.
- `test_reasoning_is_never_the_answer`/`test_generate_rejects_reasoning_only_with_reason` проверяют класс и отсутствие content, а не факт вызова.
- `mutations.json`: 7 мутаций убивают конкретные тесты (M1 restore-15s, M2 restore-512, M3 blind-retry, M4 cross-keys, M5 reasoning-as-content, M6 raw-choices, M7 ignore-output-field).
- Мои probe-мутации: обнуление `L1_REASONING_RESERVE_TOKENS` меняет бюджет ровно на резерв; `history_range_note=""` даёт пакет, идентичный пакету без секции.

## 6. Гейты (глобальный `requirements_gate.py`, тот же, что в `gates-2026-11-21.txt`)

Тул: `C:/Users/main/.config/opencode/tools/requirements_gate.py`, карта `plans/features/llm-vision-scheduler-p0/requirements-map.json`, `--candidate c8cf54c1ad92e8039928c531efe70efe141704bd --repo .`.

Измерено сейчас (карта не менялась):

| Stage | Slice | errors | Состав |
|---|---|---:|---|
| plan | — | 0 | — |
| review | L1 | **37** | 35 `no evidence bound` (19 RFL + 16 REVIEW) + 2 PENDING status |
| review | VIS | **8** | 7 RFL + 1 REVIEW (EXEC-05) |
| review | SCH | **6** | 6 RFL |
| deploy | L1 | **49** | 35 no-evidence + 12 `missing candidate-bound independent Reviewer approval` + 2 PENDING |
| deploy | VIS | **9** | 8 no-evidence + 1 approval (VIS-04) |
| deploy | SCH | **6** | 6 RFL |

Проекция **после** того, как PM/Orchestrator внесёт этот артефакт как candidate-bound review-evidence (verdict `Approved`, `reviewer_role: Reviewer`) и переведёт 16 строк в VERIFIED. Это вычисление по правилам гейта, **не** измеренный вывод:

| Stage | Slice | errors (проекция) | Остаток |
|---|---|---:|---|
| review | L1 | 22 | 19 RFL + L1-01 + 2 PENDING |
| review | VIS | 7 | 7 RFL |
| review | SCH | 6 | 6 RFL |
| deploy | L1 | 21 | 19 RFL + 2 PENDING; approval-ошибок 0 |
| deploy | VIS | 7 | 7 RFL |
| deploy | SCH | 6 | 6 RFL |
| release | L1 / VIS / SCH | 22 / 7 / 6 | release допускает только VERIFIED; RFL/PENDING не поднимаются этим addendum |

Красный `release` — корректное состояние: 32 RFL ждут реальных событий (402 — внешний), 2 PENDING (`EXEC-09` cleanup, `OUT-05` агрегатный критерий). Никакой "зелёный" здесь не форсировался; карта и `progress_scope.json` не редактировались.


## 7. Findings

Все находки — с воспроизведением. Ни одна не блокирует текущий candidate и не входит в acceptance 17 строк; блокирующих IN_SCOPE findings нет.

### LVS-RV227-N01 — BACKLOG_ONLY (test hygiene, pre-existing)

`tests/test_direct_l1_corrective_r1.py::test_build_l1_context_bot_replies_caps_and_limit` падает на `c8cf54c1a` и на базе `1cc019ad5` одинаково.
Ожидалось (тест): каждая строка секции `ОТВЕТЫ БОТА` <= `L1_REPLY_BLOCK_CHARS` (400). Фактически: строки не режутся поштучно.
Причина — осознанное продуктовое решение **SXR-C3-02** (`services/direct_l1.py:2332-2334`): "400-символьный срез терял предмет возражения; полный текст сжимает `_cap_context` по реальному бюджету"; код в этой части не менялся с `75ea8ff21b` (2026-11-14, предок `2b00ad03`), тест-файл в diff `2b00ad03..c8cf54c1a` отсутствует. Значит тест устарел относительно решения, а не продукт сломан кандидатом.
Repro: `pytest tests/test_direct_l1_corrective_r1.py -q` -> 1 failed, 11 passed (и на `c8cf54c1a`, и на `1cc019ad5`).
Disposition: обновить/удалить устаревшее утверждение владельцу слайса L1 (SXR-решение сильнее); не блокирует привязку.

### LVS-RV227-N02 — BACKLOG_ONLY (post-2.58.215 UI regression, вне LVS)

`tests/test_p0_llm_transport_258206.py::TestAdminContract::test_llm_guard_is_visible_policy_group` падает: ожидается `app.js` порядок `prov_policy` раньше `prov_text`.
Факт: `2b00ad03` — `policy=57383 < text=57465` (проходит); `1cc019ad5` и `c8cf54c1a` — `policy=62938 > text=62417` (падает). Тест-файл байт-идентичен, `web/app.js` менялся релизами 2.58.216-2.58.226 (M4B/QRNG), не 2.58.227.
Repro: `pytest tests/test_p0_llm_transport_258206.py -q` -> 1 failed, 31 passed на базе; 1 failed/213 passed в batch B на кандидате.
Disposition: BACKLOG для UI-слайса (вернуть порядок либо обновить контракт теста). К acceptance LVS-L1-15 (timeout) отношения не имеет.

### LVS-RV227-N03 — BACKLOG_ONLY (docs accuracy)

Числа в `binding-2026-11-21.md` §3.2 для `LVS-L1-22`: "test_llm_client 168 (в составе 339 mandatory)". Мой прогон: `tests/test_llm_client.py` = **116 passed**; **168** — это матрица трёх файлов (116+37+15). Кроме того, "mandatory 10 файлов 339 passed" не воспроизводится: мой сопоставимый superset (те же 10 имён + `test_direct_l1_corrective_r1.py`) даёт 406 тестов -> 405 passed + 1 pre-existing (N01). Состав "mandatory 10" в артефакте не зафиксирован, поэтому 339 не проверяемо.
Влияние: только точность evidence; выводы строк L1-22/L1-34 не меняются (116/168/49 — зелёные). Рекомендация: поправить формулировку при следующем docs-коммите.

### LVS-RV227-N04 — PROCESS (статус L1-01)

`LVS-L1-01` имеет `live_required=true`, `live_when=preprod`, `expected_evidence=["live"]`, но фактический остаток — внешний 402. Статус REVIEW маскирует природу блокировки. Рекомендация: `READY_FOR_LIVE` + `live_when=postdeploy` + `postrelease_wait` (как `LVS-OUT-01`) — решение PM/Orchestrator, здесь не применялось.

### LVS-RV227-O01 — observation, действий не требует

P0-CORRECTIVE HC-COV (2.58.216) добавил в L1-путь: (a) аддитивную защищённую секцию `ОХВАТ ПЕРИОДА` в `build_l1_context` (появляется только при активном `time_range`; без неё пакет байт-идентичен — probe P8); (b) детерминированное добавление `chat_history` плану reply-хода с активным диапазоном (`_force_history_range_plan`). Это намеренное поведение другого слайса, acceptance 17 строк не нарушает; `silent`/`react`/`clarify` не форсируются (probe P4).

## 8. Шаблон привязки для PM/Orchestrator

Карта **не** редактировалась. Чтобы гейт увидел approval, PM добавляет в `evidence` каждой из 29 строк (16 moved + 13 addendum) один entry такого вида (общий шаблон, `observation` — per-row из таблицы ниже):

```json
{
  "ref": "Reviewer addendum 2.58.227 (candidate-bound re-review)",
  "type": "review",
  "artifact_path": "plans/features/llm-vision-scheduler-p0/evidence/release-2.58.227/review-addendum-2026-11-21.md",
  "artifact_sha256": "<sha256 файла после коммита>",
  "candidate_commit": "c8cf54c1ad92e8039928c531efe70efe141704bd",
  "reviewer_role": "Reviewer",
  "review_session": "ses_e029fd23affe4U0d2mfB65wmdd",
  "verdict": "Approved",
  "verdict_exact": "Approved (candidate-bound row acceptance, addendum 2026-11-21)",
  "verdict_scope": "Per-row acceptance on c8cf54c1a; not a release/delivery approval",
  "recorded_by": "PM transcription of Reviewer addendum §3/§4",
  "observation": "<per-row>"
}
```

`artifact_sha256` считается по закоммиченному файлу: `python -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" <path>`.
`verdict` обязан быть из `APPROVALS` гейта (`Approved` / `Approved for controlled deployment` / ...); `APPROVED_FOR_DEPLOY` из delta review в это множество не входит, поэтому нужен отдельный entry.
Для `LVS-L1-01` entry **не добавлять** — строка остаётся REVIEW (или переводится в RFL по N04).

Per-row `observation` (готово к вставке):

```json
{
  "LVS-L1-11": "Deployed c8cf54c1a: route/key-slot код байт-идентичен 2.58.215; test_dedicated_key_never_crosses_endpoint и test_dedicated_without_key_skips_leg_never_leaks_key PASS; probe P6: чужой endpoint без ключа -> key_slot=none/usable=false.",
  "LVS-L1-12": "Deployed c8cf54c1a: l1_timeout_seconds()/l1_max_output_tokens() по умолчанию None; тесты no_universal_15s_and_512, route_inherits_transport_and_plan_budget, turn_source_has_no_local_15_second_wait, deadline_follows_transport_policy_not_15s PASS; в L1-пути нет 15 s/512.",
  "LVS-L1-14": "Deployed c8cf54c1a: l1_plan_output_budget = 2048+2048+512=4608, потолок 8192 и max_output модели; owner_limit приоритетен; мутация reserve->0 даёт 2560; тесты output_budget_reasoning_and_ceiling и adjacent PASS.",
  "LVS-L1-15": "Deployed c8cf54c1a: deadline/timeout из transport-политики (180/360), отдельный per-attempt; dedicated-нога и provider fallback проверены тестами; локального wait(15) нет.",
  "LVS-L1-16": "Deployed c8cf54c1a: 1M остаётся estimated_unknown/window_verified=false; incompatible-param repair на том же маршруте; модель не подменяется; тесты capability/context_budget + probe P2/P3.",
  "LVS-L1-17": "Deployed c8cf54c1a: computed=effective=sent выводится из L1RouteSnapshot; max_output_tokens_sent читает фактически отправленный body; TestOutputFieldContract (3) и route-budget тесты PASS.",
  "LVS-L1-18": "Deployed c8cf54c1a: llm_client.py байт-идентичен; единственный нормализатор classify_chat_response; consumer-матрица 168 passed (116+37+15).",
  "LVS-L1-19": "Deployed c8cf54c1a: test_content_shapes PASS; probe P5: content-parts -> только текстовые части, пробельная строка -> empty, null -> явный kind; падений нет.",
  "LVS-L1-20": "Deployed c8cf54c1a: reasoning никогда не content; reasoning-only/length -> truncated_reasoning; repair-prompt не несёт reasoning; тесты normalizer/consumer/retry PASS.",
  "LVS-L1-21": "Deployed c8cf54c1a: tool_calls классифицируются отдельно (kind=tool_calls), content=null не выдаётся за provider_error, для L1-плана не валиден; TestRawChoicesShapes 5 форм PASS.",
  "LVS-L1-23": "Deployed c8cf54c1a: classify_llm_failure даёт rate_limit/auth/incompatible/bad_request/context_overflow/server_error/timeout/deadline/cancelled/bad_response/transport/no_key; usage разделяет completion/reasoning; тесты taxonomy/shapes/UR18 PASS.",
  "LVS-L1-25": "Deployed c8cf54c1a: next_l1_correction выбирает коррекцию по первопричине (budget/output_field/drop_temperature/json-repair), слепой повтор запрещён; attempt ceiling тест PASS.",
  "LVS-L1-26": "Deployed c8cf54c1a: L1_MAX_CALLS_PER_LEG=3; transport/provider классы не ретраятся локально; dedicated-failure -> provider fallback; ownership map в implementation.md не переписан.",
  "LVS-L1-27": "Deployed c8cf54c1a: test_asap7_direct_l1.py (byte-identical) 37 passed; silent/react/reply и гейты сохранены; HC-COV force не трогает silent/react/clarify (probe P4).",
  "LVS-L1-33": "Deployed c8cf54c1a: unknown -> 1M estimated_unknown; record_proven_limit(200k) -> proven_limit/verified; hot override 64000 остаётся developer_override; 1M не жёсткий лимит; тесты + probe P2/P3/P7.",
  "LVS-EXEC-05": "Deployed c8cf54c1a: follow_redirects=False на getFile и файле, TLS не ослаблен, traversal guard _is_within_root, size/empty checks, R17 token-safe логи; media 19 + vision transport 29 passed; новый streaming-адаптер покрыт тестами.",
  "LVS-L1-06": "Deployed c8cf54c1a: git grep -i glm даёт только комментарии и exact registry (glm-4/glm4), ветвления по имени модели и второго resolver нет.",
  "LVS-L1-22": "Deployed c8cf54c1a: llm_client.py байт-идентичен; provider_error/no_choices/invalid_payload и HTTP-200-error не success; test_llm_client.py 116 passed, tool_calls/http200 тест PASS.",
  "LVS-L1-30": "Deployed c8cf54c1a: RED->GREEN артефакты и mutations.json не переписаны (diff пусто); 7 мутаций убиты; test_p0_l1_model_switch.py 49 passed; отсутствие 15 s/512 перепроверено грепом.",
  "LVS-L1-34": "Deployed c8cf54c1a: три тест-файла байт-идентичны; матрица main+dedicated 168 passed (116+37+15).",
  "LVS-VIS-04": "Deployed c8cf54c1a: mca_vision.py и test_vision_adapt.py байт-идентичны; прогон 5 passed/38 skipped (в venv нет PIL.Image) - ограничение окружения, не продукта.",
  "LVS-EXEC-01": "Deployed c8cf54c1a: delta 2.58.227 = model_capacity.py + settings.py (версия + QRNG-дефолт); второго resolver/download/observability нет.",
  "LVS-EXEC-03": "Deployed c8cf54c1a: arch-audit не переписан; caps имеют источник (contract 2048/ceiling 8192/reserve 2048/max_output модели; MAX_CALLS 3; transport 180/360); новые произвольные универсальные цифры не введены.",
  "LVS-EXEC-06": "Deployed c8cf54c1a: deploy-2.58.227.json - verified_deployed, health 200 local/public, schema 48/DDL 0, PG digests pre==post, .env unchanged; LVS-флаги default true, не OFF/SHADOW; capacity probe live_precedence_enabled=true. Проверено по артефакту DevOps, не по SSH.",
  "LVS-EXEC-07": "Deployed c8cf54c1a: owner_optional строк нет; postrelease_wait.owner = DevOps/Reviewer (агенты); владельцу обязательных проверок не назначено.",
  "LVS-EXEC-08": "Deployed c8cf54c1a: карта - queue_position 1, priority P0, blocked_by []; дубля эпика нет, соседние эпики не переписаны.",
  "LVS-BASE-01": "Deployed c8cf54c1a: recon 2026-11-17 не переписан (diff пусто); ea9f760f - предок c8cf54c1a (merge-base --is-ancestor exit 0); 34c25d09 остаётся историческим.",
  "LVS-BASE-02": "Deployed c8cf54c1a: deploy-2.58.213.md и binding-2026-11-17.md не менялись (git diff пусто).",
  "LVS-OUT-04": "Deployed c8cf54c1a: close-out binding §5.1 сверен - model_capacity.py +72/-19 (numstat), RED 2 failed/5 passed, GREEN 7/7, commit 77d863e->ef204bb83->c8cf54c1a, deployed c8cf54c1a/2.58.227, residual 402/N01/N02/DR-N01/DR-N02."
}
```

## 9. Ограничения

1. Не выполнялись SSH, production, БД и реальные LLM/provider-вызовы; effective production configuration проверена только по deploy-артефакту DevOps (`EXEC-06`), не мной напрямую.
2. `402 insufficient_balance` — внешнее ограничение: `LVS-L1-01` и все live-строки остаются без реального вызова; pass не заявляется.
3. `PIL.Image` отсутствует в локальном venv: `LVS-VIS-04` 38 тестов skipped; содержательное доказательство — байт-идентичность + исторический RED-probe.
4. Проверялась только LVS-поверхность за 2b00ad03..c8cf54c1a; остальные изменения 2.58.216-2.58.226 (voice, P0-HC, M4B, QRNG) не аудировались и не входят в acceptance 17 строк.
5. `master` в этом planning-checkout содержит другую (старую) продуктовую линию (APP_VERSION 2.58.111); все проверки кода сделаны на release-worktree `c8cf54c1a`, не на `master`.
6. Проекции гейтов в §6 — вычисление по правилам инструмента, а не измерение; карта не менялась, поэтому измеренные числа остаются 37/8/6/49/9/6.
7. Найдены два pre-existing падения тестов (N01/N02); они не блокируют candidate, но означают, что "весь L1-набор зелёный" утверждать нельзя.

## 10. Housekeeping

Временные probe-файлы и diff-выгрузки создавались в `WorkspaceData/temp/.../opencode/lvs-rereview/` и удалены после формирования артефакта; worktree кандидата и базы не изменялись (tracked clean). Продукт, тесты, карта, `progress_scope.json` и `workflow_state.md` не редактировались.

## Appendix A. Исходник probe (8 сценариев, выполнен на `c8cf54c1a`)

```python
# -*- coding: utf-8 -*-
"""Independent, candidate-bound probes for LVS L1 rows on c8cf54c1a.
No network, no provider, no DB writes, no LLM calls.
"""
from __future__ import annotations

import asyncio

import pytest

import services.model_capacity as mc
from services import direct_l1 as l1
from services import llm_client as llm
from services import direct_chat_service as dcs

NANO = "https://nano-gpt.com/api/v1"


class _Cap:
    def __init__(self, *, supports_reasoning=None, max_output=None):
        self.supports_reasoning = supports_reasoning
        self.max_output = max_output


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    async def _none(url, *, headers=None):
        return None
    monkeypatch.setattr(mc, "_http_get_json", _none)
    mc.invalidate_capacity_cache()
    mc._WINDOW_CACHE.clear()
    mc._WARNED_UNKNOWN.clear()
    mc.clear_proven_limits()
    from services import hot_config as hot
    prev = hot.get_config_cache()
    hot.set_config_cache(None)
    try:
        yield
    finally:
        hot.set_config_cache(prev)
        mc.invalidate_capacity_cache()
        mc._WINDOW_CACHE.clear()
        mc._WARNED_UNKNOWN.clear()
        mc.clear_proven_limits()


def test_p1_output_budget_and_reserve(monkeypatch):
    got = l1.l1_plan_output_budget(_Cap(supports_reasoning=True))
    assert got == (4608, 2048, l1.OUTPUT_SOURCE_CAPABILITY), got
    assert got[0] > 512
    monkeypatch.setattr(l1, "L1_REASONING_RESERVE_TOKENS", 0)
    got0 = l1.l1_plan_output_budget(_Cap(supports_reasoning=True))
    assert got0 == (2560, 0, l1.OUTPUT_SOURCE_CONTRACT), got0
    monkeypatch.setattr(l1, "L1_REASONING_RESERVE_TOKENS", 2048)
    capped = l1.l1_plan_output_budget(_Cap(supports_reasoning=True, max_output=4096))
    assert capped[0] == 4096, capped
    owner = l1.l1_plan_output_budget(_Cap(supports_reasoning=True), owner_limit=700)
    assert owner == (700, 0, l1.OUTPUT_SOURCE_OWNER), owner


@pytest.mark.asyncio
async def test_p2_unknown_model_route():
    slot = l1.L1ModelSlot(base_url=NANO, model="vendor/never-seen",
                          api_key="k", dedicated=True)
    route = await l1.resolve_l1_route(slot)
    assert route.usable is True
    assert route.model == "vendor/never-seen"
    assert route.context_window == 1_000_000
    assert route.context_source == mc.SOURCE_ESTIMATED_UNKNOWN
    assert route.window_estimated is True
    assert route.window_confidence == mc.CONFIDENCE_ESTIMATED
    assert route.timeout_seconds != 15.0 and route.timeout_seconds >= 60.0
    assert route.max_output_tokens > 1024
    assert route.max_output_tokens < 1_000_000


@pytest.mark.asyncio
async def test_p3_proven_limit():
    cap = await mc.resolve_model_capability(NANO, "vendor/never-seen")
    assert cap.context_window == 1_000_000 and cap.window_verified is False
    mc.record_proven_limit(NANO, "vendor/never-seen", 200_000, reason="independent_probe")
    cap2 = await mc.resolve_model_capability(NANO, "vendor/never-seen")
    assert cap2.context_window == 200_000, cap2.context_window
    assert cap2.source == mc.SOURCE_PROVEN_LIMIT, cap2.source
    assert cap2.window_verified is True
    assert cap2.estimated is False
    assert cap2.confidence == mc.CONFIDENCE_VERIFIED


def test_p4_force_history_range():
    schemas = ({"type": "function",
                "function": {"name": "get_recent_history"}},)
    forced, did = dcs._force_history_range_plan(l1.L1Plan(action="reply"), schemas)
    assert did is True
    assert "chat_history" in forced.capabilities_needed
    assert forced.execution_mode == l1.derive_execution_mode(
        forced.capabilities_needed)
    for action in ("silent", "react", "clarify"):
        plan = l1.L1Plan(action=action)
        out, did = dcs._force_history_range_plan(plan, schemas)
        assert did is False and out is plan, action
    plan = l1.L1Plan(action="reply", needs_clarification=True)
    out, did = dcs._force_history_range_plan(plan, schemas)
    assert did is False and out is plan
    out, did = dcs._force_history_range_plan(l1.L1Plan(action="reply"), ())
    assert did is False
    plan = l1.L1Plan(action="reply", capabilities_needed=("chat_history",))
    out, did = dcs._force_history_range_plan(plan, schemas)
    assert did is False and out is plan


def test_p5_normalizer():
    tool = {"choices": [{"message": {"content": None,
                                     "tool_calls": [{"id": "1", "function": {
                                         "name": "get_recent_history",
                                         "arguments": "{}"}}]},
                         "finish_reason": "tool_calls"}]}
    r = llm.classify_chat_response(tool)
    assert r.kind == llm.RESPONSE_KIND_TOOL_CALLS, r.kind
    assert r.content is None and len(r.tool_calls) == 1
    reasoning = {"choices": [{"message": {"content": None,
                                          "reasoning_content": "thinking"},
                              "finish_reason": "length"}]}
    r2 = llm.classify_chat_response(reasoning)
    assert r2.kind == llm.RESPONSE_KIND_TRUNCATED_REASONING, r2.kind
    assert r2.content is None and r2.reasoning_only is True
    parts = {"choices": [{"message": {"content": [
        {"type": "text", "text": "plan"}, {"type": "image_url", "image_url": {}}]},
        "finish_reason": "stop"}]}
    r3 = llm.classify_chat_response(parts)
    assert r3.kind == llm.RESPONSE_KIND_TEXT and r3.content == "plan", (r3.kind, r3.content)
    empty = {"choices": [{"message": {"content": "   "}, "finish_reason": "stop"}]}
    assert llm.classify_chat_response(empty).kind == llm.RESPONSE_KIND_EMPTY



class _Cat:
    def __init__(self, data):
        self._d = data
    def get(self, key, default=None):
        return self._d.get(key, default)


def test_p6_dedicated_key_never_crosses_endpoint():
    """L1-11: partial dedicated config never borrows another endpoint key."""
    hot = {
        "models.llm_base_url": "https://main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "sk-main",
        "models.direct_l1_base_url": "https://other.example/v1",
        "models.direct_l1_model_name": "l1-model",
        "keys.direct_l1_api_key": "",
    }
    slot = l1.resolve_l1_model(hot_get=lambda k, d=None: hot.get(k, d))
    assert slot.dedicated is True and slot.api_key == ""
    route = asyncio.run(l1.resolve_l1_route(slot))
    assert route.key_slot == "none" and route.usable is False, (route.key_slot, route.usable)
    same_hot = dict(hot, **{"models.direct_l1_base_url": "https://main.example/v1"})
    same = l1.resolve_l1_model(hot_get=lambda k, d=None: same_hot.get(k, d))
    assert same.api_key == "sk-main"
    assert asyncio.run(l1.resolve_l1_route(same)).usable is True


@pytest.mark.asyncio
async def test_p7_saved_window_override_not_overwritten():
    """L1-33: сохранённый ручной override окна остаётся effective и виден."""
    from services import hot_config as hot
    hot.set_config_cache(_Cat({"models.chat_context_window_override": 64000}))
    cap = await mc.resolve_model_capability(NANO, "vendor/never-seen")
    assert cap.context_window == 64000, cap.context_window
    assert cap.source == mc.SOURCE_DEVELOPER_OVERRIDE, cap.source
    assert cap.confidence == "override", cap.confidence
    assert cap.window_verified is False      # override is honest, not provider-verified
    assert cap.estimated is False



def test_p8_history_range_note_is_additive_only():
    """HC-COV context section: additive; without the note the L1 package is
    byte-identical (the extra protected name cannot match any section)."""
    base = l1.build_l1_context(query="вопрос о периоде",
                               current_question="вопрос о периоде")
    noted = l1.build_l1_context(query="вопрос о периоде",
                                current_question="вопрос о периоде",
                                history_range_note=l1.HISTORY_RANGE_NOTE)
    assert l1.HISTORY_RANGE_SECTION not in base
    assert l1.HISTORY_RANGE_SECTION in noted
    i = noted.index("[" + l1.HISTORY_RANGE_SECTION + "]")
    j = noted.index("\n\n[", i)
    assert noted.replace(noted[i:j + 2], "") == base
```
