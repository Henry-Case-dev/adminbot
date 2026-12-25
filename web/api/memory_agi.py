"""Раунд 9 (AGI Memory, spec §3.6.2, T-829/F2) — REST «Сон»/«Ностальгия».

APIRouter (prefix="/api"): эндпоинты аудита и ручного запуска воркеров
памяти. DI — services.lore_runtime (Q2): SQLite-часть через get_lore_db(),
воркеры — get_dream_worker()/get_nostalgia_worker() (компонент не
установлен → 503, fail-open NFR-4).

Права (spec §3.6.2, консервативно): ручной запуск/мягкое удаление/protect —
ТОЛЬКО глобальный admin; GET-логи/списки — глобальный admin
(moderator-выдачи НЕ расширяем, известные роли не трогаем). MOD-ACL-UX-01
(M1): проверка — канонная `web/api/deps.user_is_global_admin` (role_type
`global_admin` / legacy-роль admin / wildcard), а не локальная копия.

Коды по конвенции 84.5: 401 (нет initData) / 403 / 404 (belief нет/не
kind='belief') / 409 (already_running — воркер уже бежит) / 422
(валидация) / 503 (PG/компонент/БД недоступны — fail-open).

Контракт (spec §3.6.2; D-8: POST /api/memory/nostalgia/test НЕ реализуем):
  * POST /api/memory/dream/run {chat_id?} → 202 {status: started} |
    409 {detail:{code: already_running}} — ручной run_once: окно 4–6
    игнорирует (D-5), флаг memory.dream_enabled НЕ требуется, бюджеты
    соблюдаются; асинхронный ответ (до 5 кластеров × минуты — таймаут
    API не ждём);
  * GET  /api/memory/dream/beliefs?chat_id=&limit= → последние beliefs;
  * DELETE /api/memory/dream/beliefs/{id} → мягкое удаление (D-7);
  * POST /api/memory/dream/beliefs/{id}/protect → в protected_facts чата;
  * GET  /api/memory/dream/log?limit= → строки memory_dream_log (аудит);
  * GET  /api/memory/nostalgia/log?chat_id=&limit= → nostalgia_log.
Плоские алиасы формы F2-сессии: POST /api/memory/dream (как /dream/run),
GET /api/memory/dream?limit= (beliefs+log одним ответом).
"""
import asyncio
import datetime
import json
import logging
import shutil
import time
from pathlib import Path
from typing import Annotated

from aiogram.utils.web_app import WebAppUser
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from config.settings import settings
from services import hot_config as hot
from services import lore_runtime
from services import mca_gates
from services.worker_settings import (
    resolve_setting_cached,
    resolve_setting_with_source,
)
from web.api.deps import get_cache, get_tma_user, user_is_global_admin

logger = logging.getLogger(__name__)

memory_router = APIRouter()

_DREAM_LOG_LIMIT_MAX = 500     # потолок строк лога «снов» (422-гейт Query)
_NOSTALGIA_LOG_LIMIT_MAX = 500
_BELIEF_LIMIT_MAX = 200

# F2 sleep-manual-cascade-badges (spec §4.5, ADR-1018-2 D5, T-1719):
# таймаут одного прогона Сна/Глубокого сна — код-константа (каталог-Δ=0).
# При `running` вне окна расписания `active_until = now + timeout`, чтобы
# бейдж показывал «Сон до HH:MM», а не терял активную фазу (active_until=null).
_DREAM_RUN_TIMEOUT_SECONDS = 900


def _badge_active_until(running: bool, in_window: bool,
                        window_end_epoch: int, now: float, *,
                        manual: bool = False) -> int | None:
    """F2 (spec §4.5): `active_until` для бейджа фазы.

    * running в окне → min(конец окна, now+timeout) — не «переживаем» окно;
    * running вне окна И ручной прогон → now+timeout — раньше было None;
    * running вне окна, но авто-тик (S10.18-23) → None: транзиентная работа
      планового тика не должна показывать «ручной прогон»/растягивать бейдж;
    * не running в окне → конец окна (как Ф5);
    * иначе → None."""
    timeout_at = int(now) + _DREAM_RUN_TIMEOUT_SECONDS
    if running:
        if in_window:
            return min(int(window_end_epoch), timeout_at)
        return timeout_at if manual else None
    if in_window:
        return int(window_end_epoch)
    return None

# F5 (cognition-dashboard-round1013, spec §3.3): серверные лимиты графа —
# код-константы (каталог-Δ=0), предохранитель Canvas на Android (ADR-1013-2).
# F3 (graph-density-scoring-stoplist-round1018, ADR-1018-3 D5, T-1773): cap
# поднят до плотности 500–800 узлов (seeds 150, cap 800/2400). Каталог-Δ=0.
GRAPH_MAX_NODES = 800
GRAPH_MAX_EDGES = 2400
# F3: сиды — топ-150 по Σ importance (STOP_LIST центров + ×2 за Убеждение/
# Парадигму обрабатывает сам graph_snapshot).
GRAPH_SEED_NODES = 150
_TIMELINE_LIMIT_MAX = 100


def _tz(name: str | None):
    """ZoneInfo с фолбэком UTC (не роняем API из-за кривого TZ)."""
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(str(name or "UTC"))
    except Exception:
        return datetime.timezone.utc


def _next_hour_epoch(hour: int, tz_name: str | None,
                     now: float | None = None) -> int:
    """Ближайший epoch момента HH:00:00 в TZ (следующее наступление часа).
    Используется как next_wake/next_run (spec §3.2: окно 4–6 + TZ)."""
    tz = _tz(tz_name)
    now = now if now is not None else time.time()
    local = datetime.datetime.fromtimestamp(now, tz)
    target = local.replace(hour=int(hour) % 24, minute=0, second=0,
                           microsecond=0)
    if target <= local:
        target += datetime.timedelta(days=1)
    return int(target.timestamp())


def _local_day_start(now: float | None, tz_name: str | None) -> int:
    """Epoch начала локальных суток (для суточных лимитов сна)."""
    tz = _tz(tz_name)
    now = now if now is not None else time.time()
    local = datetime.datetime.fromtimestamp(now, tz)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return int(start.timestamp())


def _local_hour(now: float, tz_name: str | None) -> int:
    """Локальный час (0..23) в TZ имени `tz_name` (fail-open UTC)."""
    local = datetime.datetime.fromtimestamp(now, _tz(tz_name))
    return int(local.hour)


def _in_hour_window(now_hour: int, start_hour: int, end_hour: int) -> bool:
    """Попал ли час в окно `[start, end)` с учётом wrap через полночь.

    F5 (status-graph-ui-relocation-round1015, spec §3а): оконная семантика
    бейджей Сна. `start == end` → пустое окно (False). Пример: окно 23–6 и
    now=01 → True; окно 4–6 и now=6 → False (end исключителен). Чистый
    хелпер — каталог-Δ=0."""
    start_hour = int(start_hour) % 24
    end_hour = int(end_hour) % 24
    now_hour = int(now_hour) % 24
    if start_hour == end_hour:
        return False
    if start_hour < end_hour:
        return start_hour <= now_hour < end_hour
    return now_hour >= start_hour or now_hour < end_hour


# ── Pydantic-модели ─────────────────────────────────────────────────────────

class DreamRunRequest(BaseModel):
    """POST /api/memory/dream/run: chat_id None → все чаты-кандидаты."""
    chat_id: int | None = Field(default=None)


# ── helpers: права и компоненты ─────────────────────────────────────────────

def _require_global_admin(request: Request, user: WebAppUser) -> None:
    """403 — юзер не глобальный admin (spec §3.6.2: только admin).

    MOD-ACL-UX-01 (M1): единственный источник истины — канонная проверка
    `web/api/deps.user_is_global_admin` (role_type `global_admin`,
    legacy-роль `admin`, wildcard). Локальная копия сравнивала только имя
    роли и отдавала 403 пользователю с `role_type=global_admin` без строки
    `admin` (false-403 владельца на Vector Memory / Embeddings).

    Shortcut `settings.ADMIN_USER_ID` сохранён как сервисное правило
    (services/chat_access.is_admin: владелец — админ всегда, в т.ч. когда
    кэш ролей не инициализирован); выдачи не сужаем.
    """
    tid = getattr(user, "id", None)
    if tid is not None and int(tid) == int(settings.ADMIN_USER_ID):
        return
    if not user_is_global_admin(get_cache(request), tid):
        request.state.tma_deny_reason = "not_global_admin"
        request.state.guard_path = "web.api.memory_agi._require_global_admin"
        raise HTTPException(status_code=403, detail="permission denied")


def _db_or_503():
    """SQLite DatabaseService из lore_runtime (Q2); None → 503."""
    db = lore_runtime.get_lore_db()
    if db is None:
        raise HTTPException(
            status_code=503,
            detail="база памяти недоступна (не инициализирована)")
    return db


def _storage_metrics(db) -> dict:
    """F7/ADR-1019-6 D4: размер БД и свободное место (только числа, R17).

    Fail-open: ошибка stat/disk_usage → нули (health не падает)."""
    db_size = 0
    disk_free = 0
    try:
        path = Path(db.db_path)
        if str(path) and str(path) != ":memory:" and path.exists():
            db_size = int(path.stat().st_size)
            usage = shutil.disk_usage(str(path.parent or "."))
            disk_free = int(usage.free)
    except Exception:
        logger.debug("[memory_api] storage metrics unavailable — zeros",
                     exc_info=True)
    return {
        "db_size_bytes": db_size,
        "db_size_mb": round(db_size / (1024 * 1024), 2),
        "disk_free_bytes": disk_free,
    }


# D-5 (ревью Батча E): `count_smart_messages` — полный COUNT по ~2M строк;
# TTL-кэш счётчиков здоровья (60с), чтобы не сканировать таблицу на каждый
# GET /api/memory/health. `storage` (stat/disk_usage) считается всегда.
_HEALTH_COUNT_TTL = 60.0
_health_count_cache: dict = {}          # "counts" -> (db, ts, payload)


def _health_counts_cached(db):
    entry = _health_count_cache.get("counts")
    if entry is not None:
        c_db, ts, payload = entry
        if c_db is db and (time.monotonic() - ts) < _HEALTH_COUNT_TTL:
            return payload
    return None


def _health_counts_store(db, payload) -> None:
    _health_count_cache["counts"] = (db, time.monotonic(), payload)


