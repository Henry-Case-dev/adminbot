"""Раунд 10.9 (admin-ui-round109) — UI-маркеры + каталог-инварианты.

Покрывается:
  * п.1 — PERMsoc: 4 owner-блока, один тумблер в <summary>, SLAVIK_ENABLED;
  * п.3 — скролл: _preserveScroll + большой спиннер только на первой загрузке;
  * п.4 — описания/заголовки без жаргона, непустые, без AI-шаблона;
  * п.5/п.6 — «Тяжёлые фичи» удалены, «Бюджет фона» переехал в «Сводку»;
  * п.7.1 — один блок «Доступность ключей», 4 группы, реальный health
    (в т.ч. STT-проб через /audio/transcriptions);
  * п.7.2 — «Название модели» первым полем + max-w-3xl;
  * п.8 — градиент чуть быстрее.

Все проверки — статические grep-маркеры (как test_webapp_round108_ui).
"""
import re
from pathlib import Path

ROOT = Path(".")
JS = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
# F4 10.16: CSS-канон вынесен в app.css — static-маркеры читают разметку+стили.
HTML = ((ROOT / "web" / "index.html").read_text(encoding="utf-8")
        + (ROOT / "web" / "static" / "app.css").read_text(encoding="utf-8"))
CATALOG = (ROOT / "services" / "param_catalog.py").read_text(encoding="utf-8")
PERMSOC = (ROOT / "services" / "permsoc.py").read_text(encoding="utf-8")
STATUS = (ROOT / "services" / "status_service.py").read_text(encoding="utf-8")
PROBE = (ROOT / "services" / "llm_probe.py").read_text(encoding="utf-8")

# §4.2.2: запрещённые подстроки в title_ru/description (нижний регистр).
# MEDIUM-3: правило применяется и к заголовкам, и к описаниям (§4.3).
FORBIDDEN = (
    "rag", "llm", "stt", "tts", "api", "json", "ttl", "backoff",
    "jitter", "mmr", "wal", "hmac", "ssrf", "ddl", "regex", "cron",
    "semaphore", "url", "cookie", "webhook", "prompt", "embedding", "id8",
    "vector", "graphrag", "дайджест",
    # ASAP-3.1 (ADR-1028-3, санкция spec 10.1/Q7/§89): «токены» УБРАНЫ из
    # запрещённых — санкционированные labels используют «токены» (tokens ≠
    # «слова») с однократным пояснением «технические единицы текста модели».
)


class TestPermsocOwnerBlocks:
    def test_owner_blocks_constant(self):
        assert "PERMSOC_OWNER_BLOCKS" in JS
        assert "owner-block" in HTML
        assert "PERMSOC_TOGGLE_KEYS" in JS
        for toggle in ("flags.slavik_enabled", "flags.olya_enabled",
                       "flags.mimic_enabled", "flags.permsoc_enabled"):
            assert toggle in JS, toggle

    def test_single_toggle_in_summary(self):
        # Ровно один тумблер в <summary> owner-блока (generic-bool исключён).
        assert "<summary v-if=\"grp.owner\"" in HTML
        assert ":checked=\"permsocOwnerOn(grp.owner)\"" in HTML
        assert "@change.stop=\"toggleOwner(grp.owner, $event.target.checked)\"" in HTML
        assert "toggleOwner: async function" in JS
        assert "permsocOwnerOn: function" in JS
        assert "canToggleOwner: function" in JS

    def test_master_map_removed(self):
        # F7 (10.25, ADR-1025-20 D1): старая мастер-карта удалена; дефектный
        # текст «Без чата меняются только общие значения ниже» убран —
        # PERMsoc не правит глобал. `activeTab === 'permsoc'` теперь
        # легитимно используется scope-заголовком «Только этот чат».
        assert "master: {{ permsocMasterOn()" not in HTML
        assert "Без чата меняются только общие значения ниже" not in HTML
        assert "PERMsoc · Только этот чат" in HTML

    def test_backend_slavik_sub_flag(self):
        assert "SLAVIK_ENABLED" in CATALOG
        assert "flags.slavik_enabled" in PERMSOC
        assert '"flags.slavik_enabled": True' in PERMSOC
        assert "GroupSpec(\"reactions_persons\"" not in CATALOG

    def test_common_block_module_summary(self):
        # F7 (10.25, ADR-1025-20 D2): «Общее / Мастер» перестало быть
        # owner-блоком — мастер выведен в ОТДЕЛЬНЫЙ уровень §61 (шаблон),
        # read-only сводка 5 модулей сохранена (permsocModuleBadge).
        assert "canToggleMaster: function" in JS
        assert "permsocMasterOn()" in HTML
        assert "permsocModuleBadge(module)" in HTML
        assert "grp.owner.id === 'common'" not in HTML

    def test_all_six_owner_blocks_always_render(self):
        # LOW-6 → F7 (L-F7-5): owner-блоки не фильтруются по items.length —
        # рендерятся ВСЕ 6 (Славик/Костик/Оля/Мимикрия/Общие реакции/
        # Расписания), даже если тело пустое (тумблер в <summary>).
        # MODEL-ROUTING-UX-01: к условию добавлен секционный фильтр страницы
        # «Модели и подключения» (для остальных вкладок он всегда true), сам
        # контракт «owner-блок не зависит от items» сохранён.
        assert ("grp.owner || modelCenterItems(grp).length"
                " || modelCenterAdvancedItems(grp).length") in HTML
        assert "if (this.activeTab !== 'llm_providers') return true;" in JS
        assert "this.modelCenterItems(grp).length > 0" in JS
        assert "PERMSOC_OWNER_BLOCKS.map" in JS
        assert "result.filter(function (r) { return r.items.length > 0; })" not in JS


