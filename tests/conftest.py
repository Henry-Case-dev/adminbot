import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock


@pytest.fixture
def prompt_journal(monkeypatch):
    """EPIC-PROMPT-VERSIONING-UX-01 §3: журнал версий для тестового стенда.

    Единый слой записи требует журнала: значение промпта без ревизии и
    события активации больше не пишется (HTTP 503). Тесты, чей предмет — не
    сам отказ журнала, получают тестовый стор через существующие точки
    резолва (``prompt_release_policy.default_journal`` и
    ``web/api/routes._prompt_journal``). Тест, проверяющий отказ, перекрывает
    эти точки на ``None`` в собственном ``monkeypatch``.
    """
    from services import prompt_release_policy as prp
    from web.api import routes as routes_mod

    store = prp.MemoryPromptJournal()
    monkeypatch.setattr(prp, "default_journal", lambda cache=None: store)
    monkeypatch.setattr(routes_mod, "_prompt_journal", lambda cache=None: store)
    return store


@pytest.fixture(autouse=True)
def _qnd_deterministic_source():
    """QND-NONDET (2026-11-10): управляемый источник по умолчанию для тестов.

    Расписание и решение о публикации теперь требуют РЕАЛЬНОГО значения
    (контракт §3/§4). Тесты, чей предмет — не случайность (дедуп, лимиты,
    Writer, доставка), получают детерминированное значение `0.0`: это ровно
    прежняя семантика «LLM сказал SAY → публикуем», без обращения к
    ANU/сети и без флаки. Тесты самой недетерминистики подставляют свой
    источник (`tests/qnd_fakes.py`).
    """
    from services import semantic_schedule
    from tests.qnd_fakes import FakeQuantumSource
    semantic_schedule.set_source(FakeQuantumSource(default=0.0))
    try:
        yield
    finally:
        semantic_schedule.reset_source()


@pytest.fixture(autouse=True)
def _reset_global_persona_name():
    """Изоляция sync-кэша глобального имени персоны (раунд 10.15, F6).

    Префикс функциональных команд и триггер direct_chat читают
    ``bot_persona.get_cached_global_name()`` (sync). Без сброса тесты,
    сохраняющие персону (``test_bot_persona``), оставляют кэш непустым и
    ломают дефолтные «Бот, …»-кейсы ниже по файлам. Сброс до и восстановление
    после каждого теста — изоляция без изменения продового кода."""
    from services import bot_persona
    previous = bot_persona.get_cached_global_name()
    bot_persona.set_global_name_cache("")
    yield
    bot_persona.set_global_name_cache(previous)


@pytest.fixture(autouse=True)
def _settings_module_identity_restore():
    """SWEEP-FIX (ASAP 7): восстановление identity ``config.settings``.

    ``importlib.reload(config.settings)`` (test_betterstack_handler._import_bot,
    test_settings_helpers, test_mca01_tx, test_bot_main_flow, …) переписывает
    namespace модуля: ``Settings``/``settings`` становятся НОВЫМИ объектами,
    при этом все сервисы, импортированные при коллекции, держат ссылки на
    СТАРЫЙ класс/инстанс. Любой пин ClassVar через рантайм-импорт
    (``from config.settings import Settings`` внутри фикстуры — конвенция F1
    в test_direct_chat.py) после такого reload патчит уже новый класс и не
    долетает до сервисов: например, DIRECT_L1_ENABLED оставался True в
    L1-гейте (services/direct_l1.py:300) → 53 порядка-зависимых RED волны
    ASAP 7. Фикстура снимает послематчный слепок namespace модуля ДО теста
    и возвращает его ПОСЛЕ — identity класса/инстанса снова консистентна для
    всех последующих тестов, сами reload-тесты не меняются. Прецедент
    изоляции: _reset_global_persona_name выше; комментарий-предупреждение
    _system2_flags_off_by_default (patch на ВСЕХ Settings-классах)."""
    import config.settings as _cs
    _snapshot = dict(_cs.__dict__)
    yield
    _cs.__dict__.clear()
    _cs.__dict__.update(_snapshot)


