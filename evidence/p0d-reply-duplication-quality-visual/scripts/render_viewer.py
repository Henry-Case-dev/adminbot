#!/usr/bin/env python3
"""Render recorded virtual-sim runs through the existing read-only viewer HTML."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.virtual_sim_viewer.model import load_view  # noqa: E402
from tools.virtual_sim_viewer.render import render_run  # noqa: E402

EVIDENCE = Path(__file__).resolve().parents[1]
RUNS_ROOT = EVIDENCE / "raw" / "virtual-telegram-sim"
RENDER_DIR = EVIDENCE / "render"


def main() -> int:
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(
        (EVIDENCE / "json" / "run_manifest.json").read_text(encoding="utf-8"))
    rendered = []
    for key in ("main", "technical"):
        run_id = manifest["results"][key]["run_id"]
        model = load_view(run_id, root=RUNS_ROOT)
        page = render_run(model, "http://127.0.0.1:8760")
        out = RENDER_DIR / f"{key}-{run_id}.html"
        out.write_text(page, encoding="utf-8")
        rendered.append({
            "key": key,
            "run_id": run_id,
            "html": str(out.relative_to(EVIDENCE)),
            "bytes": len(page.encode("utf-8")),
            "has_simulation_badge": "СИМУЛЯЦИЯ · не реальный Telegram" in page,
            "has_virtual_banner": "Это виртуальный чат" in page,
            "has_check_rows": 'class="check ok"' in page,
        })
    print(json.dumps(rendered, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
