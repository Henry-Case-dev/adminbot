# R06 rev2 · independent behavioural evaluation

Status: **blocked_no_product_llm**

- Design: 12 control IDs x 3 repetitions x A/B = 72 samples
- Generation routes: real Direct Dispatcher, initiative handle_initiative+sender, nostalgia scheduled tick, factcheck Dispatcher handler/renderer, summary Dispatcher handler+generator, checkup Dispatcher handler+report sender; real product prompts and delivered user-visible output.
- Samples are blinded (`blind_id`) and mixed deterministically.
- Threshold: at least 5 of 6 blinded role identifications correct per control ID.
- Collects delivered parts of one reply in order (including edits/rich representation) using structured delivery provenance/kinds from the producer/sender boundary (factcheck/checkup segments; deterministic status/verdict/notice/source parts excluded whole even with appended role prose). Untagged raw strings are authorial except exact full product templates, renderer source blocks, structural quotes/blockquotes/links and machine-envelope fields (underscore/hyphen field names, numeric/machine values). Ordinary authorial prose including multi-sentence status/notice/verdict-word sentences and near-match headings is preserved verbatim for judge input.
- Long answers expose start/middle/end and a separate judgement with the first sentence omitted; the 5-of-6 long threshold is part of overall `passed`; empty continuation/missing evaluation/duplicate pair/judge error never counts as an independent pass.
- Shared product-model judge fallback is diagnostic only, never an independent PASS; a separate configured judge is required for PASS.
- Independent blinded A/B pair review is recorded per control ID (3 randomized pairs per ID, unique).
- Blocker: No configured product LLM in container: ADMINBOT_SEMANTIC_ENV_FILE unset and no product base_url/api_key/model from settings/hot config.
- Model: {"configured": false}

No PASS is claimed without real configured model generations and
blinded review. Run with a configured product LLM / `ADMINBOT_SEMANTIC_ENV_FILE` to execute the same harness.
