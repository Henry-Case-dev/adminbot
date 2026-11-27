# Delivery review 2026-11-27 — `llm-vision-scheduler-p0` (candidate `c8cf54c1a`, 2.58.227)

Роль: **Reviewer** (независимый). Модель/сессия — см. §0. Дата: **2026-11-27**.
Режим: read-only по продукту, тестам, карте и evidence; записан только этот артефакт. SSH — только read-only команды (identity/journal/systemd status), **без** LLM/provider-вызовов, без записи в БД, без сообщений в Telegram, без деплоя.

Предмет: 33 строки карты, у которых гейт доставки не находил candidate-bound evidence, плюс `LVS-EXEC-09` (нет Reviewer-одобрения) и `LVS-OUT-05` (PENDING). Цель — row-level вердикт на точном `c8cf54c1a` и честная фиксация того, что доказано, а что осталось живым.

## 0. Машинная сводка

```json
{
 "artifact": "plans/features/llm-vision-scheduler-p0/evidence/release-2.58.227/delivery-review-2026-11-27.md",
 "role": "Reviewer",
 "reviewer_role": "Reviewer",
 "session": "SUBAGENT_REVIEWER_LVS_2026_11_27",
 "date": "2026-11-27",
 "reviewed_sha": "c8cf54c1ad92e8039928c531efe70efe141704bd",
 "reviewed_version": "2.58.227",
 "production_at_review": {
  "sha": "9516c912554bb1062f62a63b6689f418c1cb5425",
  "version": "2.58.257"
 },
 "candidate_is_ancestor_of_production": true,
 "rows_reviewed": 35,
 "approved": 22,
 "needs_evidence": 13,
 "blocked": 0,
 "approved_ids": [
  "LVS-L1-01",
  "LVS-L1-02",
  "LVS-L1-03",
  "LVS-L1-04",
  "LVS-L1-05",
  "LVS-L1-13",
  "LVS-L1-24",
  "LVS-L1-28",
  "LVS-L1-29",
  "LVS-L1-31",
  "LVS-L1-35",
  "LVS-L1-37",
  "LVS-L1-38",
  "LVS-EXEC-02",
  "LVS-EXEC-04",
  "LVS-EXEC-09",
  "LVS-VIS-01",
  "LVS-VIS-02",
  "LVS-VIS-03",
  "LVS-VIS-05",
  "LVS-VIS-06",
  "LVS-SCH-03"
 ],
 "needs_evidence_ids": [
  "LVS-L1-09",
  "LVS-L1-32",
  "LVS-L1-36",
  "LVS-L1-39",
  "LVS-OUT-01",
  "LVS-OUT-02",
  "LVS-OUT-03",
  "LVS-OUT-05",
  "LVS-VIS-07",
  "LVS-SCH-01",
  "LVS-SCH-02",
  "LVS-SCH-04",
  "LVS-SCH-05"
 ],
 "reuse_on_metadata": false,
 "reuse_reason": "642fa3cd..c8cf54c1a = 565 files (+72215/-2453), включая ~30 продуктовых модулей; metadata-only descendant ложен",
 "verdict": "ROW_LEVEL_APPROVED_WITH_OPEN_LIVE_LEGS",
 "verdict_meaning": "APPROVED = инженерный контракт строки подтверждён на c8cf54c1a и живая нога либо доказана на текущей линии (2.58.257), либо является честно отложенным agent-owned наблюдением. Это НЕ release/VERIFIED и НЕ закрытие задачи: LVS-OUT-05 и 12 строк остаются открытыми.",
 "gates_reproduced": {
  "delivery_errors": 35,
  "rows_without_candidate_evidence": 32,
  "exec09_approval_missing": 1,
  "out05_pending": 1
 },
 "independent_runs": {
  "pytest_l1_5_files_c8cf54c1a": "269 passed in 25.84s",
  "mutation_m5_ignore_route_output_field": "killed (test_turn_passes_route_field_to_main_leg failed)",
  "mutation_m6_restore_15s_default": "killed (test_no_universal_15s_and_512 failed)",
  "prod_readonly_journal": "L1_PLAN 7d: 39 reply/39 success; LLM OK 7d: 1565 chat + 426 embed; 402: 0",
  "prod_readonly_scheduler": "7 APScheduler 'was missed' at 2026-11-27T02:32:16Z"
 },
 "findings": [
  "LVS-DR27-F01",
  "LVS-DR27-F02",
  "LVS-DR27-F03",
  "LVS-DR27-F04"
 ],
 "not_executed": [
  "real L1 call on demand",
  "model switch",
  "Telegram media asset",
  "DB/slot_claims reads",
  "deploy"
 ],
 "artifact_sha256": "<sha256 of this file after commit; a file cannot embed its own digest - PM computes it: python -c \"import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())\" <path>>"
}
```

## 1. Почему старые одобрения не перепривязываются механически

Одобрения 16 строк привязаны к `642fa3cd` (2.58.215). `requirements_gate.metadata_only_descendant` требует, чтобы весь диапазон состоял из `plans/features/**/evidence/*.md|json` с режимами 100644. Фактически:

- `git diff --stat 642fa3cd..c8cf54c1a` = **565 files, +72215/−2453**;
- среди них продуктовые `services/direct_chat_service.py` (+1433), `services/media_download.py` (+419), `services/direct_l1.py`, `services/llm_client`-потребители, `web/app.js`, `tests/*`;
- `services/model_capacity.py` (+72/−19) — лишь один файл этого диапазона (утверждение PM верно, но неполно).

Следствие: `reuse_on_metadata=false` для всех строк; перепривязка старых записей запрещена. Ниже — независимое подтверждение на самом `c8cf54c1a`, а не транскрипция прежних вердиктов.

## 2. Правило вердикта

