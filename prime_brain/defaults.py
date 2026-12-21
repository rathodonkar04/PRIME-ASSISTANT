"""Factory for PRIME's default, explicitly allowlisted skill registry."""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Iterable, Sequence

from .contracts import PermissionLevel
from .registry import SkillRegistry
from .skills import (
    ApplicationLaunchSkill,
    CapabilitySkill,
    DateSkill,
    TimeSkill,
    WebSearchSkill,
    WebsiteOpenSkill,
)


def build_default_registry(
    *,
    app_launcher: Callable[[Sequence[str]], object] | None = None,
    url_opener: Callable[[str], object] | None = None,
    clock: Callable[[], datetime] | None = None,
    allowed_permissions: Iterable[PermissionLevel] | None = None,
) -> SkillRegistry:
    """Build the production registry with dependency-injection seams."""

    registry = SkillRegistry(
        allowed_permissions=allowed_permissions,
    )

    registry.register(
        ApplicationLaunchSkill(launcher=app_launcher)
    )
    registry.register(
        WebsiteOpenSkill(opener=url_opener)
    )
    registry.register(
        WebSearchSkill(opener=url_opener)
    )
    registry.register(TimeSkill(clock=clock))
    registry.register(DateSkill(clock=clock))
    registry.register(CapabilitySkill())

    return registry
