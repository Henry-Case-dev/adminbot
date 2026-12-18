#!/usr/bin/env python3
"""Independent local fixture server for candidate ADMIN-UI-R2-FULL-MIGRATION-01 visual verification.

Serves the REAL web/ files from the candidate worktree and representative API fixtures.
This is a reviewer-owned harness only (no product code, no DB, no production, no Stars).
"""
from __future__ import annotations

import argparse
import base64
import copy
import datetime as _dt
import json
import os
import posixpath
import re
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path("/scratch/worktrees/b09e23f3a1543f6e/ADMIN-UI-R2-CORRECTIVE-01-9cf68bedec9c-3878b356")
WEB = ROOT / "web"
STATIC = WEB / "static"
VERSION = "2.58.366"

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
}

LOCK = threading.RLock()

def iso(ts: float | None = None) -> str:
    return _dt.datetime.fromtimestamp(ts if ts is not None else time.time(), _dt.timezone.utc).isoformat()

BOOT_JS = r"""/* reviewer fixture bootstrap: fake Telegram initData + role/fault query capture */
(function(){
  try {
    var q = new URLSearchParams(location.search);
    var role = q.get('fixture_role');
    if (role) document.cookie = 'fixture_role=' + encodeURIComponent(role) + '; path=/';
    var fault = q.get('fault');
    if (fault !== null) document.cookie = 'fixture_fault=' + encodeURIComponent(fault) + '; path=/';
    var roleNow = (document.cookie.match(/(?:^|;\s*)fixture_role=([^;]*)/) || [])[1] || 'global';
    roleNow = decodeURIComponent(roleNow);
    var user = roleNow === 'limited'
      ? { id: 777000111, first_name: 'Reader', username: 'reader' }
      : { id: 5885953495, first_name: 'Preview', username: 'preview_admin' };
    sessionStorage.setItem('adminbot.initData',
      'auth_date=' + Math.floor(Date.now()/1000) +
      '&query_id=AAHreview&user=' + encodeURIComponent(JSON.stringify(user)) + '&hash=review');
  } catch (e) {}
})();
"""

def base_config_items() -> list[dict]:
    def item(key, category, group, title, description, typ, value, **kw):
        row = {
            "key": key, "category": category, "group": group,
            "title": title, "description": description,
            "type": typ, "value": value, "widget": "",
            "stage": None, "per_chat": True, "can_edit": True,
        }
        row.update(kw)
        return row
    return [
        item("format.reply_length", "format", "format_length", "Длина ответов", "Насколько длинными могут быть ответы бота в этом чате.", "str", "по ситуации"),
        item("format.markdown_enabled", "format", "format_markdown", "Разметка в ответах", "Жирный текст, списки и цитаты в сообщениях бота.", "bool", True),
        item("format.emoji_level", "format", "format_style", "Эмодзи", "Сколько эмодзи бот использует в обычной речи.", "str", "редко"),
        item("format.paragraph_length", "format", "format_length", "Абзацы", "Разбивать длинные ответы на короткие абзацы.", "bool", True),
        item("format.lists_enabled", "format", "format_markdown", "Списки", "Оформлять перечисления списками, когда их больше двух.", "bool", True),
        item("format.links_preview", "format", "format_markdown", "Превью ссылок", "Показывать заголовок и описание ссылки.", "bool", False),
        item("format.code_blocks", "format", "format_markdown", "Блоки кода", "Выделять команды и код моноширинным блоком.", "bool", True),
        item("behavior.quote_reply", "behavior", "behavior_reply", "Отвечать цитатой", "Показывать цитату исходного сообщения при ответе.", "bool", True),
        item("behavior.typing_indicator", "behavior", "behavior_reply", "Индикатор набора", "Показывать «печатает…», пока бот готовит ответ.", "bool", True),
        item("behavior.answer_to_reply", "behavior", "behavior_reply", "Отвечать на reply", "Продолжать разговор, когда пользователь отвечает на сообщение бота.", "bool", True),
        item("behavior.mention_reply", "behavior", "behavior_reply", "Реакция на упоминание", "Отвечать, когда бота упоминают в группе.", "bool", True),
        item("behavior.voice_reply", "behavior", "behavior_reply", "Голосовые ответы", "Отвечать голосом на голосовые сообщения.", "bool", False),
        item("behavior.forward_quotes", "behavior", "behavior_reply", "Цитаты из пересланного", "Сохранять автора пересланного сообщения в цитате.", "bool", True),
        item("limits.anticliche_threshold", "limits", "limits_anticliche", "Порог анти-клише", "Как строго отсекать шаблонные формулировки.", "str", "low", widget="select", select_options=["off", "low", "high"], select_labels=["Отключено", "Низкий", "Высокий"]),
        item("limits.anticliche_readonly", "limits", "limits_anticliche", "Жёсткий предел анти-клише", "Значение задаётся политикой поставки и не редактируется.", "str", "fixed", widget="select", select_options=["fixed"], select_labels=["Фиксированный"], **{"__uiReadonly": True}),
        item("limits.chat_context_budget_tokens", "limits", "limits_context", "Бюджет контекста", "Сколько токенов истории бот учитывает в одном ответе.", "int", 64000),
        item("limits.memory_search_limit", "limits", "limits_memory", "Глубина поиска по памяти", "Сколько фрагментов памяти проверять на один запрос.", "int", 24),
        item("limits.max_answer_tokens", "limits", "limits_context", "Максимум ответа", "Предел длины одного ответа в токенах.", "int", 4096),
        item("limits.history_messages", "limits", "limits_context", "Сообщений в истории", "Сколько последних сообщений видит модель.", "int", 40),
        item("flags.voice_transcription_enabled", "flags", "flags_media", "Расшифровка голосовых", "Превращать голосовые сообщения в текст перед ответом.", "bool", True),
        item("flags.video_download_enabled", "flags", "flags_media", "Скачивание видео", "Разрешить боту скачивать видео по ссылке.", "bool", False),
        item("flags.reactions_enabled", "flags", "flags_media", "Реакции", "Ставить реакции на сообщения в чате.", "bool", True),
        item("flags.stickers_enabled", "flags", "flags_media", "Стикеры", "Отвечать стикерами, когда это уместно.", "bool", True),
        item("flags.polls_enabled", "flags", "flags_media", "Опросы", "Создавать опросы для голосований.", "bool", True),
        item("flags.summary_enabled", "flags", "flags_summary", "Саммаризация включена", "Мастер-переключатель модуля сводок.", "bool", True),
        item("flags.random_enabled", "flags", "flags_random", "Случайность включена", "Источник случайности для игр и инициативы.", "bool", True),
        item("flags.image_generation_enabled", "flags", "flags_images", "Генерация изображений включена", "Мастер-переключатель генерации изображений.", "bool", True),
        item("flags.vision_enabled", "flags", "flags_vision", "Распознавание изображений включено", "Мастер-переключатель распознавания.", "bool", True),
        item("random.primary_provider", "random", "random_source", "Основной источник", "Основной квантовый источник случайности.", "str", "ibm_quantum"),
        item("memory.random_source", "limits", "limits_memory", "Режим источника", "Явный режим: квантовый или псевдослучайный.", "str", "quantum", widget="select", select_options=["quantum", "pseudorandom"], select_labels=["квантовый", "псевдослучайный (локальный)"], **{"__uiReadonly": True}),
        item("temporal.timezone", "temporal", "temporal_time", "Часовой пояс", "Пояс, в котором бот считает расписание и тихие часы.", "str", "Europe/Moscow"),
        item("temporal.quiet_hours_enabled", "temporal", "temporal_time", "Тихие часы", "Не писать в чат ночью без прямого обращения.", "bool", True),
        item("temporal.quiet_hours_start", "temporal", "temporal_time", "Начало тихих часов", "Локальное время, с которого начинается тишина.", "str", "23:00"),
        item("temporal.quiet_hours_end", "temporal", "temporal_time", "Конец тихих часов", "Локальное время, когда тишина заканчивается.", "str", "08:00"),
        item("temporal.digest_time", "temporal", "temporal_time", "Время сводки", "Когда отправлять плановую сводку чата.", "str", "21:00"),
        item("prompts.writer_style_prompt", "prompts", "prompts_writer", "Стиль ответов", "Сохранённый авторский текст, который задаёт манеру речи.", "str", "Пиши коротко и по делу. Не повторяй вопрос."),
        item("content.info_how_it_works", "content", "content_help", "Справка «Как это работает»", "Текст, который бот показывает по команде /help.", "str", "Админка управляет чатом, а не наоборот."),
    ]

