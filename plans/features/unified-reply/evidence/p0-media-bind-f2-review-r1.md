# P0 — MEDIA BINDING F2: независимое ревью r1 (contract-level)

Date: 2026-11-26. Reviewer session `ses_decf372cbffe2f567gQdPCDQqq`.
Lane: `P0-MEDIA-F2` — second fix of the confirmed C2 cause.
Owner input: `plans/owner_inputs/2026-11-26-p0-direct-trigger-l1-media.md` (sha256 `528eac7f41c79373676df80f4b4dc32ddf7d4fb9d3ccf3debe9b2f731a2275b2`), §4.
Contract rows: `plans/features/smart-module-semantic-routing/requirements-map-p0-trigger-2026-11-26.json` (`P0T-MEDIA-01`, reused `P0R-MEDIA-01`, `P0R-MEDIA-02`, `SMR-INV-22`, `BGS-ANC-11`).
Diagnosis: `plans/features/unified-reply/evidence/p0-media-binding-diagnosis-2026-11-26.md` (C2).
Bounded-acceptance rule (`AGENTS.md`, 2026-11-25): applied — judged only the F2 slice of the rows, not general media quality.

## Verdict

```json
{
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "6b8795d2699764812622867dd5dba831070ede51",
  "base": "f2cb38c8412506261504b4000f7a7a53be143851",
  "reviewer_session": "ses_decf372cbffe2f567gQdPCDQqq",
  "branch": "fix/p0-media-bind-f2",
  "candidate_tree": "406532eb44d8c637389a3801cb7b735ac12631d5",
  "rows": {
    "P0T-MEDIA-01": "PASS_F2_SLICE (row remains PENDING until F1 + combined proof)",
    "SMR-INV-22": "PASS_F2_SLICE (row remains PENDING: C1 part belongs to F1)",
    "P0R-MEDIA-01": "PASS_NO_REGRESSION (already VERIFIED; unaffected)",
    "P0R-MEDIA-02": "PASS_NO_REGRESSION (already VERIFIED; unaffected)",
    "BGS-ANC-11": "NOT_LOCATED in the two maps read (honest: not judged)"
  },
  "tests": {
    "f2_file_candidate": "6 passed",
    "f2_file_base": "5 failed, 1 passed (RED reproduced independently)",
    "adjacent_vision_sync": "62 passed (test_evol_vision_sync_core + _wave2)",
    "adjacent_target_media": "65 passed (test_rc_target_media_evidence + test_media_group_buffer + test_native_reply_media_context_round1024)",
    "adjacent_vision_core": "85 passed (test_p0_vision_fix_core)",
    "adjacent_verified_rows": "15 passed (test_p0_goal_media_2026_11_25 = P0R-MEDIA-01/02)",
    "adjacent_mca19_set": "candidate 154 passed / 3 failed; base identical 154 passed / 3 failed (same three names)",
    "adjacent_nostalgia_set": "candidate 9 failed / 8 passed; base identical 9 failed / 8 passed (8x TestNostalgiaProvenance + test_write_points_go_through_single_writer)"
  },
  "base_red": "5 failed / 1 passed; the 5 failures are substantive on base (one photo linked 2 intents, second call linked a different intent, foreign photo linked the asker intent, bot image closed the request), the 6th is the positive control that passes on base",
  "mutations": [
    "M1 drop message-identity guard (if False) -> 2 failed (one-photo-two-intents, idempotence) + own probe S1 -> 2 links / 2 deliveries: KILLED",
    "M2 drop author check (if False) -> 2 failed (foreign author, bot image) + own probe S5 -> foreign photo links the asker intent: KILLED",
    "M3 guard returns continue instead of None -> 2 failed + probe S1 2 links / 2 deliveries, S4 second call linked a second intent: KILLED",
    "M4 register_intake_assets passes author_user_id=None -> 2 failed (foreign author, bot image): KILLED (call-site wiring is covered)"
  ],
  "probes": {
    "S1_incident_3_tracks_1_photo": "candidate: 3 intents, 1 link, 1 delivery (resumed=1); base: 2 links, 2 deliveries (resumed=2)",
    "S2_expired_intent": "candidate: link=null, intent cancelled, list empty; base (old signature): same",
    "S3_concurrent_link": "candidate: 2 calls both returned a link object, exactly 1 intent linked (last write wins on the same intent) -> no double intent link",
    "S4_newer_intent_after_link": "candidate: first link -> 101, second call for same message -> None, newer intent 201 stays unlinked",
    "S5_authors": "candidate: foreign -> no link, bot -> no link, owner -> link (101,302); base: foreign -> linked 300",
    "S6_unknown_author": "candidate: unknown media author -> link (documented), legacy intent without user_id -> link (documented)"
  },
  "write_scope_violations": [],
  "findings": [],
  "non_blocking_observations": [
    "OBS-1 BACKLOG_ONLY: _intent_author_conflict is not literally _same_author (there unknown id => not same => ambiguous; here unknown => no block). Behaviour matches diagnosis §5 and is documented in the docstring; the builder wording 'mirroring _same_author' is imprecise. Reachable false attribution only when the media author is unknown (from_user=None: channel/anonymous post).",
    "OBS-2 BACKLOG_ONLY: the first-pass 'return None' short-circuits before closing expired intents that appear later in the list; expire_stale_intents / take_pending_intent / the next link call close them. No contract impact.",
    "OBS-3 INFORMATIONAL: the theoretical sub-second race is weaker than stated: two concurrent calls select the same newest intent, so one photo cannot be linked to two intents that way; the residual only applies if a sweep consumes the first intent between the two intake calls.",
    "OBS-4 INFORMATIONAL pre-existing: sweep delivery vs live-turn claim of the same intent is a claim-then-send race (not introduced or worsened here; belongs to the F1/consumer lane)."
  ],
  "proof_limitations": [
    "No production trace/DB/log read (lane rule; the exact incident sequence stays unconfirmed, only the mechanism is fixed here).",
    "No deploy/merge/push; repository passed only through read-only git commands; the candidate and base trees were reconstructed with git archive into a temp directory and byte-verified by git blob hashes.",
    "The primary checkout (master) was moving because of other lanes during the review; it was never checked out or edited by this review."
  ]
}
```

