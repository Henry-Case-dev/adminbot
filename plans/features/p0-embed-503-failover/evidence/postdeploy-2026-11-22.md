# Postdeploy 2.58.230 — P0 EMBED-503-FAILOVER (адресный read-only разбор)

- Дата проверки: `2026-11-21T21:20:01Z`–`21:22:11Z` (локально 22.11.2026, +12).
- Хост: `192.255.209.205` (`vps159032-gqg`), checkout `/var/www/admin_bot`, unit `admin_bot`.
- Задача: `p0-embed-503-failover`; owner input `plans/owner_inputs/2026-11-22-p0-embed-postdeploy-corrective.md`.
- Машинный дубль: `postdeploy-2026-11-22.json`.
- Метод: один основной read-only SSH-сеанс + один короткий verify. `journalctl`, `systemctl`,
  read-only SQLite (`mode=ro` + `query_only`) и read-only SELECT в PG; deployed-код в памяти
  для alias-проб и temp-SQLite (`sqlite-vec`). Рестартов, записей в прод, изменений конфига и
  LLM-chat-вызовов не было. Секреты и пользовательские тексты не печатались.

## 1. Identity и процессы

| Поле | Факт |
|---|---|
| Deployed SHA | `d86bf66d408266c928e24714c2f5779a4ddf8ebe` |
| Branch | `release/p0-embed-503-failover-2.58.230` |
| `APP_VERSION` (AST) | `2.58.230` |
| tracked dirty | 0 |
| ActiveState / SubState | `active` / `running` |
| MainPID | **3041591** |
| Process start | `2026-11-21T18:39:27Z` (lstart 18:39:26) |
| NRestarts | **0** |
| InvocationID | `be49a16f665641ee9d2a6eceea7c2a69` |
| `/healthz` | 200 `{"status":"ok","version":"2.58.230"}` (21:20 и 21:22) |
| Процессы бота | ровно один: `3041591 /var/www/admin_bot/venv/bin/python bot.py` |
| Диск | 99G, used 35G, avail 59G (38%) |

Новых рестартов после выката не было. Ожидавшийся в задании `MainPID ~3012610` не подтверждён:
фактический PID — `3041591`. Все строки владельца за 20:34–20:48 принадлежат этому процессу и
deployed-коду, а не старому/второму процессу.

В журнале 18:35–21:35 присутствуют только:
`python[3041591]` (новый процесс, 9 544 строки), `python[3040657]` (старый 2.58.229 до 18:39:25,
390 строк), короткоживущие PID неудачных попыток выката 18:35 (`3040533`, `3040556`, …) и
startup-дети нового процесса (`3040087`…`3040492`, по 10 строк). Дублирующего worker нет.

## 2. Journal: counts и отделение старого кода

Окно `2026-11-21T18:35:00Z`–`21:35:00Z`, 10 122 строки.

| Метрика | Кол-во |
|---|---:|
| `embed transport error` | **113** |
| `LLMServerError` | 137 |
| `EmbeddingRetriesExhausted` (raw lines, включая traceback) | 33 |
| `graph backfill` | 13 |
| `deferred` | 34 |
| `embed leg unavailable` | **1** |
| `embed fallback served` | **2** |
| `embed rate limit` | **2** |
| `embed credential auth_failed` | **0** |
| `re-embedded` | 1 |
| `embed recovery tick` (INFO) | 0 |
| `503` (любой) | 129 |
| `ERROR` | 7 |

Первые/последние:
- `embed transport error`: первый `18:36:35` — **старый PID 3040657** (2.58.229), затем
  `18:37:04` (старый), первый новый — `18:39:38`; последний `21:09:49` (PID 3041591).
- `EmbeddingRetriesExhausted`: первый `18:37:04` (старый PID), последний `21:09:49` (новый).
- `embed fallback served`: только `18:39:40` (`fallback_1`, 50 items) и `18:39:45`
  (`fallback_2`, 50 items).
