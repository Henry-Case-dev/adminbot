# VMQ MEM/TIME — A2 measurement on the deployed 2.58.217 generation

Дата прогона: **2026-11-18 14:44 UTC** (локально 19.11.2026 02:44, UTC+12).
Тип: **read-only A2** — измерение на копии прод-БД, вне production-процесса.
Ничего в продукте, настройках, флагах и живой БД не менялось; сообщения в Telegram не отправлялись.

## 1. Идентичность deployed-поколения

| Что | Значение |
|---|---|
| Production | `192.255.209.205`, `/var/www/admin_bot`, unit `admin_bot` |
| HEAD | `f68e7631dede326995b985bf8c3849d62def1bcb` (clean tracked tree) |
| `APP_VERSION` | `2.58.217` (`config/settings.py:3599`) |
| Schema | `user_version=48`, 130 таблиц |
| Health (loopback, 14:25:23Z) | `/healthz` = 200 |
| Health (публично) | 200 (direct resolve `admin-bot.duckdns.org` → 192.255.209.205) |
| `smart_messages` | 2 094 213 (в чате `-1002661910336`: 2 082 114) |
| `graph_facts` | 31 676 (confirmed 30 282) |
| `local_database.db` на момент снятия | 4 185 849 856 B |

## 2. Происхождение копии БД

`sqlite3` CLI на сервере отсутствует (`command not found`), поэтому консистентный снимок снят
**штатным backup-API** (`sqlite3.Connection.backup`) под `python3 3.12.3`, а не копированием файла:

```
python3 /tmp/vmq-a2-snap-20261118T142556Z.py     # src mode=ro -> dst /tmp/vmq-a2-20261118T142556Z.db
python3 /tmp/vmq-a2-chk-20261118T142556Z.py      # PRAGMA quick_check / user_version / счётчики
gzip -1 -f /tmp/vmq-a2-20261118T142556Z.db
sha256sum ...
```

| Параметр | Значение |
|---|---|
| Снимок (`/tmp/...db`) | 4 185 976 832 B, **sha256 `ef57278120032915c8ea3c5cef4e7bd3d6b8f8205d009cbd760885204b45bc3d`** |
| `PRAGMA quick_check` | `ok` |
| `PRAGMA user_version` | `48` |
| Сжатый файл | 1 287 227 845 B (3.25×), sha256 `bd8cf3ed2a4f42d35b9508ec302265a5541b1f55c290d4ec711b2e1d5d523587` |
| Локальная копия | тот же sha256 (побайтовое совпадение), распакованная БД также `ef572781…` |
| Свободно на `/tmp` до снятия | 62.38 GiB (порог ≥6 GiB проверен) |

Локальный снимок и gz **удалены после прогона** (см. §7): в evidence остаются только компактные JSON и хэши.

## 3. Среда измерения

| Что | Значение |
|---|---|
| Clone | `WorkspaceData/worktrees/.../VMQ-ONTO-01-ba84715d1eb2-fee7d599` — detached worktree на `f68e7631d`, clean, read-only для прогона |
| Python | `C:\Code\Python\adminbot\.venv\Scripts\python.exe` — 3.12.0 |
| `sqlite-vec` | 0.1.9 (загружен) |
| Конфигурация | hot-cache пуст → settings defaults; LLM/embed подменены отказом (`EMBED_API_FAILED`), сеть не использовалась |
| Сеть/платные вызовы | **нет** (ни LLM, ни embedding, ни IBM) |
| Чат | `-1002661910336` |

Harness (sha256): `measure.py b3f91446…da2445`, `vector_inventory.py 31e83632…d5c9d33`,
`l1_measure.py 893dc9e4…d7e94f` — файлы из `harness-slice-d-2026-11-15`, код продукта не менялся.

## 4. Результаты (снято с deployed-кода `f68e7631d`)

### 4.1 Классы A1/A1P/D/T2/T3 (`_rag_unified_rows`)

| Класс | rows | Годы выдачи | policy | replace_allowed | period_skipped | pool / kept | dropped_subject |
|---|---|---|---|---|---|---|---|
| A1_auto | 10 | 2026×10 | auto | 0 | `auto_full_slice` | 0 / 0 | — |
| A1_historical | 10 | 2023×1, 2024×1, 2026×8 | historical | 1 | — | 16 / 2 | 14 |
| A1P_auto | 10 | 2026×10 | auto | 0 | `auto_full_slice` | 0 / 0 | — |
| A1P_historical | 10 | 2023×1, 2024×1, 2026×8 | historical | 1 | — | 16 / 2 | 14 |
| D_2023 | 9 | 2023×1, 2026×8 | auto | 1 | — | 10 / 8 | 0 |
| T2_auto | 10 | 2026×10 | auto | 0 | `auto_full_slice` | 0 / 0 | — |
| T2_plan_hist | 10 | 2023×1, 2024×1, 2026×8 | auto | 1 | — | 11 / 2 | 9 |
| T3_current | 10 | 2026×10 | auto | 0 | `auto_full_slice` | 0 / 0 | — |

