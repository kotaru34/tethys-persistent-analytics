import unittest,tempfile
from pathlib import Path
from energy import store

class EnergyReset(unittest.TestCase):
    def test_account_reset_conserves_physical_energy_and_future_spans(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"energy.db";store.init(p)
            t=1767225600
            store.begin(p,"a","gpu","u",False,t);store.begin(p,"b","gpu","v",False,t+5)
            store.record(p,"gpu",t,t+10,1280,"counter",28)
            self.assertAlmostEqual(store.reset_account(p,"u"),750)
            self.assertAlmostEqual(store.reset_account(p,"u"),0)
            store.record(p,"gpu",t+10,t+12,256,"counter",28)
            with store.connect(p) as db:
                row=db.execute("SELECT sum(total),sum(idle),sum(background),sum(unassigned) FROM energy_minute").fetchone()
                users=db.execute("SELECT user_id,sum(joules) FROM energy_account_minute GROUP BY user_id").fetchall()
                self.assertEqual(tuple(row),(1536,336,0,850))
                self.assertEqual([tuple(x) for x in users],[("v",350)])
                self.assertAlmostEqual(row[0],sum(row[1:])+sum(x[1] for x in users))
            store.finish(p,"a",t+12);store.finish(p,"b",t+12)
            store.begin(p,"new","gpu","u",False,t+12)
            store.record(p,"gpu",t+12,t+14,256,"counter",28)
            with store.connect(p) as db:
                self.assertEqual(db.execute("SELECT joules FROM energy_account_minute WHERE user_id='u'").fetchone()[0],200)
