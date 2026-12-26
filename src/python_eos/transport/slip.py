from __future__ import annotations

SLIP_END = 0xC0
SLIP_ESC = 0xDB
SLIP_ESC_END = 0xDC
SLIP_ESC_ESC = 0xDD


def slip_encode(payload: bytes) -> bytes:
    """Encode an OSC packet using RFC 1055 SLIP framing (with leading & trailing END)."""
    out = bytearray([SLIP_END])
    for byte in payload:
        if byte == SLIP_END:
            out.extend((SLIP_ESC, SLIP_ESC_END))
        elif byte == SLIP_ESC:
            out.extend((SLIP_ESC, SLIP_ESC_ESC))
        else:
            out.append(byte)
    out.append(SLIP_END)
    return bytes(out)


class SlipDecoder:
    """Incremental RFC 1055 SLIP frame decoder for TCP byte streams."""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._in_escape = False

    def feed(self, chunk: bytes) -> list[bytes]:
        frames: list[bytes] = []
        for byte in chunk:
            if self._in_escape:
                self._in_escape = False
                if byte == SLIP_ESC_END:
                    self._buffer.append(SLIP_END)
                elif byte == SLIP_ESC_ESC:
                    self._buffer.append(SLIP_ESC)
                else:
                    # Protocol error recovery: append raw byte
                    self._buffer.append(byte)
                continue

            if byte == SLIP_END:
                if self._buffer:
                    frames.append(bytes(self._buffer))
                    self._buffer.clear()
            elif byte == SLIP_ESC:
                self._in_escape = True
            else:
                self._buffer.append(byte)
        return frames