`intent_source`: `query_marker` (A1_auto), `memory_scope` (обе historical), `query_year` (D_2023),
`plan_act` (T2_plan_hist), пусто для «текущих» классов. Историческая выдача доступна только по
явному авторитету: под `auto` старый материал не вытесняет текущий срез (`auto_full_slice`, `replace_allowed=0`).

### 4.2 Продуктовая трасса `_build_rag_block` (out_memory)

| Класс | policy | replace | skipped | pool → kept | dropped_subject | Годы трассы | source_ids | block_chars |
|---|---|---|---|---|---|---|---|---|
| A1P_auto | auto | 0 | `auto_full_slice` | 0 → 0 | 0 | 2026×8 | 8 | 1003 |
| A1P_historical | historical | 1 | — | 16 → 2 | 14 | 2023×1, 2024×1, 2026×7 | 9 | 1213 |
| T3_alina | auto | 0 | `auto_full_slice` | 0 → 0 | 0 | 2026×8 | 8 | 1044 |
| T3_mulyanka | auto | 0 | `auto_full_slice` | 0 → 0 | 0 | 2026×8 | 8 | 935 |

Векторная нога в трассе: `vector_leg=compat_not_proven`, `vector_rows=0`, `vector_unavailable_reason=compat_not_proven`
(в historical-трассе); в auto-трассах поле пустое (нога не запрашивалась). Rerank падал в typed bounded fallback
(`kept=8/9`, `7/7`) — ожидаемо при отказе LLM-клиента, fail-open не меняет правило отбора.

### 4.3 `<Old_Episode>`

| Класс | period_intent | year_window | messages | years | block_chars | empty |
|---|---|---|---|---|---|---|
| Old_Episode_2023 («из-за чего мы ссорились… в 2023») | `explicit_year` (`query_year`) | `[2023]` | 18 (2 спана, 711 токенов) | 2023×18 | 1679 | нет |
| Old_Episode_plain («что за шизы были на конфе?») | `none` | — | 0 | — | 0 | да |

То есть фильтр «до-limit» для явного года не сломан: 2025/2026 не подмешиваются (ср. Slice B: base `{2025:19, 2026:63}` → cand `{2023:18}`).

### 4.4 Профиль / субъект / tool-биография

| Субъект | profile_facts | multiperiod | author periods (лет) | tool biography facts / годы / роли | tool `general` | tool `relationships` |
|---|---|---|---|---|---|---|
| P1 (uid 485008070) | 0 | 10 | 6 (2023×2, 2024×2, 2025×2), speaker×6 | 11 / 2023×2, 2024×2, 2025×4, 2026×2, no_date×1 / speaker×6, unattributed×4, subject_bound×6 | 8 фактов | `status=ok`, `empty_reason=empty`, 0 связей |
| P2 top author (138811255) | 7 | 10 | 4 (2024×2, 2025×2), speaker×4 | 10 / 2024×2, 2025×1, 2026×7 / speaker×3, subject×7, subject_bound×10 | 8 фактов | `empty` |
| P3 history (1313107079) | 10 | 10 | 6 (2023×2, 2024×2, 2025×2), speaker×6 | 10 / 2023×1, 2024×1, 2026×8 / speaker×6, subject×4, subject_bound×10 | 8 фактов | `empty` |

Reply-выдача по вопросу «что ты знаешь про X?»: под `auto` — 2026×10 у всех трёх;
под `historical` — P1 `{2023:1, 2024:1, 2026:8}`, P2 `{2024:1, 2025:1, 2026:8}`, P3 `{2023:1, 2024:1, 2026:8}`.
Контроль не вакуумный: исторический scope реально меняет выдачу, авто — нет.

### 4.5 Отношения (typed relations)

Продуктовая проекция связей читает `get_persona_card(...)->links` (`_relations_projection` → `project_relations`).

| Проверка | Результат |
|---|---|
| `get_persona_card` links (P1 / P2 / P3) | 0 / 0 / 0, карточка возвращает ключи `facts, links` |
| `mca.retrieve(include_relations=True)`, `channels=("subject",)` | `status=ok`, candidates=10, relations=0, 2.16 c |
| `mca.retrieve(...)`, `channels=()` | `status=empty`, `reason_code=retrieval_empty`, 1.02 c |
| Ошибки | нет (`errors=[]`) |

