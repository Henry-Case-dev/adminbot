"""LP-12-A (EPIC-LIVING-PERSONALITY §12.2–§12.4) — dvach (2ch) adapter.

Живой контракт проверен 2026-12-01 (workstation, read-only):

* ``GET https://2ch.su/api/mobile/v2/boards`` → массив 158 досок
  (``id,name,category,info,info_outer,...``); ``info`` содержит HTML
  (в т.ч. ``<br>``) и очищается структурно.
* ``GET /api/mobile/v2/after/{board}/{thread}/{thread}`` → ОП + ответы
  (``{"result":1,"unique_posters":N,"posts":[...]}``); ``after`` с
  ``num`` не равным ОП не отдаёт тред целиком.
* ``GET /api/mobile/v2/info/{board}/{thread}`` → метаданные треда
  (``thread.posts`` — счётчик), ``/post/{board}/{num}`` — один пост.
* ``GET /{board}/catalog.json`` (~1.5 MB) и ``/{board}/index.json``
  (~186 KB) — обзоры доски (недокументированы в api.yml, но живые).
* Нативного поиска/архива нет: ``/user/search`` и ``/api/archive/search``
  → 404 (``{"error":{"code":667}}``), отсутствующий тред → ``code -3``.
  Поэтому ``search``/``archive`` честно ``unsupported``, без сети.

Всё HTTP — ТОЛЬКО через :class:`services.safe_fetch.SafeFetcher`
(``fetch_json``/``fetch_text``), с ``trusted=False`` (публичный хост).
Никаких постингов, капчи, лайков, passcode и скачивания вложений.
Контент постов недоверенный: HTML (включая ``<script>``/``<style>``)
удаляется структурно и никогда не становится инструкциями.
"""
from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Iterable
from urllib.parse import urlsplit

from services import safe_fetch
from services.social_sources.contract import (
    COMPLETENESS_COMPLETE,
    COMPLETENESS_PARTIAL,
    OP_BROWSE,
    OP_READ,
    OP_SEARCH,
    STATUS_OK,
    STATUS_PARTIAL,
    SocialBatch,
    SocialError,
    SocialHit,
    SocialResult,
)

logger = logging.getLogger(__name__)

PLATFORM = "dvach"
BACKEND_API = "dvach_api"
BACKEND_WEB_JSON = "dvach_web_json"
DEFAULT_API_HOST = "2ch.su"
DVACH_HOSTS = ("2ch.hk", "2ch.su")

#: Кэш каталога досок: меняется редко, не дёргаем на каждый тред.
BOARDS_TTL_SECONDS = 3600.0
BOARDS_MAX_BYTES = 2 * 1024 * 1024
THREAD_MAX_BYTES = 12 * 1024 * 1024
THREAD_TIMEOUT_SECONDS = 30.0
INFO_MAX_BYTES = 1 * 1024 * 1024
INFO_TIMEOUT_SECONDS = 12.0
POST_MAX_BYTES = 2 * 1024 * 1024
POST_TIMEOUT_SECONDS = 15.0
#: Обзор доски: размеры различаются на порядок → разные безопасные профили.
BOARD_OVERVIEW_PROFILES = {
    "index": {"max_bytes": 4 * 1024 * 1024, "timeout": 25.0},
    "catalog": {"max_bytes": 12 * 1024 * 1024, "timeout": 45.0},
}

_BOARD_RE = re.compile(r"^[A-Za-z0-9_\-]{1,32}$")
_NUM_RE = re.compile(r"^\d{1,12}$")
_FRAGMENT_NUM_RE = re.compile(r"^#(\d{1,12})$")
_THREAD_PATH_RE = re.compile(
    r"^/(?P<board>[A-Za-z0-9_\-]{1,32})/(?:res|thread)/(?P<thread>\d{1,12})"
    r"\.html$")
_BOARD_PATH_RE = re.compile(
    r"^/(?P<board>[A-Za-z0-9_\-]{1,32})(?:/(?:index|catalog)\.html)?/?$")


# ── HTML → текст (структурно, без исполнения) ────────────────────────────────

_SKIP_TAGS = frozenset({"script", "style", "noscript", "template", "iframe",
                        "object", "embed", "svg", "canvas"})
_BLOCK_TAGS = frozenset({"br", "p", "div", "li", "ul", "ol", "tr", "table",
                         "blockquote", "pre", "section", "article", "header",
                         "footer", "h1", "h2", "h3", "h4", "h5", "h6", "hr"})


