"""Handlers for capabilities registered through ``services.capability_catalog``.

Every handler delegates to an existing canonical Adminbot service (Telegram
egress, media download/send, participant directory, configuration catalog,
feature gates) and keeps only thin orchestration/validation in the Action
Router boundary. No business logic is copied here and no phrase/keyword
handlers exist.
"""
from __future__ import annotations

import json
import logging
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
    try:
        sent = await _tg.send_text(getattr(ctx, "bot"), chat_id, text,
                                   **kwargs)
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
        _set_delivery_receipt(ctx, chat_id, message_id, "telegram_send")
        try:
            ref = _ar.MessageRef(
                ref_id=f"tg:{chat_id}:{message_id}", chat_scope=chat_id,
                origin="telegram", producer="telegram_send")
            _publish(ctx, "send_message", messages=(ref,))
        except Exception:
            pass
    return _json({
        "status": "success",
        "message_id": message_id,
        "reply_to_message_id": reply_to,
        "chat_id": chat_id,
    })


# ── media download/send ─────────────────────────────────────────────────────

class _MediaFetchError(Exception):
    def __init__(self, reason: str, message: str = "") -> None:
        super().__init__(reason)
        self.reason = str(reason or "media_unavailable")
        self.message = str(message or "")


async def _download_link_media(router, ctx, url: str) -> dict:
    from services import media_artifacts as _store
    from services.safe_fetch import SafeFetchError, SafeFetcher
    from tools.video_downloader import (
        DownloadError, is_direct_media_url, is_platform_url,
        is_youtube_url,
    )

    text = str(url or "").strip()
    if not (text.startswith("http://") or text.startswith("https://")):
        raise _MediaFetchError("invalid_url", "Нужна http(s)-ссылка")
    try:
        from services import mca_gates as _gates
        if not _gates.safe_fetch_enabled():
            raise _MediaFetchError("safe_fetch_disabled",
                                   "Безопасная загрузка отключена")
    except _MediaFetchError:
        raise
    except Exception:
        pass
    platform = is_platform_url(text) or is_youtube_url(text)
    direct_media = is_direct_media_url(text)
    downloader = getattr(getattr(router, "deps", None), "downloader", None)
    if platform or direct_media:
        if downloader is not None and hasattr(downloader, "download"):
            try:
                path = await downloader.download(text, None)
            except DownloadError as exc:
                reason = str(getattr(exc, "reason", "") or "download_failed")
                logger.warning("[universal] media download failed | reason=%s",
                               reason)
                raise _MediaFetchError("download_failed",
                                       "Не удалось скачать медиа") from exc
            except Exception as exc:
                logger.warning("[universal] media download failed | error=%s",
                               type(exc).__name__)
                raise _MediaFetchError("download_failed",
                                       "Не удалось скачать медиа") from exc
            if path is None:
                raise _MediaFetchError("download_failed",
                                       "Источник не вернул файл")
            p = Path(path)
            try:
                data = p.read_bytes()
                filename = p.name
            except OSError as exc:
                raise _MediaFetchError("download_failed",
                                       "Скачанный файл недоступен") from exc
            finally:
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass
            if not data:
                raise _MediaFetchError("download_failed", "Пустой файл")
            mime = _store.sniff_mime(data, filename=filename)
            return {"data": data, "mime": mime,
                    "filename": filename,
                    "kind": _store.kind_for_mime(mime, filename)}
        # No video downloader: a direct media URL can still be streamed via
        # the shared SafeFetcher video profile to a temporary file.
        import tempfile
        if not direct_media:
            raise _MediaFetchError("unavailable",
                                   "Сервис скачивания видео недоступен")
        fd, tmp_name = tempfile.mkstemp(prefix="fetch_media_", suffix=".bin")
        try:
            import os
            os.close(fd)
            try:
                await SafeFetcher().stream_to_file(
                    text, tmp_name, profile="video")
            except SafeFetchError as exc:
                raise _MediaFetchError(
                    str(getattr(exc, "code", "") or "download_failed"),
                    "Не удалось скачать файл") from exc
            data = Path(tmp_name).read_bytes()
        finally:
            try:
                Path(tmp_name).unlink(missing_ok=True)
            except OSError:
                pass
        if not data:
            raise _MediaFetchError("download_failed", "Пустой файл")
        from urllib.parse import urlsplit
        filename = Path(urlsplit(text).path).name or "media.bin"
        mime = _store.sniff_mime(data, filename=filename)
        return {"data": data, "mime": mime, "filename": filename,
                "kind": _store.kind_for_mime(mime, filename)}
    try:
        response = await SafeFetcher().fetch(text, profile="image")
    except SafeFetchError as exc:
        reason = str(getattr(exc, "code", "") or "fetch_failed")
        logger.warning("[universal] media fetch failed | reason=%s", reason)
        raise _MediaFetchError(reason,
                               "Не удалось загрузить медиа") from exc
    except Exception as exc:
        logger.warning("[universal] media fetch failed | error=%s",
                       type(exc).__name__)
        raise _MediaFetchError("fetch_failed",
                               "Не удалось загрузить медиа") from exc
    status = int(getattr(response, "status_code", 0) or 0)
    if status and not (200 <= status < 300):
        raise _MediaFetchError("fetch_failed",
                               f"Источник ответил HTTP {status}")
    data = bytes(getattr(response, "content", b"") or b"")
    if not data:
        raise _MediaFetchError("empty_content", "Источник вернул пустой файл")
    headers = getattr(response, "headers", None) or {}
    declared = ""
    try:
        declared = str(headers.get("content-type") or "")
    except Exception:
        declared = ""
    from urllib.parse import urlsplit
    filename = Path(urlsplit(text).path).name or "media.bin"
    mime = _store.sniff_mime(data, filename=filename,
                             declared_mime=declared)
    return {"data": data, "mime": mime, "filename": filename,
            "kind": _store.kind_for_mime(mime, filename)}


