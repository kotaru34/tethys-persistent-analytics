import ast, tempfile, pathlib, unittest, sqlite3
from patch_source import transform, METHODS, HELPERS, git_blob
from open_webui_extension.ledger import install, TABLE

class Patch(unittest.TestCase):
    def fixture(self):
        s='from open_webui.internal.db import Base, get_async_db_context\n'
        for name in sorted(HELPERS): s+=f'\ndef {name}():\n    return ChatMessage.id\n'
        s+='\nclass ChatMessageTable:\n    async def get_messages_by_chat_id(self):\n        return ChatMessage.content\n'
        for name in sorted(METHODS):s+=f'    async def {name}(self):\n        return ChatMessage.id\n'
        return s
    def test_scoped_transform(self):
        source=self.fixture(); result=transform(source); ast.parse(result)
        self.assertIn('return ChatMessage.content',result)
        self.assertEqual(result.count('return AnalyticsMessage.c.id'),len(METHODS|HELPERS))
        self.assertIn('from open_webui.models.tethys_analytics_table import AnalyticsMessage',result)
    def test_refuses_missing_method(self):
        with self.assertRaises(ValueError): transform(self.fixture().replace('get_user_daily_usage','other_method'))
    def test_native_sqlalchemy_mapping(self):
        from sqlalchemy import create_engine,select,func,Integer,cast
        from open_webui_extension.analytics_table import AnalyticsMessage as A
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)/'fixture.db'
            with sqlite3.connect(path) as db:
                db.executescript('''CREATE TABLE chat_message(id TEXT PRIMARY KEY,chat_id TEXT,user_id TEXT,role TEXT,model_id TEXT,created_at INTEGER,usage JSON,meta JSON,output JSON); INSERT INTO chat_message VALUES ('m','c','u','assistant','model',1710000000,'{"input_tokens":5,"output_tokens":2}','{"model_name":"test model"}','[]');''')
                install(db);db.execute('DELETE FROM chat_message')
            db.close()
            engine=create_engine('sqlite:///'+str(path))
            with engine.connect() as conn:
                row=conn.execute(select(func.sum(cast(func.json_extract(A.c.usage,'$.input_tokens'),Integer)),func.max(A.c.meta['model_name'].as_string()),func.count(A.c.id)).where(A.c.user_id=='u')).one()
                self.assertEqual(tuple(row),(5,'test model',1))
            engine.dispose()
if __name__=='__main__':unittest.main()
