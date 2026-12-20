# R05-FC (фактчек) — рабочий пакет

- База: `090e3257dab72a0fbc6dc79f376340762538ed69` (`release/2.58.373-r04`).
- Продуктовый кандидат: `a69c4a1e792414f7990040c4f2af4f82e58909d8`.
- Ветка проверки: `feature/r05-fc-factcheck`.

## Итог

- База: `tests/test_r05_fc_factcheck.py` — 32 failed / 26 passed (58 тестов).
- Кандидат: `tests/test_r05_fc_factcheck.py` — 58 passed.
- Смежные контракты фактчека: 1127 passed, 7 skipped.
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
