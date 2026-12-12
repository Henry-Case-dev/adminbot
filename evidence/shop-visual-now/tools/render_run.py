"""Render one genuine virtual-sim run through the existing viewer renderer.

Usage: ``python evidence/shop-visual-now/tools/render_run.py <run_id> <out.html>``
"""
from __future__ import annotations

import sys
from pathlib import Path

from tools.virtual_sim_viewer.model import load_view
from tools.virtual_sim_viewer.render import render_run

ROOT = Path("/scratch/evidence/virtual-telegram-sim")


def main() -> int:
    run_id = sys.argv[1]
    out = Path(sys.argv[2])
    model = load_view(run_id, root=ROOT)
    page = render_run(model, "http://127.0.0.1:8760")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
