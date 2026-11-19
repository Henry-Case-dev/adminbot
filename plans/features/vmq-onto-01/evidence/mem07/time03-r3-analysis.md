# TIME-03 r3 real-archive analysis

Роль: **Reviewer** (subagent). Модель: **DeepSeek V4.1 Flash 1017** (`opencode-go/deepseek-v4.1-flash`). Сессия: `ses_e0bbc36d5ffevLxjwde8cWoDYt`.
Дата: **2026-11-20**, часовой пояс **+12:00** (UTC+12).
Режим: read-only по продукту/картам/статусам; единственная запись - этот артефакт.
Без SSH, без production, без деплоя, без коммита. VERIFIED не заявляется; 2.58.220 не релизить.

```json
{
  "analysis": "TIME-03 valid schema-2 r3 real-archive acceptance",
  "verdict": "PRODUCT_NEEDS_FIX",
  "candidate": "357b3f4eb03412527f526078faa4babeac25cea5",
  "baseline": "0fce97a14338521a24d94f560e896ebcb19f9492",
  "harness": "cef4ebce3c3d443eac14bc5b08a43438a051945d",
  "evidence_commit": "af78c5fe0",
  "run": "run-0fce97a14-r3",
  "schema": "vmq-time03-scenarios/2",
  "snapshot_sha256": "40a5b00e9ada13939e607b54a19d5c533197316c302adb3878f3284005ce4abc",
  "result": {"executed": 7, "pass": 0, "fail": 6, "informational": 1},
  "reference_valid": true,
  "vector": {"vec_ok": false, "sqlite_vec_off_reason": "embed",
             "stub_embed_calls": 0, "vector_message_counters_in_output": false},
  "product_gaps": [
    "S1 message anchors 2022/2023 missing; 2024/2025 spans only; relevance regression 0.9 -> 0.3",
    "S2 2022 fact missing; 2025/2026 episode instead of 2022",
    "S3 2022 fact/span missing; 2026 only second span; first span 2025",
    "S4 current 2026 facts and 2026 episode missing; base 10 facts not anchors",
    "S5 2024 fact anchors 0/2 despite 2024 period rows/episode",
    "S6 second 2022 message anchor missing; fact 1/2"
  ],
  "next_action": "Builder converts main lexical/period graph-fact candidates to their source message anchors and orders episode anchors by evidence; do not patch vector again; no release"
}
```

## 1. Reviewed objects and run integrity

| Object | Value |
|---|---|
| Candidate | `357b3f4eb03412527f526078faa4babeac25cea5` |
| Baseline | `0fce97a14338521a24d94f560e896ebcb19f9492` |
| Harness | `cef4ebce3c3d443eac14bc5b08a43438a051945d` (schema 2) |
| Evidence | `plans/features/vmq-onto-01/evidence/mem07/time03-scenarios/run-0fce97a14-r3/`, commit `af78c5fe0` |
| Snapshot | `40a5b00e...`, 4 490 485 760 B, chat `-1002661910336`, read-only, `quick_check=ok`, uv48 |
| Config | `graph_rag=true`, limit 10; `db_hot_config` + read-only PG; gates all true |
| Output sha | baseline `b17ffc90...`, candidate `026ba14...`; actual JSON hashes match `.sha256` |

Assertions pass: `SNAPSHOT-READONLY`, `CONFIG-FAIL-CLOSED`, `NETWORK-OFF`, `SCENARIOS-EXECUTED`, `REFERENCE-VALID`, `NO-FABRICATED-REFS`, `NO-TEXT-NAMES`. 7/7 executed; no text/names; no fabricated/unresolved refs; S7 informational. Diagnostics: 1 ERROR / 38 WARNING, 22 expected read-only writes, 0 unexpected tracebacks; stub embed 0 / generate 7; network blocked. Candidate code-root head and `product_sha` are both `357b3f4e...`; baseline both `0fce...`.

## 2. Reference validity

`REFERENCE-VALID` passed for S1-S6; references are valid, so 0/7 is not a reference-name failure. The required anchors that remain missing are:

| Scenario | Required anchors | Missing anchors |
|---|---|---|
| S1 | message `row:1653766`/`row:1675258`/`row:1318638` (2022/2023/2024) | all 3 |
| S2 | fact `fact:1723` (2022) | 1/1 |
| S3 | fact `fact:1723` (2022), `fact:14349` (2026) | both |
| S4 | fact `fact:15172`/`fact:18330`/`fact:20419` (2026, any-of-set) | all 3 |
| S5 | fact `fact:3241`/`fact:3254` (2024) | both |
| S6 | message `row:1654030`/`row:1654367` (2022) | second only (1/2) |

These are archive-derived, validated, and present in the same chat/snapshot. The misses are product delivery/selection gaps, not references or fabricated data.

## 3. Why the S3/S4 vector fix is not proven

Candidate `357b3f4e` adds `_RAG_EPISODE_VECTOR_CHANNELS = ("vector",)`, `_RAG_EPISODE_VECTOR_TOP_K=8`, `_RAG_EPISODE_VECTOR_MIN_STEMS=2` and a separate `_mca_rc.retrieve(..., channels=("vector",))` in `_build_old_episodes` (`services/direct_chat_service.py:11139-11178`, constants `:14748-14760`); graph-fact hits are converted to source message anchors. The main loop still discards non-vector graph facts (`:11202`). On r3:

