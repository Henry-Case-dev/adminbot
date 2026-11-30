# FCT-221 corrective — независимое ревью r1 (F1/F2)

Дата: 2026-12-01
Роль: независимый Reviewer (read-only по продукту; без SSH/deploy/push)
Кандидат: `5ee318b6190a58e272c9c00b32e100552dbf08a4`, tree `7adeeadc416b9d550871f0cb6caa96a5b1dc964c`,
parent/base `30ec9a024c5e80170ae6c2702481c82a9873aaa4` (tree `a66a41c09efb6250de9930891f9ba4da9d36c56f` = deployed 2.58.276).
Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\fc-trust-fct-221-corrective-28403fe85212-28b70e91` (clean).
Исходное ревью: `../fct-s8-2026-11-30/review-fct-221.md`, SHA-256 `63A2636D9C434931B9BFFC2DA079AFA85FCF39D6953F773D4AFF5C87AF1B1AEE` (пересчитано, совпадает).

## Вердикт

**NEEDS_FIXES.**

F1 на пути с ОТКРЫТЫМ (direct) evidence исправлен и проверен: цитата проверяется по реальному
пассажу, выдуманная цитата понижает часть, дословная даёт `supported`/`quote`, mixed требует
обе стороны, synthesized-часть с direct-пассажем понижается. F2 по букве выполнен: сырые строки
`search_text` помечаются и не держат positive; структурные refs positive держат.

Однако (1) synthesized-часть остаётся `supported`/`mixed` **без какой-либо привязки**, когда у
тезиса нет direct-evidence (snippet-only) — это подкласс ровно того дефекта, который закрывал F1;
и (2) три существующих теста, зелёных на базе, краснеют на кандидате, а отчёт утверждает, что
провал только один и предсуществующий.

## Что проверено и работает

### F1 — реальный пассаж вместо `note` (direct-путь)

- `ClaimEvidence.passage` добавлен (`services/factcheck_planner.py:524-528`) и заполняется из
  `EvidenceRef.support` в `_finalize_claim` (`:3034`). `passage` — это реальная выдержка
  retrieval-слоя (`search_candidates` → title+snippet, `fetch_primary_evidence` → passage
  открытой страницы, `factcheck_planner.py:1880-1908`, `:2068-2088`); claim/цитата модели в
  `support` не попадает, «тривиально скопировать выдуманную цитату в пассаж» нечем.
- `merge_claim_coverage` строит `passage_by_id` из `ClaimEvidence.passage` и (для durable-строк)
  `support`, исключая `raw_search_text` (`services/factcheck_service.py:2942-2958`);
  `_quote_bindings` сверяет цитату только с этим пассажем (`:2882-2900`), `note` больше не
  участвует (`grep` по `factcheck_service.py`: обращений к `.note` для привязки нет).
- Независимые пробы (temp, вне product/tests):
  - цитата есть в `note`, но НЕ в `passage` → `insufficient_evidence`, `relation_binding=""`,
    `gap_note` есть;
  - дословная подстрока `passage` → `supported` + `relation_binding="quote"`;
  - mixed с цитатой только одной стороны → `insufficient_evidence`; с обеими → `mixed`/`quote`;
  - на реальном `run_retrieval` (двойники только поиска/сети) выдуманная цитата → `insufficient`
    с `gap_note`, дословная → `supported`/`quote`; synthesized-часть при direct-пассаже без
    цитаты → `insufficient`; положительный контроль structural refs проходит.
- RED на базе подтверждён: новый файл на `30ec9a024` — **7 failed, 1 passed** (положительный
  контроль), изменённые фикстуры `test_fc_trust_relation_binding.py` — **13 failed** (`TypeError:
  unexpected keyword 'passage'`) из 93. Совпадает с заявлением Builder.

### F2 — raw `search_text` не evidence

- `_evidence_delivery` помечает `raw_search_text=True` строки из `evidence_rows_from_results`,
  включая деградацию `evidence_rows_from_refs` при пустых выдержках
  (`services/factcheck_service.py:520-537`); структурные строки получают `False`
  (`:552-563`). `evidence_rows_from_refs` пропускает refs без support
  (`services/temporal_factcheck.py:1581-1584`), поэтому смешанного «наполовину raw» набора нет.
- `_downgrade_unbacked_positive` считает backing только по не-raw строкам, понижает positive
  части с `gap_note` и `uncertainty.unbacked_positive` (`services/factcheck_service.py:3248-3284`).
  Проверено: raw-строки → `insufficient` + gap; структурные refs → `supported` (positive control).
- Лишний ключ `raw_search_text` durable-запись не ломает: INSERT идёт по явным колонкам
  (`services/database.py:5177-5199`), `enrich_evidence_dates` копирует dict с ключами
  (`services/temporal_factcheck.py:1471-1479`).

### Кандидат/скоуп

- diff ровно 8 файлов, как заявлено; worktree чистый; `git diff --check` — 0; `compileall` — 0;
  удалённых тестов нет (только правки фикстур + новый файл).

## Findings

### FCT221R1-F1 (blocking) — synthesized positive-часть без привязки при snippet-only evidence

**Ожидаемо** (FCT-221 п.1; FCT-192 §2.3; FCT-603/§2.4; `corrective.md:29-34` — «синтезированные
части проходят тот же `has_passage`-гейт»; «смешанная часть требует привязки обеих сторон»):
positive-часть (`supported`/`refuted`/`mixed`) без direct-evidence и без валидной привязки
(цитата/метрика) обязана понижаться до `insufficient_evidence` с `gap_note`. Неоткрытый сниппет
(`snippet_only`) не является прямым подтверждением.

**Фактически:** в synthesized-ветке `services/factcheck_service.py:2991-3031`:
`syn_cited = set(bound) & direct_ids` (`:3001`), `require_binding = bool(syn_side)` (`:3016`),
понижение только в `elif require_binding and syn_has_passage` (`:3019`). Если единственное
подтверждение — `snippet_only`, то `direct_ids` пуст → `require_binding=False`, `syn_has_passage=False`
→ понижения нет. Часть остаётся positive с `relation_binding=""` и без `gap_note`. Для `mixed`
симметрично: `require_binding=True`, но при отсутствии direct-ids на обеих сторонах понижения нет.
Явная часть в той же ситуации понижается корректно (`backed = bool(supporting_ids)`,
`:3054-3065`), т.е. гейты НЕ эквивалентны.

**Независимое воспроизведение (реальный `run_retrieval`, `FactcheckLimits(primary_fetches=0)` —
штатный предел, также достижимо при неудачном/off-topic fetch):**

```text
outcome: confirmed | ev-1 supports opened=False snippet_only=True
merge(verdict top=supported, parts=())
-> top: insufficient_evidence (только из-за FC-04.7)
-> part: supported, relation_binding='', gap_note=False, refs=['ev-1']
```

Multi-claim (c1 snippet-only confirmed + c2 opened supports с дословной цитатой; модель вернула
часть только по c2):

```text
top: supported
 part c2: supported, binding='quote'
 part c1: supported, binding='', gap_note=False, refs=['ev-1']   <-- без привязки
