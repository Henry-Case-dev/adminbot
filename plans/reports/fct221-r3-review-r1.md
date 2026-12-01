# FCT221-R3-F1 — независимое ревью R3 (итоговый `refuted` без открытого опровержения)

Дата: 2026-12-02
Роль: независимый Reviewer (read-only по продукту; без deploy/SSH/push)
Кандидат: `0929b9493e954539449fea166ee6b422c63e9d82`, tree `33fc4b3247847c284c013d2c0e5b819a5b255607`
Код-коммит: `a320c418018f6c79f2e68f185d60fba566b62f79` (tree `805448fd835dc7b44428b997563eb1322b44f500`)
База: `24d7c24392d5558d9c5f6d44a66bcb23b135022b` (production 2.58.290)
Ветка: `fct221-r3-fix-2026-12-02`; worktree `…/fc-trust-d67145a2a676-0640271f`
Исходный дефект: `evidence/fct-s8-2026-12-02/review-fct-221-r2.md` (NOT_CONFIRMED)

## Вердикт

**APPROVED_FOR_RELEASE_PREPARATION**
Blocking findings: **[]**. Дефект воспроизведён на базе собственными пробами и устранён на кандидате;
открытое прямое опровержение по-прежнему даёт `refuted`; `supported`/`mixed` не ослаблены.
FCT-221 остаётся REVIEW (не VERIFIED), FCT-225 — PENDING без evidence, FCT-227 — REVIEW
с ограничением R3-F1. Самопроверки/самоодобрения нет.

## Что проверено независимо

1. **Воспроизведение дефекта на базе `24d7c2439`** (своя проба, свои фикстуры: тезис про импорт газа
   +8% против сниппета «снизился на 8%»): при единственном `opened=False`/`snippet_only=True`
   contradicts и JSON аналитика `refuted`/часть `refuted` итог был `refuted`, часть —
   `insufficient_evidence` (маркера нет). Тот же результат на базе для варианта без `parts`
   (синтезированная сервером часть честно понижается, top остаётся `refuted`) и когда открытое
   противоречие есть только у чужого claim.
2. **Кандидат**: неоткрытый сниппет → `insufficient_evidence` + `uncertainty.refuted_without_direct_support`
   + непустой `gap_note` части, part `insufficient`; вариант без `parts` — то же; детерминированный
   пользовательский текст — «Недостаточно данных для полной проверки утверждения.» (без «опровергнуто»).
3. **Нет over-correction**: открытый contradict с metric-привязкой части → `refuted` (часть `refuted`,
   `relation_binding=metric`); открытый contradict с quote-привязкой в unit-пробе → `refuted`;
   `basis*` → `refuted` сохраняется; top `refuted` с открытыми refuted+supported частями → `mixed`
   (как на базе); top `supported` с открытой поддержкой → `supported`; top `mixed` с двумя открытыми
   сторонами → `mixed`. Unit-матрица агрегатора: refuted/insufficient/refuted+insufficient/
   supported/insufficient/supported/mixed дают те же значения, что заявлено.
4. **Семантика `snippet_only`**: в планировщике `snippet_only=not opened`
   (`factcheck_planner._finalize_claim`, единственная production-конструкция `ClaimEvidence`).
   Guard «не-snippet» эквивалентен «opened»; несогласованный объект `opened=True & snippet_only=True`
   трактуется консервативно (понижение), ложного опровержения не даёт.
5. **Границы изменения**: диф — только `services/factcheck_service.py` (+35), `services/temporal_factcheck.py`
   (+12/−2) и новый тест. Нет правок промптов/persona, лимитов, DDL/миграций, провайдеров,
   `requirements`, `config/`; контракт аналитика (enum/схема частей) не расширялся. Новый ключ
   `uncertainty.refuted_without_direct_support` — диагностический, аддитивный.
