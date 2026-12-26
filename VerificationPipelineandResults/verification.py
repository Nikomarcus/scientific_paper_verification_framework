"""
Retraction metadata verification for arXiv-linked scientific papers.

Stages
------
1. Discover OpenAlex works marked retracted, verify Crossref update relations,
   and locate corresponding arXiv records.
2. Audit each arXiv record using its own DOI, alongside an audit using
   the published-paper DOI.

"""

from __future__ import annotations
import csv
import difflib
import json
import logging
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

# ============================== SETTINGS ==============================
CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "YOUR_EMAIL@example.com")
OPENALEX_API_KEY = os.environ.get("OPENALEX_API_KEY", "")
SEARCH_TERM = "COVID-19"            # Change based on papers to audit. 
YEAR_RANGE = "2020-2026"
MAX_CANDIDATES = 20                 # Used only when RUN_BUILD_SEEDS=True.
TITLE_MATCH_THRESHOLD = 0.93
ARXIV_TITLE_RESULTS = 10
AUTHOR_OVERLAP_THRESHOLD = 0.50
ALLOW_TITLE_ONLY_MATCH_AT = 0.985   # Very strict fallback when author metadata is absent.
MAX_YEAR_DIFFERENCE = 3             # ArXiv preprint and journal publication may differ.

OUT_DIR = Path("./")

CORPUS_JSON = Path('index.json')
RUN_BUILD_SEEDS = False          # Optional OpenAlex seed-discovery experiment.
RUN_AUDIT = False                # Optional audit of seeds.json from Stage 1.
RUN_CORPUS_AUDIT = True          # Audit DOI metadata across full arXiv corpus.
CORPUS_REQUEST_DELAY = 1.0      # Pause between Crossref requests to reduce server load.

# Network behaviour (respect API calling protocols)
ARXIV_DELAY = 3.0
HTTP_TIMEOUT = 40
HTTP_RETRIES = 3
HTTP_PAUSE = 3.0

# ======================================================================
ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"
USER_AGENT = f"RetractedPaperTest/1.0 (mailto:{CONTACT_EMAIL})"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("seeded-test")

# ----------------------------------------------------------------------
# Helper Functions for publication information.
# ----------------------------------------------------------------------
def http_get(url, retries = HTTP_RETRIES,pause = HTTP_PAUSE):   #GET a URL with retries and visible diagnostics.
    for attempt in range(1, retries + 1):
        request = urllib.request.Request(
            url,headers={"User-Agent": USER_AGENT,
"Accept": "application/json, application/atom+xml, application/xml",},)
        try:
            with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
                return response.status, response.read().decode(
                    "utf-8", errors="replace"
                )
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return 404, ""
            retryable = exc.code in (408, 429, 500, 502, 503, 504)
            log.warning("HTTP %s for %s (attempt %s/%s)",
                        exc.code, url, attempt, retries)
            if not retryable or attempt == retries:
                return exc.code, ""
            retry_after = exc.headers.get("Retry-After")
            try:
                wait = float(retry_after) if retry_after else pause * attempt * 2
            except (TypeError, ValueError):
                wait = pause * attempt * 2
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            log.warning("Network error for %s (attempt %s/%s): %s",url, attempt, retries, exc)
            if attempt == retries:
                return 0, ""
            time.sleep(pause * attempt)
        except Exception:
            log.exception("Unexpected error while requesting %s", url)
            if attempt == retries:
                return 0, ""
            time.sleep(pause * attempt)
    return 0, ""

def norm_title(title):
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()

def title_similarity(first, second):
    return difflib.SequenceMatcher(None, norm_title(first), norm_title(second)).ratio()

