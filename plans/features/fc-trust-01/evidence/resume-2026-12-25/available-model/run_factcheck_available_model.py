#!/usr/bin/env python3
"""P0-R05-FC §5 acceptance runner with available agent model (bridge LLM).

Real product path:
  natural Telegram-like message -> handlers.factcheck -> services.factcheck_orchestrator.run_factcheck
  -> semantic scope / retrieval planner / controlled search -> SafeFetcher seam -> evidence
  -> temporal analytical/verbalize/writer verification stages -> renderer -> virtual Telegram delivery.

Simulated external environment only:
  - LLM decisions are authored by the available agent model from real product prompts
    and replayed deterministically via responses/<case>.responses.jsonl;
  - web search provider responses and fetched article bytes come from saved public
    source snapshots under materials/ (metadata + SHA256 in sources_metadata.json);
  - Telegram transport, chat state and clock are the existing isolated virtual stand.

No product handlers, orchestrator, service, planner, renderer or delivery logic is stubbed.
"""
from __future__ import annotations

import argparse
import asyncio
import dataclasses
import hashlib
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
os.environ.setdefault("TAVILY_API_KEY", "simulated-test-key-not-real")

RUN_DATE = datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc)
RUN_TS = RUN_DATE.timestamp()
PENDING_EXIT_CODE = 42
DEFAULT_CHAT_ID = -1005778012842
DEFAULT_CHAT_TITLE = "Виртуальная тестовая"
EVIDENCE_DIR = Path(__file__).resolve().parent
REPO_ROOT = EVIDENCE_DIR
for _candidate in (EVIDENCE_DIR, *EVIDENCE_DIR.parents):
    if (_candidate / "services").is_dir() and (_candidate / "handlers").is_dir():
        REPO_ROOT = _candidate
        break


class BridgeMissingResponse(BaseException):
    pass