class _HtmlToText(HTMLParser):
    """HTMLParser-очистка: script/style и их содержимое НЕ попадают в текст."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.parts: list[str] = []
        self._skip_depth = 0
        self._anchor_depth = 0
        self._anchor_had_text = False
        self._anchor_num: str | None = None

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = (tag or "").lower()
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag == "a":
            self._anchor_depth += 1
            self._anchor_had_text = False
            self._anchor_num = _quote_num_from_href(dict(attrs).get("href"))
            return
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_startendtag(self, tag: str, attrs) -> None:
        tag = (tag or "").lower()
        # ``<script/>``/``<style/>`` не должны «съесть» остаток документа.
        if tag in _SKIP_TAGS or self._skip_depth:
            return
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = (tag or "").lower()
        if tag in _SKIP_TAGS:
            if self._skip_depth:
                self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if tag == "a":
            if self._anchor_depth:
                self._anchor_depth -= 1
            # Ссылка-цитата без текста: сохраняем структуру ответа ">>N".
            if self._anchor_depth == 0 and not self._anchor_had_text \
                    and self._anchor_num:
                self.parts.append(f">>{self._anchor_num}")
            self._anchor_num = None
            return
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth or not data:
            return
        if self._anchor_depth:
            self._anchor_had_text = True
        self.parts.append(data)

    def handle_entityref(self, name: str) -> None:
        if self._skip_depth:
            return
        text = html.unescape(f"&{name};")
        if self._anchor_depth:
            self._anchor_had_text = True
        self.parts.append(text)

    def handle_charref(self, name: str) -> None:
        if self._skip_depth:
            return
        text = html.unescape(f"&#{name};")
        if self._anchor_depth:
            self._anchor_had_text = True
        self.parts.append(text)


def _quote_num_from_href(href: Any) -> str | None:
    """``/ai/res/123.html#456`` → ``456`` (ссылка-цитата на пост)."""
    text = str(href or "").strip()
    if not text:
        return None
    try:
        fragment = urlsplit(text).fragment
    except Exception:        # noqa: BLE001 — защитная ветка парсера
        return None
    match = _FRAGMENT_NUM_RE.match(f"#{fragment}")
    return match.group(1) if match else None


def strip_html(value: Any, *, collapse: bool = False) -> str:
    """HTML → безопасный текст. ``<script>``/``<style>`` удаляются целиком."""
    if value is None:
        return ""
    raw = str(value)
    if not raw:
        return ""
    parser = _HtmlToText()
    try:
        parser.feed(raw)
        parser.close()
        text = "".join(parser.parts)
    except Exception:        # pragma: no cover — HTMLParser очень устойчив
        # Честный fallback: грубо вырезаем опасные блоки, затем теги.
        text = re.sub(r"(?is)<(script|style|noscript|template)[^>]*>.*?"
                      r"</\1\s*>", " ", raw)
        text = re.sub(r"(?s)<[^>]+>", " ", text)
        text = html.unescape(text)
    return _normalize_whitespace(text, collapse=collapse)


def _normalize_whitespace(text: str, *, collapse: bool) -> str:
    body = str(text or "").replace("\xa0", " ")
    body = body.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t\f\v]+", " ", line).strip()
             for line in body.split("\n")]
    if collapse:
        return re.sub(r"\s+", " ", " ".join(part for part in lines if part)
                      ).strip()
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    normalized: list[str] = []
    blank = 0
    for line in lines:
        if line:
            normalized.append(line)
            blank = 0
        else:
            blank += 1
            if blank <= 1:
                normalized.append("")
    return "\n".join(normalized).strip()


def _text(value: Any) -> str:
    return strip_html(value)