class TestScrollFix:
    def test_spinner_only_first_load(self):
        assert "v-if=\"configLoading && !configItems.length\"" in HTML

    def test_preserve_scroll_helper(self):
        assert "_preserveScroll: async function" in JS
        assert "_preserveScroll(this.loadConfig)" in JS
        # все save-пути используют helper
        for marker in ("this.toast('Сохранено: ' + b.title",
                       "this.toast('Сохранено: ' + item.title",
                       "this.toast('Ключ обновлён: '"):
            idx = JS.index(marker)
            chunk = JS[idx:idx + 400]
            assert "_preserveScroll(this.loadConfig)" in chunk, marker

    def test_preserve_scroll_covers_area_and_missing_saves(self):
        # MEDIUM-4: TMA-fullscreen скроллит main.scroll-area — helper обязан
        # снимать/восстанавливать и его.
        assert "querySelector('.scroll-area')" in JS
        # kv-editor save и resetChatOverride (обычная + 409-ветка) обёрнуты.
        assert "this.root._preserveScroll(this.root.loadConfig)" in JS
        assert JS.count("_preserveScroll(this.loadConfig)") >= 6


class TestDescriptions:
    def _params(self):
        from services import param_catalog as pc
        return [s for s in pc.REGISTRY.values() if s.category is not None]

    def test_no_forbidden_jargon(self):
        # MEDIUM-3: и title_ru, и description (spec §4.3).
        from services import param_catalog as pc
        def bad(text: str) -> list:
            low = (text or "").lower()
            return [f for f in FORBIDDEN if f in low]
        for g in pc.GROUPS:
            assert not bad(g.title_ru), (g.id, g.title_ru)
            assert not bad(g.description), (g.id, g.description)
        for spec in self._params():
            assert not bad(spec.title_ru), (spec.pg_key, spec.title_ru)
            assert not bad(spec.description), (spec.pg_key, spec.description)

    def test_no_ai_template_pattern(self):
        # HIGH-2: запрещён шаблон «Включает… Выключено — …» (spec §4.2.3/§4.2.4).
        from services import param_catalog as pc
        pattern = re.compile(r"включ\w*.*выключ", re.IGNORECASE | re.DOTALL)
        for spec in self._params():
            assert not pattern.search(spec.description or ""), (
                spec.pg_key, spec.description)

    def test_descriptions_nonempty(self):
        from services import param_catalog as pc
        for g in pc.GROUPS:
            assert g.description.strip(), g.id
            assert g.title_ru.strip(), g.id
        for spec in self._params():
            assert spec.description.strip(), spec.pg_key
            assert spec.title_ru.strip(), spec.pg_key


