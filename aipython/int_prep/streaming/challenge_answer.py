"""Reference solution: byte-buffered NDJSON with bounded replay history.

One assembler represents one stream. Invalid input permanently fails that
assembler. Earlier accepted frames are not rolled back if a later frame fails.
This protocol is intentionally NDJSON; an SSE provider needs a different parser.
"""

import json


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f"invalid JSON constant: {value}")


class StreamAssembler:
    def __init__(self, max_frame_bytes=4096, max_text_chars=10000, max_events=1000):
        for value in (max_frame_bytes, max_text_chars, max_events):
            if type(value) is not int or value <= 0:
                raise ValueError("limits must be positive integers")
        self.max_frame_bytes = max_frame_bytes
        self.max_text_chars = max_text_chars
        self.max_events = max_events
        self.text = ""
        self.done = False
        self._failed = False
        self._buffer = b""
        self._history = []

    def _accept(self, line):
        if len(line) > self.max_frame_bytes:
            raise ValueError("frame exceeds byte limit")
        event = json.loads(
            line.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
        if not isinstance(event, dict) or event.get("type") not in ("delta", "done"):
            raise ValueError("invalid event type")
        fields = (
            {"seq", "type", "text"} if event["type"] == "delta" else {"seq", "type"}
        )
        if set(event) != fields or type(event["seq"]) is not int or event["seq"] < 0:
            raise ValueError("invalid event schema or sequence")
        if event["type"] == "delta" and not isinstance(event["text"], str):
            raise ValueError("delta text must be a string")
        sequence = event["seq"]
        if sequence < len(self._history):
            if self._history[sequence] != event:
                raise ValueError("conflicting replay")
            return ""
        if self.done or sequence != len(self._history):
            raise ValueError("event after done or sequence gap")
        if len(self._history) >= self.max_events:
            raise ValueError("event count exceeds limit")
        added = event.get("text", "")
        if len(self.text) + len(added) > self.max_text_chars:
            raise ValueError("generated text exceeds limit")
        self.text += added
        self._history.append(event)
        self.done = event["type"] == "done"
        return added

    def feed(self, data: bytes) -> str:
        """Buffer partial bytes and return only text from newly accepted frames."""
        if self._failed:
            raise ValueError("stream has already failed")
        try:
            if not isinstance(data, bytes):
                raise ValueError("feed requires bytes")
            self._buffer += data
            added = []
            while b"\n" in self._buffer:
                line, self._buffer = self._buffer.split(b"\n", 1)
                added.append(self._accept(line))
            if len(self._buffer) > self.max_frame_bytes:
                raise ValueError("unfinished frame exceeds byte limit")
            return "".join(added)
        except (ValueError, RecursionError) as exc:
            self._failed = True
            raise ValueError(str(exc)) from exc

    def finish(self) -> str:
        """Require complete framing and an explicit terminal event."""
        if self._failed or self._buffer or not self.done:
            self._failed = True
            raise ValueError("incomplete or failed stream")
        return self.text


def demonstrate():
    events = [
        {"seq": 0, "type": "delta", "text": "hello 🌱"},
        {"seq": 1, "type": "done"},
    ]
    wire = b"".join(
        (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8")
        for event in events
    )
    stream = StreamAssembler()
    for byte in wire:
        stream.feed(bytes([byte]))
    print("Byte-by-byte Unicode stream:", stream.finish())
    print("Exact replay emits nothing:", stream.feed(wire) == "")


if __name__ == "__main__":
    demonstrate()
