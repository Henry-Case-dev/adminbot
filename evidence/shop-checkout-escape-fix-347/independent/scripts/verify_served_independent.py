#!/usr/bin/env python3
"""Independent served-file/product-diff verification for the Escape fix.

  * served /web/app.js is byte-for-byte candidate 0b9a2004 (== fix ec74be9)
    and differs from base e190000b;
  * served index.html / app.css match the candidate after the intended
    __APP_VERSION__ substitution;
  * web/index.html, web/shop.html, web/static/app.css, web/app.py are
    unchanged between base e190000b and candidate 0b9a2004;
  * product diff e190000b..ec74be9 is only web/app.js + tests;
  * evidence-only commit 0b9a2004 has no product delta vs ec74be9.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

WORKTREE = Path(sys.argv[1]).resolve()
CANDIDATE = sys.argv[2]
FIX = sys.argv[3]
BASE = sys.argv[4]
BASE_URL = sys.argv[5].rstrip('/')
OUT = Path(sys.argv[6])
VERSION = '2.58.347'
(OUT / 'served-verify').mkdir(parents=True, exist_ok=True)
S = OUT / 'served-verify'


def git(*args: str) -> str:
    return subprocess.check_output(
        ['git', '-C', str(WORKTREE), *args], text=True)


def git_bytes(path: str, commit: str) -> bytes:
    return subprocess.check_output(
        ['git', '-C', str(WORKTREE), 'show', f'{commit}:{path}'])


def fetch(path: str) -> bytes:
    with urllib.request.urlopen(BASE_URL + path, timeout=30) as r:
        assert r.status == 200, (path, r.status)
        return r.read()


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def norm(raw: bytes) -> bytes:
    return raw.replace(VERSION.encode(), b'__APP_VERSION__')


results = []

served_js = fetch('/web/app.js')
(S / 'served-app.js').write_bytes(served_js)
cand_js = git_bytes('web/app.js', CANDIDATE)
fix_js = git_bytes('web/app.js', FIX)
base_js = git_bytes('web/app.js', BASE)
results.append({
    'path': 'web/app.js',
    'served_sha256': sha(served_js),
    'candidate_sha256': sha(cand_js),
    'fix_sha256': sha(fix_js),
    'base_sha256': sha(base_js),
    'served_equals_candidate': served_js == cand_js,
    'candidate_equals_fix': cand_js == fix_js,
    'served_differs_from_base': served_js != base_js,
})

served_index = fetch('/web/')
(S / 'served-index.html').write_bytes(served_index)
cand_index = git_bytes('web/index.html', CANDIDATE)
base_index = git_bytes('web/index.html', BASE)
results.append({
    'path': 'web/index.html',
    'served_sha256': sha(served_index),
    'served_normalized_sha256': sha(norm(served_index)),
    'candidate_sha256': sha(cand_index),
    'base_sha256': sha(base_index),
    'served_equals_candidate': norm(served_index) == cand_index,
    'candidate_equals_base': cand_index == base_index,
    'version_tokens_served': served_index.count(VERSION.encode()),
})

served_css = fetch('/web/static/app.css')
(S / 'served-app.css').write_bytes(served_css)
cand_css = git_bytes('web/static/app.css', CANDIDATE)
base_css = git_bytes('web/static/app.css', BASE)
results.append({
    'path': 'web/static/app.css',
    'served_sha256': sha(served_css),
    'served_normalized_sha256': sha(norm(served_css)),
    'candidate_sha256': sha(cand_css),
    'base_sha256': sha(base_css),
    'served_equals_candidate': norm(served_css) == cand_css,
    'candidate_equals_base': cand_css == base_css,
})

served_shop = fetch('/web/shop')
(S / 'served-shop.html').write_bytes(served_shop)
cand_shop = git_bytes('web/shop.html', CANDIDATE)
base_shop = git_bytes('web/shop.html', BASE)
results.append({
    'path': 'web/shop.html',
    'served_sha256': sha(served_shop),
    'candidate_sha256': sha(cand_shop),
    'base_sha256': sha(base_shop),
    'candidate_equals_base': cand_shop == base_shop,
    'served_admin_shell_absent': (
        b'data-shop-admin-editor' not in served_shop
        and b'data-shop-admin-finance' not in served_shop),
    'note': ('served page is shop.html with store/checkout fragments '
             'spliced from index.html; contract checked, not byte-equal'),
})

# Contract files that must not change.
for path in ('web/index.html', 'web/shop.html', 'web/static/app.css',
             'web/app.py'):
    results.append({
        'path': path,
        'candidate_equals_base': git_bytes(path, CANDIDATE) == git_bytes(path, BASE),
    })

# Product diff base..fix: exactly web/app.js + the two tests.
diff_names = git('diff', '--name-status', BASE, FIX).strip().splitlines()
(S / 'product-diff-name-status.txt').write_text(
    '\n'.join(diff_names) + '\n', encoding='utf-8')
(S / 'product-diff-web-app.patch').write_text(
    git('diff', BASE, FIX, '--', 'web/app.js'), encoding='utf-8')
results.append({
    'path': 'product diff base..fix',
    'name_status': diff_names,
    'only_expected_files': sorted(diff_names) == sorted([
        'A\ttests/js/shop_checkout_escape_test.js',
        'M\ttests/test_webapp_js_unit.py',
        'M\tweb/app.js',
    ]),
})

# Candidate evidence commits add no product delta over the fix.
cand_equals_fix = git('diff', '--name-only', FIX, CANDIDATE,
                      '--', 'web', 'services', 'config', 'tests').strip()
results.append({
    'path': 'candidate vs fix product tree',
    'changed_product_files': [p for p in cand_equals_fix.splitlines() if p],
    'empty': cand_equals_fix == '',
})

payload = {
    'candidate': CANDIDATE,
    'candidate_tree': git('rev-parse', f'{CANDIDATE}^{{tree}}').strip(),
    'fix': FIX,
    'fix_tree': git('rev-parse', f'{FIX}^{{tree}}').strip(),
    'base': BASE,
    'base_tree': git('rev-parse', f'{BASE}^{{tree}}').strip(),
    'version': VERSION,
    'results': results,
    'all_ok': all(
        r.get('served_equals_candidate', True)
        and r.get('candidate_equals_fix', True)
        and r.get('candidate_equals_base', True)
        and r.get('only_expected_files', True)
        and r.get('empty', True)
        and r.get('served_admin_shell_absent', True)
        for r in results),
}
(S / 'served-files-verify.json').write_text(
    json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(payload, ensure_ascii=False, indent=2))
print('ALL_OK', payload['all_ok'])
