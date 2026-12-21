# R05-FC (фактчек) — рабочий пакет

- База: `090e3257dab72a0fbc6dc79f376340762538ed69` (`release/2.58.373-r04`).
- Предыдущий кандидат: `dfbd5f913353cc972cd75ff1bb1fa7261d03df8f`.
- Кандидат раунда 7 (live 2.58.375): `8d7fd1a08016926b6c1803f3836baf32bfbbe4b1`.
- Кандидат раунда 8 (blocking B1 `fc-envelope-verify`):
  `b4f2239a2783449fccde44be940c5a587067e1df`.
- Ветка проверки: `feature/r05-fc-factcheck`.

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
