# FCT-225 — сверка карты fc-trust-01 с production 2.58.291

- Дата: 2026-12-03
- Роль: Builder (evidence-only; без deploy/SSH/push и без правок продукта)
- База проверки: `bfea4f1646adf9f678f3070f08d6b447dafb2aa6` (production 2.58.291, tree `f02f9666d7a86b05bfac030dabba29daa8005bf2`, branch `release/2.58.291`)
- Предыдущий прод: `24d7c24392d5558d9c5f6d44a66bcb23b135022b` / 2.58.290
- Карта: `plans/features/fc-trust-01/requirements-map.json`

## Что сделано

1. Глобальные поля карты привязаны к фактическому проду: `deployed_commit=bfea4f1646adf9f678f3070f08d6b447dafb2aa6`, `deployed_version=2.58.291`, `deployed_tree=f02f9666d7a86b05bfac030dabba29daa8005bf2`, `deployed_branch=release/2.58.291`. `candidate_commit` не переносился: это последняя map-level привязка (936bc31a7), и ни одна VERIFIED-строка не привязана к ней напрямую.
2. FCT-225 закрыта этой сверкой: карта связана с deployed SHA, все оставшиеся не-VERIFIED строки перечислены ниже с честным статусом и причиной, закрытые строки не маскируют открытые.
3. S6-строки FCT-901..FCT-904 перепроверены на коде и тестах базы `bfea4f1646adf9f678f3070f08d6b447dafb2aa6`; FCT-905 проверена как PENDING. Перемещена в VERIFIED только FCT-904 (точные тесты ниже); FCT-901/902/903 остались REVIEW с уточнённой причиной, FCT-905 осталась PENDING.
4. FCT-221 и FCT-227 уже были VERIFIED на deployed 2.58.291; их статус и evidence не менялись. В binding-блок добавлены ссылки на перепроверку FCT-221 и R3-ревью.

## Evidence refs

| Артефакт | sha256 |
| --- | --- |
| `plans/reports/release-2.58.291-delivery.md` | `f332c30e99fa6fd7026012a4efd414f3e27a8449974692d03ed65381a2295041` |
| `plans/reports/release-2.58.291-assembly.md` | `03300570e377aa546400bf0e1798bf743ea36e3cda962a87e84eace6322e2930` |
| `plans/reports/release-2.58.291-review.md` | `ff0fa58e6a0c9c0f3e1db4d5e2a493fa540f639d1a38de0e23afb102ea2c7198` |
| `plans/features/fc-trust-01/evidence/fct-s8-2026-12-02/review-fct-221-r2.md` | `ff1d4021351c2126d053f4ef7d82e9ff9273ff391e9875019534ef9b6067488f` |
| `plans/features/fc-trust-01/evidence/fct-s8-2026-12-02/r3-f1-implementation.md` | `f44200618c1869facd5ad95ff2b4da86b8156e6e365373899e05b4b8119b69e2` |
| `plans/reports/fct221-r3-review-r1.md` | `999d16357138907db794302d716e1e2c4928bf491fddb87193b83c018ae5f0f5` |

## S6 — результат перепроверки

Команда (worktree на базе `bfea4f1646adf9f678f3070f08d6b447dafb2aa6`, venv `C:\Code\Python\adminbot\.venv`):

```text
pytest tests/test_fc_trust_s6_aggregates.py tests/test_fc_trust_s6_aggregate_api.py \
  tests/test_fc_trust_s6_run_link.py \
  tests/test_fc_trust_acceptance.py::test_s7_11_public_boundary_and_prompt_canon \
  tests/test_mca20_integration_round1045.py::TestRoutes::test_run_json_compact_vs_full -q
```

Результат: **27 passed**. Дополнительно R3-фикс FCT-221: `pytest tests/test_fc_trust_fct221_r3_top_refuted.py -q` → **13 passed**.

