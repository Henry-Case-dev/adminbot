# FCT-221 — независимое ревью отсутствия системной подмены

Дата: 2026-12-01
Роль: независимый Reviewer (read-only)
Кандидат: `30ec9a024c5e80170ae6c2702481c82a9873aaa4` (tree `a66a41c09efb6250de9930891f9ba4da9d36c56f`)
База: `04b8486f64b98bee5fd20dd767172add2ea4e96c`
Runtime: `2.58.276` (`config/settings.py:3618`)
Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\fc-trust-01-5efb63338e2a-4b7ba59b`
Строка: FCT-221 — «Reviewer подтверждает отсутствие системной подмены: лексическое пересечение не равно доказательству, URL/fetch не равен первоисточнику, сырой search_text не равен evidence».

## Вердикт

**NOT_CONFIRMED.**

Подмена «лексический/якорный след = доказательство» не закрыта на реальном пути
`run_retrieval → merge_claim_coverage`: серверная проверка дословной цитаты
(`evidence_quotes`) читает `ClaimEvidence.note`, а планировщик кладёт туда
пояснение/пустую строку, не пассаж. Поэтому для реальных `supports`-выборок
`note == ""`, проверка не запускается, и часть `supported`/`refuted`/`mixed`
сохраняется по одному `evidence_ref`, даже если цитата выдумана. Это ровно та
системная подмена, которую должна исключать FCT-221 (первый пункт).

Дополнительно: на fallback-пути `check_claim_envelope(retrieval=None)` сырые
блоки `search_text` по-прежнему превращаются в `ev-N` evidence и могут нести
положительный вердикт (третий пункт). Основной v2-путь при наличии retrieval
использует `refs_only=True` и этого не делает.

## Что проверено

1. **Lexical overlap ≠ proof.** Прослежены `search_aggregator.claim_relevance`
   (evidence-профиль `require_anchor=True`), `_relevance_for`, `_finalize_claim`,
   `_aggregate_factual_verdict`, `merge_claim_coverage`. Чистое словесное
   пересечение без якоря действительно понижается до `background_only`
   (`word_overlap_only`); year-conflict понижает до `qualifies`
   (`time:year_conflict`). Но на merge-слое привязка не enforced (F1).
2. **URL/fetch ≠ первоисточник.** Проверены `classify_source_kind`,
   `_material_role`, `_non_direct_publication`, `classify_publication_kind`,
   `_independence_group`/`independent`, `snippet_only`/`opened`. Успешный fetch
   роль не повышает; пресс-релиз/интерпретация понижаются до `qualifies`, если
   это не официальный primary. Основная часть риска закрыта на evidence-слое.
   Остаточный риск — публичная подпись (F3).
3. **Raw search_text ≠ evidence.** При наличии retrieval v2-ветка строит
   evidence только из структурных refs (`_evidence_delivery(..., refs_only=True)`,
   `factcheck_service.py:4134-4143`). Но при `retrieval is None` fallback
   разбирает сырой текст в evidence-строки (F2).

## Findings

### FCT221-F1 (blocking) — цитатная привязка инертна на реальном пути

**Ожидаемо (FCT-192 §2.3, инварианты 1–3; FCT-221 п.1):** часть
`supported`/`refuted` обязана иметь ≥1 cited evidence с валидной привязкой —
`number:<метрика>+<единица>` для количественного тезиса **или** дословную
цитату, найденную в `support` этой выдержки. `supported` без цитаты для
качественного тезиса и цитата, которой нет в пассаже, понижаются до
`insufficient_evidence` с человеческим `gap_note`.

**Фактически:** `_quote_bindings` и `has_passage` читают
`ClaimEvidence.note` (`services/factcheck_service.py:2879-2883`,
`:2981-2984`). Планировщик формирует `ClaimEvidence(note=note_item)`
(`services/factcheck_planner.py:3023-3027`), где `note_item` — это
`non_direct_note`/gap-пояснение (`:3368-3374`, `:3559-3562`), а не пассаж;
для обычного `supports` это `""`. Следовательно `has_passage` всегда `False`
для реальных подтверждающих выборок, и ветка `supported`/`refuted` не требует
цитаты (`:2987-3010`): `backed` остаётся `True`, `relation_binding == ""`.
Синтезированные части (`index is None`) тем более добавляются как `supported`
с `relation_binding=""` без проверки (`:2941-2956`).

При этом пассаж **есть** в переданных в merge durable-строках `evidence`
(`support`, `factcheck_service.py:4503`) и в `EvidenceRef.support`, но
параметр `evidence` в `merge_claim_coverage` не используется (проверено: в
теле функции 2833–3121 нет обращений к `evidence`), а `ClaimEvidence` поля
`support` не имеет. Тесты же фабрикуют `note=<пассаж>`
(`tests/test_fc_trust_relation_binding.py:282-291`, `:312-341`) — форма,
которой в продукте нет.

**Влияние:** модель может вернуть `supported` с одним `evidence_ref` и
выдуманной `evidence_quotes`; сервер оставит «подтверждается» и пустую
привязку. Пользователь получает положительный вердикт без проверенного
фрагмента — это и есть подмена «якорь/ссылка = доказательство». Зелёный
набор U2 (45 тестов) при этом ничего не доказывает: он кодирует неверную
форму входа.

**Независимое воспроизведение (реальный `run_retrieval`, те же двойники, что
в acceptance-тестах; полный вывод в отчёте сессии):**

```text
claim: Правительство перенесло новогодние каникулы на февраль 2027 года.
passage: В феврале 2027 года правительство обсуждало летние каникулы.
evidence: ev-1 role=supports strength=direct note='' basis=('time:на февраль 2027 года.',)
outcome: confirmed verified
payload evidence_quotes={'ev-1': 'Правительство официально перенесло каникулы'} (выдумана)
-> part: supported binding: '' top: supported
payload evidence_quotes={'ev-1': 'обсуждало летние каникулы'} (дословная)
-> part: supported binding: '' top: supported
payload без evidence_quotes
-> part: supported binding: '' top: supported
```

Тот же пассаж («обсуждало летние каникулы» вместо «перенесло новогодние
каникулы») классифицирован как `supports/direct`, outcome `confirmed` — то
есть ложное подтверждение по совпадению времени/слов проходит и до merge.

**Требование, которое нарушено:** FCT-221 п.1 (лексическое/якорное
пересечение не равно доказательству) и FCT-192 §2.3 инварианты 1–3
(обязательная цитата/метрика, понижение непривязанной positive-части).

### FCT221-F2 (blocking на fallback-пути) — сырой search_text снова становится evidence

**Ожидаемо (FCT-221 п.3):** сырые блоки поисковой выдачи не являются
evidence; evidence — только структурные refs текущего прогона.

**Фактически:** при `retrieval is None` (сбой планировщика) `_evidence_delivery`
вызывает `tf.evidence_rows_from_results` (`services/factcheck_service.py:520-524`;
`services/temporal_factcheck.py:1523`), который превращает блоки сырого
`search_text` в строки с `evidence_id=ev-N`, `url` (первая ссылка блока) и
`support=block[:1200]`. Эти строки идут в analyst-payload как evidence, а
`_downgrade_unbacked_positive` не понижает positive, если `evidence` непуст
(`services/factcheck_service.py:3191-3193`, вызов `:4326`).

**Воспроизведение:**

```text
raw search_text blocks: 2
  ev-1 https://government.ru/news/kanikuly support='Правительство перенесло каникулы...' source_kind=secondary
  ev-2 https://example.org/weather support='Другая заметка о погоде...'
