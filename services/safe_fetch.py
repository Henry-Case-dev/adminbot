"""Раунд 10.27 (MCA Wave 1, `mca-02-safe-fetch-cookies`) — общий SafeFetcher.

Единый безопасный контур внешних загрузок (ADR-1027-5 D1–D7):

* только HTTP/HTTPS, нормализация URL, запрет встроенных credentials;
* SSRF-проверки IPv4/IPv6 (loopback/private/link-local/CGNAT/ULA/reserved/
  multicast/unspecified/broadcast), IPv4-mapped IPv6 и metadata-эндпоинты;
* проверка **каждого** redirect + **фактического** адреса подключения
  (anti-rebinding через ``network_stream.get_extra_info("server_addr")``);
* pinning соединения: TCP идёт на адрес из набора, разрешённого **для этой же
  попытки** (URL запроса → IP, исходное имя → ``Host``/``sni_hostname``), поэтому
  DNS-ротация между resolve и connect не даёт «невалидированный» peer, а
  повторного разрешения имени транспортом не происходит;
* потоковые лимиты переданных **и** распакованных байтов, timeout, параллелизм;
* отдельный видео-профиль загрузки на диск (HTML-лимит к видео не применяется);
* ошибки ``SafeFetchError(code, stage, reason, retryable)`` + R17-маскирование;
* egress-guard (loopback HTTP CONNECT/absolute-URI прокси) для медиа-подпроцессов
  и обходящих клиентов;
* отдельный env-only allowlist доверенных API/локальных служб.

Границы (REUSE, второй fetch-контур запрещён): `services/llm_probe._safe_base`
(паттерн host через `urlsplit`), cookies/proxy (`config.settings`, env-only, не
логируются), download-контракт ADR-1016-1, события `services/mca_events`.
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import re
import socket
import ssl
import time
from dataclasses import dataclass, field
from typing import Any, Iterable
from urllib.parse import parse_qsl, urljoin, urlsplit, urlunsplit

import httpx

from config.settings import settings
from services import mca_gates
from services.log_ring import sanitize
from services.mca_events import emit_mca_event

logger = logging.getLogger(__name__)

# ── ошибки/стадии (D7) ───────────────────────────────────────────────────────
STAGES = frozenset({
    "normalize", "resolve", "connect", "redirect", "stream", "decompress",
})

#: коды, которые могут попасть в событие MCA-13 (`reason_code`).
REASON_CODES = frozenset({
    "scheme_not_allowed", "credentials_in_url", "invalid_url",
    "destination_blocked", "metadata_endpoint_blocked", "redirect_blocked",
    "too_many_redirects", "resolve_failed", "too_many_bytes",
    "decompressed_too_large", "safe_fetch_timeout", "egress_guard_unavailable",
    "client_error",
})

_DEFAULT_HTML_MAX = 5 * 1024 * 1024          # 5 MB — HTML-профиль
_DEFAULT_HTML_DECOMPRESSED = 8 * 1024 * 1024  # 8 MB — распакованный потолок
_DEFAULT_IMAGE_MAX = 25 * 1024 * 1024         # 25 MB — изображение
_DEFAULT_VIDEO_MAX = 2_000_000_000            # 2 GB — совместимо с baseline
_DEFAULT_HTML_TIMEOUT = 10.0
_DEFAULT_VIDEO_TIMEOUT = 240.0
_DEFAULT_MAX_REDIRECTS = 5
_READ_CHUNK = 65_536
#: Потолок адресов одной попытки для pinning (обычно 1–4 A/AAAA-записи).
_MAX_PIN_CANDIDATES = 8

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)

#: секретные query-параметры, значения которых маскируются (R17).
_SECRET_QUERY_KEYS = frozenset({
    "key", "api_key", "apikey", "api-key", "x-api-key", "token",
    "access_token", "auth", "authorization", "sig", "signature", "secret",
    "password", "passwd", "pwd", "session", "sessionid", "cookie",
})
#: metadata-эндпоинты (по IP и по имени хоста).
_METADATA_IPS = frozenset({
    "169.254.169.254", "fd00:ec2::254", "100.100.100.200",
})
_METADATA_HOSTS = frozenset({
    "metadata.google.internal", "metadata.goog",
})

_DOT_SEGMENT_RE = re.compile(r"[\x00-\x1f\x7f\\]")


class SafeFetchError(Exception):
    """Ошибка безопасной загрузки: код/стадия/понятная причина/retryable.

    ``reason`` — уже R17-safe строка (URL с query маскируется)."""

    def __init__(self, code: str, stage: str, reason: str = "",
                 retryable: bool = False) -> None:
        self.code = code if code in REASON_CODES else "client_error"
        self.stage = stage if stage in STAGES else "stream"
        self.reason = str(reason)
        self.retryable = bool(retryable)
        super().__init__(f"code={self.code} | stage={self.stage} | "
                         f"reason={self.reason}")

    def to_event_fields(self) -> dict:
        return {"stage": self.stage, "reason_code": self.code,
                "error_json": {"type": "SafeFetchError", "code": self.code,
                               "stage": self.stage,
                               "retryable": self.retryable}}


# ── R17-маскирование ─────────────────────────────────────────────────────────

_QUERY_SECRET_RE = re.compile(
    r"(?i)(^|[?&])((?:key|api_key|apikey|api-key|x-api-key|token|access_token|"
    r"auth|authorization|sig|signature|secret|password|passwd|pwd|session|"
    r"sessionid|cookie)=)[^&\s]*")


def mask_query(query: str) -> str:
    """Маскировать значения секретных query-параметров (форма без re-encode)."""
    if not query:
        return ""
    # `parse_qsl` — валидация (битые пары не считаем секретом), вывод — regex,
    # чтобы сохранить исходную кодировку остальных параметров.
    try:
        parse_qsl(query, keep_blank_values=True)
    except Exception:      # pragma: no cover
        return "***"
    return _QUERY_SECRET_RE.sub(r"\1\2***", query)


def mask_url(url: str) -> str:
    """R17: URL без секретов — scheme://host[:port]/path?query(masked)."""
    try:
        parts = urlsplit(str(url))
    except Exception:
        return "[redacted-url]"
    if not parts.scheme and not parts.netloc:
        return "[redacted-url]"
    host = parts.hostname or ""
    if host and ":" in host:
        host = f"[{host}]"
    netloc = host
    if parts.port:
        netloc = f"{netloc}:{parts.port}"
    masked = urlunsplit((parts.scheme, netloc, parts.path,
                         mask_query(parts.query), ""))
    return sanitize(masked)


