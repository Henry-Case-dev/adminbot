# Provenance — 2.58.389 VMQ S-03 integration

- production base: d088d821ee7b621361e493c21b9935631282b869 (2.58.388 release branch) / deployed 47aae425097ec22ed9a3a428ad1f891c8c982e87
- VMQ reviewed branch: 55f1fb4d356079779a520074834abe1adb59f971 (fix c3fc817e8d51c8c5722ffd3b49cdabb0cc7ca0d0)
- integration merge: 951c13e3d9d2c1a0d4f6f40c4d5279dbbee53878
- release metadata commit: 4d5fe6272914036b81c54cd273975c3013da478f

## Changed product/test file blobs vs production base
- services/database.py  d3104c3ab21daa5ef331f6a41dcb20083fc326bc
- services/mca_events.py  4cfeab5c4714819b8a69856a9ce4eaa9f5f0926f
- services/mca_exploration.py  148330dfbd9c4f061c352d917b28e2ace8e38bbd
- services/status_service.py  ae4f80a1b69b8fe360b5ddf0266dd136a6944424
- tests/test_lp_combined_integration_01.py  4207ec24b3f0c30ebe265e62c67a6b46b9852d40
- tests/test_r04_04_qrng_matrix.py  a82dc340339bbf7a5e8cc48d7333ceb7a4586d9e
- tests/test_vmq_s03_run_funnel.py  6b918971affb0015cb9d6c9e16469a7efffc91db

## Protected paths diff count vs base (prompts/personality/permsoc/web/handlers/AGENTS)
0
