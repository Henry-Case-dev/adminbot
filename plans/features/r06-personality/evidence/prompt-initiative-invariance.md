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

Modified code modules constant diff: `{}`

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
