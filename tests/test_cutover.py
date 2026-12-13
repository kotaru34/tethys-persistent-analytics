import sqlite3,unittest
from open_webui_extension.cutover import activate
from open_webui_extension.generation import Capture,WRITE_SQL

class Cutover(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.executescript("""PRAGMA foreign_keys=ON;
          CREATE TABLE chat(id TEXT PRIMARY KEY,user_id TEXT,meta JSON,title TEXT,created_at INTEGER);
          CREATE TABLE chat_message(id TEXT PRIMARY KEY,chat_id TEXT REFERENCES chat(id) ON DELETE CASCADE,
            user_id TEXT,role TEXT,model_id TEXT,created_at INTEGER,usage JSON,meta JSON,output JSON);
          INSERT INTO chat VALUES('c','u','{}','secret title',1700000000),('empty','u','{}','empty',1700000000),('internal','u','{"internal":true}','hidden',1700000000);
          INSERT INTO chat_message VALUES('m','c','u','assistant','a',1700000000,'{"input_tokens":10,"output_tokens":5}',NULL,NULL);""")
    def tearDown(self):self.db.close()
    def total(self):
        return self.db.execute("SELECT coalesce(sum(json_extract(usage,'$.input_tokens')),0) FROM tethys_usage_record").fetchone()[0]
    def event(self,n,status="completed"):
        c=Capture("u","a","c");c.observe({"usage":{"prompt_tokens":n}})
        self.db.execute(WRITE_SQL,c.record(status));self.db.commit()
    def test_freeze_and_regeneration(self):
        activate(self.db);self.assertEqual(self.total(),10)
        self.db.execute("""UPDATE chat_message SET usage='{"input_tokens":100}'""");self.db.commit()
        self.event(100);self.event(25)
        self.assertEqual(self.total(),135)
        activate(self.db);self.assertEqual(self.total(),135)
        self.db.execute("DELETE FROM chat");self.db.commit()
        self.assertEqual(self.total(),135)
        self.assertEqual(self.db.execute("SELECT count(*) FROM tethys_analytics_chat_record WHERE internal=0").fetchone()[0],2)
    def test_new_chat_and_incomplete_event(self):
        activate(self.db)
        self.db.execute("INSERT INTO chat VALUES('new','u','{}','private',1700000001)");self.db.commit()
        self.event(20,"started")
        self.assertEqual(self.total(),10)
        self.event(5,"cancelled")
        self.assertEqual(self.total(),15)
        self.assertEqual(self.db.execute("SELECT count(*) FROM tethys_analytics_chat_record WHERE internal=0").fetchone()[0],3)
    def test_projection_excludes_content(self):
        activate(self.db)
        self.assertNotIn("title",[r[1] for r in self.db.execute("PRAGMA table_info(tethys_analytics_chat_record)")])
    def test_refuse_preexisting_events(self):
        from open_webui_extension.ledger import install
        install(self.db);self.event(20)
        with self.assertRaises(RuntimeError):activate(self.db)
        self.assertIsNone(self.db.execute("SELECT value FROM tethys_analytics_state WHERE key='generation_cutover'").fetchone())