- **APPROVED** — инженерный контракт строки проверен на `c8cf54c1a` (код + дискриминирующие тесты) и либо живая нога доказана реальными production-фактами текущей линии, либо остаток является внешним наблюдением, которое нельзя выполнить в read-only ревью. Живая нога при этом **не** объявляется candidate-bound: строка остаётся `READY_FOR_LIVE`.
- **NEEDS_EVIDENCE** — acceptance содержит действие/артефакт, который ещё не выполнен или не собран (живой вызов, измерение, close-out), либо live-часть наблюдалась не полностью. Одобрение не выдаётся.
- **BLOCKED** — не применимо: ни одна строка не заблокирована внешним отказом (402 снят, провайдер отвечает 200).

## 3. Собственные прогоны

| # | Команда / действие | Результат |
|---|---|---|
| R1 | `pytest -q tests/test_p0_l1_model_switch.py tests/test_lvs_l1_discovery_partial.py tests/test_direct_l1_l1d_contract.py tests/test_asap7_direct_l1.py tests/test_direct_chat.py` на checkout `c8cf54c1a` | **269 passed** (25.84 s) |
| R2 | `requirements_gate.py check --stage delivery --strict-evidence --candidate c8cf54c1a --deployed-commit c8cf54c1a` | воспроизведено: 35 ошибок (32 «no evidence bound», EXEC-09 approval, OUT-05 PENDING) |
| R3 | мутация M5: `resolve_l1_route` игнорирует `capability.output_token_field` | **убита**: `test_turn_passes_route_field_to_main_leg` FAILED |
| R4 | мутация M6: `l1_timeout_seconds()` возвращает 15 при отсутствии override | **убита**: `test_no_universal_15s_and_512` FAILED |
| R5 | `git merge-base --is-ancestor c8cf54c1a 9516c9125` | exit 0 — кандидат в линии текущего прода |
| R6 | read-only production: `git rev-parse`, `systemctl is-active`, `journalctl` (L1_PLAN/LLM OK/402/missed) | §5 |
| R7 | `git worktree list --porcelain`, `git branch --contains 77d863e`, `workflow_housekeeping inventory` | §4 (EXEC-09) |

После каждой мутации файл восстанавливался побайтово; `git status --porcelain` рабочего дерева — 0 строк.

## 4. Построчные вердикты (35)

`artifact_sha256` для всех строк — один и тот же файл (этот артефакт); он не может содержать собственный хеш, поэтому PM вычисляет его после коммита командой из §0 и подставляет в записи. `contract_sha256` посчитан алгоритмом гейта (`requirements_gate.contract_digest`, строка без `status`/`evidence`).

