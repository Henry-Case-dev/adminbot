# S12 wave 2.58.254 — повторное ревью консолидации (r2)

**Ревьюер:** `ses_dea861824ffeu1NBvspR5ZtCb4`.
**Прод:** `10f389d74674edb7b743384e0a0695e825189f43` = 2.58.254 (не менялся).
**R1:** `review-r1.md` sha256 `7f09cbbf2df9b0a5d5fa56fb9ed1010c2c9de6bec2e592d8f83352ef0e585ada` (NEEDS_FIXES).
**Новый index:** `2cf5159ed3743deec6f19d6b21fc32e31cb30a57e9d78636875a2973c0c293ac`.

## Вердикт: APPROVED_FOR_BINDING

Все r1-блокеры закрыты фактическими пересчётами/новыми прогонами, а не переформулировкой:
L8 получил per-item доказательства и явно объявленный obsolete rollup; I1/I3/I4/I5 пересчитаны
с источниками; `provider_unavailable=28`/`budget_exhausted=0` имеют raw-output в
`recheck-2026-11-27.md` §3; `SFC-5-10` честно `UNVERIFIABLE` (в проде нет сохранённого numeric
лимита, а acceptance прямо требует production effective-конфигурацию); `SFC-12-07` defensible —
A/B реально наблюдались, C/F–J controlled, D/E — named fixture через production resolver с
прод-вариантом `not_observable_in_production` (acceptance этой строки — контракт явно сохранённой
настройки, не production saved state); follow-up L1/L4/SFC-14-03 — реальные provider-прогоны с
дискриминаторами и сохранённой первой FC-попыткой под капом 26. Остаются только неблокирующие
оговорки: JSON `l8_rollup` всё ещё содержит `not_run` (помечен obsolete в index/l8-per-item),
8/26 truncated — `unknown`, provider total 70 vs 71 — unknown delta.

