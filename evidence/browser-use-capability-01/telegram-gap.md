# Live Telegram «Тестовая» gap

The canonical test chat ID is defined in `config/test_environment.py` and the
existing `tools/telegram_e2e` harness was checked but no authorized browser
runner was listening in this environment:

```
python -m tools.telegram_e2e.gateway_cli status
-> ok=false, code=network_unavailable, reason=endpoint_stale
   ("the runner endpoint published by browser_gateway serve has no listener")
```

No authorized Telegram test profile or interactive Telegram Web session is
available to this container, so no live message was sent to «Тестовая» and no
live Telegram delivery is claimed. The existing virtual Telegram transport
(fake Bot API, preserving messages/media/outbound history) was used by the
deterministic and real-model populated simulator tests; `send_media` delivery
of real valid PNG/JPEG screenshot bytes was verified through the existing
`media_send` path. All live test messages remain preserved whenever the
canonical authorized runner is available.
