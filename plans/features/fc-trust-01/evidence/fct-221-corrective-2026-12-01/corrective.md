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

## Итерация r2 (review r1)

Проведена на `5ee318b61`; новый кандидат — коммит поверх него.

- **FCT221R1-F1 (blocking) закрыт.** Synthesized-gate больше не зависит от
  наличия пассажа: `require_binding=bool(syn_side)` удалён. Любая
  synthesized positive-часть (`supported`/`refuted`/`mixed`) без валидированной
  привязки (метрика `number:<метрика>+<единица>` или `basis*`) понижается до
  `insufficient_evidence` + `gap_note`, включая snippet-only evidence и
  multi-claim. Добавлены real-path тесты: single-claim snippet-only и
  multi-claim (snippet-only c1 + открытый c2 с цитатой).
- **FCT221R1-F2 (blocking) закрыт.** Три теста, зелёные на базе и красные на
  r1-кандидате, приведены к новому контракту (покрытие сохранено):
  * `test_asap8_v6_p1_d10_temporal.py::test_verdict_reached_with_garbage_dates`
    — assertion `supported` заменён на `insufficient_evidence` +
    `unbacked_positive`; «pipeline жив, даты честно failed» сохранено;
  * `test_evol_fc_evidence_style.py::test_sc10_partial_verdict_live_style...`
    — положительная часть несёт дословную цитату открытой страницы S&P;
  * `test_ur26_init_fc_payloads.py::test_temporal_verdict_event_separation_markers`
    — verdict-событие `v=insufficient_evidence; dg=unbacked_positive`, при этом
    раздельные маркеры оценки/публикации проверяются как раньше.
- **FC-04.7 regression исправлен.** Маркер `positive_without_direct_support`
  ставится и тогда, когда агрегатор уже понизил top (модель заявила
  `supported`/`mixed`, прямого `supports` нет). `refuted` намеренно не
  затрагивается: у него нет supports по определению. Добавлен focused
  regression test, красный на `30ec9a024`.
- **Затронутые оракулы, обновлённые вместе с контрактом:**
  `test_fc_trust_verdict.py` (CONFLICTING `mixed` теперь с метрической
  привязкой обеих сторон; negative-control фиксирует, что даже старый маппинг
  не даёт ложный `mixed`), `test_fc_trust_acceptance.py` (4/2 открывает
  источники и цитирует их; refuted/mixed по неоткрытым сниппетам честно
  понижаются), `test_fc_trust_relation_binding.py` (реальный `passage`),
  `test_fc_trust_s4_reliability.py`, `test_factcheck_fc_r1_fix.py` (цитаты).
- **Исправление отчёта r1:** утверждение «единственный провал —
  `test_fc_backend_corrective`» было неверным. До этой итерации на кандидате
  `5ee318b61` краснели ещё `test_asap8...:409`, `test_evol...:799`,
  `test_ur26...:586` (не входили в выбранные `test_fc_trust_*`/
  `test_factcheck_*`) плюс FC-04.7. Сейчас все они зелёные.

## Прогоны (venv `C:\Code\Python\adminbot\.venv`)

- `pytest tests/test_fc_trust_relation_binding.py tests/test_fc_trust_retrieval.py
  tests/test_fc_trust_verdict.py tests/test_fc_trust_s1_contract.py
  tests/test_fc_trust_assertion_kind.py tests/test_fc_trust_acceptance.py
  tests/test_fc_trust_fct221_corrective.py tests/test_fc_backend_corrective.py -q`
  → **234 passed, 7 skipped**.
- `pytest tests/test_fc_trust_*.py tests/test_fc_backend_corrective.py -q`
  → **374 passed, 7 skipped**.
- `pytest tests/test_factcheck_*.py tests/test_asap8_v6_p1_d10_temporal.py
  tests/test_evol_fc_evidence_style.py tests/test_ur26_init_fc_payloads.py -q`
  → **678 passed**.
- `pytest tests/test_asap8_v6_p1_d10_temporal.py
  tests/test_evol_fc_evidence_style.py tests/test_ur26_init_fc_payloads.py
  tests/test_fc_backend_corrective.py -q` → **83 passed**.
- `pytest tests/test_fc_backend_corrective.py -q` → **26 passed**.
- `python -m compileall -q services/factcheck_service.py
  services/factcheck_planner.py` → OK.
- `git diff --check` → OK.

## RED на базе (r2, отдельный worktree `30ec9a024`)

Новый файл `test_fc_trust_fct221_corrective.py` (11 тестов): **10 failed,
1 passed** (положительный контроль structural refs). В числе падающих —
новые `test_synthesized_snippet_only_part_is_downgraded_single_claim`,
`..._multi_claim` и `test_fc04_marker_survives_aggregate_downgrade`.
Историческая r1-версия того же файла (8 тестов) на базе давала 7 failed / 1 passed.

## Оставшиеся границы (честно)

- **`check_claim_envelope(retrieval=None)` после F2 в принципе не способен
  дать положительный вывод** для качественного тезиса: структурных refs/
  пассажей на этом пути нет, сырой `search_text` доказательством не является.
  Это осознанно принятая консервативность требования F2 (tool-маршрут
  `tool_router`), а не скрытый дефект; при необходимости положительного
  вывода tool-путь должен проходить через planner отдельной задачей.
- **Refuted/mixed по неоткрытому сниппету понижаются.** Планировщик открывает
  только `supports`/`qualifies`; противоречащий кандидат остаётся
  `snippet_only` и прямым доказательством не является. Поэтому часть,
  покрытие которой помечено `refuted`/`mixed`, но чья вторая сторона —
  неоткрытый сниппет, теперь честно становится `insufficient_evidence` с
  `gap_note`. Сценарий 8 приёмки обновлён под это поведение. Чтобы `refuted`
  снова стал достижим, нужна отдельная задача на открытие/валидацию
  противоречащих кандидатов (вне scope FCT-221 corrective).
- O2 (review r1): model-часть, текст которой не совпал ни с одним
  coverage-claim, по-прежнему не валидируется — предсуществующее, вне scope.
- O4: минимальная длина цитаты не задана (контракт `decisions.md` §2.1
  минимума не требует) — остаточный риск гейминга, не дефект правки.
- FCT221-F3 (публичная подпись «первоисточник») остаётся остаточным
  non-blocking разрывом исходного ревью; в этой правке не затрагивался.
- Проверка code-level на реальных стадиях с двойниками только внешних
  границ (поиск/сеть/LLM); живой Telegram/провайдерный E2E и production не
  выполнялись — это задача независимого ревью/деплоя.
- Deploy/SSH/push не выполнялись.
