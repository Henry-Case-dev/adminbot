# Трек P — план пакетов и гейт паритета

**Эпик:** `EPIC-EXPERIENCE-LEARNING-ADMIN-PERFORMANCE-HELP`, трек **P** (ускорение админки).
**Источник:** `source-track-p-2026-11-02.md` (иммутабельный снапшот: `plans/current_task.md` §P L4198–L4278 + §0.3 L4073 + дословный текст уточнения владельца).
**Owner amendment:** `plans/owner_inputs/2026-11-02-performance-parity-clarification.md` — зарегистрирован как
`OI-2026-11-02-PERF-PARITY` (в задании оркестратора — alias `OI-2026-11-02-PERFORMANCE-PARITY`; использовать один
ID при регистрации в `plans/progress_scope.json`).
**Замороженный контракт Architect:** `docs/track-p-performance-parity.md` (инварианты INV-*, кандидаты R1–R7,
список исключений, контракт измерения, дизайн паритета, калибровка детектора).
**Карта покрытия:** `requirements-map.json` (59 required, 16 context/manual-навигация) · **граф:** `slice-graph.json`.

## 1. Главное правило и что считается отклонением

Оптимизация меняет **только** код, порядок загрузки, планирование рендера, запросы, кеширование и внутреннюю
архитектуру. Любое изменение/упрощение/скрытие/отключение/урезание/визуальное ухудшение функциональности, UI,
анимаций, стекла и рефракции, фона, композиции макета и поведения взаимодействия — **регрессия и блокер релиза,
даже если метрики улучшились**. Числа не перевешивают зафиксированное расхождение паритета.

**Явно отвергнуто как регрессия, а не оптимизация** (совпадает с §1/§4 контракта Architect):

- отключение или понижение liquid glass, WebGL/Aurora, рефракции, полигонального фона, анимаций;
- «лёгкий режим», `performance mode`, авто-tier C, «экономный» DPR/FPS «ради чисел»;
- скрытие тяжёлых секций, свёрнутые по умолчанию блоки, «показать по клику»;
- lazy-load, меняющий первый полезный экран (отложенный bootstrap/auth/bridge, скелетон вместо данных);
- любой «graceful degradation» на blur/статику/без эффекта;
- виртуализация/пагинация, меняющая видимый набор строк, клавиатурную навигацию, кликабельность, достижимость;
- уменьшение `UI_LENS_MAX_NODES`, числа glass-поверхностей, узлов полигона, целей FPS;
- удаление Chart.js/DOMPurify/Telegram bridge/канваса «потому что тяжёлые»;
- подстановка нулей вместо отсутствующих данных, «успех» при timeout, короткий timeout как маскировка;
- adaptive resolution/FPS по аппаратуре (§P3.4 п.18): Architect переклассифицировал его как изменение видимой
  картинки → вне трека P (строка `P-GFX-04`); при реальной аппаратной деградации это отдельное продуктовое
  решение владельца, а не выигрыш производительности.

## 2. Классификация архитектуры

`ARCH_CONTRACT_FROZEN (Architect) | docs/track-p-performance-parity.md` — кандидаты R1–R7, инварианты INV-GLASS/
POLY/MOTION/LAYOUT/DOM/DATA/DEFAULTS/ROUTE, контракт «один SHA — одно окружение — один пакет», дизайн паритета и
write-scope-таблица уже зафиксированы. Собственных новых общих контрактов трек P не вводит, поэтому второй проход
Architect не требуется. Единственный отложенный продуктовый выбор — политика при реальной аппаратной деградации
(не нужен для сдачи P).

## 3. Волны, лейны, барьеры

