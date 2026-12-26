from __future__ import annotations

import asyncio
import contextlib
from typing import Any

from pythonosc.osc_message import OscMessage

from python_eos.transport.client import build_osc_bytes
from python_eos.transport.slip import SlipDecoder, slip_encode


class MockEosServer:
    """In-process async TCP SLIP mock Eos console for deterministic offline tests."""

    def __init__(self) -> None:
        self._server: asyncio.Server | None = None
        self.host = "127.0.0.1"
        self.port = 0
        self.received_commands: list[tuple[str, list[Any]]] = []
        self.command_line = ""
        self.channel_xyz: dict[int, tuple[float, float, float]] = {}
        self.channel_color: dict[int, tuple[str, tuple[float, float]]] = {}

        self.channels: list[dict[str, Any]] = [
            {
                "channel": 11,
                "part": 0,
                "uid": "ch-11",
                "label": "DS Faces L",
                "manufacturer": "ETC",
                "fixture_type": "Source 4 LED Series 3",
                "address": 101,
                "intensity_address": 101,
                "level": 55.0,
                "gel": "L201",
            },
            {
                "channel": 12,
                "part": 0,
                "uid": "ch-12",
                "label": "DS Faces C",
                "manufacturer": "ETC",
                "fixture_type": "Source 4 LED Series 3",
                "address": 110,
                "intensity_address": 110,
                "level": 55.0,
                "gel": "L201",
            },
            {
                "channel": 21,
                "part": 0,
                "uid": "ch-21",
                "label": "Cyc Blue",
                "manufacturer": "ETC",
                "fixture_type": "ColorSource CYC",
                "address": 201,
                "intensity_address": 201,
                "level": 80.0,
                "gel": "R80",
            },
        ]
        self.groups: list[dict[str, Any]] = [
            {"number": 3, "uid": "grp-3", "label": "Faces", "channels": ["11-12"]},
            {"number": 10, "uid": "grp-10", "label": "Cyc Wash", "channels": [21]},
        ]
        self.cues: list[dict[str, Any]] = [
            {"list": 1, "cue": "1", "part": 0, "uid": "cue-1", "label": "Preset", "scene": ""},
            {
                "list": 1,
                "cue": "5",
                "part": 0,
                "uid": "cue-5",
                "label": "Scene 5 - Living Room",
                "scene": "Scene 5",
            },
        ]

    async def start(self) -> int:
        self._server = await asyncio.start_server(self._handle_client, self.host, 0)
        sock = self._server.sockets[0]
        self.port = int(sock.getsockname()[1])
        return self.port

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def __aenter__(self) -> MockEosServer:
        await self.start()
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.stop()

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        decoder = SlipDecoder()
        try:
            while True:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                for frame in decoder.feed(chunk):
                    msg = OscMessage(frame)
                    self.received_commands.append((msg.address, list(msg.params)))
                    for reply_addr, reply_args in self._route(msg.address, list(msg.params)):
                        writer.write(slip_encode(build_osc_bytes(reply_addr, *reply_args)))
                    await writer.drain()
        except asyncio.CancelledError:
            pass
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    def _route(self, address: str, args: list[Any]) -> list[tuple[str, list[Any]]]:
        if address == "/eos/ping":
            return [("/eos/out/ping", list(args))]

        if address == "/eos/get/patch/count":
            return [("/eos/out/get/patch/count", [len(self.channels)])]

        if address == "/eos/get/patch/index":
            idx = int(args[0])
            ch = self.channels[idx]
            return [
                (
                    f"/eos/out/get/patch/{ch['channel']}/{ch['part']}/list/0/9",
                    [
                        idx,
                        ch["uid"],
                        ch["label"],
                        ch["manufacturer"],
                        ch["fixture_type"],
                        ch["address"],
                        ch["intensity_address"],
                        ch["level"],
                        ch["gel"],
                    ],
                )
            ]

        if address == "/eos/get/group/count":
            return [("/eos/out/get/group/count", [len(self.groups)])]

        if address == "/eos/get/group/index":
            idx = int(args[0])
            grp = self.groups[idx]
            return [
                (
                    f"/eos/out/get/group/{grp['number']}/list/0/3",
                    [idx, grp["uid"], grp["label"]],
                ),
                (
                    f"/eos/out/get/group/{grp['number']}/channels/list/0/{2 + len(grp['channels'])}",
                    [idx, grp["uid"], *grp["channels"]],
                ),
            ]

        if address == "/eos/get/cuelist/count":
            return [("/eos/out/get/cuelist/count", [1])]

        if address == "/eos/get/cuelist/index" and int(args[0]) == 0:
            return [("/eos/out/get/cuelist/1/list/0/3", [0, "cl-1", "Main List"])]

        if address == "/eos/get/cue/1/count":
            return [("/eos/out/get/cue/1/count", [len(self.cues)])]

        if address == "/eos/get/cue/1/index":
            idx = int(args[0])
            cue = self.cues[idx]
            cue_args: list[Any] = [idx, cue["uid"], cue["label"]] + [""] * 24 + [cue["scene"]]
            return [
                (
                    f"/eos/out/get/cue/{cue['list']}/{cue['cue']}/{cue['part']}/list/0/{len(cue_args)}",
                    cue_args,
                )
            ]

        if address in ("/eos/user", "/eos/subscribe"):
            return []

        if address == "/eos/newcmd":
            cmd_text = str(args[0]) if args else ""
            self.command_line = cmd_text
            return [
                ("/eos/out/active/cue/text", ["1/5 Scene 5 - Living Room 5.0"]),
                ("/eos/out/active/cue/1/5", [1.0]),
                ("/eos/out/active/chan", [11, "[55] Source 4 LED Series 3"]),
                ("/eos/out/active/wheel/1", ["Intens [55]", 1, 55.0]),
                ("/eos/out/user/0/cmd", [cmd_text, 0]),
            ]

        if address == "/eos/cmd":
            cmd_text = str(args[0]) if args else ""
            self.command_line = cmd_text
            return [("/eos/out/user/0/cmd", [cmd_text, 0])]

        if address.startswith("/eos/chan/") and address.endswith("/xyz"):
            parts = address.split("/")
            if len(parts) == 5 and parts[3].isdigit() and len(args) >= 3:
                ch_num = int(parts[3])
                self.channel_xyz[ch_num] = (float(args[0]), float(args[1]), float(args[2]))
            return []

        if address.startswith("/eos/chan/") and "/color/" in address:
            parts = address.split("/")
            if len(parts) == 6 and parts[3].isdigit() and parts[5] in ("xy", "hs") and len(args) >= 2:
                ch_num = int(parts[3])
                self.channel_color[ch_num] = (parts[5], (float(args[0]), float(args[1])))
            return []

        return []
