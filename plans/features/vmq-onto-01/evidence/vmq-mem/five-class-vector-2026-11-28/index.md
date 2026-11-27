# VMQ-MEM-07 — пятиклассовое сравнение с ИСПОЛНЕННОЙ векторной ногой (2.58.259)

Дата: 2026-11-27 (UTC). Роль: Builder-lane, READ-ONLY, только evidence.
**Это не вердикт Reviewer и не approval.** Строка VMQ-MEM-07 остаётся REVIEW до
независимого подтверждения. Артефакт закрывает конкретный пробел предыдущего
прогона: `_vec_available=false`, `vector_leg=embed_unavailable`, `vector_rows=0`.

## 0. Идентичность прогона

| Что | Значение |
|---|---|
| Код под тестом | `1defb4e05fc3ed5cd1566b46af4eac0abd73a814` — 2.58.259, **точный HEAD прода** на 2026-11-27T14:52Z (recon), рабочее дерево clean |
| Worktree кода | `WorkspaceData/worktrees/.../fct-s3-2-58-259-283094bf500a-36555664` (detached 1defb4e05) |
| Исходный архив | `snapshot-2.58.225.db`, sha256 `b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7`, 4 721 844 224 B |
| Чат / сообщений | `-1002661910336` / **2 087 571** (годы 2022–2026, как в recon прода) |
| Компактный снимок | `compact-v49.db`, sha256 **`df58fc5e3e18835da7cd665ba0a6d6427d8d1effaa913903997b7db7bd6a7f26`**, 622 170 112 B |
| Схема снимка | `PRAGMA user_version = **49**` (исходник v48 + аддитивная миграция v49 `self_diag_samples`; таблицы памяти/retrieval не менялись) |
| Содержимое снимка | graph_facts 33 424 (только этот чат), graph_facts_vec **30 435** (покрытие 0.9106), FTS перестроен (33 424), lore 14, smart_messages 2 087 571 (только timestamp), реестр поколений и служебные таблицы |
| Векторный индекс | vec0 0.1.9, `float[3072]`, distance=cosine; `_vec_int8=false` (точный float-MATCH; int8 в проде — coarse-стадия, реранжируемая теми же float-векторами) |
| Провайдер эмбеддингов | **`https://api.nano-gpt.com/v1`**, `gemini-embedding-001`, 3072; 37 embed-вызовов, LLM 0, rerank 0 |
| Лимиты | `limit = 10`, period pool 32, slots `10//5 = 2` |
| Замер | `2026-11-27T15:20:53Z`; детерминизм 11/11 (два прогона на сценарий) |
| SSH | **1 коннект** (только recon; основного прогона на проде не было) |

### 0.1. Факты recon прода (2026-11-27T14:52Z) — и поправка к премиссе задачи

* HEAD `1defb4e05`, tree clean; `PRAGMA user_version = 49`; DB 6 870 556 672 B + WAL 38 480 832 B.
* `graph_facts`: 42 517 строк этого чата; `graph_facts_vec` всего 44 335 строк.
* **Активное поколение `graph_facts_vec` — generation 1**, provider
  `generativelanguage.googleapis.com`, fingerprint `96f80838…`, endpoint
  `e42d6fd4c65855c2`, dims 3072. Gen2 относится к `smart_archive` и в статусе
  `superseded`, не к `graph_facts_vec`. То есть прод сейчас обслуживает **то же
  поколение/пространство векторов**, что и снимок 2.58.225; «gen2
  graph_facts_vec» в постановке не подтверждается фактической БД.
* `EMBEDDING_BASE_URL=https://apinet.cloud/v1`; `embedding_quota_state`: все
  группы `exhausted` (`parked kind=spend est=utc_day_end`).
* Проверка провайдеров с этой машины: `apinet.cloud` → **503** «No available
  channel for model gemini-embedding-001»; Google-direct ключ → geo-block
  400/401; `api.nano-gpt.com` → **200, 3072 dims**. nano-gpt уже зарегистрирован
  в проде как embedding-маршрут (generation 4 `smart_archive`, provider
  `api.nano-gpt.com`), т.е. это легитимный gateway того же MSI, а не подмена
  модели.

## 1. Что изменено относительно прогона five-class-2026-11-28