6. **Тесты (RED/GREEN)**: новый файл на базе — **4 failed, 9 passed** (падение
   `assert 'refuted' == 'insufficient_evidence'`), на кандидате — **13 passed**;
   все `test_fc_trust_*.py` — **361 passed, 7 skipped**; все `test_factcheck_*.py` — **626 passed**;
   смежные `test_asap8_v6_p1_d10_temporal.py`, `test_evol_fc_evidence_style.py`,
   `test_ur26_init_fc_payloads.py`, `test_fc_backend_corrective.py` — **83 passed**;
   `py_compile` изменённых файлов и `git diff --check` — exit 0.
   Новый файл идёт через настоящие `build_retrieval_plan`/`run_retrieval`/`merge_claim_coverage`/
   `_aggregate_factual_verdict` внутри `check_claim_envelope`; двойники только на поиске/сети/LLM.
7. **3 падения `test_round1025_f8_registry.py`** (`test_param_catalog_identity_contract`,
   `test_counts_frozen`, `test_registry_keys_match_catalog_baseline`) воспроизводятся на базе
   `24d7c2439` идентично (676 против baseline 668); `git diff 24d7c2439..кандидат -- config/` пуст —
   pre-existing, к изменению не относятся.
8. **Map bookkeeping**: JSON валиден; FCT-221 — REVIEW, два evidence-Ref (r2 review `NOT_CONFIRMED`
   at `24d7c2439` и реализация R3-F1 at `a320c4180`), status_note прямо фиксирует отсутствие
   self-approval; FCT-225 — PENDING, `evidence=[]`; FCT-227 — REVIEW с remaining constraint R3-F1,
   `evidence=[]`. Артефакты `review-fct-221-r2.md` (sha256 `ff1d40…`) и `r3-f1-implementation.md`
   (`f44200…`) совпадают с map; review-документ байт-идентичен блобу `84e32ceb1` (не переписан).
9. **Интеграция**: код-коммит меняет 3 пути, docs-коммит — 3 других; пересечения нет. Патч
   `24d7c2439..a320c4180` проходит `git apply --check` на tip `release/2.58.290` (`bac929b20`),
   где эти файлы идентичны базе. Код интегрируется независимо от map-коммита.

## Некритичные наблюдения (не блокируют)

- N1. Map-коммит добавляет `requirements-map.json` как новый файл на линии 2.58.290, тогда как
  канонический файл уже есть на master. При переносе docs-коммита целиком на master Git даст
  add/add; разрешать нужно содержимым кандидата (= master + изменения только FCT-221/FCT-227),
  а не файлом целиком. Код-коммит от этого не зависит.
- N2. У понижённой части остаются метаданные `claim_outcome`/`status_detail="refuted"` при
  `factual_verdict=insufficient_evidence`. В production-рендере они не читаются (только записываются);
  это тот же существующий паттерн, что и у positive-понижений; детерминированный текст проверен —
  «опровергнуто» не появляется.
- N3. Если открытое противоречащее evidence есть в прогоне, но не привязано ни к какому claim
  покрытия, итог консервативно понижается. Это зеркально существующему positive-guard и безопасное
  направление (нет ложного опровержения).

## Строки карты, которые могут двигаться после одобрения

- **FCT-221** (`slice=FCT-S8-RELEASE`): `status` REVIEW → VERIFIED; в `evidence` добавить артефакт
  этого ревью; очистить `status_note`/`next_execution`.
- **FCT-227**: `status` REVIEW → VERIFIED после снятия ограничения R3-F1 и завершения S8;
  заполнить `status_note`/`next_execution` по факту.
- **FCT-225**: не двигать — остаётся PENDING с пустым `evidence` до фактической сверки FC/FCP-карт.

## Ограничения ревью

- Живой Telegram/провайдерный E2E не выполнялся: правка серверная, проверена реальными стадиями
  с двойниками внешних границ; пользовательский текст проверен детерминированным fallback-путём.
- Процессная заметка: при уборке временных проб в общем `%TEMP%\opencode` по слишком широкой маске
  были удалены также чужие временные probe-файлы (не репозиторий, не product evidence). На продукт,
  кандидат и ревью не влияет; зафиксировано честно.

Push/deploy/настройки не выполнялись.