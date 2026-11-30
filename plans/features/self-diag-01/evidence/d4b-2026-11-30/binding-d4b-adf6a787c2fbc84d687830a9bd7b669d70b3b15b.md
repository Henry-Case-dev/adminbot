# SELF-DIAG-01 · D4-B · credential-safe diagnostic source egress

**Candidate:** `adf6a787c2fbc84d687830a9bd7b669d70b3b15b`
**Parent / base:** `30ec9a024c5e80170ae6c2702481c82a9873aaa4` (deployed production 2.58.276)
**Slice:** D4-B (remaining D4 obligations; approved D4-A `8c035908` and D4-B `722ccfc5` modules are **not** redone)
**Status:** implementation + focused tests ready for **independent review**. Not VERIFIED, not deployed, D4 not closed.

## 1. Scope actually covered

The deployed-identity / pinned-SHA / source-correlation logic was already present and approved
(`resolve_self_repo_identity`, local-first routing, `_deployed_sha_hint`, `_self_repo_ref`,
`_maybe_switch_to_remote`, `_source_selection`, `_local_verification`). This slice closes the
**credential-safety** half of the remaining D4 obligations on the same diagnostic search path,
without a second fetch layer, second source reader, second evidence registry or second sanitizer.

| Row | Requirement (abridged) | This slice |
| --- | --- | --- |
| **SD1-D2-29** | Secret values excluded from caching, traces, debug requests, tool call arguments, retries, structured exception messages, source references, preview | **Extended** (subset 29a): tool call arguments, retries, structured exception messages, source references and stage traces of `SourceReader` |
| **SD1-D2-25** | Credential/config files never handed to the file reader at any scope | **Preserved + re-pinned by test** on the diagnostic search path (`path_is_denied` before read) |
| **SD1-D4-07** | Own code read from verified local copy / commit-pinned GitHub; honest `local_unverified` | **Preserved + re-pinned by test** (sanitizing does not change pinned identity) |
| **SD1-D4-12** | Additional data via existing GitHub/SafeFetcher methods; repository code never executed | **Unchanged** (no new fetch path, no import/exec of repo code) |
| **SD1-D4-13** | `read_source_code` returns no private config/secrets paths, backups, `.git` objects, full environment | **Preserved + re-pinned by test** |

Out of scope and untouched: `SD1-D4-09` (live commit-metadata attempt on VPS), `SD1-AC-03`/`SD1-AC-17`
(live/D4-C), `SD1-D2-29b` HTML/Markdown preview and caching channels (D6).

## 2. Design (one seam, existing components)

1. **Single sanitizer.** `_sanitize_diagnostic_text` delegates to the project's existing public
   form `services.evidence_bundle.sanitize_text` (thin wrapper over `services.log_ring.sanitize`,
   already used by `services/deploy_identity._scrub`). No second rule set; fail-closed
   (`"[redacted]"`) if the seam is unavailable.
2. **Entry choke point.** `SourceReader.run` masks `url`, `repo`, `query`, `context_query`, `ref`,
   `path`, `symbol`, `language` **before** provider calls, retry state, `progress_id`,
   `idempotency_key`, payload assembly and continuation-cursor encoding.
3. **Egress scrub.** `_sanitize_diagnostic_egress` rebuilds the outgoing payload and masks every
   string leaf (including nested `source_selection`, `provenance`, `continuation.next_arguments`,
   `matches[]`, `files[]`, `candidates[]`, `traceback`, `error_detail`).
   **Content boundary:** `snippet` and `line_text` are *source data*, not diagnostics, and stay
   verbatim — otherwise the V1.3 "snippet is an exact substring of the decoded text" invariant and
   the follow-up identifier extraction would break. Confidential *files* are refused earlier by
   `path_is_denied`, before any bytes are read.
4. **Exception messages.** `SourceFetchError.detail` keeps the closed machine tag verbatim for
   `_outcome_for_error` mapping; only the exception message and `to_payload()` are masked. A
   configured secret that is a substring of a tag therefore cannot silently change the outcome.
5. **Continuation cursors.** A content-search cursor is withheld
   (`cursor=""`, `remaining=true`, `reason="source_reference_redacted"`) when the resume path
   would have to be masked, instead of encoding a masked reference into an opaque token.