* Те же **11 сценариев**, те же запросы и те же SQL-оракулы (определения классов
  не менялись).
* Включена и реально исполнена векторная нога: `sqlite_vec` загружен на
  read-only соединении, `MemoryManager` активирован без `initialize()`
  (dim=3072, `_vec_available=true`; никаких DROP/CREATE/backfill/записей).
* Запросные эмбеддинги — живые (nano-gpt), допуск поколения — **продуктовый**
  `resolve_index_compat` (MSI, provider-agnostic), не харнесс-override:
  `state=compatible`, `class=ADMITTED_COMPATIBLE`, MSI `e540d4ad890e121d`,
  durable admission `space=e540…`, `conn=a934…`, `checked=12, mean=1.0`.
* Данные — то же поколение архива, что в предыдущем прогоне, поэтому
  `delivered.ids` сравнимы построчно (но не совпадают: изменился сам путь).

## 2. Векторная нога: числа

Каждый сценарий: базовый retrieval `channels=("vector",)` → продуктовый KNN
(`base_knn_calls=1`, `base_embed_calls=1` в каждом из 11×2 прогонов). Для
7 сценариев с `replace_allowed=true` дополнительно исполнена периодная
векторная нога (продуктовые `knn_ms`/`fts_ms` из `period_fill`-статистики).

| сценарий | base channels | base KNN | base_ms | period `vector_leg` | `vector_rows` | `knn_ms` | `fts_ms` |
|---|---|---|---:|---|---:|---:|---:|
| A1_creative_auto | `["vector"]` | 1 | 4259.8 | не вызывалась (auto, replace=false) | — | — | — |
| A1_creative_historical | `["vector"]` | 1 | 1940.3 | **ok** | 22 | 1617.5 | 14.0 |
| A1P_plain_auto | `["vector"]` | 1 | 1959.2 | не вызывалась | — | — | — |
| A1P_plain_historical | `["vector"]` | 1 | 2070.3 | **ok** | 24 | 1538.0 | 6.3 |
| B_retell_historical | `["vector"]` | 1 | 1938.4 | **ok** | 31 | 1443.5 | 3.2 |
| C_person_auto | `["vector"]` | 1 | 2732.5 | не вызывалась | — | — | — |
| C_person_historical | `["vector"]` | 1 | 2197.2 | **ok** | 30 | 3047.9 | 6.0 |
| C_person_dative_auto | `["vector"]` | 1 | 1943.1 | не вызывалась | — | — | — |
| D_conflict_2025 | `["vector"]` | 1 | 2050.4 | **ok** | 30 | 1542.9 | 4.4 |
| E_views_years_historical | `["vector"]` | 1 | 1961.8 | **ok** | 30 | 1514.0 | 4.4 |
| NEG_control | `["vector"]` | 1 | 3046.9 | **ok** | 28 | 1564.9 | 11.7 |

* Всего продуктовых KNN-вызовов `_knn_graph_facts` за прогон: **23** (22
  сценарных + 1 extra-probe relations); embed-вызовов 37 (только query-эмбеддинги;
  кэш на read-only не пишется и не читается — продукт честно идёт в API).
* `base_ms` включает embed+KNN и первый холодный вызов (первый сценарий 4.3 s);
  стабильные значения 1.9–3.0 s. `knn_ms` — только продуктовое измерение
  периодного KNN (embed+KNN), 1.44–3.05 s.
* Отдельно проверена осмысленность выдачи (не случайный набор): оракульные
  precision C = 1.00 (10/10) при базовой доле оракула 2 294/33 424 = 6.9%;
  D = 0.90 при 9/33 424 = 0.03%; A1/A1P = 0.10–0.70 при 108/33 424 = 0.3%.
  Случайный KNN таких чисел не даёт; смешение пространств исключено.

## 3. Те же 11 сценариев: метрики (вектор) против предыдущего прогона (FTS)

`prev` = `five-class-2026-11-28` (FTS/DB, `_vec_available=false`);
`vector` = этот прогон. Coverage/precision считаются по тем же оракулам.

