# Reviewer R2 — повторное ревью после фикса RV-S1-01 (FCT-112/FCT-113, FC-TRUST-01 S1)

- Дата: 2026-11-28. Reviewer не вносил правок продукта/тестов/карт.
- Кандидат: product `c55b0ddb4ac4ec17ecb1acb195557bb9919f5142`; ветка `fix/fct-s1-contract-gaps-2026-11-28`;
  tip `b614f3fdb7410b4502622ff998b7b55058d5f326` (после product-SHA — только evidence/docs).
- База: `4cdd72e17` (2.58.263). Предыдущий кандидат R1: `56e3d1240`.
- Worktree кандидата чистый до и после проверок; временный worktree для RED создан штатно и удалён без `--force`.
- Evidence: `plans/features/fc-trust-01/evidence/fct-s1-gaps-2026-11-28/implementation.md`
  sha256 `f2e2e6431e206979e2c385e8bbe87f9aef7347a7eed249e7cb2d72468a6145d5` (подтверждён),
  канонический коммит `e0c859b70` — подтверждён.
- Контракт (не менялся): `.../fct-s1-contract-2026-11-28/contract-freeze.md`
  sha256 `699110c8…` (проверен в R1).

## VERDICT: APPROVED_FOR_RELEASE_PREPARATION

RV-S1-01 исправлен, регрессия значения устранена, поведение вердикта не изменено.
FCT-112 = **VERIFIED** согласен. FCT-113 = **REVIEW** согласен (структурная ось закрыта,
семантика `decision_status`/`normative_state_on_date` — S4).

## Дельта, которую проверял

`git diff 56e3d1240..c55b0ddb4`:
- `services/factcheck_planner.py` +10 строк — только `_units_with_anchor_fields`:
  `row_source = str(row.get("source") or ""); if row_source: provenance["source"] = row_source`.
- `tests/test_fc_trust_s1_contract.py`: projection-тест заменён литеральными ожиданиями;
  добавлены `test_request_origin_anchor_keeps_source_user_request`, `test_request_origin_anchor_records_chat`.
- `factcheck_service.py`/`factcheck_orchestrator.py` — **не менялись** (понижение при unknown и
  `<claim_parts>` остались ровно теми, что проверены в R1 мутациями).
- `c55b0ddb4..b614f3fd` — только evidence/raw/docs.

## Прогоны

| # | Проверка | Результат |
|---|---|---|
| 1 | `pytest tests/test_fc_trust_s1_contract.py -q` (кандидат) | **27 passed** (3.31 s) |
| 2 | `test_fc_trust_retrieval`, `test_fc_trust_target`, `test_factcheck_p0_fc`, `test_factcheck_context_cfg06`, `test_factcheck_post_release_w1` | **191 passed** (12.50 s) |
| 3 | RED: worktree `56e3d1240` + новый тест-файл | **1 failed, 26 passed**; ровно `test_request_origin_anchor_keeps_source_user_request`: `assert '' == 'user_request'` |
| 4 | Парити base `4cdd72e17` ↔ кандидат, 8 сценариев (simple, two_items, request, mixed, material_anchor, quote, empty, numbers) | **diffs=0** по queries/claims/всем полям anchor-rows (кроме аддитивного `anchor_chat_id`) |
| 5 | Продуктовый diff база→кандидат | 3 файла, DDL-паттернов **0**, `settings.py`/флаги не менялись |
| 6 | Карты/состояние | `current_task`, `progress_scope`, `workflow_state`, `requirements-map` в diff отсутствуют |

## Findings

### RV-S1-01 — RESOLVED (IN_SCOPE, был blocking)
- Ожидаемо: `claim_anchors[0]["source"] == "user_request"`, `provenance["source"] == "user_request"`
  при `origin=user_request`.
- Фактически на `c55b0ddb4`: совпадает; парити-проба на request-сценарии даёт base-значение
  `user_request`. Пустой `source` строки не затирает уже известный (guard `if row_source`).
- Матченные item-строки (`two_items`: `source="literal"`) не изменились — парити подтверждает.
- Дискриминация теста: RED на `56e3d1240` (1 failed), GREEN на кандидате и базе.

### B-2 — RESOLVED (был BACKLOG_ONLY)
Projection-тест больше не сравнивает реализацию с самой собой: ожидаемые anchor-rows заданы
литерально (claim_id/anchor/chat/author/source/origin), поэтому потеря значения ловится.

### B-1 — остаётся BACKLOG_ONLY (не трогали, как заявлено)
Plan-level `assertion_kind` по-прежнему применяется ко всем unit'ам (typed request-часть в
mixed/caption получает `image_content`). Поведение вердикта не затрагивает (часть не
`assertion_sensitive`); относится к per-unit семантике S4. Не блокирует.

Новых findings нет: дельта фикса аддитивна, `_matching_item`/источники строк не менялись,
поэтому значение `source` теперь совпадает с base во всех проверенных сценариях.

## Ограничения доказательств

- Production effective-флаги и живой Telegram-прогон не проверялись (вне S1; S0/release).
- Широкий прогон Builder'а (670) не перепрогонялся; проверены S1-файл и пять обязательных файлов,
  а изменённый seam (`_units_with_anchor_fields`) — парити-пробой на 8 сценариях.
- RED подтверждён на старом кандидате `56e3d1240`; на исходной базе `4cdd72e17` в R1 был
  collection error по отсутствию `ASSERTION_*` (повторно не требовался).

## Итог

`APPROVED_FOR_RELEASE_PREPARATION`: FCT-112 VERIFIED, FCT-113 REVIEW, B-1 в backlog.