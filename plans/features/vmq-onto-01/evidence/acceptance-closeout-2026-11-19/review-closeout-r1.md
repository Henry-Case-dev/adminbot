# VMQ-ONTO-01 - acceptance close-out review r1 (MEM-05/06/08, TIME-05)

Reviewer: DeepSeek V4.1 Flash 1017 (`opencode-go/deepseek-v4.1-flash`), session `ses_e0db86278ffeik6fzJLPKsFJKA`.
Дата: 2026-11-19 17:36:50 +12:00 (UTC+12). Режим: read-only; продуктовый код, тесты, карты,
`progress_scope` этим ревью не менялся; в рабочем дереве есть сторонняя незакоммиченная правка
`plans/workflow_state.md` (не Reviewer); SSH, деплой и коммиты не выполнялись. Этот файл -
единственная запись Reviewer; статусы строк не поднимаются.

REVIEW_VERDICT: MEM-05=APPROVED_AS_ACCEPTANCE_EVIDENCE; MEM-08=APPROVED_AS_ACCEPTANCE_EVIDENCE; MEM-06=PENDING; TIME-05=PENDING

## 1. Кандидат и границы проверки

| Что | Значение |
|---|---|
| Close-out docs commit | `cd6cd28eb4ee7838a244dde458b7768a6b0b8fd2` |
| Binding commit / canonical HEAD | `6aa3a5e22cdfb44e113788db2ce0c72272dbd217` (branch `master`) |
| Product anchor (карта, A2) | `f68e7631dede326995b985bf8c3849d62def1bcb` (2.58.217) |
| Production deployed | `e6239230656dd807ba1ba63a9913a86c09ccefef` (2.58.218, content `50b1dd6b`, schema 48, DDL 0) |
| Проверяемые документы | `creative-not-proof-guard.md` (MEM-05), `reuse-inventory.md` (MEM-08), плюс optional assessment `architect-e2e-path.md` (MEM-06) и `year-bias-root-cause.md` (TIME-05) |
| Метод сверки кода | только `git show e6239230:<path>`, `git grep ... e6239230`, чтение A2-артефактов; working tree не использован как источник истины |

Проверка `git diff --stat f68e7631d e6239230 -- services/ handlers/ config/ web/`:
**2 файла** - `config/settings.py` (2 строки, версия) и `services/mca_random_source.py` (41 строка,
+37/-6, QRNG F-01). Это подтверждает, что `file:line`, привязанные к `f68`, применимы к production
`e6239230` вне этих двух файлов.

## 2. Проверка sha256 документов

| Документ | sha256 в binding | sha256 blob `6aa3a5e22` | Совпадение |
|---|---|---|---|
| `creative-not-proof-guard.md` | `538175645d0fee47cf5e6a14f97427e008aef09c0be214c31ead9187c3f8b779` | `538175645d0fee47cf5e6a14f97427e008aef09c0be214c31ead9187c3f8b779` | **да** |
| `architect-e2e-path.md` | `00129768a22e6cfcfe28a75f212241bb6c303cf6ecb9cd141581c845cc26707f` | `00129768a22e6cfcfe28a75f212241bb6c303cf6ecb9cd141581c845cc26707f` | **да** |
| `reuse-inventory.md` | `56f720a8817c0eb4395cca7092ff7573a3abd0226d56466b6aff2c16ae7f347c` | `56f720a8817c0eb4395cca7092ff7573a3abd0226d56466b6aff2c16ae7f347c` | **да** |
| `year-bias-root-cause.md` | `4f5b88be64507c4b2290dc6544613d9b400d4c3f3d000b38abe24c8ac7b79b0a` | `4f5b88be64507c4b2290dc6544613d9b400d4c3f3d000b38abe24c8ac7b79b0a` | **да** |
| `requirements-map.json` | `ceadebf045615542054fea56ee9c230d7b7fe75d8eac3442dc3cd45c51df0a41` | `ceadebf045615542054fea56ee9c230d7b7fe75d8eac3442dc3cd45c51df0a41` | **да** |

