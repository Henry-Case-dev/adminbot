# Reviewer R1 — S4 U2 (FCT-601/603/604/305/315/193/1002), линия FC-TRUST-01

- Дата: 2026-11-28. Reviewer правок продукта/тестов/карт не вносил.
- Кандидат: product `6ab3b718a665b6f61e2ab7e018f62d4d05040a66`; ветка `feat/fct-s4-u2-verdict-2026-11-28`;
  tip `6d911272e8795b00af075e08e130d4ae0e1c75d8` (после product-SHA — только evidence/docs).
- База: `c67683dd6` (2.58.264); `merge-base --is-ancestor` = true. Worktree кандидата чистый до и после.
- Контракт: `plans/features/fc-trust-01/evidence/fct-s4-design-2026-11-28/s4-design.md`
  sha256 `3afe7029…` (проверен) + `decisions.md` (D3).
- Evidence Builder'а: `plans/features/fc-trust-01/evidence/fct-s4-u2-2026-11-28/implementation.md`
  sha256 `11b30459b03272542d0557c9817042c4b0f41637eb89a6a16103e58fe7c3c3b8` (подтверждён),
  канонический коммит `3bd26294a` — подтверждён.

## VERDICT: APPROVED_FOR_RELEASE_PREPARATION

P0 (PARTIAL→mixed) закрыт и дискриминирующе протестирован; ось `execution_status`/`cause`/
`proof_basis` реализована по D3, заполняется в обеих ветках, телеметрия только коды; FCT-315
(legacy RAG → типизированный `<chat_context>`) подтверждён структурно; S1-инвариант
(`assertion_kind=unknown` → понижение) не сломан; прод-код вне 3 файлов не тронут.

## Проверено

### 1. P0: PARTIAL ≠ mixed
- `CLAIM_OUTCOME_TO_VERDICT[PARTIAL] = "insufficient_evidence"`, `CONFLICTING = "mixed"`
  (planner +8/−1 = 9 строк, других изменений в planner нет).
- **RED на базе `c67683dd6`**: новый тест-файл на чистом worktree базы → **18 failed, 6 passed**,
  в т.ч. `test_partial_maps_to_insufficient_not_mixed`, `test_negative_control_old_mapping_recreates_false_mixed`.
- **Негативный контроль на кандидате**: вернул `PARTIAL: "mixed"` → **2 failed, 22 passed**
  (`assert 'mixed' != 'mixed'` на старом маппинге); файл восстановлен, worktree чист.
- Positive/supported путь не сломан: `test_open_direct_support_keeps_positive`, `test_conflicting_
  partial_evidence_is_mixed` и 5 обязательных файлов (191 passed) зелёные.

### 2. execution_status / execution_cause / proof_basis
- `CheckedVerdict` — аддитивные поля (`unknown`/`""`/`evidence`), positional-конструкций нет;
  `FactcheckPresentation` не менялся (`test_presentation_fields_frozen_and_service_free`).
- `derive_execution_state` вызывается в `_run_envelope_branch` и `_run_legacy_branch` из фактического
  `RetrievalOutcome.claims`; подтверждённые части сохраняются
  (`test_envelope_branch_sets_fields_and_keeps_parts`: parts[0]=supported).
- Причины — существующие `status_detail` (`rate_limit`, `provider_timeout`, `provider_error`,
  `resource_limit`, `deadline_exceeded`, `source_unreadable`, `source_extract_failed`, `cancelled`,
  `claim_unidentified`); `global_deadline`→`deadline_exceeded`, `providers_unavailable`→`provider_error`;
  `rate_limit≠deadline≠resource_limit` покрыто отдельными тестами.
- Телеметрия `_emit_claim_coverage`/`entity_ids` — только коды, без текстов.

### 3. FCT-315
- RAG в legacy-пути теперь `escape_xml_text(rag)` внутри готового `<chat_context note="… НЕ внешнее
  доказательство">`; `build_user_content` вставляет готовый блок без повторного экранирования;
  `<search_results>` содержит только внешнюю выдачу (тест проверяет все четыре свойства).
- Вердикт по-прежнему из EvidenceMap: RAG не входит в `evidence`/`allowlist`; новых LLM-стадий нет.

### 4. proof_basis / snippet_only
- `snippet_only` исключён из `supporting`/`contradicting` и из `direct_exists` → сниппет не даёт
  positive (`test_snippet_only_never_backs_positive`: supported→insufficient).
- S1-инвариант unknown-типа не тронут (проверено в R2 S1-кандидата; файл service в этой части без
  изменений). `proof_basis=logical` только по существующим `uncertainty["basis*"]`.

### 5. Нет откатов
- `git diff --name-only c67683dd6..6ab3b718a -- services handlers web config` = 3 файла;
  DDL-паттернов 0; `search_aggregator.py`, `renderer`, `handlers`, `web`, `config/settings.py` — без
  изменений. Карты/`progress_scope`/`workflow_state`/`requirements-map` в diff отсутствуют.

