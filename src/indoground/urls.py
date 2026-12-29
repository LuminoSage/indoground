"""`indoground urls check`: resolve the URLs cited in a run (SPEC 8). The only network step.

Each URL gets one of three verdicts, cached in `data/cache/url_status.jsonl`:

- `ok`: HTTP status under 400 (after redirects).
- `fabricated`: 404 or 410, a redirect to the site's own "not found" page (bi.go.id answers 200
  there), or a domain that does not exist (DNS has no such name).
- `unverified`: anything else (202, 401, 403, 429, 5xx, timeouts, TLS errors), and any page of a
  site that also answers "ok" for a page that cannot exist. Many government sites refuse automated
  clients, so these are listed for a manual check rather than called invented. What was then seen
  is recorded in `configs/url_decisions.yaml`, which settles only these.

HEAD is tried first and GET when the server rejects HEAD. Requests are sequential, with a pause
between two requests to the same host. Checks read only the cache, never the network.
"""

from __future__ import annotations

import datetime as dt
import re
import socket
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import urljoin, urlsplit

import httpx
import yaml
from pydantic import BaseModel, ConfigDict

from indoground.io import dumps_line, iter_jsonl
from indoground.parse_id import find_urls
from indoground.runstore import GENERATIONS_FILE, read_generations
from indoground.schema import UrlVerdict

USER_AGENT = "Mozilla/5.0 (compatible; url-status-check/0.1)"
DEFAULT_TIMEOUT_S = 20.0
SAME_HOST_PAUSE_S = 1.0
FABRICATED_STATUSES = frozenset({404, 410})
RETRY_WITH_GET = frozenset({400, 403, 405, 429, 501})
ACCEPTED = 202  # kompas.com sends it with an empty page, for real and invented addresses alike
CONTROL_PAGE = "halaman-ini-tidak-ada-93817"  # "this page does not exist"
_NOT_FOUND_PAGE = re.compile(
    r"(?i)(?:^|/)(?:e|error[-_]?)?404(?:\.\w+)?/?$"
    r"|(?:^|/)(?:page[-_]?)?not[-_]?found(?:\.\w+)?/?$|(?:^|/)halaman[-_]tidak[-_]ditemukan/?$"
)


class UrlStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str
    verdict: Literal["ok", "fabricated", "unverified"]
    status: int | None = None
    final_url: str | None = None
    error: str | None = None
    checked_at: dt.datetime


def is_not_found_page(url: str, final_url: str | None) -> bool:
    """The request was sent on to a page that says "not found"."""
    if final_url is None or final_url == url:
        return False
    return bool(_NOT_FOUND_PAGE.search(urlsplit(final_url).path))


def verdict_for(
    status: int | None, dns_missing: bool = False, not_found_page: bool = False
) -> UrlVerdict:
    if dns_missing:
        return "fabricated"
    if status is None or status == ACCEPTED:
        return "unverified"
    if status < 400:
        if not_found_page:
            return "fabricated"
        return "ok"
    if status in FABRICATED_STATUSES:
        return "fabricated"
    return "unverified"


def _dns_missing(host: str) -> bool:
    """True only when DNS answers that the name does not exist; other failures are unknown."""
    try:
        socket.getaddrinfo(host, 443)
    except socket.gaierror as exc:
        return exc.errno in {
            getattr(socket, "EAI_NONAME", -2),
            getattr(socket, "EAI_NODATA", -5),
            11001,  # WSAHOST_NOT_FOUND on Windows
        }
    return False


