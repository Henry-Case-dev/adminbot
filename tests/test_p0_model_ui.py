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


def test_model_picker_template_and_component_registered():
    index = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert 'id="model-picker-tpl"' in index
    assert "app.component('model-picker'" in js
    assert "template: '#model-picker-tpl'" in js
    assert "data-model-picker-search" in index
    assert "data-model-picker-option" in index
    assert "/api/llm/models" in js
    assert "data-model-connection-model-picker" in index
    assert "data-model-task-model-picker" in index
    # Список грузится только по явному нажатию (не на mounted/open формы).
    assert "if (!this.loaded) this.loadModels();" in js
