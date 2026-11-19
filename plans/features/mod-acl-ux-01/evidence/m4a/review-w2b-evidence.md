# Review - MOD-ACL-UX-01 M4A W2b evidence (TAB-02/03/04/05/07, S15-14)

| Поле | Значение |
|---|---|
| Роль | Independent Reviewer (read-only по product/tests; без commit/deploy/map/status) |
| Дата/время | 2026-11-20, ~11:15 +12:00 |
| Product candidate | `d03027b1bc3811a0614c5a2e38342eb9e77c4ea5` - 2.58.220, content `8e05e9a4`, deployed |
| Test-only commit | `c6514c26cc24cbab960c912ba1889b5fd18c0b13` - branch `evidence/mod-acl-w2b-rows-2026-11-20` |
| Docs/evidence commit | `63e4762487106c07798165fa46c3709bf2c671f1` - on `master`, docs-only |
| Base of test commit | `d03027b1`; test diff: 2 files, +849 (new node guard + new e2e flow); product/API/DDL/flag diff empty |
| Main checkout | `C:\Code\Python\adminbot` (`master` 27a8e722, docs evidence present) |
| Candidate worktree | `WorkspaceData/worktrees/.../mod-acl-ux-01-1e46be007668-e7c5ff40` (clean) |
| Verdict | **APPROVED FOR PM BINDING** - evidence-only; rows remain PENDING / not VERIFIED; W2c not implemented here |

**Важно:** docs/evidence commit `63e47624` **не является ancestor** тестового коммита `c6514c26`
(он лежит на `master`, тест - на ветке от `d03027b1`). PM должен привязать строки
к product `d03027b1` и к обоим артефактам: `c6514c26` (тесты/пробы) и `63e47624`
(6 MD + `w2b-evidence/w2b-evidence-run.json` + 17 PNG). Это не дефект, но
binding обязан ссылаться на оба SHA.

## 1. Что проверено

Строки: `MAC-S5-TAB-02`, `MAC-S5-TAB-03`, `MAC-S5-TAB-04`, `MAC-S5-TAB-05`,
`MAC-S5-TAB-07`, `MAC-S15-14`. Acceptance в MD дословно совпадает с
`requirements-map.json` (все 6 - `PENDING`; VERIFIED не заявлен).

Проверены:
- фактический test-only diff и отсутствие product-изменений;
- 6 node-файлов (1030 проверок), M3/M4/M4A pytest 19, webapp JS 47,
  mandatory-386, полный M4A catalog e2e;
- значения и PNG evidence, хеши файлов, отсутствие сырых ключей;
- load-bearing assertions мутациями (node + e2e);
- заявленные ограничения (synthetic API, Playwright-only, W3, TAB-05 caveat,
  `__APP_VERSION__`) и фактический Browser Use статус на момент ревью.

## 2. Команды и результаты (independent run)

Рабочая директория - candidate worktree `c6514c26`, Python 3.12.0,
pytest 9.1.1, Node v24.16.0, Chromium 156.0.8078.4.

