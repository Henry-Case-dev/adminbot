# VMQ-MEM-06 - G2 evidence review (post-run)

- Session: ses_e0d31509dffe9fMYyLMd6oVTZL (Reviewer subagent)
- Model: **DeepSeek V4.1 Flash 1017** (opencode-go/deepseek-v4.1-flash)
- Date/time: **2026-11-19 20:06 +12:00** (UTC+12)
- Mode: **read-only** on product code, tests and maps; the only write is this artifact. No SSH, no production access, no commit, no status/map edits.
- Scope: independent re-review of the VMQ-MEM-06 G2 evidence after the read-only production run, against the architect decision plans/features/vmq-onto-01/evidence/acceptance-closeout-2026-11-19/architect-mem06-decision.md sections 5 and 7.

## 0. Verdict (short)

**MEM-06 = Approved as acceptance evidence.** The G2 read-only run at candidate 0fce97a14 with harness 9073080a4 (run-2) is **19/19 pass**, exit **0**, with the limits in section 8. It is sufficient for the row under the architect section 7 wording, provided PM binds the **run-2** artifact and the limits explicitly.

This is **not** product-code approval and **not** a VERIFIED claim. The map row was PENDING at review time; PM may bind after this verdict. This artifact does not change the map.

## 1. Reviewed identities

| Object | Exact value |
|---|---|
| Main checkout HEAD | 226fe0a31bdbb8c89c6514ff256eb64a20f0bd1c (master, run-2 docs commit) |
| Candidate / production 2.58.219 | 0fce97a14338521a24d94f560e896ebcb19f9492 |
| Candidate content | f80cba08ff6c444395753e77885ea2e37e2f308f |
| Base / rollback | e6239230656dd807ba1ba63a9913a86c09ccefef |
| Architect decision (G1/G4/G2 contract) | d3580fab597098bb37d3dad44b154e36fbb0e4c6 |
| Close-out review r1 (MEM-06=PENDING) | 3c0bc5ce43761ec843ce1cc19ebaa5195054a518 |
| Harness initial commit | c3b15768f7164e3fc9fd6615224cb19f0a6e071a; docs a896db4aa70cc256748581038dcce762756b10df |
| Harness final (run-2) | 9073080a442993c6517b93a0fe809351ef73f993, branch vmq/g2-mem06 |
| Run-1 evidence commit | 6c8863a3d91938b21b23e637d9582502fca9bbdb (18/19, G4 fail) |
| Run-2 evidence commit | 226fe0a31bdbb8c89c6514ff256eb64a20f0bd1c (19/19) |
| Run-2 artifact directory | plans/features/vmq-onto-01/evidence/vmq-mem/harness-deployed-0fce97a14/run-2/ |
| Run-2 JSON sha256 | 6531b77a616e8c0f4596d65fc1ee1910c48a73603d265f45cc7c39866cd57fa4 |
| Run-2 summary sha256 | dd7d16f573ba895319b509db29e90b79056d568d0ed274817e7216b76743eb47 |
| Run-2 hashes sha256 | b7d1d8f9771a5294ca2a2305f376eb32a2790aba2b482d5dea40326764a852ad |
| Run-1 JSON sha256 | d6d1b8032e44bad4da147121b73b721a0f6d8941f62839237b217747948d6ae0 |
| Run-1 summary sha256 | 0edef65ecaa7632c810c7449905dda59984289ce09a8bf024685cfe85ba5adb3 |
| Snapshot (run-2) | a85b79e213142b3bf3799e06249ee9787d07d51e60c1b9d94b7e5d16eee90790, 4 368 400 384 B, quick_check=ok, user_version=48 |
| Snapshot (run-1) | 1a532a88887834a31acb68c8db1805e96276f6a68acc0ffd8264ebe8bb613ed2, 4 368 162 816 B |
| Chat | -1002661910336 |
| Run-2 environment | Python 3.12.3; sqlite-vec 0.1.9; sqlite_vec_loaded=true; off_reason=embed; vec_ok=false; sqlite 3.45.1 |
| Run executor | DevOps, fresh production snapshot, 2 sequential SSH logins; no Reviewer re-execution on production |

## 2. What I inspected

