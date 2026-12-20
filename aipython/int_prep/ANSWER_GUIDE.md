# Reference answers and root causes

Contains spoilers. Attempt each original file before reading its section.
These solutions use small deterministic examples to make engineering guarantees
testable; they are not complete production AI platforms.

## 1. Tool-calling agents

[Original](tool_agent/challenge_original.py) · [Answer](tool_agent/challenge_answer.py)

| Original defect | Root cause | Fix and purpose |
|---|---|---|
| Cross-tenant reads and closes | Ticket lookup trusts a model-supplied ID without checking ownership | Check tenant ownership before executing or replaying any call |
| Viewer can close a ticket | Dispatch has no role policy | Allow reads to viewers/operators; require operator for closing |
| Model impersonates admin in audit | `acting_user` comes from tool arguments | Reject unexpected arguments and record the authenticated user |
| Ticket content triggers a tool | A retrieved `next_call` is promoted into executable agent control flow | Treat returned content as data; only dispatch explicitly supplied validated calls |
| Unknown tool acts like a read | All non-close names fall through to the same behavior | Use a small explicit tool allowlist and exact argument schema |
| Retry duplicates audit entries | A cache is written but never consulted for idempotency | Store action signature and result under tenant/user/call ID; replay without another mutation |
| Reused ID hides a changed action | No binding between call ID and request content | Reject IDs reused with a different tool or ticket |
| Stale permission bypass | A replay could return results without reevaluating access | Recheck current tenant and role before consulting cached results |
| Unbounded plans | `max_steps` is unused and retrieved content can append more work | Bound the input plan and never extend it from a tool response |

The in-process lock covers authorization, side effect, audit, and replay storage.
Deep copies prevent callers from changing the stored result. Call IDs are scoped
to identity, so one user's ID cannot suppress another user's action.

Tests cover authorization failures, argument impersonation, indirect instructions,
replay, conflicting IDs, permission revocation, result mutation, and the step cap.
The tool output may still contain a `next_call` field; its presence is harmless
here because no code interprets it as an instruction.

Production discussion: an LLM proposing an authorized action is not proof of human
intent. Sensitive tools may need explicit user approval and contextual policy.
Use durable idempotency records/transactions for external side effects, validate
authentication outside model control, limit output size, and isolate tools. This
example has no persistent ledger, distributed transaction, or automatic rollback
of earlier successful calls when a later call fails.

## 2. Async inference

[Original](async_inference/challenge_original.py) · [Answer](async_inference/challenge_answer.py)

| Original defect | Root cause | Fix and purpose |
|---|---|---|
| Outputs reorder | `as_completed` returns completion order | `gather` returns results in the same order as the supplied tasks |
| Concurrency limit ignored | The semaphore is created but never acquired | Acquire it around each provider attempt, releasing it during retry backoff |
| Wrong model returned from cache | Key includes prompt only | Key by model and exact prompt |
| Caller poisons cached metadata | Cache and caller share nested mutable objects | Deep-copy both storage and returned results |
| Invalid requests are retried | Broad `except Exception` treats every error as transient | Retry only `TransientError` and attempt timeout; propagate permanent errors |
| Attempts can hang | Configured attempt timeout is unused | Wrap provider calls in `asyncio.wait_for` |
| Queueing/backoff exceeds budget | No total per-item deadline | Wrap the whole item operation, including semaphore wait, in a total timeout |
| Work remains after batch failure | A failed await does not cancel and await sibling tasks | Explicitly cancel remaining tasks and gather them with `return_exceptions=True` |

The default is two retries: at most three provider attempts per item. Successful
responses are cached; failures are not. Backoff is exponential with a capped
exponent, and the outer total timeout also bounds backoff. Provider responses
must have a string `text` and the requested `model`.

Tests use events to control task order and cleanup. The only positive waiting
intervals test actual timeout contracts; no test asserts an exact elapsed time.
The unittest suite uses `IsolatedAsyncioTestCase`; pytest uses `asyncio.run`, so
no async pytest plugin is necessary.

Production discussion: add provider-specific error classification, retry-after
support, jitter, admission control, token/rate budgets, observability, cache TTLs,
and bounded batch sizes. Semaphore limits active calls, not the number of tasks
allocated for a huge batch. Deadlines require a provider that cooperates with
cancellation; they cannot stop blocking code or undo a remote completed action.
This client is single-user and single-event-loop; shared use needs identity-aware
cache policy. Concurrent identical misses may perform duplicate work.

## 3. ML evaluation

[Original](ml_evaluation/challenge_original.py) · [Answer](ml_evaluation/challenge_answer.py)

| Original defect | Root cause | Fix and purpose |
|---|---|---|
| Test distribution changes preprocessing | Mean/std fitted on train + validation + test | Fit preprocessing on training values only |
| Test labels influence selected threshold | Threshold maximizes F1 on the test set | Choose threshold on validation, then compute held-out test metrics |
| Duplicate samples leak between splits | IDs are never checked | Reject duplicate IDs both within and across all splits |
| Precision and recall are reversed | False positives and false negatives use the wrong denominators | Precision = TP/(TP+FP); recall = TP/(TP+FN) |
| Input length mismatch is hidden | `zip` silently truncates while accuracy uses the full label count | Validate equal lengths before pairing |
| Invalid labels/features reach scoring | No schema, numeric, or label validation | Require the documented schema, finite features, and integer labels 0/1 |
| Undefined metrics crash or mislead | Empty inputs and zero denominators are unspecified | Return zero for undefined ratios; dataset splits themselves must be nonempty |