def _json_safe(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def _row_dict(row: Any) -> dict[str, Any]:
    if row is None:
        return {}
    if isinstance(row, dict):
        return dict(row)
    try:
        return {k: row[k] for k in row.keys()}
    except Exception:
        return _json_safe(row)


async def _select(db: Any, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    cursor = await db.db.execute(sql, params)
    rows = await cursor.fetchall()
    return [_row_dict(r) for r in rows]


async def _table_exists(db: Any, name: str) -> bool:
    try:
        cursor = await db.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            (name,))
        return await cursor.fetchone() is not None
    except Exception:
        return False


def _parse_json_field(row: dict[str, Any], key: str) -> None:
    raw = row.get(key)
    if isinstance(raw, str) and raw.strip():
        try:
            row[key] = json.loads(raw)
        except Exception:
            pass


class ControlledConfigCache:
    def __init__(self, values: dict[str, Any]):
        self.values = dict(values)

    def get(self, key, default=None):
        return self.values.get(key, default)

    def get_role(self, telegram_id: int):
        return None

    def roles(self) -> dict:
        return {}

    def get_permissions(self, role_name: str):
        return None

    def get_permissions_by_telegram_id(self, telegram_id: int):
        return None


class FileBridgeLLM:
    """Agent-in-the-loop LLM seam: records every real product prompt and
    returns the agent-authored response from JSONL (or exits 42 and writes
    pending JSON when the next response is not authored yet)."""

    def __init__(self, *, case_id: str, responses_path: Path,
                 pending_path: Path, transcript_path: Path,
                 allow_pending: bool):
        self.case_id = case_id
        self.responses_path = Path(responses_path)
        self.pending_path = Path(pending_path)
        self.transcript_path = Path(transcript_path)
        self.allow_pending = allow_pending
        self.responses = self._load_responses()
        self.index = 0
        self.transcript: list[dict[str, Any]] = []

    def _load_responses(self) -> list[dict[str, Any]]:
        if not self.responses_path.exists():
            return []
        out: list[dict[str, Any]] = []
        for no, line in enumerate(
                self.responses_path.read_text(encoding="utf-8").splitlines(),
                start=1):
            line = line.strip()
            if not line:
                continue
            item = json.loads(line)
            if not isinstance(item, dict) or "response" not in item:
                raise ValueError(f"{self.responses_path}:{no}: bad record")
            out.append(item)
        return out

    def _write_transcript(self) -> None:
        self.transcript_path.parent.mkdir(parents=True, exist_ok=True)
        self.transcript_path.write_text(json.dumps({
            "case_id": self.case_id,
            "responses_file": str(self.responses_path),
            "calls": self.transcript,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def _write_pending(self, request: dict[str, Any]) -> None:
        self.pending_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "request": request,
            "next_index": self.index,
            "responses_file": str(self.responses_path),
            "model": {
                "provider": "DeepSeek V4.1 Flash",
                "model": "deepseek-flash",
                "method": "agent-in-the-loop (DeepSeek V4.1 Flash in this session)",
            },
        }
        self.pending_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")

    async def generate(self, messages, temperature=None, chat_id=None,
                       module=None, step=None, correlation_id=None, **kwargs):
        request = {
            "index": self.index,
            "case_id": self.case_id,
            "step": step,
            "module": module,
            "chat_id": chat_id,
            "correlation_id": correlation_id,
            "messages": _json_safe(messages),
            "kwargs": _json_safe(kwargs),
        }
        if self.index >= len(self.responses):
            self._write_pending(request)
            self._write_transcript()
            if self.allow_pending:
                print(f"PENDING step={step} index={self.index} "
                      f"path={self.pending_path}", flush=True)
                os._exit(PENDING_EXIT_CODE)
            raise BridgeMissingResponse(
                f"{self.case_id}: missing response at index {self.index} "
                f"step={step}")
        rec = self.responses[self.index]
        if int(rec.get("index", self.index)) != self.index:
            raise BridgeMissingResponse(
                f"{self.case_id}: response index mismatch at {self.index}")
        if rec.get("step") not in (None, step):
            raise BridgeMissingResponse(
                f"{self.case_id}: step mismatch at {self.index}: "
                f"recorded={rec.get('step')} actual={step}")
        response = str(rec["response"])
        self.transcript.append({"request": request, "response": response})
        self.index += 1
        self._write_transcript()
        return response

    async def close(self) -> None:
        return None


def append_answer(case_id: str, answer_file: Path,
                  responses_dir: Path, work_dir: Path) -> None:
    pending_path = work_dir / f"pending-{case_id}.json"
    if not pending_path.is_file():
        raise SystemExit(f"no pending request at {pending_path}")
    pending = json.loads(pending_path.read_text(encoding="utf-8"))
    request = pending["request"]
    answer = Path(answer_file).read_text(encoding="utf-8")
    responses_path = responses_dir / f"{case_id}.responses.jsonl"
    responses_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "index": int(request["index"]),
        "case_id": case_id,
        "step": request.get("step"),
        "module": request.get("module"),
        "response": answer,
    }
    with responses_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    pending_path.unlink(missing_ok=True)
    print(f"APPENDED {case_id} index={record['index']} step={record['step']}")


def _load_material_metadata(scenario_dir: Path) -> dict[str, dict]:
    for cand in (scenario_dir / "sources_metadata.json",
                 scenario_dir / "materials" / "sources_metadata.json"):
        if cand.is_file():
            data = json.loads(cand.read_text(encoding="utf-8"))
            return {
                str(item["file"]): dict(item)
                for item in (data.get("materials") or ())
                if isinstance(item, dict) and item.get("file")
            }
    return {}


def _norm_url(url: str) -> str:
    return str(url or "").strip().rstrip("/").lower()


class ControlledSearch:
    """Deterministic external search provider over saved public materials.

    Matches query tokens against material metadata (title/snippet/provenance/
    keywords) — no case IDs, expected answers or phrase-specific branches.
    """

    def __init__(self, materials_dir: Path, metadata: dict[str, dict],
                 calls: list[dict[str, Any]]):
        self.materials_dir = Path(materials_dir)
        self.metadata = metadata
        self.calls = calls

    @staticmethod
    def _tokens(text: str) -> set[str]:
        return {
            tok for tok in re.findall(r"[a-zа-яё0-9]{3,}", str(text).lower())
        }

    def _score(self, query: str, item: dict[str, Any]) -> float:
        q = str(query).lower()
        q_tokens = self._tokens(q)
        keywords = [str(k) for k in (item.get("keywords") or ())]
        title = str(item.get("title") or "")
        snippet = str(item.get("snippet") or item.get("excerpt") or "")
        body = " ".join((title, snippet, str(item.get("provenance") or "")))
        score = 0.0
        for kw in keywords:
            kwl = kw.lower()
            if kwl and kwl in q:
                score += 7.0
            ktoks = self._tokens(kwl)
            if ktoks and ktoks <= q_tokens:
                score += 4.0
            elif ktoks:
                overlap = len(ktoks & q_tokens)
                if overlap:
                    score += 1.5 * overlap / len(ktoks)
        btoks = self._tokens(body)
        overlap = btoks & q_tokens
        if overlap:
            score += 0.8 * len(overlap)
        # Date-specific evidence gets extra specificity when query names date.
        for token in re.findall(r"\d{2,4}[./-]\d{1,2}[./-]\d{2,4}|\b20\d{2}\b", q):
            if token in body.lower():
                score += 2.0
        return score

    async def search(self, query, max_symbols=None, relevance_terms=None,
                     timeout_budget=None, trace=None, **kwargs):
        q = str(query or "")
        scored = []
        for fname, item in self.metadata.items():
            if not (self.materials_dir / fname).is_file():
                continue
            if fname.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):
                continue
            score = self._score(q, item)
            if score >= 4.0:
                scored.append((score, fname, item))
        scored.sort(key=lambda row: (-row[0], row[1]))
        # When a query names explicit calendar dates, a search provider should
        # prefer documents that actually mention one of those dates rather
        # than another same-titled snapshot for a different day.
        explicit_dates = set(re.findall(
            r"\b\d{1,2}\.\d{1,2}\.\d{4}\b|\b\d{4}-\d{2}-\d{2}\b", q))
        if explicit_dates:
            filtered = []
            for score, fname, item in scored:
                hay = " ".join(str(item.get(k) or "") for k in (
                    "title", "snippet", "excerpt", "provenance",
                    "source_date", "url")).lower()
                if any(d.lower() in hay for d in explicit_dates):
                    filtered.append((score, fname, item))
            if filtered:
                scored = filtered
        selected = scored[:6]
        blocks = []
        for _score, fname, item in selected:
            lines = [str(item.get("title") or fname),
                     str(item.get("snippet") or item.get("excerpt") or "").strip()]
            date_raw = str(item.get("source_date") or "")
            m = re.search(r"\d{4}-\d{2}-\d{2}", date_raw)
            if m:
                lines.append(f"дата публикации: {m.group(0)}")
            lines.append(str(item.get("url") or ""))
            blocks.append("\n".join(lines))
        text = "\n\n".join(blocks)
        rec = {
            "provider": "controlled_search",
            "query": q,
            "max_symbols": max_symbols,
            "relevance_terms": relevance_terms,
            "timeout_budget": timeout_budget,
            "returned_urls": [str(item.get("url") or "") for _, _, item in selected],
            "returned_files": [fname for _, fname, _ in selected],
            "out_chars": len(text),
        }
        self.calls.append(rec)
        if isinstance(trace, dict):
            trace.update({
                "provider": "controlled_search",
                "reason": "ok",
                "attempts": [{
                    "provider": "controlled_search",
                    "outcome": "ok" if text else "empty",
                    "reason": "ok" if text else "empty_results",
                    "latency_ms": 1,
                }],
            })
        return text

    async def search_relevant(self, *args, **kwargs):
        return await self.search(*args, **kwargs)

    async def close(self) -> None:
        return None


class RecordingSearch:
    def __init__(self, inner: Any, calls: list[dict[str, Any]]):
        self._inner = inner
        self._calls = calls

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    async def _call(self, method: str, args: tuple, kwargs: dict) -> Any:
        query = args[0] if args else kwargs.get("query")
        trace = kwargs.get("trace")
        rec: dict[str, Any] = {"method": method, "query": str(query or "")}
        started = time.monotonic()
        try:
            raw = await getattr(self._inner, method)(*args, **kwargs)
        except Exception as exc:
            rec.update({"status": "error", "error_type": type(exc).__name__,
                        "reason": str(getattr(exc, "reason", "") or ""),
                        "duration_ms": int((time.monotonic() - started) * 1000)})
            if isinstance(trace, dict):
                rec["trace"] = _json_safe(trace)
            self._calls.append(rec)
            raise
        rec.update({"status": "ok", "out_chars": len(str(raw or "")),
                    "duration_ms": int((time.monotonic() - started) * 1000)})
        if isinstance(trace, dict):
            rec["trace"] = _json_safe(trace)
        self._calls.append(rec)
        return raw

    async def search(self, *args: Any, **kwargs: Any) -> Any:
        return await self._call("search", args, kwargs)

    async def search_relevant(self, *args: Any, **kwargs: Any) -> Any:
        return await self._call("search_relevant", args, kwargs)

    async def close(self) -> None:
        close = getattr(self._inner, "close", None)
        if close is not None:
            await close()


def install_fetch(metadata: dict[str, dict], materials_dir: Path,
                  calls: list[dict[str, Any]]) -> Any:
    from services.safe_fetch import SafeFetcher, SafeFetchText, SafeFetchError

    original = SafeFetcher.fetch_text
    url_map = {}
    for fname, item in metadata.items():
        url = str(item.get("url") or "")
        if not url:
            continue
        key = _norm_url(url)
        if fname.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")) and key in url_map:
            continue
        url_map[key] = (fname, item)

    async def controlled(self, url: str, *args: Any, **kwargs: Any):
        started = time.monotonic()
        rec = {"url": str(url)}
        entry = url_map.get(_norm_url(url))
        if entry is None:
            rec.update({"status": "not_found",
                        "duration_ms": int((time.monotonic() - started) * 1000)})
            calls.append(rec)
            raise SafeFetchError("controlled_material_not_found", "fetch",
                                 f"no saved public material for {url}")
        fname, item = entry
        path = materials_dir / fname
        raw = path.read_bytes()
        encoding = str(item.get("encoding") or "utf-8")
        if encoding.lower() in ("cp1251", "windows-1251"):
            encoding = "cp1251"
        text = raw.decode(encoding, errors="replace")
        rec.update({
            "status": "ok",
            "file": fname,
            "url": str(item.get("url") or url),
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "encoding": encoding,
            "duration_ms": int((time.monotonic() - started) * 1000),
        })
        calls.append(rec)
        return SafeFetchText(text, status_code=200, final_url=str(url))

    SafeFetcher.fetch_text = controlled  # type: ignore[method-assign]
    return original


def install_telegram_recorder(stack: Any, calls: list[dict[str, Any]]) -> None:
    session = stack.bot.session
    original = session.make_request

    async def make_request(bot: Any, method: Any,
                           timeout: float | None = None) -> Any:
        name = type(method).__name__
        if name == "SendChatAction":
            calls.append({"method": name,
                          "chat_id": getattr(method, "chat_id", None),
                          "action": str(getattr(method, "action", "") or "")})
            return True
        if name == "SetMessageReaction":
            calls.append({
                "method": name,
                "chat_id": getattr(method, "chat_id", None),
                "message_id": getattr(method, "message_id", None),
                "reaction": _json_safe(getattr(method, "reaction", None)),
            })
            return True
        result = await original(bot, method, timeout=timeout)
        if name in ("SendMessage", "SendRichMessage", "EditMessageText",
                    "EditMessageCaption"):
            rec: dict[str, Any] = {"method": name}
            for field in ("chat_id", "message_id", "text", "caption",
                          "parse_mode", "reply_to_message_id"):
                if hasattr(method, field):
                    value = getattr(method, field)
                    if value is not None:
                        rec[field] = (int(value) if field in
                                      ("chat_id", "message_id",
                                       "reply_to_message_id")
                                      else str(value))
            if hasattr(method, "reply_parameters"):
                rp = _json_safe(getattr(method, "reply_parameters", None))
                if rp:
                    rec["reply_parameters"] = rp
            markup = _json_safe(getattr(method, "reply_markup", None))
            if markup:
                rec["reply_markup"] = markup
            sent_id = getattr(result, "message_id", None)
            if sent_id is not None:
                rec["sent_message_id"] = int(sent_id)
            calls.append(rec)
        return result

    session.make_request = make_request  # type: ignore[method-assign]


def prepare_dispatcher() -> Any:
    from aiogram import Dispatcher
    from handlers.direct_chat import direct_chat_router
    from handlers.factcheck import factcheck_router
    from handlers.shop_panel import shop_panel_router
    from handlers.shop_votes import shop_votes_router
    from handlers.summary import summary_observer_router
    from tests.support import vote_simulation as vs_base

    dp = Dispatcher()
    for router in (summary_observer_router, factcheck_router,
                   direct_chat_router, shop_panel_router, shop_votes_router):
        dp.include_router(router)
    vs_base._DISPATCHER = dp
    return dp


def _participants(case: dict[str, Any], vts: Any) -> list[Any]:
    raw = case.get("participants")
    if not raw:
        return [
            vts.VirtualParticipant(9001, "owner", first_name="Владелец",
                                   username="owner"),
            vts.VirtualParticipant(7001, "member", first_name="Пользователь",
                                   username="user7001"),
            vts.VirtualParticipant(7101, "member", first_name="Друг",
                                   username="friend7101"),
            vts.VirtualParticipant(30000, "bot", first_name="Бот",
                                   username="adminbot"),
        ]
    out = []
    for idx, (uid, info) in enumerate(raw.items()):
        out.append(vts.VirtualParticipant(
            int(uid),
            str(info.get("role") or ("owner" if idx == 0 else "member")),
            first_name=str(info.get("first_name") or f"U{uid}"),
            last_name=str(info.get("last_name") or ""),
            username=info.get("username"),
            nickname=str(info.get("nickname") or "")))
    return out


def _user(msg: dict[str, Any]) -> Any:
    from aiogram.types import User
    return User(id=int(msg["sender"]), is_bot=False,
                first_name=str(msg.get("first_name") or f"U{msg['sender']}"),
                last_name=str(msg.get("last_name") or ""),
                username=msg.get("username"))


def _forward_origin(spec: Any, date: datetime) -> Any:
    if not spec:
        return None
    from aiogram.types import (
        Chat, MessageOriginChannel, MessageOriginChat, MessageOriginHiddenUser,
        MessageOriginUser, User,
    )
    kind = str(spec.get("type") or spec.get("kind") or "user")
    origin_date = date - timedelta(seconds=int(spec.get("ago_seconds", 0) or 0))
    if kind == "hidden":
        return MessageOriginHiddenUser(
            date=origin_date,
            sender_user_name=str(spec.get("name") or "Автор"))
    if kind == "chat":
        return MessageOriginChat(
            date=origin_date,
            sender_chat=Chat(id=int(spec.get("chat_id") or -1007000000001),
                             type="channel",
                             title=str(spec.get("title") or "Канал")))
    if kind == "channel":
        return MessageOriginChannel(
            date=origin_date,
            chat=Chat(id=int(spec.get("chat_id") or -1007000000001),
                      type="channel",
                      title=str(spec.get("title") or "Канал")),
            message_id=int(spec.get("message_id") or 1),
            author_signature=spec.get("author_signature"))
    return MessageOriginUser(
        date=origin_date,
        sender_user=User(id=int(spec.get("user_id") or 880001), is_bot=False,
                         first_name=str(spec.get("name") or "Автор"),
                         username=spec.get("username")))


def _resolve_photo_asset(raw: dict[str, Any], scenario_dir: Path,
                         metadata: dict[str, dict]) -> dict[str, Any] | None:
    if raw.get("photo") is None and raw.get("photo_path") is None:
        return None
    spec = raw.get("photo") if raw.get("photo") is not None else raw.get("photo_path")
    expected = str(raw.get("photo_sha256") or "").strip().lower()
    declared_mime = ""
    if isinstance(spec, str):
        path_text = spec.strip()
    elif isinstance(spec, dict):
        path_text = str(spec.get("path") or spec.get("photo_path") or "").strip()
        expected = str(spec.get("sha256") or spec.get("photo_sha256")
                       or expected).strip().lower()
        declared_mime = str(spec.get("mime") or spec.get("mime_type") or "")
    else:
        raise ValueError("photo spec must be path or object")
    path = Path(path_text).expanduser()
    if not path.is_absolute():
        path = scenario_dir / path
    data = path.read_bytes()
    actual_sha = hashlib.sha256(data).hexdigest()
    entry = metadata.get(path.name) or {}
    if not expected:
        expected = str(entry.get("sha256") or "").strip().lower()
    if expected != actual_sha:
        raise ValueError(f"photo hash mismatch {path_text}: {expected} != {actual_sha}")
    if entry.get("bytes") is not None and int(entry["bytes"]) != len(data):
        raise ValueError(f"photo size mismatch {path_text}")
    from services import mca_vision
    image = mca_vision.validate_image_bytes(data, declared_mime=declared_mime)
    return {
        "path_label": path_text,
        "filename": path.name,
        "resolved_path": str(path.resolve()),
        "data": data,
        "sha256": actual_sha,
        "bytes": len(data),
        "mime": image.mime,
        "width": int(image.width),
        "height": int(image.height),
    }


def _photo_size(asset: dict[str, Any] | None) -> Any:
    if not asset:
        return None
    from aiogram.types import PhotoSize
    digest = str(asset["sha256"])[:16]
    return [PhotoSize(file_id=f"virtual-photo-{digest}",
                      file_unique_id=f"vphoto-{digest}",
                      width=int(asset["width"]),
                      height=int(asset["height"]),
                      file_size=int(asset["bytes"]))]


def _build_message(raw: dict[str, Any], *, chat_id: int, chat_title: str,
                   message_id: int, date: datetime, reply_to: Any = None,
                   photo_asset: dict[str, Any] | None = None) -> Any:
    from aiogram.types import Chat, Message
    text = raw.get("text")
    caption = raw.get("caption")
    if (raw.get("photo") is not None or raw.get("photo_path") is not None) \
            and photo_asset is None:
        raise ValueError("photo fields require validated asset")
    kwargs: dict[str, Any] = {
        "message_id": int(message_id),
        "date": date,
        "chat": Chat(id=int(chat_id), type="supergroup", title=chat_title),
        "from_user": _user(raw),
        "text": str(text) if text is not None else None,
        "caption": str(caption) if caption is not None else None,
        "reply_to_message": reply_to,
        "forward_origin": _forward_origin(raw.get("forward_origin"), date),
    }
    photo = _photo_size(photo_asset)
    if photo:
        kwargs["photo"] = photo
    if raw.get("media_group_id"):
        kwargs["media_group_id"] = str(raw["media_group_id"])
    return Message(**kwargs)


def _register_virtual_photo(stack: Any, message: Any,
                            photo_asset: dict[str, Any], case_id: str) -> dict[str, Any]:
    photo = message.photo[-1] if getattr(message, "photo", None) else None
    if photo is None:
        raise ValueError("photo asset without PhotoSize")
    file_path = (f"photos/{case_id}-{int(message.message_id)}-"
                 f"{str(photo_asset['sha256'])[:12]}.png")
    stack.session.register_file(str(photo.file_id), photo_asset["data"],
                                file_path=file_path,
                                mime=str(photo_asset["mime"]))
    return {"file_id": str(photo.file_id), "file_path": file_path,
            "mime": str(photo_asset["mime"]),
            "size": len(photo_asset["data"]),
            "sha256": str(photo_asset["sha256"])}


async def _persist_message(stack: Any, message: Any, aliases: Any) -> bool:
    from handlers import summary as summary_mod
    from services import message_identity
    try:
        await summary_mod.summary_observer(message)
    except Exception:
        pass
    try:
        row = await stack.db.get_smart_message_by_tg_id(
            int(message.chat.id), int(message.message_id))
    except Exception:
        row = None
    if row is not None:
        return True
    try:
        user = message.from_user
        media_type = summary_mod._detect_media_type(message)
        now = int(stack.clock["now"])
        origin = getattr(message, "forward_origin", None)
        origin_fields = summary_mod._extract_origin_fields(origin) if origin else {}
        reply_msg = getattr(message, "reply_to_message", None)
        reply_author_id = (getattr(getattr(reply_msg, "from_user", None), "id", None)
                           if reply_msg is not None else None)
        quote = summary_mod._extract_quote_fields(message)
        author = aliases.resolve(
            user.id, nickname=summary_mod._build_nickname(user),
            username=getattr(user, "username", None)) if aliases is not None \
            else (getattr(user, "first_name", "") or f"U{user.id}")
        fwd_source = (summary_mod._extract_forward_source(origin)
                      if origin is not None else None)
        await message_identity.save_live_message(
            stack.db, user_id=user.id, chat_id=message.chat.id,
            text=message.text, caption=message.caption, timestamp=now,
            sent_at=int(message.date.timestamp()), ingested_at=now,
            media_type=media_type, author_name=author,
            is_forward=origin is not None, forward_source=fwd_source or "",
            tg_message_id=message.message_id,
            media_ref=summary_mod._media_ref(message, media_type),
            reply_to_id=(reply_msg.message_id if reply_msg is not None else None),
            reply_to_author_id=reply_author_id,
            quote_text=quote["quote_text"],
            quote_author_id=quote["quote_author_id"],
            quote_position=quote["quote_position"],
            quote_is_manual=quote["quote_is_manual"],
            quote_entities=quote["quote_entities"],
            sender_chat_id=getattr(getattr(message, "sender_chat", None), "id", None),
            media_group_id=getattr(message, "media_group_id", None),
            **origin_fields)
        return True
    except Exception:
        return False


async def _register_photo_for_factcheck(stack: Any, message: Any,
                                        photo_asset: dict[str, Any]) -> dict[str, Any]:
    """Register intake asset and let product resolve Vision readiness.

    We do NOT call an external Vision provider. In this isolated run Vision
    capability is absent/unavailable; we reproduce the real intake asset
    registration and record actual product state after prepare_images_ready.
    """
    from services import mca_vision
    meta: dict[str, Any] = {"message_id": int(message.message_id),
                            "photo_file": photo_asset["filename"],
                            "sha256": photo_asset["sha256"]}
    try:
        asset_ids = await mca_vision.register_intake_assets(stack.db, message)
        meta["registered_asset_ids"] = list(asset_ids or [])
    except Exception as exc:
        meta["register_error"] = f"{type(exc).__name__}: {exc}"
    return meta


async def run_case(case: dict[str, Any], *, allow_pending: bool,
                   responses_dir: Path, work_dir: Path,
                   transcript_dir: Path, results_dir: Path,
                   materials_dir: Path, scenario_base_dir: Path,
                   metadata: dict[str, dict]) -> dict[str, Any]:
    from tests.support import virtual_telegram_sim as vts
    from services.summary_aliases import AliasResolver
    from services.summary_memory import MemoryManager
    from services.factcheck_service import FactCheckService
    from handlers import factcheck as factcheck_mod
    from handlers import summary as summary_mod
    from services import hot_config as hot
    from services import chat_clock
    from config.settings import settings

    # Controlled clock for the product's canonical chat-time renderer: the
    # simulation runs at the fixed acceptance date 2026-12-21 12:00 UTC, same
    # instant as the virtual Telegram clock and patched time.time().
    if not getattr(chat_clock, "_p0_fixed_snapshot_wrapped", False):
        _orig_snapshot = chat_clock.snapshot

        async def _fixed_snapshot(chat_id, *, at_utc=None, clock=None):
            return await _orig_snapshot(chat_id, at_utc=(at_utc or RUN_DATE),
                                        clock=clock)

        chat_clock.snapshot = _fixed_snapshot
        chat_clock._p0_fixed_snapshot_wrapped = True

    case_id = str(case["id"])
    chat_id = int(case.get("chat_id") or DEFAULT_CHAT_ID)
    chat_title = str(case.get("chat_title") or DEFAULT_CHAT_TITLE)
    seed = int(case.get("seed", 0))
    now = RUN_DATE
    participants = _participants(case, vts)

    llm_calls: list[dict[str, Any]] = []
    search_calls: list[dict[str, Any]] = []
    fetch_calls: list[dict[str, Any]] = []
    telegram_calls: list[dict[str, Any]] = []

    responses_path = responses_dir / f"{case_id}.responses.jsonl"
    pending_path = work_dir / f"pending-{case_id}.json"
    transcript_path = transcript_dir / f"{case_id}.transcript.json"
    llm = FileBridgeLLM(case_id=case_id, responses_path=responses_path,
                        pending_path=pending_path,
                        transcript_path=transcript_path,
                        allow_pending=allow_pending)

    tmpdir = tempfile.mkdtemp(prefix=f"p0fc-{case_id}-", dir=str(work_dir))
    stack = None
    original_fetch = None
    report: dict[str, Any] = {
        "case_id": case_id,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "run_date": RUN_DATE.isoformat(),
        "status": "running",
        "errors": [],
        "photo_registration": [],
    }
    try:
        hot.set_config_cache(ControlledConfigCache({
            "keys.tavily_api_key": "simulated-test-key-not-real",
            "keys.exa_api_key": "",
        }))
        stack = await vts.build_stack(
            Path(tmpdir), price=0, member_count=len(participants),
            participants=participants, seed=seed, strict=True, now=now)
        install_telegram_recorder(stack, telegram_calls)

        aliases = AliasResolver(str(hot.get(
            "limits.summary_aliases",
            getattr(settings, "SUMMARY_ALIASES", "{}"))))
        summary_mod.setup_summary(None, stack.db, aliases, stack.bot.id)
        memory = MemoryManager(stack.db, llm, aliases=aliases)
        aggregator = RecordingSearch(
            ControlledSearch(materials_dir, metadata, search_calls),
            search_calls)
        service = FactCheckService(aggregator, llm, memory=memory,
                                   tool_router=None)
        factcheck_mod.setup_factcheck(service, stack.db)
        original_fetch = install_fetch(metadata, materials_dir, fetch_calls)

        history_refs: dict[int, Any] = {}
        for idx, raw in enumerate(case.get("history") or []):
            msg_id = int(raw.get("message_id") or (1000 + idx))
            ago = int(raw.get("ago_seconds") or (600 - idx * 10))
            msg_date = now - timedelta(seconds=ago)
            reply_to = history_refs.get(raw.get("reply_to_message_id"))
            asset = _resolve_photo_asset(raw, scenario_base_dir, metadata)
            msg = _build_message(raw, chat_id=chat_id, chat_title=chat_title,
                                 message_id=msg_id, date=msg_date,
                                 reply_to=reply_to, photo_asset=asset)
            if asset is not None:
                _register_virtual_photo(stack, msg, asset, case_id)
                report["photo_registration"].append(
                    await _register_photo_for_factcheck(stack, msg, asset))
            await _persist_message(stack, msg, aliases)
            history_refs[msg_id] = msg

        turn_refs: dict[int, Any] = dict(history_refs)
        next_turn_id = 5000
        for raw in case.get("turns") or []:
            msg_id = int(raw.get("message_id") or next_turn_id)
            next_turn_id = max(next_turn_id, msg_id) + 1
            reply_to = turn_refs.get(raw.get("reply_to_message_id"))
            asset = _resolve_photo_asset(raw, scenario_base_dir, metadata)
            msg = _build_message(raw, chat_id=chat_id, chat_title=chat_title,
                                 message_id=msg_id, date=now,
                                 reply_to=reply_to, photo_asset=asset)
            if asset is not None:
                _register_virtual_photo(stack, msg, asset, case_id)
                report["photo_registration"].append(
                    await _register_photo_for_factcheck(stack, msg, asset))
            await _persist_message(stack, msg, aliases)
            turn_refs[msg_id] = msg
            try:
                await stack.feed(message=msg)
            except Exception as exc:
                report["errors"].append({"phase": "feed",
                                         "error_type": type(exc).__name__,
                                         "message": str(exc)[:500]})
                raise

        runs_raw = await _select(
            stack.db,
            "SELECT * FROM mca_factcheck_runs WHERE chat_id = ? "
            "ORDER BY created_at, run_id", (chat_id,))
        for row in runs_raw:
            for field in ("stage_trace", "claim_span", "attribution",
                          "date_uncertainty", "evaluated_period",
                          "verdict_uncertainty"):
                _parse_json_field(row, field)
        run_ids = [str(r.get("run_id")) for r in runs_raw if r.get("run_id")]
        evidence_rows: list[dict[str, Any]] = []
        if run_ids:
            ph = ",".join("?" for _ in run_ids)
            evidence_rows = await _select(
                stack.db,
                f"SELECT * FROM mca_factcheck_evidence WHERE run_id IN ({ph}) "
                "ORDER BY run_id, evidence_id", tuple(run_ids))
        outputs = await _select(
            stack.db,
            "SELECT * FROM mca_bot_outputs WHERE chat_id = ? ORDER BY output_id",
            (chat_id,))
        events = (await _select(
            stack.db,
            "SELECT * FROM mca_events WHERE chat_id = ? ORDER BY id",
            (chat_id,))) if await _table_exists(stack.db, "mca_events") else []
        provenance_refs = (await _select(
            stack.db, "SELECT * FROM mca_source_refs ORDER BY source_ref_id")
            if await _table_exists(stack.db, "mca_source_refs") else [])
        provenance_links = (await _select(
            stack.db, "SELECT * FROM mca_evidence_links ORDER BY link_id")
            if await _table_exists(stack.db, "mca_evidence_links") else [])
        for link in provenance_links:
            _parse_json_field(link, "checks_json")

        delivered_chunks = [str(call["text"]) for call in telegram_calls
                            if call.get("method") == "SendMessage"
                            and call.get("text")]
        try:
            from services.factcheck_renderer import visible_text
            visible = [visible_text(chunk) for chunk in delivered_chunks]
        except Exception:
            visible = delivered_chunks
        delivered_text = "\n\n".join(visible).strip()
        delivered_raw = "\n\n".join(delivered_chunks).strip()

        report.update({
            "status": "completed",
            "finished_at_utc": datetime.now(timezone.utc).isoformat(),
            "delivered": {
                "raw_text": delivered_raw,
                "visible_text": delivered_text,
                "chunks": delivered_chunks,
                "bot_calls": telegram_calls,
                "ledger_rows": outputs,
            },
            "factcheck_runs": runs_raw,
            "factcheck_evidence": evidence_rows,
            "provenance_source_refs": provenance_refs,
            "provenance_evidence_links": provenance_links,
            "mca_events": events,
            "search_calls": search_calls,
            "fetch_calls": fetch_calls,
            "llm_call_count": len(llm.transcript),
            "virtual_state": stack.session.export_state(),
        })
        results_dir.mkdir(parents=True, exist_ok=True)
        (results_dir / f"{case_id}.json").write_text(
            json.dumps(_json_safe(report), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        print(f"COMPLETED {case_id} llm_calls={len(llm.transcript)} "
              f"delivered_chars={len(delivered_text)} "
              f"runs={len(runs_raw)} evidence={len(evidence_rows)} "
              f"search={len(search_calls)} fetch={len(fetch_calls)}",
              flush=True)
        return report
    except BridgeMissingResponse as exc:
        report["status"] = "bridge_error"
        report["errors"].append({"phase": "llm_bridge", "message": str(exc)})
        raise
    except Exception as exc:
        report["status"] = "failed"
        report["errors"].append({"phase": "case",
                                 "error_type": type(exc).__name__,
                                 "message": str(exc)[:800]})
        results_dir.mkdir(parents=True, exist_ok=True)
        (results_dir / f"{case_id}.json").write_text(
            json.dumps(_json_safe(report), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        print(f"FAILED {case_id} {type(exc).__name__}: {str(exc)[:300]}",
              flush=True)
        return report
    finally:
        if original_fetch is not None:
            try:
                from services.safe_fetch import SafeFetcher
                SafeFetcher.fetch_text = original_fetch
            except Exception:
                pass
        try:
            factcheck_mod.setup_factcheck(None)
        except Exception:
            pass
        try:
            summary_mod.setup_summary(None, None, None, None)
        except Exception:
            pass
        if stack is not None:
            try:
                await asyncio.wait_for(stack.close(), timeout=10)
            except Exception as exc:
                print(f"CLOSE_ISSUE {case_id} {type(exc).__name__}: {exc}", flush=True)
        shutil.rmtree(tmpdir, ignore_errors=True)


async def async_main(args: argparse.Namespace) -> int:
    logging.basicConfig(level=logging.ERROR)
    root = REPO_ROOT
    sys.path.insert(0, str(root))
    time.time = lambda: RUN_TS  # fixed acceptance run date 2026-12-21
    work_dir_path = Path(args.work_dir)
    if work_dir_path.is_dir():
        for stale in work_dir_path.glob("p0fc-*"):
            if stale.is_dir():
                shutil.rmtree(stale, ignore_errors=True)
    scenarios_path = (Path(args.scenarios) if args.scenarios
                      else EVIDENCE_DIR / "scenarios_p0_full.json")
    scenario_base_dir = scenarios_path.resolve().parent
    cases_all = json.loads(
        scenarios_path.read_text(encoding="utf-8"))["cases"]
    wanted = set(args.case or [])
    cases = [c for c in cases_all if not wanted or str(c["id"]) in wanted]
    materials_dir = (Path(args.materials_dir) if args.materials_dir
                     else scenario_base_dir / "materials")
    metadata = _load_material_metadata(materials_dir)
    prepare_dispatcher()
    results_dir = Path(args.results_dir)
    if args.append_answer:
        if len(cases) != 1:
            raise SystemExit("--append-answer requires exactly one --case")
        append_answer(str(cases[0]["id"]), Path(args.append_answer),
                      Path(args.responses_dir), Path(args.work_dir))
        return 0
    allow_pending = not args.replay
    failures = 0
    for case in cases:
        try:
            rep = await run_case(
                case, allow_pending=allow_pending,
                responses_dir=Path(args.responses_dir),
                work_dir=Path(args.work_dir),
                transcript_dir=Path(args.transcript_dir),
                results_dir=results_dir,
                materials_dir=materials_dir,
                scenario_base_dir=scenario_base_dir,
                metadata=metadata)
            if rep.get("status") != "completed":
                failures += 1
        except BridgeMissingResponse as exc:
            print(f"BRIDGE_MISSING {case['id']}: {exc}", flush=True)
            return 43
    return 2 if failures else 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--case", action="append")
    p.add_argument("--responses-dir",
                   default=str(EVIDENCE_DIR / "responses"))
    p.add_argument("--work-dir", default=str(EVIDENCE_DIR / "pending"))
    p.add_argument("--transcript-dir",
                   default=str(EVIDENCE_DIR / "transcripts"))
    p.add_argument("--results-dir", default=str(EVIDENCE_DIR / "results"))
    p.add_argument("--scenarios", default=None)
    p.add_argument("--materials-dir", default=None)
    p.add_argument("--replay", action="store_true")
    p.add_argument("--append-answer", type=Path)
    args = p.parse_args(argv)
    code = asyncio.run(async_main(args))
    return code


if __name__ == "__main__":
    import threading
    _code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_code)
