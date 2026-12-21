"""Allowlisted website opening and safe web-search skills."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Callable
from urllib.parse import quote_plus
import webbrowser

from ..base import PrimeSkill
from ..contracts import PermissionLevel, SkillExecution, SkillMatch


UrlOpener = Callable[[str], object]


@dataclass(frozen=True)
class WebsiteDefinition:
    key: str
    spoken_names: tuple[str, ...]
    url: str
    response_name: str


WEBSITES = (
    WebsiteDefinition(
        key="google",
        spoken_names=("google",),
        url="https://www.google.com",
        response_name="Google",
    ),
    WebsiteDefinition(
        key="youtube",
        spoken_names=("youtube", "you tube"),
        url="https://www.youtube.com",
        response_name="YouTube",
    ),
)


def _default_opener(url: str) -> object:
    return webbrowser.open(url, new=2)


class WebsiteOpenSkill(PrimeSkill):
    name = "open_website"
    description = "Open Google or YouTube"
    permission = PermissionLevel.WEB_NAVIGATION
    priority = 190

    def __init__(self, opener: UrlOpener | None = None):
        self.opener = opener or _default_opener
        aliases = []

        for website in WEBSITES:
            for spoken_name in website.spoken_names:
                aliases.append((spoken_name, website))

        aliases.sort(key=lambda item: len(item[0]), reverse=True)
        self._aliases = tuple(aliases)
        alias_pattern = "|".join(
            re.escape(alias)
            for alias, _ in self._aliases
        )
        self._pattern = re.compile(
            rf"^(?:please )?(?:open|go to|launch) "
            rf"(?:the )?(?P<website>{alias_pattern})"
            rf"(?: website)?(?: please)?$"
        )

    def match(self, command: str) -> SkillMatch | None:
        match = self._pattern.fullmatch(command)

        if match is None:
            return None

        spoken_name = match.group("website")

        for alias, website in self._aliases:
            if spoken_name == alias:
                return SkillMatch(
                    confidence=100,
                    arguments={"website": website.key},
                )

        return None

    def execute(self, match: SkillMatch) -> SkillExecution:
        key = match.arguments["website"]
        website = next(item for item in WEBSITES if item.key == key)
        self.opener(website.url)

        return SkillExecution(
            success=True,
            response=f"Opening {website.response_name}.",
        )


class WebSearchSkill(PrimeSkill):
    name = "web_search"
    description = "Search Google for a spoken query"
    permission = PermissionLevel.WEB_NAVIGATION
    priority = 160

    _pattern = re.compile(
        r"^(?:please )?(?:"
        r"search(?: google)? for|"
        r"look up|"
        r"google"
        r") (?P<query>.+)$"
    )

    def __init__(self, opener: UrlOpener | None = None):
        self.opener = opener or _default_opener

    def match(self, command: str) -> SkillMatch | None:
        match = self._pattern.fullmatch(command)

        if match is None:
            return None

        query = match.group("query").strip()

        if query.endswith(" please"):
            query = query[:-7].strip()

        if not query or len(query) > 200:
            return None

        return SkillMatch(
            confidence=90,
            arguments={"query": query},
        )

    def execute(self, match: SkillMatch) -> SkillExecution:
        query = match.arguments["query"]
        url = (
            "https://www.google.com/search?"
            f"safe=active&q={quote_plus(query)}"
        )
        self.opener(url)

        return SkillExecution(
            success=True,
            response=f"Searching Google for {query}.",
        )
