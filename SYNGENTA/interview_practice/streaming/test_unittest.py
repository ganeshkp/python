import json
import unittest

from SYNGENTA.interview_practice.streaming.challenge_answer import StreamAssembler


def frame(seq, text=None):
    event = {"seq": seq, "type": "done" if text is None else "delta"}
    if text is not None:
        event["text"] = text
    return (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8")


class StreamingTests(unittest.TestCase):
    def test_every_byte_boundary(self):
        """Reconstruct Unicode text across every possible two-chunk byte split."""
        wire = frame(0, "hello 🌱") + frame(1, " world") + frame(2)
        for cut in range(len(wire) + 1):
            with self.subTest(cut=cut):
                stream = StreamAssembler()
                added = stream.feed(wire[:cut]) + stream.feed(wire[cut:])
                self.assertEqual(added, "hello 🌱 world")
                self.assertEqual(stream.finish(), added)

    def test_byte_by_byte(self):
        """Buffer multiple partial frames without losing previous deltas."""
        stream = StreamAssembler()
        emitted = "".join(
            stream.feed(bytes([byte])) for byte in frame(0, "🌱") + frame(1)
        )
        self.assertEqual(emitted, "🌱")
        self.assertEqual(stream.finish(), "🌱")

    def test_exact_replay(self):
        """Ignore identical replayed events before and after completion."""
        stream = StreamAssembler()
        self.assertEqual(stream.feed(frame(0, "hello")), "hello")
        self.assertEqual(stream.feed(frame(0, "hello")), "")
        stream.feed(frame(1))
        self.assertEqual(stream.feed(frame(0, "hello") + frame(1)), "")
        self.assertEqual(stream.finish(), "hello")

    def test_conflicting_replay_and_gap(self):
        """Reject conflicting sequence reuse, gaps, and new events after done."""
        for prefix, invalid in (
            (frame(0, "a"), frame(0, "b")),
            (b"", frame(1, "a")),
            (frame(0), frame(1, "late")),
        ):
            with self.subTest(invalid=invalid):
                stream = StreamAssembler()
                stream.feed(prefix)
                with self.assertRaises(ValueError):
                    stream.feed(invalid)
                with self.assertRaises(ValueError):
                    stream.finish()

    def test_truncated_stream(self):
        """Require both complete newline framing and an explicit done event."""
        for wire in (b"", frame(0, "a"), frame(0)[:-1]):
            with self.subTest(wire=wire):
                stream = StreamAssembler()
                stream.feed(wire)
                with self.assertRaises(ValueError):
                    stream.finish()

    def test_invalid_frames_fail_permanently(self):
        """Reject malformed UTF-8, JSON, schemas, and duplicate keys without recovery."""
        invalid = [
            b"\xff\n",
            b"not-json\n",
            b'{"seq":true,"type":"done"}\n',
            b'{"seq":0,"type":"unknown"}\n',
            b'{"seq":0,"type":"done","extra":1}\n',
            b'{"seq":0,"seq":0,"type":"done"}\n',
            b'{"seq":0,"type":"delta","text":2}\n',
        ]
        for wire in invalid:
            with self.subTest(wire=wire):
                stream = StreamAssembler()
                with self.assertRaises(ValueError):
                    stream.feed(wire)
                with self.assertRaises(ValueError):
                    stream.feed(frame(0))

    def test_resource_limits(self):
        """Bound partial frames, completed frames, total text, and replay history."""
        cases = [
            ({"max_frame_bytes": 10}, b"x" * 11),
            ({"max_frame_bytes": 10}, frame(0, "a")),
            ({"max_text_chars": 2}, frame(0, "ab") + frame(1, "c")),
            ({"max_events": 1}, frame(0, "a") + frame(1)),
        ]
        for limits, wire in cases:
            with self.subTest(limits=limits), self.assertRaises(ValueError):
                StreamAssembler(**limits).feed(wire)


if __name__ == "__main__":
    unittest.main()
