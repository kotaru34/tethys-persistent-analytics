"""Observe authenticated generation lifecycles without storing payloads."""
import asyncio
import functools
import hashlib
import logging
import os
import json
import anyio
from sqlalchemy import text
from starlette.background import BackgroundTask
from starlette.responses import JSONResponse,StreamingResponse
from open_webui.internal.db import get_async_db_context
from open_webui.models.tethys_generation import Capture, START_SQL, FINISH_SQL

log=logging.getLogger(__name__)

def temporary_records(user,meta,model,started_at):
    raw=meta.get("chat_id")
    if not user or not isinstance(raw,str) or not raw.startswith(("temporary:","local:")) or len(raw)>1024:
        return None,[]
    def opaque(kind,*parts):
        return "tethys:"+kind+":"+hashlib.sha256(json.dumps([user,*parts],separators=(",",":")).encode()).hexdigest()
    chat=opaque("temporary",raw)
    rows=[]
    for role,key in (("user","user_message_id"),("assistant","message_id")):
        msg=meta.get(key)
        if isinstance(msg,str) and 0<len(msg)<=512:
            rows.append({"id":opaque(role,raw,msg),"chat_id":chat,"user_id":user,
                         "role":role,"model_id":model if role=="assistant" else None,"created_at":started_at})
    return chat,rows

TEMP_CHAT_SQL="""INSERT INTO tethys_analytics_chat_record(id,user_id,internal)
 SELECT :chat_id,:user_id,0 WHERE NOT EXISTS (SELECT 1 FROM tethys_analytics_reset
 WHERE user_id=:user_id AND :created_at<cutoff) ON CONFLICT(id) DO NOTHING"""
TEMP_MSG_SQL="""INSERT INTO tethys_analytics_message(id,chat_id,user_id,role,model_id,created_at)
 SELECT :id,:chat_id,:user_id,:role,:model_id,:created_at
 WHERE NOT EXISTS (SELECT 1 FROM tethys_analytics_reset WHERE user_id=:user_id AND :created_at<cutoff)
 ON CONFLICT(id) DO NOTHING"""

async def persist(capture,status,temporary=()):
    try:
        with anyio.CancelScope(shield=True):
            async with get_async_db_context() as db:
                dialect=(await db.connection()).dialect.name
                if dialect=="postgresql" and capture.user_id:
                    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('tethys-usage:'||CAST(:uid AS text),0))"),{"uid":capture.user_id})
                sql=START_SQL if status=="started" else FINISH_SQL
                if dialect=="postgresql":sql=sql.replace("usage=:usage","usage=CAST(:usage AS json)")
                await db.execute(text(sql),capture.record(status))
                if status=="started" and temporary:
                    await db.execute(text(TEMP_CHAT_SQL),temporary[0])
                    for record in temporary:await db.execute(text(TEMP_MSG_SQL),record)
                await db.commit()
    except Exception:
        log.exception("Tethys analytics event write failed")

def usage_request(form_data):
    # Explicit model allowlist. Do not send unsupported options to other providers.
    try:
        models=json.loads(os.environ.get("TETHYS_INCLUDE_USAGE_MODELS","[]"))
    except ValueError:
        return form_data
    if not isinstance(models,list) or form_data.get("model") not in models or form_data.get("stream") is not True:
        return form_data
    opts=form_data.get("stream_options")
    if opts is not None and not isinstance(opts,dict):return form_data
    return {**form_data,"stream_options":{**(opts or {}),"include_usage":True}}

def capture_completion(fn):
    @functools.wraps(fn)
    async def wrapped(request,form_data,user,*args,**kwargs):
        metadata={**(getattr(request.state,"metadata",None) or {}),**(form_data.get("metadata") or {})}
        capture=Capture(getattr(user,"id",None),form_data.get("model"),metadata.get("chat_id"),metadata.get("task"))
        chat,records=temporary_records(capture.user_id,metadata,capture.model_id,capture.started_at)
        if chat:capture.chat_id=chat
        await persist(capture,"started",records if not capture.task else ())
        try:response=await fn(request,usage_request(form_data),user,*args,**kwargs)
        except asyncio.CancelledError:
            await persist(capture,"cancelled");raise
        except BaseException:
            await persist(capture,"failed");raise
        if isinstance(response,StreamingResponse):
            original=response.body_iterator
            background=response.background
            async def stream():
                status="interrupted"
                try:
                    async for chunk in original:
                        capture.feed(chunk);yield chunk
                    capture.flush()
                    status="failed" if capture.saw_error or response.status_code>=400 else ("completed" if capture.done else "stream_ended")
                except asyncio.CancelledError:
                    status="cancelled";raise
                except GeneratorExit:
                    status="interrupted";raise
                except BaseException:
                    status="failed";raise
                finally:
                    capture.flush()
                    await persist(capture,status)
            async def finalize_background():
                try:
                    if background is not None:await background()
                finally:await persist(capture,"interrupted")
            response.body_iterator=stream()
            response.background=BackgroundTask(finalize_background)
        else:
            if isinstance(response,dict):capture.observe(response)
            elif isinstance(response,JSONResponse):
                try:capture.observe(json.loads(response.body))
                except (ValueError,TypeError):pass
            status="failed" if capture.saw_error or getattr(response,"status_code",200)>=400 else "completed"
            await persist(capture,status)
        return response
    return wrapped
