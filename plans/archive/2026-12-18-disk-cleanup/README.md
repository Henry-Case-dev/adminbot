# P0 disk cleanup in Docker — 2026-12-18

## Result

- `/dev/sdf` (contains `/scratch`, `/home/node`, overlay): **~389 GiB used → 50 GiB used** (907 GiB free, 6%).
- `/dev/sdd` (`/workspace`): **~180 GiB used → 6.9 GiB used** (949 GiB free, 1%).
- Logical space freed inside the container: **~510 GiB**.
- Physical Windows free space can remain low until the Docker/WSL VHDX is compacted on the host; see owner command block below. Docker build cache (~11 GB) also requires host Docker access.

## What occupied space

- Hundreds of full git worktrees (many ~1 GiB each: repository checkout includes the tracked `plans/` and `evidence/` trees) created for tasks/reviews and never retired: 247 clean worktrees plus old `.review-*`/`.evidence-*`/`.p0-deploy-evidence` worktrees.
- `/scratch/runs` had accumulated 202 entries (~75 GiB) of completed test/probe outputs.
- `/scratch/temp` had old caches/probes/pycache (~3.3 GiB remained after cleanup and was intentionally retained: active agent temp, old recovery-lab evidence, other-project scratch with unknown ownership).
- No large deleted-open files were found; Chromium memfd and tiny temp files were irrelevant.

## Cleaned / preserved

Removed confirmed disposable data only:

- 247 clean git worktrees whose commits are preserved in repository refs, all `.evidence-*`/`.p0-deploy-evidence` worktrees, 7 remaining review worktrees (untracked review artifacts archived at `plans/archive/review-artifacts-20261218/`, 5.1 MiB), and 10 misc clean worktrees.
- Emptied `/scratch/runs` (202 entries).
- Removed old `/scratch/temp` caches/probes and old OpenCode worktree copies.

Preserved:

- main checkout and source, uncommitted changes of preserved worktrees, dirty worktrees with unique untracked evidence;
- `plans/workflow.db` + sidecars, assignments, focus, OpenCode session DB/history (`~4.3 GiB`), profiles/credentials/config;
- OpenViking volume (`14.18 MB`) and production/user data;
- canonical specs and active evidence (`/workspace/adminbot/evidence` ~1.5 GiB remains).

## OpenViking diagnosis

Inside this container:

- `opencode mcp list` → `✗ openviking failed: getaddrinfo EAI_AGAIN openviking`;
- `getent hosts openviking` fails; `/etc/hosts` has no entry;
- no `/var/run/docker.sock` and no `docker` CLI in the container;
- OpenViking volume is only ~14.18 MB, so disk-full is not demonstrated inside the container; host Docker state/logs are required.
- Other MCP servers (browseruse, context7, duckduckgo, exa, filesystem, memory, playwright, sequential-thinking) are connected.

The owner action block below checks the actual container state/logs and starts it after freeing host disk; no volume deletion or host isolation change is proposed.

## Harness cleanup gap and prepared patch

Prepared here (not applied to read-only `/etc/opencode`):

- `workflow_housekeeping.py.new`
- `hygiene.mjs.new`
- `test_workflow_housekeeping.py.new`
- `workflow-housekeeping-auto-cleanup.patch`

Gaps found:

1. Automatic `sweep-closed` only checked opted-in `probe`/`temp` runs. It never retired worktrees, so clean integrated task/review checkouts accumulated indefinitely.
2. `continuation-guard/hygiene.mjs` skipped `sweep-closed` entirely when the project had no `runs/` or `temp/` directory, even if worktrees existed.
3. `LEAN_DOCKER=1` rejected every `--apply`, including the scoped automatic `sweep-closed`; automatic cleanup therefore failed silently in this Docker environment.
4. Legacy unregistered `.review-*` worktrees under the repository and review/evidence worktrees under managed worktree roots had no automatic lifecycle retirement.

Minimal deterministic patch:

- `sweep-closed` additionally retires only **clean, idle, integrated-HEAD** worktrees under managed `WorkspaceData/worktrees` or repository-local `.review-*`/`.evidence-*`/`.p0-deploy-evidence` paths.
- Registered worktrees are eligible only when their registered unit is in the canonical closed unassigned task IDs; worktree paths referenced by active `plans/workflow.db` assignments are protected.
- Dirty/untracked files, non-cache ignored data (e.g. `var/`, DBs, secrets), unique/unmerged commits, in-use paths (strict `/proc` process scan), symlink/redirect paths and untagged/unmanaged locations are retained. No `--force`, no branch deletion.
- `hygiene.mjs` calls the sweep whenever the workspace exists, so worktree cleanup still runs without project runs/temp folders.
- In `LEAN_DOCKER=1`, only `sweep-closed --apply` is permitted (its protections above), while other destructive manual commands remain rejected.
- Regression tests added; isolated copy validation: `Ran 32 tests ... OK`.

Installation by owner (global harness config, backup first):

```bash
cp /etc/opencode/tools/workflow_housekeeping.py{,.bak}
cp /etc/opencode/tools/test_workflow_housekeeping.py{,.bak}
cp /etc/opencode/plugins/continuation-guard/hygiene.mjs{,.bak}
cd /etc/opencode && patch -p1 < /workspace/adminbot/plans/archive/2026-12-18-disk-cleanup/workflow-housekeeping-auto-cleanup.patch
```

(If the harness files are read-only, adjust permissions or copy `*.new` into place after review; do not remove the backup until the next workflow boundary is verified.)

## Owner-side host commands (PowerShell on Windows, when safe)

Run when agents are idle/stopped; preserve all Docker volumes and credentials.

```powershell
# 1) Inspect Docker disk usage and OpenViking container state/logs
docker system df
$ov = docker ps -aq --filter "name=openviking"
docker inspect --format "{{.Name}} status={{.State.Status}} exit={{.State.ExitCode}} error={{.State.Error}}" $ov
docker logs --tail 200 $ov
docker start $ov
docker ps -a --filter "name=openviking"

# 2) Remove only unused Docker build cache (~11 GB); do not use prune --volumes
docker builder prune

# 3) Inspect Docker/WSL virtual disks before compaction (do not delete/rename)
Get-ChildItem "$env:LOCALAPPDATA\Docker\wsl" -Recurse -Filter *.vhdx |
  Select-Object FullName, Length

# 4) After safely closing Docker Desktop/stopping WSL (owner decision),
# compact the actual Docker data vhdx reported above:
#   wsl --shutdown
#   Optimize-VHD -Path "<path-from-step-3>" -Mode Full
# If Optimize-VHD is unavailable, use diskpart -> select vdisk file="<path>" -> compact vdisk.
# Reopen Docker Desktop and verify docker system df, WSL/container health, and free space on C:.
```
