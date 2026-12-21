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
import hashlib
import json
import os
import pathlib
import posixpath
import re
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
WEB = ROOT / "web"
STATIC = WEB / "static"
VERSION = "2.58.375"
TRAP = "r375-r05-unique-trap-9f4c1a"  # unique loopback fixture trap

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
        item("random.primary_provider", "memory", "memory_random", "Основной источник", "Основной квантовый источник случайности.", "str", "ibm_quantum", widget="select", select_options=["ibm_quantum", "anu", "lfdr"], select_labels=["IBM Quantum (аппаратный QPU)", "ANU Quantum Numbers (квантовые числа)", "LfDR QRNG (аппаратный QRNG)"], per_chat=False),
        item("random.fallback_order", "memory", "memory_random", "Случайность: запасные провайдеры", "Порядок запасных провайдеров.", "json", [], per_chat=False),
        item("random.fallback_enabled", "memory", "memory_random", "Случайность: автоматический запасной порядок", "Разрешить переход к запасным провайдерам.", "bool", True, per_chat=False),
        item("memory.random_source", "memory", "memory_random", "Режим источника", "Явный режим: квантовый или псевдослучайный.", "str", "quantum", widget="select", select_options=["quantum", "pseudorandom"], select_labels=["квантовый", "псевдослучайный (локальный)"], per_chat=True),
        item("memory.random_fallback_to_pseudorandom", "memory", "memory_random", "Псевдослучайный откат", "Разрешает локальный источник при недоступности провайдера.", "bool", True, per_chat=True),
        item("memory.random_uses_conversation_variant", "memory", "memory_random", "Варианты разговора", "Использовать случайность для вариантов участия.", "bool", True, per_chat=True),
        item("memory.random_uses_memory_recall", "memory", "memory_random", "Воспоминания", "Случайный выбор воспоминаний.", "bool", True, per_chat=True),
        item("memory.random_uses_archive_sample", "memory", "memory_random", "Архивные выборки", "Случайная выборка из архива.", "bool", True, per_chat=True),
        item("memory.random_uses_belief_review", "memory", "memory_random", "Пересмотр убеждений", "Случайный выбор убеждений для проверки.", "bool", True, per_chat=True),
        item("memory.random_uses_association_pair", "memory", "memory_random", "Пары ассоциаций", "Случайные пары для ассоциаций.", "bool", True, per_chat=True),
        item("memory.random_uses_ui_visualization", "memory", "memory_random", "Лента применений", "Показывать применения в статусе.", "bool", True, per_chat=True),
        item("keys.random_ibm_api_key", "keys", "keys_random", "Источник случайности: ключ IBM", "API key IBM Quantum Platform (маска).", "str", {"configured": True, "last4": "B7Q2"}, secret=True, group_ui="keys_random", per_chat=False),
        item("keys.random_ibm_crn", "keys", "keys_random", "Источник случайности: CRN IBM", "Полный CRN instance (маска).", "str", {"configured": True, "last4": "Z9K4"}, secret=True, per_chat=False),
        item("keys.random_ibm_instance", "keys", "keys_random", "Источник случайности: IBM instance", "Имя Quantum Compute instance.", "str", "open-instance", per_chat=False),
        item("keys.random_ibm_region", "keys", "keys_random", "Источник случайности: регион IBM", "Регион IBM Quantum Platform.", "str", "us-east", per_chat=False),
        item("keys.random_ibm_channel", "keys", "keys_random", "Источник случайности: канал IBM", "Канал IBM Quantum Platform.", "str", "ibm_quantum_platform", per_chat=False),
        item("keys.random_quantum_api_key", "keys", "keys_random", "Источник случайности: ключ ANU", "Ключ доступа к квантовым числам ANU (маска).", "str", {"configured": True, "last4": "M3N8"}, secret=True, per_chat=False),
        item("keys.random_quantum_plan", "keys", "keys_random", "Источник случайности: тариф", "Тариф ANU.", "str", "Trial", per_chat=False),
        item("keys.random_quantum_batch_length", "keys", "keys_random", "Источник случайности: размер партии", "Размер партии.", "int", 1024, per_chat=False),
        item("keys.random_quantum_data_type", "keys", "keys_random", "Источник случайности: тип чисел", "Формат чисел ANU.", "str", "uint16", per_chat=False),
        item("keys.random_quantum_endpoint", "keys", "keys_random", "Источник случайности: адрес ANU", "Адрес ANU.", "str", "https://api.quantumnumbers.anu.edu.au", per_chat=False),
        item("keys.random_quantum_request_timeout_seconds", "keys", "keys_random", "Таймаут", "Таймаут запроса.", "int", 5, per_chat=False),
        item("keys.random_quantum_refill_low_watermark", "keys", "keys_random", "Порог пополнения", "Порог пополнения.", "int", 256, per_chat=False),
        item("keys.random_quantum_buffer_max_values", "keys", "keys_random", "Максимум запаса", "Максимум запаса.", "int", 2048, per_chat=False),
        item("memory.random_exploration_probability", "memory", "memory_random", "Вероятность исследования", "Вероятность альтернативного выбора.", "float", 0.05, per_chat=True),
        item("memory.random_sleep_exploration_probability", "memory", "memory_random", "Вероятность во сне", "Вероятность исследования во сне.", "float", 0.05, per_chat=True),
        item("temporal.timezone", "temporal", "temporal_time", "Часовой пояс", "Пояс, в котором бот считает расписание и тихие часы.", "str", "Europe/Moscow"),
        item("temporal.quiet_hours_enabled", "temporal", "temporal_time", "Тихие часы", "Не писать в чат ночью без прямого обращения.", "bool", True),
        item("temporal.quiet_hours_start", "temporal", "temporal_time", "Начало тихих часов", "Локальное время, с которого начинается тишина.", "str", "23:00"),
        item("temporal.quiet_hours_end", "temporal", "temporal_time", "Конец тихих часов", "Локальное время, когда тишина заканчивается.", "str", "08:00"),
        item("temporal.digest_time", "temporal", "temporal_time", "Время сводки", "Когда отправлять плановую сводку чата.", "str", "21:00"),
        item("prompts.writer_style_prompt", "prompts", "prompts_writer", "Стиль ответов", "Сохранённый авторский текст, который задаёт манеру речи.", "str", "Пиши коротко и по делу. Не повторяй вопрос."),
        item("prompts.summary_l1_clusterizer_system_prompt", "prompts", "prompts_summary", "Кластеризатор L1", "Группировка сообщений по темам для гибридной сводки.", "str", "Раздели переписку на смысловые темы.", stage="synthesizer"),
        item("prompts.summary_l2_writer_system_prompt", "prompts", "prompts_summary", "Писатель статьи L2", "Собирает краткую статью из кластеров.", "str", "Напиши короткую сводку по темам.", stage="synthesizer"),
        item("prompts.summary_system_prompt", "prompts", "prompts_summary", "Системный промпт сводки", "Инструкция для сводки переписки чата.", "str", "Сделай краткую сводку переписки.", stage="verbalizer"),
        item("content.info_how_it_works", "content", "content_help", "Справка «Как это работает»", "Текст, который бот показывает по команде /help.", "str", "Админка управляет чатом, а не наоборот."),
        # ── R05-UX fixture: model routing / connections / reliability ────
        item("models.llm_display_name", "models", "models_main", "Название модели", "Отображаемое имя основной модели.", "str", "DeepSeek V4.1 Flash", per_chat=False),
        item("models.llm_base_url", "models", "models_main", "Адрес сервера", "Адрес API основной модели.", "str", "https://nano-gpt.com/v1/chat/completions", per_chat=False),
        item("models.llm_model_name", "models", "models_main", "Модель", "ID основной модели у провайдера.", "str", "deepseek-v4.1-flash-2026-12-revision-with-a-very-long-model-identifier-0001", per_chat=False),
        item("keys.llm_api_key", "keys", "keys_llm", "Ключ", "API-ключ основной модели (маска).", "str", {"configured": True, "last4": "7f2a"}, secret=True, per_chat=False),
        item("models.llm_fallback_display_name", "models", "models_fallback", "Название модели", "Отображаемое имя резервной модели.", "str", "Резерв ответов", per_chat=False),
        item("models.llm_fallback_base_url", "models", "models_fallback", "Адрес сервера", "Адрес API резервной модели.", "str", "https://apinet.cloud/v1", per_chat=False),
        item("models.llm_fallback_model", "models", "models_fallback", "Модель", "ID резервной модели.", "str", "deepseek-v4.1-flash", per_chat=False),
        item("keys.llm_fallback_api_key", "keys", "keys_llm", "Ключ", "API-ключ резервной модели (маска).", "str", {"configured": True, "last4": "b19c"}, secret=True, per_chat=False),
        item("models.service_primary_base_url", "models", "models_service", "Служебная: адрес основной модели", "Адрес API служебной модели.", "str", "https://api.openai.com/v1", per_chat=False),
        item("models.service_primary_model_name", "models", "models_service", "Служебная: основная модель", "ID служебной модели.", "str", "gpt-4.1-mini", per_chat=False),
        item("keys.service_primary_api_key", "keys", "keys_llm", "Ключ служебной модели", "API-ключ служебной модели (маска).", "str", {"configured": True, "last4": "3c4d"}, secret=True, per_chat=False),
        item("models.service_reserve_base_url", "models", "models_service", "Служебная: адрес резервной модели", "Адрес API резервной служебной модели.", "str", "https://api.anthropic.com", per_chat=False),
        item("models.service_reserve_model_name", "models", "models_service", "Служебная: резервная модель", "ID резервной служебной модели.", "str", "claude-sonnet-4", per_chat=False),
        item("keys.service_reserve_api_key", "keys", "keys_llm", "Ключ резервной служебной модели", "API-ключ резервной служебной модели (маска).", "str", {"configured": True, "last4": "5e6f"}, secret=True, per_chat=False),
        item("models.groq_display_name", "models", "models_extra_providers", "Название модели", "Отображаемое имя Groq.", "str", "Groq Whisper", per_chat=False),
        item("models.groq_base_url", "models", "models_extra_providers", "Адрес сервера", "Адрес Groq API.", "str", "https://api.groq.com/openai/v1", per_chat=False),
        item("models.groq_transcribe_model", "models", "models_extra_providers", "Модель", "Модель распознавания Groq.", "str", "whisper-large-v3", per_chat=False),
        item("keys.groq_api_key", "keys", "keys_groq", "Ключ Groq", "API-ключ Groq (маска).", "str", {"configured": True, "last4": "g1h2"}, secret=True, per_chat=False),
        item("models.openrouter_transcribe_display_name", "models", "models_extra_providers", "Название модели", "Отображаемое имя резервной транскрибации.", "str", "OpenRouter STT", per_chat=False),
        item("models.openrouter_base_url", "models", "models_extra_providers", "Адрес сервера", "Адрес OpenRouter API.", "str", "https://openrouter.ai/api/v1", per_chat=False),
        item("models.openrouter_transcribe_model", "models", "models_extra_providers", "Модель", "Резервная модель транскрибации.", "str", "openai/whisper-1", per_chat=False),
        item("keys.openrouter_api_key", "keys", "keys_openrouter", "Ключ OpenRouter", "API-ключ OpenRouter (маска).", "str", {"configured": True, "last4": "o1p2"}, secret=True, per_chat=False),
        item("models.openrouter_display_name", "models", "models_video_summary", "Название модели", "Отображаемое имя видео-выжимки.", "str", "OpenRouter Video", per_chat=False),
        item("models.video_primary_model", "models", "models_video_summary", "Модель", "Основная модель видео-выжимки.", "str", "google/gemini-2.5-flash", per_chat=False),
        item("models.video_fallback_model", "models", "models_video_summary", "Модель резерва", "Резервная модель видео-выжимки.", "str", "openai/gpt-4.1-mini", per_chat=False),
        item("models.embedding_display_name", "models", "models_embeddings", "Название модели", "Отображаемое имя модели памяти.", "str", "Основная память", per_chat=False),
        item("models.embedding_base_url", "models", "models_embeddings", "Адрес сервера", "Адрес API эмбеддингов.", "str", "https://api.openai.com/v1", per_chat=False),
        item("models.embedding_model_name", "models", "models_embeddings", "Модель", "ID модели эмбеддингов.", "str", "text-embedding-3-large", per_chat=False),
        item("keys.embedding_api_key", "keys", "keys_llm", "Ключ модели памяти", "API-ключ эмбеддингов (маска).", "str", {"configured": True, "last4": "7f2a"}, secret=True, per_chat=False),
        item("models.embedding_fallback_display_name", "models", "models_embeddings", "Название модели", "Отображаемое имя резервной модели памяти.", "str", "Резерв памяти", per_chat=False),
        item("models.embedding_fallback1_base_url", "models", "models_embeddings", "Адрес сервера", "Адрес резервной модели памяти.", "str", "https://embeddings.example/v1", per_chat=False),
        item("models.embedding_fallback1_model", "models", "models_embeddings", "Модель", "Модель резервной памяти.", "str", "text-embedding-3-small", per_chat=False),
        item("keys.embedding_fallback_api_key", "keys", "keys_llm", "Ключ резервной памяти", "API-ключ резервной памяти (маска).", "str", {"configured": True, "last4": "f1a2"}, secret=True, per_chat=False),
        item("models.embedding_fallback2_display_name", "models", "models_embeddings", "Название модели", "Отображаемое имя второй резервной памяти.", "str", "Резерв памяти 2", per_chat=False),
        item("models.embedding_fallback2_base_url", "models", "models_embeddings", "Адрес сервера", "Адрес второй резервной памяти.", "str", "https://embeddings2.example/v1", per_chat=False),
        item("models.embedding_fallback2_model", "models", "models_embeddings", "Модель", "Модель второй резервной памяти.", "str", "text-embedding-3-small", per_chat=False),
        item("keys.embedding_fallback_api_key_2", "keys", "keys_llm", "Ключ резервной памяти 2", "API-ключ второй резервной памяти (маска).", "str", {"configured": True, "last4": "f2b3"}, secret=True, per_chat=False),
        item("models.vision_api_base_url", "models", "models_vision", "Адрес сервера (пусто — основной)", "Адрес API распознавания изображений.", "str", "https://vision.example/v1", per_chat=False),
        item("models.vision_api_type", "models", "models_vision", "Тип API (openai_compatible)", "Тип API распознавания.", "str", "openai_compatible", per_chat=False),
        item("models.vision_model", "models", "models_vision", "Модель (пусто — основная)", "Модель распознавания изображений.", "str", "vision-model-2026-12", per_chat=False),
        item("keys.vision_api_key", "keys", "keys_vision", "Ключ (пусто — основной)", "API-ключ распознавания (маска).", "str", {"configured": False, "last4": ""}, secret=True, per_chat=False),
        item("models.image_base_url", "models", "models_images", "Адрес сервера", "Адрес API генерации изображений.", "str", "https://images.example/v1", per_chat=False),
        item("models.image_model", "models", "models_images", "Модель", "Модель генерации изображений.", "str", "image-gen-2026", per_chat=False),
        item("models.image_get_mode", "models", "models_images", "Режим GET-запроса", "Анонимный GET-запрос без ключа.", "bool", False, per_chat=False),
        item("keys.image_api_key", "keys", "keys_images", "Ключ", "API-ключ генерации изображений (маска).", "str", {"configured": True, "last4": "i1m2"}, secret=True, per_chat=False),
        item("models.llm_timeout", "models", "models_llm_timeouts", "Таймаут одного запроса, сек", "Сколько ждать ответ нейросети.", "float", 180.0, per_chat=False),
        item("models.llm_max_retries", "models", "models_llm_timeouts", "Повторов при сбое", "Сколько раз повторить запрос при сбое.", "int", 2, per_chat=False),
        item("models.llm_total_budget", "models", "models_llm_guard", "Предел одной основной попытки, сек", "Потолок времени на одну попытку.", "float", 360.0, per_chat=False),
        item("flags.llm_cb_enabled", "flags", "models_llm_guard", "Пауза после ошибок", "Временно не обращаться к модели после серии сбоев.", "bool", True, per_chat=False),
        item("models.llm_cb_failure_threshold", "models", "models_llm_guard", "Порог сбоев защитного переключателя", "Сколько сбоев подряд до паузы.", "int", 3, per_chat=False),
        item("models.llm_cb_cooldown_seconds", "models", "models_llm_guard", "Длительность паузы после ошибок, сек", "Сколько отдыхать после серии сбоев.", "float", 300.0, per_chat=False),
        item("keys.tavily_api_key", "keys", "keys_search", "Ключ Tavily", "API-ключ поиска Tavily (маска).", "str", {"configured": True, "last4": "t1a2"}, secret=True, per_chat=False),
        item("keys.exa_api_key", "keys", "keys_search", "Ключ Exa", "API-ключ поиска Exa (маска).", "str", {"configured": False, "last4": ""}, secret=True, per_chat=False),
        item("keys.media_share_secret", "keys", "keys_media", "Секрет ссылок", "Секрет временных ссылок (маска).", "str", {"configured": True, "last4": "m3d4"}, secret=True, per_chat=False),
    ]