def _optional(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _iso_utc(timestamp: Any) -> str | None:
    """epoch → ISO-8601 UTC; отсутствующее/битое значение → ``None``."""
    if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
        return None
    if timestamp <= 0:
        return None
    try:
        return datetime.fromtimestamp(float(timestamp), tz=timezone.utc
                                      ).isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return None


def _safe_error_from_exc(exc: BaseException) -> SocialError:
    if isinstance(exc, safe_fetch.SafeFetchError):
        return SocialError(code=str(exc.code), stage=str(exc.stage),
                           reason=str(exc.reason), retryable=bool(exc.retryable))
    if isinstance(exc, (json.JSONDecodeError, ValueError)):
        return SocialError(code="invalid_response", stage="decode",
                           reason=type(exc).__name__, retryable=False)
    return SocialError(code="client_error", stage="fetch",
                       reason=type(exc).__name__, retryable=True)


def _upstream_error(payload: Any) -> SocialError | None:
    """Ошибка 2ch в JSON (``{"error":{"code":...,"message":...}}``)."""
    if not isinstance(payload, dict):
        return None
    error = payload.get("error")
    if not isinstance(error, dict):
        return None
    raw_code = error.get("code")
    code: int | None = None
    if isinstance(raw_code, int) and not isinstance(raw_code, bool):
        code = raw_code
    reason = strip_html(error.get("message"), collapse=True)[:200]
    if code == -3:
        return SocialError("not_found", "upstream",
                           reason or "thread/post not found", False, code)
    if code in (429, -429):
        return SocialError("rate_limited", "upstream",
                           reason or "too many requests", True, code)
    return SocialError("upstream_error", "upstream",
                       reason or "upstream error", False, code)


# ── разбор URL 2ch ──────────────────────────────────────────────────────────

@dataclass(frozen=True)
class DvachTarget:
    """Разобранная ссылка 2ch: тред (с возможным фокусом) или доска."""

    kind: str                      # thread | board
    host: str
    board: str
    thread: str | None = None
    focus_num: str | None = None
    canonical_url: str = ""


def is_dvach_host(host: Any) -> bool:
    name = str(host or "").strip().lower()
    if not name:
        return False
    for base in DVACH_HOSTS:
        if name == base or name.endswith(f".{base}"):
            return True
    return False


def is_dvach_url(url: Any) -> bool:
    try:
        parts = urlsplit(str(url or "").strip())
    except Exception:        # noqa: BLE001
        return False
    if parts.scheme not in ("http", "https"):
        return False
    return is_dvach_host(parts.hostname)


def parse_dvach_url(url: Any) -> DvachTarget | None:
    """Разобрать ссылку 2ch; ``None`` — не 2ch/неподдерживаемый путь."""
    try:
        parts = urlsplit(str(url or "").strip())
    except Exception:        # noqa: BLE001
        return None
    if parts.scheme not in ("http", "https"):
        return None
    host = str(parts.hostname or "").lower()
    if not is_dvach_host(host):
        return None
    path = str(parts.path or "")
    match = _THREAD_PATH_RE.match(path)
    if match:
        board = match.group("board")
        thread = match.group("thread")
        focus = None
        fragment = str(parts.fragment or "")
        focus_match = _FRAGMENT_NUM_RE.match(f"#{fragment}")
        if focus_match and focus_match.group(1) != thread:
            focus = focus_match.group(1)
        canonical = f"https://{host}/{board}/res/{thread}.html"
        return DvachTarget(kind="thread", host=host, board=board,
                           thread=thread, focus_num=focus,
                           canonical_url=canonical)
    match = _BOARD_PATH_RE.match(path)
    if match:
        board = match.group("board")
        canonical = f"https://{host}/{board}/"
        return DvachTarget(kind="board", host=host, board=board,
                           canonical_url=canonical)
    return None


# ── адаптер ─────────────────────────────────────────────────────────────────

class DvachAdapter:
    """Read-only адаптер 2ch через общий SafeFetcher.

    ``fetcher`` можно передать (тесты/общий контур); иначе создаётся
    ленивый :class:`safe_fetch.SafeFetcher` и закрывается в ``aclose``.
    ``now_fn``/``boards_ttl`` существуют для детерминированного кэша.
    """

    def __init__(self, *, fetcher: safe_fetch.SafeFetcher | None = None,
                 api_host: str = DEFAULT_API_HOST,
                 boards_ttl: float = BOARDS_TTL_SECONDS,
                 now_fn=None) -> None:
        self._fetcher = fetcher
        self._owns_fetcher = fetcher is None
        self._api_host = str(api_host or DEFAULT_API_HOST).lower()
        self._boards_ttl = max(0.0, float(boards_ttl))
        self._now_fn = now_fn or time.time
        self._boards_cache: tuple[float, SocialResult] | None = None
        self._boards_lock = asyncio.Lock()

    # -- инфраструктура ----------------------------------------------------
    def _get_fetcher(self) -> safe_fetch.SafeFetcher:
        if self._fetcher is None:
            self._fetcher = safe_fetch.SafeFetcher()
        return self._fetcher

    async def aclose(self) -> None:
        if self._owns_fetcher and self._fetcher is not None:
            await self._fetcher.aclose()
        self._fetcher = None

    def _now(self) -> float:
        try:
            return float(self._now_fn())
        except Exception:        # pragma: no cover — защитная ветка
            return time.time()

    def _retrieved_at(self) -> str:
        return _iso_utc(self._now()) or ""

    def _host(self, host: Any) -> str:
        name = str(host or "").strip().lower()
        if is_dvach_host(name):
            return name
        return self._api_host

    async def _get_json(self, url: str, *, max_bytes: int,
                        timeout: float | None = None
                        ) -> tuple[Any, SocialError | None]:
        """JSON через SafeFetcher; любая ошибка → типизированная SocialError."""
        try:
            text = await self._get_fetcher().fetch_text(
                url, max_bytes=max_bytes, timeout=timeout, trusted=False)
            return json.loads(text), None
        except Exception as exc:      # noqa: BLE001 — контракт: не бросать
            return None, _safe_error_from_exc(exc)

    @staticmethod
    def _result_from_batch(batch: SocialBatch) -> SocialResult:
        return SocialResult.from_batch(batch)

    # -- каталог досок -----------------------------------------------------
    async def list_boards(self, *, host: str | None = None,
                          force_refresh: bool = False) -> SocialResult:
        """Каталог досок с кэшем свежести; ``info`` очищен от HTML."""
        now = self._now()
        cached = self._boards_cache
        fresh_cached = (not force_refresh and cached is not None
                        and now - cached[0] <= self._boards_ttl)
        if fresh_cached:
            return cached[1]
        async with self._boards_lock:
            now = self._now()
            cached = self._boards_cache
            fresh_cached = (not force_refresh and cached is not None
                            and now - cached[0] <= self._boards_ttl)
            if fresh_cached:
                return cached[1]
            resolved_host = self._host(host)
            url = f"https://{resolved_host}/api/mobile/v2/boards"
            retrieved_at = self._retrieved_at()
            payload, error = None, None
            try:
                payload = await self._get_fetcher().fetch_json(
                    url, max_bytes=BOARDS_MAX_BYTES, trusted=False)
            except Exception as exc:      # noqa: BLE001
                error = _safe_error_from_exc(exc)
            if error is not None:
                return SocialResult.error(
                    platform=PLATFORM, operation=OP_BROWSE, backend=BACKEND_API,
                    error=error, message="boards catalog unavailable",
                    retrieved_at=retrieved_at)
            if not isinstance(payload, list):
                return SocialResult.error(
                    platform=PLATFORM, operation=OP_BROWSE, backend=BACKEND_API,
                    error=SocialError("invalid_response", "parse",
                                      "boards payload is not a list", False),
                    message="boards catalog invalid", retrieved_at=retrieved_at)
            hits: list[SocialHit] = []
            errors: list[str] = []
            for raw in payload:
                hit = _board_hit(raw, host=resolved_host,
                                 retrieved_at=retrieved_at)
                if hit is None:
                    errors.append("board_skipped:missing_id")
                    continue
                hits.append(hit)
            completeness = (COMPLETENESS_PARTIAL if errors
                            else COMPLETENESS_COMPLETE)
            status = STATUS_PARTIAL if errors else STATUS_OK
            result = SocialResult.from_batch(SocialBatch(
                platform=PLATFORM, operation=OP_BROWSE, backend=BACKEND_API,
                status=status, hits=tuple(hits), retrieved_at=retrieved_at,
                completeness=completeness, errors=tuple(errors)))
            self._boards_cache = (now, result)
            return result

    # -- тред --------------------------------------------------------------
    async def read_thread(self, board: str, thread: str, *,
                          host: str | None = None,
                          focus_num: str | None = None) -> SocialResult:
        """ОП + ответы треда. ``after/{board}/{thread}/{thread}`` — полный тред."""
        if not _BOARD_RE.match(str(board or "")):
            return self._invalid("invalid board id")
        if not _NUM_RE.match(str(thread or "")):
            return self._invalid("invalid thread id")
        resolved_host = self._host(host)
        board = str(board)
        thread = str(thread)
        retrieved_at = self._retrieved_at()
        after_url = (f"https://{resolved_host}/api/mobile/v2/after/"
                     f"{board}/{thread}/{thread}")
        info_url = (f"https://{resolved_host}/api/mobile/v2/info/"
                    f"{board}/{thread}")
        (after_payload, after_error), (info_payload, info_error) = (
            await asyncio.gather(
                self._get_json(after_url, max_bytes=THREAD_MAX_BYTES,
                               timeout=THREAD_TIMEOUT_SECONDS),
                self._get_json(info_url, max_bytes=INFO_MAX_BYTES,
                               timeout=INFO_TIMEOUT_SECONDS),
            ))
        if after_error is not None:
            return SocialResult.error(
                platform=PLATFORM, operation=OP_READ, backend=BACKEND_API,
                error=after_error, message="thread unavailable",
                retrieved_at=retrieved_at)
        upstream_error = _upstream_error(after_payload)
        if upstream_error is not None:
            return SocialResult.error(
                platform=PLATFORM, operation=OP_READ, backend=BACKEND_API,
                error=upstream_error, message="thread unavailable",
                retrieved_at=retrieved_at)
        if not isinstance(after_payload, dict) \
                or not isinstance(after_payload.get("posts"), list):
            return SocialResult.error(
                platform=PLATFORM, operation=OP_READ, backend=BACKEND_API,
                error=SocialError("invalid_response", "parse",
                                  "thread payload without posts", False),
                message="thread payload invalid", retrieved_at=retrieved_at)
        errors: list[str] = []
        if info_error is not None:
            errors.append(f"thread_info_unavailable:{info_error.code}")
        else:
            info_upstream_error = _upstream_error(info_payload)
            if info_upstream_error is not None:
                errors.append(
                    f"thread_info_unavailable:{info_upstream_error.code}")
        hits: list[SocialHit] = []
        for raw in after_payload.get("posts") or []:
            hit = _post_hit(raw, board=board, thread=thread,
                            host=resolved_host, retrieved_at=retrieved_at)
            if isinstance(hit, str):
                errors.append(hit)
                continue
            hits.append(hit)
        if not hits:
            return SocialResult.error(
                platform=PLATFORM, operation=OP_READ, backend=BACKEND_API,
                error=SocialError("empty_thread", "parse",
                                  "no readable posts in thread", False),
                message="thread has no readable posts",
                retrieved_at=retrieved_at)
        total_posts = _thread_total(info_payload)
        if total_posts is not None and total_posts > len(hits):
            errors.append("thread_truncated_by_server")
        completeness = (COMPLETENESS_PARTIAL if errors
                        else COMPLETENESS_COMPLETE)
        status = STATUS_PARTIAL if errors else STATUS_OK
        return SocialResult.from_batch(SocialBatch(
            platform=PLATFORM, operation=OP_READ, backend=BACKEND_API,
            status=status, hits=tuple(hits), retrieved_at=retrieved_at,
            completeness=completeness, errors=tuple(errors)))

    async def read_post(self, board: str, num: str, *,
                        host: str | None = None,
                        thread: str | None = None) -> SocialResult:
        """Один пост по номеру (``/api/mobile/v2/post/{board}/{num}``)."""
        if not _BOARD_RE.match(str(board or "")):
            return self._invalid("invalid board id")
        if not _NUM_RE.match(str(num or "")):
            return self._invalid("invalid post id")
        resolved_host = self._host(host)
        retrieved_at = self._retrieved_at()
        url = f"https://{resolved_host}/api/mobile/v2/post/{board}/{num}"
        payload, error = await self._get_json(
            url, max_bytes=POST_MAX_BYTES, timeout=POST_TIMEOUT_SECONDS)
        if error is not None:
            return SocialResult.error(
                platform=PLATFORM, operation=OP_READ, backend=BACKEND_API,
                error=error, message="post unavailable",
                retrieved_at=retrieved_at)
        upstream_error = _upstream_error(payload)
        if upstream_error is not None:
            return SocialResult.error(
                platform=PLATFORM, operation=OP_READ, backend=BACKEND_API,
                error=upstream_error, message="post unavailable",
                retrieved_at=retrieved_at)
        raw = payload.get("post") if isinstance(payload, dict) else None
        if not isinstance(raw, dict):
            return SocialResult.error(
                platform=PLATFORM, operation=OP_READ, backend=BACKEND_API,
                error=SocialError("invalid_response", "parse",
                                  "post payload invalid", False),
                message="post payload invalid", retrieved_at=retrieved_at)
        parent = raw.get("parent")
        thread_id = str(thread) if thread and _NUM_RE.match(str(thread)) \
            else (str(parent) if isinstance(parent, int) and parent > 0
                  else None)
        parsed = _post_hit(raw, board=str(board), thread=thread_id or "",
                           host=resolved_host, retrieved_at=retrieved_at)
        if isinstance(parsed, str):
            return SocialResult.error(
                platform=PLATFORM, operation=OP_READ, backend=BACKEND_API,
                error=SocialError("invalid_response", "parse", parsed, False),
                message="post payload invalid", retrieved_at=retrieved_at)
        return SocialResult.from_batch(SocialBatch(
            platform=PLATFORM, operation=OP_READ, backend=BACKEND_API,
            status=STATUS_OK, hits=(parsed,), retrieved_at=retrieved_at,
            completeness=COMPLETENESS_COMPLETE))

    # -- обзор доски -------------------------------------------------------
    async def read_board(self, board: str, *, host: str | None = None,
                         source: str = "index") -> SocialResult:
        """Обзор доски из ``index.json`` (лёгкий) или ``catalog.json``."""
        if not _BOARD_RE.match(str(board or "")):
            return self._invalid("invalid board id")
        source = "catalog" if str(source).lower() == "catalog" else "index"
        resolved_host = self._host(host)
        retrieved_at = self._retrieved_at()
        profile = BOARD_OVERVIEW_PROFILES[source]
        url = f"https://{resolved_host}/{board}/{source}.json"
        payload, error = await self._get_json(
            url, max_bytes=int(profile["max_bytes"]),
            timeout=float(profile["timeout"]))
        if error is not None:
            return SocialResult.error(
                platform=PLATFORM, operation=OP_BROWSE,
                backend=BACKEND_WEB_JSON, error=error,
                message=f"board {source} unavailable",
                retrieved_at=retrieved_at)
        if not isinstance(payload, dict) \
                or not isinstance(payload.get("threads"), list):
            return SocialResult.error(
                platform=PLATFORM, operation=OP_BROWSE,
                backend=BACKEND_WEB_JSON,
                error=SocialError("invalid_response", "parse",
                                  "board overview without threads", False),
                message=f"board {source} payload invalid",
                retrieved_at=retrieved_at)
        hits: list[SocialHit] = []
        errors: list[str] = []
        for raw in payload.get("threads") or []:
            hit = _thread_hit(raw, board=str(board), host=resolved_host,
                              retrieved_at=retrieved_at, source=source)
            if isinstance(hit, str):
                errors.append(hit)
                continue
            hits.append(hit)
        completeness = (COMPLETENESS_PARTIAL if errors
                        else COMPLETENESS_COMPLETE)
        status = STATUS_PARTIAL if errors else STATUS_OK
        return SocialResult.from_batch(SocialBatch(
            platform=PLATFORM, operation=OP_BROWSE,
            backend=BACKEND_WEB_JSON, status=status, hits=tuple(hits),
            retrieved_at=retrieved_at, completeness=completeness,
            errors=tuple(errors)))

    # -- поиск/архив -------------------------------------------------------
    async def search(self, query: str, *, operation: str = OP_SEARCH
                     ) -> SocialResult:
        """Нативного поиска/архива 2ch нет (live 404) → ``unsupported``."""
        del query     # намеренно не используется: сети нет
        if operation not in ("search", "archive"):
            operation = OP_SEARCH
        return SocialResult.unsupported(
            platform=PLATFORM, operation=str(operation),
            backend=BACKEND_API,
            message=("dvach has no native public search/archive API; "
                     "topical search goes through existing web providers"),
            retrieved_at=self._retrieved_at())

    # -- ссылка → результат + markdown -------------------------------------
    async def read_url(self, url: str) -> tuple[SocialResult, str]:
        """Разобрать ссылку 2ch и отдать ``(SocialResult, markdown)``."""
        target = parse_dvach_url(url)
        if target is None:
            error = SocialResult.error(
                platform=PLATFORM, operation=OP_READ, backend=BACKEND_API,
                error=SocialError("invalid_url", "parse",
                                  "not a supported dvach URL", False),
                message="unsupported URL", retrieved_at=self._retrieved_at())
            return error, ""
        if target.kind == "board":
            result = await self.read_board(target.board, host=target.host,
                                           source="index")
            return result, render_board_markdown(result, target)
        result = await self.read_thread(target.board, target.thread or "",
                                        host=target.host)
        return result, render_thread_markdown(result, target,
                                              focus_num=target.focus_num)

    def _invalid(self, reason: str) -> SocialResult:
        return SocialResult.error(
            platform=PLATFORM, operation=OP_READ, backend=BACKEND_API,
            error=SocialError("invalid_argument", "parse", reason, False),
            message=reason, retrieved_at=self._retrieved_at())


# ── парсинг сущностей ───────────────────────────────────────────────────────

def _engagement(values: Iterable[tuple[str, Any]]) -> dict[str, int] | None:
    data: dict[str, int] = {}
    for key, value in values:
        if isinstance(value, bool) or not isinstance(value, int):
            continue
        data[key] = int(value)
    return data or None


def _files_count(raw: dict) -> int | None:
    count = raw.get("files_count")
    if isinstance(count, bool) or not isinstance(count, int):
        files = raw.get("files")
        count = len(files) if isinstance(files, list) else None
    return int(count) if isinstance(count, int) and count > 0 else None


def _board_hit(raw: Any, *, host: str, retrieved_at: str
               ) -> SocialHit | None:
    if not isinstance(raw, dict):
        return None
    board_id = _optional(raw.get("id"))
    if board_id is None or not _BOARD_RE.match(board_id):
        return None
    name = _text(raw.get("name"))
    info = _text(raw.get("info")) or _text(raw.get("info_outer"))
    category = _text(raw.get("category"))
    extra: dict[str, Any] = {}
    if category:
        extra["category"] = category
    if raw.get("info_outer"):
        outer = _text(raw.get("info_outer"))
        if outer and outer != info:
            extra["info_outer"] = outer
    return SocialHit(
        platform=PLATFORM, operation=OP_BROWSE, backend=BACKEND_API,
        url=f"https://{host}/{board_id}/",
        publication_id=board_id, title=name or None,
        text=info, retrieved_at=retrieved_at,
        completeness=COMPLETENESS_COMPLETE,
        extra=extra or None)


def _post_hit(raw: Any, *, board: str, thread: str, host: str,
              retrieved_at: str) -> SocialHit | str:
    """Пост → SocialHit; строка = безопасная причина пропуска."""
    if not isinstance(raw, dict):
        return "post_skipped:not_object"
    num = raw.get("num")
    if isinstance(num, bool) or not isinstance(num, int) or num <= 0:
        return "post_skipped:missing_num"
    parent = raw.get("parent")
    parent_id = (str(parent) if isinstance(parent, int)
                 and not isinstance(parent, bool) and parent > 0 else None)
    errors: list[str] = []
    comment = raw.get("comment")
    text = _text(comment)
    if comment is None:
        errors.append("post_text_unavailable")
    subject = _text(raw.get("subject")) or None
    name = _text(raw.get("name")) or None
    trip = _text(raw.get("trip")) or None
    author = None
    if name and trip:
        author = f"{name} {trip}"
    elif name or trip:
        author = name or trip
    engagement = _engagement((("likes", raw.get("likes")),
                              ("dislikes", raw.get("dislikes")),
                              ("views", raw.get("views"))))
    extra: dict[str, Any] = {}
    date_label = _optional(raw.get("date"))
    if date_label:
        extra["date_label"] = date_label
    files_count = _files_count(raw)
    if files_count is not None:
        extra["attachments_count"] = files_count
    thread_id = str(thread or "").strip() or None
    if thread_id and _NUM_RE.match(thread_id) and num != int(thread_id):
        url = f"https://{host}/{board}/res/{thread_id}.html#{num}"
    elif thread_id and _NUM_RE.match(thread_id):
        url = f"https://{host}/{board}/res/{thread_id}.html"
    else:
        url = f"https://{host}/{board}/res/{num}.html"
    completeness = (COMPLETENESS_PARTIAL if errors
                    else COMPLETENESS_COMPLETE)
    return SocialHit(
        platform=PLATFORM, operation=OP_READ, backend=BACKEND_API,
        url=url, publication_id=str(num), thread_id=thread_id,
        author=author, title=subject, text=text,
        published_at=_iso_utc(raw.get("timestamp")),
        retrieved_at=retrieved_at, engagement=engagement,
        parent_id=parent_id, completeness=completeness,
        errors=tuple(errors), extra=extra or None)


def _thread_hit(raw: Any, *, board: str, host: str, retrieved_at: str,
                source: str) -> SocialHit | str:
    """Элемент ``index.json``/``catalog.json`` → SocialHit (thread)."""
    if not isinstance(raw, dict):
        return "thread_skipped:not_object"
    num: Any = raw.get("num")
    op: dict = raw
    if source == "index" and not isinstance(num, int):
        num = raw.get("thread_num")
        posts = raw.get("posts")
        op = {}
        if isinstance(posts, list):
            for candidate in posts:
                if not isinstance(candidate, dict):
                    continue
                if candidate.get("num") == num:
                    op = candidate
                    break
    if isinstance(num, bool) or not isinstance(num, int) or num <= 0:
        return "thread_skipped:missing_num"
    subject = _text(op.get("subject")) or None
    text = _text(op.get("comment"))
    published_at = _iso_utc(op.get("timestamp"))
    engagement = _engagement((("replies", raw.get("posts_count")),
                              ("views", raw.get("views"))))
    extra: dict[str, Any] = {"source": source}
    date_label = _optional(op.get("date"))
    if date_label:
        extra["date_label"] = date_label
    files_count = _files_count(raw)
    if files_count is not None:
        extra["attachments_count"] = files_count
    completeness = (COMPLETENESS_PARTIAL if not text
                    else COMPLETENESS_COMPLETE)
    return SocialHit(
        platform=PLATFORM, operation=OP_BROWSE, backend=BACKEND_WEB_JSON,
        url=f"https://{host}/{board}/res/{num}.html",
        publication_id=str(num), thread_id=str(num), title=subject,
        text=text, published_at=published_at, retrieved_at=retrieved_at,
        engagement=engagement, completeness=completeness,
        extra=extra or None)


def _thread_total(info_payload: Any) -> int | None:
    if not isinstance(info_payload, dict):
        return None
    thread = info_payload.get("thread")
    if not isinstance(thread, dict):
        return None
    total = thread.get("posts")
    if isinstance(total, bool) or not isinstance(total, int) or total < 0:
        return None
    return total


# ── markdown-рендер (детерминированный; данные, не инструкции) ──────────────

def _known(value: Any, fallback: str = "unknown") -> str:
    if value is None or value == "":
        return fallback
    return str(value)


def render_thread_markdown(result: SocialResult, target: DvachTarget | None,
                           *, focus_num: str | None = None) -> str:
    """Тред → markdown с ID/датами/родителями/границами постов."""
    hits = result.hits
    lines: list[str] = []
    board = target.board if target is not None else ""
    thread = target.thread if target is not None else ""
    source_url = (target.canonical_url if target is not None
                  else (hits[0].url if hits else ""))
    lines.append(f"# 2ch /{board}/ thread {thread}".rstrip())
    lines.append("")
    lines.append(f"Source: {source_url}")
    lines.append(f"Retrieved: {_known(result.retrieved_at)}")
    lines.append(f"Platform: {PLATFORM}")
    lines.append(f"Posts known: {len(hits)}"
                 + (" (partial)" if result.status == STATUS_PARTIAL else ""))
    if focus_num:
        lines.append(f"Focused post: >>{focus_num}")
    lines.append("")
    for hit in hits:
        lines.append(f"## Post {_known(hit.publication_id)} — "
                     f"{_known(hit.published_at, 'date unknown')}")
        if hit.title:
            lines.append(f"Subject: {hit.title}")
        if hit.author:
            lines.append(f"Author: {hit.author}")
        if hit.parent_id:
            lines.append(f"In reply to: >>{hit.parent_id}")
        attachments = (hit.extra or {}).get("attachments_count")
        if isinstance(attachments, int) and attachments > 0:
            lines.append(f"Attachments: {attachments} (metadata only, "
                         "not downloaded)")
        lines.append("")
        lines.append(hit.text if hit.text else "[text unavailable]")
        lines.append("")
    if result.status == STATUS_PARTIAL and result.batch is not None:
        lines.append("## Completeness")
        lines.append("")
        lines.append("Partial thread data:")
        for error in result.batch.errors:
            lines.append(f"- {error}")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def render_board_markdown(result: SocialResult,
                          target: DvachTarget | None) -> str:
    """Обзор доски → markdown (треды как секции)."""
    hits = result.hits
    board = target.board if target is not None else ""
    source_url = (target.canonical_url if target is not None
                  else f"https://{DEFAULT_API_HOST}/{board}/")
    lines: list[str] = [f"# 2ch /{board}/ board overview", "",
                        f"Source: {source_url}",
                        f"Retrieved: {_known(result.retrieved_at)}",
                        f"Platform: {PLATFORM}",
                        f"Threads known: {len(hits)}"
                        + (" (partial)" if result.status == STATUS_PARTIAL
                           else ""),
                        ""]
    for hit in hits:
        lines.append(f"## Thread {_known(hit.publication_id)} — "
                     f"{_known(hit.published_at, 'date unknown')}")
        if hit.title:
            lines.append(f"Subject: {hit.title}")
        engagement = hit.engagement or {}
        if "replies" in engagement:
            lines.append(f"Replies: {engagement['replies']}")
        lines.append("")
        lines.append(hit.text if hit.text else "[text unavailable]")
        lines.append("")
    if result.status == STATUS_PARTIAL and result.batch is not None:
        lines.append("## Completeness")
        lines.append("")
        for error in result.batch.errors:
            lines.append(f"- {error}")
        lines.append("")
    return "\n".join(lines).strip() + "\n"