Метод: `git show 6aa3a5e22:<path>` -> Python `hashlib.sha256` (blob, LF). `Get-FileHash` рабочего
дерева даёт те же значения для документов; для карты working-tree hash отличается из-за CRLF, поэтому
авторитетен blob-хеш. Расхождений нет.

## 3. Выполненные проверки (воспроизводимые)

| # | Команда / проверка | Результат |
|---|---|---|
| C1 | `git grep -n "async def retrieve(" e6239230 -- services` | **1**: `mca_retrieval_context.py:2510` |
| C2 | `git grep -n "def retrieve_fact_candidates" e6239230 -- services` | **1**: `summary_memory.py:5846` |
| C3 | `git grep -n "_HISTORY_MARKERS\|_PERIOD_HISTORY_MARKERS" e6239230 -- services/direct_chat_service.py` | **0** (exit 1); repo-wide только `mca_rc:488/535` (определения), использования `625/1304/2572` |
| C4 | `git grep -n "apply_overview_to_bundle" e6239230 -- services` | определение `mca_rc:2486`; вызовы `direct_chat_service.py:6197`, `:12502`; второго bundle нет |
| C5 | `git grep -n "class RetrievalOverview" e6239230 -- services` | `mca_rc:2107`; `:2133` - поле `semantic_hints` |
| C6 | `git grep -n "lore_compiler_material" e6239230 -- .` | **0**; токен есть только в close-out документе (строки 91, 107) |
| C7 | A2 `measure.json` `classes.A1_*` | `A1_auto` 10 строк, `2026:10`, `auto_full_slice`, `replace_allowed=0`; `A1_historical` `2023:1, 2024:1, 2026:8`, pool 16, kept 2, `dropped_budget=11`, `dropped_subject=14`; `A1P_*` те же 10 и 8/1/1 |
| C8 | A2 `old_episode.Old_Episode_plain` | `empty=true`, `hits=0`, `messages=0`, `block_chars=0`; `Old_Episode_2023` - 18 сообщений, 2023:18 |
| C9 | A2 `summary.md` sections 1/3/4.6 | snapshot `ef572781...bc3d`, `quick_check=ok`, schema 48, chat `-1002661910336`; LLM/embed заменены отказом; `vector_leg=compat_not_proven`, `vector_rows=0`; эмбеддинги 31 085/31 676, gen 1, 3072, `gemini-embedding-001`, `smart_archive` gen2/gen1 superseded |
| C10 | AST-проба фактической функции `lore_story_delivery_allowed` из `e6239230:services/direct_l1.py` (временный probe, удалён) | `no_plan=True`, `undefined_plan=True`, `research_plan=False`, `creative_plan=True`, `undefined_response=True`, `research_response=False` - гейт **fail-open** при неопределённой интенции |
| C11 | `git show e6239230:services/direct_l1.py` строки 635-672 | гейт возвращает `False` только для явных analysis/research-сигналов; иначе `True`; kill-switch OFF (`direct_chat_service.py:1888-1889`) возвращает историю безусловно |
| C12 | `git show e6239230:services/direct_chat_service.py` 12266-12274 | refs bundle - только `Conversation_Branch`/`Conversation_Thread` + `RAG_Memory`, `_REF_ID_RE` `tg/msg/fact`, cap 20 (`:891-892`); `<Old_Episode>`/`<Global_Context>`/tool-output в эти refs не входят |
| C13 | `git show e6239230:services/turn_trace.py` 804-857, 725-767 | `_sel_block` пишет `years/rendered/skip_reason/source_ids`; `note_tools` пишет tool/status/out_chars/refs, без годов Летописца |
| C14 | `tests/test_memory_unified_retrieval.py:518-553` (e623) | реальная дискриминация: списки `candidates`/`entity_id` с hints и без совпадают; hints есть, `legacy` не `verified`; это не тавтология |
| C15 | `git show e6239230:services/lore_compiler_service.py` 92/116/137/242; `tool_router.py:6790/6811-6816/6834-6835`; `tool_schemas.py:469-488` | путь `compile_lore_story -> _compile_lore_story -> LoreCompilerService.compile` читает `lore_graph_slice` + `lore_dense_dialogs` вне `retrieve()`; синтез - `llm.generate` (`lore_writer`) |
| C16 | `database.py:9725-9756`; `:9865-9931` | `lore_graph_slice` - скан первых 2000 узлов; `lore_dense_dialogs` - окна по плотности + страйд-сэмпл |
| C17 | `git log --diff-filter=A -- services/lore_compiler_service.py` | первый коммит `995cf83a5` (2026-09-17), т.е. Летописец существовал до VMQ; R1 "не новый pipeline" обоснован |

