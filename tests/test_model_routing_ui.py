"""MODEL-ROUTING-UX-01 §0.4: контракт перестроенной страницы моделей.

Проверяется структура, которую видит владелец (без запуска браузера):
четыре внутренние секции, две базовые карточки с редакторами внутри,
единый реестр индивидуальных назначений с фильтром «только свои модели»,
общий редактор (inherit/own/reserve) и адаптивная раскладка.
"""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
INDEX = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
JS = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "web" / "static" / "app.css").read_text(encoding="utf-8")


def test_page_header_and_single_section_search():
    assert 'class="col-span-full model-center"' in INDEX
    # R05-UX: page repeats no title/subtitle; search and tabs lead the page.
    assert "Выберите модели для ответов, внутренних задач и медиа" not in INDEX
    assert 'model-center__head-text' not in INDEX
    # Одно поле поиска на странице: legacy-дубль поиска скрыт на этой вкладке.
    assert "activeTab !== 'llm_providers'" in INDEX
    assert 'data-model-center-search' in INDEX
    assert "Обновить диагностику" in INDEX
    assert 'data-model-routing-admin-only' in INDEX
    # Диагностика и редактор назначений — только глобальному администратору.
    assert ('<div v-if="isGlobalAdmin" class="model-tasks card" '
            'data-model-tasks>') in INDEX
    assert 'v-if="isGlobalAdmin" class="badge shrink-0"' in INDEX


def test_four_internal_sections_exist_and_are_navigable():
    assert 'data-model-section-tab="s.id"' in INDEX
    assert "MODEL_CENTER_SECTIONS = [" in JS
    for label in ("Ответы", "Медиа", "Память", "Сбои и повторы"):
        assert f"label: '{label}'" in JS
    for section in ("text", "media", "embed", "reliability"):
        assert f'data-model-section="{section}"' in INDEX, section
    # Один runtime-хост отрисовывает группы активной секции (без Teleport:
    # цели внутри условно монтируемой страницы не существуют на первом
    # рендере — review-r2 R2-UI-01).
    assert "modelCenterVisibleGroups" in JS
    assert 'data-model-editors' in INDEX
    assert JS.count("providerGroupsFor: function") == 1
    assert INDEX.count("v-show=\"modelCenterSection ===") >= 4


def test_two_base_cards_host_their_editors():
    assert "['answers', 'service']" in INDEX
    assert 'data-model-role-state' in INDEX
    assert 'data-model-role-check' in INDEX
    assert "modelRoleTitle(roleId)" in INDEX
    assert "return roleId === 'service' ? 'Внутренние задачи' : 'Ответы в чате'" in JS
    assert "Пишет финальные ответы бота." in INDEX
    assert ("Планирует, анализирует, обрабатывает память и выполняет "
            "остальные текстовые задачи.") in INDEX
    assert "MODEL_ROLE_HOSTED_BLOCKS = ['direct', 'service_models']" in JS
    assert "isRoleHostedBlock" in JS
    # Карточки группы и их редакторы рендерятся единым хостом; показ
    # управляется кнопкой «Настроить» (никаких пустых Teleport-целей).
    assert "v-show=\"!isRoleHostedBlock(b) || connectionSettingsOpen[b.id]\"" \
        in INDEX
    assert 'data-model-role-settings="roleId"' in INDEX
    assert 'data-model-role-editors' not in INDEX
    assert "Teleport v-for=\"b in providerRenderedBlocks" not in INDEX


def test_individual_task_registry_and_own_filter():
    assert 'data-model-tasks' in INDEX
    assert "Индивидуальные настройки задач" in INDEX
    assert 'data-model-task-filter="all"' in INDEX
    assert 'data-model-task-filter="own"' in INDEX
    assert "modelTaskFilter === 'own'" in JS
    assert "Только свои модели" in INDEX
    assert 'data-model-task-group' in INDEX
    assert 'data-model-task-edit' in INDEX
    # Понятные человеческие названия стадий из единого реестра (backend),
    # а первичный UI использует человеческие названия, сохраняя технические
    # в деталях и поиске.
    registry = (ROOT / "services" / "model_slots.py").read_text(
        encoding="utf-8")
    for label in ("Планировщик ответа (L1)", "Финальный ответ (Writer)",
                  "Историческая память", "Саморефлексия"):
        assert label in registry, label
    for label in ("Когда отвечать", "Текст ответа"):
        assert f"'{label}'" in JS, label
    assert "modelOwnTasksCount" in JS