Причина пустоты — **данные, а не отказ пути**: в чате 30 244 факта, `kind`: `fact` 29 593 / `belief` 651;
`assertion_kind`: `world_knowledge` 13 563, `biographical` 602, `preference` 39, `opinion` 34, пусто 16 006;
`perspective` пусто у всех. Relation-ассертов в корпусе нет, поэтому проекция пуста честно.

### 4.6 Векторная нога (TIME-06 inventory)

| Метрика | Значение |
|---|---|
| `graph_facts_vec_rowids` | 31 704 |
| facts с вектором | 31 085 из 31 676 |
| `facts_confirmed` | 30 282 |
| `embedding_cache` | 17 199 |
| Активная генерация `graph_facts_vec` | gen 1, 3072, `gemini-embedding-001`, `config_revision=adopt1:e540d4ad…` |
| `smart_archive` | gen 2 / gen 1 — `superseded` |
| Admission-канарейка | `compatible`, checked=12, mean=1.0, min=1.0, hit5=1.0 |
| Текущее подключение | `conn=d2e6314e3586c547` ≠ `a93485483697c3c3` в admission |
| Вердикт | `state=insufficient`, `reason_code=compat_not_proven`, `serviceable=false`, `class=COMPATIBILITY_UNKNOWN`, `action=retry_canary` |

Индекс **наполнен** (31 085 векторов), но в среде прогона совместимость не подтверждена, поэтому нога
честно не использовалась (`vector_rows=0`). Успех KNN здесь не заявляется.

### 4.7 L1

`l1_measure.py` — **`not_checked`**: скрипт вызывает реальный LLM-провайдер, а локальный `.env` содержит
живые `LLM_API_KEY`/`EMBEDDING_API_KEY`; платные внешние вызовы в A2 запрещены. С пустыми ключами он
воспроизводит только `LLMTransportError` (прошлый прогон) и данных о `memory_scope` не даёт.
Матрица авторитета измерена явной передачей `memory_scope` (§4.1–4.2), durable-плана L1 в копии БД нет.
См. `l1-measure.json`.

### 4.8 Детерминизм

Повторный прогон `measure.py` на той же копии: классы, `old_episode`, `people` — **идентичны**
(`classes_identical=True`, `old_episode_identical=True`, `people_identical=True`).

## 5. Сравнение с прошлыми измерениями

Прошлый Slice D снят на `2b419aa2` → кандидат `ef568e6f` (линия 2.58.205) и копии БД от 10.11.2026
(1 670 549 504 B, schema 47, 2 043 181 сообщение, 21 704 факта). Сейчас — `f68e7631d` (2.58.217), schema 48,
копия 18.11.2026 (4 185 976 832 B, 2 094 213 сообщений, 31 676 фактов).

| Класс | Slice D после (`ef568e6f`) | Сейчас (`f68e7631d`) | Совпадение поведения |
|---|---|---|---|
| A1_auto | 10, 2026×10, `auto_full_slice`, replace 0 | 10, 2026×10, `auto_full_slice`, replace 0 | да |
| A1_historical | 10, 2023×1/2024×1/2026×8, kept 2 | 10, 2023×1/2024×1/2026×8, kept 2, pool 16, dropped 14 | да |
| A1P_auto | 10, 2026×10 | 10, 2026×10 | да |
| A1P_historical | 10, 2023×1/2024×1/2026×8 | 10, 2023×1/2024×1/2026×8 | да |
| D_2023 | 9, 2023×1/2026×8, kept 8 | 9, 2023×1/2026×8, kept 8, pool 10 | да |
| T2_auto | 10, 2026×10 | 10, 2026×10 | да |
| T2_plan_hist | 10, 2023×1/2024×1/2026×8 | 10, 2023×1/2024×1/2026×8, pool 11 | да |
| T3_current | 10, 2026×10 | 10, 2026×10 | да |
| Трасса A1P_auto | 2026×7, 7 ids, 1021 симв. | 2026×8, 8 ids, 1003 симв. | тот же режим, +1 свежий факт |
| Трасса A1P_historical | 2023×1/2024×1/2026×5, 7 ids, 1060 | 2023×1/2024×1/2026×7, 9 ids, 1213 | тот же режим; прирост за счёт новых фактов |
| Old_Episode 2023 | (Slice B/C) `[2023]`, 18 сообщений, `{2023:18}` | `[2023]`, 18 сообщений, `{2023:18}` | да |
| P1 профиль / биография | profile 0, 11 фактов, `{2023:2,2024:2,2025:4,2026:2,no_date:1}` | то же | да |
| P2 биография | 10 фактов, `{2024:1,2025:1,2026:8}` | 10 фактов, `{2024:2,2025:1,2026:7}` | режим тот же, состав фактов дрейфовал |
| Векторная нога | `compat_not_proven`, `vector_rows=0` | `compat_not_proven`, `vector_rows=0` (индекс 21 152 → 31 085 векторов) | причина та же |

