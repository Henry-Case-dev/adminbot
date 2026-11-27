# VMQ-MEM-07 — повторный замер на выложенной сборке 2.58.256 (2026-11-27)

Роль: DevOps, evidence-only. Продуктовый код, карта, `progress_scope`, настройки, прод-БД и
Telegram не менялись; deploy/рестарт не выполнялись. Провайдерских вызовов (embed/LLM/rerank) —
**0**; ни одной сгенерированной эмбеддинги. Прод-доступ — только публичный `GET /healthz`
(HTTP, без SSH); временных файлов на хосте не создавалось. Все чтения БД — read-only архив
`mode=ro&immutable=1` + `PRAGMA query_only=ON`; архив не изменялся (sha256 сверен до/после
работы, совпал).

Замер **продолжает** `evidence/vmq-mem/remeasure-2026-11-25.md` (RC1–RC7 на 2.58.241) и
`evidence/vmq-mem/reviewer-independent-comparison.md` (независимое сравнение 5 классов на
2.58.225). Их измерения не переписываются и не повторяются: взяты те же 8 сценариев, те же
запросы, тот же архив, тот же подсчёт метрик — изменены только SHA кода и добавлены три
измерения, которых в прежних артефактах не было (frozen-clock A/B, admission-диагностика,
исполнение векторной ноги на сохранённых векторах).

## 0. Идентичность и окружение

| Что | Значение | Класс |
|---|---|---|
| Прод версия | `2.58.256`; `/healthz` → 200 `{"status":"ok","version":"2.58.256"}` (2026-11-27T~05:30Z) | production |
| Прод SHA | `c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c` (`APP_VERSION = "2.58.256"` в этом коммите) | production |
| Код прогонов | отдельный worktree, detached `c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c`, `git status` пустой | controlled |
| Архив | `WorkspaceData/accept/p0-hc/snapshot-2.58.225.db`, 4 721 844 224 B, sha256 `b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7` — **тот же** архив, что в сравнении 2.58.225 (хеш сверен сейчас) | controlled |
| Данные архива | schema `user_version=48`, 130 таблиц, `graph_facts=34 867`, `graph_facts_vec=31 704` (`vec0 float[3072] cosine`, чат `-1002661910336` = 30 435), `smart_messages=2 100 590`, `lore_stories=16`, `mca_stories=213` | controlled |
| Индекс-поколение в архиве | `graph_facts_vec` gen1, `provider=generativelanguage.googleapis.com`, `model=gemini-embedding-001`, `dims=3072`, `preprocessing=casefold-strip-v1`, `status=active`, `config_revision=adopt1:…` | controlled |
| Провайдер на машине замера | нет: `MemoryManager._embed` бросает (заглушка), контроль-плоскость в прогоне не вызывалась | controlled |
| Прежняя точка сравнения | 2.58.225 @ `1b7d43333b5be8fcbceff2fc82ff8436e5947e9d`, тот же архив, 2026-11-22T16:29:20Z | controlled |

Рабочие команды (пути сокращены):

```text
git worktree add --detach <WorkspaceData>/worktrees/.../vmq-onto-01-... c974d3b8
python probe/memory-row-probe-2.58.256.py                 # 8 сценариев, wall clock
python probe/memory-row-probe-2.58.256-frozen-clock.py    # time.time() = 1795364960 (2026-11-22T16:29:20Z)
python probe/vector-leg-replay-probe-2.58.256.py          # векторная нога на сохранённых векторах
curl -s https://<prod>/healthz                            # 200 2.58.256
```

---

## 1. Машиночитаемый результат

