# R06 rev2 · before/after baseline probes

Base: `08a7af46d6b45f15c4cd11cda49784a2917b62df`; same synthetic history, controlled time/config.

| Probe | Before (base) | After (candidate) | Fixed |
|---|---|---|---|
| `participant_under_chat_temp` | FAIL | PASS | yes |
| `cache_failure_fresh_fallback` | FAIL | PASS | yes |
| `cache_unavailable_truthful` | FAIL | PASS | yes |
| `summary_l2_active_role` | FAIL | PASS | yes |
| `summary_review_revision_role` | FAIL | PASS | yes |
| `metadata_dedup` | FAIL | PASS | yes |
| `authorial_fallback_pinned_role` | FAIL | PASS | yes |

```json
{
  "participant_under_chat_temp": {
    "before_base": false,
    "after_candidate": true,
    "fixed": true,
    "before_detail": {
      "ok": false,
      "core_has_A": false,
      "core_has_B": true,
      "actual": "ROLE_B_UNIQUE_TEXT"
    },
    "after_detail": {
      "ok": true,
      "core_has_A": true,
      "core_has_B": false,
      "actual": "ROLE_A_UNIQUE_TEXT"
    }
  },
  "cache_failure_fresh_fallback": {
    "before_base": false,
    "after_candidate": true,
    "fixed": true,
    "before_detail": {
      "ok": false,
      "source": "global",
      "has_A": false,
      "fresh_used": false
    },
    "after_detail": {
      "ok": true,
      "source": "temporary",
      "has_A": true,
      "fresh_used": true
    }
  },
  "cache_unavailable_truthful": {
    "before_base": false,
    "after_candidate": true,
    "fixed": true,
    "before_detail": {
      "ok": false,
      "degraded": false,
      "resolution_state": "",
      "source": "global"
    },
    "after_detail": {
      "ok": true,
      "degraded": true,
      "resolution_state": "unavailable",
      "source": "global"
    }
  },
  "summary_l2_active_role": {
    "before_base": false,
    "after_candidate": true,
    "fixed": true,
    "before_detail": {
      "ok": false,
      "count_A": 0,
      "count_B": 0
    },
    "after_detail": {
      "ok": true,
      "count_A": 1,
      "count_B": 0
    }
  },
  "summary_review_revision_role": {
    "before_base": false,
    "after_candidate": true,
    "fixed": true,
    "before_detail": {
      "ok": false,
      "reason": "no_revision_role_layer"
    },
    "after_detail": {
      "ok": true,
      "count_A": 1
    }
  },
  "metadata_dedup": {
    "before_base": false,
    "after_candidate": true,
    "fixed": true,
    "before_detail": {
      "ok": false,
      "reason": "no_reused_request_path"
    },
    "after_detail": {
      "ok": true,
      "count_A": 1,
      "same_system": true
    }
  },
  "authorial_fallback_pinned_role": {
    "before_base": false,
    "after_candidate": true,
    "fixed": true,
    "before_detail": {
      "ok": false,
      "has_B": false,
      "has_A": true
    },
    "after_detail": {
      "ok": true,
      "has_B": true,
      "has_A": false
    }
  }
}
```
