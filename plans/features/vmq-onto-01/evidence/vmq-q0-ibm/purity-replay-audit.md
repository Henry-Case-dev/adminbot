# Q-06 IBM direct field — purity and deterministic replay audit (local)

- **Task:** `vmq-onto-01` continuation on production 2.58.384
- **Mode:** controlled local production handlers + scripted IBM runtime boundary
  (`tests/test_vmq_q05_q06_ibm_pool.py`, `probe_ibm_pool.py`); temporary SQLite,
  no network, no real IBM credentials/QPU job, no paid calls.
- **External hardware live:** **NOT_VERIFIED** (Q-04/QM-08 remain
  `blocked_external`; this evidence does not claim real QPU acceptance).
- **Machine-readable probe output:**
  `plans/features/vmq-onto-01/evidence/continuation-2.58.384/probe-ibm-pool.json`
  (Q-05 claims/race/restart/rollback/late recovery in
  `plans/features/vmq-onto-01/evidence/vmq-q0-ibm/pool-race-restart.json`).

## Code-path audit (`services/mca_random_source.py`)

Static AST scan in the probe (`q06_static_audit`):

- `imports_random: true` (module also contains the explicit local PRNG
  fallback required by the provider chain);
- `imports_numpy_random: false` — no `numpy.random`;
- `imports_secrets: false` — no `secrets` source;
- `random.Random` call locations are limited to:
  - `_prng_index_draw` and `_prng_probability_draw` — explicit local PRNG
    fallback when no allowed provider has stock;
  - `CoreDreamRandomSource.pick` — its explicit `pseudorandom` branch only
    (quantum branch maps pre-reserved values via deterministic rejection
    sampling, no PRNG);
  - `null_thresholds` — separate Q-07 null-calibration Monte Carlo simulation,
    not a draw/selection path and not called by IBM direct draw;
- `unexpected_random_Random_calls: []`.

IBM direct path (`IbmQuantumRuntimeClient` fetch/resume,
`_batch_from_result`, `_debias_bitstrings`, `_pack_values`,
`_ibm_deposit_batch`, `RandomStore.insert_batch`, `_claim_ibm_range`,
`reserve_draw`/`reserve_chunk`, `_quantum_index_draw`,
`_quantum_probability_draw`, `build_dream_source`) uses no `random.Random`,
`numpy.random`, `secrets`, seed expansion, XOR with PRNG, or pseudorandom
shuffle. Values are deterministic 16-bit chunks of ordered von Neumann
debiased measurement bits; each claim records its exact full bit range and
provenance (`job_id`, `backend`, `measured_at`), and the replay below
reconstructs the chosen value/index from stored pool bits and claim range.

## Behavioral purity + replay evidence

Probe scenario `q06_ibm_direct_no_prng_replay`:

- `mrs.random.Random` monkeypatched to raise during real
  `RandomSourceService.draw_index` against a real IBM pool batch:
  - `purity_ok: true`, `error: null`;
  - first draw: `value: 4`, `index: 4`, `attempts: 2`,
    `source_kind: quantum_direct`, `source_impl: ibm-quantum`,
    `provider_id: ibm_quantum`, `job_id: IBM-PROBE-PURE-1`,
    bit range `16..32` (first range `0..16` held value 65535 which rejection
    sampling honestly rejected in the same draw);
  - second draw: `value: 9`, `index: 4`,
    `source_kind: quantum_direct`, bit range `32..48`;
- replay from stored `mca_ibm_bit_pool.bits_json` + claim ranges:
  - range `0..16` → `65535`, `index_for_n5: null` (rejected);
  - range `16..32` → `4`, `index_for_n5: 4` (matches first draw);
  - range `32..48` → `9`, `index_for_n5: 4` (matches second draw);
  - `replay_matches_first_value: true`; status reports
    `source_kind: quantum_direct`.

Probe scenario `q06_prng_fallback_separate_source_kind`:

- fresh DB with no provider stock, explicit PRNG fallback enabled:
  - `source: pseudorandom`, `provider: python-random`,
    `source_kind: prng_fallback`, `source_impl: python-random-mt19937`,
    `provider_id: null`, `entropy_class: null`;
  - `distinct_from_quantum_direct: true`,
    `status_source_kind: prng_fallback`.

`CoreDreamRandomSource` on the IBM pool (`q06_dream_ibm_pick_uses_no_prng`,
`test_q05_dream_chunk_claims_full_contiguous_range`) also runs with
`random.Random` raising and reports `source_kind: quantum_direct` with
`source_impl: ibm-quantum`.

## Conclusion

The effective IBM direct path has one source kind (`quantum_direct`), does not
mix PRNG or other providers, and is deterministically replayable from durable
stored bits and claim ranges. PRNG fallback is explicitly separate
(`prng_fallback`) and never mislabelled as quantum. This local evidence moves
Q-06 to **REVIEW** only; real IBM provider/hardware acceptance remains pending
and cannot be closed on this probe.