## 4. MEM-05 - `creative-not-proof-guard.md`

**Вердикт: APPROVED AS ACCEPTANCE EVIDENCE.** Протокол действительно устанавливает, что связный/
творческий ответ не является доказательством retrieval: текст не несёт провенанса; творческий путь
идёт через отдельный материал-билдер; правдоподобие не различает 0 и 10 старых строк; bundle refs
не включают `<Old_Episode>`; A2 даёт машинный baseline `auto 2026x10` против `historical 2026x8+2024x1+2023x1`.
E1-E4 и R1-R5 - реальные проверяемые правила, не тавтологии. "Код не требуется" - честно: это
процедурное правило приёмки/ревью, а не продуктовое поведение; отсутствие кодового сравнения текста
с refs прямо названо в разделе 4.1.

| Проверяемое утверждение | Вердикт | Evidence |
|---|---|---|
| Текст не содержит происхождения; bundle refs ограничены | ПОДТВЕРЖДЕНО | C12; `_build_evidence_bundle` `12239`, refs `12266-12274`, cap `892` |
| Творческий путь: `compile_lore_story -> _compile_lore_story -> LoreCompilerService.compile` вне `retrieve()` | ПОДТВЕРЖДЕНО | C15, C16; `lore_story_override` `1874`; подмена `7130-7132` |
| Гейт дословной выдачи "только при story-интенции" | **НЕ ПОЛНОСТЬЮ** (F1) | C10/C11: fail-open при неопределённой интенции и kill-switch OFF |
| A2 baseline: auto 2026x10; historical 2026x8+2024x1+2023x1; pool 16/kept 2/dropped_budget 11 | ПОДТВЕРЖДЕНО | C7; `measure.json` |
| `<Old_Episode>` plain пуст (`hits=0`) | ПОДТВЕРЖДЕНО | C8 |
| E1-E4 - реальные критерии (след, id+время, воспроизводимость, честная пустота) | ПОДТВЕРЖДЕНО | E1-E4 раздела 5; A2 sections 1-3; `_period_trace` 2765-2811, `_block_years` 2742-2762 |
| R1-R5 - реальные контрпримеры, не тавтологии | ПОДТВЕРЖДЕНО | раздел 6; R1 отклоняет текст без разбора; R2-R5 проверяют трассу/годы/Летописца/пустой блок |
| "Код не требуется" | ЧЕСТНО | `expected_evidence.type=test`, `needs_code=false` (карта); протокол процедурный; продуктовая защита не заявлена |

### Findings MEM-05