def _json_list(value) -> list:
    """JSON-строка/None → list (source_ids; кривое — пусто, fail-open)."""
    if isinstance(value, list):
        return value
    if not value:
        return []
    try:
        loaded = json.loads(str(value))
    except (ValueError, TypeError):
        return []
    return loaded if isinstance(loaded, list) else []


def _json_dict(value) -> dict:
    """JSON-строка/None → dict (belief_meta/meta; кривое — пусто)."""
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        loaded = json.loads(str(value))
    except (ValueError, TypeError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _belief_out(row: dict) -> dict:
    """Нормализация строки belief для TMA (source_ids/belief_meta — JSON).
    F2/T-1430 (spec §3): + archived/base_weight/archived_at — R17-safe
    (только метаданные; ни ключей, ни эмбеддингов).
    F3/T-1442 (spec §6): + is_paradigm — мета-факт глубокого сна."""
    status = row.get("status")
    meta = _json_dict(row.get("belief_meta"))
    is_paradigm = meta.get("type") == "paradigm"
    return {
        "id": int(row["id"]),
        "chat_id": int(row["chat_id"]),
        "fact": row["fact"],
        "weight": float(row["weight"] or 0.0),
        "importance": int(row["importance"] or 0),
        "source_ids": _json_list(row.get("source_ids")),
        "belief_meta": meta,
        "status": status,
        "archived": status == "archived_belief",
        "is_paradigm": is_paradigm,
        # F5 (spec §3.1): явный тип ленты для UI-фильтров (belief|paradigm).
        "type": "paradigm" if is_paradigm else "belief",
        "base_weight": meta.get("base_weight"),
        "archived_at": meta.get("archived_at"),
        "supersedes": row.get("supersedes"),
        "created_at": int(row["created_at"] or 0),
    }


def _dream_skip_origin(row: dict) -> str:
    """Origin of a skip/deep-skip row without rewriting historical rows.

    Old code wrote a disabled feature-gate skip as ``budget_skip`` with no
    cluster/source ids; memory diagnostics classifies that same row as
    ``legacy_gate_skip``. Carry the distinction into the row for honest UI.
    """
    status = str(row.get("status") or "")
    if status == "gate_disabled":
        return "gate_disabled"
    if (status == "budget_skip"
            and str(row.get("kind") or "") == "skipped"
            and row.get("cluster_id") is None):
        return "legacy_gate_skip"
    if status == "budget_skip":
        return "budget"
    return ""


def _dream_log_out(row: dict) -> dict:
    """Строка memory_dream_log для TMA (source_ids — JSON-массив id)."""
    return {
        "id": int(row["id"]),
        "chat_id": int(row["chat_id"]),
        "run_at": int(row["run_at"] or 0),
        "kind": row.get("kind"),
        "cluster_id": row.get("cluster_id"),
        "source_ids": _json_list(row.get("source_ids")),
        "belief_id": row.get("belief_id"),
        "tokens": int(row.get("tokens") or 0),
        "status": row.get("status"),
        "skip_origin": _dream_skip_origin(row),
    }


def _nostalgia_log_out(row: dict) -> dict:
    """Строка nostalgia_log для TMA (meta — JSON-объект с reason)."""
    return {
        "id": int(row["id"]),
        "chat_id": int(row["chat_id"]),
        "ts": int(row["ts"] or 0),
        "kind": row.get("kind"),
        "fact_id": row.get("fact_id"),
        "status": row.get("status"),
        "meta": _json_dict(row.get("meta")),
    }


# ── POST /api/memory/dream/run (ручной запуск «синтеза сейчас») ─────────────

def _launch_dream(chat_id: int | None, deep: bool = False):
    """Запуск DreamWorker.run_once в фоне: воркер не установлен → 503;
    уже бежит → 409 {code: already_running}; иначе 202 {status: started}
    (асинхронный ответ — LLM-прогон до 5 кластеров занимает минуты).
    F3 (spec §8): deep=True — ручной прогон ГЛУБОКОГО сна (staged rollout)."""
    worker = lore_runtime.get_dream_worker()
    if worker is None:
        raise HTTPException(status_code=503,
                            detail="DreamWorker недоступен (не инициализирован)")
    if getattr(worker, "running", False):
        raise HTTPException(status_code=409,
                            detail={"code": "already_running"})
    asyncio.create_task(worker.run_once(chat_id, deep=deep))
    return JSONResponse(status_code=202,
                        content={"status": "started", "deep": bool(deep)})


@memory_router.post("/memory/dream/run")
async def dream_run(
    payload: DreamRunRequest | None = None,
    request: Request = None,
    user: Annotated[WebAppUser, Depends(get_tma_user)] = None,
    deep: Annotated[bool, Query()] = False,
):
    """Ручной запуск «сна» (spec §3.6.2): 202/409; только глобальный admin.
    F3 (spec §8): ?deep=1 — ручной прогон глубокого сна."""
    _require_global_admin(request, user)
    chat_id = payload.chat_id if payload is not None else None
    return _launch_dream(chat_id, deep=deep)


# POST /api/memory/dream (плоский алиас формы F2: body {chat_id?})
@memory_router.post("/memory/dream")
async def dream_run_flat(
    payload: DreamRunRequest | None = None,
    request: Request = None,
    user: Annotated[WebAppUser, Depends(get_tma_user)] = None,
    deep: Annotated[bool, Query()] = False,
):
    """Алиас POST /api/memory/dream/run (тело {chat_id?: int|null})."""
    _require_global_admin(request, user)
    chat_id = payload.chat_id if payload is not None else None
    return _launch_dream(chat_id, deep=deep)


# ── GET /api/memory/dream/beliefs ───────────────────────────────────────────

@memory_router.get("/memory/dream/beliefs")
async def dream_beliefs(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: Annotated[int | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=_BELIEF_LIMIT_MAX)] = 50,
    status: Annotated[str, Query()] = "all",
    kind: Annotated[str, Query(pattern="^(belief|paradigm|all)$")] = "all",
):
    """Последние beliefs (kind='belief', DESC по id; spec §3.6.2):
    chat_id — фильтр чата, limit — потолок строк. F2/T-1430 (spec §3):
    status — 'confirmed' | 'archived_belief' | 'all' (дефолт all).
    F5/T-1449 (spec §3.1): kind — 'belief' (обычные убеждения) |
    'paradigm' (мета-факты глубокого сна) | 'all' (дефолт)."""
    _require_global_admin(request, user)
    db = _db_or_503()
    status_filter = None if status in (None, "", "all") else str(status)
    belief_type = None if kind in (None, "", "all") else str(kind)
    try:
        rows = await db.list_recent_beliefs(
            chat_id=chat_id, limit=limit, status=status_filter,
            belief_type=belief_type)
    except Exception:
        logger.warning("[memory_api] beliefs read failed — fail-open (пусто)",
                       exc_info=True)
        rows = []
    return [_belief_out(r) for r in rows]


# ── GET /api/memory/dream/chain (mca-06 T-4718, spec §8.2, A14) ─────────────

@memory_router.get("/memory/dream/chain")
async def dream_chain(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    fact_id: Annotated[int, Query(ge=1)],
    chat_id: Annotated[int | None, Query()] = None,
):
    """Read-only раскрытие цепочки парадигмы (A14, spec §8.2): парадигма →
    основания/якоря → факты/эпизоды → сообщения `(chat_id, tg_message_id)`
    mca-03 + delta «старый → новый вывод».

    Extension существующего `/api/memory/dream*` (второй API не создаётся).
    REUSE provenance v17. Fail-open: ошибка чтения → пустая цепочка, не 500."""
    _require_global_admin(request, user)
    db = _db_or_503()
    from services import mca_dream_evidence as _evidence
    try:
        return await _evidence.expand_chain(
            db, chat_id=chat_id, fact_id=int(fact_id))
    except Exception:
        logger.warning("[memory_api] dream chain failed — fail-open",
                       exc_info=True)
        return {"chat_id": chat_id, "fact_id": int(fact_id), "anchors": [],
                "messages": [], "delta": None, "truncated": False}