## Прогоны

| # | Проверка | Результат |
|---|---|---|
| 1 | `pytest tests/test_fc_trust_verdict.py -q` | **24 passed** (19.10 s) |
| 2 | `test_fc_trust_retrieval`, `test_fc_trust_target`, `test_factcheck_p0_fc`, `test_factcheck_context_cfg06`, `test_factcheck_post_release_w1` | **191 passed** (15.26 s) |
| 3 | RED: база `c67683dd6` + новый тест | **18 failed, 6 passed** |
| 4 | Негативный контроль PARTIAL→mixed (кандидат) | **2 failed, 22 passed**; восстановлено |
| 5 | Независимая проба `derive_execution_state` | A: TECHNICAL+`search_not_started` → `technical_unverified/provider_error`; B: INSUFFICIENT+`search_not_started` → `complete`; C: `stop_reason=no_progress` без claims → `complete`; D: rate_limit+confirmed → `partial/rate_limit` |

Тест-файлы `test_evol_fc_evidence_style.py`, `test_factcheck_fc_r1_fix.py`,
`test_factcheck_orchestrator_cfg06.py`, `test_factcheck_service.py` изменены осмысленно
(открытые документы вместо сниппетов, typed `<chat_context>`, новые internal-поля в schema-freeze);
ослабления, скрывающего дефект, не обнаружено: multi-part supported остаётся покрытым в SC2.

## Findings

### RV-S4U2-01 — BACKLOG_ONLY: неизвестный технический `status_detail` → выдуманный `provider_error`
`derive_execution_state` при `outcome == not_checked_technical` и `status_detail`, отсутствующем в
`EXECUTION_CAUSES`, подставляет `"provider_error"` (проба A). Текущие продюсеры (`_technical_detail`)
всегда дают код из закрытого набора, поэтому путь сейчас недостижим; для будущих/внешних вызовов
лучше `""` (неизвестно), чем выдуманная причина. Не блокирует: ось и различимость заявленных причин
работают.

### RV-S4U2-02 — BACKLOG_ONLY: `search_not_started`/`no_progress` считаются содержательным исходом
Часть с `outcome=insufficient` + `status_detail=search_not_started` (S3: «пункт не проверялся»)
даёт `execution_status=complete` (проба B); прогон без claims и `stop_reason=no_progress` — тоже
`complete` (проба C). По смыслу D3 «complete — все части получили содержательный исход» это
неточность; на factual-вердикт не влияет (insufficient остаётся insufficient), проявится при
публикации статуса в U3. Решение о трактовке — на U3/design owner.

### Наблюдение по тестам (не finding)
`test_one_sided_partial_does_not_produce_top_mixed` проходит и на базе (модельный verdict там
`insufficient_evidence`, из-за чего §F1-ветка не даёт mixed). Реальную дискриминацию P0 обеспечивает
`test_negative_control_old_mapping_recreates_false_mixed` (RED на базе, падает при возврате старого
маппинга) — этого достаточно, но основной тест сам по себе слабее, чем выглядит.

## Статусы строк

- **FCT-601 = VERIFIED** — согласен: ось `execution_status`/`execution_cause`/`proof_basis`
  аддитивна, закрыта, заполняется в обеих ветках, причины различимы, `unknown` только для старых
  конструкторов; RV-S4U2-01/02 — backlog-точность, не контрактный провал.
- **FCT-315 = VERIFIED** — согласен: RAG в типизированном `<chat_context>` с пометкой «не
  доказательство», не в `<search_results>`/`<evidence>`, evidence/allowlist не затрагиваются.
  Известная оговорка design (RAG остаётся в `_trusted_text` для anchor-scope) сохраняется и не
  делает RAG доказательством вердикта.
- **603/602/305/504/604/193/1002 = REVIEW** — согласен: инженерные изменения и тесты есть, но
  построчная приёмка/gate-статус по этим строкам остаются REVIEW (P0-фикс 193 не автоподнимает
  строку; 604/1002 — публикация/наблюдение в U3).

## Ограничения доказательств

- Production effective-флаги и живой Telegram/LLM-прогон не проверялись (вне U2; S0/release).
- Широкий Builder-прогон (281/670) не перепрогонялся; проверены новый файл, 5 обязательных файлов,
  RED/мутация и независимая проба `derive_execution_state`.
- FCT-315 проверен структурно (payload), а не статистикой поведения модели; «не меняет вердикт»
  обеспечено тем, что RAG не входит в evidence/allowlist.
- Временный base-worktree создан штатно и удалён без `--force`; рабочее дерево кандидата чистое.

## Итог

`APPROVED_FOR_RELEASE_PREPARATION`; FCT-601 VERIFIED, FCT-315 VERIFIED, остальные строки REVIEW;
RV-S4U2-01/02 — в backlog, не блокируют.