# UR-C — следующий bounded кластер после UR-10 (решение PM, 2026-11-24)

Роль: **PM**. Локальное время 2026-11-24 09:20 +12:00 (2026-11-23 21:20Z).
Режим: read-only инспекция карты и кода `1fa1fbc22` + запись планировочных документов.
Продукт, тесты, конфиг, `progress_scope.json`, `workflow_state.md` не менялись.
Deploy/SSH/LLM/прод не вызывались. QRNG-файлы (`mca_random_source.py`, `web/app.js`,
`param_catalog.py`) не трогались.

Вход: UR-10 bound `95136f7ae`; карта 262 = 181 V / 81 P; UR-C 66 = 38 V / 28 P, PARTIAL 0.

```json
{
  "decision": "ur_12_summary_watermark",
  "recorded_at": "2026-11-24",
  "slice": "UR-C",
  "cluster": "UR-12",
  "title": "running summary по watermark/вытеснению, параметры как legacy/compat, soft bound чтения",
  "rows": ["UR-12.1", "UR-12.2", "UR-12.3", "UR-12.5"],
  "deferred_rows": {"UR-12.4": "UI-часть (охват/новизна конспекта) — UR-21.12 / UR-F"},
  "base_required": "tip после UR-10 (сейчас 1fa1fbc22) + QRNG param_catalog released",
  "dispatch_timing": "after QRNG P5A/UI-06 releases services/param_catalog.py; not parallel on that file",
  "product_change_expected": "metadata-only в param_catalog (no_op/legacy + тексты); поведение summary уже реализовано",
  "architect_required": false,
  "counts_unchanged": {"total": 262, "VERIFIED": 181, "PENDING": 81,
                       "ur_c_verified": 38, "ur_c_pending": 28},
  "rows_expected_after_success": {"total": 262, "VERIFIED": 185, "PENDING": 77,
                                   "ur_c_verified": 42, "ur_c_pending": 24},
  "new_gates": 0,
  "whole_ur_c": false
}
```

## 1. Почему UR-12 и почему это bounded

Инспекция `1fa1fbc22` показывает: **поведение UR-12 уже реализовано** и покрыто частично,
остаток — параметрическая семантика (пользовательская настройка/подписи) и candidate-bound proof.

| Требование | Факт в `1fa1fbc22` | Остаток |
|---|---|---|
| `UR-12.1` fill ratio не триггер; запуск по вытесняемому содержанию + watermark/source range; singleflight | `running_summary_decision()` (`summary_memory.py:670`) вызывается в `get_window_messages` (`:3968`) при `watermark_ts` и `working_window`; `_schedule_running_summary` (`:3986`) использует TaskSupervisor coalesce по умолчанию ON (`mca_gates.summary_singleflight_enabled`, ADR-1027-7 D8) | fill ratio всё ещё **пользовательская настройка** в `_PARAM_SPECS` с текстом «при заполнении доли окна бот сжимает» (`param_catalog.py:2198`), в `EFFECTIVE_STATUS_META` отсутствует; нужен `no_op` + честный текст |
| `UR-12.2` tail — внутренний fallback, не второй барьер | `CHAT_RUNNING_SUMMARY_TAIL` читается только в `_build_running_summary` (`summary_memory.py:4085`); L1/L2 окно от него не зависит | подпись каталога «Сколько последних сообщений всегда держать рядом» вводит в заблуждение; нужен текст «internal fallback конспекта» + proof |
| `UR-12.3` min raw count заменён приростом покрытого диапазона/watermark; текст конспектов сохранён, без деструктивной миграции | `level2_advance_decision()` (`:738`) вызывается live (`:4177`); комментарии фиксируют замену порога | порог остаётся в каталоге с текстом «порог сжатия»; нужен `legacy`/`no_op` + текст + proof |
| `UR-12.5` `CHAT_GLOBAL_CONTEXT_LIMIT` — soft bound первичного чтения, retrieval может брать старше, без расширения до 1000 | лимит используется как «последние N» для Global_Context (`direct_chat_service.py:12174/12275`, `:18489/18599`); retrieval старых веток доказан UR-09.1 | нужен proof, что лимит не является потолком retrieval и не расширяется механически; текст каталога |
| `UR-12.4` TTL не «забывание», UI показывает охват/новизну | backend: TTL только хранение, актуальность по watermark (`summary_memory.py:646`, `:4129`) | **UI-часть** — UR-21.12/UR-F; в этот кластер не входит |

