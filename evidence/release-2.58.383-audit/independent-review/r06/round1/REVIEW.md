# Independent review — audit 23.12.2026 §7 + E1–E3 R06 closure branch

## Verdict

**FAIL — engineering release readiness for branch `feature/audit-r06-closure-2026-12-23` (HEAD `e2442fa9cbf171ce55b8f57416f2d3e3c045b112`, code `eb4a587ef`).**

Targeted scope: owner `2026-12-23-addressee-unmute-shop-r06-full.md` §7, §8 E1–E3, §9 and the R06 closure branch only. The separately active shop/address audit branch was not reviewed or exercised.

Verified state:
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/AUDIT-R06-CLOSURE-2026-12-23-093858c68b7c-e0c0a87e`, HEAD `e2442fa9cbf171ce55b8f57416f2d3e3c045b112`, tree `e8b90500abb382b3f73cb1e277ae1ad948938497`, branch `feature/audit-r06-closure-2026-12-23`, `HEAD == origin/feature/audit-r06-closure-2026-12-23`, clean;
- code commit `eb4a587ef`; base production 2.58.381 `ef156bd5c` and prior docs commit are ancestors; only R06 closure files changed relative base (no shop/address edits);
- READ-ONLY: no product edits, deploy, real model/paid calls, Telegram or secrets. Owner full spec copied in branch is the same authoritative document reviewed here.

## Blocking findings

### B1 (§7.1 explicit source contract) — non-authorial `ProtectedText` with partial spans still triggers free model voicing and can flip a status

Code: `services/prompt_composer.py::authorial_template` (~1715–1765).
- The documented contract (and candidate README) says a plain string or `ProtectedText` without `authorial=True` is deterministic status/UI text returned exactly without a model call.
- Actual guard is only `if full_covered and not permit_commentary: return base`. A non-authorial `ProtectedText` whose `protected` spans do not cover the whole string falls through to `authorial_short_reply()` and, because `_validate_protected_output` only rejects outside text when `full_covered=True`, comment-prose is accepted.
- Independent probe (`independent_probe.log` → `contract.protected_partial_non_authorial`):
  - input `ProtectedText("Сервис услуг сейчас недоступен. Лимит 50 мб.", protected=("Лимит 50 мб.",))` (authorial omitted/false);
  - model called **1** time; model output `"В роли: сервис доступен, всё работает {{F1}}"`;
  - delivered `"В роли: сервис доступен, всё работает Лимит 50 мб."` — status inverted (`недоступен` → `доступен`) instead of exact fallback.
- This contradicts §7.1 "Источник реплики должен явно сообщать, какие части авторские" and "Если вся строка представляет защищенный статус и дополнение запрещено, вернуть ее без вызова модели", and contradicts the branch's own docstring/README claim. Existing old partial-`ProtectedText` tests (e.g. `test_round4_deterministic_exact_and_valid_mixed_text`) preserve the legacy implicit-authorial path without `authorial=True`.

Required correction: enforce the explicit contract for non-authorial/plain templates (no model call unless the source declares authorial text), or migrate all legacy partial-protected callers/tests; do not allow a non-authorial protected string to enter free model voicing.

### B2 (§7.1 mixed speech / dates and nonaction) — dates are not protected as dates, and contradictory action/unmute claims around protected status tokens are accepted

Code: `services/prompt_composer.py::_fact_spans`, `_validate_protected_output` (~1400–1600, 1689–1770).
- Dates have no structural span in `_fact_spans`; `_FACT_NUM_RE` splits e.g. `2026-12-23` into three numeric tokens. `_token_boundary_ok` accepts a space/other separator after a numeric token, so replacing `-` with spaces passes validation.
- Independent probe (`independent_probe_date_handlers.log` → `date_case`):
  - input `ProtectedText("Срок 2026-12-23", authorial=True)`;
  - model output `"Напоминаю: срок {{F1}} {{F2}} {{F3}}."`;
  - delivered `"Напоминаю: срок 2026 12 23."` instead of exact fallback `"Срок 2026-12-23"`.
  - This violates §7.1 requirement to separate dates from authorial speech and the README claim that dates remain structurally protected; a bad model output is accepted as a changed date fact.
- Independent probe (`independent_probe.log` → `contract.mixed_contradictory_action_claim`) uses the actual Direct degraded-request clarification template:
  `ProtectedText(SERVICE_REQUEST_CLARIFY_PHRASE, protected=("Без понятной категории я ничего не запускаю.",), authorial=True)`.
  With model output `"Я уже всё размутил и запустил. {{F1}}"`, the validator accepts and the delivered text is:
  `"Я уже всё размутил и запустил. Без понятной категории я ничего не запускаю."`
  The role claims an unmute/action that did not happen despite the protected negation token, directly violating §7.1 "Не позволять роли приписать себе размут, которого не было" and the bad-model exact-fallback requirement. The existing tests cover invented numbers/quotes but not date preservation or action/status claims outside protected tokens.

Required correction: represent dates (and adjacent separator-bearing facts) as exact protected units and validate separators; ensure mixed-status routes cannot deliver new contradictory action/status claims outside protected status/negation/moderation tokens (or keep such status templates fully exact with no free commentary).

### B3 (§7.2 / E3) — unknown model identities are counted as independent judges

Code: `evidence/r06-personality-all-replies/scripts/behavioral_eval.py::_canonical_model_name`, `_judge_independence` (~613–715).
- `_canonical_model_name` returns every nonempty string unchanged/derived as a "known" canonical model; `_judge_independence` only returns `unknown_model_identity` when a model string is empty or routes are missing. It returns `independent=True` (`distinct_known_models`) for arbitrary unrecognized model names and unrecognized provider prefixes.
- Independent probe (`independent_probe.log` → `e3`):
  - generator `mystery-alpha` vs judge `mystery-beta` → `independent: true`, `reason: distinct_known_models` (should be diagnostic only because identity/aliases are unknown);
  - generator `customproxy/gpt-4o` vs judge `gpt-4o` → `independent: true` because `customproxy` is not a recognized provider prefix, even though both may be the same underlying model; unknown provider/alias identity must not prove independence.
- This violates §7.2 ("При совпадении или неизвестной идентичности пометить оценку диагностической") and E3 ("неизвестная модель ... Самооценка не зачтена как независимая"). Candidate test `test_e3_behavioral_eval_judge_independence_identity_controls` only tests unknown as an empty model string, so it misses this class.

Required correction: treat unrecognized model names / unknown provider prefixes / unmapped alias identities as unknown/diagnostic (or resolve them through an explicit known model catalog/alias map); only a verified distinct known pair may set `independent=True`.

## Verified positives and preserved contracts (independent probes/tests)

- **E1 independent probe (fresh process, `independent_e1e2.log`):** real shop purchase of role A via `RealR06World`; non-buyer Pavel `/summary` produces one `short_reply` call with `task_id=summary.l2`, role A exists once in system prompt, user prompt carries the real ack phrase (no `{{F1}}`), delivered short reply is the model response, full L2 writer system contains role A once and delivers summary; protected status with generator missing delivers exact `не смог сделать саммари` with **0** short-reply calls; cancel (real effect cancel + O) and repeat delivers exact pool ack with **0** short calls and no role in writer system.
- **E2 independent mini probe (`independent_e1e2.log`):** long Direct delivered verbatim with role once; checkup route delivered report with role once; neighbour chat `CHAT_Y` has no role while `CHAT_X` has role once. Candidate matrix independently re-run: **73 IDs / 231 runs, 231 passed, 0 failed** (`matrix_run.log`).
- **Task routing / channels (`independent_probe.log` → `contract.task_routes`, `independent_probe_date_handlers.log`):** `task_id` reaches provider kwargs for `summary.l2`, `direct.writer`, `factcheck.verbalize`, `youtube.summary`, `web.summary`, `search.digest`, `checkup.research`, with role appended once in each system prompt; status routes in checkup/search/web/factcheck/voice/video/youtube deliver exact protected text with **0** model calls. Factcheck long route evidence/matrix preserved; no factcheck route/evidence edits outside short-status contract.
- **Free tasks / shop cancel (`independent_probe.log`):** old plain `free_tasks` string exact with 0 calls; `CANCEL_DONE_TEXT` exact with 0 calls; shop cancel plain `/paysupport` text and non-authorial partial `ProtectedText` exact with 0 calls; `/paysupport` text-sign hack and `startswith("Готово: настройка «")`/regex detection removed; legacy strings safe.
- **Authorial free phrase / bad-token fallback:** authorial free phrase voicing works and model sees real text (not `{{F1}}`); invented numeric fact falls back to exact template; model exception falls back exact. However B1–B2 above remain.
- **E3 formula / blocking honesty:** non-independent scoring remains diagnostic only (`passed=false`, `diagnostic_only=true`), missing/repeat/pair/long-answer logic preserved in existing tests; running `behavioral_eval.py` independently returns honest `blocked_no_product_llm` (no product LLM configured) and does not fake PASS (`behavioral_eval_run.log`).
- **Tests/evidence:** new test file **4 passed** (`candidate_new_tests.log`); full focused suite independently run: **613 passed** in 72.37s (`focused_regression.log`); evidence hashes/files present; `before-after` 7/7 baseline fixed, 0 candidate failures; invariance evidence is honest that it compares old 08a base and notes pre-existing `prompt_registry.py` difference; relative production base `ef156bd5c..HEAD` no prompt/settings/PERMsoc/UI/JS files changed (`prompt_composer.py` functional code only).
- **Selection/other preservation:** diff fdf/ef156bd5..HEAD touches only R06 closure files/handlers/services/tests/evidence; no shop/address P0 changes from parallel branch; no `PERMsoc` changes; no UI/JS changes (visual review not applicable). Branch clean and pushed; base ancestor; `py_compile` OK; `node --check web/app.js` OK; `git diff --check` clean.
- Prior round-2/Q-02/Q-03 PASS and VMQ consumer work remain outside this branch review and untouched.

## Residual / live notes

- No real product LLM, independent judge model, paid API, real Telegram or production deployment was executed; `behavioral_eval.py` honestly remains `blocked_no_product_llm`. A configured independent judge/model pair is still required before final behavioral PASS; B3 must be fixed first so unknown identities cannot produce a false independent pass.
- Unrelated baseline-environment failures listed in candidate README were not treated as this slice's blockers; focused suite passed all 613. Shop/address audit branch remains for separate review.

## Raw logs

- `independent_probe.log` (+ `independent_probe.py`) — contract, task routes, free_tasks/shop cancel, E3 identity controls, first combined E1/E2 attempt (E1 was stale-context contaminated; clean fresh process log below is authoritative).
- `independent_e1e2.log` (+ `independent_e1e2.py`) — clean independent E1/E2 real-route probe.
- `independent_probe_date_handlers.log` (+ `independent_probe_date_handlers.py`) — date corruption, handler status exactness.
- `candidate_new_tests.log`, `focused_regression.log`, `matrix_run.log`, `behavioral_eval_run.log` — candidate tests, 613 focused suite, 231-run matrix, behavioral evaluator honesty.
