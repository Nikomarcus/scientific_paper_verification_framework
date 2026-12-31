import csv
import hashlib
import json
import os
from pathlib import Path
import faiss
import numpy as np
import torch
from logger import get_logger
from rich.console import Console
from rich.progress import Progress
from transformers import AutoTokenizer, AutoModel

logger = get_logger()
console = Console()

CORPUS_JSON = Path(os.environ.get("CORPUS_JSON", "index.json"))
TOPIC = os.environ.get("TOPIC", "Covid-19")
OUT_DIR = Path(os.environ.get("RETRIEVAL_OUT_DIR", "output_dir"))
MODEL_NAME = "allenai/scibert_scivocab_uncased"
MODEL_REVISION = None
MAX_LENGTH = 256
BATCH_SIZE = 32
LOCAL_FILES_ONLY = False
TOP_K = 5

QUERIES = ['What is COVID-19?']

def device_selection():
    if torch.cuda.is_available():
        return torch.device("cuda")
    elif torch.backends.mps.is_available():
        return torch.device('mps')
    else:
        return torch.device("cpu")

def load_corpus(path):
    with open(path, "r", encoding='utf-8') as f:
        corpus = json.load(f)
    if not isinstance(corpus, dict):
        raise ValueError('Expected a JSON file with arXiv ID')

    ids, texts = [], []
    for pid, paper in corpus.items():
        if not isinstance(paper, dict):
            continue
        parts = [(paper.get(k) or "").strip() for k in ("title", "abstract")]
        text = " ".join(p for p in parts if p)
        if text:
            ids.append(pid)
            texts.append(text)
    logger.info(f"Loaded {len(corpus)}, usable {len(ids)}, skipped {len(corpus) - len(ids)}")        
    if not ids:
        raise ValueError("No usable documents found.")
    return corpus, ids, texts

def text_embedding(texts):
    if not texts:
        raise ValueError("No text found!")
    if BATCH_SIZE <= 0:
        raise ValueError("Batch size should be greater than zero")

    device = device_selection()
    logger.info(f"Embedding {len(texts)} texts on {device}")

    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME, revision = MODEL_REVISION,local_files_only = LOCAL_FILES_ONLY)
    model = AutoModel.from_pretrained(MODEL_NAME, revision = MODEL_REVISION, local_files_only = LOCAL_FILES_ONLY).to(device).eval()

    chunks = []
    with torch.inference_mode(), Progress() as progress:
        task = progress.add_task("Embedding", total = len(texts))
        for start in range(0, len(texts), BATCH_SIZE):
            batch = texts[start:start+BATCH_SIZE]
            tokens = tokenizer(batch, padding=True, truncation=True, max_length=MAX_LENGTH, return_tensors="pt").to(device)
            hidden = model(**tokens).last_hidden_state
            mask = tokens["attention_mask"].unsqueeze(-1).to(hidden.dtype)
            pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1)
            chunks.append(pooled.float().cpu().numpy())
            progress.update(task, advance=len(batch))

    vectors = np.vstack(chunks).astype("float32")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vectors / norms


def get_vectors(ids, texts, cache_dir):
    os.makedirs(cache_dir, exist_ok=True)
    vector_path = os.path.join(cache_dir, "embeddings.npy")
    meta_path = os.path.join(cache_dir, "embedding_metadata.json")
    config = {"model":MODEL_NAME, "revision":MODEL_REVISION, "max_length":MAX_LENGTH, "pooling":"attention_masked_mean", "normalization":"L2", "ids":ids, "texts":texts}
    key = hashlib.sha256(json.dumps(config, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    if os.path.exists(vector_path) and os.path.exists(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                cached_key = json.load(f).get("key")
            if cached_key == key:
                vectors = np.load(vector_path, allow_pickle=False)
                if vectors.shape[0] == len(ids) and vectors.dtype == np.float32:
                    logger.info("Using cached embeddings")
                    return vectors
        except (OSError, ValueError):
            logger.warning("Invalid cache, recomputing")

    vectors = text_embedding(texts)
    np.save(vector_path, vectors)
    meta = {k:v for k,v in config.items() if k not in ("ids", "texts")}
    meta.update(key=key, document=len(ids), embedding_dimension=int(vectors.shape[1]))
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    return vectors

def write_csv(path, rows):
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

def retrieve(index, ids, corpus, queries, topic_dir):
    scores, positions = index.search(text_embedding(queries), min((TOP_K), len(ids)))
    detailed, summary = [], []
    for query, row_position, row_scores in zip(queries, positions, scores):
        console.print(f"\n[green]Query: {query}[/green]")
        found = []
        for rank, (position, score) in enumerate(zip(row_position, row_scores), 1):
            if position < 0:
                continue
            pid = ids[position]
            title = corpus[pid].get("title") or ""
            found.append(pid)
            console.print(f"{rank:2d}. {score:.4f} {pid} {title[:80]}", markup = False)
            detailed.append({'query':query, "rank":rank, 'arXiv_id':pid, "title":title, "similarity_score":round(float(score), 4)})
        summary.append({"query":query, "retrieved_documents": len(found), "top_k_ids": ";".join(found)})
    write_csv(os.path.join(topic_dir, "retrieved_results.csv"), detailed)        
    write_csv(os.path.join(topic_dir, "query_summary.csv"), summary)

def main():
    topic_dir = os.path.join(OUT_DIR, TOPIC)
    os.makedirs(topic_dir, exist_ok=True)

    corpus, ids, texts = load_corpus(CORPUS_JSON)
    vectors = get_vectors(ids, texts, os.path.join(topic_dir, "embedding_cache"))

    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(np.ascontiguousarray(vectors, dtype = np.float32))

    retrieve(index, ids, corpus, QUERIES, topic_dir)

    metadata = {"topic":TOPIC, "corpus_file":str(CORPUS_JSON), "corpus_size":len(ids), "model":MODEL_NAME, "model_revision":MODEL_REVISION,
                "max_length":MAX_LENGTH, "batch_size":BATCH_SIZE, "top_k":min(TOP_K, len(ids)), "query_counts":len(QUERIES), "pooling":"attention_masked_mean",
                "similarity":"cosine_similarity", "index_type":"FAISS IndexFlatIP"}
    with open(os.path.join(topic_dir, "retrieval_metadata.json"), "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    console.print(f"[green]Done : {topic_dir}[/green]")

if __name__ == "__main__":
    main()        


    