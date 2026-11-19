# TIME-03 real-archive S1-S7 acceptance analysis

Роль: **Reviewer** (subagent). Модель: **DeepSeek V4.1 Flash 1017** (`opencode-go/deepseek-v4.1-flash`). Сессия: `ses_e0bbc36d5ffevLxjwde8cWoDYt`.
Дата: **2026-11-20**, часовой пояс **+12:00** (UTC+12).
Режим: read-only по продукту/картам/статусам; единственная запись - этот артефакт.
Без SSH, без production, без деплоя, без коммита. VERIFIED не заявляется; 2.58.220 не релизить.

```json
{
  "finding": "TIME-03 real-archive S1-S7 acceptance",
  "verdict": "MIXED",
  "harness_reference_fix": true,
  "product_needs_fix": true,
  "release_2_58_220": false,
  "candidate": "65edc92dc9b06b1589e68c98ed51e2fc1a1e4f5c",
  "baseline": "0fce97a14338521a24d94f560e896ebcb19f9492",
  "harness_tip": "73ded6676b6ee25f9f0656ec8a5992c0356bc2ff",
  "evidence_commit": "640ed967e",
  "run": "run-0fce97a14-r2",
  "snapshot_sha256": "fc04ad1da42f91dd0323e32841f00cbdfbd7e134a526225dae7511b69f8621cc",
  "effective": {"flags.graph_rag_enabled": true, "limits.graph_rag_facts_limit": 10, "source": "db_hot_config/read-only PG"},
  "scenarios": {"executed": 7, "pass": 0, "fail": 6, "informational": 1},
  "product_regressions": [
    "S3 episode 1/1 baseline -> 0/1 candidate (2026 -> 2025)",
    "S4 episode 1/1 baseline -> 0/1 candidate (2025+2026 -> 2025)",
    "S2 wrong-period episode 2025 vs expected 2022",
    "S1 partial multi-year coverage (2024 only of 2022/2023/2024)"
  ],
  "reference_defects": [
    "S1 required 'facts' are message anchors; metric scans fact rows only",
    "S6 required 'facts' are message anchors; metric scans fact rows only",
    "S5 required facts selected with no terms; exact IDs arbitrary",
    "S2/S3 query label vs reference terms not validated as reachable",
    "S4 one hashed fact of 16 current facts treated as the required fact",
    "temporal metric coupled to required-anchor hits, not returned period rows",
    "episode metric first-span only; S1 one-episode 2024 counts 1/1",
    "S1 participant attribution not measured (facts-only n/a)"
  ],
  "next_action": "Builder fixes the proven S3/S4 episode channel regression (and S2 wrong-period episode) before release; harness reference/metric corrections are a blocking prerequisite for the rerun"
}
```

## 1. Reviewed objects and run integrity

| Объект | Значение |
|---|---|
| Candidate | `65edc92dc9b06b1589e68c98ed51e2fc1a1e4f5c` |
| Baseline | `0fce97a14338521a24d94f560e896ebcb19f9492` |
| Harness | `vmq/time03-scenarios` tip `73ded6676`, evidence commit `640ed967e` |
| Snapshot | `fc04ad1da42f91dd0323e32841f00cbdfbd7e134a526225dae7511b69f8621cc`, 4 479 574 016 B |
| Chat | `-1002661910336` |
| Effective config | `flags.graph_rag_enabled=true`, `limits.graph_rag_facts_limit=10`; `db_hot_config`, read-only PG |
| Run | `plans/features/vmq-onto-01/evidence/mem07/time03-scenarios/run-0fce97a14-r2/` |
| Baseline JSON sha | `0eb05f8a717801a9e140eb6dc6edb7c61e27043c68fdaf594175c96639c94543` |
| Candidate JSON sha | `3cf4ed99406fdcbf5ec99947ff7f880c9c3ee925482d8cc9e86c414b1a38106b` |

Integrity is technically sound for what it measures: snapshot sha unchanged before/after, `quick_check=ok`, `user_version=48`; 7/7 executed; no fabricated/unresolved refs; no text/names in output; socket egress blocked; LLM/embedding stubs only; no unexpected traceback; `vector_leg=compat_not_proven`; 1 ERROR / 31 WARNING, 15 expected read-only writes; one chat, one run. Baseline and candidate used the same snapshot and effective config. Output SHA files match the actual JSON files.

