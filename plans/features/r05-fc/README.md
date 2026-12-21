# R05-FC (фактчек) — рабочий пакет

- База: `090e3257dab72a0fbc6dc79f376340762538ed69` (`release/2.58.373-r04`).
- Продуктовый кандидат: `dfbd5f913353cc972cd75ff1bb1fa7261d03df8f`.
- Ветка проверки: `feature/r05-fc-factcheck`.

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
