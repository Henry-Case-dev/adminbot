# P0 DIRECT-TRIGGER / L1 AUTONOMY — lane 1 review r1 (2026-11-26)

Независимое ревью контрактной приёмки lane 1. Reviewer: `ses_decf822a5ffeXEhu0SKfTafRk3`.
Владелец карты/очереди — Orchestrator; этот файл — единственный артефакт ревью, ничего не деплоилось,
не мержилось, не пушилось; правки product/tests не вносились.

- Контракт: `plans/owner_inputs/2026-11-26-p0-direct-trigger-l1-media.md`
  (sha256 `528eac7f41c79373676df80f4b4dc32ddf7d4fb9d3ccf3debe9b2f731a2275b2`), §2, §3, таблица §5.
- Строки: `plans/features/unified-reply/requirements-map-p0-trigger-2026-11-26.json`
  (`P0T-OWN-01/02`, `P0T-QUOTE-01`, `P0T-PROV-01`, `P0T-KEEP-01`, `P0T-FORCE-01`, `P0T-SILENT-01`,
  `P0T-REACT-01`, `P0T-RECOV-01`, `P0T-TASK-01`, `P0T-REPLY-01`).
- Границы: `AGENTS.md` «BOUNDED ACCEPTANCE AND LONG-TERM PRODUCT QUALITY».
- Кандидат: ветка `fix/p0-trigger-force`, код `4e5374536e45bcf97e9aa8544d68493fa2cbe6e0`,
  evidence-коммиты `c7a8931a8` / `a40880161`; база `f2cb38c8412506261504b4000f7a7a53be143851` (2.58.247).
- Evidence Builder: `plans/features/unified-reply/evidence/p0-trigger-force-2026-11-26.md`.