def test_shared_assignment_editor_supports_inherit_own_and_reset():
    assert 'data-model-task-editor' in INDEX
    assert 'value="inherit"' in INDEX and 'value="own"' in INDEX
    assert 'data-model-task-inherit-preview' in INDEX
    assert 'data-model-task-own-preview' in INDEX
    assert 'data-model-task-save' in INDEX
    assert 'data-model-task-cancel' in INDEX
    assert 'data-model-task-reset' in INDEX
    assert "supports_reserve" in INDEX
    assert "modelTaskReserveChoiceGroups" in JS
    assert "modelTaskReserveChoices" not in JS
    assert "modelTaskEditorTask.reserve_reason" in INDEX
    assert "data-model-task-reserve-note" in INDEX
    # Редактор собственного подключения (L1/память/сводки) не теряет
    # display_name и предупреждает об унаследованном ключе.
    assert "modelTaskEditorTask.legacy.secret_inherited" in INDEX
    assert 'v-model="modelTaskDraft.display_name"' in INDEX
    # Сброс не удаляет глобальные ключи и не делает массовый reset.
    assert "Сбросить к наследованию" in INDEX
    assert "'/api/model-routing/tasks/'" in JS
    assert "'/api/model-routing/roles/service'" in JS


def test_no_legacy_page_layout_leftovers():
    assert "text-routing-card" not in INDEX
    assert ".text-routing-card" not in CSS
    assert "text-routing-editor-rest" not in INDEX
    assert "Расширенные системные" in INDEX      # прочие вкладки сохранены
    assert "Дополнительные параметры раздела" in INDEX


def test_sections_filter_the_surrounding_config_groups():
    assert "modelCenterKeySection" in JS
    assert "modelCenterGroupVisible" in JS
    assert ("if (this.activeTab !== 'llm_providers') return true;") in JS
    # Неизвестные ключи не исчезают: они остаются в «Текстовых моделях».
    assert "return 'text';" in JS
    for section in ("reliability", "embed", "media"):
        assert f"return '{section}';" in JS


def test_responsive_and_visual_style_preserved():
    for selector in (".model-center__tabs", ".model-role-grid",
                     ".model-task-row", ".model-task-drawer__panel",
                     ".model-center__editors"):
        assert selector in CSS, selector
    assert ("@media (max-width: 767px) {\n"
            "  .model-role-grid { grid-template-columns: minmax(0, 1fr); }") \
        in CSS
    assert ".model-task-drawer__panel {\n    width: 100%; border-radius: 0;" \
        in CSS
    # Жидкое стекло/прежние переменные, без новых тем и шрифтов.
    assert "var(--glass-bg)" in CSS
    assert "var(--z-modal)" in CSS
    assert "backdrop-filter" not in CSS[CSS.index(".model-center {"):
                                       CSS.index(".model-center {") + 4000]


def test_arbitrary_connections_section_and_assignment_wiring():
    # MR-COMPLETE-03: произвольные переиспользуемые подключения — отдельная
    # карточка со списком, состоянием ключа (только last4) и использованием.
    assert 'data-model-connections' in INDEX
    assert 'data-model-connections-empty' in INDEX
    assert 'data-model-connection-create' in INDEX
    assert 'data-model-connection-editor' in INDEX
    assert 'data-model-connection-name' in INDEX
    assert 'data-model-connection-base-url' in INDEX
    assert 'data-model-connection-model' in INDEX
    assert 'data-model-connection-key' in INDEX
    # P0 25.12.2026: ключ вводится единым компонентом secret-field (маска
    # внутри поля, новый ввод скрыт до нажатия глаза), а не сырым password.
    assert 'data-model-connection-key' in INDEX
    assert "secret-field" in INDEX
    assert "template: '#secret-field-tpl'" in JS
    assert 'data-model-connection-save' in INDEX
    assert 'data-model-connection-cancel' in INDEX
    assert 'data-model-connection-delete' in INDEX
    assert 'data-model-connection-edit' in INDEX
    assert 'data-model-connection-usage' in INDEX
    assert 'data-model-connection-error' in INDEX
    assert "connectionKeyState" in INDEX
    assert "connectionUsageLabel" in INDEX
    # Полный секрет не рендерится: только has_key + последние 4 символа.
    assert "key_last4" in JS
    assert "connectionDraft.api_key" in INDEX
    # Назначения задач получают произвольные подключения как connection:<id>.
    assert "modelConnections" in JS
    assert "modelTaskConnectionChoices" in JS
    assert "modelTaskChoiceGroups" in JS
    assert "modelTaskReserveChoiceGroups" in JS
    assert "connectionRef" in JS
    assert "connectionChoice" in JS
    assert "'connection:' + raw" in JS
    assert 'data-model-task-primary' in INDEX
    assert 'data-model-task-reserve' in INDEX
    # CRUD идёт штатными эндпоинтами; после записи снимок перечитывается.
    assert "'/api/model-routing/connections'" in JS
    assert "'/api/model-routing/connections/'" in JS
    assert "applyRoutingMutation" in JS
    assert "reconcileModelTaskDraft" in JS
    for selector in (".model-connections", ".model-connection-row",
                     ".model-connection-modal", ".model-connection-modal__panel"):
        assert selector in CSS, selector
    # Модальное окно не создаёт вторую тему/шрифт.
    assert "var(--glass-bg)" in CSS