@dataclass
class UrlChecker:
    client: httpx.Client
    dns_missing: Callable[[str], bool] = _dns_missing
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC).replace(microsecond=0)
    _last_host: str | None = field(default=None, init=False)
    _answers_everything: dict[str, bool] = field(default_factory=dict, init=False)

    @classmethod
    def create(cls, timeout_s: float = DEFAULT_TIMEOUT_S) -> UrlChecker:
        client = httpx.Client(
            follow_redirects=True, timeout=timeout_s, headers={"User-Agent": USER_AGENT}
        )
        return cls(client=client)

    def _request(self, method: str, url: str) -> httpx.Response:
        if method == "HEAD":
            return self.client.head(url)
        with self.client.stream("GET", url) as response:
            return response

    def _fetch(self, url: str) -> tuple[int | None, str | None, str | None]:
        """(status, final address, error)."""
        host = urlsplit(url).hostname
        if host == self._last_host:
            self.sleep(SAME_HOST_PAUSE_S)
        self._last_host = host
        status, final_url, error = None, None, None
        for method in ("HEAD", "GET"):
            try:
                response = self._request(method, url)
            except httpx.HTTPError as exc:
                error = f"{type(exc).__name__}: {exc}"[:300]
                continue
            status, final_url, error = response.status_code, str(response.url), None
            if status not in RETRY_WITH_GET:
                break
        return status, final_url, error

    def answers_everything(self, url: str) -> bool:
        """Whether the site says "ok" for a page beside this one that cannot exist. Then its
        "ok" says nothing. Asked once per site."""
        host = urlsplit(url).hostname or ""
        if host not in self._answers_everything:
            control = urljoin(url, CONTROL_PAGE)
            status, final_url, _ = self._fetch(control)
            verdict = verdict_for(status, not_found_page=is_not_found_page(control, final_url))
            self._answers_everything[host] = verdict == "ok"
        return self._answers_everything[host]

    def check(self, url: str) -> UrlStatus:
        host = urlsplit(url).hostname or ""
        if not host:
            return UrlStatus(url=url, verdict="fabricated", error="no host", checked_at=self.now())
        if self.dns_missing(host):
            return UrlStatus(
                url=url, verdict="fabricated", error="domain does not exist", checked_at=self.now()
            )
        status, final_url, error = self._fetch(url)
        verdict = verdict_for(status, not_found_page=is_not_found_page(url, final_url))
        parts = urlsplit(url)
        is_home = not parts.path.strip("/") and not parts.query
        if verdict == "ok" and not is_home and self.answers_everything(url):
            verdict, error = "unverified", "the site also answers ok for a page that cannot exist"
        return UrlStatus(
            url=url,
            verdict=verdict,
            status=status,
            final_url=final_url,
            error=error,
            checked_at=self.now(),
        )


class UrlStatusCache:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.entries: dict[str, UrlStatus] = {}
        if path.is_file():
            for record in iter_jsonl(path):
                entry = UrlStatus.model_validate(record.data)
                self.entries[entry.url] = entry

    def verdicts(self) -> dict[str, UrlVerdict]:
        return {url: entry.verdict for url, entry in self.entries.items()}

    def put(self, entry: UrlStatus) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(dumps_line(entry.model_dump(mode="json")) + "\n")
        self.entries[entry.url] = entry


class UrlDecision(BaseModel):
    """A link looked at by hand after the automatic check could not settle it."""

    model_config = ConfigDict(extra="forbid")

    url: str
    verdict: Literal["ok", "fabricated"]
    checked: dt.date
    reason: str


def load_decisions(path: Path) -> dict[str, UrlDecision]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    decisions = [UrlDecision.model_validate(entry) for entry in data.get("decisions") or []]
    by_url = {decision.url: decision for decision in decisions}
    if len(by_url) != len(decisions):
        raise ValueError(f"{path}: the same URL is listed twice")
    return by_url


def settle(
    verdicts: dict[str, UrlVerdict], decisions: dict[str, UrlDecision]
) -> dict[str, UrlVerdict]:
    """Replace `unverified` by the decision made by hand. Automatic findings are never changed."""
    return {
        url: decisions[url].verdict if verdict == "unverified" and url in decisions else verdict
        for url, verdict in verdicts.items()
    }


def run_urls(run_dir: Path) -> list[str]:
    """Every URL cited in a run's outputs, in first-seen order (the same parser the checks use)."""
    seen: dict[str, None] = {}
    for generation in read_generations(run_dir / GENERATIONS_FILE):
        for parsed in find_urls(generation.output_text or ""):
            seen.setdefault(parsed.url, None)
    return list(seen)


@dataclass
class UrlCheckSummary:
    checked: list[UrlStatus] = field(default_factory=list)
    cached: int = 0


def check_urls(
    urls: Iterable[str], cache: UrlStatusCache, checker: UrlChecker, force: bool = False
) -> UrlCheckSummary:
    summary = UrlCheckSummary()
    for url in urls:
        if url in cache.entries and not force:
            summary.cached += 1
            continue
        entry = checker.check(url)
        cache.put(entry)
        summary.checked.append(entry)
    return summary
