"""Deterministic skill registry and permission-aware command router."""

from __future__ import annotations

import logging
from typing import Iterable

from .base import PrimeSkill
from .contracts import CommandResult, PermissionLevel
from .normalization import is_cancellation, normalize_command


LOGGER = logging.getLogger(__name__)


class SkillRegistry:
    """Register skills explicitly and route commands deterministically."""

    def __init__(
        self,
        *,
        allowed_permissions: Iterable[PermissionLevel] | None = None,
    ):
        if allowed_permissions is None:
            allowed_permissions = (
                PermissionLevel.INFORMATION,
                PermissionLevel.APPLICATION_LAUNCH,
                PermissionLevel.WEB_NAVIGATION,
            )

        self.allowed_permissions = frozenset(allowed_permissions)
        self._skills: list[PrimeSkill] = []
        self._names: set[str] = set()

    @property
    def skills(self) -> tuple[PrimeSkill, ...]:
        """Return the registered skills without exposing mutable state."""

        return tuple(self._skills)

    def register(self, skill: PrimeSkill) -> None:
        """Register one uniquely named skill."""

        if not skill.name or not skill.name.strip():
            raise ValueError("Every skill requires a non-empty name.")

        if skill.name in self._names:
            raise ValueError(f"Duplicate skill name: {skill.name}")

        self._skills.append(skill)
        self._names.add(skill.name)

    def route(self, command: str) -> CommandResult:
        """Match and safely execute one natural-language command."""

        normalized = normalize_command(command)

        if not normalized:
            return CommandResult(
                handled=False,
                success=False,
                response="I did not receive a command.",
                intent="empty_command",
                permission=PermissionLevel.INFORMATION,
                normalized_command=normalized,
            )

        if is_cancellation(normalized):
            return CommandResult(
                handled=True,
                success=True,
                response="Okay, I will not do that.",
                intent="cancelled_command",
                permission=PermissionLevel.INFORMATION,
                normalized_command=normalized,
            )

        candidates = []

        for registration_index, skill in enumerate(self._skills):
            try:
                match = skill.match(normalized)
            except Exception:
                LOGGER.exception("Skill matching failed: %s", skill.name)
                continue

            if match is not None:
                candidates.append(
                    (
                        match.confidence,
                        skill.priority,
                        -registration_index,
                        skill,
                        match,
                    )
                )

        if not candidates:
            return CommandResult(
                handled=False,
                success=False,
                response="That command is not available yet.",
                intent="unknown_command",
                permission=PermissionLevel.INFORMATION,
                normalized_command=normalized,
            )

        _, _, _, skill, match = max(
            candidates,
            key=lambda candidate: candidate[:3],
        )

        if skill.permission not in self.allowed_permissions:
            return CommandResult(
                handled=True,
                success=False,
                response=(
                    "That command needs permission before I can run it."
                ),
                intent=skill.name,
                permission=skill.permission,
                normalized_command=normalized,
            )

        try:
            execution = skill.execute(match)
        except Exception:
            LOGGER.exception("Skill execution failed: %s", skill.name)
            return CommandResult(
                handled=True,
                success=False,
                response="I could not complete that command.",
                intent=skill.name,
                permission=skill.permission,
                normalized_command=normalized,
            )

        return CommandResult(
            handled=True,
            success=execution.success,
            response=execution.response,
            intent=skill.name,
            permission=skill.permission,
            normalized_command=normalized,
        )
