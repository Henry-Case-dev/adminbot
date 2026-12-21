"""R05-ROUTE: candidate effective-slots snapshot on sanitized production config.

Reads the sanitized production config captured read-only from PG/env
(production-effective-config-sanitized.json). Secret values are replaced by
boolean presence markers; no token/header/secret is read or printed.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
from types import SimpleNamespace

from services import provider_routing as routing
from services import model_slots

HERE = Path(__file__).resolve().parent
RAW = HERE.parent / "raw"


def main():
    prod = json.loads((RAW / "production-effective-config-sanitized.json").read_text())
    pg = prod["pg"]
    env = prod["env_effective"]
    # Sanitized presence placeholders for configured credentials (values are
    # never included in the snapshot output).
    values = {
        "models.llm_base_url": pg["models.llm_base_url"],
        "models.llm_model_name": pg["models.llm_model_name"],
        "keys.llm_api_key": "sanitized-present",
        "models.llm_fallback_base_url": pg["models.llm_fallback_base_url"],
        "models.llm_fallback_model": pg["models.llm_fallback_model"],
        "keys.llm_fallback_api_key": "sanitized-present",
        "models.service_primary_base_url": pg["models.service_primary_base_url"],
        "models.service_primary_model_name": pg["models.service_primary_model_name"],
        "keys.service_primary_api_key": "sanitized-present",
        "models.embedding_base_url": pg["models.embedding_base_url"],
        "models.embedding_model_name": pg["models.embedding_model_name"],
        "keys.embedding_api_key": "sanitized-present",
        "models.embedding_fallback_base_url": pg["models.embedding_fallback_base_url"],
        "models.embedding_fallback1_base_url": pg["models.embedding_fallback1_base_url"],
        "models.embedding_fallback2_base_url": pg["models.embedding_fallback2_base_url"],
        "keys.embedding_fallback_api_key": "sanitized-present",
    }
    settings_obj = SimpleNamespace(**env)
    hot_get = lambda key, default=None: values.get(key, default)
    snapshot = routing.collect_effective_slots(hot_get=hot_get,
                                               settings_obj=settings_obj)
    profiles = model_slots.resolve_text_profiles(hot_get=hot_get,
                                                 settings_obj=settings_obj)
    chain = lambda items: [{"name": p.name, "model": p.model,
                            "base_url": p.base_url, "purpose": p.purpose,
                            "role": p.role, "slot": p.slot}
                           for p in items]
    out = {
        "source": "sanitized read-only production effective config + candidate resolution",
        "secret_handling": "credential values replaced with sanitized-present; snapshot exposes only booleans",
        "effective_slots": snapshot,
        "answers_chain": chain(profiles["answers"]),
        "service_chain": chain(profiles["service"]),
        "capability_denial_apinet_reserve": routing.chat_capability_denial(
            "https://apinet.cloud/v1", hot_get=hot_get,
            settings_obj=settings_obj, model="deepseek-v4.1-flash",
            purpose="chat", slot="answers.reserve", role="answers"),
        "verdict": "PASS_EXPLICIT_RESERVE_ALLOWED" if (
            routing.chat_capability_denial(
                "https://apinet.cloud/v1", hot_get=hot_get,
                settings_obj=settings_obj, model="deepseek-v4.1-flash",
                purpose="chat", slot="answers.reserve", role="answers") is None
            and any(s["slot"] == "answers.reserve" and s["enabled"]
                    for s in snapshot["slots"])) else "FAIL",
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["verdict"].startswith("PASS") else 1


if __name__ == "__main__":
    sys.exit(main())
