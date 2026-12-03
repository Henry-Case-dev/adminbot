# LP-ARCH A P3.5 — real-L1 delivery-shape evidence (04.12.2026)

- Candidate canon: `DIRECT_L1_PLANNER_SYSTEM_PROMPT` sha12 `6e4dab7eb3b5` (`l1-planner-delivery-shape`).
- Provider/model: `nano-gpt` / `deepseek/deepseek-v4.1-flash`; temperature 0.2, max_tokens 800.
- Context: direct_l1.build_l1_context(query, current_question, capabilities=(web_search, image_generation)); system=DIRECT_L1_PLANNER_SYSTEM_PROMPT.
- Raw JSON with full row values: `delivery-shape-p35-2026-12-04.json`.
- Method: one real completion per case with the active L1 canon; the response was parsed by the production `parse_l1_plan`/`normalize_l1_plan` path. No mock, no canned JSON. No secret is stored here.

| case | request | raw delivery_shape | raw reply_to_part | delivery_hint | expected multi |
| --- | --- | --- | --- | --- | --- |
| separate_request | Пришли три факта о Нептуне. Каждый факт отдельным сообщением. | `multi` | `first` | `plain` | True |
| negation | Не присылай отдельными сообщениями, собери всё в один связный ответ. | `single` | `first` | `plain` | False |
| list | Дай список из пяти пунктов, что проверить перед деплоем. | `single` | `first` | `plain` | False |
| media | Сгенерируй картинку заката над морем и пришли её. | `single` | `first` | `media` | False |
| novel_multi | Разложи три факта о Нептуне на отдельные реплики, по одной мысли в каждой — хочу читать по кусочку. | `multi` | `first` | `plain` | True |
| paced_multi | Пришли три факта о Нептуне двумя отдельными сообщениями с паузой, чтобы я успел прочитать. | `multi` | `first` | `plain` | True |
| explicit_single | Объясни в одном сообщении, почему небо голубое. | `single` | `first` | `plain` | False |
| ordinary | Расскажи про Нептун. | `single` | `first` | `plain` | False |
| outage | <planner unavailable / invalid JSON / fallback> | `None` | `None` | `None` | False |

## Result

- Separate-message request, novel per-thought wording, and a paced two-message request all returned `delivery_shape="multi"` with `reply_to_part="first"`.
- Negation, a plain list, a media request, an explicit one-message request and an ordinary question all returned `single`; the media case also returned `delivery_hint="media"`.
- No under-emission observed on the representative multi phrasings; the lexical fallback removal does not lose the feature on this set.
- Outage/invalid-fallback is code-level (no planner value): `plan_delivery_is_multi(None) == False`, so exactly one message by the documented fail-closed default.

## Note on the first pass

Two isolated requests used the pronoun «это» without an antecedent and the planner correctly returned `needs_clarification=true`/`single` instead of guessing. They were re-run with self-contained requests; that is a context artefact, not under-emission. The re-run values are the table above.
