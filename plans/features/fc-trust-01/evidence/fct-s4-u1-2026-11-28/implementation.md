# FCT-S4 U1 — доказательства и даты (Builder, 28.11.2026)

Ветка: `feat/fct-s4-u1-evidence-2026-11-28`
База: выложенный **`55178d5bd1c7f21f2c4966195df7cb7a93096503`** (2.58.265).
Продуктовый кандидат (до evidence-коммита):
**`282151269852c57c916e8fd26f2bffd00747fad8`** (после review r1 fix; исходный
кандидат `a0ae1ba05`, §4.1).

Контракт: `plans/features/fc-trust-01/evidence/fct-s4-design-2026-11-28/s4-design.md`
sha256 `3afe7029…` (§2.1–§2.4, §4/U1) + `decisions.md` (D2: `publication_kind` —
отдельная ось на `ClaimEvidence`, `source_kind` не расширяется).

Карта/`progress_scope.json`/`workflow_state.md` не редактировались; дельта — §7.

---

## 1. Что изменено

```
git diff 55178d5bd..HEAD --stat -- services handlers web config
 services/factcheck_planner.py      | 173 +++++++++++++++++++++++++++++++++++--
 services/search_aggregator.py      |  72 +++++++++++++++
 services/temporal_factcheck.py     |  40 ++++++--
 services/factcheck_orchestrator.py |  38 ++++++-
 services/factcheck_service.py      |   3 +
```

> **ВНИМАНИЕ (выход за список файлов задания):** задание перечисляло
> planner/aggregator/temporal. Дополнительно тронуты два места, без которых
> данные физически не доходят до контракта:
> * `factcheck_orchestrator.py` (+38) — передаёт в `build_retrieval_plan`
>   `claim_valid_from/to`, `original_posted_at`, `media_unverified`,
>   `media_segments` (только чтение уже разрешённых `envelope`/`publication`);
> * `factcheck_service.py` (+3) — `unverified_media` в метаданные части
>   вердикта (per-part флаг; рендер не тронут).
> Оба изменения аддитивны, U3/renderer не затронуты, DDL/флагов/LLM нет.

### 1.1 FCT-023 — `publication_kind` (D2), `source_kind` не меняется

`services/search_aggregator.py`: `classify_publication_kind(url) -> (kind, basis)` —
только host/path метаданные, без сети и LLM:

| значение | признаки (примеры) |
|---|---|
| `preprint` | arxiv.org, medrxiv, biorxiv, ssrn, researchsquare, preprints |
| `journal_article` | doi.org, pubmed/ncbi, nature, science, cell, sciencedirect, springer, wiley, tandfonline, sagepub, jamanetwork, nejm, bmj, thelancet, plos, frontiersin, mdpi; path `/doi/`, `/article/`, `/abstract/` |
| `press_release` | eurekalert, prnewswire, businesswire, globenewswire, newswise, prweb; path `/press-release(s)/`, `/newsroom`, `/media-release(s)/` (датированный `/news/YYYY/` — обычная новость, см. §5 RV-S4U1-02) |
| `interpretation` | path `/opinion`, `/commentary`, `/analysis`, `/editorial`, `/viewpoint`, `/blog` |
| `secondary_report` | обычная http-страница (дефолт для URL) |
| `unknown` | нет URL / не http |

`PUBLICATION_KINDS` — закрытый набор; `basis` — короткая метка
(`host:preprint`, `path:journal`, `default:secondary_report`, `no_url`).
Четыре `source_kind` не изменены (проверено тестом: arXiv остаётся `research`,
gov — `primary`).

**Влияние на доказательность** (не только подпись): при привязке evidence
(`run_retrieval`) `press_release` (если `source_kind != primary`) и
`interpretation` понижаются с `supports/contradicts` до `qualifies`
(`strength → indirect`) с честной пометкой в `note` — **на обоих путях
привязки** (поисковый сниппет и открытая страница; review r1 RV-S4U1-01, §5).
Пресс-релиз собственного
официального источника (`.gov` newsroom) остаётся первичным `supports` —
это зафиксировано тестом. `ClaimEvidence.publication_kind/basis` заполняются
в `_finalize_claim`; evidence-строки `temporal_factcheck` несут те же поля.

