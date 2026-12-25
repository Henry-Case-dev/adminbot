# R05-FC (фактчек) — рабочий пакет

- База: `090e3257dab72a0fbc6dc79f376340762538ed69` (`release/2.58.373-r04`).
- Предыдущий кандидат: `dfbd5f913353cc972cd75ff1bb1fa7261d03df8f`.
- Кандидат раунда 7 (live 2.58.375): `8d7fd1a08016926b6c1803f3836baf32bfbbe4b1`.
- Кандидат раунда 8 (blocking B1 `fc-envelope-verify`):
  `b4f2239a2783449fccde44be940c5a587067e1df`.
- Кандидат раунда 9 (blocking B1/B2/B3 `fc-envelope-round2`):
  `fc1a8a376c989ae8f94ad8d95e878ca68346dc01`.
- Кандидат раунда 10 (blocking `fc-envelope-round3`):
  `f2e599531d3ee5184e3335d16e55c9e75b0d1313`.
- Ветка проверки: `feature/r05-fc-factcheck`.

## Раунд 10 — `fc-envelope-round3` residuals

- Planner:
  * короткие восклицательные реакции/слоганы/CTA без имён, чисел и тире с
    `<=1` содержательным ключом исключаются как standalone commentary;
    фактические восклицательные утверждения (`Пожар потушен!`,
    `Цены выросли!`, `Работы завершены!`) сохраняются;
  * `_passage_matches_claim`: порог существенного пересказа `>=0.7`;
    ведущий субъект и анкеры не считаются содержательным совпадением;
    именованный анкер вместе с заявленной метрикой/числом принимается;
    страница с именованным субъектом без заявленной метрики даёт конкретный
    пробел «сумма/число»;
  * `_finalize_claim`: `confirmed`/`refuted` требуют открытого URL;
    противоречие и числовое расхождение сниппета дают честный
    conflict/пробел, но не подтверждение/опровержение; snippet-only offline
    больше не `confirmed`;
  * `run_retrieval`: при открытии тематически подходящей, но не совпадающей с
    тезисом страницы старый сниппет этого URL снимается и не остаётся
    `supports`; полностью посторонняя заглушка сохраняет сниппет только как
    навигацию.
- Renderer: colon lead-in отбрасывается, если он не grounded проверенным
  корпусом, не авторская критика и не согласованная сводка вердикта; сводка
  `insufficient_evidence` допускается только при наличии supported-части.
- Тесты: `test_r05_fc_factcheck.py` — **92 passed** (+3 round-10 теста).
  Обновлены 5 существующих контрактных файлов под FC-03 «сниппет —
  навигация»: подтверждение проверяется через открытый документ, а
  conflict/числовое расхождение сниппета сохранены.
- Проверки кандидата `f2e599531`: focused contracts — **265 passed/7 skipped**;
  adjacent A — **1258 passed/9 skipped/0 failed**; adjacent B — **1405
  passed/12 failed/9 skipped** (те же 12 baseline-падений); `verify_envelope`
  — **42 PASS/0 FAIL**; `independent_probes` — без LEAK, matcher pairs
  ожидаемы, snippet-only `partially_confirmed opened=0`, unrelated pages
  `insufficient_evidence opened=0`, genuine paraphrase `partially_confirmed
  opened=1`, Tesla bridge confirmed; adversarial exit 0; opening probe
  `partially_confirmed opened=1 supports`. Live search: 2 попытки не получили
  выдачу из-за внешнего `empty_results`/`refs_collected=0`; live model —
  skipped (нет LLM-конфигурации), обычный запуск — 2 skipped. Evidence:
  `evidence/round10_*`.
- Production real-model live — pending deploy `2.58.376`; Vision external error
  остаётся внешним ограничением.

## Раунд 9 — B1/B2/B3 `fc-envelope-round2`

- Renderer: substantive grounding lead-in (`>=2` терминов и `>=60%` покрытия);
  одно generic-слово не оправдывает вывод; согласованные voice-сводки только
  как lead-in; A1–A4 удалены, A5/verify 5b/5c сохранены.
- Planner: узкая сигнатура без декора (короткий латинский/цифровой маркер
  1–2 символа перед тире) не ломает copular-клаймы; reaction/slogan filter во
  всех позициях сохраняет `Работы завершены.`/`Маша` и уважает explicit ask;
  `_passage_matches_claim` использует `stem_word`/чередование основы и
  числовые/сущностные анкеры, открывает пересказ `снизила→снижение` и
  отклоняет eastrussia-страницу.
