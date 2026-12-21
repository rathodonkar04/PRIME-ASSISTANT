"""Base interface implemented by every PRIME command skill."""

from __future__ import annotations

from abc import ABC, abstractmethod

from .contracts import PermissionLevel, SkillExecution, SkillMatch


class PrimeSkill(ABC):
    """Small, independently testable unit of command behavior."""

    name: str
    description: str
    permission: PermissionLevel
    priority: int = 100

    @abstractmethod
    def match(self, command: str) -> SkillMatch | None:
        """Return match metadata or ``None`` for an unrelated command."""

    @abstractmethod
    def execute(self, match: SkillMatch) -> SkillExecution:
        """Execute a previously matched command."""
