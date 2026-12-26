# Retraction Metadata Verification for arXiv-Linked Scientific Papers

A Python workflow for examining publication metadata and Crossref update relations for scientific papers associated with arXiv records. The script supports a corpus-level DOI audit and an optional seed-discovery workflow using OpenAlex.

## What the script does

The workflow has two main paths:

1. **Optional seed discovery (`RUN_BUILD_SEEDS`)**
   - Retrieves works marked as retracted by OpenAlex for a configurable search term and year range.
   - Checks Crossref update relations for the published-paper DOI.
   - Attempts to identify the corresponding arXiv record using OpenAlex location metadata, then title/author/year matching.

2. **Auditing (`RUN_AUDIT` and `RUN_CORPUS_AUDIT`)**
   - Audits the seed records using the arXiv record and published-paper DOI information.
   - Audits each record in a supplied arXiv corpus using the DOI stored in that record.
   - Checks Crossref update relations and records DOI and journal-reference coverage.

The statistical analysis added to the audit paths reports:
- Two-sided 95% Wilson score confidence intervals for the proportions of records without a DOI, without a journal reference, and without either.
- An approximate one-sided 95% upper bound using the rule of three when no retraction relations are observed among eligible successful Crossref checks.
- Three plots for each audit: metadata coverage, Crossref status counts, and Wilson confidence intervals.

## Requirements

- Python 3.9 or newer (the script uses built-in generic type annotations and standard-library features).
- `matplotlib` for plots.
- Network access to the OpenAlex, Crossref, and arXiv APIs for the relevant workflow stages.

All other imports used by the script are from the Python standard library.

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

## Configure before running

Open `verification.py` and update the settings near the top of the file:

- `OUT_DIR`: directory where output files and plot folders will be written.
- `CORPUS_JSON`: path to the input arXiv corpus JSON file.
- `RUN_CORPUS_AUDIT`: set to `True` to run the corpus DOI audit.
- `RUN_BUILD_SEEDS`: set to `True` to run OpenAlex-based seed discovery.
- `RUN_AUDIT`: set to `True` to audit the generated `seeds.json` file.
- `SEARCH_TERM`, `YEAR_RANGE`, and `MAX_CANDIDATES`: configure seed discovery.

The corpus input is expected to be a JSON object (dictionary) keyed by arXiv ID. Each record should be an object and may contain fields such as:

```json
{
  "arxiv_id": {
    "id": "2401.01234",
    "title": "Example paper title",
    "doi": "10.xxxx/example",
    "journal_ref": "Example Journal, 2024"
  }
}
```

The script reads `id` (or uses the dictionary key), `title`, `doi`, and `journal_ref`. Missing DOI values are classified as `NO_DOI`.

### Contact email and OpenAlex API key

The script builds an API user-agent string using `CONTACT_EMAIL`. Replace the placeholder in the script or set the environment variable before running.

```bash
# macOS / Linux
export CONTACT_EMAIL="you@example.org"
export OPENALEX_API_KEY="your_openalex_api_key"
python retraction_verification_with_statistics.py
```

`OPENALEX_API_KEY` is only relevant to the OpenAlex seed-discovery path. Keep API keys private; do not commit them to a public repository.

## Run

After configuring the paths and run flags:

```bash
python verification.py
```

The script runs the enabled stages in `main()`. It does not accept command-line arguments.

## Outputs

Files are written under `OUT_DIR`.

| Output | Description |
|---|---|
| `corpus_doi_verification.csv` | Record-level DOI, journal-reference, and Crossref status results for the corpus audit. |
| `corpus_doi_verification_summary.json` | Basic counts from the corpus audit. |
| `corpus_audit_statistical_summary.json` | Metadata counts, Wilson intervals, Crossref status counts, and rule-of-three result for the corpus audit. |
| `corpus_audit_plots/metadata_coverage.png` | DOI and journal-reference coverage plot. |
| `corpus_audit_plots/crossref_status_counts.png` | Counts of Crossref verification outcomes. |
| `corpus_audit_plots/wilson_confidence_intervals.png` | Wilson 95% confidence intervals for missing-metadata proportions. |
| `seeds.json` | Seed records produced by the optional seed-discovery stage. |
| `stage1_stats.json` | Counts produced during seed discovery. |
| `seed_audit.csv` | Record-level results from the seed audit. |
| `seed_audit_statistical_summary.json` | Statistical summary for the seed audit. |
| `seed_audit_plots/` | The three plots produced for the seed audit. |

Only outputs for enabled stages will be generated.

## Statistical interpretation and limitations

- **Wilson intervals** quantify sampling uncertainty around the observed proportions. They do not correct for selection bias or make a non-representative corpus representative.
- **Rule of three** is used only when zero retraction relations are observed and there is at least one eligible successful Crossref check. The denominator excludes `API_ERROR`, `NOT_FOUND_IN_CROSSREF`, `NO_DOI`, and `UNKNOWN` statuses.
- The rule-of-three result is an approximate upper 95% bound on observed Crossref retraction relations among successfully checked DOI records. It is **not** an estimate of the true prevalence of retracted papers.
- A missing DOI or the absence of a Crossref retraction relation does not establish that a paper has never been retracted. Crossref metadata may be incomplete, and a record may not be discoverable through the available metadata.
- Title/author matching is heuristic. Review ambiguous matches before treating them as confirmed links.
- The script depends on third-party API availability, response formats, rate limits, and metadata quality.

## Reproducibility

For a reproducible run, retain:
- The exact input corpus and its version or checksum.
- The script version and configuration values.
- The date of execution.
- The generated CSV and JSON summaries.
- Any manual decisions made when validating record matches.

## License

Null
