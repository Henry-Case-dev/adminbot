# Release 2.58.264 state (devops)

- started: 2026-11-28T10:54:54.2093601+12:00
- base: 4cdd72e17 (2.58.263, product ed935443e)
- candidate product: c55b0ddb4
- canonical planning checkout: C:\Code\Python\adminbot (master) HEAD a4c173874
- candidate worktree: C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\fct-s1-contract-gaps-6dbeac6fd052-acab852e @ b614f3fdb

- release worktree: C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\fc-trust-01-release-2-58-264-9e8881c13450-6016f8f0 (branch release/2.58.264 @ 4cdd72e17), registered

- ASSEMBLED: product 0118dc081, bump c531aab1e, evidence c67683dd6 (HEAD), pushed origin/release/2.58.264
- tests: 27 / 191 / 62 passed; registry 668; bump 29/34 nonver=0; DDL 0; routes b8f63355

- DEPLOYED: prod HEAD c67683dd6 @ 2026-11-27T23:01:08Z, version 2.58.264, settings 558 md5 unchanged, user_version 49, routes b8f63355, IMPORT_OK, chown 48 paths, unreadable=0
- next: journal window to ~23:13Z, then disk+rollback dry-run+effective flag

- COMPLETE: journal 13.1min 0 5xx/0 traceback, rollback dry-run rc=0, disk 43G/55%, cleanup 0, effective flags recorded, release gate recorded (map rebind pending)
- evidence: assembly.md sha256 50722992a0f4fdb4f0abf8eeb34f16f5522b7f385ee42b37d2d1918c3c2b3c7f; planning commit 682730f2d; release branch tip c87a8a7e4