- Harness at 9073080a4, all four files read from the exact git blobs: measure_g2.py (1 862 lines), make_fixture.py, test_g2_harness_smoke.py, README.md.
- Product seams at 0fce97a14 (exact blobs, not the working tree): _rag_unified_rows, _build_rag_block, _build_old_episodes, _build_evidence_bundle, mca_retrieval_context.retrieve, apply_overview_to_bundle, select_period_rows, resolve_source_ref_ids, payload_builder.build_messages, lore_graph_slice/lore_dense_dialogs.
- Run-1 and run-2 summaries, JSON, hash files; the architect decision; close-out review r1; the map row VMQ-MEM-06 acceptance; the close-out document.
- No product, test or map file was edited. Temporary fixture/mutation work was done only under the session temp directory.

## 3. Independent checks and results

| # | Check | Result |
|---|---|---|
| 1 | py_compile on measure_g2.py, make_fixture.py, test_g2_harness_smoke.py | **exit 0** |
| 2 | python -m pytest -q -p no:cacheprovider .../test_g2_harness_smoke.py | **5 passed in 5.67 s** |
| 3 | Harness on synthetic fixture, --fixture --chat-id -1002661910336 --out temp --code-root 907 worktree | **exit 0; 19/19 pass**; G4 sample row:10, msg:2002..2005, 5/5 resolved same-chat; local Python 3.12.0, sqlite-vec 0.1.9. The expected OperationalError traceback from product write paths on the read-only fixture is logged, not fatal. |
| 4 | Mutation: remove row from sample_ref_prefix accepted prefixes in a temp copy, run the same fixture | **exit 1; MEM06-G4-REFS=fail; all other 18 pass**; by_prefix row=0/other=1, resolved=4, sampled=5. This reproduces the run-1 defect class and proves the G4 assertion is load-bearing. |
| 5 | Mutation: run the smoke test against the mutated copy (CODE_ROOT pinned to the 907 worktree) | **2 failed, 3 passed**: test_harness_outputs_and_assertions (19/19) and test_g4_resolver_row_tg_msg failed. |
| 6 | Harness file hashes vs run-2 harness object | README 6380..., make_fixture 4d89..., measure_g2 f354..., test fb9a...; recomputed combined 2337f043de871deeb8f5676864e5b9e570293ca35df4f1427819209f4f3aeb7e - **all match** the run-2 JSON and g2-mem06-hashes.txt. |
| 7 | Harness file hashes vs run-1 harness object | README 9c1e..., make_fixture fde7..., measure_g2 acd7..., test 5351...; combined e97f... - **all match** the a896db4aa blobs. |
| 8 | Run-1 not overwritten | git diff 6c8863a3d 226fe0a31 -- run-1 paths is **empty**; git diff HEAD -- run-1 paths and run-2 paths are **empty**; git log -- run-1 JSON shows only 6c8863a3d; git log -- run-2 JSON shows only 226fe0a31. |
| 9 | Run-2 JSON shape | schema=vmq-mem06-g2/1, mode=snapshot, 19 assertion ids in the exact contract order, 19 pass, 0 fail, 0 not_executed; snapshot_sha256 == snapshot_sha256_after; product_diff_clean=true; code_root_head=9073080a4; candidate_sha=0fce97a14; 11 named table counts recorded (the 130-table total is the DevOps snapshot check, not a harness count); configuration gates recorded. |
| 10 | Text absence | A full walk of all 542 string leaves found only hashes, ids, codes (chat_history, history_import, derived_belief, bot_direct_reply, voice_transcript, stems, ...), the query/topic strings required by section 5.3, and assertion/limitation prose. No message/fact text; no rows_brief text; old_episode.source_ids is removed from the payload and g4 records ids only. |
| 11 | Run-1/run-2 values | Run-1 G4 sampled=5, resolved=0, same_chat=0; run-2 sampled=5, resolved=5, same_chat=5, unresolved=0, by_prefix row=5. Both episode_source_ids=18, episode_refs_in_evidence=0, fact_refs=8, speech_projection=true. Snapshot sizes/counts differ as expected for two fresh snapshots. |

### 3.1 Harness logic against section 5

