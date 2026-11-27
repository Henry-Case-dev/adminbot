# MOD-ACL-UX-01 corrective — независимое ре-ревью r4 (только блокер r3: высота карточки + возврат порогов), 2026-11-28

- **Reviewer:** независимый, read-only (только этот артефакт и raw-файлы); продукт/тесты/план не редактировались.
- **Кандидат:** `d51b1afc588a389bfb0812c5fe745cb0339a1957`, tree `2800c90b68108551a126c44a1024b7ba3d1cebf6`, ветка `fix/mod-acl-corrective-2.58.258`, `origin` = тот же SHA; предыдущий `9c327dab2` (r2), база/деплой `9516c9125` (2.58.257).
- **Delta r3 (`git diff --name-only 9c327dab2..d51b1afc5`):** 3 файла — `web/static/app.css`, `tests/test_mod_acl_ux_m5c_corrective_e2e.py`, `tools/ui_mod_acl_m4_catalog_e2e.py`. `services/**`, конфиги, флаги, таблицы, эндпоинты, версия — не менялись (`git diff --name-only 9516c9125..d51b1afc5 | grep -E 'services/|config/|migrat|schema|requirements|version'` = пусто).
- **Scope этого ре-ревью:** только блокирующий пункт r3 (высота карточки 132–164 при сохранённом 44-px контроле) и возврат порогов приёмки. F1/F2 не переоткрывались (по указанию Orchestrator); проверялась только возможная регрессия от новой правки.
- **ВЕРДИКТ: APPROVED_FOR_RELEASE_PREPARATION.**

## 1. Пороги вернулись к контракту (статически, проверено лично)

| Объект | Факт | База `9516c9125` | Вывод |
|---|---|---|---|
| `tools/ui_mod_acl_m4_catalog_e2e.py` | blob `4fc9fe0e40c21ee5e76cc8ef04198ead2ba1ce7d` | blob `4fc9fe0e40c21ee5e76cc8ef04198ead2ba1ce7d` | байт-идентичен базе |
| `git diff 9516c9125 -- tools/ui_mod_acl_m4_catalog_e2e.py` | 0 строк | — | ослаблений нет |
| Проверки карточки в tool | `769: 131 <= c["h"] <= 165`; `1239/1240: maxCard/maxRow <= 165`; `1273: <= 164`; `1337: <= 164`; `1779: 131 <= minCard and maxCard <= 165` | те же | соответствует базе |
| Требование `mod_experience >= 178` | отсутствует в файле | отсутствовало | удалено |
| `tests/test_mod_acl_ux_m5c_corrective_e2e.py:205-206` | `CARD_MIN_H = 131`, `CARD_MAX_H = 164` | (в базе файла нет) | контракт, не 170–215 |

Других изменений гейтов в delta r3 нет: CSS-правка аддитивная внутри `@media (pointer: coarse), (max-width: 767px)`.

## 2. Фактическая высота карточки (независимые замеры, кандидат)

Стенд: `tools/ui_mod_acl_m4_catalog_serve.py` / e2e-server кандидата, реальный Chromium, stub `/api/**`, TMA-stub. Скрипты — `raw/probe*.py`, сырые данные — `raw/probe.json`, `raw/probe2.json`, `raw/layout.json`.

### Playwright (детерминированные замеры)

| Ширина×высота | Карточка `article.module-card` | Диапазон всех 21 карточек | tristate/кнопка | Подпись/состояние | Overflow X | Console/page errors |
|---|---|---|---|---|---|---|
| 390×844 | **161.69** | 132.0 – 161.69 | **44** | 11/13.2 · 12/14 | 390 = 390 | 0 |
| 320×568 | **161.69** | 132.0 – 161.69 | **44** | 11/13.2 · 12/14 | 320 = 320 | 0 |
| 1440×900 | **162.06** | 162.06 все | 22 (desktop, F2 не применяется — принято) | 11/13.2 · 12/16 | 1440 = 1425 | 0 |
| 768×1024 (coarse) | 161.7 | 132.0 – 161.7 (2 колонки) | **44** | — | 768 = 768 | 0 |
| 1024×768 (coarse) | 161.7 | 132.0 – 161.7 (2 колонки) | **44** | — | 1024 = 1024 | 0 |
| 1280×800 (desktop) | 162.1 | 162.1 | 22 | — | — | 0 |

