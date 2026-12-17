"""Epic 85 (T-636) — тесты каталога-реестра параметров (84.12.2).

DoD: полнота (каждое поле Settings покрыто), категории каноничны,
секретность (все keys + прокси → secret), инфраструктура исключена
(category=None), prompts — PG-only код-каноны (резолвятся через importlib),
ключи dotted {category}.{snake}.
"""
import dataclasses
import importlib
from pathlib import Path

import pytest

from config.settings import Settings
from services import param_catalog as pc
from services.param_catalog import (
    CATEGORIES,
    GROUPS,
    ParamSpec,
    REGISTRY,
    iter_migratable,
    iter_pg_only,
)

ROOT = Path(__file__).resolve().parents[1]


class TestCompleteness:
    """DoD T-636: каждый dataclass-поле Settings покрыто ровно одной записью."""

    # ASAP-3.1 (ADR-1028-3, санкция spec 10.1): env-only ClassVar,
    # каталогизированные ОСОЗНАННО (settings-поле без dataclass-поля).
    # Coverage-аудит dataclass-полей их «лишними» не считает.
    # ASAP 4.4 (T-4880): + EMBEDDING_QUOTA_GROUP_LABELS (hot
    # keys.embedding_quota_group_labels — owner-настройка quota-групп).
    # ASAP 7 (F3, §3.2): +9 ClassVar Intent-блока (MCA_INTENT_*) — каталоговые
    # product-оси flags_intent/limits_intent с pg_id-ренеймом
    # (flags.initiative_enabled…); ClassVar остаются env-осью AND-гейта.
    # ASAP 7 (F4, §3.2): +13 ClassVar (stories/episodes ×6, character ×7) —
    # product-оси flags_stories/flags_character (flags.stories_vitrina_enabled…);
    # ClassVar остаются env-осью AND-гейта.
    _CLASSVAR_CATALOGUED = frozenset({"CHAT_MODEL_CONTEXT_WINDOW",
                                      "EMBEDDING_QUOTA_GROUP_LABELS",
                                      "MCA_INTENTS_ENABLED",
                                      "MCA_INTENT_HEARTBEAT_ENABLED",
                                      "MCA_INTENT_DECISION_ENABLED",
                                      "MCA_SEND_RECHECK_ENABLED",
                                      "MCA_INTENT_HEARTBEAT_BATCH_MAX",
                                      "MCA_INTENT_MAX_ATTEMPTS",
                                      "MCA_INTENT_CANDIDATES_MAX",
                                      "MCA_INTENT_RETENTION_DAYS",
                                      "MCA_INTENT_DEFER_BACKOFF_SECONDS",
                                      "MCA_STORIES_VITRINA_ENABLED",
                                      "MCA_STORIES_MANAGE_ENABLED",
                                      "MCA_EPISODES_ENABLED",
                                      "MCA_EPISODES_COMPILER_FACADE_ENABLED",
                                      "MCA_EPISODES_CONTINUATION_ENABLED",
                                      "MCA_EPISODES_BACKFILL_ENABLED",
                                      "MCA_SELF_MODEL_ENABLED",
                                      "MCA_TRAIT_RULES_ENABLED",
                                      "MCA_LEGACY_TRAITS_MIGRATION_ENABLED",
                                      "MCA_CHARACTER_LAYERS_ENABLED",
                                      "MCA_CHARACTER_SPEECH_ENABLED",
                                      "MCA_STYLE_SCOPE_ENABLED",
                                      "MCA_POSTPROCESS_FORM_GUARD_ENABLED",
                                      # v6.3 B01 (W1-CHAT-INTEL): env-ось
                                      # observer'а инициативы; product-оси —
                                      # каталоговые pg-ключи initiative.*
                                      # (generic-резолв, initiative_observer).
                                      "INITIATIVE_OBSERVER_ENABLED",
                                      "INITIATIVE_ENABLED",
                                      "INITIATIVE_FREQUENCY_PROFILE",
                                      "INITIATIVE_MIN_GAP_SECONDS",
                                      "INITIATIVE_MAX_REPLIES_PER_DAY",
                                      "INITIATIVE_DAY_WINDOW_SECONDS",
                                      "INITIATIVE_MAX_REPLIES_PER_TOPIC",
                                      "INITIATIVE_EVAL_MIN_MESSAGES",
                                      "INITIATIVE_EVAL_MIN_INTERVAL_SECONDS",
                                      "INITIATIVE_EVAL_LLM_BUDGET_PER_DAY"})
    # EVOL-031 (30.10.2026): 5 полей снятого Exact Match Cache / direct_dedup
    # СОЗНАТЕЛЬНО оставлены в Settings как no-op (аддитивно, без каталога):
    # код их не читает, replay готовых ответов через них невозможен
    # (settings.py, W1-отчёт w1-evol031.md §2). Санкционированное
    # исключение из покрытия — прецедент _CLASSVAR_CATALOGUED.
    _EVOL031_RETIRED_NOOP = frozenset({
        "SMART_CACHE_ENABLED", "SMART_CACHE_TTL_SECONDS",
        "SMART_CACHE_MAX_ROWS", "CHAT_DEDUP_ENABLED",
        "CHAT_DEDUP_TTL_SECONDS"})
    # EVOL-032 §4.3 (31.10.2026, полоса видео 9dc6fba9): TTL/окно соседства
    # VideoIntent — «через общую конфигурацию, не множество скрытых констант».
    # Это env-уровень: именованные Settings-поля с env-именами + hot-хук
    # `limits.video_intent_*` в services/video_intent.py (pending_ttl_seconds /
    # window_messages / window_max_age_seconds). Каталог описывает per-chat
    # параметры с UI-осью — здесь такой оси нет, поэтому записей в REGISTRY
    # нет. Осознанное исключение из покрытия (прецедент _CLASSVAR_CATALOGUED /
    # _EVOL031_RETIRED_NOOP), НЕ ослабление полноты: набор закрыт пином
    # test_env_only_shared_config_pinned — новое поле сюда «молча» не попадёт.
    _ENV_ONLY_SHARED_CONFIG = frozenset({
        "VIDEO_INTENT_PENDING_TTL_SECONDS",
        "VIDEO_INTENT_WINDOW_MESSAGES",
        "VIDEO_INTENT_WINDOW_MAX_AGE_SECONDS"})

    # MENU-01 (f8f11a01, «guarded Telegram group deep links»): три env-only
    # поля Mini App — deployment-идентичность бота/приложения, а не
    # per-chat ось: MINI_APP_DEEP_LINK_MODE (режим deep-link),
    # MINI_APP_REGISTRATION_CONFIRMED (подтверждённая регистрация Main Mini
    # App) и MINI_APP_SHORT_NAME (короткое имя). Реестр их не описывает
    # (UI-оси нет), читает их handlers/menu.py. Осознанное исключение из
    # покрытия (прецедент _CLASSVAR_CATALOGUED / _EVOL031_RETIRED_NOOP /
    # _ENV_ONLY_SHARED_CONFIG) — НЕ ослабление полноты: набор закрыт пином
    # test_menu01_env_only_pinned.
    _MENU01_ENV_ONLY = frozenset({
        "MINI_APP_DEEP_LINK_MODE",
        "MINI_APP_REGISTRATION_CONFIRMED",
        "MINI_APP_SHORT_NAME"})

    # LLM-BUDGET-BASIS-01 (review B1): интерактивный предел разбора модерации —
    # env-уровень, а не per-chat ось: общий для всех чатов UX-таймаут одного
    # интерактивного вызова. Читается модулем-владельцем из Settings; попытки,
    # backoff и общий бюджет остаются за транспортной политикой.
    _SHOP_INTERACTIVE_ENV_ONLY = frozenset({
        "SHOP_MODERATION_INTENT_DEADLINE_SECONDS"})

    def test_every_settings_field_covered(self):
        missing, extra = pc.settings_field_coverage()
        missing = missing - self._EVOL031_RETIRED_NOOP \
            - self._ENV_ONLY_SHARED_CONFIG - self._MENU01_ENV_ONLY \
            - self._SHOP_INTERACTIVE_ENV_ONLY
        assert missing == set(), f"не покрыты: {sorted(missing)}"
        extra = extra - self._CLASSVAR_CATALOGUED
        assert extra == set(), f"лишние записи: {sorted(extra)}"

    def test_shop_interactive_deadline_env_only_pinned(self):
        """B1: один именованный interactive-таймаут, не скрытая константа."""
        names = self._SHOP_INTERACTIVE_ENV_ONLY
        assert names == {"SHOP_MODERATION_INTENT_DEADLINE_SECONDS"}
        fields = {f.name for f in dataclasses.fields(Settings)}
        assert names <= fields, f"нет в Settings: {sorted(names - fields)}"
        catalogued = {s.settings_field for s in REGISTRY.values()
                      if s.settings_field}
        assert not (names & catalogued), \
            f"уже в каталоге: {sorted(names & catalogued)}"
        owner = (ROOT / "services" / "shop_moderation_intent.py").read_text(
            encoding="utf-8")
        for name in names:
            assert f"settings.{name}" in owner, name

    def test_menu01_env_only_pinned(self):
        """MENU-01: env-only поля Mini App — ровно три (f8f11a01).

        Пин держит состав набора и его смысл: каждое поле существует в
        Settings, отсутствует в каталоге (иначе это уже per-chat параметр)
        и читается модулем-владельцем (handlers/menu.py).
        """
        names = self._MENU01_ENV_ONLY
        assert names == {"MINI_APP_DEEP_LINK_MODE",
                         "MINI_APP_REGISTRATION_CONFIRMED",
                         "MINI_APP_SHORT_NAME"}
        fields = {f.name for f in dataclasses.fields(Settings)}
        assert names <= fields, f"нет в Settings: {sorted(names - fields)}"
        catalogued = {s.settings_field for s in REGISTRY.values()
                      if s.settings_field}
        assert not (names & catalogued), \
            f"уже в каталоге: {sorted(names & catalogued)}"
        owner = (ROOT / "handlers" / "menu.py").read_text(encoding="utf-8")
        for name in names:
            # модуль читает их из общего Settings-объекта (env-only слой)
            assert f'getattr(settings_obj, "{name}"' in owner, name

    def test_env_only_shared_config_pinned(self):
        """EVOL-032 §4.3: env-only общая конфигурация — ровно три поля.

        Пин держит и состав набора, и его смысл: каждое поле обязано быть
        реальным полем Settings, отсутствовать в каталоге (иначе это уже
        per-chat параметр) и читаться модулем-владельцем из Settings, то есть
        оставаться общей конфигурацией, а не скрытой константой.
        """
        names = self._ENV_ONLY_SHARED_CONFIG
        assert names == {"VIDEO_INTENT_PENDING_TTL_SECONDS",
                         "VIDEO_INTENT_WINDOW_MESSAGES",
                         "VIDEO_INTENT_WINDOW_MAX_AGE_SECONDS"}
        fields = {f.name for f in dataclasses.fields(Settings)}
        assert names <= fields, f"нет в Settings: {sorted(names - fields)}"
        catalogued = {s.settings_field for s in REGISTRY.values()
                      if s.settings_field}
        assert not (names & catalogued), \
            f"уже в каталоге: {sorted(names & catalogued)}"
        owner = (ROOT / "services" / "video_intent.py").read_text(
            encoding="utf-8")
        for name in names:
            assert f"settings.{name}" in owner, name

    def test_settings_field_count(self):
        fields = {f.name for f in dataclasses.fields(Settings)}
        # 271: 265 + 5 (embed-фоллбэк EMBEDDING_FALLBACK_* — раунд 5) +
        # 1 (EMBEDDING_FALLBACK_API_KEY_2 — каскад ключей, задача 1) +
        # 11 (раунд 7, T-776: LORE_* — лор чатов, spec §3.11) +
        # 6 (раунд 8, T-793/T-798/T-801/T-803: контекст-слой, spec §3.G2) +
        # 6 (раунд 8, T-804/T-805/T-808/T-810: уровни L2, дедуп RAG,
        #   purge-гейты, LLM-реранк, spec §3.G2) + 15 (раунд 9, T-816/T-817:
        #   RELATIONS_* — отношения, spec §3.6.4) + 14 (раунд 9, T-824/T-825:
        #   DREAM_* — «сон», spec §3.6.4, категория memory) + 17 (раунд 9,
        #   T-826/T-827: NOSTALGIA_* — ностальгия A/B, spec §3.6.4,
        #   категория memory) + 2 (раунд N, T-839: SMARTMODULE_CONCURRENCY_*
        #   — параллельность smart module, группа limits_chat) + 7 (раунд 9,
        #   фикс-раунд: DIG_ENABLED/DIG_PRE_GATE_ENABLED + 5 limits.dig_* —
        #   dig_into_lore, spec §3.6.4) + 9 (раунд 10, F-7 §5.2/F-10 §5.2:
        #   WORKER_BUDGET_TZ, CHAT_GLOBAL_KEY_BUDGET_TOKENS/REQUESTS,
        #   WORKER_DAILY_LLM_CALLS/TOKENS_GLOBAL, _PER_CHAT,
        #   WORKER_PRIORITY_ORDER, WORKER_BUDGET_JITTER_MINUTES)
        #   + PERMSOC_ENABLED (раунд 10, F-9 §3, мастер-тумблер PERMsoc)
        #   + SLAVIK_ENABLED (раунд 10.9, ADR-109-4) + 7 (*_DISPLAY_NAME,
        #   ADR-109-1) = 372
        #   + раунд 10.12 (ADR-1012-1): +5 — EMBEDDING_BASE_URL, EMBEDDING_API_KEY,
        #   OPENROUTER_TRANSCRIBE_DISPLAY_NAME, KOSTIK_REPLIES, KOSTIK_ENABLED
        #   = 377
        #   + раунд 10.13 (F1 cognition-4d-memory, spec §7): +1 —
        #   RAG_STALE_AFTER_DAYS (limits.rag_stale_after_days) = 378
        #   + F2 (cognition-belief-decay, spec §7): +6 — BELIEF_DECAY_ENABLED,
        #   BELIEF_INACTIVITY_DAYS, BELIEF_DECAY_PER_MONTH,
        #   BELIEF_ARCHIVE_THRESHOLD, BELIEF_RESONANCE_PENALTY,
        #   BELIEF_RESONANCE_THRESHOLD = 384
        #   + F3 (cognition-deep-sleep, spec §7): +6 — DEEP_SLEEP_ENABLED,
        #   DEEP_SLEEP_TRIGGER, DEEP_SLEEP_HOUR, DEEP_SLEEP_TOP_K,
        #   DEEP_SLEEP_MAX_PARADIGMS_PER_RUN, DEEP_SLEEP_TOKENS_PER_DAY = 390
        #   + F8 (cognition-irony-dossier, spec §8): +1 —
        #   IRONY_FILTER_ENABLED (flags.irony_filter_enabled) = 391
        #   + F4 (cognition-llm-providers, spec §6): +8 —
        #   INTEL_HISTORY_BASE_URL/MODEL_NAME/DISPLAY_NAME/API_KEY,
        #   INTEL_BG_BASE_URL/MODEL_NAME/DISPLAY_NAME/API_KEY = 399
        #   + F1 (anti-echo-self-reply-round1014, spec §5): +2 —
        #   GRAPH_FACT_WEIGHT_BOT, BOT_SELF_AWARENESS_ENABLED = 401
        #   + F2 (persona-storage-core-round1014, spec §2.4): +1 —
        #   PERSONA_ENABLED = 402 (PERSONA_TRAITS_MAX/PERSONA_TRAIT_MAX_CHARS
        #   — ClassVar, в dataclass.fields не входят).
        #   + F8 (self-reflection-llm-provider-round1014, spec §2.1): +4 —
        #   INTEL_REFLECTION_BASE_URL/MODEL_NAME/DISPLAY_NAME/API_KEY = 406.
        #   + F3 (budget-settings-section, 10.19/ADR-1019-3 D3): +1 —
        #   IMPORT_HISTORY_RETENTION_DAYS (limits_memory, sentinel retention
        #   0=вечно) = 407. CHAT_CONTEXT_UNLIMITED_CEILING_TOKENS — ClassVar
        #   (F4 infra, в dataclass.fields не входит).
        #   + C (lore-compiler-round1020, БЛОК 1/О3): +1 —
        #   LORE_COMPILER_ENABLED (flags_module_direct, default ON) = 409.
        #   + раунд 10.23 (F5/ADR-1023-5 D5): +5 — IMAGE_BASE_URL,
        #   IMAGE_MODEL, IMAGE_GET_MODE, IMAGE_API_KEY,
        #   IMAGE_GENERATION_MODULE_ENABLED = 416.
        #   + раунд 10.24 (F7/ADR-1024-3 D1): +1 — ANTICLICHE_MAX_PATTERNS
        #   (limits.anticliche_max_patterns, default 200) = 417.
        #   + раунд 10.24 (F21/ADR-1024-22 D8): +1 — BUDGETS_ENABLED
        #   (flags.budgets_enabled, default True) = 418.
        #   + раунд 10.26 (A5/ADR-1026-17 D4): +1 — IMAGE_DAILY_LIMIT
        #   (limits.image_daily_limit, default 60) = 427.
        #   ANTICLICHE_FIRST_RUN_DELAY_MINUTES — ClassVar (env-only, в
        #   dataclass.fields не входит).
        #   + ASAP-3 (round 1028, ADR-1028-2 D8/D10, санкция spec §6): +1 —
        #   CHAT_AUTONOMOUS_REPLY_ENABLED (flags.chat_autonomous_reply_enabled,
        #   per-chat, default ON) = 423. Второй новый каталог-ключ
        #   flags.chat_silent_ack_enabled — PG-only (settings_field=None);
        #   env-рубильники DIRECT_CONTEXT_COMPOSER_ENABLED /
        #   DIRECT_SILENT_ACK_ENABLED / CHAT_BOT_REPLIED_RECENTLY_SECONDS /
        #   CHAT_UNKNOWN_MODEL_WINDOW / CHAT_EPISODE_* /
        #   CHAT_FRESH_TAIL_MIN_MESSAGES / CHAT_MIDDLE_MAX_MESSAGES /
        #   CHAT_THREAD_WALK_MAX — ClassVar (env-only, Δ каталога = 0).
        #   ASAP-3.1 (ADR-1028-3, санкция spec 10.1): ЧАСТНОЕ ИСКЛЮЧЕНИЕ —
        #   CHAT_MODEL_CONTEXT_WINDOW каталогизирован (первая каталогизация
        #   ClassVar; models.chat_context_window_override; Settings 423→424).
        #   EXTRA (round1028, ADR-1028-4 D3/D11, санкция spec §13): +3 non-secret
        #   Settings-поля (IMAGE_STYLE_BASE_URL/IMAGE_STYLE_MODEL/IMAGE_STYLE_
        #   API_KEY — секрет) → 424→426 (секрет-поле не входит в не-secret
        #   срез `fields`; фактически +2 non-secret → 426).
        #   COVER_STYLES_ENABLED — env-only ClassVar (Δ каталога = 0).
        #   MCA-10a (ADR-1028-14 D8/D12, санкция §13.2): +13 instance-полей
        #   (memory.random_* ×4 + keys.random_quantum_* ×9) → 426→439.
        #   MCA-20 (ADR-1028-20 D13, round 10.44): +4 instance-поля
        #   TEMPORAL_* (группа temporal_factcheck) → 439→454 (ClassVar-KS
        #   не в счёте).
        #   P0-FACTCHECK §6.3 (FC-06C, 28.10.2026): −2 instance-поля
        #   TEMPORAL_FRESHNESS_* (кеш готовых вердиктов удалён W1) → 465.
        #   EVOL-032 §4.3 (31.10.2026, полоса видео 9dc6fba9): +3 instance-поля
        #   VIDEO_INTENT_* (TTL pending-намерения, размер окна соседства, макс.
        #   возраст соседнего медиа) → 468. Каталога не касаются — см.
        #   _ENV_ONLY_SHARED_CONFIG выше (env-уровень, не per-chat ось).
        # EPIC-SHOP-01: +1 SHOP_PAYLOAD_SECRET (env-only, secret) -> 478.
        # LLM-BUDGET-BASIS-01 review B1: +1 instance-поле
        # SHOP_MODERATION_INTENT_DEADLINE_SECONDS (env-only interactive
        # UX-таймаут; вне каталога, см. _SHOP_INTERACTIVE_ENV_ONLY) -> 479.
        # SHOP-UNIVERSAL-PARAMS-01: +1 SLAVIK_CATCHALL_ENABLED
        # (flags.slavik_catchall_enabled, per-chat) -> 480.
        # NOSTALGIA-OUTPUT-TRUNCATION-01: −1 NOSTALGIA_MAX_SEND_CHARS
        # (механическое обрезание реплики удалено из Settings/каталога) -> 479.
        assert len(fields) == 479
        covered = {s.settings_field for s in REGISTRY.values() if s.settings_field}
        # EVOL-031: 5 no-op полей снятого кеша — сознательно вне каталога.
        # EVOL-032 §4.3: 3 env-only поля общей конфигурации VideoIntent — тоже
        # сознательно вне каталога (per-chat оси нет).
        # MENU-01 (f8f11a01): 3 env-only поля Mini App — там же.
        assert covered - TestCompleteness._CLASSVAR_CATALOGUED == \
            fields - TestCompleteness._EVOL031_RETIRED_NOOP \
            - TestCompleteness._ENV_ONLY_SHARED_CONFIG \
            - TestCompleteness._MENU01_ENV_ONLY \
            - TestCompleteness._SHOP_INTERACTIVE_ENV_ONLY

    def test_categories_canonical(self):
        for spec in REGISTRY.values():
            assert spec.category in (None, *pc.CATEGORIES)

    def test_pg_keys_dotted_and_unique(self):
        keys = [s.pg_key for s in REGISTRY.values()]
        assert len(keys) == len(set(keys))
        # v6.3 B01 (W1-CHAT-INTEL): product-ключи резолва инициативы живут
        # в собственном namespace `initiative.*` (инициатива читает их через
        # chat_params/hot по этим строкам — B01-снапшот 37423-EOF), при
        # категориях flags/limits. Осознанное ns-исключение, прецедент
        # названия-осей §3.3 (effective = env AND product).
        # EPIC-SHOP-01: контракт ТЗ фиксирует ключи `shop.products.*` при
        # категории limits (доступность/цены одного домена магазина).
        # SHOP-CHAT-CONFIG-CORE-01 keys below are enumerated EXACTLY: a new
        # namespace/key must be added here deliberately, not silently covered
        # by a broad prefix.
        NS_EXCEPTIONS = ("initiative.", "shop.products.")
        # QRNG P3 (17.11.2026, arch D4): ровно три глобальных ключа селектора
        # источника живут в namespace `random.*` при категории memory. Не
        # префикс: новый `random.*`-ключ обязан быть явно добавлен сюда.
        NS_KEY_EXCEPTIONS = {
            "random.primary_provider",
            "random.fallback_order",
            "random.fallback_enabled",
            # QRNG P5: лимиты IBM job'ов — осознанный namespace random.ibm.*
            # при категории memory (как селектор P3).
            "random.ibm.http_timeout_seconds",
            "random.ibm.poll_interval_seconds",
            "random.ibm.job_max_age_seconds",
            "random.ibm.max_inflight",
            "random.ibm.max_jobs_per_day",
            "random.ibm.max_qpu_seconds_per_day",
        }
        # SHOP-CHAT-CONFIG-CORE-01: action/auction/vote/image keys live in
        # their own namespace while category is limits. Exact keys, not
        # prefixes (matches the registry, so a new key fails this test until
        # the catalog entry is deliberately reviewed).
        NS_KEY_EXCEPTIONS |= {
            "billing.image_pack_price_xtr",
            "billing.image_paid_pack_size",
            "billing.image_resume_pending_request",
            "billing.image_stars_enabled",
            "shop.auction.enabled",
            "shop.auction.factor_millis",
            "shop.auction.moderation_actions",
            "shop.auction.products",
            "shop.payment_mode",
            "shop.moderation.actions.delete_message.enabled",
            "shop.moderation.actions.delete_message.price_xtr",
            "shop.moderation.actions.delete_message.pricing_mode",
            "shop.moderation.actions.delete_message.tiers",
            "shop.moderation.actions.delete_new_messages.enabled",
            "shop.moderation.actions.delete_new_messages.price_xtr",
            "shop.moderation.actions.delete_new_messages.pricing_mode",
            "shop.moderation.actions.delete_new_messages.tiers",
            "shop.moderation.actions.kick.enabled",
            "shop.moderation.actions.kick.price_xtr",
            "shop.moderation.actions.kick.pricing_mode",
            "shop.moderation.actions.kick.tiers",
            "shop.moderation.actions.media_allow.enabled",
            "shop.moderation.actions.media_allow.price_xtr",
            "shop.moderation.actions.media_allow.pricing_mode",
            "shop.moderation.actions.media_allow.tiers",
            "shop.moderation.actions.media_restrict.enabled",
            "shop.moderation.actions.media_restrict.price_xtr",
            "shop.moderation.actions.media_restrict.pricing_mode",
            "shop.moderation.actions.media_restrict.tiers",
            "shop.moderation.actions.mute.enabled",
            "shop.moderation.actions.mute.price_xtr",
            "shop.moderation.actions.mute.pricing_mode",
            "shop.moderation.actions.mute.tiers",
            "shop.moderation.actions.permanent_ban.enabled",
            "shop.moderation.actions.permanent_ban.price_xtr",
            "shop.moderation.actions.permanent_ban.pricing_mode",
            "shop.moderation.actions.permanent_ban.tiers",
            "shop.moderation.actions.temp_ban.enabled",
            "shop.moderation.actions.temp_ban.price_xtr",
            "shop.moderation.actions.temp_ban.pricing_mode",
            "shop.moderation.actions.temp_ban.tiers",
            "shop.moderation.actions.unban.enabled",
            "shop.moderation.actions.unban.price_xtr",
            "shop.moderation.actions.unban.pricing_mode",
            "shop.moderation.actions.unban.tiers",
            "shop.moderation.actions.unmute.enabled",
            "shop.moderation.actions.unmute.price_xtr",
            "shop.moderation.actions.unmute.pricing_mode",
            "shop.moderation.actions.unmute.tiers",
            "shop.votes.adaptive_quorum",
            "shop.votes.microgroup_owner_confirmation",
            "shop.votes.poll_seconds",
            "shop.votes.quorum",
            "shop.votes.session_ttl_seconds",
            "shop.votes.timers",
        }
        for spec in REGISTRY.values():
            if spec.category is None:
                continue
            assert spec.pg_key.count(".") >= 1
            assert (spec.pg_key.startswith(spec.category + ".")
                    or spec.pg_key.startswith(NS_EXCEPTIONS)
                    or spec.pg_key.startswith(
                        "shop.moderation.actions.")
                    or spec.pg_key in NS_KEY_EXCEPTIONS)

    def test_titles_and_types(self):
        for spec in REGISTRY.values():
            assert spec.title_ru
            assert spec.type in ("str", "int", "float", "bool", "json")


