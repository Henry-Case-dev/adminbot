# VMQ-TIME-05 — read-only SQL-анализ snapshot 2.58.225 (G1 / decay / branch-table)

Статус: **read-only evidence, 2026-11-23**. Продуктовый код, тесты, карты,
`progress_scope.json`, `workflow_state.md` не менялись; LLM, Telegram, SSH и
деплой не выполнялись; статусы не поднимаются. Это **не** независимый MEM-07
и **не** VERIFIED: документ даёт SQL-числа и таблицу ветвей, решение остаётся
за Reviewer/PM.

## 0. Вход, режим, провенанс

| Что | Значение |
|---|---|
| Snapshot | `C:\Users\main\.config\opencode\WorkspaceData\accept\p0-hc\snapshot-2.58.225.db` |
| SHA-256 | `b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7` (совпал с пином `inputs-r1.md`) |
| Размер | 4 721 844 224 B |
| Схема | `PRAGMA user_version = 48`; `journal_mode = wal` |
| Целостность | `PRAGMA quick_check = ok` (отдельный прогон, 116.6 с) |
| As-of | `max(smart_messages.timestamp) = 1795187666 = 2026-11-20T15:14:26Z` |
| Чат | `-1002661910336` (primary P0-HC) |
| Код-якорь | production `2.58.225` @ `1b7d43333b5be8fcbceff2fc82ff8436e5947e9d` |
| Режим | `file:...?mode=ro` + `PRAGMA query_only=ON`; ни одной записи |

Снимок — predeploy-копия 2.58.225; production продолжил работу после as-of.
Пин эффективной конфигурации (`effective-config.json`) подтверждает
`GRAPH_RAG_ENABLED=true`, `GRAPH_RAG_FACTS_LIMIT=10`. Значения
`GRAPH_TIME_DECAY_HALF_LIFE_DAYS=60`, `GRAPH_TIME_DECAY_FLOOR=0.1`,
`GRAPH_FACTS_PER_USER_QUOTA=50` взяты как factory defaults: в SQLite-снимке
нет runtime hot-override, поэтому это **не** доказательство effective override.

### 0.1. Ключевые счётчики

| Объект | Значение |
|---|---:|
| `smart_messages` | 2 087 571 (2022-12-07 … 2026-11-20T15:14:26Z) |
| `graph_facts` | 33 424 |
| `graph_facts.status='confirmed'` | 32 133 |
| `graph_facts` (tentative / unconfirmed / chat_meme / dossier_portrait) | 376 / 715 / 145 / 55 |
| `graph_facts_fts` (все чаты) | 34 867 |
| `smart_messages_fts` (все чаты) | 2 100 590 |
| `graph_facts_vec_rowids` | 31 704 (94.9 % от 33 424) |
| `smart_archive_rowids` / `smart_archive_facts` | 0 / 0 |
| `nodes` / `edges` | 35 397 / 74 934 |
| `mca_episodes` | 212 |
| `mca_experience_episodes` | 3 435 |
| `protected_facts` | 1 |
| `users_meta` | 170 |

### 0.2. Провенанс фактов (это важнее гистограммы)

| Поле | Есть | Доля от 33 424 |
|---|---:|---:|
| `target_user` | 1 033 | 3.1 % |
| `subject_ref_id` | 7 513 | 22.5 % |
| `speaker_author_id` | 930 | 2.8 % |
| `tg_message_id` | 1 091 | 3.3 % |
| `source_ids` | 681 | 2.0 % |
| `subject_ref_id` без `target_user` | 6 856 | 20.5 % |
| `message_timestamp IS NULL` | 23 167 | **69.3 %** |

То есть у большинства фактов нет ни `target_user`, ни `tg_message_id`, ни
`source_ids`; год факта в выдаче берётся из `COALESCE(message_timestamp,
created_at)`. Это определяет весь G1 ниже.

## 1. G1 — гистограмма годов, факты/эпизоды, пустые окна

### 1.1. Корпус сообщений (2 087 571)

| Год | Сообщений | Доля |
|---|---:|---:|
| 2022 | 21 383 | 1.0 % |
| 2023 | 314 090 | 15.0 % |
| 2024 | 382 046 | 18.3 % |
| 2025 | 810 831 | **38.8 %** |
| 2026 | 559 221 | 26.8 % |