GROUPS = [
    ("format", "format_length", "Длина и объём"), ("format", "format_markdown", "Оформление"),
    ("format", "format_style", "Интонация"), ("behavior", "behavior_reply", "Ответы"),
    ("limits", "limits_anticliche", "Анти-клише"),
    ("limits", "limits_context", "Контекст"), ("limits", "limits_memory", "Память"),
    ("flags", "flags_media", "Медиа"), ("flags", "flags_summary", "Сводки"),
    ("flags", "flags_random", "Случайность"),
    ("flags", "flags_images", "Изображения"), ("flags", "flags_vision", "Распознавание"),
    ("temporal", "temporal_time", "Время"), ("prompts", "prompts_writer", "Авторские промпты"),
    ("content", "content_help", "Справка"),
]

MODULES = [
    {
        "id": "summary", "title": "Саммаризация", "description": "Краткие сводки переписки чата",
        "catalog_group": "content", "catalog_order": 10, "master_param": "flags.summary_enabled",
        "tab": "mod_summary", "kind": "product_module",
        "permissions": {"can_read": True, "can_edit": True},
        "state": {"enabled": True},
        "gate": {"requested": True, "effective": True, "source": "product_toggle",
                 "env_param": "MCA_SUMMARY_ENABLED", "master_param": "flags.summary_enabled"},
    },
    {
        "id": "random", "title": "Случайность", "description": "Источник случайности для игр и инициативы",
        "catalog_group": "internal", "catalog_order": 20, "master_param": "flags.random_enabled",
        "tab": "mod_random", "kind": "product_module",
        "permissions": {"can_read": True, "can_edit": True},
        "state": {"enabled": True},
        "gate": {"requested": True, "effective": True, "source": "product_toggle",
                 "env_param": "MCA_RANDOM_ENABLED", "master_param": "flags.random_enabled"},
    },
    {
        "id": "time", "title": "Время", "description": "Часовой пояс и расписание",
        "catalog_group": "internal", "catalog_order": 30, "master_param": None,
        "tab": "mod_time", "kind": "policy_screen",
        "permissions": {"can_read": True, "can_edit": True},
        "state": {"enabled": True},
    },
    {
        "id": "budgets", "title": "Бюджеты", "description": "Суточные квоты и контекст чата",
        "catalog_group": "control", "catalog_order": 40, "master_param": None,
        "tab": "mod_budgets", "kind": "control_module",
        "permissions": {"can_read": True, "can_edit": True},
        "state": {"enabled": True},
    },
    {
        "id": "images", "title": "Генерация изображений", "description": "Настройки генерации изображений",
        "catalog_group": "content", "catalog_order": 50, "master_param": "flags.image_generation_enabled",
        "tab": "mod_images", "kind": "product_module",
        "permissions": {"can_read": True, "can_edit": True},
        "state": {"enabled": True},
    },
    {
        "id": "vision", "title": "Распознавание изображений", "description": "Распознавание картинок",
        "catalog_group": "content", "catalog_order": 60, "master_param": "flags.vision_enabled",
        "tab": "mod_vision", "kind": "product_module",
        "permissions": {"can_read": True, "can_edit": True},
        "state": {"enabled": True},
    },
    {
        "id": "reminders", "title": "Напоминания",
        "description": "Планирование напоминаний и контроль сроков",
        "catalog_group": "content", "catalog_order": 70, "master_param": None,
        "tab": "mod_time", "kind": "policy_screen",
        "permissions": {"can_read": True, "can_edit": True},
        "state": {"enabled": True, "desired": True, "effective_runtime": True,
                  "ready": False, "reason_code": "provider_missing",
                  "observed": None,
                  "checked_at": "2026-12-18T17:05:00+00:00"},
    },
]

CHATS = [
    {"chat_id": -1001987654321, "title": "Тестовая", "is_dm": False, "is_admin": True,
     "photo_file_id": "fixture-photo-test"},
    {"chat_id": -1001987654322, "title": "Мастерская", "is_dm": False, "is_admin": True,
     "photo_file_id": "fixture-photo-workshop"},
    {"chat_id": 5885953495, "title": "Личные сообщения", "is_dm": True, "is_admin": True},
]

# 1x1 PNG for the reviewer-owned avatar proxy check.
FIXTURE_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)

def model_routing_payload():
    with LOCK:
        conns = copy.deepcopy(STATE["model_connections"])
        tasks = copy.deepcopy(STATE["model_tasks"])
    profiles = [
        {"id": "answers.primary", "model": "gpt-4.1", "provider": "openai",
         "base_url": "https://api.openai.com/v1", "configured": True},
        {"id": "service.primary", "model": "gpt-4.1-mini", "provider": "openai",
         "base_url": "https://api.openai.com/v1", "configured": True},
        {"id": "service.reserve", "model": "claude-sonnet-4", "provider": "anthropic",
         "base_url": "https://api.anthropic.com", "configured": True},
    ]
    for t in tasks:
        choices = list(profiles)
        t["choices"] = choices
        t["legacy"] = None
        if t["source"] == "own" and t.get("assignment"):
            prim = t["assignment"].get("primary")
            chain = [p for p in profiles if p["id"] == prim]
            if not chain:
                conn = next((c for c in conns if "connection:%s" % c["id"] == prim), None)
                chain = [{"model": conn["model"], "provider": conn["provider"],
                          "base_url": conn["base_url"], "configured": True}] if conn else []
            t["chain"] = chain
        elif t["source"] == "own" and t.get("legacy_model"):
            t["chain"] = [{"model": t["legacy_model"], "provider": "custom",
                           "base_url": t.get("legacy_base_url") or "",
                           "configured": True}]
            t["legacy"] = {
                "base_url": t.get("legacy_base_url") or "",
                "model": t.get("legacy_model") or "",
                "display_name": t.get("legacy_display_name") or "",
                "secret_configured": True, "secret_last4": "9f1a",
                "secret_inherited": False, "supports_reserve": False,
            }
        else:
            t["chain"] = [profiles[1] if t["role"] == "service" else profiles[0]]
    text_routing = {
        "roles": [
            {"role": "answers", "label": "Основная модель",
             "profiles": profiles[:1] + profiles[1:2],
             "chain": profiles[:1], "configured": True},
            {"role": "service", "label": "Служебная модель",
             "profiles": profiles[1:3], "chain": profiles[1:2], "configured": True},
        ]
    }
    return {"connections": conns, "text_tasks": tasks, "text_routing": text_routing}