class TestInfraExcluded:
    """84.12.1: infra остаётся в .env — category=None, НЕ мигрируется."""

    INFRA_FIELDS = {
        "API_TOKEN", "DB_PATH", "MEDIA_BASE", "COBALT_API_URL",
        "LOCAL_BOT_API_URL", "TELEGRAM_API_FILES_DIR", "DOWNLOAD_DIR",
        "INFO_TEXT_FILE", "CHECKUP_LOG_WINDOW_LINES", "CHECKUP_LOG_UNIT",
        # embed-фоллбэк (раунд 5): тайминги остаются infra (.env).
        # 10.11 (ADR-1011-2): BASE_URL/MODEL/API_KEY/API_KEY_2 переведены в
        # first-class каталог (models/keys) — здесь их больше нет.
        "EMBEDDING_FALLBACK_TIMEOUT_SECONDS",
        "EMBEDDING_FALLBACK_MAX_RETRIES",
        # env-only
        "POSTGRES_DSN", "POSTGRES_PASSWORD", "POSTGRES_DB", "POSTGRES_USER",
        "WEB_PORT", "LOG_RING_MAX_ENTRIES", "UPTIME_EVENTS_RETENTION_HOURS",
        "SENTRY_DSN", "LOGTAIL_SOURCE_TOKEN", "TELEGRAM_API_ID",
        "TELEGRAM_API_HASH", "COBALT_HTTP_PROXY",
        # 10.18 (F1, ADR-1018-1 D3): US ingest host BetterStack (env-only)
        "BETTERSTACK_HOST",
    }

    def test_infra_category_none(self):
        for field in self.INFRA_FIELDS:
            spec = pc.get(field)
            assert spec is not None, field
            assert spec.category is None, field

    def test_infra_not_migratable(self):
        for spec in REGISTRY.values():
            if spec.category is None:
                assert not spec.migratable
                assert spec not in iter_migratable()

    def test_env_only_infra_present(self):
        for field in ("POSTGRES_DSN", "WEB_PORT", "LOG_RING_MAX_ENTRIES",
                      "UPTIME_EVENTS_RETENTION_HOURS", "BETTERSTACK_HOST"):
            spec = pc.get(field)
            assert spec is not None
            assert spec.settings_field is None or spec.env_name == field

    def test_betterstack_host_env_only_not_secret(self):
        """F1 (ADR-1018-1 D3): хост BetterStack — env-only, не секрет."""
        spec = pc.get("BETTERSTACK_HOST")
        assert spec is not None
        assert spec.category is None
        assert spec.settings_field is None
        assert spec.secret is False


