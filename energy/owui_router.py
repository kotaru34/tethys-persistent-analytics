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
    result=[]
    for uid in await asyncio.to_thread(store.accounts,path()):
        record=await Users.get_user_by_id(uid)
        result.append({"id":uid,"name":record.name if record else "Historical account "+uid[:8]})
    return result

@router.get("/admin")
async def admin_report(start:str,end:str,tz:str="UTC",granularity:str="day",account:str|None=None,user=Depends(get_admin_user)):
    return await read(start,end,tz,granularity,account,account is None)

class EnergyConfirm(BaseModel):
    confirmation:str

@router.post("/me/reset")
async def reset_own(body:EnergyConfirm,user=Depends(get_verified_user)):
    if body.confirmation!="RESET MY ENERGY":
        raise HTTPException(400,"Explicit confirmation required")
    await asyncio.to_thread(store.reset_account,path(),user.id)
    return {"ok":True}