| Волна | Пакет | Зависит от | Write scope | Параллельность |
|---|---|---|---|---|
| W1 | `P0-BASELINE` — замеры, UX Surface Manifest, харнесс, калибровка детектора | — | `tools/p_track_harness.py`, `tools/ui_round1025_matrix.py`, `evidence/baseline/` | read-only основа; без него не начинать правки |
| W2 | `P1-CACHE-DELIVERY` (R1) | P0 | `web/app.py` | ∥ P2, P5 |
| W2 | `P2-FETCH-BOOTSTRAP` (R2) | P0 | `web/app.js` | ∥ P1, P5 |
| W2 | `P5-SERVER-API` (R5) | P0 | `web/api/`, `services/`, `migrations/` | ∥ P1, P2 |
| W3 | `P3-FIRST-SCREEN` (R3) | P0, **P2** | `web/index.html`, `web/app.js` | ∥ P4 |
| W3 | `P4-RENDER-SCHEDULER` (R6) | P0 | `web/static/{polygon-background,aurora-flow,glass-refraction,glass,glass-probe}.js` | ∥ P3 |
| W4 | `P6-PARITY-CONSOLIDATION` — join-барьер, вердикт паритета | P0…P5 | `evidence/parity/` | одна точка вердикта |
| — | `P7-BYTES-DEFERRED` (R4) | P0, P3, P4 | `web/index.html`, `web/static/` | **не открыт** (нужно решение по сборке) |
| — | `H-HELP-FINAL` | P6 (+ E и вся очередь) | `services/info_service.py`, `info_text.md`, `plans/docs/intelligence_user_guide.md` | гейт H не изменён |

Сериализация объяснима, а не «на всякий случай»: P2→P3 — один файл `web/app.js` (порядок загрузки и границы
монтирования правятся в одном окне); P5 не трогает `web/app.py` (это окно P1) и при необходимости подаёт запрос на
расширение scope; P4 не трогает `web/app.js` и при доказанной утечке в rAF-коде приложения подаёт такой же запрос.

**Барьер W4:** трек P не закрывается пакетно — вердикт один, по одному candidate SHA, с общим пакетом паритета.

## 4. Гейт паритета в каждом пакете

Каждый пакет P имеет собственную строку-гейт в карте: `P-GATE-00` … `P-GATE-05`, плюс пять строк уточнения
владельца `PAR-01`…`PAR-05` в `P6-PARITY-CONSOLIDATION`. Приёмка каждого пакета обязана назвать три вещи:

- **(a) метрика** — конкретное измеренное улучшение по осям §P2 (время до полезного «Статуса», отклик, число
  запросов и доля 304, transfer bytes, SQL/EXPLAIN, JSON, long tasks, parse/compile, frame drops);
- **(b) артефакт паритета** — доказательство, что ничего не ухудшено: дифф UX Surface Manifest (ни один значимый
  счётчик не уменьшился), геометрия 0 px, инвентарь контролов и анимаций, стекло/полигон, данные, функциональный
  прогон;
- **(c) состояния и viewport-ы** — 320×700, 390×844, 768×1024, 1280×800 плюс регрессионный свип
  `tools/ui_round1025_matrix.py` (360/430/1024/1440/1920/2560) и перечень состояний пакета (cold-первый кадр,
  полезный «Статус», каждая вкладка, смена чата/scope, `.more-sheet` closed/open, fullscreen normal/fullscreen,
  tier-ы стекла a/b/c/shell на стенде, reduced-motion, `document.hidden`, закрытая модалка).

**Пакет без артефакта паритета не принимается независимо от чисел.** Расхождение аннулирует пакет; выигрыш,
появившийся только там, где изменился Manifest, отправляет пакет в `HOLD`.

## 5. Метод доказательства паритета (существующие стенды, без новой платформы)

1. **Матрица состояний + probe-снапшот.** Расширение существующего `tools/ui_round1025_matrix.py` (его `VIEWPORTS`,
   `_snap()`, `_bg_motion()` покадровый дифф, `_Handler` со stub-`/api`, mock Telegram SDK) в один раннер
   `tools/p_track_harness.py`, который на baseline **B** и кандидате **C** снимает одинаковым кодом: box-модели
   именованных якорей (округление 1 px, допуск 0 px), `scrollWidth > innerWidth + 1`, инвентарь контролов
   (роль/label/селектор/`disabled`/aria) как множество, число узлов на вкладку, `element.getAnimations()` и
   `transition-*`/`animation-*`, значения токенов `--glass-*`, `--dur-*`, `--ease-out`, число строк/полей на
   фиксированном датасете.