- **Snapshot handling:** DatabaseService.initialize_readonly and sqlite3 URI mode=ro; PRAGMA quick_check and user_version checked; main-file sha256 before/after; snapshot_sha256_after mismatch forces all assertions to not_executed and exit 3. The product write paths (TTL, embedding cache/quota, telemetry) fail on the read-only snapshot; the traceback is logged.
- **Failing stubs / no network:** StubLLM.embed raises EMBED_API_FAILED provider_unavailable; StubLLM.generate raises; no HTTP client is constructed; network=not_used_by_harness. OS-level egress was not separately blocked - honestly recorded.
- **Effective gates:** retrieval_context, evidence_bundle, typed_reranker, memory_communities (+ build/active counts), episodes, canonical_attribution, event_contract, telemetry_store, provenance, speech_projection, sqlite_vec_loaded/off_reason/vec_ok. All are recorded in configuration.
- **Assertion ids/schema:** exactly the 19 section 5.5 ids, in contract order; expected, actual, status; output files g2-mem06.json, g2-mem06-summary.md, g2-mem06-hashes.txt.
- **Exit codes:** 0 all pass; 1 any fail; 2 any not_executed; 3 read-only violation; 4 technical failure; missing snapshot publishes not_executed with exit 2. The smoke test covers the missing-snapshot path.
- **No text:** brief() emits only id/year/origin/chat/period_fill/subject_proxy/status; people records name_sha256, not the name; old_episode drops source_ids from the payload; g4.sample_refs are ids only; lore has node/edge/row counts and timestamps, not texts.
- **Non-tautology:** MEM06-A1-AUTO/A1P-AUTO/T2-AUTO/T3 require exact 10/2026 x 10 with the auto-skip reason; A1-HIST/A1P-HIST/T2-PLANHIST require a pre-2026 row, pool/kept > 0 and recorded drop counters; D2023 requires a 2023 row and replace_allowed=1; OLD23 requires only-2023 non-empty spans; OLDP fails on a non-empty plain episode; G1 requires hints/bundle slots and a non-empty candidate list identical with/without overview; G4 requires episode_refs_in_evidence=0 and sampled/resolved/same-chat equality. evaluate({}) returns no pass (fail/not_executed only), so empty input cannot fabricate a pass.
- **G4 resolver:** row:<smart_messages.id>, tg:<tg_message_id>, msg:<id|tg_message_id> are resolved with WHERE chat_id=?; unknown prefixes and malformed refs stay unresolved and are counted. The row: branch is the run-1 fix; the mutation above proves it is exercised. The msg: union is a harness-level superset documented in the README; the real run-2 sample is all row:, so no real-evidence claim depends on the msg: union.

## 4. Run-1 / run-2 integrity

| Field | Run-1 | Run-2 |
|---|---|---|
| Commit | 6c8863a3d | 226fe0a31 |
| Harness | a896db4aa (before row: fix) | 9073080a4 (after fix) |
| Snapshot sha256 | 1a532a88...613ed2 | a85b79e2...90790 |
| Snapshot bytes | 4 368 162 816 | 4 368 400 384 |
| smart_messages | 2 095 557 | 2 095 563 |
| mca_source_refs | 50 167 | 50 169 |
| Result | 18 pass / 1 fail (MEM06-G4-REFS) | 19 pass / 0 fail / 0 not_executed |
| G4 sample | sampled=5, resolved=0 (row refs unresolved) | sampled=5, resolved=5, same_chat=5, by_prefix row=5 |

- Run-1 is preserved as historical, not overwritten. Run-2 was written under run-2/; no run-1 path is touched by 226fe0a31.
- The run-1 failure is honestly documented as a **harness resolver defect**, not a product failure: imported 2023 rows without a Telegram id produce row:<smart_messages.id>, while the run-1 resolver handled only tg:/msg:. The run-2 fix adds row: and counts prefixes. The commit 9073080a4 changes only the G2 harness (measure_g2.py, make_fixture.py, test_g2_harness_smoke.py, README.md), no product file.
- The run-2 commit 226fe0a31 adds only the three run-2/ files. The parent g2-mem06.json at the non-run-2 path is **run-1** (18/19) and must not be bound as the passing evidence.

## 5. Per-assertion assessment

All 19 rows are pass in run-2. The comments below are the Reviewer assessment, not a restatement of the harness status.

