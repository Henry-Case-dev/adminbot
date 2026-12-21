# R05-FC — фактчек (FC-01..FC-05): evidence (fix round 7 / round-6 residuals)

- База: `090e3257dab72a0fbc6dc79f376340762538ed69` (`release/2.58.373-r04`).
- Продуктовый кандидат: `dfbd5f913353cc972cd75ff1bb1fa7261d03df8f`.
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

## Закрытие блокеров раунда 6

### B1 · FC-02: полный токен аргументов и гейт для всех merge-веток
- `_dedupe_args` больше не использует `term_key` с обрезкой до 6 символов:
  аргументы сравниваются по полному нормализованному токену
  (`_dedupe_token`). Коллизии `гражданина/гражданку`,
  `материалы/материю`, `Иванова/Ивановича` устранены.
- `_object_person_gate_compatible` применяется ко всем веткам слияния
  `_dedupe_args_compatible`, включая ветку точного равенства объектов;
  ветка `norm in old_norm` также проходит `_dedupe_args_compatible`.
  При наличии уверенного человек-термина требуется уверенный термин того же
  рода; неизвестные/собственные/неодушевлённые формы не смешиваются с людьми.
- Разделяются (n=2, src=1): `гражданина/гражданку` (оба порядка, в т.ч.
  `Оправдали гражданку`, `Гражданина/Гражданку оправдали`), `гражданина
  виновным / гражданку виновной`, `материалы/материю` (в т.ч. subjectless),
  `Иванова/Ивановича`, `компанию виновной/виновным`, а также все ранее
  закрытые пары `инженер/врач`, `мужчину/женщину`, `Иванова/женщину`,
  `банк/мужчину`, `фирму/мужчину`, `мужчину/гражданку`, `Братова/мужчину`,
  `материалы/женщину`.
- Сохранены истинные дубли (n=1, src=2, исходные фрагменты): `инженера/
  инженера`, `банк`, `материалы`, `Иванова`, `Иванова/Иванова оправдали`,
  `Братова`, `мать→женщина`, `брат→мужчина`, `сестра→женщина`,
  `гражданин→мужчина`, `гражданка→женщина`, `Присяжные ... мать /
  Женщину оправдали`, `KAMCHATKA_POST` (один оправдательный тезис, src=2).

### B2 · FC-03: строгая английская датовая структура
- Принимаются только настоящие английские даты:
  * `Month D, YYYY` (запятая + сразу год): `on May 5, 2024`, `Mar 5, 2024`;
  * `D Month YYYY` (день + месяц + сразу год): `5 November 2024`;
  * `Month YYYY`: `In March 2025`, `Sept 2024`;
  * `preposition + Month` (опционально год): `during March`, `in May`,
    `in May 2025`;
  * периоды `From May 2024 to June 2025`, `between May and June 2024`,
    `Between 5 May and 6 June 2024`.
- Больше не принимаются `Month + число` без запятой и непосредственного года,
  `march 3 miles`, `March 5 steps/workers/soldiers`, `March 3` в имени
  `The band called March 3 performed`, `May 5 kilometers ...` и далёкий год
  из другого предложения. `March 5 steps forward in 2025.` и
  `March 5 workers to the site in 2025.` дают только `tf='2025'` (обычный
  fallback по явному году), `event_at=None`; `March 5 soldiers...`,
  `The band called March 3...`, `May 5 kilometers...` — `tf=''`.
- Строчные `march/may` (глагол/модальность) по-прежнему не являются месяцем;
  `The runners will march 3 miles in May 2025.` → `tf='in May 2025'`,
  `event_at=None`, без `march 3` в запросе.
- Русские точные словоформы/границы/диапазоны и query-бюджет сохранены.

### B3 и ранее закрытое
- `factcheck_renderer.py` не менялся: relation/causal-проверка, формат,
  ссылки, snippet-only, c2 gap, Interfax и chunking сохранены.
- `round6_reviewer_probe_after.txt` — вывод
  `fc-round6/scripts/round6_probe.py`; `round6_b1_cause_after.txt` — вывод
  `round6_b1_cause.py`; `round6_after_probes.txt` — компактный журнал.

## Live и остаточные ограничения

- Live без флагов (полный файл `test_r05_fc_live.py`): **2 skipped**
  (`live_checks_candidate.txt`).
- `ADMINBOT_R05_FC_LIVE_SEARCH=1` (отдельный search-тест): **1 passed**
  (21.69 s, `live_search_candidate.txt`).
- `ADMINBOT_R05_FC_LIVE=1` (отдельный model-тест): **1 skipped, not PASS** —
  `blocked: no effective product LLM configuration
  (base_url/api_key/model) in this container` (`live_model_candidate.txt`).
  Живой Telegram/Mini App, gateway/profile/root evidence и production не
  запускались.
- `same meaning reprint KAMCHATKA-like` (`На Камчатке присяжные оправдали
  мать. / Женщину оправдали на Камчатке.`) остаётся n=2 — неблокирующий
  остаток.
- Неуверенные/собственные/неодушевлённые объекты и английские даты вне
  перечисленных строгих форм намеренно не угадываются: слияние только при
  точном совпадении объекта (консервативно).
- `render_factcheck/render_plain` с `verdict=None` без проверенных частей —
  passthrough по контракту; основной `CheckedVerdict` поток валидируется.
- Внешний лимит `SafeFetcher` (`too_many_bytes`) не ослаблялся.