```json
{
  "verdict": "NEEDS_FIXES",
  "candidate": "4e5374536e45bcf97e9aa8544d68493fa2cbe6e0",
  "candidate_branch_tip": "c7a8931a864b9b1c81955038220407068a2da132",
  "base": "f2cb38c8412506261504b4000f7a7a53be143851",
  "contract_sha256": "528eac7f41c79373676df80f4b4dc32ddf7d4fb9d3ccf3debe9b2f731a2275b2",
  "reviewer_session": "ses_decf822a5ffeXEhu0SKfTafRk3",
  "rows": {
    "P0T-OWN-01": "PASS",
    "P0T-OWN-02": "PASS",
    "P0T-QUOTE-01": "PASS",
    "P0T-PROV-01": "PASS_WITH_BLOCKING_FINDING",
    "P0T-KEEP-01": "PASS",
    "P0T-FORCE-01": "PASS",
    "P0T-SILENT-01": "PASS",
    "P0T-REACT-01": "PASS",
    "P0T-RECOV-01": "PASS",
    "P0T-TASK-01": "PASS",
    "P0T-REPLY-01": "NOT_ASSESSED_OUT_OF_LANE"
  },
  "removed_mechanism_check": {
    "force_reply_required": "removed (matrix result, DecisionContext field, DIRECT_TRIGGER/DECISION_COMPLETE emit+whitelist)",
    "TRIGGER_FORCE_KEYWORD": "removed (no matches outside plans)",
    "FORCE_LINE": "removed from services/direct_l1.py and from L1 context injection; direct_l1_corrective_r1 now asserts absence",
    "preset_ACTION_REPLY_for_keyword": "removed (pre_action=ACTION_REPLY remains only as default at 6078 and on reply_to_bot+autonomous-disabled config branch)",
    "post_l1_override": "removed",
    "service_second_botword_regex": "removed (services/direct_chat_service.py uses command_prefix; no _BOTWORD_RE)",
    "delivery_force_reply/direct_request_from_keyword": "removed (always False from this path; field inert, no consumer reads it)",
    "residual_forced_reply_path": false,
    "notes": [
      "direct_force_reply_total still recorded at direct_chat_service.py:6193 on the reply_to_bot + flags.chat_autonomous_reply_enabled=false branch (not keyword-driven, metric label only)",
      "REASON_FORCE_DIRECT='force_direct' stays in REASON_CODES vocabulary as historical telemetry, never produced",
      "_plan_direct_l1(force_required=False) compatibility parameter is ignored and cannot reach DeliveryPolicy or the L1 prompt"
    ]
  },
  "provenance_check": {
    "single_classifier": true,
    "handler_decides_once": true,
    "service_does_not_reclassify_with_passed_type": true,
    "forwarded_text_and_caption": "no trigger",
    "hidden_origin": "no trigger",
    "channel_origin": "no trigger",
    "third_party_bot": "no trigger",
    "blockquote_in_caption_utf16": "own part outside quote still triggers; quoted keyword ignored",
    "native_quote_plus_own_keyword": "triggers on own text",
    "reply_to_forwarded_with_own_words": "triggers",
    "reply_to_bot": "triggers (reply_to_bot)",
    "forwarded_material_in_turn_context": "present (probe)"
  },
  "l1_autonomy_check": {
    "reply": "executes",
    "silent_genuine_address": "moai reaction, no text, no l2 call",
    "silent_without_genuine_address": "no moai",
    "react": "chosen emoji executed, no text",
    "empty_or_failed_l1_on_genuine_address": "recovery text reply, no moai",
    "concrete_task": "reply executed",
    "keyword_does_not_narrow_allowed_actions": true
  },
  "tests": {
    "new_file_fix": "20 passed",
    "new_file_base": "14 failed / 6 passed",
    "affected_31_file_list_fix": "896 passed / 1 failed (test_auto_budget_asap31, identical on base)",
    "seven_file_comparison_fix": "14 failed / 109 passed",
    "seven_file_comparison_base": "15 failed / 108 passed (all 14 candidate failures identical on base; base has 1 extra flaky failure)",
    "candidate_caused_suite_regressions": [
      "tests/test_rlr_observability.py::test_normal_turn_traces_stages_and_digests_match[False]",
      "tests/test_rlr_observability.py::test_normal_turn_traces_stages_and_digests_match[True]",
      "tests/test_direct_llm_decision_asap32.py::TestDecisionMaker::test_force_keyword_reply_hard_gate"
    ],
    "regression_base_control": "same three files: base 40 passed, candidate 3 failed"
  },
  "base_red": "confirmed: 14/6 on the new file; 14 candidate legacy failures reproduce identically on base (15 on base incl. one extra flaky)",
  "mutations": {
    "m1_restore_post_l1_override": "killed by 6 tests (test_l1_silent_gets_moai_not_text, test_l1_react_executes_chosen_reaction, 4 in test_asap7_direct_l1)",
    "m2_forwarded_text_counts_as_own": "killed by 4 tests (3 forwarded/* in new file + own channel-forward probe)",
    "m3_silent_after_address_skips_moai": "killed by test_l1_silent_gets_moai_not_text",
    "restore": "git checkout -- of mutated files; worktree status clean, HEAD back at c7a8931a8"
  },
  "probes": {
    "count": 8,
    "on_candidate": "8 passed",
    "on_base": "6 failed / 1 passed (empty-L1 recovery) — probes discriminate; 8th (context retention) is base-compatible by design",
    "list": [
      "caption blockquote with emoji prefix (UTF-16 offsets) + own keyword outside quote -> trigger",
      "caption fully quoted (emoji prefix) -> no trigger",
      "native TextQuote + own keyword -> trigger",
      "channel-origin forward -> no trigger",
      "service ignores keyword when handler passed free_will (no reclassification)",
      "service trusts passed keyword even without the word in text",
      "empty L1 on genuine keyword -> recovery reply, no moai",
      "forwarded caption of the replied-to track present in L1 planner context (P0T-KEEP-01)"
    ]
  },
  "write_scope_violations": [],
  "findings": [
    {
      "finding_id": "P0T-R1-F1",
      "class": "IN_SCOPE",
      "blocking": true,
      "summary": "The renamed trigger value ('force_keyword' -> 'keyword') was not propagated to two existing consumers: 3 tests that were green on base now fail, and web/app.js TURN_CODE_DICTS.trigger has no 'keyword' entry",
      "contract_refs": [
        "owner_inputs/2026-11-26 §2 (line 81: результат определения команды и её происхождения передаётся по существующему контуру без расхождений)",
        "map P0T-PROV-01 acceptance",
        "map P0T-FORCE-01 (механизм удалён, а не обойдён; противоречащие проверки должны быть приведены к новому контракту)"
      ],
      "reproduction": "worktree candidate, PYTHONPATH=<worktree>: python -m pytest tests/test_rlr_observability.py tests/test_direct_llm_decision_asap32.py -q -> 3 failed; same command on base f2cb38c84 -> 40 passed",
      "expected": "suite stays green: trace contract test asserts the current enum value, forced-reply test rewritten to the owner's 26.11 contract, UI label dict covers 'keyword'",
      "actual": "assert 'keyword' == 'force_keyword'; test_force_keyword_reply_hard_gate expects a forced text reply for 'бот, ахахах' while the matrix now chooses a reaction"
    },
    {
      "finding_id": "P0T-R1-F2",
      "class": "BACKLOG_ONLY",
      "blocking": false,
      "summary": "Builder evidence says the direct_force_reply_total counter was removed; it is still recorded at direct_chat_service.py:6193 for reply_to_bot with flags.chat_autonomous_reply_enabled=false (no forced text, metric label only)",
      "contract_refs": ["owner_inputs/2026-11-26 §3"]
    },
    {
      "finding_id": "P0T-R1-F3",
      "class": "BACKLOG_ONLY",
      "blocking": false,
      "summary": "web/app.js TURN_CODE_DICTS.trigger lacks a 'keyword' label (mapping currently unreferenced in app.js), and tools/ui_urf_visual_e2e.py still builds a 'force_keyword' fixture",
      "contract_refs": ["owner_inputs/2026-11-26 §2"]
    }
  ],
  "proof_limitations": [
    "No production runtime: per-chat persisted toggles (flags.chat_decision_ignore_trivial_enabled / chat_decision_reactions_enabled / chat_silent_ack_enabled) were not read from the prod DB; factory defaults in config/settings.py are True and were verified in code. With ignore_trivial=false SILENT is not offered to L1 at all (pre-existing product gate, not keyword-driven).",
    "No real LLM run: L1 actions injected through existing test mechanisms (test_asap7_direct_l1._drive), as the contract §5 allows.",
    "Section 4 (media binding / reply target, P0T-REPLY-01, P0T-MEDIA-01) is a separate registered lane (worktree fix/p0-media-bind-f2 at base f2cb38c84); this candidate does not touch delivery target selection and is not judged on that row.",
    "Diagnostic callers (tools/rlr_live_proof.py) call handle() without trigger_type; they get the command_prefix fallback without message provenance. Not a production entry and cannot force a reply."
  ]
}
```

