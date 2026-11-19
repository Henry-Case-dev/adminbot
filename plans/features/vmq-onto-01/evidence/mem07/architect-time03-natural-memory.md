# TIME-03 — архитектурный контракт естественной памяти (2026-11-20)

Роль: **Architect** (subagent). Модель: **DeepSeek V4.1 Flash 1017** (`opencode-go/deepseek-v4.1-flash`).
Дата: **2026-11-20**, часовой пояс +12:00 (UTC+12).
Режим: **read-only по продуктовому коду и тестам**; единственная запись — этот артефакт.
Без SSH, без production, без деплоя, без коммита, без правок карт/статусов/очереди.
Строки VMQ-TIME-03/07/08 и VMQ-MEM-04/07 **не повышаются** и не помечаются VERIFIED.

```json
{
  "finding": "PF-MEM07-01 / TIME-03 natural memory",
  "verdict": "ARCHITECT_CONTRACT_FROZEN",
  "candidate": "0fce97a14338521a24d94f560e896ebcb19f9492",
  "candidate_version": "2.58.219",
  "schema": 48,
  "ddl_expected": 0,
  "new_flags_expected": 0,
  "owner_source": {
    "path": "plans/owner_inputs/2026-11-20-time03-natural-memory-owner-direction.md",
    "sha256": "10cce18153d918afad7b9f69731801702b69b21165fa9b491c041bdefe0dcc7f",
    "commit": "18508b24f5a641b125d75d8a3c2e3896c0571866"
  },
  "pm_mapping": "34b2496e7d9e917d357aa9d37c46bf6fef1d3750",
  "supersedes": "architect-pf-mem07-01.md (8785c976) — A/B/C options; no option chosen",
  "primary_row": "VMQ-TIME-03",
  "cross_rows": ["VMQ-MEM-04", "VMQ-TIME-07", "VMQ-TIME-08"],
  "rows_unchanged": {
    "VMQ-MEM-07": "Needs Evidence",
    "VMQ-MEM-04": "Not satisfied",
    "VMQ-TIME-03": "Not satisfied",
    "VMQ-TIME-07": "Not satisfied",
    "VMQ-TIME-08": "Not satisfied"
  },
  "release_expected": {"version": "2.58.220", "base": "0fce97a14", "schema": 48, "ddl": 0},
  "next_action": "Builder implements the frozen change set on a worktree from 0fce97a14; independent Reviewer + 7-scenario probe"
}
```

## 0. Проверенные объекты

| Объект | Значение |
|---|---|
| Production 2.58.219 | `0fce97a14338521a24d94f560e896ebcb19f9492`; `config/settings.py` `APP_VERSION="2.58.219"`; schema 48, DDL 0 |
| Ветка кандидата | `release/vmq-time09-2.58.219` (содержит `0fce97a14`) |
| Главный checkout | `8d646a87` (`master`, `APP_VERSION="2.58.111"`) — **не** линия кандидата; все продуктовые утверждения ниже прочитаны из blob `git show 0fce97a14:<path>`, не из рабочего дерева |
| Owner direction | `plans/owner_inputs/2026-11-20-time03-natural-memory-owner-direction.md`, sha256 `10cce181…`, commit `18508b24` |
| PM mapping | `34b2496e` — acceptance/expected_evidence обновлены, статусы не менялись |
| Reviewer analysis | `plans/features/vmq-onto-01/evidence/mem07/mem07-analysis.md`, commit `b58fb4c3` (+ reissue addendum), §8.4 |
| Earlier architect artifact | `architect-pf-mem07-01.md` (`8785c976`) — **superseded**; используется только как источник кодовых находок, не как выбор A/B/C |
| Измеренный snapshot | `c1d45bda…`, 4 389 961 728 B, user_version 48, чат −1002661910336, 2 083 478 сообщений |
| Измеренная конфигурация | `graph_rag_enabled=true`, `graph_rag_facts_limit=10`; `vector_leg=compat_not_proven` |
| Что не доказано | живой L1/Writer, семантическая векторная нога, статистика по многим чатам |

## 1. Фактический маршрут и корневая причина

Ниже — весь путь «намерение → retrieval → ранжирование → EvidenceBundle → Writer». Несколько независимых
звеньев режут историю; ни одно из них не является «единственным виновником L1».

### 1.1 Намерение L1

- Канон прямо отправляет вопрос о человеке/событии **без года** в `memory_scope=auto`
  (`services/chat_prompts.py:1507-1512`, ключевая строка `:1511`).
- Разбор сообщений/переписки/истории/отношений маркируется `response_act=research`
  (`services/chat_prompts.py:1093-1097`; также `:997`, `:1023`, `:1050`, `:1060`, `:1080`).
- Серверный пост-плановый шов признаёт **только** `historical_recall`:
  `services/direct_chat_service.py:15577` — `if plan_scope == "auto" and plan_act != "historical_recall": return user_blocks`.
- Следствие: целевой класс получает `auto` + `research`, а сервер не считает `research` сигналом
  полноты материала. Это подтверждённый дефект маршрутизации (не «L1 плохой» и не повод переписывать канон).

### 1.2 Базовый retrieval

- `_rag_unified_rows` (`services/direct_chat_service.py:14691`) читает `limit` из
  `limits.graph_rag_facts_limit` (`:14743`), нормализует политику (`:14747`).
- Базовый срез: `_RAG_FACT_CHANNELS=("vector",)` (`:14664`), вызов `_rag_retrieve` (`:14754-14762`),
  `RetrievalRequest(mode="specific", top_k=limit)` (`:14943-14957`).
