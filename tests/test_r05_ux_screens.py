"""R05-UX — Status / AI Models / Modules screen contract (static + backend).

Covers concrete R05-UX requirements that are deterministic at the source
contract level; rendered/interaction checks live in the evidence probe.
"""
from __future__ import annotations

import asyncio
import json
import logging
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
INDEX = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
APP = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "web" / "static" / "neural" / "neural.css").read_text(encoding="utf-8")
APP_CSS = (ROOT / "web" / "static" / "app.css").read_text(encoding="utf-8")
REGISTRY = (ROOT / "services" / "module_registry.py").read_text(encoding="utf-8")
ROUTES = (ROOT / "web" / "api" / "routes.py").read_text(encoding="utf-8")
STATUS_SRC = (ROOT / "services" / "status_service.py").read_text(encoding="utf-8")
LOG_RING_SRC = (ROOT / "services" / "log_ring.py").read_text(encoding="utf-8")


def test_status_brain_title_removed_and_flat_frame():
    assert 'title="Мозг"' not in INDEX
    assert 'class="nc-home-brain-frame" variant="vertical-flat"' in INDEX
    # Other frames keep titles.
    assert ':title="neuralFrameTitle"' in INDEX
    assert 'class="nc-page-frame"' in INDEX
    assert "vertical-flat" in (ROOT / "web" / "static" / "neural" / "neural-frame.js").read_text(encoding="utf-8")


def test_status_layout_and_quick_links_order():
    hero = INDEX[INDEX.index('class="nc-home-hero'):INDEX.index('status-grid')]
    assert hero.index("nc-home-brain-frame") < hero.index('class="nc-quick-links"') < \
        hero.index("data-status-models")
    assert "Расходы и лимиты по чатам" in INDEX
    assert "Сводка ключей/гейтов/бюджетов по всем чатам" not in INDEX
    assert "data-analytics-denied" in INDEX and "Доступ закрыт" in INDEX
    assert "grid-template-areas" in CSS
    assert '"summary brain"' in CSS and '"links brain"' in CSS
    assert '@media (min-width: 861px)' in CSS
    assert '"summary" "links" "brain" "models"' in CSS


def test_status_errors_period_vs_since_start_and_no_clock_debug():
    assert "Время проверки на часах" not in INDEX
    assert "Ошибки с запуска" in INDEX
    assert "Ошибок с момента старта" not in INDEX
    assert "Ошибки в журнале" not in INDEX
    assert "data-logs-filter=\"ERROR\"" in INDEX
    assert "data-logs-filter=\"WARNING\"" in INDEX
    assert INDEX.count("scrollToLogs()") >= 2
    assert "data-log-period" in INDEX and "logPeriodLabel" in INDEX
    assert "data-log-errors-count" in INDEX and "data-log-warnings-count" in INDEX
    assert '"period": ring.period_snapshot()' in ROUTES
    assert "def period_snapshot(self)" in LOG_RING_SRC


def test_status_availability_and_uptime_details():
    assert "data-key-availability" in INDEX
    assert "keyAvailabilityView" in APP and "statusUptimeView" in APP
    assert "data-key-availability-details" in INDEX
    assert "data-uptime-summary" in INDEX and "data-uptime-details" in INDEX
    assert 'recipe="uptime-bar"' in INDEX
    # Headline object/period/percent and details markup are present.
    assert "доступность за" in APP
    assert "пропуски не считаются успехом" in APP
    assert "Шаг, покрытие и агрегация" in INDEX


def test_status_heartbeat_and_bot_actions():
    assert "CPU, %" in APP or "CPU, " in APP
    assert "heartbeatLoadNote" in INDEX and "реальная нагрузка" in APP
    assert "Замер:" in INDEX and "statusCheckedAt" in INDEX
    assert "Перезапустить" in APP and "Остановить" in APP and "Запустить" in APP
    assert "botControlActions" in APP and 'requestControl(act.id)' in INDEX
    assert "confirmAction" in INDEX
    # Missing required data gets human reason instead of bare dash.
    assert "версия не сообщена" in APP and "время запуска неизвестно" in APP