Корпус **не** 2026-доминирован: самый плотный год — 2025. Поэтому
«2026-доминирование» не объясняется плотностью сообщений; оно появляется на
уровне фактов и их `rag_ts`.

### 1.2. Факты по разным основаниям года

| Основание | 2022 | 2023 | 2024 | 2025 | 2026 | NULL |
|---|---:|---:|---:|---:|---:|---:|
| `message_timestamp` | 96 | 1 419 | 1 762 | 3 891 | 3 089 | 23 167 |
| `rag_ts = COALESCE(message_timestamp, created_at)` | 96 | 1 419 | 1 762 | 3 891 | **26 256 (78.6 %)** | 0 |
| `created_at` | 0 | 0 | 0 | 0 | 33 424 | 0 |
| `last_confirmed_at` | 0 | 0 | 0 | 0 | 33 424 | 0 |
| `history_import`, `message_timestamp` | 96 | 1 419 | 1 762 | 3 891 | 1 759 | 0 |
| не-`history_import`, `message_timestamp` | 0 | 0 | 0 | 0 | 1 330 | 0 |

`created_at` и `last_confirmed_at` у **всех** фактов лежат в
`2026-08-19T18:40:02Z … 2026-11-20T14:09:47Z`. Поэтому гистограмма по
`created_at` даёт 100 % 2026 и не является мерой возраста содержания. Рабочая
мера — `rag_ts`; у 23 167 фактов (69.3 %) `message_timestamp` NULL, и они
попадают в 2026 через `created_at`.

### 1.3. Сверка с артефактом 10.11

Старые годы совпадают **точно**: 96 / 1 419 / 1 762 / 3 891. Рост с 10.11
(22 889 → 33 424, +10 535) целиком лёг в 2026-бакет `rag_ts`
(15 721 → 26 256, +10 535); старые годы не изменились. Доля 2026 выросла с
68.7 % до **78.6 %**, но знаменатель другой, поэтому это не like-for-like
повтор, а сверка старой части и арифметическое разложение роста.

### 1.4. Эпизоды, рёбра, окна

| Серия | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|
| `mca_episodes.event_start_ts` | 2 | 93 | 92 | 9 | 16 |
| `mca_episodes.discovered_at` | 0 | 0 | 0 | 0 | 212 |
| `edges.last_updated` | 0 | 0 | 0 | 0 | 74 934 |
| `summary_source_windows.window_from` | 0 | 0 | 0 | 0 | 28 |
| `mca_experience_episodes.created_at` | 0 | 0 | 0 | 0 | 3 435 |

Эпизоды — единственная серия, старая по содержанию (2023/2024 — 87.3 %), но
их всего 212 на 2.09 млн сообщений. Все 212 имеют
`mapping_status='unmapped'`; `message_keys_json` непуст у 212,
`claims_json` — у 148, `participants_json` — у 212; `mca_story_episode_links`
— 213.

## 2. Статические эффекты

### 2.1. Decay: half-life 60, floor 0.1

Код 2.58.225: `_effective_weight` (`summary_memory.py:1141-1177`) применяет
decay **только** для `policy='operative'`; `historical`/`auto` возвращают вес
без возрастного множителя (`_HISTORICAL_POLICIES`, строка 984). База возраста
— `last_confirmed_at`, а не `message_timestamp`.

| Метрика | Значение |
|---|---|
| Подтверждённых фактов | 32 133 |
| Возраст от `last_confirmed_at` | min 0.04 / p10 2.59 / p50 43.13 / p90 76.11 / max 92.86 дней |
| Множитель `0.5^(age/60)` | min 0.3421 / p50 0.6076 / max 0.9995 |
| `w_eff` | min 0.1 / p50 0.2901 / max 0.9988 |
| Попаданий в floor 0.1 | **308 / 32 133 (0.96 %)** |
| Top-100 по weight vs по `w_eff` | совпало 59 / 100 |
| Контрфактическая база `rag_ts` | floor 9 065 / 32 133 (28.2 %), в т.ч. **7 168 / 7 168 старых (2022–2025) = 100 %** |