| Строка | Было | Стало | Основание |
| --- | --- | --- | --- |
| FCT-901 | REVIEW | REVIEW | Панель показывает прогоны, execution_status/cause и доли snippet_only/date_unknown/verdict_mismatch; нет извлечённых/проверенных/непроверенных тезисов, запросов по тезисам, провайдеров, открытых/прочитанных страниц, принятых/отвергнутых доказательств с причинами, coverage, latency и расходов. |
| FCT-902 | REVIEW | REVIEW | Сшивка target/claim → evidence (url, support, relation, evidence_id, opened, strength) → verdict → deliver → mca_bot_outputs доказана; query и per-part verdict не сохраняются, полная цепочка не прослеживается. |
| FCT-903 | REVIEW | REVIEW | Считаются snippet_only/date_unknown/verdict_mismatch; entity_collision/media_partial честно None; off_topic/source_unreadable/budget_exhausted/provider_failed/fallback в агрегат панели не заведены. |
| FCT-904 | REVIEW | **VERIFIED** | `test_run_json_compact_vs_full` (полный run + compact без claim_text) и `test_s7_11_public_boundary_and_prompt_canon` (публичный текст без internal-маркеров, канон промптов не изменён) на `bfea4f1646adf9f678f3070f08d6b447dafb2aa6`. |
| FCT-905 | PENDING | PENDING | Частично покрыто (aggregate API без секретов, compact без claim_text, публичная граница); нет storage-level теста, что API-ключи/приватные тела не попадают в durable run/evidence, и контракта minimal-anchor/digest/excerpt access-control (review r2 B-2). |

FCT-904 evidence: `tests/test_mca20_integration_round1045.py::TestRoutes::test_run_json_compact_vs_full` и `tests/test_fc_trust_acceptance.py::test_s7_11_public_boundary_and_prompt_canon`, прогнаны на `bfea4f1646adf9f678f3070f08d6b447dafb2aa6` 2026-12-03.

## FCT-221 / FCT-227

FCT-221 и FCT-227 уже VERIFIED на deployed 2.58.291; в этом проходе они не менялись. Перепроверка FCT-221: `plans/features/fc-trust-01/evidence/fct-s8-2026-12-02/review-fct-221-r2.md`; R3-фикс: `plans/features/fc-trust-01/evidence/fct-s8-2026-12-02/r3-f1-implementation.md`; независимое R3-ревью: `plans/reports/fct221-r3-review-r1.md`; доставка: `plans/reports/release-2.58.291-delivery.md` (13/13 на deployed code).

## Остающиеся не-VERIFIED строки

Счётчики карты после сверки: items — PENDING=65, READY_FOR_LIVE=9, REVIEW=47, VERIFIED=40; additional_requirements — PENDING=24, READY_FOR_LIVE=1, REVIEW=4, VERIFIED=18. Ниже перечислены **все** строки со статусом не VERIFIED; причины в таблицах сокращены до 320 символов, полный текст — в карте.

### Required-строки с req_id (66)