```json
{
  "row": "VMQ-MEM-07",
  "slice": "VMQ-MEM",
  "verdict": "NOT_SATISFIED",
  "verdict_reason": "Сравнение пяти классов независимо воспроизведено на выложенной сборке и на том же архиве, но приёмочные числа строки не достигнуты, а два класса ухудшились против 2.58.225; полный путь с эмбеддингом запроса на машине замера не исполним.",
  "candidate": "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c",
  "deployed_version": "2.58.256",
  "class": "controlled",
  "archive": {
    "path": "WorkspaceData/accept/p0-hc/snapshot-2.58.225.db",
    "sha256": "b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7",
    "bytes": 4721844224,
    "same_archive_as_2_58_225_comparison": true
  },
  "comparison_vs": {
    "version": "2.58.225",
    "sha": "1b7d43333b5be8fcbceff2fc82ff8436e5947e9d",
    "measured_at_utc": "2026-11-22T16:29:20Z",
    "artifact": "plans/features/vmq-onto-01/evidence/vmq-mem/reviewer-independent-comparison.json"
  },
  "per_class": {
    "A1_auto": {"delivered_rows": 12, "delivered_years": {"2026": 12}, "coverage": 0.20, "relevance_broad": 0.833, "relevance_strict_shiz": 0.083, "same_as_2_58_225": true},
    "A1_historical": {"delivered_rows": 12, "delivered_years": {"2026": 12}, "coverage": 0.20, "coverage_2_58_225": 0.40, "relevance_broad": 0.917, "relevance_strict_shiz": 0.25, "relevance_strict_2_58_225": 0.083, "period_kept": 4, "period_kept_2_58_225": 1, "appended_rows": 2, "appended_years": {"2026": 2}, "appended_years_2_58_225": {"2024": 1}, "fact_3775_accepted_not_appended": true, "same_as_2_58_225": false},
    "A1P_auto": {"delivered_rows": 12, "delivered_years": {"2026": 12}, "coverage": 0.20, "relevance_broad": 0.417, "relevance_strict_shiz": 0.25, "same_as_2_58_225": true},
    "A1P_historical": {"delivered_rows": 12, "delivered_years": {"2026": 12}, "coverage": 0.20, "coverage_2_58_225": 0.40, "relevance_broad": 0.50, "relevance_strict_shiz": 0.417, "relevance_strict_2_58_225": 0.333, "period_kept": 5, "period_kept_2_58_225": 4, "appended_rows": 2, "appended_years": {"2026": 2}, "appended_years_2_58_225": {"2025": 1}, "same_as_2_58_225": false},
    "B_retell": {"delivered_rows": 12, "delivered_years": {"2024": 2, "2026": 10}, "coverage": 0.40, "relevance": 0.167, "appended_years": {"2024": 2}, "episode_channel_candidates": 10, "lore_hits": 5, "lore_total": 14, "lore_coverage": 0.357, "lore_coverage_2_58_225": 0.214, "lore_ids_new": [7, 8], "same_as_2_58_225": false},
    "C_person": {"delivered_rows": 12, "delivered_years": {"2026": 12}, "coverage": 0.20, "relevance": 0.417, "persona_card_facts": 5, "persona_card_links": 0, "persona_card_years": {}, "relations_delivered": 0, "same_as_2_58_225": true},
    "D_conflict_2025": {"delivered_rows": 12, "delivered_years": {"2025": 2, "2026": 10}, "coverage": 1.0, "chronological_accuracy": 0.167, "relevance": 0.25, "target_message_60823_delivered": false, "period_pool_rows": 12, "period_pool_rows_2_58_225": 20, "period_rows_in_target_before_cap": 92, "appended_ids": [7491, 6095], "same_as_2_58_225": true},
    "E_diana_years": {"delivered_rows": 12, "delivered_years": {"2026": 12}, "coverage": 0.20, "relevance_broad": 0.50, "relevance_strict_diana_relation": 0.083, "appended_years": {"2026": 1}, "same_as_2_58_225": true}
  },
  "vector_leg": {
    "period_fill_vector_leg_this_run": "embed_unavailable",
    "period_fill_vector_leg_2_58_225": "compat_not_proven",
    "period_fill_vector_rows_this_run": 0,
    "admission_state_this_run": "compatible",
    "admission_class_this_run": "ADMITTED_COMPATIBLE",
    "admission_state_2_58_225": "insufficient",
    "admission_class_2_58_225": "COMPATIBILITY_UNKNOWN",
    "admission_reason_2_58_225": "compat_not_proven",
    "compat_blocker_removed": true,
    "residual_blocker": "embed_unavailable — у машины замера нет провайдера эмбеддингов; это свойство окружения замера, не сборки",
    "replay_execution": {
      "transport": "вектор запроса подменён сохранённым вектором индекса (0 провайдерских вызовов)",
      "vector_leg": "ok",
      "vector_rows": {"A1_historical": 28, "A1P_historical": 28, "B_retell": 22, "D_conflict_2025": 32, "E_diana_years": 32},
      "knn_ms": {"A1_historical": 322.267, "A1P_historical": 341.43, "B_retell": 341.736, "D_conflict_2025": 341.853, "E_diana_years": 344.855},
      "self_knn_distance": 0.0,
      "period_pool_years": {"A1_historical": {"2025": 1, "2026": 29}, "A1P_historical": {"2025": 2, "2026": 28}, "B_retell": {"2024": 1, "2026": 26}, "D_conflict_2025": {"2025": 24}, "E_diana_years": {"2024": 1, "2025": 1, "2026": 30}},
      "caveat": "вектор — сохранённая точка того же пространства, не эмбеддинг запроса; метрики доставленного блока этого прогона несопоставимы с базовым прогоном и в per_class не используются"
    },
    "production_rows_verified_from_existing_artifact": {
      "artifact": "plans/features/vmq-onto-01/evidence/mem-next-2.58.255/prod-row1.json",
      "period_fill_rows": 32,
      "vector_leg": {"ok": 27, "error": 5},
      "vector_rows_ge_1": 22,
      "vector_rows_max": 26,
      "admission_state": {"compatible": 32},
      "window_utc": ["2026-11-25T04:12:55Z", "2026-11-26T20:32:49Z"],
      "build_note": "строки относятся к сборкам 2.58.243–2.58.255 (окно до рестарта 2.58.256 в 2026-11-27T01:09:05Z); это прод-подтверждение линии релиза, а не замер процесса 2.58.256"
    }
  },
  "provider_calls": {"embed": 0, "llm": 0, "rerank": 0, "successful": 0},
  "unverifiable": [
    {
      "item": "полный путь retrieve() с эмбеддингом запроса на этом архиве",
      "precondition": "доступный машине замера провайдер эмбеддингов той же MSI (model=gemini-embedding-001, dims=3072, preprocessing=casefold-strip-v1); в проде он есть, на машине замера — нет",
      "impact": "числа per_class ниже — путь FTS/DB (как и в сравнении 2.58.225), они сопоставимы между сборками, но не характеризуют KNN-половину"
    },
    {
      "item": "L1 memory_scope / response_act и Writer/Telegram-ответ",
      "precondition": "LLM-ключ и живой ход; в этот прогон не входят (как и в прежние)",
      "impact": "политики auto/historical — управляемый вход, а не решение L1"
    }
  ],
  "evidence_refs": [
    "plans/features/vmq-onto-01/evidence/mem07-2.58.256/memory-row-2.58.256-frozen-clock.json",
    "plans/features/vmq-onto-01/evidence/mem07-2.58.256/memory-row-2.58.256-live.json",
    "plans/features/vmq-onto-01/evidence/mem07-2.58.256/vector-leg-replay-2.58.256.json",
    "plans/features/vmq-onto-01/evidence/mem07-2.58.256/diff-vs-2.58.225.txt"
  ]
}
```

