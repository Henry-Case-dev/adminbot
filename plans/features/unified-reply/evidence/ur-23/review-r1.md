# UR-23.6 + UR-23.8 - independent review r1 (self-repeat/ledger)

- Дата: **2026-11-24 13:55 +12:00** (2026-11-24 01:55Z).
- Роль: **Reviewer** (независимо от Builder; продукт/тесты/карта/`progress_scope.json`/
  `workflow_state.md` не правились; только этот артефакт).
- Кандидат: branch `fix/ur-c-2-context-selection`, base `1851389d565f024df5d37f4422722e46804b7854`,
  tip **`c5839366036523cdc5f85706559360924d539015`**; worktree чистый, tip = origin (`0 0`),
  push не выполнялся.
- PM plan: `plans/features/unified-reply/evidence/ur-23/next-cluster-2026-11-24.md`
  (`81885b496`; decision `ur_23_self_repeat_ledger`).
- Evidence Builder: `plans/features/unified-reply/evidence/ur-23/builder-2026-11-24.md`.
- Rows: `UR-23.6`, `UR-23.8` (UR-C).

```json
{
  "review": "UR-23.6 + UR-23.8 self-repeat/ledger proof",
  "verdict": "APPROVED",
  "candidate": "c5839366036523cdc5f85706559360924d539015",
  "base": "1851389d565f024df5d37f4422722e46804b7854",
  "branch": "fix/ur-c-2-context-selection",
  "branch_synced_with_origin": true,
  "candidate_tree_clean": true,
  "product_diff": "0 files (tests + evidence only)",
  "plan_ref": "plans/features/unified-reply/evidence/ur-23/next-cluster-2026-11-24.md (81885b496)",
  "reviewed_rows": ["UR-23.6", "UR-23.8"],
  "recommended_rows": {
    "UR-23.6": "PARTIAL",
    "UR-23.8": "VERIFIED"
  },
  "partial_reasons": {
    "UR-23.6": "exact/n-gram/local-context repeat, old-joke exact trim, requested quote and no-imitate-directive are proven; semantic paraphrase ('по смыслу') is not: evaluate_duplicate(paraphrase) = duplicate=False, detect_repetition sees a sticky n-gram but local repair leaves the paraphrase. PM risk table named this exact-repeat risk."
  },
  "blockers": [],
  "nonblocking_findings": ["UR23-R1-NB-01", "UR23-R1-NB-02", "UR23-R1-NB-03", "UR23-R1-NB-04"],
  "pre_existing_unattributed": ["tests/test_history_w4_fixes.py 8 failures (stale _render_thread stub, file unchanged vs base)"],
  "whole_ur_c": false,
  "release_gate": "RED: whole UR-C not closed; UR-23.8 binds; UR-23.6 PARTIAL; 20+ PENDING UR-C + UR-A dependency",
  "deploy": "none",
  "production_claims": "none; deterministic preprod tests + local SQLite only"
}
```

## 1. Candidate delta (actual)

`git diff --name-status 1851389d5..HEAD` - ровно 2 файла; **продуктовый diff = 0**:

| Файл | Тип | Изменение | sha256 |
|---|---|---|---|
| `tests/test_ur_23_self_repeat.py` | A | 327 строк, 9 тестов | `aae1130e95df781b68eeb31a72df2becd416f9b8d1bbdf4d5703e935b24e41dd` |
| `plans/features/unified-reply/evidence/ur-23/builder-2026-11-24.md` | A | evidence | `eac512e60d42c79a75cb7290b20fa3c370b359dd031f6d79425483ab2484dd2e` |

`services/style_policy.py`, `response_freshness.py`, `bot_output_ledger.py`,
`direct_context_composer.py`, `prompt_registry.py`, `thread_chain.py` **не менялись**;
DDL/схема/миграции, `web/**`, `param_catalog.py`, `mca_random_source.py`,
`requirements.txt`, пороги/промпты/allocator, `progress_scope.json`, `workflow_state.md`
в diff отсутствуют. Deploy/SSH/LLM/прод не вызывались.

## 2. UR-23.6 - PARTIAL

### Что доказано (реальные пути)

- **Повтор на новом ходе допустим:** `response_freshness.evaluate_duplicate(answer,
  answer, new_tg_message_id=5002)` -> `duplicate=True, exempt=False`; у вердикта/модуля
  нет reroll/paraphrase API (`regeneration_allowed`/`paraphrase` отсутствуют,
  `regeneration_already_used` нет в сигнатуре). `style_policy.apply_style_policy` с
  owner-политикой оставляет тот же текст, повтор наблюдается как `critical`, `repaired`
  нет. Это реальный `apply_style_policy`/`detect_repetition`, не fake.
