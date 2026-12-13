"""Opt-in activity span instrumentation. Estimates request windows, not kernels."""
import asyncio,functools,json,logging,os,uuid
from starlette.background import BackgroundTask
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
        meta={**(getattr(request.state,"metadata",None) or {}),**(form_data.get("metadata") or {})}
        try:
            await asyncio.to_thread(store.begin,path,event,gpu,getattr(user,"id",None),bool(meta.get("task")))
        except Exception:
            log.exception("energy span registration failed")
            return await fn(request,form_data,user,*args,**kwargs)
        async def pulse():
            while True:
                await asyncio.sleep(5)
                try: await asyncio.to_thread(store.heartbeat,path,event)
                except Exception: log.exception("energy span heartbeat failed")
        beat=asyncio.create_task(pulse())
        finished=False
        async def pause():
            nonlocal beat
            if beat is not None:
                beat.cancel()
                await asyncio.gather(beat,return_exceptions=True)
                beat=None
        async def finish():
            nonlocal finished
            if finished:return
            finished=True
            try:
                await pause()
            finally:
                try: await asyncio.to_thread(store.finish,path,event)
                except Exception: log.exception("energy span finish failed")
        try:
            response=await fn(request,form_data,user,*args,**kwargs)
        except BaseException:
            await finish()
            raise
        if isinstance(response,StreamingResponse):
            original=response.body_iterator
            background=response.background
            # Do not keep refreshing the lease on a never-consumed response.
            # The initial lease naturally expires unless iteration actually starts.
            await pause()
            async def stream():
                nonlocal beat
                if not finished:
                    try:await asyncio.to_thread(store.heartbeat,path,event)
                    except Exception:log.exception("energy stream renewal failed")
                    beat=asyncio.create_task(pulse())
                try:
                    async for chunk in original: yield chunk
                finally: await finish()
            async def finalize_background():
                try:
                    if background is not None:await background()
                finally:await finish()
            response.body_iterator=stream()
            response.background=BackgroundTask(finalize_background)
        else: await finish()
        return response
    return wrapped
