# R05-FC (фактчек) — рабочий пакет

- База: `090e3257dab72a0fbc6dc79f376340762538ed69` (`release/2.58.373-r04`).
- Продуктовый кандидат: `98664823d016222a666622ad9502f44495265885`.
- Ветка проверки: `feature/r05-fc-factcheck`.

## Итог

- База: `tests/test_r05_fc_factcheck.py` — 37 failed / 27 passed (64 теста).
- Кандидат: `tests/test_r05_fc_factcheck.py` — 64 passed.
- Смежные контракты фактчека: 1133 passed, 7 skipped.
- Детали, raw-пробы, baseline/after и обезличенная цепочка:
  [`evidence/evidence.md`](evidence/evidence.md),
  `evidence/{baseline_pytest_090e3257,fixed_pytest_candidate,after_probes}.txt`,
  `evidence/chain_true_interfax.json`.

## Что проверять

- FC-01/02: границы/модальность/отрицание/субъект, медиа-provenance и caption
  независимо от OCR, единый terminal `_media_unverified` (pending отдельно).
- FC-03: открытые абзацы и per-claim passages, симметричное сильное
  опровержение, отсутствие verdict-специфичных запросов и роста бюджета.
- FC-04: валидация финального Writer-текста, inline-ссылка рядом с выводом,
  порядок partial/mixed, отсутствие дублей и разрыва HTML при чанкинге.
- FC-05: sent-message приёмка всех категорий, шесть различий Интерфакса,
  честные live-границы (реальная модель заблокирована отсутствием LLM
  конфигурации; живой Telegram не запускался).
