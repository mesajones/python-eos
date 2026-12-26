from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from python_eos.showfile.models import (
    Cue,
    Group,
    LookupResult,
    Palette,
    PatchedChannel,
    ShowfileState,
    Submaster,
)
from python_eos.transport.client import EosClient

_BATCH_SIZE = 25


def parse_channel_args(args: list[Any]) -> list[int]:
    """Parse Eos group channel list args (ints, floats, or range strings like ``'1-10'``)."""
    channels: list[int] = []
    for arg in args:
        if isinstance(arg, (int, float)):
            channels.append(int(arg))
            continue
        text = str(arg).strip()
        if not text:
            continue
        for token in re.split(r"[,;\s]+", text):
            token = token.strip()
            if not token:
                continue
            range_match = re.fullmatch(r"(\d+)[-–>](\d+)", token)
            if range_match:
                start, end = int(range_match.group(1)), int(range_match.group(2))
                step = 1 if end >= start else -1
                channels.extend(range(start, end + step, step))
            elif token.isdigit():
                channels.append(int(token))
    return list(dict.fromkeys(channels))


def _score_match(text: str, terms: list[str], full_query: str) -> int:
    text_l = text.lower()
    if not any(t in text_l for t in terms):
        return 0
    score = 0
    if full_query in text_l:
        score += 50
    matched_terms = sum(1 for t in terms if t in text_l)
    if matched_terms == len(terms):
        score += 30
    score += matched_terms * 10
    return score


