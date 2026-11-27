# Q-07 — статистический слой eligible-карты (VMQ-Q0): реализация

**Роль:** Builder (bounded реализация контракта).
**Дата:** 2026-11-27.
**Контракт:** `plans/features/vmq-onto-01/evidence/q-07-contract-2026-11-27.md`,
sha256 `6beab458aee7ec2357ec710cd08650e35f629e0cc72f2c1cfb796d661c3c0688`.
**Прод-база:** `aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9` (2.58.255).
**Ветка:** `feat/vmq-q07-field-stats`, tip `c7e6e95a397ed65def82a6220059a3c1f23a09d1`.
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/vmq-onto-01-3689dd92710d-0049402c`.
Деплоя, production-записей, рестартов и обращений к провайдерам не было.

```json
{
  "task": "Q-07",
  "slice": "VMQ-Q0",
  "contract": {"path": "plans/features/vmq-onto-01/evidence/q-07-contract-2026-11-27.md",
               "sha256": "6beab458aee7ec2357ec710cd08650e35f629e0cc72f2c1cfb796d661c3c0688"},
  "base": {"sha": "aa4e9098a3dc289b0a4c8ef562aa12d45f34e0a9", "version": "2.58.255"},
  "branch": "feat/vmq-q07-field-stats",
  "tip": "c7e6e95a397ed65def82a6220059a3c1f23a09d1",
  "changed_files": [
    "services/mca_random_source.py",
    "services/status_service.py",
    "web/app.js",
    "web/index.html",
    "tests/test_q07_field_stats.py",
    "plans/features/vmq-onto-01/evidence/vmq-q0/null-calibration.json"
  ],
  "diff": {"files": 6, "insertions": 1290, "deletions": 2,
           "line_endings": "LF (repo policy: new/edited source is LF)"},
  "tests": {"file": "tests/test_q07_field_stats.py", "passed": 10, "failed": 0,
            "last_run_seconds": 7.24, "runs": 3},
  "negative_controls": {"T2_no_data_no_anomaly": "pass",
                        "T3_uncalibrated_refuses_claim": "pass",
                        "T7_false_positives": "1/200 при alpha=0.99"},
  "mutations": {"M1_per_cell_threshold": "killed by T6",
                "M2_drop_min_expected_gate": "killed by T4+T5",
                "M3_cells_not_canonicalised": "killed by T1"},
  "thresholds_1000_sims": {"M=10,N=100": 3.3333, "M=50,N=500": 3.8333},
  "thresholds_converged_20000": {"M=10,N=100": 3.3333, "M=50,N=500": 4.1527},
  "calibration_artifact": {"path": "plans/features/vmq-onto-01/evidence/vmq-q0/null-calibration.json",
                           "sha256": "fedbafc3cf79da2b22a29ca1e27dca408e12e48a5cdd324fd5aeb64a46b1a5d8"},
  "ui_states_verified": ["no_data", "insufficient_history", "baseline_uncalibrated",
                         "ok_blind", "ok_anomaly", "unavailable"],
  "ui_widths": [1440, 390],
  "ui_console_errors": 0,
  "writes": 0, "provider_calls": 0, "migrations": 0, "new_routes": 0, "pollers": 0
}
```

---

## 1. Что сделано (наблюдаемое поведение)

1. `services/mca_random_source.py` — новый раздел `── Q-07: статистика поля …` **перед**
   `get_service`: `FIELD_POLICY = "mca-field-v1"`, `canonical_cells`, `map_fingerprint`,
   `null_thresholds`, `classify_field`, `_field_row_cells`, `_field_row_selection`,
   `field_rows_from_journal`; метод `RandomSourceService.field_snapshot`.
   Поверх **существующего** журнала `mca_random_draws`: один bounded `SELECT`
   (окно 30 дней, `LIMIT 5000`, существующие индексы `idx_mca_random_draws_*`),
   группировка строк по `map_fingerprint`, счётчики `records.skipped_*`, затем чистая
   классификация. Ничего не пишет и не зовёт провайдеров.
2. `services/status_service.py` — аддитивный `random.field` внутри уже существующего
   `random_source_snapshot` (тот же маршрут `GET /api/status`): scope повторяет правило
   `recent_draws` (`chat` → `global` → `restricted` без чтения чужих строк); любое
   исключение блока даёт `{"ready": false, "state": "unavailable"}`, остальной ответ
   не меняется.
3. `web/app.js` — проекция `_quantumFieldView` и поле `field` в существующем
   `quantumAnalytics`; шесть честных `uiState`; без процентов и «силы».
4. `web/index.html` — один аддитивный абзац внутри существующего
   `data-quantum-analytics` (после цикла механизмов), `data-quantum-field` +
   `data-quantum-field-state`; существующая разметка/плотность/порядок не изменены.
5. `tests/test_q07_field_stats.py` — T1–T10 контракта.
6. `plans/features/vmq-onto-01/evidence/vmq-q0/null-calibration.json` — реальный прогон
   калибровки (см. §4).

Ключевые инварианты, подтверждённые тестами: `selected_id` — **индекс в сохранённом
`candidates_json`** (порядок сохраняется при маппинге, канонизируется только карта — этот
дефект был найден T1 в первой версии и исправлен); fingerprint не зависит от порядка
SQL-строк/вставки/`created_at`/`chat_id`; `void` невозможен без реальной допустимой ячейки
и `expected ≥ 5`; без посчитанного порога (`N=0`, малая история, сбой калибровки) —
`anomaly_kind = none`.

## 2. Точные команды

```powershell
# тесты контракта
cd <worktree>; .venv\Scripts\python.exe -m pytest tests/test_q07_field_stats.py -q
# → 10 passed in 7.24s

