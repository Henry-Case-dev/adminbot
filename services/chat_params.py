"""Раунд 10 (multi-chat-rbac-byok, F-7 §4) — слой per-chat параметров.

`chat_profiles.chat_params` JSONB (v-1-лейаут):
    {"v": 1,
     "overrides": {"<pg_key>": <значение>},   # per_chat=True ключи
     "gates": {"dream": false, ...},          # F-9/F-10 (booleans)
     "keys": {"allow_global": true},          # мета; секреты — chat_keys
     "perm_overrides": {"<pg_key>": {...}},    # чат-скоуп min-ролей
     "meta": {"updated_by": <id>, "note": ""}}

Резолв (spec §4.5): async get_chat_param → chat_params.overrides (каст по
каталогу!) → hot.get (глобал/дефолт). Прямых обращений к ConfigCache — НЕТ
(hot.get не изменяется — §1.2-8). Кэш — паттерн ChatLoreCache (TTL 120 с +
NOTIFY-инвалидация pg_notify('chat_params_updated')), fail-open {}.

Конфликт-протокол (Q4): ОДИН optimistic-токен на профиль — updated_at
chat_profiles; `expected_updated_at` не совпал → ChatParamsConflict →
409 {code:'conflict', current_updated_at} (прецедент ChatLoreConflict).
"""
import asyncio
from collections.abc import Mapping
import dataclasses
import datetime
import json
import logging
import math
import time

from services import acl_audit
from services.access_errors import AccessStorageUnavailable
from services.param_catalog import get_by_pg_key, normalize_value

logger = logging.getLogger(__name__)

# F-14 (dm-user-settings, spec §1): DM-скоуп = chat_profiles/chat_params с
# chat_id = user.id; группы — отрицательные id, лички — положительные.
def is_dm_scope(chat_id) -> bool:
    """Единственный идентификатор DM-скоупа: положительный chat_id = ЛС."""
    return chat_id is not None and int(chat_id) > 0

_NOTIFY_CHANNEL = "chat_params_updated"
_CACHE_TTL = 120.0
_HISTORY_FIELD = "chat_params"

PROFILE_COLS = (
    "chat_id", "updated_at", "chat_params", "gates_opt_in",
)


class ChatParamsConflict(Exception):
    """Рассинхрон optimistic-метки (0 строк) либо профиля нет вовсе.

    current_updated_at — ISO-строка или None (профиля нет) → API 409.
    conflicting — F0.1 (ADR-1025-2 D4/D-409-4): список реально конфликтующих
    ключей `[{key, your_value, server_value}]` (пусто — конфликт без разницы
    значений, напр. профиля нет).
    """

    def __init__(self, chat_id: int, current_updated_at: str | None,
                 conflicting=None):
        self.chat_id = chat_id
        self.current_updated_at = current_updated_at
        self.conflicting = list(conflicting or [])
        super().__init__(
            f"chat_params conflict: chat_id={chat_id} "
            f"current_updated_at={current_updated_at}")


class ChatParamsResult(dict):
    """F0.1 (ADR-1025-2 D4): результат записи chat_params с признаком
    идемпотентного short-circuit (`revalidated=True`) и актуальной меткой.

    Наследник dict → полная обратная совместимость со всеми вызывающими
    (они читают root как обычный словарь); `revalidated`/`updated_at` —
    аддитивные атрибуты."""

    def __init__(self, mapping, *, revalidated: bool = False,
                 updated_at: str | None = None):
        super().__init__(mapping)
        self.revalidated = revalidated
        self.updated_at = updated_at


class ChatProfileAbsent(Exception):
    """C3: у чата нет строки chat_profiles → API 404 chat_profile_absent."""

    def __init__(self, chat_id: int):
        self.chat_id = chat_id
        super().__init__(f"chat profile absent: chat_id={chat_id}")


class PermOverrideAbsent(Exception):
    """C3: удалять нечего — перекрытия ключа нет (404 override_absent)."""

    def __init__(self, chat_id: int, key: str):
        self.chat_id = chat_id
        self.key = key
        super().__init__(f"perm override absent: chat={chat_id} key={key}")


class OverrideExists(Exception):
    """C3: expect_absent, но перекрытие ключа уже есть (409 override_exists)."""

    def __init__(self, chat_id: int, key: str, current: dict | None,
                 current_updated_at: str | None = None):
        self.chat_id = chat_id
        self.key = key
        self.current = current
        self.current_updated_at = current_updated_at
        super().__init__(f"perm override exists: chat={chat_id} key={key}")


SELECT_PROFILE_SQL = (
    "SELECT chat_id, updated_at, chat_params, gates_opt_in "
    "FROM chat_profiles WHERE chat_id = $1"
)
# C3: та же строка под блокировкой — одна транзакция override+CAS+audit.
SELECT_PROFILE_FOR_UPDATE_SQL = (
    "SELECT chat_id, updated_at, chat_params FROM chat_profiles "
    "WHERE chat_id = $1 FOR UPDATE"
)
UPDATE_PARAMS_LOCKED_SQL = (
    "UPDATE chat_profiles SET chat_params = $2::jsonb, updated_at = now() "
    "WHERE chat_id = $1 AND updated_at = $3::timestamptz RETURNING *"
)
UPDATE_PARAMS_SQL = (
    "UPDATE chat_profiles SET chat_params = $2::jsonb, updated_at = now() "
    "WHERE chat_id = $1 RETURNING *"
)
INSERT_HISTORY_SQL = (
    "INSERT INTO chat_lore_history (chat_id, field, changed_by, old_value, "
    "new_value) VALUES ($1, $2, $3, $4, $5)"
)
NOTIFY_SQL = "SELECT pg_notify('chat_params_updated', $1)"
UPSERT_GATES_OPT_IN_SQL = (
    "UPDATE chat_profiles SET gates_opt_in = true, updated_at = now() "
    "WHERE chat_id = $1"
)
# F-14 (§3.1): ленивое создание профиля скоупа перед ПЕРВОЙ записью —
# паттерн chat_lore_store.py:44-47, идемпотентный (INSERT ON CONFLICT).
INSERT_SCOPE_PROFILE_SQL = (
    "INSERT INTO chat_profiles "
    "(chat_id, auto_enabled, is_active, chat_params, gates_opt_in) "
    "VALUES ($1, $2, $3, $4::jsonb, $5) ON CONFLICT (chat_id) DO NOTHING"
)
# F0.1 (ADR-1025-2 D-409-2): межпроцессная сериализация мутаций профиля —
# PG advisory-lock на chat_id (транзакционный, снимается на commit/rollback).
ADVISORY_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtext($1))"

# F0.1 (ADR-1025-2 D-409-2): in-process сериализация мутаций профиля по
# chat_id (эквивалент для одного воркера; с PG advisory-lock — для многих).
_VALUE_NAMESPACES = ("overrides", "gates", "keys", "perm_overrides")
_chat_write_locks: dict[int, asyncio.Lock] = {}
_chat_write_locks_guard = asyncio.Lock()


async def _chat_write_lock(chat_id: int) -> asyncio.Lock:
    """Лок per-chat для сериализации мутаций профиля (F0.1 D-409-2).

    Soft-cap 1024: при переполнении вытесняем только СВОБОДНЫЕ локи (LRU) —
    удерживаемый лок НИКОГДА не выбрасывается (иначе потерялась бы
    сериализация «в полёте»)."""
    async with _chat_write_locks_guard:
        lock = _chat_write_locks.get(chat_id)
        if lock is None:
            if len(_chat_write_locks) >= 1024:
                for old_id in list(_chat_write_locks.keys()):
                    if len(_chat_write_locks) < 1024:
                        break
                    old = _chat_write_locks.get(old_id)
                    if old is not None and not old.locked():
                        del _chat_write_locks[old_id]
            lock = asyncio.Lock()
            _chat_write_locks[chat_id] = lock
        else:
            # LRU-касание: используемый лок перемещаем в конец словаря.
            _chat_write_locks.pop(chat_id, None)
            _chat_write_locks[chat_id] = lock
    return lock


