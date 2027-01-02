"""Epic 85 (84.4) — ConfigCache: in-memory кэш bot_settings/ролей/админов.

Контракт 84.4:
  * init() — retry-loop + WARNING при недоступности PG (R6: бот жив,
    SQLite-функциональность не блокируется); грузит bot_settings →
    dict[key, JSON]; кэширует роли/админов; на ПУСТОЙ bot_settings
    самозасевает дефолты (84.12.3 belt-and-suspenders, через pg_db);
    сидит content.info_how_it_works из info_text.md (84.13.2, T-638).
  * get(key, default) — sync-чтение in-memory словаря (горячие точки).
  * set/upsert(key, value, category) — PG-апсерт + память под asyncio.Lock.
  * upsert/remove_admin, upsert/delete_role — операции RBAC (POST /api/admins|
    /api/roles): PG + reload кэша; без PG → ConfigCacheUnavailableError.
  * get_all() / get_permissions(role_name) / get_role(telegram_id) / reload().

Потокобезопасность: asyncio.Lock на запись; чтение — без блокировок
(атомарная замена словаря). Без POSTGRES_DSN/PG — деградация: кэш живёт
в памяти (set без БД), бот работает на settings-дефолтах (R1).
"""
import asyncio
import datetime
import json
import logging

from config.settings import settings
from services.info_service import (
    DEFAULT_INFO_TEXT as _DEFAULT_INFO_TEXT,
    GUIDE_KEY as _GUIDE_KEY,
    GUIDE_SEED_FILE as _GUIDE_SEED_FILE,
    INFO_CANON_VERSION as _INFO_CANON_VERSION,
    KNOWN_GUIDE_SNAPSHOTS as _KNOWN_GUIDE_SNAPSHOTS,
    KNOWN_INFO_SNAPSHOTS as _KNOWN_INFO_SNAPSHOTS,
    guide_version_for as _guide_version_for,
    normalize_canon as _normalize_canon,
)
from services import acl_audit
from services.chat_keys import GLOBAL_AUDIT_CHAT_ID
from services.param_catalog import normalize_value
from services.permissions import Permissions
from services.pg_db import PgDatabase

logger = logging.getLogger(__name__)

_INIT_RETRY_ATTEMPTS = 3
_INIT_RETRY_DELAY = 2.0

_INFO_KEY = "content.info_how_it_works"

# D13 (asap5-final-fixes, T-5262, 14A.0): санкционированные secret-группы,
# незаданные секреты которых ДОПОЛНЯЮТ /api/config синтетическими
# catalog-only items (configured=false). Список в коде — расширение группы
# только санкционированной правкой (R17: plaintext не существует).
_SYNTHETIC_SECRET_GROUPS = frozenset({"keys_random"})

# B07.2 (ASAP 8 v6.3): Settings-backed категории, отсутствующие ключи
# которых дополняются синтетикой с каталоговым дефолтом Settings (то же
# значение, что runtime использует через hot.get(key, Settings)).
# Расширение категории — только с добавлением её в pg_db.SEED_CATEGORIES.
_SETTINGS_BACKED_SYNTH_CATEGORIES = frozenset({"temporal"})

# FC-06C (P0-FACTCHECK §6.3, 28.10.2026): настройки кеша готовых Fact-check
# вердиктов удалены из каталога (ParamSpec снят) — сохранённые PG-значения
# (сид round 10.44, ON CONFLICT DO NOTHING) должны игнорироваться БЕЗОПАСНО
# при обновлении: читателей у ключей нет (W1 удалил кеш), строка БД не
# трогается (откат каталога обратим), POST /api/config отвергает ключ
# (422 «неизвестный ключ») — новые строки не появляются. /api/config не
# отдаёт их → в админке нет мёртвых тумблеров (§6.3).
_REMOVED_SETTING_KEYS: frozenset[str] = frozenset((
    "temporal.freshness_current_ttl_hours",
    "temporal.freshness_historical_ttl_hours",
))