class TestSecrets:
    """DoD T-636: все keys-секреты и прокси → secret:true (R17)."""

    SECRET_KEYS = {
        "LLM_API_KEY", "LLM_FALLBACK_API_KEY", "TAVILY_API_KEY", "EXA_API_KEY",
        "GROQ_API_KEY", "OPENROUTER_API_KEY",
        "YOUTUBE_TRANSCRIPT_PROXY_URL", "YOUTUBE_TRANSCRIPT_PROXY_USERNAME",
        "YOUTUBE_TRANSCRIPT_PROXY_PASSWORD", "YOUTUBE_COOKIES_FILE",
        "API_TOKEN", "POSTGRES_DSN", "POSTGRES_PASSWORD", "SENTRY_DSN",
        "LOGTAIL_SOURCE_TOKEN", "TELEGRAM_API_ID", "TELEGRAM_API_HASH",
        "COBALT_HTTP_PROXY",
        # embed-фоллбэк (раунд 5): ключ Google AI Studio — секрет (R17)
        "EMBEDDING_FALLBACK_API_KEY",
        # каскад ключей embed-фоллбэка (задача 1): второй ключ — тоже секрет
        "EMBEDDING_FALLBACK_API_KEY_2",
        # раунд 10.12 (OD-1): отдельный ключ primary-эмбеддингов — секрет
        "EMBEDDING_API_KEY",
    }

    def test_secret_flags(self):
        for field in self.SECRET_KEYS:
            spec = pc.get(field)
            assert spec is not None, field
            assert spec.secret is True, field

    def test_non_secret_catalog_values(self):
        for field in ("LLM_BASE_URL", "LLM_MODEL_NAME", "SUMMARY_ENABLED",
                      "SEARCH_MAX_SYMBOLS", "SLAVIK_USER_ID"):
            assert pc.get(field).secret is False

    def test_no_secrets_among_migratable_non_keys(self):
        for spec in iter_migratable():
            if spec.category == pc.CATEGORY_KEYS:
                continue
            assert not spec.secret, spec.pg_key


