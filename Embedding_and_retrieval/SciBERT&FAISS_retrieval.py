import csv
import hashlib
import json
import os
import re
from pathlib import Path
import faiss
import numpy as np
import torch
from transformers import AutoModel, AutoTokenizer
# ============================== SETTINGS ==============================

CORPUS_JSON = Path("/index.json")
TOPIC = os.environ.get("TOPIC", "Topic_name")    # Topic name determines the output directory.
OUT_DIR = os.environ.get(
    "RETRIEVAL_OUT_DIR",
    "output/retrieval"
)
MODEL_NAME = "allenai/scibert_scivocab_uncased"
MODEL_REVISION = None
MAX_LENGTH = 256
BATCH_SIZE = 32
LOCAL_FILES_ONLY = False
TOP_K = 10


QUERIES = [
    "your queries here"
]
# ======================================================================


# ----------------------------------------------------------------------
# Device selection
# ----------------------------------------------------------------------

def pick_device():
    if torch.cuda.is_available():
        return torch.device("cuda")
    if (
        getattr(torch.backends, "mps", None)
        and torch.backends.mps.is_available()
    ):
        return torch.device("mps")
    return torch.device("cpu")

# ----------------------------------------------------------------------
# Data loading
# ----------------------------------------------------------------------

def load_records(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(
            "Expected a JSON object keyed by arXiv ID."
        )
    return data

def record_text(rec):
    title = (rec.get("title") or "").strip()
    abstract = (rec.get("abstract") or "").strip()
    return " ".join(
        part for part in [title, abstract] if part
    )

def prepare_corpus(corpus):
    ids = []
    texts = []
    skipped = 0
    for doc_id, record in corpus.items():
        if not isinstance(record, dict):
            skipped += 1
            continue
        text = record_text(record)
        if not text:
            skipped += 1
            continue
        ids.append(doc_id)
        texts.append(text)
    print(f"Loaded records: {len(corpus)}")
    print(f"Usable records: {len(ids)}")
    print(f"Skipped records: {skipped}")
    if not texts:
        raise ValueError(
            "No usable documents found. "
            "Check your corpus title and abstract fields."
        )
    return ids, texts

# ----------------------------------------------------------------------
# Embedding generation
# ----------------------------------------------------------------------

def embed_texts(texts):
    if not texts:
        raise ValueError("Cannot embed an empty text collection.")
    if BATCH_SIZE <= 0:
        raise ValueError("BATCH_SIZE must be greater than zero.")
    device = pick_device()
    print(
        f"Embedding {len(texts)} texts "
        f"with {MODEL_NAME} on {device}"
    )
    tokenizer = AutoTokenizer.from_pretrained(
        MODEL_NAME,
        revision=MODEL_REVISION,
        local_files_only=LOCAL_FILES_ONLY
    )
    model = AutoModel.from_pretrained(
        MODEL_NAME,
        revision=MODEL_REVISION,
        local_files_only=LOCAL_FILES_ONLY
    ).to(device).eval()
    chunks = []
    with torch.inference_mode():
        for step, start in enumerate(
            range(0, len(texts), BATCH_SIZE), 1
        ):
            batch = texts[start:start + BATCH_SIZE]
            enc = tokenizer(
                batch,
                padding=True,
                truncation=True,
                max_length=MAX_LENGTH,
                return_tensors="pt"
            )
            enc = {
                key: value.to(device)
                for key, value in enc.items()
            }
            hidden = model(**enc).last_hidden_state
            mask = (
                enc["attention_mask"]
                .unsqueeze(-1)
                .to(hidden.dtype)
            )
            pooled = (
                (hidden * mask).sum(dim=1)
                / mask.sum(dim=1).clamp(min=1)
            )
            chunks.append(
                pooled.float().cpu().numpy()
            )
            if step % 10 == 0:
                print(
                    f"Embedded "
                    f"{min(start + BATCH_SIZE, len(texts))}"
                    f"/{len(texts)}"
                )
    vectors = np.vstack(chunks).astype("float32")
    # L2 normalization makes inner product equivalent to cosine similarity.
    norms = np.linalg.norm(
        vectors,
        axis=1,
        keepdims=True
    )
    norms[norms == 0] = 1.0
    return vectors / norms

# ----------------------------------------------------------------------
# Embedding cache
# ----------------------------------------------------------------------

def get_corpus_vectors(ids, texts, cache_dir):
    os.makedirs(cache_dir, exist_ok=True)
    cache_config = {
        "model": MODEL_NAME,
        "revision": MODEL_REVISION,
        "max_length": MAX_LENGTH,
        "pooling": "attention_masked_mean",
        "normalization": "l2",
        "ids": ids,
        "texts": texts
    }
    serialized = json.dumps(
        cache_config,
        sort_keys=True,
        ensure_ascii=False
    )
    key = hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()
    vec_path = os.path.join(
        cache_dir,
        "embeddings.npy"
    )
    meta_path = os.path.join(
        cache_dir,
        "embeddings_meta.json"
    )
    if os.path.exists(vec_path) and os.path.exists(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                metadata = json.load(f)
            if metadata.get("key") == key:
                vectors = np.load(
                    vec_path,
                    allow_pickle=False
                )
                if (
                    vectors.shape[0] == len(ids)
                    and vectors.dtype == np.float32
                ):
                    print("Loaded cached embeddings.")
                    return vectors
        except (OSError, ValueError, json.JSONDecodeError):
            print("Cache could not be loaded. Recomputing embeddings.")
    vectors = embed_texts(texts)
    np.save(vec_path, vectors)
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "key": key,
                "model": MODEL_NAME,
                "revision": MODEL_REVISION,
                "max_length": MAX_LENGTH,
                "pooling": "attention_masked_mean",
                "documents": len(ids),
                "embedding_dimension": int(vectors.shape[1])
            },
            f,
            indent=4
        )
    return vectors

