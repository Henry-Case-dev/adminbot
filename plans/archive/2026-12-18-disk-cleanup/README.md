# P0 disk cleanup — 2026-12-18 (inside Docker)

## Result

- Before: `/dev/sdf` (`/scratch`, `/home/node`) 389G used; `/dev/sdd` (`/workspace`) 180G used.
- After: `/dev/sdf` 50G used (907G avail, 6%); `/dev/sdd` 6.9G used (949G avail, 1%).
- Freed inside the accessible Linux environment: ~512 GiB logical (≈500 GiB). Host Windows physical free space will only grow after WSL/Docker VHDX compaction (owner-side block below).
- Preserved: `/workspace/adminbot` source, `.git`, canonical `plans/workflow.db` and queue/assignments, OpenCode history `/home/node/.local/share/opencode`, OpenViking volume (not touched), credentials/config, canonical specs and active evidence, dirty worktrees containing unique evidence, production data.

## What occupied the space

1. `/scratch/worktrees` and repo-local `.review-*`: 247+ clean old worktrees, each a full ~1.1–1.5G checkout because the repo tracks large `plans/` and `evidence/` trees. Removed clean/duplicate worktrees; 7 review worktrees had untracked artifacts archived at `plans/archive/review-artifacts-20261218/` (5.1 MB) before removal. Remaining dirty worktrees with unique untracked evidence were intentionally kept, as were active builder/release worktrees (`IDENTITY-MEDIA-364`, `NOSTALGIA-364`).
2. `/scratch/runs`: 202 old agent test/simulation entries (~75G). Verified as completed disposable/retained test scratch (canonical evidence remains in `evidence/`), removed. `/scratch/runs` is now empty.
3. `/scratch/temp`: old caches/probes/Playwright/pytest/opencode scratch and duplicates removed; active session scratch and unrelated project scratch retained.
4. `/home/node/.local/share/opencode` (4.3G), `/workspace/adminbot/.git` (2.2G), canonical `evidence/` (1.5G), `plans/` (747M) and `/scratch/temp/intelligence` (2.4G) are protected and kept.
5. Root cause of re-accumulation: automatic `sweepClosedScratch` only scanned `runs/temp` for explicit `--discard-on-close` markers; it never swept worktrees or repo `.review-*` trees. In addition, `workflow_housekeeping.py` rejects every `--apply` command when `LEAN_DOCKER=1` (always set in this container), so automatic maintenance was returning an error instead of cleaning anything. `epic-close`/`unit-close` remain manual and were not run at every task closure.

## OpenViking

- Inside container: `opencode mcp list` reports `openviking failed: getaddrinfo EAI_AGAIN openviking`; `getent hosts openviking` fails; no `/var/run/docker.sock` and no `docker` CLI.
- Docker MCP URL is `http://openviking:1933/mcp` (from existing config; no secrets printed). The failure is container-name/DNS resolution (container not running or not attached to this network), not an observable container-side storage-full condition. OpenViking volume is small (14.18 MB per owner-side observation), so it was not the disk consumer and was not touched.
- Host-side inspection/restart (PowerShell with Docker access; run on host, not inside container):

```powershell
docker ps -a --filter "name=openviking"
docker inspect -f '{{.Name}} status={{.State.Status}} exit={{.State.ExitCode}} err={{.State.Error}} started={{.State.StartedAt}} finished={{.State.FinishedAt}}' (docker ps -aq --filter "name=openviking")
docker logs --tail 200 (docker ps -aq --filter "name=openviking")
# If it exited due to a transient/stopped state and config is unchanged:
docker start (docker ps -aq --filter "name=openviking")
# Then verify from container:
# opencode mcp list   -> openviking should be connected
```

If `docker inspect` shows OOM/exit code or missing network membership, inspect `docker inspect` network settings and compose project before restarting; do not delete the OpenViking volume.

## Host-side disk/VHDX cleanup (owner)