### 1.2 FCT-501 — раздельные поля времени, unknown остаётся unknown

`ClaimUnit`: `valid_from`, `valid_to`, `original_posted_at` (аддитивно).
`ClaimEvidence`: `claim_valid_from`, `claim_valid_to`, `retrieved_at`,
`original_posted_at`, `timezone`, `timestamp_source`, `timestamp_confidence`.
`as_dict()` расширен аддитивно.

Заполнение — только фактически доступное:
* `claim_valid_from/to` и `original_posted_at` — из уже установленного предмета
  (`envelope.claim_period_from/to`, `envelope.original_published_at`),
  передаются orchestrator'ом в `build_retrieval_plan`; нет значения → `None`;
* `retrieved_at` — фактический момент fetch (`fetch_primary_evidence` пишет
  `meta["retrieved_at"]`), у неоткрытого сниппета — `None`;
* `published_at`/`date_status` не менялись (unknown → `None`/`"unknown"`);
* `timestamp_source` — `provider|page|planner_fetch|…`; `timestamp_confidence` —
  детерминированная карта (`json_ld/html_meta/page/planner_fetch → high`,
  `html_time/url_path/provider → medium`, иначе `unknown`);
* `timezone` — `ClaimUnit.timezone` (уже существующий детерминированный
  text-резолвер); нет пояса → `""`.
**`now()`/текущий год никогда не подставляются** ни в `published_at`, ни в
`claim_valid_*`, ни в `original_posted_at`.

### 1.3 FCT-702 — `unverified_media` только у затронутой части

`ClaimUnit.unverified_media` + `ClaimEvidence.unverified_media` (структурный
флаг); метаданные части вердикта получают его через `merge_claim_coverage`
(`unverified_media` в `parts[]`, рендер не менялся).

Источник факта — только фактическое медиа-состояние публикации
(`orchestrator._media_unverified`: `image_unchecked|vision_failed|
image_not_analyzed|truncated`). Затронутыми считаются части, чей текст
происходит из caption/OCR-сегментов (`_media_segments`), которые реально
вошли в материал; текстовая часть не помечается. Публичная оговорка остаётся
как была (U3).

## 2. RED / GREEN

Новый `tests/test_fc_trust_s4_evidence.py` — **31 тест** (26 исходных + 5 на review r1):
* классификатор: 13 URL-кейсов на все значения + closed set;
* **RV-S4U1-02**: датированный новостной путь (`politico.com/news/2024/…`) —
  `secondary_report`, не `press_release`, и сохраняет `supports`/`CONFIRMED`;
  `politico.com/story/2024/…` — тот же класс;
* `source_kind` не расширен (4 прежних значения + строка evidence несёт обе оси);
* press release / interpretation не дают `supports/direct`; официальный
  первичный релиз — даёт; **негативный контроль**: при снятом
  `PUBLICATION_NON_DIRECT_KINDS` пресс-релиз снова `supports/direct`
  (мутация «press_release → direct» ловится);
* **RV-S4U1-01**: открытая страница пресс-релиза (eurekalert, secondary) даёт
  ровно `opened=True, role="qualifies", strength="indirect"`, note сохранён,
  `outcome != CONFIRMED`; открытый официальный релиз `.gov` — `supports/direct`;
* время: план/evidence несут период и оригинал; **мутация «now() вместо
  unknown»** — все неизвестные даты обязаны быть `None`/`unknown`;
  открытая страница заполняет `retrieved_at` и `timestamp_confidence=high`;
  evidence-строка temporal несёт те же поля (`timestamp_source=provider`,
  `confidence=medium`);
* медиа: helper-ы из фактического состояния; помечена только
  caption/OCR-часть; текстовая часть и прогон без unverified media — нет.

