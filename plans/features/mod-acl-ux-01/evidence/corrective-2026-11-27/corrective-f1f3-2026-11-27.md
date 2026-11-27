# MOD-ACL-UX-01 — корректив по ревью F1–F3 (2026-11-27)

> **Актуальность:** разделы F1 (total) и F2 (hit-area) исправлены в r2 — см. `corrective-r2-2026-11-27.md` (кандидат `9c327dab2`).

- **Ветка:** `fix/mod-acl-corrective-2.58.258` (та же), родитель — `13fc717c7`, база — выложенный `9516c9125` (2.58.257).
- **Кандидат:** `5be35bcf5453fb21e6de86a63ae34f111fe7156e` (`origin` = тот же SHA, push без force).
- **Scope:** `web/app.js`, `web/static/app.css`, `tests/js/mod_acl_ux_m5c_corrective_test.js`, `tests/js/mod_acl_ux_m4a_w2b_history_test.js`, новый `tests/test_mod_acl_ux_m5c_corrective_e2e.py`. D1/D4/D5 и D6 не трогались; карты/progress не менялись; деплоя не было; прод — только read-only GET.
- **Заменяет** в `index.md` этого каталога разделы про D2 (счётчик) и D3 (hit-area): там были неверные выводы, здесь — исправленные и проверенные поведенчески.

## 1. F1 — счётчик журнала ≠ размер страницы

**Было:** `historyEnvelopeText` печатал «записей в журнале: N», где N = `len(rows)` ответа `/api/memory/lessons` (limit≤500). Прод: `limit=100 → 100`, `limit=500 → 500`, при реальном журнале 544 записи (`counters.lessons = 1+464+79`). Размер страницы выдавался за число записей.

**Стало** (`web/app.js`):
- `на странице: N` — ровно возвращённые строки;
- `всего в журнале: T` — реальный total из **существующего** источника `/api/experience/pipeline` того же scope: `learning_analytics.lessons.total` либо сумма `counters.lessons` (новый метод `lessonsJournalTotal()`); если pipeline ещё не загружен — печатается только страница, без утверждения о журнале;
- `disabled` → «функция выключена» (без чисел); неизвестный код состояния называется как состояние.

**Живые числа (production, read-only):**

| Источник | Значение |
|---|---|
| `/api/memory/lessons?chat_id=-1004482340693&limit=100` | `count=100`, статусы `{active, suspended, superseded}` |
| `/api/memory/lessons?...&limit=500` | `count=500` (та же природа — страница) |
| `/api/experience/pipeline?chat_id=-1004482340693` | `counters.lessons = {active:1, suspended:464, superseded:79}` → total **544** |

**Живой рендер (исправленная статика + прод API):**
- до загрузки pipeline: `· на странице: 100`;
- после реального GET pipeline: `· на странице: 100 · всего в журнале: 544`;
- строка «Сейчас» целиком: `Сейчас: 27.11.2026, 19:54:22 · ошибка/способ · чат -1004482340693 · активен · на странице: 100 · всего в журнале: 544` — `записей в журнале:` и `implemented` отсутствуют.

**Тест (различающий, `tests/js/mod_acl_ux_m5c_corrective_test.js`):** `limit=100` и `limit=500` при одном журнале 544 → `на странице: 100 · всего в журнале: 544` / `на странице: 500 · всего в журнале: 544`; обе строки различаются, ни одна не содержит `в журнале: 100/500`; отдельно проверены «total неизвестен» (только страница) и fallback `learning_analytics.lessons.total`.

## 2. F2 — реальная hit-area ±20 px

**Было:** `.module-tristate { overflow: hidden }` обрезал `::after { inset: -11px 0 }`; `elementFromPoint` на ±12…±22 попадал в подпись/строку состояния, не в кнопку.

**Стало** (`web/static/app.css`, блок `(pointer: coarse), (max-width: 767px)`):
- `.module-card .module-tristate { overflow: visible }` — контейнер больше не режет hit-area;
- скругление пилюли держат крайние кнопки (`:first-child`/`:last-child` radius), поэтому визуальное состояние `.active` не выпирает;
- `.module-card .module-tristate-btn::after { inset: -20px 0 }` — вертикальный inset только (горизонтальные 0: соседние кнопки не перекрываются);
- визуальная высота кнопки осталась **22 px**, карточка — **161 px** (в допуске 132–164), «Открыть» (24 px, свой `::after ±11`) не тронут.

**Живой замер (эмуляция устройства, прод API):**

| Проверка | 390×844 | 320×568 |
|---|---|---|
| `elementFromPoint` на −20 / −14 / 0 / +14 / +20 | все → та же кнопка `on` | все → та же кнопка `on` |
| центр кнопки «Открыть» | → `OPEN` (не перехвачена) | → `OPEN` |
| высота карточки | 161 px | 161 px |
| горизонтальный скролл | 0 | 0 |

Побочный эффект, зафиксированный осознанно: зона ±20 перекрывает подпись контрола и строку состояния этого же контрола — тап по ним теперь переключает тот же tri-state. Чужие контролы и «Открыть» не затронуты.

## 3. F3 — поведенческий гейт вместо текстовых проверок

- **Новый** `tests/test_mod_acl_ux_m5c_corrective_e2e.py`: существующий стенд `tools/ui_mod_acl_m4_catalog_e2e.py` + реальный Chromium; на 390/320 проверяет `elementFromPoint` (±20 = та же кнопка), центральный тап «Открыть», высоту карточки 131–165 и отсутствие горизонтального скролла. Без Playwright/Chromium честно `skip`.
- Текстовые D3-проверки в node-юните больше не выдают себя за доказательство hit-area: они проверяют только CSS-инварианты (inset −20, отсутствие обрезания, высота 22), а поведение закрывает e2e.
- Тест F1 переписан на различение страницы и журнала (см. §1).