def test_map_counters_and_zero_state_contract():
    # Restored R04-05/2.58.374 map DB-count contract: the DB total row is
    # emitted only when the server actually supplied totals; no invented
    # «объём базы не сообщён» row. Loaded fragment and shown nodes remain
    # separate counters (UX-01), and zero/filter/error states stay honest.
    assert "объём базы не сообщён" not in APP
    assert "if (db.known === true)" in APP
    assert "if (dbBits.length)" in APP
    assert "out.push({ key: 'db', text: 'в базе ' + dbBits.join(' · ') });" in APP
    assert "if (db.nodes != null)" in APP and "if (db.edges != null)" in APP
    assert "key: 'api'" in APP and "загружено " in APP
    assert "key: 'screen'" in APP and "на экране " in APP
    assert "(this.cognitionGraphData.nodes || []).length > 0" in APP
    assert "cogCanLoadMore" in APP and 'v-if="cogCanLoadMore"' in INDEX
    assert "data-cog-load-more-empty" in INDEX
    assert "data-cog-count" in INDEX
    assert "cogNoDataError" in APP and "data-cog-load-error" in INDEX
    assert "cogFilterEmpty" in APP and "data-cog-load-more-empty" in INDEX


def test_ai_models_tabs_and_human_names():
    assert "model-center__head-text" not in INDEX
    assert "Выберите модели для ответов, внутренних задач и медиа" not in INDEX
    for label in ("Ответы", "Медиа", "Память", "Сбои и повторы"):
        assert f"label: '{label}'" in APP
    for old in ("label: 'Текстовые модели'", "label: 'Эмбеддинги'",
                "label: 'Надёжность'", "circuit breaker и технические подключения"):
        assert old not in APP
    assert "Модели эмбеддингов" in APP and "data-model-pane-note=\"embed\"" in INDEX
    assert "data-model-tech-details" in INDEX and "circuit breaker" in INDEX
    assert "provAdvancedOpen || !!String(configSearch || '').trim()" in INDEX
    assert "Когда отвечать" in APP and "Текст ответа" in APP
    assert "Пауза после ошибок" in APP
    assert "data-model-task-technical" in INDEX
    assert "CONFIG_ITEM_SEARCH_ALIASES" in APP


def test_ai_models_cards_editor_and_compact_rows():
    assert "modelRoleTitle(roleId)" in INDEX
    assert "Ответы в чате" in APP and "Внутренние задачи" in APP
    assert "data-role-reserve" in INDEX and "data-role-chain" in INDEX
    assert "data-model-role-check" in INDEX
    assert "data-model-role-settings" in INDEX
    assert "data-role-editor-close" in INDEX and "data-role-editor-dirty" in INDEX
    assert "blockSaveError" in APP and "data-block-save-error" in INDEX
    assert "blockSaveError: {}" in APP
    assert "if (savedN > 0)" in APP and "Object.keys(draftSnapshot)" in APP
    assert "!(activeTab === 'llm_providers' && modelTaskGroups.length)" in INDEX
    assert 'prov-compact-row' in INDEX and "data-provider-edit" in INDEX
    assert 'class="prov-body" v-if="connectionSettingsOpen[b.id]"' in INDEX
    assert "data-provider-state" in INDEX
    assert "model-connection-row__purpose" in INDEX and "model-connection-row__state" in INDEX
    assert "model-connection-modal" in INDEX
    assert 'type="password"' in INDEX


def test_modules_catalog_scope_time_states_and_layout():
    assert "data-module-group-scope" in INDEX
    assert "data-module-group-checked" in INDEX
    assert "data-module-enabled" in INDEX and "data-module-work" in INDEX
    assert '<span class="module-control-row__label sr-only" data-fx-part="ink">Весь бот</span>' in INDEX
    assert "Пока нет запусков" in APP
    assert "Не удалось проверить" in APP
    assert "if (this.moduleSearch) return 'Ничего не найдено.';" in APP
    assert "Проверяет утверждения и показывает источники." in REGISTRY
    fixture = json.loads((ROOT / "tests" / "fixtures" / "module_registry_visible.json")
                         .read_text(encoding="utf-8"))
    fact = next(m for m in fixture if m.get("id") == "factcheck")
    assert fact["description"] == "Проверяет утверждения и показывает источники."
    assert "repeat(auto-fit, minmax(min(100%, 300px), 1fr)) !important" in CSS
    assert "white-space: normal !important" in CSS
    assert "min-height: calc(2 * 1.45em)" in CSS
    assert "module-card-checked" in CSS