The Linux filesystem now has ~950G free on both mount points' backing VHDX files, but Windows does not reclaim VHDX capacity automatically. Close/stop idle Docker Desktop and WSL work before compaction, then run in an elevated PowerShell (adjust Docker/WSL distro/VHDX path to the actual installed path):

```powershell
# Read-only inventory:
docker system df
wsl -l -v

# Reclaim Docker build cache and unused images only (preserves all named volumes):
docker builder prune --all
docker image prune

# Optionally trim free space inside WSL filesystems, then compact the VHDX
# (only after Docker Desktop/WSL are stopped; choose the real VHDX path(s)):
wsl --shutdown
$vhd = "C:\Users\$env:USERNAME\AppData\Local\Docker\wsl\data\ext4.vhdx"  # verify actual path first
Optimize-VHD -Path $vhd -Mode Full                                   # Hyper-V module
# Alternative if Hyper-V cmdlet is unavailable:
# diskpart
#   select vdisk file="C:\path\to\ext4.vhdx"
#   attach vdisk readonly
#   compact vdisk
#   detach vdisk
#   exit
```

Verify with `docker system df`, `wsl -l -v`, and Windows free space. Docker build cache was 10.99 GB on the host; VHDX compaction can recover the ~500 GiB deleted inside the Linux container.

## Prepared automatic-maintenance patch (global `/etc/opencode` is read-only from container)

Files in this directory:

- `workflow_housekeeping.py.new` — patched `/etc/opencode/tools/workflow_housekeeping.py`.
- `hygiene.mjs.new` — patched `/etc/opencode/plugins/continuation-guard/hygiene.mjs`.
- `test_workflow_housekeeping.py.new` — patched `/etc/opencode/tools/test_workflow_housekeeping.py` (2 new regression tests).
- `workflow-housekeeping-auto-cleanup.patch` — unified diff for all three files.

Changes:

1. `sweep-closed` also sweeps **worktrees** at existing workflow DONE/begin boundaries:
   - registered worktrees whose unit is in the canonical closed/unassigned task IDs;
   - unregistered legacy review/evidence worktrees only under repo `.review-*`/`.evidence-*`/`.p0-deploy-evidence*` and managed `WorkspaceData/worktrees`;
   - skips active workflow assignments (read-only `plans/workflow.db`), open registered units, in-use paths (strict process scan), dirty/untracked files, non-cache ignored files (e.g. `var/`, local DBs), and commits not integrated into project `HEAD` (unique/unmerged branches kept);
   - never uses `--force`, never deletes branch/refs; removes only known regenerable ignored caches (`.pytest_cache`, `__pycache__`, etc.); retains unknown data and unsafe/symlinked paths.
2. `hygiene.mjs` calls `sweep-closed` even when no project `runs/temp` subfolder exists, so managed/review worktrees are considered.
3. `LEAN_DOCKER=1` no longer blocks the tightly scoped automatic `sweep-closed --apply` (all other manual destructive `--apply` commands remain rejected in Docker as before).
4. Regression tests added for registered/unregistered clean worktrees, open-unit protection, dirty/ignored data retention, cache-only cleanup, and Docker scoped sweep. Validation on an isolated copy: `32 tests ... OK` (`env -u LEAN_DOCKER -u OPENCODE_WORKSPACE_DATA python3 -m unittest -q test_workflow_housekeeping`).

Apply from the host/owner side (container cannot write `/etc/opencode`):

```bash
cd /etc/opencode
patch -p1 < /workspace/adminbot/plans/archive/2026-12-18-disk-cleanup/workflow-housekeeping-auto-cleanup.patch
# or copy the *.new files over the corresponding files
python3 -m unittest -q tools/test_workflow_housekeeping.py   # run with LEAN_DOCKER/OPENCODE_WORKSPACE_DATA unset for local suite
```

The patch does not delete anything by itself; cleanup occurs only through existing workflow lifecycle boundaries with the safety checks above.
