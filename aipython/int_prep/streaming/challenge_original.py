"""EXERCISE 5 — Streaming generation and incremental protocols (75–90 minutes).

A provider emits UTF-8 newline-delimited JSON (NDJSON), not SSE. Network chunks
can split anywhere, even inside a Unicode character or JSON string. Delta frames
are {"seq": 0, "type": "delta", "text": "hello"}; a final frame is
{"seq": 1, "type": "done"}. Sequence numbers start at zero and are contiguous.

Preserve StreamAssembler.feed(data: bytes) -> str and finish() -> str. feed returns
only newly accepted text; finish returns all text and requires a done frame.
Ignore exact replayed frames, but reject conflicting replays, gaps, unknown keys,
bad types, invalid UTF-8, invalid JSON, missing newline, and new frames after done.
Enforce max_frame_bytes, max_text_chars, and max_events (including done). Malformed
input makes the assembler terminally failed; do not attempt ambiguous recovery.
Fix per-chunk decoding and lost text. Add tests across every byte split, replay,
truncation, completion, and resource limits. Discuss backpressure and reconnects.
All inputs are local bytes; no streaming provider or network is used.
"""

import json


class StreamAssembler:
    def __init__(self, max_frame_bytes=4096, max_text_chars=10000, max_events=1000):
        self.text = ""
        self.done = False

    def feed(self, data: bytes) -> str:
        added = ""
        for line in data.decode("utf-8").splitlines():
            event = json.loads(line)
            if event["type"] == "delta":
                self.text = event["text"]
                added += event["text"]
            else:
                self.done = True
        return added

    def finish(self) -> str:
        return self.text


def demonstrate():
    frames = [
        b'{"seq":0,"type":"delta","text":"hello "}\n',
        b'{"seq":1,"type":"delta","text":"world"}\n',
        b'{"seq":2,"type":"done"}\n',
    ]
    stream = StreamAssembler()
    for frame in frames:
        stream.feed(frame)
    print("Earlier tokens lost:", stream.finish())
    print("Replay emitted twice:", stream.feed(frames[1]))
    try:
        StreamAssembler().feed(frames[0][:12])
    except (ValueError, UnicodeError) as exc:
        print("Partial network chunk crashed:", type(exc).__name__)
    print("Missing done accepted:", StreamAssembler().finish())


if __name__ == "__main__":
    demonstrate()