GROUPS = [
    ("memory", "memory_random", "Случайность"),
    ("keys", "keys_random", "Случайность: подключение источников"),
    ("format", "format_length", "Длина и объём"), ("format", "format_markdown", "Оформление"),
    ("format", "format_style", "Интонация"), ("behavior", "behavior_reply", "Ответы"),
    ("limits", "limits_anticliche", "Анти-клише"),
    ("limits", "limits_context", "Контекст"), ("limits", "limits_memory", "Память"),
    ("flags", "flags_media", "Медиа"), ("flags", "flags_summary", "Сводки"),
    ("flags", "flags_random", "Случайность"),
    ("flags", "flags_images", "Изображения"), ("flags", "flags_vision", "Распознавание"),
    ("temporal", "temporal_time", "Время"), ("prompts", "prompts_writer", "Авторские промпты"),
    ("prompts", "prompts_summary", "Промпты сводок"),
    ("content", "content_help", "Справка"),
    ("models", "models_main", "Основная модель"),
    ("models", "models_fallback", "Фолбэк-модель"),
    ("models", "models_service", "Служебная модель"),
    ("models", "models_embeddings", "Отпечатки текста и длина"),
    ("models", "models_extra_providers", "Дополнительные провайдеры"),
    ("models", "models_video_summary", "Видео-выжимка (OpenRouter)"),
    ("models", "models_images", "Генерация изображений"),
    ("models", "models_vision", "Распознавание изображений"),
    ("models", "models_llm_timeouts", "Таймауты и повторы"),
    ("models", "models_llm_guard", "Бюджет и защита от сбоев"),
    ("keys", "keys_llm", "Основная нейросеть"),
    ("keys", "keys_groq", "Groq"),
    ("keys", "keys_openrouter", "OpenRouter"),
    ("keys", "keys_search", "Поиск: Exa и Tavily"),
    ("keys", "keys_images", "Генерация изображений: ключ"),
    ("keys", "keys_vision", "Распознавание изображений: ключ"),
    ("keys", "keys_media", "Медиа-шара"),
]

MODULES = []