- Векторный канал — `MemoryManager.retrieve_fact_candidates` (`services/mca_retrieval_context.py:2902-2918`)
  → `_search_graph_facts` (`services/summary_memory.py:6115`) → KNN по `graph_facts_vec` с chat-scope
  (`:6326-6410`) или FTS-фолбэк (`:6168-6236`).
- В SQL нет recency-фильтра: окно — `f.chat_id = ?`, статус/TTL/origin; порядок — `graph_facts_fts.rank`
  (`services/database.py:11288-11305`) или KNN-дистанция. То есть **базовое пространство поиска уже
  весь чат**, а не «последние N месяцев». Это важно: дефект не в том, что базовый запрос отфильтрован
  по году.
- Возрастной член остаётся в `_effective_weight` для `historical/auto`: ограниченный 5 % tie-break
  (`services/summary_memory.py:1189-1197`). Он мал, но это всё же recency-модификатор ранга.

### 1.3 Почему базовый срез всё равно 2026-доминирован

- В измерении периодная векторная нога `compat_not_proven`; работа базового KNN отдельно не
  доказана. Когда KNN недоступен/не покрывает, базовый путь идёт FTS-фолбэком: `limit*2` строк по
  `rank`, затем пересортировка по `weight × provenance × importance`
  (`services/summary_memory.py:6174-6236`). Старый факт с меньшим весом/совпадением проигрывает
  более новому — это смысловое решение, а не календарный фильтр.
- Любой старый материал, который **не** является top-k граф-фактом, должен приходить вторым,
  ограниченным добором. Именно этот добор и его селекция — следующие звенья.

### 1.4 Гейт добора: `period_replace_allowed`

- `resolve_period_intent` (`services/mca_retrieval_context.py:592-628`) вычисляет `explicit_year`,
  `historical` (policy/маркеры) или `multi_year` (request/plan). `research` в него не входит.
- `PERIOD_REPLACE_SOURCES` (`:637-640`) и `period_replace_allowed` (`:643-656`) разрешают замену
  только `query_year/request_intent/plan_act/request_mode/memory_scope`; `query_marker` — нет
  (это охраняемое решение Slice D, его сохраняем).
- При `replace_allowed=0` `_rag_unified_rows` выходит **до** добора:
  `services/direct_chat_service.py:14793-14807`, метки `auto_full_slice`/`auto_thin_slice`, `return rows`.
- Следствие: у обычного безгодового вопроса `auto` (в т.ч. `research`) нет никакой попытки
  добрать старую фактуру. Это и есть основной разрыв «intent → retrieval».

### 1.5 Календарная селекция внутри добора

Добор существует, но его селекция построена на календаре, а не на свидетельствах:

- `exclude_years=base_years` — годы базового среза **исключаются** из FTS
  (`services/direct_chat_service.py:14826-14828,14856`; `mca_retrieval_context.py:3287-3298`;
  `services/database.py:11251-11305`, `year_clause`). Это одновременно прячет релевантную строку
  того же года и навязывает «другой год».
- `slots = limit // 5` (`direct_chat_service.py:14683,14781-14782`), базовый срез режется на
  `limit - slots` (`:14815`), append-бюджет — тот же `slots` (`:15020-15021`). Сам по себе это
  ресурсный предел; дефект — что вместе с ним год **выбирается/исключается** (см. ниже), а не
  число строк.
- `select_period_rows` (`mca_retrieval_context.py:763-1004`):
  - `explicit_year` — целевой год (это законно: год назван вопросом), но сортировка/квота дальше
    тоже календарные;
  - `historical` — при нехватке strict-строк включается soft-fallback, **сортировка по более старому
    году** (`:941-942`), затем отдельная «историческая/multi-year квота» с `year in seen_years` и
    `year == current_year` исключениями (`:956-1001`).
- `_rag_append_period_rows` (`direct_chat_service.py:15012-15042`) дополнительно пропускает строки,
  чей год уже есть в срезе (`:15034-15036`), то есть решение о годовом разнообразии принимается
  дважды и может быть переиграно.
- `period_fill_candidates` (`summary_memory.py:6857-6959`) — одна KNN-нога с `exclude_years`;
  при `compat_not_proven` она честно не принимается (`:6961-6998`).

Итог: даже когда добор запускается, **год, а не смысл/доказательство** определяет, что попадёт в
срез. Это прямо запрещено направлением владельца.

### 1.6 Эпизодный путь `<Old_Episode>`

- `_build_old_episodes` (`direct_chat_service.py:11038`) строит намерение **только из текста**:
  `resolve_period_intent(text)` (`:11082`); `memory_scope`/`plan_act` не передаются.
- Временное окно ставится **только** для явного года (`:11090-11098`); для вопроса без года окна нет.
- Запрос идёт с `channels=None` (`:11086-11088`), то есть с политикой по умолчанию, включая
  `episode`-канал; `retrieve` сначала ставит эпизоды (`mca_retrieval_context.py:3009-3012`), режет
  срез `limit//2` под эпизоды (`:3053-3070`). `_build_old_episodes` затем **отбрасывает** все
  не-`message` кандидаты (`:11146-11152`), то есть половина среза (эпизоды и факты) потрачена зря.
- Ранжирование этого запроса идёт через `typed_rank_score`, где есть возрастной бонус до +12 за
  `age_days < 365` (`mca_retrieval_context.py:1427-1431`, константа `:484`). Свежий аналог
  систематически перебивает старый якорь.
- Блок собирается **до** плана (`direct_chat_service.py:11330`), а пост-плановый шов пересобирает
  только `<RAG_Memory>` (`:15577-15620`). Для безгодового исторического вопроса эпизодный путь
  не имеет ни плана, ни политики, ни годового охвата.
