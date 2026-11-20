# Когнитивные модели памяти: что реально применимо к нашему стеку

Роль: **Researcher** (subagent). Модель: **DeepSeek V4.1 Flash 1017** (`opencode-go/deepseek-v4.1-flash`).
Сессия: `ses_e08ae19deffe0ZyUiZGu3TJXMe`. Дата: **2026-11-20**, часовой пояс **+12:00** (UTC+12).
Режим: **read-only** по продукту, картам и статусам; единственная запись — этот файл.
Без SSH, без production, без деплоя, без коммита. TIME-03 не переоткрывается, не блокируется и не расширяется
этим документом; строки VMQ не повышаются.

```json
{
  "finding": "PF-MEM07-01 / vmq-memory-cognitive-research-01",
  "verdict": "RESEARCH_COMPLETE",
  "product_change": false,
  "queue_change": false,
  "code_read_at": "26b8880c (2.58.222, production 2026-11-20)",
  "owner_direction": "plans/owner_inputs/2026-11-20-time03-natural-memory-owner-direction.md (sha256 10cce181…)",
  "time03_state": "released in 2.58.220 @ d03027b1; decision RELEASE_WITH_BACKLOG; row bound at REVIEW; not reopened here",
  "confirmed_gaps": [
    "episode channel (history/episodic/thematic paths) is lexical topic/story overlap over the 200 most recently updated stories (recency prior if a chat has more stories)",
    "direct memory path renders ad-hoc message spans and does not use stored episode cards (participants/claims/event dates)",
    "no bounded associative expansion from retrieved anchors over existing edges/associations",
    "salience = weight × importance × provenance; distinctiveness/social role not represented",
    "base typed rank still adds up to +12 for rows younger than 365 days (linear decay); TIME-03 disabled it only on the episode path"
  ],
  "proposed": ["MI-1 episode-aware recall", "MI-2 bounded 1-hop associative expansion", "MI-3 change-history rendering (conditional)"],
  "rejected_new_layers": ["opinion network", "MemScene clustering + centroid embeddings", "Hebbian write-on-read", "LLM note rewriting", "recurrence-gated LLM consolidation", "LLM sufficiency verifier", "deletion-based forgetting"],
  "next_action": "owner of the queue decides whether any MI becomes a slice; no automatic TIME-03 expansion"
}
```

## 0. Метод и границы

**Что прочитано в коде** (blob `26b8880c`, не рабочий `master` 2.58.111):
`services/mca_retrieval_context.py`, `services/direct_chat_service.py`, `services/mca_episodes.py`,
`services/database.py`, `services/summary_memory.py`, `services/memory_communities.py`,
`services/mca_gates.py`, `services/graphrag_provenance.py`, `services/provenance.py`.

**Что прочитано в планах:** направление владельца 2026-11-20; замороженный контракт
`architect-time03-natural-memory.md`; разбор S1–S7 `time03-s1-s7-real-analysis.md`; финальное решение
`time03-final-release-decision.md`; `plans/workflow_state.md` (2.58.220 выкачен, 2.58.222 live).

**Чего этот документ не делал:** не читал production-БД, не считал строки эпизодов/сообществ в реальном
архиве, не запускал retrieval, не проверял эффективное значение гейтов на проде. Всё, что ниже помечено
«оценка», — это ожидание, а не измерение.

**Про источники:** 2025–2026, но качество разное. Рецензированные площадки: ICLR 2025 (EM-LLM), NeurIPS 2025 (A-MEM),
ICML 2025 (HippoRAG 2), ACL 2026 (EverMemOS — long, HeLa-Mem — long, RecMem — findings, Hindsight — demo).
Для свежих работ я читал arXiv-версию; принятая площадка указана в таблице §2 отдельно. Zep (2025) — только
препринт. Vendor-блоги и GitHub — только для описания механики, не как доказательство качества. Числа
бенчмарков везде самоотчётные; независимой репликации нет (см. §6.1).

## 1. Краткое резюме

1. **У нас уже есть больше, чем кажется.** Единый `retrieve` с каналами exact / entity / lexical / vector /
   reply_graph / episode / community; типизированные `graph_facts` (`subject_entity_id`, `speaker_entity_id`,
   `perspective`, `memory_kind`, `scope`, `valid_from`, `valid_to`, `confidence_basis`, `status`, `supersedes`);
   FTS5 и векторный индекс; EpisodeService (`mca_episodes` / `mca_stories` с `participants_json`,
   `event_start_ts`/`event_end_ts`, `claims_json` с refs, версиями, redirects); Memory Communities
   (weighted modularity, active-build на чат); provenance (`fact:`/`tg:`/`msg:`, `mca_evidence_links`,
   независимые источники). TIME-03 (2.58.220) добавил естественный охват: весь чат как область поиска,
   добор по `research`/тонкому срезу, снятие календарных квот в доборе, удаление freshness-множителя из
   `_effective_weight` для `auto/historical`, отключение возрастного бонуса на эпизодном запросе
   (`no_age_bias`) и эпизодные refs в EvidenceBundle. **Остаток:** в базовом `typed_rank_score` бонус
   до +12 за запись моложе 365 дней сохраняется — это не «снято», а не измерено (см. п.5 и §5.1).
2. **Подтверждённый разрыв №1 — эпизодный канал ограничен свежестью.** И legacy-путь
   (`database.list_lore_stories`), и новый store (`EpisodeRepository.list_stories`,
   `list_stories_for_retrieval`) читают `ORDER BY updated_at DESC LIMIT 200` и только потом считают
   лексическое пересечение по `topic`/`story`. Если в чате больше 200 историй, старый эпизод, не попавший
   в 200 последних обновлённых, недостижим независимо от релевантности. Это скрытый recency-prior,
   которого не видно в метриках; фактическое число историй на чат не измерялось (§5.1). Канал работает
   в путях `history`/`episodic`/`thematic` (обзор, dig), но **не** в прямом memory-пути — там stored
   episodes не используются вовсе (п.3).
