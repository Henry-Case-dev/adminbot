# Checkup contour evidence

Scope: `prompts.checkup_system_prompt` at candidate
`539dca5aba913ccdf72159dd764bb9cc96d2ea99`.

## Code path verified

1. Saved prompt resolution:
   `services/checkup_service.py::_resolve_checkup_base_prompt` calls the
   existing `prompt_registry.resolve_chat_speech_ex(pg_key, default, chat_id)`
   — chat override → global → code default; no chat id keeps the previous
   global resolver.
2. Context build:
   `CheckupService.checkup` substitutes only `{max_symbols}` into the
   resolved prompt, adds the existing owner speech block when present, then
   appends `CHECKUP_DIAGNOSTIC_TOOLS_ADDENDUM` only when diagnostic tool
   schemas were supplied, preserving tool/context assembly and the existing
   server-side permission/sensitive-data filters in the tool/message path.
3. Diagnostic investigation:
   The existing `chat_with_tools` loop (`ensure_research_completion=True`)
   receives the same diagnostic schemas/router; source-read/runtime tools are
   untouched, so investigation depth and access to current code/metrics/
   incidents remain available.
4. Final message:
   The model's final answer text is returned as authored (after existing
   generic delivery cleanup/style-policy path); no new term dictionary,
   anglicism replacement, hardcoded joke or report postprocessor was added.
   The addendum now says: «Окончательное сообщение пиши по действующему
   системному промпту выше» and treats tool output as analysis material
   rather than outgoing text; the former forced «Форма отчёта» line was
   removed.

`CHECKUP_SYSTEM_PROMPT`, `PREV_CHECKUP_*` editions and migrations are
unchanged (see `candidate.diff`).

## Programmatic assertions

`tests/test_prompt_library_inheritance_01.py`:

- Chat A saved chat prompt is the exact prompt base at the top of the system
  message; Chat B without override resolves global; telemetry reports layer
  and `prompt_base_hash` of the saved bytes.
- After inheriting, Chat A resolves global immediately (no stale cached chat
  override); a subsequent global edit is visible to inheriting Chat A;
  restoring the saved local version returns the chat override while global
  remains at the newer revision.
- Tool-loop checkup (with `inspect_runtime`/`read_source_code` schemas and a
  router recording calls) invokes the model-selected tool, keeps the saved
  prompt/addendum/tool schemas, and returns the exact authorial final text;
  structured tool payload (`raw_field`/`DO_NOT_DUMP`) is not injected into
  the final message; telemetry reports `research_calls=1`,
  `research_status=complete`.

Related existing suites passed in `tests-focused-green.log`:
`test_checkup_service.py`, `test_checkup_prompts.py`,
`test_smart_p0_checkup.py`, `test_smart_corrective_prompt_delivery.py`,
`test_smart_exec_selfdiag.py`, `test_checkup_handlers.py`,
`test_diagnostic_policy.py`, `test_source_reader_diagnostic_egress.py`,
`test_smart_g_finalize_round1114.py`.

## Gap

No real model/provider credential is configured in this container/worktree
(`relevant_env_present_boolean: {}`; `.env` absent). Live generation with a
real provider was therefore not run here; deterministic provider-boundary
tests prove prompt application, tool access and absence of programmatic text
substitution. Live speech-quality evaluation remains for actual use by the
owner as stated in the directive.
