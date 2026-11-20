# W3/F-1 re-review r1: 503 unavailable vs disabled (MAC-S10-16)

Роль: Reviewer (subagent). Модель: DeepSeek V4.1 Flash 1017. Дата: 2026-11-20, локальное время 18:07 +12:00.
Режим: read-only по продукту, тестам, карте и ledger; записан только этот файл (untracked, без коммита).
Кандидат: fix/mod-acl-w3-503 @ 35c8329963fd22cc5d3730f3b6412ceb36e63429; функциональный коммит
0a8571acc9f3bfff3fcf5f6f8ce8b53a0c2ff8c8; база 26b8880c64283457434fdbec58f65e0dd3eafd25 (2.58.222).
Deploy, SSH, production, live TMA и VERIFIED не заявляются.

```json
{
  "review": "MOD-ACL-UX-01 M4A W3/F-1 corrective: 503 unavailable vs disabled in module history",
  "verdict": "NEEDS_FIXES",
  "candidate_tip": "35c8329963fd22cc5d3730f3b6412ceb36e63429",
  "functional_commit": "0a8571acc9f3bfff3fcf5f6f8ce8b53a0c2ff8c8",
  "base": "26b8880c64283457434fdbec58f65e0dd3eafd25",
  "base_version": "2.58.222",
  "candidate_branch": "fix/mod-acl-w3-503",
  "worktree": "C:/Users/main/.config/opencode/WorkspaceData/worktrees/c742e4de9e92c489/mod-acl-ux-01-1e46be007668-fdbca75b",
  "product_files": ["web/app.js", "web/index.html"],
  "test_files": ["tests/js/mod_acl_ux_m4a_w2b_history_test.js", "tools/ui_mod_acl_m4_catalog_e2e.py"],
  "product_numstat": {"web/app.js": {"plus": 16, "minus": 7}, "web/index.html": {"plus": 14, "minus": 3}},
  "full_diff": "5 files, 425 insertions, 53 deletions (including implementation.md +149); no backend/API/DDL/flags/prompts/storage",
  "base_blobs_sha256": {"web/app.js": "5c89437aa37d2b8675c6e3dfe8be6bed0f80b97c74c679ca47333756229b6a8f", "web/index.html": "ae5ac336177ecfd07e766d3b8715698cc65f8d2394c66685b42ac6bf1a062a6b"},
  "candidate_blobs_sha256": {"web/app.js": "108f440f245a46d0a8dee0e4fc58947d47a563c5769af55fa027744bef5f32ea", "web/index.html": "c3ceb1b5f619ee25c8a19eea0a1ccf2d28534e956a79bc6058836d5a9b610418"},
  "builder_claimed_candidate_blobs": {"web/app.js": "6d30c659...", "web/index.html": "77467507...", "status": "FALSE"},
  "covered_ids": ["MAC-S10-16", "MAC-S5-EMPTY-01 (adjacent invariant)", "MAC-S5-TAB-06 (adjacent invariant)"],
  "independent_runs": {
    "node_history": "397 checks, rc 0",
    "node_7_files": "235/141/397/84/207/64/75, rc 0",
    "pytest_5_files": "83 passed, 3 warnings, rc 0",
    "e2e_candidate": "M4A-CATALOG-E2E OK, failures 0, 5 viewports, rc 0"
  },
  "red_base": {"product_blobs_match_deployed": true, "node": "503 -> unavailable, actual off, rc 1", "e2e": "22 failures, key states empty/denied/off/off, rc 1"},
  "mutations": {
    "A_503_to_off": {"applied": "5 replacements", "node": "rc 1 actual off expected unavailable", "e2e_failures": 18, "matrix": ["empty", "denied", "off", "off"], "verdict": "KILLED"},
    "B_remove_unavailable_dom": {"applied": "2 HTML blocks removed (9 lines)", "node": "rc 1 static contract", "e2e_failures": 10, "panelState": "idle", "matrix": ["empty", "denied", "idle", "off"], "verdict": "KILLED"},
    "restore": "probe restored to candidate; node 397 rc 0; git status clean"
  },
  "stale_adjudication": {
    "decision": "409 is sufficient for MAC-S10-16 stale row; no new journal data-stale state required for this row",
    "basis": ["acceptance says different UI, not journal stale state", "design 4.6 canonical stale is 409 banner with diff/apply", "design 2.4/7.4 history tab only on 200/real data; no stale state defined", "design 7.3 data-stale exists as separate freshness label already deployed (stories feed, meme cards, progress)", "pending_condition artificial stale maps to 409 conflict, inducible live; data-stale is not artificially inducible read-only"],
    "caveat": "matrix stale row is the settings-conflict surface, not the journal; W3 live record must say so explicitly",
    "row_status_after_fix": "MAC-S10-16 cannot be VERIFIED after this fix; deployed-byte live run remains"
  },
  "blocking_findings": ["W3-F1-R1-EVID-01"],
  "product_blocking_findings": [],
  "non_blocking": ["W3-F1-R1-N01 canonical copy 7.3 not literal (pre-existing F-2)", "W3-F1-R1-N02 Browser Use on candidate 503 not executed; W3 live", "W3-F1-R1-N03 data-stale-as-emptiness in journal is BACKLOG_ONLY"],
  "residual_limits": ["no deployed-byte/live run", "local Playwright stub not production", "no real 403/503 session", "5-viewport screenshots are local Chromium", "no Browser Use on deployed 503 state"],
  "next_action": "Builder corrects implementation.md hash lines (no product change); re-review hash; then assemble/deploy; W3 live matrix remains"
}
```