6. **Exact accounting.** `matches_payload` emits one entry per match. Masking no longer drops
   entries, so `match_count` and `ranked_materials` cannot drift from the `matches` list; a masked
   path only clears `verified`/`verified_url`/`source_id` for that entry.

## 3. Files

| File | Change | sha256 (candidate) |
| --- | --- | --- |
| `services/source_reader.py` | +132 / −7 | `0bebfd4befc49bddbbb4ad9cbd7bc5661b014eddf8116f11c13a003003dbd6cd` |
| `tests/test_source_reader_diagnostic_egress.py` | new, 337 lines | `fca2e6f4299a35a01e22c5703b3d4c9db4b73040693a230c67bed76233f35104` |

No other product file, test, settings, flag, schema or migration changed. `git diff --numstat`
for the candidate commit: `132 7 services/source_reader.py` + `337 0 tests/...` (new).

## 4. Verification (run inside this worktree)

### 4.1 Independent RED challenge (same tests, base implementation)

`services/source_reader.py` was replaced byte-exactly with `HEAD:services/source_reader.py`
(base `30ec9a024`), the new suite was run, then the candidate file was restored
(sha256 re-checked as `0bebfd4b…d6cd`).

| Suite | Base `30ec9a024` | Candidate `adf6a787c` |
| --- | --- | --- |
| `tests/test_source_reader_diagnostic_egress.py` | **6 failed, 2 passed** | **8 passed** |

The 6 RED tests are exactly the new behaviour (query/path/ref masking, masked match reference,
withheld cursor, exception detail). The 2 base-green tests are deliberate preserved-contract
guards: `test_content_search_never_returns_denied_credential_files` (D2-25/D4-13) and
`test_verified_local_read_keeps_pinned_identity_after_sanitizing` (D4-07) — they must stay green
on both sides, and they do.

### 4.2 Suites

| Run | Result |
| --- | --- |
| 6 source-reader / identity suites (`test_smart_e_local_first_source`, `test_smart_corrective_source_reader`, `test_deploy_identity_d4b`, `test_deploy_identity`, `test_evol_source_reader`, `test_smart_c1_source_reader_limits`) | **258 passed** |
| 14 directly affected suites (above + `test_smart_corrective_budget_policy`, `test_prompt_readback`, `test_selfdiag_corrective_research`, `test_smart_exec_selfdiag`, `test_smart_p0_checkup`, `test_smart_corrective_completion`, `test_smart_corrective_s7_reply`, `test_smart_exec_evidence`, `test_tool_router`, new egress suite) | **540 passed, 2 failed (pre-existing)** |
| 5 diagnostic suites + new egress suite (`test_deploy_identity_d4c`, `test_diagnostic_probes`, `test_evidence_bundle`, `test_self_diag_golden`, `test_caps_tool_results`) | **181 passed** |
| `python -m compileall services/source_reader.py tests/test_source_reader_diagnostic_egress.py` | exit 0 |
| `git diff --check` | exit 0 |

### 4.3 Pre-existing failures (not caused by this slice)

`tests/test_selfdiag_corrective_research.py` — 2 failures:
`TypeError: _l1_reply_block() got an unexpected keyword argument 'preserve'`
(`services/direct_chat_service.py:9157` vs a stale local stub in the test).
Reproduced identically with `HEAD:services/source_reader.py` restored on the same worktree:
**2 failed, 26 passed on both sides**. Unrelated to this slice; left untouched.

## 5. What this slice does NOT claim

- Not VERIFIED; no deploy, no SSH, no push, no live production check.
- D4 is not closed: `SD1-D4-09`, `SD1-AC-03`, `SD1-AC-17` remain live/D4-C; `SD1-D2-29b`
  (HTML/Markdown preview, caching) remains D6.
- Long-term "natural" behaviour of the diagnostic answers is not claimed; only the concrete
  credential-egress and identity contracts above are.
- Source content of allowed files is returned verbatim by design (see §2.3); the guarantee is
  that credential/config files are never read, and that diagnostic metadata never carries a
  configured secret value.

## 6. Cleanup

Temporary artefacts used for the RED challenge and the commit message live outside the repository
(`%TEMP%`) and are removed after this record is written; no temporary file was created inside the
repository or on production.
