# R06 rev2 · independent behavioural evaluation

Status: **blocked_no_product_llm**

- Design: 12 control IDs x 3 repetitions x A/B = 72 samples
- Generation routes: real Direct Dispatcher, initiative handle_initiative+sender, nostalgia scheduled tick, factcheck Dispatcher handler/renderer, summary Dispatcher handler+generator, checkup Dispatcher handler+report sender; real product prompts and delivered user-visible output.
- Samples are blinded (`blind_id`) and mixed deterministically.
- Threshold: at least 5 of 6 blinded role identifications correct per control ID.
- Long answers are also judged with the first sentence omitted.
- Independent blinded A/B pair review is recorded per control ID (3 randomized pairs per ID).
- Blocker: No configured product LLM in container: ADMINBOT_SEMANTIC_ENV_FILE unset and no product base_url/api_key/model from settings/hot config.
- Model: {"configured": false}

No PASS is claimed without real configured model generations and
blinded review. Run with a configured product LLM / `ADMINBOT_SEMANTIC_ENV_FILE` to execute the same harness.