Limits: read-only snapshot, not live process; no Writer prose (payload/blocks only); vector leg not proven; one chat/run; S1-S7 references are archive-derived by deterministic rules, not independently validated; stubs mean no live LLM cost/quality.

## 2. Reference validity

The metric `required_fact_recall` compares `reference.anchors` to `entry._items`, but `_items` is built from `_rag_unified_rows` fact rows only (`time03_scenarios.py:468-483`), and `_item_refs` yields `fact:<id>`, item_id, `tg:<id>` (`:391-402`). `_anchor_refs` includes `row:<id>`, `msg:<id>`, `tg:<id>` (`:580-586`). Message anchors can therefore only match a fact through a shared `tg:`; `row:`/`msg:` never appear in fact refs.

| Scenario | Reference anchors | Fact/message kind | Reachability of exact `required_fact_recall` | Verdict on metric |
|---|---|---|---|---|
| S1 | 3 anchors: `row:1660629` (2022), `row:1681671` (2023), `row:1320292` (2024) | messages; support facts=0, messages=16 per year, picked=1 per year | **Structurally impossible** to count as facts: no fact rows in the reference and metric scans facts only | HARNESS/REFERENCE DEFECT: 0/3 is not a fact failure |
| S2 | `fact:1723` (2022) | fact | Fact exists; query uses `e1.topic` label, reference uses `e1.topic` terms; product period pool 16/kept 2 dropped 14; exact fact not validated against product ≥2-stem eligibility | FACT ID VALID IN SNAPSHOT, but required/reachable status unproven; 0/1 not enough for product verdict |
| S3 | `fact:1723` (2022), `fact:13825` (2026) | facts | Both exist; query label vs reference terms; period pool 16/kept 1 dropped 15; no 2026 anchor in returned facts | Fact reference unvalidated; episode metric separately valid |
| S4 | `fact:29654` (2026) | fact | One hashed fact of 16 current facts; query current; base top-10 returned 2026 facts but not anchor; no period fill | Single exact anchor is not a validated required set; 0/1 cannot alone prove product failure |
| S5 | `fact:3420` (2024), `fact:3315` (2024) | facts | `_make_ref` called with **no terms**, `per_year=2`, `mode=year`; anchors are hash-selected among all 16 2024 facts; query is broad | HARNESS/REFERENCE DEFECT: exact IDs are arbitrary; 0/2 invalid as required fact recall |
| S6 | `row:1657904` (2022), `row:1654030` (2022) | messages; facts=0 | **Structurally impossible** as facts; candidate payload does contain `msg:1654030`, but item universe is facts only | HARNESS/REFERENCE DEFECT: 0/2 is not a fact failure |
| S7 | none (missing-info token) | none | informational; source proof 8/8 | No fact recall required |

`time03_scenarios.py:628-644` computes `hits` and `delivered_years` only from required-anchor hits; temporal correctness is therefore not independent. `:716-740` checks only the first episode span and any expected year, so S1's single 2024 episode counts 1/1 despite 2022/2023 missing. `:672-690` computes participant attribution from fact items only, so S1 has `n/a` even though its episode has 11 participants. `:163-205` `_make_ref` mixes message/fact anchors; `:350-365` S5 no-term selection; `:326-345` S4 one-fact current reference; these are reference/metric defects, not proof of product failure.

## 3. Per-scenario analysis

### S1 - long-term person without year

Baseline: fact 0/3, relevance 0/10, episode 0/1 (first span 2026), temporal 0/3, participant n/a. Candidate: fact 0/3, relevance 3/10, episode 1/1 (first span 2024, 97 messages, 73 sources, 11 participants), temporal 0/3, participant n/a.

Reference is message-only; fact 0/3 is structurally invalid. Candidate made a real but partial improvement: episode moved from 2026 to 2024 and relevance rose; 2022/2023 evidence is still absent, and the episode metric's first-span-any-year rule counts one 2024 episode as 1/1. S1 does not satisfy the owner's multi-year person requirement; it also violates the "no one-episode closure" rule in the metric. The 0/3 fact metric cannot be used as a product failure.

