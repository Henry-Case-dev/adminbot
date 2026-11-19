# VMQ-MEM-07 - independent five-class evidence

- Generated (local): 2026-11-19 09:29:25 +0000
- Mode: snapshot
- Command: plans/features/vmq-onto-01/evidence/mem07/harness/mem07.py --db /tmp/mem07-snapshot.db --chat-id -1002661910336 --out /tmp/mem07-out --code-root /tmp/mem07-worktree
- Candidate: 0fce97a14338521a24d94f560e896ebcb19f9492
- Code root HEAD: ceceb4dedf96dc2f75d92abf9077422a0a78610c
- Product diff vs candidate: True
- Snapshot sha256: c1d45bdab4f91ae78744ceb721509a02709a2ac1b2eba9737347b0e4a8e0183d
- Snapshot quick_check: ok; user_version: 48; messages: 2083478
- Chat: -1002661910336; current_year: 2026; years: {'2022': 21383, '2023': 314090, '2024': 382046, '2025': 810831, '2026': 555128}
- Python: 3.12.3; sqlite: 3.45.1; sqlite-vec: 0.1.9; vector: {'vec_ok': False, 'vec_dim': None, 'sqlite_vec_off_reason': 'embed', 'sqlite_vec_loaded': True, 'vec_error': None}
- Stubs: embed_calls=1 generate_calls=33; socket_blocked=True

## Questions (auto policy)

| ID | class | template | expected years | delivered years | coverage anchor | coverage period | chrono | relevance | fabricated |
|---|---|---|---|---|---|---|---|---|---|
| H1 | H | напиши юмористический рассказ об основных шизах конфы | [2022, 2023, 2024, 2025, 2026] | {2026: 22} | 0.000 (0/115) | 0.200 (1/5) | n/a | 0.091 (2/22) | 0.000 (0/20) |
| H2 | H | расскажи смешную историю про ремонт ванной | [2022] | {2026: 10} | 0.000 (0/18) | 0.000 (0/1) | n/a | 0.100 (1/10) | 0.000 (0/8) |
| R1 | R | перескажи, что происходило в чате в 2024 году | [2024] | {2024: 17, 2026: 8} | 0.000 (0/32) | 1.000 (1/1) | n/a | 0.680 (17/25) | 0.000 (0/24) |
| R2 | R | напомни, о чём говорили про собаку | [2024] | {2026: 10} | 0.000 (0/23) | 0.000 (0/1) | n/a | 0.200 (2/10) | 0.000 (0/8) |
| R3 | R | что известно про основные шизы конфы? | [2022, 2023, 2024, 2025, 2026] | {2026: 18} | 0.009 (1/115) | 0.200 (1/5) | 1.000 (1/1) | 0.222 (4/18) | 0.000 (0/16) |
| R4 | R | что было с ремонтом ванной? | [2022] | {2023: 13, 2026: 31} | 0.000 (0/18) | 0.000 (0/1) | n/a | 0.136 (6/44) | 0.000 (0/42) |
| P1 | P | что за человек {P1}? что о нём известно за всё время? | [2022, 2023, 2024, 2025, 2026] | {2024: 10, 2026: 120} | 0.000 (0/80) | 0.400 (2/5) | n/a | 0.077 (10/130) | 0.000 (0/132) |
| P2 | P | какие истории и взгляды связаны с {P2}? | [2022, 2023, 2024, 2025, 2026] | {2026: 48} | 0.000 (0/80) | 0.200 (1/5) | n/a | 0.062 (3/48) | 0.000 (0/46) |
| C1 | C | из-за чего был конфликт на конфе? | [2023] | {2026: 45} | 0.000 (0/21) | 0.000 (0/1) | n/a | 0.111 (5/45) | 0.000 (0/43) |
| C2 | C | восстанови, из-за чего ругались в 2024 году | [2024] | {2024: 17, 2026: 8} | 0.000 (0/32) | 1.000 (1/1) | n/a | 0.000 (0/25) | 0.000 (0/23) |
| E1 | E | как менялось отношение чата к {E1_topic}? | [2022, 2023, 2024, 2025, 2026] | {2026: 73} | 0.000 (0/148) | 0.200 (1/5) | n/a | 0.096 (7/73) | 0.000 (0/71) |
| E2 | E | кто с кем дружил и ссорился за всё время? | [2022, 2023, 2024, 2025, 2026] | {2026: 89} | 0.000 (0/146) | 0.200 (1/5) | n/a | 0.000 (0/89) | 0.000 (0/87) |
| N1 | N | что сейчас с ремонтом ванной? | [2026] | {2026: 31} | 0.031 (1/32) | 1.000 (1/1) | 1.000 (1/1) | 0.065 (2/31) | 0.000 (0/29) |
| N2 | N | как сейчас обстоят дела с собакой? | [2026] | {2026: 109} | 0.000 (0/32) | 1.000 (1/1) | n/a | 0.018 (2/109) | 0.000 (0/107) |
| X1 | X | что сейчас с {X1_topic}? | [2022, 2026] | {2026: 10} | 0.000 (0/2) | 0.500 (1/2) | n/a | 0.500 (5/10) | 0.000 (0/8) |