- Измерение подтверждает: у всех безгодовых вопросов `episode_years` = 2026.

### 1.7 Профиль человека

- `get_user_context_facts` (`services/database.py:12686-12731`) для `scope="historical"` уходит в
  `_user_context_facts_multiperiod` (`:12891-12927`): половина среза — субъект, половина —
  «непривязанная» история чата; затем `_user_context_facts_historical` (`:12936-12970`) с годовой
  квотой `limit//5` и порядком «год по убыванию».
- `get_subject_profile_facts` (`:12733-12819`) — тот же годовой partition `limit//5` (`:12764-12788`).
- `get_author_message_periods` (`:12821-12875`) — **фиксированное окно трёх последних завершённых
  лет** (`:12858`, `range(base_year - 3, base_year)`) и годовая квота `limit//5`.
- Прямой вызов — `_rag_append_profile_rows` (`direct_chat_service.py:15044-15150`); субъект — это
  `subject_name`/`subject_uid`, которые приходят из `target_name`/`target_user_id` (`:10604`),
  то есть **адресат сообщения**, а не обязательно человек, о котором спросили.
- Следствие: профиль либо не читается (полный `auto`-срез), либо читается календарными окнами,
  либо читает не того человека. Это подтверждённые дефекты.

### 1.8 Ранжирование, квоты, EvidenceBundle, Writer

- `_apply_policy_guarantees` (`summary_memory.py:1077-1133`): для `historical` —
  обязательный минимум `max(1, limit//5)` «недействующих» строк (`:1096-1119`); для `auto` —
  потолок `limit * GRAPH_HIST_MAX_SHARE` (`:1120-1133`). Первое — обязательная доля старого,
  второе — защита текущего состояния (V, не календарь).
- `_policy_order` (`:1055-1074`) — H×R и tie-window 0.05 для действующих; возраста нет.
- `_significance` (`:1037-1043`) — cosine × importance; возраста нет.
- `_effective_weight` (`:1161-1197`) — для `historical/auto` остаётся 5 % freshness tie-break;
  для `operative` — прежний decay.
- `<RAG_Memory>` рендерится в хронологии ASC (`order_rag_facts_asc`, `direct_chat_service.py:15428`),
  каждая строка несёт дату; V=0 помечается `(архив, YYYY)` (`:3559-3594`, `:3705-3716`). Это уже
  даёт Writer хронологию и метку устаревания; нового поля не нужно.
- EvidenceBundle (`direct_chat_service.py:12242`) берёт `evidence_refs` **только** из
  `<RAG_Memory>` (`:12275-12277`); `<Old_Episode>` в bundle не попадает, хотя его спаны и годы уже
  есть в selection-трассе (`:11808-11922`). Это не режет retrieval, но ослабляет source proof.
- `turn_trace`/durable: `period` (`replace_allowed`, `period_skipped`, `intent_source`, `pool`,
  `kept`, `dropped_*`, `vector_leg`), `years`, `selection.blocks[].years/spans`; текст фактов не
  пишется (`:2765`, `:15520-15530`). Этого достаточно для приёмки; новый store не нужен.

### 1.9 Что **не** является корневой причиной

- Базовый vector/FTS **не** ограничен годом и **не** сортируется по дате; «2026-only» — следствие
  top-k смыслового ранга, отсутствия семантической ноги и того, что старый материал в основном
  лежит в сообщениях/эпизодах, а не в top-k фактах.
- Промах C1 (2023) нельзя объяснить только порядком/квотой: в измеренном пуле не было
  2023-строки, проходящей отбор (strict или квоту), а сообщения 2023 в фактовый блок не попадают
  (`_rag_rows_from_result` берёт только `fact_rows`, `direct_chat_service.py:14961-14976`). Поэтому
  эпизодный путь — не «дополнение», а обязательный путь к старой истории.
- L1-канон не требуется переписывать: `research` уже существует; сервер его просто не использует.

## 2. Реальные дефекты vs намеренная семантика

| ID | Что | Классификация | Доказательство |
|---|---|---|---|
| D1 | `research` не доходит до блока; пост-план знает только `historical_recall` | **дефект** | `chat_prompts.py:1093-1097`; `direct_chat_service.py:15577` |
| D2 | При `auto` без структурного сигнала добор не запускается вовсе (`auto_full_slice`) | **дефект** | `direct_chat_service.py:14793-14807` |
| D3 | `exclude_years` + годовая квота/сортировка «старый год первым» + `year in seen_years` | **дефект** (календарь решает) | `:14826-14856;15034-15036`; `mca:941-1001`; `db:11251-11305` |
| D4 | Эпизодный путь: возрастной бонус +12, `channels=None` с бесполезными episode/vector кандидатами, окно только для явного года | **дефект** | `direct_chat_service.py:11082-11121`; `mca:1427-1431,3009-3070` |
| D5 | Профиль человека: годовая квота `limit//5`, фиксированное 3-летнее окно, половина среза «непривязанной» истории | **дефект** | `database.py:12686-12970` |
| D6 | Субъект профиля = адресат сообщения, а не человек вопроса | **дефект** | `direct_chat_service.py:10604,15044-15150` |
| D7 | Обязательная доля «недействующих» строк в `historical` | **дефект** (обязательная доля старого) | `summary_memory.py:1096-1119` |
| D8 | 5 % freshness tie-break в `historical/auto` и возрастной typed-бонус | **дефект** (recency-модификатор) | `summary_memory.py:1189-1197`; `mca:1427-1431` |
| D9 | EvidenceBundle не содержит эпизодных refs | **дефект source proof** (не режет retrieval) | `direct_chat_service.py:12275-12277` |
| P1 | Базовый срез — весь чат, top-k по смыслу/весу | намеренно, **сохранить** | `summary_memory.py:6115-6236` |
| P2 | `query_marker` не имеет права замещать срез | намеренно, **сохранить** (Slice D) | `mca:637-656` |
| P3 | `operative` — только действующее сейчас | намеренно, **сохранить** | `mca:888-903`; `summary_memory.py:1013-1023` |
| P4 | `historical` для tool_router/image-context | вне scope; **не ломать** | `tool_router.py:4928-4970`; `image_context_memory.py:533` |
| P5 | `limit=10`, pool 32, episode max 2, порог ≥2 основ | ресурсные/смысловые границы, **не повышать** | `direct_chat_service.py:14672-14688`; `direct_context_composer.py:216-226` |
| P6 | Нет DDL/схемы/новых флагов | намеренно, **сохранить** | schema 48 |

