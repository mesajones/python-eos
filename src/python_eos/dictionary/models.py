from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class OscEntry(BaseModel):
    """A single OSC Input or Output command specification from the Eos OSC Dictionary."""

    section: Literal["input", "output"]
    address_pattern: str
    osc_address: str = ""
    variants: list[str] = Field(default_factory=list)
    arguments: str = ""
    examples: str = ""
    notes: str = ""


class OscKeyEntry(BaseModel):
    """A valid Eos console key name usable with ``/eos/key/<key>``."""

    key_name: str
    notes: str = ""


class DictionarySearchHit(BaseModel):
    """Ranked search result from ``OscDictionary.search()``."""

    section: Literal["input", "output", "key"]
    score: int
    address_or_key: str
    osc_address: str = ""
    arguments: str = ""
    examples: str = ""
    notes: str = ""


class OscDictionary(BaseModel):
    """Structured representation of the Eos OSC Dictionary."""

    eos_version: str = "v3.3.11"
    inputs: list[OscEntry] = Field(default_factory=list)
    outputs: list[OscEntry] = Field(default_factory=list)
    keys: list[OscKeyEntry] = Field(default_factory=list)

    def find_by_prefix(
        self, prefix: str, section: Literal["input", "output"] | None = None
    ) -> list[OscEntry]:
        entries: list[OscEntry] = []
        if section in (None, "input"):
            entries.extend(self.inputs)
        if section in (None, "output"):
            entries.extend(self.outputs)
        return [
            e
            for e in entries
            if prefix in e.address_pattern or prefix in e.osc_address
        ]

    def has_key(self, key_name: str) -> bool:
        target = key_name.strip().lower()
        return any(k.key_name.lower() == target for k in self.keys)

    def search(
        self,
        query: str,
        section: Literal["input", "output", "key"] | None = None,
        limit: int = 20,
    ) -> list[DictionarySearchHit]:
        q = query.lower().strip()
        if not q:
            return []
        terms = [t for t in q.split() if t]
        hits: list[DictionarySearchHit] = []

        if section in (None, "input", "output"):
            pool: list[OscEntry] = []
            if section in (None, "input"):
                pool.extend(self.inputs)
            if section in (None, "output"):
                pool.extend(self.outputs)

            for entry in pool:
                addr_l = entry.osc_address.lower()
                pat_l = entry.address_pattern.lower()
                meta_l = f"{entry.arguments} {entry.examples} {entry.notes}".lower()
                full_l = f"{pat_l} {meta_l}"

                if not all(t in full_l for t in terms):
                    continue

                score = 0
                if q == addr_l or q == pat_l:
                    score += 100
                elif addr_l.startswith(q) or pat_l.startswith(q):
                    score += 60
                elif q in addr_l or q in pat_l:
                    score += 40
                score += sum(10 for t in terms if t in addr_l or t in pat_l)
                score += sum(3 for t in terms if t in meta_l)

                hits.append(
                    DictionarySearchHit(
                        section=entry.section,
                        score=score,
                        address_or_key=entry.address_pattern,
                        osc_address=entry.osc_address,
                        arguments=entry.arguments,
                        examples=entry.examples,
                        notes=entry.notes,
                    )
                )

        if section in (None, "key"):
            for key in self.keys:
                k_l = key.key_name.lower()
                if not all(t in k_l for t in terms):
                    continue
                score = 100 if q == k_l else (60 if k_l.startswith(q) else 30)
                hits.append(
                    DictionarySearchHit(
                        section="key",
                        score=score,
                        address_or_key=key.key_name,
                        osc_address=f"/eos/key/{key.key_name}",
                        notes=key.notes,
                    )
                )

        hits.sort(key=lambda h: (-h.score, h.address_or_key))
        return hits[:limit]