| сценарий | доставленные годы (vector) | prev годы | coverage prev → vector | precision prev → vector | old ≤2025 prev → vector | lost_material_years (vector) |
|---|---|---|---:|---:|---:|---|
| A1_creative_auto | 2026×10 | 2026×10 | 0.25 → 0.25 | 0.10 → 0.10 | 0 → 0 | 2023,2024,2025 |
| A1_creative_historical | 2023×1, 2026×9 | 2024×1, 2026×9 | 0.50 → 0.50 | 0.20 → 0.20 | 1 → 1 | 2024,2025 |
| A1P_plain_auto | 2026×10 | 2026×10 | 0.25 → 0.25 | **0.30 → 0.60** | 0 → 0 | 2023,2024,2025 |
| A1P_plain_historical | 2023×1, 2026×9 | 2025×1, 2026×9 | 0.50 → 0.50 | **0.40 → 0.70** | 1 → 1 | 2024,2025 |
| B_retell_historical | 2025×1, 2026×9 | 2025×1, 2026×9 | 0.40 → 0.40 | n/a → null | 1 → 1 | — |
| C_person_auto | 2026×10 | 2026×10 | 0.20 → 0.20 | **0.60 → 1.00** | 0 → 0 | 2023,2024,2025 |
| C_person_historical | 2026×8 | 2026×8 | 0.20 → 0.20 | **0.50 → 1.00** | 0 → 0 | 2023,2024,2025 |
| C_person_dative_auto | 2026×10 | 2024×1, 2025×2, 2026×7 | **0.60 → 0.20** | **0.40 → 0.90** | **3 → 0** | 2023,2024,2025 |
| D_conflict_2025 | 2025×10 | 2025×10 | 0.33 → 0.33 | **0.50 → 0.90** | 10 → 10 | — |
| E_views_years_historical | 2025×1, 2026×9 | 2025×1, 2026×9 | 0.40 → 0.40 | 0.60 → 0.50 | 1 → 1 | 2022,2023,2024 |
| NEG_control | 2024×1, 2026×9 | 2025×2, 2026×8 | 0.50 → 0.50 | 0.00 → 0.00 | 2 → 1 | 2023,2025 |

Что это значит по существу:

* Векторная нога **не изменила** governing-критерий «обычный вопрос не хуже
  творческого»: A1P 0.60/0.70 против A1 0.10/0.20; асимметрия прежней матрицы
  Builder снова не воспроизводится.
* Заметно выросла точность попадания в оракул: C (0.60→1.00), C-hist
  (0.50→1.00), D (0.50→0.90), A1P (0.30/0.40→0.60/0.70).
* Хронология в основном **не улучшилась**: coverage не изменился у A1/A1P/B/C/E/D;
  2022–2024 по-прежнему не достаются (E: lost 2022–2024; A1: 2023–2025 и т.д.).
* Регрессия формулировки: дательный падеж C (`охарактеризуй Васю`) стал
  **хуже по покрытию**: 0.60 → 0.20, старых строк 3 → 0 — вектор вынес 10/10
  фактов 2026 года. Это отдельный продуктовый факт, не отмена D1.
* D: precision 0.90, `ref_hit_ratio` **1.00 (9/9)** и `chronology_target_share`
  **1.00** — precision (9/10) и ref_hit (9/9) намеренно не смешиваются (см. §6).

## 4. `delivered_ids_sha256` по сценариям (для сверки Reviewer'ом)

sha256 от `json.dumps(delivered.ids, separators=(",",":"))` (порядок сохраняется).