- `embed rate limit`: только `18:39:43` (`google_free_1`) и `18:39:49` (`google_free_2`).
- `embed leg unavailable`: только `18:39:38` (`primary`, cooldown 60 s).
- 7 `ERROR` — старый PID при остановке, `TelegramNetworkError` 18:41:21, anticliche 18:44;
  ни одной ошибки embedding-кода.

### Окно владельца 20:34–20:48

- **40** `embed transport error`, все `alias=primary | provider=apinet.cloud`,
  все PID `3041591`. По минутам: 20:34 — 11, 20:35 — 8, 20:36 — 1, 20:39 — 4, 20:47 — 4,
  20:48 — 12.
- Восстановлено ~10 логических операций (по 4 попытки каждая) + одна операция 20:49:00–11.
- 5 фактов сохранены text-only: `fact_id=37348` (20:36:02), `37349` (20:48:22),
  `37350` (20:48:46), `37351` (20:48:58), `37352` (20:49:11).
- 2 retrieval-операции ушли в FTS: `20:34:26` и `20:47:49`.
- 1 tick backfill: `20:39:47–20:39:58`, 4 попытки, `deferred processed=0`.

## 3. Реальные последовательности отказов

Интервалы между primary-попытками внутри операции: **~2.3 s, ~3.3 s, ~5.3 s**
(HTTP 503 ~1.7 s + backoff 1/2/4 s). Это ровно 4 попытки `_ATTEMPT_BUDGET=4`.

| # | Время UTC | Операция | Последовательность | Итог |
|---|---|---|---|---|
| 1 | 18:39:38–18:41:47 | startup graph backfill | primary 503 → `embed leg unavailable primary cooldown_s=60` → `fallback_1` 200 (50 items) → `google_free_1` 429 spend → `fallback_2` 200 (50 items) → `google_free_2` 429 spend → 18:41:23/28/38/47 primary 503 ×4 | 100 строк записаны через Google; 3-й батч `deferred (EmbeddingRetriesExhausted) processed=100`, обе Google-группы припаркованы до `2026-11-22T00:05Z` |
| 2 | 20:34:15–20:34:26 | live write/query | primary 503 ×4 (gaps 2.34/3.35/5.36) | `EmbeddingRetriesExhausted` → `graphrag RAG: FTS fallback`; fallback не пытался |
| 3 | 20:34:32–20:34:43 | live write | primary 503 ×4 | exhausted; fallback не пытался |
| 4 | 20:34:53–20:35:17 | live write | primary 503 ×8 (две операции подряд) | exhausted ×2; fallback не пытался |
| 5 | 20:35:51–20:36:02 | live fact | primary 503 ×4 | `fact_id=37348` text-only |
| 6 | 20:39:47–20:39:58 | 600 s tick | primary 503 ×4 | `graph backfill: deferred processed=0` |
| 7 | 20:47:38–20:49:11 | live facts/query | 5 операций ×4 primary 503 (20 попыток) | FTS fallback 20:47:49 + факты `37349`–`37352` text-only |
| 8 | 20:59:38–20:59:49 | 600 s tick | primary 503 ×4 | `deferred processed=0` |
| 9 | 21:09:38–21:09:49 | 600 s tick | primary 503 ×4 | `deferred processed=0` |

Ни в одной операции после 18:39:49 нет ни `embed fallback served`, ни `embed leg unavailable`,
ни `embed rate limit`, ни `auth_failed`.

## 4. Effective hot-config

| Alias | Host + path | Model | Quota group | Key source | Группа |
|---|---|---|---|---|---|
| `primary` | `apinet.cloud` `/v1` | `gemini-embedding-001` | `apinet_paid` (explicit) | hot | present |
| `fallback_1` | `generativelanguage.googleapis.com` `/v1beta/openai` | `gemini-embedding-001` | `google_free_1` (explicit) | hot | present |
| `fallback_2` | `generativelanguage.googleapis.com` `/v1beta/openai` | `gemini-embedding-001` | `google_free_2` (explicit) | hot | present |

