# FCT-S4 U3 — публикация и подписи (Builder, 28.11.2026)

Ветка: `feat/fct-s4-u3-publication-2026-11-28`
База: выложенный **`cd2245fdbc50b764843aa1f6128cae824f054af7`** (2.58.266).
Продуктовый кандидат (до evidence-коммита):
**`718fe0a824522d68aa58605fc2b8ef1711e62534`**.

Контракт: `plans/features/fc-trust-01/evidence/fct-s4-design-2026-11-28/s4-design.md`
sha256 `3afe7029…` (§2.1/§3, §4/U3) + `decisions.md` (D2: `publication_kind` —
отдельная ось; U1 уже выложил `publication_kind`, `unverified_media`, даты,
`execution_status`/`execution_cause`).

Карта/`progress_scope.json`/`workflow_state.md` не редактировались; дельта — §7.

---

## 1. Что изменено

```
git diff cd2245fdb..HEAD --stat -- services tests/test_fc_trust_render.py
 services/factcheck_renderer.py     | 210 +++++++++++++++++++++++++++---
 services/search_aggregator.py      |   2 +-
 services/factcheck_orchestrator.py |  17 ++
 tests/test_fc_trust_render.py      | 338 +++++++++++++++++++++++++++++++++++++
```

> **ВНИМАНИЕ (выход за перечисленные файлы):** задание называло
> `factcheck_renderer.py` + `factcheck_prompts.py` (+ классификатор в planner).
> Дополнительно тронут `factcheck_orchestrator.py` (+17) — без него per-part
> оговорка физически не может быть «ровно у части»: он передаёт фактическую
> причину материала аддитивным `media_note` затронутой части и снимает общий
> медиа-текст из `Presentation.notice` (см. §1.3). Классификатор B-1 живёт в
> `search_aggregator.py` (там реально лежит `classify_publication_kind`, не в
> planner). `factcheck_prompts.py` **не менялся** — обоснование в §1.4.
> DDL/флагов/новых LLM-стадий нет; `FactcheckPresentation` не расширялась.

### 1.1 FCT-602/603/305/193 — технический статус в публикации

`services/factcheck_renderer.py`:

* **`execution_status=technical_unverified`** — заголовок «Проверка не
  завершена: …» по фактической причине. Приоритет: существующий точный
  `reason_code` реестра (`deadline_exceeded`/`provider_unavailable`/
  `source_missing`), иначе — `execution_cause`: `provider_error`,
  `provider_timeout`, `rate_limit`, `resource_limit`, `source_unreadable`,
  `source_extract_failed`, `cancelled`, `claim_unidentified`; пустая причина —
  «Проверка не завершена: техническая ошибка». «Недостаточно данных для
  проверки» в этом состоянии не показывается. Внутренние коды/ID не выводятся.
* **`partial`** — заголовок остаётся содержательным (supported/refuted/mixed/
  insufficient), подтверждённые части не трогаются; добавляется ровно одна
  короткая оговорка: «Проверено частично: часть пунктов осталась без проверки
  (<человеческая причина>) — это не опровержение.» Причина:
  `rate_limit → поисковый сервис ограничил частоту запросов` и т.п. (без ID).
* `budget_exhausted`/`resource_limit` больше не маскируется под «Недостаточно
  данных»: это отдельный технический заголовок/причина.
* `headline_code()` согласован с `_content`: технический статус →
  `technical:<reason>` / `technical:execution:<cause>`, `partial` →
  `verdict:<factual>`.

### 1.2 FCT-023 — подписи `publication_kind` (D2), без новых ссылок

`services/factcheck_renderer.py`:

* `_PUBLICATION_KIND_LABELS`: `preprint → препринт`, `journal_article →
  научная статья`, `press_release → пресс-релиз`, `secondary_report →
  пересказ`, `interpretation → авторская интерпретация`. Неизвестное — без
  подписи (renderer не выдумывает тип).