Кластер не вводит новых контрактов: effective-config и summary-поведение уже
`ARCHITECT_VALIDATED`/реализованы; меняются только метаданные каталога и добавляется proof.

## 2. Строки и acceptance (наблюдаемый результат)

| Строка | Сценарий | Наблюдаемо |
|---|---|---|
| `UR-12.1` | Пользовательская настройка + live-триггер | `effective_meta("limits.chat_context_fill_ratio")` = `no_op` с честной причиной; ключ не редактируется как триггер; `running_summary_decision` даёт `refresh=True` только при непокрытом диапазоне > живого хвоста (`displaced_by_new_messages`), `watermark_current` — без повтора; singleflight ON коалесцирует по `running_summary:<chat>` |
| `UR-12.2` | tail как внутренний параметр | Изменение `CHAT_RUNNING_SUMMARY_TAIL` (0/1/30) не меняет L1/L2 рабочий payload/окно; tail применяется только при сборке конспекта; каталог помечает его internal fallback, не барьер доступа |
| `UR-12.3` | Продвижение широкого фона | `level2_advance_decision` не обновляет на том же покрытом диапазоне и обновляет при новом `window_end_ts`/raw; существующий текст конспекта не перезаписывается; DDL/миграции нет |
| `UR-12.5` | Soft bound чтения | Global_Context первично читает последние `CHAT_GLOBAL_CONTEXT_LIMIT`; retrieval находит релевантное сообщение старше лимита (UR-09.1-механика); значение лимита не расширяется до 1000 и не подменяет retrieval |

## 3. Write scope

- **`services/param_catalog.py`** (основное продуктовое изменение):
  - `EFFECTIVE_STATUS_META`: `limits.chat_context_fill_ratio` → `no_op` (не триггер),
    `limits.chat_running_summary_tail` → `legacy`/internal fallback,
    `limits.chat_level2_min_raw_count` → `legacy` (заменён watermark-продвижением),
    `limits.chat_global_context_limit` → `active` с честным consumer (soft bound первичного чтения);
  - тексты `_PARAM_SPECS` для этих ключей — по фактическому поведению (без «бот забывает»/«порог»);
  - при необходимости — скрыть fill ratio из пользовательской группы (не удаляя settings-ключ).
- **`tests/test_ur_12_summary_watermark.py`** (новый): decision-функции, live-триггер,
  singleflight coalesce (fake supervisor/fire_and_forget, без sleep), tail-независимость окна,
  soft bound + retrieval старше лимита, effective_meta.
- **Условно** `services/summary_memory.py` — только при доказанном дефекте wiring/watermark;
  поведение не переписывать.
- **Нельзя трогать:** `web/**` (UR-21/UR-F и QRNG UI-06), `services/mca_random_source.py`
  и `requirements.txt` (QRNG P5A), `config/settings.py` (ключи остаются для compat),
  `database.py`/DDL/миграции, промпты/пороги/квоты, второй allocator; `progress_scope.json`,
  `workflow_state.md`, `plans/current_task.md`.

## 4. Зависимости, блокеры и serialization

- **Семантических блокеров нет:** summary-поведение реализовано, retrieval старше лимита
  доказан UR-09.1, effective-config контракт валидирован.
- **Serialization (жёсткая):** QRNG P5A/UI-06 сейчас владеет `services/param_catalog.py`
  (и `web/app.js`). UR-12 **не стартует параллельно** на этом файле:
  - либо после коммита QRNG-кандидата, освобождающего `param_catalog.py`;
  - либо в отдельном worktree после согласованного file-lock; один writer на параметрический файл.
- **Read-only prep lane допустим сейчас:** черновик тестов и точный diff метаданных от
  `1fa1fbc22` без коммита и без правки `param_catalog.py`.
- **Не участвуют:** Architect, Playwright/UI, DDL/ACL, prod. UR-12.4 — отдельно с UR-21.12.

