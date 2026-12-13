# CP03: generation cutover
A quiescent SQLite migration freezes the old token counters exactly once in a
separate legacy table. After activation, new usage comes solely from completed,
failed or interrupted observed generation events with actual provider counters.
No token values from later message updates are added to the legacy snapshot.
This deliberately avoids counting both a message's aggregated usage and the
provider calls that produced it. It also avoids silently inventing usage when
a provider does not send counters. Historic totals before migration are limited
to records available at migration, not lost chats or lost regenerations.

The CP03 source overlay composes retention and energy patches, enables the
generation observer, redirects native user and admin token totals, token charts
and model breakdowns to the reconciled usage view. It retains native message
counts separately. The separate chat projection retains IDs, owners and the
internal flag (no titles/content). Empty chats and chat deletion are handled.
For records already deleted under CP01, internal classification is unknown
and defaults to external.

Preview only: on a disposable DB, with OWUI offline, run
`python -m open_webui_extension.cutover database.db --backup backup.db --offline-confirmed`.
Build using `python patch_v2.py /path/to/owui-v0.14.0 /path/to/new-overlay`.
Copy the overlay into an isolated build tree, not the live installation.
The cutover must precede starting the instrumented image. Do not mix the
CP01-only image and the CP03 image after cutover: usage would be incomplete.

Temporary chat message counts, direct provider endpoints, backend auth/privacy
integration, actual streaming usage availability, reset and recovery of older
backups require further work. Missing counters are not estimated. SQLite only.
No production database was accessed.
