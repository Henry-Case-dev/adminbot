# TIME-03 r4 - independent review of lexical/graph fact anchors

Роль: **Reviewer** (subagent). Модель: **DeepSeek V4.1 Flash 1017** (`opencode-go/deepseek-v4.1-flash`). Сессия: `ses_e0bbc36d5ffevLxjwde8cWoDYt`.
Дата: **2026-11-20**, часовой пояс **+12:00** (UTC+12).
Режим: read-only по продукту/тестам/картам; единственный записанный артефакт - этот файл.
Без SSH, production, деплоя, коммита, release. VERIFIED ни одной строке не присваивался; 2.58.220 не выпускался.

```json
{
  "review": "TIME-03 r4 lexical/graph fact-to-message anchor implementation",
  "verdict": "NEEDS_FIXES",
  "acceptance": "NOT_ACCEPTED",
  "blocking": ["R4-F0-current-base-crowds-old-anchors"],
  "candidate": "c1b6dd8eaff22283dd0d05dfde844ae50d135e6f",
  "main_fix": "6c4ae7075",
  "followup": "c1b6dd8ea",
  "base": "357b3f4eb03412527f526078faa4babeac25cea5",
  "baseline": "0fce97a14338521a24d94f560e896ebcb19f9492",
  "harness": "cef4ebce3c3d443eac14bc5b08a43438a051945d",
  "schema": "vmq-time03-scenarios/2",
  "version": "2.58.219",
  "ddl": 0,
  "new_flags": 0,
  "targeted": {"collected": 17, "passed": 17, "failed": 0},
  "affected": {"files": 15, "collected": 358, "passed": 358, "failed": 0},
  "broad": {"collected": 1764, "passed": 1763, "failed": 1,
             "failure": "tests/test_speech_p0_a2_memory.py::TestSelfEchoNotFactual::test_style_anchors_not_broken",
             "base_reproduced": true},
  "builder_six_deselected": {"candidate_failed": 6, "base_failed": 6,
                              "same_nodeids_and_causes": true},
  "counterexample": {
    "query": "что ты знаешь про Артёма и переезд за всё время?",
    "base_rows": 10, "old_anchors": 3, "cap": 8,
    "base_357b3f4e": "span_years [2022, 2023], old_in_block true",
    "candidate_c1b6dd8e": "anchor_candidates=13, span_years [2026, 2026], old_in_block false"
  },
  "mutations": {
    "disable_fact_row_conversion": "killed by test_imported_source_row_becomes_msg_anchor",
    "disable_evidence_rank": "killed by test_period_append_prefers_evidence_not_order"
  },
  "turn_key_probe": "same query with matching key -> 1 anchor/1 span; same row with foreign key -> 0 anchors/0 spans",
  "residuals": [
    "S1 cannot pass: frozen episode_max_count()=2 vs expected complete years 2022/2023/2024; r4 proves 3 reachable anchors but renders 2",
    "S4 cannot pass: required 2026 facts are outside the base top-10 and r4 adds no second current retrieval; base-row anchoring may improve the 2026 episode only",
    "R4-F0: current base rows can crowd out old lexical message anchors at cap 8; base 357b3f4e preserved 2022/2023, candidate rendered 2026/2026",
    "vector semantic leg still unproven under the stubs; r4 correctly demotes it but cannot credit it",
    "test_foreign_turn_base_rows_are_not_used does not discriminate the (chat, query) key: its query shares 0 stems, so the relevance threshold also yields 0"
  ],
  "next_action": "Builder fixes R4-F0: gate the current base-row anchor leg to current-state intent or rank old lexical message anchors above base evidence; add a regression test with 10 current base rows plus 3 old message anchors; rerun targeted/affected tests and the probe; no real S1-S7 rerun or release until the regression is fixed."
}
```

## 1. Проверенный кандидат и происхождение

