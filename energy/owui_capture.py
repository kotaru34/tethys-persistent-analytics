"""Opt-in activity span instrumentation for exact OWUI version. Estimates
request windows, not GPU kernel timings. Never records prompts.
"""
import asyncio,functools,json,logging,os,uuid
from starlette.responses import StreamingResponse
from . import store

log=logging.getLogger(__name__)

def capture_energy(fn):
    @functools.wraps(fn)
    async def wrapped(request,form_data,user,*args,**kwargs):
        path=os.environ.get("TETHYS_ENERGY_DB")
        try:
            mapping=json.loads(os.environ.get("TETHYS_GPU_MODELS","{}"))
            gpu=mapping.get(form_data.get("model"))
        except (ValueError,TypeError,AttributeError):
            gpu=None
        if not path or not isinstance(gpu,str) or not gpu:
            return await fn(request,form_data,user,*args,**kwargs)
        event=uuid.uuid4().hex
        meta=form_data.get("metadata") or {}
        background=bool(meta.get("task"))
        try:
            await asyncio.to_thread(store.begin,path,event,gpu,getattr(user,"id",None),background)
        except Exception:
            log.exception("energy span registration failed")
            return await fn(request,form_data,user,*args,**kwargs)
        async def pulse():
            while True:
                await asyncio.sleep(5)
                try: await asyncio.to_thread(store.heartbeat,path,event)
                except Exception: log.exception("energy span heartbeat failed")
        beat=asyncio.create_task(pulse())
        async def finish():
            beat.cancel()
            try: await beat
            except asyncio.CancelledError: pass
            try: await asyncio.to_thread(store.finish,path,event)
            except Exception: log.exception("energy span finish failed")
        try:
            response=await fn(request,form_data,user,*args,**kwargs)
        except BaseException:
            await finish()
            raise
        if isinstance(response,StreamingResponse):
            original=response.body_iterator
            async def stream():
                try:
                    async for chunk in original: yield chunk
                finally: await finish()
            response.body_iterator=stream()
        else: await finish()
        return response
    return wrapped
