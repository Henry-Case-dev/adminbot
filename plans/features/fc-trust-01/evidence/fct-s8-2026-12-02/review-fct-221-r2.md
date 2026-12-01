# FCT-221 — независимая перепроверка на задеплоенных байтах 2.58.290

Дата: 2026-12-02
Роль: независимый Reviewer (read-only по продукту; без deploy/SSH/push правок)
Задеплоенный кандидат: `24d7c24392d5558d9c5f6d44a66bcb23b135022b`, tree
`d0f4cc483cb2a10568bea40dd80a59a3a32ef0ba`, branch `release/2.58.290`
(identity зафиксирована в `plans/reports/release-2.58.290-delivery.md:10-12` и
`plans/workflow_state.md:13,18`).
Проверяемое исправление: `3c22212871cad1fb0a0bc5d10e842bfdce45cd48`, tree
`6707d27e9f090bedaccbb8b5d8cf3fdd6e505557`; доставлено в 2.58.277
(`56fcd0a393fe2aafaa4b05010b8695b8bfcc0376`, tree `bd733ccb8`).
Ранее: независимое ревью r2 `plans/features/fc-trust-01/evidence/fct-221-corrective-2026-12-01/review-r2.md`
(commit `b4d59fc59`, sha256 `35043157…`) — APPROVED_FOR_RELEASE_PREPARATION,
blocking=[].
Worktree проверки: `…\worktrees\c742e4de9e92c489\fct221-r2-verify-2026-12-02-57b122b5695c-b0053c6f`.

## Вердикт

**NOT_CONFIRMED** — один блокирующий дефект в п.5 задания (refuted на уровне
итогового вердикта). Пункты 1–4 подтверждены независимо; сам corrective
доставлен и работает для тех дефектов, которые он заявлял.

## Как получены байты

- `git merge-base --is-ancestor 717126da7 56fcd0a3` = true; patch-id
  `3c2221287` == patch-id `717126da7` (`318cb98d…`) — ре-ленд corrective в
  2.58.277 идентичен кандидату.
- `git diff --stat 3c2221287 24d7c2439 -- services/factcheck_service.py` =
  **16 insertions / 5 deletions**, и весь диф — только
  `task_call_kwargs("factcheck.analysis")` / `("factcheck.verbalize")`
  (role-маршрутизация 2.58.278+). Ни одного изменения логики merge/gate.
- `git diff 24d7c2439 bac929b20 -- services/ handlers/ web/ config/ tests/`
  пуст (tip релизной ветки отличается от задеплоенного кандидата только
  docs-коммитом ревью). Файлы сервиса: `git rev-parse
  <commit>:services/factcheck_service.py` совпадает (`f8a084595…`).
- Живой SSH/прод-чек не выполнялся (см. «Ограничения»); identity взята из
  delivery-записи, а продуктовые байты подтверждены сравнением коммитов.

## Что проверено и подтверждено

### 1. Лексическое пересечение ≠ доказательство — CONFIRMED

Независимая проба на реальных функциях:
`claim_relevance(overlap_text, claim_text=CLAIM, require_anchor=True)` даёт
`role=background_only`, `basis=('word_overlap_only',)`, `word_hits=3`;
`_recall_role` → `low_overlap`; реальный
`build_retrieval_plan → run_retrieval` с таким сниппетом даёт **0 bound
evidence**, outcome `insufficient_evidence`; `merge_claim_coverage` даёт
`top=insufficient_evidence`, часть `insufficient_evidence`,
`positive_without_direct_support`.

### 2. URL/fetch ≠ первоисточник — CONFIRMED

`classify_source_kind` — по происхождению домена/пути, не по факту открытия:
`https://www.nasa.gov/…` → `primary`, `https://example.edu/…` → `primary`,
`https://lenta.ru/…` и `https://forum.example/…` → `secondary`.
`fetch_primary_evidence(url, fetch_text=…)` возвращает
`source_kind=classify_source_kind(url)`; успешный fetch `.gov` даёт `primary`,
fetch новостного/форумного URL — `secondary` (повышения до primary нет,
комментарий FC-03.3 в коде).

### 3. Сырой search_text ≠ evidence — CONFIRMED

`_evidence_delivery(None, fallback_results=raw_pack)` возвращает строки с
`raw_search_text=True` (1/1); `_downgrade_unbacked_positive` на таком positive
даёт `insufficient_evidence` + `uncertainty.unbacked_positive` + `gap_note` у
частей. `merge_claim_coverage` сырые строки пассажем не считает
(`if row.get("raw_search_text"): continue`).

### 4. Quote binding на реальном пути планировщика — CONFIRMED

