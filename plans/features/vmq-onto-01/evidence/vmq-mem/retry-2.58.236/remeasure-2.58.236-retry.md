# VMQ-MEM-07 retry — 2.58.236 snapshot, после окна провайдера

- **Роль:** DevOps, read-only. Новый snapshot не создавался; настройки/код/Telegram/Writer не трогались.
- **Время (UTC):** 2026-11-23 05:56:10 → 06:01:55 (один SSH-коннект).
- **Деплой:** production **2.58.238** @ `b81ec52aa`; измерение — code anchor **2.58.236** @ `e0cc93246`
  (как в предыдущем retry, для like-for-like; разница 2.58.237/238 — M5A/M5B stage/grouping, retrieval не менялся).
- **Итог:** **провайдер embeddings снова недоступен** → `vector_leg=error`, `vector_rows=0`;
  KNN-попытка зафиксирована по времени, но строк не вернула. Остановлено, повторов в сессии нет.

## 1. Snapshot (без изменений)

| Параметр | Значение |
|---|---|
| Путь | `/tmp/vmq236/snapshot-2.58.236.db` |
| Размер | **5 230 022 656 B** (совпадает) |
| sha256 | **`2b4b24a8f837365e82e451898e67585b525d9c072e24eabdf1b121a45c2f7336`** (совпадает) |
| `user_version` / таблиц | **48** / 130 |
| Чат | **2 091 081** сообщений (`-1002661910336`) |
| `quick_check` | **ok** |
| Метод | harness работал на копии `work-retry.db` (удалена trap-ом); snapshot не мутировался |

Новый 5+ GB snapshot не создавался.

## 2. Провайдер / vector leg

| Факт | Значение |
|---|---|
| `EMBED_API_FAILED` | **26** (`component=embeddings`, `stage=embed_api`, `error_json={"type":"LLMTransportError"}`, `reason_code=provider_unavailable`) |
| `vec` | `{"available": true, "dim": 3072, "ok": true}` |
| `vector_admission` (D) | **`ADMITTED_COMPATIBLE`**, `admitted=true`, `proven=true` |
| `period_fill.vector_leg` (D) | **`error`** |
| `vector_rows` | **0** |
| `knn_ms` | **5156.26** (попытка была) |
| `fts_ms` | 1.958 |
| `vector_unavailable_reason` | `error` |
| `vector_message_candidates` | 0 во всех классах |

Т.е. схема/индекс совместимы (admission proven), но KNN не отдаёт строк, потому что embedding-провайдер
недоступен. Это **не** FTS-подмена: FTS-нога имеет отдельные счётчики (`fts_ms`, `fts_words_*`).

## 3. Классы (без изменений относительно предыдущего retry)

| Класс | RAG rows/years | topic (shiz/konfa/conflict/relation) | Old episodes chars/years/msgs | Vector |
|---|---|---|---|---|
| A1 creative | 10 / {2026:10} | 1/8/1/0 | 3338 / {2025:20, 2026:12} / 32 | — |
| A1P plain | 10 / {2026:10} | 7/2/0/0 | 6619 / {2023:58, 2026:9} / 67 | — |
| A2 generic | 10 / {2026:10} | 0/0/0/0 | 4101 / {2025:25} / 25 | — |
| B retell | 10 / {2026:10} | 2/0/0/3 | 3965 / {2025:27, 2026:14} / 41 | — |
| C person | 10 / {2026:10} | 0/0/0/0 | 8363 / {2025:19, 2026:62} / 81 | — |
| **D conflict 2023** | 10 / **{2023:2, 2026:8}** | 0/0/0/0 | 1805 / {2023:18} / 18 | **error / 0 / 5156 ms** |
| **E relations** | 10 / {2026:10} | 0/0/0/6 | 6695 / **{2024:63}** / 63 | — |
| T2 event | 10 / {2026:10} | 0/0/0/0 | 2362 / {2025:21} / 21 | — |
| T3 current | 10 / {2026:10} | 0/2/1/0 | 4128 / {2025:44} / 44 | — |

Дельта к предыдущему retry: **нулевая** по всем классам (детерминированный snapshot/harness).
Coverage/relevance/chronology не изменились: RAG-годы в основном 2026, кроме D (2 строки 2023);
E в RAG 2026-only, но old episodes 2024:63.

## 4. Ограничения / RFL

1. Embedding-провайдер недоступен → KNN-факты (`rows>0`, релевантность) не получены; это внешний RFL,
   не дефект продукта. Повтор в этой сессии не выполнялся (по инструкции).
2. L1/Writer/Telegram не запускались; delivered answer не измерялся.
3. `raw-retry.json` содержит chat-идентификаторы (ключи курсоров/поля chat_id), но **не** тексты
   сообщений и не имена: участник/событие анонимизированы harness-ом (P1/E1).
4. Snapshot retained: `/tmp/vmq236/snapshot-2.58.236.db`, 5 230 022 656 B, sha выше.
   Событие удаления: независимый Reviewer binding / следующий VMQ-релиз.