class TestPromptsContentPgOnly:
    """84.12.1: промпты — код-каноны (в .env их НЕТ) → PG-only сиды."""

    def test_prompts_are_pg_only_with_code_source(self):
        prompts = [s for s in REGISTRY.values()
                   if s.category == pc.CATEGORY_PROMPTS]
        # + prompts.youtube_video_system_prompt (04.09.2026);
        # + prompts.summary_cover_style (10.23 F6/ADR-1023-6) = 11;
        # + 10 ключей F8 (Stage-1/Stage-2 + режимы Вербализатора) = 21;
        # + prompts.summary_l1_clusterizer_system_prompt (10.26 S3) = 22;
        # + prompts.summary_l2_writer_system_prompt (10.26 S5/ADR-1026-7 D3) = 23;
        # + prompts.summary_cover_style_id (EXTRA round1028, ADR-1028-4 D3) = 24.
        # SOUL-1 mobile-prompts (2026-10-16): +1 — prompts.direct_l1_planner_
        # system_prompt (ключ читался рантаймом, записи каталога не имел) = 25.
        # EVOL §5 W5 review-fix B1 (31.10.2026): +1 — prompts.factcheck_
        # critique_directive (директива раздела «Критический разнос»; ключ
        # реестрового блока factcheck.critique.directive) = 26.
        # MEME-PIPELINE-REFactor-01 P2 (03.11.2026): +2 — prompts.meme_joke и
        # prompts.meme_image (промпты мем-пайплайна; блоки реестра
        # initiative.meme.* были объявлены код-канонами без pg_key) = 28.
        # SMART-EXECUTION-RELIABILITY-01 §S13 (14.11.2026): +1 —
        # prompts.factcheck_subject_system_prompt (предмет фактчека; блок
        # реестра factcheck.subject) = 29.
        assert len(prompts) == 29
        for spec in prompts:
            assert spec.settings_field is None
            assert spec.env_name is None
            assert spec.code_source is not None
            assert spec.pg_key.startswith("prompts.")

    def test_prompts_not_migratable(self):
        for spec in REGISTRY.values():
            if spec.category == pc.CATEGORY_PROMPTS:
                assert spec not in iter_migratable()

    def test_summary_cover_style_widget_textarea(self):
        """10.23 (F6/ADR-1023-6 §3.2): «Стиль обложки» — widget textarea."""
        spec = pc.get_by_pg_key("prompts.summary_cover_style")
        assert spec is not None
        assert spec.widget == "textarea"
        assert pc.resolve_progressive_level(spec) == "advanced"

    def test_code_sources_resolve(self):
        # EXTRA (ADR-1028-4 D3): prompts.summary_cover_style_id — «пусто = Без
        # дополнительного стиля»; его канон `SUMMARY_COVER_STYLE_ID_DEFAULT = ""`
        # пустой ОСОЗНАННО (это explicit selection, не промпт-текст).
        _empty_ok = {"SUMMARY_COVER_STYLE_ID_DEFAULT"}
        for spec in iter_pg_only():
            if spec.code_source is None:
                continue
            module_name, attr = spec.code_source.rsplit(".", 1)
            value = getattr(importlib.import_module(module_name), attr)
            # FCT-303 (28.11.2026): код-канон больше не только текст промпта —
            # ресурсные лимиты фактчека берут ЧИСЛОВОЙ заводской дефолт из
            # планировщика. Тип значения обязан совпадать с типом параметра.
            if spec.type in ("int", "float"):
                assert isinstance(value, (int, float)) and \
                    not isinstance(value, bool), spec.pg_key
                continue
            assert isinstance(value, str)
            if attr not in _empty_ok:
                assert value

    def test_content_key(self):
        spec = pc.get("content.info_how_it_works") or next(
            s for s in REGISTRY.values() if s.pg_key == "content.info_how_it_works")
        assert spec.category == pc.CATEGORY_CONTENT
        assert spec.settings_field is None

    def test_known_pg_keys(self):
        by_key = {s.pg_key: s for s in REGISTRY.values()}
        assert "limits.search_max_symbols" in by_key
        assert "keys.groq_api_key" in by_key
        assert "flags.summary_enabled" in by_key
        assert "models.llm_base_url" in by_key
        assert "reactions.admin_user_id" in by_key
        assert by_key["keys.groq_api_key"].secret