| req_id | slice | status | reason |
| --- | --- | --- | --- |
| FCT-211 | FCT-S0-CAUSE | REVIEW | evidence entries recorded (1) but no closing verdict/review; remains REVIEW |
| FCT-011 | FCT-S0-CAUSE | REVIEW | evidence entries recorded (1) but no closing verdict/review; remains REVIEW |
| FCT-011 | FCT-S0-CAUSE | REVIEW | evidence entries recorded (1) but no closing verdict/review; remains REVIEW |
| FCT-011 | FCT-S0-CAUSE | REVIEW | evidence entries recorded (1) but no closing verdict/review; remains REVIEW |
| FCT-011 | FCT-S0-CAUSE | REVIEW | evidence entries recorded (1) but no closing verdict/review; remains REVIEW |
| FCT-020 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-021 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-022 | FCT-S2-TARGET | READY_FOR_LIVE | evidence ready; the live check is not recorded |
| FCT-113 | FCT-S1-CONTRACT | REVIEW | Structural axis (closed set, structural assignment, propagation to <claim_parts> and parts[], downgrade on unknown) is implemented and reviewed; automatic decision_status/normative_state_on_date needs a semantic source, which the owner forbids deriving from words or names, so it stays REVIEW for S4. |
| FCT-113 | FCT-S1-CONTRACT | REVIEW | Structural axis (closed set, structural assignment, propagation to <claim_parts> and parts[], downgrade on unknown) is implemented and reviewed; automatic decision_status/normative_state_on_date needs a semantic source, which the owner forbids deriving from words or names, so it stays REVIEW for S4. |
| FCT-113 | FCT-S1-CONTRACT | REVIEW | Structural axis (closed set, structural assignment, propagation to <claim_parts> and parts[], downgrade on unknown) is implemented and reviewed; automatic decision_status/normative_state_on_date needs a semantic source, which the owner forbids deriving from words or names, so it stays REVIEW for S4. |
| FCT-113 | FCT-S1-CONTRACT | REVIEW | Structural axis (closed set, structural assignment, propagation to <claim_parts> and parts[], downgrade on unknown) is implemented and reviewed; automatic decision_status/normative_state_on_date needs a semantic source, which the owner forbids deriving from words or names, so it stays REVIEW for S4. |
| FCT-101 | FCT-S2-TARGET | READY_FOR_LIVE | evidence ready; the live check is not recorded |
| FCT-102 | FCT-S2-TARGET | READY_FOR_LIVE | evidence ready; the live check is not recorded |
| FCT-103 | FCT-S2-TARGET | READY_FOR_LIVE | evidence ready; the live check is not recorded |
| FCT-104 | FCT-S2-TARGET | READY_FOR_LIVE | evidence ready; the live check is not recorded |
| FCT-105 | FCT-S2-TARGET | READY_FOR_LIVE | evidence ready; the live check is not recorded |
| FCT-106 | FCT-S2-TARGET | READY_FOR_LIVE | evidence ready; the live check is not recorded |
| FCT-503 | FCT-S4-EVIDENCE-VERDICT | PENDING | no row-specific evidence recorded; remains PENDING |
| FCT-504 | FCT-S4-EVIDENCE-VERDICT | REVIEW | Deterministic part implemented and reviewed; the user-facing wording/basis and the live behaviour are the U3/live part of the same row. |
| FCT-604 | FCT-S4-EVIDENCE-VERDICT | REVIEW | Deterministic part implemented and reviewed; the user-facing wording/basis and the live behaviour are the U3/live part of the same row. |
| FCT-701 | FCT-S2-TARGET | READY_FOR_LIVE | evidence ready; the live check is not recorded |
| FCT-802 | FCT-S5-RENDER | REVIEW | Payload and structure are proved; the live Writer prose/жанр remains the review part. |
| FCT-803 | FCT-S5-RENDER | REVIEW | Payload and structure are proved; the live Writer prose/жанр remains the review part. |
| FCT-805 | FCT-S5-RENDER | REVIEW | Payload and structure are proved; the live Writer prose/жанр remains the review part. |
| FCT-901 | FCT-S6-OBSERVABILITY | REVIEW | Still REVIEW on the deployed 2.58.291 bytes. The existing temporal panel shows the last runs, execution_status/execution_cause, snippet_only/date_unknown/verdict_mismatch shares and honest nulls for entity_collision/media_partial (tests/test_fc_trust_s6_aggregates.py, tests/test_fc_trust_s6_aggregate_api.py, web/app.j… |
| FCT-902 | FCT-S6-OBSERVABILITY | REVIEW | Still REVIEW on the deployed 2.58.291 bytes. Durable linkage is proven for target/claim -> evidence rows (url, support passage, relation, evidence_id, opened, strength) -> final verdict -> deliver stage -> sent-text correlation via mca_bot_outputs (tests/test_fc_trust_s6_run_link.py). The search query and the per-part… |
| FCT-903 | FCT-S6-OBSERVABILITY | REVIEW | Still REVIEW on the deployed 2.58.291 bytes. The aggregate computes snippet_only_share, date_unknown_share and verdict_mismatch_share from stored rows and returns None (not 0) for entity_collision/media_partial because no durable field exists (tests/test_fc_trust_s6_aggregates.py). off_topic, source_unreadable, budget… |
| FCT-905 | FCT-S6-OBSERVABILITY | PENDING | Still PENDING on the deployed 2.58.291 bytes. Covered in part: the aggregate API body carries no secrets/claim text (tests/test_fc_trust_s6_aggregate_api.py::test_no_secrets_or_private_text_in_body), the compact run list omits claim_text (tests/test_mca20_integration_round1045.py::TestRoutes::test_run_json_compact_vs_… |
| FCT-135 | FCT-S0-CAUSE | REVIEW | evidence entries recorded (1) but no closing verdict/review; remains REVIEW |
| FCT-136 | FCT-S0-CAUSE | REVIEW | evidence entries recorded (1) but no closing verdict/review; remains REVIEW |
| FCT-150 | FCT-S7-ACCEPT | PENDING | evidence entries recorded (2) but no closure; remains PENDING |
| FCT-151 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-152 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-153 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-154 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-155 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-156 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-157 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-158 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-159 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-160 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-161 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-162 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-163 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-164 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-165 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-166 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-167 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-168 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-169 | FCT-S7-ACCEPT | PENDING | evidence entries recorded (2) but no closure; remains PENDING |
| FCT-170 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-171 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-172 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-173 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-174 | FCT-S7-ACCEPT | PENDING | evidence entries recorded (2) but no closure; remains PENDING |
| FCT-175 | FCT-S7-ACCEPT | PENDING | evidence entries recorded (2) but no closure; remains PENDING |
| FCT-176 | FCT-S7-ACCEPT | READY_FOR_LIVE | evidence ready; the live check is not recorded |
| FCT-177 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-178 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-179 | FCT-S7-ACCEPT | REVIEW | evidence entries recorded (3) but no closing verdict/review; remains REVIEW |
| FCT-220 | FCT-S8-RELEASE | PENDING | no row-specific evidence recorded; remains PENDING |
| FCT-222 | FCT-S8-RELEASE | REVIEW | evidence entries recorded (2) but no closing verdict/review; remains REVIEW |
| FCT-223 | FCT-S8-RELEASE | PENDING | no row-specific evidence recorded; remains PENDING |
| FCT-224 | FCT-S8-RELEASE | PENDING | no row-specific evidence recorded; remains PENDING |
| FCT-226 | FCT-S8-RELEASE | PENDING | no row-specific evidence recorded; remains PENDING |

### Additional requirements (29)

| source_id | req_id | slice | status | reason |
| --- | --- | --- | --- | --- |
| MAN-FCT-01 |  |  | PENDING | заголовок эпика (H1); обязательства размечены по его разделам |
| MAN-FCT-02 |  | FCT-S1-CONTRACT | PENDING | совпадает с FCT-213 (запрет новых сущностей): «новый интеграционный corrective, а не новый продукт/конвейер» |
| MAN-FCT-05 |  |  | PENDING | адрес репозитория; обязательств не содержит |
| MAN-FCT-09 | FCT-001 | FCT-S7-ACCEPT | PENDING | evidence entries recorded (2) but no closure; remains PENDING |
| MAN-FCT-10 | FCT-010 | FCT-S0-CAUSE | PENDING | evidence entries recorded (1) but no closure; remains PENDING |
| MAN-FCT-11 | FCT-011 | FCT-S0-CAUSE | REVIEW | evidence entries recorded (1) but no closing verdict/review; remains REVIEW |
| MAN-FCT-12 | FCT-012 | FCT-S0-CAUSE | PENDING | evidence entries recorded (1) but no closure; remains PENDING |
| MAN-FCT-15 |  | FCT-S3-RETRIEVAL | PENDING | табличная фиксация того же дефекта, что и FCT-406: chunk попадает в blocks до финальной фильтрации и открытия страниц |
| MAN-FCT-16 |  | FCT-S3-RETRIEVAL | PENDING | табличная фиксация того же дефекта, что и FCT-502: evidence_refs_from_search ставит published_at=None |
| MAN-FCT-17 |  | FCT-S3-RETRIEVAL | PENDING | табличная фиксация того же дефекта, что и FCT-404: первый фрагмент до 600 символов вместо claim-specific passage |
| MAN-FCT-18 |  | FCT-S3-RETRIEVAL | PENDING | табличная фиксация того же дефекта, что и FCT-401/FCT-201: term_key, синонимы и claim_relevance по лексике |
| MAN-FCT-19 |  | FCT-S3-RETRIEVAL | PENDING | табличная фиксация того же требования, что и FCT-403 (домен не равен первичности) и FCT-1001 (каскад провайдеров сохраняется) |
| MAN-FCT-20 |  | FCT-S4-EVIDENCE-VERDICT | PENDING | табличная фиксация того же дефекта, что и FCT-603: CLAIM_OUTCOME_TECHNICAL → insufficient_evidence |
| MAN-FCT-23 |  | FCT-S5-RENDER | PENDING | табличная фиксация того же требования, что и FCT-804/FCT-805: сохранить доказательную структуру и убрать повторные объяснения |
| MAN-FCT-24 | FCT-316 | FCT-S6-OBSERVABILITY | READY_FOR_LIVE | evidence ready; the live check is not recorded |
| MAN-FCT-25 |  | FCT-S3-RETRIEVAL | PENDING | табличная фиксация того же требования: разделить экономию времени, ограничения API и остановку по достаточности |
| MAN-FCT-26 | FCT-317 | FCT-S6-OBSERVABILITY | REVIEW | evidence entries recorded (2) but no closing verdict/review; remains REVIEW |
| MAN-FCT-31 | FCT-114 | FCT-S4-EVIDENCE-VERDICT | PENDING | no row-specific evidence recorded; remains PENDING |
| MAN-FCT-35 | FCT-140 | FCT-S7-ACCEPT | PENDING | evidence entries recorded (2) but no closure; remains PENDING |
| MAN-FCT-36 | FCT-180 | FCT-S7-ACCEPT | PENDING | evidence entries recorded (2) but no closure; remains PENDING |
| MAN-FCT-37 | FCT-190 | FCT-S0-CAUSE | PENDING | evidence entries recorded (1) but no closure; remains PENDING |
| MAN-FCT-39 | FCT-192 | FCT-S3-RETRIEVAL | REVIEW | Structural provider result, claim-aware basis and exclusion of rejected chunks are proven, but the semantic claim-to-passage judgement is a model decision and belongs to S4; the independent review agrees the row stays REVIEW until that slice. |
| MAN-FCT-41 | FCT-194 | FCT-S6-OBSERVABILITY | REVIEW | evidence entries recorded (1) but no closing verdict/review; remains REVIEW |
| MAN-FCT-42 | FCT-195 | FCT-S8-RELEASE | PENDING | no row-specific evidence recorded; remains PENDING |
| MAN-FCT-43 | FCT-196 | FCT-S8-RELEASE | PENDING | no row-specific evidence recorded; remains PENDING |
| MAN-FCT-44 | FCT-197 | FCT-S8-RELEASE | PENDING | no row-specific evidence recorded; remains PENDING |
| MAN-FCT-45 | FCT-198 | FCT-S8-RELEASE | PENDING | no row-specific evidence recorded; remains PENDING |
| MAN-FCT-46 |  |  | PENDING | вводная фраза «DONE допустим только если» — структурная, условия размечены строками 279-286 и 288 |
| MAN-FCT-47 | FCT-208 | FCT-S8-RELEASE | PENDING | no row-specific evidence recorded; remains PENDING |

### Structural / duplicate / context rows без req_id (55)

Эти строки не несут самостоятельного обязательства; они перечислены, чтобы ни одна не-VERIFIED строка не выпадала из сверки.

| source_id | slice | disposition | status | reason |
| --- | --- | --- | --- | --- |
| L00003 |  | context | PENDING | метаданные дословного снимка: происхождение и адрес раздела владельца |
| L00004 |  | context | PENDING | метаданные дословного снимка: диапазон строк plans/current_task.md |
| L00005 |  | context | PENDING | метаданные дословного снимка: файл владельца остаётся неизменным |
| L00006 |  | context | PENDING | метаданные: тип входа (new_task), учтён в owner_inputs оркестратора |
| L00010 |  | context | PENDING | заголовок блока дословной копии |
| L00024 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-001, FCT-010, FCT-011, FCT-012) |
| L00028 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-010, FCT-011) |
| L00040 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-020, FCT-021, FCT-022, FCT-023) |
| L00049 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-311..FCT-317 и дубли существующих строк) |
| L00070 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-115, FCT-116 и дубли существующих строк) |
| L00074 | FCT-S2-TARGET | duplicate | PENDING | полностью покрыто EVOL-REPLY-CONTEXT-INTEGRITY-01 RC-S029 (VERIFIED): регресс маршрутов, включая FactCheck Voice и media/vision, уже обязателен; отдельная строка не создаётся |
| L00075 | FCT-S4-EVIDENCE-VERDICT | duplicate | PENDING | покрыто PVR-FC FC-07.2 (VERIFIED) и FC-05.3 (VERIFIED): SafeFetcher/SSRF/injection и версионная инвалидация уже обязательны |
| L00076 | FCT-S5-RENDER | duplicate | PENDING | покрыто FCP-06 (PENDING): сохранение L1→L2→Renderer без отдельного редактора и обязательного нового LLM-вызова; исполняется этим эпиком в FCT-S5-RENDER |
| L00080 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-110..FCT-123) |
| L00082 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-110, FCT-111) |
| L00088 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-112, FCT-113) |
| L00099 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-120, FCT-121, FCT-122, FCT-123) |
| L00109 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-101..FCT-1002) |
| L00111 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-101..FCT-106) |
| L00120 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-201..FCT-203) |
| L00123 | FCT-S3-RETRIEVAL | duplicate | PENDING | покрыто PVR-FC FC-02.3 (VERIFIED): базовая попытка по каждой существенной части и уточнение только непокрытых; исполняется этим эпиком |
| L00124 | FCT-S3-RETRIEVAL | duplicate | PENDING | покрыто PVR-FC FC-02.2 (VERIFIED): запросы от смысловой потребности части с синонимами и переводом; исполняется этим эпиком |
| L00125 | FCT-S3-RETRIEVAL | duplicate | PENDING | покрыто PVR-FC FC-02.3 (VERIFIED): осмысленное уточнение непокрытых частей без зацикливания на одном запросе |
| L00128 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-301..FCT-306, FCT-311..FCT-317) |
| L00137 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-401..FCT-406) |
| L00146 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-501..FCT-504) |
| L00153 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-601..FCT-604) |
| L00156 | FCT-S4-EVIDENCE-VERDICT | duplicate | PENDING | определения supported/refuted/mixed/insufficient_evidence уже закреплены PVR-FC FC-04.2..FC-04.5 (VERIFIED); эпик проверяет их на живом кандидате, а не переписывает |
| L00157 | FCT-S4-EVIDENCE-VERDICT | duplicate | PENDING | покрыто PVR-FC C1.7 (VERIFIED): формальный proof_basis отдельно, отсутствующие внешние источники не имитируются |
| L00158 | FCT-S4-EVIDENCE-VERDICT | duplicate | PENDING | покрыто PVR-FC FC-04.7 (VERIFIED) и C1.9 (VERIFIED): согласование revised verdict и parts, запрет повторного подъёма статуса |
| L00163 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-701, FCT-702 и дубли существующих строк) |
| L00165 | FCT-S4-EVIDENCE-VERDICT | duplicate | PENDING | покрыто PVR-FC FC-01.1 (VERIFIED): служебные данные распознавания отделены от тезиса и не участвуют в доказательстве |
| L00168 | FCT-S2-TARGET | duplicate | PENDING | покрыто EVOL RC-MED-RELATION-NOT-PRESENCE (VERIFIED) и RC-MED-ALL-ROUTES (PENDING): медиа-зависимость по реальному Reply/forward provenance; исполняется этим эпиком |
| L00169 | FCT-S2-TARGET | duplicate | PENDING | покрыто EVOL RC-S029 (VERIFIED) и FCV-ORD-01 (VERIFIED): сохранение существующих команд и запрет новых регулярок/переписывания семантики L1 |
| L00171 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-801..FCT-805) |
| L00174 | FCT-S5-RENDER | duplicate | PENDING | покрыто PVR-FC FC-06 с подпунктами FC-06.1/FC-06.2 (PENDING): порядок вывода и отсутствие технических подробностей; исполняется этим эпиком |
| L00180 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-901..FCT-906) |
| L00189 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-1001, FCT-1002 и дубли существующих строк) |
| L00192 | FCT-S4-EVIDENCE-VERDICT | duplicate | PENDING | покрыто PVR-FC FC-07.2 (VERIFIED): SafeFetcher, SSRF и prompt-injection остаются, содержимое страниц не расширяет полномочия |
| L00193 | FCT-S4-EVIDENCE-VERDICT | duplicate | PENDING | покрыто PVR-FC FC-05.1 и FC-05.2 (VERIFIED): различение исходов и запрет выдумывать факты при недоступном поиске |
| L00195 | FCT-S4-EVIDENCE-VERDICT | duplicate | PENDING | покрыто PVR-FC FC-05.3 (VERIFIED): версионная инвалидация затронутого кеша без очистки глобальной памяти |
| L00199 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-130..FCT-137) |
| L00214 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-140, FCT-150..FCT-180) |
| L00253 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-190..FCT-198) |
| L00275 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (FCT-200..FCT-208) |
| L00292 |  | context | PENDING | структурный заголовок раздела; собственных обязательств не несёт, все его пункты размечены отдельными строками (ссылочные указатели на аудированный код) |
| L00294 |  | context | PENDING | ссылка на файл аудированного релиза 2.58.180; обязательства не несёт, фактическое состояние проверено PM по blob 92070d0e |
| L00295 |  | context | PENDING | ссылка на файл аудированного релиза 2.58.180; обязательства не несёт, фактическое состояние проверено PM по blob 92070d0e |
| L00296 |  | context | PENDING | ссылка на файл аудированного релиза 2.58.180; обязательства не несёт, фактическое состояние проверено PM по blob 92070d0e |
| L00297 |  | context | PENDING | ссылка на файл аудированного релиза 2.58.180; обязательства не несёт, фактическое состояние проверено PM по blob 92070d0e |
| L00298 |  | context | PENDING | ссылка на файл аудированного релиза 2.58.180; обязательства не несёт, фактическое состояние проверено PM по blob 92070d0e |
| L00299 |  | context | PENDING | ссылка на файл аудированного релиза 2.58.180; обязательства не несёт, фактическое состояние проверено PM по blob 92070d0e |
| L00300 |  | context | PENDING | ссылка на файл аудированного релиза 2.58.180; обязательства не несёт, фактическое состояние проверено PM по blob 92070d0e |
| L00301 |  | context | PENDING | указатель на неизменный owner input с обязательствами FC-01..07; сами обязательства живут в карте PVR-FC |
| L00302 |  | context | PENDING | указатель на карты, требующие сверки; сверка размечена как FCT-131 и FCT-132 |