@pytest.fixture(scope="module", autouse=True)
def _global_singletons_reset_per_file():
    """SWEEP-FIX (v6.3 W1-REPIN): гигиена глобалов между тестовыми ФАЙЛАМИ.

    Часть сервисов держит процесс-глобальное состояние, которое отдельные
    тесты оставляют после себя, ломая ПОРЯДОК-ЗАВИСИМЫЕ файлы в полном
    свипте (при изолированном прогоне файла — зелёные; подтверждено
    парными прогонами и на HEAD bc91b90 — предсуществующая утечка):

      * ``services/hot_config._cache`` — ``bot.main()`` инсталлирует
        ConfigCache глобально (bot.py ``set_config_cache``); smoke-тесты
        main() оставляют фейк-кэш (``get() → default``), после чего
        гейт-цепочки (например nostalgia) читают Settings-дефолты вместо
        значений теста;
      * ``services/mca_events._pending`` — bounded in-memory буфер
        терминальных событий; накапливается между файлами и искажает
        coalesce/idempotent-поведение оркестратора.

    Фикстура НЕ трогает состояние ВНУТРИ файла (teardown после последнего
    теста модуля) — межфайловая изоляция без вмешательства в семантику
    отдельных тестов. TEST-LIFECYCLE: REGRESSION owner=W1-integration
    (санкция брифа W1-REPIN п.5: autouse-фикстура в conftest.py)."""
    from services import hot_config as _hot
    from services import mca_events as _me
    yield
    _hot.set_config_cache(None)
    _me.reset_pending()


@pytest.fixture(autouse=True)
def _system2_flags_off_by_default(request, monkeypatch):
    """Изоляция раунда 10.22 (F3–F6): старые тесты (без маркера ``system2``)
    идут ровно по одиночному пути 10.21 (флаги OFF). Тесты новой функциональности
    помечаются ``@pytest.mark.system2`` и работают с прод-дефолтами (ON).

    Патчим ClassVar на ВСЕХ ``Settings``-классах, на которые ссылаются сервисы
    (часть тестов делает ``importlib.reload(config.settings)`` и создаёт новый
    класс — иначе патч класса не долетел бы до старого инстанса).
    """
    if request.node.get_closest_marker("system2") is not None:
        return
    from config.settings import Settings
    import services.direct_chat_service as _dcs
    import services.factcheck_service as _fs
    import services.negative_constraints as _nc
    import services.summary_generator as _sg
    classes = {Settings, type(_dcs.settings), type(_fs.settings),
               type(_nc.settings), type(_sg.settings)}
    for _cls in classes:
        for _name in (
            "SYSTEM2_FACTCHECK_ENABLED",
            "SYSTEM2_SUMMARY_ENABLED",
            "SYSTEM2_DIRECT_ENABLED",
            "SYSTEM2_VALIDATOR_LOOP_ENABLED",
            "TELEGRAM_SEND_GUARD_ENABLED",
        ):
            if hasattr(_cls, _name):
                monkeypatch.setattr(_cls, _name, False)




@pytest.fixture(autouse=True)
def _asap3_flags_off_by_default(request, monkeypatch):
    """Изоляция ASAP-3 (round 1028, ADR-1028-2 D10): старые тесты (без
    маркера ``asap3``) идут ровно по прежнему контекст-пути и ack-поведению
    (kill-switch'и OFF — байт-в-байт baseline; parity-контракт спеки §3.3).
    Тесты новой функциональности помечаются ``@pytest.mark.asap3`` и работают
    с прод-дефолтами (ON), точечно доопределяя флаги сценарием.

    Патчим ClassVar на ВСЕХ ``Settings``-классах (прецедент
    ``_system2_flags_off_by_default``: часть тестов перезагружает settings)."""
    if (request.node.get_closest_marker("asap3") is not None
            or request.node.get_closest_marker("asap31") is not None
            or request.node.get_closest_marker("asap32") is not None):
        return
    from config.settings import Settings
    import services.direct_chat_service as _dcs
    import services.direct_context_composer as _dcomp
    import services.model_capacity as _mcap
    classes = {Settings, type(_dcs.settings), type(_dcomp.settings),
               type(_mcap.settings)}
    for _cls in classes:
        for _name in (
            "DIRECT_CONTEXT_COMPOSER_ENABLED",
            "DIRECT_SILENT_ACK_ENABLED",
        ):
            if hasattr(_cls, _name):
                monkeypatch.setattr(_cls, _name, False)


