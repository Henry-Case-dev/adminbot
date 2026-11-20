# P0-HC C1 — независимое ревью r1 (Telegram markup egress)

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "slice": "HC-EGRESS-C1",
  "candidate": "f610db25921d8739ca60d602c5a2bf9c623eff6b",
  "branch": "p0/hc-c1",
  "base": "1b7d43333b5be8fcbceff2fc82ff8436e5947e9d",
  "base_release": "2.58.225 (deployed_sha подтверждён в deploy-2.58.225.json)",
  "covered_rows": ["HC-EGRESS-CHANNEL-CHOICE", "HC-EGRESS-SAFE-CHUNKING"],
  "excluded_rows": ["HC-EGRESS-STRUCTURED (C2, call-site не входит в C1)"],
  "blocking_findings": [],
  "non_blocking_findings": ["NB-C1-1", "NB-C1-2", "NB-C1-3", "NB-C1-4", "NB-C1-5"],
  "reviewer_did_edit_product": false,
  "deployed": false,
  "version_bumped": false
}
```

- Reviewer: независимый Reviewer-субагент; кандидат проверен в worktree
  `...\p0-hc-c1-7595d2e53439-58af96e4`; дерево на момент ревью чистое,
  HEAD = `f610db25`, ветка `p0/hc-c1`.
- Дата ревью: 2026-11-21 04:34 +12:00.
- Контракт: `requirements-map.json` (additional_requirements)
  `HC-EGRESS-CHANNEL-CHOICE`, `HC-EGRESS-SAFE-CHUNKING`;
  `slice-graph.json` узел `HC-EGRESS-C1`; `arch-contract-2026-11-21.md`
  §4/§5; owner input §4 (Telegram formatting).

## 1. Diff и границы

`git diff --stat 1b7d43333..HEAD` = 8 файлов, только добавления:

- `services/telegram_markup.py` (849) — новый продукт;
- `tests/test_p0_hc_telegram_egress.py` (527);
- 6 файлов `plans/features/p0-history-coverage-temporal-egress/evidence/egress/*`.

Проверено отдельно (`git diff 1b7d43333..HEAD -- пути` — пусто):
`services/direct_chat_service.py`, `services/telegram_send.py`,
`services/smartmodule_utils.py`, `services/response_document.py`,
`services/chat_prompts.py`, `handlers/**`, `prompts/**`,
`config/settings.py`. `APP_VERSION` остаётся `2.58.225`; деплоя/bump нет.
Call-site отсутствует: во всём репозитории `telegram_markup` упоминается
только в самом модуле (логи) и в новом тесте. `git status` чистый.
## 2. Независимо выполненные проверки

Все команды запускались из worktree кандидата интерпретатором
`C:\Code\Python\adminbot\.venv\Scripts\python.exe` (Python 3.12.0, pytest 9.1.1).

| # | Проверка | Команда/условие | Результат |
|---|---|---|---|
| 1 | C1 suite | `pytest tests/test_p0_hc_telegram_egress.py -q` | **78 passed, 0 failed** (42.33 s) |
| 2 | Mandatory 24 files | набор `mandatory-24-files` из `plans/features/mod-acl-ux-01/evidence/m4b/b2/release-2.58.225/tests-2.58.225.json` (тот же список 24 файлов), `-q -p no:cacheprovider` | **386 passed, 0 failed** (30.73 s) |
| 3 | RED на базе | `git cat-file -e 1b7d43333:services/telegram_markup.py` | файла в базе нет, коллекция теста падает `ImportError` (подтверждено структурно) |
| 4 | Pre-existing failure | `pytest tests/test_outgoing_guard_round1022.py::TestSendPointsCoverage::test_every_send_point_is_registered_or_allowlisted` | 1 failed: `handlers/meme_command.py`; файл не менялся (`git log 1b7d43333..HEAD -- handlers/meme_command.py` пуст), сканер не видит новый модуль (в нём нет bare `send_message`/`reply`/`answer`). К C1 не относится. |
| 5 | Собственный injection-audit | 14 кейсов: raw `<b>/<script>/<img onerror>`, `<blockquote><a href=javascript:>`, `javascript:`, `//host`, `http:///`, `tg://`, quote в URL, `&quot;` в URL, HTML внутри bold/heading/quote/list, fence language `"><script>` | все 14 прошли строгий аудит: каждый `<...>` только whitelisted тег, balanced; в тексте нет сырых `<`/`>`; `href` только `http(s)://host`/`tg://` и без `"`, `<`, `>`, пробелов; `on*=` внутри тега отсутствует; исходные `<b>/<blockquote>` из текста экранированы |
| 6 | Собственный chunk-fuzz | 200 детерминированных документов (inline/блоки/fence/quote/list, эмодзи, ZWJ-семейство, combining, `\u200b`, href до 2040 символов), рендер, затем `split_telegram_html(html, 4096)` | **0 нарушений**: каждый чанк ≤4096 UTF-16, balanced, без lone surrogate, текст после снятия тегов/unescape совпадает с исходным; метка ссылки в каждом чанке сопровождается тем же `href` |
| 7 | Малые лимиты | link href 60 при limit=40 | чанки 95-96 units: зафиксированное ограничение структурного overhead (см. NB-C1-3), не acceptance-нарушение |
| 8 | Собственный sender-probe | fake Bot API, 120 слов жирным, `limit=120`, HTML-сбой на чанках 1 и 2 | HTML-чанк 0 доставлен; сбойные чанки ушли plain по одному разу; следующие чанки продолжили HTML; дублей текста нет; `reply_to` только у первого; возвращён id первого доставленного; ссылка в plain-fallback сохраняет URL |
| 9 | ZWJ/кластеры | ZWJ-семейство + `|`, limit=11 | 20 чанков, `"".join(chunks)` байт-в-байт равен исходнику, lone surrogate отсутствует |
| 10 | Malformed/unclosed | `**a\nb**`, `[a](`, незакрытый fence, `` `x ``, `#hashtag`, `2 * 3 * 4` | graceful: литералы/код без видимых маркеров, без исключений |

### Собственные мутации (независимо от mutations.txt Builder-а)

Мутационный harness — pytest-плагин во временном каталоге вне репозитория
(подменяет модульные функции после импорта; файлы продукта не редактировались).
Каждый прогон — полный C1 suite.

| Мутация | Результат |
|---|---|
| M-A unsafe link: `_safe_url` принимает любую схему | **KILLED**: 2 failed (`ftp://`, `data:` остались бы `<a>`), 76 passed |
| M-B no escape: `_escape_html` = identity | **KILLED**: 8 failed (inline code/fence/link/raw HTML/special chars/entity atomicity), 70 passed |
| M-C no close/reopen: `_close_tags`/`_reopen_tags` = пусто | **KILLED**: 7 failed (bold/link/fence reopen, long word, no-split, multichunk), 71 passed |
## 3. Парсер и безопасность (личная инспекция кода)

- Закрытое подмножество: bold `**`/`__`, italic `*`/`_` (только tier 2),
  strike `~~`, inline code, fence, heading `#`, pseudo-heading, списки,
  quote, ссылки. Всё остальное — текст.
- Raw HTML passthrough отсутствует: `_escape_html` экранирует `& < > "`;
  `_ALLOWED_TAGS` используется только для токенизации уже собранного HTML;
  входные `<b>`, `<blockquote>`, `<script>` остаются текстом (подтверждено
  аудитом и тестами).
- Ссылки: `_safe_url` — только `http://`, `https://`, `tg://`
  (case-insensitive), запрет whitespace/`<>"\'`, host не начинается с `/`;
  `_LINK_RE` не пропускает кавычки/угловые скобки; `href` экранируется.
  `javascript:`, `data:`, `ftp:`, scheme-relative, пустой host — текст.
- Экранированные `\*` и содержимое code/fence не переразбираются;
  одиночные `*`/`_`, незакрытые маркеры, intraword `_` — литералы.
- `_MAX_INLINE_DEPTH`, ограниченные regex (label ≤300, URL ≤2048,
  language ≤32) исключают неконтролируемую рекурсию/backtracking.
- В модуле нет сети, файловых операций, БД, eval/exec, глобального
  изменяемого состояния; только чистые функции + sender.

## 4. Чанкинг и sender (личная инспекция + прогоны)

- Лимит — существующий `_CHUNK_LIMIT` (`DEFAULT_CHUNK_LIMIT == 4096`),
  измерение в UTF-16 units; астральные символы = 2 units, кластеры
  combining/VS16/skin tone/ZWJ/regional indicators не рвутся.
- Теги и entity — атомарные токены; разрыв только между токенами;
  открытые теги закрываются в конце чанка и переоткрываются в начале
  следующего; `<a>` переоткрывается с тем же `href`; `<pre><code class=...>`
  переоткрывается в правильном порядке.
- Предпочтительный разрыв — после whitespace; иначе принудительный по
  границе code point/кластера (длинное слово режется).
- `send_structured`: `sanitize_outgoing(source)` до разбора; plain →
  существующий `send_chunked_reply`; HTML → `send_text(parse_mode="HTML")`;
  `reply_to` только у первого чанка; `TelegramRetryAfter` → sleep + один
  повтор того же чанка; `TelegramBadRequest` → plain только сбойного чанка
  (`html_to_plain`, URL сохраняется), уже доставленные чанки не
  переотправляются, LLM не вызывается; возвращается id первого доставленного
  сообщения; пауза — существующий `limits.summary_chunk_delay` /
  `settings.SUMMARY_CHUNK_DELAY`.
- `send_text` внутри применяет `sanitize_outgoing` повторно; для собственных
  тегов это no-op (reasoning-теги во входе уже вырезаны до рендера), тест
  `test_reasoning_tags_are_sanitized_before_html_parse` это подтверждает.

## 5. Блокеры

**Блокирующих findings нет.** Ни один дефект не нарушает C1-контракт,
не является регрессией кандидата и не создаёт security/data-риск.
## 6. Non-blocking (BACKLOG_ONLY, не вето)

- **NB-C1-1 — plain-путь и `\*`.** `decide_markup` → `plain` вызывает
  `send_chunked_reply(render_plain(source))`; `render_plain` снимает
  escape-маркеры и нормализует CRLF. Для болтовни без escape-маркеров текст
  байт-идентичен (тест), но при наличии `\*` байт-паритета с сырым текстом
  нет. Это осознанно (тест `test_literal_stars_stay_plain`), документировано
  в `c1-implementation.md`. Для C2: либо сохранить существующую plain-ветку
  без `render_plain` (как в handoff), либо явно принять эту нормализацию;
  нельзя допустить расхождения plain-поведения между ветками.
- **NB-C1-2 — `__init__`/dunder в прозе.** `__init__` вне backticks
  становится `<b>init</b>` (потеря подчёркиваний в видимом тексте;
  воспроизведено: `decide_markup("use __init__ here")` = telegram_html,
  `to_telegram_html` = `use <b>init</b> here`). Документированное ограничение
  закрытого Markdown-подмножества; в C1 не acceptance-нарушение.
  Backlog: word-boundary guard для dunder-имён.
- **NB-C1-3 — структурный overhead при искусственно малых лимитах.**
  Если prefix (например, `<a href>` до ~2060 units) + закрывающие теги
  превышают заданный limit, чанк может превысить limit; документировано.
  На реальном 4096 мой 200-документный fuzz нарушений не нашёл.
- **NB-C1-4 — границы закрытого парсера.** Label >300 символов и URL >2048
  остаются литеральным текстом (документировано; проверено на label 900);
  вложенные списки, таблицы, изображения, spoiler и raw-HTML whitelist не
  поддерживаются и экранируются.
- **NB-C1-5 — whitespace-only чанки.** `send_structured` отфильтровывает
  чанки, состоящие только из пробелов/тегов. Теоретически это может убрать
  пустую строку на границе при экстремальном структурном overhead; на 4096
  для рендерера C1 недостижимо. Наблюдение, не блокер.

## 7. Ограничения доказательств

- Все runtime-проверки — fake Bot API и чистые функции; живой Telegram не
  вызывался (по контракту C1). Реальная серверная валидация HTML/entities
  появится только в C2/ACCEPT.
- Reproduction pre-existing send-point failure на базе опирается на
  закоммиченный `preexisting-send-points.txt`; независимо подтверждены
  неизменность `handlers/meme_command.py` и непричастность нового модуля.
- Playwright/Browser Use не применялись: C1 не имеет UI и call-site,
  визуальный контракт не меняется. Визуальная проверка обязательна для C2.
- Малые лимиты (ниже ~256) не входят в acceptance; проверен реальный 4096.
- `HC-EGRESS-CHANNEL-CHOICE`/`SAFE-CHUNKING` покрыты на уровне API модуля и
  fake Bot API; production-путь появится только в C2.

## 8. Что всё ещё нужно C2

1. Единственный call-site — `_send_direct_answer`: один `_verify_style_payload`,
   затем `decide_markup`; `plain` — существующий `send_chunked_reply`
   байт-в-байт, `telegram_html` — `telegram_markup.send_structured`
   (включая случай после Rich-fail для обычного плана).
2. Не трогать Rich, lore/deep_research, `/summary`, factcheck, special
   report send-paths, глобальный `parse_mode`, generation/prompts.
3. Передать `document`/`doc.plain_text()` и использовать возвращённый
   `message_id` для `remember_bot_reply`.
4. Доказать `HC-EGRESS-STRUCTURED` фактическими Bot API payload-ами на
   call-site; закрыть `HC-EGRESS-CHANNEL-CHOICE`/`SAFE-CHUNKING` на реальном
   пути, а не только на API модуля.
5. ACCEPT: paired baseline/candidate, батареи История/Время/Каналы/Telegram/
   Свобода речи; визуальная проверка (Playwright + Browser Use) для
   затронутого UI-контура, если C2 меняет видимое поведение Direct.

## 9. Гигиена

Продукт, тесты и карты не редактировались. Временные probe/fuzz/mutation
файлы созданы вне репозитория (`%TEMP%\opencode\...`) и удалены после
проверок; worktree кандидата оставлен для C2, кроме этого evidence-файла.