| Req | Вердикт | contract_sha256 | reuse_on_metadata | Основание |
|---|---|---|---|---|
| `LVS-L1-01` | **APPROVED** | `d39e539711d1d5ee3d3a462f9fed704709056fb6b5ccb63724df8eacc6facbad` | `false` | Реальный маршрут до исходящего вызова зафиксирован на работающей линии: journal `2026-11-27T09:18:39Z` `LLM request OK ... step=l1_planner` + `event=L1_PLAN` (`model=deepseek/deepseek-v4.1-flash-1017-uncensored:thinking`, `provider=nanogpt`, `endpoint_host=nano-gpt.com`, `key_slot=main`, `source=main`, `dedicated`-нога не активна). Код кандидата: `L1RouteSnapshot`/`resolve_l1_route` — один снимок на ногу, dedicated-нога и оба fallback разведены (`TestL1RouteContract`, `TestL1Turn`). |
| `LVS-L1-02` | **APPROVED** | `adc971b8bb1b40f6981778d8e61d67aeab659955f8211101ba58d98e986b098b` | `false` | Тот же live-вызов: точный model ID с namespace/flash/uncensored/routing-суффиксом, класс провайдера `nanogpt`, endpoint host, и источник каждого значения (`timeout_source=pg`, `budget_source=pg`, `window_source=estimated_unknown`, `output_field=max_tokens`, `key_slot=main`). Секретов нет: в событии только `key_slot`/host. `test_event_fields_survive_whitelist` PASS. |
| `LVS-L1-03` | **APPROVED** | `bfce8c5decbd5b391e555524e0c49170068274cef0876c0a2f62a4782474d987` | `false` | Записаны effective окно (`1_000_000`, `estimated_unknown`, confidence `estimated`), output limit `4608`, поле `max_tokens`, способ задания лимита; reasoning/json/tool-calling — tri-state `None` (не подтверждено, НЕ выдумано) из `model_capacity.resolve_model_capability`; `TestCapabilityLayer::test_catalog_capability_fields_tristate` PASS. Подтверждённое и estimated разведены полями `window_verified`/`window_estimated`. |
| `LVS-L1-04` | **APPROVED** | `69d2d6db408cf584a4f3807a518dd8b973a2e2d43576f022f1cbea1b04ddb601` | `false` | Live: per-attempt `180` (`timeout_source=pg`), общий deadline `360`, `attempts=1` при лимите 3, output `4608`, `finish_reason=stop`. Совпадение computed=effective=sent проверено `TestOutputFieldContract::test_client_writes_route_field_and_reports_sent` и `test_turn_passes_route_field_to_main_leg` (payload body, не админка); мутация M5 («игнорировать route.output_field») убивает тест. |
| `LVS-L1-05` | **APPROVED** | `b596f57a0436bbce0b5f179a3ef21a0c49f082255cb0d422f0348d7ec6d9c943` | `false` | Проба/catalog идут существующими механизмами (`resolve_capacity`/каталог-адаптеры), не списком имён: `git grep -i glm` даёт только exact registry/комментарии. Live: `window_estimated=true`, `window_source=estimated_unknown`, `proven_limit=null` — оценка не выдана за подтверждённое; `test_proven_limit_beats_estimate`, `test_unknown_variant_does_not_inherit_family_window` PASS. |
| `LVS-L1-09` | **NEEDS_EVIDENCE** | `75abc5ef1085ef716db785c5f4973e49d5d3e64d54da967052d983324e981168` | `false` | Механизм per-turn снимка есть и одобрен ранее, но acceptance — сам live-переход main-модели без рестарта с проверкой исходящего payload. Управляемая смена модели требует записи owner-настройки (в этом ревью запрещена), поэтому опыт не выполнен. Остаток: 3 перехода + payload model ID + отсутствие старых capability/cache. |
| `LVS-L1-13` | **APPROVED** | `5454b269761d598e2f2e331f178e9f26f24039b19bd9283ab3508fc4d47520a8` | `false` | `l1_timeout_seconds()`/`l1_max_output_tokens()` возвращают `None` без явного значения (код-дефолты 15/512 удалены); сохранённые 15/512 читаются обратно и не перезаписываются (`test_no_universal_15s_and_512` PASS, мутация M6 «вернуть 15» убита). Live 2.58.257: эффективные 180/360 приходят из политики (`timeout_source=pg`), L1-override не задан. |
| `LVS-L1-24` | **APPROVED** | `3d227a4791812a964d626d56d1f71db37ffbabe4bf5bdbb0a23e6a2f591d0c0b` | `false` | Поле output-лимита выбирается по capability маршрута; 4xx «Unsupported parameter: max_tokens» → повтор с `max_completion_tokens`, `failure_mode=compatibility_repaired`, а не тот же payload (`test_incompatible_max_tokens_retries_with_other_field` PASS); неизвестное поле консервативно → `max_tokens`; мутация M5 убита. |
| `LVS-L1-28` | **APPROVED** | `22f0990e36c0dc28039b37240342029ac16726acb8f700fda6da0d6a47c6ce80` | `false` | `resolve_failure_mode` даёт ровно одну категорию; `deterministic_fallback` не считается успехом (`test_failure_mode_one_category`, `test_plain_answer_is_success_not_fallback` PASS). Live: `failure_mode=success` в `L1_PLAN`, отдельная ось от `fallback`. |
| `LVS-L1-29` | **APPROVED** | `951c107ac5af53e8599602c0a5dd690624eef3b103a9b74821af3c78c0aa1a18` | `false` | R17-safe набор в живом событии: model, provider, `endpoint_host`, `key_slot`, finish_reason, output_limit/field, timeout/deadline, attempts, correlation_id; сырого промпта, ключа, полного ответа и reasoning нет. `test_event_fields_survive_whitelist`, `test_r17_secret_not_in_logs` PASS. |
| `LVS-L1-31` | **APPROVED** | `3079f2572a49f00259f39be50dd4c03be0d19f36afbbf3813acde607ae9318b5` | `false` | Контролируемый реальный вызов выбранной модели: HTTP 200, 8428 ms, `finish_reason=stop`, `L1_PLAN action=reply`, `failure_mode=success`, `source=main`, fallback отсутствует. Модель на 2.58.257 — `deepseek/deepseek-v4.1-flash-1017-uncensored:thinking` (выбор владельца); GLM 5.3 в строке историчен и заменён решением владельца, что зафиксировано в её же `postrelease_wait`. |
| `LVS-L1-32` | **NEEDS_EVIDENCE** | `42b59a3afb26a1a1a5c5fd26849c269563c6ca474d1514eb014af094111d30c7` | `false` | Инженерия закрыта (per-turn снимок + capability/cache key), но acceptance — фактическая смена main-модели без рестарта с проверкой payload. Требуется запись owner-настройки; в read-only ревью не выполнялась. Косвенно: PG-модель отличается от env-дефолта и применяется без рестарта (live 09:18), но это не тройное переключение. |
| `LVS-L1-35` | **APPROVED** | `439fd9472c6e72b94ad9f5b416816fa666cc8cbe193c9685d8a42f6abd032bbc` | `false` | План не обрезан: `out=4491` chars при `output_limit=4608`, `finish_reason=stop`; бюджет = контракт 2048 + 25 % + reasoning-reserve 2048, потолок — `max_output` модели и абсолютный 8192 (`test_output_budget_reasoning_and_ceiling`, `test_reasoning_model_gets_budget_above_512` PASS). Формулировка «не завышен необоснованно» подтверждена границами контракта, а не оценкой. |
| `LVS-L1-36` | **NEEDS_EVIDENCE** | `90bff5a33d69c7e3ab7c15585a17d348b39115e569a0d5864b6ec804dfcba4de` | `false` | Live 7 дней: 39 `L1_PLAN`, все `action=reply`, ни одного `react`/`silent`/forced; валидный ответ без provider-fallback подтверждён (`failure_mode=success`), но остальные два действия на реальном трафике не наблюдались. Тесты покрывают все три; live-часть — нет. |
| `LVS-L1-37` | **APPROVED** | `837b17ef361ab56503d3ae3295434703ce330c8571d0d9692d2e704c6d2806cb` | `false` | Системная метрика/событие несут `failure_mode`, `finish_reason`, `attempts`, output-limit и реальные deadline; сверка одного run (`09:18:39`) события `L1_PLAN` с `LLM request OK` даёт согласованные model/step/latency/timeout. `test_plan_meta_carries_outcome_fields` PASS. |
| `LVS-L1-38` | **APPROVED** | `c0d45c6012a1f10ed43ed9629fc1a04f2478997aa63420d1edfa8b05672ad696` | `false` | Реальный вызов выбранного маршрута выполнен на production-провайдере (не заглушка и не deterministic fallback): 39 успешных `L1_PLAN` за 7 дней, 1565 успешных chat-вызовов модели, 0 строк 402. Локальные/контрактные проверки тоже выполнены (269 тестов на кандидате). |
| `LVS-L1-39` | **NEEDS_EVIDENCE** | `c697ebb2acfc7f444ab2514a142f0653c7402be2c421b50ced08ee7bdbb64ba0` | `false` | Нормальный plan и отдельная деградация реализованы (`resolve_failure_mode`, deterministic fallback ≠ success), успешный reply на реальном ответе подтверждён. Но acceptance требует все три действия (reply/react/silent) на валидном реальном ответе; 39/39 — reply, `silent`/`react` live не наблюдались. |
| `LVS-EXEC-02` | **APPROVED** | `cc65ded977fb36e703370614529e379f0c5cab3a9780fdd0d0bbf8d50888681e` | `false` | Выбор владельца не подменён: текущая модель и endpoint — решение владельца (deepseek ...:thinking), L1-дельта кандидата не трогает model/base/ключи/промпты/флаги (`git diff 1cc019ad5..c8cf54c1a -- services config handlers web prompts`: только `model_capacity.py`, тесты и `settings.py` версия/QRNG-дефолт); L1-флаги по умолчанию включены. |
| `LVS-EXEC-04` | **APPROVED** | `da0585512ef27f298683cf349d1bee6160946d83df394312409d61f44c3f9315` | `false` | Виды успеха разведены: шесть категорий `failure_mode`, `deterministic_fallback` не success; пустой HTTP 200 классифицируется как `bad_response`/`LLMBadResponseError`, а не успех (`classify_chat_response`, `TestResponseNormalizer`); в карте нет VERIFIED, опирающихся на пустой 200, scheduled retry или clean healthz. |
| `LVS-EXEC-09` | **APPROVED** | `41c532d84c601be92c456d123dba95fa4e5c1e8e19333bc5b18959f59bb7eb24` | `false` | Очистка проверена на текущем состоянии, а не по прежнему тексту: `git worktree list` не содержит LVS-лейнов (`fix/lvs-l1-discovery`, `release/lvs-l1-discovery-2.58.227` отсутствуют); ветки сохранены и достижимы (`77d863e` — предок `feat/*`); `workflow_housekeeping inventory`: зарегистрированных units эпика llm-vision — 0 (мои три review-lane закрываю в конце). Чужие worktree/данные не затронуты. |
| `LVS-OUT-01` | **NEEDS_EVIDENCE** | `a2217b92e18ade252e652812b22dbec23a26ff83803079a6643f8d59d1da9d98` | `false` | Acceptance — итоговый артефакт L1 (маршрут, effective capabilities, что было до фикса, устранённые несовместимости, результат реального вызова, честные метрики). Live-факты для него собраны (см. §5), но сам close-out не написан; выдумывать его в ревью нельзя. |
| `LVS-OUT-02` | **NEEDS_EVIDENCE** | `980c191cbb836142169a9b7977e3d0d80d07826aa03931485f0183b84af85627` | `false` | Acceptance — итог Vision: причина каждого класса, работающий единый download, реальные retries и доставленный в контекст результат. Код/тесты подтверждены, но реального media-asset после фикса не было (нет агентского Telegram-пользователя), итог не собран. |
| `LVS-OUT-03` | **NEEDS_EVIDENCE** | `92143bbb9260c524636a060e0c0e21e5a83de2cf634922f46cbcf7485cfba690` | `false` | Acceptance — итог планировщика: источник задержек или доказанная безопасная классификация, судьба каждой задачи, измеренные lag/recovery, отсутствие дублей. На 2.58.257 наблюдаются 7 `was missed` (02:32:16) без классификации — итог не готов. |
| `LVS-OUT-05` | **NEEDS_EVIDENCE** | `81de75c33252ac324233e5966f8108853d437d6cd450f38a1359e16e43229e8e` | `false` | Агрегатный критерий закрытия задачи не выполнен и не может быть выдан за выполненный: L1-часть в основном подтверждена live, но `react/silent`, управляемая смена модели, Vision-доставка и измерение планировщика остаются открытыми. Статус PENDING корректен. |
| `LVS-VIS-01` | **APPROVED** | `828514311261d3cb537cc422f9a1e769bec01c2d6639ba46c859ac2a074741de` | `false` | Recon-артефакт `evidence/vis/README.md` разбирает цепочку asset → job → getFile → download → bytes → validate → analysis: 9 WARN = 9 разных asset по 27 download-событиям с пустым `error_json`, успешных анализов нет после 11-16 15:11 — одна общая причина, а не девять аварий. Число событий не выдано за число инцидентов. |
| `LVS-VIS-02` | **APPROVED** | `fc6c374583af4578bd84085afd54378e2e0d31511df9531d066e5f97750338fa` | `false` | `mca_vision` больше не вызывает `bot.get_file`/`bot.download`: единый `download_api_file_bytes` из `services/media_download.py` (local Bot API relative/container-пути + cloud fallback). `tests/test_p0_vision_download_transport.py` 29 PASS, `test_media_download.py` PASS в том же батче; голос/видео-потребители не сломаны. |
| `LVS-VIS-03` | **APPROVED** | `e3418c111c86b0cc6d969cb0a07d63ec370eac8880ac7093f235c278e69e2cf5` | `false` | Общий `except Exception` заменён типизированным `MediaDownloadError(stage,class,retryable)` и R17-safe `error_json`; get_file/local_read/cloud_download/validate различаются, токен-пути и URL не логируются. Тесты классов (permission, отсутствующий файл, недействительный file_id, timeout) PASS; мутации M3/M4 в evidence убивают свои случаи. |
| `LVS-VIS-05` | **APPROVED** | `79f0e87a5ada587a6ca10f48231223ce19b8c58218ea69f52f57f10b2bacd295` | `false` | Retry budget 4, `_finish_analysis_or_job` ретраит `vision_unavailable`/`vision_rate_limited`, backfill re-arm, CAS/fencing и пробуждение ожидающих — существующими механизмами. Тесты повтора джобы, breaker и backfill PASS (candidate-батч). Live-требование (реальный requeue) остаётся за строкой VIS-01/OUT-02. |
| `LVS-VIS-06` | **APPROVED** | `43e079297baefc0557c78bfa808eb740f624dfd20c999ac780d076800e668dca` | `false` | Downstream-контракт не менялся и потребляет реальные analyses: `notify_analysis_ready`/`postgen_vision`/direct-context. Recon показал, что доставка была заблокирована download-отказом, а не отсутствием контракта; live-доставка зависит от реального asset (VIS-01/07). |
| `LVS-SCH-03` | **APPROVED** | `57ff0c19108a312d6d87b7be66fe9fab2ca3c98bf3b411aa33c0c21d2f9b8538` | `false` | Причина исправлена, а не замаскирована: sync-claim ушёл в `asyncio.to_thread` (`slot_claims`, `publication_coordination`), grace не увеличен, WARN не скрыт, задачи не выключены (`test_scheduler`/`test_summary_scheduler` PASS). Остаточные `was missed` на 2.58.257 относятся к классу restart/coalesce и требуют измерения (SCH-01/02/04/05), а не отмены этого фикса. |
| `LVS-VIS-07` | **NEEDS_EVIDENCE** | `a42f23aa01738d00736ad0cd55900b2730e82cb1e5fbe7ca36ca2485783d9c38` | `false` | Acceptance — реальная матрица (local/cloud, задержка файла, getFile failure, permission, несуществующий file_id, timeout, oversize, альбом, повтор/конкурентность) на реальном Bot API. Тесты покрывают классы через двойники, но live-матрица не прогонялась и mocked-успех за приёмку не выдаётся. |
| `LVS-SCH-01` | **NEEDS_EVIDENCE** | `032a6506dab67d9eae8842df6c1539f0b208e5243b8818e6733a6300bc8d6ed4` | `false` | Acceptance — точные job id, scheduled/actual время, длительность задержки, misfire_grace, coalesce/max_instances, restart и исход каждой работы. На 2.58.257 виден новый набор из 7 `was missed` (02:32:16), но job/slot-факты и durable-исходы не сверены; переносить старые замеры 2.58.214 нельзя. |
| `LVS-SCH-02` | **NEEDS_EVIDENCE** | `eed2528f1f3f82f9ac8e8bafc4babf045ec48724055bb9aa726514ed0510635c` | `false` | Acceptance — измеренный event-loop lag с методом, интервалами и окном, а не вывод из времени WARN. Отдельной метрики lag нет, измерения на развёрнутой линии после 2.58.227 не выполнялись. |
| `LVS-SCH-04` | **NEEDS_EVIDENCE** | `a328e84578763be7c6986ad58f9a211c2d730e52c3fff97ec13b386b8053ba2e` | `false` | Acceptance — судьба каждой задачи по реальным job/durable-статусам. `was missed by 0:00:57` (Goodmorning/UptimeHeartbeat) и `0:06-0:08` (MemoryMaintenance/Lore) на 2.58.257 ещё не классифицированы как coalesce/restart vs реальная потеря. |
| `LVS-SCH-05` | **NEEDS_EVIDENCE** | `39cb3bd06dc29803ef8278c5dd8b7e08c8e719dc36d702501e171aa96c02b5af` | `false` | Acceptance — нагрузочный/интеграционный прогон, фактический lag, управляемый misfire/recovery и проверка «не пропало и не выполнено дважды» с durable-состоянием. Такой прогон не выполнялся. |

