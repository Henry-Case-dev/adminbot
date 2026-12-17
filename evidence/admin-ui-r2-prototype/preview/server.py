#!/usr/bin/env python3
"""Local preview for the Adminbot Neural Console prototype.

Serves the REAL `web/` frontend (index.html, app.js, static assets) from the
worktree and a representative, read-only fixture of the existing `/api/*`
contracts. It is a design-preview harness only: no product code, no backend,
no database. The prototype itself lives in `web/` and talks to the same API
shapes in production.

Usage:
    python evidence/admin-ui-r2-prototype/preview/server.py --port 8877
    open http://127.0.0.1:8877/web/?ui=neural

The fixture values are explicitly representative sample data for admin UI
calibration (bot version, chat titles, config items). They are not live
product data and must never be deployed.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import posixpath
import re
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]  # repo/worktree root
WEB = ROOT / "web"
STATIC = WEB / "static"
VERSION = "2.58.346"

TEXT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".png": "image/png",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
}

BOOT_JS = r"""/* preview-only: fake Telegram initData so the real Vue app boots locally. */
(function(){
  try{
    var q = new URLSearchParams(location.search);
    document.cookie = 'preview_fault=' + (q.get('fault') === '0' ? '0' : '1') + '; path=/';
  }catch(e){}
  try{
    sessionStorage.setItem('adminbot.initData',
      'auth_date=' + Math.floor(Date.now()/1000) +
      '&query_id=AAHpreview&user=' + encodeURIComponent(JSON.stringify({
        id: 5885953495, first_name: 'Preview', username: 'preview_admin'
      })) + '&hash=preview');
  }catch(e){}
  window.__NEURAL_PREVIEW__ = true;
})();
"""


def _iso(ts: float | None = None) -> str:
    return _dt.datetime.fromtimestamp(
        ts if ts is not None else time.time(), _dt.timezone.utc
    ).isoformat()


def config_items() -> list[dict]:
    def item(key, category, group, title, description, typ, value, **kw):
        row = {
            "key": key,
            "category": category,
            "group": group,
            "title": title,
            "description": description,
            "type": typ,
            "value": value,
            "widget": "",
            "stage": None,
            "per_chat": True,
            "can_edit": True,
        }
        row.update(kw)
        return row

    return [
        item("format.reply_length", "format", "format_length",
             "Длина ответов", "Насколько длинными могут быть ответы бота в этом чате.",
             "str", "по ситуации"),
        item("format.markdown_enabled", "format", "format_markdown",
             "Разметка в ответах", "Жирный текст, списки и цитаты в сообщениях бота.",
             "bool", True),
        item("format.emoji_level", "format", "format_style",
             "Эмодзи", "Сколько эмодзи бот использует в обычной речи.",
             "str", "редко"),
        item("format.paragraph_length", "format", "format_length",
             "Абзацы", "Разбивать длинные ответы на короткие абзацы.", "bool", True),
        item("format.lists_enabled", "format", "format_markdown",
             "Списки", "Оформлять перечисления списками, когда их больше двух.", "bool", True),
        item("format.links_preview", "format", "format_markdown",
             "Превью ссылок", "Показывать заголовок и описание ссылки.", "bool", False),
        item("format.code_blocks", "format", "format_markdown",
             "Блоки кода", "Выделять команды и код моноширинным блоком.", "bool", True),
        item("behavior.quote_reply", "behavior", "behavior_reply",
             "Отвечать цитатой", "Показывать цитату исходного сообщения при ответе.",
             "bool", True),
        item("behavior.typing_indicator", "behavior", "behavior_reply",
             "Индикатор набора", "Показывать «печатает…», пока бот готовит ответ.",
             "bool", True),
        item("behavior.answer_to_reply", "behavior", "behavior_reply",
             "Отвечать на reply", "Продолжать разговор, когда пользователь отвечает на сообщение бота.",
             "bool", True),
        item("behavior.mention_reply", "behavior", "behavior_reply",
             "Реакция на упоминание", "Отвечать, когда бота упоминают в группе.", "bool", True),
        item("behavior.voice_reply", "behavior", "behavior_reply",
             "Голосовые ответы", "Отвечать голосом на голосовые сообщения.", "bool", False),
        item("behavior.forward_quotes", "behavior", "behavior_reply",
             "Цитаты из пересланного", "Сохранять автора пересланного сообщения в цитате.", "bool", True),
        item("limits.chat_context_budget_tokens", "limits", "limits_context",
             "Бюджет контекста", "Сколько токенов истории бот учитывает в одном ответе.",
             "int", 64000),
        item("limits.memory_search_limit", "limits", "limits_memory",
             "Глубина поиска по памяти", "Сколько фрагментов памяти проверять на один запрос.",
             "int", 24),
        item("limits.max_answer_tokens", "limits", "limits_context",
             "Максимум ответа", "Предел длины одного ответа в токенах.", "int", 4096),
        item("limits.history_messages", "limits", "limits_context",
             "Сообщений в истории", "Сколько последних сообщений видит модель.", "int", 40),
        item("flags.voice_transcription_enabled", "flags", "flags_media",
             "Расшифровка голосовых", "Превращать голосовые сообщения в текст перед ответом.",
             "bool", True),
        item("flags.video_download_enabled", "flags", "flags_media",
             "Скачивание видео", "Разрешить боту скачивать видео по ссылке.",
             "bool", False),
        item("flags.reactions_enabled", "flags", "flags_media",
             "Реакции", "Ставить реакции на сообщения в чате.", "bool", True),
        item("flags.stickers_enabled", "flags", "flags_media",
             "Стикеры", "Отвечать стикерами, когда это уместно.", "bool", True),
        item("flags.polls_enabled", "flags", "flags_media",
             "Опросы", "Создавать опросы для голосований.", "bool", True),
        item("temporal.timezone", "temporal", "temporal_time",
             "Часовой пояс", "Пояс, в котором бот считает расписание и тихие часы.",
             "str", "Europe/Moscow"),
        item("temporal.quiet_hours_enabled", "temporal", "temporal_time",
             "Тихие часы", "Не писать в чат ночью без прямого обращения.",
             "bool", True),
        item("temporal.quiet_hours_start", "temporal", "temporal_time",
             "Начало тихих часов", "Локальное время, с которого начинается тишина.",
             "str", "23:00"),
        item("temporal.quiet_hours_end", "temporal", "temporal_time",
             "Конец тихих часов", "Локальное время, когда тишина заканчивается.",
             "str", "08:00"),
        item("temporal.digest_time", "temporal", "temporal_time",
             "Время сводки", "Когда отправлять плановую сводку чата.", "str", "21:00"),
        item("prompts.writer_style_prompt", "prompts", "prompts_writer",
             "Стиль ответов", "Сохранённый авторский текст, который задаёт манеру речи.",
             "str", "Пиши коротко и по делу. Не повторяй вопрос."),
        item("content.info_how_it_works", "content", "content_help",
             "Справка «Как это работает»", "Текст, который бот показывает по команде /help.",
             "str", "Админка управляет чатом, а не наоборот."),
    ]


def config_payload() -> dict:
    items = config_items()
    groups = []
    seen = set()
    for it in items:
        gid = it["category"] + "." + it["group"]
        if gid in seen:
            continue
        seen.add(gid)
        groups.append({
            "id": gid,
            "category": it["category"],
            "group": it["group"],
            "title": {
                "format_length": "Длина и объём",
                "format_markdown": "Оформление",
                "format_style": "Интонация",
                "behavior_reply": "Ответы",
                "limits_context": "Контекст",
                "limits_memory": "Память",
                "flags_media": "Медиа",
                "temporal_time": "Время",
                "prompts_writer": "Авторские промпты",
                "content_help": "Справка",
            }.get(it["group"], it["group"]),
            "order": 10,
        })
    return {"items": items, "groups": groups,
            "updated_at": "2026-12-13T09:41:00+00:00"}


def status_payload(query=None) -> dict:
    fault = (query or {}).get("fault", ["1"])[0] != "0"
    now = time.time()
    return {
        "bot": {
            "uptime_seconds": 3 * 86400 + 7 * 3600 + 41 * 60 + 12,
            "state": "polling",
            "mode": "polling",
            "local_api": False,
            "download_enabled": True,
            "version": VERSION,
            "errors_total": 2 if fault else 0,
            "started_at": _iso(now - (3 * 86400 + 7 * 3600)),
        },
        "server": {
            "cpu_percent": 23.4,
            "cpu_count": 4,
            "memory": {"total": 4 * 1024 ** 3, "used": 2.4 * 1024 ** 3,
                       "percent": 61},
            "disk": {"total": 80 * 1024 ** 3, "used": 41 * 1024 ** 3,
                     "percent": 51},
            "loadavg": [0.42, 0.38, 0.31],
            "process": {"pid": 1917, "rss_mb": 318.4, "threads": 41,
                        "cpu": 4.2},
        },
        "llm": [
            {
                "module_id": "main_chat", "module_title": "Основной диалог",
                "group_id": "chat", "group_title": "Диалог",
                "provider": "openai", "model": "gpt-4.1",
                "model_source": "config",
                "key": {"configured": True, "last4": "7f2a"},
                "health": {"status": "ok", "ok": True},
            },
            {
                "module_id": "writer", "module_title": "Writer",
                "group_id": "chat", "group_title": "Диалог",
                "provider": "anthropic", "model": "claude-sonnet-4",
                "model_source": "config",
                "key": {"configured": True, "last4": "b19c"},
                "health": {"status": "ok", "ok": True},
            },
            {
                "module_id": "embeddings", "module_title": "Эмбеддинги",
                "group_id": "memory", "group_title": "Память",
                "provider": "openai", "model": "text-embedding-3-large",
                "model_source": "default",
                "key": {"configured": True, "last4": "7f2a"},
                "health": {"status": "timeout", "ok": False} if fault else {"status": "ok", "ok": True},
            },
        ],
        "llm_stats": {"requests": 1841, "timeouts": 3, "fallbacks": 6,
                      "timeout_share": 0.0016},
        "permsoc": {},
        "context": {"used": 18240, "limit": 64000, "unlimited": False,
                    "truncated": False, "source": "chat"},
        "random": {"enabled": True},
        "quantum": {"enabled": False, "reason": "disabled", "mechanisms": {}},
        "experience": {"enabled": True, "lessons": 11, "applied": 4},
        "intents": {
            "state": "active", "active": 3,
            "last_action": {"event": "published", "reason_code": None,
                            "ts": _iso(now - 540)},
            "module": {
                "state_label": "работает", "top_block_reason": None,
                "heartbeat": {"enabled": True, "registered": True,
                              "last_tick": {"ts": _iso(now - 30)}},
                "funnel": {"decisions_24h": 18, "due": 0,
                           "intents_created_24h": 7, "producers_24h": 5,
                           "sent_24h": 4},
            },
        },
        "uptime": {
            "buckets": [
                {"ts": _iso(now - (288 - i) * 300),
                 "status": "up" if i % 29 else "down"}
                for i in range(288)
            ],
            "last_heartbeat": _iso(now - 300),
            "since": _iso(now - 86400),
            "until": _iso(now),
            "generated_at": _iso(now),
        },
    }


def logs_payload(query: dict) -> dict:
    level = (query.get("level") or ["ERROR+WARNING"])[0]
    rows = [
        {"ts": _iso(time.time() - 900), "level": "ERROR",
         "component": "llm_client", "message":
         "Таймаут провайдера embeddings после 30 с; использован кэш.",
         "trace_id": "pv-9f1c2", "chat_id": -1001987654321},
        {"ts": _iso(time.time() - 2400), "level": "WARNING",
         "component": "scheduler", "message":
         "Плановая сводка пропущена: тихие часы чата ещё активны.",
         "trace_id": "pv-4a8b1", "chat_id": -1001987654321},
        {"ts": _iso(time.time() - 7200), "level": "INFO",
         "component": "web", "message":
         "Конфигурация чата перечитана после сохранения.",
         "trace_id": None, "chat_id": -1001987654321},
    ]
    if level == "ONE":
        rows = []
    counts = {"ERROR": 1, "WARNING": 1, "INFO": 1, "DEBUG": 0}
    return {"logs": rows if level != "ONE" else [],
            "count": len(rows) if level != "ONE" else 0,
            "counts": counts, "events": []}


def key_history_payload() -> dict:
    now = time.time()
    return {
        "version": 1,
        "generated_at": _iso(now),
        "providers": [
            {"module_id": "chat", "module_title": "Основной диалог",
             "provider": "openai", "model": "gpt-4.1",
             "samples": [
                 {"ts": _iso(now - i * 300),
                  "ok": (i % 11 != 0),
                  "http_status": 200 if i % 11 != 0 else 504}
                 for i in range(24, 0, -1)
             ]},
            {"module_id": "memory", "module_title": "Эмбеддинги",
             "provider": "openai", "model": "text-embedding-3-large",
             "samples": [
                 {"ts": _iso(now - i * 300), "ok": True,
                  "http_status": 200}
                 for i in range(24, 0, -1)
             ]},
        ],
    }


def api_payload(path: str, query: dict, body: dict | None) -> tuple[int, dict]:
    if path == "/api/me":
        return 200, {
            "id": 5885953495,
            "first_name": "Preview",
            "username": "preview_admin",
            "is_global_admin": True,
            "role_name": "admin",
            "permissions": {"wildcard": True},
        }
    if path == "/api/access/me":
        return 200, {"is_global_admin": True, "role_name": "admin",
                     "permissions": {"wildcard": True}}
    if path == "/api/access/chats":
        return 200, [
            {"chat_id": -1001987654321, "title": "Тестовая",
             "is_dm": False, "is_admin": True},
            {"chat_id": -1001987654322, "title": "Мастерская",
             "is_dm": False, "is_admin": True},
            {"chat_id": 5885953495, "title": "Личные сообщения",
             "is_dm": True, "is_admin": True},
        ]
    if path == "/api/config":
        return 200, config_payload()
    if path == "/api/status":
        return 200, status_payload(query)
    if path == "/api/status/logs":
        if (query.get("fault", ["1"])[0]) == "0":
            return 200, {"logs": [], "count": 0, "counts": {"ERROR": 0, "WARNING": 0, "INFO": 0, "DEBUG": 0}, "events": []}
        return 200, logs_payload(query)
    if path == "/api/status/key-history":
        return 200, key_history_payload()
    if path == "/api/config/keys/status":
        return 200, {"configured": True, "last4": "7f2a"}
    if path == "/api/config/time":
        return 200, {"timezone": "Europe/Moscow", "now": _iso(),
                     "weekday": "воскресенье",
                     "summary_schedule": {"state": "scheduled",
                                          "next_run": _iso(time.time() + 7200)}}
    if path == "/api/chat_lore/chats":
        return 200, [
            {"chat_id": -1001987654321, "title": "Тестовая"},
            {"chat_id": -1001987654322, "title": "Мастерская"},
        ]
    if path == "/api/oversight/summary":
        return 200, {"problems": 3, "errors": 1, "warnings": 2}
    if path.startswith("/api/"):
        # Unhandled preview endpoints answer an honest empty shape; the app
        # already treats missing optional data as empty/unknown.
        return 200, {}
    return 404, {"detail": "not found"}


class Handler(BaseHTTPRequestHandler):
    server_version = "NeuralPreview/1.0"

    def log_message(self, fmt, *args):  # quiet
        if os.environ.get("PREVIEW_VERBOSE"):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, code: int, payload: bytes, ctype: str,
              extra: dict | None = None, head: bool = False,
              ranges: tuple[int, int] | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        total = len(payload)
        if ranges:
            start, end = ranges
            chunk = payload[start:end + 1]
            self.send_header("Content-Range",
                             "bytes %d-%d/%d" % (start, end, total))
            self.send_header("Content-Length", str(len(chunk)))
            self.end_headers()
            if not head:
                self.wfile.write(chunk)
            return
        self.send_header("Content-Length", str(total))
        self.end_headers()
        if not head:
            self.wfile.write(payload)

    def _file(self, fs_path: Path, head: bool = False) -> None:
        try:
            data = fs_path.read_bytes()
        except OSError:
            self._send(404, b"not found", "text/plain; charset=utf-8",
                       head=head)
            return
        ctype = TEXT_TYPES.get(fs_path.suffix.lower(),
                               "application/octet-stream")
        if fs_path.suffix.lower() == ".html":
            text = data.decode("utf-8").replace("__APP_VERSION__", VERSION)
            text = text.replace(
                "<head>",
                '<head>\n  <script src="/preview/boot.js"></script>', 1)
            data = text.encode("utf-8")
        # naive Range support (fonts / media)
        rng = self.headers.get("Range")
        if rng and not head:
            m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
            if m:
                total = len(data)
                start = int(m.group(1) or 0)
                end = int(m.group(2)) if m.group(2) else total - 1
                if start <= end < total:
                    self._send(206, data, ctype, head=head,
                               ranges=(start, end))
                    return
        self._send(200, data, ctype, head=head)

    def do_HEAD(self):  # noqa: N802
        self.do_GET(head=True)

    def do_GET(self, head: bool = False):  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(parsed.path)
        query = urllib.parse.parse_qs(parsed.query)

        if path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/preview/boot.js":
            self._send(200, BOOT_JS.encode(), TEXT_TYPES[".js"], head=head)
            return
        if path == "/" or path == "/web" or path == "/web/":
            self._file(WEB / "index.html", head=head)
            return
        if path.startswith("/web/"):
            rel = posixpath.normpath(path[len("/web/"):])
            self._file(WEB / rel, head=head)
            return
        if path.startswith("/static/"):
            rel = posixpath.normpath(path[len("/static/"):])
            self._file(STATIC / rel, head=head)
            return
        if path.startswith("/api/"):
            cookie = self.headers.get("Cookie") or ""
            fault = "0" if "preview_fault=0" in cookie else "1"
            query.setdefault("fault", [fault])
            code, payload = api_payload(path, query, None)
            data = json.dumps(payload, ensure_ascii=False).encode()
            self._send(code, data, TEXT_TYPES[".json"], head=head)
            return
        # anything else (favicons etc.)
        self._send(404, b"not found", "text/plain; charset=utf-8", head=head)

    def do_POST(self, head: bool = False):  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(parsed.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw.decode("utf-8")) if raw else None
        except Exception:
            body = None
        if path == "/api/config" and isinstance(body, dict):
            # Preview save echo: report the keys as updated, no persistence.
            keys = [i.get("key") for i in body.get("items", [])]
            self._send(200, json.dumps(
                {"updated": [k for k in keys if k]},
                ensure_ascii=False).encode(), TEXT_TYPES[".json"])
            return
        if path.startswith("/api/"):
            code, payload = api_payload(path, {}, body)
            self._send(code, json.dumps(payload, ensure_ascii=False).encode(),
                       TEXT_TYPES[".json"])
            return
        self._send(404, b"not found", "text/plain; charset=utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8877)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    if not (WEB / "index.html").exists():
        sys.exit("web/index.html not found under %s" % ROOT)
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print("Neural Console preview: http://%s:%d/web/?ui=neural"
          % (args.host, args.port))
    print("Repo root:", ROOT)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
