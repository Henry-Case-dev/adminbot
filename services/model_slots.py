"""ASAP-3.1 (round 1028, ADR-1028-3 D5, spec Q10/раздел 5) — Model Slots
registry: backend отдаёт готовую структуру активных text-model slots
(§18/§25 shape). Frontend НЕ вычисляет slots по хардкод-списку моделей (§13).

Состав первого релиза — spec Q10 (binding):
   * ``answers`` / ``service`` — role-based text model chains;
   * ``direct.primary``  — legacy budget/capacity view of the main model;
  * ``direct.fallback`` — fallback-пара Direct (если настроена; иначе слот
    не показывается);
  * ``summary.l1`` / ``summary.l2`` — слоты §82 (наследование от primary
    показывается компактной строкой, не дубликат);
  * ``summary.legacy``  — глобальная основная пара, ТОЛЬКО когда активен
    Legacy fallback контур (``flags.summary_legacy_fallback_enabled``);
  * ``intel.background`` — глобальная основная пара (dream/ностальгия/
    анти-клише worker-генерация), одной строкой;
  * ``intel.reflection`` — пара ``generate_worker('reflection')``, если
    отличима от основной.
  * decision/react выполняются моделью ``direct.primary`` — отдельный слот
    НЕ создаётся; image/STT/embeddings — вне text-context matrix (§13).

Один model id может быть в нескольких slots с разными auto budgets (§13).
Никогда не бросает (fail-open): ошибка одного слота → слот пропускается с
warning-полем; R17 — наружу только числа/enum/имена моделей (без ключей).
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from dataclasses import dataclass, replace

from config.settings import settings
from services import hot_config as hot
from services import auto_budget as auto
from services import model_capacity as capacity
from services import provider_routing as _routing
from services.secret_mask import secret_tail

logger = logging.getLogger(__name__)

@dataclass(frozen=True)
class TextModelProfile:
    """Атомарный text-профиль: адрес, модель и credential одного провайдера.

    Capability metadata travels with the candidate from the point where it was
    resolved (slot/role/task/connection/inheritance) instead of being lost
    when only ``base_url``/``model`` are passed to the transport/probe.
    """

    name: str
    base_url: str
    model: str
    api_key: str
    source: str = "configured"
    purpose: str = "chat"
    role: str = ""
    task_id: str = ""
    inherited_from: str | None = None
    connection_id: str = ""
    slot: str = ""
    evidence: str = ""

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.model and self.api_key)

    @property
    def identity(self) -> tuple[str, str, str]:
        return (self.base_url.rstrip("/"), self.model, self.api_key)


def _profile(name: str, base_url, model, api_key, *, source="configured",
             purpose="chat", role="", task_id="", inherited_from=None,
             connection_id="", slot="", evidence=""):
    """Собрать только целостный профиль; частичное заполнение не активируется."""
    return TextModelProfile(name=name, base_url=str(base_url or "").strip(),
                            model=str(model or "").strip(),
                            api_key=str(api_key or "").strip(),
                            source=source, purpose=purpose, role=role,
                            task_id=task_id, inherited_from=inherited_from,
                            connection_id=connection_id, slot=slot,
                            evidence=evidence)


def _profile_view(profile: TextModelProfile, *, inherited_from=None) -> dict:
    return {
        "name": profile.name,
        "provider": capacity.detect_provider_class(profile.base_url),
        "model": profile.model,
        "base_url": profile.base_url,
        "configured": profile.configured,
        "source": profile.source,
        "inherited_from": inherited_from,
        "purpose": profile.purpose,
        "connection_id": profile.connection_id,
    }


# ── MODEL-ROUTING-UX-01 / MR-COMPLETE-03: reusable text connections ─────────
# Arbitrary, owner-created text connections that any task can reference as
# ``connection:<id>``. One JSON registry holds non-secret metadata; every
# secret lives under the existing protected ``keys.*`` setting category so
# generic config/debug paths keep masking it. Only the routing endpoints
# return ``has_key`` / ``key_last4`` — the key itself is never serialised.
_TEXT_CONNECTIONS_KEY = "models.text_connections"
_CONNECTION_SECRET_PREFIX = "keys.text_connection_"
_CONNECTION_REF_PREFIX = "connection:"
_CONNECTION_NAME_MAX = 120
_CONNECTION_MODEL_MAX = 200
_CONNECTION_URL_MAX = 500
_CONNECTION_KEY_MAX = 4096
_CONNECTION_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_CONNECTION_PROVIDER_MAX = 120


def _valid_provider_label(text: str) -> bool:
    """Пользовательская метка провайдера (произвольное безопасное название)."""
    value = str(text or "").strip()
    if not value or len(value) > _CONNECTION_PROVIDER_MAX:
        return False
    return not any(ch in "\r\n\t" or ord(ch) < 32 or ord(ch) == 127
                   for ch in value)


class ConnectionNotFound(LookupError):
    """Raised when a connection id does not exist in the registry."""


def connection_secret_key(connection_id: str) -> str:
    """Existing ``keys.*`` setting holding one connection's credential."""
    return f"{_CONNECTION_SECRET_PREFIX}{connection_id}_api_key"


def connection_ref(connection_id: str) -> str:
    """Canonical task-assignment token for a reusable connection."""
    return f"{_CONNECTION_REF_PREFIX}{connection_id}"


def is_connection_ref(value) -> bool:
    return str(value or "").strip().startswith(_CONNECTION_REF_PREFIX)


def _connection_records(read) -> list[dict]:
    """Tolerant read of the non-secret connection registry (never raises)."""
    raw = read(_TEXT_CONNECTIONS_KEY)
    data = raw
    if isinstance(raw, str):
        if not raw.strip():
            return []
        try:
            data = json.loads(raw)
        except ValueError:
            logger.warning("invalid text connections payload — ignored")
            return []
    if isinstance(data, dict):
        data = data.get("connections")
    if not isinstance(data, list):
        return []
    records: list[dict] = []
    seen: set[str] = set()
    for item in data:
        if not isinstance(item, dict):
            continue
        cid = str(item.get("id") or "").strip()
        if not cid or cid in seen or not _CONNECTION_ID_RE.fullmatch(cid):
            continue
        seen.add(cid)
        purpose, purpose_source = _routing.normalize_connection_purpose(
            item.get("purpose"))
        provider = str(item.get("provider") or "").strip()
        if provider and not _valid_provider_label(provider):
            provider = ""
        records.append({
            "id": cid,
            "name": str(item.get("name") or "").strip(),
            "base_url": str(item.get("base_url") or "").strip(),
            "model": str(item.get("model") or "").strip(),
            "provider": provider,
            "purpose": purpose,
            "purpose_source": purpose_source,
        })
    return records


def _dump_connection_records(records: list[dict]) -> str:
    clean = []
    for item in records:
        record = {
            "id": item.get("id", ""),
            "name": item.get("name", ""),
            "base_url": item.get("base_url", ""),
            "model": item.get("model", ""),
        }
        if item.get("provider"):
            record["provider"] = str(item.get("provider")).strip()
        purpose = item.get("purpose")
        if purpose is None:
            purpose = _routing._CHAT_CONNECTION_DEFAULT_PURPOSE
        record["purpose"] = purpose
        clean.append(record)
    return (json.dumps(clean, ensure_ascii=False, sort_keys=True)
            if clean else "")


def _connection_profile(record: dict, read) -> TextModelProfile:
    """Real TextModelProfile of one connection (own endpoint/model/credential)."""
    secret = read(connection_secret_key(record["id"]))
    purpose = record.get("purpose") or _routing._CHAT_CONNECTION_DEFAULT_PURPOSE
    purpose_source = record.get("purpose_source") or "legacy_registry"
    return TextModelProfile(
        name=record["name"] or connection_ref(record["id"]),
        base_url=record["base_url"], model=record["model"],
        api_key=secret, source="connection", purpose=purpose,
        connection_id=record["id"],
        slot=connection_ref(record["id"]),
        evidence=f"connection_registry:{purpose_source}")


def _configured_connection_profiles(read) -> dict:
    """Complete chat connections keyed by their ``connection:<id>`` reference."""
    catalog = {}
    for record in _connection_records(read):
        profile = _connection_profile(record, read)
        if profile.configured and profile.purpose == "chat":
            catalog[connection_ref(record["id"])] = profile
    return catalog


def _connection_usage(routes: dict) -> dict:
    """``connection:<id>`` → sorted task ids whose assignment references it."""
    usage: dict[str, list[str]] = {}
    for task_id, assignment in routes.items():
        for slot in ("primary", "reserve"):
            ref = assignment.get(slot)
            if is_connection_ref(ref):
                usage.setdefault(str(ref).strip(), []).append(task_id)
    for ref, task_ids in usage.items():
        usage[ref] = sorted(set(task_ids))
    return usage


