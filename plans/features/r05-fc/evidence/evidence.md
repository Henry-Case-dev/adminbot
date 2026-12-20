# R05-FC — фактчек (FC-01..FC-05): evidence (fix round 4 / round-3 residuals)

- База: `090e3257dab72a0fbc6dc79f376340762538ed69` (`release/2.58.373-r04`).
- Продуктовый кандидат: `cde6532e26b14a5a4d4e85e7561bb19796d74758`.
- Ветка: `feature/r05-fc-factcheck`, worktree
  `/scratch/worktrees/b09e23f3a1543f6e/R05-FC-4b9dbec86ddc-6cb15e4b`.
- Дата проверки: 2026-12-20.
- Изменены только `services/factcheck_planner.py`,
  `services/factcheck_renderer.py`, `tests/test_r05_fc_factcheck.py` и этот
  evidence-каталог. Промпты, личность, секреты, права/цены, web и данные не
  изменялись; deploy/version bump не выполнялись; root evidence/gateway не
  затрагивались.

## Воспроизведение на базе и результат кандидата

- `baseline_pytest_090e3257.txt`: актуальный файл
  `tests/test_r05_fc_factcheck.py` (68 тестов) на чистом извлечении базы
  `090e3257` — **40 failed, 28 passed**.
- `fixed_pytest_candidate.txt`: он же на кандидате — **68 passed, 1 warning**.
- `factcheck_contracts_candidate.txt`: смежный набор
  (`test_factcheck*.py`, `test_fc_*.py`, `tests/factcheck_acceptance/`,
  `test_r05_fc_factcheck.py`) — **1137 passed, 7 skipped**.
- Дополнительно clean-run: `test_evol_factcheck_critical` 11,
  `test_evol_vision_sync_wave2` 27, `test_rc_target_media_evidence` 31,
  `test_evol_fc_evidence_style` 24, `test_cfg07_egress_dictionary` 67,
  `test_cfg07_guard_tail` 29, поисковые `test_search_*` 16/20/35.
- `git diff --check`, Python compileall и `node --check web/app.js` — OK.

## Закрытие блокеров раунда 3

### B1 · FC-02: dedupe «заголовок + абзац»
- Убран ранний `heading_pair`-обход в `_dedupe_args_compatible`:
  заголовок и абзац теперь проходят ту же проверку субъекта/объекта/
  полярности/модальности, что и обычные фрагменты.
- Разделяются даже в двух абзацах:
  `Иванов оправдал компанию. / Петров оправдал компанию.`,
  `Суд оправдал инженера. / Суд оправдал врача.`,
  `Женщина оправдала мужчину. / Женщина оправдала женщину.`,
  `виновной / невиновной` (n=2, у каждого src=1).
- Сохранено слияние истинного заголовка и короткой бессубъектной финальной
  строки: `KAMCHATKA_POST` даёт один оправдательный тезис с src=2 и
  сохранённым `Женщину оправдали`; `Присяжные на Камчатке оправдали мать. /
  Женщину оправдали.` также n=1, src=2.

### B2 · FC-03: границы словоформ месяцев
- `_RU_DATE_RE` теперь требует границ слова с обеих сторон (`(?<![0-9a-zа-яё])`
  / `(?![0-9a-zа-яё])`), а `_RU_MONTH_FORMS` содержит точные словоформы.
- Предложные/падежные формы слов-омонимов больше не дают месяц:
  `На мартышку смотрели дети.`, `В мартышке нашли ошибку.`,
  `С мартышками играли дети.`, `В мартовском отчёте выросли продажи.`,
  `К майским праздникам всё готово.` → `tf=""`, в запросах нет `на/в/с март`.
- Настоящие даты и периоды сохранены полностью: `1 мая 2024 года`,
  `в марте 2024 года`, `в мае 2025 года`, `в январе 2026 года`,
  `с марта 2024 года по январь 2025 года`; добавлено полное сохранение
  числового диапазона `С 1 марта 2024 года по 31 декабря 2024 года`.
- Бюджет/отсутствие verdict-specific запросов не изменялись.

