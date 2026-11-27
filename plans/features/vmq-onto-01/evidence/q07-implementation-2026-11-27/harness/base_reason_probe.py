import re
import subprocess
import sys

sys.path.insert(0, r"C:\Code\Python\adminbot")
from services import mca_events  # noqa: E402

base = subprocess.run(
    ["git", "-C", r"C:\Code\Python\adminbot", "show",
     "aa4e9098a:services/mca_random_source.py"],
    capture_output=True, text=True, encoding="utf-8").stdout
lits = set(re.findall(r'reason_code="([a-z_]+)"', base))
print("base literals missing from REASON_CODES:",
      sorted(lits - set(mca_events.REASON_CODES)))
anu = set(re.findall(r'AnuError\("([a-z_]+)"', base))
print("base AnuError literals missing:", sorted(anu - set(mca_events.REASON_CODES)))
