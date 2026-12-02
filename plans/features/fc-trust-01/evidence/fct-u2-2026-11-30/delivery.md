# FCT-192 S4/U2 production delivery evidence

Date: 2026-11-30
Target: `root@192.255.209.205:/var/www/admin_bot`

## Candidate and delivery identity

- Approved candidate: `30ec9a024c5e80170ae6c2702481c82a9873aaa4`
- Candidate parent: `d483b98f930cb9f2e3c7bcabe4602b85b730ba93`
- Original production baseline: `04b8486f64b98bee5fd20dd767172add2ea4e96c`
- Candidate tree: `a66a41c09efb6250de9930891f9ba4da9d36c56f`
- Remote ref fetched: `refs/heads/release/2.58.276` -> exact candidate
- Production branch label: `release/2.58.275` (unchanged)
- APP_VERSION: `2.58.276`
- Fast-forward: completed from baseline; no checkout/reset/force operation
- Deployed paths: `services/factcheck_service.py`, `tests/test_fc_trust_relation_binding.py`, and bounded FCT evidence files

## Runtime proof

- Unit: `ActiveState=active`, `SubState=running`, `NRestarts=0`
- Local `/healthz`: HTTP success, `{"status":"ok","version":"2.58.276"}`
- Public `/healthz`: HTTP success, `{"status":"ok","version":"2.58.276"}`
- SQLite: `user_version=50`, `tables=131`, `quick_check=ok`
- PostgreSQL read-only snapshot after restart: `bot_settings=559`,
  `chat_profiles=3`, public tables `30`, migration tables `none`
- Migration surface in candidate diff: none; no migration/DDL command ran
- FCT deterministic fixture: `45 passed in 2.28s`, exit `0`, no live chats/network,
  pytest cache disabled
- Journal error check after restart: no entries (`journalctl -u admin_bot -p err`)

## Preservation and disk

- Cache path: `.cache/python-entrypoints/81a1d483c70ea78a45c3ee5a1dfa027a30e0067107bedecfcdba1448582c5963`
- Cache before: `64769:798663:999:987:600:23003:1795935540:1:regular file`
- Cache after: `64769:798663:999:987:600:23003:1795935540:1:regular file`
- Cache SHA256 before/after:
  `d45f845dc069bfbbad7e26e65f981e9322b4f52e68129d619824f1a006bde0ac`
- Free disk before mutation: `43,739,768 KB`
- Free disk after checks/cleanup: `43,748,900 KB`
- Disk audit: exit `0`; total inspected `20,400,595,685` bytes
- Disk cleanup: `--apply`, keep=2 policy, exit `0`, `deleted=0`, `bytes_freed=0`,
  `errors=0`
- Cleanup removed no cache or delivery-created artifact

## Settings and rollback

- Versioned config-data aggregate SHA before/after:
  `5e7b18ed1ce4da4599e9b80ad3448106d6c141bcafbf663300b50ac4c1ac2956`
- Post-restart read-only `bot_settings` SHA256:
  `105c5729485ed7132406ee9f701854673b380ce98f17c23a8d2abf5e6b7f35a7`
- Post-restart read-only user-settings (`chat_profiles`) SHA256:
  `e3442c3cbf86e4d3fa3109ee3dd6b80643ba470cf1e0449b70266222df5df656`
- Limitation: the pre-mutation PostgreSQL service environment was not exposed to
  the preflight process, so a before/after PostgreSQL row-hash comparison is not
  claimed. The post snapshot was read-only and no settings write was performed.
- Rollback readiness: baseline object exists as a commit and is an ancestor of
  the deployed candidate; code-only rollback target is ready.

## Changed-file hashes

- `services/factcheck_service.py`:
  `38a86dd902e0172d0f8a7f2648af7a10b486ae885fad52f865feb56d76c8d583`
- `tests/test_fc_trust_relation_binding.py`:
  `a4294225fd3d2a9f8cc347997b42bcf3b5eb2933e41b36101df1ad0897f071ee`