- **Старая шутка в хвосте снимается локально:** `record_bot_output(joke)` -> ответ
  `"Смотри, что вышло. " + joke`: `detect_repetition` даёт sticky n-граммы,
  `_local_repetition_repair` снимает хвост (out `"Смотри, что вышло."`, `repaired=True`),
  repair-callback не вызван (`calls=0`, `repair_used=0`). Содержательная часть сохранена.
- **Цитата своих слов:** ответ `"Ты просил повторить: «joke»"` остаётся без изменений,
  `repaired`-находок нет. Дополнительный probe (multi-sentence) `"Смотри, что вышло.
  «joke»"` -> `repaired=None`, текст сохранён: `_QUOTED_RE`-защита реальна; сам тест
  односоставный и прошёл бы и без неё (NB-02).
- **Директивы подражания нет:** `prompt_registry.all_blocks()` = 114; `factory_text`
  не содержит `<style_anchors>`/«подражай общей интонации» (hits=[]); в
  `direct_chat_service` нет метода `_build_style_anchors`, anchors-секции и точной
  фразы. Runtime-payload с прошлыми ответами покрыт существующим
  `test_direct_chat.py::test_no_style_anchors_even_with_replies` (в наборе 161 passed).

### Чего не хватает для VERIFIED: «по смыслу»

Acceptance UR-23.6: «Самоповтор контролируется **по смыслу и локальному контексту**».
Фактически:
- exact `joke` на новом tg: `evaluate_duplicate` duplicate=True; `detect_repetition`
  critical; `apply_style_policy` текст сохранён.
- paraphrase `Опять этот бухгалтер со своим отчётом`: `evaluate_duplicate`
  **duplicate=False**; `detect_repetition` один sticky n-грамм;
  `apply_style_policy` **текст НЕ снят** (`repaired=None`).
- exact `joke` в хвосте: `detect_repetition` sticky; `apply_style_policy` хвост снят.
Т.е. by meaning в доказательстве - это exact duplicate/n-грамм, а не semantic paraphrase.
PM plan (раздел 5) сам назвал риск: зацикливание определяется только точным повтором,
и требовал проверять semantic/local-context кейсы. Новый тест проверяет local-context
(новый tg/turn) и exact loop, но не semantic paraphrase.
Поэтому UR-23.6 - PARTIAL: повтор допустим, exact-loop снят, цитата/директивы закрыты;
смысловой повтор не доказан. Если Orchestrator принимает детерминированный n-грамм как
finite-интерпретацию "по смыслу" - можно bind VERIFIED с этой оговоркой; иначе нужен
follow-up/семантический слой. Продуктовый фикс не требовался (tests-only).

## 3. UR-23.8 - VERIFIED

Реальные `DatabaseService`/`mca_bot_outputs`/`thread_chain`, не fake:

- **TTL:** `get_bot_reply(CHAT, 701, now=NOW) is None` (кеш пуст); ledger-строка
  `tg=701` с `sent_at=YESTERDAY`, `parent="tg:700"`, `correlation="turn-42"`.
  `collect_self_output_fragments` -> `timestamp_utc=YESTERDAY`, `time_known=True`,
  `tg_message_id=701`, `reply_to_tg_id=700`, `correlation_id="turn-42"`,
  `source_id=bot_output:*`.
- **Адресат/дата:** `collect_thread_chain` поднимает `tg:700` (`uid=11`, текст
  "верни деньги") и `tg:701` (`is_bot=True`, `ts=YESTERDAY`); в `build_context_selection`
  тот же фрагмент с датой и `reply_to_tg_id=700`.
- **Summary/Initiative:** реальные ledger-строки `rich_message/summary` (801) и
  `initiative_reply/initiative` (802); `ledger.list_bot_output_history` возвращает
  `[801, 802]` с точными текстами/`source_feature`/`sent_at`; фрагменты включают оба.
- **Authority:** `rows[0]["self_referential"] is True`; фрагмент `authority=SUPPORTING`;
  `authority_for_kind(bot_statement)=SUPPORTING`; в одной selection user-statement
  `PRIMARY`, bot-statement `SUPPORTING` - старый самообман не становится фактом о мире.
  `self_referential=True` - инвариант ledger-нормализации (не вычисляемый детектор);
  тест это фиксирует, но не доказывает отдельный "self-deception" классификатор (NB-03).
- **Новых style-anchor циклов:** `selection.as_dict()` без `style_anchors`; ledger-фрагмент
  `note` без "подраж"; `text` в dump не попадает (R17). Статическая проверка Direct +
  prompt_registry (см. 23.6) закрывает источник.

UR-23.8 - **VERIFIED**: umbrella-пункты покрыты реальным ledger read-path; основа
23.1-23.5/23.7/09.5 уже VERIFIED и переиспользуется, не переоткрывается.

## 4. Nonblocking findings

