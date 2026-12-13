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

## Energy history and tariff
No web account can reset energy attribution. The legacy reset endpoint returns 403; the offline maintenance primitive is retained but is not exposed by the UI or API. Usage reset remains independent.
An administrator sets a price per kWh and currency in Analytics. The tariff is stored in the existing energy ledger (one additive table created on first save, no destructive migration). All displayed costs are GPU energy for the selected date range multiplied by the current tariff, not invoices or payment balances. Changing the tariff reprices the displayed historical range without changing joules. User costs exclude idle/background/unassigned energy; board costs include them. Unset tariff returns null, not a fictional free rate. Historical measurement gaps are not reconstructed.

## CP08 stationary NVML counter correction
A counter that returns the same integer at consecutive reads is not an
advancing measurement. Prefer a positive counter delta; otherwise integrate
positive endpoint power readings, or mark the interval missing if readings are
unusable. A healthy/fresh collector and a balanced zero ledger are not proof
of measurement. Health now flags covered windows with no measured energy and
reports coverage in completely zero-energy buckets. The read-only
ops.energy_probe shows raw NVML samples and aggregate ledger values. Historical
zero-energy records are retained, not retroactively estimated or rewritten.
The fix only changes the host collector and diagnostics; no OWUI DB migration
or container restart is required. Counter updates that are delayed or batched
can make mixed source accounting approximate; inspect actual hardware output.

For GPUs with a confirmed faulty or stalled counter, set TETHYS_ENERGY_METHOD=power in the collector's instance environment. This uses only power integration, including when a counter later jumps, avoiding double counting delayed counter updates. The default auto mode remains available for other GPUs. Restart only the collector; no schema or OWUI restart is needed.

## Per-user detailed analytics
The admin detailed telemetry selector lists current OWUI accounts even before they have ledger entries, plus historical IDs retained by the individual ledgers. One selection scopes the energy and performance cards by stable user ID; native group filters remain separate. No migration or backfill is required. Zero attribution may mean missing measurement, reset history, or no attributable activity. Per-user energy excludes idle. Account rosters and cross-user queries remain admin-only.