def _same_value(a, b) -> bool:
    """D-409-1: значения совпадают (числа — c приведением int/float).

    bool сопоставляется только с bool (True ≠ 1), чтобы revalidation не
    «склеивал» разные типы каталога."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if a == b:
        return True
    if (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        return float(a) == float(b)
    return False


def _patch_already_applied(patch: dict, current_root: dict,
                           removed=frozenset()) -> bool:
    """D-409-1: все значения патча (value-namespace) уже на сервере.

    L-1 (ревью): патч БЕЗ value-namespace (например, meta-only) НЕ считается
    «уже применённым» — иначе ложный `revalidated` вместо реального конфликта.

    ``removed`` (MOD-ACL-UX-01 M2 §2.4-3): явный INHERIT снимает запись, то
    есть «уже применено» = ключа НЕТ ни в одном value-namespace. Без этого
    удаление невидимо для short-circuit'а, и снятие override молча
    превращалось в `revalidated` без записи."""
    compared = False
    for ns in _VALUE_NAMESPACES:
        req = patch.get(ns)
        if not isinstance(req, dict) or not req:
            continue
        cur = current_root.get(ns) or {}
        for key, value in req.items():
            compared = True
            if key not in cur or not _same_value(cur[key], value):
                return False
    for key in removed:
        compared = True
        for ns in _VALUE_NAMESPACES:
            if key in (current_root.get(ns) or {}):
                return False
    return compared


def _diff_patch(patch: dict, current_root: dict) -> list[dict]:
    """D-409-4: реально конфликтующие ключи для тела 409 (без секретов —
    chat-scope `keys.*` отклоняется валидацией ДО записи)."""
    out: list[dict] = []
    for ns in _VALUE_NAMESPACES:
        req = patch.get(ns)
        if not isinstance(req, dict):
            continue
        cur = current_root.get(ns) or {}
        for key, value in req.items():
            server = cur.get(key)
            if key not in cur or not _same_value(server, value):
                out.append({"key": key, "your_value": value,
                            "server_value": server})
    return out


def _iso(value) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _parse_ts(value):
    """ISO-строка клиента → datetime для asyncpg-параметра timestamptz."""
    if value is None or not isinstance(value, str):
        return value
    return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))


def _load_chat_params(value) -> dict:
    """JSONB chat_params → dict (мусор/строка → {})."""
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, str):
        try:
            loaded = json.loads(value)
        except ValueError:
            return {}
        return loaded if isinstance(loaded, dict) else {}
    return {}


def _root_with_meta(root: dict) -> dict:
    """Гарантия v-1-лейаута (v/overrides/gates/keys/perm_overrides/meta)."""
    out = {
        "v": 1,
        "overrides": dict(root.get("overrides") or {}),
        "gates": dict(root.get("gates") or {}),
        "keys": dict(root.get("keys") or {}),
        "perm_overrides": dict(root.get("perm_overrides") or {}),
        "meta": dict(root.get("meta") or {}),
    }
    return out


class ChatParamsCache:
    """Per-chat кэш chat_params (паттерн ChatLoreCache, T-774): load-on-
    demand, TTL 120 с, инвалидация по NOTIFY chat_params_updated; fail-open
    {} (PG down → слой пуст, резолв уходит на глобал/дефолт)."""

    def __init__(self, pg=None):
        self._pg = pg
        self._lock = asyncio.Lock()
        self._items: dict[int, tuple[float, dict]] = {}
        self._ttl = _CACHE_TTL

    def set_pg(self, pg) -> None:
        self._pg = pg

    async def invalidate_chat(self, chat_id: int) -> None:
        self._items.pop(chat_id, None)

    def _pool(self):
        pool = getattr(self._pg, "pool", None) if self._pg is not None else None
        return pool

    async def get_chat_params(self, chat_id: int) -> dict:
        """Сырой chat_params чата (root-лейаут) либо {} — fail-open."""
        root, _ = await self.get_chat_params_full(chat_id)
        return root

    async def _load(self, chat_id: int) -> tuple[dict, str | None, bool]:
        """(root, updated_at, ok) — `ok=False` ⇔ chat-слой НЕдоступен
        (нет `ChatParamsPool`/ошибка чтения PG, прогрева нет). Нужен
        fail-closed consumers (F7 retention, D-1): «пустой слой» и
        «нечитаемый слой» — РАЗНЫЕ состояния, их нельзя смешивать."""
        now = time.monotonic()
        if chat_id in self._items:
            ts, root, updated_at = self._items[chat_id]
            if (now - ts) < self._ttl:
                return root, updated_at, True
        pool = self._pool()
        if pool is None:
            return {}, None, False
        root, updated_at = {}, None
        try:
            async with pool.acquire() as conn:
                row = await conn.fetchrow(SELECT_PROFILE_SQL, chat_id)
            if row is not None:
                root = _load_chat_params(row.get("chat_params"))
                updated_at = _iso(row.get("updated_at"))
        except Exception:
            logger.warning(
                "[chat_params] cache load failed — fail-open | chat=%s",
                chat_id, exc_info=True)
            return {}, None, False
        async with self._lock:
            self._items[chat_id] = (time.monotonic(), root, updated_at)
        return root, updated_at, True

    async def get_chat_params_full(self, chat_id: int) -> tuple[dict, str | None]:
        """(root, updated_at профиля) — updated_at из профиля (optimistic-
        метка единого конфликт-протокола spec §4.3)."""
        root, updated_at, _ok = await self._load(chat_id)
        return root, updated_at

    async def get_chat_params_full_checked(self, chat_id: int
                                           ) -> tuple[dict, str | None, bool]:
        """То же, что ``get_chat_params_full``, но сохраняет ``ok``.

        ``ok=False`` ⇔ chat-слой не прочитан (нет пула/ошибка PG). Потребитель
        (shop scope) обязан в этом случае закрыть платные решения, а не
        выдавать пустой override за отсутствие чатовой настройки. Это тот же
        единственный кэш/источник, без второго хранилища.
        """
        return await self._load(chat_id)

    def peek_chat_params(self, chat_id: int) -> dict | None:
        """Синхронный снимок УЖЕ загруженного root (для sync-потребителей).

        Не читает PG и не создаёт второго кэша: возвращает только актуальную
        запись существующего ``ChatParamsCache`` либо ``None``. Нужно для
        фонового vote-notifier, который не может сделать await внутри
        синхронной сборки политики.
        """
        item = self._items.get(int(chat_id))
        if item is None:
            return None
        ts, root, _updated_at = item
        if (time.monotonic() - ts) >= self._ttl:
            return None
        return root

    async def get_chat_params_checked(self, chat_id: int) -> tuple[dict, bool]:
        """(root, ok) — `ok=False` при недоступности chat-слоя. Отличие от
        `get_chat_params` (fail-open {}): позволяет decision-path'ам
        (F7 retention) отличить «override нет» от «слой не читается»."""
        root, _updated_at, ok = await self._load(chat_id)
        return root, ok

    async def get_chat_params_fresh(self, chat_id: int
                                    ) -> tuple[dict, str | None, bool]:
        """(root, updated_at, ok) — чтение ПРОФИЛЯ БЕЗ TTL-кэша.

        Нужно ровно одному сценарию: проверка capability непосредственно
        перед пользовательским side effect (MOD-ACL-UX-01 M2 §2.5). TTL 120 с
        и NOTIFY-инвалидация нормальны для горячего пути, но «уже
        запланированная отправка» обязана увидеть OFF, даже если NOTIFY
        потерялся. Источник тот же (`SELECT_PROFILE_SQL`), второго хранилища
        нет; успешное чтение обновляет кэш (одна копия данных).
        ``ok=False`` ⇔ chat-слой недоступен (нет пула/ошибка PG)."""
        pool = self._pool()
        if pool is None:
            return {}, None, False
        try:
            async with pool.acquire() as conn:
                row = await conn.fetchrow(SELECT_PROFILE_SQL, chat_id)
        except Exception:
            logger.warning(
                "[chat_params] fresh read failed | chat=%s", chat_id,
                exc_info=True)
            return {}, None, False
        root: dict = {}
        updated_at = None
        if row is not None:
            root = _load_chat_params(row.get("chat_params"))
            updated_at = _iso(row.get("updated_at"))
        async with self._lock:
            self._items[int(chat_id)] = (time.monotonic(), root, updated_at)
        return root, updated_at, True


async def invalidate_chat_from_notify(payload) -> None:
    """F7 (T-1764, ADR-1018-7 D6): обработчик payload канала
    `chat_params_updated` — инвалидирует кэш чата. Fail-open: нет кэша/битый
    payload/ошибка → тихо (WARNING), бот жив."""
    cache = _chat_params_cache
    if cache is None or payload in (None, ""):
        return
    try:
        await cache.invalidate_chat(int(payload))
    except Exception:
        logger.warning(
            "[chat_params] notify invalidate failed — fail-open | payload=%s",
            payload, exc_info=True)


async def get_chat_updated_at(chat_id: int) -> str | None:
    """updated_at профиля чата (optimistic-метка; None — нет/недоступен)."""
    cache = _chat_params_cache
    if cache is None:
        return None
    try:
        _, updated_at = await cache.get_chat_params_full(chat_id)
    except Exception:
        return None
    return updated_at


_chat_params_cache = None   # runtime-глобал (DI из bot.py; тесты подменяют)


def set_chat_params_cache(cache: ChatParamsCache | None) -> None:
    global _chat_params_cache
    _chat_params_cache = cache


def get_chat_params_cache() -> ChatParamsCache | None:
    return _chat_params_cache


# ── hot_chat: async-резолв (F-9/F-10-гейты; БЕЗ ConfigCache) ────────────────

async def get_chat_param(chat_id: int, key: str, default=None) -> object:
    """async-резолв: overrides (каст по каталогу) → hot.get → default."""
    from services import hot_config as hot
    cache = _chat_params_cache
    root = {}
    if cache is not None:
        root = await cache.get_chat_params(chat_id)
    return _resolve_from_root(root, key, default)


async def get_chat_param_base(chat_id: int, key: str, default=None) -> object:
    """Base effective value WITHOUT the temporary-override document.

    Used only to describe the value a temporary change will restore to on
    expiry/cancel/condition completion; it does not change resolver priority.
    """
    from services import hot_config as hot
    cache = _chat_params_cache
    root = {}
    if cache is not None:
        root = await cache.get_chat_params(chat_id)
    overrides = (root.get("overrides") or {}) if isinstance(root, Mapping) else {}
    if key in overrides:
        raw_value = overrides.get(key)
    else:
        raw_value = hot.get(key, default)
    try:
        value = normalize_value(key, raw_value)
    except Exception:
        return default
    spec = get_by_pg_key(key)
    if spec is not None:
        if not _cast_type_ok(spec.type, value):
            return hot.get(key, default)
        if (spec.type == "float" and isinstance(value, float)
                and not math.isfinite(value)):
            return hot.get(key, default)
    return value


def _resolve_from_root(root: dict, key: str, default=None) -> object:
    """Спец §4.5: chat_params.overrides (cast!!) → hot.get → default.
    Раунд 10.4 (G-2): после каста — проверка типа + math.isfinite для float
    (мусор/NaN/inf → hot.get-фолбэк; AC-G4; валидные — без изменений).
    SHOP-UNIVERSAL-PARAMS-01: an active temporary override holder takes
    precedence over the permanent override; expiry is evaluated at read time."""
    from services import hot_config as hot
    from services import param_overrides as _po
    try:
        temp = _po.active_holder(root, key)
        if temp is not None:
            value = temp.get("value")
        else:
            overrides = root.get("overrides") or {}
            value = overrides.get(key, hot.get(key, default))
    except Exception:
        logger.warning("[chat_params] resolve failed — global | key=%s", key)
        return hot.get(key, default)
    spec = get_by_pg_key(key)
    if spec is not None:
        try:
            casted = normalize_value(key, value)
            if _cast_type_ok(spec.type, casted) \
                    and not (spec.type == "float" and isinstance(casted, float)
                             and not math.isfinite(casted)):
                return casted
            # мусор/NaN/inf → fallback (hot.get → default)
            return hot.get(key, default)
        except Exception:
            return hot.get(key, default)
    return value
async def get_all_chat_params(chat_id: int, pg=None) -> dict:
    """Полный root-лейаут чата (для GET /api/config X-Chat-Id).

    D-2 (ревью Батча C): при явном `pg` читаем НАПРЯМУЮ из PG
    (`SELECT_PROFILE_SQL`), минуя процесс-глобальный `_chat_params_cache`.
    Нужно CLI-пути (`manage.py apply-chat-overrides`), где кэш не инициализирован —
    иначе merge видит `{}` и `set_chat_params` затирает namespace
    `overrides`/`meta` целевого чата. Без `pg` — прежний путь через кэш
    (web/бот); fail-open `{}`."""
    if pg is not None:
        pool = getattr(pg, "pool", None)
        if pool is None:
            return {}
        try:
            async with pool.acquire() as conn:
                row = await conn.fetchrow(SELECT_PROFILE_SQL, chat_id)
        except Exception:
            logger.warning("[chat_params] pg read failed — fail-open | "
                           "chat=%s", chat_id, exc_info=True)
            return {}
        root = _load_chat_params(row.get("chat_params")) if row else {}
        return _root_with_meta(root)
    cache = _chat_params_cache
    if cache is None:
        return {}
    root = await cache.get_chat_params(chat_id)
    return _root_with_meta(root)


async def read_chat_params_strict(chat_id: int, pg=None
                                  ) -> tuple[dict, str | None, bool]:
    """Строгое read-only чтение профиля чата для preview (без TTL-кэша).

    Возвращает ``(root, updated_at, profile_present)``:
      * ``root`` — сырой root-лейаут `chat_params` (без синтетического meta);
      * ``updated_at`` — ISO оптимистичная метка профиля или None;
      * ``profile_present`` — строка `chat_profiles` существует.
    Пул отсутствует / чтение упало → ``AccessStorageUnavailable`` (503):
    «override нет» и «слой не читается» нельзя смешивать.
    Runtime-кэш (`ChatParamsCache`) намеренно НЕ обновляется: preview не
    создаёт побочного эффекта на горячий путь бота.
    """
    pool = getattr(pg, "pool", None) if pg is not None else None
    if pool is None:
        raise AccessStorageUnavailable(
            "PostgreSQL недоступен (пул отсутствует): chat_profiles не читается")
    try:
        async with pool.acquire() as conn:
            row = await conn.fetchrow(SELECT_PROFILE_SQL, chat_id)
    except Exception as exc:
        raise AccessStorageUnavailable(
            "PostgreSQL недоступен: chat_profiles не читается") from exc
    if row is None:
        return {}, None, False
    return (_load_chat_params(row.get("chat_params")),
            _iso(row.get("updated_at")), True)


async def set_chat_params(chat_id: int, patch: dict, *, changed_by=None,
                          expected_updated_at: str | None = None,
                          pg=None,
                          # История при gates/keys-записи — отдельные fields
                          history_field: str = _HISTORY_FIELD,
                          record_history: bool = True,
                          conn=None,
                          removed=frozenset(),
                          ensure_profile: bool = False,
                          dm: bool = False,
                          explicit_keys=None,
                          ) -> dict:
    """Атомарная запись патча в chat_params (spec §4.3).

    Одна транзакция: UPDATE (optimistic при expected_updated_at) + история
    field='chat_params' (+ NOTIFY). 0 строк → ChatParamsConflict(chat_id,
    current_updated_at). Частичный успех исключён. Возвращает новый root.

    ``conn`` (EPIC-PROMPT-VERSIONING-UX-01 §3.2 п.7): запись идёт на КОННЕКТЕ
    ЖУРНАЛЬНОЙ транзакции — одна транзакция «значение + ревизия + событие».
    Тогда вызывающий владеет commit/rollback, in-process lock и advisory-lock
    сериализует журнал, а инвалидацию чат-кэша делает владелец транзакции
    ПОСЛЕ commit. Поведение по умолчанию (``conn=None``) не меняется.

    ``ensure_profile`` (shop first save in a chat/DM without a profile):
    внутри той же транзакции создаётся канонический профиль (DM defaults for
    ``dm=True``) before the patch, so the first per-chat save is not a
    spurious ``ChatParamsConflict``. An explicit ``expected_updated_at`` still
    requires an existing row and keeps normal 409 semantics.
    """
    from services.chat_lore_store import (
        ChatLorePgUnavailable as _PgUnavailable,
    )
    if conn is not None:
        lock = await _chat_write_lock(chat_id)
        async with lock:
            new_root, revalidated, updated_at_out = await _apply_chat_patch(
                conn, chat_id, patch,
                expected_updated_at=expected_updated_at,
                changed_by=changed_by, history_field=history_field,
                record_history=record_history, removed=removed,
                ensure_profile=ensure_profile, dm=dm,
                explicit_keys=explicit_keys)
        # Кэш инвалидирует владелец транзакции после commit (§3.2 п.9):
        # инвалидация до commit вернула бы читателям незакоммиченное.
        return ChatParamsResult(_root_with_meta(new_root),
                                revalidated=revalidated,
                                updated_at=updated_at_out)
    pool = getattr(pg, "pool", None) if pg is not None else None
    if pool is None:
        raise _PgUnavailable("PostgreSQL недоступен (пул отсутствует)")
    # D-409-2: in-process сериализация мутаций профиля (одна операция = одна
    # мутация). PG advisory-lock ниже — эквивалент для нескольких воркеров.
    lock = await _chat_write_lock(chat_id)
    async with lock:
        revalidated = False
        updated_at_out: str | None = None
        async with pool.acquire() as conn:
            async with conn.transaction():
                try:
                    await conn.execute(ADVISORY_LOCK_SQL, str(chat_id))
                except Exception:
                    # Не-PG двойник/недоступен advisory — остаётся in-process
                    # lock (поведение не хуже прежнего).
                    logger.debug(
                        "[chat_params] advisory lock skipped | chat=%s",
                        chat_id)
                new_root, revalidated, updated_at_out = await _apply_chat_patch(
                    conn, chat_id, patch,
                    expected_updated_at=expected_updated_at,
                    changed_by=changed_by, history_field=history_field,
                    record_history=record_history, removed=removed,
                    ensure_profile=ensure_profile, dm=dm,
                    explicit_keys=explicit_keys)
    cache = _chat_params_cache
    if cache is not None:
        try:
            await cache.invalidate_chat(chat_id)
        except Exception:
            pass
    return ChatParamsResult(_root_with_meta(new_root),
                            revalidated=revalidated,
                            updated_at=updated_at_out)


async def set_perm_override(chat_id: int, key: str, value: dict | None, *,
                            expected_updated_at: str | None = None,
                            expect_absent: bool = False,
                            changed_by: int | None = None,
                            pg=None) -> ChatParamsResult:
    """MOD-ACL-UX-01 M4C C3: атомарный чатовый override матрицы прав.

    ОДНА транзакция: `SELECT … FOR UPDATE` профиля → проверка токена/
    expect_absent → merge только `perm_overrides[key]` → UPDATE (CAS по
    `expected_updated_at`) → NOTIFY → audit `field='access'` (metadata
    только: view/edit роли, без значений/промптов). Ошибка audit откатывает
    всю запись; кэш чата инвалидируется ПОСЛЕ commit.

    ``value=None`` — сброс ключа «в наследование» (PermOverrideAbsent, если
    ключа нет). No-op (та же нормализованная матрица) не двигает updated_at
    и не пишет audit (`revalidated=True`). Другие ключи `perm_overrides`,
    `overrides` (значения), gates и keys не затрагиваются.
    """
    pool = getattr(pg, "pool", None) if pg is not None else None
    if pool is None:
        raise AccessStorageUnavailable(
            "PostgreSQL недоступен (пул отсутствует): override не записан")
    if expect_absent and expected_updated_at is not None:
        raise ValueError("expect_absent и expected_updated_at несовместимы")
    # Ленивый импорт: services.access сам импортирует chat_params на module
    # load; нормализация — одна существующая функция, второго ACL нет.
    from services.access import normalize_permission_override
    lock = await _chat_write_lock(chat_id)
    async with lock:
        async with pool.acquire() as conn:
            async with conn.transaction():
                try:
                    await conn.execute(ADVISORY_LOCK_SQL, str(chat_id))
                except Exception:
                    logger.debug(
                        "[chat_params] advisory lock skipped | chat=%s",
                        chat_id)
                row = await conn.fetchrow(
                    SELECT_PROFILE_FOR_UPDATE_SQL, chat_id)
                if row is None:
                    raise ChatProfileAbsent(chat_id)
                old_root = _root_with_meta(
                    _load_chat_params(row.get("chat_params")))
                overrides = dict(old_root.get("perm_overrides") or {})
                has_key = key in overrides
                current = (normalize_permission_override(overrides[key])
                           if has_key else None)
                if value is None:
                    if not has_key:
                        raise PermOverrideAbsent(chat_id, key)
                    new_overrides = {
                        k: v for k, v in overrides.items() if k != key}
                    normalized = None
                    op = acl_audit.OP_RESET
                else:
                    normalized = normalize_permission_override(value)
                    op = (acl_audit.OP_UPDATE if has_key
                          else acl_audit.OP_CREATE)
                    if expect_absent and has_key:
                        raise OverrideExists(
                            chat_id, key, current,
                            _iso(row.get("updated_at")))
                    if has_key and current == normalized:
                        return ChatParamsResult(
                            {"chat_id": chat_id, "key": key,
                             "view_roles": list(normalized["view_roles"]),
                             "edit_roles": list(normalized["edit_roles"])},
                            revalidated=True,
                            updated_at=_iso(row.get("updated_at")))
                    new_overrides = dict(overrides)
                    new_overrides[key] = normalized
                new_root = _root_with_meta(old_root)
                new_root["perm_overrides"] = new_overrides
                if expected_updated_at is not None:
                    updated = await conn.fetchrow(
                        UPDATE_PARAMS_LOCKED_SQL, chat_id,
                        json.dumps(new_root), expected_updated_at)
                    if updated is None:
                        fresh = await conn.fetchrow(
                            SELECT_PROFILE_FOR_UPDATE_SQL, chat_id)
                        raise ChatParamsConflict(
                            chat_id,
                            _iso(fresh.get("updated_at")) if fresh else None,
                            conflicting=[key])
                else:
                    updated = await conn.fetchrow(
                        UPDATE_PARAMS_SQL, chat_id, json.dumps(new_root))
                    if updated is None:      # pragma: no cover — строка была
                        raise ChatParamsConflict(chat_id, None,
                                                 conflicting=[key])
                event = acl_audit.build_event(
                    entity=acl_audit.ENTITY_PARAM_CHAT, op=op, key=key,
                    before=current, after=normalized)
                await acl_audit.insert_access_audit(
                    conn, chat_id=chat_id, changed_by=changed_by, event=event)
                await conn.execute(NOTIFY_SQL, str(chat_id))
                updated_at_out = _iso(updated.get("updated_at"))
    cache = _chat_params_cache
    if cache is not None:
        try:
            await cache.invalidate_chat(chat_id)
        except Exception:
            pass
    return ChatParamsResult(
        {"chat_id": chat_id, "key": key,
         "view_roles": list((normalized or {}).get("view_roles") or []),
         "edit_roles": list((normalized or {}).get("edit_roles") or [])},
        revalidated=False, updated_at=updated_at_out)


def _assert_prompt_overrides_journaled(chat_id: int, old_root: dict,
                                       new_root: dict) -> None:
    """Страж обхода: изменённый ТЕКСТ промпта в overrides требует журнала.

    Неизменённые ключи (полный набор overrides приходит в каждом патче) и
    правки только документных полей Core (``detail_level``/``enabled``) не
    считаются обходом — значение текста не меняется.
    """
    old_overrides = dict((old_root or {}).get("overrides") or {})
    new_overrides = dict((new_root or {}).get("overrides") or {})
    if old_overrides == new_overrides:
        return
    from services import prompt_release_policy as _policy
    from services import prompt_text as _prompt_text
    for key in sorted(set(old_overrides) | set(new_overrides)):
        if old_overrides.get(key) == new_overrides.get(key):
            continue
        # Тот же ресурс, что чтение: изменение ТЕКСТА промпта в чате решает
        # действующая матрица (`edit_roles`), рядом с journal-стражем. Так
        # «сырого» чатового писателя промпта в обход ACL быть не может.
        _prompt_text.guard_edit(str(key))
        _policy.assert_prompt_write_allowed(
            pg_key=str(key), scope="chat", chat_id=int(chat_id),
            current=old_overrides.get(key), new=new_overrides.get(key))


async def _apply_chat_patch(conn, chat_id: int, patch: dict, *,
                            expected_updated_at: str | None,
                            changed_by, history_field: str,
                            record_history: bool,
                            removed=frozenset(),
                            ensure_profile: bool = False,
                            dm: bool = False,
                            explicit_keys=None,
                            ) -> tuple[dict, bool, str | None]:
    """Тело записи профиля на уже открытом коннекте (транзакция у владельца)."""
    row = await conn.fetchrow(SELECT_PROFILE_SQL, chat_id)
    if row is None and expected_updated_at is not None:
        # A caller that presents an optimistic token is addressing an existing
        # row; an absent row stays a real conflict, not a silent overwrite.
        raise ChatParamsConflict(chat_id, None)
    created_dm_defaults = False
    if row is None and ensure_profile:
        # First per-scope save (shop DM/chat): create the canonical profile in
        # the SAME transaction as the patch. DM keeps the existing heavy-module
        # defaults; a group profile uses the chat-lore default row.
        if dm:
            params = json.dumps(_root_with_meta({
                "gates": dict(_DM_DISABLED_GATES),
                "overrides": dict(_DM_DISABLED_OVERRIDES),
            }))
            await conn.execute(INSERT_SCOPE_PROFILE_SQL, chat_id, False,
                               True, params, False)
            created_dm_defaults = True
        else:
            from services.chat_lore_store import INSERT_DEFAULT_PROFILE
            await conn.execute(INSERT_DEFAULT_PROFILE, chat_id)
        row = await conn.fetchrow(SELECT_PROFILE_SQL, chat_id)
    if row is None:
        raise ChatParamsConflict(chat_id, None)
    old_raw = _load_chat_params(row.get("chat_params"))
    old_root = _root_with_meta(old_raw)
    new_root = _root_with_meta(old_root)
    for ns in ("overrides", "gates", "keys", "perm_overrides",
               "meta"):
        if ns in patch and isinstance(patch[ns], dict):
            if ns == "overrides" and created_dm_defaults:
                # The patch carries the caller's shop keys; the new DM profile
                # already owns the heavy-module OFF defaults. Merge instead of
                # replacing them on this first write.
                merged = dict(old_root.get("overrides") or {})
                merged.update(dict(patch[ns]))
                new_root[ns] = merged
            else:
                new_root[ns] = dict(patch[ns])
    new_root["v"] = patch.get("v", 1)
    # SHOP-UNIVERSAL-PARAMS-01: an explicit base override/gate change by an
    # administrator supersedes only the affected temporary holders; the
    # admin's value then applies immediately and is never reverted by an old
    # task's expiry/cleanup.
    from services import param_overrides as _po
    old_overrides_map = old_root.get("overrides")
    new_overrides_map = new_root.get("overrides")
    if isinstance(old_overrides_map, Mapping) or isinstance(
            new_overrides_map, Mapping):
        replaced = _po.strip_superseded_from_overrides(
            old_overrides_map if isinstance(old_overrides_map, Mapping)
            else {},
            new_overrides_map if isinstance(new_overrides_map, Mapping)
            else {},
            explicit_keys=explicit_keys)
        if isinstance(new_root.get("overrides"), dict):
            new_root["overrides"] = replaced
    _po.strip_superseded_gates(
        old_root.get("gates") if isinstance(old_root.get("gates"), Mapping)
        else {},
        new_root.get("gates") if isinstance(new_root.get("gates"), Mapping)
        else {},
        new_root.get("overrides"), explicit_keys=explicit_keys)
    _assert_prompt_overrides_journaled(chat_id, old_root, new_root)
    revalidated = False
    updated_at_out: str | None = None
    if expected_updated_at is not None:
        sql = UPDATE_PARAMS_LOCKED_SQL
        args = (chat_id, json.dumps(new_root),
                _parse_ts(expected_updated_at))
    else:
        sql = UPDATE_PARAMS_SQL
        args = (chat_id, json.dumps(new_root))
    updated = await conn.fetchrow(sql, *args)
    if updated is None:
        current = await conn.fetchrow(SELECT_PROFILE_SQL, chat_id)
        cur_root = (_root_with_meta(
            _load_chat_params(current.get("chat_params")))
            if current is not None else {})
        if current is not None and _patch_already_applied(
                patch, cur_root, removed):
            # D-409-1 (idempotent short-circuit): токен устарел,
            # но сервер УЖЕ содержит запрошенные значения —
            # операция выполнена, 409 не бросаем.
            revalidated = True
            new_root = cur_root
            updated_at_out = _iso(current.get("updated_at"))
        else:
            raise ChatParamsConflict(
                chat_id,
                _iso(current["updated_at"]) if current else None,
                conflicting=_diff_patch(patch, cur_root))
    else:
        updated_at_out = _iso(updated.get("updated_at"))
        old_json = json.dumps(old_root, ensure_ascii=False,
                              sort_keys=True)
        new_json = json.dumps(new_root, ensure_ascii=False,
                              sort_keys=True)
        if record_history and old_json != new_json:
            await conn.execute(
                INSERT_HISTORY_SQL, chat_id, history_field,
                changed_by, old_json, new_json)
        await conn.execute(NOTIFY_SQL, str(chat_id))
    return new_root, revalidated, updated_at_out


async def set_gates_opt_in(chat_id: int, pg=None) -> None:
    """gates_opt_in=true (F-10 auto_opt_in; история — одна на гейт-запись)."""
    pool = getattr(pg, "pool", None) if pg is not None else None
    if pool is None:
        raise ChatLorePgUnavailable("PostgreSQL недоступен (пул отсутствует)")
    async with pool.acquire() as conn:
        await conn.execute(UPSERT_GATES_OPT_IN_SQL, chat_id)
        # P0 admin-toggle-save (28.10.2026): UPDATE сдвигает
        # chat_profiles.updated_at (optimistic-токен UI), но NOTIFY не
        # посылал — кэши (ChatParamsCache TTL 120 с) отдаляли устаревший
        # токен → мусорный 409 на следующей записи UI. Тот же канал, что
        # set_chat_params; fail-open (не-PG двойники — skip).
        try:
            await conn.execute(NOTIFY_SQL, str(chat_id))
        except Exception:
            logger.debug("[chat_params] gates_opt_in notify skipped",
                         exc_info=True)


# ═══ F-14 (dm-user-settings, spec §3.1/§4.1) — DM-скоуп ══════════════════════

# 10.10 (ADR-1010-1): единый источник «тяжёлые модули OFF» для ЛС —
# и дефолт новых ЛС (ensure_scope_profile), и data-скрипт используют эти
# константы. Групповые дефолты НЕ трогаются.
_DM_DISABLED_GATES = {"dream": False, "nostalgia": False}
_DM_DISABLED_OVERRIDES = {
    "memory.dream_enabled": False,
    "memory.nostalgia_enabled": False,
    "flags.summary_enabled": False,
    "flags.chat_running_summary_enabled": False,
}


async def ensure_scope_profile(chat_id: int, *, dm: bool, pg=None) -> bool:
    """F-14 (§3.1): ленивое создание профиля скоупа (INSERT ON CONFLICT DO
    NOTHING — паттерн chat_lore_store.py:44-47). Вызывается ПЕРЕД первой
    записью в DM-скоупе (иначе set_chat_params даст мусорный
    ChatParamsConflict(chat_id, None) «профиля нет»).

    DM (dm=True): auto_enabled=false (LoreWorker не тронет — двойной guard
    с SQL-фильтрами chat_id < 0), is_active=true, chat_params =
    v-1-лейаут с DM-дефолтами тяжёлых модулей OFF (10.10, ADR-1010-1:
    gates dream/nostalgia=false + 4 override=false), gates_opt_in=false.
    dm=False — INSERT дефолтного профиля (как ensure_profile чат-лора).
    Идемпотентен: вставка → True; повтор (или нет пула) → False."""
    pool = getattr(pg, "pool", None) if pg is not None else None
    if pool is None:
        return False
    if dm:
        params = json.dumps(_root_with_meta({
            "gates": dict(_DM_DISABLED_GATES),
            "overrides": dict(_DM_DISABLED_OVERRIDES),
        }))
        args = (chat_id, False, True, params, False)
    else:
        from services.chat_lore_store import INSERT_DEFAULT_PROFILE
        async with pool.acquire() as conn:
            res = await conn.execute(INSERT_DEFAULT_PROFILE, chat_id)
        return res.split()[-1] != "0"
    try:
        async with pool.acquire() as conn:
            res = await conn.execute(INSERT_SCOPE_PROFILE_SQL, *args)
        return res.split()[-1] != "0"
    except Exception:
        logger.warning(
            "[chat_params] ensure_scope_profile failed — idempotent retry "
            "на следующей записи | chat=%s dm=%s", chat_id, dm, exc_info=True)
        return False


async def get_chat_param_defaulted(chat_id: int, key: str,
                                   fallback=None) -> object:
    """F-14 (§4.1): резолв ТОЛЬКО из override'ов своего скоупа — БЕЗ
    горячего global-фолбэка hot.get. Ключ ЯВНО присутствует в
    chat_params.overrides → каст по каталогу (normalize_value; тип не
    сошёлся/мусор → fallback); иначе — НЕМЕДЛЕННО fallback.
    SHOP-UNIVERSAL-PARAMS-01: active temporary holder is a scope override
    too (read-time expiry; base override is not consulted while it applies)."""
    cache = _chat_params_cache
    root = {}
    if cache is not None:
        try:
            root = await cache.get_chat_params(chat_id)
        except Exception:
            root = {}
    from services import param_overrides as _po
    temp = _po.active_holder(root, key)
    if temp is not None:
        raw_value = temp.get("value")
    else:
        overrides = root.get("overrides") or {}
        if key not in overrides:
            return fallback
        raw_value = overrides[key]
    try:
        value = normalize_value(key, raw_value)
        spec = get_by_pg_key(key)
        if spec is not None and not _cast_type_ok(spec.type, value):
            return fallback          # мусор (не кастуется к типу) → fallback
        return value
    except Exception:
        return fallback


# ═══ CFG-01 (§01.1/§01.3/§01.6): effective-резолв СО ИСТОЧНИКОМ ══════════════

# Сентинел «слоя нет» (ключ отсутствует / кэш не инициализирован). Отличается
# от `None` (валидного отсутствия значения) и от валидного значения любого типа.
_MISSING = object()


def _global_layer(key: str) -> tuple[str, object]:
    """(источник, значение) глобального слоя для ключа.

    `global` — ключ реально есть в ConfigCache (POST /api/config обновляет
    кэш → hot-reload, 84.4); `factory` — ключа нет (settings-дефолт по
    контракту hot.get, R1) либо кэш не инициализирован (ранний старт/тесты).
    Чтение — через hot.get с сентинелом-дефолтом, чтобы уважать единую
    sync-точку чтения (в т.ч. подмену в тестах)."""
    from services import hot_config as hot
    try:
        value = hot.get(key, _MISSING)
    except Exception:
        logger.warning("[chat_params] global layer read failed | key=%s", key,
                       exc_info=True)
        return "factory", None
    if value is _MISSING or value is None:
        return "factory", None
    return "global", value


def _override_layer(root: dict, key: str) -> object:
    """Значение override своего скоупа с кастом по каталогу.

    `_MISSING` — override нет ИЛИ значение мусорное (тот же критерий
    валидности, что у `_resolve_from_root`: тип по каталогу + math.isfinite
    для float). Валидный override → его значение (источник `chat`).
    SHOP-UNIVERSAL-PARAMS-01: active temporary holder wins over the base
    override; invalid/expired holders are ignored."""
    from services import param_overrides as _po
    temp = _po.active_holder(root, key)
    if temp is not None:
        raw_value = temp.get("value")
    else:
        overrides = root.get("overrides") or {}
        if key not in overrides:
            return _MISSING
        raw_value = overrides[key]
    try:
        value = normalize_value(key, raw_value)
    except Exception:
        return _MISSING
    spec = get_by_pg_key(key)
    if spec is not None:
        if not _cast_type_ok(spec.type, value):
            return _MISSING
        if (spec.type == "float" and isinstance(value, float)
                and not math.isfinite(value)):
            return _MISSING
    return value


async def get_chat_param_sourced(chat_id: int, key: str,
                                 default=None) -> tuple[object, str]:
    """CFG-01 (§01.1/§01.6): (значение, источник) — `chat` (override своего
    скоупа) | `global` (ConfigCache) | `factory` (settings-дефолт).

    Резолв-порядок идентичен `get_chat_param` (spec §4.5: override → hot.get →
    default), но возвращается ещё и источник — он нужен runtime-потребителям,
    которые обязаны показать «откуда лимит» администратору (Direct Chat
    throttle). Fail-open: недоступный chat-слой → global/factory; ошибка
    резолва → default + фактический источник."""
    cache = _chat_params_cache
    root: dict = {}
    if cache is not None:
        try:
            root = await cache.get_chat_params(chat_id)
        except Exception:
            root = {}
    source, value = _global_layer(key)
    base = default
    if source == "global":
        try:
            base = normalize_value(key, value)
        except Exception:
            base = value
    override = _override_layer(root, key)
    if override is not _MISSING:
        return override, "chat"
    return base, source


def _cast_type_ok(spec_type: str, value) -> bool:
    """Проверка результата normalize_value по типу каталога (мусор → False)."""
    if spec_type == "bool":
        return isinstance(value, bool)
    if spec_type == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if spec_type == "float":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if spec_type == "str":
        return isinstance(value, str)
    return True                       # json/прочие — каталог сам решит


async def chat_summary_enabled(chat_id: int) -> bool:
    """F-14 (§4.1): гейт бегущего конспекта (S1 summary_memory /
    S2 direct_chat_service).

    * группа (<0): hot.get('flags.chat_running_summary_enabled', settings…)
      — байт-в-байт старое поведение;
    * ЛС (>0): override своего ЛС → cast → False; глобальный ON НЕ
      наследуется (единственное исключение из наследования; пустой
      профиль → False даже при глобальном ON)."""
    if is_dm_scope(chat_id):
        return bool(await get_chat_param_defaulted(
            chat_id, "flags.chat_running_summary_enabled", False))
    from services import hot_config as hot
    from config.settings import settings
    return bool(hot.get("flags.chat_running_summary_enabled",
                        settings.CHAT_RUNNING_SUMMARY_ENABLED))


# ═══ MOD-ACL-UX-01 M2: канонический резолвер GLOBAL-дефолт → CHAT-override ═══
#
# ЕДИНСТВЕННАЯ точка семантики «глобальное значение — наследуемый дефолт,
# чатовое — явный выбор» для каждой gated capability. Потребители
# (feature_gates, permsoc, mca_experience_jobs, worker_settings, API/UI-снимки)
# не повторяют приоритет сами — они вызывают этот слой.
#
#   desired(chat)           = chat_override != INHERIT ? chat_override
#                                                     : global_default
#   effective_runtime(chat) = desired AND NOT emergency_block
#                             AND ready is not False
#
# Три состояния ЧАТА: INHERIT (записи нет) / ON / OFF. INHERIT — НЕ то же
# самое, что OFF: явный `false` в строке чата хранится побитово и означает
# «выключено именно здесь». GLOBAL — бинарный и НЕ является запретом:
# GLOBAL OFF + явный чат ON → ON (наследование, а не родительский veto).
#
# Аварийный env kill-switch — отдельная ТЕХНИЧЕСКАЯ ось (`emergency_block`):
# она перекрывает desired и никогда не смешивается с пользовательской
# настройкой. Готовность (`ready`), авторизация (`authorized`) и факт
# исполнения (`observed`) остаются у своих владельцев и отдаются отдельными
# полями — сводить их в один bool запрещено контрактом §2.2.
#
# Резолвер только ЧИТАЕТ строки: ничего не мигрирует, не нормализует и не
# удаляет. Отсутствие ключа — это INHERIT, а не запись `false`.

INHERIT = "inherit"
ON = "on"
OFF = "off"
CHAT_STATES: tuple[str, ...] = (INHERIT, ON, OFF)

SOURCE_CHAT = "chat"
SOURCE_GLOBAL = "global"
SOURCE_DEFAULT = "default"

DOMAIN_OVERRIDE = "override"   # chat_params.overrides[<pg_key>]
DOMAIN_GATE = "gate"           # chat_params.gates[<feature>]

# ── Reason codes (§2.2/D-3): машинные коды, без свободного текста ───────────
# Каждый код отвечает на ОДИН вопрос и не подменяет другой:
#   permission_denied — у зрителя нет права даже читать (backend, не CSS);
#   emergency_block   — техническая env-ось владельца (не пользовательская
#                       настройка, §2.3);
#   capability_off    — пользовательский выбор «выключено» (или наследован);
#   not_ready / <group>_missing:<name> — capability включена, но не готова
#                       (dependencies/indexes/providers/permissions);
#   consent_required  — чат ещё не подтвердил участие в opt-in (§2.3/§2.4-8);
#   gate_conflict:<x>  — две записи/две capability противоречат друг другу
#                       (раньше это был «тихий false», теперь код).
REASON_PERMISSION_DENIED = "permission_denied"
REASON_EMERGENCY_BLOCK = "emergency_block"
REASON_CAPABILITY_OFF = "capability_off"
REASON_NOT_READY = "not_ready"
REASON_CONSENT_REQUIRED = "consent_required"
REASON_GATE_CONFLICT = "gate_conflict"

#: Группы технических предпосылок готовности (порядок = порядок диагностики).
_PREREQ_GROUPS: tuple[tuple[str, str], ...] = (
    ("dependencies", "dependency"),
    ("indexes", "index"),
    ("providers", "provider"),
    ("permissions", "permission"),
)


@dataclasses.dataclass(frozen=True)
class Prerequisites:
    """Технические предпосылки работы capability (ось ``ready``, §2.1/§2.2).

    Каждая группа — имя → доступность. Пустая группа означает «этим слоем не
    оценивалась»; пустой объект целиком ⇒ ``ready=None`` (не «готово» и не
    «не готово»). Первая недоступная предпосылка даёт машинный код
    ``<group>_missing:<name>`` — это и есть «явная точная причина», которую
    UI обязан показать вместо выключенного тумблера.
    """

    dependencies: dict = dataclasses.field(default_factory=dict)
    indexes: dict = dataclasses.field(default_factory=dict)
    providers: dict = dataclasses.field(default_factory=dict)
    permissions: dict = dataclasses.field(default_factory=dict)

    def is_empty(self) -> bool:
        return not any(getattr(self, group) for group, _ in _PREREQ_GROUPS)

    def evaluate(self) -> tuple[bool | None, str | None]:
        """(ready, reason_code): ``(None, None)`` — не оценивалось."""
        if self.is_empty():
            return None, None
        for group, label in _PREREQ_GROUPS:
            values = getattr(self, group) or {}
            for name in sorted(values):
                if not values[name]:
                    return False, f"{label}_missing:{name}"
        return True, None


def gate_conflict_code(other: str) -> str:
    """Код конфликта двух записей/capability (§2.4-4, D-3)."""
    return f"{REASON_GATE_CONFLICT}:{other}"


#: Capability, которым для применения настройки нужен перезапуск процесса.
#: Сейчас пусто: все gated capability читают hot-слой (см. тест
#: `test_hot_change_reaches_running_process`), поэтому `pending_restart=False`
#: — проверенный факт, а не заглушка. Появится capability без hot-consumer —
#: она добавляется сюда, и UI честно покажет «нужен перезапуск».
RESTART_REQUIRED_CAPABILITIES: frozenset[str] = frozenset()


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _capability_conflict(root, key: str, domain: str,
                         chat_alias_key: str | None,
                         conflict_with=None) -> str | None:
    """Имя записи/capability, которая противоречит выбранной (§2.4-4).

    Два реальных класса:
    * одна capability в двух namespace (`chat_params.gates.permsoc` и
      `chat_params.overrides["flags.permsoc_enabled"]`) с РАЗНЫМИ явными
      значениями — раньше alias просто игнорировался («тихий false»);
    * объявленные владельцем домена конфликтующие capability
      (`conflict_with={feature: enabled})`.
    """
    conflict = None
    flag = _chat_flag(root, key, domain)
    if chat_alias_key and flag is not None:
        alias = _chat_flag(root, chat_alias_key, DOMAIN_OVERRIDE)
        if alias is not None and alias != flag:
            conflict = chat_alias_key
    if conflict is None:
        for other in sorted((conflict_with or {})):
            if (conflict_with or {})[other]:
                conflict = other
                break
    return conflict


@dataclasses.dataclass(frozen=True)
class CapabilityState:
    """Состояние одной capability для одного scope — раздельные оси §2.2.

    * ``chat_state`` — что выбрано в чате: ``inherit`` | ``on`` | ``off``;
    * ``desired`` — итоговый пользовательский выбор (GLOBAL → CHAT);
    * ``source`` — откуда взят ``desired``: ``chat`` | ``global`` | ``default``;
    * ``effective_runtime`` — что реально исполняется (desired, не задавлен
      emergency-осью и технической готовностью);
    * ``ready`` / ``authorized`` / ``observed`` — отдельные оси; ``None``
      означает «этим слоем не оценивалась», а не «false».
    """

    capability: str
    key: str
    domain: str
    chat_id: int | None
    chat_state: str
    desired: bool
    source: str
    global_value: bool
    global_source: str
    emergency_block: bool
    effective_runtime: bool
    ready: bool | None = None
    authorized: bool | None = None
    observed: bool | None = None
    # §2.2: «живые» поля состояния (а не только один bool).
    observed_at: str | None = None
    last_activity_at: str | None = None
    reason_code: str | None = None
    pending_restart: bool = False
    version: str | None = None
    can_read: bool | None = None
    can_edit: bool | None = None
    consent: bool | None = None
    conflict: str | None = None

    def as_dict(self) -> dict:
        """Плоский снимок для API/UI (аддитивные поля, без вычислений)."""
        return {
            "capability": self.capability,
            "key": self.key,
            "domain": self.domain,
            "chat_id": self.chat_id,
            "chat_state": self.chat_state,
            "desired": self.desired,
            "source": self.source,
            "global_value": self.global_value,
            "global_source": self.global_source,
            "emergency_block": self.emergency_block,
            "effective_runtime": self.effective_runtime,
            "ready": self.ready,
            "authorized": self.authorized,
            "observed": self.observed,
            "observed_at": self.observed_at,
            "last_activity_at": self.last_activity_at,
            "reason_code": self.reason_code,
            "pending_restart": self.pending_restart,
            "version": self.version,
            "can_read": self.can_read,
            "can_edit": self.can_edit,
            "consent": self.consent,
            "conflict": self.conflict,
        }


def _flag_of(value) -> bool | None:
    """Строгое булево значение настройки: True/False (или legacy 0/1).

    Любой другой тип — ``None`` («настройки нет» → INHERIT), а не результат
    ``bool(value)``: иначе строка ``"false"`` из мусорных данных читалась бы
    как ON."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    return None


def _chat_flag(root, key: str, domain: str) -> bool | None:
    """Явное значение чата (``None`` ⇔ записи нет/мусор → INHERIT)."""
    if not isinstance(root, dict):
        return None
    if domain == DOMAIN_GATE:
        from services import param_overrides as _po
        temp = _po.active_holder(root, key, domain=_po.DOMAIN_GATE)
        if temp is not None:
            return _flag_of(temp.get("value"))
        gates = root.get("gates") or {}
        if not isinstance(gates, dict) or key not in gates:
            return None
        return _flag_of(gates.get(key))
    override = _override_layer(root, key)
    if override is _MISSING:
        return None
    return _flag_of(override)


def chat_state(root, key: str, *, domain: str = DOMAIN_OVERRIDE) -> str:
    """`INHERIT`/`ON`/`OFF` настройки ЧАТА (глобальный слой не участвует).

    Отсутствие записи → ``INHERIT``; явный ``false`` → ``OFF``. Эти два
    состояния различимы — в этом смысл три-состояния (§2.4-3)."""
    flag = _chat_flag(root, key, domain)
    if flag is None:
        return INHERIT
    return ON if flag else OFF


def read_override(root, key: str) -> tuple[object, bool]:
    """(значение, True) для валидного override чата; (None, False) — записи
    нет (или значение мусорное). Единственная реализация чтения чата — для
    резолвера и для `worker_settings` (второй копии приоритета нет)."""
    value = _override_layer(root, key)
    if value is _MISSING:
        return None, False
    return value, True


def read_global(key: str, default=None) -> tuple[object, str]:
    """(значение, "global"|"default") глобального слоя с кастом каталога.

    Один read-path для всех потребителей effective-state (в т.ч. воркеров
    через `services.worker_settings`)."""
    source, value = _global_layer(key)
    if source == SOURCE_GLOBAL:
        try:
            return normalize_value(key, value), SOURCE_GLOBAL
        except Exception:
            return value, SOURCE_GLOBAL
    return default, SOURCE_DEFAULT


def read_override_sync(chat_id, key: str,
                       default=None) -> tuple[object, bool]:
    """(значение, True) из УЖЕ прогретого in-memory слоя чата, без I/O.

    Единственная синхронная точка чтения override: сюда сведены потребители,
    которым нельзя ждать (`meme_initiative.resolve_timezone`,
    `worker_budget._chat_tz_name`, диагностический
    `worker_settings.setting_source`). Раньше каждый лез в приватные
    `ChatParamsCache._items` — три копии знания о внутреннем лейауте кэша.
    Семантика ровно прежняя: значение из `overrides` без TTL-обновления;
    непрогретый чат/мусор → ``(default, False)``."""
    cache = _chat_params_cache
    items = getattr(cache, "_items", None) if cache is not None else None
    if chat_id is None or not isinstance(items, dict):
        return default, False
    entry = items.get(int(chat_id))
    root = entry[1] if entry is not None and len(entry) >= 2 else None
    if not isinstance(root, dict):
        return default, False
    overrides = root.get("overrides") or {}
    if not isinstance(overrides, dict):
        return default, False
    from services import param_overrides as _po
    temp = _po.active_holder(root, key)
    if temp is not None:
        raw_value = temp.get("value")
    elif key in overrides:
        raw_value = overrides[key]
    else:
        return default, False
    try:
        value = normalize_value(key, raw_value)
    except Exception:
        return default, False
    spec = get_by_pg_key(key)
    if spec is not None and not _cast_type_ok(spec.type, value):
        return default, False
    return value, True


def blocks_side_effect(state: "CapabilityState | None") -> str | None:
    """Код причины, если capability НЕЛЬЗЯ применять (side effect запрещён).

    None — можно. Это единственное правило «перед публикацией/отправкой»:
    ``effective_runtime`` уже включает emergency-ось и техническую
    готовность; ``reason_code`` даёт машиночитаемую причину отказа вместо
    молчаливого пропуска (§2.2/§2.5)."""
    if state is None:
        return None
    if state.effective_runtime:
        return None
    return state.reason_code or REASON_CAPABILITY_OFF


def global_flag_value(key: str, default=None) -> tuple[bool, str]:
    """Глобальный слой параметра: hot/ConfigCache → ``default``.

    Returns ``(bool, "global"|"default")`` — источник нужен UI, чтобы не
    выдавать код-дефолт за сохранённую настройку (§2.2)."""
    value, source = read_global(key, default)
    return bool(value), source


def resolve_capability(*, capability: str, key: str, domain: str,
                       chat_id: int | None = None, root=None,
                       global_value: bool = False,
                       global_source: str = SOURCE_GLOBAL,
                       chat_alias_key: str | None = None,
                       emergency_block: bool = False,
                       ready: bool | None = None,
                       authorized: bool | None = None,
                       observed: bool | None = None,
                       prerequisites: "Prerequisites | None" = None,
                       consent: bool | None = None,
                       conflict_with=None,
                       observed_at: str | None = None,
                       last_activity_at: str | None = None,
                       version: str | None = None,
                       can_read: bool | None = None,
                       can_edit: bool | None = None,
                       pending_restart: bool | None = None,
                       ) -> CapabilityState:
    """Чистое ядро резолва (без I/O) — пригодно для тестов/отчёта.

    Приоритет: явная настройка чата (``chat_alias_key`` — документированный
    read-compat alias того же capability, читается ТОЛЬКО при INHERIT
    основной записи) → глобальный слой. ``emergency_block`` перекрывает всё.

    Раздельные оси §2.2 не схлопываются: ``ready`` (технические
    предпосылки, ``prerequisites.evaluate()`` если не задано явно),
    ``authorized``/``can_read``/``can_edit`` (права зрителя), ``consent``
    (участие в opt-in), ``observed``/``observed_at``/``last_activity_at``
    (факт исполнения) и ``reason_code`` — машинный код состояния.
    """
    flag = _chat_flag(root, key, domain)
    if flag is None and chat_alias_key:
        flag = _chat_flag(root, chat_alias_key, DOMAIN_OVERRIDE)
    if flag is None:
        state = INHERIT
        desired, source = bool(global_value), global_source
    else:
        state = ON if flag else OFF
        desired, source = flag, SOURCE_CHAT

    ready_reason = None
    if ready is None and prerequisites is not None:
        ready, ready_reason = prerequisites.evaluate()
    conflict = _capability_conflict(root, key, domain, chat_alias_key,
                                    conflict_with)
    if authorized is None and can_read is not None:
        authorized = can_read
    if pending_restart is None:
        pending_restart = (capability or key) in RESTART_REQUIRED_CAPABILITIES
    reason = _reason_code(
        can_read=can_read, emergency_block=emergency_block, desired=desired,
        ready=ready, ready_reason=ready_reason, conflict=conflict,
        consent=consent)
    effective = bool(desired and not emergency_block and ready is not False)
    # Ось observed подтверждается фактом события (провайдер отдал время
    # последней реальной активности), а не вычисляется из effective_runtime
    # или desired. Нет события/источника — честное None, не False.
    if observed is None and last_activity_at:
        observed = True
    return CapabilityState(
        capability=capability or key,
        key=key,
        domain=domain,
        chat_id=None if chat_id is None else int(chat_id),
        chat_state=state,
        desired=desired,
        source=source,
        global_value=bool(global_value),
        global_source=global_source,
        emergency_block=bool(emergency_block),
        effective_runtime=effective,
        ready=ready,
        authorized=authorized,
        observed=observed,
        observed_at=observed_at,
        last_activity_at=last_activity_at,
        reason_code=reason,
        pending_restart=bool(pending_restart),
        version=version,
        can_read=can_read,
        can_edit=can_edit,
        consent=consent,
        conflict=conflict,
    )


def _reason_code(*, can_read, emergency_block: bool, desired: bool,
                 ready: bool | None, ready_reason: str | None,
                 conflict: str | None, consent: bool | None) -> str | None:
    """Один машинный код с фиксированным приоритетом (§2.2).

    Порядок: нет права читать → аварийная ось → конфликт записей →
    пользовательский OFF → неготовность → отсутствие согласия. ``None`` —
    «работает как выбрано», без причины.

    Конфликт стоит выше «выключено» намеренно: `desired=False` и
    `chat_state=off` и так видны в снимке, а противоречивые записи одной
    capability иначе снова остались бы «тихим false» (§2.4-4).
    """
    if can_read is False:
        return REASON_PERMISSION_DENIED
    if emergency_block:
        return REASON_EMERGENCY_BLOCK
    if conflict:
        return gate_conflict_code(conflict)
    if not desired:
        return REASON_CAPABILITY_OFF
    if ready is False:
        return ready_reason or REASON_NOT_READY
    if consent is False:
        return REASON_CONSENT_REQUIRED
    return None


# ── Факт исполнения (ось observed, §2.2) ────────────────────────────────────
# Провайдер активности — единственный хук: слои-владельцы регистрируют функцию
# (chat_id, capability, key) -> ISO-строка | None. Ядро остаётся без I/O;
# отсутствие провайдера — честное «не наблюдалось» (None), а не ложный 0.
_activity_provider = None


def set_activity_provider(provider) -> None:
    """Регистрация источника «когда capability реально работала»."""
    global _activity_provider
    _activity_provider = provider


async def capability_last_activity(chat_id, capability: str,
                                   key: str) -> str | None:
    provider = _activity_provider
    if provider is None or chat_id is None:
        return None
    try:
        return await provider(int(chat_id), capability, key)
    except Exception:
        logger.warning("[chat_params] activity provider failed | chat=%s | "
                       "cap=%s", chat_id, capability, exc_info=True)
        return None


async def _root_for(chat_id: int | None) -> dict:
    """root-лейаут chat_params чата (fail-open ``{}`` = «override нет»)."""
    root, _version = await _root_and_version(chat_id)
    return root


async def _root_and_version(chat_id: int | None,
                            *, fresh: bool = False
                            ) -> tuple[dict, str | None]:
    """(root, optimistic-версия профиля) одним чтением кэша (§2.4-6).

    ``fresh=True`` (MOD-ACL-UX-01 M2 §2.5): профиль перечитывается из PG БЕЗ
    TTL-кэша — это путь проверки непосредственно перед пользовательским side
    effect. Резолвер остаётся тем же; «свежесть» — свойство ЧТЕНИЯ, а не
    вторая семантика. Недоступный слой → обычный кэш/hot-путь (fail-open)."""
    if chat_id is None:
        return {}, None
    cache = _chat_params_cache
    if cache is None:
        return {}, None
    try:
        if fresh:
            fresh_loader = getattr(cache, "get_chat_params_fresh", None)
            if callable(fresh_loader):
                root, updated_at, ok = await fresh_loader(int(chat_id))
                if ok:
                    return root or {}, updated_at
        loader = getattr(cache, "get_chat_params_full", None)
        if callable(loader):
            root, updated_at = await loader(int(chat_id))
            return root or {}, updated_at
        # fake/legacy-кэш без контракта версии: только значения.
        return await cache.get_chat_params(int(chat_id)) or {}, None
    except Exception:
        logger.warning("[chat_params] capability root read failed — inherit | "
                       "chat=%s", chat_id, exc_info=True)
        return {}, None


async def resolve_param_capability(chat_id: int | None, key: str, *,
                                   capability: str = "", default=None,
                                   root=None, emergency_block: bool = False,
                                   global_value: bool | None = None,
                                   global_source: str | None = None,
                                   ready: bool | None = None,
                                   authorized: bool | None = None,
                                   observed: bool | None = None,
                                   prerequisites: "Prerequisites | None" = None,
                                   consent: bool | None = None,
                                   conflict_with=None,
                                   can_read: bool | None = None,
                                   can_edit: bool | None = None,
                                   with_observation: bool = False,
                                   fresh: bool = False,
                                   chat_alias_key: str | None = None,
                                   ) -> CapabilityState:
    """Capability из ``chat_params.overrides`` (каталоговый параметр).

    GLOBAL-слой — существующий ``hot.get(key, default)`` этого же модуля;
    второй копии чтения нет. ``global_value``/``global_source`` позволяют
    владельцу capability передать уже разрешённый authoritative global
    (например, master карточки, а не read-compat ключ): сам резолвер не
    читает альтернативный ключ и не вводит второй приоритет.
    ``with_observation=True`` добавляет observed_at/last_activity_at/version
    (для API/UI; горячие пути воркеров остаются без этих чтений).
    ``fresh=True`` — профиль читается из PG без TTL-кэша (проверка перед
    side effect, §2.5)."""
    version = None
    if root is None:
        root, version = await _root_and_version(chat_id, fresh=fresh)
    if global_value is None:
        value, source = global_flag_value(key, default)
    else:
        value = bool(global_value)
        source = global_source or SOURCE_GLOBAL
    cap = capability or key
    observed_at = last_activity = None
    if with_observation:
        observed_at = _now_iso()
        last_activity = await capability_last_activity(chat_id, cap, key)
        version = version if version is not None \
            else await get_chat_updated_at(chat_id) if chat_id is not None \
            else None
    return resolve_capability(
        capability=cap, key=key, domain=DOMAIN_OVERRIDE,
        chat_id=chat_id, root=root, global_value=value,
        global_source=source, emergency_block=emergency_block, ready=ready,
        authorized=authorized, observed=observed, prerequisites=prerequisites,
        consent=consent, conflict_with=conflict_with, can_read=can_read,
        can_edit=can_edit, observed_at=observed_at,
        last_activity_at=last_activity, version=version,
        chat_alias_key=chat_alias_key)


async def resolve_gate_capability(chat_id: int | None, feature: str, *,
                                   global_value: bool,
                                   global_source: str = SOURCE_GLOBAL,
                                   root=None,
                                   chat_alias_key: str | None = None,
                                   emergency_block: bool = False,
                                   ready: bool | None = None,
                                   prerequisites: "Prerequisites | None" = None,
                                   consent: bool | None = None,
                                   conflict_with=None,
                                   can_read: bool | None = None,
                                   can_edit: bool | None = None,
                                   authorized: bool | None = None,
                                   with_observation: bool = False,
                                   fresh: bool = False,
                                   ) -> CapabilityState:
    """Capability из ``chat_params.gates`` (домен feature_gates).

    GLOBAL-слой передаёт владелец маппинга флагов (``feature_gates``):
    резолвер отвечает только за три-состояние и приоритет §2.1.
    ``fresh=True`` — профиль без TTL-кэша (проверка перед side effect)."""
    version = None
    if root is None:
        root, version = await _root_and_version(chat_id, fresh=fresh)
    observed_at = last_activity = None
    if with_observation:
        observed_at = _now_iso()
        last_activity = await capability_last_activity(chat_id, feature,
                                                       feature)
        version = version if version is not None \
            else await get_chat_updated_at(chat_id) if chat_id is not None \
            else None
    return resolve_capability(
        capability=feature, key=feature, domain=DOMAIN_GATE, chat_id=chat_id,
        root=root, global_value=global_value, global_source=global_source,
        chat_alias_key=chat_alias_key, emergency_block=emergency_block,
        ready=ready, prerequisites=prerequisites, consent=consent,
        conflict_with=conflict_with,
        can_read=can_read, can_edit=can_edit, authorized=authorized,
        observed_at=observed_at, last_activity_at=last_activity,
        version=version)


async def resolve_module_capability(chat_id: int | None, module_id: str, *,
                                    root=None, ready: bool | None = None,
                                    authorized: bool | None = None,
                                    observed: bool | None = None,
                                    prerequisites: "Prerequisites | None" = None,
                                    can_read: bool | None = None,
                                    can_edit: bool | None = None,
                                    with_observation: bool = False,
                                    fresh: bool = False,
                                    ) -> CapabilityState | None:
    """Состояние продуктового модуля реестра (``module_registry``).

    Никакого нового каталога: ключ мастера и заводской дефолт берутся из
    существующего ``ModuleSpec.master_param`` / ``PRODUCT_DEFAULTS``, а
    аварийная ось — из ``ENV_GATES`` реестра (emergency_block)."""
    try:
        from services import module_registry as registry
    except Exception:      # pragma: no cover — реестр обязан читаться
        return None
    spec = registry.MODULE_REGISTRY.get(module_id)
    if spec is None or not spec.master_param:
        return None
    emergency = False
    try:
        emergency = not registry.env_enabled(module_id)
    except Exception:      # pragma: no cover — защитная ветка
        emergency = False
    default = registry.PRODUCT_DEFAULTS.get(spec.master_param, True)
    return await resolve_param_capability(
        chat_id, spec.master_param, capability=module_id, default=default,
        root=root, emergency_block=emergency, ready=ready,
        authorized=authorized, observed=observed,
        prerequisites=prerequisites, can_read=can_read, can_edit=can_edit,
        with_observation=with_observation, fresh=fresh)