class TestGroups8424:
    """84.24 (02.09.2026): полнота групп и описаний (244 параметра категорий)."""

    def test_every_categorized_param_has_group_and_description(self):
        missing = [
            (s.pg_key, s.category)
            for s in REGISTRY.values()
            if s.category is not None
            and (not s.group or not s.description.strip())
        ]
        assert missing == []

    def test_group_ids_all_valid_and_prefixed(self):
        ids = {g.id for g in GROUPS}
        # Раунд 10.4 (B-1): flags.chat_context_budgets_enabled — рендер-группа
        # limits_chat_budgets (блок «Прямой чат: бюджеты токенов»; категория
        # и per_chat-семантика ключа НЕ меняются) — единственное исключение.
        # ASAP-2 round1027 (§13/контракт (j), ADR-1027-10 D11): ключи
        # keys.summary_l1_api_key / keys.summary_l2_api_key рендерятся в
        # СЕКЦИИ Hybrid группой models_summary_hybrid (модель+ключ одного
        # слота — одна карточка «Model/Provider»); категория keys и секция
        # HYBRID не меняются — санкционированное исключение префикса.
        NON_PREFIXED = {
            "flags.chat_context_budgets_enabled": "limits_chat_budgets",
            "keys.summary_l1_api_key": "models_summary_hybrid",
            "keys.summary_l2_api_key": "models_summary_hybrid",
            # ASAP 7 F2 (§1.6): keys-слот L1 Planner живёт в models-группе
            # слота (прецедент Hybrid: «Ключ» в одном доме с <Model/Provider>).
            "keys.direct_l1_api_key": "models_direct_l1",
        }
        for s in REGISTRY.values():
            if s.category is not None:
                assert s.group in ids, f"нет группы {s.group} для {s.pg_key}"
                if s.pg_key in NON_PREFIXED:
                    assert s.group == NON_PREFIXED[s.pg_key], s.pg_key
                else:
                    assert s.group.startswith(s.category + "_"), s.group

    def test_group_ids_unique(self):
        ids = [g.id for g in GROUPS]
        assert len(ids) == len(set(ids))

    def test_groups_cover_all_categories_and_count_63(self):
        # 61 (84.24.2 + задачи 1/2 от 2026-09-03) + models_video_summary +
        # reactions_word_reactions (эпик 04.09.2026) + keys_media/content_media
        # (раунд 3, T-687 — медиа-шара); имя актуализировано fix-раундом
        # 04.09 (m7): 61 → 63; фаза 2 (T-755): 63 → 64 (+ memory_infinite);
        # раунд 7 (T-776): 64 → 66 (+ limits_lore, flags_lore — лор чатов);
        # раунд 9 (T-816/T-817): 66 → 68 (+ limits_relations, flags_relations);
        # раунд 9 (T-824/T-825): 68 → 69 (+ memory_dream — «сон», spec §3.6.4);
        # раунд 9 (T-826/T-827): 69 → 70 (+ memory_nostalgia — «ностальгия»,
        # spec §3.6.4/Q11); раунд 10 (F-10 T-896): 70 → 71 (+ limits_worker —
        # бюджет фона, фикс R3); ре-дизайн 10.2 (BUG-3): 71 → 74
        # (+ flags_permsoc, reactions_permsoc, reactions_admin — «Функции
        # PERMsoc», spec §10 B)
        # ре-дизайн 10.5 (T-1139/T-1145): models +4 — осознанное исключение;
        # раунд 10.6 (T-1201/T-1180): +5 master-флагов; GROUPS 91.
        # раунд 10.9: reactions_persons удалена → GROUPS 90.
        # 10.19 (F3/ADR-1019-3 D2/D3): +2 — limits_chat_key, limits_chat_context
        # (санкция UPD3 п.5) → GROUPS 92.
        # 10.23 (F5/ADR-1023-5 D5): +3 — models_images, keys_images,
        # flags_module_images → GROUPS 95.
        # 10.24 (F7/ADR-1024-3 D1): +1 — limits_anticliche (группа лимита
        # клише, вкладка prompts) → GROUPS 97.
        # 10.24 (F21/ADR-1024-22 D8): +1 — flags_module_budgets (master-группа
        # бюджетов, вкладка mod_budgets) → GROUPS 98.
        # 10.26 (A5/ADR-1026-17 D9): +1 — limits_images (секция «Лимиты»,
        # вкладка mod_images) → GROUPS 101.
        # ASAP-2 round1027 (ADR-1027-10 D11): +5 — flags_summary_hybrid,
        # models_summary_hybrid, limits_summary_hybrid, flags_summary_legacy,
        # limits_summary_legacy (секции Hybrid/Legacy в mod_summary, §13)
        # → GROUPS 107. ASAP-2.1 (ADR-1028-1 D1, контракт i): -2 группы
        # префильтра (flags/limits_summary_filter) → GROUPS 105.
        # MCA-10a (ADR-1028-14 D8/D12, санкция §13.2): +2 группы
        # (memory_random на mod_sleep, keys_random на llm_providers)
        # → GROUPS 107.
        # ASAP 7 (F3, §3.2): +2 — flags_intent (mod_initiative),
        # limits_intent (mod_initiative) → GROUPS 115.
        # EVOL-031 (30.10.2026): −2 группы (smart_cache flags/limits) → 119.
        # LP-12-B: +1 группа flags_social_sources → 123.
        assert len(GROUPS) == 123
        categories_in_groups = {g.category for g in GROUPS}
        assert categories_in_groups == set(CATEGORIES)

    def test_orders_unique_within_category(self):
        """Единственные разрешённые совпадения (order) — из таблицы групп
        BUG-3 (spec §10 B): reactions_persons/reactions_admin (order 1) и
        flags_memory/flags_permsoc (order 3) — переезды групп без смещения
        соседей; остальные порядки — строго уникальны."""
        from collections import Counter
        dup = {k: v for k, v in Counter(
            (g.category, g.order) for g in GROUPS).items() if v > 1}
        assert dup == {}

    def test_group_fields_nonempty(self):
        for g in GROUPS:
            assert g.title_ru.strip()
            assert g.description.strip()
            assert g.order >= 1

    def test_groups_by_category_sorted_and_get_group(self):
        for cat in CATEGORIES:
            lst = pc.groups_by_category(cat)
            assert lst == sorted(lst, key=lambda g: g.order)
            if lst:
                assert pc.get_group(lst[0].id) is lst[0]
        assert pc.get_group("no_such_group") is None
        assert pc.group_order("no_such_group") == 999
        assert pc.group_order("limits_alan") == 1

    def test_group_counts_match_design(self):
        """84.24.2 + дельты (2026-09-03) + эпик 04.09.2026 (модели-видео,
        тумблеры реакций/мимикрии, видео-промпт) + bugfix 04.09.2026
        (limits +2: расшифровка нативных TG-видео) + раунд 3 (медиа-шара:
        keys +1 / limits +6 / content +2 — T-687) + раунд 4 (T-715:
        flags +1 / limits +1 — память-команды) + фаза 2 (T-755:
        memory +1 — бессрочное хранение) + раунд 7 (T-776: limits +8 /
        flags +3 — лор чатов, spec §3.11) + раунд 8 (T-793/T-798/T-801/
        T-803: limits +5 / flags +1 — контекст-слой, spec §3.G2) + раунд 8
        (T-804/T-805/T-808/T-810: limits +5 / flags +1 — уровни конспекта,
        дедуп RAG, purge-гейты, LLM-реранк, spec §3.G2) + раунд 9
        (T-816/T-817: limits +14 / flags +1 — отношения, spec §3.6.4) +
        раунд 9 (T-824/T-825: memory +14 — «сон», spec §3.6.4) +
        раунд 9 (T-826/T-827: memory +17 — «ностальгия» слои A/B, spec
        §3.6.4/Q11) + раунд N (T-839: limits +2 — параллельность smart
        module, группа limits_chat) + раунд 9 (фикс-раунд: limits +5 /
        flags +2 — dig_into_lore, spec §3.6.4/Q11, группы flags_memory/
        limits_memory) + раунд 10 (F-7 §5.2: limits +2 — бюджеты
        глобального ключа; F-10 §5.2: limits +7 — воркер-бюджеты и TZ;
        content +1 — content.no_key_reply). Редизайн 10.5 (T-1139/T-1145):
        models +4 — 2 STT-модели (OD11) + 2 адреса провайдеров (OD16),
        осознанное исключение; GROUPS 74 / Settings 359 не меняются.
        Раунд 10.11 (ADR-1011-2): embed-фоллбэки — sanctioned Δ каталога
        (models +2 / keys +2) без роста REGISTRY 400 и Settings 372
        (перенос записей из infra, не добавление).
        Раунд 10.12 (ADR-1012-1): +5 — models +2 (EMBEDDING_BASE_URL,
        OPENROUTER_TRANSCRIBE_DISPLAY_NAME), keys +1 (EMBEDDING_API_KEY),
        flags +1 (KOSTIK_ENABLED), reactions +1 (KOSTIK_REPLIES).
        Раунд 10.13 (F8): flags +1 (IRONY_FILTER_ENABLED).
        Раунд 10.13 (F4): models +6 / keys +2 (INTEL_HISTORY_*/INTEL_BG_*).
        Раунд 10.14 (F1 anti-echo-self-reply): limits +1
        (GRAPH_FACT_WEIGHT_BOT) / flags +1 (BOT_SELF_AWARENESS_ENABLED).
        Раунд 10.14 (F8 self-reflection): models +3 / keys +1
        (INTEL_REFLECTION_BASE_URL/MODEL_NAME/DISPLAY_NAME/API_KEY).
        Раунд 10.14 (F6 help-guide-integration): content +1
        (content.intelligence_guide, PG-only).
        10.19 (F3/ADR-1019-3 D3, UPD3 п.5): limits +1
        (IMPORT_HISTORY_RETENTION_DAYS, группа limits_memory) → 188.
        10.20 (C/ADR-1020-4 п.5, О3): flags +1
        (LORE_COMPILER_ENABLED, группа flags_module_direct, default ON).
        10.24 (F7/ADR-1024-3 D1): limits +1 (ANTICLICHE_MAX_PATTERNS,
        группа limits_anticliche, default 200) → limits 192.
        10.24 (F21/ADR-1024-22 D8): flags +1 (BUDGETS_ENABLED,
        группа flags_module_budgets, default ON) → flags 67."""
        counts = {cat: 0 for cat in CATEGORIES}
        for s in REGISTRY.values():
            if s.category is not None:
                counts[s.category] += 1
        # 10.23 (F6/ADR-1023-6): prompts +1 (prompts.summary_cover_style).
        # 10.23 (F8/ADR-1023-8, review iter1): prompts +10 (Stage-1/2 + режимы);
        # 10.26 (S3/ADR-1026-5 D4): prompts +1 (Кластеризатор L1);
        # 10.26 (S5/ADR-1026-7 D3): prompts +1 (Писатель L2).
        # 10.26 (A5/ADR-1026-17 D9): limits +1 (IMAGE_DAILY_LIMIT,
        # группа limits_images, вкладка mod_images) → limits 199.
        # ASAP-2 round1027 (mca-asap2-summary-pipeline, §13/§14, ADR-1027-10
        # D11): Δ каталога +16/+5 групп — models +4 (слоты L1/L2 base_url/
        # model_name), keys +2 (ключи L1/L2, secret), limits +6 (hybrid
        # context ×2 + длина ×4), flags +4 (hybrid enabled/repair/retry +
        # legacy fallback) → models 60 / keys 22 / limits 205 / flags 76.
        # ASAP-3.1 (ADR-1028-3, санкция spec 10.1): models +1
        # (CHAT_MODEL_CONTEXT_WINDOW, первая каталогизация ClassVar) → 61.
        # EXTRA (round1028, ADR-1028-4 D3/D11, санкция spec §13): prompts +1
        # (prompts.summary_cover_style_id), models +2 (IMAGE_STYLE_BASE_URL/
        # IMAGE_STYLE_MODEL), keys +1 (IMAGE_STYLE_API_KEY, secret)
        # → prompts 24 / models 63 / keys 23.
        # ASAP 4.4 (T-4880): keys +1 (EMBEDDING_QUOTA_GROUP_LABELS, non-secret
        # ClassVar hot keys.embedding_quota_group_labels) → keys 24.
        # MCA-10a (ADR-1028-14 D8/D12, санкция §13.2): keys +9
        # (keys.random_quantum_*: provider/endpoint/api_key(secret)/plan/
        # batch_length/data_type/timeout/watermark/buffer) → keys 33;
        # memory +4 (memory.random_*: source/fallback/probabilities) →
        # memory 38.
        # MCA-16 (ADR-1028-15 D8/D12, санкция §12.2): memory +2
        # (memory.experience_learning_enabled/review_cadence) → memory 40.
        # MCA-10b (ADR-1028-17 D16, санкция §13.2): memory +6 PG-only
        # (memory.random_uses_*: conversation_variant/memory_recall/
        # archive_sample/belief_review/association_pair/ui_visualization)
        # → memory 46.
        # MCA-19 (ADR-1028-19 D13, round 10.43): models +3 / keys +1 /
        # flags +1 / limits +4 (vision-группы) → models 66, keys 34,
        # flags 77, limits 203.
        # MCA-20 (ADR-1028-20 D13, round 10.44): temporal +4
        # (temporal.default_mode / freshness ×2 / tool_enabled) → 523.
        # ASAP 5 (asap5-final-fixes, T-5256, санкция §5): models +6 PG-only
        # (models.embedding_fallback{1,2}_{base_url,model,quota_group})
        # → models 72, итого 529; F8 meta-pin переиздан.
        # ASAP 7 (F3, §3.2): flags +4 (flags_intent: product-оси Intent,
        # pg_id-ренейм flags.initiative_enabled…) / limits +5 (limits_intent)
        # → flags 81 / limits 208, итого 538.
        # ASAP 7 F2 (§1.6): +2 models / +1 keys / +4 limits / +2 flags
        # (L1 Planner); параллельный F4 in-flight: flags +13 — 560.
        # ASAP 8 F5 (§5.3): +1 memory (product master Random
        # memory.random_enabled, PG-only) — 561.
        # v6.3 B01 (W1-CHAT-INTEL): +10 INITIATIVE_* — flags +2
        # (flags_intent: observer master + per-chat гейт) / limits +8
        # (limits_intent: профиль частоты + тонкие лимиты и бюджеты оценок)
        # → flags 98 / limits 220, итого 571.
        # SOUL-1 mobile-prompts (2026-10-16): prompts +1
        # (prompts.direct_l1_planner_system_prompt — ключ читался
        # рантаймом, записи каталога не имел) → prompts 25, итого 572.
        # SOUL-1 W5 initiative-diag (17.10.2026, §19 SOUL-18.4): +3 PG-only
        # (limits_intent ×2 — мягкие цели наблюдения/активности; flags_intent
        # ×1 — ось реальной отправки из проверки) → limits 222 / flags 99,
        # итого 575.
        # CFG-02B (19.10.2026, §02B.1/§02B.2, ADR-1031-1): +4 limits
        # (limits_images: тумблер частоты + серия + пауза + режим счёта),
        # GROUPS/TAB-маппинги in-place → limits 226, итого 579.
        # CFG-06 v2 (5af56d8b, 20.10): +3 флага фактчек-конвейера v2
        # (flags_module_factcheck in-place, pg_id-ренейм) → flags 102,
        # итого 582.
        # ASAP5 §22 (27.10.2026, REQ-ADMIN-TYPES): +5 флагов «Типы медиа»
        # (flags_vision_media_types) → flags 107.
        # P0-FACTCHECK §6.3 (FC-06C, 28.10.2026): temporal −2 (мёртвые
        # TTL-ключи TEMPORAL_FRESHNESS_*, кеш готовых вердиктов удалён W1)
        # → temporal 2. memory 48 — фактический счётчик дерева (бамп
        # параллельного лейна, пин 47 отставал — W1 incidental #1).
        # Итого categorized 561.
        # EVOL-031 (30.10.2026): −5 EMC/dedup-ключей → flags 105, limits 223,
        # итого categorized 556.
        # EVOL §5 W5 review-fix B1 (31.10.2026): +1 prompt (директива
        # «Критического разноса») +1 flags (тумблер раздела, группа
        # flags_factcheck_delivery) → prompts 26, flags 106, итого 558.
        # ASAP-VISION-SYNC-01 wave2 (31.10.2026): +3 models (предел ответа и
        # режимы распознавания, models_vision in-place) +9 limits (ожидание
        # готовности, окно связи, срок ожидающего запроса, lease/очередь/срок
        # жизни/попытки/backoff, limits_vision in-place) → models 77,
        # limits 232, итого 570.
        # SELF-DIAG-01 D1 (09.11.2026): −3 models / −2 keys / −2 GROUPS —
        # checkup-only Better Stack SQL и старый CHECKUP_JOURNALCTL_CMD
        # удалены, вместо них 2 env-only инфра-ключа (CHECKUP_LOG_*).
        # MOD-ACL-UX-01 amendment (09.11.2026): +11 PG-only порогов/бюджетов
        # семантического контракта уроков (группа memory_experience) →
        # memory 59.
        # SMART-EXECUTION-RELIABILITY-01 §S13 (14.11.2026): +1 prompts
        # (prompts.factcheck_subject_system_prompt — ключ читался рантаймом
        # через resolve_prompt, записи каталога не имел) → prompts 29.
        # QRNG P3 (17.11.2026, arch D4): +3 memory (глобальные random.*
        # селектора) → memory 62.
        # QRNG P5 (24.11.2026): +5 keys (IBM key/CRN/instance/region/channel)
        # +6 memory (random.ibm.* лимиты) → keys 38, memory 68.
        # FCT-303 (28.11.2026, FC-TRUST-01 S3): +9 PG-only limits
        # (limits.factcheck_* ресурсного контракта retrieval; группа
        # limits_factcheck in-place) → limits 278; LP-12-B +2 flags →
        # flags 111, итого 650.
        # EPIC-SHOP-01: +15 limits (5 товаров × price_xtr/tiers/enabled).
        # SHOP-ENABLEMENT-01: +3 limits (image_generation price/tiers/enabled;
        # ключи магазина уже существовали для остальных пяти товаров).
        # SHOP-CHAT-CONFIG-CORE-01: +73 limits — 6 product pricing_mode,
        # 10 moderation actions × 4 keys, 1 auction moderation_actions,
        # 5 vote policy + 9 user notify + 4 technical notify keys.
        # LP-VOTING-ENGINE-01: +1 limits (shop.votes.timers, per-chat JSON).
        # §47 hotfix: the 13 dead shop.votes.notify.* specs are removed.
        # 2026-12-09: the owner-selected notification mode is removed with the
        # mass-mention mechanism (limits back to 357).
        # 2026-12-10: +5 moderation keys (9 free_upto_seconds added, 4
        # permanent_ban action specs removed) -> limits 362.
        # SHOP-CONFIG-SIMPLIFICATION-01: +7 payment-mode layer keys -> 369.
        # NOSTALGIA-OUTPUT-TRUNCATION-01: −1 memory-ключ (механическое
        # обрезание реплики удалено) -> memory 67, всего 741.
        assert counts == {"prompts": 29, "models": 78, "keys": 40,
                          "limits": 369, "flags": 112, "reactions": 39,
                          "content": 5, "memory": 67, "temporal": 2}
        assert {g.category for g in GROUPS} >= set(CATEGORIES)


