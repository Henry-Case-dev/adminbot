# VMQ-ONTO-01 — корневая причина селектора и минимальный контракт (2026-11-27)

Роль: Architect, READ-ONLY. Продуктовый код, тесты, карты, `progress_scope.json`, настройки прода и Telegram не менялись; деплоя и рестартов не было. Единственная запись — этот контракт-артефакт. Все `file:line` проверены через `git show 9516c9125:<path>`; master — docs-линия, не база исполнения.

База: deployed `9516c9125…` — точный SHA `9516c912554bb1062f62a63b6689f418c1cb5425`, версия `2.58.257`. Вход измерения: `plans/features/vmq-onto-01/evidence/vmq-mem/measure-2026-11-27/` (снимок `predeploy-258257-20261127T072559Z.db`, sha256 `450604f1…a89e`; index `92a14b88…`, raw `3f88062a…`, summary `981c4097…`).

## 1. Что именно доказано, а что нет

Доказано на read-only снимке:

- у P1 `485008070`, P2 `138811255` (топ-автор) и P3 `1313107079` вопрос о человеке без года даёт `get_subject_profile_facts` 10/10 фактов 2026 и `retrieve` 9–10 строк 2026 — и при `auto`, и при `historical`;
- `get_author_message_periods` для тех же людей возвращает 2023/2024/2025 (P1, P3) и 2024/2025 (P2), то есть многолетний **subject-bound** материал существует;
- A1 `historical` на том же снимке: `select_period_rows` дал `kept=3`, все 2026, `dropped_subject=13`, `pool_expired=2`, `soft_fallback=0`; единственная строка пула 2025 года в `accepted` не попала. `reserve_period_append` до неё не доходит.

Не доказано этим проходом (честные границы измерения, `measure-2026-11-27/index.md` §6):

- живой процесс, живой L1 `memory_scope`/`response_act`, финальный Writer payload и второй чат не наблюдались;
- векторная нога не исполнена (`embed_unavailable`), поэтому вклад KNN в базовый срез 2026 не изолирован;
- старые `confirmed`-факты, которые SQL считает по `fact LIKE '%<имя>%'`, в замере **не доказаны как subject-bound**. Предыдущее решение `person-question-decision.md` §3 прямо фиксирует: импортированные факты без `subject_ref_id`/`target_user`/`speaker_author_id` привязывать нечем; многолетние **факты** о названном третьем лице на этих данных недостижимы без выдумывания. Поэтому контракт ниже чинит доставку **subject-bound** строк (собственные сообщения человека по точному `user_id` и факты с реальной субъектной ссылкой), а не атрибуцию безымянного импорта.

## 2. Причина: три последовательных слоя

### 2.1 Слой профиля/субъект-фильтра: старые строки не входят в scope

`DatabaseService.get_subject_profile_facts` (`services/database.py:12861`) строит `base_where` из `_person_scope_clause` и `speaker_author_id`:

- `services/database.py:12908-12914`: `((subject_ref_id = ?) OR (subject_ref_id IS NULL AND target_user = ?) [OR speaker_author_id = ?])`;
- `services/database.py:12930`: `per_year = max(1, limit // 5)`;
- `services/database.py:12937-12943`: `ROW_NUMBER() OVER (PARTITION BY COALESCE(yr,0) …)`, затем `CASE WHEN rn <= per_year THEN 0 ELSE 1 END, yr DESC`.

Квота `limit//5` здесь **не причина**: если бы старые subject-bound строки входили в scope, `historical`-чтение вернуло бы по 2 строки на 2023/2024/2025. Замер дал 10/10 2026 при `historical` — значит, старые строки отсекает не квота, а субъект-scope. Это согласуется с `person-question-decision.md` §3: импорт без ссылки на субъекта не атрибутируется.

Прямой путь использует `scope="whole"` (`services/direct_chat_service.py:18081`, `18105`), где порядок `valid_now DESC, weight DESC, id DESC` (`services/database.py:12917-12922`) тем более может вытеснить связанные старые строки десятью свежими. Это второй, более узкий риск: он про **связанные** старые строки, а не про измеренных участников.

### 2.2 Слой намерения и прямого пути: старый материал просто не читается

