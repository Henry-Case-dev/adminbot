"""Раунд 10.6 (T-1211) — smoke/маркеры новой IA TMA (A1–A9).

Покрытие: каталог-инвариант 392/91/364/mapped 89; 5 master-флагов default ON;
реальные гейты; 11 модулей/7 AI; нет sidebar; scroll-модель; emoji→icon;
эксклюзивный аккордеон; per-block test-endpoint.
"""
import dataclasses

import pytest

from config.settings import Settings
from services import param_catalog as pc

JS = open("web/app.js", encoding="utf-8").read()
# F4 10.16: CSS-канон вынесен в app.css — static-маркеры читают разметку+стили.
HTML = (open("web/index.html", encoding="utf-8").read()
        + open("web/static/app.css", encoding="utf-8").read())


class TestCatalogInvariant106:
    def test_counts(self):
        # 10.13 (F1+F2+F3+F8+F4): REGISTRY 427 / GROUPS 90 / mapped 88 /
        # Settings 399. 10.14 (F1 anti-echo-self-reply): +2 REGISTRY и +2
        # Settings (GRAPH_FACT_WEIGHT_BOT, BOT_SELF_AWARENESS_ENABLED);
        # SELF_ESSENCE_MAX_CHARS — ClassVar (в dataclass.fields не входит).
        # 10.14 (F2 persona-storage-core): +1/+1 (PERSONA_ENABLED) →
        # 430/402. GROUPS/mapped/TAB_RULES не меняются.
        # 10.14 (F8 self-reflection-llm-provider): +4/+4 (INTEL_REFLECTION_*)
        # → REGISTRY 434 / Settings 406. GROUPS/mapped/TAB_RULES не меняются.
        # 10.14 (F6 help-guide-integration): +1 PG-only (Settings не растёт)
        # → REGISTRY 435 / Settings 406. GROUPS/mapped/TAB_RULES не меняются.
        # 10.18 (F1 betterstack-us-region): +1 env-only BETTERSTACK_HOST
        # (ADR-1018-1 D3, Settings не растёт) → REGISTRY 436 / Settings 406.
        # 10.19 (F3/ADR-1019-3 D3, UPD3 п.5): +1 REGISTRY/Settings
        # (IMPORT_HISTORY_RETENTION_DAYS), +2 GROUPS, +2 mapped, +1 TAB_RULES
        # → 437/92/90/20/407.
        # 10.23 (F5/ADR-1023-5 D5): +5 REGISTRY/Settings, +3 GROUPS/mapped
        # (models_images/keys_images/flags_module_images) → 446/95/93/20/416.
        # 10.24 (F21/ADR-1024-22 D8): +1 REGISTRY/Settings,
        # +1 GROUPS/mapped (flags_module_budgets → mod_budgets) →
        # 459/98/96/20/418; TAB_RULES 20 — новых вкладок нет.
        # 10.24 (F5/ADR-1024-9 D3): Δ REGISTRY/GROUPS/_TAB_BY_GROUP = 0
        # (group переносит вкладку) → 459/98/96; TAB_RULES 20→21 (+mod_images).
        # EVOL-031 (30.10.2026): −5 REGISTRY (smart cache ×3 + chat dedup ×2),
        # −2 GROUPS/mapped, −1 TAB_RULES (вкладка «Умный кэш» удалена).
        # Пин REGISTRY 587 дрейфовал на базе W1 (факт 586) — учтено.
        # EVOL §4 (единое видео-намерение): +3 Settings-поля
        # (VIDEO_INTENT_PENDING_TTL_SECONDS / _WINDOW_MESSAGES /
        # _WINDOW_MAX_AGE_SECONDS); REGISTRY/GROUPS/TAB_RULES не растут
        # (hot.get с settings-дефолтом, ΔDDL = 0) → Settings 465→468.
        assert len(pc.REGISTRY) == pc.EXPECTED_REGISTRY_SIZE
        assert len(pc.GROUPS) == 123
        assert len(pc._TAB_BY_GROUP) == 121
        assert len(pc.TAB_RULES) == 23
        # Settings-поля: EVOL-031 все 5 smart/dedup-ключей СОХРАЕНЫ (no-op) —
        # дрейф 466→465 внешний (закоммиченный EVOL-016/012), не этой задачи.
        assert len({f.name for f in dataclasses.fields(Settings)}) == 478  # MENU-01 (f8f11a01): +3 MINI_APP_* (deep-link mode/registration confirmed/short name, env-only) -> 471

    def test_five_master_flags_default_true(self):
        s = Settings()
        for field in ("FACTCHECK_ENABLED", "SEARCH_ENABLED",
                      "VIDEO_SUMMARY_ENABLED", "WEBPAGE_ENABLED",
                      "CHECKUP_ENABLED"):
            assert getattr(s, field) is True, field
            spec = pc.get(field)
            assert spec is not None and spec.category == "flags"

    def test_master_flag_groups(self):
        by_key = {s.pg_key: s for s in pc.REGISTRY.values()}
        assert by_key["flags.factcheck_enabled"].group == "flags_module_factcheck"
        assert by_key["flags.search_enabled"].group == "flags_module_search"
        assert by_key["flags.video_summary_enabled"].group == "flags_module_video_summary"
        assert by_key["flags.webpage_enabled"].group == "flags_module_web"
        assert by_key["flags.checkup_enabled"].group == "flags_service"

    def test_limits_rag_has_two_keys(self):
        keys = [s.pg_key for s in pc.REGISTRY.values()
                if s.group == "limits_rag"]
        assert sorted(keys) == [
            "limits.chat_budget_rag_ratio",
            "limits.chat_rag_dedup_overlap_ratio"]
        assert pc.group_tab("limits_rag") == pc.TAB_MEMORY_RAG


