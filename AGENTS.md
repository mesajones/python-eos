# AGENTS.md — `python-eos` Quick Reference

Token-efficient guide for AI agents using or extending `python-eos`. Prefer these imports over reading `src/`.

## Public API Cheat Sheet

```python
from python_eos import (
    EosClient,            # async TCP SLIP (default :3032) / UDP OSC client
    Showfile,             # sync & lookup Patch, Groups, Cues, Palettes, Subs
    load_osc_dictionary,  # bundled Eos v3.3.11 OSC dictionary (no HTML needed)
    resolve_gel,          # LEE (3/*) & Roscolux (5/*) -> GelSpec(x, y, eos_gel_syntax)
    lint_eos_command,     # auto-pads single digits (At 5 -> At 05)
)
from python_eos.testing import MockEosServer  # offline async TCP SLIP mock console
```

## Common Patterns

- **Connect & run commands:**
  ```python
  async with EosClient(host="127.0.0.1", port=3032) as eos:  # sets user=0, subscribe=1
      await eos.ping()
      res = await eos.cmd("Chan 11 At 5#")  # uses /eos/newcmd + auto-pads At 05
      await eos.focus_xyz(11, 1.5, -2.0, 1.65)
      await eos.set_color(11, gel="L201")   # releases color mix first, then sends xy
  ```
- **Sync & search showfile:**
  ```python
  sf = Showfile()
  await sf.sync(eos)          # include_palettes=True for palettes/subs
  hits = sf.lookup("faces")   # ranked across channels, groups, cues, palettes, subs
  ```
- **Check valid Eos OSC addresses/keys offline:**
  ```python
  d = load_osc_dictionary()
  d.search("patch", limit=10)
  d.has_key("go_0")
  ```
- **Listen to unsolicited `/eos/out/*` broadcasts:** `unsub = eos.on_packet(cb)`

## Eos Quirks Already Handled (Don't Re-implement)

- **SLIP framing:** Handled automatically on TCP (`transport="tcp"`).
- **Single-digit x10 bug:** `eos.cmd()` runs `lint_eos_command()` (`At 5` → `At 05`, `Pan -8` → `Pan -08`). Pass `lint=False` to disable.
- **Uncommitted CLI state:** `eos.cmd()` sends `/eos/newcmd` by default (`reset=False` for `/eos/cmd`).
- **0-indexed vs 1-indexed:** `Showfile.sync()` handles 0-indexed `/eos/get/*/index` and group range strings (`"1-10"`).

## Dev / Testing

- Run tests: `uv run pytest` (uses `MockEosServer`; no live console needed).
- Note: Eos OSC encodes floats as 32-bit `float32` — use `pytest.approx()` when asserting float arguments against `MockEosServer`.