## 5. Живые факты текущей линии (2.58.257, read-only)

Кандидат карты — `c8cf54c1a` (2.58.227); прод на момент ревью — `9516c9125` (2.58.257), кандидат — его предок. Живые факты ниже относятся к **текущей** линии и приводятся как самостоятельное наблюдение, **не** как candidate-bound доказательство на `c8cf54c1a`.

### 5.1. Реальный L1-вызов (успешный)
```
2026-11-27T09:18:39,928Z services.llm_client INFO LLM request OK | status=200 | latency_ms=8428
  | in=35782 chars | out=4491 chars | attempt=1/3 | provider=nano-gpt.com
  | model=deepseek/deepseek-v4.1-flash-1017-uncensored:thinking | module=direct_chat | step=l1_planner
  | effective_timeout=180.0 | effective_budget=360.0 | timeout_source=pg | budget_source=pg | finish_reason=stop
2026-11-27T09:18:39,951Z services.agentic_events INFO event=L1_PLAN | action=reply | fallback= | source=main
  | failure_mode=success | finish_reason=stop | output_limit=4608 | output_field=max_tokens
  | timeout_seconds=180.0 | deadline_seconds=360.0 | attempts=1
  | model=deepseek/deepseek-v4.1-flash-1017-uncensored:thinking | window_source=estimated_unknown
  | window_estimated=True | provider=nanogpt | endpoint_host=nano-gpt.com | key_slot=main
```
Плюс: за 7 дней — **39** `L1_PLAN`, все `action=reply` и `failure_mode=success`; **1565** успешных chat-вызовов модели и 426 embedding; строк `LLM HTTP 402` — **0** (в 24 ч — 16 `LLM HTTP 503`, провайдерские).