Вывод по ветви: статический множитель существует (41 из top-100 по весу
смещается), но **как штраф за старое содержание он на этом снимке не
работает**: у всех старых фактов `last_confirmed_at` = 2026, поэтому floor
почти не срабатывает. Контрфактическая строка показывает, что было бы при
базе `message_timestamp`; это не текущий код. Фактический top-k после
cosine/FTS не измерялся.

### 2.2. Бонус свежести 12.0

`_TYPED_RECENCY_BONUS = 12.0` (`mca_retrieval_context.py:484`), начисляется
при `sent_at` и возрасте < 365 дней (`:1407`). На измеренных путях он
**выключен**:

- direct RAG: `preserve_channel_order=True` (`direct_chat_service.py:15417`)
  уходит в `_channel_native_order` и не вызывает `typed_rank_score`;
- episode path: `no_age_bias=True` (`direct_chat_service.py:11192`).

Контрфактически бонус был бы доступен 25 376 / 32 133 фактам (79.0 %) в
пределах 365 дней, но это не активный механизм. Другие потребители
(`memory_search`/`dig` с дефолтными каналами) не прогонялись.

### 2.3. Квота 50 как граница истории

`GRAPH_FACTS_PER_USER_QUOTA=50` (`settings.py:3039`); `_enforce_user_quota`
(`summary_memory.py:5078`) и `get_quota_victim` (`database.py:12400`) считают
только `target_user`.

| Метрика | Значение |
|---|---:|
| `target_user IS NOT NULL` | 1 033 (3.1 %) |
| `target_user IS NULL` | 32 391 (96.9 %) |
| Именованных групп `target_user` | 58 |
| Максимум active confirmed в группе | 10 |
| Групп с active ≥ 50 | **0** |
| `archived_fact` | **0** |
| Истёкших confirmed на as-of | 5 950 |
| `protected_facts` | 1 |

Для контекста: `subject_ref_id`-групп 66, максимум active 748, 27 групп ≥ 50,
но квота к ним не применяется — её ключ `target_user`. Итог: на этом снимке
квота **не является** границей истории; более того, она структурно
неприменима к 96.9 % фактов.

### 2.4. Профиль «10 самых свежих»

Статически воспроизведён порядок `get_user_context_facts`
(`database.py:12686-12742`): `operative` — `weight DESC, created_at DESC`;
`whole` — `valid_now DESC, weight DESC, rag_ts DESC, id DESC`; плюс
`historical`-multiperiod с годовой квотой `limit//5` и добором
непривязанной истории (`:12955-13105`).

| Метрика | Значение |
|---|---:|
| `subject_ref_id`-групп с ≥ 10 active | 34 |
| `operative` top-10 = 10/10 2026 | **34 / 34** |
| `whole` top-10 = 10/10 2026 | **34 / 34** |
| `historical` multiperiod ≥ 2 лет | 34 / 34 |
| `historical` ровно 5 разных лет | 34 / 34 |
| legacy `target_user`-групп с ≥ 10 active | 1 |
| legacy `operative` / `whole` 10/10 2026 | 1 / 1 |

`historical`-пример (все 34 группы): 2026×6 + 2025 + 2024 + 2023 + 2022, но
5 из 10 строк — **непривязанная история чата** (`unattributed=1`), а не факты
о человеке. Старые импортированные факты не имеют `subject_ref_id`/
`target_user`, поэтому `whole` не даёт им многолетнего покрытия. Это
статический SQL-порядок, а не фактический вызов retrieval.

### 2.5. FTS и эпизоды

FTS не содержит годового предиката: `search_messages_fts`
(`database.py:9463-9535`) фильтрует только по `chat_id` и опциональным
`since_ts/until_ts`. Нейтральный высокочастотный токен (не тема acceptance;
текст не выводится) дал:

| FTS | Всего совпадений | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|---:|
| `smart_messages_fts` | 120 926 | 1 037 | 14 113 | 20 864 | 51 733 | 33 179 |
| `graph_facts_fts` | 462 | 0 | 1 | 1 | 10 | 450 |