`resolve_period_intent` (`services/mca_retrieval_context.py:609-655`) для yearless-вопроса без года, без `request_intent`/`plan_act`/`request_mode`, при `memory_scope=auto` возвращает `PeriodIntent()` (`none`): ни субъект, ни подтверждённый многолетний материал в решении не участвуют. `period_replace_allowed(none,"auto")=false` (`services/mca_retrieval_context.py:660-674`), поэтому в `_rag_unified_rows` добор разрешён только при `thin` (`usable < limit//2`, `services/direct_chat_service.py:17516`) или `review`. У P1/P2/P3 базовый срез 9–10 строк, `thin=false`; периодный вызов не запускается. В прямом пути единственный оставшийся путь — профиль, но он идёт `scope="whole"` и старых subject-bound фактов не содержит.

Для `historical` замена разрешена, периодный вызов идёт (`services/direct_chat_service.py:17638-17652`), но:

- `author_window` — единственный канал, читающий собственные старые сообщения человека через `get_author_message_periods`, — включается только при `request.author_entity_ids` и **окне** (`services/mca_retrieval_context.py:2971-2980`); `_author_window_bounds` (`services/mca_retrieval_context.py:723-735`) без явного года/диапазона возвращает `None`. Yearless-вопрос окна не даёт → канал не исполняется;
- `get_author_message_periods` из прямого профиля удалён намеренно (`services/direct_chat_service.py:18045-18050`, TIME-03 §4.1). В tool-пути он остался и уже имеет квоту (`services/tool_router.py:5551-5570`: `reserve = max(1, limit_items // 5)`, добор старых лет), но замер вызывал не tool-путь, а DB-ридер и `retrieve` без `period_fill`.

Итог слоя: материал 2023/2024 существует, но yearless-вопрос о человеке в прямом пути его не читает; `historical` читает только факты, а не собственные сообщения.

### 2.3 Слой селектора: даже попав в пул, старая строка отбрасывается

`select_period_rows` (`services/mca_retrieval_context.py:904`):

- порог `PERIOD_MIN_SHARED_STEMS = 2` (`:544`, проверка `:1075`): старая строка, делящая с вопросом только имя человека, получает `shared=1` и уходит в `dropped_subject`;
- мягкий fallback (`:1090-1107`) требует одновременно `intent.is_historical or is_multi_year or review`, `len(soft_pool) >= 2`, `len(accepted) < slots` **и** `lexical_strict_passed == 0` (`:1095-1097`). Любая 2026-строка, прошедшая порог 2, выключает fallback; при `slots = limit//5 = 2` принятые строгие строки обычно уже занимают слоты;
- `reserve_period_append` (`services/mca_retrieval_context.py:1121`; вызов `services/direct_chat_service.py:17733`) резервирует место только среди уже принятых `accepted`. Если строка не вошла в `accepted`, резерв её не вернёт.

Это ровно A1: `kept=3` строгих 2026, `dropped_subject=13`, `soft_fallback=0`; старая 2025 не в `accepted`, поэтому MEM-07-правило нейтрально. Для person-пула тот же селектор отбросил бы старую subject-bound строку с `shared=1`, даже если бы она попала в пул.

### 2.4 Что не является причиной

- глобальная квота `limit//5`/`historical_quota`/`multi_year_quota` — они нулевые по TIME-03 и не выбирают год;
- `reserve_period_append` — правило корректно, но применяется позже селектора;
- `pool_expired` в A1 равен 2, но это не объясняет потерю именно 2025-строки: она отсеяна по предмету (`dropped_subject`), а не по TTL. Точная под-причина (0 общих основ или 1 общая основа при выключенном fallback) этим прогоном не изолирована; контракт требует изолировать её в RED.

## 3. Минимальное правило (заморожено для Builder)

**P-OLDROW.** Если у хода есть разрешённый субъект (`subject_entity_ids`/`subject_names` из существующего L1/плана) **или** периодное намерение `historical`/`multi_year`, и существующие читатели подтверждают не менее двух subject-bound строк старшего периода, Writer обязан получить **хотя бы одну** такую строку в периодном вкладе. Квота — один слот селектора или существующая годовая квота автора; базовый текущий срез и ответы «что сейчас» не меняются. Безымянные строки не атрибутируются, глобальная квота не поднимается, новый флаг/таблица/словарный список/второй retrieval не вводятся.

Три точки реализации, все — существующие механизмы:

### R1. Селектор: один зарезервированный старший период

В `select_period_rows` (`services/mca_retrieval_context.py:904`) для `intent.is_historical or intent.is_multi_year or review`:

