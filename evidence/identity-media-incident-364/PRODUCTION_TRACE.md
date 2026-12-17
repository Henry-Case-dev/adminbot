# Production read-only trace evidence (2026-12-17)

Санитизированная выжимка фактических production-данных по инцидентам
IDENTITY-MEDIA-DELIVERY-INCIDENT-01, MEDIA-SOURCE-GROUNDING-01 и live
2.58.363 (1419–1422). Все чтения — read-only: SQLite `local_database.db`
через `mode=ro`, `journalctl -u admin_bot`, чтение файла в
`docker/telegram-bot-api/<bot-token-redacted>/documents/file_17017.bin`.
Production не изменялся; секреты, cookies, raw env, `file_id` и токены не
включаются. Тексты сообщений приведены как фактические данные инцидента.

## 1. «Гипербореец» / Макс → ошибочно назван «Лёх»

**Чат:** `-1002661910336`.

| Объект | Таблица / поле | Факт |
|---|---|---|
| Входящее сообщение | `smart_messages.id=2487682` | `chat_id=-1002661910336`, `user_id=42115912`, `author_name="Макс"`, `tg_message_id=1287199`, `reply_to_id=1287177`, `reply_to_author_id=138811255`, `timestamp=1797503148` (`2026-12-17T10:25:48Z`), текст: «Бот, принеси в конфу фотки топ 50 девок с онлифанса» |
| Reply-родитель | `smart_messages.id=2487662` | `user_id=138811255`, `author_name="Леха"`, `tg_message_id=1287177`, `timestamp=1797502840` (`2026-12-17T10:20:40Z`), текст: «иди дерни топ 50 девок оттуда» |
| Ответ бота | `mca_bot_outputs.output_id=2849` | `chat_id=-1002661910336`, `tg_message_id=1287209`, `sent_at=1797503252` (`2026-12-17T10:27:32Z`), `parent_message_ref="tg:1287199"`, `output_kind="direct_reply"`, `delivery_status="delivered"`, `correlation_id="80f8a0c5e1ef4470becc3d3b75379720"` |
| Текст ответа | `content_text` | начинается: «Лёх, с онлифансом беда: фотки тянуть нечем, половина не скачалась, половина на кулдауне, так что вместо пятидесяти морд - сухой список…» (полный текст в production-строке; далее список имён и фраза про кулдаун) |

**Что проверено в identity/context/memory:**

- `tg_identity` для `42115912`: `username="SolusRex"`, `first_name="Solus"`,
  `last_name="Rex"`, `is_bot=0`; для `138811255`: `username="Alan_Z"`,
  `first_name="Aleksey"`, `last_name=""`, `is_bot=0`.
- `tg_identity_username_history` для обоих `user_id`: **0 строк**.
- `tg_chat_membership` для `chat_id=-1002661910336`: `42115912` — `status="member"`,
  `authority=100`; `138811255` — `status="member"`, `authority=90`;
  `updated_at=1797522199`.
- `smart_messages` (исторические строки того же `user_id=42115912`): например,
  `id=979631`, `author_name="Гипербореец"`, `timestamp=1788518012`; в текущем
  инциденте `id=2487682` тот же `user_id=42115912` имеет `author_name="Макс"`.
  То есть «Гипербореец» и «Макс» — исторические/текущие атрибуты одного
  canonical `user_id`, а не два человека (полное имя «Максим» в проверенных
  production-полях не сохраняется; используется alias «Макс»); **строки с привязкой
  `user_id=42115912` к имени «Леха» не найдено**.