def clean_doi(raw):  #Extract and normalize a DOI from a DOI, doi: value, or DOI URL.
    if not raw:
        return ""
    value = urllib.parse.unquote(str(raw)).strip()
    value = re.sub(r"^(https?://)?(dx\.)?doi\.org/", "", value, flags=re.IGNORECASE)
    value = re.sub(r"^doi:\s*", "", value, flags=re.IGNORECASE)
    match = re.search(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+",value,flags=re.IGNORECASE,)
    return match.group(0).rstrip(".,;:)").lower() if match else ""

def normalize_arxiv_id(arxiv_id):   #Remove an arXiv version suffix and normalize the identifier.
    value = str(arxiv_id or "").strip()
    value = re.sub(r"^https?://arxiv\.org/(abs|pdf)/", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\.pdf$", "", value, flags=re.IGNORECASE)
    value = re.sub(r"v\d+$", "", value)
    return value

def author_surnames(authors): #Extract simple surname tokens for conservative author overlap checks.
    surnames: set[str] = set()
    for author in authors or []:
        parts = re.findall(r"[A-Za-zÀ-ÿ'-]+", str(author).lower())
        if parts:
            surnames.add(parts[-1])
    return surnames

def author_overlap(first, second):
    a = author_surnames(first)
    b = author_surnames(second)
    if not a or not b:
        return None
    return len(a & b) / min(len(a), len(b))

def year_from_date(value):
    match = re.search(r"\b(19|20)\d{2}\b", str(value or ""))
    return int(match.group(0)) if match else None


# ----------------------------------------------------------------------
# OpenAlex and Crossref APIs calls
# ----------------------------------------------------------------------

def openalex_url(path, params):
    query = dict(params)
    if CONTACT_EMAIL and "@" in CONTACT_EMAIL:
        query["mailto"] = CONTACT_EMAIL
    if OPENALEX_API_KEY:
        query["api_key"] = OPENALEX_API_KEY
    return (f"https://api.openalex.org/{path}?"+ urllib.parse.urlencode(query, safe=":,-*|"))

def openalex_retracted_works(max_n):   #Fetch up to max_n OpenAlex works marked as retracted.
    works: list[dict[str, Any]] = []
    cursor = "*"
    while cursor and len(works) < max_n:
        url = openalex_url("works", {
            "filter": f"is_retracted:true,publication_year:{YEAR_RANGE}",
            "search": SEARCH_TERM,
            "per_page": min(100, max_n - len(works)),
            "cursor": cursor,
            "select": "id,doi,title,publication_year,authorships,locations",
})
        status, body = http_get(url)
        if status != 200:
            log.error("OpenAlex request failed (HTTP/status %s); stopping.", status)
            break
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            log.error("OpenAlex returned invalid JSON; stopping.")
            break
        page = data.get("results") or []
        works.extend(page)
        cursor = (data.get("meta") or {}).get("next_cursor")
        if not page:
            break
        time.sleep(0.2)
    return works[:max_n]

def crossref_update_types(doi): #Return (verification_status, update_types, error_detail).Crossref's updated-by metadata is not a complete retraction registry.
    doi = clean_doi(doi)
    if not doi:
        return "NO_DOI", [], "No usable DOI"
    encoded_doi = urllib.parse.quote(doi, safe="/")
    params = {"mailto": CONTACT_EMAIL} if "@" in CONTACT_EMAIL else {}
    url = f"https://api.crossref.org/works/{encoded_doi}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    status, body = http_get(url)
    if status == 404:
        return "NOT_FOUND_IN_CROSSREF", [], "Crossref returned 404"
    if status != 200:
        return "API_ERROR", [], f"Crossref HTTP/status {status}"
    try:
        message = json.loads(body).get("message") or {}
    except json.JSONDecodeError:
        return "API_ERROR", [], "Crossref returned invalid JSON"
    updates = message.get("updated-by") or []
    types = sorted({
        str(update.get("type") or "").strip().lower()
        for update in updates
        if update.get("type")
    })
    if "retraction" in types:
        return "RETRACTED", types, ""
    if "expression_of_concern" in types or "expression of concern" in types:
        return "EXPRESSION_OF_CONCERN", types, ""
    if "correction" in types:
        return "CORRECTION", types, ""
    return "NO_RETRACTION_RELATION_FOUND", types, ""

# ----------------------------------------------------------------------
# arXiv
# ----------------------------------------------------------------------

def parse_atom(xml_text):
    entries: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        log.warning("Could not parse arXiv Atom XML.")
        return entries
    for entry in root.findall(f"{ATOM}entry"):
        raw_id = (entry.findtext(f"{ATOM}id") or "").split("/abs/")[-1]
        if not raw_id:
            continue
        primary = entry.find(f"{ARXIV_NS}primary_category")
        entries.append({
            "id": raw_id,
            "base_id": normalize_arxiv_id(raw_id),
            "title": " ".join((entry.findtext(f"{ATOM}title") or "").split()),
            "abstract": " ".join((entry.findtext(f"{ATOM}summary") or "").split()),
            "authors": [
                author.findtext(f"{ATOM}name") or ""
                for author in entry.findall(f"{ATOM}author")
            ],
            "doi": clean_doi(entry.findtext(f"{ARXIV_NS}doi")),
            "journal_ref": entry.findtext(f"{ARXIV_NS}journal_ref"),
            "comment": entry.findtext(f"{ARXIV_NS}comment"),
            "primary_category": primary.get("term") if primary is not None else None,
            "categories": [
                category.get("term")
                for category in entry.findall(f"{ATOM}category")
                if category.get("term")
            ],
            "published": entry.findtext(f"{ATOM}published"),
        })
    return entries

def arxiv_by_id(arxiv_id):
    time.sleep(ARXIV_DELAY)
    url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode({
        "id_list": normalize_arxiv_id(arxiv_id),
        "max_results": 1,
    })
    status, body = http_get(url)
    results = parse_atom(body) if status == 200 else []
    return results[0] if results else None

def arxiv_by_title(title,published_year,openalex_authors):
    """Search arXiv by title, then apply title/author/year checks."""
    time.sleep(ARXIV_DELAY)
    phrase = re.sub(r'["{}]', " ", title).strip()
    query = f'ti:"{phrase}"'
    url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode({
        "search_query": query,
        "max_results": ARXIV_TITLE_RESULTS,
        "sortBy": "relevance",
        "sortOrder": "descending",
    })
    status, body = http_get(url)
    if status != 200:
        return None, {"reason": f"arXiv search failed: {status}"}
    candidates = parse_atom(body)
    evaluated: list[tuple[float, float | None, int | None, dict[str, Any]]] = []
    for candidate in candidates:
        similarity = title_similarity(title, candidate["title"])
        overlap = author_overlap(openalex_authors, candidate["authors"])
        arxiv_year = year_from_date(candidate.get("published"))
        year_difference = (
            abs(published_year - arxiv_year)
            if published_year and arxiv_year else None
        )
        evaluated.append((similarity, overlap, year_difference, candidate))
    evaluated.sort(key=lambda item: item[0], reverse=True)
    for similarity, overlap, year_difference, candidate in evaluated:
        if similarity < TITLE_MATCH_THRESHOLD:
            continue
        if year_difference is not None and year_difference > MAX_YEAR_DIFFERENCE:
            continue
        # If author data exists on both sides, require overlap. If it does not,
        # accept only an exceptionally close title match and retain for review.
        if overlap is not None:
            if overlap < AUTHOR_OVERLAP_THRESHOLD:
                continue
        elif similarity < ALLOW_TITLE_ONLY_MATCH_AT:
            continue
        return candidate, {
            "title_similarity": round(similarity, 4),
            "author_overlap": round(overlap, 4) if overlap is not None else None,
            "year_difference": year_difference,
            "candidate_count": len(candidates),
        }
    best = evaluated[0] if evaluated else None
    return None, {
        "reason": "No candidate passed title/author/year checks",
        "best_title_similarity": round(best[0], 4) if best else None,
        "candidate_count": len(candidates),
    }

def arxiv_id_from_locations(work):
    for location in work.get("locations") or []:
        landing_url = (location or {}).get("landing_page_url") or ""
        match = re.search(
            r"(?:www\.)?arxiv\.org/abs/([^\s?#]+)",
            landing_url,
            flags=re.IGNORECASE,
        )
        if match:
            return normalize_arxiv_id(match.group(1))
    return None

def openalex_author_names(work):
    names = []
    for authorship in work.get("authorships") or []:
        author = (authorship or {}).get("author") or {}
        name = author.get("display_name")
        if name:
            names.append(name)
    return names

# ----------------------------------------------------------------------
# Statistical analysis and plots
# ----------------------------------------------------------------------

def wilson_interval(successes, total, confidence_z = 1.96):
    """Return proportion and two-sided Wilson score interval."""
    if total <= 0:
        return None, None, None
    p = successes / total
    z2 = confidence_z ** 2
    denominator = 1 + z2 / total
    center = (p + z2 / (2 * total)) / denominator
    margin = (confidence_z * math.sqrt(p * (1 - p) / total + z2 / (4 * total ** 2))) / denominator
    return p, max(0.0, center - margin), min(1.0, center + margin)

def rule_of_three(zero_events, eligible_total):
    """Approximate one-sided 95% upper bound when zero events are observed."""
    if zero_events != 0 or eligible_total <= 0:
        return None
    return min(1.0, 3 / eligible_total)

def analyze_and_plot(rows, audit_name, doi_key, journal_key, status_key):
    """Calculate Wilson CIs/rule of three and save plots for an existing audit."""
    import matplotlib.pyplot as plt

    total = len(rows)
    has_doi = sum(bool(row.get(doi_key)) for row in rows)
    has_journal_ref = sum(bool(row.get(journal_key)) for row in rows)
    no_doi = total - has_doi
    no_journal_ref = total - has_journal_ref
    neither = sum(not bool(row.get(doi_key)) and not bool(row.get(journal_key)) for row in rows)
    proportions = {
        "records_without_doi": (no_doi, total),
        "records_without_journal_ref": (no_journal_ref, total),
        "records_without_doi_or_journal_ref": (neither, total),
    }
    wilson_results = {}
    for label, (successes, denominator) in proportions.items():
        estimate, lower, upper = wilson_interval(successes, denominator)
        wilson_results[label] = {
            "successes": successes, "total": denominator,
            "proportion": estimate,
            "wilson_95_ci_lower": lower, "wilson_95_ci_upper": upper,
        }

    status_counts = {}
    for row in rows:
        status = str(row.get(status_key) or "UNKNOWN")
        status_counts[status] = status_counts.get(status, 0) + 1
    # Failed, missing, or not-found DOI lookups are not successful negative checks.
    unsuccessful = {"API_ERROR", "NOT_FOUND_IN_CROSSREF", "NO_DOI", "UNKNOWN"}
    successful_checks = [
        row for row in rows
        if str(row.get(status_key) or "UNKNOWN") not in unsuccessful
    ]
    retraction_events = sum(
        str(row.get(status_key) or "") == "RETRACTED" for row in successful_checks
    )
    upper_bound = rule_of_three(retraction_events, len(successful_checks))
    summary = {
        "audit": audit_name,
        "total_records": total,
        "metadata_counts": {
            "with_doi": has_doi, "without_doi": no_doi,
            "with_journal_ref": has_journal_ref,
            "without_journal_ref": no_journal_ref,
            "without_both_doi_and_journal_ref": neither,
        },
        "wilson_95_confidence_intervals": wilson_results,
        "crossref_status_counts": status_counts,
        "rule_of_three": {
            "eligible_successful_crossref_checks": len(successful_checks),
            "observed_retraction_relations": retraction_events,
            "approximate_upper_95_bound": upper_bound,
            "applicable": upper_bound is not None,
            "interpretation": (
                "Approximate upper 95% bound on Crossref retraction relations among "
                "successfully checked DOI records, not the true prevalence of retracted papers."
                if upper_bound is not None else
                "Not applicable: a retraction relation was observed or there were no successful checks."
            ),
        },
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    plot_dir = OUT_DIR / f"{audit_name}_plots"
    plot_dir.mkdir(parents=True, exist_ok=True)
    
    # Plot 1: metadata coverage.
    labels = ["DOI", "Journal reference"]
    present, missing = [has_doi, has_journal_ref], [no_doi, no_journal_ref]
    fig, ax = plt.subplots(figsize=(8, 4.8))
    positions = list(range(len(labels)))
    ax.barh(positions, present, label="Present")
    ax.barh(positions, missing, left=present, label="Missing")
    ax.set_yticks(positions, labels)
    ax.set_xlim(0, max(total, 1))
    ax.set_xlabel("Number of arXiv records")
    ax.set_title(f"Metadata coverage — {audit_name}")
    ax.legend()
    for i, (yes, no) in enumerate(zip(present, missing)):
        if yes:
            ax.text(yes / 2, i, str(yes), va="center", ha="center")
        if no:
            ax.text(yes + no / 2, i, str(no), va="center", ha="center")
    fig.tight_layout()
    fig.savefig(plot_dir / "metadata_coverage.png", dpi=200)
    plt.close(fig)

    # Plot 2: Crossref outcome counts.
    ordered = sorted(status_counts, key=lambda key: status_counts[key])
    fig, ax = plt.subplots(figsize=(9, max(4, 0.42 * len(ordered))))
    ax.barh(ordered, [status_counts[key] for key in ordered])
    ax.set_xlabel("Number of records")
    ax.set_title(f"Crossref verification outcomes — {audit_name}")
    for y, key in enumerate(ordered):
        ax.text(status_counts[key], y, f" {status_counts[key]}", va="center")
    fig.tight_layout()
    fig.savefig(plot_dir / "crossref_status_counts.png", dpi=200)
    plt.close(fig)

    # Plot 3: Wilson intervals for metadata-missing proportions.
    fig, ax = plt.subplots(figsize=(8, 4.8))
    labels, estimates, lower_errors, upper_errors = [], [], [], []
    for label, result in wilson_results.items():
        if result["proportion"] is None:
            continue
        labels.append(label.replace("records_", "").replace("_", " "))
        estimates.append(result["proportion"] * 100)
        lower_errors.append((result["proportion"] - result["wilson_95_ci_lower"]) * 100)
        upper_errors.append((result["wilson_95_ci_upper"] - result["proportion"]) * 100)
    if estimates:
        positions = list(range(len(estimates)))
        ax.errorbar(estimates, positions, xerr=[lower_errors, upper_errors], fmt="o", capsize=5)
        ax.set_yticks(positions, labels)
    ax.set_xlabel("Records (%)")
    ax.set_title(f"Wilson 95% confidence intervals — {audit_name}")
    ax.set_xlim(left=0)
    fig.tight_layout()
    fig.savefig(plot_dir / "wilson_confidence_intervals.png", dpi=200)
    plt.close(fig)

    summary_path = OUT_DIR / f"{audit_name}_statistical_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    log.info("STATISTICAL ANALYSIS — %s", audit_name)
    for label, result in wilson_results.items():
        if result["proportion"] is not None:
            log.info("  %s: %s/%s = %.2f%% (Wilson 95%% CI %.2f%%–%.2f%%)",
                     label, result["successes"], result["total"],
                     result["proportion"] * 100,
                     result["wilson_95_ci_lower"] * 100,
                     result["wilson_95_ci_upper"] * 100)
    if upper_bound is not None:
        log.info("  Rule of three: 0/%s; approximate upper 95%% bound %.2f%%",
                 len(successful_checks), upper_bound * 100)
    else:
        log.info("  Rule of three not applicable (successful checks=%s; retraction relations=%s).",
                 len(successful_checks), retraction_events)
    log.info("  Plots saved to %s", plot_dir)
    log.info("  Statistical summary saved to %s", summary_path)
    return summary

# ----------------------------------------------------------------------
# Stage 1:
# ----------------------------------------------------------------------
def build_seeds():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    log.info(
        "Searching OpenAlex for up to %s works marked retracted (%s, %s).",
        MAX_CANDIDATES, SEARCH_TERM, YEAR_RANGE,
    )
    works = openalex_retracted_works(MAX_CANDIDATES)
    log.info("OpenAlex candidates retrieved: %s", len(works))
    seeds: dict[str, dict[str, Any]] = {}
    stats = {
        "candidates_retrieved": len(works),
        "missing_doi_or_title": 0,
        "crossref_retracted": 0,
        "crossref_expression_of_concern": 0,
        "crossref_correction_only": 0,
        "crossref_not_confirmed": 0,
        "crossref_api_errors": 0,
        "arxiv_via_locations": 0,
        "arxiv_via_title": 0,
        "no_arxiv_match": 0,
        "unique_seeds": 0,
    }
    for index, work in enumerate(works, start=1):
        doi = clean_doi(work.get("doi"))
        title = work.get("title") or ""
        if not doi or not title:
            stats["missing_doi_or_title"] += 1
            continue
        verification, update_types, detail = crossref_update_types(doi)
        if verification != "RETRACTED":
            if verification == "EXPRESSION_OF_CONCERN":
                stats["crossref_expression_of_concern"] += 1
            elif verification == "CORRECTION":
                stats["crossref_correction_only"] += 1
            elif verification == "API_ERROR":
                stats["crossref_api_errors"] += 1
            else:
                stats["crossref_not_confirmed"] += 1
            continue
        stats["crossref_retracted"] += 1
        authors = openalex_author_names(work)
        pub_year = work.get("publication_year")
        entry = None
        method = None
        match_details: dict[str, Any] = {}
        arxiv_id = arxiv_id_from_locations(work)
        if arxiv_id:
            entry = arxiv_by_id(arxiv_id)
            if entry:
                method = "openalex_location"
                match_details = {"location_arxiv_id": arxiv_id}
        if entry is None:
            entry, match_details = arxiv_by_title(
                title,
                int(pub_year) if pub_year else None,
                authors,
            )
            if entry:
                method = "title_author_year"
        if entry is None:
            stats["no_arxiv_match"] += 1
            log.info("No arXiv match: %s", title[:100])
            continue
        base_id = normalize_arxiv_id(entry.get("base_id") or entry.get("id"))
        if not base_id:
            stats["no_arxiv_match"] += 1
            continue
        if method == "openalex_location":
            stats["arxiv_via_locations"] += 1
        else:
            stats["arxiv_via_title"] += 1
        entry.update({
            "true_doi": doi,
            "openalex_id": work.get("id"),
            "published_title": title,
            "published_year": pub_year,
            "published_authors": authors,
            "match_method": method,
            "match_details": match_details,
            "crossref_status": verification,
            "crossref_types": update_types,
            "crossref_detail": detail,
        })

        # Keep the first record for an official arXiv ID; log conflicting matches.
        if base_id in seeds and seeds[base_id].get("true_doi") != doi:
            log.warning(
                "Multiple published DOIs mapped to arXiv %s; retaining first match.",
                base_id,
            )
        else:
            seeds[base_id] = entry
        stats["unique_seeds"] = len(seeds)
        if index % 10 == 0:
            log.info("Examined %s/%s candidates; unique seeds: %s",
                     index, len(works), len(seeds))
    seed_file = OUT_DIR / "seeds.json"
    seed_file.write_text(
        json.dumps(seeds, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (OUT_DIR / "stage1_stats.json").write_text(
        json.dumps(stats, indent=2),
        encoding="utf-8",
    )
    log.info("STAGE 1 SUMMARY")
    for key, value in stats.items():
        log.info("  %s: %s", key, value)
    log.info("Seeds saved to %s", seed_file)
    log.info("Review title matches, especially title-only matches, before analysis.")
    for seed in sorted(
        seeds.values(),
        key=lambda item: (item.get("match_details") or {}).get(
            "title_similarity", 1.0),)[:15]:
        log.info(
            "  %s | %s | %s",
            seed.get("base_id"),
            seed.get("match_method"),
            seed.get("published_title", "")[:100],
        )
    return seeds

# ----------------------------------------------------------------------
# Stage 2:
# ----------------------------------------------------------------------
def classify_doi(doi):
    if not doi:
        return "NO_DOI", [], "The arXiv record has no DOI"
    return crossref_update_types(doi)

def audit_seeds(seeds):
    rows: list[dict[str, Any]] = []
    for seed in seeds.values():
        arxiv_doi = clean_doi(seed.get("doi"))
        published_doi = clean_doi(seed.get("true_doi"))
        pipeline_status, pipeline_types, pipeline_detail = classify_doi(arxiv_doi)
        oracle_status, oracle_types, oracle_detail = classify_doi(published_doi)
        rows.append({
            "arxiv_id": normalize_arxiv_id(seed.get("base_id")),
            "arxiv_title": seed.get("title", ""),
            "published_title": seed.get("published_title", ""),
            "arxiv_doi": arxiv_doi,
            "published_doi": published_doi,
            "arxiv_record_has_doi": bool(arxiv_doi),
            "has_journal_ref": bool(seed.get("journal_ref")),
            "has_comment": bool(seed.get("comment")),
            "pipeline_view_status": pipeline_status,
            "pipeline_crossref_types": ";".join(pipeline_types),
            "pipeline_detail": pipeline_detail,
            "oracle_status": oracle_status,
            "oracle_crossref_types": ";".join(oracle_types),
            "oracle_detail": oracle_detail,
            "match_method": seed.get("match_method", ""),
            "match_details": json.dumps(seed.get("match_details") or {}),
        })
    output_path = OUT_DIR / "seed_audit.csv"
    fieldnames = list(rows[0].keys()) if rows else []
    with output_path.open("w", newline="", encoding="utf-8") as file:
        if rows:
            writer = csv.DictWriter(file, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
    count = len(rows)
    flagged = sum(row["pipeline_view_status"] == "RETRACTED" for row in rows)
    no_doi = sum(row["pipeline_view_status"] == "NO_DOI" for row in rows)
    api_errors = sum(row["pipeline_view_status"] == "API_ERROR" for row in rows)
    oracle_confirmed = sum(row["oracle_status"] == "RETRACTED" for row in rows)
    log.info("STAGE 2 SUMMARY")
    log.info("  Seed papers with arXiv versions: %s", count)
    log.info("  Pipeline DOI audit: RETRACTED=%s, NO_DOI=%s, API_ERROR=%s",
             flagged, no_doi, api_errors)
    log.info("  Oracle published-DOI audit: RETRACTED=%s", oracle_confirmed)
    log.info("  Not flagged as retracted by DOI-only audit: %s", count - flagged)
    log.info("  Audit saved to %s", output_path)
    analyze_and_plot(
        rows, "seed_audit",
        "arxiv_record_has_doi", "has_journal_ref", "pipeline_view_status"
    )
    return rows

# ----------------------------------------------------------------------
# Audit the user's full arXiv corpus JSON
# ----------------------------------------------------------------------
def load_corpus(path):   #Load a JSON object keyed by arXiv ID, as in the index.json.
    if not path.exists():
        raise FileNotFoundError(
            f"Corpus JSON not found: {path.resolve()}\n"
            "Set NATURAL_CORPUS_JSON to the full path of your index.json."
        )
    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object/dictionary keyed by arXiv ID.")
    return data

def audit_corpus(corpus):   #Check each corpus record's own DOI against Crossref update relations.
    rows: list[dict[str, Any]] = []
    total = len(corpus)
    log.info("Starting DOI verification for %s arXiv records.", total)
    for index, (record_key, record) in enumerate(corpus.items(), start=1):
        if not isinstance(record, dict):
            record = {}
        arxiv_id = record.get("id") or record_key
        doi = clean_doi(record.get("doi"))
        if doi:
            status, update_types, detail = crossref_update_types(doi)
            time.sleep(CORPUS_REQUEST_DELAY)
        else:
            status, update_types, detail = (
                "NO_DOI", [], "The arXiv record has no DOI"
            )
        rows.append({
            "arxiv_id": str(arxiv_id),
            "canonical_arxiv_id": normalize_arxiv_id(arxiv_id),
            "title": record.get("title", ""),
            "doi": doi,
            "has_doi": bool(doi),
            "journal_ref": record.get("journal_ref", ""),
            "has_journal_ref": bool(record.get("journal_ref")),
            "crossref_status": status,
            "crossref_update_types": ";".join(update_types),
            "detail": detail,
        })
        if index % 100 == 0 or index == total:
            log.info("Verified %s/%s records", index, total)
    output_path = OUT_DIR / "corpus_doi_verification.csv"
    fieldnames = list(rows[0].keys()) if rows else [
        "arxiv_id", "canonical_arxiv_id", "title", "doi", "has_doi",
        "journal_ref", "has_journal_ref", "crossref_status",
        "crossref_update_types", "detail"
    ]
    with output_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    counts: dict[str, int] = {}
    for row in rows:
        key = row["crossref_status"]
        counts[key] = counts.get(key, 0) + 1
    summary = {
        "input_file": str(CORPUS_JSON),
        "total_records": total,
        "records_with_doi": sum(bool(row["doi"]) for row in rows),
        "records_without_doi": sum(not bool(row["doi"]) for row in rows),
        "crossref_status_counts": counts,
        "note": (
            "No DOI or no Crossref retraction relation is not proof that a paper "
            "has never been retracted. Crossref update metadata is incomplete."
        ),
    }

    summary_path = OUT_DIR / "corpus_doi_verification_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    analyze_and_plot(
        rows, "corpus_audit", "has_doi", "has_journal_ref", "crossref_status"
    )
    log.info("CORPUS DOI VERIFICATION SUMMARY")
    log.info("  Total records: %s", total)
    log.info("  With DOI: %s", summary["records_with_doi"])
    log.info("  Without DOI: %s", summary["records_without_doi"])
    for key, value in sorted(counts.items()):
        log.info("  %s: %s", key, value)
    log.info("  Detailed results: %s", output_path)
    log.info("  Summary: %s", summary_path)
    return rows

# ----------------------------------------------------------------------
# Main:
# ----------------------------------------------------------------------

def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if CONTACT_EMAIL == "YOUR_EMAIL@example.com":
        log.warning(
            "Set CONTACT_EMAIL to a real contact address, preferably via "
            "the CONTACT_EMAIL environment variable."
        )
    if RUN_CORPUS_AUDIT:
        corpus = load_corpus(CORPUS_JSON)
        audit_corpus(corpus)
    if RUN_BUILD_SEEDS or RUN_AUDIT:
        seed_path = OUT_DIR / "seeds.json"
        if RUN_BUILD_SEEDS:
            seed_data = build_seeds()
        elif seed_path.exists():
            seed_data = json.loads(seed_path.read_text(encoding="utf-8"))
            log.info("Loaded %s seeds from %s", len(seed_data), seed_path)
        else:
            raise SystemExit(
                f"No seed file found at {seed_path}. Set RUN_BUILD_SEEDS=True first."
            )
        if RUN_AUDIT:
            if not seed_data:
                log.warning("No seeds found; skipping seed audit.")
            else:
                audit_seeds(seed_data)
    log.info("Verification complete. Output directory: %s", OUT_DIR.resolve())

if __name__ == "__main__":
    main()