- после существующего строгого отбора и после существующего soft-fallback рассмотреть `soft_pool` (те же `shared >= 1`, индекс пула); не менее двух soft-строк — обязательное условие (одна слабая строка блок не собирает);
- отобрать не более **одной** строки, у которой `period_row_year(row)` известен, год строго меньше минимального года `accepted`, и (если переданы `subject_uids`/`subject_names`) строка subject-bound по `subject_ref_id`/`speaker_author_id`/`target_user`; если `accepted` пуст (теоретически после fallback), резерв не добавляется — fallback уже собрал блок;
- поставить её в `accepted` так, чтобы она гарантированно попала в первые `slots` (потребительский `budget = max(1, period_slots)` — `services/direct_chat_service.py:17720` — совпадает с `slots`): если `len(accepted) < slots`, добавить в конец; если `len(accepted) >= slots`, заменить элемент с индексом `slots-1` (последний слот периодного бюджета), не меняя длину `accepted`. Пометить строку булевым `row["reserved_old"]=True` (не конфигурационный флаг, не таблица и не словарный список). Уже принятые строки вне этого одного слота не трогаются;
- `reserve_period_append` (`services/mca_retrieval_context.py:1121-1161`) до существующего правила «первые budget строк одного верхнего периода» проверяет пометку: если помеченная строка есть вне `selected[:budget]`, последний слот бюджета отдаётся ей; если она уже внутри `selected`, срез не меняется. Затем для непомеченных строк действует прежнее правило MEM-07. Это гарантирует доставку и при смешанных годах в верхних слотах, где прежнее правило возвращало `selected` без резерва; бюджет не растёт. Замена одного слота — стоимость правила; базовый текущий срез не трогается;
- `stats`: `reserved_old=1`; при замене `reserved_displaced=1`; `dropped_subject` уменьшить на добавленную; если заменена soft-строка, уменьшить `soft_fallback`; если заменена strict-строка, `lexical_strict_passed` не меняется (она прошла порог), но фиксируется `reserved_displaced`; длина `accepted` не превышает `max(прежняя длина, slots)`; `historical_quota`/`multi_year_quota` остаются 0;
- при `intent` `none`/`operative`/`explicit_year` ветка не исполняется; порог `>=2` soft-строк сохраняется (одна слабая строка блок не собирает).

Это не годовая квота и не выбор «старого ради старого»: строка уже прошла существующую лексическую близость, а год только отличает её от уже принятого периода. Стоимость — один слот **периодного бюджета** (`reserve_period_append`), а не дополнительная строка сверх `limit`; базовый срез не трогается.

### R2. Собственные старые сообщения субъекта: существующий author_window

В `retrieve` (`services/mca_retrieval_context.py:2971-2980`):

- `author_window` разрешать при `request.author_entity_ids` **или** `request.subject_entity_ids`; читать `get_author_message_periods` по `author_entity_ids`, иначе по `subject_entity_ids` (точный uid, не name-fallback);
- `_author_window_bounds` (`:723-735`): если явного года/диапазона нет, но есть `request.subject_entity_ids` и `period_intent.wants_year_diverse`, вернуть существующее дефолтное окно читателя — три последних завершённых года (`services/database.py:13021-13022`, `range(base_year - 3, base_year)`), без нового списка годов;
- канал не фильтрует FTS фактов: `author_entity_ids` не выставляется, поэтому `_fts_window["author_ids"]` (`services/mca_retrieval_context.py:3146-3148`) не меняется; сообщения входят как `message`-кандидаты и доходят до `<Memory_Originals>` через существующий `_collect_originals` (`services/direct_chat_service.py:17872`), ограниченный 12 строками и годовой квотой читателя (`per_year = limit//5`, 2 строки/год);
- в `_collect_originals` сообщения канала `author_window` идут первыми (стабильная партиция, порядок внутри канала сохраняется): иначе 12-cap может срезать старые строки после лексических сообщений, и «доходит до Writer» станет недетерминированным;
- строка остаётся сообщением автора (`author_id`/дата в `<Memory_Originals>`), а не фактом о человеке; `subject_role=speaker`/`authored_by_subject` сохраняются в fact-форме tool-пути, но в прямом `<Memory_Originals>` роль выражена автором и временем.

### R3. Auto и «что сейчас»

В `resolve_period_intent` (`services/mca_retrieval_context.py:609`) добавить существующий структурный вход `subject_present: bool = False`, `current_state: bool = False`; при `policy != operative`, `subject_present and not current_state` и отсутствии более сильного сигнала вернуть `PeriodIntent(PERIOD_INTENT_MULTI_YEAR, (), "subject_scope")`. `PERIOD_REPLACE_SOURCES` не расширять: `subject_scope` не получает права замещать базовый срез; он выбирает только периодный селектор и author_window. В `_rag_unified_rows` (`services/direct_chat_service.py:17535-17546`) при `subject_bound and period_intent.kind == multi_year and not current_state` разрешить `breadth_reason="subject_scope"` и `period_slots = max(1, limit//5)` даже при полном базовом срезе; `operative`, явный год и `_is_current_state_query(query)` остаются прежними. Профиль при этом не замещает текущий срез (`allow_replace` остаётся по `period_replace_allowed`). R3 не создаёт второй retrieval: это тот же существующий периодный вызов `_rag_retrieve(..., period_fill=True)`, который уже выполняется для `historical`; расширяется только условие его запуска для разрешённого субъекта в `auto`.

