# M2 — вердикт на текущих байтах `8daef97c8` (2.58.275)

Дата: 2026-11-29, ред. r2 (после ревью r1: F1–F6). Инкремент A по
`MOD-ACL-UX-01`: вердикт M2 на кандидате и доказательства `MAC-S10-04`,
`MAC-S10-20`, `MAC-M2-01`. Продуктовый код не менялся: правки только в
`tests/js/`, `tools/ui_acl_m2_race_e2e.py` (испытательный инструмент) и этой
папке evidence.

| Что | Значение |
|---|---|
| Кандидат (продукт) / база | `8daef97c86307327d93a932de9cb2e6f11f1dbb2` (2.58.275) |
| Ветка | `feat/mod-acl-m2-verdict-2026-11-29` |
| Прод | `GET https://admin-bot.duckdns.org/healthz` → 200, `version=2.58.275` |
| Продуктовые байты | не менялись (`git diff --quiet 8daef97c8 HEAD -- web services` = 0) |
| Деплой | не выполнялся |

Ревью r1 (`review-r1.md`, приложен без изменений) верно указало: старый E2E
был слеп — `time.sleep` внутри синхронного `page.route` сериализовал доставку,
«медленный старый» ответ приходил первым, поздней перезаписи не создавалось,
а выборка 50 мс не видела транзиентов. В r2 инструмент переписан: ответы
управляются `asyncio`-шлюзами, порядок детерминирован, оракул событийный.

## 1. Что изменено в испытательном инструменте (F1)

`tools/ui_acl_m2_race_e2e.py`:

* интерцепция `/api/*` — **async** `page.route` + `asyncio.Event` (синхронный
  `time.sleep` больше не участвует и ничего не сериализует);
* порядок доставки трёх ответов на три смены чата детерминирован:
  **новый чат C (200) → старый B (403) → самый старый A (200)**; каждый старый
  ответ ждёт доставки предыдущего, поэтому приходит ПОСЛЕ актуального и
  создаёт реальную попытку поздней перезаписи;
* оракул событийный, не выборочный:
  `configVersion` должен вырасти ровно на 1 (применён только ответ C),
  `scopeEpoch` — ровно на 3; производные счётчики applied = 1, rejected = 2;
  итоговые `configItems`/`modules`/`configChatUpdatedAt` — от C; поздняя 403
  не выставила баннер/status. Сэмплинг 5 мс оставлен страховкой
  (`late_overwrites`), но решает не он;
* флаг `--mutate-scope-guard` (или `MOD_ACL_M2_MUTATE_SCOPE_GUARD=1`) подменяет
  **только в памяти сервера** тело `_scopeGuard` на `return true`;
  файл `web/app.js` не меняется. Исправный код обязан давать PASS, мутация —
  FAIL;
* проверка двойного клика (MAC-S10-03 UI) сохранена без изменений контракта.

## 2. Строки карты: проверка → факт → вердикт

| Строка | Требование | Чем проверено | Факт | Предлагаемый статус |
|---|---|---|---|---|
| **MAC-S10-04** | Три последовательные смены чата в UI; поздний API-ответ не перезаписывает карточки более нового чата (stale request race) | `tests/js/mod_acl_ux_m2_scope_race_test.js` (29 проверок, green; мутация RED) + исправленный Playwright `tools/ui_acl_m2_race_e2e.py` (событийный оракул) | Node: гвард отбрасывает поздние B/A и позднюю 403 в любом порядке. E2E: порядок ответов ровно `C → B(403) → A`, `configVersion 1→2` (+1), applied=1, rejected=2, `scopeEpoch` 0→3, итог — C (`value=false`, `title='Модуль чата C'`, `updated_at=10:00Z`), late overwrites = 0. Мутация `return true`: `configVersion 1→3` (+2), applied=2, rejected=1, итог — A (`value=true`, `title='Модуль чата A'`, `09:00Z`), late overwrites = 52 → `MOD-ACL-M2-RACE FAIL` | REVIEW → Reviewer решает VERIFIED. `live_required=false`; условие карты допускает явную строку вердикта ревьюера на этот E2E, и теперь E2E различает исправный/сломанный гвард |
| **MAC-S10-20** | Отложенный результат задачи, запрошенной до выключения, не публикуется в уже отключённый чат | `pytest tests/test_mod_acl_ux_m2_inflight.py -q` → 6 passed, в т.ч. `test_deferred_meme_not_published_after_chat_off` | `sent == []`, `published is False`, `reason == SKIP_INITIATIVE_DISABLED`, `deferred_active_row(...) is None`, байты удалены — терминальное закрытие без доставки и без «догрузки» при включении | **PENDING** (F3): условие карты — «реальное событие»; тест покрывает путь, живой прогон не проводился. Тест валиден, статус не повышается |
| **MAC-M2-01** | Сводная веха среза M2: canonical GLOBAL→CHAT + адаптеры + интеграционные тесты; закрывается после **всех** строк M2, включая живые наблюдения | Count по `requirements-map.json` (planning checkout `a1c5d19a1`) | M2: 49 строк = **39 VERIFIED / 10 PENDING**; PENDING: 7 live-required (`MAC-S2-81`, `MAC-AC-02`, `MAC-S15-1-01`, `MAC-S2-TT-2/3/6`, `MAC-S2-AX-05`) + `MAC-S10-04`, `MAC-S10-20`, `MAC-M2-01` | **PENDING** — условие вехи не выполнено; VERIFIED не заявляется |

