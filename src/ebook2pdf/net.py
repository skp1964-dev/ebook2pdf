"""Polite HTTP fetching: User-Agent identity, robots.txt gating, delay, backoff.

A thin wrapper around :class:`httpx.Client` used by the web fetch feature and
by URL ingestion.  Politeness is a default, not a straitjacket: robots.txt is
honoured when present (absent or unreadable rules mean "anything goes"), the
per-host spacing follows the site's ``Crawl-delay`` when it declares one, and
rate-limit responses (429/403/503) back off before giving up.
"""

from __future__ import annotations

import time
from urllib import robotparser
from urllib.parse import urljoin, urlparse

import httpx

from . import __version__
from .errors import FetchError, RobotsDisallowedError

DEFAULT_USER_AGENT = f"ebook2pdf/{__version__} (+https://github.com/skp1964-dev/ebook2pdf)"
DEFAULT_DELAY_SECONDS = 0.5
BACKOFF_REASONS = frozenset({429, 403, 503})
BACKOFF_SCHEDULE = (1.0, 4.0, 12.0)
MAX_BACKOFF = 30.0
SKIP_SCHEMES = frozenset({"mailto", "javascript", "data", "ftp", "tel"})


class PoliteClient:
    """An httpx client that fetches politely and remembers what it saw."""

    def __init__(
        self,
        *,
        user_agent: str | None = None,
        delay: float = DEFAULT_DELAY_SECONDS,
        follow_robots: bool = True,
    ) -> None:
        self.user_agent = user_agent or DEFAULT_USER_AGENT
        self._client = httpx.Client(
            headers={"User-Agent": self.user_agent},
            follow_redirects=True,
            timeout=30.0,
        )
        self.delay = delay
        self.follow_robots = follow_robots
        self.robots: dict[str, robotparser.RobotFileParser | None] = {}
        self._last_request: dict[str, float] = {}

    @property
    def http(self) -> httpx.Client:
        """The underlying client, for asset fetching."""
        return self._client

    def robots_for(self, url: str) -> robotparser.RobotFileParser | None:
        """The parsed robots.txt for this URL's origin, or None when absent."""
        parts = urlparse(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self.robots:
            parser: robotparser.RobotFileParser | None = None
            if self.follow_robots:
                robots_url = urljoin(f"{origin}/", "robots.txt")
                try:
                    response = self._client.get(robots_url)
                except httpx.HTTPError:
                    response = None
                if response is not None and response.status_code == 200:
                    parser = robotparser.RobotFileParser()
                    parser.parse(response.text.splitlines())
            self.robots[origin] = parser
        return self.robots[origin]

    def allowed(self, url: str) -> bool:
        """Whether robots.txt (when present) permits fetching ``url``."""
        rules = self.robots_for(url)
        if rules is None:
            return True
        return rules.can_fetch(self.user_agent, url)

    def get(self, url: str) -> httpx.Response:
        """Fetch one URL with per-host spacing, backoff and robots gating."""
        if not self.allowed(url):
            raise RobotsDisallowedError(f"robots.txt forbids fetching {url}")
        self._wait(url)
        response = self._get_with_backoff(url)
        self._last_request[urlparse(url).netloc] = time.monotonic()
        return response

    def _wait(self, url: str) -> None:
        host = urlparse(url).netloc
        last = self._last_request.get(host)
        if last is None:
            return
        wait = self._site_delay(url) - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)

    def _site_delay(self, url: str) -> float:
        """Crawl-delay from robots.txt when it declares one, else our default."""
        rules = self.robots_for(url)
        if rules is not None:
            try:
                raw = rules.crawl_delay(self.user_agent)
                declared = float(raw) if raw is not None else None
            except (TypeError, ValueError):
                declared = None
            if declared is not None and declared > 0:
                return declared
        return self.delay

    def _get_with_backoff(self, url: str) -> httpx.Response:
        last_error: Exception | None = None
        for wait in (*BACKOFF_SCHEDULE, None):
            try:
                response = self._client.get(url)
            except httpx.HTTPError as error:
                last_error = error
                if wait is not None:
                    time.sleep(min(wait, MAX_BACKOFF))
                    continue
                raise FetchError(f"could not fetch {url}: {error}") from error
            if response.status_code in BACKOFF_REASONS and wait is not None:
                time.sleep(min(wait, MAX_BACKOFF))
                continue
            if response.status_code >= 400:
                raise FetchError(f"could not fetch {url}: HTTP {response.status_code}")
            return response
        raise FetchError(f"could not fetch {url}: retry budget exhausted ({last_error})")

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> PoliteClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


__all__ = [
    "BACKOFF_REASONS",
    "SKIP_SCHEMES",
    "BACKOFF_SCHEDULE",
    "DEFAULT_DELAY_SECONDS",
    "DEFAULT_USER_AGENT",
    "MAX_BACKOFF",
    "PoliteClient",
]
