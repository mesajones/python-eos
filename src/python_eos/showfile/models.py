from __future__ import annotations

from pydantic import BaseModel, Field


class PatchedChannel(BaseModel):
    channel: int
    part: int = 0
    uid: str = ""
    label: str = ""
    manufacturer: str = ""
    fixture_type: str = ""
    address: int = 0
    current_level: float = 0.0
    gel: str = ""
    notes: str = ""
    position: str = ""
    purpose: str = ""
    position_xyz: tuple[float, float, float] | None = None


class Group(BaseModel):
    number: int
    uid: str = ""
    label: str = ""
    channels: list[int] = Field(default_factory=list)


class Cue(BaseModel):
    cue_list: int = 1
    cue_number: str
    part: int = 0
    uid: str = ""
    label: str = ""
    notes: str = ""
    scene: str = ""


class Palette(BaseModel):
    category: str  # "ip", "fp", "cp", "bp", "preset"
    number: str
    uid: str = ""
    label: str = ""


class Submaster(BaseModel):
    number: int
    uid: str = ""
    label: str = ""


class ShowfileState(BaseModel):
    channels: dict[int, PatchedChannel] = Field(default_factory=dict)
    groups: dict[int, Group] = Field(default_factory=dict)
    cues: list[Cue] = Field(default_factory=list)
    palettes: list[Palette] = Field(default_factory=list)
    submasters: dict[int, Submaster] = Field(default_factory=dict)


class LookupResult(BaseModel):
    query: str
    channels: list[PatchedChannel] = Field(default_factory=list)
    groups: list[Group] = Field(default_factory=list)
    cues: list[Cue] = Field(default_factory=list)
    palettes: list[Palette] = Field(default_factory=list)
    submasters: list[Submaster] = Field(default_factory=list)