| ID | Severity | Воспроизведение | Expected | Actual / disposition |
|---|---|---|---|---|
| F1 | MEDIUM | C10/C11: `lore_story_delivery_allowed(P())` = True; `direct_l1.py:647-649,661,669-670`; `direct_chat_service.py:1888-1889` | "Подмена при story-интенции; для analysis/research - материал; для неопределённой интенции/legacy - fail-open; kill-switch OFF - legacy" | Док. строка 63 говорит "**только** при story-интенции". Не блокирует правило R1/R4 (текст всё равно не засчитывается), но формулировка должна быть уточнена |
| F2 | MEDIUM | `git grep lore_compiler_material e6239230` = 0; токен только в док. 91/107 | Определить `lore_compiler_material` как ключ артефакта ревью **или** заменить на существующие `ctx.lore_compiled`/`ctx.lore_story`/`tool_results` `compile_lore_story` | В E1 "Проверяемое поле/файл" и R4 указан несуществующий ярлык. Принимаю его как **annotation label** артефакта ревью (не продуктовое поле); документ должен это сказать |
| F3 | LOW | `class RetrievalOverview` = `mca_rc:2107`; `:2133` = `semantic_hints` | Ссылка `:2107` или `:2133 semantic_hints` | Док. раздел 3 называет `:2133 RetrievalOverview` |
| F4 | LOW | `direct_chat_service.py:15504-15514` пишет `source_ids`/`grounds`; `turn_trace.py:828-834` - `source_ids` | "Годовые следы - `_period_trace`/`_block_years`" | Док. раздел 2 п.1 называет их "единственными машинными следами"; это противоречит разделу 3 и коду |
| F5 | LOW | E1-E4 раздела 5: нет отдельного критерия для "связей с метриками"; A2 relations отражены только в E4 | Добавить явное отображение relation-матрицы (A2 `a2-relations.json`: links=0, candidates=10, relations=0) | Acceptance строки перечисляет "связи с метриками"; протокол покрывает их лишь примером E4 |
| F6 | INFO | `evidence/vmq-mem/creative-not-proof-guard.md` отсутствует; close-out файл существует | "Новый close-out файл; канонический путь пуст" | Док. строка 7 называет себя "копией того же содержания" несуществующего оригинала; карта closeout это признаёт. Не фабрикация: sha256 привязан к close-out |

## 5. MEM-08 - `reuse-inventory.md`

**Вердикт: APPROVED AS ACCEPTANCE EVIDENCE.** Инвентаризация подтверждает один retrieval-контракт,
один отбор фактов, отсутствие словарных триггеров у потребителя, один in-memory bundle, один
`turn_trace`, существующие схемы/эмбеддинги и отсутствие второго store/pipeline. R1 (Летописец -
существующий второй читатель того же архива, а не новый pipeline) и R4 (sibling-чтения профиля -
существующая пара, а не новый store) обоснованы. Все ключевые `file:line` существуют и говорят то,
что заявлено, кроме перечисленных ниже citation-дефектов; они не меняют вывод строки.

| Проверяемое утверждение | Вердикт | Evidence |
|---|---|---|
| Один retrieve, один `retrieve_fact_candidates` | ПОДТВЕРЖДЕНО | C1, C2 |
| Нет словарных триггеров у потребителя | ПОДТВЕРЖДЕНО | C3; маркеры только в `mca_rc` |
| Один bundle, вызовы только на существующем bundle | ПОДТВЕРЖДЕНО | C4 |
| Один trace-store; A2 не показывает новых таблиц трассы | ЧАСТИЧНО (F12) | `turn_trace` один; A2 не содержит полного списка 130 таблиц, поэтому "не показывает" - не schema-diff |
| Существующие схемы/эмбеддинги | ПОДТВЕРЖДЕНО по существу (F7) | C9; имена таблиц есть в коде `database.py`/`embedding_control_plane.py`/`graphrag_rebuild.py`/`mca_process_registry.py`/`summary_memory.py`, но **не** в `vector-inventory.json` |
| R1: Летописец - второй читатель, не новый pipeline | ОБОСНОВАНО | C15-C17; `lore_compiler` существовал с 2026-09-17; читает `lore_graph_slice`/`lore_dense_dialogs` вне `retrieve()` |
| R4: sibling-чтения профиля - существующая пара, не новый store | ОБОСНОВАНО с уточнением (F13) | `get_user_context_facts` `12686-12731`, `get_subject_profile_facts` `12733+`; оба читают `graph_facts`, но годовая квота `limit//5` - у historical-ветки (`12951`) и subject-profile (`12770`), не у operative (`12727-12729`) |
| Одна векторная нога на ход | **НЕТОЧНО** (F10) | базовый `_RAG_FACT_CHANNELS=("vector",)` `14746/14752` + периодный `_RAG_PERIOD_CHANNELS=("lexical","vector")` `14842`; reuse `15539-15545` экономит только пересборку после плана |
| Периодный добор - тот же `retrieve` | ПОДТВЕРЖДЕНО | `_rag_retrieve` `14914-14944`; вызовы `14746/14752` и `14842` |

