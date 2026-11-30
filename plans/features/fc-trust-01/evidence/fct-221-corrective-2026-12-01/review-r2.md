# FCT-221 corrective — независимое ревью r2 (delta)

Дата: 2026-12-01
Роль: независимый Reviewer (read-only по продукту; без SSH/deploy/push)
Кандидат: `3c22212871cad1fb0a0bc5d10e842bfdce45cd48`, tree `6707d27e9f090bedaccbb8b5d8cf3fdd6e505557`,
parent `5ee318b6190a58e272c9c00b32e100552dbf08a4`, base `30ec9a024c5e80170ae6c2702481c82a9873aaa4`
(tree `a66a41c09efb6250de9930891f9ba4da9d36c56f` = deployed 2.58.276).
Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\fc-trust-fct-221-corrective-28403fe85212-28b70e91` (clean).
Предыдущее ревью: `review-r1.md` (commit `0b840bfb5`, SHA-256
`E32AA53F36147B9FAFD022C48EB5C158026895BE8C11D8EB74824D7948B06B4D`).

## Вердикт

**APPROVED_FOR_RELEASE_PREPARATION.**

Оба blocking-находки r1 закрыты и проверены независимо: synthesized positive-часть больше не
зависит от наличия пассажа и понижается при snippet-only evidence (single/multi-claim), FC-04.7
маркер восстановлен, три ранее красных оракула обновлены честно и зелёные. Заявленная граница
`refuted`/`mixed` по неоткрытым сниппетам — допустимая консервативная граница (обоснование ниже),
не блокер; проверенная (открытая) опровергающая ветка остаётся достижимой end-to-end.

## FCT221R1-F1 — закрыт

`services/factcheck_service.py:2991-3018`: synthesized-ветка больше не использует
`require_binding`/`syn_has_passage`; positive-часть остаётся только при метрической привязке
`number:<метрика>+<единица>` (`:3011-3012`), иначе `insufficient_evidence` + `gap_note`
(`:3013-3018`). `basis*` по-прежнему снимает гейт через `has_logical_basis` (`:2992`) — это
существующее owner-исключение для формального вывода (FC-04). Иных путей удержать synthesized
positive без привязки нет: metric — единственный положительный выход гейта.

Независимые пробы (temp, вне product/tests; реальный `run_retrieval` с двойниками только
поиска/сети):

```text
snippet-only single claim: cov confirmed, ev-1 supports opened=False snippet_only=True
  merge(top=supported, parts=()) -> top insufficient, part insufficient, binding='', gap=True,
  marker positive_without_direct_support=True
opened direct qualitative:  merge(top=supported, parts=()) -> part insufficient + gap
  (явная часть с дословной цитатой -> supported/quote)
metric exception:           synthesized supported + basis number:0,5+percent -> supported/metric
basis exception:            uncertainty basis* -> supported (binding='')
multi-claim:                c1 snippet-only + c2 opened с цитатой -> c1 insufficient, c2 supported/quote,
                            top insufficient (FC-04.5)
