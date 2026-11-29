# Independent review r3 — Memory_Originals F1-R2 corrective

**Verdict: APPROVED_FOR_RELEASE_PREPARATION**

**Exact candidate:** `9b2abcf323ab3eafffda7c34d79a9e7eb2feaddc`  
**Base:** `07eb6302d`  
**Prior review:** `fd90c5d29` (`NEEDS_FIXES`, only F1-R2)  
**Scope:** closure of F1-R2 plus preservation of F1/F2/F3/F4. No deployment claim.

## Independent checks

- Candidate tip is exact and `07eb6302d` is an ancestor (`git merge-base --is-ancestor`: exit 0). The worktree was clean before this review.
- Product diff against the base is confined to the intended `services/direct_chat_service.py`, `services/direct_context_composer.py`, and `tests/test_vmq_mem_originals_writer_delivery.py`. Remaining changes are under the declared evidence directory. No queue files were changed.
- `review-r1.md` and `review-r2.md` are unchanged from their prior commits. The review file created by this assignment was absent before this review.
- The corrected key policy is implemented and independently inspected: `tg:<tg_message_id>` has priority, then `msg:<smart_messages.id>`, and rows/fragments without either stable identity are excluded from the blocked-key set, so filtering fails open instead of using text+timestamp as identity.

## F1-R2 closure

The new contract file collects **10 tests** and passes independently: `10 passed`, exit 0. It includes targeted cases for:

- Telegram ID priority even when text and timestamp match;
- local `smart_messages.id` fallback when Telegram ID is absent;
- two distinct local IDs with identical normalized text and timestamp remaining distinct;
- no stable identity resulting in fail-open behavior rather than suppression;
- production-shaped overlap and partial coverage without episode stubs;
- plan-scope re-materialization and single-copy block counts.

This directly closes the r2 finding: the former `("text", normalized_text, timestamp)` fallback no longer merges distinct no-ID messages. The test suite's 10 collected tests and its current source assertions were read, not accepted from evidence prose alone.

## Preserved F1/F2/F3/F4 behavior

- Real-path tests retain one rendering of covered speech across `<Old_Episode>` and `<Memory_Originals>`, while uncovered author speech remains deliverable through originals.
- The targeted contract suite verifies one `<RAG_Memory>` and one `<Memory_Originals>` where originals are present, and the full-coverage case has no unnecessary originals block.
- Plan-scope execution remains covered and keeps one copy of each verbatim message.
- Originals remain a tier-3 allocator fragment and can be evicted under budget pressure; no floor was introduced. This is a documented limitation, not a new release blocker for this corrective.

## Regression and parity evidence

- Focused 17-file set: **389 passed**, exit 0. The run emitted `WARNING: closed 11 leaked aiosqlite connection(s)`. This is reported as a test-resource limitation; it did not change the exit status or produce a candidate-only functional failure.
- Dedup-disabled mutation M3: **7 failed, 3 passed**, exit 1. The negative control remains RED.
- Parity harness: exit 0. Recorded hashes remain unchanged:
  - composer OFF: `056ef5467134f6223254130887f3454e75b73b2ba42e8d490b095eff22a0966e`;
  - composer ON without originals: `c1f3c73fb3567bdd41098c5f7eefc1f055aec715e41c67adcedfa9041a408d76`;
  - composer ON with full episode coverage: `ef879e5548ff87ec1e2a8d1e360ecca8231eb0c45f1c12affe365239c269db`.
- Broad recorded base/fix sets have identical failed node sets: `9 failed, 145 passed` for fallback/soul1 and `3 failed, 184 passed` for memory scope. These are baseline failures, not candidate-only failures.
- SHA256 manifest verification: **23/23 entries match**, exit 0.

## Remaining limitations

- No deployment, production health, effective configuration, or live Writer/LLM call was performed or claimed.
- Tests use synthetic/temp SQLite data; no real user text was retained.
- The focused suite's 11 leaked aiosqlite connection warning should be cleaned up in test infrastructure, but it is not attributable to this corrective based on the matching baseline/regression evidence and is not a blocker for this scoped review.
- Long-term allocator behavior under arbitrary production budget pressure remains bounded by the existing tier policy; this review does not claim originals are permanently retained.

The reviewed candidate is therefore approved for release preparation only. Deployment and post-deployment verification remain outside this review.