# Фактчек, поиск, веб, видео и голос

## Factcheck

Оркестрация — `services/factcheck_orchestrator.py`; вспомогательные стадии:
`factcheck_suitability.py` (стоит ли проверять + разрешение контекстного утверждения),
`factcheck_planner.py` (план проверки, структурные evidence), `factcheck_context.py`
(широкий контекст чата), `factcheck_attribution.py` (кто это сказал),
`factcheck_renderer.py` (детерминированный Telegram-рендер), `factcheck_service.py` (общий
сервис), `temporal_factcheck.py` (даты/временные утверждения), `grounding_validator.py`
(проверка опоры на evidence).

Контракт:
* вердикт опирается на найденные источники; недостаток доказательств — честный
  `unknown`/`недостаточно данных`, а не догадка;
* цитаты/числа/даты проверяются; выдуманная цитата — fail-closed;
* публикация отделена от проверки: чистый текст без служебных маркеров, rich→plain fallback;
* лимиты/квоты — только с основанием (§0); ошибки провайдера не маскируются под вердикт.

## Поиск

`services/search_service.py` — пайплайн; `search_aggregator.py` — каскад провайдеров
(Tavily → Exa → DuckDuckGo) с честным источником и деградацией; `search_prompts.py` — канон.
`services/smartmodule_urls.py` — извлечение/классификация URL; `web_content_extractor.py`
читает страницу; `safe_fetch.py` — безопасный fetch (таймауты, редиректы, cookies).

## Веб и YouTube

* `handlers/web.py` + `web_summarizer_service.py`, `web_prompts.py`,
  `web_content_extractor.py` — пересказ страницы.
* `handlers/youtube.py` + `youtube_summarizer_service.py`, `youtube_transcript_engine.py`,
  `video_cascade_client.py`, `youtube_prompts.py` — YouTube/видео: мультимодальный просмотр,
  затем субтитры/аудио как честный fallback. «Не вижу видео» не выдаётся за пересказ.
* `services/native_media.py`, `media_marker.py`, `media_share.py`, `media_send.py`,
  `media_group_buffer.py`, `media_integrity.py` — нативные медиа, альбомы, публикация
  временных медиа для мультимодалки, целостность ФС↔БД.

## Скачивание видео

`handlers/video_download.py` + `tools/video_downloader.py` + `services/media_download.py`,
`progress_reporter.py`, `media_execution.py`. Путь: прямой URL/платформа → yt-dlp/Cobalt
(локальный Bot API для Telegram-файлов) → проверка результата → отправка. Меню качества —
формальный callback (`tdq:`); явное качество пользователя приоритетно. Сообщение об успехе
отправляется только после фактической доставки файла.

## Голос и видео-транскрипция

`handlers/voice_transcription.py`, `SmartModule/service.py` (контроллер-Стратегия),
`SmartModule/transcriber/*` (Groq whisper-large-v3, OpenRouter), `media_common.py`.
Аудио готовится `audio_prep.py`; провайдер выбирается по настройкам/доступности; ошибки
возвращаются честно, без выдуманного текста.

## Общие правила

* Внешние вызовы — `external_log.py` (R17-safe), таймауты/повторы — `AGENTS.md` §4.
* Формальные форматы (URL, callback, размер файла, MIME) проверяются кодом; смысл запроса —
  LLM. Не добавлять «фразу → инструмент» списки.
* Медиа-артефакты и временные файлы имеют владельца и условие удаления
  (`docs/runbook-disk-retention.md`); `media/` не чистится автоматически.

Тесты: `tests/test_factcheck_*`, `test_search_*`, `test_web_*`, `test_youtube_*`,
`test_video_*`, `test_voice_*`, `test_media_*`. См. `plans/ARCHITECTURE.md` §8.