```

Новые тесты реального пути: `test_synthesized_snippet_only_part_is_downgraded_single_claim`
(`tests/test_fc_trust_fct221_corrective.py:222-240`),
`..._multi_claim` (`:243-280`), плюс сохранён `test_synthesized_part_is_not_unconditionally_supported`
(`:206-219`). На базе `30ec9a024` новый файл даёт **10 failed, 1 passed** (положительный контроль
`test_structural_refs_still_back_positive`) — заявленный RED подтверждён.

## FCT221R1-F2 — закрыт

Три оракула обновлены к новому контракту, assert'ы не ослаблены и не спец-кейснуты:

- `tests/test_asap8_v6_p1_d10_temporal.py:409` — теперь `insufficient_evidence` +
  `unbacked_positive` + все части `insufficient`; проверки «pipeline жив, даты честно failed»
  сохранены (`:411-414`).
- `tests/test_ur26_init_fc_payloads.py:586` — `v=insufficient_evidence`, `dg=unbacked_positive`;
  раздельные маркеры оценки/публикации и `clock_included` проверяются как раньше.
- `tests/test_evol_fc_evidence_style.py:761-799` — положительная часть несёт дословную цитату
  реального пассажа открытой страницы S&P; стилевые/структурные проверки сценария сохранены.

Проверка на базе с обновлёнными тестами: **4 failed, 89 passed, 7 skipped** — падают именно
asap8, ur26, `test_fc_trust_verdict.py::test_negative_control_old_mapping_does_not_recreate_false_mixed`
и `test_fc_trust_acceptance.py::test_s7_08...`; т.е. обновления фиксируют новое поведение, а не
проходят на обоих деревьях.

Дополнительно проверены `test_fc_trust_verdict.py` (mixed с метрической привязкой обеих сторон;
negative-control доказывает, что synthesized-гейт не даёт ложный mixed) и
`test_fc_trust_acceptance.py` (4/2 открывает 4 источника и цитирует их; refuted/mixed по
неоткрытым сниппетам честно понижаются). `corrective.md:114-118` теперь корректно перечисляет
реальные провалы r1 (три теста + FC-04.7), а не «единственный предсуществующий».

## FC-04.7 — исправлен

`services/factcheck_service.py:3150-3185`: маркер `positive_without_direct_support` ставится,
если модель заявила `supported`/`mixed` без прямого `supports` даже когда агрегатор уже понизил
top (`factual`/`model_factual`); `direct_exists` по-прежнему требует не-snippet supports.
`refuted` намеренно не входит в условие (у него нет supports по определению).

- `test_fc04_marker_survives_aggregate_downgrade` (`tests/test_fc_trust_fct221_corrective.py:337-370`)
  красный на базе (входит в 10 failed) и зелёный на кандидате.
- `tests/test_fc_backend_corrective.py::test_fc04_positive_verdict_without_direct_support_downgraded`
  зелёный: `26 passed` (было 1 failed/25 passed на r1 и базе).
- Mixed-гейт не ослаблен: `pytest tests/test_fc_trust_relation_binding.py -k "mixed or refuted or
  quote or metric"` → **27 passed**; независимая проба: mixed с цитатой одной стороны →
  `insufficient`, с обеими → `mixed`/`quote`; refuted с дословной цитатой открытого contradict →
  `refuted`/`quote`.

## Критический вопрос: refuted/mixed по неоткрытым сниппетам

**Оценка: допустимая консервативная граница, не blocking.**

1) По действующему evidence-контракту (FCT-603/§2.4, `decisions.md` §2.1, требование r1 F1)
   неоткрытый сниппет — не прямое подтверждение и не прямое опровержение; на базе явная
   refuted/mixed-часть с snippet-only evidence уже понижалась (`_direct` исключает
   `snippet_only`). Единственная достижимость refuted/mixed на сниппетах шла через тот самый
   synthesized-hole, который закрывает эта правка. То есть r2 убирает ложную достижимость, а не
   проверенную возможность.
2) Проверенная ветка остаётся достижимой end-to-end. Независимая проба на реальном
   `run_retrieval`: сниппет нейтрален по направлению (кандидат supports → открывается), а
   открытая страница противоречит → `cov.outcome=refuted`, `ev-1 contradicts opened=True`;
   `merge` с цитатой даёт `refuted`/`metric`. Аналогично mixed при двух открытых сторонах
   (`budgets_enabled=False, primary_fetches=None`): `conflicting_evidence`, обе стороны opened,
   итог `mixed`/`metric`. Значит система по-прежнему различает support/refutation, когда источник
   реально прочитан.
3) Для неоткрытого сниппета честный исход — `insufficient_evidence` с конкретным `gap_note`, что
   соответствует FC-04 («refuted = относящиеся доказательства против», а не сниппет) и FC-05
   (неполная проверка не даёт ложное опровержение).
4) Граница ограничена и зафиксирована: планировщик открывает только `supports`/`qualifies`
   (`services/factcheck_planner.py:3467-3470`), поэтому прямо противоречащий кандидат-сниппет не
   открывается; при бюджетах ON лимит `min(primary_fetches, n_claims)` даёт примерно одно
   открытие на часть, что ограничивает и per-claim mixed. Follow-up (вне scope FCT-221):
   добавить `EVIDENCE_ROLE_CONTRADICTS` в fetch-eligibility и end-to-end приёмку refuted/mixed на
   открытых страницах; отдельно пересмотреть fetch-cap. Это не основание возвращать ложное
   опровержение по сниппету.

