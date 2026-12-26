from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from importlib.resources import files
from pathlib import Path

from python_eos.dictionary.models import OscDictionary, OscEntry, OscKeyEntry


class _TableParser(HTMLParser):
    """Extracts <table> rows and cells from MadCap HTML."""

    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._in_table = False
        self._in_row = False
        self._in_cell = False
        self._current_table: list[list[str]] = []
        self._current_row: list[str] = []
        self._cell_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self._in_table = True
            self._current_table = []
        elif tag == "tr" and self._in_table:
            self._in_row = True
            self._current_row = []
        elif tag in ("td", "th") and self._in_row:
            self._in_cell = True
            self._cell_parts = []
        elif tag == "br" and self._in_cell:
            self._cell_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._in_cell:
            raw = html.unescape("".join(self._cell_parts))
            cleaned = "\n".join(
                re.sub(r"[ \t]+", " ", line).strip()
                for line in raw.splitlines()
                if line.strip()
            )
            self._current_row.append(cleaned)
            self._in_cell = False
        elif tag == "tr" and self._in_row:
            if self._current_row:
                self._current_table.append(self._current_row)
            self._in_row = False
        elif tag == "table" and self._in_table:
            self.tables.append(self._current_table)
            self._in_table = False

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell_parts.append(data)


def _split_variants(address_pattern: str) -> list[str]:
    """Split multi-variant Eos dictionary cells on '/eos/' boundaries."""
    collapsed = " ".join(address_pattern.splitlines()).strip()
    parts = re.split(r"(?=/eos/)", collapsed)
    return [p.strip() for p in parts if p.strip()]


def _normalize_osc_address(variant: str) -> str:
    """Strip '=...' argument notation so callers get the raw OSC address."""
    return variant.split("=", 1)[0].strip()


def parse_osc_dictionary_html(html_path: str | Path) -> OscDictionary:
    """Parse ``OSC_Dictionary.html`` into an ``OscDictionary`` model."""
    content = Path(html_path).read_text(encoding="utf-8")
    parser = _TableParser()
    parser.feed(content)

    if len(parser.tables) < 3:
        raise ValueError(
            f"Expected at least 3 tables in {html_path}, found {len(parser.tables)}"
        )

    inputs_table, outputs_table, keys_table = parser.tables[0], parser.tables[1], parser.tables[2]

    inputs = _parse_io_table(inputs_table, section="input")
    outputs = _parse_io_table(outputs_table, section="output")
    keys = _parse_keys_table(keys_table)

    return OscDictionary(inputs=inputs, outputs=outputs, keys=keys)


def _parse_io_table(rows: list[list[str]], section: str) -> list[OscEntry]:
    entries: list[OscEntry] = []
    for row in rows:
        if not row:
            continue
        if row[0].lower() == "address pattern":
            continue
        padded = row + [""] * (4 - len(row))
        addr, args, examples, notes = padded[:4]
        if not addr:
            continue
        variants = _split_variants(addr)
        primary_addr = (
            _normalize_osc_address(variants[0]) if variants else _normalize_osc_address(addr)
        )
        entries.append(
            OscEntry(
                section=section,  # type: ignore[arg-type]
                address_pattern=addr,
                osc_address=primary_addr,
                variants=variants,
                arguments=args,
                examples=examples,
                notes=notes,
            )
        )
    return entries


def _parse_keys_table(rows: list[list[str]]) -> list[OscKeyEntry]:
    keys: list[OscKeyEntry] = []
    for row in rows:
        for cell in row:
            val = cell.strip()
            if not val:
                continue
            keys.append(OscKeyEntry(key_name=val))
    return keys


def save_osc_dictionary(html_path: str | Path, json_path: str | Path) -> OscDictionary:
    """Parse ``OSC_Dictionary.html`` and write formatted JSON to ``json_path``."""
    dictionary = parse_osc_dictionary_html(html_path)
    out = Path(json_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(dictionary.model_dump_json(indent=2), encoding="utf-8")
    return dictionary


def load_osc_dictionary(json_path: str | Path | None = None) -> OscDictionary:
    """Load the bundled Eos OSC Dictionary JSON, or a custom JSON file if provided."""
    if json_path is not None:
        raw = Path(json_path).read_text(encoding="utf-8")
    else:
        raw = files("python_eos").joinpath("data/osc_dictionary.json").read_text(encoding="utf-8")
    return OscDictionary.model_validate_json(raw)