- **UR23-R1-NB-01 (23.6 partial reason).** Semantic paraphrase не ловится:
  `evaluate_duplicate("Опять этот бухгалтер со своим отчётом", joke)` -> duplicate=False;
  `apply_style_policy` оставляет paraphrase (sticky n-грамм наблюдается, но локальный
  ремонт не снимает). Это причина PARTIAL; на 23.8 не влияет. Если нужен semantic-повтор
  - отдельный follow-up; не блокировать текущий tests-only кандидат.
- **UR23-R1-NB-02 (test strength).** `test_requested_quote_of_own_words_is_not_trimmed`
  uses a single-sentence quote; `_local_repetition_repair` would skip it even without
  `_QUOTED_RE` (`len(sentences) < 2`). Продуктовая защита цитаты реальна (multi-sentence
  probe), но тест её не доказывает; в следующем тесте - quote как отдельное предложение.
- **UR23-R1-NB-03 (test strength).** `self_referential=True` - константа
  `bot_output_as_message_dict`/`_normalize_history_record`; authority-assert -
  kind-based (`authority_for_kind`), т.е. проверяет UR-23.5-инвариант, а не отдельный
  детектор самообмана. Поведение корректное; формулировка evidence "самообман" шире
  проверки.
- **UR23-R1-NB-04 (test strength).** `test_direct_assembly_has_no_style_anchor_cycle` -
  строковый поиск по исходнику; переименованный метод/новая секция может обойти проверку.
  Runtime payload покрыт существующим `test_no_style_anchors_even_with_replies`; добавить
  runtime/структурную проверку в следующем тесте.

## 5. Прогоны (фактические, Windows worktree)

`C:\Code\Python\adminbot\.venv\Scripts\python.exe`, `-p no:cacheprovider`:

- `tests/test_ur_23_self_repeat.py` - **9 passed** (3.99s).
- 150: new + `test_soul1_style_repetition` + `test_soul1_style_policy` +
  `test_ur_bot_output_history` + `test_ur_context_selection` - **150 passed** (9.57s).
- 227: `test_direct_chat` 161 + `test_ur_c_2_live_wiring` 11 +
  `test_ur_c_3_live_proof` 5 + `test_ur_11_single_owner` 12 +
  `test_ur_11_writer_fallback` 15 + `test_ur_12` 8 + `test_ur_13` 8 + `test_ur_10` 7
  - **227 passed** (20.62s).
- 69: `test_direct_chat_prompts` 40 + `test_ur_c_3_real_fts` 10 +
  `test_ur_b_live_wiring` 19 - **69 passed** (7.65s).
- 33: `test_soul1_style_repetition` 23 + `test_ur_bot_output_history` 10 -
  **33 passed** (4.83s).
- `py_compile tests/test_ur_23_self_repeat.py` - rc=0.
- `git diff --check 1851389d5..HEAD` - rc=0.
Assertions не ослаблены: продуктовый diff 0, существующие тесты не менялись; новые 9
тестов - только добавление. Pre-existing `tests/test_history_w4_fixes.py` - **8 failed /
27 passed** (7.16s), тот же stale stub `_render_thread`; файл вне diff, base-прогон
отдельно не повторял (структурное доказательство + заявление Builder согласуются).

## 6. Строки и RFL

- **UR-23.6 - PARTIAL.** Exact/local repeat, old-joke exact trim, quote, no-imitate
  proven; semantic paraphrase not proven (`evaluate_duplicate` false; local repair не
  снимает). Bind PARTIAL; VERIFIED только при явном принятии детерминированного
  n-gram как finite "по смыслу", иначе follow-up.
- **UR-23.8 - VERIFIED.** TTL/ledger/date/addressee/Summary/Initiative/authority/no
  anchors доказаны на реальном DB/ledger; основа 23.1-23.5/23.7/09.5 переиспользуется.
- **Whole UR-C не закрыт**; release gate RED: остаются 20+ PENDING UR-C (UI/21.*,
  12.1/12.4, 13/13.8/BAN-03, RES/09.9) + dependency UR-A. Новых гейтов нет; owner QA
  не назначался.
- RFL без изменений: `UR13-R5-NB-01..04`, `UR12-R1-NB-01..03`, `UR11*`,
  `UR10-R1-NB-01..04`, `URC2B-R2-NB-02/03`, `URC3-*`. Новые: `UR23-R1-NB-01..04`.
- Ограничения: preprod, без live/LLM; семантика не проверялась; PG не затронут;
  visual gate не применим (UI не менялся).

## 7. Очистка

Temp probes `C:\Users\main\AppData\Local\Temp\opencode\ur23-probe\` удалены после прогона.
В репозитории создан только этот артефакт; продукт/тесты/карта/`progress_scope.json`/
`workflow_state.md` не менялись.
