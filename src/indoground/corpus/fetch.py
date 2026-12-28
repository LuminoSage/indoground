"""Fetch corpus sources: official web pages and PDFs, BMKG feeds, and the BPS WebAPI (SPEC 12).

A site's own rules come first. A page is fetched only when

- its host, and the host it redirects to, are official (`configs/sources_allowlist.yaml`);
- `robots.txt` allows general clients, and does not ask AI crawlers to stay away. This reader is
  not one of those crawlers, but the corpus feeds an LLM, so their refusal is respected too;
- TLS certificates verify. The check is never switched off.

Pages that fail any of this are listed for a person to save by hand. Requests to one host are
sequential with a pause between them; different hosts are read side by side.
"""

from __future__ import annotations

import datetime as dt
import json
import ssl
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from indoground.allowlist import Allowlist
from indoground.corpus.sources import CorpusSource
from indoground.io import sha256_file

USER_AGENT = "Mozilla/5.0 (compatible; corpus-reader/0.1)"
AGENT_TOKEN = "corpus-reader"
AI_CRAWLERS = ("GPTBot", "CCBot", "Google-Extended", "PerplexityBot")
TIMEOUT_S = 30.0
PAUSE_S = 2.0
ATTEMPTS = 3
HOSTS_AT_ONCE = 4
# After this many pages in a row without an answer, the host is left alone for this run.
HOST_FAILURES = 2
MAX_BYTES = 40_000_000

# From https://webapi.bps.go.id/documentation/openapi.yaml (read 2026-12-29). 0000 = national.
BPS_API = "https://webapi.bps.go.id"
BPS_LIST = "/v1/api/list/model/pressrelease/domain/0000/key/{key}"
BPS_VIEW = "/v1/api/view/domain/0000/model/pressrelease/lang/ind/id/{id}/key/{key}"

RAW_EXTENSIONS = {"html": (".html", ".htm"), "pdf": (".pdf",), "json": (".json",)}
CONTENT_TYPES = {"html": ("text/html", "application/xhtml"), "pdf": ("pdf",), "json": ("json",)}

Status = Literal["saved", "cached", "manual", "refused", "failed"]


class FetchError(Exception):
    """The source could not be read. The message never contains a URL with a key."""


class HostDown(FetchError):
    """No answer, or only server errors, after every retry."""


class FetchRefused(FetchError):
    """The site's rules say no; a person has to save the page."""


@dataclass(frozen=True)
class FetchResult:
    source_id: str
    status: Status
    detail: str = ""
    host_down: bool = False


class RawStoreError(ValueError):
    pass


@dataclass(frozen=True)
class RawFile:
    path: Path
    type: Literal["html", "pdf", "json"]
    saved_on: dt.date
    sha256: str


def meta_path(raw_dir: Path, source_id: str) -> Path:
    return raw_dir / f"{source_id}.meta.json"


def _raw_candidates(raw_dir: Path, source_id: str) -> list[tuple[Path, str]]:
    return [
        (path, kind)
        for kind, extensions in RAW_EXTENSIONS.items()
        for extension in extensions
        if (path := raw_dir / f"{source_id}{extension}").is_file()
    ]


def find_raw(raw_dir: Path, source_id: str) -> RawFile | None:
    """The saved file of a source, whether code or a person put it there."""
    found = _raw_candidates(raw_dir, source_id)
    if not found:
        return None
    if len(found) > 1:
        names = ", ".join(path.name for path, _ in found)
        raise RawStoreError(f"{source_id}: more than one saved file ({names}); keep one")
    path, kind = found[0]
    digest = sha256_file(path)
    saved_on = dt.datetime.fromtimestamp(path.stat().st_mtime, dt.UTC).date()
    meta_file = meta_path(raw_dir, source_id)
    if meta_file.is_file():
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        if meta.get("sha256") == digest:
            saved_on = dt.datetime.fromisoformat(meta["fetched_at"]).date()
    return RawFile(path=path, type=kind, saved_on=saved_on, sha256=digest)  # type: ignore[arg-type]


def tls_context() -> ssl.SSLContext:
    """Full verification against httpx's own root list plus the system store.

    Some government hosts send an incomplete chain; the system store can hold the missing
    intermediate certificate, and httpx's list holds roots the system store may lack.
    """
    context = httpx.create_ssl_context()
    context.load_default_certs()
    return context