| сценарий | `delivered_ids_sha256` | prev (FTS) префикс |
|---|---|---|
| A1_creative_auto | `4fc8866eff11f52795101792afb1b15a2399bf6c179c5abe365521d4a5e2d42c` | b51eabeb5f8996fd |
| A1_creative_historical | `3eaa3a864ea4116ef726866df1f62f6f00238e75e04c39fe84ce6972fb85f18b` | 15333c15c5d9c987 |
| A1P_plain_auto | `e0fb001ce8adbf4c57357516ed3c4a2f31cde8ca2c8931ce8b85b499fae99dbb` | cf477bd6056363a1 |
| A1P_plain_historical | `c6dcb0ecccfbe0118dcd881bcce05db6842d1b496d8cefbb214fe700954fa43e` | a8bc9627a634c842 |
| B_retell_historical | `b9cee0ae14484a6aaeab64b9b5f24ecc70051ef792672b9dc2652429a6317097` | 0e3c5c8f2ec854a1 |
| C_person_auto | `76befe11f776ba534f49421d1e42ee2e83005f8f922d57b624da3461f2f44f8d` | 4012837df900a390 |
| C_person_historical | `563593e607b78d8504e2a386b715aa04a75524cef464ca8804754695ec4c51e1` | 22dc423354a0e208 |
| C_person_dative_auto | `495d2820d9d512450bc6b34897a7e458263f03865bc5cdd8e3c54ebc3b77cb4b` | 154cfe2fc5ee6358 |
| D_conflict_2025 | `181702d569ae5b72021b4964cd5ddb93e6e16293d4611831c7ef82e62a53c74d` | 7a72bbae683beb6a |
| E_views_years_historical | `6304df70798585a6f13bd7b5cf978a80cf72169ccb25f35e9bfe11ead5280572` | 780690361939ece4 |
| NEG_control | `9b2388e663ebab0507f8fcb426014bfda83079e0adbc4643e4c5eb3f00549074` | 20cda5adf3a194a3 |

Полные `delivered.ids` по каждому сценарию — в JSON (`runs.<name>.delivered.ids`).

## 5. Дифференциальный контроль D1 — теперь в JSON, не только в прозе

`d1_control` / `runs.C_person_historical.profile_diff`:

```
pre_rows                                 = 10
period_fill_rows_dropped_by_profile      = [22512, 5726]
rows_after_drop                          = 8
profile_meta_rows                        = 16, origins {bot_direct_reply: 16}
as_is_added_ids                          = []            (+0)
neutralized_added_ids (origin=chat_history) = [24628, 24090]   (+2)
removed_by_profile                       = [22512, 5726]
```

То есть на 2.58.259 профильный шаг по-прежнему удаляет уже принятые
`period_fill`-строки (22512, 5726) ДО фильтра origin, а сам профиль (16 строк,
все `bot_direct_reply`) отбрасывается `BOT_ORIGINS`. D1 остаётся
(pre-existing; этот прогон его не исправляет и не должен). Влияние на класс C
в `historical`: 8 строк, coverage 0.20, новых профильных строк 0.

## 6. Поправки по замечаниям Reviewer (только отчёт/JSON)

| ID | Что сделано |
|---|---|
| W4 `unbacked_relation_rows` | Добавлен `unbacked_relation_rows_db`: те же relation-строки перепроверены по `graph_facts.source_ids/tg_message_id/subject_ref_id`. В этом прогоне meta- и DB-счётчики совпали (A1 1/1, E 1/1, D 2/2 и т.д.), но формулировка исправлена: meta-счётчик измеряет **перенос провенанса** (`_rag_meta_from_record` не несёт `source_ids`), а не отсутствие источника. Пример ревьюера (id 24067) в этой выдаче не доставлялся. |
| W5 пустой оракул | `precision_on_oracle = null` для класса B (нет факт-оракула), а не 0.0. В JSON: B `precision_on_oracle: null`, `ref_hit_ratio: null`. |
| W6 precision vs ref_hit | Не смешиваются: D precision = 0.90 (9/10), `ref_hit_ratio` = 1.00 (9/9), `chronology_target_share` = 1.00. В тексте 9/9 больше не называется precision. |
| W7 D1 в JSON | См. §5: `d1_control` + `profile_diff` с as-is/neutralized id. |
| W8 `thin_base` | В JSON `metric_caveats.thin_base`: ветка не покрыта, во всех сценариях `usable_base_rows >= 5`; числа это не затрагивает, но при переиспользовании probe на тонком base он измерит не прод-путь. |
| W2/W3 (независимость, L1/Writer) | Не закрываются этим артефактом: исполнение снова Builder-lane, L1/Writer не наблюдались. Остаётся ограничением строки до независимого прогона Reviewer'ом. |

## 7. Негативные контроли и устойчивость

1. **Nonsense-запрос**: 10 строк, `precision_on_oracle = 0.00`, попаданий в
   чужие оракулы 0 — счётчик строк не доказательство, precision различает.
