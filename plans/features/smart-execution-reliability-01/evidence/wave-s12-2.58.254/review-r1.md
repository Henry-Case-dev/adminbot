# S12 wave 2.58.254 — независимое ревью postdeploy-evidence (r1)

**Ревьюер:** `ses_dea861824ffeu1NBvspR5ZtCb4`.
**Прод:** `10f389d74674edb7b743384e0a0695e825189f43` = 2.58.254; база/предыдущая линия `54546ab5b` (2.58.253).
**Артефакты:** `index.md`, `smart-2.58.254.json`, `fc-2.58.254.json`, `journal-7d.md`, `provider-probe.md`, `run-meta.md`, `..\exp-e\dod-b-2026-11-27.md/.json`.

## Вердикт: NEEDS_FIXES

Пасс честно разделяет production/plumbing и корректно паркует `SXR-L1-01`/`SFC-14-03`, но три
candidate-строки (`SXR-L8-01`, `SFC-5-10`, `SFC-12-07`) нельзя привязывать по записанным фактам:
внутренний rollup L8 противоречит проверке I3–I6, у SFC-5-10 нет реального сохранённого бюджета
(«saved 300/100» — synthetic canary), у SFC-12-07 A не наблюдался (0 в собственном чеке, A взят из
другого SFC-13-03) и D/E используют synthetic saved. `SXR-L4-01` запаркован не по той причине:
answer-use по плану — provider-free capture-double, а не реальный Writer-ответ через провайдера.
`EXP-E-DOD-B-01` и `SFC-13-03` можно привязать с оговорками (2.58.254-restart подтверждён; provider
failure factcheck — not_observed).

