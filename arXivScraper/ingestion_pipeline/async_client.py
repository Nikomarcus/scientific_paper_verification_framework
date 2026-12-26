import asyncio
import aiohttp
import feedparser
from urllib.parse import quote

from storage.cache import get, set
from logger import get_logger

logger = get_logger()

BASE = "https://export.arxiv.org/api/query" 

DEFAULT_CATS = ["q-bio.BM", "q-bio.CB", "q-bio.GN", "q-bio.MN", "q-bio.NC",
                "q-bio.OT", "q-bio.PE", "q-bio.QM", "q-bio.SC", "q-bio.TO"]

HEADERS = {
    "User-Agent": "PaperIngestionBot/1.0 (contact: your_email; research script)"
}

def build_query(phrase, categories):
    cats = " OR ".join(f"cat:{c}" for c in categories)
    return f'all:"{phrase}" AND ({cats})'

async def fetch_page(session, phrase, start, max_results, limiter,
                     categories=DEFAULT_CATS, max_retries=3):
    q = quote(build_query(phrase, categories))
    url = (f"{BASE}?search_query={q}"
           f"&start={start}&max_results={max_results}"
           f"&sortBy=relevance&sortOrder=descending")

    cached = get(url)
    if cached:
        logger.info(f"Cache hit: start={start}")
        return feedparser.parse(cached)

    for attempt in range(1, max_retries + 1):
        await limiter.acquire()
        async with session.get(url, headers=HEADERS,
                               timeout=aiohttp.ClientTimeout(total=60)) as response:
            logger.info(f"status={response.status} start={start} attempt={attempt}")

            if response.status == 200:
                text = await response.text()
                set(url, text)                  # cache only successful pages
                feed = feedparser.parse(text)
                if start == 0:
                    logger.info("Total results reported: "
                                f"{feed.feed.get('opensearch_totalresults')}")
                return feed

            if response.status == 429:
                wait = float(response.headers.get("Retry-After", 30))
                logger.warning(f"429 rate limit; waiting {wait}s")
                await asyncio.sleep(wait)
                continue

            logger.error(f"Unexpected status {response.status} for start={start}")
            await asyncio.sleep(5 * attempt)

    raise RuntimeError(f"Failed to fetch page start={start} after {max_retries} attempts")