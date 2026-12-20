#!/usr/bin/env python3
"""R05-FX provenance verification: cumulative ParticleSelect patch matches
original->src, patch applies both ways exactly, esbuild 0.28.2 rebuilds
canvas-ui.js byte-identically, and prototype/native-select source is untouched
apart from the documented adapter hooks."""
from __future__ import annotations
import argparse, hashlib, pathlib, shutil, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve()
EV = HERE.parents[1]
REPO = HERE.parents[5]
ORIG = REPO / 'web/static/neural/vendor/canvas-ui/original/ParticleSelectVanilla.ts'
SRC = REPO / 'web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts'
BUNDLE = REPO / 'web/static/neural/vendor/canvas-ui.js'
PATCH = EV / 'provenance' / 'canvas-ui-ParticleSelectVanilla.ts.r05.patch'
SCROLL_SRC = REPO / 'web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts'
ESBUILD = '/scratch/cache/npm/_npx/beb367dfa21eb3f5/node_modules/@esbuild/linux-x64/bin/esbuild'

def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--esbuild', default=ESBUILD)
    args = ap.parse_args()
    out = []
    ok = True
    def chk(name, cond, detail=''):
        nonlocal ok
        ok = ok and bool(cond)
        out.append(f'{name}: {"PASS" if cond else "FAIL"} {detail}'.rstrip())
    body = ''.join('\n' if ln.rstrip('\n') == ' ' else ln for ln in
                   subprocess.run(['diff', '-u', str(ORIG), str(SRC)], capture_output=True, text=True).stdout.splitlines(True))
    chk('patch_body_equals_trimmed_diff', body.splitlines()[2:] == PATCH.read_text().splitlines()[2:],
        'sha=' + sha(PATCH))
    chk('upstream_original_unchanged', sha(ORIG) == '20535090c8df9446308da64faac67fb5715c9a2cbfff0925f6d035021440e682',
        sha(ORIG))
    with tempfile.TemporaryDirectory(prefix='r05-prov-') as td:
        td = pathlib.Path(td)
        rel = pathlib.Path('web/static/neural/vendor/canvas-ui/original/ParticleSelectVanilla.ts')
        for direction, base in (('fwd', ORIG), ('rev', SRC)):
            dest = td / direction / rel
            dest.parent.mkdir(parents=True)
            shutil.copy2(base, dest)
            cmd = ['patch', '-p0', '-s', '-i', str(PATCH)]
            if direction == 'rev':
                cmd.insert(2, '-R')
            r = subprocess.run(cmd, cwd=str(td / direction), capture_output=True, text=True)
            want = SRC if direction == 'fwd' else ORIG
            chk('patch_' + direction + '_ok', r.returncode == 0 and dest.read_bytes() == want.read_bytes(),
                'rc=%d' % r.returncode)
    esb = pathlib.Path(args.esbuild)
    if not esb.exists():
        chk('esbuild_available', False, str(esb))
    else:
        with tempfile.TemporaryDirectory(prefix='r05-build-') as td:
            outb = pathlib.Path(td) / 'canvas-ui.js'
            r = subprocess.run([str(esb), str(REPO / 'web/static/neural/vendor/canvas-ui/src/index.ts'),
                                '--bundle', '--format=iife', '--legal-comments=none',
                                '--outfile=' + str(outb)], cwd=str(REPO), capture_output=True, text=True)
            chk('bundle_build_ok', r.returncode == 0, r.stderr[:200])
            chk('bundle_byte_identical', r.returncode == 0 and outb.read_bytes() == BUNDLE.read_bytes(),
                'sha=' + sha(BUNDLE))
    sums = (EV / 'provenance' / 'SHA256SUMS.txt').read_text().strip().splitlines()
    for line in sums:
        if not line.strip():
            continue
        digest, relpath = line.split(None, 1)
        relpath = relpath.lstrip('*')
        fp = REPO / relpath
        chk('sum:' + relpath, fp.exists() and sha(fp) == digest)
    prov = (REPO / 'web/static/neural/vendor/canvas-ui/PROVENANCE.md').read_text()
    chk('provenance_doc_r05', 'R05-FX provenance' in prov and sha(BUNDLE) in prov and
        'ParticleSelectVanilla.ts.r05.patch' in prov)
    chk('particle_scroll_adapter_unchanged_r05',
        'uniform float uAlphaMask' in SCROLL_SRC.read_text() and
        'float rawP = 4.0 * p2 * (1.0 - p2);' in SCROLL_SRC.read_text() and
        'float solid = smoothstep(0.86, 0.995, tShape);' in SCROLL_SRC.read_text())
    src = SRC.read_text()
    for marker in ('const surfaceOnly = Boolean(config.overlay && config.passive)',
                   'if (surfaceOnly) return null;', 'function focusGridBounds()',
                   'setFocusRect(rect)', 'pulse()',
                   'if (!config.passive) {', 'group?: string;'):
        chk('src_marker:' + marker[:38], marker in src)
    out.append('PROVENANCE_R05_FX_OK ' + str(ok))
    (EV / 'raw' / 'provenance_verify.txt').write_text('\n'.join(out) + '\n')
    print('\n'.join(out))
    sys.exit(0 if ok else 1)

if __name__ == '__main__':
    main()
