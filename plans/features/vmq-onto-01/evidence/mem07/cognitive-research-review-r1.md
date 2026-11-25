# Review r1 — vmq-memory-cognitive-research-01 (PF-MEM07-01)

Reviewer session: `ses_def02c144ffetpD4NqowjGEfo7`
Reviewed: 2026-11-25 (+12:00)
Role: Reviewer (subagent), read-only; единственная запись — этот файл.

```json
{
  "review": "cognitive-research-review-r1",
  "task_id": "vmq-memory-cognitive-research-01",
  "artifact": "plans/features/vmq-onto-01/evidence/mem07/cognitive-memory-research.md",
  "artifact_sha256": "a28e982121feb3db6d179839f63cc6fc221b289c10ca9352edf80763859532cf",
  "artifact_bytes": 58206,
  "artifact_sha_recomputed": true,
  "verdict": "APPROVED",
  "rows_covered": ["RSCH-01", "RSCH-02", "RSCH-03", "RSCH-04", "RSCH-05", "RSCH-06", "RSCH-07"],
  "rows_total": 7,
  "blocking_findings": [],
  "nonblocking_findings": ["NB-1", "NB-2", "NB-3", "NB-4", "NB-5", "NB-6", "NB-7"],
  "code_grounding_baseline": ["26b8880c (2.58.222, stated code_read_at)", "5621bda8d (2.58.244, production line)"],
  "repo_head_at_review": "edd120c68",
  "references_verified": [
    "arXiv 2512.12818 (Hindsight)",
    "arXiv 2601.02163 (EverMemOS)",
    "arXiv 2604.16839 (HeLa-Mem)",
    "arXiv 2605.16045 (RecMem)",
    "arXiv 2502.12110 (A-MEM)",
    "arXiv 2501.13956 (Zep/Graphiti)",
    "ACL 2026 demo/long/findings landing pages x4",
    "NeurIPS 2025 A-MEM landing page",
    "PMLR v267 HippoRAG 2 landing page"
  ],
  "references_unverifiable": [
    "CCN 2025 abstract PDF (host 2025.ccneuro.org did not resolve from the review environment)",
    "Penfield Labs LoCoMo audit and Tenure article (pages reachable, content not independently audited)",
    "GitHub repos and vendor blogs (not fetched; the document itself labels them as mechanics-only)"
  ],
  "constraints_respected": {
    "no_new_store_index_embeddings_llm": true,
    "apinet_not_restructured": true,
    "no_synthetic_forgetting": true,
    "nonblocking_no_new_epic_queue_gate": true,
    "cost_and_metric_per_improvement": true
  },
  "reviewer_session": "ses_def02c144ffetpD4NqowjGEfo7"
}
```

## 1. Что проверено и как

Артефакт прочитан целиком (377 строк), sha256 пересчитан локально и совпал с
заявленным в 7 строках карты: `a28e9821…95 32cf`, 58 206 байт.

Код сверялся на двух ревизиях: `26b8880c` (2.58.222 — то, что документ сам
объявляет как `code_read_at`) и `5621bda8d` (2.58.244 — текущая production-линия
на момент ревью). `APP_VERSION` на `5621bda8d` = `2.58.244`; коммит релиза
TIME-03 `d03027b1` существует и является docs-коммитом 2.58.220. Это
подтверждает хронологию в §1/JSON документа (`released in 2.58.220 @ d03027b1`).

Метод: `git show <sha>:services/<file>` в изолированный probe-каталог,
чтение целевых участков кода, `git grep`-сверка символов. Production не
трогался, БД не читалась, retrieval не запускался — соответствие заявленному
статусу «static/engineering tier, live_required=false».

## 2. Оценка по строкам карты

### RSCH-01 — сравнение систем (Hindsight, EverMemOS, HeLa-Mem, A-MEM, Graphiti, RecMem + эпизодическая память 2025–26)

СООТВЕТСТВУЕТ. §2 даёт таблицу по 8 системам (6 обязательных + EM-LLM и
HippoRAG 2 как смежные) с разложением «механизм / данные и индексы / обновление /
temporal + provenance / стоимость / применимость к нам / доказательность».
Для каждой системы указано, что именно предлагается и чем она отличается от
нашей архитектуры; §3.3 отдельно фиксирует, что не копируется и почему.

Доказательность чисел разведена честно: §2 и §6.1 прямо говорят, что бенчмарки
не воспроизводились, а vendor-источники используются только для механики.
Проверка выборки чисел (см. §4 ниже) показала, что числа не выдуманы — они
присутствуют в первоисточниках.

### RSCH-02 — явная привязка к существующим механизмам

