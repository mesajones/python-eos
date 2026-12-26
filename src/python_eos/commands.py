from __future__ import annotations

import re

from pydantic import BaseModel, Field

_SINGLE_DIGIT_PARAM_RE = re.compile(
    r"\b(At(?:\s*[+-])?|Pan|Tilt|Zoom|Edge|Iris)\s+(-?)(\d)(?![\d.])\b",
    re.IGNORECASE,
)


def lint_eos_command(command: str) -> tuple[str, list[str]]:
    """Lint an Eos command string and auto-pad single-digit level/parameter values.

    In Eos command syntax, single-digit values like ``At 5`` or ``Pan -8`` are parsed
    as ``50%`` or ``-80`` unless zero-padded (``At 05``, ``Pan -08``).
    """
    warnings: list[str] = []

    def _pad(match: re.Match[str]) -> str:
        keyword, sign, digit = match.group(1), match.group(2), match.group(3)
        original = match.group(0)
        padded = f"{keyword} {sign}0{digit}"
        warnings.append(
            f"Auto-padded single-digit value {original!r} -> {padded!r} to prevent x10 Eos parsing."
        )
        return padded

    normalized = _SINGLE_DIGIT_PARAM_RE.sub(_pad, command.strip())
    return normalized, warnings


class CommandResult(BaseModel):
    """Result returned by ``EosClient.cmd()``."""

    command: str
    command_line: str = ""
    is_error: bool = False
    message: str = ""
    warnings: list[str] = Field(default_factory=list)
