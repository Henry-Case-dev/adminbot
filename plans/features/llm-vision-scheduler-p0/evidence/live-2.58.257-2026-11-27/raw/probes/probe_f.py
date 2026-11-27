# -*- coding: utf-8 -*-
"""Probe F: effective decision toggles + L1 action space offered to the model."""
from __future__ import annotations

import asyncio
import json
import os
import sys

sys.path.insert(0, "/var/www/admin_bot")
os.chdir("/var/www/admin_bot")

import config.settings  # noqa: E402
from config.settings import settings  # noqa: E402

OUT: dict = {}


async def main(out_path):
    import probe_common as pc
    from services import hot_config as hot
    await pc.load_hot()
    pc._install_tap()
    OUT["flags_hot"] = {
        "chat_decision_ignore_trivial_enabled": str(hot.get(
            "flags.chat_decision_ignore_trivial_enabled", "<absent>")),
        "chat_decision_reactions_enabled": str(hot.get(
            "flags.chat_decision_reactions_enabled", "<absent>")),
        "chat_decision_image_reactions_enabled": str(hot.get(
            "flags.chat_decision_image_reactions_enabled", "<absent>")),
    }
    OUT["settings_defaults"] = {
        n: getattr(settings, n, "<absent>") for n in
        ("CHAT_DECISION_IGNORE_TRIVIAL_ENABLED",
         "CHAT_DECISION_REACTIONS_ENABLED",
         "CHAT_DECISION_IMAGE_REACTIONS_ENABLED")}
    llm = await pc.build_client()
    real = llm.generate_with_metadata
    cap: list = []

    async def tapped(*a, **kw):
        if kw.get("step") == "l1_planner" and not cap:
            msgs = a[0] if a else kw.get("messages") or []
            joined = "\n".join(str(m.get("content") if isinstance(m, dict)
                                   else m) for m in msgs)
            keep = []
            for ln in joined.splitlines():
                up = ln.upper()
                if ("ACTION" in up or "REACT" in up or "SILENT" in up) and \
                        len(ln.strip()) > 3:
                    keep.append(ln.strip()[:300])
            cap.append(keep[:12])
        return await real(*a, **kw)

    llm.generate_with_metadata = tapped
    turn = await pc.run_turn(llm, "F1_react_cue", "ну такое, бот",
                             reply_to_bot=False)
    OUT["turn"] = {"error": turn["error"],
                   "reply_sent": turn["reply_sent"],
                   "plan": turn["l1_plan_event"]}
    OUT["prompt_action_lines"] = cap
    json.dump(OUT, open(out_path, "w"), ensure_ascii=True, indent=1,
              default=str)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
    print("probe_f_done")
