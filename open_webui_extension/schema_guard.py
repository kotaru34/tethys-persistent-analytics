"""Refuse to serve a mismatched or uninitialized analytics database."""
from sqlalchemy import text
from open_webui.internal.db import get_async_db_context

async def require_schema():
    async with get_async_db_context() as db:
        if (await db.connection()).dialect.name!="sqlite":
            raise RuntimeError("Tethys analytics preview currently requires SQLite")
        try:
            values=dict((await db.execute(text("SELECT key,value FROM tethys_analytics_state"))).all())
            if values.get("schema_version")!="1" or not values.get("generation_cutover"):
                raise RuntimeError("analytics cutover marker absent")
            required={"tethys_analytics_message","tethys_legacy_usage","tethys_generation_event",
                "tethys_analytics_chat_record","tethys_analytics_reset","tethys_usage_record"}
            present=set((await db.execute(text("SELECT name FROM sqlite_master WHERE type IN ('table','view')"))).scalars())
            if not required<=present:raise RuntimeError("analytics schema incomplete")
            triggers=set((await db.execute(text("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND sql LIKE '%tethys_analytics_reset%'"))).scalars())
            expected={"tethys_analytics_after_insert","tethys_analytics_after_update",
                      "tethys_analytics_chat_record_insert","tethys_analytics_chat_record_update"}
            if not expected<=triggers:raise RuntimeError("analytics reset-safe triggers absent")
        except Exception as exc:
            raise RuntimeError("Tethys analytics database not ready; run the offline cutover on a backed-up database before starting") from exc
