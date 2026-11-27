"""RED proof + mutation harness for FCT-S2-TARGET.

Runs:
  1. base-red: restore the deployed-SHA sources, run the new contract tests.
  2. one mutation at a time on the fixed tree, run the targeted tests, expect
     a failure; always revert via `git checkout -- <file>`.

Writes .fct_evidence/red_base.txt, .fct_evidence/mutations.json and
.fct_evidence/mutations.txt.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = r"C:\Code\Python\adminbot\.venv\Scripts\python.exe"
BASE = "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c"
EVID = ROOT / ".fct_evidence"

SOURCE_FILES = [
    "handlers/factcheck.py",
    "services/factcheck_service.py",
    "services/factcheck_orchestrator.py",
]

TESTS = "tests/test_fc_trust_target.py"
T = "tests/test_fc_trust_target.py::"


def run(nodes, timeout=600):
    proc = subprocess.run(
        [PY, "-m", "pytest", *nodes, "-q", "-p", "no:cacheprovider", "-rf",
         "--no-header"],
        cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    out = (proc.stdout or "") + (proc.stderr or "")
    failed = [line.split(" ")[1].split(" - ")[0]
              for line in out.splitlines()
              if line.startswith(("FAILED ", "ERROR "))]
    return proc.returncode, out, failed


def _read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def _write(path, content):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(content)


def git(*args):
    subprocess.run(["git", *args], cwd=ROOT, check=True,
                   capture_output=True, text=True)


def restore(files):
    git("checkout", "HEAD", "--", *files)


def base_red():
    git("checkout", BASE, "--", *SOURCE_FILES)
    try:
        code, out, failed = run([TESTS])
    finally:
        restore(SOURCE_FILES)
    (EVID / "red_base.txt").write_text(out, encoding="utf-8")
    passed = [line for line in out.splitlines() if "passed" in line]
    return {"returncode": code, "failed_node_ids": failed,
            "summary": passed[-1] if passed else "",
            "failed_count": len(failed)}


MUTATIONS = [
    {
        "id": "M1",
        "row": "FCT-106",
        "what": "identity from display name instead of user_id",
        "file": "services/factcheck_service.py",
        "old": ('        else:\n'
                '            identity_kind = "chat_participant"\n'
                '            identity_uid = int(participant_uid)'),
        "new": ('        else:\n'
                '            identity_kind = "public_user"\n'
                '            identity_uid = None'),
        "nodes": [T + "TestIdentity::test_participant_identity_is_uid_not_display_name"],
    },
    {
        "id": "M2",
        "row": "FCT-104/FCT-701",
        "what": "album resolved only from the first-element caption buffer",
        "file": "services/factcheck_service.py",
        "old": "    if not carriers and media_group_id:",
        "new": ('    if media_group_id:\n'
                '        _buffered = get_media_group_caption(str(media_group_id))\n'
                '        carriers = ([(None, "caption", str(_buffered).strip())]\n'
                '                    if _buffered else [])\n'
                '    if not carriers and media_group_id:'),
        "nodes": [T + "TestClaimSegments::test_repeated_thesis_collapses_to_one_segment",
                  T + "TestAlbumCarrier::test_reply_to_first_element_caption_on_third_is_checked"],
    },
    {
        "id": "M2b",
        "row": "FCT-022",
        "what": "reply to album element 1 while caption sits on element 3",
        "file": "services/factcheck_service.py",
        "old": ('        if row_caption:\n'
                '            carriers.append((row_id, "caption", row_caption))'),
        "new": ('        if row_caption and row_id == tg_id:\n'
                '            carriers.append((row_id, "caption", row_caption))'),
        "nodes": [T + "TestAlbumCarrier::test_reply_to_first_element_caption_on_third_is_checked"],
    },
    {
        "id": "M3",
        "row": "FCT-103",
        "what": "hint text used as the thesis (no antecedent resolution)",
        "file": "handlers/factcheck.py",
        "old": "    if not target_text or irrelevant or referential:",
        "new": "    if not target_text or irrelevant:",
        "nodes": [T + "TestReferentialHint::test_hint_resolves_to_structural_original_not_decoy"],
    },
    {
        "id": "M4",
        "row": "FCT-701",
        "what": "segment dedup removed",
        "file": "services/factcheck_service.py",
        "old": '        key = _norm_claim(value)\n',
        "new": '        key = f"{element_id}:{source}:{value}"\n',
        "nodes": [T + "TestClaimSegments::test_repeated_thesis_collapses_to_one_segment"],
    },
    {
        "id": "M5",
        "row": "FCT-701",
        "what": "distinct theses merged into one segment",
        "file": "services/factcheck_service.py",
        "old": '        key = _norm_claim(value)\n',
        "new": '        key = _norm_claim(value)[:14]\n',
        "nodes": [T + "TestClaimSegments::test_distinct_theses_stay_separate"],
    },
    {
        "id": "M6",
        "row": "FCT-104",
        "what": "vision_failed suppresses the text claim",
        "file": "handlers/factcheck.py",
        "old": "    target_text = publication.text\n",
        "new": ('    target_text = publication.text\n'
                '    if publication.media.vision_failed:\n'
                '        target_text = ""\n'),
        "nodes": [T + "TestAlbumCarrier::test_forward_caption_checked_when_vision_fails"],
    },
    {
        "id": "M7",
        "row": "FCT-105",
        "what": "pending media treated as no thesis",
        "file": "handlers/factcheck.py",
        "old": ('    if publication.has_image and media.image_not_analyzed:\n'
                '        return random.choice(FACTCHECK_IMAGE_PENDING_PHRASES)'),
        "new": ('    if publication.has_image and media.image_not_analyzed:\n'
                '        return random.choice(FACTCHECK_IMAGE_NO_CLAIM_PHRASES)'),
        "nodes": [T + "TestPendingMedia::test_pending_media_without_text_defers"],
    },
    {
        "id": "M8",
        "row": "FCT-103",
        "what": "target chosen by tg proximity/topic only (structural link dropped)",
        "file": "handlers/factcheck.py",
        "old": "            reply_to_tg_id=publication.reply_to_tg_id,",
        "new": "            reply_to_tg_id=None,",
        "nodes": [T + "TestReferentialHint::test_hint_resolves_to_structural_original_not_decoy"],
    },
    {
        "id": "M9",
        "row": "FCT-106",
        "what": "chat context text passed as the claim",
        "file": "handlers/factcheck.py",
        "old": "            target_text = probe.claim.text\n",
        "new": "            target_text = probe.feed or probe.claim.text\n",
        "nodes": [T + "TestReferentialHint::test_hint_resolves_to_structural_original_not_decoy"],
    },
    {
        "id": "M10",
        "row": "FCT-022/101/103/701",
        "what": "v2 re-resolves the target on its own (temporal differs)",
        "file": "services/factcheck_orchestrator.py",
        "old": "    if publication is None:\n        publication = await resolve_claim_publication(",
        "new": "    if publication is None or True:\n        publication = await resolve_claim_publication(",
        "nodes": [T + "TestFlagParity::test_target_fields_identical_in_both_flag_states"],
    },
    {
        "id": "M11",
        "row": "FCT-105",
        "what": "supersede/cancel of a deferred intent removed",
        "file": "handlers/factcheck.py",
        "old": "    await _supersede_deferred_factcheck(message, target)",
        "new": "    _ = (message, target)  # supersede removed (mutation)",
        "nodes": [T + "TestSingleIngress::test_fresh_request_cancels_deferred_intent_once"],
    },
    {
        "id": "M12",
        "row": "FCT-101/FCT-106",
        "what": "forward author taken from the display string",
        "file": "handlers/factcheck.py",
        "old": '        return row["forward_source"] or None',
        "new": '        return row["forward_source"] or row["author_name"] or None',
        "nodes": [T + "TestIdentity::test_transcription_author_never_from_author_name"],
    },
    {
        "id": "M13",
        "row": "FCT-102",
        "what": "new trigger regex / required word in ingress",
        "file": "handlers/factcheck.py",
        "old": '_FACTCHECK_TRIGGER_RE = re.compile(r"^фактчек\\b", re.IGNORECASE)',
        "new": ('_FACTCHECK_TRIGGER_RE = re.compile(r"^фактчек\\b", re.IGNORECASE)\n'
                '_FACTCHECK_EXTRA_RE = re.compile(r"правда", re.IGNORECASE)'),
        "nodes": [T + "TestIngressUnchanged::test_no_new_trigger_regex_in_ingress"],
    },
]


def main():
    EVID.mkdir(exist_ok=True)
    red = base_red()
    results = []
    lines = ["== RED at base %s ==" % BASE,
             "failed=%d | %s" % (red["failed_count"], red["summary"])]
    lines += ["  " + node for node in red["failed_node_ids"]]
    for mutation in MUTATIONS:
        path = ROOT / mutation["file"]
        original = _read(path)
        if mutation["old"] not in original:
            results.append({**{k: mutation[k] for k in ("id", "row", "what")},
                            "status": "MUTATION_NOT_APPLIED"})
            lines.append("%s %s: MUTATION_NOT_APPLIED" % (mutation["id"],
                                                          mutation["what"]))
            continue
        _write(path, original.replace(mutation["old"], mutation["new"], 1))
        try:
            code, out, failed = run(mutation["nodes"])
        finally:
            _write(path, original)
        killed = code != 0 and bool(failed)
        results.append({
            "id": mutation["id"], "row": mutation["row"],
            "what": mutation["what"], "file": mutation["file"],
            "killed": killed, "failed_node_ids": failed,
            "returncode": code,
        })
        lines.append("%s %s -> %s | failed=%s" % (
            mutation["id"], mutation["what"],
            "KILLED" if killed else "NOT KILLED", failed))
    (EVID / "mutations.json").write_text(
        json.dumps({"base_red": red, "mutations": results}, ensure_ascii=False,
                   indent=2), encoding="utf-8")
    (EVID / "mutations.txt").write_text("\n".join(lines) + "\n",
                                        encoding="utf-8")
    print("\n".join(lines))
    git("status", "--porcelain")


if __name__ == "__main__":
    sys.exit(main())