---

## 2. Числа и дискриминатор каждого числа

Дискриминатор — признак, который отличает «изменилось из-за выложенного кода» от «изменилось
из-за данных/времени/окружения». Здесь он усилен двумя контролями:

1. **тот же архив** (sha256 совпал до и после) и **те же 8 запросов** — данные и вопросы не менялись;
2. **frozen clock** — `time.time()` зафиксирован на момент прежнего замера (2026-11-22T16:29:20Z,
   `1795364960`), поэтому TTL/`expires_at`-фильтры видят тот же «сейчас». Прогон live и frozen
   совпали по всем метрикам (различие только в карточке персоны: 4 против 5 фактов — это TTL,
   снятый 5-дневной разницей часов, а не код).

| Класс / метрика | 2.58.225 | 2.58.256 | Δ | Дискриминатор |
|---|---:|---:|---|---|
| A1 `auto` покрытие | 0.20 (2026:12) | 0.20 (2026:12) | = | воспроизведено побайтово (тот же базовый срез) |
| A1 `historical` покрытие | **0.40** (2024:1, 2026:11) | **0.20** (2026:12) | −0.20 | код: `kept` 1→4, но `append`-бюджет `top_k//5=2` заняли строки 2026 (30524, 9552), строка 3775 (2024) принята и **не добавлена** |
| A1 `historical` strict `шиз` | 0.083 | 0.25 | +0.17 | тот же append: в блок попали 2 строки с буквальным «шиз» вместо общей «конфы» |
| A1P `auto` покрытие | 0.20 | 0.20 | = | — |
| A1P `historical` покрытие | **0.40** (2025:1, 2026:11) | **0.20** (2026:12) | −0.20 | код: `kept` 4→5, бюджет 2 заняли 2026 (30524, 20593) вместо 5908 (2025) |
| A1P `historical` strict | 0.333 | 0.417 | +0.08 | то же изменение состава append |
| B покрытие | 0.40 (2024:2, 2026:10) | 0.40 (2024:2, 2026:10) | = | append 4249+3893 (2024) идентичен |
| B периодный пул (годы) | {2022:1, 2023:1, 2024:2, 2026:12} | {2023:1, 2024:3, 2025:1, 2026:11} | состав | код: RC4 (стемы/стоп-слова) + RC3 (окно) меняют состав пула; доставка не изменилась |
| B episode-канал (lore) | 3/14 = 0.214 | **5/14 = 0.357** | +0.14 | код: RC1/RC7 — вернулись истории 7 и 8 (2022); наблюдалось и на frozen clock |
| C покрытие / релевантность | 0.20 / 0.417 | 0.20 / 0.417 | = | базовый срез идентичен |
| C карточка персоны | 5 фактов, 0 связей, 0 лет | 5 фактов, 0 связей, 0 лет (frozen) | = | live-прогон даёт 4 факта — только TTL; на одном clock значения совпадают, код карточки не менялся (`get_persona_card`/`_person_scope_clause` — diff только аддитивный `facts_meta`/alias) |
| D годы доставки | 2025:2, 2026:10 | 2025:2, 2026:10 | = | доставленные id те же |
| D хронологическая точность | 2/12 = 0.167 | 2/12 = 0.167 | = | append-пара идентична (7491, 6095) |
| D целевое сообщение 60823 | не доставлено | не доставлено | = | в кандидатах fact-блока отсутствует |
| D периодный пул | 20 строк, cap-drop 12 | 12 строк, cap-drop 4 | состав | код: RC3 окно по годам — `rows_in_target` до обрезки 50→92, `dropped_out_of_target_year` 78→36; на доставку не повлияло |
| E покрытие / strict | 0.20 / 0.083 (2026:12) | 0.20 / 0.083 (2026:12) | = | — |
| `period_fill.vector_leg` | `compat_not_proven` | **`embed_unavailable`** | смена кода отказа | admission теперь `compatible/ADMITTED_COMPATIBLE`; отказ переехал с совместимости на отсутствие эмбеддера у машины замера |
| `period_fill.vector_rows` | 0 | 0 | = | нет эмбеддера запроса (см. §3) |
| `vector_admission` | `insufficient` / `COMPATIBILITY_UNKNOWN` / `compat_not_proven` | **`compatible` / `ADMITTED_COMPATIBLE` / `admitted=true`** | снят блокер | 2.58.241 SIMPL-01..07: `resolve_index_compat` сравнивает MSI (модель+dims+preprocessing) и не требует пробы при смене провайдера/ключа; на 2.58.225 при совпавшем MSI без durable-допуска выставлялось `compat_not_proven` + `needs_probe` |

