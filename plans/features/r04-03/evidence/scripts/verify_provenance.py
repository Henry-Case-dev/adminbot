#!/usr/bin/env python3
"""Verify R04-03 vendor patch, hashes and byte-identical esbuild rebuild."""
from __future__ import annotations
import hashlib, json, pathlib, shutil, subprocess, sys, tempfile

REPO = pathlib.Path(__file__).resolve().parents[5]
EV = pathlib.Path(__file__).resolve().parents[1]
BASE = REPO / 'web/static/neural/vendor/canvas-ui'
ORIG = BASE / 'original/ParticleSelectVanilla.ts'
SRC = BASE / 'src/ParticleSelectVanilla.ts'
BUNDLE = REPO / 'web/static/neural/vendor/canvas-ui.js'
PATCH = EV / 'provenance/canvas-ui-ParticleSelectVanilla.ts.r0403.patch'
SUMS = EV / 'provenance/SHA256SUMS.txt'
PROV = BASE / 'PROVENANCE.md'

def sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()

def main():
    lines = []
    ok = True
    def check(name, value, detail=''):
        nonlocal ok
        if not value: ok = False
        detail = ' '.join(str(detail).split()) if detail else ''
        lines.append(f'{name}: {"OK" if value else "FAIL"} {detail}'.rstrip())
    hashes = {
        'original': sha(ORIG), 'src': sha(SRC), 'bundle': sha(BUNDLE), 'patch': sha(PATCH)
    }
    lines.append('sha256:')
    for k, v in hashes.items():
        lines.append(f'  {k} {v}')
    # SHA256SUMS file
    sums = {}
    for line in SUMS.read_text().splitlines():
        if line.strip():
            h, p = line.split(None, 1)
            sums[p.strip()] = h.strip()
    for p, h in sums.items():
        fp = REPO / p
        check('sha256sum:' + p, fp.exists() and sha(fp) == h, h)
    check('provenance_md_src_hash', hashes['src'] in PROV.read_text(), hashes['src'])
    check('provenance_md_bundle_hash', hashes['bundle'] in PROV.read_text(), hashes['bundle'])
    check('provenance_md_patch_hash', hashes['patch'] in PROV.read_text(), hashes['patch'])
    # patch forward/reverse on tree copy
    with tempfile.TemporaryDirectory(prefix='r0403prov-') as td:
        root = pathlib.Path(td)
        d = root / 'web/static/neural/vendor/canvas-ui'
        (d / 'original').mkdir(parents=True)
        (d / 'src').mkdir(parents=True)
        shutil.copy2(ORIG, d / 'original/ParticleSelectVanilla.ts')
        r = subprocess.run(['patch', '-p0', '-s', '-i', str(PATCH)], cwd=root,
                           capture_output=True, text=True)
        check('patch_forward_ok', r.returncode == 0 and
              (d / 'original/ParticleSelectVanilla.ts').read_bytes() == SRC.read_bytes(),
              r.stderr[:160])
        shutil.copy2(SRC, d / 'src/ParticleSelectVanilla.ts')
        r = subprocess.run(['patch', '-p0', '-R', '-s', '-i', str(PATCH)], cwd=root,
                           capture_output=True, text=True)
        check('patch_reverse_ok', r.returncode == 0 and
              (d / 'src/ParticleSelectVanilla.ts').read_bytes() == ORIG.read_bytes(),
              r.stderr[:160])
    # byte-identical rebuild
    with tempfile.TemporaryDirectory(prefix='r0403build-') as td:
        root = pathlib.Path(td)
        target = root / 'web/static/neural/vendor/canvas-ui/src'
        target.mkdir(parents=True)
        for f in (BASE / 'src').glob('*.ts'):
            shutil.copy2(f, target / f.name)
        cmd = ['npx', '--no-install', 'esbuild',
               'web/static/neural/vendor/canvas-ui/src/index.ts',
               '--bundle', '--format=iife', '--legal-comments=none',
               '--outfile=web/static/neural/vendor/canvas-ui.js']
        r = subprocess.run(cmd, cwd=root, capture_output=True, text=True)
        built = root / 'web/static/neural/vendor/canvas-ui.js'
        check('esbuild_rc0', r.returncode == 0, (r.stdout + r.stderr)[:200])
        check('rebuild_identical', built.exists() and built.read_bytes() == BUNDLE.read_bytes(),
              sha(built) if built.exists() else 'missing')
    out = '\n'.join(lines) + '\n'
    (EV / 'raw/provenance_verify.txt').write_text(out)
    (EV / 'raw/provenance.json').write_text(json.dumps({
        'hashes': hashes, 'sha256sums': sums, 'ok': ok, 'esbuild_cmd': ' '.join(cmd)
    }, ensure_ascii=False, indent=2) + '\n')
    print(out)
    sys.exit(0 if ok else 1)

if __name__ == '__main__':
    main()