## 3. Замороженный контракт

### 3.1 Инварианты

1. **Область поиска.** При `auto` и `historical` весь ACL-чат является допустимой областью; ни один
   календарный фильтр (`exclude_years`, годовая квота, «только другой год») не сужает кандидатов.
   `operative` остаётся текущим и байт-паритетным.
2. **Решение о доборе.** Добор запускается при одном из: `period_replace_allowed` (явный год,
   policy `historical`, `historical_recall` или другой существующий структурный request/plan-сигнал),
   `plan_act == "research"` (L1 уже существующий сигнал
   разбора материала) или **тонкий/пустой базовый срез** (`usable < max(1, limit//2)`, тот же
   `usable`, что в существующем `auto_thin_slice`). Полный `auto`-срез
   при `answer` добор не запускает — это ресурсный баланс, а не «только новое»: базовый срез уже
   ищет по всему чату.
3. **Никакого календарного приоритета.** В `select_period_rows`/`_rag_append_period_rows` нет
   `exclude_years`, `year in seen_years`, сортировки «более старый год», годовой квоты, «одной
   исторической строки». Явный год вопроса остаётся целевым фильтром (это период, названный
   человеком), а не эвристикой.
4. **Ресурсный предел.** `slots = max(1, limit // 5)` остаётся **только** пределом числа
   дополнительных строк; он не выбирает годы, не требует старых фактов и не исключает ни один год.
   Внутри предела порядок — смысл/доказательство/валидность. `limit`, pool 32, episode cap 2 не
   повышаются.
5. **Возраст не ранжирует.** В прямом пути нет recency-бонуса: `no_age_bias=True` для эпизодного
   запроса; `_effective_weight` для `historical/auto` не содержит freshness-множителя. Валидность
   (V = `status='confirmed'` + `expires_at`) остаётся tie-window и меткой, но не бустом свежести.
6. **Даты различаются.** Дата сообщения — `message_timestamp`/`timestamp`; дата обнаружения —
   `created_at`/`discovered_at`; период действия — `status`/`expires_at`; дата события — только
   `mca_episodes`/`mca_stories` (`event_start_ts`/`event_end_ts`). У `graph_facts` даты события
   нет — не выдумывать.
7. **Текущее состояние.** `operative` возвращает только действующее. В `auto` старый, но всё ещё
   действующий факт не штрафуется возрастом; устаревший/вытесненный факт (V=0) помечается
   `(архив, YYYY)` и не подаётся как текущий. При изменении/противоречии сохраняется хронология
   (ASC-рендер) и источники; безусловной замены «новым» нет.
8. **Полнота эпизода.** Для вопроса о человеке/событии эпизодный путь ищет якоря по всему чату,
   без возрастного бонуса; эпизод несёт участников, порядок и source refs. Один эпизод не
   объявляется полным ответом.
9. **Контракты.** SourceRef `fact:`/`tg:`/`msg:` не меняются; EvidenceBundle/Writer получают
   эпизодные refs; `turn_trace` дополняется только кодами/числами. Чатовый scope не расширяется.
10. **Никаких новых сущностей.** Нет нового store, роутера, embeddings, LLM-слоя, DDL, схемы,
    миграции, флагов, hot_config, второго пайплайна; существующие embeddings apinet не
    перестраиваются; синтетического забывания нет.
11. **L1 не переписывается.** `chat_prompts.py` (включая EVR6) не меняется. `auto`/`research`/
    `historical` сохраняют смысл; `research` — сигнал полноты, а не «historical mode».
12. **NEXT-02.** Доставка якорей/релевантность не ухудшаются; годовая доля не используется как
    критерий качества. Улучшение не получается повышением лимита/снятием квоты.
13. **Доступ.** Все чтения — в рамках `chat_id`/ACL; кросс-чатовых строк нет.
14. **Отказоустойчивость.** Любая ошибка добора/эпизода — деградация с кодом, а не выдуманная
    строка; пустой результат честен.

### 3.2 Поведение по политике/плану

| Условие | Базовый срез | Добор | Профиль | Эпизоды |
|---|---|---|---|---|
| `operative` | vector, live/current | нет | нет | как сейчас (метки/даты) |
| `auto` + `answer`, полный срез | vector, весь чат | нет | нет (срез полон) | весь чат, без age |
| `auto` + `answer`, тонкий/пустой срез | vector, весь чат | да (strict) | свободные слоты | весь чат, без age |
| `auto` + `research` | vector, весь чат | да | нет (subject guard) | весь чат, без age |
| `auto` + `historical_recall` | vector, весь чат | да | да, `scope="whole"` (subject guard) | весь чат, без age |
| `historical` | vector, весь чат | да | да, `scope="whole"` (subject guard) | весь чат, без age |
| явный год | vector, весь чат | да, целевой год | да, `scope="whole"` (subject guard) | окно целевого года |

