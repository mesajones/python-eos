# python-eos

A lightweight, async Python SDK for integrating with **ETC Eos** lighting consoles (and ETCnomad / Augment3d) over Open Sound Control (OSC).

Built from lessons learned developing [AgenticEos](../agenticeos), `python-eos` handles the subtle Eos OSC protocol quirks so new projects can focus on application logic.

---

## Features

- **TCP SLIP & UDP Transport (`EosClient`)**:
  - Primary **TCP with RFC 1055 SLIP framing** (`port 3032`) for reliable `/eos/get/*` queries and multi-packet `/eos/out/*` responses, plus **UDP** fallback.
  - Defaults to `user_id=0` (background OSC user so a manual console operator is undisturbed) and `/eos/subscribe 1`.
  - Tracks live console state (`eos.cmd_status`, `eos.live_state`) and supports `eos.on_packet(callback)` listeners.
- **Eos Command Linting (`lint_eos_command`, `eos.cmd`)**:
  - Uses `/eos/newcmd` by default so prior uncommitted keystrokes on the console do not collide.
  - Automatically zero-pads single-digit values (`At 5` → `At 05`, `Pan -8` → `Pan -08`) to prevent Eos's `x10` parsing (`50%` / `-80`).
- **Showfile Sync & Ranked Lookup (`Showfile`)**:
  - Batched hydration of **Patch**, **Groups** (including range strings like `"1-10"`), **Cue Lists & Cues**, **Palettes**, and **Submasters**, with JSON cache save/load.
  - Cross-referenced `lookup(query)` across channel labels, fixtures, gels, notes, groups, and cues.
- **3D Augment3d Focusing & Theatrical Gel/Color Helpers**:
  - `eos.focus_xyz(channel, x, y, z)` in decimal meters.
  - `eos.set_color(channel, gel="L201")` (releases color mix first by default, then sends CIE 1931 `xy` or `hs`), plus `resolve_gel()` for LEE (`3/*`) and Roscolux (`5/*`) gels.
- **Bundled Eos v3.3.11 OSC Dictionary (`load_osc_dictionary`)**:
  - Searchable offline index of Eos OSC Inputs, Outputs, and Eos Keys, plus `parse_osc_dictionary_html()` for custom versions.
- **In-Process Mock Console (`MockEosServer`)**:
  - Deterministic offline async TCP SLIP mock Eos server for `pytest` suites.

---

## Installation

```bash
uv add --editable ~/PycharmProjects/python-eos
# or inside this repo:
uv sync
```

---

## Quickstart

```python
import asyncio
from python_eos import EosClient, Showfile

async def main() -> None:
    async with EosClient(host="127.0.0.1", port=3032) as eos:
        await eos.ping()

        # Hydrate showfile & search
        showfile = Showfile()
        await showfile.sync(eos)
        hits = showfile.lookup("faces")
        print("Matching channels:", [c.channel for c in hits.channels])

        # Execute command-line syntax (auto-pads single digits & uses /eos/newcmd)
        res = await eos.cmd("Chan 11 At 5#")
        print(res.command_line, "error=", res.is_error)

        # Aim in Augment3d & set LEE 201 Full CTB
        await eos.focus_xyz(11, 1.5, -2.0, 1.65)
        await eos.set_color(11, gel="L201")

asyncio.run(main())
```

---

## Testing Offline with `MockEosServer`

```python
from python_eos import EosClient
from python_eos.testing import MockEosServer

async def test_example() -> None:
    async with MockEosServer() as server:
        async with EosClient(host="127.0.0.1", port=server.port) as eos:
            pong = await eos.ping()
            assert pong.address == "/eos/out/ping"
```

Run the test suite:

```bash
uv run pytest
```