@dataclass
class Robots:
    allowed: bool
    reason: str = ""
    delay_s: float = PAUSE_S
    parser: RobotFileParser | None = None


@dataclass
class Fetcher:
    client: httpx.Client
    raw_dir: Path
    allowlist: Allowlist
    bps_key: str | None = None
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC).replace(microsecond=0)
    _robots: dict[str, Robots] = field(default_factory=dict, init=False)

    @classmethod
    def create(cls, raw_dir: Path, allowlist: Allowlist, bps_key: str | None = None) -> Fetcher:
        client = httpx.Client(
            follow_redirects=True,
            timeout=TIMEOUT_S,
            headers={"User-Agent": USER_AGENT},
            verify=tls_context(),
        )
        return cls(client=client, raw_dir=raw_dir, allowlist=allowlist, bps_key=bps_key)

    # --- requests ---------------------------------------------------------------------------

    def _get(self, url: str) -> httpx.Response:
        """GET with retries on connection errors and 5xx. Error text leaves the URL out."""
        problem = ""
        for attempt in range(ATTEMPTS):
            if attempt:
                self.sleep(PAUSE_S * 2**attempt)
            try:
                response = self.client.get(url)
            except httpx.HTTPError as exc:
                problem = type(exc).__name__
                if "CERTIFICATE_VERIFY_FAILED" in str(exc):
                    raise FetchError("the site's certificate does not verify") from None
                continue
            if response.status_code < 500:
                return response
            problem = f"HTTP {response.status_code}"
        raise HostDown(f"{problem} after {ATTEMPTS} tries")

    def _site_rules(self, host: str) -> Robots:
        if host not in self._robots:
            self._robots[host] = self._read_robots(host)
            self.sleep(self._robots[host].delay_s)
        return self._robots[host]

    def _read_robots(self, host: str) -> Robots:
        # RFC 9309: a missing file (4xx) allows everything, an unreachable one allows nothing.
        # 401 and 403 are read as a refusal, which is stricter than the RFC.
        try:
            response = self._get(f"https://{host}/robots.txt")
        except FetchError as exc:
            return Robots(allowed=False, reason=f"robots.txt not readable ({exc})")
        if response.status_code in (401, 403):
            return Robots(
                allowed=False,
                reason=f"the site refuses automated readers (HTTP {response.status_code})",
            )
        if response.status_code >= 400 or "<html" in response.text[:1000].lower():
            return Robots(allowed=True)
        parser = RobotFileParser()
        parser.parse(response.text.splitlines())
        delay = parser.crawl_delay(AGENT_TOKEN)
        return Robots(allowed=True, delay_s=max(PAUSE_S, float(delay or 0)), parser=parser)

    def _check_rules(self, url: str) -> Robots:
        host = urlsplit(url).hostname or ""
        if not self.allowlist.allows_host(host):
            raise FetchRefused(f"{host} is not an official host")
        rules = self._site_rules(host)
        if not rules.allowed:
            raise FetchRefused(rules.reason)
        if rules.parser is not None:
            if not rules.parser.can_fetch(AGENT_TOKEN, url):
                raise FetchRefused("robots.txt disallows this page")
            if any(not rules.parser.can_fetch(agent, url) for agent in AI_CRAWLERS):
                raise FetchRefused("robots.txt asks AI crawlers to stay away")
        return rules

    # --- sources ----------------------------------------------------------------------------

    def _page(self, source: CorpusSource) -> tuple[bytes, str]:
        rules = self._check_rules(source.url)
        response = self._get(source.url)
        self.sleep(rules.delay_s)
        if response.status_code != 200:
            raise FetchError(f"HTTP {response.status_code}")
        final_host = response.url.host
        if not self.allowlist.allows_host(final_host):
            raise FetchRefused(f"redirects to {final_host}, which is not an official host")
        content_type = response.headers.get("content-type", "").lower()
        if not any(kind in content_type for kind in CONTENT_TYPES[source.type]):
            raise FetchError(f"expected {source.type}, got {content_type or 'no content type'}")
        if len(response.content) > MAX_BYTES:
            raise FetchError(f"larger than {MAX_BYTES // 1_000_000} MB")
        return response.content, str(response.url)

    def _bps(self, path: str, params: dict[str, Any] | None = None) -> Any:
        if not self.bps_key:
            raise FetchError("needs BPS_API_KEY in .env (register at webapi.bps.go.id/developer)")
        query = str(httpx.QueryParams(params or {}))
        url = BPS_API + path.replace("{key}", self.bps_key) + (f"?{query}" if query else "")
        response = self._get(url)
        self.sleep(PAUSE_S)
        try:
            payload = response.json()
        except ValueError:
            raise FetchError(f"BPS WebAPI: HTTP {response.status_code}, not JSON") from None
        if response.status_code != 200 or payload.get("status") != "OK":
            message = str(payload.get("message", "")).replace(self.bps_key, "***")
            raise FetchError(f"BPS WebAPI: HTTP {response.status_code} {message}".strip())
        return payload.get("data")

    def bps_releases(self, year: int, month: int, keyword: str | None = None) -> list[dict]:
        """Press releases of one month: `brs_id`, `title`, `rl_date`, `pdf`."""
        params: dict[str, Any] = {"year": year, "month": month}
        if keyword:
            params["keyword"] = keyword
        data = self._bps(BPS_LIST, params)
        rows = data[1] if isinstance(data, list) and len(data) > 1 else []
        return [row for row in rows if isinstance(row, dict)]

    def _bps_release(self, source: CorpusSource) -> tuple[bytes, str]:
        if not source.bps_id:
            raise FetchError("needs bps_id; find it with `indoground corpus bps-list`")
        data = self._bps(BPS_VIEW.replace("{id}", source.bps_id))
        if not isinstance(data, dict) or not data.get("abstract"):
            raise FetchError("BPS WebAPI: no such press release")
        return json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"), source.url

    def fetch(self, source: CorpusSource, force: bool = False) -> FetchResult:
        try:
            existing = find_raw(self.raw_dir, source.id)
        except RawStoreError as exc:
            return FetchResult(source.id, "failed", str(exc))
        if existing and (source.fetch == "manual" or not force):
            return FetchResult(source.id, "cached")
        if source.fetch == "manual":
            return FetchResult(source.id, "manual", source.note or "save this page by hand")
        read = self._bps_release if source.fetch == "bps_api" else self._page
        try:
            content, final_url = read(source)
        except FetchRefused as exc:
            return FetchResult(source.id, "refused", str(exc))
        except FetchError as exc:
            down = isinstance(exc, HostDown)
            return FetchResult(source.id, "failed", str(exc), host_down=down)
        self._save(source, content, final_url)
        return FetchResult(source.id, "saved", f"{len(content) / 1000:.0f} KB")

    def _save(self, source: CorpusSource, content: bytes, final_url: str) -> None:
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        path = self.raw_dir / f"{source.id}{RAW_EXTENSIONS[source.type][0]}"
        partial = path.with_suffix(path.suffix + ".part")
        partial.write_bytes(content)
        partial.replace(path)
        meta = {
            "source_id": source.id,
            "url": source.url,
            "final_url": final_url,
            "fetched_at": self.now().isoformat(),
            "sha256": sha256_file(path),
            "bytes": len(content),
        }
        meta_path(self.raw_dir, source.id).write_text(
            json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )

    def fetch_all(
        self,
        sources: Iterable[CorpusSource],
        force: bool = False,
        on_result: Callable[[FetchResult], None] = lambda result: None,
    ) -> list[FetchResult]:
        """One worker per host, so a host never gets two requests at once."""
        by_host: dict[str, list[CorpusSource]] = {}
        order = []
        for source in sources:
            order.append(source.id)
            host = "bps_api" if source.fetch == "bps_api" else urlsplit(source.url).hostname or ""
            by_host.setdefault(host, []).append(source)
        results: dict[str, FetchResult] = {}

        def run(group: list[CorpusSource]) -> None:
            down = 0
            for source in group:
                if down >= HOST_FAILURES and find_raw(self.raw_dir, source.id) is None:
                    result = FetchResult(source.id, "failed", "skipped, the site is down")
                else:
                    result = self.fetch(source, force)
                    down = down + 1 if result.host_down else 0
                results[source.id] = result
                on_result(result)

        with ThreadPoolExecutor(HOSTS_AT_ONCE) as pool:
            for future in [pool.submit(run, group) for group in by_host.values()]:
                future.result()
        return [results[source_id] for source_id in order]
