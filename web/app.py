"""Epic 85 (84.4/84.7/84.21.2, T-615/T-618/T-661) — FastAPI-приложение TMA-админки.

Фабрика create_app(cache) вызывается из bot.py (один event loop — R2/R3);
app.state.cache — ОБЩИЙ объект ConfigCache для aiogram и FastAPI.
Lifespan: cache.init() при старте (идемпотентно; R6 — PG down не блокирует
бот), на выходе — НИЧЕГО не закрывает (закрытие пула — в bot.py on_shutdown,
ровно один раз).

Статика (84.21.2): CacheControlStaticFiles — для index.html/app.js/.css
`Cache-Control: no-cache` (ре-валидация через ETag при каждом входе — обход
кэша Telegram WebView), остальное — public, max-age=86400. index.html
отдаётся через маршрут /web/ и /web/index.html с подстановкой
__APP_VERSION__ → актуальная версия (только в `?v=` у скриптов — версиони-
рование без хэш-имён). / → /web/.
"""
import hashlib
import logging
import re
import time
from pathlib import Path
from contextlib import asynccontextmanager
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from config.settings import APP_VERSION, settings
from services.config_cache import ConfigCache
from services import media_share

logger = logging.getLogger(__name__)

_VERSION_TAG = "__APP_VERSION__"

# F4 10.16 (ADR-1016-2 §3, T-1653/ревью-итерация 1): CSP для HTML миниаппа.
# `script-src 'self' 'unsafe-eval'` — ВАРИАНТ A ревью: self-host использует
# FULL-сборку Vue (`vue.global.prod.min.js`), чей рантайм-компилятор вызывает
# `Function()` (compileToFunction) при компиляции in-DOM шаблонов (#app,
# `template: '#kv-editor-tpl'`). Без 'unsafe-eval' браузер бросает EvalError
# на монтировании → белый экран (прод-ломающий дефект, выявлен @Reviewer).
# ВАРИАНТ B (runtime-only сборка + предкомпилированные render-функции)
# требовал бы перевода всего in-DOM канона (`index.html` ~2900 строк) в
# `h(...)` — большой риск регрессии фронта; выбран минимально-рискованный A.
# Внешние скрипты по-прежнему запрещены ('self'); 'unsafe-inline' НЕТ —
# все скрипты вынесены в файлы (vendor/*, app.js, telegram-init.js).
# `style-src 'unsafe-inline'` необходим: Vue биндит `:style` (inline
# style-атрибуты) и есть динамические стили — полный отказ вне скоупа.
# `frame-ancestors` — чтобы Telegram Web/WebView мог встроить приложение.
# `connect-src 'self'` — API same-origin.
# CSP применяется только к HTML (web_index), НЕ к /api (initData не ломаем).
_CSP_HTML = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-eval'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "frame-ancestors https://web.telegram.org https://*.telegram.org; "
    "base-uri 'self'; "
    "object-src 'none'; "
    "form-action 'self'"
)

# Раунд 3 (T-687): MIME по расширению опубликованного файла (3.1).
_EXT_MEDIA_TYPES = {
    "mp4": "video/mp4",
    "webm": "video/webm",
    "mov": "video/quicktime",
    "mkv": "video/x-matroska",
    "avi": "video/x-msvideo",
}


# Content fingerprints for public static assets. HTML itself (and private API
# responses) stay no-store; immutable caching is granted only when the URL
# carries the exact hash of the served bytes, so an old/rolled-back client
# keeps a coherently cached asset group while new HTML fetches fresh groups.
_HASH_CACHE: dict[tuple[str, int, int], str] = {}


