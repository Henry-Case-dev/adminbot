# EMBED-IDENTITY-COMPAT — аддендум r3 (2026-11-27)

Проверка последних трёх строк после артефактов 2026-11-27:

1. `ACC-13` — датированный аддендум в `plans/features/embed-identity-compat/evidence/report.md`;
2. `MODEL-SWAP-01` / `MODEL-SWAP-02` — live-прогон реального прод-UI (`acc13-visual-2026-11-27`).

- **Роль:** Reviewer, read-only по продукту/тестам/карте. Записан только этот файл.
- **Кандидат:** `e3467ccb787709650af3f493a88861e60ac51684` (2.58.245); живой прод прогона — `9516c9125` (2.58.257).
- **Не менялось:** карта, продукт, тесты, артефакты r1/r2. r1 = `5a394f09…`, r2 = `d7991fd3…` (sha подтверждены).
- **Связь с r2:** три переформулированные строки (`IDENT-05/06`, `CANARY-02`) и `GOV-07` привязаны PM к r2; digest'ы карты совпали с дословными строками r2 §3 (`8c50ce4b…`, `0f757f71…`, `fb69c9f8…`) — условие r2 выполнено, отдельных действий не требуется.

## 1. ACC-13 — аддендум к report.md

Файл: `evidence/report.md`, sha256 `9f14f73d31a89a0d970abcc5ac9024843b9b18fd5004d0dc70107ca0235fe84a` (было `347b05d2…`); §1–§3 исторического текста не переписаны, добавлен раздел «Addendum 2026-11-27».

Проверил каждое утверждение аддендума по коду `e3467ccb7` (не по прозе):

| Утверждение аддендума | Код-факт | Итог |
|---|---|---|
| MSI включает model(canonical)/revision/dimension/task_mode/normalization/preprocessing/params; provider/endpoint/key/alias/quota — нет | `model_space_identity` (поля + `_canonical_model_name`: lower/strip/срез namespace после `/`); `EMBEDDING_TASK_MODE="text-embedding/retrieval.v1"`, `EMBEDDING_NORMALIZATION="as-returned-v1"`, `EMBEDDING_PREPROCESSING_VERSION="casefold-strip-v1"` | верно |
| Admission валиден по MSI, `conn` не сравнивается, порог `checked>=8` | `admission_valid`: `space==space_now`, `checked>=COMPAT_PROBE_MIN_SAMPLE`; `COMPAT_PROBE_MIN_SAMPLE=8`; `conn_now` не используется | верно |
| classify: dims → DRIFT → admission → MSI equal = INSTANT без пробы → MSI differ = REINDEX → legacy | `classify_identity_compatibility` (порядок ветвей прочитан) | верно |
| resolve: совпавший fingerprint/MSI → compatible; разошедшийся MSI → incompatible + controlled_migration; без MSI → needs_probe | `resolve_index_compat` (ветви ACTIVE; `action=controlled_migration`) | верно |
| `ensure_index_compat`: compatible → adopt без пробы; incompatible → resume миграции | `ensure_index_compat` (probe только в ветке `needs_probe`; adopt — в probe-success) | верно |
| `insufficient` не паузит сборку | `ensure_index_compat`: `note_compat_pending(True)`, без `_pause`; комментарий SIMPLIFY | верно |
| `insufficient` + ACTIVE + равная размерность → чтение открыто, запись text-only | `_generation_gate`: `return True, False` | верно |
| Проба — при невыводимом MSI, cooldown 900 с | `COMPAT_PROBE_REPEAT_COOLDOWN_S=900.0`, `_PROBE_LAST` | верно |
| Смена model-space → target-поколение/shadow/validate/activate; конфиг — после готовности всех target | `_finalize_model_swap`: все строки одной смены `ready|active`, затем `_activate`, затем `_apply_swap_config` | верно |
| Остаточный риск L20 сохранён, не «закрыт» | текст A6; совпадает с r1 §6/F1 | верно |

Отдельно: аддендум явно помечает устаревшими прежние утверждения §2 («insufficient → пауза», «serviceable=false», «допуск только при space16+conn16») — это и было причиной r1 `NEEDS_EVIDENCE`. Теперь отчёт содержит и исторический текст, и датированное фактическое описание; для ACC-13 («отчёт показывает, как определялась совместимость…») этого достаточно.