2. **Стекло и рефракция.** `tools/ui_win_glass_refraction_e2e.py`: A/B `?glassrefract=off|on`, подсчёт `.lg-refract`,
   `__GlassProbe` (`tierA`/`reason`/`backdropRefRender`/`svgRender`/`engine`), `__FullscreenPolicy.diagnostics()` —
   доказывает, что рефракция присутствует и эквивалентна, а не «оптимизирована удалением».
3. **Фон и Aurora.** `tools/ui_round1026_polygon.py` на детерминированном `?bgseed=`: все 11 полей `getDiagnostics()`,
   диапазоны узлов 90–140 (desktop) / 45–75 (mobile), DPR-clamp 2/1.5, наличие offscreen-bloom и морфинга,
   выборочные вершины; в проде seed случайный → сравнение структурное, не повершинное.
4. **Пиксельное сравнение + мобильная геометрия.** Скриншоты через существующие стенды в
   `evidence/parity/<state>/<viewport>.png`; для детерминированных состояний (движение приостановлено, фиксированный
   seed, `prefers-reduced-motion` для статики) — **0 различающихся пикселей**; для анимируемых областей допустим
   только равномерный сдвиг фазы, антиалиасинг ≤0,1 % пикселей с |Δ| ≤ 2/255 и **никогда** в текстовых зонах.
   Клавиатура/landscape/safe-area/fullscreen — `tools/ui_asap8_w2_fullscreen_e2e.py`; интерактивный просмотр
   (Browser Use / `@playwright/mcp`) — стенд `tools/_ui_wave2_visual_server.py`.
5. **Функциональный паритет.** Существующие контрактные наборы: `tests/js/*` (90 файлов, включая
   `round1026_polygon_background_test.js`, `round1025_hotfix10_glass_geometry_bg_test.js`,
   `round1025_shell_breakpoints_test.js`, `glass_refraction_test.js`), pytest `tests/test_webapp_*.py` (101 файл,
   RBAC/API/UI), плюс целевой прогон: каждая вкладка, deep link, BackButton, Escape/outside click, смена чата/scope,
   сохранение и конфликт ревизий, подтверждение несохранённых изменений, клавиатурная навигация, негативные RBAC.
   Результаты должны совпасть с baseline.
6. **Калибровка детектора (обязательна один раз, в одноразовом прогоне).** На копии стенда искусственно отключается
   один эффект: харнесс **обязан** показать рост метрик и падение счётчиков Manifest. Не показал — детектор
   нечувствителен, его результат не принимается за доказательство.

## 6. Манифест фич (для восстановления контекста)

| Группа требований | Runtime-вход | Основной тест/стенд |
|---|---|---|
| `P-DELIV-*`, `P-VER-03/04` | `web/app.py::CacheControlStaticFiles`, `_render_index`, `_render_app_css`, `/static`, `/web` | HTTP-заголовки + повторный вход; `tests/test_webapp_api.py` |
| `P-BOOT-*`, `P-VER-05/06/11/13` | fetch/слой запросов в `web/app.js`, bootstrap | `tools/ui_round1025_matrix.py` (stub `/api`), pytest web |
| `P-FE-*`, `P-DELIV-04`, `P-VER-02/07/09/15` | `web/index.html` (20 script-тегов, vendor), mount-области `web/app.js` | `tests/js/*`, полный функциональный прогон |
| `P-GFX-*`, `P-VER-08/12` | `web/static/polygon-background.js`, `aurora-flow.js`, `glass-refraction.js`, `glass.js`, `glass-probe.js` | `ui_round1026_polygon.py`, `ui_win_glass_refraction_e2e.py`, `tests/js/round1026_*`, `glass_*_test.js` |
| `P-API-*`, `P-VER-10/14` | `web/api/routes.py`, `/config`, `/status`, `/oversight`, `/analytics`, `services/*` | pytest web/RBAC + EXPLAIN-артефакты |
| `PAR-*`, `P-GATE-*`, `P-DOD-*` | консолидированный пакет паритета | `evidence/parity/` |

