import json,sqlite3,unittest
from open_webui_extension.generation import Capture,EVENT_SCHEMA,WRITE_SQL,clean_usage
class Generation(unittest.TestCase):
    def test_fragmented_stream_and_privacy(self):
        clock=iter([10,10.2,12]).__next__
        c=Capture('user','router','chat',clock=clock)
        chunks=[b'data: {"selected_model_id":"actual","choices":[{"delta":{"content":"private response"}}]}\n\n',b'data: {"usage":{"prompt_tokens":8,"completion_tokens":',b'3,"completion_tokens_details":{"reasoning_tokens":2},"secret":"private usage"}}\r\n\r\ndata: [DONE]\n\n']
        for part in chunks:c.feed(part)
        r=c.record('completed'); self.assertEqual(r['model_id'],'actual');self.assertEqual(r['ttft_ms'],200);self.assertEqual(r['elapsed_ms'],2000);self.assertTrue(c.done)
        self.assertEqual(json.loads(r['usage']),{'input_tokens':8,'output_tokens':3,'reasoning_tokens':2,'total_tokens':11});self.assertNotIn('private',str(r))
    def test_unknown_not_zero_and_nested(self):
        self.assertEqual(clean_usage({'prompt_tokens':0,'completion_tokens':False,'prompt_tokens_details':{'cached_tokens':0}}),{'input_tokens':0,'cached_tokens':0})
    def test_idempotent_event_and_distinct_regeneration(self):
        db=sqlite3.connect(':memory:');db.execute(EVENT_SCHEMA)
        c=Capture('user','model','chat');db.execute(WRITE_SQL,c.record('started'));c.observe({'usage':{'prompt_tokens':9}});r=c.record('completed');db.execute(WRITE_SQL,r);db.execute(WRITE_SQL,r)
        c2=Capture('user','model','chat');db.execute(WRITE_SQL,c2.record('cancelled'))
        self.assertEqual(db.execute('SELECT count(*) FROM tethys_generation_event').fetchone()[0],2);self.assertEqual(db.execute('SELECT status FROM tethys_generation_event WHERE event_id=?',(c.id,)).fetchone()[0],'completed');db.close()
if __name__=='__main__':unittest.main()
