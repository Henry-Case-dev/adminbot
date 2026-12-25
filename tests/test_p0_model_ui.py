"""P0 25.12.2026 — JS-контракт единого поля ключа и runtime-статуса."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run_js(script: str, marker: str) -> None:
    proc = subprocess.run(
        ["node", str(ROOT / "tests" / "js" / script)],
        cwd=str(ROOT), capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, (proc.stdout + "\n" + proc.stderr)[-4000:]
    assert marker in proc.stdout


def test_p0_model_keys_ui_contract():
    _run_js("p0_model_keys_ui_test.js", "P0-UI-OK")