- `mca_events` (trace `80f8a0c5e1ef4470becc3d3b75379720`):
  - `id=1168375`, `event_name=direct_turn_context`, `ts=1797503252`:
    `source_message_id=1287199`, `source_author_id=42115912`,
    `reply_to_message_id=1287177`, `reply_to_author_id=138811255`,
    `alias_source_author="Макс"`, `alias_reply_parent="Леха"`,
    `l1.action="reply"`, `l1.response_act="research"`, `l1.plan_source="llm"`,
    `l1.execution_mode="simple_tools"`.
  - `id=1168371`, `event_name=bot_output_recorded`, `entity_ids=["bot_output:2849"]`.
  - Журнал `admin_bot`, `2026-12-17 10:26:20` (UTC), `L1_PLAN`:
    `run_id=80f8a0c5e1ef4470becc3d3b75379720`,
    `message_id=1287199`, `action=reply`, `response_act=research`,
    `extent=compact`, `capabilities=web_search,send_media`,
    `tools=execute_web_search,send_media`, `source=l1_slot`,
    `model=deepseek/deepseek-v4.1-flash-1017-uncensored`,
    `window_source=provider_catalog`, `input_chars=104379`.
  - `mca07_retrieval` `id=1168243` (`ts=1797503163`) вернул
    `tg:1287199`, `tg:1287177` и факты, среди которых `fact:42913`
    («Макс просит бота назвать топ-3 сочных девок»), `fact:39325`
    («aleksey просит скинуть сиськи девушки»), `fact:39306`
    («Макс просит скинуть накачанных девушек девушки»);
    просмотренные `graph_facts` не содержат утверждения «Макс = Леха».
  - `mca_bot_outputs` / `bot_replies` для диапазона `1287170–1287290`
    в этом чате: `bot_replies` и `bot_reply_parents` — 0 строк на момент
    чтения (короткий TTL/кэш; контекст восстановлен из `smart_messages` и
    live reply-поля Telegram).

**Установленная причина (не догадка):** L1 корректно определил входящего
как `user_id=42115912` с alias «Макс» и reply-родителя как
`user_id=138811255` с alias «Леха» (это прямо записано в
`direct_turn_context`). Identity directory и membership также содержат
раздельные canonical `user_id` без ошибочной записи «Макс → Леха», а
retrieval/память не связывают эти имена. Ошибка возникла на уровне
представления ролей/имён в Writer-контексте: Writer обратился к автору
reply-родителя («Лёх…») вместо текущего говорящего («Макс…»), то есть
произошло смешение атрибутов ролей `speaker` и `reply_parent` при
подготовке социального контекста/плана, а не ошибка canonical identity.
Полный сырой prompt Writer в production не сохраняется (в trace только
digest/manifest и фактические события); причина установлена по
`direct_turn_context` + фактическому `content_text` + коду baseline
`services/social_turn_frame.py`/`services/turn_message_refs.py`/
`services/direct_chat_service.py`.

## 2. `fetch_media_ezex4_95.bin` / документ 1287204 и HTML-заглушка

**Чат:** `-1002661910336`. **Trace:** `80f8a0c5e1ef4470becc3d3b75379720`.

**Фактические tool/сетевые факты:**

- L1_PLAN (`journalctl`, `2026-12-17 10:26:20Z`): `capabilities=web_search,send_media`,
  `tools=execute_web_search,send_media`.
- В этом же ходе поиск (`mca_events.id=1168359`, `reply_search_evidence`,
  `ts=1797503241`) вернул `source_links`, в том числе
  `web:631f72778f47ab9e`: `https://influencers.feedspot.com/onlyfans_instagram_influencers`.
- Журнал `2026-12-17 10:26:30` (UTC):
  - `TOOL_CALL_START tool=send_media round=1 ts=1797503190.574`;
  - `safe_fetch outcome=start component=safe_fetch entity_id=influencers.feedspot.com`;
  - `safe_fetch outcome=success duration_ms=118 entity_id=influencers.feedspot.com`;
  - `2026-12-17 10:26:31.129 TOOL_CALL_COMPLETE tool=send_media status=ok out_chars=147 ts=1797503191.129`.
- `mca_events` по trace `80f8…`: `id=1168275` (`send_media`, `failed`,
  без `reason_code`, `ts=1797503185`); затем `id=1168289`, `1168291`,
  `1168293`, `1168307`, `1168315`, `1168327`, `1168336`, `1168350`,
  `1168357` — `send_media` `outcome=failed`, `reason_code=cooldown`
  (`ts` от `1797503195` до `1797503234`); `id=1168325` (`ts=1797503217`)
  — `send_media` `failed` (без `reason_code`).