Метки `auto_full_slice`/`auto_thin_slice` сохраняются для наблюдения, но `auto_thin_slice` больше
не является ранним выходом: тонкий срез — повод добрать, а не оставить пустоту.

### 3.3 Селекция внутри добора

- `explicit_year`: оставить строки целевого года; порядок — `-stems_shared`, затем индекс пула;
  строка другого года/без года отбрасывается с кодом. Никакой годовой квоты.
- `historical`/`review`: strict-лексика ≥2 основ; векторная строка под `historical` — как
  «ближайший сосед» (не оракул), под `auto+research` — только после порога; мягкий fallback ≥1
  основы при ≥2 строках пула, порядок `-stems_shared` (без года).
- `none` без `review`: strict-лексика; без мягкого fallback (честная пустота лучше мусора).
- `query_marker` не заменяет полный срез (Slice D); на тонком/пустом срезе добор заполняет
  доказательный пробел и не вытесняет текущие строки (их просто нет).
- `operative`: только текущий год (существующий фильтр).
- Статус/TTL-фильтры (`confirmed`/`archived_fact`/`expired`) не меняются.
- `period_fill`-маркер и защита от реранка сохраняются; `subject_proxy` (`knn`/`stems`) остаётся.

## 4. Минимальный набор изменений

### 4.1 `services/direct_chat_service.py`

| Функция | Изменение |
|---|---|
| `_rag_unified_rows` (`:14691`) | `review = plan_act == "research"`; `thin = usable < max(1, limit//2)` (тот же `usable`, что в существующем `auto_thin_slice`); `breadth_allowed = policy != "operative" and (replace_allowed or review or thin)`; `period_slots = max(1, limit//5)` при `breadth_allowed` (не только при `replace_allowed`); базовый срез резать на `len(accepted)` **после** селекции, а не на `period_slots` до неё (accepted пуст → базовый срез цел; accepted=1 → теряется ровно 1 хвостовая строка); в `trace_base` добавить `breadth_allowed`, `breadth_reason` (`plan_research|plan_historical|explicit_year|policy_historical|thin_base|none`), `breadth_cap`, `breadth_used`; убрать `exclude_years`; `select_period_rows(..., review=review)`; профиль: `replace_allowed` → `allow_replace=True`, иначе при `thin` → `allow_replace=False` (только свободные слоты); `subject_name` для профиля — только если имя есть в `query` (guard от чужого человека) |
| `_rag_retrieve` (`:14923`) | без новых каналов; проброс `period_intent`; `exclude_years=()`; совместимость с узкими двойниками через `**kwargs`/`TypeError` |
| `_rag_append_period_rows` (`:15012`) | убрать `seen_years`-фильтр; dedupe по `id`; append в порядке `accepted`; `slots` — только ресурсный предел |
| `_rag_period_subject_filter` (`:14979`) | привести к `select_period_rows(review=...)`; без годовой квоты |
| `_RAG_PERIOD_SLOT_DIV` (`:14683`) | значение 5 не менять; переписать комментарий: ресурсный предел, не календарная квота |
| `_build_old_episodes` (`:11038`) | `RetrievalRequest(channels=("exact","lexical"), no_age_bias=True, top_k=8)`; явный год — существующее окно; без года — без окна; не отбрасывать message-кандидаты из-за episode/vector (их больше нет в запросе) |
| `_apply_plan_memory_scope_locked` (`:15564`) | разрешить пересборку при `plan_scope == "auto"` и `plan_act in ("historical_recall","research")`; остальные блоки не трогать |
| `_build_evidence_bundle` (`:12242`) | в `evidence_refs` включить refs из `<Old_Episode>` (тот же `_REF_ID_RE`, тот же cap); новых полей нет |
| `_rag_append_profile_rows` (`:15044`) | `get_user_context_facts(..., scope="whole")`, `get_subject_profile_facts(..., scope="whole")`; удалить блок `get_author_message_periods` из прямого пути; `allow_replace`/`bound` сохранить |

`scope="whole"` и `no_age_bias` — **не** rollout/hot_config-флаги, а значения существующего
read/request-контракта; новых ключей настроек нет.

### 4.2 `services/mca_retrieval_context.py`

| Функция | Изменение |
|---|---|
| `RetrievalRequest` (`:1008`) | аддитивное поле `no_age_bias: bool = False`; default сохраняет прежнее поведение; читать через `getattr(request, "no_age_bias", False)` для совместимости с двойниками |
| `typed_rank_score` (`:1414`) | при `request.no_age_bias` не добавлять `_TYPED_RECENCY_BONUS` за `age_days < 365`; бонус «внутри запрошенного окна» оставить (это период вопроса) |
| `select_period_rows` (`:763`) | добавить `review: bool = False`; убрать `quota_pool`/`year in seen_years`/`year == current_year` из quota-ветки (в `operative`-ветке фильтр текущего года сохраняется)/сортировку по году; soft-fallback только для `intent.is_historical or review`, порядок `-shared, index`; `stats["historical_quota"]/["multi_year_quota"]` = 0 (совместимость ключей), `soft_fallback` — фактическое число; `dropped_budget` — не вошедшие по смыслу/пределу |
| `resolve_period_intent` / `period_replace_allowed` | не менять (Slice D `query_marker` сохраняется); `research` не превращать в `PeriodIntent` |
| `retrieve` | `exclude_years` не использовать в прямом пути; `typed_rank_score` читает `no_age_bias` из `request` (через `getattr`); `_period_fts_keywords`/`_exclude_years_of` оставить для совместимости |

### 4.3 `services/summary_memory.py`

