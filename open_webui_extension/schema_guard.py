"""Refuse to serve a mismatched or uninitialized analytics database."""
from sqlalchemy import text
from open_webui.internal.db import get_async_db_context

async def require_schema():
    async with get_async_db_context() as db:
        dialect=(await db.connection()).dialect.name
        if dialect not in ("sqlite","postgresql"):raise RuntimeError("Unsupported analytics database")
        try:
            values=dict((await db.execute(text("SELECT key,value FROM tethys_analytics_state"))).all())
            if values.get("schema_version")!="1" or not values.get("generation_cutover"):
                raise RuntimeError("analytics cutover marker absent")
            required={"tethys_analytics_message","tethys_legacy_usage","tethys_generation_event",
                "tethys_analytics_chat_record","tethys_analytics_reset","tethys_usage_record"}
            if dialect=="sqlite":
                present_sql="SELECT name FROM sqlite_master WHERE type IN ('table','view')"
                trigger_sql="SELECT name FROM sqlite_master WHERE type='trigger' AND sql LIKE '%tethys_analytics_reset%'"
                expected={"tethys_analytics_after_insert","tethys_analytics_after_update",
                          "tethys_analytics_chat_record_insert","tethys_analytics_chat_record_update"}
            else:
                present_sql="SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
                trigger_sql="""SELECT tgname FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
                JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND t.tgenabled IN ('O','A')
                AND NOT t.tgisinternal AND c.relname IN ('chat','chat_message')"""
                expected={"tethys_capture_message_trigger","tethys_capture_chat_trigger"}
            present=set((await db.execute(text(present_sql))).scalars())
            if not required<=present:raise RuntimeError("analytics schema incomplete")
            triggers=set((await db.execute(text(trigger_sql))).scalars())
            if not expected<=triggers:raise RuntimeError("analytics retention triggers absent")
        except Exception as exc:
            raise RuntimeError("Tethys analytics database not ready; run offline cutover on backed-up database") from exc