@pytest.fixture(autouse=True)
def _asap31_flags_off_by_default(request, monkeypatch):
    """Изоляция ASAP-3.1 (round 1028, ADR-1028-3): старые тесты (без маркера
    ``asap31``) идут по прежним бюджетным путям (kill-switch'и OFF —
    байт-в-байт baseline). Тесты новой функциональности помечаются
    ``@pytest.mark.asap31`` и работают с прод-дефолтами (ON), точечно
    доопределяя флаги сценарием. Прецедент — ``_asap3_flags_off_by_default``."""
    if (request.node.get_closest_marker("asap31") is not None
            or request.node.get_closest_marker("asap3") is not None
            or request.node.get_closest_marker("asap32") is not None):
        return
    from config.settings import Settings
    import services.agentic_events as _ae
    import services.auto_budget as _ab          # noqa: F401 - импорт для клавдж
    import services.config_migrations as _cm
    import services.direct_chat_service as _dcs
    import services.model_capacity as _mcap
    import services.summary_hybrid_budget as _shb
    import services.summary_l1_clusterizer as _sl1
    classes = {Settings, type(_dcs.settings), type(_mcap.settings),
               type(_ae.settings), type(_ab.settings), type(_cm.settings),
               type(_shb.settings), type(_sl1.settings)}
    for _cls in classes:
        for _name in (
            "MODEL_CAPACITY_RESOLVER_ENABLED",
            "AUTO_BUDGET_RESOLVER_ENABLED",
            "SUMMARY_COVERAGE_CHUNKING_ENABLED",
            "DIRECT_LLM_REACTION_ENABLED",
            "UI_BUDGETS_SPLIT_ENABLED",
            "ANALYTICS_CONTEXT_BUDGETS_ENABLED",
            "CONFIG_MIGRATION_INFO_LOGGING_ENABLED",
        ):
            if hasattr(_cls, _name):
                monkeypatch.setattr(_cls, _name, False)


@pytest.fixture(autouse=True)
def _asap32_flags_off_by_default(request, monkeypatch):
    """Изоляция ASAP-3.2 (round 1029, ADR-1028-5): старые тесты (без маркера
    ``asap32``) идут по прежним путям (kill-switch'и новых линий OFF —
    байт-в-байт baseline). Тесты новой функциональности помечаются
    ``@pytest.mark.asap32`` и работают с прод-дефолтами (ON). Прецедент —
    ``_asap31_flags_off_by_default``."""
    if (request.node.get_closest_marker("asap32") is not None
            or request.node.get_closest_marker("asap31") is not None
            or request.node.get_closest_marker("asap3") is not None):
        return
    from config.settings import Settings
    import services.direct_chat_service as _dcs
    import services.summary_fact_package as _sfp
    classes = {Settings, type(_dcs.settings), type(_sfp.settings)}
    for _cls in classes:
        for _name in (
            "DIRECT_LLM_DECISION_ENABLED",
            "SUMMARY_SEMANTIC_REDUCTION_ENABLED",
        ):
            if hasattr(_cls, _name):
                monkeypatch.setattr(_cls, _name, False)


