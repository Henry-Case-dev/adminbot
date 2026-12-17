# Проверка кандидата `f993635de260c4cc5973ba60d95f6b68351e6320`

## Детерминированные тесты

- Локально: `pytest -q tests/test_identity_media_incident_364.py` → **30 passed**.
- Локально (расширенный набор identity/social/media/download):
  `pytest -q tests/test_identity_media_incident_364.py tests/test_evol_social_frame.py tests/test_direct_chat_addressee_social_362.py tests/test_p0t_reply_target.py tests/test_shop_universal_agency_01_followup.py tests/test_shop_universal_media_events_01.py tests/test_shop_media_events_review_fixes.py tests/test_video_download.py tests/test_download_round1016.py tests/test_native_media_tools_round1024.py` → **373 passed**.
- Дополнительный локальный прогон с `tests/test_tool_calling_round1015.py` и `tests/test_tool_download_quality_round1017.py`: **405 passed, 3 failed**. Падения не связаны с изменением и относятся к локальной среде/базовым путям: два callback-теста `vd.cb_tool_quality` получают отключённый модуль скачивания (`media_download.module_enabled` false в локальной среде), один `test_identical_repeat_stops_by_no_progress` в `tool_loop` (код `tool_loop` не менялся).
- На VPS (production venv, копия кандидата): `pytest -q tests/test_identity_media_incident_364.py tests/test_video_download.py` → **132 passed**.

Покрыто новыми/обновлёнными регрессиями:
- source grounding: `media_fetch+send_media` без внешних признаков не делает ход внешним; reply/current `.bin`-изображение доставляется как photo; внешний план с `web_search`/`open_world` по-прежнему блокирует историю; полный DirectChatService natural turn с reply-фото сохраняет `external_media_required=False`;
- legacy `download_media` / `_download_now` / `media_send.send_media` / `VideoDownloader.download_direct`: HTML/JSON/XML/text/битые байты для `.mp4`/`.gif` отклоняются без отправки документом и без ложного success; валидные MP4/GIF/PDF доставляются по фактическому типу; XML-заглушка отклоняется;
- существующие identity/reply-target/медиа-инциденты 364 остаются зелёными.

## Live-приёмка (реальная модель, населённый симулятор)

- Сценарии 13–23 на кандидате `f993635de` (VPS production venv + production env, временная SQLite, production не изменялся): **11/11 PASS, 50/50 проверок**, модель `nano-gpt.com / deepseek/deepseek-v4.1-flash-1017-uncensored`; полный отчёт — `results.json`, сводка — `README.md`.
- Планы L1 сценариев 17–20 теперь сохранены в `results.json` (`plans` не пусты); сценарии 21–22 повторно подтверждают внешний поиск без подстановки истории и намеренную переотправку истории с `origin=chat_history`; сценарий 23 — привязку к текущему сообщению 1421 (не stale 1419).
- Production DB, Telegram и внешние платные сервисы не изменялись; deploy не выполнялся. Browser Use — отдельное расширение в очереди, не реализовано в этом изменении.