Реальный `run_retrieval` (двойники только поиска/сети) на подтверждающем
источнике: `ClaimEvidence(evidence_id="ev-1", role="supports", opened=True,
snippet_only=False, note="", passage="Правительство перенесло …")` — пассаж
заполняется из `EvidenceRef.support` (`factcheck_planner.py:3029-3034`), `note`
остаётся пояснением/пустым.
`merge_claim_coverage`:
- выдуманная цитата → часть `insufficient_evidence`, `relation_binding=""`;
- дословная цитата из пассажа → `supported`, `relation_binding="quote"`;
- цитата, равная тексту `gap_note` («число/сумма тезиса в источнике не
  найдены»), → `insufficient_evidence`, `relation_binding=""` — то есть merge
  действительно читает пассаж, а не `note`.

### 5. Refuted/mixed — ЧАСТИЧНО, блокирующий дефект ниже

- Открытая противоречащая страница (snippet supports → страница contradicts):
  coverage `refuted`, evidence `contradicts`, `opened=True`; merge явной
  refuted-части → `refuted`, binding `metric` (для тезиса с числом).
- Mixed при двух открытых сторонах: coverage `conflicting_evidence`,
  `supports`+`contradicts` обе `opened=True`; merge → `mixed`, binding
  `metric`.
- Неоткрытый противоречащий сниппет (`primary_fetches=0`): coverage
  `refuted`, evidence `contradicts`, `opened=False`, `snippet_only=True`;
  refuted-часть → `insufficient_evidence` с `gap_note`. Это совпадает с
  review r2 на уровне **части**.

## FCT221-R3-F1 (blocking) — итоговый `refuted` удерживается неоткрытым сниппетом

**Ожидаемо** (FC-04 «refuted = относящиеся доказательства против», FCT-603/§2.4
«неоткрытый сниппет — не прямое подтверждение/опровержение»; review r2 §
«Критический вопрос» п.3: «для неоткрытого сниппета честный исход —
`insufficient_evidence`»; `corrective.md:156-163`: «Refuted/mixed по
неоткрытому сниппету понижаются»): при единственном неоткрытом
противоречащем сниппете итоговый вердикт не должен оставаться `refuted`.

**Фактически** (реальный `FactCheckService.check_claim_envelope` с реальным
`run_retrieval`, LLM-двойник только на стадиях verdict/validator):

```text
retrieval coverage: refuted [('contradicts', opened=False, snippet_only=True, 'ev-1')]
analyst JSON: factual_verdict=refuted, parts=[{refuted, refs=[ev-1]}]
final top verdict: refuted
parts: [('insufficient_evidence', RelationBinding='', gap=True)]
evidence rows: [('ev-1', relation='contradicts', opened=False, raw_search_text=False)]
```

То есть часть честно понижена, но `run.verdict.factual_verdict` остаётся
`refuted`; в verbalizer-payload `verdict` = человеческая формулировка refuted
(`_human_factual_verdict`), а `parts` — «недостаточно». Пользователь может
получить «опровергнуто/не подтверждается» по источнику, который не открывали.

**Механизм:**
- `_downgrade_unbacked_positive` (factcheck_service.py:3253-3289) срабатывает
  только когда нет ни одной не-raw evidence-строки; неоткрытый сниппет —
  обычная структурная строка (`raw_search_text=False`), поэтому она считается
  backing и понижения нет.
- FC-04.7 guard (:3163-3185) проверяет только `supported`/`mixed` и
  `direct_exists` по `supports`; `refuted` намеренно исключён (review r2), и
  прямого contradict он не требует.
- `_aggregate_factual_verdict(top="refuted", parts=[insufficient])` возвращает
  `refuted`: понижение top при несовпадении с частями реализовано только для
  `supported` (`temporal_factcheck.py:737-744`).

**Предсуществование:** тот же прогон на базе `30ec9a024` даёт идентичный
результат (`top=refuted`, часть `insufficient`) — дефект не внесён 2.58.277,
но он опровергает заявление review r2/corrective.md о «честном insufficient»
для неоткрытого сниппета и оставляет зеркальную подмену «сниппет = опровержение».

**Тестовый пробел:** ни один тест не проверяет понижение **итогового**
`refuted`; `test_fc_trust_acceptance.py::test_s7_08` использует модель с
top=`supported`, поэтому сценарий не задевает (`merged.factual_verdict !=
"mixed"` и часть insufficient проходят). Новый файл
`test_fc_trust_fct221_corrective.py` покрывает части, не top-refuted.

**Влияние:** ложное публичное «опровергнуто» без прочитанного источника —
тот же класс, что FCT-221 п.1 (сниппет не доказательство), в обратную сторону;
для фактчека это существенная продуктовая ошибка.

