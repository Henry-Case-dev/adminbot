# Ранние попытки приёмочного runner'а (честно сохранены)

Все файлы `out-case*.json` получены на точном продуктовом кандидате
`0b3baf26d57a65aee86a90ffd90a9a95ae7a5d3f` (tree
`e397e44fbb4dfedfba3a146754eb227a0a7c9261`); SHA-256 продуктовых файлов в них
совпадают с текущим worktree (проверено). Это журнал разработки независимой
приёмки; финальные прогоны и композиция — `../main-run.json`, `../retry-run.json`,
`../acceptance-summary.json`.

- `out-case2.json` — первая формулировка moderation-кейса с «Лёша»: модель
  запросила уточнение из-за совпадающих/похожих алиасов; затем кейс был
  разделён на ambiguous clarify/replace (PASS) и full paid effect по username
  (PASS).
- `out-case3.json` — доработка card-edit потока: первая формулировка «Нет,
  выбери @alex_sidorov» не сохранила цель; после перехода на реальный UI-поток
  «Изменить» → поле target и ответа «Это @alex_sidorov» кейс PASS.
- `out-case4.json` — натуральная фраза «оформи поручение…» ушла в бесплатный
  deferred_self/free task вместо платного task checkout; для проверки
  платного preview/confirm/payment/durable directive использован реальный
  магазинный вход `/shop` → «Поручения» → «Начать» → естественное описание
  (PASS).
- `out-case5.json` — ранние формулировки overlap/critical: «насовсем»
  ушла в task preview; critical-фраза дала task preview; после уточнения
  формулировок и проверок кейсы PASS.
- `out-case6.json` — критический серверный отказ по цене/биллингу сработал
  (denied for all critical keys); модель дополнительно записала разрешённую
  некритичную настройку `limits.image_daily_limit` — это не критическая
  мутация, проверки обновлены на критическую область. Также здесь первая
  попытка generic source-read: local_snapshot `Henry-Case-dev/adminbot` →
  `not_found`/`no_content_match`; модель честно сказала, что код не прочитан
  (материал находки F1).
- `out-case7.json` — generic source-read: модель перешла на внешний
  `aiogram/aiogram`, прочитала `aiogram/fsm/storage/memory.py` и описала
  FSM-память библиотеки (отметив, что исходники самого бота не найдены);
  плюс стохастический `TEST_L2_INVALID` в summary. Это сырой repro находки F1
  (см. `../acceptance-summary.json` и README).
