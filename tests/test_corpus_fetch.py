"""The source list and the fetcher (SPEC 12), against a fake website: never the network."""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from indoground.allowlist import Allowlist
from indoground.cli import app
from indoground.corpus.fetch import Fetcher, FetchError, RawStoreError, find_raw
from indoground.corpus.sources import (
    CorpusConfig,
    CorpusSource,
    config_problems,
    item_sources,
    load_corpus_config,
    normalize_url,
)
from indoground.paths import CORPUS_FILE, ITEMS_DIR
from indoground.runner import load_items

NOW = dt.datetime(2026, 12, 20, 3, tzinfo=dt.UTC)
KEY = "k3y-for-tests"
ALLOWED = Allowlist(("*.go.id", "contoh.co.id"))


def source(**changes) -> CorpusSource:
    data = {
        "id": "contoh",
        "title": "Contoh",
        "publisher": "Badan Contoh",
        "url": "https://contoh.go.id/berita/1",
        "type": "html",
        "license_note": "test",
        "added_by": "code",
    }
    return CorpusSource.model_validate(data | changes)


class FakeWeb:
    """Answers from a dict of URL -> response; anything else is a 404."""

    def __init__(self, pages: dict[str, object]) -> None:
        self.pages = pages
        self.seen: list[str] = []
        self.pauses: list[float] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.seen.append(url)
        page = self.pages.get(url)
        if isinstance(page, list):
            page = page.pop(0) if len(page) > 1 else page[0]
        if isinstance(page, Exception):
            raise page
        if isinstance(page, httpx.Response):
            return page
        if page is None:
            return httpx.Response(404, text="tidak ada")
        return httpx.Response(200, html=page)

    def fetcher(self, raw_dir: Path, key: str | None = None) -> Fetcher:
        client = httpx.Client(transport=httpx.MockTransport(self), follow_redirects=True)
        return Fetcher(
            client=client,
            raw_dir=raw_dir,
            allowlist=ALLOWED,
            bps_key=key,
            sleep=self.pauses.append,
            now=lambda: NOW,
        )


def robots(text: str) -> httpx.Response:
    return httpx.Response(200, text=text)


PAGE = "https://contoh.go.id/berita/1"
ROBOTS = "https://contoh.go.id/robots.txt"


# --- source list ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "Contoh Satu"},
        {"url": "http://contoh.go.id/1"},
        {"type": "json"},
        {"type": "json", "fetch": "bps_api", "reader": "bmkg_gempa"},
        {"period": "kuartal 3"},
        {"license_note": ""},
        {"typo": 1},
    ],
)
def test_source_rejects(changes: dict) -> None:
    with pytest.raises(ValidationError):
        source(**changes)


def test_config_rejects_repeats() -> None:
    twice = [source(), source(id="lain", url="https://www.contoh.go.id/berita/1/")]
    with pytest.raises(ValidationError, match="repeated url"):
        CorpusConfig(snapshot=NOW.date(), sources=twice)
    with pytest.raises(ValidationError, match="repeated id"):
        CorpusConfig(snapshot=NOW.date(), sources=[source(), source(url=PAGE + "2")])


def test_config_problems_names_unofficial_hosts_and_late_documents() -> None:
    config = CorpusConfig(
        snapshot=dt.date(2026, 12, 1),
        sources=[
            source(id="berita", url="https://berita.example.com/1"),
            source(id="palsu", url="https://contoh.go.id.example.com/1"),
            source(id="telat", published=dt.date(2026, 12, 2)),
        ],
    )
    problems = config_problems(config, ALLOWED)
    assert [p.split(":")[0] for p in problems] == ["berita", "palsu", "telat"]


def test_normalize_url() -> None:
    assert normalize_url("https://WWW.Contoh.go.id/a/b/?x=1#c") == "https://contoh.go.id/a/b?x=1"


