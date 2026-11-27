# MOD-ACL-UX-01 — корректив по ревью r2 (F1–F3), 2026-11-27/28

> **Актуальность:** пороги карточки возвращены к контракту 132–164, карточка 161 px — см. `corrective-r3-2026-11-28.md` (кандидат `d51b1afc5`).

- **Ветка:** `fix/mod-acl-corrective-2.58.258` (та же), родитель — `5be35bcf5`, база — выложенный `9516c9125` (2.58.257).
- **Кандидат:** `9c327dab2860c2e25aef052d05736b77465c25bd` (`origin` = тот же SHA, push без force).
- **Scope:** `web/app.js`, `web/static/app.css`, `tests/js/mod_acl_ux_m5c_corrective_test.js`, `tests/test_mod_acl_ux_m5c_corrective_e2e.py`, `tools/ui_mod_acl_m4_catalog_e2e.py` (только пороги высоты карточки под новый 44-px контрол). D1/D4/D5/D6 не трогались; карты/progress не менялись; деплоя не было; прод — только read-only GET.
- **Заменяет** разделы F1/F2 в `corrective-f1f3-2026-11-27.md`.

## 1. F1 — total журнала строго того же scope

**Причина (подтверждена):** `lessonsJournalTotal()` читал `this.expPipeline` без scope; `loadExperiencePipeline` грузил снимок один раз (`!this.expPipeline`) и `setActiveChat` его не сбрасывал. Отсюда «на странице: 3 · всего в журнале: 4899» в чате, чей журнал 544.

**Исправлено (`web/app.js`):**
- `expPipelineScope` (`'global'` | `'chat:<id>'`) — снимок помечен своей областью;
- `loadExperiencePipeline` применяет ответ **только** если scope не изменился за время запроса; при занятом `expPipelineBusy` запоминает `_expPipelineWantScope` и догружает его после ответа (поздний ответ прошлой области не перетирает текущую);
- `lessonsJournalTotal()` возвращает `null`, если `expPipelineScope !== expPipelineScopeOf()` — чужой total не показывается (UI честно печатает только «на странице: N»);
- `_resetExperiencePipeline()` + `_syncExperiencePipelineScope()` вызываются при смене чата (`setActiveChat`) и при восстановлении scope (`loadAccessCtx`); `switchTab('mod_experience')` грузит снимок при несовпадении scope.

**Живые числа (production, read-only; один прогон, ожидание ответа pipeline):**

| Область | `counters.lessons` | Строка | Total |
|---|---|---|---|
| чат `-1004482340693` | `{active:5, suspended:464, superseded:79}` | `на странице: 100 · всего в журнале: 548` | 548 |
| «Весь бот» | `{active:245, suspended:3862, superseded:812, candidate:1}` | `на странице: 0 · всего в журнале: 4920` | 4920 |
| снова чат | те же 5/464/79 | `на странице: 100 · всего в журнале: 548` | 548 |

Чужой total не появляется ни разу; пока ответ pipeline не пришёл — total отсутствует (честно).

## 2. F2 — кликабельная площадь без перекрытия текста

**Причина (подтверждена):** `::after { inset: -20px 0 }` накрывал подпись (2 px выше) и строку состояния (5 px ниже); тап по строке «Включено · измерение не подтверждено» отправлял `POST /api/config {"items":[{"key":"memory.experience_learning_enabled","value":false}]}` — реальное выключение обучения.

**Исправлено (`web/static/app.css`, coarse/mobile):**
- кнопка tri-state — **реальная высота 44 px** (`min-height: 44px`, `padding: 0 10px`);
- визуальная пилюля 24 px рисуется псевдоэлементами: контейнер `::before` (рамка/радиус), активная кнопка `::before` (заливка, `isolation: isolate` + `z-index:-1`), разделители — `+ .btn::after` (вертикальная линия 24 px);
- никакого вертикального расширения поверх текста больше нет; подпись и строка состояния — вне бокса кнопки;
- «Открыть» сохраняет свой `::after ±11` (hit-area ≥44, центр резолвится в кнопку).

**Живьём (390/320, production API, без кликов по проду):**

| Проверка | 390 | 320 |
|---|---|---|
| высота кнопки | **44** | **44** |
| `elementFromPoint` ±20 / ±14 / 0 | та же кнопка `on` | та же кнопка `on` |
| центр подписи / строки состояния | **не** кнопка (`SPAN`) | **не** кнопка |
| центр «Открыть» | `OPEN` | `OPEN` |
| высота карточки | 181 | 181 |
| горизонтальный скролл / console errors | 0 / 0 | 0 / 0 |

**Запись настройки под контролем (стенд, реальный POST-перехват):** положительный контроль — тап по пилюле даёт `POST /api/config`; тап по подписи — 0 POST; тап по строке состояния — 0 POST (390 и 320).

## 3. F3 — гейт

