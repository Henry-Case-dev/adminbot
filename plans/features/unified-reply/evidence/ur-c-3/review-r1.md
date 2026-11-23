# UR-C-3 real-DB live proof - независимое ревью r1 (3a5c6c219)

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-24 04:31 +12:00 (2026-11-23T16:31Z).
Режим: read-only review; единственная запись - этот артефакт в master checkout.
Код/тесты/карта/`progress_scope.json`/`workflow_state.md` не менялись. Deploy/SSH/LLM/прод не вызывались.

```json
{
  "review": "UR-C-3 real-DB live proof: UR-09.1/09.6/11.6/13.6/UR-BAN-04, r1",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "reviewed_base": "d17bf2e516c77d2788896b4abc58af50ee0e607f",
  "reviewed_tip": "3a5c6c2191bcbdfd9f066668d85f6af30bbae219",
  "implementation_candidate": "1153035ff78d8161473e8e0da975d576c1f2fe29",
  "post_candidate_commits": [
    "a3e1ce62bc75270dc5b80a28d76a3b46b8c2bdd0",
    "1e04d1ae17154d5df7cf88c637ce34e80cc47f57",
    "3a5c6c2191bcbdfd9f066668d85f6af30bbae219"
  ],
  "branch": "fix/ur-c-2-context-selection",
  "pm_plan": "757cf3613",
  "review_worktree": "WorkspaceData/worktrees/c742e4de9e92c489/unified-reply-ur-c-2-context-9dfca0f5eb5f-c196e737",
  "scope": {
    "diff": "d17bf2e51..3a5c6c219: 5 files, +1041/-11 (git diff --numstat)",
    "product_files": [
      "services/mca_retrieval_context.py (+31/-10)"
    ],
    "test_files": [
      "tests/test_ur_c_3_real_fts.py (new, 477)",
      "tests/test_ur_c_3_live_proof.py (new, 354)",
      "tests/test_memory_unified_retrieval.py (+5/-1)"
    ],
    "evidence_files": [
      "plans/features/unified-reply/evidence/ur-c-3/builder-2026-11-24.md (new, 174)"
    ],
    "forbidden_files_changed": 0,
    "direct_l1_database_ddl_param_catalog_web_embedding": 0,
    "progress_scope_or_workflow_state": 0,
    "new_thresholds_or_prompts_or_quotas": 0,
    "second_allocator": 0,
    "independent_order_probe": "full.memory order = tier2 msg:100 (real FTS), tier3 fact:5, tier4 msg:990",
    "one_build_one_allocate": "probe: build_context_selection=1, allocate_selection=1 (live compose)",
    "candidate_worktree_clean": true,
    "remote_branch_equals_tip": true,
    "no_force_push": true,
    "no_deploy_ssh_llm_prod": true
  },
  "rows": {
    "UR-09.1": "VERIFIED_RECOMMENDED",
    "UR-09.6": "VERIFIED_RECOMMENDED",
    "UR-11.6": "VERIFIED_RECOMMENDED",
    "UR-13.6": "VERIFIED_RECOMMENDED",
    "UR-BAN-04": "VERIFIED_RECOMMENDED (row acceptance); external-evidence leg PARTIAL/contract-only - no live producer"
  },
  "rfl": {
    "URC2-RFL-01": "CLOSED (memory leg is live; real FTS/graph/thread proof; reviewer decision)",
    "URC3-NB-01": "OPEN_NONBLOCKING (overflow_parts in SelectionProvenance/allocation; PreparedTurnPayload exposes only budget.physical_overflow)",
    "URC3-R1-RFL-01": "OPEN_NONBLOCKING (KIND_EXTERNAL_EVIDENCE has no live producer in Direct-L2; only authority_for_kind contract asserted)"
  },
  "whole_ur_c": false,
  "remaining_ur_c_pending_after_this_increment": 37,
  "blockers": [],
  "findings": [
    {
      "finding_id": "URC3-R1-NB-01",
      "severity": "nonblocking",
      "class": "BACKLOG_ONLY",
      "title": "subject uid precedence in helper differs from canonical person scope",
      "source": "services/mca_retrieval_context.py:3222-3239; canonical scope services/database.py:12668-12687",
      "expected": "subject_ref_id is authoritative when present; target_user numeric only as legacy fallback",
      "actual": "helper tries target_user first; probe {'target_user': 10, 'subject_ref_id': 20} -> 10; {'target_user': 'Аня', 'subject_ref_id': 10} -> 10",
      "impact": "only a row whose target_user is numeric AND differs from subject_ref_id; live writes store a name in target_user, so no live defect demonstrated",
      "reproduction": "probe matrix: name+ref=10 -> 10; numeric 10+ref 20 -> 10; both empty -> None; name only -> None",
      "disposition": "backlog: prefer subject_ref_id when both parse, or document the legacy precedence; no code change required for this candidate"
    },
    {
      "finding_id": "URC3-R1-NB-02",
      "severity": "nonblocking",
      "class": "BACKLOG_ONLY / document in binding",
      "title": "identity fix activates apply_subject_gate for real rows",
      "source": "services/mca_retrieval_context.py:1684-1716 (gate), :2996 (call), :3275 (subject id)",
      "expected": "documented MEM-06.7 gate: a candidate declaring another subject is kept only with query-token overlap",
      "actual": "probe with real-name graph rows: fixed helper drops foreign fact:2 (dropped=['fact:2']); pre-fix helper keeps both facts (dropped=[])",
      "impact": "real foreign facts without lexical overlap can now be dropped, not merely down-ranked; aligns with UR-13.6, but builder evidence does not mention this delta and new tests do not assert the drop path for real rows",
      "reproduction": "probe: retrieve(subject_entity_ids=(10,)) over addressee + foreign facts; fixed vs _subject_entity_id_of_row=lambda row: None",
      "disposition": "document in binding/row evidence; optional focused gate test in a later increment; not a blocker"
    },
    {
      "finding_id": "URC3-NB-01",
      "severity": "nonblocking",
      "class": "RFL / observability",
      "title": "physical overflow parts are not in PreparedTurnPayload",
      "source": "services/direct_context_composer.py:1000,1018,1733-1775; PreparedTurnPayload fields probe",
      "expected": "no silent loss; overflow parts are explicitly named",
      "actual": "allocation.provenance.overflow_parts contains parts with reason_code=physical_overflow and part indices; PreparedTurnPayload has budget.physical_overflow and blocks but no overflow_parts list",
      "impact": "UR-11.6 acceptance does not require per-part payload; parts are visible in-process and counted by the overflow event. A durable trace/inspector requirement would need a follow-up",
      "reproduction": "test_ur_11_6_physical_overflow_reports_parts_without_loss asserts coverage on the real allocator result; probe shows PreparedTurnPayload fields lack overflow_parts",
      "disposition": "nonblocking; keep URC3-NB-01 open for trace/inspector or a future UR-13.8 durable-parts requirement"
    },
    {
      "finding_id": "URC3-R1-RFL-01",
      "severity": "nonblocking",
      "class": "RFL",
      "title": "external evidence leg is contract-only",
      "source": "tests/test_ur_c_3_live_proof.py:335-338; no live KIND_EXTERNAL_EVIDENCE producer in Direct-L2",
      "expected": "if the authority matrix is claimed for a live payload, external evidence should be a live primary fragment",
      "actual": "only authority_for_kind(KIND_EXTERNAL_EVIDENCE) == AUTHORITY_PRIMARY is asserted; no external fragment is produced or injected",
      "impact": "UR-BAN-04 own map acceptance (summary/bot/graph authority; bot words available) is met; the external leg is not proven end-to-end and must not be cited as live-proven",
      "reproduction": "authority matrix test; payload has participant/episode/bot/fact/summary markers, no external marker",
      "disposition": "RFL: bind UR-BAN-04 with this limitation, or keep the external leg PARTIAL until a real producer exists; taxonomy/producer belongs to UR-13.4/UR-13"
    }
  ]
}
```