```json
{
  "artifact": "plans/features/smart-execution-reliability-01/evidence/wave-s12-2.58.254/review-r1.md",
  "verdict": "NEEDS_FIXES",
  "pass_quality": "partial: 2 bindable, 3 rejected, 1 parked row misclassified, several evidence inconsistencies",
  "deployed_sha": "10f389d74674edb7b743384e0a0695e825189f43",
  "deployed_version": "2.58.254",
  "base": "54546ab5b201a5d8bd169bad613e730d371fc3b9",
  "rows_candidate": ["SXR-L8-01", "EXP-E-DOD-B-01", "SFC-5-10", "SFC-12-07", "SFC-13-03"],
  "per_row_bindable": ["EXP-E-DOD-B-01", "SFC-13-03"],
  "per_row_rejected": [
    {"row": "SXR-L8-01", "reason": "l8_rollup says I3/I5/I6 not_run while l8_i3_i6 claims observed; I5 qnd.event cause/epic link absent and unresolved_total 3 vs qnd 1 in the index; I1 index 134668 vs JSON 134672; I4 9 unmapped in window are other producers (must be scoped); I6 is plumbing while row class is production"},
    {"row": "SFC-5-10", "reason": "real saved numeric limits.factcheck_* do not exist (all sources=default); off_with_saved 10/10 is a canary with base_seconds=null and no saved value; 'saved 300/100' is synthetic, not the production saved old budget required by the row"},
    {"row": "SFC-12-07", "reason": "A_simple_early_finish observed=false; the index's A=sufficient_evidence is borrowed from SFC-13-03 metric_distinguishability, not this row; D saved 300/100 is synthetic and E has no saved value; production A/B absent"}
  ],
  "parked_rows": {
    "SXR-L1-01": {"honest": true, "reason": "needs real provider model; even with provider the model must make >4 rounds/7 calls — a second precondition, not provider alone; no provider-free real-model loop"},
    "SFC-14-03": {"honest": true, "reason": "end-to-end factcheck on new formulations requires real LLM+search; a scripted payload would not be the production smoke; provider+search genuinely missing"},
    "SXR-L4-01": {"honest": false, "reason": "the plan's answer-use check is a provider-free capture-double (L2 evidence-pack + Writer payload + delivered text); the pass parked it on 'real Writer response via provider (401)' without running the capture-double"},
    "SFC-12-07": {"honest": "partial", "reason": "B controlled done; A real not observed; A/B real-run are provider-conditional, but the row itself is rejected for A and D/E"}
  },
  "provider_story": {
    "probe": "production LLMClient, chat_id=None -> global key (not per-chat BYOK), sinks disabled; primary nano-gpt 401 invalid_api_key/Invalid session; fallback api.deepseek.com 401",
    "journal_7d": "llm401=0 llm402=229 llm400=11 insufficient_balance=115 invalid_key=0 deadline_exceeded=2 knn_partial=1",
    "judgement": "the probe ran on the production host/env but not on the unit's per-chat BYOK key; 401 is not conclusive for the chat key. The journal 402x229/insufficient_balance 115 is the stronger real provider block; provider gate is plausible, but the 401 probe alone does not prove the unit's chat key is invalid."
  },
  "findings": [
    {"id": "S12W-R1-F01", "severity": "blocking_binding", "row": "SXR-L8-01", "title": "Rollup contradicts the I3-I6 check", "evidence": "l8_rollup: I3/I5/I6 = not_run (3 observed/3 not_run); l8_i3_i6: I3/I5/I6 observed; index says all I1-I6 observed. l8_rollup I6_events is a different item from the KNN I6.", "disposition": "reconcile the rollup with l8_i3_i6 (or explicitly mark the rollup entries obsolete) before binding"},
    {"id": "S12W-R1-F02", "severity": "blocking_binding", "row": "SXR-L8-01", "title": "I5 cause/epic and unresolved count incomplete", "evidence": "journal-7d says qnd.event unresolved + total unresolved 3; l8_i3_i6 recent lacks qnd and names no cause/epic; index names only qnd 1 unresolved", "disposition": "name all unresolved incidents and the qnd.event cause/epic link"},
    {"id": "S12W-R1-F03", "severity": "medium", "row": "SXR-L8-01", "title": "I4 scoping and I1 count mismatch", "evidence": "unmapped_rows_in_window=9 (other producers) while named events=0; journal says 9 residual in window; index I1 134668 vs JSON 134672", "disposition": "state I4 as '0 for the two I4 events, 9 other-producer residual' and fix the I1 count"},
    {"id": "S12W-R1-F04", "severity": "blocking_binding", "row": "SFC-5-10", "title": "No real saved budget at OFF", "evidence": "real_chats all limits sources=default (no numeric saved budgets); D saved 300/100 is a canary override; E state base_seconds=null/queries=null and no saved value; 10/10 does not show a saved 300/100 being ignored", "disposition": "keep REVIEW until a real saved budget exists/observed, or a PM-approved synthetic substitute"},
    {"id": "S12W-R1-F05", "severity": "blocking_binding", "row": "SFC-12-07", "title": "A not observed and D/E synthetic", "evidence": "budget_scenarios.A_simple_early_finish observed=false, A_note says real run; index A=2-query sufficient_evidence comes from metric_distinguishability (SFC-13-03); D real_saved_overrides only flags, 300/100 synthetic; E no saved value", "disposition": "run/observe A or explicitly accept the cross-row controlled A; label D/E synthetic in the index"},
    {"id": "S12W-R1-F06", "severity": "blocking_parked", "row": "SXR-L4-01", "title": "Provider-free answer-use was not run", "evidence": "plan §4 L4 (2): capture-double L2 evidence-pack + Writer payload + delivered text; pass missing_precondition is a real provider Writer response", "disposition": "run the capture-double (StubBot/payload) and only then decide; provider is not required for this part"},
    {"id": "S12W-R1-F07", "severity": "medium", "row": "SFC-13-03", "title": "Journal counts in the index are not in journal-7d.md", "evidence": "index journal_7d has budget_exhausted=0/provider_unavailable=28; journal-7d.md shows only deadline_exceeded=2 and factcheck_related_lines=39; factcheck provider failure is not_observed", "disposition": "source the 28/0 counts or drop them; bind with the not_observed caveat"},
    {"id": "S12W-R1-F08", "severity": "medium", "row": "EXP-E-DOD-B-01", "title": "Restart coverage and truncation recovery caveats", "evidence": "window 3 days; before/after split at 21:21:28 = 2.58.254 ActiveEnterTimestamp; 2/4 cursors advanced, monotonic; 26 truncated/18 recovered/22 retries; DoD-B limitations say restarts .246-.254 were not replayed and cursor was checked on the real job chronology", "disposition": "bind with the 2.58.254-restart caveat; explain the 8/26 not recovered and note the earlier chain is from prior evidence"},
    {"id": "S12W-R1-F09", "severity": "low", "row": "SXR-L8-01", "title": "Row-level evidence_class overstates I6", "evidence": "SXR-L8-01 row says production; I6_memory_related is plumbing (staged KNN/correction frame); journal I6 is production", "disposition": "record I6 as production journal + plumbing staged check, not a single production class"}
  ],
  "binding_recommendation": {
    "bind_now": ["EXP-E-DOD-B-01 (caveats F08)", "SFC-13-03 (caveat F07/not_observed)"],
    "keep_review": ["SXR-L8-01 (F01/F02/F03/F09)", "SFC-5-10 (F04)", "SFC-12-07 (F05)"],
    "parked": {"SXR-L1-01": "REVIEW, honest provider+model blocker", "SFC-14-03": "REVIEW, honest provider+search blocker", "SXR-L4-01": "REVIEW, run provider-free capture-double (not provider-blocked)", "SFC-12-07": "REVIEW, A real and D/E production saved missing"}
  },
  "reviewer_session": "ses_dea861824ffeu1NBvspR5ZtCb4"
}
```