def _connection_view(record: dict, read, in_use_by=(), *,
                     secret: str | None = None) -> dict:
    """Credential-free connection view; never includes the key itself."""
    if secret is None:
        secret = read(connection_secret_key(record["id"]))
    return {
        "id": record["id"],
        "name": record["name"],
        "provider": (record.get("provider")
                     or capacity.detect_provider_class(record["base_url"])),
        "model": record["model"],
        "base_url": record["base_url"],
        "purpose": (record.get("purpose")
                    or _routing._CHAT_CONNECTION_DEFAULT_PURPOSE),
        "has_key": bool(secret),
        "key_last4": secret_tail(secret) or "",
        "in_use_by": list(in_use_by),
    }


def collect_text_connections(*, hot_get=None, settings_obj=None) -> list:
    """Credential-free list of reusable connections plus their task usage."""
    read = _make_reader(hot_get, settings_obj)
    usage = _connection_usage(_task_routes(read))
    return [_connection_view(
        record, read,
        [task_id for task_id in usage.get(connection_ref(record["id"]), ())
         if task_id in _TEXT_TASK_BY_ID])
        for record in _connection_records(read)]


# Role ids accepted by the shared-group assignment endpoint. They live in the
# same ``models.text_task_routes`` store (single assignment source) under
# stable non-task keys and are resolved into the shared role chain.
_ROLE_ASSIGNMENT_IDS = frozenset({"answers", "service"})

# MODEL-ROUTING-UX-01: stable UI/legacy block ids → shared role profile slot.
# This is the single alias map used by the probe and any other reader; it does
# not own connection data, it points at the canonical profiles returned by
# ``resolve_text_profiles``. A probe of a role block must see that block's own
# profile even when it is incomplete: runtime may inherit Answers for Service,
# but a probe must never borrow another block's credential. Inheritance stays
# intact in ``resolve_text_profiles`` and ``resolve_task_text_profiles``.
_ROLE_PROFILE_ALIASES = {
    "answers": ("answers", 0),
    "answers.primary": ("answers", 0),
    "direct": ("answers", 0),
    "direct.primary": ("answers", 0),
    "direct_main": ("answers", 0),
    "answers.reserve": ("answers", 1),
    "direct.fallback": ("answers", 1),
    "direct_fallback": ("answers", 1),
    "service": ("service", 0),
    "service.primary": ("service", 0),
    "service_models": ("service", 0),
    "service_primary": ("service", 0),
    "service.reserve": ("service", 1),
    "service_reserve": ("service", 1),
}


def _parse_task_reference(ref: str) -> tuple[str | None, bool]:
    """``direct.writer`` / ``task:direct.writer`` / ``task:<id>:reserve``."""
    if ref in _TEXT_TASK_BY_ID:
        return ref, False
    if not ref.startswith("task:"):
        return None, False
    rest = ref[len("task:"):]
    reserve = False
    if rest.endswith(":reserve"):
        rest, reserve = rest[:-len(":reserve")], True
    elif rest.endswith(":primary"):
        rest = rest[:-len(":primary")]
    if rest in _TEXT_TASK_BY_ID:
        return rest, reserve
    return None, False


def resolve_text_profile_reference(ref, *, hot_get=None, settings_obj=None):
    """Resolve a UI/legacy text reference to its canonical ``TextModelProfile``.

    Supported references (no second configuration source is created):
      * shared-role and existing model-center aliases from
        ``_ROLE_PROFILE_ALIASES`` (answers/service primary and reserve);
      * a real task id (``direct.writer``) or ``task:<id>`` for its effective
        primary; ``task:<id>:reserve`` selects its effective reserve;
      * ``connection:<id>`` for a reusable connection.

    A partially configured profile is returned as-is so callers can report an
    honest ``not_configured``; ``None`` means the reference itself is unknown.
    Credentials are never printed or serialised.
    """
    ref = str(ref or "").strip()
    if not ref:
        return None
    if ref in _ROLE_PROFILE_ALIASES:
        role, index = _ROLE_PROFILE_ALIASES[ref]
        profiles = resolve_text_profiles(hot_get=hot_get,
                                         settings_obj=settings_obj)
        # Return the requested slot even when partial. Do NOT substitute the
        # runtime-inherited Answers profile: a Service probe must not send the
        # Answers credential to a Service endpoint (review F1).
        return profiles[f"{role}_profiles"][index]

    if is_connection_ref(ref):
        connection_id = ref[len(_CONNECTION_REF_PREFIX):]
        if not _CONNECTION_ID_RE.fullmatch(connection_id):
            return None
        read = _make_reader(hot_get, settings_obj)
        for record in _connection_records(read):
            if record["id"] == connection_id:
                return _connection_profile(record, read)
        return TextModelProfile(name=ref, base_url="", model="", api_key="",
                                source="connection")

    task_id, reserve = _parse_task_reference(ref)
    if task_id is not None:
        chain = resolve_task_text_profiles(task_id, hot_get=hot_get,
                                           settings_obj=settings_obj)
        if reserve and len(chain) > 1:
            return chain[1]
        if not reserve and chain:
            return chain[0]
        return TextModelProfile(name=ref, base_url="", model="", api_key="",
                                source="task")
    return None


def _role_assignment_profiles(role_id: str, read,
                              routes: dict | None = None
                              ) -> tuple[TextModelProfile, ...]:
    """Complete connection profiles assigned to a shared role, in order."""
    routes = _task_routes(read) if routes is None else routes
    assignment = routes.get(role_id)
    if not assignment:
        return ()
    catalog = _configured_connection_profiles(read)
    selected = []
    for slot in ("primary", "reserve"):
        ref = str(assignment.get(slot) or "").strip()
        if is_connection_ref(ref) and ref in catalog:
            selected.append(catalog[ref])
    return tuple(selected)


def resolve_text_profiles(*, hot_get=None, settings_obj=None) -> dict:
    """Снимок Answers/Service chains в каноническом порядке.

    Answers reuses the existing main and legacy fallback pairs. Service values
    are intentionally empty by default and therefore inherit Answers without
    materialising an override. Duplicate complete profiles are removed by
    endpoint/model/key identity; partial profiles remain visible to the UI but
    never enter runtime traffic.
    """
    if hot_get is None:
        hot_get = hot.get
    st = settings_obj or settings

    def read(key: str, attr: str = "") -> str:
        try:
            return str(hot_get(key, getattr(st, attr, "")) or "").strip()
        except Exception:
            return ""

    extra_chat_urls = _chat_extra_endpoint_urls(read)

    def _allowed(profile: TextModelProfile) -> bool:
        if not profile.configured:
            return False
        return _chat_capability_allows(
            profile.base_url, hot_get=hot_get, settings_obj=settings_obj,
            extra_chat_urls=extra_chat_urls, profile=profile)

    reserve_evidence = _routing.legacy_reserve_purpose_evidence(
        hot_get=hot_get, settings_obj=settings_obj)
    answers_primary = _profile(
        "answers.primary", read("models.llm_base_url", "LLM_BASE_URL"),
        read("models.llm_model_name", "LLM_MODEL_NAME"),
        read("keys.llm_api_key", "LLM_API_KEY"), source="answers",
        role="answers", slot="answers.primary",
        evidence="explicit_chat_slot")
    answers_reserve = _profile(
        "answers.reserve", read("models.llm_fallback_base_url",
                                "LLM_FALLBACK_BASE_URL"),
        read("models.llm_fallback_model", "LLM_FALLBACK_MODEL"),
        read("keys.llm_fallback_api_key", "LLM_FALLBACK_API_KEY"),
        source="answers", role="answers", slot="answers.reserve",
        evidence=reserve_evidence)
    service_primary = _profile(
        "service.primary", read("models.service_primary_base_url"),
        read("models.service_primary_model_name"),
        read("keys.service_primary_api_key"), source="service",
        role="service", slot="service.primary",
        evidence="explicit_chat_slot")
    service_reserve = _profile(
        "service.reserve", read("models.service_reserve_base_url"),
        read("models.service_reserve_model_name"),
        read("keys.service_reserve_api_key"), source="service",
        role="service", slot="service.reserve",
        evidence="explicit_chat_slot")

    def unique(items):
        result = []
        seen = set()
        for item in items:
            if not item.configured or item.identity in seen:
                continue
            seen.add(item.identity)
            result.append(item)
        return tuple(result)

    # MR-COMPLETE-03: a shared role may itself point at reusable connections.
    # Those are real reference assignments in the single routes store and are
    # prepended to the group chain without materialising their credentials.
    routes = _task_routes(read)
    answers_assigned = _role_assignment_profiles("answers", read, routes)
    service_assigned = _role_assignment_profiles("service", read, routes)

    # A reserve is meaningful only after its matching primary is complete.
    # Keep partial values in ``*_profiles`` for truthful UI, but never make a
    # reserve-only configuration an active provider route.
    answers_items = (answers_primary, answers_reserve) if answers_primary.configured \
        else (answers_primary,)
    service_items = ((service_primary, service_reserve)
                     if service_primary.configured else ())
    answers_raw = unique((*answers_assigned, *answers_items))
    answers = tuple(p for p in answers_raw if _allowed(p))
    inherited_answers = tuple(
        p for p in (answers_items if answers_primary.configured
                    else (answers_primary,)) if _allowed(p))
    service_raw = unique((*service_assigned, *service_items,
                          *answers_assigned, *inherited_answers))
    service = tuple(p for p in service_raw if _allowed(p))
    return {"answers": answers, "service": service,
            "answers_profiles": (answers_primary, answers_reserve),
            "service_profiles": (service_primary, service_reserve),
            "answers_assigned_profiles": answers_assigned,
            "service_assigned_profiles": service_assigned,
            "answers_assigned": bool(answers_assigned),
            "service_assigned": bool(service_assigned)}