Итог: **авторитет MEM/TIME, квоты, period-фильтр, Old_Episode и профильные пути ведут себя так же, как на
признанном Slice D**, при возросшем корпусе. Изменения 2.58.205→2.58.217 регрессии в этих классах не дали.

## 6. Честные пробелы

1. **L1 не измерен** (§4.7) — платный провайдер; живой `memory_scope` для этих запросов остаётся неизвестным.
2. **Векторная нога не исполнена**: `compat_not_proven` — KNN/MMR не проверялись; FTS-путь работает, semantic — нет.
3. **Отношения не исполнены по данным** (0 relation-фактов в корпусе), а не по коду; синтетический relation-корпус не создавался.
4. **Одна формулировка на класс**, один чат, один прогон на конфигурацию; живой systemd-процесс не участвовал
   (hot-cache, Global_Context, rerank, Writer-generation вне измерения).
5. **Копия БД не сохранена** — числа воспроизводимы только на новом прод-снимке; корпус с тех пор другой
   (+1.5 млн сообщений, +10 тыс. фактов), точное повторение цифр не гарантируется.
6. Снимок снят backup-API, а не `sqlite3 .backup` CLI (CLI на VPS отсутствует) — семантика та же (Online Backup API).

## 7. Очистка

| Где | Что | Результат |
|---|---|---|
| Production `/tmp` | `vmq-a2-20261118T142556Z.db(.gz)`, `-wal`, `-shm`, два helper `.py` | удалены; `ls /tmp/vmq-a2-*` = **0**; диск `/` 33G→31G used, 63G free |
| Локально | `dbcopy.db` (4 185 976 832 B) и `dbcopy.db.gz` (1 287 227 845 B) | удалены после прогона (§8) |
| Локально | компактные JSON + sha256 + summary | сохранены в evidence |

## 8. Точные команды

```powershell
# prod snapshot (одна SSH-сессия, ключ adminbot_vps, ключи не печатались)
python .venv/Scripts/python.exe prod_snapshot2.py        # python3 sqlite3 backup + quick_check + gzip -1 + SFTP + rm
# локально
python run_harness.py                                     # gunzip -> sha256 == prod snapshot -> measure.py -> vector_inventory.py
$env:VMQ_CLONE="...\VMQ-ONTO-01-ba84715d1eb2-fee7d599"
$env:VMQ_DB="...\dbcopy.db"; $env:PROBE_OUT="...\measure.json"; python measure.py
$env:PROBE_OUT="...\vector-inventory.json"; python vector_inventory.py
$env:PROBE_OUT="...\a2-extra.json"; python a2_extra.py    # tool purpose=relationships/general/biography
$env:PROBE_OUT="...\a2-relations.json"; python a2_relations.py  # persona-card links projection
python inspect_rel.py dbcopy.db                           # таблицы/колонки связей (нет отдельной таблицы)
```

Очистка production:

```bash
rm -f /tmp/vmq-a2-20261118T142556Z.db.gz /tmp/vmq-a2-20261118T142556Z.db{,-wal,-shm} \
      /tmp/vmq-a2-chk-20261118T142556Z.py /tmp/vmq-a2-snap-20261118T142556Z.py
ls -1 /tmp/vmq-a2-* | wc -l      # 0
```

## 9. Артефакты

| Файл | Содержимое |
|---|---|
| `measure.json` | классы A1/A1P/D/T2/T3, product_trace, old_episode, people, vector_inventory (только id/годы/коды/счётчики) |
| `vector-inventory.json` | TIME-06 инвентарь и вердикт совместимости |
| `l1-measure.json` | `not_checked` + причина |
| `a2-extra.json` | tool-envelope `relationships`/`general`/`biography` по трём субъектам |
| `a2-relations.json` | persona-card links, проекция связей, состав `kind`/`assertion_kind`/`perspective` |
| `measure-rerun.json` | второй прогон `measure.py` (доказательство детерминизма §4.8) |
| `harness-run.log` | stdout обоих прогонов: распаковка, sha-сверка копии, rc/время, warning-и (без текстов) |
| `hashes.txt` | sha256 снапшота, архива, распакованной копии и harness-файлов |

Текст сообщений и фактов нигде не сохранялся; секретов в артефактах нет.
