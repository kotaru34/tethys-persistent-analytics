# Tethys Persistent Analytics

Native lifetime usage and GPU energy accounting for Open WebUI. Chat deletion must not erase usage history.

**Development preview — not ready for deployment.** Target: Open WebUI v0.14.0. No production data or secrets belong in this repository.

## What's in this repository
- CP01: transactional SQLite message-metadata retention and independent generation-event observer.
- CP02: NVML counter/power sampling, independent minute rollups, request spans, configurable idle baseline, concurrent-account allocation, and native Settings / Usage and Admin / Analytics source overlay using upstream UsageChart.
- CP03: offline legacy token cutover, separate lifetime chat projection, generation capture and native usage/analytics query overlay. Historical token counts are frozen; new measured generation events do not double count later message updates.
- No chat text, attachments, tool arguments or tool results are deliberately persisted by these analytics modules.
- SQLite preview; production DB engine, PostgreSQL support, authenticated reset, full server integration and real GPU acceptance remain pending.

## Development tests

```sh
python -m pip install 'SQLAlchemy>=2.0,<2.1' aiosqlite
python -m unittest discover -s tests -v
python patch_v2.py /path/to/owui-v0.14.0 /path/to/new-overlay
PYTHONPATH=. python tests/native_overlay_smoke.py /path/to/new-overlay
```

Source overlays refuse unknown upstream file hashes. Never patch a live running container. See [retention design](docs/RETENTION.md), [cutover](docs/CUTOVER.md), [energy design](docs/ENERGY.md) and [energy deployment preview](docs/DEPLOYMENT-ENERGY.md).