3. **Подтверждённый разрыв №2 — stored episodes не являются единицей воспоминания.** Прямой путь
   (`_build_old_episodes`) берёт message-якоря, считает span через `compute_episode_span` и рендерит
   дословные сообщения. Участники, claims, дата события и версии эпизода в payload не попадают, хотя
   хранятся. Два разных «эпизода» (скомпилированная история и ad-hoc span) сосуществуют.
4. **Подтверждённый разрыв №3 — нет ассоциативного расширения.** `edges`/`mca_associations` питают
   сообщества и обзор, но не расширяют кандидатов; `reply_graph` даёт связность только внутри ветки
   ответов. «Одна зацепка → цепочка событий» структурно не поддержана.
5. **Подтверждённый разрыв №4 — значимость сведена к весу.** `_significance = cosine × importance`,
   `typed_rank_score` даёт бонус каналу и до +12 за свежесть (<365 дней, отключается `no_age_bias`). Уникальность,
   повторяемость, социальная роль и эмоциональная нагрузка не представлены; добавлять их эвристикой
   нельзя — это будет выдуманная психология.
6. **Копировать чужие «слои» не нужно и опасно.** Четырёхсетевой opinion-store (Hindsight), MemScene +
   LLM-верификатор достаточности (EverMemOS), Hebbian-веса, обновляемые на чтении (HeLa-Mem),
   LLM-перезапись заметок (A-MEM), recurrence-гейт с новым LLM-пайплайном (RecMem) — каждый вариант
   добавляет второе хранилище/поиск/LLM-слой или необратимо меняет доказательства.
7. **Забывание как фича — отклоняется.** Hebbian «adaptive forgetting» и производные decay-удаления
   противоречат контракту: снижать доступность шума можно ранжированием, удалять исторические факты —
   нельзя.
8. **Числам из статей нельзя доверять как приёмочному критерию.** Аудит LoCoMo 2026: 6,4 % ключа
   неверны, LLM-судья принимает до 62,8 % намеренно неверных ответов; LongMemEval-S (~115k токенов)
   помещается в контекст современных моделей. Наш критерий — собственный архив, валидированные
   достижимые ссылки, baseline/candidate.
9. **Главный вывод по архитектуре:** не хватает не «когнитивной платформы», а трёх связок —
   эпизод как единица выдачи, ограниченное ассоциативное расширение, явная хронология изменений.
   Все три реализуемы на существующих таблицах, индексах и provenance без DDL, новых эмбеддингов и
   новых LLM-вызовов.
10. **Ничего из этого не является блокером TIME-03.** TIME-03 закрыт по функциональному контракту с
    backlog; предложения ниже — кандидаты в очередь, а не расширение уже принятого слайса.

## 2. Подходы: механика, доказательства, применимость

