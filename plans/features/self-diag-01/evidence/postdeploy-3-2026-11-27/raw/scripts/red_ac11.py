"""RED control for SD1-AC-11 / D6-12 on the deployed bytes (byte-exact patch).

Removes (a) the global prompt-text guard in GET /api/config and (b) the typed
uptime source in GET /api/status/self-diagnosis, runs the contract test, then
expects exactly the three contract assertions to fail.
"""
import pathlib
import sys

tree = pathlib.Path(sys.argv[1])
target = tree / "web" / "api" / "routes.py"
raw = target.read_bytes()
pathlib.Path(str(target) + ".orig").write_bytes(raw)

guard = (b"            if (global_access is not None\n"
         b"                    and prompt_text.guarded_key(key)\n"
         b"                    and not global_access.visible(key)):\n"
         b"                continue\n")
typed = b"        started_dt = _status.started_at_dt()"
if raw.count(guard) != 1 or raw.count(typed) != 1:
    sys.exit("needles not found exactly once: %d %d"
             % (raw.count(guard), raw.count(typed)))
patched = raw.replace(guard, b"").replace(typed, b"        started_dt = None")
target.write_bytes(patched)
print("patched routes.py: %d -> %d bytes" % (len(raw), len(patched)))
