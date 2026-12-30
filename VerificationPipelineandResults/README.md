# Retraction Metadata Verification for arXiv-Linked Papers

Checks DOIs against Crossref update notices and reports how often arXiv records lack a DOI or journal reference.

## Requirements
- Python 3 (tested with [3.13.7])
- matplotlib (`pip install matplotlib`)
- Internet access to Crossref (plus OpenAlex and arXiv for seed discovery)

## Setup
```bash
export CONTACT_EMAIL="you@example.org"
export OPENALEX_API_KEY="your_key"   # seed discovery only
```
In the script, set `CORPUS_JSON` (input file) and `OUT_DIR` (output folder).

## Stages
| Flag | Default | Purpose |
|---|---|---|
| `RUN_BUILD_SEEDS` | False | Find retracted works and match them to arXiv |
| `RUN_AUDIT` | False | Audit the seeds (needs `seeds.json`) |
| `RUN_CORPUS_AUDIT` | True | Audit your corpus |

Run with `python verification.py`.

## Input
A JSON object keyed by arXiv ID:
```json
{
  "2401.01234": {
    "id": "2401.01234",
    "title": "Example title",
    "doi": "10.xxxx/example",
    "journal_ref": "Example Journal, 2024"
  }
}
```

## Outputs
| File | Content |
|---|---|
| `seeds.json` | Matched retracted papers |
| `seed_audit.csv` | Status of each seed |
| `corpus_doi_verification.csv` | Status of each corpus record |
| `corpus_checkpoint.json` | Saved progress |
| `*_summary.json` | Counts and statistics |
| `*_plots/metadata_coverage.png` | DOI and journal reference coverage |

## Status values
`RETRACTED`, `EXPRESSION_OF_CONCERN`, `CORRECTION`, `NO_RETRACTION_RELATION_FOUND`, `NOT_FOUND_IN_CROSSREF`, `NO_DOI`, `API_ERROR`

## Matching settings
Title similarity ≥ 0.93, author overlap ≥ 0.50, year gap ≤ 3. Without author data, title similarity must be ≥ 0.985.

## Statistics
- 95% Wilson intervals for missing-metadata proportions.
- Rule of three (3/n), only when no retractions are found among eligible checks.

## Limitations
- No retraction relation does not prove a paper was not retracted.
- Withdrawal and removal notices are not classified as retractions.
- Saved results are reused. Delete the checkpoint to recheck everything.

## License
N/A