## 3. Прогоны (кандидат `8daef97c8`; exit-коды в шапке каждого файла)

| Команда | Exit | Результат | Артефакт |
|---|---|---|---|
| `node tests/js/mod_acl_ux_m2_scope_race_test.js` | 0 | `MOD-ACL-UX-M2-SCOPE-RACE-OK — 29 проверок` (UTF-8) | `runs/node-scope-race.txt` |
| `MOD_ACL_M2_MUTATE_SCOPE_GUARD=1 node …` | 1 (ожидаемо) | RED: применены `configVersion: 2`, `title: 'Модуль чата B'` | `runs/node-scope-race-mutated.txt` |
| `python tools/ui_acl_m2_race_e2e.py --out <temp>` | 0 | `MOD-ACL-M2-RACE OK`: order C→B→A, applied=1, rejected=2, version 1→2, epoch +3, late=0 | `runs/e2e-playwright.txt`, `runs/m2-race-e2e-8daef97c8.json` |
| `python tools/ui_acl_m2_race_e2e.py --mutate-scope-guard …` | 1 (ожидаемо) | `MOD-ACL-M2-RACE FAIL`: applied=2, rejected=1, version 1→3, итог — A, late=52 | `runs/e2e-playwright-mutated.txt`, `runs/m2-race-e2e-8daef97c8-mutated.json` |
| `pytest tests/test_mod_acl_ux_m2_inflight.py -q` | 0 | 6 passed (включая `test_deferred_meme_not_published_after_chat_off`) | `runs/pytest-inflight.txt` |
| `node tests/js/mod_acl_ux_m4_catalog_test.js` | 0 | `M4A CATALOG OK — 207 проверок` | `runs/node-m4-catalog.txt` |
| `pytest tests/test_mod_acl_ux_m5b_shared_review.py tests/test_asap8_f5_module_truth.py -q` | 0 | 30 passed | `runs/pytest-regression.txt` |

Окружение: Node v24.16.0; Python 3.12.0, pytest 9.1.1 (venv основного checkout,
cwd = worktree кандидата); Playwright/Chromium локально. Прогоны read-only:
`/api/*` перехвачены, Telegram-клиент и прод не затрагивались. E2E-скриншот —
один viewport 1280×900, вспомогательный.

Артефакты и SHA-256 (пересчитаны после исправления; см. `runs/`):

```
184b26df75266d482995f73dfa54cebdff7ec8c952bc2b6d286c15cfc07410c6  4078  runs/m2-race-e2e-8daef97c8.json
b81fb965279d75b40cde28194da418c145f3cc10bb34c2d1d251d89b005c5a0e  4079  runs/m2-race-e2e-8daef97c8-mutated.json
3975b101d6767415f11c6694a57e10b752c3dd169c9b88db8a7d9cdaf802fd08 174164  runs/m2-race-stale-config.png
83b01b6f0e1e16acde9cac48c524e4f224d83b9235a77ed30cc539cf518fe16f  1782  runs/e2e-playwright.txt
f1f6696969ee13133fcdf37b0bdbc3c07d85aff2ce039de61bf61dbc864f9fab  1785  runs/e2e-playwright-mutated.txt
1998292f2a1a20716ce931a7985f6b0803cd97204edc027be0f6f55da101c51e   179  runs/node-scope-race.txt
271d1f32923cb28218b331f93f8d6f94872340ca52f4145459d2a191e106ae13   855  runs/node-scope-race-mutated.txt
390d96e4ee8ab33b78b30ec49163acd4b4f9fedb08584ec1f51a9f6a2a82cf68  1513  runs/pytest-inflight.txt
6c25c2012f7b5f2f14135674e0dd8c7fd67d0e0c4151a6ab7c2dca030f152991   178  runs/node-m4-catalog.txt
cff092d48f6e8dabf45c78e377738e52bab73a453c0695ea468e281628007ad1   320  runs/pytest-regression.txt
```