## 1. Проверенный кандидат и границы

| Пункт | Факт |
|---|---|
| Base | `d17bf2e51` (`fix/ur-c-2b`: raw capacity fixed P0 and dropped episode kind) |
| Implementation candidate | `1153035ff` (product + tests) |
| Final HEAD | `3a5c6c219`; после `1153035ff` - только удаление неиспользуемых импортов (`a3e1ce62b`) и evidence-комментарии (`1e04d1ae1`, `3a5c6c219`); поведение/набор тестов не менялись |
| Diff | 5 файлов; продукт - только `services/mca_retrieval_context.py` (+31/-10) |
| Чистота | worktree чистый, `git status -sb` = `...origin/fix/...` (remote = tip), force push не выполнялся |
| Запреты | `direct_l1.py`, `database.py`/DDL, `param_catalog.py`, `web/**`, миграции, промпты, `progress_scope.json`, `workflow_state.md` - 0 изменений |
| Инфраструктура | deploy/SSH/LLM/прод не вызывались; временные probe-скрипты и base-checkout удалены |
| Один allocator | probe live compose: `build_context_selection=1`, `allocate_selection=1`; 10 live-тестов включают zero block allocator |

## 2. Real-DB proof (UR-09.1, URC2-RFL-01)

Проверено по фактическим assertions, не по прозе evidence:

