from datetime import datetime
import re

def clean(text):
    return (text.replace("\n", " ").strip())

def parse(entry):
    paper_id = entry.id.split("/abs/")[-1]              
    base_id = re.sub(r"v\d+$", "", paper_id)            
    version = re.search(r"v(\d+)$", paper_id)
    comment = getattr(entry, "arxiv_comment", None)
    abstract = clean(entry.summary)

    return {
        "id": paper_id,
        "base_id": base_id,
        "version": int(version.group(1)) if version else None,
        "arXiv_url": entry.id,
        "doi": getattr(entry, "arxiv_doi", getattr(entry, "doi", None)),
        "journal_ref": getattr(entry, "arxiv_journal_ref", None),
        "comment": comment,
        "title": clean(entry.title),
        "abstract": abstract,
        "authors": [a.name for a in entry.authors],
        "primary_category": getattr(entry, "arxiv_primary_category", {}).get("term"),
        "categories": [t["term"] for t in getattr(entry, "tags", [])],
        "published": entry.published,                   # first version date
        "updated": entry.updated,                       # latest version date
        "withdrawn_flag": any(
            "withdrawn" in (s or "").lower() for s in (abstract, comment)
        ),
        "pdf_url": entry.id.replace("/abs/", "/pdf/") + ".pdf",
        "source_url": entry.id.replace("/abs/", "/e-print/"),
    }