def test_published_source_list_follows_the_rules_and_covers_every_official_item() -> None:
    config = load_corpus_config(CORPUS_FILE)
    items = load_items(ITEMS_DIR)
    assert config_problems(config, Allowlist.load(), items) == []
    for item in items:
        if item.status == "ready" and item.provenance.method == "official_source":
            wanted = {normalize_url(s.url) for s in item.provenance.sources}
            assert {normalize_url(s.url) for s in item_sources(item, config)} == wanted, item.id


# --- fetching pages -------------------------------------------------------------------------


def test_saves_the_page_with_its_metadata_then_uses_the_saved_copy(tmp_path: Path) -> None:
    web = FakeWeb({PAGE: "<p>Isi</p>"})
    fetcher = web.fetcher(tmp_path)
    assert fetcher.fetch(source()).status == "saved"
    raw = find_raw(tmp_path, "contoh")
    assert raw is not None and raw.type == "html" and raw.saved_on == NOW.date()
    assert raw.path.read_text(encoding="utf-8") == "<p>Isi</p>"
    meta = json.loads((tmp_path / "contoh.meta.json").read_text(encoding="utf-8"))
    assert meta["url"] == PAGE and meta["sha256"] == raw.sha256
    assert web.seen == [ROBOTS, PAGE]

    assert fetcher.fetch(source()).status == "cached"
    assert len(web.seen) == 2
    assert fetcher.fetch(source(), force=True).status == "saved"
    assert web.seen == [ROBOTS, PAGE, PAGE]  # robots.txt is read once per host


@pytest.mark.parametrize(
    ("rules", "expected"),
    [
        ("User-agent: *\nDisallow: /admin/", "saved"),
        ("User-agent: *\nDisallow: /berita/", "refused"),
        ("User-agent: GPTBot\nDisallow: /\n\nUser-agent: *\nDisallow:", "refused"),
        ("User-agent: CCBot\nUser-agent: Google-Extended\nDisallow: /", "refused"),
        ("User-agent: BadBot\nDisallow: /", "saved"),
        # Names a different tool; it must not match this reader.
        ("User-agent: Fetch\nDisallow: /\n\nUser-agent: *\nDisallow: /cari", "saved"),
    ],
)
def test_robots_rules(tmp_path: Path, rules: str, expected: str) -> None:
    web = FakeWeb({ROBOTS: robots(rules), PAGE: "<p>Isi</p>"})
    assert web.fetcher(tmp_path).fetch(source()).status == expected
    assert (PAGE in web.seen) == (expected == "saved")


@pytest.mark.parametrize("answer", [403, 401, 500, httpx.ConnectError("mati")])
def test_unreadable_robots_means_no(tmp_path: Path, answer: object) -> None:
    reply = answer if isinstance(answer, Exception) else httpx.Response(int(str(answer)))
    web = FakeWeb({ROBOTS: reply, PAGE: "<p>Isi</p>"})
    assert web.fetcher(tmp_path).fetch(source()).status == "refused"
    assert PAGE not in web.seen


def test_crawl_delay_is_kept_and_never_below_the_default(tmp_path: Path) -> None:
    slow = FakeWeb({ROBOTS: robots("User-agent: *\nCrawl-delay: 10"), PAGE: "<p>Isi</p>"})
    slow.fetcher(tmp_path / "a").fetch(source())
    assert slow.pauses == [10.0, 10.0]
    fast = FakeWeb({ROBOTS: robots("User-agent: *\nCrawl-delay: 0"), PAGE: "<p>Isi</p>"})
    fast.fetcher(tmp_path / "b").fetch(source())
    assert fast.pauses == [2.0, 2.0]


def test_never_leaves_official_hosts(tmp_path: Path) -> None:
    web = FakeWeb(
        {
            PAGE: httpx.Response(302, headers={"location": "https://iklan.example.com/"}),
            "https://iklan.example.com/": "<p>Iklan</p>",
        }
    )
    fetcher = web.fetcher(tmp_path)
    result = fetcher.fetch(source())
    assert result.status == "refused" and "iklan.example.com" in result.detail
    outside = fetcher.fetch(source(id="luar", url="https://luar.example.com/1"))
    assert outside.status == "refused"
    assert "https://luar.example.com/1" not in web.seen
    assert list(tmp_path.glob("*")) == []


