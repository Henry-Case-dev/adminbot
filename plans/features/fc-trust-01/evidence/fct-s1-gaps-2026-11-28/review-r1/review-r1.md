# Reviewer R1 — FCT-112/FCT-113 (FC-TRUST-01, S1 additive contract gaps)

- Дата: 2026-11-28
- Reviewer: независимая проверка (subagent), правок продукта/тестов/карт не вносил.
- Кандидат: product `56e3d1240ececbdd557cd07f25e1a1cb1ff5cd36`, ветка `fix/fct-s1-contract-gaps-2026-11-28`, HEAD `fe4fd89eeddf803a9ff7dfbd4fad3bdd41813539` (после product-SHA — только evidence/docs).
- База: `4cdd72e17ef418c3901497dcce717d53bda1a62f` (2.58.263, продукт `ed935443e`); `git merge-base --is-ancestor 4cdd72e17 HEAD` = true.
- Worktree: `...\WorkspaceData\worktrees\c742e4de9e92c489\fct-s1-contract-gaps-6dbeac6fd052-acab852e` (чистый до и после проверок).
- Контракт: `plans/features/fc-trust-01/evidence/fct-s1-contract-2026-11-28/contract-freeze.md`
  sha256 `699110c81a1e7396b4856c0b5ee110ae7528499f0c5a8351bd659e3c760c9f80` (подтверждён).
- Evidence Builder'а: `plans/features/fc-trust-01/evidence/fct-s1-gaps-2026-11-28/implementation.md`
  sha256 `48492ad673f66686c8c125e44372dda1af6e29e0321c0ad7268c1b797169c42e` (подтверждён).

## VERDICT: NEEDS_FIXES

Один блокирующий IN_SCOPE-дефект (регрессия значения существующего поля `claim_anchors.source` /
`provenance["source"]` для request-origin частей). FCT-112 до исправления не может быть VERIFIED;
FCT-113 = REVIEW подтверждаю как честный статус.

## Охват (IDs)

FCT-112 (MAN-FCT-30), FCT-113 (L00092, L00093, L00094, L00095).

## Прочитано (фактический код)

- `services/factcheck_planner.py` (diff + полные фрагменты `ClaimUnit`, `build_claim_units`,
  `_claim_anchor_map`, `_units_with_anchor_fields`, `_anchor_rows_from_units`, `_matching_item`,
  `_assertion_kind_for`, `_detect_negation`, `_build_plan_inner`, `as_dict`).
- `services/factcheck_service.py` (`_assertion_kind_for_part`, `_claim_assertion_unresolved`,
  `claim_payload_rows`, `merge_claim_coverage`, `_temporal_user_payload`; `_CLAIM_POSITIVE`,
  `_part_text_key`, `_claim_part_match`).
- `services/factcheck_orchestrator.py` (call-site `build_retrieval_plan`, `attribution`,
  `envelope.source_type`, лог `claim_anchors`).
- `tests/test_fc_trust_s1_contract.py` (все 25 тестов и фикстуры — реальные утверждения прочитаны).
- База `4cdd72e17`: `factcheck_planner.py as_dict`/`_claim_anchor_map`, `ClaimItem` (для парити-сравнения).

## Прогоны

| # | Проверка | Результат |
|---|---|---|
| 1 | `pytest tests/test_fc_trust_s1_contract.py -q` (кандидат) | **25 passed** (9.33 s) |
| 2 | `pytest tests/test_fc_trust_retrieval.py tests/test_fc_trust_target.py tests/test_factcheck_p0_fc.py tests/test_factcheck_context_cfg06.py tests/test_factcheck_post_release_w1.py -q` | **191 passed** (13.95 s) |
| 3 | RED: чистый worktree `4cdd72e17` + скопированный новый тест | **1 collection error**: `AttributeError: module 'services.factcheck_planner' has no attribute 'ASSERTION_IMAGE_CONTENT'` (tests/test_fc_trust_s1_contract.py:200) — воспроизводит заявление Builder'а |
| 4 | Мутация A: `"assertion_kind": _assertion_kind_for_part(p, coverage)` → `"unknown"` в `<claim_parts>` | **1 failed** (`test_plan_to_analyst_payload_end_to_end`), 24 passed; файл восстановлен (`git checkout --`), worktree чист |
| 5 | Мутация B: отключено понижение (`if False and factual in _CLAIM_POSITIVE and assertion_unresolved`) | **1 failed** (`test_positive_verdict_degrades_when_kind_unresolved`), 24 passed; файл восстановлен, worktree чист |
| 6 | Парити base↔candidate на 8 сценариях (`probe_parity.py`: simple, two_items, request, mixed, material_anchor, quote, empty, numbers): queries, claims (id/text/entities/metrics/timeframe/type), anchor-rows | `queries` и `claims` **идентичны**; anchor-rows идентичны, кроме аддитивного `anchor_chat_id` и **RV-S1-01** (`request`: base `source="user_request"` → candidate `source=""`) |
| 7 | Независимый counterexample (`probe_counterexample.py`) | см. ниже |

