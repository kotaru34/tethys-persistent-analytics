# GPU energy accounting
Status: accounting core and NVML adapter; not yet installed or connected to OWUI.
## Two views
- Board: all measured GPU energy, including idle, background jobs and user work.
- Account: only incremental energy above the idle baseline allocated to active requests. No idle charge.
Prefer the NVML total energy counter (millijoules, supported devices); fall back to trapezoidal integration of power readings. A reset or lost sample must never create a negative energy value. Long sampling gaps are marked missing, not filled with zero. Default fixed idle 28 W for the initial target GPU; configurable per GPU. Adaptive idle is opt-in and uses the median of verified zero-utilization idle samples after cooldown; record the actual baseline used for each interval. Do not treat unknown or externally busy periods as verified idle.
Concurrent requests split incremental energy equally within each overlap segment. This is a statistical estimate, not hardware-level attribution: queueing, batching, variable compute work and external GPU workloads may bias the share. Keep background and unattributed energy separate. Treat ambiguous model/device mappings as unassigned, not user work. Use GPU UUID rather than enumeration index.
Store interval energy and account allocations in content-free independent tables; aggregate over UTC intervals into timezone-aware day/week/month buckets. Keep gap/coverage and counter-vs-sampled method visible. Per-account access uses authenticated principal; admin-only board and account selection. No raw chat content, credentials, or live telemetry in GitHub.
Native UI target: Settings / Usage and Admin / Analytics (same theme and chart conventions as upstream). Explicit reset separate from chat deletion. Account deletion/privacy needs deliberate policy. PostgreSQL and SQLite support should be covered by CI. Never connect to the production database from CI.
Source: NVIDIA NVML device queries: https://docs.nvidia.com/deploy/nvml-api/latest/api/group__nvmlDeviceQueries.html

## Personal energy reset (CP06)
The verified user may explicitly reset their own attribution via Settings/Usage
by typing RESET MY ENERGY. The SQLite transaction transfers that user's
historical joules into unassigned energy, removes their account rollups and
anonymizes existing spans. The measured board total, idle, background and
other users remain unchanged. Subsequent requests begin new accounting.
Physical board history is not erased by this operation; usage reset remains
a separate action. Backups are not altered.