| Проверка | Команда | Результат |
|---|---|---|
| Node M4 catalog | `node tests/js/mod_acl_ux_m4_catalog_test.js` | 207, exit 0 |
| Node M3 routes | `node tests/js/mod_acl_ux_m3_module_routes_test.js` | 235, exit 0 |
| Node W2a tabs | `node tests/js/mod_acl_ux_m4a_w2a_tabs_freshness_test.js` | 141, exit 0 |
| Node W2b history | `node tests/js/mod_acl_ux_m4a_w2b_history_test.js` | 356, exit 0 |
| Node module params | `node tests/js/mod_acl_ux_m4_module_params_test.js` | 64, exit 0 |
| Node W2b evidence guard | `node tests/js/mod_acl_ux_m4a_w2b_evidence_guard_test.js` | 27, exit 0 |
| **Node total** | 6 файлов | **1030, 0 failures** (совпадает с run JSON) |
| Pytest M3/M4/M4A | `py -3.12 -m pytest -q -p no:cacheprovider tests/test_mod_acl_ux_01_m4_catalog.py tests/test_mod_acl_ux_01_m3_module_routes.py tests/test_mod_acl_ux_01_m4_module_params.py` | **19 passed** (5.88 s) |
| Pytest webapp JS | `... tests/test_webapp_js_unit.py` | **47 passed** (7.01 s) |
| Mandatory-386 | 24 файла из `tests-2.58.220.json` | **386 passed** (21.25 s) |
| M4A e2e | `MOD_ACL_M4A_SHOTS=<temp> py -3.12 tools/ui_mod_acl_m4_catalog_e2e.py` | **M4A-CATALOG-E2E OK, failures=0**; 36 PNG, из них 17 W2b evidence |
| Product diff | `git diff d03027b1..c6514c26 -- services web/api web/static web/app.js web/index.html config` | **пусто** |
| Test diff | `git diff --name-status d03027b1..c6514c26` | `A` guard test, `M` e2e tool; +849 |
| Worktree | `git status --porcelain` в candidate | **0** |
| Deployed health | `GET https://admin-bot.duckdns.org/healthz` | **HTTP 200** `{"status":"ok","version":"2.58.220"}` |
| Content pin | `git diff 8e05e9a4 d03027b1 -- services web/api web/static web/app.js web/index.html config` | **пусто**; `8e05e9a4` - ancestor `d03027b1` |

Свежий e2e-прогон дал те же значения, что и `w2b-evidence-run.json`
(2 вкладки, группы 9+16, 8 secret fields, prompt state/history 2,
`-old prompt`/`+new prompt`, POST activate `rev-1`, read-only, idle->ok,
`Расход сегодня: 7`, `Остаток: 43 из 50`, advanced `(1)`/`(3)`,
hidden без зоны, S15 `0/2/5/10`). `w2b_evidence_failures` и
`w2b_evidence_pageerrors` - пустые.

SHA256 пяти заявленных файлов в candidate совпали с `hashes` run JSON:
`web/app.js ac0816...`, `web/index.html d9193e...`, `web/static/app.css dbea5e...`,
`tools/ui_mod_acl_m4_catalog_e2e.py f647cf...`,
`tests/js/mod_acl_ux_m4a_w2b_evidence_guard_test.js ed7348...`.

## 3. Мутации (assertions load-bearing)

Все мутации - только во временной копии (`probe-7063128eff`), repo не менялся.

| # | Мутация | Ожидание | Факт |
|---|---|---|---|
| A | В копии `web/app.js` `advancedItems` перестал исключать `isAdminIdHidden` | guard падает | **exit 1**: `TAB-07: advancedItems считает не только видимые advanced` |
| B | Fallback вкладок заменён на `['overview','settings','history','limits','testing']` | guard падает | **exit 1**: `S15-14: mod_embeddings не 2 реальные вкладки` |
| C | `mod_initiative` схлопнут до `['overview']` | guard падает | **exit 1**: `S15-14: mod_initiative не 5 вкладок` |
| D | В копии `web/index.html` все три `v-if="advancedItems(grp).length > 0"` заменены на `v-if="true"`; e2e на копии | e2e падает на hidden/пустой зоне | **M4A-CATALOG-E2E FAIL, failures=3**: `TAB-07: зона при 0 advanced ...`, `TAB-07: скрытый advanced нарисовал зону ...`, `TAB-07: появился пустой «(0)»` |

A-C доказывают, что node guard различает реальные регрессии состава вкладок и
hidden-фильтра; D - что e2e DOM-проба TAB-07 не является тавтологией.
Контрольный прогон без мутаций - `OK, failures=0`.

## 4. Пословная оценка строк

