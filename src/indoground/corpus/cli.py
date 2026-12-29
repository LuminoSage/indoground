"""`indoground corpus ...`: fetch, build and search the source corpus (SPEC 12)."""

from __future__ import annotations

import os
from collections import Counter
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from indoground.allowlist import Allowlist
from indoground.corpus.build import (
    CHUNKS_FILE,
    RAW,
    VECTORS_FILE,
    CorpusNotBuilt,
    build_chunks,
    read_chunks,
    write_corpus,
)
from indoground.corpus.chunk import ChunkSettings
from indoground.corpus.embed import EmbedError, OllamaEmbedder, VectorStore
from indoground.corpus.evaluate import MODE_NAMES, evaluate, render_markdown
from indoground.corpus.fetch import Fetcher, FetchError, FetchResult
from indoground.corpus.index import (
    CorpusIndex,
    RetrievalConfig,
    SearchMode,
    load_retrieval_config,
)
from indoground.corpus.sources import (
    CorpusConfig,
    config_problems,
    load_corpus_config,
)
from indoground.io import sha256_file
from indoground.itemstore import ItemStoreError
from indoground.paths import ALLOWLIST_FILE, CORPUS_DIR, CORPUS_FILE, ITEMS_DIR, RETRIEVAL_FILE
from indoground.runner import load_items
from indoground.schema import Item

corpus_app = typer.Typer(help="Fetch, build and search the source corpus.", no_args_is_help=True)

ConfigOption = Annotated[Path, typer.Option("--config", help="The source list.")]
CorpusDirOption = Annotated[
    Path, typer.Option("--corpus-dir", help="Folder for documents, passages and the index.")
]
RetrievalOption = Annotated[Path, typer.Option("--retrieval", help="The retrieval settings.")]
ItemsOption = Annotated[Path, typer.Option("--items", help="Items folder or one JSONL file.")]


def _fail(message: str) -> typer.Exit:
    typer.echo(f"error: {message}", err=True)
    return typer.Exit(code=1)


def _load(config: Path, items: list[Item] | None = None) -> tuple[CorpusConfig, Allowlist]:
    """The source list, refused as a whole when any source breaks a rule."""
    try:
        loaded = load_corpus_config(config)
        allowed = Allowlist.load(ALLOWLIST_FILE)
    except (OSError, ValidationError, ValueError) as exc:
        raise _fail(str(exc)) from exc
    problems = config_problems(loaded, allowed, items or [])
    if problems:
        raise _fail("; ".join(problems))
    return loaded, allowed


def _items(path: Path) -> list[Item]:
    try:
        return load_items(path)
    except (OSError, ItemStoreError, ValueError) as exc:
        raise _fail(str(exc)) from exc


def _retrieval(path: Path) -> RetrievalConfig:
    try:
        return load_retrieval_config(path)
    except (OSError, ValidationError, ValueError) as exc:
        raise _fail(str(exc)) from exc


def _index(corpus_dir: Path, settings: RetrievalConfig) -> CorpusIndex:
    try:
        vectors = VectorStore.load(corpus_dir / VECTORS_FILE)
        return CorpusIndex(read_chunks(corpus_dir), settings.fusion, vectors)
    except (CorpusNotBuilt, EmbedError, ValueError) as exc:
        raise _fail(str(exc)) from exc


def _fetcher(corpus_dir: Path, allowlist: Allowlist) -> Fetcher:
    return Fetcher.create(
        corpus_dir / RAW, allowlist, bps_key=os.environ.get("BPS_API_KEY", "").strip() or None
    )


@corpus_app.command("fetch")
def corpus_fetch(
    only: Annotated[
        list[str] | None, typer.Option("--only", help="Source id; repeat for several.")
    ] = None,
    force: Annotated[bool, typer.Option("--force", help="Fetch saved pages again.")] = False,
    config: ConfigOption = CORPUS_FILE,
    corpus_dir: CorpusDirOption = CORPUS_DIR,
) -> None:
    """Save every source that code may read; list the ones a person has to save."""
    loaded, allowlist = _load(config)
    sources = loaded.sources
    if only:
        unknown = sorted(set(only) - {source.id for source in sources})
        if unknown:
            raise _fail(f"no such source: {', '.join(unknown)}")
        sources = [source for source in sources if source.id in only]
    by_id = {source.id: source for source in sources}

    def show(result: FetchResult) -> None:
        if result.status in ("saved", "refused", "failed"):
            typer.echo(f"  {result.status:<8} {result.source_id}  {result.detail}")

    fetcher = _fetcher(corpus_dir, allowlist)
    try:
        results = fetcher.fetch_all(sources, force=force, on_result=show)
    finally:
        fetcher.client.close()
    counts = Counter(result.status for result in results)
    typer.echo(
        f"{len(results)} sources: {counts['saved']} saved, {counts['cached']} already here, "
        f"{counts['manual']} to save by hand, {counts['refused']} refused, "
        f"{counts['failed']} failed"
    )
    by_hand = [result for result in results if result.status in ("manual", "refused")]
    if by_hand:
        typer.echo(f"Save by hand as {corpus_dir / RAW}{os.sep}<id>.html or <id>.pdf:")
        for result in by_hand:
            typer.echo(f"  {result.source_id}  {by_id[result.source_id].url}")