# D08 (asap8-v6, Wave A1): честные дефолты PG-only bool-ключей каталога
# (settings_field/env_name = None) для синтетики get_all(). Значения —
# ЗЕРКАЛО рантайм-резолверов, не выдумка:
#   * flags.direct_l1_* — services/direct_l1.py (direct_l1_enabled /
#     l1_fallback_enabled: hot.get(key, True));
#   * flags.summary_* — env ClassVar контуров Summary (config/settings.py)
#     через getattr-резолвы summary_generator/summary_l1_clusterizer;
#   * flags.chat_silent_ack_enabled — env DIRECT_SILENT_ACK_ENABLED
#     (direct_chat_service.silent_ack_enabled);
#   * memory.random_enabled — module_registry.PRODUCT_DEFAULTS (F5 §5.3);
#   * memory.random_uses_* — fail-open True (MCA-10b, worker_settings).
# Контракт-тест (tests/test_asap8_v6_wa1_config_cache.py) требует покрытия
# ВСЕХ PG-only bool каталога: новый ключ без записи здесь = RED (осознанное
# решение о дефолте, не молчаливый null в UI).
_PG_ONLY_BOOL_DEFAULTS: dict[str, bool] = {
    "flags.direct_l1_enabled": True,
    "flags.direct_l1_fallback_enabled": True,
    "flags.summary_hybrid_l2_enabled": bool(getattr(
        settings, "SUMMARY_HYBRID_L2_ENABLED", True)),
    "flags.summary_hybrid_l1_repair_enabled": bool(getattr(
        settings, "SUMMARY_L1_REPAIR_ENABLED", True)),
    "flags.summary_hybrid_l1_retry_enabled": bool(getattr(
        settings, "SUMMARY_L1_RETRY_ENABLED", True)),
    "flags.summary_legacy_fallback_enabled": bool(getattr(
        settings, "SUMMARY_LEGACY_FALLBACK_ENABLED", True)),
    "flags.chat_silent_ack_enabled": bool(getattr(
        settings, "DIRECT_SILENT_ACK_ENABLED", True)),
    "memory.random_enabled": True,
    "memory.random_uses_archive_sample": True,
    "memory.random_uses_association_pair": True,
    "memory.random_uses_belief_review": True,
    "memory.random_uses_conversation_variant": True,
    "memory.random_uses_memory_recall": True,
    "memory.random_uses_ui_visualization": True,
    # QRNG P3 (arch D4): ось «автоматический запасной порядок» — заводской
    # дефолт ON (зеркало services.mca_random_source.
    # DEFAULT_PROVIDER_FALLBACK_ENABLED). PRNG-ось этим ключом НЕ управляется.
    "random.fallback_enabled": True,
    # EVOL §5 (W5, 31.10.2026, review-fix B1): раздел «Критический разнос»
    # внутри включённого фактчека — default ON (зеркало
    # `factcheck_service.critique_section_default`).
    "flags.factcheck_critique_section_enabled": True,
    # EPIC-MEMORY-COGNITIVE-02 / MEMORY-07 (C-6 §5.2): ось сообществ —
    # заводской дефолт ON (готовая функция включена при первом выкате;
    # «выключено по умолчанию» не может быть постоянным состоянием).
    # OFF остаётся рабочим путём: явный выбор владельца (global/override
    # чата) или аварийный env `MCA_MEMORY_COMMUNITIES_ENABLED=off`.
    "flags.memory_communities_enabled": True,
    # EPIC-MEMORY-COGNITIVE-02 / MEM-08-S3 (C-4 §4.10): ось единого поиска по
    # памяти — заводской дефолт ON (готовая функция включается при первом
    # выкате; «выключено по умолчанию» не может быть постоянным состоянием).
    # OFF остаётся рабочим путём: явный выбор владельца (global/override
    # чата) или аварийный env `MCA_MEMORY_SEARCH_ENABLED=off` → поле `search`
    # в карте отсутствует, UI возвращается к прежнему toolbar.
    "flags.memory_search_enabled": True,
    # LP-12-B (§12.2/§12.6, PET_PROJECT): готовый публичный источник dvach
    # включается заводским дефолтом при первом выкате. Мастер остаётся
    # существующим `flags.search_enabled`; явный выбор владельца/чата важнее.
    "flags.social_sources_enabled": True,
    "flags.social_source_dvach_enabled": True,
    # EPIC-SHOP-01 (F2 shop enablement): товарные тумблеры магазина —
    # PG-only bool без Settings-поля. Зеркало runtime-дефолта
    # `shop_catalog._read_bool(..., default=True)`: отсутствие ключа =
    # товар включён, но цена при этом остаётся «не задана» (не 0).
    "shop.products.personality.enabled": True,
    "shop.products.task.enabled": True,
    "shop.products.moderation.enabled": True,
    "shop.products.personality_vote.enabled": True,
    "shop.products.avatar.enabled": True,
    "shop.products.image_generation.enabled": True,
    # SHOP-CONFIG-SIMPLIFICATION-01: payment-mode layer defaults.  The global
    # mode keeps per-service prices; a service defaults to its configured
    # (paid) pricing.  Saved tariffs are never rewritten by these switches.
    "shop.payment_mode": "services",
    "shop.products.personality.payment_mode": "paid",
    "shop.products.task.payment_mode": "paid",
    "shop.products.moderation.payment_mode": "paid",
    "shop.products.personality_vote.payment_mode": "paid",
    "shop.products.avatar.payment_mode": "paid",
    "shop.products.image_generation.payment_mode": "paid",
    # IMAGE-STARS-CREDITS-20261107: заводские продуктовые значения пакета
    # генераций. Это не «неявное списание»: цена/размер видны в витрине и
    # меняются владельцем без деплоя. 0 XTR — явный бесплатный пакет.
    "billing.image_paid_pack_size": 3,
    "billing.image_stars_enabled": True,
    "billing.image_resume_pending_request": True,
    "limits.image_free_per_user_per_chat_daily": 1,
    # SHOP-AUCTION-01 (PET_PROJECT): the ready feature ships enabled. These are
    # the factory defaults only; an explicit owner value always wins. No cap
    # on price or number of outbids is introduced.
    "shop.auction.enabled": True,
    "shop.auction.factor_millis": 2000,
    "shop.auction.products": ["personality", "avatar"],
}