Старые годы в message-FTS доступны; это подтверждает, что FTS-индекс не
отсекает 2022–2024. Эпизоды — см. §1.4: старые, но малочисленные; их
достижимость в реальном запросе не измерялась.

### 2.6. Летописец: density-window и graph slice

Все сообщения: 55 020 30-минутных бакетов, максимум 2 648 сообщений
(`2025-08-05T12:30Z`), среднее 37.94; top-10 бакетов — 2025×7, 2026×3; top-3
бакета держат 0.31 % сообщений.

Нейтральный токен, **точная** плотность (без stride): top-5 —
2026-09-02T18:00 (72), 2024-11-12T12:00 (54), 2026-08-25T07:00 (52),
2024-11-12T13:30 (50), 2026-09-02T17:30 (47). То есть точные плотные окна —
2024/2026.

Тот же токен через **код-алгоритм** `lore_dense_dialogs`
(`database.py:9865-9945`): при 120 926 совпадениях `max_scan=300` даёт
stride 404 и 299 сэмплов; top-3 окна — 2022-12-15T14:00, 2022-12-27T05:30,
2023-01-05T18:00, **по 1 совпадению**. Причина: stride-сэмпл равномерен по
потоку совпадений, а не по времени; в плотном бакете ожидается <1 сэмпла,
поэтому бакеты tie на 1, а tie-break «раннее окно» выбирает старые годы.
Это структурный артефакт для высокочастотных тем; acceptance-тема и её
230 340 совпадений не измерялись.

Graph slice: `lore_graph_slice` сканирует первые 2 000 узлов по `id`
(`database.py:9756`) — 5.65 % от 35 397. К ним примыкает 50 450 / 74 934
рёбер (67.3 %); `fact_id` есть у 10 126 из них; связанные факты — **10 083 ×
2026 + 43 NULL**, ни одного 2022–2025. То есть graph-slice структурно
2026-only по провенансу фактов; тематический матч не измерялся.

## 3. Branch-table

Полная машиночитаемая таблица — `time05-branch-table.csv`; ниже сжатая.

| Ветвь | Вердикт | Что измерено | Что not_measured |
|---|---|---|---|
| G1 гистограмма/плотность | **CONFIRMED** | старые 96/1 419/1 762/3 891; `rag_ts` 2026 26 256 (78.6 %); NULL 23 167 (69.3 %); корпус 2025 38.8 % | точный знаменатель 10.11 (22 889) не этот снимок |
| Decay 60/0.1 | **REJECTED как штраф за старое**; статический множитель confirmed | floor 308/32 133 (0.96 %); top-100 overlap 59/100; контрфактическая база `rag_ts` floor 9 065 (28.2 %), старые 7 168/7 168 | фактический top-k после cosine/FTS |
| Freshness 12.0 | **REJECTED** на direct/episode | direct RAG `preserve_channel_order=True`; episodes `no_age_bias=True`; контрфактически 25 376/32 133 (79.0 %) | другие потребители (`memory_search`/`dig`) |
| Квота 50 | **REJECTED** как граница | max active `target_user` 10; групп ≥ 50 — 0; `archived_fact` 0; `target_user` NULL 96.9 % | будущий рост; 1 protected fact |
| Профиль 10 свежих | **CONFIRMED** для operative; whole не многолетний; historical — через непривязанный добор | 34/34 operative 10/10 2026; 34/34 whole 10/10 2026; 34/34 historical 5 лет (5/10 unattributed) | фактический вызов retrieval; scope `_person_scope_clause` полностью |
| FTS | **CONFIRMED**: годового предиката нет, старые годы в индексе | 2 100 590 строк; токен 120 926: 2022 1 037 … 2025 51 733 | latency год-окна `dig` |
| Эпизоды | **CONFIRMED**: пул старый, не 2026-доминированный, но мал | 212; 2023 93, 2024 92, 2025 9, 2026 16; все unmapped | достижимость/ранжирование эпизодов |
| Летописец density-window | **CONFIRMED** структурно; stride-артефакт | точные top-5 2024/2026; stride top-3 2022/2022/2023 по 1; graph-slice 2026-only | acceptance-тема и её окно; тематический graph match |
| Vector leg | **NOT MEASURED** | vec rowids 31 704 (94.9 %); `smart_archive` 0 | локальный SQLite без `vec0`; KNN/cosine не исполнялись |