* Источник подписи — уже установленная ось `ClaimEvidence.publication_kind`
  (U1) через `verdict.claims`; новых запросов/классификаций/LLM нет.
  Подпись добавляется к цитате части и к строке «Источники:» (host/path
  остаются реальными, ссылки — только из evidence текущего прогона).
* Для `press_release`/`interpretation` рядом честная пометка «не прямое
  доказательство» — они не выглядят прямым подтверждением (роль/сила уже
  понижены evidence-слоем U1).

### 1.3 FCT-702 — `unverified_media` ровно у затронутой части

* Renderer: часть с `unverified_media=True` всегда показывается в разборе
  (даже при содержательном теле Writer'а) и несёт оговорку «(изображение не
  проверено — оговорка относится только к этому пункту)» рядом со СВОИМ
  текстом; незатронутые части оговорки не получают. Если оркестратор передал
  фактическую причину материала (`media_note`, из существующего
  `ClaimPublication.notice()`), показывается она (например, «распознавание ещё
  не готово»), а не общая фраза.
* Оркестратор: при наличии затронутых частей общий медиа-текст из
  `Presentation.notice` снимается (переносится в часть) — оговорка не
  дублируется и не становится публикационной. Если затронутых частей нет,
  прежняя общая оговорка сохраняется без изменений.

### 1.4 `factcheck_prompts.py` — не менялся (осознанно)

Требуемые design'ом правила («technical ≠ not found», «chat context — не
доказательство», «proposal ≠ adopted») в базовом каноне отсутствуют, а их
добавление меняет пинутые байты канона Аналитика/одиночного пути и эталон
`plans/docs/canon/architecture.md` — это отдельная операция с миграцией
промпта, не требуемая наблюдаемым контрактом U3: технический статус и подписи
целиком детерминированы серверным renderer'ом. Новых LLM-стадий/блоков не
вводилось; ограничение честно зафиксировано.

### 1.5 B-1 (FCT-023 backlog) — `/article(s)/` больше не журнальная статья

`services/search_aggregator.py`: из `_JOURNAL_PATH_RE` удалён `articles?`.
Теперь `apnews.com/article/…`, `bbc.com/news/articles/…`, `politico.com/news/
2024/…` — `secondary_report` («пересказ»), а journal_article остаётся только
по реальному признаку (журнальный домен, DOI/PubMed, `/doi/`, `/abstract/`,
`/pmc/`, `/pdf/`). Лексикон по содержанию не используется (owner §2.2).

## 2. RED / GREEN

Новый `tests/test_fc_trust_render.py` — **35 тестов**:
* 4 голдена: `technical_unverified` (заголовок ≠ «Недостаточно данных»),
  `partial` с подтверждённой частью, media-part, press-release label;
* все 9 `execution_cause` + generic + `complete+insufficient` контроль;
* 5 русских подписей форм публикации (часть и «Источники:»);
* per-part media: оговорка ровно в одной строке, тело Writer'а её не прячет,
  при проверенном медиа оговорки нет;
* egress: нет `ev-1`/`status_detail`/`reason_code`/`execution_*`/`provider_error`;
* B-1: apnews/bbc/politico → `secondary_report`, nature/doi/pubmed →
  `journal_article`, рендер новости как «пересказ» (не «научная статья»);
* plain-паритет.

| Прогон | База `cd2245fdb` | Кандидат `718fe0a82` | raw |
|---|---|---|---|
| `tests/test_fc_trust_render.py` | **25 failed / 10 passed** | **35 passed** | `raw/red-base-cd2245fdb.txt`, `raw/green-render.txt` |
| обязательные 8 файлов (render + s4_evidence + verdict + retrieval + p0_fc + context_cfg06 + post_release_w1 + target) | — | **281 passed** | `raw/green-mandated-eight.txt` |
| все 32 `tests/*factcheck*.py` + render + fc_trust_* + post_release + corrective + evol-style | — | **911 passed** | `raw/green-broad.txt` |

