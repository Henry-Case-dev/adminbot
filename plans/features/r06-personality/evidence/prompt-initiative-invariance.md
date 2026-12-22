# R06 rev2 · prompt and initiative invariance

Base: `08a7af46d6b45f15c4cd11cda49784a2917b62df`

## Speech / style / genre / factory prompt files

| File | Base SHA256 | Candidate SHA256 | Unchanged |
|---|---|---|---|
| `services/chat_prompts.py` | `fee558c6436092d7` | `fee558c6436092d7` | yes |
| `services/checkup_prompts.py` | `445364c4a6a07c37` | `445364c4a6a07c37` | yes |
| `services/dream_prompts.py` | `42dc9d7938c538bc` | `42dc9d7938c538bc` | yes |
| `services/factcheck_prompts.py` | `4cd1e893d8c5fed8` | `4cd1e893d8c5fed8` | yes |
| `services/lore_prompts.py` | `843a8cf5f3be67f2` | `843a8cf5f3be67f2` | yes |
| `services/mca_expression.py` | `8322fa7a97893d0a` | `8322fa7a97893d0a` | yes |
| `services/nostalgia_prompts.py` | `06ea4705e13d42f2` | `06ea4705e13d42f2` | yes |
| `services/prompt_registry.py` | `3986a8a4b33103bb` | `3986a8a4b33103bb` | yes |
| `services/prompt_style_blocks.py` | `62e083690f42bcbf` | `62e083690f42bcbf` | yes |
| `services/summary_prompts.py` | `2b3ad419d2b5c232` | `2b3ad419d2b5c232` | yes |
| `services/youtube_prompts.py` | `288da5f05788bea8` | `288da5f05788bea8` | yes |

All prompt files unchanged: **True**

Modified code modules constant diff: `{"services/free_tasks.py": {"CANCEL_ALREADY_TEXT": {"changed": false, "added": false, "removed": true, "base_sha256": "9cac407c68c7a9528430a08330bca70773958b726dcd4bbca1cda03fda30ac8e", "candidate_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"}, "CANCEL_COMPLETED_TEXT": {"changed": false, "added": false, "removed": true, "base_sha256": "7a2d3e398c60ba81f5dbd01cf46b745806f9ab49a360586a65ff6b9b8e023dfe", "candidate_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"}, "CANCEL_DONE_TEXT": {"changed": false, "added": false, "removed": true, "base_sha256": "8052d355fbf7466a7a66ae9c312cf7f6bab9f5f131660e3fd72730da0185451e", "candidate_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"}, "CANCEL_FAILED_TEXT": {"changed": false, "added": false, "removed": true, "base_sha256": "621ac83a556d62941ba3397eb752278852960b05cac2bddd7db42c5dcd5e5631", "candidate_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"}, "CANCEL_INACTIVE_TEXT": {"changed": false, "added": false, "removed": true, "base_sha256": "bf2e3e0b0128b3050bbeb6950bb99565ed62d3432ee23d036e12046dc404dd31", "candidate_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"}, "CANCEL_NONE_TEXT": {"changed": false, "added": false, "removed": true, "base_sha256": "bdc9c3e54343b57a2cabd4a84cca6b063412db6fafb54d173d66ae9ed6c30e42", "candidate_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"}, "CANCEL_TARGET_MISSING_TEXT": {"changed": false, "added": false, "removed": true, "base_sha256": "55a374ba853fb39e5492facbfc9a0ced6c66f82dae17b43ec48d25886bf99e5f", "candidate_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"}}}`

Speech/style/genre prompt text changes: **0** (only functional service/transmission integration code changed).

## Initiative decision/control invariance

Unchanged files: ['services/initiative_observer.py', 'services/mca_intents.py', 'services/direct_l1.py', 'services/publication_coordination.py']
Changed files: []

- `plan_initiative_decision` identical: **True**
- `handle_initiative` identical: **False**
```diff
+        if not correlation_id:
+            correlation_id = f'initiative:{uuid.uuid4().hex}'
-                prepared_text, style_outcome = await _style_initiative_text(str(prepared_text or ''), chat_id, l1_plan)
+                prepared_text, style_outcome = await _style_initiative_text(str(prepared_text or ''), chat_id, l1_plan, run_id=correlation_id)
```