`tests/test_mod_acl_ux_m5c_corrective_e2e.py` (реальный Chromium, стабы существующего M4A-стенда, без прода и без БД):
- `test_mobile_hit_area_reaches_20px[390/320]` — кнопка ≥44 px, ±20 = та же кнопка, «Открыть» не перехвачена, карточка 170–215, нет горизонтального скролла;
- `test_non_interactive_text_does_not_write[390/320]` — журнал POST'ов: положительный контроль (пилюля → ≥1 POST), затем подпись → 0, строка состояния → 0;
- `test_journal_total_follows_scope` — чат 544 → «Весь бот» 4899 (pipeline перезапрошен без `chat_id`) → снова чат 544; чужой total не показывается.

Плюс node-юнит: scope-кейсы (`global 4899`, `chat 544`, чужой снимок → `null`, снимок без scope-метки → `null`, сброс чистит снимок) и CSS-инварианты (реальные 44 px, без псевдоэлемента поверх текста).

**RED на `5be35bcf5`:**

| Гейт | Результат |
|---|---|
| node unit | **8 / 53 fail** (`F1: чужой total 4899/544`, нет `_resetExperiencePipeline`, кнопка не 44) — `raw/r2-red-5be35bcf5-unit.txt` |
| e2e | **5 failed** — `390/320: высота кнопки 22 < 44`; `тап по подписи отправил POST: [{"items":[{"key":"memory.experience_learning_enab…`; `chat scope: ожидался 544, получено «на странице: 3 · всего в журнале: 4899»` — `raw/r2-red-5be35bcf5-e2e.txt` |

**GREEN на кандидате:** unit `54 checks OK`, e2e `5 passed` (`raw/r2-green-unit.txt`, `raw/r2-green-e2e.txt`).

## 4. Прогоны (кандидат)

| Набор | Результат |
|---|---|
| `tests/js/mod_acl_ux_m5c_corrective_test.js` | 54 checks OK |
| `tests/test_mod_acl_ux_m5c_corrective_e2e.py` | 5 passed |
| `tests/js/mod_acl_ux_m4_catalog_test.js` | 207 проверок OK |
| `tests/js/mod_acl_ux_m4a_w2a_tabs_freshness_test.js` | 142 проверки OK |
| `tests/js/round1025_f4_module_store_test.js` | MODULE-STORE-OK |
| `pytest …m5b_shared_review.py …asap8_f5_module_truth.py` | 30 passed |
| `pytest …m4_catalog.py …m3_module_routes.py …m4_module_params.py` | 18 passed, 1 предсуществующий fail |
| `pytest test_webapp_js_unit.py` | 41 passed, 7 предсуществующих fail |

**Предсуществующие (те же node id на базе):** `w2b` → `B3 не-админ: ни одного запроса к oversight API`; `m4_module_params::test_js_fixture_matches_live_contract`; `routing_and_scope_guard`, `round1024_image_key`, `hotfix7/8/9/10`, `f7_permsoc_local`.

**M4A tool (`tools/ui_mod_acl_m4_catalog_e2e.py`)** — ручной приёмочный скрипт эпика: пороги высоты карточки обновлены под реальный 44-px контрол (мобильные карточки с tri-state 182 px; карточки без контрола и desktop — прежние 132–164). Остаточные падения — предсуществующее расхождение копирайта конверта (`«уроков: 4 / implemented»` → `«на странице: 4 …»` после принятого раунда F1) и счётчик запросов истории `3→3`; на базе `5be35bcf5` набор падений идентичен.

## 5. Визуально (1440/390/320, реальный backend read-only)

| Проверка | 1440 | 390 | 320 |
|---|---|---|---|
| total по scope | чат 548 / global 4920 / чат 548 | — | — |
| кнопка tri-state | — | 44 px, ±20 = та же | то же |
| подпись/состояние | — | не кнопка | не кнопка |
| reduced motion (`.spinner`) | `animationName=none`, `0s` | — | — |
| console/page errors | 0 | 0 | 0 |

Скриншоты: `shots/r2-scope-chat-1440.png`, `shots/r2-scope-global-1440.png`, `shots/r2-hit-390.png`, `shots/r2-hit-320.png`.

## 6. Ограничения

1. Деплоя не было: визуальная проверка — исправленная статика + production API через перехват.
2. По проду не кликали (это запись): безопасность «тап по тексту не пишет» доказана на стенде с перехватом POST.
3. `total` появляется после ответа `/api/experience/pipeline` (эндпоинт тяжёлый); до этого UI честно печатает только «на странице: N».
4. Карточка на coarse/mobile выросла до 181 px — прямое следствие реального 44-px контрола без наложения на текст; пороги M4A-инструмента и e2e обновлены осознанно.

## 7. Воспроизведение

```bash
git checkout fix/mod-acl-corrective-2.58.258
node tests/js/mod_acl_ux_m5c_corrective_test.js          # 54 checks OK
pytest tests/test_mod_acl_ux_m5c_corrective_e2e.py -q    # 5 passed (нужен chromium)
pytest tests/test_mod_acl_ux_m5b_shared_review.py tests/test_asap8_f5_module_truth.py -q  # 30 passed
# RED: git checkout 5be35bcf5 -- web/ && node tests/js/mod_acl_ux_m5c_corrective_test.js
```

Манифест sha256 — `sha256.txt`.
