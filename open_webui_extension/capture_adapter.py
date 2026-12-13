"""Experimental OWUI capture adapter; install only after integration validation."""
import asyncio
import functools
import logging
import anyio
from sqlalchemy import text
from starlette.responses import JSONResponse,StreamingResponse
from open_webui.internal.db import get_async_db_context
from open_webui.models.tethys_generation import Capture, WRITE_SQL
import json

log=logging.getLogger(__name__)

async def persist(capture,status):
    # Best-effort shielding for cooperative cancellation. A hard process crash
    # leaves a started record rather than inventing tokens or success.
    try:
        with anyio.CancelScope(shield=True):
            async with get_async_db_context() as db:
                await db.execute(text(WRITE_SQL),capture.record(status));await db.commit()
    except Exception:
        log.exception('Tethys analytics event write failed')


def capture_completion(fn):
    @functools.wraps(fn)
    async def wrapped(request,form_data,user,*args,**kwargs):
        metadata=form_data.get('metadata') or {}
        # Do not log prompts, task bodies, arbitrary metadata, or tool arguments.
        capture=Capture(getattr(user,'id',None),form_data.get('model'),metadata.get('chat_id'),metadata.get('task'))
        await persist(capture,'started')
        try:response=await fn(request,form_data,user,*args,**kwargs)
        except asyncio.CancelledError:
            await persist(capture,'cancelled');raise
        except BaseException:
            await persist(capture,'failed');raise
        if isinstance(response,StreamingResponse):
            original=response.body_iterator
            async def stream():
                status='interrupted'
                try:
                    async for chunk in original:
                        capture.feed(chunk);yield chunk
                    capture.flush()
                    status='failed' if capture.saw_error or response.status_code>=400 else ('completed' if capture.done else 'stream_ended')
                except asyncio.CancelledError:
                    status='cancelled';raise
                except GeneratorExit:
                    status='interrupted';raise
                except BaseException:
                    status='failed';raise
                finally:await persist(capture,status)
            response.body_iterator=stream()
        else:
            if isinstance(response,dict):capture.observe(response)
            elif isinstance(response,JSONResponse):
                try:capture.observe(json.loads(response.body))
                except (ValueError,TypeError):pass
            status='failed' if capture.saw_error or getattr(response,'status_code',200)>=400 else 'completed'
            await persist(capture,status)
        return response
    return wrapped