Субъект считается разрешённым только если он уже пришёл из существующего L1/плана (`subject_name`/`subject_uid` в `_rag_unified_rows`) и имя есть в вопросе — тот же guard, что в `_rag_append_profile_rows` (`services/direct_chat_service.py:18066-18069`). Новый словарь имён/алиасов не вводится; третье лицо, которое существующий резолвер не разрешил, остаётся названным остатком, а не поводом угадывать.

### Что правило намеренно не делает

- не атрибутирует `history_import`-строки без `subject_ref_id`/`target_user`/`speaker_author_id`;
- не поднимает `limit`, `per_year`, `historical_quota`, `multi_year_quota`;
- не добавляет флаг, таблицу, миграцию, строковый список тем/имён, второй retrieval или второй поиск;
- не меняет `operative` и ответы «что сейчас»; не переоткрывает MEM-04;
- не вводит субъективную оценку качества.

## 4. Write scope

Обязательно:

- `services/mca_retrieval_context.py` — R1 (`select_period_rows` + статистика), R2 (`author_window`, `_author_window_bounds`, условие по `subject_entity_ids`), R3 (`resolve_period_intent(subject_present, current_state)`).
- `services/direct_chat_service.py` — R2/R3: передать `subject_uids`/`subject_names` в периодный `_rag_retrieve`, добавить `author_window` при разрешённом субъекте, приоритизировать `author_window` в `_collect_originals`, разрешить `breadth_reason="subject_scope"` для yearless person + auto, передать `subject_uids`/`subject_names` в `select_period_rows`.

Точечно, только при доказанной необходимости:

- `services/tool_router.py` — **не требуется**: `_memory_lookup_subject_profile_facts` уже читает `get_author_message_periods` и резервирует `limit_items//5` (`services/tool_router.py:5551-5570`). Менять его в этом контракте нельзя без отдельного замера tool-пути; допускается только тест, подтверждающий, что поведение не изменилось.

Тесты (исполняет Builder, не Architect): `tests/test_vmq_mem_period_intent.py`, `tests/test_vmq_mem_slice_b.py`, `tests/test_vmq_mem_slice_d.py`, `tests/test_p0_memory_relevance_r1.py`, плюс новый RED/GREEN-тест person-пути. Существующие тесты не удалять; `test_strict_match_is_not_replaced_by_fallback` должен остаться зелёным, потому что порог `>=2` soft-строк сохранён. Если существующий T1 (`auto+answer`, полный срез, `breadth_allowed=0`) использует субъектный запрос, его нужно обновить с явной ссылкой на этот контракт; для не-субъектных запросов T1 не меняется.

## 5. RED/GREEN на реальном снимке

Снимок: `predeploy-258257-20261127T072559Z.db`, `file:...?mode=ro&immutable=1`, `PRAGMA query_only=ON`, sha256 `450604f1…`; один чат `-1002661910336`; без записи, без провайдерских вызовов, без рестартов.

RED (база `9516c9125`), контрактный вход — не голый `retrieve` без `period_fill`, а реальный путь:

1. `retrieve(chat_id, query="что ты знаешь про <subject>?", mode="specific", top_k=32, channels=("lexical","vector","author_window"), memory_scope="historical"|"auto", period_fill=True, subject_entity_ids=(uid,), subject_names=(name,), period_intent=<subject_scope|historical>)`.
2. Для P1/P2/P3: `period_fill`/`channels_used` не содержат `author_window`; старых subject-bound строк из `author_window` — 0; `result.fact_rows` — 2026; `select_period_rows` на пуле не принимает старую subject-bound строку (`reserved_old=0`). Случайные старые лексические сообщения, если они есть, фиксируются отдельно и не считаются выполнением правила.
3. A1 `historical`: `accepted` = 3×2026, старая 2025 отсутствует; `delivered` coverage 0.20.

GREEN (кандидат):