def collect_text_routing() -> dict:
    """Return the credential-free effective role routes for API and UI."""
    profiles = resolve_text_profiles()
    roles = []
    for role, configured_profiles in (
            ("answers", profiles["answers_profiles"]),
            ("service", profiles["service_profiles"])):
        effective = profiles[role]
        assigned = profiles[f"{role}_assigned_profiles"]
        has_primary = configured_profiles[0].configured or bool(assigned)
        roles.append({
            "role": role,
            "label": "Основная модель" if role == "answers"
            else "Служебная модель",
            "configured": has_primary,
            "inherits_answers": role == "service" and not has_primary,
            "chain": [_profile_view(profile, inherited_from=(
                "answers" if role == "service"
                and profile.source == "answers" else None))
                for profile in effective],
            "profiles": [_profile_view(profile)
                         for profile in (*assigned, *configured_profiles)],
        })
    return {
        "enabled": True,
        "roles": roles,
        "chains": {
            "answers": [_profile_view(profile)
                        for profile in profiles["answers"]],
            "service": [_profile_view(profile)
                        for profile in profiles["service"]],
        },
    }


# ── MODEL-ROUTING-UX-01 §0.2–0.4: individual text-task registry ─────────────
# One canonical registry of real text stages. Every entry has a real runtime
# call site (tests/test_model_routing_call_sites.py scans the AST). Fields:
#   id, label, group, description, role (shared group when inherited),
#   legacy (existing saved connection prefix), inherits (semantic parent task).
# ``inherits`` keeps previously shared saved connections truthful: a dream
# consolidation still uses the saved background connection until the owner
# assigns the narrower task. The tuple is shared by the runtime resolver, the
# read API and the Models & Connections editor — there is no second resolver.
TEXT_TASKS = (
    # Answers and planning
    ("direct.l1", "Планировщик ответа (L1)", "Ответы и планирование",
     "Планирует ответ и принимает решение reply/react/silent.", "service",
     "direct_l1", ""),
    # LP-VOTING-POLICY-01's ``shop.vote_policy`` task was removed with the
    # inactive planner (2026-12-08 owner contract); the class/quorum/timer
    # decisions stay in deterministic code and need no model slot.
    ("direct.react", "Анализ инструментов и результатов", "Фактчек и инструменты",
     "Выбирает и проверяет шаги инструментов перед ответом.", "service", "", ""),
    ("direct.history", "Историческая память", "Память и развитие",
     "Выделяет факты из истории диалога.", "service", "", ""),
    ("direct.writer", "Финальный ответ (Writer)", "Ответы и планирование",
     "Формирует итоговый текст для пользователя.", "answers", "", ""),
    # Summaries and content
    ("summary.l1", "Кластеризатор сводки (L1)", "Сводки и контент",
     "Группирует сообщения и извлекает факты.", "service", "summary_l1", ""),
    ("summary.l2", "Финальная сводка (L2)", "Сводки и контент",
     "Формирует итоговый текст сводки.", "answers", "summary_l2", ""),
    ("summary.review", "Проверка сводки (Reviewer)", "Сводки и контент",
     "Проверяет и при необходимости правит итоговую сводку.",
     "answers", "summary_l2_reviewer", "summary.l2"),
    ("summary.legacy", "Сводка: прежний контур", "Сводки и контент",
     "Формирует сводку в Legacy-контуре без нового Writer.", "answers", "", ""),
    ("lore.compile", "Компилятор лора", "Сводки и контент",
     "Пишет историю и лор чата.", "answers", "", ""),
    ("web.summary", "Пересказ веб-страницы", "Сводки и контент",
     "Готовит пересказ найденной страницы.", "answers", "", ""),
    ("youtube.summary", "Пересказ видео", "Сводки и контент",
     "Готовит пересказ субтитров или локального видео.", "answers", "", ""),
    # Fact-check and tools
    ("factcheck.analysis", "Фактчек: анализ", "Фактчек и инструменты",
     "Разбирает утверждение, ищет доказательства и строит вердикт.",
     "service", "", ""),
    ("factcheck.verbalize", "Фактчек: ответ пользователю", "Фактчек и инструменты",
     "Формулирует итоговый ответ фактчека.", "answers", "", ""),
    ("checkup.research", "Чекап и самодиагностика", "Фактчек и инструменты",
     "Исследует состояние системы и отвечает отчётом.", "service", "", ""),
    ("search.digest", "Смарт-поиск: ответ", "Фактчек и инструменты",
     "Формирует ответ по результатам поиска.", "answers", "", ""),
    ("search.rerank", "Смарт-поиск: переранжирование", "Фактчек и инструменты",
     "Отбирает и упорядочивает результаты поиска.", "service", "", ""),
    # Memory and development
    ("intel.history", "Вехи и лор", "Память и развитие",
     "Обрабатывает историческую память.", "service", "intel_history", ""),
    ("intel.background", "Фоновые проверки", "Память и развитие",
     "Оценка важности и анти-клише в фоне.", "service", "intel_bg", ""),
    ("intel.reflection", "Саморефлексия", "Память и развитие",
     "Извлекает и обновляет модель опыта.", "service", "intel_reflection", ""),
    ("dream.consolidation", "Ночное осмысление (dream)", "Память и развитие",
     "Синтезирует сон и консолидирует опыт.", "service", "",
     "intel.background"),
    ("nostalgia", "Ностальгия", "Память и развитие",
     "Подбирает и формулирует ностальгические воспоминания.", "service", "",
     "intel.background"),
    ("lore.worker", "Фоновый работник лора", "Память и развитие",
     "Обновляет досье и фоновые сведения лора.", "service", "",
     "intel.background"),
    ("memory.compress", "Память: сжатие", "Память и развитие",
     "Сжимает сообщения и сводки в компактные факты.", "service", "", ""),
    ("memory.facts", "Память: извлечение фактов", "Память и развитие",
     "Извлекает факты из текста для долговременной памяти.", "service", "", ""),
    ("memory.merge", "Память: слияние фактов", "Память и развитие",
     "Объединяет близкие факты без потери смысла.", "service", "", ""),
    ("memory.rerank", "Память: переранжирование", "Память и развитие",
     "Отбирает релевантные факты для ответа.", "service", "", ""),
    ("memory.graph", "Память: граф связей", "Память и развитие",
     "Извлекает связи и триплеты для графа памяти.", "service", "", ""),
    # Initiative and behavior
    ("initiative.observer", "Наблюдатель инициативы", "Инициатива и поведение",
     "Оценивает упущенные темы и уместность инициативы.", "service", "", ""),
    ("mca.episodes", "Истории: эпизоды", "Память и развитие",
     "Извлекает и подтверждает эпизоды разговоров.", "service", "", ""),
    ("mca.experience", "Истории: опыт", "Память и развитие",
     "Извлекает семантический опыт из истории.", "service", "", ""),
    ("mca.exploration", "Истории: связи", "Память и развитие",
     "Классифицирует связи между историями.", "service", "", ""),
    ("mca.humor", "Юмор: оценка и классификация", "Инициатива и поведение",
     "Оценивает кандидатов и классифицирует юмористические окна.",
     "service", "", ""),
    ("meme.summary", "Мем: выжимка", "Инициатива и поведение",
     "Сжимает окно сообщений в основу для мема.", "service", "", ""),
    ("meme.joke", "Мем: шутка", "Инициатива и поведение",
     "Пишет текст мема или прикола.", "answers", "", ""),
)

_TEXT_TASK_BY_ID = {task[0]: task for task in TEXT_TASKS}


def _validate_task_inheritance() -> None:
    for task in TEXT_TASKS:
        seen = {task[0]}
        parent = task[6]
        while parent:
            if parent in seen or parent not in _TEXT_TASK_BY_ID:
                raise RuntimeError(f"invalid text task inheritance: {task[0]}")
            seen.add(parent)
            parent = _TEXT_TASK_BY_ID[parent][6]


_validate_task_inheritance()

# Direct L1 has its own dedicated ladder with a bounded attempt budget
# (dedicated leg → provider fallback). A second task-reserve leg would change
# that documented budget, so the reference editor does not offer a reserve for
# it. Every other task runs through the role-chain transport, which already
# consumes primary → reserve → shared.
_NO_RESERVE_REASONS = {
    "direct.l1": ("У планировщика L1 собственный ladder попыток; "
                  "резерв задаётся его отдельным подключением."),
}
_RESERVE_TASKS = frozenset(
    task[0] for task in TEXT_TASKS if task[0] not in _NO_RESERVE_REASONS)
