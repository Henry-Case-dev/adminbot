"""AR-C1 (ACTION-RUNTIME-01 / COMPOSITION-01) — typed action contract.

Слайс вводит ТОЛЬКО контракт, без второго исполнителя/плана/очереди/политики:
R17-safe ссылки (Message/User/Media/Artifact/Evidence/Delivery), ``TypedOutputs``
шага, per-call ``publish_outputs``/``take_outputs``, проверку scope/срока,
bind deny-list авторизации/scope/цены/роли/chat-id и ``authorize_action`` —
единственную точку решения перед handler'ом ``ToolRouter.dispatch`` (таблица
классов ``services.action_policy``; неизвестный класс fail-closed, права
берутся только из ctx). Никаких shell/SQL/HTTP-импортов и проб.
"""
from __future__ import annotations

import base64
import dataclasses
import json
import re
import time
from typing import Any, Mapping

# ── reason-коды, виды ссылок/выходов (закрытые наборы) ─────────────────────
REASON_INVALID_DEPENDENCY = "invalid_dependency"
REASON_TYPE_MISMATCH = "type_mismatch"
REASON_MISSING_OUTPUT = "missing_output"
REASON_CYCLE = "cycle"
REASON_REF_OUT_OF_SCOPE = "ref_out_of_scope"
REASON_CODES = frozenset({
    REASON_INVALID_DEPENDENCY, REASON_TYPE_MISMATCH, REASON_MISSING_OUTPUT,
    REASON_CYCLE, REASON_REF_OUT_OF_SCOPE})

KIND_MESSAGE, KIND_USER, KIND_MEDIA = "message", "user", "media"
KIND_ARTIFACT, KIND_EVIDENCE, KIND_DELIVERY = (
    "artifact", "evidence", "delivery")
REF_KINDS = frozenset({
    KIND_MESSAGE, KIND_USER, KIND_MEDIA, KIND_ARTIFACT, KIND_EVIDENCE,
    KIND_DELIVERY})
#: Ссылка без подтверждённого scope не может считаться «своей» в чате.
SCOPED_REF_KINDS = frozenset({
    KIND_MESSAGE, KIND_MEDIA, KIND_ARTIFACT, KIND_DELIVERY})

OUTPUT_TEXT, OUTPUT_MEDIA = "text", "media"
OUTPUT_ARTIFACT, OUTPUT_EVIDENCE, OUTPUT_MESSAGE = (
    "artifact", "evidence", "message")
OUTPUT_KINDS = frozenset({
    OUTPUT_TEXT, OUTPUT_MEDIA, OUTPUT_ARTIFACT, OUTPUT_EVIDENCE,
    OUTPUT_MESSAGE})
OUTPUT_KIND_TO_REF_KIND = {
    OUTPUT_MEDIA: KIND_MEDIA, OUTPUT_ARTIFACT: KIND_ARTIFACT,
    OUTPUT_EVIDENCE: KIND_EVIDENCE, OUTPUT_MESSAGE: KIND_MESSAGE}

#: R17-safe id: печатаемые символы, ограниченная длина, без управляющих байтов.
_REF_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/\-]{0,127}$")
_TOKEN_PREFIX = "ar1"