class TestDigCatalog:
    """Раунд 9 (фикс-раунд major-5, spec §3.6.4/Q11): REGISTRY dig_into_lore —
    2 флага (flags_memory) + 5 лимитов (limits_memory); дефолты Settings ==
    спека; ключи на вкладке «Память и RAG»."""
    EXPECTED_LIMITS = {
        "DIG_MAX_SNIPPETS": 8,
        "DIG_MAX_FACTS": 3,
        "DIG_MAX_SYMBOLS": 3500,
        "DIG_GRAPH_HOP_DEPTH": 2,
        "DIG_YEAR_BACK_WINDOW_DAYS": 2,
    }

    def test_dig_flags_registered_and_defaults(self):
        s = Settings()
        assert s.DIG_ENABLED is True              # Q12/D-11: тул доступен
        assert s.DIG_PRE_GATE_ENABLED is False    # D-11: пре-гейт off
        for field, default in self.EXPECTED_LIMITS.items():
            assert getattr(s, field) == default, field
        flag_keys = [k for k, spec in REGISTRY.items()
                     if spec.group == "flags_memory" and k.startswith("DIG_")]
        assert sorted(flag_keys) == ["DIG_ENABLED", "DIG_PRE_GATE_ENABLED"]
        for field in ("DIG_ENABLED", "DIG_PRE_GATE_ENABLED"):
            spec = pc.get(field)
            assert spec.category == pc.CATEGORY_FLAGS
            assert spec.pg_key == f"flags.{field.lower()}"

    def test_dig_limits_group_memory_and_tab(self):
        for field in self.EXPECTED_LIMITS:
            spec = pc.get(field)
            assert spec is not None and spec.category == pc.CATEGORY_LIMITS
            assert spec.group == "limits_memory"
            assert spec.pg_key == f"limits.{field.lower()}"
        assert pc.group_tab("limits_memory") == pc.TAB_MEMORY_RAG
        assert pc.group_tab("flags_memory") == pc.TAB_MEMORY_RAG

    def test_dream_tick_minutes_replaces_hours(self):
        """D-20: период тика «сна» — минуты (60); старого hours-ключа нет."""
        spec = pc.get("DREAM_TICK_MINUTES")
        assert spec is not None
        assert spec.pg_key == "memory.dream_tick_minutes"
        assert spec.type == "int"
        assert Settings().DREAM_TICK_MINUTES == 60
        assert pc.get("DREAM_TICK_HOURS") is None
        assert pc.get_by_pg_key("memory.dream_tick_hours") is None