def _file_hash(path: str | Path) -> str:
    try:
        p = str(path)
        st = __import__("os").stat(p)
        key = (p, st.st_mtime_ns, st.st_size)
        cached = _HASH_CACHE.get(key)
        if cached:
            return cached
        with open(p, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()[:12]
        _HASH_CACHE[key] = digest
        return digest
    except OSError:
        return ""


def _hash_query_matches(scope, full_path) -> bool:
    try:
        raw = scope.get("query_string", b"")
        qs = parse_qs(raw.decode("latin-1")) if isinstance(raw, bytes) else parse_qs(str(raw))
        supplied = (qs.get("h") or [""])[0]
        if not supplied:
            return False
        expected = _file_hash(full_path)
        return bool(expected) and supplied == expected
    except Exception:
        return False


class CacheControlStaticFiles(StaticFiles):
    """84.21.2: Cache-Control для веб-файлов (обход кэша WebView + ETag/304).
    Имя файла — из full_path (аргумент супер-метода): на 304 Starlette отдаёт
    NotModifiedResponse ПОСЛЕ супер-вызова с тем же path-аргументом, поэтому
    определяем суффикс ДО/через full_path, а не через resp.path — иначе
    Cache-Control теряется на 304-ответах (ревью-блокер)."""

    _DOC_SUFFIXES = (".html", ".htm")
    _IMMUTABLE_SUFFIXES = (".js", ".css")

    def file_response(self, full_path, stat_result, scope,
                      status_code: int = 200):
        # Определяем суффикс ДО супер-вызова: 304-ответ (NotModifiedResponse)
        # НЕ несёт path — тогда header не попал бы на повторную валидацию.
        suffix = str(full_path).rsplit("/", 1)[-1].lower()
        is_doc = suffix.endswith(self._DOC_SUFFIXES)
        is_immutable_asset = suffix.endswith(self._IMMUTABLE_SUFFIXES)
        resp = super().file_response(full_path, stat_result, scope,
                                     status_code)
        if is_doc:
            # Mutable HTML documents are always revalidated, even when a
            # caller supplies a matching `h` query (never 1-year immutable).
            resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        elif is_immutable_asset:
            if _hash_query_matches(scope, full_path):
                resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            else:
                resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        else:
            resp.headers["Cache-Control"] = "public, max-age=86400"
        return resp


def _fingerprint_html(text: str) -> str:
    """Substitute __APP_VERSION__ and append content hash `&h=` to local
    versioned static asset URLs (immutable cache only for exact bytes)."""
    from pathlib import Path
    web_root = Path(__file__).resolve().parent
    project_root = web_root.parent

    def repl(match):
        quote, url = match.group(1), match.group(2)
        path_part = url.split("?", 1)[0]
        if path_part.startswith("/web/"):
            rel = path_part[len("/web/"):]
            fs = web_root / rel
        elif path_part.startswith("/static/"):
            rel = path_part[len("/static/"):]
            fs = web_root / "static" / rel
        else:
            return quote + url + quote
        digest = _file_hash(fs)
        if path_part == "/static/app.css":
            try:
                digest = hashlib.sha256(
                    _render_app_css().encode("utf-8")).hexdigest()[:12]
            except Exception:
                pass
        if digest:
            return f"{quote}{path_part}?v={APP_VERSION}&h={digest}{quote}"
        return f"{quote}{path_part}?v={APP_VERSION}{quote}"

    pattern = re.compile(r"""(["'])(/(?:web|static)/[^"'?]+)\?v=__APP_VERSION__\1""")
    return pattern.sub(repl, text)


def _render_index() -> str:
    """index.html с подстановкой __APP_VERSION__ и fingerprint `&h=`."""
    from pathlib import Path
    src = Path(__file__).resolve().parent / "index.html"
    text = src.read_text(encoding="utf-8")
    return _fingerprint_html(text).replace(_VERSION_TAG, APP_VERSION)


def _render_app_css() -> str:
    """F4 10.16: CSS-канон вынесен из inline <style> в web/static/app.css,
    но внутри @font-face остался `?v=__APP_VERSION__` (R10.8-5 cache-bust
    субсета шрифта, max-age=86400). Статика не проходит подстановку — поэтому
    app.css отдаём выделенным маршрутом с той же заменой, что и index.html.

    Ревью-итерация 1 (Low): на чистом клоне без собранного `web/static/app.css`
    create_app НЕ должен падать (как и mount /static) — отдаём пустой CSS."""
    from pathlib import Path
    src = Path(__file__).resolve().parent / "static" / "app.css"
    try:
        text = src.read_text(encoding="utf-8")
    except OSError:
        logger.warning("[webapp] web/static/app.css отсутствует — отдаю пустой "
                       "CSS (сборка не выполнена)")
        return ""
    return text.replace(_VERSION_TAG, APP_VERSION)


def _render_shop(index: str) -> str:
    """Share the storefront and checkout templates without the admin shell."""
    from pathlib import Path
    page = Path(__file__).with_name('shop.html').read_text(encoding='utf-8')
    for name in ('store', 'checkout'):
        start, end = f'<!-- shop:{name} -->', f'<!-- /shop:{name} -->'
        fragment = index[index.index(start) + len(start):index.index(end)]
        page = page.replace(start, fragment)
    page = _fingerprint_html(page)
    return page.replace(_VERSION_TAG, APP_VERSION)


def _startup_diag() -> None:
    """10.17 (F1 miniapp-mobile-dns-round1017, T-1670/T-1672): стартовая
    диагностика host/scheme/path для absolute-URL настроек. R17: логируем
    ТОЛЬКО host/scheme/path через `urlsplit` — полный URL и секреты (если
    появятся query/userinfo) в лог не попадают. Помогает при разборе
    `net::ERR_NAME_NOT_RESOLVED` (какой host реально отдаёт прод)."""
    for name in ("WEBAPP_URL", "MEDIA_PUBLIC_BASE_URL"):
        raw = str(getattr(settings, name, "") or "").strip()
        parts = urlsplit(raw)
        logger.info("[webapp] %s | scheme=%s | host=%s | path=%s",
                    name, parts.scheme or "-", parts.hostname or "-",
                    parts.path or "-")


def create_app(cache: ConfigCache, control=None, memory=None) -> FastAPI:
    """FastAPI-фабрика (84.4): app.state.cache = cache — общий для aiogram+FastAPI.
    control — ControlService (84.15; из bot.py с request_shutdown-колбэком;
    None → дефолт без graceful-exit колбэка — для тестов/стендалон-режима).
    memory — ТОТ ЖЕ MemoryManager, что создан в bot.py (не второй инстанс:
    векторный канал retrieval без него не работает). Доступ — через
    `request.app.state.memory`, как cache/control; None честно означает, что
    в этом запуске гибридного поиска нет (тесты/стендалон)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if not cache.is_initialized:
            await cache.init()
        logger.info("[webapp] lifespan started | pg_available=%s",
                    cache.pg_available)
        yield
        logger.info("[webapp] lifespan finished")

    app = FastAPI(title="AdminBot TMA Dashboard", lifespan=lifespan)
    # Наблюдаемость отказов (/api/*): одна R17-safe строка на каждый non-2xx
    # (method/path-шаблон/status/telegram_id/reason; без initData, заголовков,
    # тел и query). 2xx — без работы. Полный access-log uvicorn НЕ включаем:
    # в проде log_level="warning", Caddy access-log отсутствует, поэтому без
    # этого middleware отказ (403/401) не привязать к запросу и пользователю.
    from web.request_status import ApiStatusLogMiddleware
    app.add_middleware(ApiStatusLogMiddleware)

    class NoStoreApiMiddleware:
        """Private API responses are never stored by WebView/proxies."""

        def __init__(self, inner_app):
            self.app = inner_app

        async def __call__(self, scope, receive, send):
            if (scope.get("type") != "http"
                    or not str(scope.get("path", "")).startswith("/api/")):
                await self.app(scope, receive, send)
                return

            async def send_no_store(message):
                if message.get("type") == "http.response.start":
                    headers = list(message.get("headers") or [])
                    if not any(k.lower() == b"cache-control"
                               for k, _ in headers):
                        headers.append((b"cache-control", b"no-store"))
                    message = dict(message)
                    message["headers"] = headers
                await send(message)

            await self.app(scope, receive, send_no_store)

    app.add_middleware(NoStoreApiMiddleware)

    # MOD-ACL-UX-01 M1-C (choke point): scope текста промпта живёт в
    # ContextVar и должен быть сброшен даже на исключении/стриме — pure ASGI,
    # внешний слой. Middleware добавляются «последним = самым внешним».
    from services import prompt_text

    class PromptTextScopeMiddleware:
        def __init__(self, inner_app):
            self.app = inner_app

        async def __call__(self, scope, receive, send):
            token = prompt_text.set_scope(prompt_text.SYSTEM)
            try:
                await self.app(scope, receive, send)
            finally:
                prompt_text.reset_scope(token)

    app.add_middleware(PromptTextScopeMiddleware)

    @app.exception_handler(prompt_text.PromptTextDenied)
    async def _prompt_text_denied_handler(request: Request, exc):
        logger.info("[webapp] prompt text denied | path=%s | key=%s | chat=%s",
                    request.url.path, exc.pg_key, exc.chat_id)
        return JSONResponse(status_code=403,
                            content={"detail": exc.detail or "нет права"})

    app.state.cache = cache
    # MEM-08-S2: менеджер памяти — из bot.py (один инстанс на процесс); web-API
    # обязан идти в него же, а не строить второй (иначе векторный канал поиска
    # молча выключен). None — стендалон/тесты: деградация сообщается в ответе.
    app.state.memory = memory

    # R10.6-3 (R17): Pydantic v2 RequestValidationError по умолчанию кладёт
    # в `input`/`ctx` сырое значение поля — для /api/llm/test это api_key.
    # Санитизируем 422: отдаём только loc/msg/type, `input`/`ctx` НЕ включаем
    # и не логируем тело запроса.
    @app.exception_handler(RequestValidationError)
    async def _safe_validation_handler(request: Request,
                                       exc: RequestValidationError):
        safe = []
        for err in exc.errors():
            msg = str(err.get("msg", "invalid value"))
            if msg.startswith("Value error, "):
                msg = msg[len("Value error, "):]
            safe.append({
                "loc": list(err.get("loc", [])),
                "msg": msg,
                "type": err.get("type", "value_error"),
            })
        logger.warning("[webapp] 422 validation | path=%s | errors=%s",
                       request.url.path,
                       [(e["loc"], e["type"]) for e in safe])
        return JSONResponse(status_code=422, content={"detail": safe})

    if control is None:
        from services.control_service import ControlService
        control = ControlService()
    app.state.control = control

    from web.api.routes import api_router
    app.include_router(api_router, prefix="/api")
    # EPIC-GRANT-01 §9.1: reachable admin control path for the durable
    # managed-action emergency stop (global admin via existing ACL; no LLM).
    from web.api.action_control import action_control_router
    app.include_router(action_control_router, prefix="/api")
    # Раунд 7 (chat-lore-management-v2, T-779, E1): раздел «Лор чатов».
    # Отдельный APIRouter (spec §3.8) — включение рядом с api_router.
    from web.api.chat_lore import chat_lore_router
    app.include_router(chat_lore_router, prefix="/api")
    # Раунд 9 (AGI Memory, spec §3.6.2, T-829/F2): «Сон»/«Ностальгия» API —
    # ручной запуск воркеров + логи (только глобальный admin).
    from web.api.memory_agi import memory_router
    app.include_router(memory_router, prefix="/api")
    # ASAP 8 v6.3 W3-STATUS (U03/B03): read-only данные Статуса — блок
    # «Просрочено N» (expired-overview) и durable-воронки «Инициатива»/
    # «Опыт» (intel-funnels). Отдельный файл-зона (прецедент stories);
    # routes.py/cover_styles не затрагиваются; RBAC — global admin.
    from web.api.memory_overview import memory_overview_router
    app.include_router(memory_overview_router, prefix="/api")
    # EVOL-COG-MAP (W7-S1): данные «Когнитивной карты» — аддитивно к
    # /api/memory/graph (он не меняется); отдельный файл-зона, RBAC — global
    # admin, изоляция чатов/глобальная область — параметром chat_id.
    from web.api.cognitive_map import cognitive_map_router
    app.include_router(cognitive_map_router, prefix="/api")
    # SOUL-1 W5 (SOUL-18.4/18.5/18.6): диагностика инициативы — честная
    # жизнеспособность (health ≠ outcome), реальное состояние ворот чата и
    # безопасная проверка «Проверить инициативу» (mock send по умолчанию).
    # Отдельный файл-зона (прецедент memory_overview); RBAC — global admin.
    from web.api.initiative_vitality import initiative_vitality_router
    app.include_router(initiative_vitality_router, prefix="/api")
    # P4 meme-pipeline-refactor-01 (`MEME-IIC-DIAG-UI`): честная диагностика
    # ДВУХ механизмов инициативы для карточки мемов (два независимых блока
    # text_initiative/meme + degraded, без склейки). Отдельный файл-зона
    # (прецедент initiative_vitality/stories); routes.py не меняется,
    # RBAC — доступ к конкретному чату.
    from web.api.mechanism_diagnostics import mechanism_diagnostics_router
    app.include_router(mechanism_diagnostics_router, prefix="/api")
    # P1 «Инициатива» (рекомпоновка страницы: вкладки «Публикации» и
    # «Диагностика»): единый журнал логических попыток публикации (текст и
    # мемы) с фильтрами/пагинацией + трасса РОВНО одной попытки. Читает
    # существующие журналы (meme_initiative_attempt / mca_events /
    # mca_bot_outputs), ничего не пишет. Отдельный файл-зона (прецедент
    # mechanism_diagnostics); routes.py не меняется, RBAC — доступ к чату.
    from web.api.initiative_publications import (
        initiative_publications_router,
    )
    app.include_router(initiative_publications_router, prefix="/api")
    # UI-полировка TMA: прокси аватаров (GET /api/avatar/{kind}/{tid}) —
    # bot из services.web_runtime; отдельный router рядом с остальными.
    from web.api.avatars import avatar_router
    app.include_router(avatar_router, prefix="/api")
    # Раунд 10 (F-7 §6, E1): /api/access/* (доступы, гранты, per-param
    # права) — добавка рядом с остальными (существующие сигнатуры
    # web/api/deps.py не меняются).
    # ВАЖНО: включаем с СОБСТВЕННЫМИ префиксами (/api/access, /api/oversight,
    # /api/chat/.., /api/workers/..) — иначе пути перекрывают существующие
    # /api/me и /api/summary routes.py (порядок include после api_router).
    from web.api.access import access_router
    app.include_router(access_router, prefix="/api/access")
    # Раунд 10 (F-10 §7, D3): гейты + воркер-бюджет API (прецедент
    # chat_lore_router — рядом с api_router).
    from web.api.gates import budget_router, gates_router
    app.include_router(gates_router, prefix="/api")
    app.include_router(budget_router, prefix="/api")
    # Раунд 10 (F-12 §4, Q3): Oversight API (только global admin).
    from web.api.oversight import oversight_router
    app.include_router(oversight_router, prefix="/api/oversight")
    # Раунд 10.23 (F4, ADR-1023-4 D6): мониторинг/управление динамическим
    # анти-клише кэшем (только global admin) — рядом с остальными роутерами.
    from web.api.anticliche import anticliche_router
    app.include_router(anticliche_router, prefix="/api")
    # Раунд 10.23 (F7, ADR-1023-7 §2.7): дашборд аналитики токенов
    # (read-side PG; RBAC глобального админа).
    from web.api.analytics import analytics_router
    app.include_router(analytics_router, prefix="/api")
    # Эпик 2 / S9 round1026 (ADR-1026-8 D1/D4): dry-run тест-контур
    # «Тестирование» (§113) — отдельный роутер (routes.py вне diff); флаг
    # SUMMARY_TEST_UI_ENABLED OFF → 404. Публикации/записи нет.
    from web.api.summary_test import summary_test_router
    app.include_router(summary_test_router, prefix="/api")
    # EXTRA (extra-cover-style-pipeline, round1028, ADR-1028-4 D12): Style
    # Registry/Editor API (только global admin; kill-switch COVER_STYLES_ENABLED).
    from web.api.cover_styles import cover_styles_router
    app.include_router(cover_styles_router, prefix="/api")
    # Раунд 10.46 (MCA-12, ADR-1028-21 D2/§7.5): «Истории чата» — 5 маршрутов
    # (read: summary/feed/таблица/карточка; мутации: action CAS). Роутер —
    # отдельный файл зон (прецедент memory_agi/oversight); routes.py не
    # меняется. K1/K2 гейты — честный disabled, RBAC/chat-scope на каждом.
    from web.api.stories import stories_router
    app.include_router(stories_router, prefix="/api")
    # LP-11-A TOPIC-REGISTRY (`epic-living-personality` §11.2/§11.4): read-only
    # «Темы и история» — каталог и карточка темы. Отдельный файл-зона
    # (прецедент stories); routes.py не меняется; RBAC — global admin + chat
    # scope, никаких записей в обработчиках.
    from web.api.memory_topics import memory_topics_router
    app.include_router(memory_topics_router, prefix="/api")
    # LP-12-C SOCIAL-CONTROL-PLANE (§12.6): effective-статус социальных
    # источников, реальная проба публичных операций и управление
    # разрешёнными досками Двача. Отдельный файл-зона (прецедент stories/
    # memory_topics); routes.py не меняется; RBAC — глобальный админ.
    from web.api.social_sources import social_sources_router
    app.include_router(social_sources_router, prefix="/api")
    # Раунд 10.47 (mca-17c, ADR-1028-23 D10/D11): витрина наблюдаемости —
    # ровно 3 санкционированных маршрута (GET runs, GET experience/funnel,
    # POST jobs/{id}/action — единственный write через TaskSupervisor).
    # Отдельный файл-зона (прецедент stories); routes.py не меняется.
    from web.api.oversight_router import oversight17c_router
    app.include_router(oversight17c_router, prefix="/api/oversight")
    # ASAP 8 v6.3 W3-ANALYTICS (U05.1/U05.3, D12 §18I.12): read-only данные
    # визуализаций Аналитики (heatmap активности, эффективные статусы
    # процессов) — отдельный файл-зона (прецедент memory_overview/stories);
    # только глобальный админ, fail-open, R17-safe.
    from web.api.analytics_viz import analytics_viz_router
    app.include_router(analytics_viz_router, prefix="/api")
    # SOUL-1 W6 (source-architectural-clarification §6): «Речь и характер» —
    # API-клей MiniApp. Отдельный файл-зона (прецедент stories/oversight_router);
    # routes.py не меняется, RBAC — существующие права персоны/ключа.
    from web.api.speech import speech_router
    app.include_router(speech_router, prefix="/api")
    # EPIC-LIVING-PERSONALITY v0.6 §3: витрина/checkout магазина. Отдельный
    # файл-зона (прецедент stories/speech); routes.py не меняется. Без
    # реального context_provider платный checkout честно закрыт.
    from web.api.shop import shop_router
    app.include_router(shop_router, prefix="/api")
    # EPIC-LIVING-PERSONALITY §7/§8.1: семантический checkout модерации и
    # решения конфы (свободный текст → предпросмотр → подтверждение). Ручная
    # форма с user/message id этим путём больше не принимается.
    from web.api.shop_votes import shop_votes_router
    app.include_router(shop_votes_router, prefix="/api")
    # Explicit directional chat links management/status (extends access API;
    # same TMA auth, no standalone admin app).
    from web.api.chat_links import chat_links_router
    app.include_router(chat_links_router, prefix="/api/access")

    rendered_index = _render_index()   # один раз at startup (84.21.2)
    rendered_css = _render_app_css()   # F4 10.16: подстановка ?v= в @font-face
    rendered_css_hash = hashlib.sha256(
        rendered_css.encode("utf-8")).hexdigest()[:12]
    _startup_diag()                    # 10.17 (F1): host/scheme/path (R17)

    # Маршруты html ДО app.mount (mount перехватывает всё /web/*):
    # /web/ и /web/index.html — с подстановкой APP_VERSION в `?v=`.
    @app.get("/web/", include_in_schema=False)
    async def web_index():
        return _html_response(rendered_index)

    @app.get("/web/index.html", include_in_schema=False)
    async def web_index_html():
        return _html_response(rendered_index)

    @app.get("/web/shop", include_in_schema=False)
    async def web_shop():
        return _html_response(_render_shop(rendered_index))

    # 10.17 (F1 miniapp-mobile-dns-round1017, T-1670/T-1672): явные HEAD-роуты
    # для детерминированной внешней диагностики (`curl -I`/проверки из
    # мобильной сети). Контракт: 200 + CSP + no-store, тело пустое (HEAD) —
    # отличаем маршрутизацию от сбоя DNS. Новых данных/секретов нет (R17).
    @app.head("/web/", include_in_schema=False)
    async def web_index_head():
        return _html_response(rendered_index)

    @app.head("/web/index.html", include_in_schema=False)
    async def web_index_html_head():
        return _html_response(rendered_index)

    # F4 10.16: app.css отдаём ДО /static-mount — с подстановкой версии
    # субсета шрифта (R10.8-5) и no-cache, как у прочей CSS-статики.
    from fastapi.responses import Response

    @app.get("/static/app.css", include_in_schema=False)
    async def static_app_css(request: Request):
        supplied = request.query_params.get("h") or ""
        cache_ctl = ("public, max-age=31536000, immutable"
                     if supplied == rendered_css_hash
                     else "no-cache, no-store, must-revalidate")
        return Response(
            content=rendered_css, media_type="text/css",
            headers={"Cache-Control": cache_ctl},
        )

    # FIX (backlog «app.css content-length», 22.10.2026, прод-проба
    # release-25898: HEAD 234981 vs GET-тело 234959): без явного HEAD-роута
    # запрос уходил сквозь маршрут в /static-mount и отдавал content-length
    # СЫРОГО файла (без подстановки ?v=), расходясь с GET-телом. Прецедент —
    # HEAD-роуты 10.17 (F1, web_index_head): детерминированная внешняя
    # диагностика `curl -I`; тело HEAD Starlette отбрасывает по методу,
    # content-length == длине GET-тела.
    @app.head("/static/app.css", include_in_schema=False)
    async def static_app_css_head(request: Request):
        supplied = request.query_params.get("h") or ""
        cache_ctl = ("public, max-age=31536000, immutable"
                     if supplied == rendered_css_hash
                     else "no-cache, no-store, must-revalidate")
        return Response(
            content=rendered_css, media_type="text/css",
            headers={"Cache-Control": cache_ctl},
        )

    @app.get("/", include_in_schema=False)
    async def root():
        return RedirectResponse(url="/web/")

    # 10.17 (F1 miniapp-mobile-dns-round1017, T-1670/T-1672): unauth health-
    # check — дешёвая точка для `curl -I https://<host>/healthz` из мобильной
    # сети (@DevOps): `Could not resolve host` = DNS-сбой, иначе — TLS/Caddy.
    # Отдаём только status/version (без секретов/персональных данных, R17),
    # no-store. GET и HEAD. В Caddy разрешить `/healthz` (@DevOps, вне репо).
    # L8 (ревью-итер.1): `version` — намеренное info-disclosure по спеке F1
    # (диагностический контракт; APP_VERSION публичен, ключей/PII в ответе нет).
    @app.get("/healthz", include_in_schema=False)
    async def healthz():
        return JSONResponse({"status": "ok", "version": APP_VERSION},
                            headers={"Cache-Control": "no-store"})

    @app.head("/healthz", include_in_schema=False)
    async def healthz_head():
        # L4 (ревью-итер.1): HEAD повторяет GET-заголовки (в т.ч. content-type
        # application/json); тело Starlette отбрасывает по методу.
        return JSONResponse({"status": "ok", "version": APP_VERSION},
                            headers={"Cache-Control": "no-store"})

    # ── Раунд 3 (T-687): GET /media/{file_id}?e=&s= — подписанная отдача
    # временно опубликованных видео (3.1, FR-B2). БЕЗ TMA-авторизации:
    # безопасность — uuid-имя + HMAC-подпись + TTL (случайный id не
    # перебирается). 403 — битая подпись/просрочка; 404 — нет файла /
    # мусорный id (маска-404 как у /api — traversal невозможен структурно).
    @app.get("/media/{file_id}", include_in_schema=False)
    async def media_file(file_id: str, e: str = "", s: str = ""):
        if not media_share._SHARE_FILE_RE.match(file_id):
            return _media_404()
        try:
            expires = int(e)
        except (TypeError, ValueError):
            return _media_403()
        if int(time.time()) > expires:
            return _media_403()
        if not media_share.verify(file_id, expires, s):
            return _media_403()
        path = media_share._share_dir() / file_id
        if not path.exists():
            return _media_404()
        ext = file_id.rsplit(".", 1)[-1].lower()
        return FileResponse(
            path,
            media_type=_EXT_MEDIA_TYPES.get(ext, "application/octet-stream"),
            headers={"Content-Disposition": f'inline; filename="{file_id}"'},
        )

    app.mount("/web", CacheControlStaticFiles(directory="web"),
              name="web")
    # Редизайн 10.5 (T-1147/§15.4.3): self-host субсета Material Symbols.
    # CSP font-src 'self' — без внешних CDN (LOW-012). Если каталога нет
    # (чистый клон без сборки шрифта) — монтирование пропускается.
    try:
        app.mount("/static", CacheControlStaticFiles(directory="web/static"),
                  name="static")
    except RuntimeError:
        logger.warning("[webapp] web/static отсутствует — /static не смонтирован")

    return app


def _media_404():
    """Маска-404: не светим разницей «мусорный id / файла нет» (FR-B2)."""
    from fastapi.responses import Response
    return Response(status_code=404)


def _media_403():
    """Просрочка/битая подпись → 403 (не перебираем по времени)."""
    from fastapi.responses import Response
    return Response(status_code=403)


def _html_response(text: str):
    from fastapi.responses import HTMLResponse
    return HTMLResponse(
        content=text,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            # F4 10.16 (T-1653): строгий CSP для HTML (см. _CSP_HTML).
            "Content-Security-Policy": _CSP_HTML,
        },
    )
