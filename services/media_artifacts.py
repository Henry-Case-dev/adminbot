"""Durable managed media artifact store for the universal Action Router.

Downloaded media (images, video, audio, documents) must survive between tool
calls of a composite task, across active durable obligations, normal image
generation and restarts, and be addressable by a chat-scoped artifact id.

Storage is intentionally simple and durable — no new database/table:

* bytes live in a dedicated subdirectory of the existing managed artifact
  directory (``image_generation.artifact_dir()/media_artifacts``), so the
  ordinary image-generation retention sweep never evicts them;
* a small JSON sidecar records chat scope, original filename/MIME/kind/size
  and SHA-256; the existing ``mca_media_assets`` registry is updated
  best-effort when a DatabaseService is available;
* retention protects artifacts referenced by active durable obligations /
  directives / jobs / orders (and explicit durable ``refs/`` markers) and
  prunes only unreferenced files beyond the existing bounded keep policy.

No network/shell/exec work is performed and raw URLs/bytes are never logged.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import mimetypes
import os
import re
import shutil
import time
from pathlib import Path

from services import action_runtime as _ar

logger = logging.getLogger(__name__)

ASSET_ID_RE = re.compile(r"^med_[0-9a-f]{32}$")
STORE_SUBDIR = "media_artifacts"
META_SUBDIR = "meta"
REFS_SUBDIR = "refs"
REF_ENV_KEEP = "MEDIA_ARTIFACT_KEEP"
_DEFAULT_KEEP = 500
_STREAM_CHUNK = 1024 * 128

_SUFFIX_BY_MIME = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/bmp": ".bmp",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "video/x-matroska": ".mkv",
    "video/x-msvideo": ".avi",
    "audio/mpeg": ".mp3",
    "audio/ogg": ".ogg",
    "audio/opus": ".opus",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mp4": ".m4a",
    "audio/flac": ".flac",
    "application/pdf": ".pdf",
}
_MIME_BY_SUFFIX = {value: key for key, value in _SUFFIX_BY_MIME.items()}

_MIME_ALIASES = {
    "image/jpg": "image/jpeg",
    "video/mov": "video/quicktime",
    "audio/mp3": "audio/mpeg",
    "audio/x-mpeg": "audio/mpeg",
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
    "audio/m4a": "audio/mp4",
}

# Tables/columns scanned for active durable references.  Read-only; each query
# is wrapped fail-open when a table/column does not exist in a test fixture.
_ACTIVE_DB_QUERIES = (
    ("action_directives",
     "SELECT chat_id AS row_chat, directive_id, steps_json, targets_json, "
     "limits_json, source_text FROM action_directives "
     "WHERE state IN ('active','paused','stopped')"),
    ("action_directive_steps",
     "SELECT d.chat_id AS row_chat, s.directive_id, s.result_json "
     "FROM action_directive_steps s "
     "JOIN action_directives d ON d.directive_id = s.directive_id "
     "WHERE d.state IN ('active','paused','stopped')"),
    ("task_jobs",
     "SELECT NULL AS row_chat, job_id, payload, result_ref FROM task_jobs "
     "WHERE status IN ('queued','running')"),
    ("shop_orders",
     "SELECT COALESCE(chat_id, origin_chat_id) AS row_chat, order_id, "
     "quote_json, execution_ref FROM shop_orders "
     "WHERE status IN ('draft','quoted','awaiting_payment','paid',"
     "'authorized_unpaid','executing')"),
    ("obligation_effects",
     "SELECT NULL AS row_chat, effect_key, desired_json, observed_json "
     "FROM obligation_effects WHERE state IN ('pending','unknown')"),
    # Pending event occurrences reference their attachment durably until the
    # occurrence is processed; a pending media event must protect its resource
    # across restarts and retention sweeps.
    ("action_directive_events",
     "SELECT e.chat_id AS row_chat, e.directive_id, e.event_key, "
     "e.content_json FROM action_directive_events e "
     "JOIN action_directives d ON d.directive_id = e.directive_id "
     "WHERE e.state = 'pending' AND d.state IN ('active','paused','stopped')"),
    # Active shop panel drafts keep their attached task media refs durable
    # until the draft is terminal/cancelled/expired; the query takes one
    # parameter (current epoch seconds) supplied by _db_active_asset_ids.
    ("shop_panel_drafts",
     "SELECT chat_id AS row_chat, token, product_key, stage, description, "
     "image_file_id, reply_target_json, preview_text FROM shop_panel_drafts "
     "WHERE superseded = 0 "
     "AND stage NOT IN ('done', 'cancelled', 'expired') "
     "AND expires_at > ?"),
)

#: Opaque ``action_runtime.encode_ref_token`` tokens embedded in durable rows.
_REF_TOKEN_RE = re.compile(r"ar1:[A-Za-z0-9_-]+")


@dataclasses.dataclass(frozen=True)
class MediaArtifact:
    asset_id: str
    chat_id: int
    path: Path
    filename: str
    mime: str
    kind: str
    sha256: str
    byte_size: int
    stored: bool = True
    #: Long-lived Telegram file identity persisted with the artifact metadata.
    #: Never rendered to model prompts/logs; used only to hydrate bytes after a
    #: restart or temporary-cache cleanup when the bytes are not yet stored.
    telegram_file_id: str = ""
    telegram_file_unique_id: str = ""
    tg_message_id: int | None = None
    source: str = ""

    def as_ref(self):
        return _ar.ArtifactRef(
            ref_id=self.asset_id, chat_scope=int(self.chat_id),
            origin=self.kind, producer="media_store",
            sha256=self.sha256 or None)

    def media_ref(self):
        return _ar.MediaRef(
            ref_id=self.asset_id, chat_scope=int(self.chat_id),
            origin=self.kind, producer="media_store",
            sha256=self.sha256 or None)

    def as_dict(self) -> dict:
        return {
            "asset_id": self.asset_id,
            "kind": self.kind,
            "mime": self.mime,
            "filename": self.filename,
            "bytes": int(self.byte_size),
            "sha256": self.sha256,
            "stored": bool(self.stored),
        }

    def reference_dict(self) -> dict:
        """Public durable-reference description (no raw Telegram file id)."""
        data = self.as_dict()
        if self.tg_message_id is not None:
            data["message_id"] = int(self.tg_message_id)
        if self.source:
            data["source"] = self.source
        return data


def _legacy_dir() -> Path:
    from services import image_generation as _ig
    return _ig.artifact_dir()


def _store_dir() -> Path:
    return _legacy_dir() / STORE_SUBDIR


def media_dir() -> Path:
    """Public durable media directory (created lazily)."""
    directory = _store_dir()
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _meta_dir() -> Path:
    directory = _store_dir() / META_SUBDIR
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _refs_dir() -> Path:
    directory = _store_dir() / REFS_SUBDIR
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _keep_limit() -> int:
    try:
        return max(0, int(os.getenv(REF_ENV_KEEP,
                                    str(_DEFAULT_KEEP))))
    except (TypeError, ValueError):
        return _DEFAULT_KEEP


def normalize_mime(mime: str, filename: str = "") -> str:
    raw = str(mime or "").split(";", 1)[0].strip().lower()
    if raw in _MIME_ALIASES:
        raw = _MIME_ALIASES[raw]
    if raw and raw != "application/octet-stream":
        return raw
    guessed = mimetypes.guess_type(str(filename or ""))[0] or ""
    guessed = guessed.lower()
    return _MIME_ALIASES.get(guessed, guessed)


def sniff_mime(data: bytes, *, filename: str = "", declared_mime: str = ""
               ) -> str:
    """Determine MIME from bytes first, then declared header/filename."""
    blob = bytes(data or b"")
    if not blob:
        return ""
    try:
        from services import mca_vision as _vision
        sniffed = _vision.sniff_image(blob)
        if sniffed:
            return str(sniffed[0])
    except Exception:
        pass
    if blob[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if blob[:2] == b"\xff\xd8":
        return "image/jpeg"
    if blob[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        return "image/webp"
    if len(blob) >= 12 and blob[4:8] == b"ftyp":
        return "video/mp4"
    if blob[:4] == b"\x1a\x45\xdf\xa3":
        return "video/webm"
    if blob[:4] == b"OggS":
        return "audio/ogg"
    if blob[:4] == b"RIFF" and blob[8:12] == b"WAVE":
        return "audio/wav"
    if blob[:3] == b"ID3" or blob[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mpeg"
    if blob[:4] == b"fLaC":
        return "audio/flac"
    if blob[:4] == b"%PDF":
        return "application/pdf"
    declared = normalize_mime(declared_mime, filename)
    if declared:
        return declared
    return normalize_mime("", filename) or "application/octet-stream"


def kind_for_mime(mime: str, filename: str = "") -> str:
    m = normalize_mime(mime, filename)
    suffix = Path(str(filename or "")).suffix.lower()
    if m == "image/gif" or suffix == ".gif":
        return "animation"
    if m.startswith("image/"):
        return "photo"
    if m.startswith("video/"):
        return "video"
    if m.startswith("audio/"):
        return "voice" if (m == "audio/ogg" and suffix == ".ogg") else "audio"
    return "document"


def _suffix(mime: str, filename: str = "") -> str:
    m = normalize_mime(mime, filename)
    suffix = _SUFFIX_BY_MIME.get(m)
    if suffix:
        return suffix
    guessed = Path(str(filename or "")).suffix.lower()
    if guessed and len(guessed) <= 8 and guessed[1:].isalnum():
        return guessed
    return ".bin"


def _asset_id(chat_id: int, kind: str, digest: str, suffix: str) -> str:
    seed = "|".join((str(int(chat_id)), str(kind or ""), str(suffix),
                     str(digest)))
    return "med_" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:32]


def _file_digest(path: Path) -> tuple[str, int]:
    hasher = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(_STREAM_CHUNK)
            if not chunk:
                break
            size += len(chunk)
            hasher.update(chunk)
    return hasher.hexdigest(), size


def _read_head(path: Path, size: int = 64) -> bytes:
    try:
        with path.open("rb") as handle:
            return handle.read(size)
    except OSError:
        return b""


def _meta_path(asset_id: str) -> Path:
    return _meta_dir() / f"{asset_id}.json"


def _ref_path(asset_id: str) -> Path:
    return _refs_dir() / f"{asset_id}.json"


def _write_json_atomic(path: Path, payload: dict) -> None:
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def _read_meta(asset_id: str) -> dict:
    try:
        raw = _meta_path(asset_id).read_text(encoding="utf-8")
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _write_meta(artifact: MediaArtifact, *, created_at: float | None = None
                ) -> None:
    existing = _read_meta(artifact.asset_id)
    created = created_at
    if created is None:
        try:
            created = float(existing.get("created_at"))
        except (TypeError, ValueError):
            created = time.time()
    payload = {
        "asset_id": artifact.asset_id,
        "chat_id": int(artifact.chat_id),
        "stored_name": (artifact.path.name if artifact.stored else
                        str(existing.get("stored_name") or "")),
        "filename": artifact.filename,
        "mime": artifact.mime,
        "kind": artifact.kind,
        "sha256": artifact.sha256,
        "byte_size": int(artifact.byte_size),
        "created_at": float(created),
    }
    file_id = str(artifact.telegram_file_id
                  or existing.get("file_id") or "")
    if file_id:
        payload["file_id"] = file_id
    unique_id = str(artifact.telegram_file_unique_id
                    or existing.get("file_unique_id") or "")
    if unique_id:
        payload["file_unique_id"] = unique_id
    message_id = (artifact.tg_message_id
                  if artifact.tg_message_id is not None
                  else existing.get("tg_message_id"))
    if message_id is not None:
        try:
            payload["tg_message_id"] = int(message_id)
        except (TypeError, ValueError):
            pass
    source = str(artifact.source or existing.get("source") or "")
    if source:
        payload["source"] = source
    _write_json_atomic(_meta_path(artifact.asset_id), payload)


def telegram_asset_id(chat_id: int, kind: str, *, file_unique_id: str = "",
                      file_id: str = "") -> str:
    """Deterministic durable id for one Telegram media identity in a chat."""
    identity = str(file_unique_id or file_id or "").strip()
    seed = "|".join((str(int(chat_id)), str(kind or ""), identity,
                     "telegram"))
    return "med_" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:32]


def _int_or_none_meta(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _asset_record(artifact: MediaArtifact, digest: str) -> dict:
    return {
        "asset_id": artifact.asset_id,
        "message_key": f"media_artifact:{artifact.asset_id}",
        "chat_id": int(artifact.chat_id),
        "tg_message_id": artifact.tg_message_id,
        "asset_kind": artifact.kind,
        "file_id": artifact.telegram_file_id or None,
        "file_unique_id": artifact.telegram_file_unique_id or None,
        "size_variant": "media_artifact",
        "mime": artifact.mime,
        "byte_size": int(artifact.byte_size),
        "width": None,
        "height": None,
        "media_group_id": None,
        "revision": 1,
    }


async def _record_metadata(db, artifact: MediaArtifact) -> None:
    if db is None or not hasattr(db, "upsert_media_asset"):
        return
    try:
        await db.upsert_media_asset(_asset_record(artifact, artifact.sha256))
        if hasattr(db, "set_media_asset_content_hash"):
            try:
                await db.set_media_asset_content_hash(
                    artifact.asset_id, artifact.sha256)
            except Exception:
                pass
    except Exception:
        logger.debug("[media-artifacts] metadata write failed | chat=%s",
                     artifact.chat_id, exc_info=False)


# ── durable active references ──────────────────────────────────────────────

def track_reference(asset_id: str, chat_id: int, *, ref_kind: str,
                    ref_id: str, expires_at: float | None = None) -> bool:
    """Persist an active reference marker for an artifact.

    The marker lives next to the artifact and survives restarts and cache
    cleanup.  It is an additional protection on top of scanning active durable
    rows; ``release_reference`` removes it when the obligation ends.
    """
    raw = str(asset_id or "").strip()
    if not ASSET_ID_RE.match(raw):
        return False
    meta = _read_meta(raw)
    if meta and int(meta.get("chat_id", 0) or 0) != int(chat_id):
        return False
    path = _ref_path(raw)
    current: list[dict] = []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("refs"), list):
            current = [dict(item) for item in data["refs"]
                       if isinstance(item, dict)]
    except (OSError, ValueError, TypeError):
        current = []
    key = (str(ref_kind or ""), str(ref_id or ""))
    item = {"ref_kind": key[0], "ref_id": key[1],
            "chat_id": int(chat_id),
            "expires_at": float(expires_at) if expires_at is not None else None,
            "created_at": time.time()}
    current = [r for r in current
               if (str(r.get("ref_kind") or ""),
                   str(r.get("ref_id") or "")) != key]
    current.append(item)
    try:
        _write_json_atomic(path, {"asset_id": raw, "chat_id": int(chat_id),
                                  "refs": current})
        return True
    except OSError:
        return False


def release_reference(asset_id: str, chat_id: int, *, ref_kind: str,
                      ref_id: str) -> bool:
    raw = str(asset_id or "").strip()
    if not ASSET_ID_RE.match(raw):
        return False
    path = _ref_path(raw)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return False
    refs = [dict(item) for item in (data.get("refs") or [])
            if isinstance(item, dict)]
    key = (str(ref_kind or ""), str(ref_id or ""))
    remaining = [r for r in refs
                 if (str(r.get("ref_kind") or ""),
                     str(r.get("ref_id") or "")) != key]
    try:
        if remaining:
            _write_json_atomic(path, {"asset_id": raw,
                                      "chat_id": int(chat_id),
                                      "refs": remaining})
        else:
            path.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def active_references(asset_id: str, *, now: float | None = None
                      ) -> list[dict]:
    raw = str(asset_id or "").strip()
    if not ASSET_ID_RE.match(raw):
        return []
    try:
        data = json.loads(_ref_path(raw).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return []
    moment = float(now if now is not None else time.time())
    out: list[dict] = []
    for item in data.get("refs") or ():
        if not isinstance(item, dict):
            continue
        expires = item.get("expires_at")
        try:
            if expires is not None and float(expires) <= moment:
                continue
        except (TypeError, ValueError):
            continue
        out.append(dict(item))
    return out


def _candidate_chat_ids(candidates: set[str]) -> dict[str, int]:
    """Map candidate asset ids to their owning chat from durable metadata."""
    chats: dict[str, int] = {}
    try:
        entries = list(_store_dir().iterdir())
    except OSError:
        entries = []
    for path in entries:
        if (not path.is_file() or not path.name.startswith("med_")
                or path.name.endswith((".json", ".tmp"))):
            continue
        asset_id, _, rest = path.name.partition("@")
        if asset_id not in candidates or "@" not in path.name:
            continue
        chat_raw = rest.split(".", 1)[0]
        try:
            chats[asset_id] = int(chat_raw)
        except (TypeError, ValueError):
            pass
    for asset_id in candidates:
        meta = _read_meta(asset_id)
        try:
            if meta.get("chat_id") is not None:
                chats[asset_id] = int(meta["chat_id"])
        except (TypeError, ValueError):
            pass
    return chats


def _row_token_protects(asset_id: str, *, ref, row_chat: int | None,
                        expected_chat: int | None,
                        now: float | None) -> bool:
    if not isinstance(ref, _ar.TypedRef):
        return False
    if ref.kind not in (_ar.KIND_ARTIFACT, _ar.KIND_MEDIA):
        return False
    if str(ref.ref_id or "") != asset_id:
        return False
    scope = ref.chat_scope
    try:
        scope_value = int(scope) if scope is not None else None
    except (TypeError, ValueError):
        return False
    if expected_chat is not None and scope_value is not None:
        if scope_value != int(expected_chat):
            return False
    if row_chat is not None and scope_value is not None:
        if scope_value != int(row_chat):
            return False
    check_chat = row_chat if row_chat is not None else expected_chat
    return _ar.validate_ref(ref, chat_id=check_chat, now=now) == ""


async def _db_active_asset_ids(db, candidates: set[str],
                               now: float | None = None) -> set[str]:
    """Scan active durable rows for candidate asset ids and ``ar1:`` tokens.

    Tokens are decoded and scope/expiry-checked against the artifact chat so a
    token from another chat (or belonging to a different kind/artifact) never
    protects a local file.  Bare asset-id mentions remain supported as a
    conservative fallback, scoped by the row chat when one is present.
    """
    found: set[str] = set()
    if db is None or not candidates:
        return found
    conn = getattr(db, "db", None)
    if conn is None:
        return found
    blob_cache: list[str] = list(candidates)
    chat_map = _candidate_chat_ids(candidates)
    moment = float(now if now is not None else time.time())
    for _name, sql in _ACTIVE_DB_QUERIES:
        try:
            if "?" in sql:
                cursor = await conn.execute(sql, (int(moment),))
            else:
                cursor = await conn.execute(sql)
            rows = await cursor.fetchall()
        except Exception:
            continue
        for row in rows or ():
            if row is None:
                continue
            try:
                values = list(row)
            except TypeError:
                values = [row]
            row_chat: int | None = None
            if values and values[0] is not None:
                try:
                    row_chat = int(values[0])
                except (TypeError, ValueError):
                    row_chat = None
            payload_values = values[1:] if values else values
            text = " ".join(str(v) for v in payload_values
                            if v is not None)
            for asset_id in blob_cache:
                if asset_id in text:
                    expected = chat_map.get(asset_id)
                    if (row_chat is None or expected is None
                            or row_chat == expected):
                        found.add(asset_id)
            for match in _REF_TOKEN_RE.finditer(text):
                ref = _ar.decode_ref_token(match.group(0))
                if not isinstance(ref, _ar.TypedRef):
                    continue
                asset_id = str(ref.ref_id or "")
                if asset_id not in candidates:
                    continue
                if _row_token_protects(
                        asset_id, ref=ref, row_chat=row_chat,
                        expected_chat=chat_map.get(asset_id), now=now):
                    found.add(asset_id)
    return found


def _protected_ids_sync(candidates: set[str], *, now: float | None = None
                        ) -> set[str]:
    return {asset_id for asset_id in candidates
            if active_references(asset_id, now=now)}


def _prune_sync(directory: Path, *, protected: set[str] | None = None,
                keep: int | None = None) -> list[str]:
    """Remove unreferenced media files beyond ``keep`` newest entries."""
    protected = set(protected or ())
    limit = _keep_limit() if keep is None else max(0, int(keep))
    try:
        entries = [p for p in directory.iterdir()
                   if p.is_file() and p.name.startswith("med_")]
    except OSError:
        return []
    # Never touch meta/refs JSON even if they accidentally match.
    entries = [p for p in entries
               if not p.name.endswith((".json", ".tmp"))]
    if not entries:
        return []
    remaining: list[Path] = []
    for path in entries:
        asset_id = path.name.split("@", 1)[0]
        if asset_id in protected:
            continue
        remaining.append(path)
    if len(remaining) <= limit:
        return []
    try:
        remaining.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []
    removed: list[str] = []
    for stale in remaining[limit:]:
        asset_id = stale.name.split("@", 1)[0]
        if asset_id in protected:
            continue
        try:
            stale.unlink()
        except OSError:
            continue
        removed.append(asset_id)
        try:
            _meta_path(asset_id).unlink(missing_ok=True)
        except OSError:
            pass
    return removed


async def prune_artifacts(*, db=None, keep: int | None = None,
                          now: float | None = None) -> list[str]:
    """Public retention sweep: protect active refs, prune unreferenced tail."""
    directory = _store_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError:
        return []
    candidates = {
        path.name.split("@", 1)[0]
        for path in directory.iterdir()
        if path.is_file() and path.name.startswith("med_")
        and not path.name.endswith((".json", ".tmp"))
    }
    meta_ids: set[str] = set()
    try:
        meta_ids = {
            path.stem for path in _meta_dir().glob("*.json")
            if ASSET_ID_RE.match(path.stem)
        }
    except OSError:
        meta_ids = set()
    all_ids = set(candidates) | set(meta_ids)
    protected = _protected_ids_sync(all_ids, now=now)
    protected |= await _db_active_asset_ids(db, all_ids, now=now)
    removed = _prune_sync(directory, protected=protected, keep=keep)
    # Remote metadata-only references (Telegram file_id descriptors whose
    # bytes were not hydrated) follow the same unreferenced retention policy.
    limit = _keep_limit() if keep is None else max(0, int(keep))
    remote = sorted(
        (asset_id for asset_id in meta_ids
         if asset_id not in candidates and asset_id not in protected),
        key=_meta_created, reverse=True)
    if limit <= 0:
        stale_remote = list(remote)
    elif len(remote) > limit:
        stale_remote = list(remote[limit:])
    else:
        stale_remote = []
    removed_remote: list[str] = []
    for asset_id in stale_remote:
        try:
            _meta_path(asset_id).unlink(missing_ok=True)
            _ref_path(asset_id).unlink(missing_ok=True)
            removed_remote.append(asset_id)
        except OSError:
            continue
    removed.extend(removed_remote)
    # Drop stale reference/meta sidecars of artifacts that no longer exist.
    for sidecar in list(_refs_dir().glob("*.json")):
        asset_id = sidecar.stem
        if asset_id not in candidates and asset_id not in meta_ids:
            try:
                sidecar.unlink(missing_ok=True)
            except OSError:
                pass
        elif asset_id in removed:
            try:
                sidecar.unlink(missing_ok=True)
            except OSError:
                pass
        elif asset_id in meta_ids and not _meta_path(asset_id).exists():
            try:
                sidecar.unlink(missing_ok=True)
            except OSError:
                pass
    for asset_id in removed:
        try:
            _meta_path(asset_id).unlink(missing_ok=True)
        except OSError:
            pass
    return removed


async def cleanup_unreferenced(*, db=None, keep: int = 0,
                               now: float | None = None) -> list[str]:
    """Cleanup policy helper for explicitly unreferenced artifacts."""
    return await prune_artifacts(db=db, keep=keep, now=now)


# ── persistence / loading ──────────────────────────────────────────────────

def _artifact_from_path(chat_id: int, path: Path, *, asset_id: str,
                        filename: str = "", mime: str = "", kind: str = "",
                        sha256: str = "", byte_size: int | None = None
                        ) -> MediaArtifact:
    meta = _read_meta(asset_id)
    original_name = (str(filename or "") or str(meta.get("filename") or "")
                     or path.name)
    resolved_mime = normalize_mime(
        mime or str(meta.get("mime") or ""),
        filename=original_name or path.name)
    if not resolved_mime or resolved_mime == "application/octet-stream":
        resolved_mime = sniff_mime(_read_head(path),
                                   filename=original_name or path.name,
                                   declared_mime=mime)
    resolved_kind = (str(kind or "") or str(meta.get("kind") or "")
                     or kind_for_mime(resolved_mime, original_name))
    digest = str(sha256 or "") or str(meta.get("sha256") or "")
    if not digest:
        digest, _size = _file_digest(path)
    size = int(byte_size if byte_size is not None
               else (meta.get("byte_size")
                     if meta.get("byte_size") is not None
                     else path.stat().st_size))
    return MediaArtifact(
        asset_id=asset_id, chat_id=int(chat_id), path=path,
        filename=original_name, mime=resolved_mime, kind=resolved_kind,
        sha256=digest, byte_size=size, stored=True,
        telegram_file_id=str(meta.get("file_id") or ""),
        telegram_file_unique_id=str(meta.get("file_unique_id") or ""),
        tg_message_id=_int_or_none_meta(meta.get("tg_message_id")),
        source=str(meta.get("source") or ""))


def persist_bytes(chat_id: int, content: bytes, *, filename: str = "",
                  mime: str = "", kind: str = "", db=None) -> MediaArtifact:
    """Persist bytes in the durable media store (sync helper)."""
    blob = bytes(content or b"")
    if not blob:
        raise ValueError("empty media content")
    resolved_mime = sniff_mime(blob, filename=filename, declared_mime=mime)
    resolved_kind = str(kind or "").strip() or kind_for_mime(
        resolved_mime, filename)
    suffix = _suffix(resolved_mime, filename)
    digest = hashlib.sha256(blob).hexdigest()
    asset_id = _asset_id(int(chat_id), resolved_kind, digest, suffix)
    directory = media_dir()
    target = directory / f"{asset_id}@{int(chat_id)}{suffix}"
    if not target.exists():
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(blob)
        tmp.replace(target)
    artifact = MediaArtifact(
        asset_id=asset_id, chat_id=int(chat_id), path=target,
        filename=Path(str(filename or "")).name or target.name,
        mime=resolved_mime, kind=resolved_kind, sha256=digest,
        byte_size=len(blob), stored=True)
    _write_meta(artifact)
    try:
        protected = _protected_ids_sync({asset_id})
        _prune_sync(directory, protected=protected)
    except OSError:
        pass
    if db is not None and hasattr(db, "upsert_media_asset"):
        try:
            res = db.upsert_media_asset(_asset_record(artifact, digest))
            if hasattr(res, "__await__"):
                res.close()
        except Exception:
            logger.debug("[media-artifacts] sync metadata upsert skipped")
    return artifact


async def persist_bytes_async(chat_id: int, content: bytes, *,
                              filename: str = "", mime: str = "",
                              kind: str = "", db=None
                              ) -> MediaArtifact:
    blob = bytes(content or b"")
    if not blob:
        raise ValueError("empty media content")
    resolved_mime = sniff_mime(blob, filename=filename, declared_mime=mime)
    resolved_kind = str(kind or "").strip() or kind_for_mime(
        resolved_mime, filename)
    suffix = _suffix(resolved_mime, filename)
    digest = hashlib.sha256(blob).hexdigest()
    asset_id = _asset_id(int(chat_id), resolved_kind, digest, suffix)
    directory = media_dir()
    target = directory / f"{asset_id}@{int(chat_id)}{suffix}"
    if not target.exists():
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(blob)
        tmp.replace(target)
    artifact = MediaArtifact(
        asset_id=asset_id, chat_id=int(chat_id), path=target,
        filename=Path(str(filename or "")).name or target.name,
        mime=resolved_mime, kind=resolved_kind, sha256=digest,
        byte_size=len(blob), stored=True)
    _write_meta(artifact)
    await _record_metadata(db, artifact)
    await prune_artifacts(db=db)
    return artifact


async def persist_path_async(chat_id: int, source_path, *, filename: str = "",
                             mime: str = "", kind: str = "",
                             db=None, move_source: bool = False
                             ) -> MediaArtifact:
    """Persist an already downloaded file without loading it all into RAM."""
    src = Path(source_path)
    if not src.is_file():
        raise FileNotFoundError(str(src))
    digest, size = _file_digest(src)
    if size <= 0:
        raise ValueError("empty media content")
    head = _read_head(src)
    name_hint = str(filename or src.name)
    declared = str(mime or "")
    resolved_mime = sniff_mime(head, filename=name_hint,
                               declared_mime=declared) \
        or normalize_mime(declared, name_hint)
    resolved_kind = str(kind or "").strip() or kind_for_mime(
        resolved_mime, name_hint)
    suffix = _suffix(resolved_mime, name_hint)
    asset_id = _asset_id(int(chat_id), resolved_kind, digest, suffix)
    directory = media_dir()
    target = directory / f"{asset_id}@{int(chat_id)}{suffix}"
    if not target.exists():
        tmp = target.with_suffix(target.suffix + ".tmp")
        if move_source:
            try:
                os.replace(src, tmp)
            except OSError:
                shutil.copyfile(src, tmp)
        else:
            shutil.copyfile(src, tmp)
        tmp.replace(target)
    elif move_source:
        try:
            src.unlink(missing_ok=True)
        except OSError:
            pass
    artifact = MediaArtifact(
        asset_id=asset_id, chat_id=int(chat_id), path=target,
        filename=Path(str(filename or "")).name or src.name or target.name,
        mime=resolved_mime, kind=resolved_kind, sha256=digest,
        byte_size=size, stored=True)
    _write_meta(artifact)
    await _record_metadata(db, artifact)
    await prune_artifacts(db=db)
    return artifact


def _artifact_stored_bytes(asset_id: str, chat_id: int) -> MediaArtifact | None:
    raw = str(asset_id or "").strip()
    if not ASSET_ID_RE.match(raw):
        return None
    directories = [_store_dir(), _legacy_dir()]
    pattern = f"{raw}@{int(chat_id)}.*"
    for directory in directories:
        try:
            matches = sorted(directory.glob(pattern))
        except OSError:
            continue
        for path in matches:
            if (path.name.endswith((".tmp", ".json"))
                    or not path.is_file()):
                continue
            try:
                if path.stat().st_size <= 0:
                    continue
                artifact = _artifact_from_path(
                    int(chat_id), path, asset_id=raw)
            except OSError:
                continue
            try:
                # Refresh mtime so recently used unreferenced media ages last.
                os.utime(path, None)
            except OSError:
                pass
            return artifact
    return None


def load_artifact(asset_id: str, *, chat_id: int) -> MediaArtifact | None:
    """Load a chat-scoped stored artifact by id; missing/foreign → None."""
    return _artifact_stored_bytes(asset_id, chat_id)


def _reference_from_meta(asset_id: str, chat_id: int) -> MediaArtifact | None:
    raw = str(asset_id or "").strip()
    if not ASSET_ID_RE.match(raw):
        return None
    meta = _read_meta(raw)
    if not meta:
        return None
    try:
        owner = int(meta.get("chat_id"))
    except (TypeError, ValueError):
        return None
    if owner != int(chat_id):
        return None
    stored = _artifact_stored_bytes(raw, chat_id)
    if stored is not None:
        return stored
    filename = str(meta.get("filename") or raw)
    mime = normalize_mime(str(meta.get("mime") or ""), filename)
    kind = str(meta.get("kind") or "") or kind_for_mime(mime, filename)
    suffix = _suffix(mime, filename)
    path = _store_dir() / f"{raw}@{int(chat_id)}{suffix}"
    return MediaArtifact(
        asset_id=raw, chat_id=int(chat_id), path=path,
        filename=filename, mime=mime, kind=kind,
        sha256=str(meta.get("sha256") or ""),
        byte_size=int(meta.get("byte_size") or 0), stored=False,
        telegram_file_id=str(meta.get("file_id") or ""),
        telegram_file_unique_id=str(meta.get("file_unique_id") or ""),
        tg_message_id=_int_or_none_meta(meta.get("tg_message_id")),
        source=str(meta.get("source") or ""))


def load_reference(asset_id: str, *, chat_id: int) -> MediaArtifact | None:
    """Load a stored OR durable Telegram-reference descriptor for a chat.

    A descriptor with ``stored=False`` keeps the long-lived Telegram file id in
    its sidecar; :func:`hydrate_telegram_reference` materializes the bytes
    later (restart/long wait/temp-cache cleanup) under the same asset id.
    """
    return _reference_from_meta(asset_id, chat_id)


def register_telegram_reference(
        chat_id: int, *, kind: str, file_id: str,
        file_unique_id: str = "", mime: str = "", filename: str = "",
        byte_size: int | None = None, message_id: int | None = None,
        db=None) -> MediaArtifact:
    """Persist durable metadata for an incoming Telegram attachment.

    No bytes are downloaded here: the long-lived Telegram ``file_id`` is stored
    in the chat-scoped sidecar (never in prompts/logs), and the bytes can be
    hydrated later through the existing streaming Bot API transport. If the
    bytes are already stored under the same deterministic id they are kept.
    """
    resolved_kind = str(kind or "").strip() or "document"
    resolved_file_id = str(file_id or "").strip()
    identity = str(file_unique_id or resolved_file_id).strip()
    if not identity:
        raise ValueError("telegram media reference needs file_id")
    resolved_mime = normalize_mime(mime, filename)
    if not resolved_mime:
        resolved_mime = {
            "photo": "image/jpeg", "video": "video/mp4",
            "video_note": "video/mp4", "animation": "video/mp4",
            "voice": "audio/ogg", "audio": "audio/mpeg",
            "sticker": "image/webp",
        }.get(resolved_kind, "application/octet-stream")
    resolved_filename = (Path(str(filename or "")).name
                         or f"{resolved_kind}.{_suffix(resolved_mime).lstrip('.')}")
    asset_id = telegram_asset_id(
        chat_id, resolved_kind, file_unique_id=file_unique_id,
        file_id=resolved_file_id)
    stored = _artifact_stored_bytes(asset_id, chat_id)
    if stored is not None:
        artifact = dataclasses.replace(
            stored, filename=(str(filename) if filename else stored.filename),
            mime=(resolved_mime or stored.mime), kind=(resolved_kind or stored.kind),
            telegram_file_id=resolved_file_id,
            telegram_file_unique_id=str(file_unique_id or ""),
            tg_message_id=(int(message_id) if message_id is not None else
                           stored.tg_message_id),
            source="telegram")
        _write_meta(artifact)
        return artifact
    suffix = _suffix(resolved_mime, resolved_filename)
    target = media_dir() / f"{asset_id}@{int(chat_id)}{suffix}"
    artifact = MediaArtifact(
        asset_id=asset_id, chat_id=int(chat_id), path=target,
        filename=resolved_filename, mime=resolved_mime,
        kind=resolved_kind, sha256="",
        byte_size=int(byte_size or 0), stored=False,
        telegram_file_id=resolved_file_id,
        telegram_file_unique_id=str(file_unique_id or ""),
        tg_message_id=(int(message_id) if message_id is not None else None),
        source="telegram")
    _write_meta(artifact)
    if db is not None and hasattr(db, "upsert_media_asset"):
        try:
            res = db.upsert_media_asset(_asset_record(artifact, ""))
            if hasattr(res, "__await__"):
                res.close()
        except Exception:
            logger.debug("[media-artifacts] telegram ref metadata skipped")
    return artifact


async def store_telegram_bytes_async(
        chat_id: int, content: bytes, *, kind: str, mime: str = "",
        filename: str = "", file_id: str = "", file_unique_id: str = "",
        message_id: int | None = None, asset_id: str = "", db=None
        ) -> MediaArtifact:
    """Persist actual bytes of a Telegram attachment under its durable id."""
    blob = bytes(content or b"")
    if not blob:
        raise ValueError("empty media content")
    resolved_kind = str(kind or "").strip() or "document"
    resolved_mime = sniff_mime(blob, filename=filename, declared_mime=mime)
    resolved_kind = kind_for_mime(resolved_mime, filename) if not kind \
        else resolved_kind
    resolved_filename = Path(str(filename or "")).name or (
        f"{resolved_kind}{_suffix(resolved_mime)}")
    if asset_id and ASSET_ID_RE.match(str(asset_id)):
        target_id = str(asset_id)
    elif file_unique_id or file_id:
        target_id = telegram_asset_id(
            chat_id, resolved_kind, file_unique_id=file_unique_id,
            file_id=file_id)
    else:
        digest = hashlib.sha256(blob).hexdigest()
        suffix = _suffix(resolved_mime, resolved_filename)
        target_id = _asset_id(int(chat_id), resolved_kind, digest, suffix)
    suffix = _suffix(resolved_mime, resolved_filename)
    directory = media_dir()
    target = directory / f"{target_id}@{int(chat_id)}{suffix}"
    if not target.exists():
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(blob)
        tmp.replace(target)
    digest = hashlib.sha256(blob).hexdigest()
    artifact = MediaArtifact(
        asset_id=target_id, chat_id=int(chat_id), path=target,
        filename=resolved_filename, mime=resolved_mime,
        kind=resolved_kind, sha256=digest, byte_size=len(blob),
        stored=True,
        telegram_file_id=str(file_id or ""),
        telegram_file_unique_id=str(file_unique_id or ""),
        tg_message_id=(int(message_id) if message_id is not None else None),
        source="telegram")
    _write_meta(artifact)
    if db is not None and hasattr(db, "upsert_media_asset"):
        await _record_metadata(db, artifact)
    await prune_artifacts(db=db)
    return artifact


async def hydrate_telegram_reference(asset_id: str, *, chat_id: int, bot,
                                     db=None, timeout: float | None = None,
                                     max_bytes: int | None = None
                                     ) -> MediaArtifact | None:
    """Materialize durable bytes for a Telegram reference (if needed).

    Uses the canonical streaming transport (``media_download``). Errors are
    honest ``None``; the descriptor with its long-lived file id stays intact
    for a retry after a restart or transient provider failure.
    """
    import asyncio
    import tempfile

    stored = _artifact_stored_bytes(asset_id, chat_id)
    if stored is not None:
        return stored
    reference = _reference_from_meta(asset_id, chat_id)
    if reference is None or not reference.telegram_file_id or bot is None:
        return None
    try:
        from services import media_download
        from services import tool_router as _tr
    except Exception:
        return None
    timeout_value = float(timeout if timeout is not None
                          else getattr(_tr, "_DOWNLOAD_TOOL_TIMEOUT", 180.0))
    max_value = int(max_bytes if max_bytes is not None
                    else getattr(_tr, "_DOWNLOAD_NATIVE_MAX_BYTES",
                                 2_000_000_000))
    fd, tmp_name = tempfile.mkstemp(prefix="durable_media_", suffix=".bin")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        await asyncio.wait_for(
            media_download.download_api_file_to_path(
                bot, reference.telegram_file_id, tmp_name, site="media",
                timeout=timeout_value, max_bytes=max_value),
            timeout=timeout_value)
        size = int(tmp_path.stat().st_size)
        if size <= 0 or size > max_value:
            return None
        head = _read_head(tmp_path)
        resolved_mime = sniff_mime(
            head, filename=reference.filename,
            declared_mime=reference.mime) or reference.mime
        resolved_kind = (reference.kind
                         or kind_for_mime(resolved_mime,
                                          reference.filename))
        suffix = _suffix(resolved_mime, reference.filename)
        directory = media_dir()
        target = directory / f"{reference.asset_id}@{int(chat_id)}{suffix}"
        tmp_target = target.with_suffix(target.suffix + f".{os.getpid()}.tmp")
        shutil.copyfile(tmp_path, tmp_target)
        tmp_target.replace(target)
        digest, _size = _file_digest(target)
        artifact = MediaArtifact(
            asset_id=reference.asset_id, chat_id=int(chat_id), path=target,
            filename=reference.filename, mime=resolved_mime,
            kind=resolved_kind, sha256=digest, byte_size=size, stored=True,
            telegram_file_id=reference.telegram_file_id,
            telegram_file_unique_id=reference.telegram_file_unique_id,
            tg_message_id=reference.tg_message_id,
            source=reference.source or "telegram")
        _write_meta(artifact)
        if db is not None:
            await _record_metadata(db, artifact)
        await prune_artifacts(db=db)
        return artifact
    except Exception as exc:
        logger.warning("[media-artifacts] telegram hydrate failed | chat=%s | "
                       "error=%s", chat_id, type(exc).__name__)
        return None
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def list_chat_references(chat_id: int, *, include_remote: bool = True
                         ) -> list[MediaArtifact]:
    """All durable references/artifacts of one chat (newest first)."""
    owner = int(chat_id)
    by_id: dict[str, MediaArtifact] = {}
    directory = _store_dir()
    try:
        entries = list(directory.iterdir())
    except OSError:
        entries = []
    for path in entries:
        if not path.is_file() or not path.name.startswith("med_"):
            continue
        if path.name.endswith((".json", ".tmp")):
            continue
        asset_id, _, rest = path.name.partition("@")
        if "@" not in path.name or not ASSET_ID_RE.match(asset_id):
            continue
        try:
            if int(rest.split(".", 1)[0]) != owner:
                continue
            artifact = _artifact_from_path(owner, path, asset_id=asset_id)
        except (TypeError, ValueError, OSError):
            continue
        by_id[asset_id] = artifact
    if include_remote:
        try:
            meta_files = list(_meta_dir().glob("*.json"))
        except OSError:
            meta_files = []
        for meta_path in meta_files:
            asset_id = meta_path.stem
            if asset_id in by_id or not ASSET_ID_RE.match(asset_id):
                continue
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                if int(meta.get("chat_id")) != owner:
                    continue
            except (OSError, ValueError, TypeError):
                continue
            reference = _reference_from_meta(asset_id, owner)
            if reference is not None:
                by_id[asset_id] = reference
    try:
        ordered = sorted(
            by_id.values(),
            key=lambda item: (float(_meta_created(item.asset_id)),
                              item.asset_id),
            reverse=True)
    except Exception:
        ordered = list(by_id.values())
    return ordered


def _meta_created(asset_id: str) -> float:
    meta = _read_meta(asset_id)
    try:
        return float(meta.get("created_at") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def path_for(artifact: MediaArtifact) -> Path:
    return artifact.path


def stored_path(asset_id: str, chat_id: int) -> Path | None:
    artifact = load_artifact(asset_id, chat_id=int(chat_id))
    return artifact.path if artifact is not None else None


__all__ = [
    "MediaArtifact", "ASSET_ID_RE", "STORE_SUBDIR", "media_dir",
    "sniff_mime", "normalize_mime", "kind_for_mime", "persist_bytes",
    "persist_bytes_async", "persist_path_async", "load_artifact",
    "load_reference", "register_telegram_reference",
    "store_telegram_bytes_async", "hydrate_telegram_reference",
    "list_chat_references", "telegram_asset_id",
    "path_for", "stored_path", "track_reference", "release_reference",
    "active_references", "prune_artifacts", "cleanup_unreferenced",
]
