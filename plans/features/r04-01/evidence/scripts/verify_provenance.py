#!/usr/bin/env python3
"""Verify R04-01 Canvas UI provenance: original->src patch equivalence,
reproducible byte-identical esbuild bundle and SHA256SUMS."""
from __future__ import annotations
import argparse, hashlib, pathlib, shutil, subprocess, sys, tempfile
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[4]
EV = HERE.parent
PATCH = EV / 'provenance' / 'canvas-ui-ParticleScrollVanilla.ts.r04.patch'
ORIG = ROOT / 'web/static/neural/vendor/canvas-ui/original/ParticleScrollVanilla.ts'
SRC = ROOT / 'web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts'
BUNDLE = ROOT / 'web/static/neural/vendor/canvas-ui.js'

def sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()

def trimmed_patch_from_diff(orig, src):
    r = subprocess.run(['diff', '-u', str(orig), str(src)], capture_output=True, text=True)
    lines = []
    for ln in r.stdout.splitlines(True):
        lines.append('\n' if ln.rstrip('\n') == ' ' else ln)
    return ''.join(lines)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--esbuild', default='/scratch/cache/npm/_npx/beb367dfa21eb3f5/node_modules/@esbuild/linux-x64/bin/esbuild')
    args = ap.parse_args()
    out = []
    ok = True
    def chk(name, cond, detail=''):
        nonlocal ok
        ok = ok and bool(cond)
        out.append(f'{name}: {"PASS" if cond else "FAIL"} {detail}'.rstrip())
    body = trimmed_patch_from_diff(ORIG, SRC)
    chk('patch_body_eq_trimmed_diff', body.splitlines()[2:] == PATCH.read_text().splitlines()[2:], 'sha=' + sha(PATCH))
    with tempfile.TemporaryDirectory(prefix='r0401-prov-') as td:
        tdp = pathlib.Path(td)
        # reverse patch src -> original
        rev = tdp / 'rev' / 'ParticleScrollVanilla.ts'
        rev.parent.mkdir(parents=True)
        shutil.copy2(SRC, rev)
        r = subprocess.run(['patch', '-p0', '-R', '-s', '-i', str(PATCH), str(rev)],
                           cwd=str(ROOT), capture_output=True, text=True)
        chk('patch_reverse_ok', r.returncode == 0 and rev.read_bytes() == ORIG.read_bytes(), 'rc=%d' % r.returncode)
        # forward patch original -> src
        fwd = tdp / 'fwd' / 'ParticleScrollVanilla.ts'
        fwd.parent.mkdir(parents=True)
        shutil.copy2(ORIG, fwd)
        r2 = subprocess.run(['patch', '-p0', '-s', '-i', str(PATCH), str(fwd)],
                            cwd=str(ROOT), capture_output=True, text=True)
        chk('patch_forward_ok', r2.returncode == 0 and fwd.read_bytes() == SRC.read_bytes(), 'rc=%d' % r2.returncode)
        # reproducible bundle build
        outb = tdp / 'canvas-ui.js'
        esb = pathlib.Path(args.esbuild)
        if not esb.exists():
            chk('esbuild_available', False, str(esb))
        else:
            r3 = subprocess.run([
                str(esb), str(ROOT / 'web/static/neural/vendor/canvas-ui/src/index.ts'),
                '--bundle', '--format=iife', '--legal-comments=none', '--outfile=' + str(outb)
            ], cwd=str(ROOT), capture_output=True, text=True)
            chk('bundle_build_ok', r3.returncode == 0, 'rc=%d' % r3.returncode)
            chk('bundle_byte_identical', r3.returncode == 0 and outb.read_bytes() == BUNDLE.read_bytes(),
                'sha=' + sha(BUNDLE))
    # SHA256SUMS verification (paths relative to repo root)
    sums = (EV / 'provenance' / 'SHA256SUMS.txt').read_text().strip().splitlines()
    for line in sums:
        if not line.strip(): continue
        digest, rel = line.split(None, 1)
        rel = rel.lstrip('*')
        fp = ROOT / rel
        chk('sum:' + rel, fp.exists() and sha(fp) == digest, '')
    prov = (ROOT / 'web/static/neural/vendor/canvas-ui/PROVENANCE.md').read_text()
    chk('provenance_doc_upstream_license', '004b8332a4cc63b49a0d56c62a5f34e1245c75ee' in prov and 'MIT + Commons Clause' in prov)
    chk('provenance_doc_r0401', 'R04-01 additive adapter' in prov and sha(BUNDLE) in prov)
    out.append('PROVENANCE_R04_01_OK ' + str(ok))
    (EV / 'raw' / 'provenance_verify.txt').write_text('\n'.join(out) + '\n')
    print('\n'.join(out))
    sys.exit(0 if ok else 1)

if __name__ == '__main__':
    main()
