## Setup
```bash
pip install faiss-cpu numpy torch transformers rich
```
Keep `logger.py` importable. Set `CORPUS_JSON` and `QUERIES` in the script.

The first run downloads the model. After that, you can set `LOCAL_FILES_ONLY = True` to run offline.

## Run
```bash
python "SciBERT&FAISS_retrieval.py"
```

## Outputs
Saved in `OUT_DIR/TOPIC/`. `TOPIC` only names this folder; it doesn't filter papers.

- `retrieved_results.csv`: ranked results per query
- `query_summary.csv`: retrieved IDs per query
- `retrieval_metadata.json`: run settings
- `embedding_cache/`: saved corpus embeddings