"""RED control for SD1-AC-21: remove 'token' from DENIED_ARGUMENT_KEYS (bytes)."""
import pathlib
import sys

tree = pathlib.Path(sys.argv[1])
target = tree / "services" / "runtime_probes.py"
raw = target.read_bytes()
pathlib.Path(str(target) + ".orig").write_bytes(raw)
needle = b'"url", "dsn", "token", "api_key", "env", "file", "filename",'
replacement = b'"url", "dsn", "api_key", "env", "file", "filename",'
if raw.count(needle) != 1:
    sys.exit("needle count %d" % raw.count(needle))
target.write_bytes(raw.replace(needle, replacement))
print("patched runtime_probes.py: 'token' removed from DENIED_ARGUMENT_KEYS")