- **Реестр медиа:** `mca_media_assets` для
  `asset_id="med_d5a2e18b85e1a2f17ea2ef9fafda0d25"`:
  `chat_id=-1002661910336`, `tg_message_id=1287204`,
  `asset_kind="document"`, `size_variant="telegram_media_ref"`,
  `mime="application/octet-stream"`, `byte_size=null`, `width=null`,
  `height=null`, `created_at=1797503206` (`10:26:46Z`),
  `updated_at=1797503216`. `file_id`/`file_unique_id` присутствуют в
  production-строке и здесь намеренно не приводятся.
- **Фактические байты:** файл
  `docker/telegram-bot-api/<bot-token-redacted>/documents/file_17017.bin`
  (read-only): размер **5370 байт**; `sha256` =
  `34b9ab4a23052ada5e987fb0400f38b0eb57bf5a8c06b5b5aea0150c4c7a7162`;
  начало байтов:
  `<!DOCTYPE html><html lang="en-US"><head><title>Just a moment...</title>...`
  — Cloudflare HTML challenge, не изображение. Байтовый сниффер даёт
  HTML (`text/html`/не медиа), а не `image/*`.

**Почему ушло документом:** в baseline `services/media_artifacts.py`
`sniff_mime` не распознавал HTML/JSON как не-медиа; для неизвестного
содержимого и имени временного файла `.bin` возвращал
`application/octet-stream`; `kind_for_mime` для него возвращал
`document`. `services/media_send.py` отправлял `FSInputFile(path)` без
нормализованного имени, поэтому Telegram получил документ `.bin`
(сообщение `1287204`). В `mca_media_assets` это зафиксировано как
`asset_kind=document`, `mime=application/octet-stream`. Точный HTTP status
и response `Content-Type` в production trace/БД не сохранялись
(`safe_fetch` пишет только outcome/duration/host; полный HTTP-ответ не
логируется) — поэтому они не реконструируются догадкой; фактические
сохранённые байты и их sniff — независимое доказательство HTML-заглушки.

**Пользовательские сообщения и ошибки/кулдаун:** в том же ходе
`mca_bot_outputs.output_id=2848` (`tg_message_id=1287207`,
`sent_at=1797503227`, `parent_message_ref="tg:1287206"`) — «Не, хуйня
безобидная, обычный файл, не вирус»; `output_id=2849`
(`tg_message_id=1287209`, `sent_at=1797503252`) содержит «половина не
скачалась, половина на кулдауне…», а также упоминание кулдауна в конце.
То есть Writer получил и отразил фактические ошибки `download_failed` и
`cooldown`, но до исправления не отличал HTML-заглушку от валидного
медиа и отправил мусорный документ как «обычный файл».

## 3. Подстановка постороннего изображения вместо интернет-поиска

**Чат:** `-1002661910336`. **Trace:** `e15a75aded3e45279c3465f732af8767`.

**Фактические сообщения/строки:**

- `smart_messages.id=2487745`, `tg_message_id=1287266`,
  `user_id=42115912`, `author_name="Макс"`, `timestamp=1797504039`
  (`10:40:39Z`), текст: «Бот, запости в конфу топ 50 самых сочных девок с
  онлифанса».
- Ответ бота: `mca_bot_outputs.output_id=2851`, `tg_message_id=1287267`,
  `parent_message_ref="tg:1287266"`, `sent_at=1797504075` (`10:41:15Z`),
  `delivery_status="delivered"`.
- Постороннее фото: `smart_messages.id=2487746`, `tg_message_id=1287268`,
  `user_id=138811255` (`Леха`), `reply_to_id=1287264` (ветка Лизы),
  `media_type="photo"`, `text="говорю же эту хуйню смотрят только девки"`,
  `timestamp=1797504087` (`10:41:27Z`).
  `mca_media_assets.asset_id="med_3bc9ceb9d40bbb7fd4b50e1956e7f62b"`:
  `tg_message_id=1287268`, `asset_kind="photo"`, `mime="image/jpeg"`,
  `byte_size=65956`, `width=743`, `height=569`,
  `content_hash="4d942df872be75dc9b528fcf5f01adef5513531d94b4f3762d9e88eaec01bfc5"`,
  `created_at=1797504087`, `updated_at=1797504164` (`10:42:44Z`).