1. Для P1/P2/P3: `author_window` исполнен, `result.candidates` содержит ≥1 `message` 2023/2024 с `author_id=uid`, `_collect_originals` отдаёт их в `<Memory_Originals>`; число старых строк ≤ годовой квоты читателя (2/год, ≤6) и ≤12 существующего cap.
2. Если в периодном пуле есть subject-bound факт старшего периода: `select_period_rows` возвращает `reserved_old=1`, длина `accepted` не превышает `max(прежняя длина, slots)`, старая строка стоит в первых `slots`; `reserve_period_append` сохраняет её, `period_fill`/`_rag_period_stats` показывают `reserved_old=1`.
3. A1 `historical`: `accepted` содержит 2025; delivered coverage 0.20 → не ниже 0.40 при том же входе; если 2025-строка не в `soft_pool` (0 общих основ), зафиксировать `dropped_subject`/`pool_expired` и не заявлять покрытие — это отдельный диагностический результат, а не «зелёный».
4. Контроль «что сейчас»: `query="что сейчас происходит?"`, тот же субъект, `_is_current_state_query=True`, `memory_scope="operative"`/`auto`: `author_window` не исполняется, `reserved_old=0`, доставленные строки 2026; базовый срез не изменён.

Приёмка конечная и механическая: годы/ids/счётчики/флаги на одном и том же снимке и входе; без субъективной оценки текста, без LLM-судьи, без требования «стало красивее». Живой L1/Writer, векторная нога и второй чат — парки §8.

## 6. Мутации Reviewer (обязаны уронить тесты)

1. **M1 — убрать R1 целиком.** Новый RED-тест «3 строгих 2026 + 2 слабых старых, slots=2» должен упасть: `reserved_old=0`, старая строка не доставлена.
2. **M2 — разрешить R1 без порога `>=2` soft-строк.** Существующий `test_single_weak_row_does_not_assemble_block` (`tests/test_vmq_mem_period_intent.py`) должен упасть: одна слабая строка собирает блок.
3. **M3 — применить R1 при `intent none`/`operative`/`explicit_year`.** `test_t6_operative_keeps_only_current_year` и explicit-year-тесты (`test_2026_rows_do_not_masquerade_as_2023`, `test_t5_explicit_year_is_target_filter_not_calendar_quota`) должны упасть: старый/чужой год попадает в срез.
4. **M4 — R1 добавляет больше одной старой строки или ломает `reserve_period_append`.** Новый bounded-тест «в `accepted` ровно одна помеченная старшая строка, длина `accepted` не превышает `max(прежняя длина, slots)`, `reserve_period_append` доставляет её даже при смешанных годах в верхних слотах, бюджет не растёт» должен упасть.
5. **M5 — атрибутировать безымянные `history_import`-строки субъекту** (`subject_ref_id IS NULL` и `target_user` не совпал) в `get_subject_profile_facts`/`_subject_fact_rows`. Новый тест `unattributed_not_attributed` должен упасть; это же нарушает `person-question-decision.md` §3.
6. **M6 — поднять/снять глобальную квоту вместо R1** (`per_year`, `limit`, `historical_quota`). Существующие `tests/test_mem_time_profile.py` (квота `limit//5`) и новый тест «`historical_quota==0`/`multi_year_quota==0`» должны упасть.
7. **M7 — включить subject-author_window для `operative`/«что сейчас»/явного года.** Новый `test_current_state_has_no_author_window` должен упасть: старые оригиналы появляются в текущем ответе.
8. **M8 — снять bound с author_window или его приоритет в `_collect_originals`** (читать все годы/без `per_year`; или не ставить `author_window` первым). Новый `test_author_window_bounded_and_prioritized` должен упасть: старых строк больше `limit//5`/6 или больше 12, либо старая строка срезана лексическими оригиналами.

## 7. Соотношение с требованиями

- **VMQ-MEM-04** — не переоткрывается. Замер не даёт эталона и противоречив broad/strict; этот контракт не заявляет паритет релевантности и не используется как доказательство MEM-04. Статус MEM-04 остаётся прежним до отдельного основания.
- **VMQ-MEM-07** — правило `reserve_period_append` сохраняется; R1 добавляет недостающую половину **до** него. MEM-07 остаётся `partial` до независимого пяти-классового сравнения на кандидате; этот контракт не делает MEM-07 VERIFIED.
- **VMQ-TIME-01** — для вопросов о человеке/истории периодный вклад больше не 2026-only: старый subject-bound материал доходит до Writer. Базовый vector-топ-10 может остаться 2026; это не «искусственное предпочтение свежести» в периодном вкладе, но и не полная замена базового среза. «Что сейчас» не меняется.
- **VMQ-TIME-02** — для P1/P2/P3 появляются строки 2023/2024 из собственных сообщений (subject-bound по точному uid) в ограниченной квоте; профиль-факты остаются ограничены атрибуцией. Многолетние **факты о названном третьем лице** без атрибуции остаются названным остатком (`person-question-decision.md` §3), а не дефектом этого фикса.
- **VMQ-TIME-07** — контракт не даёт размеченного эталона реального архива и не доказывает семантическую релевантность. Матрицу 7 классов и строки участников нужно перемерить на кандидате; TIME-07 остаётся `partial` до этого. Никакой субъективной приёмки.

