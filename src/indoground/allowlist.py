"""Official source domains and publisher names from `configs/sources_allowlist.yaml`."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from indoground.paths import ALLOWLIST_FILE


def host_allowed(host: str, patterns: tuple[str, ...] | list[str]) -> bool:
    """`*.go.id` matches subdomains of go.id; `idx.co.id` matches itself and its subdomains."""
    host = host.lower().rstrip(".")
    for pattern in patterns:
        if pattern.startswith("*."):
            if host.endswith(pattern[1:]):
                return True
        elif host == pattern or host.endswith("." + pattern):
            return True
    return False


@dataclass(frozen=True)
class Allowlist:
    patterns: tuple[str, ...]
    # (canonical name, names that refer to it), in file order
    publishers: tuple[tuple[str, tuple[str, ...]], ...] = ()

    @classmethod
    def load(cls, path: Path | None = None) -> Allowlist:
        path = path or ALLOWLIST_FILE
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        patterns = [str(p).strip().lower() for p in data.get("patterns") or []]
        for domains in (data.get("company_ir") or {}).values():
            patterns.extend(str(d).strip().lower() for d in domains or [])
        publishers = tuple(
            (str(name), tuple(str(alias) for alias in aliases or [name]))
            for name, aliases in (data.get("publishers") or {}).items()
        )
        return cls(tuple(patterns), publishers)

    def publisher_map(self) -> dict[str, list[str]]:
        return {name: list(aliases) for name, aliases in self.publishers}

    def allows_host(self, host: str) -> bool:
        return host_allowed(host, self.patterns)

    def allows_url(self, url: str) -> bool:
        host = urlsplit(url).hostname
        return bool(host) and self.allows_host(host)