- `test_ur_09_1_real_fts_message_beyond_window_lands_in_payload` (`tests/test_ur_c_3_real_fts.py:126`): реальный `DatabaseService` (temp SQLite, штатная схема/FTS5), сообщение `tg=100` вне `get_window_messages`; в payload есть текст и `source_id=msg:100` в `PreparedTurnPayload.event_blocks`; окно содержит только другие `tg` (`100` не в окне).
- `test_ur_09_1_real_fts_spots_bounded_reads` (`:159`): spy на реальные `search_messages_fts`/`search_graph_facts_fts`/`get_messages_around`; фактические лимиты `0 < limit <= 64`, соседи `0..4` - bounded reads, не скан корпуса.
- `test_ur_09_1_real_graph_facts_fts_beyond_window` (`:233`) и negative control (`:260`): graph_facts FTS находит факт вне окна; пустой канал - факта нет.
- `test_ur_09_1_real_thread_chain_beyond_window` (`:431`) и negative control (`:454`): reply-parent без слов запроса достаётся только реальным `thread_chain.collect_thread_chain`; пустой канал - родителя нет.
- Falsification-контроли (пустой FTS/thread) действительно валят положительный сценарий; это не tautology и не FakeDB-подмена exact/lexical/reply.

`URC2-RFL-01` (canonical memory leg с адресом/reply-parent не был подключён в 2a) закрывается: live caller `_compose_user_content -> _mca_rc.retrieve` (`services/direct_chat_service.py:12790-12798`) передаёт `build_memory_request(addressee_uid=target_user_id, reply_parent_uid=..., reply_parent_text=...)` (`services/mca_retrieval_context.py:1815-1853`), а real-FTS/graph/thread-тесты доказывают старую ветку на живом пути. Строка `UR-09.1` может быть привязана как VERIFIED; это решение Reviewer, но не закрытие всего UR-C.

## 3. UR-13.6 - причинный фикс, не совпадение

- `_subject_entity_id_of_row` (`:3222-3239`) читает `target_user` -> `subject_ref_id`; live-строки хранят в `target_user` имя, устойчивый uid - в `subject_ref_id`; `_fact_candidate`/`_fact_meta_candidate` используют helper (`:3275`, `:3482`).
- Author-fallback не изменён: `author_id = speaker if speaker is not None else target_uid`, где `target_uid` - только числовой `target_user` (`:3278-3293`). Участниковый фильтр/FTS-ранг/dedup не переписаны.
- Real graph facts: `test_ur_13_6_real_graph_facts_identity_beats_fts_rank` (`:351`) - чужой факт лексически сильнее (3 вхождения), но адресат `tg:100` первый, `subject_entity_id=10`; payload: фраза адресата раньше чужой.
- Negative control `test_ur_13_6_without_identity_prior_foreign_wins` (`:396`) отключает `apply_identity_prior` - чужой `fact:3` первый.
- Независимый причинный probe (не тест Builder): при подмене helper на старое поведение (`lambda row: None`) реальные graph-кандидаты получают `subject_entity_id=None`, и в payload фраза адресата идёт после чужой; с фиксом - до. Это доказывает, что +150/-80 обусловлены именно фиксом, а не порядком seed/FTS.
- Vector-путь: live `retrieve_fact_candidates` возвращает `with_meta`-строки с `subject_ref_id` (`services/summary_memory.py:6459` FTS и `:6790` KNN), т.е. helper применим и к реальному vector-каналу, а не только к FakeMemory.

