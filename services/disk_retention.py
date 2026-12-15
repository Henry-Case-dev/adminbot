"""F9 round 10.24 (ADR-1024-2) + 2026-12-15 single-copy backup policy.

Единый источник истины retention диска. Политика владельца (2026-12-15 §8,
развитие UPD3 №5):
  * На production VPS допускается не более **одной постоянной актуальной
    проверенной полной резервной копии Adminbot SQLite** (`local_database_current`
    + manifest). Ежедневные, pre-deploy, pre-migration, rollback и
    memory-rebuild safety-копии не образуют независимые пулы: это один
    unified full-copy набор, и старые legacy-копии удаляются после появления
    проверенной текущей.
  * Рабочая БД (`local_database.db`) и её `-wal`/`-shm` не матчатся ни одним
    паттерном и не считаются резервной копией.
  * `facts_*.txt` — 1 (пара к текущему снимку).
  * JSONL — окно 180 дней, но файлы с дампами/архивами истории сообщений
    (`imported_history_*.jsonl` и history-подобные) НЕПРИКОСНОВЕННЫ.
  * Логи — 7 дней (journald, применяет @DevOps).
  * Самостоятельные наборы данных (PostgreSQL dump, конфигурации, медиа и
    данные Vanilla Dream Radio, рабочие файлы вне backup-каталога) не
    попадают под SQLite full-copy паттерны и не удаляются.

Гарантии безопасности:
  * `apply_cleanup(verify=True)` fail-closed: без валидного свежего
    `*.db`/`*.db.zst`-бэкапа (не входящего в удаляемый набор) удаление
    отменяется целиком. Manifest-referenced current snapshot защищён и не
    попадает в план, пока manifest валиден.
  * WAL/SHM-компаньоны (`*.db-wal`/`*.db-shm`) удаляются ТОЛЬКО вместе с
    собственной удаляемой копией (точные имена, без широких масок).
  * IMMUTABLE-история защищена classify + content-sniff (fail-closed) +
    повторной проверкой перед unlink.
  * CLI по умолчанию dry-run; удаление — только с `--apply`.
  * R16/R17/R18: в логи/отчёт только имена, размеры, категории, счётчики.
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

# ── таксономия (единый full-copy набор) ───────────────────────────────────────

IMMUTABLE_PATTERNS = ("imported_history_*.jsonl",)
# Единый набор полных SQLite-копий Adminbot. `local_database_current.db` и
# `local_database_current.db.zst` — канонический единственный current
# snapshot; остальные имена — legacy-копии прежних механизмов, которые
# подчищаются после появления проверенного current.
DB_BACKUP_PATTERNS = (
    "local_database_*.db",
    "local_database_*.db.zst",
    "memory_rebuild_*.db",
    "memory_rebuild_*.db.zst",
)
MIGRATION_BACKUP_PATTERNS = ("pre_migration_*.db", "pre_migration_*.db.zst")
DEPLOY_BACKUP_PATTERNS = (
    "pre_t*.db", "pre_deploy_*.db", "predeploy-*.db",
    "pre_migration_*.db", "pre_deploy_*.db.zst", "predeploy-*.db.zst",
    "pre_migration_*.db.zst",
)
FULL_DB_BACKUP_PATTERNS = tuple(dict.fromkeys(
    DB_BACKUP_PATTERNS + DEPLOY_BACKUP_PATTERNS))
# Политика владельца 2026-12-15: один постоянный current snapshot, не два.
DEPLOY_BACKUP_KEEP = 1
DB_BACKUP_KEEP = 1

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


def is_full_db_backup_name(name: str) -> bool:
    """True for any full Adminbot SQLite backup copy filename (unified pool)."""
    return _matches_any(str(name or ""), FULL_DB_BACKUP_PATTERNS)


def _manifest_inspection(base: Path) -> tuple[dict | None, str]:
    """Validate manifest and protected snapshot content (READ-ONLY, fail-closed).

    Returns ``(manifest, "valid"|"absent"|"invalid")``.  A manifest is valid
    only when the full schema is correct AND the referenced file exists with
    matching size and actual SHA-256 (same-size corruption/substitution is
    rejected).  Missing manifest is ``absent`` (legacy policy); any malformed,
    missing-file, size-mismatch or checksum-mismatch manifest is ``invalid``
    and callers must not perform destructive pruning.
    """
    from services.backup_storage import (
        CURRENT_SNAPSHOT_MANIFEST, MAX_JSON_BYTES, sha256_file,
        validate_snapshot_manifest,
    )
    path = base / CURRENT_SNAPSHOT_MANIFEST
    if not path.exists() and not path.is_symlink():
        return None, "absent"
    try:
        if path.is_symlink() or path.stat().st_size > MAX_JSON_BYTES:
            return None, "invalid"
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError):
        return None, "invalid"
    manifest = validate_snapshot_manifest(data)
    if not manifest:
        return None, "invalid"
    filename = manifest["filename"]
    target = base / filename
    try:
        if target.is_symlink() or not target.is_file():
            return None, "invalid"
        if target.stat().st_size != int(manifest["size_bytes"]):
            return None, "invalid"
        if sha256_file(target) != manifest["sha256"]:
            return None, "invalid"
    except (OSError, TypeError, ValueError):
        return None, "invalid"
    return manifest, "valid"


def _manifest_paths_for_dir(base: Path) -> dict:
    """Backward-compatible helper: valid manifest dict or empty dict."""
    manifest, state = _manifest_inspection(base)
    return manifest if state == "valid" and manifest else {}


def _inspect_manifest_dirs(dirs) -> dict[str, tuple[dict | None, str]]:
    out: dict[str, tuple[dict | None, str]] = {}
    for entry in dirs or ():
        base = Path(entry)
        if base.is_dir():
            key = str(base)
            if key not in out:
                out[key] = _manifest_inspection(base)
    return out


def _protected_current_paths(dirs) -> set[str]:
    protected: set[str] = set()
    for base_key, (manifest, state) in _inspect_manifest_dirs(dirs).items():
        if state == "valid" and manifest:
            protected.add(str(Path(base_key) / manifest["filename"]))
    return protected


def _invalid_manifest_dirs(dirs) -> set[str]:
    return {
        base_key
        for base_key, (_, state) in _inspect_manifest_dirs(dirs).items()
        if state == "invalid"
    }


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


def _all_full_db_backups(dirs) -> list[Path]:
    """All full SQLite copies in `dirs`: one unified single-copy pool."""
    out: dict[str, Path] = {}
    for entry in dirs or ():
        base = Path(entry)
        if base.is_dir():
            for path in _collect(base, FULL_DB_BACKUP_PATTERNS):
                out[str(path)] = path
    return list(out.values())


def _all_db_backups(dirs) -> list[Path]:
    out: dict[str, Path] = {}
    for entry in dirs or ():
        base = Path(entry)
        if base.is_dir():
            for path in _collect(base, DB_BACKUP_PATTERNS):
                out[str(path)] = path
    return list(out.values())


def _all_deploy_backups(dirs) -> list[Path]:
    """Legacy helper: full copy pool (kept for callers/tests)."""
    return _all_full_db_backups(dirs)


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
    """Exact WAL/SHM/journal companions of one DB copy (never a mask)."""
    return [Path(f"{path}{suffix}") for suffix in ("-wal", "-shm", "-journal")]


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

def _prune_full_backups(directory, *, keep: int = 1) -> list[str]:
    """Enforce at most one permanent current full SQLite copy in `directory`.

    Manifest failure semantics are fail-closed:
      * valid manifest (schema + size + actual SHA-256 verified): the
        referenced current snapshot is protected and all other legacy full
        copies are removed;
      * no manifest: legacy policy protects the newest full copy and removes
        older duplicates, never deleting the only copy;
      * invalid/corrupted manifest: return [] without deleting anything.
    `keep` is hard-clamped to 1 by the owner single-copy policy.
    All legacy daily/migration/deploy/rebuild families share one pool; every
    other full copy and its exact WAL/SHM/journal sidecars are removed.
    Non-SQLite datasets (PG dumps, config dirs, facts, media, radio data,
    live DB/WAL/SHM) never match patterns and stay untouched.
    """
    if not _retention_enabled():
        logger.info("[disk_retention] prune_db_backups skipped (disabled)")
        return []
    base = Path(directory)
    if not base.is_dir():
        return []
    manifest, state = _manifest_inspection(base)
    if state == "invalid":
        logger.warning("[disk_retention] prune aborted — current manifest or "
                       "snapshot verification failed | dir=%s", base)
        return []
    if keep and int(keep) != 1:
        logger.info("[disk_retention] keep=%s clamped to 1 by single-copy "
                    "policy", keep)
    files = _collect(base, FULL_DB_BACKUP_PATTERNS)
    if not files:
        return []
    protected: set[str] = set()
    if state == "valid" and manifest:
        protected.add(str(base / manifest["filename"]))
    keep_paths = [p for p in files if str(p) in protected]
    if not keep_paths:
        keep_paths = [max(_newest_last(files),
                          key=lambda p: (_mtime_ns(p), p.name))]
    keep_set = {str(p) for p in keep_paths}
    removed: list[str] = []
    for old in _newest_last(files):
        if str(old) in keep_set:
            continue
        try:
            old.unlink()
            removed.append(str(old))
            logger.info("[disk_retention] full backup rotated out | name=%s",
                        old.name)
            _drop_sidecars(old)
        except OSError:
            logger.warning("[disk_retention] full backup unlink failed | "
                           "name=%s", old.name)
    return removed


def prune_db_backups(directory, *, keep: int = 1) -> list[str]:
    """Unified single-current full-copy rotation (all legacy families)."""
    return _prune_full_backups(directory, keep=keep)


def prune_migration_backups(directory, *, keep: int = 1) -> list[str]:
    """Legacy compatibility alias: migration copies join the single pool."""
    return _prune_full_backups(directory, keep=keep)


def prune_deploy_backups(directory, *, keep: int = DEPLOY_BACKUP_KEEP) -> list[str]:
    """Legacy compatibility alias: deploy copies join the single pool."""
    return _prune_full_backups(directory, keep=keep)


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

    Full SQLite copies are one unified pool: a valid manifest-referenced
    current snapshot (verified by full schema + size + actual SHA-256) is
    protected; otherwise the newest copy is kept. An invalid/corrupted
    manifest makes the plan fail-closed empty (no destructive plan proposed).
    `facts_*.txt` keeps one; non-history JSONL older than the window are
    candidates. Working DB/WAL/SHM and non-SQLite datasets are never matched.
    """
    if not _retention_enabled():
        return []
    inspections = _inspect_manifest_dirs(dirs)
    invalid = [base for base, (_, state) in inspections.items()
               if state == "invalid"]
    if invalid:
        logger.warning("[disk_retention] cleanup plan deferred — current "
                       "manifest/snapshot verification failed | dirs=%d",
                       len(invalid))
        return []
    plan: list[dict] = []
    full_files = _all_full_db_backups(dirs)
    protected = {
        str(Path(base) / manifest["filename"])
        for base, (manifest, state) in inspections.items()
        if state == "valid" and manifest
    }
    if full_files:
        keep_paths = [p for p in full_files if str(p) in protected]
        if not keep_paths:
            keep_paths = [max(_newest_last(full_files),
                              key=lambda p: (_mtime_ns(p), p.name))]
        keep_set = {str(p) for p in keep_paths}
        for old in _newest_last(full_files):
            if str(old) in keep_set:
                continue
            category = classify(old)
            if category not in ("db_backup", "deploy_backup"):
                category = "db_backup"
            plan.append(_plan_item(old, category,
                                   "single_current_backup_policy"))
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
    """Fresh usable full backups not scheduled for deletion (fail-closed).

    A manifest-referenced current snapshot counts only after full manifest
    validation and actual SHA-256 verification in `_manifest_inspection`.
    Legacy `.db` copies count only when no manifest exists in that directory
    and the file is non-empty/fresh; unreferenced `.db.zst` never counts.
    """
    now = time.time()
    valid: list[Path] = []
    inspections = _inspect_manifest_dirs(dirs)
    for base_key, (manifest, state) in inspections.items():
        base = Path(base_key)
        if state == "invalid":
            continue
        if state == "valid" and manifest:
            path = base / manifest["filename"]
            if str(path) in exclude or _size(path) <= 0:
                continue
            age_days = (now - (_mtime_ns(path) / 1_000_000_000)) / 86400.0
            if age_days <= FRESH_BACKUP_DAYS:
                valid.append(path)
            continue
        if state == "absent":
            for path in _collect(base, FULL_DB_BACKUP_PATTERNS):
                if str(path) in exclude:
                    continue
                if _size(path) <= 0:
                    continue
                if path.name.endswith(".db.zst"):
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
    После плана исполняется единая ротация (`prune_db_backups`, один current
    snapshot): для полного плана это no-op, но она добирает sidecar-файлы
    удалённых копий и частично поданный план, т.е. lifecycle не зависит от
    вызывающего. При `verify=True` отказ (нет свежего бэкапа) приоритетнее:
    до abort ничего не удаляется, включая legacy-копии.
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
    inspections = _inspect_manifest_dirs(scan_dirs)
    if any(state == "invalid" for _, state in inspections.values()):
        logger.warning("[disk_retention] cleanup aborted — current manifest/"
                       "snapshot verification failed (fail-closed)")
        out["aborted_reason"] = "current_backup_unverified"
        _emit_retention("skipped",
                        reason_code="cleanup_deferred_dependency_unverified",
                        usage_json={"candidates": len(items)})
        return out
    protected_current = {
        str(Path(base) / manifest["filename"])
        for base, (manifest, state) in inspections.items()
        if state == "valid" and manifest
    }
    if verify:
        # Удаляемые full-копии (daily/legacy deploy/migration/rebuild) не
        # подтверждают verify — страховкой считается только свежий валидный
        # снимок, не входящий в удаляемый набор.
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
        if str(path) in protected_current:
            out["blocked"] += 1
            logger.warning("[disk_retention] cleanup blocked protected "
                           "current snapshot | name=%s", path.name)
            continue
        try:
            size = _size(path)
            path.unlink()
            if real_category in ("deploy_backup", "db_backup"):
                # WAL/SHM/journal companions of ANY removed full copy (both
                # legacy deploy and legacy db families) — no orphan sidecars.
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
            out["deploy_pruned"] += len(prune_db_backups(entry, keep=1))
        except Exception:
            logger.warning("[disk_retention] full-backup prune failed | dir=%s",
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
