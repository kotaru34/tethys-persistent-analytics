"""Run against the actual generated upstream overlay, with a disposable DB.
This isolates native SQLAlchemy methods; it is not a full OWUI server test.
"""
import ast,asyncio,sys,tempfile,sqlite3,types,os,time
from pathlib import Path
from contextlib import asynccontextmanager
from collections import Counter
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
from typing import Optional,Any
from sqlalchemy import BigInteger, Boolean, Column, Float, Index, Integer, JSON, MetaData, Row, Table, Text, case, cast, delete, distinct, func, literal, or_, select
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker,AsyncSession
from open_webui_extension.cutover import activate
from open_webui_extension.generation import Capture,WRITE_SQL
from open_webui_extension.analytics_table import AnalyticsMessage
from open_webui_extension.usage_table import UsageRecord,AnalyticsChat

def alias(name,module):
    sys.modules[name]=module
for name in ("open_webui","open_webui.models"):
    module=types.ModuleType(name);module.__path__=[];alias(name,module)
alias("open_webui.models.tethys_usage_table",sys.modules["open_webui_extension.usage_table"])
from open_webui_extension.usage_queries import totals as usage_totals,daily as usage_daily,token_columns as usage_columns
group=types.ModuleType("open_webui.models.groups")
members=Table("test_group_members",MetaData(),Column("user_id",Text),Column("group_id",Text))
group.group_user_memberships=lambda ids,_:select(members.c.user_id).where(members.c.group_id.in_(ids)).subquery()
alias("open_webui.models.groups",group)

@asynccontextmanager
async def get_async_db_context(db=None):
    if db is None:raise AssertionError("fixture requires db")
    yield db

def load_methods(root):
    from patch_source import METHODS,HELPERS
    tree=ast.parse((root/"backend/open_webui/models/chat_messages.py").read_text())
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in HELPERS|{"_normalize_timestamp","_timezone","_date_key","_extract_tool_names"}]
    original=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="ChatMessageTable")
    original.body=[n for n in original.body if isinstance(n,ast.AsyncFunctionDef) and n.name in METHODS]
    # Extract the real patched chat statistics implementation as well.
    chat=ast.parse((root/"backend/open_webui/models/chats.py").read_text())
    method=next(n for n in ast.walk(chat) if isinstance(n,ast.AsyncFunctionDef) and n.name=="get_user_usage_chat_stats")
    original.body.append(method)
    namespace=dict(globals(),ACTIVE_CHAT_GAP_SECONDS=1800)
    exec(compile(ast.Module(body=nodes+[original],type_ignores=[]),"<actual patched methods>","exec"),namespace)
    return namespace["ChatMessageTable"]()

async def smoke(root):
    methods=load_methods(root)
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/"db.sqlite"
        now=int(time.time())
        with sqlite3.connect(path) as db:
            db.executescript("""PRAGMA foreign_keys=ON;
              CREATE TABLE chat(id TEXT PRIMARY KEY,user_id TEXT,meta JSON,title TEXT,created_at INTEGER);
              CREATE TABLE chat_message(id TEXT PRIMARY KEY,chat_id TEXT REFERENCES chat(id) ON DELETE CASCADE,
                user_id TEXT,role TEXT,model_id TEXT,created_at INTEGER,usage JSON,meta JSON,output JSON);
              CREATE TABLE test_group_members(user_id TEXT,group_id TEXT);
              INSERT INTO chat VALUES('c','u','{}','secret',1700000000),('empty','u','{}','empty',1700000000),('other','v','{}','other',1700000000);
              INSERT INTO test_group_members VALUES('u','g');""")
            db.executemany("INSERT INTO chat_message VALUES(?,?,?,?,?,?,?,?,?)",[
                ("m1","c","u","user",None,now-120,None,None,None),
                ("m2","c","u","assistant","a",now-60,'{"input_tokens":10,"output_tokens":5}','{"model_name":"A"}','[{"type":"function_call","name":"search"}]'),
                ("m3","other","v","assistant","b",now-60,'{"input_tokens":4,"output_tokens":2}',None,None)])
            db.commit();activate(db)
            db.execute("UPDATE chat_message SET usage=? WHERE id='m2'",('{"input_tokens":100,"output_tokens":99}',))
            for user,model,inp,out in [("u","a",20,10),("u","background-model",4,1),("v","b",7,3)]:
                c=Capture(user,model);c.observe({"usage":{"prompt_tokens":inp,"completion_tokens":out}});db.execute(WRITE_SQL,c.record("completed"))
            db.execute("DELETE FROM chat WHERE user_id='u'");db.commit()
        db.close()
        engine=create_async_engine("sqlite+aiosqlite:///"+str(path))
        try:
            async with async_sessionmaker(engine)() as session:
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
        finally:await engine.dispose()
    print("PASS: actual patched native SQL methods, legacy/event reconciliation, group/user isolation, chat deletion")

if __name__=="__main__":asyncio.run(smoke(Path(sys.argv[1])))
