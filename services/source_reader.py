"""EVOL-SRC-READER — проверенное чтение исходного кода (discovery → locator →
verified fetch → bounded follow-up → evidence contract).

Источник: `plans/current_task.md` §1 (строки 1176–1236), архитектурный контракт
`plans/features/evol/arch/source-reader-contract.md`.

Что здесь есть и чего здесь НЕТ:

* **один** инструмент `read_source_code` с тремя операциями
  (``discover|locate|read``) — второго LLM-инструмента/пайплайна не создаётся;
* транспорт — строго существующий ``services.safe_fetch.SafeFetcher`` (SSRF,
  редиректы, лимиты байтов/времени, R17-маскирование). Второго HTTP-клиента,
  второго набора секретов и второго transport-контура здесь нет;
* провайдеры: GitHub (по умолчанию, сторонние репозитории) и
  ``LocalSnapshotProvider`` (SELF-DIAG-01 / D4-B): read-only чтение
  собственного checkout только при точном совпадении ``owner/name`` с
  каноническим ``repo_origin``. Локальный путь не ходит в сеть, не вызывает
  shell и не исполняет файлы репозитория; остальные хостинги честно
  ``unsupported``/``provider_unconfigured`` (никаких заявлений о поддержке);
* ``verified=true`` выдаётся ТОЛЬКО по реальным байтам файла, привязанным к
  конкретному commit (инвариант V1): HTTP 200 для точной идентичности
  ``(repo, commit, path)``, непустые декодированные байты, ``line_range``
  вычислен из этих байт, ``snippet`` — их точная подстрока, ``verified_url``
  содержит commit, ``source_kind == "file"``;
* никакого исполнения скачанного кода: в модуле нет ``exec/eval/importlib/
  subprocess`` (тест-инвариант), код только декодируется и режется по строкам;
* телеметрия — существующий стадийный эмиттер
  ``mca_retrieval_context.emit_stage_event``, коды — только существующие
  значения ``mca_events.REASON_CODES`` (0 новых кодов);
* никаких жёстких словарей имён проектов/пакетов/веток: разбор ссылок идёт по
  ФОРМЕ URL, локатор — по дереву репозитория и по синтаксическим формам строки,
  ранжирование discovery — по полям ответа API.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import unquote, urlsplit

from config.settings import settings
from services import hot_config as hot
from services.deploy_identity import DEFAULT_REPO_ORIGIN, path_is_denied
from services.safe_fetch import SafeFetchError
from services.text_morphology import stem_word

logger = logging.getLogger(__name__)

# ── статусы payload (закрытый набор контракта §1.1) ─────────────────────────
STATUS_OK = "ok"
STATUS_AMBIGUOUS = "ambiguous"
STATUS_NOT_FOUND = "not_found"
STATUS_UNSUPPORTED = "unsupported"
STATUS_PARTIAL = "partial"
STATUS_ERROR = "error"
STATUSES = frozenset({STATUS_OK, STATUS_AMBIGUOUS, STATUS_NOT_FOUND,
                      STATUS_UNSUPPORTED, STATUS_PARTIAL, STATUS_ERROR})

# ── канонический класс результата (SMART-CORRECTIVE-01 §1) ──────────────────
# `status` остаётся прежним закрытым набором для существующих потребителей
# (`tool_result.classify_output` и др.). Новый `outcome` структурно различает
# классы, которые раньше смешивались в `not_found`/`error`/`unsupported`.
OUTCOME_OK = "ok"
OUTCOME_AMBIGUOUS = "ambiguous"
OUTCOME_NOT_FOUND = "not_found"
OUTCOME_SEARCH_FAILED = "search_failed"
OUTCOME_PARTIAL = "partial"
OUTCOME_SOURCE_UNAVAILABLE = "source_unavailable"
OUTCOME_PERMISSION_DENIED = "permission_denied"
OUTCOME_PROVIDER_LIMIT = "provider_limit"
OUTCOME_REVISION_MISMATCH = "revision_mismatch"
OUTCOME_UNSUPPORTED = "unsupported"
OUTCOMES = frozenset({
    OUTCOME_OK, OUTCOME_AMBIGUOUS, OUTCOME_NOT_FOUND, OUTCOME_SEARCH_FAILED,
    OUTCOME_PARTIAL, OUTCOME_SOURCE_UNAVAILABLE, OUTCOME_PERMISSION_DENIED,
    OUTCOME_PROVIDER_LIMIT, OUTCOME_REVISION_MISMATCH, OUTCOME_UNSUPPORTED,
})

# ── стадии (§1.2.5: стадии различимы в диагностике) ─────────────────────────
STAGE_DISCOVER = "discover"
STAGE_LOCATOR = "locator"
STAGE_FETCH = "fetch"
STAGE_FOLLOWUP = "followup"
STAGES = frozenset({STAGE_DISCOVER, STAGE_LOCATOR, STAGE_FETCH, STAGE_FOLLOWUP})

# ── операции инструмента (§1.2: одна возможность, три операции) ──────────────
OPERATION_DISCOVER = "discover"
OPERATION_LOCATE = "locate"
OPERATION_READ = "read"
OPERATIONS = (OPERATION_DISCOVER, OPERATION_LOCATE, OPERATION_READ)

# ── виды источника (§3: только `file` может стать `verified`) ────────────────
KIND_FILE = "file"
KIND_DIRECTORY = "directory"
KIND_REPO = "repo"
KIND_README = "readme"
KIND_ISSUE = "issue"
KIND_PULL = "pull"
KIND_RELEASE = "release"
KIND_OTHER = "other"

# ── класс материала найденного совпадения (SMART-CORRECTIVE-01 §4.3) ────────
# Результат поиска различает реализацию, вызывающий код, тесты, документацию,
# планы, миграционные материалы, скрипты развёртывания и упоминания. Это
# структурная классификация пути/строки, а не таблица известных инцидентов.
MATERIAL_IMPLEMENTATION = "implementation"
MATERIAL_CALLER = "caller"
MATERIAL_TESTS = "tests"
MATERIAL_DOCUMENTATION = "documentation"
MATERIAL_PLANS = "plans"
MATERIAL_MIGRATION = "migration"
MATERIAL_DEPLOY_SCRIPT = "deploy_script"
MATERIAL_MENTION = "mention"
MATERIAL_OTHER = "other"
MATERIALS = frozenset({
    MATERIAL_IMPLEMENTATION, MATERIAL_CALLER, MATERIAL_TESTS,
    MATERIAL_DOCUMENTATION, MATERIAL_PLANS, MATERIAL_MIGRATION,
    MATERIAL_DEPLOY_SCRIPT, MATERIAL_MENTION, MATERIAL_OTHER,
})
#: Порядок выдачи: сначала производственный код, затем проверочные/служебные
#: материалы. Тесты, документация и скрипты НЕ исключаются из результата.
_MATERIAL_SEARCH_ORDER = {
    MATERIAL_IMPLEMENTATION: 0,
    MATERIAL_CALLER: 1,
    MATERIAL_TESTS: 2,
    MATERIAL_MIGRATION: 3,
    MATERIAL_DEPLOY_SCRIPT: 4,
    MATERIAL_DOCUMENTATION: 5,
    MATERIAL_PLANS: 6,
    MATERIAL_OTHER: 7,
    MATERIAL_MENTION: 8,
}

# ── провайдер/эндпоинты (id вызова, НЕ URL с токенами) ──────────────────────
PROVIDER_GITHUB = "github"
PROVIDER_NAME = PROVIDER_GITHUB
#: SELF-DIAG-01 / D4-B: read-only локальный checkout собственного репозитория.
PROVIDER_LOCAL = "local_snapshot"
PROVIDERS = frozenset({PROVIDER_GITHUB, PROVIDER_LOCAL})
#: Канонический repo identity (contract §2.4): значение по умолчанию —
#: ``DEFAULT_REPO_ORIGIN`` (``Henry-Case-dev/adminbot``); ключ живёт в
#: существующем bot_settings/hot-слое, меняется только явной настройкой.
REPO_ORIGIN_SETTING_KEY = "flags.self_diag_repo_origin"
ENDPOINT_SEARCH = "search.repositories"
ENDPOINT_REPO = "repos"
ENDPOINT_COMMITS = "commits"
ENDPOINT_TREE = "tree"
ENDPOINT_CONTENTS = "contents"
ENDPOINT_BLOBS = "blobs"
ENDPOINT_RAW = "raw"
#: Локальное чтение: endpoint-идентификатор, не путь хоста (R17-safe).
ENDPOINT_LOCAL = PROVIDER_LOCAL

API_BASE = "https://api.github.com"
RAW_BASE = "https://raw.githubusercontent.com"
HTML_BASE = "https://github.com"

#: Поддержанные хостинги — проверка по hostname нормализованного URL
#: (защита от `github.com.evil.tld`), а не по строке.
SUPPORTED_HOSTS = frozenset({"github.com", "raw.githubusercontent.com",
                             "api.github.com"})

# ── коды отказов (§5; 0 новых значений REASON_CODES) ────────────────────────
ERR_SOURCE_MISSING = "source_missing"
ERR_RATE_LIMIT = "rate_limit"
ERR_AUTH_FAILED = "auth_failed"
ERR_PROVIDER_UNAVAILABLE = "provider_unavailable"
ERR_TIMEOUT = "safe_fetch_timeout"
ERR_PARSE = "parse_error"
ERR_NO_RESULTS = "no_relevant_results"
ERR_PROVIDER_UNCONFIGURED = "provider_unconfigured"
ERR_DISABLED = "disabled"
ERR_INVALID_URL = "invalid_url"
ERR_UNSUPPORTED_KIND = "unsupported"
#: SELF-DIAG-01 D4-B: отказ по единому denylist путей (contract §3.3).
#: Наружу не подтверждает существование файла; телеметрия использует
#: существующий код ``permission_denied`` (0 новых кодов REASON_CODES).
ERR_PATH_DENIED = "path_denied"
#: Пустой файл — это НЕ «файла нет»: отдельная машинная причина.
ERR_EMPTY_CONTENT = "empty_content"
#: Запрошенная точная ревизия не совпала с тем, что отдал выбранный источник.
#: Telemetry использует существующий код `source_revision_changed` (§5).
ERR_REVISION_MISMATCH = "revision_mismatch"

#: payload-код → существующий `mca_events.REASON_CODES` (§5):
#: `no_relevant_results` — payload-код, в словаре ему соответствует
#: `retrieval_empty` (тот же канон, что `evidence_policy`).
_REASON_FOR_CODE = {
    ERR_SOURCE_MISSING: "source_missing",
    ERR_RATE_LIMIT: "rate_limit",
    ERR_AUTH_FAILED: "auth_failed",
    ERR_PROVIDER_UNAVAILABLE: "provider_unavailable",
    ERR_TIMEOUT: "safe_fetch_timeout",
    ERR_PARSE: "parse_error",
    ERR_NO_RESULTS: "retrieval_empty",
    ERR_PROVIDER_UNCONFIGURED: "provider_unconfigured",
    ERR_DISABLED: "disabled",
    ERR_INVALID_URL: "invalid_url",
    # «Форма ответа, которую нельзя использовать как код» (каталог, symlink,
    # submodule, не-UTF-8/бинарь) — существующий код класса parser/битого
    # ответа. Значения `capability_not_ready` в `mca_events.REASON_CODES` НЕТ,
    # поэтому оно здесь не используется (0 новых кодов).
    ERR_UNSUPPORTED_KIND: "parse_error",
    # Denied-path — отказ политики, а не «файла нет»; существующий код
    # словаря `permission_denied` (новых telemetry-кодов не вводится).
    ERR_PATH_DENIED: "permission_denied",
    # Точная ревизия не совпала с запрошенной — существующий код
    # `source_revision_changed` (0 новых telemetry-кодов).
    ERR_REVISION_MISMATCH: "source_revision_changed",
}

# ── предохранители ──────────────────────────────────────────────────────────
# SXR-C1-01 (SMART-EXECUTION-RELIABILITY-01 C1): безусловные потолки
# `_MAX_FILES_CEILING=6` / `_MAX_DEPTH_CEILING=2` / `_MAX_REQUESTS_CEILING=16`
# и заводские defaults 3/1/8 удалены. Они блокировали необходимое чтение
# независимо от бюджетов и заменены НЕ другим числом, а отсутствием
# искусственного потолка: `0` в `max_files()/max_depth()/max_requests()`
# означает «потолка нет» (см. `_RunState.limit_*`).
#
# Реальные технические предохранители сохраняются:
#   * размер одной порции файла (`max_file_bytes`, 2 МБ) — память/транспорт;
#   * безопасность путей/бинарей (`path_is_denied`, `_local_target`,
#     `decode_source_bytes`, `SafeFetcher` SSRF/таймауты);
#   * размер доставленной цепочки follow-up — не более одной «порции файла»
#     (и не более запрошенного evidence-окна), чтобы один вызов не
#     превращался в выгрузку всего репозитория в один ответ (C1 §442).
_DEFAULT_MAX_FILE_BYTES = 2_000_000

#: Сколько кандидатов «самый длинный ref первым» проверять при разборе
#: `/blob/…`-ссылки (контракт §2: ≤4 проверки `contents?ref=`).
_MAX_REF_CANDIDATES = 4
#: Сколько кандидатов-репозиториев показывать при неоднозначности (§3: ≤3).
_MAX_CANDIDATES = 3
# SMART-CORRECTIVE-01: фиксированный потолок локатора `_MAX_LOCATOR_PATHS = 3`
# удалён. Поиск идёт по содержимому всей доступной ревизии; порционная выдача
# и продолжение описаны в `_content_search`/`continuation`, а не top-N.
#: Физический предел байтов, прочитанных ОДНИМ вызовом поиска по содержимому
#: (CPU/память/сеть). Не является потолком полноты: при исчерпании возвращается
#: честный `partial` + opaque cursor для продолжения с места остановки.
_CONTENT_SCAN_BUDGET_BYTES = 8 * 1024 * 1024
#: Предел символов, отданных в одном ответе для списка совпадений (payload).
#: Не top-N: недоданные совпадения доступны через `continuation.cursor`.
_CONTENT_MATCH_DELIVERY_CHARS = 60_000
#: Длина строки совпадения/контекста в списке `matches` (payload).
_CONTENT_MATCH_LINE_CHARS = 400
#: Сколько раз повторять ОДНО чтение файла при временном отказе провайдера.
_CONTENT_READ_RETRIES = 1
#: Текстовые расширения поиска по содержимому: исходники + документация/планы/
#: конфиги/скрипты. Это форма файла, а не словарь имён проекта.
_SEARCHABLE_TEXT_EXTS = frozenset({
    ".java", ".kt", ".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs",
    ".rb", ".php", ".cs", ".c", ".h", ".hpp", ".cc", ".cpp", ".scala",
    ".swift", ".m", ".lua",
    ".md", ".rst", ".txt", ".json", ".yaml", ".yml", ".toml", ".ini",
    ".cfg", ".conf", ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd",
    ".sql", ".xml", ".html", ".css", ".gradle", ".properties", ".env",
})
#: Имена файлов без расширения, которые являются текстовыми материалами.
_SEARCHABLE_FILENAMES = frozenset({
    "Dockerfile", "Makefile", "Procfile", "Jenkinsfile", "Vagrantfile",
    "docker-compose.yml", "docker-compose.yaml",
})
#: Локальная карта: предохранитель обхода (не квота инструкций/чтения).
_LOCAL_TREE_MAX_ENTRIES = 20_000
#: Каталоги инструментов/зависимостей: в git-дереве репозитория их нет, а
#: на диске checkout они могут содержать десятки тысяч файлов. Обход карты
#: их пропускает; явное чтение конкретного файла этим списком не ограничено.
_LOCAL_TREE_SKIP_DIRS = frozenset({
    "__pycache__", "node_modules", ".venv", "venv", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".cache", "build", "dist",
})


# ── env-only конфигурация (прецедент `ARTICLE_TOOL_ENABLED`) ────────────────

def source_read_enabled() -> bool:
    """Kill-switch ``SOURCE_READ_ENABLED`` (env-only, default ON)."""
    try:
        return bool(getattr(settings, "SOURCE_READ_ENABLED", True))
    except Exception:      # pragma: no cover - защитная ветка
        return True


def _bounded_int(name: str, default: int, ceiling: int) -> int:
    """env-целое с потолком: мусор/0/минус → дефолт, больше потолка → потолок.

    Остаётся ТОЛЬКО для физического предела одной порции файла
    (`SOURCE_READ_MAX_FILE_BYTES`); искусственные потолки чтения через него
    больше не считаются.
    """
    try:
        value = int(getattr(settings, name, default))
    except (TypeError, ValueError):
        return default
    if value <= 0:
        return default
    return min(value, ceiling)


def _env_policy_int(name: str) -> int:
    """Явная политика оператора из env: ``0`` = переменная не задана.

    Отличие от ``settings.SOURCE_READ_*`` важно: у settings есть заводское
    значение (3/1/8), и по нему нельзя отличить «оператор выбрал 3» от
    «заводской потолок». Политика применяется только если переменная реально
    задана; мусор/ноль/минус = политики нет (не подменять её дефолтом).
    """
    raw = os.environ.get(name)
    if raw is None:
        return 0
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return 0
    return value if value > 0 else 0


def max_files() -> int:
    """Явный лимит файлов за вызов; ``0`` = искусственного лимита нет."""
    return _env_policy_int("SOURCE_READ_MAX_FILES")


def max_depth() -> int:
    """Явный лимит глубины follow-up; ``0`` = искусственного лимита нет."""
    return _env_policy_int("SOURCE_READ_MAX_DEPTH")


def max_requests() -> int:
    """Явный лимит сетевых вызовов на ЗАПРОС; ``0`` = лимита нет.

    Счётчик — per-request (см. ``_RunState.network_baseline``): исчерпание
    предыдущим независимым запросом не переносится на следующий.
    """
    return _env_policy_int("SOURCE_READ_MAX_REQUESTS")


async def budget_limits_enforced(chat_id: int | None = None) -> bool:
    """Effective ``flags.budgets_enabled`` через существующий ``budget_gate``.

    OFF означает «искусственные пределы не применяются»; ошибка резолва НЕ
    включает enforcement (заводского потолка больше нет — включать нечего).
    """
    try:
        from services import budget_gate
        return bool(await budget_gate.budgets_enabled(chat_id))
    except Exception:      # pragma: no cover - защитная ветка
        logger.warning("[source_reader] budgets predicate unavailable — "
                       "artificial caps stay disengaged | chat=%s", chat_id)
        return False


def max_file_bytes() -> int:
    """Предел байтов ОДНОГО файла — реальная память/транспорт (§C1 438)."""
    return _bounded_int("SOURCE_READ_MAX_FILE_BYTES", _DEFAULT_MAX_FILE_BYTES,
                        64 * 1024 * 1024)


def content_scan_budget_bytes() -> int:
    """Физический предел сканирования содержимого за один вызов.

    Это не semantic top-N: при исчерпании поиск не обрывается, а возвращает
    `partial` + cursor и продолжается следующим вызовом с того же места.
    ``SOURCE_READ_CONTENT_SCAN_BYTES`` позволяет оператору уменьшить/увеличить
    физический бюджет; мусор/0 → заводское значение.
    """
    raw = os.environ.get("SOURCE_READ_CONTENT_SCAN_BYTES")
    default = int(globals().get("_CONTENT_SCAN_BUDGET_BYTES",
                                _CONTENT_SCAN_BUDGET_BYTES) or 0)
    if raw is None:
        return max(64 * 1024, default)
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        value = 0
    if value <= 0:
        return max(64 * 1024, default)
    return min(value, 256 * 1024 * 1024)


def github_token() -> str:
    """Опциональная авторизация: только env, значение никогда не логируется."""
    try:
        return str(getattr(settings, "SOURCE_READ_GITHUB_TOKEN", "") or "").strip()
    except Exception:      # pragma: no cover - защитная ветка
        return ""


# ── SELF-DIAG-01 / D4-B: repo identity и локальный snapshot ─────────────────

def local_snapshot_root() -> str:
    """Явно настроенный корень snapshot (env ``SELF_DIAG_LOCAL_REPO_ROOT``).

    Это ТОЛЬКО явная настройка оператора. Пустое значение не означает
    «локального источника нет»: фактический корень приложения определяется
    автоматически из runtime/deploy identity (``resolve_local_source``,
    SXR-E2/E4). Путь хоста наружу не отдаётся.
    """
    try:
        return str(getattr(settings, "SELF_DIAG_LOCAL_REPO_ROOT", "") or "").strip()
    except Exception:      # pragma: no cover - защитная ветка
        return ""


# ── SXR-E: автоматический local-first (собственный production-код) ──────────
#
# Порядок источников для собственного приложения (owner §E4):
#   1. проверенный локальный источник фактически работающей версии;
#   2. другой локальный snapshot с честной идентичностью;
#   3. GitHub по точному deployed commit / обоснованному ref;
#   4. честный partial result.
#
# Корень берётся из явной настройки ``SELF_DIAG_LOCAL_REPO_ROOT`` либо из
# runtime identity (каталог фактически исполняемого приложения). Произвольный
# cwd процесса как «подтверждённый корень» НЕ используется. Ничего не
# клонируется и не индексируется: читаются существующие файлы.

LOCAL_ROOT_CONFIGURED = "configured"
LOCAL_ROOT_RUNTIME = "runtime_identity"
LOCAL_ROOT_NONE = "none"

#: Чем подтверждён локальный источник (различать, а не смешивать).
LOCAL_VERIFICATION_VERIFIED_RUNNING = "verified_running"
LOCAL_VERIFICATION_VERIFIED_SNAPSHOT = "verified_deployed_snapshot"
LOCAL_VERIFICATION_DEPLOYED_FILES = "deployed_files"
LOCAL_VERIFICATION_RUNNING_UNVERIFIED = "running_unverified"
LOCAL_VERIFICATION_LOCAL_SNAPSHOT = "local_snapshot"
LOCAL_VERIFICATION_ORIGIN_MISMATCH = "origin_mismatch"
LOCAL_VERIFICATION_UNAVAILABLE = "unavailable"

LOCAL_VERIFICATIONS = frozenset({
    LOCAL_VERIFICATION_VERIFIED_RUNNING,
    LOCAL_VERIFICATION_VERIFIED_SNAPSHOT,
    LOCAL_VERIFICATION_DEPLOYED_FILES,
    LOCAL_VERIFICATION_RUNNING_UNVERIFIED,
    LOCAL_VERIFICATION_LOCAL_SNAPSHOT,
    LOCAL_VERIFICATION_ORIGIN_MISMATCH,
    LOCAL_VERIFICATION_UNAVAILABLE,
})
#: Источник можно читать (это код приложения), даже если версия не доказана.
LOCAL_USABLE_VERIFICATIONS = frozenset({
    LOCAL_VERIFICATION_VERIFIED_RUNNING,
    LOCAL_VERIFICATION_VERIFIED_SNAPSHOT,
    LOCAL_VERIFICATION_DEPLOYED_FILES,
    LOCAL_VERIFICATION_RUNNING_UNVERIFIED,
    LOCAL_VERIFICATION_LOCAL_SNAPSHOT,
})
#: Версия подтверждена (commit binding или сверка с манифестом деплоя).
LOCAL_VERSION_VERIFIED = frozenset({
    LOCAL_VERIFICATION_VERIFIED_RUNNING,
    LOCAL_VERIFICATION_VERIFIED_SNAPSHOT,
    LOCAL_VERIFICATION_DEPLOYED_FILES,
})

#: Revision-токен локального чтения: commit checkout, файлы деплоя или файлы
#: процесса. Не-commit токены наружу выдаются как есть и НЕ маскируются под SHA.
LOCAL_REVISION_CHECKOUT = "checkout"
LOCAL_REVISION_DEPLOYED_FILES = "deployed_files"
LOCAL_REVISION_FILES = "files"
LOCAL_REVISION_NONE = "none"

LOCAL_SOURCE_SCHEMA = 1

#: Причины, при которых локальный источник просто НЕ МОЖЕТ отдать нужную
#: ревизию/файл (доступность). Только для них допустим ровно один удалённый
#: маршрут по deployed commit (owner §E4, пункт 3).
#:
#: Отказы безопасности/политики (`path_denied`, `path_is_directory`,
#: `file_too_large`, `binary_content`) сюда НЕ входят: подмена их удалённым
#: чтением обходила бы тот же запрет и выдавала бы отказ за успех.
LOCAL_FALLBACK_DETAILS = frozenset({
    "commit_not_available",
    "no_revision",
    "root_missing",
    "read_error",
})

#: Файлы, которыми подтверждается «это дерево Adminbot и его можно читать
#: сервисному пользователю». Только наличие/читаемость, без исполнения.
_APP_ROOT_MARKERS = ("services/source_reader.py", "config/settings.py")


def runtime_application_root() -> Path | None:
    """Каталог фактически исполняемого приложения (runtime identity, не cwd)."""
    try:
        module = Path(__file__).resolve()
    except (OSError, RuntimeError):      # pragma: no cover - защитная ветка
        return None
    package = module.parent
    root = package.parent
    try:
        if not package.is_dir() or not root.is_dir():
            return None
    except OSError:      # pragma: no cover - защитная ветка
        return None
    return root


def _runtime_process_started_at():
    """Существующий источник ``status.started_at`` (без нового хранилища)."""
    try:
        from services.status_service import status as _status
        return getattr(_status, "started_at", None)
    except Exception:      # pragma: no cover - статус недоступен
        return None


def _probe_app_root(root: Path) -> tuple[bool, bool, str]:
    """Права сервисного пользователя и признаки дерева приложения.

    Возвращает ``(readable, markers_present, reason)``. Проверяется фактическое
    чтение каталога (а не только ``os.access``) и читаемость хотя бы одного
    известного файла приложения. Секреты не запрашиваются.

    Произвольный непустой каталог НЕ считается корнем приложения: без маркера
    и без подтверждённого ``repo_origin`` источник помечается недоступным
    (owner §E2: cwd/чужой каталог не становятся production-источником без
    проверки).
    """
    entries = 0
    try:
        with os.scandir(root) as iterator:
            for _entry in iterator:
                entries += 1
                if entries >= 1:
                    break
    except PermissionError:
        return False, False, "permission_denied"
    except (OSError, ValueError):
        return False, False, "root_unreadable"
    if entries <= 0:
        return True, False, "root_empty"
    for rel in _APP_ROOT_MARKERS:
        candidate = root.joinpath(*rel.split("/"))
        try:
            if not candidate.is_file():
                continue
            with candidate.open("rb") as handle:
                handle.read(1)
            break
        except PermissionError:
            return False, False, "permission_denied"
        except (OSError, ValueError):
            continue
    else:
        # Маркеров нет: корнем может быть только дерево с подтверждённым
        # repo_origin (проверяется вызывающим по identity).
        return True, False, "app_markers_missing"
    return True, True, ""


def _local_revision(identity: dict) -> tuple[str, str]:
    """Revision-токен локального чтения и его вид (без фабрикации SHA)."""
    checkout = str(identity.get("checkout_sha") or "").strip().lower()
    if re.fullmatch(r"[0-9a-f]{40}", checkout):
        return checkout, LOCAL_REVISION_CHECKOUT
    deployed = str(identity.get("deployed_sha") or "").strip().lower()
    if re.fullmatch(r"[0-9a-f]{40}", deployed):
        return deployed, LOCAL_REVISION_DEPLOYED_FILES
    version = identity.get("version_provenance")
    runtime_version = ""
    if isinstance(version, dict):
        runtime_version = str(version.get("runtime") or "").strip()
    if runtime_version:
        safe = re.sub(r"[^0-9A-Za-z_.-]", "-", runtime_version)[:40]
        return f"files-{safe}", LOCAL_REVISION_FILES
    return "", LOCAL_REVISION_NONE


def _local_source_state(*, identity: dict, root_source: str,
                        expected_origin: str, readable: bool,
                        markers_present: bool,
                        probe_reason: str = "") -> dict:
    """Единственное правило классификации локального источника.

    Отвечает на «что это локальный код и можно ли его читать», не подменяя
    deployed SHA, checkout SHA, runtime identity и доступные файлы.

    ``markers_present`` — найден файл-маркер приложения. Дерево без маркера
    принимается только при подтверждённом ``repo_origin`` (owner §E2).
    """
    identity = identity if isinstance(identity, dict) else {}
    provenance = identity.get("version_provenance")
    provenance = provenance if isinstance(provenance, dict) else {}
    checkout_sha = str(identity.get("checkout_sha") or "").strip().lower()
    deployed_sha = str(identity.get("deployed_sha") or "").strip().lower()
    git_present = bool(re.fullmatch(r"[0-9a-f]{40}", checkout_sha))
    observed_origin = normalize_repo_origin(identity.get("repo_origin"))
    git_origin_match = None
    if git_present and observed_origin:
        git_origin_match = bool(
            expected_origin
            and observed_origin.casefold() == expected_origin.casefold())
    files_present = bool(markers_present) or git_origin_match is True
    is_runtime_root = root_source == LOCAL_ROOT_RUNTIME
    identity_code = str(identity.get("code") or "unknown")
    manifest_version = provenance.get("manifest")
    version_consistent = provenance.get("consistent")
    dirty = identity.get("dirty")
    revision, revision_kind = _local_revision(identity)
    reason = ""
    note = ""
    if not readable or not files_present:
        verification = LOCAL_VERIFICATION_UNAVAILABLE
        reason = probe_reason or "root_unreadable"
    elif git_origin_match is False:
        # Чужой репозиторий не может служить источником собственного кода.
        verification = LOCAL_VERIFICATION_ORIGIN_MISMATCH
        reason = "repo_origin_mismatch"
    elif identity_code in ("verified_deployed",
                           "verified_running_checkout"):
        verification = (LOCAL_VERIFICATION_VERIFIED_RUNNING if is_runtime_root
                        else LOCAL_VERIFICATION_VERIFIED_SNAPSHOT)
    elif revision_kind == LOCAL_REVISION_CHECKOUT:
        verification = (LOCAL_VERIFICATION_RUNNING_UNVERIFIED if is_runtime_root
                        else LOCAL_VERIFICATION_LOCAL_SNAPSHOT)
    elif revision_kind == LOCAL_REVISION_DEPLOYED_FILES:
        # Выложенные файлы + манифест деплоя, Git-истории нет: SHA не
        # доказывается, версия сверена только по метке манифеста.
        if version_consistent is False:
            verification = (LOCAL_VERIFICATION_RUNNING_UNVERIFIED
                            if is_runtime_root
                            else LOCAL_VERIFICATION_LOCAL_SNAPSHOT)
            reason = "version_conflict"
        else:
            verification = LOCAL_VERIFICATION_DEPLOYED_FILES
    elif is_runtime_root:
        verification = LOCAL_VERIFICATION_RUNNING_UNVERIFIED
    else:
        verification = LOCAL_VERIFICATION_LOCAL_SNAPSHOT
    deployed_matches_checkout = bool(
        deployed_sha and checkout_sha and deployed_sha == checkout_sha)
    if verification == LOCAL_VERIFICATION_VERIFIED_RUNNING:
        if deployed_matches_checkout:
            note = ("локальный код работающей версии подтверждён: deployed SHA "
                    "совпадает с checkout, рабочее дерево чистое")
        else:
            # deployed_sha неизвестен (устаревший/отсутствующий манифест) —
            # подтверждены только live-факты работающего checkout, а не
            # совпадение deployed SHA. Утверждать совпадение нельзя.
            manifest_state = ("deploy-манифест устарел"
                              if identity.get("manifest_stale")
                              else "deployed SHA неизвестен")
            note = ("локальный код работающей версии подтверждён по live-"
                    "фактам: процесс запущен после HEAD-коммита, рабочее "
                    f"дерево чистое, версия совпадает; {manifest_state}, "
                    "deployed SHA не подтверждён и с checkout не сравнивается")
    elif verification == LOCAL_VERIFICATION_VERIFIED_SNAPSHOT:
        if deployed_matches_checkout:
            note = "подтверждённый локальный snapshot деплой-версии"
        else:
            note = ("читается локальный snapshot checkout; deployed-манифест "
                    "устарел или отсутствует, deployed SHA не подтверждён")
    elif verification == LOCAL_VERIFICATION_DEPLOYED_FILES:
        note = ("читаются выложенные файлы работающей версии без Git-истории: "
                "SHA не подтверждён, сверена только метка версии манифеста")
    elif verification == LOCAL_VERIFICATION_RUNNING_UNVERIFIED:
        note = ("читаются исполняемые файлы процесса; соответствие "
                "деплой-версии не подтверждено")
    elif verification == LOCAL_VERIFICATION_LOCAL_SNAPSHOT:
        note = ("читается локальный snapshot; это не доказательство версии "
                "работающего процесса")
    elif verification == LOCAL_VERIFICATION_ORIGIN_MISMATCH:
        note = ("repo_origin локального дерева не совпадает с ожидаемым "
                "источником собственного кода")
    elif verification == LOCAL_VERIFICATION_UNAVAILABLE:
        note = "локальный источник недоступен (права/файлы/корень)"
    if git_present:
        # «verified_deployed» — только когда deployed SHA реально известен и
        # совпадает с checkout. При устаревшем манифесте подтверждён лишь
        # работающий checkout (verification=verified_running), а deployment
        # identity остаётся неизвестной: не выдаём её за verified.
        local_source_verification = (
            "verified_deployed"
            if (deployed_matches_checkout
                and verification in (LOCAL_VERIFICATION_VERIFIED_RUNNING,
                                     LOCAL_VERIFICATION_VERIFIED_SNAPSHOT))
            else "local_unverified")
    elif identity:
        local_source_verification = "local_unverified"
    else:
        local_source_verification = "unknown"
    return {
        "schema": LOCAL_SOURCE_SCHEMA,
        "root_source": root_source,
        "is_runtime_root": is_runtime_root,
        "readable": bool(readable),
        "files_present": bool(files_present),
        "expected_origin": expected_origin,
        "repo_origin": observed_origin,
        "repo_origin_match": git_origin_match,
        "git_present": git_present,
        "manifest_present": manifest_version is not None,
        "manifest_stale": bool(identity.get("manifest_stale")),
        "manifest_stale_reason": str(
            identity.get("manifest_stale_reason") or ""),
        "identity_code": identity_code,
        "identity_reason": str(identity.get("reason") or ""),
        "deployed_sha": deployed_sha or None,
        "checkout_sha": checkout_sha or None,
        "dirty": dirty if isinstance(dirty, bool) else None,
        "runtime_version": provenance.get("runtime"),
        "manifest_version": manifest_version,
        "version_consistent": (version_consistent
                               if isinstance(version_consistent, bool)
                               else None),
        "revision": revision,
        "revision_kind": revision_kind,
        "verification": verification,
        "version_verified": verification in LOCAL_VERSION_VERIFIED,
        "commit_bound": bool(revision_kind == LOCAL_REVISION_CHECKOUT
                             and dirty is False),
        "usable": verification in LOCAL_USABLE_VERIFICATIONS and bool(revision),
        "reason": reason,
        "note": note,
        "local_source_verification": local_source_verification,
        "identity": identity,
    }


def _local_source_public(record: dict) -> dict:
    """Наружная часть записи локального источника: без путей хоста."""
    if not isinstance(record, dict):
        return {}
    keys = (
        "schema", "root_source", "is_runtime_root", "repo_origin",
        "repo_origin_match", "git_present", "manifest_present",
        "manifest_stale", "manifest_stale_reason",
        "identity_code", "identity_reason", "deployed_sha", "checkout_sha",
        "dirty", "runtime_version", "manifest_version", "version_consistent",
        "revision", "revision_kind", "verification", "version_verified",
        "commit_bound", "usable", "reason", "note",
        "local_source_verification",
    )
    return {key: record.get(key) for key in keys}


def resolve_local_source(*, repo_origin=None, root=None, runtime_root=None,
                         configured_root=None, identity_reader=None,
                         process_started_at=None) -> dict:
    """Автоматически определить доступный локальный production-источник.

    Приоритет корня: явный ``root`` → ``SELF_DIAG_LOCAL_REPO_ROOT`` → каталог
    фактически исполняемого приложения (runtime identity). Cwd процесса не
    рассматривается как корень. Функция не бросает и не ходит в сеть.
    """
    expected_origin = (normalize_repo_origin(repo_origin)
                       or configured_repo_origin())
    if process_started_at is None:
        process_started_at = _runtime_process_started_at()
    configured = (str(configured_root).strip() if configured_root is not None
                  else local_snapshot_root())
    candidates: list[tuple[str, str]] = []
    if root is not None and str(root).strip():
        candidates.append((str(root).strip(), LOCAL_ROOT_CONFIGURED))
    if configured:
        candidates.append((configured, LOCAL_ROOT_CONFIGURED))
    if runtime_root is None:
        runtime_root = runtime_application_root()
    if runtime_root is not None:
        candidates.append((str(runtime_root), LOCAL_ROOT_RUNTIME))

    attempts: list[dict] = []
    seen: set[str] = set()
    fallback_record: dict | None = None
    for raw_root, root_source in candidates:
        try:
            candidate = Path(raw_root)
            if not candidate.exists():
                attempts.append({"root_source": root_source,
                                 "verification": LOCAL_VERIFICATION_UNAVAILABLE,
                                 "reason": "root_missing"})
                continue
            if not candidate.is_dir():
                attempts.append({"root_source": root_source,
                                 "verification": LOCAL_VERIFICATION_UNAVAILABLE,
                                 "reason": "root_not_dir"})
                continue
            resolved = candidate.resolve()
        except (OSError, RuntimeError, ValueError):
            attempts.append({"root_source": root_source,
                             "verification": LOCAL_VERIFICATION_UNAVAILABLE,
                             "reason": "root_unreadable"})
            continue
        key = str(resolved)
        if key in seen:
            continue
        seen.add(key)
        readable, markers_present, probe_reason = _probe_app_root(resolved)
        identity: dict = {}
        if readable:
            try:
                if identity_reader is not None:
                    identity = identity_reader(resolved) or {}
                else:
                    from services import deploy_identity as _di
                    identity = _di.collect_identity(
                        resolved, process_started_at=process_started_at) or {}
            except Exception:      # pragma: no cover - identity не рвёт выбор
                identity = {}
        state = _local_source_state(
            identity=identity if isinstance(identity, dict) else {},
            root_source=root_source, expected_origin=expected_origin,
            readable=readable, markers_present=markers_present,
            probe_reason=probe_reason)
        state["root"] = str(resolved)
        state["attempts"] = list(attempts)
        if state["usable"]:
            return state
        attempts.append({"root_source": root_source,
                         "verification": state["verification"],
                         "reason": state["reason"]})
        # Первый непустой кандидат остаётся в записи, даже если не подтверждён:
        # наружу уходит честная причина, а не пустота.
        if fallback_record is None or state.get("identity"):
            fallback_record = state
        continue
    empty = _local_source_state(
        identity={}, root_source=LOCAL_ROOT_NONE,
        expected_origin=expected_origin, readable=False,
        markers_present=False, probe_reason="root_missing")
    empty["root"] = None
    empty["attempts"] = attempts
    return fallback_record or empty


def normalize_repo_origin(value: Any) -> str | None:
    """URL/спека → канонический ``owner/name`` без схемы и userinfo.

    Принимает ``owner/name``, ``https://user:token@host/owner/name.git``,
    ``git@host:owner/name.git``. Credentials/схема/host отбрасываются;
    невалидная форма → ``None``. Значение никогда не содержит секретов.
    """
    text = str(value or "").strip().strip('"').strip("'")
    if not text:
        return None
    if "://" in text:
        try:
            parts = urlsplit(text)
        except ValueError:
            return None
        if parts.scheme.lower() not in ("http", "https", "ssh", "git"):
            return None
        if not parts.hostname:
            return None
        path = unquote(parts.path)
    elif ":" in text and "@" in text.split(":", 1)[0]:
        # scp-подобный remote: git@github.com:owner/name.git
        path = text.split(":", 1)[1]
    else:
        path = text
    path = path.replace("\\", "/").strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    segments = [part for part in path.split("/") if part]
    if len(segments) != 2:
        return None
    owner, name = segments
    if any(part in (".", "..") for part in (owner, name)):
        return None
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner):
        return None
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        return None
    return f"{owner}/{name}"


#: Последнее наблюдённое эффективное значение — только для события смены.
#: Нормализованный non-secret идентификатор; никакого кэша identity.
_REPO_ORIGIN_LAST: str | None = None


def configured_repo_origin() -> str:
    """Канонический repo identity из hot-слоя; default — §2.4.

    Смена разрешена только явной owner-настройкой (param_catalog/hot).
    Событие ``self_diag.repo_identity_changed`` фиксируется при первом
    наблюдении нового значения (old/new); actor пишется существующей строкой
    ``[api] config updated | key=... | by=...`` на записи настройки.
    """
    global _REPO_ORIGIN_LAST
    try:
        raw = hot.get(REPO_ORIGIN_SETTING_KEY, DEFAULT_REPO_ORIGIN)
    except Exception:      # pragma: no cover - hot-слой не рвёт чтение
        raw = DEFAULT_REPO_ORIGIN
    origin = normalize_repo_origin(raw)
    if origin is None:
        if str(raw or "").strip():
            logger.warning("[self_diag] repo_origin invalid | using default")
        origin = DEFAULT_REPO_ORIGIN
    previous = _REPO_ORIGIN_LAST
    if previous is not None and previous != origin:
        logger.info("[self_diag] repo_identity_changed | old=%s | new=%s "
                    "| by=config", previous, origin)
    _REPO_ORIGIN_LAST = origin
    return origin


def resolve_self_repo_identity() -> dict:
    """Каноническая идентичность СВОЕГО репозитория для исследования кода.

    SELF-DIAG-01 corrective (§3/§4) + SMART stage E: вызывается ТОЛЬКО после
    структурированного решения модели ``diagnostic_research.target == self``.
    Собственный репозиторий — известная часть окружения, а не внешний адрес,
    который пользователь обязан присылать каждый раз.

    Local-first (owner §E1–§E4): сначала проверенный локальный источник
    фактически работающей версии; затем другой локальный snapshot с честной
    идентичностью; затем GitHub по точному deployed commit; иначе честный
    partial (``unverified_revision``). ``master`` по умолчанию не читается.

    Ничего не исполняет и не бросает: ошибка identity → честные ``None``/
    ``unknown`` + причина, не выдуманный SHA. Путь хоста наружу не попадает.
    """
    repo = configured_repo_origin()
    local: dict = {}
    error = ""
    try:
        local = resolve_local_source(repo_origin=repo)
    except Exception as exc:      # pragma: no cover - защитная ветка
        error = type(exc).__name__
    record = local.get("identity") if isinstance(local.get("identity"), dict) \
        else {}
    deployed_sha = str(record.get("deployed_sha") or "").strip().lower() or ""
    checkout_sha = str(record.get("checkout_sha") or "").strip().lower() or ""
    local_verification = str(
        local.get("local_source_verification")
        or record.get("local_source_verification") or "unknown")
    match = (bool(deployed_sha and checkout_sha
                  and deployed_sha == checkout_sha)
             if deployed_sha and checkout_sha else None)
    verification = str(local.get("verification") or
                       LOCAL_VERIFICATION_UNAVAILABLE)
    revision_kind = str(local.get("revision_kind") or LOCAL_REVISION_NONE)
    usable = bool(local.get("usable"))
    if usable and revision_kind == LOCAL_REVISION_CHECKOUT:
        ref = ""
        if deployed_sha and deployed_sha == checkout_sha:
            ref_source = "deployed_sha"
        elif deployed_sha:
            ref_source = "local_checkout_unverified"
        elif verification == LOCAL_VERIFICATION_VERIFIED_RUNNING:
            # Манифест устарел/недоступен, но live-факты подтверждают, что
            # процесс исполняет именно этот checkout HEAD.
            ref_source = "running_checkout"
        else:
            ref_source = "local_snapshot"
    elif usable and revision_kind == LOCAL_REVISION_DEPLOYED_FILES:
        # Выложенные файлы без Git-истории: SHA не выдумывается, ref пуст —
        # читается текущий revision-токен локального провайдера.
        ref, ref_source = "", "deployed_files"
    elif usable:
        ref, ref_source = "", "local_snapshot"
    elif deployed_sha:
        # Локальный источник недоступен: допустимый fallback — ровно
        # deployed commit, без подстановки ветки по умолчанию.
        ref, ref_source = deployed_sha, "deployed_sha"
    else:
        ref, ref_source = "", "unverified_revision"
    note = ""
    if ref_source == "deployed_sha" and usable:
        note = ("читается проверенный локальный код работающей версии: "
                "deployed SHA совпадает с checkout")
    elif ref_source == "deployed_sha":
        note = ("локальный источник недоступен; читается удалённый commit "
                "работающей версии (deployed SHA)")
    elif ref_source == "local_checkout_unverified":
        note = ("deployed SHA не подтверждён локальным checkout; читается "
                "локальная версия, соответствие работающему процессу не "
                "доказано")
    elif ref_source == "deployed_files":
        note = ("читаются выложенные файлы работающей версии без "
                "Git-истории: SHA не подтверждён, сверена только метка "
                "версии манифеста")
    elif ref_source == "running_checkout":
        note = ("deployed-манифест устарел или отсутствует; читается checkout "
                "HEAD, который совпадает с работающим процессом по live-"
                "фактам (запуск после HEAD-коммита, чистое дерево, версия)")
    elif ref_source == "local_snapshot":
        note = ("deployed SHA недоступен; читается локальный проверяемый "
                "snapshot, это не доказательство версии работающего процесса")
    elif ref_source == "unverified_revision":
        note = ("точную версию подтвердить нельзя: локального источника и "
                "deployed SHA нет; чтение ветки по умолчанию (master) вместо "
                "рабочей версии не выполняется")
    if ref_source == "local_checkout_unverified" and deployed_sha:
        note += ("; точная deployed-версия доступна удалённо как commit "
                 f"{deployed_sha[:12]}")
    return {
        "target": "self",
        "repo": repo,
        "ref": ref,
        "ref_source": ref_source,
        "deployed_sha": deployed_sha or None,
        "checkout_sha": checkout_sha or None,
        "deployed_matches_checkout": match,
        "local_source_verification": local_verification,
        "dirty": record.get("dirty"),
        "conflict": list(record.get("conflict") or ()),
        "manifest_stale": bool(record.get("manifest_stale")),
        "manifest_stale_reason": str(
            record.get("manifest_stale_reason") or ""),
        "local_snapshot": usable,
        "identity_error": error,
        "note": note,
        # SXR-E6: выбранный источник и причина выбора — без пути хоста.
        "source": ("local" if usable else ("remote" if deployed_sha else "none")),
        "verification": verification,
        "root_source": str(local.get("root_source") or LOCAL_ROOT_NONE),
        "revision_kind": revision_kind,
        "version_verified": bool(local.get("version_verified")),
        "files_only": revision_kind != LOCAL_REVISION_CHECKOUT,
        "exact_remote_commit": deployed_sha or None,
        "selection_reason": str(local.get("reason") or ""),
        "source_note": str(local.get("note") or ""),
    }


# ── отказ провайдера (структурный, без свободного текста наружу) ─────────────

class SourceFetchError(Exception):
    """Отказ source-endpoint: код/стадия/http/retryable/detail (R17-safe).

    ``detail`` — закрытый машинный тег (``host_not_supported``, ``symlink``…),
    никогда не URL и не текст ответа."""

    def __init__(self, code: str, stage: str = STAGE_FETCH, *,
                 http: int = 0, retryable: bool = False,
                 detail: str = "") -> None:
        self.code = str(code or ERR_PROVIDER_UNAVAILABLE)
        self.stage = stage if stage in STAGES else STAGE_FETCH
        self.http = int(http or 0)
        self.retryable = bool(retryable)
        # Закрытый тег остаётся дословным для внутренней логики исходов
        # (`_outcome_for_error` сверяет его по списку); наружу — только через
        # `to_payload()`/сообщение, где значение проходит существующий
        # sanitizer проекта (SD1-D2-29: structured exception messages).
        self.detail = str(detail or "")[:60]
        super().__init__(f"code={self.code} | stage={self.stage} | "
                         f"http={self.http} | "
                         f"detail={_sanitize_diagnostic_text(self.detail)}")

    @property
    def reason_code(self) -> str:
        return _REASON_FOR_CODE.get(self.code, self.code)

    def to_payload(self) -> dict:
        return {"code": self.code, "stage": self.stage, "http": self.http,
                "retryable": self.retryable,
                "detail": _sanitize_diagnostic_text(self.detail)}


# ── структуры данных провайдера ─────────────────────────────────────────────

@dataclass(frozen=True)
class RepoInfo:
    """Репозиторий как его отдаёт провайдер (никаких выдуманных полей)."""

    owner: str
    name: str
    default_branch: str = ""
    language: str = ""
    stars: int = 0
    description: str = ""
    pushed_at: str = ""

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"

    @property
    def html_url(self) -> str:
        return f"{HTML_BASE}/{self.full_name}"

    def as_candidate(self) -> dict:
        return {"repo": self.full_name, "stars": int(self.stars or 0),
                "language": self.language, "description": self.description,
                "url": self.html_url}


@dataclass(frozen=True)
class TreeEntry:
    path: str
    kind: str = "blob"          # blob|tree|commit (как отдаёт API)
    sha: str = ""
    size: int = 0


@dataclass
class TreeListing:
    entries: list[TreeEntry] = field(default_factory=list)
    truncated: bool = False


@dataclass(frozen=True)
class SourceFile:
    """Байты файла + провенанс (``endpoint`` — id вызова, не URL).

    ``page`` заполняется только при постраничном чтении oversized-текста:
    ``{line_start, line_end, total_lines, portion_bytes, budget_bytes,
    truncated, next_line_start}`` — номера строк АБСОЛЮТНЫЕ по файлу.
    """

    path: str
    data: bytes
    sha: str = ""
    size: int = 0
    endpoint: str = ENDPOINT_CONTENTS
    page: dict | None = None


def _control_bytes(raw: bytes) -> int:
    """Служебные байты строки: тот же канон, что у ``decode_source_bytes``.

    Считаются только управляющие символы, НЕ являющиеся текстовыми
    (``\\t``/``\\n``/``\\r``/``\\f``/``\\v`` — легальные байты исходника).
    """
    return sum(1 for byte in raw if byte < 0x20
               and byte not in (0x09, 0x0A, 0x0D, 0x0C, 0x0B))


# ── разбор ссылок (по ФОРМЕ URL, без словарей имён) ─────────────────────────

_LINE_FRAGMENT_RE = re.compile(r"^L(\d+)(?:-L?(\d+))?$", re.IGNORECASE)
_HEX_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
_README_RE = re.compile(r"^readme(?:$|[._-])", re.IGNORECASE)
_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True)
class ParsedSourceUrl:
    """Разобранная ссылка: форма URL → (host, repo, вид, ref/path кандидаты)."""

    host: str
    supported: bool = True
    owner: str = ""
    repo: str = ""
    kind: str = KIND_OTHER
    ref: str = ""
    path: str = ""
    commit: str = ""
    line_start: int | None = None
    line_end: int | None = None
    #: (ref, path) — «самый длинный ref первым» (§2: слэши в названии ветки).
    ref_path_candidates: tuple[tuple[str, str], ...] = ()

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.repo}" if self.owner and self.repo else ""


def _fragment_range(fragment: str) -> tuple[int | None, int | None]:
    match = _LINE_FRAGMENT_RE.match(str(fragment or "").strip())
    if not match:
        return (None, None)
    start = int(match.group(1))
    end = int(match.group(2)) if match.group(2) else start
    if start < 1 or end < start:
        return (None, None)
    return (start, end)


def _ref_path_candidates(segments: list[str]) -> tuple[tuple[str, str], ...]:
    """Разбить хвост `/blob/<ref…>/<path>` на кандидатов (ref, path).

    Порядок — от самого КОРОТКОГО ref к длинному, максимум ``_MAX_REF_CANDIDATES``
    проверок. Почему не «самый длинный первым»: буквальное требование ТЗ —
    «правильно разрешать ветки, в названиях которых есть ``/``» (строка 1198),
    и оно выполняется при любом порядке («первый 200 = истина»); при порядке
    «длинный первым» обычная ссылка `blob/<branch>/<глубокий путь>` тратила бы
    до 4 запросов впустую на часовой квоте GitHub (60/час, риск R2), а ветка
    со слэшем при коротком порядке стоит ровно одну лишнюю пробу."""
    out: list[tuple[str, str]] = []
    for split in range(1, len(segments)):
        ref = "/".join(segments[:split])
        path = "/".join(segments[split:])
        if not ref or not path:
            continue
        out.append((ref, path))
        if len(out) >= _MAX_REF_CANDIDATES:
            break
    return tuple(out)


def _kind_for_path(path: str) -> str:
    """Вид источника по форме пути: README — документация, не исходник."""
    name = path.rsplit("/", 1)[-1] if path else ""
    return KIND_README if _README_RE.match(name or "") else KIND_FILE


def parse_source_url(url: Any) -> ParsedSourceUrl | None:
    """Разобрать ссылку на источник. Не бросает; None — это не URL вообще."""
    raw = str(url or "").strip()
    if not raw:
        return None
    try:
        parts = urlsplit(raw)
    except ValueError:
        return None
    if (parts.scheme or "").lower() not in ("http", "https"):
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        return None
    line_start, line_end = _fragment_range(parts.fragment)
    segments = [unquote(seg) for seg in parts.path.split("/") if seg]
    if host not in SUPPORTED_HOSTS:
        return ParsedSourceUrl(host=host, supported=False)
    if host == "api.github.com":
        # /repos/{o}/{r}/contents/{path}?ref=… (ref в query — слэши безопасны)
        if (len(segments) >= 4 and segments[0] == "repos"
                and segments[3] in ("contents", "blobs")):
            owner, repo = segments[1], segments[2]
            tail = segments[4:] if len(segments) > 4 else []
            path = "/".join(tail)
            ref = ""
            for pair in str(parts.query or "").split("&"):
                key, _, value = pair.partition("=")
                if key == "ref" and value:
                    ref = unquote(value)
            return ParsedSourceUrl(
                host="github.com", owner=owner, repo=repo,
                kind=_kind_for_path(path) if path else KIND_REPO,
                ref=ref, path=path,
                commit=ref if _HEX_RE.match(ref) else "",
                line_start=line_start, line_end=line_end,
                ref_path_candidates=((ref, path),) if ref and path else ())
        return ParsedSourceUrl(host="github.com", kind=KIND_OTHER)
    if host == "raw.githubusercontent.com":
        if len(segments) < 4:
            return ParsedSourceUrl(host=host, owner=(segments[0] if segments
                                                     else ""),
                                   repo=(segments[1] if len(segments) > 1
                                         else ""),
                                   kind=KIND_OTHER)
        owner, repo = segments[0], segments[1]
        candidates = _ref_path_candidates(segments[2:])
        ref, path = candidates[0] if candidates else ("", "")
        return ParsedSourceUrl(
            host="github.com", owner=owner, repo=repo,
            kind=_kind_for_path(path), ref=ref, path=path,
            commit=ref if _HEX_RE.match(ref) else "",
            line_start=line_start, line_end=line_end,
            ref_path_candidates=candidates)
    # github.com
    if len(segments) < 2:
        return ParsedSourceUrl(host=host, kind=KIND_OTHER)
    owner, repo, rest = segments[0], segments[1], segments[2:]
    if not rest:
        return ParsedSourceUrl(host=host, owner=owner, repo=repo,
                               kind=KIND_REPO, line_start=line_start,
                               line_end=line_end)
    head = rest[0].lower()
    if head in ("blob", "raw"):
        candidates = _ref_path_candidates(rest[1:])
        ref, path = candidates[0] if candidates else ("", "")
        return ParsedSourceUrl(
            host=host, owner=owner, repo=repo, kind=_kind_for_path(path),
            ref=ref, path=path,
            commit=ref if _HEX_RE.match(ref) else "",
            line_start=line_start, line_end=line_end,
            ref_path_candidates=candidates)
    if head == "tree":
        candidates = _ref_path_candidates(rest[1:]) if len(rest) > 1 else ()
        ref = candidates[0][0] if candidates else ""
        return ParsedSourceUrl(
            host=host, owner=owner, repo=repo, kind=KIND_DIRECTORY,
            ref=ref, path=("/".join(candidates[0][1].split("/")[:-1])
                           if candidates and candidates[0][1] else ""),
            commit=ref if _HEX_RE.match(ref) else "",
            line_start=line_start, line_end=line_end,
            ref_path_candidates=candidates)
    if head in ("issues", "pull", "releases", "wiki", "discussions"):
        kind = {"issues": KIND_ISSUE, "pull": KIND_PULL,
                "releases": KIND_RELEASE}.get(head, KIND_OTHER)
        return ParsedSourceUrl(host=host, owner=owner, repo=repo, kind=kind,
                               line_start=line_start, line_end=line_end)
    return ParsedSourceUrl(host=host, owner=owner, repo=repo, kind=KIND_OTHER,
                           line_start=line_start, line_end=line_end)


def parse_repo_spec(spec: Any) -> tuple[str, str] | None:
    """``"owner/name"`` (или ссылка на репозиторий) → (owner, name)."""
    text = str(spec or "").strip().strip("/")
    if not text:
        return None
    if "://" in text or text.lower().startswith(("github.com/", "www.")):
        parsed = parse_source_url(text if "://" in text
                                  else f"https://{text}")
        if parsed is not None and parsed.owner and parsed.repo:
            name = parsed.repo[:-4] if parsed.repo.endswith(".git") \
                else parsed.repo
            return (parsed.owner, name)
        return None
    parts = [part for part in text.split("/") if part]
    if len(parts) < 2:
        return None
    owner = parts[-2]
    name = parts[-1]
    if name.endswith(".git"):
        name = name[:-4]
    return (owner, name) if owner and name else None


# ── SELF-DIAG: разрешение «это мой собственный код» без выдуманного slug ─────
#
# Модель может назвать собственный репозиторий по-разному: точным
# ``owner/name``, голым именем проекта, URL (в т.ч. без схемы), путём внутри
# приложения или именем сервиса модуля. Все эти формы означают ОДНУ
# каноническую identity, если доказуемо указывают на неё. Внешний
# ``owner/name``, не совпадающий с каноном, не переписывается: он остаётся
# внешним запросом. Никакой GitHub-slug не достраивается из догадки.

SELF_REFERENCE_BARE = "bare_name"
SELF_REFERENCE_REPO = "canonical_repo"
SELF_REFERENCE_URL = "canonical_url"
SELF_REFERENCE_PATH = "app_path"
SELF_REFERENCE_SERVICE = "service_name"
SELF_REFERENCE_LOOSE = "loose_canonical_slug"


def _token_key(value: Any) -> str:
    """Сравнимая форма имени: регистр и разделители не значимы."""
    return re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())


def _self_origin(origin: Any) -> str:
    return normalize_repo_origin(origin) or configured_repo_origin()


def _resolution_root(root=None) -> Path | None:
    """Корень для проверки локальных путей/имён модулей (без сети)."""
    candidates = []
    if root is not None and str(root).strip():
        candidates.append(str(root).strip())
    configured = local_snapshot_root()
    if configured:
        candidates.append(configured)
    runtime = runtime_application_root()
    if runtime is not None:
        candidates.append(str(runtime))
    for raw in candidates:
        try:
            candidate = Path(raw)
            if candidate.is_dir():
                return candidate.resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            continue
    return None


def _local_relative_file(root: Path | None, rel: Any) -> str:
    """Существующий файл внутри ``root`` как repo-relative путь, иначе ``""``."""
    if root is None:
        return ""
    text = str(rel or "").strip().replace("\\", "/").strip("/")
    if not text or re.match(r"^[A-Za-z]:", text) or text.startswith("/"):
        return ""
    if any(part == ".." for part in text.split("/")):
        return ""
    if path_is_denied(text):
        return ""
    try:
        base = root.resolve(strict=True)
        parts = [part for part in text.split("/") if part not in ("", ".")]
        if not parts or any(part == ".." for part in parts):
            return ""
        if _has_symlink_component(base, parts):
            return ""
        resolved = (base / text).resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return ""
    try:
        if not resolved.is_file():
            return ""
        relative = resolved.relative_to(base).as_posix()
    except (OSError, ValueError):
        return ""
    if not relative or path_is_denied(relative):
        return ""
    return relative


def _local_module_path(root: Path | None, token: str) -> str:
    """Найти файл модуля по голому имени: ``<dir>/<token>.py``."""
    if root is None:
        return ""
    name = str(token or "").strip().strip("/")
    if not name or "/" in name or "\\" in name:
        return ""
    found: list[str] = []
    root_file = _local_relative_file(
        root, name if name.endswith(".py") else f"{name}.py")
    if root_file:
        found.append(root_file)
    try:
        entries = sorted(os.listdir(root), key=str.casefold)
    except OSError:
        entries = []
    for entry in entries:
        if entry.startswith(".") or entry in _LOCAL_TREE_SKIP_DIRS:
            continue
        if not (root / entry).is_dir():
            continue
        for rel in (f"{entry}/{name}.py", f"{entry}/{name}/__init__.py"):
            candidate = _local_relative_file(root, rel)
            if candidate:
                found.append(candidate)
    if not found:
        return ""
    return min(found, key=lambda item: (len(item.split("/")), item.casefold()))


def resolve_self_repo_reference(value: Any, *, origin: Any = None,
                                root: Any = None,
                                loose: bool = False) -> dict | None:
    """Распознать ссылку/имя/путь как СВОЙ репозиторий (или ``None``).

    ``loose=True`` дополнительно принимает ``owner/name``, у которого
    владелец ИЛИ имя совпадают с каноническими по ``_token_key``. Это
    используется только когда сервер уже знает ``diagnostic_research
    .target == self``: модель назвала собственный код неточно, а не прислала
    явный внешний репозиторий.
    """
    text = _sanitize_diagnostic_text(value).strip().strip("`'\"")
    text = text.strip()
    if not text:
        return None
    canonical = _self_origin(origin)
    try:
        owner, name = canonical.split("/", 1)
    except ValueError:
        return None
    owner_key, name_key = _token_key(owner), _token_key(name)
    local_root = _resolution_root(root)

    candidate = text
    if "://" not in candidate and re.match(
            r"^(?:www\.)?github\.com/", candidate, re.IGNORECASE):
        candidate = f"https://{candidate}"
    if "://" in candidate:
        parsed = parse_source_url(candidate)
        if parsed is None:
            return None
        if not parsed.supported:
            return None
        full = normalize_repo_origin(parsed.full_name) if parsed.full_name \
            else None
        if full is None or full.casefold() != canonical.casefold():
            return None
        inferred = ""
        if parsed.kind in (KIND_FILE, KIND_README) and parsed.path:
            inferred = _local_relative_file(local_root, parsed.path) \
                or parsed.path
        # Ветка/тег из URL — обозначение GitHub-ссылки, а не выбор чужой
        # ревизии: собственный код читается локально по текущему HEAD.
        # Точный 40-hex commit сохраняется (это явная ревизия).
        url_ref = str(parsed.ref or "")
        if not re.fullmatch(r"[0-9a-fA-F]{40}", url_ref):
            url_ref = ""
        return {"repo": canonical, "path": inferred,
                "ref": url_ref,
                "form": SELF_REFERENCE_URL, "requested": text}

    parts = [part for part in text.replace("\\", "/").strip("/").split("/")
             if part]
    if (len(parts) >= 2 and parts[0].casefold() == owner.casefold()
            and parts[1].casefold() == name.casefold()):
        tail = "/".join(parts[2:]).split("?", 1)[0].split("#", 1)[0]
        tail = tail.rstrip("/")
        if tail.endswith(".git"):
            tail = tail[:-4]
        inferred = ""
        if tail and not path_is_denied(tail):
            inferred = _local_relative_file(local_root, tail) or tail
        return {"repo": canonical, "path": inferred,
                "form": SELF_REFERENCE_REPO, "requested": text}

    normalized = normalize_repo_origin(text)
    if normalized is not None and normalized.casefold() == canonical.casefold():
        return {"repo": canonical, "path": "",
                "form": SELF_REFERENCE_REPO, "requested": text}

    if local_root is not None and parts:
        candidates = [text]
        if len(parts) >= 2:
            candidates.extend((f"{text}.py", f"{text}/__init__.py"))
        for rel in candidates:
            local = _local_relative_file(local_root, rel)
            if local:
                return {"repo": canonical, "path": local,
                        "form": SELF_REFERENCE_PATH, "requested": text}

    if len(parts) == 1:
        bare = parts[0][:-4] if parts[0].endswith(".git") else parts[0]
        if bare.casefold() == name.casefold() or (
                loose and _token_key(bare) in (owner_key, name_key)):
            return {"repo": canonical, "path": "",
                    "form": SELF_REFERENCE_BARE, "requested": text}
        local = _local_module_path(local_root, bare)
        if local:
            return {"repo": canonical, "path": local,
                    "form": SELF_REFERENCE_SERVICE, "requested": text}

    if loose and len(parts) == 2:
        if (_token_key(parts[0]) == owner_key
                or _token_key(parts[1]) == name_key):
            return {"repo": canonical, "path": "",
                    "form": SELF_REFERENCE_LOOSE, "requested": text}
    return None


# ── провайдер (Protocol) и единственная реализация — GitHub ──────────────────

class SourceProvider(Protocol):
    """Граница провайдера (контракт §2): только эти методы, все async."""

    name: str

    async def search_repos(self, query: str, *,
                           limit: int = 5) -> list[RepoInfo]: ...

    async def resolve_repo(self, owner: str, repo: str
                           ) -> RepoInfo | None: ...

    async def resolve_commit(self, repo: str, ref: str) -> str | None: ...

    async def list_tree(self, repo: str, commit: str) -> TreeListing | None: ...

    async def read_file(self, repo: str, commit: str, path: str,
                        *, blob_sha: str = "", line_start=None,
                        line_end=None, page_ok: bool = True
                        ) -> SourceFile | None: ...


def _classify_http_status(status: int, headers) -> str:
    """HTTP-статус → закрытый код отказа (§5). ``""`` — успех."""
    code = int(status or 0)
    if code in (404, 410):
        return ERR_SOURCE_MISSING
    if code in (401, 403, 429):
        remaining = ""
        retry_after = ""
        try:
            remaining = str(headers.get("x-ratelimit-remaining", "") or "")
            retry_after = str(headers.get("retry-after", "") or "")
        except Exception:      # pragma: no cover - защитная ветка
            remaining = retry_after = ""
        if code == 429 or remaining.strip() == "0" or retry_after.strip():
            return ERR_RATE_LIMIT
        return ERR_AUTH_FAILED
    if code >= 500:
        return ERR_PROVIDER_UNAVAILABLE
    if code >= 400:
        return ERR_PROVIDER_UNAVAILABLE
    return ""


class GitHubProvider:
    """GitHub через существующий ``SafeFetcher`` (второго транспорта нет).

    Эндпоинты: ``search.repositories`` / ``repos`` / ``commits`` / ``tree`` /
    ``contents`` / ``blobs`` / ``raw``. ``/search/code`` намеренно не
    используется (требует аутентификации и отдаёт только default-ветку)."""

    name = PROVIDER_GITHUB

    def __init__(self, fetcher=None, *, token: str = "",
                 max_bytes: int | None = None) -> None:
        self._fetcher = fetcher
        self._token = str(token or "").strip()
        self._max_bytes = int(max_bytes or max_file_bytes())
        #: сколько сетевых вызовов реально сделано (наблюдаемость/reuse=0)
        self.network_calls = 0
        #: последний использованный endpoint (id вызова, не URL)
        self.last_endpoint = ""

    @property
    def uses_auth(self) -> bool:
        """Авторизация использована (возможен приватный доступ → scope=chat)."""
        return bool(self._token)

    @property
    def fetcher(self):
        if self._fetcher is None:
            from services.safe_fetch import SafeFetcher
            self._fetcher = SafeFetcher()
        return self._fetcher

    def _headers(self) -> dict:
        headers = {"Accept": "application/vnd.github+json"}
        if self._token:
            # Значение токена не попадает ни в логи, ни в события, ни в payload.
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def _count(self, endpoint: str) -> None:
        self.network_calls += 1
        self.last_endpoint = endpoint

    async def _fetch(self, url: str, *, endpoint: str, want_bytes: bool = False):
        """Один вызов существующего SafeFetcher + классификация отказа."""
        self._count(endpoint)
        try:
            response = await self.fetcher.fetch(
                url, profile="html", headers=self._headers(), trusted=False,
                max_bytes=self._max_bytes,
                timeout=float(getattr(settings, "SAFE_FETCH_HTML_TIMEOUT_SECONDS",
                                      10.0) or 10.0))
        except SafeFetchError as exc:
            # SSRF/редирект/схема/размер/таймаут — код существующего контура.
            raise SourceFetchError(exc.code, STAGE_FETCH,
                                   retryable=bool(exc.retryable),
                                   detail=str(exc.stage or "")[:40]) from exc
        except Exception as exc:      # pragma: no cover - транспорт не бросает
            raise SourceFetchError(ERR_PROVIDER_UNAVAILABLE, STAGE_FETCH,
                                   retryable=True,
                                   detail=type(exc).__name__) from exc
        code = _classify_http_status(response.status_code, response.headers)
        if code:
            raise SourceFetchError(
                code, STAGE_FETCH, http=int(response.status_code),
                retryable=code in (ERR_RATE_LIMIT, ERR_PROVIDER_UNAVAILABLE))
        if want_bytes:
            return response.content
        return response

    async def _get_json(self, url: str, *, endpoint: str):
        response = await self._fetch(url, endpoint=endpoint)
        body = response.content or b""
        if not body.strip():
            raise SourceFetchError(ERR_PARSE, STAGE_FETCH,
                                   http=int(response.status_code),
                                   detail="empty_body")
        try:
            return json.loads(body.decode("utf-8", errors="strict"))
        except (UnicodeDecodeError, ValueError) as exc:
            # HTML вместо кода / битый JSON — честный parse_error, не «нет файла».
            raise SourceFetchError(ERR_PARSE, STAGE_FETCH,
                                   http=int(response.status_code),
                                   detail="invalid_json") from exc

    # -- SourceProvider -------------------------------------------------
    async def search_repos(self, query: str, *,
                           limit: int = 5) -> list[RepoInfo]:
        from urllib.parse import quote_plus
        text = str(query or "").strip()
        if not text:
            return []
        url = (f"{API_BASE}/search/repositories?q={quote_plus(text)}"
               f"&per_page={max(1, min(int(limit or 5), 10))}")
        payload = await self._get_json(url, endpoint=ENDPOINT_SEARCH)
        items = payload.get("items") if isinstance(payload, dict) else None
        out: list[RepoInfo] = []
        for item in items or []:
            info = _repo_from_api(item)
            if info is not None:
                out.append(info)
        return out

    async def resolve_repo(self, owner: str, repo: str) -> RepoInfo | None:
        if not owner or not repo:
            return None
        try:
            payload = await self._get_json(
                f"{API_BASE}/repos/{owner}/{repo}", endpoint=ENDPOINT_REPO)
        except SourceFetchError as exc:
            if exc.code == ERR_SOURCE_MISSING:
                return None
            raise
        return _repo_from_api(payload)

    async def resolve_commit(self, repo: str, ref: str) -> str | None:
        """ref → 40-hex commit. ``ref`` уходит в **query** (слэши безопасны)."""
        if not repo:
            return None
        from urllib.parse import quote
        suffix = f"?sha={quote(str(ref or ''), safe='')}&per_page=1"
        try:
            payload = await self._get_json(
                f"{API_BASE}/repos/{repo}/commits{suffix}",
                endpoint=ENDPOINT_COMMITS)
        except SourceFetchError as exc:
            if exc.code == ERR_SOURCE_MISSING:
                return None
            raise
        commit = ""
        if isinstance(payload, list) and payload:
            first = payload[0]
            if isinstance(first, dict):
                commit = str(first.get("sha") or "")
        elif isinstance(payload, dict):
            commit = str(payload.get("sha") or "")
        commit = commit.strip().lower()
        return commit if re.fullmatch(r"[0-9a-f]{40}", commit) else None

    async def list_tree(self, repo: str, commit: str) -> TreeListing | None:
        """Дерево по commit (path-параметр = 40-hex, слэшей нет)."""
        if not repo or not commit:
            return None
        payload = await self._get_json(
            f"{API_BASE}/repos/{repo}/git/trees/{commit}?recursive=1",
            endpoint=ENDPOINT_TREE)
        if not isinstance(payload, dict):
            return None
        entries: list[TreeEntry] = []
        for item in payload.get("tree") or []:
            if not isinstance(item, dict):
                continue
            path = str(item.get("path") or "")
            if not path:
                continue
            try:
                size = int(item.get("size") or 0)
            except (TypeError, ValueError):
                size = 0
            entries.append(TreeEntry(path=path,
                                     kind=str(item.get("type") or "blob"),
                                     sha=str(item.get("sha") or ""),
                                     size=size))
        return TreeListing(entries=entries,
                           truncated=bool(payload.get("truncated")))

    async def read_file(self, repo: str, commit: str, path: str,
                        *, blob_sha: str = "", line_start=None,
                        line_end=None, page_ok: bool = True
                        ) -> SourceFile | None:
        """Байты файла для точной идентичности ``(repo, commit, path)``.

        Порядок (контракт §8): ``blobs`` (если sha уже известен из дерева) →
        ``contents?ref=<commit>`` → ``raw``. Каждый шаг — свой
        ``provenance.endpoint``; 404 на шаге — переход к следующему."""
        if not repo or not commit or not path:
            return None
        from urllib.parse import quote
        encoded = quote(path, safe="/")
        last_error: SourceFetchError | None = None
        if blob_sha:
            file = await self._read_blob(repo, blob_sha, path)
            if file is not None:
                return file
        try:
            contents = await self._read_contents(repo, commit, encoded, path)
        except SourceFetchError as exc:
            if exc.code != ERR_SOURCE_MISSING:
                last_error = exc
            contents = None
        if contents is not None:
            if contents.data:
                return contents
            # содержимое не вложено (файл > 1 MB) — берём blobs по sha.
            if contents.size and contents.sha:
                file = await self._read_blob(repo, contents.sha, path)
                if file is not None:
                    return file
            # size == 0 и байтов нет: файл действительно пуст. Возвращаем его
            # как есть — вызывающий отдаст честный `unsupported/empty_content`,
            # а не «файла нет».
            return contents
        raw_file = None
        try:
            raw_file = await self._read_raw(repo, commit, encoded, path)
        except SourceFetchError as exc:
            if exc.code != ERR_SOURCE_MISSING:
                last_error = exc
        if raw_file is not None:
            return raw_file
        if last_error is not None:
            # Причина отказа содержимого не маскируется «файла нет»: сначала
            # была содержательная ошибка (например path_mismatch), и честно
            # возвращается именно она.
            raise last_error
        return None

    async def _read_blob(self, repo: str, sha: str,
                         path: str) -> SourceFile | None:
        try:
            payload = await self._get_json(
                f"{API_BASE}/repos/{repo}/git/blobs/{sha}",
                endpoint=ENDPOINT_BLOBS)
        except SourceFetchError as exc:
            if exc.code == ERR_SOURCE_MISSING:
                return None
            raise
        if not isinstance(payload, dict):
            raise SourceFetchError(ERR_PARSE, STAGE_FETCH, detail="blob_shape")
        data = _decode_base64(payload.get("content"))
        return SourceFile(path=path, data=data, sha=str(payload.get("sha") or sha),
                          size=int(payload.get("size") or len(data) or 0),
                          endpoint=ENDPOINT_BLOBS)

    async def _read_contents(self, repo: str, commit: str, encoded: str,
                             path: str) -> SourceFile | None:
        payload = await self._get_json(
            f"{API_BASE}/repos/{repo}/contents/{encoded}?ref={commit}",
            endpoint=ENDPOINT_CONTENTS)
        if isinstance(payload, list):
            raise SourceFetchError(ERR_UNSUPPORTED_KIND, STAGE_FETCH,
                                   detail="path_is_directory")
        if not isinstance(payload, dict):
            raise SourceFetchError(ERR_PARSE, STAGE_FETCH,
                                   detail="contents_shape")
        kind = str(payload.get("type") or "file")
        if kind in ("symlink", "submodule"):
            # Наружу не разворачиваем: symlink/submodule — честный unsupported.
            raise SourceFetchError(ERR_UNSUPPORTED_KIND, STAGE_FETCH,
                                   detail=kind)
        api_path = str(payload.get("path") or "").strip("/")
        if api_path and api_path != str(path or "").strip("/"):
            # Ответ описывает ДРУГОЙ путь: точная идентичность (repo, commit,
            # path) не подтверждена → это не наше чтение (V1.1), не verified.
            raise SourceFetchError(ERR_PARSE, STAGE_FETCH,
                                   detail="path_mismatch")
        data = _decode_base64(payload.get("content"))
        try:
            size = int(payload.get("size") or len(data) or 0)
        except (TypeError, ValueError):
            size = len(data)
        return SourceFile(path=path, data=data,
                          sha=str(payload.get("sha") or ""), size=size,
                          endpoint=ENDPOINT_CONTENTS)

    async def _read_raw(self, repo: str, commit: str, encoded: str,
                        path: str) -> SourceFile | None:
        try:
            body = await self._fetch(
                f"{RAW_BASE}/{repo}/{commit}/{encoded}",
                endpoint=ENDPOINT_RAW, want_bytes=True)
        except SourceFetchError as exc:
            if exc.code == ERR_SOURCE_MISSING:
                return None
            raise
        return SourceFile(path=path, data=bytes(body or b""),
                          sha="", size=len(body or b""),
                          endpoint=ENDPOINT_RAW)


class LocalSnapshotProvider:
    """Read-only локальный checkout (SELF-DIAG-01 / D4-B + SXR-E).

    Реализует существующий ``Protocol SourceProvider``. Ограничения:

    * читаются только байты внутри ``repo_root`` после ``realpath``;
      ``..``/абсолютные пути/симлинки наружу → ``path_denied``;
    * единый denylist ``deploy_identity.path_is_denied`` применяется к
      каждому чтению/листингу (секреты, бэкапы, ``.git``, ``deploy_*.py``);
    * чтение pin-ится к revision-токену локального дерева: checkout SHA, либо
      выложенные файлы деплоя/процесса (не-commit токен не маскируется под
      SHA); другой commit/ref → честный отказ, без угадывания;
    * никакой сети/shell/``import``/``exec`` файлов репозитория; байты
      уходят в существующий конвейер ``decode_source_bytes``/``build_snippet``;
    * наружу не попадают абсолютные пути хоста: только repo-relative пути.
    """

    name = PROVIDER_LOCAL
    #: Умеет читать диапазон строк без загрузки файла целиком (C1 §440).
    supports_ranges = True

    def __init__(self, repo_root, *, repo_origin=None, identity_reader=None,
                 max_bytes: int | None = None,
                 source: dict | None = None) -> None:
        raw_root = str(repo_root or "").strip()
        self._root = Path(raw_root) if raw_root else None
        self._explicit_origin = (normalize_repo_origin(repo_origin)
                                 if repo_origin else "")
        self._identity_reader = identity_reader
        self._max_bytes = int(max_bytes or max_file_bytes())
        #: Запись выбора источника (SXR-E2): чем подтверждён корень.
        self._source = dict(source) if isinstance(source, dict) else {}
        #: Локальный провайдер не делает сетевых вызовов (наблюдаемость).
        self.network_calls = 0
        self.last_endpoint = ENDPOINT_LOCAL
        self.uses_auth = False

    # -- конфигурация/идентичность --------------------------------------
    def expected_origin(self) -> str:
        return (self._explicit_origin
                or str(self._source.get("expected_origin") or "")
                or configured_repo_origin())

    def source_record(self) -> dict:
        """Наружная запись выбора источника (без пути хоста)."""
        return _local_source_public(self._source) if self._source else {}

    def _matches(self, owner: str, repo: str) -> bool:
        origin = self.expected_origin()
        if not origin or not owner or not repo:
            return False
        return f"{owner}/{repo}".casefold() == origin.casefold()

    def _matches_full(self, repo: str) -> bool:
        origin = self.expected_origin()
        if not origin or not str(repo or "").strip():
            return False
        return str(repo).strip().casefold() == origin.casefold()

    def _root_dir(self) -> Path | None:
        if self._root is None:
            return None
        try:
            resolved = self._root.resolve(strict=True)
        except (OSError, RuntimeError):
            return None
        return resolved if resolved.is_dir() else None

    def _empty_verification(self, code: str, reason: str) -> dict:
        return {"code": code, "reason": reason,
                "checkout_sha": None, "dirty": None, "branch": None,
                "local_source_verification": "unknown",
                "deployed_sha": None, "runtime_version": None,
                "manifest_version": None, "version_consistent": None,
                # N7: при недоступном корне состояние манифеста неизвестно,
                # а не «не устарел» (false).
                "manifest_stale": None,
                "manifest_stale_reason": "root_unavailable",
                "revision": "", "revision_kind": LOCAL_REVISION_NONE,
                "verification": LOCAL_VERIFICATION_UNAVAILABLE,
                "version_verified": False, "commit_bound": False,
                "root_source": str(self._source.get("root_source") or
                                   LOCAL_ROOT_NONE),
                "note": "", "repo_origin_match": None}

    def verification(self) -> dict:
        """Сжатый срез identity (§2.2) — только несекретные поля.

        Никогда не бросает: ``unknown``/``unavailable`` вместо исключения.
        Добавляет SXR-E поля (revision/kind/verification), не меняя прежние.
        """
        root = self._root_dir()
        if root is None:
            return self._empty_verification("unavailable", "root_missing")
        reader = self._identity_reader or _default_identity_reader
        try:
            record = reader(root)
        except Exception:
            record = None
        if not isinstance(record, dict):
            return self._empty_verification("unavailable", "internal_error")
        state = _local_source_state(
            identity=record,
            root_source=str(self._source.get("root_source")
                            or LOCAL_ROOT_NONE),
            expected_origin=self.expected_origin(),
            readable=bool(self._source.get("readable", True)),
            markers_present=bool(self._source.get("files_present", True)),
            probe_reason=str(self._source.get("reason") or ""))
        local_identity = record.get("local_identity")
        if not isinstance(local_identity, dict):
            local_identity = {}
        dirty = record.get("dirty")
        return {
            "code": str(record.get("code") or "unknown"),
            "reason": str(record.get("reason") or ""),
            "checkout_sha": record.get("checkout_sha"),
            "dirty": dirty if isinstance(dirty, bool) else None,
            "branch": str(local_identity.get("branch") or "") or None,
            "local_source_verification": str(
                state.get("local_source_verification") or "unknown"),
            "deployed_sha": state.get("deployed_sha"),
            "runtime_version": state.get("runtime_version"),
            "manifest_version": state.get("manifest_version"),
            "manifest_stale": bool(state.get("manifest_stale")),
            "manifest_stale_reason": str(
                state.get("manifest_stale_reason") or ""),
            "version_consistent": state.get("version_consistent"),
            "revision": state.get("revision"),
            "revision_kind": state.get("revision_kind"),
            "verification": state.get("verification"),
            "version_verified": bool(state.get("version_verified")),
            "commit_bound": bool(state.get("commit_bound")),
            "root_source": state.get("root_source"),
            "repo_origin_match": state.get("repo_origin_match"),
            "note": state.get("note") or "",
        }

    def _revision(self) -> tuple[str, dict]:
        """Revision-токен текущего локального дерева (не выдуманный SHA)."""
        record = self.verification()
        revision = str(record.get("revision") or "").strip()
        if not revision:
            return "", record
        return revision, record


    # -- SourceProvider -------------------------------------------------
    async def search_repos(self, query: str, *,
                           limit: int = 5) -> list[RepoInfo]:
        """Локальный поиск ограничен одним репозиторием (без сети)."""
        text = str(query or "").strip()
        origin = self.expected_origin()
        if not text or not origin or self._root_dir() is None:
            return []
        haystack = origin.casefold()
        tokens = [token for token in
                  re.split(r"[^A-Za-z0-9_.-]+", text.casefold())
                  if len(token) >= 3]
        if text.casefold() not in haystack and not any(
                token in haystack for token in tokens):
            return []
        owner, _, name = origin.partition("/")
        cap = max(1, min(int(limit or 5), 3))
        return [RepoInfo(owner=owner, name=name,
                         default_branch="HEAD")][:cap]

    async def resolve_repo(self, owner: str, repo: str) -> RepoInfo | None:
        if not self._matches(owner, repo):
            return None
        if self._root_dir() is None:
            return None
        record = self.verification()
        branch = str(record.get("branch") or "") or "HEAD"
        return RepoInfo(owner=owner, name=repo, default_branch=branch)

    async def resolve_commit(self, repo: str, ref: str) -> str | None:
        if not self._matches_full(repo):
            return None
        revision, record = self._revision()
        if not revision:
            return None
        text = str(ref or "").strip()
        if not text:
            return revision
        lowered = text.lower()
        if re.fullmatch(r"[0-9a-f]{40}", lowered):
            return lowered if lowered == revision else None
        branch = str(record.get("branch") or "")
        accepted = {"HEAD", "head"}
        if branch:
            accepted |= {branch, f"refs/heads/{branch}", f"origin/{branch}",
                         f"refs/remotes/origin/{branch}"}
        if text not in accepted:
            return None
        # Выложенные файлы без Git-истории: имя ветки не является их pin-ом,
        # но явный HEAD/ветка означают «текущий revision этого дерева».
        return revision

    async def list_tree(self, repo: str, commit: str) -> TreeListing | None:
        if not self._matches_full(repo):
            return None
        revision, _record = self._revision()
        if not revision or str(commit or "").strip().lower() != revision:
            return None
        root = self._root_dir()
        if root is None:
            return None
        entries: list[TreeEntry] = []
        truncated = False
        for current, dirnames, filenames in os.walk(root, followlinks=False):
            current_path = Path(current)
            try:
                rel_dir = current_path.relative_to(root).as_posix()
            except ValueError:      # pragma: no cover - защитная ветка
                continue
            if rel_dir == ".":
                rel_dir = ""
            keep: list[str] = []
            for name in sorted(dirnames):
                rel = f"{rel_dir}/{name}" if rel_dir else name
                if name in _LOCAL_TREE_SKIP_DIRS or path_is_denied(rel):
                    continue
                if (current_path / name).is_symlink():
                    continue
                keep.append(name)
            dirnames[:] = keep
            for name in sorted(filenames):
                rel = f"{rel_dir}/{name}" if rel_dir else name
                if path_is_denied(rel):
                    continue
                item = current_path / name
                if item.is_symlink():
                    continue
                try:
                    if not item.is_file():
                        continue
                    size = int(item.stat().st_size)
                except OSError:      # pragma: no cover - гонка/права
                    continue
                entries.append(TreeEntry(path=rel, kind="blob", sha="",
                                         size=size))
                if len(entries) >= _LOCAL_TREE_MAX_ENTRIES:
                    truncated = True
                    break
            if truncated:
                break
        entries.sort(key=lambda entry: entry.path)
        return TreeListing(entries=entries, truncated=truncated)

    async def read_file(self, repo: str, commit: str, path: str,
                        *, blob_sha: str = "", line_start=None,
                        line_end=None, page_ok: bool = True) -> SourceFile | None:
        """Байты файла; для oversized-текста — запрошенная ПОРЦИЯ строк.

        SXR-C1-02 (§C1 440): файл больше `max_file_bytes` не становится
        недоступным целиком — при заданном диапазоне отдаётся именно он, без
        заданного — первая порция с `page.next_line_start`. Физический предел
        одной порции сохраняется; `file_too_large` — только если сама
        запрошенная порция (первая строка диапазона) его превышает.

        ``page_ok=False`` — служебные чтения цепочки (follow-up/локатор):
        они не запрашивают диапазон у модели и не должны тянуть мегабайтную
        порцию в один ответ, поэтому oversized-файл для них — `file_too_large`.
        """
        if not repo or not commit or not path:
            return None
        if not self._matches_full(repo):
            return None
        raw_rel = str(path).replace("\\", "/").strip()
        if not raw_rel or path_is_denied(raw_rel):
            # Отказ не подтверждает существование файла (§3.3).
            raise SourceFetchError(ERR_PATH_DENIED, STAGE_FETCH,
                                   detail="path_denied")
        if any(":" in part for part in raw_rel.split("/")):
            # Windows alternate data stream / drive-relative форма: это не
            # repo-relative путь, наружу не разворачивается.
            raise SourceFetchError(ERR_PATH_DENIED, STAGE_FETCH,
                                   detail="path_denied")
        root = self._root_dir()
        if root is None:
            raise SourceFetchError(ERR_PROVIDER_UNAVAILABLE, STAGE_FETCH,
                                   retryable=False, detail="root_missing")
        head, _record = self._revision()
        if not head:
            raise SourceFetchError(ERR_PROVIDER_UNAVAILABLE, STAGE_FETCH,
                                   retryable=False, detail="no_revision")
        wanted = str(commit or "").strip().lower()
        if wanted != head:
            # Локальное дерево отдаёт только собственный revision-токен:
            # другой commit локально не является commit-pinned чтением.
            raise SourceFetchError(ERR_PROVIDER_UNAVAILABLE, STAGE_FETCH,
                                   retryable=False,
                                   detail="commit_not_available")
        rel = "/".join(part for part in raw_rel.split("/")
                       if part not in ("", "."))
        if not rel or path_is_denied(rel):
            raise SourceFetchError(ERR_PATH_DENIED, STAGE_FETCH,
                                   detail="path_denied")
        target = _local_target(root, rel)
        if target is None:
            raise SourceFetchError(ERR_PATH_DENIED, STAGE_FETCH,
                                   detail="path_denied")
        try:
            if not target.exists():
                return None
            if not target.is_file():
                raise SourceFetchError(ERR_UNSUPPORTED_KIND, STAGE_FETCH,
                                       detail="path_is_directory")
            size = int(target.stat().st_size)
            if size > self._max_bytes:
                if not page_ok:
                    raise SourceFetchError(ERR_UNSUPPORTED_KIND, STAGE_FETCH,
                                           detail="file_too_large")
                return self._read_page(target, rel=rel, size=size,
                                        line_start=line_start,
                                        line_end=line_end)
            with target.open("rb") as handle:
                data = handle.read(self._max_bytes + 1)
        except SourceFetchError:
            raise
        except OSError as exc:
            raise SourceFetchError(ERR_PROVIDER_UNAVAILABLE, STAGE_FETCH,
                                   retryable=False,
                                   detail="read_error") from exc
        if len(data) > self._max_bytes:
            raise SourceFetchError(ERR_UNSUPPORTED_KIND, STAGE_FETCH,
                                   detail="file_too_large")
        return SourceFile(path=rel, data=data, sha="", size=len(data),
                          endpoint=ENDPOINT_LOCAL)

    def _read_page(self, target: Path, *, rel: str, size: int,
                   line_start=None, line_end=None) -> SourceFile:
        """Порция строк oversized-файла: потоковое чтение, память ≤ порции.

        Строки нумеруются по реальному файлу (CRLF сохраняется: разделитель —
        только ``\\n``). Порция — непрерывный диапазон строк, укладывающийся в
        `max_bytes`; остаток отдаётся `page.next_line_start`. Признак бинаря
        считается по ВСЕМУ файлу (тот же порог, что у `decode_source_bytes`),
        чтобы большой бинарь не «подтверждался» чистым началом.
        """
        budget = int(self._max_bytes)
        wanted_start = max(1, int(line_start)) if line_start else 1
        wanted_end = int(line_end) if line_end else 0
        parts: list[bytes] = []
        used = 0
        first = 0
        last = 0
        total = 0
        controls = 0
        page_closed = False
        first_line_too_large = False
        with target.open("rb") as handle:
            for raw in handle:
                total += 1
                controls += _control_bytes(raw)
                if page_closed:
                    continue
                if total < wanted_start:
                    continue
                if wanted_end and total > wanted_end:
                    page_closed = True
                    continue
                body = raw[:-1] if raw.endswith(b"\n") else raw
                addition = len(body) + (1 if parts else 0)
                if used + addition > budget:
                    if not parts:
                        first_line_too_large = True
                    page_closed = True
                    first = first or total
                    continue
                if not parts:
                    first = total
                parts.append(body)
                used += addition
                last = total
        if size and (controls / float(size)) > _MAX_CONTROL_RATIO:
            # Бинарь определяется по ВСЕМУ файлу: чистый текстовый «хвост» или
            # начало не должны выдавать бинарь за проверенный исходник.
            raise SourceFetchError(ERR_UNSUPPORTED_KIND, STAGE_FETCH,
                                   detail="binary_content")
        if first_line_too_large:
            # Запрошенная порция физически не влезает (например одна строка
            # > 2 МБ) — честный отказ, а не «файла нет».
            raise SourceFetchError(ERR_UNSUPPORTED_KIND, STAGE_FETCH,
                                   detail="file_too_large")
        page = b"\n".join(parts)
        if not page:
            # Диапазон начинается за концом файла: порций нет.
            return SourceFile(path=rel, data=b"", sha="", size=size,
                              endpoint=ENDPOINT_LOCAL,
                              page={"line_start": 0, "line_end": 0,
                                    "total_lines": total,
                                    "portion_bytes": 0,
                                    "budget_bytes": budget,
                                    "truncated": False,
                                    "next_line_start": None,
                                    "range_empty": True})
        truncated = last < total
        return SourceFile(path=rel, data=page, sha="", size=size,
                          endpoint=ENDPOINT_LOCAL,
                          page={"line_start": int(first),
                                "line_end": int(last),
                                "total_lines": int(total),
                                "portion_bytes": len(page),
                                "budget_bytes": budget,
                                "truncated": bool(truncated),
                                "next_line_start":
                                    int(last) + 1 if truncated else None})


def _default_identity_reader(repo_root):
    """Единственный парсер identity (D4-A), без второго чтения ``.git``."""
    from services import deploy_identity
    return deploy_identity.collect_identity(repo_root)


def _has_symlink_component(root: Path, parts: list[str]) -> bool:
    """True when any path component (including parents) is a symlink."""
    current = root
    for part in parts:
        current = current / part
        try:
            if current.is_symlink():
                return True
        except OSError:
            return True
    return False


def _local_target(root: Path, rel: str) -> Path | None:
    """Repo-relative путь → путь внутри ``root`` (или None = path_denied).

    The lexical relative path is checked again, every component must be a real
    (non-symlink) entry inside the snapshot root, and the resolved real path
    must stay inside the root and pass the same path denylist.  This closes
    inside-root symlink directories that point to backups/.git/private data.
    """
    raw = str(rel or "").replace("\\", "/")
    parts = [part for part in raw.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        return None
    normalized = "/".join(parts)
    if path_is_denied(normalized):
        return None
    try:
        base = root.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if _has_symlink_component(base, parts):
        return None
    candidate = base.joinpath(*parts)
    try:
        resolved = candidate.resolve(strict=False)
    except (OSError, RuntimeError):
        return None
    try:
        relative = resolved.relative_to(base)
    except ValueError:
        return None
    if not relative.parts:
        return None
    if path_is_denied(relative.as_posix()):
        return None
    return resolved


def build_local_provider(*, repo_origin=None, source=None,
                         identity_reader=None,
                         process_started_at=None) -> LocalSnapshotProvider | None:
    """Локальный провайдер из автоматически определённого источника.

    Пусто = читаемого кода приложения нет (тогда честно работает удалённый
    маршрут). Явная настройка ``SELF_DIAG_LOCAL_REPO_ROOT`` больше не
    обязательна: корень определяется из runtime/deploy identity (SXR-E2).
    Новый репозиторий/клон/индекс не создаётся — читаются существующие файлы.
    """
    record = (source if isinstance(source, dict) and source else
              resolve_local_source(repo_origin=repo_origin,
                                   identity_reader=identity_reader,
                                   process_started_at=process_started_at))
    if not record.get("usable") or not record.get("root"):
        return None
    return LocalSnapshotProvider(
        record.get("root"),
        repo_origin=(repo_origin or record.get("expected_origin")),
        identity_reader=identity_reader, source=record)


def _repo_from_api(payload) -> RepoInfo | None:
    """Ответ API → RepoInfo (только реальные поля ответа)."""
    if not isinstance(payload, dict):
        return None
    full = str(payload.get("full_name") or "").strip()
    owner = str(payload.get("owner", {}).get("login")
                if isinstance(payload.get("owner"), dict) else "") or ""
    name = str(payload.get("name") or "")
    if not full and owner and name:
        full = f"{owner}/{name}"
    if "/" not in full:
        return None
    owner, _, name = full.partition("/")
    if not owner or not name:
        return None
    try:
        stars = int(payload.get("stargazers_count") or 0)
    except (TypeError, ValueError):
        stars = 0
    return RepoInfo(owner=owner, name=name,
                    default_branch=str(payload.get("default_branch") or ""),
                    language=str(payload.get("language") or ""),
                    stars=stars,
                    description=str(payload.get("description") or "")[:200],
                    pushed_at=str(payload.get("pushed_at") or ""))


def _decode_base64(raw) -> bytes:
    """GitHub contents/blobs: base64 с переносами строк."""
    text = str(raw or "")
    if not text:
        return b""
    compact = "".join(text.split())
    try:
        return base64.b64decode(compact, validate=False)
    except (ValueError, TypeError) as exc:      # pragma: no cover - защита
        raise SourceFetchError(ERR_PARSE, STAGE_FETCH,
                               detail="invalid_base64") from exc


# ── текстовые помощники: строки, окно, проверки (без исполнения кода) ────────

_LANGUAGE_BY_EXT = {
    ".java": "java", ".kt": "kotlin", ".py": "python", ".js": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".jsx": "javascript",
    ".go": "go", ".rs": "rust", ".rb": "ruby", ".php": "php", ".cs": "csharp",
    ".c": "c", ".h": "c", ".hpp": "cpp", ".cc": "cpp", ".cpp": "cpp",
    ".scala": "scala", ".swift": "swift", ".m": "objective-c", ".lua": "lua",
}

#: Расширения, которые считаются исходниками (по форме расширения, не по
#: именам проектов/файлов примера).
_SOURCE_EXTS = frozenset(_LANGUAGE_BY_EXT)


def language_for_path(path: str) -> str:
    name = str(path or "").rsplit("/", 1)[-1]
    dot = name.rfind(".")
    return _LANGUAGE_BY_EXT.get(name[dot:].lower(), "") if dot >= 0 else ""


@dataclass(frozen=True)
class DecodedSource:
    """Результат строгого декодирования байт источника.

    ``ok=False`` — это НЕ «файла нет»: байты получены, но это не текст
    исходника (не-UTF-8 или служебные/бинарные байты). Причина — закрытый
    машинный тег, наружу отдаётся как ``reason``/``detail``."""

    text: str = ""
    ok: bool = False
    reason: str = ""


#: Доля служебных символов, выше которой содержимое считается бинарным.
#: Считаются только управляющие символы, НЕ являющиеся текстовыми
#: (`\t`, `\n`, `\r` — легальные байты исходника, включая CRLF).
_MAX_CONTROL_RATIO = 0.02
_TEXT_CONTROLS = frozenset({"\t", "\n", "\r", "\f", "\v"})


def decode_source_bytes(data: bytes) -> DecodedSource:
    """Строгое декодирование источника: UTF-8 без откатов и без «бинарного ok».

    Правило (V1.2): ``verified`` возможен только для текста, декодированного
    строго как UTF-8 и не состоящего из служебных/бинарных байтов. Latin-1 и
    прочие «всеядные» декодеры не используются: они превращают PNG/архив в
    «код» с NUL-ами. Не-UTF-8 и бинарь → честный ``ok=False`` с причиной."""
    if not data:
        return DecodedSource(reason="empty_content")
    # NUL в сырых байтах — однозначный бинарь: отдельная причина честнее
    # «invalid_encoding» (PNG/архив/исполняемый файл).
    if b"\x00" in data:
        return DecodedSource(reason="binary_content")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return DecodedSource(reason="invalid_encoding")
    controls = 0
    for char in text:
        if char in _TEXT_CONTROLS:
            continue
        code = ord(char)
        if code < 0x20 or code == 0x7F:
            controls += 1
    if controls and controls / max(1, len(text)) > _MAX_CONTROL_RATIO:
        return DecodedSource(reason="binary_content")
    return DecodedSource(text=text, ok=True)


def decode_file_text(data: bytes) -> str:
    """Текст источника или ``""`` (тонкая обёртка над строгим правилом)."""
    return decode_source_bytes(data).text


def split_lines(text: str) -> list[str]:
    """Строки файла: разделитель — только ``\\n``, ``\\r`` сохраняется.

    ``str.splitlines()`` здесь непригоден: он съедает ``\\r``, и любой
    CRLF-исходник переставал быть «точным фрагментом» реальных байт (ложный
    ``verified=false``). Завершающий перевод строки не создаёт лишнюю строку."""
    if not text:
        return []
    parts = text.split("\n")
    if len(parts) > 1 and parts[-1] == "":
        parts.pop()
    return parts


def line_spans(text: str) -> list[tuple[int, int]]:
    """Смещения (start, end) каждой строки в исходном тексте (без ``\\n``).

    ``end`` включает ``\\r`` для CRLF-файла: срез по смещениям даёт ровно те
    байты, что были в файле."""
    spans: list[tuple[int, int]] = []
    offset = 0
    for line in split_lines(text):
        spans.append((offset, offset + len(line)))
        offset += len(line) + 1
    return spans


def strip_line_ending(line: str) -> str:
    """Строка без хвостового ``\\r`` — только для синтаксического разбора."""
    return line[:-1] if line.endswith("\r") else line



def locate_symbol_line(lines: list[str], symbol: str) -> int:
    """1-based номер первой строки, где символ встречается целым словом."""
    token = str(symbol or "").strip()
    if not token:
        return 0
    pattern = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(token)
                         + r"(?![A-Za-z0-9_])")
    for index, line in enumerate(lines, start=1):
        if pattern.search(strip_line_ending(line)):
            return index
    return 0


def symbol_occurrences(lines: list[str], symbol: str) -> list[int]:
    token = str(symbol or "").strip()
    if not token:
        return []
    pattern = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(token)
                         + r"(?![A-Za-z0-9_])")
    return [index for index, line in enumerate(lines, start=1)
            if pattern.search(strip_line_ending(line))]


#: Формы строки, при которых символ «только выставляет параметр» (§4, §1.2.4):
#: объявление поля, присваивание, параметр конструктора/метода. Проверка —
#: по СИНТАКСИЧЕСКОЙ форме строки, без словаря имён.
_PARAMETER_ONLY_RES = (
    re.compile(r"^\s*(?:(?:public|private|protected|static|final|readonly|"
               r"volatile|transient|internal|const|lateinit|override)\s+)*"
               r"[A-Za-z_][\w<>\[\],. ?]*\s+{sym}\s*(?:=|;|,|\))"),
    re.compile(r"^\s*{sym}\s*(?:=|:=|\+=|-=|\*=|/=)\s*"),
    re.compile(r"^\s*(?:this\.)?{sym}\s*;\s*$"),
    re.compile(r"[\w>\]]\s+{sym}\s*[,)]\s*$"),
    re.compile(r"^\s*@?\w+\s*\(\s*[^)]*{sym}[^)]*\)\s*;?\s*$"),
)


def is_parameter_only(lines: list[str], symbol: str) -> bool:
    """Все вхождения — объявление/присваивание/параметр (детерминированно)."""
    hits = symbol_occurrences(lines, symbol)
    if not hits:
        return False
    token = re.escape(str(symbol).strip())
    patterns = [re.compile(p.pattern.format(sym=token)) for p in _PARAMETER_ONLY_RES]
    for index in hits:
        line = strip_line_ending(lines[index - 1])
        if not any(pattern.search(line) for pattern in patterns):
            return False
    return True


_CALL_RE = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]{2,})\s*\(")
_TYPE_RE = re.compile(r"(?<![A-Za-z0-9_])([A-Z][A-Za-z0-9_]{2,})(?![A-Za-z0-9_])")


def sibling_identifiers(snippet: str, exclude: str = "") -> list[str]:
    """Идентификаторы, реально использованные в теле (вызовы/типы).

    Это разбор ФОРМЫ строки (call/type), а не словарь имён: результат — лишь
    кандидаты для ограниченного follow-up, не утверждения о поведении."""
    found: dict[str, int] = {}
    for match in _CALL_RE.finditer(str(snippet or "")):
        name = match.group(1)
        found[name] = found.get(name, 0) + 1
    for match in _TYPE_RE.finditer(str(snippet or "")):
        name = match.group(1)
        found[name] = found.get(name, 0) + 1
    skip = str(exclude or "").strip()
    # Синтаксические ключевые слова языков — не идентификаторы-цели.
    keywords = frozenset({
        "if", "for", "while", "switch", "catch", "return", "function",
        "class", "new", "else", "try", "throw", "super", "this", "case",
        "synchronized", "assert", "print", "String", "Integer", "Boolean",
        "Double", "Float", "Long", "Object", "Math", "List", "Map", "Set",
        "Optional", "System", "Exception", "RuntimeException", "Override",
    })
    return [name for name, _count in sorted(found.items(),
                                            key=lambda item: (-item[1], item[0]))
            if name not in keywords and name != skip]


def line_window(total_lines: int, *, symbol_line: int = 0,
                line_start: int | None = None,
                line_end: int | None = None) -> tuple[int, int]:
    """Границы окна чтения (1-based, включительно) ДО лимита символов.

    Единственный содержательный ограничитель размера — динамическое окно
    evidence (символы): собственного потолка строк здесь нет, иначе нужная
    часть файла после лимита была бы недостижима. Явный `line_start/line_end`
    и найденный символ задают НАЧАЛО окна, конец — конец файла (дальше режет
    бюджет символов)."""
    if total_lines <= 0:
        return (0, 0)
    if line_start and line_end:
        start = max(1, min(int(line_start), total_lines))
        end = max(start, min(int(line_end), total_lines))
        return (start, end)
    if line_start:
        return (max(1, min(int(line_start), total_lines)), total_lines)
    if symbol_line:
        return (max(1, int(symbol_line) - 25), total_lines)
    return (1, total_lines)


@dataclass
class SnippetWindow:
    """Доставленный фрагмент + наблюдаемая обрезка (§1.1/§4)."""

    text: str = ""
    line_range: tuple[int, int] = (0, 0)
    truncated: bool = False
    why: str = ""
    used_chars: int = 0
    retrievable_remainder_lines: int = 0
    total_lines: int = 0


def build_snippet(text: str, *, budget_chars: int,
                  symbol_line: int = 0, line_start: int | None = None,
                  line_end: int | None = None) -> SnippetWindow:
    """Собрать фрагмент как ТОЧНЫЙ срез исходного текста (V1.3).

    ``text`` — декодированный текст файла целиком; фрагмент вырезается по
    смещениям строк, поэтому переводы строк (в том числе ``\\r\\n``) остаются
    теми же, что в файле. Номера строк передаются отдельно (`line_range`),
    единственная копия кода в payload остаётся дословной."""
    lines = split_lines(text)
    total = len(lines)
    if total <= 0:
        return SnippetWindow(total_lines=0)
    spans = line_spans(text)
    start, end = line_window(total, symbol_line=symbol_line,
                             line_start=line_start, line_end=line_end)
    if start <= 0 or end < start:
        return SnippetWindow(total_lines=total)
    limit = int(budget_chars or 0)
    chosen_end = start - 1
    for index in range(start, end + 1):
        # Длина среза от начала первой строки до конца текущей — с реальным
        # разделителем; бюджет считается по тем же байтам, что доставляются.
        candidate = spans[index - 1][1] - spans[start - 1][0]
        if limit > 0 and candidate > limit and chosen_end >= start:
            break
        chosen_end = index
    if chosen_end < start:
        chosen_end = start
    fragment = text[spans[start - 1][0]:spans[chosen_end - 1][1]]
    remainder = total - chosen_end if chosen_end < total else 0
    truncated = chosen_end < total
    return SnippetWindow(text=fragment, line_range=(start, chosen_end),
                         truncated=truncated,
                         why="over_window" if truncated else "",
                         used_chars=len(fragment),
                         retrievable_remainder_lines=remainder,
                         total_lines=total)


# ── телеметрия (существующий стадийный эмиттер, 0 новых кодов) ──────────────

def _emit_stage(stage: str, outcome: str, *, reason_code: str = "",
                duration_ms: int = 0, extra: dict | None = None,
                level: str | None = None) -> None:
    """Событие стадии `mca07_source_<stage>`; R17-safe (числа/коды, без URL)."""
    try:
        from services.mca_retrieval_context import emit_stage_event
        fields: dict = {}
        if reason_code:
            fields["reason_code"] = _sanitize_diagnostic_text(reason_code)
        if duration_ms:
            fields["duration_ms"] = int(duration_ms)
        if extra:
            fields["error_json"] = {
                key: (_sanitize_diagnostic_text(value)
                      if isinstance(value, str) else value)
                for key, value in extra.items()
                if isinstance(value, (str, int, float, bool))}
        emit_stage_event("source_" + str(stage), outcome, level=level, **fields)
    except Exception:      # pragma: no cover - наблюдаемость не рвёт поток
        pass


def _sanitize_diagnostic_text(value) -> str:
    """Один существующий sanitizer проекта на границе диагностики.

    Переиспользуется публичная форма ``services.evidence_bundle.sanitize_text``
    (тонкая обёртка над ``services.log_ring.sanitize``), а не заводится вторая
    копия правил маскировки. Ничего не бросает: при недоступности sanitizer'а
    значение закрывается, а не отдаётся как есть.
    """
    text = str(value or "")
    if not text:
        return ""
    try:
        from services.evidence_bundle import sanitize_text
        return str(sanitize_text(text))
    except Exception:      # pragma: no cover - защитная ветка
        return "[redacted]"


#: Листья payload'а, которые являются ДАННЫМИ прочитанного исходника, а не
#: диагностикой: их нельзя маскировать, иначе чтение кода перестаёт быть
#: точным. Запрет конфиденциальных файлов обеспечивает `path_is_denied` ДО
#: чтения, а не постобработка содержимого.
_SOURCE_CONTENT_KEYS = frozenset({"snippet", "line_text"})


def _sanitize_diagnostic_value(value, *, content: bool = False):
    """Рекурсивно маскировать строковые листья, не трогая данные исходника."""
    if isinstance(value, str):
        return value if content else _sanitize_diagnostic_text(value)
    if isinstance(value, dict):
        return {key: _sanitize_diagnostic_value(
                    item, content=content or key in _SOURCE_CONTENT_KEYS)
                for key, item in value.items()}
    if isinstance(value, tuple):
        return tuple(_sanitize_diagnostic_value(item, content=content)
                     for item in value)
    if isinstance(value, list):
        return [_sanitize_diagnostic_value(item, content=content)
                for item in value]
    return value


def _drop_redacted_reference(entry: dict) -> None:
    """Снять подтверждение с записи, чей путь пришлось замаскировать.

    Ссылка с маскированным значением внутри не является проверяемой ссылкой
    на исходник: ``verified``/``verified_url``/``source_id`` закрываются,
    сама запись остаётся (счётчики и порядок не расходятся с фактом поиска).
    """
    if "verified" in entry:
        entry["verified"] = False
    if "verified_url" in entry:
        entry["verified_url"] = ""
    if "source_id" in entry:
        entry["source_id"] = ""


def _sanitize_diagnostic_egress(payload: dict) -> dict:
    """Санитизировать исходящий диагностический payload (SD1-D2-29).

    Секретные значения не должны попадать в аргументы инструмента, retries,
    structured exception messages, source references и трассы. Маскируются
    ВСЕ строковые листья метаданных (включая вложенные ``source_selection``,
    ``provenance``, ``continuation.next_arguments``, ``matches``/``files``);
    дословными остаются только данные исходника (``snippet``/``line_text``).
    Если маскировка затронула путь, подтверждение этой записи снимается.
    """
    if not isinstance(payload, dict):
        return payload
    raw_path = str(payload.get("path") or "")
    raw_matches = [str(item.get("path") or "")
                   for item in (payload.get("matches") or [])
                   if isinstance(item, dict)]
    raw_files = [str(item.get("path") or "")
                 for item in (payload.get("files") or [])
                 if isinstance(item, dict)]
    clean = _sanitize_diagnostic_value(payload)
    if raw_path and clean.get("path") != raw_path:
        _drop_redacted_reference(clean)
    for raw, item in zip(raw_matches, clean.get("matches") or []):
        if raw and isinstance(item, dict) and item.get("path") != raw:
            _drop_redacted_reference(item)
    for raw, item in zip(raw_files, clean.get("files") or []):
        if raw and isinstance(item, dict) and item.get("path") != raw:
            _drop_redacted_reference(item)
    return clean


# ── оркестратор: discover → locate → fetch → follow-up ──────────────────────

class SourceReader:
    """Оркестратор чтения исходников. Никогда не бросает наружу.

    ``fetcher`` — опциональный ``SafeFetcher`` (тесты передают клиент с
    ``MockTransport``); без него создаётся штатный. ``search`` — существующий
    поисковый каскад (``ToolDeps.search``) для discovery по описанию; None →
    discovery идёт только через API репозиториев.

    SXR-E (local-first): собственный код читается из проверенного локального
    источника, который определяется автоматически (``resolve_local_source``:
    ``SELF_DIAG_LOCAL_REPO_ROOT`` либо runtime/deploy identity). GitHub остаётся
    резервным маршрутом для внешних репозиториев и для точного deployed commit,
    если локальный источник недоступен.
    """

    def __init__(self, *, fetcher=None, provider=None, search=None,
                 local_provider=None, repo_origin=None,
                 local_source=None) -> None:
        self._fetcher = fetcher
        self._provider = provider
        self._search = search
        self._repo_origin = (normalize_repo_origin(repo_origin)
                             if repo_origin else "")
        self._local_source: dict | None = (
            local_source if isinstance(local_source, dict) and local_source
            else None)
        if local_provider is None:
            record = self._local_source
            if record is None:
                record = resolve_local_source(
                    repo_origin=self._repo_origin or None)
                self._local_source = record
            if record.get("usable") and record.get("root"):
                # Одна запись идентичности на процесс: провайдер не пересобирает
                # её (иначе версия «деплой подтверждён» терялась бы вместе с
                # process_start и payload показывал бы running_unverified).
                collected = record.get("identity")
                reader_for_record = (
                    (lambda _root, _rec=collected: _rec)
                    if isinstance(collected, dict) and collected else None)
                local_provider = LocalSnapshotProvider(
                    record.get("root"),
                    repo_origin=(self._repo_origin
                                 or record.get("expected_origin")),
                    identity_reader=reader_for_record,
                    source=record)
        elif self._local_source is None:
            reader = getattr(local_provider, "source_record", None)
            if callable(reader):
                try:
                    self._local_source = reader() or None
                except Exception:      # pragma: no cover - защитная ветка
                    self._local_source = None
        self._local_provider = local_provider

    # -- провайдер/счётчики ---------------------------------------------
    @property
    def provider(self) -> SourceProvider:
        if self._provider is None:
            self._provider = GitHubProvider(self._fetcher, token=github_token())
        return self._provider

    def _provider_for(self, repo: str) -> SourceProvider:
        """Маршрут по §3.1: local — только точное совпадение с repo_origin."""
        local = self._local_provider
        if local is None:
            return self.provider
        origin = self._repo_origin or configured_repo_origin()
        text = str(repo or "").strip()
        if text and origin and text.casefold() == origin.casefold():
            return local
        return self.provider

    # -- SXR-E: собственный код и точная deployed-версия -----------------
    def _origin(self) -> str:
        return self._repo_origin or configured_repo_origin()

    def _is_self_repo(self, full_name: str) -> bool:
        origin = self._origin()
        text = str(full_name or "").strip()
        return bool(text and origin and text.casefold() == origin.casefold())

    def _local_version_verified(self) -> bool:
        """Локальный источник подтверждён как работающая версия (owner §E3)."""
        if isinstance(self._local_source, dict) and self._local_source:
            return bool(self._local_source.get("version_verified"))
        return False

    def _deployed_sha_hint(self) -> str:
        """Известный deployed SHA (manifest/env) без сетевого обращения."""
        candidates = []
        if isinstance(self._local_source, dict):
            candidates.append(self._local_source.get("deployed_sha"))
        if self._local_provider is not None:
            reader = getattr(self._local_provider, "verification", None)
            try:
                record = reader() if callable(reader) else None
            except Exception:      # pragma: no cover - защитная ветка
                record = None
            if isinstance(record, dict):
                candidates.append(record.get("deployed_sha"))
        for value in candidates:
            text = str(value or "").strip().lower()
            if re.fullmatch(r"[0-9a-f]{40}", text):
                return text
        return ""

    def _self_repo_ref(self, state: "_RunState", info, ref_hint: str) -> str:
        """Ref для собственного repo: никогда не «ветка по умолчанию».

        Локальный источник читает свой revision-токен (ref пуст). Если
        локального кода нет, допустим только точный deployed SHA; иначе —
        честный отказ (owner §E3: `master` по умолчанию не подставлять).
        """
        if not self._is_self_repo(info.full_name):
            return ref_hint
        if str(ref_hint or "").strip():
            return ref_hint
        if getattr(state.provider, "name", "") == PROVIDER_LOCAL:
            return ""
        deployed = self._deployed_sha_hint()
        if deployed:
            return deployed
        raise SourceFetchError(ERR_SOURCE_MISSING, STAGE_DISCOVER,
                               detail="deployed_revision_unknown")

    def _maybe_switch_to_remote(self, state: "_RunState", info,
                                *, reason: str) -> bool:
        """Fallback ровно на точный deployed commit (owner §E3/§E4).

        Только для собственного repo, только из локального провайдера и
        только когда deployed SHA известен. Второй попытки нет.
        """
        if getattr(state.provider, "name", "") != PROVIDER_LOCAL:
            return False
        if state.remote_fallback is not None:
            return False
        if not self._is_self_repo(getattr(info, "full_name", "")):
            return False
        deployed = self._deployed_sha_hint()
        if not deployed:
            return False
        remote = self.provider
        if getattr(remote, "name", "") != PROVIDER_GITHUB:
            return False
        state.provider = remote
        state.requested_ref = deployed
        state.remote_fallback = {
            "from": PROVIDER_LOCAL,
            "reason": str(reason or "")[:60],
            "commit": deployed,
        }
        _emit_stage(state.stage, "skipped", reason_code="provider_unavailable",
                    extra={"remote_fallback": True})
        return True

    def _provider_name(self, state: "_RunState") -> str:
        provider = state.provider or self.provider
        name = str(getattr(provider, "name", "") or "")
        return name if name in PROVIDERS else PROVIDER_GITHUB

    def _network_calls(self) -> int:
        return int(getattr(self.provider, "network_calls", 0) or 0)

    def _request_calls(self, state: "_RunState | None") -> int:
        """Сетевые вызовы ЭТОГО запроса (дельта от baseline), не всей жизни."""
        if state is None:
            return 0
        current = self._network_calls()
        return max(0, current - int(state.network_baseline or 0))

    def _exhausted(self, state: "_RunState") -> bool:
        """Стоп по сетевому лимиту — ТОЛЬКО явная политика при budgets ON.

        Счётчик per-request: ресурс, исчерпанный предыдущим независимым
        запросом, не делает следующий запрос неработоспособным (SXR-C1-03).
        """
        return state.requests_exhausted(self._request_calls(state))

    @staticmethod
    def _range_hints(provider, state: "_RunState") -> dict:
        """Подсказка диапазона только провайдеру, умеющему постраничное чтение.

        SXR-C1-02 (§C1 440): для oversized-текста запрошенный ``line_start``/
        ``line_end`` уходит в провайдер, чтобы он отдал ПОРЦИЮ, а не отказал
        целиком. Провайдеры без этой возможности (GitHub: transport-лимит)
        получают прежний вызов — их отказ остаётся честным.
        """
        if not getattr(provider, "supports_ranges", False):
            return {}
        hints: dict = {}
        if state.line_start:
            hints["line_start"] = int(state.line_start)
        if state.line_end:
            hints["line_end"] = int(state.line_end)
        return hints

    @staticmethod
    def _service_read_hints(provider) -> dict:
        """Служебное чтение цепочки: без мегабайтной порции в один ответ."""
        if not getattr(provider, "supports_ranges", False):
            return {}
        return {"page_ok": False}

    @property
    def uses_auth(self) -> bool:
        return bool(getattr(self.provider, "uses_auth", False))

    # -- публичный вход --------------------------------------------------
    async def run(self, *, operation: str = OPERATION_READ, url: Any = "",
                  repo: Any = "", query: Any = "", ref: Any = "", path: Any = "",
                  symbol: Any = "", line_start=None, line_end=None,
                  follow=None, language: Any = "", budget_chars: int = 0,
                  context_query: Any = "", chat_id: int | None = None,
                  budget_enforced: bool | None = None,
                  cursor: Any = "", search_terms=None) -> dict:
        """Один вызов инструмента → payload Evidence Contract (§1.1).

        Все аргументы, кроме ``operation``, опциональны и могут быть выведены
        из контекста хода (``url`` ← resolved_url, ``query`` ← query хода).
        Функция НИКОГДА не бросает: любой сбой → ``status:"error"``.

        ``chat_id``/``budget_enforced`` — effective ``flags.budgets_enabled``:
        OFF означает «искусственные потолки файлов/глубины/запросов не
        применяются» (SXR-C1-01). ``budget_enforced`` можно передать уже
        резолвленным (один резолв на ход); иначе предикат читается здесь.
        """
        started = time.monotonic()
        state = _RunState(operation=str(operation or OPERATION_READ).lower(),
                          budget_chars=int(budget_chars or 0))
        # Opaque continuation: проверяется по identity (repo/commit/query/symbol);
        # несовпадение — честный revision_mismatch, а не чтение чужой ревизии.
        decoded_cursor = _cursor_decode(cursor)
        if decoded_cursor is not None:
            state.cursor = decoded_cursor
            if decoded_cursor.get("kind") == "content_search":
                repo = repo or decoded_cursor.get("repo") or ""
                query = query or decoded_cursor.get("query") or ""
                symbol = symbol or decoded_cursor.get("symbol") or ""
                if not search_terms:
                    search_terms = decoded_cursor.get("search_terms") or []
        elif str(cursor or "").strip():
            state.cursor = {"kind": "invalid"}
        # SD1-D2-29: аргументы диагностического инструмента приходят от модели
        # и могут содержать значение секрета. Маскируем их ДО того, как они
        # попадут в вызовы провайдера, retry-состояние, progress/idempotency
        # идентификаторы, payload и continuation-курсоры.
        url = _sanitize_diagnostic_text(url)
        repo = _sanitize_diagnostic_text(repo)
        query = _sanitize_diagnostic_text(query)
        context_query = _sanitize_diagnostic_text(context_query)
        ref = _sanitize_diagnostic_text(ref)
        path = _sanitize_diagnostic_text(path)
        symbol = _sanitize_diagnostic_text(symbol)
        language = _sanitize_diagnostic_text(language)
        search_terms_norm = _normalize_search_terms(search_terms)
        # SELF-DIAG: собственный код может быть назван голым именем, URL без
        # схемы, путём внутри приложения или именем сервиса. Такие формы
        # сводятся к канонической identity ДО discovery, поэтому локальный
        # провайдер выбирается без сетевого 404.
        requested_url = str(url or "").strip()
        requested_repo = str(repo or "").strip()
        self_resolution = None
        if requested_url:
            self_resolution = resolve_self_repo_reference(
                requested_url, origin=self._origin(),
                root=_resolution_root())
            if self_resolution is not None:
                url = ""
                repo = self_resolution["repo"]
                if not str(path or "").strip():
                    path = self_resolution.get("path") or ""
                if not str(ref or "").strip():
                    ref = self_resolution.get("ref") or ""
        elif requested_repo:
            self_resolution = resolve_self_repo_reference(
                requested_repo, origin=self._origin(),
                root=_resolution_root())
            if self_resolution is not None:
                repo = self_resolution["repo"]
                if not str(path or "").strip():
                    path = self_resolution.get("path") or ""
                if not str(ref or "").strip():
                    ref = self_resolution.get("ref") or ""
        if self_resolution is not None:
            state.repo_resolution = {
                "requested": str(self_resolution.get("requested") or ""),
                "resolved_repo": repo,
                "form": str(self_resolution.get("form") or ""),
                "match": "self_canonical",
                "is_self": True,
                "canonical_repo": self._origin(),
                "path": str(path or ""),
            }
        state.query = str(query or context_query or "").strip()[:500]
        state.search_terms = list(search_terms_norm)
        state.requested_ref_original = str(ref or "").strip()
        state.requested_commit = (
            state.requested_ref_original.lower()
            if re.fullmatch(r"[0-9a-fA-F]{40}",
                            state.requested_ref_original or "")
            else "")
        if decoded_cursor is not None and decoded_cursor.get("progress_id"):
            # Продолжение того же исследования: progress id не меняется от
            # того, что cursor сам передал repo/ref.
            state.progress_id = str(decoded_cursor.get("progress_id") or "")
        else:
            state.progress_id = _progress_id(
                state.operation, repo, state.requested_ref_original, path,
                state.query, symbol, state.search_terms)
        state.budget_enforced = (bool(budget_enforced)
                                 if budget_enforced is not None
                                 else await budget_limits_enforced(chat_id))
        # Политика читается один раз на запрос; 0 = искусственного потолка нет.
        if state.budget_enforced:
            state.limit_files = max_files()
            state.limit_depth = max_depth()
            state.limit_requests = max_requests()
        state.network_baseline = self._network_calls()
        try:
            payload = await self._run(state, url=url, repo=repo, query=query,
                                      ref=ref, path=path, symbol=symbol,
                                      line_start=line_start, line_end=line_end,
                                      follow=follow, language=language,
                                      context_query=context_query,
                                      search_terms=state.search_terms)
        except SourceFetchError as exc:
            payload = self._error_payload(state, exc)
        except Exception as exc:      # НИКОГДА не бросает (контракт dispatch)
            logger.warning("[source_reader] unexpected failure | error=%s",
                           type(exc).__name__)
            payload = self._error_payload(
                state, SourceFetchError(ERR_PROVIDER_UNAVAILABLE,
                                        state.stage or STAGE_FETCH,
                                        retryable=True,
                                        detail=type(exc).__name__))
        used = self._request_calls(state)
        payload["latency_ms"] = int((time.monotonic() - started) * 1000)
        # per-request учёт (наблюдаемость); пожизненный счётчик — отдельно.
        payload["network_calls"] = used
        payload["network_calls_total"] = self._network_calls()
        payload.setdefault("provenance", {})["network_calls"] = used
        # Канонический класс + стабильные идентификаторы (SMART-CORRECTIVE-01).
        payload["outcome"] = str(payload.get("outcome")
                                or _outcome_for_status(
                                    str(payload.get("status") or "")))
        payload["partial"] = bool(
            payload.get("partial")
            or payload["outcome"] == OUTCOME_PARTIAL)
        payload["operation"] = state.operation
        payload["query"] = state.query
        payload["progress_id"] = state.progress_id
        payload["idempotency_key"] = _idempotency_key(payload)
        provenance = payload.setdefault("provenance", {})
        provenance.update({
            "repo": str(payload.get("repo") or ""),
            "commit": str(payload.get("commit") or ""),
            "operation": state.operation,
            "outcome": payload["outcome"],
            "progress_id": state.progress_id,
        })
        payload["source_selection"] = self._source_selection(state, payload)
        return _sanitize_diagnostic_egress(payload)

    # -- основная логика -------------------------------------------------
    async def _run(self, state: "_RunState", *, url, repo, query, ref, path,
                   symbol, line_start, line_end, follow, language,
                   context_query, search_terms=None) -> dict:
        if isinstance(state.cursor, dict) and state.cursor.get("kind") \
                not in (None, "content_search"):
            raise SourceFetchError(ERR_REVISION_MISMATCH, STAGE_DISCOVER,
                                   detail="cursor_invalid")
        if not source_read_enabled():
            raise SourceFetchError(ERR_DISABLED, STAGE_DISCOVER,
                                   detail="kill_switch")
        operation = state.operation
        if operation not in OPERATIONS:
            operation = OPERATION_READ
            state.operation = operation
        parsed = parse_source_url(url) if str(url or "").strip() else None
        if parsed is not None and not parsed.supported:
            # Другой хостинг: заявлений о поддержке нет (§2) — честный отказ.
            payload = self._payload(
                state, STATUS_UNSUPPORTED,
                error=ERR_PROVIDER_UNCONFIGURED,
                reason=ERR_PROVIDER_UNCONFIGURED,
                error_detail=SourceFetchError(
                    ERR_PROVIDER_UNCONFIGURED, STAGE_DISCOVER,
                    detail="host_not_supported").to_payload())
            _emit_stage(STAGE_DISCOVER, "failed",
                        reason_code=_REASON_FOR_CODE[ERR_PROVIDER_UNCONFIGURED],
                        extra={"network_calls": self._request_calls(state)})
            return payload
        state.line_start = line_start if line_start else (
            parsed.line_start if parsed is not None else None)
        state.line_end = line_end if line_end else (
            parsed.line_end if parsed is not None else None)
        state.stage = STAGE_DISCOVER
        info, stop, provider = await self._discover(
            state, parsed=parsed, repo=repo, query=query,
            language=language, context_query=context_query)
        if stop is not None:
            return stop
        state.provider = provider or self.provider
        state.repo = info.full_name
        cursor_state = (state.cursor
                        if isinstance(state.cursor, dict) else None)
        if cursor_state is not None:
            cursor_provider = str(cursor_state.get("provider") or "")
            current_provider = self._provider_name(state)
            if (cursor_provider == PROVIDER_GITHUB
                    and current_provider != PROVIDER_GITHUB):
                remote = self.provider
                if getattr(remote, "name", "") == PROVIDER_GITHUB:
                    state.provider = remote
                    ref = str(cursor_state.get("commit") or "")
                    if state.remote_fallback is None:
                        state.remote_fallback = {
                            "from": current_provider,
                            "reason": "continuation_provider",
                            "commit": ref,
                        }
            elif (cursor_provider == PROVIDER_LOCAL
                  and current_provider != PROVIDER_LOCAL):
                raise SourceFetchError(
                    ERR_REVISION_MISMATCH, STAGE_DISCOVER,
                    detail="cursor_provider_unavailable")
        # Приватный доступ (авторизация использована) → reuse только внутри чата
        # (§3.3: публичный документ можно, приватный контекст — нет).
        state.repo_scope = ("chat"
                            if bool(getattr(state.provider, "uses_auth", False))
                            else "public")
        ref_hint = str(ref or "").strip() or (parsed.ref if parsed else "")
        path_hint = str(path or "").strip() or (parsed.path if parsed else "")
        ref_hint = self._self_repo_ref(state, info, ref_hint)
        state.requested_ref = ref_hint
        if operation == OPERATION_DISCOVER:
            payload = self._payload(
                state, STATUS_OK, repo=info.full_name,
                source_kind=(KIND_REPO if not path_hint
                             else _kind_for_path(path_hint)),
                ref=ref_hint)
            payload["candidates"] = [info.as_candidate()]
            payload["stage"] = STAGE_DISCOVER
            payload["read_level"] = "discovered"
            return payload
        if operation == OPERATION_LOCATE:
            direct = path_hint or (parsed is not None and parsed.kind in
                                   (KIND_FILE, KIND_README))
            if direct:
                return await self._fetch_one(
                    state, info, parsed=parsed, ref_hint=ref_hint,
                    path_hint=path_hint, symbol=str(symbol or ""),
                    stage=STAGE_LOCATOR)
            return await self._locate_in_tree(
                state, info, parsed=parsed, ref_hint=ref_hint,
                path_hint=path_hint, symbol=str(symbol or ""),
                query=str(query or context_query or ""),
                search_terms=search_terms)
        # Путь не задан и ссылка не файловая → локатор по дереву, затем чтение:
        # «просто найди реализацию» (§1.1 сценарий 3) обязан пройти путь
        # discovery → locator → verified fetch, а не угадать файл по имени.
        if not path_hint and (parsed is None or parsed.kind not in
                              (KIND_FILE, KIND_README)):
            located = await self._locate_in_tree(
                state, info, parsed=parsed, ref_hint=ref_hint,
                path_hint=path_hint, symbol=str(symbol or ""),
                query=str(query or context_query or ""),
                search_terms=search_terms)
            if located.get("status") != STATUS_OK:
                return located
            want_chain = True if follow is None else bool(follow)
            if not want_chain:
                return located
            return await self._followup(state, info=info, payload=located,
                                        commit=str(located.get("commit") or ""),
                                        symbol=str(symbol or ""))
        payload = await self._fetch_one(state, info, parsed=parsed,
                                        ref_hint=ref_hint, path_hint=path_hint,
                                        symbol=str(symbol or ""),
                                        stage=STAGE_FETCH)
        if payload.get("status") != STATUS_OK:
            return payload
        want_follow = True if follow is None else bool(follow)
        if not want_follow:
            return payload
        return await self._followup(state, info=info, payload=payload,
                                    commit=str(payload.get("commit") or ""),
                                    symbol=str(symbol or ""))
    # -- discovery -------------------------------------------------------
    async def _discover(self, state: "_RunState", *, parsed, repo, query,
                        language, context_query):
        """Определить репозиторий: ссылка → 0 поисковых вызовов, иначе API.

        Возвращает ``(RepoInfo, stop_payload|None, provider|None)``: provider
        выбирается по точному repo identity (§3.1), а не по эвристике.
        """
        owner = parsed.owner if parsed is not None else ""
        name = parsed.repo if parsed is not None else ""
        if not owner or not name:
            spec = parse_repo_spec(repo)
            if spec is not None:
                owner, name = spec
            elif str(repo or "").strip():
                # Модель передала `repo`, но это не owner/name и не форма,
                # распознанная как собственный код. Молчаливая подмена
                # поиском по query выдала бы чужой репозиторий за ответ.
                requested = _sanitize_diagnostic_text(
                    str(repo or "").strip())
                canonical = self._origin()
                state.repo_resolution = {
                    "requested": requested,
                    "resolved_repo": "",
                    "form": "unparsed_repo_argument",
                    "match": "unknown_external",
                    "is_self": False,
                    "canonical_repo": canonical,
                    "path": "",
                    "message": (
                        f"Repository argument {requested!r} is not a valid "
                        f"owner/name and does not resolve to the canonical "
                        f"self-repository {canonical}. No remote lookup or "
                        f"own-code fallback was applied."),
                }
                raise SourceFetchError(ERR_SOURCE_MISSING, STAGE_DISCOVER,
                                       detail="repo_not_found")
        if owner and name:
            provider = self._provider_for(f"{owner}/{name}")
            state.provider = provider
            info = await provider.resolve_repo(owner, name)
            if info is None and provider is self._local_provider:
                # Локальный источник не подтвердил repo: допустим fallback
                # ровно на deployed commit (owner §E3/§E4), не на ветку.
                state.stage = STAGE_DISCOVER
                if self._maybe_switch_to_remote(
                        state, RepoInfo(owner=owner, name=name),
                        reason="local_repo_unavailable"):
                    provider = state.provider
                    info = await provider.resolve_repo(owner, name)
            if info is None:
                requested = f"{owner}/{name}"
                is_self = self._is_self_repo(requested)
                canonical = self._origin()
                if is_self:
                    state.repo_resolution = {
                        "requested": _sanitize_diagnostic_text(requested),
                        "resolved_repo": requested,
                        "form": SELF_REFERENCE_REPO,
                        "match": "self_unavailable",
                        "is_self": True,
                        "canonical_repo": canonical,
                        "path": "",
                        "message": (
                            "The canonical self-repository is known, but no "
                            "readable local snapshot is available in this "
                            "process."),
                    }
                    raise SourceFetchError(
                        ERR_PROVIDER_UNAVAILABLE, STAGE_DISCOVER,
                        retryable=False,
                        detail="self_source_unavailable")
                else:
                    # Явный внешний repo не найден: это типизированный
                    # unknown external, а не повод молча выдать удалённый 404
                    # за собственный код. Каноническая identity указана рядом,
                    # чтобы модель могла отличить её от запрошенной.
                    state.repo_resolution = {
                        "requested": _sanitize_diagnostic_text(requested),
                        "resolved_repo": requested,
                        "form": "external_repo",
                        "match": "unknown_external",
                        "is_self": False,
                        "canonical_repo": canonical,
                        "path": "",
                        "message": (
                            f"Repository {requested} was not found or is not "
                            f"public; it is not the canonical self-repository "
                            f"{canonical}. No own-code fallback was applied."),
                    }
                raise SourceFetchError(ERR_SOURCE_MISSING, STAGE_DISCOVER,
                                       http=404, detail="repo_not_found")
            _emit_stage(STAGE_DISCOVER, "success",
                        extra={"network_calls": self._request_calls(state),
                               "repo_present": True})
            return (info, None, provider)
        text = str(query or context_query or "").strip()
        if not text:
            raise SourceFetchError(ERR_INVALID_URL, STAGE_DISCOVER,
                                   detail="no_url_no_repo_no_query")
        candidates = await self._discover_candidates(state, text, language)
        if not candidates:
            _emit_stage(STAGE_DISCOVER, "failed",
                        reason_code=_REASON_FOR_CODE[ERR_NO_RESULTS],
                        extra={"network_calls": self._request_calls(state)})
            raise SourceFetchError(ERR_NO_RESULTS, STAGE_DISCOVER,
                                   detail="search_empty")
        top = candidates[0]
        runner_up = candidates[1] if len(candidates) > 1 else None
        if runner_up is not None and _ambiguous(top, runner_up):
            _emit_stage(STAGE_DISCOVER, "success",
                        reason_code="ambiguous_identity",
                        extra={"network_calls": self._request_calls(state),
                               "verified": False})
            return (None, self._ambiguous_payload(state, top, runner_up,
                                                  candidates), None)
        provider = self._provider_for(top["repo"].full_name)
        _emit_stage(STAGE_DISCOVER, "success",
                    extra={"network_calls": self._request_calls(state),
                           "repo_present": True, "verified": False})
        return (top["repo"], None, provider)

    def _ambiguous_payload(self, state: "_RunState", top: dict,
                           runner_up: dict, candidates: list) -> dict:
        """Неоднозначность — НЕ выбор за пользователя: один вопрос (§3)."""
        payload = self._payload(
            state, STATUS_AMBIGUOUS, outcome=OUTCOME_AMBIGUOUS,
            reason="ambiguous_identity",
            question=(f"Уточни, какой репозиторий нужен: "
                      f"{top['repo'].full_name} или "
                      f"{runner_up['repo'].full_name}?"))
        payload["candidates"] = [item["repo"].as_candidate()
                                 for item in candidates[:_MAX_CANDIDATES]]
        payload["stage"] = STAGE_DISCOVER
        payload["read_level"] = "discovered"
        payload["needs_choice"] = True
        return payload

    async def _discover_candidates(self, state: "_RunState", text: str,
                                   language) -> list[dict]:
        """Кандидаты: API-поиск + существующий каскад поиска (без словарей)."""
        tokens = _term_tokens(text)
        wanted_lang = str(language or "").strip().lower()
        seen: dict[str, dict] = {}
        try:
            for info in await self.provider.search_repos(text, limit=5):
                seen[info.full_name.lower()] = {
                    "repo": info,
                    "score": _score_repo(info, tokens, wanted_lang,
                                         explicit=False)}
        except SourceFetchError as exc:
            if exc.code in (ERR_RATE_LIMIT, ERR_AUTH_FAILED):
                raise
            logger.info("[source_reader] discovery search failed | code=%s",
                        exc.code)
        for info in await self._cascade_candidates(state, text):
            key = info.full_name.lower()
            candidate = seen.get(key)
            score = _score_repo(info, tokens, wanted_lang, explicit=False)
            if candidate is None:
                seen[key] = {"repo": info, "score": score + 5}
            else:
                candidate["score"] = max(candidate["score"], score + 5)
        ordered = sorted(seen.values(),
                         key=lambda item: (-item["score"],
                                           item["repo"].full_name))
        return ordered[:_MAX_CANDIDATES]

    async def _cascade_candidates(self, state: "_RunState",
                                  text: str) -> list[RepoInfo]:
        """Существующий поисковый каскад: из выдачи берутся ТОЛЬКО URL-формы.

        Имена проектов/пакеты не сопоставляются словарём: из текста выдачи
        извлекаются github-адреса по форме URL (`smartmodule_urls`)."""
        search = self._search
        if search is None:
            return []
        try:
            text_out = await search.search(text, max_symbols=4000)
        except Exception:      # pragma: no cover - каскад не бросает наружу
            return []
        try:
            from services.smartmodule_urls import extract_urls
            urls = extract_urls(str(text_out or ""))
        except Exception:      # pragma: no cover - защитная ветка
            return []
        out: list[RepoInfo] = []
        wanted: set[str] = set()
        for url in urls:
            parsed = parse_source_url(url)
            if parsed is None or not parsed.supported:
                continue
            if not parsed.owner or not parsed.repo:
                continue
            key = f"{parsed.owner}/{parsed.repo}".lower()
            if key in wanted:
                continue
            wanted.add(key)
            if len(out) >= 2 or self._exhausted(state):
                break
            info = await self.provider.resolve_repo(parsed.owner, parsed.repo)
            if info is not None:
                out.append(info)
        return out

    # -- идентичность (repo, commit, path) -------------------------------
    async def _resolve_identity(self, state: "_RunState", info, *, parsed,
                                ref_hint: str, path_hint: str):
        """→ (ref, commit, path, prefetched SourceFile|None) или None.

        Кандидаты «самый длинный ref первым» проверяются ТОЛЬКО реальным
        чтением байт: первый успех = истина, остальные не выполняются (§2)."""
        repo = info.full_name
        provider = state.provider or self.provider
        if not path_hint and (parsed is None or not parsed.ref_path_candidates):
            commit = await self._commit_for(state, info, ref_hint)
            return (ref_hint, commit, "", None)
        pairs: list[tuple[str, str]] = []
        if ref_hint and path_hint:
            pairs.append((ref_hint, path_hint))
        for pair in (parsed.ref_path_candidates if parsed is not None else ()):
            if pair not in pairs:
                pairs.append(pair)
        if path_hint and not pairs:
            pairs.append((ref_hint, path_hint))
        seen: set[tuple[str, str]] = set()
        unsupported: SourceFetchError | None = None
        pending_empty: tuple | None = None
        for ref_candidate, path_candidate in pairs[:_MAX_REF_CANDIDATES]:
            if not path_candidate or (ref_candidate, path_candidate) in seen:
                continue
            seen.add((ref_candidate, path_candidate))
            if self._exhausted(state):
                state.not_checked_reason = "budget"
                return None
            try:
                commit = await self._commit_for(state, info, ref_candidate)
            except SourceFetchError as exc:
                if exc.code in (ERR_SOURCE_MISSING,):
                    continue
                raise
            if not commit:
                continue
            if self._exhausted(state):
                state.not_checked_reason = "budget"
                return None
            try:
                source_file = await provider.read_file(
                    repo, commit, path_candidate,
                    **self._range_hints(provider, state))
            except SourceFetchError as exc:
                if exc.code == ERR_UNSUPPORTED_KIND:
                    # Каталог/symlink/submodule: это не «файла нет». Запоминаем
                    # честную причину и пробуем следующий кандидат.
                    unsupported = exc
                    continue
                if exc.code == ERR_SOURCE_MISSING:
                    continue
                raise
            if source_file is None:
                continue
            if not source_file.data:
                empty = True
                pending_empty = (ref_candidate, commit, path_candidate,
                                 source_file)
                continue
            return (ref_candidate, commit, path_candidate, source_file)
        if unsupported is not None:
            raise unsupported
        if pending_empty is not None:
            # Файл существует, но пуст: возвращаем идентичность и пустые байты,
            # чтобы вызвавший отдал честный `unsupported/empty_content`.
            return pending_empty
        return None

    async def _commit_for(self, state: "_RunState", info, ref: str) -> str:
        """ref/branch/tag/commit → 40-hex commit (провенанс чтения)."""
        provider = state.provider or self.provider
        raw_ref = str(ref or "").strip()
        if re.fullmatch(r"[0-9a-fA-F]{40}", raw_ref or ""):
            wanted = raw_ref.lower()
            if getattr(provider, "name", "") == PROVIDER_LOCAL:
                # Локальное дерево отдаёт только собственный revision-токен:
                # другой commit — не commit-pinned чтение. Это availability,
                # а не отказ безопасности: допустим ровно один remote-поход.
                resolved = await provider.resolve_commit(info.full_name, wanted)
                if resolved is None:
                    deployed = self._deployed_sha_hint()
                    detail = ("commit_not_available"
                              if deployed and wanted == deployed
                              else "requested_commit_unavailable")
                    raise SourceFetchError(
                        ERR_REVISION_MISMATCH, STAGE_FETCH,
                        retryable=False, detail=detail)
                if str(resolved).lower() != wanted:
                    raise SourceFetchError(
                        ERR_REVISION_MISMATCH, STAGE_FETCH,
                        detail="commit_mismatch")
                return wanted
            # GitHub: commit закреплён самим запросом; ветка не подставляется.
            return wanted
        wanted = raw_ref or info.default_branch or ""
        if not wanted:
            raise SourceFetchError(ERR_SOURCE_MISSING, STAGE_FETCH,
                                   detail="no_ref")
        if self._exhausted(state):
            state.not_checked_reason = "budget"
            raise SourceFetchError(ERR_PROVIDER_UNAVAILABLE, STAGE_FETCH,
                                   retryable=True, detail="request_budget")
        commit = await state.provider.resolve_commit(info.full_name, wanted)
        if not commit:
            raise SourceFetchError(ERR_SOURCE_MISSING, STAGE_FETCH, http=404,
                                   detail="ref_not_found")
        commit = str(commit).lower()
        if state.requested_commit and commit != state.requested_commit:
            raise SourceFetchError(ERR_REVISION_MISMATCH, STAGE_FETCH,
                                   detail="commit_mismatch")
        return commit

    # -- одно чтение файла ----------------------------------------------
    async def _fetch_one(self, state: "_RunState", info, *, parsed,
                         ref_hint: str, path_hint: str, symbol: str,
                         stage: str) -> dict:
        state.stage = stage
        try:
            identity = await self._resolve_identity(
                state, info, parsed=parsed, ref_hint=ref_hint,
                path_hint=path_hint)
        except SourceFetchError as exc:
            # Только «локальный источник не может отдать эту ревизию/файл».
            # Отказ безопасности остаётся отказом (owner §E3/E4).
            if (str(exc.detail or "") in LOCAL_FALLBACK_DETAILS
                    and self._maybe_switch_to_remote(
                        state, info, reason=exc.detail or exc.code)):
                identity = await self._resolve_identity(
                    state, info, parsed=parsed,
                    ref_hint=state.requested_ref or ref_hint,
                    path_hint=path_hint)
            else:
                if exc.code == ERR_UNSUPPORTED_KIND:
                    # Каталог/symlink/submodule вместо файла — честный «это не
                    # читаемый файл», а не «файла нет».
                    return self._not_source_payload(
                        state, info=info, commit="", path=path_hint,
                        source_file=None,
                        reason=exc.detail or "unsupported_kind", stage=stage)
                raise
        if (identity is None
                and not self._local_version_verified()
                and self._maybe_switch_to_remote(
                    state, info, reason="local_path_missing")):
            # Локальное дерево не содержит запрошенный файл, и это дерево НЕ
            # доказано как работающая версия: удалённый deployed commit —
            # другой источник и может содержать файл. Для проверенной
            # работающей версии «файла нет» — честный not found, без сети.
            identity = await self._resolve_identity(
                state, info, parsed=parsed,
                ref_hint=state.requested_ref or ref_hint,
                path_hint=path_hint)
        if identity is None:
            _emit_stage(stage, "failed",
                        reason_code=_REASON_FOR_CODE[ERR_SOURCE_MISSING],
                        extra={"network_calls": self._request_calls(state)})
            raise SourceFetchError(ERR_SOURCE_MISSING, stage, http=404,
                                   detail="path_or_ref_not_found")
        ref_used, commit, path_used, prefetched = identity
        # Показываем ref, к которому чтение РЕАЛЬНО привязано: при разборе
        # `/blob/<ref…>/<path>` «сырая» догадка (например `feature` для ветки
        # `feature/x`) вводила бы в заблуждение и ломала бы reuse-идентичность.
        state.requested_ref = ref_used or ref_hint
        if not path_used:
            raise SourceFetchError(ERR_SOURCE_MISSING, stage,
                                   detail="path_required")
        source_file = prefetched
        if source_file is None:
            source_file = await state.provider.read_file(
                info.full_name, commit, path_used,
                **self._range_hints(state.provider, state))
        if source_file is None:
            _emit_stage(stage, "failed",
                        reason_code=_REASON_FOR_CODE[ERR_SOURCE_MISSING],
                        extra={"network_calls": self._request_calls(state)})
            raise SourceFetchError(ERR_SOURCE_MISSING, stage, http=404,
                                   detail="unreadable_file")
        if source_file.page:
            # Постраничное чтение oversized-текста: номера строк абсолютные,
            # повторный срез по окну не применяется (проверяется ДО «пусто»).
            state.files_read += 1
            decoded_page = decode_source_bytes(source_file.data)
            page_lines = split_lines(decoded_page.text)
            page_symbol_line = (locate_symbol_line(page_lines, symbol)
                                if symbol else 0)
            if symbol and not page_symbol_line:
                state.not_checked_reason = "symbol_not_in_page"
            return self._page_payload(
                state, info=info, commit=commit, path=path_used,
                source_file=source_file, decoded=decoded_page, symbol=symbol,
                symbol_line=page_symbol_line, stage=stage,
                ref_kind=_ref_kind(state.requested_ref))
        if not source_file.data:
            # Пустой файл существует: это не «нет файла», а «нечего читать».
            return self._not_source_payload(
                state, info=info, commit=commit, path=path_used,
                source_file=source_file, reason="empty_content", stage=stage)
        state.files_read += 1
        decoded = decode_source_bytes(source_file.data)
        lines = split_lines(decoded.text)
        symbol_line = locate_symbol_line(lines, symbol) if symbol else 0
        if decoded.ok and symbol and not symbol_line:
            # Символ не подтверждён байтами: честный not_found, а не «вероятно».
            _emit_stage(stage, "success",
                        reason_code=_REASON_FOR_CODE[ERR_SOURCE_MISSING],
                        extra={"network_calls": self._request_calls(state),
                               "verified": False, "line_count": len(lines)})
            return self._payload(state, STATUS_NOT_FOUND,
                                 repo=info.full_name, commit=commit,
                                 path=path_used,
                                 reason="symbol_not_found")
        return self._read_payload(state, info=info, commit=commit,
                                  path=path_used, source_file=source_file,
                                  decoded=decoded, symbol=symbol,
                                  symbol_line=symbol_line, stage=stage,
                                  ref_kind=_ref_kind(state.requested_ref))

    # -- locator по дереву ----------------------------------------------
    async def _locate_in_tree(self, state: "_RunState", info, *, parsed,
                              ref_hint: str, path_hint: str, symbol: str,
                              query: str, search_terms=None) -> dict:
        """Локатор: реальный поиск по содержимому доступной ревизии.

        SMART-CORRECTIVE-01 §3–§4: фиксированный top-3 удалён. Сначала по
        дереву ранжируются пути (подсказка), затем байты каждого доступного
        текстового файла проверяются на реальные вхождения. Класс материала
        (implementation/caller/tests/docs/plans/migration/deploy/mention)
        входит в результат. Физический бюджет сканирования не является
        semantic top-N: исчерпание даёт `partial` + opaque cursor, а не
        молчаливое «не найдено». Local→remote fallback — ровно один раз и
        только по точному deployed commit.
        """
        try:
            commit = await self._commit_for(state, info, ref_hint)
        except SourceFetchError as exc:
            if (str(exc.detail or "") in LOCAL_FALLBACK_DETAILS
                    and self._maybe_switch_to_remote(
                        state, info, reason=exc.detail or exc.code)):
                commit = await self._commit_for(
                    state, info, state.requested_ref or ref_hint)
            else:
                raise
        state.stage = STAGE_LOCATOR
        cursor = state.cursor if isinstance(state.cursor, dict) else None
        if cursor is not None:
            if cursor.get("kind") != "content_search":
                raise SourceFetchError(ERR_REVISION_MISMATCH, STAGE_LOCATOR,
                                       detail="cursor_kind_mismatch")
            if (str(cursor.get("repo") or "") != info.full_name
                    or str(cursor.get("commit") or "") != commit):
                raise SourceFetchError(ERR_REVISION_MISMATCH, STAGE_LOCATOR,
                                       detail="cursor_revision_mismatch")
        switched = False
        while True:
            list_error: SourceFetchError | None = None
            listing = None
            try:
                listing = await state.provider.list_tree(info.full_name, commit)
            except SourceFetchError as exc:
                list_error = exc
            if list_error is not None or listing is None:
                if not switched and self._maybe_switch_to_remote(
                        state, info,
                        reason=("tree_unavailable" if list_error is None
                                else list_error.code)):
                    switched = True
                    cursor = None
                    state.cursor = None
                    commit = await self._commit_for(
                        state, info, state.requested_ref or ref_hint)
                    continue
                if list_error is not None:
                    raise list_error
                return self._payload(
                    state, STATUS_ERROR, outcome=OUTCOME_SOURCE_UNAVAILABLE,
                    repo=info.full_name, commit=commit,
                    reason="tree_unavailable", error=ERR_PROVIDER_UNAVAILABLE,
                    error_detail=SourceFetchError(
                        ERR_PROVIDER_UNAVAILABLE, STAGE_LOCATOR,
                        retryable=True, detail="tree_unavailable").to_payload())
            if listing.truncated:
                state.not_checked_reason = "tree_truncated"
            result = await self._content_search(
                state, info, listing=listing, commit=commit, query=query,
                symbol=symbol, path_hint=path_hint, parsed=parsed,
                cursor=cursor, search_terms=search_terms)
            if self._search_needs_remote(state, result, listing):
                if self._maybe_switch_to_remote(
                        state, info,
                        reason=(result.reason or "local_search_inconclusive")):
                    switched = True
                    cursor = None
                    state.cursor = None
                    commit = await self._commit_for(
                        state, info, state.requested_ref or ref_hint)
                    continue
            break
        return self._content_search_payload(
            state, info, commit=commit, result=result, query=query,
            symbol=symbol)

    def _search_needs_remote(self, state: "_RunState",
                             result: "_ContentSearchResult",
                             listing: TreeListing) -> bool:
        """Нужен ли ровно один remote-поход за точным deployed commit.

        Только для локального источника и только когда локальный маршрут
        объективно не даёт достоверного результата: технический отказ,
        недоступное/усечённое дерево, неверифицированный snapshot. Отказ
        безопасности (`permission_denied`) сюда не входит и не обходится.
        """
        if getattr(state.provider, "name", "") != PROVIDER_LOCAL:
            return False
        if state.remote_fallback is not None:
            return False
        if result.error is not None:
            if result.error.code in _PERMISSION_CODES:
                return False
            return not result.has_implementation
        if result.complete:
            if result.has_implementation:
                return False
            if listing.truncated:
                return True
            return not self._local_version_verified()
        return bool(listing.truncated and not result.has_implementation)

    async def _content_search(self, state: "_RunState", info, *,
                              listing: TreeListing, commit: str, query: str,
                              symbol: str, path_hint: str, parsed,
                              cursor: dict | None,
                              search_terms=None) -> "_ContentSearchResult":
        """Поиск по содержимому дерева с порционной выдачей и продолжением.

        Порядок — структурный: производственный код, вызывающий код, тесты,
        миграции, deploy-скрипты, документация, планы, прочее. Внутри класса
        используется существующий `rank_paths()` (подсказка по пути/символу).
        """
        result = _ContentSearchResult()
        fragment = _traceback_fragment(query)
        if fragment is not None:
            return await self._traceback_search(
                state, info, listing=listing, commit=commit,
                fragment=fragment, path_hint=path_hint, parsed=parsed,
                cursor=cursor)
        probes = tuple(_search_probes(query, symbol, query))
        result.probes = probes
        probe_set = set(probes)
        explicit_terms = _normalize_search_terms(search_terms)
        lexical_terms: list[str] = []
        explicit_set: set[str] = set()
        natural_query_mode = bool(explicit_terms) or bool(
            re.search(r"\s", str(query or "")))
        if not probes or natural_query_mode:
            query_without_literals = str(query or "")
            for probe in probes:
                if probe:
                    query_without_literals = re.sub(
                        re.escape(probe), " ", query_without_literals,
                        flags=re.IGNORECASE)
            lexical_terms, explicit_set = _natural_search_terms(
                query_without_literals, query_without_literals,
                explicit_terms)
            if natural_query_mode:
                for probe in probes:
                    for variant in _probe_lexical_variants(probe):
                        if (variant not in lexical_terms
                                and not _is_retrieval_stopword(variant)):
                            lexical_terms.append(variant)
        result.terms = tuple(lexical_terms)
        all_terms = list(probes) + list(lexical_terms)
        required = str(symbol or "").strip()
        order = _search_scan_order(listing, query=query, symbol=symbol,
                                   path=path_hint,
                                   language=getattr(info, "language", ""),
                                   terms=all_terms)
        if parsed is not None and parsed.kind == KIND_DIRECTORY and parsed.path:
            prefix = parsed.path.rstrip("/") + "/"
            scoped = [item for item in order
                      if item[0].path.startswith(prefix)]
            if scoped:
                order = scoped
        result.candidate_paths = [entry.path for entry, _material in order]
        state.files_considered = len(order)
        result.truncated_tree = bool(listing.truncated)
        if not probes and not lexical_terms and not required:
            # Нечего искать по содержимому: это не «поиск провалился», а
            # отсутствие пригодной пробы. Путь/символ уже дали кандидатов.
            result.complete = True
            result.reason = "no_search_probes"
            return result
        start_index = 0
        resume_path = ""
        resume_line = 0
        if cursor is not None:
            start_index = max(0, int(cursor.get("scan_index") or 0))
            resume_path = str(cursor.get("resume_path") or "")
            resume_line = max(0, int(cursor.get("resume_line") or 0))
        budget = content_scan_budget_bytes()
        result.budget_bytes = int(budget)
        delivered_chars = 0
        index = start_index
        scanned_bytes = 0
        stopped = False
        complete = True
        reason = ""
        use_file_ranking = bool(lexical_terms)

        def _term_weight(term: str) -> float:
            return 1.6 if term in explicit_set else 1.0

        while index < len(order):
            entry, _material = order[index]
            if self._exhausted(state):
                complete, reason = False, "budget"
                break
            if scanned_bytes >= budget:
                complete, reason = False, "scan_budget"
                break
            try:
                source_file = await self._read_search_file(
                    state, info, commit, entry)
            except SourceFetchError as exc:
                if exc.code in _PERMISSION_CODES or exc.code == ERR_PATH_DENIED:
                    result.skipped["denied"] = (
                        int(result.skipped.get("denied", 0)) + 1)
                    index += 1
                    resume_path, resume_line = "", 0
                    continue
                if exc.code in (ERR_SOURCE_MISSING, ERR_UNSUPPORTED_KIND,
                                ERR_EMPTY_CONTENT) \
                        or exc.code in _SEARCH_SIZE_CODES:
                    if (exc.code in _SEARCH_SIZE_CODES
                            or str(exc.detail or "") == "file_too_large"):
                        result.skipped["oversized"] = (
                            int(result.skipped.get("oversized", 0)) + 1)
                    elif exc.code == ERR_SOURCE_MISSING:
                        result.skipped["missing"] = (
                            int(result.skipped.get("missing", 0)) + 1)
                    else:
                        result.skipped["unreadable"] = (
                            int(result.skipped.get("unreadable", 0)) + 1)
                    index += 1
                    resume_path, resume_line = "", 0
                    continue
                result.error = exc
                complete, reason = False, exc.code
                break
            if source_file is None:
                result.skipped["missing"] = (
                    int(result.skipped.get("missing", 0)) + 1)
                index += 1
                resume_path, resume_line = "", 0
                continue
            if not source_file.data:
                result.skipped["empty"] = (
                    int(result.skipped.get("empty", 0)) + 1)
                index += 1
                resume_path, resume_line = "", 0
                continue
            scanned_bytes += len(source_file.data)
            state.files_read += 1
            result.files_scanned += 1
            decoded = decode_source_bytes(source_file.data)
            if not decoded.ok:
                result.skipped["not_text"] = (
                    int(result.skipped.get("not_text", 0)) + 1)
                index += 1
                resume_path, resume_line = "", 0
                continue
            text = decoded.text
            if required and required not in text:
                index += 1
                resume_path, resume_line = "", 0
                continue
            lines = split_lines(text)
            first_line = (max(1, resume_line)
                          if resume_path == entry.path else 1)
            file_had_match = False
            file_match_start = len(result.matches)
            file_terms: set[str] = set()
            file_hits = 0
            file_defs = 0
            file_literal_hits = 0
            path_term_hits = 0.0
            if use_file_ranking:
                path_lower = entry.path.casefold()
                for term in all_terms:
                    path_weight = _lexical_term_score(term, path_lower)
                    if path_weight > 0:
                        boost = path_weight * _term_weight(term)
                        if term in probe_set:
                            boost *= 2.5
                        path_term_hits += boost
            for line_number, line in enumerate(lines, 1):
                if line_number < first_line:
                    continue
                if required and required not in line:
                    continue
                matched_literal = [probe for probe in probes if probe in line]
                matched_lexical: list[str] = []
                lexical_score = 0.0
                if lexical_terms:
                    line_lower = line.casefold()
                    for term in lexical_terms:
                        weight = _lexical_term_score(term, line_lower)
                        if weight > 0:
                            matched_lexical.append(term)
                            lexical_score += weight * _term_weight(term)
                if not matched_literal and not matched_lexical:
                    if required:
                        matched_literal = [required]
                    else:
                        continue
                matched_all = list(dict.fromkeys(
                    matched_literal + matched_lexical))
                role = _code_role_for_line(
                    entry.path, line, matched_all, required)
                line_text = strip_line_ending(line)[:_CONTENT_MATCH_LINE_CHARS]
                if lexical_terms:
                    if matched_literal:
                        line_score = _content_match_score(
                            matched_literal, line, required) * 2.0
                        if lexical_score:
                            line_score += lexical_score
                    else:
                        line_score = lexical_score * 2.0
                else:
                    base_matched = (matched_literal if matched_literal
                                    else matched_lexical)
                    line_score = (_content_match_score(
                        base_matched, line, required)
                        if base_matched else 0.0)
                result.matches.append(_ContentMatch(
                    path=entry.path, line=line_number, material=role,
                    probes=tuple(matched_all),
                    score=float(line_score),
                    line_text=line_text))
                file_had_match = True
                for token in matched_all:
                    file_terms.add(token)
                file_hits += len(matched_all)
                if matched_literal:
                    file_literal_hits += 1
                if role == MATERIAL_IMPLEMENTATION:
                    file_defs += 1
                delivered_chars += len(line_text)
                if delivered_chars >= _CONTENT_MATCH_DELIVERY_CHARS:
                    result.next_index = index
                    result.resume_path = entry.path
                    result.resume_line = line_number + 1
                    complete, reason = False, "delivery_chunk"
                    stopped = True
                    break
            if use_file_ranking and file_match_start < len(result.matches):
                file_score = (path_term_hits * 12.0
                              + file_literal_hits * 30.0
                              + len(file_terms) * 5.0
                              + min(file_hits, 25) * 0.5
                              + file_defs * 1.5)
                for match in result.matches[file_match_start:]:
                    match.file_score = float(file_score)
            if stopped:
                if file_had_match:
                    result.texts[entry.path] = (source_file, decoded)
                break
            if file_had_match:
                result.texts[entry.path] = (source_file, decoded)
            index += 1
            resume_path, resume_line = "", 0
        result.bytes_scanned = scanned_bytes
        result.complete = bool(complete and not stopped)
        if result.complete and result.truncated_tree:
            result.complete = False
            reason = reason or "tree_truncated"
        gaps = (int(result.skipped.get("oversized", 0))
                + int(result.skipped.get("missing", 0))
                + int(result.skipped.get("read_errors", 0)))
        if gaps and result.complete:
            # Часть перечисленных файлов физически не прочитана: это не
            # достоверное отсутствие совпадения, а честный неполный результат.
            result.complete = False
            reason = reason or "read_gaps"
        result.reason = reason or ("no_content_match"
                                   if not result.matches else "")
        if result.complete:
            result.next_index = len(order)
        elif not stopped:
            result.next_index = index
        if result.reason == "tree_truncated" and not result.next_index < len(order):
            # Дерево физически усечено провайдером: продолжения нет, но это
            # честно помечено в результате.
            result.next_index = len(order)
        return result

    async def _traceback_search(self, state: "_RunState", info, *,
                                listing: TreeListing, commit: str,
                                fragment: dict, path_hint: str, parsed,
                                cursor: dict | None) -> "_ContentSearchResult":
        """Поиск multi-line traceback-фрагмента как непрерывного блока строк.

        Одиночный generic-token (`x.py`, имя функции) НЕ подтверждает
        фрагмент: результат обязан остаться non-confirming. Блок сравнивается
        после безопасной нормализации (`\\r`, trailing whitespace); ведущие
        отступы исходника сохраняются. Найденный диапазон/число строк входят
        в payload; исходный файл — в `texts` для точного среза.
        """
        result = _ContentSearchResult()
        result.traceback = {
            "detected": True,
            "fragment_verified": False,
            "code_line_count": int(fragment.get("code_line_count") or 0),
            "expected_path": str(fragment.get("expected_path") or ""),
            "matched_line_count": 0,
            "matched_range": [],
            "expected_path_match": False,
            "reason": "",
        }
        code_lines = list(fragment.get("code_lines") or [])
        if len(code_lines) < 2:
            result.complete = True
            result.reason = "traceback_fragment_not_multiline"
            result.traceback["reason"] = result.reason
            result.candidate_paths = [entry.path for entry, _material
                                      in _search_scan_order(
                                          listing, query="", symbol="",
                                          path=path_hint,
                                          language=getattr(info, "language", ""))]
            return result
        expected_path = str(fragment.get("expected_path") or "")
        order = _search_scan_order(listing, query="", symbol="",
                                   path=path_hint,
                                   language=getattr(info, "language", ""))
        if expected_path:
            # Подсказка из `File "..."` используется ТОЛЬКО для порядка обхода.
            expected = expected_path.replace("\\", "/").lstrip("./")
            expected_name = expected.rsplit("/", 1)[-1]
            order.sort(key=lambda item: (
                0 if (item[0].path == expected
                      or item[0].path.endswith("/" + expected)
                      or item[0].path.rsplit("/", 1)[-1] == expected_name)
                else 1,
                item[0].path))
        if parsed is not None and parsed.kind == KIND_DIRECTORY and parsed.path:
            prefix = parsed.path.rstrip("/") + "/"
            scoped = [item for item in order
                      if item[0].path.startswith(prefix)]
            if scoped:
                order = scoped
        result.candidate_paths = [entry.path for entry, _material in order]
        state.files_considered = len(order)
        result.truncated_tree = bool(listing.truncated)
        start_index = 0
        if cursor is not None:
            start_index = max(0, int(cursor.get("scan_index") or 0))
        budget = content_scan_budget_bytes()
        result.budget_bytes = int(budget)
        index = start_index
        scanned_bytes = 0
        complete = True
        reason = ""
        while index < len(order):
            entry, _material = order[index]
            if self._exhausted(state):
                complete, reason = False, "budget"
                break
            if scanned_bytes >= budget:
                complete, reason = False, "scan_budget"
                break
            try:
                source_file = await self._read_search_file(
                    state, info, commit, entry)
            except SourceFetchError as exc:
                if exc.code in (ERR_SOURCE_MISSING, ERR_UNSUPPORTED_KIND,
                                ERR_EMPTY_CONTENT) \
                        or exc.code in _SEARCH_SIZE_CODES:
                    if (exc.code in _SEARCH_SIZE_CODES
                            or str(exc.detail or "") == "file_too_large"):
                        result.skipped["oversized"] = (
                            int(result.skipped.get("oversized", 0)) + 1)
                    elif exc.code == ERR_SOURCE_MISSING:
                        result.skipped["missing"] = (
                            int(result.skipped.get("missing", 0)) + 1)
                    else:
                        result.skipped["unreadable"] = (
                            int(result.skipped.get("unreadable", 0)) + 1)
                    index += 1
                    continue
                result.error = exc
                complete, reason = False, exc.code
                break
            if source_file is None or not source_file.data:
                result.skipped["missing" if source_file is None else "empty"] = (
                    int(result.skipped.get(
                        "missing" if source_file is None else "empty", 0)) + 1)
                index += 1
                continue
            scanned_bytes += len(source_file.data)
            state.files_read += 1
            result.files_scanned += 1
            decoded = decode_source_bytes(source_file.data)
            if not decoded.ok:
                result.skipped["not_text"] = (
                    int(result.skipped.get("not_text", 0)) + 1)
                index += 1
                continue
            source_lines = [_normalize_fragment_line(line)
                            for line in split_lines(decoded.text)]
            matched_range = _find_contiguous_block(source_lines, code_lines)
            if matched_range is not None:
                start, end = matched_range
                first_line = source_lines[start - 1] if start > 0 else ""
                role = _code_role_for_line(entry.path, first_line,
                                           [first_line], "")
                block_text = "\n".join(
                    source_lines[start - 1:end])[:_CONTENT_MATCH_DELIVERY_CHARS]
                result.matches.append(_ContentMatch(
                    path=entry.path, line=int(start), material=role,
                    probes=tuple(code_lines),
                    score=float(100 + len(code_lines)), line_text=block_text,
                    line_end=int(end), matched_line_count=len(code_lines)))
                result.texts[entry.path] = (source_file, decoded)
                result.traceback.update({
                    "fragment_verified": True,
                    "matched_line_count": len(code_lines),
                    "matched_range": [int(start), int(end)],
                    "expected_path_match": bool(
                        expected_path and _traceback_path_matches(
                            entry.path, expected_path)),
                    "reason": "traceback_fragment_confirmed",
                })
                complete = True
                reason = "traceback_fragment_confirmed"
                result.next_index = len(order)
                break
            # Диагностика non-confirming совпадений: отдельные строки блока
            # присутствуют, но непрерывного блока нет. В `matches` они НЕ
            # попадают и фрагмент не подтверждают.
            matched_lines = [number for number, line in enumerate(
                source_lines, 1) if line in code_lines]
            if matched_lines:
                result.partial_matches.append({
                    "path": entry.path,
                    "matched_lines": len(matched_lines),
                    "code_lines": len(code_lines),
                    "lines": matched_lines[:20],
                    "confirmed": False,
                })
            index += 1
        result.bytes_scanned = scanned_bytes
        result.complete = bool(complete)
        if not result.matches and result.complete and result.truncated_tree:
            result.complete = False
            reason = reason or "tree_truncated"
        gaps = (int(result.skipped.get("oversized", 0))
                + int(result.skipped.get("missing", 0)))
        if gaps and not result.matches and result.complete:
            result.complete = False
            reason = reason or "read_gaps"
        result.reason = reason or (
            "traceback_fragment_not_confirmed" if not result.matches else "")
        if not result.matches and result.traceback is not None:
            result.traceback["reason"] = result.reason
        if not result.matches and (
                result.complete or result.reason == "tree_truncated"):
            result.next_index = len(order)
        elif not result.matches:
            result.next_index = index
        return result

    async def _read_search_file(self, state: "_RunState", info, commit: str,
                                entry: TreeEntry):
        """Одно чтение для поиска: bounded retry только для временных отказов."""
        attempt = 0
        while True:
            try:
                return await state.provider.read_file(
                    info.full_name, commit, entry.path, blob_sha=entry.sha,
                    **self._service_read_hints(state.provider))
            except SourceFetchError as exc:
                if (attempt < _CONTENT_READ_RETRIES and exc.retryable
                        and exc.code not in (ERR_RATE_LIMIT, ERR_AUTH_FAILED)):
                    attempt += 1
                    continue
                raise

    def _content_search_payload(self, state: "_RunState", info, *,
                                commit: str, result: "_ContentSearchResult",
                                query: str, symbol: str) -> dict:
        """Структурированный результат поиска с provenance и continuation."""
        base: dict = {
            "repo": info.full_name,
            "commit": commit,
            "query": str(query or state.query or "")[:500],
            "content_search": result.as_metadata(),
            "candidate_paths_total": len(result.candidate_paths),
        }
        ordered = result.ordered()
        if result.error is not None and not ordered:
            outcome = _outcome_for_error_code(result.error.code)
            if (state.requested_commit
                    and result.error.detail in ("commit_not_available",
                                                "local_revision_mismatch")):
                outcome = OUTCOME_REVISION_MISMATCH
            payload = self._payload(
                state,
                STATUS_UNSUPPORTED if outcome == OUTCOME_UNSUPPORTED
                else STATUS_ERROR,
                outcome=outcome, error=result.error.code,
                reason=result.reason or result.error.code,
                error_detail=result.error.to_payload(), **base)
            payload["not_checked"]["reason"] = (
                payload["not_checked"].get("reason")
                or result.reason or result.error.code)
            if result.traceback is not None:
                payload["traceback"] = dict(result.traceback)
            payload["continuation"] = _continuation_payload(
                kind="content_search", remaining=True, cursor="",
                reason=payload["not_checked"]["reason"],
                progress_id=state.progress_id)
            return payload
        if result.traceback is not None:
            if (result.traceback.get("fragment_verified")
                    and result.matches):
                return self._traceback_confirmed_payload(
                    state, info, commit=commit, result=result, base=base,
                    query=query)
            return self._traceback_unconfirmed_payload(
                state, info, commit=commit, result=result, base=base,
                query=query, symbol=symbol)
        if ordered:
            provider_name = self._provider_name(state)
            local = self._local_verification(state)
            bytes_verified = bool(
                provider_name == PROVIDER_GITHUB
                or _local_bytes_verified(local, commit))
            payload: dict | None = None
            primary = ordered[0]
            for candidate in ordered:
                pair = result.texts.get(candidate.path)
                if not pair:
                    continue
                source_file, decoded = pair
                built = self._read_payload(
                    state, info=info, commit=commit, path=candidate.path,
                    source_file=source_file, decoded=decoded, symbol=symbol,
                    symbol_line=candidate.line, stage=STAGE_LOCATOR,
                    ref_kind=_ref_kind(state.requested_ref))
                if built.get("status") == STATUS_OK:
                    payload, primary = built, candidate
                    break
            if payload is not None:
                payload.update(base)
                payload["matches"] = result.matches_payload(
                    verified=bytes_verified, repo=info.full_name,
                    commit=commit, local=provider_name == PROVIDER_LOCAL)
                payload["match_count"] = len(result.matches)
                payload["match_material"] = primary.material
                payload["match_line"] = primary.line
                payload["ranked_materials"] = result.material_counts()
                if result.error is not None:
                    payload["error"] = result.error.code
                    payload["error_detail"] = result.error.to_payload()
                    payload["reason"] = result.reason or result.error.code
                    payload["outcome"] = OUTCOME_PARTIAL
                    payload["partial"] = True
                    payload["continuation"] = _continuation_payload(
                        kind="content_search", remaining=True, cursor="",
                        reason=payload["reason"],
                        progress_id=state.progress_id)
                elif not result.complete:
                    payload["outcome"] = OUTCOME_PARTIAL
                    payload["partial"] = True
                    payload["continuation"] = self._scan_continuation(
                        state, info, commit, result, query=query,
                        symbol=symbol)
                _emit_stage(STAGE_LOCATOR, "success",
                            extra={"network_calls": self._request_calls(state),
                                   "files_read": state.files_read,
                                   "verified": bool(payload.get("verified")),
                                   "match_count": len(result.matches)})
                return payload
        if not result.complete:
            payload = self._payload(
                state, STATUS_PARTIAL, outcome=OUTCOME_PARTIAL,
                reason=result.reason or "search_incomplete", **base)
            payload["not_checked"]["reason"] = (
                result.reason or "search_incomplete")
            payload["continuation"] = self._scan_continuation(
                state, info, commit, result, query=query, symbol=symbol)
            return payload
        state.not_checked_reason = state.not_checked_reason or "no_content_match"
        payload = self._payload(
            state, STATUS_NOT_FOUND, outcome=OUTCOME_NOT_FOUND,
            reason="no_content_match", **base)
        payload["not_checked"]["reason"] = "no_content_match"
        _emit_stage(STAGE_LOCATOR, "success",
                    extra={"network_calls": self._request_calls(state),
                           "files_read": state.files_read, "verified": False,
                           "match_count": 0})
        return payload

    def _traceback_confirmed_payload(self, state: "_RunState", info, *,
                                     commit: str,
                                     result: "_ContentSearchResult",
                                     base: dict, query: str) -> dict:
        """Payload подтверждённого непрерывного traceback-блока."""
        match = result.ordered()[0]
        pair = result.texts.get(match.path)
        if not pair:
            return self._traceback_unconfirmed_payload(
                state, info, commit=commit, result=result, base=base,
                query=query, symbol="")
        source_file, decoded = pair
        old_start, old_end = state.line_start, state.line_end
        state.line_start = int(match.line)
        state.line_end = int(match.line_end or match.line)
        try:
            payload = self._read_payload(
                state, info=info, commit=commit, path=match.path,
                source_file=source_file, decoded=decoded, symbol="",
                symbol_line=int(match.line), stage=STAGE_LOCATOR,
                ref_kind=_ref_kind(state.requested_ref))
        finally:
            state.line_start, state.line_end = old_start, old_end
        payload.update(base)
        provider_name = self._provider_name(state)
        local = self._local_verification(state)
        bytes_verified = bool(
            provider_name == PROVIDER_GITHUB
            or _local_bytes_verified(local, commit))
        payload["traceback"] = dict(result.traceback or {})
        payload["traceback"]["fragment_verified"] = True
        payload["matched_line_count"] = int(match.matched_line_count or 1)
        payload["matches"] = result.matches_payload(
            verified=bytes_verified, repo=info.full_name, commit=commit,
            local=provider_name == PROVIDER_LOCAL)
        payload["match_count"] = 1
        payload["match_material"] = match.material
        payload["match_line"] = int(match.line)
        payload["ranked_materials"] = result.material_counts()
        delivered_end = int((payload.get("line_range") or [0, 0])[-1])
        if delivered_end >= int(match.line_end or match.line):
            # Запрошен именно этот непрерывный блок; строки после него — не
            # «недоданный остаток» фрагмента. Полная доставка блока = ok.
            payload["truncation"] = {
                "truncated": False, "why": "",
                "effective_limit": int(state.budget_chars or 0),
                "limit_source": "traceback_fragment",
                "retrievable_remainder_lines": 0,
            }
            payload["outcome"] = OUTCOME_OK
            payload["partial"] = False
            payload["continuation"] = {}
        elif payload.get("outcome") != OUTCOME_PARTIAL:
            payload["outcome"] = OUTCOME_PARTIAL
            payload["partial"] = True
        _emit_stage(STAGE_LOCATOR, "success",
                    extra={"network_calls": self._request_calls(state),
                           "files_read": state.files_read,
                           "verified": bool(payload.get("verified")),
                           "traceback_fragment": True,
                           "match_count": 1})
        return payload

    def _traceback_unconfirmed_payload(self, state: "_RunState", info, *,
                                       commit: str,
                                       result: "_ContentSearchResult",
                                       base: dict, query: str,
                                       symbol: str) -> dict:
        """Честный non-confirming результат для traceback-фрагмента.

        Одиночные строки/token могут присутствовать, но без непрерывного
        блока фрагмент НЕ подтверждён: top-level `verified=false`, нет
        `path`/`match_line`, outcome `partial` с конкретной причиной.
        """
        reason = (result.reason or "traceback_fragment_not_confirmed")
        payload = self._payload(
            state, STATUS_PARTIAL, outcome=OUTCOME_PARTIAL,
            reason=reason, verified=False, **base)
        traceback = dict(result.traceback or {})
        traceback["fragment_verified"] = False
        traceback["matched_line_count"] = 0
        traceback["matched_range"] = []
        traceback["reason"] = reason
        traceback["partial_matches"] = list(result.partial_matches)
        payload["traceback"] = traceback
        payload["matches"] = []
        payload["match_count"] = 0
        payload["matched_line_count"] = 0
        payload["not_checked"]["reason"] = reason
        if not result.complete:
            payload["continuation"] = self._scan_continuation(
                state, info, commit, result, query=query, symbol=symbol)
        else:
            payload["continuation"] = _continuation_payload(
                kind="content_search", remaining=False, cursor="",
                reason=reason, progress_id=state.progress_id)
        _emit_stage(STAGE_LOCATOR, "skipped",
                    reason_code=_REASON_FOR_CODE[ERR_NO_RESULTS],
                    extra={"network_calls": self._request_calls(state),
                           "files_read": state.files_read,
                           "traceback_fragment": False,
                           "partial_matches": len(result.partial_matches)})
        return payload

    def _scan_continuation(self, state: "_RunState", info, commit: str,
                           result: "_ContentSearchResult", *,
                           query: str, symbol: str) -> dict:
        """Opaque cursor продолжения поиска (тот же identity/ревизия)."""
        if not result.complete and result.next_index < len(result.candidate_paths):
            raw_resume = str(result.resume_path or "")
            resume_path = _sanitize_diagnostic_text(raw_resume)
            if raw_resume and resume_path != raw_resume:
                # Путь с секретным значением не кодируется в opaque cursor:
                # продолжение честно недоступно вместо утечки в аргументах.
                return _continuation_payload(
                    kind="content_search", remaining=True,
                    reason="source_reference_redacted",
                    progress_id=state.progress_id)
            token = _cursor_encode({
                "v": 1, "kind": "content_search",
                "progress_id": state.progress_id,
                "repo": info.full_name, "commit": commit,
                "provider": self._provider_name(state),
                "query": str(query or state.query or "")[:500],
                "symbol": str(symbol or ""),
                "search_terms": list(state.search_terms),
                "scan_index": int(result.next_index),
                "resume_path": resume_path,
                "resume_line": int(result.resume_line or 0),
            })
            return _continuation_payload(
                kind="content_search", cursor=token, remaining=True,
                reason=result.reason or "search_incomplete",
                next_arguments={
                    "repo": info.full_name, "ref": commit,
                    "query": str(query or state.query or ""),
                    "symbol": str(symbol or ""),
                    **({"search_terms": list(state.search_terms)}
                       if state.search_terms else {}),
                    "cursor": token},
                progress_id=state.progress_id)
        return _continuation_payload(
            kind="content_search", cursor="", remaining=False,
            reason=result.reason or "tree_truncated",
            progress_id=state.progress_id)

    # -- follow-up: релевантная цепочка без потолка количества -----------
    async def _followup(self, state: "_RunState", *, info, payload: dict,
                        commit: str, symbol: str) -> dict:
        """Обход смежных файлов по РЕЛЕВАНТНОСТИ + честный `not_checked`.

        SXR-C1-01: количество файлов и глубина цепочки больше не ограничены
        заводскими 6/2 (и defaults 3/1): модель читает связанные файлы,
        вызывающие участки и следующие модули, пока они релевантны задаче.
        Остаётся технический предел ОДНОГО ответа — не более одной «порции
        файла» доставленного текста цепочки (и не более запрошенного
        evidence-окна), чтобы вызов не превращался в выгрузку репозитория.
        """
        state.stage = STAGE_FOLLOWUP
        primary_path = str(payload.get("path") or "")
        snippet = str(payload.get("snippet") or "")
        parameter_only = bool(payload.get("parameter_only"))
        identifiers = sibling_identifiers(snippet, exclude=symbol)
        files: list[dict] = [{
            "path": primary_path,
            "verified": bool(payload.get("verified")),
            "line_range": list(payload.get("line_range") or []),
            "verified_url": str(payload.get("verified_url") or ""),
            "snippet_chars": int(payload.get("snippet_chars") or 0),
            "role": "primary",
            "symbol_found": bool(payload.get("symbol_found")),
        }]
        # Потолок глубины — только явная политика оператора (0 = нет).
        depth_left = int(state.limit_depth or 0)
        reason = state.not_checked_reason
        untried: list[str] = []
        # Предел доставленного объёма цепочки в ОДНОМ ответе: одна порция
        # файла или запрошенное окно evidence (что меньше).
        chain_cap = int(state.budget_chars or 0) or max_file_bytes()
        state.chain_chars = 0

        def _finish(incomplete: bool) -> dict:
            payload["files"] = files
            payload["followup_incomplete"] = bool(incomplete)
            payload["not_checked"].update({
                "files_considered": max(state.files_considered, len(files)),
                "files_read": state.files_read,
                "depth_left": depth_left if state.limit_depth else None,
                "reason": reason or "",
                "chain_portion_limit": int(chain_cap),
                "chain_delivered_chars": int(state.chain_chars),
            })
            if untried:
                payload["not_checked"]["untried_paths"] = untried[:5]
            if incomplete:
                payload["outcome"] = OUTCOME_PARTIAL
                payload["partial"] = True
                if not isinstance(payload.get("continuation"), dict) \
                        or not payload["continuation"]:
                    payload["continuation"] = _continuation_payload(
                        kind="followup", remaining=True, cursor="",
                        reason=reason or "followup_incomplete",
                        next_arguments=({"path": untried[0]} if untried else {}),
                        progress_id=state.progress_id)
            return payload

        # Без идентификаторов в теле обходить нечего: это не «не смогли
        # прочитать», а «смежных целей не найдено».
        if not identifiers or (state.limit_depth and depth_left <= 0):
            _emit_stage(STAGE_FOLLOWUP, "skipped",
                        extra={"files_read": state.files_read,
                               "network_calls": self._request_calls(state)})
            if parameter_only and state.limit_depth:
                reason = reason or "depth_limit"
            return _finish(bool(parameter_only))
        if self._exhausted(state):
            reason = "budget"
            _emit_stage(STAGE_FOLLOWUP, "failed",
                        reason_code=_REASON_FOR_CODE[ERR_RATE_LIMIT],
                        extra={"network_calls": self._request_calls(state)})
            return _finish(True)
        # Сбой дерева на этапе follow-up НЕ отменяет уже подтверждённое чтение
        # основного файла: цепочка просто помечается неполной (честный
        # not_checked), а не превращается в ошибку инструмента.
        try:
            listing = await state.provider.list_tree(info.full_name, commit)
        except SourceFetchError:
            listing = None
        if listing is None:
            reason = reason or "tree_unavailable"
            return _finish(True)
        if listing.truncated:
            reason = "tree_truncated"
        ranked = rank_sibling_paths(listing, identifiers, exclude=primary_path,
                                    language=info.language)
        per_file_budget = (max(600, int(state.budget_chars or 0)
                               // max(1, len(ranked)))
                           if state.budget_chars else 0)
        for entry in ranked:
            if state.depth_exhausted(depth_left):
                reason = reason or "depth_limit"
                untried.append(entry.path)
                continue
            if state.files_exhausted():
                reason = reason or "budget"
                untried.append(entry.path)
                continue
            if self._exhausted(state):
                reason = "budget"
                untried.append(entry.path)
                continue
            if state.chain_chars >= chain_cap:
                # Доставлен объём одной порции: продолжение — следующим
                # вызовом с конкретным путём/диапазоном (untried_paths).
                reason = reason or "budget"
                untried.append(entry.path)
                continue
            try:
                source_file = await state.provider.read_file(
                    info.full_name, commit, entry.path, blob_sha=entry.sha,
                    **self._service_read_hints(state.provider))
            except SourceFetchError as exc:
                if exc.code in (ERR_SOURCE_MISSING, ERR_UNSUPPORTED_KIND):
                    continue
                raise
            if source_file is None or not source_file.data:
                continue
            state.files_read += 1
            decoded = decode_source_bytes(source_file.data)
            if not decoded.ok:
                # Бинарь/не-UTF-8 среди смежных файлов — не «код»: файл не
                # добавляется в цепочку (честно, без verified).
                continue
            text = decoded.text
            child_lines = split_lines(text)
            child_symbol = _first_present(identifiers, child_lines)
            symbol_line = locate_symbol_line(child_lines, child_symbol) \
                if child_symbol else 0
            window = build_snippet(text, budget_chars=per_file_budget,
                                   symbol_line=symbol_line)
            child_verified = bool(
                window.text and window.text in text
                and _kind_for_path(entry.path) == KIND_FILE)
            files.append({
                "path": entry.path,
                "verified": child_verified,
                "line_range": [int(window.line_range[0]),
                               int(window.line_range[1])],
                "verified_url": (_verified_url(info.full_name, commit,
                                               entry.path, window.line_range)
                                 if child_verified else ""),
                "snippet": window.text,
                "snippet_chars": len(window.text),
                "symbol": child_symbol,
                "role": "followup",
            })
            state.chain_chars += len(window.text)
            if state.limit_depth:
                depth_left = max(0, depth_left - 1)
        incomplete = bool(untried) or (parameter_only and len(files) <= 1)
        if parameter_only and len(files) <= 1 and not reason:
            # Обход был ОБЯЗАН (§1.2.4), но смежных кандидатов не нашлось:
            # честного «прочитал механизм» не будет.
            reason = "budget" if untried else "not_found"
            incomplete = True
        _emit_stage(STAGE_FOLLOWUP, "success",
                    extra={"files_read": state.files_read,
                           "network_calls": self._request_calls(state),
                           "verified": True})
        return _finish(incomplete)

    # -- сборка payload --------------------------------------------------
    def _page_payload(self, state: "_RunState", *, info, commit: str,
                      path: str, source_file: SourceFile,
                      decoded: "DecodedSource", symbol: str, symbol_line: int,
                      stage: str, ref_kind: str) -> dict:
        """Payload ПОРЦИИ oversized-текста: абсолютные номера строк + продолжение.

        Отличие от `_read_payload`: доставлены только запрошенные строки, и
        `line_range` считается по файлу, а не по декодированному фрагменту.
        `verified` — те же инварианты (реальные байты commit-pinned файла,
        точный срез, `source_kind == "file"`), но подтверждается ровно порция.
        """
        page = dict(source_file.page or {})
        kind = _kind_for_path(path)
        first = int(page.get("line_start") or 0)
        last = int(page.get("line_end") or 0)
        total = int(page.get("total_lines") or 0)
        if page.get("range_empty"):
            state.not_checked_reason = "line_range_beyond_eof"
            return self._payload(state, STATUS_NOT_FOUND, repo=info.full_name,
                                 commit=commit, path=path,
                                 reason="line_range_beyond_eof")
        if not decoded.ok:
            return self._not_source_payload(
                state, info=info, commit=commit, path=path,
                source_file=source_file, reason=decoded.reason, stage=stage)
        text = decoded.text
        page_lines = split_lines(text)
        if not text or not page_lines:
            state.not_checked_reason = "line_range_beyond_eof"
            return self._payload(state, STATUS_NOT_FOUND, repo=info.full_name,
                                 commit=commit, path=path,
                                 reason="line_range_beyond_eof")
        provider_name = self._provider_name(state)
        local = self._local_verification(state)
        verified = bool(kind == KIND_FILE)
        if provider_name == PROVIDER_LOCAL:
            verified = bool(verified and _local_bytes_verified(local, commit))
        if verified and provider_name == PROVIDER_LOCAL:
            verified_url = _local_verified_url(info.full_name, commit, path,
                                               [first, last])
        elif verified:
            verified_url = _verified_url(info.full_name, commit, path,
                                         [first, last])
        else:
            verified_url = ""
        state.last_lines = page_lines
        truncated = bool(page.get("truncated"))
        next_line_start = page.get("next_line_start")
        payload = self._payload(
            state, STATUS_OK,
            verified=verified,
            repo=info.full_name,
            commit=commit,
            path=path,
            source_kind=kind,
            verified_url=verified_url,
            line_range=[first, last],
            snippet=text,
            snippet_chars=len(text),
            file_total_lines=total,
            language=language_for_path(path) or info.language,
            symbol=symbol,
            symbol_found=bool(symbol and symbol_line),
            parameter_only=(is_parameter_only(page_lines, symbol)
                            if symbol else False),
            truncation={
                "truncated": truncated,
                # Причина — физический предел ОДНОЙ порции, не окно evidence.
                "why": "over_portion" if truncated else "",
                "effective_limit": int(page.get("budget_bytes") or 0),
                "limit_source": "file_bytes_page",
                "retrievable_remainder_lines":
                    max(0, total - last) if truncated else 0,
                **({"next_line_start": int(next_line_start)}
                   if next_line_start else {}),
            },
            read_level=("parsed" if (first <= 1 and last >= total)
                        else "selected"))
        payload["provenance"].update({
            "provider": provider_name,
            "endpoint": source_file.endpoint or ENDPOINT_LOCAL,
            "fetched_at": int(time.time()),
            "bytes": len(source_file.data),
            "sha256": hashlib.sha256(source_file.data).hexdigest(),
            "read_level": payload["read_level"],
            # Порция, а не весь файл: границы и объём видимы явно.
            "page": {"line_start": first, "line_end": last,
                     "file_total_lines": total,
                     "portion_bytes": len(source_file.data),
                     "file_bytes": int(source_file.size or 0)},
        })
        if provider_name == PROVIDER_LOCAL:
            _apply_local_provenance(payload, local)
        payload["source_id"] = _source_id(info.full_name, commit, path)
        if truncated and next_line_start:
            payload["outcome"] = OUTCOME_PARTIAL
            payload["partial"] = True
            payload["continuation"] = _continuation_payload(
                kind="file_lines", remaining=True, reason="over_portion",
                next_arguments={"repo": info.full_name,
                                "ref": commit,
                                "path": path,
                                "line_start": int(next_line_start),
                                "follow": False},
                progress_id=state.progress_id)
        _emit_stage(stage, "success",
                    extra={"verified": verified,
                           "files_read": state.files_read,
                           "network_calls": self._request_calls(state),
                           "http": 200, "ref_kind": ref_kind,
                           "line_count": total,
                           "page_lines": last - first + 1,
                           "language": payload["language"],
                           "repo_present": True})
        return payload

    def _read_payload(self, state: "_RunState", *, info, commit: str,
                      path: str, source_file: SourceFile,
                      decoded: "DecodedSource", symbol: str, symbol_line: int,
                      stage: str, ref_kind: str) -> dict:
        """Payload чтения: `verified` — ТОЛЬКО по инварианту V1.

        Заголовок/README/иной вид источника (`source_kind != "file"`)
        доставляет текст честно (`verified=false`), но НЕ подтверждается.
        Содержимое, которое не является текстом исходника (не-UTF-8,
        NUL/служебные байты), не доставляется и не подтверждается: это
        ``unsupported`` с машинной причиной, а не «файла нет»."""
        kind = _kind_for_path(path)
        if not decoded.ok:
            return self._not_source_payload(
                state, info=info, commit=commit, path=path,
                source_file=source_file, reason=decoded.reason, stage=stage)
        text = decoded.text
        lines = split_lines(text)
        window = build_snippet(text, budget_chars=int(state.budget_chars or 0),
                               symbol_line=symbol_line,
                               line_start=state.line_start,
                               line_end=state.line_end)
        # V1.3: `snippet` — ТОЧНАЯ подстрока декодированного текста.
        exact = bool(window.text) and window.text in text
        parameter_only = bool(symbol) and is_parameter_only(lines, symbol)
        provider_name = self._provider_name(state)
        local = self._local_verification(state)
        verified = bool(exact and kind == KIND_FILE and bool(lines))
        if provider_name == PROVIDER_LOCAL:
            # Локальный checkout подтверждает байты только при чистом HEAD:
            # при dirty=true/неизвестном состоянии это не commit-pinned байты.
            verified = bool(verified and _local_bytes_verified(local, commit))
        state.last_lines = lines
        if verified and provider_name == PROVIDER_LOCAL:
            verified_url = _local_verified_url(info.full_name, commit, path,
                                               window.line_range)
        elif verified:
            verified_url = _verified_url(info.full_name, commit, path,
                                         window.line_range)
        else:
            verified_url = ""
        payload = self._payload(
            state, STATUS_OK,
            verified=verified,
            repo=info.full_name,
            commit=commit,
            path=path,
            source_kind=kind,
            verified_url=verified_url,
            line_range=[int(window.line_range[0]), int(window.line_range[1])],
            snippet=window.text,
            snippet_chars=int(window.used_chars),
            file_total_lines=len(lines),
            language=language_for_path(path) or info.language,
            symbol=symbol,
            symbol_found=bool(symbol and symbol_line),
            parameter_only=parameter_only,
            truncation={
                "truncated": bool(window.truncated),
                "why": window.why,
                "effective_limit": int(state.budget_chars or 0),
                "limit_source": "evidence_window",
                "retrievable_remainder_lines":
                    int(window.retrievable_remainder_lines),
                # Явное продолжение страницы: следующий line_start того же
                # файла (SXR-C1-02 «диапазоны/страницы», не all-or-nothing).
                **({"next_line_start": int(window.line_range[1]) + 1}
                   if window.truncated else {}),
            },
            read_level=_read_level(window, len(lines)))
        payload["provenance"].update({
            "provider": provider_name,
            "endpoint": source_file.endpoint or ENDPOINT_CONTENTS,
            "fetched_at": int(time.time()),
            "bytes": len(source_file.data),
            "sha256": hashlib.sha256(source_file.data).hexdigest(),
            "read_level": payload["read_level"],
        })
        if provider_name == PROVIDER_LOCAL:
            _apply_local_provenance(payload, local)
        payload["source_id"] = _source_id(info.full_name, commit, path)
        if window.truncated:
            next_line = int(window.line_range[1]) + 1
            payload["outcome"] = OUTCOME_PARTIAL
            payload["partial"] = True
            payload["continuation"] = _continuation_payload(
                kind="file_lines", remaining=True,
                reason=window.why or "evidence_window",
                next_arguments={"repo": info.full_name,
                                "ref": commit,
                                "path": path, "line_start": next_line,
                                "follow": False},
                progress_id=state.progress_id)
        _emit_stage(stage, "success",
                    extra={"verified": verified,
                           "files_read": state.files_read,
                           "network_calls": self._request_calls(state),
                           "http": 200, "ref_kind": ref_kind,
                           "line_count": len(lines),
                           "path_depth": path.count("/"),
                           "language": payload["language"],
                           "repo_present": True})
        return payload

    def _not_source_payload(self, state: "_RunState", *, info, commit: str,
                            path: str, source_file: SourceFile, reason: str,
                            stage: str) -> dict:
        """Байты получены, но это не текст исходника → честный `unsupported`.

        Отличается от `source_missing` (файла/ветки нет) и от `ok`: бинарь,
        не-UTF-8 содержимое, пустой файл, каталог, symlink/submodule
        называются своими причинами; `verified` всегда False."""
        payload = self._payload(
            state, STATUS_UNSUPPORTED, outcome=OUTCOME_UNSUPPORTED,
            repo=info.full_name, commit=commit, path=path,
            source_kind=(KIND_DIRECTORY if reason == "path_is_directory"
                         else _kind_for_path(path)),
            reason=reason,
            read_level="fetched")
        provider_name = self._provider_name(state)
        local = self._local_verification(state)
        payload["provenance"].update({
            "provider": provider_name,
            "endpoint": source_file.endpoint if source_file is not None
            else "",
            "fetched_at": int(time.time()),
            "bytes": len(source_file.data) if source_file is not None else 0,
            "sha256": (hashlib.sha256(source_file.data).hexdigest()
                       if source_file is not None else ""),
            "read_level": "fetched",
        })
        if provider_name == PROVIDER_LOCAL:
            _apply_local_provenance(payload, local)
        payload["source_id"] = _source_id(info.full_name, commit, path)
        _emit_stage(stage, "skipped",
                    reason_code=_REASON_FOR_CODE[ERR_UNSUPPORTED_KIND],
                    extra={"network_calls": self._request_calls(state),
                           "files_read": state.files_read,
                           "verified": False})
        return payload

    def _payload(self, state: "_RunState", status: str, **overrides) -> dict:
        """Базовая форма Evidence Contract §1.1 (все ключи всегда присутствуют)."""
        provider_name = self._provider_name(state)
        host = "github.com" if provider_name == PROVIDER_GITHUB \
            else PROVIDER_LOCAL
        payload: dict = {
            "status": status,
            "outcome": _outcome_for_status(status),
            "partial": status == STATUS_PARTIAL,
            "operation": state.operation,
            "query": state.query,
            "search_terms": list(state.search_terms),
            "stage": state.stage,
            "verified": False,
            "host": host,
            "provider": provider_name,
            "repo": state.repo,
            "repo_resolution": dict(state.repo_resolution or {}),
            "ref": state.requested_ref,
            "commit": "",
            "path": "",
            "source_kind": KIND_OTHER,
            "verified_url": "",
            "line_range": [],
            "snippet": "",
            "snippet_chars": 0,
            "file_total_lines": 0,
            "language": "",
            "symbol": "",
            "symbol_found": False,
            "parameter_only": False,
            "matches": [],
            "match_count": 0,
            "ranked_materials": {},
            "content_search": {},
            "candidate_paths_total": 0,
            "progress_id": state.progress_id,
            "idempotency_key": "",
            "continuation": {},
            "truncation": {
                "truncated": False, "why": "",
                "effective_limit": int(state.budget_chars or 0),
                "limit_source": "evidence_window",
                "retrievable_remainder_lines": 0,
            },
            "not_checked": {
                "files_considered": state.files_considered,
                "files_read": state.files_read,
                # None = искусственного потолка глубины нет (SXR-C1-01).
                "depth_left": int(state.limit_depth) or None,
                "reason": state.not_checked_reason,
                "applied_limits": state.applied_limits(),
            },
            "followup_incomplete": False,
            "files": [],
            "read_level": "discovered",
            "reused": False,
            "source_id": "",
            "network_calls": self._request_calls(state),
            "latency_ms": 0,
            "provenance": {
                "provider": provider_name,
                "endpoint": "",
                "repo": state.repo,
                "commit": "",
                "operation": state.operation,
                "fetched_at": 0,
                "bytes": 0,
                "sha256": "",
                "read_level": "discovered",
                "network_calls": self._request_calls(state),
            },
        }
        payload.update({key: value for key, value in overrides.items()
                        if value is not None})
        return payload

    def _source_selection(self, state: "_RunState", payload: dict) -> dict:
        """SXR-E6: выбранный источник и причина выбора (без пути хоста)."""
        provider_name = self._provider_name(state)
        repo = str(payload.get("repo") or "")
        revision = str(payload.get("commit") or "")
        local = self._local_verification(state)
        deployed = self._deployed_sha_hint()
        fallback = state.remote_fallback
        manifest_stale = False
        manifest_stale_reason = ""
        if provider_name == PROVIDER_LOCAL:
            record = local or self._local_source or {}
            verification = str(record.get("verification")
                               or LOCAL_VERIFICATION_LOCAL_SNAPSHOT)
            revision_kind = str(record.get("revision_kind")
                                or LOCAL_REVISION_NONE)
            version_verified = bool(record.get("version_verified"))
            note = str(record.get("note") or "")
            root_source = str(record.get("root_source") or "")
            # N7: None означает «состояние манифеста неизвестно» (например,
            # локальный корень недоступен), а не «манифест не устарел».
            observed_stale = record.get("manifest_stale")
            manifest_stale = (observed_stale
                              if isinstance(observed_stale, bool) else None)
            manifest_stale_reason = str(
                record.get("manifest_stale_reason") or "")
        elif self._is_self_repo(repo):
            verification = ("remote_deployed_commit"
                            if deployed and revision == deployed
                            else "remote_ref")
            revision_kind = ("commit" if re.fullmatch(r"[0-9a-f]{40}",
                                                      revision or "")
                             else ("branch" if revision else ""))
            version_verified = bool(deployed and revision == deployed)
            note = ("удалённое чтение по точному deployed commit"
                    if version_verified else
                    "удалённое чтение: локальный источник недоступен, "
                    "версия процесса не подтверждена локально")
            root_source = str((self._local_source or {}).get("root_source") or "")
        else:
            verification = "remote_external"
            revision_kind = ("commit" if re.fullmatch(r"[0-9a-f]{40}",
                                                      revision or "")
                             else ("branch" if revision else ""))
            version_verified = False
            note = ""
            root_source = ""
        return {
            "provider": provider_name,
            "repo": repo,
            "revision": revision,
            "revision_kind": revision_kind,
            "verification": verification,
            "version_verified": version_verified,
            "root_source": root_source,
            "note": note,
            "manifest_stale": manifest_stale,
            "manifest_stale_reason": manifest_stale_reason,
            "fallback": dict(fallback) if fallback else None,
            "exact_remote_commit_available": (
                deployed if (provider_name == PROVIDER_LOCAL
                             and deployed
                             and revision != deployed) else ""),
            # SMART-CORRECTIVE-01 §1: identity выбранного источника и запроса.
            "requested_ref": (state.requested_ref_original
                              or state.requested_ref),
            "requested_commit": state.requested_commit,
            "checkout_sha": (str((local or self._local_source or {}).get(
                "checkout_sha") or "")
                if provider_name == PROVIDER_LOCAL else ""),
            "deployed_sha": deployed or "",
            "identity": {
                "repo": repo,
                "ref": revision,
                "commit": revision,
                "checkout_sha": (str((local or self._local_source or {}).get(
                    "checkout_sha") or "")
                    if provider_name == PROVIDER_LOCAL else ""),
            },
            "selection_reason": (
                f"fallback:{fallback.get('from')}:{fallback.get('reason')}"
                if fallback else verification),
            "outcome": str(payload.get("outcome") or ""),
            "query": str(payload.get("query") or ""),
            "path": str(payload.get("path") or ""),
            "line_range": list(payload.get("line_range") or []),
            "status": str(payload.get("status") or ""),
        }

    def _local_verification(self, state: "_RunState") -> dict:
        """Срез identity локального snapshot (один раз на вызов, §3.1/§3.4)."""
        if state.provider is None or \
                getattr(state.provider, "name", "") != PROVIDER_LOCAL:
            return {}
        if state.local_identity is None:
            reader = getattr(state.provider, "verification", None)
            try:
                record = reader() if callable(reader) else {}
            except Exception:      # pragma: no cover - identity не рвёт чтение
                record = {}
            state.local_identity = record if isinstance(record, dict) else {}
        return state.local_identity

    def _error_payload(self, state: "_RunState",
                       exc: SourceFetchError) -> dict:
        """`status:"error"` (конвейер: ToolResult `error`, §1.1).

        `error` — машинный КОД (строкой), как у существующих инструментов:
        `tool_result._payload_error_code` читает именно его, поэтому правок в
        конвейере не требуется. Полная запись Evidence Contract (code/stage/
        http/retryable/detail) лежит рядом в `error_detail`."""
        payload = self._payload(state, STATUS_ERROR,
                                outcome=_outcome_for_error(exc, state),
                                error=exc.code, reason=exc.code,
                                error_detail=exc.to_payload())
        if state.not_checked_reason:
            payload["not_checked"]["reason"] = state.not_checked_reason
        elif exc.detail:
            payload["not_checked"]["reason"] = exc.code
        _emit_stage(exc.stage, "failed", reason_code=exc.reason_code,
                    extra={"http": exc.http,
                           "network_calls": self._request_calls(state),
                           "retryable": exc.retryable})
        return payload


@dataclass
class _RunState:
    """Состояние ОДНОГО вызова: счётчики наблюдаемости и применяемая политика.

    Живёт ровно один ``run()``: счётчики файлов/глубины/сети начинаются с нуля
    на каждый независимый запрос, поэтому исчерпание предыдущего запроса не
    переносится на следующий (SXR-C1-03).

    ``limit_* == 0`` — искусственного потолка нет (заводское состояние:
    потолки 6/2/16 и defaults 3/1/8 удалены, SXR-C1-01). Положительное
    значение появляется ТОЛЬКО если effective ``flags.budgets_enabled`` ON и
    оператор явно задал ``SOURCE_READ_MAX_FILES/DEPTH/REQUESTS``.
    """

    operation: str = OPERATION_READ
    budget_chars: int = 0
    stage: str = STAGE_DISCOVER
    repo: str = ""
    repo_scope: str = "public"
    provider: Any = None
    local_identity: dict | None = None
    requested_ref: str = ""
    #: Исходный ref запроса (до fallback) — для provenance/source selection.
    requested_ref_original: str = ""
    #: Как модель назвала репозиторий и во что это разрешилось (без догадок).
    repo_resolution: dict = field(default_factory=dict)
    #: 40-hex commit, если запрос требовал точную ревизию (revision_mismatch).
    requested_commit: str = ""
    #: Запрос/кандидат исследования (echo в payload + cursor identity).
    query: str = ""
    #: Модельные поисковые термины для лексического локатора (не словарь тем).
    search_terms: list[str] = field(default_factory=list)
    #: Стабильные идентификаторы прогресса/идемпотентности.
    progress_id: str = ""
    idempotency_key: str = ""
    #: Раскодированный continuation cursor (opaque для модели).
    cursor: dict | None = None
    line_start: int | None = None
    line_end: int | None = None
    files_considered: int = 0
    files_read: int = 0
    not_checked_reason: str = ""
    last_lines: list[str] = field(default_factory=list)
    #: effective budgets predicate и снимок применяемой политики на запрос.
    budget_enforced: bool = False
    limit_files: int = 0
    limit_depth: int = 0
    limit_requests: int = 0
    #: пожизненный счётчик провайдера на входе запроса (per-request дельта).
    network_baseline: int = 0
    #: сколько символов цепочки follow-up уже доставлено в этом запросе.
    chain_chars: int = 0
    #: SXR-E: однократный fallback local → точный deployed commit.
    remote_fallback: dict | None = None

    def files_exhausted(self) -> bool:
        return bool(self.limit_files) and self.files_read >= self.limit_files

    def depth_exhausted(self, depth_left: int) -> bool:
        """``depth_left`` — остаток явной политики; без политики = 0 (нет)."""
        return bool(self.limit_depth) and depth_left <= 0

    def requests_exhausted(self, request_calls: int) -> bool:
        return bool(self.limit_requests) and request_calls >= self.limit_requests

    def applied_limits(self) -> dict:
        """Что реально применялось к запросу (0 = искусственного лимита нет)."""
        return {"files": int(self.limit_files),
                "depth": int(self.limit_depth),
                "requests": int(self.limit_requests),
                "budgets_enforced": bool(self.budget_enforced)}


@dataclass
class _ContentMatch:
    """Одно подтверждённое байтами вхождение в файл ревизии."""

    path: str
    line: int
    material: str
    probes: tuple[str, ...] = ()
    score: float = 0.0
    file_score: float = 0.0
    line_text: str = ""
    line_end: int = 0
    matched_line_count: int = 0


@dataclass
class _ContentSearchResult:
    """Результат порции поиска по содержимому + состояние продолжения."""

    matches: list[_ContentMatch] = field(default_factory=list)
    texts: dict[str, tuple] = field(default_factory=dict)
    probes: tuple[str, ...] = ()
    terms: tuple[str, ...] = ()
    files_scanned: int = 0
    bytes_scanned: int = 0
    budget_bytes: int = 0
    complete: bool = True
    reason: str = ""
    error: SourceFetchError | None = None
    next_index: int = 0
    resume_path: str = ""
    resume_line: int = 0
    skipped: dict = field(default_factory=dict)
    candidate_paths: list[str] = field(default_factory=list)
    truncated_tree: bool = False
    traceback: dict | None = None
    partial_matches: list[dict] = field(default_factory=list)

    @property
    def has_implementation(self) -> bool:
        return any(match.material in (MATERIAL_IMPLEMENTATION, MATERIAL_CALLER)
                   for match in self.matches)

    def ordered(self) -> list[_ContentMatch]:
        return sorted(
            self.matches,
            key=lambda match: (_MATERIAL_SEARCH_ORDER.get(match.material, 9),
                               -float(match.file_score or 0.0),
                               -float(match.score or 0.0), match.path,
                               match.line))

    def material_counts(self) -> dict:
        counts: dict[str, int] = {}
        for match in self.matches:
            counts[match.material] = counts.get(match.material, 0) + 1
        return counts

    def as_metadata(self) -> dict:
        return {
            "probes": list(self.probes),
            "terms": list(self.terms),
            "files_scanned": int(self.files_scanned),
            "bytes_scanned": int(self.bytes_scanned),
            "scan_budget_bytes": int(self.budget_bytes),
            "complete": bool(self.complete),
            "reason": str(self.reason or ""),
            "skipped": dict(self.skipped),
            "tree_truncated": bool(self.truncated_tree),
            "candidates_total": len(self.candidate_paths),
            "traceback": dict(self.traceback) if self.traceback else None,
            "partial_matches": list(self.partial_matches),
            "error": ({"code": self.error.code,
                       "detail": self.error.detail,
                       "retryable": bool(self.error.retryable)}
                      if self.error is not None else None),
        }

    def matches_payload(self, *, verified: bool, repo: str, commit: str,
                        local: bool) -> list[dict]:
        """Ссылки на совпадения; маскировка секретов — на выходе payload'а.

        Здесь остаётся ровно один факт поиска на каждое совпадение (счётчики
        ``match_count``/``ranked_materials`` считаются по тому же списку), а
        маскировку значения и снятие подтверждения выполняет
        ``_sanitize_diagnostic_egress`` — без расхождения чисел и списка.
        """
        payload: list[dict] = []
        for match in self.ordered():
            line_end = int(match.line_end or match.line)
            line_range = [int(match.line), line_end]
            url = ""
            if verified:
                url = (_local_verified_url(repo, commit, match.path, line_range)
                       if local else
                       _verified_url(repo, commit, match.path, line_range))
            payload.append({
                "path": match.path,
                "line": int(match.line),
                "line_end": line_end,
                "line_range": line_range,
                "material": match.material,
                "probes": list(match.probes),
                "score": round(float(match.score or 0.0)
                               + float(match.file_score or 0.0), 3),
                "line_text": match.line_text,
                "matched_line_count": int(match.matched_line_count or 1),
                "verified": bool(verified),
                "verified_url": url,
                "source_id": _source_id(repo, commit, match.path),
            })
        return payload


# ── поиск по содержимому: пробы, классы материала, cursor ────────────────────

_QUOTED_PROBE_RE = re.compile(r"[\"'`]([^\"'`\n]{3,200})[\"'`]")
_DOTTED_PROBE_RE = re.compile(
    r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+")
#: Traceback-фрагмент: заголовок/кадр/исключение — только маркеры, не пробы.
_TRACEBACK_HEADER_RE = re.compile(
    r"^\s*Traceback \(most recent call last\):\s*$")
_TRACEBACK_FILE_RE = re.compile(
    r'^\s*File\s+"([^"]+)"(?:,\s*line\s+\d+)?(?:,\s*in\s+.*)?\s*$')
_TRACEBACK_EXC_RE = re.compile(
    r"^\s*[A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception|Warning|Interrupt|"
    r"Exit|StopIteration):(?:\s|$)")
_TRACEBACK_NOTE_RE = re.compile(
    r"^\s*(?:During handling of the above exception|"
    r"The above exception was the direct cause)")


def _normalize_fragment_line(line: str) -> str:
    """Безопасная нормализация строки фрагмента: только ``\\r`` и хвост."""
    return strip_line_ending(str(line or "")).rstrip()


def _traceback_fragment(text: str) -> dict | None:
    """Разобрать multi-line traceback-фрагмент без generic-token матчинга.

    Возвращает ``{"code_lines": [...], "expected_path": ..., ...}`` только
    если фрагмент действительно похож на traceback и содержит >=2 строки
    исходного кода. Строки кода нормализуются только по ``\\r`` и trailing
    whitespace; ведущие отступы сохраняются (это часть исходника).
    """
    raw = str(text or "")
    if "\n" not in raw and "\r" not in raw:
        return None
    lines = [_normalize_fragment_line(line)
             for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    if len(lines) < 2:
        return None
    has_traceback_marker = False
    expected_path = ""
    code_lines: list[str] = []
    for line in lines:
        if _TRACEBACK_HEADER_RE.match(line) or _TRACEBACK_NOTE_RE.match(line):
            has_traceback_marker = True
            continue
        file_match = _TRACEBACK_FILE_RE.match(line)
        if file_match:
            has_traceback_marker = True
            expected_path = str(file_match.group(1) or "").strip()
            continue
        if (_TRACEBACK_EXC_RE.match(line)
                and not line[:1].isspace()):
            continue
        if line.strip():
            code_lines.append(line)
    if not has_traceback_marker or not code_lines:
        return None
    return {
        "code_lines": code_lines,
        "code_line_count": len(code_lines),
        "expected_path": expected_path,
        "raw_line_count": len(lines),
    }


def _find_contiguous_block(source_lines: list[str],
                           block_lines: list[str]) -> tuple[int, int] | None:
    """1-based диапазон первого непрерывного блока или None."""
    size = len(block_lines)
    if size < 2 or len(source_lines) < size:
        return None
    for index in range(0, len(source_lines) - size + 1):
        if all(source_lines[index + offset] == block_lines[offset]
               for offset in range(size)):
            return index + 1, index + size
    return None


def _traceback_path_matches(path: str, expected: str) -> bool:
    """Совпадает ли путь файла с подсказкой `File "..."` (только диагностика)."""
    wanted = str(expected or "").replace("\\", "/").lstrip("./")
    text = str(path or "").replace("\\", "/").lstrip("./")
    if not wanted or not text:
        return False
    return (text == wanted or text.endswith("/" + wanted)
            or text.rsplit("/", 1)[-1] == wanted.rsplit("/", 1)[-1])


#: Отказы политики/прав: никогда не обходятся remote-поиском.
_PERMISSION_CODES = frozenset({
    "auth_failed", "path_denied", "destination_blocked",
    "metadata_endpoint_blocked", "scheme_not_allowed", "credentials_in_url",
    "redirect_blocked",
})
#: Физический размер файла/порции: файл пропускается с явным счётчиком
#: `oversized`, а не выдаётся за отсутствие совпадения.
_SEARCH_SIZE_CODES = frozenset({
    "too_many_bytes", "decompressed_too_large", "file_too_large",
})


def _is_strong_literal_token(token: str) -> bool:
    """Синтаксически «кодовый» токен, а не обычное слово фразы.

    Точными пробами остаются символы, quoted/dotted-идентификаторы и
    токены с программной формой (``_``, цифры, CamelCase, аббревиатуры).
    Обычные слова естественного запроса идут в лексический поиск со
    стеммингом и регистронезависимым сравнением.
    """
    text = str(token or "")
    if len(text) < 3:
        return False
    if "_" in text or any(ch.isdigit() for ch in text):
        return True
    if len(text) >= 4 and text.isupper():
        return True
    if any(ch.isupper() for ch in text[1:]):
        return True
    return False


def _search_probes(query: str, symbol: str, context_query: str) -> list[str]:
    """Литеральные пробы запроса: exact strings/symbols/ids/keys/traceback.

    Это не таблица команд и не keyword-роутинг: из формулировки извлекаются
    только реальные литералы (кавычки, dotted identifiers, кодовые
    идентификаторы, raw-фрагмент без пробелов). Обычные слова естественной
    фразы не превращаются в точные литералы — их ищет лексический локатор
    (`_natural_search_terms`). Направление исследования по-прежнему выбирает
    модель через ``query``/``symbol``/``search_terms``.
    """
    out: list[str] = []

    def add(value) -> None:
        text = str(value or "").strip()
        if len(text) < 3 or "\n" in text or "\r" in text:
            return
        if text not in out:
            out.append(text)

    add(symbol)
    raw_query = str(query or "")
    dotted: list[str] = []
    for match in _QUOTED_PROBE_RE.finditer(raw_query):
        add(match.group(1))
    for match in _DOTTED_PROBE_RE.finditer(raw_query):
        add(match.group(0))
        dotted.append(match.group(0))
    for match in _IDENTIFIER_RE.finditer(raw_query):
        token = match.group(0)
        if len(token) >= 4 or "_" in token:
            if _is_strong_literal_token(token):
                add(token)
    raw = raw_query.strip()
    if raw and len(raw) <= 200 and not re.search(r"\s", raw):
        # Точная строка/ключ/событие/traceback-фрагмент/кодовый токен без
        # пробелов. Обычное слово естественного языка (в т.ч. одиночное
        # русское «память») идёт в лексический поиск со стеммингом, а не
        # становится регистрозависимым точным литералом.
        _plain_natural_word = bool(
            re.fullmatch(r"[A-Za-zА-Яа-яЁё]+", raw)
            and not _is_strong_literal_token(raw))
        if not _plain_natural_word:
            add(raw)
    ctx = str(context_query or "")
    if ctx and ctx != raw_query:
        for match in _DOTTED_PROBE_RE.finditer(ctx):
            add(match.group(0))
            dotted.append(match.group(0))
        for match in _IDENTIFIER_RE.finditer(ctx):
            token = match.group(0)
            if len(token) >= 4 or "_" in token:
                if _is_strong_literal_token(token):
                    add(token)
    # Dotted-идентификатор (`watchdog.jobs`) — уже точная проба: его отдельные
    # компоненты (`watchdog`, `jobs`) не добавляются как самостоятельные, иначе
    # результат заполняется случайными упоминаниями общих слов.
    if dotted:
        strong = {item for item in dotted if item in out}
        out = [item for item in out
               if item == str(symbol or "").strip()
               or item in strong
               or (item not in strong
                   and not any(item != probe and item in probe
                               for probe in strong))]
    return out


#: Служебные/вопросительные/мета-слова естественного запроса. Это
#: формальная фильтрация шума для лексического поиска (не таблица намерений
#: и не словарь предметных фраз): предметные термины запроса сохраняются,
#: а вопросительные слова/обращения/«посмотри в коде» не забивают выдачу.
_RETRIEVAL_STOPWORDS = frozenset({
    # Russian function/question/meta forms
    "это", "этот", "эта", "эти", "этого", "этому", "этим", "этих",
    "того", "том", "тем", "как", "какой", "какая", "какое", "какие",
    "каких", "каком", "каким", "что", "чего", "чем", "чтобы",
    "когда", "тогда", "где", "куда", "откуда", "почему", "зачем",
    "бот", "бота", "боту", "ботом", "боте", "боты",
    "свои", "свой", "своя", "своё", "свое", "своего", "своей", "своём",
    "своем", "своих", "своим", "своими",
    "код", "кода", "коду", "кодом", "коде", "коды", "кодов",
    "посмотри", "посмотрите", "посмотреть", "смотри", "глянь",
    "проверь", "проверить", "расскажи", "расскажите", "рассказать",
    "скажи", "скажите", "объясни", "объясните", "объяснить",
    "опиши", "описать", "покажи", "показать", "коротко", "кратко",
    "подробно", "пожалуйста", "устроен", "устроена", "устроено",
    "устроены", "устроить", "устройство", "работает", "работают",
    "работа", "работы", "работе", "работу", "работать", "механизм",
    "механизма", "механизме", "механизмы", "реализация", "реализации",
    "функция", "функции", "функцию", "метод", "метода", "методы",
    "класс", "класса", "модуль", "модуля",
    # English function/question/meta forms
    "how", "does", "do", "did", "is", "are", "was", "were", "be",
    "been", "being", "what", "which", "who", "whom", "whose", "where",
    "when", "why", "can", "could", "should", "would", "will", "shall",
    "may", "might", "must", "the", "a", "an", "and", "or", "but", "if",
    "then", "than", "this", "that", "these", "those", "in", "on", "at",
    "to", "from", "by", "with", "of", "for", "about", "into", "over",
    "under", "you", "your", "yours", "yourself", "own", "self", "bot",
    "code", "source", "sources", "repository", "repo", "tell", "explain",
    "describe", "show", "find", "please", "short", "briefly", "work",
    "works", "working", "worked", "implemented", "implementation",
    "mechanism", "function", "functions", "method", "methods", "class",
    "classes", "module", "modules", "used", "uses", "use", "using",
    "system", "process",
})
_RETRIEVAL_STOPWORD_STEMS = frozenset(
    stem_word(word) for word in _RETRIEVAL_STOPWORDS)


def _is_retrieval_stopword(word: str) -> bool:
    text = str(word or "").strip().casefold()
    if not text:
        return True
    if text in _RETRIEVAL_STOPWORDS:
        return True
    return stem_word(text) in _RETRIEVAL_STOPWORD_STEMS


def _normalize_search_terms(raw) -> list[str]:
    """Нормализовать модельный аргумент ``search_terms`` (без потерь смысла)."""
    if raw is None:
        return []
    if isinstance(raw, str):
        items = [raw]
    elif isinstance(raw, (list, tuple)):
        items = list(raw)
    else:
        return []
    out: list[str] = []
    for item in items:
        if not isinstance(item, str):
            continue
        text = _sanitize_diagnostic_text(item).strip()
        if not text:
            continue
        if len(text) > 200:
            text = text[:200]
        lowered = text.casefold()
        if lowered not in out:
            out.append(lowered)
    return out


def _natural_search_terms(query: str, context_query: str,
                          search_terms) -> tuple[list[str], set[str]]:
    """Лексические термины естественного запроса + модельные ``search_terms``.

    Возвращает ``(terms, explicit_terms)``. Термины — только слова/короткие
    ключи, выбранные моделью (``query``/``search_terms``); здесь нет
    предметных словарей или маршрутизации по фразам. Стемминг/токенизация —
    существующий канон ``content_terms``/``stem_word``.
    """
    explicit_raw = _normalize_search_terms(search_terms)
    explicit: set[str] = set()
    terms: list[str] = []

    def add(term: str, *, is_explicit: bool = False) -> None:
        word = str(term or "").strip().casefold()
        if not word:
            return
        if len(word) < 2 and not re.search(r"[0-9a-z]", word):
            return
        if _is_retrieval_stopword(word):
            return
        if is_explicit:
            explicit.add(word)
        if word not in terms:
            terms.append(word)

    for raw in explicit_raw:
        # Идентификатор с "_"/"."/"/" сохраняется как цельная точная форма;
        # разбиваются только фраза/список и hyphen-составные части, иначе
        # save_smart_message превращался бы в шумные save/smart/message.
        if not any(ch.isspace() for ch in raw):
            add(raw, is_explicit=True)
        pieces = re.split(r"[\s,;]+", raw)
        if any("-" in piece for piece in pieces):
            expanded: list[str] = []
            for piece in pieces:
                expanded.extend(re.split(r"-+", piece))
            pieces = expanded
        for piece in pieces:
            piece = piece.strip()
            if piece and piece != raw:
                add(piece, is_explicit=True)

    query_text = " ".join(
        part for part in (str(query or "").strip(),
                          str(context_query or "").strip())
        if part)
    if not query_text:
        return terms, explicit
    try:
        from services.search_aggregator import content_terms
        words = content_terms(query_text, limit=None)
    except Exception:      # pragma: no cover - защитная ветка
        words = re.findall(r"[0-9a-zа-яё]+", query_text.casefold())
    for word in words:
        add(str(word), is_explicit=False)
    return terms, explicit


def _term_stem_variants(term: str) -> list[str]:
    """Основы термина (один-два шага существующего stem_word).

    Русские словоформы могут требовать снятия двух окончаний
    («памятью» → «память» → «памят»); это формальная морфология, не словарь.
    """
    text = str(term or "").strip().casefold()
    if not text:
        return []
    out: list[str] = []
    current = text
    for _ in range(3):
        if current and current not in out:
            out.append(current)
        stemmed = stem_word(current)
        if not stemmed or stemmed == current:
            break
        current = stemmed
    return out


def _probe_lexical_variants(probe: str) -> list[str]:
    """Лексические варианты точного литерала для регистронезависимого поиска.

    Точный литерал остаётся приоритетной пробой, но не должен отключать
    лексический поиск: ``SQLite`` также ищется как ``sqlite``, а CamelCase
    ``MemoryStore`` — как ``memorystore`` и компоненты ``memory``/``store``.
    Это формальная токенизация формы токена, а не словарь предметов.
    """
    text = str(probe or "").strip()
    if not text:
        return []
    out = [text.casefold()]
    parts = re.split(r"(?<=[a-z0-9])(?=[A-Z])", text)
    if len(parts) > 1:
        for part in parts:
            low = part.casefold().strip("_-./")
            if len(low) >= 3 and low not in out:
                out.append(low)
    return out


def _lexical_term_score(term: str, line_lower: str) -> float:
    """Регистронезависимое совпадение термина: точное слово/стем."""
    text = str(term or "").strip().casefold()
    if not text or not line_lower:
        return 0.0
    if text in line_lower:
        return 2.0 if len(text) >= 3 else 1.5
    for variant in _term_stem_variants(text)[1:]:
        if len(variant) >= 3 and variant in line_lower:
            return 1.0
    return 0.0


def _path_parts(path: str) -> list[str]:
    return [part.casefold() for part in
            str(path or "").replace("\\", "/").strip("/").split("/") if part]


def _material_for_path(path: str) -> str:
    """Класс материала по структуре пути (без словаря известных модулей)."""
    parts = _path_parts(path)
    if not parts:
        return MATERIAL_OTHER
    name = parts[-1]
    ext = ("." + name.rsplit(".", 1)[-1]) if "." in name else ""
    dirs = parts[:-1]
    if (any(part in {"test", "tests", "spec", "specs", "__tests__"}
            for part in dirs)
            or name.startswith("test_")
            or name.endswith(("_test.py", "_test.go", ".test.js", ".spec.js",
                              ".test.ts", ".spec.ts", ".test.tsx"))):
        return MATERIAL_TESTS
    if any(part in {"plans", "plan", "roadmap"} for part in dirs):
        return MATERIAL_PLANS
    if (any(part in {"migration", "migrations", "migrate"}
            for part in dirs)
            or name.startswith(("migrate_", "migration_"))):
        return MATERIAL_MIGRATION
    if (any(part in {"deploy", "deployment", "deployments", ".github",
                     "ci", ".gitlab-ci"} for part in dirs)
            or name.startswith("deploy_")
            or name in {"dockerfile", "makefile", "jenkinsfile", "procfile"}):
        return MATERIAL_DEPLOY_SCRIPT
    if (any(part in {"docs", "doc", "documentation"} for part in dirs)
            or ext in {".md", ".rst", ".txt"}):
        return MATERIAL_DOCUMENTATION
    if ext in _SOURCE_EXTS:
        return MATERIAL_IMPLEMENTATION
    return MATERIAL_OTHER


def _is_searchable_path(path: str) -> bool:
    """Текстовый материал, который стоит проверять по содержимому."""
    parts = _path_parts(path)
    if not parts:
        return False
    if any(part in _LOCAL_TREE_SKIP_DIRS for part in parts[:-1]):
        return False
    name = parts[-1]
    if name in _SEARCHABLE_FILENAMES or name.startswith("dockerfile"):
        return True
    ext = ("." + name.rsplit(".", 1)[-1]) if "." in name else ""
    return ext in _SEARCHABLE_TEXT_EXTS


def _is_comment_line(line: str) -> bool:
    stripped = str(line or "").strip()
    return bool(stripped) and stripped.startswith(
        ("#", "//", "/*", "*", "--", '"""', "'''"))


