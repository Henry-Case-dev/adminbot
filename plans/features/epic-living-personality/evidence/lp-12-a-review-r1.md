# LP-12-A — SOCIAL-CORE-DVACH: независимое ревью r1

**Вердикт: APPROVED_FOR_RELEASE_PREPARATION**

- Кандидат: `76596c8aa7717d78788927459f220f69862b9790` (parent `e07b5955a`, production 2.58.278).
- Дельта: 12 файлов, `+2142/−1` — `services/social_sources/{__init__,contract,dvach}.py` (39/214/924), `services/web_content_extractor.py` (53 изменённых, −1), `tests/test_social_sources_dvach.py` (546), `tests/test_social_sources_fetch_article.py` (172), 6 фикстур `tests/fixtures/social_sources/*`.
- Ревью независимое, read-only: deploy/SSH/push не выполнялись; продуктовые, тестовые и общие plan-файлы не редактировались; временный base-worktree удалён; worktree кандидата чист.
- Worktree кандидата: `...\worktrees\c742e4de9e92c489\lp-12-a-social-core-dvach-e212e4c74747-4d0a59c6`.

## 1. Контракт `services/social_sources/contract.py`

Проверено по факту, не по описанию Builder:

- Статусы строго `ok|partial|unsupported|error` (`STATUS_*`, `STATUSES`); полнота `complete|partial|unknown`; операции `search|read|browse`.
- `SocialError` — frozen dataclass `code/stage/reason/retryable/upstream_code`; `to_dict()` **не** печатает `upstream_code`, если он `None` (unknown не притворяется нулём).
- `SocialHit`/`SocialBatch`/`SocialResult` — новые dataclass-контракты, не второй `SearchHit`/`SearchBatch`/`EvidenceBundle`: `services/search_aggregator.py`, `services/mca_retrieval_context.py`, tool-схемы не тронуты. `__init__.py` реэкспортирует только контракт, адаптер не подключён к tool canon.
- Missing ≠ 0: `to_dict()` отдаёт `engagement/author/published_at/parent_id/thread_id` как `None`; независимая проба `_post_hit` с отсутствующими полями дала `engagement=None, published_at=None, parent_id=None, author=None`, а с реальными `likes:0, views:0` — `{'likes': 0, 'views': 0}` (истинный ноль сохранён). `timestamp:0` → `published_at=None` (нереальная дата, не 1970).
- `SocialResult.ok` = `ok|partial`; фабрики `from_batch`/`unsupported`/`error`. Форма нормализуема в будущий `SearchHit` (platform/url/title/text/published_at/engagement/parent), без второго источника истины.

## 2. Адаптер `services/social_sources/dvach.py`

- **Доски.** `GET /api/mobile/v2/boards` через `SafeFetcher.fetch_json(trusted=False)`; TTL-кэш 3600 с под `asyncio.Lock`, `force_refresh`; `info`/`info_outer` очищаются структурно; `category`/`info_outer` → `extra`; запись без валидного `id` пропускается с `board_skipped:missing_id` → `partial`.
- **Тред.** `after/{board}/{thread}/{thread}` + `info/{board}/{thread}` параллельно (`asyncio.gather`) через `fetch_text(trusted=False)`; `_upstream_error`: `-3` → `not_found`, `429/-429` → `rate_limited`, прочее → `upstream_error`; битый JSON → `invalid_response`; недоступный info → `partial` + `thread_info_unavailable:<code>`; пустой `posts` → `empty_thread`; `info.thread.posts > len(hits)` → `thread_truncated_by_server`.
- **Пост.** `GET /api/mobile/v2/post/{board}/{num}`; `-3` → `not_found`.
- **Обзор доски.** `index.json` (профиль 4 МБ / 25 с) и `catalog.json` (12 МБ / 45 с) — size-aware профили; `_thread_hit` корректно разбирает живой index (top-level `thread_num` + вложенный OP в `posts`) и catalog (top-level `num/subject/comment`).
- **Сообщения/даты/родители/границы.** `publication_id=num`, `thread_id`, `parent_id` (`parent<=0` → `None`), `published_at` — ISO-8601 UTC из `timestamp`; URL поста `/{board}/res/{thread}.html#{num}` (OP — без фрагмента); вложения только `attachments_count`, содержимое `files[].path` не читается.
- **HTML.** `html.parser.HTMLParser` (`convert_charrefs=False`) с `_SKIP_TAGS` (`script/style/noscript/template/iframe/object/embed/svg/canvas`) и счётчиком глубины: содержимое script/style не попадает в текст; `<a href="...#N">` без текста → `>>N`; фикстура доказывает отсутствие `aiNavInit`/`do-not-leak`/`pic.jpg`/`/src/`.
- **HTTP/безопасность.** Импортов `httpx`/`subprocess`/`shell`/`os.system` в пакете нет (grep чист); весь HTTP — только `SafeFetcher.fetch_json`/`fetch_text` с `trusted=False`. `search`/`archive` — честный `unsupported` без сети (тест: `fetcher.calls == []`); постинг/капча/лайки/passcode/скачивание вложений отсутствуют.