Примеры RED на базе (правильная причина падения):
* `technical_unverified`: заголовок `Подтверждается`/отсутствие технической
  фразы → `assert "Проверка не завершена: поиск недоступен" in ...` падает;
* `partial`: нет оговорки «Проверено частично»;
* подписи `publication_kind`: в цитате нет «препринт/научная статья/
  пресс-релиз…»;
* media: нет per-part оговорки;
* B-1: `apnews.com/article/…` → `journal_article` на базе.

## 3. Обратная совместимость и целостность

* `FactcheckPresentation`/`CheckedVerdict` не расширялись; renderer —
  потребитель уже выложенных полей.
* Структура публикации прежняя: заголовок → тело Writer'а → «По
  утверждениям:» (fallback/media-часть) → «Источники:» → оговорка.
* Ссылки по-прежнему только из `EvidenceMap` текущего прогона; подписи не
  добавляют URL.
* `source_kind`-подписи сохранены; `publication_kind` — дополнительная ось.
* Рендер/U3 других поверхностей, DDL, флаги, карты не тронуты.

## 4. Честные ограничения

1. `partial`-оговорка добавляется один раз; она не переписывает тело Writer'а
   (факты/формулировки не меняются).
2. Медиа-причина передаётся из существующего `ClaimPublication.notice()`; если
   у части нет `media_note` (например, прямой вызов renderer'а), показывается
   общая честная фраза «изображение не проверено…».
3. Подписи `publication_kind` доступны там, где ось реально заполнена
   (envelope/temporal-путь); legacy-ветка без claims подписи не выдумывает.
4. Промпт-правила из design (§4/U3) не добавлялись — см. §1.4; живой
   LLM/Telegram-прогон не выполнялся (live_when=preprod, вне текущего юнита).

## 5. Воспроизведение

```
# база (чистый worktree cd2245fdb) + tests/test_fc_trust_render.py кандидата:
python -m pytest tests/test_fc_trust_render.py -q      # 25 failed, 10 passed
# кандидат:
python -m pytest tests/test_fc_trust_render.py -q      # 35 passed
python -m pytest tests/test_fc_trust_render.py tests/test_fc_trust_s4_evidence.py \
  tests/test_fc_trust_verdict.py tests/test_fc_trust_retrieval.py \
  tests/test_factcheck_p0_fc.py tests/test_factcheck_context_cfg06.py \
  tests/test_factcheck_post_release_w1.py tests/test_fc_trust_target.py -q
                                                       # 281 passed
```

## 6. Дельта по строкам карты (предложение; карту не правил)

| req_id | было → стало | evidence.ref | остаток |
|---|---|---|---|
| FCT-602 | REVIEW → **REVIEW** (render-часть готова, нужен re-review) | §1.1/§1.3/§2 | живой Telegram/LLM-прогон — preprod |
| FCT-603 | REVIEW → **REVIEW** (технический статус не теряется в renderer) | §1.1/§2 | — (deterministic-часть закрыта) |
| FCT-305 | REVIEW → **REVIEW** (`resource_limit` — отдельная причина, не «не найдено») | §1.1/§2 | сравнение скорости/объёма запросов — вне U3 |
| FCT-702 | REVIEW → **REVIEW** (per-part оговорка реализована) | §1.3/§2 | живой media-прогон — preprod |
| FCT-023 | REVIEW → **REVIEW** (русские подписи + B-1) | §1.2/§1.5/§2 | «интерпретация по смыслу» — U1-граница |
| FCT-193 | REVIEW → **REVIEW** (технический мусор не публикуется, характер сохранён) | §1.1/§1.4/§2 | — |

## 7. Артефакты `raw/`

`red-base-cd2245fdb.txt` (25 failed/10 passed на базе), `green-render.txt`
(35 passed), `green-mandated-eight.txt` (281 passed), `green-broad.txt`
(911 passed).
