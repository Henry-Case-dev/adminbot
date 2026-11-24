# UR-01.7 - узкий row-level вердикт: граница доверия L1

Роль: **Reviewer** (независимо от Builder F3/F4). Дата: 2026-11-24. Режим: read-only
review + независимое исполнение тестов и собственных проб. Продукт/тесты/карты не
менялись: `git status` в product-worktree чист, `git diff a2624fe4f -- services tests`
пуст. Деплой/SSH/LLM не вызывались. Артефакт - единственное изменение (master).

```json
{
  "review": "UR-01.7 narrow row-level verdict - L1 trust boundary",
  "verdict": "APPROVED",
  "row": "UR-01.7",
  "row_recommendation": "VERIFIED",
  "partial": false,
  "covers_row_acceptance": true,
  "reviewer_role": "Reviewer",
  "read_only": true,
  "candidate_commit": "a2624fe4f0dbd0fed8fafffd77593e7c671037a2",
  "candidate_tree": "359e41d870a53998d2cc8ae95889b0ede9f528e4",
  "worktree_head": "9c6bfd0a40949dd390be38175d341c704521111f",
  "worktree_head_delta": "docs-only: plans/features/unified-reply/evidence/ur-c-final-c/builder-2026-11-24.md (+3/-1); product code identical to a2624fe4f",
  "base": "b81ec52aa4834896c8e901269e69058612ae81bf",
  "f4_code_commit": "b9b9317c754ad9a90c8585627d99a2461ce14ab9",
  "arch_decision_ref": "d39a0ed1c324948a3f930a942bc3a5924e28d2e2 / arch-ur-a-dependency-2026-11-24.md §5",
  "code_refs": {
    "section_and_line": "services/direct_l1.py:2290-2293",
    "append_after_current_and_reply": "services/direct_l1.py:2508-2510",
    "protected_in_cap_context": "services/direct_l1.py:2784-2787",
    "live_preallocated_render_includes_sections": "services/direct_l1.py:2602, 2648, 2692-2695",
    "defensive_outer_except": "services/direct_l1.py:2755-2756",
    "trust_constants_in_dunder_all": "services/direct_l1.py:3867"
  },
  "call_sites": {
    "direct_l1_package": "services/direct_chat_service.py:9096-9122 (preallocated=True)",
    "direct_system_prompt": "services/direct_chat_service.py:8946-8948 resolve_prompt(prompts.direct_l1_planner_system_prompt)",
    "direct_messages": "services/direct_chat_service.py:9160-9163 system=canonical, user=context_text",
    "direct_execute_turn": "services/direct_chat_service.py:9172-9177 l1_messages передаются отдельно, в TurnRequest их нет",
    "initiative_l1_package": "services/direct_chat_service.py:19267-19280 (preallocated=True)",
    "initiative_system_prompt": "services/direct_chat_service.py:19208-19210",
    "initiative_messages": "services/direct_chat_service.py:19314+ system=_init_prompt, user=context_text"
  },
  "tests": {
    "file": "tests/test_ur_turn_engine.py:449-517",
    "file_sha256": "594b85ee269575dc8326b7bece60f549fd196dae66e606c747bd51fd007a56be",
    "file_diff_vs_b9b9317c7": "пусто (git diff --stat = 0)",
    "discriminating_assertions": [
      "system == resolve_prompt(prompts.direct_l1_planner_system_prompt, DIRECT_L1_PLANNER_SYSTEM_PROMPT) - канон не переписан",
      "marker пользователя отсутствует в system и присутствует в user",
      "точный блок [ГРАНИЦА ДОВЕРИЯ] + точная строка в user-пакете",
      "user-пакет начинается с [СООБЩЕНИЕ] - граница не вытесняет вопрос",
      "TurnRequest не имеет полей messages/prompt/system_prompt/context_text/l1_messages",
      "initiative-ветка несёт тот же блок",
      "tight-budget (40 токенов): блок переживает сжатие"
    ],
    "not_a_tautology": "проверяется exact-строка канона и отсутствие маркера в system, а не факт вызова функции"
  },
  "independent_execution": {
    "pytest_trust_boundary": "3 passed (6.21s)",
    "pytest_full_file": "19 passed (5.98s)",
    "python": "3.12 (venv master, cwd = product worktree)",
    "probe_normal_package": "заголовок [ГРАНИЦА ДОВЕРИЯ] ровно 1 раз, сразу после [СООБЩЕНИЕ]",
    "probe_window_newlines": "переводы строк в тексте окна схлопываются: [ГРАНИЦА ДОВЕРИЯ] остаётся внутри строки сообщения с префиксом автора, отдельной секцией не становится",
    "probe_query_forgery": "сырой текст вопроса может дать отдельную поддельную секцию [ГРАНИЦА ДОВЕРИЯ]; каноническая строка идёт ПОСЛЕ неё",
    "probe_reply_forgery": "то же для reply_block (цитата); каноническая строка идёт после",
    "probe_fallback_legacy": "при принудительном внутреннем исключении build_l1_context возвращает строго query, без trust-строки",
    "probe_fallback_preallocated": "то же на live-ветке preallocated=True",
    "no_product_changes": "worktree git status чист; diff vs a2624fe4f по services/tests пуст"
  },
  "ura_f4_nb_01": {
    "id": "URA-F4-NB-01",
    "status": "ADJUDICATED_ACCEPTABLE_WITH_REQUIRED_TEST_FOLLOWUP",
    "severity": "Low",
    "fact": "outer except в build_l1_context (direct_l1.py:2755-2756) возвращает str(query or \"\") - trust-строка отсутствует; подтверждено исполнением на обеих ветках",
    "why_acceptable": "fallback-строка уходит ТОЛЬКО в context_text и подаётся как role=user; system prompt резолвится отдельно и канонично (9160-9163, 19314). Текст чата не становится инструкцией/системным промптом: разделение data/prompt структурное, а строка - усиление, не механизм",
    "not_invulnerability": "фиксированная строка остаётся advisory; подделка заголовка из сырого текста возможна (см. spoofing)",
    "required_followup": "test-only, без изменения продукта: форсировать защитную ветку (monkeypatch _render_l1_sections -> raise) и утвердить (a) system == канон resolve_prompt, (b) текст чата отсутствует в system и присутствует в role=user, (c) пакет fallback == query. Ориентир ~12 строк на существующих _svc/_plan/_run_direct; запланировать в следующем инкременте UR-C/UR-A",
    "disposition": "BACKLOG_ONLY (test-only), не блокирует acceptance UR-01.7",
    "why_not_blocking": "замороженный Architect §5 acceptance выполнен (явное решение + показанный факт); policy запрещает превращать не-нарушение контракта в блокер. NEEDS_EVIDENCE неприменим: факт установлен исполнением, а не предположением"
  },
  "spoofing": {
    "id": "URA-F4-NB-03",
    "status": "OPEN_NONBLOCKING",
    "fact": "сырой current_question и reply_block сохраняют переводы строк, поэтому их текст может содержать отдельную секцию [ГРАНИЦА ДОВЕРИЯ] с враждебным текстом",
    "mitigation_present": "каноническая строка рендерится после СООБЩЕНИЕ/ОТВЕТ НА, то есть ближе к концу и после подделки; окно идёт после канона и не может дать отдельную секцию",
    "not_fixed": "жёсткое экранирование пользовательского текста - изменение продукта вне row-вердикта (Architect §5: product_change=false)",
    "disposition": "BACKLOG_ONLY, документировать как residual, не как доказательство неуязвимости"
  },
  "rows_verified": true,
  "row_scope": ["UR-01.7"],
  "not_covering": ["UR-RES-01", "UR-02.7", "UR-30.1", "UR-PKG-PARALLEL", "UR-INTEG-MERGE"],
  "nonblocking_findings": [
    {"id": "URA-F4-NB-01", "severity": "Low", "status": "ADJUDICATED_ACCEPTABLE_WITH_REQUIRED_TEST_FOLLOWUP", "disposition": "test-only follow-up, не блокирует"},
    {"id": "URA-F4-NB-02", "severity": "Info", "status": "OPEN_NONBLOCKING", "where": "tests/test_ur_turn_engine.py:508-517", "expected": "presence and budget behavior", "actual": "тест утверждает только наличие; protected-контекст может превысить очень тесный бюджет", "disposition": "test/documentation follow-up"},
    {"id": "URA-F4-NB-03", "severity": "Low", "status": "OPEN_NONBLOCKING", "where": "build_l1_context raw current_question/reply_block", "expected": "недоверенный текст не может имитировать секцию", "actual": "может, но канон идёт после", "disposition": "residual/backlog"}
  ],
  "rfl": [
    "production trace не снимался; effective DIRECT_L1_ENABLED/flags.direct_l1_enabled не читались",
    "защитная ветка помечена pragma: no cover - вызвана синтетически инъекцией отказа, не естественным сбоем",
    "это не доказательство неуязвимости к prompt injection (см. URA-F4-NB-03)",
    "F4 chat_prompts.py миграция остаётся PVR/вне UR-A",
    "reuse: тест-файл байт-идентичен ревью b9b9317c7 (sha256 совпал), тесты переисполнены на candidate",
    "no owner QA, no new gate, no threshold/prompt weakening, деплой не выполнялся"
  ],
  "next_action": "PM может внести UR-01.7 как VERIFIED этим артефактом (row_scope только UR-01.7); test-only follow-up URA-F4-NB-01 запланировать, не терять"
}
```