## 4. Мутационная проверка (до/после исправления)

| Версия инструмента | Исправный `_scopeGuard` | Мутация `return true` |
|---|---|---|
| r1 (`time.sleep` в `page.route`, выборка 50 мс) | OK | **ложный OK** (старый ответ приходил первым) |
| r2 (async routes + `asyncio.Event`, событийный оракул) | **PASS**: applied=1, rejected=2, version 1→2, итог C, late=0 | **FAIL**: applied=2, rejected=1, version 1→3, итог A, late=52 |

Node-юнит независимо даёт ту же картину: обычный прогон — 29 проверок green,
`MOD_ACL_M2_MUTATE_SCOPE_GUARD=1` — RED на позднем ответе B. Продуктовые байты
`web/app.js` в обеих мутациях не менялись.

## 5. Честные ограничения

1. **Топология ветки (F6).** База `8daef97c8` не содержит
   `plans/features/mod-acl-ux-01/requirements-map.json` и
   `evidence/m2/m2-race-e2e-dd52cbf9.json` — они прочитаны из planning
   checkout `master @ a1c5d19a1`; evidence лежит на продуктовой ветке и для
   привязки строк требует merge в planning line. `expected_evidence` карты
   указывает `evidence/m2/mac-s10-04.md`, `mac-s10-20.md`, `mac-m2-01.md`, а
   здесь собран общий `verdict-2026-11-29/index.md` — при `strict_evidence`
   путь нужно согласовать/привести при merge.
2. **E2E ≠ прод-наблюдение.** Playwright запускает точные байты кандидата на
   локальном сервере, `/api/*` перехвачены; реального Telegram-клиента и
   сетевого джиттера нет. Версия прода подтверждена `/healthz` (2.58.275),
   побайтовый хеш прод-`app.js` не снимался.
3. **Изоляция node-юнита.** Заглушены побочные эффекты смены чата, не
   относящиеся к гонке (relations/status/stories/speech/история/права);
   проверяемый путь `setActiveChat → scopeEpoch++ → loadConfig → _scopeGuard`
   — реальный код `web/app.js`.
4. **MAC-S10-20** живым событием не подтверждён; тест валиден, но условие
   карты («реальное событие») не выполнено → статус остаётся PENDING.
5. **MAC-M2-01** не закрывается тестами: семь live-required строк M2 требуют
   наблюдений на реальных чатах/проде; инкремент их не выполнял.
6. **F4 (note).** `tests/js/mod_acl_ux_m2_scope_race_test.js` не подключён к
   pytest/раннеру (package.json в проекте нет) — это предсуществующий
   проектный долг (`plans/backlog.md`, F-BAR-05), так же устроены остальные
   `tests/js/mod_acl_ux_*`; регрессионная защита остаётся ручной.
7. **F5 (note).** `runs/node-scope-race.txt` перезаписан явно в UTF-8 (без
   OEM-кодировки консоли); маркер читается как
   `MOD-ACL-UX-M2-SCOPE-RACE-OK — 29 проверок`.
8. **Визуальная часть.** Продуктовый UI не менялся; обязательная пара
   Playwright + Browser Use для визуальных изменений не применяется.

## 6. Рекомендация (решение о статусах — за Reviewer)

* `MAC-S10-04` → **REVIEW**: исправленный E2E различает исправный и сломанный
  гвард, появился именованный детерминированный юнит; при принятии — VERIFIED.
* `MAC-S10-20` → **PENDING**: условие карты требует реального события; тест
  подтверждён, но статус не повышается.
* `MAC-M2-01` → **PENDING** до закрытия live-required строк M2.
* Деплой не требуется и не выполнялся; продуктовые байты не изменены.
