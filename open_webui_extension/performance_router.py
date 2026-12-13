"""Verified account scopes, bounded date ranges, streaming DB aggregation."""
from datetime import date,datetime,time,timedelta
from zoneinfo import ZoneInfo
from fastapi import APIRouter,Depends,HTTPException
from sqlalchemy import text
from open_webui.internal.db import get_async_db_context
from open_webui.models.users import Users
from open_webui.utils.auth import get_verified_user,get_admin_user
from open_webui.models.tethys_performance import Report

router=APIRouter()
async def report(start,end,tz,account=None,model=None):
    try:
        zone=ZoneInfo(tz);a=date.fromisoformat(start);b=date.fromisoformat(end)
        if not 0<=(b-a).days<366:raise ValueError()
        lo=int(datetime.combine(a,time.min,zone).timestamp())
        hi=int(datetime.combine(b+timedelta(days=1),time.min,zone).timestamp())
    except (ValueError,KeyError,OverflowError):
        raise HTTPException(400,"Invalid date range or timezone") from None
    clauses=["started_at>=:lo","started_at<:hi"];params={"lo":lo,"hi":hi}
    if account is not None:clauses.append("user_id=:account");params["account"]=account
    if model is not None:clauses.append("model_id=:model");params["model"]=model
    result=Report(zone)
    async with get_async_db_context() as db:
        rows=await db.stream(text("SELECT started_at,status,task,usage,elapsed_ms,ttft_ms FROM tethys_generation_event WHERE "+" AND ".join(clauses)),params)
        async for row in rows.mappings():result.add(row)
        await rows.close()
    return result.result()

@router.get("/me")
async def own(start:str,end:str,tz:str="UTC",model:str|None=None,user=Depends(get_verified_user)):
    return await report(start,end,tz,user.id,model)

@router.get("/admin")
async def admin(start:str,end:str,tz:str="UTC",account:str|None=None,model:str|None=None,user=Depends(get_admin_user)):
    return await report(start,end,tz,account,model)

@router.get("/admin/accounts")
async def accounts(user=Depends(get_admin_user)):
    async with get_async_db_context() as db:
        ids=(await db.execute(text("SELECT DISTINCT user_id FROM tethys_generation_event WHERE user_id IS NOT NULL ORDER BY user_id"))).scalars().all()
    records = (await Users.get_users())["users"]
    result = {record.id: {"id": record.id, "name": record.name or record.id} for record in records}
    for uid in ids:
        if uid not in result:
            result[uid] = {"id": uid, "name": "Historical account " + uid[:8]}
    return sorted(result.values(), key=lambda row: (row["name"].casefold(), row["id"]))