# One internal config value stores reference-only per-task assignments. It is
# not part of the editable catalog surface: the registry endpoint validates
# and writes it, so there is a single writer and no raw JSON editing.
_TEXT_ROUTES_KEY = "models.text_task_routes"
_CATEGORY_BY_PREFIX = {"models": "models", "keys": "keys"}


def text_task_config_key(task_id: str) -> str:
    """Config key holding the reference override of one task."""
    if task_id not in _TEXT_TASK_BY_ID:
        raise ValueError("unknown text task")
    return _TEXT_ROUTES_KEY


def _make_reader(hot_get=None, settings_obj=None):
    """Stable hot-first reader (never raises) shared by resolver and API."""
    getter = hot_get or hot.get
    st = settings_obj or settings

    def read(key: str, attr: str = "") -> str:
        try:
            return str(getter(key, getattr(st, attr, "")) or "").strip()
        except Exception:      # pragma: no cover - защитная ветка
            return ""

    return read


def same_endpoint(left: str, right: str) -> bool:
    """Same provider endpoint (scheme+host+port+path), not merely non-empty."""
    left_key = _routing.endpoint_key(left)
    right_key = _routing.endpoint_key(right)
    return bool(left_key and right_key and left_key == right_key)


def _chat_extra_endpoint_urls(read) -> tuple[str, ...]:
    """Explicitly configured chat endpoints (legacy task / reusable connections)."""
    urls: list[str] = []
    for task in TEXT_TASKS:
        prefix = task[5]
        if prefix:
            url = read(f"models.{prefix}_base_url")
            if url:
                urls.append(url)
    raw = read(_TEXT_CONNECTIONS_KEY)
    if raw:
        try:
            data = json.loads(raw) if isinstance(raw, str) else raw
            if isinstance(data, dict):
                data = data.get("connections")
            if isinstance(data, list):
                for item in data:
                    if isinstance(item, dict):
                        purpose, _src = _routing.normalize_connection_purpose(
                            item.get("purpose"))
                        url = str(item.get("base_url") or "").strip()
                        if url and purpose == "chat":
                            urls.append(url)
        except (TypeError, ValueError):
            logger.warning("invalid text connections payload — ignored")
    return tuple(urls)


_CAPABILITY_REJECTED_LOGGED: set = set()


def _profile_capability_denial(profile, *, hot_get, settings_obj,
                               extra_chat_urls) -> str | None:
    """Single capability resolution for a candidate text profile."""
    return _routing.chat_capability_denial(
        profile.base_url, hot_get=hot_get, settings_obj=settings_obj,
        extra_chat_urls=extra_chat_urls, model=profile.model,
        purpose=profile.purpose, slot=profile.slot or profile.name,
        role=profile.role, task_id=profile.task_id,
        inheritance=profile.inherited_from or "",
        connection_id=profile.connection_id,
        purpose_evidence=profile.evidence or None)


def _chat_capability_allows(base_url: str, *, hot_get, settings_obj,
                            extra_chat_urls, profile=None,
                            model="", purpose="chat", slot="", role="",
                            task_id="", inheritance="", connection_id="",
                            purpose_evidence=None) -> bool:
    """Capability-aware validation: embedding-only endpoint is not a chat route."""
    if profile is not None:
        reason = _profile_capability_denial(
            profile, hot_get=hot_get, settings_obj=settings_obj,
            extra_chat_urls=extra_chat_urls)
    else:
        reason = _routing.chat_capability_denial(
            base_url, hot_get=hot_get, settings_obj=settings_obj,
            extra_chat_urls=extra_chat_urls, model=model, purpose=purpose,
            slot=slot, role=role, task_id=task_id, inheritance=inheritance,
            connection_id=connection_id, purpose_evidence=purpose_evidence)
    if reason:
        ep = _routing.endpoint_key(base_url) or "-"
        key = (ep, reason)
        if key not in _CAPABILITY_REJECTED_LOGGED:
            _CAPABILITY_REJECTED_LOGGED.add(key)
            logger.warning(
                "LLM route capability rejected | provider=%s | category=%s | "
                "reason=%s", ep, _routing.CATEGORY_UNSUPPORTED, reason)
        return False
    return True


def log_chat_route_validation(*, hot_get=None, settings_obj=None) -> list[dict]:
    """Startup/read-only validation log for configured chat routes (no writes).

    Reports rejected chat-legs (e.g. legacy LLM fallback pointed at an
    embeddings-only endpoint) and the effective allowed role chains, without
    credentials or query strings. Never raises.
    """
    rejected: list[dict] = []
    try:
        if hot_get is None:
            hot_get = hot.get
        read = _make_reader(hot_get, settings_obj)
        extra = _chat_extra_endpoint_urls(read)
        profiles = resolve_text_profiles(
            hot_get=hot_get, settings_obj=settings_obj)
        raw_items = list(profiles["answers_profiles"]) + list(
            profiles["service_profiles"])
        for role, chain in (("answers", profiles["answers"]),
                            ("service", profiles["service"])):
            logger.info(
                "LLM route validation | role=%s | allowed=%s",
                role, ",".join(
                    f"{p.name}:{_routing.endpoint_key(p.base_url)}:"
                    f"{p.model}" for p in chain) or "-")
        for profile in raw_items:
            if not profile.configured:
                continue
            reason = _profile_capability_denial(
                profile, hot_get=hot_get, settings_obj=settings_obj,
                extra_chat_urls=extra)
            if reason:
                rejected.append({"profile": profile.name,
                                 "provider": _routing.endpoint_key(
                                     profile.base_url),
                                 "model": profile.model,
                                 "category": _routing.CATEGORY_UNSUPPORTED,
                                 "reason": reason})
                logger.warning(
                    "LLM route validation rejected | profile=%s | provider=%s "
                    "| model=%s | category=%s | reason=%s",
                    profile.name, _routing.endpoint_key(profile.base_url),
                    profile.model, _routing.CATEGORY_UNSUPPORTED, reason)
        fb_base = read("models.llm_fallback_base_url",
                       "LLM_FALLBACK_BASE_URL")
        if fb_base:
            reason = _routing.chat_capability_denial(
                fb_base, hot_get=hot_get, settings_obj=settings_obj,
                extra_chat_urls=extra,
                model=read("models.llm_fallback_model", "LLM_FALLBACK_MODEL"),
                purpose="chat", slot="answers.reserve", role="answers")
            if reason:
                item = {"profile": "legacy_fallback",
                        "provider": _routing.endpoint_key(fb_base),
                        "category": _routing.CATEGORY_UNSUPPORTED,
                        "reason": reason}
                if item not in rejected:
                    rejected.append(item)
                logger.warning(
                    "LLM route validation rejected | profile=legacy_fallback "
                    "| provider=%s | category=%s | reason=%s",
                    _routing.endpoint_key(fb_base),
                    _routing.CATEGORY_UNSUPPORTED, reason)
    except Exception:
        logger.warning("LLM route validation failed — fail-open",
                       exc_info=True)
    return rejected



def legacy_task_keys(prefix: str) -> dict:
    """Existing config keys of a saved individual task connection."""
    return {
        "base_url": f"models.{prefix}_base_url",
        "model": f"models.{prefix}_model_name",
        "secret": f"keys.{prefix}_api_key",
        "display_name": f"models.{prefix}_display_name",
    }


def _legacy_task_profile(task_id: str, read) -> "TextModelProfile | None":
    """Saved specialized connection of a task (priority over references)."""
    task = _TEXT_TASK_BY_ID.get(task_id)
    if task is None:
        raise ValueError("unknown text task")
    prefix = task[5]
    if not prefix:
        return None
    keys = legacy_task_keys(prefix)
    base = read(keys["base_url"])
    model = read(keys["model"])
    secret = read(keys["secret"])
    if prefix == "direct_l1":
        # Existing L1 contract: some field set → dedicated leg; a missing key
        # is legitimate only on the same endpoint as the main connection.
        main_base = read("models.llm_base_url", "LLM_BASE_URL")
        main_model = read("models.llm_model_name", "LLM_MODEL_NAME")
        main_secret = read("keys.llm_api_key", "LLM_API_KEY")
        if not (base or model or secret):
            return None
        target = base or main_base
        if not secret and same_endpoint(target, main_base):
            secret = main_secret
        return _profile(prefix, target, model or main_model, secret,
                        source="direct_l1", role=task[4], task_id=task_id,
                        slot=prefix, evidence="legacy_task_slot")
    return _profile(prefix, base, model, secret, source=prefix,
                    role=task[4], task_id=task_id, slot=prefix,
                    evidence="legacy_task_slot")