## 1. Точный кандидат, база и границы

Проверено в candidate worktree (HEAD 35c832996, tracked tree чистый до и после прогонов; продукт не менялся).

| Проверка | Команда | Результат |
|---|---|---|
| tip и родители | `git log --oneline -3` | 35c832996 docs evidence -> 0a8571acc fix -> 26b8880c base |
| продуктовая дельта | `git diff --numstat 26b8880c 0a8571acc -- web/app.js web/index.html` | app.js 16/7; index.html 14/3 (заявленные +16/-7 и +14/-3 совпали) |
| полный diff | `git diff --name-status 26b8880c 35c832996` | 5 файлов: implementation.md (A), 2 продукта, 2 теста |
| backend/API/DDL/flags/prompts/storage | `git diff --name-only 26b8880c 35c832996 -- services handlers web/api config db prompts flags storage` | пусто |
| база = deployed 2.58.222 | sha256 блобов 26b8880c | app.js 5c89437a..., index.html ae5ac336... - совпали с w3-live 2026-11-20 section 2 |
| кандидатные блобы | `git show 35c832996:web/app.js` / `:web/index.html` + sha256 | app.js 108f440f...; index.html c3ceb1b5... |
| docs-only tip | `git diff --stat 0a8571acc 35c832996 -- web` | пусто; продукт tip-коммита равен функциональному |

Границы: продукт только frontend; backend, схема, флаги, промпты, storage не тронуты. Живой TMA, production и deployed bytes не проверялись.

## 2. Контракт F-1: source-проверка (личная)

| Пункт | Факт | Вывод |
|---|---|---|
| HISTORY_STATES | app.js:975-976: idle/loading/ready/empty/denied/off/unavailable/error | unavailable - отдельное состояние; unknown -> error (25446) |
| 503 в 5 loaders | app.js:17763 (lessons), 26074 (temporal), 26183 (module runs), 37029 (dream), 37089 (nostalgia) - все 503 -> unavailable | 5/5; grep старого маппинга 503 -> off не осталось |
| off только explicit disabled | _historyRowsFromPayload 996-998 (available:false/enabled:false); _historyLessonsParse 1021 (enabled:false/state=disabled); _historyRunsParse 1033; temporal 1004 | 200-пустота -> empty; битый конверт -> error; off не подменяет 503 |
| 403/empty/error | catch: 403 -> denied, иначе error; success: rows.length ? ready : empty | не изменены; 401/404 попадают в error как и на базе |
| тексты | historyStateText 25474-25485: unavailable "журнал временно недоступен (503) - повторите попытку"; off "журнал недоступен: функция выключена" | тексты различаются; "503" отсутствует в off |
| DOM Обзор | index.html:1455-1462: отдельные ветки unavailable и off; off без "(503)" | обе ветки есть, тексты разные |
| DOM История | index.html:1543-1552: отдельные ветки unavailable и off | обе ветки есть; deep link panelState=unavailable |
| deep link | _maybeExitHistory 25756-25765: выходит только на empty/denied/off | 503 не уводит; refresh доступен |
| pending memory | _wsTabResolve 25326-25330: forget только empty/denied/off | на unavailable запись сохраняется; тест 18 |
| non-admin | historyNeedsOwner -> denied до meta (25439-25442) | 503 не маскирует denied; запросов нет |
| 0 событий | empty рендерится только при status=empty; 403/503/off -> error/unavailable/off | "0 событий" не подменяет отказ |

