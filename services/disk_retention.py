"""F9 round 10.24 (ADR-1024-2): единый источник истины retention диска.

Политика владельца (UPD3 №5, жёсткая):
  * Бэкапы БД (`local_database_*.db` + `memory_rebuild_*.db`) — хранить
    **ровно 1** новейший (суммарно по обоим префиксам). 3+ запрещено.
  * Деплой-копии (`pre_deploy_*.db`, legacy `predeploy-*.db`, `pre_t*.db`,
    а также runtime `pre_migration_*.db`) — **2 новейших** (rollback-readiness);
    пул входит в CLI cleanup, а WAL/SHM удалённой копии снимаются вместе с ней
    (не остаются сиротами). `pre_migration_*` — тоже деплойная rollback-копия
    (backup-guard перед DDL), поэтому делит пул с `pre_deploy_*`, а не живёт
    отдельной вечной копией поверх keep=2.
  * JSONL — окно **180 дней**, НО файлы с дампами/архивами **истории
    сообщений** (`imported_history_*.jsonl` и любые history-подобные)
    **неприкосновенны**: не удаляются никогда и не попадают в план очистки.
  * Прочие не-history JSONL (снимки досье `memory_generated_*.jsonl`,
    телеметрия, мусор) — удалять старше окна.
  * Логи — **7 дней** (journald `SystemMaxUse`/`MaxRetentionSec`, применяет
    @DevOps; здесь только числовой параметр/прогноз).

Роль модуля — закрыть корневую причину +6.4 ГБ (ADR-1024-2 Context п.1):
safety-бэкапы `memory_rebuild_*.db` (≈802 МБ) не покрывались ротацией,
которая смотрела только `local_database_*`. Теперь `prune_db_backups`
вызывается и из ежедневного бэкапа (`memory_backup._rotate`), и из
`memory_rebuild.create_safety_backup` — единый путь ротации.

Гарантии безопасности:
  * IMMUTABLE-файлы никогда не попадают в `plan_cleanup` (deny-list по имени
    + content-sniff по ключам JSON — сырая история опознаётся и не удаляется).
  * Sniff FAIL-CLOSED: непрочитанный `.jsonl` (OSError) считается историей —
    сомнение трактуется в пользу сохранности (High/R2).
  * `apply_cleanup` повторно классифицирует КАЖДЫЙ файл перед `unlink` и
    блокирует `immutable` — примитив удаления не доверяет входному плану.
  * `apply_cleanup(verify=True)` — fail-closed: без валидного свежего
    `*.db`-бэкапа (size > 0, не в удаляемом наборе) удаление отменяется.
  * WAL/SHM-компаньоны (`*.db-wal`/`*.db-shm`) удаляются ТОЛЬКО вместе с
    собственной удаляемой деплой-копией (точные имена, без широких масок);
    живая `local_database.db` и её `-wal`/`-shm` не матчатся паттернами и
    не трогаются.
  * CLI по умолчанию dry-run; удаление — только с `--apply`.
  * R16/R17/R18: в логи/отчёт идут только имена файлов, размеры, категории и
    счётчики — без содержимого, путей-секретов и ключей.
"""
from __future__ import annotations

import datetime
import fnmatch
import json
import logging
import time
from pathlib import Path

from config.settings import settings
from services import hot_config as hot

logger = logging.getLogger(__name__)


def _emit_retention(outcome: str, *, level: str = "INFO", **fields):
    """MCA-17 (`maintenance.retention`): терминал `apply_cleanup` (REUSE
    mca-13, fail-open, прецедент graphrag_rebuild._emit).

    Sync-контекст (CLI/daily) — эмиссия синхронная. R17: только счётчики/
    категории/коды — имена файлов не переносятся в событие (в структурном
    логе остаются, как раньше)."""
    try:
        from services.mca_events import emit_mca_event
        emit_mca_event("maintenance_retention", outcome=outcome, level=level,
                       component="disk_retention", **fields)
    except Exception:      # контракт не рвёт очистку
        pass

# ── таксономия (ADR-1024-2 D2, spec §5) ─────────────────────────────────────

