# VMQ-MEM-06 — end-to-end путь `question → retrieve() → coverage → source refs → Writer`

Статус: **read-only архитектурная трасса**, 2026-11-19. Код/тесты/карты не менялись; статусы не
поднимаются; деплой и SSH не выполнялись. Заменяет по существу `evidence/vmq-mem/architect-e2e-path.md`
(тот написан на `32e018b9`/2.58.179 и не содержит Slice A–D, ONTO-01 и period-fill).

Канонический путь строки в карте — `plans/features/vmq-onto-01/evidence/vmq-mem/architect-e2e-path.md`;
этот файл — close-out копия на deployed-поколении.

## 0. База

| Что | Значение |
|---|---|
| Production | `2.58.218` @ `e6239230` (content `50b1dd6b`), schema 48 |
| Якорь строк кода | `f68e7631d` (2.58.217) — feature baseline карты и привязка A2 |
| Идентичность якорей на production | diff `f68e7631d..e6239230` по `services/ handlers/ config/ web/` = только `config/settings.py` (версия) и `services/mca_random_source.py` (QRNG F-01) |
| Измерение | A2 на копии прод-БД 18.11: `evidence/vmq-mem/harness-deployed-2.58.217/` |

## 1. Трасса по стадиям (точные точки)

| # | Стадия | Точка | Что происходит |
|---|---|---|---|
| 1 | Вход | `handlers/direct_chat.py:590 direct_chat_handler` → `direct_chat_service.py:5012 handle` → `:5074 _handle_turn` | Сырой текст пользователя; `query` — он же, без переписывания |
| 2 | Алиасы хода | `direct_chat_service.py:5068` → `services/summary_aliases.py:262 bind_turn_aliases` | Резолв имён на текущий ход (существующий `AliasResolver`) |
| 3 | Блок памяти ДО плана | `_compose_user_content` `:11296` → `_build_rag_block` `:15187` → `_rag_unified_rows` `:14688` → `_rag_retrieve` `:14914` → `mca_retrieval_context.py:2510 retrieve` | Блок собирается **всегда с серверным `auto`**: плана L1 ещё нет (`:15523–15529`) |
| 4 | Форма запроса | `_rag_retrieve` `:14930–14943` | `mode="specific"`, `channels=("vector",)` (`:14661`), `top_k=limit` (10), `preserve_channel_order=True` (`:14936`), `include_self/include_direct_reply=True`, **`time_from/time_to` не задаются** |
| 5 | Валидация запроса | `mca_rc:1313 request_reason_code`, `:1380 effective_chat_ids`, `:1400 request_limit` | Chat scope жёстко `(chat_id,)`; невалидный запрос → `error` с кодом |
| 6 | Режим и каналы | `:1335 resolve_intent_mode`, `:1355 resolve_channels`, `:2576–2578` | Для direct-RAG канал один — `vector`; `speech`-маркеры на этот путь не влияют |
| 7 | Политика охвата | `:2583 normalize_memory_scope`, `:2588–2592 resolve_period_intent` | `memory_scope` приходит из запроса/плана; словарных триггеров года нет |
| 8 | Векторный канал | `services/summary_memory.py:5846 retrieve_fact_candidates` → `:6115 _search_graph_facts` (FTS-фолбэк) / `:6326 _knn_graph_facts` (KNN) → `:1161 _effective_weight` | Отбор: `cosine × w_eff × importance` либо FTS с пересортировкой `w_eff DESC`; `historical/auto` допускают `archived_fact` (`:5861–5866`) |
| 9 | Фильтры и ранг | `mca_rc:1994 _apply_filters`, `:1887 _split_range`, `:3001 _sort_key`, `:1408 typed_rank_score`, `:3065 ordered[:limit]` | При `time_from/to=None` временной фильтр не применяется; `preserve_channel_order=True` отключает `typed_rank_score` (см. `:3006–3021`) → recency-бонус на RAG-пути не работает |
| 10 | Period-fill (Slack A–D) | `_rag_unified_rows` `:14769–14903`; `mca_rc:592 resolve_period_intent`, `:643 period_replace_allowed`, `:763 select_period_rows`; `direct_chat_service.py:14998 _rag_append_period_rows` | Второй вызов того же `retrieve` с `("lexical","vector")`, пул 32, SQL-окно по годам; слоты `limit // 5` (`:14680`, `:14773`); только годы, которых нет в базовом срезе |
| 11 | Эпизоды | `_build_old_episodes` `:11037` → `retrieve` `:11119` (`mode="history"`, `top_k=8`), окно года `:11088–11096`, потребитель `:11147` | Принимаются только `entity_type=="message"`; спаны `get_messages_around`; капы композера `:11130–11132` |
| 12 | Coverage/overview | `mca_rc:2395 build_retrieval_overview`, `:2428 overview_bundle_slots`; `direct_chat_service.py:1043 _bundle_scoped_slice` → `:8436 memory_hints` | Покрытие/периоды/контрпримеры/ограничения идут в L1-контекст и в bundle — **не в Writer** |
| 13 | Валидация релевантности | `mca_rc:1732 assess_relevance`, `:1687 apply_subject_gate` | Может объявить память неуместной (`subject_mismatch`/`ambiguous_subject`) |
| 14 | Пост-фильтры потребителя | `:15305` self-origin, `:15311 dedup_rag_vs_global`, rerank `:15320+` (fail-open) | `period_fill`-строки не режутся rerank'ом релевантности (`:15002–15005`) |
| 15 | Refs / bundle | `:12239 _build_evidence_bundle`; `_REF_ID_RE` `:891`; `:12266–12274` | Только `tg|msg|fact`, только `Conversation_Branch/Thread` + `RAG_Memory`, кап 20 |
| 16 | Пересборка под план L1 | `:6191–6193` → `:15519 _apply_plan_memory_scope` (`:15551–15559`, замена `:15606–15609`) | Если план дал `operative`/`historical` или `response_act=historical_recall` — блок пересобирается **тем же** чтением; пул периодной ноги переиспользуется (`:15539`) |
| 17 | Writer payload | `:6280 build_messages` → `services/payload_builder.py:17` | Система + пользовательские блоки; текст блоков — единственное, что видит Writer |