Это подтверждает на реальных байтах: маршрут/ключ/endpoint, 180/360 из политики, output-поле и лимит, отсутствие fallback и deterministic подмены, R17-safe набор полей. Это **не** доказывает `react`/`silent`, управляемую смену модели и Vision/SCH-часть.

### 5.2. Планировщик на той же линии
```
2026-11-27T02:32:16,835 apscheduler.executors.default WARNING Run time of job ... was missed by 0:00:57.395
  GoodmorningSchedulerService._tick | UptimeHeartbeatService._heartbeat | MemoryMaintenance x4 | LoreWorker.tick
  (интервалы 1m/1m/5m x3/10m/34m; смещения 57 s ... 8 m 11 s)
```
Тип события — одновременный набор после паузы/рестарта, т.е. класс «restart/coalesce», который `coalesce=True` схлопывает в один запуск. Это **не** доказывает потерю работы, но и не опровергает её: durable-исходы не читались. Поэтому SCH-01/02/04/05 остаются открытыми, а не «зелёными по факту отсутствия ERROR».

### 5.3. Ограничение собственного probe

Отдельный процесс без инициализированного hot-config кэша резолвит `resolve_l1_model()` по env-дефолту (`deepseek-v4-flash`), а не по PG (в проде — `deepseek/deepseek-v4.1-flash-1017-uncensored:thinking`). Вывод такого probe **нельзя** использовать как effective-конфигурацию; эффективные значения берутся только из журнала работающего процесса. Зафиксировано как F04, чтобы этот артефакт не был переиспользован неверно.

