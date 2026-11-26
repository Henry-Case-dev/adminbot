import json
import os
import sys

sys.path.insert(0, os.environ["PROBE_REPO"])
os.chdir(os.environ["PROBE_REPO"])
from services import param_catalog as pc  # noqa: E402

out_path = sys.argv[1]
specs = list(pc.REGISTRY.values())
hidden = sorted(s.pg_key for s in specs
                if getattr(s, "hidden", False) and s.category is not None)
two = ["limits.chat_context_fill_ratio",
       "limits.chat_current_question_max_chars"]
by_pg = {s.pg_key: s for s in specs if getattr(s, "pg_key", None)}
out = {
    "repo": os.environ["PROBE_REPO"],
    "registry_keys": len(pc.REGISTRY),
    "hidden_in_ui_categories": len(hidden),
    "hidden_keys": hidden,
    "ur21_keys": {},
}
for key in two:
    spec = by_pg.get(key)
    out["ur21_keys"][key] = {
        "internal_key": next((k for k, s in pc.REGISTRY.items() if s is spec), None),
        "in_registry": spec is not None,
        "hidden": bool(getattr(spec, "hidden", False)),
        "in_config_items": not bool(getattr(spec, "hidden", False)),
        "in_params_meta": not bool(getattr(spec, "hidden", False)),
        "category": getattr(spec, "category", None),
        "effective_meta": pc.effective_meta(key),
    }
with open(out_path, "w", encoding="utf-8") as fh:
    json.dump(out, fh, ensure_ascii=False, indent=1)
print("wrote", out_path, "hidden:", len(hidden))