## 1. SXR-L8-01 — I1–I6 по отдельности

* **I1**: production facts читаются (attempts 134672, spool 0, loss markers 0). В `index.md`
  указано 134668 — расхождение на 4 с JSON; мелкий дефект evidence.
* **I2**: production cursors/backlog/fresh/drain читаются; `l8_rollup` I2 observed.
* **I3**: production rejected 40 (все до 2026-11-14, в окне 0), accepted 183 (162
  social_preference/user_in_chat); контролируемый валидатор: lawful accepted, forbidden_effect
  rejected. Приёмка I3 покрыта контролируемым сценарием и production accepted; rejected в окне 0 —
  честно.
* **I4**: canonical codes есть (fresh_stream_lag/detector_scan/incident_opened/worker_lost;
  truncated_reasoning=false), skip≠failure, unmapped marker; в окне 9 unmapped от других
  producer'ов (MEDIA_JOB_FAILED/DREAM_DEEP_RUN), по двум I4-событиям в окне 0; сами два события
  имеют 816 unmapped вне окна (последние 2026-11-14). Если приёмка I4 — «0 unmapped в окне
  вообще», это не выполнено; если «0 для двух I4-событий» — выполнено. Это надо явно записать.
* **I5**: journal: asap8b01 2 resolved, qnd.event 1 unresolved (first 2026-11-10, last 2026-11-14,
  repeat 20), **всего unresolved 3**; `l8_i3_i6` recent не содержит qnd и не даёт cause/epic;
  index называет только qnd 1. Приёмка I5 («восстановить cause и связь с эпиками; не закрывать
  искусственно») покрыта только статусом, не cause/epic; два других unresolved не названы.
* **I6**: `l8_i3_i6` I6 — plumbing: KNN clause rowid/chat filter, staged k=[8], own=8, k_last=8,
  filtered_other_chat=0, no growth; correction frame 3150→3700, claim preserved, not 800;
  journal post-2.58.254: filtered_other_chat=0, no partial. Это сильный controlled+journal факт, но
  row-level evidence_class «production» завышен.
* **Rollup contradiction**: `l8_rollup` прямо пишет I3/I5/I6 = `not_run` (3 observed/3 not_run),
  хотя `l8_i3_i6` их наблюдает и index говорит «все I1–I6 observed». Это внутреннее противоречие
  evidence; привязка SXR-L8-01 без его устранения была бы нечестной.

## 2. EXP-E-DOD-B-01

