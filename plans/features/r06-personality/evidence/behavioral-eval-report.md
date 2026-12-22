# R06 rev2 · independent behavioural evaluation

Status: **blocked_no_product_llm**

- Design: 12 control IDs x 3 repetitions x A/B = 72 samples
- Samples are blinded (`blind_id`) and mixed deterministically.
- Blocker: No configured product LLM in container: ADMINBOT_SEMANTIC_ENV_FILE unset and no product base_url/api_key/model from settings/hot config.
- Model: {"configured": false}

No PASS is claimed without real configured model generations and
blinded review. Run with a configured product LLM / `ADMINBOT_SEMANTIC_ENV_FILE` to execute the same harness.