| Система (год, статус) | Механизм | Данные / индексы | Обновление и консолидация | Temporal / provenance | Стоимость | Применимость к нам | Доказательность |
|---|---|---|---|---|---|---|---|
| **Hindsight** (2025 arXiv; ACL 2026 demo) | 4 сети: world / experience / observation / opinion; операции retain / recall / reflect; граф с рёбрами temporal, semantic, entity, causal | Postgres + pgvector; узлы-факты с эмбеддингом и метаданными; BM25 + вектор + обход графа + temporal-фильтр, RRF + cross-encoder | LLM-экстракция нарративных фактов; observation-сводки перегенерируются; opinion усиливается/ослабляется при новой evidence; профиль поведения (skepticism/literalism/empathy) | Три времени на факт: интервал события `τs..τe`, время упоминания `τm`; opinion имеет confidence `c` и время формирования; entity links и causal links | Дорого: LLM на ingest и на reflect, эмбеддинги, cross-encoder; токен-бюджет на recall | Полезны: разделение «факт / сводка / оценка», три времени, multi-strategy recall с RRF. Не нужно: opinion-сеть, профиль поведения, перегенерация сводок | Самоотчёт: LME 83,6 (OSS-20B) → 91,4 (Gemini-3); LoCoMo 83,2 → 89,61. Своих ошибок/абляций на нашем языке нет |
| **EverMemOS** (2026 arXiv; ACL 2026) | Engram-lifecycle: MemCell (эпизод + атомарные факты + foresight + метаданные) → MemScene (тематический кластер) → reconstructive recollection | Эмбеддинги MemCell + BM25 по атомарным фактам, RRF; MemScene-центроиды; LLM-верификатор достаточности и rewrite запроса | Онлайн-кластеризация по косинусу к центроиду; обновление профиля по сводкам сцен; conflict tracking | Foresight с интервалом `[t_start,t_end]` и фильтр по `t_now`; source pointers в MemCell | Очень дорого на ingest и retrieval: LLM на сегментацию, нарратив, факты, сводки, верификацию | Полезны: MemCell как «эпизод + факты + refs», проверка достаточности, фильтр истёкших foresight. Не нужно: отдельный store сцен и LLM-верификатор на каждом запросе | Самоотчёт: LoCoMo 93,05 (GPT-4.1-mini), LME 83,0; абляции показывают вклад сцен. Авторы сами пишут о росте latency/cost |
| **HeLa-Mem** (2026 arXiv; ACL 2026) | Эпизодический граф с Hebbian-весами; hub detection → дистилляция в семантический store; dual-path retrieval (база + spreading activation) | Взвешенный граф turn-узлов (эмбеддинг, время, ключевые слова, роль); веса рёбер меняются при ко-активации | `w ← (1−λ)w + η·I(co-activated)`; reflective agent при превышении `δ_hub`; adaptive forgetting по трём критериям | Абсолютные timestamps в семантических записях; evidence links на исходные turn'ы; забывание удаляет узлы | Средне: граф дешёвый, но дистилляция — LLM; гиперпараметры ручные; граф растёт | Полезно: spreading activation как bounded expansion, contiguity. Не нужно: запись весов на чтении (недетерминизм), забывание, hub-дистилляция LLM | Самоотчёт: LoCoMo avg F1 34,74; LME-S 65,4; абляции: без reflective agent −4,87, без spreading −2,55, без forgetting почти без изменений. Авторы: cold start, ручные пороги, hallucinations при дистилляции |
| **A-MEM** (2025 arXiv; NeurIPS 2025) | Zettelkasten: заметка = контент + LLM-ключевые слова/теги/контекст; эмбеддинг; LLM строит связи и «эволюционирует» соседние заметки | Вектор заметок; top-k кандидатов → LLM-решение о связях; граф ссылок | Каждая новая заметка может переписать контекст/теги существующих; «эволюционировавшая» заметка заменяет исходную, история не хранится | Timestamp заметки; ссылки; исходный текст заменяется при эволюции | Дорого: LLM на каждую заметку и на связи | Полезно: атомарность и явные связи. Не нужно: LLM-перезапись заметок, отсутствие версий и source proof | Самоотчёт: LoCoMo avg rank 1,2 (GPT-4o-mini), ~2,5k токенов; авторы зависимы от LLM и промптов |
| **Graphiti / Zep** (2025 arXiv; OSS) | Трёхуровневый граф: episode subgraph (raw) → semantic entity edges → community subgraph; bi-temporal рёбра; edge invalidation | Neo4j (у нас — SQLite-аналог); BM25 + cosine + graph BFS + reranker; label propagation для сообществ | LLM извлекает факты и сравнивает с семантически близкими рёбрами; противоречие инвалидирует старое ребро (`t_invalid = t_valid` нового); community summaries пересобираются | 4 времени: `valid_at`/`invalid_at` (мир) и `created_at`/`expired_at` (система); episode → entity → fact, всё трассируется к исходному эпизоду | LLM на ingest (экстракция + инвалидация), без генеративного LLM в retrieval-loop; сообщества периодически пересобираются | Ближе всего к нам: bi-temporal на существующих `valid_from/valid_to/status/supersedes`, episode→fact provenance, community layer. Не нужно: LLM-детектор противоречий на ingest, второй графовый движок | DMR 94,8/98,2 (насыщен, 60 сообщений); LME-S 63,8 (4o-mini) / 71,2 (4o) против full-context 55,4/60,2; latency 3,2/2,58 с против 31,3/28,9; контекст 1,6k против 115k. Есть регрессия single-session-assistant и спор о воспроизводимости |
| **RecMem** (2026 arXiv; ACL 2026 Findings) | Три яруса: subconscious (каждый turn + эмбеддинг) → episodic (merge-first нарратив) → semantic (атомарные факты); LLM только при повторяемости | Векторные сторы трёх уровней; бюджеты `k_sub=10, k_epi=5, k_sem=10` | Консолидация, только если `\|R\|≥θ_count` при `cos≥θ_sim` (0,7/5); merge-first обновляет эпизод на месте; semantic refinement восстанавливает детали | Timestamp-sorted консолидация; факты с абсолютным временем; исходные turn'ы сохраняются в subconscious | Дешевле конкурентов на ingest: −87,3 % / −86,8 % токенов против Mem0/A-Mem на LoCoMo; запрос — обычный retrieval | Полезно: «сырое всегда доступно», консолидация по повторяемости, merge-first вместо параллельных дублей. Не нужно: новый LLM-пайплайн и пороги; редкое уникальное событие не консолидируется (признают сами) | Самоотчёт: лучший overall среди memory-систем на LoCoMo и LME-S при меньших construction-токенах; авторы честно перечисляют heuristic thresholds и потерю редких событий |
| **EM-LLM** (ICLR 2025) | Сегментация на события по Bayesian surprise + graph refinement; retrieval: similarity buffer + contiguity buffer | KV-кэш/эмбеддинги событий; k-NN; очередь соседних событий | События формируются онлайн; контигуальность добавляет соседей | Позиционные метки, но без явной временной модели; **не сохраняет порядок** на длинных текстах (внешняя проверка) | Дешёвая сегментация, но нужен доступ к токен-уровню модели | Полезно: contiguity-buffer как идея ограниченного расширения соседями. Неприменимо: surprise требует логитов модели, которых у нас нет | LongBench/∞-Bench — лучше InfLLM; но CCN 2025 показал: EM-LLM не восстанавливает временной порядок на полной книге (chance). Хороший пример «paper claim ≠ свойство» |
| **HippoRAG 2** (2025 arXiv; ICML 2025) — смежное | KG фраз/пассажей + Personalized PageRank от seed-узлов; online retrieval с фильтрацией триплетов | Граф сущностей + passage nodes; эмбеддинги для seed; PPR | Граф строится офлайн (LLM-экстракция), онлайн — PPR без LLM | Связи и пассажи; временная модель отсутствует | Офлайн дорого, онлайн дешево | Полезно: ассоциативный обход как ranking, а не как второй поиск. Не нужно: PPR-инфраструктура и LLM-триплеты | Самоотчёт: +7 % на associative memory, recall@5 78,2 avg; абляции чувствительны к качеству узлов (NER-вариант 74,6 vs 87,1 avg) |