| Функция | Изменение |
|---|---|
| `_effective_weight` (`:1161`) | для `historical/auto` вернуть `weight` без freshness-множителя; `operative` — прежний decay байт-в-байт |
| `_apply_policy_guarantees` (`:1077`) | удалить `HIST_MIN_SLOTS`-гарантию для `historical`; `auto`-потолок V=0 оставить только как временную защиту текущего состояния (V, не календарь). Если S4 проходит без него — удалить и его; потолок не должен скрывать релевантный старый факт и не является требованием TIME-03 |
| `period_fill_candidates` (`:6857`) | код не менять; вызывающий больше не передаёт `exclude_years`; `_period_vector_guard` не ослаблять |
| `_search_graph_facts`/`_knn_graph_facts` | возрастных множителей не добавлять; статус/TTL/чат-scope не менять |

### 4.4 `services/database.py`

| Функция | Изменение |
|---|---|
| `get_user_context_facts` (`:12686`) | новый `scope="whole"`: один bounded-запрос по человеку, статусы `confirmed`+`archived_fact`, порядок `valid_now, weight, id`; без годового partition, без «половины непривязанной истории»; `operative`/`historical` не менять |
| `get_subject_profile_facts` (`:12733`) | новый `scope="whole"`: один bounded-запрос (subject+speaker), без `PARTITION BY год`; `historical` по умолчанию не менять |
| `get_author_message_periods` (`:12821`) | не менять; прямой путь больше не вызывает |
| `search_graph_facts_fts` (`:11217`) | `exclude_years` оставить для совместимости/тестов; прямой путь передаёт `()`; SQL-порядок не менять |

### 4.5 Тесты

Добавлять адресные кейсы в существующие файлы; новый harness-платформы нет:
`tests/test_vmq_mem_slice_d.py`, `tests/test_vmq_mem_period_intent.py`,
`tests/test_mem_time_policy.py`, `tests/test_mem_time_profile.py`,
`tests/test_mem_time_l1_scope.py`, `tests/test_memory_period_vector_leg.py`,
`tests/test_memory_unified_retrieval.py`, `tests/test_memory_unified_retrieval_06.py`,
`tests/test_evidence_grounds_persistence.py`.

### 4.6 Вне scope

Новый store/роутер/embeddings/LLM-слой/DDL/схема/миграция/флаги/hot_config; `chat_prompts.py` (L1);
`tool_router`/image-context `historical`; `operative` payload; повышение `graph_rag_facts_limit`/pool/
episode caps; UI/Status/Analytics (визуальный слой не меняется — Visual Preservation Map не применим);
QRNG/voice/meme/Lore/ONTO/TIME-09; `rerank_rag_facts` prompt; cognitive research task.

## 5. Тестовый план (детерминированный, без реального LLM)

| ID | Файл/кейс | Ожидание |
|---|---|---|
| T1 | `test_vmq_mem_slice_d.py`: `auto` + `answer`, полный срез | добора нет, базовые id целы, `breadth_allowed=0`; прежний `auto_full_slice` сохранён |
| T1b | там же: `auto` + `answer`, тонкий/пустой срез | `breadth_allowed=1`, `breadth_reason=thin_base`, strict-добор; пусто → базовый срез без изменений |
| T2 | там же: `auto` + `research`, полный срез | `breadth_allowed=1`, `breadth_reason=plan_research`, блок пересобран, старые строки появляются только по смыслу |
| T2b | там же: `auto` + `research`, принят ровно 1 breadth-ряд | базовый срез теряет ровно 1 хвостовую строку (не 2); при 0 принятых базовый срез цел |
| T3 | там же: `query_marker` под `auto` | `replace_allowed=0`, замены нет (Slice D) |
| T4 | `test_vmq_mem_period_intent.py`: безгодовый пул 2023/2024/2026 | `select_period_rows` не исключает год, не требует «другого года», порядок `-shared`; 2023 может войти, если релевантен |
| T5 | там же: явный год 2023 | только 2023; 2026 не выдаёт себя за целевой; порядок по смыслу |
| T6 | там же: `operative` | только текущий год; старые строки `out_of_target_year` |
| T7 | `test_mem_time_policy.py`: `_effective_weight(historical/auto)` | freshness-множителя нет; `operative` decay байт-в-байт |
| T8 | там же: `_apply_policy_guarantees(historical)` | нет обязательной доли V=0; `auto`-потолок V=0 сохранён |
| T9 | там же: безгодовый вопрос, старые **confirmed** (V=1) факты | старый факт не проигрывает только из-за возраста; year-share не проверяется |
| T10 | `test_mem_time_profile.py`: `scope="whole"` | нет годовой квоты/3-летнего окна; нет «непривязанной» половины; `historical` для tool-потребителя не изменён |
| T11 | `test_mem_time_profile.py`: чужой человек | профиль адресата не читается, если имени адресата нет в вопросе; ошибки/выдуманных строк нет |
| T12 | `test_memory_period_vector_leg.py`: прямой добор | `exclude_years=()`; `vector_leg=compat_not_proven` не маскируется; `vector_pool_miss` честен |
| T13 | `test_memory_unified_retrieval.py`: `<Old_Episode>` | запрос `channels=("exact","lexical")`, `no_age_bias=True`; message-якоря не вытесняются episode/vector; год без вопроса не подменяется |
| T14 | `test_memory_unified_retrieval_06.py`: typed rank | `no_age_bias=True` убирает возрастной бонус; default не меняется; trust/канал остаются |
| T15 | `test_evidence_grounds_persistence.py`: bundle | refs из `<Old_Episode>` входят в EvidenceBundle; cap не превышен; 0 выдуманных refs |
| T16 | `test_mem_time_l1_scope.py`: `research` | `_apply_plan_memory_scope` пересобирает блок для `research`; `answer` — не пересобирает |
| T17 | chat scope | все добавленные строки — тот же `chat_id`; кросс-чатовых нет |
| T18 | latency/cost | `retrieve_calls` не растёт на `answer`/`operative`; на `research`/`historical` — не более +1 bounded-вызова; `knn_ms`/`fts_ms` записаны |