async def _load_reply_media(router, ctx) -> dict:
    from services import media_artifacts as _store
    from services import media_download, native_media

    chat_id = _chat_id(ctx)
    bot = getattr(ctx, "bot", None)
    native = getattr(ctx, "native_media", None)
    if bot is not None and native is not None:
        try:
            path = await native_media.download_to_tmp(
                bot, native, timeout=180.0)
        except Exception as exc:
            logger.warning("[universal] native media fetch failed | error=%s",
                           type(exc).__name__)
            raise _MediaFetchError("download_failed",
                                   "Не удалось получить медиа из сообщения"
                                   ) from exc
        try:
            data = Path(path).read_bytes()
            filename = Path(path).name
        finally:
            try:
                Path(path).unlink(missing_ok=True)
            except OSError:
                pass
        if not data:
            raise _MediaFetchError("download_failed", "Пустой файл")
        kind = str(getattr(native, "kind", "") or "")
        mime = {
            "voice": "audio/ogg",
            "video_note": "video/mp4",
            "video": "video/mp4",
            "audio": "audio/mpeg",
        }.get(kind, "") or _store.sniff_mime(data, filename=filename)
        return {"data": data, "mime": mime, "filename": filename,
                "kind": _store.kind_for_mime(mime, filename) or kind}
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
            for row in rows or ():
                file_id = str((row or {}).get("file_id") or "")
                if not file_id:
                    continue
                try:
                    data = await media_download.download_api_file_bytes(
                        bot, file_id, site="media")
                except Exception as exc:
                    logger.warning(
                        "[universal] reply media download failed | error=%s",
                        type(exc).__name__)
                    continue
                if not data:
                    continue
                mime = str((row or {}).get("mime") or "") \
                    or _store.sniff_mime(data)
                kind = _store.kind_for_mime(
                    mime, str((row or {}).get("asset_kind") or ""))
                return {"data": bytes(data), "mime": mime,
                        "filename": f"{row.get('asset_kind') or 'media'}.bin",
                        "kind": kind}
    raise _MediaFetchError("no_source",
                           "Нет медиа в сообщении или ответе")


async def fetch_media(router, arguments: dict, ctx) -> str:
    from services import media_artifacts as _store

    args = arguments if isinstance(arguments, dict) else {}
    chat_id = _chat_id(ctx)
    if chat_id is None:
        return _error("no_chat", "Не определён текущий чат")
    url = str(args.get("url") or "").strip()
    source = str(args.get("source") or "").strip().lower()
    if not url and not source:
        url = str(getattr(ctx, "resolved_url", "") or "").strip()
    try:
        if source == "reply" or (not url and (
                getattr(ctx, "native_media", None) is not None
                or getattr(ctx, "reply_source_message_id", None)
                or getattr(ctx, "media_target_message_id", None))):
            media = await _load_reply_media(router, ctx)
            source_kind = "reply"
        elif url:
            media = await _download_link_media(router, ctx, url)
            source_kind = "link"
        else:
            return _error("no_source",
                          "Не указана ссылка или сообщение с медиа")
    except _MediaFetchError as exc:
        return _error(exc.reason, exc.message)
    try:
        artifact = await _store.persist_bytes_async(
            chat_id, media["data"], filename=media.get("filename", ""),
            mime=media.get("mime", ""), kind=media.get("kind", ""),
            db=getattr(getattr(router, "deps", None), "db", None))
    except Exception as exc:
        logger.warning("[universal] media persist failed | error=%s",
                       type(exc).__name__)
        return _error("store_failed", "Не удалось сохранить медиа")
    artifact_ref = artifact.as_ref()
    media_ref = artifact.media_ref()
    _publish(ctx, "fetch_media", media=(media_ref,),
             artifacts=(artifact_ref,))
    return _json({
        "status": "ok",
        "source_kind": source_kind,
        "artifact": artifact.as_dict(),
        "artifact_ref": _ar.encode_ref_token(artifact_ref),
        "media_ref": _ar.encode_ref_token(media_ref),
    })