**Что здесь факт.** Механика описана по статьям/репозиториям и проверяема по первоисточнику: формулы
Hebbian-обновления, три/четыре времени Graphiti, состав MemCell, цены RecMem в токенах на ingest,
провал EM-LLM на порядке событий. Я не запускал их код и не воспроизводил эти числа — проверяемость
здесь означает «есть опубликованная таблица/код», а не «подтверждено моим прогоном».

**Что здесь заявление.** Все абсолютные числа на LoCoMo/LongMemEval — самоотчёт с разными промптами,
судьями и baseline-конфигурациями. Аудит 2026 показал: 6,4 % ключа LoCoMo неверны, судья принимает
62,8 % намеренно неверных ответов, а один и тот же продукт в чужом harness теряет ~19,6 пункта
(§6). Поэтому числа в таблице — ориентир порядка, не критерий.

## 3. Сопоставление с нашим стеком

### 3.1 Что уже реализовано (и чего в этом не хватает)

| Возможность | Где в коде (blob `26b8880c`) | Чего не хватает |
|---|---|---|
| Единый retrieval, 6 базовых каналов + community | `mca_retrieval_context.retrieve`, `_DEFAULT_CHANNELS`, `resolve_channels` | Каналы не расширяются друг от друга: нет 1-hop обхода от якоря |
| Episodic mode / history mode | `_episode_candidates`, `_HISTORY_EPISODE_SLICE_DIV=2` | Вход — `topic`/`story` подстроки по 200 последним `updated_at`; нет participant/period/semantic входа; в прямом memory-пути канал не используется |
| Скомпилированные эпизоды и истории | `mca_episodes`, `mca_stories`: `participants_json`, `event_start_ts`/`event_end_ts`, `discovered_at`, `claims_json`, `message_keys_json`, версии, redirects | Прямой путь их не читает: `_build_old_episodes` оставляет только `entity_type == "message"` |
| Провенанс | `fact:`/`tg:`/`msg:`; `mca_evidence_links`; `provenance.evidence_independent_count`; `graphrag_provenance.classify_fact_provenance` | Эпизодные refs доходят до bundle (TIME-03), но участники/claims — нет |
| Типизированные факты и валидность | `graph_facts.subject_entity_id / speaker_entity_id / perspective / memory_kind / scope / valid_from / valid_to / confidence_basis / status / expires_at / supersedes` | Цепочка `supersedes` не рендерится; покрытие колонки неизвестно |
| FTS + вектор | `graph_facts_fts` (FTS5 unicode61), `graph_facts_vec` (apinet, 3072) | Векторная нога периодного добора в замерах `compat_not_proven` |
| Community layer | `memory_communities.py`: `weighted_modularity_local_moving` v1, `mca_community_builds`/`members`, active-build на чат; гейт `MCA_MEMORY_COMMUNITIES_ENABLED` (factory ON; включение в проде требовано владельцем 2026-11-09) | Читается только `mode="thematic"`; кандидат — членство/имя сущности, не сводка; `provenance_backed` только `proven` |
| Значимость | `_significance = cosine × importance_factor`; `typed_rank_score`: канал + trust +8 − legacy −8, recency до +12 (<365 дн, снимается `no_age_bias`) | Нет уникальности/роли/социальной связи; нет данных, чтобы отличить «важное» от «частое» |
| Политика охвата | `_effective_weight` (для `historical/auto` freshness удалён), `_apply_policy_guarantees` (обязательной доли старого нет), `breadth_allowed`/`breadth_reason` | Ресурсный `slots = max(1, limit//5)` остаётся; year-share запрещён как метрика |

### 3.2 Идеи, которые ложатся на существующее без второго хранилища/поиска/эмбеддингов/LLM

1. **Episodic unit = MemCell (EverMemOS) / episode subgraph (Graphiti).** Наш `mca_stories` уже содержит
   ровно то, что EverMemOS называет MemCell: нарратив (`summary`), атомарные утверждения (`claims_json`
   с refs), время события, участников, источник. Нужно не строить MemCell, а **начать отдавать его**
   вместо/вместе с ad-hoc span.
2. **Contiguity buffer (EM-LLM) / spreading activation (HeLa-Mem) → bounded 1-hop expansion.** У нас уже
   есть `edges`, `mca_associations`, `reply_graph` и `mca_story_episode_links`. Расширение на 1 шаг с
   затуханием и жёстким капом — это ranking-надстройка, не второй поиск.
3. **Bi-temporal labels (Graphiti) → рендер существующих колонок.** `valid_from`/`valid_to`/`status`/
   `expires_at`/`supersedes` уже есть. Различение частично сделано (дата факта, годы эпизода, метка
   `(архив, YYYY)`), но дата события / дата сообщения / дата обнаружения / период действия не сведены
   в одном месте, и цепочка замен не рендерится.
4. **Multi-strategy recall + RRF (Hindsight) → уже есть де-факто.** У нас каналы + `typed_rank_score` +
   LLM-rerank с защитой лексических строк. Добавлять RRF поверх — значит менять уже принятую ранговую
   семантику без доказательства выигрыша; не предлагается.
5. **Community summaries (Graphiti) → возможны на существующих сборках.** Но у нас нет колонки сводки,
   а подпись вычисляется; прежде чем что-то менять, надо доказать, что сводка сообщества вообще нужна
   Writer'у (сейчас `thematic` — узкий режим).