### B3 · FC-04: причинные связи между клаузами
- В `services/factcheck_renderer.py` добавлена `_causal_relation_bad`:
  при причинном маркере (`вызвало/привело/причина/повлекло/...`, `из-за`,
  `в результате`, `потому что` и т.п.) требуется, чтобы связка и проверенные
  аргументы предложения присутствовали в ОДНОЙ проверенной единице источника.
  Раньше запятая/«которое» дробили фразу на независимые клаузы.
- Отклоняются (не доставляются как подтверждённые): `У девочки было врожденное
  заболевание, которое вызвало воспаление легких.`, `... которое привело к ...`,
  `... что привело к ...`, `Врожденное заболевание стало причиной воспаления
  легких.`, в том числе с атрибуцией `По версии медиков, ...`.
- Законная раздельная констатация фактов сохраняется: `... заболевание, и
  развилось воспаление легких.` остаётся; причинная связь, явно указанная в
  проверенном источнике, сохраняется (`test_source_stated_causal_relation_is_preserved`).

### Немблокирующие улучшения
- Исправлено разбиение предложения после точки перед цифрой
  (`... опекуншу. 44-летняя ...`): цифра больше не блокирует границу, при этом
  сокращения `ст./ч./пп.` остаются неразрывными; adversarial-второе
  предложение отбрасывается, валидное первое сохраняется.
- Числовой диапазон дат сохраняется целиком (см. B2).
- Inline-ссылка теперь ставится до конечной точки предложения:
  `... опекуншу — interfax-russia.ru — пересказ. По сообщению ...`.
- `verdict=None` без проверенных частей по-прежнему является
  passthrough-контрактом (валидировать нечего); основной `CheckedVerdict`
  поток проходит relation/causal-проверку. Это остаточное ограничение, не PASS
  для гипотетического вызова без частей.
- `same meaning reprint KAMCHATKA-like` (`На Камчатке присяжные оправдали
  мать. / Женщину оправдали на Камчатке.`) остаётся n=2: объект-пересказ
  «мать»/«женщину» не отождествляется без рискованной семантической эвристики.
  Простые перестановки/уточнения и KAMCHATKA heading+final сливаются.

## Reviewer probes после исправлений

- `round3_reviewer_blockers_after.txt` — вывод
  `fc-round3/scripts/round3_blockers_repro.py` (без stderr FakeDb): B1/B2/B3
  репро теперь чистые; digit-start split разделяет предложения; mixed-order
  контроль сохранён.
- `round3_reviewer_probe_after.txt` — вывод
  `fc-round3/scripts/round3_probe.py`: medical/accusation/snippet/benign/
  mixed/plain/HTML/chunk/dedupe/timeframes после исправлений; двухстрочные
  distinct cases n=2, KAMCHATKA src=2, inflected timeframe пустой, causal-2
  отклонён, benign пунктуация/порядок/semicolon/st.105/c2 gap сохранены.
- `round3_after_probes.txt` — компактный журнал тех же классов + новые
  проверки: legitimate source-stated causal relation сохраняется, citation
  spacing исправлен, числовой диапазон сохранён.
- Регрессии раунда 2 сохранены: Interfax default `excerpt_chars=600` открывает
  все 4 абзаца (1164 символа), `opened=True`, `snippet_only=False`, c2
  `partially_confirmed/partial` с gap; snippet-only не даёт подтверждения;
  accusing/voice/format/chunking/query-budget контракты зелёные.
- Live: `ADMINBOT_R05_FC_LIVE_SEARCH=1` — **1 passed** (19.62 s,
  `live_search_candidate.txt`); без флагов — 2 skipped
  (`live_checks_candidate.txt`); `ADMINBOT_R05_FC_LIVE=1` — честно
  **SKIPPED/blocked** `no effective product LLM configuration
  (base_url/api_key/model) in this container` (`live_model_candidate.txt`).
  Живой Telegram/Mini App, gateway/profile/root evidence и production не
  запускались.

## Остаточные ограничения

- Реальная платная LLM и живой Telegram/Mini App не подтверждены в этом
  контейнере (нет действующей LLM-конфигурации и запрещено трогать
  gateway/profile); prerequisite — прогон `tests/test_r05_fc_live.py` и
  Telegram E2E на хосте.
- `verdict=None` passthrough и same-meaning location paraphrase dedupe описаны
  выше как неблокирующие остатки.
- Внешний лимит `SafeFetcher` (`too_many_bytes`) не ослаблялся.
