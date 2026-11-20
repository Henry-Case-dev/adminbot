# HC-TIME slice B - targeted re-review r2 (HC-B-F1)

```json
{
  "schema": "p0-hc-time-review-v2",
  "task": "p0-history-coverage-temporal-egress-01",
  "slice": "HC-TIME",
  "candidate": "1fe684d369d753449cf1bdc974de6fdefdd1c8ca",
  "branch": "p0/hc-b",
  "base": "658661710add58b88dfcb7a18a43bd7ad15d5f89",
  "evidence_tip": "d8c8db4b50555fe2ffe8a19ce8e87e77b8ef4a64",
  "previous_product": "24f0f76672c4f5187700c19cdbf9492481e016f3",
  "previous_review": "evidence/time/review-b-r1.md",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "closed": ["HC-B-F1"],
  "commands": {
    "new": "python -m pytest tests/test_p0_hc_temporal.py -q => 35 passed",
    "isolation": "python -m pytest tests/test_history_isolation.py -q => 21 passed",
    "segment_addendum": "python -m pytest tests/test_history_segments.py::TestBoundaryContinuity::test_intra_page_cut_reply_keeps_connection -q => 1 passed",
    "focused": "focused core 666 passed + test_summary_memory 79 passed => 745 passed, 1 deselected",
    "mandatory": "24-file mandatory set => 386 passed, 1 warning",
    "next02_time03": "6-file TIME-03/NEXT-02 set => 157 passed",
    "thread_chain": "9-file Thread/reply chain set => 367 passed, 1 deselected (stale test_d_plain_reply_byte_parity)",
    "red_f1": "Thread/Branch class on 24f0f766 => 3 failed, 1 passed (artifact)",
    "payload_sha256": "025a063ce03e158027697866e3734b162d7d7efadd7d5f396072d0c92e8057da"
  },
  "test_oracle_decision": {
    "test": "tests/test_evol015_quote_pipeline.py::test_d_plain_reply_byte_parity",
    "candidate": "1 failed (actual Thread line has reply segment)",
    "base_a_tip": "1 passed (old line without reply segment)",
    "decision": "STALE PRE-B ORACLE, not a product regression; no-reply Thread bytes are unchanged and the new no-reply test passes; test-only update is required outside the authorized test_history_segments addendum."
  },
  "non_blocking": ["HC-B-NB1", "HC-B-NB2", "HC-B-NB3"],
  "proof_limitations": ["No production trace/read-only real archive or live Telegram/Writer run; payload proof is isolated synthetic SQLite through the real Writer boundary.", "No deploy or product edits by reviewer."]
}
```

## HC-B-F1 verification

- `ChainItem` now carries additive `edited_at`/`reply_to_author_id` at the end; old positional tuples remain valid. `collect_thread_chain` fills both from the already-selected `get_smart_message_by_tg_id` row; no new SQL/DDL.
- Raw `thread_chain.format_chain_line` passes `reply_to=_display_reply_ref(item)` and `edited_at`; Thread/Branch output now contains `ответ на tg:<parent> (uid N)` and `ред. ... UTC`; absent fields keep old bytes (dedicated test).
- Speech `render_speech_line` appends `(ред. ... UTC)` to the text and continues to express reply as `↳ Reply M...`; no raw `tg:`/`uid` in the speech block. `_context_row_line` speech leak is fixed by passing the projected reply label and appending edit to text.
- Final `_l2_write_answer` payload proof (sha256 `025a063c...`) actually contains `<Conversation_Thread>` and `<Conversation_Branch>` with reply/edit, plus Global/Tool/RAG/UTC evidence. This closes the r1 blocker.
- 3 F1 mutations in evidence (`f1-m1` drop Thread reply, `f1-m2` drop Thread edited_at, `f1-m3` payload Thread missing) each fail the targeted test; artifacts reviewed. Thread/reply suite is 367 passed with only the stale oracle deselected.

## test_history_segments addendum

- Test now uses the real post-B `120|121` cut and moves the second cross-cut reply to `121 -> 120`, preserving assert coverage: `complete=1`, both `continues_from=1` and `continues_from=2`, no deleted assertions. Single test passes independently. This is a conscious test-only update, not weakening.

## test_evol015 decision

- Candidate `test_d_plain_reply_byte_parity` fails because its expected line is built by `format_context_item(...)` without `reply_to`, while the fixture row has `reply_to_id=500/reply_to_author_id=2`; actual Thread line correctly adds `ответ на tg:500 (uid 2)`.
- Base A tip `65866171` passes the same test (old behavior, no reply segment). The new `test_thread_without_reply_edit_stays_byte_identical` passes, proving no-reply raw Thread bytes are unchanged.
- Therefore this is a stale pre-B test oracle, not a B product regression. It is outside the authorized `test_history_segments` addendum and remains a test-only update item, not a blocker for B.

## Remaining non-blocking

- **HC-B-NB1:** stale `test_evol015` oracle; conscious test-only update required (add reply/edit expectation or use a no-reply fixture); no product change.
- **HC-B-NB2:** `test_ur_c_clock::TestFallbackAdapterClock::test_generous_budget_keeps_block_intact_same_asof` is pre-existing on A tip; artifacts match.
- **HC-B-NB3:** `sent_at` is selected and storage-tested but the message Writer line still shows `timestamp`; if source date and event timestamp differ, only one label reaches the model. This is a documented/potential source-vs-event display limitation for ACCEPT, not a B blocker.
- Episode facade limitations remain honest: no event columns -> recorded/unknown; `valid_from/valid_to` default 0 and are not rendered as event time.

## C2 / ACCEPT remaining

- **C2:** call-site only in `_send_direct_answer`; reuse `telegram_markup.py`; no `/summary`, global parse_mode/send defaults; partial Rich failure without duplicates.
- **ACCEPT:** paired baseline/candidate on read-only real archive; History/Time/Channels/Telegram/free-speech batteries; final payload including Thread/Branch; TIME-03/NEXT-02; production SHA.

## Verdict

- `APPROVED_FOR_RELEASE_PREPARATION` for slice B. HC-B-F1 is closed; no new product regression. The only new test failure is the stale pre-B oracle, explicitly test-only and outside the authorized addendum.
