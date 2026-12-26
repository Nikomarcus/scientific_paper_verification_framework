import asyncio
import os
import re

import aiohttp
from rich.console import Console
from rich.progress import Progress

from ingestion_pipeline.async_client import fetch_page
from ingestion_pipeline.parser import parse

from storage.source_storage import download_source, extract_source
from storage.index_storage import load_index, update_index

from document_processing.latex_processing.latex_pipeline import find_main_tex, resolve_inputs

from utils.paths import latex_dir, pdf_dir

from utils.ids import extract_ids
from utils.rate_limiter import RateLimiter
from logger import get_logger
import shutil

logger = get_logger()
console = Console()

sem = asyncio.Semaphore(50)
rate_limiter = RateLimiter(rate=5, per=1)

async def process(entry, session, topic, index, query, rank, limiter,
                  metadata_only=True, keep_source=False):
    try:
        paper = parse(entry)
        pid = paper["base_id"]
        file_id = pid.replace("/", "_")
        already_indexed = pid in index

        # always record metadata and this query hit, even if no source exists
        update_index(paper, topic, query=query, rank=rank, score=None)

        if metadata_only or already_indexed:
            return

        logger.info(f"Processing {pid}")

        archive = await download_source(
            session=session, url=paper["source_url"],
            pid=file_id, topic=topic, limiter=limiter
        )
        if not archive:
            logger.warning(f"{pid}: no source downloaded")
            return

        extracted_path = extract_source(archive, file_id, topic)
        if not os.path.exists(extracted_path):
            logger.warning(f"{pid}: extraction failed")
            return

        main_tex = find_main_tex(extracted_path)
        if main_tex:
            logger.info(f"{pid}: using LaTeX")
            latex_source = resolve_inputs(main_tex)
            os.makedirs(latex_dir(topic), exist_ok=True)
            with open(os.path.join(latex_dir(topic), f"{file_id}.tex"),
                      "w", encoding="utf-8") as f:
                f.write(latex_source)

        if archive.endswith(".pdf") and os.path.exists(archive):
            os.makedirs(pdf_dir(topic), exist_ok=True)
            shutil.copy2(archive, os.path.join(pdf_dir(topic), f"{file_id}.pdf"))

        if not keep_source:
            if os.path.exists(archive):
                os.remove(archive)
            if os.path.exists(extracted_path):
                shutil.rmtree(extracted_path)

    except Exception:
        logger.exception(f"Failed {entry.id}")


async def run_async(query, topic, categories, pages, page_size,
                    delay=3.0, workers=5, keep_source=False,
                    metadata_only=True):

    limiter = RateLimiter(rate=1, per=delay)    # one request per `delay` seconds
    index = load_index(topic)
    ranked = []                                 # (rank, entry), arXiv relevance order

    async with aiohttp.ClientSession() as session:

        # 1. fetch pages one at a time
        for i in range(pages):
            start = i * page_size
            feed = await fetch_page(session, query, start, page_size,
                                    limiter, categories=categories)
            if not feed.entries:
                break
            for pos, entry in enumerate(feed.entries):
                ranked.append((start + pos, entry))

        # 2. deduplicate on base id, keeping the best-ranked occurrence
        seen, unique = set(), []
        for rank, entry in ranked:
            base = re.sub(r"v\d+$", "", entry.id.split("/abs/")[-1])
            if base in seen:
                continue
            seen.add(base)
            unique.append((rank, entry))

        console.print(f"[green]Found {len(unique)} papers[/green]")

        # 3. process with bounded concurrency
        sem = asyncio.Semaphore(workers)

        async def bounded(rank, entry):
            async with sem:
                await process(entry, session, topic, index, query, rank,
                              limiter, metadata_only, keep_source)

        with Progress() as progress:
            task = progress.add_task("Processing", total=len(unique))
            for job in asyncio.as_completed([bounded(r, e) for r, e in unique]):
                await job
                progress.update(task, advance=1)
