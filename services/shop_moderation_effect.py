"""Owner-scoped stop seam for a delivered standing moderation rule.

This is not a second executor or scheduler: it delegates to the one durable
``ShopVoteLifecycle`` (``shop_moderation_rules`` + vote/grant store) that
already applies the restriction. The panel and the structured service-cancel
path use the same object, exactly like ``shop_task_effect``/personality.
"""
from __future__ import annotations

from typing import Any


class ModerationEffect:
    def __init__(self, *, lifecycle) -> None:
        self._lifecycle = lifecycle

    async def session_live(self, order) -> bool:
        checker = getattr(self._lifecycle, "standing_rule_live", None)
        if not callable(checker):
            return False
        return bool(await checker(order_id=str(getattr(order, "order_id", ""))))

    async def cancel(self, order, *, actor_user_id: int | None = None,
                     actor_source: str = "shop_panel",
                     reason: str = "admin_stop") -> bool:
        stopper = getattr(self._lifecycle, "stop_standing_rule", None)
        if not callable(stopper):
            return False
        return bool(await stopper(
            order_id=str(getattr(order, "order_id", "")),
            actor_user_id=actor_user_id,
            actor_source=str(actor_source or "shop_panel"),
            reason=str(reason or "admin_stop")))


_DEFAULT: ModerationEffect | None = None


def build_moderation_effect(*, lifecycle) -> ModerationEffect:
    return ModerationEffect(lifecycle=lifecycle)


def set_default_effect(effect: ModerationEffect | None) -> None:
    global _DEFAULT
    _DEFAULT = effect


def default_effect() -> ModerationEffect | None:
    return _DEFAULT


__all__ = ["ModerationEffect", "build_moderation_effect", "default_effect",
           "set_default_effect"]