def _task_routes(read) -> dict:
    """Tolerant read of saved reference assignments (never raises)."""
    raw = read(_TEXT_ROUTES_KEY)
    data = raw
    if isinstance(raw, str):
        if not raw.strip():
            return {}
        try:
            data = json.loads(raw)
        except ValueError:
            logger.warning("invalid text task routes payload — ignored")
            return {}
    if not isinstance(data, dict):
        return {}
    routes = {}
    for task_id, value in data.items():
        # Role ids share the same single assignment store (stable non-task
        # keys) so a connection reference has exactly one writer/source.
        if task_id not in _TEXT_TASK_BY_ID and task_id not in _ROLE_ASSIGNMENT_IDS:
            continue
        try:
            assignment = validate_text_task_assignment(
                value, require_configured=False)
        except ValueError:
            continue
        if assignment:
            routes[task_id] = assignment
    return routes


def _known_profile_ids() -> set:
    ids = {"answers.primary", "answers.reserve",
           "service.primary", "service.reserve"}
    ids.update(task[5] for task in TEXT_TASKS if task[5])
    return ids


def accepts_kwarg(fn, name: str) -> bool:
    """True when a callable accepts ``name`` (explicitly or via **kwargs).

    Existing test doubles and legacy adapters have narrow signatures; the
    registry must not break them while the real LLMClient gains task routing.
    """
    import inspect

    try:
        parameters = inspect.signature(fn).parameters
    except (TypeError, ValueError):      # pragma: no cover - builtins/partials
        return False
    if name in parameters:
        return True
    return any(parameter.kind is inspect.Parameter.VAR_KEYWORD
               for parameter in parameters.values())


def validate_text_task_assignment(value, *, profile_catalog=None,
                                  require_configured: bool = True):
    """Validate a safe reference-only override.

    ``require_configured`` is strict on write (only complete profiles can be
    selected) and tolerant on read (a saved reference stays visible even if
    its profile was cleared later; runtime then skips it honestly).
    """
    if value is None or value == {}:
        return None
    if not isinstance(value, dict):
        raise ValueError("assignment must be an object")
    if set(value) - {"mode", "primary", "reserve"}:
        raise ValueError("assignment has unexpected fields")
    mode = str(value.get("mode") or "").strip().lower()
    if mode != "own":
        raise ValueError("assignment mode must be own")
    primary = str(value.get("primary") or "").strip()
    reserve = str(value.get("reserve") or "").strip()
    if not primary:
        raise ValueError("own assignment requires a primary profile")
    if require_configured:
        known = set(profile_catalog or {})
    else:
        known = _known_profile_ids()

    def allowed(profile_id: str) -> bool:
        if profile_id in known:
            return True
        # Tolerant read: a saved ``connection:<id>`` reference stays visible
        # even after the connection was deleted; runtime then skips it and
        # falls back honestly to the inherited chain (no crash, no leak).
        return not require_configured and is_connection_ref(profile_id)

    if not allowed(primary):
        raise ValueError("primary profile is not configured")
    if reserve and not allowed(reserve):
        raise ValueError("reserve profile is not configured")
    if reserve == primary:
        raise ValueError("primary and reserve profiles must differ")
    assignment = {"mode": "own", "primary": primary}
    if reserve:
        assignment["reserve"] = reserve
    return assignment


def _append_unique(head, tail):
    """Append shared profiles after individual ones, dropping exact dups."""
    selected = list(head)
    seen = {profile.identity for profile in selected}
    for profile in tail:
        if profile.configured and profile.identity not in seen:
            selected.append(profile)
            seen.add(profile.identity)
    return tuple(selected)


def _configured_profile_catalog(*, hot_get=None, settings_obj=None) -> dict:
    """Complete, referenceable profiles (id → immutable profile)."""
    read = _make_reader(hot_get, settings_obj)
    if hot_get is None:
        hot_get = hot.get
    st = settings_obj or settings
    extra_chat_urls = _chat_extra_endpoint_urls(read)
    profiles = resolve_text_profiles(hot_get=hot_get,
                                     settings_obj=settings_obj)
    catalog = {}
    for role in ("answers", "service"):
        for profile in profiles[role + "_profiles"]:
            if profile.configured and _chat_capability_allows(
                    profile.base_url, hot_get=hot_get, settings_obj=st,
                    extra_chat_urls=extra_chat_urls, profile=profile):
                catalog[profile.name] = profile
    for task in TEXT_TASKS:
        prefix = task[5]
        if not prefix:
            continue
        profile = _legacy_task_profile(task[0], read)
        if (profile is not None and profile.configured
                and _chat_capability_allows(
                    profile.base_url, hot_get=hot_get, settings_obj=st,
                    extra_chat_urls=extra_chat_urls, profile=profile)):
            catalog[prefix] = profile
    # MR-COMPLETE-03: reusable connections are referenceable from any task via
    # the stable ``connection:<id>`` token. Only complete profiles appear, so
    # an assignment can never select a half-configured connection.
    for ref, profile in _configured_connection_profiles(read).items():
        if _chat_capability_allows(
                profile.base_url, hot_get=hot_get, settings_obj=st,
                extra_chat_urls=extra_chat_urls, profile=profile):
            catalog[ref] = profile
    return catalog


def resolve_task_text_profiles(task_id: str, role: str | None = None, *,
                               hot_get=None,
                               settings_obj=None):
    """Effective immutable chain of one task: individual → shared group.

    ``legacy`` saved connections keep their existing priority; a reference
    override is the other individual form; otherwise the task inherits its
    semantic parent (e.g. dream → intel.background) and finally the shared
    role chain (service → service reserve → answers → answers reserve).
    """
    task = _TEXT_TASK_BY_ID.get(task_id)
    if task is None:
        raise ValueError("unknown text task")
    role = role or task[4]
    read = _make_reader(hot_get, settings_obj)
    shared = resolve_text_profiles(hot_get=hot_get,
                                   settings_obj=settings_obj)[role]
    per_task_reserve = task_id in _RESERVE_TASKS
    parent = task[6]
    inherited = (resolve_task_text_profiles(
        parent, role, hot_get=hot_get, settings_obj=settings_obj)
        if parent else tuple(shared))
    if hot_get is None:
        hot_get = hot.get
    st = settings_obj or settings
    extra_chat_urls = _chat_extra_endpoint_urls(read)
    legacy = _legacy_task_profile(task_id, read)
    if (legacy is not None and legacy.configured
            and _chat_capability_allows(
                legacy.base_url, hot_get=hot_get, settings_obj=st,
                extra_chat_urls=extra_chat_urls, profile=legacy)):
        legacy = replace(legacy, task_id=task_id, role=role)
        return _append_unique((legacy,), inherited)
    assignment = _task_routes(read).get(task_id)
    if assignment is not None:
        catalog = _configured_profile_catalog(hot_get=hot_get,
                                              settings_obj=settings_obj)
        primary = catalog.get(assignment["primary"])
        if primary is not None:
            selected = [replace(primary, task_id=task_id, role=role)]
            if per_task_reserve:
                reserve = catalog.get(assignment.get("reserve") or "")
                if reserve is not None:
                    selected.append(replace(
                        reserve, task_id=task_id, role=role,
                        inherited_from=primary.name))
            return _append_unique(selected, inherited)
    return inherited


def task_call_kwargs(task_id: str, *, role: str | None = None) -> dict:
    """Role plus the optional individual chain for one real text call site.

    Used by every runtime consumer of the registry. ``profiles_override`` is
    present only when the task actually has an individual assignment (or an
    inherited saved connection), so callers without one keep the previous
    group-only transport byte for byte.
    """
    task = _TEXT_TASK_BY_ID.get(task_id)
    if task is None:
        raise ValueError("unknown text task")
    kwargs = {"role": role or task[4]}
    override = resolve_task_override_profiles(task_id)
    if override:
        kwargs["profiles_override"] = tuple(override)
    return kwargs


def resolve_task_override_profiles(task_id: str, *, hot_get=None,
                                   settings_obj=None):
    """Individual chain of a task or ``None`` when it simply inherits."""
    task = _TEXT_TASK_BY_ID.get(task_id)
    if task is None:
        raise ValueError("unknown text task")
    chain = resolve_task_text_profiles(task_id, task[4], hot_get=hot_get,
                                       settings_obj=settings_obj)
    shared = resolve_text_profiles(hot_get=hot_get,
                                   settings_obj=settings_obj)[task[4]]
    if tuple(chain) == tuple(shared):
        return None
    return tuple(chain)


def _task_assignment_view(read, task_id, prefix) -> dict | None:
    if not prefix:
        return None
    keys = legacy_task_keys(prefix)
    values = {field: read(keys[field])
              for field in ("base_url", "model", "secret", "display_name")}
    # Only real connection fields make a saved specialized connection. A
    # display label alone is cosmetic state and must not hide the reference
    # primary/reserve form.
    if not any(values[field] for field in ("base_url", "model", "secret")):
        return None
    legacy = _legacy_task_profile(task_id, read)
    own_secret = values["secret"]
    effective_secret = bool(legacy and legacy.api_key)
    return {
        "available": True,
        "configured": bool(legacy and legacy.configured),
        "base_url": values["base_url"],
        "model": values["model"],
        "display_name": values["display_name"],
        "secret_configured": effective_secret,
        "secret_last4": (secret_tail(legacy.api_key) or "") if effective_secret else "",
        "secret_inherited": bool(effective_secret and not own_secret),
        "supports_reserve": False,
    }


