# VMQ-TIME-09 - независимое ревью R2 (corrective F1-F4)

**Кандидат:** `fix/vmq-time09`, tip `f4d67b332705b54892b86faca52f5a7545c12bf2`; продуктовые коммиты `738bd3a2` + `ee94ddf9` + `4c23f4b4`; база/deployed `f68e7631dede326995b985bf8c3849d62def1bcb` (2.58.217, content `b6c9bb0b`, schema 48). Предыдущий ревью-tip `eefd555c2`; `review-r1.md` (коммит `3507b8f3`) прочитан.
**Ревью-окружение:** собственный чистый detached-worktree (`.../time09-review-r2-15c3d6ce06ae-8deaf9a5`) от точного tip; Python 3.12.0, pytest 9.1.1, node v24.16.0, Playwright Chromium; production/SSH/БД не трогались, деплоя нет.
**Вердикт: APPROVED FOR RELEASE PREPARATION.** F1-F4 закрыты и воспроизведены на реальном рендере; backend не менялся; обязательные прогоны и мутации подтверждают фиксы. Блокеров нет; 4 неблокирующих nit/backlog (ниже). Финальная проверка живого хода после выката остаётся агентской post-deploy, в этот вердикт не входит.

## 1. Точность tip и границы diff

- `git rev-parse HEAD` = `f4d67b332705b54892b86faca52f5a7545c12bf2`; worktree чистый; `git diff --check` по `web/`, `services/`, `tests/` = 0.
- `git diff eefd555c2..HEAD -- services web/api handlers config` = **0 файлов**: backend, routes, схема и trace_id-протяжка не менялись с ревью R1.
- Продуктовый diff corrective ограничен `web/app.js`, `web/index.html`, `web/static/status-analytics.js` (плюс тесты/evidence); новых endpoint/store/DDL/флагов/LLM-вызовов нет; `@api_router` не менялся (routes.py sha256 = `4faa0a53...`).
- Байт-идентичны базе (проверено `git diff --quiet`): `web/static/app.css` (`dbea5eb0...`), `web/app.py`, `handlers/web.py`, `web/api/memory_overview.py`, `services/memory_diagnostics.py`, `services/database.py`, `config/settings.py`, `tests/fixtures/round1025/f8_baseline.json`, `web/static/glass.js`, `web/static/polygon-background.js`, `web/static/aurora-flow.js`, `web/static/vendor/liquidglass.core.0.5.3.min.js`.
- В `tests/js/evol_glass_seam_test.js:205` добавлен allowlist `web/static/status-analytics.js`: это локальная защита от изменений оптики в грязном worktree; `PROTECTED`-список и побайтовые проверки не изменены. Проверено: правка `status-analytics.js` тест проходит, правка `glass.js` - падает; на чистом дереве `EVOL-GLASS-SEAM-OK`. Легитимно.
- `tests/test_round1025_f8_registry.py:270`: комментарий исправлен на 63 уникальных пути (факт 63 на базе и кандидате); пин не менялся, `f8_baseline` не переиздавался.

## 2. Независимые прогоны и челленджи

| Проверка | Результат |
|---|---|
| `node tests/js/vmq_time09_year_coverage_ui_test.js` | `VMQ-TIME09-UNIT-OK` |
| `pytest tests/test_vmq_time09_turn_coverage.py -q` | **13 passed** (11.71 s) |
| affected 16 файлов | **482 passed** (58.30 s) |
| mandatory 386 (24 файла) | **386 passed** (34.52 s) |
| Playwright 1280/390/320 | `ok=true`, **66/66**, console 0, `retrieval_coverage=0` |
| JS full на кандидате | **124 файла, 4 failed**: `asap6_wave2_ux_tabs`, `evol_cog_scene`, `round1025_ia_routing`, `ur_ui_settings` |
| JS full на базе `f68e7631d` | **123 файла, те же 4** -> регрессий 0 |
| QRNG P1/P3 + voice (5 файлов) | **204 passed** |
| `node tests/js/evol_glass_seam_test.js` | `EVOL-GLASS-SEAM-OK`; allowlist-проба (правка status-analytics) проходит, правка glass.js падает |

### RED-воспроизведение corrective (финальные тесты на старом UI)

Временно вернул `web/app.js`, `web/index.html`, `web/static/status-analytics.js` к `eefd555c2` (тесты HEAD) и прогнал e2e: **12 провалов из 66**, в т.ч. `analytics_no_unknown_next_to_years`, `analytics_turn2_label`, `status_excluded_unknown`, `status_zero_writer_no_facts`, `status_single_latest_label_*`, `status_aria_busy_on_block_*`, `status_last_request_turn1`, `status_latest_shows_current_run`. После возврата файлов дерево чистое. Записанный RED-артефакт содержит 65 проверок/11 провалов (`status_latest_shows_current_run` добавлен позже) - см. N1.