## 4. Контроль порядка работ

| Событие | Факт |
|---|---|
| Root-cause artifact | добавлен **2026-11-10**, коммит `db3bf22f8` (`git log --diff-filter=A`) |
| Close-out копия | добавлена **2026-11-19**, коммит `cd6cd28eb` |
| Первый релиз исправления TIME-03 | **2.58.220**, 2026-11-20, `d03027b1` |
| Этот снимок | 2.58.225, **после** 2.58.220 |

Артефакт первопричины существует до исправления; это единственное, что
здесь утверждается про порядок. Документ **не** утверждает, что фикс
работает, и не закрывает VMQ-TIME-05: снимок уже post-fix, поэтому его
числа — текущее поведение, а не pre-fix baseline.

## 5. Ограничения / not_measured

1. Только read-only SQL; LLM, Telegram, deploy, SSH, product code не
   запускались.
2. Локальный Python SQLite не содержит `vec0`: `graph_facts_vec`/
   `smart_archive` векторные payload'ы не читались; KNN/cosine не исполнялись.
3. Query-level состав top-k после cosine/FTS не воспроизводился; измерены
   статические множители и SQL-порядок.
4. Runtime hot-override для decay/quota не в SQLite-снимке; использованы
   factory defaults 60/0.1/50 и запиненные флаги.
5. Знаменатель 10.11 (22 889) — другой снимок; сверены старые годы и
   арифметика роста, а не полный like-for-like прогон.
6. Профиль `historical` — статическая SQL-репродукция годовой квоты и
   fallback, не фактический вызов `_user_context_facts_multiperiod`; scope
   измерен по `subject_ref_id`, без полного `_person_scope_clause`.
7. FTS/density-пробы используют нейтральный высокочастотный токен, а не тему
   acceptance; текст сообщений и имена не выводятся.
8. Снимок — predeploy 2.58.225 as-of 2026-11-20T15:14:26Z; production
   продолжил работу после этой точки.

## 6. Артефакты и точные запросы

- `time05-sql-analysis.json` — все числа, 19 точных SQL-записей в `queries`,
  branch-table, limitations.
- `time05-year-histograms.csv` — все годовые серии.
- `time05-branch-table.csv` — полная branch-table.
- `time05-sql-analysis.py` — воспроизводимый read-only скрипт (открывает
  `mode=ro`, `query_only=ON`).

Ключевое выражение года (совпадает с `_search_graph_facts`):

```sql
CAST(strftime('%Y', COALESCE(NULLIF(message_timestamp,0), created_at),
              'unixepoch') AS INT)
```

Основные запросы (полные версии — в JSON `queries`):

```sql
-- counts
SELECT COUNT(*) FROM smart_messages WHERE chat_id = ?;
SELECT status, COUNT(*) FROM graph_facts WHERE chat_id = ? GROUP BY status;

-- G1
SELECT CAST(strftime('%Y', COALESCE(NULLIF(message_timestamp,0), created_at),
                     'unixepoch') AS INT) y, COUNT(*) c
FROM graph_facts WHERE chat_id = ? GROUP BY y ORDER BY y;

-- decay
SELECT id, weight, last_confirmed_at, message_timestamp, created_at
FROM graph_facts WHERE chat_id = ? AND status = 'confirmed';

-- quota
SELECT target_user, COUNT(*) total,
       SUM(status='confirmed' AND (expires_at IS NULL OR expires_at > ?))
         AS active_confirmed
FROM graph_facts WHERE chat_id = ? AND target_user IS NOT NULL
GROUP BY target_user ORDER BY active_confirmed DESC;

-- FTS (нейтральный токен)
SELECT COUNT(*) FROM smart_messages_fts
JOIN smart_messages m ON m.id = smart_messages_fts.rowid
WHERE smart_messages_fts MATCH ? AND m.chat_id = ?;

-- density
SELECT timestamp/1800 AS b, COUNT(*) c
FROM smart_messages WHERE chat_id = ? GROUP BY b ORDER BY c DESC LIMIT 20;
```