def collect_text_task_routing() -> list:
    """Credential-free registry of real text tasks for API and editor."""
    read = _make_reader()
    catalog = _configured_profile_catalog()
    routes = _task_routes(read)
    try:
        roles = {role["role"]: role
                 for role in collect_text_routing()["roles"]}
    except Exception:      # pragma: no cover - защитная ветка
        roles = {}
    tasks = []
    for (task_id, label, group, description, role_id, prefix,
         inherits) in TEXT_TASKS:
        assignment = routes.get(task_id)
        legacy = _legacy_task_profile(task_id, read)
        legacy_configured = bool(legacy and legacy.configured)
        if assignment is not None:
            source = "own"
        elif legacy_configured:
            source = "legacy"
        else:
            source = "inherited"
        parent = _TEXT_TASK_BY_ID.get(inherits) if inherits else None
        if source == "inherited" and parent is not None:
            source_label = f"Наследует: {parent[1]}"
        else:
            source_label = {
                "own": "Своя модель",
                "legacy": "Своё подключение",
                "inherited": ("Наследует основную модель"
                              if role_id == "answers"
                              else "Наследует служебную модель"),
            }[source]
        role = roles.get(role_id) or {}
        choices = [
            {"id": profile_id, **_profile_view(profile)}
            for profile_id, profile in catalog.items()
            if profile_id != prefix
        ]
        tasks.append({
            "id": task_id,
            "label": label,
            "group": group,
            "description": description,
            "role": role_id,
            "role_label": ("Основная модель" if role_id == "answers"
                           else "Служебная модель"),
            "inherits": inherits,
            "source": source,
            "source_label": source_label,
            "assignment": assignment,
            "inherited_label": (f"«{parent[1]}»" if parent is not None
                                else ("основную модель"
                                      if role_id == "answers"
                                      else "служебную модель")),
            "supports_reserve": task_id in _RESERVE_TASKS,
            "reserve_reason": _NO_RESERVE_REASONS.get(task_id, ""),
            "legacy": _task_assignment_view(read, task_id, prefix),
            "chain": [_profile_view(profile)
                      for profile in resolve_task_text_profiles(
                          task_id, role_id)],
            "choices": choices,
            "role_chain_configured": bool(role.get("configured")),
        })
    return tasks


def _route_write(key: str, value) -> dict:
    prefix = str(key or "").split(".", 1)[0]
    return {"key": key, "value": value,
            "category": _CATEGORY_BY_PREFIX.get(prefix, "models")}


def plan_text_task_assignment(task_id: str, payload: dict) -> list:
    """Validate and build the exact config writes for one task assignment.

    Reference-only overrides point at existing complete connections; saved
    specialized connections are edited in place. Nothing is written here.
    Raises ``ValueError`` with a user-facing reason before any write.
    """
    task = _TEXT_TASK_BY_ID.get(task_id)
    if task is None:
        raise ValueError("неизвестная задача")
    if not isinstance(payload, dict):
        raise ValueError("некорректное назначение")
    prefix = task[5]
    read = _make_reader()
    routes = _task_routes(read)
    mode = str(payload.get("mode") or "").strip().lower()
    entries = []

    def _store_routes(new_routes):
        value = (json.dumps(new_routes, ensure_ascii=False, sort_keys=True)
                 if new_routes else "")
        entries.append(_route_write(_TEXT_ROUTES_KEY, value))

    if mode == "inherit":
        if task_id in routes:
            routes.pop(task_id, None)
            _store_routes(routes)
        if prefix:
            keys = legacy_task_keys(prefix)
            fields = ("base_url", "model", "secret", "display_name")
            if any(read(keys[field]) for field in fields):
                for field in fields:
                    if read(keys[field]):
                        entries.append(_route_write(keys[field], ""))
        return entries

    if mode != "own":
        raise ValueError("режим должен быть «inherit» или «own»")

    if prefix:
        base = str(payload.get("base_url") or "").strip()
        model = str(payload.get("model") or "").strip()
        secret = str(payload.get("secret") or "").strip()
        from services import secret_mask
        if secret and secret_mask.is_secret_mask_value(secret):
            raise ValueError(secret_mask.SECRET_MASK_HINT_RU)
        display_name = str(payload.get("display_name") or "").strip()
        keys = legacy_task_keys(prefix)
        has_legacy = any(read(keys[field]) for field in
                         ("base_url", "model", "secret"))
        wants_reference = bool(str(payload.get("primary") or "").strip()
                               or str(payload.get("reserve") or "").strip())
        if wants_reference:
            if has_legacy:
                raise ValueError("у этой задачи собственное подключение")
            # No saved specialized connection yet: the reference form is
            # available and the runtime slot follows the assigned primary.
        else:
            if not base or not model:
                raise ValueError("укажите адрес сервера и модель")
            current = _legacy_task_profile(task_id, read)
            if not secret and not (current and current.api_key):
                raise ValueError("укажите ключ подключения")
            if not secret and current and current.api_key:
                saved_base = (read(keys["base_url"])
                              or getattr(current, "base_url", "") or "")
                if saved_base and not _same_connection_host(saved_base, base):
                    raise ValueError(
                        "При смене адреса сервера укажите новый ключ: "
                        "сохранённый ключ не передаётся другому серверу")
            if read(keys["base_url"]) != base:
                entries.append(_route_write(keys["base_url"], base))
            if read(keys["model"]) != model:
                entries.append(_route_write(keys["model"], model))
            if read(keys["display_name"]) != display_name:
                entries.append(_route_write(keys["display_name"],
                                            display_name))
            if secret:
                entries.append(_route_write(keys["secret"], secret))
            if task_id in routes:
                routes.pop(task_id, None)
                _store_routes(routes)
            return entries

    if str(payload.get("base_url") or "").strip() or \
            str(payload.get("secret") or "").strip():
        raise ValueError("модель выбирается из существующих подключений")
    primary = str(payload.get("primary") or "").strip()
    reserve = str(payload.get("reserve") or "").strip()
    catalog = _configured_profile_catalog()
    if primary not in catalog:
        raise ValueError("выберите настроенное подключение")
    if reserve and reserve not in catalog:
        raise ValueError("резервное подключение не настроено")
    if reserve and task_id not in _RESERVE_TASKS:
        raise ValueError("для этой задачи резерв не поддерживается")
    if reserve and reserve == primary:
        raise ValueError("основное и резервное подключения должны различаться")
    assignment = {"mode": "own", "primary": primary}
    if reserve:
        assignment["reserve"] = reserve
    routes[task_id] = assignment
    _store_routes(routes)
    return entries


def plan_text_role_reset(role_id: str) -> list:
    """Reset a shared group: drop its connection assignment and, for Service,
    clear the saved Service profiles so it inherits Answers again."""
    role = str(role_id or "").strip().lower()
    read = _make_reader()
    routes = _task_routes(read)
    had_assignment = role in routes
    entries = []
    if had_assignment:
        routes.pop(role, None)
        entries.append(_route_write(
            _TEXT_ROUTES_KEY,
            json.dumps(routes, ensure_ascii=False, sort_keys=True)
            if routes else ""))
    if role != "service":
        if not had_assignment:
            raise ValueError("сброс доступен только для служебной модели")
        return entries
    keys = (
        "models.service_primary_base_url",
        "models.service_primary_model_name",
        "models.service_reserve_base_url",
        "models.service_reserve_model_name",
        "keys.service_primary_api_key",
        "keys.service_reserve_api_key",
    )
    entries.extend(_route_write(key, "") for key in keys if read(key))
    return entries


def plan_text_role_assignment(role_id: str, payload: dict) -> list:
    """Assign reusable connections to a shared group (answers/service).

    Only ``connection:<id>`` references are accepted here; the assignment is
    stored in the single routes registry and resolved into the role chain.
    """
    role = str(role_id or "").strip().lower()
    if role not in _ROLE_ASSIGNMENT_IDS:
        raise ValueError("неизвестная группа моделей")
    if not isinstance(payload, dict):
        raise ValueError("некорректное назначение")
    if str(payload.get("mode") or "").strip().lower() != "own":
        raise ValueError("режим должен быть «own»")
    read = _make_reader()
    primary = str(payload.get("primary") or "").strip()
    reserve = str(payload.get("reserve") or "").strip()
    catalog = _configured_connection_profiles(read)
    if not is_connection_ref(primary) or primary not in catalog:
        raise ValueError("выберите настроенное подключение")
    if reserve:
        if not is_connection_ref(reserve) or reserve not in catalog:
            raise ValueError("резервное подключение не настроено")
        if reserve == primary:
            raise ValueError(
                "основное и резервное подключения должны различаться")
    routes = _task_routes(read)
    assignment = {"mode": "own", "primary": primary}
    if reserve:
        assignment["reserve"] = reserve
    routes[role] = assignment
    return [_route_write(
        _TEXT_ROUTES_KEY,
        json.dumps(routes, ensure_ascii=False, sort_keys=True))]


