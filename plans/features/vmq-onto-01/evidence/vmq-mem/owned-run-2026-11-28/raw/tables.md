| сценарий | rows | доставленные годы | coverage | precision | old ≤2025 | period vector_leg | vector_rows | knn_ms | base_ms | embed | ids_sha256 |
|---|---:|---|---:|---:|---:|---|---:|---:|---:|---:|---|
| A1_creative_auto | 10 | {2026: 10} | 0.25 | 0.10 | 0 | — | — | — | 3233 | 1 | `4fc8866eff11f527` |
| A1_creative_historical | 10 | {2023: 1, 2026: 9} | 0.50 | 0.20 | 1 | ok | 22 | 1057 | 1886 | 1 | `3eaa3a864ea4116e` |
| A1P_plain_auto | 10 | {2026: 10} | 0.25 | 0.60 | 0 | — | — | — | 1400 | 1 | `e0fb001ce8adbf4c` |
| A1P_plain_historical | 10 | {2023: 1, 2026: 9} | 0.50 | 0.70 | 1 | ok | 24 | 1061 | 1976 | 1 | `c6dcb0ecccfbe011` |
| B_retell_historical | 10 | {2025: 1, 2026: 9} | 0.40 | None | 1 | ok | 31 | 979 | 1432 | 1 | `b9cee0ae14484a6a` |
| C_person_auto | 10 | {2026: 10} | 0.20 | 1.00 | 0 | — | — | — | 1455 | 1 | `76befe11f776ba53` |
| C_person_historical | 10 | {2025: 1, 2026: 9} | 0.40 | 1.00 | 1 | ok | 30 | 1044 | 1307 | 1 | `3ddb94d0c2b37249` |
| C_person_dative_auto | 10 | {2026: 10} | 0.20 | 0.90 | 0 | — | — | — | 1335 | 1 | `495d2820d9d51245` |
| D_conflict_2025 | 10 | {2025: 10} | 0.33 | 0.90 | 10 | ok | 30 | 1021 | 1278 | 1 | `181702d569ae5b72` |
| E_views_years_historical | 10 | {2025: 1, 2026: 9} | 0.40 | 0.50 | 1 | ok | 30 | 1163 | 1884 | 1 | `6304df70798585a6` |
| NEG_control | 10 | {2024: 1, 2026: 9} | 0.50 | 0.00 | 1 | ok | 28 | 1054 | 1628 | 1 | `9b2388e663ebab05` |
| RX1_plain_historical | 10 | {2023: 1, 2026: 9} | 0.50 | 0.30 | 1 | ok | 29 | 4570 | 1594 | 1 | `0c331f896d64738f` |
| RX2_person_historical | 10 | {2025: 1, 2026: 9} | 0.40 | 1.00 | 1 | ok | 31 | 1222 | 2019 | 1 | `503b9f23dcd86e16` |
| RX3_conflict_2025 | 10 | {2025: 10} | 0.33 | 0.80 | 10 | ok | 30 | 1206 | 1515 | 1 | `8762de407ed9f772` |

| сценарий | Builder cov → Reviewer cov | Builder prec → Reviewer prec | Builder old → Reviewer old |
|---|---|---|---|
| A1_creative_auto | 0.25 → 0.25 | 0.10 → 0.10 | 0 → 0 |
| A1_creative_historical | 0.50 → 0.50 | 0.20 → 0.20 | 1 → 1 |
| A1P_plain_auto | 0.25 → 0.25 | 0.30 → 0.60 | 0 → 0 |
| A1P_plain_historical | 0.50 → 0.50 | 0.40 → 0.70 | 1 → 1 |
| B_retell_historical | 0.40 → 0.40 | null → null | 1 → 1 |
| C_person_auto | 0.20 → 0.20 | 0.60 → 1.00 | 0 → 0 |
| C_person_historical | 0.20 → 0.40 | 0.50 → 1.00 | 0 → 1 |
| C_person_dative_auto | 0.60 → 0.20 | 0.40 → 0.90 | 3 → 0 |
| D_conflict_2025 | 0.33 → 0.33 | 0.50 → 0.90 | 10 → 10 |
| E_views_years_historical | 0.40 → 0.40 | 0.60 → 0.50 | 1 → 1 |
| NEG_control | 0.50 → 0.50 | 0.00 → 0.00 | 2 → 1 |