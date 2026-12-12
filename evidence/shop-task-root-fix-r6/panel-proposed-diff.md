# Proposed confirm-time reachability check — `services/shop_panel.py` (NOT applied)

`services/shop_panel.py` is owned by the active visual author
(`ses_d958b2953ffeKimuZfVCCmsoSx`). This is the exact small diff needed so the
**confirmation** step rejects a plan whose promised run count no longer fits
between now and its own `until` — the user then recompiles/re-confirms the
changed terms instead of paying for a schedule that will silently deliver
fewer runs (R4-F3 delayed confirmation).

The deterministic materialization-time guarantee is already implemented in
`services/shop_task_effect.py` (re-anchor a derived deadline / fail honestly on
an explicit one). This panel diff is the earlier, pre-payment UX boundary and
is optional for correctness, but it avoids charging a plan that can only be
reconciled or refunded later.

## Diff

```diff
--- a/services/shop_panel.py
+++ b/services/shop_panel.py
@@ -50,7 +50,7 @@
-from services.shop_task_plan import TaskPlanUnavailable
+from services.shop_task_plan import TaskPlanUnavailable, count_scheduled_runs

@@ -638,6 +638,10 @@ def task_plan_is_current(plan, *, now: int | None = None) -> bool:
     """A cached plan is reusable only while its absolute bounds are future.

     The preview can live for a while (panel TTL) while a one-off ``at`` or an
     ``until``/``expires_at`` bound can already have passed.  Such a plan must
     be recompiled at confirmation, not frozen as a stale schedule.
+
+    A periodic plan must also still fit its accepted run count between ``now``
+    and its own ``until``; a delayed confirmation that no longer can is stale
+    and must be recompiled/re-confirmed, never materialized short.
     """
     if not isinstance(plan, Mapping):
         return False
     trigger = plan.get("trigger")
     if not isinstance(trigger, Mapping):
         return False
     moment = int(now if now is not None
                  else datetime.now(timezone.utc).timestamp())
     if str(trigger.get("kind") or "") == "at":
         at = _plan_int(trigger.get("at"))
         return at is not None and at > moment
     until = _plan_int(trigger.get("until")) or _plan_int(plan.get("expires_at"))
-    return until is None or until > moment
+    if until is None:
+        return True
+    if until <= moment:
+        return False
+    # R4-F3 confirm-time reachability: the accepted run count must still fit
+    # between now and the plan's own until. Only interval/calendar plans carry
+    # a grid; an event plan is bounded by max_runs and its expiry, not a grid.
+    if str(trigger.get("kind") or "") in ("interval", "calendar"):
+        limits = plan.get("limits") if isinstance(plan.get("limits"), Mapping) else {}
+        max_runs = limits.get("max_runs")
+        if max_runs:
+            starts = _plan_int(plan.get("starts_at"))
+            if count_scheduled_runs(
+                    trigger, starts_at=starts, now=moment, until=until,
+                    max_runs=max_runs) < int(max_runs):
+                return False
+    return True
```

## Why this is safe

- `count_scheduled_runs` is the same bounded formal counter used by the planner
  and the effect preview (≤ `max_runs` grid steps, no 31.5M loop).
- It only *rejects* a stale cached plan at confirmation; the existing handler
  already recompiles/re-previews when `task_plan_is_current` is false
  (`handlers/shop_panel.py:3836,3879,6044`), so no handler write is needed.
- Event plans are excluded: their volume is `max_runs`/expiry, not a grid.
- An explicit earlier `until` is still "current" while it is future; the
  runtime stops honestly at the user's bound (the existing accepted contract).

## Coordination

Apply only after the visual author freezes `shop_panel.py`, by the coordinator
or that author. No other file changes are required for this boundary.
