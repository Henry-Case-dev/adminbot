# VMQ-MEM-07 re-measure на 2.58.236 — summary

- **Роль:** DevOps, read-only. Продукт/настройки/ACL не менялись; production не перезапускался.
- **Release:** `e0cc932469e92fb0c79aa3ef4f7045e85257e695` / **2.58.236**, schema 48, chat `-1002661910336`.
- **Окно (UTC):** recon 17:02:21Z; snapshot 17:03:55Z; probe 17:04–17:10Z.
- **Harness:** `vmq-mem/harness-2026-11-15/probe.py` (sha256 `c574f37c…`), запуск на production venv
  против копии БД и clone deployed-кода.
- **Не VERIFIED:** evidence для независимого Reviewer/PM; acceptability — за requirement map.

## 1. Snapshot 2.58.236

| Параметр | Значение |
|---|---|
| Путь (production) | **`/tmp/vmq236/snapshot-2.58.236.db`** |
| Размер | **5 230 022 656 B** |
| sha256 | **`2b4b24a8f837365e82e451898e67585b525d9c072e24eabdf1b121a45c2f7336`** |
| `quick_check` | **ok** |
| `user_version` / таблиц | **48** / 130 |
| `smart_messages` | **2 104 878** (в чате **2 091 081**) |
| min/max id, ts | 1 / 2 427 106; 2022-12-07 → 2026-11-22T17:03:40Z |
| WAL/sidecars | `-wal`/`-shm` удалены (0 B); `SNAP_WAL=0` |
| Метод | SQLite backup API из `mode=ro` + `query_only=ON`, 14.3 s |
| vec0-таблицы | `smart_archive`, `graph_facts_vec`, `graph_facts_vec_g1`, `smart_archive_g1` (наличие подтверждено) |

Почему не локальный путь: harness жёстко привязан к Linux-хосту (`APP=/var/www/admin_bot` в `probe.py`/`entities.py`)
и production venv; перенос 5.2 GB бинарника через агентский транспорт нецелесообразен. Snapshot оставлен на
production `/tmp` с lifecycle (см. `run-meta.md`).

## 2. Vector leg / KNN

| Параметр | 2.58.225 (prior) | **2.58.236 (сейчас)** |
|---|---|---|
| `vec.available` | false | **true** (`dim=3072`) |
| `vector_admission` | — | **`ADMITTED_COMPATIBLE`, `admitted=true`, `proven=true`** |
| `period_fill.vector_leg` | `compat_not_proven` | **`error`** |
| `vector_rows` | 0 | **0** |
| `knn_ms` | `None` | **4647.31** (попытка KNN; `fts_ms=6.012`) |
| `vector_unavailable_reason` | `vector_leg_unavailable` | **`error`** (провайдер embeddings) |
| `vector_message_candidates` (old_episode) | 0 | **0** (все классы) |

**Что изменилось:** блокер совместимости снят — vec0 доступен, admission `compatible/proven`. Но в окне
прогона **embedding-провайдер недоступен**: 5× `EMBED_API_FAILED | component=embeddings | stage=embed_api |
error_json={"type":"LLMTransportError"} | reason_code=provider_unavailable`. Поэтому KNN не вернул строк
(`vector_leg=error`, `vector_rows=0`), а не из-за несовместимости схемы/индекса.

## 3. Классы формулировок (RAG-блок и эпизоды)

`rag.rows` = 10 во всех классах; `row_period_fill` = 0 везде, кроме D (=2).

| Класс | RAG: chars / years | row_topic (shiz/konfa/conflict/relation) | Old episodes: chars / years / msgs | Vector |
|---|---|---|---|---|
| `A1_creative_owner` | 1001 / {2026:10} | 1/8/1/0 | 3338 / {2025:20, 2026:12} / 32 | leg=None |
| `A1P_plain_twin` | 855 / {2026:10} | 7/2/0/0 | 6619 / {2023:58, 2026:9} / 67 | leg=None |
| `B_retell` | 1029 / {2026:10} | 2/0/0/3 | 3965 / {2025:27, 2026:14} / 41 | leg=None |
| `C_person_profile` | 1032 / {2026:10} | 0/0/0/0 | 8363 / {2025:19, 2026:62} / 81 | leg=None |
| `D_conflict_2023` | 1312 / **{2023:2, 2026:8}** | 0/0/0/0 | 1805 / {2023:18} / 18 | **leg=error, rows=0, knn=4647.31** |
| `E_relations_years` | 1020 / {2026:10} | 0/0/0/6 | 6695 / **{2024:63}** / 63 | leg=None |
| `T2_event_no_year` | 893 / {2026:10} | 0/0/0/0 | 2362 / {2025:21} / 21 | leg=None |
| `T3_current_state` | 642 / {2026:10} | 0/2/1/0 | 4128 / {2025:44} / 44 | leg=None |

`block_years` пуст во всех классах (RAG-блок без годовых маркеров); годовая картина видна только в
`row_years` и в `old_episode.block_years`.

## 4. Chronology / coverage

- **D_conflict_2023** (явный год 2023): `period_intent={kind:explicit_year, years:[2023], source:query_year}`,
  `rows_in_target=21`, `dropped_out_of_target_year=107`, `kept_in_target=7`, `selection_rows=7/kept=7`,
  `breadth_used=2`, `policy=auto`, `replace_allowed=1`. В RAG-выдаче 2 строки 2023 + 8 строк 2026.
- **E_relations_years**: RAG-строки только 2026 (`{2026:10}`), но old episodes — **2024:63**; годовой
  сдвиг в RAG сохраняется.
- **A1P** (plain twin) вытянул 2023-эпизоды (58 сообщений), A1 (creative) — только 2025/2026.
- **Coverage как метрика (0.20–0.40 в 2.58.225) не пересчитывалась**: для этого нужен `build_artifacts.py`
  с замороженными предикатами; здесь зафиксированы сырые годовые распределения, без подмены метрики.

## 5. Что осталось (RFL)

1. **Embedding-провайдер недоступен** в окне прогона (`LLMTransportError` → `provider_unavailable`):
   KNN-нога измерена как `error`, `vector_rows=0`. Это внешнее состояние, не дефект продукта; повтор при
   доступном провайдере даст `vector_rows>0`.
2. L1/Writer/Telegram **не запускались** (LLM-ключ/провайдер не задействовались намеренно) — delivered
   answer не измерялся; это RFL, не «ноль».
3. Метрики coverage/relevance/chronology в терминах 2.58.225 не пересчитаны (нет `build_artifacts`
   с замороженными предикатами); сравнимы только сырые факты.
4. Snapshot — на production `/tmp` (5.23 GB); sha/размер зафиксированы, lifecycle в `run-meta.md`.