class TestRuntimeGates:
    def test_handlers_gate_on_hot_flags(self):
        checks = {
            "handlers/factcheck.py": "flags.factcheck_enabled",
            "handlers/search.py": "flags.search_enabled",
            "handlers/web.py": "flags.webpage_enabled",
            "handlers/checkup.py": "flags.checkup_enabled",
            "handlers/youtube.py": "flags.video_summary_enabled",
        }
        for path, marker in checks.items():
            src = open(path, encoding="utf-8").read()
            assert marker in src, path

    def test_youtube_gate_only_summary(self):
        src = open("handlers/youtube.py", encoding="utf-8").read()
        # EVOL §4.4: единая точка исполнения `_dispatch_video_request`;
        # master-флаг гейтит ТОЛЬКО summary-ветки (транскрипт продолжает жить).
        assert 'getattr(request, "mode", "") == "summary" and not hot.get(' in src
        assert "flags.video_summary_enabled" in src


class TestNavShell:
    def test_no_legacy_sidebar_dead_menu(self):
        """F1 (T-2393, SUPERSEDE 10.20/10.21): legacy dead-menu удалён.
        re-pin ASAP 8 v6 D13 + ASAP-UI-02 §2.1 (31.10.2026): постоянной
        мобильной панели разделов нет — навигация на <1200 в drawer,
        app-sidebar сохранён."""
        assert "MENU_ORDER" not in JS
        assert "MENU_LABELS" not in JS
        assert "☰" not in HTML
        assert 'class="app-sidebar"' in HTML
        assert 'class="bottom-nav"' not in HTML, \
            "D13: нижняя навигация удалена"
        assert 'mobile-topnav' not in HTML, \
            "ASAP-UI-02 §2.1: постоянной мобильной панели разделов нет"
        assert 'data-drawer-trigger' in HTML and 'iaV2 && hasDrawer' in HTML, \
            "ASAP-UI-02 §2.1: навигация открывается кнопкой drawer"

    def test_navbar_labels_visible(self):
        assert 'class="nav-label"' in HTML
        assert ".nav-link > span:not(.msr) { display: none; }" not in HTML
        assert 'aria-current' in HTML

    def test_scroll_model(self):
        assert ".app-shell" in HTML
        assert ".scroll-area" in HTML
        assert ".fullscreen-mode .scroll-area" in HTML
        assert "overflow-y: auto" in HTML


