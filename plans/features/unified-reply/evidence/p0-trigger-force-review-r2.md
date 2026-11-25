# P0 DIRECT-TRIGGER / L1 AUTONOMY — lane 1 review r2 (2026-11-26)

Узкое повторное ревью дельты после корректива `P0T-R1-F1` (lane 1). Reviewer:
`ses_decdcbbe7ffepWs14q0F98Icec`. Только чтение: ничего не деплоилось, не
мержилось, не пушилось; product/tests/queue не правились; единственный артефакт —
этот файл. Предыдущее ревью: `p0-trigger-force-review-r1.md`
(sha256 `b200acca8e959b106093dbd4b371952043ff08ffefe1c6488296723964a20960`).

- Контракт: `plans/owner_inputs/2026-11-26-p0-direct-trigger-l1-media.md`
  (sha256 `528eac7f41c79373676df80f4b4dc32ddf7d4fb9d3ccf3debe9b2f731a2275b2`), §2 (стр. 81), §3 (стр. 99–103, 117–130, 142).
- Карта: `plans/features/unified-reply/requirements-map-p0-trigger-2026-11-26.json`
  (`P0T-OWN-01/02`, `P0T-QUOTE-01`, `P0T-PROV-01`, `P0T-KEEP-01`, `P0T-FORCE-01`,
  `P0T-SILENT-01`, `P0T-REACT-01`, `P0T-RECOV-01`, `P0T-TASK-01`, `P0T-REPLY-01`).
- Кандидат: `fix/p0-trigger-force`, tip `f6d7f4fc16c8c337daebbbfa7a9662bcfd1038ba`,
  код `bbc051fe9573263d8c0f93b4161082c034953bde`, предыдущий tip `c7a8931a8`,
  база `f2cb38c8412506261504b4000f7a7a53be143851` (2.58.247).