### Мои мутации (2, обе убиты и откачены)

1. **MUT-R2-A:** удалить `yearsPresent: yearsPresent,` из `_runView` (исходный F1). Node: `AssertionError: F1: view model обязан нести yearsPresent (его читает шаблон)`; Playwright: единственный провал `analytics_no_unknown_next_to_years`. Откат - node OK.
2. **MUT-R2-B:** `_writerRow().yearsText` вернуть к `yearsText(years)` без `|| {}` (исходный F3). Node: `AssertionError: F3: Writer measured zero - «нет фактов»`. Откат - node OK.

### Независимый рендер (свои стабы, не сценарии автора)

- 4 вызова: данные (2), unknown (`years_present=false`), измеренный ноль (`years_present=true, years=null, reason=retrieval_empty`). На 1280/390/320: строки с годами **не содержат** «нет данных» (bad=0); unknown-строка содержит «нет данных»; zero-строка содержит `0 фактов (выдача пуста, причина: retrieval_empty)`; overflow = 0.
- `excluded_present=false`: Status «Исключено: нет данных», Analytics «исключено: нет данных»; при `present=true` пять причин/числа сохранены.
- Writer: `years=null, years_present=true` -> «нет фактов»; `years_present=false` -> «нет данных»; ложных нулей нет.
- F4 в полёте (fetch turn=2 задержан на 900 ms): сразу после клика spinner=true, `[data-rc-run]`=0, runline пуст, `aria-busy=true`; после ответа «ход 2 из 2» с данными turn=2. Возврат в Статус: «последний ход», последний запрос `turn=1`.

### Реальный браузер (browse, Brave; Browser Use недоступен)

Открыт тот же harness-стаб в реальном Brave: 1280/390/320. Status: чипы годов, пять причин, «последний ход», 44 px, без обрезки; Analytics: строки 1-2 без «нет данных», unknown-строка с «нет данных», zero-строка с причиной, `overflow=0`, `cardOverflow=0`; после «предыдущий» - «ход 2 из 2», после возврата - «последний ход». Скриншоты: `C:\Users\main\AppData\Local\Temp\time09-r2\analytics_1280.png`, `analytics_390b.png`, `analytics_320.png`, `status_1280.png`, `status_320.png`.

## 3. Проверка закрытия F1-F4

| # | Место | Что проверено | Результат |
|---|---|---|---|
| F1 | `web/static/status-analytics.js:203-235`, `:216`; `web/index.html:9502`, `:9529` | `_runView` возвращает `yearsPresent`; шаблон читает именно его; при данных подпись «нет данных» не выводится | Закрыт: модель/шаблон согласованы, рендер 1280/390/320 без противоречия; node-ассерт падает при удалении поля; e2e-проверка падает на старом UI |
| F2 | `web/index.html:15615`; `web/app.js:10253-10259` | unknown-excluded -> «Исключено: нет данных»; при present=true пять причин с числами | Закрыт: Status/Analytics оба показывают «нет данных»; счётчики не подменяются |
| F3 | `web/static/status-analytics.js:130-134`, `:218`; `web/index.html:9503/9530` | Writer и retrieval различают измеренный ноль и отсутствие данных | Закрыт: API `years=null, years_present=true` -> «нет фактов»; unknown -> «нет данных»; B8 причина `retrieval_empty` видна |
| F4 | `web/app.js:28946-28953`, `:19244-19254`, `:10275-10285`; `web/index.html:9447/15588`; `web/static/status-analytics.js:238-248`, `:313` | Вход в Статус сбрасывает turn=1; метка «последний ход» только для turn=1; старые числа скрыты до ответа; no_selection честен | Закрыт: «ход 2 из 2» на выбранном ходе, spinner без старых чисел в полёте, возврат в Статус снова «последний ход» и запрос turn=1; текст no_selection про выбранный ход |

Дополнительно проверено: `aria-busy` на контейнерах обеих поверхностей (`web/index.html:9406/15560`) - в полёте `true`, в покое `false`; `status_single_latest_label` (одна видимая метка «последний ход»); `analytics_turn2_label`; `status_resets_to_latest`; `status_latest_shows_current_run` (старые числа не выдаются за текущие); 44 px у навигации/обновления; 320/390/1280 без горизонтального overflow; `app.css` байт-идентичен; проценты/таблица/донат/KPI отсутствуют; `retrieval-coverage` не вызывается.

Backlog/nits (не блокируют release preparation):