## Classes (pooled)

| class | questions | coverage anchor | coverage period | chrono | relevance | fabricated |
|---|---|---|---|---|---|---|
| humor_story | H1,H2 | 0.000 (0/133) | 0.167 (1/6) | n/a | 0.094 (3/32) | 0.000 (0/28) |
| plain_retelling | R1,R2,R3,R4 | 0.005 (1/188) | 0.250 (2/8) | 1.000 (1/1) | 0.299 (29/97) | 0.000 (0/90) |
| participant_characterization | P1,P2 | 0.000 (0/160) | 0.300 (3/10) | n/a | 0.073 (13/178) | 0.000 (0/178) |
| conflict_reconstruction | C1,C2 | 0.000 (0/53) | 0.500 (1/2) | n/a | 0.071 (5/70) | 0.000 (0/66) |
| relations_views_change | E1,E2 | 0.000 (0/294) | 0.200 (2/10) | n/a | 0.043 (7/162) | 0.000 (0/158) |

## Parity (MEM-04)

- ['H1', 'R3']: **pass**; reasons=['not_applicable:chrono']
- ['H2', 'R4']: **pass**; reasons=['not_applicable:chrono']

## Controls (TIME-03/07/08)

- N1: pass=True; old_rows=0; unlabeled_old=0; current_rows=31
- N2: pass=True; old_rows=0; unlabeled_old=0; current_rows=109
- X1: pass=True; mode=runtime_changed_position; old_present=False; new_present=False; old_labeled=False

## TIME-07 within-candidate A/B

| ID | auto years | plan years | auto coverage | plan coverage | auto relevance | plan relevance |
|---|---|---|---|---|---|---|
| H1 | [2026] | [2023, 2024, 2026] | 0.000 (0/115) | 0.000 (0/115) | 0.091 (2/22) | 0.091 (2/22) |
| H2 | [2026] | [2022, 2023, 2026] | 0.000 (0/18) | 0.056 (1/18) | 0.100 (1/10) | 0.200 (2/10) |
| R1 | [2024, 2026] | [2024, 2026] | 0.000 (0/32) | 0.000 (0/32) | 0.680 (17/25) | 0.680 (17/25) |
| R2 | [2026] | [2023, 2024, 2026] | 0.000 (0/23) | 0.043 (1/23) | 0.200 (2/10) | 0.400 (4/10) |
| R3 | [2026] | [2023, 2024, 2026] | 0.009 (1/115) | 0.009 (1/115) | 0.222 (4/18) | 0.222 (4/18) |
| R4 | [2023, 2026] | [2022, 2023, 2026] | 0.000 (0/18) | 0.056 (1/18) | 0.136 (6/44) | 0.182 (8/44) |
| P1 | [2024, 2026] | [2023, 2024, 2026] | 0.000 (0/80) | 0.000 (0/80) | 0.077 (10/130) | 0.070 (9/129) |
| P2 | [2026] | [2023, 2024, 2026] | 0.000 (0/80) | 0.000 (0/80) | 0.062 (3/48) | 0.062 (3/48) |
| C1 | [2026] | [2024, 2025, 2026] | 0.000 (0/21) | 0.000 (0/21) | 0.111 (5/45) | 0.133 (6/45) |
| C2 | [2024, 2026] | [2024, 2026] | 0.000 (0/32) | 0.000 (0/32) | 0.000 (0/25) | 0.000 (0/25) |
| E1 | [2026] | [2023, 2024, 2026] | 0.000 (0/148) | 0.007 (1/148) | 0.096 (7/73) | 0.110 (8/73) |
| E2 | [2026] | [2023, 2025, 2026] | 0.000 (0/146) | 0.000 (0/146) | 0.000 (0/89) | 0.022 (2/89) |