def mask_text(text: str) -> str:
    """R17: маскировать секреты (в т.ч. секретные query) в произвольной строке."""
    return sanitize(_QUERY_SECRET_RE.sub(r"\1\2***", str(text or "")))


# ── нормализация URL (D2) ────────────────────────────────────────────────────

def _remove_dot_segments(path: str) -> str:
    """RFC 3986 §5.2.4 — удалить `.`/`..`-сегменты без обращения к ФС."""
    if not path:
        return "/"
    output: list[str] = []
    for segment in path.split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            if output:
                output.pop()
            continue
        output.append(segment)
    normalized = "/" + "/".join(output)
    if path.endswith("/") and not normalized.endswith("/"):
        normalized += "/"
    return normalized


def normalize_url(url: Any) -> str:
    """Нормализовать и валидировать URL (схема/credentials/host/порт/путь).

    Raise ``SafeFetchError`` (стадия ``normalize``) при отклонении."""
    if not isinstance(url, str) or not url.strip():
        raise SafeFetchError("invalid_url", "normalize", "empty url")
    raw = url.strip()
    if _DOT_SEGMENT_RE.search(raw):
        raise SafeFetchError("invalid_url", "normalize",
                             "control characters or backslash in url")
    try:
        parts = urlsplit(raw)
    except ValueError as exc:
        raise SafeFetchError("invalid_url", "normalize",
                             f"unparseable url ({type(exc).__name__})") from exc
    scheme = (parts.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise SafeFetchError("scheme_not_allowed", "normalize",
                             f"scheme {scheme or 'none'!r} not allowed")
    if parts.username is not None or parts.password is not None:
        raise SafeFetchError("credentials_in_url", "normalize",
                             "embedded credentials are not allowed")
    host = (parts.hostname or "").strip()
    if not host:
        raise SafeFetchError("invalid_url", "normalize", "missing host")
    if ":" in host:                      # IPv6-литерал
        try:
            ipaddress.IPv6Address(host)
        except ValueError as exc:
            raise SafeFetchError("invalid_url", "normalize",
                                 "invalid IPv6 host") from exc
        host_ascii = host.lower()
    else:
        try:
            host_ascii = host.encode("idna").decode("ascii").lower()
        except (UnicodeError, ValueError) as exc:
            raise SafeFetchError("invalid_url", "normalize",
                                 "invalid internationalized host") from exc
        host_ascii = host_ascii.rstrip(".")
        if not host_ascii:
            raise SafeFetchError("invalid_url", "normalize", "missing host")
    try:
        port = parts.port
    except ValueError as exc:
        raise SafeFetchError("invalid_url", "normalize",
                             "invalid port") from exc
    default_port = 80 if scheme == "http" else 443
    if port == default_port:
        port = None
    path = _remove_dot_segments(parts.path)
    netloc = host_ascii if ":" not in host_ascii else f"[{host_ascii}]"
    if port:
        netloc = f"{netloc}:{port}"
    # фрагмент не передаётся на сервер — канонически отбрасываем.
    return urlunsplit((scheme, netloc, path, parts.query, ""))


# ── SSRF-политика назначения (D3) ────────────────────────────────────────────

def _ip_reason(addr: ipaddress._BaseAddress) -> str | None:
    """Причина блокировки для IP-адреса (или None, если адрес допустим)."""
    mapped = getattr(addr, "ipv4_mapped", None)
    if mapped is not None:                       # ::ffff:a.b.c.d
        return "ipv4_mapped"
    text = str(addr)
    if text in _METADATA_IPS:
        return "metadata_endpoint"
    if addr.is_loopback:
        return "loopback"
    if addr.is_link_local:
        return "link_local"
    if addr.is_multicast:
        return "multicast"
    if addr.is_unspecified:
        return "unspecified"
    if addr.is_reserved:
        return "reserved"
    if addr.is_private:
        return "private"
    if addr.version == 4:
        if addr in ipaddress.ip_network("100.64.0.0/10"):
            return "cgnat"
        if addr == ipaddress.IPv4Address("255.255.255.255"):
            return "broadcast"
    else:
        if addr in ipaddress.ip_network("fc00::/7"):
            return "ula"
    return None


def destination_reason(host: str) -> str | None:
    """Причина блокировки для host-литерала/имени (R17: без значений секретов)."""
    if not host:
        return "invalid_host"
    if host.lower().rstrip(".") in _METADATA_HOSTS:
        return "metadata_endpoint"
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return None                              # имя — проверяется после resolve
    return _ip_reason(addr)


def _resolve_ip(host: str) -> list[str]:
    """Резолв A/AAAA (sync; вызывается из executor'а). Кэш на время класса."""
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    out: list[str] = []
    for info in infos:
        ip = info[4][0]
        if ip not in out:
            out.append(ip)
    return out


async def _aresolve(host: str) -> list[str]:
    return await asyncio.to_thread(_resolve_ip, host)


def _trusted_hosts() -> set[str]:
    raw = str(getattr(settings, "SAFE_FETCH_TRUSTED_HOSTS", "") or "")
    hosts = {h.strip().lower() for h in raw.split(",") if h.strip()}
    if not hosts:
        hosts = {"localhost", "127.0.0.1", "::1"}
    return hosts


def _trusted_ports() -> set[int]:
    raw = str(getattr(settings, "SAFE_FETCH_TRUSTED_PORTS", "") or "")
    ports: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if part.isdigit():
            ports.add(int(part))
    return ports


def is_trusted(host: str, port: int | None) -> bool:
    """Хост/порт в отдельном env-allowlist доверенных API/локальных служб."""
    if (host or "").lower().rstrip(".") not in _trusted_hosts():
        return False
    ports = _trusted_ports()
    if not ports:
        return True
    return port in ports


def _first_blocked(ips: Iterable[str]) -> str | None:
    for ip in ips:
        reason = _ip_reason(ipaddress.ip_address(ip))
        if reason:
            return reason
    return None


#: errno `getaddrinfo`, при которых ответ DNS временный (retryable).
_TRANSIENT_DNS_ERRNOS = tuple(
    code for code in (getattr(socket, "EAI_AGAIN", None),
                      getattr(socket, "EAI_SYSTEM", None))
    if code is not None)


def _dns_error_retryable(exc: BaseException) -> bool:
    """Временный DNS-отказ (EAI_AGAIN/system) — retryable; NXDOMAIN — нет.

    Честная классификация нужна вызывающему tool-loop: временный сбой резолва
    не должен выглядеть постоянным запретом назначения."""
    if isinstance(exc, socket.gaierror):
        return getattr(exc, "errno", None) in _TRANSIENT_DNS_ERRNOS
    return True


@dataclass
class GuardedTarget:
    """Результат pre-flight проверки: нормализованный URL + валидные IP."""
    url: str
    host: str
    port: int
    scheme: str
    resolved: tuple[str, ...] = field(default_factory=tuple)


def guarded_target(url: Any, *, trusted: bool = False,
                   resolve: bool = True) -> GuardedTarget:
    """Нормализовать + проверить назначение (SSRF) ДО передачи клиенту.

    ``trusted=True`` разрешает приватные/loopback-цели, но **только** если
    хост/порт в env-allowlist (доверенные API/локальные службы). Пользовательские
    URL всегда ``trusted=False`` → внутренняя сеть блокируется.

    Raise ``SafeFetchError`` (стадии normalize/resolve)."""
    normalized = normalize_url(url)
    parts = urlsplit(normalized)
    scheme = parts.scheme
    host = parts.hostname or ""
    port = parts.port or (443 if scheme == "https" else 80)

    allow_internal = trusted and is_trusted(host, port)

    literal_reason = destination_reason(host)
    if literal_reason == "metadata_endpoint":
        raise SafeFetchError("metadata_endpoint_blocked", "resolve",
                             "destination blocked (metadata_endpoint)")
    if literal_reason and not allow_internal:
        raise SafeFetchError("destination_blocked", "resolve",
                             f"destination blocked ({literal_reason})")

    resolved: tuple[str, ...] = ()
    if literal_reason is not None and allow_internal:
        # M-MCA02-2: доверенная цель задана IP-литералом — resolve не
        # выполняется, но peer-проверка (anti-rebinding) должна иметь
        # валидированный адрес, иначе фактический server_addr даёт ложный
        # mismatch. Канонизируем сам литерал.
        try:
            resolved = (str(ipaddress.ip_address(host)),)
        except ValueError:      # pragma: no cover - нормализация уже отвергла
            resolved = ()
    elif resolve and literal_reason is None:
        try:
            resolved = tuple(_resolve_ip(host))
        except (socket.gaierror, UnicodeError, OSError) as exc:
            raise SafeFetchError("resolve_failed", "resolve",
                                 f"dns resolution failed ({type(exc).__name__})",
                                 retryable=_dns_error_retryable(exc)) from exc
        if not resolved:
            raise SafeFetchError("resolve_failed", "resolve",
                                 "dns resolution returned no addresses",
                                 retryable=True)
        reason = _first_blocked(resolved)
        if reason == "metadata_endpoint":
            raise SafeFetchError("metadata_endpoint_blocked", "resolve",
                                 "destination blocked (metadata_endpoint)")
        if reason and not allow_internal:
            raise SafeFetchError("destination_blocked", "resolve",
                                 f"destination blocked ({reason})")
    return GuardedTarget(normalized, host, port, scheme, resolved)


async def aguarded_target(url: Any, *, trusted: bool = False) -> GuardedTarget:
    """Async-обёртка ``guarded_target`` (резолв в executor'е)."""
    return await asyncio.to_thread(guarded_target, url, trusted=trusted)


# ── профили/лимиты (D5/D6) ───────────────────────────────────────────────────

@dataclass(frozen=True)
class Profile:
    name: str
    max_transmitted: int
    max_decompressed: int
    timeout: float
    concurrency: int


def _profile(name: str, *, max_bytes: int | None = None,
             timeout: float | None = None) -> Profile:
    if name == "video":
        return Profile("video", max_bytes or _int_setting(
            "SAFE_FETCH_VIDEO_MAX_BYTES", _DEFAULT_VIDEO_MAX),
            _int_setting("SAFE_FETCH_VIDEO_MAX_DECOMPRESSED_BYTES",
                         _DEFAULT_VIDEO_MAX),
            timeout or _float_setting("SAFE_FETCH_VIDEO_TIMEOUT_SECONDS",
                                      _DEFAULT_VIDEO_TIMEOUT), 2)
    if name == "image":
        cap = max_bytes or _int_setting("SAFE_FETCH_IMAGE_MAX_BYTES",
                                        _DEFAULT_IMAGE_MAX)
        return Profile("image", cap, cap,
                       timeout or _DEFAULT_HTML_TIMEOUT, 4)
    # html (default)
    return Profile("html", max_bytes or _int_setting(
        "SAFE_FETCH_HTML_MAX_BYTES", _DEFAULT_HTML_MAX),
        _int_setting("SAFE_FETCH_HTML_MAX_DECOMPRESSED_BYTES",
                     _DEFAULT_HTML_DECOMPRESSED),
        timeout or _float_setting("SAFE_FETCH_HTML_TIMEOUT_SECONDS",
                                  _DEFAULT_HTML_TIMEOUT), 8)


def _int_setting(name: str, default: int) -> int:
    try:
        value = int(getattr(settings, name, default))
    except (TypeError, ValueError):      # pragma: no cover
        return default
    return value if value > 0 else default


def _float_setting(name: str, default: float) -> float:
    try:
        value = float(getattr(settings, name, default))
    except (TypeError, ValueError):      # pragma: no cover
        return default
    return value if value > 0 else default


_semaphores: dict[str, asyncio.Semaphore] = {}


def _semaphore(name: str, limit: int) -> asyncio.Semaphore:
    sem = _semaphores.get(name)
    if sem is None:
        sem = asyncio.Semaphore(limit)
        _semaphores[name] = sem
    return sem


# ── peer-проверка (anti-rebinding, D3) ───────────────────────────────────────

def peer_allowed(response: httpx.Response, validated: Iterable[str]
                 ) -> tuple[bool, str]:
    """Сверить фактический peer-адрес с валидированным набором.

    Возвращает ``(ok, status)``; ``status ∈ {ok, mismatch, unverifiable}``.
    Сравнение — по канонической форме IP (сжатый IPv6 не даёт ложный
    mismatch между ``getaddrinfo`` и ``server_addr``)."""
    stream = (getattr(response, "extensions", None) or {}).get("network_stream")
    if stream is None:
        return True, "unverifiable"
    try:
        addr = stream.get_extra_info("server_addr")
    except Exception:      # pragma: no cover
        return True, "unverifiable"
    if not addr:
        return True, "unverifiable"
    ip = _canonical_ip(addr[0])
    allowed = {_canonical_ip(item) for item in validated}
    return (ip in allowed), "ok" if ip in allowed else "mismatch"


def _canonical_ip(value: Any) -> str:
    """Каноническая строка IP (не-IP значение — как есть)."""
    try:
        return str(ipaddress.ip_address(str(value).strip("[]")))
    except ValueError:
        return str(value)


# ── pinning соединения к валидированному адресу (anti-rebinding) ─────────────

def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(str(host or "").strip("[]"))
    except ValueError:
        return False
    return True


def _default_scheme_port(scheme: str) -> int:
    return 80 if scheme == "http" else 443


def _host_header(host: str, port: int, scheme: str) -> str:
    """Значение ``Host`` для соединения по IP: исходное имя (+нестандартный порт)."""
    host_text = f"[{host}]" if ":" in host else host
    return (host_text if port == _default_scheme_port(scheme)
            else f"{host_text}:{port}")


def _pinned_url(target: "GuardedTarget", ip: str) -> str:
    """URL запроса с адресом подключения = валидированный IP.

    Имя хоста остаётся в ``Host`` и ``sni_hostname``, поэтому vhost и проверка
    TLS-сертификата не меняются; меняется только адрес TCP-соединения."""
    host_text = f"[{ip}]" if ":" in ip else ip
    netloc = (host_text if target.port == _default_scheme_port(target.scheme)
              else f"{host_text}:{target.port}")
    parts = urlsplit(target.url)
    return urlunsplit((target.scheme, netloc, parts.path, parts.query, ""))


def _pin_candidates(target: "GuardedTarget") -> tuple[str, ...]:
    """Адреса, к которым разрешено подключаться в этой попытке.

    Только адреса из набора, который ``guarded_target`` уже проверил SSRF-
    политикой. IP-литерал в URL не требует pinning (там уже нет DNS)."""
    if _is_ip_literal(target.host):
        return ()
    out: list[str] = []
    for ip in target.resolved:
        if not _is_ip_literal(ip):
            continue
        canonical = _canonical_ip(ip)
        if canonical not in out:
            out.append(canonical)
    return tuple(out)[:_MAX_PIN_CANDIDATES]


def _proxy_active_for(scheme: str) -> bool:
    """Задан ли env-прокси для схемы (httpx ``trust_env``).

    При прокси peer — адрес прокси, а не назначения: pinning по IP сломал бы
    TLS-проверку туннеля, поэтому остаётся прежний путь (URL с именем + peer-
    проверка). В production прокси не задан (recon: ``PROXY_ENV`` пусто)."""
    for key in ("all_proxy", f"{scheme}_proxy"):
        for name in (key, key.upper()):
            if str(os.environ.get(name, "") or "").strip():
                return True
    return False


def _body_replayable(content: Any, json_body: Any) -> bool:
    """Можно ли повторить тело запроса на другой адрес той же попытки."""
    if json_body is not None:
        return True
    return content is None or isinstance(
        content, (bytes, bytearray, memoryview, str))


def _is_tls_failure(exc: BaseException) -> bool:
    """TLS-рукопожатие/сертификат в цепочке причин transport-ошибки.

    Отдельная классификация нужна, чтобы (а) не повторять заведомо невалидное
    TLS-соединение на следующих адресах, (б) не маскировать нарушение
    сертификата ни под retryable transport-сбой, ни под запрет назначения
    (``destination_blocked``). Проверка TLS при этом не ослабляется."""
    cur: BaseException | None = exc
    for _ in range(8):
        if cur is None:
            return False
        if isinstance(cur, ssl.SSLError):
            return True
        cur = cur.__cause__ or cur.__context__
    return False


def _connect_failure(exc: BaseException, reason: str, *,
                     retryable: bool) -> SafeFetchError:
    """Transport-ошибка подключения → ``SafeFetchError`` с верной retryable."""
    if _is_tls_failure(exc):
        return SafeFetchError("client_error", "connect",
                              "tls handshake failed", retryable=False)
    return SafeFetchError("client_error", "connect", reason,
                          retryable=retryable)


# ── SafeFetcher (D1/D5/D6/D7) ────────────────────────────────────────────────

@dataclass
class SafeFetchResponse:
    status_code: int
    headers: httpx.Headers
    content: bytes
    url: str

    def text(self) -> str:
        encoding = None
        try:
            ctype = self.headers.get("content-type", "")
            m = re.search(r"charset=([\w\-]+)", ctype, re.I)
            if m:
                encoding = m.group(1)
        except Exception:      # pragma: no cover
            encoding = None
        try:
            return self.content.decode(encoding or "utf-8", errors="replace")
        except LookupError:    # pragma: no cover
            return self.content.decode("utf-8", errors="replace")


class SafeFetchText(str):
    """Text payload carrying the SafeFetchResponse status metadata.

    A str subclass keeps every existing caller/equality path intact while
    letting policy-aware consumers (factcheck primary opening) distinguish
    HTTP 403/404 bodies from a real opened document without a second request.
    """

    status_code: int
    final_url: str

    def __new__(cls, text: str, *, status_code: int = 0,
                final_url: str = ""):
        obj = super().__new__(cls, str(text or ""))
        obj.status_code = int(status_code or 0)
        obj.final_url = str(final_url or "")
        return obj


#: Generic page-availability markers (formal HTML/challenge/error shells; no
#: subject or domain semantics): short browser/JS/403/error placeholders are
#: not document content. Anchored Russian generic error forms avoid matching
#: legitimate prose that quotes those phrases.
_PAGE_UNAVAILABLE_RE = re.compile(
    r"(checking your browser\s+before accessing|"
    r"enable javascript(?:\s+and\s+cookies)?\s+to\s+continue|"
    r"please confirm\s+that\s+you\s+are\s+not\s+a\s+robot|"
    r"request\s+blocked|request\s+could\s+not\s+be\s+satisfied|"
    r"404\s+not\s+found|page\s+not\s+found|403\s+ERROR|"
    r"payment_required|we're working on getting this fixed|"
    r"please enable javascript|javascript\s+is\s+disabled|"
    r"security\s+service\s+to\s+protect\s+itself\s+from\s+online\s+attacks|"
    r"access\s+from\s+this\s+ip\s+region\s+is\s+restricted|"
    r"пожалуйста,?\s+подтвердите,?\s+что\s+вы\s+не\s+робот|"
    r"включите\s+javascript(?:\s+и\s+cookies)?(?:\s+для\s+продолжения)?|"
    r"^загрузка\s+проверки(?:\.{0,3}|…)?$|"
    r"^доступ\s+запрещ[её]н\.?\s+ошибка\s+403(?:\.|$)|"
    r"такой\s+страницы\s+не\s+нашлось|"
    r"выполняется\s+перенаправление)",
    re.IGNORECASE)
_HTTP_ERROR_SHELL_RE = re.compile(
    r"^\s*(?:400|401|403|404|405|408|410|429|500|501|502|503|504|505|507|508|511)"
    r"\s+(?:error|forbidden|not\s+found|internal\s+server\s+error|"
    r"bad\s+gateway|service\s+(?:temporarily\s+)?unavailable|"
    r"gateway\s+timeout|http\s+version\s+not\s+supported|"
    r"too\s+many\s+requests|unauthorized|"
    r"access\s+denied|not\s+implemented|loop\s+detected|"
    r"insufficient\s+storage|bandwidth\s+limit\s+exceeded|"
    r"network\s+authentication\s+required)\b",
    re.IGNORECASE)
_GENERIC_ERROR_SHELL_RE = re.compile(
    r"^(?:internal\s+server\s+error|server\s+error|bad\s+gateway|"
    r"service\s+(?:temporarily\s+)?unavailable|gateway\s+timeout|"
    r"http\s+version\s+not\s+supported|access\s+denied)"
    r"(?:\s+(?:nginx(?:/[\d.]+)?|cloudflare|openresty))*"
    r"(?:\s*[.!?…:;,\-—]\s*[^.!?…\n]{0,120}\.?)?$",
    re.IGNORECASE)
_SHELL_LINE_RE = re.compile(
    r"^(?:такой\s+страницы\s+не\s+нашлось|страница\s+не\s+найдена|"
    r"сервис\s+недоступен|слишком\s+много\s+запросов|"
    r"выполняется\s+перенаправление\.{0,3}|please\s+wait\b.*|"
    r"redirecting\.{0,3}|access\s+denied|internal\s+server\s+error)$",
    re.IGNORECASE)


def looks_like_unusable_page(text: str) -> bool:
    """True for empty/challenge/HTTP-error/login-shell pages that are not
    document content. Formal availability check only; never classifies
    meaning."""
    raw = str(text or "")
    body = " ".join(raw.split())
    if not body:
        return True
    if len(body) < 3500:
        if (_PAGE_UNAVAILABLE_RE.search(body)
                or _HTTP_ERROR_SHELL_RE.search(body)
                or _GENERIC_ERROR_SHELL_RE.match(body)):
            return True
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if any(_SHELL_LINE_RE.match(ln) for ln in lines):
            return True
    if len(body) < 64 and len(body.split()) <= 3 and not re.search(
            r"[.!?…:]", body):
        return True
    return False


class SafeFetcher:
    """Общий безопасный fetch-контур (единственный; второй запрещён)."""

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._client = client

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(follow_redirects=False, timeout=None)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # -- внутренний цикл с ручными redirect'ами и peer-проверкой --
    async def _request(self, url: str, *, profile: Profile, method: str,
                       headers: dict, json_body: Any, content: Any,
                       client: httpx.AsyncClient | None,
                       trusted: bool) -> tuple[httpx.Response, str]:
        http = client or self._get_client()
        base_headers = {"User-Agent": _USER_AGENT, "Accept-Encoding": "identity"}
        if headers:
            base_headers.update(headers)
        # Резолв/валидация — ровно один раз на хоп; та же самая попытка затем
        # используется для pinning соединения (без повторного resolve).
        target = await aguarded_target(url, trusted=trusted)
        for _ in range(_DEFAULT_MAX_REDIRECTS + 1):
            response = await self._send(
                http, target, profile=profile, method=method,
                headers=base_headers, json_body=json_body, content=content)
            ok, status = peer_allowed(response, target.resolved)
            if not ok:
                await response.aclose()
                raise SafeFetchError("destination_blocked", "connect",
                                     "actual peer address not validated")
            if status == "unverifiable":
                logger.warning(
                    "[safe_fetch] peer unverifiable (no network_stream) | "
                    "host=%s | stage=connect", target.host)
            if (response.status_code in (301, 302, 303, 307, 308)
                    and response.headers.get("location")):
                location = response.headers["location"]
                await response.aclose()
                next_url = urljoin(target.url, location)
                try:
                    target = await aguarded_target(next_url, trusted=trusted)
                except SafeFetchError as exc:
                    code = ("redirect_blocked"
                            if exc.code in ("destination_blocked",
                                            "metadata_endpoint_blocked")
                            else exc.code)
                    raise SafeFetchError(code, "redirect",
                                         f"redirect blocked ({exc.code})") from exc
                continue
            return response, target.url
        raise SafeFetchError("too_many_redirects", "redirect",
                             f"more than {_DEFAULT_MAX_REDIRECTS} redirects")

    async def _send(self, http: httpx.AsyncClient, target: GuardedTarget, *,
                    profile: Profile, method: str, headers: dict,
                    json_body: Any, content: Any) -> httpx.Response:
        """Отправить запрос, подключившись к валидированному адресу (pinning).

        Причина отказа 2.58.199: DNS-ответ для одного хоста ротируется, и
        снимок ``guarded_target`` не обязан совпадать с адресом, который выберет
        транспорт при connect. Здесь адрес подключения берётся из набора,
        проверенного SSRF-политикой **для этой же попытки**: URL запроса
        указывает на конкретный IP, а исходное имя уходит в ``Host`` и
        ``sni_hostname``. Повторного разрешения имени транспортом нет, поэтому
        peer не может измениться после валидации; peer вне набора по-прежнему
        блокируется в ``_request``."""
        pins = _pin_candidates(target)
        if not pins or _proxy_active_for(target.scheme):
            try:
                return await self._send_once(
                    http, target, target.url, headers, profile=profile,
                    method=method, json_body=json_body, content=content,
                    sni=None)
            except httpx.ConnectError as exc:
                raise _connect_failure(exc, "connect failed",
                                       retryable=True) from exc
        replayable = _body_replayable(content, json_body)
        last_error: Exception | None = None
        for index, ip in enumerate(pins):
            try:
                return await self._send_once(
                    http, target, _pinned_url(target, ip), headers,
                    profile=profile, method=method, json_body=json_body,
                    content=content, sni=target.host)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                if _is_tls_failure(exc):
                    # Невалидный сертификат не «лечится» другим адресом: сразу
                    # честный не-retryable отказ вместо обхода проверки.
                    raise _connect_failure(exc, "connect failed",
                                           retryable=True) from exc
                last_error = exc
                if not replayable or index + 1 >= len(pins):
                    break
                logger.info("[safe_fetch] pinned connect failed | host=%s | "
                            "next validated address", target.host)
        if isinstance(last_error, httpx.TimeoutException):
            raise SafeFetchError("safe_fetch_timeout", "connect",
                                 "connect timeout", retryable=True
                                 ) from last_error
        raise SafeFetchError(
            "client_error", "connect",
            f"connect failed ({type(last_error).__name__})",
            retryable=True) from last_error

    async def _send_once(self, http: httpx.AsyncClient, target: GuardedTarget,
                         url: str, headers: dict, *, profile: Profile,
                         method: str, json_body: Any, content: Any,
                         sni: str | None) -> httpx.Response:
        send_headers = dict(headers)
        if url != target.url:
            # Соединение идёт по IP: vhost/HTTP требуют исходное имя.
            send_headers["Host"] = _host_header(target.host, target.port,
                                                target.scheme)
        extensions = ({"sni_hostname": sni}
                      if sni and target.scheme == "https" else None)
        request = http.build_request(
            method, url, headers=send_headers, json=json_body,
            content=content, timeout=profile.timeout, extensions=extensions)
        # B-MCA02-1/ADR-1027-5 D5: per-request профильный timeout
        # (connect/read/write/pool). httpx 0.28 `send` не принимает
        # `timeout=`, поэтому значение задаётся на `build_request`;
        # иначе клиент с `timeout=None` не ограничивал бы запрос вообще.
        try:
            return await http.send(
                request, stream=True, follow_redirects=False)
        except (httpx.TimeoutException, httpx.ConnectError):
            # Классифицирует вызывающий: pinned-цикл пробует следующий адрес,
            # обычный путь отдаёт таймаут/connect-ошибку наверх.
            raise
        except httpx.HTTPError as exc:
            raise SafeFetchError("client_error", "connect",
                                 f"transport error ({type(exc).__name__})",
                                 retryable=True) from exc

    async def fetch(self, url: str, *, profile: str = "html",
                    method: str = "GET", headers: dict | None = None,
                    json_body: Any = None, content: Any = None,
                    client: httpx.AsyncClient | None = None,
                    trusted: bool = False, max_bytes: int | None = None,
                    timeout: float | None = None) -> SafeFetchResponse:
        """Потоково прочитать ответ с лимитами (переданные+распакованные)."""
        prof = _profile(profile, max_bytes=max_bytes, timeout=timeout)
        sem = _semaphore(prof.name, prof.concurrency)
        host_ref = final_url_if(url)
        await self._emit("start", "INFO", host_ref)
        async with sem:
            started = time.monotonic()
            response = None
            final_url = final_url_if(url)
            try:
                # Общий deadline профиля поверх per-phase httpx-timeout:
                # гарантирует возврат даже на транспортах/стримах, где
                # per-phase таймаут не срабатывает (B-MCA02-1, SC-06).
                async with asyncio.timeout(prof.timeout):
                    response, final_url = await self._request(
                        url, profile=prof, method=method,
                        headers=headers or {}, json_body=json_body,
                        content=content, client=client, trusted=trusted)
                    body, decoded = await self._read_stream(response, prof)
            except SafeFetchError as exc:
                await self._emit_failure(final_url, exc, started)
                raise
            except (TimeoutError, httpx.TimeoutException) as exc:
                err = SafeFetchError("safe_fetch_timeout", "stream",
                                     "request timeout", retryable=True)
                await self._emit_failure(final_url, err, started)
                raise err from exc
            finally:
                if response is not None:
                    await response.aclose()
        await self._emit("success", "INFO", final_url,
                         duration_ms=int((time.monotonic() - started) * 1000))
        return SafeFetchResponse(response.status_code, response.headers,
                                 body, final_url)

    async def _read_stream(self, response: httpx.Response, prof: Profile
                           ) -> tuple[bytes, int]:
        buf = bytearray()
        decoded = 0
        try:
            async for chunk in response.aiter_bytes(_READ_CHUNK):
                decoded += len(chunk)
                if decoded > prof.max_decompressed:
                    raise SafeFetchError(
                        "decompressed_too_large", "decompress",
                        f"decompressed body exceeds {prof.max_decompressed}")
                if response.num_bytes_downloaded > prof.max_transmitted:
                    raise SafeFetchError(
                        "too_many_bytes", "stream",
                        f"transmitted body exceeds {prof.max_transmitted}")
                buf.extend(chunk)
        except httpx.TimeoutException:
            # Пробрасываем таймаут наверх: `fetch`/`stream_to_file` переводят
            # его в `safe_fetch_timeout` (стадия stream). Не маскируем под
            # обычный client_error.
            raise
        except httpx.HTTPError as exc:
            raise SafeFetchError("client_error", "stream",
                                 f"stream error ({type(exc).__name__})",
                                 retryable=True) from exc
        return bytes(buf), decoded

    async def fetch_text(self, url: str, *, client: httpx.AsyncClient | None = None,
                         profile: str = "html", headers: dict | None = None,
                         max_bytes: int | None = None,
                         timeout: float | None = None,
                         trusted: bool = False) -> str:
        resp = await self.fetch(url, profile=profile, client=client,
                                headers=headers, max_bytes=max_bytes,
                                timeout=timeout, trusted=trusted)
        return SafeFetchText(resp.text(), status_code=resp.status_code,
                             final_url=resp.url)

    async def fetch_json(self, url: str, *, method: str = "GET",
                         json_body: Any = None, headers: dict | None = None,
                         client: httpx.AsyncClient | None = None,
                         profile: str = "html", trusted: bool = True,
                         max_bytes: int | None = None) -> Any:
        import json as _json
        resp = await self.fetch(url, profile=profile, method=method,
                                json_body=json_body, headers=headers,
                                client=client, trusted=trusted,
                                max_bytes=max_bytes)
        return _json.loads(resp.text())

    async def stream_to_file(self, url: str, dest_path: str, *,
                             profile: str = "video",
                             headers: dict | None = None,
                             client: httpx.AsyncClient | None = None,
                             trusted: bool = False,
                             max_bytes: int | None = None,
                             timeout: float | None = None,
                             progress_cb=None) -> int:
        """Загрузить поток на диск отдельным профилем (HTML-лимит не применён)."""
        prof = _profile(profile, max_bytes=max_bytes, timeout=timeout)
        sem = _semaphore(prof.name, prof.concurrency)
        host_ref = final_url_if(url)
        await self._emit("start", "INFO", host_ref)
        async with sem:
            started = time.monotonic()
            response = None
            written = 0
            failed = True
            try:
                # B-MCA02-1 (SC-06): профильный deadline и для выгрузки на диск.
                async with asyncio.timeout(prof.timeout):
                    response, _ = await self._request(
                        url, profile=prof, method="GET", headers=headers or {},
                        json_body=None, content=None, client=client,
                        trusted=trusted)
                    with open(dest_path, "wb") as fh:
                        async for chunk in response.aiter_bytes(_READ_CHUNK):
                            written += len(chunk)
                            if written > prof.max_decompressed:
                                raise SafeFetchError(
                                    "too_many_bytes", "stream",
                                    f"file exceeds {prof.max_decompressed}")
                            if response.num_bytes_downloaded > prof.max_transmitted:
                                raise SafeFetchError(
                                    "too_many_bytes", "stream",
                                    f"transmitted exceeds {prof.max_transmitted}")
                            fh.write(chunk)
                            if progress_cb is not None:
                                try:
                                    progress_cb({"status": "downloading",
                                                 "downloaded_bytes": written})
                                except Exception:
                                    logger.debug(
                                        "[safe_fetch] progress_cb failed",
                                        exc_info=True)
                failed = False
                await self._emit("success", "INFO", host_ref,
                                 duration_ms=int((time.monotonic() - started)
                                                 * 1000))
                return written
            except SafeFetchError as exc:
                await self._emit_failure(host_ref, exc, started)
                raise
            except (TimeoutError, httpx.TimeoutException) as exc:
                err = SafeFetchError("safe_fetch_timeout", "stream",
                                     "download timeout", retryable=True)
                await self._emit_failure(host_ref, err, started)
                raise err from exc
            finally:
                if response is not None:
                    await response.aclose()
                if failed:
                    # L-MCA02-4: не оставлять частично записанный файл.
                    try:
                        os.unlink(dest_path)
                    except OSError:
                        pass

    @staticmethod
    async def _emit(outcome: str, level: str, host_ref: str,
                    **fields) -> None:
        """Событие MCA-13 (start/terminal outcome); fail-open."""
        try:
            emit_mca_event("safe_fetch", outcome=outcome, level=level,
                           component="safe_fetch", entity_id=host_ref,
                           **fields)
        except Exception:      # события не рвут fetch
            return

    @staticmethod
    async def _emit_failure(host_ref: str, exc: SafeFetchError,
                            started: float) -> None:
        """Событие MCA-13 (terminal outcome) для блокировок/ошибок."""
        await SafeFetcher._emit(
            "failed", "ERROR", host_ref,
            duration_ms=int((time.monotonic() - started) * 1000),
            **exc.to_event_fields())


def final_url_if(url: str) -> str:
    """R17-safe идентификатор цели (host без query) для событий/логов."""
    try:
        parts = urlsplit(str(url))
        return (parts.hostname or "")[:120]
    except Exception:      # pragma: no cover
        return ""


# ── pre-flight для подпроцессов/медиа (D4) ───────────────────────────────────

def guard_subprocess_target(url: str, *, trusted: bool = False) -> str:
    """Pre-flight контроль назначения перед передачей URL в yt-dlp/Cobalt/медиа."""
    return guarded_target(url, trusted=trusted).url


# ── egress-guard: in-process loopback HTTP CONNECT/absolute-URI прокси (D4) ──

class EgressGuard:
    """Минимальный loopback HTTP-прокси, применяющий destination-политику.

    Поддерживает ``CONNECT host:port`` (HTTPS-туннель) и absolute-URI
    (plain HTTP). Каждый таргет проходит ту же SSRF-политику. Опционально
    цепляется к существующему upstream-прокси (``SAFE_FETCH_UPSTREAM_PROXY``),
    чтобы не ломать гео/резидентный доступ.
    """

    _MAX_HEADER_BYTES = 32 * 1024

    def __init__(self) -> None:
        self._server: asyncio.AbstractServer | None = None
        self._port: int | None = None
        self._lock = asyncio.Lock()

    @property
    def url(self) -> str | None:
        return f"http://127.0.0.1:{self._port}" if self._port else None

    @property
    def available(self) -> bool:
        return self._port is not None

    async def start(self) -> str | None:
        async with self._lock:
            if self._port is not None:
                return self.url
            try:
                self._server = await asyncio.start_server(
                    self._handle, "127.0.0.1", 0)
            except OSError:
                logger.warning("[egress_guard] start failed", exc_info=True)
                return None
            self._port = self._server.sockets[0].getsockname()[1]
            logger.info("[egress_guard] listening | port=%d", self._port)
            return self.url

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            try:
                await asyncio.wait_for(self._server.wait_closed(), timeout=2.0)
            except Exception:      # pragma: no cover - shutdown не должен висеть
                pass
            self._server = None
            self._port = None

    async def _read_headers(self, reader: asyncio.StreamReader
                            ) -> tuple[str, list[str], bytes]:
        raw = bytearray()
        line = await reader.readline()
        if not line:
            raise ConnectionError("empty request")
        raw.extend(line)
        request_line = line.decode("latin-1").rstrip("\r\n")
        headers: list[str] = []
        while True:
            line = await reader.readline()
            raw.extend(line)
            if len(raw) > self._MAX_HEADER_BYTES:
                raise ConnectionError("headers too large")
            if line in (b"\r\n", b"\n", b""):
                break
            headers.append(line.decode("latin-1").rstrip("\r\n"))
        return request_line, headers, bytes(raw)

    async def _handle(self, reader: asyncio.StreamReader,
                      writer: asyncio.StreamWriter) -> None:
        try:
            request_line, headers, _ = await self._read_headers(reader)
            parts = request_line.split(" ")
            if len(parts) < 3:
                await self._deny(writer, 400, "bad_request")
                return
            method, target, _version = parts[0], parts[1], parts[2]
            if method.upper() == "CONNECT":
                await self._handle_connect(target, reader, writer)
            else:
                await self._handle_absolute(method, target, headers,
                                            reader, writer)
        except Exception as exc:      # fail-closed для прокси
            logger.warning("[egress_guard] handler error | exc=%s",
                           type(exc).__name__)
        finally:
            try:
                writer.close()
            except Exception:      # pragma: no cover
                pass

    def _check(self, host: str, port: int) -> str | None:
        """Причина блокировки цели (или None). Политика как у SafeFetcher."""
        try:
            guarded_target(f"http://{_hostport(host, port)}/", trusted=False)
        except SafeFetchError as exc:
            return exc.code
        return None

    async def _handle_connect(self, target: str, reader: asyncio.StreamReader,
                              writer: asyncio.StreamWriter) -> None:
        host, port = _split_hostport(target, default=443)
        reason = self._check(host, port)
        if reason:
            await self._deny(writer, 403, reason)
            return
        try:
            up_reader, up_writer = await _open_upstream(host, port)
        except OSError:
            await self._deny(writer, 502, "connect_failed")
            return
        writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        await writer.drain()
        await _pipe(reader, writer, up_reader, up_writer)

    async def _handle_absolute(self, method: str, target: str,
                               headers: list[str],
                               reader: asyncio.StreamReader,
                               writer: asyncio.StreamWriter) -> None:
        try:
            parts = urlsplit(target)
        except ValueError:
            await self._deny(writer, 400, "bad_target")
            return
        host = parts.hostname or ""
        port = parts.port or (443 if parts.scheme == "https" else 80)
        reason = self._check(host, port)
        if reason:
            await self._deny(writer, 403, reason)
            return
        path = urlunsplit(("", "", parts.path or "/", parts.query, ""))
        out_headers = [h for h in headers
                       if not h.lower().startswith(("proxy-connection",
                                                    "connection"))]
        out = bytearray()
        out.extend(f"{method} {path} HTTP/1.1\r\n".encode("latin-1"))
        if not any(h.lower().startswith("host:") for h in out_headers):
            out.extend(f"Host: {_hostport(host, port)}\r\n".encode("latin-1"))
        for h in out_headers:
            out.extend(f"{h}\r\n".encode("latin-1"))
        out.extend(b"Connection: close\r\n\r\n")
        try:
            up_reader, up_writer = await _open_upstream(host, port)
        except OSError:
            await self._deny(writer, 502, "connect_failed")
            return
        up_writer.write(bytes(out))
        await up_writer.drain()
        await _pipe_directional(up_reader, writer)
        up_writer.close()

    @staticmethod
    async def _deny(writer: asyncio.StreamWriter, status: int, reason: str) -> None:
        body = f"blocked: {reason}".encode("latin-1")
        writer.write(
            f"HTTP/1.1 {status} Blocked\r\n"
            f"Content-Length: {len(body)}\r\n"
            "Connection: close\r\n\r\n".encode("latin-1") + body)
        try:
            await writer.drain()
        except Exception:      # pragma: no cover
            pass


def _hostport(host: str, port: int) -> str:
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def _split_hostport(target: str, default: int) -> tuple[str, int]:
    host, _, port_s = target.rpartition(":")
    if not host:
        return target.strip("[]"), default
    try:
        return host.strip("[]"), int(port_s)
    except ValueError:
        return target.strip("[]"), default


async def _open_upstream(host: str, port: int
                         ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """Открыть соединение с целью (напрямую или через upstream-прокси)."""
    upstream = str(getattr(settings, "SAFE_FETCH_UPSTREAM_PROXY", "") or "").strip()
    if upstream:
        up = urlsplit(upstream)
        up_host = up.hostname or ""
        up_port = up.port or 8080
        reader, writer = await asyncio.open_connection(up_host, up_port)
        auth = ""
        if up.username:
            import base64
            token = base64.b64encode(
                f"{up.username}:{up.password or ''}".encode()).decode()
            auth = f"Proxy-Authorization: Basic {token}\r\n"
        writer.write(
            f"CONNECT {_hostport(host, port)} HTTP/1.1\r\n"
            f"Host: {_hostport(host, port)}\r\n{auth}\r\n".encode("latin-1"))
        await writer.drain()
        status_line = await reader.readline()
        if b" 200 " not in status_line:
            writer.close()
            raise OSError(f"upstream proxy refused: "
                          f"{status_line.decode('latin-1').strip()[:40]}")
        while True:
            line = await reader.readline()
            if line in (b"\r\n", b"\n", b""):
                break
        return reader, writer
    return await asyncio.open_connection(host, port)


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter,
                up_reader: asyncio.StreamReader,
                up_writer: asyncio.StreamWriter) -> None:
    async def _pump(src: asyncio.StreamReader, dst: asyncio.StreamWriter):
        try:
            while True:
                data = await src.read(_READ_CHUNK)
                if not data:
                    break
                dst.write(data)
                await dst.drain()
        except Exception:      # pragma: no cover
            pass
        finally:
            # Закрыть приёмник на EOF — иначе keep-alive-туннель висит
            # до бесконечности (важно и для чистого shutdown guard'а).
            try:
                dst.close()
            except Exception:      # pragma: no cover
                pass

    await asyncio.gather(
        _pump(reader, up_writer), _pump(up_reader, writer),
        return_exceptions=True)
    for w in (up_writer, writer):
        try:
            w.close()
        except Exception:      # pragma: no cover
            pass


async def _pipe_directional(reader: asyncio.StreamReader,
                            writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            data = await reader.read(_READ_CHUNK)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except Exception:      # pragma: no cover
        pass


_guard: EgressGuard | None = None
_guard_loop: object | None = None


def get_egress_guard() -> EgressGuard:
    global _guard
    if _guard is None:
        _guard = EgressGuard()
    return _guard


async def ensure_egress_guard() -> str | None:
    """Запустить egress-guard (loopback) и вернуть proxy-URL (или None).

    Guard привязан к текущему event loop (пересоздаётся при смене loop —
    важно для тестов; в проде loop один)."""
    global _guard, _guard_loop
    if not mca_gates.egress_guard_enabled():
        return None
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:      # pragma: no cover - нет loop
        return None
    if _guard is None or _guard_loop is not loop:
        _guard = EgressGuard()
        _guard_loop = loop
    url = await _guard.start()
    if url is None:
        emit_mca_event("safe_fetch", outcome="failed", level="WARN",
                       component="egress_guard",
                       reason_code="egress_guard_unavailable")
    return url


def egress_proxy_url() -> str | None:
    """Proxy-URL guard'а, если он уже запущен (никогда не бросает)."""
    if not mca_gates.egress_guard_enabled():
        return None
    guard = _guard
    return guard.url if guard is not None and guard.available else None


def apply_egress_proxy(url: str | None = None) -> str | None:
    """Proxy для httpx/aiohttp-клиентов (guard или None при OFF/недоступности)."""
    return url or egress_proxy_url()


def apply_egress_to_ytdlp_opts(opts: dict) -> dict:
    """Добавить egress-guard в yt-dlp opts (если включён и не задан свой proxy).

    Существующий ``proxy`` (гео/резидентный) НЕ перезаписывается; в этом случае
    остаётся pre-flight контроль (честный residual risk)."""
    proxy = egress_proxy_url()
    if proxy and not (opts.get("proxy") or "").strip():
        opts["proxy"] = proxy
    return opts