## 7. Гейт плана

```
python <OPENCODE_CONFIG>/tools/requirements_gate.py check \
  --map plans/features/epic-experience-learning-performance-help/requirements-map.json \
  --stage plan --repo .
→ stage=plan inventory=43 manual=32 scoped=0 errors=0   (EXIT 0)
```

Проверено: все 43 извлечённые строки снапшота классифицированы (27 required + 16 context с обоснованием), 32
дополнительных требования из прозы/таблиц/уточнения владельца добавлены вручную (16 строк таблицы P-01…P-16,
DoD, §0.3, 5 клауз уточнения, 6 пакетных гейтов, прозаические обязательства P2), граф зависимостей без циклов,
конфликтов write-scope у одновременных пакетов нет (P2→P3 — через зависимость, P6/P7/H перекрываются только с
предками). `strict_evidence: true` — на review/release потребуются реальные артефакты в репозитории и привязка к
candidate SHA.

## 8. Что осталось открытым (для оркестратора)

1. **Регистрация входов и задачи** в `plans/progress_scope.json` (единственный писатель — оркестратор): вход
   `OI-2026-11-02-PERF-PARITY` (файл уже в репозитории, sha в снапшоте) и новая задача эпика. Пока не reconciled —
   статус `COVERAGE_UPDATING`, общий процент по эпику публиковать нельзя.
2. **Карта трека E отсутствует.** Эпик не может считаться покрытым: E требует своего источника+карты (`E1…` пункты
   §E). Этот план покрывает только P; H вынесен узлом-зависимостью.
3. **Дрейф карты `evol`.** `plans/current_task.md` дополнен новым блоком → sha источника изменился по сравнению с
   `plans/features/evol/requirements-map.json` (`54454df5…`), поэтому plan-гейт по `evol` сейчас падает на
   «authoritative source changed». Нужна отдельная аккуратная перепривязка источника к снапшоту, а не переразметка
   классификаций. Это не блокер для P и не повод прекращать работу P.
4. **P7 (R4, байты) намеренно не открыт** — требует решения по шагу сборки; не может подменять измеренное ускорение.
5. **Трек H:** гейт не изменён. H нельзя считать готовым раньше, чем весь трек P получит одновременно доказанные
   метрики **и** паритет, а также E и вся очередь задач выше H.

## 9. Делегированные amendments 2026-11-22 (E-TRUNC / E-LAG)

Owner input: `plans/owner_inputs/2026-11-22-p0-embed-503-failover.md` (sha256
`d23bf6f96c69e8ddd1537a07f8f203fbf434b0022f693e5368a64c8731828f09`), раздел **B** — «только amendment
существующего трека E, без нового эпика». Реализация и приёмка живут в
`plans/features/smart-execution-reliability-01/requirements-map-exp-amendment.json`
(`EXP-E-TRUNC-01`, `EXP-E-LAG-01`, `EXP-E-DOD-B-01`, `EXP-E-AMEND-STAMP-01`; статус `PENDING`,
`amended=true`, дата `2026-11-22`). В этой карте отмечена только связь со слайсами
`EP-E-EXTRACT` (`E-TRUNC`; `E-LAG` также `EP-E-ACCEPT`) в ключе
`delegated_amendments_2026_11_22`; новых строк и дублей не создано.

- `E-TRUNC` — `truncated_reasoning, finish_reason=length`: универсальный
  `SEMANTIC_BATCH_MAX_TOKENS=1500` и один вызов на батч; нужен контролируемый retry с подходящим
  output budget или деление батча, валидный контент вместо reasoning, сохранение typed parse/SourceRef/
  идемпотентности.
- `E-LAG` — `lag_rows=2 045 946` (измеренный `COUNT` после курсора), `pending_rows=8000`,
  `cursor_rowid=43064`: измеряемый throughput/доля `length/failed`/возраст самой старой записи и
  обработка новых событий при отстающем хвосте; история не удаляется, курсор не двигается фиктивно,
  lag не подменяется нулём. Если нужны более широкие изменения Experience, реализация остаётся в
  исходном E-треке и не задерживает P0 embeddings.
