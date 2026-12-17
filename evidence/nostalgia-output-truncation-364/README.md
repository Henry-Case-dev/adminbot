# NOSTALGIA-OUTPUT-TRUNCATION-01 — доказательства и трасса

## Production-инцидент (read-only)

- Кандидат исправления: `601decd9792abd15450d873e70da54f4f83c8e1c`; follow-up ревью-исправлений (generated registry/fixtures, lossless `chunk_text`, абзацные тесты и evidence-лог): `984b8f3ec82d2895d32d0e65b57cba674ce40ee1` (ветка `fix/2.58.364-nostalgia-output`, база — production 2.58.363 `f88f071d`).

Источник: production `/var/www/admin_bot`, commit `f88f071d60124adeb3bd70880b8c5fa6dbcda63c`
(2.58.363). Доступ read-only (SSH-ключ и SQLite `mode=ro`), production БД и Telegram
не изменялись.

- Чат: `-1004482340693` («Нейрохуйня»; новый чат, соответствие id зафиксировано в
  `plans/owner-obs-diagnostics-2026-10-21.md`).
- Время: `nostalgia_log.id=833`, `ts=1797528495` = `2026-12-17 17:28:15 UTC`
  (`22:28:15 +05` локальное время сервера). Отправка `mca_bot_outputs.output_id=2864`,
  `sent_at=1797528504` = `2026-12-17 17:28:24 UTC` = `2026-12-18 05:28:24 +12:00`
  по времени клиента владельца. Часовой пояс клиента: UTC+12 (05:28 18.12 локально).
- Запись `nostalgia_log`: `kind=year_back`, `status=sent`, `meta.path=initiative`,
  `meta.protocol=say`, `meta.trigger=schedule`, `meta.reason=sent`.
- Трасса существующих событий (`mca_events`):
  - `nostalgia_text` (id 1178765, 17:28:23 UTC): `finish_reason=generated`,
    `chars=411`, `text_digest=1577adeb6a18737b`, `decision=nostalgia_generated`;
  - `initiative_recheck` (id 1178770, 17:28:23 UTC): `finish_reason=recheck_passed`,
    `chars=400`, `text_digest=cb8fc8810a4db1d3`;
  - `bot_output_recorded` (1178771), `initiative_delivery_manifest` (1178772,
    `initiative_delivered_manifest`), `initiative_decided` (1178773).
- Доставленный output id 2864, Telegram message id `22053`, `output_kind=initiative_reply`,
  `source_feature=mca09_intents`, `delivery_status=delivered`: длина ровно **400**,
  хэш `1dcd8d6db6ebd8b50dd240b552108cc16fbafc60db3718e83b49ac12759965d4`, последние
  символы — `«Так что Даня, телефоны не выкидывай, тебе ещё Алису кор»` (обрыв
  посреди слова).

**Подтверждённая первопричина:** модель вернула завершённую реплику; событие
`nostalgia_text` зафиксировало **raw-ответ 411 символов** (`finish_reason=generated`,
не лимит окна). Это измеренное значение включает служебную первую строку протокола
`SAY`/`SAY <slot>` с переводом строки, которую `parse_nostalgia_answer` отрезает до
контента: фактическое тело реплики — около **405–407 символов** в зависимости от
формы слота (411 минус 4–6 символов протокольной строки с `\n`), то есть всё равно
>400. В `services/nostalgia_worker.py` `_candidate_llm_send` вызывал
`clean_llm_text(..., int(self._limit("max_send_chars", settings.NOSTALGIA_MAX_SEND_CHARS)
or 400))`; `clean_llm_text` в `services/nostalgia_prompts.py` делал
`re.sub(r"\s+", " ", ...)` и `text[:cap].rstrip()`, где cap был 400. Механический
cap обрезал уже разобранное тело реплики до 400 символов (`initiative_recheck`
chars=400 и `mca_bot_outputs`), оборвав на «кор»; доставленная длина ровно 400 и
обрыв посреди слова полностью совпадают с production-следом. Значение `raw=411`
не изменялось — уточнена только его композиция. Полная санитизированная
машиночитаемая трасса — `production-trace.json` (секреты/env/токены не включены).

## Что исправлено

- Удалены `NOSTALGIA_MAX_SEND_CHARS` из `config/settings.py`, `memory.nostalgia_max_send_chars`
  из `services/param_catalog.py` (каталог, права, `/api/config`/UI-редактор, per-chat
  overrides больше не содержат ключ).
- `clean_llm_text` теперь только нормализует `CRLF/CR → LF` и trim внешних пробелов;
  не схлопывает абзацы/внутренние пробелы и не ограничивает длину.
- `_candidate_llm_send` передаёт полный текст модели без числового потолка.
- При реальном исчерпании выходного окна провайдера (`finish_reason=length/max_tokens`)
  `NostalgiaWorker._llm_once` использует существующий `services/l2_continuation.py`
  (тот же автор, та же граница накопленного текста, без нового механизма); незавершённый
  ответ не публикуется как готовый.
- Legacy-ветка доставки (K1/K3 OFF) использует существующий `mca_intents.chunk_text`
  (≤4096 Telegram-чанки без потери слов) и `telegram_send.send_text` (общий egress);
  единый контур K1/K3 ON (`_delegate_initiative → handle_initiative`) сохраняет
  существующее решение/доставку/ledger и режет длинное сообщение тем же
  `chunk_text`. Граница чанков больше не делает `rstrip()`/`lstrip("\n")` —
  переводы строк и абзацы сохраняются без потерь при любом разбиении.
