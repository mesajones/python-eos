from __future__ import annotations

from python_eos.color import EOS_GEL_MANUFACTURERS, GEL_TABLE, GelSpec, resolve_gel
from python_eos.commands import CommandResult, lint_eos_command
from python_eos.dictionary import (
    DictionarySearchHit,
    OscDictionary,
    OscEntry,
    OscKeyEntry,
    load_osc_dictionary,
    parse_osc_dictionary_html,
)
from python_eos.showfile import (
    Cue,
    Group,
    LookupResult,
    Palette,
    PatchedChannel,
    Showfile,
    ShowfileState,
    Submaster,
    parse_channel_args,
)
from python_eos.transport import (
    CmdLineStatus,
    EosClient,
    LiveState,
    OscPacket,
    SlipDecoder,
    build_osc_bytes,
    slip_encode,
)

__all__ = [
    "CmdLineStatus",
    "CommandResult",
    "Cue",
    "DictionarySearchHit",
    "EOS_GEL_MANUFACTURERS",
    "EosClient",
    "GEL_TABLE",
    "GelSpec",
    "Group",
    "LiveState",
    "LookupResult",
    "OscDictionary",
    "OscEntry",
    "OscKeyEntry",
    "OscPacket",
    "Palette",
    "PatchedChannel",
    "Showfile",
    "ShowfileState",
    "SlipDecoder",
    "Submaster",
    "build_osc_bytes",
    "lint_eos_command",
    "load_osc_dictionary",
    "parse_channel_args",
    "parse_osc_dictionary_html",
    "resolve_gel",
    "slip_encode",
]