class TestModulesAndAi:
    def test_modules_exactly_11(self):
        # 10.9: toggleKey теперь есть и в PERMSOC_OWNER_BLOCKS — считаем
        # строго внутри массива MODULES.
        start = JS.index("var MODULES = [")
        mods = JS[start:JS.index("];", start)]
        # F21 (10.24, ADR-1024-22 D7): +1 toggleKey (mod_budgets) → 12.
        # F5 (10.24, ADR-1024-9 D1): +1 toggleKey (mod_images) → 13.
        # 16: UR-F «Модули → Время» added mod_time (candidate 95e5815d, shipped 2.58.160);
        # measured on the unified line: 16 toggleKey / 16 unique module ids.
        assert mods.count("toggleKey:") == 16
        for title in ("Саммаризация", "Прямые ответы", "Фактчек", "Поиск",
                      "Транскрипт голосовых и видео", "Выжимка видео",
                      "Скачивание медиа", "Веб-страницы", "Диагностика",
                      "Сон", "Ностальгия", "Бюджеты",
                      "Генерация изображений"):
            assert title in JS, title

    def test_no_custom_modules(self):
        assert "Кастомные модули" not in JS
        assert "Кастомные модули" not in HTML

    def test_ai_hub_seven_cards(self):
        """EVOL-031: карточка/вкладка «Умный кэш» удалена из хаба «ИИ»;
        старый маршрут алиасится на витрину «ИИ» (не 404, кеш не открыть)."""
        assert "id: 'smart_cache'" not in JS
        assert "'#/ai/smart-cache': 'smart_cache'" not in JS
        assert "'#/ai/smart-cache': '#/ai'" in JS
        # «Лимиты»/«Сон»/«Ностальгия» — по-прежнему не в AI
        assert "route: '#/ai/limits'" not in JS
        assert "route: '#/ai/sleep'" not in JS
        assert "route: '#/ai/nostalgia'" not in JS

    def test_provider_blocks_nine(self):
        assert JS.count("role: 'base_url'") >= 4
        assert "direct_main" in JS and "direct_fallback" in JS
        assert "transcribe_groq" in JS and "transcribe_openrouter" in JS
        assert "video_summary_openrouter" in JS
        assert "search_keys" in JS and "media_share" in JS
        assert "embeddings" in JS and "llm_guard" in JS
        assert "Проверить" in HTML


class TestA6A7A9:
    def test_emoji_to_icon(self):
        assert "ℹ️ Как это работает" not in HTML
        assert "🔐 Матрица ролей" not in HTML
        assert "iconGlyph('help')" in HTML
        assert "iconGlyph('admin_panel_settings')" in HTML
        assert "iconGlyph('manage_accounts')" in HTML
        assert "iconGlyph('restart_alt')" in HTML

    def test_access_windows(self):
        # 10.8 (§4, ADR-001): route-driven модалки вместо аккордеона.
        assert "accessOpen" in JS
        assert "openAccessWindow: function (id)" in JS
        assert "closeAccessWindow: function ()" in JS
        assert "setAccess" not in JS
        assert 'class="modal-backdrop"' in HTML
        assert 'class="acc-head"' not in HTML
        assert 'role="tabpanel"' not in HTML
        assert "isAccessOpen('roles')" in HTML
        assert "isAccessOpen('local')" in HTML
        assert "isAccessOpen('admins')" in HTML

    def test_removed_routes_aliased(self):
        for old in ("#/ai/limits", "#/ai/sleep", "#/ai/nostalgia",
                    "#/modules/features", "#/modules/switches",
                    "#/modules/reactions", "#/modules/custom"):
            assert old in JS, old


