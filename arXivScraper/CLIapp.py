import argparse
import asyncio
import logging

from ingestion_pipeline.connecting_pipelines import run_async

def build_parser():
    parser = argparse.ArgumentParser(description="arXiv paper scraper")

    parser.add_argument("--query", type=str, required=True,
                        help='Exact phrase, e.g. "stem cell"')
    parser.add_argument("--topic", type=str, required=True,
                        help="Name of the index to write (keeps runs separate)")
    parser.add_argument("--categories", nargs="+",
                        default=["q-bio.BM", "q-bio.CB", "q-bio.GN", "q-bio.MN", "q-bio.NC",
                                 "q-bio.OT", "q-bio.PE", "q-bio.QM", "q-bio.SC", "q-bio.TO"],
                        help="arXiv categories to restrict to (primary or cross-list)")
    parser.add_argument("--pages", type=int, required=True)
    parser.add_argument("--page_size", type=int, required=True)
    parser.add_argument("--delay", type=float, default=3.0,
                        help="Seconds between API requests")
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--keep_source", action="store_true",
                        help="Keep extracted LaTeX files")
    parser.add_argument("--log_level", default="INFO",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    parser.add_argument("--metadata_only", action="store_true",
                    help="Skip source download; record metadata only")
    return parser

async def main(args):
    await run_async(
        query = args.query,
        topic = args.topic,
        categories=args.categories,
        pages=args.pages,
        page_size=args.page_size,
        delay=args.delay,
        workers=args.workers,
        keep_source=args.keep_source,
        metadata_only=args.metadata_only,
    )

if __name__ == "__main__":
    args = build_parser().parse_args()

    logging.basicConfig(level=args.log_level,
                        format="[%(levelname)s] %(asctime)s - %(message)s")
    asyncio.run(main(args))
