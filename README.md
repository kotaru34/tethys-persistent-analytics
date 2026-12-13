# Tethys Persistent Analytics

Native lifetime usage and GPU energy accounting for Open WebUI. Chat deletion must not erase usage history.

**Development preview — not ready for deployment.** Target: Open WebUI v0.14.0. No production data or secrets belong in this repository.

## Development checkpoints
- CP07: verified snapshots and restore rehearsal, controlled Compose activation, independent systemd GPU collector and read-only health diagnostics.
- CP01: transactional SQLite message-metadata retention and independent generation-event observer.
- CP02: NVML GPU energy sampling, minute rollups, configurable idle baseline, concurrent-account allocation and native energy chart.
- CP03: offline legacy token cutover, lifetime chat projection and native usage/analytics query overlay without double-counting new message usage.
- CP06: PostgreSQL offline migration and native query/capture integration (real PostgreSQL 16 CI), personal GPU attribution reset without changing board energy totals.
- CP05: native inference telemetry charts, NInfer prefill/decode speed, cached/reasoning/draft token counters, measured sample coverage, opt-in streaming usage and isolated full-server acceptance workflow.
- CP04: explicit per-account usage reset with non-resurrection cutoff, temporary message metadata, streaming lifecycle tests, abandoned GPU lease handling, candidate Slim image build and startup schema guard.

No chat text, attachments, tool arguments or tool results are deliberately persisted by these analytics modules. SQLite and PostgreSQL usage backends; GPU ledger remains local SQLite. Full SQLite HTTP acceptance passed at CP06; actual GPU acceptance, production deployment and additional provider paths remain pending.

## Development tests

```sh
python -m pip install 'SQLAlchemy>=2.0,<2.1' aiosqlite 'starlette>=0.40,<1' anyio
python -m unittest discover -s tests -v
python patch_v2.py /path/to/owui-v0.14.0 /path/to/new-overlay
PYTHONPATH=. python tests/native_overlay_smoke.py /path/to/new-overlay
```

Source overlays refuse unknown upstream file hashes. Never patch a live running container. See [retention](docs/RETENTION.md), [cutover](docs/CUTOVER.md), [reset](docs/RESET.md), [energy](docs/ENERGY.md) and [build](docs/BUILD.md), [performance](docs/PERFORMANCE.md) and [acceptance](docs/ACCEPTANCE.md) and [PostgreSQL](docs/POSTGRES.md), [operations](docs/OPERATIONS.md).
