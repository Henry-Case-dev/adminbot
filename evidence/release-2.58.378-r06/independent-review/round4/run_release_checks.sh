#!/usr/bin/env bash
set -u
ROOT=/scratch/worktrees/b09e23f3a1543f6e/R06-e7a271ee676b-6b8640db
OUT=/workspace/adminbot/evidence/review-source-inputs-r06/round4
BASE=08a7af46d6b45f15c4cd11cda49784a2917b62df
cd "$ROOT" || exit 1
echo "candidate=$(git rev-parse HEAD)"
echo "base=$BASE"
if git merge-base --is-ancestor "$BASE" HEAD; then echo "base_ancestor=yes"; else echo "base_ancestor=no"; fi
echo "status=$(git status --porcelain | wc -l) changed_entries"
if git diff --check "$BASE"..HEAD; then echo "diff_check=clean"; else echo "diff_check=dirty"; fi
echo "changed_files=$(git diff --name-only "$BASE"..HEAD | wc -l)"
echo "permsoc_changed=$(git diff --name-only "$BASE"..HEAD | grep -cE '^(handlers/(kostik|alan|slavik|war_alert|slava_presence|dead_page_delete)|services/(mimic_relay|goodmorning_relay))' || true)"
echo "prompt_files_changed=$(git diff --name-only "$BASE"..HEAD | grep -cE '^services/(chat_prompts|checkup_prompts|dream_prompts|factcheck_prompts|lore_prompts|mca_expression|nostalgia_prompts|prompt_registry|prompt_style_blocks|summary_prompts|youtube_prompts)\.py$' || true)"
echo "initiative_files_changed=$(git diff --name-only "$BASE"..HEAD | grep -cE '^services/(initiative_observer|mca_intents|direct_l1|publication_coordination)\.py$' || true)"
echo "shop_private_window_files=$(git diff --name-only "$BASE"..HEAD | grep -cE 'shop_(panel|moderation_intake|panel_store)|private.window|addressee_resolution' || true)"
python3 - "$ROOT" <<'PY'
import subprocess, sys, py_compile, pathlib
root=pathlib.Path(sys.argv[1]); base='08a7af46d6b45f15c4cd11cda49784a2917b62df'
files=[p for p in subprocess.check_output(['git','diff','--name-only',base+'..HEAD'],cwd=root,text=True).splitlines() if p.endswith('.py')]
errs=[]
for f in files:
    try: py_compile.compile(str(root/f), doraise=True)
    except Exception as e: errs.append((f,str(e)))
print('python_compiled=%d errors=%s' % (len(files), errs))
PY