- Pool size **3**; `_ATTEMPT_BUDGET=4`; `_PROVIDER_UNAVAILABLE_COOLDOWN_S=60`.
- Флаги deployed-кода: control plane **ON**, quota-group cooldown **ON**, quota parking **ON**,
  resume backoff **ON**, priority scheduler **ON**, adaptive concurrency **ON**,
  async batch **OFF**, admission/adoption **ON**.
- Hot-ключи прочитаны из PG read-only: `keys.embedding_*`, `models.embedding_*`.
  Все `updated_at` ≤ `2026-10-22`; **ни один embedding-ключ не обновлялся после старта процесса
  18:39:27**, т.е. effective config = персистентный снимок, hot-drift нет.
- Env процесса: `EMBEDDING_BASE_URL=https://apinet.cloud/v1`,
  `EMBEDDING_MODEL_NAME=gemini-embedding-001`; fallback-ключи заданы только hot-слоем.
  Значения ключей не печатались.

## 5. Credential health / quota

Таблицы `credential_health` в БД **нет** — health credentials живёт только in-memory
(`QuotaGroupRegistry._cred_health`). Персистентна только `embedding_quota_state`.

| Group | State | next_allowed_at | Note | updated_at |
|---|---|---|---|---|
| `google_free_1` | `exhausted` | `2026-11-22T00:05:00Z` | `parked kind=spend est=utc_day_end` | `18:39:43Z` |
| `google_free_2` | `exhausted` | `2026-11-22T00:05:00Z` | `parked kind=spend est=utc_day_end` | `18:39:49Z` |
| `primary`, `fallback_1`, `fallback_2`, `unknown` | `exhausted` | окт. 2026, уже в прошлом | исторические строки | 12–22.10.2026 |

Точные строки 429:
```
18:39:43.900 embed rate limit | group=google_free_1 | state=exhausted | kind=spend |
           retry_after=None | cooldown_s=19516.1 | parked=1 | 429_last_10m=1
18:39:49.353 embed rate limit | group=google_free_2 | state=exhausted | kind=spend |
           retry_after=None | cooldown_s=19510.6 | parked=1 | 429_last_10m=2
```

Runtime health по журналу: единственная парковка — `primary` на 60 s в `18:39:38`.
`auth_failed` — 0. После истечения 60 s primary снова healthy и больше не паркуется.

## 6. Почему Google fallback не обслужил 20:34–20:48

1. В 18:39:40/45 обе Google-ноги успешно отдали по 50 векторов (`embed fallback served`).
2. Сразу после каждой успешной пачки Google вернул **429 `kind=spend`**; обе группы
   припаркованы до `2026-11-22T00:05Z`.
3. `_pick_credential()` пропускает группы с `group_blocked=True`, поэтому единственным
   кандидатом остаётся `primary`.
4. `primary` отвечает 503. `_mark_transport_failure()` видит, что после исключения primary
   других пригодных ног нет, и при пустом `excluded` **возвращает False, не паркуя primary**.
5. Следующая итерация того же logical request снова выбирает primary (он всё ещё healthy и не
   excluded) → ещё 503. Так расходуются все 4 попытки. Следующая логическая операция повторяет
   те же 4 попытки, потому что primary так и не припаркован.

Это подтверждается журналом: 113 transport errors, но только **1** `embed leg unavailable`
(18:39:38). После 18:40:38 ни одной парковки primary, при этом 33 raw-строки
`EmbeddingRetriesExhausted` и 13 `graph backfill`-событий.

### Подтверждение дефекта `_mark_transport_failure` (source-level)

Deployed `d86bf66d4`, `services/embedding_control_plane.py`:

