from __future__ import annotations

from python_eos.transport.slip import SLIP_END, SLIP_ESC, SlipDecoder, slip_encode


def test_slip_roundtrip_with_special_bytes() -> None:
    payload = bytes([0x01, SLIP_END, 0x42, SLIP_ESC, 0x99])
    encoded = slip_encode(payload)
    assert encoded[0] == SLIP_END
    assert encoded[-1] == SLIP_END

    decoder = SlipDecoder()
    # Feed byte-by-byte to simulate fragmented TCP chunks
    frames: list[bytes] = []
    for b in encoded:
        frames.extend(decoder.feed(bytes([b])))
    assert frames == [payload]


def test_slip_multiple_frames_in_single_chunk() -> None:
    p1 = b"/eos/ping"
    p2 = b"/eos/out/ping"
    stream = slip_encode(p1) + slip_encode(p2)
    decoder = SlipDecoder()
    assert decoder.feed(stream) == [p1, p2]
