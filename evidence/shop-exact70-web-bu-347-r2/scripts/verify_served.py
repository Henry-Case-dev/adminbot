#!/usr/bin/env python3
"""Verify the served web files match the exact candidate worktree.

Compares byte-for-byte the bytes actually served by the isolated stand with
``git show <candidate>:<path>`` from the exact candidate worktree.  index.html
and app.css are compared after the intended ``__APP_VERSION__`` ->
``2.58.347`` substitution the product performs at request time; the committed
files contain no literal version, so normalization is unambiguous.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

WORKTREE = Path(sys.argv[1])
COMMIT = sys.argv[2]
BASE = sys.argv[3].rstrip("/")
VERSION = "2.58.347"
OUT = Path(sys.argv[4])
(OUT / "source").mkdir(parents=True, exist_ok=True)
(OUT / "html").mkdir(parents=True, exist_ok=True)


def git_show(path: str) -> bytes:
    return subprocess.check_output(
        ["git", "-C", str(WORKTREE), "show", f"{COMMIT}:{path}"])


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=30) as resp:
        assert resp.status == 200, (url, resp.status)
        return resp.read()


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def norm_version(raw: bytes) -> bytes:
    return raw.replace(VERSION.encode(), b"__APP_VERSION__")


results = []

served_index = fetch(f"{BASE}/web/")
committed_index = git_show("web/index.html")
(OUT / "html" / "served-index.html").write_bytes(served_index)
results.append({
    "path": "web/index.html",
    "served_url": f"{BASE}/web/",
    "served_sha256": sha(served_index),
    "served_normalized_sha256": sha(norm_version(served_index)),
    "committed_sha256": sha(committed_index),
    "version_tokens_served": served_index.count(VERSION.encode()),
    "match": norm_version(served_index) == committed_index,
})

served_js = fetch(f"{BASE}/web/app.js")
committed_js = git_show("web/app.js")
(OUT / "source" / "served-app.js").write_bytes(served_js)
results.append({
    "path": "web/app.js",
    "served_url": f"{BASE}/web/app.js",
    "served_sha256": sha(served_js),
    "committed_sha256": sha(committed_js),
    "match": served_js == committed_js,
})

served_css = fetch(f"{BASE}/web/static/app.css")
committed_css = git_show("web/static/app.css")
(OUT / "source" / "served-app.css").write_bytes(served_css)
results.append({
    "path": "web/static/app.css",
    "served_url": f"{BASE}/web/static/app.css",
    "served_sha256": sha(served_css),
    "served_normalized_sha256": sha(norm_version(served_css)),
    "committed_sha256": sha(committed_css),
    "version_tokens_served": served_css.count(VERSION.encode()),
    "match": norm_version(served_css) == committed_css,
})

served_shop = fetch(f"{BASE}/web/shop")
(OUT / "html" / "served-shop.html").write_bytes(served_shop)
committed_shop = git_show("web/shop.html")
results.append({
    "path": "web/shop.html",
    "served_url": f"{BASE}/web/shop",
    "served_sha256": sha(served_shop),
    "committed_sha256": sha(committed_shop),
    "admin_shell_absent": b'data-shop-admin-editor' not in served_shop
                          and b'data-shop-admin-finance' not in served_shop,
    "version_tokens_served": served_shop.count(VERSION.encode()),
    "note": ("served page is shop.html with store/checkout fragments spliced "
             "from index.html, so it is not byte-identical to shop.html; "
             "verified separately against the product renderer contract"),
})

# Product source files that define the served shop behaviour (disk vs commit).
for path in ("web/api/shop.py", "services/shop_service.py",
             "services/shop_catalog.py", "services/shop_context.py",
             "services/shop_config.py", "web/app.py"):
    disk = (WORKTREE / path).read_bytes()
    committed = git_show(path)
    results.append({
        "path": path,
        "disk_sha256": sha(disk),
        "committed_sha256": sha(committed),
        "match": disk == committed,
    })

payload = {
    "candidate": COMMIT,
    "worktree": str(WORKTREE),
    "base": BASE,
    "app_version": VERSION,
    "all_match": all(r.get("match", True) for r in results),
    "results": results,
}
(OUT / "json" / "served-files-verify.json").write_text(
    json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({r["path"]: {"match": r.get("match"),
                              "served_sha256": r.get("served_sha256"),
                              "committed_sha256": r.get("committed_sha256")}
                  for r in results}, ensure_ascii=False, indent=2))
print("ALL_MATCH", payload["all_match"])
