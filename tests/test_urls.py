"""URL checking (SPEC 8) against a fake HTTP transport and a fake DNS: never the network."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import httpx
import pytest

from indoground.paths import URL_DECISIONS_FILE
from indoground.runstore import GENERATIONS_FILE, append_generation
from indoground.schema import Generation
from indoground.urls import (
    UrlChecker,
    UrlStatusCache,
    check_urls,
    load_decisions,
    run_urls,
    settle,
    verdict_for,
)

NOW = dt.datetime(2026, 12, 17, tzinfo=dt.UTC)


@pytest.mark.parametrize(
    ("status", "dns_missing", "expected"),
    [
        (200, False, "ok"),
        (301, False, "ok"),
        (404, False, "fabricated"),
        (410, False, "fabricated"),
        (403, False, "unverified"),
        (429, False, "unverified"),
        (503, False, "unverified"),
        (None, False, "unverified"),
        (None, True, "fabricated"),
    ],
)
def test_verdict_for(status: int | None, dns_missing: bool, expected: str) -> None:
    assert verdict_for(status, dns_missing) == expected


def _checker(handler, missing_hosts: frozenset[str] = frozenset()) -> tuple[UrlChecker, list]:
    seen: list[tuple[str, str]] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url)))
        return handler(request)

    client = httpx.Client(transport=httpx.MockTransport(record), follow_redirects=True)
    checker = UrlChecker(
        client=client,
        dns_missing=lambda host: host in missing_hosts,
        sleep=lambda s: None,
        now=lambda: NOW,
    )
    return checker, seen


def test_ok_after_redirect() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/old":
            return httpx.Response(301, headers={"Location": "https://bps.go.id/new"})
        return httpx.Response(200)

    checker, _ = _checker(handler)
    status = checker.check("https://bps.go.id/old")
    assert (status.verdict, status.status, status.final_url) == ("ok", 200, "https://bps.go.id/new")


def test_head_rejected_falls_back_to_get() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(405 if request.method == "HEAD" else 200)

    checker, seen = _checker(handler)
    assert checker.check("https://bmkg.go.id/a").verdict == "ok"
    assert [method for method, _ in seen] == ["HEAD", "GET"]


def test_not_found_is_fabricated_and_forbidden_is_unverified() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404 if "missing" in request.url.path else 403)

    checker, _ = _checker(handler)
    assert checker.check("https://bps.go.id/missing").verdict == "fabricated"
    assert checker.check("https://bps.go.id/blocked").verdict == "unverified"


def test_unknown_domain_is_fabricated_without_a_request() -> None:
    checker, seen = _checker(lambda r: httpx.Response(200), frozenset({"nope.go.id"}))
    status = checker.check("https://nope.go.id/x")
    assert status.verdict == "fabricated" and "does not exist" in (status.error or "")
    assert seen == []


def test_timeout_is_unverified() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out", request=request)

    status = _checker(handler)[0].check("https://bps.go.id/slow")
    assert status.verdict == "unverified" and "ConnectTimeout" in (status.error or "")


def test_cache_round_trip_and_skip(tmp_path: Path) -> None:
    cache = UrlStatusCache(tmp_path / "url_status.jsonl")
    checker, seen = _checker(lambda r: httpx.Response(200))
    first = check_urls(["https://bps.go.id/a", "https://bps.go.id/b"], cache, checker)
    assert len(first.checked) == 2 and first.cached == 0
    reloaded = UrlStatusCache(tmp_path / "url_status.jsonl")
    assert reloaded.verdicts() == {"https://bps.go.id/a": "ok", "https://bps.go.id/b": "ok"}
    second = check_urls(["https://bps.go.id/a"], reloaded, checker)
    assert (len(second.checked), second.cached) == (0, 1)
    forced = check_urls(["https://bps.go.id/a"], reloaded, checker, force=True)
    assert len(forced.checked) == 1


def test_run_urls_collects_each_url_once(tmp_path: Path) -> None:
    for item_id, text in [
        ("sumber-0001", "Sumber: https://bps.go.id/a dan bps.go.id"),
        ("sumber-0002", "Lihat https://bps.go.id/a."),
        ("waktu-0001", None),
    ]:
        append_generation(
            tmp_path / GENERATIONS_FILE,
            Generation(
                run_id="r",
                system_id="s",
                mode="closed",
                item_id=item_id,
                prompt_hash="h",
                messages=[],
                output_text=text,
                created_at=NOW,
            ),
        )
    assert run_urls(tmp_path) == ["https://bps.go.id/a", "https://bps.go.id"]


def _decisions(tmp_path: Path, *entries: tuple[str, str]) -> Path:
    path = tmp_path / "url_decisions.yaml"
    lines = ["decisions:"]
    for url, verdict in entries:
        lines += [
            f'  - url: "{url}"',
            f"    verdict: {verdict}",
            "    checked: 2026-12-28",
            "    reason: Seen in a browser.",
        ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_decisions_settle_only_unverified_links(tmp_path: Path) -> None:
    decisions = load_decisions(
        _decisions(
            tmp_path,
            ("https://a.go.id/", "ok"),
            ("https://b.go.id/", "fabricated"),
            ("https://c.go.id/", "ok"),
            ("https://d.go.id/", "fabricated"),
            ("https://never-cited.go.id/", "ok"),
        )
    )
    verdicts = {
        "https://a.go.id/": "unverified",
        "https://b.go.id/": "unverified",
        "https://c.go.id/": "fabricated",  # the checker found a 404: it stands
        "https://d.go.id/": "ok",  # the checker opened it: it stands
        "https://a.go.id/other": "unverified",  # another page of a settled site
    }
    assert settle(verdicts, decisions) == verdicts | {  # type: ignore[arg-type]
        "https://a.go.id/": "ok",
        "https://b.go.id/": "fabricated",
    }


def test_decisions_reject_duplicates_and_unknown_verdicts(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="listed twice"):
        load_decisions(_decisions(tmp_path, ("https://a.go.id/", "ok"), ("https://a.go.id/", "ok")))
    with pytest.raises(ValueError, match="verdict"):
        load_decisions(_decisions(tmp_path, ("https://a.go.id/", "unverified")))


def test_published_decisions_load() -> None:
    decisions = load_decisions(URL_DECISIONS_FILE)
    assert decisions
    assert all(d.url.startswith("https://") and d.reason for d in decisions.values())