6. **«Сырое всегда доступно» (RecMem).** У нас это уже так: сообщения и FTS не удаляются, эпизоды — производные.
7. **Семантическая консолидация — уже идёт, отдельного MI не предлагаю.** Эпизоды дают claims, claims и
   типизированные факты дают `graph_facts`, сообщества агрегируют связи; профиль человека читается из
   фактов. Чего не хватает — не ещё одного механизма, а измерения качества существующих claims/профилей
   (сколько подтверждено, сколько устарело, сколько противоречит). Пока это не измерено, добавлять
   «консолидатор» значит чинить непроверенное.

### 3.3 Идеи, требующие нового слоя, и потому отклоняются

| Идея | Почему отклоняется |
|---|---|
| Opinion-сеть с confidence и reinforcement (Hindsight) | Второе эпистемическое хранилище; смешивает оценку бота с фактом; наш контракт запрещает выдавать субъективную оценку за знание. У нас уже есть `perspective`/`confidence_basis`/`memory_kind` — этого достаточно |
| MemScene-кластеры с центроидами и отдельным store (EverMemOS) | Дублирует `mca_community_*` и эпизоды; требует эмбеддингов сцен и пересборки; выигрыш не доказан на нашем масштабе |
| LLM-верификатор достаточности + rewrite запроса на каждом retrieval (EverMemOS) | Новый LLM-вызов в горячем пути; задержка и стоимость; риск «дотянуть» ответ вместо честной пустоты |
| Hebbian-веса, обновляемые при каждом чтении (HeLa-Mem) | Запись на read-path, недетерминизм ранжирования, невозможность воспроизвести приёмку; cold start |
| LLM-генерация связей и «эволюция» заметок (A-MEM) | Перезапись доказательств без версий; spurious edges; ломает source proof |
| Recurrence-gated LLM-консолидация (RecMem) | У нас уже есть job-консолидация (episodes/stories); добавление второго пайплайна ради экономии токенов не оправдано |
| Adaptive forgetting / decay-удаление (HeLa-Mem) | Прямо запрещено направлением владельца: снижать доступность шума можно ранжированием, не удалением |
| Surprise-сегментация по логитам (EM-LLM) | Нет доступа к токен-уровню модели; невоспроизводимо в нашем рантайме |
| Отдельный графовый движок / PPR-инфраструктура (Graphiti, HippoRAG 2) | Второй поисковый движок; наш SQLite-граф уже есть, а PPR без доказанной пользы на чате — лишняя сложность |

### 3.4 Терминологические совпадения (чтобы не «изобретать» заново)

- «MemCell» ≈ наша пара `mca_stories` + `claims_json` + `participants_json` + `event_*_ts`.
- «Episodic subgraph → semantic edges» ≈ `mca_story_episode_links` + `mca_episodes` + `mca_evidence_links`.
- «Community layer» ≈ `mca_community_builds` / `mca_community_members`.
- «Bi-temporal edge» ≈ `valid_from`/`valid_to` + `created_at`/`supersedes` + `status`.
- «Hybrid retrieval» ≈ exact + lexical + vector + entity + reply_graph + episode.
- «Source proof» ≈ `fact:`/`tg:`/`msg:` + `mca_evidence_links` + `evidence_independent_count`.

## 4. Минимальные улучшения

Ни одно не входит в TIME-03 автоматически. Приоритет — по отношению «эффект / риск».
Все три — без DDL, без новых эмбеддингов, без новых LLM-вызовов, без новых флагов в первом шаге.

| # | Улучшение | Дельта кода | Ожидаемый эффект | Главный риск |
|---|---|---|---|---|
| MI-1 | Episode-aware recall | episode entry + card в payload | Старый эпизод достижим по якорю; участники/хронология/refs доходят до Writer | Рост payload/латентности; ложные эпизоды при слабом якоре |
| MI-2 | Bounded 1-hop expansion | ranking-надстройка над `edges`/`mca_associations` | Цепочка «зацепка → связанные события» без второго поиска | Шум через hub-узлы; co-occurrence как «доказательство» |
| MI-3 | Change-history rendering | рендер `supersedes`-цепочки | Явная хронология изменений вместо тихой замены | Колонка заполнена не везде → риск выдать неполную историю за полную |

### 4.1 MI-1. Episode-aware recall: эпизод как единица, а не только span

**Механизм.**
1. Оставить существующие message-якоря (`exact`/`lexical` + bounded vector-leg, `no_age_bias=True`) как
   один из входов.
2. Для принятых message-якорей найти их эпизод(ы) одним bounded-проходом по эпизодам чата
   (сопоставление ключей якорей с `message_keys_json`), с теми же связями `mca_story_episode_links` /
   `mca_stories`. Это чтение, а не новый индекс и не LLM; число прочитанных строк ограничено бюджетом,
   и если эпизодов больше бюджета — путь честно не расширяется (счётчик `episode_pool_capped`), а не
   сканируется весь архив. Если связей нет — поведение не меняется.
3. Добавить в episode-канал входы, которых сейчас нет: (а) участник — пересечение resolved subject
   (`subject_entity_ids`, UID-пространство) с `participants_json` (там `user_id`, тот же UID; `nodes.id`
   не смешивать); (б) период — пересечение `event_start_ts`/`event_end_ts` с явным периодом вопроса.
   Лексическое `topic`/`story` остаётся tie-break, но перестаёт быть единственным входом и единственным окном.
4. В payload (`<Old_Episode>` или отдельный bounded-блок) отдавать карточку эпизода: заголовок/сводка,
   участники, `event_start..event_end`, claims с refs — в пределах существующего бюджета символов.
   Дословный span сохраняется как доказательство; карточка его не заменяет, а объясняет.

