import json,sqlite3,unittest
from open_webui_extension.ledger import install,TABLE

class Retention(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:'); self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('''CREATE TABLE chat(id TEXT PRIMARY KEY, title TEXT);
        CREATE TABLE chat_message(id TEXT PRIMARY KEY,chat_id TEXT REFERENCES chat(id) ON DELETE CASCADE,
        user_id TEXT,role TEXT,model_id TEXT,created_at INTEGER,usage JSON,meta JSON,output JSON,content TEXT);
        INSERT INTO chat VALUES ('c','private title');''')
    def tearDown(self):
        self.db.close()
    def add(self,id='m',user='u',role='assistant'):
        self.db.execute('INSERT INTO chat_message VALUES (?,?,?,?,?,?,?,?,?,?)',(id,'c',user,role,'model',1710000000,json.dumps({'prompt_tokens':5,'completion_tokens':2,'secret':'secret-value'}),json.dumps({'model_name':'Model','secret':'private-meta'}),json.dumps([{'type':'function_call','name':'search','arguments':'private-args'},{'type':'function_call_output','output':'private-output'}]),'private-content'));self.db.commit()
    def test_seed_delete_and_privacy(self):
        self.add();install(self.db)
        row=self.db.execute(f'SELECT usage,meta,output FROM {TABLE}').fetchone();self.assertEqual(json.loads(row[0]),{'prompt_tokens':5,'completion_tokens':2});self.assertEqual(json.loads(row[1]),{'model_name':'Model'});self.assertEqual(json.loads(row[2]),[{'type':'tool_call','name':'search'}]);self.assertNotIn('private',str(row))
        self.db.execute("DELETE FROM chat WHERE id='c'");self.db.commit();self.assertEqual(self.db.execute('SELECT count(*) FROM chat_message').fetchone()[0],0);self.assertEqual(self.db.execute(f'SELECT count(*) FROM {TABLE}').fetchone()[0],1)
        install(self.db);self.assertEqual(self.db.execute(f'SELECT count(*) FROM {TABLE}').fetchone()[0],1)
    def test_live_updates(self):
        install(self.db);self.add();self.db.execute("UPDATE chat_message SET usage=? WHERE id='m'",(json.dumps({'input_tokens':7,'output_tokens':0}),));self.db.commit();self.db.execute("UPDATE chat_message SET usage=NULL WHERE id='m'");self.db.commit();self.assertEqual(json.loads(self.db.execute(f'SELECT usage FROM {TABLE}').fetchone()[0]),{'input_tokens':7,'output_tokens':0})
    def test_user_isolation_and_bulk_delete(self):
        self.add('a','u1');self.add('b','u2');install(self.db);self.db.execute('DELETE FROM chat_message');self.db.commit();self.assertEqual(self.db.execute(f'SELECT count(*) FROM {TABLE} WHERE user_id=?',('u1',)).fetchone()[0],1);self.assertEqual(self.db.execute(f'SELECT count(*) FROM {TABLE}').fetchone()[0],2)
    def test_schema_refusal_atomic(self):
        other=sqlite3.connect(':memory:')
        with self.assertRaises(RuntimeError):install(other)
        self.assertEqual(other.execute("SELECT count(*) FROM sqlite_master WHERE name LIKE 'tethys_%'").fetchone()[0],0)
        other.close()

if __name__=='__main__':unittest.main()