## 1. Diff / scope inspection

`git diff --name-status f2cb38c84 6b8795d26`:

```
A plans/features/unified-reply/evidence/p0-media-bind-f2-2026-11-26.md
M services/mca_vision.py        (+9 -5)
M services/media_readiness.py   (+55 -5)
A tests/test_p0_media_bind_f2.py (+270)
```

- F1 file `services/direct_chat_service.py` and `handlers/direct_chat.py`: `git diff --stat` empty — untouched, lane boundary held.
- No changes in `config/`, no new settings key, no import added, no `sleep`/TTL/cooldown/rate-limit/store/LLM check/gate in the diff (`git diff | Select-String "sleep|ttl|cooldown|rate_limit|import "` → no matches). TTL of the intent and all resume/reply-anchor seams untouched.
- The fix is exactly: helper `_linked_tg_message_id`, helper `_intent_author_conflict`, one extra keyword `author_user_id`, an identity guard in the first pass, an author skip in the second pass; plus two call sites passing `message.from_user.id`.
- `link_pending_intent_for_message` has only those two call sites in the whole tree; both ignore its return value, so switching the second call to a `None` result changes linkage only.
- `_linked_tg_message_id` / `_intent_author_conflict` are not referenced outside `services/media_readiness.py`.

## 2. RED / GREEN reproduced independently

Trees: `git archive` of `6b8795d26` (candidate) and `f2cb38c84` (base) into `Temp/opencode/rf2/{cand,base}`, verified byte-identical to the commit blobs (`git hash-object`: media_readiness `dcb8f4b7…` / `70378d2a…`, mca_vision `a414bdb1…` / `ed09fc2b…`, test `3e1f491b…`). Project venv, no network.

- Candidate: `tests/test_p0_media_bind_f2.py` → **6 passed**.
- Base (same test file copied in): **5 failed, 1 passed**, with the substantive messages: `одно фото связало 2 намерения` (9001+9002 → tg 9500), second call returned a link to the other intent (trigger 9102), foreign photo 9250 (user 777) linked intent 9201 (user 4242), bot photo 9550 closed intent 9501; the passing one is the positive control (`own author links normally`), i.e. preserved behaviour.

Assertions are behavioural (DB intent payloads via `_load_intents`, sweep delivery count, `reply_to`/trigger equality), not mocks of the function under test.

## 3. Own risk-driven probes (independent of the delivered tests)

Script `probe_f2.py` (temp, not committed) drives the real seams: `DirectChatService._prepare_turn_media_evidence` → `mca_vision.register_intake_assets` → `mca_vision.enqueue_intake_jobs` → `media_readiness.resume_deferred_requests`.