def default_model_state():
    return {
        "model_connections": [
            {"id": 1, "name": "UI primary", "provider": "openai", "model": "gpt-4.1",
             "base_url": "https://api.openai.com/v1", "has_key": True,
             "key_last4": "1111", "in_use_by": []},
            {"id": 2, "name": "UI reserve", "provider": "anthropic", "model": "claude-sonnet-4",
             "base_url": "https://api.anthropic.com", "has_key": True,
             "key_last4": "2222", "in_use_by": []},
        ],
        "model_tasks": [
            {"id": "intel.background", "label": "Фоновая разведка",
             "group": "Внутренние задачи", "description": "Краткий обзор фона",
             "role": "service", "role_label": "Служебная модель",
             "inherits": None, "source": "inherited",
             "source_label": "Наследует служебную модель", "assignment": None,
             "inherited_label": "служебную модель", "supports_reserve": False,
             "reserve_reason": "Резерв для этой задачи не предусмотрен",
             "role_chain_configured": True, "chain": [], "choices": []},
            {"id": "factcheck.analysis", "label": "Фактчек",
             "group": "Проверка фактов", "description": "Проверка утверждений",
             "role": "answers", "role_label": "Основная модель",
             "inherits": None, "source": "own", "source_label": "Своя модель",
             "assignment": {"mode": "own", "primary": "service.primary"},
             "inherited_label": "основную модель", "supports_reserve": True,
             "reserve_reason": "", "role_chain_configured": True,
             "chain": [], "choices": []},
        ],
    }

def default_product_states() -> dict:
    return {
        "personality": {
            "enabled": True, "pricing_mode": "fixed", "price_xtr": 25,
            "payment_override": "paid", "local_pricing_override": True,
            "pricing_source": "chat_product", "price_state": "configured",
            "price_state_raw": "paid", "tiers_supported": False,
            "supports_indefinite": False, "scope": "chat", "description": "Временная смена характера",
        },
        "personality_vote": {
            "enabled": True, "pricing_mode": "fixed", "price_xtr": 15,
            "payment_override": "paid", "local_pricing_override": True,
            "pricing_source": "chat_product", "price_state": "configured",
            "price_state_raw": "paid", "tiers_supported": False,
            "supports_indefinite": False, "scope": "chat", "description": "Характер через голосование",
        },
        "task": {
            "enabled": True, "pricing_mode": "fixed", "price_xtr": 40,
            "payment_override": "paid", "local_pricing_override": True,
            "pricing_source": "chat_product", "price_state": "configured",
            "price_state_raw": "paid", "tiers_supported": False,
            "supports_indefinite": False, "scope": "chat", "description": "Поручение боту",
        },
        "moderation": {
            "enabled": True, "pricing_mode": "tiers", "price_xtr": None,
            "payment_override": "paid", "local_pricing_override": True,
            "pricing_source": "chat_action", "price_state": "configured",
            "price_state_raw": "unset", "tiers_supported": True,
            "supports_indefinite": True, "scope": "chat", "description": "Модерация участников",
        },
        "avatar": {
            "enabled": True, "pricing_mode": "fixed", "price_xtr": 15,
            "payment_override": "paid", "local_pricing_override": False,
            "pricing_source": "global_product", "price_state": "configured",
            "price_state_raw": "paid", "tiers_supported": False,
            "supports_indefinite": False, "scope": "global", "description": "Смена аватара",
        },
        "image_generation": {
            "enabled": True, "pricing_mode": "fixed", "price_xtr": 5,
            "payment_override": "paid", "local_pricing_override": False,
            "pricing_source": "global_product", "price_state": "configured",
            "price_state_raw": "paid", "tiers_supported": False,
            "supports_indefinite": False, "scope": "chat", "description": "Генерация изображений",
        },
    }

STATE = {}

def reset_state():
    items = base_config_items()
    global_vals = {it["key"]: it["value"] for it in items}
    with LOCK:
        STATE.clear()
        STATE.update({
            "base_items": items,
            "global_values": global_vals,
            "chat_values": {},
            "updated_at": {**{str(c["chat_id"]): "2026-12-18T03:00:00+00:00" for c in CHATS},
                           "global": "2026-12-18T03:00:00+00:00"},
            "revision": {**{str(c["chat_id"]): "rev-chat-1" for c in CHATS}, "global": "rev-global-1"},
            "products": default_product_states(),
            "requests": [],
            "fault": {
                "status_problem": False,
                "status_http": 0,
                "status_http_once": False,
                "status_stale": False,
                "status_age_s": 0,
                "status_no_generated_at": False,
                "summary_http": 0,
                "summary_delay_ms": 0,
                "status_delay_ms": 0,
                "key_samples_count": 24,
                "key_fail_indices": [2, 9, 17],
            },
            "shop_posts": [],
            "admin_overview_delay_ms": 0,
            "fail_overview_remaining": 0,
            "fail_next_catalog": False,
            "fail_next_config": False,
            "delay_shop_post_ms": 0,
            **default_model_state(),
        })

reset_state()

def scope_key_from_headers(headers) -> str:
    chat = headers.get("X-Chat-Id")
    return ("chat:%s" % chat) if chat else "global"

def chat_id_from_headers(headers):
    chat = headers.get("X-Chat-Id")
    if chat is None or str(chat).strip() == "":
        return None
    try:
        return int(str(chat).strip())
    except Exception:
        return None

def current_config_payload(headers, query):
    chat = chat_id_from_headers(headers)
    sk = scope_key_from_headers(headers)
    with LOCK:
        vals = dict(STATE["global_values"])
        chat_over = STATE["chat_values"].get(str(chat), {}) if chat is not None else {}
        vals.update(chat_over)
        items = []
        for base in STATE["base_items"]:
            row = copy.deepcopy(base)
            row["value"] = vals.get(row["key"], row["value"])
            if chat is not None and row["key"] in chat_over:
                row["chat_source"] = "chat"
            else:
                row["chat_source"] = "global"
            row["global_value"] = STATE["global_values"].get(row["key"])
            items.append(row)
        groups = [{"id": "%s.%s" % (cat, gid), "category": cat, "group": gid,
                   "title": title, "order": 10} for (cat, gid, title) in GROUPS]
        state_key = str(chat) if chat is not None else "global"
        updated = STATE["updated_at"].get(state_key, STATE["updated_at"]["global"])
        return {"items": items, "groups": groups, "modules": copy.deepcopy(MODULES),
                "updated_at": updated}

def role_from_headers(headers) -> str:
    cookie = headers.get("Cookie") or ""
    m = re.search(r"(?:^|;\s*)fixture_role=([^;]*)", cookie)
    val = urllib.parse.unquote(m.group(1)) if m else "global"
    return "limited" if val == "limited" else "global"


def dossier_feed_payload():
    rows = [
        ("Подготовка релиза", "Участник договорился проверить сборку после обеда и прислать короткий список изменений.\nВторая строка заметки остаётся читаемой в карточке памяти."),
        ("Длинное техническое имя", "Проверка переноса длинных слов: оченьдлинноесловобезпробеловкотороенедолжноломатьраскладкукарточкипамятиивызыватьгоризонтальнуюпрокрутку."),
        ("Любимый формат ответов", "Пользователь просит отвечать кратко, по делу, без лишних вступлений и повторений уже известного контекста."),
        ("Часовой пояс", "Встречи планируются по московскому времени; напоминания приходят за десять минут до начала."),
        ("Тема проекта", "Обсуждали интерфейс админки, производительность графики и порядок проверки запуска на телефоне."),
        ("Предпочтение по уведомлениям", "Важные сообщения приходят сразу, остальные собираются в утреннюю сводку без дублирования."),
        ("Договорённость о проверке", "После изменения цены нужно открыть магазин заново и убедиться, что сумма и подтверждение совпадают."),
        ("Архивная заметка", "Короткая запись для проверки фильтра и поиска по каталогу знаний выбранного чата."),
    ]
    now = time.time()
    out = []
    for i, (name, text) in enumerate(rows):
        out.append({
            "id": 9000 + i, "chat_id": -1001987654321, "user_id": 501000 + i,
            "user_name": name, "name": name, "excerpt": text.split("\n")[0][:90],
            "text": text, "origin": "fixture_dossier", "kind": "fact",
            "created_at": iso(now - (i + 1) * 5400),
            "last_confirmed_at": iso(now - (i + 1) * 3600) if i % 3 else None,
        })
    return out

