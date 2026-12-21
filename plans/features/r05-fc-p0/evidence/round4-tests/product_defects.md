# Product defects found during round4 test migration (not edited; tests-only branch)

Exact runnable repro and captured output: `repro_product_defects.py` / `repro_product_defects.txt`.
Only test/evidence files were changed on this branch; product services are untouched.

1. **B1 (still open on base) — active Writer numeric contract rejects valid Writer text.**
   - Bare 4-digit count without recognized unit (`1200 сообщений`) is treated as a year and rejected against contract period `2026`: `unvalidated_numbers("Да, в чате 1 200 сообщений, сходится с выгрузкой.", bindings)` → `('1 200',)`.
   - Unit abbreviation `мм` is parsed as `м`: `numeric_mentions("...120 мм...")` returns `unit='м'`; valid writer text with `120 мм` rejected → `('120',)`.
   - Literal object/metric stem sequence gating rejects translations/paraphrases and valid own-period year alongside contract number: `"The company cut emissions by 10%."` → `('10',)`; `"Компания снизила выбросы на 10% в 2024 году."` → `('10','2024')`.
   - Measurement binding ignores unit: with `MetricResult(42, unit="messages")`, all of `"42 сообщения"`, `"42 доллара"`, `"42 километра"`, `"42% акций"` return `()` (accepted).
   - Tracked by strict xfails: `tests/test_rlr_factcheck_numeric_stage.py::test_validated_numbers_keep_writer_text`, `::test_supported_verdict_with_validated_numbers`.

2. **Critique-section OFF setting does not remove heading from active verified blocks.**
   - `orchestrator._apply_critique_section_setting(..., resolved=(False,"chat"))` strips `verdict_text`, but active renderer publishes `uncertainty["verified_blocks"]` unchanged; delivered markup still contains `Критический разнос`.
   - Tracked by strict xfail: `tests/test_evol_factcheck_critical.py::test_case6_section_off_keeps_facts_sources_and_master_toggle`.

3. **Provider/timeout technical `status_detail` masked by `no_relation` assessments of other claims' documents.**
   - When claim c1 provider fails but another claim c2 produced a document, model assessor returns `no_relation` for (c1, doc). Coverage counts those non-evidence relations as `cavs`, so `if not cavs` technical classification is skipped: `search_status='provider_failed'`, `gap_note='поисковый сервис недоступен — технический сбой'`, but `status_detail='no_relevant_sources'` instead of `provider_error`. Same mechanism masks timeout/deadline statuses.
   - Tracked by strict xfail: `tests/test_evol_fc_evidence_style.py::test_provider_failure_status_detail_not_masked_by_other_docs`.

## Residual test-isolation note (not product service)
`tests/test_fc_trust_verdict.py::TestFCT315ChatRagIsTypedContext::test_rag_goes_into_typed_chat_context` leaves an instance attribute `settings.SYSTEM2_FACTCHECK_ENABLED=False` (because `old = getattr(settings, ...)` captured the conftest class monkeypatch), shadowing later class monkeypatches. Migrated tests isolate via `monkeypatch.delitem(settings.__dict__, ...)`; file outside this assignment was not edited.