### Findings MEM-08

| ID | Severity | Воспроизведение | Expected | Actual / disposition |
|---|---|---|---|---|
| F7 | MEDIUM | `vector-inventory.json` keys: `rows`, `generations`, `active_generation`, `admission`, `model_now`, `compat`; имён `graph_facts`, `graph_facts_vec_g1`, `embedding_quota_state`, `mca_embedding_index_generations` там нет | Ссылаться на код/миграции для набора таблиц; A2 - для счётчиков/генераций | Док. раздел 2 строка "Хранилища" приписывает список таблиц A2 `vector-inventory.json`; это неверная атрибуция. Существо (таблицы существуют) подтверждено `git grep` по коду |
| F8 | LOW | C5 | `:2107` / `:2133 semantic_hints` | Док. раздел 1 называет `:2133 RetrievalOverview` |
| F9 | LOW | `factcheck_service.py:43` - только `from services.grounding_validator import (...)`; использования `:2929/:2932`, `:3144/:3147` | Ссылаться на строку использования | Док. раздел 1 даёт `:43` как "в фактчеке" |
| F10 | LOW/MEDIUM | `_RAG_FACT_CHANNELS` `14661`, `_RAG_PERIOD_CHANNELS` `14669`; вызовы `14746/14752`, `14842`; reuse `15539-15545` | "Одна периодная векторная нога на ход; базовая и периодная - разные вызовы; пересборка после плана переиспользует пул" | Док. раздел 2 говорит "Один `embed+KNN` на ход"; это завышение |
| F11 | INFO | `evidence/vmq-mem/reuse-inventory.md` отсутствует; close-out файл существует | Новый close-out файл; канонический путь пуст | Док. строки 4-5 называют себя "close-out копией" несуществующего оригинала; карта это признаёт |
| F12 | LOW | A2 `vector-inventory.json` не перечисляет таблицы; `summary.md` section 1 говорит "130 таблиц" без списка | Schema/migration diff или явная ссылка на `database.py` v48 | Утверждение "новых таблиц трассы A2 не показывает" не доказывает отсутствие; один `turn_trace` подтверждён кодом |
| F13 | LOW | `database.py:12718-12730` (operative: `status='confirmed'` + `LIMIT ?`), `:12951` (`_user_context_facts_historical` `limit//5`), `:12770` (`get_subject_profile_facts` `limit//5`) | "Годовая квота - historical/subject-profile; operative - один LIMIT" | Док. R4 обобщает "оба читают graph_facts с годовой квотой limit//5"; для operative это неверно |

## 6. Optional assessment MEM-06 / TIME-05 (не approval)

### MEM-06 - `architect-e2e-path.md` - **PENDING, не одобряю**

Документ честно говорит, что строка не закрывается: G1 (ONTO-01 hints не рендерятся Writer),
G4 (`<Old_Episode>` не входит в bundle refs), G2 (материал Летописца на 2.58.217 не перемерян),
G3/G5 (ограничения trace/coverage). Проверка выборочно подтверждает заявленные пробелы:
`_bundle_scoped_slice` `1043-1114` не печатает `semantic_hints`; bundle refs `12266-12274` не
включают `<Old_Episode>`; A2 не вызывает `compile_lore_story`. Документ сам требует решения G1/G4
и прогона G2; статус строки - PENDING. Не одобряю.