Все значения внутри контракта **132–164**; mobile-карточка естественная (не за счёт `max-height`), `min-height: 132px` не срабатывает.

### Browser Use (реальный отрисованный UI, отдельный слой)

Стенд `http://127.0.0.1:8796/web/index.html#/modules`, реальный Chrome (browser-use, CDP), TMA-stub инжектирован, скриншоты `shots/bu-*`.

| Ширина | Карточки | Высота exp | min/max | Кнопка | Горизонт. скролл |
|---|---|---|---|---|---|
| 390 | 21 | **161** | 132 / 161 | **44** | нет |
| 320 | 21 | **161** (161.03) | 132 / 161 | **44** | нет |
| 1440 | 21 | **160.8** | 160.8 | 22 (desktop) | нет |

Визуально (390, 320, 1440): иерархия читаема, обрезки/наложения текста нет, «Открыть» достижима, плотность приемлемая; состояния не передаются только цветом (текст «Включено · измерение не подтверждено» и т.п. присутствует).

### Hit-area и не-интерактивность (F2, не переоткрывалось — регрессия не появилась)

- 390/320: кнопка 44 px; `elementFromPoint` в ±20, ±14, 0 от центра → `tristate:on`; центр «Открыть» → `OPEN`.
- Тап по центру подписи и строки состояния → **0 POST**; положительный контроль (тап по пилюле) → **1 POST** (`/api/config`). Одинаково на 390 и 320.
- `scrollWidth == innerWidth` на всех ширинах; ошибок 0.

### Риск-контрпример (сокращение линейных размеров не ломает hit-area/строку)

- Самый длинный реальный текст состояния: `mod_checkup` — «Включено, но заблокировано аварийным переключателем сервера» (61 символ): `scrollWidth 376 > clientWidth 278/279` → обрезается **ellipsis**, полный текст в `title` и `aria-label` (проверено в отрисованном Chrome).
- Синтетическое удлинение состояния (`raw/probe2.json`, `stressLongState`): `cardH` не меняется (161.7 на 390/320), `line-height` остаётся 14 px, карточка не растёт — риск «длинный статус увеличивает высоту» отсутствует.
- Проверка соседних интерактивных зон: `below2` под строкой состояния → `DIV.module-card-footer`, не «Открыть»; тап в центр строки состояния не активирует кнопку (0 POST).

## 3. Что именно сокращено (проверено по diff и computed styles)

Только внутри `@media (pointer: coarse), (max-width: 767px)`:

| Свойство | Было (r2) | Стало (r3) | Δ |
|---|---|---|---|
| `.module-card` padding (верт.) | 10 + 10 | 6 + 6 | −8 |
| `.module-card` gap | 2 | 0 | −2 |
| `.module-card-body` gap | 4 | 2 | −4 |
| `.module-state` line-height | 16 | 14 | −2 |
| `.module-card-phrase` line-height | 1.35 (16.2) | 1.25 (15) | −2 |
| `.module-card-footer` padding-top | 2 | 0 | −2 |
| Кнопка tri-state | 44 | **44** | 0 |

Кегли не уменьшены: title 14/17.5, phrase 12/15, подпись 11/13.2, состояние 12/14 (computed). Контент не удалён: заголовок, описание (2 строки), подпись, строка состояния, чип «Часть «Памяти»», «Проверено», «Открыть» присутствуют на скриншотах. Наложений нет: `phraseLabel/pillLabel/pillState = false`, зазоры ≥0. Desktop-правила не тронуты: на 1440 `phrase line-height 16.2`, `state 16`, пилюля 22 px — как в базе.

## 4. RED/GREEN (мои прогоны)