class TestPermsocGroupsRedesign:
    """Ре-дизайн 10.2, BUG-3 (spec §10 B): группы «Функции PERMsoc» —
    состав ключей и раскладка по вкладке permsoc; pg-ключи не тронуты."""

    def test_flags_permsoc_keys(self):
        keys = sorted(k for k, spec in REGISTRY.items()
                      if spec.group == "flags_permsoc")
        # 10.9 (ADR-109-4): + SLAVIK_ENABLED — независимый тумблер Славика.
        # 10.12 (ADR-1012-1 D3): + KOSTIK_ENABLED.
        assert keys == ["KOSTIK_ENABLED", "MIMIC_ENABLED", "OLYA_ENABLED",
                        "PERMSOC_ENABLED", "SLAVIK_CATCHALL_ENABLED",
                        "SLAVIK_ENABLED"]
        for field in keys:
            spec = pc.get(field)
            assert spec.category == pc.CATEGORY_FLAGS
            assert spec.pg_key.startswith("flags.")

    def test_reactions_permsoc_keys(self):
        keys = sorted(k for k, spec in REGISTRY.items()
                      if spec.group == "reactions_permsoc")
        assert keys == ["ALAN_MIMIC_ENABLED", "KUCHA_ENABLED"]
        for field in keys:
            spec = pc.get(field)
            assert spec.category == pc.CATEGORY_REACTIONS
            assert spec.pg_key.startswith("reactions.")

    def test_reactions_admin_group_single_key(self):
        keys = [k for k, spec in REGISTRY.items()
                if spec.group == "reactions_admin"]
        assert keys == ["ADMIN_USER_ID"]
        spec = pc.get("ADMIN_USER_ID")
        assert spec.pg_key == "reactions.admin_user_id"

    def test_groups_on_permsoc_tab(self):
        for gid in ("reactions_kostik", "reactions_alan",
                    "reactions_permsoc", "flags_permsoc", "limits_alan",
                    "limits_kostik"):
            assert pc.group_tab(gid) == pc.TAB_PERMSOC, gid
        # 10.9: reactions_persons удалена; ID персон — в блоках владельцев.
        assert pc.get_group("reactions_persons") is None
        assert pc.get("SLAVIK_USER_ID").group == "reactions_slavik"
        assert pc.get("OLYA_USER_ID").group == "reactions_olya"

    def test_group_titles_new(self):
        by_id = {g.id: g for g in GROUPS}
        assert by_id["flags_permsoc"].title_ru == "Функции PERMsoc: рубильники"
        assert by_id["reactions_permsoc"].title_ru == "Персонаж-реакции PERMsoc"
        assert by_id["reactions_admin"].title_ru == "Админ (ID)"


