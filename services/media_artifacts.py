"""Managed media artifact store for the universal Action Router.

Downloaded media (images, video, audio, documents) must survive between tool
calls of a composite task and be addressable by a chat-scoped artifact id.
This module reuses the existing managed artifact directory and media asset
registry (no new database/table): files live under
``image_generation.artifact_dir()`` with a chat-scoped filename
``<asset_id>@<chat_id><suffix>``; metadata is additionally recorded in the
existing ``mca_media_assets`` registry when a DatabaseService is available.

It performs no network/shell/exec work and never logs raw URLs or file bytes.
"""
from __future__ import annotations

import dataclasses
import hashlib
import logging
import mimetypes
import re
import shutil
from pathlib import Path

from services import action_runtime as _ar

logger = logging.getLogger(__name__)

ASSET_ID_RE = re.compile(r"^med_[0-9a-f]{32}$")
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


def _store_dir() -> Path:
    from services import image_generation as _ig
    return _ig.artifact_dir()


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


def _asset_id(chat_id: int, kind: str, content: bytes, suffix: str) -> str:
    digest = hashlib.sha256(bytes(content or b"")).hexdigest()
    seed = "|".join((str(int(chat_id)), str(kind or ""), str(suffix),
                     digest))
    return "med_" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:32]


def _prune(directory: Path) -> None:
    try:
        from services import image_generation as _ig
        _ig._prune_artifacts(directory)
    except Exception:
        pass


def persist_bytes(chat_id: int, content: bytes, *, filename: str = "",
                  mime: str = "", kind: str = "", db=None) -> MediaArtifact:
    """Persist bytes in the managed artifact directory. Raises on write error."""
    blob = bytes(content or b"")
    if not blob:
        raise ValueError("empty media content")
    resolved_mime = sniff_mime(blob, filename=filename, declared_mime=mime)
    resolved_kind = str(kind or "").strip() or kind_for_mime(
        resolved_mime, filename)
    suffix = _suffix(resolved_mime, filename)
    asset_id = _asset_id(int(chat_id), resolved_kind, blob, suffix)
    directory = _store_dir()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{asset_id}@{int(chat_id)}{suffix}"
    if not target.exists():
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(blob)
        tmp.replace(target)
    _prune(directory)
    digest = hashlib.sha256(blob).hexdigest()
    artifact = MediaArtifact(
        asset_id=asset_id, chat_id=int(chat_id), path=target,
        filename=Path(str(filename or "")).name or target.name,
        mime=resolved_mime, kind=resolved_kind, sha256=digest,
        byte_size=len(blob), stored=True)
    if db is not None and hasattr(db, "upsert_media_asset"):
        try:
            # Existing registry is async; callers that want metadata pass a
            # ready coroutine via persist_bytes_async. Best-effort here only
            # when a synchronous double is provided.
            res = db.upsert_media_asset(_asset_record(artifact, digest))
            if hasattr(res, "__await__"):
                # close unawaited coroutine cleanly — async callers use
                # persist_bytes_async
                res.close()
        except Exception:
            logger.debug("[media-artifacts] metadata sync upsert skipped")
    return artifact


def _asset_record(artifact: MediaArtifact, digest: str) -> dict:
    return {
        "asset_id": artifact.asset_id,
        "message_key": f"artifact:{artifact.asset_id}",
        "chat_id": int(artifact.chat_id),
        "tg_message_id": None,
        "asset_kind": artifact.kind,
        "file_id": None,
        "file_unique_id": None,
        "size_variant": "artifact",
        "mime": artifact.mime,
        "byte_size": int(artifact.byte_size),
        "width": None,
        "height": None,
        "media_group_id": None,
        "revision": 1,
    }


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
    asset_id = _asset_id(int(chat_id), resolved_kind, blob, suffix)
    directory = _store_dir()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{asset_id}@{int(chat_id)}{suffix}"
    if not target.exists():
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(blob)
        tmp.replace(target)
    _prune(directory)
    digest = hashlib.sha256(blob).hexdigest()
    artifact = MediaArtifact(
        asset_id=asset_id, chat_id=int(chat_id), path=target,
        filename=Path(str(filename or "")).name or target.name,
        mime=resolved_mime, kind=resolved_kind, sha256=digest,
        byte_size=len(blob), stored=True)
    if db is not None and hasattr(db, "upsert_media_asset"):
        try:
            await db.upsert_media_asset(_asset_record(artifact, digest))
            if hasattr(db, "set_media_asset_content_hash"):
                try:
                    await db.set_media_asset_content_hash(
                        artifact.asset_id, digest)
                except Exception:
                    pass
        except Exception:
            logger.debug("[media-artifacts] metadata write failed | chat=%s",
                         chat_id, exc_info=False)
    return artifact


async def persist_path_async(chat_id: int, source_path, *, filename: str = "",
                             mime: str = "", kind: str = "",
                             db=None) -> MediaArtifact:
    """Copy an existing downloaded file into the managed store."""
    src = Path(source_path)
    resolved_mime = normalize_mime(
        mime or mimetypes.guess_type(str(filename or src.name))[0] or "",
        filename or src.name)
    data = src.read_bytes()
    if not data:
        raise ValueError("empty media content")
    return await persist_bytes_async(
        chat_id, data, filename=filename or src.name,
        mime=resolved_mime, kind=kind, db=db)


def load_artifact(asset_id: str, *, chat_id: int) -> MediaArtifact | None:
    """Load a chat-scoped artifact by id; missing/foreign → None."""
    raw = str(asset_id or "").strip()
    if not ASSET_ID_RE.match(raw):
        return None
    directory = _store_dir()
    pattern = f"{raw}@{int(chat_id)}.*"
    try:
        matches = sorted(directory.glob(pattern))
    except OSError:
        return None
    for path in matches:
        if path.name.endswith(".tmp") or not path.is_file():
            continue
        try:
            blob = path.read_bytes()
        except OSError:
            continue
        if not blob:
            continue
        mime = _MIME_BY_SUFFIX.get(path.suffix.lower(), "") \
            or sniff_mime(blob, filename=path.name)
        return MediaArtifact(
            asset_id=raw, chat_id=int(chat_id), path=path,
            filename=path.name, mime=mime,
            kind=kind_for_mime(mime, path.name),
            sha256=hashlib.sha256(blob).hexdigest(),
            byte_size=len(blob), stored=True)
    return None


def path_for(artifact: MediaArtifact) -> Path:
    return artifact.path


__all__ = [
    "MediaArtifact", "ASSET_ID_RE", "sniff_mime", "normalize_mime",
    "kind_for_mime", "persist_bytes", "persist_bytes_async",
    "persist_path_async", "load_artifact", "path_for",
]