| Объект | Значение |
|---|---|
| Кандидат | `c1b6dd8eaff22283dd0d05dfde844ae50d135e6f` (`vmq/time03-r4`) |
| Основной fix | `6c4ae7075` - lexical/graph fact-to-message anchors, evidence rank, base rows |
| Последний follow-up | `c1b6dd8ea` - guard base anchors by `(chat, query)` |
| База | `357b3f4eb03412527f526078faa4babeac25cea5` |
| Baseline | `0fce97a14338521a24d94f560e896ebcb19f9492` (2.58.219) |
| Harness | `cef4ebce3c3d443eac14bc5b08a43438a051945d`, schema 2 |
| Diff | 3 files, +577/-29: `services/direct_chat_service.py`, `tests/test_vmq_mem_retrieval_fixes.py`, `tests/test_vmq_mem_slice_d.py` |
| `APP_VERSION` | `2.58.219`, без изменения |
| DDL/флаги/store/embedding/LLM | новых нет; diff не содержит `CREATE/ALTER/DROP TABLE`, новых `flags.*`, upsert/embed и LLM-вызовов |
| `git diff --check` | чисто |

Reviewer-worktree: detached `c1b6dd8ea`; base-probe: detached `357b3f4e`; рабочее дерево проекта не изменялось. Продукт и тесты не редактировались.

## 2. Что именно проверено в коде

- `_episode_anchor_of_fact_row` (`services/direct_chat_service.py:962`) конвертирует `fact:<id>` только через существующую provenance строки: `item_id` в форме `tg:`/`msg:` либо `tg_message_id`; при отсутствии обоих возвращает `(None, None)` и не изобретает связь.
- `_fact_row_map` и `_cand_fact_key` (`:11176`, `:11191`) связывают `graph_fact`-кандидата с уже полученной `fact_rows`; main exact/lexical результат больше не отбрасывается по `entity_type != "message"`.
- `_add_anchor` (`:11236`) применяет:
  - существующий порог `>=2` общих основ к graph-fact и base-row тексту;
  - evidence-порядок: shared stems -> `weight * importance` -> channel priority;
  - дедупликацию по `(hit_tg, hit_row)`, поэтому vector-нога не учитывает тот же anchor второй раз;
  - cap `_RAG_EPISODE_ANCHOR_CAP = 8`;
  - никакого года, возраста, квоты или доли старых фактов в ключе сортировки.
- Base/current rows (`:11310`) берутся из `_rag_last_rows` только при совпадении `(chat_id, query.strip())`; при несовпадении - пусто. Иностранный ход не становится текущим anchor.
- `_rag_unified_rows` сбрасывает `_rag_last_rows`/key на входе и заполняет их текущими base/period rows (`:14966`, `:15005`, `:15215`); `_build_rag_block` также сбрасывает и заполняет их для своего хода (`:15605`, `:15646`).
- `_rag_evidence_rank` (`:15278`) сортирует только по `stems_shared`, `weight * importance` и исходному порядку; календарного входа нет.
- Period append (`:15143`) применяет тот же evidence-rank до отбора `budget`; `_rag_append_period_rows` сохраняет порядок `accepted`.
- `_rag_rows_from_result` (`:15513`) сохраняет `weight`, `importance`, `stems_shared` в row, чтобы rank не зависел от повторного чтения.
- `_build_old_episodes` по-прежнему делает один main `retrieve` + существующую bounded vector-ногу; новых retrieval-вызовов, embeddings, LLM или записи в БД нет. Main request остаётся `channels=("exact","lexical")`, `no_age_bias=True`, без `time_from/time_to`.
- Все downstream-кандидаты после `_add_anchor` имеют `tg:`/`msg:` ref; удалён старый `not_message`-фильтр, который и был источником потери lexical graph facts.

## 3. Тесты и независимые проверки

### 3.1 Targeted 17

Команда (worktree кандидата):