### TIME-05 - `year-bias-root-cause.md` - **PENDING, не одобряю**

Документ честно фиксирует: B2 vector/cosine **NOT EXECUTED** (A2 `compat_not_proven`,
`vector_rows=0`), B8 decay-эффект **NOT QUANTIFIED -> NOT EXECUTED**, G1-гистограмма `graph_facts`
на снимке 18.11 отсутствует, B1 не переисполнен на 18.11 (снимки 10/11.11), вердикты post-hoc.
Это соответствует карте (`PENDING`, B2/B8/G1 - отсутствующие измерения). Не одобряю; строка
остаётся PENDING.

## 7. Что остаётся недоказанным

- **MEM-05:** отдельный read-only прогон материала Летописца на 2.58.217 не выполнен (LLM-синтез
  в A2 запрещён); живого LLM/Writer/Telegram-прогона нет; годовой след `dig`/Летописца в durable
  trace - TIME-04; A2 векторная нога `compat_not_proven`, `vector_rows=0`; relation-матрица
  (связи с метриками) в протоколе не выделена отдельным критерием.
- **MEM-08:** A2 - одна копия/один чат; векторная нога недоступна (`compat_not_proven`); полного
  schema-diff "новых таблиц нет" нет; живого retrieval/Writer-прогона нет.
- **MEM-06:** G1/G4 (решения по формулировке acceptance), G2 (прогон), G3/G5 (trace/coverage) -
  строка PENDING.
- **TIME-05:** B2, B8, G1, повтор B1 на 18.11, post-hoc-оговорка - строка PENDING.
- **Binding:** канонические пути `expected_evidence` для MEM-05/MEM-08 (`evidence/vmq-mem/...`)
  файлов не содержат; привязаны close-out копии по новым путям. Это отражено в карте и binding;
  sha256 документов совпадают, поэтому привязка проверяема, но исходный путь остаётся пустым.

## 8. Out-of-scope observation (BACKLOG_ONLY, не блокирует deployed generation)

Канонический planning HEAD `6aa3a5e22` - не production-дерево `e6239230`. На HEAD
`services/direct_l1.py` отличается от e623 на 2 569 строк (118 insertions / 2 451 deletions), и
`lore_story_delivery_allowed` в нём **отсутствует** (проверка импорта HEAD дала `AttributeError`).
Все `file:line` этого ревью проверены на `e6239230`; документы действительны для выложенного
поколения 2.58.218, но не могут без перепривязки использоваться для будущего master-релиза.
Классификация: **BACKLOG_ONLY / lineage risk**, не дефект ревьюируемых документов; карта уже
фиксирует, что линия 2.58.217 не является предком master.

## 9. Disposition

| Строка | Вердикт | Что это значит |
|---|---|---|
| `VMQ-MEM-05` | **APPROVED AS ACCEPTANCE EVIDENCE** | Протокол E1-E4/R1-R5 принимается как обязательный; F1-F6 - non-blocking corrections для точности (F1/F2 - до следующего цитирования как exhaustive) |
| `VMQ-MEM-08` | **APPROVED AS ACCEPTANCE EVIDENCE** | R1 и R4 принимаются; инвентаризация/негативные проверки достаточны для acceptance; F7-F13 - non-blocking citation corrections |
| `VMQ-MEM-06` | **PENDING** | Не одобряю; G1/G4/G2 открыты |
| `VMQ-TIME-05` | **PENDING** | Не одобряю; B2/B8/G1/B1/post-hoc открыты |

Статусы в `requirements-map.json` этим файлом не меняются; Orchestrator сохраняет вердикт и
при необходимости применяет corrections отдельным docs-only изменением. Продуктовый код, тесты,
карты и `progress_scope` не редактировались.