| ID | Run-2 | Assessment |
|---|---|---|
| MEM06-A1-AUTO | pass | 10 rows, 2026:10, replace_allowed=0, auto_full_slice, plain episode empty. Shape matches the A2 baseline. |
| MEM06-A1-HIST | pass | 2023:1, 2024:1, 2026:8; pool 16, kept 2; dropped_subject=14, dropped_budget=11. The two pre-2026 period rows have chat_id=NULL (see F2); the counters are not additive (dropped_budget is a subcategory) - F6. |
| MEM06-A1P-AUTO | pass | 10/2026, auto skip; same shape. |
| MEM06-A1P-HIST | pass | 2023:1, 2024:1, 2026:8; pool 16, kept 2; dropped_subject=14. |
| MEM06-D2023 | pass | 2023:1, 2026:8; replace_allowed=1; no foreign-year rows without a drop reason. 9 rows total is allowed by the criterion (>=1 2023). |
| MEM06-T2-AUTO | pass | 10/2026, auto skip. |
| MEM06-T2-PLANHIST | pass | 2023:1, 2024:1, 2026:8; pool 11, kept 2; period_intent.source=plan_act, kind=multi_year. |
| MEM06-T3-CURRENT | pass | 10/2026; auto skip; no old-row replacement. |
| MEM06-OLD23 | pass | Non-empty; years only 2023:18; 2 spans, 18 source ids. Strong. |
| MEM06-OLDP | pass | Empty as the A2 baseline; composition episode=4, graph_fact=4, message=0; episode_max_count=2; explanation non_message_candidates. The OLDP unit test pins the tail/ref-skip explanation and the non-empty fail. |
| MEM06-P1 | pass | Name present; 10/2026 rows. JSON profile_facts=0 (F7); this is the known P1 material limit, not a new MEM-06 defect. |
| MEM06-P2 | pass | Name present; 10/2026 rows; JSON profile_facts=7. |
| MEM06-P3 | pass | Name present; 10/2026 rows; JSON profile_facts=10. |
| MEM06-THEMATIC | pass | mode=thematic, status=ok, 8 candidates, channels lexical+vector; **community=0, community_channel_used=false, community_expected=true** (F1). The pass is on mode/status/candidates, not on a community candidate. |
| MEM06-LORE-GRAPH | pass | Both topics: nodes 6/8, edges 5/6, rendered graph lines 5/6, facts=0. The contract allows facts to be 2026-only/empty; the material is the node/edge projection. Honest but not a fact-bearing graph result. |
| MEM06-LORE-DENSE | pass | Both topics: 3 windows, rows 126/148, years 2022/2023 (pre_2024_years both), rendered dialogue lines 82/64, chars 6 397/6 568. Strong; no LLM synthesis. |
| MEM06-G1-HINTS | pass | overview_state=ok, hints 10, bundle hints 10, needles 10, leaks=[], candidates identical with/without overview, payload 928 chars. **Caveat:** the payload is build_messages("", [rag_block]), not the full _compose_user_content; it is a seam probe, not a full Writer turn (F4). The code inspection confirms the overview is not appended to the Writer blocks. |
| MEM06-G4-REFS | pass | old_episode_refs=18, episode_only_refs=18, episode_refs_in_evidence=0, episode_source_ids=18, sample 5/5 row: same-chat, unresolved=0, fact_refs=8, speech_projection=true. **Caveat:** overview_episode_refs=20 is the bundle overview-lineage field, not the <Old_Episode> block refs; the contract literal "episode_refs expected 0" should be read as episode_refs_in_evidence=0 (F3). |
| MEM06-CHAT-SCOPE | pass | row_chat_ids={target:102}, rows_without_chat_id=7; other-chat query 10 candidates, foreign=0; other_chat_message_hits=0; same_chat_source_ref=true, other_chat_source_ref=false. **Caveat:** the 7 null-chat period rows and 8/10 no_date other-chat candidates are not individually scope-proven; the assertion ignores nulls (F2). The G4 5/5 same-chat sample and the mca_source_refs same/other probe are the real chat-scope proof. |

## 6. Findings