def ux_modules_payload(role="global"):
    """R05-UX representative module catalog (visible registry + honest axes)."""
    path = ROOT / "tests" / "fixtures" / "module_registry_visible.json"
    try:
        specs = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        specs = []
    if not specs:
        specs = [{
            "id": "summary", "title": "Сводки чатов",
            "description": "Пересказывает разговоры и каналы, чтобы быстро вернуться к сути.",
            "catalog_group": "communication", "catalog_order": 1,
            "master_param": "flags.summary_enabled", "runtime_gate": "per_chat",
            "config_tab": "mod_summary", "visibility": "visible",
            "classification": "product_module",
        }]
    checked = iso(time.time())
    states = {
        "summary": {"desired": True, "effective_runtime": True, "ready": True,
                    "observed": True, "last_activity_at": iso(time.time() - 420),
                    "source": "global", "global_value": True, "chat_state": "inherit"},
        "direct": {"desired": True, "effective_runtime": True, "ready": True,
                   "observed": False, "last_activity_at": None,
                   "source": "global", "global_value": True, "chat_state": "inherit"},
        "factcheck": {"desired": True, "effective_runtime": True, "ready": False,
                      "reason_code": "provider_missing", "observed": None,
                      "last_activity_at": None,
                      "source": "global", "global_value": True, "chat_state": "inherit"},
        "search": {"desired": True, "effective_runtime": True, "ready": True,
                   "observed": None, "last_activity_at": None,
                   "source": "global", "global_value": True, "chat_state": "inherit"},
        "budgets": {"desired": False, "effective_runtime": False, "ready": True,
                    "observed": None, "source": "global", "global_value": False,
                    "chat_state": "inherit"},
        "embeddings": {"desired": True, "effective_runtime": True, "ready": True,
                       "observed": True, "last_activity_at": iso(time.time() - 1800),
                       "source": "global", "global_value": True, "chat_state": "inherit"},
    }
    out = []
    for spec in specs:
        if not isinstance(spec, dict) or not spec.get("id"):
            continue
        s = copy.deepcopy(spec)
        mid = s["id"]
        s["permissions"] = {"can_read": True,
                            "can_edit": role == "global"}
        st = {"capability": mid, "key": s.get("master_param") or "",
              "domain": "override", "chat_id": None, "chat_state": "inherit",
              "desired": True, "source": "global", "global_value": True,
              "global_source": "global", "emergency_block": False,
              "effective_runtime": True, "ready": None, "authorized": None,
              "observed": None, "observed_at": checked, "last_activity_at": None,
              "reason_code": None, "pending_restart": False, "version": None,
              "consent": None, "conflict": None}
        if mid in states:
            st.update(states[mid])
        if not s.get("master_param") and not s.get("gate_feature") and mid != "embeddings":
            st["desired"] = True if mid == "time" else None
        mp = s.get("master_param")
        if mp and mp in STATE.get("global_values", {}):
            val = bool(STATE["global_values"][mp])
            st["desired"] = val
            st["global_value"] = val
            st["effective_runtime"] = val and not st.get("emergency_block")
            if not val:
                st["reason_code"] = "capability_off"
        st["observed_at"] = checked
        st["checked_at"] = checked
        s["state"] = st
        s["gate"] = {"requested": bool(st.get("desired")),
                     "effective": bool(st.get("effective_runtime")),
                     "source": "product_toggle",
                     "env_param": "", "master_param": s.get("master_param") or ""}
        s.setdefault("tab", s.get("config_tab") or ("mod_" + mid))
        out.append(s)
    return out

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
    long_model = "deepseek-v4.1-flash-2026-12-revision-with-a-very-long-model-identifier-0001"
    profiles = [
        {"id": "answers.primary", "model": long_model, "provider": "nano-gpt.com",
         "base_url": "https://nano-gpt.com/v1/chat/completions", "configured": True},
        {"id": "answers.reserve", "model": "deepseek-v4.1-flash", "provider": "apinet.cloud",
         "base_url": "https://apinet.cloud/v1", "configured": True},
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
            t["chain"] = ([profiles[2], profiles[3]] if t["role"] == "service"
                          else [profiles[0], profiles[1]])
    text_routing = {
        "roles": [
            {"role": "answers", "label": "Основная модель",
             "profiles": profiles[:2],
             "chain": profiles[:2], "configured": True},
            {"role": "service", "label": "Служебная модель",
             "profiles": profiles[2:4],
             "chain": profiles[2:4], "configured": True},
        ]
    }
    rev_hash = hashlib.sha256(json.dumps(
        {"conns": [(c.get("id"), c.get("name"), c.get("model"), c.get("base_url"),
                    c.get("purpose"), c.get("has_key"), c.get("key_last4"))
                   for c in conns],
         "glob": {k: STATE.get("global_values", {}).get(k) for k in (
            "models.llm_base_url", "models.llm_model_name",
            "models.llm_fallback_base_url", "models.llm_fallback_model",
            "models.embedding_base_url", "models.embedding_model_name")}},
        sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    slots = [
        {"slot": "answers.primary", "enabled": True, "purpose": "chat",
         "source": "config", "api": "chat", "endpoint": "https://nano-gpt.com/v1/chat/completions",
         "model": long_model, "connection_id": "", "model_source": "config"},
        {"slot": "answers.reserve", "enabled": True, "purpose": "chat",
         "source": "config", "api": "chat", "endpoint": "https://apinet.cloud/v1",
         "model": "deepseek-v4.1-flash", "connection_id": "", "model_source": "config"},
        {"slot": "service.primary", "enabled": True, "purpose": "chat",
         "source": "config", "api": "chat", "endpoint": "https://api.openai.com/v1",
         "model": "gpt-4.1-mini", "connection_id": "", "model_source": "config"},
        {"slot": "service.reserve", "enabled": True, "purpose": "chat",
         "source": "config", "api": "chat", "endpoint": "https://api.anthropic.com",
         "model": "claude-sonnet-4", "connection_id": "", "model_source": "config"},
        {"slot": "embeddings.primary", "enabled": True, "purpose": "embeddings",
         "source": "config", "api": "embeddings", "endpoint": "https://api.openai.com/v1",
         "model": "text-embedding-3-large", "connection_id": "", "model_source": "config"},
    ]
    for c in conns:
        slots.append({
            "slot": "connection.%s" % c.get("id"), "enabled": True,
            "purpose": c.get("purpose") or "chat", "source": "connection",
            "api": "embeddings" if (c.get("purpose") == "embeddings") else "chat",
            "endpoint": c.get("base_url") or "", "model": c.get("model") or "",
            "connection_id": str(c.get("id") or ""), "model_source": "connection"})
    inactive = [
        {"slot": "embeddings.primary", "source": "env",
         "endpoint": "https://apinet.cloud/v1", "reason": "overridden_by_config"},
        {"slot": "embeddings.fallback", "source": "env",
         "endpoint": "https://stale-embed-fallback.example/v1", "reason": "disabled_by_config"},
    ]
    effective_slots = {"revision": rev_hash, "slots": slots,
                       "inactive": inactive}
    return {"connections": conns, "text_tasks": tasks, "text_routing": text_routing,
            "effective_slots": effective_slots}

def default_model_state():
    return {
        "model_connections": [
            {"id": 1, "name": "UI primary", "provider": "openai", "model": "gpt-4.1",
             "purpose": "chat",
             "base_url": "https://api.openai.com/v1", "has_key": True,
             "key_last4": "1111", "in_use_by": []},
            {"id": 2, "name": "UI reserve", "provider": "anthropic", "model": "claude-sonnet-4",
             "purpose": "embeddings",
             "base_url": "https://api.anthropic.com", "has_key": True,
             "key_last4": "2222", "in_use_by": ["direct.l1"]},
            {"id": 3, "name": "Длинное имя подключения для проверки компактной строки",
             "provider": "custom", "model": "very-long-model-identifier-for-wrapping-check-2026-12",
             "purpose": "chat",
             "base_url": "https://provider.example/v1/chat/completions",
             "has_key": False, "key_last4": "", "in_use_by": []},
        ],
        "model_tasks": [
            {"id": "direct.l1", "label": "Планировщик ответа (L1)",
             "group": "Ответы и планирование",
             "description": "Планирует ответ и принимает решение reply/react/silent.",
             "role": "service", "role_label": "Служебная модель",
             "inherits": None, "source": "inherited",
             "source_label": "Наследует служебную модель", "assignment": None,
             "inherited_label": "служебную модель", "supports_reserve": True,
             "reserve_reason": "", "role_chain_configured": True,
             "chain": [], "choices": []},
            {"id": "direct.writer", "label": "Финальный ответ (Writer)",
             "group": "Ответы и планирование",
             "description": "Формирует итоговый текст для пользователя.",
             "role": "answers", "role_label": "Основная модель",
             "inherits": None, "source": "own", "source_label": "Своя модель",
             "assignment": {"mode": "own", "primary": "answers.primary",
                            "reserve": "answers.reserve"},
             "inherited_label": "основную модель", "supports_reserve": True,
             "reserve_reason": "", "role_chain_configured": True,
             "chain": [], "choices": []},
            {"id": "intel.background", "label": "Фоновые проверки",
             "group": "Память и развитие", "description": "Оценка важности и анти-клише в фоне.",
             "role": "service", "role_label": "Служебная модель",
             "inherits": None, "source": "inherited",
             "source_label": "Наследует служебную модель", "assignment": None,
             "inherited_label": "служебную модель", "supports_reserve": False,
             "reserve_reason": "Резерв для этой задачи не предусмотрен",
             "role_chain_configured": True, "chain": [], "choices": []},
            {"id": "factcheck.analysis", "label": "Фактчек: анализ",
             "group": "Фактчек и инструменты", "description": "Разбирает утверждение и строит вердикт.",
             "role": "service", "role_label": "Служебная модель",
             "inherits": None, "source": "own", "source_label": "Своя модель",
             "assignment": {"mode": "own", "primary": "service.primary"},
             "inherited_label": "служебную модель", "supports_reserve": True,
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
            "r04_lfdr_state": "unverified",
            "r04_lfdr_check": None,
            "requests": [],
            "vis_log": [],
            "status_full_started_at": 0.0,
            "fault": {
                "status_problem": False,
                "status_http": 0,
                "status_http_once": False,
                "status_stale": False,
                "status_age_s": 0,
                "status_no_generated_at": False,
                "server_missing": False,
                "long_rows": False,
                "long_help": False,
                "budget_calls_used": None,
                "budget_calls_limit": None,
                "budget_tokens_used": None,
                "budget_tokens_limit": None,
                "summary_http": 0,
                "summary_delay_ms": 0,
                "status_delay_ms": 0,
                "shared_db_blocked": False,
                "vitality_quantum": False,
                "field_unavailable": False,
                "cog_http": 0,
                "cog_delay_ms": 0,
                "cog_delay_by_chat": {},
                "config_delay_ms": 0,
                "key_samples_count": 288,
                "key_fail_indices": [2, 40, 97, 150, 270],
                "key_gap_indices": [41, 98, 203],
                "cog_zero_nodes": False,
                "cog_zero_full": False,
                "cog_live_like": False,
                "model_save_error": "",
                "llm_test_fail": False,
                "route_conflict": False,
                "vis_delay_after_status_ms": 0,
                "vis_http": 0,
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
        base_items = STATE["base_items"]
        if STATE["fault"].get("long_rows"):
            base_items = list(base_items)
            for li in range(60):
                row = copy.deepcopy(base_items[0])
                row.update({
                    "key": "limits.long_form_field_%02d" % li,
                    "category": "limits", "group": "limits_user_aliases",
                    "title": "Параметр формы имени %02d" % (li + 1),
                    "description": "Длинная форма из множества настроек раздела памяти для проверки видимого Decrypt-слоя.",
                    "type": "str", "value": "значение %02d" % (li + 1),
                    "widget": "", "stage": None, "per_chat": True,
                    "can_edit": True,
                })
                base_items.append(row)
        for base in base_items:
            row = copy.deepcopy(base)
            row["value"] = vals.get(row["key"], row["value"])
            if chat is not None and row["key"] in chat_over:
                row["chat_source"] = "chat"
            else:
                row["chat_source"] = "global"
            row["global_value"] = STATE["global_values"].get(row["key"])
            items.append(row)
        group_src = list(GROUPS)
        if STATE["fault"].get("long_rows"):
            group_src.append(("limits", "limits_user_aliases", "Имена участников"))
        groups = [{"id": "%s.%s" % (cat, gid), "category": cat, "group": gid,
                   "title": title, "order": 10} for (cat, gid, title) in group_src]
        state_key = str(chat) if chat is not None else "global"
        updated = STATE["updated_at"].get(state_key, STATE["updated_at"]["global"])
        return {"items": items, "groups": groups,
                "modules": ux_modules_payload(role_from_headers(headers)),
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

def r04_random_status(now, headers=None):
    """R04-04 representative production-like random status (combo values, not UI)."""
    def _eff(key, default):
        chat = None
        try:
            chat = chat_id_from_headers(headers or {})
        except Exception:
            chat = None
        if chat is not None:
            co = STATE["chat_values"].get(str(chat), {})
            if key in co:
                return co[key]
        if key in STATE["global_values"]:
            return STATE["global_values"][key]
        for it in STATE.get("base_items", []):
            if it.get("key") == key:
                return it.get("value")
        return default
    with LOCK:
        mode_item = None
        for it in STATE.get("base_items", []):
            if it.get("key") == "memory.random_source":
                mode_item = it
                break
        try:
            chat_id = chat_id_from_headers(headers or {})
        except Exception:
            chat_id = None
        try:
            role = role_from_headers(headers or {})
        except Exception:
            role = "global"
        scope = "restricted" if role == "limited" else (
            "chat" if chat_id is not None else "global")
        selected = _eff("memory.random_source", "quantum")
        order = STATE["global_values"].get("random.fallback_order", [])
        if isinstance(order, str):
            try:
                order = json.loads(order)
            except Exception:
                order = []
        order_state = "set" if "random.fallback_order" in STATE["global_values"] else "absent"
        order_raw = STATE["global_values"].get("random.fallback_order", None)
        fb_on = bool(STATE["global_values"].get("random.fallback_enabled", True))
        raw_primary = str(STATE["global_values"].get("random.primary_provider", "") or "").strip()
        primary_state = "set" if raw_primary in ("ibm_quantum", "anu", "lfdr") else ("requires_resolution" if raw_primary else "absent")
        primary = raw_primary if primary_state == "set" else "ibm_quantum"
        effective_order = [primary] + [p for p in (order or []) if p != primary] if fb_on else [primary]
        mem_fb = bool(_eff("memory.random_fallback_to_pseudorandom", True))
        lfdr_check = STATE.get("r04_lfdr_check")
        lfdr_state = STATE.get("r04_lfdr_state", "unverified")
        if lfdr_check:
            lfdr_state = "active" if lfdr_check.get("healthy") else "degraded"
        explicit_local = selected == "pseudorandom"
        if explicit_local:
            effective_source, effective_provider, blocker = "pseudorandom", None, None
            prng_active = False
        elif effective_order and primary == "ibm_quantum":
            effective_source, effective_provider = "pseudorandom", None
            blocker = "invalid_instance"
            prng_active = mem_fb
        else:
            effective_source = "quantum" if effective_order else "deferred"
            effective_provider = effective_order[0] if effective_order else None
            blocker = None if effective_provider else "provider_unconfigured"
            prng_active = False
        base_ts = int(now)
        providers = [
            {"id": "ibm_quantum", "title": "IBM Quantum", "entropy_class": "hardware_quantum",
             "requires_key": True, "configured": True, "reserve": 0, "consumable": False,
             "quarantined": 339, "config_matches": False, "state": "degraded",
             "last_error": "invalid_instance", "last_reason": "The given API token is associated with an account that does not have access to the instance ***.",
             "last_stage": "instance", "last_failure_at": base_ts - 200000, "last_success_at": base_ts - 1300000,
             "last_check": None, "last_check_at": None, "last_check_healthy": None,
             "last_check_blocker": None, "last_check_stage": None,
             "last_check_latency_ms": None, "last_check_length": None,
             "last_refill_at": 1796431822, "last_refill_length": 1024,
             "breaker": {"fails": 0, "circuit_open_until": 0.0},
             "last_job": {"backend": "ibm_fez", "state": "completed"},
             "jobs": [], "plan": "Open", "usage": None, "key_present": True,
             "crn_present": True, "dependency": True, "max_inflight": 1,
             "max_jobs_per_day": 4, "max_qpu_seconds_per_day": 120},
            {"id": "anu", "title": "ANU Quantum Numbers", "entropy_class": "hardware_quantum",
             "requires_key": True, "configured": True, "reserve": 1053, "consumable": True,
             "quarantined": 0, "config_matches": True, "state": "active",
             "last_check": None, "last_check_at": None, "last_check_healthy": None,
             "last_check_blocker": None, "last_check_stage": None,
             "last_check_latency_ms": None, "last_check_length": None,
             "last_refill_at": 1795501393, "last_refill_length": 1024},
            {"id": "lfdr", "title": "LfDR QRNG", "entropy_class": "hardware_quantum",
             "requires_key": False, "configured": True, "reserve": 1023, "consumable": True,
             "quarantined": 0, "config_matches": True, "state": lfdr_state,
             "last_check": lfdr_check,
             "last_check_at": (lfdr_check or {}).get("checked_at"),
             "last_check_healthy": (lfdr_check or {}).get("healthy"),
             "last_check_blocker": (lfdr_check or {}).get("blocker"),
             "last_check_stage": (lfdr_check or {}).get("stage"),
             "last_check_latency_ms": (lfdr_check or {}).get("latency_ms"),
             "last_check_length": (lfdr_check or {}).get("length"),
             "last_refill_at": 1795529371, "last_refill_length": 1024,
             "last_error": ((lfdr_check or {}).get("blocker")
                            if lfdr_check and not lfdr_check.get("healthy") else None),
             "last_reason": ((lfdr_check or {}).get("reason")
                             if lfdr_check and not lfdr_check.get("healthy") else None),
             "last_success_at": None,
             "last_failure_at": None, "breaker": {"fails": 0, "circuit_open_until": 0.0}},
        ]
        last_use = {
            "draw_id": "fixture-last-use", "created_at": 1797744649,
            "source": "pseudorandom", "provider": "python-random",
            "provider_id": None, "fallback_reason": blocker,
            "purpose": "sleep_after_consolidation",
        } if (scope in ("global", "chat") and not explicit_local) else None
        return {
            "enabled": True, "available": True,
            "selected_source": selected, "effective_source": effective_source,
            "quantum_active": effective_source == "quantum",
            "anu_state": "active", "blocker": blocker, "key_present": True,
            "provider": effective_provider, "entropy_class": "hardware_quantum" if effective_source == "quantum" else None,
            "providers": providers,
            "provider_reserve": {"ibm_quantum": 0, "anu": 1053, "lfdr": 1023},
            "provider_quarantined": {"ibm_quantum": 339, "anu": 0, "lfdr": 0},
            "reserve_quarantined": 339, "fallback_setting_label": "псевдослучайный откат (не квантовый)",
            "reserve_remaining": 2076, "buffer_max": 2048, "low_watermark": 256,
            "last_batch": {"batch_id": "ibm_a0f2", "provider": "ibm_quantum",
                           "provider_id": "ibm_quantum", "data_type": "uint16",
                           "length": 1024, "reserved_upto": 1024,
                           "consumed_upto": 849, "created_at": 1796431822,
                           "config_matches": True},
            "last_use": last_use, "last_event_at": (last_use or {}).get("created_at") or 1796431822,
            "last_event_kind": "use" if last_use else "refill",
            "draws": {"quantum": 10, "pseudorandom": 4147},
            "last_fallback_reason": blocker, "last_fallback_at": base_ts - 200000 if blocker else None,
            "activated_at": 1791385085, "fallback_setting": mem_fb,
            "primary_provider": primary, "primary_setting_raw": raw_primary,
            "primary_setting_state": primary_state,
            "resolved_primary": primary if not explicit_local else None,
            "effective_provider": effective_provider,
            "fallback_enabled": fb_on, "fallback_order": [p for p in (order or []) if p != primary],
            "fallback_order_raw": order_raw, "fallback_order_state": order_state,
            "effective_order": effective_order,
            "prng_active": prng_active, "prng_setting": mem_fb,
            "lfdr_state": "unverified", "ibm_state": "degraded",
            "ibm_jobs": [], "ibm_last_job": {"backend": "ibm_fez", "state": "completed"},
            "ibm_plan": "Open", "ibm_usage": None,
            "ibm_usage_remaining_ru": None, "ibm_usage_remaining_seconds": None,
            "ibm_usage_limit_reached": None, "ibm_key_present": True,
            "ibm_crn_present": True, "ibm_dependency": True, "plan": "Trial",
            "policy_version": "mca10a-v1", "recent_draws": [], "recent_draws_scope": scope,
            "forecast": {"mode": effective_source, "selected_source": selected,
                         "primary_provider": primary, "resolved_primary": primary if not explicit_local else None,
                         "effective_provider": effective_provider,
                         "order": effective_order,
                         "skipped": ([{"provider": primary, "reason": blocker}] if blocker and not explicit_local else []),
                         "blocker": blocker,
                         "fallback_provider": (primary if blocker and not explicit_local else None),
                         "local_fallback_allowed": mem_fb,
                         "computed_without_request": True},
            "fallback_provider": (primary if blocker and not explicit_local else None),
            "skip_reasons": ([{"provider": primary, "reason": blocker}] if blocker and not explicit_local else []),
            "field": {
                "ready": True, "state": "no_data",
                "policy_version": "q07-field-v1", "window_days": 30,
                "generated_at": base_ts, "scope": scope,
                "maps": 2 if scope == "global" else (1 if scope == "chat" else 0),
                "primary": {
                    "cells": 3 if scope == "global" else (2 if scope == "chat" else 0),
                    "observations": (21 if scope == "global" else
                                     (6 if scope == "chat" else 0)),
                    "state": "no_data", "anomaly_kind": "none",
                    "null_quantile": 0.95,
                },
            },
            "uses": ({
                "enabled": True, "cursor": 1, "scope": scope,
                "events": [{
                    "key": "fixture-use-" + scope, "ts": base_ts - 180,
                    "event_name": "random_uses", "outcome": "success",
                    "stage": "fixture", "reason_code": None,
                    "details": {
                        "purpose": "fixture_use_" + scope,
                        "actual_source": effective_source,
                        "actual_provider": effective_provider,
                        "selected": "fixture", "form": "observation",
                    },
                }],
            } if scope in ("global", "chat") else {
                "enabled": False, "events": [], "cursor": None,
                "scope": scope,
            }),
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
            "state": (str(flt.get("status_bot_state") or "") or
                      ("polling_error" if fault else "polling")),
            "mode": "polling", "local_api": False,
            "download_enabled": True, "version": VERSION,
            "errors_total": 2 if fault else 0,
            "started_at": iso(now - (3 * 86400 + 7 * 3600)),
            "stale": stale_flag,
        },
        "server": {
            "cpu_percent": float(STATE["fault"].get("server_cpu_percent", 23.4)), "cpu_count": 4,
            "memory": {"total": 4 * 1024 ** 3, "used": 2.4 * 1024 ** 3, "percent": float(STATE["fault"].get("server_mem_percent", 61))},
            "disk": {"total": 80 * 1024 ** 3, "used": 41 * 1024 ** 3, "percent": float(STATE["fault"].get("server_disk_percent", 51))},
            "loadavg": [0.42, 0.38, 0.31],
            "process": {"pid": 1917, "rss_mb": 318.4, "threads": 41, "cpu": 4.2},
        },
        "llm": [
            {"module_id": "main_chat", "module_title": "Основная модель",
             "group_id": "chat", "group_title": "Диалог", "provider": "nano-gpt.com",
             "purpose": "chat", "slot": "answers.primary",
             "base_url": "https://nano-gpt.com/v1/chat/completions",
             "model": "deepseek-v4.1-flash-2026-12-revision-with-a-very-long-model-identifier-0001",
             "model_source": "config",
             "key": {"configured": True, "last4": "7f2a"},
             "health": {"status": "ok", "ok": True, "checked_at": iso(now - 20),
                        "result_source": "provider"}},
            {"module_id": "writer", "module_title": "Резерв ответов",
             "group_id": "chat", "group_title": "Диалог", "provider": "apinet.cloud",
             "purpose": "chat", "slot": "answers.reserve",
             "base_url": "https://apinet.cloud/v1",
             "model": "deepseek-v4.1-flash", "model_source": "config",
             "key": {"configured": True, "last4": "b19c"},
             "health": {"status": "ok", "ok": True, "checked_at": iso(now - 30),
                        "result_source": "provider"}},
            {"module_id": "embeddings", "module_title": "Основная память",
             "group_id": "memory", "group_title": "Память", "provider": "openai",
             "purpose": "embeddings", "slot": "embeddings.primary",
             "base_url": "https://api.openai.com/v1",
             "model": "text-embedding-3-large", "model_source": "default",
             "key": {"configured": True, "last4": "7f2a"},
             "health": {"status": "timeout", "ok": False} if fault else
                       {"status": "ok", "ok": True, "checked_at": iso(now - 40),
                        "result_source": "provider"}},
        ] + ([{
            "module_id": "conflict_reserve", "module_title": "Резерв ответов (конфликт)",
            "group_id": "chat", "group_title": "Диалог", "provider": "apinet.cloud",
            "purpose": "chat", "slot": "answers.reserve",
            "base_url": "https://apinet.cloud/v1",
            "model": "deepseek-v4.1-flash", "capability_denied": True,
            "key": {"configured": True, "last4": "b19c"},
            "health": {"status": "unsupported_capability", "ok": False,
                       "capability_denied": True, "synthetic": True,
                       "capability_reason": "purpose_not_chat",
                       "error_code": "embedding_only_endpoint",
                       "checked_at": None, "result_source": "config_denial"},
        }] if flt.get("route_conflict") else []),
        "llm_stats": {"requests": 1841, "timeouts": 3, "fallbacks": 6, "timeout_share": 0.0016},
        "permsoc": {},
        "context": {"used": 18240, "limit": 64000, "unlimited": False, "truncated": False, "source": "chat"},
        "random": r04_random_status(now, headers),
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
            "buckets": ([{"ts": iso(now - (288 - i) * 300),
                          "status": ("up" if i % 29 else "down") if i not in (41, 97, 203) else None}
                         for i in range(288)]),
            "last_heartbeat": iso(now - 300), "since": iso(now - 86400),
            "until": iso(now), "generated_at": gen_at,
        },
        "logs_period": {
            "capacity": 1000,
            "entries": 142,
            "oldest_ts": iso(now - 86400 * 2 - 3600),
            "newest_ts": iso(now - 120),
        },
    }
    if flt.get("server_missing"):
        payload["server"] = None
    if flt.get("field_unavailable") and isinstance(payload.get("random"), dict):
        payload["random"]["field"] = {"ready": False, "state": "unavailable"}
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
    now = time.time()
    period = {"capacity": 1000, "entries": 142,
              "oldest_ts": iso(now - 86400 * 2 - 3600),
              "newest_ts": iso(now - 120)}
    return {"logs": rows, "count": len(rows), "counts": counts,
            "events": [], "period": period}

def key_history_payload():
    """Representative KeyHistory API shape: five-minute buckets, integer epoch
    seconds aligned to 300s slots, allowlisted ts/ok/http_status, module_title."""
    now = time.time()
    bucket_now = int(now // 300) * 300
    with LOCK:
        count = max(1, int(STATE["fault"].get("key_samples_count") or 288))
        fail_idx = set(int(x) for x in (STATE["fault"].get(
            "key_fail_indices") or [2, 40, 97, 150, 270]))
        gap_idx = set(int(x) for x in (STATE["fault"].get(
            "key_gap_indices") or [41, 98, 203]))
    samples = []
    for j in range(count):
        idx_from_tail = count - 1 - j
        if j in gap_idx:
            samples.append({"ts": bucket_now - idx_from_tail * 300,
                            "ok": None, "http_status": None})
            continue
        ok = j not in fail_idx
        samples.append({
            "ts": bucket_now - idx_from_tail * 300,
            "ok": ok,
            "http_status": 200 if ok else 504,
        })
    return {
        "version": 1, "generated_at": iso(now),
        "providers": [
            {"module_id": "memory", "module_title": "Резерв памяти",
             "provider": "apinet.cloud", "model": "deepseek-v4.1-flash",
             "samples": samples},
            {"module_id": "embeddings", "module_title": "Основная память",
             "provider": "openai", "model": "text-embedding-3-large",
             "samples": [{"ts": bucket_now - (count - 1 - j) * 300, "ok": True,
                          "http_status": 200} for j in range(count)]},
        ],
    }

def memory_lessons_payload():
    now = time.time()
    with LOCK:
        long_rows = bool(STATE["fault"].get("long_rows"))
    if long_rows:
        rows = []
        for i in range(64):
            rows.append({
                "lesson_id": "ls-long-%03d" % i, "version": 1 + (i % 4),
                "scope": "global" if i % 3 else "chat",
                "scope_chat_id": -1001987654321 if i % 3 == 0 else None,
                "type": ["retrieval", "failure_pattern", "format", "safety"][i % 4],
                "status": ["active", "validated", "suspended"][i % 3],
                "applicability": "длинная таблица уроков — строка %02d" % (i + 1),
                "grounds_count": 1 + (i % 5),
                "versions": {"policy": "append" if i % 2 else "replace"},
                "applications_count": i % 7,
                "counters": {"success": i % 4, "failure": i % 2, "unknown": i % 3},
                "recommendation": "Проверять условие строки %02d перед применением." % (i + 1),
                "exceptions": "кроме случая %02d" % (i + 1) if i % 4 == 0 else "",
                "applied": i % 3 != 1, "trace_available": i % 5 == 0,
                "trace_ids": ["ep-%03d" % i] if i % 5 == 0 else [],
                "updated_at": iso(now - 600 * (i + 1)),
                "created_at": iso(now - 1200 * (i + 1)),
            })
        return {"enabled": True, "state": "active", "count": len(rows), "lessons": rows}
    return {
        "enabled": True, "state": "active", "count": 2,
        "lessons": [
            {"lesson_id": "ls-001", "version": 2, "scope": "global",
             "type": "retrieval", "status": "active",
             "applicability": "вопросы о сроках и датах",
             "grounds_count": 3, "versions": {"policy": "append"},
             "applications_count": 4,
             "counters": {"success": 2, "failure": 1, "unknown": 1},
             "recommendation": "Проверять дату события в первую очередь.",
             "exceptions": "без даты — не применять", "applied": True,
             "trace_available": True, "trace_ids": ["ep-101"],
             "updated_at": iso(now - 600), "created_at": iso(now - 1200)},
            {"lesson_id": "ls-002", "version": 1, "scope": "chat",
             "scope_chat_id": -1001987654321, "type": "failure_pattern",
             "status": "validated", "applicability": "повторные запросы",
             "grounds_count": 1, "versions": {"policy": "replace"},
             "applications_count": 0,
             "counters": {"success": 0, "failure": 0, "unknown": 0},
             "recommendation": "Не повторять уже известный вопрос.",
             "exceptions": "", "applied": False, "trace_available": False,
             "updated_at": iso(now - 3600), "created_at": iso(now - 7200)},
        ],
    }

def stories_summary_payload():
    return {
        "enabled": True, "state": "ok", "manage_enabled": True,
        "chat_id": -1001987654321,
        "counters": {"total": 2, "new_window": 1, "extended_window": 1,
                     "pending_verification": 1, "contradictions_window": 0},
        "progress": {
            "episodes_build": {"state": "ok", "last_outcome": "success",
                               "last_ts": time.time()},
            "episodes_backfill": {"state": "completed", "active": False},
        },
    }

def _story_row(story_id, title, summary, state, verification, episodes):
    now = time.time()
    return {
        "story_id": story_id, "title": title, "display_title": title,
        "summary": summary, "state": state, "verification": verification,
        "content_status": "ok", "has_overrides": False,
        "excluded_from_retrieval": False,
        "event_start_ts": int(now - 7200), "event_end_ts": int(now - 3600),
        "discovered_at": int(now - 3000), "updated_at": int(now - 1800),
        "num_episodes": episodes, "expected_version": 2,
        "participants": [5885953495, 777000111],
        "display_names": [
            {"id": 5885953495, "name": "Preview", "ambiguous": False},
            {"id": 777000111, "name": "Reader", "ambiguous": False},
        ],
        "claims": [],
    }

def stories_payload():
    return {
        "enabled": True, "manage_enabled": True, "has_more": False,
        "next_cursor": None, "total": 2,
        "items": [
            _story_row("st-001", "Проверка релиза",
                       "Договорились проверить сборку после обеда.", "open",
                       "tentative", 3),
            _story_row("st-002", "Настройка магазина",
                       "Обсудили порядок проверки цены после сохранения.",
                       "closed", "confirmed", 2),
        ],
    }

def stories_feed_payload():
    now = time.time()
    return {
        "enabled": True, "cursor": 1,
        "events": [
            {"id": 1, "event": "story_built", "title": "Проверка релиза",
             "text": "Собрана история из трёх эпизодов.", "outcome": "success",
             "story_id": "st-001", "event_start": int(now - 7200),
             "event_end": int(now - 3600), "discovered_at": int(now - 3000),
             "participants": [5885953495, 777000111],
             "display_names": [
                 {"id": 5885953495, "name": "Preview", "ambiguous": False},
                 {"id": 777000111, "name": "Reader", "ambiguous": False},
             ],
             "ts": int(now - 600)},
        ],
    }

def access_param_permissions_payload():
    items = {}
    rows = [
        ("format.reply_length", "Длина ответов", "format", "format_length",
         "Длина и объём", "format", "Формат", "status", "Статус", 1,
         ["user", "moderator"], ["local_admin"]),
        ("limits.chat_context_budget_tokens", "Бюджет контекста", "limits",
         "limits_context", "Контекст", "limits", "Лимиты", "status",
         "Статус", 1, ["user"], ["moderator", "local_admin"]),
        ("prompts.writer_style_prompt", "Стиль ответов", "prompts",
         "prompts_writer", "Авторские промпты", "prompts", "Промпты", "ai",
         "ИИ", 2, ["moderator"], ["local_admin"]),
    ]
    for (key, title, cat, grp, grp_title, tab, tab_title, nav, nav_title,
         nav_order, view_roles, edit_roles) in rows:
        items[key] = {
            "key": key, "title": title, "category": cat, "group": grp,
            "group_title": grp_title, "group_order": 10, "tab": tab,
            "tab_title": tab_title, "nav": nav, "nav_title": nav_title,
            "nav_order": nav_order, "default": False, "secret": False,
            "view_roles": view_roles, "edit_roles": edit_roles,
        }
    return {"items": items}

def prompts_catalog_payload():
    return {
        "families": [
            {"id": "summary", "title": "Саммаризация", "prompts": [
                {"block_id": "prompts.summary_l1_clusterizer_system_prompt",
                 "pg_key": "prompts.summary_l1_clusterizer_system_prompt",
                 "purpose": "Кластеризатор L1"},
                {"block_id": "prompts.summary_l2_writer_system_prompt",
                 "pg_key": "prompts.summary_l2_writer_system_prompt",
                 "purpose": "Писатель статьи L2"},
            ]},
            {"id": "writer", "title": "Речь", "prompts": [
                {"block_id": "prompts.writer_style_prompt",
                 "pg_key": "prompts.writer_style_prompt",
                 "purpose": "Стиль ответов"},
            ]},
        ],
    }

def oversight_processes_payload():
    return {
        "coverage": {"active": 1, "implemented": 2, "disabled": 0,
                      "not_run": 0, "not_instrumented": 0},
        "processes": [
            {"process_id": "summary.window", "widget_id": "summary",
             "status": "implemented", "purpose": "Плановая сводка переписки чата.",
             "owner_feature": "summary", "version": 2,
             "stages": ["collect", "build", "publish"],
             "stages_to_events": {"build": "SUMMARY_WINDOW_BUILD"},
             "event_names": ["SUMMARY_WINDOW_BUILD"],
             "trigger_kind": "schedule", "schedule": "21:00",
             "inputs": ["messages"], "outputs": ["summary_article"],
             "settings_ref": ["MCA_SUMMARY_ENABLED"]},
            {"process_id": "memory.lessons", "widget_id": "memory",
             "status": "implemented",
             "purpose": "Обновление уроков после проверенного опыта.",
             "owner_feature": "memory", "version": 1,
             "stages": ["collect", "validate"], "inputs": ["episodes"],
             "outputs": ["lessons"]},
        ],
    }

def oversight_runs_payload():
    now = int(time.time())
    return {
        "runs": [
            {"pipeline_run_id": "run-0001", "status": "succeeded",
             "pipeline_type": "summary", "pipeline_version": 2,
             "component": "summary.window", "updated_ts": now - 120,
             "started_ts": now - 300, "stages_ok": 3, "stages_failed": 0,
             "stalled": False, "chat_id": -1001987654321},
            {"pipeline_run_id": "run-0002", "status": "partial",
             "pipeline_type": "summary", "pipeline_version": 2,
             "component": "summary.window", "updated_ts": now - 900,
             "started_ts": now - 1200, "stages_ok": 2, "stages_failed": 1,
             "stalled": False, "chat_id": -1001987654321},
        ],
        "counts": {"succeeded": 1, "partial": 1},
        "next_cursor": None,
    }

def oversight_incidents_payload():
    now = int(time.time())
    return {
        "incidents": [
            {"incident_id": "inc-1", "severity": 2,
             "title": "Повторные ошибки провайдера", "count": 3,
             "first_ts": now - 3600, "last_ts": now - 300,
             "fingerprint": "provider_timeout:embeddings",
             "status": "active", "resolved": False, "acknowledged": False,
             "process_id": "memory.index", "stage": "build",
             "pipeline_type": "memory"},
        ],
        "cursor": now,
    }

def oversight_funnel_payload():
    return {
        "enabled": True,
        "episodes": {"total": 12, "success": 8, "failure": 2, "unknown": 2},
        "lessons": {"candidate": 3, "validated": 2, "active": 2,
                    "suspended": 0, "superseded": 1, "new_in_period": 1},
        "applications": {"total": 4, "unique_lessons": 2, "success": 2,
                         "failure": 1, "unknown": 1},
        "feedback": {"total": 5, "unique_episodes": 4},
        "notes": ["Выборка за период."],
    }

def factcheck_temporal_runs_payload():
    now = time.time()
    return {"runs": [
        {"run_id": 1, "chat_id": -1001987654321,
         "created_at": iso(now - 1800), "assessment_mode": "auto",
         "factual_verdict": "supported", "temporal_status": "current",
         "date_source": "published", "cache_hit": False,
         "fallback_used": False},
        {"run_id": 2, "chat_id": None, "created_at": iso(now - 5400),
         "assessment_mode": "manual", "factual_verdict": "unclear",
         "temporal_status": "stale", "date_source": "missing",
         "cache_hit": True, "fallback_used": True},
    ]}

def shop_admin_votes_payload():
    now = int(time.time())
    return {"available": True, "items": [
        {"vote_id": "v-1", "action_label": "Мут", "target_label": "Участник",
         "chat_title": "Тестовая", "initiator_label": "Preview",
         "outcome": "open", "duration_label": "1 час",
         "created_at": iso(now - 600), "closes_at": iso(now + 600),
         "remaining_seconds": 600, "votes_for": 2, "votes_against": 1,
         "financial_state": "stars_paid", "price_xtr": 10,
         "refund_state": "none", "conditions": ["без спама"],
         "proposal_text": "Ограничить участника на час.", "poll_link": None},
    ]}

def shop_admin_history_payload():
    return {"available": True, "items": shop_admin_votes_payload()["items"],
            "total": 1, "offset": 0, "limit": 20, "has_more": False,
            "note": ""}

def shop_admin_timers_payload():
    return {"available": True, "scope": "global", "chat_id": None,
            "inherited": False, "updated_at": iso(),
            "actions": [
                {"kind": "long", "action": "mute", "label": "Мут",
                 "ranges": [[3600, 3600], [None, 7200]],
                 "indefinite": 7200},
                {"kind": "one_shot", "action": "kick", "label": "Кик",
                 "vote_seconds": 3600},
            ]}

def shop_admin_menu_behavior_payload():
    return {"available": True, "scope": "global", "chat_id": None,
            "tier_wait_seconds": 30, "idle_ttl_seconds": 120}

def shop_admin_orders_payload():
    return {"orders": [
        {"order_id": "ord-1", "product_key": "moderation",
         "product_title": "Модерация", "created_at": iso(),
         "scope": "chat", "chat_id": -1001987654321,
         "status": "delivered", "status_tone": "ok",
         "financial_state": "paid", "amount_xtr": 10,
         "buyer_name": "Preview", "buyer_id": 5885953495},
    ]}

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
        "actions": [], "actions_note": "",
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

def cognitive_map_payload(headers, query=None):
    """R04-06 combined fixture: deterministic core/full map (no prod data).

    Supports detail=core/full strict prefix subset + load-more and optional
    live-like volume (fault cog_live_like=true: 800 full nodes / ~2400 edges,
    420 core nodes / <=900 internal edges) for production-like probing.
    Error/delay faults are honored via STATE["fault"].
    """
    with LOCK:
        flt = dict(STATE["fault"])
    chat_id = chat_id_from_headers(headers)
    by_chat = flt.get("cog_delay_by_chat") or {}
    key = "global" if chat_id is None else str(chat_id)
    delay = float(by_chat.get(key, flt.get("cog_delay_ms") or 0))
    if delay:
        time.sleep(delay / 1000.0)
    code = int(flt.get("cog_http") or 0)
    if code:
        return code, {"detail": "fixture cognitive map failure"}
    detail = ((query or {}).get("detail") or ["full"])[0]
    detail = "core" if detail == "core" else "full"
    live_like = bool(flt.get("cog_live_like"))
    mode = "global" if chat_id is None else "chat"
    marker = "GLOBAL" if chat_id is None else ("CHAT1" if chat_id == -1001987654321
                                             else ("CHAT2" if chat_id == -1001987654322 else str(chat_id)))
    kinds = ["paradigm", "belief", "fact", "entity", "observation"]
    titles = ["Интерфейс админки", "Краткость", "Часовой пояс", "Участники",
              "Релиз проверен", "Память диалога", "Магазин", "Модерация"]
    n_total = 800 if live_like else 48
    nodes = []
    for i in range(n_total):
        kind = kinds[i % len(kinds)]
        nid = "n%04d-%s" % (i, marker)
        title = titles[i % len(titles)] + " %02d" % (i + 1)
        nodes.append({
            "id": nid, "kind": kind, "scope": mode, "chat_id": chat_id,
            "title": title + " " + marker, "text": title, "status": "active",
            "metrics": {"importance": round(0.35 + (i % 7) * 0.08, 2)},
        })
    ids = [x["id"] for x in nodes]
    edges = []
    if live_like:
        for i in range(1, n_total):
            edges.append({
                "id": "ed%04d-%s" % (i, marker), "from": ids[i - 1], "to": ids[i],
                "relation": "supports" if i % 2 else "includes",
                "derived": i % 5 == 0, "chat_id": chat_id,
                "provenance": {"fact_id": i} if i % 3 else {},
            })
        i = 0
        while len(edges) < 2400:
            a = (i * 13) % n_total
            b = (a + 1 + (i % 29)) % n_total
            if a == b:
                b = (b + 1) % n_total
            edges.append({
                "id": "ex%04d-%s" % (i, marker), "from": ids[a], "to": ids[b],
                "relation": "about" if i % 2 else "supports",
                "derived": i % 7 == 0, "chat_id": chat_id,
                "provenance": {"fact_id": 1000 + i} if i % 4 else {},
            })
            i += 1
    else:
        for i in range(1, len(ids)):
            edges.append({
                "id": "ed%02d-%s" % (i, marker), "from": ids[i - 1], "to": ids[i],
                "relation": "supports" if i % 2 else "includes",
                "derived": i % 5 == 0, "chat_id": chat_id,
                "provenance": {"fact_id": i} if i % 3 else {},
            })
        for i in range(0, len(ids) - 8, 8):
            edges.append({
                "id": "ex%02d-%s" % (i, marker), "from": ids[i], "to": ids[i + 8],
                "relation": "about", "derived": False, "chat_id": chat_id,
                "provenance": {"fact_id": 100 + i},
            })
    zero = bool(flt.get("cog_zero_nodes")) or (
        bool(flt.get("cog_zero_full")) and detail == "full")
    if zero:
        nodes = []
        edges = []
        detail_meta = ({"mode": "core", "full_available": True}
                       if (flt.get("cog_zero_full") and detail == "core") else None)
    else:
        detail_meta = None
    totals_nodes = (128323 if live_like else len(nodes) + 120) if not zero else 120
    totals_edges = (111565 if live_like else len(edges) + 80) if not zero else 80

    def _by_kind(ns):
        out = {}
        for k in ["fact", "belief", "paradigm", "observation", "evolution_event", "entity"]:
            shown_n = sum(1 for n in ns if n.get("kind") == k)
            total = shown_n if not live_like else (shown_n * 3)
            out[k] = {"shown": shown_n, "total": total,
                      "truncated": total > shown_n}
        return out

    full_by_kind = _by_kind(nodes)
    full_payload = {
        "version": "cog-map/1", "generated_at": int(time.time()),
        "state": "empty" if zero else "partial",
        "scope": {"mode": mode, "chat_id": chat_id},
        "degraded": {"active": False, "not_loaded": []},
        "caps": {"nodes": len(nodes), "edges": len(edges), "per_class": 180, "entity_nodes": 180},
        "truncated": {"nodes": totals_nodes > len(nodes), "edges": totals_edges > len(edges),
                      "by_class": {"fact": True, "belief": True, "paradigm": True,
                                   "evolution": True, "entity": True}},
        "shown_of": {"nodes": len(nodes), "edges": len(edges),
                     "by_kind": full_by_kind,
                     "totals": {"nodes": totals_nodes, "edges": totals_edges}},
        "search": {"enabled": True},
        "communities": {"available": False, "reason": "not_computed"},
        "nodes": nodes, "edges": edges,
    }
    if detail == "core":
        if zero:
            core = dict(full_payload)
            core["detail"] = {"mode": "core",
                              "full_available": bool(flt.get("cog_zero_full"))}
            return 200, core
        keep_n = 420 if live_like else 24
        max_edges = 900 if live_like else 200
        kept_nodes = [dict(n) for n in nodes[:keep_n]]
        keep_ids = {n["id"] for n in kept_nodes}
        kept_edges = [copy.deepcopy(e) for e in edges
                      if e.get("from") in keep_ids and e.get("to") in keep_ids][:max_edges]
        core_by_kind = _by_kind(kept_nodes)
        core = dict(full_payload)
        core.update({
            "state": "partial",
            "caps": {"nodes": keep_n, "edges": max_edges, "per_class": 60,
                     "entity_nodes": 120},
            "by_kind": core_by_kind,
            "shown_of": {"nodes": len(kept_nodes), "edges": len(kept_edges),
                         "by_kind": core_by_kind,
                         "totals": {"nodes": totals_nodes, "edges": totals_edges}},
            "truncated": {"nodes": True, "edges": True,
                          "by_class": {"fact": True, "belief": True, "paradigm": True,
                                       "evolution": True, "entity": True}},
            "nodes": kept_nodes,
            "edges": kept_edges,
            "detail": {"mode": "core",
                       "full_available": len(kept_nodes) < len(nodes) or len(kept_edges) < len(edges)},
        })
        return 200, core
    return 200, full_payload

def api_get(path, query, headers):
    role = role_from_headers(headers)
    if path == "/api/memory/cognitive-map":
        return cognitive_map_payload(headers, query)
    if path == "/api/workers/budget":
        today = time.strftime("%Y-%m-%d", time.gmtime())
        flt = STATE["fault"]
        def _budget_val(key, default):
            v = flt.get(key)
            return default if v is None else v
        return 200, {
            "day": today, "timezone": "Europe/Moscow",
            "global": {
                "calls": {"used": _budget_val("budget_calls_used", 18),
                          "limit": _budget_val("budget_calls_limit", 100),
                          "unlimited": False},
                "tokens": {"used": _budget_val("budget_tokens_used", 24000),
                           "limit": _budget_val("budget_tokens_limit", 120000),
                           "unlimited": False},
            },
            "chats": {},
        }
    if path == "/api/memory/cognition/status":
        return 200, {
            "dream": {"budget": {"tokens_today": 8500, "tokens_limit": 40000}},
            "deep_sleep": {"last_run_at": iso(time.time() - 3600)},
            "generated_at": iso(),
        }
    if path == "/api/memory/initiative-vitality":
        vault_enabled = bool(STATE["fault"].get("vitality_quantum"))
        if not vault_enabled:
            return 200, {"quantum": {"enabled": False, "hours": 24,
                                     "mechanisms": {}}}
        mech = {
            "honesty": {"status_word_allowed": False, "headline": "нет данных"},
            "publications": {"published": 0, "silent": 0, "deferred": 0,
                             "deliveries": 0, "silence_by_cause": {}},
            "evaluations": {"schedule": 0, "event": 0},
            "last_draw": {"source": "pseudorandom"},
            "interval_histogram": [], "candidates": [], "chats": 0,
        }
        return 200, {"quantum": {
            "enabled": True, "hours": 24,
            "mechanisms": {"nostalgia": copy.deepcopy(mech),
                           "initiative": copy.deepcopy(mech)}}}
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
    if path == "/api/vision/state":
        return 200, {
            "requested": True, "effective_enabled": True,
            "reason": "", "capability": "vision",
            "recognition_verdict": "ok", "checked_at": iso(),
            "provider": "vision.example", "model": "vision-model-2026-12",
            "api_type": "openai_compatible", "chat_id": None,
            "queue": {"pending": 0},
        }
    if path == "/api/memory/embedding-change":
        return 200, {"pending": False, "state": "idle"}
    if path == "/api/memory/health":
        return 200, {
            "facts_ok": True, "facts_expired": 0, "facts_unconfirmed": 0,
            "facts_overdue": 0, "smart_messages_total": 1200,
            "beliefs_active": 4, "storage": {"db_size_mb": 128.4,
                                              "disk_free_bytes": 12 * 1024 ** 3},
        }
    if path == "/api/access/me":
        me = me_payload(headers)
        return 200, {"is_global_admin": me["is_global_admin"], "role_name": me["role_name"],
                     "permissions": me["permissions"]}
    if path == "/api/access/chats":
        return 200, CHATS
    if path == "/api/config":
        with LOCK:
            cd = float(STATE["fault"].get("config_delay_ms") or 0)
        if cd:
            time.sleep(cd / 1000.0)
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
        # global context accounting, lightweight random snapshot (heavy
        # field/uses diagnostics explicitly deferred; essential random data
        # real), other heavy sections null, cached llm cards.
        light_random = copy.deepcopy(full.get("random"))
        if isinstance(light_random, dict):
            rscope = (light_random.get("recent_draws_scope")
                      or (light_random.get("field") or {}).get("scope")
                      or "global")
            light_random["diagnostics_deferred"] = True
            light_random["field"] = {
                "ready": False, "state": "deferred", "deferred": True,
                "policy_version": (light_random.get("field") or {}).get(
                    "policy_version", "q07-field-v1"),
                "window_days": (light_random.get("field") or {}).get(
                    "window_days", 30),
                "generated_at": int(time.time()), "scope": rscope,
            }
            light_random["uses"] = {
                "enabled": None, "deferred": True, "events": [],
                "cursor": None, "scope": rscope,
            }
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
            "random": light_random,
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
            STATE["status_full_started_at"] = time.time()
            code = int(STATE["fault"].get("status_http") or 0)
            delay = float(STATE["fault"].get("status_delay_ms") or 0)
            if STATE["fault"].get("shared_db_blocked"):
                delay = max(delay, 30000.0)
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
    if path == "/api/oversight/processes":
        return 200, oversight_processes_payload()
    if path == "/api/oversight/runs":
        return 200, oversight_runs_payload()
    if path == "/api/oversight/incidents":
        return 200, oversight_incidents_payload()
    if path == "/api/oversight/incidents/changes":
        payload = oversight_incidents_payload()
        return 200, {"cursor": payload["cursor"], "changes": []}
    if path == "/api/oversight/experience/funnel":
        return 200, oversight_funnel_payload()
    if path == "/api/memory/lessons":
        return 200, memory_lessons_payload()
    if path == "/api/stories/summary":
        return 200, stories_summary_payload()
    if path == "/api/stories/feed":
        return 200, stories_feed_payload()
    if path == "/api/stories":
        return 200, stories_payload()
    if path == "/api/factcheck/temporal/runs":
        return 200, factcheck_temporal_runs_payload()
    if path == "/api/factcheck/temporal/aggregate":
        return 200, {"runs": 2, "note": "fixture aggregate"}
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
        return 200, shop_admin_orders_payload()
    if path.startswith("/api/shop/admin/orders/"):
        order_id = urllib.parse.unquote(path.rsplit("/", 1)[-1])
        return 200, {"order": shop_admin_orders_payload()["orders"][0]
                     if order_id else None}
    if path == "/api/shop/admin/task-scope":
        return 200, {"ok": True, "scope": {"kind": "chat" if chat_id_from_headers(headers) is not None else "global",
                                           "available": True},
                     "policy": {"global": {}, "chat_override": {}},
                     "catalog": {"tools": [], "tool_groups": [], "params": [],
                                 "param_groups": [], "modules": [], "module_areas": []}}
    if path == "/api/shop/admin/votes":
        return 200, shop_admin_votes_payload()
    if path == "/api/shop/admin/votes/history":
        return 200, shop_admin_history_payload()
    if path == "/api/shop/admin/menu-behavior":
        return 200, shop_admin_menu_behavior_payload()
    if path == "/api/shop/admin/vote-timers":
        return 200, shop_admin_timers_payload()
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
        return 200, prompts_catalog_payload()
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
        return 200, access_param_permissions_payload()
    if path == "/api/access/diagnostic_policy":
        return 200, {"items": []}
    if path == "/api/admins":
        return 200, {"admins": [{"telegram_id": 5885953495, "role_name": "admin"}], "global_admins": [5885953495]}
    if path == "/api/info":
        if STATE["fault"].get("long_help"):
            long_heading = ("11. Генерация изображений, мемов, обложек, "
                            "референсов и фактчека длинных сообщений")
            block = (
                "<blockquote><b><i>фактчек правда ли склад сгорел?</i></b></blockquote>"
                "<blockquote><b><i>фактчек поясни за цифры</i></b></blockquote>"
                "<p>Длинная строка без пробелов для проверки переноса: "
                "https://admin-bot.example.invalid/"
                + "very-long-unbroken-reference-token-" * 4 + "</p>"
                "<pre>adminbot --diagnose --very-long-command-flag="
                + "x" * 90 + "</pre>"
                "<table><thead><tr><th>Команда</th><th>Описание</th><th>Ограничения</th></tr></thead>"
                "<tbody><tr><td>бот, проверь факт</td>"
                "<td>Проверяет утверждение по источникам и показывает расхождения</td>"
                "<td>Нужна ссылка или цитата; длинное_значение_без_пробелов_" + "y" * 50 + "</td></tr>"
                "<tr><td>бот, что было в чате</td><td>Краткая сводка переписки</td>"
                "<td>Период и чат выбираются в контексте</td></tr></tbody></table>"
            )
            sections = []
            for i in range(1, 13):
                sections.append(
                    "<h1>" + long_heading + " — часть " + str(i) + "</h1>"
                    "<p>Справка описывает команды, настройки и поведение бота в чатах. "
                    "Текст намеренно длинный, чтобы страница была высокой и содержала "
                    "реалистичные абзацы, списки, примеры в blockquote, код и таблицу.</p>"
                    "<ul><li>Команда 1: проверка фактов и источников</li>"
                    "<li>Команда 2: работа с памятью, сводками и изображениями</li></ul>"
                    + block
                )
            long_html = "".join(sections)
            return 200, {"html": long_html, "updated_at": iso()}
        return 200, {"html": "<p>Adminbot — управление чатами.</p>", "updated_at": iso()}
    if path == "/api/info/guide":
        if STATE["fault"].get("long_help"):
            guide = (
                "# Возможности и разделы\n\n"
                "Длинный заголовок для оглавления: генерация изображений, мемов, "
                "обложек и работа с референсами\n\n"
                "Коротко о разделах и командах. `inline_code_without_spaces_"
                + "z" * 60 + "`\n\n"
                "- Команда 1: проверка фактов\n"
                "- Команда 2: память и сводки\n\n"
                "```\nadminbot --diagnose --very-long-command-flag=" + "q" * 90 + "\n```\n\n"
            ) + "\n\n".join(
                "## Раздел " + str(i) + ": длинное описание возможностей и ограничений\n\n"
                "Абзац с пояснением поведения, настроек и результата для пользователя. "
                "Ссылка: https://admin-bot.example.invalid/" + "guide-token-" * 6 + "\n\n"
                "- пункт списка с подробным описанием\n- второй пункт списка\n"
                for i in range(1, 9)
            )
            return 200, {"markdown": guide, "updated_at": iso()}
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
    if path in ("/api/llm/test", "/api/images/test", "/api/vision/test"):
        with LOCK:
            fail = bool(STATE["fault"].get("llm_test_fail"))
        if fail:
            return 200, {
                "ok": False, "error": "Провайдер вернул ошибку 503",
                "http_status": 503, "latency_ms": 1205,
                "state": {"requested": True, "effective_enabled": False,
                          "reason": "provider_unavailable", "capability": "vision",
                          "checked_at": iso(), "chat_id": None},
            }
        out = {"ok": True, "http_status": 200, "latency_ms": 142,
               "status_code": 200, "model": "deepseek-v4.1-flash"}
        if path == "/api/vision/test":
            out.update({"state": {"requested": True, "effective_enabled": True,
                                  "reason": "", "capability": "vision",
                                  "checked_at": iso(), "chat_id": None}})
            out["visible_reason"] = "Модель принимает изображения"
        return 200, out
    if path == "/api/model-routing/connections" and isinstance(body, dict):
        with LOCK:
            next_id = max([int(c.get("id") or 0)
                           for c in STATE["model_connections"]] + [0]) + 1
            conn = {
                "id": next_id,
                "name": str(body.get("name") or "Новое подключение"),
                "provider": "custom",
                "model": str(body.get("model") or ""),
                "base_url": str(body.get("base_url") or ""),
                "purpose": str(body.get("purpose") or "chat"),
                "has_key": bool(body.get("api_key")),
                "key_last4": str(body.get("api_key") or "")[-4:] if body.get("api_key") else "",
                "in_use_by": [],
            }
            STATE["model_connections"].append(conn)
            payload = model_routing_payload()
        return 200, payload
    if path == "/api/random/test" and isinstance(body, dict):
        provider = str(body.get("provider") or "anu")
        if provider == "lfdr":
            checked = int(time.time())
            info = {"checked_at": checked, "healthy": True, "blocker": None,
                    "stage": None, "reason": None, "latency_ms": 42,
                    "length": 1, "persisted": True, "deposited": False}
            with LOCK:
                STATE["r04_lfdr_check"] = info
                STATE["r04_lfdr_state"] = "active"
            return 200, {"provider": "lfdr", "healthy": True, "blocker": None,
                         "reason": "", "requires_key": False,
                         "deposited": False, "persisted": True,
                         "checked_at": checked, "latency_ms": 42,
                         "length": 1, "cooldown": False,
                         "retry_after_seconds": 0}
        return 200, {"healthy": False, "blocker": "provider_unconfigured",
                     "deposited": False, "persisted": False}
    if path == "/api/config" and isinstance(body, dict):
        with LOCK:
            save_fail = bool(STATE["fault"].get("model_save_error"))
        if save_fail:
            return 503, {"detail": "Не удалось сохранить настройки"}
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
                    if not isinstance(it, dict) or it.get("key") is None:
                        continue
                    key = str(it["key"])
                    if (it.get("mode") or "set") == "inherit":
                        STATE["global_values"].pop(key, None)
                    else:
                        STATE["global_values"][key] = it.get("value")
                STATE["updated_at"]["global"] = now
                STATE["revision"]["global"] = "rev-global-" + str(int(time.time() * 1000))
            keys = [it.get("key") for it in items if isinstance(it, dict)]
            removed = [it.get("key") for it in items if isinstance(it, dict)
                       and (it.get("mode") or "set") == "inherit"]
        out = {"updated": keys, "updated_at": now, "revalidated": False}
        if removed:
            out["inherit"] = removed
        return 200, out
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

def _fixture_asset_hash(fs_path: pathlib.Path, path_part: str) -> str:
    try:
        if path_part == "/static/app.css":
            text = fs_path.read_text(encoding="utf-8").replace(
                "__APP_VERSION__", VERSION)
            return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
        return hashlib.sha256(fs_path.read_bytes()).hexdigest()[:12]
    except OSError:
        return ""


def _fixture_fingerprint_html(text: str) -> str:
    """Mirror web.app._fingerprint_html for local rendered probes."""
    def repl(match):
        quote, url = match.group(1), match.group(2)
        path_part = url.split("?", 1)[0]
        if path_part.startswith("/web/"):
            fs = WEB / path_part[len("/web/"):]
        elif path_part.startswith("/static/"):
            fs = STATIC / path_part[len("/static/"):]
        else:
            return quote + url + quote
        digest = _fixture_asset_hash(fs, path_part)
        if digest:
            return f"{quote}{path_part}?v={VERSION}&h={digest}{quote}"
        return f"{quote}{path_part}?v={VERSION}{quote}"
    pattern = re.compile(
        r"""(["'])(/(?:web|static)/[^"'?]+)\?v=__APP_VERSION__\1""")
    return pattern.sub(repl, text)


class Handler(BaseHTTPRequestHandler):
    server_version = "ReviewerFixture/1.0"

    def log_message(self, fmt, *args):
        if os.environ.get("FIXTURE_VERBOSE"):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, code, payload, ctype, extra=None, head=False, ranges=None,
              cache_control="no-store"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", cache_control)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("X-R375-Fixture-Trap", TRAP)
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-eval'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "font-src 'self'; connect-src 'self'; "
            "frame-ancestors https://web.telegram.org https://*.telegram.org; "
            "base-uri 'self'; object-src 'none'; form-action 'self'")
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

    def _file(self, fs_path, head=False, query=None, path_part=None):
        try:
            raw = fs_path.read_bytes()
        except OSError:
            self._send(404, b"not found", "text/plain; charset=utf-8", head=head)
            return
        suffix = fs_path.suffix.lower()
        ctype = TEXT_TYPES.get(suffix, "application/octet-stream")
        data = raw
        query = query or {}
        pp = path_part or ("/static/" + fs_path.name)
        cache_control = "no-cache, no-store, must-revalidate"
        if suffix in (".html", ".htm"):
            text = _fixture_fingerprint_html(data.decode("utf-8"))
            text = text.replace("__APP_VERSION__", VERSION)
            text = text.replace("<head>", '<head>\n  <script src="/__fixture/boot.js"></script>', 1)
            data = text.encode("utf-8")
            cache_control = "no-cache, no-store, must-revalidate"
        elif pp == "/static/app.css":
            data = raw.decode("utf-8").replace(
                "__APP_VERSION__", VERSION).encode("utf-8")
        if suffix in (".js", ".css"):
            supplied = (query.get("h") or [""])[0]
            expected = _fixture_asset_hash(fs_path, pp)
            if supplied and expected and supplied == expected:
                cache_control = "public, max-age=31536000, immutable"
            else:
                cache_control = "no-cache, no-store, must-revalidate"
        rng = self.headers.get("Range")
        if rng and not head:
            m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
            if m:
                total = len(data)
                start = int(m.group(1) or 0)
                end = int(m.group(2)) if m.group(2) else total - 1
                if start <= end < total:
                    self._send(206, data, ctype, head=head,
                               ranges=(start, end), cache_control=cache_control)
                    return
        self._send(200, data, ctype, head=head, cache_control=cache_control)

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
                    "vis_log": STATE["vis_log"][-100:],
                    "trap": TRAP,
                    "status_full_started_at": STATE.get("status_full_started_at", 0.0),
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
        if path == "/__trap":
            self._json(200, {"trap": TRAP, "version": VERSION}, head=head)
            return
        if path == "/" or path == "/web" or path == "/web/":
            self._file(WEB / "index.html", head=head, query=query,
                       path_part="/web/index.html")
            return
        if path.startswith("/web/"):
            rel = posixpath.normpath(path[len("/web/"):])
            self._file(WEB / rel, head=head, query=query, path_part=path)
            return
        if path.startswith("/static/"):
            rel = posixpath.normpath(path[len("/static/"):])
            if "vendor/vis-network/vis-network.min.js" in rel:
                with LOCK:
                    started = float(STATE.get("status_full_started_at") or 0)
                    delay_ms = float(STATE["fault"].get("vis_delay_after_status_ms") or 0)
                    vcode = int(STATE["fault"].get("vis_http") or 0)
                    STATE["vis_log"].append({
                        "query": parsed.query, "ts": iso(),
                        "status_already_started": bool(started),
                        "delay_ms": delay_ms,
                    })
                if delay_ms and started:
                    wait = delay_ms / 1000.0 - (time.time() - started)
                    if wait > 0:
                        time.sleep(wait)
                if vcode:
                    self._send(vcode, b"fixture vis-network error",
                               "text/plain; charset=utf-8", head=head)
                    return
            flt = STATE["fault"]
            if "prisma-atlas.png" in rel:
                d = int(flt.get("brain_atlas_delay_ms") or 0)
                if d: time.sleep(d / 1000.0)
                hcode = int(flt.get("brain_atlas_http") or 0)
                if hcode:
                    self._send(hcode, b"fixture brain atlas error", "text/plain; charset=utf-8", head=head)
                    return
            if "prisma-static.png" in rel:
                hcode = int(flt.get("brain_static_http") or 0)
                if hcode:
                    self._send(hcode, b"fixture brain poster error", "text/plain; charset=utf-8", head=head)
                    return
            self._file(STATIC / rel, head=head, query=query, path_part=path)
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
                if STATE["fault"].get("model_save_error"):
                    self._json(503, {"detail": "Не удалось сохранить настройки"},
                               head=head)
                    return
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
        if path.startswith("/api/model-routing/connections/"):
            conn_id = urllib.parse.unquote(path.rsplit("/", 1)[-1])
            record_request("PUT", path, self.headers, body)
            with LOCK:
                if STATE["fault"].get("model_save_error"):
                    self._json(503, {"detail": "Не удалось сохранить подключение"},
                               head=head)
                    return
                conn = next((c for c in STATE["model_connections"]
                             if str(c["id"]) == conn_id), None)
                if conn is not None and isinstance(body, dict):
                    if body.get("name") is not None:
                        conn["name"] = str(body.get("name") or "")
                    if body.get("model") is not None:
                        conn["model"] = str(body.get("model") or "")
                    if body.get("base_url") is not None:
                        conn["base_url"] = str(body.get("base_url") or "")
                    if body.get("purpose") is not None:
                        conn["purpose"] = str(body.get("purpose") or "chat")
                    if body.get("api_key"):
                        conn["has_key"] = True
                        conn["key_last4"] = str(body.get("api_key"))[-4:]
                payload = model_routing_payload()
            self._json(200, payload, head=head)
            return
        if path == "/api/model-routing/roles/service":
            record_request("PUT", path, self.headers, body)
            self._json(200, model_routing_payload(), head=head)
            return
        if path.startswith("/api/"):
            record_request("PUT", path, self.headers, body)
            self._json(200, {"ok": True}, head=head)
            return
        self._send(404, b"not found", "text/plain; charset=utf-8", head=head)

    def do_DELETE(self):
        parsed = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(parsed.path)
        if path.startswith("/api/model-routing/connections/"):
            conn_id = urllib.parse.unquote(path.rsplit("/", 1)[-1])
            record_request("DELETE", path, self.headers, None)
            with LOCK:
                STATE["model_connections"] = [
                    c for c in STATE["model_connections"]
                    if str(c.get("id")) != conn_id]
                payload = model_routing_payload()
            self._json(200, payload)
            return
        if path.startswith("/api/"):
            record_request("DELETE", path, self.headers, None)
            self._json(200, {"ok": True})
            return
        self._send(404, b"not found", "text/plain; charset=utf-8")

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
                    for k in ("status_problem", "status_stale", "status_no_generated_at",
                              "server_missing", "long_rows", "long_help", "cog_live_like",
                              "shared_db_blocked", "vitality_quantum",
                              "field_unavailable", "cog_zero_nodes",
                              "cog_zero_full", "llm_test_fail",
                              "model_save_error", "route_conflict", "status_http_once"):
                        if k in body:
                            if k == "model_save_error":
                                STATE["fault"][k] = str(body[k] or "")
                            else:
                                STATE["fault"][k] = bool(body[k])
                    for k in ("status_http", "status_age_s", "summary_http",
                              "summary_delay_ms", "status_delay_ms",
                              "cog_http", "cog_delay_ms", "config_delay_ms",
                              "vis_delay_after_status_ms", "vis_http"):
                        if k in body:
                            STATE["fault"][k] = int(body[k] or 0)
                    if "status_http_once" in body:
                        STATE["fault"]["status_http_once"] = bool(body["status_http_once"])
                    if "status_bot_state" in body:
                        STATE["fault"]["status_bot_state"] = str(body.get("status_bot_state") or "")
                    for k in ("server_cpu_percent", "server_mem_percent", "server_disk_percent"):
                        if k in body:
                            STATE["fault"][k] = float(body[k])
                    for k in ("brain_atlas_delay_ms", "brain_atlas_http", "brain_static_http"):
                        if k in body:
                            STATE["fault"][k] = int(body[k] or 0)
                    if "key_samples_count" in body:
                        STATE["fault"]["key_samples_count"] = int(body["key_samples_count"] or 24)
                    if "key_fail_indices" in body:
                        STATE["fault"]["key_fail_indices"] = list(body["key_fail_indices"] or [])
                    if "key_gap_indices" in body:
                        STATE["fault"]["key_gap_indices"] = list(body["key_gap_indices"] or [])
                    if "cog_delay_by_chat" in body:
                        value = body["cog_delay_by_chat"]
                        STATE["fault"]["cog_delay_by_chat"] = (
                            {str(k): float(v or 0) for k, v in value.items()}
                            if isinstance(value, dict) else {})
                    if "admin_overview_delay_ms" in body:
                        STATE["admin_overview_delay_ms"] = int(body["admin_overview_delay_ms"] or 0)
                    for k in ("budget_calls_used", "budget_calls_limit",
                              "budget_tokens_used", "budget_tokens_limit"):
                        if k in body:
                            STATE["fault"][k] = (
                                None if body[k] is None else int(body[k]))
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
    ap.add_argument("--root", default=None,
                    help="optional checkout root serving its web/ with this fixture")
    args = ap.parse_args()
    if args.root:
        global ROOT, WEB, STATIC
        ROOT = Path(args.root).resolve()
        WEB = ROOT / "web"
        STATIC = WEB / "static"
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