def me_payload(headers):
    if role_from_headers(headers) == "limited":
        return {
            "id": 777000111, "first_name": "Reader", "username": "reader",
            "is_global_admin": False, "role_name": "user", "permissions": {"sections": []},
        }
    return {
        "id": 5885953495, "first_name": "Preview", "username": "preview_admin",
        "is_global_admin": True, "role_name": "admin", "permissions": {"wildcard": True},
    }

def status_payload(query, headers):
    cookie = headers.get("Cookie") or ""
    m = re.search(r"(?:^|;\s*)fixture_fault=([^;]*)", cookie)
    cookie_fault = (urllib.parse.unquote(m.group(1)) if m else "1") != "0"
    qfault = (query.get("fault", ["1"])[0] != "0")
    with LOCK:
        flt = dict(STATE["fault"])
    fault = bool(qfault and cookie_fault and flt.get("status_problem"))
    now = time.time()
    age_s = int(flt.get("status_age_s") or 0)
    stale_flag = bool(flt.get("status_stale"))
    gen_at = iso(now - age_s) if age_s > 0 else iso(now)
    payload = {
        "bot": {
            "uptime_seconds": 3 * 86400 + 7 * 3600 + 41 * 60 + 12,
            "state": "polling_error" if fault else "polling", "mode": "polling", "local_api": False,
            "download_enabled": True, "version": VERSION,
            "errors_total": 2 if fault else 0,
            "started_at": iso(now - (3 * 86400 + 7 * 3600)),
            "stale": stale_flag,
        },
        "server": {
            "cpu_percent": 23.4, "cpu_count": 4,
            "memory": {"total": 4 * 1024 ** 3, "used": 2.4 * 1024 ** 3, "percent": 61},
            "disk": {"total": 80 * 1024 ** 3, "used": 41 * 1024 ** 3, "percent": 51},
            "loadavg": [0.42, 0.38, 0.31],
            "process": {"pid": 1917, "rss_mb": 318.4, "threads": 41, "cpu": 4.2},
        },
        "llm": [
            {"module_id": "main_chat", "module_title": "Основной диалог",
             "group_id": "chat", "group_title": "Диалог", "provider": "openai",
             "model": "gpt-4.1", "model_source": "config",
             "key": {"configured": True, "last4": "7f2a"},
             "health": {"status": "ok", "ok": True}},
            {"module_id": "writer", "module_title": "Writer",
             "group_id": "chat", "group_title": "Диалог", "provider": "anthropic",
             "model": "claude-sonnet-4", "model_source": "config",
             "key": {"configured": True, "last4": "b19c"},
             "health": {"status": "ok", "ok": True}},
            {"module_id": "embeddings", "module_title": "Эмбеддинги",
             "group_id": "memory", "group_title": "Память", "provider": "openai",
             "model": "text-embedding-3-large", "model_source": "default",
             "key": {"configured": True, "last4": "7f2a"},
             "health": {"status": "timeout", "ok": False} if fault else {"status": "ok", "ok": True}},
        ],
        "llm_stats": {"requests": 1841, "timeouts": 3, "fallbacks": 6, "timeout_share": 0.0016},
        "permsoc": {},
        "context": {"used": 18240, "limit": 64000, "unlimited": False, "truncated": False, "source": "chat"},
        "random": {"enabled": True},
        "quantum": {"enabled": False, "reason": "disabled", "mechanisms": {}},
        "experience": {"enabled": True, "lessons": 11, "applied": 4},
        "intents": {
            "state": "active", "active": 3,
            "last_action": {"event": "published", "reason_code": None, "ts": iso(now - 540)},
            "module": {"state_label": "работает", "top_block_reason": None,
                       "heartbeat": {"enabled": True, "registered": True,
                                     "last_tick": {"ts": iso(now - 30)}},
                       "funnel": {"decisions_24h": 18, "due": 0,
                                  "intents_created_24h": 7, "producers_24h": 5, "sent_24h": 4}},
        },
        "uptime": {
            "buckets": [{"ts": iso(now - (288 - i) * 300),
                         "status": "up" if i % 29 else "down"} for i in range(288)],
            "last_heartbeat": iso(now - 300), "since": iso(now - 86400),
            "until": iso(now), "generated_at": gen_at,
        },
    }
    if stale_flag:
        payload["stale"] = True
    if flt.get("status_no_generated_at"):
        payload["uptime"].pop("generated_at", None)
    return payload

def logs_payload(query):
    fault = STATE["fault"]["status_problem"]
    rows = [
        {"ts": iso(time.time() - 900), "level": "ERROR", "component": "llm_client",
         "message": "Таймаут провайдера embeddings после 30 с; использован кэш.",
         "trace_id": "pv-9f1c2", "chat_id": -1001987654321},
        {"ts": iso(time.time() - 2400), "level": "WARNING", "component": "scheduler",
         "message": "Плановая сводка пропущена: тихие часы чата ещё активны.",
         "trace_id": "pv-4a8b1", "chat_id": -1001987654321},
        {"ts": iso(time.time() - 7200), "level": "INFO", "component": "web",
         "message": "Конфигурация чата перечитана после сохранения.",
         "trace_id": None, "chat_id": -1001987654321},
    ] if fault else []
    counts = {"ERROR": 1 if fault else 0, "WARNING": 1 if fault else 0,
              "INFO": 1 if fault else 0, "DEBUG": 0}
    return {"logs": rows, "count": len(rows), "counts": counts, "events": []}