def _read_guide_canon() -> str:
    """F9 10.23 (ADR-1023-9): чтение код-канона гайда из seed-файла
    (`plans/docs/intelligence_user_guide.md`). OSError → '' (fail-open: не
    трогаем прод, если канон недоступен)."""
    try:
        with open(_GUIDE_SEED_FILE, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        logger.warning("[config_cache] guide canon read failed | file=%s",
                       _GUIDE_SEED_FILE, exc_info=True)
        return ""


def _iso(value) -> str | None:
    """datetime/iso-строка → ISO-строка (None при отсутствии)."""
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _coerce_json(value):
    """ПРОД-ИНЦИДЕНТ (B): jsonb-колонка может прийти СТРОКОЙ JSON-текста
    ('{"wildcard": true}') — распаковать; мусор → {} (не падаем)."""
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            logger.warning("[config_cache] permissions-jsonb не распакован "
                           "(оставлен {}) | raw=%r", value[:120])
            return {}
        if isinstance(parsed, dict):
            return parsed
        return {}
    if isinstance(value, dict):
        return value
    return {}


def _coerce_bool(value) -> bool:
    """jsonb-bool строкой ('false') → bool; защита от bool('false')==True."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes", "on")
    return bool(value)


def _deleted_count(result: str | None) -> bool:
    """F17: строгий разбор command-tag «DELETE n» (никакого split()[-1])."""
    parts = (result or "").split()
    return bool(
        len(parts) == 2 and parts[0].upper() == "DELETE"
        and parts[1].isdigit() and int(parts[1]) > 0
    )


class ConfigCacheUnavailableError(RuntimeError):
    """Операция требует PostgreSQL, но он недоступен (R6 → 503 на уровне API)."""


# F0.1 (ADR-1025-2 D-409-3): единый upsert-стейтмент settings (set/set_many).
_UPSERT_SETTING_SQL = """
INSERT INTO bot_settings (key, value, category)
VALUES ($1, $2, $3)
ON CONFLICT (key) DO UPDATE
SET value = EXCLUDED.value, category = EXCLUDED.category,
    updated_at = now()
"""


def _prompt_guard(key: str, new_value, current_value) -> None:
    """Рантайм-страж обхода журнала версий (EPIC-PROMPT-VERSIONING-UX-01 §5.3).

    Значение блока реестра — это текст промпта: он обязан сохраняться единым
    слоем ``prompt_release_policy.write_prompt_values`` (ревизия + событие
    активации в одной транзакции). Запись без журнального токена отклоняется
    исключением ``PromptJournalBypass``, и значение НЕ пишется.

    Импорт ленивый: ``prompt_release_policy`` тянет реестр промптов, а
    ``config_cache`` используется и там, где промпты не участвуют.
    """
    from services import prompt_release_policy as _policy
    _policy.assert_prompt_write_allowed(pg_key=str(key), scope="global",
                                        chat_id=None, current=current_value,
                                        new=new_value)


class ConfigCache:
    """Единый in-memory кэш конфигурации поверх PostgreSQL (asyncpg)."""

    def __init__(self, dsn: str | None = None,
                 pg: PgDatabase | None = None,
                 retry_attempts: int = _INIT_RETRY_ATTEMPTS,
                 retry_delay: float = _INIT_RETRY_DELAY):
        self._pg = pg or PgDatabase(dsn=dsn)
        self._retry_attempts = max(1, retry_attempts)
        self._retry_delay = retry_delay
        self._lock = asyncio.Lock()
        self._settings: dict[str, object] = {}
        self._settings_updated_at: dict[str, str | None] = {}
        self._loaded_at: str | None = None          # 84.18.8: время загрузки RAM из PG
        self._roles: dict[str, dict] = {}          # role_name → {permissions, is_custom}
        self._permissions: dict[str, Permissions] = {}
        self._admins: dict[int, str] = {}          # telegram_id → role_name
        self._admins_full: dict[int, dict] = {}    # + added_by/created_at (F7)
        self._pg_available = False
        self._initialized = False

    @property
    def pg_available(self) -> bool:
        return self._pg_available

    @property
    def pg(self) -> PgDatabase:
        """PgDatabase (heartbeat/status — uptime_events)."""
        return self._pg

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    @property
    def loaded_at(self) -> str | None:
        """84.18.8: ISO-время последней загрузки RAM из PG (None — PG down)."""
        return self._loaded_at

    async def init(self) -> None:
        """Загрузка при старте (R6: PG down → WARNING, бот НЕ блокируется)."""
        if self._initialized:
            return
        for attempt in range(1, self._retry_attempts + 1):
            try:
                await self._pg.connect()
                await self._pg.init()          # DDL + сиды + стартовый bot_settings
                await self._load_all()
                self._pg_available = True
                await self._seed_info_key()    # 84.13.2 (T-638): сид из info_text.md
                await self._seed_intelligence_guide()   # 10.14 (F6): сид гайда
                await self._migrate_intelligence_guide_r1023()  # 10.23 (F9)
                await self._migrate_info_how_it_works_v1015()  # 10.15 (F7)
                self._initialized = True
                logger.info("[config_cache] initialized: settings=%d roles=%d "
                            "admins=%d", len(self._settings), len(self._roles),
                            len(self._admins))
                return
            except Exception:
                logger.warning(
                    "[config_cache] PG недоступен (попытка %d/%d) — бот "
                    "работает на settings-дефолтах (R6)",
                    attempt, self._retry_attempts, exc_info=True)
                await asyncio.sleep(self._retry_delay)
        self._initialized = True
        logger.warning("[config_cache] init завершён БЕЗ PostgreSQL: "
                       "in-memory только")

    async def _load_all(self) -> None:
        """Полная перезагрузка из PG (подключает пул pg)."""
        pool = self._pg.pool
        if pool is None:
            return
        async with pool.acquire() as conn:
            settings_rows = await conn.fetch(
                "SELECT key, value, category, updated_at FROM bot_settings")
            role_rows = await conn.fetch(
                "SELECT role_name, permissions, is_custom, role_type "
                "FROM bot_roles")
            admin_rows = await conn.fetch(
                "SELECT telegram_id, role_name, added_by, created_at "
                "FROM bot_admins")
        settings_map = {
            r["key"]: normalize_value(r["key"], r["value"])
            for r in settings_rows
        }
        settings_updated = {
            r["key"]: _iso(r.get("updated_at")) for r in settings_rows}
        roles_map = {}
        for r in role_rows:
            perms = _coerce_json(r["permissions"])   # B: jsonb строкой → объект
            roles_map[r["role_name"]] = {
                "permissions": perms,
                "is_custom": _coerce_bool(r["is_custom"]),
                # Раунд 10 (F-7 §2.1): роль-тип встроенных ролей (NULL=custom).
                "role_type": r.get("role_type"),
            }
        admins_map = {r["telegram_id"]: r["role_name"] for r in admin_rows}
        admins_full = {
            r["telegram_id"]: {
                "telegram_id": r["telegram_id"],
                "role_name": r["role_name"],
                "added_by": r.get("added_by"),
                "created_at": _iso(r.get("created_at")),
            }
            for r in admin_rows
        }
        async with self._lock:
            self._settings = settings_map
            self._settings_updated_at = settings_updated
            self._loaded_at = datetime.datetime.now(
                datetime.timezone.utc).isoformat()   # 84.18.8
            self._roles = roles_map
            self._admins = admins_map
            self._admins_full = admins_full
            self._permissions = {
                name: Permissions.from_dict(role["permissions"])
                for name, role in roles_map.items()
            }

    async def _seed_info_key(self) -> None:
        """84.13.2: ключа content.info_how_it_works нет → сид из info_text.md
        (текущее содержимое, которое видят пользователи) → PG. Файл-фолбек
        остаётся в InfoService (PG down)."""
        if _INFO_KEY in self._settings:
            return
        try:
            with open(settings.INFO_TEXT_FILE, encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            logger.warning("[config_cache] info seed skipped: файл не читается",
                           exc_info=True)
            return
        if not text.strip():
            return
        value = {
            "html": text,
            "canon_version": _INFO_CANON_VERSION,
            # Ревью-итер.1 (High F2): маркер одноразовой доставки канона —
            # защищает последующие ручные правки от force-overwrite.
            "canon_delivered_version": _INFO_CANON_VERSION,
            "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "updated_by": settings.ADMIN_USER_ID,
        }
        await self.set(_INFO_KEY, value, "content")
        logger.info("[config_cache] seeded %s | chars=%d | updated_by=%s",
                    _INFO_KEY, len(text), value["updated_by"])

    async def _migrate_info_how_it_works_v1015(self) -> None:
        """F2 10.16 (ADR-1016-3): версионная идемпотентная доставка канона
        «Гайда по фичам» в существующий прод-PG (DML-only, без DDL).

        Отличие от байт-сравнения F7: матч идёт по ``normalize_canon`` (EOL +
        trailing whitespace + strip) — ловит whitespace/CRLF-дрейф прод-значения.

        Правила:
          * текст == канон, версия и маркер актуальны → no-op (идемпотентность ×N);
          * текст == канон, но версия/маркер устарели → досылаем канон
            (добиваем ``canon_version`` + ``canon_delivered_version``);
          * текст ∈ ``KNOWN_INFO_SNAPSHOTS`` (прошлый канон/его дрейф) →
            перезапись текущим каноном + версия/маркер;
          * неизвестный текст и маркер доставки текущей версии НЕ стоит →
            **одноразовая форс-доставка канона** (ревью-итер.1, High): владелец
            разрешил перезапись текущего прод-текста, чтобы гайд гарантированно
            доехал без ручного ``POST /api/info/reset-canon``;
          * неизвестный текст, но доставка уже состоялась → реальная ручная
            правка владельца: НЕ затираем молча (WARNING + drift, лечится
            явным force-reset ``InfoService.reset_canon``).
        """
        current = self._settings.get(_INFO_KEY)
        if not isinstance(current, dict):
            return
        html = current.get("html")
        if not isinstance(html, str) or not html.strip():
            return
        stored_ver = current.get("canon_version")
        delivered_done = (
            current.get("canon_delivered_version") == _INFO_CANON_VERSION)
        norm = _normalize_canon(html)
        canon_norm = _normalize_canon(_DEFAULT_INFO_TEXT)
        if norm == canon_norm:
            if stored_ver == _INFO_CANON_VERSION and delivered_done:
                return                               # уже актуально → no-op
            await self._write_info_canon()           # верный текст → добить маркеры
            logger.info("[config_cache] info canon version fixed | v=%s→%s",
                        stored_ver, _INFO_CANON_VERSION)
            return
        if any(norm == _normalize_canon(s) for s in _KNOWN_INFO_SNAPSHOTS):
            await self._write_info_canon()           # наш прошлый канон → безопасно
            logger.info("[config_cache] info canon migrated | v=%s→%s",
                        stored_ver, _INFO_CANON_VERSION)
            return
        if not delivered_done:
            # ОДНОРАЗОВАЯ форс-доставка (ревью-итер.1 High F2): доставляем
            # канон в прод без ручного reset. Повторно не срабатывает —
            # ``canon_delivered_version`` фиксирует факт доставки.
            # S10.16-2: текущий (неизвестный = ручной) текст бэкапим в
            # prev_html/prev_updated_at — как в InfoService.reset_canon:
            # владелец может откатиться, а не потерять правку безвозвратно.
            await self._write_info_canon(backup_of=current)
            logger.warning(
                "[config_cache] info canon force-delivered (one-time) | v=%s",
                _INFO_CANON_VERSION)
            return
        # неизвестный текст = ручная правка владельца → НЕ затираем молча
        logger.warning(
            "[config_cache] info canon drift — info_how_it_works изменён вручную "
            "| stored_v=%s current_v=%s (доставка через /api/info/reset-canon)",
            stored_ver, _INFO_CANON_VERSION)

    async def _write_info_canon(self, backup_of: dict | None = None) -> None:
        """Запись код-канона в PG + память (общий путь сида/миграции).
        Ревью-итер.1: вместе с каноном ставится ``canon_delivered_version`` —
        маркер одноразовой доставки (защита последующих ручных правок).
        S10.16-2: ``backup_of`` (прежнее значение) → бэкап ``prev_html``/
        ``prev_updated_at`` перед перезаписью (путь force-доставки)."""
        value = {
            "html": _DEFAULT_INFO_TEXT,
            "canon_version": _INFO_CANON_VERSION,
            "canon_delivered_version": _INFO_CANON_VERSION,
            "updated_at": datetime.datetime.now(
                datetime.timezone.utc).isoformat(),
            "updated_by": settings.ADMIN_USER_ID,
        }
        if isinstance(backup_of, dict):
            prev_html = backup_of.get("html")
            if isinstance(prev_html, str):
                value["prev_html"] = prev_html
            prev_updated_at = backup_of.get("updated_at")
            if prev_updated_at:
                value["prev_updated_at"] = prev_updated_at
        await self.set(_INFO_KEY, value, "content")

    async def _seed_intelligence_guide(self) -> None:
        """F6 (10.14, spec §2.2): ключа content.intelligence_guide нет →
        markdown из _GUIDE_SEED_FILE → PG. Ключ есть (в т.ч. правленый
        админом) → НЕ трогаем: ручные правки неприкосновенны."""
        if _GUIDE_KEY in self._settings:
            return
        try:
            with open(_GUIDE_SEED_FILE, encoding="utf-8") as fh:
                markdown = fh.read()
        except OSError:
            logger.warning("[config_cache] guide seed skipped: файл не читается",
                           exc_info=True)
            return
        if not markdown.strip():
            return
        version = _guide_version_for(markdown)
        value = {
            "markdown": markdown,
            "guide_version": version,
            "guide_delivered_version": version,
            "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "updated_by": settings.ADMIN_USER_ID,
        }
        await self.set(_GUIDE_KEY, value, "content")
        logger.info("[config_cache] seeded %s | chars=%d | updated_by=%s",
                    _GUIDE_KEY, len(markdown), value["updated_by"])

    async def _migrate_intelligence_guide_r1023(self) -> None:
        """F9 10.23 (help-ui-v5-round1023, ADR-1023-9): версионная идемпотентная
        доставка канона «Гайда по возможностям» (``content.intelligence_guide``)
        в прод-PG — паттерн ADR-1016-3 (DML-only, без DDL).

        Матч идёт по ``_normalize_canon`` (EOL + trailing whitespace + strip) —
        ловит whitespace/CRLF-дрейф прод-значения.

        Правила:
          * текст == канон, версия и маркер доставки актуальны → no-op;
          * текст == канон, но версия/маркер устарели → досылаем канон;
          * текст ∈ ``KNOWN_GUIDE_SNAPSHOTS`` (прошлый канон/его дрейф) →
            перезапись каноном + ``guide_version``/``guide_delivered_version``;
          * неизвестный текст и маркер доставки текущей версии НЕ стоит →
            **одноразовая форс-доставка** канона с бэкапом ``prev_markdown``/
            ``prev_updated_at`` (гарантия доставки без ручного reset);
          * неизвестный текст, но доставка уже состоялась → ручная правка
            владельца: НЕ затираем молча (WARNING; лечится правкой через UI).
        """
        current = self._settings.get(_GUIDE_KEY)
        if not isinstance(current, dict):
            return
        markdown = current.get("markdown")
        if not isinstance(markdown, str) or not markdown.strip():
            return
        canon = _read_guide_canon()
        if not canon.strip():
            return                                   # канон-файл недоступен — no-op
        # F9 10.23 (review iter2): версия канона — из СОДЕРЖИМОГО файла, а не
        # хардкод константы: при подмене сид-файла на старую версию (откат)
        # маркер честно станет 1, и миграция остаётся идемпотентной.
        canon_ver = _guide_version_for(canon)
        stored_ver = current.get("guide_version")
        delivered_done = (
            current.get("guide_delivered_version") == canon_ver)
        norm = _normalize_canon(markdown)
        canon_norm = _normalize_canon(canon)
        if norm == canon_norm:
            if stored_ver == canon_ver and delivered_done:
                return                               # уже актуально → no-op
            await self._write_guide_canon(canon)     # верный текст → добить маркеры
            logger.info("[config_cache] guide canon version fixed | v=%s→%s",
                        stored_ver, canon_ver)
            return
        if any(norm == _normalize_canon(s) for s in _KNOWN_GUIDE_SNAPSHOTS):
            await self._write_guide_canon(canon)     # наш прошлый канон → безопасно
            logger.info("[config_cache] guide canon migrated | v=%s→%s",
                        stored_ver, canon_ver)
            return
        if not delivered_done:
            await self._write_guide_canon(canon, backup_of=current)
            logger.warning(
                "[config_cache] guide canon force-delivered (one-time) | v=%s",
                canon_ver)
            return
        logger.warning(
            "[config_cache] guide canon drift — intelligence_guide изменён "
            "вручную | stored_v=%s current_v=%s (не затираем; правка через UI)",
            stored_ver, canon_ver)

    async def _write_guide_canon(self, canon: str,
                                 backup_of: dict | None = None) -> None:
        """Запись код-канона гайда в PG + память (общий путь сида/миграции).
        Вместе с каноном ставятся ``guide_version`` и ``guide_delivered_version``
        — маркеры доставки; версия вычисляется по СОДЕРЖИМОМУ
        (`_guide_version_for`: текущий канон → константа, старый слепок → его
        номер). ``backup_of`` (прежнее значение) → бэкап ``prev_markdown``/
        ``prev_updated_at`` перед перезаписью (путь force-доставки)."""
        version = _guide_version_for(canon)
        value = {
            "markdown": canon,
            "guide_version": version,
            "guide_delivered_version": version,
            "updated_at": datetime.datetime.now(
                datetime.timezone.utc).isoformat(),
            "updated_by": settings.ADMIN_USER_ID,
        }
        if isinstance(backup_of, dict):
            prev_markdown = backup_of.get("markdown")
            if isinstance(prev_markdown, str):
                value["prev_markdown"] = prev_markdown
            prev_updated_at = backup_of.get("updated_at")
            if prev_updated_at:
                value["prev_updated_at"] = prev_updated_at
        await self.set(_GUIDE_KEY, value, "content")

    # ── sync-чтение (горячие точки) ────────────────────────────────────────

    def get(self, key: str, default=None):
        """Синхронное чтение значения по ключу bot_settings.

        FC-06C (P0-FACTCHECK §6.3): ключи из `_REMOVED_SETTING_KEYS`
        (настройка удалена из каталога вместе с кешем готовых вердиктов)
        игнорируются безопасно — default, даже если строка в БД осталась."""
        if key in _REMOVED_SETTING_KEYS:
            return default
        return self._settings.get(key, default)

    def get_all(self) -> dict:
        """Снапшот всех bot_settings (копия — не мутировать).

        FC-06C: сохранённые PG-значения удалённых настроек
        (`_REMOVED_SETTING_KEYS`) в снапшот не попадают — админка не
        показывает мёртвые тумблеры (§6.3: «не оставлять переключателей,
        которые ни на что не влияют»); строка БД не трогается.

        D13 (asap5-final-fixes, T-5262, 14A.0 bootstrap paradox): снапшот
        ДОПОЛНЯЕТСЯ синтетическими catalog-only items для НЕзаданных
        ключей санкционированных secret-групп (`keys_random`; список в
        коде). Секреты — пустая строка → `/api/config` маскирует как
        {configured:false}; не-секреты — каталоговый дефолт Settings
        (честное значение, которое рантайм и так использует). plaintext
        не существует, строки в БД НЕ создаёт (деривация на чтении —
        переживает рестарт by construction). Иначе карточка «Случайность:
        подключение ANU» неоткуда рендерится: сид ключей категории keys
        строки не создаёт (pg_db._seed_settings), а items строятся только
        из bot_settings (RCA G5/14A.0).

        D08 (asap8-v6, Wave A1): синтетика обобщена на ВСЕ PG-only ключи
        каталога (ParamSpec без Settings-поля, не hidden). Root cause D08:
        PG-only master `memory.random_enabled` отсутствовал в /api/config
        до первой записи → карточка Random получала null → тумблер модуля
        упирался в «Параметр недоступен» (app.js). Честные дефолты по
        классам и флаг источника (default vs persistent) — в
        `_synthetic_group_items`. Синхронное `get()` читает только
        bot_settings: рантайм-резолверы (hot_config) синтетикой не
        затрагиваются."""
        snapshot = {k: v for k, v in self._settings.items()
                    if k not in _REMOVED_SETTING_KEYS}
        snapshot.update(self._synthetic_group_items())
        return snapshot

    def _synthetic_group_items(self) -> dict:
        """D13/T-5262 + D08 (asap8-v6): catalog-only items незаданных
        ключей каталога (строки БД НЕ создаёт — деривация на чтении).

        Приоритет и классы:
          1) Persistent выигрывает: ключ из bot_settings не синтезируется.
          2) Санкционированные secret-группы (`keys_random`) — прежнее
             поведение D13: секрет → "" (маска configured=false),
             не-секрет с Settings-полем → дефолт Settings.
          3) D08: PG-only ключи (settings_field/env_name = None, не
             hidden) — иначе карточки/тумблеры до первой записи отсутствуют
             в /api/config («Параметр недоступен»). Честный дефолт:
             - code_source → код-канон (прецедент pg_db._seed_settings;
               не резолвится → item не синтезируем);
             - секрет → "" (ANU-прецедент: configured=false placeholder);
             - bool → module_registry.PRODUCT_DEFAULTS, затем
               _PG_ONLY_BOOL_DEFAULTS (зеркало рантайм-резолверов);
               не покрытый таблицей bool НЕ синтезируется (не выдумываем);
             - str → "" («пусто = наследуется/по умолчанию» — семантика
               спецификации слотов);
             - int/float/json → None («не задано владельцем»; effective
               env-дефолт продолжает жить в рантайме).
        Честный флаг источника: синтетический item → get_updated_at(key)
        = None (default); после первой записи — persistent (строка БД)."""
        out: dict = {}
        try:
            from services.param_catalog import REGISTRY
            from services.pg_db import (coerce_catalog_value,
                                        resolve_code_source)
        except Exception:      # pragma: no cover - fail-open (старое поведение)
            return out
        for spec in REGISTRY.values():
            if spec.category is None or spec.hidden:
                continue
            key = spec.pg_key
            if not key or key in self._settings:
                continue
            if spec.settings_field is not None:
                # B07.2 (ASAP 8 v6.3): Settings-backed ключи сидируемых
                # категорий, отсутствующие в bot_settings (историческая БД
                # до добавления категории в SEED_CATEGORIES; напр.
                # temporal.*), честно отдаются каталоговым дефолтом
                # Settings (то же значение, что runtime использует через
                # hot.get(key, Settings)); строки БД НЕ создаёт — персист
                # появляется при первой записи/сиде, деривация на чтении.
                if spec.group not in _SYNTHETIC_SECRET_GROUPS and \
                        spec.category in _SETTINGS_BACKED_SYNTH_CATEGORIES:
                    try:
                        out[key] = coerce_catalog_value(
                            spec, getattr(settings, spec.settings_field))
                    except Exception:  # нет Settings-поля → не синтезируем
                        continue
                    continue
                # Не PG-only: прежнее поведение D13 — синтетика только для
                # санкционированных secret-групп (keys_random).
                if spec.group not in _SYNTHETIC_SECRET_GROUPS:
                    continue
                if spec.secret:
                    out[key] = ""
                    continue
                try:
                    out[key] = coerce_catalog_value(
                        spec, getattr(settings, spec.settings_field))
                except Exception:  # нет Settings-поля → item не синтезируем
                    continue
                continue
            if spec.env_name is not None:
                continue           # env-only (в каталоге сейчас нет)
            # ── D08: PG-only ключи (settings_field/env_name = None) ────────
            if spec.code_source is not None:
                try:
                    out[key] = resolve_code_source(spec.code_source)
                except Exception:  # как в сиде: не резолвится → пропускаем
                    logger.warning(
                        "[config_cache] PG-only code_source не резолвится "
                        "(item не синтезирован) | key=%s | source=%s",
                        key, spec.code_source, exc_info=True)
                continue
            if spec.secret:
                out[key] = ""      # ANU-прецедент: configured=false
                continue
            if spec.type == "bool":
                default: object | None = None
                try:
                    from services.module_registry import PRODUCT_DEFAULTS
                    if key in PRODUCT_DEFAULTS:
                        default = bool(PRODUCT_DEFAULTS[key])
                except Exception:  # pragma: no cover — fail-open
                    default = None
                if default is None:
                    default = _PG_ONLY_BOOL_DEFAULTS.get(key)
                if default is not None:
                    out[key] = default
                continue
            if spec.type == "str":
                out[key] = ""      # «пусто = наследуется/по умолчанию»
                continue
            out[key] = None        # int/float/json: «не задано владельцем»
        return out

    def get_role(self, telegram_id: int) -> str | None:
        return self._admins.get(telegram_id)

    def get_permissions(self, role_name: str) -> Permissions | None:
        """Permissions-объект роли (None — роли нет)."""
        return self._permissions.get(role_name)

    def get_permissions_by_telegram_id(self, telegram_id: int) \
            -> Permissions | None:
        role_name = self._admins.get(telegram_id)
        if role_name is None:
            return None
        return self._permissions.get(role_name)

    def roles(self) -> dict:
        """Снапшот ролей (для API/guard'ов)."""
        return dict(self._roles)

    def admins(self) -> dict:
        """Снапшот админов: telegram_id → role_name."""
        return dict(self._admins)

    def admins_full(self) -> list[dict]:
        """F7: полные карточки админов (telegram_id/role_name/added_by/
        created_at) для GET /api/admins. При деградации — пусто."""
        return sorted(self._admins_full.values(),
                      key=lambda a: a["telegram_id"])

    def get_updated_at(self, key: str) -> str | None:
        """F7: updated_at bot_settings (из PG; in-memory set — None)."""
        return self._settings_updated_at.get(key)

    # ── запись ─────────────────────────────────────────────────────────────

    async def set(self, key: str, value, category: str) -> None:
        """Апсерт bot_settings: СПЕРВА PG, затем in-memory (asyncio.Lock).
        ХОТФИКС: значение нормализуется по типу каталога — единообразие
        при hot-reload (API уже типизирует, но не доверяем форме).

        P0 PERSIST-FIX (аудит B4/B5): порядок «PG → память» (как в set_many)
        — сбой или отсутствиепула НЕ оставляют в памяти значение, которого
        нет в постоянном хранилище: успех = read-after-write, «сохранённое»
        не может быть мнимым. Нет пула → ConfigCacheUnavailableError
        (явная ошибка вместо тихого in-memory успеха).

        EPIC-PROMPT-VERSIONING-UX-01 §5.3: текст промпта, записанный без
        журнального токена (``prompt_release_policy.journal_write_scope``),
        отвергается исключением ``PromptJournalBypass`` — обход журнала
        версий невозможен.
        """
        value = normalize_value(key, value)
        _prompt_guard(key, value, self._settings.get(key))
        async with self._lock:
            pool = self._pg.pool
            if pool is None:
                raise ConfigCacheUnavailableError(
                    "PostgreSQL недоступен (пул отсутствует): '%s' не "
                    "сохранён" % key)
            async with pool.acquire() as conn:
                await conn.execute(_UPSERT_SETTING_SQL, key,
                                   json.dumps(value), category)
            self._settings[key] = value
            self._settings_updated_at.pop(key, None)   # in-memory → null
        logger.info("[config_cache] set | key=%s | category=%s", key, category)

    async def upsert(self, key: str, value, category: str) -> None:
        """Синоним set (контракт T-613)."""
        await self.set(key, value, category)

    async def set_many(self, items: list, *,
                       advisory_lock_key: int | None = None,
                       removed: frozenset[str] | tuple[str, ...] = ()) -> None:
        """F0.1 (ADR-1025-2 D-409-3): атомарная запись ПАКЕТА bot_settings.

        Вся валидация/коэрция сделана вызывающим ДО. Здесь — одна транзакция
        (PG) + согласованное обновление in-memory. Устраняет частичную запись
        глобального пути (`_post_config_global`).

        §5.3 пакет: каждый ключ с изменённым текстом промпта проверяется
        стражем ДО записи — пакет не записывается наполовину.

        ``advisory_lock_key`` (аддитивно): тот же коннект/транзакция берёт
        ``pg_advisory_xact_lock`` перед upsert'ами. Нужен shop-миграции и
        global admin-save, чтобы они не перемежались. Без ключа поведение
        прежнее."""
        normalized = [(k, normalize_value(k, v), c) for (k, v, c) in items]
        for key, value, _category in normalized:
            _prompt_guard(key, value, self._settings.get(key))
        async with self._lock:
            pg_ok = self._pg_available and self._pg.pool is not None
            removed_keys = tuple(str(key) for key in (removed or ()))
            if pg_ok:
                async with self._pg.pool.acquire() as conn:
                    tx = getattr(conn, "transaction", None)
                    if tx is not None:
                        async with tx():
                            if advisory_lock_key is not None:
                                await conn.execute(
                                    "SELECT pg_advisory_xact_lock($1)",
                                    int(advisory_lock_key))
                            for key, value, category in normalized:
                                if key == 'models.llm_base_url':
                                    # Bind pre-existing BYOK rows before the old origin
                                    # disappears. Same transaction as the endpoint change.
                                    from services.chat_keys import recipient_hint
                                    from config.settings import settings
                                    old = self.get(key, settings.LLM_BASE_URL)
                                    await conn.execute(
                                        "UPDATE chat_keys SET key_hint=$1 "
                                        "WHERE key_name='keys.llm_api_key' AND key_hint=''",
                                        recipient_hint(old))
                                await conn.execute(
                                    _UPSERT_SETTING_SQL,
                                    key, json.dumps(value), category)
                            for key in removed_keys:
                                await conn.execute(
                                    "DELETE FROM bot_settings WHERE key = $1",
                                    key)
                    else:
                        for key, value, category in normalized:
                            await conn.execute(
                                _UPSERT_SETTING_SQL,
                                key, json.dumps(value), category)
                        for key in removed_keys:
                            await conn.execute(
                                "DELETE FROM bot_settings WHERE key = $1",
                                key)
            for key, value, _category in normalized:
                self._settings[key] = value
                self._settings_updated_at.pop(key, None)
            for key in removed_keys:
                self._settings.pop(key, None)
                self._settings_updated_at.pop(key, None)
        logger.info("[config_cache] set_many | keys=%d", len(normalized))

    # ── RBAC-операции (POST /api/admins|/api/roles) ────────────────────────

    def _require_pg(self) -> None:
        if not self._pg_available or self._pg.pool is None:
            raise ConfigCacheUnavailableError("PostgreSQL недоступен (R6)")

    @staticmethod
    async def _write_audit(conn, audit: dict | None,
                           changed_by: int | None) -> None:
        """MOD-ACL-UX-01 M4C C3: audit-строка на том же коннекте мутации."""
        if audit is None:
            return
        await acl_audit.insert_access_audit(
            conn, chat_id=GLOBAL_AUDIT_CHAT_ID, changed_by=changed_by,
            event=audit)

    async def upsert_admin(self, telegram_id: int, role_name: str,
                           added_by: int | None, *, audit: dict | None = None,
                           changed_by: int | None = None) -> None:
        """Назначить/сменить роль Telegram ID + reload кэша (84.5).

        C3: при переданном audit — мутация и строка `access` в ОДНОЙ
        транзакции (ошибка audit откатывает мутацию → 503)."""
        self._require_pg()
        async with self._pg.pool.acquire() as conn:
            if audit is None:
                await conn.execute(
                    """
                    INSERT INTO bot_admins (telegram_id, role_name, added_by)
                    VALUES ($1, $2, $3)
                    ON CONFLICT (telegram_id) DO UPDATE
                    SET role_name = EXCLUDED.role_name,
                        added_by = EXCLUDED.added_by
                    """,
                    telegram_id, role_name, added_by,
                )
            else:
                try:
                    async with conn.transaction():
                        await conn.execute(
                            """
                            INSERT INTO bot_admins (telegram_id, role_name,
                                                    added_by)
                            VALUES ($1, $2, $3)
                            ON CONFLICT (telegram_id) DO UPDATE
                            SET role_name = EXCLUDED.role_name,
                                added_by = EXCLUDED.added_by
                            """,
                            telegram_id, role_name, added_by,
                        )
                        await self._write_audit(conn, audit, changed_by)
                except Exception as exc:
                    raise ConfigCacheUnavailableError(
                        "ACL-мутация не применена (audit/БД)") from exc
        await self.reload()
        logger.info("[config_cache] admin upserted: %s → %s (by=%s)",
                    telegram_id, role_name, added_by)

    async def remove_admin(self, telegram_id: int, *, audit: dict | None = None,
                           changed_by: int | None = None) -> bool:
        """Удалить Telegram ID из bot_admins + reload. False — его не было."""
        self._require_pg()
        async with self._pg.pool.acquire() as conn:
            if audit is None:
                result = await conn.execute(
                    "DELETE FROM bot_admins WHERE telegram_id = $1",
                    telegram_id)
            else:
                try:
                    async with conn.transaction():
                        result = await conn.execute(
                            "DELETE FROM bot_admins WHERE telegram_id = $1",
                            telegram_id)
                        await self._write_audit(conn, audit, changed_by)
                except Exception as exc:
                    raise ConfigCacheUnavailableError(
                        "ACL-мутация не применена (audit/БД)") from exc
        removed = _deleted_count(result)
        await self.reload()
        logger.info("[config_cache] admin removed: %s (removed=%s)",
                    telegram_id, removed)
        return removed

    async def upsert_role(self, role_name: str, permissions: dict,
                          is_custom: bool, *, audit: dict | None = None,
                          changed_by: int | None = None) -> None:
        """Создать/обновить роль + reload (84.14.4: правка любых ролей).

        C3: при переданном audit — мутация и строка `access` в ОДНОЙ
        транзакции."""
        self._require_pg()
        async with self._pg.pool.acquire() as conn:
            if audit is None:
                await conn.execute(
                    """
                    INSERT INTO bot_roles (role_name, permissions, is_custom)
                    VALUES ($1, $2, $3)
                    ON CONFLICT (role_name) DO UPDATE
                    SET permissions = EXCLUDED.permissions
                    """,
                    role_name, json.dumps(permissions), is_custom,
                )
            else:
                try:
                    async with conn.transaction():
                        await conn.execute(
                            """
                            INSERT INTO bot_roles (role_name, permissions,
                                                   is_custom)
                            VALUES ($1, $2, $3)
                            ON CONFLICT (role_name) DO UPDATE
                            SET permissions = EXCLUDED.permissions
                            """,
                            role_name, json.dumps(permissions), is_custom,
                        )
                        await self._write_audit(conn, audit, changed_by)
                except Exception as exc:
                    raise ConfigCacheUnavailableError(
                        "ACL-мутация не применена (audit/БД)") from exc
        await self.reload()
        logger.info("[config_cache] role upserted: %s (is_custom=%s)",
                    role_name, is_custom)

    async def delete_role(self, role_name: str, *, audit: dict | None = None,
                          changed_by: int | None = None) -> bool:
        """Удалить роль + reload. False — роли не было.

        OD15/T-1141: перед удалением чистим имя роли из param_permissions
        (view_roles/edit_roles) — не оставляем «висячих» прав.
        C3: при audit `_scrub`+DELETE+audit в одной транзакции."""
        self._require_pg()
        async with self._pg.pool.acquire() as conn:
            if audit is None:
                await self._scrub_param_permissions(conn, role_name)
                result = await conn.execute(
                    "DELETE FROM bot_roles WHERE role_name = $1", role_name)
            else:
                try:
                    async with conn.transaction():
                        await self._scrub_param_permissions(conn, role_name)
                        result = await conn.execute(
                            "DELETE FROM bot_roles WHERE role_name = $1",
                            role_name)
                        await self._write_audit(conn, audit, changed_by)
                except Exception as exc:
                    raise ConfigCacheUnavailableError(
                        "ACL-мутация не применена (audit/БД)") from exc
        removed = _deleted_count(result)
        await self.reload()
        logger.info("[config_cache] role deleted: %s (removed=%s)",
                    role_name, removed)
        return removed

    async def role_usage(self, role_name: str) -> int:
        """Сколько bot_admins назначено на роль (0 = свободна)."""
        self._require_pg()
        async with self._pg.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT count(*) AS n FROM bot_admins WHERE role_name = $1",
                role_name)
        return int(row["n"]) if row else 0

    @staticmethod
    async def _scrub_param_permissions(conn, role_name: str) -> int:
        """OD15: убрать имя роли из view_roles/edit_roles всех
        param_permissions. Возвращает число затронутых ключей."""
        rows = await conn.fetch("SELECT key, value FROM param_permissions")
        touched = 0
        for r in rows:
            val = _coerce_json(r["value"])
            if not isinstance(val, dict):
                continue
            changed = False
            for field in ("view_roles", "edit_roles"):
                arr = val.get(field)
                if isinstance(arr, list) and role_name in arr:
                    val[field] = [x for x in arr if x != role_name]
                    changed = True
            if changed:
                await conn.execute(
                    "UPDATE param_permissions SET value = $2::jsonb, "
                    "updated_at = now() WHERE key = $1",
                    r["key"], json.dumps(val))
                touched += 1
        return touched

    async def rename_role(self, old_name: str, new_name: str, *,
                          audit: dict | None = None,
                          changed_by: int | None = None) -> None:
        """OD15/T-1141: переименование роли + каскад в одной транзакции.

        Копирует роль (вкл. role_type), переводит bot_admins, чистит старое
        имя из param_permissions, удаляет старую строку. Guard'ы
        (superuser/встроенные/занятость) — на уровне API.
        C3: audit — в той же транзакции (fail-closed)."""
        self._require_pg()
        async with self._pg.pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO bot_roles (role_name, permissions, "
                    "is_custom, role_type) "
                    "SELECT $2, permissions, is_custom, role_type "
                    "FROM bot_roles WHERE role_name = $1",
                    old_name, new_name)
                await conn.execute(
                    "UPDATE bot_admins SET role_name = $2 "
                    "WHERE role_name = $1",
                    old_name, new_name)
                await self._scrub_param_permissions(conn, old_name)
                await conn.execute(
                    "DELETE FROM bot_roles WHERE role_name = $1", old_name)
                await self._write_audit(conn, audit, changed_by)
        await self.reload()
        logger.info("[config_cache] role renamed: %s -> %s",
                    old_name, new_name)

    async def reload(self) -> None:
        """Перезагрузка всех таблиц из PG (после POST /api/admins|roles)."""
        if not self._pg_available:
            logger.warning("[config_cache] reload: PG недоступен — no-op")
            return
        await self._load_all()
        logger.info("[config_cache] reloaded: settings=%d roles=%d admins=%d",
                    len(self._settings), len(self._roles), len(self._admins))

    async def close(self) -> None:
        await self._pg.close()
