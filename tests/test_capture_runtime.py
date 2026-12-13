"""Adapter tests with real SQLite, async SQLAlchemy and Starlette streams."""
import asyncio
import importlib.util
import os
import sqlite3
import sys
import tempfile
import types
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
from starlette.responses import StreamingResponse,JSONResponse
from starlette.background import BackgroundTask
from open_webui_extension import generation
from open_webui_extension.cutover import activate
from open_webui_extension.reset import reset_account
from energy import store
from energy.owui_capture import capture_energy

class Runtime(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"test.db"
        with sqlite3.connect(self.path) as db:
            db.executescript("""CREATE TABLE chat(id TEXT PRIMARY KEY,user_id TEXT,meta JSON,created_at INTEGER);
             CREATE TABLE chat_message(id TEXT PRIMARY KEY,chat_id TEXT,user_id TEXT,role TEXT,model_id TEXT,created_at INTEGER,usage JSON,meta JSON,output JSON);""")
            activate(db)
        self.engine=create_async_engine("sqlite+aiosqlite:///"+str(self.path))
        @asynccontextmanager
        async def context():
            async with async_sessionmaker(self.engine)() as db:yield db
        fake=types.ModuleType("open_webui.internal.db");fake.get_async_db_context=context
        self.modules=patch.dict(sys.modules,{"open_webui.internal.db":fake,"open_webui.models.tethys_generation":generation})
        self.modules.start()
        spec=importlib.util.spec_from_file_location("test_adapter",Path(__file__).resolve().parents[1]/"open_webui_extension/capture_adapter.py")
        self.adapter=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.adapter)
        self.request=types.SimpleNamespace(state=types.SimpleNamespace())
        self.user=types.SimpleNamespace(id="u")
    async def asyncTearDown(self):
        self.modules.stop()
        await self.engine.dispose()
        self.temp.cleanup()
    def rows(self,sql):
        with sqlite3.connect(self.path) as db:return db.execute(sql).fetchall()
    async def test_temporary_and_regenerate(self):
        async def fn(request,form_data,user):
            return {"usage":{"prompt_tokens":7,"completion_tokens":3}}
        wrapped=self.adapter.capture_completion(fn)
        self.request.state.metadata={"chat_id":"temporary:socket-secret:conversation","user_message_id":"u1","message_id":"a1"}
        await wrapped(self.request,{"model":"a"},self.user)
        await wrapped(self.request,{"model":"a"},self.user)
        self.assertEqual(self.rows("SELECT count(*) FROM tethys_generation_event"),[(2,)])
        self.assertEqual(self.rows("SELECT count(*) FROM tethys_analytics_message"),[(2,)])
        self.assertEqual(self.rows("SELECT count(*) FROM tethys_analytics_chat_record"),[(1,)])
        self.assertNotIn("socket-secret",str(self.rows("SELECT * FROM tethys_generation_event")))
    async def test_stream_and_background(self):
        called=[]
        async def bg():called.append(1)
        async def chunks():
            yield b'data: {"choices":[{"delta":{"content":"private"}}]}\n\n'
            yield b'data: {"usage":{"prompt_tokens":8,"completion_tokens":2}}\n\ndata: [DONE]\n\n'
        async def fn(*args):return StreamingResponse(chunks(),background=BackgroundTask(bg))
        r=await self.adapter.capture_completion(fn)(self.request,{"model":"a"},self.user)
        self.assertEqual(len([x async for x in r.body_iterator]),2)
        await r.background()
        self.assertEqual(called,[1])
        self.assertEqual(self.rows("SELECT status FROM tethys_generation_event"),[("completed",)])
        self.assertNotIn("private",str(self.rows("SELECT * FROM tethys_generation_event")))
    async def test_cancelled_and_unconsumed(self):
        async def chunks():
            yield b'data: {"usage":{"prompt_tokens":4}}\n\n'
            await asyncio.sleep(3600)
        async def fn(*args):return StreamingResponse(chunks())
        wrapped=self.adapter.capture_completion(fn)
        r=await wrapped(self.request,{"model":"a"},self.user)
        await anext(r.body_iterator)
        t=asyncio.create_task(anext(r.body_iterator));await asyncio.sleep(0);t.cancel()
        with self.assertRaises(asyncio.CancelledError):await t
        r=await wrapped(self.request,{"model":"a"},self.user)
        await r.background()
        self.assertEqual(sorted(self.rows("SELECT status FROM tethys_generation_event")),[("cancelled",),("interrupted",)])
    async def test_reset_during_stream(self):
        async def chunks():
            yield b'data: {"usage":{"prompt_tokens":12}}\n\ndata: [DONE]\n\n'
        async def fn(*args):return StreamingResponse(chunks())
        r=await self.adapter.capture_completion(fn)(self.request,{"model":"a"},self.user)
        with sqlite3.connect(self.path) as db:reset_account(db,"u")
        async for _ in r.body_iterator:pass
        await r.background()
        self.assertEqual(self.rows("SELECT count(*) FROM tethys_generation_event"),[(0,)])
    async def test_error_response(self):
        async def fn(*args):return JSONResponse({"error":{"message":"private"}},status_code=503)
        r=await self.adapter.capture_completion(fn)(self.request,{"model":"a"},self.user)
        self.assertEqual(r.status_code,503)
        self.assertEqual(self.rows("SELECT status,usage FROM tethys_generation_event"),[("failed",None)])

class EnergyLifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_stream_and_unconsumed(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"energy.db";store.init(path)
            request=types.SimpleNamespace(state=types.SimpleNamespace())
            user=types.SimpleNamespace(id="u")
            async def chunks():yield b"ok"
            async def fn(*args):return StreamingResponse(chunks())
            with patch.dict(os.environ,{"TETHYS_ENERGY_DB":str(path),"TETHYS_GPU_MODELS":'{"a":"gpu"}'}):
                wrapped=capture_energy(fn)
                r=await wrapped(request,{"model":"a"},user)
                self.assertEqual([x async for x in r.body_iterator],[b"ok"])
                await r.background()
                r=await wrapped(request,{"model":"a"},user)
                await r.background()
            with store.connect(path) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM energy_request WHERE ended IS NOT NULL").fetchone()[0],2)