| Probe | Candidate | Base |
|---|---|---|
| S1 incident: 3 phantom intents + 1 photo | 3 intents, **1 link (9001)**, `resumed=1`, **1 delivery** | 3 intents, **2 links (9001, 9002)**, `resumed=2`, **2 deliveries** |
| S2 expired intent (`expires_at` in the past) | link `null`, intent cancelled, list empty | identical with the old signature |
| S3 two concurrent link calls for one `tg_message_id` | 1 intent linked (both calls returned an object, last write wins) | n/a (no `author_user_id`) |
| S4 newer unlinked intent registered after the link | second call returns `None`, newer intent 201 stays unlinked | n/a |
| S5 foreign → bot → own photo | foreign: no link; bot: no link; owner: link (101→302) | foreign photo linked 300 (defect) |
| S6 unknown author / legacy intent without `user_id` | both link (documented structural behaviour preserved) | n/a |

The incident reproduction (S1) is the decisive one: on the candidate the observable "one photo described in two replies to two different tracks" no longer occurs by this path; it still requires F1 for phantom intents to stop being created at all.

## 4. Adjacent regression sets and base identity

- `test_evol_vision_sync_core` + `test_evol_vision_sync_wave2` → 62 passed (these contain the existing "request → photo → one resume" and "foreign photo is ambiguous" contracts).
- `test_rc_target_media_evidence`, `test_media_group_buffer`, `test_native_reply_media_context_round1024` → 65 passed.
- `test_p0_vision_fix_core` → 85 passed. `test_p0_goal_media_2026_11_25` (the two already VERIFIED P0R-MEDIA rows) → 15 passed.
- `test_mca19_block_a…g`, `test_mca19_rework_r1_round1044`, `test_mca17_perimeter_events`, `test_mca20_rework1_f1_f2`: candidate 154 passed / 3 failed. Base: **identical 154 passed / 3 failed with the same names** (`test_screen_map_and_registry_artifacts_regenerated` — environment-only in a non-built temp tree, `test_js_mirrors_mod_vision`, `test_evidence_injection_stays_data_not_instructions`).
- `TestNostalgiaProvenance` (8) + `test_write_points_go_through_single_writer`: candidate 9 failed / 8 passed; base **identical 9 failed / 8 passed**.

Thus more than three listed adjacent failures were proven identical on the base; the builder's "155 passed / 2 failed" differs from my "154 / 3" only by one environment-dependent artifact test that fails identically on base.

## 5. Mutation kills

Applied to the candidate service files in the temp tree, each reverted and re-verified by blob hash.

| Mutation | Result |
|---|---|
| M1 message-identity guard disabled | 2 tests failed + probe S1 → 2 links / 2 deliveries |
| M2 author conflict check disabled | 2 tests failed + probe S5 → foreign photo links the asker intent |
| M3 guard `continue` instead of `return None` | 2 tests failed + probe S1 → 2 links, probe S4 → second intent linked |
| M4 call site `register_intake_assets` sends `None` author | 2 tests failed (foreign author, bot image) |

All four restored exactly: `git hash-object` of both service files equals the candidate blobs (`dcb8f4b7…`, `a414bdb1…`), the F2 file passes again (6 passed).

## 6. Findings

No blocking finding. The F2 slice closes the confirmed C2 defect at the linking seam, keeps the deliberate "request → photo later" behaviour, keeps the documented structural behaviour for unknown authorship, and introduces no TTL/cooldown/store/LLM/gate. Residuals reported by the builder are accurate and none leaves the double-link or foreign-author path reachable in practice:

- bot-generated image blocked through author comparison — correct product behaviour (a bot picture must not satisfy a participant's request);
- the sub-second race — needs a ready analysis *and* a sweep consumption strictly between the two intake calls; verified weaker than stated (concurrent calls select the same intent);
- F1 (audio/voice "own media" classification) is a separate lane; `P0T-MEDIA-01` stays PENDING until it lands and a combined proof exists.

Non-blocking observations OBS-1…OBS-4 are recorded in the JSON; none of them changes the verdict.

## 7. Limitations

No production trace, no deploy, no merge; the exact production sequence of 26.11 remains unconfirmed (mechanism-level fix only). The reviewed trees were reconstructed read-only; the primary checkout was left untouched (its `git status` untracked set unchanged, no commits or edits by this review). Temp trees and probes under `Temp/opencode/rf2` were disposable and are closed with this review.