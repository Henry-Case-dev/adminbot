# R05-FC — фактчек (FC-01..FC-05): evidence (fix round 5 / round-4 residuals)

- База: `090e3257dab72a0fbc6dc79f376340762538ed69` (`release/2.58.373-r04`).
- Продуктовый кандидат: `a501a3edac11e8cac4e4e627eb7f4692106adfd7`.
- Ветка: `feature/r05-fc-factcheck`, worktree
  `/scratch/worktrees/b09e23f3a1543f6e/R05-FC-4b9dbec86ddc-6cb15e4b`.
- Дата проверки: 2026-12-21.
- Изменены только `services/factcheck_planner.py`,
  `tests/test_r05_fc_factcheck.py` и этот evidence-каталог. Промпты, личность,
  renderer, секреты, права/цены, web и данные не изменялись; deploy/version bump
  не выполнялись; root evidence/gateway не затрагивались.

## Воспроизведение на базе и результат кандидата

- `baseline_pytest_090e3257.txt`: актуальный файл
  `tests/test_r05_fc_factcheck.py` (69 тестов) на чистом извлечении базы
  `090e3257` — **41 failed, 28 passed**.
- `fixed_pytest_candidate.txt`: он же на кандидате — **69 passed, 1 warning**.
- `factcheck_contracts_candidate.txt`: смежный набор
  (`test_factcheck*.py`, `test_fc_*.py`, `tests/factcheck_acceptance/`,
  `test_r05_fc_factcheck.py`) — **1138 passed, 7 skipped**.
- Дополнительно clean-run: `test_evol_factcheck_critical` 11,
  `test_evol_vision_sync_wave2` 27, `test_rc_target_media_evidence` 31,
  `test_evol_fc_evidence_style` 24, `test_cfg07_egress_dictionary` 67,
  `test_cfg07_guard_tail` 29, поисковые `test_search_*` 16/20/35.
- `git diff --check`, Python compileall и `node --check web/app.js` — OK.

## Закрытие блокеров раунда 4

### B1 · FC-02: короткий бессубъектный абзац после заголовка
- `short_summary` больше не пропускает любые разные объекты. Опущенное
  подлежащее резолвится только при:
  * отсутствии конфликта с субъектом заголовка;
  * generic-человеке в объекте короткого финала (`женщина/мужчина/человек/…`)
    с совместимым родом объекта заголовка;
  * либо полном совпадении объекта.
- Не склеиваются (n=2, у каждого src=1):
  `Суд оправдал инженера. / Оправдали врача.`,
  `Суд оправдал инженера. / Врача оправдали.`,
  `Женщина оправдала мужчину. / Женщину оправдали.`,
  `Женщина оправдала мужчину. / Оправдали женщину.`,
  `Иванов оправдал компанию. / Петрова оправдали.`;
  также разные роли/род (`инженер/женщина`, `компания/женщина`,
  `мать/мужчина`) остаются раздельными.
- Сохранены истинные дубли: `Суд оправдал инженера. / Оправдали инженера.`
  (n=1, src=2), `Присяжные на Камчатке оправдали мать. / Женщину оправдали.`
  (n=1, src=2), `KAMCHATKA_POST` — один оправдательный тезис с src=2 и
  исходными фрагментами, включая `Женщину оправдали.`.

### B2 · FC-03: английские месяцы без substring-совпадений
- `_MONTHS_EN` больше не ищется через `low.find`: используется
  `_EN_MONTH_RE` с границами слова с обеих сторон (`(?<![A-Za-z])` /
  `(?![A-Za-z])`) и проверка датового контекста (день/год рядом или
  английский предлог перед месяцем).
- `market`, `maybe`, `marching`, `mayor`, `may report` больше не дают
  bogus-timeframe и не загрязняют запросы:
  * `The market grew in 2025.` → `tf='2025'`, `queries=['market grew 2025']`;
  * `Maybe it will rain tomorrow.` → `tf=''`, `queries=['Maybe rain tomorrow']`;
  * `A marching band performed.` → `tf=''`, `queries=['marching band performed']`;
  * `The company may report results in 2026.` → `tf='2026'`,
    `queries=['company may report results 2026']`;
  * `The mayor opened the session.` → `tf=''`, `queries=['mayor opened session']`.
  (`2025`/`2026` — обычный fallback по явному году, не месяц.)
- Настоящие английские даты/периоды сохранены:
  `on May 5, 2024`, `In March 2025`, `5 November 2024`, `May 5, 2024`,
  `From May 2024 to June 2025`, `between May and June 2024`, `in May`.
- Русские точные словоформы/границы, числовые диапазоны, query-бюджет и
  отсутствие verdict-specific запросов не изменялись.

### B3 и ранее закрытое
- `services/factcheck_renderer.py` не менялся: relation/causal-проверка
  (`которое вызвало`, `привело`, `стало причиной` и т.п.) сохраняется;
  исходный контрпример остаётся отклонённым, а source-stated причинные связи,
  раздельная констатация фактов, формат/пунктуация/ссылки/chunking/c2 gap —
  зелёные.
- `round4_reviewer_blockers_after.txt` — вывод
  `fc-round4/scripts/round4_blockers_repro.py`: все B1/B2 репро чистые.
- `round4_reviewer_probe_after.txt` — вывод
  `fc-round4/scripts/round4_probe.py`: B1/B2/B3/format/Interfax/память
  контрактов; B3 проходит, B1/B2 после исправления больше не воспроизводятся.
- `round4_after_probes.txt` — компактный журнал текущих B1/B2/B3 проверок.

## Live и остаточные ограничения

- Live без флагов: 2 skipped (`live_checks_candidate.txt`);
  `ADMINBOT_R05_FC_LIVE_SEARCH=1`: **1 passed, 1 skipped** (19.83 s,
  `live_search_candidate.txt`); `ADMINBOT_R05_FC_LIVE=1`: **2 skipped,
  not PASS** — `blocked: no effective product LLM configuration
  (base_url/api_key/model) in this container` (`live_model_candidate.txt`).
  Живой Telegram/Mini App, gateway/profile/root evidence и production не
  запускались.
- `same meaning reprint KAMCHATKA-like` (`На Камчатке присяжные оправдали
  мать. / Женщину оправдали на Камчатке.`) остаётся n=2 — объект-пересказ с
  локативом не отождествляется без рискованной эвристики (неблокирующий
  остаток, честно указан).
- `render_factcheck/render_plain` с `verdict=None` без проверенных частей —
  passthrough по контракту; основной `CheckedVerdict` поток валидируется.
- Внешний лимит `SafeFetcher` (`too_many_bytes`) не ослаблялся.
