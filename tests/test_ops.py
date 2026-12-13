import json,sqlite3,tempfile,unittest,stat
from pathlib import Path
from ops.sqlite_maintenance import backup,verify,migrate,restore
from ops.compose_candidate import plan
from ops.energy_health import inspect
from ops.run_collector import arguments
from energy import store

class Ops(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def fixture(self):
        db=self.root/"webui.db"
        with sqlite3.connect(db) as c:
            c.executescript("""PRAGMA journal_mode=WAL;
             CREATE TABLE chat(id TEXT PRIMARY KEY,user_id TEXT,meta JSON,created_at INTEGER);
             CREATE TABLE chat_message(id TEXT PRIMARY KEY,chat_id TEXT,user_id TEXT,role TEXT,model_id TEXT,created_at INTEGER,usage JSON,meta JSON,output JSON);
             INSERT INTO chat VALUES('c','u','{}',100);
             INSERT INTO chat_message VALUES('m','c','u','assistant','a',100,'{"input_tokens":10}',NULL,NULL);""")
        return db
    def test_backup_cutover_restore_separate(self):
        db=self.fixture();b=self.root/"backup.db";new=self.root/"restored.db"
        info=migrate(db,b);self.assertEqual(info,verify(b))
        self.assertEqual(stat.S_IMODE(b.stat().st_mode),0o600)
        with sqlite3.connect(db) as c:
            c.execute("DELETE FROM chat_message")
            self.assertEqual(c.execute("SELECT count(*) FROM tethys_usage_record").fetchone()[0],1)
        restore(b,new)
        with sqlite3.connect(new) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM chat_message").fetchone()[0],1)
            self.assertEqual(c.execute("SELECT count(*) FROM sqlite_master WHERE name='tethys_usage_record'").fetchone()[0],0)
        with self.assertRaises(FileExistsError):restore(b,db)
        with self.assertRaises(FileExistsError):backup(db,b)
    def test_tamper(self):
        b=self.root/"backup.db";backup(self.fixture(),b)
        with b.open("ab") as f:f.write(b"x")
        with self.assertRaises(RuntimeError):verify(b)
    def test_wal_snapshot(self):
        db=self.fixture();b=self.root/"backup.db"
        with sqlite3.connect(db) as c:
            c.execute("INSERT INTO chat VALUES('new','u','{}',200)");c.commit()
            backup(db,b)
            with sqlite3.connect(b) as x:self.assertEqual(x.execute("SELECT count(*) FROM chat").fetchone()[0],2)
    def test_compose_and_health(self):
        p=self.root/"energy.db";store.init(p)
        with self.assertRaises(ValueError):plan("owui","test:latest",self.root,{"a":"GPU-abcd"})
        config=plan("owui","tethys:cp07-abc",self.root,{"a":"GPU-abcd"})
        self.assertEqual(config["services"]["owui"]["volumes"][0]["source"],str(self.root))
        self.assertEqual(json.loads(config["services"]["owui"]["environment"]["TETHYS_GPU_MODELS"]),{"a":"GPU-abcd"})
        self.assertFalse(inspect(p,now=120)["healthy"])
        store.begin(p,"e","GPU-abcd","u",False,58)
        store.record(p,"GPU-abcd",58,60,200,"counter",28)
        a=inspect(p,now=65,window=60)
        self.assertTrue(a["healthy"]);self.assertEqual(a["devices"][0]["coverage_seconds"],2)
        self.assertFalse(inspect(p,now=100,window=60)["healthy"])
    def test_zero_counter_false_health(self):
        p=self.root/"energy.db";store.init(p)
        store.record(p,"GPU-abcd",58,60,0,"counter",28)
        a=inspect(p,now=65,window=60)
        self.assertFalse(a["healthy"])
        self.assertTrue(a["devices"][0]["fresh"])
        self.assertTrue(a["devices"][0]["balanced"])
        self.assertFalse(a["devices"][0]["measurement_valid"])
        self.assertEqual(a["devices"][0]["zero_energy_covered_seconds"],2)
    def test_service_args(self):
        a=arguments({"TETHYS_GPU_UUID":"GPU-abcd","TETHYS_ADAPTIVE_IDLE":"true"})
        self.assertIn("--adaptive",a)
        b=arguments({"TETHYS_GPU_UUID":"GPU-abcd","TETHYS_ENERGY_METHOD":"power"})
        self.assertEqual(b[b.index("--method")+1],"power")
        with self.assertRaises(ValueError):arguments({"TETHYS_GPU_UUID":"bad"})