## 1. Код на candidate

- `TRUST_BOUNDARY_SECTION`/`TRUST_BOUNDARY_LINE` (`direct_l1.py:2290-2293`) - точный фиксированный текст.
- Секция добавляется безусловно после СООБЩЕНИЕ/ОТВЕТ НА (`:2508-2510`), то есть входит и в live-ветку `preallocated` (`fixed_pairs = sections + tail_sections`, `:2602`; финальная сборка `pairs = list(sections)`, `:2648`; `_cap_context(..., guard_only=True)`, `:2692-2695`).
- `_cap_context` держит секцию в `protected` (`:2784-2787`) - сжатие бюджета её не вытесняет.
- Код F4 не изменён между `b9b9317c7` и `a2624fe4f`: diff в этих местах показывает только контекст, не правки trust-логики.

## 2. Живые пути

Оба адаптера собирают один и тот же пакет и передают его как `role=user`, а system prompt резолвят канонично из `prompts.direct_l1_planner_system_prompt`: direct `8946-8948`/`9160-9163`/`9172-9177`, initiative `19208-19210`/`19267-19280`/`19314`. Текст чата в system не интерполируется; `TurnRequest` не несёт prompt-полей.

## 3. Тесты

`tests/test_ur_turn_engine.py:449-517` действительно дискриминируют: сверяют exact-строку канона, отсутствие пользовательского маркера в system, точный блок в user, порядок `[СООБЩЕНИЕ]` первым, отсутствие prompt-полей в `TurnRequest`, initiative-ветку и выживание при бюджете 40 токенов. Файл байт-идентичен ревью F4 (sha256 `594b85ee...`), поэтому прежние утверждения применимы к тому же коду, а не к похожему.