**Ожидаемый эффект.** Старый эпизод становится достижим, даже если он не входит в 200 последних
обновлённых; Writer получает участников и хронологию, а не «случайную цитату»; падает подмена периода,
потому что якорь фиксирует эпизод, а не похожий поздний аналог.

**Стоимость.** +1 bounded-проход по эпизодам на ход (пакетно, не на каждый якорь), +N символов payload.
Предлагаемый бюджет приёмки: p95 добавки ≤ +300 мс к ходу против baseline; `retrieve_calls` не растёт на
`answer`/`operative`; карточка не вытесняет P0-блоки. Числа измеряются, не предполагаются.

**Риски и меры.** Слабый якорь → неверный эпизод: требовать ≥1 source-backed anchor и не строить
карточку из одного совпадения; при отсутствии участников писать «участники не установлены», не выдумывать.
Ограничение размера карточки — фиксированный cap, а не «сколько влезет».

**Метрики.** `episode_completeness` (участники + последовательность + claim refs), `required_fact_recall`
по валидированным достижимым ссылкам, `wrong_period_rate` (эпизод не того периода), `participant_attribution`,
`source_proof`, latency/tokens.

**Измерение.** Тот же read-only snapshot и конфиг, что в r5; 7 сценариев; обязательная валидация ссылок
(тип + достижимость в продуктовом пуле) до скоринга; абляция по входам: только lexical → +anchor →
+participant → +period. Приёмка — только полный набор, не один кейс.

### 4.2 MI-2. Bounded 1-hop associative expansion (spreading activation без обучения)

**Механизм.** После базового ранжирования взять top-N якорей (message/fact/entity) и расширить их на
1 шаг по **существующим** связям: `edges` (взвешенные, с provenance), `mca_associations` (co-occurrence,
слабая), `reply_graph`. Добавить не более K кандидатов с затухающим score; каждый помечен
`association_basis` (edge id / fact id) и `weak=true` для co-occurrence. Правила: только тот же чат;
степень узла ограничена (hub-защита); co-occurrence никогда не повышается до подтверждённого;
синтетических рёбер нет; базовый top-k не вытесняется — расширение идёт в свободные слоты или отдельным блоком.

**Ожидаемый эффект.** «Одна зацепка → связанные люди/события» без второго поиска и без LLM; сценарии,
где нужна вторая точка истории (S2/S3) или различение похожих эпизодов (S6), получают шанс найти её,
а не только ближайший семантический фрагмент.

**Стоимость.** +1 bounded SQL на пакет якорей; без LLM; риск — рост нерелевантных строк. Порог отказа:
если `irrelevant_rate` превышает действующий NEXT-02-потолок (<28 %) или падает relevance — не принимать.

**Метрики.** multi-hop recall, `irrelevant_rate`, `participant_attribution`, `source_proof`, latency.
Обязательная абляция: expansion on/off на одном и том же наборе.

**Почему не Hebbian.** Веса, обновляемые на чтении, дают недетерминизм и «обучение на своих же ошибках»
без контроля. Если когда-нибудь понадобится обучаемая ассоциативность — это отдельное решение с
воспроизводимой приёмкой, а не побочный эффект retrieval.

### 4.3 MI-3. Change-history rendering через существующий `supersedes` (условно)

**Механизм.** Для фактов с непустым `supersedes` дочитать цепочку (рекурсивно, глубина ≤3) и отрендерить
рядом: «раньше: … (дата) → сейчас: … (дата)», с refs обеих сторон. Для `operative` — только действующее;
для `auto/historical` — хронология без объявления старого текущим.

**Условие.** Сначала измерить покрытие `supersedes` на реальном архиве. Если цепочка заполняется только
частью писателей, рендер будет создавать ложное впечатление полной истории. Тогда MI-3 не внедрять,
а зафиксировать как data-quality gap (и не «дорисовывать» связи).

**Ожидаемый эффект.** S3/S4 перестают зависеть от того, заметил ли Writer даты: изменение отношений
показано как изменение, а не как два несвязанных факта или тихая замена.

**Стоимость.** +1 bounded SQL на факт с цепочкой; без LLM; +символы payload.

**Метрики.** `temporal_correctness`, `stale_as_current_rate`, `source_proof`.

**Противопоказание:** если цепочка ведёт к фактам другого чата/пользователя — не рендерить (ACL).

### 4.4 Общий протокол измерения (один для всех MI)

- Данные: read-only snapshot, тот же чат, `graph_rag_enabled=true`, `graph_rag_facts_limit=10`; effective
  rerank печатается.
- Baseline: `26b8880c` (2.58.222) или актуальный deployed SHA на момент слайса; candidate — коммит слайса.
- Эталон: только source-backed и **достижимые** ссылки (тип, чат, год, статус, продуктовый пул). Невалидный
  эталон → `n/a`, а не 0 (урок S1/S5/S6).
- Сценарии: S1–S7 из контракта TIME-03; для MI-1 добавить S1-подобный с тремя периодами и S2 с точной
  старой зацепкой; для MI-2 — S6 (похожие эпизоды); для MI-3 — S3/S4.
- Метрики: `required_fact_recall`, `relevance` (размеченные), `episode_completeness`, `temporal_correctness`,
  `participant_attribution`, `source_proof`, `irrelevant_rate`, latency (ms, rows scanned), tokens.
- Запрещено: year-share, «один эпизод = успех», сравнение с чужими бенчмарками как аргумент.
- Откат: любое изменение поведения `operative`, любой неразрешимый ref, кросс-чатовый ref, рост
  `retrieve_calls` сверх бюджета — стоп и локальная причина, а не «подкрутить порог».

## 5. Что остаётся неизвестным и что делать дальше

### 5.1 Неизвестное (до эксперимента)