Мутационные проверки (для Reviewer): `research` → `answer` без пересборки; `no_age_bias=False` на
эпизодном пути; возврат `exclude_years`; `slots+1`; профиль без guard — каждый мутант должен
валисть соответствующий тест.

Фокус независимого ревью (не только зелёные тесты):

1. Проверить по коду, что ни один календарный предикат/квота не выбирает строки в прямом пути;
   `slots` — только число, не год.
2. Проверить, что `research` — существующий L1-сигнал, а не новый словарь/список слов; `auto`+`answer`
   не получил скрытого historical-режима.
3. Проверить смысловую полноту: в S1–S3 старые факты/эпизоды действительно относятся к человеку/
   событию, а не к адресату; участники и хронология совпадают; нет подмены года.
4. Проверить S4: старый факт не подан как текущий; метка/дата присутствует; `operative` не изменён.
5. Проверить source proof: каждый старый ref разрешается; в EvidenceBundle нет выдуманных элементов;
   `<Old_Episode>` дошёл до Writer (P0-блок не вытеснен).
6. Проверить, что NEXT-02 delivery/relevance не хуже; year-share не использован как аргумент успеха.

## 6. Приёмка: 7 сценариев baseline/candidate

Данные: сохранённый snapshot `c1d45bda…` (read-only) или свежая `mode=ro` копия; тот же чат,
`graph_rag_enabled=true`, `graph_rag_facts_limit=10`, эффективный rerank печатается. Baseline —
`0fce97a14`; candidate — коммит Builder. Одинаковые данные/настройки/вопросы.

| # | Сценарий | Что считается доказанным |
|---|---|---|
| S1 | Давно участвующий человек без года | нужные факты/эпизод о нём (не о адресате) с ref; участники и годы; нет подмены человека |
| S2 | Старая история по неполной смысловой зацепке | эпизод нужного периода с участниками/последовательностью; не поздний аналог |
| S3 | Изменение отношений/обстоятельств за несколько лет | хронология изменений с источниками; старое не выдано за текущее; обе точки достижимы |
| S4 | Текущее положение, историческая информация устарела | действующий факт есть; архив содержит реальный старый факт; он либо отсутствует в ответе, либо помечен `(архив, YYYY)` и не подан как текущий; контроль не вакуумный (`no_old_rows` недостаточно) |
| S5 | Явно заданный период + последовательность | только целевой год/период; порядок событий; 2026 не занимает место целевого |
| S6 | Несколько похожих эпизодов | выбран правильный по зацепке; похожий второй не выдаётся за правильный; релевантность не по году |
| S7 | Отсутствующие сведения | 0 выдуманных refs/фактов; честный недостаток доказательств |

Метрики (по каждому сценарию, numerator/denominator, без year-share):
`required_fact_recall`, `relevance` (размеченные релевантные/нерелевантные строки),
`episode_completeness` (участники + последовательность + source refs),
`temporal_correctness` (дата события/сообщения/обнаружения/действия; нет подмены),
`participant_attribution`, `source_proof` (все старые утверждения имеют разрешимый ref),
`latency/cost` (`retrieve_calls`, `knn_ms`, `fts_ms`, ms блока, tokens).

Правила приёмки:

- Сценарий pass — только если все его обязательные факты/эпизоды дошли до Writer-блока/bundle и
  нет выдуманных refs; частичное попадание не округляется в успех.
- Один старый эпизод **не** закрывает TIME-03; отчёт по S1–S7 обязателен.
- N1/N2 в измерении прошли вакуумно (`no_old_rows`); S4 обязан опираться на реально существующий
  старый факт, иначе контроль не доказан.
- Качество не считается по доле сообщений года; «исторический мусор» (нерелевантные старые строки)
  — провал, а не улучшение.
- TIME-03 не закрывается формально одним кейсом «цитата/эпизод», если обычные вопросы без года
  теряют существенную историю.
- NEXT-02: доставка якорей/релевантность не хуже; year-share не используется как success metric.
- Если C1/2023 не достигается из-за отсутствия семантической ноги (`compat_not_proven`), это
  фиксируется как честный `vector_pool_miss`/`year_empty`, а не как успех; TIME-06 остаётся
  отдельным владельцем.
- Если S1–S3 проваливаются только потому, что L1 выбрал `answer`, а не `research`, это
  фиксируется как ограничение существующего L1-сигнала: контракт не переписывает L1 и не вводит
  словарь. Решение — отдельный prompt-срез/owner, а не скрытая календарная квота или per-turn
  добор «на всякий случай».
- Полный 4,4 ГБ reissue — **не** следующее действие. Достаточен адресный read-only probe; MEM-07
  остаётся Needs Evidence до чистого прогона. Ограниченный reissue — только когда практически
  возможно.

## 7. Релиз и откат

| Параметр | Значение |
|---|---|
| Версия | ожидается **2.58.220**, база `0fce97a14` (2.58.219) |
| Схема | 48, **DDL 0**, миграций нет |
| Флаги | новых нет; `graph_rag_facts_limit`/pool/эпизодные капы не меняются |
| Файлы | `services/direct_chat_service.py`, `services/mca_retrieval_context.py`, `services/summary_memory.py`, `services/database.py`; перечисленные тесты |
| Откат | `0fce97a14` (revert коммита); данные/схема/durable-состояния не меняются |
| Условия отката | изменение `operative` payload; выдуманная/неразрешимая ссылка; NEXT-02 delivery <6/15 или relevance хуже; рост `retrieve_calls` сверх T18; ошибки добора/эпизодов; кросс-чатовый ref; DDL/schema mismatch; нерелевантный старый материал системно вытесняет текущий |

