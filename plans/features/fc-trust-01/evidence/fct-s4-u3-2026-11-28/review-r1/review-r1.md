# Reviewer R1 — S4 U3 (публикация и подписи), линия FC-TRUST-01

- Дата: 2026-11-28. Reviewer правок продукта/тестов/карт не вносил.
- Кандидат: product `718fe0a824522d68aa58605fc2b8ef1711e62534`; ветка `feat/fct-s4-u3-publication-2026-11-28`;
  tip `266c9d381d5b1a0dc594b042e91284042d15d32e` (после product — только evidence).
- База: `cd2245fdb` (2.58.266); ancestor true. Worktree чистый до/после; мутация восстановлена.
- Контракт: `.../fct-s4-design-2026-11-28/s4-design.md` + `decisions.md`.
- Evidence: `.../fct-s4-u3-2026-11-28/implementation.md`
  sha256 `dd995223a9760164bedee68ff2116f65e01d073b1947c9a336402c2a3f962e1d` (подтверждён),
  коммит `124e362db` — подтверждён.

## VERDICT: APPROVED_FOR_RELEASE_PREPARATION

Блокирующих findings нет. Render-часть 602/603/305/702/023/193 реализована и проверена;
B-1 закрыт; prompts не тронут; структура публикации и источники — прежние.

## Проверено

1. **technical/partial.**
   - `technical_unverified`: заголовок из `_EXECUTION_TECHNICAL_HEADLINE` по `execution_cause`
     (9 причин + generic «техническая ошибка»), «Недостаточно данных для проверки» отсутствует,
     внутренние токены (`provider_error`, `execution_cause`, `reason_code`, `status_detail`,
     `ev-1`) не публикуются (тесты + `visible_text`).
   - `partial`: содержательный заголовок по factual, подтверждённое тело сохраняется, ровно одна
     оговорка «Проверено частично: … (человеческая причина) — это не опровержение.»;
     `complete + insufficient` по-прежнему даёт «Недостаточно данных для проверки».
2. **publication_kind.** Русские подписи из `_PUBLICATION_KIND_LABELS`; `press_release` и
   `interpretation` помечены «— не прямое доказательство»; источник подписи — только
   `ClaimEvidence.publication_kind` текущего coverage (`_publication_kind_by_url`), новых запросов
   и угадываний нет; ссылки по-прежнему только из `EvidenceMap` (`_sources_rows`/`_part_bindings`).
3. **FCT-702.** Per-part: оговорка выводится только у part с `unverified_media=True`, тело её не
   прячет (`bindings = [b for b in bindings_all if b[5]]` при непустом теле), текстовая часть не
   помечается; при `unverified_media=False` оговорки нет. Orchestrator: `media_note` части =
   `publication.notice()`, общий `_notice` снят, если флаг принадлежит части.
4. **B-1.** Независимый прогон `classify_publication_kind`:
   `apnews.com/article/…`, `bbc.co.uk/news/articles/…`, `politico.com/news/2024/…` →
   `secondary_report`; `nature.com/articles/…`, `doi.org/…`, `pubmed…` → `journal_article`;
   `sec.gov/newsroom/press-release…` → `press_release` (primary); `eurekalert` → `press_release`;
   `/opinion/…` → `interpretation`.
5. **Нет откатов.** Продуктовых файлов 3: renderer (+188/−22), orchestrator (+17), aggregator (1/1);
   `factcheck_prompts.py`, `handlers`, `web`, `config/settings.py` не менялись; DDL 0;
   карты/`progress_scope`/`workflow_state`/`requirements-map` в diff отсутствуют. Формат публикации
   (заголовок/абзац/части/источники/notice) сохранён; изменения аддитивны (новые подписи/оговорки).

## Прогоны

| # | Проверка | Результат |
|---|---|---|
| 1 | `test_fc_trust_render.py` + `test_fc_trust_s4_evidence.py` + `test_fc_trust_verdict.py` | **90 passed** (13.73 s) |
| 2 | `test_fc_trust_retrieval.py` + `test_factcheck_p0_fc.py` | **107 passed** (9.80 s) |
| 3 | RED: база `cd2245fdb` + новый `test_fc_trust_render.py` | **25 failed, 10 passed** (совпадает с Builder) |
| 4 | Негативный контроль: отключён показ media-части при непустом теле (`bindings = []`) | **1 failed** (`test_body_does_not_hide_part_caveat`), 34 passed; файл восстановлен |
| 5 | Классификатор (B-1) | см. п.4 выше — все кейсы ожидаемые |

## Findings

### RV-S4U3-01 — BACKLOG_ONLY: `media_note` может смешать неродственные оговорки входа
`publication.notice()` склеивает все `_notice_parts()`: не только медиа-оговорку, но и
`ambiguous_no_text_claim` («Не понял, какое изображение проверять…») и `album_incomplete`.
Оркестратор переносит весь текст в `media_note` затронутой части и очищает общий `_notice`.
Для реального медиа-кейса это допустимо, но при совпадении с ambiguous/album оговорка окажется
в чужой строке. На вердикт не влияет, встречается редко; уточнить отбор по `notice_reason()`
(только медиа-причины) в следующем касании. Не блокирует.

### Наблюдение (не finding)
Интеграционный путь `media_note` (оркестратор → part) отдельным тестом не покрыт: renderer-тесты
проверяют fallback `_MEDIA_PART_NOTE`, а не текст из `publication.notice()`. Код простой и
аддитивный; логика проверена чтением, но интеграционную регрессию стоит закрепить тестом.

## Статусы строк

- **602 (partial), 603 (technical basis), 305 (техническая причина), 702 (render-side),
  023 (подписи + B-1), 193 (technical/mixed wording)** — render-часть закрыта и подтверждена
  тестами/независимыми прогонами. Согласен, что строки остаются **REVIEW** из-за обязательного
  живого/preprod-прогона публикации (Telegram-рендеринг в реальном чате) и приёмки U-строк
  Orchestrator'ом; FCT-702 дополнительно ждёт реального медиа-кейса. Инженерных блокеров в этой
  части нет.

## Ограничения доказательств

- Telegram-рендеринг проверен текстовым уровнем (`render_factcheck`/`render_plain`), без живого
  чата; Playwright/Browser Use неприменимы (нет веб-маршрута публикации в этом репозитории).
- Широкие наборы Builder'а (378/876) не перепрогонялись; проверены render/evidence/verdict,
  retrieval, p0_fc, RED на базе, мутация и классификатор B-1.
- Production effective-флаги не проверялись (S0/release).
- Временный base-worktree создан штатно и удалён без `--force`; рабочее дерево кандидата чистое.

## Итог

`APPROVED_FOR_RELEASE_PREPARATION`; RV-S4U3-01 — backlog, не блокирует. Статусы 602/603/305/702/
023/193 — REVIEW (живой/preprod прогон), render-часть закрыта.