class TestLlmProbeService:
    def test_sanitize_error_removes_key(self):
        from services.llm_probe import sanitize_error, KNOWN_BLOCKS
        assert "sk-secret" not in sanitize_error("bad sk-secret", "sk-secret")
        assert "***" in sanitize_error("bad sk-secret", "sk-secret")
        for block in ("direct_main", "direct_fallback", "transcribe_groq",
                      "transcribe_openrouter", "video_summary_openrouter",
                      "embeddings", "search_keys"):
            assert block in KNOWN_BLOCKS, block
        # SELF-DIAG-01 D1: checkup-only Better Stack probe удалён из чекапа.
        assert "checkup_betterstack" not in KNOWN_BLOCKS
        # MAJOR-1: llm_guard — не сетевой провайдер, тест не поддерживается.
        assert "llm_guard" not in KNOWN_BLOCKS

    def test_search_keys_no_base_url_needed(self, monkeypatch):
        """MAJOR-1: ветка search обрабатывается ДО проверки base_url."""
        import asyncio
        from services import llm_probe

        class _Resp:
            status_code = 200
            text = ""

            def json(self):
                return {"results": []}

        async def fake_search(client, base, api_key, provider=None):
            return _Resp()

        monkeypatch.setattr(llm_probe, "_probe_search", fake_search)
        res = asyncio.run(llm_probe.probe_block("search_keys", "", "", "tvly-x"))
        assert res["ok"] is True, res
        assert res["http_status"] == 200

    @pytest.mark.parametrize("block,expected", [
        ("search_keys:tavily", "tavily"),
        ("search_keys:exa", "exa"),
    ])
    def test_search_keys_per_provider(self, monkeypatch, block, expected):
        """MINOR-2: search_keys:tavily/exa → _probe_search(provider=...)."""
        import asyncio
        from services import llm_probe

        seen = {}

        class _Resp:
            status_code = 200
            text = ""

            def json(self):
                return {"results": []}

        async def fake_search(client, base, api_key, provider=None):
            seen["provider"] = provider
            return _Resp()

        monkeypatch.setattr(llm_probe, "_probe_search", fake_search)
        res = asyncio.run(llm_probe.probe_block(block, "", "", "key-x"))
        assert res["ok"] is True
        assert seen["provider"] == expected

    def test_search_keys_bad_provider_rejected(self):
        import asyncio
        from services.llm_probe import probe_block
        res = asyncio.run(probe_block("search_keys:bogus", "", "", "k"))
        assert res["ok"] is False
        assert res["error"] == "неизвестный блок"

    def test_embeddings_requires_base_url(self):
        import asyncio
        from services.llm_probe import probe_block
        res = asyncio.run(probe_block("embeddings", "", "m", "k"))
        assert res["ok"] is False
        assert "base_url" in res["error"]

    def test_llm_guard_is_not_testable(self):
        import asyncio
        from services.llm_probe import probe_block
        res = asyncio.run(probe_block("llm_guard", "https://x/v1", "30", "k"))
        assert res["ok"] is False
        assert res["error"] == "неизвестный блок"

    def test_ssrf_http_external_rejected(self):
        import asyncio
        from services.llm_probe import probe_block
        res = asyncio.run(probe_block("direct_main", "http://evil.example/v1",
                                      "m", "k"))
        assert res["ok"] is False
        assert "https" in res["error"]

    @pytest.mark.parametrize("host", [
        "http://localhost.evil.com/v1",
        "http://127.0.0.1.evil.com/v1",
        "http://localhost:8080@evil.com/v1",
    ])
    def test_ssrf_prefix_bypass_rejected(self, host):
        """MINOR-1: префиксная проверка обходилась localhost.evil.com."""
        import asyncio
        from services.llm_probe import probe_block
        res = asyncio.run(probe_block("direct_main", host, "m", "k"))
        assert res["ok"] is False, res
        assert "https" in res["error"]

    def test_ssrf_exact_localhost_allowed(self, monkeypatch):
        """MINOR-1: ровно loopback-host по-прежнему разрешён (dev)."""
        import asyncio
        from services import llm_probe

        class _Resp:
            status_code = 200
            text = ""

            def json(self):
                return {"model": "m",
                        "choices": [{"message": {"content": "pong"}}]}

        async def fake_post(client, url, headers, body):
            return _Resp()

        monkeypatch.setattr(llm_probe, "_post_json", fake_post)
        res = asyncio.run(llm_probe.probe_block(
            "direct_main", "http://localhost:8000/v1", "m", "k"))
        assert res["ok"] is True, res

    def test_media_share_validation_no_network(self):
        import asyncio
        from services.llm_probe import probe_block
        res = asyncio.run(probe_block("media_share", "", "", ""))
        assert res["ok"] is False
        res_ok = asyncio.run(probe_block("media_share", "", "", "secret"))
        assert res_ok["ok"] is True

    def test_blank_key_resolves_saved(self, monkeypatch):
        """10.11 (ADR-1011-1): пустой api_key → сохранённый ключ (R17)."""
        import asyncio
        from services import llm_probe

        seen = {}

        class _Resp:
            status_code = 200
            text = ""

            def json(self):
                return {"model": "m",
                        "choices": [{"message": {"content": "pong"}}]}

        async def fake_post(client, url, headers, body):
            seen["auth"] = headers.get("Authorization")
            return _Resp()

        monkeypatch.setattr(llm_probe, "_post_json", fake_post)
        monkeypatch.setattr(
            "services.hot_config.get",
            lambda key, default=None: (
                "saved-key" if key == "keys.llm_api_key" else default))
        res = asyncio.run(llm_probe.probe_block(
            "direct_main", "https://api.example/v1", "m", ""))
        assert res["ok"] is True
        assert seen["auth"] == "Bearer saved-key"
        assert "saved-key" not in str(res)      # R17: ключ не эхо

    def test_explicit_key_wins_over_saved(self, monkeypatch):
        import asyncio
        from services import llm_probe

        seen = {}

        class _Resp:
            status_code = 200
            text = ""

        async def fake_post(client, url, headers, body):
            seen["auth"] = headers.get("Authorization")
            return _Resp()

        monkeypatch.setattr(llm_probe, "_post_json", fake_post)
        monkeypatch.setattr(
            "services.hot_config.get",
            lambda key, default=None: (
                "saved-key" if key == "keys.llm_api_key" else default))
        asyncio.run(llm_probe.probe_block(
            "direct_main", "https://api.example/v1", "m", "explicit-key"))
        assert seen["auth"] == "Bearer explicit-key"

    def test_embedding_fallback_and_video_blocks_known(self, monkeypatch):
        """10.11 (§1.2B/§2.3/§2.4): новые block-id в KNOWN_BLOCKS, kind верный."""
        import asyncio
        from services import llm_probe

        for block in ("video_fallback", "embeddings_main",
                      "embeddings_fallback1", "embeddings_fallback2"):
            assert block in llm_probe.KNOWN_BLOCKS, block

        captured = {}

        async def fake_openai(base_url, api_key="", model="", kind="chat",
                              timeout=None):
            captured["kind"] = kind
            captured["api_key"] = api_key
            return {"ok": True, "status": "ok", "http_status": 200,
                    "latency_ms": 1}

        monkeypatch.setattr(llm_probe, "probe_openai", fake_openai)
        monkeypatch.setattr(
            "services.hot_config.get",
            lambda key, default=None: (
                "fb-key" if key.startswith("keys.embedding_fallback")
                else "https://api.example/v1" if key == "models.embedding_fallback1_base_url"
                else default))
        res = asyncio.run(llm_probe.probe_block(
            "embeddings_fallback1", "https://api.example/v1", "m", ""))
        assert res["ok"] is True
        assert captured["kind"] == "embeddings"
        assert captured["api_key"] == "fb-key"

    def test_media_share_blank_resolves_saved(self, monkeypatch):
        import asyncio
        from services.llm_probe import probe_block
        monkeypatch.setattr(
            "services.hot_config.get",
            lambda key, default=None: (
                "share-secret" if key == "keys.media_share_secret"
                else default))
        res = asyncio.run(probe_block("media_share", "", "", ""))
        assert res["ok"] is True

    def test_embeddings_main_falls_back_to_llm_key(self, monkeypatch):
        """10.12 follow-up (OD-1): probe primary embed зеркалит runtime-фолбэк
        на keys.llm_api_key, когда keys.embedding_api_key пуст (R17: не эхо)."""
        import asyncio
        from services import llm_probe

        captured = {}

        async def fake_openai(base_url, api_key="", model="", kind="chat",
                              timeout=None):
            captured["api_key"] = api_key
            captured["kind"] = kind
            return {"ok": True, "status": "ok", "http_status": 200,
                    "latency_ms": 1}

        monkeypatch.setattr(llm_probe, "probe_openai", fake_openai)
        monkeypatch.setattr(
            "services.hot_config.get",
            lambda key, default=None: (
                "" if key == "keys.embedding_api_key"
                else ("llm-fallback" if key == "keys.llm_api_key" else default)))
        res = asyncio.run(llm_probe.probe_block(
            "embeddings_main", "https://api.example/v1", "m", ""))
        assert res["ok"] is True
        assert captured["kind"] == "embeddings"
        assert captured["api_key"] == "llm-fallback"
        assert "llm-fallback" not in str(res)      # R17: ключ не эхо

    def test_embeddings_fallback_does_not_use_llm_key(self, monkeypatch):
        """Google-фоллбэки эмбеддингов НЕ подхватывают keys.llm_api_key."""
        import asyncio
        from services import llm_probe

        captured = {}

        async def fake_openai(base_url, api_key="", model="", kind="chat",
                              timeout=None):
            captured["api_key"] = api_key
            return {"ok": False, "status": "not_configured",
                    "http_status": None, "latency_ms": 1,
                    "error": "ключ не задан"}

        monkeypatch.setattr(llm_probe, "probe_openai", fake_openai)
        monkeypatch.setattr(
            "services.hot_config.get",
            lambda key, default=None: (
                "llm-only" if key == "keys.llm_api_key" else ""))
        result = asyncio.run(llm_probe.probe_block(
            "embeddings_fallback1", "https://api.example/v1", "m", ""))
        assert not captured
        assert not result["ok"]