Спорных мест в затронутых путях не найдено. Продуктовая реализация соответствует F-1.

## 3. Независимые прогоны (мои, candidate worktree)

| Батч | Команда | Результат |
|---|---|---|
| node history | `node tests/js/mod_acl_ux_m4a_w2b_history_test.js` | MOD-ACL-UX-M4A-W2B-HISTORY-OK, 397 проверок, rc 0 |
| node 7 mod-acl | 7 файлов `tests/js/mod_acl_ux_*.js` | 235 + 141 + 397 + 84 + 207 + 64 + 75, rc 0 |
| pytest 5 | `py -3.12 -m pytest -q -p no:cacheprovider tests/test_mod_acl_ux_01_m4_catalog.py tests/test_mod_acl_ux_01_m3_module_routes.py tests/test_mod_acl_ux_01_m4_module_params.py tests/test_mod_acl_ux_01_m1_acl_false_403.py tests/test_webapp_js_unit.py` | 83 passed, 3 warnings (2 pytest config + StarletteDeprecationWarning), rc 0 |
| e2e | `MOD_ACL_M4A_SHOTS=<temp> py -3.12 tools/ui_mod_acl_m4_catalog_e2e.py` | M4A-CATALOG-E2E OK, failures=0, 5 viewports, rc 0 |

Ключевые independent facts из e2e-отчёта candidate:
- w2b_unavailable_503: `state=unavailable`, `stateText=Журнал временно недоступен (503). Повторите попытку.`, `tab=false`.
- w2b_off_disabled: `state=off`, `stateText=Журнал недоступен: функция выключена.`, без 503.
- w2b_503_deeplink_stays: `hash=#/modules/sleep/history`, `panel=true`, `panelState=unavailable`, `panelStateText=История временно недоступна (503). Повторите попытку.`, `refreshDisabled=false`.
- w2b_s10_16_matrix: empty/denied/unavailable/off - 4 разных state и 4 разных текста; stale - `data-workspace-conflict`, текст "Настройка изменилась в другом окне ... Ваше: Выключить ... На сервере: Включить"; 5 текстов уникальны.
- 409 conflict: apply=true, load=true, diff local/server; реальный POST 1.

## 4. RED на базе и две собственные мутации

### 4.1. RED: новые тесты на старом продукте (26b8880c)

В отдельном probe-worktree product возвращён к базе: `git checkout 26b8880c -- web/app.js web/index.html`.
Хеши совпали с deployed 2.58.222: app.js 5c89437a..., index.html ae5ac336...

| Прогон | Результат |
|---|---|
| node history | rc 1: AssertionError "503 -> unavailable", actual "off", expected "unavailable" (line 413) |
| e2e | rc 1, failures=22; ключевые: "W2b 503: state off, text Журнал недоступен: функция выключена (503)."; "W2b available:false: disabled назван 503"; "W2b 503: deep link увёл с журнала"; "W2b 503: панель не показала unavailable/503"; "MAC-S10-16: состояния причин [empty, denied, off, off]"; B2 factcheck 503 и B3 summary 503 - state off |

Это подтверждает, что новые проверки не тавтологичны: на старом продукте они падают ровно на F-1.

### 4.2. Мутация A: вернуть 503 -> off (5 loaders)

В probe заменены 5 вхождений `e.status === 503) st = "unavailable"` -> `"off"`; `git diff --stat` = только app.js 5/5.

| Прогон | Результат |
|---|---|
| node history | rc 1: actual "off", expected "unavailable" |
| e2e | rc 1, failures=18; state off и текст "Журнал недоступен: функция выключена."; deep link увёл; matrix [empty, denied, off, off] |

Мутация KILLED.

### 4.3. Мутация B: удалить DOM-ветки unavailable

В probe удалены 2 блока `v-else-if ... === unavailable` в index.html (Обзор и История, 9 строк); продукт app.js не менялся.

| Прогон | Результат |
|---|---|
| node history | rc 1: "Обзор: ветка unavailable должна быть ровно одна" (0 !== 1) |
| e2e | rc 1, failures=10; Обзор state=idle с fallback-текстом; panelState=idle; matrix [empty, denied, idle, off] |

Мутация KILLED. Значит e2e действительно проверяет DOM-ветки, а не только текст в app.js.