**Вердикт ACC-13: можно привязывать как Approved.** Требуется `inspection`-запись на `report.md` (`9f14f73d…`, candidate `e3467ccb7`) + `review` `Approved` на этот аддендум; статус — `VERIFIED`.

## 2. MODEL-SWAP-01 / 02 — live-прогон прод-UI

Артефакт: `evidence/model-swap/acc13-visual-2026-11-27/index.md`, sha256 `c78891b9d17c71bc13787df39651d2d90118d3e67ad3ca74a67109c5c02a30d6`, + `raw/**` (21 файл).

### 2.1 Что проверено независимо

1. **Целостность:** все 21 sha256 из §6 `index.md` пересчитаны — **21/21 совпали** (включая скриншоты, логи, скрипты, DDL-снимки).
2. **Lineage:** blob'ы на `e3467ccb7` и `9516c9125` совпадают: `web/api/memory_agi.py` `f8e17e87…`, `services/embedding_control_plane.py` `9704c9bc…`, `services/graphrag_rebuild.py` `63f63a94…`. Дифф `web/app.js`/`web/index.html` между SHA содержит **0** вхождений `embed-swap|embedSwap|embedding-change`; хунки `summary_memory.py` начинаются с 3400 и не задевают `_generation_gate`/`_index_generation_ok` (2945–3037). Прогон на 2.58.257 действительно проверяет тот же код, что и кандидат.
3. **Данные не подделаны:** предупреждение в DOM содержит серверный текст `memory_embedding_change_preview` (включая фразу «Размерность новой модели будет определена реальной пробой…»), которого нет в Builder-скрипте; `net` фиксирует реальные `GET /api/memory/embedding-change/preview` и `POST /api/memory/embedding-change/probe`; проба вернула `1536` (830 мс / 870 мс) — совпадает с `probe-models.json` (`text-embedding-3-small` → 1536). Открыты 3 скриншота (`02-warning-panel-1440`, `02-warning-panel-390`, `01-provider-only-after-save-390`): реальный UI «Модели и подключения», реальная вёрстка/стили, панель с old/new и пробой; на mobile после save — исходный прод-URL и отсутствие панели.
4. **Read-only соблюдён:** в `ui_live_run.py` `POST /api/config` **fulfill локально** (никогда не `continue`), `start/cancel/resume` → 409; в логе `intercepted_config_posts_total=1`, `config_posts_before_confirm=0`, `start_calls=0`. Секретов в evidence нет (initData читается из temp-файла вне репозитория; скан raw — только ложные срабатывания на бинарных PNG).
5. **Прод не изменён (серверное состояние, до/после):** `effective-config-diff.json` → `config_equal/change_equal/generation_equal=true`, `pending=null`; `gemini-embedding-001`/3072/`api.nano-gpt.com`; generation g1 active 3072, `smart_archive` g1–g3 superseded; `pause_reason=rate_limit:quota_group`, `attempts_total=592` — те же до и после. `healthz` 2.58.257 до и после.
6. **Порядок во времени согласован:** baseline 22:44 → probe 22:45 → UI 22:57 → postrun 22:58 → diff 23:07 → DDL 23:17.

### 2.2 Сценарии

- **MODEL-SWAP-01** (1440 и 390): изменён только «Адрес сервера» на тестовый `https://acc13-readonly.invalid/v1`; предупреждения до и после save — 0; `preview=0`, `start=0`; единственный перехваченный `POST /api/config` содержит **только** `models.embedding_base_url`; серверный конфиг/поколение не изменились. Acceptance выполнен.
- **MODEL-SWAP-02** (1440 и 390): выбрана `text-embedding-3-small`; панель «Требуется перестройка векторного индекса» с «Раньше: … 3072 / Теперь: … 1536», причина и строка пробы «1536 · 830/870 мс»; `preview=1`, `probe=1`, `config_posts_before_confirm=0`, `start=0`; confirm не нажимался, конфиг не записан; «Отмена» убрала панель; overflow нет (`scrollWidth==innerWidth`), console/page errors = 0. Acceptance выполнен.

### 2.3 DDL и расхождение `ddl_sha16`

