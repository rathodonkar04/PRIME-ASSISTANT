"""Shared data contracts for PRIME's deterministic command brain."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping


class PermissionLevel(str, Enum):
    """Permission categories used to keep skill execution explicit."""

    INFORMATION = "information"
    APPLICATION_LAUNCH = "application_launch"
    WEB_NAVIGATION = "web_navigation"
    SYSTEM_CHANGE = "system_change"
    DESTRUCTIVE = "destructive"


@dataclass(frozen=True)
class SkillMatch:
    """A skill's match score and extracted arguments."""

    confidence: int
    arguments: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class SkillExecution:
    """The result returned by a skill implementation."""

    success: bool
    response: str


@dataclass(frozen=True)
class CommandResult:
    """Complete routing and execution result for one command."""

    handled: bool
    success: bool
    response: str
    intent: str
    permission: PermissionLevel
    normalized_command: str