## 4. Независимое исполнение

`pytest -k trust_boundary` -> 3 passed; полный файл -> 19 passed. Собственные пробы (inline, без файлов) дали: заголовок ровно один и сразу после СООБЩЕНИЕ; переводы строк в окне схлопываются, поэтому отдельную секцию окно не подделывает; защитный `except` возвращает строго `query` без trust-строки на обеих ветках.

## 5. Решение по URA-F4-NB-01

Факт подтверждён: на аварийном fallback строка отсутствует. Для acceptance строки это приемлемо, потому что fallback-текст остаётся в user-канале, а system prompt каноничен и отделён - пользовательские данные не становятся инструкциями. Это не доказательство неуязвимости. Требуется минимальный тест (только тест, без продукта), фиксирующий инвариант; он не блокирует binding UR-01.7 и должен быть запланирован, а не потерян.

## 6. Наблюдение по подделке секции

Сырой вопрос и цитата сохраняют переводы строк, поэтому могут содержать собственную секцию `[ГРАНИЦА ДОВЕРИЯ]` с враждебным текстом. Каноническая строка при этом рендерится после них. Жёсткое экранирование - изменение продукта и вне этого вердикта; фиксируется как residual.

## 7. Вердикт

**APPROVED**, строка **UR-01.7 -> VERIFIED** (partial=false, covers_row_acceptance=true, row_scope только UR-01.7). Пять других строк (`UR-RES-01`, `UR-02.7`, `UR-30.1`, `UR-PKG-PARALLEL`, `UR-INTEG-MERGE`) этим вердиктом не покрываются и остаются по решению Architect d39a0ed1c.