## 1. Что проверено в коде

Хендлер `handlers/direct_chat.py`:

- `_direct_trigger_type()` (L276–333) — единственное решение: reply → пересылка/чужой бот (отказ) →
  mention-entity → собственный `@username` → имя персоны → keyword-семейство; возвращает
  `command_prefix.TRIGGER_*`. `_is_direct_trigger_unscoped()` стал тонкой обёрткой (L336–343).
- `direct_chat_handler()` (L621–677): сообщения ботов → UNHANDLED; `text = own_message_text(message)`;
  триггер вычисляется один раз и передаётся в `handle(..., trigger_type=...)`.
- `_has_bot_mention()` (L232–254): entity объявлений и text_mention внутри `blockquote`-спанов
  игнорируются (UTF-16 диапазоны), т.е. цитата не даёт mention.
- `_BOTWORD_RE` теперь ссылается на `command_prefix.BOTWORD_RE` — второго regex нет.

Сервис `services/direct_chat_service.py`:

- `_BOTWORD_RE = re.compile(r"(?i)\bбот\w*")` удалён (L1590–1594).
- `_resolve_direct_trigger()` возвращает только тип; при переданном `trigger_type` текст не
  переклассифицируется (L1702–1741).
- `DecisionContext.force_reply_required` удалён; `emit_direct_trigger()` без force-поля;
  `agentic_events.EVENT_FIELDS[DIRECT_TRIGGER|DECISION_COMPLETE]` без `force_reply_required`.
- Предустановка `pre_action = ACTION_REPLY` / `REASON_FORCE_DIRECT` для keyword удалена;
  пост-L1 переопределение удалено (L6643–6654); `_l1_condition_parts` больше не содержит FORCE_LINE
  (L9110–9116; пустая строка отфильтровывается в `force_line=` L9158).
- `_execute_silent_ack(addressed_trigger=...)` вызывается с `_is_genuine_address(_trigger_type)`
  во всех трёх точках (L6281, L6704, L7498).
- `_decision_addressed()` больше не ищет «бот»-слово в полном query (L5440–5457).
- `_f6_chat_facts()` (L20436–20445) определяет пересылку по `is_forward`/`forward_source` строки
  smart_messages и не считает keyword обращением; колонки реально выбираются в
  `Database.get_smart_window` (services/database.py:8603–8610).
