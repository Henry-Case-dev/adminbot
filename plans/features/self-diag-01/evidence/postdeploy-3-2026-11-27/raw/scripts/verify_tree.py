"""Full byte-integrity check of the extracted deployed tree vs the commit."""
import hashlib
import pathlib
import subprocess
import sys

REPO = r"C:\Code\Python\adminbot"
SHA = "9516c912554bb1062f62a63b6689f418c1cb5425"
TREE = pathlib.Path(sys.argv[1])


def git(*args, **kw):
    return subprocess.run(["git", "-C", REPO, *args], capture_output=True,
                          check=True, **kw).stdout


def blob_sha1(data):
    head = b"blob %d\0" % len(data)
    return hashlib.sha1(head + data).hexdigest()


raw = git("ls-tree", "-r", "-z", SHA).split(b"\0")
expected = {}
for row in raw:
    if not row:
        continue
    meta, path = row.split(b"\t", 1)
    mode, kind, sha = meta.split(b" ")
    if kind != b"blob":
        continue
    expected[path.decode("utf-8")] = sha.decode("ascii")

missing, mismatched, extra = [], [], []
seen = set()
for path in TREE.rglob("*"):
    if not path.is_file():
        continue
    rel = str(path.relative_to(TREE)).replace("\\", "/")
    seen.add(rel)
    if rel not in expected:
        extra.append(rel)
        continue
    if blob_sha1(path.read_bytes()) != expected[rel]:
        mismatched.append(rel)
for rel in expected:
    if rel not in seen:
        missing.append(rel)
print("files_expected", len(expected), "files_seen", len(seen))
print("missing", len(missing), missing[:5])
print("mismatched", len(mismatched), mismatched[:10])
print("extra", len(extra), extra[:5])
print("IDENTICAL" if not (missing or mismatched or extra) else "DIFFERS")
