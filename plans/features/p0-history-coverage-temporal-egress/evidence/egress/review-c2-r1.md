# P0-HC C2 — независимое ревью r1 (Telegram egress call-site)

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "slice": "HC-EGRESS-C2",
  "candidate_product": "927896521ae47125e29e8fba5edab760edfc0d01",
  "candidate_tip": "9b68c01e2c9d4db68861e9ecb4d64f2bdd2f5e08",
  "branch": "p0/hc-c2",
  "base_b_tip": "d8c8db4b50555fe2ffe8a19ce8e87e77b8ef4a64",
  "c1_merge": "743286354ef8fd151c3ff872dd33796b79c84606",
  "c1_approved_candidate": "f610db25921d8739ca60d602c5a2bf9c623eff6b",
  "covered_rows": ["HC-EGRESS-STRUCTURED", "HC-EGRESS-CHANNEL-CHOICE", "HC-EGRESS-SAFE-CHUNKING"],
  "coverage_note": "CHANNEL-CHOICE/SAFE-CHUNKING approved in C1; C2 proves the integrated call-site",
  "pending_outside_c2": ["HC-ACC-TELEGRAM / HC-ACCEPT"],
  "blocking_findings": [],
  "non_blocking_findings": ["NB-C2-1", "NB-C2-2", "NB-C2-3", "NB-C2-4", "NB-C2-5", "NB-C2-6", "NB-C2-7", "NB-C2-8"],
  "reviewer_did_edit_product": false,
  "deployed": false,
  "version_bumped": false
}
```

- Reviewer: независимый Reviewer-субагент; проверен worktree
  `...\p0-history-coverage-temporal-e-cbf9b3fab6a8-683cfa06`; HEAD =
  `9b68c01e2` (product commit `927896521` + docs-only `c2-tests.json` tip),
  ветка `p0/hc-c2`, дерево на момент ревью чистое.
- Дата ревью: 2026-11-21 08:12 +12:00.
- Контракт: `requirements-map.json` row `HC-EGRESS-STRUCTURED`;
  `slice-graph.json` node `HC-EGRESS` (C2); `arch-contract-2026-11-21.md`
  §4.2/§4.3/§5.2; C1 approved `review-c1-r1.md`; B r2 approved.

## 1. Lineage и scope

- C2 product commit `927896521` имеет parent C1 merge `743286354`;
  C1 merge parent B tip `d8c8db4b5`.
- C1 module и C1 test байт-идентичны во всех трёх точках:
  `services/telegram_markup.py` sha256 prefix `71632f47...`,
  `tests/test_p0_hc_telegram_egress.py` prefix `f4d02f07...`
  на `f610db25` (approved C1), `743286354` (merge), `927896521` (C2).
  То есть C1-ревью применимо к фактически смёрженному модулю.
- B tip `d8c8db4b5` не содержит `services/telegram_markup.py`
  (`git cat-file`), поэтому C2 test на B tip падает collection `ImportError`
  (RED подтверждён структурно; evidence `c2-red-at-b-tip.txt`).
- Docs commit `9b68c01e2` меняет только `evidence/egress/c2-tests.json`.
- Prior C1 status: NB-C1-1 (plain-render normalization) в C2 не срабатывает,
  потому что plain идёт через `_send_traced`/`send_chunked_reply` и backslash
  сохраняется (тест `test_escaped_stars...`). NB-C1-2 (`__init__`) остаётся и
  теперь user-visible в обычном Direct (NB-C2-7); NB-C1-3..5 не изменились.

C2-only diff (`743286354..927896521`):

- `services/direct_chat_service.py` +31: один import + одна ordinary-Direct
  ветка внутри `_send_direct_answer`; других hunks нет;
- `tests/test_p0_hc_egress_c2.py` новый (467 строк, 30 тестов);
- 5 test-oracle edits: `test_evol015_quote_pipeline.py` (+9/-2),
  `test_lore_compiler_round1020.py` (+4/-2), `test_rlr_dcs_postprocess.py`
  (+19/-7), `test_soul1_style_payload.py` (+1/-1),
  `test_verbilizer_response_modes_round1023.py` (+4/-2);
- evidence `evidence/egress/c2-*` + C1 evidence (C1 merge); docs-only tip.

Не изменены: `services/telegram_markup.py` (C1), `telegram_send.py`,
`smartmodule_utils.py`, `response_document.py`, `summary_generator.py`,
`chat_prompts.py`, `handlers/**`, `prompts/**`, `config/**`, `web/**`.
`APP_VERSION` остаётся `2.58.225`; bump/deploy нет. Call-site
`send_structured` ровно один (§10873 `direct_chat_service.py`), других
product-вызовов нет.
## 2. Независимо выполненные проверки

Интерпретатор: `C:\Code\Python\adminbot\.venv\Scripts\python.exe`
(Python 3.12.0, pytest 9.1.1), запуск из worktree кандидата.

| # | Проверка | Команда/условие | Результат |
|---|---|---|---|
| 1 | C2 suite | `pytest tests/test_p0_hc_egress_c2.py -q -p no:cacheprovider` | **30 passed, 0 failed** (3.23 s); collection = 30 |
| 2 | C1 suite | `pytest tests/test_p0_hc_telegram_egress.py -q` | **78 passed, 0 failed** (39.42 s) |
| 3 | Mandatory 24 files | тот же `mandatory-24-files` список 2.58.225, `-q -p no:cacheprovider` | **386 passed, 0 failed** (19.33 s, 1 warning) |
| 4 | Focused A+B | `test_p0_hc_coverage.py` + `test_history_pages.py` + `test_history_segments.py`; `test_p0_hc_temporal.py` + `test_history_isolation.py` | **126 passed** (=62+64), **56 passed** (=35+21) |
| 5 | Edited oracles | `test_evol015_quote_pipeline.py` + `test_lore_compiler_round1020.py` + `test_soul1_style_payload.py` + `test_rlr_dcs_postprocess.py` | **78 passed** (=61+17) |
| 6 | Verbilizer edited class | `TestDeepResearchDelivery` | **3 passed** |
| 7 | Other `_send_direct_answer` consumers | `test_mca23_phase2.py` + `test_mca23_response_plan.py` + `test_rlr_negative_matrix.py` | **107 passed** (нет новых регрессий) |
| 8 | RED at C1 head | временно установлен `direct_chat_service.py` из `743286354`, C2 suite, затем файл восстановлен (sha `d75a9f07`) | **17 failed, 13 passed** (3.40 s) — ровно HTML-channel ожидания |
| 9 | RED at B tip | `git cat-file -e d8c8db4b5:services/telegram_markup.py` | файла нет, C2 test импортирует модуль -> collection `ImportError` |
| 10 | Pre-existing `test_direct_chat.py` | полный файл; затем те же 5 тестов на C1-head product | candidate: **156 passed, 5 failed**; C1 head: **5 failed, 156 deselected** (те же ID) |
| 11 | Pre-existing verbilizer | полный файл; single failing test на C1-head product | candidate: **71 passed, 1 failed, 2 errors**; C1 head: тот же `test_summary_kill_switch_off_prev_narrator` failed; env errors = Windows 32767 limit |
| 12 | Pre-existing send-point guard | `test_outgoing_guard_round1022.py::...test_every_send_point_is_registered_or_allowlisted` | 1 failed: `handlers/meme_command.py` (не C2; файл не менялся) |

Все pytest-предупреждения вида `closed N leaked aiosqlite connection(s)`
не являются падениями; соответствующие прогоны завершились `passed`.
## 3. Фактическое поведение call-site

Личная инспекция `_send_direct_answer` (10852-10888) и прогоны:

- Ordinary Direct (`not (lore or deep_research)`): после единственного
  `_verify_style_payload(text, stage="direct_plain")`:
  `_markup_source = _tm.sanitize_outgoing(text)`;
  `_markup_mode, _markup_reason = _tm.decide_markup(_markup_source)`.
- `plain` -> прежний `_send_traced(..., text, ...)` -> существующий
  `send_chunked_reply` без новых kwargs: байт/поведение-паритет. C2 НЕ
  использует C1 `render_plain` для plain, поэтому backslash-escape не
  теряется; отдельный тест `test_escaped_stars...` это фиксирует.
- `telegram_html` -> `_tm.render_telegram_html` для trace ops, затем
  `_tm.send_structured(bot, chat_id, text, reply_to, document=doc)`;
  `note_delivery(channel="html")`; немедленный `return _structured_id`.
  Второй send-path не выполняется (`test_trace...`; fake payload).
- `doc = document or document_from_answer(answer)`; `text = doc.plain_text()`
  уже существовало. Модуль получает `document=doc`, поэтому источник
  доставки и trace-решение — один и тот же `plain_text()`; тест
  `test_document...` и `test_plain_document...`.
- Rich success возвращается выше и не доходит до C2; Rich failure падает
  на C2 с тем же answer (`test_rich...`). Lore/deep_research идут прежней
  safe-HTML веткой; длинный lore — прежний plain fallback без разрыва тегов
  (`test_lore...`, `test_deep_research...`, `test_long_lore...`).
- `send_structured` (C1, не изменён): `sanitize_outgoing` до разбора;
  plain → существующий `send_chunked_reply`; HTML →
  `send_text(parse_mode="HTML")`; reply только первый чанк; RetryAfter
  sleep + один повтор того же чанка; BadRequest → plain только сбойного
  чанка (`html_to_plain`), без повторной отправки предыдущих и без LLM;
  возврат первого доставленного id.
- `/summary` не импортирует и не вызывает новый модуль; defaults
  `send_chunked_reply.parse_mode is None`; глобальный `parse_mode` не менялся.

### Payload proof (fake Bot API; test suite + собственный probe)

Собственный независимый probe через `_send_direct_answer` (не тесты Builder):
13/13 PASS:

- `**Итог** <script>...</script> [x](javascript:alert(1))`:
  `parse_mode="HTML"`; нет raw `<script>`; `<` экранирован; нет anchor
  `javascript:`; id возвращён.
- `[сайт](https://example.com/?a=1&b=2)`: anchor с
  `href="https://example.com/?a=1&amp;b=2"`, `&` escaped.
- `**Итог**` + список: HTML, `• `, без `**`; reply только у первого.
- Long bold + HTML-сбой чанка 1: 3 calls, failed chunk → plain, первый
  чанк не повторён, первый id возвращён.
- `document` → `document.plain_text()` (`<b>из документа</b>`), id.
- Casual → без `parse_mode`, текст байт-в-байт.
- `lore=True` с `<b>...` → прежний safe-HTML (`<b>ок</b> 5 &lt; 10`).
- INFO documented limit: `метод __init__ в классе` →
  `метод <b>init</b> в классе` (см. NB-C2-7).

Payload Builder-а (`c2-payload-proof.txt`): casual/null parse_mode;
structured HTML `<b>` + bullets; long 2 chunks, reply first, first id;
partial fallback only failed chunk; document source. Совпадает с моими
прогонами. Реальный Telegram не вызывался.
## 4. Test-oracle edits: deliberate, не ослаблены

1. `test_evol015_quote_pipeline.py::test_d_plain_reply_byte_parity` —
   stale pre-B oracle: B-F1 добавил аддитивный reply-сегмент. Правка
   добавляет проверки фактического ребра (`reply_to_item_id="tg:500"`,
   `reply_to_author_id=2`, `edited_at is None`) и передаёт
   `reply_to="tg:500 (uid 2)"` в `format_context_item`; byte-parity assert
   сохранён. Не C2-регрессия; тест зелёный.
2. `test_lore_compiler_round1020.py` — тест plain-канала; input
   `**ответ**` заменён на `ответ`, потому что markup теперь легально уходит
   HTML-каналом (контракт `HC-EGRESS-CHANNEL-CHOICE`). Assertions plain
   остались точными; HTML-канал покрыт C1/C2 suite.
3. `test_rlr_dcs_postprocess.py` - прежний тест требовал plain байт-в-байт
   для таблицы и списка. Таблица (не входит в C1 subset) остаётся plain
   байт-в-байт; список теперь проверяется как HTML с точным `•` payload -
   это следствие контракта канала, а не ослабление. Owner-rules тест
   теперь требует `parse_mode="HTML"` и `<code>print(1)</code>`,
   URL/контент сохранены.
4. `test_soul1_style_payload.py` — protected fragment `` `report.txt` ``
   заменён на `report.txt`: code span доставляется как
   `<code>report.txt</code>`, проверка preservation идёт по контенту.
   Остальные fragments (URL/version/path/call) не изменены. Содержимое
   защищено; форма code span в этом тесте больше не проверяется (NB-C2-4),
   но покрыта C1/C2 code/link тестами.
5. `test_verbilizer_response_modes_round1023.py::test_casual_stays_plain`
   — тот же rationale, что (2): markup убран из plain-теста; plain
   assert точный.

Ни один assert не удалён ради прохождения C2; правки 1-5 либо добавляют
проверки, либо переносят markup-вход в соответствующий HTML-тест.

## 5. Мутации

Evidence `c2-mutations-verify.txt`: 7/7 KILLED, `restored_sha256` для
каждого файла. Проверка транскриптов: M1 (no HTML) 17 failed; M2
(duplicate resend) 2 failed; M3 (plain parse_mode) 8 failed; M4 (summary
touched) 1 failed; M5 (reply every chunk) 1 failed; M6 (drop id) 10 failed;
M7 (trace raw) 2 failed. В M4/M6 строки old/new в артефакте выглядят
идентично (дефект транскрипции, не продукта); свойства проверены
независимо:

| Моя мутация | Результат |
|---|---|
| M-A: plain `_send_traced` получает `parse_mode="HTML"` | **KILLED**: 8 failed, 22 passed; restore sha `d75a9f07` |
| M-B: failed HTML chunk повторно отправляет предыдущие plain | **KILLED**: 2 failed, 28 passed; restore sha `71632f47` |
| M-C: `/summary` импортирует `telegram_markup` | **KILLED**: 1 failed, 29 passed; restore sha `5b9a9389` |
| M6: успешная доставка возвращает `None` | **KILLED**: 10 failed, 20 passed; restore sha `71632f47` |

Все restore-проверки true; после мутаций `git status` чистый.

## 6. Pre-existing failures (не C2)

- `tests/test_direct_chat.py`: 5 thread/branch oracle failures
  (`test_thread_renders_top_down_with_bot_reply`,
  `test_branch_block_rendered_for_reply_chain`, `test_branch_capped_by_hops`,
  `test_thread_full_chain_through_bot_replies`,
  `test_thread_break_after_ttl_expiry`). Candidate 156 passed/5 failed;
  те же 5 на C1-head product без C2. Причина: B-F1 аддитивный reply-сегмент
  в старых оракулах. Класс: B test-debt, BACKLOG_ONLY; не C2.
- `tests/test_verbilizer_response_modes_round1023.py`:
  `test_summary_kill_switch_off_prev_narrator` 1 failed (prompt/Speech_Base
  mismatch, воспроизведён на C1 head) + 2 errors
  `test_no_bullet_ban_in_deep_research` (Windows env var > 32767 chars).
  Класс: pre-existing/environmental; не C2.
- `test_outgoing_guard_round1022` send-point failure
  `handlers/meme_command.py` воспроизведён; файл не менялся C2; к C2 не
  относится.
## 7. Блокеры

**Блокирующих findings нет.** C2 реализует ровно ordinary-Direct call-site,
не переписывает generation/prompts/personality/Expression, не меняет rich,
lore/deep_research, `/summary`, global parse_mode или `send_chunked_reply`
defaults; фактический fake-Bot payload подтверждает требуемую семантику.
Security-риска не добавлено: рендер закрытого C1-модуля экранирует вход,
raw HTML не проходит, схемы ссылок ограничены; мой XSS/attribute probe
прошёл.

## 8. Non-blocking (BACKLOG_ONLY, не вето)

- **NB-C2-1 — trace multi-chunk неполон.** HTML-путь передаёт в
  `note_delivery` только первый `message_id`; `turn_trace` считает
  `chunks=len(ids)` и для длинного HTML-ответа покажет `chunks=1`, теряя
  последующие id (plain/lore путь передаёт `sent_ids` всех чанков).
  Функциональный ledger/`remember_bot_reply` используют первый id и не
  затронуты; это observability-долг, не acceptance.
- **NB-C2-2 — humor-feedback channel.** `capture_send` получает
  `channel=("rich" if _rich_wanted else "plain")`, поэтому HTML-доставка
  помечается `plain` (Builder это документировал). Косметическая метка
  канала; вне C2 acceptance.
- **NB-C2-3 — guard flag edge.** Call-site вызывает
  `_tm.sanitize_outgoing` (re-export C1, не входит в `__all__`) и C1
  `send_structured` санитизирует безусловно; при
  `TELEGRAM_SEND_GUARD_ENABLED=0` структурированный ответ всё равно
  потеряет `<thought>`-теги, тогда как plain-путь kill switch соблюдает.
  Удаление скрытого текста безопасно, но семантика OFF-флага для нового
  канала неоднородна; backlog/hardening.
- **NB-C2-4 — `test_soul1_style_payload`.** Из protected fragments убран
  backtick-вариант кода; контент проверяется, форма code span — нет.
  Усилить при следующем касании: ожидать `<code>report.txt</code>` либо
  проверять оба представления.
- **NB-C2-5 — mutation evidence transcription.** В
  `c2-mutations-verify.txt` M4/M6 показывают одинаковые old/new при
  заявленном kill (M4 1 failed, M6 10 failed). Свойства независимо
  подтверждены моими M-C/M6 (1/10 failed); артефакт нужно переписать
  честными патчами при следующем обновлении evidence. Дополнительно
  `c2-implementation.md` описывает старый rlr-assert как "accept either
  channel"; фактический старый assert был plain byte-parity для обоих
  случаев. Правка теста контрактно верна, формулировка evidence - нет.
- **NB-C2-6 — tautological ledger assert.** В
  `test_returned_first_id...` monkeypatch `_ledger` и assert
  `await_count == 0` проверяет отсутствие вызова, которого в
  `_send_direct_answer` и так нет; id-семантика покрыта соседними
  assertions. Не влияет на вердикт.
- **NB-C2-7 — `__init__`/dunder теперь в обычном Direct.** C1 NB-C1-2
  (`__init__` -> `<b>init</b>`, подчёркивания исчезают) стал user-visible
  в production-пути. Это документированное ограничение закрытого
  Markdown-подмножества; C1 approved. Backlog: word-boundary guard для
  dunder-имён либо требование code span. Не acceptance-нарушение C2.
- **NB-C2-8 — partial-fallback trace.** При частичном сбое trace
  сохраняет channel/digest HTML, хотя один из доставленных чанков был
  plain; фактическая доставка корректна (plain только сбойного чанка).
  Observability-нюанс, связан с NB-C2-1.

## 9. Ограничения доказательств

- Payload proof — fake Bot API; реальная серверная валидация HTML/entities
  и рендеринг Telegram-клиентом не наблюдались; живой чат/production не
  использовались. Для C2 контракт §4.3 это допускает; реальный
  client-check остаётся postdeploy/ACCEPT.
- HTML rejection/fallback инжектируется `TelegramBadRequest`; реальный текст
  ошибки Telegram может отличаться.
- Playwright/Browser Use к C2 не применялись: web/TMA UI и маршруты не
  менялись; изменение видимости — Telegram-сообщение, которое браузерный
  harness не воспроизводит. Визуальная проверка реального Telegram-клиента
  остаётся вне текущего стенда.
- C1-head RED и pre-existing baseline воспроизведены временной подменой
  `direct_chat_service.py` с байт-восстановлением (sha проверен); после
  проверок дерево чистое.
- 5 thread/branch падений и verbilizer 1F/2E — pre-existing, не C2; их
  нельзя записывать в дефекты кандидата, но нельзя и молча удалять из
  baseline ACCEPT.

## 10. ACCEPT readiness

C2 готов к **release preparation** и входу в ACCEPT. `HC-EGRESS-STRUCTURED`
покрыт на actual ordinary-Direct payload; C1 rows интегрированы. Для
`HC-ACCEPT`/`HC-ACC-TELEGRAM` ещё нужны:

1. Paired baseline/candidate на read-only архиве с фиксированными
   settings/provider/model/as-of; батареи История/Время/Каналы/Telegram/
   Свобода речи.
2. Реальная проверка Telegram HTML-рендеринга/entities (fake proof её не
   заменяет); без живого production — контролируемый preprod/postdeploy
   с rollback, не owner QA.
3. Учёт pre-existing B test-debt (5 thread oracles) и verbilizer env errors
   в baseline ACCEPT; не приписывать C2.
4. Проверка, что `/summary`, rich, lore/deep_research, глобальный parse_mode
   остались байт/поведенчески прежними на собранном релизе (mandatory уже
   зелёный, нужен release-scope check и фактический deployed SHA).
5. После реального наблюдения — подтвердить/снять NB-C2-7 (`__init__`) и
   NB-C2-1/NB-C2-2 по метрикам/логам, не блокируя C2.

## 11. Гигиена

Продукт, тесты и карты не редактировались. Временные probe/mutation файлы
созданы вне репозитория и удалены; временная подмена `direct_chat_service.py`
восстановлена байт-в-байт (sha `d75a9f07`), `git status` чистый, HEAD
`9b68c01e2`, кроме этого evidence-файла в worktree.