IMMUTABLE_PATTERNS = ("imported_history_*.jsonl",)
DB_BACKUP_PATTERNS = ("local_database_*.db", "memory_rebuild_*.db")
# L-MCA14-1: pre-migration копии (`pre_migration_*.db`) — отдельное семейство
# имён (call-site миграции подрезает старые копии этого семейства до 1).
# Runtime-копия backup-guard'а создаётся в том же каноническом `backups/` и
# входит в общий deploy/rollback-пул keep=2 (см. DEPLOY_BACKUP_PATTERNS):
# иначе на каждом DDL-релизе рядом с pre_deploy_* появлялась вторая копия того
# же состояния, и суммарно хранились daily + 2 deploy + pre_migration (4 копии).
MIGRATION_BACKUP_PATTERNS = ("pre_migration_*.db",)
# D1-disk-diag: деплой-бэкапы (`pre_t<ticket>_<stamp>.db`, ~1.3G за релизное
# окно) создаёт тулинг деплоя; паттерн не входил ни в один prune-пул — копии
# копились без ротации (3.9G, диск 92%). Отдельный пул: в DB_BACKUP_PATTERNS
# нельзя (оба call-site держат «ровно 1»), в MIGRATION_BACKUP_PATTERNS нельзя
# (call-site миграций передаёт keep=1 — снёс бы rollback-копии). keep=2
# новейших — roll-back readiness (disk_diagnosis.md §5A/§5B).
# P0-PROD-DISK-01: реальные имена деплой-копий — `pre_deploy_<ver>_<ts>.db`
# (VACUUM INTO в /tmp → перенос в backups/) и legacy `predeploy-<...>.db`
# (снимок backups/predeploy-258196-...). Голый `pre_t*.db` матчил только
# старые /tmp-копии, поэтому audit видел их как `other`, а plan_cleanup —
# candidates=0. Паттерны покрывают все три семейства; живая `local_database.db`
# не матчится ни одним (`local_database_*.db` требует `_` после `database`).
# P0-PROD-DISK-20261214: `pre_migration_*.db` (VACUUM INTO backup-guard'а перед
# DDL) — такая же rollback-копия релиза. Она входила только в migration-prune
# call-site (keep=1) и не участвовала в CLI/daily-пуле: после DDL-релиза в
# `backups/`/корне оставались daily + 2 pre_deploy + pre_migration (4 полные
# копии). Теперь она в общем rollback-пуле keep=2 (2 новейших среди deploy и
# migration), а backup-guard пишет её в канонический `backups/`.
# Копии на проде лежат вместе с `*.db-wal`/`*.db-shm`: сами они под паттерны
# не попадают (это не `.db`), но снимаются вместе со своей копией
# (`_drop_sidecars`), иначе остаются вечными сиротами.
DEPLOY_BACKUP_PATTERNS = (
    "pre_t*.db", "pre_deploy_*.db", "predeploy-*.db",
    "pre_migration_*.db",
)
# Пул деплой-копий: 2 новейших (rollback-readiness). Clamp ≥1 в prune.
DEPLOY_BACKUP_KEEP = 2

FACTS_PATTERNS = ("facts_*.txt",)

# Жёсткий deny-list по имени: любые архивы/дампы истории сообщений.
# Владелец: файловые архивы сырых переписок — бессрочное хранение.
HISTORY_DENY_NAME_MARKERS = (
    "imported_history", "raw_history", "chat_history", "history_export",
    "messages_export", "chat_export",
)
# Content-sniff (T-2259): даже если имя не попал под deny-list, опознаём
# сырую историю по ключам JSON-строк. Ничего не логируем (R17).
_SNIFF_BYTES = 65536
_SNIFF_LINES = 25
_ROW_HISTORY_KEYS = frozenset(
    {"text", "user_id", "reply_to_id", "reply_to_message_id", "import_key",
     "author_name", "forward_source"})

# Свежесть бэкапа для verify (fail-closed): daily-бэкап идёт раз в сутки,
# safety — по требованию; слишком старый «бэкап» не считается страховкой.
FRESH_BACKUP_DAYS = 7