- Снимок postrun: `user_version=49`, `tables=130`, `ddl_objects=327`, `table_names_hash=318ba366e5e03766`, `schema_migrations=38`, `model_swap:%` rows=0 — совпадает с deploy-2.58.257 (`09ee1b6b…`, те же 49/130/122/327/`318ba366…`).
- Абсолютный `ddl_sha16` в реализации Builder = `dafa7ef2…` и **не** совпал с deploy `09ee1b6b…`. Артефакт **не объявляет** причину установленной: указано «сериализация `sqlite_master.sql` в документе не зафиксирована», перечислены 6 вариантов, hash не используется как доказательство. Это корректная и честная формулировка: deploy-документ задаёт только `join(sorted('type|name|sql'))` без разделителя/нормализации, а реализации в репозитории нет — воспроизвести `09ee…` из доступных артефактов нельзя.
- Вывод «DDL 0» опирается не на абсолютный hash, а на: (а) идентичные `user_version/tables/ddl_objects/table_names_hash` с deploy-снимком; (б) отсутствие DDL-способных действий в прогоне (GET, один перехваченный POST, один read-only probe); (в) `model_swap` строк 0.
- Ограничение (фиксирую, не блокер): DDL-снимок только postrun, before-run снимка нет; сравнение идёт postrun-vs-deploy. Для MODEL-SWAP-01/02 DDL не входит в acceptance, поэтому на вердикт не влияет. Абсолютный `ddl_sha16` не следует цитировать как доказательство — только как открытый пункт сверки с deploy-документом.

### 2.4 Косметика

В `reason` панели фраза «Размерность новой модели будет определена реальной пробой…» стоит рядом со строкой «Размерность проверена пробой… 1536». Противоречия acceptance нет (old/new и фактическая размерность показаны, конфиг не сохранён), но текст стоит согласовать. **BACKLOG_ONLY**, не блокер; продукт в рамках задачи не менялся.

### 2.5 Вердикт MODEL-SWAP-01 / 02

**Можно привязывать как Approved.** Визуальный сценарий показан на реальном проде (desktop+mobile), данные не подделаны, прод-конфиг и поколения не изменены, read-only защита подтверждена кодом перехвата. Требуется `live`-запись на `index.md` (`c78891b9…`, candidate `e3467ccb7`) + `review` `Approved` на этот аддендум; статус — `VERIFIED` (не мной).

Ограничения доказательства: (1) `POST /api/config` не выполнялся серверно — по замыслу; серверная часть дополнительно покрыта `test_model_swap_01_provider_only_no_generation`; (2) прогон на 2.58.257, а не на 2.58.245 — обосновано blob-идентичностью; (3) реальная смена модели/rebuild не выполнялась (запрет владельца §2) — эти строки её и не требуют.

## 3. Что должен сделать PM (карту я не трогаю)

1. `ACC-13`: добавить `inspection`(report.md `9f14f73d…`) + `review Approved`(этот аддендум) → `VERIFIED`; снять/обновить устаревшее поле `needs_evidence` (в нём до сих пор «addendum не написан»).
2. `MODEL-SWAP-01/02`: добавить `live`(index.md `c78891b9…`) + `review Approved`(этот аддендум) → `VERIFIED`; снять/обновить `needs_evidence`/`evidence_note` («визуальный прогон отсутствует» — уже неверно).
3. После этого — `requirements_gate.py check --stage delivery --strict-evidence --candidate/--deployed-commit e3467ccb7`.

Форму записей проверил симуляцией на временной копии карты (удалена): `inspection`+`review` для ACC-13 → errors=0; `live`+`review` для MODEL-SWAP-01/02 → errors=0 (при статусе VERIFIED).

## 4. Итог

| Строка | Вердикт r3 |
|---|---|
| ACC-13 | **можно привязывать** — аддендум соответствует коду `e3467ccb7`; `inspection`+`review Approved` |
| MODEL-SWAP-01 | **можно привязывать** — реальный UI 1440/390, нет предупреждения/поколения, конфиг не изменён; `live`+`review Approved` |
| MODEL-SWAP-02 | **можно привязывать** — предупреждение old/new+1536, проба реальная, конфиг не записан, отмена работает; `live`+`review Approved` |

Остаточные (не блокирующие): косметический `reason` (BACKLOG_ONLY), абсолютный `ddl_sha16` не воспроизведён (в артефакте помечен как неизвестный, не используется как доказательство), `POST /api/config` не выполнялся серверно (осознанная read-only защита).