### 4.4. Восстановление

Probe восстановлен к candidate (`git restore --source=HEAD --staged --worktree web/app.js web/index.html`), `git status --porcelain` пуст, node 397 rc 0. Candidate worktree не менялся.

## 5. Adjudication: stale в MAC-S10-16

Acceptance (owner input 2026-11-09-mod-acl-ux-01.md line 585, verbatim): "Разные причины пустоты: реально 0 событий, 403, 503, stale, disabled - разные UI."
Pending condition (requirements-map L00585): "Стенд различает четыре причины пустоты (no-data/scope/filtered/none). Требование строки шире: 0 событий, 403, 503, stale и disabled должны выглядеть по-разному. Условие закрытия: живой прогон с искусственным 403/503/stale на задеплоенном SHA."

В design-m3-2026-11-16 есть два разных stale:
1) section 4.6, строка "stale 409": баннер "Настройка изменилась в другом окне", diff "ваше/на сервере", "Применить снова"/"Оставить серверное" - состояние модуля/настройки.
2) section 7.3, строка "stale": заголовок "Данные устарели", тело "Последнее обновление: <time>.", действие "Обновить" - свежесть данных.

Что реально в выкаченном 2.58.222 и в candidate:
- stale 409: `[data-workspace-conflict]` (index.html:1264-1278) и `[data-module-conflict]` (8304-8312), отдельный текст и diff; e2e воспроизводит реальный 409 (POST -> conflict_mode) и видит баннер.
- data-stale: `storiesFeedStampShort` "данные устарели" (app.js:18182), meme card `data_state=stale` -> "данные устарели" (3607-3613), progress stale (2989-2992); все три уже в deployed и отличны от пустоты.
- history journal: design 2.4/7.4 задают вкладку "История" только на 200 с реальными данными; section 4.6 не задаёт для журнала состояние stale; в candidate нет и не должно быть нового stale-состояния журнала.

Adjudication: 409 достаточно для строки MAC-S10-16, отдельное data-stale состояние журнала для этой строки не требуется. Обоснование:
1. Acceptance требует "разные UI", а не "stale-как-пустота в журнале". Пять причин разведены по UI: 0 событий/empty, 403/denied, 503/unavailable, disabled/off, stale/409 (плюс data-stale labels на своих поверхностях).
2. Канонический stale для модульной поверхности в frozen design - именно 409 (section 4.6); он индуцируется легально (два окна + существующий POST) и потому совпадает с "искусственным stale" в pending_condition. Data-stale ("Данные устарели") нельзя индуцировать в read-only живом прогоне без старения/записи данных, поэтому он не может быть обязательным элементом "искусственного stale" на deployed SHA.
3. Введение отдельного stale-состояния журнала было бы новым контрактом (design 2.4/4.6/7.4 его не содержат), а не исправлением F-1; корректная дислокация - BACKLOG_ONLY, не этот фикс.
4. Оговорка: матрица Builder использует 409-баннер на другой поверхности (settings/workspace), а не journal; это допустимо для cross-surface acceptance, но W3 live record обязан явно назвать поверхность, иначе строка будет overclaimed.

Следствие для строки: MAC-S10-16 после этого фикса НЕ становится VERIFIED. Нужен deployed-byte live прогон (deploy fix -> deployed SHA) с искусственным 403/503/409 и записью селекторов/текстов; 0 событий и disabled требуют реальных данных; реальная non-editor роль остается MAC-S2-84. Это W3, не дефект candidate.

## 6. Findings

### W3-F1-R1-EVID-01 (IN_SCOPE, evidence; blocking for release-preparation proof) - ложные candidate blob hashes

