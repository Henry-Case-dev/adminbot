# D1 independent reviewer verdict (2026-11-30)

## Verdict

**Approved** for exact product candidate `c92307c2e308ed610cbc2ccdc985a175d44e619c` against base `1defb4e05fc3ed5cd1566b46af4eac0abd73a814`.

This is a scoped D1 review, not VMQ epic closure and not deployment approval.

## Candidate and scope

- Candidate product delta: `services/direct_chat_service.py` and `tests/test_vmq_mem_slice_d.py` only.
- Runtime boundary: `DirectChatService._rag_append_profile_rows` reads both profile sources, filters self-referential origins, conditionally removes only `period_fill`, then calls `_rag_append_period_rows`; the selector/reservation implementation in `services/mca_retrieval_context.py` is unchanged.
- Contract checked: a profile containing only bot-origin material must not erase an already accepted period row; a profile with at least one admissible subject-bound row may replace only `period_fill` while preserving the base rows.

## Independent evidence

1. Source inspection of callers and helpers: both direct callers pass the L1-derived `allow_replace`; `provenance.is_self_referential_origin` is the shared predicate and covers `bot_self_reply` and `bot_direct_reply`; `_rag_append_period_rows` independently repeats the origin filter and id/budget guards.
2. Exact candidate focused run: `pytest tests/test_vmq_mem_slice_d.py -k "bot_origin_profile or admissible_profile or subject_material_replaces_generic" -q` -> **3 passed, 40 deselected**.
3. Exact candidate adjacent old-row run: `pytest tests/test_vmq_mem07_oldrow_reservation.py tests/test_vmq_oldrow_person_delivery.py -q` -> **30 passed**.
4. Independent counterexample probe (in-memory `DatabaseService`, no network/LLM): `bot_self_reply` -> base rows plus accepted id `5567`, no bot row; mixed `bot_self_reply` + `chat_history` -> base rows plus one admissible profile row, accepted period row replaced; `chat_history` -> same admissible replacement. This covers the untested `bot_self_reply` boundary and mixed-origin differential.
5. Broader corrected set -> **304 passed, 4 failed**. The failures match the recorded base failures: one legacy `select_period_rows` quota assertion (`4 <= 2`) and three `fake_build` helpers rejecting existing `author_uid`; no changed D1 path is involved. The initially attempted filename `tests/test_vmq_mem_time09.py` does not exist; the actual file is `tests/test_vmq_time09_turn_coverage.py`.
6. Exact source hashes at evidence tip `b34cd21d184f28a0442eee21904eb9f8d4f69c11`: `services/direct_chat_service.py` SHA256 `389AAE2DE05F7721C7086A436AE1F9EC72A1667E24172BE4C3B40933F0CEFCA8`; `tests/test_vmq_mem_slice_d.py` SHA256 `B42048BB560C12EC47CCCF9E27D0EC8113CA5690CFC9015FD162EBCA4F173440`.

## Findings and gaps

No unresolved in-scope correctness, integration, security, or QA finding.

The broader failures are pre-existing and non-blocking for D1 only because the candidate delta does not touch their callers/assertions and the failures are reproduced on the base in the supplied evidence. The candidate has no production identity containing D1: deployment is **not verified**; no live production, chat, provider, API, SSH, or owner QA was performed.
