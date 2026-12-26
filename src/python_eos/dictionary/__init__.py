from __future__ import annotations

from python_eos.dictionary.models import (
    DictionarySearchHit,
    OscDictionary,
    OscEntry,
    OscKeyEntry,
)
from python_eos.dictionary.parser import (
    load_osc_dictionary,
    parse_osc_dictionary_html,
    save_osc_dictionary,
)

__all__ = [
    "DictionarySearchHit",
    "OscDictionary",
    "OscEntry",
    "OscKeyEntry",
    "load_osc_dictionary",
    "parse_osc_dictionary_html",
    "save_osc_dictionary",
]