## 8. Честные парки

1. Векторная нога: `embed_unavailable` в замере; вклад KNN в 2026 и старые векторы не изолированы. R1/R2 работают на лексике/точном uid и не требуют вектора.
2. Живой L1 `memory_scope`/`response_act` и финальный Writer payload: не наблюдались; auto/historical — управляемый вход. Контракт не заявляет, что «в проде A1P получит старый год», пока нет live-замера.
3. Второй чат и второй прогон: не проверялись; выводы относятся к одному чату/снимку.
4. Размеченный эталон реального архива для TIME-07: отсутствует; существующий `tests/fixtures/vmq_slice_d_labeled.json` синтетический.
5. Третье лицо, не разрешённое существующим L1/резолвером: остаётся остатком; новый словарь имён/алиасов запрещён.
6. MEM-04: не переоткрывать; его метрики в замере противоречивы, эталона нет.

## 9. Риски, совместимость, откат, наблюдаемость

- **Риск R1:** вытесняется одна релевантная 2026-строка из периодного вклада (не из базового среза). Границы: только `historical`/`multi_year`/`review`, только один слот, только при `>=2` soft-строках и известном старшем годе.
- **Риск R2:** до 6 старых сообщений (2/год × 3 года) и существующий cap 12; они идут в `<Memory_Originals>` перед фактами, не выдаются за факты. При недоступности читателя — честный пропуск с логом, без падения.
- **Риск R3:** дополнительный периодный вызов на yearless-вопрос о разрешённом субъекте; пул 32, слоты `limit//5`; при недоступном векторе — только лексика. Не применяется к `operative`, явному году и «что сейчас».
- **Совместимость:** сигнатуры `resolve_period_intent`/`select_period_rows`/`_rag_retrieve` получают аддитивные kwargs с дефолтами; старые двойники и вызовы без них сохраняют прежнее поведение. Схема/миграции/настройки/пользовательские выборы не меняются; флагов нет.
- **Откат:** revert кода; данных и схемы не касается; сохранённые пользовательские настройки не сбрасываются.
- **Наблюдаемость:** существующие `period_fill`/`_rag_period_stats`/durable `mca07_retrieval` получают только числовые поля `reserved_old`, `reserved_displaced`, `author_window`/`subject_scope`; текстов фактов/имён нет. Новый UI/таблица не создаётся.
- **Effective state:** заводское поведение — historical/multi_year и разрешённый субъект; `operative`/«что сейчас» — прежнее; per-chat/env override не добавляются. Приёмка проверяет именно effective-конфигурацию `memory_scope`, а не воображаемый флаг.