The model is intentionally a fixed sigmoid on standardized x, not a learned
logistic regression. The exercise teaches evaluation protocol. For constant
training features, scale is 1. The sigmoid uses separate positive/negative
branches to avoid overflowing `exp` for extreme held-out values. Threshold ties
choose the first candidate, 0.25, making selection deterministic.

Tests assert exact confusion-matrix metrics, train-only mean/std, independence
from held-out features and labels, validation-driven threshold changes, duplicate
rejection, constant training features, and extreme test features.

Production discussion: different IDs can still refer to the same person, field,
or experiment. Use group/time splits when appropriate; fit every preprocessing
stage within the training fold. Evaluate rare-class performance, confidence
intervals, calibration, and distribution drift. Repeatedly tuning from test
results leaks information even if the code keeps splits separate.

## 4. Structured LLM output

[Original](structured_output/challenge_original.py) · [Answer](structured_output/challenge_answer.py)

| Original defect | Root cause | Fix and purpose |
|---|---|---|
| Ambiguous fence removal | `strip` removes a set of characters, not an exact wrapper | Accept only plain JSON or one complete documented JSON fence |
| Missing data becomes invented certainty | Defaults supply currency, ID, and confidence | Require all fields and reject unknown fields |
| Output belongs to another source | Returned invoice ID is trusted | Match the application-supplied source ID |
| Duplicate keys silently overwrite | Default `json.loads` keeps the last occurrence | Detect duplicate keys with `object_pairs_hook` |
| NaN/infinity accepted | Python JSON accepts nonstandard constants by default | Reject constants and require finite, bounded confidence |
| Boolean is treated as confidence 1.0 | `float(True)` succeeds | Explicitly reject bool and require a numeric type |
| Money loses decimal precision | Amount is converted to binary float | Validate bounded decimal-string syntax, then use `Decimal` |
| Impossible date/currency accepted | Fields are returned without domain validation | Check currency allowlist and parse a real ISO calendar date |
| Arbitrarily large output is parsed | No input limit | Enforce a 4096-character limit before parsing |

The result has a `Decimal` amount, a `datetime.date`, and a float confidence.
Callers serializing it back to JSON need an explicit output encoder. A confidence
of 0.9 passes a schema check; it does not establish 90% empirical accuracy.

Tests cover plain/fenced output, decimal/date types, spoofed IDs, invalid fields,
missing/extra keys, duplicates, trailing prose, length limits, leap dates, and
confidence endpoints. No model-generated content is evaluated as Python.

Production discussion: structured decoding can constrain syntax, but validate
the application schema independently. Verify extracted values against source
evidence. A matching invoice ID alone is not proof of factual grounding. Design
bounded retries and human review for uncertain extractions; avoid silently
repairing ambiguous data.

## 5. Streaming responses

[Original](streaming/challenge_original.py) · [Answer](streaming/challenge_answer.py)

| Original defect | Root cause | Fix and purpose |
|---|---|---|
| Partial network chunks crash JSON parsing | Each incoming chunk is treated as complete records | Buffer bytes until newline-delimited frames are complete |
| Unicode characters split across chunks fail | Each chunk is independently decoded as UTF-8 | Decode only complete buffered frames |
| Previous text disappears | Each delta replaces the aggregate text | Append accepted deltas |
| Reconnect duplicates text | No sequence history | Ignore replayed events whose parsed content matches the stored event |
| Conflicting replay changes history | Sequence IDs are not bound to content | Reject a different event with an already-used sequence |
| Gaps and late events are accepted | No state machine for sequence/completion | Require contiguous sequences and reject new events after done |
| Truncated stream appears complete | `finish` returns text without checking framing or done | Require empty pending buffer and an explicit done event |
| Memory grows without limits | No bounds on frames, output, or history | Limit frame bytes, text characters, and unique event count |
| Parser resumes after corrupt input | No terminal failure state | Permanently reject input after a parsing/validation failure |

The replay comparison is equality of parsed event content, so JSON key order or
spacing does not change identity. Byte limits apply to frame contents excluding
the newline. `feed` returns only newly accepted text; `finish` returns all text.
Already-accepted frames are not rolled back if a later frame in the same input
fails, and the caller should discard the failed stream instance.

Tests split a Unicode stream at every byte boundary, feed it byte-by-byte, replay
events, send conflicting/gapped/post-completion frames, omit completion, corrupt
UTF-8/JSON/schema, and exceed each resource limit.

Production discussion: this is NDJSON, not a generic SSE parser. Add transport
timeouts and backpressure outside the parser. Bound transport chunk size too:
an oversized caller-provided byte string is already allocated before `feed`
checks frame sizes. Define reconnect retention, cancellation, usage accounting,
and how partial text is presented after provider failure.
