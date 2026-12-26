from __future__ import annotations

import re
from dataclasses import dataclass

EOS_GEL_MANUFACTURERS: dict[int, str] = {
    1: "Apollo",
    2: "GAM",
    3: "LEE",
    4: "Rosco Other",
    5: "Roscolux",
    6: "Rosco Supergel",
    7: "Rosco e-colour",
    8: "TokyoBS",
    9: "LEE CL",
}


@dataclass(frozen=True, slots=True)
class GelSpec:
    """CIE 1931 xy chromaticity specification for a theatrical gel."""

    code: str
    name: str
    manufacturer: str
    eos_mfg_code: int
    gel_number: str
    x: float
    y: float

    @property
    def eos_gel_syntax(self) -> str:
        """Return Eos command-line gel notation, e.g. ``3/201``."""
        return f"{self.eos_mfg_code}/{self.gel_number}"


# Standard theatrical LEE (mfg=3) and Roscolux (mfg=5) CIE 1931 xy approximations
GEL_TABLE: tuple[GelSpec, ...] = (
    # LEE Filters (eos_mfg_code = 3)
    GelSpec("L106", "Primary Red", "LEE", 3, "106", 0.675, 0.305),
    GelSpec("L115", "Peacock Blue", "LEE", 3, "115", 0.145, 0.340),
    GelSpec("L119", "Dark Blue", "LEE", 3, "119", 0.140, 0.065),
    GelSpec("L120", "Deep Blue", "LEE", 3, "120", 0.145, 0.055),
    GelSpec("L132", "Medium Blue", "LEE", 3, "132", 0.155, 0.165),
    GelSpec("L136", "Pale Lavender", "LEE", 3, "136", 0.305, 0.275),
    GelSpec("L139", "Primary Green", "LEE", 3, "139", 0.210, 0.690),
    GelSpec("L152", "Pale Gold", "LEE", 3, "152", 0.425, 0.390),
    GelSpec("L154", "Pale Rose", "LEE", 3, "154", 0.405, 0.355),
    GelSpec("L161", "Slate Blue", "LEE", 3, "161", 0.225, 0.270),
    GelSpec("L174", "Dark Steel Blue", "LEE", 3, "174", 0.215, 0.240),
    GelSpec("L195", "Zenith Blue", "LEE", 3, "195", 0.155, 0.095),
    GelSpec("L200", "Double CTB", "LEE", 3, "200", 0.235, 0.245),
    GelSpec("L201", "Full CTB", "LEE", 3, "201", 0.265, 0.275),
    GelSpec("L202", "Half CTB", "LEE", 3, "202", 0.300, 0.315),
    GelSpec("L203", "Quarter CTB", "LEE", 3, "203", 0.335, 0.345),
    GelSpec("L204", "Full CTO", "LEE", 3, "204", 0.460, 0.410),
    GelSpec("L205", "Half CTO", "LEE", 3, "205", 0.420, 0.395),
    GelSpec("L206", "Quarter CTO", "LEE", 3, "206", 0.385, 0.380),
    GelSpec("L707", "Ultimate Violet", "LEE", 3, "707", 0.185, 0.085),
    # Roscolux (eos_mfg_code = 5)
    GelSpec("R02", "Bastard Amber", "Roscolux", 5, "02", 0.415, 0.380),
    GelSpec("R26", "Light Red", "Roscolux", 5, "26", 0.665, 0.315),
    GelSpec("R33", "No Color Pink", "Roscolux", 5, "33", 0.425, 0.335),
    GelSpec("R51", "Surprise Pink", "Roscolux", 5, "51", 0.320, 0.275),
    GelSpec("R60", "No Color Blue", "Roscolux", 5, "60", 0.285, 0.305),
    GelSpec("R65", "Daylight Blue", "Roscolux", 5, "65", 0.205, 0.265),
    GelSpec("R80", "Primary Blue", "Roscolux", 5, "80", 0.145, 0.115),
    GelSpec("R83", "Medium Blue", "Roscolux", 5, "83", 0.148, 0.085),
    GelSpec("R99", "Chocolate", "Roscolux", 5, "99", 0.475, 0.395),
    GelSpec("R358", "Rose Indigo", "Roscolux", 5, "358", 0.220, 0.115),
)

_MFG_SLASH_RE = re.compile(r"^(3|5)/(\d+)$")
_CODE_RE = re.compile(r"^(?:lee|l|roscolux|rosco|r)\s*0*(\d+)$", re.IGNORECASE)


def resolve_gel(query: str) -> GelSpec | None:
    """Resolve a gel code (e.g. ``L201``, ``3/201``, ``R80``) or name (``Full CTB``) to a ``GelSpec``."""
    cleaned = query.strip()
    if not cleaned:
        return None
    upper = cleaned.upper().replace(" ", "")

    for gel in GEL_TABLE:
        if gel.code.upper() == upper:
            return gel

    if m := _MFG_SLASH_RE.match(upper):
        mfg_code, num = int(m.group(1)), m.group(2).lstrip("0") or "0"
        for gel in GEL_TABLE:
            if gel.eos_mfg_code == mfg_code and (gel.gel_number.lstrip("0") or "0") == num:
                return gel

    if m := _CODE_RE.match(cleaned):
        prefix = "L" if cleaned.lower().startswith("l") else "R"
        num = m.group(1).lstrip("0") or "0"
        for gel in GEL_TABLE:
            if gel.code.startswith(prefix) and (gel.gel_number.lstrip("0") or "0") == num:
                return gel

    q_lower = cleaned.lower()
    for gel in GEL_TABLE:
        if gel.name.lower() == q_lower:
            return gel
    for gel in GEL_TABLE:
        if q_lower in gel.name.lower():
            return gel
    return None