**Ожидаемое исправление (не выполнялось):** симметричный серверный guard в
`merge_claim_coverage`/`_aggregate_factual_verdict`: `factual == "refuted"`
(без `basis*`) допустим только при наличии refuted-части или прямого
(не-snippet) contradicting evidence; иначе `insufficient_evidence` + `gap_note`.
Добавить real-path тест: неоткрытый contradict + analyst top refuted → итог
`insufficient_evidence`.

## Строки карты

- **FCT-221 — не переносить в VERIFIED как единую строку.** Три именованные
  подмены (лексика, URL/fetch, raw search_text) и quote-binding подтверждены
  этим файлом, но п.5 (refuted verdict path) не подтверждён. Варианты для
  Orchestrator: (а) отдельный малый corrective на top-refuted и повторная
  перепроверка; либо (б) явно сузить строку FCT-221 до трёх подмен, связать её
  с этим evidence и завести FCT221-R3-F1 отдельной задачей с честным статусом.
- **FCT-225 — не подтверждается.** `requirements-map.json` fc-trust-01 всё ещё
  `deployed_commit=8daef97c8`, `deployed_version=2.58.275`; ни одна `requirements-map` в
  `plans/` не ссылается на `24d7c2439`/2.58.290; FCT-224 и FCT-225: `status=PENDING`, `evidence=[]`.
  Сверка карт с deployed SHA не выполнена (это и есть содержание FCT-225).
- **FCT-227 — записи о релизах есть, но не как завершение S8.** Есть
  `plans/reports/release-2.58.277-delivery.md` (+ delta review) и
  `release-2.58.290-delivery.md` (+ review/assembly) с коммитами, health,
  rollback, диском и честными ограничениями; причина и до/после — в
  `…/fct-221-corrective-2026-12-01/corrective.md` и review r2. Процессная часть
  подтверждаема.
  Как «завершение FC-TRUST S8» строку нельзя закрывать до диспозиции
  FCT221-R3-F1; F1 нужно добавить в remaining constraints/next task отчёта.

## Команды и результаты (worktree 24d7c2439, venv C:\Code\Python\adminbot\.venv)

- `pytest tests/test_fc_trust_fct221_corrective.py tests/test_fc_trust_acceptance.py tests/test_fc_trust_verdict.py tests/test_fc_trust_relation_binding.py -q`
  → **92 passed, 7 skipped** (все skip — live-only сценарии acceptance: Telegram/провайдеры/прод, помечены в `-rs`).
- все файлы `tests/test_fc_trust_*.py` (переданы списком) → **348 passed, 7 skipped**.
- все `tests/test_factcheck_*.py` + `test_asap8_v6_p1_d10_temporal.py` + `test_evol_fc_evidence_style.py` + `test_ur26_init_fc_payloads.py` + `test_fc_backend_corrective.py` (списком) → **709 passed**.
- RED-контроль оракула: тот же `test_fc_trust_fct221_corrective.py` на базе
  `30ec9a024` (temp-worktree, файл скопирован и удалён после прогона) →
  **10 failed, 1 passed** — тесты действительно различают реализации.
- Независимые пробы (temp, вне product/tests): `claim_relevance`/
  `run_retrieval`/`merge_claim_coverage`/`fetch_primary_evidence`/E2E
  `check_claim_envelope`; ключевые выводы приведены выше.
- `git diff 24d7c2439 bac929b20 -- services/ handlers/ web/ config/ tests/` →
  пусто; `git diff --stat 3c2221287 24d7c2439 -- services/factcheck_service.py`
  → 16/5 (только role kwargs).

## Ограничения

- Code-level проверка точного дерева; SSH/прод/deploy не использовались.
  Identity `24d7c2439`/2.58.290 взята из delivery-записи; независимо
  подтверждено, что продуктовые байты релизной ветки равны кандидату.
- Живой Telegram/провайдерный E2E не выполнялся; поведение проверено реальными
  стадиями с двойниками только внешних границ (поиск/сеть/LLM), как и в
  исходном ревью.
- UI-изменений нет; продукт, тесты, карты и очередь не редактировались —
  изменён только этот файл.

## Итог

Corrective `3c2221287` доставлен в 2.58.277 и присутствует в 2.58.290 без
изменений логики; пункты 1–4 и поведение **частей** refuted/mixed подтверждены.
Блокирует закрытие FCT-221 только FCT221-R3-F1: итоговый `refuted`
удерживается неоткрытым сниппетом (часть при этом понижается), что
противоречит заявленной консервативной границе и допускает ложное публичное
опровержение. Требуется симметричный guard либо явная диспозиция с сужением
строки.