# смежный набор (17 файлов: random source a–e + js, random applications a–d,
# status service, status UI merge, asap8 status ui, evol001 статус-виджеты,
# webapp parity/providers, asap5 random bootstrap)
.venv\Scripts\python.exe -m pytest <17 файлов> -q -p no:cacheprovider
# кандидат: 7 failed, 251 passed
# база aa4e9098a (detached worktree): 7 failed, 251 passed, ТЕ ЖЕ node id

# мутации (правка + прогон + откат, файл восстановлен)
.venv\Scripts\python.exe <run>/probe-b6de4b0d2f/mutate_q07.py
# M1_per_cell_threshold      rc=1  1 failed   (T6)
# M2_drop_min_expected_gate  rc=1  2 failed   (T4, T5)
# M3_cells_not_canonicalised rc=1  1 failed   (T1)

# калибровка (реальный прогон функций из кандидата)
.venv\Scripts\python.exe <run>/probe-b6de4b0d2f/gen_null_calibration.py

# производительность
.venv\Scripts\python.exe <run>/probe-b6de4b0d2f/perf_q07.py       # 5000 строк, 6 карт
.venv\Scripts\python.exe <run>/probe-b6de4b0d2f/perf_q07_worst.py # один пул, N=5000

# локальный UI-харнесс (реальные index.html/app.js кандидата, stub API, без прода)
.venv\Scripts\python.exe <run>/probe-b6de4b0d2f/ui_q07_harness.py
```

`<run>` = `WorkspaceData/runs/c742e4de9e92c489/vmq-onto-01-3689dd92710d`.

## 3. Тесты: что именно утверждается

| # | node | ключевые утверждения |
| --- | --- | --- |
| T1 | `test_map_fingerprint_order_independent` | две реальные БД: обратный порядок кандидатов, другой `created_at`/`chat_id`, обратная вставка → одинаковые `cells`(=6), `observations`(=105), `map_fingerprint` и **равный `primary` целиком**; порядок входа в `canonical_cells`/`classify_field` не меняет вердикт |
| T2 | `test_no_data_never_anomaly` | `N=0`/пустая карта → `no_data`, `none`, `anomaly_score is None`; снимок пустой БД → `maps=0`, `rows=0` |
| T3 | `test_uncalibrated_baseline_refuses_claim` | калибровка падает **или** `sims=0` → `baseline_uncalibrated`, `none`, `null_quantile is None`; поле с `max|z|=3.0` не становится аномалией (per-cell 2.58 дал бы ложную) |
| T4 | `test_small_expected_not_anomaly` | `expected=4` → `insufficient_history`, `none`; калибровка при этом **не вызывается** (monkeypatch-raises) |
| T5 | `test_void_requires_eligible_cell_with_data` | `M=10,N=500,observed=0` → `void` (z=−7.45 > порог); тот же ноль при `expected<5` → `none`; чужой ref не входит в `N` → `no_data` |
| T6 | `test_multiple_comparisons_not_per_cell` | порог из max-statistic ∈ [3.0, 3.6]; `max z = t−0.25 ∈ (2.58, t)` → `blind`; `z=+5.0` при том же пороге → `attractor` |
| T7 | `test_null_baseline_property` | 200 равномерных прогонов → **1/200** ложных аномалий при `alpha=0.99`; средний `t` монотонен по M (3→5→10→20 при expected=10); `M=10,N=100 ∈ [3.0,3.6]`; повтор с тем же сидом бит-идентичен (кэш очищался) |
| T8 | `test_truncated_and_malformed_rows_are_counted` | усечённый пул (2), `candidates_json` null/dupes/не-JSON/не-список (4), отсутствие выбора (1) → `skipped_*`; `rows = used + skipped*`; self-check исключён SQL; `N=30` и `cells=5` (синтетические `0..n−1` не добавлены) |
| T9 | `test_snapshot_is_read_only_and_bounded` | 5000 строк → `rows/used/skipped`, 6 карт, `others=4`, `top_cells≤3`; `write_transaction` и `emit_mca_event` не вызваны ни разу, `_get_client`/`_get_lfdr_client`/`_get_ibm_client` не вызваны; p95 < 0.5 с |
| T10 | `test_status_block_fail_open` | сбой `field_snapshot` → `{"ready": false, "state": "unavailable"}`, `available=true`, `recent_draws=[]`, остальные поля `random` байт-в-байт как у здорового блока |

## 4. Калибровка (реальный прогон)

`null_thresholds` = 1000 реплик `max_i |z_i|` на тех же `N, M, p_i`, `alpha=0.99`,
сид `int(sha256("{fingerprint}|{N}|{M}|mca-field-v1")[:16], 16)`, только
`random.Random(seed).random()`, квантиль — линейная интерполяция.

| M | N | expected | t (1000 реплик, реальный сид) | t (20 000 реплик — референс метода) |
| --- | --- | --- | --- | --- |
| 3 | 20 | 6.67 | 2.6879 | 3.0042 |
| 5 | 50 | 10.0 | 3.182 | 3.182 |
| 10 | 100 | 10.0 | **3.3333** | 3.3333 |
| 20 | 100 | 5.0 | 3.6707 | 3.6707 |
| 50 | 500 | 10.0 | **3.8333** | 4.1527 |

Честно: таблица §3 контракта (3.00 / 3.18 / 3.33 / 3.67 / 4.15) — это **сошедшийся**
квантиль; мой прогон на 20 000 реплик его воспроизводит (3.0042 / 3.182 / 3.3333 /
3.6707 / 4.1527). Одиночный 1000-реплик прогон — одна выборка квантиля: из-за целых
счётчиков z-сетка ступенчатая, и при больших M разброс достигает ≈0.3 (2.69 вместо 3.00
для M=3; 3.83 вместо 4.15 для M=50). Значение из payload (`null_quantile`), фактическое
число реплик (`null_sims=1000`) и полный метод отдаются как есть; жёсткая приёмка
T7 (M=10,N=100 ∈ [3.0, 3.6]) выполнена. Артефакт:
`plans/features/vmq-onto-01/evidence/vmq-q0/null-calibration.json`,
sha256 `fedbafc3cf79da2b22a29ca1e27dca408e12e48a5cdd324fd5aeb64a46b1a5d8`.

## 5. Стоимость (T9-фикстура и худший случай)

| сценарий | cold | warm p50 | warm p95 |
| --- | --- | --- | --- |
| 5000 строк журнала, 6 карт (2400 выборок) | 0.1893 с | 0.061 с | 0.0678 с |
| один пул, M=50, N=5000 (худший) | 0.2967 с | 0.0001 с | — |

Калибровка мемоизируется в памяти по `(fingerprint, N, M, p, sims, alpha)` — результат
детерминирован, на диск ничего не пишется. Без памяти повторный `/api/status` платил бы
полную симуляцию на каждый поллинг; с памятью холодная цена один раз на новое `N/M`.

## 6. UI: шесть состояний, локальный харнесс

Реальные `web/index.html` + `web/app.js` кандидата, API — стабы (`/api/status` с
`random.field`, `/api/memory/initiative-vitality`, `/api/memory/intel-funnels`,
`/api/config` с реальным `module_registry.registry_for_frontend()`), поверхность —
существующий блок «Квантовая недетерминистика» на «Статусе». Payload-ы состояний
сгенерированы самим кандидатом (`field_snapshot`/`classify_field`/`_field_block`), не
написаны руками.

| состояние | 1440 | 390 | текст (1440) |
| --- | --- | --- | --- |
| `ok_blind` | ✓ | ✓ | «Наблюдений 100 · ячеек 10 · карт 1 · Состояние: норма · порог нулевой модели 3.337 · аномалий 0» |
| `ok_anomaly` | ✓ | ✓ | «Аномалия: разрежение (void) · сильнейшая ячейка ep:000 · отклонение 7.454 при пороге 3.281 · аномалий за порогом: 1» |
| `insufficient_history` | ✓ | ✓ | «Мало истории: ожидаемое на ячейку меньше 5 — нулевая модель не применяется» |
| `baseline_uncalibrated` | ✓ | ✓ | «Нулевая модель не рассчитана — аномалия не оценивается» |
| `no_data` | ✓ | ✓ | «Нет наблюдений в окне — аномалия не оценивается» |
| `unavailable` | ✓ | ✓ | «Поле недоступно — данные журнала не прочитаны» |

Проверено программно: `data-quantum-field-state` совпадает с ожидаемым; контейнер и оба
механизма (`mechanisms_kept=2`) на месте; абзац стоит **после** механизмов
(`field_after_mechanisms=true`); `scrollWidth <= innerWidth + 1` на обеих ширинах;
console/pageerror = 0. Скриншоты: `shots/field-<state>-<width>.png` (12 файлов),
машинный результат — `ui-result.json`. Живой прод-рендер не снимался (админ-поверхность
за аутентификацией) — это и не требовалось: харнесс использует реальные байты кандидата.

## 7. Смежные наборы и base-RED

17 файлов (random source A–E + JS, random applications A–D, status service, status UI
merge, asap8 status UI, evol001 статус-виджеты, webapp parity/providers, asap5 random
bootstrap):

- кандидат `c7e6e95a3`: **7 failed / 251 passed**;
- база `aa4e9098a` (detached worktree): **7 failed / 251 passed**, ровно тот же набор node id.

RED-список (воспроизведён на базе, не регрессия кандидата): `test_reason_codes_additive_only`
(посторонние `reason_code`-литералы в `mca_random_source.py` отсутствуют в
`mca_events.REASON_CODES` — подтверждено сканом блобa базы: 10 литералов),
`test_status_section_ui_merge_round1019::test_mode_version_line_removed`,
5 тестов `test_evol001_005_status_widgets` (shared-row/record-modal). Другие известные
base-red строки из `plans/backlog.md` (`BL-RECOVERY-PIN-GUARD`,
`BL-RECOVERY-PROJECTION-STUB`, `BL-RECOVERY-WRITEPOINT-PIN`,
`BL-QRNG-WEBAPP-PREEXISTING`) лежат вне выбранного набора; мой диф их не касается, новых
write-точек не добавлено (T9 проверяет отсутствие записей).

## 8. Границы и парки (честно)

1. Реальные `attractor/void/power` на прод-журнале: при объёме личного бота слой штатно
   отдаёт `no_data`/`insufficient_history`; наблюдается естественным накоплением, не
   блокер и не задача владельцу.
2. Семантические ячейки (тема × период) — `UI-01`/§6.5; математика не меняется (меняется
   только `cells`).
3. Внутри одного `pick` выбор k из M без возвращения моделируется как независимые
   выборки; расхождение консервативно из-за гейта `expected ≥ 5`; точная per-run
   нуль-модель отложена.
4. 1000-реплик оценка квантиля шумная (см. §4); при необходимости стабильного порога
   число реплик можно поднять отдельным решением — здесь контрактное значение 1000
   соблюдено.
5. `selection_changed → decision_delivered` — `Q-09`/`I-05`/`I-06`; слой отдаёт
   детерминированный fingerprint и классификатор.
6. Живой отрендеренный снимок на проде не снимался (аутентификация); рендер проверен
   локальным харнессом на реальных байтах кандидата.
7. Версия приложения не поднималась (bump — шаг релизной сборки); `?v=__APP_VERSION__`
   обновится штатно.

## 9. Rollback

Revert шести аддитивных путей — в данных откатывать нечего: ни миграций, ни записей, ни
настроек, ни кэшей на диске. `/api/status` без блока `field` остаётся валидным
(клиент проверяет `ready`).

## 10. Воспроизведение проверок

Скрипты проверок лежат в `harness/` (не продуктовый код, в write scope не входят):
`ui_q07_harness.py` (локальный рендер шести состояний), `mutate_q07.py` (M1/M2/M3 с
откатом файла), `gen_null_calibration.py` (артефакт калибровки), `perf_q07.py` /
`perf_q07_worst.py` (стоимость), `base_reason_probe.py` (base-RED сканом блобa базы).

Они пишут временные файлы (sqlite, `shots/`, `payloads.json`, `ui-result.json`) **рядом с
собой** и содержат абсолютный путь worktree кандидата. Перед повторным прогоном скопируйте
нужный скрипт в scratch-каталог (`workflow_housekeeping.py allocate`) и поправьте `WT`/
`HERE`; в репозитории прогонять их не нужно — результат зафиксирован в этом каталоге
(`ui-result.json`, `shots/*.png`).

Битые скретч-БД и отладочные снимки удалены; рабочие каталоги прогонов закрыты
(`run-close`), detached base-RED worktree снят и его регистрация закрыта (`unit-close
q07-base-red`, `cleanup_complete=true`). Кандидатный worktree сохранён для ревью/деплоя —
точная запись удержания в `retention.json` (`unit-check --retention-file`, `0` unaccounted).