**Могло ли число отличаться на старой сборке.** Для покрытия/доставки — только за счёт кода: архив,
запросы и часы зафиксированы, поэтому все совпадения (`A1 auto`, `A1P auto`, `B`, `C`, `D`, `E`)
означают, что выложенный диапазон эти числа не сдвинул, а расхождения (`A1/A1P historical`, `B`
episode, `B`/`D` состав пула) вызваны именно им. Для `vector_leg`/`admission` — да, могло и DID:
на 2.58.225 тот же вызов на том же архиве даёт `insufficient/compat_not_proven`, на 2.58.256 —
`compatible/ADMITTED_COMPATIBLE`.

Источник различия в коде (diff `1b7d4333..c974d3b8`, только релевантные файлы):
`services/mca_retrieval_context.py` +712/−76, `services/summary_memory.py` +360/−31,
`services/llm_client.py` +67/−23 (`git diff --numstat`); RC1–RC7 вошли в 2.58.243,
MSI/провайдерная семантика — в 2.58.240/241.

---

## 3. Векторная нога: что теперь доказано, а что нет

### 3.1 Блокер совместимости снят (измерено)

На том же архиве, тем же вызовом `retrieve()` и той же конфигурацией идентичности:

| | 2.58.225 | 2.58.256 |
|---|---|---|
| `resolve_index_compat('graph_facts_vec')` | `state=insufficient`, `class=COMPATIBILITY_UNKNOWN`, `reason=compat_not_proven`, `action=retry_canary` | `state=compatible`, `class=ADMITTED_COMPATIBLE`, `reason=""`, `action=none`, `admitted=true` |
| `period_fill.vector_leg` | `compat_not_proven` | `embed_unavailable` |
| `period_fill.vector_rows` | 0 | 0 |
| `period_fill.knn_ms` | `null`, reason `vector_leg_unavailable` | 0.006–0.012 ms (замер вызова, который не дошёл до KNN) |

