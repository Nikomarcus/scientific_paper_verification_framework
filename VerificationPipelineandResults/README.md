# Retraction Metadata Verification for arXiv-Linked Papers

Checks DOIs against Crossref update notices and reports how often arXiv records lack a DOI or journal reference.

## Requirements
- Python 3 (tested with [3.13.7])
- matplotlib (`pip install matplotlib`)
- Internet access to Crossref (plus OpenAlex and arXiv for seed discovery)


In the script, set `CORPUS_JSON` (input file) and `OUT_DIR` (output folder).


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

## Limitations
- No retraction relation does not prove a paper was not retracted.
- Withdrawal and removal notices are not classified as retractions.
- Saved results are reused. Delete the checkpoint to recheck everything.

## License
N/A