## 5. Риски и честные ограничения

| Риск | Мера |
|---|---|
| Смена пользовательской видимости параметра ломает catalog-baseline/UI-тесты | Обновлять ожидания осознанно (статус/текст), не ослаблять assertions; ключи settings не удалять |
| «Удалён из пользовательской настройки» ≠ удаление ключа | Ключ остаётся для compat/PG, статус `no_op`; фактическое скрытие поля — UR-21.08 (UI) |
| Singleflight-тест недетерминирован | Fake supervisor/fire_and_forget, проверка coalesce_key, без sleep |
| Proof превращается в «тесты ради тестов» | Каждый тест falsifiable: вернуть fill-ratio триггер/12-cap/второй cut — тест падает |
| Soft bound подменяется «расширить до 1000» | Тест фиксирует: лимит не мутируется, retrieval идёт отдельным каналом |
| Изменение summary-поведения под видом метаданных | Продуктовый диф ограничен param_catalog; при необходимости менять summary_memory — stop и отчёт |

## 6. Блокеры vs RFL

- **Блокер кластера:** только serialization с QRNG по `param_catalog.py`.
- **RFL/backlog, не блокеры:** `UR11-RFL-01/02/03/05`, `UR11A-R1-NB2/3/4`,
  `UR10-R1-NB-01..04`, `URC2B-R2-NB-02/03`, `URC3-*` — без изменений.
- **Release-гейт** остаётся красным: 24 PENDING UR-C после успеха + dependency UR-A.
- Новых гейтов/очередей нет; owner QA не назначается; whole UR-C не закрывается.

## 7. Альтернативы (почему не сейчас)

| Кластер | Строк | Причина отказа сейчас |
|---|---|---|
| `UR-21.*` (UI/UR-F) | 14 | `web/app.js` занят QRNG UI-06; нужны Playwright/Browser Use и отдельный writer; часть строк зависит от UR-12 |
| `UR-13/13.1/13.4/13.8` + `BAN-03` | 5 | 13.8/BAN-03 — масштаб/физическая пагинация (возможен продукт), 13.4 — proof факт-конвейера; менее готово |
| `UR-23.6/23.8` | 2 | `pending_reason` устарел после 2b; нужен re-triage self-repeat/ledger, вероятно поведение |
| `UR-RES-03`/`UR-09.9` | 2 | частично покрыты UR-10 (800/700/12/200) и UR-11a (единый owner); возможен малый proof/re-triage, но закроет 2 строки вместо 4 |

## 8. Готовый Builder prompt (черновик)

> Роль: Builder. Инкремент **UR-12 summary/watermark** после освобождения
> `services/param_catalog.py` QRNG-кандидатом (base = актуальный tip, сейчас `1fa1fbc22`),
> один writer. Строки: `UR-12.1`, `UR-12.2`, `UR-12.3`, `UR-12.5`.
> Продуктовый диф — metadata-only в `services/param_catalog.py`: `EFFECTIVE_STATUS_META`
> (`fill_ratio=no_op`, `running_summary_tail=legacy`, `level2_min_raw_count=legacy`,
> `global_context_limit=active soft bound`) и честные тексты `_PARAM_SPECS`; ключи
> `config/settings.py` не удалять. Новый `tests/test_ur_12_summary_watermark.py`: decision-функции
> watermark/вытеснения, live-триггер и singleflight coalesce, tail-независимость L1/L2, soft
> bound + retrieval старше лимита, effective_meta. Каждый тест falsifiable.
> Запрещено: `web/**`, `mca_random_source.py`, `requirements.txt`, DDL/миграции, промпты/пороги,
> второй allocator, owner QA. DoD: новые тесты + `test_param_catalog`/`test_ur_ui_effective_config`/
> `test_settings_helpers` зелёные; 327/89/59/161/21/live 10/UR-C-3 15/UR-11a 12/UR-10 7 зелёные;
> `py_compile`/`diff --check` 0; evidence `evidence/ur-12/builder-2026-11-24.md`.
> Если нужен второй поведенческий контракт summary или UI — **stop** и отчёт.
