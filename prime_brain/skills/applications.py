"""Allowlisted Windows application-launch skill."""

from __future__ import annotations

from dataclasses import dataclass
import re
import subprocess
from typing import Callable, Sequence

from ..base import PrimeSkill
from ..contracts import PermissionLevel, SkillExecution, SkillMatch


ApplicationLauncher = Callable[[Sequence[str]], object]


@dataclass(frozen=True)
class ApplicationDefinition:
    key: str
    spoken_names: tuple[str, ...]
    process_command: tuple[str, ...]
    response_name: str


APPLICATIONS = (
    ApplicationDefinition(
        key="notepad",
        spoken_names=("notepad", "note pad"),
        process_command=("notepad.exe",),
        response_name="Notepad",
    ),
    ApplicationDefinition(
        key="calculator",
        spoken_names=("calculator", "calc"),
        process_command=("calc.exe",),
        response_name="Calculator",
    ),
    ApplicationDefinition(
        key="visual_studio_code",
        spoken_names=(
            "visual studio code",
            "vs code",
            "code editor",
        ),
        process_command=("code",),
        response_name="Visual Studio Code",
    ),
)


def _default_launcher(command: Sequence[str]) -> object:
    return subprocess.Popen(list(command))


class ApplicationLaunchSkill(PrimeSkill):
    """Launch only applications declared in ``APPLICATIONS``."""

    name = "open_application"
    description = "Open Notepad, Calculator or Visual Studio Code"
    permission = PermissionLevel.APPLICATION_LAUNCH
    priority = 200

    def __init__(
        self,
        launcher: ApplicationLauncher | None = None,
    ):
        self.launcher = launcher or _default_launcher
        aliases = []

        for application in APPLICATIONS:
            for spoken_name in application.spoken_names:
                aliases.append(
                    (spoken_name, application)
                )

        aliases.sort(key=lambda item: len(item[0]), reverse=True)
        self._aliases = tuple(aliases)
        alias_pattern = "|".join(
            re.escape(alias)
            for alias, _ in self._aliases
        )
        self._pattern = re.compile(
            rf"^(?:please )?(?:open|launch|start) "
            rf"(?:the )?(?P<application>{alias_pattern})"
            rf"(?: please)?$"
        )

    def match(self, command: str) -> SkillMatch | None:
        match = self._pattern.fullmatch(command)

        if match is None:
            return None

        spoken_name = match.group("application")

        for alias, application in self._aliases:
            if spoken_name == alias:
                return SkillMatch(
                    confidence=100,
                    arguments={"application": application.key},
                )

        return None

    def execute(self, match: SkillMatch) -> SkillExecution:
        key = match.arguments["application"]
        application = next(
            item for item in APPLICATIONS if item.key == key
        )

        self.launcher(application.process_command)

        return SkillExecution(
            success=True,
            response=f"Opening {application.response_name}.",
        )