def _validate_connection_name(value) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError("укажите название подключения")
    if len(text) > _CONNECTION_NAME_MAX:
        raise ValueError("название подключения слишком длинное")
    if any(ch in text for ch in "\r\n\t"):
        raise ValueError("название подключения содержит недопустимые символы")
    return text


def _validate_connection_model(value) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError("укажите модель подключения")
    if len(text) > _CONNECTION_MODEL_MAX:
        raise ValueError("название модели слишком длинное")
    if any(ch in text for ch in "\r\n\t"):
        raise ValueError("название модели содержит недопустимые символы")
    return text


def _validate_connection_base_url(value) -> str:
    from urllib.parse import urlsplit

    text = str(value or "").strip().rstrip("/")
    if not text:
        raise ValueError("укажите адрес сервера подключения")
    if len(text) > _CONNECTION_URL_MAX:
        raise ValueError("адрес сервера слишком длинный")
    try:
        parts = urlsplit(text)
    except ValueError as exc:
        raise ValueError("некорректный адрес сервера") from exc
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise ValueError("адрес сервера должен быть http(s) URL")
    if parts.username or parts.password:
        raise ValueError("адрес сервера не должен содержать логин или пароль")
    return text


def _validate_connection_secret(value) -> str:
    """Sane key format: non-empty, no whitespace, bounded length, not a mask."""
    text = str(value or "").strip()
    if not text:
        return ""
    from services import secret_mask
    if secret_mask.is_secret_mask_value(text):
        raise ValueError(secret_mask.SECRET_MASK_HINT_RU)
    if len(text) > _CONNECTION_KEY_MAX:
        raise ValueError("ключ подключения слишком длинный")
    if any(ch.isspace() for ch in text):
        raise ValueError("ключ подключения содержит пробелы или переводы строк")
    return text


def _validate_connection_provider(value) -> str:
    """Opaque provider label (arbitrary compatible providers allowed)."""
    text = str(value or "").strip()
    if not text:
        return ""
    if not _valid_provider_label(text):
        raise ValueError("некорректное название провайдера")
    return text


def _same_connection_host(left, right) -> bool:
    """Same scheme/host/port — a changed path on one server is not a new host."""
    from urllib.parse import urlsplit
    try:
        a = urlsplit(str(left or "").strip())
        b = urlsplit(str(right or "").strip())
    except ValueError:
        return False
    if not a.hostname or not b.hostname:
        return False
    scheme_a = (a.scheme or "https").lower()
    scheme_b = (b.scheme or "https").lower()
    if scheme_a != scheme_b:
        return False
    port_a = a.port or (443 if scheme_a == "https" else 80)
    port_b = b.port or (443 if scheme_b == "https" else 80)
    return a.hostname.lower() == b.hostname.lower() and port_a == port_b


def _ensure_unique_connection_name(records: list[dict], name: str, *,
                                   exclude_id: str | None = None) -> None:
    low = name.casefold()
    for record in records:
        if record["id"] == exclude_id:
            continue
        if record["name"].casefold() == low:
            raise ValueError("подключение с таким названием уже существует")


def _new_connection_id(records: list[dict]) -> str:
    existing = {record["id"] for record in records}
    while True:
        candidate = "c" + uuid.uuid4().hex[:10]
        if candidate not in existing:
            return candidate


def _connection_record(records: list[dict], connection_id: str) -> tuple[int, dict]:
    for index, record in enumerate(records):
        if record["id"] == connection_id:
            return index, record
    raise ConnectionNotFound(connection_id)


def _validate_connection_purpose(value) -> str:
    text = str(value or _routing._CHAT_CONNECTION_DEFAULT_PURPOSE).strip().lower()
    if not text:
        text = _routing._CHAT_CONNECTION_DEFAULT_PURPOSE
    if len(text) > 32 or any(ch in text for ch in "\r\n\t "):
        raise ValueError("некорректное назначение подключения")
    return text


def plan_connection_create(payload: dict):
    """Validate and build writes for one new reusable connection.

    Returns ``(entries, view)``. ``entries`` is the exact config batch (the
    non-secret registry plus, when given, the protected ``keys.*`` secret);
    nothing is written here. The returned view never contains the key.
    """
    if not isinstance(payload, dict):
        raise ValueError("некорректное подключение")
    read = _make_reader()
    records = _connection_records(read)
    name = _validate_connection_name(payload.get("name"))
    _ensure_unique_connection_name(records, name)
    base_url = _validate_connection_base_url(payload.get("base_url"))
    model = _validate_connection_model(payload.get("model"))
    secret = _validate_connection_secret(payload.get("api_key"))
    provider = (_validate_connection_provider(payload.get("provider"))
                or capacity.detect_provider_class(base_url))
    purpose = _validate_connection_purpose(
        payload.get("purpose") if isinstance(payload, dict) else None)
    connection_id = _new_connection_id(records)
    record = {"id": connection_id, "name": name,
              "base_url": base_url, "model": model,
              "provider": provider, "purpose": purpose}
    entries = [_route_write(_TEXT_CONNECTIONS_KEY,
                            _dump_connection_records([*records, record]))]
    if secret:
        entries.append(_route_write(connection_secret_key(connection_id),
                                    secret))
    return entries, _connection_view(record, read, (), secret=secret)


def plan_connection_update(connection_id: str, payload: dict):
    """Validate and build writes for an existing connection.

    An empty/absent ``api_key`` keeps the stored credential. Returns
    ``(entries, view)``; ``entries`` is empty when nothing changed.
    """
    if not isinstance(payload, dict):
        raise ValueError("некорректное подключение")
    read = _make_reader()
    records = _connection_records(read)
    index, current = _connection_record(records, connection_id)
    record = dict(current)
    if payload.get("name") is not None:
        name = _validate_connection_name(payload.get("name"))
        _ensure_unique_connection_name(records, name,
                                       exclude_id=connection_id)
        record["name"] = name
    if payload.get("base_url") is not None:
        record["base_url"] = _validate_connection_base_url(
            payload.get("base_url"))
    if payload.get("model") is not None:
        record["model"] = _validate_connection_model(payload.get("model"))
    if payload.get("provider") is not None:
        record["provider"] = (
            _validate_connection_provider(payload.get("provider"))
            or capacity.detect_provider_class(record["base_url"]))
    elif record["base_url"] != current.get("base_url"):
        record["provider"] = capacity.detect_provider_class(
            record["base_url"])
    if payload.get("purpose") is not None:
        record["purpose"] = _validate_connection_purpose(payload.get("purpose"))
    new_secret = _validate_connection_secret(payload.get("api_key"))
    stored_secret = read(connection_secret_key(connection_id))
    revoke = bool(payload.get("revoke_api_key"))
    if revoke and new_secret:
        raise ValueError("нельзя одновременно задать и отозвать API-ключ")
    # P0 25.12.2026: a saved credential belongs to the old provider host and
    # must never be sent to a new server implicitly. Require a new key.
    if (not new_secret and not revoke and stored_secret
            and not _same_connection_host(current.get("base_url"),
                                          record.get("base_url"))):
        raise ValueError(
            "При смене адреса сервера укажите новый API-ключ: сохранённый "
            "ключ не передаётся другому серверу")
    entries = []
    if record != current:
        new_records = list(records)
        new_records[index] = record
        entries.append(_route_write(_TEXT_CONNECTIONS_KEY,
                                    _dump_connection_records(new_records)))
    if new_secret:
        entries.append(_route_write(connection_secret_key(connection_id),
                                    new_secret))
    elif revoke and stored_secret:
        entries.append(_route_write(connection_secret_key(connection_id), ""))
    effective_secret = "" if revoke else (new_secret or stored_secret)
    usage = _connection_usage(_task_routes(read))
    return entries, _connection_view(
        record, read, usage.get(connection_ref(connection_id), ()),
        secret=effective_secret)


def plan_connection_delete(connection_id: str):
    """Delete one connection and clear every assignment that references it.

    Returns ``(entries, affected_task_ids, affected_role_ids, deleted_view)``.
    Affected tasks/roles are deterministic (sorted) and become inherited,
    never silently broken.
    """
    read = _make_reader()
    records = _connection_records(read)
    _index, record = _connection_record(records, connection_id)
    ref = connection_ref(connection_id)
    routes = _task_routes(read)
    affected = []
    for route_id, assignment in list(routes.items()):
        if (assignment.get("primary") == ref
                or assignment.get("reserve") == ref):
            routes.pop(route_id, None)
            affected.append(route_id)
    affected_tasks = sorted(item for item in affected
                            if item in _TEXT_TASK_BY_ID)
    affected_roles = sorted(item for item in affected
                            if item in _ROLE_ASSIGNMENT_IDS)
    entries = [_route_write(
        _TEXT_CONNECTIONS_KEY,
        _dump_connection_records([item for item in records
                                  if item["id"] != connection_id]))]
    if affected:
        entries.append(_route_write(
            _TEXT_ROUTES_KEY,
            json.dumps(routes, ensure_ascii=False, sort_keys=True)
            if routes else ""))
    if read(connection_secret_key(connection_id)):
        entries.append(_route_write(connection_secret_key(connection_id), ""))
    return (entries, affected_tasks, affected_roles,
            _connection_view(record, read, (), secret=""))


