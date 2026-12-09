"""Local read-only viewer for the virtual Telegram simulation run log.

The package is intentionally small and dependency-free: it reads the durable
run directories written by ``tests/support/virtual_telegram_log.py`` and turns
them into a local browser view.  It never imports the bot, its handlers, an
LLM or a network client, so browsing history cannot re-run a scenario.

Launch it with ``python -m tools.virtual_sim_viewer serve``.
"""
from .model import (  # noqa: F401
    build_model,
    load_view,
    scenario_title,
    available_run_ids,
)
from .announce import announce_finish, announce_start, run_url

__all__ = [
    "build_model",
    "load_view",
    "scenario_title",
    "available_run_ids",
    "run_url",
    "announce_start",
    "announce_finish",
]