| # | Severity | Место | Суть |
|---|---|---|---|
| N1 | low (evidence) | `plans/.../time09/red-corrective-time09.json:14-27` | RED записан как 65 проверок/11 провалов, финальный файл теста содержит 66 проверок и даёт 12 провалов на старом UI (`status_latest_shows_current_run` добавлен позже). Обновить RED-артефакт при следующем касании; на продукт не влияет. |
| N2 | nit | `plans/.../time09/red-base-time09.txt:39` | `git diff --check` фиксирует trailing whitespace в raw-транскрипте RED (evidence, не product). |
| N3 | nit (a11y) | `web/index.html:9406/15560` + `memoryYearCoverageLoading` | При обновлении ⟳ того же хода payload остаётся, `memoryYearCoverageLoading=false`, поэтому `aria-busy=false` и спиннера нет; при смене хода/входе - `true`. Не противоречит брифу, но busy-семантика обновления неполная. |
| N4 | backlog (принято осознанно) | B3/B4/B5 из review-r1 | B3 `latestRun` - helper брифа, UI использует `primaryRun`; B4 явный trace_id - поле store, UI не выставляет; B5 маркер >6 не добавлен (cap практически недостижим). Обоснование в `implementation.md` §7; не блокирует. |

IN_SCOPE дефектов в corrective не найдено. F1-F4 и B1/B6/B7/B8/B9 закрыты; backend-контракт, R17, RBAC, cap/sort, DDL и соседние карточки не регрессировали.

## 4. Evidence и assertions

- `implementation.md` §7, `limitations.md` §11, `tests-time09.json`, `mutations-time09.json`, `red-corrective-time09.*`, `time09-playwright.json` прочитаны. Заявленные 13/482/386/66, JS 124/4 = база 123/4, мутации M6-M9, RED node/F1, Browser Use blocked - совпадают с моими прогонами (кроме N1 по количеству RED-проверок).
- `review-r1.md` в ветке совпадает с коммитом `3507b8f3` (git diff пуст).
- Новые assertions дискриминируют: F1/F2/F3/F4 node-ассерты падают при целевых мутациях; e2e на старом UI дал 12 провалов; cap-тест (`tests/test_vmq_time09_turn_coverage.py:509-537`) проверяет ровно 6 первых по ts из 8; `analytics_runs_show_years` + `analytics_no_unknown_next_to_years` вместе не дают пройти при подмене; `status_zero_writer_no_facts` проверяет `нет фактов` и отсутствие `нет данных`; `status_excluded_unknown`/`analytics_excluded_unknown` проверяют unknown. Слабый только `status_aria_busy_on_block_*` (только non-null), но мой probe подтвердил true/false.
- Никакие существующие assert не ослаблены: `stages`-равенства из R1 не менялись, routes-пин не менялся, `f8_baseline` не переиздавался, тесты только расширены.
- Секретов/токенов в изменённых файлах и evidence нет; продовые данные не читались.

## 5. Ограничения этого ревью

- **Нет live-прогона/прода**: только temp SQLite, стабы реальных payload-схем и реальный браузер на локальном сервере. Реальный ход с `mca07_retrieval.trace_id` и сверка SQL-UI остаются post-deploy агентской проверкой; до неё статус не VERIFIED.
- **Browser Use - blocked**: `BU_CDP_URL=http://127.0.0.1:9222` недоступен (`WinError 10061`). Вместо него независимый визуальный осмотр выполнен через `browse` в реальном Brave (1280/390/320) плюс Playwright; Browser Use не заявляется как выполненный.
- **Продуктовый backend не перепроверялся заново**: с `eefd555c` он не менялся (0 файлов), доказательства R1 (trace_id, R17, cap, 403, изоляция чатов) сохраняют силу; cap-тест и 482/386 прогнаны на новом tip.
- **Temp-артефакты** (не в репозитории): `C:\Users\main\AppData\Local\Temp\opencode\time09-review-r2\` (probe-скрипты, `pw.json`, `pw-red.json`) и `C:\Users\main\AppData\Local\Temp\time09-r2\` (скриншоты Brave). Секретов нет. Worktree ревью удалён после проверки.

## 6. Команды

- `python -m pytest tests/test_vmq_time09_turn_coverage.py -q`
- `python -m pytest <16 affected files> -q`
- `python -m pytest <24 mandatory-386 files> -q`
- `python -m pytest tests/test_qrng_p1_isolation.py tests/test_qrng_p3_selector.py tests/test_voice_transcription.py tests/test_p0_voice_transcription_recovery.py tests/test_vmq_v_voice_writer.py -q`
- `node tests/js/vmq_time09_year_coverage_ui_test.js`
- `node tests/js/evol_glass_seam_test.js`
- `node <каждый tests/js/*.js>` (кандидат 124/4, база 123/4)
- `python tests/ui_vmq_status_analytics_e2e.py --out <temp>/pw.json --shots <temp>/shots`
- RED: `git checkout eefd555c2 -- web/app.js web/index.html web/static/status-analytics.js`, e2e, затем `git checkout HEAD -- ...`
- Мутации: удаление `yearsPresent` / `yearsText(years)`, node/e2e, откат `git checkout --`
