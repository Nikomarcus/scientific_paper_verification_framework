import json, os
from utils.paths import topic_dir

def index_path(topic):
    return os.path.join(topic_dir(topic), 'index.json')

def load_index(topic):
    path = index_path(topic)
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {}

def save_index(index, topic):
    with open(index_path(topic), "w", encoding="utf-8") as f:
        json.dump(index, f, indent=2)


def update_index(paper, topic, query=None, rank=None, score=None):
    index = load_index(topic)

    pid = paper["id"].split("/")[-1]           # dedupe v1/v2 of the same paper
    entry = index.get(pid, {})

    # keep the latest version's metadata, but remember every version seen
    versions = set(entry.get("versions_seen", []))
    versions.add(paper["id"])

    # record every query that returned this paper, with rank and score
    hits = entry.get("hits", [])
    if query is not None and not any(h["query"] == query for h in hits):
        hits.append({"query": query, "rank": rank, "score": score})

    index[pid] = {
        "id": paper["id"],
        "versions_seen": sorted(versions),
        "title": paper["title"],
        "abstract": paper["abstract"],
        "authors": paper["authors"],
        "doi": paper["doi"],
        "journal_ref": paper["journal_ref"],
        "comment": paper["comment"],
        "primary_category": paper["primary_category"],
        "categories": paper["categories"],
        "published": paper["published"],
        "updated": paper["updated"],
        "withdrawn_flag": paper["withdrawn_flag"],
        "source": paper["source_url"],
        "hits": hits,
    }
    save_index(index, topic)          # use whatever your load/save pair is