СООТВЕТСТВУЕТ по существу. §3.1 — таблица «возможность → где в коде → чего не
хватает» с покрытием: единый retrieval (`retrieve`, `_DEFAULT_CHANNELS`,
`resolve_channels`), эпизоды (`mca_episodes`/`mca_stories`, `_episode_candidates`,
`_build_old_episodes`), провенанс (`fact:`/`tg:`/`msg:`, `mca_evidence_links`,
`evidence_independent_count`, `classify_fact_provenance`), типизированные факты,
FTS/вектор, community layer, значимость, политика охвата. §3.4 — словарь
терминологических соответствий (MemCell ≈ story+claims+participants+event_ts и т.д.).

Замечание NB-5: имена `SourceRef`, `GraphRAG`, `VMQ` как термины в документе
почти не используются — сопоставление идёт по механизмам и файлам. Для
инженерного чтения этого достаточно, но формально «явное» соответствие держится
на механике, а не на названиях из карты.

### RSCH-03 — только подтверждённые разрывы

СООТВЕТСТВУЕТ с оговоркой NB-1. Четыре из пяти разрывов проверены по коду и
подтверждены на `5621bda8d` (см. §3). Пятый («stored episodes не используются в
прямом memory-пути вовсе») был верен на `26b8880c`, но перестал быть верным
после RC7 (2.58.243/244). Неизмеренные величины не выданы за факт: §5.1
перечисляет их отдельно, а «оценка» помечена как оценка.

### RSCH-04 — минимальное улучшение + стоимость + метрика для каждого разрыва

СООТВЕТСТВУЕТ. MI-1/MI-2/MI-3 в §4: механизм, ожидаемый эффект, стоимость
(+1 bounded проход, +N символов), риски и меры, метрики (`episode_completeness`,
`required_fact_recall`, `wrong_period_rate`, `participant_attribution`,
`source_proof`, `irrelevant_rate`, latency/tokens) и §4.4 — общий протокол
измерения с baseline/candidate и запретом year-share. Для каждого MI указано,
что числа измеряются, а не предполагаются.

### RSCH-05 — документ опубликован по запланированному пути

СООТВЕТСТВУЕТ. Файл на месте, sha256 совпадает с картой, размер 58 206 байт.
Формально «короткий» документ длиннее ожидаемого (377 строк с плотными
таблицами), но структурно это один engineering document без дублирующих отчётов.

### RSCH-06 — ограничения соблюдены

СООТВЕТСТВУЕТ. Ни одно предложение не требует нового хранилища, индекса,
эмбеддингов или LLM-слоя: MI-1/2/3 работают на существующих таблицах и связях,
«без DDL, без новых эмбеддингов, без новых LLM-вызовов, без новых флагов в
первом шаге». apinet не перестраивается (в документе он вообще не предлагается
к изменению). Синтетическое забывание отклонено явно (§1 п.7, §3.3), а MI-3
поставлен под измерительное условие покрытия `supersedes` с запретом
«дорисовывать связи».

### RSCH-07 — неблокирующий характер

СООТВЕТСТВУЕТ. Документ прямо фиксирует: TIME-03 закрыт с backlog, строки VMQ не
повышаются, MI — кандидаты в существующую очередь, приоритет определяет
Orchestrator. Новых эпиков, очередей и гейтов не введено; §5.2 формулирует
follow-up предложения «через существующую очередь».

## 3. Сверка утверждений о нашем коде

Проверено на `5621bda8d` (в скобках — где смотрел):