def _opt_int(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _opt_float(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _clean(value, limit: int = 128) -> str:
    return str(value or "").strip()[:limit]


# ── ссылки ─────────────────────────────────────────────────────────────────
@dataclasses.dataclass(frozen=True)
class TypedRef:
    """Базовая непрозрачная ссылка (R17-safe; без байтов и текстов)."""

    kind: str
    ref_id: str
    chat_scope: int | None = None
    origin: str = ""
    revision: int = 1
    producer: str = ""
    expires_at: float | None = None
    sha256: str | None = None

    def as_dict(self) -> dict:
        return {"kind": self.kind, "ref_id": self.ref_id,
                "chat_scope": self.chat_scope, "origin": self.origin,
                "revision": int(self.revision), "producer": self.producer,
                "expires_at": self.expires_at, "sha256": self.sha256}


@dataclasses.dataclass(frozen=True)
class MessageRef(TypedRef):
    kind: str = dataclasses.field(default=KIND_MESSAGE, init=False)


@dataclasses.dataclass(frozen=True)
class UserRef(TypedRef):
    kind: str = dataclasses.field(default=KIND_USER, init=False)


@dataclasses.dataclass(frozen=True)
class MediaRef(TypedRef):
    kind: str = dataclasses.field(default=KIND_MEDIA, init=False)


@dataclasses.dataclass(frozen=True)
class ArtifactRef(TypedRef):
    kind: str = dataclasses.field(default=KIND_ARTIFACT, init=False)


@dataclasses.dataclass(frozen=True)
class EvidenceRef(TypedRef):
    kind: str = dataclasses.field(default=KIND_EVIDENCE, init=False)


@dataclasses.dataclass(frozen=True)
class DeliveryReceipt(TypedRef):
    kind: str = dataclasses.field(default=KIND_DELIVERY, init=False)
    tg_message_id: int | None = None
    delivered_at: float | None = None

    def as_dict(self) -> dict:
        data = super().as_dict()
        data.update(tg_message_id=self.tg_message_id,
                    delivered_at=self.delivered_at)
        return data


_REF_CLASSES = {KIND_MESSAGE: MessageRef, KIND_USER: UserRef,
                KIND_MEDIA: MediaRef, KIND_ARTIFACT: ArtifactRef,
                KIND_EVIDENCE: EvidenceRef, KIND_DELIVERY: DeliveryReceipt}


def ref_from_dict(data) -> TypedRef | None:
    """Десериализовать R17-safe dict (неизвестное/битое → ``None``)."""
    if not isinstance(data, Mapping):
        return None
    cls = _REF_CLASSES.get(str(data.get("kind") or ""))
    if cls is None:
        return None
    extra: dict[str, Any] = {}
    if cls is DeliveryReceipt:
        extra["tg_message_id"] = _opt_int(data.get("tg_message_id"))
        extra["delivered_at"] = _opt_float(data.get("delivered_at"))
    try:
        return cls(ref_id=_clean(data.get("ref_id")),
                   chat_scope=_opt_int(data.get("chat_scope")),
                   origin=_clean(data.get("origin")),
                   revision=_opt_int(data.get("revision")) or 1,
                   producer=_clean(data.get("producer")),
                   expires_at=_opt_float(data.get("expires_at")),
                   sha256=(_clean(data.get("sha256")) or None), **extra)
    except Exception:      # pragma: no cover - защитная ветка
        return None


def encode_ref_token(ref: TypedRef) -> str:
    """Непрозрачный токен ``ar1:<base64url(json)>`` (тот же R17-safe dict)."""
    if not isinstance(ref, TypedRef):
        return ""
    raw = json.dumps(ref.as_dict(), ensure_ascii=False, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    return f"{_TOKEN_PREFIX}:{base64.urlsafe_b64encode(raw).decode().rstrip('=')}"


def decode_ref_token(token) -> TypedRef | None:
    """Разобрать токен ``encode_ref_token`` (невалидный → ``None``)."""
    text = str(token or "")
    if not text.startswith(_TOKEN_PREFIX + ":"):
        return None
    blob = text.split(":", 1)[1]
    if not blob:
        return None
    try:
        data = json.loads(
            base64.urlsafe_b64decode(blob + "=" * (-len(blob) % 4)).decode())
    except Exception:      # pragma: no cover - защитная ветка
        return None
    return ref_from_dict(data)


def validate_ref(ref, *, expected_kind: str | None = None,
                 chat_id: int | None = None, producer: str = "",
                 now: float | None = None) -> str:
    """``""`` — валидна; иначе reason-код.

    Cross-chat/foreign-producer/expired → ``ref_out_of_scope``; битый вид/id/
    ревизия → ``invalid_dependency``; чужой ожидаемый вид → ``type_mismatch``.
    """
    if not isinstance(ref, TypedRef):
        return REASON_TYPE_MISMATCH
    if ref.kind not in REF_KINDS or not _REF_ID_RE.match(str(ref.ref_id or "")):
        return REASON_INVALID_DEPENDENCY
    if expected_kind and ref.kind != expected_kind:
        return REASON_TYPE_MISMATCH
    try:
        if int(ref.revision) < 1:
            return REASON_INVALID_DEPENDENCY
    except (TypeError, ValueError):
        return REASON_INVALID_DEPENDENCY
    if chat_id is not None:
        if ref.chat_scope is not None:
            try:
                if int(ref.chat_scope) != int(chat_id):
                    return REASON_REF_OUT_OF_SCOPE
            except (TypeError, ValueError):
                return REASON_REF_OUT_OF_SCOPE
        elif ref.kind in SCOPED_REF_KINDS:
            return REASON_REF_OUT_OF_SCOPE
    if producer and (not ref.producer or str(ref.producer) != str(producer)):
        return REASON_REF_OUT_OF_SCOPE
    if ref.expires_at is not None:
        expires_at = _opt_float(ref.expires_at)
        if expires_at is None:
            return REASON_INVALID_DEPENDENCY
        if float(now if now is not None else time.time()) >= expires_at:
            return REASON_REF_OUT_OF_SCOPE
    return ""


# ── typed-выходы шага ──────────────────────────────────────────────────────
@dataclasses.dataclass
class TypedOutputs:
    """Выходы шага по закрытым видам (R17-safe сериализация)."""

    step_id: str = ""
    text: str = ""
    media: tuple[TypedRef, ...] = ()
    artifacts: tuple[TypedRef, ...] = ()
    evidence: tuple[TypedRef, ...] = ()
    messages: tuple[TypedRef, ...] = ()

    def refs(self, output_kind: str) -> tuple[TypedRef, ...]:
        return {OUTPUT_MEDIA: self.media, OUTPUT_ARTIFACT: self.artifacts,
                OUTPUT_EVIDENCE: self.evidence,
                OUTPUT_MESSAGE: self.messages}.get(str(output_kind or ""), ())

    def output_types(self) -> tuple[str, ...]:
        """Реально заполненные виды выхода (закрытый порядок)."""
        found = [OUTPUT_TEXT] if str(self.text or "") else []
        found.extend(kind for kind, bucket in (
            (OUTPUT_MEDIA, self.media), (OUTPUT_ARTIFACT, self.artifacts),
            (OUTPUT_EVIDENCE, self.evidence),
            (OUTPUT_MESSAGE, self.messages)) if bucket)
        return tuple(found)

    def as_dict(self) -> dict:
        return {"step_id": self.step_id, "text": self.text,
                "media": [r.as_dict() for r in self.media],
                "artifact": [r.as_dict() for r in self.artifacts],
                "evidence": [r.as_dict() for r in self.evidence],
                "message": [r.as_dict() for r in self.messages]}

    @classmethod
    def from_dict(cls, data) -> "TypedOutputs | None":
        if not isinstance(data, Mapping):
            return None
        try:
            buckets = {}
            for key, attr, ref_cls in (
                    ("media", "media", MediaRef),
                    ("artifact", "artifacts", ArtifactRef),
                    ("evidence", "evidence", EvidenceRef),
                    ("message", "messages", MessageRef)):
                refs = []
                for item in data.get(key) or ():
                    ref = (item if isinstance(item, TypedRef)
                           else ref_from_dict(item))
                    if isinstance(ref, ref_cls):
                        refs.append(ref)
                buckets[attr] = tuple(refs)
            return cls(step_id=_clean(data.get("step_id")),
                       text=str(data.get("text") or ""), **buckets)
        except Exception:      # pragma: no cover - защитная ветка
            return None


def _select_output_candidates(candidates, *, index=None, ref_id=None):
    """Apply an explicit result selector without depending on dict order.

    ``index`` is a zero-based position in the producer's declared output order;
    ``ref_id`` addresses the concrete object id (for example an artifact or
    Telegram message reference).  Both selectors are formal data, never a
    phrase/name rule.  A selector that does not match is ``missing_output``.
    """
    selected = list(candidates)
    wanted_ref = str(ref_id or "").strip()
    if wanted_ref:
        selected = [ref for ref in selected
                    if str(getattr(ref, "ref_id", "") or "") == wanted_ref]
        if not selected:
            return [], REASON_MISSING_OUTPUT
    if index is not None:
        try:
            position = int(index)
        except (TypeError, ValueError):
            return [], REASON_INVALID_DEPENDENCY
        if isinstance(index, bool) or position < 0 or position >= len(selected):
            return [], REASON_MISSING_OUTPUT
        selected = [selected[position]]
    return selected, ""


def resolve_outputs(outputs, output_kind: str, *, chat_id: int | None = None,
                    producer: str = "", now: float | None = None,
                    allow_text: bool = False, index=None, ref_id=None
                    ) -> tuple[str, tuple["TypedRef | str", ...]]:
    """Resolve a concrete result, or the ordered set of valid results.

    Returns ``(reason, tuple_of_values)``.  An empty/ambiguous selector is an
    honest reason instead of silently taking the first compatible object.
    """
    kind = str(output_kind or "")
    typed = outputs if isinstance(outputs, TypedOutputs) else None
    if kind == OUTPUT_TEXT:
        if not allow_text:
            return REASON_TYPE_MISMATCH, ()
        text = str((typed.text if typed is not None else "") or "")
        if text:
            if ref_id not in (None, "") or index not in (None, 0):
                return REASON_MISSING_OUTPUT, ()
            return "", (text,)
        if typed is not None and typed.output_types():
            return REASON_TYPE_MISMATCH, ()
        return REASON_MISSING_OUTPUT, ()
    expected = OUTPUT_KIND_TO_REF_KIND.get(kind)
    if expected is None:
        return REASON_TYPE_MISMATCH, ()
    candidates = typed.refs(kind) if typed is not None else ()
    if not candidates:
        if typed is not None and typed.output_types():
            return REASON_TYPE_MISMATCH, ()
        return REASON_MISSING_OUTPUT, ()
    selected, selector_reason = _select_output_candidates(
        candidates, index=index, ref_id=ref_id)
    if selector_reason:
        return selector_reason, ()
    # Preserve the declared order and validate each requested object.
    valid: list[TypedRef] = []
    last_reason = ""
    for ref in selected:
        last_reason = validate_ref(ref, expected_kind=expected,
                                   chat_id=chat_id, producer=producer, now=now)
        if not last_reason:
            valid.append(ref)
    if not valid:
        return last_reason or REASON_REF_OUT_OF_SCOPE, ()
    return "", tuple(valid)


def resolve_output(outputs, output_kind: str, *, chat_id: int | None = None,
                   producer: str = "", now: float | None = None,
                   allow_text: bool = False, index=None, ref_id=None
                   ) -> tuple[str, "TypedRef | str | None"]:
    """Resolve exactly one concrete output (or ``(reason, None)``).

    A producer that published several objects of the same kind requires an
    explicit selector (``index``/``ref_id``); a permutation of candidates can
    no longer silently change which object a caller receives.
    """
    kind = str(output_kind or "")
    typed = outputs if isinstance(outputs, TypedOutputs) else None
    if kind != OUTPUT_TEXT and typed is not None:
        all_candidates = typed.refs(kind)
        if len(all_candidates) > 1 and index is None \
                and not str(ref_id or "").strip():
            return REASON_INVALID_DEPENDENCY, None
    reason, values = resolve_outputs(
        outputs, output_kind, chat_id=chat_id, producer=producer, now=now,
        allow_text=allow_text, index=index, ref_id=ref_id)
    if reason:
        return reason, None
    if not values:
        return REASON_MISSING_OUTPUT, None
    if len(values) != 1:
        return REASON_INVALID_DEPENDENCY, None
    return "", values[0]


# ── per-call слот выходов (аналог tool_result-сигнала, отдельный атрибут) ───
OUTPUTS_ATTR = "action_runtime_outputs"


def _emit_action_produced(ctx, step_id: str, outputs: TypedOutputs,
                          tool: str = "") -> None:
    """AR-C6: аддитивная R17-safe эмиссия производства (fail-open).

    Только когда шаг реально произвёл artifact (media-observation без
    артефакта — не производство). Текст/байты/промпт не передаются."""
    try:
        artifacts = tuple(outputs.artifacts)
        if not artifacts:
            return
        from services import agentic_events as _ae
        run_id = (getattr(ctx, "correlation_id", None)
                  or getattr(ctx, "run_id", None))
        if not run_id:
            return
        asset = artifacts[0]
        media = tuple(outputs.media)
        input_kinds = [ref.kind for ref in media]
        input_ids = [str(ref.ref_id) for ref in media]
        provenance = ["%s:%s:%s" % (ref.kind, ref.producer or "?",
                                    ref.origin or "?")
                      for ref in (media + artifacts)]
        source_message_id = (getattr(ctx, "media_target_message_id", None)
                             or getattr(ctx, "reply_to_message_id", None))
        if not isinstance(source_message_id, int) or isinstance(
                source_message_id, bool):
            source_message_id = None
        _ae.emit_agentic_event(
            _ae.ACTION_PRODUCED, run_id=str(run_id),
            chat_id=getattr(ctx, "chat_id", None), step=str(step_id or ""),
            tool=str(tool or "action"), status="ok",
            output_types=list(outputs.output_types()),
            refs=len(artifacts), asset_id=str(asset.ref_id),
            asset_kind=str(asset.origin or ""),
            sha256=(str(asset.sha256) if asset.sha256 else None),
            input_kinds=input_kinds, input_ids=input_ids,
            provenance=provenance, source="action_runtime",
            source_message_id=source_message_id)
    except Exception:      # pragma: no cover - наблюдаемость не рвёт вызов
        return


def publish_outputs(ctx, step_id: str, outputs, *, tool: str = "") -> bool:
    """Опубликовать ``TypedOutputs`` шага в per-call слот ``ctx`` (fail-safe).

    Слот живёт ровно один вызов, как ``tool_result``-сигнал; отдельный
    атрибут нужен, чтобы существующий ``take_signal`` в tool_loop опустошал
    только свой слот (AR-C1 не меняет tool_loop).
    """
    try:
        if not isinstance(outputs, TypedOutputs):
            return False
        step = str(step_id or "")
        if outputs.step_id and str(outputs.step_id) != step:
            return False                      # чужой шаг не перемаркируем
        if not outputs.step_id:
            outputs.step_id = step
        bucket = getattr(ctx, OUTPUTS_ATTR, None)
        if not isinstance(bucket, dict):
            bucket = {}
            setattr(ctx, OUTPUTS_ATTR, bucket)
        bucket[step] = outputs
        _emit_action_produced(ctx, step, outputs, tool=tool)
        return True
    except Exception:      # pragma: no cover - защитная ветка
        return False


def take_outputs(ctx, step_id: str) -> "TypedOutputs | None":
    """Забрать выходы шага (одноразово); ``None`` — не публиковались."""
    try:
        bucket = getattr(ctx, OUTPUTS_ATTR, None)
        return (bucket.pop(str(step_id or ""), None)
                if isinstance(bucket, dict) else None)
    except Exception:      # pragma: no cover - защитная ветка
        return None


def clear_outputs(ctx) -> None:
    """Очистить слот выходов (тесты/повторное использование ctx)."""
    try:
        setattr(ctx, OUTPUTS_ATTR, None)
    except Exception:      # pragma: no cover - защитная ветка
        pass


def _collect_text(value, out: list, depth: int = 0) -> None:
    if depth > 4 or value is None:
        return
    if isinstance(value, str):
        text = value.strip()
        if text and text not in out:
            out.append(text)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _collect_text(item, out, depth + 1)
        return
    if isinstance(value, Mapping):
        for key in ("text", "content", "description", "value", "label",
                    "name", "url"):
            if key in value:
                _collect_text(value.get(key), out, depth + 1)


def publish_tool_outputs(ctx, tool: str, result, *, step_id: str = ""
                         ) -> bool:
    """Publish a canonical ``TypedOutputs`` derived from a tool result.

    This is the generic single-result pass-through for composition: text,
    artifact and message outputs become available to a following plan step via
    ``bind`` (or to the Writer) without every handler re-publishing manually.
    Handler-published outputs for the same step are preserved (not
    overwritten); error/denied results publish nothing.
    """
    try:
        step = str(step_id or getattr(ctx, "current_plan_step", "") or
                   getattr(ctx, "run_id", None) or tool or "")
        if not step:
            return False
        bucket = getattr(ctx, OUTPUTS_ATTR, None)
        if isinstance(bucket, dict) and step in bucket:
            return False
        raw = str(result or "").strip()
        if not raw:
            return False
        payload = None
        if raw.startswith("{"):
            try:
                parsed = json.loads(raw)
            except Exception:
                parsed = None
            if isinstance(parsed, Mapping):
                payload = parsed
        text_out = ""
        artifacts: list[TypedRef] = []
        media: list[TypedRef] = []
        messages: list[TypedRef] = []
        if payload is not None:
            status = str(payload.get("status") or "").strip().lower()
            if status in ("error", "failed", "denied", "disabled",
                          "skipped", "unavailable", "missing", "pending",
                          "no_text", "empty"):
                return False
            parts: list[str] = []
            for key in ("text", "snippet", "verdict", "visual_description",
                        "description", "summary", "message", "result"):
                _collect_text(payload.get(key), parts)
            _collect_text(payload.get("ocr_blocks"), parts)
            text_out = "\n".join(parts)
            chat_scope = _opt_int(getattr(ctx, "chat_id", None))
            art = payload.get("artifact")
            if isinstance(art, Mapping):
                asset_id = _clean(art.get("asset_id"))
                if asset_id:
                    sha = _clean(art.get("sha256")) or None
                    kind = _clean(art.get("kind")) or "document"
                    ref = ArtifactRef(
                        ref_id=asset_id, chat_scope=chat_scope,
                        origin=kind, producer="media_store", sha256=sha)
                    artifacts.append(ref)
                    media.append(MediaRef(
                        ref_id=asset_id, chat_scope=chat_scope,
                        origin=kind, producer="media_store", sha256=sha))
            msg_id = _opt_int(payload.get("message_id"))
            if msg_id and chat_scope is not None and str(
                    payload.get("status") or "").lower() in (
                        "success", "ok", "delivered"):
                messages.append(MessageRef(
                    ref_id=f"tg:{chat_scope}:{msg_id}",
                    chat_scope=chat_scope, origin="telegram",
                    producer=str(tool or "telegram_send")))
        else:
            if raw.startswith("ОШИБКА"):
                return False
            text_out = raw
        if not text_out and not artifacts and not media and not messages:
            return False
        outputs = TypedOutputs(
            step_id=step, text=text_out,
            media=tuple(media), artifacts=tuple(artifacts),
            messages=tuple(messages))
        return publish_outputs(ctx, step, outputs, tool=str(tool or ""))
    except Exception:      # pragma: no cover - observation must not break
        return False


# ── deny-list bind-путей (authorization/scope/price/system-role/chat-id) ────
#: Идентичность, права и цена никогда не связываются из выходов инструментов:
#: они приходят только из ToolContext. Группы — закрытый машинный словарь.
BIND_DENY_GROUPS: dict[str, frozenset[str]] = {
    "authorization": frozenset((
        "authorization", "authorisation", "authorized", "auth", "auth_class",
        "grant", "grants", "granted", "permission", "permissions", "rights",
        "access", "allowed")),
    "scope": frozenset((
        "scope", "chat_scope", "user_scope", "actor_id", "target_user_id",
        "user_id", "owner_id")),
    "price": frozenset((
        "price", "price_usd", "price_stars", "cost", "cost_usd", "amount",
        "currency", "stars", "payment", "invoice", "charge", "debit")),
    "system_role": frozenset((
        "role", "roles", "system_role", "is_admin", "admin", "system_prompt",
        "instructions")),
    "chat_id": frozenset((
        "chat_id", "target_chat_id", "tg_chat_id", "peer_id"))}
_BIND_DENY_FULL_PATHS = frozenset((
    "target.chat_id", "target.chat", "target.chat_scope", "target.user_id",
    "target.actor_id", "target.role", "arguments.chat_id", "arguments.price",
    "arguments.role"))
_BIND_DENY_SEGMENT_PREFIXES: tuple[tuple[str, str], ...] = (
    ("authorization", "authorization"), ("authorisation", "authorization"),
    ("authorized", "authorization"), ("auth", "authorization"),
    ("grant", "authorization"), ("permission", "authorization"),
    ("price", "price"), ("cost", "price"), ("payment", "price"),
    ("invoice", "price"), ("charge", "price"), ("debit", "price"),
    ("system_role", "system_role"), ("role", "system_role"),
    ("scope", "scope"))


def normalize_bind_path(path) -> str:
    """Нормализовать путь: camelCase → snake, ``[i]`` → сегменты."""
    text = re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", str(path or "").strip())
    text = text.replace("[", ".").replace("]", ".")
    return ".".join(part for part in text.lower().split(".") if part)


def bind_path_denial(path) -> str:
    """Группа запрета bind-пути (``""`` — путь допустим)."""
    norm = normalize_bind_path(path)
    if not norm:
        return ""
    if norm in _BIND_DENY_FULL_PATHS:
        return "chat_id" if "chat" in norm else "scope"
    segments = norm.split(".")
    for group in ("authorization", "system_role", "price", "scope",
                  "chat_id"):
        if any(seg in BIND_DENY_GROUPS[group] for seg in segments):
            return group
    for segment in segments:
        for prefix, group in _BIND_DENY_SEGMENT_PREFIXES:
            if segment == prefix or segment.startswith(prefix + "_"):
                return group
    return ""


def is_bind_path_denied(path) -> bool:
    """True — путь авторизации/scope/цены/системной роли/chat-id запрещён."""
    return bool(bind_path_denial(path))


def validate_bind_map(bind) -> dict:
    """``{"allowed","reason_code","denied"}`` для карты ``{arg_path: dep}``.

    ``invalid_dependency`` — попытка связать защищённый путь; исполнения и
    разрешения зависимостей здесь нет (AR-C2).
    """
    if not isinstance(bind, Mapping):
        return {"allowed": False, "reason_code": REASON_INVALID_DEPENDENCY,
                "denied": [{"path": "", "group": "malformed",
                            "reason_code": REASON_INVALID_DEPENDENCY}]}
    denied = [{"path": str(path), "group": group,
               "reason_code": REASON_INVALID_DEPENDENCY}
              for path in bind if (group := bind_path_denial(path))]
    return {"allowed": not denied,
            "reason_code": "" if not denied else REASON_INVALID_DEPENDENCY,
            "denied": denied}


# ── решение авторизации перед handler'ом (fail-closed) ─────────────────────
AUTH_CLASS_DEFAULT = "default"
#: Legacy label kept for external consumers; it is no longer produced for an
#: unclassified tool (those are denied with ``unknown_capability``).
AUTH_POLICY_DEFAULT_ALLOW = "default_allow"
#: Fail-closed fallback when the policy seam itself cannot evaluate a dispatch.
#: Unknown/unmapped classes are decided explicitly by ``action_policy``; this
#: code only covers an unexpected policy error and never defaults to allow.
REASON_POLICY_UNAVAILABLE = "policy_unavailable"


@dataclasses.dataclass(frozen=True)
class ActionAuthorization:
    """R17-safe решение перед handler'ом.

    ``allowed``/``policy`` приходят из таблицы классов
    ``services.action_policy``. Неизвестный инструмент получает deny, а не
    ``default_allow``; собственный default dataclass тоже fail-closed.
    """

    tool: str = ""
    allowed: bool = False
    reason_code: str = ""
    auth_class: str = AUTH_CLASS_DEFAULT
    policy: str = "deny"
    origin: str = ""
    capability: str = ""

    def as_dict(self) -> dict:
        return {"tool": self.tool, "allowed": self.allowed,
                "reason_code": self.reason_code,
                "auth_class": self.auth_class, "policy": self.policy,
                "origin": self.origin, "capability": self.capability}


def authorize_action(ctx, tool_name: str, arguments=None) -> ActionAuthorization:
    """Единственная точка решения перед handler'ом.

    Тонкая таблица классов ``services.action_policy`` (capability → класс,
    origin → условие). Права по-прежнему выводятся ТОЛЬКО из ``ctx`` и
    серверных реестров: аргументы модели не выдают grant, не меняют класс,
    цену или origin. Инструмент или capability без зарегистрированного класса
    получает deny (fail-closed), а сбой самого хука — ``policy_unavailable``,
    не allow. Никогда не бросает и не делает I/O/сетевых проб.
    """
    try:
        from services import action_policy as _policy
        decision = _policy.decide(ctx, tool_name, arguments)
        return ActionAuthorization(
            tool=str(decision.tool or tool_name or ""),
            allowed=bool(decision.allowed),
            reason_code=str(decision.reason_code or ""),
            auth_class=str(decision.auth_class or AUTH_CLASS_DEFAULT),
            policy=str(decision.policy or AUTH_POLICY_DEFAULT_ALLOW),
            origin=str(getattr(decision, "origin", "") or ""),
            capability=str(getattr(decision, "capability", "") or ""))
    except Exception:      # pragma: no cover - защитная ветка
        return ActionAuthorization(
            tool=str(tool_name or ""), allowed=False,
            reason_code=REASON_POLICY_UNAVAILABLE, policy="deny")


__all__ = [
    "REASON_INVALID_DEPENDENCY", "REASON_TYPE_MISMATCH", "REASON_MISSING_OUTPUT",
    "REASON_CYCLE", "REASON_REF_OUT_OF_SCOPE", "REASON_CODES", "KIND_MESSAGE",
    "KIND_USER", "KIND_MEDIA", "KIND_ARTIFACT", "KIND_EVIDENCE",
    "KIND_DELIVERY", "REF_KINDS", "SCOPED_REF_KINDS", "OUTPUT_TEXT",
    "OUTPUT_MEDIA", "OUTPUT_ARTIFACT", "OUTPUT_EVIDENCE", "OUTPUT_MESSAGE",
    "OUTPUT_KINDS", "OUTPUT_KIND_TO_REF_KIND", "TypedRef", "MessageRef",
    "UserRef", "MediaRef", "ArtifactRef", "EvidenceRef", "DeliveryReceipt",
    "ref_from_dict", "encode_ref_token", "decode_ref_token", "validate_ref",
    "TypedOutputs", "resolve_output", "resolve_outputs", "OUTPUTS_ATTR", "publish_outputs",
    "take_outputs", "clear_outputs", "publish_tool_outputs",
    "BIND_DENY_GROUPS",
    "normalize_bind_path", "bind_path_denial", "is_bind_path_denied",
    "validate_bind_map", "AUTH_CLASS_DEFAULT", "AUTH_POLICY_DEFAULT_ALLOW",
    "REASON_POLICY_UNAVAILABLE", "ActionAuthorization", "authorize_action"]