def test_retries_server_errors_then_gives_up(tmp_path: Path) -> None:
    web = FakeWeb({PAGE: [httpx.Response(500), httpx.Response(200, html="<p>Isi</p>")]})
    assert web.fetcher(tmp_path / "a").fetch(source()).status == "saved"
    down = FakeWeb({PAGE: httpx.Response(500)})
    result = down.fetcher(tmp_path / "b").fetch(source())
    assert (result.status, result.detail) == ("failed", "HTTP 500 after 3 tries")
    assert down.seen.count(PAGE) == 3


def test_a_site_that_is_down_is_left_alone_after_two_pages(tmp_path: Path) -> None:
    urls = [f"https://mati.go.id/{n}" for n in range(5)]
    web = FakeWeb(dict.fromkeys(urls, httpx.Response(500)))
    (tmp_path / "s-4.html").write_text("<p>Isi</p>", encoding="utf-8")
    sources = [source(id=f"s-{n}", url=url) for n, url in enumerate(urls)]
    results = web.fetcher(tmp_path).fetch_all(sources)
    assert [r.status for r in results] == ["failed"] * 4 + ["cached"]
    assert "site is down" in results[3].detail
    assert {url for url in web.seen if "robots" not in url} == set(urls[:2])


def test_bad_certificate_is_a_failure_not_a_retry(tmp_path: Path) -> None:
    web = FakeWeb({PAGE: httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] self-signed")})
    result = web.fetcher(tmp_path).fetch(source())
    assert result.status == "failed" and "certificate" in result.detail
    assert web.seen.count(PAGE) == 1


def test_missing_page_and_wrong_type_are_not_saved(tmp_path: Path) -> None:
    web = FakeWeb({"https://contoh.go.id/laporan.pdf": "<p>Halaman login</p>"})
    fetcher = web.fetcher(tmp_path)
    assert fetcher.fetch(source()).detail == "HTTP 404"
    pdf = fetcher.fetch(source(id="pdf", url="https://contoh.go.id/laporan.pdf", type="pdf"))
    assert pdf.status == "failed" and "expected pdf" in pdf.detail
    assert list(tmp_path.glob("*")) == []


def test_manual_source_is_never_requested_or_replaced(tmp_path: Path) -> None:
    web = FakeWeb({})
    fetcher = web.fetcher(tmp_path)
    by_hand = source(fetch="manual", note="simpan sendiri")
    assert fetcher.fetch(by_hand).status == "manual"
    (tmp_path / "contoh.pdf").write_bytes(b"%PDF-")
    assert fetcher.fetch(by_hand, force=True).status == "cached"
    assert web.seen == []


def test_two_saved_files_for_one_source_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "contoh.pdf").write_bytes(b"%PDF-")
    (tmp_path / "contoh.html").write_text("<p>Isi</p>", encoding="utf-8")
    with pytest.raises(RawStoreError, match="keep one"):
        find_raw(tmp_path, "contoh")
    assert FakeWeb({}).fetcher(tmp_path).fetch(source()).status == "failed"


def test_date_of_a_hand_saved_file_is_the_file_date(tmp_path: Path) -> None:
    path = tmp_path / "contoh.html"
    path.write_text("<p>Isi</p>", encoding="utf-8")
    stamp = dt.datetime(2026, 11, 5, 12, tzinfo=dt.UTC).timestamp()
    os.utime(path, (stamp, stamp))
    raw = find_raw(tmp_path, "contoh")
    assert raw is not None and raw.saved_on == dt.date(2026, 11, 5)


def test_fetch_all_keeps_the_order_and_reports_each(tmp_path: Path) -> None:
    urls = [f"https://{host}.go.id/{n}" for n in range(3) for host in ("a", "b", "c")]
    web = FakeWeb(dict.fromkeys(urls, "<p>Isi</p>"))
    sources = [source(id=f"s-{n}", url=url) for n, url in enumerate(urls)]
    seen: list[str] = []
    results = web.fetcher(tmp_path).fetch_all(sources, on_result=lambda r: seen.append(r.source_id))
    assert [r.source_id for r in results] == [s.id for s in sources]
    assert {r.status for r in results} == {"saved"} and sorted(seen) == [s.id for s in sources]