- Единый Writer для ностальгии — существующий `nostalgia_writer` через
  `mca_authorial_speech.authorial_system` (Core/Style/Expression; авторские промпты
  не изменялись); отдельного второго Writer/LLM-пайплайна не добавлено.

## Аудит остальных исходящих путей

Проверены активные точки финальной доставки/текста:

- Direct Writer → `DirectChatService._send_direct_answer` → существующий
  `send_chunked_reply` (≤4096, разбиение по пробелам, без потери слов);
  продолжение окна — существующий `services/l2_continuation.py`.
- Initiative → `handle_initiative` → `plan_logical_send`/`chunk_text` (≤4096) +
  `telegram_send.send_text`; `mca_bot_outputs` хранит полный `prepared_text`.
- Фактчек: `factcheck_renderer._trim` ограничивает только служебные пометки
  (`gap_note`), авторские тезисы не режутся; доставка — `send_chunked_reply`.
- Саммари: существующий чанкинг ≤4096; `summary_max_message_chars` — потолок
  входного сообщения для пересказа, не финального ответа; legacy `max_chunks` —
  явная пользовательская настройка Legacy Summary.
- Мемы: `trim_joke` применяет явно настроенный админский/модельный предел длины
  промпта картинки (не текстовой ответ бота); `_safe_exc_text`/метаданные/диагностика
  оставлены как обоснованные технические ограничения.
- Инжекты памяти/лора/RAG/L1-цитат и диагностические поля (`text[:N]`, token/char
  caps) — входной контекст/метаданные, не исходящая реплика.

## Проверка

Детерминированные focused-тесты: `tests/test_nostalgia_output_truncation_364.py`
(удалённый ключ/каталог и активные generated-артефакты/фикстуры + `gen --check`;
абзацы и полный текст для Direct/nostalgia legacy/единого initiative на <400, >400
и >4096; точное совпадение доставленного текста, ledger и `initiative_recheck`
chars; lossless-границы `chunk_text`; l2_continuation и честный отказ при
незавершённом продолжении), плюс обновлённые существующие тесты. Лог фактического
прогона и результатов — `evidence/nostalgia-output-truncation-364/checks/focused-tests.txt`.

## Live-проверка на населённом виртуальном стенде (реальная модель)

Runner: `evidence/nostalgia-output-truncation-364/run_live_364.py`. Запуск на
VPS-хосте с `/var/www/admin_bot/.env` (в процессе, без печати значений) и
`/var/www/admin_bot/venv/bin/python`; код кандидата — временная копия в
`/tmp/nostalgia364/cand` (удалена после прогона). Production SQLite и Telegram
не изменялись; конфиг hot settings читался read-only; БД — изолированная
временная SQLite, Telegram-транспорт — существующий виртуальный стенд.
Модель: `nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored`.

Итог последнего прогона (`live-results.json`): **PASS**, 15/15 проверок.

- Обычные реплики: длинный ответ **660** символов (>400) доставлен целиком;
  короткий «78» — 2 символа; ledger `mca_bot_outputs` совпал с доставленным.
- Инициативная реплика (`handle_initiative` → Direct L1/Writer → доставка):
  `sent`, 102 символа, доставлено целиком; ledger совпал.
- `NostalgiaWorker._llm_once` (реальная модель, существующий
  `nostalgia_writer`): кандидат 1 — `SAY`, 157 символов, доставлено через
  `handle_initiative` ровно 157 (`style_policy_diff=""`); кандидат 2 — `SAY`,
  196 символов, доставлено ровно 196; кандидат 3 — честный `UNCHANGED`.
- Попытки и честные правки оракула: (1) первый прогон — PASS 9 проверок,
  но единственный nostalgia-кандидат был `UNCHANGED` и не дал live SAY;
  (2) второй прогон — 11 проверок, 1 FAIL: сравнение точного текста считало
  удаление финальной точки существующим Style Policy (`trailing_period`)
  обрывом; оракул исправлен на проверку сохранности слов + честную фиксацию
  стилевой разницы; (3) третий прогон — PASS 15/15, оба SAY доставлены без
  потерь. FAIL второго прогона не скрывается.
- Ограничение: это один прогон на одной настроенной модели и виртуальном
  Telegram-транспорте; >4096-символьная доставка и границы длины проверены
  детерминированно (реальная модель может сама решить не писать так длинно).

## Доставленные фрагменты live-прогона

- Обычная реплика 660 символов, доставлена целиком, абзацы сохранены (полный
  текст в `live-results.json`):
  > Оля, без памяти чат каждый раз знакомится заново: … Это не архив ради архива,
  > а рабочий контекст.
  >
  > А на общение это влияет просто: … иногда проще забыть, чем тащить
- Инициативная реплика 102 символа: `Оля, джаз в парке - тема, я за. Только Лёха
  пусть заранее ищет себе пень поудобнее, а не ноет на месте` — ledger совпал.
- Ностальгия через существующий Writer: `SAY` → 157 символов доставлено ровно 157;
  `SAY` → 196 доставлено ровно 196; третий кандидат — честный `UNCHANGED` без
  публикации.