async def send_media(router, arguments: dict, ctx) -> str:
    from services import media_artifacts as _store
    from services import media_send, telegram_send as _tg

    args = arguments if isinstance(arguments, dict) else {}
    if ctx is None or getattr(ctx, "bot", None) is None:
        return _error("unavailable", "Отправка медиа недоступна")
    chat_id = _chat_id(ctx)
    if chat_id is None:
        return _error("no_chat", "Не определён текущий чат")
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

    content = None
    path = None
    artifact = None
    mime = filename = kind = ""
    try:
        if source == "reply":
            fetched = await _load_reply_media(router, ctx)
            content = fetched["data"]
            mime, filename, kind = (fetched["mime"], fetched["filename"],
                                    fetched["kind"])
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
                    return _error("artifact_unavailable",
                                  "Медиа-артефакт не найден в этом чате")
                path = artifact.path
                mime, filename, kind = (artifact.mime, artifact.filename,
                                        artifact.kind)
            elif source in ("auto", "link") and (
                    media_arg.startswith("http://")
                    or media_arg.startswith("https://")):
                fetched = await _download_link_media(router, ctx, media_arg)
                content = fetched["data"]
                mime, filename, kind = (fetched["mime"], fetched["filename"],
                                        fetched["kind"])
            elif source in ("auto", "artifact") and media_arg:
                artifact = _store.load_artifact(media_arg, chat_id=chat_id)
                if artifact is None:
                    return _error("artifact_unavailable",
                                  "Медиа-артефакт не найден в этом чате")
                path = artifact.path
                mime, filename, kind = (artifact.mime, artifact.filename,
                                        artifact.kind)
            elif source == "auto":
                fetched = await _load_reply_media(router, ctx)
                content = fetched["data"]
                mime, filename, kind = (fetched["mime"], fetched["filename"],
                                        fetched["kind"])
            else:
                return _error("no_media", "Не указан источник медиа")
    except _MediaFetchError as exc:
        return _error(exc.reason, exc.message)
    try:
        sent = await media_send.send_media_asset(
            getattr(ctx, "bot"), chat_id, content=content, path=path,
            mime=mime, kind=kind, filename=filename, reply_to=reply_to,
            caption=caption)
    except Exception as exc:
        logger.warning("[universal] send_media failed | chat=%s | error=%s",
                       chat_id, type(exc).__name__)
        return _error("send_failed", "Не удалось отправить медиа")
    if sent is None:
        _tool_result.set_signal(ctx, {
            "status": _tool_result.STATUS_DELIVERY_UNKNOWN,
            "error_code": "delivery_unknown", "retryable": False})
        return _json({"status": "delivery_unknown",
                      "reason": "delivery_unknown",
                      "message": "Отправка медиа не подтверждена Telegram"})
    message_id = _tg.media_message_id(sent)
    if message_id is not None:
        _set_delivery_receipt(ctx, chat_id, message_id, "media_send")
        try:
            ref = _ar.MessageRef(
                ref_id=f"tg:{chat_id}:{message_id}", chat_scope=chat_id,
                origin="telegram", producer="media_send")
            _publish(ctx, "send_media", messages=(ref,))
        except Exception:
            pass
    return _json({
        "status": "success",
        "message_id": message_id,
        "reply_to_message_id": reply_to,
        "kind": kind,
        "mime": mime,
        "artifact": artifact.as_dict() if artifact is not None else None,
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
            aliases=alias_map, text=str(args.get("query") or ""))
    except Exception:
        roster = addrs.AddresseeRoster()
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
        exact_alias_uid: list[int] = []
        needle = token.casefold()
        for uid_key, alias in alias_map.items():
            if str(alias or "").strip().casefold() == needle:
                try:
                    exact_alias_uid.append(int(uid_key))
                except (TypeError, ValueError):
                    pass
        exact_matches: list[Any] = []
        for uid, cand in merged.items():
            keys = {str(cand.name or "").casefold(),
                    str(cand.username or "").casefold(),
                    str(alias_map.get(str(uid)) or "").casefold()}
            keys.update(a.casefold() for a in (cand.aliases or ()))
            keys.discard("")
            if needle in keys:
                exact_matches.append(cand)
        for uid in exact_alias_uid:
            cand = merged.get(uid)
            if cand is not None and cand not in exact_matches:
                exact_matches.append(cand)
        kind = ("username" if (query.startswith("@")
                               or pd.USERNAME_RE.match(token)) else "name")
        try:
            result = await pd.resolve_explicit(
                token, kind, chat_id=chat_id, db=db,
                bot=getattr(ctx, "bot", None))
        except Exception:
            result = pd.ResolutionResult(pd.SOURCE_UNAVAILABLE)
        if result.status == pd.RESOLVED and result.match is not None:
            match = result.match
            candidate = {
                "ref": f"u{match.user_id}", "user_id": int(match.user_id),
                "name": match.name, "username": match.username,
                "aliases": ([alias_map[str(match.user_id)]]
                            if str(match.user_id) in alias_map else []),
                "is_bot": bool(match.is_bot),
                "membership_status": match.membership_status,
                "sources": [match.source or "реестр"],
            }
            return _json({"status": "resolved", "candidate": candidate,
                          "actual_username": result.actual_username})
        if result.status == pd.AMBIGUOUS or len(exact_matches) > 1:
            return _json({
                "status": "ambiguous",
                "candidates": [_candidate_dict(c, alias_map)
                               for c in exact_matches],
                "actual_username": result.actual_username,
                "reason": "multiple_identities",
            })
        if len(exact_matches) == 1 and result.status in (
                pd.UNKNOWN_USER, pd.SOURCE_UNAVAILABLE):
            # Exact unique match from the chat-scoped directory/alias data.
            return _json({
                "status": "resolved",
                "candidate": _candidate_dict(exact_matches[0], alias_map),
                "source": "chat_directory_exact",
            })
        return _json({"status": result.status,
                      "actual_username": result.actual_username,
                      "reason": result.reason})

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


def _validate_value(spec, value) -> Any:
    from services import param_catalog as pc
    inherit = value is None
    if inherit:
        return None
    try:
        normalized = pc.normalize_value(spec.pg_key, value)
    except Exception:
        raise _ConfigError("invalid_value")
    try:
        if not pc._cast_type_ok(spec.type, normalized):
            raise _ConfigError("invalid_value")
    except _ConfigError:
        raise
    except Exception:
        pass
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


async def _write_parameter_core(ctx, key: str, value,
                                scope: str) -> dict:
    from services import access as access_srv
    from services import chat_params
    from services import hot_config as hot
    from services import param_catalog as pc

    spec = pc.get_by_pg_key(key)
    _check_writable_spec(spec)
    inherit = value is None
    if inherit and scope == "global":
        raise _ConfigError("inherit_not_supported")
    normalized = _validate_value(spec, value)
    chat_id = _chat_id(ctx) if scope == "chat" else None
    if scope == "chat" and chat_id is None:
        raise _ConfigError("no_chat")
    if scope == "chat" and not spec.per_chat:
        raise _ConfigError("not_per_chat")
    actor_id, actor, cache = await _actor_access(ctx, chat_id)
    if scope == "global":
        if not getattr(actor, "is_global_admin", False):
            raise _ConfigError("permission_denied", "denied")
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
        return {"status": "success", "key": pg_key, "scope": "global",
                "value": normalized, "previous": previous,
                "source": "global"}
    pg = getattr(cache, "pg", None)
    try:
        db_overrides = await access_srv.db_override_map(pg) if pg else {}
    except Exception:
        db_overrides = {}
    root = await chat_params.get_all_chat_params(chat_id, pg=pg)
    matrix = access_srv.chat_param_matrix(spec.pg_key, db_overrides, root)
    if not access_srv.can_edit_param(actor, matrix):
        raise _ConfigError("permission_denied", "denied")
    old_overrides = dict(root.get("overrides") or {})
    new_overrides = dict(old_overrides)
    previous = old_overrides.get(spec.pg_key)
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
            removed={spec.pg_key} if inherit else frozenset())
    except Exception as exc:
        logger.warning("[universal] chat parameter write failed | key=%s | "
                       "error=%s", spec.pg_key, type(exc).__name__)
        raise _ConfigError("write_failed", "unavailable") from exc
    stored_overrides = dict((new_root or {}).get("overrides") or {})
    if inherit:
        if spec.pg_key in stored_overrides:
            raise _ConfigError("write_unverified")
        value_out, source = await chat_params.get_chat_param_sourced(
            chat_id, spec.pg_key, default=_catalog_default(spec))
        return {"status": "success", "key": spec.pg_key, "scope": "chat",
                "value": value_out, "inherited": True,
                "previous": previous, "source": source}
    if stored_overrides.get(spec.pg_key) != normalized:
        raise _ConfigError("write_unverified")
    return {"status": "success", "key": spec.pg_key, "scope": "chat",
            "value": normalized, "previous": previous, "source": "chat"}