## Найденная устарелость (не исправлялась молча)

1. **FCT-906 / 2.58.276 delivery**: evidence ссылается на `plans/reports/release-2.58.276-delivery.md` с sha256 `452b3810…`, но единственный git-блоб этого пути пуст (`e3b0c442…`); фактического delivery-артефакта в репозитории нет. Статус FCT-906 (VERIFIED) не менялся — это отдельная строка вне scope FCT-225.
2. **2.58.291 assembly/review**: assembly присутствует в production-базе `bfea4f164`, review существовал только на release-ветке; в этой ветке review добавлен, оба файла включены в binding-блок. При переносе на master assembly/review нужно добавить из release-ветки (в planning checkout их не было).
3. **FCT-901/902/903/905**: причины были общими/пустыми; заменены на точные дельты, статусы не повышены без доказательств.

## Границы

- Продукт, тесты, промпты, настройки, DDL, очередь и checkpoint не менялись.
- Deploy/SSH/push не выполнялись; проверка — локальный прогон тестов на базе `bfea4f1646adf9f678f3070f08d6b447dafb2aa6`.
- FCT-904 закрыта только по детерминированным тестам; живой Telegram/MiniApp-прогон не выдаётся за выполненный. Публичная граница проверена детерминированно, private run-detail — на уровне JSON/маршрута.
- FCT-901/902/903/905 остаются открытыми: их acceptance шире фактически реализованного и не подтверждается имеющимися тестами.

## Валидация

- JSON: разбирается без ошибок; один новый binding-ключ `binding_2026_12_03_2_58_291`, дублей ключа нет.
- `req_id`: 100 уникальных значений на 106 строк с req_id. Повторы `FCT-011` (4 строки) и `FCT-113` (4 строки) — предсуществующие multi-source строки одного требования; эта сверка их не создавала и не меняла.
- Изменены только `plans/` (карта, evidence, отчёты); продукт, тесты, промпты, настройки и DDL не тронуты.
- `requirements_gate.py check --stage review`: 145 errors до и после сверки (тот же legacy-шум: строки без evidence, привязанного к reviewed candidate, и обязательные PENDING); новых ошибок сверка не добавила.