```text
py -m pytest -q -p no:cacheprovider tests/test_vmq_mem_retrieval_fixes.py tests/test_vmq_mem_slice_d.py \
  -k "R4 or FactRowAnchor or (EpisodeVectorMessageLeg and (lexical or main_anchor or vector_leg_secondary)) \
      or vector_anchor_requires_relevance_threshold or ablation_channel_restriction"
```

Результат: **17 passed, 45 deselected**. В набор входят все новые r4-узлы (fact-row forms/import/load-bearing/threshold, multi-anchor, lexical-current, main-vs-vector, vector-secondary, evidence-rank/no-year/period-append, base-row current, foreign-turn, second-2022) и два существующих vector-threshold/ablation теста.

### 3.2 Затронутые файлы

```text
py -m pytest -q -p no:cacheprovider <15 memory/episode/retrieval files>
```

Результат: **358 passed, 0 failed**. Включает synthetic S1-S7, unified retrieval, profile/period, episode contracts, time09.

Точный набор 15 файлов: `tests/test_mem_time_natural_scenarios.py`, `tests/test_memory_unified_retrieval.py`, `tests/test_memory_unified_retrieval_06.py`, `tests/test_evidence_grounds_persistence.py`, `tests/test_mem_time_policy.py`, `tests/test_mem_time_profile.py`, `tests/test_vmq_mem_period_intent.py`, `tests/test_memory_period_vector_leg.py`, `tests/test_vmq_mem_slice_b.py`, `tests/test_vmq_mem_slice_c.py`, `tests/test_mem_time_l1_scope.py`, `tests/test_mem_time_asof.py`, `tests/test_vmq_time09_turn_coverage.py`, `tests/test_vmq_mem_retrieval_fixes.py`, `tests/test_vmq_mem_slice_d.py`.

### 3.3 Широкий прогон

```text
py -m pytest -q -p no:cacheprovider <все test_*mem*, test_*episode*, test_*retrieval*>
```

Результат кандидата: **1763 passed, 1 failed** - только `tests/test_speech_p0_a2_memory.py::TestSelfEchoNotFactual::test_style_anchors_not_broken`.
На базе `357b3f4e` тот же тест падает так же (`1 failed`), поэтому это **pre-existing**, не регрессия кандидата.

### 3.4 Шесть deselected из builder-прогона

В builder-worktree найден `lastfailed` ровно с шестью nodeids; они воспроизведены на кандидате и на базе:

- `tests/test_direct_fallback_recompose_asap32.py::TestGenerateChatRecompose::test_chat_recomposed_under_fallback_budget_tools_kept`
- `...::test_chat_no_adapter_primary_sized_payload_fallback`
- `...::test_chat_adapter_failure_loud_oversized_diagnostic`
- `tests/test_direct_fallback_recompose_asap32.py::TestGenerateStrengthenedDiagnostics::test_generate_adapter_error_loud_and_payload_intact`
- `...::test_generate_adapter_invalid_shape_loud`
- `tests/test_direct_l1_corrective_r1.py::test_build_l1_context_bot_replies_caps_and_limit`

Кандидат: **6 failed**; база: **6 failed**; причины совпадают (`LLMError: primary down/down`, `TypeError: ... unexpected keyword argument 'sent'`, `assert False`). Это подтверждает pre-existing статус; дефект не относится к r4.

### 3.5 Мутации (независимый counterexample)

- **M-A: отключить конверсию fact row.** Временный pytest-плагин подменил `_episode_anchor_of_fact_row` на `(None, None)`; `test_imported_source_row_becomes_msg_anchor` упал (block пуст, anchor не найден), то есть тест действительно нагружает новый шов.
- **M-B: отключить evidence-rank.** Плагин заменил `_rag_evidence_rank` на сохранение исходного порядка; `test_period_append_prefers_evidence_not_order` упал с `{1, 2} != {2, 3}`, то есть ranking - load-bearing.

### 3.6 Turn-identity probe