```

`FC-04.7` не спасает: `direct_exists` есть по c2, top остаётся `supported`. Синтезированные
части создаются в `merge` уже ПОСЛЕ `_downgrade_unbacked_positive`, поэтому серверный guard их не
перепроверяет. Рендер показывает per-part статус (`services/factcheck_renderer.py:541-556`), т.е.
пользователь видит «подтверждается» у тезиса, подтверждённого только неоткрытым сниппетом.

**Влияние:** это тот же класс подмены «ссылка/сниппет = доказательство», который закрывал F1, для
synthesized-ветки. Новый тест `test_synthesized_part_is_not_unconditionally_supported`
(`tests/test_fc_trust_fct221_corrective.py:184-197`) покрывает только direct-пассаж и дефект не
ловит.

**Минимальное исправление:** в synthesized-ветке требовать то же `backed`, что и в явной:
для `supported`/`refuted` — непустой `syn_side` по direct (non-snippet) evidence; для `mixed` —
обе стороны; при отсутствии — `insufficient_evidence` + `gap_note`. Добавить тест на реальном
planner с snippet-only coverage (`primary_fetches=0` или отклонённый fetch).

### FCT221R1-F2 (blocking) — три существующих теста краснеют на кандидате; отчёт о провалах неверен

Зелёны на базе `30ec9a024` в одиночном прогоне, краснеют на кандидате в одиночном прогоне:

| Тест | База | Кандидат | Причина |
|---|---|---|---|
| `tests/test_asap8_v6_p1_d10_temporal.py:409` (`test_verdict_reached_with_garbage_dates`) | 23 passed | 1 failed, 22 passed (supported → insufficient) | F2: `check_claim_envelope(retrieval=None)`, positive держался на raw `search_text` |
| `tests/test_evol_fc_evidence_style.py:799` (`test_sc10_partial_verdict_live_style_within_structure`) | 24 passed | 1 failed, 23 passed (`len(supported)==1` → 0) | F1: positive-часть без `evidence_quotes` теперь понижается |
| `tests/test_ur26_init_fc_payloads.py:586` (`test_temporal_verdict_event_separation_markers`) | 10 passed | 1 failed, 9 passed (supported → insufficient) | F2: тот же internal-путь; меняется и `decision`-маркер события (`dg=unbacked_positive`) |

Это прямое следствие заявленного контракта (F1/F2), т.е. оракулы устарели, но корректива обязана
их обновить/честно вывести из эксплуатации с сохранением покрытия (asap8 — «pipeline жив,
даты честно failed»; ur26 — раздельные маркеры + `dg=unbacked_positive`; evol sc10 — дословная
цитата открытого пассажа, как сделано в acceptance). Вместо этого в отчёте
(`corrective.md:87-94`) указан «единственный провал» `test_fc_backend_corrective`; он
действительно предсуществующий (1 failed/25 passed и на базе, и на кандидате), но утверждение
«других провалов нет» неверно. Затронутые файлы Builder не запускал (не входят в выбранные
`test_fc_trust_*`/`test_factcheck_*`).

**Влияние:** HEAD кандидата оставляет красный набор на затронутой поверхности; приёмочные
доказательства неполны и вводят в заблуждение относительно реального влияния F2 на живой
internal-путь.

## Наблюдения (non-blocking)

- **O1. `check_claim_envelope(retrieval=None)` — не только «сбой планировщика».** Это штатный
  путь tool-маршрута (`services/tool_router.py:6157-6160`, v2 `fact_check`). После F2 качественные
  тезисы на этом пути не могут стать `supported`/`refuted` (только `insufficient` или `basis*`):
  структурных refs/пассажей там нет. Это следует из требования F2, но в отчёте не раскрыто;
  продуктовое решение (принять консервативность либо провести tool-путь через planner) должно быть
  явно зафиксировано, а не вытекать молча.
- **O2. Несопоставленная model-часть не валидируется.** Часть модели, текст которой не совпал ни с
  одним coverage-claim, остаётся в `parts` как `supported` без refs/привязки (проба: top
  `insufficient` из-за FC-04.7, часть — `supported`). Предсуществующее, F1-фиксом не затронуто;
  тот же инвариант «positive без привязки» стоит закрыть отдельно.
- **O3. Изоляция тестов.** Широкий batch factcheck-файлов даёт 26 failed/1138 passed/7 skipped на
  кандидате и 17 failed/1139 passed/7 skipped на базе (те же acceptance/rlr/ur26 файлы падают и
  там) — предсуществующая cross-file загрязнённость, не вызвана кандидатом. Новые тесты в этом
  batch тоже краснеют (`build_retrieval_plan` → None после предшествующих модулей), но в
  выбранных focused-наборах проходят; это не блокер кандидата, но новые тесты не устойчивы к
  текущему долгу изоляции.
- **O4. Минимальная длина цитаты не задана.** Контейнмент подстроки без минимума: тривиальная
  цитата (например, «и») технически «дословна» и привязывает часть. Контракт (`decisions.md`
  §2.1) минимума не требует; остаточный риск гейминга, не дефект данной правки.

## Команды и измеренные результаты

Интерпретатор: `C:\Code\Python\adminbot\.venv\Scripts\python.exe`; прогоны в worktree кандидата.

- `pytest tests/test_fc_trust_fct221_corrective.py -q` → **8 passed**.
- `pytest tests/test_fc_trust_relation_binding.py tests/test_fc_trust_retrieval.py
  tests/test_fc_trust_verdict.py tests/test_fc_trust_s1_contract.py
  tests/test_fc_trust_assertion_kind.py tests/test_fc_trust_acceptance.py -q`
  → **197 passed, 7 skipped**.
- `pytest tests/test_fc_trust_*.py -q` → **345 passed, 7 skipped** (база: 337 passed, 7 skipped).
- `pytest tests/test_factcheck_*.py -q` → **621 passed**.
- `pytest tests/test_fc_backend_corrective.py -q` → **1 failed, 25 passed**; тот же тест и тот же
  провал на базе (подтверждено отдельным base-worktree) — предсуществующий.
- Base RED: `pytest tests/test_fc_trust_fct221_corrective.py -q` на `30ec9a024` →
  **7 failed, 1 passed**; изменённый relation-binding на базе → **13 failed, 80 passed, 7 skipped**.
- `pytest tests/test_asap8_v6_p1_d10_temporal.py -q`: кандидат **1 failed, 22 passed**; база
  **23 passed**. `tests/test_evol_fc_evidence_style.py`: кандидат **1 failed, 23 passed**; база
  **24 passed**. `tests/test_ur26_init_fc_payloads.py`: кандидат **1 failed, 9 passed**; база
  **10 passed**.
- Широкий batch factcheck-файлов: кандидат **26 failed, 1138 passed, 7 skipped**; база
  **17 failed, 1139 passed, 7 skipped** (см. O3).
- `git diff --check 30ec9a024 5ee318b6` → 0; `compileall` двух продуктовых файлов и нового теста
  → 0; `git diff --name-only` → ровно 8 заявленных файлов; worktree clean; tree
  `7adeeadc416b9d550871f0cb6caa96a5b1dc964c`, parent `30ec9a024`.

## Ограничения

- Code-level ревью точного дерева; SSH/прод/deploy не использовались, identity задеплоенного
  runtime здесь не проверялась (принята постановка: base = deployed 2.58.276).
- Живой Telegram/провайдерный E2E не выполнялся; поведение проверено на реальных стадиях с
  двойниками только внешних границ.
- Продукт/тесты/очередь не редактировались; изменён только этот файл.
- UI-изменений в кандидате нет (визуальный Playwright/Browser Use не применим).

## Итог

F1/F2 закрыты для direct-evidence пути и raw-строк, но F1 неполон для synthesized-части при
snippet-only evidence (FCT221R1-F1), и затронутые существующие тесты не обновлены, а отчёт о
провалах неверен (FCT221R1-F2). Нужна одна ограниченная итерация: гейт synthesized-части +
обновление трёх оракулов (с сохранением покрытия) + повторный focused-прогон и независимое
ревью точного нового кандидата.