## 6. Findings

### LVS-DR27-F01 — PROCESS (влияет на закрытие live-строк)

Все 32 `postrelease_wait.trigger` ссылаются на «deployed 2.58.227» (`c8cf54c1a`). На 2026-11-27 развёрнут `9516c9125`/2.58.257, т.е. триггер невыполним буквально: живое доказательство на 2.58.227 больше не получить. Это не дефект продукта, но доказательная ссылка устарела.
Repro: `python -c "import json;d=json.load(open('plans/features/llm-vision-scheduler-p0/requirements-map.json'));print(sum('2.58.227' in (r.get('postrelease_wait') or {}).get('trigger','') for r in d['items']+d['additional_requirements']))"` → 32.
Ожидалось: триггер указывает на актуальную развёрнутую линию. Фактически: исторический SHA.
Disposition: PM/Orchestrator переустанавливает trigger/next_check на текущую линию; строки остаются READY_FOR_LIVE. Ревью не меняет карту.

### LVS-DR27-F02 — BACKLOG_ONLY (наблюдение текущей линии)

На 2.58.257 остаются APScheduler `was missed` (7 за один тик 02:32:16, смещения до 8 м 11 с). Класс тот же, что в P0, но это не регрессия кандидата (`c8cf54c1a`→`9516c9125` delta затрагивает другие модули). Требуется durable-классификация; до неё SCH-строки открыты.

### LVS-DR27-F03 — BACKLOG_ONLY (test lifecycle, уже заведено как `BL-LVS-RV227-N02`)

`tests/test_p0_llm_transport_258206.py::TestAdminContract::test_llm_guard_is_visible_policy_group` падает на 2.58.257: `app.js` содержит `prov_text` (67751) раньше `prov_policy` (68272). Порядок изменён более поздней UI-работой; состояние `prov_policy` последней зафиксировано живым read-only прогоном 2.58.237 (`workflow_state.md`, 35/35). Продукт не сломан кандидатом, тест устарел.
Repro: `pytest -q tests/test_p0_llm_transport_258206.py -k llm_guard_is_visible_policy_group` → 1 failed (и на 8e68e48b проходит).
Disposition: обновить/удалить устаревшее утверждение при следующем касании файла; не блокирует.

### LVS-DR27-F04 — LIMITATION (self-correction, важно для переиспользования)

Standalone-резолв маршрута без hot-config кэша даёт env-дефолты и **не** является effective-конфигурацией. Любой будущий reviewer/PM должен брать effective-значения из `L1_PLAN`/`LLM request OK` работающего процесса либо инициализировать тот же кэш, что и бот.

## 7. Как PM привязывает (карта не редактировалась)

Для каждой APPROVED-строки добавляются две записи с `candidate_commit=c8cf54c1ad92e8039928c531efe70efe141704bd`:

```json
{
  "ref": "Reviewer delivery review 2026-11-27 (row-level, candidate-bound)",
  "type": "review",
  "artifact_path": "plans/features/llm-vision-scheduler-p0/evidence/release-2.58.227/delivery-review-2026-11-27.md",
  "artifact_sha256": "<sha256 после коммита>",
  "candidate_commit": "c8cf54c1ad92e8039928c531efe70efe141704bd",
  "reviewer_role": "Reviewer",
  "verdict": "Approved",
  "verdict_scope": "Row acceptance reviewed at c8cf54c1a; live leg NOT candidate-bound",
  "observation": "<строка из таблицы §4>",
  "approved_postrelease_wait": <postrelease_wait строки, скопированный ДОСЛОВНО из карты>"
}
{
  "ref": "Reviewer delivery review 2026-11-27 (implementation at candidate)",
  "type": "inspection",
  "artifact_path": "plans/features/llm-vision-scheduler-p0/evidence/release-2.58.227/delivery-review-2026-11-27.md",
  "artifact_sha256": "<тот же>",
  "candidate_commit": "c8cf54c1ad92e8039928c531efe70efe141704bd",
  "observation": "<то же основание: код/тесты/live-факты>"
}
```

Требования гейта, которые это закрывает: `independent_approval` (verdict ∈ APPROVALS, `reviewer_role=Reviewer`, артефакт существует и SHA совпадает), `implementation evidence` (тип `inspection` допущен), для `READY_FOR_LIVE` — `approved_postrelease_wait` **точно равен** `postrelease_wait` строки (сравнение по объекту). Для `LVS-EXEC-09` (status VERIFIED) `approved_postrelease_wait` не нужен.

Для NEEDS_EVIDENCE-строк одобрение **не** добавляется; их статус не меняется.

## 8. Ограничения