## 4. Пять строк - по acceptance, а не по evidence-прозе

| Строка | Acceptance (карта) | Фактические assertions | Вывод |
|---|---|---|---|
| `UR-09.1` | окно - быстрый кандидатный хвост, не информационный потолок; старая ветка через retrieval по source refs/адресу | real FTS message beyond window + `source_id=msg:100`; real graph FTS; real thread chain; bounded reads; negative controls | VERIFIED_RECOMMENDED; `URC2-RFL-01` CLOSED |
| `UR-09.6` | сначала exact/lexical/reply, затем vector/episodes; dedup по source ID и смыслу | live tiers 2/3/4; при давлении сначала `memory_tier_4`, затем `memory_tier_3`, tier 2 (real FTS) остаётся; duplicate `msg:100` один раз, `duplicate_source` в provenance; порядок снятия 4->3 проверен двумя бюджетами | VERIFIED_RECOMMENDED; смысл = entity identity, разные факты одного сообщения не склеиваются (существующий контракт `_dedup`) |
| `UR-11.6` | P0 (обращение, адресат, reply-parent, инструменты, проверенные факты, правки) защищён; старые конспекты/якоря не P0 | tight budget: correction + current выживают, vector/episode сняты с `memory_tier_4/3`; physical overflow: `physical_overflow=True`, вошедшие + `overflow_parts` = полное непересекающееся покрытие, части совпадают с `split_overflow_fragments`; существующий reply-parent overflow materializer test; fixed P0 - existing live-wiring tests | VERIFIED_RECOMMENDED; tools не входят в аллоцируемый ContextSelection (передаются отдельно), protected/lore/verified facts - fixed P0; отдельного live-теста на tools не требуется, новых квот нет |
| `UR-13.6` | dedup/ranking учитывают правильную идентичность; реплики другого человека не подставляются вместо адресата | real graph facts identity beat lexical rank; negative control prior off; independent pre-fix probe; author fallback unchanged; vector `with_meta` carries `subject_ref_id` | VERIFIED_RECOMMENDED |
| `UR-BAN-04` | старые summary, ответы бота и графовые связи не равны фактам; слова бота доступны как факты коммуникации | live payload: participant/episode primary, bot supporting, fact/summary background, summary/бот не primary; bot text присутствует; summary в `<Global_Context>`, факт в `<RAG_Memory>` | VERIFIED_RECOMMENDED по acceptance карты; external leg - только контракт `authority_for_kind`, live-производителя нет, не выдавать за live-proof (RFL) |

Независимый order-probe (полный бюджет, live selection): `full.memory` = [`tier2 msg:100` (real FTS), `tier3 fact:5` (allowed vector stub), `tier4 msg:990` (episode stub)]; литеральный порядок "сначала exact/lexical/reply, затем vector/episodes" подтверждён, а не только порядок drop.

`UR-BAN-04` external leg: не может быть проверен end-to-end в этом кандидате; остаётся контрактным assertion. Если PM в binding считает external частью acceptance этого кластера (в плане `757cf3613` он назван в сценарии), строку следует привязать с явной оговоркой или оставить PARTIAL по external-ноге; taxonomy/producer - `UR-13.4`/`UR-13`. Весь UR-C не закрывается (37 PENDING).

## 5. Тесты, выполненные Reviewer (HEAD `3a5c6c219`)

