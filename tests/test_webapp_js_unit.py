"""Редизайн 10.5 (Reviewer D1/D2) — РЕАЛЬНЫЕ JS-тесты (node), не grep.

Запускает tests/js/routing_test.js в stubbed-окружении: проверяет hub-aware
RBAC-гейт (D1) и отбрасывание устаревших in-flight ответов scope (D2).
Пропускается, если node недоступен.
"""
import os
import shutil
import subprocess

import pytest


def _node() -> str:
    node = shutil.which("node")
    if not node:
        pytest.skip("node недоступен — JS-unit пропущен")
    return node


def _run_js(script: str, ok_marker: str = "JS-UNIT-OK"):
    node = _node()
    assert os.path.exists(script)
    res = subprocess.run(
        [node, script],
        capture_output=True, text=True, timeout=60,
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert res.returncode == 0, (
        "JS-UNIT провалился (%s):\nSTDOUT:\n%s\nSTDERR:\n%s"
        % (script, res.stdout, res.stderr))
    assert ok_marker in res.stdout


def test_js_unit_routing_and_scope_guard():
    _run_js(os.path.join("tests", "js", "routing_test.js"))


def test_js_unit_ui_false_403_toast():
    """UI-FALSE-403-TOAST-01: background admin 403 is silent; action 403 is not."""
    _run_js(os.path.join("tests", "js", "ui_false_403_toast_test.js"),
            ok_marker="UI-FALSE-403-TOAST-OK")


def test_js_unit_asap31_oversight_render():
    """ASAP-3.1 rework (H-ASAP31-2): регрессия «пустого экрана Аналитики» —
    шаблон oversight-ветки не вызывает computed как функции; хелперы метрик
    (execMetricsRows/execTokenPair/…) в methods; ключевые секции на месте."""
    _run_js(os.path.join("tests", "js", "asap31_oversight_render_test.js"),
            ok_marker="ASAP31-OVERSIGHT-RENDER-OK")


def test_js_unit_round1021_ui_audit():
    """F6 round 10.21 (T-1990…T-2000): регресс-зонды UI-аудита —
    glass/grid/mask/gradient/sticky + инвариант меню + регресс
    `_syntheticGroup` (метод, а не computed)."""
    _run_js(os.path.join("tests", "js", "round1021_ui_audit_test.js"))


def test_js_unit_round1022_aliases():
    """F2 round 10.22 (T-2032): KV-редактор `summary_aliases` рендерит пары из
    объекта И из строки-JSON (двойное кодирование) — регресс-гейт."""
    _run_js(os.path.join("tests", "js", "round1022_aliases_test.js"),
            ok_marker="ALIASES-UNIT-OK")


def test_js_unit_round1022_dossier_rebuild():
    """F8 round 10.22 (ADR-1022-8): фронт пересборки досье — статусы/job-view,
    POST period, 409-подхват, отмена+rollback-статус, polling, localStorage."""
    _run_js(os.path.join("tests", "js", "round1022_dossier_rebuild_test.js"),
            ok_marker="DOSSIER-REBUILD-UNIT-OK")


def test_js_unit_round1023_verbilizer_tabs():
    """F8 round 10.23 (ADR-1023-8): stage-секции «Промпты», Tabs режимов,
    блок анти-клише (force/PUT/fail-open)."""
    _run_js(os.path.join("tests", "js", "round1023_verbilizer_tabs_test.js"),
            ok_marker="VERBILIZER-UNIT-OK")


def test_js_unit_round1024_nodeflow():
    """F3 round 10.24 (ADR-1024-7): визуальное дерево вызова (Node Flow) —
    проекция steps[] (двухслойный/tool/single/image/пусто), нейминг,
    kill-switch uiFlag (OFF → бейджи), CSP/no-CDN."""
    _run_js(os.path.join("tests", "js", "round1024_nodeflow_test.js"),
            ok_marker="NODEFLOW-UNIT-OK")


def test_js_unit_round1024_image_module():
    """F5 round 10.24 (ADR-1024-9): карточка «Генерация изображений» в
    «Модулях» — toggleKey/tab/icon, вкладка mod_images с группой
    flags_module_images (один дом), menu-freeze +1, гейт uiFlag."""
    _run_js(os.path.join("tests", "js", "round1024_image_module_test.js"),
            ok_marker="IMAGE-MODULE-OK")


def test_js_unit_round1024_prompts_ui():
    """F6 round 10.24 (ADR-1024-10): плоский grid «Промптов» (без аккордеонов),
    fallback-режим → casual, табы режимов внутри карточек модулей."""
    _run_js(os.path.join("tests", "js", "round1024_prompts_ui_test.js"),
            ok_marker="PROMPTS-UI-UNIT-OK")


def test_js_unit_round1024_image_key():
    """F11 round 10.24 (ADR-1024-12): image-секрет → PUT /api/config/keys/own
    (global), не в общий POST; маска → 0 запросов; GET-режим disable+clear."""
    _run_js(os.path.join("tests", "js", "round1024_image_key_test.js"),
            ok_marker="IMAGE-KEY-OK")


def test_js_unit_round1024_aliases_render():
    """F10 round 10.24 (ADR-1024-11): РЕАЛЬНЫЙ render-тест kv-editor — значение
    из API отрисовывается при монтировании, deep-watch на замену/мутацию
    `item` (регресс shallow-бага), массив пар, Empty State, индикатор
    источника и kill-switch (OFF → прежний path-watcher)."""
    _run_js(os.path.join("tests", "js", "round1024_aliases_render_test.js"),
            ok_marker="ALIASES-RENDER-OK")


def test_js_unit_round1024_dossier_feed():
    """F4 round 10.24 (ADR-1024-8): вертикальная кликабельная «Живая лента
    досье» — dossierFeedLoop/скорость, клик-путь GLOBAL→чат→досье (UPD3 №9),
    a11y (клоны aria-hidden/без таб-стопа), kill-switch uiFlag."""
    _run_js(os.path.join("tests", "js", "round1024_dossier_feed_test.js"),
            ok_marker="DOSSIER-FEED-OK")


def test_js_unit_round1025_hotfix4_shell():
    """hotfix4 round 10.25 (ADR-1025-8 D2, T-2518): позиция mobile-панели —
    `--tg-viewport-bottom-offset` + CSS-фолбэк, `viewport-fit=cover`,
    touch/safe-area сохранены, матрица проверяет вертикаль."""
    _run_js(os.path.join("tests", "js",
                         "round1025_hotfix4_shell_test.js"),
            ok_marker="JS-UNIT-OK round1025_hotfix4_shell_test")


def test_js_unit_round1024_providers_fullscreen():
    """F24 round 10.24 (ADR-1024-24): fullscreen-sync с TMA + реактивный
    аккордеон — initExpandState/переживание ремаунта, C2 (синхронизация из
    $event, идемпотентность), подписки/отписки fullscreen, безопасность вне TG."""
    _run_js(os.path.join("tests", "js",
                         "round1024_providers_fullscreen_test.js"),
            ok_marker="PROVIDERS-FS-OK")


def test_js_unit_round1025_scope_selector():
    """F3 round 10.25 (§5/§42/§43/§70): селектор области — три режима
    (Глобально/Чат/ЛС), отсутствие смешивания значений/черновиков, отброс
    stale-ответов старого scope, источник значения (global vs override),
    «Вернуть глобальное значение» = DELETE override, предупреждение при
    несохранённых правках."""
    _run_js(os.path.join("tests", "js",
                         "round1025_scope_selector_test.js"),
            ok_marker="SCOPE-SELECTOR-OK")


def test_js_unit_round1025_hotfix6_lens_heartbeat_shell():
    """hotfix6 round 10.25 (ADR-1025-12, T-2583…T-2613) — re-pin v6.3 U08
    (REQ-U08-*): edge-рефракция подложки — backdrop url(#lg-lens) только на
    probe-гейте [data-glass-tier="a"] (render-probe glass-probe.js),
    мёртвый --glass-displace удалён; перф-кап UI_LENS_MAX_NODES; offset
    max(A,B,C); Canvas-2D §15 (гистерезис/UNKNOWN/телеметрия отдельно),
    двухстрочная шапка + резерв --header-h; fullscreen-методы зеркала
    делегируют fullscreen-policy.js (U07)."""
    _run_js(os.path.join("tests", "js",
                         "round1025_hotfix6_lens_heartbeat_shell_test.js"),
            ok_marker="HOTFIX6-LENS-HEARTBEAT-SHELL-OK")


def test_js_unit_round1025_hotfix7_shell_glass_heartbeat():
    """hotfix7 round 10.25 (ADR-1025-13, T-2658…T-2694): единый `--shell-h` +
    два режима normal/fullscreen (legacy-откат UI_SHELL_LAYOUT_V2), premium
    ECG sweep-wipe (нет pulseX, off-путь canvas-legacy UI_HEARTBEAT_PREMIUM),
    серо-графитовый `--shell-*`-слой + specular/texture (UI_SHELL_GLASS_V2),
    env-only флаги в settings/routes, матрица 5 режимов."""
    _run_js(os.path.join("tests", "js",
                         "round1025_hotfix7_shell_glass_heartbeat_test.js"),
            ok_marker="HOTFIX7-SHELL-GLASS-HEARTBEAT-OK")


def test_js_unit_round1025_hotfix8_shell_aurora():
    """hotfix8 round 10.25 (ADR-1025-16, T-2748…T-2782): shell v3 §4
    (`data-glass="shell"`, снятие цветной линзы A, sidebar 208–224px),
    aurora/mesh (5 blob + legacy `bg-wash-legacy`), env-only флаги."""
    _run_js(os.path.join("tests", "js",
                         "round1025_hotfix8_shell_aurora_test.js"),
            ok_marker="HOTFIX8-SHELL-AURORA-OK")


def test_js_unit_round1025_hotfix9_shell_flex_glass_aurora():
    """hotfix9 round 10.25 (ADR-1025-17, T-2793…T-2836): единый источник
    `--app-usable-height` (+ алиас `--shell-h`), flex-колонка shell-mobile/
    fullscreen, nav в потоке (не fixed), модалка modal-actions, полное удаление
    `--shell-texture`, графитовые токены §8, vendored Liquid Glass/OGL
    (same-origin, CSP-safe), Dark Aurora Flow, env-only флаги, APP_VERSION."""
    _run_js(os.path.join("tests", "js",
                         "round1025_hotfix9_shell_flex_glass_aurora_test.js"),
            ok_marker="HOTFIX9-SHELL-FLEX-GLASS-AURORA-OK")


def test_js_unit_round1025_hotfix10_glass_geometry_bg():
    """hotfix10 round 10.25 (ADR-1025-18, T-2843…T-2864): откат стекла с
    функциональных целей + GlassSurface, единая рабочая поверхность Main, единая
    высота без двойного safe-area, resize OGL-фона (fullscreen/viewport),
    APP_VERSION (bumped hotfix10→F6 2.58.14)."""
    _run_js(os.path.join("tests", "js",
                         "round1025_hotfix10_glass_geometry_bg_test.js"),
            ok_marker="HOTFIX10-GLASS-GEOMETRY-BG-OK")


def test_js_unit_round1025_f4_module_store():
    """F4 round 10.25 (ADR-1025-14 D1/D2): ModuleConfigurationStore —
    ключ scope_type/scope_id/module_id, одна мутация на действие,
    in-flight guard, структурный откат §41, stale §42, счётчики §45,
    поиск/синонимы §44, избранное в localStorage §34–§36, §72/§73."""
    _run_js(os.path.join("tests", "js",
                         "round1025_f4_module_store_test.js"),
            ok_marker="MODULE-STORE-OK")


def test_js_unit_round1025_f4_catalog_ui():
    """F4 round 10.25 (§32–§35/D6/D7): структура страницы «Модули», сетка
    каталога ≤3/2/1 и панели ≤4/2/2–1, тач-цель ≥44×44, «карточка ≠ тумблер»,
    «Настроить» → openModuleWorkspace → openModuleWindow, нет карусели."""
    _run_js(os.path.join("tests", "js",
                         "round1025_f4_catalog_ui_test.js"),
            ok_marker="MODULE-CATALOG-OK")


def test_js_unit_round1025_f5_workspace_route():
    """F5 round 10.25 (ADR-1025-15 D1/D2/D6, §46): workspace-маршрут
    `#/modules/<slug>[/<wt>[/<stage>/<key>]]`, routeToTab = m.tab
    (RBAC/kill-switch), неизвестный slug → витрина, шов openModuleWorkspace →
    страница + fallback openModuleWindow, тумблер из store F4, инвариант
    покрытия групп."""
    _run_js(os.path.join("tests", "js",
                         "round1025_f5_workspace_route_test.js"),
            ok_marker="MODULE-WORKSPACE-OK")


def test_js_unit_round1025_f5_models():
    """F5 round 10.25 (ADR-1025-15 D4/§49) + P0 SMART transport: группы
    «Моделей и подключений» (каждый блок ровно раз; «Время ответа и защита»
    первой, llm_guard не advanced), workspace-модели модуля, «Проверить» →
    /api/llm/test,/api/images/test, §49 «сохранённая модель не подменяется»
    (0 POST при открытии), R17."""
    _run_js(os.path.join("tests", "js",
                         "round1025_f5_models_test.js"),
            ok_marker="MODELS-GROUPS-OK")


def test_js_unit_round1025_f5_prompts_single_source():
    """F5 round 10.25 (ADR-1025-15 D3/§48/§85): «один промпт — один источник»
    (два маршрута → один configItem `prompts.*`), фокус промпта, редактор не в
    аккордеоне, один write-path, две двери-маршрута, канон не в web."""
    _run_js(os.path.join("tests", "js",
                         "round1025_f5_prompts_single_source_test.js"),
            ok_marker="PROMPTS-SINGLE-SOURCE-OK")


def test_js_unit_round1025_f6_execution_graph():
    """F6 round 10.25 (ADR-1025-19 D1/D2/D8, §24/§25/§28): adapter
    ExecutionGraph — одно-/двухслойный вызов, tool без parent_id, unknown
    шаг, неизвестная цена, агрегат, фильтры, расширяемость enum."""
    _run_js(os.path.join("tests", "js",
                         "round1025_f6_execution_graph_test.js"),
            ok_marker="F6-EXECGRAPH-OK")


def test_js_unit_round1025_f6_analytics_memory():
    """F6 round 10.25 (ADR-1025-19 D2–D8, §21–§29/§52–§59/§75/§76/§116):
    4 режима карты, фильтры L1/L2/модель/модуль, честные состояния §28,
    превью Статуса §21, mobile §29, мониторинг §76, одна система §116."""
    _run_js(os.path.join("tests", "js",
                         "round1025_f6_analytics_memory_test.js"),
            ok_marker="F6-ANALYTICS-MEMORY-OK")


def test_js_unit_round1025_f7_permsoc_local():
    """F7 round 10.25 (ADR-1025-20 D1–D7, §60–§67): PERMsoc — локальное
    пространство чата. Без чата блоков нет; 6 блоков + partition «ключ ровно
    в одном блоке»; guard «PERMsoc-ключ не пишется в global»; OFF блока
    сохраняет дочерние; блок-гейты reactions/schedule + kill-switch;
    единицы kostik_reply_probability (round-trip 0–1 ↔ 0–100 %)."""
    _run_js(os.path.join("tests", "js",
                         "round1025_f7_permsoc_local_test.js"),
            ok_marker="F7-PERMSOC-LOCAL-UNIT-OK")


def test_js_unit_round1025_f9_secret_field():
    """F9 round 10.25 (ADR-1025-22 D1–D4, §50/§78): маска — display-индикатор,
    не значение input; guard R31 (маска не в API); «Заменить»/«Удалить»
    (empty-write / keys-own); пустое поле не удаляет; единый компонент
    secret-field."""
    _run_js(os.path.join("tests", "js",
                         "round1025_f9_secret_field_test.js"),
            ok_marker="F9-SECRET-OK")


def test_js_unit_round1025_f9_savebar_visual():
    """F9 round 10.25 (ADR-1025-22 D5/D6, §69/§78): клавиатура
    (visualViewport → --kb-offset + scrollIntoView), safe-area ровно один раз,
    последнее поле, SaveBar в footer.modal-actions, одно уведомление/«Подробнее»,
    состояния saveState — движок F0 не переписан."""
    _run_js(os.path.join("tests", "js",
                         "round1025_f9_savebar_visual_test.js"),
            ok_marker="F9-SAVEBAR-OK")


def test_js_unit_round1026_polygon_background():
    """EXTRA round 10.26 (ADR-1026-3 D1/D3/D4/D5/D7/D8): фоновый рендерер
    `polygon-background.js` — контракт `__PolygonBackground` + адаптер
    `__AuroraFlow`/`__AuroraFlowLegacy`, жизненный цикл start/stop/pause/resume/
    resize, `getDiagnostics` (11 полей), детерминизм (фикс. SEED, без
    Math.random), бюджеты узлов/топология/DPR/амплитуда, offscreen-bloom,
    палитра §5, один рендерер + no-CDN/порядок script."""
    _run_js(os.path.join("tests", "js",
                         "round1026_polygon_background_test.js"),
            ok_marker="POLYGON-LUMINESCENCE-OK")


def test_js_unit_round1026_s9_testing_ui():
    """S9 round 10.26 (ADR-1026-8 D1/D3/D8, §113): UI вкладки «Тестирование»
    модуля «Сводки чатов» — форма (чат/окно/«Проверить пайплайн»), dry-run
    пометки, секции артефактов/метрик, обложка по подтверждению, probe
    доступности (флаг OFF → секция скрыта), tab-id `testing` уже объявлен
    (Δ каталога=0)."""
    _run_js(os.path.join("tests", "js", "round1026_s9_testing_test.js"),
            ok_marker="SUMMARY-TESTING-UI-OK")


def test_js_unit_round1026_s8_execution_graph():
    """S8 round 10.26 (ADR-1026-10 D2/D3/D4/D6/D8, §24/§29/§111/§112):
    маппинг реальных этапов Эпика 2 (filter/l1/l2/formatting), `fromExecution`
    (вертикальная последовательность одного run_id), publish GATED, честная
    стоимость (нет $0), `L-F6S-1` (fromSummary price_known), §112-блок и
    интеграция app.js без второй визуализации."""
    _run_js(os.path.join("tests", "js",
                         "round1026_s8_execution_graph_test.js"),
            ok_marker="S8-EXECGRAPH-OK")


def test_js_unit_round1026_s7_log_summary_filter():
    """S7 round 10.26 (ADR-1026-9 D4, §110): клиентский чип «Саммари» в
    существующем log viewer — маркеры SUMMARY_/FILTER_/RESTORE_/L1_/L2_/
    FORMAT_/COVER_/TEST_/run_id=, shownLogs (OFF → passthrough), понятные
    формулировки ошибок, ON → INFO / OFF → прежний уровень; раскрытие и
    копирование сохранены; без нового endpoint/routes.py."""
    _run_js(os.path.join("tests", "js",
                         "round1026_s7_log_summary_filter_test.js"),
            ok_marker="S7-LOG-SUMMARY-OK")


def test_js_unit_round1026_s6_publish():
    """S6 round 10.26 (ADR-1026-11 D6, §108/§110/§112): публикационная
    наблюдаемость — маркеры PUBLISH_* в §110-фильтре, подписи ошибок
    публикации, реальные `execPublicationLabel`-статусы, `fromExecution`
    publicationStatus (нет данных → null, не 'gated'); viewer не переписан."""
    _run_js(os.path.join("tests", "js", "round1026_s6_publish_test.js"),
            ok_marker="S6-PUBLISH-OK")


def test_js_unit_round1029_extra_cover_styles():
    """EXTRA round1029 (extra-cover-style-pipeline, ADR-1028-4 D12; spec
    §5/§56/§57/§75): вкладка «Стили обложки» mod_summary, структурные данные
    coverStyles, методы редактора (CRUD/references/test-style/budget), RU-подписи
    и capability-строки §37."""
    _run_js(os.path.join("tests", "js",
                         "round1029_extra_cover_styles_test.js"),
            ok_marker="EXTRA-COVER-STYLES-UI-OK")


def test_js_unit_round1030_pipeline_inspector():
    """ASAP-4 волна E (T-4441–T-4446, spec §5 E.2/E.3, §61/§62/§76): Run
    Inspector «Пайплайн саммари» + Embedding Inspector — режимы одного
    виджета (§61.4), health-бейдж текстом без score (§61.13), раздельные
    ветки ТЕКСТ/ОБЛОЖКА (§61.8), tap-поянения, live polling 15с latest-only
    (§61.15), fail-open, coverage-строка (§61.6), endpoint'ы
    /api/analytics/pipeline/inspector + /api/memory/embeddings, разметка
    (значки ✓/⚠/✕/○ с текстом, developer collapsible, список runs) и
    R17 (алиасы, без ключей в разметке)."""
    _run_js(os.path.join("tests", "js",
                         "round1030_pipeline_inspector_test.js"),
            ok_marker="PIPELINE-INSPECTOR-OK")


def test_js_unit_asap42_step2c2_layout():
    """ASAP 4.2 Step 2c-2 (T-4819/T-4823/T-4825/T-4826): Test Style без file
    picker, `.more-sheet` closed=unmount, Quick Access absent, compact
    before/after + Material arrow, editor preview ограничен."""
    _run_js(os.path.join("tests", "js", "asap42_step2c2_layout_test.js"),
            ok_marker="ASAP42-STEP2C2-LAYOUT-OK")


def test_js_unit_asap8_u084d_mini_lens_binding():
    """U08.4d/U08.5.1 (asap8-v6.3 FE-GLASS-MINILENS, 6c1dea40; REV-MINILENS
    Approved) — REGRESSION REV-W2-N1: fullscreen-кнопка шапки несёт
    .lg-mini-lens (ровно 1 в index.html), @click=toggleFullscreen →
    FullscreenPolicy.request/exit (не локальный DOM-toggle), Tier-A
    glass-селекторы видят кнопку (_lgGlassSelector + SURFACE_SELECTOR),
    rim/44px-цель/hover без background-подмены. Включён в JS-unit набор
    по явному разрешению брифа PKG-105 (правки самого теста запрещены)."""
    _run_js(os.path.join("tests", "js",
                         "asap8_u084d_mini_lens_binding_test.js"),
            ok_marker="MINI-LENS-BINDING-OK")

def test_js_unit_meme_ui_fields():
    """P4 `MEME-UI-FIELDS` (карточка «Инициатива → Мемы»): два РЕАЛЬНЫХ поля
    промптов + сохранение/снятие переопределения, три числа бюджета из
    канонических имён (unknown ≠ 0), 422 у поля, ярлык стадии `joke` и коды
    причин, видимая аналитика по стадиям (MEME-ACC-12), диагностика речевой
    сборки без текстов и два НЕЗАВИСИМЫХ блока диагностики механизмов
    (null ≠ 0, «никогда», конфликт только из `publication`, degraded)."""
    _run_js(os.path.join("tests", "js", "meme_ui_fields_test.js"),
            ok_marker="MEME-UI-FIELDS-OK")


def test_js_unit_evol_w4_diagnostics():
    """EVOL-014/019/020/021 (Wave 4 UI) — сквозной JS-гейт карточки мемов и
    диагностики: сохранение отправляет ТОЛЬКО изменённые поля (наследование
    глобальных значений), пустой черновик не шлёт запрос, снятие значения
    уходит явной пустой строкой, а после успешного сохранения карточка
    перечитывает диагностику (`loadMemeDiagnostics`).

    Почему включён в набор: P4 добавил в путь сохранения
    `loadMemeDiagnostics`/`memeFieldErrorsFrom`, а сам файл нигде не
    запускался автоматикой — регрессия прошла мимо гейта и была поймана
    только ручным прогоном. Теперь она ловится здесь."""
    _run_js(os.path.join("tests", "js", "evol_w4_diagnostics_ui_test.js"),
            ok_marker="EVOL-W4-UI-OK")


def test_js_unit_asap_ui02_delta():
    """ASAP-UI-02 §4.2/§10/§11 (L01958/L01971/L01950/L01940): ОДИН Back-стек
    (ровно один слой за Back, маршрут не меняется, BackButton доступен при
    открытом слое на корневом маршруте), motion-токены лент из CSS
    (ms/s/px; ноль и мусор дают фолбэк) и палитра, которая открывает
    конкретный объект через ?focus=, а не верх раздела."""
    _run_js(os.path.join("tests", "js", "asap_ui02_delta_test.js"),
            ok_marker="ASAP-UI02-DELTA-OK")


def test_js_unit_shop_checkout_escape():
    """SHOP-CHECKOUT-ESCAPE-FIX-01 (exact-70): checkout магазина входит в
    единый back-stack, Esc закрывает его тем же shopCancelIntake(), что
    X/backdrop/«Отмена», а compact /web/shop регистрирует глобальный Esc до
    раннего return в mounted()."""
    _run_js(os.path.join("tests", "js", "shop_checkout_escape_test.js"),
            ok_marker="SHOP-CHECKOUT-ESCAPE-OK")


def test_js_unit_prompt_version_card():
    """PVR-S4 (EPIC-PROMPT-VERSIONING-UX-01): единый компонент версий промпта.

    Человеческое состояние карточки (§2.1), гейты «Применить» с честными
    причинами (§2.2 п.8), назначение базовой без смены действующего текста
    (§4), догрузка истории по курсору без потолка 50 (§3.5) и подсказка
    {joke} в трёх режимах (§6.4 arch).
    """
    _run_js(os.path.join("tests", "js", "prompt_version_card_test.js"),
            ok_marker="PVR-S4-CARD-OK")


def test_js_unit_ur_f_inspector_step3():
    """UR-F шаг 3 (контракт §5): карточки инспектора хода и расшифровка кодов.

    Проверяется на РЕАЛЬНОМ web/app.js: подписи block-kind (включая
    MAP/Branch/Anchor/TTL), ops, решение/итог поиска, статусы и причины
    правил стиля, fallback «код: <значение>» для неизвестного кода, честная
    пустота «нет данных (трасса старше версии)» вместо нуля, однострочники
    бюджета/счётчиков, даты в поясе чата, id без обрезки, сворачивание
    длинных списков (5/3/4) и объяснение `truncated` словами.
    """
    _run_js(os.path.join("tests", "js", "ur_f_inspector_step3_test.js"),
            ok_marker="UR-F-STEP3-OK")


def test_js_unit_unified_ui21():
    """UI-21: семантика настроек и used-vs-setting в инспекторе.

    На РЕАЛЬНОМ web/app.js: fill ratio скрыт, legacy/read-only поля не
    редактируются, debug-ключи уходят в «Расширенные», used-vs-setting,
    фактическая глубина/резерв/покрытие и причина сокращения берутся из
    существующих turnDiag/config; отсутствие данных — словом, не нулём.
    """
    _run_js(os.path.join("tests", "js", "unified_ui21_test.js"),
            ok_marker="UNIFIED-UI21-OK")


def test_js_unit_p0im_ov_honesty():
    """P0IM-OV-HONEST (2.58.193): две честности обзора инициативы.

    (1) Строка «последнее действие»: при живых строках журнала называется
    реальный факт, при молчании источника — «нет данных»; ложного «Последних
    действий в журнале нет» в шаблоне больше нет.
    (2) Закрепление поле→подпись: «Последняя попытка» ← `last_attempt.at`,
    «Последняя проверка» ← `last_check_ts`, `next_eligible_at` — только
    «Дальше» (сдвиг любого поля в чужую подпись валит тест).
    """
    _run_js(os.path.join("tests", "js", "p0im_ov_honesty_test.js"),
            ok_marker="P0IM-OV-HONESTY-OK")


def test_js_unit_self_diag_hard_rules_text():
    """SELF-DIAG-01 final-fixes (F3 visual follow-up, SD1-D6-12):
    «Жёсткие правила» матрицы приходят как [{rule, message}]; шаблон обязан
    показывать человекочитаемый текст (message, иначе rule), а не
    `join('; ')` по объектам (`[object Object]`). Тест поведенческий: дергает
    реальный `methods.diagHardRulesText` из web/app.js и проверяет, что строка
    «Жёсткие правила» в index.html использует helper, а сырого join нет."""
    _run_js(os.path.join("tests", "js", "self_diag_hard_rules_text_test.js"),
            ok_marker="SELF-DIAG-HARD-RULES-TEXT-OK")


def test_js_unit_p0_disk_status_thresholds():
    """P0-PROD-DISK-01: видимая классификация заполнения диска на «Статусе».
    84/85/89/90/95 и отсутствие данных; пороги 85/90 — именованные
    константы; цвет не единственный сигнал (текст + aria-live); существующие
    полосы ресурсов/бюджеты не переписаны."""
    _run_js(os.path.join("tests", "js",
                         "p0_disk_status_thresholds_test.js"),
            ok_marker="P0-DISK-STATUS-OK")


def test_js_unit_ur_ban08_direct_workspace():
    """UR-BAN-08 (UNIFIED-REPLY): витрина «Прямых ответов» — три смысловых
    уровня в порядке overview→inspector→settings с боевыми подписями,
    параметры не на посадочной вкладке (settings/limits/models), legacy
    read-only, inspector только у mod_direct. Мутационно защищено (RED в
    evidence ur-e-accept-2026-11-27)."""
    _run_js(os.path.join("tests", "js", "ur_ban08_ui_test.js"),
            ok_marker="UR-BAN08-UI-OK")


def test_js_unit_shop_ui():
    """v0.6 §3 — магазин: missing price ≠ 0, тарифы, доступность, статусы
    покупки/возврата, скрытие суммы не-покупателю, target-товары, честный
    закрытый checkout и наличие витрины/покупок/админского среза."""
    _run_js(os.path.join("tests", "js", "shop_ui_test.js"),
            ok_marker="SHOP-UI-OK")


def test_js_unit_shop_chat_config_web():
    """SHOP-CHAT-CONFIG-WEB-01 §5.2: явные режимы, стабильные tier id,
    draft+chat_id, scope epoch/abort, save failure recovery, three-way leave
    prompt и отсутствие disabled-поля цены."""
    _run_js(os.path.join("tests", "js", "shop_chat_config_web_test.js"),
            ok_marker="SHOP-CHAT-CONFIG-WEB-OK")


def test_js_unit_shop_checkout_offer_summary():
    """COMPOSITION-F1: сводка согласия показывает текущее серверное
    предложение (75/Бесплатно), а не устаревший снимок 50; правка текста,
    смена товара и области сбрасывают старый оффер."""
    _run_js(os.path.join("tests", "js",
                         "shop_checkout_offer_summary_test.js"),
            ok_marker="SHOP-CHECKOUT-OFFER-SUMMARY-OK")


def test_js_unit_shop_duration_selection():
    """COMPOSITION-F1-r3: выбор тарифа — реальный серверный round-trip с
    opaque fingerprint; F3 текущий срок/preview; F4 free-copy только из
    preview; F5 A→B→A поздний ответ не восстанавливает карточку."""
    _run_js(os.path.join("tests", "js",
                         "shop_duration_selection_test.js"),
            ok_marker="SHOP-DURATION-SELECTION-OK")


def test_js_unit_speech_core_scope_ctx():
    """SAC-REV-R1-F1 (28.11.2026): первый вход в чат — Core не грузится до
    применения chat-контекста, дефолт «Куда сохранить» = этот чат, первый Save
    уходит scope="chat"; негативный контроль — в глобальной области
    сохраняется scope="global"; без авторизации ожидание не зависает.
    RED на базовом app.js: Core уходит первым, save scope="global"."""
    _run_js(os.path.join("tests", "js", "speech_core_scope_ctx_test.js"),
            ok_marker="SPEECH-CORE-SCOPE-CTX-OK")


def test_js_unit_fc_trust_observability_labels():
    """FCT-901/902: semantically correct relation/role labels, newline lines
    and wrapping markup/CSS for aggregate summary and claim trace."""
    _run_js(os.path.join("tests", "js",
                         "fc_trust_observability_labels_test.js"),
            ok_marker="FC-TRUST-OBSERVABILITY-LABELS-OK")