@corpus_app.command("bps-list")
def corpus_bps_list(
    year: Annotated[int, typer.Option("--year", min=1990, max=2100)],
    month: Annotated[int, typer.Option("--month", min=1, max=12)],
    keyword: Annotated[str | None, typer.Option("--keyword")] = None,
    corpus_dir: CorpusDirOption = CORPUS_DIR,
) -> None:
    """List BPS press releases with the id that goes into `bps_id` in the source list."""
    fetcher = _fetcher(corpus_dir, Allowlist.load())
    try:
        releases = fetcher.bps_releases(year, month, keyword)
    except FetchError as exc:
        raise _fail(str(exc)) from exc
    finally:
        fetcher.client.close()
    for row in releases:
        typer.echo(f"{row.get('brs_id')}  {row.get('rl_date')}  {row.get('title')}")
    typer.echo(f"{len(releases)} releases (first page)")


@corpus_app.command("build")
def corpus_build(
    config: ConfigOption = CORPUS_FILE,
    retrieval: RetrievalOption = RETRIEVAL_FILE,
    corpus_dir: CorpusDirOption = CORPUS_DIR,
    items: ItemsOption = ITEMS_DIR,
) -> None:
    """Turn the saved documents into passages and record the snapshot."""
    loaded, _ = _load(config, _items(items))
    settings = _retrieval(retrieval)
    result = build_chunks(loaded, corpus_dir / RAW, ChunkSettings(**settings.passages.model_dump()))
    if not result.chunks:
        raise _fail("no documents saved yet; run `indoground corpus fetch`")
    write_corpus(corpus_dir, loaded, config, settings, result)
    typer.echo(
        f"Snapshot {loaded.snapshot}: {len(result.documents)} documents, "
        f"{len(result.chunks)} passages"
    )
    for source_id in result.thin:
        typer.echo(f"  short    {source_id}  {result.documents[source_id]['words']} words")
    for source_id, reason in result.failed.items():
        typer.echo(f"  failed   {source_id}  {reason}")
    if result.missing:
        typer.echo(f"  not saved yet ({len(result.missing)}): {', '.join(result.missing)}")


@corpus_app.command("embed")
def corpus_embed(
    questions: Annotated[
        bool, typer.Option("--questions/--no-questions", help="Embed the item questions too.")
    ] = True,
    retrieval: RetrievalOption = RETRIEVAL_FILE,
    corpus_dir: CorpusDirOption = CORPUS_DIR,
    items: ItemsOption = ITEMS_DIR,
) -> None:
    """Make the vectors for search by meaning. Needs Ollama with the pinned model."""
    settings = _retrieval(retrieval)
    try:
        texts = [chunk.search_text() for chunk in read_chunks(corpus_dir)]
        if questions:
            texts += [item.question for item in _items(items) if item.status == "ready"]
        embedder = OllamaEmbedder.create(settings.embedder)
        embedder.check_model()
        path = corpus_dir / VECTORS_FILE
        store = VectorStore.load(path) or VectorStore(embedder.model_id, {})
        made = store.fill(
            texts,
            embedder,
            settings.embedder.batch,
            on_batch=lambda done, total: typer.echo(f"  {done}/{total}"),
        )
        store.save(path)
    except (CorpusNotBuilt, EmbedError) as exc:
        raise _fail(str(exc)) from exc
    typer.echo(f"{made} new vectors, {len(store.vectors)} stored: {path}")