| Проверка | Команда/объём | Результат |
|---|---|---|
| Новые UR-C-3 | `tests/test_ur_c_3_real_fts.py tests/test_ur_c_3_live_proof.py` | 15 passed in 9.70s |
| Identity/retrieval регресс | `test_memory_unified_retrieval{,_06}`, `test_mca22_core_round1027`, `test_mca22_truthset_round1027`, `test_memory_communities_retrieval` | 165 passed in 22.66s (warning: closed 39 leaked aiosqlite; pytest summary passed; wrapper exit 1 из-за stderr PowerShell) |
| Direct chat | `tests/test_direct_chat.py` | 161 passed in 20.85s |
| Live 2b + selection + history | `test_ur_c_2_live_wiring`, `test_ur_context_selection`, `test_ur_bot_output_history` | 69 passed in 12.54s (live 10 + context selection + 21) |
| 89-линия | `test_asap7_direct_l1`, `test_ur_b_live_wiring`, `test_ur_d_writer`, `test_ur_e_speech` | 89 passed in 13.20s |
| Inspector + history | `test_ur_f_inspector_step1`, `test_history_isolation` | 80 passed in 11.91s (59 + 21) |
| Affected context | `test_ur_turn_engine`, `test_er08_limits_context`, `test_p0b_current_question_priority`, `test_asap2_boundary_marker`, `test_direct_l1_l1d_contract`, `test_evol_evidence_window`, `test_ur_context_selection`, `test_ur_bot_output_history` | 327 passed in 21.26s |
| py_compile / diff | 4 файла; `git diff --check d17bf2e51..3a5c6c219` | exit 0 / exit 0 |
| Pre-existing at HEAD | `test_asap5_graphrag_recovery.py::test_warning_coalesced_not_repeated` + `test_mca09_intents_block_e_round1040.py` | 6 failed, 11 passed (5 mca09 + 1 asap5) |
| Pre-existing at base `d17bf2e51` | те же два файла в отдельном detach-worktree | те же 6 failed, 11 passed; тесты/`summary_memory.py` blob-идентичны base, причина - `no active connection` в `mca_random_source` и coalescing логов, вне изменённого файла |

Новые assertions не ослаблены: `test_memory_unified_retrieval.py` меняет только вход `plain` (теперь `subject_entity_ids=(UID,)`, как у `hinted`), чтобы сравнение измеряло overview-изоляцию, а не разницу identity; `plain == hinted` по id/entity_id остаётся, masks/overview-assertions не удалены. Все наборы зелёные.

## 6. Что осталось / RFL

- Prior UR-C-3 findings: none (r1). `URC2-RFL-01` - CLOSED этим ревью (live memory leg + real-FTS/graph/thread).
- `URC3-NB-01` - OPEN, nonblocking: `overflow_parts` не в `PreparedTurnPayload`; части есть в `SelectionProvenance`/allocator result, payload показывает только `budget.physical_overflow`. Для UR-11.6 не gap; для durable trace/inspector - отдельное наблюдение.
- `URC3-R1-RFL-01` - OPEN, nonblocking: external evidence leg contract-only, live-производителя нет.
- Без изменений: `URC2B-R2-NB-02`, `URC2B-R2-NB-03`, `URC2B-R2-NB-01`, `URC2B-R3-NB-01`, UR-11 capacity policy (Architect), 37 PENDING UR-C, зависимость UR-A.
- Nonblocking findings `URC3-R1-NB-01` (precedence helper) и `URC3-R1-NB-02` (активация subject gate) - backlog/документирование, не блокеры.

## 7. Ограничения доказательства

- Нет production DB/SSH/LLM: только temp SQLite и локальный код; effective production env (флаги `MCA_RETRIEVAL_CONTEXT_ENABLED`, `MCA_CANONICAL_ATTRIBUTION_ENABLED` по умолчанию ON в коде) не проверялся - это задача release-гейта, не этого ревью.
- Vector-канал в тестах - `FakeMemory` (разрешённая vector-заглушка); live `with_meta`-контракт проверен по коду (`subject_ref_id` присутствует), но не по реальному индексу.
- Episodes в pressure-test - stub (`_stub_episodes`), как допускает план; real-FTS/graph/thread - реальные.
- Временные probe-скрипты и base-worktree удалены; артефакт - единственная запись.