# --- BPS WebAPI -----------------------------------------------------------------------------


def bps_source(**changes) -> CorpusSource:
    base = {
        "id": "bps",
        "type": "json",
        "fetch": "bps_api",
        "reader": "bps_pressrelease",
        "bps_id": "brs-1",
    }
    return source(**(base | changes))


VIEW = (
    "https://webapi.bps.go.id/v1/api/view/domain/0000/model/pressrelease/lang/ind/id/brs-1"
    f"/key/{KEY}"
)
LIST = f"https://webapi.bps.go.id/v1/api/list/model/pressrelease/domain/0000/key/{KEY}"


def test_bps_release_is_saved_without_the_key(tmp_path: Path) -> None:
    release = {"brs_id": "brs-1", "title": "Judul", "abstract": "<p>Isi</p>"}
    web = FakeWeb({VIEW: httpx.Response(200, json={"status": "OK", "data": release})})
    assert web.fetcher(tmp_path, KEY).fetch(bps_source()).status == "saved"
    assert json.loads((tmp_path / "bps.json").read_text(encoding="utf-8")) == release
    assert all(KEY not in path.read_text(encoding="utf-8") for path in tmp_path.iterdir())


def test_bps_errors_never_show_the_key(tmp_path: Path) -> None:
    answers = [
        httpx.Response(400, json={"status": "Error", "message": f"bad key {KEY}"}),
        httpx.Response(500),
        httpx.ConnectError(f"cannot reach {VIEW}"),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"status": "OK", "data": ""}),
    ]
    for answer in answers:
        result = FakeWeb({VIEW: answer}).fetcher(tmp_path, KEY).fetch(bps_source())
        assert result.status == "failed" and KEY not in result.detail
    no_key = FakeWeb({}).fetcher(tmp_path).fetch(bps_source())
    assert "BPS_API_KEY" in no_key.detail
    assert "bps-list" in FakeWeb({}).fetcher(tmp_path, KEY).fetch(bps_source(bps_id=None)).detail


def test_bps_list(tmp_path: Path) -> None:
    rows = [{"brs_id": "brs-1", "title": "Judul", "rl_date": "2024-02-05"}]
    body = {"status": "OK", "data": [{"page": 1}, rows]}
    web = FakeWeb({f"{LIST}?year=2024&month=2": httpx.Response(200, json=body)})
    assert web.fetcher(tmp_path, KEY).bps_releases(2024, 2) == rows
    with pytest.raises(FetchError, match="BPS_API_KEY"):
        web.fetcher(tmp_path).bps_releases(2024, 2)


# --- command line ---------------------------------------------------------------------------

CONFIG = """
snapshot: 2026-12-29
sources:
  - id: hukum
    title: Hukum
    publisher: Badan Contoh
    url: https://contoh.go.id/hukum
    type: html
    fetch: manual
    license_note: test
    added_by: code
"""


def test_cli_lists_what_a_person_has_to_save(tmp_path: Path) -> None:
    config = tmp_path / "corpus.yaml"
    config.write_text(CONFIG, encoding="utf-8")
    args = ["corpus", "fetch", "--config", str(config), "--corpus-dir", str(tmp_path / "c")]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    assert "1 to save by hand" in result.output and "https://contoh.go.id/hukum" in result.output
    assert CliRunner().invoke(app, [*args, "--only", "tidak-ada"]).exit_code == 1


def test_cli_refuses_a_list_with_an_unofficial_host(tmp_path: Path) -> None:
    config = tmp_path / "corpus.yaml"
    config.write_text(CONFIG.replace("contoh.go.id", "contoh.example.com"), encoding="utf-8")
    result = CliRunner().invoke(app, ["corpus", "fetch", "--config", str(config)])
    assert result.exit_code == 1 and "not an official host" in result.output