## 3. Хост-хук `services/web_content_extractor.py`

- Ветка стоит в начале `extract_document()` (`:466-467`) до каскада; `_extract_dvach_document()` (`:553-584`) вызывает `DvachAdapter.read_url`, рендерит markdown, отдаёт `_finalize_document(provider="dvach", published_at=OP, ...)`; ошибка/`unsupported` → `WebContentExtractionFailedException(safe_error=SocialError)`.
- Адаптер ленивый и использует **тот же** `SafeFetcher` (`_get_social_adapter`, `:421-426`); `close()` отцепляет адаптер и закрывает общий fetcher (`:714-723`), утечки владения нет.
- **Точка интеграции выбрана правильно.** `fetch_article` сначала вызывает `extract_document` (`tool_router.py:3987-3994`), а `extract()` делегирует в `extract_document` (`web_content_extractor.py:442-443`). Хук только в `extract()` НЕ покрыл бы `fetch_article`; размещение в `extract_document()` — единственная корректная точка и покрывает оба входа. Формулировка плана «hook in `extract()`» неточна, отклонение обосновано.
- **JSON-форма/семантика не изменились.** `services/tool_router.py` в дельте отсутствует. Успех: `status/url/source_id/chars/truncated/markdown[,title]`, `chars=len(delivered)`, `truncated=bool(remainder)`, `total_chars`/`extraction_ceiling` — из прежнего `_finalize_document`. Ошибка: `{status:"error", error:"extract_failed", reason, retryable, url, source_id[, safe_error_code]}` — прежний обработчик `WebContentExtractionFailedException`; `destination_blocked` отображается в `reason="destination_blocked"`.
- Канон/настройки/UI: `tool_schemas.py`, `param_catalog.py`, `capability_registry.py`, `web/*` в дельте отсутствуют.

## 4. Тесты

- `pytest tests/test_social_sources_dvach.py -q` → **37 passed**; `..._fetch_article.py` → **6 passed**; `tests/test_web_content_extractor.py` → **25 passed**; совместно **68 passed**.
- Фикстуры покрывают OP/ответ/вложенную цитату/удалённый пост/битый пост (без `num`), серверное усечение, пустой тред; доски с script/style; catalog/index; unknown≠0.
- Контролируемые отказы типизированы: 404 `code -3` → `not_found`, 429 → `rate_limited`, timeout → `safe_fetch_timeout`, `destination_blocked`, `invalid_response`, `empty_thread`; `fetch_article` не бросает и возвращает JSON-ошибку (missing thread, destination_blocked, timeout).
- 2ch **не** уходит в облако: `_extract_trafilatura/_extract_tavily/_extract_exa` замоканы на `AssertionError`, `cloud_calls == []`; отдельный тест проверяет, что `extract()` и `extract_document()` тоже идут через dvach.
- Оракул независим: неверная реализация (облачный вызов, `0` вместо `None`, утечка script/style, чужой URL) падает на конкретных assert'ах. Удалённых/ослабленных тестов нет — только новые файлы.

## 5. Предсуществующие падения 668/674

- В кандидате: `pytest tests/test_tool_chains_round1026.py tests/test_memory_lookup_round1026.py` → **2 failed / 92 passed**, оба `assert len(pc.REGISTRY) == 668`, фактически **674**.
- Воспроизведено на базе `e07b5955a` в отдельном временном worktree: те же **2 failed / 92 passed**, фактически **674**.
- Blob `services/param_catalog.py` идентичен base и кандидату (`d14365b`); оба теста и `param_catalog.py` в дельте отсутствуют. Вывод: падения **предсуществующие и не связаны** с LP-12-A. Временный worktree удалён.

## 6. Живая проба — независимая проверка

Выполнены 4 read-only GET с рабочей станции (не VPS), Python/urllib:

- `GET /api/mobile/v2/boards` → **158** досок, `ai` = «Искусственный интеллект», `info` непустой у **83** (совпадает с заявленным).
- `GET /api/mobile/v2/info/ai/299474` → `result=1`, `thread.posts=1499`.
- `GET /api/mobile/v2/after/ai/299474/299474` → **1500** постов, первый `num=299474` (OP включён), последний `1766519`; размер **1.42 МБ** (< профиля 12 МБ).
- `GET /ai/index.json` → **20** тредов, top-level `thread_num` + вложенный OP; `GET /ai/catalog.json` → **202** треда, размеры **0.21 МБ** и **1.73 МБ** (< профилей).

Заявление Builder (158 досок / тред 299474 1500 постов / index 20 / catalog 202) подтверждено и задокументировано в `plans/workflow_state.md` с явной пометкой «live workstation probe». **Ограничение:** проба с рабочей станции, не с VPS; доступность `2ch.su` с целевого Linux-хоста не проверена (план это честно фиксирует; отсутствие probe не блокирует слайс).

## 7. Гигиена объёма

- `requirements.txt`/`pyproject.toml` не менялись; новых pip-зависимостей нет (dvach — stdlib + `services.safe_fetch`).
- Нет изменений `media/`, настроек, промптов, канона инструментов, UI, памяти/БД.
- Ровно 12 связанных файлов, посторонних правок/удалений нет. `git diff --check e07b5955a 76596c8aa` → **0**; `python -m compileall` по пакету, экстрактору и новым тестам → **0**.

## Findings (все non-blocking, не влияют на вердикт)

| ID | Severity | Expected | Actual | Impact |
|---|---|---|---|---|
| R1-LP12A-F1 | code-quality | Нет неиспользуемых импортов | `contract.py:22` импортирует `field`, но не использует | Косметика, без runtime |
| R1-LP12A-F2 | future-slice | `read_post` без явного thread знает тред | `dvach.py:582-585` берёт `thread_id` из `parent`; для вложенного ответа это не OP | В этом слайсе `read_url` вызывает только `read_thread`; путь недостижим. Учесть в LP-12-B |
| R1-LP12A-F3 | hardening | script/style не дают текста при любом HTML | Самозакрытый `<script/>`/`<style/>` (невалидный HTML) пропускает следующий текст; исполнения нет, реальный 2ch отдаёт парные теги | Низкий риск, не блокер |
| R1-LP12A-F4 | semantics | 0 вложений ≠ unknown | `_files_count` (`dvach.py:697-702`) отображает `0` в `None` | Только метаданные вложений, не engagement-поле |

## Сборка 2.58.279 — что нужно

1. Кандидат `76596c8aa` и уже одобренный test-chat registry `f3a916b56` **оба** имеют parent `e07b5955a` → чистое объединение.
2. Собирать на линии релиза `e07b5955a`, **не** на canonical master `c7134e9a5`: у master другая кодовая линия (`param_catalog.REGISTRY` 582 против 674 на release/base); сборка поверх master откатит релизный код. Дополнительно действует R1-F1 test-chat-ревью (ручная склейка секции AGENTS.md); LP-12-A `AGENTS.md` не трогает.
3. После объединения: bump `2.58.279`, затем повторно прогнать `tests/test_social_sources_dvach.py` (37), `..._fetch_article.py` (6), `test_web_content_extractor.py` (25), `tests/test_test_environment_registry.py` (3), `git diff --check`, `compileall`.
4. Два падения 668/674 останутся предсуществующими и не должны приписываться этому слайсу; если релизный гейт требует зелёного прогона — обновить устаревшие assert'ы 668→674 отдельной механической правкой.

## Воспроизведение (фактические команды)

```
# worktree кандидата, venv C:\Code\Python\adminbot\.venv
python -m pytest tests/test_social_sources_dvach.py -q            # 37 passed
python -m pytest tests/test_social_sources_fetch_article.py -q    # 6 passed
python -m pytest tests/test_web_content_extractor.py -q           # 25 passed
python -m pytest tests/test_tool_chains_round1026.py tests/test_memory_lookup_round1026.py -q  # 2 failed, 92 passed (668 vs 674)
python -m compileall -q services/social_sources services/web_content_extractor.py tests/test_social_sources_dvach.py tests/test_social_sources_fetch_article.py  # 0
git diff --check e07b5955a 76596c8aa                              # 0
# base e07b5955a, temp worktree: те же 2 failed / 92 passed (668 vs 674); worktree удалён
# live read-only (workstation): boards 158 / info 1499 / after 1500 incl OP / index 20 / catalog 202; sizes 1.42/0.21/1.73 MB
```