# moderation-final-acceptance-348

Независимое non-authoring evidence для `MODERATION-FINAL-ACCEPT-01` (G1) и
`MODERATION-MEDIA-RELEASE-01` (G2) на точном продукте:

- candidate: `1fa059a40d4d141e78821edc6cba1ba034c58bac`
- product code: `0e2edcdda0adadb97ca119e54da4aecea3046df9`
- product tree: `6865f72d18183cf0b5cf73a5c9ef5f8f9349be77`
- версия `2.58.348`, shop schema `55`

**Итог:** A `moderation_full_path` — **PASS 122/122**; B paid P3
`media_allow` — **PASS 119/119** (реальный L1/Writer, обычный non-owner
покупатель, виртуальные Telegram/Stars, реальный продуктовый LLM — 17 и 10
вызовов). Дополнительно: контрактная проба фильтров `31/31`, оплаченный
frozen-marker `media_allow` `38/38` (не semantic PASS), локальный визуальный
рендер `35/35`, `pytest tests/test_moderation_media_allow_filter_01.py`
`33 passed`.

Читать:

1. `RESULT.md` — русский отчёт, шаги, точные counts, тексты карточек,
   ограничения и сохранённые неудачные попытки.
2. `identity.json` — candidate/tree/product hashes/model/session/runs.
3. `checks/summary.json` — сводка machine checks; подробные отчёты — `raw/`
   и `checks/`.
4. `raw/attempts/` — честно сохранённые exploratory-прогоны с их
   фактическими FAIL; финальные результаты — `raw/full_path_report.json`,
   `raw/media_p3_report.json`, `checks/*`.
5. `screenshots/` — локальный рендер фактических текстов/кнопок 360/1024,
   **не официальный клиент Telegram** (дисклеймер на каждом изображении).
6. `SHA256SUMS` — целостность пакета.

Production/Telegram/Stars не изменялись; деплой не выполнялся.
