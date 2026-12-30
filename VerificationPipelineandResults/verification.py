"""Retraction metadata verification for arXiv-linked scientific papers."""
import csv
import difflib
import json
import logging
import math
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
import matplotlib.pyplot as plt

CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "YOUR_EMAIL@example.com")
OPENALEX_API_KEY = os.environ.get("OPENALEX_API_KEY", "")

SEARCH_TERM = ""    #Put your search term here
YEAR_RANGE = "2020-2026" #For the reference
MAX_CANDIDATES = 20
# These values are purely based on the internet searches
TITLE_MATCH_THRESHOLD = 0.93
AUTHOR_OVERLAP_THRESHOLD = 0.50
ALLOW_TITLE_ONLY_MATCH_AT = 0.985
MAX_YEAR_DIFFERENCE = 3
ARXIV_TITLE_RESULTS = 10
AMBIGUITY_MARGIN = 0.01
# Put you inputs and outputs here
OUT_DIR = Path("./")
CORPUS_JSON = Path("seed.json")   # Scraped file from my arXiv scraper(To test this run that first)
# These values are purely based on the internet searches
RUN_BUILD_SEEDS = False
RUN_AUDIT = False
RUN_CORPUS_AUDIT = True
CORPUS_REQUEST_DELAY = 1.0
CHECKPOINT_EVERY = 100
# Experience from my scraping project
ARXIV_DELAY = 3.0
HTTP_TIMEOUT = 40
HTTP_RETRIES = 3
HTTP_PAUSE = 3.0

ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"
USER_AGENT = f"RetractedPaperTestorSomethinguserwanttoknow/1.0Build(Mulitpletimesormaybegenerated) (mailto:{CONTACT_EMAIL})"

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger("seeded-test")

crossref_cache = {}

# API callings are purely based on the information I recovered after my research with the help of internet.
def redact_url(url):           
    return re.sub(r"([?&]api_key=)[^&]+", r"\1[REDACTED]", url)


def http_get(url, retries=HTTP_RETRIES, pause=HTTP_PAUSE):
    safe_url = redact_url(url)
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json, application/atom+xml, application/xml"},
        )
        try:
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return 404, ""
            retryable = e.code in (408, 429, 500, 502, 503, 504)
            logger.warning(f"HTTP {e.code} for {safe_url} (attempt {attempt}/{retries})")
            if not retryable or attempt == retries:
                return e.code, ""
            retry_after = e.headers.get("Retry-After") if e.headers else None
            try:
                wait = float(retry_after) if retry_after else pause * attempt * 2
            except (TypeError, ValueError):
                wait = pause * attempt * 2
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            logger.warning(f"Network error for {safe_url} (attempt {attempt}/{retries}): {e}")
            if attempt == retries:
                return 0, ""
            time.sleep(pause * attempt)
    return 0, ""


def strip_accents(text):
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))