| Утверждение документа | Проверка | Итог |
|---|---|---|
| Единый `retrieve` с каналами exact/entity/lexical/vector/reply_graph/episode/community | `mca_retrieval_context.py:461` `_DEFAULT_CHANNELS`, `:1405` community только для thematic | Подтверждено (см. NB-2 про `subject`/`recent`) |
| Эпизодный канал = лексическое пересечение по `topic`/`story` | `_episode_candidates`: topic +3, story +1, `top_k` срез | Подтверждено |
| Пул эпизодов ограничен 200 последними по `updated_at` | `_episode_candidates` вызывает `list_lore_stories(..., limit=200)` и `list_stories_for_retrieval(..., limit=200)`; в фасаде финальный `out[:limit]` | Подтверждено (recency-окно реально) |
| `database.list_lore_stories` — `ORDER BY updated_at DESC LIMIT ?` | `database.py:9720`, `:9732` | Подтверждено |
| `EpisodeRepository.list_stories` — `ORDER BY updated_at DESC, story_id LIMIT ?` | `mca_episodes.py:612–615` | Подтверждено |
| Прямой путь берёт message-якоря и рендерит дословный span | `_build_old_episodes`: `channels=("exact","lexical")`, `no_age_bias=True`, `compute_episode_span`, `<Old_Episode>` | Подтверждено |
| В payload прямого пути нет участников/claims/дат события | в `direct_chat_service.py` нет чтения `participants_json`/`claims_json`; рендер — строки сообщений | Подтверждено |
| Эпизодный канал «в прямом memory-пути не используется вовсе» | на `5621bda8d` есть RC7-мост: `_episode_candidates(top_k=16)` → `story_message_anchors` (cap 8) → якоря (`direct_chat_service.py:12559–12613`); на `26b8880c` моста нет | Не подтверждено на текущей линии → NB-1 |
| Нет ассоциативного расширения от якорей | в `retrieve` нет чтения `edges`/`mca_associations`; `reply_graph` — `thread_chain.collect_thread_chain` | Подтверждено |
| `typed_rank_score`: канал + trust +8 / legacy −8 / recency до +12 при <365 дней | `_TYPED_RECENCY_BONUS=12.0`, `_TYPED_TRUST_BONUS=8.0`, `_TYPED_LEGACY_PENALTY=8.0`, `age_days < 365.0` | Подтверждено |
| Возрастной бонус снимается только на эпизодном пути (`no_age_bias`) | `git grep no_age_bias`: единственный потребитель `_build_old_episodes` | Подтверждено |
| `_significance = cosine × importance` | `summary_memory.py:1041` | Подтверждено |
| `_effective_weight`: freshness удалён для historical/auto | `summary_memory.py:1145+` (decay только в operative) | Подтверждено |
| `_apply_policy_guarantees`, ресурсный `limit//5` | `summary_memory.py:1081`; `database.py:12889/12959/13091` | Подтверждено |
| Community layer: `weighted_modularity_local_moving` v1 | это `COMMUNITY_ALGORITHM` (memory_communities.py:162), не функция | Неточно → NB-3 |
| Community-кандидат — членство/имя сущности, не сводка; `provenance_backed` только proven | `_community_candidate` (preview=`entity_name`, `provenance_backed = status==proven`) | Подтверждено |
| Гейт `MCA_MEMORY_COMMUNITIES_ENABLED` — factory ON | `mca_gates.py:641` значение `True` + комментарий про постоянное ON | Подтверждено |
| `graph_facts` типизированные колонки (subject/speaker/perspective/memory_kind/scope/valid_from/valid_to/confidence_basis/status/supersedes/expires_at) | `database.py:1530–1546` + `supersedes` (Epic 60) + `expires_at` в базовой DDL | Подтверждено |
| `graph_facts_fts` FTS5 unicode61 | `database.py:2460–2462` | Подтверждено |
| `graph_facts_vec` «apinet, 3072» | vec0-таблица, dim из `EMBEDDING_DIM=3072`; apinet — провайдер эмбеддингов | Терминологическая неточность → NB-4 |
| `mca_stories` содержит `participants_json`, `claims_json`, `message_keys_json`, версии, redirects | DDL + `mca_story_versions`/`mca_story_redirects` в `mca_episodes.py` | Подтверждено |
| `participants_json` — UID-пространство, `nodes.id` не смешивать | комментарий `_community_candidate` (§6/§7.1) и хранение participants как строк | Подтверждено |
| TIME-03: `d03027b1` = 2.58.220 | коммит существует, docs-release 2.58.220 | Подтверждено |

Отдельно: предложенный MI-1 вход «участник» действительно новый — существующий
`apply_identity_prior` бустит по `subject_entity_id`/`speaker_entity_id`, но не
читает `participants_json` эпизода; `RetrievalRequest.participants` используется
только каналом `recent` под `scope='participants'`. Предложение не описывает уже
существующее поведение.

## 4. Проверка внешних источников

Что реально открывалось (HTTP 200 + совпадение темы), с оценкой чисел:

| Источник | Статус | Числа |
|---|---|---|
| arxiv.org/abs/2512.12818 (Hindsight) | 200, заголовок совпал | LME 83,6 → 91,4; LoCoMo 89,61 — есть; «83,2» в тексте нет, но есть 83,18 (округление корректно) |
| arxiv.org/abs/2601.02163 + aclanthology 2026.acl-long.2125 | 200, заголовок совпал | MemCell/MemScene/Foresight подтверждены; 93.05 и 83.0 присутствуют в HTML статьи |
| arxiv.org/abs/2604.16839 + aclanthology 2026.acl-long.625 | 200, «Accepted to ACL 2026» | Hebbian-граф, hub-дистилляция, spreading activation подтверждены; 34.74 и 65.4 присутствуют |
| arxiv.org/abs/2605.16045 + aclanthology 2026.findings-acl.1619 | 200, «Accepted to ACL 2026 Findings» | −87 % construction-токенов подтверждено абстрактом; 87.3/86.8 присутствуют |
| arxiv.org/abs/2502.12110 + NeurIPS 2025 page | 200, заголовок совпал | Zettelkasten/LLM-связи — по статье |
| arxiv.org/abs/2501.13956 (Zep) | 200 | DMR 94,8 vs 93,4 подтверждено; LME-прирост и снижение latency 90 % заявлены в абстракте |
| aclanthology 2026.acl-demo.27 (Hindsight) | 200 | demo-track подтверждён |
| proceedings.mlr.press/v267/gutierrez25a (HippoRAG 2) | 200 | ICML-версия подтверждена |