```json
{
  "artifact": "plans/features/smart-execution-reliability-01/evidence/wave-s12-2.58.254/review-r2.md",
  "verdict": "APPROVED_FOR_BINDING",
  "deployed_sha": "10f389d74674edb7b743384e0a0695e825189f43",
  "deployed_version": "2.58.254",
  "base": "54546ab5b201a5d8bd169bad613e730d371fc3b9",
  "new_index_sha256": "2cf5159ed3743deec6f19d6b21fc32e31cb30a57e9d78636875a2973c0c293ac",
  "r1_sha256": "7f09cbbf2df9b0a5d5fa56fb9ed1010c2c9de6bec2e592d8f83352ef0e585ada",
  "r1_closure": {
    "F01_l8_rollup": "CLOSED: l8_rollup is obsolete-by-construction (knows only i1/i2; related_checks has no l8_i3_i6); authoritative source is l8_i3_i6 + l8-per-item.md; JSON fields still say not_run (non-blocking N01)",
    "F02_I5": "CLOSED: all 3 unresolved named with causes from task_jobs (qnd.event/inc_0bf85af4, vision.media/inc_c1633276, summary/inc_9b7b2d37); asap8b01 2/2 resolved; per-incident task link is PM bookkeeping (N02)",
    "F03_I4_I1": "CLOSED: I1=134672 (live drift 134784 noted); I4=0 for the two I4 events + 9 named other-producer rows (DREAM 6, MEDIA 3)",
    "F04_SFC510": "CLOSED: UNVERIFIABLE is honest; production has no numeric saved limits.factcheck_*; acceptance explicitly requires production effective config",
    "F05_SFC1207": "CLOSED: A production_smoke and B real runs observed; C/F-J controlled; D/E controlled named fixture + production variant not_observable_in_production; acceptance is contract-level, unlike SFC-5-10 (N03)",
    "F06_L4": "CLOSED: provider-l4-2.58.254.json: payload 746 chars, 6/6 fields, delivered 839 chars 5/6 fields, control 106 chars 0 fields, 2 provider calls",
    "F07_SFC1303": "CLOSED: provider_unavailable=28 and budget_exhausted=0 sourced in recheck-2026-11-27.md §3 with command/date; factcheck provider failure remains not_observed",
    "F08_EXPE": "PARTIAL: 8/26 truncated still unknown (18 recovered, 22 retries); marked unknown, not invented; bind with limitation",
    "F09_I6_class": "CLOSED: I6 labeled controlled (KNN/frame) + production (journal); l8-per-item records both"
  },
  "per_row_bindable": [
    {"row": "SXR-L1-01", "status": "VERIFIED", "basis": "provider-l1-2.58.254.json: 5 rounds, 7 calls, 3 in round 1, 7 distinct reads, metered 7/7, no chain/duplicates, not degraded, final 701 chars; hot key len 44 != env 51; 5 provider calls; budgets ON+override controlled (label recorded)"},
    {"row": "SXR-L4-01", "status": "VERIFIED", "basis": "provider-l4-2.58.254.json: read 593 chars from deployed commit, network 0; payload 746 with 6/6 fields; delivered 839 with 5/6; control 106 with 0; 2 provider calls; foreign checkout local_unverified"},
    {"row": "SXR-L8-01", "status": "VERIFIED", "basis": "l8-per-item.md + smart/l8_i3_i6 + recheck: I1 134672, I2 cursor/backlog, I3 408 total/0 window/183 accepted + forbidden_effect, I4 0 two events/9 named others, I5 3 named unresolved with causes, I6 KNN/frame + journal; rollup obsolete (N01)"},
    {"row": "EXP-E-DOD-B-01", "status": "VERIFIED", "basis": "dod-b json: 60 jobs (59/1/0), 271 batches, 20264 throughput, 2258 fresh, 26 truncated/18 recovered/22 retries, 4 cursors monotonic/2 advanced, 2.58.254 restart split 21:21:28; 8/26 unknown (N05)"},
    {"row": "SFC-12-07", "status": "VERIFIED", "basis": "provider-fc: A production_smoke 37.864s/1 query/sufficient; B real baseline 37.864, f1 36.303, f2 38.274 at OFF; C/F-J controlled; D/E controlled named fixture; production D/E not_observable (N03, acceptance map is contract-level)"},
    {"row": "SFC-13-03", "status": "VERIFIED", "basis": "metric_distinguishability 7 states controlled; recheck §3 journal deadline=2, budget=0, provider=28, factcheck_lines=37; factcheck provider failure not_observed (honest)"},
    {"row": "SFC-14-03", "status": "VERIFIED", "basis": "provider-fc smoke_formulations: baseline/f1/f2 all observed with route=envelope_temporal, evidence_rows 4/3/3, run_row=true, 0 new history; 37 provider calls; cap26 first attempt kept separately"}
  ],
  "per_row_refused": [
    {"row": "SFC-5-10", "status": "UNVERIFIABLE", "reason": "production has no numeric saved limits.factcheck_* (all sources=default; only flags.budgets_enabled=false); the acceptance explicitly says 'проверяемо на production effective-конфигурации'; creating one requires a settings write, forbidden in this wave. Honest park, not a failure."}
  ],
  "parked_rows": {
    "SFC-5-10": {"honest": true, "precondition": "real saved numeric limits.factcheck_* + effective OFF, or PM-approved synthetic substitute"},
    "SXR-L1-01": {"honest": "no longer parked; bound from follow-up with real model"},
    "SXR-L4-01": {"honest": "no longer parked; bound from follow-up with real provider answer-use"},
    "SFC-14-03": {"honest": "no longer parked; bound from follow-up with 3 production smoke runs"}
  },
  "findings": [
    {"id": "S12W-R2-N01", "severity": "nonblocking", "title": "JSON l8_rollup still exposes I3/I5/I6 as not_run", "evidence": "smart-2.58.254.json l8_rollup.items; index/l8-per-item declare obsolete-by-construction", "disposition": "annotate/remove the obsolete fields in the JSON or add a machine-readable superseded flag; index is authoritative for readers"},
    {"id": "S12W-R2-N02", "severity": "nonblocking", "title": "I5 per-incident task link is not recorded", "evidence": "l8-per-item §I5: class worker_lost tracked as M5A-PROD-R03/QND-NONDET; per-incident link absent", "disposition": "PM bookkeeping; no missing observation, incidents not closed artificially"},
    {"id": "S12W-R2-N03", "severity": "nonblocking", "title": "SFC-12-07 D/E production variant not observable", "evidence": "controlled fixture D/E named; real_saved_overrides only flags; provider-fc real_saved_overrides", "disposition": "defensible: map acceptance for SFC-12-07 is contract-level ('явно сохранённая настройка применяется по контракту'), unlike SFC-5-10's explicit production requirement; PM should record the interpretation"},
    {"id": "S12W-R2-N04", "severity": "nonblocking", "title": "SFC-13-03 factcheck provider failure not observed", "evidence": "recheck §3 journal: provider_unavailable=28 general, factcheck_lines=37; factcheck-specific provider failure not observed", "disposition": "not_observed is honest and allowed by the plan; bind with caveat"},
    {"id": "S12W-R2-N05", "severity": "nonblocking", "title": "EXP-E 8/26 truncated recovery unknown", "evidence": "dod-b json: truncated 26, recovered 18, retries 22; no per-row reason for 8", "disposition": "marked unknown; bind with limitation, not an invented zero"},
    {"id": "S12W-R2-N06", "severity": "nonblocking", "title": "Provider call total 70 vs 71", "evidence": "index: 5+2+26+37=70; follow-up claims 6+2+26+37=71; first L1 artifact not kept", "disposition": "unknown delta 1, not carried as fact; no row depends on exact total"},
    {"id": "S12W-R2-N07", "severity": "nonblocking", "title": "I3 active lessons drift 183 (artifact 22:51) vs 258 (recheck 23:38) is not flagged", "evidence": "smart l8_i3_i6 lesson_status_counts active=183; recheck-2026-11-27.md §1 active=258; index I3 says 183 at 22:51Z, but unlike I1 the live drift is not noted", "disposition": "label the I3 active count as artifact-time and record the 258 live drift in l8-per-item/index; does not change I3's 408-total/0-window/forbidden_effect fact"}
  ],
  "reviewer_session": "ses_dea861824ffeu1NBvspR5ZtCb4"
}
```

