# UR-23.6 - narrow re-review r2 (finite acceptance after architect)

- Дата: **2026-11-24 15:55 +12:00** (2026-11-24 03:55Z).
- Роль: **Reviewer** (read-only; продукт/тесты/карта/`progress_scope.json`/`workflow_state.md`
  не правились; только этот артефакт).
- Кандидат: `c5839366036523cdc5f85706559360924d539015` (base `1851389d5`), tests-only,
  продуктовый diff 0. Текущий worktree HEAD `61d54788f` (UR-13/13.8 merge); файл
  `tests/test_ur_23_self_repeat.py` между `c58393660` и HEAD не менялся.
- Prior review: `plans/features/unified-reply/evidence/ur-23/review-r1.md`
  (sha256 `4f709aab939273940044095d9d148278df395b17e498f513e41ebc0ddbc60edb`), 23.6 PARTIAL
  (semantic paraphrase not proven).
- Architect: `710f8e223`,
  `plans/features/unified-reply/evidence/ui21/arch-final-b-2026-11-24.md`
  (`UR-C-B-ARCH-2026-11-24`): UR-23.6 finite-acceptance, target VERIFIED after independent
  review; residual `URC-B-23.6-NB-01`.
- Owner refs: `plans/owner_inputs/2026-11-05-unified-reply.md:335` (UR-23.6);
  `plans/owner_inputs/2026-11-05-remove-legacy-rephrasing-v2.md` R-04/R-05 (later corrective).

```json
{
  "review": "UR-23.6 narrow re-review - finite acceptance after architect",
  "verdict": "APPROVED",
  "candidate": "c5839366036523cdc5f85706559360924d539015",
  "base": "1851389d565f024df5d37f4422722e46804b7854",
  "prior_review": "plans/features/unified-reply/evidence/ur-23/review-r1.md (4f709aab...)",
  "prior_verdict": "UR-23.6 PARTIAL (semantic paraphrase not proven)",
  "architect": "710f8e223 (UR-C-B-ARCH-2026-11-24)",
  "owner_refs": [
    "plans/owner_inputs/2026-11-05-unified-reply.md:335",
    "plans/owner_inputs/2026-11-05-remove-legacy-rephrasing-v2.md R-04/R-05"
  ],
  "reviewed_rows": ["UR-23.6", "UR-23.8"],
  "recommended_rows": {
    "UR-23.6": "VERIFIED",
    "UR-23.8": "VERIFIED"
  },
  "decision": "Finite acceptance is met: generation-time own history in context + exact/n-gram observation + deterministic local tail removal. Post-hoc semantic paraphrase/reroll is explicitly forbidden by later owner R-04/R-05, so a semantic layer is out of scope/backlog, not a missing acceptance proof.",
  "blockers": [],
  "residuals": [
    "URC-B-23.6-NB-01 semantic paraphrase is out of scope/backlog (post-hoc semantic rewrite forbidden by R-04/R-05)",
    "UR23-R1-NB-02..04 test-strength notes remain (single-sentence quote, self_referential constant, static anchor check)"
  ],
  "whole_ur_c": false,
  "release_gate": "RED: whole UR-C not closed; UR-23.6 can bind VERIFIED; remaining UR-C rows and UR-A dependency",
  "deploy": "none",
  "production_claims": "none; read-only preprod evidence review"
}
```

## 1. Решение

`UR-23.6` **VERIFIED-recommended**. Finite acceptance считается выполненным:
самоповтор контролируется на generation-time (собственная доставленная история в
каноническом контексте) + exact/n-грамм наблюдением и локальным детерминированным
снятием повторяющегося хвоста. Semantic paraphrase/reroll **не требуется**: позднее
owner-решение R-04/R-05 прямо запрещает постфактум смысловую правку/переписывание
завершённого текста; причина повторов лечится в L1/контексте/истории собственных
ответов. Поэтому `URC-B-23.6-NB-01` - backlog/out-of-scope, а не отсутствующее
доказательство acceptance.

Prior r1 PARTIAL был основан на предпосылке, что semantic paraphrase обязателен.
Эта предпосылка не подтверждается более поздним owner-решением и architect decision;
r1 PARTIAL в части 23.6 **superseded** данным r2. 23.8 остаётся VERIFIED (r1).

## 2. Owner/source constraints (why finite acceptance is exact/n-gram, not semantic)

- **UR-23.6 source** (`2026-11-05-unified-reply.md:335`): «Самоповтор контролировать
  **по смыслу и локальному контексту**: повторный ответ на тот же вопрос не обязан
  избегать факта, но не должен бесконечно зацикливаться на старой шутке. Повторять
  собственную цитату можно, если пользователь об этом попросил. Удалить директиву
  "подражай предыдущим ответам"; **не исключать** собственные реплики из диалога ради
  борьбы с самоподражанием.»
- **Later corrective R-04** (2026-11-05 v2): свободный L2 не может вызывать новый
  LLM-вызов/смысловую правку из-за `duplicate_guard_retry`, `freshness_retry`,
  `cliche_retry` и эквивалентов; главное правило - финальный текст создаётся одним
  Writer, после него допускаются только детерминированные несмысловые преобразования.
- **Later corrective R-05.1/R-05.3**: удалить `duplicate_guard_retry` и аналоги,
  когда завершённый авторский текст переписывается только потому, что совпал/похож на
  прошлое **другое** сообщение бота (скрытый reroll); сохранить защиту от повторной
  **доставки**; если бот часто повторяется - лечить причину в L1/контексте/истории
  собственных ответов, **не** постфактум редактировать одинаковый текст. Для двух разных
  вопросов одинаковый ответ может быть законным.
