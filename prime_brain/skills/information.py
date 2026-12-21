"""Read-only local information and capability skills."""

from __future__ import annotations

from datetime import datetime
import re
from typing import Callable

from ..base import PrimeSkill
from ..contracts import PermissionLevel, SkillExecution, SkillMatch


Clock = Callable[[], datetime]


class TimeSkill(PrimeSkill):
    name = "current_time"
    description = "Tell the current local time"
    permission = PermissionLevel.INFORMATION
    priority = 180

    _pattern = re.compile(
        r"^(?:please )?(?:"
        r"what time is it|"
        r"what is the time|"
        r"tell me the time|"
        r"current time|"
        r"time"
        r")(?: please)?$"
    )

    def __init__(self, clock: Clock | None = None):
        self.clock = clock or datetime.now

    def match(self, command: str) -> SkillMatch | None:
        if self._pattern.fullmatch(command):
            return SkillMatch(confidence=100)
        return None

    def execute(self, match: SkillMatch) -> SkillExecution:
        now = self.clock()
        hour = now.strftime("%I").lstrip("0") or "0"
        response = f"It is {hour}:{now:%M} {now:%p}."
        return SkillExecution(success=True, response=response)


class DateSkill(PrimeSkill):
    name = "current_date"
    description = "Tell today's local date"
    permission = PermissionLevel.INFORMATION
    priority = 180

    _pattern = re.compile(
        r"^(?:please )?(?:"
        r"what is the date|"
        r"what s the date|"
        r"what day is it|"
        r"tell me the date|"
        r"today s date|"
        r"current date|"
        r"date"
        r")(?: please)?$"
    )

    def __init__(self, clock: Clock | None = None):
        self.clock = clock or datetime.now

    def match(self, command: str) -> SkillMatch | None:
        if self._pattern.fullmatch(command):
            return SkillMatch(confidence=100)
        return None

    def execute(self, match: SkillMatch) -> SkillExecution:
        now = self.clock()
        day = str(now.day)
        response = (
            f"Today is {now:%A}, {now:%B} {day}, {now:%Y}."
        )
        return SkillExecution(success=True, response=response)


class CapabilitySkill(PrimeSkill):
    name = "list_capabilities"
    description = "List currently available PRIME commands"
    permission = PermissionLevel.INFORMATION
    priority = 170

    _pattern = re.compile(
        r"^(?:please )?(?:"
        r"help|"
        r"what can you do|"
        r"what commands can you do|"
        r"list commands|"
        r"show commands"
        r")(?: please)?$"
    )

    def match(self, command: str) -> SkillMatch | None:
        if self._pattern.fullmatch(command):
            return SkillMatch(confidence=100)
        return None

    def execute(self, match: SkillMatch) -> SkillExecution:
        response = (
            "I can open Notepad, Calculator, Visual Studio Code, "
            "Google and YouTube; tell the time or date; and search "
            "Google."
        )
        return SkillExecution(success=True, response=response)