Не удалось подтвердить из этой среды:

- `2025.ccneuro.org` — домен не разрешился (DNS), поэтому конкретное утверждение
  «EM-LLM не восстанавливает временной порядок (chance)» опирается на abstract,
  который я не открыл. Документ сам помечает источник как abstract и не делает
  его основанием ни для одного MI.
- Penfield Labs (аудит LoCoMo) и Tenure — страницы открылись (200), но
  содержание аудита я не перепроверял; в документе это третьесторонние
  не рецензированные источники, и они не являются основанием рекомендаций.
- GitHub-репозитории и vendor-блоги не открывались; документ использует их
  только для описания механики, что соответствует §6.1.

Существенно: ни одна ссылка не оказалась вымышленной, ни одно проверенное число
не противоречит первоисточнику.

## 5. Findings

### Blocking: нет

Ни одно утверждение, меняющее рекомендацию, не опровергнуто; ограничения
владельца не нарушены; выдуманных фактов не найдено.

### NB-1 (non-blocking, errata; важно для будущего слайса)

Утверждение §1 п.2 и строки §3.1 «в прямом memory-пути эпизодный канал не
используется; stored episodes не используются вовсе» описывает `26b8880c`.
В текущей линии (2.58.243/244, RC7) `_build_old_episodes` читает story-кандидаты
через `_episode_candidates(top_k=16)` и переводит их в message-якоря через
`mca_story_episode_links` → `mca_episodes.message_keys_json` → `smart_messages`
(`direct_chat_service.py:12559–12613`, `mca_episodes.story_message_anchors`, cap 8).
То есть направление «эпизод → якоря» уже есть; отсутствует обратное
(«якорь → карточка эпизода») и рендер участников/claims/дат.

Влияние: MI-1 остаётся нереализованным и рекомендация не меняется, но оценка
стоимости MI-1 завышена, а фраза «не используются вовсе» неверна для текущего
прода. Действие: при открытии любого MI-слайса брать baseline `5621bda8d` и
учесть существующий мост; отдельного релиза/гейта это не требует.

### NB-2 (non-blocking)

Перечисление каналов неполное: `_CHANNEL_ORDER` содержит ещё `subject`
(добавляется по умолчанию при явном имени субъекта) и `recent`
(только `scope='participants'` + явный канал). На выводы не влияет.

### NB-3 (non-blocking)

`weighted_modularity_local_moving` — идентификатор алгоритма
(`COMMUNITY_ALGORITHM`, memory_communities.py:162), а не функция; в колонке
«где в коде» это стоит читать как имя алгоритма v1.

### NB-4 (non-blocking)

«`graph_facts_vec` (apinet, 3072)»: хранение — sqlite-vec `vec0`, размерность
берётся из `EMBEDDING_DIM` (3072); apinet — провайдер эмбеддингов. Формулировка
смешивает движок и провайдера.

### NB-5 (non-blocking)

RSCH-02 формально требует привязки к EpisodeService, Memory Communities,
GraphRAG, VMQ, SourceRef и единому retrieval. Привязка сделана по механизмам и
файлам; термины `SourceRef`, `GraphRAG`, `VMQ` почти не названы. Для
инженерного документа этого достаточно, но при следующем обновлении полезно
добавить явные соответствия (SourceRef ≈ `fact:`/`tg:`/`msg:` + evidence links).

### NB-6 (non-blocking)

Четыре времени Graphiti: в arXiv HTML v1 присутствуют `valid_at`/`invalid_at`;
литеральных `created_at`/`expired_at` в этом HTML я не нашёл (модель описана как
t_created/t_expired и может быть в другой версии/фигуре). Пометка «4 времени»
остаётся верной по смыслу, но точные имена полей стоит сверить перед
использованием как аргумента.

### NB-7 (non-blocking)

CCN 2025 abstract (Pink et al.) недоступен из среды ревью; утверждение про
порядок событий в EM-LLM остаётся непроверенным мною. Рекомендации это не
затрагивает: EM-LLM отклонён по другой причине (нужен токен-уровень модели).

## 6. Ограничения этого ревью

- Проверялся статический артефакт; retrieval, БД и production не запускались.
- Сверка кода шла по двум ревизиям; рабочее дерево на момент ревью —
  `edd120c68`, но все утверждения документа проверялись по `26b8880c`
  (заявленный snapshot) и `5621bda8d` (production-линия), не по рабочему дереву.
- Числа бенчмарков проверены на присутствие в первоисточнике, не на
  воспроизводимость.
- Итог: APPROVED; NB-1..NB-7 — backlog/errata, очередь не блокируют.