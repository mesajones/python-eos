from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from pythonosc.osc_message import OscMessage
from pythonosc.osc_message_builder import OscMessageBuilder

from python_eos.color.gels import resolve_gel
from python_eos.commands import CommandResult, lint_eos_command
from python_eos.transport.slip import SlipDecoder, slip_encode


@dataclass(slots=True)
class OscPacket:
    """Decoded OSC message."""

    address: str
    args: list[Any]


@dataclass(slots=True)
class CmdLineStatus:
    """Latest `/eos/out/cmd` status reported by Eos."""

    command_line: str = ""
    is_error: bool = False


@dataclass(slots=True)
class LiveState:
    """Latest subscribed live playback and parameter wheel state from Eos."""

    active_cue_text: str = ""
    active_cue_progress: float | None = None
    active_channel: str = ""
    wheels: dict[int, dict[str, Any]] = field(default_factory=dict)


def build_osc_bytes(address: str, *args: Any) -> bytes:
    """Serialize an OSC address and arguments into a raw OSC datagram."""
    builder = OscMessageBuilder(address=address)
    for arg in args:
        builder.add_arg(arg)
    return builder.build().dgram


class _UdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, on_packet: Callable[[bytes], None]) -> None:
        self._on_packet = on_packet

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self._on_packet(data)