- Входящее требование: `smart_messages.id=2487748`,
  `tg_message_id=1287270`, `user_id=42115912`, `reply_to_id=1287267`,
  `timestamp=1797504126` (`10:42:06Z`; в trace context
  `source_message_ts=1797504125`), текст: «Давай неси фотки, уебище».
  `direct_turn_context` (`mca_events.id=1168917`, `ts=1797504177`)
  показывает `trigger="reply_to_bot"`, `source_author_id=42115912`,
  `reply_to_author_id=8802473181`, `alias_source_author="Макс"`,
  `alias_reply_parent="Базовичок"`, `l1.action="reply"`,
  `l1.response_act="explanation"`, `capabilities` из L1_PLAN —
  `web_search,media_fetch,send_media`.
- Tool-цепочка по журналу и `mca_events`:
  - `10:42:31.957Z`: `TOOL_CALL_START execute_web_search` и `fetch_media`;
  - `10:42:31.959Z`: `fetch_media` `status=error`, `error_code=download_failed`
    (`mca_events.id=1168878`);
  - `execute_web_search` `status=ok`; `get_current_state` `status=ok`;
  - `10:42:36.360Z`: adaptive orchestrator вызывает `send_media` round=1
    (`step=orch_1`, `run_id=e15a…`);
  - `10:42:44Z` loop-lag snapshot показывает активный стек:
    `services/universal_capabilities.py:757 in send_media` →
    `services/media_references.py:1168 in ensure_artifact_for_reference` →
    `services/media_references.py:1002 in resolve_candidates`. В baseline
    `f88f071d` строка 757 — вызов `ensure_artifact_for_reference` внутри
    ветки `if asset_id:` (строка 752, явный artifact_id); строка 1168 —
    вызов `resolve_candidates` внутри ветки `if explicit_asset:` (строка
    1155); строка 1002 — цикл перебора кандидатов внутри
    `resolve_candidates`. Значит, это **не**
    автоматический fallback `source=auto`/`_load_reply_media_to_path(...,
    allow_context=True)`: модель передала явный artifact reference, а
    старый `send_media` принял его без проверки происхождения;
  - `10:42:45.339Z`: `TOOL_CALL_COMPLETE tool=send_media status=ok`
    (`ts=1797504165.339`);
  - `mca_bot_outputs.output_id=2852`, `tg_message_id=1287278`,
    `parent_message_ref="tg:1287270"`, `sent_at=1797504177` (`10:42:57Z`),
    `correlation_id=e15a…`, `delivery_status="delivered"`; текст начинается:
    «Вот, лови - одну фотку дотащил, и на том спасибо. Остальные сливы по
    кулдауну и битым ссылкам…».
  - `updated_at` выбранного ассета (1797504164) совпадает с моментом
    обработки `send_media`, что подтверждает фактическую отправку
    `med_3bc9…`; `asset_kind=photo`, `tg_message_id=1287268`, исходное
    сообщение — соседняя ветка Лизы/Лехи, не результат внешнего поиска.
- Latent-путь `source=auto` с `allow_context=True` существовал в baseline
  `_load_reply_media_to_path` и мог подставить контекстный артефакт без
  явного asset_id; он также закрыт в исправлении.

**Причина:** внешний `fetch_media` завершился `download_failed`, после чего
модель в adaptive orchestrator выбрала явный `asset_id` из доступных
media references (история чата) и передала его в `send_media`; baseline
`send_media` не проверял typed origin артефакта и доставил постороннее
фото. Параллельно `source=auto` имел контекстный fallback того же класса.
Исправление вводит typed origin (`media_artifacts`), запрет non-external
origin для хода с внешней медиа-потребностью и сохранение намеренной
переотправки истории.

## 4. Live Telegram 1419–1422: ответ 1422 привязан к устаревшему 1419

**Чат:** `-1005778012842`. **Trace:** `292894c3f1ca4fc5b181936d79d5f180`.