## Наблюдения (non-blocking)

- **O1.** End-to-end положительная приёмка refuted/mixed на неоткрытых сниппетах заменена на
  честное понижение (`test_s7_08`, сценарий FCT-164). Механика mixed/refuted покрыта merge-тестами
  и независимой пробой; восстановление end-to-end положительного покрытия — в follow-up из п.4.
  Acceptance-сценарий 4/2 использует `resolve_factcheck_limits=OFF`; при дефолтном бюджете
  подтверждений будет меньше — вопрос тюнинга лимита, не корректности.
- **O2.** Несопоставленная model-часть без coverage-claim по-прежнему не валидируется (r1 O2,
  предсуществующее, вне scope).
- **O3.** Минимальная длина цитаты не задана (r1 O4; контракт `decisions.md` §2.1 минимума не
  требует) — остаточный риск гейминга.
- **O4.** `check_claim_envelope(retrieval=None)` (tool-маршрут) остаётся консервативным по F2;
  это теперь явно зафиксировано в `corrective.md:150-155`.

## Команды и измеренные результаты

Интерпретатор `C:\Code\Python\adminbot\.venv\Scripts\python.exe`; прогоны в worktree кандидата.

- `pytest tests/test_fc_trust_fct221_corrective.py -q` → **11 passed**.
- `pytest tests/test_fc_trust_relation_binding.py tests/test_fc_trust_retrieval.py
  tests/test_fc_trust_verdict.py tests/test_fc_trust_s1_contract.py
  tests/test_fc_trust_assertion_kind.py tests/test_fc_trust_acceptance.py
  tests/test_fc_trust_fct221_corrective.py tests/test_fc_backend_corrective.py -q`
  → **234 passed, 7 skipped**.
- `pytest tests/test_fc_trust_*.py -q` → **348 passed, 7 skipped**.
- `pytest tests/test_factcheck_*.py -q` → **621 passed**.
- `pytest tests/test_asap8_v6_p1_d10_temporal.py tests/test_evol_fc_evidence_style.py
  tests/test_ur26_init_fc_payloads.py tests/test_fc_backend_corrective.py -q` → **83 passed**.
- `pytest tests/test_fc_backend_corrective.py -q` → **26 passed**.
- RED на базе (отдельный worktree `30ec9a024`, новый файл): **10 failed, 1 passed**; обновлённые
  оракулы на базе: **4 failed, 89 passed, 7 skipped**.
- `git diff --check 30ec9a024 3c222128` → 0; `compileall` service/planner/new test → 0.
- r2-дельта: ровно **8 файлов** (`corrective.md`, `factcheck_service.py`, asap8, evol, acceptance,
  fct221-тест, verdict, ur26); совокупно от базы — 12 (8 r1 + 4 r2). Посторонних правок нет:
  service-диф — только synthesized-гейт и FC-04.7. Worktree clean; tree
  `6707d27e9f090bedaccbb8b5d8cf3fdd6e505557`, parent `5ee318b61`.

## Ограничения

- Code-level ревью точного дерева; SSH/прод/deploy не использовались, identity задеплоенного
  runtime не проверялась (base = deployed 2.58.276 по постановке).
- Живой Telegram/провайдерный E2E не выполнялся; поведение проверено реальными стадиями с
  двойниками только внешних границ. UI-изменений нет.
- Продукт/тесты/очередь не редактировались; изменён только этот файл.

## Итог

r1-F1 и r1-F2 закрыты, FC-04.7 восстановлен, тесты обновлены честно, scope чистый. Граница
refuted/mixed по неоткрытым сниппетам — осознанная консервативная граница, проверенная
опровергающая ветка достижима; follow-up на открытие contradict-кандидатов и end-to-end
refuted/mixed зафиксирован. Кандидат готов к подготовке релиза.