def clean_doi(raw):
    if not raw:
        return ""
    val = urllib.parse.unquote(str(raw)).strip()
    val = re.sub(r"^(https?://)?(dx\.)?doi\.org/", "", val, flags=re.IGNORECASE)
    val = re.sub(r"^doi:\s*", "", val, flags=re.IGNORECASE)
    m = re.search(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+", val, flags=re.IGNORECASE)
    if not m:
        return ""
    doi = m.group(0).rstrip(".,;:)").lower()
    return "" if doi.endswith("/") else doi


def clean_arxiv_id(arxiv_id):
    val = str(arxiv_id or "").strip()
    val = re.sub(r"^https?://arxiv\.org/(abs|pdf)/", "", val, flags=re.IGNORECASE)
    val = re.sub(r"\.pdf$", "", val, flags=re.IGNORECASE)
    return re.sub(r"v\d+$", "", val)


def title_sim(a, b): #(Title similaraty)
    na = re.sub(r"[^a-z0-9]+", " ", strip_accents((a or "").lower())).strip()
    nb = re.sub(r"[^a-z0-9]+", " ", strip_accents((b or "").lower())).strip()
    return difflib.SequenceMatcher(None, na, nb).ratio()


def parse_author(name): # Handle "Last, First" names so initials can mitigate surname collisions.
    cleaned = strip_accents(str(name or "").strip()).lower()
    if not cleaned:
        return "", ""
    if "," in cleaned:
        last_part, first_part = [p.strip() for p in cleaned.split(",", 1)]
        last_tokens = re.findall(r"[a-z'-]+", last_part)
        first_tokens = re.findall(r"[a-z]+", first_part)
    else:
        tokens = re.findall(r"[a-z'-]+", cleaned)
        if not tokens:
            return "", ""
        last_tokens = [tokens[-1]]
        first_tokens = [re.sub(r"[^a-z]", "", t) for t in tokens[:-1]]
    surname = last_tokens[-1] if last_tokens else ""
    initial = first_tokens[0][0] if (first_tokens and first_tokens[0]) else ""
    return surname, initial


def author_overlap(first, second):
    a = [parse_author(x) for x in (first or [])]
    b = [parse_author(x) for x in (second or [])]
    a = [x for x in a if x[0]]
    b = [x for x in b if x[0]]
    if not a or not b:
        return None
    by_surname = {}
    for surname, init in b:
        by_surname.setdefault(surname, []).append(init)
    score = 0.0
    for surname, init in a:
        cands = by_surname.get(surname)
        if not cands:
            continue
        score += 1.0 if (init and any(c and c == init for c in cands)) else 0.65
    return score / min(len(a), len(b))


def year_from_date(value):
    m = re.search(r"\b(19|20)\d{2}\b", str(value or ""))
    return int(m.group(0)) if m else None


def openalex_url(path, params):
    query = dict(params)
    if CONTACT_EMAIL and "@" in CONTACT_EMAIL:
        query["mailto"] = CONTACT_EMAIL
    if OPENALEX_API_KEY:
        query["api_key"] = OPENALEX_API_KEY
    return f"https://api.openalex.org/{path}?" + urllib.parse.urlencode(query, safe=":,-*|")


def fetch_openalex_retracted(max_n):
    works, cursor = [], "*"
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
            logger.error(f"OpenAlex failed (HTTP {status})")
            break
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            logger.error("OpenAlex invalid JSON")
            break
        page = data.get("results") or []
        works.extend(page)
        cursor = (data.get("meta") or {}).get("next_cursor")
        if not page:
            break
        time.sleep(0.2)
    return works[:max_n]


def crossref_status(doi):# Crossref updated-by is incomplete, so no relation here does not prove a paper is verifiable.
    doi = clean_doi(doi)
    if not doi:
        return "NO_DOI", [], "No usable DOI"
    if doi in crossref_cache:
        return crossref_cache[doi]

    encoded = urllib.parse.quote(doi, safe="/")
    url = f"https://api.crossref.org/works/{encoded}"
    if CONTACT_EMAIL and "@" in CONTACT_EMAIL:
        url += "?" + urllib.parse.urlencode({"mailto": CONTACT_EMAIL})
    status, body = http_get(url)
    if status == 404:
        res = ("NOT_FOUND_IN_CROSSREF", [], "Crossref 404")
    elif status != 200:
        res = ("API_ERROR", [], f"Crossref HTTP {status}")
    else:
        try:
            msg = json.loads(body).get("message") or {}
        except json.JSONDecodeError:
            res = ("API_ERROR", [], "Invalid JSON")
        else:
            updates = msg.get("updated-by") or []
            types = sorted({str(u.get("type") or "").strip().lower() for u in updates if u.get("type")})
            if "retraction" in types:
                res = ("RETRACTED", types, "")
            elif "expression_of_concern" in types or "expression of concern" in types:
                res = ("EXPRESSION_OF_CONCERN", types, "")
            elif "correction" in types or "erratum" in types:
                res = ("CORRECTION", types, "")
            else:
                res = ("NO_RETRACTION_RELATION_FOUND", types, "")

    crossref_cache[doi] = res
    return res


def parse_atom(xml_text):
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        logger.warning("Could not parse arXiv Atom XML")
        return []
    entries = []
    for entry in root.findall(f"{ATOM}entry"):
        raw_id = (entry.findtext(f"{ATOM}id") or "").split("/abs/")[-1]
        if not raw_id:
            continue
        primary = entry.find(f"{ARXIV_NS}primary_category")
        entries.append({
            "id": raw_id,
            "base_id": clean_arxiv_id(raw_id),
            "title": " ".join((entry.findtext(f"{ATOM}title") or "").split()),
            "abstract": " ".join((entry.findtext(f"{ATOM}summary") or "").split()),
            "authors": [a.findtext(f"{ATOM}name") or "" for a in entry.findall(f"{ATOM}author")],
            "doi": clean_doi(entry.findtext(f"{ARXIV_NS}doi")),
            "journal_ref": entry.findtext(f"{ARXIV_NS}journal_ref"),
            "comment": entry.findtext(f"{ARXIV_NS}comment"),
            "primary_category": primary.get("term") if primary is not None else None,
            "categories": [c.get("term") for c in entry.findall(f"{ATOM}category") if c.get("term")],
            "published": entry.findtext(f"{ATOM}published"),
        })
    return entries


def arxiv_by_id(arxiv_id):
    time.sleep(ARXIV_DELAY)
    url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode({"id_list": clean_arxiv_id(arxiv_id), "max_results": 1})
    status, body = http_get(url)
    recs = parse_atom(body) if status == 200 else []
    return recs[0] if recs else None


def validate_match(title, pub_year, authors, candidate):
    sim = title_sim(title, candidate["title"])
    overlap = author_overlap(authors, candidate["authors"])
    yr = year_from_date(candidate.get("published"))
    ydiff = abs(pub_year - yr) if (pub_year and yr) else None
    passed = sim >= TITLE_MATCH_THRESHOLD
    if ydiff is not None and ydiff > MAX_YEAR_DIFFERENCE:
        passed = False
    if overlap is not None:
        passed = passed and (overlap >= AUTHOR_OVERLAP_THRESHOLD)
    else:
        passed = passed and (sim >= ALLOW_TITLE_ONLY_MATCH_AT)
    return passed, {
        "title_similarity": round(sim, 4),
        "author_overlap": round(overlap, 4) if overlap is not None else None,
        "year_difference": ydiff,
    }


def arxiv_by_title(title, published_year, authors):
    time.sleep(ARXIV_DELAY)
    phrase = re.sub(r'["{}]', " ", title).strip()
    url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode({
        "search_query": f'ti:"{phrase}"',
        "max_results": ARXIV_TITLE_RESULTS,
        "sortBy": "relevance",
        "sortOrder": "descending",
    })
    status, body = http_get(url)
    if status != 200:
        return None, {"reason": f"arXiv search failed: {status}"}
    cands = parse_atom(body)
    accepted = []
    for cand in cands:
        ok, info = validate_match(title, published_year, authors, cand)
        if ok:
            accepted.append((info["title_similarity"], info, cand))
    accepted.sort(key=lambda x: x[0], reverse=True)
    if accepted:
        best_sim, best_info, best_cand = accepted[0]
        ambiguous = len(accepted) > 1 and (best_sim - accepted[1][0]) <= AMBIGUITY_MARGIN
        best_info["ambiguous_match"] = ambiguous
        best_info["candidate_count"] = len(cands)
        return best_cand, best_info
    return None, {"reason": "no candidate passed checks", "candidate_count": len(cands)}


def arxiv_id_from_locations(work):
    for loc in work.get("locations") or []:
        url = (loc or {}).get("landing_page_url") or ""
        m = re.search(r"(?:www\.)?arxiv\.org/abs/([^\s?#]+)", url, flags=re.IGNORECASE)
        if m:
            return clean_arxiv_id(m.group(1))
    return None


def openalex_authors(work):
    return [
        ((a or {}).get("author") or {}).get("display_name")
        for a in (work.get("authorships") or [])
        if ((a or {}).get("author") or {}).get("display_name")
    ]


def wilson_ci(k, n, z=1.96):         # Wilson stays inside 0 and 1 included and handles high missing-DOI rates better than Wald CIs which is why I chose it.
    if n <= 0:
        return None, None, None
    p = k / n
    z2 = z * z
    denom = 1 + z2 / n
    center = (p + z2 / (2 * n)) / denom
    margin = (z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))) / denom
    return p, max(0.0, center - margin), min(1.0, center + margin)