| Прогон | База `55178d5bd` | Кандидат `a0ae1ba05` (до r1 fix) | Кандидат `282151269` (после r1 fix) | raw |
|---|---|---|---|---|
| `tests/test_fc_trust_s4_evidence.py` (текущий файл, 31) | **31 failed** | **3 failed / 28 passed** | **31 passed** | `raw/red-base-55178d5bd.txt`, `raw/review-red-a0ae1ba05.txt`, `raw/green-evidence-r1fix.txt` |
| обязательные 7 файлов (evidence + verdict + retrieval + target + p0_fc + context_cfg06 + post_release_w1) | — | 241 passed (26-тестовый файл) | **246 passed** | `raw/green-mandated-seven-r1fix.txt` |
| acceptance + orchestrator/handlers/attribution/gate/renderer/service/corrective/evol-style/fc-r1/admission | — | 378 passed | **378 passed** | `raw/green-adjacent-r1fix.txt` |
| все 32 `tests/*factcheck*.py` + evidence + verdict + retrieval + target + post_release + corrective + evol-style | — | 871 passed | **876 passed** | `raw/green-broad-r1fix.txt` |

## 3. Обратная совместимость

* `ClaimUnit`/`ClaimEvidence` — только новые поля с дефолтами; позиционные
  конструкторы и `as_dict()` старых ключей работают.
* `build_claim_units`/`build_retrieval_plan` — новые keyword-only параметры с
  дефолтами (старые вызовы не меняются).
* `source_kind`, `published_at`, `date_status`, `evidence_version` — семантика
  прежняя; `publication_kind` — новая отдельная ось.
* Рендер/`FactcheckPresentation`/`ClaimPublication.notice` не тронуты (U3).

## 4. Честные ограничения

1. `interpretation` определяется по URL-маркеру (path), а не по смыслу текста:
   авторская интерпретация без такого маркера останется `secondary_report`
   (владелец запрещает решения по словам — owner §2.2; `assertion_type=opinion`
   остаётся passage-осью).
2. Понижение силы для `press_release` ограничено неофициальными источниками:
   собственный релиз `.gov/.edu` остаётся первичным. Это осознанная граница,
   зафиксированная тестом (в т.ч. на открытом пути).
3. `timezone` берётся из уже существующего text-резолвера `ClaimUnit`;
   `envelope.date_timezone` в evidence не смешивается с ним (отдельный остаток
   на будущее, если потребуется).
4. `unverified_media` ставится только по caption/OCR-сегментам, реально
   вошедшим в материал. Если при нераспознанном изображении в тезисе нет
   медиа-сегмента, помечать нечего — публичная оговорка остаётся прежней
   (U3 решит её per-part показ).
5. Публичные подписи `publication_kind` и per-part оговорка — U3.
6. B-1 из review r1 (`/article/`, `/articles/` → `journal_article` для
   apnews/bbc) сознательно **не** менялся: это BACKLOG_ONLY, не входит в
   blocking-скоуп и требует уточнения `_JOURNAL_PATH_RE` отдельно до U3.

## 5. Review r1 fix (RV-S4U1-01, RV-S4U1-02)

Оба findings — IN_SCOPE, FCT-023. Исправлено узко, без расширения скоупа;
рендер/U3, DDL, флаги, карты не тронуты.

### RV-S4U1-01 — открытый пресс-релиз обходил демоцию

Причина: демоция жила только в проходе привязки поисковых сниппетов; ветка
`fetch_primary_evidence` пересчитывала `_relevance_for(primary, claim)` заново и
писала `run.bound[key] = (primary, relevance.role, "")` — без проверки формы,
note терялся.

Фикс (`services/factcheck_planner.py`):
* единая точка `_non_direct_publication(ref, relevance)` + `_bound_role(ref,
  relevance) -> (role, note)`; применяется **и** в проходе сниппетов, **и** в
  ветке открытия страницы (перед `run.bound[key] = …`), note идёт в bound и
  далее в evidence;
* `_finalize_claim`: `strength` выводится из **эффективной** роли привязки —
  `qualifies → indirect`, `supports/contradicts + opened → strength relevance`
  (иначе `indirect`). Инвариант `role=qualifies ⇒ strength != "direct"`
  (B-2 приведён в соответствие с кодом).