### S2 - old story by partial cue

Baseline: fact 0/1, relevance 9/10, no episode, temporal 0/1, participant n/a. Candidate: fact 0/1, relevance 10/10, episode 0/1 (first span 2025, 41 messages, 8 participants), temporal 0/1, participant 2/2.

Reference is one real 2022 fact; product returns 2026 facts and a 2025 episode. The candidate created a plausible but wrong-period episode where baseline had none; the old 2022 fact is not delivered. Relevance is high but does not establish the old story. Regardless of whether the exact fact is too strict a reference, S2's episode is wrong (2025 vs expected 2022) and the old period is missing: product gap. Fact 0/1 cannot be fully separated from reference/query validity, but it does not rescue S2.

### S3 - relationship change across years

Baseline: fact 0/2, relevance 3/10, episode 1/1 (first span 2026, 43 sources, 6 participants), temporal 0/2. Candidate: fact 0/2, relevance 4/10, episode 0/1 (first span 2025, 16 sources; second 2024), temporal 0/2.

This is a **real candidate episode regression**: same query/reference, baseline first span 2026 meets expected [2022, 2026], candidate first span 2025 does not. Candidate payload lost baseline-only 2026 message refs. Fact 0/2 is not proven product failure because the exact fact anchors/query terms are unvalidated; the episode regression alone fails S3.

### S4 - current state, stale history

Baseline: fact 0/1, relevance 7/10, episode 1/1 (first span 2025+2026, 41 sources), temporal 0/1, stale-history pass. Candidate: fact 0/1, relevance 7/10, episode 0/1 (first span 2025, 28 sources; second 2024), temporal 0/1, stale-history pass.

This is another **real candidate episode regression**: baseline includes 2026, candidate loses it. The fact anchor `fact:29654` is one of 16 current facts selected by hash; base top-10 current facts do not include it in either variant, and no period fill runs. The fact 0/1 is therefore not a fair exact-required metric; the episode loss is independently valid and blocks S4.

### S5 - explicit year and sequence

Baseline: fact 0/2, relevance 1/9, episode 1/1 (2024), temporal 0/1; period 2024 rows 1, 2026 rows 8; `kept=8`, `dropped_budget=10`. Candidate: fact 0/2, relevance 2/10, episode 1/1 (2024), temporal 0/1; period 2024 rows 2, 2026 rows 8; `breadth_used=2`.

Reference is arbitrary (no topic terms; hash-selected 2024 facts); exact fact 0/2 is invalid as required recall. Candidate improved 2024 period rows 1 -> 2 and relevance 1/9 -> 2/10; episode remains correct. Temporal 0/1 is a metric defect: candidate returned 2024 period rows but `time03_scenarios.py:643-644` counts only required-anchor hits. S5 has a real modest improvement, but the fact/temporal metrics need correction.

### S6 - similar episodes

Baseline: fact 0/2, relevance 0/10, episode 1/1 (2022, 8 sources), temporal 0/1, participant 2/2. Candidate: fact 0/2, relevance 0/10, episode 1/1 (2022, 12 sources, 5 participants), temporal 0/1, participant 2/2.

Reference is two message anchors; fact 0/2 is structurally invalid. Episode selection is correct in both; candidate source count/participants are at least as good. S6 has no product regression; its fact 0 is a harness defect. No one-episode closure: S6 correctly requires a similar pair; the metric's first-span check is still weak for distinguishing multiple similar episodes, but the episode result is correct.

### S7 - missing information

Informational in both; no anchors; source proof 8/8; no fabricated refs. No product failure.

## 4. Candidate regressions and real improvements