def _hot(key: str, default="") -> str:
    try:
        return str(hot.get(key, default) or "").strip()
    except Exception:      # pragma: no cover - защитная ветка
        return str(default or "").strip()


def _policy_mode_of(raw) -> str:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return "dynamic"
    if value < 0:
        return "unlimited"
    if value == 0:
        return "dynamic"
    return "cap"


async def _direct_policy_mode(chat_id: int | None) -> str:
    """Context Policy стадии Direct (per-chat → hot → default; −1/0/>0)."""
    try:
        from services.chat_params import get_chat_param
        raw = await get_chat_param(
            chat_id, "limits.chat_context_budget_tokens",
            hot.get("limits.chat_context_budget_tokens",
                    settings.CHAT_CONTEXT_BUDGET_TOKENS))
        return _policy_mode_of(raw)
    except Exception:      # pragma: no cover - защитная ветка
        return _policy_mode_of(getattr(settings,
                                       "CHAT_CONTEXT_BUDGET_TOKENS", 0))


def _observed(slot: str) -> dict:
    try:
        return auto.slot_observations_snapshot(slot)
    except Exception:      # pragma: no cover - защитная ветка
        return {}


def _summary_coverage() -> dict | None:
    try:
        from services.summary_l1_clusterizer import last_run_coverage
        return last_run_coverage()
    except Exception:      # pragma: no cover - защитная ветка
        return None


async def collect_slots(*, chat_id: int | None = None) -> dict:
    """Собрать активные слоты (§25 shape): ``{generated_at, chat_id,
    policy_mode, slots: [...]}``. Никогда не бросает; capacity fallback
    виден в каждом слоте (warning + source)."""
    import time
    primary_base = _hot("models.llm_base_url", getattr(settings,
                                                       "LLM_BASE_URL", ""))
    primary_model = _hot("models.llm_model_name",
                         getattr(settings, "LLM_MODEL_NAME", ""))
    fb_base = _hot("models.llm_fallback_base_url")
    fb_model = _hot("models.llm_fallback_model")
    policy_mode = await _direct_policy_mode(chat_id)
    slots: list[dict] = []
    warnings: list[str] = []
    text_routing = collect_text_routing()

    async def _slot_entry(slot: str, label: str, base_url: str, model: str,
                          *, inherited_from: str | None = None,
                          policy: str | None = None,
                          note: str | None = None) -> None:
        try:
            budget = await auto.resolve_stage_budget(
                slot, base_url=base_url, model=model, mandatory_tokens=0)
            slots.append({
                "slot": slot,
                "label": label,
                "provider": capacity.detect_provider_class(base_url),
                "model": model,
                "inherited_from": inherited_from,
                "note": note,
                "capacity": {
                    "declared": budget.context_window,
                    "runtime": None,
                    "effective": budget.context_window,
                    "source": budget.source,
                    "fallback_used": budget.source
                    == capacity.SOURCE_FALLBACK,
                    # SMART D1/D2: планировочная 1M-оценка видна как
                    # не-подтверждённое значение (не «fallback-авария»).
                    "estimated": budget.source in (
                        capacity.SOURCE_ESTIMATED_UNKNOWN,
                        capacity.SOURCE_FALLBACK),
                },

                "budget": {
                    "mandatory_tokens": 0,
                    "output_reserve": budget.output_reserve,
                    "safety_reserve": budget.safety_reserve,
                    "auto_input_budget": budget.auto_input_budget,
                    "manual_cap": budget.manual_cap,
                    "effective_input_budget":
                        budget.effective_input_budget,
                },
                "policy_mode": policy or "auto",
                "coverage_policy": (auto.stage_policy(slot).coverage_policy
                                    if auto.stage_policy(slot) else None),
                "overflow_strategy": (
                    auto.stage_policy(slot).overflow_strategy
                    if auto.stage_policy(slot) else None),
                "observed": _observed(slot),
            })
            if budget.source == capacity.SOURCE_FALLBACK:
                warnings.append(
                    "capacity_fallback:%s" % slot)
        except Exception as exc:      # fail-open: слот с ошибкой не рушит всё
            logger.warning("model_slots: slot %s failed — skipped | %s",
                           slot, type(exc).__name__)
            warnings.append("slot_error:%s" % slot)

    # 1. Direct primary (+ policy Direct).
    if primary_model:
        await _slot_entry("direct.primary", "Прямые ответы", primary_base,
                           primary_model, policy=policy_mode)

    # Role cards are additive to the legacy slot list. Keys are never exposed.
    # 2. Direct fallback — слот только если пара настроена (§19).
    if fb_model:
        await _slot_entry("direct.fallback",
                          "Прямые ответы (резервная модель)",
                          fb_base or primary_base, fb_model,
                          policy=policy_mode)
    # 3/4. Summary L1/L2 — наследование компактной строкой (§14/§19).
    try:
        from services.summary_l1_clusterizer import resolve_l1_slot
        l1 = resolve_l1_slot()
        inherited_l1 = None if l1.dedicated else "direct.primary"
        await _slot_entry("summary.l1", "Саммари: кластеризатор (L1)",
                          l1.base_url, l1.model,
                          inherited_from=inherited_l1)
    except Exception as exc:      # pragma: no cover
        warnings.append("slot_error:summary.l1")
        logger.warning("model_slots: summary.l1 failed | %s",
                       type(exc).__name__)
    try:
        from services.summary_l2_writer import resolve_l2_slot_safe
        l2 = resolve_l2_slot_safe()
        inherited_l2 = None if l2.dedicated else "direct.primary"
        await _slot_entry("summary.l2", "Саммари: писатель статьи (L2)",
                          l2.base_url, l2.model,
                          inherited_from=inherited_l2)
    except Exception as exc:      # pragma: no cover
        warnings.append("slot_error:summary.l2")
        logger.warning("model_slots: summary.l2 failed | %s",
                       type(exc).__name__)
    # 5. summary.legacy — ТОЛЬКО когда активен Legacy fallback контур.
    try:
        legacy_on = bool(hot.get(
            "flags.summary_legacy_fallback_enabled",
            getattr(settings, "SUMMARY_LEGACY_FALLBACK_ENABLED", True)))
    except Exception:      # pragma: no cover
        legacy_on = False
    if legacy_on and primary_model:
        await _slot_entry("summary.legacy", "Саммари: Legacy-контур",
                          primary_base, primary_model,
                          inherited_from="direct.primary")
    # 6. intel.background — глобальная основная пара, одной строкой.
    if primary_model:
        await _slot_entry("intel.background",
                          "Фоновая память (dream/ностальгия/анти-клише)",
                          primary_base, primary_model,
                          inherited_from="direct.primary")
    # 7. intel.reflection — только если пара отличима (§19).
    try:
        slug = "intel_reflection"
        r_base = _hot(f"models.{slug}_base_url")
        r_model = _hot(f"models.{slug}_model_name")
        if r_model and (r_model != primary_model
                        or (r_base and r_base != primary_base)):
            await _slot_entry("intel.reflection", "Рефлексия (self-reflection)",
                              r_base or primary_base, r_model)
    except Exception:      # pragma: no cover - защитная ветка
        pass

    coverage = _summary_coverage()
    return {
        "generated_at": time.time(),
        "chat_id": chat_id,
        "policy_mode": policy_mode,
        "slots": slots,
        "text_routing": text_routing,
        "warnings": warnings,
        "summary_coverage": coverage,
        "capacity_metrics": capacity.capacity_metrics_snapshot(),
        "react_metrics": _react_metrics(),
    }


def _react_metrics() -> dict:
    try:
        from services.direct_llm_react import react_metrics_snapshot
        return react_metrics_snapshot()
    except Exception:      # pragma: no cover - защитная ветка
        return {}


__all__ = ["TextModelProfile", "collect_slots", "collect_text_routing",
           "resolve_text_profiles", "TEXT_TASKS", "collect_text_task_routing",
           "resolve_task_text_profiles", "resolve_task_override_profiles",
           "task_call_kwargs", "accepts_kwarg", "resolve_text_profile_reference",
           "text_task_config_key", "validate_text_task_assignment",
           "plan_text_task_assignment", "plan_text_role_reset",
           "plan_text_role_assignment",
           "legacy_task_keys", "same_endpoint", "_make_reader",
           "collect_text_connections", "connection_ref", "connection_secret_key",
           "is_connection_ref", "ConnectionNotFound",
           "plan_connection_create", "plan_connection_update",
           "plan_connection_delete", "log_chat_route_validation"]