Причина в коде: в 2.58.225 при совпавшем MSI, но без валидного durable-допуска (допуск был
привязан к прежнему провайдеру) выставлялось `compat_not_proven` и требовалась проба; в 2.58.256
совпадения MSI достаточно (`COMPAT_INSTANT`/`ADMITTED_COMPATIBLE`), смена API-шлюза совместимость
не ломает. Это ровно тот дефект окружения, из-за которого строка стояла в `REVIEW`.

### 3.2 Нога исполняется и возвращает строки (измерено на сохранённых векторах, 0 вызовов провайдера)

Транспорт эмбеддинга заменён сохранённым вектором индекса (реальная точка того же пространства,
3072, `graph_facts_vec`); остальной путь — выложенный код без изменений (`retrieve()` →
`period_fill` → `MemoryManager.period_fill_candidates` → `MATCH … k=…` → JOIN `graph_facts`).

| Сценарий | `vector_leg` | `vector_rows` | `knn_ms` | self-KNN distance | годы периодного пула |
|---|---|---:|---:|---:|---|
| A1 `historical` | ok | 28 | 322.3 | 0.0 | {2025:1, 2026:29} |
| A1P `historical` | ok | 28 | 341.4 | 0.0 | {2025:2, 2026:28} |
| B retell | ok | 22 | 341.7 | 0.0 | {2024:1, 2026:26} |
| D conflict 2025 | ok | 32 | 341.9 | 0.0 | {2025:24} |
| E Diana years | ok | 32 | 344.9 | 0.0 | {2024:1, 2025:1, 2026:30} |

`self-KNN distance = 0.0` — вектор источника является ближайшим соседом самому себе, то есть
индекс и пространство целы, а не «похожий мусор». `vector_pool_miss=0` во всех пяти.

**Ограничение этого измерения (важно):** вектор — сохранённая точка, а не эмбеддинг запроса,
поэтому доставленный блок и его метрики в этом прогоне смещены к источнику вектора; в §2 они не
используются. Переносимые выводы — только: нога исполняется на выложенном коде, SQL/индекс
работают, `vector_rows>0`, `vector_leg=ok`, `knn_ms` измеряется. Наблюдение для карты: даже при
работающей ноге 32-соседство «Дианы» — 30/32 из 2026, поэтому E-класс одной ногой не
исправляется.

### 3.3 Прод: нога возвращает строки (проверено по существующему артефакту, не мой замер)