@pytest.fixture(autouse=True)
def _asap4_flags_off_by_default(request, monkeypatch):
    """Изоляция ASAP-4 (round 1029, ADR-1028-7): старые тесты (без маркера
    ``asap4``) идут по прежним embed-путям — Embedding Control Plane OFF
    (бит-в-бит legacy: 21-аттемпный каскад llm_client+summary_memory,
    honest-terminal rebuild, статические batch/sleep). Тесты новой
    функциональности помечаются ``@pytest.mark.asap4`` и работают с
    прод-дефолтами (ON), точечно доопределяя флаги сценарием. Прецедент —
    ``_asap32_flags_off_by_default``.

    Волна D (T-4431/T-4432): review-флаги OFF для ВСЕХ не-asap4 тестов,
    ВКЛЮЧАЯ asap3/asap31/asap32 (их каркас мокает ``run_l2``/LLM-канал —
    bounded review loop с мок-каналом давал бы ложные review_degraded
    пути; прод-дефолт остаётся ON)."""
    asap4 = request.node.get_closest_marker("asap4") is not None
    legacy_asap = (request.node.get_closest_marker("asap32") is not None
                   or request.node.get_closest_marker("asap31") is not None
                   or request.node.get_closest_marker("asap3") is not None)
    if asap4:
        return
    import config.settings as _cs
    from config.settings import Settings
    import services.direct_chat_service as _dcs
    # ВАЖНО (asap-4): test_settings_worker_sync (S10.18-10) после reload
    # восстанавливает `config.settings.settings = orig` — исходный инстанс
    # ПЕРВОНАЧАЛЬНОГО класса, тогда как модульный атрибут `Settings`
    # указывает на пересозданный reload'ом класс. Патчим ОБА класса (плюс
    # класс direct_chat_service), иначе `_flag()` читает непатченный C1.
    classes = {Settings, type(_cs.settings), type(_dcs.settings)}
    for _cls in classes:
        if not legacy_asap:
            for _name in (
                "EMBED_CONTROL_PLANE_ENABLED",
                "EMBED_QUOTA_GROUP_COOLDOWN_ENABLED",
                "EMBED_PRIORITY_SCHEDULER_ENABLED",
                "EMBED_ADAPTIVE_CONCURRENCY_ENABLED",
                # asap-4 волна B (COVER Style production path): старые тесты —
                # бит-в-бит прежний контур (без snapshot/SELECTION/видимых
                # fail-open выходов); ON — только asap4-маркированные тесты.
                "COVER_STYLE_SNAPSHOT_ENABLED",
                # asap-4 волна C (Summary full-window, spec §3/§8.2): старые
                # тесты — бит-в-бит прежние контуры (too_many_facts → invalid;
                # §50.20-матрица quote-валидатора; тихий XML hard stop); ON —
                # только asap4-маркированные тесты.
                "SUMMARY_L1_CAPACITY_GUARD_ENABLED",
                "SUMMARY_QUOTE_REPAIR_ENABLED",
                "SUMMARY_LEGACY_FULL_WINDOW_ENABLED",
                # asap-4 волна E (Pipeline Analytics, spec §5/§8.2): старые
                # тесты — без стадийных событий SUMMARY_* (бит-в-бит прежний
                # контур; ON — только asap4-маркированные тесты).
                "SUMMARY_PIPELINE_EVENTS_ENABLED",
            ):
                if hasattr(_cls, _name):
                    monkeypatch.setattr(_cls, _name, False)
        # asap-4 волна D (Hybrid L2 Writer/Reviewer, spec §4/§8.2): OFF для
        # всех не-asap4 тестов (single-call L2, бит-в-бит).
        for _name in ("SUMMARY_L2_REVIEW_ENABLED",
                      "SUMMARY_REVISION_PATCH_ENABLED"):
            if hasattr(_cls, _name):
                monkeypatch.setattr(_cls, _name, False)