Отдельный read-only probe с тем же вопросом `"что сейчас с работой и зарплатой?"`, фактом `"работа и зарплата в 2026"` (2 общих основы) и одним base-row:

```text
matching key (CHAT, query)  -> block True,  anchor_candidates=1, count=1, spans=1
foreign key  (CHAT, other)  -> block False, anchor_candidates=0, count=0, spans=0
```

Продуктовый guard работает. Но существующий тест `test_foreign_turn_base_rows_are_not_used` не доказывает именно его: запрос `"квазар"` даёт `stems={'квазар'}`, а факт `"работа и зарплата в 2026"` - `shared=0`; порог `>=2` сам отбрасывает строку. Тест прошёл бы и без проверки key. Это **тестовый дефект дискриминации**, не продуктовый: перед release нужен кейс с тем же вопросом и отличающимся только key.

### 3.7 Independent crowding counterexample (blocking)

Тот же probe, но query содержит topic `переезд`, 10 base rows 2026 (`weight=0.9`, `importance=9`) и 3 старых message anchor 2022/2023/2024:

| Вариант | anchor_candidates | count | span years | old 2022/23/24 in block |
|---|---|---|---|---|
| base `357b3f4e` | n/a (stats отсутствует) | 2 | 2022, 2023 | true |
| candidate `c1b6dd8e` | 13 | 2 | 2026, 2026 | false |

Причина: `_add_anchor` сортирует по `(-shared, -evidence, priority)`. Base rows имеют evidence `weight * importance`, main message anchors - 0. При равном `shared` base rows выигрывают, 10 base rows заполняют cap 8, и старые lexical anchors исчезают. Это **кандидатная регрессия**, не покрытая тестами; она может ухудшить S2/S3 и любые topic-bearing multi-year запросы на реальном архиве.

## 4. S1/S4 residual против owner-требований

### S1 - multi-year person

- Без base rows r4 действительно делает три multi-year anchor достижимыми; тест `test_multi_year_anchors_are_all_resolvable` фиксирует `anchor_candidates=3`, `anchor_ranked=3`, но `count=2`. Однако при 10 current base rows с общим topic старые anchors вытесняются (R4-F0), поэтому одной cap-проблемы недостаточно для объяснения S1.
- `_composer.episode_max_count()` = **2** (проверено отдельно). `_build_old_episodes` останавливается на `count >= max_count`. Harness S1 ожидает complete years `[2022, 2023, 2024]`; `episode_completeness` требует `expected <= complete_years`.
- Следствие: даже при идеальном r4 S1 не может пройти - максимум 2 года из 3. Это **acceptance-блокер**, а не регрессия r4; нужен явный выбор Architect/PM: менять cap (архитектурное решение) или согласовать метрику S1 с frozen cap. До этого S1 нельзя называть success.

### S4 - current state

- В r3 base top-10 состоял из 10 текущих 2026-фактов, но required anchors `fact:15172`, `fact:18330`, `fact:20419` в него не входили.
- r4 конвертирует **уже полученные** base rows в message anchors; второго current-retrieval и расширения top-10 нет. Поэтому required fact recall S4 остаётся 0; 2026-эпизод может улучшиться, но S4-вердикт всё равно fail.
- В harness `current_recall` нигде не устанавливается; `_verdict` для S4 фактически требует `required_fact_recall == 1.0`. Это дополнительно фиксирует structural miss, а не смягчает его.
- Следствие: S4 - **product gap следующего инкремента** (bounded current-fact leg), не закрывается r4. S2/S3/S5/S6 и S4-эпизод - именно то, что может дать targeted rerun.

### Vector

r3: `vec_ok=false`, `sqlite_vec_off_reason="embed"`, `stub_embed_calls=0`. r4 правильно делает vector вторичным и не засчитывает его как primary, но семантическая vector-нога под stubs не доказана. Никакой vector-credit в acceptance не добавляется.

## 5. Findings