### Независимый counterexample (сверх тестов Builder'а)

```
A plain/literal        | kind=unknown | signal=no  | verdict=supported
B quote/no-attribution | kind=unknown | signal=yes | verdict=insufficient_evidence | warn=True
C quote/attribution    | kind=public_statement_attribution | signal=yes | verdict=supported
D ocr image            | kind=image_content | signal=yes | verdict=supported
E mixed units          | [('c1','Цены выросли на 5% в мае.','image_content'), ('c2','Правда ли это?','image_content')]
F anchors==projection  | True; keys=[anchor_chat_id, anchor_tg_message_id, author, claim_id, origin, source]; текст не утекает
G as_dict              | все 8 ключей базы (claim_id/text/claim_type/entities/metrics/units/timeframe/timezone) сохранены + аддитивные
H no-lexicon           | «Правительство приняло решение…» и «Закон действовал на 1 мая 2025…» → unknown (decision/normative не выдумываются)
```

## Соответствие заявленному

1. **Нет откатов прода.** `git diff 4cdd72e17..56e3d1240 --name-only -- services handlers web config`
   = ровно 3 файла; DDL-паттернов 0; `settings.py` не менялся; новых флагов/гейтов/LLM-вызовов нет.
   Удаления (25 строк) — только заменяемые фрагменты: сигнатуры (`request_text`/`subject_full_material_text`),
   старый `by_text`-цикл, старый вызов `_claim_anchor_map(...)` в конструкторе `RetrievalPlan`, одна строка
   payload `_temporal_user_payload`, одна строка orchestrator. Снятые потолки/таксономия исходов 2.58.263
   не затронуты.
2. **FCT-112.** Поля и дефолты соответствуют §6.1; `subject` — только при единственной сущности;
   `author`/anchors — вторым проходом из `_claim_anchor_map`; `predicate`/`object` остаются `""`;
   `plan.claim_anchors` действительно строится из `ClaimUnit` (`_anchor_rows_from_units(units)`);
   `as_dict()` аддитивен; старые конструкторы (все keyword) работают. **Но** см. RV-S1-01 —
   значение `source` для request-origin регрессировало.
3. **FCT-113.** Ось закрыта 5 значениями; авто-присвоение только структурное
   (`caption/ocr`→`image_content`, `attribution_detected`→`public_statement_attribution`, иначе `unknown`);
   лексиконного классификатора нет — `decision_status`/`normative_state_on_date` возможны только через
   `assertion_kind_hint` (в продукте не передаётся), проверено пробой H. Тип доходит до `<claim_parts>`
   (мутация A ловится) и до `parts[]`; понижение при `unknown`+`assertion_signal` работает (мутация B),
   обычный факт и известный тип не понижаются (пробы A/C/D).
4. **Тесты.** Green/RED воспроизведены; см. таблицу. Замечание по дискриминации — B-2.
5. **Негативный контроль** — выполнен (мутации A и B), оба дефекта ловятся.
6. **Строки.** FCT-112 = VERIFIED **пока нет**: RV-S1-01. После узкой правки — согласен на VERIFIED
   (структурные поля детерминированы, unknown честный). FCT-113 = REVIEW **согласен**: структурный
   разрыв закрыт, семантика `decision_status`/`normative_state_on_date` требует источника, которого
   в S1 нет (owner §2.2), это S4.
