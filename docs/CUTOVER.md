# CP03: generation cutover
A quiescent SQLite migration freezes the old token counters exactly once in a
separate legacy table. After activation, new usage comes solely from completed,
failed or interrupted observed generation events with actual provider counters.
No token values from later message updates are added to the legacy snapshot.
This deliberately avoids counting both a message's aggregated usage and the
provider calls that produced it. It also avoids silently inventing usage when
a provider does not send counters. Historic totals before migration are limited
to records available at migration, not lost chats or lost regenerations.
Message counts remain message counts, not inference call counts. Background
calls are counted as generation usage when measured and can be separately
inspected via event metadata. Temporary chat message counts and direct provider
paths still require dedicated integration and coverage tests.
The separate chat projection retains IDs, owners and the internal flag (no
titles/content). Empty chats and chat deletion are handled. For records already
deleted under CP01, internal classification is unknown and defaults to external.
No production database was accessed. SQLite only at this stage.