class TestProviderBlockTestability:
    """MAJOR-1: кнопка «Проверить» рендерится только для testable-блоков."""

    def test_only_llm_guard_not_testable(self):
        assert "testable: false" in JS
        # 10.11 (2.3): embeddings стал testable (3 подблока с «Проверить») —
        # testable:false остаётся только у llm_guard (1 блок).
        # 10.24 (F12/ADR-1024-4 D3): image_generation стал testable —
        # кнопка «Проверить подключение» (probeEndpoint '/api/images/test').
        # MCA-19 (round 10.43, Wave 2/T-5103): vision-блок стал testable
        # (POST /api/vision/test + живая effective-линия); testable:false
        # остаётся только у llm_guard.
        # ASAP 6 §7: +1 — Developer-подблок эмбеддингов (raw alias-строка
        # квот) не имеет подключения и кнопки «Проверить» → стало 2.
        assert JS.count("testable: false") == 2
        # ASAP 6 §7: guard действует и для ПОДблоков (оба рендера).
        assert HTML.count('v-if="sb.testable !== false"') == 2
        assert "b.testable !== false" in HTML

    def test_image_generation_probe_contract(self):
        """F12 (10.24, ADR-1024-4 D3): UI-контракт кнопки «Проверить
        подключение» — компенсирует счётчик testable (M2 review iter1).

        Без этих ассертов поломка probeEndpoint/ветки/лейбла прошла бы
        `node --check` (синтаксис) и не была бы поймана."""
        i = JS.index("id: 'image_generation'")
        chunk = JS[i:i + 900]
        assert "testable: true" in chunk
        assert "probeEndpoint: '/api/images/test'" in chunk
        # Ветка probe в testBlock (не генерическая llm/test).
        assert "if (b.probeEndpoint)" in JS
        assert "this.api(b.probeEndpoint" in JS
        # Лейбл кнопки в разметке.
        assert "b.probeEndpoint ? 'Проверить подключение'" in HTML
        # P0 25.12.2026 §6: подсказка отражает проверку видимого черновика
        # формы без сохранения (прежний текст о сохранённой конфигурации
        # противоречил утверждённому поведению кнопки «Проверить»).
        assert "проверяет текущие значения формы" in chunk
        assert "не сохраняя их" in chunk

    def test_llm_guard_fields_no_model_role(self):
        # Значения llm_guard не отправляются как `model`.
        # P0 SMART transport (2.58.206): у блока появились note/комментарий —
        # срез берём до следующего блока, а не фиксированные 500 символов.
        i = JS.index("id: 'llm_guard'")
        chunk = JS[i:JS.index("id: 'search_keys'", i)]
        assert "role: ''" in chunk
        assert "role: 'model'" not in chunk

    def test_search_keys_no_base_url_field(self):
        i = JS.index("id: 'search_keys'")
        chunk = JS[i:i + 700]
        assert "role: 'base_url'" not in chunk
        # MINOR-2: раздельные пробы каждого ключа.
        assert "perFieldTest: true" in chunk
        assert "probeTarget: 'search_keys:tavily'" in chunk
        assert "probeTarget: 'search_keys:exa'" in chunk
        assert "testField(b, f)" in HTML


