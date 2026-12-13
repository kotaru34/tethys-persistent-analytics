# Energy preview (not production)
The collector and OWUI must share a local persistent SQLite file, with matching
permissions. Do not mount SQLite over a network filesystem. PostgreSQL support
is a future alternative for collectors on different hosts.
1. Install nvidia-ml-py in the collector's Python environment. Identify the GPU
   with nvidia-smi --query-gpu=uuid,name --format=csv.
2. Initialize a new ledger (test only): python -m energy.collector --db /path/energy.db --gpu GPU-... --init
3. Run collector: python -m energy.collector --db /path/energy.db --gpu GPU-... --idle-w 28
4. Build a disposable OWUI v0.14.0 image with the source overlay from
   python -m energy.patch_native /path/upstream /path/new-overlay
   (copy overlay into upstream build tree only after checking it).
5. Mount the ledger into OWUI, set TETHYS_ENERGY_DB to its mounted path.
   Set TETHYS_GPU_MODELS to a JSON object mapping only known dedicated local GPU
   model IDs to actual GPU UUIDs. Do not map external models or ambiguous routers.
6. Verify native Settings/Usage and Admin/Analytics with two accounts, deleted
   chats, overlapping requests, background calls, disconnects, GPU restart and
   no-telemetry scenarios. Collector must run continuously even when OWUI stops.
Do not apply to production until actual upstream build and integration tests pass.
Account values are estimates; queueing, batching, GPU use outside OWUI, direct
provider paths and unconsumed streams require explicit acceptance tests.
A background call is deliberately not charged to an individual account.
Adaptive baseline is opt-in; zero utilization is not proof of no other work.
Raw spans have a short operational lifetime, minute totals persist. Missing
intervals are absent, never extrapolated. Device-hours are not wall-clock hours
when multiple GPUs are monitored. No explicit reset or account-erasure API yet.
