#!/usr/bin/env python3
"""R05B-SELECT provenance verification: current cumulative ParticleSelect patch
matches original->src, applies both ways exactly, esbuild rebuilds canvas-ui.js
byte-identically, and checks recorded SHA256SUMS."""
from __future__ import annotations
import hashlib, pathlib, shutil, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve()
EV = HERE.parents[1]
REPO = HERE.parents[5]
ORIG = REPO / 'web/static/neural/vendor/canvas-ui/original/ParticleSelectVanilla.ts'
SRC = REPO / 'web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts'
BUNDLE = REPO / 'web/static/neural/vendor/canvas-ui.js'
PATCH = EV / 'provenance' / 'canvas-ui-ParticleSelectVanilla.ts.r05b.patch'

def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()

def main():
    out = []
    ok = True
    def chk(name, cond, detail=''):
        nonlocal ok
        ok = ok and bool(cond)
        out.append(f'{name}: {"PASS" if cond else "FAIL"} {detail}'.rstrip())
    diff = subprocess.run(['diff', '-u', str(ORIG), str(SRC)],
                          capture_output=True, text=True).stdout
    body = ''.join('\n' if ln.rstrip('\n') == ' ' else ln
                   for ln in diff.splitlines(True))
    chk('patch_body_equals_trimmed_diff',
        body.splitlines()[2:] == PATCH.read_text().splitlines()[2:],
        'sha=' + sha(PATCH))
    chk('upstream_original_unchanged',
        sha(ORIG) == '20535090c8df9446308da64faac67fb5715c9a2cbfff0925f6d035021440e682',
        sha(ORIG))
    with tempfile.TemporaryDirectory(prefix='r05b-prov-') as td:
        td = pathlib.Path(td)
        rel = pathlib.Path('web/static/neural/vendor/canvas-ui/original/ParticleSelectVanilla.ts')
        for direction, base in (('fwd', ORIG), ('rev', SRC)):
            dest = td / direction / rel
            dest.parent.mkdir(parents=True)
            shutil.copy2(base, dest)
            cmd = ['patch', '-p0', '-s', '-i', str(PATCH)]
            if direction == 'rev':
                cmd.insert(2, '-R')
            r = subprocess.run(cmd, cwd=str(td / direction),
                               capture_output=True, text=True)
            want = SRC if direction == 'fwd' else ORIG
            chk('patch_' + direction + '_ok',
                r.returncode == 0 and dest.read_bytes() == want.read_bytes(),
                'rc=%d' % r.returncode)
        outb = td / 'canvas-ui.js'
        r = subprocess.run(['npx', '--no-install', 'esbuild',
                            'web/static/neural/vendor/canvas-ui/src/index.ts',
                            '--bundle', '--format=iife', '--legal-comments=none',
                            '--outfile=' + str(outb)], cwd=str(REPO),
                           capture_output=True, text=True)
        chk('bundle_build_ok', r.returncode == 0, r.stderr[:200])
        chk('bundle_byte_identical',
            r.returncode == 0 and outb.read_bytes() == BUNDLE.read_bytes(),
            'sha=' + sha(BUNDLE))
    sums = (EV / 'provenance' / 'SHA256SUMS.txt').read_text().strip().splitlines()
    for line in sums:
        if not line.strip() or line.startswith('#'):
            continue
        digest, relpath = line.split(None, 1)
        relpath = relpath.lstrip('*')
        fp = REPO / relpath
        chk('sum:' + relpath, fp.exists() and sha(fp) == digest)
    prov = (REPO / 'web/static/neural/vendor/canvas-ui/PROVENANCE.md').read_text()
    chk('provenance_doc_r05b',
        'R05B-SELECT provenance' in prov and
        str(sha(BUNDLE)) in prov and
        'ParticleSelectVanilla.ts.r05b.patch' in prov)
    src = SRC.read_text()
    for marker in ('side = config.side === "top" ? -1 : 1;',
                   'if (surfaceOnly && focusRect) {',
                   'if (wasHome[i] && !surfaceOnly) {',
                   'onOpenComplete?: (() => void) | null;',
                   'function notifyOpenComplete()',
                   'openCompletePending = false;',
                   'openStartT'):
        chk('src_marker:' + marker[:36], marker in src)
    out.append('PROVENANCE_R05B_OK ' + str(ok))
    print('\n'.join(out))
    sys.exit(0 if ok else 1)

if __name__ == '__main__':
    main()