Production-измерение: окно 3 суток (cutoff 2026-11-23T22:51Z), 60 job (59 completed, 1
interrupted, 0 failed), 271 batch, throughput 20264, fresh 2258, truncation 26/18 recovered/22
retries; cursor 4 чата по 60 samples, 2 advanced (2438461→2441287, 107222→126675), monotonic;
backlog 1 963 856 (1 чат). **Рестарт 2.58.254**: `before/after` split 2026-11-26T21:21:28Z
совпадает с `ActiveEnterTimestamp` (21:21:28) и `process_started_at` 21:21:31.898; 55 job до /
5 после. Это подтверждает 2.58.254-рестарт; cursor samples — 60 (по job'ам), first/last; 2
продвинулись. Оговорки: (a) DoD-B limitations честно говорят, что рестарты .246–.254 не
переигрывались, курсор проверен на реальной хронологии; (b) 8 из 26 truncated не recovered
(18 recovered, 22 retries) — не объяснено; (c) per-sample timestamps в JSON нет, «through the
restart» выводится из 60-sample последовательности, а не из timestamp-среза. С этими оговорками
строка bindable; полный «.246→...→.254» chain не доказан заново.

## 3. SFC-5-10 / SFC-12-07 / SFC-13-03

**Production vs plumbing.**
* `budget_scenarios` — `evidence_class: plumbing`, `production_evidence: false`. Production-часть —
  `effective_production` (PG read-only): real_chats budgets OFF, все `limits.factcheck_*`
  `sources=default`; numeric saved budgets отсутствуют. `saved_flags`: chat-1/chat-2 сохранили
  только `flags.budgets_enabled=false`.
* `A_simple_early_finish: observed=false` (`ordinary run unavailable`); `A_note` говорит, что A
  требует реального прогона. Index's A=2-query `sufficient_evidence` взят из
  `metric_distinguishability` (SFC-13-03), а не из SFC-12-07; `ordinary_factcheck` не выполнялся.
* `D_saved_setting_honoured`: `state` source=chat, base 300s, total 100; но
  `real_saved_overrides` показывает только `flags.budgets_enabled=false` у chat-1/2 — 300/100
  это canary synthetic, не production saved. `E_off_saved_limit_not_enforced`: 10/10,
  `budget_exhausted=false`, но `state` base_seconds=null, total_queries=null, `limit_sources`
  отсутствуют; сохранённое значение 300/100 в E не видно. «OFF + saved» не доказан как один
  переход: D и E — разные canary-состояния, saved 300 не показан в E.
* `C_on_new_factory_values`: 120/600/24/64/100000/20/32 — factory defaults из resolver
  (`sources=default`, `budget_source=default`), не сохранённые production-значения; это
  соответствует «ON даёт новые заводские значения», но не «read from real saved settings».
* `F/G/H/I/J` — controlled builders на fixed input (`synthetic_total_chars 16000`,
  `real_run_delivered_chars null`, 16 parts, defaults 20/10/10, 13 portions, small route
  remainder) — это plumbing, не production; для F/G/H/I/J acceptance это допустимо (fixed-input
  builders), но A/B/D/E production-части отсутствуют.
* `metric_distinguishability` — controlled 7 states; `observed_real_run.available=false`.
  Journal production: `deadline_exceeded=2`, `factcheck_related_lines=39`; factcheck provider
  failure `not_observed` (честно). Index's `journal_7d` `budget_exhausted=0/provider_unavailable=28`
  в `journal-7d.md` отсутствуют — countы не подтверждены артефактом.

**Вывод.** SFC-5-10 нельзя привязывать: реального saved old budget в проде нет, а synthetic 300/100
не доказывает production-контракт; E не показывает сохранённое значение. SFC-12-07 нельзя
привязывать: A не наблюдался, D/E synthetic, production A/B отсутствуют. SFC-13-03 можно
привязать с оговоркой: controlled 7 состояний + journal deadline=2; provider failure factcheck —
честный `not_observed`; 28/0 counts нужно подтвердить или убрать.

## 4. Три запаркованные строки

* `SXR-L1-01` — **честно**: нужен реальный provider-model loop (>4 rounds/7 calls); scripted
  plumbing не заменяет; даже с provider модель может не дать 7 вызовов — это вторая
  precondition, не только provider. Парковка honest, формулировка «один provider 200» неполная.
* `SFC-14-03` — **честно**: сквозной фактчек на новых формулировках + обычная проверка требует
  реального LLM+search; scripted payload не является production smoke. Парковка honest.
* `SXR-L4-01` — **нечестно**: по плану §4 L4(2) answer-use — provider-free capture-double
  (L2 evidence-pack + Writer payload + доставленный текст); pass запарковал на «реальный
  Writer-ответ через провайдера» и не выполнил capture-double. Нужно выполнить его без provider
  (StubBot/payload); provider не является единственной precondition.
* `SFC-12-07` A/B real-run — B controlled выполнен; A real не наблюдался; A/B real-run
  provider-conditional, но сама строка отклонена за A/D/E (см. выше).

## 5. Провайдер

Probe: production `LLMClient`, `chat_id=None` → **глобальный ключ**, без PG-резолва BYOK; sinks
отключены; primary nano-gpt 401 `invalid_api_key`/`Invalid session`, fallback deepseek 401.
Journal 7d: `llm402=229`, `insufficient_balance=115`, `llm401=0`, `invalid_key=0`,
`deadline_exceeded=2`. Probe шёл на production-хосте/в production-окружении, но не на чатовом
BYOK-ключе; 401 не доказывает невалидность именно чатового ключа. Реальный блокер
подтверждается journal 402×229/115; provider gate для парковки plausibly реален, но 401-probe
не является доказательством для чатового пути. Это не triage прода; отдельная triage не
дублируется.

## 6. Итоговая привязка

* **Bind:** `EXP-E-DOD-B-01` (с оговорками F08), `SFC-13-03` (с оговоркой F07/not_observed).
* **Keep REVIEW:** `SXR-L8-01` (F01/F02/F03/F09), `SFC-5-10` (F04), `SFC-12-07` (F05).
* **Parked:** `SXR-L1-01` и `SFC-14-03` — honest provider-blocked; `SXR-L4-01` — не provider-only,
  нужен provider-free capture-double; `SFC-12-07` A/B real-run — provider-conditional, но строка
  остаётся REVIEW по A/D/E.

## 7. Гигиена

Ревью read-only; продукт/тесты/карты/настройки не правились; production не трогался; артефакт —
единственный untracked файл. Временных каталогов не создавалось.
