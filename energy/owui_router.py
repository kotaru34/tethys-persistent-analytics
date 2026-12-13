"""Native authenticated energy endpoints. Board and account lists admin-only."""
import asyncio,os
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel
from open_webui.utils.auth import get_verified_user,get_admin_user
from open_webui.models.users import Users
from . import store

router=APIRouter()
def path():
    p=os.environ.get("TETHYS_ENERGY_DB")
    if not p or not os.path.isfile(p): raise HTTPException(503,"Energy accounting not configured")
    return p

async def read(start,end,tz,granularity,user=None,board=False):
    try:
        return await asyncio.to_thread(store.report,path(),start,end,tz,granularity,user,board)
    except (ValueError,KeyError):
        raise HTTPException(400,"Invalid date range, timezone or granularity") from None

@router.get("/me")
async def own(start:str,end:str,tz:str="UTC",granularity:str="day",user=Depends(get_verified_user)):
    return await read(start,end,tz,granularity,user.id)

@router.get("/admin/accounts")
async def list_accounts(user=Depends(get_admin_user)):
    records = (await Users.get_users())["users"]
    result = {record.id: {"id": record.id, "name": record.name or record.id} for record in records}
    for uid in await asyncio.to_thread(store.accounts,path()):
        if uid not in result:
            result[uid] = {"id": uid, "name": "Historical account " + uid[:8]}
    return sorted(result.values(), key=lambda row: (row["name"].casefold(), row["id"]))

@router.get("/admin")
async def admin_report(start:str,end:str,tz:str="UTC",granularity:str="day",account:str|None=None,user=Depends(get_admin_user)):
    return await read(start,end,tz,granularity,account,account is None)

class TariffForm(BaseModel):
    price_per_kwh:str
    currency:str="EUR"

@router.get("/admin/tariff")
async def tariff(user=Depends(get_admin_user)):
    return {"tariff":await asyncio.to_thread(store.get_tariff,path())}

@router.post("/admin/tariff")
async def update_tariff(body:TariffForm,user=Depends(get_admin_user)):
    try:
        value=await asyncio.to_thread(store.set_tariff,path(),body.price_per_kwh,body.currency)
    except ValueError as exc:
        raise HTTPException(400,str(exc)) from None
    return {"tariff":value}

@router.post("/me/reset")
async def reset_disabled(user=Depends(get_verified_user)):
    raise HTTPException(403,"Energy history cannot be reset")