@pytest.fixture(autouse=True)
def _asap41_flags_off_by_default(request, monkeypatch):
    """Изоляция ASAP 4.1 (round 1030, эпик asap-4-1-durable-whole-window-
    summary, ADR-1028-8): старые тесты (без маркера ``asap41``) идут по
    прежнему контуру 2.58.46 (kill-switch'es зоны A OFF — байт-в-байт
    baseline; parity-контракт spec §11.1). Тесты новой функциональности
    помечаются ``@pytest.mark.asap41`` и работают с прод-дефолтами (ON):
    для них зона A включена, а смежные бюджет/резолвер/
    pipeline-events флаги возвращаются в прод-дефолты (fixture-порядок —
    этот блок выполняется после asap3*/asap4-изолирующих). Прецедент —
    ``_asap4_flags_off_by_default``."""
    import config.settings as _cs
    from config.settings import Settings
    import services.summary_l1_clusterizer as _sl1
    import services.summary_generator as _sg
    classes = {Settings, type(_cs.settings), type(_sl1.settings),
               type(_sg.settings)}
    if request.node.get_closest_marker("asap41") is not None:
        # Прод-дефолты ON для зоны A/B/C/D + смежные бюджет/событие флаги
        # (fixture-соседи выше держали их OFF для немаркированных тестов).
        for _cls in ({Settings, type(_cs.settings),
                      type(_sl1.settings), type(_sg.settings)}):
            for _name in (
                "SUMMARY_SOURCE_WINDOW_DURABLE_ENABLED",
                "SUMMARY_WHOLE_WINDOW_FIRST_ENABLED",
                "SUMMARY_CAPACITY_OVERFLOW_LEDGER_ENABLED",
                "SUMMARY_L1_SEMANTIC_MAP_ENABLED",
                "SUMMARY_WRITER_SOURCE_INPUT_ENABLED",
                "SUMMARY_LEGACY_SOURCE_WINDOW_ENABLED",
                "SUMMARY_LLM_SUPERVISOR_ENABLED",
                # asap 4.1 волна 5/6 (durable run + style inheritance):
                # старые тесты — бит-в-бит прежний контур.
                "SUMMARY_RUN_DURABLE_ENABLED",
                "SUMMARY_STYLE_GLOBAL_DEFAULT_ENABLED",
                "MODEL_CAPACITY_RESOLVER_ENABLED",
                "AUTO_BUDGET_RESOLVER_ENABLED",
                "SUMMARY_COVERAGE_CHUNKING_ENABLED",
                "SUMMARY_L1_CAPACITY_GUARD_ENABLED",
                "SUMMARY_PIPELINE_EVENTS_ENABLED",
                # волна 5/6: durable run + style inheritance — прод-дефолты.
                "SUMMARY_RUN_DURABLE_ENABLED",
                "SUMMARY_STYLE_GLOBAL_DEFAULT_ENABLED",
            ):
                if hasattr(_cls, _name):
                    monkeypatch.setattr(_cls, _name, True)
        return
    for _cls in classes:
        for _name in (
            "SUMMARY_SOURCE_WINDOW_DURABLE_ENABLED",
            "SUMMARY_WHOLE_WINDOW_FIRST_ENABLED",
            "SUMMARY_CAPACITY_OVERFLOW_LEDGER_ENABLED",
            "SUMMARY_L1_SEMANTIC_MAP_ENABLED",
            "SUMMARY_WRITER_SOURCE_INPUT_ENABLED",
            "SUMMARY_LEGACY_SOURCE_WINDOW_ENABLED",
            "SUMMARY_LLM_SUPERVISOR_ENABLED",
            "SUMMARY_RUN_DURABLE_ENABLED",
            "SUMMARY_STYLE_GLOBAL_DEFAULT_ENABLED",
        ):
            if hasattr(_cls, _name):
                monkeypatch.setattr(_cls, _name, False)


@pytest.fixture
def mock_bot():
    """Mock aiogram Bot instance."""
    bot = AsyncMock()
    bot.send_message = AsyncMock()
    bot.send_photo = AsyncMock()
    bot.send_animation = AsyncMock()
    return bot