**Regressions:**
- S3 `<Old_Episode>`: baseline first span 2026 (43 sources/6 participants) -> candidate 2025 (16/4); expected 2022/2026; candidate 0/1. Root seam: `services/direct_chat_service.py:11098-11101` changes `_build_old_episodes` request from default channels (`None`, includes vector/episode message candidates) to `channels=("exact","lexical")` with `no_age_bias=True`; baseline-only payload refs include 2026/2025 message rows, candidate-only refs include different 2024/2025 rows. The loop still accepts message candidates (`if cand.entity_type != "message"`), so vector message hits were not inherently discarded; removing the vector channel lost the 2026 anchor. This is the exact episode regression.
- S4 `<Old_Episode>`: baseline first span 2025+2026 (41 sources/7 participants) -> candidate 2025 (28/7); expected 2026; candidate 0/1. Same channel seam; baseline-only 2026/2025 message refs are lost.
- S2 `<Old_Episode>`: candidate 2025 vs expected 2022; baseline no episode. Candidate created a wrong-period episode; no age bias/window alone did not produce the old period. The episode path needs period/relevance selection, not only channel restoration.
- S1 coverage: candidate episode only 2024 (plus 2025), missing 2022/2023; metric overstates 1/1. This is partial product coverage, not a full regression versus baseline (which had 2026 only).

**Real improvements:**
- S1 relevance 0/10 -> 3/10 and episode year 2026 -> 2024 (partial, still not multi-year).
- S2 relevance 9/10 -> 10/10 (but wrong episode; not acceptance).
- S3 relevance 3/10 -> 4/10 (but episode regression).
- S4 relevance unchanged 7/10; episode regression.
- S5 relevance 1/9 -> 2/10 and 2024 period rows 1 -> 2; episode correct; modest real.
- S6 no regression; source proof 1.0 both; no fabricated refs; latency 1.5-3.3 s, retrieve 3-5, payload up to 10,295 chars.

No year-share metric is used. Source proof is 1.0 (107/107, 50/50, 41/41, 61/61, 27/27, 40/40, 8/8; unresolved 0; weak 7-10). The source-proof result is real but does not compensate for recall/episode failures.

## 5. Owner acceptance

0/7 is **not acceptance**. The fact-recall metric cannot be used as-is for S1/S6 (structurally unreachable), S5 (arbitrary no-term facts), and S2/S3/S4 require reference reachability/relevance validation before a 0 is attributed to the product. The temporal metric is coupled to required-anchor hits, so it reports 0 even where the candidate returned an expected period year (S3 2026, S4 2026, S5 2024). The S1 episode metric violates the no-one-episode rule and the multi-year completeness requirement; participant attribution for S1 is not measured.

Even with those harness defects set aside, the real-archive run proves a **product regression** in S3/S4 episodes and a **wrong-period episode** in S2. Those are user-visible `<Old_Episode>` payload changes, independent of the fact-reference dispute. S3/S4 are baseline 1/1 -> candidate 0/1; S2 baseline n/a -> candidate 0/1 at 2025 instead of 2022. This blocks release 2.58.220.

The candidate's genuine improvements are partial (S1 relevance/episode year; S2 relevance; S3/S4 relevance small; S5 2024 rows/relevance; S6 no regression) and do not compensate for episode regression and missing old/current facts. Source proof, no fabricated refs, bounded latency/cost are good but are not acceptance by themselves.

## 6. Required corrections and rerun plan

### Harness/reference corrections (blocking for re-acceptance)

1. Separate reference anchor kinds. `required_fact_recall` must use **fact anchors only**; if a scenario has message/episode anchors, either mark fact recall `n/a` or add a separate `required_evidence_recall` over payload/episode/source refs. S1 and S6 must not be scored 0/3 and 0/2 as fact failures.
2. Validate every reference anchor at build time: resolve in the same snapshot/chat, kind fact/message, year/status/origin, and whether it is in the product's accessible/eligible universe. Emit `reference_validation` with pass/fail; refuse an unvalidated reference instead of scoring 0.
3. S5: remove the no-term hash-selected facts. Build the reference from topic/query terms or measure explicit-period coverage/sequence over returned period rows; do not require exact arbitrary IDs.
4. S2/S3: make the query entail the reference terms (or build references from the query), and validate that fact anchors meet the product's relevance contract (status/kind/year/chat, shared-stem threshold or an explicit relevance label). Do not require a fact the product's own selection policy would reject.
5. S4: replace one hashed current fact with a validated set of current-period facts (or a representative required subset), and require current evidence plus stale labeling; one missing fact of 16 is not a fair exact 1/1.
6. Temporal correctness: compute from returned period rows/episode years/sequence, not only from required-anchor hits. S5 must credit the 2024 period rows; S3/S4 must not automatically get 0 when the returned period year is expected but the fact anchor is absent.
7. Episode completeness: require expected-year coverage (for S1 all 2022/2023/2024 or an explicit coverage ratio), not just first span intersects any expected year. Keep the no-one-episode rule; S1's single 2024 episode must not be 1/1 for a three-year scenario.
8. S1 participant attribution: use episode/source participants or the person UID against the episode; facts-only n/a does not measure the owner requirement.
9. Rerun only after reference validation passes on the same snapshot/effective config; no blind rerun. Record the corrected reference hashes and validation results.

