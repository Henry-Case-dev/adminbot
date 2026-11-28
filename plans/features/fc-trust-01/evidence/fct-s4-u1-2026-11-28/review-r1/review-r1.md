# Reviewer R1 — S4 U1 (FCT-023/501/702), линия FC-TRUST-01

- Дата: 2026-11-28. Reviewer правок продукта/тестов/карт не вносил.
- Кандидат: product `a0ae1ba05912694f6ced14a750e7959f1c880d56`; ветка `feat/fct-s4-u1-evidence-2026-11-28`;
  tip `423e0724aad4ba3f283f0e584802fbc8dc19957c` (после product — только evidence/docs).
- База: `55178d5bd` (2.58.265); ancestor true. Worktree кандидата чистый до и после.
- Контракт: `.../fct-s4-design-2026-11-28/s4-design.md` (sha `3afe7029…`) + `decisions.md` (D2).
- Evidence: `.../fct-s4-u1-2026-11-28/implementation.md`
  sha256 `1e2784ee4d772e1e974a59af81d70bbc6b8898538ac5f3c8686bc5c8d1f2bc59` (подтверждён),
  канонический коммит `437e8b325` — подтверждён.

## VERDICT: NEEDS_FIXES

Два блокирующих IN_SCOPE-дефекта в FCT-023 (доказательная сила формы публикации):
открытый пресс-релиз/интерпретация получают `supports/direct` (обход понижения на пути
primary-fetch), и обычная новость с путём `/news/YYYY/` ошибочно считается пресс-релизом
и понижается (подтверждено падением `confirmed → insufficient_evidence`).

## Проверено по пунктам

1. **FCT-501 (даты) — ок.** Поля `ClaimUnit.valid_from/valid_to/original_posted_at`,
   `ClaimEvidence.claim_valid_from/to`, `retrieved_at`, `original_posted_at`, `timezone`,
   `timestamp_source/confidence` аддитивны; неизвестное остаётся `None`/`""`/`unknown`
   (`test_unknown_dates_stay_unknown_never_now` — в т.ч. `now()` не подставляется);
   открытая страница: `meta["retrieved_at"]`, `published_at_source="page"`,
   `timestamp_confidence="high"` (`test_opened_page_fills_retrieved_at_and_high_confidence`).
   Период/оригинал идут из установленного envelope (`claim_period_*`, `original_published_at`).
2. **FCT-023 — дефекты (см. findings).** `publication_kind` — отдельная ось, `source_kind` не
   расширен (`test_source_kind_is_not_extended`); классификатор детерминированный по host/path,
   без лексикона и LLM. Но понижение силы не применяется на пути открытия страницы, а
   `/news/YYYY/` ошибочно трактуется как press-release.
3. **FCT-702 — ок (структурно).** `unverified_media` вычисляется только при фактических флагах
   медиа (`image_unchecked/vision_failed/image_not_analyzed/truncated`), сегменты — OCR-блоки +
   caption; часть помечается лишь при совпадении нормализованного текста с сегментом
   (`media_derived`), текстовая часть и чистый прогон — `False`; service добавляет ключ
   `unverified_media` в metadata части (аддитивно). Render-оговорка — U3.
4. **Вердикт/публикация не изменены вне FCT-023.** orchestrator +37/−1 — передача дат/медиа-флагов
   в `build_retrieval_plan` и два хелпера над `publication`; service +3 — один ключ в metadata;
   renderer/handlers/web/config/settings не тронуты; DDL 0; карты/`progress_scope`/`workflow_state`
   в diff отсутствуют. Изменение вердикта есть только через демоцию FCT-023 (это и есть дефекты).
5. **RED/контроль:** см. таблицу.
6. **Статусы:** FCT-501 = VERIFIED согласен. FCT-023/702 = REVIEW согласен (023 — тем более
   при найденных дефектах; 702 — остаётся render-side U3).

## Прогоны

| # | Проверка | Результат |
|---|---|---|
| 1 | `pytest tests/test_fc_trust_s4_evidence.py tests/test_fc_trust_verdict.py -q` | **50 passed** (13.74 s) |
| 2 | `test_fc_trust_retrieval`, `test_fc_trust_target`, `test_factcheck_p0_fc`, `test_factcheck_context_cfg06`, `test_factcheck_post_release_w1` | **191 passed** (13.31 s) |
| 3 | RED: база `55178d5bd` + новый тест | **26 failed** (совпадает с заявлением Builder) |
| 4 | Негативный контроль: `PUBLICATION_NON_DIRECT_KINDS = frozenset()` | **2 failed** (`press_release…`, `interpretation…`), 6 passed, 18 deselected; файл восстановлен, worktree чист |
| 5 | Независимый прогон `run_retrieval` (сниппет, тот же текст/источник) | eurekalert: `press_release/qualifies/indirect/insufficient`; **politico `/news/2024/…`: `press_release/qualifies/insufficient`**, politico `/story/2024/…`: `secondary_report/supports/indirect/confirmed` |
| 6 | Независимый прогон `run_retrieval` с `needs_primary_fetch` + открытие страницы | **eurekalert: `press_release/supports/direct/opened`**; politico `/news/2024/…`: `press_release/supports/direct/opened` |
| 7 | `classify_publication_kind` на реальных шаблонах | politico `/news/2024/…` → press_release; apnews `/article/…` и bbc `/news/articles/…` → journal_article; gov.uk `/government/news/…` → secondary_report; sec.gov `/news/press-release/…` → press_release (primary) |