def _looks_like_definition(line: str, token: str) -> bool:
    """Синтаксическая форма определения символа/ключа (не словарь имён)."""
    text = str(line or "").strip()
    token = str(token or "").strip()
    if not text or not token:
        return False
    esc = re.escape(token)
    patterns = (
        rf"^(?:async\s+)?def\s+{esc}\b",
        rf"^class\s+{esc}\b",
        rf"^(?:const|let|var|static|final|public|private|protected|export|"
        rf"readonly)\s+.*\b{esc}\b",
        rf"^{esc}\s*(?::[^=]+)?=",
        rf"^{esc}\s*:",
        rf"^[\"']{esc}[\"']\s*:",
        rf"^[\"']{esc}[\"']\s*=",
        rf"^@?{esc}\s*\(",
        rf"^\s*{esc}\s*=",
    )
    return any(re.match(pattern, text) for pattern in patterns)


def _code_role_for_line(path: str, line: str, probes: list[str],
                        required: str) -> str:
    """implementation | caller | tests | docs | plans | migration | deploy |
    mention — по пути и синтаксической форме строки."""
    material = _material_for_path(path)
    if material != MATERIAL_IMPLEMENTATION:
        return material
    if _is_comment_line(line):
        return MATERIAL_MENTION
    tokens = list(probes)
    if required and required not in tokens:
        tokens.append(required)
    for token in tokens:
        if _looks_like_definition(line, token):
            return MATERIAL_IMPLEMENTATION
    stripped = str(line or "").strip()
    if (re.match(r"^(?:from\s+\S+\s+)?import\s+", stripped)
            or re.match(r"^(?:const|let|var)\s+.*=\s*require\(", stripped)
            or re.match(r"^use\s+", stripped)):
        return MATERIAL_CALLER
    if any(f"{token}(" in stripped for token in tokens
           if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", token or "")):
        return MATERIAL_CALLER
    if any((f'"{token}"' in line or f"'{token}'" in line)
           for token in tokens):
        # Literal event/key/error id, реально использованный в production-коде.
        return MATERIAL_IMPLEMENTATION
    return MATERIAL_CALLER


def _content_match_score(matched: list[str], line: str, required: str) -> float:
    score = float(len(matched))
    for probe in matched:
        if "." in probe or "_" in probe:
            score += 2.0
        if "(" in probe or "->" in probe:
            score += 1.0
    if required and required in line:
        score += 2.0
    return score


def _search_scan_order(listing: TreeListing, *, query: str, symbol: str,
                       path: str, language: str, terms=None) -> list[tuple]:
    """Детерминированный порядок сканирования: код раньше проверок/прозы.

    Внутри класса используется существующий ``rank_paths`` (подсказка, а не
    потолок полноты: в отличие от прежнего ``ranked[:3]``, проверяются все
    подходящие текстовые файлы ревизии).
    """
    ranked = rank_paths(listing, query=query, symbol=symbol,
                        path=path, language=language, terms=terms)
    rank_pos = {entry.path: index for index, entry in enumerate(ranked)}
    order: list[tuple] = []
    for entry in listing.entries:
        if entry.kind not in ("blob", ""):
            continue
        if not _is_searchable_path(entry.path):
            continue
        if path_is_denied(entry.path):
            # Denylist — не «нет файла» и не повод для remote-обхода.
            continue
        material = _material_for_path(entry.path)
        order.append((_MATERIAL_SEARCH_ORDER.get(material, 9),
                      rank_pos.get(entry.path, 10 ** 9),
                      entry.path, entry, material))
    order.sort(key=lambda item: (item[0], item[1], item[2]))
    return [(item[3], item[4]) for item in order]


def _cursor_encode(payload: dict) -> str:
    """Opaque cursor: JSON + digest, без секретов и путей хоста."""
    data = dict(payload or {})
    raw = json.dumps(data, ensure_ascii=True, sort_keys=True,
                     separators=(",", ":"))
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    packed = json.dumps({"d": digest, "p": data}, ensure_ascii=True,
                        sort_keys=True, separators=(",", ":"))
    return base64.urlsafe_b64encode(packed.encode("utf-8")).decode(
        "ascii").rstrip("=")


def _cursor_decode(token) -> dict | None:
    """Проверка целостности/формы cursor; пусто → None."""
    text = str(token or "").strip()
    if not text:
        return None
    try:
        padded = text + "=" * (-len(text) % 4)
        packed = base64.urlsafe_b64decode(padded.encode("ascii"))
        obj = json.loads(packed.decode("utf-8"))
        data = obj.get("p") if isinstance(obj, dict) else None
        digest = str(obj.get("d") or "") if isinstance(obj, dict) else ""
        if not isinstance(data, dict):
            return None
        raw = json.dumps(data, ensure_ascii=True, sort_keys=True,
                         separators=(",", ":"))
        expected = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        if digest != expected or int(data.get("v") or 0) != 1:
            return None
        return data
    except Exception:
        return None


def _continuation_payload(*, kind: str, cursor: str = "", remaining: bool,
                          reason: str = "",
                          next_arguments: dict | None = None,
                          progress_id: str = "") -> dict:
    return {
        "kind": str(kind or ""),
        "cursor": str(cursor or ""),
        "remaining": bool(remaining),
        "reason": str(reason or "")[:80],
        "next_arguments": dict(next_arguments or {}),
        "progress_id": str(progress_id or ""),
    }


def _progress_id(operation: str, repo, ref, path, query, symbol,
                 search_terms=None) -> str:
    terms = ",".join(str(item or "") for item in (search_terms or ()))
    raw = "|".join(str(item or "") for item in
                   (operation, repo, ref, path, query, symbol, terms))
    return "srp_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _idempotency_key(payload: dict) -> str:
    """Стабильный ключ ЭТОЙ порции результата (одинаковый вызов → тот же key)."""
    basis = {
        key: payload.get(key) for key in
        ("operation", "provider", "repo", "ref", "commit", "path", "symbol",
         "line_range", "query", "search_terms", "outcome", "progress_id",
         "reused")
    }
    continuation = payload.get("continuation")
    basis["cursor"] = (continuation.get("cursor")
                       if isinstance(continuation, dict) else "")
    raw = json.dumps(basis, ensure_ascii=True, sort_keys=True, default=str)
    return "sri_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _outcome_for_status(status: str) -> str:
    text = str(status or "").strip().lower()
    return {
        STATUS_OK: OUTCOME_OK,
        STATUS_AMBIGUOUS: OUTCOME_AMBIGUOUS,
        STATUS_NOT_FOUND: OUTCOME_NOT_FOUND,
        STATUS_UNSUPPORTED: OUTCOME_UNSUPPORTED,
        STATUS_PARTIAL: OUTCOME_PARTIAL,
        STATUS_ERROR: OUTCOME_SEARCH_FAILED,
    }.get(text, OUTCOME_SEARCH_FAILED)


def _outcome_for_error(exc: SourceFetchError, state: "_RunState") -> str:
    detail = str(exc.detail or "")
    code = str(exc.code or "")
    if code == ERR_REVISION_MISMATCH:
        return OUTCOME_REVISION_MISMATCH
    if state.requested_commit and detail in (
            "commit_not_available", "commit_mismatch",
            "local_revision_mismatch", "requested_commit_unavailable"):
        return OUTCOME_REVISION_MISMATCH
    if detail in ("deployed_revision_unknown", "root_missing", "no_revision",
                  "tree_unavailable"):
        return OUTCOME_SOURCE_UNAVAILABLE
    if code in _PERMISSION_CODES or code == ERR_DISABLED:
        return OUTCOME_PERMISSION_DENIED
    if code in (ERR_RATE_LIMIT, ERR_TIMEOUT):
        return OUTCOME_PROVIDER_LIMIT
    if code in (ERR_PROVIDER_UNAVAILABLE, ERR_PROVIDER_UNCONFIGURED):
        return OUTCOME_SOURCE_UNAVAILABLE
    if code in (ERR_SOURCE_MISSING, ERR_NO_RESULTS):
        return OUTCOME_NOT_FOUND
    if code in (ERR_UNSUPPORTED_KIND, ERR_EMPTY_CONTENT):
        return OUTCOME_UNSUPPORTED
    return OUTCOME_SEARCH_FAILED


def _outcome_for_error_code(code: str) -> str:
    text = str(code or "")
    if text == ERR_REVISION_MISMATCH:
        return OUTCOME_REVISION_MISMATCH
    if text in _PERMISSION_CODES or text == ERR_DISABLED:
        return OUTCOME_PERMISSION_DENIED
    if text in (ERR_RATE_LIMIT, ERR_TIMEOUT):
        return OUTCOME_PROVIDER_LIMIT
    if text in (ERR_PROVIDER_UNAVAILABLE, ERR_PROVIDER_UNCONFIGURED):
        return OUTCOME_SOURCE_UNAVAILABLE
    if text in (ERR_SOURCE_MISSING, ERR_NO_RESULTS):
        return OUTCOME_NOT_FOUND
    if text in (ERR_UNSUPPORTED_KIND, ERR_EMPTY_CONTENT):
        return OUTCOME_UNSUPPORTED
    return OUTCOME_SEARCH_FAILED


# ── ранжирование (только реальные сигналы, без словарей имён) ──────────────

def _term_tokens(text: str) -> list[str]:
    """Токены запроса (существующий канон контентных терминов)."""
    try:
        from services.search_aggregator import content_terms
        terms = sorted(content_terms(str(text or "")))
        if terms:
            return terms
    except Exception:      # pragma: no cover - защитная ветка
        pass
    return [token.lower() for token in _IDENTIFIER_RE.findall(str(text or ""))]


def _score_repo(info: RepoInfo, tokens: list[str], wanted_lang: str,
                *, explicit: bool) -> float:
    """Балл кандидата — только сигналы ответа API и самого запроса (§3)."""
    score = 100.0 if explicit else 0.0
    haystack = f"{info.full_name} {info.description}".lower()
    overlap = sum(1 for token in tokens if token and token in haystack)
    score += min(25.0, overlap * 5.0)
    if wanted_lang and info.language.lower() == wanted_lang:
        score += 10.0
    try:
        import math
        score += min(15.0, math.log10(max(1, int(info.stars or 0))) * 5.0)
    except Exception:      # pragma: no cover - защитная ветка
        pass
    return round(score, 3)


def _ambiguous(top: dict, runner_up: dict) -> bool:
    """Неоднозначность: разные репозитории и разрыв меньше 25% балла."""
    if top["repo"].full_name.lower() == runner_up["repo"].full_name.lower():
        return False
    best = float(top["score"] or 0.0)
    second = float(runner_up["score"] or 0.0)
    if best <= 0:
        return False
    return (best - second) / best < 0.25


def rank_paths(listing: TreeListing, *, query: str, symbol: str, path: str,
               language: str, terms=None) -> list[TreeEntry]:
    """Локатор: пути дерева по стему/сегментам/расширению (§3, без словарей)."""
    tokens = set(_term_tokens(f"{query} {symbol}"))
    for term in (terms or ()):
        for variant in _term_stem_variants(str(term or "")):
            if len(variant) >= 3:
                tokens.add(variant)
    stem = str(symbol or "").strip().lower()
    wanted_path = str(path or "").strip().lower()
    wanted_lang = str(language or "").strip().lower()
    ranked: list[tuple[float, TreeEntry]] = []
    for entry in listing.entries:
        if entry.kind not in ("blob", ""):
            continue
        lowered = entry.path.lower()
        name = lowered.rsplit("/", 1)[-1]
        name_stem = name.rsplit(".", 1)[0]
        ext = name[name.rfind("."):] if "." in name else ""
        if ext not in _SOURCE_EXTS:
            continue
        score = 0.0
        if wanted_path and lowered == wanted_path:
            score += 100.0
        if stem:
            if name_stem == stem:
                score += 60.0
            elif stem in name_stem:
                score += 40.0
        if tokens:
            score += 6.0 * sum(1 for token in tokens if token in lowered)
        if ext and wanted_lang and _LANGUAGE_BY_EXT.get(ext, "") == wanted_lang:
            score += 10.0
        if any(part in lowered.split("/")[:-1]
               for part in ("test", "tests", "docs", "doc", "example",
                            "examples", "samples")):
            score -= 25.0
        if _README_RE.match(name):
            score -= 40.0
        if score <= 0:
            continue
        ranked.append((score, entry))
    ranked.sort(key=lambda item: (-item[0], item[1].path))
    return [entry for _score, entry in ranked]


def rank_sibling_paths(listing: TreeListing, identifiers: list[str], *,
                       exclude: str, language: str) -> list[TreeEntry]:
    """Смежные файлы: стем пути совпадает с идентификатором из тела (§4)."""
    wanted = {str(item).strip().lower() for item in identifiers
              if str(item or "").strip()}
    skip = str(exclude or "").strip()
    wanted_lang = str(language or "").strip().lower()
    ranked: list[tuple[float, TreeEntry]] = []
    for entry in listing.entries:
        if entry.kind not in ("blob", ""):
            continue
        if skip and entry.path == skip:
            continue
        name = entry.path.rsplit("/", 1)[-1]
        lowered = name.lower()
        ext = lowered[lowered.rfind("."):] if "." in lowered else ""
        if ext not in _SOURCE_EXTS:
            continue
        stem = lowered.rsplit(".", 1)[0]
        if stem not in wanted:
            continue
        score = 50.0
        if wanted_lang and _LANGUAGE_BY_EXT.get(ext, "") == wanted_lang:
            score += 10.0
        score -= 3.0 * entry.path.count("/")
        ranked.append((score, entry))
    ranked.sort(key=lambda item: (-item[0], item[1].path))
    return [entry for _score, entry in ranked]


def _first_present(identifiers, lines: list[str]) -> str:
    for candidate in identifiers:
        if locate_symbol_line(lines, candidate):
            return candidate
    return ""


def _ref_kind(ref: str) -> str:
    """Вид ref для наблюдаемости: commit (40 hex) | branch/tag."""
    text = str(ref or "").strip()
    if re.fullmatch(r"[0-9a-fA-F]{40}", text):
        return "commit"
    return "branch"


def _read_level(window: SnippetWindow, total_lines: int) -> str:
    """Уровень чтения (словарь `source_reuse`): фрагмент → `selected`."""
    if not window.text:
        return "discovered"
    if window.line_range[0] <= 1 and window.line_range[1] >= total_lines:
        return "parsed"
    return "selected"


def _local_bytes_verified(local: dict, commit: str) -> bool:
    """Локальные байты commit-pinned: чистый checkout того же коммита.

    Нереканонические revision-токены (выложенные файлы деплоя/процесса) НЕ
    дают commit binding: такие байты не подтверждаются как эта ревизия.
    Несовпадающий с deployed checkout тоже не является production proof
    (owner §E3).
    """
    if not isinstance(local, dict) or not local:
        return False
    if local.get("dirty") is not False:
        return False
    revision_kind = str(local.get("revision_kind")
                        or LOCAL_REVISION_CHECKOUT)
    if revision_kind != LOCAL_REVISION_CHECKOUT:
        return False
    checkout = str(local.get("checkout_sha") or "")
    if checkout != str(commit or ""):
        return False
    deployed = str(local.get("deployed_sha") or "")
    if deployed and deployed != checkout:
        return False
    return True


def _local_source_note(local: dict) -> str:
    """Человекочитаемая пометка источника (§3.4 + SXR-E3), без путей хоста."""
    verification = str(local.get("local_source_verification") or "unknown")
    source_verification = str(local.get("verification") or "")
    sha = str(local.get("checkout_sha") or "")
    dirty = local.get("dirty")
    revision_kind = str(local.get("revision_kind") or "")
    if revision_kind in (LOCAL_REVISION_DEPLOYED_FILES, LOCAL_REVISION_FILES):
        prefix = "локальные файлы работающей версии (без Git-истории)"
    else:
        prefix = f"локальная копия {sha}" if sha else "локальная копия"
    if verification == "verified_deployed":
        return f"{prefix}: подтверждённая ревизия"
    if source_verification == LOCAL_VERIFICATION_VERIFIED_RUNNING:
        return (f"{prefix}: live-факты подтверждают работающий checkout "
                "(процесс после HEAD, чистое дерево, совпадающая версия); "
                "deployed-манифест устарел или неизвестен, deployed SHA не "
                "подтверждён")
    if dirty is True:
        return (f"{prefix}: рабочее дерево изменено; тождество исполняемой "
                "ревизии не подтверждено")
    if dirty is False:
        return f"{prefix}: тождество исполняемой ревизии не подтверждено"
    return (f"{prefix}: состояние рабочего дерева не определено; тождество "
            "исполняемой ревизии не подтверждено")


def _apply_local_provenance(payload: dict, local: dict) -> None:
    """Аддитивные поля локального источника (payload + provenance)."""
    verification = str(local.get("local_source_verification") or "unknown")
    payload["local_source_verification"] = verification
    payload["local_source_note"] = _local_source_note(local)
    payload["provenance"].update({
        "local_source_verification": verification,
        "checkout_sha": local.get("checkout_sha"),
        "dirty": local.get("dirty"),
        # SXR-E3/E6: различать deployed/checkout/runtime и вид revision.
        "deployed_sha": local.get("deployed_sha"),
        "revision_kind": local.get("revision_kind"),
        "source_verification": local.get("verification"),
        "version_verified": bool(local.get("version_verified")),
        "root_source": local.get("root_source"),
        "runtime_version": local.get("runtime_version"),
    })


def _local_verified_url(repo: str, commit: str, path: str,
                        line_range) -> str:
    """Repo-relative commit-pinned ссылка локального чтения (§3.2).

    Форма контракта: ``repo://adminbot@<sha>/services/x.py#L10-L20`` — имя
    репозитория без owner (owner остаётся в поле ``repo``), без путей хоста.
    """
    if not repo or not commit or not path:
        return ""
    name = str(repo).rstrip("/").rsplit("/", 1)[-1]
    base = f"repo://{name}@{commit}/{path}"
    try:
        start, end = int(line_range[0]), int(line_range[1])
    except (TypeError, ValueError, IndexError):
        return base
    return f"{base}#L{start}-L{end}" if start > 0 and end >= start else base


def _verified_url(repo: str, commit: str, path: str, line_range) -> str:
    """Commit-pinned ссылка (никогда не изменяемая ветка) — V1.4."""
    if not repo or not commit or not path:
        return ""
    base = f"{HTML_BASE}/{repo}/blob/{commit}/{path}"
    try:
        start, end = int(line_range[0]), int(line_range[1])
    except (TypeError, ValueError, IndexError):
        return base
    return f"{base}#L{start}-L{end}" if start > 0 and end >= start else base


def _source_id(repo: str, commit: str, path: str) -> str:
    raw = f"{repo}|{commit}|{path}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:12]


__all__ = [
    "STATUSES", "STAGES", "OPERATIONS", "SUPPORTED_HOSTS",
    "STATUS_OK", "STATUS_AMBIGUOUS", "STATUS_NOT_FOUND", "STATUS_UNSUPPORTED",
    "STATUS_PARTIAL", "STATUS_ERROR",
    "OUTCOMES", "OUTCOME_OK", "OUTCOME_AMBIGUOUS", "OUTCOME_NOT_FOUND",
    "OUTCOME_SEARCH_FAILED", "OUTCOME_PARTIAL",
    "OUTCOME_SOURCE_UNAVAILABLE", "OUTCOME_PERMISSION_DENIED",
    "OUTCOME_PROVIDER_LIMIT", "OUTCOME_REVISION_MISMATCH",
    "OUTCOME_UNSUPPORTED",
    "MATERIALS", "MATERIAL_IMPLEMENTATION", "MATERIAL_CALLER",
    "MATERIAL_TESTS", "MATERIAL_DOCUMENTATION", "MATERIAL_PLANS",
    "MATERIAL_MIGRATION", "MATERIAL_DEPLOY_SCRIPT", "MATERIAL_MENTION",
    "MATERIAL_OTHER",
    "PROVIDER_GITHUB", "PROVIDER_LOCAL", "PROVIDERS",
    "REPO_ORIGIN_SETTING_KEY", "DEFAULT_REPO_ORIGIN", "SourceFetchError",
    "RepoInfo", "TreeEntry", "TreeListing", "SourceFile", "ParsedSourceUrl",
    "SourceProvider", "GitHubProvider", "LocalSnapshotProvider",
    "SourceReader", "parse_source_url", "parse_repo_spec", "rank_paths",
    "rank_sibling_paths", "build_snippet", "sibling_identifiers",
    "is_parameter_only", "locate_symbol_line", "language_for_path",
    "decode_file_text", "split_lines", "source_read_enabled", "max_files",
    "max_depth", "max_requests", "max_file_bytes", "github_token",
    "decode_source_bytes", "DecodedSource", "local_snapshot_root",
    "normalize_repo_origin", "configured_repo_origin",
    "resolve_self_repo_identity",
    "build_local_provider", "line_spans", "strip_line_ending",
    "resolve_local_source", "runtime_application_root",
    "LOCAL_ROOT_CONFIGURED", "LOCAL_ROOT_RUNTIME", "LOCAL_ROOT_NONE",
    "LOCAL_VERIFICATIONS", "LOCAL_USABLE_VERIFICATIONS",
    "LOCAL_VERIFICATION_VERIFIED_RUNNING",
    "LOCAL_VERIFICATION_VERIFIED_SNAPSHOT",
    "LOCAL_VERIFICATION_DEPLOYED_FILES",
    "LOCAL_VERIFICATION_RUNNING_UNVERIFIED",
    "LOCAL_VERIFICATION_LOCAL_SNAPSHOT",
    "LOCAL_VERIFICATION_ORIGIN_MISMATCH",
    "LOCAL_VERIFICATION_UNAVAILABLE",
    "LOCAL_REVISION_CHECKOUT", "LOCAL_REVISION_DEPLOYED_FILES",
    "LOCAL_REVISION_FILES", "LOCAL_REVISION_NONE",
    "ERR_EMPTY_CONTENT", "ERR_PATH_DENIED", "ERR_REVISION_MISMATCH",
    "content_scan_budget_bytes",
]