def rule_of_three(retractions, eligible):  # Only used when 0 retraction relations show up across eligible DOI checks 3/n is a rough 95% ceiling.
    if retractions != 0 or eligible <= 0:
        return None
    return min(1.0, 3 / eligible)


def analyze_and_plot(rows, name, doi_key, journal_key, status_key):
    total = len(rows)
    has_doi = sum(bool(r.get(doi_key)) for r in rows)
    has_jref = sum(bool(r.get(journal_key)) for r in rows)
    no_doi = total - has_doi
    no_jref = total - has_jref
    neither = sum(not r.get(doi_key) and not r.get(journal_key) for r in rows)

    proportions = {
        "records_without_doi": (no_doi, total),
        "records_without_journal_ref": (no_jref, total),
        "records_without_doi_or_journal_ref": (neither, total),
    }
    wilson_results = {}
    for label, (k, n) in proportions.items():
        p, lo, hi = wilson_ci(k, n)
        wilson_results[label] = {"k": k, "n": n, "p": p, "ci95_low": lo, "ci95_high": hi}

    status_counts = {}
    for r in rows:
        st = r.get(status_key) or "UNKNOWN"
        status_counts[st] = status_counts.get(st, 0) + 1

    # Exclude failed/missing lookups so API failure or missing DOIs do not overestimate the negative-check denominator.
    unsuccessful = {"API_ERROR", "NOT_FOUND_IN_CROSSREF", "NO_DOI", "UNKNOWN"}
    eligible = [r for r in rows if (r.get(status_key) or "UNKNOWN") not in unsuccessful]
    retractions = sum(r.get(status_key) == "RETRACTED" for r in eligible)
    upper_95 = rule_of_three(retractions, len(eligible))

    summary = {
        "audit": name,
        "total": total,
        "with_doi": has_doi,
        "without_doi": no_doi,
        "with_journal_ref": has_jref,
        "without_journal_ref": no_jref,
        "without_both": neither,
        "wilson_95": wilson_results,
        "status_counts": status_counts,
        "rule_of_three": {
            "eligible_checks": len(eligible),
            "retractions": retractions,
            "upper_95": upper_95,
            "applicable": upper_95 is not None,
        },
    }

    plot_dir = OUT_DIR / f"{name}_plots"
    plot_dir.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 4.8))
    labels = ["DOI", "Journal ref"]
    present, missing = [has_doi, has_jref], [no_doi, no_jref]
    pos = [0, 1]
    ax.barh(pos, present, label="Present")
    ax.barh(pos, missing, left=present, label="Missing")
    ax.set_yticks(pos, labels)
    ax.set_xlim(0, max(total, 1))
    ax.set_title(f"Metadata coverage - {name}")
    ax.legend()
    fig.tight_layout()
    fig.savefig(plot_dir / "metadata_coverage.png", dpi=200)
    plt.close(fig)

    (OUT_DIR / f"{name}_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def build_seeds():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    works = fetch_openalex_retracted(MAX_CANDIDATES)
    seeds = {}
    for work in works:
        doi = clean_doi(work.get("doi"))
        title = work.get("title") or ""
        if not doi or not title:
            continue
        status, types, detail = crossref_status(doi)
        if status != "RETRACTED":
            continue
        authors = openalex_authors(work)
        pub_year = work.get("publication_year")
        entry, method, details = None, None, {}
        arxiv_id = arxiv_id_from_locations(work)
        if arxiv_id:
            cand = arxiv_by_id(arxiv_id)
            if cand:
                ok, info = validate_match(title, int(pub_year) if pub_year else None, authors, cand)
                info["location_arxiv_id"] = arxiv_id
                info["location_validated"] = ok
                if ok:
                    entry, method, details = cand, "openalex_location", info
        if entry is None:
            entry, details = arxiv_by_title(title, int(pub_year) if pub_year else None, authors)
            if entry:
                method = "title_author_year"
        if entry is None:
            continue
        base_id = clean_arxiv_id(entry.get("base_id") or entry.get("id"))
        if not base_id:
            continue
        entry.update({
            "true_doi": doi,
            "openalex_id": work.get("id"),
            "published_title": title,
            "published_year": pub_year,
            "published_authors": authors,
            "match_method": method,
            "match_details": details,
            "crossref_status": status,
            "crossref_types": types,
            "crossref_detail": detail,
        })
        seeds.setdefault(base_id, entry)
    (OUT_DIR / "seeds.json").write_text(json.dumps(seeds, indent=2, ensure_ascii=False), encoding="utf-8")
    return seeds


def audit_seeds(seeds):
    rows = []
    for seed in seeds.values():
        arxiv_doi = clean_doi(seed.get("doi"))
        pub_doi = clean_doi(seed.get("true_doi"))

        # Reuse the Crossref check when both DOIs match so we do not double-query identical IDs.
        if arxiv_doi:
            p_status, p_types, p_detail = crossref_status(arxiv_doi)
        else:
            p_status, p_types, p_detail = "NO_DOI", [], "No DOI"

        if not pub_doi:
            pub_status, pub_types, pub_detail = "NO_DOI", [], "No DOI"
        elif pub_doi == arxiv_doi:
            pub_status, pub_types, pub_detail = p_status, p_types, p_detail
        else:
            pub_status, pub_types, pub_detail = crossref_status(pub_doi)

        rows.append({
            "arxiv_id": clean_arxiv_id(seed.get("base_id")),
            "arxiv_doi": arxiv_doi,
            "published_doi": pub_doi,
            "has_doi": bool(arxiv_doi),
            "has_journal_ref": bool(seed.get("journal_ref")),
            "pipeline_status": p_status,
            "pipeline_types": ";".join(p_types),
            "pipeline_detail": p_detail,
            "published_status": pub_status,
            "published_types": ";".join(pub_types),
            "published_detail": pub_detail,
            "match_method": seed.get("match_method", ""),
        })

    out_path = OUT_DIR / "seed_audit.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if rows:
        with out_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    return analyze_and_plot(rows, "seed_audit", "has_doi", "has_journal_ref", "pipeline_status")


def load_corpus(path):
    if not path.exists():
        raise FileNotFoundError(f"Corpus JSON not found: {path.resolve()}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object keyed by arXiv ID.")
    return data


def load_checkpoint(ckpt_path):
    if not ckpt_path.exists():
        return {}
    try:
        return json.loads(ckpt_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        logger.warning("Checkpoint JSON unreadable; starting fresh")
        return {}


def audit_corpus(corpus):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ckpt_path = OUT_DIR / "corpus_checkpoint.json"
    done = load_checkpoint(ckpt_path)
    # In-memory cache from prior checkpoint entries to skip repeat Crossref calls to save computation.
    for rec in done.values():
        if rec.get("doi") and rec.get("status"):
            types = [t for t in (rec.get("types") or "").split(";") if t]
            crossref_cache[rec["doi"]] = (rec["status"], types, rec.get("detail", ""))

    rows, total = [], len(corpus)
    for i, (key, rec) in enumerate(corpus.items(), 1):
        rec = rec if isinstance(rec, dict) else {}
        pid = str(rec.get("id") or key)
        if pid in done:
            rows.append(done[pid])
            continue
        doi = clean_doi(rec.get("doi"))
        if doi:
            status, types, detail = crossref_status(doi)
            time.sleep(CORPUS_REQUEST_DELAY)
        else:
            status, types, detail = "NO_DOI", [], "No DOI"
        row = {
            "arxiv_id": pid,
            "base_id": clean_arxiv_id(pid),
            "title": rec.get("title", ""),
            "doi": doi,
            "has_doi": bool(doi),
            "journal_ref": rec.get("journal_ref", ""),
            "has_journal_ref": bool(rec.get("journal_ref")),
            "status": status,
            "types": ";".join(types),
            "detail": detail,
        }
        done[pid] = row
        rows.append(row)
        if i % CHECKPOINT_EVERY == 0 or i == total:
            ckpt_path.write_text(json.dumps(done, indent=2), encoding="utf-8")
            logger.info(f"Verified {i}/{total} (checkpointed)")

    out_path = OUT_DIR / "corpus_doi_verification.csv"
    if rows:
        with out_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    return analyze_and_plot(rows, "corpus_audit", "has_doi", "has_journal_ref", "status")


def main():
    seeds = None
    if RUN_BUILD_SEEDS:
        seeds = build_seeds()
    if RUN_AUDIT:
        if seeds is None:
            seeds = json.loads((OUT_DIR / "seeds.json").read_text(encoding="utf-8"))
        audit_seeds(seeds)
    if RUN_CORPUS_AUDIT:
        corpus = load_corpus(CORPUS_JSON)
        audit_corpus(corpus)


if __name__ == "__main__":
    main()