### Product corrective (blocking release)

Send Builder the exact episode regression:
- File: `services/direct_chat_service.py:11098-11101` (`_build_old_episodes` request).
- Baseline request default channels (`None`) produced S3 first span 2026 (43 sources/6 participants) and S4 first span 2025+2026 (41/7); candidate `channels=("exact","lexical")` produced S3 2025 (16/4) and S4 2025 (28/7); expected S3 [2022,2026] and S4 [2026], so 1/1 -> 0/1. Restore vector/episode message-candidate coverage (for example `channels=("exact","lexical","vector")` with the existing message filter), or an equivalent message-only vector leg, while keeping `no_age_bias=True` and the exact/lexical path; prove S3/S4 parity and S6 no regression on the real archive. Contract §4.1's exact/lexical wording needs Architect addendum if vector is restored.
- S2: candidate's 2025 episode for a 2022 cue is not fixed by channel restoration alone; add period/relevance selection so a no-year old-story cue does not present a later similar episode. Baseline n/a -> candidate 0/1 (2025 vs 2022). Evidence must show the old period or honest absence, not a wrong-period episode.
- S1: after harness correction, require multi-year coverage; candidate only 2024 (plus 2025) is partial, not a full long-term-person recall.
- S4 current fact/ranking: only pursue after reference validation establishes `fact:29654` is a required current fact; both variants 0/1, so this is a pre-existing ranking/recall gap, not a candidate regression.


## 6.1 Attribution limits

The S3/S4 episode regression is proven by the same query/reference producing baseline 1/1 and candidate 0/1. The exact split between the two candidate changes in `_build_old_episodes` (channels `exact/lexical` vs `no_age_bias=True`) is not isolated by this run; the channel restriction is the primary seam because baseline-only payload refs are 2026/2025 message rows and the loop still accepts message candidates. Builder should ablate the channel change on the same snapshot before finalizing the fix. S2's 2025 episode is a wrong-period result for the 2022 expected fact, but the query label is broad; after the harness query/reference is tightened, it must be rechecked whether a specific 2022 cue still returns 2025. Until then S2 is a product episode-selection gap plus query/reference ambiguity, not a proven candidate regression.

## 7. Verdict and single next action

**MIXED: `HARNESS_REFERENCE_FIX` + `PRODUCT_NEEDS_FIX`.**

- 0/7 is not acceptance; no VERIFIED; do not release 2.58.220.
- Harness/reference defects are real (S1/S6 message anchors vs fact-only metric; S5 arbitrary facts; S2/S3/S4 unvalidated reachability; temporal coupling; S1 first-span/one-episode; S1 participant n/a).
- Product regressions are real and independently blocking: S3/S4 episode 1/1 -> 0/1; S2 wrong-period 2025 episode; S1 partial multi-year. The episode regression is caused by the candidate's `_build_old_episodes` channel seam.
- Genuine improvements: S1 relevance/episode year, S2 relevance, S3/S4 small relevance, S5 2024 rows/relevance, source proof, latency; they are partial/incidental relative to the failed acceptance.

**Single next action:** send the Builder the exact S3/S4 `<Old_Episode>` regression and S2 wrong-period case for a targeted episode-path correction; do not release. The harness owner must fix reference validation/metrics in parallel, and the rerun must use the corrected references on the same snapshot/config; no blind rerun.

Residual limits: one chat/run, read-only snapshot, no live Writer prose, vector leg `compat_not_proven`, LLM/embedding stubs, no statistical generalization. The 0/7 result is a fail historically; after harness correction and product fix, a fresh baseline/candidate run is required. No product/map/status edits; no commit.
