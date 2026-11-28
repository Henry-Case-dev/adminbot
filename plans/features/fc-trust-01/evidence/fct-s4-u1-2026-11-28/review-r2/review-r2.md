# Reviewer R2 — повторное ревью S4 U1 после фиксов RV-S4U1-01/02

- Дата: 2026-11-28. Reviewer правок не вносил.
- Кандидат: product `282151269852c57c916e8fd26f2bffd00747fad8`; ветка `feat/fct-s4-u1-evidence-2026-11-28`;
  tip `d5e1247cbecc1ac820e6df929ab4b9b4662eebf3` (после product — только evidence).
- База: `55178d5bd`. Предыдущий кандидат R1: `a0ae1ba05`.
- Worktree чистый до/после; негативная мутация восстановлена.
- Evidence: `.../fct-s4-u1-2026-11-28/implementation.md`
  sha256 `af23ff9bb93bb1c7622c15d7bdc86e0061e43ff5bfd3af43d5c34acfafccf1c8` (подтверждён),
  коммит `aa7d68e0e` — подтверждён.

## VERDICT: APPROVED_FOR_RELEASE_PREPARATION

RV-S4U1-01 и RV-S4U1-02 закрыты; инвариант `qualifies ⇒ strength != direct` держится на обоих
путях; ложная демоция обычных новостей устранена; официальный первичный релиз не затронут.

## Дельта, которую проверял (`a0ae1ba05..282151269`)

- `factcheck_planner.py` (+55/−18): единая точка `_non_direct_publication()`/`_bound_role()`,
  применённая и в сниппетном проходе, и в ветке `fetch_primary_evidence`; note попадает в bound
  и далее в `ClaimEvidence.note`; `strength` выводится из эффективной роли
  (`qualifies → indirect`, `supports+opened → relevance.strength`, неоткрытый → indirect).
- `search_aggregator.py` (1 строка): из `_PRESS_PATH_RE` удалён `news/\d{4}/`.
- `tests/test_fc_trust_s4_evidence.py` (+52): новые проверки открытого пресс-релиза, note,
  парити новостного URL.
- `282151269..d5e1247c` — только evidence/raw.

## Repro (мой независимый прогон `run_retrieval`)

| URL | Сниппет | Открытая страница |
|---|---|---|
| `eurekalert.org/news-releases/123` | press_release / qualifies / indirect / insufficient / note=yes | **press_release / qualifies / indirect / insufficient / note=yes** |
| `sec.gov/newsroom/press-release-2026-1` (primary) | press_release / supports / indirect / confirmed | **press_release / supports / direct / confirmed** |
| `politico.com/news/2024/01/15/...` | secondary_report / supports / indirect / confirmed | secondary_report / supports / direct / confirmed |
| `politico.com/story/2024/01/15/...` | secondary_report / supports / indirect / confirmed | secondary_report / supports / direct / confirmed |

Классификация: `/news/2024/…` → `secondary_report`; `/press-release/` и `/newsroom` → `press_release`;
host `eurekalert` → `press_release`. Ложных срабатываний на проверенных новостных путях нет.

## Прогоны

| # | Проверка | Результат |
|---|---|---|
| 1 | `test_fc_trust_s4_evidence.py` + `test_fc_trust_verdict.py` | **55 passed** (7.79 s; новый файл = 31) |
| 2 | `test_fc_trust_retrieval.py`, `test_factcheck_p0_fc.py`, `test_factcheck_context_cfg06.py` | **123 passed** (8.90 s) |
| 3 | Негативный контроль: `if False and _non_direct_publication(...)` | **3 failed**, 28 passed — `test_press_release_is_not_direct_support`, `test_interpretation_is_not_direct_support`, `test_opened_press_release_stays_qualifies`; файл восстановлен, worktree чист |
| 4 | Диф продукта `55178d5bd..282151269` | 5 файлов (planner, orchestrator, service, search_aggregator, temporal_factcheck), DDL 0 |
| 5 | Карты/настройки/рендер | `current_task`/`progress_scope`/`workflow_state`/`requirements-map`/`settings.py`/`renderer`/`handlers` — нет в diff |

`test_fc_trust_target.py`/`test_factcheck_post_release_w1.py` в этом раунде не перепрогонялись
(узкое re-review; затронутый seam покрыт новым файлом, retrieval и независимыми прогонами).

## Findings

### RV-S4U1-01 — RESOLVED
Открытая страница проходит через `_bound_role`: eurekalert (secondary) остаётся `qualifies/indirect`,
`outcome=insufficient_evidence`, caveat-note сохранён; официальный primary (sec.gov) — `supports/direct`.
Обе ветки используют одну функцию; note больше не теряется в open-ветке.

### RV-S4U1-02 — RESOLVED
`/news/YYYY/` удалён из press-паттернов; `politico.com/news/2024/…` → `secondary_report`, полный
паритет со `/story/` (role/strength/outcome идентичны). Реальных пресс-релизов это не ослабило:
`/press-release/`, `/newsroom`, PR-хосты по-прежнему `press_release`.

### B-1 — остаётся BACKLOG_ONLY (не входил в фикс)
`apnews.com/article/…` и `bbc.com/news/articles/…` → `journal_article` (path:journal). На вердикт не
влияет (демоции нет), но в U3 даст неверную подпись «научная статья». Уточнить `_JOURNAL_PATH_RE`
до U3-лейблов.

### B-2 — RESOLVED
Комментарий «strength → indirect» теперь соответствует коду: `strength` выводится из эффективной
роли, инвариант `role=qualifies ⇒ strength=indirect` подтверждён независимым прогоном.

## Статусы строк

- **FCT-501 = VERIFIED** — согласен.
- **FCT-702 = REVIEW** — согласен (per-part флаг готов, публичная оговорка — U3).
- **FCT-023 = REVIEW — не согласен на VERIFIED в этом кандидате.** Evidence-side (ось, сила,
  отсутствие лексикона) закрыт и проверен, но design §6.7 относит к FCT-023 русские подписи формы
  публикации (U3), а B-1 (`/article/` → `journal_article`) остаётся известным дефектом метки; сам
  Builder тоже фиксирует REVIEW с этими оговорками. VERIFIED сейчас был бы преждевременным;
  поднимать после U3-лейблов и B-1.

## Ограничения доказательств

- Production effective-флаги и живой LLM/Telegram-прогон не проверялись (вне U1; S0/release).
- Широкие наборы Builder'а (246/378/876) не перепрогонялись; проверены новый файл, verdict,
  retrieval, p0_fc, cfg06, мутация и независимые retrieval-прогоны по обоим repro.
- `test_fc_trust_target`/`post_release_w1` в этом раунде не запускались (узкое re-review).
- Временные артефакты не создавались; worktree кандидата чистый.

## Итог

`APPROVED_FOR_RELEASE_PREPARATION`; FCT-501 VERIFIED, FCT-023/702 REVIEW; B-1 в backlog.