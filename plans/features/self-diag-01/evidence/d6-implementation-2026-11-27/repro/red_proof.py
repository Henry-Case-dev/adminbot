"""RED proof: revert the key rule, show the discriminating test fails, restore.

Byte-safe: mutations replace exact bytes and the original bytes are restored,
so line endings and file hashes are unchanged after the probe.
"""
import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\self-diag-01-0ccfa8fbf52b-fbaf7c20")
PY = sys.executable


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(test: str) -> str:
    proc = subprocess.run(
        [PY, "-m", "pytest", test, "-q", "-p", "no:cacheprovider"],
        cwd=str(ROOT), capture_output=True, text=True, errors="replace",
        timeout=600)
    lines = [line for line in (proc.stdout or "").splitlines()
             if re.match(r"^\d+ (passed|failed)|^FAILED ", line)
             or " failed," in line or " passed," in line]
    return " | ".join(lines[-3:]) if lines else "(no summary)"


def mutate(path: Path, old: bytes, new: bytes, test: str, label: str) -> None:
    original = path.read_bytes()
    before = sha(path)
    assert old in original, f"{label}: anchor not found"
    try:
        path.write_bytes(original.replace(old, new, 1))
        print(f"{label}: mutated sha={sha(path)[:12]} -> {run(test)}")
    finally:
        path.write_bytes(original)
        after = sha(path)
        print(f"{label}: restored sha={after[:12]} "
              f"identical={after == before}")
        assert after == before


sam = ROOT / "services" / "self_diag_samples.py"
routes = ROOT / "web" / "api" / "routes.py"

mutate(
    sam,
    b"    if not _host_cpu_primed:\n"
    b"        _host_cpu_primed = True\n"
    b"        return None\n",
    b"    if not _host_cpu_primed:\n"
    b"        _host_cpu_primed = True\n"
    b"        return 0.0\n",
    "tests/test_self_diag_samples.py::test_first_tick_cpu_is_null_not_zero",
    "RED-A first CPU NULL -> 0.0 (T2)")

mutate(
    routes,
    b"        \"source\": \"self_diag_samples\",\n"
    b"        \"db_scope\": \"sqlite\",\n"
    b"    }\n"
    b"    queue_block = {",
    b"        \"source\": \"self_diag_samples\",\n"
    b"        \"db_scope\": \"sqlite\",\n"
    b"    }\n"
    b"    db_block[\"db_growth_bytes\"] = db_block[\"db_growth_bytes\"] or 0\n"
    b"    queue_block = {",
    "tests/test_self_diag_analytics_sources.py::"
    "test_negative_control_empty_sources_no_invented_numbers",
    "RED-B empty store -> invented 0 bytes (T7)")

print("restored routes sha=", sha(routes))
print("restored samples sha=", sha(sam))
