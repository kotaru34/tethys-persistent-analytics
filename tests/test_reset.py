import unittest,sqlite3
from open_webui_extension.cutover import activate
from open_webui_extension.reset import reset_account
from open_webui_extension.generation import Capture,START_SQL,FINISH_SQL

class Reset(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.executescript("""CREATE TABLE chat(id TEXT PRIMARY KEY,user_id TEXT,meta JSON,created_at INTEGER);
         CREATE TABLE chat_message(id TEXT PRIMARY KEY,chat_id TEXT,user_id TEXT,role TEXT,model_id TEXT,created_at INTEGER,usage JSON,meta JSON,output JSON);
         INSERT INTO chat VALUES('c','u','{}',100),('other','v','{}',100);
         INSERT INTO chat_message VALUES('m','c','u','assistant','a',100,'{"input_tokens":10}',NULL,NULL),('v','other','v','assistant','a',100,'{"input_tokens":5}',NULL,NULL);""")
        activate(self.db)
    def tearDown(self):self.db.close()
    def test_reset_and_no_resurrection(self):
        c=Capture("u","a","c");c.started_at=150
        self.db.execute(START_SQL,c.record("started"));self.db.commit()
        self.assertEqual(reset_account(self.db,"u",200),201)
        c.observe({"usage":{"prompt_tokens":50}})
        self.db.execute(FINISH_SQL,c.record("completed"))
        self.db.execute("UPDATE chat_message SET usage='{}' WHERE id='m'")
        self.db.execute("UPDATE chat SET meta='{}' WHERE id='c'")
        self.db.commit()
        activate(self.db)
        self.assertEqual(self.db.execute("SELECT count(*) FROM tethys_usage_record WHERE user_id='u'").fetchone()[0],0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM tethys_usage_record WHERE user_id='v'").fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM tethys_analytics_message WHERE user_id='u'").fetchone()[0],0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM tethys_analytics_chat_record WHERE user_id='u'").fetchone()[0],0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM chat").fetchone()[0],2)
        self.db.execute(START_SQL,c.record("started"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM tethys_generation_event").fetchone()[0],0)
        new=Capture("u","a","c");new.started_at=201
        self.db.execute(START_SQL,new.record("started"));new.observe({"usage":{"prompt_tokens":7}})
        self.db.execute(FINISH_SQL,new.record("completed"))
        self.db.execute("INSERT INTO chat_message VALUES('new','c','u','assistant','a',201,NULL,NULL,NULL)")
        self.db.commit()
        self.assertEqual(self.db.execute("SELECT count(*) FROM tethys_usage_record WHERE user_id='u'").fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM tethys_analytics_message WHERE user_id='u'").fetchone()[0],1)
