from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from python_eos import (
    EosClient,
    Showfile,
    lint_eos_command,
    load_osc_dictionary,
    resolve_gel,
)
from python_eos.testing import MockEosServer


def test_lint_eos_command_pads_single_digits() -> None:
    cmd, warnings = lint_eos_command("Chan 1 At 5#")
    assert cmd == "Chan 1 At 05#"
    assert len(warnings) == 1

    cmd2, warnings2 = lint_eos_command("Chan 1 Pan -8 Tilt 4#")
    assert cmd2 == "Chan 1 Pan -08 Tilt 04#"
    assert len(warnings2) == 2

    # Multi-digit values are untouched
    cmd3, warnings3 = lint_eos_command("Chan 1 At 50#")
    assert cmd3 == "Chan 1 At 50#"
    assert warnings3 == []


def test_gel_resolution() -> None:
    l201 = resolve_gel("L201")
    assert l201 is not None
    assert l201.eos_gel_syntax == "3/201"
    assert resolve_gel("3/201") == l201
    assert resolve_gel("Full CTB") == l201

    r80 = resolve_gel("R80")
    assert r80 is not None
    assert r80.eos_gel_syntax == "5/80"


def test_bundled_osc_dictionary_loads_and_searches() -> None:
    d = load_osc_dictionary()
    assert len(d.inputs) > 100
    assert len(d.outputs) > 50
    assert d.has_key("go_0") or len(d.keys) > 50

    hits = d.search("patch")
    assert any("/eos/get/patch" in h.osc_address for h in hits)


async def test_client_showfile_sync_and_commands(tmp_path: Path) -> None:
    async with MockEosServer() as server:
        async with EosClient(host="127.0.0.1", port=server.port) as eos:
            seen_packets: list[str] = []
            unsub = eos.on_packet(lambda pkt: seen_packets.append(pkt.address))

            pong = await eos.ping()
            assert pong.address == "/eos/out/ping"
            assert "/eos/out/ping" in seen_packets
            unsub()

            sf = Showfile(cache_path=tmp_path / "cache.json")
            state = await sf.sync(eos)
            assert len(state.channels) == 3
            assert state.groups[3].channels == [11, 12]
            assert any(c.scene == "Scene 5" for c in state.cues)

            sf.save_cache()
            sf2 = Showfile(cache_path=tmp_path / "cache.json")
            loaded = sf2.load_cache()
            assert loaded is not None
            assert len(loaded.channels) == 3

            res = sf2.lookup("faces")
            assert [g.number for g in res.groups] == [3]
            assert {c.channel for c in res.channels} == {11, 12}

            cmd_res = await eos.cmd("Chan 11 At 5#")
            assert cmd_res.command == "Chan 11 At 05#"
            assert not cmd_res.is_error
            assert eos.live_state.active_cue_text.startswith("1/5")

            await eos.focus_xyz(11, 1.5, -2.0, 1.65)
            await eos.set_color(11, gel="L201")
            await asyncio.sleep(0.02)
            assert server.channel_xyz[11] == pytest.approx((1.5, -2.0, 1.65))
            assert server.channel_color[11][0] == "xy"
