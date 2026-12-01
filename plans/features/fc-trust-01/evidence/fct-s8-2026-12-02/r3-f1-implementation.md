# FCT221-R3-F1 — итоговый `refuted` без открытого опровержения

Дата: 2026-12-02
Роль: Builder (реализация + тесты; независимое ревью не выполнялось)
База: `24d7c24392d5558d9c5f6d44a66bcb23b135022b` (production 2.58.290), tree
`d0f4cc483cb2a10568bea40dd80a59a3a32ef0ba`.
Кандидат: `a320c418018f6c79f2e68f185d60fba566b62f79`, tree
`805448fd835dc7b44428b997563eb1322b44f500`.
Ветка: `fct221-r3-fix-2026-12-02`.
Исходный дефект: `evidence/fct-s8-2026-12-02/review-fct-221-r2.md`
(commit `84e32ceb1`, branch `docs/fct-221-r2-verify-2026-12-02`).

## Дефект

При единственном НЕоткрытом противоречащем сниппете (`opened=False`,
`snippet_only=True`) и JSON аналитика `factual_verdict=refuted` итоговый
вердикт оставался `refuted`, хотя единственная часть честно понижалась до
`insufficient_evidence`. Причина: `_aggregate_factual_verdict` понижал
top только для `supported`, а `_downgrade_unbacked_positive`/FC-04.7 guard
считали обычную (не-raw) snippet-строку достаточной опорой; отдельного
guard для top-`refuted` не было.

## Исправление (`a320c4180`)

- `services/temporal_factcheck.py` `_aggregate_factual_verdict`: `refuted`
  симметричен `supported` — top сохраняется только когда ВСЕ части
  `refuted` либо отмечено основание самостоятельной проверки (`basis*`);
  иначе `insufficient_evidence`. `mixed`/`supported` правила не изменены.
- `services/factcheck_service.py` `merge_claim_coverage`: симметричный
  FC-04.7 guard для `refuted` — top разрешён только при прямом
  (не-`snippet_only`) `contradicts` в покрытии или `basis*`; иначе
  `insufficient_evidence` + `uncertainty.refuted_without_direct_support` +
  причина в `gap_note` части. Открытое противоречие сохраняет `refuted`.
- Контракт аналитика, промпты/persona, лимиты, DDL и провайдеры не
  менялись.

## Тесты

Новый real-path файл: `tests/test_fc_trust_fct221_r3_top_refuted.py`
(13 тестов) — настоящие `build_retrieval_plan`/`run_retrieval`/
`merge_claim_coverage`/`_aggregate_factual_verdict` через
`FactCheckService.check_claim_envelope`; двойники только на внешних
границах (поиск/сеть/LLM).

Покрыто:
- (a) неоткрытый `contradicts` + analyst top `refuted` → итог
  `insufficient_evidence`, маркер и `gap_note` присутствуют, строка
  evidence остаётся `opened=False`;
- (b) открытый `contradicts` (snippet supports → page contradicts) →
  `refuted` сохранён, часть `refuted`/binding `metric`;
- (c) `supported` и `mixed` guard'ы не ослаблены; агрегатор не выдаёт
  вердикт сильнее частей (включая `refuted` с одной refuted-частью);
- (d) причина/пробел присутствуют у понижённой части и в `uncertainty`.

## RED / GREEN

RED на базе `24d7c2439` (temp-worktree, файл тестов скопирован и удалён
после прогона): **4 failed, 9 passed** —
`test_unopened_snippet_refuted_top_is_honest_insufficient`,
`test_downgraded_refuted_part_has_gap_and_reason`,
`test_aggregate_never_stronger_than_parts[refuted-vals0-insufficient_evidence]`,
`test_aggregate_never_stronger_than_parts[refuted-vals2-insufficient_evidence]`;
падение `assert 'refuted' == 'insufficient_evidence'`. Открытый
contradict и supported/mixed guard'ы на базе проходят (9 passed) — то есть
тесты различают именно дефект, а не любую реализацию.

GREEN на кандидате:
- `tests/test_fc_trust_fct221_r3_top_refuted.py` → **13 passed**;
- все `tests/test_fc_trust_*.py` → **361 passed, 7 skipped**;
- все `tests/test_factcheck_*.py` → **626 passed**;
- `test_asap8_v6_p1_d10_temporal.py`, `test_evol_fc_evidence_style.py`,
  `test_ur26_init_fc_payloads.py`, `test_fc_backend_corrective.py` →
  **83 passed**;
- `compileall` изменённых сервисов/теста → exit 0; `git diff --check` → 0;
  `git diff 24d7c2439 -- web/api/routes.py` → пусто.

## Ограничения и честные пробелы

- `python -m tests.routes_contract --check` в репозитории отсутствует
  (module does not exist; см. `evidence/release-2.58.273/assembly.md` §5).
  Эквивалент — sha-pin наборы: прогнаны
  `test_mca23_planned_vs_actual.py`, `test_round1025_f8_registry.py`,
  `test_fc_trust_s6_aggregate_api.py` → 59 passed, 3 failed. 3 падения —
  pre-existing замороженный registry-count (676 против baseline 668) в
  `config/param_catalog`, не в изменённых файлах; `git diff 24d7c2439 --
  config/` пусто.
- Живой Telegram/провайдерный E2E не выполнялся: правка серверная,
  проверена реальными стадиями с двойниками внешних границ.
- Независимое ревью исправления не выполнялось; FCT-221 остаётся открытым
  (REVIEW), FCT-225 открыт (карты не сверены), FCT-227 — REVIEW с
  remaining constraint FCT221-R3-F1.