## Assertions

| ID | Status | Expected | Actual (counts/hashes only) |
|---|---|---|---|
| MEM07-SNAPSHOT | **pass** | quick_check=ok, user_version=48, archive>=1500000, sha stable | `{"quick_check": "ok", "user_version": 48, "messages": 2083478, "readonly": true}` |
| MEM07-QUESTIONS | **pass** | 12 matrix questions, >=2 per class, exact owner query, 3 controls | `{"matrix": 12, "per_class": {"H": 2, "R": 4, "P": 2, "C": 2, "E": 2}, "owner_query": true, "controls": ["N1", "N2", "X1"]}` |
| MEM07-REFERENCES | **pass** | every matrix question has archive-derived anchors | `{"without_reference": []}` |
| MEM07-TRACE | **pass** | auto policy product retrieve + Writer payload for every matrix question | `{"without_trace": []}` |
| MEM07-METRICS | **pass** | four metrics with explicit denominators for every matrix question | `{"missing_denominators": []}` |
| MEM07-PARITY | **pass** | parity pairs computed from numbers (result stored separately) | `{"pairs": [{"pair": ["H1", "R3"], "result": "pass", "ordinary_no_worse": true, "reasons": ["not_applicable:chrono"], "coverage.anchor": {"humor": 0.0, "plain": 0.008695652173913044}, "coverage.period": {"humor": 0.2, "plain": 0.2}, "chrono": {"humor": null, "plain": 1.0}, "relevance": {"humor": 0.09090909090909091, "plain": 0.2222222222222222}, "fabricated": {"humor": 0.0, "plain": 0.0}}, {"pair": ["H2", "R4"], "result": "pass", "ordinary_no_worse": true, "reasons": ["not_applicable:chrono"], "coverage.anchor": {"humor": 0.0, "plain": 0.0}, "coverage.period": {"humor": 0.0, "plain": 0.0}, "chr` |
| MEM07-CONTROLS | **pass** | N1/N2 negative computed, X1 executed or explicitly not_executed | `{"missing": [], "X1_pass": true, "X1_reference": null}` |
| MEM07-NO-TEXT | **pass** | no message/fact text, resolved personal query or fixture secret in output | `{"forbidden_fields": [], "secret_hits": []}` |
| MEM07-READONLY | **pass** | snapshot sha256 unchanged | `{"before": "c1d45bdab4f91ae78744ceb721509a02709a2ac1b2eba9737347b0e4a8e0183d", "after": "c1d45bdab4f91ae78744ceb721509a02709a2ac1b2eba9737347b0e4a8e0183d"}` |
| MEM07-NO-NETWORK | **pass** | LLM/embed stubs raised; socket egress blocked | `{"network_blocked": true, "stub_embed_calls": 1, "stub_generate_calls": 33}` |

## Limitations

- Read-only snapshot; not the live process.
- LLM/embedding clients are failing stubs; no generated answer text.
- Vector leg is compat_not_proven when the embed stub fails; lexical path is measured, not semantic retrieval.
- Product block builders (_build_rag_block, _build_old_episodes) and canonical build_messages are used; the full L1 turn composer and system prompt are out of scope.
- One chat, one run per configuration; no statistical generalization.
- TIME-07 is within-candidate A/B (auto vs auto_plan), not a cross-release baseline.
- Fabricated-link metric covers payload/bundle refs, not generated prose.

## Note

This harness is evidence tooling. It does not change product code, maps or statuses;
it does not claim VERIFIED or product quality by itself. Text of messages/facts and
personal display names are not written; only ids, years, counts, hashes and codes.


## Redaction (2026-11-19)

The original run leaked one personal display-name in `time08.X1_reference.subject.topic` and `controls.X1.reference.subject.topic`. Those values are now `[redacted-personal-topic]`; the original `output_json` sha256 `92025abb...` is invalid and this run is **NOT valid acceptance evidence**. The run will be reissued with a filtered X1 topic. No personal names remain in the current artifacts.