- Проверки: unit **89 passed**; focused **262/7 skipped**; adjacent A
  **1255/9 skipped** (baseline 4ea3: 1248), B **1402/12 failed/9 skipped**
  (baseline: 1395/те же 12); `verify_envelope` **42 PASS/0 FAIL**; adversarial
  probes PASS; opening probe eco opened/supports; live search **1 passed**;
  live model blocked (нет LLM в контейнере). Evidence: `evidence/round9_*`,
  `evidence/round8_adjacent_{A,B}_files.txt`.
- Production real-model live — pending deploy `2.58.376`; Vision external error
  остаётся внешним ограничением.

## Раунд 8 — B1 + nonblocking остатки

- Renderer: удалён позиционный обход `grounded_lead_in`; любая полностью
  неподкреплённая prose-констатация/lead-in отбрасывается во всех позициях;
  reorder нормализует пустой/хвостовой разделитель без порчи пунктуации
  (`...по ст. 105 УК РФ. Итого:` вместо склейки).
- Planner: standalone-реакции (`Нет слов.`) и подписи без эмодзи
  (`W — значит White.`) исключаются структурно (явный вопрос о подписи
  сохраняет её); открытый HTML-документ принимается только при
  содержательном совпадении с тезисом/собственными анкерами (чужой текст
  сайта не становится `supports`).
- Тесты: `test_r05_fc_factcheck.py` — **82 passed**; сфокусированные —
  **255 passed/7 skipped**; adjacent A — **1248 passed/9 skipped** (baseline
  `f2e11`: 1241), B — **1395 passed/12 failed/9 skipped** (baseline: 1388/те же
  12); `verify_envelope.py` — **42 PASS/0 FAIL**; live search — **1 passed**;
  live model — blocked (нет LLM конфигурации в контейнере). Exact file lists:
  `evidence/round8_adjacent_{A,B}_files.txt`, `evidence/round8_adjacent_summary.txt`.
- Production real-model live для 2.58.376 — pending deploy; Vision provider
  external error остаётся внешним ограничением.

## Раунд 7 — live 2.58.375 `envelope_temporal`

- Envelope-декомпозиция переиспользует границы planner (без склейки
  заголовок+абзац, без подписей/эмодзи, части/хвост сохраняются).
- FC-03: составной запрос для merged-первой части, открытие полного текста
  через SafeFetcher (1 МБ) + trafilatura без навигации/скриптов, непрерывный
  абзацный passage, переиспользование открытого документа для частей без
  кандидатов при содержательном совпадении; live search-тест проверяет
  открытый полный источник.
- FC-04: merge публикует части по серверному покрытию (стабильные ID/текст),
  вербализатор получает открытые evidence-выдержки, финальный renderer
  отбрасывает неподкреплённую мотивацию/медсвязку/заключительный итог,
  сниппет не становится корпусом, inline-ссылка без дублей.
- Проверки: `test_r05_fc_factcheck.py` — 75 passed; сфокусированные
  контракты — 248 passed/7 skipped; смежный набор — 1381 passed, те же 12
  baseline-падений, что на чистом HEAD `742aa789` (1375 passed/12 failed);
  live search — 1 passed; live model — blocked (нет LLM конфигурации в
  контейнере). Детали: [`evidence/evidence.md`](evidence/evidence.md) и
  `evidence/round7_*`.

## Итог

- База: `tests/test_r05_fc_factcheck.py` — 41 failed / 28 passed (69 тестов).
- Кандидат: `tests/test_r05_fc_factcheck.py` — 69 passed.
- Смежные контракты фактчека: 1138 passed, 7 skipped.
- Детали, raw-пробы, baseline/after и обезличенная цепочка:
  [`evidence/evidence.md`](evidence/evidence.md),
  `evidence/{baseline_pytest_090e3257,fixed_pytest_candidate,round6_after_probes,round6_reviewer_probe_after,round6_b1_cause_after}.txt`,
  `evidence/chain_true_interfax.json`.

## Что проверять

- FC-01/02: границы/модальность/отрицание/субъект/объект, полный токен
  аргументов без 6-символьного клипа, conservative person-term gate на всех
  merge-ветках, heading+paragraph и короткий бессубъектный финал.
- FC-03: открытые абзацы и per-claim passages, русские и английские границы
  месяцев/дат/периодов, строгие английские датовые формы без `month+number`
  и далёкого года, отсутствие verdict-специфичных запросов и роста бюджета.
- FC-04: валидация финального Writer-текста, включая причинные связи между
  клаузами, inline-ссылка рядом с выводом, порядок partial/mixed, отсутствие
  дублей/разрыва HTML при чанкинге.
- FC-05: sent-message приёмка всех категорий, шесть различий Интерфакса,
  честные live-границы (реальная модель заблокирована отсутствием LLM
  конфигурации; живой Telegram не запускался).
