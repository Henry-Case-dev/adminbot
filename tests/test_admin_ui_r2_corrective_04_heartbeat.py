"""R04-02 (ADMIN-UI-R2-CORRECTIVE-04) heartbeat regression.

Runs the executable Node contract for the ascii.rest heartbeat adaptation:
layout geometry (wide/compact, full measured width, divider, unified "CPU %"
group, one empty row + max heart + bottom margin), 0/7/10/44/51/88/99/100/
missing across 3 passes, heart pulse synced to the generator R peak, state
distinction, exact CPU/tooltip semantics and font/CSS contracts.
"""
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_js_unit_r04_02_heartbeat_geometry_semantics():
    node = shutil.which("node")
    if not node:
        pytest.skip("node недоступен — JS-unit пропущен")
    script = os.path.join(ROOT, "tests", "js",
                          "admin_ui_r2_corrective_04_heartbeat_test.js")
    assert os.path.exists(script)
    res = subprocess.run(
        [node, script], capture_output=True, text=True, timeout=120, cwd=ROOT)
    assert res.returncode == 0, (
        "R04-02 JS regression failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
        % (res.stdout, res.stderr))
    assert "ADMIN-UI-R2-CORRECTIVE-04-HEARTBEAT-OK" in res.stdout
