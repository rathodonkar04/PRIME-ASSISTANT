"""Public API for PRIME's modular command brain."""

from .base import PrimeSkill
from .contracts import (
    CommandResult,
    PermissionLevel,
    SkillExecution,
    SkillMatch,
)
from .defaults import build_default_registry
from .registry import SkillRegistry


__all__ = [
    "CommandResult",
    "PermissionLevel",
    "PrimeSkill",
    "SkillExecution",
    "SkillMatch",
    "SkillRegistry",
    "build_default_registry",
]