```python
next_available = self._pick_credential(
    pool, set(excluded) | {credential.alias}) is not None
if not next_available and not excluded:
    return False
excluded.add(credential.alias)
self._registry.mark_credential(alias, HEALTH_COOLDOWN, cooldown_s=60.0)
```

В цикле `embed()`:

```python
budget_left -= 1
self._mark_transport_failure(credential, pool, excluded)
if budget_left <= 0:
    break
if self._pick_credential(pool, excluded) is None:
    break
await asyncio.sleep(min(1.0 * 2 ** (stats.attempts - 1), 8.0))
```

`excluded` пуст в начале каждой новой logical operation. Если все остальные ноги
group-blocked, `next_available=False` и `excluded=∅` → early-return `False`: primary не
исключается и не паркуется, `_pick_credential(pool, excluded)` снова возвращает primary.
Это не «single-leg pool» (в пуле 3 credential'а; две ноги временно заблокированы), поэтому
сохранение bounded retry превращается в повторный штурм отказавшего endpoint каждую операцию.

**Вывод: подозрение владельца подтверждено.** Требуется минимальный фикс в
`_mark_transport_failure` (парковать/исключать упавшую ногу и при отсутствии других доступных
ног, сохраняя single-credential семантику только для реально одно-ключевого пула). Код в этом
прогоне не менялся.

## 7. Backlog before/after

| Метрика | T2 `18:39:53Z` | сейчас `21:20:01Z` / `21:22:11Z` | Δ |
|---|---:|---:|---:|
| `graph_facts` total | 36 068 | 36 561 | **+493** |
| eligible | 29 220 | 29 708 | +488 |
| `graph_facts_vec` rows | 31 814 | **31 814** | **0** |
| eligible без vec | 4 367 | **4 860** | **+493** |
| recent 24 h без vec | 1 185 | **1 463** | **+278** |
| новых фактов 24 h | — | 1 477 | — |
| `EMBED_API_DEFERRED` 24 h | 36 | 37 (rolling; последний `20:02:53`) | window-shift |
| `facts_text_only` 24 h | 154 | 148 (rolling; окно сдвинулось) | не улучшение |

- С момента выката **ни одна vec-строка не записана**: 31 814 = T2. Все 493 новых факта —
  text-only.
- Backfill/tick наблюдались в 20:29, 20:39, 20:59, 21:09; каждый — 4 primary-попытки,
  `deferred processed=0`. Backlog растёт, не уменьшается.
- `smart_archive` в этом прогоне не перемерялся (по T2 — 0/0).

## 8. Production functional check (read-only, temp DB)

### 8.1 Live alias probes (по одному POST, `max_retries=0`, `retry_statuses=()`)

| Alias | UTC | HTTP | Vector | L2 | MSI | Latency |
|---|---|---:|---:|---:|---|---:|
| `primary` | 21:22 | **503** | — | — | — | 1 678 ms |
| `fallback_1` | 21:22 | **200** | 3072 | 1.0 | `e540d4ad890e121d` | 352 ms |
| `fallback_2` | 21:22 | **200** | 3072 | 1.0 | `e540d4ad890e121d` | 269 ms |

То есть **в момент проверки Google-ключи реально работают**, хотя live-процесс считает обе
группы exhausted до 00:05Z.

### 8.2 Failover через deployed executor (свежий in-process registry)

- primary реально отдал 503 → executor исключил его и вызвал `fallback_1` → **реальный Google 200**.
- `http_calls=2`, `attempts=2`, `credentials_used=["primary","fallback_1"]`,
  `served.alias=fallback_1`, 2 вектора по 3072.
- Это доказывает, что routing/failover-код 2.58.230 рабочий; в live-процессе он не доходит до
  Google только из-за group-blocked состояния.

### 8.3 Temp SQLite + `sqlite-vec`

- Создана temp `graph_facts_vec` (`float[3072]`, cosine), записаны 2 реальных fallback-вектора.
- KNN по вектору A: `fact_id=1 distance=0.0`, `fact_id=2 distance=0.029726` — top1 точный.
- KNN по вектору B: `fact_id=2 distance=0.0`, `fact_id=1 distance=0.029726` — top1 точный.
- Temp-БД удалена; в прод-БД не писалось.

### 8.4 Identity gate (pure)

- MSI(`gemini-embedding-001`, 3072) = `e540d4ad890e121d` — совпадает с active generation.
- `current_dim=3072 vs stored=1536` → `INCOMPATIBLE_DIMENSION`.
- different MSI (`text-embedding-004`) → `REINDEX_REQUIRED`.
- MSI/admission не является причиной инцидента; не трогать.

## 9. Классификация

1. **Подтверждённый code defect (требует фикса):**
   `_mark_transport_failure()` early-return `if not next_available and not excluded: return False`.
   Когда все резервные ноги временно group-blocked, отказавший primary не паркуется и не
   исключается; каждый logical request тратит 4 попытки на известный 503. Это и есть механизм
   «массовых» `embed transport error` и повторного `EmbeddingRetriesExhausted`, нарушающий
   требование честного degraded mode без бесконечного повторения запроса к отказавшему endpoint.
2. **Внешнее/health (не code defect failover-маршрутизации):**
   Google вернул 429 `kind=spend` в 18:39:43/49; обе группы припаркованы до 00:05Z.
   apinet по-прежнему отдаёт 503 (подтверждено live). Ключи/профили/конфиг корректны,
   MSI совпадает.
3. **Процесс/дубликаты:** не подтверждаются. Один PID 3041591, NRestarts=0, второй worker
   отсутствует; логи владельца — deployed-код.
4. **Отдельное наблюдение (backlog/design, не смешивать с п.1):**
   parking `kind=spend` до конца UTC-суток переживает фактическое восстановление квоты:
   в 21:22 оба Google-ключа отдают 200, но live-процесс не пробует их до 00:05Z, поэтому
   fallback операционно отключён ~5.4 ч. Нужен отдельный разбор probe-recovery/классификации
   spend-429; это не отменяет фикс п.1 и не является «fallback сломан».

**Что не является причиной:** MSI/admission, hot-config drift, отсутствие ключей, дублирующий
процесс, смена модели/индексов.

## 10. Ограничения

- Таблицы `credential_health` нет; runtime health выводится из журнала (1 парковка primary).
- In-memory registry live-процесса напрямую не читался; blocked-состояние Google выведено из
  персистентной `embedding_quota_state` и полного отсутствия fallback-попыток после 18:39:49.
- Тело/заголовки Google 429 не логируются; `kind=spend` взят из deployed-классификатора.
- request-id/trace-id в embed-логах отсутствуют.
- Для интервала 18:41:47–20:29:38 построчная реконструкция не печаталась; 50 из 113
  transport-попыток приходятся на него (арифметика: 113 − 56 в кластерах 20:29–21:09 − 7
  известных ранних строк), что согласуется с 600 s тиками по 4 попытки.
- Функциональный failover выполнен со свежим in-process registry, а не с registry live-процесса;
  именно поэтому реальный Google 200 достижим в проверке, но не в текущем процессе.
- Один live-прогон: 3 alias POST + 2 HTTP-call failover (primary 503 + Google 200); LLM-chat
  не вызывался.

## 11. Safety / cleanup

- SSH: первый recon дефолтным ключом отклонён (`publickey`), сразу повтор выделенным ключом
  `adminbot_vps` — успешно; далее один основной и один короткий verify. Пароли/перебор не
  использовались, фоновых поллеров нет.
- Рестартов, изменений `.env`/настроек/БД/индексов, recovery/backfill-запусков не было.
- SQLite — `mode=ro` + `PRAGMA query_only`; PG — только SELECT.
- Temp-файлы, temp-БД и probe-скрипты удалены trap'ом; фоновых процессов не оставлено.
- Секреты, ключи и пользовательские тексты не печатались и не сохранялись.
