# Tethys Persistent Analytics
Native lifetime usage and GPU energy accounting for Open WebUI. Chat deletion must not erase usage history.

**Development preview — not ready for deployment.** Target: Open WebUI v0.14.0. No production data or secrets belong in this repository.

## Current development
- GPU accounting core: measured counter / power integration, fixed or adaptive idle, concurrency-aware user allocation, separate background and unattributed energy.
- NVML read-only source adapter.
- Deterministic unit tests.
- Persistent message statistics, native analytics overlay, database migrations, collection service and native UI integration are staged work; see the previous CP01 package and [energy design](docs/ENERGY.md).

Run the energy tests: `python -m unittest discover -s tests -v`.