# Минимальный интервал наблюдения для прогноза (дни): если свежие файлы
# появились только что, делим на сутки, а не на ~0 (иначе «+∞/день»).
MIN_FORECAST_SPAN_DAYS = 1.0


# ── вспомогательное ─────────────────────────────────────────────────────────

def resolve_backup_dir(backup_dir=None) -> Path:
    """ЕДИНЫЙ резолвер каталога бэкапов (hot-config → settings), как в
    `memory_backup.py`/`memory_rebuild.py`. CLI и сервисы должны смотреть
    один и тот же каталог, иначе аудит/очистка без `--dir` уйдут не туда."""
    return Path(backup_dir or hot.get("reactions.memory_backup_dir",
                                      settings.MEMORY_BACKUP_DIR))


def default_dirs() -> list[str]:
    """Каталоги по умолчанию для CLI-аудита — резолв как у рантайма."""
    return [str(resolve_backup_dir())]


def _retention_enabled() -> bool:
    return bool(getattr(settings, "DISK_RETENTION_ENABLED", True))


def _db_keep() -> int:
    """Фиксированный guard: ровно 1 бэкап БД (политика владельца UPD3 №5).

    `DB_BACKUP_KEEP` намеренно НЕ настраивается: хранить более 1 бэкапа
    запрещено (БД слишком тяжёлая), поэтому функция всегда возвращает 1."""
    return 1


def _jsonl_retention_days() -> int:
    try:
        days = int(getattr(settings, "JSONL_NONHISTORY_RETENTION_DAYS", 180) or 180)
    except (TypeError, ValueError):
        days = 180
    return days if days >= 1 else 180


_log_retention_warned = False


def _history_immutable() -> bool:
    """Единая точка hard-инварианта: история НЕПРИКОСНОВЕННА всегда.

    Вызывается из `classify`: флаг `HISTORY_JSONL_IMMUTABLE` существует лишь
    для наблюдаемости и НЕ может отключить защиту (R2/High). При попытке
    выставить `false` пишем однократный WARNING и продолжаем защищать."""
    global _log_retention_warned
    if (not bool(getattr(settings, "HISTORY_JSONL_IMMUTABLE", True))
            and not _log_retention_warned):
        _log_retention_warned = True
        logger.warning("[disk_retention] HISTORY_JSONL_IMMUTABLE=false "
                       "проигнорирован: история сообщений неприкосновенна")
    return True


def _matches_any(name: str, patterns) -> bool:
    return any(fnmatch.fnmatch(name, pat) for pat in patterns)


def _history_name(name: str) -> bool:
    low = name.lower()
    return any(marker in low for marker in HISTORY_DENY_NAME_MARKERS)