- `DeliveryPolicy(force_reply=True)` не выставляется; поле осталось в `turn_types.py` и никем не
  читается (`git grep force_reply` — только запись/комментарии).

`services/command_prefix.py`: `own_message_text()` — метаданные пересылки (`forward_origin`, включая
`MessageOriginHiddenUser`/`MessageOriginChannel`), бот-автор → "", иначе text/caption с удалением
`blockquote`/`expandable_blockquote` по UTF-16 спанам; reply-связь не является происхождением.
Никакого нового классификатора, гейта или LLM-вызова в диффе нет (только существующий текст
`AUTONOMOUS_LINE` для reply-to-bot).

## 2. Собственные проверки (не из набора Builder)

Кейсы (все — через реальные aiogram-объекты; UTF-16 смещения считались независимо):

1. подпись `🎵🎵 скидочный бот\n\nбот, что это за трек?` с `blockquote` на первом фрагменте →
   собственный текст без цитаты, триггер `keyword` (эмодзи до цитаты сдвигает UTF-16 offset);
2. полностью цитируемая подпись с эмодзи → триггера нет;
3. нативная `TextQuote` («скидочный бот») + собственный «бот, это что за трек?» → триггер;
4. пересылка из канала → триггера нет;
5. `handle(trigger_type="free_will")` при тексте с «бот» → 🗿 нет (сервис не переклассифицирует);
6. `handle(trigger_type="keyword")` при тексте без «бот» → 🗿 есть (сервис доверяет типу);
7. пустой ответ L1 при действительном «бот» → recovery-текст, 🗿 нет;
8. пересланная подпись трека, на который отвечает участник, присутствует в контексте L1-планировщика
   (P0T-KEEP-01).

На базе те же кейсы: 6 падают, 1 проходит (пустой L1 — сохранённое поведение). То есть проверки
различающие, а не тавтологичные.

## 3. RED/GREEN и legacy

- `tests/test_p0_trigger_force_l1.py`: fix — 20 passed; база (git archive f2cb38c84 + файл теста) —
  14 failed / 6 passed. Совпадает с заявлением Builder.
- Сравнение 7 файлов: fix 14 failed / 109 passed, база 15 failed / 108 passed; все 14 падений
  кандидата присутствуют в базе (на базе дополнительно падает флаки
  `test_continuation_full_handle_writer_answer_after_real_read`).
- Список Builder из 31 файла: 896 passed / 1 failed (`test_auto_budget_asap31`, падает и на базе).
- За пределами списка Builder: `tests/test_rlr_observability.py` (2 параметра) и
  `tests/test_direct_llm_decision_asap32.py::TestDecisionMaker::test_force_keyword_reply_hard_gate`
  зелёные на базе (40 passed), красные на кандидате — это находка P0T-R1-F1.

## 4. Мутации

| Мутация | Результат |
|---|---|
| вернуть пост-L1 override `keyword → reply` | убита 6 тестами (включая новые silent/react) |
| считать пересылку собственным текстом (command_prefix + handler gate) | убита 4 тестами (3 forwarded + канал-проба) |
| silent после обращения без 🗿 (`addressed_trigger=False`) | убита `test_l1_silent_gets_moai_not_text` |

После каждой мутации файлы восстановлены `git checkout --`; `git status --porcelain` пуст,
HEAD вернулся на `c7a8931a8`.

## 5. Вердикт и что нужно исправить

Поведенческая часть контракта §2–§3 выполнена: принудительный текстовый ответ на ключевое слово
устранён на всём пути (нет остаточного механизма под другим именем), происхождение команды
определяется один раз по собственным метаданным, L1 свободно выбирает reply/silent/react,
🗿 привязан к действительному обращению, recovery не выдаётся за молчание, пересылки сохранены
в контексте.

Блокирует приёмку только несогласованность потребителей переименованного значения триггера
(P0T-R1-F1): 3 ранее зелёных теста краснеют из-за кандидата, и словарь подписей Mini App не знает
`keyword`. Исправление ограничено: привести эти проверки к контракту владельца 26.11.2026 и
добавить подпись `keyword`; повторно прогонять весь набор не требуется — достаточно этих трёх
файлов, нового файла и затронутых строк P0T-PROV-01/P0T-FORCE-01.

Остальное — BACKLOG_ONLY (P0T-R1-F2, P0T-R1-F3), текущий кандидат не блокируют.