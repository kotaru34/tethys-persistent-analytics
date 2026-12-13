"""Authenticated reset of the caller's lifetime usage; not GPU energy."""
import time
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from open_webui.internal.db import get_async_db_context
from open_webui.utils.auth import get_verified_user
from open_webui.models.tethys_reset import reset_statements

router=APIRouter()
class Confirm(BaseModel):
    confirmation:str

@router.post("/me/reset")
async def reset_me(body:Confirm,user=Depends(get_verified_user)):
    if body.confirmation!="RESET MY USAGE":
        raise HTTPException(400,"Explicit confirmation required")
    cutoff=int(time.time())+1
    async with get_async_db_context() as db:
        try:
            dialect=(await db.connection()).dialect.name
            if dialect not in ("sqlite","postgresql"):
                raise HTTPException(503,"Reset not supported for this database")
            # First write acquires SQLite writer lock; all changes commit together.
            for stmt in reset_statements(dialect):
                await db.execute(text(stmt),{"user_id":user.id,"cutoff":cutoff})
            await db.commit()
        except BaseException:
            await db.rollback();raise
    return {"ok":True,"cutoff":cutoff}
