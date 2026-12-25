"""Handlers for capabilities registered through ``services.capability_catalog``.

Every handler delegates to an existing canonical Adminbot service (Telegram
egress, media download/send, participant directory, configuration catalog,
feature gates) and keeps only thin orchestration/validation in the Action
Router boundary. No business logic is copied here and no phrase/keyword
handlers exist.
"""
from __future__ import annotations

import asyncio
import copy
from collections.abc import Mapping
import json
import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from services import action_runtime as _ar
from services import tool_result as _tool_result

logger = logging.getLogger(__name__)


def _json(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _error(reason: str, message: str = "", **extra: Any) -> str:
    payload = {"status": "error", "reason": str(reason)}
    if message:
        payload["message"] = str(message)
    payload.update(extra)
    return _json(payload)


def _positive_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _signed_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed != 0 else None


def _chat_id(ctx) -> int | None:
    try:
        cid = int(getattr(ctx, "chat_id", None))
    except (TypeError, ValueError):
        return None
    return cid if cid != 0 else None


def _step_id(ctx, tool: str) -> str:
    return str(getattr(ctx, "current_plan_step", "") or
               getattr(ctx, "run_id", None) or tool)


def _publish(ctx, tool: str, *, text: str = "", media=(), artifacts=(),
             messages=(), evidence=()) -> None:
    step = _step_id(ctx, tool)
    outputs = _ar.TypedOutputs(
        step_id=step, text=str(text or ""),
        media=tuple(r for r in media if r is not None),
        artifacts=tuple(r for r in artifacts if r is not None),
        messages=tuple(r for r in messages if r is not None),
        evidence=tuple(r for r in evidence if r is not None))
    if outputs.output_types():
        _ar.publish_outputs(ctx, step, outputs, tool=tool)


def _set_delivery_receipt(ctx, chat_id: int, message_id: int | None,
                          producer: str) -> None:
    if message_id is None:
        return
    try:
        receipt = _ar.DeliveryReceipt(
            ref_id=f"tg:{int(chat_id)}:{int(message_id)}",
            chat_scope=int(chat_id), origin="telegram",
            producer=str(producer), tg_message_id=int(message_id),
            delivered_at=time.time())
        setattr(ctx, "action_delivery_receipt", receipt.as_dict())
    except Exception:
        logger.debug("[universal] receipt publish failed", exc_info=False)


# ── messaging ───────────────────────────────────────────────────────────────

async def send_message(router, arguments: dict, ctx) -> str:
    from services import telegram_send as _tg

    args = arguments if isinstance(arguments, dict) else {}
    if ctx is None or getattr(ctx, "bot", None) is None:
        return _error("unavailable", "Отправка сообщений недоступна")
    chat_id = _chat_id(ctx)
    if chat_id is None:
        return _error("no_chat", "Не определён текущий чат")
    requested_target = _signed_int(args.get("target_chat_id"))
    authorized_target = _signed_int(
        getattr(ctx, "authorized_target_chat_id", None))
    if requested_target is not None and requested_target != chat_id \
            and authorized_target != requested_target:
        return _error("link_required",
                      "Отправка в другой чат требует разрешённой связи")
    delivery_chat_id = authorized_target or chat_id
    text = str(args.get("text") or "")
    if not text.strip():
        return _error("empty_text", "Пустой текст сообщения")
    raw_reply = args.get("reply_to_message_id")
    reply_to = None
    if raw_reply not in (None, ""):
        reply_to = _positive_int(raw_reply)
        if reply_to is None:
            return _error("invalid_reply_target",
                          "Некорректный идентификатор сообщения для ответа")
    kwargs = {}
    if reply_to is not None:
        kwargs["reply_to_message_id"] = reply_to
    thread_id = _positive_int(args.get("topic_id")) or (
        getattr(ctx, "message_thread_id", None)
        if delivery_chat_id == chat_id
        else getattr(ctx, "link_topic_id", None))
    if thread_id:
        kwargs["message_thread_id"] = int(thread_id)
    try:
        sent = await _tg.send_text(getattr(ctx, "bot"), delivery_chat_id,
                                   text, **kwargs)
    except Exception as exc:
        logger.warning("[universal] send_message failed | chat=%s | error=%s",
                       chat_id, type(exc).__name__)
        return _error("send_failed", "Не удалось отправить сообщение")
    if sent is None:
        _tool_result.set_signal(ctx, {
            "status": _tool_result.STATUS_DELIVERY_UNKNOWN,
            "error_code": "delivery_unknown", "retryable": False})
        return _json({"status": "delivery_unknown",
                      "reason": "delivery_unknown",
                      "message": "Отправка не подтверждена Telegram"})
    message_id = _tg.media_message_id(sent)
    if message_id is not None:
        _set_delivery_receipt(ctx, delivery_chat_id, message_id,
                              "telegram_send")
        try:
            ref = _ar.MessageRef(
                ref_id=f"tg:{delivery_chat_id}:{message_id}",
                chat_scope=delivery_chat_id,
                origin="telegram", producer="telegram_send")
            _publish(ctx, "send_message", messages=(ref,))
        except Exception:
            pass
    return _json({
        "status": "success",
        "message_id": message_id,
        "reply_to_message_id": reply_to,
        "chat_id": delivery_chat_id,
        "source_chat_id": chat_id,
    })


# ── media download/send ─────────────────────────────────────────────────────

class _MediaFetchError(Exception):
    def __init__(self, reason: str, message: str = "") -> None:
        super().__init__(reason)
        self.reason = str(reason or "media_unavailable")
        self.message = str(message or "")


def _origin_allowed(origin: str, ctx) -> bool:
    """External-source turn must not be satisfied by chat-history media.

    Current-message/reply media belongs to this turn's request and remains
    valid (e.g. "перешли это фото" with media_fetch+send_media); only prior
    chat history / stale non-external artifacts are rejected.  Freshness of
    current/reply artifacts is checked separately in send_media.
    """
    if not bool(getattr(ctx, "external_media_required", False)):
        return True
    from services import media_artifacts as _store
    norm = str(origin or "").strip().lower()
    return (norm in _store.EXTERNAL_ORIGINS
            or norm in (_store.ORIGIN_CURRENT, _store.ORIGIN_REPLY))


def _same_turn_message_ids(ctx) -> set[int]:
    ids: set[int] = set()
    for attr in ("reply_to_message_id", "reply_source_message_id",
                 "media_target_message_id"):
        raw = getattr(ctx, attr, None)
        if raw is None or isinstance(raw, bool):
            continue
        try:
            ids.add(int(raw))
        except (TypeError, ValueError):
            continue
    return ids


def _validate_downloaded_media(path: Path, *, filename: str = "",
                               declared_mime: str = "",
                               require_known_media: bool = True,
                               trust_media_extension: bool = False):
    """Canonical byte-level media validation for URL downloads.

    Rejects HTML/JSON error/auth stubs and corrupt/unknown payloads; returns
    the factually detected ``(mime, kind)``.  Never trusts HTTP success/URL.
    """
    from services import media_artifacts as _store
    try:
        return _store.validate_media_file(
            path, filename=filename, declared_mime=declared_mime,
            require_known_media=require_known_media,
            trust_media_extension=trust_media_extension)
    except _store.MediaContentError as exc:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        raise _MediaFetchError(exc.reason, exc.message) from exc


async def _module_download_enabled(ctx) -> bool:
    """Canonical per-chat download module gate (flags.download_enabled)."""
    from services import media_download
    chat_id = _chat_id(ctx)
    if chat_id is None:
        return False
    try:
        return bool(await media_download.module_enabled(chat_id))
    except Exception:
        return False


async def _require_download_module(ctx) -> None:
    if not await _module_download_enabled(ctx):
        raise _MediaFetchError("module_disabled", "Скачивание медиа отключено")
    try:
        from services import mca_gates as _gates
        if not _gates.safe_fetch_enabled():
            raise _MediaFetchError("safe_fetch_disabled",
                                   "Безопасная загрузка отключена")
    except _MediaFetchError:
        raise
    except Exception:
        pass


async def _cooldown_check(router, ctx):
    """Apply the same download cooldown as the canonical download_media tool."""
    cooldown = None
    try:
        getter = getattr(router, "download_cooldown", None)
        if callable(getter):
            cooldown = getter()
        else:
            provider = getattr(getattr(router, "deps", None),
                               "download_cooldown", None)
            if callable(provider):
                cooldown = provider()
            elif provider is not None:
                cooldown = provider
    except Exception:
        cooldown = None
    if cooldown is None or getattr(ctx, "user_id", None) is None:
        return None
    try:
        from config.settings import settings
        from services import hot_config as _hot
        from services.persistent_throttling import (
            cooldown_refresh, cooldown_remaining,
        )
        cooldown_refresh(cooldown, _hot.get("limits.download_cooldown",
                                           settings.DOWNLOAD_COOLDOWN))
        remaining = await cooldown_remaining(
            cooldown, ctx.chat_id, ctx.user_id)
        if remaining and float(remaining) > 0:
            raise _MediaFetchError("cooldown",
                                   "Скачивание на кулдауне — позже")
    except _MediaFetchError:
        raise
    except Exception:
        # A broken non-canonical cooldown provider is not a permission to
        # bypass; keep behavior aligned with the existing download tool,
        # which logs and treats provider failures as unavailable/no gate.
        return None
    return cooldown


async def _cooldown_touch(cooldown, ctx) -> None:
    if cooldown is None or getattr(ctx, "user_id", None) is None:
        return
    try:
        from services.persistent_throttling import cooldown_touch
        await cooldown_touch(cooldown, ctx.chat_id, ctx.user_id)
    except Exception:
        pass


def _safe_fetch_reason(exc) -> str:
    code = str(getattr(exc, "code", "") or "fetch_failed")
    if code == "safe_fetch_timeout":
        return "timeout"
    return code or "fetch_failed"


def _downloader_error_reason(exc) -> str:
    from tools.video_downloader import (
        DownloadBusyError, DownloadError, DownloadTooBigError,
        DownloadUnavailableError,
    )
    if isinstance(exc, asyncio.TimeoutError):
        return "timeout"
    if isinstance(exc, DownloadTooBigError):
        return "too_many_bytes"
    if isinstance(exc, DownloadBusyError):
        return "busy"
    if isinstance(exc, DownloadUnavailableError):
        return "unavailable"
    if isinstance(exc, DownloadError):
        reason = str(getattr(exc, "reason", "") or "unknown")
        if reason in ("direct_too_big", "cobalt_too_big"):
            return "too_many_bytes"
        if reason == "destination_blocked":
            return "destination_blocked"
        if "timeout" in reason:
            return "timeout"
        if reason == "busy":
            return "busy"
    return "download_failed"


def _safe_stream_max_bytes(profile: str) -> int:
    """Common transport cap bounded by the canonical SafeFetch profile cap."""
    from config.settings import settings
    from services import tool_router as _tr
    defaults = {"image": 25 * 1024 * 1024,
                "video": 2_000_000_000,
                "html": 5 * 1024 * 1024}
    attr = {"image": "SAFE_FETCH_IMAGE_MAX_BYTES",
            "video": "SAFE_FETCH_VIDEO_MAX_BYTES"}.get(profile, "")
    profile_cap = defaults.get(profile, 25 * 1024 * 1024)
    if attr:
        try:
            profile_cap = int(getattr(settings, attr, profile_cap)
                              or profile_cap)
        except (TypeError, ValueError):
            pass
    common = int(getattr(_tr, "_DOWNLOAD_NATIVE_MAX_BYTES",
                         2_000_000_000) or 0)
    if common > 0:
        return max(1, min(profile_cap, common))
    return max(1, profile_cap)


async def _safe_stream_to_temp(text: str, *, profile: str) -> Path:
    """Stream an HTTP URL into a temporary file (never whole-file memory)."""
    from services.safe_fetch import SafeFetchError, SafeFetcher
    max_bytes = _safe_stream_max_bytes(profile)
    fd, tmp_name = tempfile.mkstemp(prefix="fetch_media_", suffix=".bin")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        fetcher = SafeFetcher()
        stream = getattr(fetcher, "stream_to_file", None)
        if callable(stream):
            await stream(text, tmp_name, profile=profile,
                         max_bytes=max_bytes)
        else:
            # Compatibility for simple transport doubles that implement only
            # fetch(); real production SafeFetcher always streams.
            response = await fetcher.fetch(text, profile=profile,
                                           max_bytes=max_bytes)
            status = int(getattr(response, "status_code", 0) or 0)
            if status and not (200 <= status < 300):
                raise SafeFetchError("client_error", "stream",
                                     f"HTTP {status}")
            body = bytes(getattr(response, "content", b"") or b"")
            if not body:
                raise SafeFetchError("client_error", "stream", "empty body")
            tmp_path.write_bytes(body)
        try:
            size = tmp_path.stat().st_size
        except OSError:
            size = 0
        if size <= 0:
            raise SafeFetchError("client_error", "stream", "empty body")
        if size > max_bytes:
            raise SafeFetchError("too_many_bytes", "stream",
                                 "file exceeds common download cap")
        return tmp_path
    except SafeFetchError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    except asyncio.TimeoutError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise SafeFetchError("safe_fetch_timeout", "stream",
                             "download timeout", retryable=True)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


async def _download_link_to_path(router, ctx, url: str) -> dict:
    """Download a link through canonical downloader/SafeFetcher to a temp file.

    Returns ``{"path": Path, "filename", "mime", "kind", "temp": True}``.
    Caller owns the returned temp file (persist with ``move_source=True`` or
    remove in ``finally``).  Platform/direct media uses the existing
    VideoDownloader contract (lock/timeout/max bytes/preflight), everything
    else streams through SafeFetcher's image profile.
    """
    from services import media_artifacts as _store
    from services import media_download as _md
    from services.safe_fetch import SafeFetchError
    from tools.video_downloader import (
        is_direct_media_url, is_platform_url, is_youtube_url,
    )

    text = str(url or "").strip()
    if not (text.startswith("http://") or text.startswith("https://")):
        raise _MediaFetchError("invalid_url", "Нужна http(s)-ссылка")
    await _require_download_module(ctx)
    platform = is_platform_url(text) or is_youtube_url(text)
    direct_media = is_direct_media_url(text)
    cooldown = await _cooldown_check(router, ctx)
    if platform or direct_media:
        downloader = getattr(getattr(router, "deps", None), "downloader", None)
        if downloader is not None and hasattr(downloader, "download"):
            try:
                from services import tool_router as _tr
                timeout = float(getattr(_tr, "_DOWNLOAD_TOOL_TIMEOUT", 180.0))
                max_bytes = int(getattr(
                    _tr, "_DOWNLOAD_NATIVE_MAX_BYTES", 2_000_000_000))
                path = await asyncio.wait_for(
                    downloader.download(text, None), timeout=timeout)
            except Exception as exc:
                reason = _downloader_error_reason(exc)
                logger.warning("[universal] media download failed | reason=%s",
                               reason)
                if reason == "timeout":
                    raise _MediaFetchError("timeout",
                                           "Таймаут скачивания медиа") from exc
                if reason == "too_many_bytes":
                    raise _MediaFetchError("too_many_bytes",
                                           "Файл больше допустимого размера"
                                           ) from exc
                if reason == "busy":
                    raise _MediaFetchError("busy",
                                           "Скачивание уже выполняется"
                                           ) from exc
                if reason == "unavailable":
                    raise _MediaFetchError("unavailable",
                                           "Сервис скачивания недоступен"
                                           ) from exc
                raise _MediaFetchError(reason,
                                       "Не удалось скачать медиа") from exc
            if path is None:
                raise _MediaFetchError("download_failed",
                                       "Источник не вернул файл")
            p = Path(path)
            try:
                size = int(p.stat().st_size)
            except OSError as exc:
                raise _MediaFetchError("download_failed",
                                       "Скачанный файл недоступен") from exc
            if size <= 0:
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass
                raise _MediaFetchError("download_failed", "Пустой файл")
            if size > max_bytes:
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass
                raise _MediaFetchError("too_many_bytes",
                                       "Файл больше допустимого размера")
            filename = Path(p.name or "").name or                 Path(text.split("?", 1)[0]).name or "media.bin"
            mime, kind = _validate_downloaded_media(
                p, filename=filename, require_known_media=True)
            await _cooldown_touch(cooldown, ctx)
            return {"path": p, "filename": filename, "mime": mime,
                    "kind": kind, "origin": "external_download", "temp": True}
        if not direct_media:
            raise _MediaFetchError("unavailable",
                                   "Сервис скачивания видео недоступен")
        try:
            from services import tool_router as _tr
            timeout = float(getattr(_tr, "_DOWNLOAD_TOOL_TIMEOUT", 180.0))
            p = await asyncio.wait_for(
                _safe_stream_to_temp(text, profile="video"), timeout=timeout)
        except SafeFetchError as exc:
            reason = _safe_fetch_reason(exc)
            raise _MediaFetchError(reason, "Не удалось скачать файл") from exc
        filename = Path(text.split("?", 1)[0]).name or "media.bin"
        mime, kind = _validate_downloaded_media(
            p, filename=filename, require_known_media=True)
        await _cooldown_touch(cooldown, ctx)
        return {"path": p, "filename": filename, "mime": mime,
                "kind": kind, "origin": "external_download", "temp": True}
    try:
        from services import tool_router as _tr
        timeout = float(getattr(_tr, "_DOWNLOAD_TOOL_TIMEOUT", 180.0))
        p = await asyncio.wait_for(
            _safe_stream_to_temp(text, profile="image"), timeout=timeout)
    except SafeFetchError as exc:
        reason = _safe_fetch_reason(exc)
        logger.warning("[universal] media fetch failed | reason=%s", reason)
        if reason == "too_many_bytes":
            raise _MediaFetchError("too_many_bytes",
                                   "Файл больше допустимого размера") from exc
        if reason == "timeout":
            raise _MediaFetchError("timeout",
                                   "Таймаут загрузки медиа") from exc
        raise _MediaFetchError(reason, "Не удалось загрузить медиа") from exc
    filename = Path(text.split("?", 1)[0]).name or "media.bin"
    mime, kind = _validate_downloaded_media(
        p, filename=filename, require_known_media=True)
    await _cooldown_touch(cooldown, ctx)
    return {"path": p, "filename": filename, "mime": mime,
            "kind": kind, "origin": "external_download", "temp": True}


async def _load_reply_media_to_path(router, ctx, *,
                                    allow_context: bool = False) -> dict:
    """Resolve replied/native media through existing streaming downloaders."""
    from services import media_artifacts as _store
    from services import media_download, media_references, native_media

    chat_id = _chat_id(ctx)
    bot = getattr(ctx, "bot", None)
    native = getattr(ctx, "native_media", None)
    db = getattr(getattr(router, "deps", None), "db", None)
    if bot is not None and native is not None:
        try:
            from services import tool_router as _tr
            timeout = float(getattr(_tr, "_DOWNLOAD_TOOL_TIMEOUT", 180.0))
            max_bytes = int(getattr(
                _tr, "_DOWNLOAD_NATIVE_MAX_BYTES", 2_000_000_000))
            path = await asyncio.wait_for(
                native_media.download_to_tmp(
                    bot, native, timeout=timeout, max_bytes=max_bytes),
                timeout=timeout)
        except asyncio.TimeoutError as exc:
            raise _MediaFetchError("timeout",
                                   "Таймаут получения медиа из сообщения"
                                   ) from exc
        except Exception as exc:
            kind = str(getattr(exc, "error_class", "") or "")
            if kind == "oversized":
                raise _MediaFetchError("too_many_bytes",
                                       "Файл больше допустимого размера"
                                       ) from exc
            if kind == "timeout":
                raise _MediaFetchError("timeout",
                                       "Таймаут получения медиа") from exc
            logger.warning("[universal] native media fetch failed | error=%s",
                           type(exc).__name__)
            raise _MediaFetchError("download_failed",
                                   "Не удалось получить медиа из сообщения"
                                   ) from exc
        p = Path(path)
        try:
            size = int(p.stat().st_size)
        except OSError as exc:
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
            raise _MediaFetchError("download_failed",
                                   "Скачанный файл недоступен") from exc
        if size <= 0:
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
            raise _MediaFetchError("download_failed", "Пустой файл")
        if size > max_bytes:
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
            raise _MediaFetchError("too_many_bytes",
                                   "Файл больше допустимого размера")
        native_kind = str(getattr(native, "kind", "") or "")
        declared_mime = {
            "voice": "audio/ogg",
            "video_note": "video/mp4",
            "video": "video/mp4",
            "audio": "audio/mpeg",
        }.get(native_kind, "")
        suffix = native_media.media_suffix(native) if hasattr(
            native_media, "media_suffix") else ""
        filename = f"{native_kind or 'media'}{suffix or p.suffix}"
        try:
            mime, kind = _store.validate_media_file(
                p, filename=filename, declared_mime=declared_mime,
                require_known_media=True)
        except _store.MediaContentError as exc:
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
            raise _MediaFetchError(exc.reason, exc.message) from exc
        source_msg = getattr(native, "source", None)
        src_id = getattr(source_msg, "message_id", None) if source_msg is not None else None
        origin = (_store.ORIGIN_CURRENT
                  if src_id is None
                  or src_id == getattr(ctx, "reply_to_message_id", None)
                  else _store.ORIGIN_REPLY)
        return {"path": p, "filename": filename, "mime": mime,
                "kind": kind, "origin": origin, "temp": True}
    if chat_id is not None and bot is not None:
        db = getattr(getattr(router, "deps", None), "db", None)
        getter = getattr(db, "get_media_assets_for_message", None)
        target_id = (getattr(ctx, "media_target_message_id", None)
                     or getattr(ctx, "reply_source_message_id", None)
                     or getattr(ctx, "reply_to_message_id", None))
        if callable(getter) and target_id:
            try:
                rows = await getter(chat_id, int(target_id))
            except Exception:
                rows = []
            from services import tool_router as _tr
            timeout = float(getattr(_tr, "_DOWNLOAD_TOOL_TIMEOUT", 180.0))
            max_bytes = int(getattr(
                _tr, "_DOWNLOAD_NATIVE_MAX_BYTES", 2_000_000_000))
            last_reason = "download_failed"
            for row in rows or ():
                file_id = str((row or {}).get("file_id") or "")
                if not file_id:
                    continue
                fd, tmp_name = tempfile.mkstemp(prefix="reply_media_",
                                                suffix=".bin")
                os.close(fd)
                tmp_path = Path(tmp_name)
                try:
                    await asyncio.wait_for(
                        media_download.download_api_file_to_path(
                            bot, file_id, tmp_name, site="media",
                            timeout=timeout, max_bytes=max_bytes),
                        timeout=timeout)
                except asyncio.TimeoutError:
                    last_reason = "timeout"
                    tmp_path.unlink(missing_ok=True)
                    continue
                except Exception as exc:
                    err_class = str(getattr(exc, "error_class", "") or "")
                    if err_class == "oversized":
                        last_reason = "too_many_bytes"
                    elif err_class == "timeout":
                        last_reason = "timeout"
                    else:
                        last_reason = "download_failed"
                    tmp_path.unlink(missing_ok=True)
                    continue
                try:
                    size = int(tmp_path.stat().st_size)
                except OSError:
                    size = 0
                if size <= 0 or size > max_bytes:
                    tmp_path.unlink(missing_ok=True)
                    last_reason = ("too_many_bytes" if size > max_bytes
                                   else "download_failed")
                    continue
                declared = str((row or {}).get("mime") or "")
                row_kind = str((row or {}).get("asset_kind") or "")
                filename = (str((row or {}).get("filename") or "").strip()
                            or f"{row_kind or 'media'}.bin")
                try:
                    mime, kind = _store.validate_media_file(
                        tmp_path, filename=filename, declared_mime=declared,
                        require_known_media=True)
                except _store.MediaContentError as exc:
                    tmp_path.unlink(missing_ok=True)
                    last_reason = exc.reason
                    continue
                origin = (_store.ORIGIN_CURRENT
                          if target_id == getattr(
                              ctx, "reply_to_message_id", None)
                          else (_store.ORIGIN_REPLY
                                if target_id == getattr(
                                    ctx, "reply_source_message_id", None)
                                else _store.ORIGIN_CHAT_HISTORY))
                return {"path": tmp_path, "filename": filename, "mime": mime,
                        "kind": kind, "origin": origin, "temp": True}
            raise _MediaFetchError(last_reason,
                                   "Не удалось получить медиа из сообщения")
    if allow_context:
        if bool(getattr(ctx, "external_media_required", False)):
            raise _MediaFetchError(
                "source_mismatch",
                "Для внешнего запроса нужен внешний источник (ссылка или "
                "скачанный файл); медиа из истории чата не подходит")
        # Context/event/saved durable references: resolve a unique candidate,
        # or report honest ambiguity instead of substituting an arbitrary file.
        try:
            extra = await media_references.resolve_tool_media_path(
                ctx, bot=bot, db=db)
        except media_references.MediaReferenceError as exc:
            raise _MediaFetchError(exc.reason, exc.message) from exc
        if extra is not None:
            return extra
    raise _MediaFetchError("no_source",
                           "Нет медиа в сообщении или ответе")


async def fetch_media(router, arguments: dict, ctx) -> str:
    from services import media_artifacts as _store

    args = arguments if isinstance(arguments, dict) else {}
    chat_id = _chat_id(ctx)
    if chat_id is None:
        return _error("no_chat", "Не определён текущий чат")
    if not await _module_download_enabled(ctx):
        return _error("module_disabled", "Скачивание медиа отключено")
    url = str(args.get("url") or "").strip()
    source = str(args.get("source") or "").strip().lower()
    if not url and not source:
        url = str(getattr(ctx, "resolved_url", "") or "").strip()
    temp_path: Path | None = None
    try:
        media = None
        source_kind = ""
        if url:
            media = await _download_link_to_path(router, ctx, url)
            source_kind = "link"
        elif source == "reply" or (
                getattr(ctx, "native_media", None) is not None
                or getattr(ctx, "reply_source_message_id", None)
                or getattr(ctx, "media_target_message_id", None)):
            try:
                media = await _load_reply_media_to_path(router, ctx)
                source_kind = "reply"
            except _MediaFetchError as exc:
                if str(exc.reason or "") != "no_source":
                    raise
                media = None
        if media is None:
            if bool(getattr(ctx, "external_media_required", False)):
                raise _MediaFetchError(
                    "source_mismatch",
                    "Для внешнего запроса нужна ссылка или внешний "
                    "источник; медиа из истории чата не подходит")
            # Durable saved/context references (current/reply/event candidates
            # already in tool context or previously stored chat artifacts).
            from services import media_references as _media_refs
            try:
                media = await _media_refs.resolve_tool_media_path(
                    ctx, bot=getattr(ctx, "bot", None),
                    db=getattr(getattr(router, "deps", None), "db", None))
            except _media_refs.MediaReferenceError as exc:
                raise _MediaFetchError(exc.reason, exc.message) from exc
            if media is not None:
                source_kind = "context"
        if media is None:
            return _error("no_source",
                          "Не указана ссылка или сообщение с медиа")
        temp_path = Path(media["path"])
        origin = str(media.get("origin") or _store.ORIGIN_CHAT_HISTORY)
        if not _origin_allowed(origin, ctx):
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
            temp_path = None
            raise _MediaFetchError(
                "source_mismatch",
                "Для внешнего запроса нужен результат внешнего поиска или "
                "скачанный файл, а не медиа из истории чата")
        artifact = await _store.persist_path_async(
            chat_id, temp_path, filename=media.get("filename", ""),
            mime=media.get("mime", ""), kind=media.get("kind", ""),
            db=getattr(getattr(router, "deps", None), "db", None),
            move_source=True, origin=origin)
        temp_path = None
        try:
            fetched_ids = getattr(ctx, "turn_fetched_media_ids", None)
            if isinstance(fetched_ids, set):
                fetched_ids.add(str(artifact.asset_id))
        except Exception:
            pass
    except _MediaFetchError as exc:
        return _error(exc.reason, exc.message)
    except Exception as exc:
        logger.warning("[universal] media persist failed | error=%s",
                       type(exc).__name__)
        return _error("store_failed", "Не удалось сохранить медиа")
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
    artifact_ref = artifact.as_ref()
    media_ref = artifact.media_ref()
    _publish(ctx, "fetch_media", media=(media_ref,),
             artifacts=(artifact_ref,))
    return _json({
        "status": "ok",
        "source_kind": source_kind,
        "origin": artifact.origin or "",
        "artifact": artifact.as_dict(),
        "artifact_ref": _ar.encode_ref_token(artifact_ref),
        "media_ref": _ar.encode_ref_token(media_ref),
    })


async def send_media(router, arguments: dict, ctx) -> str:
    from services import media_artifacts as _store
    from services import media_references as _media_refs
    from services import media_send, telegram_send as _tg

    args = arguments if isinstance(arguments, dict) else {}
    if ctx is None or getattr(ctx, "bot", None) is None:
        return _error("unavailable", "Отправка медиа недоступна")
    chat_id = _chat_id(ctx)
    if chat_id is None:
        return _error("no_chat", "Не определён текущий чат")
    requested_target = _signed_int(args.get("target_chat_id"))
    authorized_target = _signed_int(
        getattr(ctx, "authorized_target_chat_id", None))
    if requested_target is not None and requested_target != chat_id \
            and authorized_target != requested_target:
        return _error("link_required",
                      "Отправка медиа в другой чат требует разрешённой связи")
    delivery_chat_id = authorized_target or chat_id
    source = str(args.get("source") or "auto").strip().lower()
    if source not in ("auto", "link", "reply", "artifact"):
        return _error("invalid_source", "Некорректный источник медиа")
    caption = str(args.get("caption") or "") or None
    raw_reply = args.get("reply_to_message_id")
    reply_to = None
    if raw_reply not in (None, ""):
        reply_to = _positive_int(raw_reply)
        if reply_to is None:
            return _error("invalid_reply_target",
                          "Некорректный идентификатор сообщения для ответа")
    media_arg = str(args.get("media") or "").strip()
    asset_id = str(args.get("asset_id") or "").strip()

    path: Path | None = None
    temp_path: Path | None = None
    artifact = None
    origin = ""
    fresh_external = False
    in_turn_media = False
    mime = filename = kind = ""
    try:
        if source == "reply":
            fetched = await _load_reply_media_to_path(router, ctx)
            temp_path = Path(fetched["path"])
            path = temp_path
            mime, filename, kind = (fetched["mime"], fetched["filename"],
                                    fetched["kind"])
            origin = str(fetched.get("origin") or _store.ORIGIN_CHAT_HISTORY)
            in_turn_media = origin in (_store.ORIGIN_CURRENT,
                                       _store.ORIGIN_REPLY)
        else:
            if media_arg.startswith("ar1:"):
                ref = _ar.decode_ref_token(media_arg)
                if ref is None:
                    return _error("invalid_ref",
                                  "Некорректная ссылка на медиа")
                reason = _ar.validate_ref(ref, chat_id=chat_id)
                if reason:
                    return _error(reason, "Медиа вне области действия чата")
                if ref.kind not in (_ar.KIND_ARTIFACT, _ar.KIND_MEDIA):
                    return _error("type_mismatch",
                                  "Ссылка не указывает на медиа")
                asset_id = str(ref.ref_id)
            if asset_id:
                artifact = _store.load_artifact(asset_id, chat_id=chat_id)
                if artifact is None:
                    db = getattr(getattr(router, "deps", None), "db", None)
                    try:
                        artifact = await _media_refs.ensure_artifact_for_reference(
                            {"asset_id": asset_id, "source": source},
                            ctx, chat_id=chat_id,
                            bot=getattr(ctx, "bot", None), db=db)
                    except _media_refs.MediaReferenceError as exc:
                        return _error(exc.reason, exc.message or
                                      "Медиа недоступно")
                    except Exception:
                        artifact = None
                if artifact is None or not getattr(artifact, "stored", False) \
                        or not Path(artifact.path).is_file():
                    return _error("artifact_unavailable",
                                  "Медиа-артефакт не найден в этом чате")
                path = artifact.path
                mime, filename, kind = (artifact.mime, artifact.filename,
                                        artifact.kind)
                origin = _store.effective_origin(artifact)
                asset_id = str(artifact.asset_id or asset_id)
                try:
                    _turn_ids = getattr(ctx, "turn_fetched_media_ids", None)
                    fresh_external = bool(
                        isinstance(_turn_ids, set)
                        and str(asset_id) in _turn_ids)
                except Exception:
                    fresh_external = False
                in_turn_media = fresh_external or (
                    origin in (_store.ORIGIN_CURRENT, _store.ORIGIN_REPLY)
                    and getattr(artifact, "tg_message_id", None) is not None
                    and int(artifact.tg_message_id)
                    in _same_turn_message_ids(ctx))
            elif source in ("auto", "link") and (
                    media_arg.startswith("http://")
                    or media_arg.startswith("https://")):
                fetched = await _download_link_to_path(router, ctx, media_arg)
                temp_path = Path(fetched["path"])
                path = temp_path
                mime, filename, kind = (fetched["mime"], fetched["filename"],
                                        fetched["kind"])
                origin = str(fetched.get("origin")
                             or _store.ORIGIN_EXTERNAL_DOWNLOAD)
                fresh_external = True
            elif source in ("auto", "artifact") and media_arg:
                artifact = _store.load_artifact(media_arg, chat_id=chat_id)
                if artifact is None:
                    db = getattr(getattr(router, "deps", None), "db", None)
                    try:
                        artifact = await _media_refs.ensure_artifact_for_reference(
                            {"asset_id": media_arg, "source": source},
                            ctx, chat_id=chat_id,
                            bot=getattr(ctx, "bot", None), db=db)
                    except _media_refs.MediaReferenceError as exc:
                        return _error(exc.reason, exc.message or
                                      "Медиа недоступно")
                    except Exception:
                        artifact = None
                if artifact is None or not getattr(artifact, "stored", False) \
                        or not Path(artifact.path).is_file():
                    return _error("artifact_unavailable",
                                  "Медиа-артефакт не найден в этом чате")
                path = artifact.path
                mime, filename, kind = (artifact.mime, artifact.filename,
                                        artifact.kind)
                origin = _store.effective_origin(artifact)
                asset_id = str(artifact.asset_id or media_arg)
                try:
                    _turn_ids = getattr(ctx, "turn_fetched_media_ids", None)
                    fresh_external = bool(
                        isinstance(_turn_ids, set)
                        and str(asset_id) in _turn_ids)
                except Exception:
                    fresh_external = False
                in_turn_media = fresh_external or (
                    origin in (_store.ORIGIN_CURRENT, _store.ORIGIN_REPLY)
                    and getattr(artifact, "tg_message_id", None) is not None
                    and int(artifact.tg_message_id)
                    in _same_turn_message_ids(ctx))
            elif source == "auto":
                fetched = await _load_reply_media_to_path(
                    router, ctx, allow_context=True)
                temp_path = Path(fetched["path"])
                path = temp_path
                mime, filename, kind = (fetched["mime"], fetched["filename"],
                                        fetched["kind"])
                origin = str(fetched.get("origin")
                             or _store.ORIGIN_CHAT_HISTORY)
                in_turn_media = origin in (_store.ORIGIN_CURRENT,
                                           _store.ORIGIN_REPLY)
            else:
                return _error("no_media", "Не указан источник медиа")
        created_ids = getattr(ctx, "turn_created_media_ids", None)
        created_this_turn = bool(
            asset_id and isinstance(created_ids, set)
            and str(asset_id) in created_ids
            and origin == _store.ORIGIN_GENERATED)
        if (not (_origin_allowed(origin, ctx) or created_this_turn)) or (
                bool(getattr(ctx, "external_media_required", False))
                and not (fresh_external or in_turn_media
                         or created_this_turn)):
            raise _MediaFetchError(
                "source_mismatch",
                "Для внешнего запроса нужен результат внешнего поиска или "
                "скачанный файл текущего запроса, а не медиа из истории чата")
        media_send_kwargs = {
            "path": path, "mime": mime, "kind": kind, "filename": filename,
            "reply_to": reply_to, "caption": caption,
        }
        thread_id = _positive_int(args.get("topic_id")) or (
            getattr(ctx, "message_thread_id", None)
            if delivery_chat_id == chat_id
            else getattr(ctx, "link_topic_id", None))
        if thread_id:
            media_send_kwargs["message_thread_id"] = int(thread_id)
        sent = await media_send.send_media_asset(
            getattr(ctx, "bot"), delivery_chat_id, **media_send_kwargs)
    except _MediaFetchError as exc:
        return _error(exc.reason, exc.message)
    except Exception as exc:
        logger.warning("[universal] send_media failed | chat=%s | error=%s",
                       chat_id, type(exc).__name__)
        return _error("send_failed", "Не удалось отправить медиа")
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
    if sent is None:
        _tool_result.set_signal(ctx, {
            "status": _tool_result.STATUS_DELIVERY_UNKNOWN,
            "error_code": "delivery_unknown", "retryable": False})
        return _json({"status": "delivery_unknown",
                      "reason": "delivery_unknown",
                      "origin": origin,
                      "message": "Отправка медиа не подтверждена Telegram"})
    message_id = _tg.media_message_id(sent)
    if message_id is not None:
        _set_delivery_receipt(ctx, delivery_chat_id, message_id, "media_send")
        try:
            ref = _ar.MessageRef(
                ref_id=f"tg:{delivery_chat_id}:{message_id}",
                chat_scope=delivery_chat_id,
                origin="telegram", producer="media_send")
            _publish(ctx, "send_media", messages=(ref,))
        except Exception:
            pass
    return _json({
        "status": "success",
        "message_id": message_id,
        "chat_id": delivery_chat_id,
        "source_chat_id": chat_id,
        "reply_to_message_id": reply_to,
        "kind": kind,
        "mime": mime,
        "origin": origin,
        "artifact": artifact.as_dict() if artifact is not None else None,
    })


# ── browser use ────────────────────────────────────────────────────────────

async def browser(router, arguments: dict, ctx) -> str:
    """Thin capability handler for the shared headless Chromium service."""
    from services import action_runtime as _action_runtime
    from services import browser_use as _browser
    from services import media_artifacts as _store

    chat_id = _chat_id(ctx)
    if chat_id is None:
        return _error("no_chat", "Не определён текущий чат")
    args = arguments if isinstance(arguments, dict) else {}
    db = getattr(getattr(router, "deps", None), "db", None)
    try:
        result = await _browser.execute(
            args, chat_id=chat_id, ctx=ctx, db=db)
    except _browser.BrowserToolError as exc:
        return _error(exc.reason, exc.message, **exc.extra)
    except Exception as exc:
        logger.warning("[universal] browser failed | chat=%s | error=%s",
                       chat_id, type(exc).__name__)
        return _error("browser_failed",
                      "Не удалось выполнить действие браузера")
    artifact = result.pop("_artifact_obj", None)
    if artifact is not None:
        try:
            artifact_ref = artifact.as_ref()
            media_ref = artifact.media_ref()
            _publish(ctx, "browser", artifacts=(artifact_ref,),
                     media=(media_ref,))
            fetched = getattr(ctx, "turn_fetched_media_ids", None)
            if isinstance(fetched, set):
                fetched.add(str(artifact.asset_id))
            result.setdefault("artifact_ref",
                              _action_runtime.encode_ref_token(artifact_ref))
            result.setdefault("media_ref",
                              _action_runtime.encode_ref_token(media_ref))
        except Exception:
            logger.debug("[universal] browser artifact publish failed",
                         exc_info=False)
    return _json(result)


# ── chat analytics / summary / shop service request ────────────────────────

async def get_chat_analytics(router, arguments: dict, ctx) -> str:
    chat_id = _chat_id(ctx)
    if chat_id is None:
        return _error("no_chat", "Не определён текущий чат")
    method = getattr(router, "chat_analytics", None)
    if not callable(method):
        return _error("unavailable", "Сервис аналитики недоступен")
    args = arguments if isinstance(arguments, dict) else {}
    try:
        raw = await method(args, ctx)
    except Exception as exc:
        logger.warning("[universal] analytics failed | error=%s",
                       type(exc).__name__)
        return _error("analytics_failed", "Не удалось посчитать аналитику")
    text = raw if isinstance(raw, str) else _json(raw or {})
    _publish(ctx, "get_chat_analytics", text=text)
    return text


async def summarize_chat(router, arguments: dict, ctx) -> str:
    chat_id = _chat_id(ctx)
    if chat_id is None:
        return _error("no_chat", "Не определён текущий чат")
    args = arguments if isinstance(arguments, dict) else {}
    window: dict = {}
    raw_hours = args.get("hours")
    if raw_hours not in (None, ""):
        hours = _positive_int(raw_hours)
        if hours is None:
            return _error("invalid_arguments", "Часы должны быть целым > 0")
        window["hours"] = hours
    try:
        from services import summary_scheduler, summary_test_run, web_runtime
        enabled, source = await summary_scheduler.summary_effective_enabled(
            chat_id)
        if not enabled:
            return _error("module_disabled", "Сводки отключены",
                          source=source)
        generator = web_runtime.get_summary_generator()
        if generator is None:
            return _error("unavailable", "Сервис сводок недоступен")
        correlation_id = (getattr(ctx, "correlation_id", None)
                          or getattr(ctx, "run_id", None))
        result = await summary_test_run.run_summary_test(
            chat_id, window, correlation_id=correlation_id,
            generator=generator)
        payload = result.as_dict() if hasattr(result, "as_dict") else {}
    except Exception as exc:
        logger.warning("[universal] summary failed | error=%s",
                       type(exc).__name__)
        return _error("summary_failed", "Не удалось построить сводку")
    status = str(payload.get("status") or "")
    diagnostics = payload.get("diagnostics") or []
    stages = payload.get("stages") or {}
    if status in ("error", "invalid"):
        reason = ""
        if diagnostics and isinstance(diagnostics[0], dict):
            reason = str(diagnostics[0].get("code")
                         or diagnostics[0].get("reason") or "")
        return _error(reason or "summary_failed",
                      "Не удалось построить сводку",
                      diagnostics=diagnostics, stages=stages)
    if status in ("empty", "skipped"):
        reason = ""
        if diagnostics and isinstance(diagnostics[0], dict):
            reason = str(diagnostics[0].get("code") or "")
        return _json({
            "status": status,
            "reason": reason or status,
            "dry_run": True,
            "publication": payload.get("publication") or {},
            "window": payload.get("window") or {},
            "stages": stages,
            "diagnostics": diagnostics,
        })
    artifacts = payload.get("artifacts") or {}
    summary_text = (str(artifacts.get("plain_preview") or "")
                    or str(artifacts.get("rich_preview") or ""))
    if not summary_text.strip():
        return _error("empty_summary", "Сводка не содержит текста",
                      stages=stages, diagnostics=diagnostics)
    _publish(ctx, "summarize_chat", text=summary_text)
    return _json({
        "status": "ok",
        "dry_run": True,
        "publication": payload.get("publication") or {},
        "window": payload.get("window") or {},
        "summary": summary_text,
        "stages": stages,
        "diagnostics": diagnostics,
    })


class _ToolMessageAdapter:
    """Minimal aiogram-Message-like source bound to the trusted ToolContext."""

    def __init__(self, ctx, *, chat_id: int | None = None,
                 thread_id: int | None = None) -> None:
        from types import SimpleNamespace
        self.bot = getattr(ctx, "bot", None)
        user_id = getattr(ctx, "user_id", None)
        self.from_user = SimpleNamespace(
            id=int(user_id) if user_id is not None else 0,
            is_bot=False, username="", first_name="", last_name="")
        self.chat = SimpleNamespace(
            id=int(chat_id if chat_id is not None else getattr(ctx, "chat_id")),
            type="supergroup", title="")
        if chat_id is not None:
            # Cross-chat delivery: the target scope is the saved link topic
            # (or the target's General scope), never the source chat topic.
            self._shop_source_chat_id = int(chat_id)
            self._shop_source_thread_id = _positive_int(thread_id)
        else:
            # Same-chat source scope comes from the trusted normalized forum
            # topic on ToolContext, not from raw message_thread_id (which is
            # also set for non-forum reply chains).  Explicit ``None`` still
            # suppresses that raw value in thread_scope_of.
            self._shop_source_thread_id = _positive_int(
                thread_id if thread_id is not None
                else getattr(ctx, "forum_topic_id", None))
        self.text = str(getattr(ctx, "query", "") or "")
        try:
            self.message_id = int(getattr(ctx, "reply_to_message_id", 0) or 0)
        except (TypeError, ValueError):
            self.message_id = 0
        self.message_thread_id = getattr(ctx, "message_thread_id", None)
        self.reply_to_message = None
        # Preserve the turn's current/reply/event media references so a tool
        # route into the shop checkout keeps the same attachment context.
        self.media_refs = [
            dict(item) for item in (
                getattr(ctx, "available_media_refs", None) or ())
            if isinstance(item, dict)
            and str(item.get("source") or "") in (
                "current", "reply", "event", "previous")]
        self.sent: list = []
        self.last_message_id: int | None = None

    async def answer(self, text, **kwargs):
        if self.bot is None:
            raise RuntimeError("bot_unavailable")
        sent = await self.bot.send_message(
            chat_id=int(self.chat.id), text=text, **kwargs)
        self.sent.append(sent)
        mid = getattr(sent, "message_id", None)
        if mid is not None:
            try:
                self.last_message_id = int(mid)
            except (TypeError, ValueError):
                pass
        return sent


async def linked_chat(router, arguments: dict, ctx) -> str:
    """Read/analyze/transfer through an explicit directional chat link."""
    from services import chat_links as _links
    from services import media_artifacts as _store
    from services import media_references as _media_refs
    from services import media_send
    from services import telegram_send as _tg

    args = arguments if isinstance(arguments, dict) else {}
    if ctx is None:
        return _error("unavailable", "Действие недоступно")
    source_chat_id = _chat_id(ctx)
    if source_chat_id is None:
        return _error("no_chat", "Не определён исходный чат")
    target_chat_id = _signed_int(args.get("target_chat_id"))
    if target_chat_id is None:
        return _error("target_chat_required", "Укажи связанный чат")
    if int(target_chat_id) == int(source_chat_id):
        return _error("same_chat_not_link",
                      "Связь нужна только с другим чатом")
    operation = str(args.get("operation") or "").strip().lower()
    action, default_class, op_err = _links.required_link_action(
        "linked_chat", args)
    if op_err:
        return _error(op_err, "Неизвестная операция связанного чата")
    topic_id = _positive_int(args.get("topic_id"))
    data_class = str(
        args.get("data_class") or default_class or "text").strip().lower()
    if data_class not in ("text", "metadata", "media"):
        return _error("invalid_data_class", "Некорректный класс данных")
    db = (getattr(getattr(router, "deps", None), "db", None)
          or getattr(ctx, "db", None))
    if db is None:
        try:
            from services import lore_runtime
            db = lore_runtime.get_lore_db()
        except Exception:
            db = None
    ok_link, link_reason, active_link = await _links.authorize(
        db, source_chat_id=int(source_chat_id),
        target_chat_id=int(target_chat_id), action=action,
        user_id=getattr(ctx, "user_id", None), topic_id=topic_id,
        data_class=data_class)
    if not ok_link:
        return _error(link_reason or "link_denied",
                      "Действие с другим чатом запрещено связью")
    bot_ok, bot_reason = await _links.bot_is_member(
        getattr(ctx, "bot", None), int(target_chat_id))
    if not bot_ok:
        return _error(bot_reason or "bot_not_in_target_chat",
                      "Бот недоступен в целевом чате")
    link_id = str((active_link or {}).get("link_id") or "")
    if operation == "observe_events":
        from services import event_ingress as _ingress
        await _ingress.ensure_schema(db)
        limit = _positive_int(args.get("limit"))
        try:
            conn = getattr(db, "db", db)
            sql = ("SELECT event_type, event_time, message_id, payload_json "
                   "FROM telegram_event_ingress WHERE chat_id=? "
                   "ORDER BY ingress_seq DESC")
            params: list = [int(target_chat_id)]
            if limit is not None:
                sql += " LIMIT ?"
                params.append(int(limit))
            cursor = await conn.execute(sql, tuple(params))
            rows = list(await cursor.fetchall())
        except Exception:
            rows = []
        events = []
        for row in rows:
            def _v(row, key, idx):
                try:
                    return row[key]
                except Exception:
                    try:
                        return row[idx]
                    except Exception:
                        return None
            try:
                event_payload = json.loads(str(_v(row, "payload_json", 3) or "{}"))
            except Exception:
                event_payload = {}
            try:
                row_thread = _positive_int(event_payload.get("thread_id"))
            except Exception:
                row_thread = None
            if topic_id is not None and row_thread != int(topic_id):
                continue
            if topic_id is None and active_link and (active_link.get("topics") or []):
                continue
            item = {
                "event_type": str(_v(row, "event_type", 0) or ""),
                "event_time": _int_any(_v(row, "event_time", 1)),
                "message_id": _int_any(_v(row, "message_id", 2)),
                "kind": str(event_payload.get("kind") or ""),
                "media_kind": str(event_payload.get("media_kind") or ""),
            }
            if row_thread is not None:
                item["topic_id"] = int(row_thread)
            events.append(item)
        return _json({
            "status": "ok",
            "operation": operation,
            "target_chat_id": int(target_chat_id),
            "topic_id": topic_id,
            "data_class": data_class,
            "link_id": link_id,
            "events": events,
        })
    if operation in ("read_recent", "analyze"):
        rows: list = []
        limit = _positive_int(args.get("limit"))
        try:
            conn = getattr(db, "db", db)
            sql = ("SELECT tg_message_id, text, caption, media_type, sent_at, "
                   "timestamp, thread_id FROM smart_messages WHERE chat_id=? "
                   "ORDER BY COALESCE(tg_message_id, id) DESC")
            params: list = [int(target_chat_id)]
            if limit is not None:
                sql += " LIMIT ?"
                params.append(int(limit))
            cursor = await conn.execute(sql, tuple(params))
            rows = list(await cursor.fetchall())
        except Exception:
            try:
                rows = list(await db.get_recent_messages(
                    int(target_chat_id), limit if limit is not None else None))
            except Exception:
                rows = []
        rows = list(reversed(rows))

        def _val(row, key, idx):
            try:
                return row[key]
            except Exception:
                try:
                    return row[idx]
                except Exception:
                    return None

        messages = []
        for row in rows:
            row_thread = _positive_int(_val(row, "thread_id", 6))
            if topic_id is not None and row_thread != int(topic_id):
                continue
            if topic_id is None and active_link and (active_link.get("topics") or []):
                continue
            item: dict = {}
            if data_class == "text":
                text = str(_val(row, "text", 1) or _val(row, "caption", 2) or "")
                if not text:
                    continue
                item["text"] = text
            elif data_class == "media":
                kind = str(_val(row, "media_type", 3) or "")
                if not kind:
                    continue
                item["media_kind"] = kind
            else:
                item["message_id"] = _int_any(_val(row, "tg_message_id", 0))
                item["sent_at"] = _int_any(
                    _val(row, "sent_at", 4) or _val(row, "timestamp", 5))
            if topic_id is not None:
                item["topic_id"] = int(topic_id)
            messages.append(item)
        text_out = "\n".join(str(m.get("text") or "") for m in messages
                              if m.get("text"))
        if text_out:
            _publish(ctx, "linked_chat", text=text_out)
        return _json({
            "status": "ok",
            "operation": operation,
            "target_chat_id": int(target_chat_id),
            "topic_id": topic_id,
            "data_class": data_class,
            "link_id": link_id,
            "messages": messages,
        })
    if operation in ("transfer_text", "publish_result"):
        if getattr(ctx, "bot", None) is None:
            return _error("unavailable", "Отправка сообщения недоступна")
        text = str(args.get("text") or "")
        if not text.strip():
            return _error("empty_text", "Пустой текст сообщения")
        kwargs = {}
        if topic_id:
            kwargs["message_thread_id"] = int(topic_id)
        reply_to = _positive_int(args.get("reply_to_message_id"))
        if reply_to:
            kwargs["reply_to_message_id"] = int(reply_to)
        try:
            sent = await _tg.send_text(
                getattr(ctx, "bot"), int(target_chat_id), text, **kwargs)
        except Exception as exc:
            return _error("send_failed",
                          "Не удалось отправить сообщение в связанный чат")
        message_id = _tg.media_message_id(sent)
        if message_id is not None:
            _set_delivery_receipt(ctx, int(target_chat_id), message_id,
                                  "linked_chat")
            try:
                ref = _ar.MessageRef(
                    ref_id=f"tg:{int(target_chat_id)}:{message_id}",
                    chat_scope=int(target_chat_id), origin="telegram",
                    producer="linked_chat")
                _publish(ctx, "linked_chat", messages=(ref,))
            except Exception:
                pass
        return _json({"status": "success", "operation": operation,
                      "target_chat_id": int(target_chat_id),
                      "message_id": message_id, "link_id": link_id})
    if operation == "transfer_media":
        if getattr(ctx, "bot", None) is None:
            return _error("unavailable", "Отправка медиа недоступна")
        spec = args.get("media")
        if not spec and args.get("asset_id"):
            spec = args.get("asset_id")
        if not spec:
            return _error("no_media", "Не указан источник медиа")
        try:
            artifact = await _media_refs.resolve_deliver_media(
                spec, ctx, chat_id=int(source_chat_id),
                bot=getattr(ctx, "bot", None), db=db)
        except Exception as exc:
            reason = getattr(exc, "reason", "media_unavailable")
            return _error(str(reason), "Медиа недоступно в связанном чате")
        if artifact is None or not getattr(artifact, "stored", False):
            return _error("media_unavailable", "Медиа недоступно")
        kwargs = {"path": artifact.path, "mime": artifact.mime,
                  "kind": artifact.kind, "filename": artifact.filename,
                  "caption": str(args.get("caption") or "") or None}
        if topic_id:
            kwargs["message_thread_id"] = int(topic_id)
        reply_to = _positive_int(args.get("reply_to_message_id"))
        if reply_to:
            kwargs["reply_to"] = int(reply_to)
        try:
            sent = await media_send.send_media_asset(
                getattr(ctx, "bot"), int(target_chat_id), **kwargs)
        except Exception:
            return _error("send_failed",
                          "Не удалось отправить медиа в связанный чат")
        message_id = _tg.media_message_id(sent)
        if message_id is not None:
            _set_delivery_receipt(ctx, int(target_chat_id), message_id,
                                  "linked_chat")
            try:
                ref = _ar.MessageRef(
                    ref_id=f"tg:{int(target_chat_id)}:{message_id}",
                    chat_scope=int(target_chat_id), origin="telegram",
                    producer="linked_chat")
                _publish(ctx, "linked_chat", messages=(ref,))
            except Exception:
                pass
        return _json({"status": "success", "operation": operation,
                      "target_chat_id": int(target_chat_id),
                      "message_id": message_id, "link_id": link_id,
                      "artifact": artifact.as_dict()})
    return _error("unknown_link_operation", "Неизвестная операция")


def _int_any(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


async def render_chart(router, arguments: dict, ctx) -> str:
    """Render verified numeric series to a deterministic PNG artifact.

    No generative model, arbitrary code or hidden publication: the result is a
    durable chat-scoped artifact that can be sent by ``send_media`` or bound
    into a following step/order.
    """
    from services import chart_renderer as _charts
    from services import media_artifacts as _store

    args = arguments if isinstance(arguments, dict) else {}
    chat_id = _chat_id(ctx)
    if chat_id is None:
        return _error("no_chat", "Не определён текущий чат")
    spec, reason = _charts.normalize_spec(args)
    if spec is None:
        chart_errors = {
            "chart_unit_conflict": (
                "Разные единицы измерения нельзя совместить на одной "
                "числовой шкале. Укажи один общий показатель и единицу."),
            "invalid_chart_value": (
                "Одно из значений не является числом. Пропуск обозначай null."),
            "chart_points_required": (
                "Нужны хотя бы одни числовые данные для графика."),
        }
        return _error(reason or "invalid_chart",
                      chart_errors.get(
                          str(reason or ""),
                          "Некорректные данные графика"))
    try:
        png = _charts.render_png(spec)
    except ValueError as exc:
        logger.warning("[universal] chart spec rejected | error=%s",
                       str(exc))
        return _error(str(exc) or "invalid_chart",
                      "Некорректные данные графика")
    except Exception as exc:
        logger.warning("[universal] chart render failed | error=%s",
                       type(exc).__name__)
        return _error("render_failed", "Не удалось построить график")
    db = getattr(getattr(router, "deps", None), "db", None)
    try:
        artifact = await _store.persist_bytes_async(
            chat_id, png, filename="chart.png", mime="image/png",
            kind="photo", db=db, origin=_store.ORIGIN_GENERATED)
    except Exception as exc:
        logger.warning("[universal] chart store failed | error=%s",
                       type(exc).__name__)
        return _error("store_failed", "Не удалось сохранить график")
    try:
        created = getattr(ctx, "turn_created_media_ids", None)
        if not isinstance(created, set):
            created = set()
            setattr(ctx, "turn_created_media_ids", created)
        created.add(str(artifact.asset_id))
    except Exception:
        pass
    artifact_ref = artifact.as_ref()
    media_ref = artifact.media_ref()
    _publish(ctx, "render_chart", media=(media_ref,),
             artifacts=(artifact_ref,))
    return _json({
        "status": "ok",
        "chart_type": spec["chart_type"],
        "series": [
            {"label": s["label"], "unit": s["unit"],
             "points": [
                 {"x": p["x"], "y": p["y"],
                  **({"missing": True} if p.get("missing") else {}),
                  **({"source": p["source"]} if p.get("source") else {})}
                 for p in s["points"]]}
            for s in spec["series"]
        ],
        "artifact": artifact.as_dict(),
        "artifact_ref": _ar.encode_ref_token(artifact_ref),
        "media_ref": _ar.encode_ref_token(media_ref),
    })


def _checkout_continuation_binding(delivery_chat_id: int, user_id: int,
                                   adapter) -> dict:
    """Durable identity of the exact checkout created/continued by this turn.

    The continuation is bound to the panel draft / intake session and its
    stable order intent, never to chat+buyer alone.  Reads only the existing
    shop draft/intake stores; does not create or mutate anything.
    """
    try:
        from handlers import shop_panel as _panel_handler
        from services import shop_checkout_claim as _claim
        thread_scope = None
        thread_fn = getattr(_panel_handler, "thread_scope_of", None)
        if callable(thread_fn):
            thread_scope = thread_fn(adapter)
        else:
            thread_scope = getattr(adapter, "message_thread_id", None)
        sessions = getattr(_panel_handler, "_sessions", None)
        session = None
        if sessions is not None and callable(getattr(sessions, "get", None)):
            session = sessions.get(int(delivery_chat_id), int(user_id))
        if session is not None:
            scope_fn = getattr(_panel_handler, "_session_thread_scope_ok",
                               None)
            if callable(scope_fn) and not scope_fn(thread_scope, session):
                session = None
            else:
                stage = str(getattr(session, "stage", "") or "")
                if stage in ("cancelled", "done", "expired", "intake_error"):
                    session = None
        intake = None
        intake_fn = getattr(_panel_handler, "_get_intake", None)
        if callable(intake_fn):
            intake = intake_fn()
        intake_id = (str(getattr(session, "intake_session_id", "") or "")
                     if session is not None else "")
        if session is None and not intake_id and intake is not None:
            getter = getattr(intake, "latest_open_session", None)
            if callable(getter):
                try:
                    durable = getter(
                        user_id=int(user_id), chat_id=int(delivery_chat_id),
                        product_key=None, thread_id=thread_scope)
                except Exception:
                    durable = None
                if durable is not None:
                    intake_id = str(getattr(durable, "session_id", "") or "")
        if session is None and not intake_id:
            return {}
        action = ""
        revision = None
        if intake_id and intake is not None:
            try:
                snapshot = intake.session_snapshot(
                    user_id=int(user_id), chat_id=int(delivery_chat_id),
                    session_id=intake_id)
            except Exception:
                snapshot = None
            if snapshot is not None:
                revision = int(getattr(snapshot, "revision", 0) or 0)
                fields_fn = getattr(_panel_handler, "_checkout_intent_fields",
                                    None)
                fields = (fields_fn(getattr(snapshot, "intent", None))
                          if callable(fields_fn) else {})
                if isinstance(fields, Mapping):
                    action = str(fields.get("capability")
                                 or fields.get("action") or "")
        product = ""
        token = ""
        existing_order = ""
        if session is not None:
            product = str(getattr(getattr(session, "product_key", None),
                                  "value", "") or "")
            action = action or product
            token = str(getattr(session, "token", "") or "")
            existing_order = str(getattr(session, "order_id", "") or "")
            if revision is None:
                revision = int(getattr(session, "revision", 0) or 0)
        action = str(action or product or "")
        try:
            from services import shop_moderation_intent as _intent
            action = str(_intent.canonical_checkout_action(action) or action)
        except Exception:
            action = action.strip().lower()
        if intake_id:
            return {
                "checkout_kind": "intake",
                "checkout_id": intake_id,
                "order_intent_id": _claim.order_id_intake(intake_id),
                "checkout_revision": revision,
                "checkout_chat_id": int(delivery_chat_id),
                "checkout_action": action or product,
                "order_id": existing_order,
            }
        if token:
            return {
                "checkout_kind": "panel",
                "checkout_id": token,
                "order_intent_id": _claim.order_id_panel(token),
                "checkout_revision": revision,
                "checkout_chat_id": int(delivery_chat_id),
                "checkout_action": action or product,
                "order_id": existing_order,
            }
        return {}
    except Exception:
        logger.info("[universal] checkout binding capture failed",
                    exc_info=True)
        return {}


async def shop_service_request(router, arguments: dict, ctx) -> str:
    """Delegate a shop/moderation request to the existing canonical flow.

    Starts/continues the existing panel checkout or routes cancel through the
    canonical ``handlers.shop_service_cancel`` stop seam; it never applies a
    moderation effect, creates a paid order or charges without the canonical
    catalog/payment/vote/ACL/confirmation path.
    """
    from services import direct_l1 as _l1
    from services import shop_catalog as _catalog

    args = arguments if isinstance(arguments, dict) else {}
    chat_id = _chat_id(ctx)
    if chat_id is None:
        return _error("no_chat", "Не определён текущий чат")
    user_id = getattr(ctx, "user_id", None)
    if user_id in (None, 0):
        return _error("permission_denied", "Нет доверенного пользователя")
    target_chat_id = _signed_int(args.get("target_chat_id"))
    cross_chat = bool(target_chat_id is not None
                      and int(target_chat_id) != int(chat_id))
    if cross_chat:
        try:
            from services import chat_links as _links
            link_db = getattr(getattr(router, "deps", None), "db", None)
            link_id = str(getattr(ctx, "link_id", "") or "")
            if not link_id or getattr(ctx, "authorized_target_chat_id", None) != target_chat_id:
                return _error("link_required",
                              "Нужна явная действующая связь с этим чатом")
            ok_link, link_reason = await _links.require_dependent_link(
                link_db, link_id=link_id,
                source_chat_id=int(chat_id), target_chat_id=int(target_chat_id),
                action="moderate", user_id=int(user_id),
                topic_id=getattr(ctx, "link_topic_id", None),
                data_class=str(getattr(ctx, "link_data_class", "") or "text"))
            if not ok_link:
                return _error(link_reason or "link_denied",
                              "Действие в другом чате отклонено связью")
        except Exception:
            return _error("link_unavailable",
                          "Не удалось проверить связь чатов")
    service_id = str(args.get("service_id") or "").strip().lower()
    allowed = set(getattr(_catalog, "NATURAL_PRODUCT_VALUES", ()) or ())
    if service_id not in allowed:
        return _error("invalid_service", "Неизвестная услуга")
    service_action = str(args.get("service_action") or "start").strip().lower()
    if service_action not in (_l1.SERVICE_ACTION_START,
                              _l1.SERVICE_ACTION_CANCEL):
        return _error("invalid_arguments", "Некорректное действие услуги")
    raw_params: dict = {}
    for key in ("description", "duration_seconds", "action",
                "target_username", "target_label", "target_ref",
                "indefinite", "schedule", "match_media",
                "effect_duration_seconds", "relation"):
        value = args.get(key)
        if value not in (None, "", [], {}):
            raw_params[key] = value
    params = _l1.normalize_service_params(raw_params)
    if params is None and service_action != _l1.SERVICE_ACTION_CANCEL:
        if service_id in ("moderation", "task", "personality",
                          "personality_vote", "avatar"):
            # The existing flow can still start from the trusted raw query;
            # without any request text there is nothing legitimate to check out.
            if not str(getattr(ctx, "query", "") or "").strip():
                return _error("invalid_arguments",
                              "Не указаны параметры услуги")
        else:
            return _error("invalid_arguments", "Не указаны параметры услуги")
    plan = _l1.L1Plan(
        action="reply",
        request_kind=_l1.REQUEST_KIND_MANAGED_SERVICE,
        service_id=service_id,
        service_params=params,
        service_action=service_action)
    if getattr(ctx, "bot", None) is None:
        return _error("unavailable", "Оформление услуги недоступно")
    if service_action == _l1.SERVICE_ACTION_CANCEL:
        # The tool path has no pending-checkout binding, so cancel must use
        # the canonical stop seam (ownership + active effect contract), never
        # the start/preview checkout entrypoint.
        try:
            from handlers import shop_service_cancel as _request_handler
        except Exception:
            return _error("unavailable", "Оформление услуги недоступно")
    else:
        try:
            from handlers import shop_panel as _panel_handler
            _request_handler = _panel_handler
        except Exception:
            return _error("unavailable", "Оформление услуги недоступно")
    delivery_chat_id = (int(target_chat_id) if cross_chat else int(chat_id))
    adapter = _ToolMessageAdapter(
        ctx, chat_id=delivery_chat_id if cross_chat else None,
        thread_id=(getattr(ctx, "link_topic_id", None)
                   if cross_chat else getattr(ctx, "forum_topic_id", None)))
    cancel_binding = (
        _checkout_continuation_binding(delivery_chat_id, int(user_id),
                                       adapter)
        if service_action == _l1.SERVICE_ACTION_CANCEL else {})
    try:
        handled = bool(await _request_handler.execute_service_request(
            plan, adapter))
    except Exception as exc:
        logger.warning("[universal] shop request failed | error=%s",
                       type(exc).__name__)
        return _error("service_failed", "Не удалось обработать запрос услуги")
    if not handled:
        return _error("unavailable", "Оформление услуги недоступно")
    if service_action == _l1.SERVICE_ACTION_CANCEL and cancel_binding:
        try:
            from services import action_continuations as _continuations
            db = getattr(getattr(router, "deps", None), "db", None)
            await _continuations.cancel_for_checkout(
                db,
                checkout_id=str(cancel_binding.get("checkout_id") or ""),
                order_intent_id=str(
                    cancel_binding.get("order_intent_id") or ""),
                order_id=str(cancel_binding.get("order_id") or ""),
                reason="checkout_cancelled")
        except Exception:
            logger.warning("[universal] continuation cancel failed",
                           exc_info=True)
    summary = ""
    if service_action != _l1.SERVICE_ACTION_CANCEL:
        try:
            from handlers import shop_panel as _panel_handler
            summary = str(_panel_handler.open_checkout_summary(
                int(delivery_chat_id), int(user_id)) or "")
        except Exception:
            summary = ""
    continuation_id = ""
    remaining_steps = getattr(ctx, "remaining_plan_steps", None) or []
    if service_action != _l1.SERVICE_ACTION_CANCEL and remaining_steps:
        try:
            from services import action_continuations as _continuations
            db = getattr(getattr(router, "deps", None), "db", None)
            binding = _checkout_continuation_binding(
                delivery_chat_id, int(user_id), adapter)
            saved_results = {}
            for step_id, typed in (
                    getattr(ctx, "step_outputs", None) or {}).items():
                if hasattr(typed, "as_dict"):
                    saved_results[str(step_id)] = typed.as_dict()
            if binding.get("checkout_id") \
                    and binding.get("order_intent_id"):
                continuation_id = await _continuations.register_continuation(
                    db, chat_id=int(chat_id), user_id=int(user_id),
                    remaining_steps=remaining_steps,
                    goal_text=str(getattr(ctx, "query", "") or ""),
                    pending_tool="shop_service_request",
                    service_id=service_id,
                    order_id=str(binding.get("order_id") or ""),
                    order_intent_id=str(
                        binding.get("order_intent_id") or ""),
                    checkout_kind=str(binding.get("checkout_kind") or ""),
                    checkout_id=str(binding.get("checkout_id") or ""),
                    checkout_revision=binding.get("checkout_revision"),
                    checkout_chat_id=binding.get("checkout_chat_id"),
                    checkout_action=str(
                        binding.get("checkout_action") or ""),
                    results=saved_results,
                    thread_id=getattr(ctx, "message_thread_id", None),
                    forum_topic_id=getattr(ctx, "forum_topic_id", None),
                    link_id=(str(getattr(ctx, "link_id", "") or "")
                             if cross_chat else ""),
                    link_action=("moderate" if cross_chat else ""),
                    source_chat_id=(int(chat_id) if cross_chat else None),
                    target_chat_id=(int(target_chat_id) if cross_chat else None),
                    data_class=(str(getattr(ctx, "link_data_class", "")
                                    or "text") if cross_chat else ""),
                    link_topic_id=(getattr(ctx, "link_topic_id", None)
                                   if cross_chat else None))
            else:
                logger.info("[universal] continuation skipped: no durable "
                            "checkout binding | chat=%s | user=%s",
                            delivery_chat_id, user_id)
            if continuation_id:
                setattr(ctx, "goal_continuation_pending", True)
        except Exception:
            logger.warning("[universal] continuation register failed",
                           exc_info=True)
    if adapter.last_message_id is not None:
        _set_delivery_receipt(ctx, chat_id, adapter.last_message_id,
                              "shop_service_request")
        try:
            ref = _ar.MessageRef(
                ref_id=f"tg:{chat_id}:{adapter.last_message_id}",
                chat_scope=chat_id, origin="telegram",
                producer="shop_service_request")
            _publish(ctx, "shop_service_request", messages=(ref,),
                     text=summary)
        except Exception:
            pass
    elif summary:
        _publish(ctx, "shop_service_request", text=summary)
    return _json({
        "status": "handled",
        "service_id": service_id,
        "service_action": service_action,
        "message_id": adapter.last_message_id,
        "checkout_summary": summary,
        "effects_applied": False,
        "awaiting_confirmation": bool(continuation_id),
        "continuation_id": continuation_id or None,
    })


# ── participants / aliases ──────────────────────────────────────────────────

async def _alias_map(ctx, router) -> tuple[dict[str, str], bool]:
    chat_id = _chat_id(ctx)
    aliases = getattr(getattr(router, "deps", None), "aliases", None)
    if chat_id is not None:
        try:
            from services import summary_aliases
            resolver = await summary_aliases.build_alias_resolver(chat_id)
            return dict(getattr(resolver, "aliases", {}) or {}), True
        except Exception:
            pass
    if aliases is not None:
        mapping = getattr(aliases, "_aliases", None)
        if isinstance(mapping, dict):
            return dict(mapping), True
    return {}, False


def _candidate_dict(cand, alias_map: dict[str, str]) -> dict:
    uid = getattr(cand, "user_id", None)
    aliases = list(getattr(cand, "aliases", ()) or ())
    if uid is not None:
        alias = alias_map.get(str(uid))
        if alias and alias not in aliases:
            aliases.append(alias)
    out = {
        "ref": str(getattr(cand, "ref", "") or ""),
        "user_id": int(uid) if uid is not None else None,
        "name": str(getattr(cand, "name", "") or ""),
        "username": str(getattr(cand, "username", "") or ""),
        "aliases": aliases,
        "is_bot": bool(getattr(cand, "is_bot", False)),
        "membership_status": str(getattr(cand, "membership_status", "") or ""),
        "sources": list(getattr(cand, "sources", ()) or ()),
    }
    message_id = getattr(cand, "message_id", None)
    if message_id is not None:
        out["message_id"] = int(message_id)
    return out


async def resolve_participants(router, arguments: dict, ctx) -> str:
    from services import addressee_resolution as addrs
    from services import participant_directory as pd

    args = arguments if isinstance(arguments, dict) else {}
    chat_id = _chat_id(ctx)
    if chat_id is None:
        return _error("no_chat", "Не определён текущий чат")
    db = getattr(getattr(router, "deps", None), "db", None)
    alias_map, aliases_ok = await _alias_map(ctx, router)
    try:
        known = await addrs.known_participants(chat_id, db=db)
    except Exception:
        known = ()
    try:
        roster = await addrs.build_roster(
            chat_id=chat_id, db=db, bot=getattr(ctx, "bot", None),
            aliases=alias_map, text=str(args.get("query") or ""),
            full_identity=True)
    except Exception:
        roster = addrs.AddresseeRoster(
            identity_complete=False, identity_reason="roster_unavailable")
    merged: dict[int, Any] = {}
    for cand in list(known) + list(roster.candidates):
        uid = getattr(cand, "user_id", None)
        if uid is None:
            continue
        prev = merged.get(int(uid))
        if prev is None:
            merged[int(uid)] = cand
        else:
            # Merge identity attributes from both real sources.
            names = [prev.name, cand.name]
            usernames = [prev.username, cand.username]
            aliases = list(dict.fromkeys(list(prev.aliases or ())
                                         + list(cand.aliases or ())))
            sources = list(dict.fromkeys(list(prev.sources or ())
                                         + list(cand.sources or ())))
            membership = prev.membership_status or cand.membership_status
            merged[int(uid)] = addrs.AddresseeCandidate(
                ref=prev.ref or cand.ref, user_id=int(uid),
                name=next((n for n in names if n), ""),
                username=next((u for u in usernames if u), ""),
                is_bot=bool(prev.is_bot or cand.is_bot), aliases=tuple(aliases),
                sources=tuple(sources), membership_status=membership)

    query = str(args.get("query") or "").strip()
    raw_uid = args.get("user_id")
    uid_value = None
    if raw_uid not in (None, ""):
        if isinstance(raw_uid, bool):
            return _error("invalid_user_id", "Некорректный user_id")
        try:
            uid_value = int(raw_uid)
        except (TypeError, ValueError):
            return _error("invalid_user_id", "Некорректный user_id")
        if uid_value <= 0:
            return _error("invalid_user_id", "Некорректный user_id")
    if uid_value is None and query:
        stripped = query.lstrip("@")
        if stripped.isdigit() and not query.startswith("@"):
            uid_value = int(stripped)
    if uid_value is not None:
        cand = merged.get(uid_value)
        if cand is not None:
            return _json({"status": "resolved",
                          "candidate": _candidate_dict(cand, alias_map)})
        try:
            result = await pd.resolve_explicit(
                str(uid_value), "user_id", chat_id=chat_id, db=db,
                bot=getattr(ctx, "bot", None))
        except Exception:
            result = pd.ResolutionResult(pd.SOURCE_UNAVAILABLE)
        if result.status == pd.RESOLVED and result.match is not None:
            match = result.match
            return _json({
                "status": "resolved",
                "candidate": {
                    "ref": f"u{match.user_id}", "user_id": int(match.user_id),
                    "name": match.name, "username": match.username,
                    "aliases": ([alias_map[str(match.user_id)]]
                                if str(match.user_id) in alias_map else []),
                    "is_bot": bool(match.is_bot),
                    "membership_status": match.membership_status,
                    "sources": [match.source or "реестр"],
                },
                "actual_username": result.actual_username,
            })
        return _json({"status": result.status,
                      "actual_username": result.actual_username,
                      "reason": result.reason})

    if query:
        token = query.lstrip("@")
        explicit_handle = query.startswith("@")
        needle = token.casefold()
        identity_complete = bool(
            getattr(roster, "identity_complete", False))
        identity_reason = str(
            getattr(roster, "identity_reason", "") or
            ("" if identity_complete else "incomplete_directory"))
        exact_alias_uid: list[int] = []
        if not explicit_handle:
            for uid_key, alias in alias_map.items():
                if str(alias or "").strip().casefold() == needle:
                    try:
                        exact_alias_uid.append(int(uid_key))
                    except (TypeError, ValueError):
                        pass
        exact_matches: list[Any] = []
        for uid, cand in merged.items():
            if explicit_handle:
                # A formal @handle matches only the exact account username;
                # never a display name/alias that happens to resemble it.
                keys = {str(cand.username or "").casefold()}
            else:
                keys = {str(cand.name or "").casefold(),
                        str(cand.username or "").casefold(),
                        str(alias_map.get(str(uid)) or "").casefold()}
                keys.update(a.casefold() for a in (cand.aliases or ()))
            keys.discard("")
            if needle in keys:
                exact_matches.append(cand)
        if not explicit_handle:
            for uid in exact_alias_uid:
                cand = merged.get(uid)
                if cand is not None and cand not in exact_matches:
                    exact_matches.append(cand)
        # Resolve every real roster identity matching the typed query in any
        # ordinary name/case/alias form; one model choice cannot override a
        # collision.  Directory lookup below still covers known people outside
        # the roster sample.  An explicit @handle never uses name matching.
        form_matches: list[Any] = []
        if not explicit_handle:
            for cand in merged.values():
                if addrs.candidate_matches_mention(cand, query):
                    form_matches.append(cand)
        kind = ("username" if (explicit_handle
                               or pd.USERNAME_RE.match(token)) else "name")
        try:
            result = await pd.resolve_explicit(
                token, kind, chat_id=chat_id, db=db,
                bot=getattr(ctx, "bot", None),
                strict_username=bool(explicit_handle))
        except Exception:
            result = pd.ResolutionResult(pd.SOURCE_UNAVAILABLE)

        def _result_candidate_dict(match) -> dict:
            return {
                "ref": f"u{match.user_id}", "user_id": int(match.user_id),
                "name": match.name, "username": match.username,
                "aliases": ([alias_map[str(match.user_id)]]
                            if str(match.user_id) in alias_map else []),
                "is_bot": bool(match.is_bot),
                "membership_status": match.membership_status,
                "sources": [match.source or "реестр"],
            }

        def _incomplete_response(candidates: list) -> str:
            return _json({
                "status": "ambiguous",
                "candidates": [
                    dict(c) if isinstance(c, Mapping)
                    else _candidate_dict(c, alias_map)
                    for c in candidates],
                "actual_username": result.actual_username,
                "reason": "identity_incomplete",
                "identity_complete": False,
                "identity_reason": identity_reason,
                "hint": ("Список участников неполный: уточни через @username, "
                         "ответ на сообщение участника или проверенный "
                         "Telegram ID."),
            })

        if result.status == pd.AMBIGUOUS and result.matches:
            by_uid = {int(c.user_id): c for c in exact_matches
                      if getattr(c, "user_id", None) is not None}
            by_uid.update({int(c.user_id): c for c in form_matches
                           if getattr(c, "user_id", None) is not None})
            for match in result.matches:
                by_uid.setdefault(int(match.user_id), match)
            return _json({
                "status": "ambiguous",
                "candidates": [_candidate_dict(c, alias_map)
                               for c in by_uid.values()],
                "actual_username": result.actual_username,
                "reason": "multiple_identities",
                "identity_complete": identity_complete,
            })
        if explicit_handle:
            # Formal account key: only a strict source-chat resolution may
            # succeed; an unknown/source-failed handle is never substituted.
            if result.status == pd.RESOLVED and result.match is not None:
                return _json({
                    "status": "resolved",
                    "candidate": _result_candidate_dict(result.match),
                    "actual_username": result.actual_username,
                })
            if (result.status in (pd.UNKNOWN_USER, pd.SOURCE_UNAVAILABLE)
                    and identity_complete and len(exact_matches) == 1):
                # Full verified source-chat roster contains this exact
                # username; never a display-name/alias substitution.
                return _json({
                    "status": "resolved",
                    "candidate": _candidate_dict(exact_matches[0], alias_map),
                    "actual_username": result.actual_username,
                    "source": "chat_directory_exact",
                })
            return _json({
                "status": result.status,
                "actual_username": result.actual_username,
                "reason": result.reason,
                "identity_complete": identity_complete,
            })
        all_matches: dict[int, Any] = {}
        for cand in list(exact_matches) + list(form_matches):
            uid = getattr(cand, "user_id", None)
            if uid is not None:
                all_matches[int(uid)] = cand
        if len(all_matches) > 1:
            return _json({
                "status": "ambiguous",
                "candidates": [_candidate_dict(c, alias_map)
                               for c in all_matches.values()],
                "actual_username": result.actual_username,
                "reason": "multiple_identities",
                "identity_complete": identity_complete,
            })
        if result.status == pd.RESOLVED and result.match is not None:
            match = result.match
            candidate = _result_candidate_dict(match)
            if not identity_complete:
                candidates = list(all_matches.values())
                if not candidates:
                    candidates = [candidate]
                return _incomplete_response(candidates)
            return _json({"status": "resolved", "candidate": candidate,
                          "actual_username": result.actual_username})
        if result.status == pd.AMBIGUOUS or len(exact_matches) > 1:
            return _json({
                "status": "ambiguous",
                "candidates": [_candidate_dict(c, alias_map)
                               for c in exact_matches],
                "actual_username": result.actual_username,
                "reason": "multiple_identities",
                "identity_complete": identity_complete,
            })
        if len(exact_matches) == 1 and result.status in (
                pd.UNKNOWN_USER, pd.SOURCE_UNAVAILABLE):
            if not identity_complete:
                return _incomplete_response(exact_matches)
            # Exact unique match from the chat-scoped directory/alias data.
            return _json({
                "status": "resolved",
                "candidate": _candidate_dict(exact_matches[0], alias_map),
                "source": "chat_directory_exact",
            })
        if not identity_complete and (exact_matches or form_matches):
            return _incomplete_response(list(all_matches.values()))
        return _json({"status": result.status,
                      "actual_username": result.actual_username,
                      "reason": result.reason,
                      "identity_complete": identity_complete})

    participants = [_candidate_dict(c, alias_map)
                    for c in sorted(merged.values(),
                                    key=lambda c: int(c.user_id or 0))]
    if not participants and db is None and not aliases_ok:
        return _json({"status": "unavailable",
                      "reason": "directory_unavailable",
                      "participants": []})
    return _json({"status": "ok",
                  "participants": participants,
                  "count": len(participants),
                  "aliases_available": bool(aliases_ok)})


# ── parameters / configuration ──────────────────────────────────────────────

class _ConfigError(Exception):
    def __init__(self, reason: str, status: str = "error") -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status


def _catalog_default(spec) -> Any:
    try:
        from config.settings import settings
        from services import module_registry as mr
        if spec.pg_key in mr.PRODUCT_DEFAULTS:
            return mr.PRODUCT_DEFAULTS[spec.pg_key]
        if spec.settings_field:
            return getattr(settings, spec.settings_field, None)
    except Exception:
        pass
    return None


async def _actor_access(ctx, chat_id: int | None, *, strict: bool = True):
    from services import hot_config as hot
    from services import roles as roles_srv
    from services.access_errors import AccessStorageUnavailable

    try:
        actor_id = int(getattr(ctx, "user_id", None))
    except (TypeError, ValueError):
        actor_id = None
    if not actor_id:
        raise _ConfigError("actor_required", "denied")
    cache = hot.get_config_cache()
    if cache is None:
        raise _ConfigError("config_unavailable", "unavailable")
    try:
        actor = await roles_srv.access_for(
            actor_id, chat_id, cache=cache, strict=strict)
    except AccessStorageUnavailable:
        raise _ConfigError("access_unavailable", "unavailable")
    except Exception:
        raise _ConfigError("access_unavailable", "unavailable")
    return actor_id, actor, cache


def _value_matches_type(spec_type: str, value) -> bool:
    """Strict canonical type check after ``normalize_value`` (server-side)."""
    if spec_type == "bool":
        return isinstance(value, bool)
    if spec_type == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if spec_type == "float":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if spec_type == "str":
        return isinstance(value, str)
    if spec_type == "json":
        return isinstance(value, (dict, list, int, float, str, bool)) \
            or value is None
    return True


def _validate_value(spec, value) -> Any:
    from services import param_catalog as pc
    inherit = value is None
    if inherit:
        return None
    try:
        normalized = pc.normalize_value(spec.pg_key, value)
    except Exception:
        raise _ConfigError("invalid_value")
    if not _value_matches_type(spec.type, normalized):
        raise _ConfigError("invalid_value")
    rule_error = pc.validate_value_rule(spec.pg_key, normalized)
    if rule_error:
        raise _ConfigError("invalid_value")
    if spec.widget == "select" and spec.select_options \
            and normalized not in spec.select_options:
        raise _ConfigError("invalid_option")
    if spec.type == "str" and spec.category == pc.CATEGORY_CONTENT \
            and not str(normalized or "").strip():
        raise _ConfigError("invalid_value")
    return normalized


def _check_writable_spec(spec) -> None:
    from services import param_catalog as pc
    if spec is None or spec.category is None:
        raise _ConfigError("unknown_key")
    if spec.hidden:
        raise _ConfigError("forbidden_key", "denied")
    if spec.category == pc.CATEGORY_KEYS or spec.is_secret_value:
        raise _ConfigError("forbidden_secret", "denied")
    if spec.category == pc.CATEGORY_PROMPTS or spec.is_protected:
        raise _ConfigError("forbidden_key", "denied")
    # SHOP-UNIVERSAL-SCOPE-01: explicit safety metadata on the canonical
    # parameter declaration (owner rights, prices, voting/auction rules,
    # security-critical settings) is never writable through any task.
    if str(getattr(spec, "task_delegation", "") or "") \
            == pc.TASK_DELEGATION_FORBIDDEN:
        raise _ConfigError("forbidden_key", "denied")


async def _resolve_temporal_request(ctx, args: Mapping, *, now_ts=None):
    """Resolve temporary arguments including structured local calendar ends.

    Model supplies meaning (weekday/date/day_offset + local time/boundary),
    never UTC arithmetic; chat_clock resolves the exact instant in the chat
    timezone. Returns (temporal, condition_raw, condition_requested).
    """
    from services import chat_clock
    from services import param_overrides as po
    condition_requested = po.condition_requested(args)
    local_end_requested = po.local_end_requested(args)
    if not (po.temporal_requested(args) or condition_requested
            or local_end_requested):
        return None, "", False
    condition_raw = args.get("ends_when")
    if condition_requested:
        po.normalize_condition(condition_raw)
    temporal_args = args
    if local_end_requested:
        if args.get("expires_at") not in (None, "") or                 args.get("duration_seconds") not in (None, ""):
            raise po.ParamOverrideError("conflicting_expiry")
        spec = po.normalize_local_end_spec(args.get("ends_at_local"))
        chat_id = _chat_id(ctx)
        if chat_id is None:
            raise _ConfigError("no_chat")
        moment = int(now_ts if now_ts is not None else time.time())
        try:
            resolved_end = await chat_clock.resolve_local_end_timestamp(
                chat_id, spec, now=moment)
        except (TypeError, ValueError):
            raise po.ParamOverrideError("invalid_schedule")
        temporal_args = dict(args)
        temporal_args.pop("ends_at_local", None)
        temporal_args["expires_at"] = int(resolved_end)
    temporal = po.resolve_temporal(
        temporal_args, now=time.time(),
        allow_condition=condition_requested)
    if temporal is None and condition_requested:
        now = int(time.time())
        temporal = (now, None)
    return temporal, condition_raw, condition_requested


async def _base_value_for_restore(chat_id, domain: str, key: str,
                                  module_id: str = ""):
    """Effective base value (ignoring temporary overlay) for human copy."""
    from services import chat_params
    from services import param_catalog as pc
    from services import param_overrides as po
    if domain == po.DOMAIN_GATE:
        from services import feature_gates as fg
        try:
            root = await chat_params.get_all_chat_params(chat_id)
            root = dict(root or {})
            overrides = dict(root.get("overrides") or {})
            overrides.pop(po.OVERLAY_KEY, None)
            root["overrides"] = overrides
            snap = await fg.gate_state(chat_id, key, root=root)
            if snap is not None:
                return bool(snap.effective_runtime)
        except Exception:
            pass
        try:
            return bool(await fg.gates_enabled(chat_id, key))
        except Exception:
            return False
    spec = pc.get_by_pg_key(key)
    default = _catalog_default(spec) if spec is not None else None
    try:
        return await chat_params.get_chat_param_base(
            int(chat_id), key, default=default)
    except Exception:
        return default


_RESTORE_UNSET = object()


async def _current_effective_value(chat_id, domain: str, key: str,
                                   module_id: str = ""):
    """Current canonical effective value (including active holders)."""
    from services import chat_params
    from services import feature_gates as fg
    from services import param_catalog as pc
    from services import param_overrides as po
    if chat_id is None:
        return None
    if domain == po.DOMAIN_GATE:
        try:
            return bool(await fg.gates_enabled(int(chat_id), key))
        except Exception:
            return None
    spec = pc.get_by_pg_key(key)
    default = _catalog_default(spec) if spec is not None else None
    try:
        return await chat_params.get_chat_param(int(chat_id), key,
                                                default=default)
    except Exception:
        return default


async def _temporary_restore_state(chat_id, domain: str, key: str,
                                   module_id: str, *, exclude_id: str,
                                   expires_ts: int | None,
                                   has_condition: bool
                                   ) -> tuple[Any, bool]:
    """Effective state immediately after this temporary change ends.

    Returns ``(value, uncertain)``.  Other holders that remain active at the
    end instant are evaluated through the canonical resolver (newest holder
    wins); if another holder is condition-bound or its lifetime relative to a
    condition-completion is unknowable, the result is marked uncertain so the
    human confirmation never promises a false final state.
    """
    from services import chat_params
    from services import feature_gates as fg
    from services import param_catalog as pc
    from services import param_overrides as po

    base_value = await _base_value_for_restore(
        chat_id, domain, key, module_id)
    if chat_id is None:
        return base_value, False
    try:
        root = await chat_params.get_all_chat_params(int(chat_id))
    except Exception:
        return base_value, False
    if not isinstance(root, Mapping):
        return base_value, False
    now_ts = float(time.time())
    try:
        holders = po.holders_for(root, key, domain=domain)
    except Exception:
        holders = []
    target_id = str(exclude_id or "")
    others = [
        holder for holder in holders
        if str(holder.get("holder_id") or holder.get("directive_id") or "")
        != target_id
    ]

    def _holder_future_live(holder: Mapping) -> bool:
        raw_exp = holder.get("expires_at")
        if raw_exp is None:
            return isinstance(holder.get("condition"), Mapping)
        try:
            return float(raw_exp) > now_ts
        except (TypeError, ValueError):
            return False

    if has_condition or expires_ts is None:
        # Completion time is event-driven; any other holder that is live now
        # or scheduled/live in the future makes the final state unknowable.
        if any(_holder_future_live(holder) for holder in others):
            return None, True
        return base_value, False

    at = int(expires_ts)
    active_at_end = [
        holder for holder in others
        if po.holder_valid_at(holder, at)
    ]
    if not active_at_end:
        return base_value, False
    # Select the effective remaining holder at the moment this change ends,
    # preserving canonical priority (newest activation wins).
    root_other = copy.deepcopy(dict(root)) if isinstance(root, dict) \
        else dict(root)
    overrides_other = dict(root_other.get("overrides") or {})
    doc_other = po.compose_document(active_at_end)
    if doc_other is None:
        overrides_other.pop(po.OVERLAY_KEY, None)
    else:
        overrides_other[po.OVERLAY_KEY] = doc_other
    root_other["overrides"] = overrides_other
    chosen = po.active_holder(root_other, key, domain=domain, now=at)
    if chosen is None:
        return base_value, False
    if isinstance(chosen.get("condition"), Mapping):
        # A condition may complete before/after the current change ends.
        return None, True
    exp = chosen.get("expires_at")
    try:
        if float(exp) <= now_ts:
            return base_value, False
    except (TypeError, ValueError):
        return None, True
    # Evaluate the chosen remaining holder through the canonical resolver
    # without relying on wall-clock future semantics: starts_at=0, same
    # priority metadata and expiry already known to be > now.
    winner = copy.deepcopy(dict(chosen))
    winner["starts_at"] = 0
    root_after = copy.deepcopy(dict(root)) if isinstance(root, dict) \
        else dict(root)
    overrides_after = dict(root_after.get("overrides") or {})
    doc_after = po.compose_document([winner])
    overrides_after[po.OVERLAY_KEY] = doc_after
    root_after["overrides"] = overrides_after
    if domain == po.DOMAIN_GATE:
        try:
            snap = await fg.gate_state(
                int(chat_id), key, root=root_after)
            if snap is not None:
                return bool(snap.effective_runtime), False
        except Exception:
            pass
        return bool(winner.get("value")), False
    spec = pc.get_by_pg_key(key)
    default = _catalog_default(spec) if spec is not None else None
    try:
        return chat_params._resolve_from_root(
            root_after, key, default), False
    except Exception:
        return base_value, False


def _value_human(value, *, feminine: bool = True) -> str:
    from services import obligations_admin
    return obligations_admin.value_state_word(value, feminine=feminine)


async def _confirmation_payload(*, ctx, domain: str, key: str,
                                module_id: str, value, scope: str,
                                temporary: bool,
                                previous_value=None,
                                restore_value=_RESTORE_UNSET,
                                restore_uncertain: bool = False,
                                start_ts: int | None = None,
                                expires_ts: int | None = None,
                                condition: Mapping | None = None,
                                condition_label: str = "",
                                scheduled: bool = False) -> dict:
    """Authoritative human-facing facts for a parameter/module change.

    Raw keys, directive/obligation ids and Unix timestamps stay out of this
    model-visible confirmation. Dates are formatted in chat-local time with
    weekday by the single ChatClock chain.
    """
    from services import chat_clock
    from services import obligations_admin as oa
    chat_id = _chat_id(ctx)
    domain_key = str(key or "")
    title = oa.parameter_title(
        domain_key if domain != "gate" else "", module_id) or "Настройка"
    target_label = f"настройка «{title}»"
    scope_label = "в этом чате" if scope == "chat" else "для всего бота"
    has_condition = isinstance(condition, Mapping) and bool(condition)
    action_word = (_value_human(value, feminine=True)
                   if value is not None else "сброшена на общее значение")
    change_label = f"{action_word} {scope_label}"
    start_label = ""
    if start_ts is not None and chat_id is not None:
        start_label = await chat_clock.local_timestamp_label(chat_id, start_ts)
    ends_label = ""
    if expires_ts is not None and chat_id is not None:
        ends_label = await chat_clock.local_timestamp_label(
            chat_id, expires_ts)
    duration = None
    if start_ts is not None and expires_ts is not None:
        duration = max(0, int(expires_ts) - int(start_ts))
    duration_label = oa.duration_words(duration) if duration else ""
    if has_condition and ends_label:
        end_label = f"до выполнения условия или до {ends_label}"
    elif has_condition:
        end_label = "до выполнения условия"
    elif ends_label:
        end_label = f"до {ends_label}"
    else:
        end_label = ""
    recurrence_label = ("по условию" if has_condition
                        else ("однократно" if expires_ts is not None else ""))
    cond_label = (condition_label or
                  oa.condition_label(condition) if has_condition else "")
    if temporary:
        if has_condition and ends_label:
            restore_when = "после выполнения условия или по истечении срока"
        elif has_condition:
            restore_when = "после выполнения условия"
        else:
            restore_when = "после окончания срока"
        after_value = (previous_value if restore_value is _RESTORE_UNSET
                       else restore_value)
        if restore_uncertain:
            restore_label = (
                f"{restore_when} действие этого временного изменения "
                "прекратится.")
        elif isinstance(after_value, bool) and isinstance(value, bool):
            if after_value is value:
                state_word = ("останется включена" if after_value
                              else "останется выключена")
                restore_label = f"{restore_when} настройка {state_word}."
            else:
                restore_verb = ("снова включится" if after_value
                                else "снова выключится")
                restore_label = f"{restore_when} настройка {restore_verb}."
        else:
            restore_label = (
                f"{restore_when} действие этого временного изменения "
                "прекратится.")
        term = ""
        if has_condition and cond_label:
            term = f" {cond_label}"
        elif has_condition:
            term = " до выполнения условия"
        if ends_label:
            term += (" или до " if has_condition else " до ") + ends_label
        start_part = (f", начиная с {start_label}"
                      if scheduled and start_label else "")
        message = (f"Готово: {target_label} {action_word} {scope_label}"
                   f"{term}{start_part}.")
        if duration_label:
            message += f" Срок: {duration_label}."
        message += " " + restore_label
    else:
        restore_label = ""
        message = f"Готово: {target_label} {change_label}."
    return {
        "target_title": title,
        "target_label": target_label,
        "scope_label": scope_label,
        "change_label": change_label,
        "new_value_label": action_word,
        "previous_value_label": ("" if previous_value is None
                                 else _value_human(previous_value,
                                                   feminine=True)),
        "temporary": bool(temporary),
        "starts_at_label": start_label,
        "ends_at_label": ends_label,
        "end_label": end_label,
        "duration_label": duration_label,
        "recurrence_label": recurrence_label,
        "condition_label": cond_label,
        "restore_label": restore_label,
        "human_message": message,
    }


async def _prepare_parameter_write(ctx, key: str, value, scope: str, *,
                                   allow_inherit: bool = True) -> dict:
    """Authoritative validation/authorization for one parameter write.

    Shared by the permanent writer, the temporary-override creator and the
    durable directive step executor, so all entrypoints enforce the exact
    same canonical catalog/type/value/scope/task-scope/ACL contract.
    """
    from services import access as access_srv
    from services import chat_params
    from services import param_catalog as pc
    from services import task_scope

    spec = pc.get_by_pg_key(key)
    _check_writable_spec(spec)
    inherit = value is None
    if inherit and scope == "global":
        raise _ConfigError("inherit_not_supported")
    if inherit and not allow_inherit:
        raise _ConfigError("inherit_not_supported")
    normalized = _validate_value(spec, value)
    chat_id = _chat_id(ctx) if scope == "chat" else None
    if scope == "chat" and chat_id is None:
        raise _ConfigError("no_chat")
    if scope == "chat" and not spec.per_chat:
        raise _ConfigError("not_per_chat")
    # SHOP-UNIVERSAL-SCOPE-01: execution-time delegated scope for task
    # execution.  Direct chat/admin calls carry no server marker and keep the
    # existing canonical ACL path unchanged.
    exec_ctx, scope_res = await task_scope.execution_scope(ctx)
    scope_decision = None
    if exec_ctx is not None:
        if exec_ctx.invalid_reason:
            raise _ConfigError(exec_ctx.invalid_reason, "denied")
        if scope_res is None or not scope_res.available:
            raise _ConfigError(
                (scope_res.error if scope_res is not None else "")
                or "scope_unavailable", "denied")
        scope_decision = scope_res.param_decision(
            spec, "write", target_scope=scope)
        if not scope_decision.allowed:
            raise _ConfigError(scope_decision.reason_code or "task_scope_denied",
                               "denied")
    actor_id, actor, cache = await _actor_access(
        ctx, chat_id, strict=(exec_ctx is None))
    root = {}
    if scope == "global":
        if not getattr(actor, "is_global_admin", False):
            raise _ConfigError("permission_denied", "denied")
        return {
            "spec": spec, "normalized": normalized, "inherit": inherit,
            "chat_id": chat_id, "scope": scope, "actor_id": actor_id,
            "actor": actor, "cache": cache, "exec_ctx": exec_ctx,
            "scope_decision": scope_decision, "scope_res": scope_res,
            "root": root, "pg": getattr(cache, "pg", None),
        }
    pg = getattr(cache, "pg", None)
    try:
        db_overrides = await access_srv.db_override_map(pg) if pg else {}
    except Exception:
        db_overrides = {}
    root = await chat_params.get_all_chat_params(chat_id, pg=pg)
    matrix = access_srv.chat_param_matrix(spec.pg_key, db_overrides, root)
    if not access_srv.can_edit_param(actor, matrix):
        delegated_ok = (
            exec_ctx is not None
            and scope == "chat"
            and scope_decision is not None and scope_decision.allowed
            and chat_id is not None and exec_ctx.chat_id is not None
            and int(chat_id) == int(exec_ctx.chat_id)
            and actor_id is not None
            and int(actor_id) == int(exec_ctx.owner_user_id or 0)
            and bool(spec.per_chat) and not bool(spec.global_only)
            and task_scope.param_writable(spec)
            and not task_scope._param_hard_reason(spec, "write")
        )
        if not delegated_ok:
            raise _ConfigError("permission_denied", "denied")
    return {
        "spec": spec, "normalized": normalized, "inherit": inherit,
        "chat_id": chat_id, "scope": scope, "actor_id": actor_id,
        "actor": actor, "cache": cache, "exec_ctx": exec_ctx,
        "scope_decision": scope_decision, "scope_res": scope_res,
        "root": root, "pg": pg, "db_overrides": db_overrides,
    }


async def _write_parameter_core(ctx, key: str, value,
                                scope: str) -> dict:
    from services import chat_params
    from services import hot_config as hot
    from services import param_overrides as po

    prepared = await _prepare_parameter_write(
        ctx, key, value, scope, allow_inherit=True)
    spec = prepared["spec"]
    normalized = prepared["normalized"]
    inherit = prepared["inherit"]
    chat_id = prepared["chat_id"]
    actor_id = prepared["actor_id"]
    cache = prepared["cache"]
    pg = prepared["pg"]
    if scope == "global":
        pg_key = spec.pg_key
        try:
            previous = hot.get(pg_key, None)
        except Exception:
            previous = None
        try:
            await cache.set(pg_key, normalized, spec.category)
        except Exception as exc:
            logger.warning("[universal] global parameter write failed | "
                           "key=%s | error=%s", pg_key, type(exc).__name__)
            raise _ConfigError("write_failed", "unavailable") from exc
        try:
            effective = hot.get(pg_key, None)
        except Exception:
            effective = None
        if effective != normalized:
            raise _ConfigError("write_unverified")
        confirmation = await _confirmation_payload(
            ctx=ctx, domain=po.DOMAIN_OVERRIDE, key=pg_key,
            module_id="", value=normalized, scope="global",
            temporary=False, previous_value=previous)
        return {"status": "success", "confirmation": confirmation}
    root = prepared["root"]
    old_overrides = dict(root.get("overrides") or {})
    new_overrides = dict(old_overrides)
    previous = old_overrides.get(spec.pg_key)
    try:
        previous_value = await chat_params.get_chat_param(
            chat_id, spec.pg_key, default=_catalog_default(spec))
    except Exception:
        previous_value = previous
    if inherit:
        new_overrides.pop(spec.pg_key, None)
    else:
        new_overrides[spec.pg_key] = normalized
    meta = dict(root.get("meta") or {})
    meta["updated_by"] = actor_id
    try:
        new_root = await chat_params.set_chat_params(
            chat_id, {"overrides": new_overrides, "meta": meta},
            changed_by=actor_id, pg=pg, ensure_profile=True,
            dm=chat_params.is_dm_scope(chat_id),
            removed={spec.pg_key} if inherit else frozenset(),
            explicit_keys={spec.pg_key})
    except Exception as exc:
        logger.warning("[universal] chat parameter write failed | key=%s | "
                       "error=%s", spec.pg_key, type(exc).__name__)
        raise _ConfigError("write_failed", "unavailable") from exc
    stored_overrides = dict((new_root or {}).get("overrides") or {})
    if inherit:
        if spec.pg_key in stored_overrides:
            raise _ConfigError("write_unverified")
        _value_out, _source = await chat_params.get_chat_param_sourced(
            chat_id, spec.pg_key, default=_catalog_default(spec))
        confirmation = await _confirmation_payload(
            ctx=ctx, domain=po.DOMAIN_OVERRIDE, key=spec.pg_key,
            module_id="", value=None, scope="chat", temporary=False,
            previous_value=previous_value)
        return {"status": "success", "confirmation": confirmation}
    if stored_overrides.get(spec.pg_key) != normalized:
        raise _ConfigError("write_unverified")
    confirmation = await _confirmation_payload(
        ctx=ctx, domain=po.DOMAIN_OVERRIDE, key=spec.pg_key,
        module_id="", value=normalized, scope="chat", temporary=False,
        previous_value=previous_value)
    return {"status": "success", "confirmation": confirmation}


# ── temporary parameter/module overrides (SHOP-UNIVERSAL-PARAMS-01) ─────────

def _trusted_user_id(ctx) -> int | None:
    try:
        uid = int(getattr(ctx, "user_id", None))
    except (TypeError, ValueError):
        return None
    return uid if uid > 0 else None


def _directive_probe(directive_ctx):
    """Build the same trusted ToolContext the directive runner uses."""
    from services.tool_router import ToolContext
    from services import task_scope
    probe = ToolContext(
        getattr(directive_ctx, "chat_id", None),
        str(getattr(directive_ctx, "source_text", "") or ""),
        user_id=getattr(directive_ctx, "owner_user_id", None),
        authorization_ref=(str(getattr(directive_ctx, "grant_id", "") or "")
                           or None))
    task_scope.attach_directive_context(probe, directive_ctx)
    return probe


async def _prepare_gate_module_write(ctx, module_id: str, state_req: str
                                     ) -> dict:
    """Validate/authorize a chat gate-module write via canonical contracts."""
    from services import feature_gates as fg
    from services import module_registry as mr
    from services import task_scope

    spec = mr.MODULE_REGISTRY.get(module_id)
    if spec is None:
        raise _ConfigError("unknown_module", "error")
    if spec.visibility == "hidden" \
            or spec.classification in ("infrastructure", "maintenance"):
        raise _ConfigError("forbidden_module", "error")
    if state_req not in ("on", "off"):
        raise _ConfigError("inherit_not_supported", "error")
    if not (spec.gate_feature and spec.gate_feature in fg.ALL_GATED_FEATURES):
        raise _ConfigError("unsupported_module", "error")
    chat_id = _chat_id(ctx)
    if chat_id is None:
        raise _ConfigError("no_chat", "error")
    exec_ctx, scope_res = await task_scope.execution_scope(ctx)
    module_scope = None
    if exec_ctx is not None:
        if exec_ctx.invalid_reason:
            raise _ConfigError(exec_ctx.invalid_reason, "denied")
        if scope_res is None or not scope_res.available:
            raise _ConfigError(
                (scope_res.error if scope_res is not None else "")
                or "scope_unavailable", "denied")
        module_scope = scope_res.module_decision(spec, "write")
        if not module_scope.allowed:
            raise _ConfigError(module_scope.reason_code or "task_scope_denied",
                               "denied")
    actor_id, actor, cache = await _actor_access(
        ctx, chat_id, strict=(exec_ctx is None))
    try:
        _can_read, can_edit = fg.gate_authorization(
            actor, spec.gate_feature, chat_id)
    except Exception:
        _can_read, can_edit = None, None
    delegated_ok = (
        exec_ctx is not None
        and module_scope is not None and module_scope.allowed
        and not str(spec.gate_feature).startswith("permsoc")
        and not task_scope._module_hard_reason(spec, "write")
        and actor_id is not None and exec_ctx.chat_id is not None
        and int(chat_id) == int(exec_ctx.chat_id)
        and int(actor_id) == int(exec_ctx.owner_user_id or 0)
    )
    if not can_edit and not delegated_ok:
        raise _ConfigError("permission_denied", "denied")
    return {
        "spec": spec, "feature": spec.gate_feature,
        "value": bool(state_req == "on"), "state": state_req,
        "chat_id": chat_id, "actor_id": actor_id, "actor": actor,
        "cache": cache, "exec_ctx": exec_ctx, "module_scope": module_scope,
        "scope_res": scope_res,
    }


async def _find_owned_parameter_directive(db, ref: str, *, owner_id: int,
                                          chat_id: int):
    from services import managed_directives as md
    ref = str(ref or "").strip()
    if not ref:
        return None
    directive = await md.get_directive(db, ref)
    if directive is None:
        finder = getattr(md, "get_directive_by_obligation_id", None)
        if callable(finder):
            directive = await finder(db, ref)
    if directive is None:
        return None
    if directive.owner_user_id != int(owner_id) \
            or directive.chat_id != int(chat_id):
        raise _ConfigError("permission_denied", "denied")
    if directive.source_kind not in (md.SOURCE_FREE, md.SOURCE_SHOP_ORDER):
        raise _ConfigError("invalid_target", "denied")
    return directive


def _parameter_step_matches(step: Mapping, *, domain: str, key: str,
                            parameter_scope: str, module_id: str = "") -> bool:
    if str(step.get("action") or "") != "parameter":
        return False
    if str(step.get("domain") or "override") != domain:
        return False
    if str(step.get("key") or "").strip() != key:
        return False
    if str(step.get("parameter_scope") or "chat") != parameter_scope:
        return False
    if str(step.get("module_id") or "") != str(module_id or ""):
        return False
    return True


async def _resolve_parameter_condition(router, ctx, raw):
    """Validate a model-supplied completion condition and resolve identity.

    Returns ``(clean_condition, human_label)``. The label is presentation
    data only and is not stored in the formal condition document.
    """
    from services import obligations_admin as oa
    from services import param_overrides as po
    try:
        clean = po.normalize_condition(raw)
    except po.ParamOverrideError as exc:
        raise _ConfigError(exc.reason)
    participant = clean.pop("participant", None)
    participant_label = ""
    if isinstance(participant, str) and participant.strip():
        token = participant.strip().casefold()
        if token in ("any", "all", "любой", "любая", "любое", "все", "люди",
                     "*"):
            participant_label = "any"
        else:
            resolved_uid: int | None = None
            if token in ("me", "self", "я", "меня", "мне", "мой", "моя"):
                resolved_uid = _trusted_user_id(ctx)
                participant_label = "me"
                if resolved_uid is None:
                    raise _ConfigError("condition_participant_unresolved")
            else:
                raw_out = await resolve_participants(
                    router, {"query": participant}, ctx)
                try:
                    parsed = json.loads(raw_out)
                except Exception:
                    parsed = {}
                if isinstance(parsed, Mapping) and parsed.get("status") == "resolved":
                    candidate = parsed.get("candidate") or {}
                    uid = _positive_int(candidate.get("user_id"))
                    if uid is not None:
                        resolved_uid = uid
                    requested = str(participant or "").strip().lstrip("@")
                    name = str(candidate.get("name") or "").strip()
                    aliases = [str(a).strip() for a in
                               (candidate.get("aliases") or ())
                               if str(a).strip()]
                    matched = next(
                        (a for a in aliases
                         if a.casefold() == requested.casefold()), "")
                    participant_label = matched or name or requested
                elif isinstance(parsed, Mapping) and parsed.get("status") == "ambiguous":
                    raise _ConfigError("condition_participant_ambiguous")
                else:
                    raise _ConfigError("condition_participant_unresolved")
            if resolved_uid is None:
                raise _ConfigError("condition_participant_unresolved")
            existing = clean.get("user_id")
            if existing is not None and int(existing) != int(resolved_uid):
                raise _ConfigError("condition_author_conflict")
            clean["user_id"] = int(resolved_uid)
    clean["kind"] = "event"
    return clean, oa.condition_label(
        clean, participant_label=participant_label)


async def _start_temporary_override(router, ctx, *, domain: str, key: str,
                                    value: Any, parameter_scope: str,
                                    module_id: str, start_ts: int,
                                    expires_ts: int | None,
                                    obligation_id: str = "",
                                    now: int | None = None,
                                    condition: Mapping | None = None,
                                    condition_label: str = "") -> dict:
    from services import managed_directives as md
    from services import param_overrides as po
    import uuid

    db = getattr(getattr(router, "deps", None), "db", None)
    if db is None:
        raise _ConfigError("runtime_unavailable", "unavailable")
    owner_id = _trusted_user_id(ctx)
    chat_id = _chat_id(ctx)
    if owner_id is None:
        raise _ConfigError("actor_required", "denied")
    if chat_id is None:
        raise _ConfigError("no_chat")
    if parameter_scope != "chat":
        raise _ConfigError("temporary_scope_unsupported", "denied")
    moment = int(now if now is not None else time.time())
    if start_ts < moment:
        start_ts = moment
    condition_doc = (dict(condition) if isinstance(condition, Mapping)
                     else None)
    if expires_ts is not None and (
            expires_ts <= start_ts or expires_ts <= moment):
        raise _ConfigError("invalid_schedule")
    if expires_ts is None and condition_doc is None:
        raise _ConfigError("expiry_required")
    before_value = await _current_effective_value(
        chat_id, domain, str(key), str(module_id or ""))
    step = {
        "action": "parameter",
        "domain": domain,
        "key": str(key),
        "value": value,
        "parameter_scope": parameter_scope,
    }
    if module_id:
        step["module_id"] = str(module_id)
    targets = {
        "kind": "parameter_override",
        "parameter_domain": domain,
        "parameter_key": str(key),
        "module_id": str(module_id or ""),
        "parameter_scope": parameter_scope,
    }
    bot = getattr(ctx, "bot", None)
    worker_id = "parameter-" + uuid.uuid4().hex

    def _runner():
        executor = md.build_tool_executor(None, bot, db=db)
        return md.DirectiveRunner(db, executor=executor, worker_id=worker_id)

    obligation_ref = str(obligation_id or "").strip()
    if obligation_ref:
        existing = await _find_owned_parameter_directive(
            db, obligation_ref, owner_id=owner_id, chat_id=chat_id)
        if existing is None:
            raise _ConfigError("obligation_not_found", "error")
        if existing.state not in md.LIVE_STATES:
            raise _ConfigError("obligation_not_active", "error")
        if not any(_parameter_step_matches(
                item, domain=domain, key=str(key),
                parameter_scope=parameter_scope, module_id=module_id)
                for item in existing.steps):
            raise _ConfigError("obligation_parameter_mismatch", "denied")
        trigger = {"kind": "at", "at": int(start_ts)}
        if condition_doc is not None:
            trigger["condition"] = condition_doc
        new_targets = dict(existing.targets or {})
        new_targets.update(targets)
        if condition_doc is not None:
            new_targets["condition"] = condition_doc
        else:
            new_targets.pop("condition", None)
        updated = await md.update_directive(
            db, existing.directive_id,
            expected_revision=existing.revision,
            expected_generation=existing.generation,
            steps=[step], trigger=trigger, targets=new_targets,
            expires_at=(int(expires_ts) if expires_ts is not None else None),
            actor_user_id=owner_id,
            actor_source="direct_chat", now=moment)
        if not updated.ok or updated.directive is None:
            raise _ConfigError(updated.reason_code or "update_failed",
                               "error")
        directive = updated.directive
        scheduled = False
        applied = False
        if directive.state == md.STATE_ACTIVE \
                and directive.next_due_at is not None \
                and int(directive.next_due_at) <= moment:
            runner = _runner()
            run = await runner.run_directive(
                directive.directive_id, now=moment)
            final = await md.get_directive(db, directive.directive_id)
            if final is None or final.state != md.STATE_ACTIVE \
                    or run.reason_code:
                raise _ConfigError(
                    (final.last_error if final is not None else "")
                    or str(run.reason_code or "apply_failed"), "error")
            directive = final
            applied = True
        else:
            scheduled = True
    else:
        idem = None
        corr = str(getattr(ctx, "correlation_id", None)
                   or getattr(ctx, "run_id", None) or "").strip()
        if corr:
            condition_key = (json.dumps(condition_doc, ensure_ascii=False,
                                        sort_keys=True)
                             if condition_doc is not None else "")
            idem = "paramtemp:" + ":".join((
                str(chat_id), str(owner_id), corr, domain, str(key),
                parameter_scope, str(module_id or ""), str(value),
                str(start_ts), str(expires_ts), condition_key))
        else:
            # No turn correlation available: never reuse content-based
            # idempotency, which would replay an older terminal identical
            # obligation instead of creating a new user request.
            idem = "paramtemp:" + uuid.uuid4().hex
        immediate = int(start_ts) <= moment
        claim_worker = worker_id if immediate else None
        trigger = {"kind": "at", "at": int(start_ts)}
        if condition_doc is not None:
            trigger["condition"] = condition_doc
            targets["condition"] = condition_doc
        created = await md.create_free_directive(
            db, owner_user_id=owner_id, chat_id=chat_id, steps=[step],
            trigger=trigger,
            source_text=str(getattr(ctx, "query", "") or ""),
            source_kind=md.SOURCE_FREE, targets=targets,
            expires_at=(int(expires_ts) if expires_ts is not None else None),
            idempotency_key=idem,
            actor_source="direct_chat",
            claim_worker_id=claim_worker, now=moment)
        if not created.ok or created.directive is None:
            raise _ConfigError(created.reason_code or "create_failed", "error")
        directive = created.directive
        if not created.created and directive.state not in md.LIVE_STATES:
            raise _ConfigError("obligation_not_active", "error")
        scheduled = not immediate
        applied = False
        if immediate and created.created:
            runner = _runner()
            run = await runner.run_claim({
                "directive_id": directive.directive_id,
                "generation": directive.generation,
                "revision": directive.revision,
                "lease_until": directive.lease_until,
            }, now=moment)
            final = await md.get_directive(db, directive.directive_id)
            if final is None or final.state != md.STATE_ACTIVE \
                    or run.reason_code:
                raise _ConfigError(
                    (final.last_error if final is not None else "")
                    or str(run.reason_code or "apply_failed"), "error")
            directive = final
            applied = True
        elif immediate:
            # Idempotent replay of an already-created obligation.
            applied = directive.state == md.STATE_ACTIVE
    actual_expires = (int(directive.expires_at)
                      if directive.expires_at is not None else None)
    restore_value, restore_uncertain = await _temporary_restore_state(
        chat_id, domain, str(key), str(module_id or ""),
        exclude_id=str(directive.directive_id or ""),
        expires_ts=actual_expires,
        has_condition=bool(condition_doc))
    confirmation = await _confirmation_payload(
        ctx=ctx, domain=domain, key=str(key), module_id=str(module_id or ""),
        value=value, scope=parameter_scope, temporary=True,
        previous_value=before_value,
        restore_value=restore_value,
        restore_uncertain=restore_uncertain,
        start_ts=int(start_ts),
        expires_ts=actual_expires, condition=condition_doc,
        condition_label=condition_label, scheduled=bool(scheduled))
    return {
        "status": "success",
        "temporary": True,
        "scheduled": bool(scheduled),
        "applied": bool(applied),
        "confirmation": confirmation,
    }


async def execute_parameter_step(step, directive_ctx, *, now=None) -> dict:
    """Execute one durable ``parameter`` directive step (set a holder).

    Re-reads the fresh task scope/ACL and validates the canonical catalog
    contract at execution time, then writes the holder through the existing
    chat_params writer.  Idempotent per directive id/revision.  Returns the
    executor outcome mapping consumed by the managed-directive runner.
    """
    from services import param_overrides as po

    if not isinstance(step, Mapping):
        return {"ok": False, "reason": "directive_step_invalid"}
    domain = str(step.get("domain") or po.DOMAIN_OVERRIDE)
    if domain not in po.DOMAINS:
        return {"ok": False, "reason": "invalid_domain"}
    key = str(step.get("key") or "").strip()
    if not key:
        return {"ok": False, "reason": "missing_key"}
    if "value" not in step:
        return {"ok": False, "reason": "missing_value"}
    chat_id = getattr(directive_ctx, "chat_id", None)
    if chat_id is None:
        return {"ok": False, "reason": "no_chat"}
    expires_at = getattr(directive_ctx, "expires_at", None)
    condition = getattr(directive_ctx, "condition", None)
    if expires_at is None and not isinstance(condition, Mapping):
        return {"ok": False, "reason": "expiry_required"}
    moment = now if now is not None else getattr(directive_ctx, "now", None)
    if moment is None:
        moment = time.time()
    moment = int(moment)
    probe = _directive_probe(directive_ctx)
    module_id = str(step.get("module_id") or "")
    value = step.get("value")
    try:
        if domain == po.DOMAIN_GATE:
            state_req = "on" if bool(value) else "off"
            prepared_module = await _prepare_gate_module_write(
                probe, module_id or key, state_req)
            if prepared_module["feature"] != key:
                raise _ConfigError("module_mismatch", "denied")
            normalized = bool(prepared_module["value"])
        else:
            prepared = await _prepare_parameter_write(
                probe, key, value, "chat", allow_inherit=False)
            normalized = prepared["normalized"]
            if module_id:
                from services import module_registry as mr
                from services import task_scope
                mspec = mr.MODULE_REGISTRY.get(module_id)
                if mspec is not None:
                    exec_ctx, scope_res = await task_scope.execution_scope(
                        probe)
                    if exec_ctx is not None:
                        if exec_ctx.invalid_reason:
                            raise _ConfigError(exec_ctx.invalid_reason,
                                               "denied")
                        if scope_res is None or not scope_res.available:
                            raise _ConfigError("scope_unavailable", "denied")
                        mdecision = scope_res.module_decision(mspec, "write")
                        if not mdecision.allowed:
                            raise _ConfigError(
                                mdecision.reason_code or "module_write_denied",
                                "denied")
    except _ConfigError as exc:
        return {"ok": False, "reason": exc.reason}
    holder = po.build_holder(
        holder_id=str(getattr(directive_ctx, "directive_id", "") or ""),
        directive_id=str(getattr(directive_ctx, "directive_id", "") or ""),
        key=key, value=normalized, domain=domain,
        starts_at=moment, expires_at=expires_at, created_at=moment,
        revision=int(getattr(directive_ctx, "directive_revision", 1) or 1),
        owner_user_id=getattr(directive_ctx, "owner_user_id", None),
        module_id=module_id,
        order_id=str(getattr(directive_ctx, "order_id", "") or ""),
        condition=(dict(condition) if isinstance(condition, Mapping)
                   else None))
    applied = await po.apply_holder_for_chat(int(chat_id), holder)
    if not applied:
        return {"ok": False, "reason": "override_store_unavailable"}
    # Independent readback of the durable overlay document.
    try:
        cache = _get_chat_params_cache()
        root = await cache.get_chat_params(int(chat_id)) if cache else {}
        present = po.holder_by_id(root, holder["holder_id"]) is not None
    except Exception:
        present = True   # write was verified by the store; hot cache read best-effort
    if not present:
        return {"ok": False, "reason": "override_unverified"}
    return {
        "ok": True,
        "result": {
            "ok": True,
            "parameter": key,
            "domain": domain,
            "module_id": module_id,
            "value": normalized,
            "expires_at": (int(expires_at) if expires_at is not None
                           else None),
            "condition": (dict(condition) if isinstance(condition, Mapping)
                          else None),
            "holder_id": holder["holder_id"],
            "revision": holder["revision"],
        },
    }


def _get_chat_params_cache():
    from services import chat_params
    return chat_params.get_chat_params_cache()


async def get_parameters(router, arguments: dict, ctx) -> str:
    from services import access as access_srv
    from services import chat_params
    from services import hot_config as hot
    from services import param_catalog as pc
    from services import task_scope

    args = arguments if isinstance(arguments, dict) else {}
    chat_id = _chat_id(ctx)
    exec_ctx, scope_res = await task_scope.execution_scope(ctx)
    if exec_ctx is not None:
        if exec_ctx.invalid_reason:
            return _json({"status": "denied",
                          "reason": exec_ctx.invalid_reason})
        if scope_res is None or not scope_res.available:
            return _json({
                "status": "denied",
                "reason": ((scope_res.error if scope_res is not None else "")
                           or "scope_unavailable")})
    try:
        actor_id, actor, cache = await _actor_access(
            ctx, chat_id, strict=False)
    except _ConfigError as exc:
        return _json({"status": exc.status, "reason": exc.reason})
    raw_keys = args.get("keys")
    keys: list[str] = []
    if isinstance(raw_keys, (list, tuple)):
        keys = [str(k).strip() for k in raw_keys if str(k or "").strip()]
    elif raw_keys not in (None, ""):
        keys = [str(raw_keys).strip()]
    category = str(args.get("category") or "").strip()
    group = str(args.get("group") or "").strip()
    query = str(args.get("query") or "").strip()
    if not keys and not category and not group and not query:
        groups = [
            {"id": g.id, "category": g.category, "title": g.title_ru,
             "description": g.description}
            for g in pc.GROUPS
        ]
        return _json({
            "status": "ok",
            "categories": list(pc.CATEGORIES),
            "groups": groups,
            "usage": ("pass canonical keys, category, group or query to read "
                      "metadata and allowed effective values"),
        })
    pg = getattr(cache, "pg", None)
    try:
        db_overrides = await access_srv.db_override_map(pg) if pg else {}
    except Exception:
        db_overrides = {}
    root = await chat_params.get_all_chat_params(chat_id, pg=pg) \
        if chat_id is not None else {}
    specs = []
    if keys:
        for key in keys:
            spec = pc.get_by_pg_key(key)
            if spec is None or spec.category is None:
                specs.append((key, None))
            else:
                specs.append((key, spec))
    else:
        def _search_norm(text: Any) -> str:
            return str(text or "").casefold().replace("ё", "е")
        tokens = [_search_norm(tok) for tok in query.split()
                  if tok.strip()]
        group_titles = {g.id: _search_norm(g.title_ru) for g in pc.GROUPS}
        group_descs = {g.id: _search_norm(g.description) for g in pc.GROUPS}
        scored: list[tuple[int, object]] = []
        for spec in pc.REGISTRY.values():
            if spec.category is None or spec.hidden:
                continue
            if category and spec.category != category:
                continue
            if group and spec.group != group:
                continue
            score = 1
            if tokens:
                haystack = " ".join((
                    _search_norm(spec.pg_key), _search_norm(spec.title_ru),
                    _search_norm(spec.description or ""),
                    _search_norm(spec.group),
                    group_titles.get(spec.group, ""),
                    group_descs.get(spec.group, ""),
                ))
                score = sum(1 for tok in tokens if tok in haystack)
                if score <= 0:
                    continue
            scored.append((score, spec))
        if tokens:
            scored.sort(key=lambda pair: (
                -pair[0], pc.group_order(getattr(pair[1], "group", "")),
                pair[1].pg_key))
        specs.extend((spec.pg_key, spec) for _score, spec in scored)
    entries: list[dict] = []
    denied: list[str] = []
    for key, spec in specs:
        if spec is None:
            entries.append({"key": key, "error": "unknown_key"})
            continue
        if exec_ctx is not None:
            decision = scope_res.param_decision(spec, "read")
            if not decision.allowed:
                denied.append(spec.pg_key)
                continue
        else:
            matrix = access_srv.chat_param_matrix(
                spec.pg_key, db_overrides,
                root if chat_id is not None else None)
            if not access_srv.can_view_param(actor, matrix):
                denied.append(spec.pg_key)
                continue
        if spec.hidden:
            if keys:
                entries.append({"key": spec.pg_key, "error": "hidden_key"})
            continue
        entry = {
            "key": spec.pg_key,
            "title": spec.title_ru,
            "category": spec.category,
            "group": spec.group,
            "type": spec.type,
            "description": spec.description,
            "per_chat": bool(spec.per_chat),
            "global_only": bool(spec.global_only),
            "hidden": bool(spec.hidden),
            "protected": bool(spec.is_protected),
            "supports_temporary_change": bool(
                spec.per_chat and not spec.global_only
                and not spec.is_protected and not spec.hidden
                and task_scope.param_writable(spec)
                and not task_scope._param_hard_reason(spec, "write")),
        }
        if spec.is_protected:
            entry["value"] = None
            entry["value_available"] = False
        else:
            default = _catalog_default(spec)
            if chat_id is not None:
                value, source = await chat_params.get_chat_param_sourced(
                    chat_id, spec.pg_key, default=default)
            else:
                value = hot.get(spec.pg_key, default)
                source = "global"
            entry["value"] = value
            entry["source"] = source
            entry["value_available"] = True
        entries.append(entry)
    payload = {"status": "ok", "params": entries, "count": len(entries)}
    if denied:
        payload["denied"] = denied
    return _json(payload)


async def set_parameter(router, arguments: dict, ctx) -> str:
    from services import param_overrides as po
    args = arguments if isinstance(arguments, dict) else {}
    if "value" not in args:
        return _json({"status": "error", "reason": "missing_value"})
    key = str(args.get("key") or "").strip()
    if not key:
        return _json({"status": "error", "reason": "missing_key"})
    scope = str(args.get("scope") or "chat").strip().lower()
    if scope not in ("chat", "global"):
        return _json({"status": "error", "reason": "invalid_scope"})
    temporal = None
    condition_raw = ""
    condition_requested = False
    try:
        temporal, condition_raw, condition_requested = \
            await _resolve_temporal_request(ctx, args)
    except _ConfigError as exc:
        return _json({"status": exc.status, "reason": exc.reason,
                      "key": key, "scope": scope})
    except po.ParamOverrideError as exc:
        return _json({"status": "error", "reason": exc.reason,
                      "key": key, "scope": scope})
    if temporal is not None:
        start_ts, expires_ts = temporal
        try:
            if scope != "chat":
                raise _ConfigError("temporary_scope_unsupported", "denied")
            prepared = await _prepare_parameter_write(
                ctx, key, args.get("value"), scope, allow_inherit=False)
            condition = None
            condition_human = ""
            if condition_requested:
                condition, condition_human = await _resolve_parameter_condition(
                    router, ctx, condition_raw)
            result = await _start_temporary_override(
                router, ctx, domain=po.DOMAIN_OVERRIDE, key=key,
                value=prepared["normalized"], parameter_scope=scope,
                module_id="", start_ts=start_ts, expires_ts=expires_ts,
                obligation_id=str(args.get("obligation_id") or ""),
                now=int(time.time()), condition=condition,
                condition_label=condition_human)
        except _ConfigError as exc:
            return _json({"status": exc.status, "reason": exc.reason,
                          "key": key, "scope": scope})
        except po.ParamOverrideError as exc:
            return _json({"status": "error", "reason": exc.reason,
                          "key": key, "scope": scope})
        return _json(result)
    try:
        result = await _write_parameter_core(ctx, key, args.get("value"),
                                             scope)
    except _ConfigError as exc:
        return _json({"status": exc.status, "reason": exc.reason,
                      "key": key, "scope": scope})
    return _json(result)


# ── behavior modules ────────────────────────────────────────────────────────

def _module_spec_dict(spec) -> dict:
    return {
        "id": spec.id,
        "title": spec.title,
        "parent_id": spec.parent_id,
        "description": spec.description,
        "master_param": spec.master_param,
        "runtime_gate": spec.runtime_gate,
        "scope_capability": spec.scope_capability,
        "gate_feature": spec.gate_feature,
        "classification": spec.classification,
        "visibility": spec.visibility,
        "settings_groups": list(spec.settings_groups),
    }


async def _module_state(module_id: str, chat_id: int | None) -> dict:
    from services import feature_gates as fg
    from services import module_registry as mr
    spec = mr.MODULE_REGISTRY.get(module_id)
    if spec is None:
        return {}
    requested, effective, source = mr.effective_gate(module_id)
    state = {"requested": bool(requested), "effective_global": bool(effective),
             "source": source}
    try:
        if spec.gate_feature and spec.gate_feature in fg.ALL_GATED_FEATURES:
            snap = await fg.gate_state(chat_id, spec.gate_feature,
                                       with_readiness=True)
            if snap is not None:
                state["gate"] = snap.as_dict()
        elif spec.master_param:
            state["effective_chat"] = bool(await fg.module_enabled(
                chat_id, key=spec.master_param,
                default=_catalog_default_for_key(spec.master_param)))
    except Exception:
        state["state_unavailable"] = True
    return state


def _catalog_default_for_key(pg_key: str) -> Any:
    try:
        from services import param_catalog as pc
        spec = pc.get_by_pg_key(pg_key)
        return _catalog_default(spec) if spec is not None else None
    except Exception:
        return None


async def get_behavior_modules(router, arguments: dict, ctx) -> str:
    from services import module_registry as mr
    from services import task_scope
    args = arguments if isinstance(arguments, dict) else {}
    action = str(args.get("action") or "list").strip().lower()
    if action not in ("list", "get"):
        return _error("invalid_action", "Действие должно быть list или get")
    chat_id = _chat_id(ctx)
    exec_ctx, scope_res = await task_scope.execution_scope(ctx)
    if exec_ctx is not None:
        if exec_ctx.invalid_reason:
            return _json({"status": "denied",
                          "reason": exec_ctx.invalid_reason})
        if scope_res is None or not scope_res.available:
            return _json({
                "status": "denied",
                "reason": ((scope_res.error if scope_res is not None else "")
                           or "scope_unavailable")})
    module_id = str(args.get("module_id") or "").strip()
    if action == "get":
        spec = mr.MODULE_REGISTRY.get(module_id)
        if spec is None:
            return _error("unknown_module", "Модуль не найден")
        if exec_ctx is not None:
            decision = scope_res.module_decision(spec, "read")
            if not decision.allowed:
                return _json({"status": "denied",
                              "reason": decision.reason_code or
                              "task_scope_denied",
                              "module_id": module_id})
        data = _module_spec_dict(spec)
        data["state"] = await _module_state(module_id, chat_id)
        return _json({"status": "ok", "module": data})
    modules = []
    for spec in sorted(mr.MODULE_REGISTRY.values(),
                       key=lambda s: (s.catalog_order or 10_000, s.id)):
        if spec.visibility == "hidden":
            continue
        if exec_ctx is not None:
            decision = scope_res.module_decision(spec, "read")
            if not decision.allowed:
                continue
        item = _module_spec_dict(spec)
        item["state"] = await _module_state(spec.id, chat_id)
        modules.append(item)
    return _json({"status": "ok", "modules": modules,
                  "count": len(modules)})


async def set_behavior_module(router, arguments: dict, ctx) -> str:
    from services import feature_gates as fg
    from services import hot_config as hot
    from services import module_registry as mr
    from services import task_scope

    args = arguments if isinstance(arguments, dict) else {}
    module_id = str(args.get("module_id") or "").strip()
    state_req = str(args.get("state") or "").strip().lower()
    if state_req not in ("on", "off", "inherit"):
        return _error("invalid_state", "Состояние должно быть on/off/inherit")
    spec = mr.MODULE_REGISTRY.get(module_id)
    if spec is None:
        return _error("unknown_module", "Модуль не найден")
    if spec.visibility == "hidden" \
            or spec.classification in ("infrastructure", "maintenance"):
        return _error("forbidden_module",
                      "Этот модуль не управляется через поручение")
    chat_id = _chat_id(ctx)
    if chat_id is None:
        return _error("no_chat", "Не определён текущий чат")
    exec_ctx, scope_res = await task_scope.execution_scope(ctx)
    module_scope = None
    if exec_ctx is not None:
        if exec_ctx.invalid_reason:
            return _json({"status": "denied",
                          "reason": exec_ctx.invalid_reason,
                          "module_id": module_id})
        if scope_res is None or not scope_res.available:
            return _json({
                "status": "denied",
                "reason": ((scope_res.error if scope_res is not None else "")
                           or "scope_unavailable"),
                "module_id": module_id})
        module_scope = scope_res.module_decision(spec, "write")
        if not module_scope.allowed:
            return _json({"status": "denied",
                          "reason": module_scope.reason_code or
                          "task_scope_denied",
                          "module_id": module_id})
    from services import param_overrides as po
    try:
        temporal, condition_raw, condition_requested = \
            await _resolve_temporal_request(ctx, args)
    except _ConfigError as exc:
        return _json({"status": exc.status, "reason": exc.reason,
                      "module_id": module_id})
    except po.ParamOverrideError as exc:
        return _json({"status": "error", "reason": exc.reason,
                      "module_id": module_id})
    if temporal is not None:
        try:
            if state_req == "inherit":
                raise _ConfigError("inherit_not_supported", "error")
            start_ts, expires_ts = temporal
            if spec.gate_feature and spec.gate_feature in fg.ALL_GATED_FEATURES:
                prepared_gate = await _prepare_gate_module_write(
                    ctx, module_id, state_req)
                condition = None
                condition_human = ""
                if condition_requested:
                    condition, condition_human = \
                        await _resolve_parameter_condition(
                            router, ctx, condition_raw)
                result = await _start_temporary_override(
                    router, ctx, domain=po.DOMAIN_GATE,
                    key=spec.gate_feature, value=prepared_gate["value"],
                    parameter_scope="chat", module_id=module_id,
                    start_ts=start_ts, expires_ts=expires_ts,
                    obligation_id=str(args.get("obligation_id") or ""),
                    now=int(time.time()), condition=condition,
                    condition_label=condition_human)
            elif spec.master_param:
                scope = "global" if spec.runtime_gate == "global" else "chat"
                if scope != "chat":
                    raise _ConfigError("temporary_scope_unsupported", "denied")
                prepared = await _prepare_parameter_write(
                    ctx, spec.master_param, state_req == "on", scope,
                    allow_inherit=False)
                condition = None
                condition_human = ""
                if condition_requested:
                    condition, condition_human = \
                        await _resolve_parameter_condition(
                            router, ctx, condition_raw)
                result = await _start_temporary_override(
                    router, ctx, domain=po.DOMAIN_OVERRIDE,
                    key=spec.master_param, value=prepared["normalized"],
                    parameter_scope=scope, module_id=module_id,
                    start_ts=start_ts, expires_ts=expires_ts,
                    obligation_id=str(args.get("obligation_id") or ""),
                    now=int(time.time()), condition=condition,
                    condition_label=condition_human)
            else:
                raise _ConfigError("unsupported_module", "error")
        except (_ConfigError, po.ParamOverrideError) as exc:
            status = getattr(exc, "status", "error") or "error"
            return _json({"status": status, "reason": str(
                getattr(exc, "reason", "") or exc),
                "module_id": module_id})
        return _json(result)
    if spec.gate_feature and spec.gate_feature in fg.ALL_GATED_FEATURES:
        try:
            actor_id, actor, cache = await _actor_access(
                ctx, chat_id, strict=(exec_ctx is None))
        except _ConfigError as exc:
            return _json({"status": exc.status, "reason": exc.reason})
        try:
            can_read, can_edit = fg.gate_authorization(
                actor, spec.gate_feature, chat_id)
        except Exception:
            can_read, can_edit = None, None
        delegated_ok = (
            exec_ctx is not None
            and module_scope is not None and module_scope.allowed
            and not str(spec.gate_feature).startswith("permsoc")
            and not task_scope._module_hard_reason(spec, "write")
            and actor_id is not None and exec_ctx.chat_id is not None
            and int(chat_id) == int(exec_ctx.chat_id)
            and int(actor_id) == int(exec_ctx.owner_user_id or 0)
        )
        if not can_edit and not delegated_ok:
            return _json({"status": "denied", "reason": "permission_denied",
                          "module_id": module_id})
        value = (None if state_req == "inherit"
                 else state_req == "on")
        try:
            previous_value = await fg.gates_enabled(chat_id, spec.gate_feature)
        except Exception:
            previous_value = None
        try:
            await fg.set_feature_gate(
                chat_id, spec.gate_feature, value, changed_by=actor_id,
                pg=getattr(cache, "pg", None))
        except ValueError:
            return _error("invalid_module", "Модуль не поддерживает гейт")
        except Exception as exc:
            logger.warning("[universal] module gate write failed | "
                           "module=%s | error=%s", module_id,
                           type(exc).__name__)
            return _json({"status": "unavailable",
                          "reason": "write_failed", "module_id": module_id})
        confirmation = await _confirmation_payload(
            ctx=ctx, domain=po.DOMAIN_GATE, key=spec.gate_feature,
            module_id=module_id, value=value, scope="chat",
            temporary=False, previous_value=previous_value)
        return _json({"status": "success", "confirmation": confirmation})
    if spec.master_param:
        scope = "global" if spec.runtime_gate == "global" else "chat"
        value = (None if state_req == "inherit" and scope == "chat"
                 else state_req == "on")
        try:
            result = await _write_parameter_core(
                ctx, spec.master_param, value, scope)
        except _ConfigError as exc:
            return _json({"status": exc.status, "reason": exc.reason,
                          "module_id": module_id})
        return _json(result)
    return _error("unsupported_module",
                  "Модуль не имеет канонической точки управления")


__all__ = [
    "send_message", "fetch_media", "send_media", "resolve_participants",
    "get_parameters", "set_parameter", "get_behavior_modules",
    "set_behavior_module", "get_chat_analytics", "summarize_chat",
    "shop_service_request", "render_chart", "linked_chat",
    "execute_parameter_step",
]
