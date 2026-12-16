"""Official source domains from `configs/sources_allowlist.yaml`."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from indoground.paths import ALLOWLIST_FILE


@dataclass(frozen=True)
class Allowlist:
    patterns: tuple[str, ...]

    @classmethod
    def load(cls, path: Path | None = None) -> Allowlist:
        path = path or ALLOWLIST_FILE
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        patterns = [str(p).strip().lower() for p in data.get("patterns") or []]
        for domains in (data.get("company_ir") or {}).values():
            patterns.extend(str(d).strip().lower() for d in domains or [])
        return cls(tuple(patterns))

    def allows_host(self, host: str) -> bool:
        """`*.go.id` matches subdomains of go.id; `idx.co.id` matches itself and its subdomains."""
        host = host.lower().rstrip(".")
        for pattern in self.patterns:
            if pattern.startswith("*."):
                if host.endswith(pattern[1:]):
                    return True
            elif host == pattern or host.endswith("." + pattern):
                return True
        return False

    def allows_url(self, url: str) -> bool:
        host = urlsplit(url).hostname
        return bool(host) and self.allows_host(host)