1. Реальный L1-вызов по требованию (bounded agent-owned) не выполнялся: мандат ревью — read-only. Живые факты взяты из уже случившегося вызова 09:18:39Z.
2. Управляемая смена main-модели не выполнялась (требует записи owner-настройки).
3. Telegram-событий нет: агентского Telegram-пользователя нет, отправка сообщений запрещена; Vision live-матрица невозможна в этом ревью.
4. Durable-состояние планировщика (`slot_claims`, job-таблицы) не читалось; классификация `was missed` не выполнена.
5. Живые факты относятся к 2.58.257, а не к `c8cf54c1a`; они не превращают строки в VERIFIED на 2.58.227.
6. `artifact_sha256` этого файла не может быть в нём самом; PM вычисляет его после коммита.

## 9. Housekeeping

Созданы три временных worktree под `WorkspaceData/worktrees/` (этот reviewer-lane, smart-lane, prod-line) и scratch в `%LOCALAPPDATA%\Temp\opencode\rev-2026-11-27`; все три worktree закрываются через `unit-close` в конце ревью, scratch удаляется. Продукт, тесты, карта и `progress_scope.json` не редактировались.

## Приложение A. Хеши цитируемых артефактов

| Артефакт | sha256 |
|---|---|
| `plans/features/llm-vision-scheduler-p0/evidence/release-2.58.227/review-addendum-2026-11-21.md` | `42a3edd38243bebf4ce916c6eefc3cf5581d1bf8333d9c13c4939a011b0954ff` |
| `plans/features/llm-vision-scheduler-p0/evidence/l1/implementation.md` | `40b4d9403e2f49ca60169a8c60feb014ec246da7079327bea9a9d816eb1f95d3` |
| `plans/features/llm-vision-scheduler-p0/evidence/l1/tests.json` | `1a60f099569dcbb4db05703654e8715655582cae4440046929b5591cddbeb558` |
| `plans/features/llm-vision-scheduler-p0/evidence/vis/README.md` | `d4610b8d5e3f4b0689e1d3b8decf5e8e6b06ccbf649c40375332eb81806a266e` |
| `plans/features/llm-vision-scheduler-p0/evidence/sch/scheduler-p0-evidence-2026-11-18.md` | `f09276108fa1d9fff111ee9feab02c55bb7e468300360a82c672aba31f005988` |
| `plans/features/llm-vision-scheduler-p0/evidence/release-2.58.227/deploy-2.58.227.md` | `4df88b372a04681c10eb42191e6b92335b272631c60cbb5b75bbe3773682cba5` |

## Приложение B. contract_sha256 всех 35 строк (JSON, готово для PM)

