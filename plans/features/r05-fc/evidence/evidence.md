# R05-FC — фактчек (FC-01..FC-05): evidence (fix round 6 / round-5 residuals)

- База: `090e3257dab72a0fbc6dc79f376340762538ed69` (`release/2.58.373-r04`).
- Продуктовый кандидат: `4929b8c02db9c751b564ddd42784c0c34d420afa`.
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

## Закрытие блокеров раунда 5

### B1 · FC-02: консервативный dedupe человек-терминов
- Удалена word-ending эвристика `_person_word_gender` (`а/я/ь` → female,
  fallback `m`). Вместо неё — точная таблица уверенных словоформ
  `_PERSON_TERMS` с явным родом и признаком generic-термина:
  `женщина/мужчина/девушка/юноша/гражданин/гражданка` +
  `мать/отец/брат/сестра/сын/дочь/девочка/мальчик`.
- Неизвестные, собственные (капитализированные в середине предложения) и
  неодушевлённые формы не получают рода: для них слияние допустимо только при
  точном равенстве нормализованного объекта. `материалы` больше не совпадает с
  `мать`, `Братова`/`Иванова`/`Петрова` — не женский род.
- Short-summary слияние разрешено только когда в коротком бессубъектном
  финале уверенный generic-термин, нет конфликта с субъектом и объект
  заголовка — уверенный человек-термин того же рода.
- Разделяются (n=2, src=1): `Иванова/женщину`, `Петрова/женщину`,
  `брата/женщину`, `отца/женщину`, `банк/мужчину`, `завод/мужчину`,
  `фирму/мужчину`, `газету/мужчину`, `мужчину/гражданку` (оба порядка),
  `Гражданку оправдали` после `Женщина оправдала мужчину`,
  `Братова/мужчину`, `материалы/женщину`, `инженера/мужчину`.
- Сохранены истинные дубли (n=1, src=2): точные `инженер/инженер`,
  `мать → женщина`, `брат → мужчина`, `сестра → женщина`,
  `гражданин → мужчина`, `гражданка → женщина`,
  `Присяжные ... мать / Женщину оправдали`, `KAMCHATKA_POST` (один
  оправдательный тезис, исходные фрагменты сохранены).

### B2 · FC-03: английские месяцы только как даты
- Английский месяц распознаётся только с заглавной буквы
  (`March/May/Mar/Sept...`), строчные глагол/модальность `march/may` не
  являются месяцем.
- Датовый контекст обязателен: день/год рядом (день после месяца, день до
  месяца, год после месяца) или английский предлог перед капитализированным
  месяцем; `march 5 kilometers` / `March 5 kilometers` отклоняются как
  количество. Реальные периоды (`From ... to ...`, `between ... and ...`)
  требуют капитализированные месяцы.
- `The protesters march 5 kilometers every day.` → `tf=''`,
  query без `march 5`; `The runners will march 3 miles in May 2025.` →
  `tf='in May 2025'`, `event_at=None` (без ложного 2025-03-03), запрос
  содержит реальный `in May 2025`; то же для `march 5 kilometers in May 2025`.
- Сохранены реальные даты/периоды: `on May 5, 2024`, `In March 2025`,
  `5 November 2024`, `May 5, 2024`, `in May`, `during March`, `Mar 5, 2024`,
  `Sept 2024`, `From May 2024 to June 2025`,
  `between May and June 2024`, `Between 5 May and 6 June 2024`,
  а также русские точные словоформы, диапазоны и query-бюджет.

### B3 и ранее закрытое
- `factcheck_renderer.py` не менялся: relation/causal-проверка, формат,
  ссылки, snippet-only, c2 gap, Interfax и chunking сохранены.
- `round5_reviewer_probe_after.txt` — вывод
  `fc-round5/scripts/round5_probe.py` (B1 requested/own adversarial, true
  duplicates, B2 substring/march numeral/real dates/Russian dates).
- `round5_b2_event_at_after.txt` — вывод
  `fc-round5/scripts/round5_b2_event_at_probe.py`: `in May 2025`,
  `event_at=None`, без ложной мартовской даты.
- `round5_after_probes.txt` — компактный журнал всех текущих проверок.

## Live и остаточные ограничения

- Live без флагов: 2 skipped (`live_checks_candidate.txt`);
  `ADMINBOT_R05_FC_LIVE_SEARCH=1`: **1 passed, 1 skipped** (21.66 s,
  `live_search_candidate.txt`); `ADMINBOT_R05_FC_LIVE=1`: **2 skipped,
  not PASS** — `blocked: no effective product LLM configuration
  (base_url/api_key/model) in this container` (`live_model_candidate.txt`).
  Живой Telegram/Mini App, gateway/profile/root evidence и production не
  запускались.
- `same meaning reprint KAMCHATKA-like` (`На Камчатке присяжные оправдали
  мать. / Женщину оправдали на Камчатке.`) остаётся n=2 — объект-пересказ с
  локативом не отождествляется без рискованной эвристики (неблокирующий
  остаток).
- Английские месяцы со строчной буквы/неизвестные человек-роли намеренно не
  угадываются (консервативно) — слияние для них возможно только при точном
  совпадении объекта.
- `render_factcheck/render_plain` с `verdict=None` без проверенных частей —
  passthrough по контракту; основной `CheckedVerdict` поток валидируется.
- Внешний лимит `SafeFetcher` (`too_many_bytes`) не ослаблялся.