| Вопрос | Почему важен | Как проверить |
|---|---|---|
| Сколько эпизодов/историй на чат в реальном архиве и какова стоимость полного bounded-чтения | Определяет, укладывается ли чтение в бюджет; если нет — нужен отдельный архитектурный выбор (индекс/проекция), а не тихая оптимизация | `COUNT(*)` по `mca_stories`/`mca_episodes` на snapshot + замер чтения |
| Покрытие `supersedes` и `valid_from/valid_to` | MI-3 без покрытия вреден | SQL-распределение непустых значений по чату/году |
| Работает ли векторная нога (`compat_not_proven`) | Без неё парафраз-зацепка не находится; MI-1 остаётся лексическим | существующий admission-замер, не новый релиз |
| Есть ли у rerank систематический сдвиг к свежему/громкому при равной релевантности | Может объяснять часть «2026-only» | парные запросы с искусственно уравненной релевантностью |
| Точность атрибуции участников в импортированной истории | S2/S3 anchors оказались imported/unindexed (`tg_message_id=NULL`) | покрытие `message_keys_json` и participants по годам |
| Использует ли Writer даты/метки в прозе | Payload ≠ ответ | анализ реальных ответов на размеченном наборе |
| Нужны ли сводки сообществ Writer'у | Иначе community layer остаётся канцелярией | сравнение `thematic` с/без сводки (после появления сводки) |
| Можно ли измерить «значимость» без разметки | Иначе это выдуманная психология | пилот с ручной разметкой 50–100 событий; без разметки — не внедрять |

Пока разметки нет, единственный допустимый суррогат значимости — уже существующие доказательные
сигналы (число независимых источников, участники, наличие claim refs, противоречия), и только как
tie-break внутри равной релевантности. Это не «эмоциональная важность» и не универсальный коэффициент;
выдавать одно за другое нельзя.

### 5.2 Follow-up предложения (через существующую очередь)

1. **Episode reachability** — отдельный срез по подтверждённому recency-окну 200 (`list_lore_stories`,
   `EpisodeRepository.list_stories`, `list_stories_for_retrieval`): измерить, доказать, заменить вход.
   Кандидат в backlog VMQ (связан с TIME-03 backlog, но не переоткрывает его).
2. **MI-1 card rendering** — если п.1 принят, карточка эпизода идёт тем же срезом (те же файлы, один
   Reviewer-проход), иначе отдельным маленьким срезом.
3. **Associative expansion spike** — read-only, off by default, абляция на архиве; решение о внедрении
   только по измерению. Не начинать, пока п.1 не дал достижимых эпизодов (иначе расширять нечего).
4. **Vector leg proof** — у существующего владельца (TIME-06/индексная совместимость): без него
   парафраз-воспоминание остаётся честно недостижимым, и это надо фиксировать, а не маскировать.
5. **Reference-validation gate** — сделать валидацию эталонов (тип + достижимость + продуктовый пул)
   обязательной для любой приёмки памяти; это уже показано как блокирующий дефект harness в S1/S5/S6.

Ни один пункт не запускается автоматически; приоритет и слот определяет Orchestrator по существующей
очереди. TIME-03 остаётся закрытым с backlog.

## 6. Источники

