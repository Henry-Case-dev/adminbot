# FCT-S3-RETRIEVAL — точечное ре-ревью r2 после исправления F1 (Reviewer, 27.11.2026)

Роль: Reviewer, read-only. Продукт/тесты/карты не менялись; создан только этот файл и raw-файлы `r2_*`.

- Кандидат (код): `2c811d98b7257810c2fef5b61ce7b416798ccb40`; tip ветки `feat/fct-s3-retrieval`
  `e6fdb528b6695d935ce73c28777ca933ae47bf9c` (код + evidence); база/деплой `9516c9125` = 2.58.257.
- Предыдущий кандидат (r1 NEEDS_FIXES): `2eb9f9b6`, tip `a2e554a86`.
- Контракт: `fct-s3-s4-contract-2026-11-27.md`, sha256 `adb3bc32…0630190` (не менялся).
- Корректива Builder: `.../fct-s3-implementation-2026-11-27/corrective-f1-2026-11-27.md`,
  sha256 `6329cbc3b66632a3cb2356f7590472dcf07a2362fbe946ef0c41778b879d5fc5` — совпал.
- Изменения относительно `2eb9f9b6`: только `services/factcheck_planner.py` (29 строк) и 3 тест-файла;
  продукт вне S3, флаги, схемы, `web/**` — ноль изменений.

**Вердикт: APPROVED_FOR_RELEASE_PREPARATION.** Блокирующая находка r1 (`FCT-S3-F1`) закрыта: все
смешанные комбинации дают технический исход claim и честный run-level `stop_reason`, инвариант §5
(часть с displayable-evidence держит содержательный статус) не сломан и проверен мной end-to-end.
Остаётся одна неблокирующая находка по тест-портфелю (`FCT-S3-F6`), backlog F2–F5 не переоткрывался.

VERIFIED не выдаю: деплой, effective-флаги прода, живая выдача провайдеров и S4-слой не проверялись.

## 1. Что именно исправлено (и что я проверил в коде)

1. `_technical_detail` (`factcheck_planner.py:2485-2511`): сняты гейты `not (run.empty or run.irrelevant)`
   у `provider_timeouts` (:2501) и `rate_limits` (:2503); порядок причин не менялся
   (cancelled → provider_error → deadline → timeout → rate_limit → unreadable → extract → budget → «не проверялось»).
2. `_finalize_claim` (`:2514-2565`): при `attempts > 0` ветка `elif run.empty or run.irrelevant` удалена;
   исход считается `_technical_detail`, а `no_relevant_sources` выдаётся только если причина —
   `search_not_started` (:2563-2565). Ветки `strong_supports/contradicts/qualifies` стоят ВЫШЕ, поэтому
   часть с evidence сохраняет содержательный статус (§5).
3. run-level `stop_reason` (`:3218-3227`): из условия `used == 0 and provider_failures > 0` убран
   `not (empty or irrelevant)`; выбор `rate_limit` / `provider_timeout` / `providers_unavailable`
   идёт по счётчикам.

Прочитаны также callers/потребители затронутых полей: `coverage_summary()` (без изменений),
`_claim_telemetry_row` (без изменений, private), `factcheck_service.classify_retrieval` (файл S4, не менялся).

## 2. Фактические прогоны (мои)

| Прогон | Результат | Raw |
|---|---|---|
| RED: новый модуль (52) на `2eb9f9b6` | **7 failed, 45 passed** (= 7 новых смешанных кейсов) | `raw/r2_red_on_2eb9f9b6.txt` |
| GREEN: `tests/test_fc_trust_retrieval.py` (52) на кандидате | **52 passed** | `raw/r2_green_slice.txt` |
| Контрактные 12 наборов §8 | **391 passed** | `raw/r2_acceptance.txt` |
| Широкий набор потребителей (те же 51 файл, что в r1) | **1333 passed** (r1: 1326 + 7 новых) | `raw/r2_broad.txt` |
| Мутации: M-F1-01/02/03 + 2 мои | 4 KILLED, 1 SURVIVED (см. F6) | `raw/r2_mutations.json`, `raw/r2_mutate.py` |

Мутации применил сам (текстовый патч на копии кандидата, целевые тесты):
- `M-F1-01` вернуть claim-level `empty/irrelevant` перед техническим исходом → **6 failed** (KILLED);
- `M-F1-02` вернуть run-level гейт `not (empty or irrelevant)` → **6 failed** (KILLED);
- `M-F1-03` вернуть гейт у `provider_timeouts` → **2 failed** (timeout-кейсы, KILLED);
- `M-F1-R2` (моя) убрать маппинг «нет технической причины → `no_relevant_sources`» → **2 failed** (KILLED);
- `M-F1-R1` (моя) технический исход ВЫШЕ evidence-ветвей → **SURVIVED** (см. F6).

## 3. Независимая проверка смешанных кейсов (свои пробы, не тесты Builder)