class EosClient:
    """Async bidirectional ETC Eos OSC client (TCP SLIP primary, UDP fallback)."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 3032,
        transport: Literal["tcp", "udp"] = "tcp",
        udp_listen_port: int = 0,
        user_id: int | None = 0,
        subscribe: bool = True,
    ) -> None:
        self.host = host
        self.port = port
        self.transport_mode = transport
        self.udp_listen_port = udp_listen_port
        self.default_user_id = user_id
        self.default_subscribe = subscribe

        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._udp_transport: asyncio.DatagramTransport | None = None
        self._reader_task: asyncio.Task[None] | None = None
        self._slip = SlipDecoder()

        self._waiters: list[tuple[Callable[[OscPacket], bool], asyncio.Queue[OscPacket]]] = []
        self._listeners: list[Callable[[OscPacket], None]] = []
        self.cmd_status = CmdLineStatus()
        self.live_state = LiveState()
        self.connected = False

    async def connect(self) -> None:
        """Open the TCP SLIP or UDP connection and optionally set user/subscribe."""
        if self.connected:
            return
        if self.transport_mode == "tcp":
            self._reader, self._writer = await asyncio.open_connection(self.host, self.port)
            self._reader_task = asyncio.create_task(self._tcp_read_loop())
        else:
            loop = asyncio.get_running_loop()
            self._udp_transport, _ = await loop.create_datagram_endpoint(
                lambda: _UdpProtocol(self._handle_raw_osc),
                local_addr=("0.0.0.0", self.udp_listen_port),
                remote_addr=(self.host, self.port),
            )
        self.connected = True

        if self.default_user_id is not None:
            await self.set_user(self.default_user_id)
        if self.default_subscribe:
            await self.subscribe(True)

    async def close(self) -> None:
        """Close the underlying transport connection."""
        self.connected = False
        if self._reader_task is not None:
            self._reader_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._reader_task
            self._reader_task = None
        if self._writer is not None:
            self._writer.close()
            with contextlib.suppress(Exception):
                await self._writer.wait_closed()
            self._writer = None
            self._reader = None
        if self._udp_transport is not None:
            self._udp_transport.close()
            self._udp_transport = None

    async def __aenter__(self) -> EosClient:
        await self.connect()
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.close()

    def on_packet(self, callback: Callable[[OscPacket], None]) -> Callable[[], None]:
        """Register a callback for all inbound `/eos/out/*` packets. Returns an unsubscribe fn."""
        self._listeners.append(callback)

        def _unsubscribe() -> None:
            if callback in self._listeners:
                self._listeners.remove(callback)

        return _unsubscribe

    async def send(self, address: str, *args: Any) -> None:
        """Send a raw OSC message to Eos."""
        if not self.connected:
            raise RuntimeError("EosClient is not connected.")
        raw = build_osc_bytes(address, *args)
        if self.transport_mode == "tcp":
            assert self._writer is not None
            self._writer.write(slip_encode(raw))
            await self._writer.drain()
        else:
            assert self._udp_transport is not None
            self._udp_transport.sendto(raw)

    async def ping(self, timeout: float = 2.0) -> OscPacket:
        """Send `/eos/ping` and await `/eos/out/ping`."""
        return await self.request(
            "/eos/ping",
            expect_prefix="/eos/out/ping",
            timeout=timeout,
        )

    async def set_user(self, user_id: int = 0) -> None:
        """Switch the Eos OSC user (0 = background user so manual operator is undisturbed)."""
        await self.send("/eos/user", user_id)

    async def subscribe(self, enabled: bool = True) -> None:
        """Enable or disable live Eos OSC status/CLI subscriptions."""
        await self.send("/eos/subscribe", 1 if enabled else 0)

    async def send_key(self, key_name: str) -> None:
        """Press and release an Eos console key via `/eos/key/<key>`."""
        cleaned = key_name.strip().lower().replace(" ", "_")
        if not cleaned:
            raise ValueError("Key name cannot be empty.")
        await self.send(f"/eos/key/{cleaned}", 1.0)
        await self.send(f"/eos/key/{cleaned}", 0.0)

    async def cmd(
        self,
        command: str,
        *,
        reset: bool = True,
        lint: bool = True,
        timeout: float = 1.5,
    ) -> CommandResult:
        """Execute an Eos command-line string and wait for `/eos/out/*/cmd` feedback."""
        cleaned = command.strip()
        if not cleaned:
            raise ValueError("Eos command cannot be empty.")
        warnings: list[str] = []
        if lint:
            cleaned, warnings = lint_eos_command(cleaned)

        osc_addr = "/eos/newcmd" if reset else "/eos/cmd"
        try:
            pkt = await self.request(
                osc_addr,
                cleaned,
                predicate=lambda p: (
                    p.address == "/eos/out/cmd"
                    or (p.address.startswith("/eos/out/user/") and p.address.endswith("/cmd"))
                ),
                timeout=timeout,
            )
            cmd_line = str(pkt.args[0]) if pkt.args else cleaned
            is_err = bool(int(pkt.args[1])) if len(pkt.args) > 1 else False
            return CommandResult(
                command=cleaned,
                command_line=cmd_line,
                is_error=is_err,
                message="Eos reported a syntax error." if is_err else "Executed.",
                warnings=warnings,
            )
        except TimeoutError:
            return CommandResult(
                command=cleaned,
                command_line=self.cmd_status.command_line or cleaned,
                is_error=self.cmd_status.is_error,
                message="Sent (no /eos/out/cmd echo received within timeout).",
                warnings=warnings,
            )

    async def cmd_batch(
        self,
        commands: list[str],
        *,
        reset: bool = True,
        lint: bool = True,
        timeout: float = 1.5,
    ) -> list[CommandResult]:
        """Execute a sequence of Eos commands and return per-command results."""
        if not commands:
            raise ValueError("Command batch cannot be empty.")
        results: list[CommandResult] = []
        for c in commands:
            results.append(await self.cmd(c, reset=reset, lint=lint, timeout=timeout))
        return results

    async def focus_xyz(self, channel: int, x: float, y: float, z: float) -> None:
        """Aim a moving light channel at 3D Augment3d stage coordinates (meters)."""
        if channel < 1:
            raise ValueError(f"Channel number must be >= 1, got {channel}.")
        await self.send(f"/eos/chan/{channel}/xyz", float(x), float(y), float(z))

    async def set_color(
        self,
        channel: int,
        *,
        gel: str | None = None,
        x: float | None = None,
        y: float | None = None,
        hue: float | None = None,
        saturation: float | None = None,
        release_first: bool = True,
    ) -> None:
        """Set a channel's color by gel (`L201`, `3/201`, `R80`), CIE 1931 `xy`, or `hs`."""
        if channel < 1:
            raise ValueError(f"Channel number must be >= 1, got {channel}.")
        if gel is not None:
            spec = resolve_gel(gel)
            if spec is None:
                raise ValueError(f"Unknown gel {gel!r}. Try a LEE/Rosco code like 'L201' or 'R80'.")
            osc_addr = f"/eos/chan/{channel}/color/xy"
            args: tuple[float, float] = (spec.x, spec.y)
        elif x is not None and y is not None:
            if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
                raise ValueError(f"CIE xy coordinates must be in [0.0, 1.0], got ({x}, {y}).")
            osc_addr = f"/eos/chan/{channel}/color/xy"
            args = (float(x), float(y))
        elif hue is not None and saturation is not None:
            if not (0.0 <= hue <= 360.0 and 0.0 <= saturation <= 100.0):
                raise ValueError(
                    f"Hue must be [0, 360] and saturation [0, 100], got ({hue}, {saturation})."
                )
            osc_addr = f"/eos/chan/{channel}/color/hs"
            args = (float(hue), float(saturation))
        else:
            raise ValueError("Provide either `gel`, (`x`, `y`), or (`hue`, `saturation`).")

        if release_first:
            await self.send(f"/eos/chan/{channel}/color/release")
        await self.send(osc_addr, args[0], args[1])

    async def request(
        self,
        address: str,
        *args: Any,
        expect_prefix: str = "",
        predicate: Callable[[OscPacket], bool] | None = None,
        timeout: float = 2.0,
    ) -> OscPacket:
        """Send an OSC message and wait for a single matching reply."""
        packets = await self.request_many(
            address,
            *args,
            expect_prefix=expect_prefix,
            predicate=predicate,
            max_count=1,
            timeout=timeout,
            idle_timeout=timeout,
        )
        if not packets:
            raise TimeoutError(f"Timed out waiting for {expect_prefix or 'reply'} after {address}")
        return packets[0]

    async def request_many(
        self,
        address: str,
        *args: Any,
        expect_prefix: str = "",
        predicate: Callable[[OscPacket], bool] | None = None,
        max_count: int | None = None,
        timeout: float = 2.0,
        idle_timeout: float = 0.08,
    ) -> list[OscPacket]:
        """Send an OSC message and collect all matching replies until idle_timeout."""
        return await self.send_batch_and_collect(
            [(address, args)],
            expect_prefix=expect_prefix,
            predicate=predicate,
            max_count=max_count,
            timeout=timeout,
            idle_timeout=idle_timeout,
        )

    async def send_batch_and_collect(
        self,
        messages: list[tuple[str, tuple[Any, ...]]],
        expect_prefix: str = "",
        predicate: Callable[[OscPacket], bool] | None = None,
        max_count: int | None = None,
        timeout: float = 2.0,
        idle_timeout: float = 0.04,
    ) -> list[OscPacket]:
        """Send a batch of OSC requests and collect all matching replies."""
        if predicate is None:
            match_fn: Callable[[OscPacket], bool] = lambda pkt: pkt.address.startswith(expect_prefix)
        else:
            match_fn = predicate

        queue: asyncio.Queue[OscPacket] = asyncio.Queue()
        entry = (match_fn, queue)
        self._waiters.append(entry)
        results: list[OscPacket] = []
        try:
            for addr, msg_args in messages:
                await self.send(addr, *msg_args)
            loop = asyncio.get_running_loop()
            deadline = loop.time() + timeout
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    break
                wait_for = remaining if not results else min(remaining, idle_timeout)
                try:
                    pkt = await asyncio.wait_for(queue.get(), timeout=wait_for)
                    results.append(pkt)
                    if max_count is not None and len(results) >= max_count:
                        break
                except TimeoutError:
                    break
            return results
        finally:
            if entry in self._waiters:
                self._waiters.remove(entry)

    async def _tcp_read_loop(self) -> None:
        assert self._reader is not None
        while True:
            chunk = await self._reader.read(4096)
            if not chunk:
                self.connected = False
                break
            for frame in self._slip.feed(chunk):
                self._handle_raw_osc(frame)

    def _handle_raw_osc(self, raw: bytes) -> None:
        try:
            msg = OscMessage(raw)
        except Exception:
            return
        pkt = OscPacket(address=msg.address, args=list(msg.params))

        if pkt.address == "/eos/out/cmd" or (
            pkt.address.startswith("/eos/out/user/") and pkt.address.endswith("/cmd")
        ):
            if pkt.args:
                cmd_line = str(pkt.args[0])
                is_err = bool(int(pkt.args[1])) if len(pkt.args) > 1 else False
                self.cmd_status = CmdLineStatus(command_line=cmd_line, is_error=is_err)
        elif pkt.address == "/eos/out/active/cue/text" and pkt.args:
            self.live_state.active_cue_text = str(pkt.args[0])
        elif pkt.address.startswith("/eos/out/active/cue/") and pkt.args:
            try:
                self.live_state.active_cue_progress = float(pkt.args[0])
            except (TypeError, ValueError):
                pass
        elif pkt.address == "/eos/out/active/chan" and pkt.args:
            self.live_state.active_channel = " ".join(str(a) for a in pkt.args)
        elif pkt.address.startswith("/eos/out/active/wheel/"):
            parts = pkt.address.split("/")
            if len(parts) == 6 and parts[5].isdigit() and pkt.args:
                idx = int(parts[5])
                self.live_state.wheels[idx] = {
                    "label": str(pkt.args[0]),
                    "group": int(pkt.args[1]) if len(pkt.args) > 1 else 0,
                    "level": float(pkt.args[2]) if len(pkt.args) > 2 else 0.0,
                }

        for cb in list(self._listeners):
            cb(pkt)

        for predicate, queue in list(self._waiters):
            if predicate(pkt):
                queue.put_nowait(pkt)
