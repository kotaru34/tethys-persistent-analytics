# Inference telemetry (CP05)
The native Usage and Analytics views display independent generation events
after cutover. Historical message counters are not presented as measured
generation timings. Requests and their terminal statuses are counted separately
from chat messages. The token-coverage ratio exposes incomplete provider usage.
Metrics include TTFT, total elapsed, backend prefill/decode duration and
speed, input/output/cached/reasoning tokens and optional speculative draft
counters. NInfer's predicted_per_second is used as reported, not recomputed
from total wall time. End-to-end output rate is separately labelled.
For Ollama-style timing fields, nanoseconds are converted to milliseconds.
A measured zero and a missing field are distinct. Means are per-request
arithmetic means, not hardware throughput across parallel requests.
User scope is derived from the verified account, admin account selection is
privileged. Dates are local calendar dates with an IANA timezone; ranges are
limited to 366 days. No individual prompt or response is returned.

Set TETHYS_INCLUDE_USAGE_MODELS to a JSON array of exact model IDs that
support OpenAI stream_options.include_usage, e.g. ["local-model"]. This is
opt-in, and existing stream options are preserved. NInfer's inspected
openai_chat_response.cpp returns usage plus timings on the final stream
chunk when this option is enabled. No actual NInfer server was contacted.
Other providers or alternate OWUI paths may not expose all counters.