async def get_parameters(router, arguments: dict, ctx) -> str:
    from services import access as access_srv
    from services import chat_params
    from services import hot_config as hot
    from services import param_catalog as pc

    args = arguments if isinstance(arguments, dict) else {}
    chat_id = _chat_id(ctx)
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
    if not keys and not category and not group:
        groups = [
            {"id": g.id, "category": g.category, "title": g.title_ru,
             "description": g.description}
            for g in pc.GROUPS
        ]
        return _json({
            "status": "ok",
            "categories": list(pc.CATEGORIES),
            "groups": groups,
            "usage": ("pass canonical keys, category or group to read "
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
        for spec in pc.REGISTRY.values():
            if spec.category is None or spec.hidden:
                continue
            if category and spec.category != category:
                continue
            if group and spec.group != group:
                continue
            specs.append((spec.pg_key, spec))
    entries: list[dict] = []
    denied: list[str] = []
    for key, spec in specs:
        if spec is None:
            entries.append({"key": key, "error": "unknown_key"})
            continue
        matrix = access_srv.chat_param_matrix(
            spec.pg_key, db_overrides, root if chat_id is not None else None)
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
    args = arguments if isinstance(arguments, dict) else {}
    if "value" not in args:
        return _json({"status": "error", "reason": "missing_value"})
    key = str(args.get("key") or "").strip()
    if not key:
        return _json({"status": "error", "reason": "missing_key"})
    scope = str(args.get("scope") or "chat").strip().lower()
    if scope not in ("chat", "global"):
        return _json({"status": "error", "reason": "invalid_scope"})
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
    args = arguments if isinstance(arguments, dict) else {}
    action = str(args.get("action") or "list").strip().lower()
    if action not in ("list", "get"):
        return _error("invalid_action", "Действие должно быть list или get")
    chat_id = _chat_id(ctx)
    module_id = str(args.get("module_id") or "").strip()
    if action == "get":
        spec = mr.MODULE_REGISTRY.get(module_id)
        if spec is None:
            return _error("unknown_module", "Модуль не найден")
        data = _module_spec_dict(spec)
        data["state"] = await _module_state(module_id, chat_id)
        return _json({"status": "ok", "module": data})
    modules = []
    for spec in sorted(mr.MODULE_REGISTRY.values(),
                       key=lambda s: (s.catalog_order or 10_000, s.id)):
        if spec.visibility == "hidden":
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
    if spec.gate_feature and spec.gate_feature in fg.ALL_GATED_FEATURES:
        try:
            actor_id, actor, cache = await _actor_access(ctx, chat_id)
        except _ConfigError as exc:
            return _json({"status": exc.status, "reason": exc.reason})
        try:
            can_read, can_edit = fg.gate_authorization(
                actor, spec.gate_feature, chat_id)
        except Exception:
            can_read, can_edit = None, None
        if not can_edit:
            return _json({"status": "denied", "reason": "permission_denied",
                          "module_id": module_id})
        value = (None if state_req == "inherit"
                 else state_req == "on")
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
        return _json({
            "status": "success", "module_id": module_id,
            "state": state_req,
            "module_state": await _module_state(module_id, chat_id),
        })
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
        return _json({
            "status": "success", "module_id": module_id,
            "state": state_req,
            "parameter": result,
            "module_state": await _module_state(module_id, chat_id),
        })
    return _error("unsupported_module",
                  "Модуль не имеет канонической точки управления")


__all__ = [
    "send_message", "fetch_media", "send_media", "resolve_participants",
    "get_parameters", "set_parameter", "get_behavior_modules",
    "set_behavior_module",
]