- Evidence Builder: `plans/features/unified-reply/evidence/p0-trigger-force-2026-11-26.md` (§5.1).

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "f6d7f4fc16c8c337daebbbfa7a9662bcfd1038ba",
  "candidate_code_commit": "bbc051fe9573263d8c0f93b4161082c034953bde",
  "previous_tip": "c7a8931a864b9b1c81955038220407068a2da132",
  "base": "f2cb38c8412506261504b4000f7a7a53be143851",
  "contract_sha256": "528eac7f41c79373676df80f4b4dc32ddf7d4fb9d3ccf3debe9b2f731a2275b2",
  "previous_review_sha256": "b200acca8e959b106093dbd4b371952043ff08ffefe1c6488296723964a20960",
  "reviewer_session": "ses_decdcbbe7ffepWs14q0F98Icec",
  "delta_scope": {
    "changed_paths": [
      "plans/features/unified-reply/evidence/p0-trigger-force-2026-11-26.md",
      "tests/test_direct_llm_decision_asap32.py",
      "tests/test_rlr_observability.py",
      "web/app.js"
    ],
    "product_logic_changed": false,
    "files_not_touched": ["handlers/", "services/", "config/", "api/"],
    "web_app_js_change_kind": "data-only: one label added to TURN_CODE_DICTS.trigger (legacy key kept)",
    "blobs_at_candidate": {
      "tests/test_rlr_observability.py": "89487c2c4207606283cd16ca801c8975ef726b04",
      "tests/test_direct_llm_decision_asap32.py": "a32096cf15d5747b8874c5846b16af68e4490135",
      "web/app.js": "9603469cb12ddb61f730198bc2098af19f8a1a52",
      "evidence/p0-trigger-force-2026-11-26.md": "f6da492a147fd8b69b02a473868691d7da9edce3"
    }
  },
  "f1_closure": {
    "P0T-R1-F1": "CLOSED",
    "trace_consumer": "tests/test_rlr_observability.py asserts ctx.trigger == 'keyword' (rendered from a real svc.handle turn), both parametrisations green",
    "legacy_forced_reply_test": "replaced by test_keyword_does_not_hard_gate_reply + test_explicit_request_still_gets_text_reply; both green on candidate, base stays green (19 -> 20)",
    "ui_dictionary": "web/app.js TURN_CODE_DICTS.trigger has 'keyword' (reachable: web/index.html:1936 turnCodeLine('trigger', ...)); 'force_keyword' kept for historical traces",
    "regression_gone": "the three tests red in r1 are now green; no new red introduced by the delta"
  },
  "rows": {
    "P0T-OWN-01": "PASS",
    "P0T-OWN-02": "PASS",
    "P0T-QUOTE-01": "PASS",
    "P0T-PROV-01": "PASS",
    "P0T-KEEP-01": "PASS",
    "P0T-FORCE-01": "PASS",
    "P0T-SILENT-01": "PASS",
    "P0T-REACT-01": "PASS",
    "P0T-RECOV-01": "PASS",
    "P0T-TASK-01": "PASS",
    "P0T-REPLY-01": "NOT_ASSESSED_OUT_OF_LANE"
  },
  "proof_reuse": "Product code is byte-identical between c7a8931a8 and f6d7f4fc1 (git diff limited to the four paths above), so r1 runtime/behavioural evidence for the rows stays applicable; r2 re-checks only the corrected consumers, changed seams and new risks.",
  "tests": {
    "consumer_files_candidate": "tests/test_rlr_observability.py + tests/test_direct_llm_decision_asap32.py: 20 passed",
    "consumer_files_base": "same two files at f2cb38c84: 19 passed (the 20th test is the new explicit-request guard)",
    "new_file_candidate": "tests/test_p0_trigger_force_l1.py: 20 passed",
    "pre_existing_failure": "tests/test_direct_l1_corrective_r1.py::test_build_l1_context_bot_replies_caps_and_limit: 1 failed / 11 passed on candidate AND identically on base",
    "ui_dictionary_static": "tests/test_ur_f_inspector_step3_ui.py -k 'not TestLiveViewports': 43 passed",
    "syntax_checks": "node --check web/app.js: ok; py_compile of both test files: ok; git diff --check: clean"
  },
  "base_red": "confirmed: the named pre-existing failure reproduces identically at f2cb38c84; the corrected consumer files are green on base (19 passed), i.e. the corrective did not just move a failure.",
  "mutations": {
    "m1_keyword_forced_reply_in_matrix": "injected `if _trigger_type == TRIGGER_KEYWORD: pre_action = ACTION_REPLY` after _decision_pre_action (legacy path, direct_chat_service.py ~6206) -> killed by test_keyword_does_not_hard_gate_reply (assert '<Decision_Task>' in prompt failed: forced path never arms the Decision Task)",
    "m2_keyword_forced_silence": "same seam with pre_action = ACTION_SILENT (over-correction) -> killed by test_explicit_request_still_gets_text_reply (assert send_message.await_count >= 1 failed: 0) and by the keyword test",
    "restore": "git checkout -- services/direct_chat_service.py after each mutation; git status --porcelain empty, HEAD back at f6d7f4fc1, git diff vs tip empty"
  },
  "probes": {
    "count": 3,
    "list": [
      "diff-scope probe: c7a8931a8..f6d7f4fc1 touches only evidence + 2 tests + app.js label dict",
      "counter-site probe: direct_force_reply_total still recorded at direct_chat_service.py:6193 under `_reply_bot and not await self._autonomous_reply_enabled(chat_id)` (pre_action=ACTION_REPLY set at :6191); no keyword branch increments it",
      "renderer probe: index.html:1936 calls turnCodeLine('trigger', ...) -> turnLabelOf/TurnCodeText dictionary lookup; no enumeration of the dict, duplicate value is inert"
    ]
  },
  "write_scope_violations": [],
  "findings": [
    {
      "finding_id": "P0T-R2-F1",
      "class": "BACKLOG_ONLY",
      "blocking": false,
      "severity": "evidence wording",
      "summary": "The corrected evidence sentence still calls the remaining counter branch 'a metric label, no forced-text semantics'; at direct_chat_service.py:6191 that branch sets pre_action = ACTION_REPLY, which in the legacy (L1-off) path does produce a text reply by design. The essential correction (counter not removed, keyword increment gone) is accurate.",
      "expected": "wording: config-driven autonomous-reply branch, not keyword-driven; label name is historical",
      "actual": "'a metric label, no forced-text semantics'"
    },
    {
      "finding_id": "P0T-R2-F2",
      "class": "BACKLOG_ONLY",
      "blocking": false,
      "severity": "stale test naming",
      "summary": "tests/test_llm_react_asap31.py::TestForceDirect::test_force_keyword_text_reply_even_laughter still documents 'force-гейт приоритет 1'. It is green only because a plain-text LLM answer falls through the decision parser (extract_llm_decision -> None) and is delivered as text; it no longer proves its stated premise and would stay green if the force gate came back.",
      "reproduction": "pytest tests/test_llm_react_asap31.py::TestForceDirect -q -> 1 passed (candidate); the removed force gate is not what makes it pass",
      "expected": "rename/reword to the 26.11 contract (no keyword force) or drive it through the Decision Task like the new asap32 test",
      "actual": "class/docstring still describe force priority 1"
    },
    {
      "finding_id": "P0T-R2-F3",
      "class": "BACKLOG_ONLY",
      "blocking": false,
      "severity": "fixture drift",
      "summary": "tools/ui_urf_visual_e2e.py:285 still builds a 'force_keyword' fixture. Harmless (legacy label retained, same caption), but the visual fixture no longer represents a current trace.",
      "expected": "fixture uses 'keyword'",
      "actual": "'force_keyword'"
    },
    {
      "finding_id": "P0T-R2-F4",
      "class": "BACKLOG_ONLY",
      "blocking": false,
      "severity": "pre-existing harness red",
      "summary": "tools/ui_urf_visual_e2e.py --only-inspector reports 'no inspector' / 'stage card missing' and exits 1 on the candidate AND identically on base f2cb38c84: the SPA ignores the '#/modules/direct/inspector' deep link in this harness (falls back to the status screen). Not caused by this candidate, but it means no rendered-UI proof is currently obtainable from that harness.",
      "reproduction": "python tools/ui_urf_visual_e2e.py --only-inspector --out <tmp> -> URF-VISUAL FAIL (same 14 lines on base and candidate)",
      "expected": "harness renders the turn inspector",
      "actual": "inspector never mounted; console errors 0"
    }
  ],
  "proof_limitations": [
    "No rendered-UI screenshot of the new label: the existing Playwright inspector harness is red on base and candidate alike (P0T-R2-F4), and the production Mini App requires a Telegram session. The label is verified statically: data-only dictionary entry, unchanged generic renderer (turnCodeLine -> turnCodeText), 43 static renderer/dictionary contract tests green. No layout, wrapping or interaction code changed.",
    "No production runtime and no real LLM in this delta (product code unchanged since r1; r1 limitations apply unchanged).",
    "The 861-test combined batch quoted in evidence §5.1 was not re-run: product code is identical to the r1 candidate, the named pre-existing failure was reproduced identically on base, and the delta touches only tests/docs/labels."
  ]
}
```

## 1. Что проверено в коде

Дельта `c7a8931a8..f6d7f4fc1` — четыре файла (evidence, два теста, `web/app.js`).
`handlers/`, `services/`, `config/` не изменены: продуктовое поведение кандидата
то же, что в r1, поэтому поведенческие доказательства r1 переиспользуются,
а r2 проверяет только исправленных потребителей и новые риски.

- `tests/test_rlr_observability.py:184-186` — утверждение приведено к текущему
  значению enum (`ctx["trigger"] == "keyword"`) с комментарием-ссылкой на
  owner-input §2. Значение берётся из реального хода (`_drive` → `svc.handle`,
  события `turn_trace.EVENT_CONTEXT`), а не из мока.
- `tests/test_direct_llm_decision_asap32.py:196-230` — старый
  `test_force_keyword_reply_hard_gate` заменён двумя тестами (разбор — §2 ниже).
- `web/app.js:6429-6435` — в `TURN_CODE_DICTS.trigger` добавлен `keyword`
  с той же подписью; исторический `force_keyword` сохранён.
- `services/command_prefix.py:65-72` — `TRIGGER_KEYWORD = "keyword"`,
  `GENUINE_TRIGGERS` содержит его; других потребителей строки
  `"force_keyword"` в рабочем коде нет (`grep` по репозиторию: только планы,
  evidence, тест asap31 с устаревшим названием и fixture визуального харнесса).

## 2. Оценка заменяющих тестов (дискриминация)

`test_keyword_does_not_hard_gate_reply` («бот, ахахах»):

- утверждает `<Decision_Task>` в prompt первого вызова — то есть матрица
  не обойдена и решение принимает Decision Maker;
- инжектит `{"action":"REACT","reaction":"💀"}` и проверяет исполнение:
  `set_message_reaction` вызван, эмодзи `💀` — первая, `send_message == 0`;
- мутация m1 (вернуть `pre_action = ACTION_REPLY` для keyword) убита именно
  этим тестом: Decision Task перестаёт вооружаться, `assert "<Decision_Task>" in ...` падает.
  Значит тест доказывает отсутствие принудительного REPLY, а не только факт вызова LLM.
- Пост-L1 принудительный reply тоже был бы пойман (`send_message == 0`).

`test_explicit_request_still_gets_text_reply` («бот, объясни, почему небо голубое»):

- утверждает текстовый ответ (`send_message >= 1`), отсутствие реакции и
  отсутствие Decision Task — это существующее правило запроса
  (`MSG_EXPLICIT/MSG_QUESTION` → pre_action REPLY), а не force-механизм;
- не ослабляет прежнюю гарантию: настоящий запрос по-прежнему получает текст.
  Мутация m2 (keyword → SILENT) убита этим тестом (`send_message == 0`), т.е.
  тест охраняет от «переисправления» в молчание и не является тавтологией.

Итог: обе половины контракта §3 покрыты различающими проверками, ни одна не
ослаблена; удалена ровно та гарантия, которую владелец отменил (force по ключевому слову).

Легаси-подпись `force_keyword` в словаре обоснована: инспектор хода читает
исторические трассы по `?turn=N`, и без этой записи старые ходы показывали бы
«код: force_keyword» вместо подписи. Вред нулевой: словарь используется только
через `Object.prototype.hasOwnProperty`-лукап (`app.js:6622-6638`), не перечисляется,
дубль значения ничего не рендерит дважды.

## 3. Проверка исправления evidence

`direct_force_reply_total` действительно не удалён: единственная запись —
`direct_chat_service.py:6193`, внутри ветки
`_reply_bot and not await self._autonomous_reply_enabled(chat_id)` (строка 6187),
где `pre_action = ACTION_REPLY` (6191). Keyword-ветки инкремента больше нет.
Формулировка §5.1 «counter is NOT removed … still incremented on the independent
reply-to-bot branch» точна; уточнение в скобках («a metric label, no forced-text
semantics») неточно для legacy-пути (там эта ветка как раз даёт текстовый ответ
по конфигурации) — см. `P0T-R2-F1`, не блокирует.

## 4. Прогоны (независимо, не из набора Builder)

| Прогон | Кандидат `f6d7f4fc1` | База `f2cb38c84` |
|---|---|---|
| `tests/test_rlr_observability.py` + `tests/test_direct_llm_decision_asap32.py` | 20 passed | 19 passed |
| `tests/test_p0_trigger_force_l1.py` | 20 passed | — (r1: 14 failed / 6 passed) |
| `tests/test_direct_l1_corrective_r1.py` | 1 failed / 11 passed | 1 failed / 11 passed (тот же тест, та же строка) |
| `tests/test_ur_f_inspector_step3_ui.py -k "not TestLiveViewports"` | 43 passed | — |
| `node --check web/app.js`, `py_compile`, `git diff --check` | ok / ok / clean | — |

База запускалась в существующем worktree `release/p0-2.58.247` (read-only,
`git status` пуст). «40 passed» из r1 — другой набор сбора; фактическое
сравнение 19 → 20 объясняется ровно одним добавленным тестом, поведенческого
расхождения нет.

## 5. Мутации

| Мутация | Результат |
|---|---|
| m1: keyword → `pre_action = ACTION_REPLY` (матрица, legacy-путь) | убита `test_keyword_does_not_hard_gate_reply` (`<Decision_Task>` отсутствует) |
| m2: keyword → `pre_action = ACTION_SILENT` (переисправление) | убита `test_explicit_request_still_gets_text_reply` (`send_message == 0`) и тем же keyword-тестом |

После каждой мутации — `git checkout -- services/direct_chat_service.py`;
`git status --porcelain` пуст, HEAD `f6d7f4fc1`, diff против tip пуст.

## 6. Вердикт

`P0T-R1-F1` закрыт: оба потребителя переименованного значения приведены к
контракту владельца, словарь Mini App знает `keyword`, прежние красные тесты
зелёные на кандидате и на базе, регрессия не «переехала». Поведенческая часть
(§2–§3 owner-input) не менялась после r1 и остаётся подтверждённой; новые
мутации показывают, что защиты от возврата force-семантики и от переисправления
в молчание работают.

Все ранее PASS-строки сохраняются; `P0T-PROV-01` поднимается из
`PASS_WITH_BLOCKING_FINDING` в `PASS`, `P0T-FORCE-01` подтверждён на новом tip.
Lane 1 готова к подготовке релиза (деплой/мерж/пуш — вне моего мандата).

Открытых блокирующих находок нет. `P0T-R2-F1..F4` — BACKLOG_ONLY, текущий
кандидат не блокируют; `P0T-R2-F4` (визуальный харнесс красный и на базе) стоит
учесть отдельно, он ограничивает любые будущие визуальные приёмки инспектора.