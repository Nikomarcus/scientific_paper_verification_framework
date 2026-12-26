# arXiv Scraper

A Python-based asynchronous workflow for retrieving arXiv preprints, extracting paper content, and organizing research papers into separate topic-based datasets.

## What the Script Does

The scraper retrieves arXiv papers based on a search query and specified categories.

1. Fetches papers matching the specified search query.
2. Restricts results to selected arXiv categories.
3. Downloads and processes paper source files when enabled.
4. Extracts and stores paper metadata.
5. Organizes outputs into separate topic-based indexes.
6. Supports metadata-only collection without downloading source files.

## Requirements

- Python 3.9 or newer.
- Internet access for communicating with the arXiv API.
- Required Python libraries listed in `requirements.txt`.

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

## Configuration

The scraper uses command-line arguments. No manual changes to the Python source code are required.

| Argument | Required | Default | Description |
|---|---|---|---|
| `--query` | Yes | None | Exact search phrase for retrieving papers. |
| `--topic` | Yes | None | Topic name used to organize and store the output separately. |
| `--categories` | No | Selected q-bio categories | arXiv categories to restrict the search. |
| `--pages` | Yes | None | Number of result pages to retrieve. |
| `--page_size` | Yes | None | Number of results requested per page. |
| `--delay` | No | 3.0 | Delay in seconds between API requests. |
| `--workers` | No | 5 | Number of concurrent workers. |
| `--keep_source` | No | False | Retains downloaded and extracted LaTeX source files. |
| `--metadata_only` | No | False | Skips source downloads and collects metadata only. |
| `--log_level` | No | INFO | Logging level: DEBUG, INFO, WARNING, or ERROR. |

### Default arXiv Categories (Because I want to start with Biomedical information.)

- `q-bio.BM`
- `q-bio.CB`
- `q-bio.GN`
- `q-bio.MN`
- `q-bio.NC`
- `q-bio.OT`
- `q-bio.PE`
- `q-bio.QM`
- `q-bio.SC`
- `q-bio.TO`

## Running the Scraper

Run the scraper from the project root directory.

### Basic Example

```bash
python CLIapp.py \
    --query "stem cell" \
    --topic "Stem_Cells" \
    --pages 10 \
    --page_size 100
```

### Specify Categories

```bash
python CLIapp.py \
    --query "COVID-19" \
    --topic "COVID_19" \
    --categories q-bio.BM q-bio.GN q-bio.MN \
    --pages 10 \
    --page_size 100
```

### Metadata-Only Collection

To collect paper metadata without downloading source files:

```bash
python CLIapp.py \
    --query "machine learning" \
    --topic "Machine_Learning" \
    --pages 10 \
    --page_size 100 \
    --metadata_only
```

### Retain Source Files

To retain the extracted LaTeX source files:

```bash
python CLIapp.py \
    --query "stem cell" \
    --topic "Stem_Cells" \
    --pages 10 \
    --page_size 100 \
    --keep_source
```

### Customize Request Settings

```bash
python CLIapp.py \
    --query "genomics" \
    --topic "Genomics" \
    --pages 20 \
    --page_size 100 \
    --delay 3 \
    --workers 5 \
    --log_level INFO
```

## Outputs

The scraper organizes collected data by topic, allowing separate runs for different research areas.

Depending on the enabled pipeline stages, outputs may include:

| Output | Description |
|---|---|
| `cache/` | Stores cached data used by the workflow. |
| Topic-specific output directory | Stores the collected data for the specified topic. |
| `index.json` | Stores indexing information for the corresponding topic. |
| Metadata files | Store bibliographic information about retrieved papers. |
| Extracted source files | Store downloaded and extracted LaTeX files when source retention is enabled. |

The exact files generated depend on the selected options and pipeline configuration.

## Reproducibility

For reproducible data collection, retain:

- The exact search query and arXiv categories.
- The topic name and collection settings.
- The number of pages and page size.
- The scraper version and dependency versions.
- The date of execution.
- The collected metadata and source files, where applicable.

## License

Null