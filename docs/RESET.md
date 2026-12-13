# Explicit usage reset (CP04 preview)
A signed-in, verified user can reset their own lifetime usage from the native
Settings/Usage view by typing RESET MY USAGE. No account selector is accepted.
A single database transaction deletes retained message, legacy token, generation
and chat records for that account and records a timestamp cutoff. Triggers
ignore older chat/message records, including subsequent edits; late completion
of a pre-reset generation only updates an existing started row and cannot
reinsert a removed record. Fresh activity is counted from the next second.
Old conversations are not counted as newly created chats merely because they
are edited; new messages in them can still count. Temporary message identities
are hashed and deduplicated when IDs are available.
Reset does not touch chat text, attachments, other users or physical GPU energy.
Personal energy reset is separate; see ENERGY.md. The measured physical board total is preserved.
Existing backup files retain their original contents.
Do not reset production until acceptance tests and explicit user action.