```json
{
 "LVS-L1-01": {
  "verdict": "APPROVED",
  "contract_sha256": "d39e539711d1d5ee3d3a462f9fed704709056fb6b5ccb63724df8eacc6facbad",
  "reuse_on_metadata": false
 },
 "LVS-L1-02": {
  "verdict": "APPROVED",
  "contract_sha256": "adc971b8bb1b40f6981778d8e61d67aeab659955f8211101ba58d98e986b098b",
  "reuse_on_metadata": false
 },
 "LVS-L1-03": {
  "verdict": "APPROVED",
  "contract_sha256": "bfce8c5decbd5b391e555524e0c49170068274cef0876c0a2f62a4782474d987",
  "reuse_on_metadata": false
 },
 "LVS-L1-04": {
  "verdict": "APPROVED",
  "contract_sha256": "69d2d6db408cf584a4f3807a518dd8b973a2e2d43576f022f1cbea1b04ddb601",
  "reuse_on_metadata": false
 },
 "LVS-L1-05": {
  "verdict": "APPROVED",
  "contract_sha256": "b596f57a0436bbce0b5f179a3ef21a0c49f082255cb0d422f0348d7ec6d9c943",
  "reuse_on_metadata": false
 },
 "LVS-L1-09": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "75abc5ef1085ef716db785c5f4973e49d5d3e64d54da967052d983324e981168",
  "reuse_on_metadata": false
 },
 "LVS-L1-13": {
  "verdict": "APPROVED",
  "contract_sha256": "5454b269761d598e2f2e331f178e9f26f24039b19bd9283ab3508fc4d47520a8",
  "reuse_on_metadata": false
 },
 "LVS-L1-24": {
  "verdict": "APPROVED",
  "contract_sha256": "3d227a4791812a964d626d56d1f71db37ffbabe4bf5bdbb0a23e6a2f591d0c0b",
  "reuse_on_metadata": false
 },
 "LVS-L1-28": {
  "verdict": "APPROVED",
  "contract_sha256": "22f0990e36c0dc28039b37240342029ac16726acb8f700fda6da0d6a47c6ce80",
  "reuse_on_metadata": false
 },
 "LVS-L1-29": {
  "verdict": "APPROVED",
  "contract_sha256": "951c107ac5af53e8599602c0a5dd690624eef3b103a9b74821af3c78c0aa1a18",
  "reuse_on_metadata": false
 },
 "LVS-L1-31": {
  "verdict": "APPROVED",
  "contract_sha256": "3079f2572a49f00259f39be50dd4c03be0d19f36afbbf3813acde607ae9318b5",
  "reuse_on_metadata": false
 },
 "LVS-L1-32": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "42b59a3afb26a1a1a5c5fd26849c269563c6ca474d1514eb014af094111d30c7",
  "reuse_on_metadata": false
 },
 "LVS-L1-35": {
  "verdict": "APPROVED",
  "contract_sha256": "439fd9472c6e72b94ad9f5b416816fa666cc8cbe193c9685d8a42f6abd032bbc",
  "reuse_on_metadata": false
 },
 "LVS-L1-36": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "90bff5a33d69c7e3ab7c15585a17d348b39115e569a0d5864b6ec804dfcba4de",
  "reuse_on_metadata": false
 },
 "LVS-L1-37": {
  "verdict": "APPROVED",
  "contract_sha256": "837b17ef361ab56503d3ae3295434703ce330c8571d0d9692d2e704c6d2806cb",
  "reuse_on_metadata": false
 },
 "LVS-L1-38": {
  "verdict": "APPROVED",
  "contract_sha256": "c0d45c6012a1f10ed43ed9629fc1a04f2478997aa63420d1edfa8b05672ad696",
  "reuse_on_metadata": false
 },
 "LVS-L1-39": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "c697ebb2acfc7f444ab2514a142f0653c7402be2c421b50ced08ee7bdbb64ba0",
  "reuse_on_metadata": false
 },
 "LVS-EXEC-02": {
  "verdict": "APPROVED",
  "contract_sha256": "cc65ded977fb36e703370614529e379f0c5cab3a9780fdd0d0bbf8d50888681e",
  "reuse_on_metadata": false
 },
 "LVS-EXEC-04": {
  "verdict": "APPROVED",
  "contract_sha256": "da0585512ef27f298683cf349d1bee6160946d83df394312409d61f44c3f9315",
  "reuse_on_metadata": false
 },
 "LVS-EXEC-09": {
  "verdict": "APPROVED",
  "contract_sha256": "41c532d84c601be92c456d123dba95fa4e5c1e8e19333bc5b18959f59bb7eb24",
  "reuse_on_metadata": false
 },
 "LVS-OUT-01": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "a2217b92e18ade252e652812b22dbec23a26ff83803079a6643f8d59d1da9d98",
  "reuse_on_metadata": false
 },
 "LVS-OUT-02": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "980c191cbb836142169a9b7977e3d0d80d07826aa03931485f0183b84af85627",
  "reuse_on_metadata": false
 },
 "LVS-OUT-03": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "92143bbb9260c524636a060e0c0e21e5a83de2cf634922f46cbcf7485cfba690",
  "reuse_on_metadata": false
 },
 "LVS-OUT-05": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "81de75c33252ac324233e5966f8108853d437d6cd450f38a1359e16e43229e8e",
  "reuse_on_metadata": false
 },
 "LVS-VIS-01": {
  "verdict": "APPROVED",
  "contract_sha256": "828514311261d3cb537cc422f9a1e769bec01c2d6639ba46c859ac2a074741de",
  "reuse_on_metadata": false
 },
 "LVS-VIS-02": {
  "verdict": "APPROVED",
  "contract_sha256": "fc6c374583af4578bd84085afd54378e2e0d31511df9531d066e5f97750338fa",
  "reuse_on_metadata": false
 },
 "LVS-VIS-03": {
  "verdict": "APPROVED",
  "contract_sha256": "e3418c111c86b0cc6d969cb0a07d63ec370eac8880ac7093f235c278e69e2cf5",
  "reuse_on_metadata": false
 },
 "LVS-VIS-05": {
  "verdict": "APPROVED",
  "contract_sha256": "79f0e87a5ada587a6ca10f48231223ce19b8c58218ea69f52f57f10b2bacd295",
  "reuse_on_metadata": false
 },
 "LVS-VIS-06": {
  "verdict": "APPROVED",
  "contract_sha256": "43e079297baefc0557c78bfa808eb740f624dfd20c999ac780d076800e668dca",
  "reuse_on_metadata": false
 },
 "LVS-SCH-03": {
  "verdict": "APPROVED",
  "contract_sha256": "57ff0c19108a312d6d87b7be66fe9fab2ca3c98bf3b411aa33c0c21d2f9b8538",
  "reuse_on_metadata": false
 },
 "LVS-VIS-07": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "a42f23aa01738d00736ad0cd55900b2730e82cb1e5fbe7ca36ca2485783d9c38",
  "reuse_on_metadata": false
 },
 "LVS-SCH-01": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "032a6506dab67d9eae8842df6c1539f0b208e5243b8818e6733a6300bc8d6ed4",
  "reuse_on_metadata": false
 },
 "LVS-SCH-02": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "eed2528f1f3f82f9ac8e8bafc4babf045ec48724055bb9aa726514ed0510635c",
  "reuse_on_metadata": false
 },
 "LVS-SCH-04": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "a328e84578763be7c6986ad58f9a211c2d730e52c3fff97ec13b386b8053ba2e",
  "reuse_on_metadata": false
 },
 "LVS-SCH-05": {
  "verdict": "NEEDS_EVIDENCE",
  "contract_sha256": "39cb3bd06dc29803ef8278c5dd8b7e08c8e719dc36d702501e171aa96c02b5af",
  "reuse_on_metadata": false
 }
}
```

## Приложение C. Механическая проекция гейта (не измеренный вердикт карты)

Чтобы проверить сам рецепт привязки, карта была скопирована во временный файл (оригинал не изменялся), в копию добавлены ровно две записи на каждую APPROVED-строку (§7, с `approved_postrelease_wait`, скопированным дословно), и запущен тот же гейт:

```
python requirements_gate.py check --map <temp copy> --stage delivery --repo <repo> \
  --strict-evidence --candidate c8cf54c1ad92e8039928c531efe70efe141704bd \
  --deployed-commit c8cf54c1ad92e8039928c531efe70efe141704bd
```

Результат: `errors=15`, из них **13 — ровно мои NEEDS_EVIDENCE-строки** (`L1-09, L1-32, L1-36, L1-39, OUT-01/02/03/05, SCH-01/02/04/05, VIS-07`), а 2 — артефакты самой проекции (копия карты лежит вне репозитория, поэтому `slice_graph_path` и receipt-input не разрешаются от неё). Ни одной ошибки вида «missing candidate-bound independent Reviewer approval» на APPROVED-строках нет, то есть `approved_postrelease_wait` совпадает и approve-механика работает.

Это проверка **механики привязки**, а не доказательство живых ног: строки остаются `READY_FOR_LIVE` и в `deferred_req_ids` (21 строка), пока реальные наблюдения не выполнены.