| ID | Severity | Class | Finding (reproduction -> expected -> actual) | Disposition |
|---|---|---|---|---|
| F1 | LOW | BACKLOG_ONLY (MEM-03/community) | Run retrieve(mode=thematic) on -1002661910336 with memory_communities=true, community_builds=1130, community_active=1: expected the assertion text "community contract exercised"; actual community=0, community_channel_used=false, community_expected=true, channels lexical+vector. The assertion passes on mode/status/candidates, not on a community candidate. | Nonblocking for MEM-06: the row thematic component is the existing thematic mode; the dedicated multi-year line is MEM-03. The expected text is too strong and must not be cited as community proof. Add a MEM-03/community follow-up: check whether the active build communities are matchable for this query. |
| F2 | MEDIUM | IN_SCOPE (binding/evidence precision; no product code) | MEM06-CHAT-SCOPE aggregates row_chat_ids={target:102} but records rows_without_chat_id=7; the JSON chat_scope.other_chat_query_chat_ids is {target:2, no_date:8}. The assertion expected "all retrieval rows/refs scoped to chat" is stronger than the evidence: null chat_id rows are neither proven target nor proven foreign. | Nonblocking for MEM-06 because the G4 sample 5/5 same-chat and the mca_source_refs same/other probe pass; but the PM binding must say "source-ref and sampled-episode scope proven; 7 imported period rows have chat_id=NULL and are not individually scope-proven", not "all rows". If the row chat-scope criterion is read as "every retrieved row", this is an unresolved item; the evidence as recorded is transparent. |
| F3 | LOW | BACKLOG_ONLY (naming) | g4.raw.overview_episode_refs=20 is bundle.episode_refs (overview lineage), while <Old_Episode> refs are 18 and episode_refs_in_evidence=0. The contract text says "episode_refs (expected 0)"; a literal reader could mistake the 20 for a failure. | Keep the harness labels; PM/Builder should use episode_refs_in_evidence=0 and episode_only_refs=18 in the binding. Optionally reset the overview result before G4 so the bundle does not carry a previous query overview; not required for this run. |
| F4 | LOW | BACKLOG_ONLY (probe scope) | MEM06-G1-HINTS payload is build_messages("", [rag_block]) (928 chars vs rag_chars=927), not the full _compose_user_content Writer payload. The runtime no-leak check is a seam probe; the full-payload separation is proven by code inspection (build_messages receives user blocks only; overview/bundle are not appended). | Accept as a documented G1 limit; do not describe the 928-char payload as the full Writer payload. |
| F5 | LOW | BACKLOG_ONLY (read-only precision) | Run-2 snapshot has sidecars=["-wal","-shm"]; snapshot_sha256 and _after cover the main file only; sidecars are recorded but not hashed. The main file is unchanged and mode=ro + the product write OperationalError support read-only behavior. | Accept; for a future harness version, hash sidecars or checkpoint/delete them before the run and record it. No product impact. |
| F6 | LOW | BACKLOG_ONLY (documentation) | A1-HIST shows dropped_budget=11 and dropped_subject=14 against pool 16. In select_period_rows, dropped_budget is a subcategory of dropped_subject, not a second disjoint counter; the summary does not say so. | Add a note that the counters are not additive; the assertion only requires their presence, not a sum. No product impact. |
| F7 | INFO | BACKLOG_ONLY (evidence completeness) | P1 profile_facts=0 is in the run-2 JSON but the summary P1 actual shows only name_present/rows/row_years; the P1 assertion passes on retrieval rows. This is the known P1 subject-material limit (A2), not new. | Surface profile_facts/profile_years in the summary for P1-P3 in the next harness revision; the JSON remains the authoritative artifact. |
| F8 | INFO | BACKLOG_ONLY (forensic note) | Run-2 summary generated 07:55:55 UTC; commit 226fe0a31 author date 19:55:49 +1200 (07:55:49 UTC), a 6 s inversion; run-1 is consistent. This is clock skew, not a claim of fabrication. | Do not use commit timestamps as run-time proof; the hashes, harness identity and G4 mutation are the proof. |

No finding is a product-code defect, and no finding reopens G1/G4 as product gaps. F2 is the only finding that must constrain the PM binding wording.

## 7. Section 7 binding wording check

The architect section 7 wording is **architecturally accurate and does not overclaim** in the directions that matter:

- **G1:** "ONTO-01 contribution ... typed definitions/constraints in the same retrieve/overview/bundle; it does not add candidates and is not rendered into the Writer text." Run-2 G1 confirms hints/bundle slots and identical candidates; the code confirms the Writer payload only receives blocks. The "payload" caveat F4 is a probe-scope precision, not a contradiction.
- **G4:** "<Old_Episode> is a P0 verbatim block outside the bundle per-list 20-ref caps; its provenance is the episode span (source_ids, first_ts, last_ts) ... same chat by construction." Run-2 G4 confirms episode_refs_in_evidence=0, episode_only_refs=18, 5/5 same-chat sample; _build_old_episodes calls get_messages_around(chat_id, ...). The "20-ref caps" wording is about the bundle lists; overview_episode_refs=20 is the separate overview-lineage field (F3).
- **Thematic:** "the existing thematic mode/community contract **where applicable**." The hedge is honest; the run does not exercise the community channel (community=0), so the binding must not upgrade "where applicable" to "community proven".
- **Five classes:** "For the five classes ... and P1-P3 the trace shows loss points L1-L7." The architect trace supplies the loss-point mapping; the G2 run supplies the runtime class shapes. The G2 evidence does not independently re-derive L1-L7; that is the architect artifact role.
- **"No second router, separate summary pipeline, or phrase dictionaries":** this is MEM-08/reuse-inventory territory, already accepted by review r1; G2 does not contradict it. intent_source=query_marker is the existing period-intent parser, not a new route dictionary.
- **Missing/unsaid limits:** the wording does not mention compat_not_proven/vector_rows=0, one chat/one snapshot, or the DevOps execution. These are omissions, not overclaims; the PM binding must add a limits sentence and must fill <path/sha> with the **run-2** artifact, not the parent run-1 file.

**Binding requirement:** bind the run-2 JSON/summary/hashes (exact sha256 in section 1) and add: "G2 = one read-only run by DevOps on a fresh 0fce97a14 snapshot, chat -1002661910336, harness 9073080a4; vector leg compat_not_proven; community channel 0 (MEM-03/community observation); 7 imported period rows with chat_id=NULL not individually scope-proven; Reviewer did not re-execute production."

## 8. Residual limits (exact)

1. **G1:** ONTO-01 hints are in RetrievalOverview.semantic_hints/bundle, not in Writer text. The G2 runtime check is the RAG-block build_messages seam, not the full _compose_user_content payload; the full-payload separation is code-inspected.
2. **G4:** <Old_Episode> refs are not in bundle.evidence; provenance is stats.spans (source_ids, first_ts, last_ts) plus the sample. bundle.episode_refs=20 is the overview-lineage field, not the episode block; the measured G4 field is episode_refs_in_evidence=0.
3. **Vector:** compat_not_proven, vector_rows=0 in the period legs; no semantic-retrieval claim. The base G1 vector-channel candidates are not proof of vector semantics; L7 remains an environment limitation.
4. **Breadth:** one chat -1002661910336, one fresh snapshot per run, one run per class; no second chat, no full 20k suite, no live LLM/Writer/Telegram turn, no compile_lore_story LLM synthesis.
5. **Lore:** the two readers are called without LLM; graph facts are 0 for both topics; the dense windows (2022/2023) and rendered dialogue lines are strong. The creative LoreCompiler synthesis remains outside this evidence.
6. **Old_Episode_plain:** empty, as the A2 baseline; composition explains non_message_candidates; no proof that an arbitrary ordinary question cannot get a plain episode - only this query/chat/snapshot.
7. **MEM06-THEMATIC:** community=0 despite memory_communities=true and one active build; community channel not used in this run. Nonblocking MEM-03/community observation (F1); not a MEM-06 acceptance claim.
8. **Chat scope:** 7 retrieved period rows (history_import) have chat_id=NULL; the assertion records them but ignores nulls. The same-chat proof rests on the G4 sample 5/5 and the mca_source_refs probe. Binding must not say "all rows".
9. **Snapshot/read-only:** main-file sha256 before/after equal; snapshot sidecars -wal/-shm present and not hashed; mode=ro and product write OperationalError support read-only, but the byte-level proof covers the main file only.
10. **Execution/independence:** DevOps executed the production snapshot; I did not re-execute it (snapshot deleted; no SSH/production access). My independent proof is code inspection at 907, py_compile, smoke 5/5, fixture 19/19, the mutation, and the run-1/run-2 hash/identity checks.
11. **Run-1:** historical 18/19 failure; preserved and not overwritten. The parent g2-mem06.json is run-1 and must not be bound as the passing artifact.
12. **P1:** profile_facts=0; known A2 material limit. profile_facts=7/10 for P2/P3. The P1-P3 assertions check retrieval rows, not profile material; the JSON records both.
13. **Counters:** dropped_budget is a subcategory of dropped_subject; not additive (11+14 > pool 16). No product defect.
14. **Timestamps:** the run-2 summary/commit timestamps have a 6 s clock-skew inversion; not used as proof.