`raw/r2_probe_mixed.py` → `raw/r2_probe_mixed_candidate.json`. Один claim, 2 попытки (база + уточнение),
бюджеты ON:

| Кейс | status_detail | outcome | reason_code | stop_reason | gap_note |
|---|---|---|---|---|---|
| empty → 429 | `rate_limit` | `not_checked_technical` | `provider_unavailable` | `rate_limit` | «ограничил частоту запросов — пункт не проверен» |
| 429 → empty | `rate_limit` | technical | `provider_unavailable` | `rate_limit` | то же |
| empty → timeout | `provider_timeout` | technical | `provider_unavailable` | `provider_timeout` | «не ответил вовремя — пункт не проверен» |
| timeout → empty | `provider_timeout` | technical | `provider_unavailable` | `provider_timeout` | то же |
| provider_error → empty | `provider_error` | technical | `provider_unavailable` | `providers_unavailable` | «технический сбой — это не отсутствие данных» |
| irrelevant → 429 | `rate_limit` | technical | `provider_unavailable` | `rate_limit` | «ограничил частоту…» |
| 429 ↔ timeout (доп.) | `provider_timeout` | technical | `provider_unavailable` | `provider_timeout` | счётчики сохраняют и 429, и таймаут |
| **чистый empty ×2** | `no_relevant_sources` | `insufficient_evidence` | `insufficient_evidence` | `no_progress` | «подходящих источников не нашлось» (верно) |
| **чистый irrelevant ×2** | `no_relevant_sources` | `insufficient_evidence` | `insufficient_evidence` | `no_progress` | то же |

Ни в одном техническом gap_note нет «не нашлось». Бюджеты OFF (`raw/r2_probe_off.py`/`.json`): те же
результаты (`empty↔429` → `rate_limit`, `empty↔timeout` → `provider_timeout`, чистый empty →
`no_relevant_sources`/`no_progress`) — активация §8 (ON и OFF) подтверждена.

**Инвариант §5 (не сломан):**
- claim с displayable-evidence (`qualifies`) + 429 на его же уточнении → `evidence_insufficient_for_exact_number`,
  `outcome=insufficient_evidence`, evidence сохранён (1), роли `qualifies` — техническая причина не
  перебила содержательный статус;
- claim с подтверждением + второй claim, обрезанный cap → первый `verified`/`confirmed`, второй
  `resource_limit`, run-level `stop_reason=resource_limit`, `budget_exhausted=true`.

## 4. Findings

### FCT-S3-F1 — ЗАКРЫТА (IN_SCOPE, HIGH → fixed, проверено)

Причина устранена в трёх местах, поведение подтверждено 8 смешанными комбинациями в обе полярности,
ON/OFF бюджетами, RED на предыдущем кандидате (7/7 новых кейсов падают) и 3 убитыми мутациями
исправленных мест. Остаточных проявлений исходного дефекта не нашёл.

### FCT-S3-F6 — нет различающего теста на §5 при техническом отказе у части с evidence (IN_SCOPE-test, MEDIUM, НЕ блокирует вердикт)

- **Демонстрация:** моя мутация `M-F1-R1` (технический исход выше evidence-ветвей — буквальное
  прочтение «технический исход первым при attempts>0») **выжила**: `test_claim_with_evidence_keeps_status_
  under_run_limit` (cap, без отказа провайдера) и `test_displayable_relation_always_has_basis` (без
  отказа) эту комбинацию не покрывают. Эффект мутации реален: в `raw/r2_probe_mutation_R1.json`
  claim с `qualifies`-evidence и 429 получает `detail=rate_limit`, `outcome=not_checked_technical`,
  `reason_code=provider_unavailable`, хотя evidence остаётся (нарушение §5 и §2.2).
- **Текущий кандидат корректен:** на нём тот же кейс даёт `evidence_insufficient_for_exact_number` с
  сохранённым evidence (`raw/r2_probe_mixed_candidate.json`, ключ `evidence_then_429`). Т.е. это пробел
  страховки, а не дефект продукта.
- **Почему не блокирует:** контракт не нарушен, регресса нет, инвариант проверен мной end-to-end;
  отсутствие теста — риск будущих правок на шве, который эта корректива двигала.
- **Диспозиция:** добавить один тест в `tests/test_fc_trust_retrieval.py` (claim с displayable-evidence
  + 429/таймаут на другой его попытке → содержательный статус сохраняется, evidence на месте) в этом же
  срезе до релиза S8. Дёшево; не требует нового цикла ревью сверх проверки самого теста.
  Замечание: формулировка задачи «технический исход первым при attempts>0» не должна читаться как
  «технический исход выше evidence» — это прямо противоречит §5.

### F2–F5 — статус не менялся (BACKLOG_ONLY, из r1)

