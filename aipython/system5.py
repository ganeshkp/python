"""Day 5 | API reliability | 22 December 2026
Reliable retries for an idempotent HTTP read.

retry_read invokes a zero-argument callable up to three times by default,
including the initial attempt. It retries TimeoutError and HTTP 429, 502,
503 and 504. Each delay uses full jitter in a window starting at 100 ms
and doubling to 2 seconds. A server Retry-After minimum can exceed that cap.
The function returns the last (status, retry_after_seconds) pair, re-raises
a final timeout and propagates unrelated errors. It never sleeps after the
last attempt. A nonpositive attempt count raises ValueError.

This is a synchronous policy helper. It does not send HTTP requests or
enforce an overall deadline. Use only for operations safe to repeat.
Injected sleep and random functions make the eight tests deterministic.

Python 3.10+, standard library only. Run: python system5.py
Example below simulates 503, 429, success on an idempotent read.
The HTTP adapter supplies integer statuses, parsed nonnegative Retry-After
seconds (zero if absent), and enforces its own per-call timeout.
For A attempts: O(A) control work, O(1) extra space excluding the operation,
test mocks and result. Total latency includes all calls and sleeps.
"""

import random
import time
import unittest
from unittest.mock import Mock


def retry_read(call, attempts=3, *, sleep=time.sleep, uniform=random.uniform):
    if attempts < 1:
        raise ValueError("attempts must be positive")
    ceiling = 0.1
    for n in range(1, attempts + 1):
        try:
            status, after = call()
        except TimeoutError:
            if n == attempts:
                raise
            after = 0
        else:
            if status not in (429, 502, 503, 504) or n == attempts:
                return status, after
        # Cap only the jitter window. Respect the server's minimum.
        sleep(max(after, uniform(0, ceiling)))
        ceiling = min(2.0, 2 * ceiling)


class Tests(unittest.TestCase):
    def setUp(self):
        self.pause = Mock()
        self.read = Mock()

    def run_read(self, events, attempts=3):
        self.read.side_effect = events
        return retry_read(
            self.read, attempts, sleep=self.pause, uniform=lambda low, high: high
        )

    def delays(self):
        return [args.args[0] for args in self.pause.call_args_list]

    def test_recovery(self):
        self.assertEqual(self.run_read([(503, 0), (429, 3), (200, 0)]), (200, 0))
        self.assertEqual(self.delays(), [0.1, 3])

    def test_statuses(self):
        for code in (429, 502, 503, 504):
            self.assertEqual(self.run_read([(code, 0), (200, 0)]), (200, 0))

    def test_final_response(self):
        self.assertEqual(self.run_read([(503, 0)] * 3), (503, 0))
        self.assertEqual(self.delays(), [0.1, 0.2])

    def test_no_retry(self):
        for code in (200, 400, 401, 404, 500):
            self.assertEqual(self.run_read([(code, 0)]), (code, 0))
        self.pause.assert_not_called()

    def test_cap(self):
        self.run_read([(502, 0)] * 8, 8)
        self.assertEqual(self.delays(), [0.1, 0.2, 0.4, 0.8, 1.6, 2, 2])

    def test_timeout(self):
        error = TimeoutError("last")
        with self.assertRaises(TimeoutError) as ctx:
            self.run_read([TimeoutError(), error], 2)
        self.assertIs(ctx.exception, error)
        self.assertEqual(self.delays(), [0.1])

    def test_unexpected(self):
        with self.assertRaises(ValueError):
            self.run_read([ValueError()])
        self.pause.assert_not_called()

    def test_zero(self):
        with self.assertRaises(ValueError):
            self.run_read([], 0)
        self.read.assert_not_called()


if __name__ == "__main__":
    example = Mock(side_effect=[(503, 0), (429, 1), (200, 0)])
    print(retry_read(example, sleep=lambda s: print("Wait", s, "seconds")))
    unittest.main(verbosity=2)