def test_header_scope_and_navigation_separation():
    assert "v-if=\"scopeKind !== 'global'\" class=\"badge badge-info\"" in INDEX
    assert "badge: 'GLOBAL'" not in APP
    assert ':data-scope-kind="scopeKind"' in INDEX
    app_css = (ROOT / "web" / "static" / "app.css").read_text(encoding="utf-8")
    assert '.scope-trigger[data-scope-kind="global"] .scope-name' in app_css
    assert 'class="nc-nav__label">В чате</p>' in INDEX
    assert "Аналитика" in INDEX and "Доступы" in INDEX
    # Rights remain separate from current chat scope; RBAC for analytics kept.
    assert "if (n.id === 'oversight') return !!self.isGlobalAdmin;" in APP


def test_typography_touch_focus_and_tabs_grid():
    assert "font-size: 12px !important" in CSS
    assert "min-height: 44px" in CSS
    assert "focus-visible" in CSS
    assert "grid-template-columns: repeat(4, minmax(0, 1fr))" in CSS
    assert "grid-template-columns: repeat(2, minmax(0, 1fr))" in CSS
    assert "grid-template-columns: minmax(0, 1fr)" in CSS
    assert "minmax(72px, 0.35fr)" in CSS
    assert "@media (max-width: 900px)" in CSS
    assert "grid-column: 1 !important; grid-row: auto !important;" in CSS
    assert ".nc-models .nc-llm-row__state" in CSS
    assert "flex-direction: column;" in CSS and "flex-wrap: wrap;" in CSS
    assert "prov-compact-row" in CSS
    assert ".nc-copy-btn" in CSS


def test_status_provider_address_sanitized():
    from services.status_service import StatusService
    s = StatusService._safe_base_url(
        "https://user:secret@api.example.com:8443/v1/chat?token=abc#frag")
    assert s == "https://api.example.com:8443/v1/chat"
    assert "secret" not in s and "token" not in s
    assert StatusService._safe_base_url("") == ""

    async def _card():
        provider = {
            "module_id": "llm_main", "module_title": "Основной диалог",
            "group_id": "g", "group_title": "Диалог", "display_name": "D",
            "provider": "api.example.com",
            "base_url": "https://user:pw@api.example.com/v1?x=1",
            "model": "model-x", "model_source": "config",
            "key": "secret", "latency_key": "deepseek", "kind": "chat",
        }
        obj = StatusService.__new__(StatusService)
        obj._health_cache = {}
        obj._llm_latency = {}
        return await StatusService._build_llm_card(
            obj, provider, is_global_admin=False, use_cached=True)

    card = asyncio.run(_card())
    assert card["base_url"] == "https://api.example.com/v1"
    assert card["model"] == "model-x"
    assert card["provider"] == "api.example.com"


def test_log_ring_period_snapshot():
    from services.log_ring import LogRingHandler
    h = LogRingHandler(maxlen=3)
    empty = h.period_snapshot()
    assert empty["entries"] == 0 and empty["oldest_ts"] is None and empty["newest_ts"] is None
    for i in range(4):
        rec = logging.LogRecord("t", logging.INFO, __file__, 1, "msg %d", (i,), None)
        h.emit(rec)
    snap = h.period_snapshot()
    assert snap["capacity"] == 3 and snap["entries"] == 3
    assert snap["oldest_ts"] and snap["newest_ts"]
    assert snap["oldest_ts"] <= snap["newest_ts"]
    assert not any("msg" in str(v) for v in snap.values())