2. **Детерминизм**: 11/11 сценариев дают идентичные `delivered.ids` при
   повторном прогоне (включая живые embed-вызовы); `delivered_ids_sha256`
   воспроизвёлся между двумя полными прогонами.
3. **Чужой класс**: редкие объяснимые попадания (A1P → 30549; B → 18344;
   D → 6430, 7285 — многосубъектные факты); массовой подмены классов нет.
4. **Вещественность вектора**: см. §2 (precision против базовой доли оракула);
   плюс `_knn_graph_facts` реально вызывался 23 раза, `vector_rows > 0`,
   `knn_ms` записан продуктовой инструментацией.

## 8. Ограничения (честно)

1. **Шлюз эмбеддингов**: запросные векторы построены `api.nano-gpt.com`
   (gemini-embedding-001, 3072), потому что основной маршрут `apinet.cloud`
   отвечал 503, а прямой Google-ключ geo-blocked. Продуктовый допуск
   (`resolve_index_compat`, MSI) считает шлюз провенансом, а не пространством;
   высокая оракульная точность подтверждает совместимость эмпирически, но это
   **не** проверка «запрос через Google-direct». Ограничение зафиксировано.
2. **Данные**: поколение архива 2.58.225 (33 424 факта, 30 435 векторов), схема
   поднята до v49 аддитивной миграцией. Прод на recon содержит уже 42 517
   фактов; числа этого прогона — про то же поколение индекса, что обслуживает
   прод (generation 1), но не про его текущий прирост данных.
3. **Компактный снимок** собран из существующего read-only архива; исходный
   `snapshot-2.58.225.db` не изменялся. Компактный файл удалён после прогона;
   воспроизведение — `raw/build-compact-v49.py` + исходный sha256.
4. **int8-путь** не исполнялся (`_vec_int8=false`, точный float-MATCH): int8 в
   проде — coarse-стадия перед float-реранком, пространство/семантика те же.
5. **L1/Writer не наблюдались** (W3): `memory_scope`, `response_act` — входы
   harness; реальный Telegram-ход не исполнялся.
6. Один чат, один снимок; D-оракул мал (9 target-фактов), один факт = 0.1
   precision. `thin_base`-ветка не покрыта (§6).
7. Релевантность — SQL-оракул по тексту фактов, не человеческая разметка;
   для VMQ-TIME-07 размеченного эталона по-прежнему нет.

## 9. Гигиена

* SSH: **1** коннект (recon), без ретраев; прод не изменялся, файлов на проде
  не создавалось; основной прогон — локально на компактном снимке.
* Записей в БД: 0 (read-only, `query_only=ON`; попытки cache-store/quota
  отклонены read-only соединением и перехвачены продуктом).
* Временные файлы: probe, builder, компактный снимок (622 MB), recon-вывод и
  логи — удалены после сборки evidence; в артефактах только probe/builder,
  JSON, recon-текст и хэши. Worktree кода не изменялся.
* Секреты не печатались и не сохранялись.

## 10. Артефакты

| файл | что |
|---|---|
| `raw/probe-five-class-vector-2.58.259.py` | probe: те же 11 сценариев/оракулы + реальная векторная нога, D1-контроль, `ids_sha256`, `unbacked_db` |
| `raw/five-class-vector-2.58.259.json` | полный машиночитаемый результат (код/схема/снимок/вектор/метрики/D1/оракулы) |
| `raw/build-compact-v49.py` | сборка компактного v49-снимка из read-only архива (воспроизводимость) |
| `raw/prod-recon-2026-11-27.txt` | read-only recon прода: HEAD, schema, поколения, квоты (без секретов) |
| `sha256.txt` | sha256 артефактов и снимков |

**Итог для строки:** минимальный дополнительный прогон, запрошенный Reviewer'ом
(те же 11 сценариев/оракулы, окружение с эмбеддингами и vec0, снимок схемы
≥2.58.258, запись `vector_leg/vector_rows/knn_ms`, `delivered.ids` с хэшами),
**выполнен**. Векторная нога исполнена: `vector_leg=ok`, `vector_rows=22–31`,
`knn_ms=1443–3048` на 7 сценарных прогонах плюс base KNN на всех 11. Вердикт
по строке остаётся за независимым Reviewer'ом.