`cancelled`/claim-level `source_unreadable` узки; host-derived `material_role=original`; подписи новых
кодов в рендере (S5); `timeframe`-якорь шире закрытого списка §2.2. Корректива их не касалась, новых
проявлений не добавила.

## 5. Замечания к тестам из r1 §3.2 — приняты

1. `test_factcheck_fc_r1_fix::test_run_retrieval_ranks_and_fetches_primary`: добавлен `max > min`
   (фикстура обязана содержать разный охват частей), первая ссылка = максимум покрытия и конкретный
   CDC-URL. Вырожденность устранена, поведение fetch сохранено.
2. `test_factcheck_resources::test_on_search_text_is_a_100k_portion_without_losing_tail`: тавтологичный
   ассерт удалён, вместо него `full.count("https://weather.example/") == 20`; длина/`endswith`/
   `total_chars` сохранены. Принято.

Новые 7 кейсов (`MIXED_CASES` + `test_technical_attempt_outranks_irrelevant_attempt`) различающие:
проверяют обе полярности, все три причины, `outcome`, `reason_code`, gap-маркер, `stop_reason` и
`coverage_summary()`; на предыдущем кандидате падают 7/7 (я воспроизвёл).

## 6. Что остаётся за S3 (S4 / S6 / live)

- **S4 (`factcheck_service.py`)**: `classify_retrieval:1945` по-прежнему возвращает `RETRIEVAL_NO_RESULTS`,
  когда `used==0` и есть пустая попытка, даже если был 429/таймаут (`empties>0` проверяется раньше
  `failures`). S3-половина теперь различает причину, поэтому S4 должен согласовать run-level класс и
  публичные формулировки (`_RETRIEVAL_*`, P-S3-3), иначе на уровне общего заголовка сохраняется
  «нет подходящих материалов» при фактическом лимите провайдера. Файл вне write-scope S3 — не находка
  против кандидата, но обязательство S4.
- **S4**: семантика отношения/`assertion_type`, verdict basis, `independence_group`/`snippet_only` в
  вердикте, `positive_without_direct_support` (P-S3-1/P-S3-4); `snippet_only` → только indirect/qualifies.
- **S5**: подписи новых `status_detail` в `_TECHNICAL_PART_LABELS` (F4 из r1).
- **S6/FCT-906**: показ `limits.factcheck_*` в админке (P-S3-2).
- **Live/релиз**: effective-значения `flags.factcheck_pipeline_v2` / `flags.budgets_enabled` на проде
  (P-S3-7), живая выдача провайдеров и реальные 429 (P-S3-6), деплой и пост-деплой проверки — S8.

## 7. Ограничения доказательств

- Деплой не выполнялся; прод-конфигурация и реальные провайдеры не проверялись.
- UI/UX-слой не затрагивался (изменён один сервисный модуль) — Playwright/Browser Use неприменимы;
  пользовательский эффект — текст `gap_note`/`stop_reason`, проверен на строковом уровне.
- Полный `tests/` не запускался (как и в r1): широкий набор 51 файл / 1333 passed.
- F6 — единственная незакрытая находка; она не влияет на корректность текущего кандидата.

## 8. Machine-readable

```json
{
  "slice": "FCT-S3-RETRIEVAL",
  "review": "r2",
  "candidate": "2c811d98b7257810c2fef5b61ce7b416798ccb40",
  "branch_tip": "e6fdb528b6695d935ce73c28777ca933ae47bf9c",
  "base": "9516c912554bb1062f62a63b6689f418c1cb5425",
  "previous_candidate": "2eb9f9b617a21428606436aacffb1119932f8f13",
  "contract_sha256": "adb3bc325c4c4048d79d16b62f5b47c941a356ab4ee1c7b7953a5f3050630190",
  "corrective_evidence_sha256": "6329cbc3b66632a3cb2356f7590472dcf07a2362fbe946ef0c41778b879d5fc5",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "f1": "closed",
  "blocking_findings": [],
  "findings": [{"id": "FCT-S3-F6", "class": "IN_SCOPE-test", "severity": "MEDIUM", "blocking": false,
                "refs": ["contract §5", "FCT-301"]}],
  "backlog_untouched": ["FCT-S3-F2", "FCT-S3-F3", "FCT-S3-F4", "FCT-S3-F5"],
  "runs": {"red_on_previous": "7 failed, 45 passed", "module": "52 passed", "acceptance": "391 passed",
           "broad": "1333 passed", "mutations_mine": "4 KILLED, 1 SURVIVED (F6)",
           "budgets_off_cases": "fixed as well"},
  "remaining": {"S4": ["classify_retrieval run-level class (P-S3-3)", "semantics/verdict basis", "guard P-S3-4"],
                "S5": ["labels for new status_detail"], "S6": ["limits.factcheck_* in admin (FCT-906)"],
                "live": ["flags effective on prod (P-S3-7)", "providers live (P-S3-6)", "deploy/postdeploy (S8)"]},
  "verified": false,
  "deploy": false
}
```