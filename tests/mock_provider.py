"""Local deterministic OpenAI-compatible test provider. No network dependencies."""
import json
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

MODEL="tethys-ci-model"
USAGE={"prompt_tokens":12,"completion_tokens":4,"total_tokens":16,
       "prompt_tokens_details":{"cached_tokens":8},"completion_tokens_details":{"reasoning_tokens":2}}
TIMINGS={"prompt_n":4,"cache_n":8,"prompt_ms":20,"prompt_per_second":200,
         "predicted_n":4,"predicted_ms":150,"predicted_per_second":20}
class Handler(BaseHTTPRequestHandler):
    def output(self,obj,status=200):
        b=json.dumps(obj).encode();self.send_response(status);self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
    def do_GET(self):
        if self.path.split("?")[0]=="/v1/models":
            self.output({"object":"list","data":[{"id":MODEL,"object":"model","created":1,"owned_by":"ci"}]})
        else:self.output({"error":"not found"},404)
    def do_POST(self):
        if self.path!="/v1/chat/completions":
            self.output({"error":"not found"},404);return
        payload=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        common={"id":"chatcmpl-fixture","created":1,"model":MODEL}
        if payload.get("stream"):
            self.send_response(200);self.send_header("Content-Type","text/event-stream");self.end_headers()
            def chunk(**kwargs):
                self.wfile.write(b"data: "+json.dumps({**common,"object":"chat.completion.chunk",**kwargs}).encode()+b"\n\n")
                self.wfile.flush()
            chunk(choices=[{"index":0,"delta":{"role":"assistant","content":""},"finish_reason":None}])
            chunk(choices=[{"index":0,"delta":{"content":"fixture answer"},"finish_reason":None}])
            chunk(choices=[{"index":0,"delta":{},"finish_reason":"stop"}])
            if (payload.get("stream_options") or {}).get("include_usage"):
                chunk(choices=[],usage=USAGE,timings=TIMINGS)
            self.wfile.write(b"data: [DONE]\n\n");self.wfile.flush()
        else:
            self.output({**common,"object":"chat.completion","choices":[{"index":0,"message":{"role":"assistant","content":"fixture answer"},"finish_reason":"stop"}],"usage":USAGE,"timings":TIMINGS})

if __name__=="__main__":ThreadingHTTPServer(("127.0.0.1",18081),Handler).serve_forever()