| # | Источник | Год / статус | URL | Что взято | Ограничение |
|---|---|---|---|---|---|
| 1 | Latimer et al., «Hindsight is 20/20: Building Agent Memory that Retains, Recalls, and Reflects» | 2025, arXiv; ACL 2026 demo | https://arxiv.org/abs/2512.12818 · https://aclanthology.org/2026.acl-demo.27/ | 4 сети, retain/recall/reflect, 3 времени, multi-strategy recall | самоотчётные числа; demo-track (короткая работа) |
| 2 | vectorize-io/hindsight | 2025–2026, OSS (MIT) | https://github.com/vectorize-io/hindsight | механика, observation/opinion, production-клеймы | vendor-репозиторий |
| 3 | Hindsight blog: observations & mental models; Memlake | 2026 | https://hindsight.vectorize.io/blog/learning-capabilities · https://hindsight.vectorize.io/blog/2026/10/13/memlake | консолидация наблюдений, масштаб | маркетинг, не рецензировано |
| 4 | «EverMemOS: A Self-Organizing Memory Operating System…» | 2026, arXiv; ACL 2026 long | https://arxiv.org/abs/2601.02163 · https://aclanthology.org/2026.acl-long.2125/ | MemCell/MemScene, 3 фазы, foresight, LLM-верификатор | авторы признают рост latency/cost; text-only |
| 5 | EverMind-AI/EverMemOS | 2026, OSS | https://github.com/EverMind-AI/EverMemOS | реализация фаз | код ≠ приёмочное доказательство |
| 6 | «HeLa-Mem: Hebbian Learning and Associative Memory for LLM Agents» | 2026, arXiv; ACL 2026 long | https://arxiv.org/abs/2604.16839 · https://aclanthology.org/2026.acl-long.625/ | Hebbian-веса, hub-дистилляция, forgetting, spreading activation, абляции | один основной бенчмарк; ручные гиперпараметры |
| 7 | ReinerBRO/HeLa-Mem | 2026, OSS | https://github.com/ReinerBRO/HeLa-Mem | воспроизводимость LongMemEval | результаты авторов |
| 8 | Xu et al., «A-MEM: Agentic Memory for LLM Agents» | 2025, arXiv; NeurIPS 2025 | https://arxiv.org/abs/2502.12110 · https://proceedings.neurips.cc/paper_files/paper/2025/hash/19909c36f51abc4856b4560aff3d36d6-Abstract-Conference.html | Zettelkasten-заметки, LLM-связи, эволюция | нет версий/provenance; зависимость от LLM |
| 9 | Rasmussen et al., «Zep: A Temporal Knowledge Graph Architecture for Agent Memory» | 2025, arXiv | https://arxiv.org/abs/2501.13956 | episode/semantic/community, bi-temporal, инвалидация, hybrid retrieval | числа самоотчётные; DMR насыщен |
| 10 | getzep/graphiti | 2025–2026, OSS | https://github.com/getzep/graphiti | bi-temporal поля, episode→fact provenance, community | продукт, не независимое исследование |
| 11 | Dai et al., «RecMem: Recurrence-based Memory Consolidation…» | 2026, arXiv; ACL 2026 Findings | https://arxiv.org/abs/2605.16045 · https://aclanthology.org/2026.findings-acl.1619/ | 3 яруса, recurrence-триггер, merge-first, цены | эвристические пороги; редкие события не консолидируются |
| 12 | Fountas et al., «Human-inspired Episodic Memory for Infinite Context LLMs» (EM-LLM) | ICLR 2025 | https://proceedings.iclr.cc/paper_files/paper/2025/hash/c05144b635df16ac9bbf8246bbbd55ca-Abstract-Conference.html · https://em-llm.github.io/ | surprise-сегментация, contiguity buffer | нужен токен-уровень модели |
| 13 | Pink et al., «Evaluating Models of Naturalistic Episodic Memory» (CCN 2025) | 2025, abstract | https://2025.ccneuro.org/abstract_pdf/Pink_2025_Evaluating_Models_Naturalistic_Episodic_Memory.pdf | EM-LLM не сохраняет временной порядок (chance) | abstract, не full paper |
| 14 | Gutiérrez et al., «From RAG to Memory: Non-Parametric Continual Learning…» (HippoRAG 2) | 2025, ICML | https://arxiv.org/abs/2502.14802 · https://proceedings.mlr.press/v267/gutierrez25a.html | PPR-ассоциативный обход, абляции | офлайн-граф и LLM-экстракция |
| 15 | Penfield Labs, «We audited LoCoMo» | 2026 | https://penfieldlabs.substack.com/p/we-audited-locomo-64-of-the-answer | 6,4 % ошибок ключа; судья принимает 62,8 % неверных; LME-S как тест окна | аудит третьей стороны, не рецензирован |
| 16 | «Every AI memory benchmark has an asterisk» (Tenure) | 2026 | https://tenureai.dev/writing/every-ai-memory-benchmark-has-an-asterisk/ | разрыв 19,6 пункта при чужом harness; bias в judge-промптах | публицистика с ссылками на коммиты |
| 17 | «What Moves a LoCoMo Score? Memory Context, Answer Prompts and Judges» | 2026, arXiv | https://arxiv.org/abs/2611.19199 | судья ±7,2 п., промпт ±9,3 п.; нет holdout | один black-box продукт |
| 18 | «Auditing Long-Term Memory Evaluation: Repeated Judging, Reader Variation, and Negative Controls» | 2026, arXiv | https://arxiv.org/abs/2609.38021 | нестабильность reader/judge, отрицательный контроль | не новая система, а аудит |
| 19 | Направление владельца TIME-03 | 2026-11-20 | `plans/owner_inputs/2026-11-20-time03-natural-memory-owner-direction.md` (sha256 `10cce181…`) | границы: без квот года, без второго хранилища, без синтетического забывания | первичный источник |
| 20 | Контракт TIME-03 | 2026-11-20 | `plans/features/vmq-onto-01/evidence/mem07/architect-time03-natural-memory.md` | инварианты, D1–D9, тестовый план | не приёмка |
| 21 | S1–S7 на реальном архиве | 2026-11-20 | `plans/features/vmq-onto-01/evidence/mem07/time03-s1-s7-real-analysis.md` | MIXED: harness-дефекты + реальные регрессии; урок про эталоны | один чат, стабы, без Writer-прозы |
| 22 | Финальное решение TIME-03 | 2026-11-20 | `plans/features/vmq-onto-01/evidence/mem07/time03-final-release-decision.md` | RELEASE_WITH_BACKLOG, backlog-список | 0/7 не приёмка |

### 6.1 Честные ограничения

- **Числа бенчмарков не воспроизводились мной.** Ни один код из статей не запускался; сравнение
  ограничено описанием механики и заявленными абляциями.
- **Часть источников прочитана в HTML/абстрактной форме** (arXiv HTML, ACL Anthology abstract,
  поисковая выдача), PDF целиком не скачивались. Утверждения, требующие полного текста (точные
  гиперпараметры вне HTML-секций, приложения), в документ не включены. Платных/закрытых работ в списке
  нет; ни один источник не цитируется по памяти — если содержимое не было получено, источник не включён.
- **Наш стек измерен только по коду.** Реальные количества эпизодов/сообществ, покрытие `supersedes`,
  поведение Writer и стоимость bounded-чтений не измерялись — это честно вынесено в §5.1.
- **Противоречия в литературе не сглаживались.** Hindsight/EverMemOS/HeLa-Mem/RecMem — работы 2025–2026,
  часть с принятием в 2026; независимых репликаций мало, а LoCoMo/LME-числа зависят от судьи и
  промпта. EM-LLM — пример того, что заявленное когнитивное свойство (порядок событий) не подтверждается
  внешней проверкой на полном тексте.
- **Vendor-источники** (Hindsight blog, Graphiti repo) использованы только для механики и не считаются
  доказательством качества.
- **Это не архитектурное решение и не разрешение на разработку.** Документ фиксирует варианты и цену;
  выбор и приоритет — за существующей очередью и её владельцем.