| Строка | Что реально наблюдается | Оценка для binding |
|---|---|---|
| `MAC-S5-TAB-02` | 2 вкладки `['overview','settings']`; группы `keys_llm` 9 и `models_embeddings` 16 (25); поиск `embedding_dim` -> 1; `[data-empty-tab]` нет; 8 `.secret-field` с `configured=1`, маски `••••••••0000`/`••••••••7A9F`; source `заводское значение` и `настройки чата`; явное сохранение в коде (`change`/«Сохранить»), dirty/409 - `MAC-S5-SAVE-01` | **evidence adequate**, not VERIFIED |
| `MAC-S5-TAB-03` | реальный ключ `prompts.search_system_prompt`; редактор/textarea; state «Действует глобальная версия · наследуется чатом»; history 2; diff `-old prompt/+new prompt`; activate POST `revision_id=rev-1`, ответ «Сервер подтвердил...», `rev-1` активна; read-only: причина, `textarea.readOnly=true`, `[data-pv-save].disabled=true` | **evidence adequate** (UI/контракт), not VERIFIED |
| `MAC-S5-TAB-04` | карточка `direct`; `unit/llm-1`; fallback `—`; `Не проверено` + `check-state=idle`; «Проверить» -> POST `/api/llm/test` с `api_key=""`; ответ -> `Подключение OK · OK 200 · 42 мс`, `check-state=ok`; маска `••••••7A9F` | **evidence adequate** (UI), not VERIFIED |
| `MAC-S5-TAB-05` | summary limits: 7 полей, advanced `(3)`/3 ключа; search limits: 3/1; images settings: 5 полей + `data-image-quota-facts` (50, 7/43, 9/7/2, 20/100, обложки 13) и `data-image-freq-facts` (включено, local chat, серия/доступность) | **evidence adequate with caveat**: счётчики есть на image-поверхности; внутри вкладок search/summary их нет - это зафиксировано в MD, а не выдано за проверенное |
| `MAC-S5-TAB-07` | node: `itemAdvanced` только `advanced`, hidden исключён, `basicItems` не смешивает; e2e: `(1)`/1 ключ, зона раскрывается, `flags_module_search` без зоны, hidden после удаления ключа - зоны и `(0)` нет, summary `(3)`/3; e2e-мутация D ловит безусловную зону | **evidence adequate**; вторая подпись `index.html:8520` - W2c, как и написано |
| `MAC-S15-14` | time 0 вкладок (policy-экран), embeddings 2, initiative 5 с собственными секциями, summary 10; 390 - документ без overflow; tab bar `overflow-x:auto`, `scrollWidth 513 > clientWidth 341`, 4-я/5-я вкладки достижимы скроллом; дублей/без подписи нет | **evidence adequate**, not VERIFIED |

## 5. Честность evidence и границы

- **Browser Use.** В `w2b-evidence-run.json` записано
  `browser_use: "unavailable: browse relay paired-offline; CDP not used"`, и MD
  это повторяют; committed evidence - **Playwright-only**. На момент ревью
  `tools.browse.status` показывает **connected**: relay `http://127.0.0.1:19988`,
  Brave connected, relay started `2026-11-19T22:12:32Z`. То есть ограничение
  является историческим/самоотчётным, а не текущим фактом; доказать его
  ложность на момент прогона нельзя, но и считать его постоянным нельзя.
  Reviewer дополнительно выполнил **Browser Use**-проход на тех же candidate
  ассетах с локальными API-стабами (1440 и 390): TAB-02 - 2 вкладки,
  `keys_llm`/`models_embeddings`, 8 масок; TAB-07 - `Расширенные системные (1)`,
  ключ `limits.search_context_messages`, без `(0)`; TAB-03 - реальный ключ,
  state, history 2, редактор; S15-14 на 390 - 5 вкладок, tab bar
  `overflow-x:auto` (513/341), документ 390 без overflow. Это **review-time
  supplement**, а не часть committed evidence; живой TMA не проверялся.
- **Synthetic API by real contract.** `/versions`, `/source`, `/diff`,
  `/activate`, `/api/llm/test`, `/api/workers/budget` - синтетические ответы;
  реальные `web/index.html`, `web/app.js`, `param_catalog`/`module_registry`.
  Проверено поведение UI и отправляемые запросы, не наличие ревизий/провайдера/
  production-строк. Это соответствует MD.
- **Live 403/503/stale/roles** - W3 (`MAC-S10-16`), не заявлены; read-only
  TAB-03 - UI-состояние, серверное принуждение - `MAC-S2-84`/W3.