## 1. L8 — по пунктам

`l8_rollup` действительно не может быть источником I3/I5/I6: его `related_checks` содержит только
`i1`, `i2`, `k3`, `diagnostic_variants`, без `l8_i3_i6`; поля I3/I5/I6 `not_run` — свойство
v1.4.0-rollup, а не отсутствие наблюдения. Авторитет — `l8_i3_i6` (+ `l8-per-item.md`):

* **I1**: `attempts.total=134672` (artifact) и live `134784` на 23:38Z — обе цифры названы;
* **I2**: 4 cursor, `recomputed_lag_rows=1976409`, backlog 1963856 (1 чат), measured lag;
* **I3**: `rejected_total=408` (COUNT), 0 в окне; `40` — LIMIT-40 sample; active 183 (162
  social_preference/user_in_chat); controlled validator `forbidden_effect`;
* **I4**: 0 по двум I4-событиям в окне; 816 unmapped all-time по ним (последние 2026-11-14); 9 в
  окне — `DREAM_DEEP_RUN` 6 + `MEDIA_JOB_FAILED` 3, названы по кодам/датам;
* **I5**: 3 unresolved названы с cause из `task_jobs` — qnd.event/`inc_0bf85af4` (job
  `1becfb6d`, interrupted, worker_lost), vision.media/`inc_c1633276` (job `e75c45b7`, interrupted,
  worker_lost 1/4), summary/`inc_9b7b2d37` (cover, worker_lost); asap8b01 2/2 resolved;
* **I6**: KNN clause rowid/chat filter, staged k=[8]/own 8/k_last 8/filtered 0; correction frame
  3150→3700, not 800; journal post-2.58.254: 0 partial, 0 filtered_other_chat.
* **Rollup**: JSON fields still say not_run; index and l8-per-item mark them obsolete. Это
  evidence-инструмент defect, не факт продукта; non-blocking N01 (reader of JSON alone can be
  misled; index is authoritative).

## 2. SFC-5-10 / SFC-12-07