Литеральные тесты (падают на `a0ae1ba05`, проходят на `282151269`):
* `test_opened_press_release_stays_qualifies` — eurekalert + `needs_primary_fetch`
  + открытая страница: `opened=True`, `role="qualifies"`, `strength="indirect"`,
  note содержит «пресс-релиз», `outcome != CONFIRMED`;
* `test_opened_official_press_release_stays_supports` — `.gov` newsroom:
  `opened=True`, `role="supports"`, `strength="direct"`.

RED на `a0ae1ba05`: `assert 'supports' == 'qualifies'` (фактически
`supports/direct`, как в repro ревьюера). GREEN: оба проходят.

### RV-S4U1-02 — обычная новость `/news/YYYY/` считалась пресс-релизом

Причина: `_PRESS_PATH_RE` содержал `news/\d{4}/` → `politico.com/news/2024/…`
получал `press_release` и понижался, а `/story/2024/…` — нет (регрессия
вердикта на массовом классе новостных URL).

Фикс (`services/search_aggregator.py`): удалён ложный паттерн; пресс-релиз —
только реальные признаки (`press-release(s)`, `newsroom`, `media-release(s)`,
PR-домены). Лексикон по содержанию не используется (owner §2.2).

Литеральные тесты (падают на `a0ae1ba05`, проходят на `282151269`):
* `test_ordinary_news_path_is_not_press_release[politico /news/2024/…]` —
  `kind == "secondary_report"`, `basis == "default:secondary_report"`;
* `test_ordinary_news_path_is_not_press_release[politico /story/2024/…]` — то же;
* `test_news_url_keeps_confirmed_outcome` — `/news/2024/…`: `role="supports"`,
  `outcome == CONFIRMED` (без фикса было `qualifies`/`insufficient_evidence`).

RED на `a0ae1ba05`: `assert 'press_release' == 'secondary_report'` и
`insufficient_evidence != CONFIRMED`.

## 6. Воспроизведение

```
# база (чистый worktree 55178d5bd) + текущий test_fc_trust_s4_evidence.py:
python -m pytest tests/test_fc_trust_s4_evidence.py -q      # 31 failed
# кандидат a0ae1ba05 + текущий тест-файл (RED review r1):
python -m pytest tests/test_fc_trust_s4_evidence.py -q      # 3 failed, 28 passed
# кандидат 282151269:
python -m pytest tests/test_fc_trust_s4_evidence.py -q      # 31 passed
python -m pytest tests/test_fc_trust_s4_evidence.py tests/test_fc_trust_verdict.py \
  tests/test_fc_trust_retrieval.py tests/test_fc_trust_target.py \
  tests/test_factcheck_p0_fc.py tests/test_factcheck_context_cfg06.py \
  tests/test_factcheck_post_release_w1.py -q                 # 246 passed
```

## 7. Дельта по строкам карты (предложение; карту не правил)

| req_id | было → стало | evidence.ref | остаток |
|---|---|---|---|
| FCT-023 | PENDING → **REVIEW** (r1 fix выполнен, нужен re-review) | §1.1/§5, `raw/green-mandated-seven-r1fix.txt`/`green-evidence-r1fix.txt` | публичные подписи формы публикации — U3; B-1 (`/article/`→journal) — backlog до U3 |
| FCT-501 | PENDING → **VERIFIED** | §1.2/§2 | — (все поля, где фактически доступны; unknown не подменяется) |
| FCT-702 | PENDING → **REVIEW** | §1.3/§2 | per-part публичная оговорка — U3 |

## 8. Артефакты `raw/`

`red-base-55178d5bd.txt` (31 failed на базе), `review-red-a0ae1ba05.txt`
(3 failed на исходном кандидате), `green-evidence.txt` / `green-evidence-r1fix.txt`,
`green-mandated-seven.txt` / `green-mandated-seven-r1fix.txt`,
`green-adjacent.txt` / `green-adjacent-r1fix.txt`,
`green-broad.txt` / `green-broad-r1fix.txt`.
