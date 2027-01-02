"""Epic 85 (84.12.2) — каталог-реестр ВСЕХ регулируемых параметров Settings.

ЕДИНЫЙ источник для:
  * scripts/migrate_env_to_pg.py (T-637) — полный экспорт .env → bot_settings;
  * GET /api/roles/tree (T-640) — дерево прав конструктора ролей;
  * ConfigCache.init() — belt-and-suspenders самозасев дефолтов (84.12.3);
  * фронта (вкладки админки) — дублирование ЗАПРЕЩЕНО (84.12.2).

Каждая запись ParamSpec: settings-поле (или None для env-only/PG-only ключей),
env-имя, категория bot_settings (prompts|models|keys|limits|flags|reactions|
content|memory; None = infra — НЕ мигрируется и НЕ попадает в дерево прав),
русский заголовок, тип (str|int|float|bool|json), флаг секретности (R17:
значения секретов никогда не печатаются), опциональный code_source для
prompts («module.attr» — код-канон, в .env их нет; сид при старте ConfigCache).

Ключ в PG — dotted: {category}.{snake_name} (84.12.1).

memory (фаза 2, T-755): бессрочное хранение памяти — тумблер
memory.infinite_retention (категория «Память», группа memory_infinite).
"""
import dataclasses
import json
import logging

from config.settings import Settings

logger = logging.getLogger(__name__)

# ── Канонические категории bot_settings (84.12.1) ──────────────────────────
CATEGORY_PROMPTS = "prompts"
CATEGORY_MODELS = "models"
CATEGORY_KEYS = "keys"
CATEGORY_LIMITS = "limits"
CATEGORY_FLAGS = "flags"
CATEGORY_REACTIONS = "reactions"
CATEGORY_CONTENT = "content"
# Фаза 2 (T-755): бессрочное хранение памяти (memory.infinite_retention).
CATEGORY_MEMORY = "memory"
# Раунд 10.44 (MCA-20, ADR-1028-20 D13/§7.2): временной фактчек
# (temporal.default_mode / freshness TTL ×2 / tool_enabled).
CATEGORY_TEMPORAL = "temporal"

CATEGORIES: tuple[str, ...] = (
    CATEGORY_PROMPTS,
    CATEGORY_MODELS,
    CATEGORY_KEYS,
    CATEGORY_LIMITS,
    CATEGORY_FLAGS,
    CATEGORY_REACTIONS,
    CATEGORY_CONTENT,
    CATEGORY_MEMORY,
    CATEGORY_TEMPORAL,
)

# ── SELF-DIAG-01 (`SD1-D2-23`): типизированная чувствительность ──────
# ТЗ §9.1: источник истины о секретных полях — ЭТОТ каталог/secret store с
# типами и флагом sensitivity (закрытый набор из 4 значений). Для нового
# параметра/провайдера sensitivity обязательна при регистрации: тихого
# `secret=False` у нового провайдера быть не может (см. `register_param`).
SENSITIVITY_SECRET = "SECRET_VALUE"
SENSITIVITY_PROMPT_CONTENT = "PROMPT_CONTENT"
SENSITIVITY_CONFIG = "NON_SECRET_CONFIG"
SENSITIVITY_PUBLIC = "PUBLIC_DIAGNOSTIC"

SENSITIVITY_VALUES: tuple[str, ...] = (
    SENSITIVITY_SECRET, SENSITIVITY_PROMPT_CONTENT, SENSITIVITY_CONFIG,
    SENSITIVITY_PUBLIC,
)

#: Откуда взялся тип у записи: явно объявлен или выведен для легаси-строки.
SENSITIVITY_SOURCE_DECLARED = "declared"
SENSITIVITY_SOURCE_DERIVED = "legacy_derivation"


class ParamSensitivityError(ValueError):
    """Противоречивые/недопустимые метаданные sensitivity записи каталога."""


class ParamSensitivityRequired(ParamSensitivityError):
    """Новый параметр/провайдер зарегистрирован без обязательной sensitivity."""


# ── SHOP-UNIVERSAL-SCOPE-01: метаданные делегирования в поручения ──────────
# Явная серверная разметка безопасности: какие параметры вообще можно
# читать/менять через делегированную область поручений. Пустое значение —
# выводится из существующих категории/секретности/скрытости/per_chat.
TASK_DELEGATION_ALLOWED = "allowed"
TASK_DELEGATION_READ_ONLY = "read_only"
TASK_DELEGATION_FORBIDDEN = "forbidden"
TASK_DELEGATION_VALUES: tuple[str, ...] = (
    TASK_DELEGATION_ALLOWED, TASK_DELEGATION_READ_ONLY,
    TASK_DELEGATION_FORBIDDEN,
)


def derived_sensitivity(category: str | None, secret: bool) -> str:
    """Консервативный тип для записи без явного объявления (легаси-правило).

    Совпадает с прежним правилом output projection: `keys.*` целиком
    считается секретным классом (даже несекретные по смыслу ключи категории
    остаются защищёнными — сужение было бы послаблением), `prompts.*` —
    содержимое промптов, остальное — несекретная конфигурация. Легаси-строки
    получают этот тип С ЯВНОЙ пометкой источника (`legacy_derivation`), а не
    пустое значение; новые записи обязаны объявить тип сами.
    """
    if secret or category == CATEGORY_KEYS:
        return SENSITIVITY_SECRET
    if category == CATEGORY_PROMPTS:
        return SENSITIVITY_PROMPT_CONTENT
    return SENSITIVITY_CONFIG

# ── RLR-05-ADMIN (REMOVE-LEGACY-REPHRASING v2.0 §4/§6.2, 05.11.2026) ──────
# Классы миграции параметров снятого rephrasing-пути. Ровно один класс на
# запись; удаление не делается по совпадению слова `guard` (протокольные
# guard'ы остаются `retained_as_technical`).
MIGRATION_REMOVED = "removed"
MIGRATION_RETAINED_TECHNICAL = "retained_as_technical"
MIGRATION_RETAINED_EXPLICIT = "retained_for_explicit_transform"
MIGRATION_RETAINED_SPECIALIZED = "retained_for_specialized_pipe"
MIGRATION_DEPRECATED_COMPAT = "deprecated_compat"

MIGRATION_CLASSES: tuple[str, ...] = (
    MIGRATION_REMOVED,
    MIGRATION_RETAINED_TECHNICAL,
    MIGRATION_RETAINED_EXPLICIT,
    MIGRATION_RETAINED_SPECIALIZED,
    MIGRATION_DEPRECATED_COMPAT,
)

# Раунд 10 (F-7 §4.4, Q5): категории, допустимые для per-chat-слоя.
_PER_CHAT_CATEGORIES: frozenset[str] = frozenset(
    {CATEGORY_PROMPTS, CATEGORY_LIMITS, CATEGORY_FLAGS, CATEGORY_REACTIONS,
     CATEGORY_CONTENT, CATEGORY_MEMORY}
)

# Прогрессивная разметка (F-11 §4.1): группы-маркеры «Расширенные».
_ADVANCED_GROUPS: frozenset[str] = frozenset(
    # Раунд 10.4 (C-3): dream/nostalgia вынесены из advanced-групп — их
    # рубильники размечены basic явно (_MEMORY progressive_level);
    # группы памяти/графа остаются advanced по умолчанию.
    {"limits_memory", "limits_graph", "limits_rag", "flags_memory",
     "memory_infinite"}
)

# Строковые маркеры pg_key для правила «Расширенные» (F-11 §4.1).
_ADVANCED_KEY_MARKERS: tuple[str, ...] = (
    "search_top_k", "vector", "graph", "rag", "retr", "timeout", "context",
    "summary_length", "budget", "dedup", "ttl", "window", "density", "chunk",
)


@dataclasses.dataclass(frozen=True)
class ParamSpec:
    """Одна запись реестра параметров."""

    settings_field: str | None   # имя поля Settings (None → env-only/PG-only)
    env_name: str | None         # имя env-переменной (None → PG-only сид)
    category: str | None         # категория bot_settings; None = infra
    title_ru: str
    type: str                    # str | int | float | bool | json
    secret: bool = False
    # 84.24 (дельта 02.09.2026): группа рендера (id из GROUPS) и простое
    # описание «на что влияет» — фронт админки группирует карточки.
    group: str = ""
    description: str = ""
    code_source: str | None = None  # "module.attr" — код-канон (prompts)
    pg_id: str | None = None        # явный PG-ключ (PG-only записи)
    # Эпик 04.09.2026 (3.1/FR-28): признак виджета рендера для фронта.
    # "" (дефолт) | "keyvalue" (JSON-объект «ключ→значение» — KV-редактор).
    widget: str = ""
    # Раунд 10 (F-11 §4.1): уровень прогрессивного раскрытия для TMA.
    # ""/basic | "advanced" (пустое = basic; явный advanced — по правилу
    # resolve_progressive_level либо ручной разметки).
    progressive_level: str = ""
    # Раунд 10.4 (B-7): опции выпадающего списка (widget == "select");
    # len(options) == len(labels); None по умолчанию — старые записи
    # без изменений (widget ""/keyvalue — как раньше).
    select_options: tuple[str, ...] = ()
    select_labels: tuple[str, ...] = ()
    # Раунд 10.23 (F2, ADR-1023-2): ключ остаётся в реестре (права/пины), но
    # не показывается в UI-каталоге (внутренний: миграция/совместимость).
    hidden: bool = False
    # Раунд 10.23 (F8, ADR-1023-8 D3): аддитивная разметка стадии System 2
    # ("synthesizer" | "verbalizer" | "mode" | None) — UI группирует элементы
    # внутри карточки модуля на «Синтезатор (Логика)» / «Вербализатор
    # (Характер)». На GROUPS/TAB_RULES/счётчики не влияет.
    stage: str | None = None
    # RLR-05-ADMIN (REMOVE-LEGACY-REPHRASING v2.0 §6.2): класс миграции
    # параметра снятого rephrasing-пути ("" — вне миграции). Аддитивные поля:
    # UI-волна (UR-F/PVR) читает их, чтобы не рисовать мёртвых переключателей.
    migration_class: str = ""
    migration_consumer: str = ""
    migration_ui: str = ""
    # SELF-DIAG-01 D4-B: канонический repo identity — глобальная настройка.
    # Категория flags исторически per-chat; этот флаг запрещает чатовый
    # override (POST chat-scope → 422), не меняя категорию/группу/вкладку.
    global_only: bool = False
    # SELF-DIAG-01 (`SD1-D2-23`, ТЗ §9.1): явный тип чувствительности —
    # одно из SENSITIVITY_VALUES. Пустое значение допустимо только для
    # легаси-строк: `_build_registry` фиксирует для них выведенный тип и
    # помечает источник (`sensitivity_source == legacy_derivation`). Новые
    # параметры/провайдеры регистрируются через `register_param`, который
    # требует явный тип (иначе `ParamSensitivityRequired`).
    sensitivity: str = ""
    sensitivity_source: str = ""
    #: SHOP-UNIVERSAL-SCOPE-01: явная политика делегирования параметра в
    #: поручениях (allowed / read_only / forbidden). Пустое значение —
    #: выводится консервативно из категории/секретности/скрытости/per_chat.
    task_delegation: str = ""
    #: SHOP-UNIVERSAL-PARAMS-01: владелец блока на странице настроек PERMsoc.
    #: UI не хранит отдельный список ключей: запись каталога сама относит
    #: новый параметр к нужному владельцу; пустое значение — fallback по
    #: group (или отдельный блок «Прочие настройки PERMsoc», если группа не
    #: назначена ни одному владельцу).
    permsoc_owner: str = ""

    def __post_init__(self) -> None:
        delegation = str(self.task_delegation or "")
        if delegation and delegation not in TASK_DELEGATION_VALUES:
            raise ParamSensitivityError(
                f"unknown task_delegation {delegation!r} for {self.pg_key}")
        declared = str(self.sensitivity or "")
        if declared and declared not in SENSITIVITY_VALUES:
            raise ParamSensitivityError(
                f"unknown sensitivity {declared!r} for {self.pg_key}")
        expected = derived_sensitivity(self.category, self.secret)
        if declared and declared != expected:
            # Противоречивые метаданные — не «одно из двух», а ошибка:
            # иначе новый провайдер мог бы объявить несекретный тип и тихо
            # обойти защиту.
            raise ParamSensitivityError(
                f"sensitivity {declared!r} contradicts catalog class "
                f"{expected!r} for {self.pg_key}")
        if self.sensitivity_source and not declared:
            raise ParamSensitivityError(
                f"sensitivity source without sensitivity for {self.pg_key}")

    @property
    def resolved_sensitivity(self) -> str:
        """Действующий тип записи (объявленный либо легаси-выведенный)."""
        return str(self.sensitivity or "") or derived_sensitivity(
            self.category, self.secret)

    @property
    def is_secret_value(self) -> bool:
        """Значение записи — секрет по КАНОНИЧЕСКОМУ типу.

        Единственный предикат для сбора известных runtime-секретов:
        легаси-флаг `secret` остаётся подсказкой каталога (per-chat/UI), но
        не решает, надо ли защищать значение. Иначе новый провайдер с
        `sensitivity=SECRET_VALUE` и `secret=False` не попадал бы в набор
        известных секретов, и `sanitize` пропускал бы его токен.
        """
        return self.resolved_sensitivity == SENSITIVITY_SECRET

    @property
    def is_protected(self) -> bool:
        """Значение записи не выдаётся диагностикой (секрет/промпт)."""
        return self.resolved_sensitivity in (SENSITIVITY_SECRET,
                                             SENSITIVITY_PROMPT_CONTENT)

    @property
    def pg_key(self) -> str:
        """Ключ bot_settings: {category}.{snake_name}."""
        if self.pg_id:
            return self.pg_id
        base = (self.settings_field or self.env_name or "").lower()
        return f"{self.category}.{base}" if self.category else base

    @property
    def per_chat(self) -> bool:
        """Раунд 10 (F-7 §4.4, Q5): параметр переносим на уровень чата.

        per_chat = (category ∈ {prompts, limits, flags, reactions, content,
        memory}) and (secret == False). models.* и keys.* — строго
        глобальные (маршрутизация/секреты; BYOK даёт пер-чат только ключ,
        не модель). ``global_only`` — точечное исключение для канонических
        process-wide настроек внутри per-chat категории.
        """
        if self.global_only:
            return False
        return (self.category in _PER_CHAT_CATEGORIES) and not self.secret

    @property
    def migratable(self) -> bool:
        """Экспортируется в bot_settings миграцией (категория задана)."""
        return self.category is not None


@dataclasses.dataclass(frozen=True)
class GroupSpec:
    """84.24.1: группа параметров для фронта (карточка-группа)."""

    id: str            # slug "{category}_{noun}", уникален глобально
    category: str      # категория bot_settings (prompts/models/...)
    title_ru: str      # заголовок группы
    description: str   # 1-2 предложения простым русским
    order: int         # порядок рендера ВНУТРИ категории (1, 2, 3...)


@dataclasses.dataclass(frozen=True)
class MigrationRow:
    """RLR-05-ADMIN: строка migration manifest снятого rephrasing-пути.

    `kind`: "catalog" (ключ есть в REGISTRY), "env" (env-only ClassVar
    config/settings.py) или "behaviour" (снятое поведение без отдельного
    параметра; `former_control` — что им управляло раньше).
    """

    name: str
    kind: str
    migration_class: str
    consumer: str            # реальный потребитель в рантайме ("" нет)
    ui: str                  # что админка показывает владельцу
    former_control: str = ""
    note: str = ""
    # Фактическое состояние КОДА на этом кандидате (не целевое). Нужно,
    # чтобы манифест не выдавал ещё живой post-L2 reroll за уже снятый:
    # снятие выполняет RLR-04, а класс строки остаётся целевым.
    current_state: str = ""


# ── RLR-05-ADMIN: migration manifest (источник истины для UI-волны) ────────
# JSON-зеркало: plans/features/remove-legacy-rephrasing/migration-manifest.json
# (тест test_rlr_admin_manifest.py проверяет паритет). UI (UR-F/PVR) обязан
# показывать только `ui`-формулировки: «Единое написание ответа», «Сохранение
# исходного смысла при явном редактировании», «Техническая очистка сообщений»,
# без панели машинных флагов.
LEGACY_REPHRASING_MIGRATION: tuple[MigrationRow, ...] = (
    # --- gateway/retry-переключатели снятого пути -------------------------
    MigrationRow(
        "SYSTEM2_DIRECT_ENABLED", "env", MIGRATION_DEPRECATED_COMPAT,
        consumer="нет в новом маршруте: config.settings."
                 "resolve_legacy_rephrasing_env_flag() всегда возвращает "
                 "False; RLR-02 удаляет сам call site",
        ui="не показывать; старое значение .env читается без ошибки и "
           "игнорируется (истории/ревизий у ключа нет — env-only)",
        note="false/0/null/true одинаково не включают двойной Writer"),
    MigrationRow(
        "prompts.direct_chat_synthesizer_system_prompt", "catalog",
        MIGRATION_DEPRECATED_COMPAT,
        consumer="нет в новом маршруте: _synthesize_direct_answer отключён "
                 "(SYSTEM2_DIRECT_ENABLED резолвится False), reader удаляет "
                 "RLR-02",
        ui="не показывать в Prompt Library; текст и история остаются "
           "читаемыми, значение не удаляется",
        note="текст промпта, factory baseline и журнал версий не меняются; "
             "вербализатор direct_chat_verbalizer_system_prompt не трогаем — "
             "его читает живой L2"),
    MigrationRow(
        "SYSTEM2_VALIDATOR_LOOP_ENABLED", "env",
        MIGRATION_RETAINED_EXPLICIT,
        consumer="services.negative_constraints.verbalize_validated — только "
                 "при form_contract (явное редактирование/перевод); свободный "
                 "L2 его не читает после RLR-04",
        ui="не показывать (env-only, вне админки)",
        note="имя историческое; клише/формат/метатекст — наблюдение, не reroll"),
    MigrationRow(
        "MCA_POSTPROCESS_FORM_GUARD_ENABLED", "catalog",
        MIGRATION_RETAINED_EXPLICIT,
        consumer="mca_gates.postprocess_form_guard_enabled → "
                 "negative_constraints form G1–G3 при наличии form_contract",
        ui="показывать как «Форм-гард явного редактирования»; не обещает "
           "перегенерацию обычного ответа",
        note="свободный ответ не переписывается и не перегенерируется"),
    MigrationRow(
        "MCA_NUMERIC_CLAIM_GUARD_ENABLED", "env",
        MIGRATION_RETAINED_EXPLICIT,
        consumer="mca_gates.numeric_claim_guard_enabled → numeric contract "
                 "внутри явной трансформации; свободный пост-эдит числа "
                 "удаляется RLR-04",
        ui="не показывать (env-only, вне админки)",
        note="структурная проверка MetricResult остаётся data-stage"),
    MigrationRow(
        "MCA_RESPONSE_FRESHNESS_GUARD_ENABLED", "env",
        MIGRATION_RETAINED_TECHNICAL,
        consumer="services.response_freshness: маркеры идемпотентности "
                 "события/доставки + наблюдение совпадения текста",
        ui="не показывать (env-only, вне админки)",
        note="reroll по совпадению текста удаляется RLR-04 (R-05); "
             "идемпотентность доставки остаётся"),
    MigrationRow(
        "EVIDENCE_EGRESS_GUARD_ENABLED", "env",
        MIGRATION_RETAINED_TECHNICAL,
        consumer="services.evidence_policy.egress_guard_enabled → "
                 "наблюдение EVIDENCE_EGRESS_CHECK (BGS-02), текст байт-в-байт",
        ui="не показывать (env-only, вне админки)",
        note="lookup/rewrite/drop уже сняты; остаётся provenance/диагностика"),
    MigrationRow(
        "EVIDENCE_ROUTING_POLICY_ENABLED", "env",
        MIGRATION_RETAINED_TECHNICAL,
        consumer="services.evidence_policy.policy_enabled → pre-Writer "
                 "маршрутизация/обязательность evidence",
        ui="не показывать (env-only, вне админки)",
        note="вход Writer'а, не пост-L2 правка"),
    # --- специализированные пайплайны (НЕ обычный free-form) ---------------
    MigrationRow(
        "SYSTEM2_FACTCHECK_ENABLED", "env",
        MIGRATION_RETAINED_SPECIALIZED,
        consumer="фактчек-конвейер: claims → evidence → verdict до "
                 "финального текста (PVR-FC)",
        ui="не показывать (env-only, вне админки)"),
    MigrationRow(
        "SYSTEM2_SUMMARY_ENABLED", "env",
        MIGRATION_RETAINED_SPECIALIZED,
        consumer="саммари/сон — отдельный продукт со своими стадиями",
        ui="не показывать (env-only, вне админки)"),
    # --- технические guard'ы/идемпотентность (не удалять по слову guard) --
    MigrationRow(
        "TELEGRAM_SEND_GUARD_ENABLED", "env",
        MIGRATION_RETAINED_TECHNICAL,
        consumer="services.outgoing_guard.sanitize_outgoing — удаление "
                 "настоящих машинных маркеров перед отправкой",
        ui="не показывать (env-only, вне админки)"),
    MigrationRow(
        "MCA_EGRESS_GUARD_ENABLED", "env",
        MIGRATION_RETAINED_TECHNICAL,
        consumer="mca_gates.egress_guard_enabled — loopback/SSRF-контроль",
        ui="не показывать (env-only, вне админки)"),
    MigrationRow(
        "MCA_TOOL_DELIVERY_GUARD_ENABLED", "env",
        MIGRATION_RETAINED_TECHNICAL,
        consumer="mca_gates.tool_delivery_guard_enabled — идемпотентность "
                 "доставки инструмента",
        ui="не показывать (env-only, вне админки)"),
    MigrationRow(
        "MCA_SEND_RECHECK_ENABLED", "catalog",
        MIGRATION_RETAINED_TECHNICAL,
        consumer="mca_gates.send_recheck_enabled — проверка повторной "
                 "отправки одного логического события",
        ui="показывать как техническую защиту от повторной отправки; "
           "не обещает переписывание текста"),
    MigrationRow(
        "MCA_CONTEXT_ANSWER_CACHE_ENABLED", "env",
        MIGRATION_RETAINED_TECHNICAL,
        consumer="mca_gates.context_answer_cache_enabled — кэш ответов "
                 "контекста/идемпотентность",
        ui="не показывать (env-only, вне админки)"),
    MigrationRow(
        "ANTICLICHE_MAX_PATTERNS", "catalog",
        MIGRATION_RETAINED_TECHNICAL,
        consumer="детектор клише: только диагностика/наблюдение, "
                 "не перегенерация (anti_cliche_retries == 0)",
        ui="показывать как лимит детектора; не обещает повторную генерацию"),
    # --- снятые поведения без отдельного параметра ------------------------
    MigrationRow(
        "system2_direct_two_call", "behaviour", MIGRATION_REMOVED,
        consumer="нет: путь недостижим, флаг резолвится False",
        ui="нет переключателя",
        former_control="SYSTEM2_DIRECT_ENABLED",
        note="RLR-02 удаляет _synthesize_direct_answer и его call sites",
        current_state="code site ещё присутствует, но недостижим "
                      "(SYSTEM2_DIRECT_ENABLED=False при любом env); "
                      "удаление — RLR-02"),
    MigrationRow(
        "duplicate_text_regeneration", "behaviour", MIGRATION_REMOVED,
        consumer="нет (снято RLR-04: duplicate_guard_retry и текстовый "
                 "reroll удалены из direct_chat_service; дубль доставки "
                 "ловит идентичность события, не текст)",
        ui="нет переключателя",
        former_control="MCA_RESPONSE_FRESHNESS_GUARD_ENABLED",
        note="RLR-04/R-05: два разных события могут дать одинаковый текст — "
             "он доставляется как написан",
        current_state="removed (RLR-04, rlr/dcs-postprocess)"),
    MigrationRow(
        "form_freeform_retry", "behaviour", MIGRATION_REMOVED,
        consumer="нет",
        ui="нет переключателя",
        former_control="SYSTEM2_VALIDATOR_LOOP_ENABLED",
        note="форма проверяется только при явной трансформации"),
    MigrationRow(
        "numeric_freeform_postedit", "behaviour", MIGRATION_REMOVED,
        consumer="нет для свободной речи (снято RLR-04): apply_numeric_guard "
                 "остаётся только у детерминированной lore/statistics-"
                 "сборки; расхождение в речи Writer'а — наблюдение",
        ui="нет переключателя",
        former_control="MCA_NUMERIC_CLAIM_GUARD_ENABLED",
        note="RLR-04: структурные MetricResult проверяются до Writer",
        current_state="removed (RLR-04, rlr/dcs-postprocess)"),
    MigrationRow(
        "evidence_egress_rewrite_drop", "behaviour", MIGRATION_REMOVED,
        consumer="нет (остаётся наблюдение/диагностика)",
        ui="нет переключателя",
        former_control="EVIDENCE_EGRESS_GUARD_ENABLED",
        note="BGS-02 уже исполнен в services/evidence_policy"),
    MigrationRow(
        "public_speech_cut", "behaviour", MIGRATION_REMOVED,
        consumer="нет (guard_public_text возвращает текст байт-в-байт)",
        ui="нет переключателя",
        former_control="",
        note="BGS-03: у словаря не было и нет env/config-ключа; "
             "модуль не читает файлы/env"),
    MigrationRow(
        "format_retry", "behaviour", MIGRATION_REMOVED,
        consumer="нет (формат — наблюдение; Telegram-renderer не просит LLM)",
        ui="нет переключателя",
        former_control="SYSTEM2_VALIDATOR_LOOP_ENABLED",
        note="FORMAT_GUARDS/plain_no_tables/bullet_list больше не reroll"),
    MigrationRow(
        "cliche_metatext_retry", "behaviour", MIGRATION_REMOVED,
        consumer="нет (anti-cliche/metatext — диагностические коды)",
        ui="нет переключателя",
        former_control="SYSTEM2_VALIDATOR_LOOP_ENABLED",
        note="RLR-04: наблюдение не меняет текст"),
    MigrationRow(
        "initiative.trigger_probability", "catalog",
        MIGRATION_DEPRECATED_COMPAT,
        consumer="QND-NONDET (10.11.2026): читается только как ВЕРХНЯЯ "
                 "граница вероятности публикации (p_max) в "
                 "services.quantum_publication._explicit_trigger_probability; "
                 "бинарного гейта «пробовать ли» больше нет",
        ui="скрыт из каталога (hidden): заменён параметрами "
           "limits.qnd_initiative_publication_min/max; явный пользовательский "
           "override продолжает учитываться как p_max",
        note="заводской 1.0 больше не гейт; значение не удаляется и не "
             "переписывается"),
)


def legacy_migration_manifest() -> dict:
    """RLR-05-ADMIN: нормализованный migration manifest (ключи + поведения).

    Используется тестом паритета с JSON и будущей UI-волной (UR-F/PVR).
    """
    rows = [dataclasses.asdict(row) for row in LEGACY_REPHRASING_MIGRATION]
    return {
        "schema": "admin-migration-manifest-v1",
        "feature": "remove-legacy-rephrasing",
        "slice": "RLR-05-ADMIN",
        "classes": list(MIGRATION_CLASSES),
        "keys": [row for row in rows if row["kind"] != "behaviour"],
        "behaviours": [row for row in rows if row["kind"] == "behaviour"],
    }


# ── 84.24.2: реестр групп (68 шт.; покрытие параметров категорий) ────────────
GROUPS: tuple[GroupSpec, ...] = (
    # prompts (8)
    GroupSpec("prompts_factcheck", "prompts", "Фактчек",
              "Как бот проверяет факты и оформляет проверку.", 1),
    GroupSpec("prompts_search", "prompts", "Поиск",
              "Как бот ищет в интернете и формулирует ответ.", 2),
    GroupSpec("prompts_checkup", "prompts", "Чек-ап",
              "Инструкция для ежемесячной сводки о здоровье сервера и памяти.", 3),
    GroupSpec("prompts_direct_chat", "prompts", "Прямой чат",
              "Характер и правила ответов бота в прямом общении.", 4),
    GroupSpec("prompts_summary", "prompts", "Саммари",
              "Как бот пересказывает разговоры и каналы.", 5),
    GroupSpec("prompts_youtube", "prompts", "YouTube",
              "Пересказ видео по ссылке.", 6),
    GroupSpec("prompts_web", "prompts", "Веб-страницы",
              "Пересказ страниц по ссылке.", 7),
    GroupSpec("prompts_memory", "prompts", "Память и граф знаний",
              "Промпты извлечения и сжатия фактов для долгой памяти.", 8),
    # prompts (9; раунд 10.23, F8/ADR-1023-8): общий блок режимов Вербализатора.
    GroupSpec("prompts_verbilizer", "prompts", "Вербализатор: режимы",
              "Режимы подачи ответа: Casual / Serious / Deep Research.", 9),
    # prompts (10; MEME-PIPELINE-REFactor-01 §3 ТЗ, P2): «Инициатива: мемы» —
    # два РЕДАКТИРУЕМЫХ промпта мем-пайплайна (этап B «прикол» и шаблон
    # картинки этапа C). Вкладка — «Промпты» (catch-all `(CATEGORY_PROMPTS,
    # None)`), отдельного экрана не заводим.
    GroupSpec("prompts_initiative_meme", "prompts", "Инициатива: мемы",
              "Как бот придумывает прикол из выжимки и какой шаблон промпта "
              "уходит генератору картинок.", 10),
    # models (8)
    GroupSpec("models_main", "models", "Основная модель",
              "Главная нейросеть бота: адрес и название модели.", 1),
    GroupSpec("models_fallback", "models", "Фолбэк-модель",
              "Запасная нейросеть — когда основная недоступна.", 2),
    GroupSpec("models_embeddings", "models", "Отпечатки текста и длина",
              "Модель «отпечатков» текста для поиска по памяти + подсчёт длины.", 3),
    GroupSpec("models_llm_timeouts", "models", "Таймауты и повторы",
              "Сколько ждать ответ нейросети и как повторять при сбоях.", 4),
    GroupSpec("models_llm_guard", "models", "Бюджет и защита от сбоев",
              "Страховка от зависших запросов: жёсткий лимит и «рубильник».", 5),
    GroupSpec("models_extra_providers", "models", "Дополнительные провайдеры",
              "Groq — голосовые, OpenRouter — пересказы видео.", 6),
    # MODEL-ROUTING-UX-01: общая текстовая цепочка служебных задач. Ключи
    # остаются в keys_llm, чтобы сохранить действующий секретный ACL-контур.
    GroupSpec("models_service", "models", "Служебная модель",
              "Основная и резервная модели для планирования, анализа, памяти и "
              "прочих внутренних текстовых задач.", 7),
    GroupSpec("models_video_summary", "models", "Видео-выжимка (OpenRouter)",
              "Модели, которые смотрят видео сами, и таймаут выжимки.", 8),
    # models (9; раунд 10.23, F5/ADR-1023-5 §D5): генерация изображений.
    GroupSpec("models_images", "models", "Генерация изображений",
              "Адрес, модель и режим запроса к провайдеру генерации картинок.", 9),
    # models (10; раунд 10.43, MCA-19/ADR-1028-19 D5): модель распознавания
    # изображений. Пусто → маршрут наследует основную диалоговую модель.
    GroupSpec("models_vision", "models", "Распознавание изображений",
              "Отдельная модель для понимания картинок: адрес сервера и "
              "название модели. Пусто — используется основная нейросеть.", 11),
    # ASAP-2 round1027 (§13/§14, ADR-1027-10 D11): слоты моделей Hybrid-саммари
    # (L1-Кластеризатор / L2-Писатель). Пусто — наследуют основную модель.
    GroupSpec("models_summary_hybrid", "models", "Hybrid Summary: модели L1/L2",
              "Отдельные модель и адрес для каждого шага новой статьи-саммари. "
              "Пусто — наследуется основная нейросеть.", 10),
    # keys (7)
    GroupSpec("keys_llm", "keys", "Основная нейросеть",
              "Пароли доступа к основной и запасной нейросети.", 1),
    GroupSpec("keys_groq", "keys", "Groq",
              "Ключ распознавания голосовых.", 2),
    GroupSpec("keys_openrouter", "keys", "OpenRouter",
              "Ключ пересказов видео и страниц.", 3),
    GroupSpec("keys_search", "keys", "Поиск: подключения",
              "Ключи поисковых провайдеров: модуль «Поиск», «Поисковики».", 4),
    GroupSpec("keys_youtube", "keys", "YouTube: прокси и пропуска",
              "Прокси и сохранённые пропуска браузера для субтитров YouTube.", 6),
    GroupSpec("keys_media", "keys", "Медиа-шара",
              "Секрет подписи временных ссылок на видео (раунд 3).", 7),
    # keys (8; раунд 10.23, F5/ADR-1023-5 §D5): ключ генерации изображений.
    GroupSpec("keys_images", "keys", "Генерация изображений: ключ",
              "Ключ провайдера генерации картинок (GET-режим работает без ключа).", 8),
    # keys (9; раунд 10.43, MCA-19/ADR-1028-19 D5): ключ модели распознавания
    # изображений (маска; пустое поле = оставить сохранённый).
    GroupSpec("keys_vision", "keys", "Распознавание изображений: ключ",
              "Ключ отдельной модели распознавания картинок. Хранится маской; "
              "пусто — используется ключ основной нейросети.", 10),
    # ── ASAP 7 (F2, §1.6): слот модели L1 Planner блока Direct (прецедент
    # Hybrid Summary слотов). Пусто — наследует основную модель (honest
    # inherit; effective source виден в UI и аналитике).
    GroupSpec("models_direct_l1", "models", "Direct: модель планировщика (L1)",
              "Отдельные модель и адрес для шага планирования ответа в "
              "прямом чате (L1 Planner). Пусто — наследуется основная "
              "нейросеть.", 12),
    # keys (9; раунд 10.37, MCA-10a/ADR-1028-14 D8, ТЗ §14.4): подключение
    # квантового источника случайности (ANU Quantum Numbers) — endpoint/
    # ключ/партия/тип/таймаут/watermark/buffer; ключ — секрет (маска).
    GroupSpec("keys_random", "keys", "Случайность: подключение источников",
              "Подключение квантовых источников: ANU (адрес, ключ, партия) и "
              "IBM Quantum Platform (отдельные key/CRN, instance/region, "
              "канал). Секреты хранятся маской; подписка не оформляется "
              "автоматически, конкретный QPU не задаётся.", 9),
    # ── limits (28; раунд 10.6 T-1180/T-1208) ──────────────────────────────
    # Расщепления: limits_media→4, limits_persons→2, limits_youtube_web→2,
    # limits_cooldowns→растворена, limits_chat_budgets→+limits_rag.
    GroupSpec("limits_alan", "limits", "Леха: лимиты",
              "Частота ответов и приветствий Лехи.", 1),
    GroupSpec("limits_kostik", "limits", "Костик: лимиты",
              "Вероятность ответа Костика.", 2),
    GroupSpec("limits_media_permsoc", "limits", "Медиа-реакции (PERMsoc)",
              "Частота гифок/фото, паузы common-медиа, Оля.", 3),
    GroupSpec("limits_mimic", "limits", "Мимикрия",
              "Правила передразнивания: минимальная длина и паузы.", 4),
    GroupSpec("limits_deadpage", "limits", "Dead page",
              "Подписи, паузы и повторы постов dead page.", 5),
    GroupSpec("limits_summary", "limits", "Саммари",
              "Окно сбора, паузы и интервалы генерации (общая инфраструктура).", 6),
    # ── ASAP-2 round1027 (mca-asap2-summary-pipeline, §13/§14, ADR-1027-10
    # D11): две секции Summary — Hybrid (качественная Article) и Legacy
    # (надёжный fallback с Telegram PARTS). Настройки НЕ смешиваются (§21).
    GroupSpec("limits_summary_hybrid", "limits", "Hybrid Summary: длина статьи и контекст",
              "Мягкие цели длины, режим и бюджет контекста нового (Hybrid) "
              "пайплайна. К Legacy-лимитам не относятся.", 34),
    GroupSpec("limits_summary_legacy", "limits", "Legacy Summary: контекст и части Telegram",
              "Бюджет текста и максимум частей Telegram сообщения у обычного "
              "(Legacy) саммари. На Hybrid-статью не влияют.", 35),
    GroupSpec("limits_search", "limits", "Поиск: лимиты",
              "Длина ответа, окно контекста и кулдаун поиска.", 7),
    GroupSpec("limits_factcheck", "limits", "Фактчек: лимиты",
              "Длина ответа, окно контекста и кулдаун фактчека.", 8),
    GroupSpec("limits_checkup", "limits", "Чек-ап: лимиты",
              "Длина ответа, потолок входящих данных и кулдаун.", 9),
    GroupSpec("limits_transcribe", "limits", "Транскрипт: лимиты",
              "Сколько и как долго можно расшифровывать голосовые и видео.", 10),
    GroupSpec("limits_video_summary", "limits", "Выжимка видео: лимиты",
              "Минимум текста для выжимки, публикация и срок жизни медиа-шары.", 11),
    GroupSpec("limits_media_download", "limits", "Скачивание медиа: лимиты",
              "Кулдаун скачивания видео по ссылке.", 12),
    GroupSpec("limits_youtube", "limits", "YouTube: лимиты",
              "Длина пересказа и кулдаун YouTube.", 13),
    GroupSpec("limits_web", "limits", "Веб-страницы: лимиты",
              "Длина пересказа и кулдаун веб-страниц.", 14),
    GroupSpec("limits_chat", "limits", "Прямой чат: контекст",
              "Окно контекста, ветки, паузы и срок жизни записей.", 15),
    # UR-F (UR-14/UR-21.13): «стилевые якоря» из подписи сняты — секции
    # <style_anchors> в сборке ответа больше нет, подпись не обещает её.
    GroupSpec("limits_chat_behavior", "limits", "Прямой чат: поведение",
              "Частота участия (антиспам) и индикатор «печатает…».", 16),
    # ASAP-3.1 (санкция spec 10.1 #6): rename группы — tokens ≠ «слова».
    GroupSpec("limits_chat_budgets", "limits", "Прямой чат: бюджеты (токены)",
              "Как контекст делится между блоками (карта, ветка, память).", 17),
    # UR-F (UR-21.23): честная лексика «Свобода формулировок».
    GroupSpec("limits_temperature", "limits", "Свобода формулировок",
              "Насколько свободно бот подбирает слова (сэмплинг модели "
              "ответов; поиск/память/контекст не заменяет).", 18),
    GroupSpec("limits_memory", "limits", "Память",
              "Сроки хранения сообщений, фактов, бэкапов, кэша.", 19),
    GroupSpec("limits_graph", "limits", "Граф знаний",
              "Веса фактов, объединение похожих, срок жизни и квоты памяти.", 20),
    # A3/D3 (T-1208): RAG-ключи из бюджета прямого чата + дедупа RAG.
    GroupSpec("limits_rag", "limits", "Память: бюджет и повторы",
              "Доля бюджета чата на поиск по памяти и порог повторов.", 21),
    # EVOL-031: группа limits_smart_cache («Умный кэш») удалена вместе
    # с Exact Match Cache готовых ответов.
    # UR-F (UR-21.20/BGS-06.6): «Служебное» = технические ограничения
    # («Система и нагрузка»): технические ожидания очереди + интервалы.
    GroupSpec("limits_service", "limits", "Служебное (технические)",
              "Технические ожидания очереди, интервалы и кулдаун /info — "
              "обычно не трогать; safety-пределы сохранены.", 23),
    GroupSpec("limits_user_aliases", "limits", "Имена людей",
              "Как бот обращается к людям: алиас → имя → никнейм.", 24),
    GroupSpec("limits_youtube_proxy", "limits", "YouTube: прокси",
              "Настройки прокси для субтитров YouTube (коды стран, повторы).", 25),
    # limits (26; раунд 7, T-776): лор чатов
    GroupSpec("limits_lore", "limits", "Лор чатов",
              "Авто-лор: пороги окна, генерация, инжект в контекст.", 26),
    # limits (27; раунд 9, T-816/T-817): отношения (A-Life)
    GroupSpec("limits_relations", "limits", "Отношения",
              "Стадии участников: пороги msg/дней, decay, анти-откат, "
              "пересчёт и капы инжекта.", 27),
    # limits (28; раунд 10, F-10 T-896): бюджет фоновых воркеров
    GroupSpec("limits_worker", "limits", "Фоновые воркеры",
              "Дневной бюджет фона: вызовы и текст, порядок деградации, "
              "размазка тиков.", 28),
    # limits (29-30; раунд 10.19, F3/ADR-1019-3 D2): раздел «Бюджеты» —
    # бюджеты ключа чата и лимит контекста вынесены из «Прямого чата»,
    # чтобы их было видно (`limits_chat` тянул десятки контекстных ключей).
    GroupSpec("limits_chat_key", "limits", "Бюджет ключа чата",
              "Суточный лимит общего ключа для чата (интеллект): вызовы и "
              "слова (кусочки текста). 0 — чату запрещено тратить общий "
              "ключ, −1 — безлимит.",
              29),
    GroupSpec("limits_chat_context", "limits", "Лимит контекста (чат)",
              "Сколько памяти бот видит в ответе (единицы — слова, кусочки "
              "текста: фон разговора, ветка, общий бюджет). 0 — не задано "
              "(глобальный предохранитель), −1 — безлимит.", 30),
    # limits (31; раунд 10.24, F7/ADR-1024-3 D1): потолок динамических клише
    # (замаплена на вкладку prompts — рядом с карточкой монитора анти-клише).
    GroupSpec("limits_anticliche", "limits", "Анти-клише: лимиты",
              "Сколько клише забирать из источника и держать в детекторе.", 31),
    # limits (32; Эпик 2 / S1 round1026, ADR-1026-1 D1) — УДАЛЕНА
    # (ASAP-2.1, контракт (i)): группа `limits_summary_filter` упразднена
    # вместе с префильтром; санкция отрицательного Δ каталога — Architect.
    # limits (33; Раунд 10.26 A5, ADR-1026-17 D9): секция «Лимиты» на вкладке
    # «Генерация изображений» (§27) — «глобальный дневной лимит» по умолчанию
    # (`limits.image_daily_limit`); НЕ смешивается с общим бюджетом всех чатов
    # (env-only, остаётся вне каталога).
    GroupSpec("limits_images", "limits", "Лимиты",
              "Дневной лимит генерации изображений: глобальное значение по "
              "умолчанию и локальное значение конкретного чата.", 33),
    # limits (34; раунд 10.43, MCA-19/ADR-1028-19 D20): качество/размер
    # изображения, ёмкость очереди, антиспам участник/чат (владельческие
    # значения; env-потолки MCA_VISION_* клампят).
    GroupSpec("limits_vision", "limits", "Распознавание изображений: лимиты",
              "Размер изображения для распознавания, ёмкость очереди и "
              "антиспам: сколько картинок в минуту распознаётся на участника "
              "и на чат (формат «лимит/залп»).", 36),
    # limits (37; ASAP 7 F3, §3.2): лимиты модуля «Инициатива» (mod_initiative).
    GroupSpec("limits_intent", "limits", "Инициатива: лимиты",
              "Размер батча heartbeat-скана, попыток на намерение, кандидатов "
              "на решение, срок хранения архива и пауза после «не тот момент».",
              37),
    # limits (39; QND-NONDET, owner corrective 2026-11-10): пер-чатовое
    # квантовое расписание смысловой проверки и вероятность публикации.
    # Показывается в СУЩЕСТВУЮЩИХ вкладках «Инициатива» и «Ностальгия»
    # (новой страницы/вкладки нет — правило in-place).
    GroupSpec("limits_qnd", "limits", "Квантовая недетерминистика",
              "Границы интервалов следующей смысловой проверки (ностальгия и "
              "инициатива), поправки на активность/тишину/бюджет и веса "
              "вероятности публикации. Каждое значение — реальный параметр: "
              "сам момент проверки выбирает квантовое значение, а не "
              "фиксированный интервал.", 39),
    # limits (40; QND-NONDET): те же квантовые параметры, но на вкладке
    # «Ностальгия» — группа-рендер (одна группа = одна вкладка в правилах
    # TAB_RULES; pg_id остаются `limits.qnd_*`).
    GroupSpec("limits_qnd_nostalgia", "limits",
              "Квантовое расписание ностальгии",
              "Границы интервала до следующей самостоятельной проверки "
              "ностальгии и допустимая вероятность публикации. Момент "
              "выбирает квантовое значение в этих границах.", 40),
    # ── ASAP 7 (F2, §1.6): лимиты L1 Planner (вкладка mod_direct) —
    # температура/таймаут/JSON-бюджет/кап контекста. Прецедент
    # limits_summary_hybrid (отдельная группа лимитов своего контура).
    GroupSpec("limits_direct_l1", "limits", "Direct: планировщик (L1): лимиты",
              "Температура, таймаут, бюджет ответа планировщика и потолок его "
              "контекста. Отдельные лимиты шага планирования, на основной "
              "ответ не влияют.", 38),
    # ── flags (19; раунд 10.6 T-1201/T-1180) ───────────────────────────────
    # flags_modules(9) → 7 групп + checkup-флаг в flags_service;
    # flags_chat_behavior(11) → 3 группы; +3 master-флага (D1/A1).
    GroupSpec("flags_module_summary", "flags", "Модуль: Саммаризация",
              "Рубильники модуля саммари и стриминга пересказов.", 1),
    GroupSpec("flags_module_direct", "flags", "Модуль: Прямые ответы",
              "Рубильники прямых ответов бота и поведения в чате.", 2),
    GroupSpec("flags_module_factcheck", "flags", "Модуль: Фактчек",
              "Мастер-рубильник модуля проверки фактов.", 3),
    GroupSpec("flags_module_search", "flags", "Модуль: Поиск",
              "Мастер-рубильник модуля интернет-поиска и реранкинга.", 4),
    # LP-12-B (§12.6): секция «Социальные источники» внутри вкладки «Поиск».
    # Порядок 11 (свободный после снятого «Умного кэша»); в самой вкладке
    # соседствует с flags_module_search, новых вкладок/мастеров нет.
    GroupSpec("flags_social_sources", "flags", "Социальные источники",
              "Публичные социальные источники: секция и реально "
              "подключённые платформы.", 11),
    GroupSpec("flags_module_transcribe", "flags", "Модуль: Транскрипт",
              "Мастер-рубильник распознавания голосовых и видео.", 5),
    GroupSpec("flags_module_video_summary", "flags", "Модуль: Выжимка видео",
              "Мастер-рубильник пересказа видео.", 6),
    GroupSpec("flags_module_media_download", "flags", "Модуль: Скачивание медиа",
              "Рубильники скачивания видео и движка yt-dlp.", 7),
    GroupSpec("flags_module_web", "flags", "Модуль: Веб-страницы",
              "Мастер-рубильник пересказа веб-страниц.", 8),
    GroupSpec("flags_summary", "flags", "Саммари: доступ и стриминг",
              "Стриминг пересказов и доступ по списку/админу.", 9),
    # UR-F (UR-14/UR-16): подпись без снятых механизмов (якоря/настроение).
    GroupSpec("flags_chat_behavior", "flags", "Поведение в чате",
              "Конспект разговора, importance-удержание, индикатор набора.", 10),
    # EVOL-031: группа flags_smart_cache («Умный кэш: рубильник») удалена
    # вместе с Exact Match Cache готовых ответов.
    GroupSpec("flags_throttle", "flags", "Троттлинг",
              "Общие лимиты частоты запросов между smart-модулями.", 12),
    GroupSpec("flags_service", "flags", "Служебное",
              "Технические рубильники (база, защита нейросети, метрики) — обычно не трогать.", 13),
    # flags (14; ре-дизайн 10.2, BUG-3, spec §10 B): рубильники PERMsoc
    GroupSpec("flags_permsoc", "flags", "Функции PERMsoc: рубильники",
              "Мастер-дефолт PERMsoc и под-флаги Оли/мимикрии.", 14),
    # A1/T-1182: поведенческие рубильники персон PERMsoc.
    GroupSpec("flags_permsoc_behavior", "flags", "PERMsoc: поведение персон",
              "Reply-блок Лехи и постинг dead page при вступлении.", 15),
    GroupSpec("flags_media", "flags", "Медиа и Оля",
              "Капшены, репосты, реакция Оли на видео, common-медиа.", 16),
    GroupSpec("flags_memory", "flags", "Память и граф знаний",
              "Механизмы запоминания: извлечение, дедуп, бэкапы, кэш.", 17),
    # flags (18; раунд 7, T-776): лор чатов
    GroupSpec("flags_lore", "flags", "Лор чатов",
              "Рубильники лора чатов: воркер, авто-генерация, инжект.", 18),
    # flags (19; раунд 9, T-816/T-817): отношения (A-Life)
    GroupSpec("flags_relations", "flags", "Отношения",
              "Глобальный рубильник тона по стадиям участников.", 19),
    # flags (20; раунд 10.23, F5/ADR-1023-5 §D5): генерация изображений.
    GroupSpec("flags_module_images", "flags", "Модуль: Генерация изображений",
              "Главный тумблер модуля генерации изображений (вкладка "
              "«Генерация изображений» раздела «Модули»).", 20),
    # flags (26; раунд 10.43, MCA-19/ADR-1028-19 D16/D17): главный тумблер
    # модуля распознавания изображений (requested; effective — производный
    # статус, см. services/mca_vision.py::resolve_effective_state).
    GroupSpec("flags_module_vision", "flags", "Модуль: Распознавание изображений",
              "Главный тумблер модуля распознавания изображений (вкладка "
              "«Распознавание изображений» раздела «Модули»). Выключено — "
              "картинки не разбираются, сохранённые разборы читаются офлайн.", 26),
    # ASAP5 §22 (REQ-ADMIN-TYPES): подраздел «Типы медиа» того же раздела
    # (вторая flags-группа вкладки mod_vision; отдельного GIF-модуля,
    # панели стикеров и второго Vision-раздела нет).
    GroupSpec("flags_vision_media_types", "flags", "Типы медиа",
              "Какие типы медиа модуль распознавания разбирает автоматически: "
              "фото и документы, статические стикеры, GIF и анимации, "
              "анимированные и видеостикеры, превью видео. Заводские значения "
              "включены; главный тумблер Vision сохраняет приоритет.", 31),
    # flags (21; раунд 10.24, F21/ADR-1024-22 D1): master-рубильник бюджетов.
    GroupSpec("flags_module_budgets", "flags", "Модуль: Бюджеты",
              "Главный тумблер бюджетов: выключение лимитов целиком (direct и "
              "фон, усечение контекста). Учёт статистики ведётся всегда.", 21),
    # flags (22; Эпик 2 / S1 round1026, ADR-1026-1 D1) — УДАЛЕНА
    # (ASAP-2.1, контракт (i)): группа `flags_summary_filter` упразднена
    # вместе с префильтром; санкция отрицательного Δ каталога — Architect.
    # flags (23; раунд 10.26 A7, ADR-1026-20 D6/§48): секция «Принятие
    # решений» внутри mod_direct — ровно 3 тумблера (молчание/реакции).
    GroupSpec("flags_decision_making", "flags", "Принятие решений",
              "Когда бот отвечает, ставит реакцию или молчит: незначимые "
              "обращения, реакции вместо текста, короткие ответы к своим "
              "изображениям, автономные ответы и Silent-подтверждение.", 23),
    # ── ASAP-2 round1027 (§13/§14, ADR-1027-10 D11): тумблеры двух контуров
    # Summary. Hybrid — основной пайплайн + Recovery (repair/retry); Legacy —
    # аварийный fallback. ЕДИНСТВЕННЫЙ ключ «Fallback to Legacy» — в секции
    # LEGACY (дубль в двух секциях запрещён §13:2451–2452).
    GroupSpec("flags_summary_hybrid", "flags", "Hybrid Summary: рубильники",
              "Основной пайплайн статьи-саммари и его восстановление: локальный "
              "ремонт ответа кластеризатора и одна исправляющая повторная попытка.",
              24),
    GroupSpec("flags_summary_legacy", "flags", "Legacy Summary: fallback",
              "Обычное текстовое саммари как страховка: если Hybrid не справился, "
              "пользователь всё равно получит пересказ.", 25),
    # ── flags (28; ASAP 7 F3, §3.2): рубильники модуля «Инициатива»
    # (вкладка mod_initiative). Product-оси §3.3; env-kill-switches K1–K4
    # остаются аварийными (AND-гейт, effective = env AND product).
    GroupSpec("flags_intent", "flags", "Модуль: Инициатива",
              "Рубильники проактивных намерений: мастер-тумблер модуля, "
              "heartbeat due-скана, инициативные решения и проверка перед "
              "отправкой. Аварийные env-рубильники MCA_* действуют независимо.",
              27),
    # ── flags (29; ASAP 7 F4, §3.2): подмодуль «Истории и эпизоды»
    # (parent «Память», вкладка memory_rag). Product-оси §3.3 для
    # MCA_STORIES_*/MCA_EPISODES_*; env-kill-switches остаются аварийными
    # (AND-гейт в services/mca_gates.py).
    GroupSpec("flags_stories", "flags", "Модуль: Истории и эпизоды",
              "Рубильники витрины историй и контура эпизодов: чтение витрины, "
              "ручные действия, мастер эпизодов, фасад компилятора, "
              "продолжение и backfill. Аварийные env-рубильники MCA_* "
              "действуют независимо.", 29),
    # ── flags (30; ASAP 7 F4, §3.2): подмодуль «Характер» (SelfModel /
    # character evolution, parent Persona/Досье; вкладка permsoc,
    # Advanced-размещение). Product-оси 7 env-осей mca-18.
    GroupSpec("flags_character", "flags", "Модуль: Характер (SelfModel)",
              "Рубильники эволюции характера: модель себя, правила черт, "
              "миграция legacy-черт, слои характера, речь характера, scope "
              "стиля и форм-гард постобработки. Advanced: обычно не трогать. "
              "Аварийные env-рубильники MCA_* действуют независимо.", 30),
    # ── flags (29; ASAP 7 F2, §1.6): тумблеры L1 Planner (mod_direct).
    # master ON; env DIRECT_L1_ENABLED — аварийный kill-switch (AND-семантика
    # §4.3: effective = env AND product).
    GroupSpec("flags_direct_l1", "flags", "Direct: планировщик (L1)",
              "Тумблеры шага планирования прямого чата: включение L1 Planner "
              "и разрешение fallback на основную модель при его отказе. "
              "Аварийный env DIRECT_L1_ENABLED важнее UI.", 28),
    # ── flags (22; EVOL §5 W5, 31.10.2026, review-fix B1): ПОДАЧА ответа
    # фактчека, а НЕ мастер-тумблер модуля (`flags_module_factcheck` остаётся
    # единственным мастером). Ключ `flags.factcheck_critique_section_enabled`
    # (per-chat, default ON внутри уже включённого фактчека); вкладка
    # mod_factcheck — TAB_RULES in-place. Порядковый номер 22 освободился
    # после снятия вкладки smart_cache (EVOL-031), соседей не смещаем.
    GroupSpec("flags_factcheck_delivery", "flags",
              "Подача ответа / стиль фактчека",
              "Как оформлен ответ фактчека: раздел «Критический разнос». "
              "Действует только внутри включённого модуля «Фактчек» и по "
              "умолчанию включён.", 22),
    # ── reactions (15; раунд 10.6 T-1185; 10.9: reactions_persons удалена) ──
    # Ре-дизайн 10.2, BUG-3 (spec §10 B): Telegram ID админа — отдельная
    # группа (перенос из reactions_persons).
    GroupSpec("reactions_admin", "reactions", "Админ (ID)",
              "Telegram ID админа — для особых прав и реакций бота.", 2),
    GroupSpec("reactions_deadpage", "reactions", "Dead page",
              "Канал-источник, relay-канал, папка медиа.", 3),
    GroupSpec("reactions_slavik", "reactions", "Славик",
              "Папки рандомных фото и файл гифки.", 4),
    GroupSpec("reactions_alan", "reactions", "Леха",
              "Telegram ID, юзернейм и папка видео-приветствий Лехи.", 5),
    # A2/T-1185: Костик — отдельная группа (ID).
    GroupSpec("reactions_kostik", "reactions", "Костик",
              "Telegram ID Костика — для ответов и мимикрии.", 6),
    GroupSpec("reactions_war", "reactions", "War-алерты",
              "Каналы, юзернеймы и фразы алертов.", 7),
    GroupSpec("reactions_common", "reactions", "Common-медиа",
              "Базовая папка и список danger-слов.", 8),
    GroupSpec("reactions_goodmorning", "reactions", "Утренняя рассылка",
              "Время, часовой пояс, чаты, папка медиа.", 9),
    GroupSpec("reactions_mimic", "reactions", "Мимикрия",
              "Кого передразнивать (ID «жертв»).", 10),
    GroupSpec("reactions_olya", "reactions", "Оля",
              "Папка медиа, капшены, SaveAsBot.", 11),
    GroupSpec("reactions_summary", "reactions", "Саммари",
              "Кому доступно /summary, алиасы имён, чаты.", 12),
    GroupSpec("reactions_chat", "reactions", "Прямой чат",
              "Слова-триггеры прямых обращений.", 13),
    GroupSpec("reactions_memory", "reactions", "Память",
              "Папка бэкапов памяти.", 14),
    GroupSpec("reactions_word_reactions", "reactions", "Словесные реакции",
              "Тумблеры текстовых реакций: „Вася ↔ АДМИН” и „куча → ДАЛБАЕБ”.", 15),
    # reactions (?; ре-дизайн 10.2, BUG-3, spec §10 B): реакции PERMsoc —
    # kucha-выключатель и мимикрия Лехи (перенос из word_reactions/mimic)
    GroupSpec("reactions_permsoc", "reactions", "Персонаж-реакции PERMsoc",
              "Реакции персон PERMsoc: „куча → ДАЛБАЕБ” и мимикрия Лехи.", 16),
    # content (2)
    GroupSpec("content_info", "content", "Как это работает",
              "Текст справки для пользователей.", 1),
    GroupSpec("content_media", "content", "Медиа-шара",
              "Каталог временных публикаций видео и внешний адрес.", 2),
    # memory (1; фаза 2, T-755)
    GroupSpec("memory_infinite", "memory", "Бессрочное хранение",
              "Память без сроков годности: сырьё и факты не удаляются "
              "и не сжимаются по срокам (для импорта истории).", 1),
    # memory (2; раунд 9, T-824/T-825, spec §3.6.4/Q11): «сон» (beliefs)
    GroupSpec("memory_dream", "memory", "Синтез (сон)",
              "Воркер «сна»: рубильник, окно, пороги кластеров и суточные "
              "бюджеты синтеза.", 2),
    # memory (3; раунд 9, T-826/T-827, spec §3.6.4/Q11): ностальгия
    GroupSpec("memory_nostalgia", "memory", "Ностальгия",
              "NostalgiaWorker (слой B) и маркер «золотых» при ответе "
              "(слой A): рубильники, условия тика, анти-спам, пороги.", 3),
    # memory (4; раунд 10.37, MCA-10a/ADR-1028-14 D8, ТЗ §14.4): «Случайность» —
    # выбранный источник, честный fallback и вероятности исследования.
    GroupSpec("memory_random", "memory", "Случайность",
              "Источник случайности (квантовый или локальный), честный "
              "откат при недоступности провайдера и вероятность "
              "исследования. Настройки можно менять по каждому чату.", 4),
    # memory (5; раунд 10.39, MCA-16/ADR-1028-15 D8/D9, ТЗ §25.7):
    # «Опыт и уроки» — обучение на проверенном опыте и частота разбора.
    GroupSpec("memory_experience", "memory", "Опыт и уроки",
              "Банк проверенного опыта: эпизоды, уроки и пакетный разбор. "
              "Уроки не меняют правила бота — это процедурные рекомендации.", 5),
    # temporal (1; раунд 10.44, MCA-20/ADR-1028-20 D13/§7.2): группа
    # «Временной фактчек» на существующей вкладке mod_factcheck.
    GroupSpec("temporal_factcheck", "temporal", "Временной фактчек",
              "Режим проверки по умолчанию, сроки свежести вердиктов "
              "(свежие и исторические) и доступность инструмента fact_check.",
              1),
)


# ── prompts: PG-only сиды из код-канонов (84.12.1: «в .env их НЕТ») ────────
# (pg_id, title_ru, code_source, group, description)
_PROMPTS: list[tuple] = [
    ("prompts.factcheck_system_prompt", "Системный промпт фактчека",
     "services.factcheck_prompts.FACTCHECK_SYSTEM_PROMPT", "prompts_factcheck",
     "Инструкция нейросети при проверке фактов: как оформлять ответ. Изменения применяются сразу после сохранения."),
    ("prompts.search_system_prompt", "Системный промпт поиска",
     "services.search_prompts.SEARCH_SYSTEM_PROMPT", "prompts_search",
     "Инструкция нейросети при поиске: как формулировать ответ. Изменения применяются сразу после сохранения.",
     "", "verbalizer"),
    ("prompts.summary_system_prompt", "Legacy Single-call",
     "services.summary_prompts.SYSTEM_PROMPT", "prompts_summary",
     "Legacy fallback, не основной Hybrid writer: одиночный проход резервного "
     "контура саммари. Изменения применяются сразу после сохранения."),
    # Раунд 10.23 (F6, ADR-1023-6 §Decision 2): авторский «Стиль обложки» —
    # конкатенируется с visual prompt перед image-API (F5). advanced (6-й
    # элемент кортежа — явный progressive_level).
    ("prompts.summary_cover_style", "Стиль обложки",
     "services.summary_prompts.SUMMARY_COVER_STYLE_DEFAULT", "prompts_summary",
     "Редактируемый визуальный стиль обложки Summary: конкатенируется с "
     "визуальным промптом перед генерацией изображения.",
     "advanced"),
    # EXTRA (extra-cover-style-pipeline, round1028, ADR-1028-4 D3/D11; spec
    # §4.1): per-chat ВЫБОР Style Profile (DC-5). Пусто = `Без дополнительного
    # стиля`. Реестр глобальный, выбор — per-chat. Δ каталога +1 (п.4 из 4).
    ("prompts.summary_cover_style_id", "Дополнительный стиль обложки",
     "services.summary_prompts.SUMMARY_COVER_STYLE_ID_DEFAULT",
     "prompts_summary",
     "Выбор стиля оформления обложки для этого чата. Пусто — без "
     "дополнительного стиля (только базовая генерация). Изменения "
     "применяются сразу после сохранения.",
     "advanced"),
    ("prompts.checkup_system_prompt", "Системный промпт чекапа",
     "services.checkup_prompts.CHECKUP_SYSTEM_PROMPT", "prompts_checkup",
     "Инструкция для ежемесячной сводки о здоровье сервера и памяти. Изменения применяются сразу после сохранения."),
    ("prompts.direct_chat_system_prompt", "Системный промпт прямого чата",
     "services.chat_prompts.CHAT_SYSTEM_PROMPT", "prompts_direct_chat",
     "Характер и правила ответов бота в прямом общении. Изменения применяются сразу после сохранения."),
    ("prompts.extract_system_prompt", "Промпт извлечения фактов (граф)",
     "services.summary_prompts.EXTRACT_PROMPT", "prompts_memory",
     "Инструкция, как вытаскивать факты из разговора для долгой памяти. Изменения применяются сразу после сохранения."),
    ("prompts.compress_system_prompt", "Промпт сжатия истории (глубокий уровень)",
     "services.summary_prompts.COMPRESS_PROMPT", "prompts_memory",
     "Инструкция, как ужимать старые сообщения в факты памяти. Изменения применяются сразу после сохранения."),
    ("prompts.youtube_system_prompt", "Системный промпт пересказа YouTube",
     "services.youtube_prompts.YOUTUBE_SYSTEM_PROMPT", "prompts_youtube",
     "Инструкция нейросети при пересказе видео по ссылке. Изменения применяются сразу после сохранения.",
     "", "verbalizer"),
    ("prompts.youtube_video_system_prompt", "Системный промпт пересказа видео (мультимодально)",
     "services.youtube_prompts.YOUTUBE_VIDEO_SYSTEM_PROMPT", "prompts_youtube",
     "Инструкция нейросети при пересказе видео, когда модель смотрит само видео (без субтитров).",
     "", "verbalizer"),
    ("prompts.webpage_system_prompt", "Системный промпт пересказа веб-страниц",
     "services.web_prompts.WEBPAGE_SYSTEM_PROMPT", "prompts_web",
     "Инструкция нейросети при пересказе страницы по ссылке. Изменения применяются сразу после сохранения.",
     "", "verbalizer"),
    # Раунд 10.23 (F8, ADR-1023-8): Stage-1/Stage-2 промпты (PG-редактируемые)
    # + общий блок режимов Вербализатора. Все — advanced (длинные каноны);
    # правка из UI применяется в рантайме без рестарта (hot-get в сервисах).
    ("prompts.factcheck_analyst_system_prompt", "Синтезатор фактчека (Логика)",
     "services.factcheck_prompts.FACTCHECK_ANALYST_SYSTEM_PROMPT", "prompts_factcheck",
     "Разбор тезиса и фактов в машинную справку (первый проход фактчека). Изменения применяются сразу.",
     "advanced", "synthesizer"),
    ("prompts.factcheck_verbalizer_system_prompt", "Вербализатор фактчека (Характер)",
     "services.factcheck_prompts.FACTCHECK_VERBALIZER_SYSTEM_PROMPT", "prompts_factcheck",
     "Превращает разбор фактчека в финальный текст. Изменения применяются сразу.",
     "advanced", "verbalizer"),
    # EVOL §5 (W5, 31.10.2026; review-fix B1/B2): речевая директива раздела
    # «Критический разнос» — PG-редактируемый заводской промпт (дословный текст
    # владельца, реестровый блок `factcheck.critique.directive`). Читает
    # `factcheck_prompts.resolve_critique_directive`; пустое значение = заводская
    # редакция (политика версий ADR-1013-3). Группа prompts_factcheck (та же
    # карточка «Фактчек», что у вербализатора), стадия — публичный Writer.
    ("prompts.factcheck_critique_directive", "Директива раздела «Критический разнос»",
     "services.factcheck_prompts.FACTCHECK_CRITIQUE_DIRECTIVE", "prompts_factcheck",
     "Как резко и в каком голосе бот критикует уже установленную ошибку тезиса "
     "в разделе «Критический разнос». Пусто — заводская редакция. Изменения "
     "применяются сразу.",
     "", "verbalizer"),
    # SMART-EXECUTION-RELIABILITY-01 §S13 (14.11.2026): служебная стадия
    # определения предмета фактчека. Рантайм читает ключ через
    # `resolve_prompt` (`factcheck_orchestrator`), поэтому он обязан быть в
    # каталоге: иначе `/api/config` отбивает правку как неизвестный ключ.
    # Заводской текст — код-канон S13 (значение по умолчанию не дублируется).
    ("prompts.factcheck_subject_system_prompt",
     "Системный промпт предмета фактчека",
     "services.factcheck_orchestrator.FACTCHECK_SUBJECT_SYSTEM_PROMPT",
     "prompts_factcheck",
     "Служебная машинная стадия: определяет точный предмет проверки по "
     "исходному материалу и запросу пользователя (машиночитаемый ответ). "
     "Пусто — заводская редакция. Изменения применяются сразу.",
     "", "synthesizer"),
    ("prompts.summary_editor_system_prompt", "Legacy Editor",
     "services.summary_prompts.SUMMARY_EDITOR_SYSTEM_PROMPT", "prompts_summary",
     "Legacy fallback, не основной Hybrid writer: сжимает историю в выжимку "
     "(первый проход двухпроходного Legacy). Изменения применяются сразу.",
     "advanced", "synthesizer"),
    ("prompts.summary_narrator_system_prompt", "Legacy Narrator/Рассказчик",
     "services.summary_prompts.SUMMARY_NARRATOR_SYSTEM_PROMPT", "prompts_summary",
     "Legacy fallback, не основной Hybrid writer: пересказывает выжимку "
     "живым языком (второй проход Legacy). Изменения применяются сразу.",
     "advanced", "verbalizer"),
    # Раунд 10.26 (S3, ADR-1026-5 D4): L1 «Кластеризатор» — отдельный канон
    # (§94–§95, не общий с L2); ASAP-2.1: титул §9 без ложной лексики стадий.
    ("prompts.summary_l1_clusterizer_system_prompt", "Кластеризатор (L1)",
     "services.summary_prompts.SUMMARY_L1_CLUSTERIZER_SYSTEM_PROMPT",
     "prompts_summary",
     "Структурирует исходные сообщения в темы и факты. Не пишет "
     "пользовательский текст. Изменения применяются сразу.",
     "advanced", "synthesizer"),
    # Раунд 10.26 (S5, ADR-1026-7 D3/D4): L2 «Писатель» — отдельный канон
    # (§97–§99, не общий с L1/Рассказчиком). ASAP-2.1: титул §9.
    ("prompts.summary_l2_writer_system_prompt", "Писатель статьи (L2)",
     "services.summary_prompts.SUMMARY_L2_WRITER_SYSTEM_PROMPT",
     "prompts_summary",
     "Пишет финальный текст обычного Hybrid Summary. Изменения применяются "
     "сразу.",
     "advanced", "synthesizer"),
    ("prompts.direct_chat_synthesizer_system_prompt", "Синтезатор прямого чата (Логика)",
     "services.chat_prompts.DIRECT_SYNTHESIZER_SYSTEM_PROMPT", "prompts_direct_chat",
     "Собирает выводы инструментов в справку (первый проход прямого чата). Изменения применяются сразу.",
     "advanced", "synthesizer"),
    ("prompts.direct_chat_verbalizer_system_prompt", "Вербализатор прямого чата (Характер)",
     "services.chat_prompts.DIRECT_VERBALIZER_SYSTEM_PROMPT", "prompts_direct_chat",
     "Оформляет справку прямого чата в живой ответ. Изменения применяются сразу.",
     "advanced", "verbalizer"),
    # ASAP 7 (F1, §1.3 architecture.md; ADR-1013-3) + SOUL-1 mobile-prompts
    # (2026-10-16): L1 Planner Direct. Ключ читается рантаймом
    # (`direct_chat_service._plan_direct_l1` /
    # `plan_initiative_decision` → `resolve_prompt`) и имеет ступень
    # `prompt_migrations.PROMPT_MIGRATIONS`, но записи в каталоге не имел →
    # `/api/config` его не отдавал и Prompt Library его не рендерила: ключ
    # нельзя было ни посмотреть, ни отредактировать (24 промпта в каталоге
    # против 25 читателей). Δ каталога +1 (группа/slug/TAB_RULES без
    # изменений; значение = код-канон, семантика дефолта не меняется).
    # Stage=synthesizer: первичный ЛОГИЧЕСКИЙ проход прямого чата (план
    # ответа), а не писатель — финальный текст пишет Вербализатор.
    ("prompts.direct_l1_planner_system_prompt", "L1 Planner: план ответа",
     "services.chat_prompts.DIRECT_L1_PLANNER_SYSTEM_PROMPT", "prompts_direct_chat",
     "Первичный проход прямого чата: решает, отвечать / поставить реакцию / "
     "промолчать, и каким должен быть ответ (объём, тон, структура). Сам "
     "текст ответа не пишет — его пишет Вербализатор. Изменения применяются "
     "сразу после сохранения.",
     "advanced", "synthesizer"),
    ("prompts.verbilizer_mode_casual", "Режим Casual",
     "services.prompt_style_blocks.MODE_CASUAL_BLOCK", "prompts_verbilizer",
     "Режим подачи ответа «торопливое письмо»: короткие рубленые фразы без Markdown.",
     "advanced", "mode"),
    ("prompts.verbilizer_mode_serious", "Режим Serious",
     "services.prompt_style_blocks.MODE_SERIOUS_BLOCK", "prompts_verbilizer",
     "Режим подачи ответа «грамотно, по делу»: сдержанная циничная ирония.",
     "advanced", "mode"),
    ("prompts.verbilizer_mode_deep_research", "Режим Deep Research",
     "services.prompt_style_blocks.MODE_DEEP_RESEARCH_BLOCK", "prompts_verbilizer",
     ("Режим подачи ответа «глубокий разбор»: сначала прямой ответ, детали по "
      "запросу; отчёт можно сжимать и перестраивать без потери фактов."),
     "advanced", "mode"),
    ("prompts.verbilizer_default_mode", "Резервный режим (Fallback)",
     "services.prompt_style_blocks.VERBILIZER_DEFAULT_MODE", "prompts_verbilizer",
     "Предохранитель: срабатывает только при сбое модели (зависла/нечитаемый ответ). Штатный выбор режима делает Синтезатор динамически. Изменения применяются сразу.",
     "advanced", "mode"),
    # MEME-PIPELINE-REFactor-01 (§3 ТЗ, P2): оба промпта мем-пайплайна были
    # объявлены в реестре БЕЗ `pg_key` (`ui="catalog_pending"`), ключей не было
    # в каталоге — `POST /api/config` отбивал их как неизвестные, и карточка
    # честно показывала шаблон только для чтения. Теперь это штатные
    # PG-ключи категории `prompts` (per_chat): глобально правится карточкой
    # «Промпты», в чате — карточкой мемов. Рантайм читает слои по `pg_key`
    # самого блока реестра (`meme_initiative.effective_meme_prompt`), второго
    # хранилища нет. Пустое значение слоя проваливается на следующий слой.
    ("prompts.meme_joke", "Промпт генерации прикола",
     "services.meme_initiative.MEME_JOKE_PROMPT", "prompts_initiative_meme",
     "Инструкция нейросети на этапе «прикол»: из выжимки одного чата делается "
     "короткий абсурдный прикол. Потолок длины дописывается кодом после этого "
     "текста, поэтому правка не отменяет лимит. Изменения применяются сразу.",
     "advanced"),
    ("prompts.meme_image", "Шаблон промпта картинки",
     "services.meme_initiative.MEME_IMAGE_PROMPT", "prompts_initiative_meme",
     "Шаблон промпта генерации изображения мема: прикол подставляется на место "
     "{joke} (ровно один плейсхолдер) либо дописывается в конец, если "
     "плейсхолдера нет. Изменения применяются сразу после сохранения.",
     "advanced"),
]

# ── content: PG-only ключи (84.13.2) ────────────────────────────────────────
# (pg_id, title_ru, group, description)
_CONTENT: list[tuple] = [
    ("content.info_how_it_works", "Текст «Как это работает» (rich-HTML)",
     "content_info",
     "Справка для пользователей админки. Разметка HTML — можно картинки и ссылки."),
    ("content.intelligence_guide",
     "Гайд по возможностям бота (Markdown)",
     "content_info",
     "Человекочитаемый FAQ-гайд, редактируется в админке. Markdown: заголовки, "
     "списки, ссылки, код. Рендер на фронте + санитайз DOMPurify."),
]

# ── content: PG-only строки (раунд 10, F-7 §5.2) ────────────────────────────
# (pg_id, title_ru, code_source, group, description)
_CONTENT_STR: list[tuple] = [
    ("content.no_key_reply", "Ответ «нет ключа» (sandbox)",
     "services.sandbox_reply.DEFAULT_NO_KEY_REPLY", "content_info",
     "Фраза бота, когда у чата нет своего ключа и общий недоступен. "
     "Нейросеть при этом не вызывается."),
]

# ── content: поля Settings (раунд 3 — каталог медиа-шары) ──────────────────
# (field, title_ru, type, group, description)
_CONTENT_SETTINGS: list[tuple] = [
    ("MEDIA_SHARE_DIR", "Каталог временной публикации видео", "str", "content_media",
     "Папка, куда копируются видео для пересказа «по кадрам» (вне web-статики). Относительно корня проекта."),
    ("MEDIA_PUBLIC_BASE_URL", "Внешний базовый адрес /media", "str", "content_media",
     "Публичный адрес, по которому сервис видео видит опубликованные ролики."),
]

# ── infra: остаётся в .env (84.12.1); category=None — НЕ мигрируется ───────
# (field, title_ru, type, secret)
_INFRA: list[tuple] = [
    # EPIC-SHOP-01: секрет подписи invoice payload (env-only, не в UI).
    ("SHOP_PAYLOAD_SECRET", "Секрет подписи payload магазина", "str", True),
    ("API_TOKEN", "Токен Telegram-бота", "str", True),
    ("DB_PATH", "Путь к SQLite-БД", "str", False),
    ("MEDIA_BASE", "Корневая папка медиа", "str", False),
    ("WEBAPP_URL", "URL Telegram Mini App (команда /menu)", "str", False),
    ("COBALT_API_URL", "URL self-hosted cobalt", "str", False),
    ("LOCAL_BOT_API_URL", "URL локального telegram-bot-api", "str", False),
    ("TELEGRAM_API_FILES_DIR", "Хост-путь data-dir telegram-bot-api", "str", False),
    ("DOWNLOAD_DIR", "Папка скачанных файлов", "str", False),
    ("INFO_TEXT_FILE", "Путь к info_text.md", "str", False),
    # SELF-DIAG-01 D1: локальный источник логов чекапа (env-only, без UI).
    ("CHECKUP_LOG_WINDOW_LINES", "Окно журнала чекапа, строк", "int", False),
    ("CHECKUP_LOG_UNIT", "Пин systemd-юнита чекапа (пусто — авто)", "str", False),
    # Embed-фоллбэк (EMBEDDING_FALLBACK_*): Google AI Studio OpenAI-совместимый
    # /embeddings — когда основной провайдер не отдаёт эмбеддинги (403-квоты).
    # Раунд 10.11 (ADR-1011-2): BASE_URL/API_KEY/API_KEY_2/MODEL переведены в
    # first-class каталог (models/keys) — здесь остаются только тайминги.
    ("EMBEDDING_FALLBACK_TIMEOUT_SECONDS", "Таймаут embed-фоллбэка, сек", "float", False),
    ("EMBEDDING_FALLBACK_MAX_RETRIES", "Ретраи embed-фоллбэка", "int", False),
]

# env-only infra (вне dataclass Settings): compose/инфраструктура Epic 85
# (env_name, title_ru, type, secret)
_INFRA_ENV_ONLY: list[tuple] = [
    ("POSTGRES_DSN", "DSN PostgreSQL", "str", True),
    ("POSTGRES_PASSWORD", "Пароль PostgreSQL", "str", True),
    ("POSTGRES_DB", "Имя БД postgres", "str", False),
    ("POSTGRES_USER", "Пользователь postgres", "str", False),
    ("WEB_PORT", "Порт веб-админки (uvicorn)", "int", False),
    ("LOG_RING_MAX_ENTRIES", "Размер ring-buffer логов", "int", False),
    ("UPTIME_EVENTS_RETENTION_HOURS", "Ретенция uptime_events, часов", "int", False),
    ("SENTRY_DSN", "Sentry DSN", "str", True),
    ("LOGTAIL_SOURCE_TOKEN", "Logtail source token", "str", True),
    # Раунд 10.18 (F1, ADR-1018-1 D3): US ingest host BetterStack. env-only
    # (category=None, settings_field=None, не секрет). Пусто = хендлер логов
    # не создаётся (fail-safe). REGISTRY 435 → 436.
    ("BETTERSTACK_HOST", "Хост ingest BetterStack (регион проекта)", "str", False),
    ("TELEGRAM_API_ID", "API ID my.telegram.org", "str", True),
    ("TELEGRAM_API_HASH", "API hash my.telegram.org", "str", True),
    ("COBALT_HTTP_PROXY", "Исходящий HTTP-прокси cobalt", "str", True),
]

# ── keys: секреты (ключи LLM/поиск/транскриб + прокси + cookies, 84.12.1) ──
# (field, title_ru, type, secret, group, description)
_KEYS: list[tuple] = [
    ("LLM_API_KEY", "Ключ основной нейросети", "str", True, "keys_llm",
     "Ключ основной нейросети — через него идёт почти вся работа бота. Взять: кабинет провайдера."),
    ("LLM_FALLBACK_API_KEY", "Ключ запасной нейросети", "str", True, "keys_llm",
     "Ключ запасной нейросети на случай сбоя основной. Получить: кабинет запасного провайдера."),
    # Раунд 10.11 (ADR-1011-2): embed-фоллбэки — first-class каталог
    # (были infra/category None; счётчики не растут — перенос записей).
    ("EMBEDDING_FALLBACK_API_KEY", "Ключ запасной модели памяти", "str", True,
     "keys_llm",
     "Ключ первой запасной модели «отпечатков» текста (если основная не отдаёт эмбеддинги). Получить: кабинет провайдера."),
    ("EMBEDDING_FALLBACK_API_KEY_2", "Ключ второй запасной модели памяти",
     "str", True, "keys_llm",
     "Ключ второй запасной модели «отпечатков» текста — запасной аккаунт того же провайдера. Получить: кабинет провайдера."),
    # Раунд 10.12 (OD-1, ADR-1012-1 D1): отдельный ключ primary-эмбеддингов
    # (эмбеддинги могут жить у ДРУГОГО провайдера, чем direct-чат). Пусто →
    # рантайм откатывается на keys.llm_api_key.
    ("EMBEDDING_API_KEY", "Ключ основной модели памяти", "str", True, "keys_llm",
     "Ключ провайдера основной модели «отпечатков» текста. Пусто — используется ключ основной нейросети."),
    # ASAP 4.4 (T-4880): quota-группы embedding-ключей — owner-настройка
    # (не секрет). Формат `alias:group,...` (primary/fallback_1/fallback_2/
    # extra_N). Одна группа = общая квота/billing project; независимость
    # НИКОГДА не выводится из значения ключа — только из label.
    ("EMBEDDING_QUOTA_GROUP_LABELS", "Квоты: группы ключей памяти", "str",
     False, "keys_llm",
     "Группы квот ключей «отпечатков» текста: формат «имя:группа,...», "
     "например primary:проект-а,fallback_1:проект-б,fallback_2:проект-б. "
     "Ключи одного кабинета провайдера — одна группа; независимые квоты — "
     "разные. Пусто — все ключи считаются одной безопасной группой."),
    ("TAVILY_API_KEY", "Ключ Tavily", "str", True, "keys_search",
     "Ключ интернет-поиска (Tavily) — бот ищет по нему. Получить: tavily.com."),
    ("EXA_API_KEY", "Ключ Exa", "str", True, "keys_search",
     "Ключ интернет-поиска (Exa) — резервный источник. Получить: exa.ai."),
    ("LANGSEARCH_API_KEY", "Ключ LangSearch", "str", True, "keys_search",
     "Бесплатный ключ LangSearch (без карты): общий и региональный поиск по "
     "дневной токенной квоте. Получить: langsearch.com."),
    ("DIFFBOT_TOKEN", "Токен Diffbot", "str", True, "keys_search",
     "Бесплатный токен Diffbot Web Search (без карты): независимый индекс, "
     "реальный лимит 5 запросов/мин. Получить: app.diffbot.com."),
    ("GROQ_API_KEY", "Ключ Groq", "str", True, "keys_groq",
     "Ключ сервиса Groq — им бот распознаёт голосовые сообщения. Получить: console.groq.com."),
    ("OPENROUTER_API_KEY", "Ключ OpenRouter", "str", True, "keys_openrouter",
     "Ключ сервиса OpenRouter — пересказы видео и страниц. Получить: openrouter.ai."),
    ("YOUTUBE_TRANSCRIPT_PROXY_URL", "Прокси YouTube (логин:пароль)", "str", True, "keys_youtube",
     "Адрес прокси с логином и паролем — через него бот берёт субтитры YouTube. Получить: кабинет прокси-сервиса."),
    ("YOUTUBE_TRANSCRIPT_PROXY_USERNAME", "Логин resident-прокси Webshare", "str", True, "keys_youtube",
     "Логин резидент-прокси Webshare для субтитров. Получить: webshare.io."),
    ("YOUTUBE_TRANSCRIPT_PROXY_PASSWORD", "Пароль resident-прокси Webshare", "str", True, "keys_youtube",
     "Пароль резидент-прокси Webshare для субтитров. Получить: webshare.io."),
    ("YOUTUBE_COOKIES_FILE", "Путь к файлу пропусков YouTube (Netscape)", "str", True, "keys_youtube",
     "Файл с сохранёнными пропусками браузера для YouTube. Помогает получать субтитры, обновляется вручную."),
    ("MEDIA_SHARE_SECRET", "Секрет подписи /media-ссылок", "str", True, "keys_media",
     "Секрет подписи временных ссылок на опубликованное видео. Пусто — публикация выключена, ролики пересказываются по звуку."),
    # ── Раунд 10.13 (F4, ADR-1013-1 §2.1): ключи выделенных LLM Интеллекта.
    # Пусто → рантайм-фоллбэк на keys.llm_api_key (F3, generate_worker).
    # R17: маска {configured,last4}, сырой секрет наружу не уходит. ──
    ("INTEL_HISTORY_API_KEY", "Ключ нейросети для Вех и Лора", "str", True,
     "keys_llm",
     "Ключ отдельной нейросети для исторической памяти (Вехи/Лор). Пусто — используется ключ основной нейросети."),
    ("INTEL_BG_API_KEY", "Ключ нейросети для фоновых проверок", "str", True,
     "keys_llm",
     "Ключ отдельной нейросети для фоновых проверок (оценка важности). Пусто — используется ключ основной нейросети."),
    # ── Раунд 10.14 (F8, UPD п.3, ADR-1013-1 §2.1): ключ LLM саморефлексии
    # (Экстрактор сути). Пусто → рантайм-фоллбэк на keys.llm_api_key.
    # R17: маска {configured,last4}, сырой секрет наружу не уходит. ──
    ("INTEL_REFLECTION_API_KEY", "Ключ нейросети саморефлексии", "str", True,
     "keys_llm",
     "Ключ отдельной нейросети для экстрактора сути (саморефлексия). Пусто — используется ключ основной нейросети."),
    # ── Раунд 10.23 (F5, ADR-1023-5 §D3): ключ генерации изображений.
    # Секрет: default пуст, сид/миграция значение НЕ записывают; источник —
    # .env (IMAGE_API_KEY) или PG-настройка из UI. Наружу — маска. ──
    ("IMAGE_API_KEY", "Ключ генерации изображений", "str", True, "keys_images",
     "Ключ провайдера генерации изображений. Хранится только в настройках или .env, в интерфейсе показывается маской."),
    # ── EXTRA (extra-cover-style-pipeline, round1028, ADR-1028-4 D3, spec §4.1):
    # ключ слота «Обработка стилей обложки». R17: только Connections, маска.
    ("IMAGE_STYLE_API_KEY", "Ключ обработки стилей обложки", "str", True,
     "keys_images",
     "Ключ провайдера, который редактирует обложку под стиль. Хранится только в настройках, в интерфейсе показывается маской."),
    # ── Раунд 10.43 (MCA-19, ADR-1028-19 D5/D13): ключ модели распознавания
    # изображений. Секрет: default пуст; источник — .env (VISION_API_KEY)
    # или PG-настройка из UI; маска {configured,last4}; пустое маскированное
    # поле = «оставить сохранённый» (существующий контур keys).
    ("VISION_API_KEY", "Ключ распознавания изображений", "str", True,
     "keys_vision",
     "Ключ отдельной модели распознавания картинок. Хранится только в настройках или .env, в интерфейсе показывается маской. Пусто — используется ключ основной нейросети."),
    # ── Раунд 10.37 (MCA-10a, ADR-1028-14 D8, ТЗ §14.4): подключение ANU ──
    # Квантовый источник случайности (группа keys_random, вкладка LLM
    # Провайдеры). Ключ — существующий секретный контур (маска, не отдаётся);
    # endpoint предзаполнен (owner-only, runtime origin-guard — только ANU);
    # `plan` — только описание подписки, покупка НЕ оформляется.
    ("RANDOM_QUANTUM_PROVIDER", "Источник случайности: провайдер", "str",
     False, "keys_random",
     "Информационное имя провайдера (ANU Quantum Numbers). Runtime принимает только ANU — чужой адрес отклоняется."),
    ("RANDOM_QUANTUM_ENDPOINT", "Источник случайности: адрес ANU", "str",
     False, "keys_random",
     "Адрес сервиса квантовых чисел ANU (предзаполнен). Изменяется только владельцем; запросы уходят лишь на разрешённый адрес ANU."),
    ("RANDOM_QUANTUM_API_KEY", "Источник случайности: ключ ANU", "str",
     True, "keys_random",
     "Ключ доступа к квантовым числам ANU. Хранится только в защищённом хранилище, в интерфейсе показывается маской; наружу не отдаётся."),
    ("RANDOM_QUANTUM_PLAN", "Источник случайности: тариф", "str", False,
     "keys_random",
     "Описание тарифа ANU (Trial/Paid/Custom). Только справка: автоматическая покупка или продление не выполняются."),
    ("RANDOM_QUANTUM_BATCH_LENGTH", "Источник случайности: размер партии",
     "int", False, "keys_random",
     "Сколько квантовых чисел запрашивать одной партией (1–1024). Партия копится в запасе и расходуется по мере решений."),
    ("RANDOM_QUANTUM_DATA_TYPE", "Источник случайности: тип чисел", "str",
     False, "keys_random",
     "Формат квантовых чисел ANU: uint8/uint16/hex8/hex16. По умолчанию uint16."),
    ("RANDOM_QUANTUM_REQUEST_TIMEOUT_SECONDS",
     "Источник случайности: таймаут, секунд", "int", False, "keys_random",
     "Сколько секунд ждать ответ ANU в фоновых запросах и проверке подключения (1–30). Ответы чату не задерживаются."),
    ("RANDOM_QUANTUM_REFILL_LOW_WATERMARK",
     "Источник случайности: порог пополнения", "int", False, "keys_random",
     "Когда остаток запаса опускается ниже этого порога, бот фоново запрашивает новую партию."),
    ("RANDOM_QUANTUM_BUFFER_MAX_VALUES",
     "Источник случайности: максимум запаса", "int", False, "keys_random",
     "Верхняя граница запаса квантовых чисел (256–8192): при заполнении новые партии не запрашиваются."),
]

# ── models: провайдеры/модели/таймауты/ретраи (не секреты) ──────────────────
# (field, title_ru, type, group, description)
_MODELS: list[tuple] = [
    ("LLM_BASE_URL", "Адрес основной нейросети", "str", "models_main",
      "Адрес сервера нейросети. Меняется, только если переезжаете на другого провайдера."),
    ("LLM_MODEL_NAME", "Модель основной нейросети", "str", "models_main",
      "Название основной модели бота. От неё зависит качество и скорость почти всех ответов."),
    # ASAP-3.1 (round 1028, ADR-1028-3, санкция spec 10.1 #7): +1 ключ —
    # ручное окно модели (Developer override; 0/пусто = Авто). Env-слой —
    # прежний CHAT_MODEL_CONTEXT_WINDOW. pg_key содержит "window" → advanced
    # (правило F-11 §4.1); §21: поле условное, «Auto detected: …».
    # (Описание — без техжаргона §83; «автоматически» вместо названия
    # протокола.)
    ("CHAT_MODEL_CONTEXT_WINDOW", "Ручное окно модели (токены; 0 — авто)",
     "int", "models_main",
     "Обычно оставьте 0 (Авто): система сама определяет доступный контекст выбранной модели по данным провайдера или сервера. Укажите значение вручную только если ваш сервер использует нестандартное окно и не сообщает его автоматически."),
    ("EMBEDDING_MODEL_NAME", "Модель эмбеддингов", "str", "models_embeddings",
     "Модель «отпечатков» текста для поиска по памяти. Менять только вместе с размерностью ниже."),
    # Раунд 10.12 (ADR-1012-1 D1): адрес primary-эмбеддингов — НЕЗАВИСИМ от
    # адреса direct-чата (models.llm_base_url). Дефолт apinet.cloud/v1.
    ("EMBEDDING_BASE_URL", "Адрес основной модели памяти", "str",
     "models_embeddings",
     "Адрес сервера модели «отпечатков» текста. Может быть у другого провайдера, чем основная нейросеть."),
    ("EMBEDDING_DIM", "Размерность эмбеддингов", "int", "models_embeddings",
     "Длина «отпечатка» текста. Должна совпадать с моделью эмбеддингов, иначе поиск сломается."),
    # Раунд 10.11 (ADR-1011-2): адрес/модель embed-фоллбэка — first-class
    # каталог (были infra/category None; счётчики не растут — перенос).
    ("EMBEDDING_FALLBACK_BASE_URL", "Адрес запасной модели памяти", "str",
     "models_embeddings",
     "Адрес сервера запасной модели «отпечатков» текста. Общий для обоих запасных ключей."),
    ("EMBEDDING_FALLBACK_MODEL", "Модель запасной модели памяти", "str",
     "models_embeddings",
     "Название запасной модели «отпечатков». Общее для обоих запасных ключей; пусто — берётся основная."),
    ("LLM_TIMEOUT", "Таймаут одного запроса, сек", "float", "models_llm_timeouts",
     "Сколько ждать один HTTP-ответ нейросети, сек. Применяется к следующему вызову без перезапуска бота. Это не дедлайн исследования — многошаговые сценарии состоят из нескольких запросов. Не управляет фоновым Саммари (Summary) — длительность Саммари определяет супервизор исполнения."),
    ("LLM_MAX_RETRIES", "Повторов при сбое", "int", "models_llm_timeouts",
     "Сколько раз повторить запрос при временном сбое (всего попыток = повторы + 1). Меняется без перезапуска — действует на следующий вызов. Не управляет фоновым Саммари (Summary) — числом попыток Саммари управляет супервизор исполнения."),
    ("LLM_RETRY_BACKOFF_BASE", "Начальная пауза между повторами", "float", "models_llm_timeouts",
     "Начальная пауза перед повтором, сек. Больше — реже долбить провайдера при сбоях."),
    ("LLM_RETRY_BACKOFF_CAP", "Макс. пауза между попытками (сек)", "float", "models_llm_timeouts",
     "Максимальная пауза между повторами. Больше — дольше терпелив, но тише при упорном сбое."),
    ("LLM_RETRY_JITTER_MAX", "Разброс паузы между повторами, сек", "float", "models_llm_timeouts",
     "Случайная добавка к паузе повтора — чтобы запросы не стучались одновременно."),
    ("LLM_TOTAL_BUDGET", "Предел одной основной попытки, сек", "float", "models_llm_guard",
     "Потолок времени на одну основную попытку запроса со всеми повторами и паузами, сек. Применяется к следующему вызову без перезапуска. Это не дедлайн исследования: многошаговые сценарии могут состоять из нескольких попыток. Не управляет фоновым Саммари (Summary) — длительность Саммари определяет супервизор исполнения."),
    ("LLM_FALLBACK_BASE_URL", "Адрес запасной нейросети", "str", "models_fallback",
     "Адрес запасной нейросети. Нужен, только если настроен фоллбэк."),
    ("LLM_FALLBACK_MODEL", "Модель фоллбэк-провайдера", "str", "models_fallback",
     "Название модели запасной нейросети. Используется, когда основная недоступна."),
    ("LLM_FALLBACK_MAX_RETRIES", "Ретраи фоллбэк-цепочки", "int", "models_fallback",
     "Сколько раз повторять запрос к запасной нейросети. Больше — надёжнее, но дольше."),
    ("LLM_FALLBACK_TIMEOUT_SECONDS", "Таймаут фоллбэка, сек", "float", "models_fallback",
     "Сколько ждать ответ запасной нейросети. Больше — меньше сбоев, дольше ожидание."),
    ("LLM_CB_FAILURE_THRESHOLD", "Порог сбоев защитного переключателя", "int", "models_llm_guard",
     "Сколько сбоев подряд до «рубильника» — бот временно перестаёт дёргать нейросеть."),
    ("LLM_CB_COOLDOWN_SECONDS", "Кулдаун Circuit Breaker, сек", "float", "models_llm_guard",
     "Сколько отдыхает «рубильник» после сбоев, прежде чем снова пробовать."),
    ("TOKENIZER_ENCODING", "Кодировка tiktoken", "str", "models_embeddings",
     "Как бот считает длину текста в словах. Меняется только вместе с моделью."),
    ("TOKEN_SAFETY_MULTIPLIER", "Запас при подсчёте длины текста", "float", "models_embeddings",
     "Запас при подсчёте длины: больше — бот осторожнее и чаще вписывается в лимиты."),
    ("GROQ_TIMEOUT", "Таймаут Groq, сек", "float", "models_extra_providers",
     "Сколько ждать ответ Groq при распознавании голосовых. Больше — меньше сбоев."),
    ("GROQ_MAX_CONCURRENCY", "Одновременных запросов к Groq", "int", "models_extra_providers",
     "Сколько запросов к Groq одновременно. Меньше — спокойнее для сервиса, дольше очередь."),
    ("GROQ_MIN_INTERVAL", "Мин. интервал между запросами Groq, сек", "float", "models_extra_providers",
     "Пауза между распознаваниями голосовых. Больше — реже обращения к сервису."),
    ("GROQ_MAX_RETRIES", "Число ретраев Groq", "int", "models_extra_providers",
     "Сколько раз повторить распознавание при сбое. Больше — надёжнее, дольше ждать."),
    ("OPENROUTER_TIMEOUT", "Таймаут OpenRouter, сек", "float", "models_extra_providers",
     "Сколько ждать ответ OpenRouter при пересказах. Больше — меньше сбоев на медленных моделях."),
    ("VIDEO_PRIMARY_MODEL", "Первичная видео-модель (OpenRouter)", "str", "models_video_summary",
     "Первая модель, которой бот пробует «посмотреть» ролик: NVIDIA Nemotron умеет и звук, и картинку. Откажет — включится запасная или субтитры."),
    ("VIDEO_FALLBACK_MODEL", "Запасная видео-модель (OpenRouter)", "str", "models_video_summary",
     "Раунд 4 (T-710): MiniMax M3 (контекст 1M) — видит кадры ролика. Используется, когда первичная недоступна или ответила отказом; упала — бот пересказывает по субтитрам."),
    ("VIDEO_TIMEOUT_SECONDS", "Таймаут видео-запроса, сек", "float", "models_video_summary",
     "Сколько ждать ответ мультимодальной модели на видео. Больше — реже сбои, но дольше тишина."),
    # ── Раунд 10.9 (ADR-109-1): кастомные имена моделей для админки.
    # Первое поле каждого provider-блока; питают блок «Доступность ключей». ──
    ("LLM_DISPLAY_NAME", "Название основной модели", "str", "models_main",
     "Как называть основную нейросеть в админке. Пусто — покажется адрес сервера."),
    ("LLM_FALLBACK_DISPLAY_NAME", "Название фолбэк-модели", "str", "models_fallback",
     "Как называть запасную нейросеть. Пусто — покажется адрес сервера."),
    ("GROQ_DISPLAY_NAME", "Название модели расшифровки", "str", "models_extra_providers",
     "Как называть сервис расшифровки голосовых. Пусто — покажется адрес сервера."),
    ("OPENROUTER_DISPLAY_NAME", "Название модели для видео", "str", "models_video_summary",
     "Как называть сервис, который смотрит видео. Пусто — покажется адрес сервера."),
    # Раунд 10.12 (ADR-1012-1 D5): отдельное имя STT-фолбэка OpenRouter
    # (видео-блок использует OPENROUTER_DISPLAY_NAME).
    ("OPENROUTER_TRANSCRIBE_DISPLAY_NAME",
     "Название модели расшифровки (резерв)", "str", "models_extra_providers",
     "Как называть резервный сервис расшифровки голосовых OpenRouter. Пусто — покажется адрес сервера."),
    ("EMBEDDING_DISPLAY_NAME", "Название основной модели памяти", "str", "models_embeddings",
     "Как называть модель поиска по памяти. Пусто — покажется адрес сервера."),
    ("EMBEDDING_FALLBACK_DISPLAY_NAME", "Название запасной модели памяти", "str", "models_embeddings",
     "Как называть первую запасную модель памяти. Пусто — покажется адрес сервера."),
    ("EMBEDDING_FALLBACK2_DISPLAY_NAME", "Название второй запасной модели памяти", "str", "models_embeddings",
     "Как называть вторую запасную модель памяти. Пусто — покажется адрес сервера."),
    # ── Раунд 10.13 (F4, ADR-1013-1 §2.1): выделенные LLM для Интеллекта.
    # Два независимых подключения — Вехи/Лор (history) и фоновые проверки
    # (bg). Пустые поля → основная модель (models.llm_*). Группа —
    # models_extra_providers (вкладка «LLM Провайдеры»). ──
    ("INTEL_HISTORY_BASE_URL", "Адрес нейросети для Вех и Лора", "str",
     "models_extra_providers",
     "Адрес сервера отдельной нейросети для исторической памяти (Вехи/Лор). Пусто — используется основная нейросеть."),
    ("INTEL_HISTORY_MODEL_NAME", "Модель для Вех и Лора", "str",
     "models_extra_providers",
     "Название отдельной модели для исторической памяти. Пусто — берётся основная модель."),
    ("INTEL_HISTORY_DISPLAY_NAME", "Название модели для Вех и Лора", "str",
     "models_extra_providers",
     "Как называть эту нейросеть в админке. Пусто — покажется адрес сервера."),
    ("INTEL_BG_BASE_URL", "Адрес нейросети для фоновых проверок", "str",
     "models_extra_providers",
     "Адрес сервера отдельной нейросети для фоновых проверок (оценка важности). Пусто — используется основная нейросеть."),
    ("INTEL_BG_MODEL_NAME", "Модель для фоновых проверок", "str",
     "models_extra_providers",
     "Название отдельной модели для фоновых проверок. Пусто — берётся основная модель."),
    ("INTEL_BG_DISPLAY_NAME", "Название модели для фоновых проверок", "str",
     "models_extra_providers",
     "Как называть нейросеть фоновых проверок в админке. Пусто — покажется адрес сервера."),
    # ── Раунд 10.14 (F8, UPD п.3, ADR-1013-1 §2.1): третье выделенное
    # подключение — LLM для саморефлексии (Экстрактор сути). Пустые поля →
    # основная модель (models.llm_*). Группа — models_extra_providers. ──
    ("INTEL_REFLECTION_BASE_URL", "Адрес нейросети саморефлексии", "str",
     "models_extra_providers",
     "Адрес сервера нейросети для экстрактора сути (саморефлексия). Пусто — используется основная нейросеть."),
    ("INTEL_REFLECTION_MODEL_NAME", "Модель саморефлексии", "str",
     "models_extra_providers",
     "Название модели для экстрактора сути. Пусто — берётся основная модель."),
    ("INTEL_REFLECTION_DISPLAY_NAME", "Название модели саморефлексии", "str",
     "models_extra_providers",
     "Как называть эту нейросеть в админке. Пусто — покажется адрес сервера."),
    # ── Раунд 10.23 (F5, ADR-1023-5 §D5): провайдер генерации изображений ──
    ("IMAGE_BASE_URL", "Адрес сервера генерации изображений", "str",
     "models_images",
     "Адрес сервера генерации изображений (по умолчанию Pollinations). Меняется при переезде на другого провайдера."),
    ("IMAGE_MODEL", "Модель генерации изображений", "str", "models_images",
     "Название модели генерации картинок. По умолчанию flux."),
    ("IMAGE_GET_MODE", "Режим GET-запроса", "bool", "models_images",
     "Включает GET-режим провайдера: запрос идёт по ссылке с параметрами, ключ доступа при этом не используется (поле ключа блокируется)."),
    # ── EXTRA (extra-cover-style-pipeline, round1028, ADR-1028-4 D3/D11;
    # spec §4.1): слот «Обработка стилей обложки» — отдельные base URL/модель
    # от базовой генерации. Δ каталога +2 (п.1–2 из 4). Пусто → слот не
    # настроен; Style stage деградирует на base (не блокирует base-путь).
    ("IMAGE_STYLE_BASE_URL", "Адрес сервера обработки стилей обложки", "str",
     "models_images",
     "Адрес сервера, который редактирует готовую обложку под выбранный стиль. Может отличаться от сервера базовой генерации. Пусто — обработка стилем недоступна, обложка публикуется без стиля."),
    ("IMAGE_STYLE_MODEL", "Модель обработки стилей обложки", "str",
     "models_images",
     "Название модели, которая редактирует готовую обложку. Модель обязана уметь редактировать изображения. Пусто — обработка стилем недоступна."),
    # ── Раунд 10.43 (MCA-19, ADR-1028-19 D5/D13): модель распознавания
    # изображений. Пусто → маршрут наследует основную диалоговую модель
    # (D5 шаг 2), тип API — существующий OpenAI-совместимый адаптер.
    ("VISION_API_BASE_URL", "Адрес модели распознавания изображений", "str",
     "models_vision",
     "Адрес сервера отдельной модели распознавания картинок. Пусто — используется адрес основной нейросети."),
    ("VISION_API_TYPE", "Тип подключения распознавания изображений", "str",
     "models_vision",
     "Протокол провайдера распознавания. Поддерживается OpenAI-совместимый (openai_compatible)."),
    ("VISION_MODEL", "Модель распознавания изображений", "str",
     "models_vision",
     "Название модели, которая смотрит картинки. Пусто — используется основная нейросеть (если она умеет видеть изображения)."),
]

# ── models: PG-only записи (OD11+OD16, раунд 10.5) ──────────────────────────
# (pg_id, title_ru, group, code_source, description)
# Ноль захардкоженных моделей/адресов: STT-модели Groq/OpenRouter и base_url
# провайдеров становятся data-driven и UI-редактируемыми. Сид — из код-канонов
# (значения совпадают с прежними литералами: safe migration, status.llm[]
# до/после идентичен). settings_field=None/env_name=None → PG-only.
_MODELS_PG_ONLY: list[tuple] = [
    # MODEL-ROUTING-UX-01: Service is opt-in and intentionally has no
    # provider/model defaults. Empty Service profiles inherit Answers.
    ("models.service_primary_base_url", "Служебная: адрес основной модели",
     "models_service", None,
     "Пусто — служебные задачи используют цепочку основной модели."),
    ("models.service_primary_model_name", "Служебная: основная модель",
     "models_service", None,
     "Точная модель для планирования, анализа и фоновых задач."),
    ("models.service_reserve_base_url", "Служебная: адрес резервной модели",
     "models_service", None,
     "Не активируется без полностью заданной служебной основной модели."),
    ("models.service_reserve_model_name", "Служебная: резервная модель",
     "models_service", None,
     "Резерв служебной модели при недоступности основной."),
    ("models.groq_base_url", "Адрес сервиса Groq", "models_extra_providers",
     "SmartModule.transcriber.groq_transcriber.GROQ_BASE_URL",
     "Адрес сервера Groq для распознавания голосовых. Меняется при переезде на шлюз/прокси."),
    ("models.groq_transcribe_model", "Модель распознавания Groq",
     "models_extra_providers",
     "SmartModule.transcriber.groq_transcriber.GROQ_TRANSCRIBE_MODEL",
     "Модель Groq для распознавания голосовых в текст. По умолчанию whisper-large-v3."),
    ("models.openrouter_base_url", "Адрес сервиса OpenRouter",
     "models_extra_providers",
     "SmartModule.transcriber.openrouter_transcriber.OPENROUTER_BASE_URL",
     "Адрес сервера OpenRouter для пересказов и распознавания. Меняется при переезде."),
    ("models.openrouter_transcribe_model",
     "Модель распознавания OpenRouter", "models_extra_providers",
     "SmartModule.transcriber.openrouter_transcriber.OPENROUTER_TRANSCRIBE_MODEL",
     "Модель OpenRouter для распознавания голосовых. По умолчанию openrouter/free."),
]

# MODEL-ROUTING-UX-01: Service credentials use the existing protected key
# category and ACL surface, while remaining PG-only catalog values.
_SERVICE_KEYS_PG_ONLY: list[tuple[str, str]] = [
    ("keys.service_primary_api_key", "Ключ служебной основной модели"),
    ("keys.service_reserve_api_key", "Ключ служебной резервной модели"),
]

# ── ASAP 5 (asap5-final-fixes, T-5256, 13C.1, ADR-1028-25 D11/§5): три
# честных профиля embeddings — Primary / Fallback 1 / Fallback 2. +6 PG-only
# ключей (санкция каталога: models.embedding_fallback{1,2}_{base_url,model,
# quota_group}; 523→529 ожидаемо; F8 meta-pin переиздаётся). PG-only — без
# Settings-полей (прецедент _SUMMARY_HYBRID_PG_ONLY); рантайм читает hot.get
# с пустым дефолтом (embedding_control_plane.resolve_embedding_profiles /
# llm_client), ключи `keys.embedding_fallback_api_key{,_2}` уже раздельные —
# существующие credentials не теряются. Fallback 2 при незаданных base/model
# честно помечается как наследующая Fallback 1 (режим миграции по умолчанию,
# виден в статусе) — тихой подмены нет.
_EMBEDDING_PROFILES_PG_ONLY: list[tuple] = [
    ("models.embedding_fallback1_base_url", "models",
     "Fallback 1: адрес модели памяти", "str", False, "models_embeddings",
     "Адрес сервера первой запасной модели «отпечатков» текста. Пусто — "
     "используется прежний общий адрес запасной модели."),
    ("models.embedding_fallback1_model", "models",
     "Fallback 1: модель памяти", "str", False, "models_embeddings",
     "Модель первой запасной. Пусто — прежняя общая модель запасных."),
    ("models.embedding_fallback1_quota_group", "models",
     "Fallback 1: квота-группа", "str", False, "models_embeddings",
     "Группа квоты ключа Fallback 1 (одна группа — общий лимит провайдера). "
     "Пусто — группа из списка «Квоты: группы ключей памяти»."),
    ("models.embedding_fallback2_base_url", "models",
     "Fallback 2: адрес модели памяти", "str", False, "models_embeddings",
     "Адрес сервера второй запасной модели «отпечатков» текста. Пусто — "
     "Fallback 2 наследует адрес Fallback 1 (наследуется честно помечается "
     "в статусе)."),
    ("models.embedding_fallback2_model", "models",
     "Fallback 2: модель памяти", "str", False, "models_embeddings",
     "Модель второй запасной. Пусто — наследует модель Fallback 1."),
    ("models.embedding_fallback2_quota_group", "models",
     "Fallback 2: квота-группа", "str", False, "models_embeddings",
     "Группа квоты ключа Fallback 2. Пусто — группа из списка «Квоты: "
     "группы ключей памяти»."),
]

# ── ASAP-2 round1027 (`mca-asap2-summary-pipeline`, §13/§14, ADR-1027-10
# D11): +16 PG-only записей Hybrid/Legacy контуров Summary. Слоты и тумблеры
# живут env ClassVar-дефолтами (`getattr(settings, ...)`), которые НЕ являются
# dataclass-полями Settings → в реестр попадают как PG-only с явными pg_id
# (прецедент _MODELS_PG_ONLY; settings_field/env_name = None → coverage-аудит
# не нарушается, миграция бот_settings не перезаписывает env-слой).
# (pg_id, category, title_ru, type, secret, group, description)
_SUMMARY_HYBRID_PG_ONLY: list[tuple] = [
    # flags (4): Recovery-тумблеры + kill-switch'и контуров.
    ("flags.summary_hybrid_l2_enabled", "flags",
     "Hybrid Summary включён", "bool", False, "flags_summary_hybrid",
     "Основной пайплайн саммари: статья с обложкой (кластеризатор → факты → "
     "писатель). Выключение — аварийный переход на обычное Legacy-саммари."),
    ("flags.summary_hybrid_l1_repair_enabled", "flags",
     "Локальный ремонт ответа L1", "bool", False, "flags_summary_hybrid",
     "Вместо отбраковки всего саммари: выдуманные идентификаторы и пустые "
     "факты убираются по правилам, реальная структура сохраняется."),
    ("flags.summary_hybrid_l1_retry_enabled", "flags",
     "Одна исправляющая попытка L1", "bool", False, "flags_summary_hybrid",
     "Если ответ всё ещё сломан после ремонта — ровно одна повторная попытка "
     "с указанием ошибки. Полный отказ Hybrid → Legacy: см. секцию LEGACY "
     "SUMMARY FALLBACK."),
    ("flags.summary_legacy_fallback_enabled", "flags",
     "Legacy fallback включён", "bool", False, "flags_summary_legacy",
     "Если Hybrid не смог, пользователь всё равно получит обычное текстовое "
     "саммари. Выключается только осознанно (hybrid-провал станет терминальным)."),
    # models (4) + keys (2): слоты L1/L2 (пусто — наследуют основную модель).
    ("models.summary_l1_base_url", "models",
     "Hybrid: адрес модели кластеризатора (L1)", "str", False, "models_summary_hybrid",
     "Адрес сервера нейросети для шага разметки тем (L1). Пусто — наследуется основная модель."),
    ("models.summary_l1_model_name", "models",
     "Hybrid: модель кластеризатора (L1)", "str", False, "models_summary_hybrid",
     "Модель для шага разметки тем (L1). Пусто — наследуется основная модель."),
    ("keys.summary_l1_api_key", "keys",
     "Hybrid: ключ кластеризатора (L1)", "str", True, "models_summary_hybrid",
     "Ключ для модели L1. Пусто — используется ключ основной нейросети. "
     "Хранится маской, в логи не попадает."),
    ("models.summary_l2_base_url", "models",
     "Hybrid: адрес модели рассказчика (L2)", "str", False, "models_summary_hybrid",
     "Адрес сервера нейросети для шага написания статьи (L2). Пусто — наследуется основная модель."),
    ("models.summary_l2_model_name", "models",
     "Hybrid: модель рассказчика (L2)", "str", False, "models_summary_hybrid",
     "Модель для написания статьи (L2). Пусто — наследуется основная модель."),
    ("keys.summary_l2_api_key", "keys",
     "Hybrid: ключ рассказчика (L2)", "str", True, "models_summary_hybrid",
     "Ключ для модели L2. Пусто — используется ключ основной нейросети. "
     "Хранится маской, в логи не попадает."),
    # limits (6): контекст + мягкие цели длины Hybrid-статьи.
    # ASAP-3.1 (round 1028, ADR-1028-3, санкция spec 10.1 #1): rename —
    # «потолок контекста (слов)» → семантика §137/§138 (manual cap = размер
    # ОДНОГО L1-запроса; tokens ≠ «слова»). Ключ/значения сохранены.
    ("limits.summary_hybrid_context_tokens", "limits",
     "Hybrid: максимальный размер одного L1-запроса (токены)", "int", False,
     "limits_summary_hybrid",
     "Обычно оставьте пустым (Авто): система сама использует доступное окно выбранной модели. Если задан ручной предел, он ограничивает только размер одного прохода: все сообщения выбранного окна всё равно будут обработаны несколькими проходами. Токены — технические единицы текста модели."),
    # Санкция spec 10.1 #2: rename + вывод из normal UI (Advanced-семантика
    # legacy/emergency). Ключ СОХРАНЯЕТСЯ, удаления НЕТ (Δ удалений = 0).
    ("limits.summary_hybrid_context_chars", "limits",
     "Hybrid: аварийный символьный потолок (legacy)", "int", False,
     "limits_summary_hybrid",
     "Аварийный резервный потолок в символах для старого режима совместимости. В обычной работе не используется — бюджет определяет модель автоматически."),
    ("limits.summary_hybrid_response_mode", "limits",
     "Режим статьи (Hybrid)", "str", False, "limits_summary_hybrid",
     "Casual — коротко (≈4000 симв.), Serious — средний рассказ (≈6500, по "
     "умолчанию), Deep research — подробно (≈11000)."),
    ("limits.summary_hybrid_target_chars", "limits",
     "Ориентир длины статьи (символов)", "int", False, "limits_summary_hybrid",
     "Мягкий ориентир длины статьи; 0 — по режиму. Это цель для писателя, а "
     "не отсечка: статью по нему не режут и не бракуют."),
    ("limits.summary_hybrid_target_paragraphs", "limits",
     "Ориентир числа абзацев", "int", False, "limits_summary_hybrid",
     "Мягкий ориентир числа абзацев; не жёсткий лимит и не условие проверки."),
    ("limits.summary_hybrid_max_chars", "limits",
     "Потолок наблюдения за аномалией", "int", False, "limits_summary_hybrid",
     "Широкий аварийный потолок наблюдения: при перелёте — предупреждение в "
     "журнал; статья НЕ обрезается и НЕ отбраковывается по нему."),
]

# ── ASAP-3 (round 1028, ADR-1028-2 D10, санкция Δ каталога spec §6) ─────────
# PG-only per-chat ключ Silent-подтверждения 🗿 (группа «Принятие решений»).
# Env-дефолт — ClassVar `DIRECT_SILENT_ACK_ENABLED` (Δ каталога env-рубильника
# = 0); резолв в рантайме: overrides чата → hot → env-дефолт. Settings-поле
# не заводится (F8: Settings 422 → 423 даёт только CHAT_AUTONOMOUS_REPLY_ENABLED).
_ASAP3_PG_ONLY: list[tuple] = [
    ("flags.chat_silent_ack_enabled", "flags",
     "Silent-подтверждение 🗿", "bool", False, "flags_decision_making",
     "Если бот сознательно не отвечает на прямой ответ ему, он ставит 🗿 — "
     "«сообщение увидел, решил не отвечать». Выключено — обычная тишина."),
]

# ── ASAP 7 (F2, architecture §1.6, ТЗ §19): 9 PG-only ключей L1 Planner
# Direct. Слоты/тумблеры/лимиты живут env ClassVar-дефолтами от F1
# (`getattr(settings, ...)`/hot.get) — НОВЫХ записей Settings НЕТ (лейн-правило).
# Код-ридеры — services/direct_l1.py (resolve_l1_model/l1_*, hot-first,
# env-фолбэк). Пустые base_url/model/key = inherit main (honest inherit,
# effective source — UI/аналитика). (pg_id, category, title, type, secret,
# group, description)
_DIRECT_L1_PG_ONLY: list[tuple] = [
    # models (2) + keys (1): слот L1 (прецедент models_summary_hybrid).
    ("models.direct_l1_base_url", "models",
     "L1 Planner: адрес модели", "str", False, "models_direct_l1",
     "Адрес сервера нейросети для шага планирования ответа. Пусто — "
     "наследуется адрес основной модели."),
    ("models.direct_l1_model_name", "models",
     "L1 Planner: модель", "str", False, "models_direct_l1",
     "Модель шага планирования (L1). Пусто — наследуется основная модель."),
    ("keys.direct_l1_api_key", "keys",
     "L1 Planner: ключ", "str", True, "models_direct_l1",
     "Ключ для модели планировщика. Пусто — используется ключ основной "
     "нейросети. Хранится маской, в логи не попадает."),
    # flags (2): product-тумблеры (§4.3 AND с env DIRECT_L1_ENABLED).
    ("flags.direct_l1_enabled", "flags",
     "L1 Planner включён", "bool", False, "flags_direct_l1",
     "Планирование ответа отдельным быстрым шагом (L1): бот заранее решает — "
     "ответить, поставить реакцию или промолчать, и каким будет объём. "
     "Выключено — прежний пайплайн целиком."),
    ("flags.direct_l1_fallback_enabled", "flags",
     "Fallback L1 на основную модель", "bool", False, "flags_direct_l1",
     "Если отдельная модель планировщика недоступна, шаг планирования "
     "выполняет основная модель. Выключено — при отказе слота ответ "
     "строится без планирования."),
    # limits (4): температура/таймаут/JSON-бюджет/кап контекста L1.
    ("limits.direct_l1_temperature", "limits",
     "L1 Planner: температура", "float", False, "limits_direct_l1",
     "Насколько свободно планировщик выбирает решение. Пусто (Авто) — как у "
     "основного ответа."),
    ("limits.direct_l1_timeout_seconds", "limits",
     "L1 Planner: таймаут, секунд", "int", False, "limits_direct_l1",
     "Явный предел ожидания плана от модели планировщика. Пусто — "
     "наследуется действующий транспортный таймаут выбранной модели "
     "(без собственного 15-секундного микролимита). Заданное значение — "
     "ручной override владельца."),
    ("limits.direct_l1_max_output_tokens", "limits",
     "L1 Planner: бюджет ответа (токены)", "int", False, "limits_direct_l1",
     "Явный потолок ответа планировщика. Пусто — действует реальный "
     "максимум выбранной модели. Заданное значение — ручной предел."),
    ("limits.direct_l1_context_tokens", "limits",
     "L1 Planner: потолок контекста (токены)", "int", False,
     "limits_direct_l1",
     "Сколько контекста видит планировщик: последнее сообщение, реплика-"
     "ответ, короткое окно переписки и подсказки памяти. Основной ответ "
     "получает полный контекст независимо от этого значения."),
]

# ── Раунд 10.41 (MCA-10b, ADR-1028-17 D8/D13, ТЗ §14.12/§20.2): разрешения
# применений случайности `memory.random_uses_*` — 6 PG-only bool (прецедент
# flags.chat_silent_ack_enabled), существующая группа memory_random, per-chat
# (chat_params). Все включены при первом релизе; выключение одного применения
# не ломает остальные (R5e). Kill-switch-и (MCA_RANDOM_SOURCE_ENABLED/
# MCA_RANDOM_EXPLORATION_ENABLED/MCA_DREAM_RANDOM_EXPLORE_ENABLED/
# MCA_RANDOM_USES_ENABLED) в каталоге НЕ дублируются (env-only, прецедент
# mca-16). Рантайм читает эти же pg-ключи через `worker_settings`
# (fail-open default True), Settings-полей у ключей нет.
# (pg_id, title_ru, progressive_level, description)
_RANDOM_USES_PG_ONLY: list[tuple] = [
    ("memory.random_uses_conversation_variant",
     "Случайность: смена формы реплики", "basic",
     "Разрешает боту иногда выбирать другую допустимую форму участия "
     "(наблюдение, вопрос, мнение, шутка, воспоминание, молчание) вместо "
     "основного варианта. Факты и адресат не меняются. При релизе — "
     "включено."),
    ("memory.random_uses_memory_recall",
     "Случайность: неожиданные воспоминания", "basic",
     "Разрешает боту иногда рассказать уместную старую историю из памяти "
     "(сначала релевантность, потом разнообразие; недавний повтор "
     "исключается). При релизе — включено."),
    ("memory.random_uses_archive_sample",
     "Случайность: исследование архива", "advanced",
     "Разрешает фоновое дополнительное изучение слабо покрытых периодов "
     "архива после сна (без влияния на основной проход). При релизе — "
     "включено."),
    ("memory.random_uses_belief_review",
     "Случайность: проверка убеждений", "advanced",
     "Разрешает фоновую проверку давно не проверявшихся убеждений по "
     "источникам (ищутся и подтверждения, и опровержения; вердикт — по "
     "материалам, а случайность только выбирает объект). При релизе — "
     "включено."),
    ("memory.random_uses_association_pair",
     "Случайность: перекличка историй", "advanced",
     "Разрешает фоновый поиск переклички двух историй (аналогия, мотив, "
     "контраст, продолжение). Находка — гипотеза с источниками, не факт; "
     "сама по себе в чат не отправляется. При релизе — включено."),
    ("memory.random_uses_ui_visualization",
     "Случайность: живая витрина применений", "basic",
     "Показывает в блоке «Источник случайности» живую ленту применений "
     "(кандидаты → выбор → исход). Только чтение журнала; на решения бота "
     "не влияет. При релизе — включено."),
]

# ── flags: рубильники модулей ───────────────────────────────────────────────
# (field, title_ru, group, description)
_FLAGS: list[tuple] = [
    ("SUMMARY_ENABLED", "Модуль саммари включён", "flags_module_summary",
     "Пересказы разговоров и каналов. Не нужны — выключи, и бот перестанет их делать."),
    ("DIRECT_CHAT_BOTWORD_ENABLED", "Триггер «бот»-семьи в чате", "flags_module_direct",
     "Бот отвечает, когда к нему обращаются по имени. Не хочешь — выключи, и обращения останутся без ответа."),
    ("ENABLE_VOICE_TRANSCRIPTION", "Транскрипция голосовых", "flags_module_transcribe",
     "Голосовые превращаются в текст. Выключишь — расшифровка не запустится."),
    # ── Раунд 10.6 (T-1201, A1/D1): 5 master-флагов модулей (default ON) ──
    ("FACTCHECK_ENABLED", "Модуль Фактчек включён", "flags_module_factcheck",
     "Мастер-рубильник проверки фактов. Выключено — бот не отвечает на фактчек-запросы."),
    ("SEARCH_ENABLED", "Модуль Поиск включён", "flags_module_search",
     "Мастер-рубильник интернет-поиска. Выключено — бот не ищет в интернете."),
    ("VIDEO_SUMMARY_ENABLED", "Модуль Выжимка видео включён", "flags_module_video_summary",
     "Мастер-рубильник пересказа видео. Выключено — summary-пути молчат; «транскрипт» продолжает работать."),
    ("WEBPAGE_ENABLED", "Модуль Веб-страницы включён", "flags_module_web",
     "Мастер-рубильник пересказа веб-страниц. Выключено — бот не пересказывает страницы."),
    ("CHECKUP_ENABLED", "Модуль Диагностика включён", "flags_service",
     "Мастер-рубильник чекапа/диагностики. Выключено — хендлеры чекапа молчат."),
    ("GRAPH_RAG_ENABLED", "Извлечение фактов при архивации", "flags_memory",
     "Старые сообщения превращаются в факты для памяти. Выключишь — бот обойдётся кратким сжатием."),
    # EVOL-031: параметр SMART_CACHE_ENABLED («Exact Match Cache») удалён
    # вместе с кешем готовых ответов.
    ("THROTTLE_PERSISTENT_ENABLED", "Персистентный троттлинг", "flags_throttle",
     "Модули общими силами следят за частотой запросов. Выключишь — каждый ограничивает себя сам."),
    ("DOWNLOAD_ENABLED", "Скачивание видео («скачай <ссылка>»)", "flags_module_media_download",
     "Команда «скачай <ссылка>» качает видео. Выключишь — команда перестанет работать."),
    ("YTDLP_FOR_YOUTUBE", "yt-dlp для YouTube (вместо cobalt)", "flags_module_media_download",
     "Для YouTube бот запускает локальный движок. Выключишь — вернётся прежний способ."),
    ("CHAT_SILENCE_ENABLED", "Стачка кулдаунов → молчание", "flags_chat_behavior",
     "После нескольких кулдаунов подряд бот замолкает на время. Выключено — бот отвечает, как только можно."),
    # ── Раунд 10.26 (A7, ADR-1026-20 D6/§48): «Принятие решений» (mod_direct),
    # ровно 3 параметра, default ON, категория flags (per-chat). ────────────
    ("CHAT_DECISION_IGNORE_TRIVIAL_ENABLED", "Игнорировать незначимые обращения",
     "flags_decision_making",
     "Позволяет боту не отвечать на сообщения, которые не требуют продолжения разговора."),
    ("CHAT_DECISION_REACTIONS_ENABLED", "Использовать реакции вместо ответа",
     "flags_decision_making",
     "Бот может поставить реакцию, если полноценный текст не нужен."),
    ("CHAT_DECISION_IMAGE_REACTIONS_ENABLED",
     "Реакции на короткие ответы к собственным изображениям",
     "flags_decision_making",
     "Позволяет использовать реакции или молчание вместо развёрнутого ответа."),
    # ── ASAP-3 (round 1028, ADR-1028-2 D8/D10): «Принятие решений» +2
    # (санкция Δ каталога спеки §6): автономные ответы на reply боту +
    # Silent-подтверждение 🗿 (PG-only, env-дефолт DIRECT_SILENT_ACK_ENABLED).
    ("CHAT_AUTONOMOUS_REPLY_ENABLED", "Автономные ответы на reply боту",
     "flags_decision_making",
     "При ответе на сообщение бота он сам решает: ответить, поставить "
     "реакцию или промолчать. Выключено — всегда текстовый ответ."),
    # UR-F (UR-14/UR-21.13/UR-14.2): автоподражание прежним ответам снято
    # (секция <style_anchors> удалена из сборки Direct/Initiative), mood-ярлык
    # не подмешивается в L2 (UR-16). Ключи ниже — deprecated: скрыты из
    # рабочего UI (см. _UR_F_WITHOUT_RUNTIME_READER), значение читаемо по
    # PG-ключу; подпись не обещает рабочего поведения.
    ("CHAT_STYLE_ANCHORS_ENABLED", "Стилевые якоря (снято)", "flags_chat_behavior",
     "Не работает: автоподражание прежним ответам бота снято (UNIFIED-REPLY "
     "UR-14). Значение сохраняется, но рантайм его не читает."),
    ("CHAT_MOOD_ENABLED", "Определение настроения собеседника (снято)", "flags_chat_behavior",
     "Не работает: тон выбирает L1-планировщик по реальному контексту "
     "(UR-16), лексический mood-ярлык в ответ не подмешивается. Значение "
     "сохраняется, но рантайм его не читает."),
    ("CHAT_RUNNING_SUMMARY_ENABLED", "Бегущий конспект", "flags_chat_behavior",
     "Бот держит краткий конспект длинного разговора. Выключено — контекст только из сообщений."),
    # EVOL-031: параметр CHAT_DEDUP_ENABLED («Дедуп одинаковых текстов
    # подряд») удалён вместе с replay-веткой direct_dedup.
    # Раунд 10.4 (B-1): рендер-группа — limits_chat_budgets (блок «Прямой
    # чат: бюджеты токенов»); pg-ключ и семантика БЕЗ изменений.
    ("CHAT_CONTEXT_BUDGETS_ENABLED", "Бюджеты контекста direct_chat", "limits_chat_budgets",
     "Делит контекст на блоки (карта, ветка, память). Выключено — доли не ограничиваются."),
    ("CHAT_IMPORTANCE_KEEP_ENABLED", "Importance-удержание verbatim при обрезке", "flags_chat_behavior",
     "Строки Global_Context с важными маркерами (имена, бот, цитаты, числа, вопросы) не режутся первыми. Выключено — ровно старое поведение."),
    ("CHAT_RAG_RERANK_ENABLED", "Пересортировка фактов памяти нейросетью", "flags_memory",
     "Факты из памяти для ответа фильтруются дешёвой нейросетью. Выключено — порядок поиска как есть, без лишних вызовов."),
    ("SUMMARY_STREAMING_ENABLED", "Стриминг саммари (placeholder + edit)", "flags_summary",
     "Пересказы появляются постепенно, а не одним куском. Выключено — ответ приходит целиком."),
    ("TYPING_INDICATOR_ENABLED", "Индикатор «печатает…»", "flags_chat_behavior",
     "Бот показывает «печатает…» пока думает. Выключено — индикатора нет."),
    ("SEARCH_RERANK_ENABLED", "Пересортировка результатов поиска", "flags_module_search",
     "Включает дополнительную сортировку результатов поиска нейросетью. Дороже, но точнее."),
    ("CHECKUP_MEMORY_METRICS_ENABLED", "Метрики здоровья памяти в чекап", "flags_service",
     "В ежемесячной сводке появится раздел о здоровье памяти. Не нужно — выключи, раздел пропадёт."),
    ("GRAPH_DEDUP_ENABLED", "Дедуп фактов при записи", "flags_memory",
     "Похожие факты не дублируются в памяти. Выключено — память растёт быстрее и грязнее."),
    ("GRAPH_EPISODE_MERGE_ENABLED", "Слияние повторяющихся эпизодов", "flags_memory",
     "Похожие эпизоды памяти объединяются в один. Выключено — эпизоды копятся отдельно."),
    ("GRAPH_TIME_DECAY_ENABLED", "Time-decay весов фактов", "flags_memory",
     "Старые факты со временем становятся менее важными. Выключено — важность не устаревает."),
    ("GRAPH_USER_QUOTA_ENABLED", "Квота памяти на человека", "flags_memory",
     "Ограничивает объём памяти на каждого человека. Выключено — память без потолка."),
    ("GRAPH_FACT_TOUCH_ENABLED", "Продление срока фактов при упоминании", "flags_memory",
     "Упоминание факта продлевает ему жизнь. Выключено — срок жизни не продлевается."),
    ("GRAPH_REVIEW_ENABLED", "Периодический пересмотр фактов", "flags_memory",
     "Бот регулярно пересматривает и чистит память. Выключено — чистка только при архивации."),
    ("VEC_INT8_ENABLED", "int8-сжатие векторов", "flags_memory",
     "Сжимает «отпечатки» текста — память занимает меньше места. Выключено — точнее, но тяжелее."),
    ("GRAPH_MMR_ENABLED", "Разнообразие фактов из памяти", "flags_memory",
     "Ответы по памяти становятся разнообразнее. Выключено — берутся самые похожие факты."),
    ("MEMORY_COMMANDS_USER_ENABLED", "Память-команды «запомни/забудь» для участников", "flags_memory",
     "Выключено — «запомни/забудь» доступны только админу и модераторам; участникам бот отвечает отказом и команду не исполняет."),
    ("MEMORY_BACKUP_ENABLED", "Ежедневный бэкап памяти", "flags_memory",
     "Раз в сутки бот копирует память в резерв. Выключишь — копий не будет."),
    ("EMBED_CACHE_ENABLED", "Кэш эмбеддингов", "flags_memory",
     "Кэширует «отпечатки» текстов — быстрее и дешевле. Выключено — считать каждый раз заново."),
    # ── Раунд 10.14 (F1 anti-echo-self-reply, ADR-1014-2 D8): самоосознание
    # бота — ON по умолчанию (UPD п.2). OFF → ровно прежнее поведение.
    ("BOT_SELF_AWARENESS_ENABLED", "Самоосознание бота", "flags_memory",
     "Бот отдельно и критически помнит суть своих ответов. Выключено — бот не запоминает собственные слова и не предупреждается об эхо."),
    # ── Раунд 10.14 (F2 persona-storage-core, ADR-1014-1): личность бота.
    # ON по умолчанию (UPD п.2). OFF → промпт/триггер/воркер без изменений.
    ("PERSONA_ENABLED", "Личность бота (Persona)", "flags_memory",
     "Имя, биография, характер и динамические черты бота. Выключено — поведение прежнее, персональные настройки не влияют."),
    ("DB_WAL_CHECKPOINT_ENABLED", "Сжатие журнала базы", "flags_service",
     "Технический: периодически ужимает журнал БД. Обычно не трогать."),
    ("LLM_CB_ENABLED", "Circuit Breaker direct_chat", "flags_service",
     "«Рубильник» при сбоях нейросети: временно не дёргает её. Выключено — бот пробует всегда."),
    ("COMMON_WORK_MEDIA_ENABLED", "Медиа work-подсервиса", "flags_media",
      "Медиа для запросов вроде «устал». Выключишь — останутся только остальные медиа."),
    # ── Раунд 10 (permsoc-module-isolation, F-9 §3): мастер-тумблер PERMsoc;
    # дефолт false (Q2, безопаснее для новых чатов). Раунд 10.9: тумблер
    # owner-блока «Общее» — рендерится в <summary>, не generic-карточкой ──
    ("PERMSOC_ENABLED", "Функции PERMsoc: мастер-тумблер", "flags_permsoc",
      "Главный выключатель всех персонажей PERMsoc. Выключишь — Славик, "
      "Костя, Леха, Оля и передразнивания молчат; каждый чат можно включить отдельно."),
    # ── Раунд 10.9 (ADR-109-4): независимый тумблер Славика, дефолт True ──
    ("SLAVIK_ENABLED", "Славик включён", "flags_permsoc",
      "Славик шутит, кидает фото и гифку. Выключишь — он замолкает, "
      "а Костя, Леха и Оля работают как обычно."),
    # SHOP-UNIVERSAL-PARAMS-01: точечный параметр для дефолтной фразы Славика
    # «пошёл нахуй» (Branch 3 catchall). Не отключает остальные реакции
    # Славика — для полного отключения персоны есть flags.slavik_enabled.
    ("SLAVIK_CATCHALL_ENABLED", "Славик: ответ «пошёл нахуй»", "flags_permsoc",
      "Отправлять «пошёл нахуй» на каждое сообщение Славика, когда не "
      "сработали другие реакции. Выключишь — этот ответ пропадёт, остальные "
      "реакции Славика останутся.", "slavik"),
    # ── Раунд 10.12 (ADR-1012-1 D3): независимый тумблер Костика, дефолт True
    # (поведение по умолчанию идентично прежнему). ──
    ("KOSTIK_ENABLED", "Костик включён", "flags_permsoc",
      "Бот отвечает на сообщения Кости репликами-фразами. Выключишь — "
      "Костя замолкает, остальные персоны работают как обычно."),
    ("COMMON_MEDIA_ENABLED", "Все common-медиа", "flags_media",
     "Главный рубильник всех медиа-реакций бота. Выключено — гифки/фото не отправляются вообще."),
    ("OLYA_ENABLED", "Оля включена", "flags_permsoc",
      "Бот отвечает на видео Оли. Выключишь — её видео останутся без реакции."),
    ("OLYA_CAPTION_ENABLED", "Капшн ответов Оли", "flags_media",
     "Под ответами Оли появляется подпись. Выключишь — бот ответит без неё."),
    ("OLYA_REPOST_ENABLED", "Ответ репостом Оли", "flags_media",
     "Оля отвечает репостом видео. Выключено — обычным сообщением."),
    ("OLYA_ALWAYS_SEND", "Реакция на ВСЕ видео Оли", "flags_media",
     "Бот реагирует на каждое видео Оли. Выключено — с перерывами."),
    ("OLYA_CAPTION_MENTION_ENABLED", "Триггер @SaveAsBot в капшне", "flags_media",
     "Бот реагирует на @SaveAsBot в подписи Оли. Выключишь — упоминание останется незамеченным."),
    ("MIMIC_FORWARDS_ENABLED", "Мимикрировать репосты", "flags_media",
     "Бот передразнивает и обычные, и пересланные сообщения. Выключено — только обычные."),
    ("MIMIC_ENABLED", "Мимикрия включена", "flags_permsoc",
      "Бот передразнивает людей из списка «жертв». Выключишь — "
      "передразнивания прекратятся, остальные персоны не пострадают."),
    ("ALAN_REPLIES_ENABLED", "Reply-блок Лехи", "flags_permsoc_behavior",
      "Леха отвечает в ответ на сообщения. Выключено — Леха не отвечает."),
    ("DEAD_PAGE_POST_ON_JOIN", "Триггер dead page при join", "flags_permsoc_behavior",
      "Бот постит dead page при вступлении участника. Выключено — постится только по команде."),
    ("SUMMARY_ADMIN_ONLY", "Саммари только для админа", "flags_summary",
      "Пересказы доступны только админу. Выключено — по списку разрешённых."),
    # ── ASAP-2.1 (ADR-1028-1 D1, §5): ключи S1-префильтра УДАЛЕНЫ из каталога
    # (8 keys + 2 группы; санкция отрицательного Δ — spec раздел 9). Старые
    # строки в БД остаются и безопасно игнорируются (читателей нет).
    # ── Раунд 7 (T-776, spec §3.11): лор чатов — рубильники ──
    ("LORE_WORKER_ENABLED", "Лор чатов: фоновый воркер", "flags_lore",
     "Планирует тик-цикл воркера (обход активных чатов и генерация лора). Выключено — воркер не запускается."),
    ("LORE_AUTO_ENABLED", "Лор чатов: авто-генерация", "flags_lore",
     "Разрешает авто-прогоны генерации лора по расписанию. Выключено — генерация только вручную («Сгенерировать сейчас»)."),
    ("LORE_INJECT_ENABLED", "Лор чатов: инжект в контекст", "flags_lore",
     "Добавляет блок лора в контекст прямого чата. Выключено — ровно старое поведение (SQLite-легаси)."),
    # ── Раунд 9 (T-816/T-817, spec §3.6.4/Q12): отношения — рубильники ──
    ("RELATIONS_TONE_ENABLED", "Отношения: тон по стадиям", "flags_relations",
     "Глобальный рубильник тона по стадиям участников (блок <user_relations> "
     "в контекст прямого чата). Выключено (дефолт) — 0 влияния на поведение; "
     "per-chat включается колонкой relations_enabled профиля в «Лор чатов»."),
    # ── Раунд 9 (фикс-раунд, spec §3.6.4/Q11): dig_into_lore — рубильники ──
    ("DIG_ENABLED", "dig_into_lore: тул включён", "flags_memory",
     "Рубильник инструмента глубокого копания в историю чата (direct_chat). "
     "Выключено — модель не может вызвать dig_into_lore (0 добавочных "
     "раундов)."),
    ("DIG_PRE_GATE_ENABLED", "dig_into_lore: пре-гейт маркеров ностальгии",
     "flags_memory",
     "При фразе «помнишь/как мы тогда/год назад/в 2024» бот сам копает "
     "историю ДО генерации ответа и кладёт результат в <dig_result>. "
     "Выключено (дефолт) — dig только по контракту канона (вызов модели)."),
    # ── Раунд 10.20 (БЛОК 1/О3, ADR-1020-4 п.5): «Летописец» — 8-й тул ──────
    ("LORE_COMPILER_ENABLED", "Летописец: тул compile_lore_story включён",
     "flags_module_direct",
     "Рубильник нового инструмента compile_lore_story: бот рассказывает "
     "комедийные истории по лору чата («поясни за…», «расскажи историю "
     "про…»). Дефолт — ВКЛ. Выключено — модель не может вызвать "
     "compile_lore_story, остальные инструменты работают как раньше."),
    # ── F2 (cognition-belief-decay, spec §7/§8): охлаждение убеждений ────────
    ("BELIEF_DECAY_ENABLED", "Охлаждение убеждений (сон)", "flags_memory",
     "Убеждения без свежих подтверждений постепенно теряют вес и уходят "
     "в архив, откуда их можно «воскресить». Выключено (дефолт) — убеждения "
     "остаются вечными, поведение без изменений."),
    # ── F3 (cognition-deep-sleep, spec §7/§8): «глубокий сон» ───────────────
    ("DEEP_SLEEP_ENABLED", "Глубокий сон: мета-синтез (парадигмы)",
     "flags_memory",
     "Рубильник ежедневного «глубокого сна»: после обычного сна воркер ищет "
     "связи между свежими событиями и старой историей и сохраняет выводы "
     "(парадигмы) как фоновый слой. Выключено (дефолт) — 0 влияния."),
    # ── F8 (cognition-irony-dossier-round1013, spec §8): иронический фильтр ─
    ("IRONY_FILTER_ENABLED", "Ирония: фильтр досье (мемы vs факты)",
     "flags_relations",
     "Воркер досье отделяет шутки и абсурдные титулы от реальных фактов "
     "и подаёт их в контекст двумя блоками: [Факты] и "
     "[Локальные мемы/Ярлыки]. Выключено (дефолт) — выключает классификацию "
     "и блоки досье, но НЕ убирает ироническую заметку из канона лора "
     "(синтез лора всё равно идёт с ней)."),
    # ── Раунд 10.23 (F5, ADR-1023-5 §D5): генерация изображений — модуль ──
    ("IMAGE_GENERATION_MODULE_ENABLED", "Модуль генерации изображений включён",
     "flags_module_images",
     "Бот рисует картинки по просьбе («Бот, нарисуй …») и через инструмент "
     "generate_image. Выключено — генерация недоступна, остальные функции "
     "работают как раньше."),
    # ── Раунд 10.24 (F21, ADR-1024-22 §D1/D2): master-рубильник бюджетов ──
    ("BUDGETS_ENABLED", "Главный тумблер бюджетов", "flags_module_budgets",
     "Один рубильник на все бюджеты — глобально или для выбранного чата. "
     "При снятии лимиты не ограничивают и контекст не режется, но "
     "статистика расходов продолжает вестись. Дефолт — ВКЛ."),
    # ── Раунд 10.43 (MCA-19, ADR-1028-19 D16/D17): главный тумблер модуля ──
    ("VISION_ENABLED", "Модуль распознавания изображений включён",
     "flags_module_vision",
     "Бот разбирает присланные картинки: читает текст на изображении и "
     "кратко описывает увиденное — в контексте исходного сообщения, без "
     "отдельных постов. Выключено — новые разборы не запускаются, "
     "сохранённые читаются без нового запроса."),
    # ── ASAP5 §22 (REQ-ADMIN-TYPES): подраздел «Типы медиа» ──
    ("VISION_MEDIA_PHOTO_DOCS", "Типы медиа: фото и изображения-документы",
     "flags_vision_media_types",
     "Авто-разбор присланных фото и картинок-документов. Заводское "
     "значение — включено при включённом модуле распознавания; главный "
     "тумблер Vision сохраняет приоритет."),
    ("VISION_MEDIA_STATIC_STICKERS", "Типы медиа: статические стикеры",
     "flags_vision_media_types",
     "Авто-разбор статических стикеров (webp). Заводское значение — "
     "включено; главный тумблер Vision сохраняет приоритет."),
    ("VISION_MEDIA_GIF_ANIMATIONS", "Типы медиа: GIF и анимации",
     "flags_vision_media_types",
     "Разбор GIF и Telegram-анимаций по кадру-обложке (движение не "
     "анализируется — честная пометка). Заводское значение — включено; "
     "главный тумблер Vision сохраняет приоритет."),
    ("VISION_MEDIA_ANIMATED_STICKERS", "Типы медиа: анимированные и видеостикеры",
     "flags_vision_media_types",
     "Разбор TGS/WebM-стикеров по обложке (исходные байты не анализируются "
     "— честная пометка). Заводское значение — включено; главный тумблер "
     "Vision сохраняет приоритет."),
    ("VISION_MEDIA_VIDEO_PREVIEWS", "Типы медиа: превью видео и видеосообщений",
     "flags_vision_media_types",
     "Разбор превью видео и видеокружков по кадру-обложке (превью, не "
     "полный просмотр — честная пометка). Заводское значение — включено; "
     "главный тумблер Vision сохраняет приоритет."),
]

# ── limits: числа/таймауты/кулдауны/бюджеты ─────────────────────────────────
# (field, title_ru, type, group, description)
_LIMITS: list[tuple] = [
    ("ALAN_REPLY_INTERVAL", "Интервал ответа Лехи (сообщений)", "int", "limits_alan",
     "Через сколько сообщений Леха отвечает. 10 — примерно каждое десятое."),
    ("KOSTIK_REPLY_PROBABILITY", "Вероятность ответа Костика", "float", "limits_kostik",
     "Шанс, что Костик ответит на сообщение. 0 — никогда, 1 — на каждое."),
    ("DEAD_PAGE_CAPTION_MAX_CHARS", "Макс. символов капшна dead page", "int", "limits_deadpage",
     "Максимальная длина подписи под постом. Больше — длиннее подпись."),
    ("DEAD_PAGE_COOLDOWN", "Кулдаун dead page, сек", "float", "limits_deadpage",
     "Пауза между постами dead page. Больше — бот постит реже."),
    ("DEAD_PAGE_MAX_FORWARD_RETRIES", "Ретраи подбора dead page", "int", "limits_deadpage",
     "Сколько раз бот подбирает другой пост, если не нашёл подходящий. Больше — надёжнее."),
    ("GIF_INTERVAL", "Интервал гифки (сообщений)", "int", "limits_media_permsoc",
     "Через сколько сообщений бот кидает гифку. Меньше — чаще гифки."),
    ("ALAN_GREETING_COOLDOWN", "Кулдаун приветствия Лехи, сек", "int", "limits_alan",
     "Как часто Леха здоровается. Больше — реже приветствия."),
    ("ALAN_SILENCE_GREETING_HOURS", "Порог тишины Лехи, часов", "float", "limits_alan",
     "Сколько тишины в чате, чтобы Леха поприветствовал снова. Больше — реже приветствия."),
    ("SLAVIC_PHOTO_INTERVAL", "Интервал фото Славика (сообщений)", "int", "limits_media_permsoc",
     "Через сколько сообщений Славик кидает фото. Меньше — чаще фото."),
    ("COMMON_COOLDOWN", "Общий кулдаун common-медиа, сек", "float", "limits_media_permsoc",
     "Общая пауза между любыми медиа-реакциями. Больше — бот спокойнее."),
    ("DANGER_COOLDOWN", "Кулдаун danger-медиа, сек", "float", "limits_media_permsoc",
     "Пауза между danger-медиа. Больше — реже опасные реакции."),
    ("SELFDEV_COOLDOWN", "Кулдаун selfdev, сек", "float", "limits_media_permsoc",
     "Пауза между ответами на «саморазвитие». Больше — реже реакции."),
    ("WORK_COOLDOWN", "Кулдаун work, сек", "float", "limits_media_permsoc",
     "Пауза между ответами на «устал» и подобные. Больше — реже реакции."),
    ("MIMIC_MIN_WORDS", "Мин. слов для мимикрии", "int", "limits_mimic",
     "Сколько слов должно быть в сообщении, чтобы бот его передразнил. Больше — реже мимикрия."),
    ("MIMIC_COOLDOWN", "Кулдаун мимикрии, сек", "float", "limits_mimic",
     "Пауза между передразниваниями. Больше — реже мимикрия."),
    ("SLAVIK_MIMIC_MIN_WORDS", "Мин. слов для мимикрии Славика", "int", "limits_mimic",
     "Минимальная длина сообщения для мимикрии Славика. Больше — реже мимикрия."),
    ("SLAVIK_MIMIC_COOLDOWN", "Кулдаун мимикрии Славика, сек", "float", "limits_mimic",
     "Пауза между передразниваниями Славика. Больше — реже мимикрия."),
    ("OLYA_COOLDOWN", "Кулдаун Оли, сек", "float", "limits_media_permsoc",
     "Пауза между реакциями на видео Оли. Больше — реже реакции."),
    ("SUMMARY_WINDOW_HOURS", "Окно генерации саммари, часов", "float", "limits_memory",
     "За какой период брать сообщения для пересказа. Больше — шире охват, но дороже."),
    ("FULL_MEMORY_RETENTION_DAYS", "Хранение сырых сообщений, дней", "int", "limits_memory",
     "Сколько дней хранить исходные сообщения. Больше — память полнее, но тяжелее."),
    ("ARCHIVE_MEMORY_RETENTION_DAYS", "Срок жизни архивных фактов, дней", "int", "limits_memory",
     "Сколько дней живут факты в архиве памяти. Больше — дольше помнит, но растёт база."),
     # ASAP-2 §1/§13 (контракт (j)): ключ — строго Legacy-секция; подпись
     # verbatim §13:2445–2449 («не влияет на Hybrid Article»).
     ("MAX_SUMMARY_PARTS", "Макс. частей Legacy-саммари (Telegram)", "int",
      "limits_summary_legacy",
      "Максимальное число обычных Telegram-сообщений, на которые может быть "
      "разбит Legacy Summary. Не влияет на Hybrid Article."),
    ("SUMMARY_TIMEZONE", "Часовой пояс саммари", "str", "limits_summary",
     "Часовой пояс для границ дня пересказа. Меняется, если бот в другом поясе."),
    # 10.20 (БЛОК 5.1, О4 FINAL, ADR-1020-3): «Часовой пояс чата» — per-chat
    # ключ limits.chat_timezone для Time Injection (диалог ≠ расписания
    # воркеров). Пусто → фолбэк на «Часовой пояс саммари».
    # UR-F (UR-24.2/UR-29.1): канонический ключ limits.chat_timezone скрыт
    # из общего каталога — ЕДИНСТВЕННАЯ редакторская поверхность «Модули →
    # Время» (вкладка mod_time, GET/POST /api/config/time). Значение и
    # per-chat override читаемы (ChatClock), запись идёт только через
    # поверхность «Время».
    ("CHAT_TIMEZONE", "Часовой пояс чата", "str", "limits_chat_behavior",
     "Единственный IANA-пояс чата: в нём бот называет текущее время в "
     "диалоге. Редактируется ТОЛЬКО в «Модули → Время» (с полным "
     "справочником зон, часами и наследованием); в общем каталоге поля нет."),
    ("SUMMARY_THROTTLE_SECONDS", "Троттлинг /summary, сек", "float", "limits_summary",
     "Минимальная пауза между запросами пересказа. Больше — реже можно просить."),
    ("SUMMARY_CHUNK_DELAY", "Пауза между чанками саммари, сек", "float", "limits_summary",
     "Пауза между частями длинного пересказа. Больше — мягче для лимитов, дольше ответ."),
    ("SUMMARY_MAX_WINDOW_MESSAGES", "Сколько сообщений берётся в пересказ", "int", "limits_memory",
     "Сколько сообщений максимум берётся в пересказ. Больше — полнее, но дороже."),
    ("SUMMARY_MAX_MESSAGE_CHARS", "Макс. длина одного сообщения (символов)", "int", "limits_summary",
     "Максимальная длина одного сообщения в пересказе. Больше — учитываются длинные сообщения."),
     # ASAP-2 §11 (полное разделение бюджетов): Legacy-секция; Hybrid читает
     # свои limits.summary_hybrid_context_* (эти ключи его не касаются).
     ("SUMMARY_MAX_CONTEXT_CHARS", "Legacy: потолок текста для нейросети (символов)",
      "int", "limits_summary_legacy",
      "Потолок текста обычного (Legacy) саммари, отдаваемого нейросети. Больше "
      "— точнее, но дороже и медленнее. На Hybrid-статью не влияет."),
     # ASAP-2.1 (ADR-1028-1 D1, контракт (i)): 6 limits.summary_filter_* ключей
     # УДАЛЕНЫ из каталога вместе с префильтром (старые БД-значения игнорируются).
    ("SUMMARY_RAG_L2_LIMIT", "Сколько фактов памяти берётся (средний уровень)", "int", "limits_graph",
     "Сколько фактов памяти берётся на втором уровне. Больше — контекстнее, дороже."),
    ("SUMMARY_RAG_L3_LIMIT", "Сколько фактов памяти берётся (глубокий уровень)", "int", "limits_graph",
     "Сколько фактов памяти берётся на третьем уровне. Больше — точнее, дороже."),
    ("SUMMARY_COMPRESS_BATCH", "Сколько сообщений сжимать за раз", "int", "limits_summary",
     "Сколько сообщений сжимается за раз. Больше — быстрее, но грубее."),
    ("SUMMARY_RETRY_ONCE_PAUSE", "Пауза повтора генерации, сек", "float", "limits_summary",
     "Пауза перед повторной попыткой, если пересказ не удался. Больше — терпеливее."),
    ("SUMMARY_STREAM_EDIT_INTERVAL_PRIVATE", "Темп стрим-правок (приват)", "float", "limits_summary",
     "Как часто обновлять пересказ в личной переписке. Меньше — живее, но больше правок."),
    ("SUMMARY_STREAM_EDIT_INTERVAL_GROUP", "Темп стрим-правок (группа)", "float", "limits_summary",
     "Как часто обновлять пересказ в группе. Меньше — живее, но больше правок."),
    ("GRAPH_EDGE_WEIGHT_INCREMENT", "Инкремент веса ребра графа", "int", "limits_graph",
     "Насколько растёт связь между людьми и темами при упоминании. Больше — быстрее запоминает связи."),
    ("GRAPH_TOP_EDGES_LIMIT", "Связей-рёбер в саммари", "int", "limits_graph",
     "Сколько связей показывать в пересказе. Больше — подробнее, но длиннее."),
    ("GRAPH_EXTRACT_MAX_TRIPLETS", "Макс. триплетов за extraction", "int", "limits_graph",
     "Сколько фактов вытаскивать за один проход. Больше — полнее, но дороже."),
    ("GRAPH_FACT_TTL_DAYS", "Срок жизни фактов, дней", "int", "limits_graph",
     "Срок жизни факта без упоминаний. Больше — дольше помнит."),
    ("GRAPH_RAG_FACTS_LIMIT", "Сколько фактов памяти брать", "int", "limits_graph",
     "Сколько фактов берётся для ответа по памяти. Больше — контекстнее, дороже."),
    ("GRAPH_RAG_CONTEXT_MAX_CHARS", "Потолок контекста памяти, символов", "int", "limits_graph",
     "Максимальный размер фактов, отдаваемых нейросети. Больше — точнее, дороже."),
    ("MEMORY_COMMANDS_REMEMBER_TTL_DAYS", "Срок «запомни» для участников, дней (0 = вечно)", "int", "limits_memory",
     "Через сколько дней забывается факт из «запомни» (origin user_memory). Пусто/0 — хранить вечно."),
    # F3 (10.19, ADR-1019-8 D2/D4): срок хранения импортированной истории.
    # Sentinel семейства retention (0 = вечно), НЕ бюджета.
    ("IMPORT_HISTORY_RETENTION_DAYS", "Хранение импорта (дней)", "int", "limits_memory",
     "Сколько дней хранить импортированную историю переписки (сырьё для "
     "поиска по памяти). 0 — вечно: удаление импорта КАТЕГОРИЧЕСКИ запрещено "
     "(значение `0` из данных сида целевого чата). Больше 0 — хранить N дней; перед удалением — "
     "архив и бэкап. Отрицательное значение не имеет смысла → глобальный "
     "дефолт (180)."),
    ("GRAPH_MEMORIZE_MAX_BATCH_RETRIES", "Ретраи memorize-батча", "int", "limits_graph",
     "Сколько раз повторить сохранение фактов при сбое. Больше — надёжнее."),
    ("GRAPH_MEMORIZE_BATCH_RETRY_BACKOFF", "Пауза между повторами пакета, сек", "float", "limits_graph",
     "Пауза перед повтором сохранения фактов. Больше — спокойнее при сбоях."),
    ("SEARCH_MAX_SYMBOLS", "Длина ответа отдельного SmartSearch (сохранённое значение)", "int", "limits_search",
     "Явный пользовательский максимум ответа отдельного SmartSearch при ручном "
     "режиме подробности (limits.search_response_mode=manual/legacy_manual). "
     "Не действует в «Авто» и не ограничивает Direct/Initiative/Фактчек."),
    ("SEARCH_RESPONSE_MODE", "Подробность ответа SmartSearch: режим", "str", "limits_search",
     "auto — адаптивно по вопросу и реальной ёмкости модели; manual — "
     "использовать сохранённый максимум. Только отдельный SmartSearch."),
    ("SEARCH_COOLDOWN_MODE", "Пауза между командами SmartSearch: режим", "str", "limits_search",
     "none — без искусственной паузы (реальные лимиты провайдеров сохраняются); "
     "auto — без искусственной паузы; manual — своя пауза из "
     "limits.search_cooldown_seconds. Не для Direct/Initiative/Фактчек."),
    ("SEARCH_CONTEXT_MODE", "Контекст SmartSearch: режим", "str", "limits_search",
     "auto — адаптивный релевантный контекст существующим композером; manual — "
     "сохранённое число последних сообщений."),
    ("SEARCH_STRATEGY_MODE", "Стратегия поиска: режим", "str", "limits_search",
     "auto — адаптивный выбор источников по классу вопроса и их доступности; "
     "manual — явный список проверенных бесплатных провайдеров."),
    ("SEARCH_STRATEGY_PROVIDER_IDS", "Стратегия поиска: провайдеры вручную", "str", "limits_search",
     "Канонические id бесплатных провайдеров через запятую для ручной "
     "стратегии (например, tavily,diffbot). Неизвестные/платные отклоняются."),
    ("SEARCH_CANDIDATES_MODE", "Кандидаты поиска: режим", "str", "limits_search",
     "auto — объём кандидатов по сложности вопроса, покрытию и реальной "
     "ёмкости чтения; manual — явный предел кандидатов."),
    ("SEARCH_CANDIDATES_LIMIT", "Кандидаты поиска: ручной предел", "int", "limits_search",
     "Положительное целое для manual-режима кандидатов; авто режим значение "
     "игнорирует."),
    ("SEARCH_CAPACITY_MODE", "Техническая ёмкость поиска: режим", "str", "limits_search",
     "auto — из реального окна модели и фактического запроса; manual — явный "
     "предел оператора без ослабления платформенных пределов."),
    ("SEARCH_CAPACITY_CHARS", "Техническая ёмкость поиска: ручной предел, символов", "int", "limits_search",
     "Положительное целое для manual-режима ёмкости; авто режим значение "
     "игнорирует."),
    ("SEARCH_DEADLINE_MODE", "Общий дедлайн поиска: режим", "str", "limits_search",
     "auto — дедлайн вызывающего/Фактчека/модели, иначе без скрытого общего "
     "отсечения; manual — явный положительный общий дедлайн."),
    ("SEARCH_DEADLINE_SECONDS", "Общий дедлайн поиска: ручные секунды", "float", "limits_search",
     "Положительный общий дедлайн в секундах для manual-режима; дочерние "
     "таймауты не превышают остаток."),
    ("SEARCH_PROVIDER_TIMEOUT_SECONDS", "Таймаут одного поисковика, сек (расширенное)", "float", "limits_search",
     "Явное переопределение сетевого таймаута одного провайдера; пусто — "
     "заводские 5/10/15 секунд сетевой гигиены."),
    ("SEARCH_TOOL_TIMEOUT_SECONDS", "Таймаут инструмента поиска, сек (расширенное)", "float", "limits_search",
     "Явное ограничение одного tool-вызова поиска; пусто — без скрытого "
     "общего отсечения (работают дедлайн и сетевые таймауты)."),
    ("FACTCHECK_MAX_SYMBOLS", "Длина ответа фактчека, символов", "int", "limits_factcheck",
     "Максимальная длина проверки фактов. Больше — подробнее, но дольше и дороже."),
    ("SEARCH_COOLDOWN_SECONDS", "Кулдаун поиска, сек", "float", "limits_search",
     "Пауза между поисковыми запросами. Больше — бот реже ищет в интернете и меньше нагружает поисковые сервисы."),
    ("FACTCHECK_COOLDOWN_SECONDS", "Кулдаун фактчека, сек", "float", "limits_factcheck",
     "Пауза между проверками фактов. Больше — бот реже проверяет."),
    ("YOUTUBE_MAX_SYMBOLS", "Лимит YouTube, символов", "int", "limits_youtube",
     "Максимальная длина пересказа видео. Больше — подробнее, но дольше и дороже."),
    ("WEBPAGE_MAX_SYMBOLS", "Лимит веб-страниц, символов", "int", "limits_web",
     "Максимальная длина пересказа страницы. Больше — подробнее, но дольше и дороже."),
    ("YOUTUBE_COOLDOWN_SECONDS", "Кулдаун YouTube, сек", "float", "limits_youtube",
     "Пауза между пересказами видео. Больше — бот реже пересказывает."),
    ("WEBPAGE_COOLDOWN_SECONDS", "Кулдаун веб-страниц, сек", "float", "limits_web",
     "Пауза между пересказами страниц. Больше — бот реже пересказывает."),
    ("CHECKUP_COOLDOWN_SECONDS", "Кулдаун чекапа, сек", "float", "limits_checkup",
     "Пауза между запросами сводки о здоровье. Больше — реже чекап."),
    ("CHECKUP_MAX_SYMBOLS", "Длина ответа чекапа, символов", "int", "limits_checkup",
     "Максимальная длина сводки о здоровье. Больше — подробнее, но дольше и дороже."),
    ("CHECKUP_MAX_INPUT_SYMBOLS", "Потолок входа чекапа, символов", "int", "limits_checkup",
     "Сколько данных максимум берётся для сводки. Больше — полнее, но дороже."),
    ("INFO_COOLDOWN_SECONDS", "Кулдаун /info, сек", "float", "limits_service",
     "Пауза между запросами справки. Больше — реже отдаётся справка."),
    ("CHAT_GLOBAL_CONTEXT_LIMIT", "Мягкая граница первичного чтения <Global_Context>", "int", "limits_chat",
     "Сколько последних сообщений первично читает Global_Context. Это мягкая граница чтения, не потолок retrieval: старые релевантные сообщения могут добираться отдельным каналом."),
    ("CHAT_BURST_LIMIT", "Обращений подряд до кулдауна", "int", "limits_chat",
     "Сколько обращений подряд без перерыва разрешено. Меньше — бот чаще уходит в паузу."),
    ("CHAT_COOLDOWN_SECONDS", "Кулдаун direct_chat, сек", "float", "limits_chat",
     "Пауза между ответами в прямом чате. Больше — бот реже отвечает."),
    ("CHAT_DIRECT_REPLY_TTL_DAYS", "История того, кому бот уже отвечал, дней", "int", "limits_chat",
     "Сколько дней хранить историю «кому бот уже отвечал» (антиспам и "
     "факты прямых ответов). Это НЕ срок жизни всей памяти: память живёт "
     "по своим правилам. Пусто = 30 (дефолт), 0 = вечно."),
    ("CHAT_GLOBAL_CONTEXT_MAX_CHARS", "Потолок <Global_Context>, символов", "int", "limits_chat",
     "Максимальный размер фона разговора. Больше — точнее, но дороже."),
    ("CHAT_THREAD_MAX_DEPTH", "Глубина <Conversation_Thread>", "int", "limits_chat",
     "Сколько последних сообщений видеть в ветке. Больше — контекстнее, но дороже."),
    ("CHAT_THREAD_MAX_CHARS", "Потолок <Conversation_Thread>, символов", "int", "limits_chat",
     "Максимальный размер ветки. Больше — точнее, но дороже."),
    # EVOL-031: параметры SMART_CACHE_TTL_SECONDS/SMART_CACHE_MAX_ROWS
    # («Умный кэш») удалены вместе с кешем готовых ответов; потолок строк
    # общей таблицы smart_cache (маркеры/срезы) — env-only
    # SMART_CACHE_MAX_ROWS (в каталог не возвращается).
    # UR-F (UR-21.20): технические ожидания очереди переехали из
    # «Прямой чат: контекст» в «Служебное» (= «Технические ограничения»
    # на вкладке «Диагностика»); safety-семантика значений сохранена.
    ("CHAT_LOCK_WAIT_SECONDS", "Таймаут per-chat замка, сек", "float", "limits_service",
     "Техническое ожидание очереди: сколько ждать, пока чат освободится. "
     "Больше — терпеливее, но дольше тишина. Safety-пределы сохранены."),
    ("CHAT_LOCK_MAX_ENTRIES", "Потолок словаря замков (снято)", "int", "limits_chat",
     "Не работает: неиспользуемый параметр — рантайм его не читает "
     "(UR-21.21). Сохраняется для совместимости, из рабочего UI выведено."),
    ("SMARTMODULE_CONCURRENCY_PER_CHAT", "Одновременных запросов нейросети на чат", "int", "limits_chat",
     "Сколько генераций одного чата могут выполняться одновременно; 1 = строгая очередь (как раньше)."),
    ("SMARTMODULE_CONCURRENCY_WAIT_SECONDS", "Ожидание слота генерации (smart module), сек", "float", "limits_service",
     "Техническое ожидание очереди: сколько ждать свободный слот в "
     "поиске/фактчеке/ютубе/вебе/чекапе. Больше — терпеливее, но дольше "
     "тишина. Safety-пределы сохранены."),
    ("GRAPH_DEDUP_SIMILARITY_HIGH", "Порог дедупа HIGH", "float", "limits_graph",
     "Выше порога — факты считаются дублями. Больше — реже дубли, но грязнее память."),
    ("GRAPH_DEDUP_SIMILARITY_LOW", "Порог дедупа LOW", "float", "limits_graph",
     "Нижний порог похожести. Больше — реже считаются дублями, но память грязнее; меньше — чаще объединяются похожие факты."),
    ("GRAPH_DEDUP_WEIGHT_BONUS", "Бонус веса при подтверждении", "float", "limits_graph",
     "Насколько растёт факт, когда его повторили. Больше — важнее повторения."),
    ("GRAPH_UNCONFIRMED_RETENTION_DAYS", "Ретенция unconfirmed, дней", "int", "limits_graph",
     "Сколько жить неподтверждённым фактам. Больше — дольше шанс подтвердиться."),
    ("MEMORY_BACKUP_KEEP", "Ротация бэкапов (файлов)", "int", "limits_memory",
     "НЕ действует: по политике владельца (UPD3 №5) хранится ровно 1 бэкап БД. Значение игнорируется (см. services/disk_retention.py)."),
    ("MEMORY_BACKUP_HOUR", "Час бэкапа (HH:MM)", "str", "limits_memory",
     "Во сколько создавать бэкап памяти. Лучше ночь — меньше нагрузка."),
    ("EMBED_CACHE_TTL_DAYS", "Срок жизни кэша отпечатков, дней", "int", "limits_memory",
     "Сколько хранить «отпечатки» текстов. Больше — быстрее поиск, но тяжелее."),
    ("EMBED_CACHE_MAX_ROWS", "Потолок строк кэша эмбеддингов", "int", "limits_memory",
     "Сколько «отпечатков» максимум хранить. Больше — больше попаданий, но тяжелее."),
    ("DB_WAL_CHECKPOINT_HOURS", "Период сжатия журнала базы, часов", "int", "limits_service",
     "Технический: как часто ужимать журнал БД. Обычно не трогать."),
    ("FACTCHECK_CONTEXT_MESSAGES", "Окно контекста фактчека (сообщений)", "int", "limits_factcheck",
     "Сколько сообщений берётся для проверки факта. Больше — точнее, но дороже."),
    # 10.23 (F2, ADR-1023-2): двунаправленное окно фактчека (Δ каталога +2).
    # Legacy-ключ выше — внутренний (hidden): источник одноразовой миграции,
    # из UI-раздела фактчека убран.
    ("FACTCHECK_CONTEXT_BEFORE", "Контекст фактчека: сообщений до тейка", "int", "limits_factcheck",
     "Сколько сообщений ДО проверяемого сообщения видит фактчек. Больше — шире контекст, но дороже."),
    ("FACTCHECK_CONTEXT_AFTER", "Контекст фактчека: сообщений после тейка", "int", "limits_factcheck",
     "Сколько сообщений ПОСЛЕ проверяемого сообщения видит фактчек (реакции, уточнения). Больше — шире контекст, но дороже."),
    ("SEARCH_CONTEXT_MESSAGES", "Окно контекста поиска (сообщений)", "int", "limits_search",
     "Сколько сообщений берётся для поиска. Больше — точнее, но дороже."),
    ("CHAT_CONTEXT_FILL_RATIO", "Порог заполнения окна (legacy, не триггер)", "float", "limits_chat",
     "Не действует как триггер конспекта: обновление идёт по watermark и "
     "вытеснению живого хвоста. Ключ сохранён для совместимости и выведен "
     "из пользовательского редактирования (UR-21)."),
    ("CHAT_RUNNING_SUMMARY_TAIL", "Внутренний хвост сборки конспекта", "int", "limits_chat",
     "Сколько последних сообщений дословно добавить в запрос сборки конспекта. Это внутренний fallback сборки, а не барьер или размер окна L1/L2."),
    ("RUNNING_SUMMARY_TTL_MINUTES", "Срок жизни бегущего конспекта, минут", "int", "limits_chat",
     "Сколько живёт бегущий конспект без обновлений. Больше — дольше помнит."),
    # F3 (10.19, ADR-1019-3 D2): группа limits_chat → limits_chat_context.
    # F4 (10.19, ADR-1019-4 D5): sentinel: -1 = безлимит (потолок
    # безопасности), 0 = не задано → глобальный дефолт. Единицы в UI —
    # «слов (кусочков текста)» (round-10.9 jargon-гейт запрещает слово
    # «токен» в пользовательских текстах; технически это токены).
    # Простыми словами (почему было 869): фон собирался с code-дефолтом 1000,
    # из которых «запас безопасности» ×1.15 оставлял 869 — это была не
    # настройка владельца, а жёсткий дефолт в коде; теперь дефолт 5000.
    ("CHAT_GLOBAL_CONTEXT_MAX_TOKENS", "Контекст: фон разговора, слов (кусочков текста)", "int", "limits_chat_context",
     "Сколько памяти бот видит в одном ответе (фон: свежий хвост + "
     "конспект). 0 — не задано (глобальный дефолт); −1 — безлимит "
     "(ограничен только потолком безопасности). Больше — помнит шире, но "
     "дороже."),
    ("CHAT_THREAD_MAX_TOKENS", "Контекст: ветка ответов, слов (кусочков текста)", "int", "limits_chat_context",
     "Размер ветки (reply-цепочки), которую бот видит в ответе. 0 — не задано "
     "(глобальный дефолт); −1 — безлимит (в пределах потолка безопасности). "
     "Больше — точнее, но дороже."),
    # ── Раунд 8 (T-793/T-798/T-801, spec §3.G2): контекст-слой ──
    ("CHAT_MAP_PARTICIPANTS_HOURS", "Период активных участников карты, часов", "int", "limits_chat",
     "За сколько часов сообщений считаются «активные участники» для карты имён. Больше — карта шире, но дороже."),
    ("CHAT_MAP_PARTICIPANTS_CAP", "Потолок строк карты участников", "int", "limits_chat",
     "Сколько участников максимум в карте имён. Больше — полнее, но дороже."),
    ("CHAT_BRANCH_CONTEXT_HOPS", "Ходов в итоге ветки <Conversation_Branch>", "int", "limits_chat",
     "Сколько последних ходов reply-цепочки показывать над фоном. Больше — полнее, но дороже."),
    ("CHAT_CURRENT_QUESTION_MAX_CHARS", "Лимит вопроса (не работает)", "int", "limits_chat",
     "Не действует: рантайм значение не читает (SXR-C2-01 снял символьный "
     "потолок, полный текст доходит до L1/Writer'а). Ключ сохранён для "
     "совместимости и выведен из пользовательского редактирования "
     "(UR-21.01)."),
    ("CHAT_LEVEL2_MIN_RAW_COUNT", "Порог сжатия в широкий фон (legacy)", "int", "limits_chat",
     "Рантайм не использует как порог: широкий фон продвигается по watermark и непокрытому диапазону. Ключ сохранён для совместимости."),
    ("CHAT_LEVEL2_MAX_CHARS", "Макс. длина широкого фона (символов)", "int", "limits_chat",
     "Сколько символов широкого фона показывать в Global_Context. Больше — глубже история, но дороже."),
    ("CHAT_RAG_DEDUP_OVERLAP_RATIO", "Порог совпадения факта с фоном, доля", "float", "limits_rag",
     "Доля слов факта, уже найденных в фоне, после которой факт не повторяется в блоке памяти."),
    # ASAP-2 §11: Legacy-секция (Hybrid — limits.summary_hybrid_context_tokens).
    ("SUMMARY_MAX_CONTEXT_TOKENS", "Legacy: потолок контекста пересказа, токенов",
     "int", "limits_summary_legacy",
     "Максимальный размер контекста обычного (Legacy) пересказа. Больше — "
     "полнее, но дороже. На Hybrid-статью не влияет."),
    ("CHAT_SILENCE_AFTER_COOLDOWNS", "Частота участия: пауза после кулдаунов", "int", "limits_chat_behavior",
     "Антиспам, не стиль ответа: сколько кулдаунов подряд до «молчания» "
     "(бот перестаёт отвечать, пока не появится новое обращение). "
     "Меньше — бот быстрее замолкает."),
    ("CHAT_STYLE_ANCHORS_COUNT", "Число стилевых якорей (снято)", "int", "limits_chat_behavior",
     "Не работает: секция стилевых якорей удалена из сборки ответа "
     "(UR-14). Значение сохраняется, но рантайм его не читает."),
    ("CHAT_STYLE_ANCHOR_MAX_CHARS", "Обрезка якоря (снято), символов", "int", "limits_chat_behavior",
     "Не работает: секция стилевых якорей удалена из сборки ответа "
     "(UR-14). Значение сохраняется, но рантайм его не читает."),
    ("TYPING_INTERVAL_SECONDS", "Интервал «печатает…», сек", "float", "limits_chat_behavior",
     "Как часто обновлять индикатор «печатает…». Меньше — живее, но больше запросов."),
    # UR-F (UR-21.23): честная лексика «Свобода формулировок» — сэмплинг
    # применяется ТОЛЬКО к модели ответов (не web/context/память); пометку
    # «провайдер игнорирует температуру» отдаёт effective-config
    # (reason_inactive в /api/config, см. provider_ignores_temperature).
    ("CHAT_TEMPERATURE_PRECISE", "Свобода формулировок: точный", "float", "limits_temperature",
     "Сэмплинг модели ответов в режиме «Точный». Влияет только на подбор "
     "слов, не на объём ответа и не на то, какие факты бот использует."),
    ("CHAT_TEMPERATURE_BALANCED", "Свобода формулировок: сбалансированный", "float", "limits_temperature",
     "Сэмплинг модели ответов в режиме «Сбалансированный». Влияет только на "
     "подбор слов, не на объём ответа и не на используемые факты."),
    ("CHAT_TEMPERATURE_CHATTY", "Свобода формулировок: болтливый", "float", "limits_temperature",
     "Сэмплинг модели ответов в режиме «Болтливый». Влияет только на подбор "
     "слов, не на объём ответа и не на используемые факты."),
    # Раунд 10.4 (B-8): пресет — выпадающий список (widget/select-опции —
    # поля ParamSpec; опции ниже в _SELECT_WIDGET_PRESETS, REGISTRY без роста).
    ("CHAT_TEMPERATURE_PRESET_DEFAULT", "Свобода формулировок", "str", "limits_temperature",
     "Насколько свободно бот подбирает слова в обычном диалоге: Точный — "
     "строже, Сбалансированный — средне, Болтливый — вольнее. Действует "
     "только на сэмплинг модели ответов: поиск, память и объём контекста он "
     "не заменяет. Если провайдер модели игнорирует температуру, рядом с "
     "полем будет честная пометка об этом."),
    ("GRAPH_FACT_WEIGHT_DIRECT", "Стартовый вес прямых фактов", "float", "limits_graph",
     "Сколько весит факт, сказанный напрямую. Больше — важнее прямые слова."),
    ("GRAPH_FACT_WEIGHT_BOT", "Стартовый вес слов бота о себе", "float", "limits_graph",
     "Сколько весит собственное высказывание бота. Ниже пользовательского — бот легко передумает, если человек поправит."),
    ("GRAPH_FACT_WEIGHT_ARCHIVE", "Стартовый вес архивных фактов", "float", "limits_graph",
     "Сколько весит факт из архива. Больше — важнее архивные факты."),
    ("GRAPH_EPISODE_MERGE_INTERVAL_DAYS", "Интервал слияния эпизодов, дней", "int", "limits_graph",
     "Как часто сливать похожие эпизоды памяти. Меньше — чаще чистка."),
    ("GRAPH_EPISODE_MERGE_BATCH", "Пачка кластеров за прогон", "int", "limits_graph",
     "Сколько кластеров сливать за раз. Больше — быстрее, но тяжелее прогон."),
    ("GRAPH_EPISODE_MERGE_MAX_FACTS_PER_CLUSTER", "Потолок фактов в кластере", "int", "limits_graph",
     "Сколько фактов максимум в слитом эпизоде. Больше — полнее, но грубее."),
    ("GRAPH_TIME_DECAY_HALF_LIFE_DAYS", "Half-life time-decay, дней", "float", "limits_graph",
     "Через сколько дней факт вдвое теряет вес. Меньше — быстрее забывает."),
    ("GRAPH_TIME_DECAY_FLOOR", "Пол time-decay", "float", "limits_graph",
     "Минимальный вес, ниже которого факт не падает. Больше — старые факты важнее."),
    # VMQ-MEM-TIME (§3/§4): историческая/автоматическая политика чтения.
    ("GRAPH_HIST_FRESH_TIEBREAK", "История: поправка на свежесть (доля)", "float", "limits_graph",
     "Насколько в исторических вопросах предпочитается более свежий факт при равном смысле. "
     "Ограничена долей веса (0.05 = 5 %): возраст не может перевесить смысловую значимость."),
    ("GRAPH_HIST_HORIZON_DAYS", "История: горизонт поправки, дней", "int", "limits_graph",
     "Через сколько дней поправка на свежесть в исторических вопросах достигает предела. "
     "Дальше возраст факта на его значимость не влияет."),
    ("GRAPH_HIST_REL_FLOOR", "История: порог значимости исторического факта", "float", "limits_graph",
     "Насколько исторический факт должен быть близок по значимости к самому сильному актуальному, "
     "чтобы получить место в явно историческом ответе. Меньше — исторических фактов больше."),
    ("GRAPH_HIST_MAX_SHARE", "История: максимум доли исторических фактов", "float", "limits_graph",
     "Технический потолок доли исторических фактов в обычной выдаче (не квота свежести). "
     "Ограничивает вытеснение актуального состояния старыми фактами."),
    ("GRAPH_MMR_FETCH_K_HISTORICAL", "История: сколько кандидатов смотреть", "int", "limits_graph",
     "Сколько фактов просматривается при историческом/автоматическом отборе до отсева. "
     "Больше — полнее охват лет, но дороже поиск."),
    ("GRAPH_FACTS_PER_USER_QUOTA", "Квота фактов на человека", "int", "limits_graph",
     "Сколько фактов максимум помнить на человека. Больше — полнее память, но тяжелее."),
    ("GRAPH_FACT_TOUCH_EXTEND_DAYS", "На сколько продлевать факт при упоминании, дней", "int", "limits_graph",
     "На сколько продлевается факт при упоминании. Больше — дольше живут важные факты."),
    ("GRAPH_PURGE_PROTECT_WEIGHT", "Вес-гейт защиты от purge", "float", "limits_graph",
     "Факты весом не ниже порога не удаляются при чистке. Больше — чистка агрессивнее."),
    ("GRAPH_PURGE_PROTECT_DAYS", "Свежесть подтверждения для защиты от purge, дней", "int", "limits_graph",
     "Факт, подтверждённый повторением недавно, не удаляется при чистке."),
    ("GRAPH_MMR_LAMBDA", "Разнообразие при отборе, λ (0..1)", "float", "limits_graph",
     "Насколько разнообразными брать факты. 0 — только похожие, 1 — максимум разнообразия."),
    ("GRAPH_MMR_FETCH_K", "Сколько кандидатов смотреть при отборе", "int", "limits_graph",
     "Сколько фактов сначала берётся для разнообразия. Больше — качественнее, но дороже."),
    ("GRAPH_REVIEW_INTERVAL_DAYS", "Интервал пересмотра, дней", "int", "limits_graph",
     "Как часто бот пересматривает память. Меньше — чаще чистка."),
    ("GRAPH_COMPRESSION_LOG_RETENTION_DAYS", "Ретенция лога сжатий, дней", "int", "limits_graph",
     "Сколько хранить историю сжатий памяти. Больше — дольше диагностика."),
    # F3 (10.19, ADR-1019-3 D2): группа limits_chat_budgets → limits_chat_context
    # (в limits_chat_budgets остаются только доли CHAT_BUDGET_*_RATIO).
    ("CHAT_CONTEXT_BUDGET_TOKENS", "Контекст: бюджет Direct, токенов", "int", "limits_chat_context",
     "Реальное рабочее окно: суммарный потолок текста на ответ в прямом "
     "чате (все блоки вместе). 0 — не задано (глобальный дефолт); −1 — "
     "безлимит (агрегатное усечение не применяется, потолки отдельных "
     "блоков действуют). Ручной предел — экспертный осознанный cap: "
     "заниженное значение режет контекст (память/источники теряются), "
     "должен быть не меньше суммы потолков блоков — иначе они режутся "
     "дважды. Больше — полнее, но дороже."),
    ("CHAT_BUDGET_MAP_RATIO", "Доля бюджета: MAP", "float", "limits_chat_budgets",
     "Доля контекста на карту памяти. Больше — важнее карта."),
    ("CHAT_BUDGET_GLOBAL_RATIO", "Доля бюджета: Global", "float", "limits_chat_budgets",
     "Доля контекста на фон разговора. Больше — важнее фон."),
    ("CHAT_BUDGET_THREAD_RATIO", "Доля бюджета: Thread", "float", "limits_chat_budgets",
     "Доля контекста на ветку. Больше — важнее ветка."),
    ("CHAT_BUDGET_RAG_RATIO", "Доля бюджета: память", "float", "limits_rag",
     "Доля контекста на факты памяти. Больше — важнее память."),
    ("CHAT_BUDGET_TARGET_RATIO", "Доля бюджета: Target", "float", "limits_chat_budgets",
     "Доля контекста на целевое сообщение. Больше — важнее само сообщение."),
    ("CHAT_BUDGET_ANCHORS_RATIO", "Доля бюджета: Anchors (снято)", "float", "limits_chat_budgets",
     "Не работает: секция стилевых якорей удалена из сборки ответа (UR-14), "
     "делить контекст на неё больше нечего. Значение сохраняется, но на "
     "ответ не влияет."),
    ("CHAT_BUDGET_BRANCH_RATIO", "Доля бюджета: Branch", "float", "limits_chat_budgets",
     "Доля контекста на итог ветки. Больше — важнее ветка."),
    ("CHAT_BUDGET_RESPONSE_RATIO", "Доля бюджета: Response (снято)", "float", "limits_chat_budgets",
     "Не работает: подтверждённый no-op — рантайм это значение не читает "
     "и искусственный смысл ему не назначается (UR-21.17). Сохраняется "
     "только для совместимости, из рабочего UI выведено."),
    ("CHAT_BUDGET_RESERVE_RATIO", "Fallback-доля резерва вывода", "float",
     "limits_chat_budgets",
     "Применяется только когда провайдер не сообщает предел вывода модели "
     "или resolver выключен. При известном пределе резерв Direct считается "
     "по модели; значение сохраняется для совместимости."),
    # EVOL-031: параметр CHAT_DEDUP_TTL_SECONDS удалён вместе с
    # replay-веткой direct_dedup.
    # SUMMARY_ALIASES — 6-элементная запись: последний элемент widget
    # («keyvalue» → KV-редактор пар «Telegram ID → имя» на фронте, FR-28).
    ("SUMMARY_ALIASES", "Словарь алиасов имён", "json", "limits_user_aliases",
     "Как бот обращается к людям: алиас → имя → никнейм. Пары ID → имя — например {\"138811255\": \"Леха\"}.",
     "keyvalue"),
    ("YOUTUBE_TRANSCRIPT_PROXY_DOMAIN", "Домен прокси-оверрайда", "str", "limits_youtube_proxy",
     "Домен прокси, если используете не Webshare. Пусто — берётся стандартный."),
    ("YOUTUBE_TRANSCRIPT_PROXY_PORT", "Порт прокси-оверрайда", "str", "limits_youtube_proxy",
     "Порт прокси, если используете не Webshare. Пусто — берётся стандартный."),
    ("YOUTUBE_TRANSCRIPT_PROXY_LOCATIONS", "CSV-коды стран Webshare", "str", "limits_youtube_proxy",
     "Коды стран для прокси (например, de,us) — трафик будет выходить оттуда. Пусто — без ограничений. "
     "Не влияет: значение сохраняется в конфиге, но рантайм его не читает (фильтр по странам не применяется)."),
    # CFG-03-F2 (22.10.2026, закрытие backlog «F2-типы CFG-03»): "str" —
    # Settings хранит _env_str (дефолт ''), рантайм значения не читает
    # (честная витрина F1); прежний int-пин не совпадал с типом дефолта.
    ("YOUTUBE_TRANSCRIPT_PROXY_RETRIES", "Повторы при блокировке (Webshare)", "str", "limits_youtube_proxy",
     "Сколько раз повторять запрос субтитров, если прокси заблокировали (пусто — дефолт библиотеки). "
     "Не влияет: значение сохраняется в конфиге, но рантайм его не читает (ретраи каскада заданы кодом)."),
    ("DOWNLOAD_COOLDOWN", "Кулдаун скачивания, сек", "float", "limits_media_download",
     "Пауза между командами скачивания. Больше — реже можно качать."),
    ("VOICE_MAX_DURATION_SECONDS", "Макс. длительность войса, сек", "int", "limits_transcribe",
     "Длиннее этого войса не расшифровываются. Больше — длиннее можно."),
    ("VIDEO_TRANSCRIBE_MAX_SIZE_MB", "Макс. размер видео для расшифровки, МБ",
     "int", "limits_transcribe",
     "Видео больше этого размера по командам „транскрипт/че за видос/…” не расшифровывается. Проверяется по file_size ДО скачивания."),
    ("VIDEO_TRANSCRIBE_MAX_DURATION_SECONDS", "Макс. длительность видео для расшифровки, сек",
     "int", "limits_transcribe",
     "Видео длиннее не расшифровывается. Telegram отдаёт длительность для видео-сообщений; у документов проверки длительности нет."),
    # ── Раунд 3 (видео-пайплайн): медиа-шара + STT-надёжность ──
    ("MEDIA_SHARE_TTL_SECONDS", "Срок жизни опубликованного видео, сек", "int", "limits_video_summary",
     "Сколько секунд OpenRouter может «посмотреть» ролик по временной ссылке. Меньше 60 игнорируется (900)."),
    ("MEDIA_SHARE_MAX_MB", "Потолок публикации видео, МБ", "int", "limits_video_summary",
     "Файл больше не публикуется — пересказ уходит на расшифровку. Больше — тяжелее «смотрение» видео."),
    ("VIDEO_STT_TIMEOUT_SECONDS", "Таймаут расшифровки видео, сек", "float", "limits_transcribe",
     "Сколько ждать ОДНУ стратегию распознавания для видео-файлов (перекрывает Groq/OpenRouter таймауты). Голосовые не трогает."),
    ("VIDEO_SUMMARY_MIN_CHARS", "Мин. символов транскрипта для выжимки", "int", "limits_video_summary",
     "Короче транскрипта выжимка не строится — честная фраза «нет речи». Больше — строже."),
    ("STT_GROQ_MAX_UPLOAD_MB", "Потолок загрузки в Groq, МБ", "int", "limits_transcribe",
     "Файл больше Groq-стратегия пропускается (лимит upload). Больше — риск HTTP 400."),
    ("STT_OPENROUTER_MAX_UPLOAD_MB", "Потолок загрузки в OpenRouter, МБ", "int", "limits_transcribe",
     "Файл больше OpenRouter-стратегия пропускается (base64 input_audio). Больше — риск HTTP 400."),
    # ── Раунд 7 (T-776, spec §3.11): лор чатов — лимиты ──
    ("LORE_MIN_MESSAGES", "Лор чатов: порог сообщений в окне", "int", "limits_lore",
     "Сколько «осмысленных» сообщений нужно в окне, чтобы авто-прогон состоялся. Больше — реже генерации."),
    ("LORE_MIN_MESSAGE_CHARS", "Лор чатов: мин. длина сообщения", "int", "limits_lore",
     "Минимальная длина текста, чтобы сообщение считалось «осмысленным» для авто-лора (команды и медиа-плейсхолдеры отсекаются)."),
    ("LORE_WINDOW_MAX_MESSAGES", "Лор чатов: потолок строк окна", "int", "limits_lore",
     "Сколько сообщений максимум берётся в окно для генерации. Больше — полнее, но дороже."),
    ("LORE_WINDOW_MAX_CHARS", "Лор чатов: потолок символов окна", "int", "limits_lore",
     "Потолок текста окна сообщений для нейросети. Больше — полнее, но дороже."),
    ("LORE_MAX_WORDS", "Лор чатов: бюджет в словах", "int", "limits_lore",
     "Максимум слов авто-лора (подставляется в промпт при генерации)."),
    ("LORE_INJECT_MAX_CHARS", "Лор чатов: cap инжекта", "int", "limits_lore",
     "Потолок символов блока лора в контексте ответа. Урезается авто-лор первым."),
    ("LORE_TICK_MINUTES", "Лор чатов: период тик-цикла", "int", "limits_lore",
     "Как часто фоновый воркер проверяет чаты на необходимость генерации, минут."),
    ("LORE_GENERATE_COOLDOWN", "Лор чатов: пауза между прогонами", "int", "limits_lore",
     "Минимальная пауза между генерациями одного чата, секунд (ручная генерация игнорирует)."),
    # ── Раунд 9 (T-816/T-817, spec §3.6.4): отношения — пороги/периоды ──
    ("RELATIONS_ACQUAINTANCE_MIN_MSG", "Знакомый: мин. сообщений", "int", "limits_relations",
     "Порог msg_total для стадии acquaintance (в паре с мин. днями в чате)."),
    ("RELATIONS_ACQUAINTANCE_MIN_DAYS", "Знакомый: мин. дней в чате", "int", "limits_relations",
     "Порог дней с первого сообщения для acquaintance."),
    ("RELATIONS_REGULAR_MIN_MSG", "Свой: мин. сообщений", "int", "limits_relations",
     "Порог msg_total для стадии regular."),
    ("RELATIONS_REGULAR_MIN_DAYS", "Свой: мин. дней в чате", "int", "limits_relations",
     "Порог дней с первого сообщения для regular."),
    ("RELATIONS_VETERAN_MIN_MSG", "Ветеран: мин. сообщений", "int", "limits_relations",
     "Порог msg_total для стадии veteran (1000)."),
    ("RELATIONS_VETERAN_MIN_DAYS", "Ветеран: мин. дней в чате", "int", "limits_relations",
     "Порог дней с первого сообщения для veteran (365)."),
    ("RELATIONS_HOLD_ABSENT_DAYS", "Держать стадию при отсутствии, дней", "int", "limits_relations",
     "Отсутствие дольше этого срока — стадия НЕ понижается (падает только активность)."),
    ("RELATIONS_STAGE_CHANGE_MIN_DAYS", "Понижение не чаще, дней", "int", "limits_relations",
     "Минимальный интервал между понижениями стадии (анти-откат)."),
    ("RELATIONS_DOWNGRADE_MSG_30D", "Понижение только при сообщений/30д", "int", "limits_relations",
     "Понижение возможно, только если сообщений за 30 дней меньше порога."),
    ("RELATIONS_DECAY_HALF_LIFE_DAYS", "Полураспад активности, дней", "int", "limits_relations",
     "Период, за который вклад сообщения в activity_score падает вдвое."),
    ("RELATIONS_RECALC_TTL_MINUTES", "Пересчёт карточек не чаще, минут", "int", "limits_relations",
     "Как долго не пересчитывать карточки участников повторно."),
    ("RELATIONS_SCAN_MAX_ROWS", "Потолок строк окна скана", "int", "limits_relations",
     "Строк окна decay > порога — окно сжимается вдвое (до 3 итераций)."),
    ("RELATIONS_INJECT_MAX_CHARS", "Потолок блока отношений (символов)", "int", "limits_relations",
     "Потолок символов блока отношений в контексте (600; блок uncuttable бюджетом)."),
    ("RELATIONS_API_MAX_USERS", "Потолок участников в списке", "int", "limits_relations",
     "Лимит refresh/GET relations без явного списка (топ по активности)."),
    # ── Раунд 9 (фикс-раунд, spec §3.6.4/Q11): dig_into_lore — лимиты ──
    ("DIG_MAX_SNIPPETS", "dig_into_lore: сниппетов переписки", "int", "limits_memory",
     "Сколько датированных строк переписки возвращает инструмент (8)."),
    ("DIG_MAX_FACTS", "dig_into_lore: фактов графа", "int", "limits_memory",
     "Сколько строк «факт дата: текст» возвращает инструмент (3)."),
    ("DIG_MAX_SYMBOLS", "dig_into_lore: потолок результата, символов", "int", "limits_memory",
     "Обрезка результата копания (3500). Больше — полнее, но дороже."),
    ("DIG_GRAPH_HOP_DEPTH", "dig_into_lore: глубина граф-обхода имён", "int", "limits_memory",
     "На сколько ходов BFS по рёбрам графа расширять запрос именами людей (2)."),
    ("DIG_YEAR_BACK_WINDOW_DAYS", "dig_into_lore: окно «N лет назад», дней", "int", "limits_memory",
      "Диапазон вокруг даты «N лет назад» в запросе без явного года (2 дня). "
      "Не влияет: значение сохраняется в конфиге, но рантайм его не читает."),
    # ── F1 (cognition-4d-memory, spec §3.2/§7): порог устаревания памяти ────
    ("RAG_STALE_AFTER_DAYS", "Память: срок жизни факта, дней — пометка устаревания", "int", "limits_memory",
     "Факт памяти старше порога получает пометку «возможно устарело» "
     "(180 — примерно 6 месяцев). Ровно порог — ещё не устарел."),
    # ── F2 (cognition-belief-decay, spec §7): охлаждение/воскрешение ────────
    ("BELIEF_INACTIVITY_DAYS", "Убеждения: срок без подкрепления, дней", "int", "limits_memory",
     "Сколько дней убеждение может жить без новых подтверждающих фактов, "
     "прежде чем начнёт терять вес (180 — примерно 6 месяцев)."),
    ("BELIEF_DECAY_PER_MONTH", "Убеждения: потеря веса за месяц", "float", "limits_memory",
     "На сколько падает вес убеждения за каждый просроченный месяц "
     "без подкрепления (0.1)."),
    ("BELIEF_ARCHIVE_THRESHOLD", "Убеждения: порог архива (вес)", "float", "limits_memory",
     "Вес ниже этого порога отправляет убеждение в архив — обычный ответ "
     "его больше не видит (0.3)."),
    ("BELIEF_RESONANCE_PENALTY", "Убеждения: пенальти архива в поиске", "float", "limits_memory",
     "Насколько понижается сходство архивного убеждения при векторном "
     "поиске, чтобы активные шли впереди (0.3)."),
    ("BELIEF_RESONANCE_THRESHOLD", "Убеждения: порог воскрешения (сходство)", "float", "limits_memory",
     "Если косинусное сходство диалога с архивным убеждением не ниже порога, "
     "убеждение возвращается в активные (0.78)."),
    # ── F3 (cognition-deep-sleep, spec §7): лимиты стоимости RAG ────────────
    ("DEEP_SLEEP_TOP_K", "Глубокий сон: кандидатов из памяти", "int", "limits_memory",
     "Сколько найденных памятью фактов глубокий сон берёт на разбор за раз "
     "(20; ограничивает стоимость поиска по всей базе)."),
    ("DEEP_SLEEP_MAX_PARADIGMS", "Глубокий сон: парадигм за прогон", "int", "limits_memory",
     "Потолок новых мета-фактов (парадигм) за один прогон глубокого сна (3)."),
    ("DEEP_SLEEP_TOKENS_PER_DAY", "Глубокий сон: слов в сутки (денежный)", "int", "limits_memory",
     "Суточный запас текста на глубокий сон (40000). Больше — глубже "
     "обобщения, больше расход."),
    # ── Раунд 10 (multi-chat-rbac-byok, F-7 §5.2): бюджет глобального ключа ──
    # F3 (10.19, ADR-1019-3 D2): группа limits_chat → limits_chat_key
    # (раздел «Бюджеты»); описания — человекочитаемые (UPD3 п.2).
    ("CHAT_GLOBAL_KEY_BUDGET_TOKENS", "Лимит токенов общего ключа в сутки (чат)",
     "int", "limits_chat_key",
     "Сколько слов (кусочков текста) бот может потратить на ответы этому "
     "чату за сутки, пока у чата нет своего ключа. 0 — общий ключ чату "
     "запрещён; −1 — безлимит (не считать). Исчерпан — бот ответит заглушкой."),
    ("CHAT_GLOBAL_KEY_BUDGET_REQUESTS", "Лимит вызовов общего ключа в сутки (чат)",
     "int", "limits_chat_key",
     "Сколько ответов (вызовов нейросети) на общем ключе доступно этому чату "
     "за сутки. 0 — общий ключ чату запрещён; −1 — безлимит. По умолчанию 100; "
     "исчерпан — бот честно скажет, что лимит.\n"
     "Своими ключами чат не ограничен — лимит только на общий ключ."),
    # ── Раунд 10 (feature-gates-worker-budget, F-10 §5.2): воркер-бюджет ──
    # (ФИКС R3: группа limits_worker; PG-ключи limits.worker_daily_* /
    # limits.worker_priority_order / limits.worker_budget_jitter_minutes)
    ("WORKER_DAILY_LLM_CALLS_GLOBAL", "Фон: дневной потолок вызовов нейросети (все чаты)",
     "int", "limits_worker",
     "Общий суточный запас вызовов фоновых воркеров (сон, ностальгия, лор). "
     "Исчерпан — отключаются по приоритету."),
    ("WORKER_DAILY_LLM_TOKENS_GLOBAL", "Фон: дневной потолок слов (все чаты)",
     "int", "limits_worker",
     "Общий суточный запас текста для фоновых воркеров."),
    ("WORKER_DAILY_LLM_CALLS_PER_CHAT", "Фон: дневной потолок вызовов нейросети (чат)",
     "int", "limits_worker",
     "Суточный запас вызовов фоновых воркеров для одного чата "
     "(по умолчанию 60). 0 — фоновый расход чата запрещён; −1 — безлимит."),
    ("WORKER_DAILY_LLM_TOKENS_PER_CHAT", "Фон: дневной потолок слов (чат)",
     "int", "limits_worker",
     "Суточный запас текста фоновых воркеров для одного чата "
     "(по умолчанию 300 000). 0 — расход запрещён; −1 — безлимит."),
    ("WORKER_PRIORITY_ORDER", "Фон: порядок деградации воркеров", "str",
     "limits_worker",
     "Порядок приоритетов: последний падает первым (по умолчанию "
     "nostalgia,lore,dream → первым падает dream). CSV имён воркеров."),
    ("WORKER_BUDGET_JITTER_MINUTES", "Фон: разброс тиков, минут", "int",
     "limits_worker",
     "Случайный сдвиг тиков фоновых воркеров (≤ интервал/3)."),
    ("WORKER_BUDGET_TZ", "Фон: таймзона дня бюджетов", "str",
     "limits_worker",
     "Локальная таймзона, в которой считаются сутки бюджета фоновых "
     "воркеров (по умолчанию Asia/Yekaterinburg)."),
    # ── Раунд 10.24 (F7, ADR-1024-3 D1): регулируемый лимит динамических
    # клише. Хардкод 20 снят; дефолт 200, защитный потолок 1000 (clamp в
    # `anticliche_cache.max_patterns()`).
    ("ANTICLICHE_MAX_PATTERNS", "Анти-клише: лимит паттернов", "int",
     "limits_anticliche",
     "Сколько клише забирать из источника и держать в детекторе (1–1000). "
     "По умолчанию 200; больше — полнее фильтр, но дороже проверка."),
    # ── Раунд 10.26 (A5, ADR-1026-17 D9/D4): «Дневной лимит изображений» —
    # глобальное значение по умолчанию + per-chat override (существующее
    # наследование ADR-1018-7 D1). Sentinel `0`=запрет/<0`=безлимит/>0`=cap.
    # Дефолт 60 == env `WORKER_DAILY_IMAGE_CALLS_PER_CHAT`; общая квота
    # всех чатов (`WORKER_DAILY_IMAGE_CALLS_GLOBAL`, env-only) остаётся
    # отдельной UI-строкой и НЕ дублируется этот параметр.
    ("IMAGE_DAILY_LIMIT", "Дневной лимит изображений", "int", "limits_images",
     "Сколько картинок в сутки может выдержать генерация для чата. "
     "0 — генерация запрещена; −1 — безлимит. По умолчанию 60."),
    # ── CFG-02B (§02B.1/§02B.2, ADR-1031-1): «Лимит частоты генерации» —
    # 4 ключа СУЩЕСТВУЮЩЕЙ группы limits_images. Заводской OFF: отдельный
    # тумблер, настройки сохраняются, но применяются только при ON;
    # суточная квота выше действует независимо. Счётчик не смешивается с
    # дневным (state — throttle_state, scope='image_freq').
    ("IMAGE_FREQ_LIMIT_ENABLED", "Лимит частоты генерации", "bool",
     "limits_images",
     "Заводской режим — лимит не действует: генерации не запрещаются и не "
     "замедляются, суточная квота выше работает независимо. Когда лимит "
     "активен, добавляется короткая серия: сколько генераций подряд "
     "разрешено и сколько ждать до следующей серии. Настройки серии хранятся "
     "и при неактивном лимите, но применяются только с активным."),
    ("IMAGE_FREQ_LIMIT_BURST", "Сколько генераций подряд", "int",
     "limits_images",
     "Положительное целое: сколько генераций подряд разрешено до паузы "
     "СЧИТАЯ ту, что списывается перед каждой платной попыткой (например 2 — "
     "две подряд, третья ждёт). По умолчанию 3."),
    # CFG-03-F2 (22.10.2026, закрытие backlog «F2-типы CFG-03»): "float" —
    # Settings хранит _env_float_min (дефолт 300.0), резолвер читает
    # float(...) (persistent_throttling.resolve_image_freq_limits).
    ("IMAGE_FREQ_LIMIT_COOLDOWN_SECONDS", "Время ожидания, секунд", "float",
     "limits_images",
     "Пауза в СЕКУНДАХ до новой серии генераций (300 секунд — 5 минут). "
     "Полное восстановление серии — через это время после последней "
     "допущенной генерации. 0 — пауза не ограничивает. По умолчанию 300."),
    ("IMAGE_FREQ_LIMIT_MODE", "Считать лимит", "str", "limits_images",
     "Один из двух взаимоисключающих режимов: «Для каждого пользователя» — "
     "индивидуальный счётчик на участника (исчерпание одного не блокирует "
     "других), «Общий на весь чат» — один запас серии на весь чат. При "
     "выключенном лимите частоты режим не действует. Заводской выбор — "
     "«Для каждого пользователя»."),
    # ── Раунд 10.43 (MCA-19, ADR-1028-19 D13/D20): владельческие лимиты
    # распознавания изображений. Env-потолки MCA_VISION_* (max bytes/pixels/
    # concurrency) клампят эти значения (spec §8.4). Rate-поля — «N/мин»
    # с залпом (burst): формат "лимит/залп"; защита от лавины, не деньги.
    ("VISION_IMAGE_MAX_DIMENSION", "Распознавание: размер изображения", "int",
     "limits_vision",
     "До скольких пикселей по длинной стороне уменьшать картинку перед "
     "распознаванием (мелкий текст сохраняется; 0 — не уменьшать). "
     "По умолчанию 1600."),
    ("VISION_QUEUE_CAPACITY", "Распознавание: ёмкость очереди", "int",
     "limits_vision",
     "Сколько готовых разборов картинок держать в очереди. Излишек — "
     "в отложенные с ссылкой на исходник. По умолчанию 100."),
    ("VISION_USER_RATE", "Распознавание: лимит участника", "str",
     "limits_vision",
     "Сколько НОВЫХ картинок от одного участника распознавать в минуту, "
     "формат «лимит/залп» (например 10/10 — десять в минуту, залп 10). "
     "Защита от лавины, не денежный лимит."),
    ("VISION_CHAT_RATE", "Распознавание: лимит чата", "str",
     "limits_vision",
     "Сколько новых картинок на весь чат распознавать в минуту, формат "
     "«лимит/залп» (например 60/30). Защита от лавины, не деньги."),
]

# ── reactions: id-списки, слова, пути, названия (не секреты) ────────────────
# (field, title_ru, type, group, description)
_REACTIONS: list[tuple] = [
    ("SLAVIK_USER_ID", "Telegram ID Славика", "int", "reactions_slavik",
     "Кто такой Славик для бота. По этому ID он узнаёт сообщения Славика и его реакции; ошибёшься — Славик замолчит или оживёт не тот человек."),
    ("KOSTIK_USER_ID", "Telegram ID Костика", "int", "reactions_kostik",
     "Telegram ID Костика — для его ответов и мимикрии."),
    # Раунд 10.12 (ADR-1012-1 D4): редактируемый список фраз-реплик Костика
    # (JSON-массив строк, виджет list). Пустой список → молчание.
    ("KOSTIK_REPLIES", "Фразы-реплики Костика", "json", "reactions_kostik",
     "Список фраз, которыми бот отвечает Костю. Каждая фраза — отдельное поле; можно добавлять и удалять.", "list"),
    ("ALAN_USER_ID", "Telegram ID Лехи", "int", "reactions_alan",
     "Telegram ID Лехи — для приветствий и reply-блока."),
    ("ADMIN_USER_ID", "Telegram ID админа", "int", "reactions_admin",
      "Telegram ID администратора — для особых прав и реакций."),
    ("DEAD_PAGE_SOURCE_CHANNEL_USERNAME", "Канал-источник dead page (@d_pages)", "str", "reactions_deadpage",
     "Откуда берутся посты dead page. Указывается с @."),
    ("DEAD_PAGE_SOURCE_CHANNEL_ID", "ID канала-источника dead page", "int", "reactions_deadpage",
     "Числовой ID канала-источника. Меняется, если пересоздали канал."),
    ("DEAD_PAGE_RELAY_CHANNEL_ID", "ID relay-канала dead page", "int", "reactions_deadpage",
     "Куда бот пересылает посты dead page."),
    ("DEAD_PAGE_DIR", "Папка медиа dead page", "str", "reactions_deadpage",
     "Папка с медиа для постов dead page. Относительно корня медиа."),
    ("ALAN_USERNAME", "Юзернейм Лехи", "str", "reactions_alan",
     "Юзернейм Лехи — для упоминаний и фильтров."),
    ("ALAN_GREETING_DIR", "Папка приветствий Лехи", "str", "reactions_alan",
     "Папка с видео-приветствиями Лехи. Относительно корня медиа."),
    ("WAR_CHANNEL_IDS", "CSV ID каналов war-алертов", "str", "reactions_war",
     "Каналы, где бот следит за военными алертами. Через запятую."),
    ("WAR_CHANNEL_USERNAMES", "CSV юзернеймов war-алертов", "str", "reactions_war",
     "Юзернеймы каналов-алертов. Через запятую."),
    ("WAR_REPLIES", "CSV фраз war-алертов", "str", "reactions_war",
     "Фразы-реакции на алерты. Через запятую."),
    ("SLAVIC_RANDOM_DIR", "Папка рандомных фото Славика", "str", "reactions_slavik",
     "Папка, откуда Славик кидает случайные фото. Относительно корня медиа."),
    ("SLAVIC_PHOTO_PATH", "Одиночное фото Славика (deprecated)", "str", "reactions_slavik",
     "Старое поле одиночного фото. Лучше использовать папку рандомных фото."),
    ("COMMON_MEDIA_BASE", "Базовая папка common-медиа", "str", "reactions_common",
     "Корень медиа-реакций (otboy/danger/selfdev/work). Относительно корня медиа."),
    ("DANGER_WORDS", "CSV danger-слов", "str", "reactions_common",
     "Слова-триггеры danger-медиа. Через запятую."),
    ("GIF_PATH", "Файл гифки", "str", "reactions_slavik",
     "Путь к файлу гифки. Относительно корня медиа."),
    ("GOODMORNING_TIME", "Время рассылки (HH:MM)", "str", "reactions_goodmorning",
     "Во сколько бот шлёт утреннюю рассылку. 24-часовой формат."),
    ("GOODMORNING_TZ", "Часовой пояс рассылки", "str", "reactions_goodmorning",
     "Часовой пояс, в котором считается время рассылки. Например, Europe/Moscow."),
    ("GOODMORNING_TARGET_CHAT_IDS", "Список чатов рассылки", "json", "reactions_goodmorning",
     "Куда слать утреннюю рассылку. Список ID чатов."),
    ("GOODMORNING_MEDIA_DIR", "Папка утреннего медиа", "str", "reactions_goodmorning",
     "Папка с медиа для утренней рассылки. Относительно корня медиа."),
    ("MIMIC_VICTIM_USER_IDS", "CSV ID жертв мимикрии", "str", "reactions_mimic",
     "Кого передразнивает бот. Через запятую."),
    ("ALAN_MIMIC_ENABLED", "Мимикрия Лехи", "bool", "reactions_permsoc",
      "Передразнивать сообщения Лехи (нужно также включить общий рубильник „Мимикрия включена”). Других „жертв” из списка этот тумблер не касается."),
    ("VASYA_ENABLED", "Реакция „Вася → АДМИН”", "bool", "reactions_word_reactions",
     "Кто-то написал „Вася” — бот отвечает „АДМИН”; кто-то написал „админ” — бот отвечает „ВАСЯ”. Выключено — реакция молчит."),
    ("KUCHA_ENABLED", "Реакция „куча → ДАЛБАЕБ”", "bool", "reactions_permsoc",
      "Кто-то написал „куча” — бот отвечает „ДАЛБАЕБ”. Выключено — реакции нет (гифка Славика работает независимо)."),
    ("OLYA_USER_ID", "Telegram ID Оли", "int", "reactions_olya",
     "Кто такая Оля. По этому ID бот ловит её видео и реагирует; не тот номер — Оля останется без ответа."),
    ("OLYA_MEDIA_BASE", "Папка медиа Оли", "str", "reactions_olya",
     "Папка с медиа-ответами Оли. Относительно корня медиа."),
    ("OLYA_SAVEASBOT_CHANNEL_IDS", "Канальные ID SaveAsBot", "json", "reactions_olya",
     "Каналы, где Оля реагирует на SaveAsBot. Список ID."),
    ("OLYA_SAVEASBOT_USER_IDS", "Юзер-ID SaveAsBot", "json", "reactions_olya",
     "Пользователи, чьи сообщения Оля ловит по SaveAsBot. Список ID."),
    ("OLYA_CAPTION_TEXT", "Текст капшна Оли", "str", "reactions_olya",
     "Подпись под ответами Оли. Можно менять без перезапуска."),
    ("OLYA_MEDIA_TYPE", "Тип медиа Оли (video/...)", "str", "reactions_olya",
     "Чем отвечает Оля: видео, фото и так далее."),
    ("ALLOWED_SUMMARY_IDS", "Список ID для /summary", "json", "reactions_summary",
     "Кому доступен /summary, если включён «только админ»."),
    ("SUMMARY_TARGET_CHAT_IDS", "Список чатов саммари", "json", "reactions_summary",
     "В каких чатах собирать пересказы. Список ID."),
    ("CHAT_BOTWORD_PATTERN", "Шаблон триггеров «бот»-семьи", "str", "reactions_chat",
     "Шаблон-триггер прямых обращений к боту. Изменять осторожно."),
    ("CHAT_MOOD_NEGATIVE_WORDS", "CSV негативных слов (снято)", "str", "reactions_chat",
     "Не работает: mood-ярлык больше не подмешивается в ответ (UR-16). "
     "Значение сохраняется, но рантайм его не читает."),
    ("CHAT_MOOD_POSITIVE_WORDS", "CSV позитивных слов (снято)", "str", "reactions_chat",
     "Не работает: mood-ярлык больше не подмешивается в ответ (UR-16). "
     "Значение сохраняется, но рантайм его не читает."),
    ("MEMORY_BACKUP_DIR", "Папка бэкапов памяти", "str", "reactions_memory",
     "Куда складывать бэкапы памяти. Относительно корня медиа."),
]


# ── memory: бессрочное хранение (фаза 2, T-755) ────────────────────────────
# (field, title_ru, type, group, description)
_MEMORY: list[tuple] = [
    ("INFINITE_RETENTION", "Бессрочное хранение памяти", "bool",
     "memory_infinite",
     "Отключает удаление и сжатие памяти по срокам: всё хранится "
     "бессрочно (для импорта истории).",
     "basic"),
    # ── Раунд 9 (T-824/T-825, spec §3.6.4): «сон» (группа memory_dream) ──
    # dotted-ключи memory.dream_* (прецедент memory.infinite_retention);
    # дефолты консервативные (Q12: dream_enabled off).

    ("DREAM_ENABLED", "Сон: синтез убеждений (DreamWorker)", "bool",
     "memory_dream",
     "Рубильник фонового DreamWorker: из повторяющихся фактов чата модель "
     "делает устойчивые убеждения (beliefs). Выключено (дефолт в коде) — "
     "включается per-chat/scope. С F7 джоб зарегистрирован всегда, решение "
     "«работать/не работать» принимается ПО КАЖДОМУ чату на тике (override → "
     "глобальный), поэтому OFF отключает дистилляцию, но не «не регистрирует "
     "тик».",
     "basic"),

    ("DREAM_TICK_MINUTES", "Сон: период тика, минут", "int", "memory_dream",
     "Как часто воркер проверяет чаты на новые факты. "
     "Первый «сон» случится внутри ночного окна, когда бы бот ни запустился.",
     "advanced"),

    ("DREAM_WINDOW_START_HOUR", "Сон: окно дистилляций с (час local)", "int",
     "memory_dream",
     "Синтез (тратит деньги) идёт только в эти часы. "
     "Вне окна — бесплатный подбор кластеров.",
     "advanced"),

    ("DREAM_WINDOW_END_HOUR", "Сон: окно дистилляций до (час local)", "int",
     "memory_dream",
     "Конец окна дистилляций (6).",
     "advanced"),

    ("DREAM_INITIAL_WINDOW_HOURS", "Сон: окно прогрева, часов", "int",
     "memory_dream",
     "Первый «сон» чата без watermark берёт факты за этот период (168 = "
     "неделя — история импорта не захлёбывает первый прогон).",
     "advanced"),

    ("DREAM_MIN_NEW_FACTS_PER_CHAT", "Сон: мин. новых фактов для чата", "int",
     "memory_dream",
     "Чат-кандидат тика — только при новых фактах не меньше порога (2).",
     "advanced"),

    ("DREAM_MAX_CHATS_PER_RUN", "Сон: максимум чатов за тик", "int",
     "memory_dream",
     "Потолок чатов одного тика (10), топ по числу новых фактов.",
     "advanced"),

    ("DREAM_QUIET_CHECK_MINUTES", "Сон: тишина перед тиком, минут", "int",
     "memory_dream",
     "«Не пик»: чат с сообщениями за последние N минут пропускается (10).",
     "advanced"),

    ("DREAM_CLUSTER_OVERLAP_TOKENS", "Сон: общих слов для кластера", "int",
     "memory_dream",
     "Сколько общих значимых слов нужно, чтобы факт попал "
     "в кластер.",
     "advanced"),

    ("DREAM_REPEAT_THRESHOLD", "Сон: повторяемость кластера (членов)", "int",
     "memory_dream",
     "Кластер идёт в дистилляцию при членах не меньше порога (2).",
     "advanced"),

    ("DREAM_IMPORTANCE_SUM_THRESHOLD", "Сон: Σ важности кластера", "int",
     "memory_dream",
     "Кластер идёт в дистилляцию при сумме importance не меньше порога (8).",
     "advanced"),

    ("DREAM_MAX_CLUSTERS_PER_RUN", "Сон: кластеров в дистилляцию за тик",
     "int", "memory_dream",
     "Потолок кластеров на тик (10), топ по сумме важности.",
     "advanced"),

    ("DREAM_DISTILLATIONS_PER_DAY", "Сон: дистилляций в сутки", "int",
     "memory_dream",
     "Суточный лимит (per-chat) успешных синтезов (60; по memory_dream_log).",
     "advanced"),

    ("DREAM_TOKENS_PER_DAY", "Сон: слов в сутки (денежный)", "int",
     "memory_dream",
     "Суточный запас текста на синтез «сна». "
     "Больше — глубже сны, больше расход.",
     "advanced"),
    # ── F3 (cognition-deep-sleep, spec §7): расписание «глубокого сна» ──────
    # dotted-ключи memory.deep_sleep_* (тот же прецедент memory.dream_*).
    ("DEEP_SLEEP_TRIGGER", "Глубокий сон: триггер запуска", "str",
     "memory_dream",
     "Когда запускать глубокий сон: «после сна» (сразу после успешного "
     "обычного сна) или «своё время» (в указанный час local).",
     "basic"),

    ("DEEP_SLEEP_HOUR", "Глубокий сон: час запуска (local)", "int",
     "memory_dream",
     "Час запуска, если выбран триггер «своё время» (7). Часовой пояс — "
     "общий для фоновых воркеров.",
     "advanced"),
    # ── Раунд 9 (T-826/T-827, spec §3.6.4): ностальгия (memory_nostalgia) ──
    # dotted-ключи memory.nostalgia_* (тот же прецедент memory.dream_*);
    # дефолты консервативные (Q12: оба рубильника off).

    ("NOSTALGIA_ENABLED", "Ностальгия: слой B (NostalgiaWorker)", "bool",
     "memory_nostalgia",
     "Рубильник фонового NostalgiaWorker: в группах по старым сообщениям чата "
     "модель шлёт 1-2 фразы «кстати...». Выключено (дефолт) — тик становится "
     "дешёвым no-op; горячее включение работает без рестарта бота.",
     "basic"),

    ("NOSTALGIA_LAYER_A_ENABLED", "Ностальгия: слой A (маркер при ответе)",
     "bool", "memory_nostalgia",
     "Если в памяти нашёлся «золотой» факт, бот получает подсказку "
     "вплести его в ответ. Лишних вызовов нейросети нет.",
     "basic"),

    ("NOSTALGIA_TICK_MINUTES", "Ностальгия: период тика, минут", "int",
     "memory_nostalgia",
     "Устарело: ручка НЕ влияет на частоту смысловых проверок — её задаёт "
     "квантовое расписание (limits.qnd_nostalgia_min/max_seconds), а "
     "технический поллер идёт по limits.qnd_heartbeat_seconds. Значение "
     "остаётся читаемым и не перезаписывается.",
     "advanced"),

    ("NOSTALGIA_MIN_SILENCE_MINUTES", "Ностальгия: тишина, минут", "int",
     "memory_nostalgia",
     "Последнее юзерское сообщение должно быть старше N минут — иначе чат "
     "пропускается (45).",
     "advanced"),

    ("NOSTALGIA_QUIET_START_HOUR", "Ностальгия: тихие часы с (час local)",
     "int", "memory_nostalgia",
     "Ночные тихие часы (пересечение полуночи): чат пропускается, если local-"
     "час ≥ start ИЛИ < end (23).",
     "advanced"),

    ("NOSTALGIA_QUIET_END_HOUR", "Ностальгия: тихие часы до (час local)",
     "int", "memory_nostalgia",
     "Конец ночных тихих часов (8).",
     "advanced"),

    ("NOSTALGIA_COOLDOWN_HOURS", "Ностальгия: пауза между отправками, часов",
     "int", "memory_nostalgia",
     "Между двумя проактивными сообщениями чата — не меньше N часов (12).",
     "advanced"),

    ("NOSTALGIA_PAUSE_HOURS", "Ностальгия: пауза после неотвеченных, часов",
     "int", "memory_nostalgia",
     "После неотвеченных проактивных чат пропускается, пока не пройдёт N "
     "часов с последней отправки (24).",
     "advanced"),

    ("NOSTALGIA_UNANSWERED_MAX", "Ностальгия: стоп неотвеченных подряд", "int",
     "memory_nostalgia",
     "Стоп после N проактивных подряд без ответа юзера (детект по "
     "smart_messages после ts отправки) (2).",
     "advanced"),

    ("NOSTALGIA_MAX_PER_DAY", "Ностальгия: отправок в сутки на чат", "int",
     "memory_nostalgia",
     "Дневной лимит status='sent' по nostalgia_log за local-сутки (3); "
     "skipped/unchanged лимит не тратят.",
     "advanced"),

    ("NOSTALGIA_GOLDEN_MIN_DAYS", "Ностальгия: «золотой» возраст, дней", "int",
     "memory_nostalgia",
     "Факт считается «золотым» при давности ≥ N дней по COALESCE("
     "message_timestamp, created_at) (60).",
     "advanced"),

    ("NOSTALGIA_GOLDEN_MIN_IMPORTANCE", "Ностальгия: «золотая» важность", "int",
     "memory_nostalgia",
     "Порог importance факта для «золотого» (v8-шкала 1..10; дефолт 5).",
     "advanced"),

    ("NOSTALGIA_LAYER_A_MAX_HINTS", "Ностальгия: хинтов на ответ (слой A)",
     "int", "memory_nostalgia",
     "Максимум строк-маркеров «золотых» за один ответ (1).",
     "advanced"),

    ("NOSTALGIA_HINT_MAX_CHARS", "Ностальгия: маркер слоя A, символов", "int",
     "memory_nostalgia",
     "Фикс-кап строки-маркера до инжекта в контекст (300).",
     "advanced"),

    ("NOSTALGIA_YEAR_BACK_DAYS_WINDOW", "Ностальгия: окно «год назад», дней",
     "int", "memory_nostalgia",
     "Ширина сканирования вокруг исторического повода, в днях: симметрично "
     "расширяет календарный уровень исследования (день/неделя/месяц) (10).",
     "advanced"),

    ("NOSTALGIA_HISTORY_DEPTH_YEARS",
     "Ностальгия: глубина поиска, лет", "int", "memory_nostalgia",
     "Необязательное ограничение глубины исторического поиска: 0 — весь "
     "доступный архив чата (по умолчанию), N — только последние N лет "
     "(0).",
     "advanced"),

    ("NOSTALGIA_AGGRESSIVENESS", "Ностальгия: агрессивность (0..1)", "float",
     "memory_nostalgia",
     "Порог предварительного отбора «золотых» фактов = 0.3 + "
     "агрессивность*0.5 (дефолт 0.3 → порог 0.45). Влияет только на допуск "
     "слабых фактов; исторические поводы (эпизоды) оценивает модель — "
     "неинтересное отсеивается вердиктом UNCHANGED.",
     "advanced"),
    # ── Раунд 10.37 (MCA-10a, ADR-1028-14 D8, ТЗ §14.4): «Случайность» ──────
    # dotted-ключи memory.random_* (прецедент memory.dream_*); per-chat
    # (chat_params, категория memory — non-secret). Выбранный источник ≠
    # фактический: фактический виден на «Статусе» честно (fallback).
    ("RANDOM_SOURCE", "Случайность: источник", "str", "memory_random",
     "Откуда бот берёт случайные числа: «квантовый» (ANU) или "
     "«псевдослучайный» (локальный). Выбор сохраняется и применяется сразу.",
     "basic"),

    ("RANDOM_FALLBACK_TO_PSEUDORANDOM", "Случайность: честный откат",
     "bool", "memory_random",
     "Если квантовый провайдер недоступен, разрешено временно использовать "
     "локальный источник (это видно в статусе). Выключено — случайные "
     "инициативы просто откладываются, обычные ответы не затрагиваются.",
     "basic"),

    ("RANDOM_EXPLORATION_PROBABILITY", "Случайность: вероятность исследования",
     "float", "memory_random",
     "Как часто (0..1) бот пробует допустимую альтернативу вместо "
     "основного варианта. 0.05 — стартовая настройка, не «оптимум».",
     "basic"),

    ("RANDOM_SLEEP_EXPLORATION_PROBABILITY",
     "Случайность: вероятность исследования после сна", "float",
     "memory_random",
     "То же для фонового исследования после пакета сна/консолидации (0..1; "
     "стартово 0.05).",
     "advanced"),

    # ── Раунд 10.39 (MCA-16, ADR-1028-15 D8/D9, ТЗ §25.7): «Опыт и уроки» ──
    # dotted-ключи memory.experience_* (прецедент memory.random_*); per-chat
    # (chat_params, категория memory — non-secret). Kill-switches K1–K4 —
    # env-only (в каталоге НЕ дублируются).
    ("EXPERIENCE_LEARNING_ENABLED", "Опыт и уроки: обучение", "bool",
     "memory_experience",
     "Обучение на проверенном опыте: запись эпизодов, уроки и пакетный "
     "разбор. Ранее выученные уроки продолжают действовать и после "
     "отключения обучения. При релизе — активно.",
     "basic"),

    ("EXPERIENCE_REVIEW_CADENCE", "Опыт и уроки: частота разбора", "str",
     "memory_experience",
     "Как часто бот пакетно разбирает опыт и обновляет уроки: раз в час, "
     "раз в сутки или раз в неделю. Изменения применяются сразу, без "
     "перезапуска.",
     "basic"),
]


# ── FCT-303 (S3, 28.11.2026): ресурсный контракт retrieval в существующем
# каталоге фактчека. Ключи `limits.factcheck_*` уже читались планировщиком
# (chat → global → default) и теперь зарегистрированы: они видны в уже
# существующей вкладке «Фактчек: лимиты», допускают чатовый override и
# сидятся из код-канона `services.factcheck_planner.FACTCHECK_*` (заводские
# значения — 120 с / 600 с / 24 уточнения / 64 запроса / …). Новых групп,
# тумблеров, гейтов и DDL нет.
# Формат: (pg_id, title, type, code_source, progressive_level, description).
_FACTCHECK_RETRIEVAL_PG_ONLY: list[tuple[str, str, str, str, str, str]] = [
    ("limits.factcheck_retrieval_seconds",
     "Целевая задержка поиска фактчека, сек", "float",
     "services.factcheck_planner.FACTCHECK_BUDGET_SECONDS", "",
     "Сколько времени отводится на внешний поиск при проверке. Больше — "
     "полнее проверка, но ответ дольше. При выключенных бюджетах не "
     "ограничивает."),
    ("limits.factcheck_retrieval_seconds_max",
     "Предел задержки поиска фактчека, сек", "float",
     "services.factcheck_planner.FACTCHECK_BUDGET_SECONDS_MAX", "",
     "Верхняя граница целевой задержки, когда в проверке несколько "
     "утверждений. Больше — просторнее поиск, но дольше ответ."),
    ("limits.factcheck_refine_calls",
     "Уточняющих запросов за проверку", "int",
     "services.factcheck_planner.FACTCHECK_REFINE_CALLS", "",
     "Сколько дополнительных уточняющих запросов разрешено сверх базовых. "
     "Больше — глубже уточнение, но больше расход источников."),
    ("limits.factcheck_max_queries_total",
     "Максимум поисковых запросов за проверку", "int",
     "services.factcheck_planner.FACTCHECK_QUERIES_TOTAL", "",
     "Потолок расхода поисковых запросов на один прогон проверки."),
    ("limits.factcheck_search_text_chars",
     "Порция текста поиска в анализ, символов", "int",
     "services.factcheck_planner.FACTCHECK_SEARCH_TEXT_CHARS", "advanced",
     "Размер одной порции текстовой выдачи для анализа. Остаток не "
     "уничтожается: он остаётся в следующих порциях и в диагностике."),
    ("limits.factcheck_page_size",
     "Строк выдачи на один запрос", "int",
     "services.factcheck_planner.FACTCHECK_PAGE_SIZE", "advanced",
     "Сколько строк выдачи запрашивается у провайдера за один запрос."),
    ("limits.factcheck_claim_portion",
     "Частей тезиса за порцию", "int",
     "services.factcheck_planner.FACTCHECK_CLAIM_PORTION", "advanced",
     "Размер порции при разборе длинного тезиса на части."),
    ("limits.factcheck_primary_fetches",
     "Открытий первоисточников за проверку", "int",
     "services.factcheck_planner.FACTCHECK_PRIMARY_FETCHES", "advanced",
     "Сколько страниц-первоисточников открывается, чтобы подтвердить "
     "выдержку. Больше — надёжнее, но дороже."),
    ("limits.factcheck_excerpt_chars",
     "Длина выдержки из источника, символов", "int",
     "services.factcheck_planner.FACTCHECK_EXCERPT_CHARS", "advanced",
     "Сколько символов выдержки берётся из открытой страницы для проверки."),
]


# ── MOD-ACL-UX-01 amendment (09.11.2026): настраиваемые пороги/бюджеты
# семантического контракта уроков. PG-only (Settings-поля нет, прецедент
# `memory.random_enabled`): значения читаются hot через chat_params →
# hot_config, рестарт не нужен; заводские дефолты — код-константы
# `mca_experience.LESSON_MIN_*` / `mca_experience_jobs.*`.
_EXPERIENCE_SEMANTIC: list[ParamSpec] = [
    ParamSpec(None, None, CATEGORY_MEMORY,
              "Уроки: мин. подтверждений (локальный)", "int",
              pg_id="memory.experience_lesson_min_local_confirmations",
              group="memory_experience",
              description="Сколько независимых наблюдений нужно для "
                          "повторяющегося локального паттерна. По умолчанию 2.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_MEMORY,
              "Уроки: мин. подтверждений (явный запрос)", "int",
              pg_id="memory.experience_lesson_min_explicit_confirmations",
              group="memory_experience",
              description="Минимум для явной просьбы участника. По умолчанию 1: "
                          "явное указание не требует статистики.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_MEMORY,
              "Уроки: мин. подтверждений (техническая ошибка)", "int",
              pg_id="memory.experience_lesson_min_technical_confirmations",
              group="memory_experience",
              description="Минимум для проверяемой технической ошибки "
                          "(воспроизведение + успешный контрольный пример). "
                          "По умолчанию 1.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_MEMORY,
              "Уроки: мин. подтверждений (глобальный)", "int",
              pg_id="memory.experience_lesson_min_global_confirmations",
              group="memory_experience",
              description="Минимум для статистических уроков с scope=global. "
                          "По умолчанию 3 — глобальное усвоение строже "
                          "локального.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_MEMORY,
              "Опыт и уроки: строк на чат за проход", "int",
              pg_id="memory.experience_semantic_per_chat_max",
              group="memory_experience",
              description="Сколько строк одного чата разбирает семантический "
                          "экстрактор за один проход. По умолчанию 50.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_MEMORY,
              "Опыт и уроки: чатов за проход", "int",
              pg_id="memory.experience_semantic_chats_per_pass",
              group="memory_experience",
              description="Сколько чатов обрабатывается за один проход "
                          "(справедливость между чатами). По умолчанию 6.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_MEMORY,
              "Опыт и уроки: строк архива за прогон", "int",
              pg_id="memory.experience_archive_per_run_max",
              group="memory_experience",
              description="Бюджет архивного прохода: сколько исторических "
                          "строк разбирается за один запуск после свежего "
                          "потока. По умолчанию 200.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_MEMORY,
              "Опыт и уроки: свежий хвост строк", "int",
              pg_id="memory.experience_fresh_tail_rows",
              group="memory_experience",
              description="При первом подключении чата последние N строк "
                          "считаются свежим потоком, более старые — архивом с "
                          "отдельным курсором. По умолчанию 5000.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_MEMORY,
              "Опыт и уроки: порог предупреждения о лаге", "int",
              pg_id="memory.experience_fresh_stream_lag_warn_threshold",
              group="memory_experience",
              description="Необработанных строк, после которого пишется "
                          "событие о лаге свежего потока. По умолчанию 500.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_MEMORY,
              "Опыт и уроки: давность архивной области, дней", "int",
              pg_id="memory.experience_archive_staleness_days",
              group="memory_experience",
              description="Базовая давность для веса направления архивного "
                          "исследования, если область ещё не сканировалась. "
                          "По умолчанию 365.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_MEMORY,
              "Опыт и уроки: окно повторного визита, дней", "int",
              pg_id="memory.experience_archive_revisit_window_days",
              group="memory_experience",
              description="Через сколько дней счётчик недавних обращений к "
                          "архивной области сбрасывается (анти-повтор). "
                          "По умолчанию 30.",
              progressive_level="advanced"),
]


# ── Раунд 10.44 (MCA-20, ADR-1028-20 D13/§7.2): категория temporal —
# ровно 4 ParamSpec группы temporal_factcheck (вкладка mod_factcheck).
# select-опции режима — канон enum D7; knowable_at_time доступен в списке,
# но никогда не выбирается автоматически (resolver mca-20).
_TEMPORAL: list[ParamSpec] = [
    ParamSpec("TEMPORAL_DEFAULT_MODE", "TEMPORAL_DEFAULT_MODE",
              CATEGORY_TEMPORAL, "Режим проверки по умолчанию", "str",
              pg_id="temporal.default_mode",
              group="temporal_factcheck",
              description="Как проверять утверждения во времени, если "
                          "пользователь не попросил конкретный режим: "
                          "«контекстный» — в исходный период с пометкой об "
                          "актуальности, «сейчас» — только текущая правда, "
                          "«тогда» — как было в тот период, «знание на "
                          "момент» — только то, что было известно автору.",
              widget="select",
              select_options=("contextual", "current", "historical_truth",
                              "knowable_at_time"),
              select_labels=("Контекстный (по умолчанию)",
                             "Актуальность сейчас", "Как было тогда",
                             "Знание на момент")),
    # FC-06C (P0-FACTCHECK §6.3, 28.10.2026): ParamSpec'и мёртвых TTL-настроек
    # кеша готовых вердиктов TEMPORAL_FRESHNESS_{CURRENT,HISTORICAL}_TTL_HOURS
    # (pg_id temporal.freshness_*) удалены вместе с кешем (W1). Сохранённые
    # PG-значения игнорируются безопасно (config_cache._REMOVED_SETTING_KEYS).
    ParamSpec("TEMPORAL_TOOL_ENABLED", "TEMPORAL_TOOL_ENABLED",
              CATEGORY_TEMPORAL, "Инструмент fact_check включён", "bool",
              pg_id="temporal.tool_enabled",
              group="temporal_factcheck",
              description="Нейросеть может сама запускать проверку фактов "
                          "инструментом fact_check в диалоге. Аварийный "
                          "env-рубильник MCA_TEMPORAL_FACTCHECK_TOOL_ENABLED "
                          "действует независимо."),
]


# ── EVOL §5 (W5, 31.10.2026, review-fix B1): подача ответа фактчека.
# Ключ `flags.factcheck_critique_section_enabled` (per-chat, PG-only bool:
# Settings-поля нет — заводской дефолт ON живёт в резолвере
# `factcheck_service.critique_section_default` и в зеркале
# `config_cache._PG_ONLY_BOOL_DEFAULTS`). Это НЕ мастер модуля: раздел
# «Критический разнос» живёт только внутри уже включённого фактчека
# (`flags.factcheck_enabled` не дублируется).
_FACTCHECK_DELIVERY: list[ParamSpec] = [
    ParamSpec(None, None, CATEGORY_FLAGS,
              "Раздел «Критический разнос» включён", "bool",
              secret=False, pg_id="flags.factcheck_critique_section_enabled",
              group="flags_factcheck_delivery",
              description="Отдельный раздел «Критический разнос» в публичном "
                          "ответе фактчека: жёсткая критика уже доказанной "
                          "ошибки тезиса. Выключено — факты, источники и "
                          "оговорки остаются, раздела нет. Мастер-тумблер "
                          "модуля «Фактчек» эта настройка не заменяет."),
]


# ── ASAP-VISION-SYNC-01 (§5, §watchdog; 31.10.2026): выходной контракт
# Vision и жизненный цикл медиа-задач — 12 PG-only ключей на уже
# существующих вкладках: `models_vision` (Модули → Распознавание изображений)
# и `limits_vision` (там же, «лимиты»). Settings-поля НЕ добавляются
# (прецедент `_DIRECT_L1_PG_ONLY`): заводские значения — env ClassVar
# (`VISION_MAX_OUTPUT_TOKENS`, `MCA_VISION_*`), рантайм читает hot-ключ с
# фолбэком на них. (pg_id, category, title, type, secret, group, description)
_VISION_SYNC_PG_ONLY: list[tuple] = [
    # models (3): предел вывода и режимы запроса к модели распознавания.
    ("models.vision_max_output_tokens", CATEGORY_MODELS,
     "Распознавание: предел ответа модели", "int", False, "models_vision",
     "Сколько токенов модель распознавания может потратить на ответ по "
     "картинке. Это защита от бесконечной генерации, а не «бюджет "
     "результата»: длинный скриншот/таблица должен помещаться целиком. 0 — "
     "по классу маршрута (4096 для обычной модели, 16384 для "
     "«размышляющей»). Допустимый диапазон 512–32768."),
    ("models.vision_reasoning", CATEGORY_MODELS,
     "Распознавание: режим размышления", "str", False, "models_vision",
     "«auto» — не отправлять модели параметр размышления вслепую (только "
     "если маршрут его поддерживает); «off» — прямо просить отключить "
     "размышление для технического OCR/описания. Неподдерживаемый "
     "провайдером параметр запоминается и больше не отправляется."),
    ("models.vision_structured_output", CATEGORY_MODELS,
     "Распознавание: структурированный ответ", "str", False, "models_vision",
     "«auto» — просить строгий машиночитаемый ответ (фиксированный набор "
     "полей) только у маршрута, который уже принимал такой режим, иначе "
     "проверять обычный ответ; «on» — принудительно; «off» — никогда. "
     "Успешный сетевой ответ сам по себе не считается удачным "
     "распознаванием."),
    # limits (9): ожидание готовности и жизненный цикл медиа-задачи.
    ("limits.vision_readiness_wait_seconds", CATEGORY_LIMITS,
     "Распознавание: ожидание готовности (секунды)", "int", False,
     "limits_vision",
     "Сколько потребитель (ответ, фактчек) ждёт готовый анализ картинки, "
     "прежде чем честно сказать «ещё разбираю». Ожидание НЕ отменяет "
     "распознавание и не блокирует остальные сообщения чата. 0 — брать "
     "заводское значение."),
    ("limits.vision_association_window_seconds", CATEGORY_LIMITS,
     "Распознавание: окно связанного фото (секунды)", "int", False,
     "limits_vision",
     "Насколько далеко по времени искать связанное изображение рядом с "
     "запросом («разбери скрин» отдельным сообщением). Слишком широкое окно "
     "повышает шанс взять чужое фото — тогда включается честная "
     "неоднозначность."),
    ("limits.vision_pending_intent_ttl_seconds", CATEGORY_LIMITS,
     "Распознавание: срок ожидающего запроса (секунды)", "int", False,
     "limits_vision",
     "Сколько живёт запрос «сейчас скину скрин» в ожидании вложения. По "
     "истечении — понятный терминальный исход, подвисших операций не "
     "остаётся."),
    ("limits.vision_job_lease_seconds", CATEGORY_LIMITS,
     "Распознавание: срок аренды задачи (секунды)", "int", False,
     "limits_vision",
     "Сколько задача распознавания считается «живой» без признаков "
     "прогресса. По истечении watchdog проверяет фактическое состояние и "
     "безопасно возвращает работу в очередь."),
    ("limits.vision_queue_wait_seconds", CATEGORY_LIMITS,
     "Распознавание: предел ожидания в очереди (секунды)", "int", False,
     "limits_vision",
     "Сколько задача может простоять в очереди, прежде чем watchdog "
     "посчитает её зависшей (воркер не поднялся/рестарт)."),
    ("limits.vision_job_lifetime_seconds", CATEGORY_LIMITS,
     "Распознавание: общий срок операции (секунды)", "int", False,
     "limits_vision",
     "Общий срок жизни операции распознавания: гарантирует терминальный "
     "исход (готово или честный отказ с причиной), а не вечное «ещё "
     "разбираю». Не отменяет интерактивное ожидание пользователя."),
    ("limits.vision_job_max_recoveries", CATEGORY_LIMITS,
     "Распознавание: попыток восстановления", "int", False, "limits_vision",
     "Сколько раз можно повторить действительно восстановимую задачу "
     "(потеря воркера, таймаут, сбой провайдера). Невалидный ответ модели "
     "повторно не отправляется — сразу терминальный отказ с причиной."),
    ("limits.vision_job_backoff_base_seconds", CATEGORY_LIMITS,
     "Распознавание: пауза перед повтором (секунды)", "int", False,
     "limits_vision",
     "Базовая пауза перед повтором восстановимой задачи; растёт от попытки "
     "к попытке до верхнего предела."),
    ("limits.vision_job_backoff_max_seconds", CATEGORY_LIMITS,
     "Распознавание: максимальная пауза повтора (секунды)", "int", False,
     "limits_vision",
     "Верхний предел паузы между повторами восстановимой задачи."),
]


# ── CFG-06 v2 (кандидат 5af56d8b, каталогизация 20.10.2026): 3 тумблера
# фактчек-конвейера v2 (вкладка mod_factcheck, группа flags_module_factcheck
# in-place). Рантайм читает hot-ключи БЕЗ суффикса _enabled
# (services/factcheck_context.py / factcheck_suitability.py /
# factcheck_orchestrator.py / factcheck_planner.py) → pg_id-ренейм,
# прецедент product-осей §3.3 (flags.initiative_enabled…).
# Широкий контекст — default True (решение владельца 25.10.2026: пустая цель
# обязана смотреть окружение), выключение — откат без рестарта. Suitability
# gate и конвейер v2 остаются default False (миграционные рубильники).
_FACTCHECK_V2: list[ParamSpec] = [
    ParamSpec("FACTCHECK_WIDE_CONTEXT_ENABLED", "FACTCHECK_WIDE_CONTEXT_ENABLED",
              CATEGORY_FLAGS, "Фактчек: широкий контекст", "bool",
              pg_id="flags.factcheck_wide_context",
              group="flags_module_factcheck",
              description="Широкое окно контекста фактчека 200–500 сообщений "
                          "(дефолт 300) с якорями тейков и reply-цепочкой. "
                          "Активен по умолчанию: ответ «фактчек» на пустое "
                          "сообщение сначала проверяет окружение. Ручной "
                          "откат — прежнее узкое окно, без рестарта."),
    ParamSpec("FACTCHECK_SUITABILITY_GATE_ENABLED",
              "FACTCHECK_SUITABILITY_GATE_ENABLED",
              CATEGORY_FLAGS, "Фактчек: гейт осмысленности", "bool",
              pg_id="flags.factcheck_suitability_gate",
              group="flags_module_factcheck",
              description="Проверка осмысленности запроса до платного "
                          "поиска: бессмысленные тейки отклоняются без "
                          "расходов. Гейт отката; активен только вместе с "
                          "широким контекстом."),
    ParamSpec("FACTCHECK_PIPELINE_V2_ENABLED", "FACTCHECK_PIPELINE_V2_ENABLED",
              CATEGORY_FLAGS, "Фактчек: конвейер v2", "bool",
              pg_id="flags.factcheck_pipeline_v2",
              group="flags_module_factcheck",
              description="Единый конвейер проверки фактов: оценка "
                          "осмысленности запроса, разбор упоминаний, план, "
                          "поиск источников, вердикт и оформление — одним "
                          "оркестратором вместо прежнего маршрута. "
                          "Миграционный рубильник отката: пока он опущен, "
                          "работает прежний порядок проверки; при новом "
                          "конвейере широкое окно контекста и гейт "
                          "осмысленности подразумеваются. По умолчанию "
                          "опущен; владелец поднимает его после "
                          "проверочного выката."),
]


# ── ASAP 7 (F3, §3.2): модуль «Инициатива» — ровно 9 ParamSpec на вкладке
# mod_initiative (группы flags_intent ×4 + limits_intent ×5). Product-оси
# §3.3: ключ каталога (default из СУЩЕСТВУЮЩЕГО settings-атрибута, новые
# записи Settings НЕ вводятся) + аварийный env-kill-switch как отдельная ось
# (AND-гейт в services/mca_gates.py; pg_id — человекочитаемый ключ).
_INTENT: list[ParamSpec] = [
    ParamSpec("MCA_INTENTS_ENABLED", "MCA_INTENTS_ENABLED",
              CATEGORY_FLAGS, "Модуль «Инициатива» включён (мастер)", "bool",
              pg_id="flags.initiative_enabled",
              group="flags_intent",
              description="Мастер-тумблер инициативы: выключено — бот не "
                          "создает и не исполняет намерения, ностальгия "
                          "работает по legacy-пути. Аварийный env-рубильник "
                          "MCA_INTENTS_ENABLED важнее UI (эффективно = env "
                          "И тумблер)."),
    ParamSpec("MCA_INTENT_HEARTBEAT_ENABLED", "MCA_INTENT_HEARTBEAT_ENABLED",
              CATEGORY_FLAGS, "Heartbeat: due-скан", "bool",
              pg_id="flags.intent_heartbeat_enabled",
              group="flags_intent",
              description="Фоновый тик (раз в 5 минут) находит намерения, "
                          "которым пора работать. Выключено — тик не "
                          "запускается (создание/закрытие намерений "
                          "сохраняется). Аварийный env: "
                          "MCA_INTENT_HEARTBEAT_ENABLED."),
    ParamSpec("MCA_INTENT_DECISION_ENABLED", "MCA_INTENT_DECISION_ENABLED",
              CATEGORY_FLAGS, "Инициативные решения", "bool",
              pg_id="flags.intent_decision_enabled",
              group="flags_intent",
              description="Разрешает ботам принимать инициативные решения "
                          "(напомнить/спросить) и делегировать ностальгию. "
                          "Выключено — инициативных действий нет. Аварийный "
                          "env: MCA_INTENT_DECISION_ENABLED."),
    ParamSpec("MCA_SEND_RECHECK_ENABLED", "MCA_SEND_RECHECK_ENABLED",
              CATEGORY_FLAGS, "Проверка перед отправкой (recheck)", "bool",
              pg_id="flags.send_recheck_enabled",
              group="flags_intent",
              description="Единая проверка актуальности на границе отправки "
                          "инициативных/отложенных решений. Выключено — "
                          "recheck-слой не выполняется (действуют обычные "
                          "гейты). Аварийный env: MCA_SEND_RECHECK_ENABLED."),
    ParamSpec("MCA_INTENT_HEARTBEAT_BATCH_MAX",
              "MCA_INTENT_HEARTBEAT_BATCH_MAX",
              CATEGORY_LIMITS, "Heartbeat: батч due-скана", "int",
              pg_id="limits.intent_heartbeat_batch_max",
              group="limits_intent",
              description="Сколько намерений за один тик heartbeat может "
                          "взять в работу (минимум 1)."),
    ParamSpec("MCA_INTENT_MAX_ATTEMPTS", "MCA_INTENT_MAX_ATTEMPTS",
              CATEGORY_LIMITS, "Попыток на намерение", "int",
              pg_id="limits.intent_max_attempts",
              group="limits_intent",
              description="Сколько раз намерение может пойти в работу, прежде "
                          "чем попадёт в «исчерпано» (минимум 1)."),
    ParamSpec("MCA_INTENT_CANDIDATES_MAX", "MCA_INTENT_CANDIDATES_MAX",
              CATEGORY_LIMITS, "Кандидатов на решение", "int",
              pg_id="limits.intent_candidates_max",
              group="limits_intent",
              description="Максимум кандидатов на одно решение "
                          "(минимум 1)."),
    ParamSpec("MCA_INTENT_RETENTION_DAYS", "MCA_INTENT_RETENTION_DAYS",
              CATEGORY_LIMITS, "Хранение архива, дней", "int",
              pg_id="limits.intent_retention_days",
              group="limits_intent",
              description="Сколько дней хранить завершённые намерения, прежде "
                          "чем архив чистится (минимум 1)."),
    ParamSpec("MCA_INTENT_DEFER_BACKOFF_SECONDS",
              "MCA_INTENT_DEFER_BACKOFF_SECONDS",
              CATEGORY_LIMITS, "Пауза после «не тот момент», секунд", "int",
              pg_id="limits.intent_defer_backoff_seconds",
              group="limits_intent",
              description="Отложенная («не сейчас») необязательная "
                          "инициатива вернётся не раньше, чем через этот "
                          "интервал (минимум 60; ограниченная пауза, "
                          "а не назойливый таймер)."),
    # ── ASAP 8 v6.3 B01 (W1-CHAT-INTEL): наблюдатель инициативы в обычных
    # групповых чатах. Ключи уже читаются generic-резолвом
    # (chat_params.overrides → hot → дефолт); записи — для UI-редактирования.
    ParamSpec("INITIATIVE_OBSERVER_ENABLED", "INITIATIVE_OBSERVER_ENABLED",
              CATEGORY_FLAGS, "Наблюдатель инициативы (обычный чат)", "bool",
              pg_id="flags.initiative_observer_enabled", group="flags_intent",
              description="ASAP8 v6.3 B01: observer opportunities в обычных "
                          "групповых чатах. Аварийный env: "
                          "INITIATIVE_OBSERVER_ENABLED."),
    ParamSpec("INITIATIVE_ENABLED", "INITIATIVE_ENABLED",
              CATEGORY_FLAGS, "Инициатива в этом чате", "bool",
              pg_id="initiative.enabled", group="flags_intent",
              description="Per-chat гейт автономной инициативы (B01)."),
    ParamSpec("INITIATIVE_FREQUENCY_PROFILE", "INITIATIVE_FREQUENCY_PROFILE",
              CATEGORY_LIMITS, "Профиль частоты инициативы", "str",
              pg_id="initiative.frequency_profile", group="limits_intent",
              description="rare | normal | active — базовые лимиты частоты "
                          "(B01.4); тонкие override'ы сильнее профиля."),
    ParamSpec("INITIATIVE_MIN_GAP_SECONDS", "INITIATIVE_MIN_GAP_SECONDS",
              CATEGORY_LIMITS, "Мин. пауза между инициативами, с", "int",
              pg_id="initiative.min_gap_seconds", group="limits_intent",
              description="0 = без ограничения (бюджет остаётся)."),
    ParamSpec("INITIATIVE_MAX_REPLIES_PER_DAY", "INITIATIVE_MAX_REPLIES_PER_DAY",
              CATEGORY_LIMITS, "Макс. инициатив в сутки", "int",
              pg_id="initiative.max_replies_per_day", group="limits_intent",
              description="Сколько инициативных реплик допустимо в этом чате "
                          "за сутки (точечный override профиля частоты)."),
    ParamSpec("INITIATIVE_DAY_WINDOW_SECONDS", "INITIATIVE_DAY_WINDOW_SECONDS",
              CATEGORY_LIMITS, "Окно дневного лимита, с", "int",
              pg_id="initiative.day_window_seconds", group="limits_intent",
              description="Ширина скользящего окна (не меньше 600 секунд), в "
                          "котором считается суточный лимит инициатив."),
    ParamSpec("INITIATIVE_MAX_REPLIES_PER_TOPIC", "INITIATIVE_MAX_REPLIES_PER_TOPIC",
              CATEGORY_LIMITS, "Реплик на одну тему", "int",
              pg_id="initiative.max_replies_per_topic", group="limits_intent",
              description="Сколько инициативных реплик допустимо по одной "
                          "теме, чтобы не зациклиться (минимум 1)."),
    ParamSpec("INITIATIVE_EVAL_MIN_MESSAGES", "INITIATIVE_EVAL_MIN_MESSAGES",
              CATEGORY_LIMITS, "Мин. сообщений для оценки", "int",
              pg_id="initiative.eval_min_messages", group="limits_intent",
              description="Минимум новых сообщений в чате, прежде чем "
                          "наблюдатель запустит семантическую оценку."),
    ParamSpec("INITIATIVE_EVAL_MIN_INTERVAL_SECONDS",
              "INITIATIVE_EVAL_MIN_INTERVAL_SECONDS",
              CATEGORY_LIMITS, "Мин. интервал оценок, с", "int",
              pg_id="initiative.eval_min_interval_seconds", group="limits_intent",
              description="0 = без ограничения (бюджет оценок остаётся)."),
    ParamSpec("INITIATIVE_EVAL_LLM_BUDGET_PER_DAY",
              "INITIATIVE_EVAL_LLM_BUDGET_PER_DAY",
              CATEGORY_LIMITS, "Семантических оценок в сутки на чат", "int",
              pg_id="initiative.eval_llm_budget_per_day", group="limits_intent",
              description="Дневной бюджет семантических оценок чата; "
                          "0 = без ограничения (расход всё равно ограничен "
                          "общим бюджетом фона)."),
    # ── SOUL-1 (W5, SOUL-18.4): МЯГКИЕ целевые предпочтения владельца +
    # ось безопасной проверки. PG-only (новых Settings-полей нет; резолв —
    # overrides чата → hot → код-дефолт). Цель ≠ гарантия: «через N минут
    # бот напишет» не обещается. 0/выкл = поведение ровно как у жёстких
    # лимитов профиля (паритет). Границы эффекта — код-константы
    # services/initiative_observer.py (SOFT_TARGET_BOUNDS).
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Мягкая цель: инициатив в сутки", "int",
              pg_id="initiative.soft_target_replies_per_day",
              group="limits_intent",
              description="Сколько инициативных реплик в сутки владелец "
                          "СЧИТАЕТ желательным (мягкая цель, не обещание). "
                          "Влияет только на паузу между репликами и не ниже "
                          "30 минут; дневной лимит, дедуп по контексту и "
                          "темам, бюджет оценок и recheck не отключаются. "
                          "0 = цель не задана."),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Мягкая цель: проверять чат каждые, с", "int",
              pg_id="initiative.observation_target_interval_seconds",
              group="limits_intent",
              description="Желаемая частота проверки окна чата (мягкая цель). "
                          "Может только УЧАСТИТЬ проверки: интервал не короче "
                          "10 минут, порог сообщений не ниже 4, выше лимитов "
                          "профиля частоты не поднимается. Молчание остаётся "
                          "легальным исходом. 0 = цель не задана."),
    # ── QND-NONDET (owner corrective 2026-11-10; contract
    # `smart-module-semantic-routing/quantum-nondeterminism-contract.md` §1/§3):
    # пер-чатовое квантовое расписание смысловой проверки и вероятность
    # публикации. ВСЕ границы/коэффициенты/веса — здесь, в существующей
    # вкладке «Инициатива»/«Ностальгия» (новой страницы нет); код-дефолты —
    # `services.semantic_schedule.PARAM_DEFAULTS` и
    # `services.quantum_publication`. Ни одного «зашитого» интервала в
    # потребителях.
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Квантовое расписание ностальгии: минимум, с", "int",
              pg_id="limits.qnd_nostalgia_min_seconds",
              group="limits_qnd_nostalgia",
              description="Нижняя граница интервала до следующей смысловой "
                          "проверки ностальгии, секунд (1800). Фактический "
                          "интервал — одно квантовое значение в этих "
                          "границах с поправками на активность/тишину/бюджет.",
              progressive_level="basic"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Квантовое расписание ностальгии: максимум, с", "int",
              pg_id="limits.qnd_nostalgia_max_seconds",
              group="limits_qnd_nostalgia",
              description="Верхняя граница интервала проверки ностальгии, "
                          "секунд (21600). Антифлуд может поднять нижнюю "
                          "границу, но верхнюю не уменьшает.",
              progressive_level="basic"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Квантовое расписание инициативы: минимум, с", "int",
              pg_id="limits.qnd_initiative_min_seconds", group="limits_qnd",
              description="Нижняя граница интервала проверки обычной "
                          "инициативы, секунд (600).",
              progressive_level="basic"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Квантовое расписание инициативы: максимум, с", "int",
              pg_id="limits.qnd_initiative_max_seconds", group="limits_qnd",
              description="Верхняя граница интервала проверки инициативы, "
                          "секунд (7200).",
              progressive_level="basic"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Квантовое расписание: нижний пол, с", "int",
              pg_id="limits.qnd_cadence_floor_seconds", group="limits_qnd",
              description="Абсолютный минимум интервала проверки, секунд "
                          "(300): никакая поправка не делает проверку чаще.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Квантовое расписание: форма распределения", "float",
              pg_id="limits.qnd_cadence_shape", group="limits_qnd",
              description="1.0 — равномерно; >1 — чаще короткие интервалы, "
                          "редко длинные (детерминированное преобразование "
                          "того же значения, без второго draw).",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Квантовое расписание: активность — минимум", "float",
              pg_id="limits.qnd_activity_min_factor", group="limits_qnd",
              description="Во сколько раз проверки могут участиться в живом "
                          "чате (0.35 = не чаще чем в 3 раза).",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Квантовое расписание: активность — максимум", "float",
              pg_id="limits.qnd_activity_max_factor", group="limits_qnd",
              description="Во сколько раз проверки могут замедлиться в тихом "
                          "чате по фактору активности (3.0).",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Квантовое расписание: целевой темп, сообщений/с", "float",
              pg_id="limits.qnd_activity_target_mps", group="limits_qnd",
              description="Темп чата, который считается «активным» "
                          "(0.02 ≈ 72 сообщения в час). Отношение "
                          "фактического темпа к целевому — поправка "
                          "интервала.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Квантовое расписание: тишина, часов", "int",
              pg_id="limits.qnd_silence_hours", group="limits_qnd",
              description="После стольких часов без сообщений участников "
                          "интервал умножается на коэффициент тишины (24).",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Квантовое расписание: коэффициент тишины", "float",
              pg_id="limits.qnd_silence_factor", group="limits_qnd",
              description="Множитель интервала в затихшем чате (1.5) — "
                          "«иногда вспомнить» вместо навязчивости.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Квантовое расписание: коэффициент тесного бюджета", "float",
              pg_id="limits.qnd_budget_factor", group="limits_qnd",
              description="Множитель интервала, когда осталось меньше 20% "
                          "дневного бюджета фона (2.0).",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Квантовое расписание: устаревший срок, с", "int",
              pg_id="limits.qnd_stale_seconds", group="limits_qnd",
              description="Если срок просрочен сильнее — проверка НЕ "
                          "исполняется: только новый розыгрыш (21600). "
                          "Задолженности не накапливаются, массовой отправки "
                          "нет.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Квантовое расписание: аренда строки, с", "int",
              pg_id="limits.qnd_lease_seconds", group="limits_qnd",
              description="Срок аренды расписания чата: второй прогон не "
                          "исполняет то же событие (300).",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Квантовый heartbeat, с", "int",
              pg_id="limits.qnd_heartbeat_seconds", group="limits_qnd",
              description="Технический поллер: как часто проверяется, не "
                          "наступило ли событие расписания (60). Это НЕ "
                          "частота смысловых решений — её задаёт розыгрыш.",
              progressive_level="basic"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Событийный путь: дебаунс, с", "int",
              pg_id="limits.qnd_event_debounce_seconds", group="limits_qnd",
              description="Минимальный зазор между событийными проверками "
                          "чата (90): сигналы не превращаются в шторм "
                          "оценок.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Событийный путь: минимум между оценками, с", "int",
              pg_id="limits.qnd_event_min_interval_seconds",
              group="limits_qnd",
              description="Минимум между платными смысловыми оценками по "
                          "событию (1800). Плановый путь сохраняет свой "
                          "профильный интервал.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Свежесть для решения о публикации, с", "int",
              pg_id="limits.qnd_freshness_horizon_seconds", group="limits_qnd",
              description="Горизонт, за которым тема считается несвежей "
                          "(86400). Используется как фактор вероятности.",
              progressive_level="advanced"),
    # ── веса факторов вероятности публикации (§3) ─────────────────────────
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Публикация: вес релевантности", "float",
              pg_id="limits.qnd_w_relevance", group="limits_qnd",
              description="Вес смысловой релевантности кандидата (1.0).",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Публикация: вес значимости", "float",
              pg_id="limits.qnd_w_significance", group="limits_qnd",
              description="Вес значимости кандидата (0.8).",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Публикация: вес активности беседы", "float",
              pg_id="limits.qnd_w_activity", group="limits_qnd",
              description="Вес соответствия активности чата (0.6).",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Публикация: вес свежести", "float",
              pg_id="limits.qnd_w_freshness", group="limits_qnd",
              description="Вес свежести темы (0.5).",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Публикация: вес качества памяти", "float",
              pg_id="limits.qnd_w_memory", group="limits_qnd",
              description="Вес качества памяти (0.7). У кандидатов без "
                          "памяти фактор выпадает, веса перенормируются.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Публикация: вес недавних инициатив", "float",
              pg_id="limits.qnd_w_recent", group="limits_qnd",
              description="Вес недавней активности бота (0.4): чем ближе к "
                          "дневному лимиту, тем меньше шанс новой реплики.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Публикация: порог логистики (θ)", "float",
              pg_id="limits.qnd_publication_theta", group="limits_qnd",
              description="Точка, где вероятность равна середине диапазона "
                          "(0.5). Сдвиг вверх — реже, вниз — чаще.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Публикация: крутизна логистики (τ)", "float",
              pg_id="limits.qnd_publication_tau", group="limits_qnd",
              description="Насколько резко вероятность растёт у порога "
                          "(0.18). Меньше — резче, больше — плавнее.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Публикация: опорное качество памяти", "float",
              pg_id="limits.qnd_memory_quality_reference", group="limits_qnd",
              description="Ретрив-оценка, считающаяся «полным качеством» "
                          "(0.6): нормирует фактор памяти.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Ностальгия: вероятность публикации — минимум", "float",
              pg_id="limits.qnd_nostalgia_publication_min",
              group="limits_qnd_nostalgia",
              description="Минимальная вероятность публикации (0.05): даже "
                          "слабый, но допустимый кандидат иногда проходит.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Ностальгия: вероятность публикации — максимум", "float",
              pg_id="limits.qnd_nostalgia_publication_max",
              group="limits_qnd_nostalgia",
              description="Максимум вероятности (0.85): даже сильный кандидат "
                          "не публикуется всегда — спонтанность сохраняется.",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Инициатива: вероятность публикации — минимум", "float",
              pg_id="limits.qnd_initiative_publication_min", group="limits_qnd",
              description="Минимальная вероятность публикации инициативы "
                          "(0.05).",
              progressive_level="advanced"),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Инициатива: вероятность публикации — максимум", "float",
              pg_id="limits.qnd_initiative_publication_max", group="limits_qnd",
              description="Максимум вероятности публикации инициативы (0.75).",
              progressive_level="advanced"),
    # §3: прежний бинарный гейт стал ВЕРХНЕЙ границей вероятности (compat).
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Инициатива: прежняя вероятность попытки", "float",
              pg_id="initiative.trigger_probability", group="limits_qnd",
              description="Совместимость: явно заданное значение теперь "
                          "ограничивает СВЕРХУ вероятность публикации (p_max), "
                          "а не решает «пробовать ли». Дефолт 1.0 больше не "
                          "гейт и не показывается.",
              progressive_level="advanced", hidden=True,
              migration_class="deprecated_compat",
              migration_consumer="services.quantum_publication",
              migration_ui="скрыт: заменён limits.qnd_*_publication_max"),
    ParamSpec(None, "INITIATIVE_DIAGNOSTICS_PUBLISH_ENABLED", CATEGORY_FLAGS,
              "Разрешить реальную отправку из проверки", "bool",
              pg_id="flags.initiative_diagnostics_publish_enabled",
              group="flags_intent",
              description="По умолчанию ВЫКЛ: кнопка «Проверить инициативу» "
                          "работает до mock send и ничего не публикует в "
                          "рабочую группу. ON — владелец дополнительно "
                          "подтверждает реальную отправку в самом запросе; "
                          "аварийный env: "
                          "INITIATIVE_DIAGNOSTICS_PUBLISH_ENABLED."),
]


# ── ASAP 7 (F4, §3.2): подмодуль «Истории и эпизоды» — 6 ParamSpec
# (группа flags_stories, вкладка memory_rag «Память»); подмодуль
# «Характер» — 7 ParamSpec (группа flags_character, вкладка permsoc,
# Advanced). Product-оси §3.3: ключ каталога (default из СУЩЕСТВУЮЩЕГО
# settings-атрибута, новые записи Settings НЕ вводятся) + аварийный
# env-kill-switch как отдельная ось (AND-гейт в services/mca_gates.py;
# pg_id — человекочитаемый ключ). Storage НЕ дублируется: одна семантика —
# один PG-ключ, settings-атрибут остаётся env-осью/дефолтом.
_STORIES: list[ParamSpec] = [
    ParamSpec("MCA_STORIES_VITRINA_ENABLED", "MCA_STORIES_VITRINA_ENABLED",
              CATEGORY_FLAGS, "Витрина историй (мастер read-контура)", "bool",
              pg_id="flags.stories_vitrina_enabled",
              group="flags_stories",
              description="Блок «Истории чата» и витрины смежных контуров "
                          "(чтение историй). Выключено — блок скрыт, чтение "
                          "историй честно отключено (не 404-заглушка). "
                          "Аварийный env: MCA_STORIES_VITRINA_ENABLED важнее "
                          "UI (эффективно = env И тумблер)."),
    ParamSpec("MCA_STORIES_MANAGE_ENABLED", "MCA_STORIES_MANAGE_ENABLED",
              CATEGORY_FLAGS, "Действия с историями (мутации)", "bool",
              pg_id="flags.stories_manage_enabled",
              group="flags_stories",
              description="Управляющие действия с историей (под правами "
                          "и защитой от конфликтующих правок). Выключено — "
                          "только просмотр, действия отклоняются честным "
                          "disabled. Аварийный env: "
                          "MCA_STORIES_MANAGE_ENABLED."),
    ParamSpec("MCA_EPISODES_ENABLED", "MCA_EPISODES_ENABLED",
              CATEGORY_FLAGS, "Эпизоды: мастер", "bool",
              pg_id="flags.episodes_enabled",
              group="flags_stories",
              description="Модель/пайплайн эпизодов и историй активны. "
                          "Выключено — точный паритет baseline (подгейты "
                          "эпизодов инертны). Аварийный env: "
                          "MCA_EPISODES_ENABLED важнее UI."),
    ParamSpec("MCA_EPISODES_COMPILER_FACADE_ENABLED",
              "MCA_EPISODES_COMPILER_FACADE_ENABLED",
              CATEGORY_FLAGS, "Эпизоды: фасад компилятора", "bool",
              pg_id="flags.episodes_compiler_facade_enabled",
              group="flags_stories",
              description="Компилятор и episode-канал читают новый store "
                          "через фасад (legacy lore_stories сохраняются). "
                          "Инертен при выключенном мастере эпизодов. "
                          "Аварийный env: "
                          "MCA_EPISODES_COMPILER_FACADE_ENABLED."),
    ParamSpec("MCA_EPISODES_CONTINUATION_ENABLED",
              "MCA_EPISODES_CONTINUATION_ENABLED",
              CATEGORY_FLAGS, "Эпизоды: продолжение", "bool",
              pg_id="flags.episodes_continuation_enabled",
              group="flags_stories",
              description="Продолжение эпизодов. Инертен при выключенном "
                          "мастере эпизодов. Аварийный env: "
                          "MCA_EPISODES_CONTINUATION_ENABLED."),
    ParamSpec("MCA_EPISODES_BACKFILL_ENABLED", "MCA_EPISODES_BACKFILL_ENABLED",
              CATEGORY_FLAGS, "Эпизоды: backfill", "bool",
              pg_id="flags.episodes_backfill_enabled",
              group="flags_stories",
              description="Задняя сборка эпизодов по истории. Инертен при "
                          "выключенном мастере эпизодов. Аварийный env: "
                          "MCA_EPISODES_BACKFILL_ENABLED."),
]

_CHARACTER: list[ParamSpec] = [
    ParamSpec("MCA_SELF_MODEL_ENABLED", "MCA_SELF_MODEL_ENABLED",
              CATEGORY_FLAGS, "Модель себя (мастер)", "bool",
              pg_id="flags.self_model_enabled",
              group="flags_character",
              progressive_level="advanced",
              description="SelfModelSnapshot/resolve/frame и сборка характера "
                          "активны. Выключено — промпт собирает legacy-блок "
                          "личности, v31 SelfModel-контур не читается и не "
                          "пишется. Аварийный env: MCA_SELF_MODEL_ENABLED "
                          "важнее UI (эффективно = env И тумблер)."),
    ParamSpec("MCA_TRAIT_RULES_ENABLED", "MCA_TRAIT_RULES_ENABLED",
              CATEGORY_FLAGS, "Правила черт", "bool",
              pg_id="flags.trait_rules_enabled",
              group="flags_character",
              progressive_level="advanced",
              description="Lifecycle TraitObservation/BehaviorRule, "
                          "анти-самоусиление и гарды. Выключено — v31-таблицы "
                          "черт инертны (snapshot отдаёт пустые traits с "
                          "честным disabled). Аварийный env: "
                          "MCA_TRAIT_RULES_ENABLED."),
    ParamSpec("MCA_LEGACY_TRAITS_MIGRATION_ENABLED",
              "MCA_LEGACY_TRAITS_MIGRATION_ENABLED",
              CATEGORY_FLAGS, "Миграция legacy-черт", "bool",
              pg_id="flags.legacy_traits_migration_enabled",
              group="flags_character",
              progressive_level="advanced",
              description="Фоновый идемпотентный разбор persona_traits "
                          "(job mca-01). Выключено — разбор не запускается. "
                          "Аварийный env: "
                          "MCA_LEGACY_TRAITS_MIGRATION_ENABLED."),
    ParamSpec("MCA_CHARACTER_LAYERS_ENABLED", "MCA_CHARACTER_LAYERS_ENABLED",
              CATEGORY_FLAGS, "Слои характера", "bool",
              pg_id="flags.character_layers_enabled",
              group="flags_character",
              progressive_level="advanced",
              description="Многослойная сборка характера. Аварийный env: "
                          "MCA_CHARACTER_LAYERS_ENABLED."),
    ParamSpec("MCA_CHARACTER_SPEECH_ENABLED", "MCA_CHARACTER_SPEECH_ENABLED",
              CATEGORY_FLAGS, "Речь характера", "bool",
              pg_id="flags.character_speech_enabled",
              group="flags_character",
              progressive_level="advanced",
              description="Речевые особенности характера в ответах. "
                          "Аварийный env: MCA_CHARACTER_SPEECH_ENABLED."),
    ParamSpec("MCA_STYLE_SCOPE_ENABLED", "MCA_STYLE_SCOPE_ENABLED",
              CATEGORY_FLAGS, "Scope стиля", "bool",
              pg_id="flags.style_scope_enabled",
              group="flags_character",
              progressive_level="advanced",
              description="Ограничение области применения стилевых правил. "
                          "Аварийный env: MCA_STYLE_SCOPE_ENABLED."),
    ParamSpec("MCA_POSTPROCESS_FORM_GUARD_ENABLED",
              "MCA_POSTPROCESS_FORM_GUARD_ENABLED",
              CATEGORY_FLAGS, "Форм-гард явного редактирования", "bool",
              pg_id="flags.postprocess_form_guard_enabled",
              group="flags_character",
              progressive_level="advanced",
              description="Проверка формы только при явном редактировании/"
                          "переводе готового текста (form_contract). Обычный "
                          "ответ бота не переписывается и не перегенерируется. "
                          "Аварийный env: MCA_POSTPROCESS_FORM_GUARD_ENABLED."),
]


def resolve_progressive_level(spec: ParamSpec) -> str:
    """Правило по умолчанию (F-11 §4.1): advanced для групп памяти/RAG и
    ключей с техническими маркерами; явная разметка — приоритет."""
    if spec.progressive_level:
        return spec.progressive_level
    if spec.group in _ADVANCED_GROUPS:
        return "advanced"
    key = (spec.pg_key or "").lower()
    if any(marker in key for marker in _ADVANCED_KEY_MARKERS):
        return "advanced"
    return "basic"


# ── UR-F (UR-22.1/UR-21.24/BGS-06.5): эффективная применимость ключа ────────
# Единый источник статуса для UI: UI НЕ угадывает «работает ли параметр» —
# бэкенд отдаёт status/active_consumer/units/reason_inactive рядом с
# effective_value и source (web/api/routes.py::get_config).
#   status: "active" | "no_op" | "legacy" | "inactive"
#   consumer: реальный рантайм-ридер ("" — не подтверждён; UI ничего не
#   рисует); units — единицы значения; note — человеческая причина.
# Ключи вне таблицы считаются "active" с пустым consumer (честное
# «данных нет», не выдумка). Никаких новых «настроек для настройки».
EFFECTIVE_STATUS_META: dict[str, dict] = {
    # UR-21.17/UR-21.21/UR-14.2 — снятые/no-op ключи (скрыты из UI;
    # мета нужна для честных PG-путей и диагностики).
    "limits.chat_budget_response_ratio": {
        "status": "no_op", "consumer": "",
        "note": "Рантайм значение не читает (подтверждённый no-op)."},
    # UR-11.7/UR-11.8 (UR-11a): legacy-капы/доли — только compat для
    # composer OFF/fail-open; активный payload режет единый allocator.
    # Значения/override не удаляются, UI-подписи — UR-21/UR-F.
    "limits.chat_current_question_max_chars": {
        "status": "no_op", "consumer": "",
        "note": "Рантайм не читает: символьный потолок снят (SXR-C2-01), "
                "полный текст доходит до L1/Writer'а."},
    # UR-12.1/12.2/12.3/12.5 — summary/watermark semantics.
    "limits.chat_context_fill_ratio": {
        "status": "no_op", "consumer": "",
        "note": "Не триггер конспекта: обновление решает watermark и "
                "вытеснение живого хвоста, а не fill ratio."},
    "limits.chat_running_summary_tail": {
        "status": "legacy",
        "consumer": "services.summary_memory (сборка конспекта)",
        "units": "сообщений",
        "note": "Внутренний fallback сборки конспекта; окно L1/L2 от него "
                "не зависит и им не ограничивается."},
    "limits.chat_level2_min_raw_count": {
        "status": "legacy",
        "consumer": "services.summary_memory (legacy-гард)",
        "units": "сообщений",
        "note": "Заменён продвижением по watermark/непокрытому диапазону; "
                "активный путь значение не использует."},
    "limits.chat_global_context_limit": {
        "status": "active",
        "consumer": "services.direct_chat_service (первичное чтение "
                    "Global_Context)",
        "units": "сообщений",
        "note": "Мягкая граница первичного чтения; retrieval может брать "
                "старше, это не потолок поиска."},
    "limits.chat_budget_map_ratio": {
        "status": "legacy",
        "consumer": "direct_chat_service (legacy/fail-open)",
        "note": "Активный путь — composer; доля влияет только на "
                "legacy/fail-open."},
    # UR-21.18 (UR-C cluster C): резерв Direct считается от физического
    # предела вывода модели; доля — только fallback-путь, если предел
    # неизвестен или resolver выключен. Значение/override сохраняются.
    "limits.chat_budget_reserve_ratio": {
        "status": "legacy",
        "consumer": "services.auto_budget (fallback)",
        "units": "доля",
        "note": "Активный резерв Direct — model-aware (предел вывода "
                "модели); доля применяется только как fallback, когда "
                "предел неизвестен или resolver выключен."},
    "limits.chat_budget_global_ratio": {
        "status": "legacy",
        "consumer": "direct_chat_service (legacy/fail-open)",
        "note": "Активный путь — composer; доля влияет только на "
                "legacy/fail-open."},
    "limits.chat_budget_thread_ratio": {
        "status": "legacy",
        "consumer": "direct_chat_service (legacy/fail-open)",
        "note": "Активный путь — composer; доля влияет только на "
                "legacy/fail-open."},
    "limits.chat_budget_rag_ratio": {
        "status": "legacy",
        "consumer": "direct_chat_service (legacy/fail-open)",
        "note": "Активный путь — composer; доля влияет только на "
                "legacy/fail-open."},
    "limits.chat_budget_target_ratio": {
        "status": "legacy",
        "consumer": "direct_chat_service (legacy/fail-open)",
        "note": "Активный путь — composer; доля влияет только на "
                "legacy/fail-open."},
    "limits.chat_budget_branch_ratio": {
        "status": "legacy",
        "consumer": "direct_chat_service (legacy/fail-open)",
        "note": "Активный путь — composer; доля влияет только на "
                "legacy/fail-open."},
    "limits.chat_global_context_max_tokens": {
        "status": "legacy",
        "consumer": "direct_chat_service (legacy/fail-open)",
        "note": "Legacy-кап фона; composer-ON режет единый allocator."},
    "limits.chat_global_context_max_chars": {
        "status": "legacy",
        "consumer": "direct_chat_service (legacy/fail-open)",
        "note": "Legacy-кап фона; composer-ON режет единый allocator."},
    "limits.chat_thread_max_tokens": {
        "status": "legacy",
        "consumer": "direct_chat_service (legacy/fail-open)",
        "note": "Legacy-кап ветки; composer-ON режет единый allocator."},
    "limits.chat_thread_max_chars": {
        "status": "legacy",
        "consumer": "direct_chat_service (legacy/fail-open)",
        "note": "Legacy-кап ветки; composer-ON режет единый allocator."},
    "limits.graph_rag_context_max_chars": {
        "status": "legacy",
        "consumer": "direct_chat_service (legacy/fail-open)",
        "note": "Legacy-кап RAG; selection-путь режет единый allocator."},
    "limits.chat_level2_max_chars": {
        "status": "legacy",
        "consumer": "direct_chat_service (legacy/fail-open)",
        "note": "Legacy-кап конспекта; composer-ON режет единый allocator."},
    "limits.chat_lock_max_entries": {
        "status": "no_op", "consumer": "",
        "note": "Неиспользуемый параметр, рантайм не читает."},
    "flags.chat_style_anchors_enabled": {
        "status": "no_op", "consumer": "",
        "note": "Секция стилевых якорей удалена из сборки ответа (UR-14)."},
    "limits.chat_style_anchors_count": {
        "status": "no_op", "consumer": "",
        "note": "Секция стилевых якорей удалена из сборки ответа (UR-14)."},
    "limits.chat_style_anchor_max_chars": {
        "status": "no_op", "consumer": "",
        "note": "Секция стилевых якорей удалена из сборки ответа (UR-14)."},
    "limits.chat_budget_anchors_ratio": {
        "status": "no_op", "consumer": "",
        "note": "Блока стилевых якорей больше нет — делить нечего (UR-14)."},
    "flags.chat_mood_enabled": {
        "status": "no_op", "consumer": "",
        "note": "Тон выбирает L1 по контексту (UR-16); mood-инструкций нет."},
    "reactions.chat_mood_positive_words": {
        "status": "no_op", "consumer": "",
        "note": "Mood-ярлык в ответ не подмешивается (UR-16)."},
    "reactions.chat_mood_negative_words": {
        "status": "no_op", "consumer": "",
        "note": "Mood-ярлык в ответ не подмешивается (UR-16)."},
    # UR-24.2 — канонический пояс: единственная поверхность «Модули → Время».
    "limits.chat_timezone": {
        "status": "active", "consumer": "services.chat_clock.ChatClock",
        "units": "IANA", "note": "Редактируется только в «Модули → Время»."},
    # UR-21.15/UR-21.19/UR-21.20/UR-21.22 — честный смысл действующих ключей.
    "limits.chat_direct_reply_ttl_days": {
        "status": "active",
        "consumer": "services.direct_chat_service (история ответов/антиспам)",
        "units": "дней",
        "note": "История «кому бот уже отвечал», НЕ срок жизни памяти."},
    "limits.chat_context_budget_tokens": {
        "status": "active",
        "consumer": "services.model_capacity / auto_budget",
        "units": "токенов",
        "note": "Реальное рабочее окно; ручной предел — экспертный cap."},
    "limits.chat_lock_wait_seconds": {
        "status": "active",
        "consumer": "services.direct_chat_service (per-chat замок)",
        "units": "сек",
        "note": "Техническое ожидание очереди (система и нагрузка)."},
    "limits.smartmodule_concurrency_wait_seconds": {
        "status": "active",
        "consumer": "services.smartmodule_concurrency",
        "units": "сек",
        "note": "Техническое ожидание слота генерации."},
    "limits.chat_silence_after_cooldowns": {
        "status": "active",
        "consumer": "services.direct_chat_service (частота участия)",
        "units": "кулдаунов",
        "note": "Антиспам/частота участия, не стиль ответа."},
    # RLR-05: legacy-ключи снятого rephrasing-пути — статус из манифеста.
    "limits.anticliche_max_patterns": {
        "status": "legacy",
        "consumer": "детектор клише (только диагностика)",
        "note": "Лимит детектора; повторную генерацию не обещает."},
}

# FCT-906: these limits are enforced only while the shared budget master is
# enabled.  Structural factcheck sizing (page/claim portions) remains active
# when the master is off and is therefore intentionally not listed here.
FACTCHECK_BUDGET_KEYS: frozenset[str] = frozenset({
    "limits.factcheck_retrieval_seconds",
    "limits.factcheck_retrieval_seconds_max",
    "limits.factcheck_refine_calls",
    "limits.factcheck_max_queries_total",
    "limits.factcheck_search_text_chars",
    "limits.factcheck_primary_fetches",
    "limits.factcheck_excerpt_chars",
})
FACTCHECK_BUDGET_OFF_REASON = (
    "Главный тумблер бюджетов выключен: лимит фактчека не применяется."
)
# UR-22 (родитель): явная ось «только чтение» — backend решает, UI не гадает.
# Это ТЕ ЖЕ ключи, которые раньше фронтовый `UI21_ITEM_UI` помечал readonly
# (legacy/compat-доли и капы): значение/override сохраняются, но форма их не
# редактирует. Новых запретов нет — политика перенесена на источник правды.
_EFFECTIVE_READONLY: frozenset[str] = frozenset({
    "limits.chat_global_context_max_chars",
    "limits.chat_global_context_max_tokens",
    "limits.chat_thread_max_tokens",
    "limits.chat_thread_max_chars",
    "limits.chat_level2_min_raw_count",
    "limits.chat_level2_max_chars",
    "limits.chat_budget_map_ratio",
    "limits.chat_budget_global_ratio",
    "limits.chat_budget_thread_ratio",
    "limits.chat_budget_rag_ratio",
    "limits.chat_budget_branch_ratio",
    "limits.chat_budget_target_ratio",
    "limits.chat_budget_anchors_ratio",
    "limits.chat_budget_reserve_ratio",
    # Снятые поля (hidden) — читаемы для диагностики, но не редактируются.
    "limits.chat_context_fill_ratio",
    "limits.chat_current_question_max_chars",
})
for _ro_key in _EFFECTIVE_READONLY:
    _ro_meta = EFFECTIVE_STATUS_META.get(_ro_key)
    if _ro_meta is None:
        raise ValueError(
            "UR-F readonly manifest: meta key missing: " + _ro_key)
    _ro_meta["readonly"] = True

# Единицы по типу — fallback для ключей вне таблицы (UR-20.9: значение с
# единицами; берётся из суффикса ключа, не выдумывается).
_UNITS_BY_TYPE_AND_KEY: tuple[tuple[str, str], ...] = (
    ("_tokens", "токенов"), ("_seconds", "сек"), ("_minutes", "мин"),
    ("_hours", "ч"), ("_days", "дней"), ("_chars", "символов"),
    ("_messages", "сообщений"), ("_ratio", "доля"),
)


def effective_meta(pg_key: str, *, budgets_enabled: bool | None = None) -> dict:
    """UR-22.1: {status, active_consumer, units, reason_inactive} ключа.

    Fail-open: для ключа вне таблицы — status "active" с честным пустым
    consumer (UI не рисует непроверенное). reason_inactive непуст только
    у no_op/inactive/legacy — это текст честной пометки, не приписка.
    Никогда не бросает."""
    try:
        key = str(pg_key or "")
        meta = dict(EFFECTIVE_STATUS_META.get(key) or {})
        if key in FACTCHECK_BUDGET_KEYS and budgets_enabled is False:
            meta.update(status="inactive", consumer="",
                        note=FACTCHECK_BUDGET_OFF_REASON)
        status = str(meta.get("status") or "active")
        out = {
            "status": status,
            "active_consumer": str(meta.get("consumer") or ""),
            "units": str(meta.get("units") or ""),
            "reason_inactive": "",
            # UR-22: ось редактирования — тоже backend-контракт.
            "readonly": bool(meta.get("readonly")),
        }
        if not out["units"]:
            low = str(pg_key or "").lower()
            for marker, units in _UNITS_BY_TYPE_AND_KEY:
                if marker in low:
                    out["units"] = units
                    break
        if status in ("no_op", "inactive", "legacy"):
            out["reason_inactive"] = str(meta.get("note") or "")
        return out
    except Exception:      # pragma: no cover - fail-open
        return {"status": "active", "active_consumer": "", "units": "",
                "reason_inactive": "", "readonly": False}


# UR-F (UR-21.23): семейства моделей, для которых сэмплинг (temperature)
# провайдер игнорирует/отклоняет — консервативный список reasoning-семейств
# (прецедент mca_vision._is_reasoning_model; второй список не создаётся).
_TEMPERATURE_IGNORED_MODEL_TOKENS: tuple[str, ...] = (
    "o1", "o3", "o4-", "gpt-5-thinking", "deepseek-r", "-r1", "qwq",
    "reasoning", "thinking",
)


def provider_ignores_temperature(model: str) -> bool:
    """True, если модель по имени относится к reasoning-семействам, которые
    провайдеры принимают, но игнорируют (или отклоняют) temperature.

    Честная детекция по имени модели (консервативная): неизвестные модели →
    False (пометку не рисуем). Никогда не бросает."""
    try:
        name = str(model or "").strip().lower()
        if not name:
            return False
        return any(token in name
                   for token in _TEMPERATURE_IGNORED_MODEL_TOKENS)
    except Exception:      # pragma: no cover - fail-open
        return False


# ── QRNG P3 (arch D4/D5/D6, QAN-REC-REG-01/SEL-01/SEL-02/FALL-01) ──────────
# Селектор источника квантовых значений — ГЛОБАЛЬНЫЕ настройки категории
# memory (`global_only=True`): чатовый админ их не видит, чатовая запись →
# существующий 422 «ключ нельзя переносить на уровень чата». Новых
# GROUPS/TAB-маппингов нет: группа memory_random уже существует. Заводские
# значения — код-константы services.mca_random_source
# (DEFAULT_PRIMARY_PROVIDER/DEFAULT_FALLBACK_ORDER/
# DEFAULT_PROVIDER_FALLBACK_ENABLED); здесь только метаданные/типы/опции.
# PRNG в этот список НЕ входит: он не провайдер и не ступень fallback.
_RANDOM_SELECTOR: list[ParamSpec] = [
    ParamSpec(
        None, None, CATEGORY_MEMORY,
        "Случайность: основной провайдер", "str",
        pg_id="random.primary_provider", group="memory_random",
        description=(
            "Основной источник квантовых значений. Если он недоступен, "
            "бот переходит к запасному порядку; псевдослучайная подмена "
            "без явной настройки не выполняется. Выбор источника общий "
            "для всех чатов."),
        widget="select",
        select_options=("ibm_quantum", "anu", "lfdr"),
        select_labels=("IBM Quantum (аппаратный QPU)",
                       "ANU Quantum Numbers (квантовые числа)",
                       "LfDR QRNG (аппаратный QRNG)"),
        global_only=True, sensitivity=SENSITIVITY_CONFIG),
    ParamSpec(
        None, None, CATEGORY_MEMORY,
        "Случайность: запасные провайдеры", "json",
        pg_id="random.fallback_order", group="memory_random",
        description=(
            "Порядок запасных провайдеров, если основной недоступен. "
            "Допустимы только действующие источники, без повторов и без "
            "основного провайдера. Пустой список при включённом "
            "автоматическом резервировании означает автоматический порядок "
            "от основного источника (для IBM: ANU → LfDR); отключение "
            "резерва — отдельным переключателем. Псевдослучайный источник "
            "сюда не входит."),
        progressive_level="advanced", global_only=True,
        sensitivity=SENSITIVITY_CONFIG),
    ParamSpec(
        None, None, CATEGORY_MEMORY,
        "Случайность: автоматический запасной порядок", "bool",
        pg_id="random.fallback_enabled", group="memory_random",
        description=(
            "Разрешить автоматически переходить к запасным провайдерам "
            "(по порядку выше), если основной недоступен. Пустой ручной "
            "порядок при включённом переключателе использует автоматический "
            "порядок от основного источника. Выключено — используется "
            "только основной; при его недоступности квантовое значение не "
            "выдаётся. Не включает псевдослучайную подмену."),
        global_only=True, sensitivity=SENSITIVITY_CONFIG),
]


# ── QRNG P5 (QAN-REC-IBM-01/02/03): IBM Quantum Platform ────────────────────
# Отдельные защищённые key/CRN + несекретные instance/region/channel. Поля
# глобальные (keys.* не переносится на чат); channel/region/instance пока не
# считаются успешной проверкой — это только предусловия запроса.
_IBM_KEYS: list[ParamSpec] = [
    ParamSpec(
        "RANDOM_IBM_API_KEY", "RANDOM_IBM_API_KEY", CATEGORY_KEYS,
        "Источник случайности: ключ IBM", "str", secret=True,
        group="keys_random",
        description=(
            "API key IBM Quantum Platform (IBM Cloud). Хранится маской, "
            "наружу и в диагностику не отдаётся; действует для всех чатов."),
        sensitivity=SENSITIVITY_SECRET),
    ParamSpec(
        "RANDOM_IBM_CRN", "RANDOM_IBM_CRN", CATEGORY_KEYS,
        "Источник случайности: CRN IBM", "str", secret=True,
        group="keys_random",
        description=(
            "Полный CRN Quantum Compute instance (отдельное защищённое поле, "
            "не API key). Хранится маской; при наличии используется как "
            "instance, иначе действует имя instance."),
        sensitivity=SENSITIVITY_SECRET),
    ParamSpec(
        "RANDOM_IBM_INSTANCE", "RANDOM_IBM_INSTANCE", CATEGORY_KEYS,
        "Источник случайности: IBM instance", "str",
        group="keys_random",
        description=(
            "Имя Quantum Compute instance (по умолчанию open-instance). "
            "Конкретный QPU не задаётся: он выбирается из доступных backend'ов."),
        sensitivity=SENSITIVITY_SECRET),
    ParamSpec(
        "RANDOM_IBM_REGION", "RANDOM_IBM_REGION", CATEGORY_KEYS,
        "Источник случайности: регион IBM", "str",
        group="keys_random",
        description=(
            "Регион IBM Quantum Platform (по умолчанию us-east). "
            "Относится к общим сетевым настройкам провайдера."),
        progressive_level="advanced",
        sensitivity=SENSITIVITY_SECRET),
    ParamSpec(
        "RANDOM_IBM_CHANNEL", "RANDOM_IBM_CHANNEL", CATEGORY_KEYS,
        "Источник случайности: канал IBM", "str",
        group="keys_random",
        description=(
            "Канал IBM Quantum Platform (по умолчанию ibm_quantum_platform). "
            "Другие каналы не принимаются; это техническая настройка."),
        progressive_level="advanced",
        sensitivity=SENSITIVITY_SECRET),
]

_RANDOM_IBM_LIMITS: list[ParamSpec] = [
    ParamSpec(
        None, None, CATEGORY_MEMORY,
        "Случайность IBM: таймаут запроса, секунд", "int",
        pg_id="random.ibm.http_timeout_seconds", group="memory_random",
        description=(
            "Сколько секунд ждать ответ IBM в служебных запросах. "
            "Не задерживает ответы чату: задания идут фоном."),
        progressive_level="advanced", global_only=True,
        sensitivity=SENSITIVITY_CONFIG),
    ParamSpec(
        None, None, CATEGORY_MEMORY,
        "Случайность IBM: интервал опроса задания, секунд", "int",
        pg_id="random.ibm.poll_interval_seconds", group="memory_random",
        description=(
            "Как часто проверять состояние задания IBM. Интервал растёт "
            "осторожно; ожидание не блокирует Telegram."),
        progressive_level="advanced", global_only=True,
        sensitivity=SENSITIVITY_CONFIG),
    ParamSpec(
        None, None, CATEGORY_MEMORY,
        "Случайность IBM: максимальный возраст задания, секунд", "int",
        pg_id="random.ibm.job_max_age_seconds", group="memory_random",
        description=(
            "После этого срока незавершённое задание считается истёкшим; "
            "повторная оплата не выполняется."),
        progressive_level="advanced", global_only=True,
        sensitivity=SENSITIVITY_CONFIG),
    ParamSpec(
        None, None, CATEGORY_MEMORY,
        "Случайность IBM: максимум одновременных заданий", "int",
        pg_id="random.ibm.max_inflight", group="memory_random",
        description=(
            "Сколько заданий IBM может быть в работе одновременно. "
            "Защита от лишних оплачиваемых запусков."),
        progressive_level="advanced", global_only=True,
        sensitivity=SENSITIVITY_CONFIG),
    ParamSpec(
        None, None, CATEGORY_MEMORY,
        "Случайность IBM: максимум заданий в сутки", "int",
        pg_id="random.ibm.max_jobs_per_day", group="memory_random",
        description=(
            "Дневной предел числа заданий IBM. При исчерпании новые задания "
            "не создаются, работает действующая резервная цепочка."),
        progressive_level="advanced", global_only=True,
        sensitivity=SENSITIVITY_CONFIG),
    ParamSpec(
        None, None, CATEGORY_MEMORY,
        "Случайность IBM: максимум QPU-секунд в сутки", "int",
        pg_id="random.ibm.max_qpu_seconds_per_day", group="memory_random",
        description=(
            "Дневной предел фактического расхода QPU по данным IBM. "
            "При исчерпании новые задания не создаются."),
        progressive_level="advanced", global_only=True,
        sensitivity=SENSITIVITY_CONFIG),
]


# EPIC-SHOP-01 (v0.6 §3/§16): цены и доступность магазина. PG-only, без
# заводских значений: отсутствие price_xtr/tiers — честный PRICE_MISSING,
# а не 0. Тарифы (`tiers`) — список {duration_seconds, price_xtr, label}.
_SHOP_PRODUCTS: tuple[tuple[str, str], ...] = (
    ("personality", "Личность: изменение сразу"),
    ("task", "Дать поручение"),
    ("moderation", "Модерация"),
    ("personality_vote", "Личность: изменение через голосование"),
    ("avatar", "Сменить аватар"),
    # F2 (release 2.58.294 review): без этой записи ключи товара существовали
    # только в SHOP_SETTING_KEYS, а POST /api/config отвергал их с 422.
    # Цена отсутствует = not configured (не 0); enabled по умолчанию True.
    ("image_generation", "Генерация картинки"),
)

_SHOP_PARAMS: list[ParamSpec] = []
for _shop_key, _shop_title in _SHOP_PRODUCTS:
    _shop_params: list[ParamSpec] = [
        # SHOP-CHAT-CONFIG-CORE-01: единый pricing-unit. Три ключа — одна
        # цена/тариф/режим; generic /api/config их не показывает и не пишет,
        # чтобы не было второго write-path. Админский shop-редактор пишет их
        # одной серверной валидированной операцией.
        ParamSpec(None, None, CATEGORY_LIMITS,
                  f"Режим цены «{_shop_title}»", "str", secret=False,
                  pg_id=f"shop.products.{_shop_key}.pricing_mode",
                  group="limits_service", hidden=True,
                  description="inherit|free|fixed|tiers; режим явный, "
                              "NULL/пустой tiers не выбирают режим."),
        ParamSpec(None, None, CATEGORY_LIMITS,
                  f"Цена «{_shop_title}», XTR", "int", secret=False,
                  pg_id=f"shop.products.{_shop_key}.price_xtr",
                  group="limits_service", hidden=True,
                  description="Единственная цена fixed-режима в Stars; 0 "
                              "допустим только в режиме free."),
        ParamSpec(None, None, CATEGORY_LIMITS,
                  f"Тарифы «{_shop_title}» (срок → XTR)", "json",
                  secret=False,
                  pg_id=f"shop.products.{_shop_key}.tiers",
                  group="limits_service", hidden=True,
                  description="Список {duration_seconds, price_xtr, label}; "
                              "пустой список — INVALID, не free."),
        ParamSpec(None, None, CATEGORY_LIMITS,
                  f"Товар «{_shop_title}» включён", "bool", secret=False,
                  pg_id=f"shop.products.{_shop_key}.enabled",
                  group="limits_service", hidden=True,
                  description="Выключенный товар не выставляет счёт."),
        ParamSpec(None, None, CATEGORY_LIMITS,
                  f"Режим оплаты «{_shop_title}»", "str", secret=False,
                  pg_id=f"shop.products.{_shop_key}.payment_mode",
                  group="limits_service", hidden=True,
                  description="free|paid|inherit; отдельный слой поверх "
                              "сохранённых тарифов. Бесплатный режим не "
                              "изменяет сохранённые цены и тарифы."),
    ]
    _SHOP_PARAMS.extend(_shop_params)

# SHOP-CHAT-CONFIG-CORE-01 §2.4: action-level цены модерации. Значения по
# умолчанию не создаются: inherit означает переход к product-уровню.
_MODERATION_PRICING_ACTIONS: tuple[tuple[str, str], ...] = (
    ("mute", "мут"),
    ("temp_ban", "бан"),
    ("unmute", "снятие мута"),
    ("unban", "разбан"),
    ("kick", "кик"),
    ("delete_message", "удаление сообщения"),
    ("delete_new_messages", "удаление новых сообщений"),
    ("media_restrict", "запрет медиа"),
    ("media_allow", "снятие запрета медиа"),
)
for _action_key, _action_title in _MODERATION_PRICING_ACTIONS:
    _SHOP_PARAMS.extend([
        ParamSpec(None, None, CATEGORY_LIMITS,
                  f"Режим цены действия «{_action_title}»", "str",
                  secret=False,
                  pg_id=f"shop.moderation.actions.{_action_key}.pricing_mode",
                  group="limits_service", hidden=True,
                  description="tiers|free_upto|free|disabled для длительного "
                              "действия; длительный режим и его параметры — "
                              "одна согласованная настройка."),
        ParamSpec(None, None, CATEGORY_LIMITS,
                  f"Бесплатный срок действия «{_action_title}», сек", "int",
                  secret=False,
                  pg_id=f"shop.moderation.actions.{_action_key}.free_upto_seconds",
                  group="limits_service", hidden=True,
                  description="Граница «Бесплатно до…» включительная; "
                              "бессрочный срок в неё не входит."),
        ParamSpec(None, None, CATEGORY_LIMITS,
                  f"Цена действия «{_action_title}», XTR", "int", secret=False,
                  pg_id=f"shop.moderation.actions.{_action_key}.price_xtr",
                  group="limits_service", hidden=True,
                  description="Собственная цена разового действия; 0/пусто — "
                              "бесплатно. Для длительного действия не "
                              "применяется."),
        ParamSpec(None, None, CATEGORY_LIMITS,
                  f"Тарифы действия «{_action_title}» (legacy)", "json",
                  secret=False,
                  pg_id=f"shop.moderation.actions.{_action_key}.tiers",
                  group="limits_service", hidden=True,
                  description="Устаревшее поле совместимости; новая "
                              "архитектура использует только общую сетку."),
        ParamSpec(None, None, CATEGORY_LIMITS,
                  f"Действие «{_action_title}» включено", "bool", secret=False,
                  pg_id=f"shop.moderation.actions.{_action_key}.enabled",
                  group="limits_service", hidden=True,
                  description="Для разового действия — доступность; для "
                              "длительного используется режим disabled."),
    ])

# SHOP-CONFIG-SIMPLIFICATION-01: global shop payment mode (bot-wide).
_SHOP_PARAMS.append(
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Режим оплаты магазина", "str", secret=False,
              pg_id="shop.payment_mode", group="limits_service",
              hidden=True, global_only=True,
              description="services|free. «free» делает включённые услуги "
                          "магазина бесплатными, не изменяя сохранённые "
                          "тарифы и настройки отключённых услуг."),
)

# SHOP-AUCTION-01: declared auction keys (default ON, owner/admin editable).
# No new instruction/token quota and no price/bid cap is introduced.
_SHOP_PARAMS.extend([
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Аукцион перебития включён", "bool", secret=False,
              pg_id="shop.auction.enabled", group="limits_service",
              task_delegation=TASK_DELEGATION_FORBIDDEN,
              description=("Разрешает досрочно заменить действующую платную "
                           "услугу (личность, аватар). Заводское значение — "
                           "включено; выключение возвращает обычную "
                           "недоступность занятой услуги.")),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Коэффициент перебития (×1000)", "int", secret=False,
              pg_id="shop.auction.factor_millis", group="limits_service",
              task_delegation=TASK_DELEGATION_FORBIDDEN,
              description=("Множитель текущей ставки при перебитии; 2000 = "
                           "2.0×. Должен быть больше 1000. Цена никогда не "
                           "ниже обычного тарифа выбранного срока.")),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Товары с аукционом перебития", "json", secret=False,
              pg_id="shop.auction.products", group="limits_service",
              task_delegation=TASK_DELEGATION_FORBIDDEN,
              description=("Список товаров, для которых допустимо перебитие; "
                           "по умолчанию personality и avatar. Потолков цены "
                           "или числа перебитий нет.")),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Действия модерации с аукционом", "json", secret=False,
              pg_id="shop.auction.moderation_actions", group="limits_service",
              task_delegation=TASK_DELEGATION_FORBIDDEN,
              description=("Список action id (unmute/unban/media_allow и др.), "
                           "для которых обратное действие может перебить "
                           "активный платный вклад по политике чата.")),
])

# SHOP-CHAT-CONFIG-CORE-01 §3: политика голосования и пользовательские
# уведомления становятся per-chat. Технические cadence-поля остаются global.
_SHOP_PARAMS.extend([
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Длительность опроса, секунд", "int", secret=False,
              pg_id="shop.votes.poll_seconds", group="limits_service",
              description=("Устаревшее глобальное окно для legacy-строк; "
                           "новые голосования используют таймеры действия. "
                           "В общем редакторе скрыто."),
              hidden=True),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Кворум голосования", "int", secret=False,
              pg_id="shop.votes.quorum", group="limits_service",
              description=("Устаревший кворум; новые голосования решаются "
                           "фактическим большинством. Значение хранится для "
                           "завершения legacy-строк, но не редактируется."),
              hidden=True),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "TTL сессии подтверждения, секунд", "int", secret=False,
              pg_id="shop.votes.session_ttl_seconds", group="limits_service",
              task_delegation=TASK_DELEGATION_FORBIDDEN,
              description="Окно ожидания уточнения/подтверждения покупки."),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Адаптивный кворум", "bool", secret=False,
              pg_id="shop.votes.adaptive_quorum", group="limits_service",
              description=("Устаревший адаптивный кворум; новые голосования "
                           "его не используют. Скрыт из общего редактора."),
              hidden=True),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Подтверждение владельца в малой группе", "bool", secret=False,
              pg_id="shop.votes.microgroup_owner_confirmation",
              group="limits_service",
              description=("Устаревший режим микрочата; новые голосования его "
                           "не используют. Единое правило действует для всех "
                           "размеров чата. Значение хранится только для чтения "
                           "исторических строк."),
              hidden=True),
    # LP-VOTING-ENGINE-01 (2026-12-08): canonical per-chat timer table.  Same
    # capability ids and the same resolver as real checkout.  The raw JSON is
    # hidden from the generic config editor; the shop workspace edits it through
    # the structured timers endpoint, so there is no duplicate raw editor.
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Таймеры голосований", "json", secret=False,
              pg_id="shop.votes.timers", group="limits_service",
              description=("Длительные действия: диапазоны срока эффекта → "
                           "таймер опроса и таймер бессрочности; one_off: "
                           "разовые и обратные действия. Per-chat override "
                           "заменяет таблицу, отсутствие — наследует global."),
              hidden=True),
])

# IMAGE-STARS-CREDITS-20261107: параметры пакета генераций. Цена/размер —
# целые без десятичных частей; free=0 означает безлимит, price=0 — явный
# бесплатный пакет. Валидация типа — штатный слой /api/config (не 0 при мусоре).
_SHOP_PARAMS.extend([
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Размер пакета генераций", "int", secret=False,
              pg_id="billing.image_paid_pack_size",
              group="limits_images",
              task_delegation=TASK_DELEGATION_FORBIDDEN,
              description="Сколько генераций даёт один купленный пакет "
                          "(положительное целое)."),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Цена пакета генераций, XTR", "int", secret=False,
              pg_id="billing.image_pack_price_xtr",
              group="limits_images",
              task_delegation=TASK_DELEGATION_FORBIDDEN,
              description="Цена одного пакета в Stars; 0 — явный бесплатный "
                          "пакет (без invoice). NULL/отсутствие = бесплатно."),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Продажа пакетов генераций включена", "bool", secret=False,
              pg_id="billing.image_stars_enabled",
              group="limits_images",
              task_delegation=TASK_DELEGATION_FORBIDDEN,
              description="Приём новых пакетов. Выключение не блокирует "
                          "расход уже купленных кредитов."),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Продолжать исходный запрос после покупки пакета", "bool",
              secret=False,
              pg_id="billing.image_resume_pending_request",
              group="limits_images", global_only=True,
              task_delegation=TASK_DELEGATION_FORBIDDEN,
              description="Если покупка началась из заблокированного запроса "
                          "на картинку, продолжить именно его один раз после "
                          "начисления кредитов."),
    ParamSpec(None, None, CATEGORY_LIMITS,
              "Бесплатных генераций в сутки на участника", "int",
              secret=False,
              pg_id="limits.image_free_per_user_per_chat_daily",
              group="limits_images",
              description="Персональная квота (чат, участник) в календарные "
                          "сутки чата; 0 — безлимит."),
])


def _build_registry() -> dict[str, ParamSpec]:
    """Единый реестр: ключ — settings_field (или env_name для env-only)."""
    registry: dict[str, ParamSpec] = {}
    field_names = {f.name for f in dataclasses.fields(Settings)}

    def add(spec: ParamSpec) -> None:
        name = spec.settings_field or spec.env_name or spec.pg_key
        if name in registry:
            raise ValueError(f"duplicate catalog entry: {name}")
        if not str(spec.sensitivity or ""):
            # Легаси-строка без явного объявления: тип фиксируется в самой
            # записи (источник истины — каталог), с пометкой происхождения.
            spec = dataclasses.replace(
                spec,
                sensitivity=derived_sensitivity(spec.category, spec.secret),
                sensitivity_source=SENSITIVITY_SOURCE_DERIVED)
        elif not str(spec.sensitivity_source or ""):
            # Явно объявленный тип без источника (прецедент P3) — фиксируем
            # declared, чтобы audit_sensitivity видел происхождение.
            spec = dataclasses.replace(
                spec, sensitivity_source=SENSITIVITY_SOURCE_DECLARED)
        registry[name] = spec

    for row in _INFRA:
        field, title, typ, secret = row
        add(ParamSpec(field, field, None, title, typ, secret=secret))
    for row in _INFRA_ENV_ONLY:
        env_name, title, typ, secret = row
        add(ParamSpec(None, env_name, None, title, typ, secret=secret))
    for row in _KEYS:
        field, title, typ, secret, group, desc = row
        add(ParamSpec(field, field, CATEGORY_KEYS, title, typ, secret=secret,
                      group=group, description=desc))
    for row in _MODELS:
        field, title, typ, group, desc = row
        add(ParamSpec(field, field, CATEGORY_MODELS, title, typ,
                      group=group, description=desc))
    for pg_id, title, group, code_source, desc in _MODELS_PG_ONLY:
        add(ParamSpec(None, None, CATEGORY_MODELS, title, "str",
                      code_source=code_source, pg_id=pg_id,
                      group=group, description=desc))
    for pg_id, title in _SERVICE_KEYS_PG_ONLY:
        add(ParamSpec(None, None, CATEGORY_KEYS, title, "str", secret=True,
                      pg_id=pg_id, group="keys_llm",
                      description="Пустое значение не активирует профиль."))
    # ASAP-2 round1027: 16 PG-only записей Hybrid/Legacy Summary (см. список).
    for (pg_id, category, title, typ, secret, group, desc
         ) in _SUMMARY_HYBRID_PG_ONLY:
        add(ParamSpec(None, None, category, title, typ, secret=secret,
                      pg_id=pg_id, group=group, description=desc))
    # ASAP 5 (asap5-final-fixes, T-5256): +6 PG-only профилей embeddings
    # (см. список; 523→529, F8 meta-pin переиздаётся).
    for (pg_id, category, title, typ, secret, group, desc
         ) in _EMBEDDING_PROFILES_PG_ONLY:
        add(ParamSpec(None, None, category, title, typ, secret=secret,
                      pg_id=pg_id, group=group, description=desc))
    # ASAP-3 round1028: PG-only per-chat ключ silent-ack (см. список).
    for (pg_id, category, title, typ, secret, group, desc
         ) in _ASAP3_PG_ONLY:
        add(ParamSpec(None, None, category, title, typ, secret=secret,
                      pg_id=pg_id, group=group, description=desc))
    # ASAP 7 (F2, §1.6): 9 PG-only ключей L1 Planner Direct (см. список;
    # env-дефолты — ClassVar F1, новых записей Settings нет).
    for (pg_id, category, title, typ, secret, group, desc
         ) in _DIRECT_L1_PG_ONLY:
        add(ParamSpec(None, None, category, title, typ, secret=secret,
                      pg_id=pg_id, group=group, description=desc))
    # ASAP-VISION-SYNC-01 (§5/§watchdog, 31.10.2026): +12 PG-only ключей
    # распознавания — предел ответа/режимы модели и границы ожидания/жизни
    # медиа-задачи. REGISTRY 583→595; новых групп/вкладок нет (in-place
    # models_vision/limits_vision), Settings-полей не добавляет
    # (заводские значения — env ClassVar).
    for (pg_id, category, title, typ, secret, group, desc
         ) in _VISION_SYNC_PG_ONLY:
        add(ParamSpec(None, None, category, title, typ, secret=secret,
                      pg_id=pg_id, group=group, description=desc))
    for row in _FLAGS:
        # 4-элементная база; новый 5-й элемент — канонический permsoc_owner
        # (владелец блока настроек PERMsoc, без дублирования списка ключей
        # на фронтенде).
        field, title, group, desc = row[:4]
        owner_block = str(row[4]) if len(row) > 4 else ""
        add(ParamSpec(
            field, field, CATEGORY_FLAGS, title, "bool",
            group=group, description=desc,
            permsoc_owner=owner_block,
            task_delegation=(TASK_DELEGATION_FORBIDDEN
                             if field == "SUMMARY_ADMIN_ONLY" else "")))
    # LP-12-B (§12.2/§12.6): ровно две product-оси внутри существующей
    # вкладки «Поиск» (REGISTRY +2, GROUPS +1). Новый мастер не вводится:
    # effective = flags.search_enabled AND секция AND platform-ось. Заводской
    # дефолт — ON (config_cache._PG_ONLY_BOOL_DEFAULTS; PET_PROJECT), явный
    # выбор владельца/чата важнее. Секретов/ключей у публичного dvach нет.
    add(ParamSpec(None, None, CATEGORY_FLAGS,
                  "Социальные источники включены", "bool",
                  secret=False, pg_id="flags.social_sources_enabled",
                  group="flags_social_sources",
                  description="Секция публичных социальных источников внутри "
                              "поиска: чтение обсуждений и публикаций по "
                              "ссылке. Выключено — социальные источники не "
                              "объявляются и не вызываются, веб-поиск "
                              "работает как раньше."))
    add(ParamSpec(None, None, CATEGORY_FLAGS,
                  "Двач (2ch) включён", "bool",
                  secret=False,
                  pg_id="flags.social_source_dvach_enabled",
                  group="flags_social_sources",
                  description="Реальный публичный адаптер Двача (2ch): чтение "
                              "тредов и обзор досок. Выключено — платформа "
                              "честно недоступна, остальные источники не "
                              "затронуты. Постинг/капча/личные данные не "
                              "используются."))
    # ASAP 7 (F3, §3.2): модуль «Инициатива» — 4 тумблера + 5 лимитов
    # (pg_id — человекочитаемые ключи; дефолты — существующие Settings-атрибуты).
    for spec in _INTENT:
        add(spec)
    # ASAP 7 (F4, §3.2): подмодули «Истории и эпизоды» (6 тумблеров) и
    # «Характер» (7 тумблеров, Advanced) — тот же паттерн product-осей §3.3.
    for spec in _STORIES:
        add(spec)
    for spec in _CHARACTER:
        add(spec)
    for row in _LIMITS:
        if len(row) == 6:      # (field, title, type, group, desc, widget)
            field, title, typ, group, desc, widget = row
        else:
            field, title, typ, group, desc = row
            widget = ""
        add(ParamSpec(field, field, CATEGORY_LIMITS, title, typ,
                      group=group, description=desc, widget=widget,
                      global_only=field in ('YOUTUBE_TRANSCRIPT_PROXY_DOMAIN',
                                            'YOUTUBE_TRANSCRIPT_PROXY_PORT')))
    # FCT-303 (S3): существующий ресурсный контракт retrieval-контура
    # фактчека — в уже существующей группе «Фактчек: лимиты» (см. список;
    # заводские значения из код-канона, чатовое наследование штатное).
    for (pg_id, title, typ, code_source, level, desc
         ) in _FACTCHECK_RETRIEVAL_PG_ONLY:
        add(ParamSpec(None, None, CATEGORY_LIMITS, title, typ, secret=False,
                      code_source=code_source, pg_id=pg_id,
                      group="limits_factcheck", description=desc,
                      progressive_level=level))
    for row in _REACTIONS:
        if len(row) == 6:      # (field, title, type, group, desc, widget)
            field, title, typ, group, desc, widget = row
        else:
            field, title, typ, group, desc = row
            widget = ""
        add(ParamSpec(
            field, field, CATEGORY_REACTIONS, title, typ,
            group=group, description=desc, widget=widget,
            task_delegation=(TASK_DELEGATION_FORBIDDEN
                             if field == "ADMIN_USER_ID" else "")))
    for row in _CONTENT_SETTINGS:
        field, title, typ, group, desc = row
        add(ParamSpec(field, field, CATEGORY_CONTENT, title, typ,
                      group=group, description=desc))
    for row in _PROMPTS:
        # Форматы: 5 — база; 6 — +progressive_level; 7 — +stage (F8).
        stage = None
        level = ""
        if len(row) == 7:      # (pg_id, title, code_source, group, desc, level, stage)
            spec_id, title, code_source, group, desc, level, stage = row
        elif len(row) == 6:    # (pg_id, title, code_source, group, desc, level)
            spec_id, title, code_source, group, desc, level = row
        else:
            spec_id, title, code_source, group, desc = row
        add(ParamSpec(None, None, CATEGORY_PROMPTS, title, "str",
                      code_source=code_source, pg_id=spec_id,
                      group=group, description=desc,
                      progressive_level=level, stage=stage))
    for spec_id, title, group, desc in _CONTENT:
        add(ParamSpec(None, None, CATEGORY_CONTENT, title, "json",
                      pg_id=spec_id, group=group, description=desc))
    # Раунд 10.23 (F8, review iter1): НЕ регистрируем bot_settings-ключ
    # `content.dynamic_cliche_list`. F4 хранит список в PG-таблице
    # `anticliche_cache` (не bot_settings), GET /api/config и params-meta
    # hidden-ключи не отдают, а UI-блок работает через /api/anticliche —
    # ключ был бы «мёртвой ручкой» в матрице прав. Владелец данных — F4.
    for spec_id, title, code_source, group, desc in _CONTENT_STR:
        add(ParamSpec(None, None, CATEGORY_CONTENT, title, "str",
                      code_source=code_source, pg_id=spec_id,
                      group=group, description=desc))
    # ── Раунд 10.41 (MCA-10b, ADR-1028-17 D8/D13): +6 PG-only разрешений
    # применений случайности `memory.random_uses_*` (группа memory_random,
    # per-chat; default ON — рантайм fail-open True, F8-переиздание D16).
    # ASAP 8 F5 (ТЗ §10/§28.12, архитектура §5.3): +1 PG-only product master
    # `memory.random_enabled` — модуль «Случайность» больше не «no master»
    # (§28.12: не управляется только env). Default ON; Settings-поля нет —
    # рантайм читает pg-ключ через hot (fail-open True, прецедент
    # memory.random_uses_*); env MCA_RANDOM_SOURCE_ENABLED остаётся
    # аварийной AND-осью (mca_gates.random_source_enabled), в каталоге
    # НЕ дублируется.
    add(ParamSpec(None, None, CATEGORY_MEMORY,
                  "Случайность: модуль включён", "bool",
                  secret=False, pg_id="memory.random_enabled",
                  group="memory_random",
                  description="Мастер-тумблер модуля «Случайность»: "
                              "вероятности исследования, разрешения "
                              "применений и источник случайных чисел. "
                              "Выключено — случайные применения "
                              "откладываются, обычные ответы не "
                              "затрагиваются. При релизе — включено.",
                  progressive_level="basic"))
    for pg_id, title, level, desc in _RANDOM_USES_PG_ONLY:
        add(ParamSpec(None, None, CATEGORY_MEMORY, title, "bool",
                      secret=False, pg_id=pg_id, group="memory_random",
                      description=desc, progressive_level=level))
    # EPIC-MEMORY-COGNITIVE-02 / MEMORY-07 (C-6 §5.2): PG-only product-ось
    # сборки и чтения семантических сообществ. Заводской дефолт — ON
    # (`config_cache._PG_ONLY_BOOL_DEFAULTS`; у ParamSpec своего поля дефолта
    # нет — рантайм-значение читается через hot), env-аварийная ось
    # `MCA_MEMORY_COMMUNITIES_ENABLED` в каталоге НЕ дублируется (резолв —
    # `mca_gates.memory_communities_enabled`, env AND этот ключ). Сохранённый
    # явный выбор владельца (global/override чата) важнее заводского и сменой
    # дефолта не перетирается.
    add(ParamSpec(None, None, CATEGORY_FLAGS,
                  "Сообщества памяти (сборка и чтение)", "bool",
                  secret=False, pg_id="flags.memory_communities_enabled",
                  group="flags_memory",
                  description="Сборка сообществ по реальным связям чата и чтение "
                              "только действующей сборки в широком обзоре. "
                              "Выключено — сообщества не считаются и не "
                              "читаются, память работает как раньше. Аварийный "
                              "env: MCA_MEMORY_COMMUNITIES_ENABLED.",
                  progressive_level="advanced"))
    # EPIC-MEMORY-COGNITIVE-02 / MEM-08-S3 (C-4 §4.10/§5.2): PG-only
    # product-ось единого поиска по памяти. Заводской дефолт — ON
    # (`config_cache._PG_ONLY_BOOL_DEFAULTS`; у ParamSpec своего поля дефолта
    # нет — рантайм-значение читается через hot), env-аварийная ось
    # `MCA_MEMORY_SEARCH_ENABLED` в каталоге НЕ дублируется (резолв —
    # `mca_gates.memory_search_enabled`, env AND этот ключ). OFF → ручка
    # поиска отключена, карта не отдаёт поле `search`, UI показывает прежний
    # toolbar; сохранённый явный выбор владельца важнее заводского дефолта.
    add(ParamSpec(None, None, CATEGORY_FLAGS,
                  "Единый поиск по памяти (поле «Найти в памяти»)", "bool",
                  secret=False, pg_id="flags.memory_search_enabled",
                  group="flags_memory",
                  description="Одно поле поиска в когнитивной карте: типизированные "
                              "результаты (человек, событие, факт, убеждение, "
                              "тема, связь) из общего retrieval-контура. "
                              "Выключено — прежний поиск только по загруженной "
                              "сцене. Аварийный env: MCA_MEMORY_SEARCH_ENABLED.",
                  progressive_level="advanced"))
    for row in _MEMORY:      # (field, title, type, group, desc[, level])
        if len(row) == 6:
            field, title, typ, group, desc, level = row
        else:
            field, title, typ, group, desc = row
            level = ""
        add(ParamSpec(field, field, CATEGORY_MEMORY, title, typ,
                      group=group, description=desc,
                      pg_id=f"{CATEGORY_MEMORY}.{field.lower()}",
                      progressive_level=level))
    # MOD-ACL-UX-01 amendment: PG-only пороги/бюджеты семантического
    # контракта уроков (группа memory_experience, per-chat, advanced).
    for spec in _EXPERIENCE_SEMANTIC:
        add(spec)
    # Раунд 10.44 (MCA-20, ADR-1028-20 D13/§7.2): +4 ключа категории
    # temporal (группа temporal_factcheck, вкладка mod_factcheck; per-chat
    # НЕ разрешён — глобальные настройки владельца).
    for spec in _TEMPORAL:
        add(spec)
    # CFG-06 v2 (5af56d8b, 20.10.2026): +3 тумблера фактчек-конвейера v2
    # (pg_id-ренейм hot-ключей flags.factcheck_*; REGISTRY 579→582).
    for spec in _FACTCHECK_V2:
        add(spec)
    # EVOL §5 (W5, review-fix B1): +1 PG-only per-chat bool подачи ответа
    # фактчека (группа flags_factcheck_delivery, вкладка mod_factcheck).
    for spec in _FACTCHECK_DELIVERY:
        add(spec)
    # SELF-DIAG-01 / D4-B (contract §2.4): канонический repo identity —
    # глобальная owner-настройка (не секрет). Значение нормализуется до
    # owner/name, userinfo/токены вырезаются; чатовый override запрещён
    # (global_only; repo identity один на процесс). Заводской default —
    # DEFAULT_REPO_ORIGIN в services/deploy_identity.py; PG-only запись не
    # сидируется, hot.get отдаёт модульный default. REGISTRY 643→644.
    add(ParamSpec(None, None, CATEGORY_FLAGS,
                  "Repo identity SELF-DIAG (owner/name)", "str",
                  secret=False, pg_id="flags.self_diag_repo_origin",
                  group="flags_service", global_only=True,
                  task_delegation=TASK_DELEGATION_FORBIDDEN,
                  description="Канонический репозиторий SELF-DIAG для чтения "
                              "собственного кода (owner/name). Глобальная "
                              "настройка владельца; значения отдельных чатов "
                              "не используются. Адрес вида owner/name с "
                              "логином или секретом в начале нормализуется, "
                              "сами секреты не сохраняются."))
    # QRNG P3 (arch D4/D5/D6): селектор провайдера/fallback — глобальные
    # настройки (global_only). REGISTRY 645→648; GROUPS/TAB без изменений.
    for spec in _RANDOM_SELECTOR:
        add(spec)
    # QRNG P5: IBM key/CRN/instance/region/channel + лимиты задания.
    for spec in _IBM_KEYS:
        add(spec)
    for spec in _RANDOM_IBM_LIMITS:
        add(spec)
    # EPIC-SHOP-01: shop.products.<key>.{price_xtr,tiers,enabled}.
    for spec in _SHOP_PARAMS:
        add(spec)
    return registry


REGISTRY: dict[str, ParamSpec] = _build_registry()

#: Явно объявленный ожидаемый размер реестра для тестовых пин-проверок.
#: Растёт вместе с осознанным добавлением параметров; тесты не должны
#: дублировать магическое число в 49 файлах (owner 2026-12-04 §5).
EXPECTED_REGISTRY_SIZE = 783
#: Ожидаемое число параметров с назначенной категорией (UI-каталог).
EXPECTED_CATEGORIZED_PARAMS = 741

# Раунд 10.23 (F2, ADR-1023-2): внутренние ключи — остаются в реестре и
# правах, но исключаются из UI-каталога (get_config/params-meta).
_HIDDEN_CATALOG_FIELDS: frozenset[str] = frozenset({
    "FACTCHECK_CONTEXT_MESSAGES",   # legacy окна фактчека — источник миграции
    # QRNG P3 (arch D4, G2/SEL-02): `keys.random_quantum_provider` —
    # информационное имя провайдера, runtime его не читает (действующий выбор
    # живёт в random.primary_provider/fallback_order). Строка в БД НЕ
    # удаляется и значение остаётся читаемым; из UI/params-meta ключ уходит,
    # ручная запись через /api/config → существующий 422 hidden-гейт.
    "RANDOM_QUANTUM_PROVIDER",
})
for _hidden_name in _HIDDEN_CATALOG_FIELDS:
    _hidden_spec = REGISTRY.get(_hidden_name)
    if _hidden_spec is not None:
        REGISTRY[_hidden_name] = dataclasses.replace(_hidden_spec, hidden=True)

# ASAP-3.2 (ADR-1028-5 D14, §102/§124): `prompts.summary_cover_style_id` —
# ID/выбор, НЕ текстовый промпт. В Prompt Library НЕ рендерится (была
# вводящая в заблуждение карточка «Дополнительный стиль обложки» с
# textarea). Один user-facing источник правды: `Summary → Стили обложки`
# (per-chat выбор через POST /api/cover/select). Runtime-ключ остаётся.
# UR-C-CLOCK (UR-24.2/24.3): legacy timezone-ключи скрыты из рабочего UI —
# read-only совместимость; часы читает канонический `limits.chat_timezone`
# через ChatClock (services/chat_clock.py). Значения остаются читаемыми.
# Имена — ключи REGISTRY (settings-поля), не pg_key.
_HIDDEN_CATALOG_PG_KEYS: frozenset[str] = frozenset({
    "prompts.summary_cover_style_id",
    # UR-24.2: разрозненный legacy-редактор пояса саммари выведен из
    # рабочего UI (ключ read-only, ChatClock использует его как fallback).
    "SUMMARY_TIMEZONE",
    # UR-24.2/§4: GOODMORNING_TZ — самостоятельное старое timezone-поле,
    # после перехода НЕ остаётся отдельным рабочим поясом чата.
    "GOODMORNING_TZ",
})
for _hidden_key in _HIDDEN_CATALOG_PG_KEYS:
    _hidden_spec = REGISTRY.get(_hidden_key)
    if _hidden_spec is not None:
        REGISTRY[_hidden_key] = dataclasses.replace(_hidden_spec, hidden=True)

# RLR-05-ADMIN (REMOVE-LEGACY-REPHRASING v2.0 §6.2): аддитивная
# миграционная разметка каталоговых ключей снятого rephrasing-пути.
# Fail-fast: если каталожная строка манифеста исчезла — это ошибка, а не
# «мёртвая» запись в docs. Значения/история/ревизии не затрагиваются.
for _mig_row in LEGACY_REPHRASING_MIGRATION:
    if _mig_row.kind != "catalog":
        continue
    _mig_spec = REGISTRY.get(_mig_row.name)
    if _mig_spec is None:
        raise ValueError(
            "legacy migration manifest: catalog key missing: "
            f"{_mig_row.name}")
    REGISTRY[_mig_row.name] = dataclasses.replace(
        _mig_spec,
        migration_class=_mig_row.migration_class,
        migration_consumer=_mig_row.consumer,
        migration_ui=_mig_row.ui,
        # `removed`/`deprecated_compat` не имеют редактируемого контрола:
        # запись остаётся в реестре/правах, значение читаемо, но UI/API её
        # не предлагают (ADR-1023-2, тот же механизм, что hidden-ключи).
        hidden=(_mig_spec.hidden or _mig_row.migration_class in (
            MIGRATION_REMOVED, MIGRATION_DEPRECATED_COMPAT)),
    )

# UR-F (UR-14.2/UR-21.13/UR-21.17/UR-21.21/UR-24.2): ключи БЕЗ активного
# рантайм-ридера выведены из рабочего UI и каталогового API (params-meta/
# get_config), как removed/deprecated_compat в RLR-05. Запись остаётся в
# REGISTRY (права/пины), значение читаемо по PG-ключу, DML/миграций нет.
# UR-21 (родитель): сюда же входят снятые поля группы «Ответы в чате» —
# `CHAT_CONTEXT_FILL_RATIO` («заполнение окна», не триггер с UR-12) и
# `CHAT_CURRENT_QUESTION_MAX_CHARS` (символьный потолок снят SXR-C2-01:
# редактор лимита вопроса не нужен).
# Отдельно сюда входит канонический `CHAT_TIMEZONE`: его единственная
# редакторская поверхность — «Модули → Время» (UR-29.1), поэтому общий
# каталог-контрол не показывается, но запись через /api/config/time жива.
# Заголовки/описания этих ключей НЕ обещают рабочего поведения (см. записи
# выше с пометкой «снято»/«Не работает»).
_UR_F_WITHOUT_RUNTIME_READER: frozenset[str] = frozenset({
    "CHAT_STYLE_ANCHORS_ENABLED",       # UR-14: секция <style_anchors> удалена
    "CHAT_STYLE_ANCHORS_COUNT",         # UR-21.13
    "CHAT_STYLE_ANCHOR_MAX_CHARS",      # UR-21.13
    "CHAT_BUDGET_ANCHORS_RATIO",        # UR-14.2: делить нечего — блока нет
    "CHAT_MOOD_ENABLED",                # UR-16: mood-ярлык в L2 не подмешивается
    "CHAT_MOOD_POSITIVE_WORDS",         # UR-16
    "CHAT_MOOD_NEGATIVE_WORDS",         # UR-16
    "CHAT_BUDGET_RESPONSE_RATIO",       # UR-21.17: подтверждённый no-op
    "CHAT_LOCK_MAX_ENTRIES",            # UR-21.21: неиспользуемый параметр
    "CHAT_CONTEXT_FILL_RATIO",          # UR-21: поле «заполнение окна» убрано
    "CHAT_CURRENT_QUESTION_MAX_CHARS",  # UR-21.01: лимита вопроса нет
    "CHAT_TIMEZONE",                    # UR-24.2: единственная поверхность — «Время»
})
for _urf_name in _UR_F_WITHOUT_RUNTIME_READER:
    _urf_spec = REGISTRY.get(_urf_name)
    if _urf_spec is None:
        raise ValueError(
            "UR-F dead-key manifest: catalog key missing: " + _urf_name)
    REGISTRY[_urf_name] = dataclasses.replace(_urf_spec, hidden=True)

# Раунд 10.4 (B-7/B-8): select-виджеты — опции/подписи (без роста записей).
_SELECT_WIDGET_PRESETS: dict[str, dict] = {
    "CHAT_TEMPERATURE_PRESET_DEFAULT": {
        "widget": "select",
        "select_options": ("precise", "balanced", "chatty"),
        "select_labels": ("Точный", "Сбалансированный", "Болтливый"),
    },
    # F3 (cognition-deep-sleep, spec §7): триггер глубокого сна — select.
    "DEEP_SLEEP_TRIGGER": {
        "widget": "select",
        "select_options": ("after_sleep", "fixed"),
        "select_labels": ("Запускать после сна", "Своё время (час ниже)"),
    },
    # UR-C-CLOCK (UR-24.2): захардкоженный select из 12 зон УДАЛЕН —
    # канонический ключ limits.chat_timezone остаётся рабочим str-полем
    # (любой корректный IANA ID; невалидный блокируется на сохранении).
    # Единая редакторская поверхность «Модули → Время» с полным справочником
    # zoneinfo — волна UI (UR-29).
    # F8 (10.23, ADR-1023-8): режим Вербализатора по умолчанию — select.
    "prompts.verbilizer_default_mode": {
        "widget": "select",
        "select_options": ("casual", "serious", "deep_research"),
        "select_labels": ("Casual", "Serious", "Deep Research"),
    },
    # ASAP-2 round1027 §13 (контракт (j)): режим Hybrid-статьи — ровно три
    # пресета (casual 4000/5, serious 6500/8, deep_research 11000/14).
    "limits.summary_hybrid_response_mode": {
        "widget": "select",
        "select_options": ("casual", "serious", "deep_research"),
        "select_labels": ("Casual", "Serious", "Deep research"),
    },
    # Раунд 10.37 (MCA-10a, ADR-1028-14 D8, ТЗ §14.4): select-поля группы
    # «Случайность» — источник (quantum/pseudorandom), тариф (описание) и
    # тип квантовых чисел ANU.
    "RANDOM_SOURCE": {
        "widget": "select",
        "select_options": ("quantum", "pseudorandom"),
        "select_labels": ("Квантовый (ANU)", "Псевдослучайный (локальный)"),
    },
    "RANDOM_QUANTUM_PLAN": {
        "widget": "select",
        "select_options": ("Trial", "Paid", "Custom"),
        "select_labels": ("Trial (описание)", "Paid (описание)",
                          "Custom (описание)"),
    },
    "RANDOM_QUANTUM_DATA_TYPE": {
        "widget": "select",
        "select_options": ("uint8", "uint16", "hex8", "hex16"),
        "select_labels": ("uint8 (0–255)", "uint16 (0–65535)",
                          "hex8 (блоки 1–10)", "hex16 (блоки 1–10)"),
    },
    # MCA-16 (ADR-1028-15 D9, ТЗ §25.7): каденция пакетного review опыта.
    "EXPERIENCE_REVIEW_CADENCE": {
        "widget": "select",
        "select_options": ("hourly", "daily", "weekly"),
        "select_labels": ("Раз в час", "Раз в сутки", "Раз в неделю"),
    },
    # CFG-02B (§02B.2.3, ADR-1031-1): режим счёта частотного лимита —
    # ОДИН select из двух взаимоисключающих вариантов (двух галочек нет;
    # серверный select-контракт routes.py отклоняет чужие опции).
    "IMAGE_FREQ_LIMIT_MODE": {
        "widget": "select",
        "select_options": ("per_user", "per_chat"),
        "select_labels": ("Для каждого пользователя", "Общий на весь чат"),
    },
}
for _name, _opts in _SELECT_WIDGET_PRESETS.items():
    _spec = REGISTRY.get(_name)
    if _spec is not None:
        REGISTRY[_name] = dataclasses.replace(_spec, **_opts)

# F3 (cognition-deep-sleep, spec §7): PG-ключ отличается от settings-имени —
# явный pg_id (единственная запись; дефолт `limits.deep_sleep_max_paradigms`
# из имени поля не совпадает с каноническим `..._per_run`).
_PG_ID_OVERRIDES: dict[str, str] = {
    "DEEP_SLEEP_MAX_PARADIGMS": "limits.deep_sleep_max_paradigms_per_run",
}
for _name, _pg_id in _PG_ID_OVERRIDES.items():
    _spec = REGISTRY.get(_name)
    if _spec is not None:
        REGISTRY[_name] = dataclasses.replace(_spec, pg_id=_pg_id)

# Раунд 10.23 (F6, ADR-1023-6 §3.2): «Стиль обложки» — многострочный ввод
# (spec называет widget `textarea`); остальные prompt-ключи рендерятся
# textarea по конвенции категории `prompts` (web/index.html).
for _pg_key in ("prompts.summary_cover_style",):
    _spec = REGISTRY.get(_pg_key)
    if _spec is not None:
        REGISTRY[_pg_key] = dataclasses.replace(_spec, widget="textarea")

_BY_PG_KEY: dict[str, ParamSpec] = {s.pg_key: s for s in REGISTRY.values()}

_SETTINGS_FIELDS: frozenset[str] = frozenset(
    f.name for f in dataclasses.fields(Settings)
)


def get(settings_field: str) -> ParamSpec | None:
    """Запись по имени поля Settings (или env-имени для env-only)."""
    return REGISTRY.get(settings_field)


def get_by_pg_key(pg_key: str) -> ParamSpec | None:
    """Запись по ключу bot_settings (dotted {category}.{snake})."""
    return _BY_PG_KEY.get(pg_key)


# ── SELF-DIAG-01 (`SD1-D2-23`): регистрация и аудит sensitivity ──────

def register_param(spec: ParamSpec,
                   *, registry: dict[str, ParamSpec] | None = None,
                   replace: bool = False) -> ParamSpec:
    """Регистрация НОВОГО параметра/провайдера в каталоге.

    ТЗ §9.1: для нового провайдера метаданные sensitivity обязательны при
    регистрации. Поэтому:
      * без явного `sensitivity` запись не регистрируется —
        `ParamSensitivityRequired`;
      * объявленный тип обязан совпадать с классом записи (ключи/промпты не
        могут быть объявлены несекретными) — иначе `ParamSensitivityError`;
      * тихого `secret=False` у нового провайдера не существует: не указал
        тип — ошибка, а не «по умолчанию несекретно».

    Существующие записи каталога строятся легаси-путём `_build_registry`
    (тип выводится и фиксируется в самой записи с пометкой источника),
    значения сохранённых настроек не затрагиваются.

    Регистрация в живой `REGISTRY` обновляет и индекс `get_by_pg_key`; правила
    вкладок/групп (`GROUPS`, `TAB_RULES`) для новой записи не выводятся —
    это отдельная работа UI-волны, а не часть контракта чувствительности.
    """
    if not isinstance(spec, ParamSpec):
        raise TypeError("spec must be ParamSpec")
    declared = str(spec.sensitivity or "").strip()
    if not declared:
        raise ParamSensitivityRequired(
            "sensitivity is required at registration: "
            f"{spec.pg_key} (ожидается одно из {SENSITIVITY_VALUES})")
    if declared not in SENSITIVITY_VALUES:
        raise ParamSensitivityError(
            f"unknown sensitivity {declared!r} for {spec.pg_key}")
    expected = derived_sensitivity(spec.category, spec.secret)
    if declared != expected:
        raise ParamSensitivityError(
            f"sensitivity {declared!r} contradicts catalog class "
            f"{expected!r} for {spec.pg_key}")
    if not spec.sensitivity_source:
        spec = dataclasses.replace(
            spec, sensitivity_source=SENSITIVITY_SOURCE_DECLARED)
    target = REGISTRY if registry is None else registry
    name = spec.settings_field or spec.env_name or spec.pg_key
    if name in target and not replace:
        raise ValueError(f"duplicate catalog entry: {name}")
    target[name] = spec
    if target is REGISTRY:
        _BY_PG_KEY[spec.pg_key] = spec
    return spec


def audit_sensitivity(registry: dict[str, ParamSpec] | None = None) -> list[str]:
    """Проблемы метаданных sensitivity; пустой список — каталог согласован."""
    problems: list[str] = []
    for name, spec in (registry if registry is not None else REGISTRY).items():
        resolved = spec.resolved_sensitivity
        if resolved not in SENSITIVITY_VALUES:
            problems.append(f"{name}: unknown sensitivity {resolved!r}")
        expected = derived_sensitivity(spec.category, spec.secret)
        if resolved != expected:
            problems.append(
                f"{name}: {resolved!r} contradicts catalog class {expected!r}")
        if spec.secret and resolved != SENSITIVITY_SECRET:
            problems.append(f"{name}: secret flag without SECRET_VALUE")
        if not str(spec.sensitivity or ""):
            problems.append(f"{name}: sensitivity not recorded")
    return problems


def secret_setting_specs() -> tuple[ParamSpec, ...]:
    """Записи, чьи значения защищены как секрет (без повторов ключей)."""
    seen: set[str] = set()
    specs: list[ParamSpec] = []
    for spec in REGISTRY.values():
        if spec.resolved_sensitivity != SENSITIVITY_SECRET:
            continue
        if spec.pg_key in seen:
            continue
        seen.add(spec.pg_key)
        specs.append(spec)
    return tuple(sorted(specs, key=lambda item: item.pg_key))


_SENSITIVITY_PROBLEMS: list[str] = audit_sensitivity()
if _SENSITIVITY_PROBLEMS:
    # Fail-fast: противоречивые метаданные каталога — ошибка сборки, а не
    # «надеемся, что новый провайдер случайно не окажется несекретным».
    raise ParamSensitivityError(
        "catalog sensitivity audit failed: " + "; ".join(_SENSITIVITY_PROBLEMS))


_GROUPS_BY_ID: dict[str, GroupSpec] = {g.id: g for g in GROUPS}
_GROUPS_BY_CATEGORY: dict[str, list[GroupSpec]] = {}
for _g in GROUPS:
    _GROUPS_BY_CATEGORY.setdefault(_g.category, []).append(_g)
for _lst in _GROUPS_BY_CATEGORY.values():
    _lst.sort(key=lambda g: g.order)


def get_group(group_id: str) -> GroupSpec | None:
    """84.24.1: группа по id (None — нет такой группы)."""
    return _GROUPS_BY_ID.get(group_id)


def groups_by_category(category: str) -> list[GroupSpec]:
    """84.24.1: группы категории, отсортированные по order."""
    return list(_GROUPS_BY_CATEGORY.get(category, []))


def group_order(group_id: str) -> int:
    """84.24.1: order группы (для сортировки items; неизвестная — 999)."""
    g = _GROUPS_BY_ID.get(group_id)
    return g.order if g else 999


# ── Эпик 04.09.2026 (3.5.1, FR-25/FR-27): маппинг вкладок админки ───────────
# Бэк-контракт для фронта (TABS) и теста-аудита «каждая группа ровно на одной
# конфиг-вкладке». Правило: (категория, выбор групп) где выбор —
#   None                     → вся категория;
#   frozenset({группы})      → ровно перечисленные группы;
#   ("except", frozenset)    → вся категория, кроме перечисленных групп.
# Конфиг-вкладки покрывают ВСЕ группы категорий models/keys/prompts/limits/
# flags/reactions ровно один раз (не-конфиг вкладки «Доступы»/«Статус»/
# «Как это работает» здесь не участвуют).
# ── Раунд 10.6 (T-1201/T-1208): config-вкладки ────────────────────────────
# 11 «Модули» (mod_*) + LLM Провайдеры + Промпты + Память +
# Имена + Участники и отношения + Лор чата + Функции PERMsoc.
# EVOL-031: вкладка «Умный кэш» удалена (было 19 config-вкладок → 18).
TAB_MOD_SUMMARY = "mod_summary"
TAB_MOD_DIRECT = "mod_direct"
TAB_MOD_FACTCHECK = "mod_factcheck"
TAB_MOD_SEARCH = "mod_search"
TAB_MOD_TRANSCRIBE = "mod_transcribe"
TAB_MOD_VIDEO_SUMMARY = "mod_video_summary"
TAB_MOD_MEDIA_DOWNLOAD = "mod_media_download"
TAB_MOD_WEB = "mod_web"
TAB_MOD_CHECKUP = "mod_checkup"
TAB_MOD_SLEEP = "mod_sleep"
TAB_MOD_NOSTALGIA = "mod_nostalgia"
# F3 (10.19, ADR-1019-3 D1): отдельный раздел «Бюджеты» в «Модулях» —
# оба контура (ключ чата + фон) и лимит контекста; безлимит — тумблером.
TAB_MOD_BUDGETS = "mod_budgets"
# F5 (10.24, ADR-1024-9 D1): отдельный пункт «Модули» — «Генерация изображений».
# Группа flags_module_images ПЕРЕНОСИТСЯ сюда из TAB_MOD_DIRECT (без новых
# групп/ключей); провайдер (models_images/keys_images) остаётся в llm_providers.
TAB_MOD_IMAGES = "mod_images"
# MCA-19 (10.43, ADR-1028-19 D16): вкладка модуля «Распознавание изображений»
# (nav «Модули»); подключение (models_vision/keys_vision) — «один дом» в
# llm_providers (прецедент models_images/keys_images).
TAB_MOD_VISION = "mod_vision"
# ASAP 7 (F3, §3.2): вкладка модуля «Инициатива» (nav «Модули») — master
# flags.initiative_enabled + группы flags_intent/limits_intent; env-kill-switches
# K1–K4 остаются аварийными (AND-гейт, effective = env AND product).
TAB_MOD_INITIATIVE = "mod_initiative"
# QRNG P4 (17.11.2026, arch D4/§9 поручения): отдельная config-вкладка
# «Случайность» (nav «Модули»). Перенос — НЕ копия: keys_random уходит из
# llm_providers, memory_random — из mod_sleep; TAB_RULES 22→23 (прямое
# разрешение владельца §9, supersession правила «без роста» только для этой
# страницы). Новых GROUPS/ParamSpec нет — те же существующие группы.
TAB_MOD_RANDOM = "mod_random"
TAB_LLM_PROVIDERS = "llm_providers"
TAB_PROMPTS = "prompts"
TAB_MEMORY_RAG = "memory_rag"
# EVOL-031: TAB_SMART_CACHE («Умный кэш») удалён вместе с Exact Match Cache.
TAB_PEOPLE_NAMES = "people_names"
TAB_RELATIONS = "relations"
TAB_CHAT_LORE = "chat_lore"
# Ре-дизайн 10.2, BUG-3 (spec §10 A): штатная вкладка «Функции PERMsoc».
TAB_PERMSOC = "permsoc"

CONFIG_TAB_TITLES: dict[str, str] = {
    TAB_MOD_SUMMARY: "Саммаризация",
    TAB_MOD_DIRECT: "Прямые ответы",
    TAB_MOD_FACTCHECK: "Фактчек",
    TAB_MOD_SEARCH: "Поиск",
    TAB_MOD_TRANSCRIBE: "Транскрипт голосовых и видео",
    TAB_MOD_VIDEO_SUMMARY: "Выжимка видео",
    TAB_MOD_MEDIA_DOWNLOAD: "Скачивание медиа",
    TAB_MOD_WEB: "Веб-страницы",
    TAB_MOD_CHECKUP: "Диагностика",
    TAB_MOD_SLEEP: "Сон",
    TAB_MOD_NOSTALGIA: "Ностальгия",
    TAB_MOD_BUDGETS: "Бюджеты",
    TAB_MOD_IMAGES: "Генерация изображений",
    TAB_MOD_VISION: "Распознавание изображений",
    TAB_MOD_INITIATIVE: "Инициатива",
    TAB_MOD_RANDOM: "Случайность",
    TAB_LLM_PROVIDERS: "LLM Провайдеры",
    TAB_PROMPTS: "Промпты",
    TAB_MEMORY_RAG: "Память",
    TAB_PEOPLE_NAMES: "Имена",
    TAB_RELATIONS: "Участники и отношения",
    TAB_CHAT_LORE: "Лор чата",
    TAB_PERMSOC: "PERMsoc",
}

# ── F6 (T-1752, ADR-1018-6 D1): nav-разметка «Матрицы ролей» ─────────────────
# Фактические navbar-разделы мини-аппа, несущие настройки каталога
# (web/app.js::TABS[].menu / NAV_ITEMS). Это Python-метаданные, НЕ ParamSpec/
# GroupSpec → счётчики каталога (REGISTRY/GROUPS/TAB_RULES) НЕ растут.
NAV_MODULES = "modules"
NAV_AI = "ai"
# F1 (ADR-1025-1 D1/D2): «Память» выделена в отдельный nav-раздел из «ИИ».
NAV_MEMORY = "memory"
NAV_PERMSOC = "permsoc"

NAV_TITLES: dict[str, str] = {
    NAV_MODULES: "Модули",
    NAV_AI: "ИИ",
    NAV_MEMORY: "Память",
    NAV_PERMSOC: "PERMsoc",
}

NAV_ORDER: tuple[str, ...] = (NAV_MODULES, NAV_AI, NAV_MEMORY, NAV_PERMSOC)

# tab_id → nav (исчерпывающе, все 23 config-вкладки TAB_RULES). Паритет с
# фактической картой мини-аппа (web/app.js): 14 mod_* → Модули, 4 «ИИ» → ИИ,
# 3 «Память» → Память, permsoc → PERMsoc. `#/access` и `#/ai/persona` — НЕ
# per-param секции матрицы (нет ParamSpec; ADR-1018-6 D5).
# MCA-19 (10.43): +mod_vision → Модули (22-я вкладка, ADR-1028-19 D16).
# QRNG P4 (17.11.2026, arch D4): +mod_random → Модули (23-я вкладка).
TAB_NAV: dict[str, str] = {
    TAB_MOD_SUMMARY: NAV_MODULES,
    TAB_MOD_DIRECT: NAV_MODULES,
    TAB_MOD_FACTCHECK: NAV_MODULES,
    TAB_MOD_SEARCH: NAV_MODULES,
    TAB_MOD_TRANSCRIBE: NAV_MODULES,
    TAB_MOD_VIDEO_SUMMARY: NAV_MODULES,
    TAB_MOD_MEDIA_DOWNLOAD: NAV_MODULES,
    TAB_MOD_WEB: NAV_MODULES,
    TAB_MOD_CHECKUP: NAV_MODULES,
    TAB_MOD_SLEEP: NAV_MODULES,
    TAB_MOD_NOSTALGIA: NAV_MODULES,
    TAB_MOD_BUDGETS: NAV_MODULES,
    TAB_MOD_IMAGES: NAV_MODULES,
    TAB_MOD_VISION: NAV_MODULES,
    TAB_MOD_INITIATIVE: NAV_MODULES,
    TAB_MOD_RANDOM: NAV_MODULES,
    TAB_LLM_PROVIDERS: NAV_AI,
    TAB_PROMPTS: NAV_AI,
    TAB_PEOPLE_NAMES: NAV_AI,
    TAB_MEMORY_RAG: NAV_MEMORY,
    TAB_RELATIONS: NAV_MEMORY,
    TAB_CHAT_LORE: NAV_MEMORY,
    TAB_PERMSOC: NAV_PERMSOC,
}


def tab_nav(tab_id: str | None) -> str | None:
    """F6 (D1): nav-раздел мини-аппа для config-вкладки (None — неизвестно)."""
    return TAB_NAV.get(tab_id) if tab_id else None


TAB_RULES: tuple[tuple[str, tuple[tuple[str, object], ...]], ...] = (
    # ── 11 модулей (spec §4.2) ─────────────────────────────────────────────
    (TAB_MOD_SUMMARY, (
        # ASAP-2 round1027 (§13, ADR-1027-10 D11): правило правится IN-PLACE
        # (TAB_RULES 21 без роста) — в mod_summary добавлены workspace-секции
        # Hybrid (flags/limits/models + keys-слоты в группе models_...) и
        # Legacy (flags/limits). Общие ключи (throttle/timezone/паузы/окно)
        # остаются в нейтральных группах вне двух секций.
        (CATEGORY_FLAGS,
         frozenset({"flags_module_summary", "flags_summary",
                    "flags_summary_hybrid",
                    "flags_summary_legacy"})),
        (CATEGORY_LIMITS, frozenset({"limits_summary",
                                     "limits_summary_hybrid",
                                     "limits_summary_legacy"})),
        (CATEGORY_MODELS, frozenset({"models_summary_hybrid"})),
        (CATEGORY_KEYS, frozenset({"models_summary_hybrid"})),
        (CATEGORY_REACTIONS, frozenset({"reactions_summary"})),
    )),
    (TAB_MOD_DIRECT, (
        # ASAP 7 (F2, §1.6/§19): секция «L1 Planner» — flags/limits/models
        # (+keys-слоты в группе models_direct_l1). In-place (TAB_RULES 23
        # без роста; прецедент mod_summary).
        (CATEGORY_FLAGS,
         frozenset({"flags_module_direct", "flags_chat_behavior",
                    "flags_decision_making", "flags_direct_l1"})),
        (CATEGORY_LIMITS, frozenset({
            "limits_chat", "limits_chat_behavior", "limits_chat_budgets",
            "limits_temperature", "limits_direct_l1"})),
        (CATEGORY_MODELS, frozenset({"models_direct_l1"})),
        (CATEGORY_KEYS, frozenset({"models_direct_l1"})),
        (CATEGORY_REACTIONS, frozenset({"reactions_chat"})),
    )),
    (TAB_MOD_FACTCHECK, (
        (CATEGORY_FLAGS, frozenset({"flags_module_factcheck",
                                    # EVOL §5 (W5, review-fix B1): группа
                                    # подачи ответа/стиля фактчека — IN-PLACE
                                    # (TAB_RULES 22 без роста, прецедент
                                    # mod_sleep/temporal_factcheck).
                                    "flags_factcheck_delivery"})),
        (CATEGORY_LIMITS, frozenset({"limits_factcheck"})),
        # Раунд 10.44 (MCA-20, ADR-1028-20 D13/§7.2): группа «Временной
        # фактчек» — IN-PLACE (TAB_RULES 22 без роста; прецедент mod_sleep).
        (CATEGORY_TEMPORAL, frozenset({"temporal_factcheck"})),
    )),
    (TAB_MOD_SEARCH, (
        (CATEGORY_FLAGS, frozenset({"flags_module_search",
                                    # LP-12-B (§12.6): секция социальных
                                    # источников — IN-PLACE (TAB_RULES без
                                    # роста), рядом с мастером поиска.
                                    "flags_social_sources"})),
        (CATEGORY_LIMITS, frozenset({"limits_search"})),
        # WEB-SEARCH-QUALITY-01 ownership: search provider keys belong to the
        # Search module only (moved from Models/Providers).
        (CATEGORY_KEYS, frozenset({"keys_search"})),
    )),
    (TAB_MOD_TRANSCRIBE, (
        (CATEGORY_FLAGS, frozenset({"flags_module_transcribe"})),
        (CATEGORY_LIMITS, frozenset({"limits_transcribe"})),
    )),
    (TAB_MOD_VIDEO_SUMMARY, (
        (CATEGORY_FLAGS, frozenset({"flags_module_video_summary"})),
        (CATEGORY_LIMITS, frozenset({
            "limits_video_summary", "limits_youtube",
            "limits_youtube_proxy"})),
        (CATEGORY_KEYS, frozenset({"keys_youtube"})),
    )),
    (TAB_MOD_MEDIA_DOWNLOAD, (
        (CATEGORY_FLAGS, frozenset({"flags_module_media_download"})),
        (CATEGORY_LIMITS, frozenset({"limits_media_download"})),
    )),
    (TAB_MOD_WEB, (
        (CATEGORY_FLAGS, frozenset({"flags_module_web"})),
        (CATEGORY_LIMITS, frozenset({"limits_web"})),
    )),
    (TAB_MOD_CHECKUP, (
        (CATEGORY_FLAGS, frozenset({"flags_service", "flags_throttle"})),
        (CATEGORY_LIMITS, frozenset({
            "limits_checkup", "limits_service"})),
    )),
    (TAB_MOD_SLEEP, (
        (CATEGORY_MEMORY, frozenset({"memory_dream"})),
        # QRNG P4 (17.11.2026, arch D4/§9): группа «Случайность» (memory_random)
        # ПЕРЕНЕСЕНА на отдельную вкладку mod_random — на «Сне» её больше нет
        # (перенос, не копия).
    )),
    (TAB_MOD_NOSTALGIA, (
        (CATEGORY_MEMORY, frozenset({"memory_nostalgia"})),
        # QND-NONDET: квантовое расписание/вероятность ностальгии — на ТОЙ ЖЕ
        # вкладке (in-place; новых вкладок нет).
        (CATEGORY_LIMITS, frozenset({"limits_qnd_nostalgia"})),
    )),
    # F3 (10.19, ADR-1019-3 D1): «Бюджеты» — оба контура + лимит контекста.
    # F21 (10.24, ADR-1024-22 D1): +master-группа флагов на ТОЙ ЖЕ вкладке
    # (новых вкладок/карточек нет — tma-menu-freeze не затрагивается).
    (TAB_MOD_BUDGETS, (
        (CATEGORY_FLAGS, frozenset({"flags_module_budgets"})),
        (CATEGORY_LIMITS, frozenset({
            "limits_chat_key", "limits_chat_context", "limits_worker"})),
    )),
    # F5 (10.24, ADR-1024-9 D1): «Генерация изображений» — главный тумблер
    # модуля (group flags_module_images перенесена из mod_direct; провайдер
    # models_images/keys_images остаётся «одним домом» в llm_providers).
    # A5 (10.26, ADR-1026-17 D9): + секция «Лимиты» (§27): «Дневной лимит
    # изображений» без дублирования настройки в независимых формах (§50).
    (TAB_MOD_IMAGES, (
        (CATEGORY_FLAGS, frozenset({"flags_module_images"})),
        (CATEGORY_LIMITS, frozenset({"limits_images"})),
    )),
    # MCA-19 (10.43, ADR-1028-19 D16): «Распознавание изображений» — главный
    # тумблер модуля + секция лимитов; подключение (models_vision/keys_vision)
    # остаётся «одним домом» в llm_providers (прецедент mod_images/images).
    (TAB_MOD_VISION, (
        (CATEGORY_FLAGS, frozenset({"flags_module_vision",
                                    "flags_vision_media_types"})),
        (CATEGORY_LIMITS, frozenset({"limits_vision"})),
    )),
    # ASAP 7 (F3, §3.2): «Инициатива» — master + 3 подрубильника (flags_intent)
    # и 5 лимитов (limits_intent); env K1–K4 — аварийные (AND-гейт).
    (TAB_MOD_INITIATIVE, (
        (CATEGORY_FLAGS, frozenset({"flags_intent"})),
        (CATEGORY_LIMITS, frozenset({"limits_intent", "limits_qnd"})),
    )),
    # QRNG P4 (arch D4/§9 поручения): отдельная config-вкладка «Случайность».
    # Источники — существующие группы: memory_random (селектор P3, применения,
    # вероятности) и keys_random (ANU-ключ/технические поля). Оба «дома»
    # перенесены сюда (llm_providers/mod_sleep их больше не содержат).
    (TAB_MOD_RANDOM, (
        (CATEGORY_MEMORY, frozenset({"memory_random"})),
        (CATEGORY_KEYS, frozenset({"keys_random"})),
    )),
    # ── Настройки AI (7 подразделов) ───────────────────────────────────────
    # A8: keys_youtube → М6. SELF-DIAG-01 D1: checkup-only Better Stack
    # группы удалены целиком (мёртвые ключи не остаются в каталоге).
    (TAB_LLM_PROVIDERS, (
        (CATEGORY_MODELS, frozenset({
            "models_main", "models_fallback", "models_embeddings",
            "models_llm_timeouts", "models_llm_guard",
             "models_extra_providers", "models_video_summary",
             "models_service", "models_images",
            # MCA-19 (10.43, ADR-1028-19 D5): модель распознавания
            # изображений — «один дом» с провайдерами.
            "models_vision"})),
        (CATEGORY_KEYS, frozenset({
            "keys_llm", "keys_groq", "keys_openrouter",
            "keys_media", "keys_images",
            # QRNG P4 (17.11.2026, arch D4/§9): «Случайность: подключение ANU»
            # ПЕРЕНЕСЕНА на отдельную вкладку mod_random (перенос, не копия).
            # MCA-19 (10.43, ADR-1028-19 D5): ключ модели распознавания.
            "keys_vision"})),
    )),
    (TAB_PROMPTS, (
        (CATEGORY_PROMPTS, None),
        # Раунд 10.24 (F7/ADR-1024-3 D1): лимит анти-клише — рядом с карточкой
        # монитора (data-block="anticliche-monitor") на вкладке «Промпты».
        (CATEGORY_LIMITS, frozenset({"limits_anticliche"})),
    )),
    # A3/D3: RAG-ключи в «Память» (limits_rag).
    (TAB_MEMORY_RAG, (
        (CATEGORY_LIMITS, frozenset({
            "limits_memory", "limits_graph", "limits_rag"})),
        (CATEGORY_FLAGS, frozenset({"flags_memory"})),
        (CATEGORY_MEMORY, frozenset({"memory_infinite"})),
        # Раунд 10.39 (MCA-16, ADR-1028-15 D8/D9, ТЗ §25.7): «Опыт и уроки»
        # (memory_experience) — на ТОЙ ЖЕ вкладке «Память» (правило in-place,
        # TAB_RULES 21 без роста).
        (CATEGORY_MEMORY, frozenset({"memory_experience"})),
        (CATEGORY_REACTIONS, frozenset({"reactions_memory"})),
        # ASAP 7 (F4, §3.2): подмодуль «Истории и эпизоды» (flags_stories) —
        # на ТОЙ ЖЕ вкладке «Память» (правило in-place, TAB_RULES без роста).
        (CATEGORY_FLAGS, frozenset({"flags_stories"})),
    )),
    # EVOL-031: правило вкладки TAB_SMART_CACHE (limits_smart_cache /
    # flags_smart_cache) удалено вместе с Exact Match Cache.
    (TAB_PEOPLE_NAMES, (
        (CATEGORY_LIMITS, frozenset({"limits_user_aliases"})),
    )),
    (TAB_RELATIONS, (
        (CATEGORY_LIMITS, frozenset({"limits_relations"})),
        (CATEGORY_FLAGS, frozenset({"flags_relations"})),
    )),
    (TAB_CHAT_LORE, (
        (CATEGORY_LIMITS, frozenset({"limits_lore"})),
        (CATEGORY_FLAGS, frozenset({"flags_lore"})),
    )),
    # Ре-дизайн 10.2/10.6: «Функции PERMsoc» — персоны/модули-реакции +
    # рубильники + лимиты персон/медиа.
    (TAB_PERMSOC, (
        (CATEGORY_REACTIONS, frozenset({
            "reactions_admin", "reactions_deadpage",
            "reactions_slavik", "reactions_alan", "reactions_kostik",
            "reactions_war", "reactions_common", "reactions_goodmorning",
            "reactions_mimic", "reactions_olya",
            "reactions_word_reactions", "reactions_permsoc"})),
        (CATEGORY_FLAGS, frozenset({
            "flags_permsoc", "flags_media", "flags_permsoc_behavior",
            # ASAP 7 (F4, §3.2): подмодуль «Характер» (flags_character,
            # Advanced) — на вкладке PERMsoc, «один дом» с поведением персон
            # (правило in-place, TAB_RULES без роста).
            "flags_character"})),
        (CATEGORY_LIMITS, frozenset({
            "limits_alan", "limits_kostik", "limits_media_permsoc",
            "limits_mimic", "limits_deadpage"})),
    )),
)

_TAB_BY_GROUP: dict[str, str] = {}


def _resolve_tab_groups(category: str, rule: object) -> frozenset[str]:
    """Группы категории по правилу (None / frozenset / ("except", set))."""
    all_groups = frozenset(g.id for g in _GROUPS_BY_CATEGORY.get(category, ()))
    if rule is None:
        return all_groups
    if isinstance(rule, frozenset):
        return rule & all_groups
    kind, excluded = rule
    if kind == "except":
        return all_groups - excluded
    return all_groups


for _tab_id, _tab_rules in TAB_RULES:
    for _category, _rule in _tab_rules:
        for _gid in _resolve_tab_groups(_category, _rule):
            _prev = _TAB_BY_GROUP.get(_gid)
            if _prev is not None and _prev != _tab_id:
                raise ValueError(
                    f"duplicate tab assignment for group {_gid}: {_prev} vs {_tab_id}")
            _TAB_BY_GROUP[_gid] = _tab_id


def tab_group_ids(tab_id: str) -> frozenset[str]:
    """3.5.1: группы, рендерящиеся на конфиг-вкладке (для аудита/фронта)."""
    return frozenset(gid for gid, tab in _TAB_BY_GROUP.items() if tab == tab_id)


def group_tab(group_id: str) -> str | None:
    """3.5.1: вкладка группы (None — группа не конфиг-вкладки)."""
    return _TAB_BY_GROUP.get(group_id)


def config_tab_sources(tab_id: str) -> list[tuple[str, object]]:
    """3.5.1: правила-источники вкладки (категория, выбор групп) — для фронта."""
    for _tid, rules in TAB_RULES:
        if _tid == tab_id:
            return list(rules)
    return []


def known_sections() -> set[str]:
    """Секции-идентификаторы для валидации/дерева прав (категории + access
    + chat_lore — раунд 7, chat-lore-management-v2 §3.8/Q6)."""
    return set(CATEGORIES) | {"access", "chat_lore"}


def known_param_keys() -> set[str]:
    """Полные ключи для params-группы (все migratable + pg-only ключи)."""
    return {s.pg_key for s in REGISTRY.values() if s.category is not None}


def known_secret_keys() -> set[str]:
    """Полные ключи категории keys (для валидации keys-группы)."""
    return {s.pg_key for s in REGISTRY.values() if s.category == CATEGORY_KEYS}


def normalize_value(pg_key: str, value):
    """ХОТФИКС (прод-инцидент 86b3d3a): нормализация значения bot_settings по
    типу каталога. asyncpg отдаёт jsonb как СТРОКУ (json-кодек не
    зарегистрирован) — без каста '10' (str) ломает арифметику/сравнения
    (TypeError '<=' str/int в handlers/alan.py). Неизвестные каталогу ключи —
    as-is, никогда не падаем."""
    if value is None:
        return None
    spec = get_by_pg_key(pg_key)
    if spec is None:
        return value
    try:
        return _cast_to_type(spec, value)
    except Exception:
        logger.warning("[catalog] нормализация не удалась | key=%s | type=%s",
                       pg_key, spec.type, exc_info=True)
        return value


#: UR-24.4: pg-ключ со строгой валидацией значения ПОВЕРХ типа каталога.
#: Канонический пояс чата: непустой мусор блокируется НА СОХРАНЕНИИ, чтобы
#: невалидная зона не проваливалась молча на следующий слой канонической
#: цепочки ChatClock ("" — наследование, валидно).
_TZ_STRICT_PG_KEY = "limits.chat_timezone"

#: QRNG P3 (arch D4/D5): селектор провайдера. Новые записи принимают ТОЛЬКО
#: канонические id реестра; снятые/неизвестные id (Lizaonair-класс) → 422, а
#: уже сохранённое такое значение не действует и не перезаписывается.
_QRNG_PRIMARY_PG_KEY = "random.primary_provider"
_QRNG_ORDER_PG_KEY = "random.fallback_order"


def _provider_registry_ids() -> tuple[str, ...]:
    """Канонические id провайдеров — без импорт-цикла на module load."""
    from services import mca_random_source as random_source
    return tuple(random_source.PROVIDER_IDS)


def validate_value_rule(pg_key: str, value) -> str | None:
    """Правило валидации значения сверх типа каталога (путь СОХРАНЕНИЯ).

    Возвращает текст ошибки или None. ``limits.chat_timezone``: непустая
    строка, не резолвящаяся через ``zoneinfo.ZoneInfo`` → отказ. QRNG P3:
    ``random.primary_provider`` — только действующий id реестра;
    ``random.fallback_order`` — JSON-список только действующих id, без
    дублей, не длиннее реестра. Остальные ключи — без правил (None)."""
    if value is None:
        return None
    if pg_key == _TZ_STRICT_PG_KEY:
        text = str(value).strip()
        if not text:
            return None                 # "" = наследование, не зона
        try:
            import zoneinfo
            zoneinfo.ZoneInfo(text)
        except Exception:
            return (f"{_TZ_STRICT_PG_KEY}: неизвестный IANA-часовой пояс "
                    f"{text!r} — укажите корректный идентификатор zoneinfo "
                    f"(например Europe/Berlin) или оставьте пустым для "
                    f"наследования")
        return None
    if pg_key == _QRNG_PRIMARY_PG_KEY:
        ids = _provider_registry_ids()
        text = str(value).strip()
        if not text:
            return None                 # "" = заводской default
        if text not in ids:
            return (f"{_QRNG_PRIMARY_PG_KEY}: неизвестный провайдер {text!r} "
                    f"— допустимы только действующие id: {', '.join(ids)}")
        return None
    if pg_key == _QRNG_ORDER_PG_KEY:
        items = value
        if isinstance(items, str):
            try:
                items = json.loads(items)
            except ValueError:
                return (f"{_QRNG_ORDER_PG_KEY}: ожидается JSON-список "
                        f"провайдеров")
        if not isinstance(items, (list, tuple)):
            return (f"{_QRNG_ORDER_PG_KEY}: ожидается JSON-список "
                    f"провайдеров")
        ids = _provider_registry_ids()
        seen: list[str] = []
        for item in items:
            if not isinstance(item, str) or item not in ids:
                return (f"{_QRNG_ORDER_PG_KEY}: недопустимый провайдер "
                        f"{item!r} — допустимы только действующие id: "
                        f"{', '.join(ids)}")
            if item in seen:
                return (f"{_QRNG_ORDER_PG_KEY}: провайдер {item!r} указан "
                        f"дважды")
            seen.append(item)
        if len(seen) > len(ids):
            return f"{_QRNG_ORDER_PG_KEY}: слишком длинный список"
        return None
    return None


def _cast_to_type(spec: ParamSpec, value):
    """Каст значения к типу каталога (строгий, с защитой от мусора)."""
    if spec.type == "int":
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str):
            s = value.strip()
            if s.lstrip("-").isdigit():
                return int(s)
            try:
                f = float(s)
                return int(f) if f.is_integer() else value
            except ValueError:
                return value
        return value
    if spec.type == "float":
        if isinstance(value, bool):
            return float(value)
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value.strip())
            except ValueError:
                return value
        return value
    if spec.type == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            s = value.strip().strip('"\'').lower()
            if s in ("true", "1", "yes", "on"):
                return True
            if s in ("false", "0", "no", "off", ""):
                return False
            return value
        return value
    if spec.type == "json":
        if isinstance(value, str):
            try:
                return json.loads(value)
            except ValueError:
                logger.warning("[catalog] json-значение не парсится (оставлено "
                               "как есть) | key=%s", spec.pg_key)
                return value
        if isinstance(value, (tuple, set)):
            return list(value)   # единообразие с coerce_catalog_value (pg_db)
        return value
    if spec.type == "str":
        # ПРОД-ИНЦИДЕНТ (A, defense-in-depth): jsonb-значение может прийти
        # строкой JSON-текста В КАВЫЧКАХ ('"https://apinet.cloud/v1"').
        # Если распаковка даёт str — возвращаем её (ключи/URL без кавычек).
        if isinstance(value, str):
            s = value.strip()
            if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
                try:
                    inner = json.loads(s)
                    if isinstance(inner, str):
                        return inner
                except ValueError:
                    pass
        return value
    return value


def iter_migratable() -> list[ParamSpec]:
    """Записи для экспорта в bot_settings (категория задана; prompts/content —
    PG-only, без settings-источника — миграцией НЕ экспортируются, их сидит
    ConfigCache)."""
    return [
        s for s in REGISTRY.values()
        if s.category is not None and s.settings_field is not None
    ]


def iter_pg_only() -> list[ParamSpec]:
    """PG-only ключи без settings/env источника (prompts/content)."""
    return [
        s for s in REGISTRY.values()
        if s.category is not None and s.settings_field is None
    ]


def by_category(category: str | None) -> list[ParamSpec]:
    return [s for s in REGISTRY.values() if s.category == category]


# ── SOUL-1 (W1): экспозиция реестра речевых инструкций (read-only) ──────────
# Новых ParamSpec/GROUPS здесь НЕ добавляется: каталог — источник ключей и
# прав, а реестр (``services.prompt_registry``) — источник смысла/потребителей.
# Совмещённый вид нужен UI «Речь и характер» (W6) и правам по ключу.
# Обоснование «почему не через каталог»: добавление ключей меняет committed
# артефакты ``plans/docs/param-registry-round1025.*`` (генератор F8), то есть
# требует перегенерации в том же diff — это делает владелец UI-слайса (W6).

def speech_registry_view() -> list[dict]:
    """Реестр речевых инструкций, объединённый со спекой каталога.

    Возвращает список словарей: блок реестра + поля каталога (``pg_key``,
    ``title_ru``, ``group``, ``per_chat``, ``hidden``) там, где ключ есть.
    Fail-open: реестр недоступен → пустой список (каталог не падает).
    """
    try:
        from services import prompt_registry as pr
    except Exception:          # pragma: no cover — реестр необязателен
        logger.warning("[param_catalog] prompt_registry недоступен",
                       exc_info=True)
        return []
    rows: list[dict] = []
    for row in pr.registry_view():
        pg_key = row.get("pg_key") or ""
        spec = REGISTRY.get(pg_key) if pg_key else None
        rows.append({
            **row,
            "catalog_key": bool(spec),
            "title_ru": spec.title_ru if spec else "",
            "group": spec.group if spec else "",
            "per_chat": spec.per_chat if spec else False,
            "hidden": spec.hidden if spec else False,
        })
    return rows


def unmanaged_speech_blocks() -> list[dict]:
    """Речевые блоки реестра БЕЗ ключа каталога (UI-редактор ещё недоступен).

    Требование SOUL-AMD.3.2: «никаких речевых инструкций, видимых лишь в
    Python или SQL» — такие блоки обязаны быть видны как минимум здесь,
    с владельцем-слайсом, который добавит ключ/редактор.
    """
    return [row for row in speech_registry_view()
            if row.get("speech") and not row.get("catalog_key")]


def settings_field_coverage() -> tuple[set[str], set[str]]:
    """(не покрытые поля Settings, лишние записи) — для юнит-теста полноты."""
    covered = {s.settings_field for s in REGISTRY.values() if s.settings_field}
    missing = set(_SETTINGS_FIELDS) - covered
    extra = covered - set(_SETTINGS_FIELDS)
    return missing, extra


if __name__ == "__main__":  # pragma: no cover — диагностика при разработке
    missing, extra = settings_field_coverage()
    logger.info("catalog entries=%d | settings fields=%d | missing=%s | extra=%s",
                len(REGISTRY), len(_SETTINGS_FIELDS), sorted(missing), sorted(extra))
    for spec in sorted(REGISTRY.values(), key=lambda s: (s.category or "", s.pg_key)):
        logger.info("%s | %s | %s | secret=%s", spec.pg_key, spec.category,
                    spec.type, spec.secret)
