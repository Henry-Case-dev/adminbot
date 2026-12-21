#!/usr/bin/env python3
"""R05-RELEASE 2.58.375 combined provenance verification.

Verifies cumulative R04/R05 vendor patches (ParticleScroll R04-01,
ParticleSelect R04-03+R05, ascii.rest heartbeat R04-02), patch forward/reverse
exactness, byte-identical esbuild 0.28.2 rebuilds of canvas-ui.js and
ascii-rest.js, unchanged upstream originals/licenses, version 2.58.375 and
runtime identity, then writes raw/provenance.json + provenance/SHA256SUMS.txt.
No product modification; temp builds only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

REPO = pathlib.Path(__file__).resolve().parents[5]
EV = pathlib.Path(__file__).resolve().parents[1]
BASE = "d5adfbd45b3d09d26ca3fcd784b470db0df71301"
PRODUCT_COMMIT = "4c2eb2ea1e9a45afbbb91de6efba57ed95497cca"
ESBUILD_DEFAULT = "/scratch/cache/npm/_npx/beb367dfa21eb3f5/node_modules/@esbuild/linux-x64/bin/esbuild"


def sha(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def git(*args):
    return subprocess.run(["git", *args], cwd=str(REPO), capture_output=True, text=True)


def trimmed_diff(orig: pathlib.Path, src: pathlib.Path) -> str:
    r = subprocess.run(["diff", "-u", str(orig), str(src)], capture_output=True, text=True)
    return "".join("\n" if ln.rstrip("\n") == " " else ln for ln in r.stdout.splitlines(True))


def verify_patch(name, orig_rel, src_rel, patch_rel, checks):
    orig = REPO / orig_rel
    src = REPO / src_rel
    patch = REPO / patch_rel
    body_ok = trimmed_diff(orig, src).splitlines()[2:] == patch.read_text().splitlines()[2:]
    fwd_ok = rev_ok = False
    with tempfile.TemporaryDirectory(prefix="r375-patch-") as td:
        td = pathlib.Path(td)
        for direction, base_file in (("fwd", orig), ("rev", src)):
            root = td / direction
            rel = orig_rel if direction == "fwd" else src_rel
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(base_file, dest)
            cmd = ["patch", "-p0", "-s", "-i", str(patch)]
            if direction == "rev":
                cmd.insert(2, "-R")
            r = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True)
            if direction == "fwd":
                fwd_ok = r.returncode == 0 and dest.read_bytes() == src.read_bytes()
            else:
                rev_ok = r.returncode == 0 and dest.read_bytes() == orig.read_bytes()
    info = {
        "original": orig_rel, "original_sha256": sha(orig),
        "src": src_rel, "src_sha256": sha(src),
        "patch": patch_rel, "patch_sha256": sha(patch),
        "patch_body_equals_trimmed_diff": body_ok,
        "patch_forward_exact": fwd_ok, "patch_reverse_exact": rev_ok,
    }
    checks[name] = {"pass": bool(body_ok and fwd_ok and rev_ok), "detail": info}
    return info, bool(body_ok and fwd_ok and rev_ok)


def verify_build(name, entry_rel, outfile_rel, esbuild, checks):
    built_ok = identical = False
    out_sha = version = None
    if esbuild and pathlib.Path(esbuild).exists():
        rv = subprocess.run([esbuild, "--version"], capture_output=True, text=True)
        version = (rv.stdout or rv.stderr).strip()
        with tempfile.TemporaryDirectory(prefix="r375-build-") as td:
            out = pathlib.Path(td) / "bundle.js"
            r = subprocess.run([esbuild, str(REPO / entry_rel), "--bundle", "--format=iife",
                                "--legal-comments=none", "--outfile=" + str(out)],
                               cwd=str(REPO), capture_output=True, text=True)
            if r.returncode == 0 and out.exists():
                built_ok = True
                out_sha = sha(out)
                identical = out.read_bytes() == (REPO / outfile_rel).read_bytes()
    info = {
        "entry": entry_rel, "bundle": outfile_rel,
        "bundle_sha256": sha(REPO / outfile_rel),
        "rebuilt_sha256": out_sha, "build_ok": built_ok,
        "rebuild_byte_identical": identical, "esbuild_version": version,
    }
    checks[name] = {"pass": bool(built_ok and identical and version == "0.28.2"),
                    "detail": info}
    return info, bool(built_ok and identical and version == "0.28.2")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--esbuild", default=ESBUILD_DEFAULT)
    args = ap.parse_args()
    ok = True
    checks = {}

    def check(name, cond, detail=""):
        nonlocal ok
        cond = bool(cond)
        ok = ok and cond
        checks[name] = {"pass": cond, "detail": detail}
        return cond

    head = git("rev-parse", "HEAD").stdout.strip()
    tree = git("rev-parse", "HEAD^{tree}").stdout.strip()
    check("branch", git("branch", "--show-current").stdout.strip() == "release/2.58.375-r05",
          git("branch", "--show-current").stdout.strip())
    for name, ref in (("base_2_58_374", BASE),
                      ("product_commit", PRODUCT_COMMIT),
                      ("merged_fc", "742aa789e0d609bd92aeb846b0eed4a4cb0b6b0d"),
                      ("merged_route", "a7747fba3bb66669bb8296768f699d2b565c9676"),
                      ("merged_perf", "326570d523f77393eda1cfd787d165805c441728"),
                      ("merged_fx", "259f276b06c989e0ebb8d5bdf4ddbbc27b2c82ae"),
                      ("merged_ux", "f2f0039a87ecd78cef495fd4b62038d2bc0b23e3"),
                      ("deployed_2_58_374", "96797a6dc"),
                      ("rollback_2_58_373", "090e3257dab72a0fbc6dc79f376340762538ed69")):
        r = git("cat-file", "-e", ref + "^{commit}")
        check("ref_" + name, r.returncode == 0, ref)

    os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from config.settings import APP_VERSION
    check("app_version", APP_VERSION == "2.58.375", APP_VERSION)
    meta = (REPO / "plans/docs/param-registry-round1025.meta.md").read_text()
    check("param_meta_version", "`2.58.375`" in meta)
    check("param_meta_head", PRODUCT_COMMIT[:9] in meta, PRODUCT_COMMIT[:9])
    runtime_delta = git("diff", "--name-only", PRODUCT_COMMIT, "--", "web", "services",
                        "config", "handlers").stdout.splitlines()
    tests_delta = git("diff", "--name-only", PRODUCT_COMMIT, "--", "tests").stdout.splitlines()
    check("runtime_unchanged_and_expected_ux_test_update",
          runtime_delta == [] and tests_delta == ["tests/test_r05_ux_screens.py"],
          {"runtime_delta": runtime_delta, "tests_delta": tests_delta})

    vendor = {}
    p1, ok1 = verify_patch(
        "canvas_ui_r04_01",
        "web/static/neural/vendor/canvas-ui/original/ParticleScrollVanilla.ts",
        "web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts",
        "plans/features/r04-01/evidence/provenance/canvas-ui-ParticleScrollVanilla.ts.r04.patch",
        checks)
    p2, ok2 = verify_patch(
        "canvas_ui_r05_select",
        "web/static/neural/vendor/canvas-ui/original/ParticleSelectVanilla.ts",
        "web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts",
        "plans/features/r05-fx/evidence/provenance/canvas-ui-ParticleSelectVanilla.ts.r05.patch",
        checks)
    p3, ok3 = verify_patch(
        "ascii_rest_r04_02",
        "web/static/neural/vendor/ascii-rest/original/heartbeat.ts",
        "web/static/neural/vendor/ascii-rest/src/pieces/heartbeat.ts",
        "plans/features/r04-02/evidence/provenance/ascii-rest-heartbeat.ts.r04.patch",
        checks)
    b1, okb1 = verify_build("canvas_ui_build",
                            "web/static/neural/vendor/canvas-ui/src/index.ts",
                            "web/static/neural/vendor/canvas-ui.js", args.esbuild, checks)
    b2, okb2 = verify_build("ascii_rest_build",
                            "web/static/neural/vendor/ascii-rest/src/index.ts",
                            "web/static/neural/vendor/ascii-rest.js", args.esbuild, checks)
    vendor.update({"patches": {"canvas_ui_r04_01": p1, "canvas_ui_r05_select": p2,
                               "ascii_rest_r04_02": p3},
                   "builds": {"canvas_ui_build": b1, "ascii_rest_build": b2}})
    for rel in ("web/static/neural/vendor/canvas-ui/original",
                "web/static/neural/vendor/ascii-rest/original",
                "web/static/neural/vendor/canvas-ui/LICENSE.md",
                "web/static/neural/vendor/ascii-rest/LICENSE"):
        r = git("diff", "--quiet", BASE, "--", rel)
        check("unchanged_vs_2_58_374_base:" + rel, r.returncode == 0)

    cv = (REPO / "web/static/neural/vendor/canvas-ui/PROVENANCE.md").read_text()
    asc = (REPO / "web/static/neural/vendor/ascii-rest/PROVENANCE.md").read_text()
    check("canvas_bundle_has_both_r04_and_r05_patches",
          "uAlphaMask > 0.5" in (REPO / "web/static/neural/vendor/canvas-ui.js").read_text() and
          "config.overlay" in (REPO / "web/static/neural/vendor/canvas-ui.js").read_text())
    check("canvas_provenance_hashes_and_release",
          sha(REPO / "web/static/neural/vendor/canvas-ui.js") in cv and
          sha(REPO / "web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts") in cv and
          sha(REPO / "web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts") in cv and
          "Release 2.58.375" in cv and
          sha(REPO / "plans/features/r05-fx/evidence/provenance/canvas-ui-ParticleSelectVanilla.ts.r05.patch") in cv)
    check("ascii_provenance_hashes",
          sha(REPO / "web/static/neural/vendor/ascii-rest.js") in asc and
          sha(REPO / "plans/features/r04-02/evidence/provenance/ascii-rest-heartbeat.ts.r04.patch") in asc)

    idx = (REPO / "web/index.html").read_text()
    vis_sha = sha(REPO / "web/static/vendor/vis-network/vis-network.min.js")
    check("vis_preload_template_before_app",
          'data-cog-vis-preload' in idx and
          idx.index("data-cog-vis-preload") < idx.index("/web/app.js?v=__APP_VERSION__") and
          "__APP_VERSION__" in idx and
          '?v=2.58.375&h=' not in idx)
    check("vis_asset_sha12", vis_sha[:12] == "f53f833ddb9b", vis_sha[:12])
    for rel in ("plans/features/r05-fx/evidence/scripts/fixture_server.py",
                "plans/features/r05-perf/evidence/scripts/fixture_server.py",
                "plans/features/r05-ux/evidence/scripts/fixture_server.py",
                "plans/features/r05-release/evidence/scripts/fixture_server.py"):
        check("fixture_version:" + rel, 'VERSION = "2.58.375"' in (REPO / rel).read_text())

    product_files = {}
    for rel in ("web/app.js", "web/index.html", "web/static/neural/neural.css",
                "web/static/neural/neural-scene.js", "web/static/neural/neural-console.js",
                "web/static/neural/vendor/canvas-ui.js",
                "web/static/neural/vendor/ascii-rest.js",
                "web/static/vendor/vis-network/vis-network.min.js",
                "services/status_service.py", "services/provider_routing.py",
                "services/factcheck_planner.py", "services/factcheck_renderer.py",
                "services/factcheck_service.py", "services/factcheck_orchestrator.py",
                "services/mca_random_source.py", "config/settings.py",
                "tests/test_r05_ux_screens.py"):
        fp = REPO / rel
        product_files[rel] = {"sha256": sha(fp), "bytes": fp.stat().st_size}

    sums = []
    def add_sum(rel):
        fp = REPO / rel
        if fp.exists():
            sums.append(f"{sha(fp)}  {rel}")
    for rel in (
        "web/static/neural/vendor/canvas-ui/original/ParticleScrollVanilla.ts",
        "web/static/neural/vendor/canvas-ui/original/ParticleSelectVanilla.ts",
        "web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts",
        "web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts",
        "web/static/neural/vendor/canvas-ui.js",
        "web/static/neural/vendor/canvas-ui/PROVENANCE.md",
        "web/static/neural/vendor/canvas-ui/LICENSE.md",
        "web/static/neural/vendor/ascii-rest/original/heartbeat.ts",
        "web/static/neural/vendor/ascii-rest/src/pieces/heartbeat.ts",
        "web/static/neural/vendor/ascii-rest.js",
        "web/static/neural/vendor/ascii-rest/PROVENANCE.md",
        "web/static/neural/vendor/ascii-rest/LICENSE",
        "plans/features/r04-01/evidence/provenance/canvas-ui-ParticleScrollVanilla.ts.r04.patch",
        "plans/features/r05-fx/evidence/provenance/canvas-ui-ParticleSelectVanilla.ts.r05.patch",
        "plans/features/r04-02/evidence/provenance/ascii-rest-heartbeat.ts.r04.patch",
        "plans/features/r05-release/evidence/scripts/fixture_server.py",
        "plans/features/r05-release/evidence/scripts/probe_combined.py",
        "plans/features/r05-release/evidence/scripts/verify_provenance_r05_release.py",
        "plans/features/r05-release/evidence/raw/combined_probe.json",
        "plans/features/r05-release/evidence/raw/tests_summary.txt",
        "tests/test_r05_ux_screens.py",
        "evidence/release-2.58.375-r05-factcheck-routing-ui/README.md",
    ):
        add_sum(rel)
    for rel in product_files:
        add_sum(rel)
    (EV / "provenance").mkdir(parents=True, exist_ok=True)
    (EV / "provenance" / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n")

    payload = {
        "release": "2.58.375",
        "task": "R05-RELEASE",
        "spec": "plans/ADMINBOT-R05-FACTCHECK-ROUTING-UI-SPEC.md",
        "branch": "release/2.58.375-r05",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "identity": {
            "base_deployed_2_58_374": "96797a6dc46364b21508398b10d932fd54c3ee6c",
            "base_master": BASE,
            "product_commit": PRODUCT_COMMIT,
            "evidence_head": head,
            "evidence_tree": tree,
            "note": "evidence_head/evidence_tree record the branch HEAD at provenance generation (product runtime + UX test contract fix); provenance raw/log/SHA256SUMS are committed in the following evidence-only delta with runtime/tests unchanged.",
            "merged_branches": {
                "feature/r05-fc-factcheck": "742aa789e0d609bd92aeb846b0eed4a4cb0b6b0d",
                "feature/r05-route-fallback": "a7747fba3bb66669bb8296768f699d2b565c9676",
                "feature/r05-perf-entry": "326570d523f77393eda1cfd787d165805c441728",
                "feature/r05-fx-effects": "259f276b06c989e0ebb8d5bdf4ddbbc27b2c82ae",
                "feature/r05-ux-screens": "f2f0039a87ecd78cef495fd4b62038d2bc0b23e3",
            },
            "rollback_targets": {
                "2.58.374": "96797a6dc46364b21508398b10d932fd54c3ee6c",
                "2.58.373": "090e3257dab72a0fbc6dc79f376340762538ed69",
                "2.58.372": "5db1a45e0ed1a470e4fcd5d77f6a8b96871c277a",
                "2.58.371": "cc53e3ebc222a15c6c5569fbc3a1e846eef33450",
                "2.58.370": "5916748721ed0b97a3010896b46de8d5be0dce48",
                "2.58.369": "b47fe8682790d2224d04da2c8050e35205934cde",
            },
        },
        "version": APP_VERSION,
        "vendor": vendor,
        "product_files": product_files,
        "checks": checks,
        "ok": ok,
        "failed": [k for k, v in checks.items() if not v["pass"]],
    }
    (EV / "raw" / "provenance.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1))
    print("PROVENANCE_R05_RELEASE_OK " + str(ok))
    for k, v in checks.items():
        if not v["pass"]:
            print("FAIL", k, v["detail"])
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