- **RED (контрактные пороги против r2-web):** `tests/test_mod_acl_ux_m5c_corrective_e2e.py` кандидата, запущенный на `web/` из `9c327dab2`, — **2 failed, 3 passed**: `390px: высота карточки 182 вне 131–164`, `320px: … 182 …` (`raw/red-r2-with-contract-thresholds.txt`). F1/F2-тесты при этом зелёные — блокер был именно высотой.
- **GREEN (кандидат):** e2e **5 passed** (23.44 s); unit **54 checks OK**; `mod_acl_ux_m4_catalog_test.js` **207**; `mod_acl_ux_m4a_w2a_tabs_freshness_test.js` **142**; `round1025_f4_module_store_test.js` OK; `pytest m5b_shared_review + asap8_f5_module_truth` **30 passed**; `pytest m4_catalog + m3_module_routes + m4_module_params` **18 passed, 1 pre-existing fail** (`test_js_fixture_matches_live_contract`); `test_webapp_js_unit.py` **41 passed, 7 pre-existing fail** — те же 7 node id на базе `9516c9125` (проверено прогоном на базовом worktree).
- **Предсуществующие (по node id / сообщению, подтверждены прогоном на базе):** `mod_acl_ux_m4a_w2b_history_test.js` B3 (падает идентично на базе: `1 !== 0`); `m4_module_params::test_js_fixture_matches_live_contract`; `routing_and_scope_guard`, `round1024_image_key`, `hotfix7/8/9/10`, `f7_permsoc_local`.
- **Catalogue e2e (`tools/ui_mod_acl_m4_catalog_e2e.py`):** кандидат **12 failures**, r2 (`9c327dab2`) — **ровно те же 12**, база `9516c9125` — **4**. Все проверки высоты в tool зелёные на кандидате: `r1_badge_390=161.6875`, `320=161.6875`, `1440/1280=162.0625`. Дельта 8 (4 уникальных × 2 ширины) — это устаревшие ожидания конверта «Опыта», вызванные принятой формулировкой F1 (см. R4-B1). Идентичный набор на r2 доказывает: r3 ничего не добавил.

## 5. Изоляция

`git diff 9c327dab2..d51b1afc5` = 3 файла (CSS + тестовые константы + восстановление tool). Нет изменений `services/**`, конфигов, флагов, таблиц/схемы, эндпоинтов; версия не поднята; `origin` = SHA кандидата; worktree кандидата чистый (после моих прогонов untracked-артефакты удалены).

## 6. Findings

### R4-B1 (BACKLOG_ONLY, не блокирует): устаревшие ожидания M4A-конверта «Опыта» после принятого F1

- **Где:** `tools/ui_mod_acl_m4_catalog_e2e.py`, checks `W2b B2 experience: строка конверта`, `experience/history: конверт`, `off-конверт`, `empty-конверт`.
- **Expected (tool, база 2.58.257):** `Всего: 4 / implemented`, `Всего: 0 / disabled`, `Всего: 0 / not_run`.
- **Actual (кандидат и r2):** `· на странице: 4`, `· функция выключена`, `· на странице: 0 · записей нет` (двойной учёт tool: 6 уникальных = 12 строк).
- **Почему не блокер:** это не неверное число, а осознанная формулировка F1 (страница ≠ журнал); полный итог журнала проверен e2e scope-тестом (544/4899, чужой total не показывается). Набор идентичен на r2, т.е. не вызван правкой r3. Требует отдельного обновления ожиданий tool с обоснованием (как ранее в `evidence/triage-m4a-e2e-2026-11-26/index.md` для двух базовых проверок).
- **Факт для фона:** база `9516c9125` даёт 4 известных stale-провала («запросов 3→3», «B3 random рядов чипов 0»), кандидат — 12.

### R4-B2 (BACKLOG_ONLY, pre-existing visual/a11y): denied-строка обрезается без ellipsis на 320

- **Где:** `.module-state--denied` (карточка «Бюджеты»), 320×568.
- **Expected:** обрезка с ellipsis и полным текстом в `title`/`aria-label`.
- **Actual:** `scrollWidth 301 > clientWidth 279`, `text-overflow: clip`, `title=null`, `aria-label=null` → «Ваша роль: global_admin» визуально читается как «global_ad».
- **Почему не блокер:** правило `.module-state { white-space: nowrap; overflow: hidden }` и разметка denied идентичны базе `9516c9125`; вертикальная правка r3 на это не влияет (denied-карточка 132 px). Рекомендация: включить ellipsis + title для `.module-state--denied`.

### R4-B3 (note): точность чисел в evidence Builder