class TestModalReachability:
    """MAJOR-2 / MODERATE-2: панели Сон/Ностальгия — в модалке; Esc/бэк."""

    def test_sleep_panels_inside_modal(self):
        assert "activeModule && activeModule.id === 'mod_sleep' && isGlobalAdmin" in HTML
        assert "activeModule && activeModule.id === 'mod_nostalgia' && isGlobalAdmin" in HTML
        assert "activeTab === 'mod_sleep'" not in HTML
        assert "activeTab === 'mod_nostalgia'" not in HTML

    def test_ensure_module_data_present(self):
        assert "_ensureModuleData" in JS
        assert "loadDreamBeliefs()" in JS
        assert "loadNostalgiaLog()" in JS

    def test_global_esc_listener(self):
        assert "_onKeydown" in JS
        assert "window.addEventListener('keydown', _onKeydown)" in JS
        assert "e.key === 'Escape'" in JS


class TestAliasNormalization:
    def test_route_alias_map(self):
        i = JS.index("var ROUTE_ALIAS")
        chunk = JS[i:i + 500]
        for old in (
            "'#/ai/limits': '#/ai'",
            "'#/ai/sleep': '#/modules'",
            "'#/ai/nostalgia': '#/modules'",
        ):
            assert old in chunk, old
        assert "history.replaceState(null, '', aliasTarget)" in JS