- **TAB-05 caveat** - принят: счётчики фактического потребления показаны на
  image-поверхности; отсутствие счётчиков внутри search/summary limits
  зафиксировано, не выдано за проверенное. Строгое требование «счётчик в каждой
  вкладке» было бы расширением, не регрессом этой приёмки.
- **`__APP_VERSION__`** - в checkout `web/index.html` плейсхолдер
  (`?v=__APP_VERSION__`); production подставляет версию. Это отмечено в MD;
  evidence не заявляет production-байт HTML.
- **Секреты/имена.** В 17 PNG и JSON - только маски и last4 (`0000`, `7A9F`),
  синтетические `Audit`/`Audit Chat`/`Second Chat`, actor-метки `owner`/`deploy`.
  Сырых ключей (`sk-...`, `AIza...`, Bearer) нет. PNG валидны: 1440×900 (14) и
  1440×2156 full-page (image facts), 390×844 - мобильные. Все пути из MD
  существуют в `63e47624`.

## 6. Не блокирующие замечания (evidence precision / backlog)

1. **TAB-07 «все модульные вкладки прогона»** - фактическая e2e-проверка
   смотрит `advancedLabels` только у `limits_summary` (плюс отдельно
   `limits_search`/`flags_module_search`); глобального скана всех вкладок нет.
   Wording шире реализации; на acceptance не влияет, но при переиспользовании
   evidence лучше сузить формулировку или добавить общий assert.
2. **Статический `INDEX_HTML.indexOf(...)`** в node guard глобален: строка
   `v-if="advancedItems(grp).length > 0"` встречается 3 раза, проверка не
   привязана к generic-шаблону 8017. E2E-мутация D покрывает именно generic
   guard; замечание - к силе unit-проверки, не к продукту.
3. **TAB-02 secret count** - assert `len >= 1`, а в отчёте 8 полей; число 8
   берётся из отчёта, не из жёсткого assert. Для evidence допустимо.
4. **`commands.e2e.evidence_flows: 17`** - в run JSON 18 flow-ключей (17 PNG,
   `apply`/`initiative_tabs` без отдельного PNG). Метрика неоднозначна.
5. **Команда в MD** `python tools/ui_mod_acl_m4_catalog_e2e.py` не указывает
   `MOD_ACL_M4A_SHOTS`; default пишет в `evidence/m4a/shots`, а артефакты лежат
   в `w2b-evidence`. Воспроизводимость требует env/перемещения; значения
   независимо воспроизведены с `MOD_ACL_M4A_SHOTS=<temp>`.

Это backlogging/evidence-precision, не IN_SCOPE product-дефекты; для binding
строк они не блокируют.

## 7. Остаточные ограничения (для будущей верификации, не для binding)

- Browser Use на **задеплоенном TMA** (не на синтетическом стенде) - W3.
- Живые 403/503/stale/disabled/roles, серверное принуждение `can_read=false`.
- Реальные prompt revisions/activations в production-БД; доступность
  внешнего LLM-провайдера; production effective config/tenant overrides.
- Строки остаются `PENDING`; binding не означает VERIFIED.

## 8. Итог

**APPROVED FOR PM BINDING.** 6 строк имеют воспроизводимое evidence на
product `d03027b1` (2.58.220, content `8e05e9a4`), test-only артефакты
`c6514c26` и docs evidence `63e47624`; product/API/DDL/flag не менялись;
1030 node, 19 + 47 + 386 pytest, e2e 0 failures; мутации подтверждают
load-bearing guard; сырых ключей/PII нет. PM привязывает строки к
`d03027b1` + `c6514c26` + `63e47624`; VERIFIED не заявлять, W2c здесь не
реализуется.

Временный probe `WorkspaceData/runs/c742e4de9e92c489/mod-acl-ux-01-1e46be007668/probe-7063128eff`
использован только для ревью (e2e-скриншоты, мутации, Browser Use-стабы) и
закрыт после проверки; product/tests/map/status не редактировались.