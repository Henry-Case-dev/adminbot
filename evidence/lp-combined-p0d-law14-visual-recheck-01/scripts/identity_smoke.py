#!/usr/bin/env python3
"""Candidate identity/version/schema/prompt smoke for evidence packaging."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent
ROOT = EVIDENCE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import APP_VERSION  # noqa: E402
from services import database as dbmod  # noqa: E402
from services import prompt_registry as pr  # noqa: E402
from services import shop_store  # noqa: E402
from services.smartmodule_phrases import (  # noqa: E402
    CHAT_ERROR_PHRASES,
    CHAT_LLM_DOWN_PHRASES,
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    problems = pr.audit_unregistered_prompt_constants(ROOT)
    every = pr.audit_unregistered_prompt_constants(
        ROOT, blocks=[], allowlist={})
    after_allowlist = pr.audit_unregistered_prompt_constants(
        ROOT, blocks=[], allowlist=pr.PROMPT_AUDIT_ALLOWLIST)
    files = sum(len(list((ROOT / sub).glob("*.py")))
                for sub in pr._AUDIT_SCAN_MODULES)
    audit = {
        "files": files,
        "candidates": len(every),
        "after_allowlist": len(after_allowlist),
        "outside": len(problems),
    }
    seals = pr.seal_integrity()
    factory = pr.factory_set_fingerprint()
    declared = "2.58.352"
    assert APP_VERSION == declared, (APP_VERSION, declared)
    assert dbmod._SCHEMA_VERSION_INCIDENT_JOB_EVIDENCE == 65
    assert shop_store.SHOP_SCHEMA_VERSION == 56
    assert seals == {}
    assert factory == pr.FACTORY_SET_SHA256_12 == "1ade908a92cc"
    assert audit == {"files": 401, "candidates": 96,
                     "after_allowlist": 94, "outside": 0}, audit
    expected_pool = (
        "мои мозги расплавились от твоего бреда",
        "внутренняя ошибка базы, иди нахуй",
        "я подавился токенами, попробуй позже",
    )
    assert tuple(CHAT_ERROR_PHRASES) == expected_pool
    assert not (set(CHAT_ERROR_PHRASES) & set(CHAT_LLM_DOWN_PHRASES))

    lines = [
        f"APP_VERSION {APP_VERSION}",
        f"declared {declared}",
        "VERSION_CONTRACT_OK",
        f"migration_max {dbmod._SCHEMA_VERSION_INCIDENT_JOB_EVIDENCE}",
        f"incident_job_evidence {dbmod._SCHEMA_VERSION_INCIDENT_JOB_EVIDENCE}",
        f"shop_schema {shop_store.SHOP_SCHEMA_VERSION}",
        f"factory_set {factory}",
        f"factory_fingerprint {pr.FACTORY_SET_SHA256_12}",
        f"seal_integrity {json.dumps(seals)}",
        f"CHAT_ERROR_PHRASES {CHAT_ERROR_PHRASES!r}",
        f"CHAT_LLM_DOWN_PHRASES_COUNT {len(CHAT_LLM_DOWN_PHRASES)}",
        f"audit_files {audit['files']}",
        f"audit_candidates {audit['candidates']}",
        f"audit_after_allowlist {audit['after_allowlist']}",
        f"audit_outside {audit['outside']}",
        f"smartmodule_phrases_sha256 "
        f"{sha256(ROOT / 'services/smartmodule_phrases.py')}",
        "IMPORT_OK",
    ]
    print("\n".join(lines))
    (EVIDENCE / "checks" / "identity_smoke.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    payload = {
        "app_version": APP_VERSION,
        "declared_version": declared,
        "migration_max": dbmod._SCHEMA_VERSION_INCIDENT_JOB_EVIDENCE,
        "shop_schema": shop_store.SHOP_SCHEMA_VERSION,
        "factory_set_sha256_12": pr.FACTORY_SET_SHA256_12,
        "factory_fingerprint": factory,
        "seal_integrity": seals,
        "audit": audit,
        "authorial_pool": list(CHAT_ERROR_PHRASES),
        "neutral_pool": list(CHAT_LLM_DOWN_PHRASES),
        "smartmodule_phrases_sha256":
            sha256(ROOT / "services/smartmodule_phrases.py"),
    }
    (EVIDENCE / "json" / "identity_smoke.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