class TestScannerR106Fixes:
    """R10.6-1 (один дом редакторов) + R10.6-3 (422 без эха секрета)."""

    def test_provider_blocks_single_home(self):
        import re
        assert "providerCoveredKeys" in JS
        assert "covered && covered[it.key]" in JS
        i = JS.index("var PROVIDER_BLOCKS")
        chunk = JS[i:JS.index("];", i)]
        keys = re.findall(r"key: '([^']+)'", chunk)
        # 10.11: +4 поля video_fallback (openrouter-* shared) и эмбеддинги
        # перестроены в 3 подблока (12 полей: main/f1/f2) → 42 поля всего.
        # 10.12 (ADR-1012-1): 42 поля; уникальных 35 (openrouter_base_url/
        # api_key ×3, openrouter_display_name ×2, embedding_fallback_* ×2).
        # 10.13 (F4, ADR-1013-1 §2.3): +8 полей (2 блока × 4) → 50/43.
        # 10.14 (F8, UPD п.3): +4 поля (intel_reflection × 4) → 54/47.
        # 10.23 (F5/ADR-1023-5 D5): +4 поля (image_generation) → 58/51.
        # ASAP 4.4 (T-4880): +1 поле (keys.embedding_quota_group_labels
        # в embeddings_main) → 59/52.
        # MCA-19 (10.43, ADR-1028-19 D4): +4 поля vision-блока → 63/56.
        # ASAP 6 §7: эмбеддинги — 3 НЕЗАВИСИМЫХ профиля (собственные
        # base_url/model/quota_group у обеих запасных; легаси-общие поля
        # ушли из блоков) + Developer-подблок (raw alias-строка) →
        # 4-1+3+3+1 = 65 полей / 59 уникальных (нет зеркала F1/F2).
        # MODEL-ROUTING-UX-01: карточка «Служебная модель» (+6 уникальных
        # полей service_primary/service_reserve) → 71/66.
        assert len(keys) == 71          # полей в блоках + subBlocks
        assert len(set(keys)) == 66     # уникальных ключей
        # generic-фильтр только для llm_providers
        assert "(tab.id === 'llm_providers')" in JS
        # 10.11: subBlocks эмбеддингов покрыты рекурсивным обходом.
        assert "b.subBlocks" in JS

    def test_422_sanitized_in_source(self):
        app = open("web/app.py", encoding="utf-8").read()
        assert "@app.exception_handler(RequestValidationError)" in app
        assert '"loc": list(err.get("loc", []))' in app
        assert "input" not in app.split("_safe_validation_handler")[1][:600]
        assert "ctx" not in app.split("_safe_validation_handler")[1][:600]
        assert "JSONResponse(status_code=422" in app
