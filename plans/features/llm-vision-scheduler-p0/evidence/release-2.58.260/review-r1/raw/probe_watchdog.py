import asyncio, logging, os, sys, threading, time
sys.path.insert(0, r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\release-2-58-260-5285b86a1bee-6d4b924e")
from services import loop_lag_watchdog as llw

# 1) env parsing matrix
cases = {"0":"off", "abc":"default", "-1":"default", "nan":"default", "inf":"default", "": "default", "0.25":"0.25"}
for raw, expect in cases.items():
    os.environ[llw.ENV_WARN_S] = raw
    w = llw.LoopLagWatchdog.from_env()
    print(f"env[{raw!r}] -> threshold={w.threshold_s} enabled={w.enabled}")
os.environ.pop(llw.ENV_WARN_S, None)

# 2) start_from_env with 0 must not create a thread
os.environ[llw.ENV_WARN_S] = "0"
before = threading.active_count()
r = llw.start_from_env()
print("start_from_env(0) ->", r, "threads delta:", threading.active_count()-before)
os.environ.pop(llw.ENV_WARN_S, None)

# 3) fail-open outside loop
w = llw.LoopLagWatchdog(threshold_s=0.3, tick_s=0.05)
print("start() outside loop ->", w.start())

class Collector(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []
    def emit(self, rec):
        self.records.append(rec)

async def main():
    log = logging.getLogger("probe.llw")
    log.setLevel(logging.DEBUG)
    log.propagate = False
    h = Collector(); log.addHandler(h)
    w = llw.LoopLagWatchdog(threshold_s=0.25, min_interval_s=1.0, tick_s=0.02, logger_=log)
    print("start in loop ->", w.start())
    await asyncio.sleep(0.1)
    # block the loop from *this* coroutine; the watcher thread must catch it
    def blocker():  # marker frame name
        time.sleep(1.0)
    blocker()
    await asyncio.sleep(0.4)
    n1 = len(h.records)
    # second block inside min_interval -> suppressed, no second record
    blocker(); await asyncio.sleep(0.4)
    n2 = len(h.records)
    w.stop()
    threads = [t.name for t in threading.enumerate()]
    print("records after block1:", n1, "after block2 (antiflood):", n2, "triggers:", w.triggers, "suppressed:", w.suppressed)
    if h.records:
        msg = h.records[0].getMessage()
        print("has snapshot_begin/end:", "snapshot_begin" in msg and "snapshot_end" in msg)
        print("contains blocking frame 'blocker':", "blocker" in msg)
        print("level:", logging.getLevelName(h.records[0].levelno), "lag_ms:", getattr(h.records[0],"loop_lag_ms",None))
    await asyncio.sleep(0.1)
    print("watchdog threads after stop:", [t for t in threading.enumerate() if "loop-lag" in t.name])
asyncio.run(main())