class TestHeavyAndBudgetMoves:
    def test_heavy_features_removed(self):
        assert "Тяжёлые фичи" not in HTML
        assert "optInCount" not in JS
        assert "whoCanToggle" not in JS

    def test_budget_moved_to_oversight(self):
        assert "Бюджет фона (день)" in HTML
        assert "Сегодня расхода ещё не было" in HTML
        # loadBudgetInfo вызывается из loadOversight, но НЕ из loadModules.
        ov = JS[JS.index("loadOversight: async function"):][:700]
        assert "loadBudgetInfo()" in ov
        mod = JS[JS.index("loadModules: async function"):]
        mod = mod[:mod.index("toggleGate:")]
        assert "loadBudgetInfo" not in mod


class TestKeyAvailabilityBlock:
    def test_one_block_four_groups(self):
        assert "Доступность ключей" in HTML
        assert "llmGroups" in JS
        assert "История доступности ключей" in HTML   # старый заголовок переименован

    def test_real_health_backend(self):
        assert "probe_openai" in PROBE
        assert "_ping_provider" in STATUS
        assert "GROUP_LLM" in STATUS and "GROUP_EMB" in STATUS
        assert "emb_main" in STATUS and "video_openrouter" in STATUS
        # CRITICAL-1: STT-проб идёт на /audio/transcriptions, а не chat.
        assert "audio/transcriptions" in PROBE
        assert '"groq", "stt"' in STATUS       # stt_groq kind="stt"
        assert "POST /audio/transcriptions" in PROBE

    def test_no_hardcoded_provider_names(self):
        start = HTML.index("Доступность ключей")
        block = HTML[start:start + 2500]
        for bad in ("deepseek", "deepseek_fallback"):
            assert bad not in block


class TestProviderForm:
    def test_display_name_first_field(self):
        for block in ("direct_main", "direct_fallback", "transcribe_groq",
                      "transcribe_openrouter", "video_summary_openrouter",
                      "embeddings"):
            i = JS.index("id: '%s'" % block)
            chunk = JS[i:JS.index("] }", i)]
            first = chunk.index("key: 'models.")
            assert "display_name" in chunk[first:first + 60], block

    def test_form_width_constrained(self):
        # UPD3/T-1935: «ИИ» → единый grid-контейнер prov-grid; max-w-3xl снят.
        assert "prov-grid" in HTML
        assert "max-w-3xl mx-auto w-full" not in HTML


class TestGradient109:
    def test_faster_gradient(self):
        # §10/F2 (T-2544/T-2545): --grad-speed 60–90 c; --grad-d без оранжевого.
        assert "--grad-speed:75s" in HTML
        assert "var(--grad-d)" in HTML
        # reduced-motion/contrast сохранены
        assert "prefers-reduced-motion" in HTML
        assert "prefers-contrast" in HTML


class TestCatalog109:
    def test_counts(self):
        import dataclasses
        from config.settings import Settings
        from services import param_catalog as pc
        # 436 = 435 + 1 env-only BETTERSTACK_HOST (ADR-1018-1 D3).
        # 10.19 (F3/ADR-1019-3 D3, UPD3 п.5): +1 REGISTRY/Settings,
        # +2 GROUPS, +2 mapped, +1 TAB_RULES → 437/92/90/20/407.
        # 10.23 (F5/ADR-1023-5 D5): +5/+3/+3 → 446/95/93/20/416.
        # 10.24 (F21/ADR-1024-22 D8): +1/+1/+1 → 459/98/96/20/418.
        # v6.3 B01 (W1-CHAT-INTEL): +10 REGISTRY (INITIATIVE_*), GROUPS/
        # _TAB_BY_GROUP/TAB_RULES/Settings без роста → 571/120/118/23/454.
        # MODEL-ROUTING-UX-01 §0.3: +6 REGISTRY (service primary/reserve
        # base_url/model_name + 2 keys), +1 GROUPS/_TAB_BY_GROUP
        # (models_service) → 674/122/120/23/477; LP-12-B +2 flags/+1 group →
        # 692/123/121/23/478; EPIC-SHOP-01 +16 / shop enablement +3 →
        # 695/123/121/23/478.
        assert len(pc.REGISTRY) == pc.EXPECTED_REGISTRY_SIZE
        assert len(pc.GROUPS) == 123
        assert len(pc._TAB_BY_GROUP) == 121
        assert len(pc.TAB_RULES) == 23
        assert len({f.name for f in dataclasses.fields(Settings)}) == 478  # CFG-06 v2 (5af56d8b): +3 поля фактчек-конвейера, пересанкционировано 20.10 ; MENU-01 (f8f11a01): +3 MINI_APP_* (deep-link mode/registration confirmed/short name, env-only) -> 471