Из `evidence/mem-next-2.58.255/prod-row1.json` (собран 2026-11-27T02:46Z, read-only SQL по живой
БД) пересчитано сейчас: 32 durable-строки `period_fill`, `vector_leg` ok 27 / error 5,
**`vector_rows>=1` в 22 строках** (максимум 26), `vector_admission.state=compatible` во всех 32,
окно `2026-11-25T04:12:55Z…2026-11-26T20:32:49Z`. То есть в проде нога реально возвращает строки.
Это окно относится к сборкам 2.58.243–2.58.255 (до рестарта 2.58.256 в 2026-11-27T01:09:05Z);
замер процесса именно 2.58.256 в этом проходе не делался (SSH не открывался).

### 3.4 Что осталось непроверенным и при каком предусловии

Полный путь с эмбеддингом **запроса** на этом архиве не исполним: у машины замера нет
провайдера эмбеддингов (обе прежние попытки — `apinet.cloud`/Google — упирались в отказ
провайдера/геоблок). Предусловие: доступный маршрут эмбеддингов той же MSI. До него все числа §2
— путь FTS/DB (как и в сравнении 2.58.225), что позволяет сравнивать сборки между собой, но не
сертифицирует KNN-половину приёмки.

---

## 4. Что изменилось против сравнения 2.58.225 (сводка)

| Утверждение | Статус |
|---|---|
| Блокер совместимости `compat_not_proven` снят на том же архиве | **измерено сейчас** (admission compatible, 5/5 периодных сценариев) |
| Векторная нога исполняется и возвращает строки на выложенном коде | **измерено сейчас** на сохранённых векторах; в проде — по существующей durable-выборке (22/32) |
| Episode-канал B: 3/14 → 5/14 lore-историй | **измерено сейчас** (frozen clock, тот же архив) |
| A1/A1P `historical`: покрытие 0.40 → 0.20 | **измерено сейчас**: регрессия по приёмочной метрике; причина — бюджет append 2 при `kept` 4–5 |
| D: цель 2/12, сообщение 60823 не доставлено | **измерено сейчас**: без изменений |
| E: 2026-only | **измерено сейчас**: без изменений; 32-соседство пула тоже 30/32 из 2026 |
| C: карточка 5 фактов / 0 связей / 0 лет | **измерено сейчас** (frozen clock): без изменений |
| Полный KNN-путь запроса | **не измерено** (предусловие §3.4) |
| L1 `memory_scope`/`response_act`, Writer/Telegram | **не измерено** (как и раньше) |

## 5. Провайдерские вызовы и безопасность

| Прогон | embed | LLM | rerank | успешных |
|---|---:|---:|---:|---:|
| memory-row live (8 сценариев) | 0 | 0 | 0 | 0 |
| memory-row frozen clock (8 сценариев) | 0 | 0 | 0 | 0 |
| vector-leg replay (8 сценариев) | 0 (транспорт заменён) | 0 | 0 | 0 |
| `/healthz` | 0 | 0 | 0 | — |

SSH к проду не открывался (0 коннектов) → fail2ban-риска нет. Прод не изменялся: единственный
запрос — публичный `HEAD/GET /healthz`. Секретов, ключей и значений настроек в артефактах нет.

## 6. Ограничения

1. Архив — копия 21.11.2026 (schema 48), а не живая БД; числа зависят от этой копии.
2. Все прогоны — путь FTS/DB без эмбеддинга запроса, кроме §3.2, где транспорт заменён
   сохранённым вектором (метрики блока несопоставимы, см. §3.2).
3. `now` заморожен только в frozen-прогоне; live-прогон отличается карточкой персоны (TTL).
4. Тексты доставленных фактов присутствуют в raw JSON (усечённые, ≤220 символов, формат прежнего
   артефакта `reviewer-independent-comparison.json`) — это диагностическое содержимое для сверки,
   не для внешней публикации.
5. Карта требований и `progress_scope.json` не изменялись; статус строки остаётся за
   Orchestrator/Reviewer.

## 7. Гигиена

- Локально: worktree на `c974d3b8` удалён после прогонов (`git worktree remove`, без `--force`);
  каталог прогона закрыт и удалён; архив `snapshot-2.58.225.db` не изменялся (sha256 до/после
  `b907d4c1…` совпал).
- Прод: 0 SSH-коннектов, 0 временных файлов, 0 записей.
- Проверки: `python -m py_compile` трёх probe-файлов — см. `MANIFEST.sha256`.
