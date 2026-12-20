# R05-FC (фактчек) — рабочий пакет

- База: `090e3257dab72a0fbc6dc79f376340762538ed69` (`release/2.58.373-r04`).
- Продуктовый кандидат: `cde6532e26b14a5a4d4e85e7561bb19796d74758`.
- Ветка проверки: `feature/r05-fc-factcheck`.

## Итог

- База: `tests/test_r05_fc_factcheck.py` — 40 failed / 28 passed (68 тестов).
- Кандидат: `tests/test_r05_fc_factcheck.py` — 68 passed.
- Смежные контракты фактчека: 1137 passed, 7 skipped.
- Детали, raw-пробы, baseline/after и обезличенная цепочка:
  [`evidence/evidence.md`](evidence/evidence.md),
  `evidence/{baseline_pytest_090e3257,fixed_pytest_candidate,round3_after_probes,round3_reviewer_blockers_after,round3_reviewer_probe_after}.txt`,
  `evidence/chain_true_interfax.json`.

## Что проверять

- FC-01/02: границы/модальность/отрицание/субъект, в том числе heading+paragraph
  dedupe; медиа-provenance и caption независимо от OCR, единый terminal
  `_media_unverified` (pending отдельно).
- FC-03: открытые абзацы и per-claim passages, границы словоформ месяцев и
  полные даты/периоды, симметричное сильное опровержение, отсутствие
  verdict-специфичных запросов и роста бюджета.
- FC-04: валидация финального Writer-текста, включая причинные связи между
  клаузами, inline-ссылка рядом с выводом, порядок partial/mixed, отсутствие
  дублей/разрыва HTML при чанкинге.
- FC-05: sent-message приёмка всех категорий, шесть различий Интерфакса,
  честные live-границы (реальная модель заблокирована отсутствием LLM
  конфигурации; живой Telegram не запускался).
