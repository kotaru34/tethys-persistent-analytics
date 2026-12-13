# Tethys Persistent Analytics

Native lifetime usage and GPU energy accounting for Open WebUI. Chat deletion must not erase usage history.

**Development preview — not ready for deployment.** Target: Open WebUI v0.14.0. No production data or secrets belong in this repository.

## What's in this repository
- CP01: transactional SQLite message-metadata retention, independent generation-event observer, and version-guarded patch for existing usage aggregates. The generation observer is not yet enabled and the legacy/native token counters are not yet reconciled.
- GPU energy: NVML counter/power sampling, independent minute rollups, request spans, configurable idle baseline, concurrent-account allocation, and native Settings / Usage and Admin / Analytics source overlay using upstream UsageChart.
- No chat text, attachments, tool arguments or tool results are deliberately persisted by these analytics modules.
- SQLite preview; production DB engine, PostgreSQL support, authenticated reset, full upstream integration and real GPU acceptance remain pending.

## Development tests

```sh
python -m pip install 'SQLAlchemy>=2.0,<2.1'
python -m unittest discover -s tests -v
python patch_source.py /path/to/owui-v0.14.0 --output ./preview-overlay
python -m energy.patch_native /path/to/owui-v0.14.0 ./energy-overlay
```

Source overlays refuse unknown upstream file hashes. Never patch a live running container. See [retention design](docs/RETENTION.md), [energy design](docs/ENERGY.md) and [energy deployment preview](docs/DEPLOYMENT-ENERGY.md).