def _looks_like_history(path: Path) -> bool:
    """Content-sniff JSONL (bounded, R17-safe): опознать сырую историю.

    Признаки: root-объект Telegram-экспорта с ключом `messages` ИЛИ строка с
    `text` и хотя бы одним «мессенджер»-ключом.

    FAIL-CLOSED (High/R2): любая ошибка чтения (`OSError` — нет прав,
    transient I/O, повреждённый inode) трактуется как «возможно история» →
    `True`. Непрочитанный `.jsonl` с нейтральным именем не должен удаляться.
    Содержимое НЕ логируется."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            read = 0
            for _ in range(_SNIFF_LINES):
                line = fh.readline(_SNIFF_BYTES)
                if not line:
                    break
                read += len(line)
                if read > _SNIFF_BYTES:
                    break
                line = line.strip()
                if not line or line[0] not in "{[":
                    continue
                try:
                    obj = json.loads(line)
                except (TypeError, ValueError):
                    continue
                if isinstance(obj, dict):
                    if "messages" in obj:
                        return True
                    if "text" in obj and (_ROW_HISTORY_KEYS - {"text"}) & set(obj):
                        return True
    except OSError:
        # Не смогли прочитать — НЕ рискуем: считаем потенциальной историей.
        return True
    return False


def _size(path: Path) -> int:
    try:
        return int(path.stat().st_size)
    except OSError:
        return 0


def _mtime_ns(path: Path) -> int:
    try:
        return int(path.stat().st_mtime_ns)
    except OSError:
        return 0


# ── классификация ───────────────────────────────────────────────────────────

def classify(path) -> str:
    """Категория файла: immutable|db_backup|deploy_backup|facts_export|
    jsonl_retention|other.

    IMMUTABLE имеет наивысший приоритет: история сообщений (по имени или
    содержимому) НИКОГДА не станет кандидатом на удаление. `_history_immutable()`
    здесь — единая точка hard-инварианта (флаг `HISTORY_JSONL_IMMUTABLE` не
    может его отключить)."""
    _history_immutable()
    p = Path(path)
    name = p.name
    if _matches_any(name, IMMUTABLE_PATTERNS) or _history_name(name):
        return "immutable"
    if name.endswith(".jsonl") and _looks_like_history(p):
        return "immutable"
    if _matches_any(name, DB_BACKUP_PATTERNS):
        return "db_backup"
    if _matches_any(name, DEPLOY_BACKUP_PATTERNS):
        return "deploy_backup"
    if _matches_any(name, FACTS_PATTERNS):
        return "facts_export"
    if name.endswith(".jsonl"):
        return "jsonl_retention"
    return "other"


# ── сбор файлов ─────────────────────────────────────────────────────────────

def _collect(base: Path, patterns) -> list[Path]:
    out: dict[str, Path] = {}
    for pat in patterns:
        for path in base.glob(pat):
            if path.is_file():
                out[str(path)] = path
    return list(out.values())


def _iter_files(dirs) -> list[Path]:
    files: list[Path] = []
    seen: set[str] = set()
    for entry in dirs or ():
        base = Path(entry)
        if not base.exists() or not base.is_dir():
            continue
        key = str(base.resolve())
        if key in seen:
            continue
        seen.add(key)
        for path in base.rglob("*"):
            if path.is_file():
                files.append(path)
    return files


def _all_db_backups(dirs) -> list[Path]:
    out: dict[str, Path] = {}
    for entry in dirs or ():
        base = Path(entry)
        if base.is_dir():
            for path in _collect(base, DB_BACKUP_PATTERNS):
                out[str(path)] = path
    return list(out.values())


def _all_deploy_backups(dirs) -> list[Path]:
    """Все деплой-копии в `dirs` (все семейства `DEPLOY_BACKUP_PATTERNS`)."""
    out: dict[str, Path] = {}
    for entry in dirs or ():
        base = Path(entry)
        if base.is_dir():
            for path in _collect(base, DEPLOY_BACKUP_PATTERNS):
                out[str(path)] = path
    return list(out.values())


def _all_facts_exports(dirs) -> list[Path]:
    out: dict[str, Path] = {}
    for entry in dirs or ():
        base = Path(entry)
        if base.is_dir():
            for path in _collect(base, FACTS_PATTERNS):
                out[str(path)] = path
    return list(out.values())


def _newest_last(files) -> list[Path]:
    return sorted(files, key=lambda p: (_mtime_ns(p), p.name))


def _sidecar_paths(path: Path) -> list[Path]:
    """WAL/SHM-компаньоны копии БД (реальные имена прода: `*.db-wal/-shm`)."""
    return [Path(f"{path}{suffix}") for suffix in ("-wal", "-shm")]


def _drop_sidecars(path: Path) -> int:
    """Удалить WAL/SHM-компаньоны уже удалённой копии БД (P0-PROD-DISK-01).

    Деплой-копии на проде лежали вместе с `*.db-wal`/`*.db-shm`; если снести
    только `.db`, эти файлы остаются сиротами навсегда (паттернами пула они
    не матчатся — это не `.db`). Трогаем ТОЛЬКО компаньоны конкретной
    удалённой копии — широких масок и глобов здесь нет, поэтому живая
    `local_database.db`/`-wal`/`-shm` недостижима по построению.
    Возвращает освобождённые байты (размер снимается до unlink)."""
    freed = 0
    for sidecar in _sidecar_paths(path):
        try:
            if sidecar.exists():
                freed += _size(sidecar)
                sidecar.unlink()
        except OSError:
            logger.warning("[disk_retention] sidecar unlink failed | name=%s",
                           sidecar.name)
    return freed


# ── ротация бэкапов БД (единый источник; T-2258) ────────────────────────────

def prune_db_backups(directory, *, keep: int = 1) -> list[str]:
    """Удалить все `*.db`-бэкапы кроме `keep` новейших (ОБА префикса).

    Возвращает список удалённых путей. Best-effort: ошибка unlink → WARNING,
    прогон не падает. `keep` жёстко ≥ 1 (нельзя снести все бэкапы)."""
    if not _retention_enabled():
        logger.info("[disk_retention] prune_db_backups skipped (disabled)")
        return []
    base = Path(directory)
    if not base.is_dir():
        return []
    keep = max(1, int(keep or 1))
    removed: list[str] = []
    for old in _newest_last(_collect(base, DB_BACKUP_PATTERNS))[:-keep]:
        try:
            old.unlink()
            removed.append(str(old))
            logger.info("[disk_retention] db backup rotated out | name=%s",
                        old.name)
        except OSError:
            logger.warning("[disk_retention] db backup unlink failed | "
                           "name=%s", old.name)
    return removed


def prune_migration_backups(directory, *, keep: int = 1) -> list[str]:
    """L-MCA14-1: держать `keep` новейших `pre_migration_*.db`.

    Отдельная ротация (не `prune_db_backups`): иначе вызов при миграции
    сносил бы daily-бэкапы (`local_database_*`/`memory_rebuild_*`), а сами
    pre-migration копии накапливались бы по одному на каждый апгрейд."""
    if not _retention_enabled():
        return []
    base = Path(directory)
    if not base.is_dir():
        return []
    keep = max(1, int(keep or 1))
    removed: list[str] = []
    for old in _newest_last(_collect(base, MIGRATION_BACKUP_PATTERNS))[:-keep]:
        try:
            old.unlink()
            removed.append(str(old))
            logger.info("[disk_retention] migration backup rotated out | "
                        "name=%s", old.name)
            _drop_sidecars(old)
        except OSError:
            logger.warning("[disk_retention] migration backup unlink failed | "
                           "name=%s", old.name)
    return removed


def prune_deploy_backups(directory, *, keep: int = DEPLOY_BACKUP_KEEP) -> list[str]:
    """P0-PROD-DISK-01: держать `keep` новейших деплой-бэкапов.

    Покрывает все реальные семейства (`DEPLOY_BACKUP_PATTERNS`):
    `pre_deploy_<ver>_<ts>.db` (VACUUM INTO из деплой-харнесса),
    legacy `predeploy-<...>.db` (снимок в backups/), старые `pre_t*.db` и
    `pre_migration_*.db` (backup-guard перед DDL). Все это rollback-копии
    релиза и делят общий пул keep=2, без дублирующей четвёртой копии.

    Отдельная ротация (как `prune_migration_backups`): тулинг деплоя кладёт
    по копии ~1.3G за релизное окно, без ротации они не удалялись никогда.
    Daily-бэкапы (`local_database_*`/`memory_rebuild_*`) не матчатся.
    Вызывается из `plan_cleanup`/`apply_cleanup` (CLI `manage.py disk
    cleanup`), из ежедневного `memory_backup._rotate` и сразу после создания
    pre-migration копии (`memory_backup.migration_backup`).

    Вместе с каждой снесённой копией удаляются её `-wal`/`-shm`-компаньоны
    (`_drop_sidecars`): на проде копии лежали с WAL/SHM и те оставались
    вечными сиротами вне любого паттерна."""
    if not _retention_enabled():
        return []
    base = Path(directory)
    if not base.is_dir():
        return []
    keep = max(1, int(keep or 1))
    removed: list[str] = []
    for old in _newest_last(_collect(base, DEPLOY_BACKUP_PATTERNS))[:-keep]:
        try:
            old.unlink()
            removed.append(str(old))
            logger.info("[disk_retention] deploy backup rotated out | "
                        "name=%s", old.name)
            _drop_sidecars(old)
        except OSError:
            logger.warning("[disk_retention] deploy backup unlink failed | "
                           "name=%s", old.name)
    return removed


def prune_facts_exports(directory, *, keep: int = 1) -> list[str]:
    """Держать `keep` новейших `facts_*.txt` (пара к бэкапу БД, ADR D2)."""
    if not _retention_enabled():
        return []
    base = Path(directory)
    if not base.is_dir():
        return []
    keep = max(1, int(keep or 1))
    removed: list[str] = []
    for old in _newest_last(_collect(base, FACTS_PATTERNS))[:-keep]:
        try:
            old.unlink()
            removed.append(str(old))
            logger.info("[disk_retention] facts export rotated out | name=%s",
                        old.name)
        except OSError:
            logger.warning("[disk_retention] facts export unlink failed | "
                           "name=%s", old.name)
    return removed


# ── аудит (read-only) ───────────────────────────────────────────────────────

def audit(dirs) -> dict:
    """Read-only снимок: категории {count, bytes}, immutable/total, top-10."""
    files = _iter_files(dirs)
    categories: dict[str, dict] = {}
    sized: list[tuple[int, Path, str]] = []
    immutable_bytes = 0
    total_bytes = 0
    for path in files:
        size = _size(path)
        category = classify(path)
        bucket = categories.setdefault(category, {"count": 0, "bytes": 0})
        bucket["count"] += 1
        bucket["bytes"] += size
        total_bytes += size
        if category == "immutable":
            immutable_bytes += size
        sized.append((size, path, category))
    sized.sort(key=lambda item: (-item[0], item[1].name))
    top_files = [
        {"name": path.name, "bytes": size, "category": category}
        for size, path, category in sized[:10]
    ]
    return {
        "dirs": [str(d) for d in (dirs or ())],
        "categories": categories,
        "immutable_bytes": immutable_bytes,
        "total_bytes": total_bytes,
        "top_files": top_files,
        "log_retention_days": log_retention_days(),
    }


# ── план очистки (чистая функция; T-2259) ───────────────────────────────────

def _plan_item(path: Path, category: str, reason: str) -> dict:
    return {"path": str(path), "category": category, "reason": reason,
            "bytes": _size(path)}


def plan_cleanup(dirs) -> list[dict]:
    """Кандидаты на удаление без побочных эффектов. IMMUTABLE исключены.

    Кандидаты: DB-бэкапы за пределами `keep=1`; деплой-копии за пределами
    `keep=2` (все семейства имён); `facts_*.txt` за пределами 1;
    не-history JSONL старше окна (180 дней).
    WAL/SHM-компаньоны в план НЕ входят (это не `.db` и не самостоятельные
    кандидаты): они снимаются вместе со своей копией при `apply_cleanup`."""
    if not _retention_enabled():
        return []
    plan: list[dict] = []
    db_keep = _db_keep()
    for old in _newest_last(_all_db_backups(dirs))[:-db_keep]:
        plan.append(_plan_item(old, "db_backup", "db_keep_newest_1"))
    deploy_keep = max(1, int(DEPLOY_BACKUP_KEEP))
    for old in _newest_last(_all_deploy_backups(dirs))[:-deploy_keep]:
        plan.append(_plan_item(old, "deploy_backup",
                               f"deploy_keep_newest_{deploy_keep}"))
    for old in _newest_last(_all_facts_exports(dirs))[:-1]:
        plan.append(_plan_item(old, "facts_export", "facts_keep_newest_1"))
    days = _jsonl_retention_days()
    now = time.time()
    for path in _iter_files(dirs):
        if not path.name.endswith(".jsonl"):
            continue
        if classify(path) != "jsonl_retention":
            continue
        age_days = (now - (_mtime_ns(path) / 1_000_000_000)) / 86400.0
        if age_days > days:
            plan.append(_plan_item(path, "jsonl_retention",
                                   f"jsonl_older_than_{days}d"))
    return plan


# ── применение очистки (fail-closed; T-2258/D3) ─────────────────────────────

def _valid_fresh_backups(dirs, *, exclude: set[str]) -> list[Path]:
    now = time.time()
    valid: list[Path] = []
    for path in _all_db_backups(dirs):
        if str(path) in exclude:
            continue
        if _size(path) <= 0:
            continue
        age_days = (now - (_mtime_ns(path) / 1_000_000_000)) / 86400.0
        if age_days <= FRESH_BACKUP_DAYS:
            valid.append(path)
    return valid


def apply_cleanup(plan, *, verify: bool = True, dirs=None) -> dict:
    """Выполнить план: verify (fail-closed) → unlink → отчёт.

    `verify=True`: до удаления обязан существовать валидный свежий
    `*.db`-бэкап, НЕ входящий в план; иначе — abort без единого удаления.
    `dirs` — каталоги для проверки бэкапа (дефолт: родители элементов плана).
    После плана исполняется deploy-ротация (`prune_deploy_backups`, keep=2):
    для полного плана это no-op, но она добирает sidecar-файлы удалённых
    копий и частично поданный план, т.е. lifecycle не зависит от вызывающего.
    При `verify=True` отказ (нет свежего бэкапа) приоритетнее: до abort
    ничего не удаляется, включая deploy-копии.
    Идемпотентно: отсутствующий файл считается уже удалённым (не ошибка)."""
    out = {"deleted": 0, "bytes_freed": 0, "aborted_reason": "",
           "skipped": 0, "errors": 0, "blocked": 0, "categories": {},
           # F2: поле присутствует во ВСЕХ ответах, включая пустой план и
           # fail-closed abort (ранние return) — контракт API не зависит от
           # того, дошло ли исполнение до deploy-ротации.
           "deploy_pruned": 0}
    items = list(plan or [])
    if not items:
        # MCA-17: пустой план — честный silent (чистить нечего, не skip
        # политики и не успех удаления).
        _emit_retention("silent", usage_json={"candidates": 0})
        return out
    scan_dirs = list(dirs) if dirs else sorted(
        {str(Path(item["path"]).parent) for item in items})
    if verify:
        # P0-PROD-DISK-01: удаляемые деплой-копии тоже не подтверждают verify —
        # страховкой считается только свежий daily/safety-бэкап.
        delete_paths = {str(item.get("path")) for item in items
                        if item.get("category") in
                        ("db_backup", "deploy_backup")}
        if not _valid_fresh_backups(scan_dirs, exclude=delete_paths):
            logger.warning("[disk_retention] cleanup aborted — no valid fresh "
                           "db backup (fail-closed)")
            out["aborted_reason"] = "no_valid_backup"
            # MCA-17: fail-closed-отказ — skip с существующим кодом §17.2.
            _emit_retention("skipped",
                            reason_code="cleanup_deferred_dependency_unverified",
                            usage_json={"candidates": len(items)})
            return out
    for item in items:
        path = Path(str(item.get("path")))
        category = str(item.get("category") or "other")
        if not path.exists():
            out["skipped"] += 1
            continue
        # High/R2: деструктивный примитив НЕ доверяет входному плану —
        # повторно классифицируем каждый файл и блокируем immutable.
        try:
            real_category = classify(path)
        except Exception:
            real_category = "immutable"          # fail-closed на любом сомнении
        if real_category == "immutable":
            out["blocked"] += 1
            logger.warning("[disk_retention] cleanup blocked immutable | "
                           "name=%s", path.name)
            continue
        try:
            size = _size(path)
            path.unlink()
            if real_category == "deploy_backup":
                # WAL/SHM удалённой деплой-копии — не оставляем сиротами.
                size += _drop_sidecars(path)
            out["deleted"] += 1
            out["bytes_freed"] += size
            bucket = out["categories"].setdefault(category, {"count": 0, "bytes": 0})
            bucket["count"] += 1
            bucket["bytes"] += size
        except FileNotFoundError:
            out["skipped"] += 1
        except OSError:
            out["errors"] += 1
            logger.warning("[disk_retention] cleanup unlink failed | name=%s",
                           path.name)
    # P0-PROD-DISK-01: enforce deploy-политики на фактическом пути очистки.
    # `deploy_pruned` уже инициализирован в `out` (F2) — здесь только накопление.
    for entry in scan_dirs:
        try:
            out["deploy_pruned"] += len(
                prune_deploy_backups(entry, keep=DEPLOY_BACKUP_KEEP))
        except Exception:
            logger.warning("[disk_retention] deploy prune failed | dir=%s",
                           entry, exc_info=True)
    logger.info("[disk_retention] cleanup done | deleted=%d freed=%d "
                "skipped=%d blocked=%d deploy_pruned=%d", out["deleted"],
                out["bytes_freed"], out["skipped"], out["blocked"],
                out["deploy_pruned"])
    # MCA-17 (`maintenance.retention`): терминал + счётчики файлов/байт
    # (usage_json — whitelist-поле контракта §17.1).
    _emit_retention(
        "failed" if out["errors"] else "success",
        level="WARN" if out["errors"] else "INFO",
        usage_json={"deleted": out["deleted"],
                    "bytes_freed": out["bytes_freed"],
                    "skipped": out["skipped"],
                    "blocked": out["blocked"],
                    "errors": out["errors"]})
    return out


# ── прогноз (T-2263) ────────────────────────────────────────────────────────

def forecast_monthly(dirs, *, window_days: int = 30, now: float | None = None) -> dict:
    """Прогноз расхода диска (T-2263) — методика зафиксирована.

    Состав: суммируются размеры ВСЕХ файлов (включая immutable-историю —
    именно она основной драйвер роста, её исключение занизило бы прогноз),
    чей mtime попадает в окно `window_days`.
    Интервал: `span_days = min(window_days, max(MIN_FORECAST_SPAN_DAYS,
    now - самый старый свежий mtime))` — защита от деления на ~0.
    `bytes_per_day = recent_bytes / span_days`;
    `projected_30d = bytes_per_day × 30` (линейная экстраполяция).
    Детерминирован на фикстурах; `immutable_bytes`/`files` — для объяснимости."""
    now_ts = float(now if now is not None else time.time())
    window_days = max(1, int(window_days or 30))
    cutoff = now_ts - window_days * 86400.0
    recent = 0
    immutable_bytes = 0
    files = 0
    oldest = None
    for path in _iter_files(dirs):
        mtime = _mtime_ns(path) / 1_000_000_000
        if mtime < cutoff:
            continue
        size = _size(path)
        recent += size
        files += 1
        if classify(path) == "immutable":
            immutable_bytes += size
        oldest = mtime if oldest is None else min(oldest, mtime)
    method = ("sum_sizes_of_files_modified_within_window / "
              "max(MIN_FORECAST_SPAN_DAYS, observed_span)")
    if not recent or oldest is None:
        return {"bytes_per_day": 0, "projected_30d": 0, "recent_bytes": 0,
                "immutable_bytes": 0, "files": 0, "span_days": 0.0,
                "window_days": window_days, "method": method}
    span_days = min(float(window_days),
                    max(MIN_FORECAST_SPAN_DAYS, (now_ts - oldest) / 86400.0))
    per_day = recent / span_days
    return {
        "bytes_per_day": int(per_day),
        "projected_30d": int(per_day * 30),
        "recent_bytes": recent,
        "immutable_bytes": immutable_bytes,
        "files": files,
        "span_days": round(span_days, 3),
        "window_days": window_days,
        "method": method,
    }


def human_bytes(size: int) -> str:
    """Человекочитаемый размер (для CLI-вывода; без секретов)."""
    value = float(size or 0)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024.0 or unit == "TiB":
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} TiB"


def day_stamp(ts: float | None = None) -> str:
    return datetime.datetime.fromtimestamp(
        ts if ts is not None else time.time()).strftime("%Y-%m-%d %H:%M:%S")


def log_retention_days() -> int:
    """Окно логов (дней) — политика владельца: 7 (ADR-1024-2 D4)."""
    try:
        days = int(getattr(settings, "LOG_RETENTION_DAYS", 7) or 7)
    except (TypeError, ValueError):
        days = 7
    return days if days >= 1 else 7


def journald_config_snippet() -> str:
    """Готовый journald-сниппет (логи — 7 дней) для применения @DevOps.

    Кладётся в `/etc/systemd/journald.conf.d/retention.conf`; см. runbook
    `docs/runbook-disk-retention.md`. Без секретов (R17)."""
    return ("[Journal]\n"
            f"MaxRetentionSec={log_retention_days()}d\n"
            "SystemMaxUse=500M\n")