@memory_router.get("/memory/health")
async def memory_health_summary(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Счётчики охлаждения/воскрешения убеждений (spec §3): активные/архив,
    воскрешения, прогоны decay, время последнего прогона. R17-safe —
    только числа. Fail-open: ошибка БД → нули (не 500).

    F7/T-1840 (R16, аддитивно): `facts_overdue`, `facts_unconfirmed`,
    `smart_messages_total`, `deep_sleep_runs_total`, `storage`
    ({db_size_bytes, db_size_mb, disk_free_bytes}) — существующие ключи
    сохранены."""
    _require_global_admin(request, user)
    db = _db_or_503()
    cached = _health_counts_cached(db)
    if cached is not None:
        (counts, resurrections, decay_runs, last_decay, overdue,
         unconfirmed, smart_total, deep_runs) = cached
    else:
        try:
            counts = await db.count_beliefs_by_status()
            resurrections = await db.count_dream_log(0, kind="resurrect")
            decay_runs = await db.count_dream_log(0, kind="decay_run")
            last_decay = await db.last_decay_run()
            overdue = await db.count_overdue_facts()
            unconfirmed = await db.count_unconfirmed_facts()
            smart_total = await db.count_smart_messages()
            deep_runs = await db.count_dream_log(0, kind="deep_run")
            _health_counts_store(
                db, (counts, resurrections, decay_runs, last_decay, overdue,
                     unconfirmed, smart_total, deep_runs))
        except Exception:
            logger.warning("[memory_api] memory health failed — нули",
                           exc_info=True)
            counts, resurrections, decay_runs, last_decay = {}, 0, 0, None
            overdue, unconfirmed, smart_total, deep_runs = 0, 0, 0, 0
    return {
        "beliefs_active": int(counts.get("confirmed", 0)),
        "beliefs_archived": int(counts.get("archived_belief", 0)),
        "resurrections_total": int(resurrections),
        "decay_runs_total": int(decay_runs),
        "last_decay_at": last_decay,
        "facts_overdue": int(overdue),
        "facts_unconfirmed": int(unconfirmed),
        "smart_messages_total": int(smart_total),
        "deep_sleep_runs_total": int(deep_runs),
        "storage": _storage_metrics(db),
    }


# ── GET /api/memory/embeddings (ASAP-4 T-4411, spec §1 A.7 + §32/§63) ───────

@memory_router.get("/memory/embeddings")
async def memory_embeddings_panel(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Панели «Векторная память» и «Embedding provider» (spec §32): статус
    индексов по-русски, готовность, next attempt, источник поиска; provider/
    model, credentials=N (только алиасы), квота-группы, concurrency/batch,
    429 за 10 минут. Значения — из structured state (task_jobs + реестр
    поколений + embedding_quota_state v23), НЕ из логов (§61.12-инвариант).
    R17: ключей нет — только алиасы/алиас-группы. Fail-open: ошибка БД →
    shape-совместимый пустой ответ."""
    _require_global_admin(request, user)
    db = _db_or_503()
    empty = {"indexes": [], "lease": None}
    try:
        from services import embedding_control_plane as ecp
        vector_panel = await ecp.vector_memory_panel(db)
    except Exception:
        logger.warning("[memory_api] vector memory panel failed",
                       exc_info=True)
        vector_panel = empty
    try:
        from services import embedding_control_plane as ecp
        provider = ecp.provider_panel()
    except Exception:
        logger.warning("[memory_api] provider panel failed", exc_info=True)
        provider = {}
    # D10/T-5255 (incidental RCA §2.4): написанный `rebuild_status()` долго
    # не был подключён ни к одному API/UI — GraphRAG rebuild был невидим
    # владельцу. Расширение СУЩЕСТВУЮЩЕГО read-API (без нового роута, D17).
    rebuild: dict = {}
    try:
        from services.graphrag_rebuild import rebuild_status
        rebuild = await rebuild_status(db)
    except Exception:
        logger.warning("[memory_api] rebuild_status failed", exc_info=True)
        rebuild = {}
    # ASAP 8 F8 (§15.5/§28.19): text-only backlog (живые счётчики БД +
    # прогресс последнего backfill/re-probe). R17-safe (только счётчики).
    backlog: dict = {}
    try:
        backlog = await ecp.embeddings_backlog_panel(db)
    except Exception:
        logger.warning("[memory_api] embeddings backlog failed", exc_info=True)
        backlog = {}
    # EMBED-REBUILD-MECHANISM (аудит 23.10.2026): честное identity-состояние
    # индекса — «обслуживается / идёт перестройка / ТРЕБУЕТ перестройки»
    # (прод-факт: при смене embedding-провайдера панель молчала, а поиск жил
    # в FTS-only). Read-only, R17-safe (короткие fp/счётчики, без секретов).
    generation: dict = {}
    try:
        from services.graphrag_rebuild import generation_status
        generation = await generation_status(db)
    except Exception:
        logger.warning("[memory_api] generation status failed", exc_info=True)
        generation = {}
    # EMBED-IDENTITY-COMPAT (23.10.2026): аддитивный блок — как доказана
    # совместимость со старым индексом (MSI/допуск/метрики пробы). Никакого
    # нового роута и дополнительных запросов: данные уже в vector_memory.
    compat: dict = {}
    try:
        from services import embedding_control_plane as ecp
        per_index: dict = {}
        for item in (vector_panel.get("indexes") or []):
            block = item.get("compat") or None
            if not block:
                continue
            per_index[str(item.get("index") or "")] = block
        order = ("incompatible", "insufficient", "no_generation",
                 "source_empty", "compatible")
        # «Обслуживается ли память» считаем по индексам, у которых есть что
        # обслуживать: пустой источник/нет поколения не делают агрегат ложным
        # (иначе adopt графа при пустом smart_archive выглядел бы как провал).
        relevant = [b for b in per_index.values()
                    if str(b.get("state") or "") not in
                    ("no_generation", "source_empty")
                    or b.get("admission")]
        rel_states = [str(b.get("state") or "") for b in relevant]
        state = next((s for s in order if s in rel_states), None)
        worst = next((b for b in relevant
                      if str(b.get("state") or "") == state), {})
        canary = None
        primary = per_index.get("graph_facts_vec") or {}
        for cand in (primary.get("canary"), *[b.get("canary") for b in
                                              per_index.values()]):
            if cand and cand.get("mean") is not None:
                canary = cand
                break
        compat = {
            "adoption_enabled": bool(ecp.adoption_enabled()),
            "serviceable": bool(relevant) and all(
                bool(b.get("serviceable")) for b in relevant),
            "state": state,
            "class": worst.get("class"),
            "reason_code": worst.get("reason_code"),
            "action": worst.get("action"),
            "canary": canary,
            "indexes": per_index,
        }
    except Exception:
        logger.warning("[memory_api] compat block failed", exc_info=True)
        compat = {}
    return {"vector_memory": vector_panel, "provider": provider,
            "rebuild": rebuild, "backlog": backlog,
            "generation": generation, "compat": compat}


# ── MODEL-SWAP-01..05: смена embedding-модели в «Модели и подключения» ─────

class EmbeddingModelSwapBody(BaseModel):
    """Подтверждённая смена модели: target-модель и (опционально) размерность."""

    model: str = Field(default="", max_length=256)
    dim: int | None = Field(default=None, ge=1, le=65536)


class EmbeddingModelProbeBody(BaseModel):
    """Реальная проба выбранной модели: определяет фактическую размерность."""

    model: str = Field(default="", max_length=256)


async def _probe_target_dimension(model: str) -> dict:
    """F2: один реальный embeddings-вызов выбранной моделью.

    Использует существующий credential pool control plane (primary, затем
    fallback'и) и `llm_probe.probe_openai(kind="embeddings")`, который уже
    возвращает фактическую длину вектора. R17: наружу только alias/status/
    dims/latency, без ключей и тела ответа."""
    target = str(model or "").strip()
    if not target:
        return {"ok": False, "error": "model_required"}
    try:
        from services import embedding_control_plane as ecp
        from services import llm_probe
    except Exception:
        return {"ok": False, "error": "probe_unavailable"}
    try:
        pool = ecp.build_credential_pool()
    except Exception:
        pool = []
    usable = [c for c in pool if str(getattr(c, "api_key", "") or "")]
    if not usable:
        return {"ok": False, "error": "no_embedding_credential"}
    attempts = []
    for cred in usable:
        try:
            res = await llm_probe.probe_openai(
                cred.base_url, cred.api_key, model=target,
                kind="embeddings", timeout=20.0)
        except Exception as exc:
            attempts.append({"alias": cred.alias,
                             "status": type(exc).__name__})
            continue
        dims = res.get("dims")
        if res.get("ok") and dims:
            return {"ok": True, "dims": int(dims), "model": target,
                    "alias": cred.alias,
                    "latency_ms": res.get("latency_ms")}
        attempts.append({"alias": cred.alias,
                         "status": res.get("status") or "error"})
    return {"ok": False, "error": "dimension_probe_failed",
            "model": target, "attempts": attempts[:4]}



def _embedding_space_same(model_a: str, dims_a: int,
                          model_b: str, dims_b: int) -> bool:
    """Одно ли векторное пространство (MSI): провайдер/ключ/URL не входят."""
    try:
        from services import embedding_control_plane as ecp
        return (ecp.model_space_identity(model=model_a, dimension=dims_a)
                == ecp.model_space_identity(model=model_b, dimension=dims_b))
    except Exception:
        return str(model_a or "").strip().lower() == \
            str(model_b or "").strip().lower() and int(dims_a or 0) == \
            int(dims_b or 0)


async def _read_embedding_space(db) -> tuple[str, int, dict | None]:
    """(old_model, old_dims, active_row) — что реально построило live-векторы.

    Приоритет — обслуживаемый `graph_facts_vec`, затем `smart_archive`, затем
    configured-значения (индекса ещё нет)."""
    active = None
    for index_name in ("graph_facts_vec", "smart_archive"):
        try:
            row = await db.get_active_embedding_generation(index_name)
        except Exception:
            row = None
        if row is not None:
            active = row
            break
    current_model = str(hot.get("models.embedding_model_name",
                                settings.EMBEDDING_MODEL_NAME) or "")
    try:
        current_dims = int(hot.get("models.embedding_dim",
                                   settings.EMBEDDING_DIM) or 0)
    except Exception:
        current_dims = 0
    if active is not None:
        return (str(active.get("model") or current_model),
                int(active.get("dims") or current_dims or 0), active)
    return current_model, current_dims, None


@memory_router.get("/memory/embedding-change/preview")
async def memory_embedding_change_preview(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    model: str = Query(default="", max_length=256),
    dim: int | None = Query(default=None, ge=1, le=65536),
):
    """Предупреждение ДО сохранения: меняется ли векторное пространство.

    MODEL-SWAP-01: смена только провайдера/ключа/URL не попадает сюда (UI её
    не вызывает); даже при вызове canonical-MSI той же модели → false.
    MODEL-SWAP-02: реальная смена модели/размерности → old/new + причина."""
    _require_global_admin(request, user)
    db = _db_or_503()
    new_model = str(model or "").strip()
    if not new_model:
        new_model = str(hot.get("models.embedding_model_name",
                                settings.EMBEDDING_MODEL_NAME) or "")
    old_model, old_dims, active = await _read_embedding_space(db)
    try:
        from services import embedding_control_plane as ecp
        same_model = (ecp._canonical_model_name(old_model)
                      == ecp._canonical_model_name(new_model))
    except Exception:
        same_model = (str(old_model or "").strip().lower()
                      == str(new_model or "").strip().lower())
    # F2: размерность НОВОЙ модели нельзя выдавать за старую. Она либо задана
    # явно, либо определяется реальной пробой до подтверждения (UI probe).
    new_dims = int(dim or 0)
    if not new_dims and same_model:
        new_dims = int(old_dims or 0)
    dims_known = bool(new_dims)
    same = bool(same_model and dims_known
                and int(old_dims or 0) == int(new_dims))
    reason = ""
    if not same:
        if same_model and dims_known:
            reason = (
                f"Размерность векторов меняется: {old_dims} → {new_dims}. "
                "Векторы другой размерности нельзя использовать в одном "
                "поисковом пространстве — существующий индекс придётся "
                "перестроить новыми векторами.")
        elif not dims_known:
            reason = (
                f"Раньше индекс построила модель «{old_model}», выбрана "
                f"«{new_model}». Модель определяет векторное пространство. "
                "Размерность новой модели будет определена реальной пробой "
                "перед запуском перестройки; без неё перестройка не "
                "начинается. Исходная история, факты, эпизоды и архив не "
                "изменяются.")
        elif int(old_dims or 0) == int(new_dims):
            reason = (
                f"Раньше индекс построила модель «{old_model}», выбрана "
                f"«{new_model}». Даже при той же размерности ({new_dims}) "
                "векторы разных моделей образуют разные пространства и "
                "несопоставимы, поэтому производный векторный индекс нужно "
                "перестроить новой моделью. Нужна перестройка индекса; "
                "исходная история, факты, эпизоды "
                "и архив не изменяются.")
        else:
            reason = (
                f"Раньше индекс построила модель «{old_model}», выбрана "
                f"«{new_model}». Модель определяет векторное пространство, "
                f"поэтому старые векторы ({old_dims} измерений) несовместимы "
                f"с новыми ({new_dims}). Нужна перестройка производного "
                "векторного индекса; исходная история, факты, эпизоды и архив "
                "не изменяются.")
    return {
        "requires_rebuild": not same,
        "old_model": old_model,
        "old_dims": old_dims or None,
        "new_model": new_model,
        "new_dims": new_dims or None,
        "dimension_known": dims_known,
        "same_model": same_model,
        "reason": reason,
        "active_index": {
            "index": "graph_facts_vec" if active is not None else None,
            "generation": int((active or {}).get("generation") or 0) or None,
            "dims": int((active or {}).get("dims") or 0) or None,
        },
    }


@memory_router.post("/memory/embedding-change/probe")
async def memory_embedding_change_probe(
    request: Request,
    payload: EmbeddingModelProbeBody,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Определить фактическую размерность выбранной модели реальной пробой.

    F2: подтверждение смены модели не запускается с угаданной (старой)
    размерностью. Проба лёгкая (один `POST /embeddings`), автоматическая, и
    не является блокирующим workflow: неудача возвращает `ok=false`, UI
    требует явную размерность."""
    _require_global_admin(request, user)
    return await _probe_target_dimension(payload.model)


@memory_router.get("/memory/embedding-change")
async def memory_embedding_change_state(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Состояние смены модели: предупреждение/фоновая перестройка/прогресс.

    Read-only; источник истины — существующие поколения + `task_jobs`.
    MODEL-SWAP-03/04: показывает processed/total/ошибки/состояние и что
    старый индекс продолжает обслуживать память до переключения."""
    _require_global_admin(request, user)
    db = _db_or_503()
    configured_model = str(hot.get("models.embedding_model_name",
                                   settings.EMBEDDING_MODEL_NAME) or "")
    try:
        configured_dims = int(hot.get("models.embedding_dim",
                                      settings.EMBEDDING_DIM) or 0)
    except Exception:
        configured_dims = 0
    old_model, old_dims, active = await _read_embedding_space(db)
    pending = None
    try:
        from services.graphrag_rebuild import model_swap_state
        pending = await model_swap_state(db)
    except Exception:
        logger.warning("[memory_api] model swap state failed", exc_info=True)
    same = _embedding_space_same(old_model, old_dims,
                                 configured_model, configured_dims)
    return {
        "configured": {"model": configured_model,
                       "dims": configured_dims or None},
        "active_index": {
            "index": "graph_facts_vec" if active is not None else None,
            "model": old_model or None,
            "dims": old_dims or None,
            "generation": int((active or {}).get("generation") or 0) or None,
        },
        "same_space": bool(same),
        "pending": pending,
        "fallback_channels": ["FTS", "графовые связи", "эпизоды", "архив",
                              "оперативный контекст"],
    }


@memory_router.post("/memory/embedding-change/start")
async def memory_embedding_change_start(
    request: Request,
    payload: EmbeddingModelSwapBody,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Подтверждение смены: target-поколения + фоновая перестройка.

    Конфиг модели НЕ меняется до готовности (старый индекс продолжает
    обслуживать память); переключение выполняет фоновый rebuild-тик после
    проверки нового shadow. Повтор идемпотентен."""
    _require_global_admin(request, user)
    db = _db_or_503()
    try:
        from services.graphrag_rebuild import start_model_swap
        result = await start_model_swap(db, model=payload.model,
                                        dims=payload.dim)
        # F2: если размерность новой модели не задана, определяем её реальной
        # пробой и только затем запускаем. Неудача → 422 с понятной причиной
        # (doomed rebuild не стартует).
        if (not result.get("ok")
                and str(result.get("error") or "") == "dimension_required"):
            probe = await _probe_target_dimension(payload.model)
            if not probe.get("ok") or not probe.get("dims"):
                raise HTTPException(
                    status_code=422,
                    detail={"code": "dimension_required",
                            "message": (
                                "Не удалось определить размерность новой "
                                "модели автоматической пробой. Укажите "
                                "размерность вручную (целое число > 0) — без "
                                "неё перестройка не запускается."),
                            "probe": probe})
            result = await start_model_swap(db, model=payload.model,
                                            dims=int(probe["dims"]))
            result["dimension_probe"] = probe
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("[memory_api] model swap start failed", exc_info=True)
        raise HTTPException(
            status_code=503,
            detail={"code": "swap_start_failed",
                    "message": f"перестройка не запущена: "
                               f"{type(exc).__name__}"})
    if not result.get("ok"):
        code = str(result.get("error") or "swap_start_failed")
        raise HTTPException(status_code=422,
                            detail={"code": code,
                                    "message": "смена модели не запущена"})
    return result


@memory_router.post("/memory/embedding-change/cancel")
async def memory_embedding_change_cancel(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Отмена незавершённой перестройки; прежний индекс остаётся рабочим."""
    _require_global_admin(request, user)
    db = _db_or_503()
    from services.graphrag_rebuild import cancel_model_swap
    result = await cancel_model_swap(db)
    return result


@memory_router.post("/memory/embedding-change/resume")
async def memory_embedding_change_resume(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Возобновление после паузы/сбоя (durable-состояние, не рестарт с нуля)."""
    _require_global_admin(request, user)
    db = _db_or_503()
    from services.graphrag_rebuild import resume_model_swap
    result = await resume_model_swap(db)
    return result


# ── GET /api/memory/deep-sleep (F3/T-1442, spec §6/§8) ──────────────────────

# F8/ADR-1024-5 D3: единые R17-safe коды причин пустоты (spec §5.1).
#   * "unchanged" — LLM вернула `{"paradigms":[]}`/UNCHANGED (по промпту:
#     «связи нет или данных мало») → код `empty` (НЕ `duplicate`: `duplicate`
#     — это когда все кандидаты уже записаны ранее). Иначе Empty State врал бы
#     владельцу (см. review F1).
#   * "cooldown"/"daily_limit" оставлены для совместимости, но пре-LLM гейты
#     не пишут `deep_skip` (только `_trace_deep`) — в ленте они недостижимы
#     без записи в memory_dream_log. Ограничение зафиксировано в spec §5.1.
_DEEP_REASON_MAP = {
    "no_anchors": "no_anchors",
    "no_context": "no_context",
    "cooldown": "cooldown",
    "daily_limit": "daily_limit",
    "budget": "budget_skip",
    "budget_skip": "budget_skip",
    "unchanged": "empty",
    "duplicate": "duplicate",
    "error": "error",
    "ok": "ok",
    "written": "ok",
    "insufficient_evidence": "insufficient_evidence",
    "disabled": "master_off",
}


def _last_deep_reason(log) -> str | None:
    """Причина последней попытки глубокого сна по memory_dream_log.

    Принимает уже СКОУПИРОВАННЫЙ по чату лог (без fallback на чужие строки).
    Возвращает R17-safe код причины (spec §5.1) либо None (попыток нет)."""
    for row in (log or []):
        if not isinstance(row, dict):
            continue
        if str(row.get("kind") or "") not in ("deep_run", "deep_skip"):
            continue
        raw = str(row.get("status") or "").strip()
        if raw:
            return _DEEP_REASON_MAP.get(raw, "empty")
    return None


def _last_deep_attempt_row(log) -> dict | None:
    """D14/T-5264: первая (самая свежая) строка deep-попытки из
    скоупированного лога — сырой статус + run_at (для retry-класса и
    next_auto_attempt_at). Никогда не бросает."""
    for row in (log or []):
        if not isinstance(row, dict):
            continue
        if str(row.get("kind") or "") not in ("deep_run", "deep_skip"):
            continue
        if row.get("status") or row.get("run_at"):
            return row
    return None


@memory_router.get("/memory/deep-sleep")
async def deep_sleep_status(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: Annotated[int | None, Query()] = None,
):
    """Статус глубокого сна (spec §6): рубильник, парадигмы, прогоны, время
    последнего запуска + лог. R17-safe — только метаданные/счётчики.

    F7 (T-1762): рубильник резолвится по `chat_id` (per-chat DB → global DB
    → env) и аддитивно отдаётся `source` (chat|global|default) — R16.
    Fail-open: ошибка БД → пустой ответ (не 500)."""
    _require_global_admin(request, user)
    db = _db_or_503()
    counters_error = False
    try:
        paradigms = [dict(r) for r in await db.list_recent_beliefs(
            chat_id=chat_id, limit=50, belief_type="paradigm")]
    except Exception:
        logger.warning("[memory_api] deep-sleep paradigms failed — пусто",
                       exc_info=True)
        paradigms = []
        counters_error = True
    # F8/review F2+F3 (R16): ВСЕ поля ответа скоупятся по `chat_id` (None →
    # глобально), как и список `paradigms[]`. Иначе причина последнего прогона
    # и счётчики брались бы у чужого чата, а `paradigms_total` расходился с
    # `paradigms_status`. `recent_dream_log` тоже строго по чату (без fallback).
    try:
        total = await db.count_paradigms(chat_id)
        last_run = await db.last_deep_run(chat_id)
        runs_total = await db.count_dream_log(0, kind="deep_run",
                                              chat_id=chat_id)
        log = [dict(r) for r in await db.recent_dream_log(
            limit=50, chat_id=chat_id)]
    except Exception:
        logger.warning("[memory_api] deep-sleep counters failed — нули",
                       exc_info=True)
        total, last_run, runs_total, log = 0, None, 0, []
        counters_error = True
    deep_log = [r for r in log
                if str(r.get("kind") or "") in ("deep_run", "deep_skip")]
    deep_enabled, deep_source = await resolve_setting_with_source(
        "flags.deep_sleep_enabled", chat_id=chat_id,
        default=settings.DEEP_SLEEP_ENABLED)
    # F8/ADR-1024-5 D3: явный статус+причина для Empty State UI (R16).
    try:
        master_enabled = bool(await resolve_setting_cached(
            "memory.dream_enabled", chat_id=chat_id,
            default=settings.DREAM_ENABLED))
    except Exception:
        master_enabled = bool(settings.DREAM_ENABLED)
    # ── mca-06 T-4705 (ADR-1028-9 D2, spec §3.4, О2): master/deep причины
    # разъединены; ошибка чтения счётчиков → `counters_error` (не нули, не
    # `disabled`); причина — код resolver'а. Kill-switch OFF → точный прежний
    # код 2.58.48 (`master_off`-обобщённость, нули-при-ошибке).
    # Регресс round1024: при отсутствии/недоступности memory service
    # (`worker is None` или `worker.memory is None` — ср. bot.py:669) resolver'ский
    # `memory_service_missing` НЕ подменяет статус-эндпоинт: отдаём прежнюю
    # (2.58.48) причину по master/deep-флагам и логу. §3.4-семантика (точный
    # код resolver'а) действует, когда memory service реально доступен.
    resolver_on = mca_gates.dream_gate_resolver_enabled()
    worker = lore_runtime.get_dream_worker()
    service_available = (worker is not None
                         and getattr(worker, "memory", None) is not None)
    gate_state = None
    if resolver_on and service_available:
        try:
            gate_state = await mca_gates.resolve_dream_gate(
                db, chat_id, worker=worker, include_master=True)
        except Exception:
            logger.warning("[memory_api] dream gate resolver failed",
                           exc_info=True)
            gate_state = None
    if paradigms:
        paradigms_status, paradigms_reason = "ok", "ok"
    elif counters_error and resolver_on and service_available:
        # A91/THR-12: сбой чтения ≠ пустой пул; не маскируем нулями.
        paradigms_status, paradigms_reason = "empty", "counters_error"
    elif gate_state is not None and gate_state.blocked \
            and str(gate_state.reason) in mca_gates.SCHEDULER_GATE_REASONS:
        # D14/T-5264: scheduler-причина (cooldown/schedule/queue/resource)
        # объясняет, почему НОВЫЙ запуск не начался, и НЕ подменяет
        # результат предыдущей попытки (RCA P1: 16×no_anchors за «cooldown»).
        paradigms_status = "empty"
        paradigms_reason = _last_deep_reason(deep_log) or "empty"
    elif gate_state is not None and gate_state.blocked:
        # Структурные причины (master/deep/rag off) — честный empty-state
        # «данных нет до включения» (паритет прежних тестов).
        paradigms_status, paradigms_reason = "empty", str(gate_state.reason)
    elif (not resolver_on or not service_available) and (
            not master_enabled or not bool(deep_enabled)):
        # OFF-паритет 2.58.48 (+ отсутствие memory service): мастер-гейты OFF
        # (DREAM_ENABLED/DEEP_SLEEP_ENABLED) — данных нет до включения.
        paradigms_status, paradigms_reason = "empty", "master_off"
    else:
        paradigms_status = "empty"
        paradigms_reason = _last_deep_reason(deep_log) or "empty"
    # ── D14/T-5264: gate ≠ last-attempt — независимые поля §13A.1 ──────────
    last_row = _last_deep_attempt_row(deep_log) or {}
    raw_last_status = str(last_row.get("status") or "").strip()
    last_attempt_at = last_row.get("run_at")
    last_attempt_at = int(last_attempt_at) if last_attempt_at else None
    scheduler_gate = None
    if gate_state is not None and gate_state.blocked \
            and str(gate_state.reason) in mca_gates.SCHEDULER_GATE_REASONS:
        scheduler_gate = str(gate_state.reason)
    response = {
        "enabled": bool(deep_enabled),
        "source": deep_source,
        "paradigms_total": int(total),
        "runs_total": int(runs_total),
        "last_run_at": last_run,
        "paradigms": [_belief_out(r) for r in paradigms],
        "paradigms_status": paradigms_status,
        "paradigms_reason": paradigms_reason,
        "deep_enabled": bool(deep_enabled),
        "master_enabled": master_enabled,
        "log": [_dream_log_out(r) for r in deep_log],
        # D14: диагностика независимо от gate-причины (аддитивно, R16).
        "scheduler_gate": scheduler_gate,
        "last_attempt_result": _last_deep_reason(deep_log),
        "last_attempt_at": last_attempt_at,
        "last_attempt_retry_class": mca_gates.deep_retry_class(
            raw_last_status),
    }
    if scheduler_gate == "cooldown" and last_attempt_at is not None:
        # следующая автопопытка: bootstrap (парадигм 0) → раз в 2 ч (кап
        # 6/сутки считает resolver), иначе обычный интервал.
        from services.dream_worker import (_DEEP_SLEEP_MIN_INTERVAL_HOURS,
                                           _hot_number)
        if int(total) == 0:
            window = mca_gates.DEEP_BOOTSTRAP_INTERVAL_SECONDS
        else:
            window = int(_hot_number(
                "memory.deep_sleep_min_interval_hours",
                _DEEP_SLEEP_MIN_INTERVAL_HOURS, int)) * 3600
        response["next_auto_attempt_at"] = last_attempt_at + window
    if resolver_on and service_available:
        # T-4705/T-4706: counters_error + карточка состояния сна
        # (global/override/effective/source + конкретный detail) — аддитивно.
        # Только при доступном memory service (иначе OFF-паритет round1024).
        response["counters_error"] = bool(counters_error)
        if gate_state is not None:
            response["gate"] = gate_state.gate
            response["gate_blocked"] = bool(gate_state.blocked)
            response["global_value"] = bool(gate_state.global_value)
            response["chat_override"] = gate_state.chat_override
            response["effective"] = bool(gate_state.effective)
            response["gate_source"] = gate_state.source
            response["detail"] = gate_state.detail
    return response


# ── GET /api/memory/cognition/status (F5/T-1449, spec §3.2) ─────────────────

def _scenario_active(last_user_ts: int | None, now: float,
                     silence_sec: int) -> bool:
    """Сценарий A (живая беседа): последнее юзерское сообщение свежее окна
    тишины — контекстное воспоминание возможно без ожидания 45 минут.

    Та же формула, что у воркера (``services/nostalgia_worker.py``:
    ``active = last_ts + silence_sec > now``) — payload не заводит второго
    правила (P0A-UX §10).
    """
    if last_user_ts is None:
        return False
    return last_user_ts + int(silence_sec) > now


def _nostalgia_state(last_user_ts: int | None, sent_ts: int | None,
                     now: float, silence_min: int,
                     cooldown_h: int) -> dict:
    """Режим ностальгии для виджета (spec §3.2/§7): silence (тишина ещё не
    выдержана) | cooldown (после отправки) | ready (можно слать).
    leftover-минуты/часы — ceil, не отрицательные.

    P0A-UX §10: ``active``/``scenario`` — тот же сценарий A/B, что у воркера;
    прежние поля не меняются (совместимость с F5-тестами).
    """
    active = _scenario_active(last_user_ts, now, int(silence_min) * 60)
    scenario = "active" if active else "idle"
    if last_user_ts is not None and silence_min > 0:
        ready_at = last_user_ts + silence_min * 60
        if now < ready_at:
            left = int((ready_at - now + 59) // 60)
            return {"mode": "silence", "silence_left_min": max(0, left),
                    "silence_min_total": int(silence_min),
                    "cooldown_left_h": 0,
                    "cooldown_h_total": int(cooldown_h),
                    "active": active, "scenario": scenario}
    if sent_ts is not None and cooldown_h > 0:
        ready_at = sent_ts + cooldown_h * 3600
        if now < ready_at:
            left = int((ready_at - now + 3599) // 3600)
            return {"mode": "cooldown", "silence_left_min": 0,
                    "silence_min_total": int(silence_min),
                    "cooldown_left_h": max(0, left),
                    "cooldown_h_total": int(cooldown_h),
                    "active": active, "scenario": scenario}
    return {"mode": "ready", "silence_left_min": 0,
            "silence_min_total": int(silence_min),
            "cooldown_left_h": 0, "cooldown_h_total": int(cooldown_h),
            "active": active, "scenario": scenario}


@memory_router.get("/memory/cognition/status")
async def cognition_status(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: Annotated[int | None, Query()] = None,
):
    """Статус фаз интеллекта (spec §3.2): обычный сон (running/enabled/
    state/next wake), глубокий сон, время инжекта лора, таймер ностальгии.
    R17-safe — только флаги/числа. Fail-open: ошибка БД → нейтральные
    значения (не 500)."""
    _require_global_admin(request, user)
    db = _db_or_503()
    now = time.time()
    tz_name = hot.get("limits.summary_timezone", settings.SUMMARY_TIMEZONE)
    worker = lore_runtime.get_dream_worker()
    dream_running = bool(getattr(worker, "dream_running", False))
    deep_running = bool(getattr(worker, "deep_running", False))
    # S10.18-23: «ручной прогон» — настоящий маркер воркера (стажит `run_once`),
    # а не вывод «running вне окна расписания» (плановый тик идёт 22 ч/сутки
    # вне окна [4,6) и транзиентно давал ложный manual/active_until).
    dream_manual = bool(dream_running
                        and getattr(worker, "manual_run_active", False))
    deep_manual = bool(deep_running
                       and getattr(worker, "manual_deep_active", False))
    # F7 (T-1762): рубильники резолвятся по chat_id (per-chat DB → global DB
    # → env) — статус совпадает с тем, что реально видит воркер.
    enabled, dream_source = await resolve_setting_with_source(
        "memory.dream_enabled", chat_id=chat_id,
        default=settings.DREAM_ENABLED)
    enabled = bool(enabled)
    deep_enabled, deep_source = await resolve_setting_with_source(
        "flags.deep_sleep_enabled", chat_id=chat_id,
        default=settings.DEEP_SLEEP_ENABLED)
    deep_enabled = bool(deep_enabled)
    # C10/M2 (MOD-ACL-UX-01): `enabled` — рубильник (per-chat master);
    # `dream_effective` — тот же канонический резолвер, что в воркере
    # (chat-gate → глобальный слой/fallback; GLOBAL OFF не запрещает явный
    # чат ON — §2.1). Статус обязан совпадать с фактическим исполнением.
    dream_effective = enabled
    try:
        from services.feature_gates import gates_enabled
        dream_effective = bool(await gates_enabled(
            chat_id if chat_id is not None else 0, "dream",
            root={} if chat_id is None else None, fallback=enabled))
    except Exception:
        logger.warning("[memory_api] dream effective gate failed — master",
                       exc_info=True)
    start_h = int(hot.get("memory.dream_window_start_hour",
                          settings.DREAM_WINDOW_START_HOUR) or 4)
    last_dream = last_deep = None
    distilled_today = tokens_today = 0
    try:
        last_dream = await db.last_run_at(
            ("distilled", "resurrect", "decay_run"))
        last_deep = await db.last_deep_run()
        today = _local_day_start(now, tz_name)
        distilled_today = await db.count_dream_log(today, kind="distilled")
        tokens_today = await db.sum_dream_tokens(today)
    except Exception:
        logger.warning("[memory_api] cognition counters failed — нули",
                       exc_info=True)
    limit_dist = int(hot.get("memory.dream_distillations_per_day",
                             settings.DREAM_DISTILLATIONS_PER_DAY) or 0)
    limit_tok = int(hot.get("memory.dream_tokens_per_day",
                            settings.DREAM_TOKENS_PER_DAY) or 0)
    limit_exhausted = bool(
        (limit_dist and distilled_today >= limit_dist)
        or (limit_tok and tokens_today >= limit_tok))
    if dream_running:
        dream_state = "synthesizing"
    elif limit_exhausted:
        dream_state = "limit_exhausted"
    else:
        dream_state = "sleep"
    next_wake = _next_hour_epoch(start_h, tz_name, now)
    # F5 (status-graph-ui-relocation-round1015, spec §3а): оконная семантика
    # бейджей — активность = окно расписания ИЛИ фактический running.
    end_h = int(hot.get("memory.dream_window_end_hour",
                        settings.DREAM_WINDOW_END_HOUR) or 6)
    now_h = _local_hour(now, tz_name)
    in_window = _in_hour_window(now_h, start_h, end_h)
    # Review-fix H1 (14.09.2026): рубильник выключен → активность гасится даже
    # внутри часового окна (F5-Q2: enabled=false — отдельное нейтральное
    # состояние). Фактический running уважаем как fallback.
    dream_in = bool(dream_effective and in_window)
    dream_active = dream_in or dream_running
    # F2 (spec §4.5): active_until считается и при running вне окна (ручной
    # прогон) через код-таймаут — бейдж не теряет активную фазу.
    dream_active_until = _badge_active_until(
        dream_running, dream_in,
        _next_hour_epoch(end_h, tz_name, now), now,
        manual=dream_manual)
    trigger = str(hot.get("memory.deep_sleep_trigger",
                          settings.DEEP_SLEEP_TRIGGER) or "after_sleep")
    if trigger == "fixed":
        deep_hour = int(hot.get("memory.deep_sleep_hour",
                                settings.DEEP_SLEEP_HOUR) or 7)
        deep_next = _next_hour_epoch(deep_hour, tz_name, now)
        deep_in = bool(deep_enabled and now_h == deep_hour)
        deep_active_until = _badge_active_until(
            deep_running, deep_in,
            _next_hour_epoch((deep_hour + 1) % 24, tz_name, now), now,
            manual=deep_manual)
    else:
        deep_next = next_wake   # after_sleep — сразу после окна обычного сна
        deep_in = bool(deep_enabled and in_window)
        # R10.15-5: считаем independently от dream-ветки — при dream_enabled=
        # false + deep_enabled=true в окне бейдж получает «до HH:MM», а не null.
        deep_active_until = _badge_active_until(
            deep_running, deep_in,
            _next_hour_epoch(end_h, tz_name, now), now,
            manual=deep_manual)
    deep_active = deep_in or deep_running
    lore_last = None
    try:
        from services import direct_chat_service as dcs
        lore_last = dcs.get_process_accounting().get("lore_last_inject_at")
    except Exception:
        lore_last = None
    silence_min = int(hot.get("memory.nostalgia_min_silence_minutes",
                              settings.NOSTALGIA_MIN_SILENCE_MINUTES) or 0)
    cooldown_h = int(hot.get("memory.nostalgia_cooldown_hours",
                             settings.NOSTALGIA_COOLDOWN_HOURS) or 0)
    last_user = sent_ts = None
    if chat_id is not None:
        try:
            # BLOCKER-2: реальный bot_id воркера — сообщения бота обязаны
            # исключаться из «последнего юзерского» (как в nostalgia_worker).
            bot_id = getattr(lore_runtime.get_nostalgia_worker(),
                             "bot_id", None)
            last_user = await db.get_last_user_message_ts(int(chat_id),
                                                          bot_id)
            sent_rows = await db.recent_nostalgia_sent(int(chat_id), None, 1)
            if sent_rows:
                sent_ts = int(sent_rows[0]["ts"])
        except Exception:
            logger.warning("[memory_api] nostalgia state failed — None",
                           exc_info=True)
    return {
        # F2 (R16-аддитивно): `manual` — идёт НАСТОЯЩИЙ ручной прогон
        # (S10.18-23: маркер воркера, выставленный `run_once`), а не просто
        # «running вне окна расписания».
        "dream": {"running": dream_running, "enabled": enabled,
                  "effective": dream_effective,
                  "active": dream_active, "active_until": dream_active_until,
                  "manual": dream_manual,
                  "last_run_at": last_dream, "next_wake_at": next_wake,
                  "state": dream_state,
                  "budget": {"distilled_today": distilled_today,
                             "distilled_limit": limit_dist,
                             "tokens_today": tokens_today,
                             "tokens_limit": limit_tok}},
        "deep_sleep": {"running": deep_running, "enabled": deep_enabled,
                       "active": deep_active,
                       "active_until": deep_active_until,
                       "manual": deep_manual,
                       "last_run_at": last_deep, "next_run_at": deep_next},
        "lore": {"last_inject_at": lore_last},
        # BLOCKER-2: сигнатура — _nostalgia_state(last_user_ts, sent_ts, ...).
        "nostalgia": _nostalgia_state(last_user, sent_ts, now,
                                      silence_min, cooldown_h),
        # F7 (T-1762, R16-аддитивно): источник каждого рубильника.
        "source": {"dream": dream_source, "deep_sleep": deep_source},
        "generated_at": int(now),
    }


# ── GET /api/memory/graph (F5/T-1449, spec §3.3) ────────────────────────────

@memory_router.get("/memory/graph")
async def memory_graph(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: Annotated[int | None, Query()] = None,
):
    """Force-directed граф (spec §3.3): nodes/edges SQLite GraphRAG, cap
    GRAPH_MAX_NODES/EDGES. R16 — id-ключи, label — канон-имя. Fail-open:
    ошибка БД → пустой граф."""
    _require_global_admin(request, user)
    db = _db_or_503()
    try:
        snap = await db.graph_snapshot(chat_id=chat_id,
                                       max_nodes=GRAPH_MAX_NODES,
                                       max_edges=GRAPH_MAX_EDGES,
                                       seed_nodes=GRAPH_SEED_NODES)
    except Exception:
        logger.warning("[memory_api] graph read failed — пустой граф",
                       exc_info=True)
        snap = {"nodes": [], "edges": [], "truncated": False}
    snap["limits"] = {"nodes": GRAPH_MAX_NODES, "edges": GRAPH_MAX_EDGES}
    return snap


# ── GET /api/memory/stats (F5/T-1449, spec §3.4) ────────────────────────────

@memory_router.get("/memory/stats")
async def memory_stats(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: Annotated[int | None, Query()] = None,
):
    """Метрики БД (spec §3.4) + граф-статистика для «Модулей» (§4.4):
    facts/beliefs/archived_beliefs/protected_facts/paradigms/memes и
    graph_nodes/graph_edges/relation_types. R17-safe — только числа.
    Fail-open: ошибка → нули."""
    _require_global_admin(request, user)
    db = _db_or_503()
    try:
        return await db.graph_stats(chat_id=chat_id)
    except Exception:
        logger.warning("[memory_api] stats failed — нули", exc_info=True)
        return {"facts": 0, "beliefs": 0, "archived_beliefs": 0,
                "protected_facts": 0, "paradigms": 0, "memes": 0,
                "graph_nodes": 0, "graph_edges": 0, "relation_types": 0,
                "bot_self_replies": 0}


# ── GET /api/memory/attribution/trace (MCA-22, T-4313; §24 ТЗ) ──────────────
# Расширение СУЩЕСТВУЮЩЕГО Memory-API (MCA-17: новый корневой dashboard
# запрещён) — раскрытие атрибуции одного сообщения: кто автор / кому ответ /
# кого цитирует / кто автор цитаты / какие факты связаны / provenance-класс /
# конфликты / ledger-записи бота. R17-safe: ID/числа/коды; тексты фактов —
# только admin-only (как существующие beliefs). Fail-open → пустая структура.

@memory_router.get("/memory/attribution/trace")
async def memory_attribution_trace(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: Annotated[int, Query()],
    tg_message_id: Annotated[int, Query()],
):
    """Attribution Trace одного сообщения (MCA-22 §24; ADR-1028-6 Z8/D7)."""
    _require_global_admin(request, user)
    db = _db_or_503()
    trace: dict = {"chat_id": int(chat_id),
                   "tg_message_id": int(tg_message_id),
                   "trigger": None, "quote": None, "facts": [],
                   "bot_outputs": [], "ledger_available": False}
    try:
        row = await db.get_smart_message_by_tg_id(int(chat_id),
                                                  int(tg_message_id))
        if row is not None:
            trace["trigger"] = {
                "row_id": int(row["id"]),
                "author_entity_id": row["user_id"],
                "reply_to_tg_message_id": row["reply_to_id"],
                "reply_addressee_entity_id": row["reply_to_author_id"],
                "quote_present": bool(row["quote_text"]),
                "quote_speaker_entity_id": row["quote_author_id"],
                "forward_author_entity_id": row["forward_author_id"],
                "revision": int(row["current_revision"] or 1),
                "sent_at": row["sent_at"],
                "edited_at": row["edited_at"],
                "message_state": row["message_state"],
                "source_kind": row["source_kind"],
            }
    except Exception:
        logger.warning("[memory_api] attribution trigger read failed",
                       exc_info=True)
    try:
        cursor = await db.db.execute(
            "SELECT id, fact, origin, status, target_user, weight, "
            "created_at, subject_ref_id, attribution_method, "
            "assertion_kind, speaker_author_id "
            "FROM graph_facts WHERE chat_id = ? AND tg_message_id = ? "
            "ORDER BY id DESC LIMIT 20",
            (int(chat_id), int(tg_message_id)))
        rows = await cursor.fetchall()
        from services.graphrag_provenance import classify_fact_provenance
        facts: list[dict] = []
        for r in rows:
            d = dict(r)
            conflict = None
            try:
                resolved = await db.resolve_source_ref_ids(
                    int(chat_id), [("graph_fact", str(d["id"]))])
                ref_id = resolved.get(("graph_fact", str(d["id"])))
                if ref_id is not None:
                    from services.provenance import get_provenance_status
                    status = await get_provenance_status(db, ref_id)
                    conflict = (status or {}).get("conflict_status")
            except Exception:
                conflict = None
            d["provenance_class"] = classify_fact_provenance(d)
            d["conflict_status"] = conflict
            facts.append(d)
        trace["facts"] = facts
    except Exception:
        logger.warning("[memory_api] attribution facts read failed",
                       exc_info=True)
    try:
        from services import mca_gates as _g
        if _g.bot_output_ledger_enabled():
            trace["ledger_available"] = True
            record = await db.get_bot_output_by_tg(int(chat_id),
                                                   int(tg_message_id))
            if record is not None:
                trace["bot_outputs"] = [record]
    except Exception:
        logger.warning("[memory_api] attribution ledger read failed",
                       exc_info=True)
    return trace


@memory_router.get("/memory/attribution/metrics")
async def memory_attribution_metrics(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: Annotated[int | None, Query()] = None,
):
    """Метрики качества атрибуции (MCA-22 §25, T-4314) — R17-safe, числа."""
    _require_global_admin(request, user)
    db = _db_or_503()
    metrics: dict = {
        "personal_fact_with_subject_rate": 0.0,
        "personal_fact_with_speaker_rate": 0.0,
        "person_graph_edge_with_provenance_rate": 0.0,
        "quote_resolution_rate": 0.0,
        "quote_ambiguous_rate": 0.0,
        "correction_revalidation_rate": 0.0,
        "final_answer_literal_replay_rate": 0.0,
        "freshness_retry_rate": 0.0,
    }
    scope = ("WHERE f.chat_id = ?" if chat_id is not None else "")
    params = ((int(chat_id),) if chat_id is not None else ())
    try:
        cursor = await db.db.execute(
            f"SELECT COUNT(*) AS total, "
            f"SUM(CASE WHEN f.subject_ref_id IS NOT NULL THEN 1 ELSE 0 END) "
            f"AS with_subject, "
            f"SUM(CASE WHEN f.speaker_author_id IS NOT NULL THEN 1 ELSE 0 END) "
            f"AS with_speaker FROM graph_facts f {scope}", params)
        row = await cursor.fetchone()
        total = int(row["total"] or 0) if row else 0
        if total:
            metrics["personal_fact_with_subject_rate"] = (
                int(row["with_subject"] or 0) / total)
            metrics["personal_fact_with_speaker_rate"] = (
                int(row["with_speaker"] or 0) / total)
            metrics["person_graph_edge_with_provenance_rate"] = (
                int(row["with_subject"] or 0) / total)
    except Exception:
        logger.warning("[memory_api] attribution fact metrics failed",
                       exc_info=True)
    try:
        reason_counts: dict[str, int] = {}
        scope_ev = ("WHERE chat_id = ?" if chat_id is not None else "")
        params_ev = ((int(chat_id),) if chat_id is not None else ())
        cursor = await db.db.execute(
            f"SELECT reason_code, COUNT(*) AS cnt FROM mca_events "
            f"{scope_ev} AND reason_code IN ('quote_resolved',"
            f"'quote_ambiguous','quote_unresolved',"
            f"'correction_revalidation_queued','direct_final_replay_blocked',"
            f"'direct_freshness_retry') GROUP BY reason_code"
            if chat_id is not None else
            "SELECT reason_code, COUNT(*) AS cnt FROM mca_events "
            "WHERE reason_code IN ('quote_resolved','quote_ambiguous',"
            "'quote_unresolved','correction_revalidation_queued',"
            "'direct_final_replay_blocked','direct_freshness_retry') "
            "GROUP BY reason_code", params_ev)
        for r in await cursor.fetchall():
            reason_counts[str(r["reason_code"])] = int(r["cnt"] or 0)
        resolved_n = reason_counts.get("quote_resolved", 0)
        ambig_n = reason_counts.get("quote_ambiguous", 0)
        unres_n = reason_counts.get("quote_unresolved", 0)
        q_total = resolved_n + ambig_n + unres_n
        if q_total:
            metrics["quote_resolution_rate"] = resolved_n / q_total
            metrics["quote_ambiguous_rate"] = ambig_n / q_total
        corr = reason_counts.get("correction_revalidation_queued", 0)
        if q_total + corr:
            metrics["correction_revalidation_rate"] = corr / (q_total + corr)
        replay_blocked = reason_counts.get(
            "direct_final_replay_blocked", 0)
        retries = reason_counts.get("direct_freshness_retry", 0)
        denom = max(1, replay_blocked + retries)
        metrics["final_answer_literal_replay_rate"] = (
            replay_blocked / denom)
        metrics["freshness_retry_rate"] = retries / denom
    except Exception:
        logger.warning("[memory_api] attribution event metrics failed",
                       exc_info=True)
    return metrics


# ── GET /api/memory/timeline (F5/T-1449, spec §3.5) ─────────────────────────
_DREAM_TIMELINE = {
    "distilled": ("🌙", "Синтезировано убеждение"),
    "resurrect": ("🌙", "Воскрешено убеждение"),
    "decay_run": ("🌙", "Охлаждение убеждений"),
    "deep_run": ("🌌", "Синтез парадигм (глубокий сон)"),
    "deep_skip": ("🌌", "Глубокий сон: пропуск"),
    "window_skip": ("🌙", "Сон: окно закрыто"),
}


@memory_router.get("/memory/timeline")
async def memory_timeline(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: Annotated[int | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=_TIMELINE_LIMIT_MAX)] = 20,
):
    """Объединённый Timeline последних действий (spec §3.5): memory_dream_log
    (distilled/deep_run/resurrect/decay) + nostalgia_log (sent) + инжект лора
    (in-memory). DESC по ts. R17-safe: без ключей/эмбеддингов/сырых фактов."""
    _require_global_admin(request, user)
    db = _db_or_503()
    events: list[dict] = []
    try:
        logs = await db.recent_dream_log(limit=int(limit) * 2, chat_id=chat_id)
        for row in logs:
            kind = str(row.get("kind") or "")
            icon_text = _DREAM_TIMELINE.get(kind)
            if icon_text is None:
                continue
            events.append({"ts": int(row.get("run_at") or 0),
                           "icon": icon_text[0], "text": icon_text[1],
                           "source": "dream"})
    except Exception:
        logger.warning("[memory_api] timeline dream failed — пропуск",
                       exc_info=True)
    try:
        nlogs = await db.recent_nostalgia_log(limit=int(limit) * 2,
                                              chat_id=chat_id)
        for row in nlogs:
            if str(row.get("status") or "") != "sent":
                continue
            events.append({"ts": int(row.get("ts") or 0), "icon": "📻",
                           "text": "Ностальгия: вброшен факт",
                           "source": "nostalgia"})
    except Exception:
        logger.warning("[memory_api] timeline nostalgia failed — пропуск",
                       exc_info=True)
    try:
        from services import direct_chat_service as dcs
        lore_ts = dcs.get_process_accounting().get("lore_last_inject_at")
        if lore_ts:
            events.append({"ts": int(lore_ts), "icon": "💾",
                           "text": "Лор чата инжектирован в контекст",
                           "source": "lore"})
    except Exception:
        pass
    events.sort(key=lambda e: e["ts"], reverse=True)
    return events[:int(limit)]


# GET /api/memory/dream?limit= (плоский алиас формы F2: beliefs + log)
@memory_router.get("/memory/dream")
async def dream_overview(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    limit: Annotated[int, Query(ge=1, le=_DREAM_LOG_LIMIT_MAX)] = 20,
):
    """Сводка «сна» одним ответом (форма F2-сессии): последние beliefs +
    последние строки memory_dream_log (DESC по id, limit на каждую часть)."""
    _require_global_admin(request, user)
    db = _db_or_503()
    try:
        beliefs = [dict(r) for r in
                   await db.list_recent_beliefs(chat_id=None, limit=limit)]
        log = [dict(r) for r in await db.recent_dream_log(limit=limit)]
    except Exception:
        logger.warning("[memory_api] dream overview failed — fail-open",
                       exc_info=True)
        return {"beliefs": [], "log": []}
    return {"beliefs": [_belief_out(r) for r in beliefs],
            "log": [_dream_log_out(r) for r in log]}


# ── DELETE/POST beliefs/{id} (мягкое удаление D-7 / protect §3.4.8) ─────────

@memory_router.delete("/memory/dream/beliefs/{fact_id}")
async def dream_belief_delete(
    fact_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """Мягкое удаление belief (spec §3.6.2/D-7): status='unconfirmed',
    last_confirmed_at=NULL; исключается из RAG, вычищается review-воркером.
    404 — id нет / не belief."""
    _require_global_admin(request, user)
    db = _db_or_503()
    deleted = await db.soft_delete_belief(fact_id)
    if not deleted:
        raise HTTPException(status_code=404,
                            detail="belief не найден (или не belief)")
    logger.info("[memory_api] belief soft-deleted | fact_id=%s", fact_id)
    return {"status": "ok", "deleted": True, "id": fact_id}


@memory_router.post("/memory/dream/beliefs/{fact_id}/protect")
async def dream_belief_protect(
    fact_id: int,
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
):
    """«Сделать protected» (spec §3.4.8/§3.6.2): текст belief → protected_facts
    чата (chat-level); belief остаётся в графе, гейт «сна» его не тронет."""
    _require_global_admin(request, user)
    db = _db_or_503()
    row = await db.get_graph_fact(fact_id)
    if row is None or str(row.get("kind") or "") != "belief":
        raise HTTPException(status_code=404,
                            detail="belief не найден (или не belief)")
    inserted = await db.protect_belief_text(
        int(row["chat_id"]), str(row["fact"] or ""))
    logger.info("[memory_api] belief protected | fact_id=%s | chat_id=%s "
                "| inserted=%s", fact_id, row["chat_id"], inserted)
    return {"status": "ok", "protected": bool(inserted), "id": fact_id}


# ── GET /api/memory/dream/log ───────────────────────────────────────────────

@memory_router.get("/memory/dream/log")
async def dream_log(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: Annotated[int | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=_DREAM_LOG_LIMIT_MAX)] = 100,
):
    """Строки memory_dream_log (аудит «снов»; TMA «последние сны»)."""
    _require_global_admin(request, user)
    db = _db_or_503()
    try:
        rows = await db.recent_dream_log(limit=limit, chat_id=chat_id)
    except Exception:
        logger.warning("[memory_api] dream log read failed — fail-open",
                       exc_info=True)
        rows = []
    return [_dream_log_out(r) for r in rows]


# ── GET /api/memory/nostalgia/log ───────────────────────────────────────────

@memory_router.get("/memory/nostalgia/log")
async def nostalgia_log(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: Annotated[int | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=_NOSTALGIA_LOG_LIMIT_MAX)] = 100,
):
    """Строки nostalgia_log (последние срабатывания: sent/skipped/error +
    meta-reason; spec §3.6.2)."""
    _require_global_admin(request, user)
    db = _db_or_503()
    try:
        rows = await db.recent_nostalgia_log(chat_id=chat_id, limit=limit)
    except Exception:
        logger.warning("[memory_api] nostalgia log read failed — fail-open",
                       exc_info=True)
        rows = []
    return [_nostalgia_log_out(r) for r in rows]


# ═══ MCA-16 (ADR-1028-15 D9/T-5007): «Опыт и уроки» в СУЩЕСТВУЮЩЕЙ
# «Памяти» — таблица/карточка lessons + права (suspend/activate/correct).
# Расширение существующего memory-API (второго API нет); `web/api/routes.py`
# не меняется → ROUTES_SHA256_F11 без изменений. R17-safe: канонические
# рекомендации/ID/коды/числа; trace — только разрешённого чата. ═══════════════

_LESSON_LIMIT_MAX = 500
_LESSON_TRACE_MAX = 3
_LESSON_ACTIONS = frozenset({"suspend", "activate", "correct"})


class LessonActionRequest(BaseModel):
    """POST /api/memory/lessons/action: idempotentное действие над уроком."""
    lesson_id: str = Field(min_length=1, max_length=64)
    version: int | None = Field(default=None, ge=1)
    action: str = Field(min_length=1, max_length=16)
    rule_key: str | None = Field(default=None, max_length=64)
    applicability: str | None = Field(default=None, max_length=120)
    exceptions: str | None = Field(default=None, max_length=120)


async def _lesson_grounds(db, lesson: dict) -> int:
    """Число оснований урока (mca-04a evidence links; read-only)."""
    ref_id = lesson.get("source_ref_id")
    if ref_id is None:
        return 0
    try:
        cursor = await db.db.execute(
            "SELECT COUNT(*) AS c FROM mca_evidence_links WHERE "
            "subject_ref_id = ?", (int(ref_id),))
        row = await cursor.fetchone()
        return int(row["c"]) if row is not None else 0
    except Exception:
        return 0


async def _lesson_trace_ids(db, lesson: dict) -> list[str]:
    """Bounded trace-ссылки оснований урока (mca-04a → episode trace)."""
    ref_id = lesson.get("source_ref_id")
    if ref_id is None:
        return []
    try:
        cursor = await db.db.execute(
            "SELECT DISTINCT e.trace_id FROM mca_evidence_links l "
            "JOIN mca_source_refs r ON r.source_ref_id = l.source_ref_id "
            "JOIN mca_experience_episodes e ON e.episode_id = r.entity_id "
            "WHERE l.subject_ref_id = ? AND r.entity_type = 'episode' "
            "AND e.trace_id IS NOT NULL LIMIT ?",
            (int(ref_id), _LESSON_TRACE_MAX))
        return [str(r["trace_id"]) for r in await cursor.fetchall()]
    except Exception:
        return []


def _lesson_out(lesson: dict, *, grounds: int, trace_ids: list[str],
                trace_available: bool) -> dict:
    """R17-safe проекция урока для «Памяти» (таблица/карточка)."""
    return {
        "lesson_id": lesson.get("lesson_id"),
        "version": lesson.get("version"),
        "type": lesson.get("type"),
        "scope": lesson.get("scope"),
        "scope_chat_id": lesson.get("scope_chat_id"),
        "applicability": lesson.get("applicability"),
        "recommendation": lesson.get("recommendation"),
        "exceptions": lesson.get("exceptions"),
        "status": lesson.get("status"),
        "historical": bool(lesson.get("historical")),
        "unverified": bool(lesson.get("unverified")),
        "recheck_required": bool(lesson.get("recheck_required")),
        "counters": {
            "success": int(lesson.get("counters_success") or 0),
            "failure": int(lesson.get("counters_failure") or 0),
            "unknown": int(lesson.get("counters_unknown") or 0),
        },
        "applications_count": int(lesson.get("applications_count") or 0),
        "grounds_count": int(grounds),
        "versions": {
            "policy": lesson.get("policy_version"),
            "proposal": lesson.get("proposal_version"),
            "validator": lesson.get("validator_version"),
        },
        "last_validated_at": lesson.get("last_validated_at"),
        "created_at": lesson.get("created_at"),
        "updated_at": lesson.get("updated_at"),
        # Применяется только active (suspended/candidate виден, но не в деле).
        "applied": str(lesson.get("status")) == "active"
        and not bool(lesson.get("recheck_required")),
        "trace_available": bool(trace_available),
        "trace_ids": list(trace_ids) if trace_available else [],
    }


@memory_router.get("/memory/lessons")
async def memory_lessons(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    chat_id: Annotated[int | None, Query()] = None,
    status: Annotated[str | None, Query(max_length=32)] = None,
    limit: Annotated[int, Query(ge=1, le=_LESSON_LIMIT_MAX)] = 100,
):
    """Таблица/карточка уроков опыта (scope/тип/статус/условия/основания/
    версии/применения/проверенные исходы). RBAC — как «Память» (admin).
    K1 OFF → honest `disabled`; пусто → `not_run`. Trace — только
    разрешённого чата (чужой чат не раскрывается)."""
    _require_global_admin(request, user)
    db = _db_or_503()
    try:
        enabled = bool(mca_gates.experience_lessons_enabled())
    except Exception:
        enabled = True
    if not enabled:
        return {"enabled": False, "state": "disabled", "count": 0,
                "lessons": []}
    from services import mca_experience as me
    statuses = [status] if status else None
    try:
        rows = await me.get_service(db).list_lessons(
            chat_id=chat_id, statuses=statuses, limit=limit)
    except Exception:
        logger.warning("[memory_api] lessons read failed — fail-open",
                       exc_info=True)
        rows = []
    if chat_id is None:
        # Без разрешённого чата видны только global-уроки: правила/условия
        # чужого чата не раскрываются (scope-изоляция §25.2).
        rows = [r for r in rows if str(r.get("scope")) == "global"][:limit]
    out: list[dict] = []
    for lesson in rows:
        grounds = await _lesson_grounds(db, lesson)
        scope = str(lesson.get("scope") or "")
        scope_chat = lesson.get("scope_chat_id")
        trace_available = (
            scope == "global"
            or (chat_id is not None and scope_chat is not None
                and int(scope_chat) == int(chat_id)))
        trace_ids = (await _lesson_trace_ids(db, lesson)
                     if trace_available else [])
        out.append(_lesson_out(lesson, grounds=grounds, trace_ids=trace_ids,
                               trace_available=trace_available))
    state = "implemented" if out else "not_run"
    return {"enabled": True, "state": state, "count": len(out),
            "lessons": out}


@memory_router.post("/memory/lessons/action")
async def memory_lesson_action(
    request: Request,
    user: Annotated[WebAppUser, Depends(get_tma_user)],
    body: LessonActionRequest,
):
    """Действие над уроком: suspend/activate/correct (admin; идемпотентно;
    аудит — событиями mca-16). correct = новая версия (candidate)."""
    _require_global_admin(request, user)
    db = _db_or_503()
    action = str(body.action or "").strip().lower()
    if action not in _LESSON_ACTIONS:
        raise HTTPException(status_code=422, detail="unknown action")
    try:
        enabled = bool(mca_gates.experience_lessons_enabled())
    except Exception:
        enabled = True
    if not enabled:
        return {"ok": False, "reason": "disabled"}
    from services import mca_experience as me
    svc = me.get_service(db)
    lesson = await svc.get_lesson(str(body.lesson_id), body.version)
    if lesson is None:
        raise HTTPException(status_code=404, detail="lesson not found")
    if action == "suspend":
        ok = await svc.lesson.suspend(
            str(body.lesson_id), version=int(lesson["version"]),
            reason_code="owner_disabled")
        return {"ok": bool(ok),
                "reason": None if ok else "not_active_or_validated",
                "lesson_id": body.lesson_id, "status": "suspended" if ok
                else lesson.get("status")}
    if action == "activate":
        ok = await svc.lesson.activate(
            str(body.lesson_id), version=int(lesson["version"]))
        return {"ok": bool(ok),
                "reason": None if ok else "not_validated_or_incompatible",
                "lesson_id": body.lesson_id, "status": "active" if ok
                else lesson.get("status")}
    # correct: содержательное изменение → НОВАЯ версия (candidate).
    # Пустая форма (нет ни одного поля) — no-op, версия не плодится.
    if body.rule_key is None and body.applicability is None \
            and body.exceptions is None:
        return {"ok": False, "reason": "no_changes",
                "lesson_id": body.lesson_id}
    created = await svc.lesson.revise(
        str(body.lesson_id), rule_key=body.rule_key,
        applicability=body.applicability, exceptions=body.exceptions)
    if created is None:
        return {"ok": False, "reason": "not_revisable",
                "lesson_id": body.lesson_id}
    return {"ok": True, "lesson_id": created[0], "version": created[1],
            "status": "candidate"}
