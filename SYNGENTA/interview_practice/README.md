# AI Python engineer interview practice

Five original practice exercises inspired by the **format** of your RAG coding
challenge. These are newly written preparation material, not official Syngenta
questions or claims about what the company will ask.

Each exercise has the same four files:

- `challenge_original.py`: intentionally flawed code, candidate brief, public
  contracts, tasks, and runnable demonstrations of the reported problems.
- `challenge_answer.py`: a reference implementation with explanations in comments.
- `test_unittest.py`: standard-library regression tests, including subtests.
- `test_pytest.py`: equivalent pytest coverage using fixtures/parametrization where useful.

Every test has a brief description. All model/provider behavior is simulated
locally. No API keys, network calls, model downloads, or paid services are needed.
Python 3.11+ is required. Only the pytest suite needs an external package (`pytest`);
it does not require `pytest-asyncio`.

| Exercise | Concepts and failure modes | Time | Files |
|---|---|---|---|
| 1. Tool-calling agents | Trust boundaries, authorization, tool schemas, indirect prompt injection, idempotency, bounded execution | 60–90 min | [Challenge](tool_agent/challenge_original.py) · [Answer](tool_agent/challenge_answer.py) |
| 2. Async inference | Backpressure, input ordering, transient retries, deadlines, cancellation, cache isolation | 75–90 min | [Challenge](async_inference/challenge_original.py) · [Answer](async_inference/challenge_answer.py) |
| 3. ML evaluation | Train/validation/test separation, preprocessing leakage, threshold selection, precision/recall/F1, duplicate IDs | 60–90 min | [Challenge](ml_evaluation/challenge_original.py) · [Answer](ml_evaluation/challenge_answer.py) |
| 4. Structured LLM output | Strict JSON parsing, schema/type validation, decimal precision, source identity, confidence validation | 60–75 min | [Challenge](structured_output/challenge_original.py) · [Answer](structured_output/challenge_answer.py) |
| 5. Streaming responses | Incremental byte parsing, Unicode boundaries, sequence/replay handling, completion, resource limits | 75–90 min | [Challenge](streaming/challenge_original.py) · [Answer](streaming/challenge_answer.py) |

## How to practice

1. Read only the original file's candidate brief and run its demonstration.
2. Before editing, explain each symptom, its root cause, and its impact. Prioritize
   security/data correctness, then resilience and performance.
3. Copy the original to `challenge_working.py` in the same folder and implement
   your solution there. Preserve the documented public methods and functions.
4. Write your own tests first. Include one happy path, one invalid input, one
   boundary case, and one regression that proves the original bug.
5. Compare against the provided test files. They import `challenge_answer` by
   default; change that import to `challenge_working` in both files to test your
   implementation. Keep the original file intact for comparison.
6. Read the reference answer and [answer guide](ANSWER_GUIDE.md) after your attempt.
   Explain any different choices you made and which guarantees they provide.

The demonstration functions print illustrative outcomes. The test suites perform
assertions; successful demonstration output alone is not sufficient validation.

## Run commands

Run commands from the repository root (`/root/projects/python`). For example:

```bash
python SYNGENTA/interview_practice/tool_agent/challenge_original.py
python SYNGENTA/interview_practice/tool_agent/challenge_answer.py

python -m unittest SYNGENTA.interview_practice.tool_agent.test_unittest -v
python -m pytest SYNGENTA/interview_practice/tool_agent/test_pytest.py -v
```

Replace `tool_agent` with another folder from the table. To run all unittest tests:

```bash
python -m unittest discover -s SYNGENTA/interview_practice -p 'test_unittest.py' -t . -v
```

To run only the pytest-style tests (shell glob expanded by Bash):

```bash
python -m pytest SYNGENTA/interview_practice/*/test_pytest.py -v
```

Your existing `fastapi_env` environment contains pytest. If your active Python
does not, use that environment without changing project dependencies:

```bash
conda run -n fastapi_env python -m pytest SYNGENTA/interview_practice/*/test_pytest.py -v
```

The commands above select the five new exercises. Running pytest on the entire
directory also collects unittest classes and any existing RAG tests placed here.

## Discussion practice

After each exercise, answer these aloud:

- What exact input triggers each defect? What is the observed incorrect result?
- Which data is trusted, and which validation must run before using a cache?
- Which exceptions are recoverable? What gets cancelled, skipped, or rejected?
- Which guarantees hold only inside this process, and which need shared storage?
- What would you measure in production: accuracy, error rate, latency, throughput,
  retries, cost, token usage, or rejected actions?
- What does the solution deliberately not guarantee?

Suggested self-review: correctness 35%, regression tests 25%, explanation of root
causes 20%, code clarity 10%, and production tradeoffs 10%. This is a practice
rubric, not a company hiring rubric.