- **Corrective compatibility table**: UNIFIED-REPLY UR-14/UR-23 - «Бот помнит свои
  ответы, но не подражает им автоматически. Сохранить; не путать с post-hoc duplicate
  reroll.»

Вывод: «по смыслу» в UR-23.6 исполняется на **generation-time** (L1/L2 видит
собственную историю и решает, повторять ли), а не постфактум semantic-similarity
модулем. Post-hoc semantic paraphrase был бы ровно тем запрещённым reroll/rewrite,
который owner удалил. Architect decision `710f8e223` фиксирует эту интерпретацию;
это не ослабление acceptance, а приведение его к более позднему owner-решению.

## 3. Evidence mapping (r1 tests + actual product state)

- **Generation-time own history:** UR-23.8 VERIFIED (r1) - ledger собственных
  доставленных ответов является каноническими данными диалога; r1 tests
  `test_ttl_expired_answer_recovers_date_and_addressee` (ответ после TTL в
  `build_context_selection` с датой/адресатом) и
  `test_ledger_self_output_is_dialog_fact_not_style_anchor` (bot_statement/
  self_output/supporting, без style-anchor) доказывают, что история собственных
  ответов доступна сборке контекста.
- **Exact duplicate - наблюдение, не reroll:** r1
  `test_repeat_on_new_turn_is_delivered_as_written`: `evaluate_duplicate(answer,
  answer, new_tg_message_id=5002)` -> `duplicate=True, exempt=False`; у вердикта/
  модуля нет `regeneration_allowed`/`paraphrase`; `apply_style_policy` оставляет
  текст, повтор `critical`, `repaired` нет.
- **Локальное снятие старой шутки:** r1 `test_old_joke_loop_is_trimmed_not_regenerated`:
  `detect_repetition` -> sticky n-граммы; `_local_repetition_repair` снимает только
  повторяющийся хвост, содержательная часть `Смотри, что вышло.` сохранена;
  repair-callback не вызван (`calls=0`, `repair_used=0`) - нет второго LLM-автора.
- **Цитата по прямой просьбе:** r1 `test_requested_quote_of_own_words_is_not_trimmed`
  - цитата остаётся, `repaired` нет. (Тест односоставный - NB-02; multi-sentence
  probe r1 показал, что `_QUOTED_RE` реально защищает.)
- **Нет imitate/style anchors:** r1 `test_active_prompt_blocks_have_no_imitate_anchor`
  (114 `prompt_registry` блоков, hits=[]); `test_direct_assembly_has_no_style_anchor_cycle`
  (нет `_build_style_anchors`, anchors-секции, точной фразы); существующий
  `test_direct_chat.py::test_no_style_anchors_even_with_replies` покрывает runtime.
- **Product state at `c58393660` (read-only grep):** `response_freshness.py` не
  содержит `regeneration_allowed`/`paraphrase` (только комментарий, что
  paraphrase-postprocessor запрещён); `direct_chat_service.py` не содержит активного
  `duplicate_guard_retry` (только RLR-04-комментарий, что reroll снят);
  `param_catalog.py` содержит `duplicate_text_regeneration` с `MIGRATION_REMOVED` и
  consumer «нет (снято RLR-04: duplicate_guard_retry и текстовый reroll удалены)».
  Это подтверждает, что post-hoc duplicate reroll не активен.
- **Почему semantic paraphrase - backlog:** R-04/R-05 запрещают постфактум смысловую
  правку/reroll; semantic-similarity слой был бы нарушением owner-решения. Если
  owner когда-то попросит semantic-детектор, это отдельное решение/эпик, не
  acceptance UR-23.6. `URC-B-23.6-NB-01` остаётся backlog/out-of-scope.

## 4. Проверки

- `tests/test_ur_23_self_repeat.py` на текущем worktree (файл между `c58393660`
  и HEAD не менялся) - **9 passed** (3.95s).
- Prior r1 для того же кандидата: 150/227/69/33 passed; `py_compile`/`diff --check`
  rc=0; `test_history_w4_fixes` 8 failed - stale `_render_thread`, не в diff.
- В этом re-review продукт/тесты не менялись; новый код не добавлялся; повторный
  полный прогон не требуется для narrow acceptance-вопроса. Deploy/SSH/LLM/прод
  не вызывались.

## 5. Строки, residual, RFL

- **UR-23.6 - VERIFIED-recommended.** Finite acceptance: generation-time own history
  (UR-23.8) + exact/n-грамм observation + deterministic local tail removal; no
  post-hoc reroll/paraphrase; quote/no-imitate covered. Semantic paraphrase =
  out-of-scope/backlog per later owner R-04/R-05.
- **UR-23.8 - VERIFIED** (r1, unchanged).
- **Whole UR-C не закрыт.** Release gate RED: остаются другие UR-C строки/UI/21.*,
  12.1/12.4, 13-partial residuals и UR-A dependency. Новых гейтов/очередей нет;
  owner QA не назначался.
- Residual: `URC-B-23.6-NB-01` (semantic paraphrase out of scope/backlog);
  `UR23-R1-NB-02` (single-sentence quote test), `NB-03` (self_referential constant),
  `NB-04` (static anchor check) remain test-strength notes, not blockers.
- RFL без изменений: `UR13-R5-NB-01..04`, `UR23-R1-NB-01..04`, `UR12-R1-NB-01..03`,
  `UR11*`, `UR10-R1-NB-01..04`, `URC2B-R2-NB-02/03`, `URC3-*`,
  `URC-B-13.8-NB-01`.

## 6. Очистка

Temp probes удалены после прогона; в репозитории создан только этот артефакт.
