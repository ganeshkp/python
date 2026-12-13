import json

import pytest

from SYNGENTA.interview_practice.streaming.challenge_answer import StreamAssembler


def frame(seq, text=None):
    event = {"seq": seq, "type": "done" if text is None else "delta"}
    if text is not None:
        event["text"] = text
    return (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8")


def test_every_byte_boundary():
    """Reconstruct Unicode text across every possible two-chunk byte split."""
    wire = frame(0, "hello 🌱") + frame(1, " world") + frame(2)
    for cut in range(len(wire) + 1):
        stream = StreamAssembler()
        added = stream.feed(wire[:cut]) + stream.feed(wire[cut:])
        assert added == "hello 🌱 world", f"failed split at byte {cut}"
        assert stream.finish() == added


def test_byte_by_byte():
    """Buffer multiple partial frames without losing previous deltas."""
    stream = StreamAssembler()
    emitted = "".join(stream.feed(bytes([byte])) for byte in frame(0, "🌱") + frame(1))
    assert emitted == "🌱"
    assert stream.finish() == "🌱"


def test_exact_replay():
    """Ignore identical replayed events before and after completion."""
    stream = StreamAssembler()
    assert stream.feed(frame(0, "hello")) == "hello"
    assert stream.feed(frame(0, "hello")) == ""
    stream.feed(frame(1))
    assert stream.feed(frame(0, "hello") + frame(1)) == ""
    assert stream.finish() == "hello"


@pytest.mark.parametrize(
    "prefix,invalid",
    [
        (frame(0, "a"), frame(0, "b")),
        (b"", frame(1, "a")),
        (frame(0), frame(1, "late")),
    ],
)
def test_conflicting_replay_and_gap(prefix, invalid):
    """Reject conflicting sequence reuse, gaps, and new events after done."""
    stream = StreamAssembler()
    stream.feed(prefix)
    with pytest.raises(ValueError):
        stream.feed(invalid)
    with pytest.raises(ValueError):
        stream.finish()


@pytest.mark.parametrize("wire", [b"", frame(0, "a"), frame(0)[:-1]])
def test_truncated_stream(wire):
    """Require both complete newline framing and an explicit done event."""
    stream = StreamAssembler()
    stream.feed(wire)
    with pytest.raises(ValueError):
        stream.finish()


@pytest.mark.parametrize(
    "wire",
    [
        b"\xff\n",
        b"not-json\n",
        b'{"seq":true,"type":"done"}\n',
        b'{"seq":0,"type":"unknown"}\n',
        b'{"seq":0,"type":"done","extra":1}\n',
        b'{"seq":0,"seq":0,"type":"done"}\n',
        b'{"seq":0,"type":"delta","text":2}\n',
    ],
)
def test_invalid_frames_fail_permanently(wire):
    """Reject malformed UTF-8, JSON, schemas, and duplicate keys without recovery."""
    stream = StreamAssembler()
    with pytest.raises(ValueError):
        stream.feed(wire)
    with pytest.raises(ValueError):
        stream.feed(frame(0))


@pytest.mark.parametrize(
    "limits,wire",
    [
        ({"max_frame_bytes": 10}, b"x" * 11),
        ({"max_frame_bytes": 10}, frame(0, "a")),
        ({"max_text_chars": 2}, frame(0, "ab") + frame(1, "c")),
        ({"max_events": 1}, frame(0, "a") + frame(1)),
    ],
)
def test_resource_limits(limits, wire):
    """Bound partial frames, completed frames, total text, and replay history."""
    with pytest.raises(ValueError):
        StreamAssembler(**limits).feed(wire)