@corpus_app.command("check")
def corpus_check(
    sha256: Annotated[
        str | None, typer.Option("--sha256", help="The passages file must be exactly this one.")
    ] = None,
    retrieval: RetrievalOption = RETRIEVAL_FILE,
    corpus_dir: CorpusDirOption = CORPUS_DIR,
    items: ItemsOption = ITEMS_DIR,
) -> None:
    """Stop unless every passage and every question has a stored vector.

    A layer run without them would quietly search by keywords only.
    """
    settings = _retrieval(retrieval)
    try:
        chunks = read_chunks(corpus_dir)
        store = VectorStore.load(corpus_dir / VECTORS_FILE)
    except (CorpusNotBuilt, EmbedError) as exc:
        raise _fail(str(exc)) from exc
    found = sha256_file(corpus_dir / CHUNKS_FILE)
    if sha256 is not None and found != sha256:
        raise _fail(f"another version of the passages: sha256 {found}, not {sha256}")
    if store is None:
        raise _fail(f"no vectors: {corpus_dir / VECTORS_FILE}")
    wanted = OllamaEmbedder.create(settings.embedder).model_id
    if store.model_id != wanted:
        raise _fail(f"the vectors are from {store.model_id}, not {wanted}")
    questions = [item.question for item in _items(items) if item.status == "ready"]
    for name, texts in (("passages", [c.search_text() for c in chunks]), ("questions", questions)):
        missing = store.missing(texts)
        if missing:
            raise _fail(f"{len(missing)} of {len(texts)} {name} have no vector")
    typer.echo(f"{len(chunks)} passages and {len(questions)} questions, each with a vector")
    typer.echo(f"Embedder: {store.model_id}")
    typer.echo(f"Passages sha256: {found}")


@corpus_app.command("search")
def corpus_search(
    query: Annotated[str, typer.Argument(help="The question or search words.")],
    k: Annotated[int | None, typer.Option("--k", min=1, help="Passages to show.")] = None,
    keywords_only: Annotated[
        bool, typer.Option("--keywords-only", help="Skip search by meaning.")
    ] = False,
    retrieval: RetrievalOption = RETRIEVAL_FILE,
    corpus_dir: CorpusDirOption = CORPUS_DIR,
) -> None:
    """Show the best passages for a question."""
    settings = _retrieval(retrieval)
    index = _index(corpus_dir, settings)
    mode: SearchMode = "bm25"
    vector, why = None, "--keywords-only"
    if not keywords_only:
        vector, why = _query_vector(index, settings, query)
        mode = "hybrid" if vector is not None else "bm25"
    typer.echo(f"Search: {MODE_NAMES[mode]}" + (f", {why}" if mode == "bm25" else ""))
    hits = index.search(query, k=k or settings.top_k, mode=mode, vector=vector)
    for rank, hit in enumerate(hits, start=1):
        chunk = hit.chunk
        about = [chunk.publisher, str(chunk.published or "no date"), chunk.period or ""]
        typer.echo(f"{rank}. {chunk.title}")
        typer.echo(f"   {' | '.join(part for part in about if part)} | {chunk.chunk_id}")
        typer.echo(f"   {chunk.url}")
        typer.echo(f"   {' '.join(chunk.text.split())[:200]}...")
    if not hits:
        typer.echo("Nothing found.")


def _query_vector(index: CorpusIndex, settings: RetrievalConfig, query: str):
    """The question's vector, or the reason there is none."""
    if index.vectors is None or not index.has_dense:
        return None, "the passages have no vectors (`corpus embed`)"
    stored = index.vectors.get(query)
    if stored is not None:
        return stored, ""
    embedder = OllamaEmbedder.create(settings.embedder)
    try:
        embedder.check_model()
        return embedder.embed([query])[0], ""
    except EmbedError as exc:
        return None, str(exc)


@corpus_app.command("eval")
def corpus_eval(
    k: Annotated[int | None, typer.Option("--k", min=1)] = None,
    out: Annotated[
        Path | None, typer.Option("--out", help="Folder for report.md and report.json.")
    ] = None,
    config: ConfigOption = CORPUS_FILE,
    retrieval: RetrievalOption = RETRIEVAL_FILE,
    corpus_dir: CorpusDirOption = CORPUS_DIR,
    items: ItemsOption = ITEMS_DIR,
) -> None:
    """Measure recall@k on the items whose sources are in the corpus."""
    loaded, _ = _load(config)
    settings = _retrieval(retrieval)
    index = _index(corpus_dir, settings)
    report = evaluate(_items(items), index, loaded, k or settings.top_k, index.vectors)
    if not report.rows:
        raise _fail("no item has a source in the corpus")
    text = render_markdown(report)
    typer.echo(text)
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        (out / "report.md").write_text(text, encoding="utf-8", newline="\n")
        (out / "report.json").write_text(
            report.model_dump_json(indent=1) + "\n", encoding="utf-8", newline="\n"
        )
        typer.echo(f"Report: {out}")