| ID | Класс | Severity | Finding | Reproduction / expected / actual | Disposition |
|---|---|---|---|---|---|
| R4-F0 | IN_SCOPE (candidate regression) | High | Current base rows crowd out old lexical message anchors at the 8-slot cap | 10 base rows (2026, weight=0.9, importance=9) + 3 old message anchors (2022/23/24), query shares `Артём`/`переезд`; candidate `anchor_candidates=13, span_years [2026,2026], old_in_block=false`; base `span_years [2022,2023], old_in_block=true` | Blocking: fix base-leg gating/ranking and add regression test before any real rerun |
| R4-F1 | IN_SCOPE (test quality) | Medium | `test_foreign_turn_base_rows_are_not_used` не дискриминирует `(chat, query)` guard | `period_subject_shared({'квазар'}, 'работа и зарплата в 2026') = 0`; expected: same-query/different-key case; actual: unrelated query, threshold alone yields 0 | Добавить discriminating test before release; product guard подтверждён probe; не блокирует targeted rerun |
| R4-F2 | IN_SCOPE (acceptance) | High | S1 structural: frozen cap 2 vs expected 3 complete years | `episode_max_count=2`; test asserts `anchor_candidates=3, count=2`; r3 expected `[2022,2023,2024]` | Architect/PM decision (cap vs metric) before acceptance; r4 code не менять вслепую |
| R4-F3 | IN_SCOPE (acceptance) | High | S4 required current facts outside base top-10; second current leg отсутствует | r3 `required_fact_recall=0` for `fact:15172/18330/20419`; base 10 не содержит их; r4 не расширяет top-10 | Следующий product increment: bounded current-fact leg; targeted rerun may measure episode only |
| R4-F5 | BACKLOG_ONLY | Info | vector semantic leg unproven under stubs | r3 `vec_ok=false`, `stub_embed_calls=0` | Не засчитывать vector; lexical/graph path доказывать отдельно |
| R4-F6 | BACKLOG_ONLY | Info | 6 broad failures pre-existing on `357b3f4e` | same nodeids/causes on base and candidate | Не чинить в r4; отдельный backlog |

Критических out-of-scope (security/data loss/major production harm) не найдено. Новых DDL/флагов/LLM/embedding/store нет; cross-chat утечки не обнаружено.

## 6. Acceptance и ограничения доказательства

- **Вердикт:** `NEEDS_FIXES`; R4-F0 - кандидатная регрессия, блокирующая даже targeted real rerun. Это **не acceptance VMQ-TIME-03** и не разрешение на release.
- R4-F0 нужно исправить до любого real rerun: иначе текущие base rows могут ухудшить S2/S3 (и topic-bearing multi-year запросы) по сравнению с базой. S1 и S4 также остаются structural acceptance gaps (cap 2 / current facts outside top-10). Никакой результат нельзя маркировать success.
- Нет production snapshot, нет реального архива в этом ревью; S1/S4 residual доказаны кодом, тестом cap и r3-артефактом, а не новым прогоном.
- Vector-нога под stubs не доказана; source proof/no-fabrication проверялись только на unit/synthetic уровне.
- `APP_VERSION` 2.58.219; schema 48; DDL 0; 2.58.220 не выпускался; VERIFIED не присваивался.

## 7. Единственное следующее действие

**Builder: исправить R4-F0 до любого real rerun.** Не давать current base rows вытеснять старые lexical message anchors: например, включать base-leg только для current-state intent (S4) либо ставить main message anchors выше base evidence, с отдельным лимитом. Добавить regression test: 10 base rows 2026 + 3 message anchors 2022/23/24 + общий topic; ожидать сохранение старых anchors. После фикса повторить 17 targeted, 358 affected, crowding probe; только затем решать вопрос о targeted real S1-S7. S4 current-fact leg и S1 cap остаются отдельными acceptance gaps; release/VERIFIED/2.58.220 запрещены.