```json
{
  "artifact": "plans/features/vmq-onto-01/evidence/vmq-mem/selector-rootcause-2026-11-27.md",
  "artifact_kind": "architect_rootcause_and_frozen_contract",
  "created_utc": "2026-11-27",
  "base_commit": "9516c912554bb1062f62a63b6689f418c1cb5425",
  "base_version": "2.58.257",
  "role": "Architect",
  "read_only": true,
  "input_measurement": {
    "dir": "plans/features/vmq-onto-01/evidence/vmq-mem/measure-2026-11-27/",
    "index_sha256": "92a14b883250e3bb19b9cbf3c6770cfc1a1203b32311556682688b3a56c97203",
    "raw_sha256": "3f88062a5f3384c49a9a1c2e67ad02033b59541aba308d389a59ac1ce9ac4cff",
    "summary_sha256": "981c40971850e052ed7457c77ce5e7e797e2f73b71590e2fadc14688cc3ea55e",
    "snapshot_sha256": "450604f133ee790eb989c06d186a5fcc24f2709000a50596a8200e479da9a89e",
    "snapshot_path": "/var/www/admin_bot/backups/predeploy-258257-20261127T072559Z.db",
    "chat_id": -1002661910336
  },
  "proven": {
    "person_profiles_2026_only": {
      "P1": {"uid": 485008070, "profile": "10/10 2026", "author_periods": [2023, 2024, 2025]},
      "P2": {"uid": 138811255, "profile": "10/10 2026", "author_periods": [2024, 2025]},
      "P3": {"uid": 1313107079, "profile": "10/10 2026", "author_periods": [2023, 2024, 2025]}
    },
    "a1_historical_selector": {
      "kept": 3,
      "accepted_years": [2026, 2026, 2026],
      "dropped_subject": 13,
      "pool_expired": 2,
      "soft_fallback": 0,
      "old_row_delivered": false
    },
    "not_proven": [
      "live_l1_memory_scope",
      "live_writer_payload",
      "vector_leg_embed_unavailable",
      "second_chat",
      "unattributed_old_facts_are_subject_bound"
    ]
  },
  "root_cause": [
    {
      "layer": "subject_scope_reader",
      "where": "services/database.py:12861,12908-12914,12930,12937-12943",
      "why": "get_subject_profile_facts reads only subject_ref_id/target_user/speaker_author_id; old history_import facts commonly lack these bindings (database.py:13084-13088 documents the import shape), and the measurement did not prove the counted old facts are bound; the per-year quota is not the cause and would include old years if they were in scope"
    },
    {
      "layer": "period_intent_and_direct_path",
      "where": "services/mca_retrieval_context.py:609-655,660-674; services/direct_chat_service.py:17510-17546,17638-17652,18045-18050,18081,18105",
      "why": "yearless auto person question resolves to intent none and replace_allowed false; full base slice skips the period call; historical calls the period pool but author_window needs an explicit window and author_entity_ids; get_author_message_periods was removed from the direct profile"
    },
    {
      "layer": "selector",
      "where": "services/mca_retrieval_context.py:544,904,1075,1095-1097,1104,1121",
      "why": "shared>=2 threshold plus soft fallback disabled when lexical_strict_passed>0 plus accepted already filling slots; old row never enters accepted, so reserve_period_append cannot deliver it"
    }
  ],
  "minimal_rule": {
    "id": "P-OLDROW",
    "summary": "A yearless person/history turn with confirmed multi-year subject-bound material must deliver at least one older subject-bound row to the Writer in the period contribution, bounded to one selector slot or the existing per-year author quota, without changing the current base or current-state answers",
    "r1_selector": "select_period_rows places at most one soft row with a known older year inside the first slots for historical/multi_year/review, marks it reserved_old=True; reserve_period_append honors the marker even with mixed top-year slots; accepted length never exceeds max(prior length, slots); no effect for none/operative/explicit_year; subject-bound filter when subject ids are supplied",
    "r2_author_window": "retrieve author_window may use request.subject_entity_ids and the existing get_author_message_periods default 3-completed-year window; messages reach <Memory_Originals> first in _collect_originals; no FTS fact filter; bounded by existing per-year quota",
    "r3_auto_person": "resolve_period_intent(subject_present,current_state) returns multi_year/source subject_scope for resolved non-current person turns; direct path allows breadth_reason subject_scope and limit//5 slots; PERIOD_REPLACE_SOURCES unchanged",
    "explicitly_not": [
      "attribute unattributed facts",
      "raise global quota or per_year",
      "add flag/table/migration/lexical list",
      "add second retrieval",
      "change operative/current-state behavior",
      "reopen MEM-04"
    ]
  },
  "write_scope": {
    "required": [
      "services/mca_retrieval_context.py",
      "services/direct_chat_service.py"
    ],
    "not_required": [
      "services/tool_router.py"
    ],
    "tests_expected": [
      "tests/test_vmq_mem_period_intent.py",
      "tests/test_vmq_mem_slice_b.py",
      "tests/test_vmq_mem_slice_d.py",
      "tests/test_p0_memory_relevance_r1.py",
      "tests/test_mem_time_profile.py"
    ],
    "forbidden": [
      "schema_or_migration_change",
      "new_flag_or_setting",
      "new_lexical_trigger_list",
      "second_retrieval_pipeline",
      "production_or_telegram_change"
    ]
  },
  "reviewer_mutations": [
    {"id": "M1", "mutation": "remove R1 reserve branch entirely", "must_fail": "new RED test: 3 strict 2026 + 2 soft old rows, slots=2 -> old row absent"},
    {"id": "M2", "mutation": "allow reserve with fewer than 2 soft rows", "must_fail": "tests/test_vmq_mem_period_intent.py::test_single_weak_row_does_not_assemble_block"},
    {"id": "M3", "mutation": "apply reserve for intent none/operative/explicit_year", "must_fail": "test_t6_operative_keeps_only_current_year; test_2026_rows_do_not_masquerade_as_2023; test_t5_explicit_year_is_target_filter_not_calendar_quota"},
    {"id": "M4", "mutation": "add more than one reserved old row, let accepted length exceed max(prior length, slots), or ignore the reserved_old marker in reserve_period_append", "must_fail": "new bounded test: exactly one marked old row, accepted length <= max(prior length, slots), reserve_period_append delivers it even with mixed top-year slots, budget unchanged"},
    {"id": "M5", "mutation": "attribute unattributed history_import rows to the subject", "must_fail": "new test: unattributed_not_attributed; person-question-decision.md section 3"},
    {"id": "M6", "mutation": "raise or remove the global/per-year quota instead of R1", "must_fail": "tests/test_mem_time_profile.py quota tests; new historical_quota==0/multi_year_quota==0 test"},
    {"id": "M7", "mutation": "enable subject author_window for operative/current-state/explicit-year", "must_fail": "new test: current-state has no author_window/old originals"},
    {"id": "M8", "mutation": "remove the author_window bound or its priority in _collect_originals", "must_fail": "new test: old author rows <= limit//5/6 and <=12, and author_window messages are not cut by lexical originals"}
  ],
  "red_green": {
    "entrypoint": "retrieve(period_fill=True, channels=(lexical,vector,author_window), top_k=32, memory_scope=historical|auto, subject_entity_ids=(uid,), subject_names=(name,), period_intent=subject_scope|historical)",
    "base_expected": {
      "old_person_rows": 0,
      "author_window_executed": false,
      "a1_accepted_years": [2026, 2026, 2026],
      "a1_coverage": 0.20
    },
    "candidate_expected": {
      "old_person_rows_min": 1,
      "author_window_executed": true,
      "author_rows_bound": "<=6 (2 per year x 3 completed years) and <=12 collect_originals cap",
      "a1_reserved_old": 1,
      "a1_coverage_min": 0.40
    },
    "control": {
      "query": "что сейчас происходит?",
      "current_state": true,
      "author_window_executed": false,
      "reserved_old": 0,
      "delivered_years": [2026]
    },
    "evidence_rules": [
      "same snapshot and same input",
      "read-only immutable snapshot",
      "no provider calls",
      "no writes to prod",
      "no subjective text quality gates"
    ]
  },
  "requirements": {
    "VMQ-MEM-04": "unchanged; not reopened; no relevance-parity claim",
    "VMQ-MEM-07": "append rule retained; R1 is the missing earlier half; remains partial until independent 5-class comparison",
    "VMQ-TIME-01": "period contribution no longer 2026-only for resolved person/history; base vector top-10 may remain 2026; current-state unchanged",
    "VMQ-TIME-02": "old subject-bound speaker rows reach Writer for P1/P2/P3 in bounded quota; unattributed third-person facts remain named residual",
    "VMQ-TIME-07": "matrix must be re-measured on candidate; no labeled real-archive benchmark; remains partial"
  },
  "parks": [
    "vector leg embed_unavailable",
    "live L1 memory_scope and Writer payload",
    "second chat / second run",
    "labeled real-archive relevance benchmark for TIME-07",
    "unresolved third-person subject (no new alias/name dictionary)",
    "MEM-04 not reopened"
  ],
  "risks": [
    "R1 displaces one relevant 2026 period row (not the base) for historical/multi_year/review only",
    "R2 adds <=6 old messages to <Memory_Originals>, existing cap 12; no fact attribution",
    "R3 adds one bounded period call for resolved non-current person turns; no operative/explicit-year effect",
    "subject resolution remains the existing L1/plan resolver; no new dictionary"
  ],
  "rollback": "revert code only; no schema, data, settings or user-choice change",
  "acceptance": {
    "kind": "finite_mechanical",
    "proof": "years/ids/counters/flags on the same snapshot and entrypoint; no subjective quality",
    "mandatory_now": [
      "RED base shows 0 old subject-bound rows",
      "GREEN candidate shows >=1 old row for P1/P2/P3",
      "A1 reserved_old=1 and coverage >=0.40 when the old row is in soft_pool",
      "current-state control remains 2026-only",
      "mutations M1-M8 fail the named tests"
    ],
    "not_required_for_closure": [
      "live L1/Writer claim",
      "vector-leg proof",
      "second chat",
      "subjective naturalness"
    ]
  },
  "sha256_status": "artifact hash computed after write and returned with the Architect handoff; input hashes are fixed above"
}
```
