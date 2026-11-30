# FCT-221 corrective — привязка цитаты на реальном пути и raw search_text

Дата: 2026-12-01
Роль: Builder (изолированный worktree)
База: `30ec9a024c5e80170ae6c2702481c82a9873aaa4` (tree
`a66a41c09efb6250de9930891f9ba4da9d36c56f`, задеплоенный runtime `2.58.276`)
Исходное ревью: `../fct-s8-2026-11-30/review-fct-221.md`
(sha256 `63A2636D9C434931B9BFFC2DA079AFA85FCF39D6953F773D4AFF5C87AF1B1AEE`).

## Что закрыто

### F1 (blocking) — цитатная привязка на реальном пути

**Причина.** `merge_claim_coverage` проверял `evidence_quotes` по
`ClaimEvidence.note`, куда планировщик кладёт пояснение/`""`, а не пассаж.
На реальном пути `note == ""`, поэтому `has_passage` был всегда `False`,
дословная проверка не запускалась, и часть `supported`/`refuted`/`mixed`
оставалась положительной по одной ссылке. Синтезированные части добавлялись
как `supported` без проверки.

**Исправление.**
- `services/factcheck_planner.py`: аддитивное поле `ClaimEvidence.passage`
  заполняется фактической выдержкой `EvidenceRef.support` в `_finalize_claim`.
  `note` остаётся пояснением/пробелом и больше не является «пассажем».
- `services/factcheck_service.py` (`merge_claim_coverage`): пассаж для
  проверки цитаты берётся из `ClaimEvidence.passage`, а для durable-строк
  прогона — из `support` (row `evidence_id`). Сырые строки
  (`raw_search_text`) пассажем не считаются.
- Синтезированные части (`index is None`) проходят тот же
  `has_passage`-гейт: при наличии пассажа положительной остаётся только
  часть с метрической привязкой (`number:<метрика>+<единица>`) или с
  помеченным основанием самостоятельной проверки (`basis*`); иначе —
  `insufficient_evidence` + конкретный `gap_note`. Смешанная часть требует
  привязки обеих сторон.

### F2 (blocking на fallback) — raw search_text не evidence

**Причина.** При `retrieval is None` `_evidence_delivery` разбирал сырые
блоки `search_text` в `ev-N` строки, а `_downgrade_unbacked_positive` не
понижал positive, пока `evidence` непуст.

**Исправление.**
- `_evidence_delivery` помечает все строки, построенные из сырого
  `search_text` (в т.ч. деградацию `evidence_rows_from_refs` при пустых
  выдержках), флагом `raw_search_text=True`. Эти строки остаются контекстом
  аналитика, но не доказательством.
- `_downgrade_unbacked_positive` считает backing только по не-raw строкам:
  positive без проверенного пассажа понижается до `insufficient_evidence` с
  `gap_note` и `uncertainty.unbacked_positive`.
- `merge_claim_coverage` не использует raw-строки как пассаж.

## Изменённые швы (контракты)

| Файл | Изменение |
|---|---|
| `services/factcheck_planner.py` | `ClaimEvidence.passage: str = ""` (аддитивно), заполняется из `EvidenceRef.support` |
| `services/factcheck_service.py` | `merge_claim_coverage`: пассаж из `passage`/`support`, raw-строки исключены; синтезированные части валидируются; `_quote_bindings` принимает карту пассажей |
| `services/factcheck_service.py` | `_evidence_delivery`: `raw_search_text` для сырых строк; `_downgrade_unbacked_positive`: raw не backing, gap_note |
| `tests/test_fc_trust_fct221_corrective.py` | новые регрессионные тесты реального пути (8) |
| `tests/test_fc_trust_relation_binding.py` | фикстуры переведены с `note=` на реальный `passage=` |
| `tests/test_fc_trust_acceptance.py` | положительные сценарии несут дословную цитату открытого пассажа (честный аналитик) |
| `tests/test_fc_trust_s4_reliability.py` | изоляция чатов: части несут цитату своего пассажа |
| `tests/test_factcheck_fc_r1_fix.py` | replay-positive цитирует открытую страницу |

Иных лимитов, ослаблений evidence-требований или выключенных функций нет.

## RED на базе

На базе `30ec9a024` (отдельный worktree, тот же файл тестов) из 8 новых
тестов **7 падают**, 1 положительный контроль проходит:

- `test_real_planner_evidence_carries_passage_and_empty_note` — нет `passage`;
- `test_invented_quote_is_not_proof_on_real_path` — часть остаётся `supported`;
- `test_verbatim_quote_binds_supported_part_on_real_path` — `relation_binding == ""`;
- `test_positive_part_without_any_quote_is_downgraded_on_real_path` — `supported`;
- `test_synthesized_part_is_not_unconditionally_supported` — `supported`;
- `test_raw_search_text_rows_are_marked_non_evidence` — нет маркера;
- `test_raw_search_text_positive_is_downgraded_with_gap` — остаётся `supported`;
- `test_structural_refs_still_back_positive` — проходит (положительный контроль).

## Прогоны (venv `C:\Code\Python\adminbot\.venv`)

- `pytest tests/test_fc_trust_relation_binding.py tests/test_fc_trust_retrieval.py
  tests/test_fc_trust_verdict.py tests/test_fc_trust_s1_contract.py
  tests/test_fc_trust_assertion_kind.py tests/test_fc_trust_acceptance.py
  tests/test_fc_trust_fct221_corrective.py -q` → **205 passed, 7 skipped**.
- `pytest tests/test_fc_trust_*.py tests/test_fc_backend_corrective.py
  tests/test_rlr_acceptance_rows.py -q` → **386 passed, 7 skipped, 1 failed**:
  единственный провал —
  `test_fc_backend_corrective.py::test_fc04_positive_verdict_without_direct_support_downgraded`,
  он **идентично падает на базе** (проверено в отдельном base-worktree; тест
  ожидает `positive_without_direct_support`, но агрегатор возвращает
  `insufficient_evidence` раньше — предсуществующий дефект/устаревший оракул,
  вне scope FCT-221).
- `pytest tests/test_factcheck_*.py -q` → **621 passed**.
- `python -m compileall -q services/factcheck_service.py
  services/factcheck_planner.py` → OK.
- `git diff --check` → OK.

## Оставшиеся границы

- Проверка code-level на реальных стадиях с двойниками только внешних
  границ (поиск/сеть/LLM); живой Telegram/провайдерный E2E и production не
  выполнялись — это задача независимого ревью/деплоя.
- FCT221-F3 (публичная подпись «первоисточник») остаётся остаточным
  non-blocking разрывом исходного ревью; в этой правке не затрагивался.
- Deploy/SSH/push не выполнялись.