Второго retrieval-контура нет: `git grep "async def retrieve(" services` → 1 совпадение
(`mca_rc:2510`); `retrieve_fact_candidates` → 1 (`summary_memory:5846`); `_HISTORY_MARKERS` в
`direct_chat_service.py` → 0 совпадений (словарных триггеров у потребителя нет).

## 2. Точки потери годов/эпизодов по классам (A2, 18.11)

| Класс (A2) | Что дошло | Где потеряно |
|---|---|---|
| `A1_auto` (творческий запрос, `auto`) | 10 строк, **2026 × 10**; `replace_allowed=0`, `period_skipped=auto_full_slice` | **L1+L2+L3**: базовый срез без даты (шаг 4), добор запрещён политикой (`:14785–14799`), слотов нет |
| `A1_historical` (тот же запрос, `historical`) | 2026 × 8 + 2024 × 1 + 2023 × 1; пул 16 (2023×3, 2024×4, 2025×9), принято 2, `dropped_budget=11`, `rejected_subject=14` | **L3+L4+L5**: базовый срез всё равно 8×2026; потолок старых строк = `10//5 = 2`; остальное режется бюджетом/предметным порогом |
| `A1P_auto` / `A1P_historical` («что за шизы были на конфе?») | те же 2026×10 / 8+1+1 | те же L1–L5; плюс см. `Old_Episode_plain` |
| `D_2023` (явный год, `auto`) | 9 строк: **2023 × 1 + 2026 × 8** (`intent_source=query_year`, `replace_allowed=1`) | **L1**: явный год не сужает базовый срез; он только разрешает добор и ограничивает его целевым годом (`:14975–14979`) |
| `T2_plan_hist` (`plan_act=historical_recall`, `auto`) | 2023×1, 2024×1, 2026×8 | L3/L4 — тот же потолок 2 |
| `T3_current` («что сейчас происходит») | 2026 × 10, добора нет | Корректно: текущий вопрос не должен получать архив (проверка отсутствия деградации) |
| `Old_Episode_2023` | `[2023]`, 18 сообщений, 2 спана, 711 токенов | Окно года работает: 2025/2026 не подмешиваются |
| `Old_Episode_plain` | **пусто, 0 сообщений** (`hits=0`) | **L6**: `history_bias` (`:2999–3005`) поднимает эпизоды выше message-хитов, `ordered[:limit]` (`:3065`) отдаёт 8 слотов эпизодам, потребитель (`:11147`) их отбрасывает |
| `P1/P2/P3` (вопрос о человеке) | reply `auto` — 2026×10; `historical` — 2 старых строки; operative-профиль — только 2026 (P2 7/7, P3 10/10) | **L1+L7**: базовый reply-срез и operative-профиль (`database.py:12686–12729`) без истории; добор требует структурного сигнала |

**Сводка причин по стадиям:** L1 — базовый срез без временного предиката; L2 — гейт
`replace_allowed`; L3 — слоты `limit//5`; L4 — бюджет добора; L5 — предметный/лексический порог;
L6 — `history_bias` + фильтр потребителя эпизодов; L7 — недоступная векторная нога (см. §3).

## 3. Пустая/отказная семантика

| Ситуация | Поведение (код) |
|---|---|
| Невалидный запрос | `status=error` + `reason_code` (`mca_rc:2536–2543`); исключение не бросается |
| Канал упал | Канал пропускается, остальные работают (`retrieve` docstring `:2521–2522`) |
| Все каналы пусты | `status="empty"`, `reason_code="retrieval_empty"` (константы `:409–411`) |
| Векторная нога недоступна | `vector_leg=compat_not_proven`, `vector_rows=0`, `vector_unavailable_reason` в `_period_trace` (`:2794–2797`); добор остаётся лексическим |
| RAG-блок пуст | `_build_rag_block` → `("", "")`, WARNING (`:15233–15234`, `:15307–15313`) — блок не рендерится |
| Реранк вернул пусто | fail-open; `period_fill`-строки защищены от отбрасывания |
| Bundle выключен | `mca_gates.evidence_bundle_enabled()` OFF → `None` (legacy-путь), overview не запрашивается (`:15248–15251`) |
| Overview недоступен | `overview`-слоты пусты, bundle байт-паритетен (`mca_rc:2494–2498`) |