## Findings

### RV-S4U1-01 — IN_SCOPE, blocking: открытый пресс-релиз/интерпретация даёт `supports/direct`
- **Источник:** FCT-023 acceptance (design §1/§4-U1): пресс-релиз (не официальный первичный) и
  интерпретация не дают прямой силы.
- **Где:** `services/factcheck_planner.py` — демоция выполняется только в проходе привязки
  поисковых кандидатов (`run.bound[key] = (ref, relevance.role, note)`); в проходе открытия
  страницы роль пересчитывается заново и пишется без проверки формы публикации:
  `run.bound[key] = (primary, relevance.role, "")` (~строка 3532).
- **Repro:** `RetrievalPlan(needs_primary_fetch=True)`, кандидат `https://www.eurekalert.org/news-releases/123`
  (source_kind=secondary), `fetch_text` отдаёт страницу с тезисом →
  `ClaimEvidence(publication_kind=press_release, opened=True, role="supports", strength="direct")`.
  Тот же URL без открытия даёт `qualifies/indirect`.
- **Ожидаемо:** `press_release` (не primary) и `interpretation` остаются `qualifies`/не `direct`
  и на открытом пути; официальный первичный релиз (primary) — `supports` (этот кейс понижать не нужно).
- **Фактически:** открытый пресс-релиз может дать `CONFIRMED` и опереться на модель как прямое
  подтверждение; оговорка `note` также теряется (в open-ветке note="").
- **Disposition:** применить ту же демоцию (и note) в ветке `fetch_primary_evidence`/привязки
  primary перед `run.bound[key]=...`; тест: открытый eurekalert остаётся qualifies, открытый
  sec.gov/government press-release остаётся supports.

### RV-S4U1-02 — IN_SCOPE, blocking: обычная новость `/news/YYYY/` трактуется как пресс-релиз
- **Источник:** FCT-023; форма публикации — пресс-релиз (вторичная упаковка заявления), а не
  датированный путь новостного раздела.
- **Где:** `services/search_aggregator.py`, `_PRESS_PATH_RE` содержит `news/\d{4}/`.
- **Repro:** одинаковый текст/источник, разница только в URL:
  `https://www.politico.com/news/2024/01/15/markets-fall` →
  `publication_kind=press_release(path:press_release)`, `role=qualifies`,
  `outcome=insufficient_evidence`;
  `https://www.politico.com/story/2024/01/15/markets-fall` → `secondary_report`,
  `role=supports`, `outcome=confirmed`.
- **Ожидаемо:** обычный новостной материал (Politico и аналогичные CMS `/news/2024/…`) остаётся
  `secondary_report` и сохраняет прямую силу; press_release — только реальные признаки релиза
  (PR-хосты, `/press-release(s)/`, `/newsroom/`, `/media-releases/`).
- **Фактически:** массовый класс обычных новостей понижается → возможен ложный
  `insufficient_evidence` вместо `supported` (регрессия поведения вердикта).
- **Disposition:** убрать `news/\d{4}/` из `_PRESS_PATH_RE` (или ограничить его релизными
  сегментами), добавить регрессионный тест на новостной URL.

### B-1 — BACKLOG_ONLY: `/article/`, `/articles/` → `journal_article`
`https://apnews.com/article/…` и `https://www.bbc.com/news/articles/…` классифицируются как
`journal_article` (`path:journal`). Сейчас это только метка (демоции нет), но в U3 она попадёт в
подпись «научная статья». Ожидаемо: `secondary_report`. Не блокирует текущий юнит, но требует
уточнения `_JOURNAL_PATH_RE` до U3.

### B-2 — BACKLOG_ONLY: комментарий «strength → indirect» не соответствует коду
В `run_retrieval` комментарий обещает понижение strength, но пересчитанный `relevance.strength`
не демотируется; для открытого пресс-релиза это даёт `direct` (см. RV-S4U1-01). После фикса #1
проверить инвариант `role=qualifies → strength!=direct` тестом.

## Ограничения доказательств

- Production effective-флаги и живой Telegram/LLM-прогон не проверялись (вне U1; S0/release).
- Широкий Builder-прогон (281/670) не перепрогонялся; проверены новый файл, `test_fc_trust_verdict`,
  5 обязательных файлов, RED на базе, мутация и два независимых retrieval-прогона.
- Демоция проверена на детерминированном retrieval-контуре (без LLM); влияние на финальный
  вердикт выводится из `outcome=CONFIRMED`/`supports`, а не из живого Analyst.
- Временный base-worktree создан штатно и удалён без `--force`; рабочее дерево кандидата чистое.

## Итог

`NEEDS_FIXES`: RV-S4U1-01 и RV-S4U1-02 — обязательны к исправлению и узкому re-review.
FCT-501 = VERIFIED; FCT-023/702 = REVIEW (023 нельзя поднимать до фикса).