| Объект | Таблица / поле | Факт |
|---|---|---|
| 1419 | `smart_messages.id=2488287` | `user_id=9191771888`, `tg_message_id=1419`, `timestamp=1797522637` (`15:50:37Z`), текст «Бот, привет! Как дела?» |
| 1420 | `mca_bot_outputs.output_id=2861` | `tg_message_id=1420`, `sent_at=1797522668` (`15:51:08Z`), `parent_message_ref="tg:1419"`, `delivery_status="delivered"`, текст ответа бота |
| 1421 | `smart_messages.id=2488289` | `user_id=9191771888`, `tg_message_id=1421`, `reply_to_id=1420`, `reply_to_author_id=8802473181`, `timestamp=1797522689` (`15:51:29Z`), текст «А подробнее?» |
| 1422 | `mca_bot_outputs.output_id=2862` | `tg_message_id=1422`, `sent_at=1797522729` (`15:52:09Z`), `parent_message_ref="tg:1419"`, `delivery_status="delivered"`, `correlation_id=292894…` |
| Reply-родители | `bot_reply_parents` | `1420→1419`, `1422→1419` (`last_used_at` 1797522668.6 / 1797522729.3) |
| 1422 trace | `mca_events.id=1176278` `direct_turn_delivery` | `delivery.actual_delivery_form="reply"`, `reply_applied=true`, `reply_parent_tg_id=1419`, `requested_reply_to=1419`, `requested_target_row_id=2488287`, `delivery_class="explicit_reply"`, `delivery_source="llm"`, `resolution_status="resolved"`, `effective_target_tg_id=1419` |
| 1422 context | `mca_events.id=1176286` `direct_turn_context` | `source_message_id=1421`, `source_author_id=9191771888`, `reply_to_message_id=1420`, `reply_to_author_id=8802473181`, `alias_source_author="LightBaller"`, `alias_reply_parent="Базовичок"`, `l1.action="reply"`; `social.reply_parent_tg_id=1420`, `social.delivery_class="explicit_reply"`, `social.delivery_source="llm"`, `social.requested_target_row_id=2488287`, `social.effective_target_tg_id=1419` |

**Причина:** L1-план для входящего 1421 выбрал явный
`target_message_id=2488287`, то есть старую строку `1419` (тот же автор
`9191771888`, но на 31 секунду раньше reply-родителя `1420` и на 52
секунды раньше входящего `1421`), вместо текущего входящего 1421/родителя
1420. Техническая проверка того времени
проверяла только видимость/автора/окно и приняла цель; не было
структурного запрета на устаревшее сообщение того же автора из окна.
Исправление: `services/chat_delivery_decision.py` (`R_TARGET_STALE` для
`_stale_same_author_window_target`), плюс L1-контекст/repair теперь
явно передают `target_message_id` текущего входящего сообщения; Writer/
доставка больше не могут привязать ответ 1422 к 1419.

## 5. Ограничения доказательной базы

- Production-трейсы читались из `mca_events`, `mca_bot_outputs`,
  `smart_messages`, `mca_media_assets`, `tg_identity`,
  `tg_identity_username_history`, `tg_chat_membership`, `bot_replies`,
  `bot_reply_parents`, `graph_facts` и `journalctl -u admin_bot`;
  сырой in-memory `turn_trace` prompt не сохраняется и здесь
  реконструирован по событиям/коду.
- В `journalctl`/`mca_events` не сохраняются сырые аргументы tool-call
  (R17: только `args_fingerprint`), поэтому точный URL-path вызова
  `send_media` в инциденте №2 установлен по `safe_fetch.entity_id`
  (`influencers.feedspot.com`) и `source_url` того же хода
  (`https://influencers.feedspot.com/onlyfans_instagram_influencers`), а
  точные HTTP status/Content-Type — как неуказанные в сохраняемых данных;
  фактическое HTML-содержимое подтверждено байтами `file_17017.bin`.
- `bot_replies` в чате `-1002661910336` на момент чтения не содержал
  строк диапазона 1287170–1287290 (TTL/кэш); контекст брался из
  `smart_messages`, `mca_bot_outputs` и trace-событий.
- Все production-чтения сделаны без записи; deploy и Telegram-мутации
  в этом изменении не выполнялись.
