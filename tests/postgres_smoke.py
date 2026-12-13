"""Disposable PostgreSQL integration; refuses arbitrary connection strings."""
import asyncio,os,sys,time,json,types,importlib.util
from pathlib import Path
from contextlib import asynccontextmanager
import psycopg
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
from open_webui_extension.postgres import activate
from open_webui_extension.reset import reset_statements
from open_webui_extension import generation
from native_overlay_smoke import load_methods

DSN="postgresql://tethys:fixture@127.0.0.1:5432/tethys_ci"
ASYNC_DSN=DSN.replace("postgresql:","postgresql+psycopg:")
def seed(now):
    with psycopg.connect(DSN) as db:
        with db.cursor() as c:
            c.execute("""CREATE TABLE chat(id TEXT PRIMARY KEY,user_id TEXT,meta JSON,title TEXT,created_at BIGINT);
              CREATE TABLE chat_message(id TEXT PRIMARY KEY,chat_id TEXT REFERENCES chat(id) ON DELETE CASCADE,
                user_id TEXT,role TEXT,model_id TEXT,created_at BIGINT,usage JSON,meta JSON,output JSON);
              CREATE TABLE test_group_members(user_id TEXT,group_id TEXT);
              INSERT INTO chat VALUES('c','u','{}','secret',1700000000),('empty','u','{}','empty',1700000000),('other','v','{}','other',1700000000);
              INSERT INTO test_group_members VALUES('u','g');""")
            c.executemany("INSERT INTO chat_message VALUES(%s,%s,%s,%s,%s,%s,%s::json,%s::json,%s::json)",[
                ("m1","c","u","user",None,now-120,None,None,None),
                ("m2","c","u","assistant","a",now-60,'{"input_tokens":10,"output_tokens":5,"secret":"private"}','{"model_name":"A","secret":"private"}','[{"type":"function_call","name":"search","arguments":"private"}]'),
                ("m3","other","v","assistant","b",now-60,'{"input_tokens":4,"output_tokens":2}',None,None)])
        db.commit()
        activate(db)
        with db.cursor() as c:
            c.execute("UPDATE chat_message SET usage='{\"input_tokens\":100,\"output_tokens\":99}' WHERE id='m2'")
            c.execute("SELECT usage::text,meta::text,output::text FROM tethys_analytics_message WHERE id='m2'")
            assert "private" not in str(c.fetchone())
        db.commit()
        activate(db)

async def main(root):
    now=int(time.time());seed(now)
    engine=create_async_engine(ASYNC_DSN)
    sessions=async_sessionmaker(engine)
    @asynccontextmanager
    async def context():
        async with sessions() as db:yield db
    module=types.ModuleType("open_webui.internal.db");module.get_async_db_context=context
    sys.modules["open_webui.internal.db"]=module
    sys.modules["open_webui.models.tethys_generation"]=generation
    def load(name,file):
        spec=importlib.util.spec_from_file_location(name,Path(__file__).resolve().parents[1]/"open_webui_extension"/file)
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
    adapter=load("adapter","capture_adapter.py")
    guard=load("guard","schema_guard.py")
    methods=load_methods(root)
    try:
        await guard.require_schema()
        for uid,model,inp,out in [("u","a",20,10),("u","background-model",4,1),("v","b",7,3)]:
            c=generation.Capture(uid,model)
            await adapter.persist(c,"started")
            c.observe({"usage":{"prompt_tokens":inp,"completion_tokens":out}})
            await adapter.persist(c,"completed")
        async with sessions() as session:
            await session.execute(text("DELETE FROM chat WHERE user_id='u'"));await session.commit()
            s=await methods.get_user_usage_summary("u",db=session,timezone="UTC")
            assert s["total_tokens"]==50,s
            assert s["messages"]==2,s
            assert s["chats"]==1,s
            c=await methods.get_user_usage_chat_stats("u",db=session)
            assert c=={"total_chats":2,"longest_chat_seconds":60},c
            assert await methods.get_user_first_message_created_at("u",db=session)==now-120
            stats=await methods.get_user_analytics(group_id="g",db=session)
            assert set(stats)=={"u"} and stats["u"]["total_tokens"]==50,stats
            tokens=await methods.get_token_usage_by_model(group_id="g",db=session)
            assert tokens["a"]["total_tokens"]==45 and tokens["background-model"]["total_tokens"]==5,tokens
            assert "b" not in tokens,tokens
            daily=await methods.get_user_daily_usage("u",now-86400,now+60,timezone="UTC",db=session)
            assert sum(x["tokens"] for x in daily)==50,daily
            top=await methods.get_user_top_models("u",now-86400,now+60,db=session)
            assert top[0]["model_id"]=="a" and top[0]["total_tokens"]==45 and top[1]["messages"]==0,top
            tools=await methods.get_user_top_tools("u",now-86400,now+60,db=session)
            assert tools==[{"name":"search","count":1}],tools
            chart=await methods.get_usage_over_time_by_model(now-86400,now+60,"g",db=session,metric="tokens")
            assert sum(sum(x.values()) for x in chart.values())==50,chart
            chart=await methods.get_usage_over_time_by_model(now-86400,now+60,"g",db=session,metric="messages")
            assert sum(sum(x.values()) for x in chart.values())==1,chart
            summary=await methods.get_analytics_summary(group_id="g",db=session)
            assert summary["total_messages"]==1,summary

        # Reset must preserve the other account and reject old message updates.
        c=generation.Capture("u","a");await adapter.persist(c,"started")
        async with sessions() as session:
            for stmt in reset_statements("postgresql"):
                await session.execute(text(stmt),{"user_id":"u","cutoff":int(time.time())+1})
            await session.commit()
        c.observe({"usage":{"prompt_tokens":99}});await adapter.persist(c,"completed")
        async with sessions() as session:
            assert (await methods.get_user_usage_summary("u",db=session))["total_tokens"]==0
            assert (await methods.get_user_usage_summary("v",db=session))["total_tokens"]==16
            assert (await session.execute(text("SELECT count(*) FROM tethys_generation_event WHERE user_id='u'"))).scalar()==0
        with psycopg.connect(DSN) as db:activate(db)
        print("PASS: real PostgreSQL cutover, native SQL, privacy, capture and reset")
    finally:await engine.dispose()
if __name__=="__main__":
    if os.environ.get("TETHYS_DISPOSABLE_PG")!="yes":raise SystemExit("disposable CI database only")
    asyncio.run(main(Path(sys.argv[1])))
