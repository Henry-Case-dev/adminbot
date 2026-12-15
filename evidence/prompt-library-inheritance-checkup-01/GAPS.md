# Gaps and non-claims

- Real-model checkup run: not executed in this container because no provider
  credential/config is present (`.env` absent; relevant env presence map is
  empty). Product prompt resolution, tool execution and final-text pass-through
  are covered programmatically with synthetic test prompts and a deterministic
  provider boundary. Real provider/style quality is not claimed as live-tested.
- Production deployment / live Telegram / paid calls: not performed; this is
  a Builder handoff on an isolated branch.
- Independent Reviewer approval and workflow task status: not self-approved or
  changed by Builder.
- Baseline unrelated failures at base
  `a763df868eec9debe2c34aefe7c921d3be7d0616` are reproduced in
  `baseline-unrelated-failures.log`; they were not caused by this diff and are
  not silently hidden or used as regression evidence:
  - `tests/test_p0_checkup_core_contract.py::test_checkup_migration_is_idempotent_and_keeps_owner_custom`
  - `tests/test_checkup_contract.py::TestB1PromptTelemetry::test_hash_matches_final_system_and_default_source`
  - `tests/test_checkup_contract.py::TestB1PromptTelemetry::test_global_source_follows_resolver`
  - `tests/test_checkup_contract.py::TestB1PromptTelemetry::test_two_concurrent_chats_do_not_share_telemetry`
  - `tests/test_selfdiag_corrective_research.py::TestContinuationContext::test_continuation_full_handle_writer_answer_after_real_read`