7. Правок `plans/current_task.md`, `progress_scope.json`, `workflow_state.md`, `requirements-map.json`
   в кандидате нет (проверено `git diff --name-only`).

## Findings

### RV-S1-01 — IN_SCOPE, blocking (регрессия существующего поля)

- **Источник:** FCT-112 / contract-freeze §6.1 (provenance из детерминированных данных);
  обещанная Builder'ом «та же форма строки (claim_id/anchor_tg_message_id/author/source/origin)».
- **Где:** `services/factcheck_planner.py`: `_units_with_anchor_fields()` копирует из
  `_claim_anchor_map` только `author`/`anchor_tg_message_id`/`anchor_chat_id`/`origin`,
  но **не** `source`; `_anchor_rows_from_units()` затем берёт `provenance["source"]`,
  который остался от `build_claim_units` (для unit без item — `""`).
  В `_claim_anchor_map` ветка «часть пришла из сообщения ЗАПРОСА» по-прежнему ставит
  `row["source"] = "user_request"` — значение теряется при проекции.
- **Repro:** `build_retrieval_plan(decision([]), claim_text="Правда ли, что тариф вырос?",
  subject_origin="request", subject_request_text=..., subject_anchor_tg_message_id=55, subject_author="Аня")`
  - ожидаемо: `claim_anchors == ({"claim_id":"c1","anchor_tg_message_id":55,"anchor_chat_id":None,
    "author":"Аня","source":"user_request","origin":"user_request"},)`
  - фактически: `source == ""` (origin/anchor/author — верные); `ClaimUnit.provenance_dict()`
    показывает `origin=user_request` при пустом `source` — внутреннее противоречие.
  - base `4cdd72e17` на этом входе даёт `source="user_request"` → это регрессия кандидата.
- **Эффект:** runtime-вердикт не меняется (потребителей `claim_anchors.source` в services нет,
  только лог/диагностика и тесты), но это нарушение контракта провенанса FCT-112 и обещанной
  совместимости формы строки; тесты этого пути не покрывают.
- **Disposition:** исправить в `_units_with_anchor_fields` (переносить `row["source"]` в
  `provenance["source"]`, когда он установлен) + тест на `subject_origin="request"` с проверкой
  литерального `source`; узкое re-review (только изменённый seam + этот тест).

### B-1 — BACKLOG_ONLY: plan-level `assertion_kind` применяется ко всем unit'ам

Для mixed-запроса с `source_type=caption` типизированный вопрос пользователя тоже получает
`image_content` (проба E: `c2 "Правда ли это?" → image_content`); аналогично единый
`attribution_detected` помечает `public_statement_attribution` и обычные части сообщения.
Вердикт не искажается (такие части не `assertion_sensitive`), но ось «тип утверждения» неточна
на уровне части; это естественно относится к S4 (per-unit семантика). Не блокирует.

### B-2 — BACKLOG_ONLY: тест-проекция тавтологичен

`test_claim_anchors_are_projection_of_claim_units` проверяет
`plan.claim_anchors == fsp._anchor_rows_from_units(plan.claims)` — повторяет реализацию и по построению
не может поймать неверное значение поля (именно поэтому RV-S1-01 прошёл зелёным). Желательны
литеральные ожидания для representative rows. Не блокирует (есть другие содержательные тесты).

## Ограничения доказательств

- Проверялся продуктовый код и тесты в worktree кандидата; production effective-флаги и живой
  Telegram-прогон не проверялись (вне S1; контракт §1, P-S1-1/S0).
- Парити-сравнение base↔candidate сделано на 8 детерминированных сценариях планировщика, не на
  полном корпусе реальных сообщений; широкий прогон Builder'а (670) не перепрогонялся целиком.
- RED подтверждён как collection error (совпадает с заявлением Builder'а); полный набор 25 тестов
  на базе не запускался по причине падения collection.
- Временный base-worktree для RED создан через housekeeping `worktree-path`, после проверки удалён
  (`git worktree remove`, без `--force`, untracked тест предварительно удалён); рабочее дерево
  кандидата чистое.

## Итог

`NEEDS_FIXES`: RV-S1-01 (узкая правка + тест) → затем ожидаемо APPROVED, FCT-112 VERIFIED,
FCT-113 REVIEW (семантика — S4). B-1/B-2 — в backlog.