## 9. Is the absence of an independent third real run blocking?

**No.** The concrete reasons:

1. **Two real runs exist**, not one: run-1 (18/19) on a fresh snapshot with harness a896db4aa, and run-2 (19/19) on a different fresh snapshot with harness 9073080a4. Run-2 is not a fabricated overwrite: both file sets and hashes are preserved, and the commit history separates them.
2. **The only discovered defect was deterministic and is fixed**: the run-1 failure was the G4 resolver not handling row:; run-2 adds row: and the mutation removing row: reproduces the failure (MEM06-G4-REFS=fail, exit 1) while all other assertions remain pass. The G4 assertion is load-bearing, not a tautology.
3. **I independently exercised the harness**: py_compile, smoke 5/5, fixture 19/19, mutated smoke 2 failed/3 passed. The fixture exercises the Writer path, Lore, P1-P3, G1, G4 row/msg, OLDP and the missing-snapshot path. This is independent of the production JSON.
4. **The run is non-stochastic and read-only**: failing LLM/embedding stubs, no network, no product writes, one chat, one snapshot per run. There is no sampling/LLM noise that a third run would average out.
5. **The production snapshot was deleted and I have no production access**: a Reviewer-executed third run would require a new production snapshot and SSH, i.e. a new operational action, not a correction of the evidence. The section 5 contract assigns the run to a Builder/Reviewer/DevOps agent and the review to the Reviewer; it does not require the Reviewer to execute the snapshot run.
6. **The residual risk is evidentiary, not a missing sample**: the snapshot bytes cannot be re-hashed after deletion. That is a genuine limit (recorded section 8.10), but it is not a reason to reject a hash-bound, 19/19, mutation-tested run when the exact candidate/harness/snapshot identities and run-1/run-2 separation are consistent and the values match the A2 baseline. If the project later decides that every acceptance run must be Reviewer-executed, that is a new gate; it is not a MEM-06 blocker under the current section 5/7 contract.

## 10. Nonblocking community observation (classification)

**Classification: nonblocking MEM-03/community observation, not a blocking gap for MEM-06.**

- Evidence: run-2 MEM06-THEMATIC actual {"mode":"thematic","status":"ok","candidates":8,"channels_used":["lexical","vector"],"community":0,"community_channel_used":false,"community_expected":true}; gates memory_communities=true, community_builds=1130, community_active=1, mca_community_members=7,885,020. The fixture, by contrast, records channels_used=["lexical","vector","community"] (community channel attempted), so the harness can exercise the channel; the production run did not.
- Why not blocking: MEM-06 thematic component is the existing thematic mode; the dedicated multi-year thematic line is VMQ-MEM-03 (REAL_GAP), explicitly outside MEM-06 in the architect section 7 wording. The assertion pass criterion is mode/status/candidates, and it passes; the community=0 is recorded in the actual and the summary.
- Why it must not be overstated: the assertion expected text "community contract exercised" is not true for run-2; do not cite it as community coverage. The PM binding should say "thematic mode invoked; community channel returned 0/not used in this one run".
- Follow-up (MEM-03/community, backlog): check whether the active build communities are matchable for the A1 topic (label/keyword/proven_community_ids selection), and whether community=0 is data-shaped or a channel gap. No product change in MEM-06.

## 11. Write scope / disposition

- This artifact is the only write: plans/features/vmq-onto-01/evidence/acceptance-closeout-2026-11-19/review-mem06-g2.md.
- No product, test, map, status or commit change; no production/SSH.
- **Verdict to Orchestrator/PM:** MEM-06 = APPROVED_AS_ACCEPTANCE_EVIDENCE (G2 evidence sufficient with section 8 limits). PM binds the section 7 wording with the run-2 artifact and the limits; the row remains PENDING until that binding. No product-code approval and no VERIFIED claim by this review.