def key_history_payload():
    """Representative KeyHistory API shape: five-minute buckets, integer epoch
    seconds aligned to 300s slots, allowlisted ts/ok/http_status, module_title."""
    now = time.time()
    bucket_now = int(now // 300) * 300
    with LOCK:
        count = max(1, int(STATE["fault"].get("key_samples_count") or 24))
        fail_idx = set(int(x) for x in (STATE["fault"].get("key_fail_indices") or []))
    samples = []
    for j in range(count):
        idx_from_tail = count - 1 - j
        ok = j not in fail_idx
        samples.append({
            "ts": bucket_now - idx_from_tail * 300,
            "ok": ok,
            "http_status": 200 if ok else 504,
        })
    return {
        "version": 1, "generated_at": iso(now),
        "providers": [
            {"module_id": "chat", "module_title": "Основной диалог",
             "provider": "openai", "model": "gpt-4.1",
             "samples": samples},
            {"module_id": "memory", "module_title": "Эмбеддинги",
             "provider": "openai", "model": "text-embedding-3-large",
             "samples": [{"ts": bucket_now - (count - 1 - j) * 300, "ok": True,
                          "http_status": 200} for j in range(count)]},
        ],
    }

def price_label(price):
    return "%s ★" % price

def build_product_public(key, st):
    title_map = {"personality": "Личность", "personality_vote": "Личность голосованием",
                 "task": "Поручение", "moderation": "Модерация",
                 "avatar": "Смена аватара", "image_generation": "Генерация изображений"}
    p = {
        "key": key, "title": title_map.get(key, key),
        "description": st.get("description") or "", "subtitle": st.get("description") or "",
        "scope": st.get("scope") or "chat", "scope_label": "Тестовая",
        "enabled": st.get("enabled", True),
        "pricing_mode": st.get("pricing_mode", "fixed"),
        "payment_mode": "paid" if st.get("payment_override") != "inherit" else "inherit",
        "pricing_source": st.get("pricing_source", "global_product"),
        "price_xtr": st.get("price_xtr"),
        "price_label": price_label(st.get("price_xtr")) if st.get("price_xtr") is not None else "",
        "price_state": st.get("price_state", "configured"),
        "price_state_raw": st.get("price_state_raw", "paid"),
        "tiers_supported": st.get("tiers_supported", False),
        "supports_indefinite": st.get("supports_indefinite", False),
        "default_duration_seconds": 0,
        "min_duration_seconds": 60 if key == "moderation" else 0,
        "max_duration_seconds": 366 * 86400 if key == "moderation" else None,
        "local_pricing_override": st.get("local_pricing_override", False),
        "availability": {"state": "available"},
        "executor_available": True, "admin_run_available": True,
        "requires_target": key in ("task", "moderation", "personality_vote"),
        "revision": STATE["revision"]["global"],
        "updated_at": STATE["updated_at"]["global"],
        "chat_updated_at": STATE["updated_at"].get("global"),
    }
    if key == "moderation":
        tiers = [
            {"id": "t-hour", "name": "Час", "duration_seconds": 3600,
             "duration_mode": "finite", "duration_value": 1, "duration_unit": "hours",
             "price_xtr": 10, "enabled": True, "order": 0},
            {"id": "t-day", "name": "Сутки", "duration_seconds": 86400,
             "duration_mode": "finite", "duration_value": 1, "duration_unit": "days",
             "price_xtr": 30, "enabled": True, "order": 1},
            {"id": "t-forever", "name": "Навсегда", "duration_seconds": None,
             "duration_mode": "indefinite", "indefinite": True,
             "duration_value": "", "duration_unit": "days",
             "price_xtr": 100, "enabled": True, "order": 2},
        ]
        long_actions = [
            {"key": "mute", "title": "Мут", "kind": "duration", "duration_policy": "tiers",
             "mode": "tiers", "pricing_mode": "tiers", "pricing_source": "chat_action",
             "saved_pricing_mode": "tiers", "saved_pricing_source": "chat_action",
             "supports_indefinite": True, "enabled": True, "price_state": "configured"},
            {"key": "ban", "title": "Бан", "kind": "duration", "duration_policy": "tiers",
             "mode": "tiers", "pricing_mode": "tiers", "pricing_source": "chat_action",
             "saved_pricing_mode": "tiers", "saved_pricing_source": "chat_action",
             "supports_indefinite": True, "enabled": True, "price_state": "configured"},
        ]
        one_shot = [
            {"key": "warn", "title": "Предупреждение", "kind": "one_shot",
             "duration_policy": "fixed_only", "enabled": True, "price_state": "configured",
             "price_xtr": 5, "saved_price_xtr": 5, "saved_price_state": "configured",
             "pricing_source": "chat_action", "saved_pricing_source": "chat_action"},
            {"key": "delete_message", "title": "Удаление сообщения", "kind": "one_shot",
             "duration_policy": "fixed_only", "enabled": True, "price_state": "configured",
             "price_xtr": 0, "saved_price_xtr": 0, "saved_price_state": "configured",
             "pricing_source": "chat_action", "saved_pricing_source": "chat_action"},
        ]
        mod_over = st.get("moderation_overrides") or {}
        if mod_over:
            for act in one_shot:
                if act["key"] in mod_over.get("one_shot", {}):
                    act.update(mod_over["one_shot"][act["key"]])
            for tier in tiers:
                if tier["id"] in mod_over.get("tiers", {}):
                    tier.update(mod_over["tiers"][tier["id"]])
        p["tiers"] = tiers
        p["has_tiers"] = True
        p["tiers_raw_present"] = True
        p["storefront_price_label"] = "10–100 ★"
        p["moderation"] = {
            "shared_tiers": copy.deepcopy(tiers),
            "long_actions": long_actions,
            "one_shot_actions": one_shot,
            "allow_admin_moderation": bool(mod_over.get("allow_admin_moderation", False)),
            "can_edit_admin_moderation": True,
            "admin_moderation_scope_supported": True,
            "authority_priority": bool(mod_over.get("authority_priority", True)),
            "authority_priority_inherited": bool(mod_over.get("authority_priority_inherited", False)),
            "can_edit_authority_priority": True,
            "indefinite_conflict": None,
        }
    if key == "image_generation":
        p["image_billing"] = {"pack_size": 10, "free_daily": 2,
                              "stars_enabled": True, "resume_pending": True}
    return p

def shop_catalog_payload(headers):
    chat = chat_id_from_headers(headers)
    with LOCK:
        products = [build_product_public(k, st) for k, st in STATE["products"].items()]
    return {"ok": True, "chat_id": chat, "scope": {"kind": "chat" if chat is not None else "global",
            "chat_id": chat, "title": "Тестовая" if chat is not None else "Весь бот"},
            "products": products, "updated_at": iso(), "revision": STATE["revision"]["global"]}

def shop_admin_overview(headers):
    chat = chat_id_from_headers(headers)
    sk = str(chat) if chat is not None else "global"
    with LOCK:
        products = []
        for k, st in STATE["products"].items():
            p = build_product_public(k, st)
            p["chat_updated_at"] = STATE["updated_at"].get(sk, STATE["updated_at"]["global"])
            p["revision"] = STATE["revision"].get(sk, STATE["revision"]["global"])
            products.append(p)
        updated_at = STATE["updated_at"].get(sk, STATE["updated_at"]["global"])
        revision = STATE["revision"].get(sk, STATE["revision"]["global"])
    return {
        "ok": True,
        "scope": {"kind": "chat" if chat is not None else "global",
                  "chat_id": chat, "title": "Тестовая" if chat is not None else "Весь бот",
                  "updated_at": updated_at, "revision": revision,
                  "source": "chat" if chat is not None else "global"},
        "chat_id": chat,
        "kpi": {"revenue_xtr": 120, "purchases": 3, "active_actions": 1, "refunds_xtr": 10},
        "finance": {"available": True, "gross_xtr": 120, "refunds_xtr": 10, "net_xtr": 110,
                    "paid_orders": 2, "free_orders": 1, "admin_runs": 0,
                    "pending_refunds": 0, "pending_refunds_xtr": 0,
                    "confirmed_refunds": 1, "operations": []},
        "settings": {
            "payment_mode": {"mode": "services", "can_edit": True,
                             "options": [{"value": "services", "label": "По настройкам услуг"},
                                         {"value": "free", "label": "Всё бесплатно"}]},
            "inheritance": {"catalog_scope": "chat" if chat is not None else "global",
                            "catalog_note": "Цены ниже действуют для выбранной области.",
                            "chat_note": "Наследуемые поля следуют общим настройкам."},
            "auction": {},
        },
        "products": products,
        "orders": [], "replacements": [], "replacements_available": False,
        "emergency": {"stopped": False, "can_stop": True, "generation": 1},
    }

def speech_overview():
    return {
        "scope": "global",
        "gates": {"unified_composer_enabled": True, "character_core_enabled": True,
                  "speech_style_policy_enabled": True},
        "registry": {"blocks": 4, "version": 1},
        "sections": [
            {"id": "core", "title": "Характер", "description": "Постоянный характер и тон", "state": "custom", "detail": "редакция изменена"},
            {"id": "expression", "title": "Манера речи", "description": "Выражение и мат", "state": "ready", "detail": "настроено"},
            {"id": "style", "title": "Правила письма", "description": "Стиль и оформление", "state": "ready", "detail": "правила"},
            {"id": "humor", "title": "Юмор", "description": "Шутки и приёмы", "state": "off", "detail": "выключено"},
            {"id": "examples", "title": "Примеры", "description": "Эталонные реплики", "state": "ready", "detail": "3 примера"},
            {"id": "learning", "title": "Обучение", "description": "Обратная связь", "state": "ready", "detail": ""},
            {"id": "try", "title": "Проверка", "description": "Пробный ответ", "state": "ready", "detail": ""},
            {"id": "all", "title": "Все инструкции", "description": "Реестр блоков", "state": "ready", "detail": ""},
            {"id": "inspector", "title": "Инспектор", "description": "Последний ответ", "state": "ready", "detail": ""},
            {"id": "capabilities", "title": "Возможности", "description": "Диагностика", "state": "ready", "detail": ""},
        ],
        "advanced": [], "layers": {},
    }

def speech_core():
    return {
        "document": {"enabled": True, "version": 1},
        "selection": {"level": "full", "source": "global"},
        "editions": {
            "full": {"text": "Ты — самостоятельный персонаж Adminbot. Отвечай живо, по делу, не будь корпоративным ассистентом.",
                     "differs_from_factory": True, "withheld": False},
            "compact": {"text": "Ты — Adminbot: живой, прямой, без канцелярита.",
                        "differs_from_factory": False, "withheld": False},
        },
        "inheritance": {"scope": "global", "source": "global"},
        "permanent_note": "Характер постоянный: не меняется автоматически.",
        "can_edit": True,
        "block_ids": {"full": "personality_core_full", "compact": "personality_core_compact"},
        "diff": {"full": {"same": False, "changed": {"before": "заводская редакция", "after": "текущая редакция"}},
                 "compact": {"same": True, "changed": {}}},
    }

def api_get(path, query, headers):
    role = role_from_headers(headers)
    if path == "/api/me":
        return 200, me_payload(headers)
    if path == "/api/model-routing":
        return 200, model_routing_payload()
    if path == "/api/model-routing/roles/service":
        return 200, model_routing_payload()
    if path.startswith("/api/model-routing/connections"):
        return 200, model_routing_payload()
    if path.startswith("/api/model-routing/tasks/"):
        return 200, model_routing_payload()
    if path == "/api/access/me":
        me = me_payload(headers)
        return 200, {"is_global_admin": me["is_global_admin"], "role_name": me["role_name"],
                     "permissions": me["permissions"]}
    if path == "/api/access/chats":
        return 200, CHATS
    if path == "/api/config":
        return 200, current_config_payload(headers, query)
    if path == "/api/status/summary":
        with LOCK:
            code = int(STATE["fault"].get("summary_http") or 0)
            delay = float(STATE["fault"].get("summary_delay_ms") or 0)
        if delay:
            time.sleep(delay / 1000.0)
        if code:
            return code, {"detail": "status temporarily unavailable"}
        full = status_payload(query, headers)
        # Real quick-projection shape from StatusService.build_snapshot(
        # quick=True): empty uptime buckets, pending permsoc placeholder,
        # global context accounting, heavy sections null, cached llm cards.
        summary = {
            "bot": full.get("bot"),
            "server": full.get("server"),
            "llm": full.get("llm"),
            "llm_stats": full.get("llm_stats"),
            "context": {
                "used": full.get("context", {}).get("used"),
                "limit": full.get("context", {}).get("limit"),
                "unlimited": full.get("context", {}).get("unlimited", False),
                "truncated": full.get("context", {}).get("truncated", False),
                "source": "global",
            },
            "permsoc": {"master": None, "enabled": None, "total": 0,
                        "modules": {}, "pending": True},
            "random": None,
            "quantum": None,
            "experience": None,
            "intents": None,
            "uptime": {
                "buckets": [],
                "last_heartbeat": None,
                "since": full.get("uptime", {}).get("since"),
                "until": full.get("uptime", {}).get("until"),
                "generated_at": full.get("uptime", {}).get("generated_at"),
            },
            "projection": "summary",
        }
        return 200, summary
    if path == "/api/status":
        with LOCK:
            code = int(STATE["fault"].get("status_http") or 0)
            delay = float(STATE["fault"].get("status_delay_ms") or 0)
            if code:
                if STATE["fault"].get("status_http_once"):
                    STATE["fault"]["status_http"] = 0
                    STATE["fault"]["status_http_once"] = False
                return code, {"detail": "status temporarily unavailable"}
        if delay:
            time.sleep(delay / 1000.0)
        return 200, status_payload(query, headers)
    if path == "/api/status/logs":
        return 200, logs_payload(query)
    if path == "/api/status/key-history":
        return 200, key_history_payload()
    if path == "/api/config/keys/status":
        return 200, {"configured": True, "last4": "7f2a"}
    if path == "/api/config/time":
        return 200, {"timezone": "Europe/Moscow", "now": iso(), "weekday": "суббота",
                     "summary_schedule": {"state": "scheduled", "next_run": iso(time.time() + 7200)}}
    if path == "/api/config/timezones":
        return 200, ["Europe/Moscow", "UTC", "Asia/Yekaterinburg"]
    if path == "/api/config/overrides-map":
        return 200, {}
    if path == "/api/chat_lore/chats":
        return 200, [{"chat_id": -1001987654321, "title": "Тестовая"},
                     {"chat_id": -1001987654322, "title": "Мастерская"}]
    if path == "/api/chat_lore/admins":
        return 200, []
    if path == "/api/oversight/dossier_feed":
        return 200, {"items": dossier_feed_payload(), "total": 8, "limit": 16}
    if path == "/api/oversight/summary":
        return 200, {"problems": 3, "errors": 1, "warnings": 2}
    if path == "/api/shop/catalog":
        return 200, shop_catalog_payload(headers)
    if path == "/api/shop/orders":
        return 200, {"ok": True, "orders": []}
    if path == "/api/shop/balance":
        return 200, {"ok": True, "credits": 3, "credits_available": True,
                     "free": {"available": False, "status": "none"}, "note": ""}
    if path == "/api/shop/admin/overview":
        if role != "global":
            return 403, {"detail": "forbidden"}
        return 200, shop_admin_overview(headers)
    if path == "/api/shop/admin/orders":
        return 200, {"ok": True, "orders": []}
    if path == "/api/shop/admin/task-scope":
        return 200, {"ok": True, "scope": {"kind": "chat" if chat_id_from_headers(headers) is not None else "global",
                                           "available": True},
                     "policy": {"global": {}, "chat_override": {}},
                     "catalog": {"tools": [], "tool_groups": [], "params": [],
                                 "param_groups": [], "modules": [], "module_areas": []}}
    if path == "/api/shop/admin/votes":
        return 200, {"ok": True, "votes": []}
    if path == "/api/shop/admin/votes/history":
        return 200, {"ok": True, "rows": []}
    if path == "/api/shop/admin/menu-behavior":
        return 200, {"ok": True, "settings": {}}
    if path == "/api/shop/admin/vote-timers":
        return 200, {"ok": True, "timers": []}
    if path == "/api/speech/overview":
        return 200, speech_overview()
    if path == "/api/speech/core":
        return 200, speech_core()
    if path == "/api/speech/core/meta":
        return 200, {"ok": True, "factory": {"full": speech_core()["editions"]["full"]["text"],
                                             "compact": speech_core()["editions"]["compact"]["text"]}}
    if path == "/api/speech/style":
        return 200, {"document": {"inheritance": {"scope": "global", "source": "global"}},
                     "rules": [], "soft_instructions": [], "limits": {}}
    if path == "/api/speech/expression":
        return 200, {"controls": [{"id": "profanity", "title": "Мат", "enabled": False}],
                     "values": {"profanity": False}, "note": "", "inheritance": {"scope": "global"}}
    if path == "/api/speech/humor":
        return 200, {"scope": "global", "enabled": False, "techniques": []}
    if path == "/api/speech/examples":
        return 200, {"scope": "global", "samples": [], "examples": []}
    if path == "/api/speech/blocks":
        return 200, {"blocks": [], "families": [], "stale_values": 0}
    if path == "/api/speech/capabilities":
        return 200, {"trace": [], "trace_not_chosen": [], "available": []}
    if path == "/api/speech/inspector":
        return 200, {"layers": [], "available": False}
    if path == "/api/speech/learning":
        return 200, {"available": False, "lessons": []}
    if path == "/api/persona":
        return 200, {"values": {"name": "Adminbot", "biography": "Самостоятельный участник чата.",
                                "system_prompt_overrides": "", "is_aware_ai": False},
                     "meta": {"scope": "global", "updated_at": iso()}}
    if path == "/api/persona/health":
        return 200, {}
    if path == "/api/persona/self-model":
        return 200, {"rules": [], "applied": 0, "rejected": 0}
    if path == "/api/prompts/catalog":
        return 200, {"families": [], "prompts": []}
    if path == "/api/roles":
        return 200, {"roles": [{"role_name": "admin", "title": "Администратор",
                                "permissions": {"wildcard": True}, "role_type": "global_admin"},
                               {"role_name": "user", "title": "Пользователь",
                                "permissions": {"sections": []}, "role_type": "user"}],
                     "role_type": "global_admin"}
    if path == "/api/roles/tree":
        return 200, {"sections": [], "actions": [], "params": [], "keys": [],
                     "role_name": (query.get("role_name") or [""])[0]}
    if path.startswith("/api/roles/"):
        return 200, {"role_name": path.split("/api/roles/", 1)[1],
                     "permissions": {}, "tree": {"sections": [], "actions": [], "params": [], "keys": []}}
    if path == "/api/access/param_permissions":
        return 200, {"items": []}
    if path == "/api/access/diagnostic_policy":
        return 200, {"items": []}
    if path == "/api/admins":
        return 200, {"admins": [{"telegram_id": 5885953495, "role_name": "admin"}], "global_admins": [5885953495]}
    if path == "/api/info":
        return 200, {"html": "<p>Adminbot — управление чатами.</p>", "updated_at": iso()}
    if path == "/api/info/guide":
        return 200, {"markdown": "# Возможности\n\nКоротко о разделах.", "updated_at": iso()}
    if path.startswith("/api/prompts/") and path.endswith("/versions"):
        return 200, {"versions": [], "active_version": None}
    if path.startswith("/api/"):
        return 200, {}
    return 404, {"detail": "not found"}

def record_request(method, path, headers, body=None):
    item = {
        "method": method, "path": path,
        "chat_id": headers.get("X-Chat-Id"),
        "content_type": headers.get("Content-Type"),
        "body": body, "ts": iso(),
    }
    with LOCK:
        STATE["requests"].append(item)

def api_post(path, query, headers, body, raw_len):
    record_request("POST", path, headers, body)
    if path == "/api/config" and isinstance(body, dict):
        items = body.get("items") or []
        sk = scope_key_from_headers(headers)
        chat = chat_id_from_headers(headers)
        now = iso()
        with LOCK:
            if chat is not None:
                ck = str(chat)
                STATE["chat_values"].setdefault(ck, {})
                for it in items:
                    if isinstance(it, dict) and it.get("key") is not None:
                        STATE["chat_values"][ck][str(it["key"])] = it.get("value")
                STATE["updated_at"][ck] = now
                STATE["revision"][ck] = "rev-chat-" + str(int(time.time() * 1000))
            else:
                for it in items:
                    if isinstance(it, dict) and it.get("key") is not None:
                        STATE["global_values"][str(it["key"])] = it.get("value")
                STATE["updated_at"]["global"] = now
                STATE["revision"]["global"] = "rev-global-" + str(int(time.time() * 1000))
            keys = [it.get("key") for it in items if isinstance(it, dict)]
        return 200, {"updated": keys, "updated_at": now, "revalidated": False}
    if path.startswith("/api/shop/admin/catalog/") and isinstance(body, dict):
        key = urllib.parse.unquote(path.rsplit("/", 1)[-1])
        chat = chat_id_from_headers(headers)
        with LOCK:
            delay_ms = int(STATE.get("delay_shop_post_ms") or 0)
            if delay_ms > 0:
                # The POST reached the fixture server; client aborts at its 20s
                # timeout before any server-side write/mutation is committed.
                STATE["shop_posts"].append({
                    "key": key, "chat_id": chat, "body": body,
                    "headers": {"X-Chat-Id": headers.get("X-Chat-Id")},
                    "ts": iso(), "simulated_timeout": True, "committed": False,
                })
        if delay_ms > 0:
            time.sleep(delay_ms / 1000.0)
            return 504, {"detail": "fixture timed out simulated"}
        sk = str(chat) if chat is not None else "global"
        now = iso()
        with LOCK:
            rec = {
                "key": key, "chat_id": chat, "body": body,
                "headers": {"X-Chat-Id": headers.get("X-Chat-Id")},
                "ts": now,
            }
            STATE["shop_posts"].append(rec)
            st = STATE["products"].get(key)
            if st is None:
                return 404, {"detail": "not found"}
            if "enabled" in body:
                st["enabled"] = bool(body["enabled"])
            if "payment_mode" in body and body["payment_mode"] in ("inherit", "paid", "free"):
                st["payment_override"] = body["payment_mode"]
                if body["payment_mode"] == "free":
                    st["pricing_mode"] = "free"
                    st["price_xtr"] = 0
            pricing = body.get("pricing")
            if isinstance(pricing, dict):
                if pricing.get("mode") == "fixed":
                    st["pricing_mode"] = "fixed"
                    st["price_xtr"] = pricing.get("price_xtr")
                    st["price_state"] = "configured"
                    st["price_state_raw"] = "zero" if pricing.get("price_xtr") == 0 else "paid"
                    st["local_pricing_override"] = True
                elif pricing.get("mode") == "tiers":
                    st["pricing_mode"] = "tiers"
                    st["local_pricing_override"] = True
                    over = st.setdefault("moderation_overrides", {})
                    tiers_over = over.setdefault("tiers", {})
                    for tier in pricing.get("tiers") or []:
                        tid = str(tier.get("id") or "")
                        if tid:
                            tiers_over[tid] = {
                                "name": tier.get("name"),
                                "duration_value": tier.get("duration_value"),
                                "duration_unit": tier.get("duration_unit"),
                                "duration_mode": tier.get("duration_mode"),
                                "price_xtr": tier.get("price_xtr"),
                                "enabled": tier.get("enabled", True),
                            }
            if "allow_admin_moderation" in body or "authority_priority" in body or "action_pricing" in body:
                over = st.setdefault("moderation_overrides", {})
                if "allow_admin_moderation" in body:
                    over["allow_admin_moderation"] = bool(body.get("allow_admin_moderation"))
                if "authority_priority" in body:
                    over["authority_priority"] = bool(body.get("authority_priority"))
                for key, cfg in (body.get("action_pricing") or {}).items():
                    if not isinstance(cfg, dict):
                        continue
                    if key in ("warn", "delete_message"):
                        slot = over.setdefault("one_shot", {}).setdefault(key, {})
                        if "enabled" in cfg:
                            slot["enabled"] = bool(cfg["enabled"])
                        if "price_xtr" in cfg:
                            slot["price_xtr"] = cfg["price_xtr"]
                            slot["saved_price_xtr"] = cfg["price_xtr"]
            STATE["updated_at"][str(chat) if chat is not None else "global"] = now
            STATE["revision"][str(chat) if chat is not None else "global"] = "rev-shop-" + str(int(time.time() * 1000))
            ov = shop_admin_overview(headers)
            prod = next((p for p in ov["products"] if p["key"] == key), None)
        return 200, {"ok": True, "product": prod, "scope": ov["scope"]}
    if path == "/api/shop/admin/moderation/effective-preview":
        return 200, {"ok": True, "scope": {"kind": "chat" if chat_id_from_headers(headers) is not None else "global",
                                           "chat_id": chat_id_from_headers(headers)},
                     "action_key": (body or {}).get("action_key") or (body or {}).get("action") or "mute",
                     "kind": "long", "available": True, "shared_tiers": [
                         {"tier_id": "t-hour", "name": "Час", "duration_seconds": 3600, "price_xtr": 10},
                         {"tier_id": "t-day", "name": "Сутки", "duration_seconds": 86400, "price_xtr": 30},
                     ]}
    if path == "/api/shop/checkout":
        return 200, {"status": "confirmed", "order_id": "fixture-order-1", "message": "Тестовый заказ создан."}
    if path.startswith("/api/"):
        return 200, {"ok": True}
    return 404, {"detail": "not found"}

class Handler(BaseHTTPRequestHandler):
    server_version = "ReviewerFixture/1.0"

    def log_message(self, fmt, *args):
        if os.environ.get("FIXTURE_VERBOSE"):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, code, payload, ctype, extra=None, head=False, ranges=None):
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
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, total))
            self.send_header("Content-Length", str(len(chunk)))
            self.end_headers()
            if not head:
                self.wfile.write(chunk)
            return
        self.send_header("Content-Length", str(total))
        self.end_headers()
        if not head:
            self.wfile.write(payload)

    def _json(self, code, obj, head=False):
        data = json.dumps(obj, ensure_ascii=False).encode()
        self._send(code, data, "application/json; charset=utf-8", head=head)

    def _file(self, fs_path, head=False):
        try:
            data = fs_path.read_bytes()
        except OSError:
            self._send(404, b"not found", "text/plain; charset=utf-8", head=head)
            return
        ctype = TEXT_TYPES.get(fs_path.suffix.lower(), "application/octet-stream")
        if fs_path.suffix.lower() == ".html":
            text = data.decode("utf-8").replace("__APP_VERSION__", VERSION)
            text = text.replace("<head>", '<head>\n  <script src="/__fixture/boot.js"></script>', 1)
            data = text.encode("utf-8")
        rng = self.headers.get("Range")
        if rng and not head:
            m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
            if m:
                total = len(data)
                start = int(m.group(1) or 0)
                end = int(m.group(2)) if m.group(2) else total - 1
                if start <= end < total:
                    self._send(206, data, ctype, head=head, ranges=(start, end))
                    return
        self._send(200, data, ctype, head=head)

    def do_HEAD(self):
        self.do_GET(head=True)

    def do_GET(self, head=False):
        parsed = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(parsed.path)
        query = urllib.parse.parse_qs(parsed.query)
        if path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/__fixture/boot.js":
            self._send(200, BOOT_JS.encode(), TEXT_TYPES[".js"], head=head)
            return
        if path == "/__test/state":
            with LOCK:
                payload = {
                    "requests": STATE["requests"][-300:],
                    "shop_posts": STATE["shop_posts"],
                    "updated_at": STATE["updated_at"],
                    "revision": STATE["revision"],
                    "global_values": STATE["global_values"],
                    "chat_values": STATE["chat_values"],
                    "products": STATE["products"],
                    "fault": STATE["fault"],
                }
            self._json(200, payload, head=head)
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
        if path.startswith("/api/avatar/"):
            self._send(200, FIXTURE_PNG, "image/png", head=head)
            return
        if path.startswith("/api/"):
            # optional simulated server delay for shop admin overview
            if path == "/api/shop/admin/overview":
                with LOCK:
                    delay = STATE.get("admin_overview_delay_ms", 0)
                    fail = False
                    if STATE.get("fail_overview_remaining", 0) > 0:
                        STATE["fail_overview_remaining"] -= 1
                        fail = True
                if delay:
                    time.sleep(delay / 1000.0)
                if fail:
                    self._json(503, {"detail": "fixture overview unavailable"}, head=head)
                    return
            if path == "/api/shop/catalog":
                with LOCK:
                    fail = STATE.get("fail_next_catalog", False)
                    if fail:
                        STATE["fail_next_catalog"] = False
                if fail:
                    self._json(503, {"detail": "fixture catalog unavailable"}, head=head)
                    return
            if path == "/api/config":
                with LOCK:
                    fail = STATE.get("fail_next_config", False)
                    if fail:
                        STATE["fail_next_config"] = False
                if fail:
                    self._json(503, {"detail": "fixture config unavailable"}, head=head)
                    return
            code, payload = api_get(path, query, self.headers)
            self._json(code, payload, head=head)
            return
        self._send(404, b"not found", "text/plain; charset=utf-8", head=head)

    def do_PUT(self, head=False):
        parsed = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(parsed.path)
        query = urllib.parse.parse_qs(parsed.query)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw.decode("utf-8")) if raw else None
        except Exception:
            body = None
        if path.startswith("/api/model-routing/tasks/"):
            task_id = urllib.parse.unquote(path.rsplit("/", 1)[-1])
            record_request("PUT", path, self.headers, body)
            with LOCK:
                task = next((t for t in STATE["model_tasks"] if t["id"] == task_id), None)
                if task is not None and isinstance(body, dict):
                    if str(body.get("mode") or "") == "inherit":
                        task["source"] = "inherited"
                        task["source_label"] = "Наследует служебную модель" if task["role"] == "service" else "Наследует основную модель"
                        task["assignment"] = None
                    elif str(body.get("mode") or "") == "own":
                        task["source"] = "own"
                        task["source_label"] = "Своя модель"
                        assignment = {"mode": "own", "primary": body.get("primary") or ""}
                        if body.get("reserve"):
                            assignment["reserve"] = body.get("reserve")
                        task["assignment"] = assignment
                payload = model_routing_payload()
            self._json(200, payload, head=head)
            return
        if path.startswith("/api/"):
            record_request("PUT", path, self.headers, body)
            self._json(200, {"ok": True}, head=head)
            return
        self._send(404, b"not found", "text/plain; charset=utf-8", head=head)

    def do_POST(self, head=False):
        parsed = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(parsed.path)
        query = urllib.parse.parse_qs(parsed.query)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw.decode("utf-8")) if raw else None
        except Exception:
            body = None
        if path == "/__test/reset":
            reset_state()
            self._json(200, {"ok": True})
            return
        if path == "/__test/fault":
            with LOCK:
                if isinstance(body, dict):
                    for k in ("status_problem", "status_stale", "status_no_generated_at"):
                        if k in body:
                            STATE["fault"][k] = bool(body[k])
                    for k in ("status_http", "status_age_s", "summary_http",
                              "summary_delay_ms", "status_delay_ms"):
                        if k in body:
                            STATE["fault"][k] = int(body[k] or 0)
                    if "status_http_once" in body:
                        STATE["fault"]["status_http_once"] = bool(body["status_http_once"])
                    if "key_samples_count" in body:
                        STATE["fault"]["key_samples_count"] = int(body["key_samples_count"] or 24)
                    if "key_fail_indices" in body:
                        STATE["fault"]["key_fail_indices"] = list(body["key_fail_indices"] or [])
                    if "admin_overview_delay_ms" in body:
                        STATE["admin_overview_delay_ms"] = int(body["admin_overview_delay_ms"] or 0)
                    if "fail_next_overview" in body:
                        STATE["fail_overview_remaining"] = 4 if body.get("fail_next_overview") else 0
                    if body.get("fail_next_catalog"):
                        STATE["fail_next_catalog"] = True
                    if body.get("fail_next_config"):
                        STATE["fail_next_config"] = True
                    if "delay_shop_post_ms" in body:
                        STATE["delay_shop_post_ms"] = int(body["delay_shop_post_ms"] or 0)
            self._json(200, {"ok": True})
            return
        if path.startswith("/api/"):
            code, payload = api_post(path, query, self.headers, body, length)
            self._json(code, payload, head=head)
            return
        self._send(404, b"not found", "text/plain; charset=utf-8", head=head)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8890)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    if not (WEB / "index.html").exists():
        sys.exit("web/index.html not found under %s" % ROOT)
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    srv.daemon_threads = True
    print("Reviewer fixture: http://%s:%d/web/" % (args.host, args.port), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()