@pytest.fixture(autouse=True)
def _reset_pemsoc_reaction_claims():
    """PEMsoc one-reaction claim — изолировать состояние между тестами."""
    from services.pemsoc_reactions import reset_claims
    reset_claims()
    yield
    reset_claims()


@pytest.fixture(autouse=True)
def _reset_video_intent_state():
    """EVOL §4: окно соседства/pending/jobs видео-намерения — на каждый тест.

    Иначе соседнее медиа одного теста (тот же CHAT_ID) привязывается к запросу
    следующего теста, а фоновый watchdog TTL пишет в чужой AsyncMock-bot.
    """
    from services import video_intent
    video_intent.reset()
    video_intent.configure_watchdog(False)
    yield
    video_intent.reset()
    video_intent.configure_watchdog(True)


@pytest.fixture
def make_message():
    """Factory fixture to create mock Message objects."""
    def _make(from_id: int, text: str | None = None, chat_id: int = -1001234567890,
              username: str | None = None, **kwargs):
        msg = MagicMock()
        msg.text = text
        msg.caption = None
        msg.forward_origin = None  # ordinary message, not a forward (MagicMock-safe)
        msg.media_group_id = None  # Epic 36: not an album by default (MagicMock-safe)
        msg.new_chat_members = None  # T-410: not a service message by default (MagicMock-safe)
        msg.left_chat_member = None  # T-410: not a service message by default (MagicMock-safe)
        msg.message_id = 12345     # Epic 50: observer сохраняет tg_message_id
        msg.chat = MagicMock()
        msg.chat.id = chat_id
        msg.from_user = MagicMock()
        msg.from_user.id = from_id
        msg.from_user.username = username
        msg.reply = AsyncMock()
        msg.answer = AsyncMock()
        msg.answer_animation = AsyncMock()
        # Apply extra kwargs
        for k, v in kwargs.items():
            setattr(msg, k, v)
        return msg
    return _make


@pytest.fixture
def make_chat_member_updated():
    """Factory fixture to create mock ChatMemberUpdated objects."""
    def _make(user_id: int, old_status: str, new_status: str, chat_id: int = -1001234567890):
        event = MagicMock()
        event.chat = MagicMock()
        event.chat.id = chat_id
        event.bot = AsyncMock()
        event.bot.send_message = AsyncMock()
        
        event.old_chat_member = MagicMock()
        event.old_chat_member.status = old_status
        event.old_chat_member.user = MagicMock()
        event.old_chat_member.user.id = user_id
        
        event.new_chat_member = MagicMock()
        event.new_chat_member.status = new_status
        event.new_chat_member.user = MagicMock()
        event.new_chat_member.user.id = user_id
        
        return event
    return _make


@pytest.fixture(scope="session")
def event_loop():
    """Create a single event loop for all tests."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def make_admin_message():
    """Factory for admin_commands test messages with configurable chat.type and user_id."""
    def _make(chat_type: str = "private", user_id: int = 5885953495, chat_id: int = -100123):
        msg = MagicMock()
        msg.chat = MagicMock()
        msg.chat.id = chat_id
        msg.chat.type = chat_type
        msg.from_user = MagicMock()
        msg.from_user.id = user_id
        msg.message_id = 12345
        msg.delete = AsyncMock()
        msg.answer = AsyncMock()
        msg.bot = AsyncMock()
        return msg
    return _make


@pytest.fixture(autouse=True)
def _reset_shop_window_cursor():
    """Keep the shop floating-window cursor and owner locks per-test.

    These are process-lifetime runtime state in production; tests that reuse
    the same chat id must not inherit a previous scenario's high-water mark.
    """
    from handlers import shop_panel as _shop_panel
    _shop_panel._CHAT_LAST_MESSAGE.clear()
    _shop_panel._OWNER_GATE.clear()
    try:
        yield
    finally:
        _shop_panel._CHAT_LAST_MESSAGE.clear()
        _shop_panel._OWNER_GATE.clear()