**RED на текущем кандидате `13fc717c7`:**

| Гейт | Результат |
|---|---|
| `node tests/js/mod_acl_ux_m5c_corrective_test.js` | **11 / 46 fail** — «получено `записей в журнале: 100`», «±20 не расширен» (`raw/f1f3-red-13fc717c7-unit.txt`) |
| `pytest tests/test_mod_acl_ux_m5c_corrective_e2e.py` | **2 failed** — `320px: m20 попал в {'tag':'SPAN','cls':'module-control-row__label'}` и то же для 390 (`raw/f1f3-red-13fc717c7-e2e.txt`) |

**GREEN на кандидате `5be35bcf5`:** unit `46 checks OK`, e2e `2 passed` (`raw/f1f3-green-unit.txt`, `raw/f1f3-green-e2e.txt`).

## 4. Прогоны (кандидат)

| Набор | Результат |
|---|---|
| `tests/js/mod_acl_ux_m5c_corrective_test.js` | 46 checks OK |
| `tests/test_mod_acl_ux_m5c_corrective_e2e.py` | 2 passed |
| `tests/js/mod_acl_ux_m4_catalog_test.js` | 207 проверок OK |
| `tests/js/mod_acl_ux_m4a_w2a_tabs_freshness_test.js` | 142 проверки OK |
| `tests/js/round1025_f4_module_store_test.js` | MODULE-STORE-OK |
| `pytest tests/test_mod_acl_ux_m5b_shared_review.py tests/test_asap8_f5_module_truth.py` | 30 passed |
| `pytest tests/test_mod_acl_ux_01_m4_catalog.py tests/test_mod_acl_ux_01_m3_module_routes.py tests/test_mod_acl_ux_01_m4_module_params.py` | 18 passed, 1 предсуществующий fail |
| `pytest tests/test_webapp_js_unit.py` | 41 passed, 7 предсуществующих fail |

**Предсуществующие падения (не чинились, воспроизведены на базе):**
- `tests/js/mod_acl_ux_m4a_w2b_history_test.js` → `B3 не-админ: ни одного запроса к oversight API` (`raw/f1f3-preexisting-w2b.txt`), тот же node id на `9516c9125`;
- `tests/test_mod_acl_ux_01_m4_module_params.py::test_js_fixture_matches_live_contract` (fixture drift, падает и на базе);
- `tests/test_webapp_js_unit.py`: `test_js_unit_routing_and_scope_guard`, `test_js_unit_round1024_image_key`, `test_js_unit_round1025_hotfix7_shell_glass_heartbeat`, `…hotfix8_shell_aurora`, `…hotfix9_shell_flex_glass_aurora`, `…hotfix10_glass_geometry_bg`, `…f7_permsoc_local`.

## 5. Визуальная проверка (1440/390/320, реальный backend read-only)

Исправленная статика отдавалась через `context.route` (index.html/app.js/app.css кандидата), `/api/*` — production с owner-`initData`, только GET.

| Проверка | 1440 | 390 | 320 |
|---|---|---|---|
| счётчик | `на странице: 100` (после pipeline — `+ всего в журнале: 544`) | `на странице: 100` | `на странице: 100` |
| `записей в журнале:` / `implemented` | нет | нет | нет |
| чипы | `Настройка: Включено` · `Исполняется` · `Готовность не проверяется` · `Измерение не подтверждено` · `Источник: общая настройка` | то же | то же |
| состояние | `Включено · измерение не подтверждено` | — | — |
| `data-workspace-phrase` | 0 | 0 | 0 |
| hit-area ±20 | — | `on` | `on` |
| «Открыть» центр | — | `OPEN` | `OPEN` |
| reduced motion | `.spinner`: `animationName=none`, `0s` | — | — |
| console/page errors | 0 | 0 | 0 |

Скриншоты: `shots/f1f3-after-experience-1440.png`, `shots/f1f3-after-journal-total-1440.png`, `shots/f1f3-after-catalog-390.png`, `shots/f1f3-after-catalog-320.png`, `shots/f1f3-hit-390.png`, `shots/f1f3-hit-320.png`, `shots/f1f3-total-1440.png`. RED baseline прошлого раунда — `shots/before-*`.

## 6. Ограничения

1. Деплоя не было: визуальная проверка — исправленная статика + прод API через перехват, не выложенный артефакт.
2. `всего в журнале` появляется только когда `/api/experience/pipeline` того же scope уже загружен; до этого честно печатается только «на странице: N».
3. Hit-area измерена `elementFromPoint` в Chromium; реальный палец/устройство не использовались, keyboard overlay недоступен.
4. «Открыть» проверена по центру; её собственный `::after ±11` не менялся.
5. Предсуществующие падения перечислены и не исправлялись (вне scope F1–F3).

## 7. Воспроизведение

```bash
git checkout fix/mod-acl-corrective-2.58.258
node tests/js/mod_acl_ux_m5c_corrective_test.js           # 46 checks OK
pytest tests/test_mod_acl_ux_m5c_corrective_e2e.py -q     # 2 passed (нужен chromium)
pytest tests/test_mod_acl_ux_m5b_shared_review.py tests/test_asap8_f5_module_truth.py -q  # 30 passed
# RED: git checkout 13fc717c7 -- web/ && node tests/js/mod_acl_ux_m5c_corrective_test.js
```

Манифест sha256 — `sha256.txt` (пересчитан с этим файлом).
