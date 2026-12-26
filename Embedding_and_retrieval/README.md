SciBERT&FAISS_retrieval.py

A dense-retrieval baseline: SciBERT embeddings + a FAISS index over arXiv titles and abstracts.

WHY THIS EXISTS
    Dense retrieval ranks papers by semantic similarity to a query. It carries no information
    about whether a paper has been retracted or how reliable it is. This module is the
    "relevance only" baseline used in the retraction pilot: it lets you check where
    retracted papers land in a relevance ranking.

WHAT IT DOES
    1. Loads a corpus of papers (a JSON file mapping arXiv ID -> record with "title" and "abstract").
    2. Embeds each "title. abstract" with SciBERT (mean-pooled token vectors, L2-normalised).
       Embeddings are cached on disk, so re-runs are fast.
    3. Builds an exact FAISS inner-product index. Because the vectors are normalised,
       inner product equals cosine similarity.
    4. Runs your QUERIES and prints the top results.
    5. Optionally adds the seed papers to the corpus and reports where they rank.
       (Appearing near the top is what a relevance ranker is supposed to do. The point of the
       test is that nothing in the ranking signals a paper's retraction status.)

NOTES AND LIMITATIONS
    * SciBERT is pretrained on scientific text but was not trained to compare whole documents.
      Mean-pooled SciBERT vectors are a simple baseline; models trained for document
      similarity (for example SPECTER2, or sentence-transformer models) usually retrieve better.
      To try another model, change MODEL_NAME (it must work with AutoModel).
    * Text beyond MAX_LENGTH tokens is truncated.
    * The exact (flat) index is fine for thousands of documents. For millions, use an
      approximate FAISS index instead.


SETUP
    pip install -r requirements.txt
    The first run downloads the model from the Hugging Face Hub. Set LOCAL_FILES_ONLY = True
    afterwards to run fully offline from the local cache.

RUN
    python scibert_faiss_retrieval.py