class TestChatTimezoneValueRule:
    """UR-C-CLOCK (UR-24.4): канонический IANA-пояс чата валидируется НА
    СОХРАНЕНИИ: непустой не-IANA мусор блокируется (не проваливается молча
    на следующий слой канонической цепочки ChatClock), "" остаётся
    наследованием, валидная зона сохраняется."""

    def test_valid_iana_passes(self):
        assert pc.validate_value_rule("limits.chat_timezone",
                                      "Europe/Berlin") is None
        assert pc.validate_value_rule("limits.chat_timezone",
                                      "Asia/Kathmandu") is None

    def test_empty_is_inheritance_not_zone(self):
        # "" у ключа означает наследование — НЕ зону (UR-24.3), валидно.
        assert pc.validate_value_rule("limits.chat_timezone", "") is None
        assert pc.validate_value_rule("limits.chat_timezone", "   ") is None
        assert pc.validate_value_rule("limits.chat_timezone", None) is None

    def test_non_iana_rejected(self):
        error = pc.validate_value_rule("limits.chat_timezone",
                                       "Mars/Olympus_Mons")
        assert error is not None
        assert "limits.chat_timezone" in error
        assert "IANA" in error

    def test_rule_scoped_to_chat_timezone(self):
        # Другие ключи правил не имеют (никаких скрытых квот/валидаций).
        assert pc.validate_value_rule("limits.summary_max_window_messages",
                                      "Mars/Olympus_Mons") is None


class TestVoteControlsHiddenFromGenericAdmin:
    """§41: dead/duplicate vote knobs are not generic-admin editable.

    Registry entries stay for legacy completion; ``hidden`` removes them from
    ``GET /api/config`` and makes ``POST /api/config`` reject them.
    """

    HIDDEN = (
        "shop.votes.quorum",
        "shop.votes.adaptive_quorum",
        "shop.votes.microgroup_owner_confirmation",
        "shop.votes.poll_seconds",
        "shop.votes.timers",
    )

    def test_hidden_flags_are_set_for_dead_or_duplicate_knobs(self):
        for key in self.HIDDEN:
            spec = pc.get_by_pg_key(key)
            assert spec is not None, key
            assert spec.hidden is True, key
        # Active, useful settings stay visible to the generic admin.
        ttl = pc.get_by_pg_key("shop.votes.session_ttl_seconds")
        assert ttl is not None and ttl.hidden is False

    def test_legacy_stored_values_remain_readable_for_completion(self):
        from services import shop_votes as votes

        policy = votes.vote_policy({
            "shop.votes.poll_seconds": 900,
            "shop.votes.quorum": 7,
            "shop.votes.adaptive_quorum": False,
            "shop.votes.microgroup_owner_confirmation": True,
            "shop.votes.timers": {
                "mute": {"ranges": [[7200, 480], [None, 900]],
                         "indefinite": 1200},
            },
        })
        assert policy.poll_seconds == 900
        assert policy.quorum == 7
        # The removed adaptive/microgroup settings are not consumed at all.
        assert not hasattr(policy, "adaptive_quorum")
        assert not hasattr(policy, "microgroup_owner_confirmation")
        # The canonical timer resolver still reads the stored timer table.
        assert votes.resolve_vote_timer(
            policy, "mute", effect_seconds=7201) == 900