- `configuration.vector.vec_ok=false`, `sqlite_vec_off_reason="embed"`, `stub_embed_calls=0`; the semantic vector leg cannot run as intended. Any 2026 additions can only be FTS/fallback or lexical, not proven vector retrieval.
- The schema-2 episode entry does **not** record `vector_message_candidates` or `vector_message_used` (the product stats exist, but `probe_scenario` does not copy them). The run therefore cannot prove the leg returned or used candidates; `vector_leg` is only a period stat.
- S3 has a 2026 complete second span (2025 first), S2 has 2025/2026, but S4 has only 2025/2025 and S1/S2 lack 2022; S3 lacks 2022. The vector-only recovery did not produce the required old/current anchors. It is not sufficient and is unvalidated under the acceptance stubs.

The material is reachable: S3 2026 is present as a second span; S4 base facts are 2026 (`row_years {'2026':10}`); S1/S2/S3/S5 anchors are valid snapshot rows. The missed path is **lexical/graph fact-to-message anchor recovery**: the main `_build_old_episodes` loop still drops `graph_fact` candidates from the main exact/lexical result (`if cand.entity_type != "message" and id(cand) not in vector_ids: skipped["not_message"]`). Only vector-result graph facts are converted; lexical graph facts that already carry a `tg_message_id` are discarded. That is a real product gap, not a reference defect. The vector leg also cannot be credited until the harness records its counters and/or runs with a real read-only vector/query embedding path; the lexical/graph path must independently pass.

## 4. Per-scenario misses

- **S1**: refs are 3 message anchors for 2022/2023/2024; candidate episode spans 2024/2025 (97 messages/73 sources; participant 1/1; first span subject true). Required recall 0/3; episode coverage 1/3; temporal 2/3 (2023/2024); relevance 3/10 versus baseline 9/10. Candidate added 2023/2024 facts but lost relevance and did not reach 2022/2023 episodes. This is a product multi-year anchor/relevance gap, plus a relevance regression.
- **S2**: required fact 1723 (2022); period pool 16, kept 7, breadth 2, final rows 2024:1/2026:9; episode 2025/2026; expected 2022. Relevance 1.0; fact 0; episode 0. Product returns a later analog instead of the old period.
- **S3**: required facts 1723/14349; period pool 16/kept 6; final rows 2024:1/2026:9; episode first 2025, second 2026 complete. 2026 is recovered but first span is wrong and 2022 is absent; fact 0/2; episode 0. Partial vector/lexical success, not acceptance.
- **S4**: required 2026 facts (any of 3); base rows 10 all 2026 but none of the anchors; no period fill (`plan_act=""`, `breadth_allowed=0`); episode 2025/2025; expected 2026. Fact 0/1, episode 0, temporal 1/1. Current 2026 anchor/episode inclusion is missing; graph facts are not converted to message anchors.
- **S5**: required 2024 facts 3241/3254; period pool 6/kept 6; final 2024:2/2026:8; episode 2024 complete (16 sources/3 participants); fact 0/2; relevance 0.2 versus baseline 0.111; temporal 1/1. Episode is correct, but the 2024 fact anchors are displaced by other 2024 rows.
- **S6**: required 2022 messages 1654030/1654367; payload/episode has 1654030 only; episode 2022 complete (12 sources/5 participants); fact 1/2; relevance 0; expected 2022. Second message anchor is missing.
- **S7**: informational; source proof 8/8; no fabrication.

## 5. Acceptance

**0/7 is not acceptance.** The references are valid and the defects are product-side. Source proof 1.0, no fabricated refs, latency 1.9-4.3 s, retrieve 4-6 calls, payload up to 10 295 chars; those are good but not acceptance. No year-share or one-episode rule is violated by the harness; S1 is correctly failed for multi-year coverage.

Real but partial improvements: S1 temporal 0 -> 2/3 and participant 1/1; S5 relevance 0.111 -> 0.2; S6 episode 2022 correct; source proof. Net S1 relevance is worse (0.9 -> 0.3) and S2/S3/S4 episodes are wrong-period; S3/S4 2026/2022 anchors are still missing. The candidate is not acceptable.

## 6. Single next action

**Builder: replace the vector-only recovery with lexical/graph fact-to-message anchor recovery from the rows already available.** In `_build_old_episodes` (`services/direct_chat_service.py:11202`), do not drop `graph_fact` candidates from the main exact/lexical result or from the already-retrieved period/base fact rows; convert every candidate with a resolvable `tg_message_id`/source message to its message anchor using the existing `_episode_anchor_of_ref`, apply the same 2-stem relevance threshold, and order/prepend these anchors by evidence (shared stems, weight, importance) before the 8-slot cap. Remove or demote the vector-only leg as the primary recovery; do not add a new store, embedding, LLM, DDL, flag, or calendar rule.

This is a different strategy from the vector patch: it uses existing lexical/graph facts and source messages, not embeddings. It should recover S1/S2/S3/S4/S5 episode anchors, including S3 2022 and S4 2026; S2/S3/S5 fact-slice anchors still need evidence-ranked period append, and S4 current facts may still need a current fact leg. **Do not rerun until this one change is built and reviewed; this change alone will not make 0/7 pass, so do not claim acceptance.** Add the missing `vector_message_candidates/used` to the evidence output or mark the vector path unproven; for an honest owner acceptance, either run with stored/read-only vectors and a real query embedding, or accept only the lexical/graph path.

Residual limits: one chat/run, read-only snapshot, no live Writer prose, vector semantic leg unproven, stubs; no VERIFIED; 2.58.220 remains blocked. No product/map/status edits; no commit.