# ----------------------------------------------------------------------
# FAISS index
# ----------------------------------------------------------------------

def build_index(vectors):
    if vectors.ndim != 2 or vectors.shape[0] == 0:
        raise ValueError("Invalid embedding matrix.")
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(
        np.ascontiguousarray(vectors, dtype=np.float32)
    )
    return index
# ----------------------------------------------------------------------
# Query retrieval
# ----------------------------------------------------------------------

def retrieve(index, ids, corpus, queries, output_dir):
    actual_top_k = min(TOP_K, len(ids))
    query_vectors = embed_texts(queries)
    scores, positions = index.search(
        query_vectors,
        actual_top_k
    )
    detailed_rows = []
    summary_rows = []
    for qi, query in enumerate(queries):
        print(f"\nQUERY: {query}")
        retrieved_ids = []
        for rank, (position, score) in enumerate(
            zip(positions[qi], scores[qi]), 1
        ):
            if position < 0:
                continue
            doc_id = ids[position]
            record = corpus[doc_id]
            title = record.get("title", "")
            retrieved_ids.append(doc_id)
            print(
                f"{rank:2d}. {score:.4f} "
                f"{doc_id} {title[:80]}"
            )
            detailed_rows.append({
                "query": query,
                "rank": rank,
                "arxiv_id": doc_id,
                "title": title,
                "similarity_score": round(
                    float(score), 6
                )
            })
        summary_rows.append({
            "query": query,
            "retrieved_documents": len(retrieved_ids),
            "top_k_ids": ";".join(retrieved_ids)
        })
    # Save individual document rankings.
    detailed_path = os.path.join(
        output_dir,
        "retrieval_results.csv"
    )
    with open(
        detailed_path,
        "w",
        newline="",
        encoding="utf-8"
    ) as f:
        fieldnames = [
            "query",
            "rank",
            "arxiv_id",
            "title",
            "similarity_score"
        ]
        writer = csv.DictWriter(
            f,
            fieldnames=fieldnames
        )
        writer.writeheader()
        writer.writerows(detailed_rows)
    # Save query-level summaries.
    summary_path = os.path.join(
        output_dir,
        "query_summary.csv"
    )
    with open(
        summary_path,
        "w",
        newline="",
        encoding="utf-8"
    ) as f:
        fieldnames = [
            "query",
            "retrieved_documents",
            "top_k_ids"
        ]
        writer = csv.DictWriter(
            f,
            fieldnames=fieldnames
        )
        writer.writeheader()
        writer.writerows(summary_rows)
    print(f"\nSaved detailed results: {detailed_path}")
    print(f"Saved query summary: {summary_path}")

# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------

def main():
    corpus_path = CORPUS_JSON
    # Each topic receives its own output and embedding cache.
    topic_dir = os.path.join(
        OUT_DIR,
        TOPIC
    )
    cache_dir = os.path.join(
        topic_dir,
        "embedding_cache"
    )
    os.makedirs(topic_dir, exist_ok=True)
    print(f"\nTopic: {TOPIC}")
    print(f"Input corpus: {corpus_path}")
    print(f"Output directory: {topic_dir}")
    corpus = load_records(corpus_path)
    ids, texts = prepare_corpus(corpus)
    vectors = get_corpus_vectors(
        ids,
        texts,
        cache_dir
    )
    index = build_index(vectors)
    retrieve(
        index,
        ids,
        corpus,
        QUERIES,
        topic_dir
    )
    # Save experiment configuration.
    metadata = {
        "topic": TOPIC,
        "corpus_file": corpus_path,
        "corpus_size": len(ids),
        "model": MODEL_NAME,
        "model_revision": MODEL_REVISION,
        "max_length": MAX_LENGTH,
        "batch_size": BATCH_SIZE,
        "top_k": min(TOP_K, len(ids)),
        "query_count": len(QUERIES),
        "pooling": "attention_masked_mean",
        "similarity": "cosine_similarity",
        "index_type": "FAISS IndexFlatIP"
    }
    metadata_path = os.path.join(
        topic_dir,
        "retrieval_metadata.json"
    )
    with open(
        metadata_path,
        "w",
        encoding="utf-8"
    ) as f:
        json.dump(
    metadata,
    f,
    indent=4,
    default=lambda x: x.item() if isinstance(x, np.generic) else str(x)
)
    print("\nRetrieval completed.")
    print(f"Results saved in: {topic_dir}")
if __name__ == "__main__":
    main()