positive with raw-text rows -> supported
```

**Влияние:** на пути деградации (планировщик не дал retrieval) положительный
вердикт может опираться на неоткрытые сниппеты, помеченные как evidence.
Основной v2-путь с retrieval этим не страдает; путь ограничен сбоем
планировщика, но он реален и достижим в проде.

**Требование:** FCT-221 п.3 (сырой search_text не равен evidence).

### FCT221-F3 (residual, non-blocking) — публичная подпись «первоисточник» остаётся URL-производной

`_SOURCE_KIND_LABELS["primary"] = "первоисточник"` (`services/factcheck_renderer.py:99-105`)
применяется к `EvidenceRef.source_kind`, который выводится из URL/домена
(`classify_source_kind`). Вычисленный `material_role`/`role_basis`
(«официальность ≠ первичность», `factcheck_planner.py:2772-2790`) в
`EvidenceRef`/рендер не попадает. Для `.gov`-страницы-перепечатки публичная
подпись может остаться «первоисточник». Это не основание вердикта (основной
риск №2 на evidence-слое закрыт), но остаточный разрыв между провенансом и
публичной подписью стоит закрыть отдельной задачей.

## Тесты и команды

Выполнено в worktree кандидата, интерпретатор
`C:\Code\Python\adminbot\.venv\Scripts\python.exe`:

- `pytest tests/test_fc_trust_relation_binding.py -q` → **45 passed**.
- `pytest tests/test_fc_trust_relation_binding.py tests/test_fc_trust_retrieval.py tests/test_fc_trust_verdict.py tests/test_fc_trust_s1_contract.py tests/test_fc_trust_assertion_kind.py tests/test_fc_trust_acceptance.py -q` → **197 passed, 7 skipped**.
- `pytest tests/test_fc_trust_*.py -q` → **337 passed, 7 skipped**, 1 внешнее
  StarletteDeprecationWarning (не относится к изменению).
- Независимые пробы (вне product/tests, temp): реальный `run_retrieval` +
  `verdict_from_payload` + `merge_claim_coverage`; результаты выше.
- `git rev-parse HEAD` → `30ec9a024c5e80170ae6c2702481c82a9873aaa4`;
  `git rev-parse HEAD^{tree}` → `a66a41c09efb6250de9930891f9ba4da9d36c56f`.

Зелёные тесты не опровергают F1: они используют `ClaimEvidence(note=<пассаж>)`,
тогда как продукт кладёт в `note` пояснение/`""`. Оракул не независим от
формы реализации и пропускает неверную реализацию.

## Ограничения

- Ревью code-level по точному дереву кандидата; SSH/прод не использовались,
  identity задеплоенного runtime независимо здесь не подтверждалась (принято
  утверждение постановки: runtime `2.58.276` = кандидат).
- Живой Telegram/провайдерный E2E не выполнялся; выводы F1/F2 воспроизведены
  детерминированно на реальных стадиях с существующими двойниками границ.
- Продукт, тесты, карты и очередь не редактировались; изменён только этот файл.

## Итог

FCT-221 **не подтверждена**: на основном пути серверная привязка цитаты
инертна (`note` вместо пассажа), поэтому `supported`/`refuted`/`mixed`
принимаются по одному `evidence_ref` и даже с выдуманной цитатой; на
fallback-пути сырой `search_text` снова становится evidence. Требуется
исправление: брать пассаж из `evidence`-строк (`support`) или `EvidenceRef.support`
в `merge_claim_coverage`, проверять цитату по нему, понижать непривязанные
positive-части (включая синтезированные), и не строить evidence из сырого
`search_text` в fallback. После исправления — повторное независимое ревью
точного кандидата.