Builder в `corrective-r3-2026-11-28.md` указывает 161.0/161.0/160.8; мои замеры 161.7/161.7/162.1 (Playwright) и 161/161/160.8 (Browser Use). Расхождение ≤1.2 px, на выводы не влияет; для будущих отчётов лучше указывать источник и DPR.

### R4-B4 (note, pre-existing — не регрессия): тап по центру строки состояния открывает страницу модуля

На базе `9516c9125` и на кандидате одинаково: тап по центру `.module-state` → навигация `/modules` → `/modules/experience`, 0 POST. Поведение карточки (клик по телу открывает модуль) не менялось r3; фиксируется, чтобы не приписать его правке.

### R4-B5 (note): B4 предыдущего ревью (заливка активного сегмента пилюли) не затрагивался и не переоткрывался.

## 7. Row-level (затронутые требования)

| Row | Результат | Основание |
|---|---|---|
| `MAC-S9-BL-09` | без изменений, fixed (F1 не переоткрывался); регрессии от r3 нет | e2e scope-тест 3 passed, F1-пробы r3 |
| `MAC-AC-11` | без изменений, fixed (KPI журнала) | там же |
| `MAC-S9-BL-11` | подтверждён: реальные 44 px, ±20 → та же кнопка, подпись/состояние 0 POST, положительный контроль 1 POST, «Открыть» не перехвачена | `raw/probe.json`, `raw/hit-overlap.json` |
| `MAC-S10-18` | карточка 132–164 теперь bindable на 390/320/1440 и coarse 768/1024 при 44-px контроле | `raw/probe.json`, `raw/layout.json`, `shots/bu-*` |
| `MAC-S17-728` | закрывается только после деплоя (runtime-привязка), до деплоя — не закрывается | — |

## 8. Ограничения доказательств

1. Кандидат не задеплоен: замеры — на статической сборке кандидата (локальный стенд со stub `/api/**`), production не затрагивался.
2. Только Chromium (Playwright + реальный Chrome через Browser Use); WebKit/Firefox не проверялись — контракт задан в px и не зависит от движка, но субпиксельные ±1 px возможны.
3. Browser Use-замеры на 390/320 дают 161.0–161.03, Playwright 161.69 — разница из-за DPR/шрифтового окружения; все значения внутри 132–164.
4. Счётчики 544/4899 в e2e — stub-снимки, не live production.
5. Проверка «гейт не ослаблен» статическая (blob/diff) + прогон tool на кандидате (12 failures не про высоту, см. R4-B1).

## 9. Воспроизведение (команды, кандидат, cwd = worktree кандидата)

```bash
node tests/js/mod_acl_ux_m5c_corrective_test.js                      # 54 checks OK
python -m pytest tests/test_mod_acl_ux_m5c_corrective_e2e.py -q      # 5 passed
python tools/ui_mod_acl_m4_catalog_e2e.py                            # 12 failures (см. R4-B1), высоты зелёные
node tests/js/mod_acl_ux_m4_catalog_test.js                          # 207
node tests/js/mod_acl_ux_m4a_w2a_tabs_freshness_test.js              # 142
node tests/js/round1025_f4_module_store_test.js                      # OK
python -m pytest tests/test_mod_acl_ux_m5b_shared_review.py tests/test_asap8_f5_module_truth.py -q   # 30 passed
python -m pytest tests/test_mod_acl_ux_01_m4_catalog.py tests/test_mod_acl_ux_01_m3_module_routes.py tests/test_mod_acl_ux_01_m4_module_params.py -q  # 18 passed, 1 pre-existing
# RED: e2e кандидата на web из 9c327dab2 -> 2 failed (182 вне 131-164)
```

## Raw evidence

`raw/probe.json`, `raw/probe2.json`, `raw/layout.json`, `raw/hit-overlap.json`, `raw/base-state-click.json`, `raw/catalog-e2e.txt`, `raw/catalog-e2e-r2-9c327dab2.txt`, `raw/catalog-e2e-base-9516c9125.txt`, `raw/red-r2-with-contract-thresholds.txt`, `raw/tma_stub.js`, `raw/probe*.py`, `shots/bu-390-catalog.png`, `shots/bu-390-card-view.png`, `shots/bu-320-checkup.png`, `shots/bu-1440-catalog.png`, `shots/card-390/320/1440.png`, `shots/stress-*.png`.