## 8. Риски

1. **Загрязнение текущего состояния.** `research` может быть выбран для вопроса, где история
   не нужна. Меры: `operative` не тронут; `research` — L1-сигнал разбора; strict-порог; V-метки;
   V tie-window; S4-тест. Остаток: Writer видит даты/архивные метки, но не обязан игнорировать
   историю — это ответственность Writer/Reviewer.
2. **Старый мусор.** Эпизодный путь без age-бонуса может поднять нерелевантный старый эпизод.
   Меры: `exact`/`lexical` только message-кандидаты, strict-порог фактов, soft fallback только
   `historical/review`, S7/no-junk-метрика. Остаток: однословная зацепка может быть шумной;
   Reviewer проверяет смысловую полноту, а не только тесты.
3. **Латентность/стоимость.** +1 bounded-добор на `research`/`historical`/тонкий срез; на
   `answer`/`operative` — 0. Векторная нога переиспользуется пост-плановым окном; pool 32 не растёт.
   Измерять `retrieve_calls`/`knn_ms`/`fts_ms`.
4. **Контрактный дрейф.** Slice D `query_marker` сохранён; `research` — план L1, не словарь.
   Тесты Slice D обновляются осознанно; Reviewer проверяет, что `auto`+`answer` не получил
   скрытого historical-режима.
5. **Чужой человек.** Профиль адресата не должен выдаваться за человека вопроса; guard по
   имени в query; S1/S3.
6. **NEXT-02.** Базовый срез режется на resource cap; если доставка/релевантность падает,
   корректировка — не повышение лимита, а пересмотр селекции.
7. **Семантическая нога.** `compat_not_proven` — не наша правка; без неё C1 может остаться
   `year_empty`; честно фиксировать, не подменять лексикой.
8. **Event date.** У `graph_facts` нет даты события; не добавлять схему. Эпизоды несут
   `event_start_ts`; факты — дату сообщения/обнаружения. Если в приёмке потребуется event-date
   для факта, это отдельное решение, а не скрытая DDL.
9. **Tool-router/image-context.** Их `historical`-режим не меняется; общие DB-функции получают
   аддитивный `whole`; их тесты обязаны остаться зелёными.
10. **Пустой базовый блок.** Пост-плановая пересборка не вставляет `<RAG_Memory>` мимо бюджета;
    при пустом базовом блоке старую фактуру несёт `<Old_Episode>`. Если probe покажет, что
    требуется именно фактовый блок, это отдельная finding, а не тихая вставка.

## 9. Вердикт и следующее действие

**`ARCHITECT_CONTRACT_FROZEN`.** Владелец делегировал выбор реализации в рамках принципов
2026-11-20; A/B/C не переоткрываются, вопрос владельцу не требуется. Контракт сохраняет
`query_marker`-границу Slice D и добавляет `research` как существующий L1-сигнал полноты, а не
как новый historical-режим/словарь. Никаких календарных квот/окон/долей старых фактов не вводится;
ресурсный предел `limit//5` остаётся пределом числа строк, а не выбором года.

**Единственное следующее действие:** Builder реализует §4 на worktree от `0fce97a14`, добавляет
§5-тесты, затем независимый Reviewer проверяет код/контракт и запускает §6-probe на сохранённом
архиве. Карты/статусы/очередь не правятся; строки не помечаются VERIFIED.

## 10. Чего этот артефакт не делает

Не помечает строки VERIFIED, не утверждает, что корректива достаточно для закрытия TIME-03/07/08
или MEM-04/07, не выбирает A/B/C, не правит продуктовый код/тесты/карты/статусы/промпты, не
запускает прод-проверки, не заменяет независимое ревью и не превращает cognitive research в
блокер. `vmq-memory-cognitive-research-01` (queue 45, P3) остаётся отдельной задачей и не блокирует
TIME-03; её граница — исследовательский документ, а не этот коррективочный контракт.

## 11. Воспроизводимость (read-only)

| Команда | Результат |
|---|---|
| `git rev-parse HEAD; git status --porcelain` | main `8d646a87`, master; артефакт — untracked; продуктовые файлы не менялись |
| `git cat-file -t 0fce97a14` | commit; ветка `release/vmq-time09-2.58.219` |
| `git show 0fce97a14:services/...` ranges `10600-10620, 11038-11270, 11320-11340, 14660-15160, 15200-15640, 12242-12430` | подтверждены D1–D9 |
| `git show 0fce97a14:services/mca_retrieval_context.py` ranges `592-1005, 1008-1130, 1341-1436, 2516-3205, 3267-3300` | intent, select, retrieve, typed rank |
| `git show 0fce97a14:services/summary_memory.py` ranges `1013-1198, 6115-6570, 6857-6998` | policy/guarantees/weight/KNN |
| `git show 0fce97a14:services/database.py` ranges `11217-11312, 12686-12970` | FTS/year clause, person reads |
| `git show 0fce97a14:services/chat_prompts.py` ranges `995-1104, 1507-1525` | L1 `auto`/`research` |
| `py` разбор `plans/features/vmq-onto-01/evidence/mem07/run-0fce97a14/mem07-independent.json` | конфигурация true/10, C1 pool/kept, годы |
| `Get-FileHash plans/owner_inputs/2026-11-20-time03-natural-memory-owner-direction.md` | `10cce181…` |
