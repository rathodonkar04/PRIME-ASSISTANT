"""Built-in PRIME skill implementations."""

from .applications import ApplicationLaunchSkill
from .information import CapabilitySkill, DateSkill, TimeSkill
from .web import WebSearchSkill, WebsiteOpenSkill


__all__ = [
    "ApplicationLaunchSkill",
    "CapabilitySkill",
    "DateSkill",
    "TimeSkill",
    "WebSearchSkill",
    "WebsiteOpenSkill",
]