- Где: `plans/features/mod-acl-ux-01/evidence/m4a/w3-503-fix/implementation.md` section 2, строки 45-48, коммит 35c832996 ("correct ... candidate blob hashes").
- Заявлено: `web/app.js` = `6d30c659...`, `web/index.html` = `77467507...`; ссылка на `git cat-file -p HEAD:<path> | sha256sum`; примечание про CRLF.
- Факт (repro): `git show 35c832996:web/app.js | sha256` = `108f440f245a46d0a8dee0e4fc58947d47a563c5769af55fa027744bef5f32ea`; `git show 35c832996:web/index.html | sha256` = `c3ceb1b5f619ee25c8a19eea0a1ccf2d28534e956a79bc6058836d5a9b610418`. Ни LF, ни CRLF, ни UTF-8 BOM/UTF-16 варианты блоба не дают 6d30c659/77467507 (проверены sha256: LF 108f440f, CRLF 393ceea0; index LF c3ceb1b5, CRLF a6f1c792). Предыдущий коммит 0a8571acc содержал верные 108f440f/c3ceb1b5.
- Expected: в evidence указаны фактические блобы candidate (108f440f.../c3ceb1b5...) либо хеши удалены; примечание про CRLF удалено или исправлено.
- Actual: ложные 6d30c659.../77467507..., поданные как "correct".
- Impact: deployed-byte identity для W3 closure будет сверяться с неверными ожидаемыми значениями; возможен ложный fail или маскировка расхождения. Продукт/тесты не затронуты.
- Disposition: IN_SCOPE (candidate evidence). Fix: только 2 строки evidence, без продукта/тестов. После исправления нужен минимальный re-review хешей; полный re-audit не нужен.
- Severity: medium (proof integrity); product severity: none.

### Non-blocking

- W3-F1-R1-N01: дословный копирайт design 7.3 ("Сервис временно недоступен", "Последняя успешная проверка", "Данные устарели") не реализован; это pre-existing F-2 из mac-s10-16, не F-1. Acceptance требует "по-разному", а не дословно. BACKLOG_ONLY.
- W3-F1-R1-N02: Browser Use на candidate 503-состоянии не выполнялся; локальный Playwright/Chromium 5 viewports - детерминированный слой, W3 live остается. Ограничение доказательства, не дефект.
- W3-F1-R1-N03: data-stale-как-пустота в журнале - BACKLOG_ONLY (новый контракт, см. section 5).

## 7. Ограничения и что остается W3 live

- Живой deployed-byte прогон не выполнялся; e2e - локальный Playwright/Chromium + HTTP-стаб, не production и не Telegram WebView.
- Реальная Mini App сессия с 403 не наблюдалась; W3/2.58.222 не имел valid сессий. Fabricated initData не использовался (owner input 2026-11-09-vector-memory-denied-live.md).
- Local e2e не доказывает deployed bytes: нужен deploy точного candidate/release, затем deployed SHA + served app.js/index.html sha256 + матрица 503/403/409/0/disabled на deployed поверхности.
- Искусственный 503 на deployed SHA: способ индуцирования должен определить DevOps/Orchestrator безопасно; локальный стаб не замена. Если 503 нельзя индуцировать без риска, честно фиксировать это как ограничение и не подменять нулем.
- Browser Use на deployed 503/409 не выполнялся; 5 viewports screenshots сделаны локальным Chromium. W3 live должен включать Browser Use на реальной странице журнала (desktop/390) для unavailable/off/409.
- 0 событий и disabled на production требуют реальных данных; stale 409 можно индуцировать двумя окнами; 403 - только реальной non-editor ролью/сессией или approved test identity (не fabricated initData).

## Verdict

**NEEDS_FIXES.** Продуктовая часть F-1 корректна: 503 -> unavailable во всех 5 loaders, off только explicit disabled, 403/empty/error не изменены, deep link на 503 остается panelState=unavailable, pending memory сохраняется, обе DOM-ветки и тексты различны. Независимо: node 397, 7 node-файлов 1203 проверки (235 + 141 + 397 + 84 + 207 + 64 + 75), pytest 83 passed, e2e failures=0; RED на базе 22 failures, мутации A/B убиты (18/10 failures).

Единственный блокер - evidence, не продукт: implementation.md в tip-коммите 35c832996 указывает ложные candidate blob hashes (6d30c659.../77467507... вместо 108f440f.../c3ceb1b5...), хотя сам коммит назван "correct ... candidate blob hashes". Это ломает machine-checkable deployed-byte proof для W3, поэтому кандидат нельзя передавать в release preparation без исправления 2 строк evidence. После исправления хешей - минимальный re-review (hash recompute), затем assembly/deploy.

MAC-S10-16 остается НЕ VERIFIED: 409-sufficient adjudication снимает необходимость нового data-stale состояния журнала, но deployed-byte live матрица 403/503/409/0/disabled еще не выполнена. Row status, map и ledger этим файлом не менялись.

**W3 live remaining:** deploy exact fix/release -> deployed SHA + served bytes sha256 -> live artificial 409 (two windows) and 503 (approved safe method), real 403/non-editor session (MAC-S2-84), 0 events and disabled from real data; Browser Use on desktop and 390; only then binding.
