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
    CONTROL_PAGE,
    UrlChecker,
    UrlStatusCache,
    check_urls,
    is_not_found_page,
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
        (202, False, "unverified"),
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
        return httpx.Response(200 if request.url.path == "/new" else 404)

    checker, _ = _checker(handler)
    status = checker.check("https://bps.go.id/old")
    assert (status.verdict, status.status, status.final_url) == ("ok", 200, "https://bps.go.id/new")


def _bi(request: httpx.Request) -> httpx.Response:
    """Sends missing pages to its own "not found" page, which answers 200."""
    known = {"/", "/id/e404.aspx", "/id/sp_260324.aspx"}
    if request.url.path in known:
        return httpx.Response(200)
    return httpx.Response(302, headers={"Location": "https://www.bi.go.id/id/e404.aspx"})


def test_redirect_to_the_sites_not_found_page_is_fabricated() -> None:
    checker, seen = _checker(_bi)
    invented = checker.check("https://www.bi.go.id/id/detail.aspx?id=1000000000000000")
    assert (invented.verdict, invented.status) == ("fabricated", 200)
    assert checker.check("https://www.bi.go.id/id/sp_260324.aspx").verdict == "ok"
    assert checker.check("https://www.bi.go.id/id/sp_260324.aspx?x=1").verdict == "ok"
    controls = [url for _, url in seen if CONTROL_PAGE in url]
    assert controls == [f"https://www.bi.go.id/id/{CONTROL_PAGE}"], "asked once per site"


@pytest.mark.parametrize(
    ("final_url", "expected"),
    [
        ("https://a.go.id/id/e404.aspx", True),
        ("https://a.go.id/404", True),
        ("https://a.go.id/error-404.html", True),
        ("https://a.go.id/page-not-found", True),
        ("https://a.go.id/halaman-tidak-ditemukan/", True),
        ("https://a.go.id/berita/404-rumah-rusak", False),
        ("https://a.go.id/berita/4404", False),
        ("https://a.go.id/new", False),
        (None, False),
    ],
)
def test_not_found_pages(final_url: str | None, expected: bool) -> None:
    assert is_not_found_page("https://a.go.id/x", final_url) is expected
    assert not is_not_found_page(final_url or "", final_url), "no redirect: the status decides"


def test_a_site_that_says_ok_to_everything_settles_nothing() -> None:
    checker, seen = _checker(lambda r: httpx.Response(200))
    deep = checker.check("https://www.kemenkeu.go.id/publikasi/apbn-2024/")
    assert deep.verdict == "unverified" and "cannot exist" in (deep.error or "")
    assert checker.check("https://www.kemenkeu.go.id/lain").verdict == "unverified"
    home = checker.check("https://www.kemenkeu.go.id/")
    assert home.verdict == "ok"
    assert sum(CONTROL_PAGE in url for _, url in seen) == 1


def test_head_rejected_falls_back_to_get() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if CONTROL_PAGE in request.url.path:
            return httpx.Response(404)
        return httpx.Response(405 if request.method == "HEAD" else 200)

    checker, seen = _checker(handler)
    assert checker.check("https://bmkg.go.id/a").verdict == "ok"
    assert [method for method, url in seen if url.endswith("/a")] == ["HEAD", "GET"]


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
    checker, seen = _checker(lambda r: httpx.Response(200 if len(r.url.path) < 3 else 404))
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