## 4. Где именно творческий запрос получает больше

**Не через `retrieve()`.** Оба класса проходят одинаковые шаги 3–4. Разница в трёх местах:

1. Модель выбирает `compile_lore_story` по EN-описанию «tell a story … comprehensive historical
   overview» (`services/tool_schemas.py:469–488`);
2. Летописец читает архив **своим** билдером вне `retrieve()`: `lore_graph_slice`
   (`database.py:9725`, скан первых `_LORE_NODE_SCAN_LIMIT`=2000 узлов по id) +
   `lore_dense_dialogs` (`:9865`, топ-окна **по плотности** совпадений `:9874–9876`, страйд-сэмпл
   `:9913–9931`);
3. `lore_story_override` (`:1874`) при story-интенции подменяет **готовый ответ Writer'а**
   текстом истории (`:7130–7132`: `answer = strip_reasoning_tags(lore_story)`).

Измеренный эффект асимметрии: 2.58.179 §7 — 119 строк 2022–2023 у Летописца против пустого
`<Old_Episode>` и 2026×10 у обычного пути; покрытие Летописца — 2 года из 5, потому что окна
выбираются по плотности, а не по годам.

## 5. Что ещё нужно, чтобы строка считалась выполненной

| # | Пробел | Почему это пробел именно для MEM-06 | Что нужно (без нового пайплайна) |
|---|---|---|---|
| G1 | ONTO-01 в маршруте — **только подсказки и только внутри overview/bundle**: `_semantic_hints` (`mca_rc:2292`) → `project_identity` (`semantic_contracts.py:665`) / `project_fact_meaning` (`:1178`) → `RetrievalOverview.semantic_hints` (`:2133`) → `overview_bundle_slots`/`apply_overview_to_bundle` (`:2428`/`:2486`). В текст они не рендерятся (`_bundle_scoped_slice` `direct_chat_service.py:1043–1114` печатает coverage/периоды/контрпримеры/ограничения, но **не** `semantic_hints`); единственный их след вне bundle — счётчик в stage-event (`mca_rc:3178`). Кандидатов ONTO не отбирает и не расширяет (`tests/test_memory_unified_retrieval.py:518 test_semantic_hints_do_not_change_candidates`) | Строка перечисляет ONTO-01 среди компонентов `retrieve()`; фактически это типизированная проекция без влияния на состав выдачи и без доставки Writer'у. Если Reviewer прочтёт «ONTO-01 расширяет evidence» буквально — приёмка не выполнена | Явно зафиксировать в карте, что вклад ONTO-01 = типизированные определения/ограничения (O-04), а не дополнительный материал и не текст в payload; продуктовый код в этой строке не нужен |
| G2 | Творческий путь на 2.58.217 не измерен | A2 не вызывает `compile_lore_story` (LLM-синтез запрещён в read-only прогоне) | Read-only прогон **материала** Летописца (без синтеза) на копии 2.58.217: годы окон, число строк — как в 2.58.179 §7 |
| G3 | Нет продуктовой четырёхступенчатой таблицы `candidate→accepted→rendered→Writer` по всем блокам | В трассе хода есть `_period_trace`/`_sel_block`, но `dig`/Летописец пишутся без годов (`turn_trace.py:725`); TIME-04 остаётся открытым | Расширение существующей трассы (TIME-04), не второй trace-store |
| G4 | `<Old_Episode>` не входит в bundle refs (`:12266–12274`) | «source refs» покрывают только RAG и ветку; эпизоды проверяемы лишь по `_block_years` | Либо принять как ограничение (refs эпизода есть в `stats.spans`/`source_ids`), либо добавить блок в сбор refs — решение Reviewer/PM |
| G5 | Coverage доходит до L1 (`memory_hints`), но не до Writer | Acceptance говорит «с coverage и evidence expansion → Writer payload»; фактически Writer видит текст блоков | Читать acceptance как «coverage доступен в трассе/bundle хода», а не как текст в payload; иначе нужен отдельный продуктовый срез (не в этой строке) |

## 6. Verdict

Трасса end-to-end на deployed-поколении задокументирована с точными `file:line`, единым `retrieve()`,
покрытием/period-fill, валидацией refs/chat scope и Writer payload; второй роутер, отдельный
summary-пайплайн и словарные триггеры отсутствуют (отрицательное доказательство в §1).

Строка **не закрывается полностью** из-за G1–G5. Минимум для REVIEW: решение по G1 и G4 (это
формулировки приёмки, не код) + G2 как малый read-only прогон. G3/G5 — существующие ограничения
трассы (TIME-04) и не должны блокировать MEM-06, если Reviewer согласен с трактовкой.
