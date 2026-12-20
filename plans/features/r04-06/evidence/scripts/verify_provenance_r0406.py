#!/usr/bin/env python3
"""R04-06 combined provenance verification for release 2.58.374.

Verifies vendor patch forward/reverse equivalence, byte-identical esbuild
rebuilds (combined canvas-ui + ascii-rest), upstream originals unchanged,
licenses/docs, product identity/tree/version and writes provenance JSON +
SHA256SUMS. No product modification; temporary builds only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

REPO = pathlib.Path(__file__).resolve().parents[5]
EV = pathlib.Path(__file__).resolve().parents[1]
BASE = "382df005505f8198b5255a1c8a0d6b2a32d0d422"
DEPLOYED_373 = "090e3257dab72a0fbc6dc79f376340762538ed69"
RELEASE_LINEAGE_373 = "966acf9943d2cb34ea7e175b2cf79bc8b5001aa8"
DEPLOYED_372 = "5db1a45e0ed1a470e4fcd5d77f6a8b96871c277a"
RELEASE_LINEAGE_372 = "a3356c0dcdd84cf623c8dca09576a5e732c9f670"
DEPLOYED_371 = "cc53e3ebc222a15c6c5569fbc3a1e846eef33450"
DEPLOYED_370 = "5916748721ed0b97a3010896b46de8d5be0dce48"
ROLLBACK_369 = "b47fe8682790d2224d04da2c8050e35205934cde"
ROLLBACK_368 = "c908592066de96800288947552d0ad5fdc09914e"
BASELINE_371_METADATA = "28234557dbd2ef56a1e6cf87e9a3f8b4e449d129"
MERGED_FEATURE_HEAD = "83884936925b6a403534a9ae6e7572a7263e3494"
MERGED_FEATURE_PRODUCT = "83884936925b6a403534a9ae6e7572a7263e3494"
PRODUCT_INTEGRATION = "2bea4f9051de69735543663415f766371ecfd5a6"
PRODUCT_INTEGRATION_TREE = "83492580dc0acfec6e4791c154f5b56f5b891007"
METADATA_COMMIT = "65b86d78f28f01335b747ff16f5f948834d515a4"
METADATA_TREE = "f3d98497ed9ef5de38014ebb5e21bd1d8bcd1b1a"
ESBUILD_DEFAULT = "/scratch/cache/npm/_npx/beb367dfa21eb3f5/node_modules/@esbuild/linux-x64/bin/esbuild"


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args, cwd=REPO):
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True)


def trimmed_diff(orig: pathlib.Path, src: pathlib.Path) -> str:
    r = subprocess.run(["diff", "-u", str(orig), str(src)], capture_output=True, text=True)
    return "".join("\n" if ln.rstrip("\n") == " " else ln for ln in r.stdout.splitlines(True))


def verify_patch(name, orig_rel, src_rel, patch_rel, results):
    orig = REPO / orig_rel
    src = REPO / src_rel
    patch = REPO / patch_rel
    body_ok = trimmed_diff(orig, src).splitlines()[2:] == patch.read_text().splitlines()[2:]
    fwd_ok = rev_ok = False
    with tempfile.TemporaryDirectory(prefix="r0406-patch-") as td:
        td = pathlib.Path(td)
        for direction, base_file in (("fwd", orig), ("rev", src)):
            root = td / direction
            rel = orig_rel if direction == "fwd" else src_rel
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(base_file, dest)
            args = ["patch", "-p0", "-s", "-i", str(patch)]
            if direction == "rev":
                args.insert(2, "-R")
            r = subprocess.run(args, cwd=str(root), capture_output=True, text=True)
            if direction == "fwd":
                fwd_ok = r.returncode == 0 and dest.read_bytes() == src.read_bytes()
            else:
                rev_ok = r.returncode == 0 and dest.read_bytes() == orig.read_bytes()
    results[name] = {
        "original": orig_rel, "original_sha256": sha(orig),
        "src": src_rel, "src_sha256": sha(src),
        "patch": patch_rel, "patch_sha256": sha(patch),
        "patch_body_equals_trimmed_diff": body_ok,
        "patch_forward_exact": fwd_ok, "patch_reverse_exact": rev_ok,
    }
    return body_ok and fwd_ok and rev_ok


def verify_build(name, entry_rel, outfile_rel, esbuild, results):
    built_ok = identical = False
    out_sha = None
    esbuild_version = None
    if esbuild and pathlib.Path(esbuild).exists():
        rv = subprocess.run([esbuild, "--version"], capture_output=True, text=True)
        esbuild_version = (rv.stdout or rv.stderr).strip()
        with tempfile.TemporaryDirectory(prefix="r0406-build-") as td:
            out = pathlib.Path(td) / "bundle.js"
            r = subprocess.run([esbuild, str(REPO / entry_rel), "--bundle", "--format=iife",
                                "--legal-comments=none", "--outfile=" + str(out)],
                               cwd=str(REPO), capture_output=True, text=True)
            if r.returncode == 0 and out.exists():
                built_ok = True
                out_sha = sha(out)
                identical = out.read_bytes() == (REPO / outfile_rel).read_bytes()
    results[name] = {
        "entry": entry_rel, "bundle": outfile_rel,
        "bundle_sha256": sha(REPO / outfile_rel),
        "rebuilt_sha256": out_sha, "build_ok": built_ok,
        "rebuild_byte_identical": identical, "esbuild_version": esbuild_version,
    }
    return built_ok and identical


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

    # identity
    head = git("rev-parse", "HEAD").stdout.strip()
    tree = git("rev-parse", "HEAD^{tree}").stdout.strip()
    meta_tree = git("rev-parse", METADATA_COMMIT + "^{tree}").stdout.strip()
    check("branch", git("branch", "--show-current").stdout.strip() == "release/2.58.374-r04",
          git("branch", "--show-current").stdout.strip())
    check("metadata_commit_exists", git("cat-file", "-e", METADATA_COMMIT + "^{commit}").returncode == 0,
          METADATA_COMMIT)
    check("metadata_tree", meta_tree == METADATA_TREE, meta_tree)
    prod_tree = git("rev-parse", PRODUCT_INTEGRATION + "^{tree}").stdout.strip()
    check("product_integration_tree", prod_tree == PRODUCT_INTEGRATION_TREE, prod_tree)
    check("merged_feature_head", git("rev-parse", "HEAD^{commit}").returncode == 0 and
          git("merge-base", "--is-ancestor", MERGED_FEATURE_HEAD, PRODUCT_INTEGRATION).returncode == 0,
          {"feature": MERGED_FEATURE_HEAD, "product_integration": PRODUCT_INTEGRATION})
    check("merged_feature_product",
          git("merge-base", "--is-ancestor", MERGED_FEATURE_PRODUCT, PRODUCT_INTEGRATION).returncode == 0,
          MERGED_FEATURE_PRODUCT)
    check("product_integration_ancestor_of_metadata",
          git("merge-base", "--is-ancestor", PRODUCT_INTEGRATION, METADATA_COMMIT).returncode == 0,
          {"product_integration": PRODUCT_INTEGRATION, "metadata": METADATA_COMMIT})
    check("metadata_ancestor_of_head",
          git("merge-base", "--is-ancestor", METADATA_COMMIT, "HEAD").returncode == 0, METADATA_COMMIT)
    for name, ref in [("base", BASE), ("deployed_2_58_373", DEPLOYED_373),
                      ("release_lineage_2_58_373", RELEASE_LINEAGE_373),
                      ("deployed_2_58_372", DEPLOYED_372),
                      ("release_lineage_2_58_372", RELEASE_LINEAGE_372),
                      ("deployed_2_58_371", DEPLOYED_371),
                      ("deployed_2_58_370", DEPLOYED_370),
                      ("rollback_2_58_369", ROLLBACK_369), ("rollback_2_58_368", ROLLBACK_368)]:
        check("ref_"+name, git("cat-file", "-e", ref + "^{commit}").returncode == 0, ref)

    # version
    import os
    os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from config.settings import APP_VERSION
    check("app_version", APP_VERSION == "2.58.374", APP_VERSION)
    meta_text = (REPO / "plans/docs/param-registry-round1025.meta.md").read_text()
    check("param_meta_version", "`2.58.374`" in meta_text)
    check("param_meta_head", "`2bea4f905`" in meta_text)

    # vendor patches/builds
    vendor = {}
    ok1 = verify_patch("canvas_ui_r04_01", "web/static/neural/vendor/canvas-ui/original/ParticleScrollVanilla.ts",
                       "web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts",
                       "plans/features/r04-01/evidence/provenance/canvas-ui-ParticleScrollVanilla.ts.r04.patch", vendor)
    ok2 = verify_patch("canvas_ui_r04_03", "web/static/neural/vendor/canvas-ui/original/ParticleSelectVanilla.ts",
                       "web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts",
                       "plans/features/r04-03/evidence/provenance/canvas-ui-ParticleSelectVanilla.ts.r0403.patch", vendor)
    ok3 = verify_patch("ascii_rest_r04_02", "web/static/neural/vendor/ascii-rest/original/heartbeat.ts",
                       "web/static/neural/vendor/ascii-rest/src/pieces/heartbeat.ts",
                       "plans/features/r04-02/evidence/provenance/ascii-rest-heartbeat.ts.r04.patch", vendor)
    bu1 = verify_build("canvas_ui_build", "web/static/neural/vendor/canvas-ui/src/index.ts",
                       "web/static/neural/vendor/canvas-ui.js", args.esbuild, vendor)
    bu2 = verify_build("ascii_rest_build", "web/static/neural/vendor/ascii-rest/src/index.ts",
                       "web/static/neural/vendor/ascii-rest.js", args.esbuild, vendor)
    check("vendor_patches_exact", ok1 and ok2 and ok3, vendor)
    check("vendor_builds_identical", bu1 and bu2, vendor)
    check("canvas_ui_bundle_both_patches",
          "uAlphaMask > 0.5" in (REPO / "web/static/neural/vendor/canvas-ui.js").read_text() and
          "config.overlay" in (REPO / "web/static/neural/vendor/canvas-ui.js").read_text())
    check("ascii_rest_bundle_heartbeat_r04",
          "Adminbot Heartbeat Mono" in (REPO / "web/static/neural/vendor/ascii-rest/PROVENANCE.md").read_text() and
          "function pulseFrame" in (REPO / "web/static/neural/vendor/ascii-rest.js").read_text() or
          "pulseFrame" in (REPO / "web/static/neural/vendor/ascii-rest.js").read_text())
    # originals unchanged vs base
    for rel in ("web/static/neural/vendor/canvas-ui/original",
                "web/static/neural/vendor/ascii-rest/original",
                "web/static/neural/vendor/canvas-ui/LICENSE.md",
                "web/static/neural/vendor/ascii-rest/LICENSE"):
        r = git("diff", "--quiet", BASE, "--", rel)
        check("unchanged_vs_base:" + rel, r.returncode == 0)
    font_license = (REPO / "web/static/fonts/LICENSE-dejavu-sans-mono.txt").read_text()
    check("font_license_dejavu_bitstream_vera",
          "DejaVu" in font_license and "Bitstream Vera" in font_license)
    prov_canvas = (REPO / "web/static/neural/vendor/canvas-ui/PROVENANCE.md").read_text()
    check("canvas_provenance_doc",
          "004b8332a4cc63b49a0d56c62a5f34e1245c75ee" in prov_canvas and
          "MIT + Commons Clause" in prov_canvas and
          sha(REPO / "web/static/neural/vendor/canvas-ui.js") in prov_canvas and
          sha(REPO / "plans/features/r04-01/evidence/provenance/canvas-ui-ParticleScrollVanilla.ts.r04.patch") in prov_canvas and
          sha(REPO / "plans/features/r04-03/evidence/provenance/canvas-ui-ParticleSelectVanilla.ts.r0403.patch") in prov_canvas)
    prov_ascii = (REPO / "web/static/neural/vendor/ascii-rest/PROVENANCE.md").read_text()
    check("ascii_provenance_doc",
          "5f46144f3071fa83353db60fa50902520ae1eabc" in prov_ascii and
          "MIT" in prov_ascii and
          sha(REPO / "web/static/neural/vendor/ascii-rest.js") in prov_ascii and
          sha(REPO / "plans/features/r04-02/evidence/provenance/ascii-rest-heartbeat.ts.r04.patch") in prov_ascii)

    # product files (changed vs base in runtime/config/tests/metadata)
    changed = git("diff", "--name-only", BASE, "--", "web", "services", "config", "tests", "README.md", "CHANGELOG.md", "plans/docs").stdout.splitlines()
    files = {}
    for rel in sorted(changed):
        fp = REPO / rel
        if fp.exists() and fp.is_file():
            files[rel] = {"sha256": sha(fp), "bytes": fp.stat().st_size}
    # runtime web/services/config/tests must match the release metadata commit
    runtime_diffs = git("diff", "--name-only", METADATA_COMMIT, "--", "web", "services", "config", "tests").stdout.splitlines()
    check("runtime_matches_metadata_commit", runtime_diffs == [], runtime_diffs)
    web_services_delta = git("diff", "--name-only", PRODUCT_INTEGRATION, METADATA_COMMIT, "--", "web", "services").stdout.splitlines()
    check("web_services_match_product_integration", web_services_delta == [], web_services_delta)
    delta_meta_prod = git("diff", "--name-only", PRODUCT_INTEGRATION, METADATA_COMMIT, "--", "web", "services", "config", "tests").stdout.splitlines()
    expected_delta = {
        "config/settings.py",
        "tests/js/admin_ui_r2_corrective_04_cogmap_test.js",
        "tests/js/admin_ui_r2_full_migration_test.js",
        "tests/js/r04_04_random_ui_test.js",
        "tests/test_r04_04_qrng_matrix.py",
    }
    check("runtime_delta_vs_product_integration_expected", set(delta_meta_prod) == expected_delta, delta_meta_prod)
    check("version_contract", (REPO / "config/settings.py").read_text().find('APP_VERSION = "2.58.374"') >= 0)
    # R04-05 live-373 preload pipeline (template + vis content hash; rendered URL verified by static probe/tests)
    idx_text = (REPO / "web/index.html").read_text()
    vis_rel = "web/static/vendor/vis-network/vis-network.min.js"
    vis_sha = sha(REPO / vis_rel)
    check("vis_preload_template_before_app",
          'rel="preload" as="script"' in idx_text and
          'data-cog-vis-preload' in idx_text and
          '/static/vendor/vis-network/vis-network.min.js?v=__APP_VERSION__' in idx_text and
          idx_text.index('data-cog-vis-preload') < idx_text.index('/web/app.js?v=__APP_VERSION__') and
          '?v=2.58.374&h=' not in idx_text,
          {"vis_sha256": vis_sha, "vis_sha12": vis_sha[:12]})
    check("vis_asset_sha12", vis_sha[:12] == "f53f833ddb9b", vis_sha[:12])

    payload = {
        "release": "2.58.374",
        "task": "R04-06",
        "spec": "plans/ADMINBOT-UI-R2-CORRECTIVE-SPEC-04.md",
        "branch": "release/2.58.374-r04",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "identity": {
            "base_canonical": BASE,
            "deployed_2_58_373": DEPLOYED_373,
            "release_lineage_2_58_373": RELEASE_LINEAGE_373,
            "deployed_2_58_372": DEPLOYED_372,
            "release_lineage_2_58_372": RELEASE_LINEAGE_372,
            "deployed_2_58_371": DEPLOYED_371,
            "deployed_2_58_370": DEPLOYED_370,
            "previous_rollback_2_58_369": ROLLBACK_369,
            "earlier_rollback_2_58_368": ROLLBACK_368,
            "baseline_release_metadata_2_58_371": BASELINE_371_METADATA,
            "merged_branches": {
                "feature/r04-01-scroll-shape": {"head": "f175a6e54973ed836b252b1c4fcb2ece942780db", "product": "793a1f9a69f5936a35b6819fbdec52fc32b7919c"},
                "feature/r04-02-heartbeat": {"head": "3d01a50b8de8c4edfa8b7beca313bde211a5d462", "product": "a0449ec56356f77e743110d767586b80b8489b28"},
                "feature/r04-03-select-effect": {"head": "4ef0ef29e90f3cf84e4b0b43e5ff87616ea08469", "product": "87c6b635f654c01862852cdbe43bb43a166be2e6"},
                "feature/r04-04-qrng_2_58_372": {"head": "e31b02d9b1d6131adb859d7462168b20774f5f4d", "product": "df0e88d39e2e91134f9ea0316730a0d98731663b"},
                "feature/r04-04-qrng_2_58_373": {"head": "202b7e69940b77a2c27c4fc600baf148faa5d945", "product": "ee97be3939c9f5590383cc49450de451673e1930"},
                "feature/r04-05-cognitive-map_2_58_372": {"head": "e2127d566f8ab22aa9d096b208a16f768e92df94", "product": "e2127d566f8ab22aa9d096b208a16f768e92df94"},
                "feature/r04-05-cognitive-map": {"head": MERGED_FEATURE_HEAD, "product": MERGED_FEATURE_PRODUCT},
            },
            "prior_integration_fixes": {
                "r04_04_qrng_2_58_371": "90fbe85bc",
                "r04_04_cold_summary_2_58_372": "42a84b3f2",
                "r04_05_core_full": "4304140f0",
                "random_only_no_log_counts": "6656ceb55996351598fee5142f3cde5da2e360b8",
                "ascii_mutation_scroll_cache": "5d4dc38013db94abf70879c23281057279ffbcf1",
                "summary_isolation_2_58_373_merge": "7192c845be625baa4762891a451670fdf553e374",
                "summary_isolation_2_58_373_metadata": "50dd3d24b67800ebd0b5fd0e66b3bbb618d293ea",
                "prior_evidence_2_58_373": "090e3257dab72a0fbc6dc79f376340762538ed69",
                "prior_release_metadata_2_58_372": "cce4ccd5688763724b8c75b81be3564cf2ab6810",
                "prior_evidence_2_58_372": "5db1a45e0ed1a470e4fcd5d77f6a8b96871c277a",
                "heartbeat_metrics": "42e705ea7b1fd86aa37060bc4a79b92d861344e6",
                "shop_scroll_n1": "66e9ee96c1f8cbf8426107863789d7bef0270632",
            },
            "merged_r04_05_livefix_merge_commit": PRODUCT_INTEGRATION,
            "product_integration_commit": PRODUCT_INTEGRATION,
            "product_integration_tree": prod_tree,
            "release_metadata_commit": METADATA_COMMIT,
            "release_metadata_tree": meta_tree,
            "evidence_head_at_generation": head,
            "evidence_tree_at_generation": tree,
            "app_version": APP_VERSION,
            "schema": {"global_user_version": 65, "shop_schema": 56, "votes_schema": 55},
        },
        "vendor": vendor,
        "product_files": files,
        "checks": checks,
        "ok": ok,
    }
    (EV / "raw").mkdir(parents=True, exist_ok=True)
    (EV / "raw" / "provenance.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    # provenance SHA256SUMS for vendor patches/bundles and key metadata
    sums_paths = [
        "web/static/neural/vendor/canvas-ui.js",
        "web/static/neural/vendor/canvas-ui/original/ParticleScrollVanilla.ts",
        "web/static/neural/vendor/canvas-ui/original/ParticleSelectVanilla.ts",
        "web/static/neural/vendor/canvas-ui/src/ParticleScrollVanilla.ts",
        "web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts",
        "plans/features/r04-01/evidence/provenance/canvas-ui-ParticleScrollVanilla.ts.r04.patch",
        "plans/features/r04-03/evidence/provenance/canvas-ui-ParticleSelectVanilla.ts.r0403.patch",
        "web/static/neural/vendor/ascii-rest.js",
        "web/static/neural/vendor/ascii-rest/original/heartbeat.ts",
        "web/static/neural/vendor/ascii-rest/src/pieces/heartbeat.ts",
        "plans/features/r04-02/evidence/provenance/ascii-rest-heartbeat.ts.r04.patch",
        "web/static/fonts/heartbeat-mono.woff2",
        "web/static/fonts/LICENSE-dejavu-sans-mono.txt",
        "web/app.js",
        "web/index.html",
        "web/static/app.css",
        "web/static/neural/neural-scene.js",
        "web/static/neural/neural-console.js",
        "web/static/neural/neural-vendor.js",
        "web/static/neural/neural-ascii.js",
        "web/static/neural/neural.css",
        "services/mca_random_source.py",
        "services/mca_exploration.py",
        "services/status_service.py",
        "services/database.py",
        "web/api/routes.py",
        "web/api/cognitive_map.py",
        "config/settings.py",
        "tests/version_contract.py",
        "tests/test_r04_06_shop_scroll_regression.py",
        "tests/test_r04_05_vis_preload_live.py",
        "tests/js/r04_04_random_ui_test.js",
        "web/static/vendor/vis-network/vis-network.min.js",
        "plans/features/r04-06/evidence/scripts/fixture_server.py",
        "plans/features/r04-06/evidence/scripts/probe_combined.py",
        "plans/features/r04-06/evidence/raw/combined_probe.json",
        "plans/docs/param-registry-round1025.meta.md",
    ]
    sums_lines = []
    for rel in sums_paths:
        fp = REPO / rel
        if fp.exists():
            sums_lines.append(f"{sha(fp)}  {rel}")
    (EV / "provenance").mkdir(parents=True, exist_ok=True)
    (EV / "provenance" / "SHA256SUMS.txt").write_text("\n".join(sums_lines) + "\n")
    print(json.dumps({"ok": ok, "failed": [k for k, v in checks.items() if not v["pass"]],
                      "vendor_ok": {k: (v[0] if isinstance(v, tuple) else v) for k, v in {}}},
                     ensure_ascii=False, indent=1))
    print("PROVENANCE_R0406_OK" if ok else "PROVENANCE_R0406_FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
