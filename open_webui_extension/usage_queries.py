"""Token aggregation helpers, independent of the retained chat-message counts."""
from sqlalchemy import Integer,cast,func,select
from open_webui.models.tethys_usage_table import UsageRecord

def token_columns(dialect, table=UsageRecord):
    if dialect=="sqlite":
        extract=lambda key:cast(func.json_extract(table.c.usage,f"$.{key}"),Integer)
    elif dialect=="postgresql":
        extract=lambda key:cast(func.json_extract_path_text(table.c.usage,key),Integer)
    else: raise NotImplementedError(dialect)
    return (func.coalesce(extract("input_tokens"),extract("prompt_tokens")),
            func.coalesce(extract("output_tokens"),extract("completion_tokens")))

def scope(stmt,table,start=None,end=None,user_id=None,group_users=None):
    if start is not None:stmt=stmt.where(table.c.created_at>=start)
    if end is not None:stmt=stmt.where(table.c.created_at<=end)
    if user_id is not None:stmt=stmt.where(table.c.user_id==user_id)
    if group_users is not None:stmt=stmt.where(table.c.user_id.in_(group_users))
    return stmt

async def totals(db,dimension=None,start=None,end=None,user_id=None,group_users=None):
    bind=await db.connection()
    i,o=token_columns(bind.dialect.name)
    fields=[func.coalesce(func.sum(i),0).label("input_tokens"),func.coalesce(func.sum(o),0).label("output_tokens")]
    col=UsageRecord.c[dimension] if dimension else None
    stmt=select(*([col] if dimension else []),*fields)
    if dimension:stmt=stmt.where(col.isnot(None)).group_by(col)
    stmt=scope(stmt,UsageRecord,start,end,user_id,group_users)
    rows=(await db.execute(stmt)).all()
    def values(row):
        a,b=int(row.input_tokens or 0),int(row.output_tokens or 0)
        return {"input_tokens":a,"output_tokens":b,"total_tokens":a+b}
    if dimension:return {row[0]:values(row) for row in rows}
    return values(rows[0])

async def daily(db,user_id,start,end):
    bind=await db.connection()
    i,o=token_columns(bind.dialect.name)
    stmt=scope(select(UsageRecord.c.created_at,i,o),UsageRecord,start,end,user_id)
    return (await db.execute(stmt)).all()