class Showfile:
    """Hydrates and queries Eos showfile entities (Patch, Groups, Cues, Palettes, Subs)."""

    def __init__(self, cache_path: Path | None = None) -> None:
        self.state = ShowfileState()
        self.cache_path = cache_path or Path("showfile_cache.json")

    def save_cache(self, path: Path | None = None) -> Path:
        """Persist the current ShowfileState to disk as JSON."""
        target = path or self.cache_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.state.model_dump_json(indent=2), encoding="utf-8")
        return target

    def load_cache(self, path: Path | None = None) -> ShowfileState | None:
        """Load a previously saved ShowfileState from disk if present."""
        target = path or self.cache_path
        if not target.exists():
            return None
        self.state = ShowfileState.model_validate_json(
            target.read_text(encoding="utf-8")
        )
        return self.state

    async def sync(
        self,
        client: EosClient,
        *,
        include_palettes: bool = False,
    ) -> ShowfileState:
        """Fetch Patch, Groups, Cues (and optionally Palettes/Subs) from Eos."""
        channels = await self._sync_patch(client)
        groups = await self._sync_groups(client)
        cues = await self._sync_cues(client)
        palettes = await self._sync_palettes(client) if include_palettes else []
        submasters = await self._sync_submasters(client) if include_palettes else {}
        self.state = ShowfileState(
            channels=channels,
            groups=groups,
            cues=cues,
            palettes=palettes,
            submasters=submasters,
        )
        return self.state

    async def get_channel(self, client: EosClient, channel_num: int) -> PatchedChannel | None:
        """Fetch or refresh a single patched channel by number."""
        pkts = await client.request_many(
            f"/eos/get/patch/{channel_num}",
            expect_prefix=f"/eos/out/get/patch/{channel_num}/",
            idle_timeout=0.04,
        )
        for pkt in pkts:
            self._ingest_patch_packet(pkt, self.state.channels)
        return self.state.channels.get(channel_num)

    async def _sync_patch(self, client: EosClient) -> dict[int, PatchedChannel]:
        channels: dict[int, PatchedChannel] = {}
        count_pkt = await client.request(
            "/eos/get/patch/count", expect_prefix="/eos/out/get/patch/count"
        )
        count = int(count_pkt.args[0]) if count_pkt.args else 0

        for start in range(0, count, _BATCH_SIZE):
            batch = [
                ("/eos/get/patch/index", (idx,))
                for idx in range(start, min(start + _BATCH_SIZE, count))
            ]
            pkts = await client.send_batch_and_collect(
                batch,
                expect_prefix="/eos/out/get/patch/",
                idle_timeout=0.05,
            )
            for pkt in pkts:
                self._ingest_patch_packet(pkt, channels)
        return channels

    @staticmethod
    def _ingest_patch_packet(pkt: Any, channels: dict[int, PatchedChannel]) -> None:
        parts = pkt.address.split("/")
        if len(parts) >= 8 and parts[7] == "list":
            ch_num = int(parts[5])
            part_num = int(parts[6])
            if part_num != 0 and ch_num in channels:
                return
            args = pkt.args
            channels[ch_num] = PatchedChannel(
                channel=ch_num,
                part=part_num,
                uid=str(args[1]) if len(args) > 1 else "",
                label=str(args[2]) if len(args) > 2 else "",
                manufacturer=str(args[3]) if len(args) > 3 else "",
                fixture_type=str(args[4]) if len(args) > 4 else "",
                address=int(args[5]) if len(args) > 5 and args[5] != "" else 0,
                current_level=float(args[7]) if len(args) > 7 and args[7] != "" else 0.0,
                gel=str(args[8]) if len(args) > 8 else "",
            )
        elif len(parts) >= 8 and parts[7] == "notes":
            ch_num = int(parts[5])
            if ch_num in channels and len(pkt.args) > 2:
                channels[ch_num].notes = str(pkt.args[2])

    async def _sync_groups(self, client: EosClient) -> dict[int, Group]:
        groups: dict[int, Group] = {}
        count_pkt = await client.request(
            "/eos/get/group/count", expect_prefix="/eos/out/get/group/count"
        )
        count = int(count_pkt.args[0]) if count_pkt.args else 0

        for start in range(0, count, _BATCH_SIZE):
            batch = [
                ("/eos/get/group/index", (idx,))
                for idx in range(start, min(start + _BATCH_SIZE, count))
            ]
            pkts = await client.send_batch_and_collect(
                batch,
                expect_prefix="/eos/out/get/group/",
                idle_timeout=0.05,
            )
            for pkt in pkts:
                parts = pkt.address.split("/")
                if len(parts) >= 7 and parts[6] == "list":
                    grp_num = int(float(parts[5]))
                    grp = groups.setdefault(grp_num, Group(number=grp_num))
                    if len(pkt.args) > 1:
                        grp.uid = str(pkt.args[1])
                    if len(pkt.args) > 2:
                        grp.label = str(pkt.args[2])
                elif len(parts) >= 8 and parts[6] == "channels" and parts[7] == "list":
                    grp_num = int(float(parts[5]))
                    grp = groups.setdefault(grp_num, Group(number=grp_num))
                    parsed = parse_channel_args(pkt.args[2:])
                    if parsed:
                        grp.channels = list(dict.fromkeys([*grp.channels, *parsed]))
        return groups

    async def _sync_cues(self, client: EosClient) -> list[Cue]:
        cues: list[Cue] = []
        cuelist_count_pkt = await client.request(
            "/eos/get/cuelist/count", expect_prefix="/eos/out/get/cuelist/count"
        )
        list_count = int(cuelist_count_pkt.args[0]) if cuelist_count_pkt.args else 0
        if list_count == 0:
            return cues

        cl_batch = [("/eos/get/cuelist/index", (idx,)) for idx in range(list_count)]
        cl_pkts = await client.send_batch_and_collect(
            cl_batch,
            expect_prefix="/eos/out/get/cuelist/",
            idle_timeout=0.04,
        )
        cue_lists: list[int] = []
        for pkt in cl_pkts:
            parts = pkt.address.split("/")
            if len(parts) >= 7 and parts[6] == "list":
                cue_lists.append(int(parts[5]))
        if not cue_lists:
            cue_lists = [1]

        for cl in cue_lists:
            cnt_pkt = await client.request(
                f"/eos/get/cue/{cl}/count",
                expect_prefix=f"/eos/out/get/cue/{cl}/count",
            )
            cue_count = int(cnt_pkt.args[0]) if cnt_pkt.args else 0
            for start in range(0, cue_count, _BATCH_SIZE):
                batch = [
                    (f"/eos/get/cue/{cl}/index", (idx,))
                    for idx in range(start, min(start + _BATCH_SIZE, cue_count))
                ]
                pkts = await client.send_batch_and_collect(
                    batch,
                    expect_prefix=f"/eos/out/get/cue/{cl}/",
                    idle_timeout=0.05,
                )
                for pkt in pkts:
                    parts = pkt.address.split("/")
                    if len(parts) >= 9 and parts[8] == "list":
                        cue_num = parts[6]
                        part_num = int(parts[7])
                        args = pkt.args
                        cues.append(
                            Cue(
                                cue_list=cl,
                                cue_number=cue_num,
                                part=part_num,
                                uid=str(args[1]) if len(args) > 1 else "",
                                label=str(args[2]) if len(args) > 2 else "",
                                scene=str(args[27]) if len(args) > 27 else "",
                            )
                        )
        return cues

    async def _sync_palettes(self, client: EosClient) -> list[Palette]:
        palettes: list[Palette] = []
        for cat in ("ip", "fp", "cp", "bp", "preset"):
            cnt_pkt = await client.request(
                f"/eos/get/{cat}/count",
                expect_prefix=f"/eos/out/get/{cat}/count",
            )
            cnt = int(cnt_pkt.args[0]) if cnt_pkt.args else 0
            for start in range(0, cnt, _BATCH_SIZE):
                batch = [
                    (f"/eos/get/{cat}/index", (idx,))
                    for idx in range(start, min(start + _BATCH_SIZE, cnt))
                ]
                pkts = await client.send_batch_and_collect(
                    batch,
                    expect_prefix=f"/eos/out/get/{cat}/",
                    idle_timeout=0.05,
                )
                for pkt in pkts:
                    parts = pkt.address.split("/")
                    if len(parts) >= 7 and parts[6] == "list":
                        palettes.append(
                            Palette(
                                category=cat,
                                number=parts[5],
                                uid=str(pkt.args[1]) if len(pkt.args) > 1 else "",
                                label=str(pkt.args[2]) if len(pkt.args) > 2 else "",
                            )
                        )
        return palettes

    async def _sync_submasters(self, client: EosClient) -> dict[int, Submaster]:
        subs: dict[int, Submaster] = {}
        cnt_pkt = await client.request(
            "/eos/get/sub/count", expect_prefix="/eos/out/get/sub/count"
        )
        cnt = int(cnt_pkt.args[0]) if cnt_pkt.args else 0
        for start in range(0, cnt, _BATCH_SIZE):
            batch = [
                ("/eos/get/sub/index", (idx,))
                for idx in range(start, min(start + _BATCH_SIZE, cnt))
            ]
            pkts = await client.send_batch_and_collect(
                batch,
                expect_prefix="/eos/out/get/sub/",
                idle_timeout=0.05,
            )
            for pkt in pkts:
                parts = pkt.address.split("/")
                if len(parts) >= 7 and parts[6] == "list":
                    num = int(float(parts[5]))
                    subs[num] = Submaster(
                        number=num,
                        uid=str(pkt.args[1]) if len(pkt.args) > 1 else "",
                        label=str(pkt.args[2]) if len(pkt.args) > 2 else "",
                    )
        return subs

    def lookup(self, query: str) -> LookupResult:
        """Ranked, cross-referenced search across cached showfile entities.

        Passing ``""`` or ``"*"`` returns all cached entities sorted by number.
        """
        full_q = query.lower().strip()
        if full_q in ("", "*"):
            return LookupResult(
                query=query,
                channels=sorted(self.state.channels.values(), key=lambda c: c.channel),
                groups=sorted(self.state.groups.values(), key=lambda g: g.number),
                cues=sorted(self.state.cues, key=lambda c: (c.cue_list, c.cue_number)),
                palettes=sorted(self.state.palettes, key=lambda p: (p.category, p.number)),
                submasters=sorted(self.state.submasters.values(), key=lambda s: s.number),
            )
        terms = [t for t in full_q.split() if t]

        scored_groups: list[tuple[int, Group]] = []
        for grp in self.state.groups.values():
            s = _score_match(f"{grp.number} {grp.label}", terms, full_q)
            if s > 0:
                scored_groups.append((s, grp))
        scored_groups.sort(key=lambda item: (-item[0], item[1].number))
        matched_groups = [g for _, g in scored_groups]

        scored_channels: dict[int, tuple[int, PatchedChannel]] = {}
        for ch in self.state.channels.values():
            s = _score_match(
                f"{ch.channel} {ch.label} {ch.position} {ch.purpose} {ch.fixture_type} {ch.gel} {ch.notes}",
                terms,
                full_q,
            )
            if s > 0:
                scored_channels[ch.channel] = (s, ch)

        for grp_score, grp in scored_groups:
            for ch_num in grp.channels:
                if ch_num in self.state.channels and ch_num not in scored_channels:
                    scored_channels[ch_num] = (max(10, grp_score - 10), self.state.channels[ch_num])

        matched_channels = [
            ch
            for _, ch in sorted(
                scored_channels.values(), key=lambda item: (-item[0], item[1].channel)
            )
        ]

        scored_cues: list[tuple[int, Cue]] = []
        for cue in self.state.cues:
            s = _score_match(
                f"{cue.cue_list}/{cue.cue_number} {cue.cue_number} {cue.label} {cue.notes} {cue.scene}",
                terms,
                full_q,
            )
            if s > 0:
                scored_cues.append((s, cue))
        scored_cues.sort(key=lambda item: (-item[0], item[1].cue_list, item[1].cue_number))
        matched_cues = [c for _, c in scored_cues]

        scored_palettes: list[tuple[int, Palette]] = []
        for pal in self.state.palettes:
            s = _score_match(f"{pal.category} {pal.number} {pal.label}", terms, full_q)
            if s > 0:
                scored_palettes.append((s, pal))
        scored_palettes.sort(key=lambda item: (-item[0], item[1].category, item[1].number))
        matched_palettes = [p for _, p in scored_palettes]

        scored_subs: list[tuple[int, Submaster]] = []
        for sub in self.state.submasters.values():
            s = _score_match(f"{sub.number} {sub.label}", terms, full_q)
            if s > 0:
                scored_subs.append((s, sub))
        scored_subs.sort(key=lambda item: (-item[0], item[1].number))
        matched_subs = [s for _, s in scored_subs]

        return LookupResult(
            query=query,
            channels=matched_channels,
            groups=matched_groups,
            cues=matched_cues,
            palettes=matched_palettes,
            submasters=matched_subs,
        )