`SFC-5-10` acceptance (map): «при effective budgets OFF даже сохранённый старый бюджет не
продолжает enforcement (**проверяемо на production effective-конфигурации**)». В проде нет
числового saved `limits.factcheck_*` (все `sources=default`; только `flags.budgets_enabled=false`);
создать его — settings write, запрещённый волне. Поэтому `UNVERIFIABLE` — правильный вердикт;
controlled 6/6 и factory ON не заменяют production saved state. Park honest.

`SFC-12-07` acceptance (map): «... явно сохранённая настройка применяется **по контракту**; при
effective OFF сохранённое ограничение не продолжает enforcement ...» — не требует production saved
state (в отличие от SFC-5-10). A — production_smoke 37.864s/1 query/sufficient; B — real runs
37.864/36.303/38.274 at OFF (legacy 10s); C/F–J — controlled fixed-input; D/E — controlled fixture
с named per-chat root (`retrieval_seconds 300|10`, `max 45`, `refine 3`, `total_queries 100|4`,
`search_text_chars 8000`), прод-вариант — `not_observable_in_production`. Split defensible; N03
note for plan §1.1 wording (which broadly says production B–J; PM should record the acceptance
interpretation).

## 3. SFC-13-03

`recheck-2026-11-27.md` §3 now contains the exact awk command and raw output:
`factcheck_lines=37 deadline_exceeded=2 budget_exhausted=0 provider_unavailable=28 ... truncated_reasoning=180`.
The window drift 39/168 → 37/180 is explicitly recorded. Factcheck-specific provider failure is
`not_observed` (honest); controlled 7-state distinctness is on deployed code; bind with N04.

## 4. EXP-E

`dod-b` json: 60 jobs (59 completed/1 interrupted/0 failed), 271 batches, 20264 throughput, 2258
fresh, 26 truncated/18 recovered/22 retries; 4 cursor entries monotonic, 2 advanced; before/after
split 2026-11-26T21:21:28Z = `ActiveEnterTimestamp`/process_start 21:21:31. 8/26 recovery unknown —
marked unknown, not invented; earlier .246–.253 chain not replayed (prior evidence reused), stated.
Bind with N05.

## 5. Follow-up L1/L4/SFC-14-03

* **L1**: `provider-l1`: 5 rounds, 7 calls, 3 in round 1, 7 distinct reads, metered 7/7, no
  chain/dupes, final 701 chars, hot key 44 vs env 51, 5 provider calls. `budgets ON + override`
  remains controlled (labeled).
* **L4**: `provider-l4`: read 593 chars from deployed commit (network 0), payload 746 with 6/6
  fields, delivered 839 with 5/6, control 106 with 0; 2 provider calls. First weaker attempt
  (2/6) recorded in the honest note.
* **SFC-14-03**: `provider-fc` smoke_formulations: baseline/f1/f2 all production observed, route
  `envelope_temporal`, evidence_rows 4/3/3, run_row true, 0 new history; 37 calls. First FC attempt
  under cap 26 is preserved (`provider-fc-cap26`, formulation_1=provider_cap_reached), not hidden.
* **Provider total**: artifacts 5+2+26+37=70; follow-up claims 71 (6+...); unknown delta 1 because
  the first L1 artifact was not kept; no row depends on it (N06). The old 401 was a probe-env
  artifact (`.env` key, no ConfigCache); corrected runs use hot key 44 and 0×401/402; journal 402×229
  is historical context.

## 6. Итог

Bind: `SXR-L1-01`, `SXR-L4-01`, `SXR-L8-01`, `EXP-E-DOD-B-01`, `SFC-12-07`, `SFC-13-03`,
`SFC-14-03`. Refuse/park: `SFC-5-10` — `UNVERIFIABLE`, honest. No blocking findings; remaining
caveats N01–N06 are non-blocking evidence/interpretation notes. `review-r1.md` and follow-up
artifacts unchanged; no product/plan edits.

## 7. Гигиена

Ревью read-only; продукт/тесты/карты/настройки не правились; production не затрагивался;
артефакт — единственный untracked файл; временных каталогов не создавалось.
