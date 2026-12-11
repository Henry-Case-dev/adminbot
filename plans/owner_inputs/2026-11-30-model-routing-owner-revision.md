# Owner instruction: mandatory independent revision of MODEL-ROUTING-UX-01

Source: owner message in chat, 2026-11-30. Applies to `MODEL-ROUTING-UX-01` and the first release of `EPIC-LIVING-PERSONALITY` revision 0.5.

## Reason

Agent model changes during development and observed visual defects on the test stand. Prior Builder/Reviewer statuses, reports and test results must not be trusted automatically. Source of truth: original `plans/current_task.md` §0 (revision 0.5), actual code and real product behavior.

## Required independent engineering revision (including uncommitted worktree changes)

- Verify completeness of every MODEL-ROUTING-UX-01 requirement without substituting simplified variants.
- Verify actual integration of the new routing into all relevant text-model call sites, not merely the presence of a new resolver, API and UI elements.
- Verify inheritance and the full fallback sequence: task-specific model → service model → its reserve → main → its reserve, as applicable to the specific task and the original specification.
- Verify independence of specialized multimodal connections.
- Verify preservation of existing settings, keys, connections and user prompts.
- Verify absence of new artificial limits, budgets, quotas, hardcodes, hidden restrictions and cost-saving mechanisms that degrade quality.
- Verify absence of duplicate configuration sources, dead settings, unused resolvers, parallel legacy mechanisms and stubs.

## UI

The current test stand already shows defects: category headings stacked without corresponding content, forms collected in a common bottom block, duplicate labels, potentially contradictory connection statuses.

- Re-check the entire "Модели и подключения" page, not only the two new cards.
- Implement full reconstruction per the original specification and modern UX/UI practice.
- Logically related settings must live inside their sections and cards.
- Main and service model editors must be inside the corresponding cards.
- Do not keep the old layout as an additional legacy interface.
- Provide clear display of inheritance, per-task overrides, reserve models and the actual route.
- Verify the "Только свои модели" filter.
- Eliminate visual defects, empty sections, duplicate labels, contradictory statuses and incorrect responsiveness.
- Preserve the existing admin visual style and all useful functionality.

## Engineering acceptance

- Verify real integration scenarios, settings save/load, model changes, inheritance, provider failures, fallback and actual model use by consumers.
- Do not substitute a check of working functionality with DOM-presence checks, mocks or isolated resolver tests.
- Fix found defects inside the current task. Do not move mandatory requirements to follow-up, backlog or future epics.
- Do not create a new epic, do not restart development, do not revert correctly implemented changes, do not inflate the planning process.

## Delivery

After fixing concrete engineering defects, complete the integration and production deployment required by the specification, then continue the queue without stopping. The owner is not a tester: do not move engineering acceptance to the owner, and do not turn long-term subjective quality assessment into a blocking DONE criterion.
